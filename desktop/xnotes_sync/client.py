"""Delta Sync Client speaking the XNotes v1 HTTP/WS + FastCDC protocol."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .fastcdc import chunk_file, read_chunk_slice
from .integrity import is_ignored_relpath, validate_document_file
from .network import device_name as default_device_name
from .store import SyncStore, conflict_filename


@dataclass
class SyncReport:
    pulled: int = 0
    pushed: int = 0
    deleted_local: int = 0
    deleted_remote: int = 0
    conflicts: list[str] = field(default_factory=list)
    bytes_transferred: int = 0
    bytes_saved_by_delta: int = 0
    errors: list[str] = field(default_factory=list)
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "pulled": self.pulled,
            "pushed": self.pushed,
            "deleted_local": self.deleted_local,
            "deleted_remote": self.deleted_remote,
            "conflicts": self.conflicts,
            "bytes_transferred": self.bytes_transferred,
            "bytes_saved_by_delta": self.bytes_saved_by_delta,
            "errors": self.errors,
            "duration_ms": self.duration_ms,
        }


class SyncClient:
    """Bidirectional local-first delta sync client against an XNotes Hub."""

    def __init__(
        self,
        store: SyncStore,
        hub_url: str | None = None,
        token: str | None = None,
        device_id: str | None = None,
        device_name: str | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.store = store
        self.hub_url = (hub_url or store.get_meta("remote_hub_url") or "").rstrip("/")
        self.token = token or store.get_meta("remote_token") or ""
        self.device_id = device_id or store.get_meta("client_device_id") or uuid.uuid4().hex
        store.set_meta("client_device_id", self.device_id)
        self.device_name = device_name or store.device_name or default_device_name()
        self.on_event = on_event
        self._sync_lock = threading.Lock()

    def configure(self, hub_url: str, token: str) -> None:
        self.hub_url = hub_url.rstrip("/")
        self.token = token
        self.store.set_meta("remote_hub_url", self.hub_url)
        self.store.set_meta("remote_token", self.token)

    def _request(
        self,
        method: str,
        path: str,
        body: Any = None,
        auth: bool = True,
        timeout: float = 25.0,
    ) -> tuple[int, bytes]:
        if not self.hub_url:
            raise RuntimeError("remote hub URL not configured")
        url = f"{self.hub_url}{path}"
        data: bytes | None = None
        headers = {"User-Agent": "XNotes-Sync/0.1"}
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if body is not None:
            if isinstance(body, (bytes, bytearray)):
                data = bytes(body)
                headers["Content-Type"] = "application/octet-stream"
            else:
                data = json.dumps(body, separators=(",", ":")).encode("utf-8")
                headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as err:
            try:
                return err.code, err.read()
            finally:
                err.close()

    def pair(self, hub_url: str, code: str, platform_name: str = "linux") -> dict[str, Any]:
        self.hub_url = hub_url.rstrip("/")
        status, raw = self._request(
            "POST",
            "/api/v1/pair",
            {
                "code": code.strip(),
                "device_id": self.device_id,
                "device_name": self.device_name,
                "platform": platform_name,
            },
            auth=False,
        )
        payload = json.loads(raw.decode("utf-8"))
        if status != 200:
            raise RuntimeError(payload.get("error") or f"pairing failed ({status})")
        self.configure(self.hub_url, payload["token"])
        return payload

    def sync_once(self) -> SyncReport:
        t0 = time.monotonic()
        report = SyncReport()
        if not self.hub_url or not self.token:
            report.errors.append("Not paired with a sync hub")
            return report

        with self._sync_lock:
            # Ensure local store index matches disk before syncing
            self.store.scan_local_workspace()
            last_seq = int(self.store.get_meta("remote_last_seq", "0") or "0")

            status, raw = self._request("GET", f"/api/v1/changes?since={last_seq}")
            if status != 200:
                report.errors.append(f"GET /changes failed ({status})")
                report.duration_ms = int((time.monotonic() - t0) * 1000)
                return report

            data = json.loads(raw.decode("utf-8"))
            remote_seq = int(data.get("current_seq", last_seq))
            changes = data.get("changes", [])

            # 1. Pull remote changes
            for item in changes:
                rel = item["path"]
                if is_ignored_relpath(rel):
                    continue
                try:
                    self._apply_remote_change(item, report)
                except Exception as exc:
                    report.errors.append(f"pull {rel}: {exc}")

            # 2. Push local changes
            self.store.scan_local_workspace()
            local_files = {r.rel_path: r for r in self.store.list_files(include_deleted=True)}
            client_states = self.store.list_client_states()

            all_paths = sorted(set(local_files.keys()) | set(client_states.keys()))
            for rel in all_paths:
                if is_ignored_relpath(rel):
                    continue
                rec = local_files.get(rel)
                cstate = client_states.get(rel)
                try:
                    if rec is None or rec.deleted:
                        if cstate and not cstate["deleted"] and cstate["synced_sha256"]:
                            self._push_delete(rel, cstate["synced_sha256"], report)
                    else:
                        if cstate is None or cstate["deleted"] or cstate["synced_sha256"] != rec.sha256:
                            parent_sha = cstate["synced_sha256"] if (cstate and not cstate["deleted"]) else ""
                            self._push_file(rec, parent_sha, report)
                except Exception as exc:
                    report.errors.append(f"push {rel}: {exc}")

            # Advance remote cursor cleanly after sync round
            self.store.set_meta("remote_last_seq", str(max(last_seq, remote_seq)))
            self.store.scan_local_workspace()

        report.duration_ms = int((time.monotonic() - t0) * 1000)
        if self.on_event:
            self.on_event({"type": "sync_complete", **report.to_dict()})
        return report

    def _apply_remote_change(self, item: dict[str, Any], report: SyncReport) -> None:
        rel = item["path"]
        seq = int(item["seq"])
        deleted = bool(item.get("deleted", False))
        remote_sha = item.get("sha256", "")
        abs_path = self.store.abs_path(rel)
        cstate = self.store.get_client_state(rel)

        if deleted:
            if abs_path.exists():
                cur_sha, _, _ = chunk_file(abs_path)
                if cstate and cstate["synced_sha256"] == cur_sha:
                    self.store.move_to_trash(rel)
                    report.deleted_local += 1
                    self.store.set_client_state(rel, "", seq, 0, deleted=True)
                # else: modified locally offline; leave intact so push sends it cleanly
            else:
                self.store.set_client_state(rel, "", seq, 0, deleted=True)
            return

        # Check if local file already matches remote SHA-256
        local_rec = self.store.get_file(rel)
        if local_rec and not local_rec.deleted and local_rec.sha256 == remote_sha:
            self.store.set_client_state(rel, remote_sha, seq, local_rec.mtime_ns, deleted=False)
            return

        # Check for local offline edit conflict
        if abs_path.exists():
            local_sha, _, _ = chunk_file(abs_path)
            if local_sha == remote_sha:
                st = abs_path.stat()
                self.store.set_client_state(rel, remote_sha, seq, st.st_mtime_ns, deleted=False)
                return
            if cstate is None or (cstate["synced_sha256"] and cstate["synced_sha256"] != local_sha):
                # Local diverges from last synced version -> preserve local as conflict copy!
                cpath = conflict_filename(rel, self.device_name)
                c_abs = self.store.abs_path(cpath)
                c_abs.parent.mkdir(parents=True, exist_ok=True)
                os.replace(abs_path, c_abs)
                report.conflicts.append(cpath)

        # Fetch chunk manifest from hub
        q = urllib.parse.urlencode({"path": rel})
        st_code, raw = self._request("GET", f"/api/v1/files/chunks?{q}")
        if st_code != 200:
            raise RuntimeError(f"GET /files/chunks failed ({st_code})")
        manifest = json.loads(raw.decode("utf-8"))
        remote_chunks = manifest["chunks"]
        total_size = int(manifest["size"])

        # Determine which chunks are already available locally
        needed: list[str] = []
        seen_needed: set[str] = set()
        for c in remote_chunks:
            h = c["sha256"]
            if h not in seen_needed and not self.store.has_chunk(h):
                seen_needed.add(h)
                needed.append(h)

        fetched: dict[str, bytes] = {}
        if needed:
            # Fetch in batches up to 64 hashes
            for i in range(0, len(needed), 64):
                batch = needed[i : i + 64]
                st_c, raw_c = self._request("POST", "/api/v1/chunks/fetch", {"hashes": batch})
                if st_c != 200:
                    raise RuntimeError(f"POST /chunks/fetch failed ({st_c})")
                resp_c = json.loads(raw_c.decode("utf-8"))
                for h, b64 in resp_c.get("chunks", {}).items():
                    raw_bytes = gzip.decompress(base64.b64decode(b64))
                    if hashlib.sha256(raw_bytes).hexdigest() != h:
                        raise ValueError(f"downloaded chunk hash mismatch {h}")
                    fetched[h] = raw_bytes
                    report.bytes_transferred += len(raw_bytes)

        # Assemble atomically
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store.staging_dir / f".pull-{uuid.uuid4().hex}"
        full_hash = hashlib.sha256()
        try:
            with tmp.open("wb") as out:
                for c in remote_chunks:
                    h = c["sha256"]
                    data = fetched.get(h)
                    if data is None:
                        data = self.store.read_chunk_bytes(h)
                    if data is None:
                        raise FileNotFoundError(f"chunk {h} missing locally and remotely")
                    out.write(data)
                    full_hash.update(data)
                out.flush()
                os.fsync(out.fileno())
            if full_hash.hexdigest() != remote_sha:
                raise ValueError("pulled file SHA-256 mismatch")
            ok, reason = validate_document_file(tmp)
            if not ok:
                raise ValueError(f"pulled file invalid: {reason}")
            if abs_path.exists():
                self.store.move_to_trash(rel)
            os.replace(tmp, abs_path)
        finally:
            tmp.unlink(missing_ok=True)

        st_stat = abs_path.stat()
        self.store.scan_local_workspace()
        self.store.set_client_state(rel, remote_sha, seq, st_stat.st_mtime_ns, deleted=False)
        report.pulled += 1
        saved = max(0, total_size - sum(len(fetched[h]) for h in fetched))
        report.bytes_saved_by_delta += saved

    def _push_file(self, rec: Any, parent_sha: str, report: SyncReport) -> None:
        abs_path = self.store.abs_path(rec.rel_path)
        chunks_payload = [c.to_dict() for c in rec.chunks]
        st_code, raw = self._request(
            "POST",
            "/api/v1/sync/plan",
            {
                "path": rec.rel_path,
                "parent_sha256": parent_sha,
                "new_sha256": rec.sha256,
                "chunks": chunks_payload,
            },
        )
        if st_code != 200:
            raise RuntimeError(f"sync/plan failed ({st_code}): {raw.decode('utf-8', 'replace')}")
        plan = json.loads(raw.decode("utf-8"))

        if plan["status"] == "up_to_date":
            entry = plan["entry"]
            self.store.set_client_state(rec.rel_path, rec.sha256, int(entry["seq"]), rec.mtime_ns, deleted=False)
            return

        missing = set(plan.get("missing_hashes", []))
        chunk_by_hash = {c.sha256: c for c in rec.chunks}
        uploaded_bytes = 0

        # Upload missing chunks in batches
        missing_list = list(missing)
        for i in range(0, len(missing_list), 24):
            batch_hashes = missing_list[i : i + 24]
            batch_map: dict[str, str] = {}
            for h in batch_hashes:
                cm = chunk_by_hash[h]
                raw_chunk = read_chunk_slice(abs_path, cm.offset, cm.length)
                uploaded_bytes += len(raw_chunk)
                batch_map[h] = base64.b64encode(gzip.compress(raw_chunk, compresslevel=3)).decode("ascii")
            st_u, raw_u = self._request("POST", "/api/v1/chunks/batch", {"chunks": batch_map})
            if st_u != 200:
                raise RuntimeError(f"chunks/batch failed ({st_u}): {raw_u.decode('utf-8', 'replace')}")

        st_c, raw_c = self._request(
            "POST",
            "/api/v1/sync/commit",
            {
                "path": rec.rel_path,
                "parent_sha256": parent_sha,
                "new_sha256": rec.sha256,
                "chunks": chunks_payload,
                "origin_device": self.device_name,
            },
        )
        if st_c != 200:
            raise RuntimeError(f"sync/commit failed ({st_c}): {raw_c.decode('utf-8', 'replace')}")
        commit_res = json.loads(raw_c.decode("utf-8"))
        entry = commit_res["entry"]

        if commit_res["status"] == "conflict" and commit_res.get("conflict_path"):
            report.conflicts.append(commit_res["conflict_path"])
        else:
            self.store.set_client_state(rec.rel_path, rec.sha256, int(entry["seq"]), rec.mtime_ns, deleted=False)

        report.pushed += 1
        report.bytes_transferred += uploaded_bytes
        report.bytes_saved_by_delta += max(0, rec.size - uploaded_bytes)

    def _push_delete(self, rel_path: str, parent_sha: str, report: SyncReport) -> None:
        st_code, raw = self._request(
            "POST",
            "/api/v1/files/delete",
            {
                "path": rel_path,
                "parent_sha256": parent_sha,
                "origin_device": self.device_name,
            },
        )
        if st_code != 200:
            raise RuntimeError(f"files/delete failed ({st_code})")
        res = json.loads(raw.decode("utf-8"))
        if res["status"] in ("deleted", "already_deleted"):
            seq = int(res.get("entry", {}).get("seq", 0))
            self.store.set_client_state(rel_path, "", seq, 0, deleted=True)
            if res["status"] == "deleted":
                report.deleted_remote += 1
