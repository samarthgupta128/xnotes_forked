"""SQLite-backed sync state, chunk index, atomic delta assembly, and conflict handling."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .fastcdc import ChunkMeta, chunk_file, read_chunk_slice
from .integrity import is_ignored_relpath, validate_document_file


def normalize_rel_path(rel_path: str) -> str:
    """Normalize relative path to POSIX style and block traversal."""
    cleaned = rel_path.replace("\\", "/").strip("/")
    if not cleaned:
        raise ValueError("empty path")
    parts = cleaned.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"invalid path segment in {rel_path!r}")
    return "/".join(parts)


def conflict_filename(rel_path: str, device_name: str, ts: float | None = None) -> str:
    """Generate a deterministic, non-destructive conflict sibling path."""
    p = Path(rel_path)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(ts or time.time()))
    safe_dev = "".join(c if c.isalnum() or c in "-_" else "-" for c in (device_name or "peer")).strip("-") or "peer"
    new_name = f"{p.stem} (conflict {safe_dev} {stamp}){p.suffix}"
    return (p.parent / new_name).as_posix() if str(p.parent) != "." else new_name


@dataclass
class FileRecord:
    rel_path: str
    seq: int
    rev: int
    sha256: str
    size: int
    mtime_ns: int
    deleted: bool
    updated_at: float
    origin_device: str
    chunks: list[ChunkMeta]

    def to_dict(self, include_chunks: bool = False) -> dict[str, Any]:
        d: dict[str, Any] = {
            "path": self.rel_path,
            "seq": self.seq,
            "rev": self.rev,
            "sha256": self.sha256,
            "size": self.size,
            "mtime_ns": self.mtime_ns,
            "deleted": self.deleted,
            "updated_at": self.updated_at,
            "origin_device": self.origin_device,
        }
        if include_chunks:
            d["chunks"] = [c.to_dict() for c in self.chunks]
        return d


class SyncStore:
    """Thread-safe local/hub sync index & delta chunk assembler."""

    def __init__(self, notes_dir: Path, data_dir: Path, device_name: str) -> None:
        self.notes_dir = notes_dir.expanduser().resolve()
        self.data_dir = data_dir.expanduser().resolve()
        self.device_name = device_name
        self.notes_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir = self.data_dir / "staging_chunks"
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        self.trash_dir = self.data_dir / "trash"
        self.trash_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "sync.db"

        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False, timeout=30.0)
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_db(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS files (
                    rel_path TEXT PRIMARY KEY,
                    seq INTEGER NOT NULL,
                    rev INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    mtime_ns INTEGER NOT NULL,
                    deleted INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL,
                    origin_device TEXT NOT NULL,
                    chunks_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_files_seq ON files(seq);
                CREATE TABLE IF NOT EXISTS chunk_index (
                    sha256 TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    offset INTEGER NOT NULL,
                    length INTEGER NOT NULL,
                    PRIMARY KEY (sha256, rel_path, offset)
                );
                CREATE INDEX IF NOT EXISTS idx_chunk_sha ON chunk_index(sha256);
                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    token_hash TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_seen REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS client_sync_state (
                    rel_path TEXT PRIMARY KEY,
                    synced_sha256 TEXT NOT NULL,
                    synced_seq INTEGER NOT NULL,
                    local_mtime_ns INTEGER NOT NULL,
                    deleted INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            if self._get_meta("hub_id") is None:
                self._set_meta("hub_id", uuid.uuid4().hex)
            if self._get_meta("next_seq") is None:
                self._set_meta("next_seq", "1")
            self._conn.commit()

    def _get_meta(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else None

    def _set_meta(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            val = self._get_meta(key)
            return default if val is None else val

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self._set_meta(key, value)
            self._conn.commit()

    def hub_id(self) -> str:
        return self.get_meta("hub_id", "") or ""

    def current_seq(self) -> int:
        with self._lock:
            return int(self._get_meta("next_seq") or "1") - 1

    def _alloc_seq(self) -> int:
        seq = int(self._get_meta("next_seq") or "1")
        self._set_meta("next_seq", str(seq + 1))
        return seq

    def abs_path(self, rel_path: str) -> Path:
        norm = normalize_rel_path(rel_path)
        full = (self.notes_dir / norm).resolve()
        if full != self.notes_dir and self.notes_dir not in full.parents:
            raise ValueError(f"path escapes notes_dir: {rel_path}")
        return full

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> FileRecord:
        chunks = [ChunkMeta.from_dict(c) for c in json.loads(row["chunks_json"])]
        return FileRecord(
            rel_path=row["rel_path"],
            seq=int(row["seq"]),
            rev=int(row["rev"]),
            sha256=row["sha256"],
            size=int(row["size"]),
            mtime_ns=int(row["mtime_ns"]),
            deleted=bool(row["deleted"]),
            updated_at=float(row["updated_at"]),
            origin_device=row["origin_device"],
            chunks=chunks,
        )

    def get_file(self, rel_path: str) -> FileRecord | None:
        norm = normalize_rel_path(rel_path)
        with self._lock:
            row = self._conn.execute("SELECT * FROM files WHERE rel_path = ?", (norm,)).fetchone()
            return self._row_to_record(row) if row else None

    def list_files(self, include_deleted: bool = False) -> list[FileRecord]:
        with self._lock:
            q = "SELECT * FROM files" + ("" if include_deleted else " WHERE deleted = 0") + " ORDER BY rel_path"
            rows = self._conn.execute(q).fetchall()
            return [self._row_to_record(r) for r in rows]

    def changes_since(self, since_seq: int) -> tuple[int, list[FileRecord]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM files WHERE seq > ? ORDER BY seq ASC",
                (since_seq,),
            ).fetchall()
            return self.current_seq(), [self._row_to_record(r) for r in rows]

    def _upsert_file_record(
        self,
        rel_path: str,
        sha256: str,
        size: int,
        mtime_ns: int,
        chunks: list[ChunkMeta],
        origin_device: str,
        deleted: bool = False,
    ) -> FileRecord:
        existing = self._conn.execute("SELECT rev FROM files WHERE rel_path = ?", (rel_path,)).fetchone()
        rev = (int(existing["rev"]) + 1) if existing else 1
        seq = self._alloc_seq()
        now = time.time()
        chunks_json = json.dumps([c.to_dict() for c in chunks], separators=(",", ":"))
        self._conn.execute(
            """
            INSERT INTO files(rel_path, seq, rev, sha256, size, mtime_ns, deleted, updated_at, origin_device, chunks_json)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(rel_path) DO UPDATE SET
                seq=excluded.seq,
                rev=excluded.rev,
                sha256=excluded.sha256,
                size=excluded.size,
                mtime_ns=excluded.mtime_ns,
                deleted=excluded.deleted,
                updated_at=excluded.updated_at,
                origin_device=excluded.origin_device,
                chunks_json=excluded.chunks_json
            """,
            (rel_path, seq, rev, sha256, size, mtime_ns, 1 if deleted else 0, now, origin_device, chunks_json),
        )
        # Update chunk lookup index for live files
        self._conn.execute("DELETE FROM chunk_index WHERE rel_path = ?", (rel_path,))
        if not deleted:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO chunk_index(sha256, rel_path, offset, length)
                VALUES(?, ?, ?, ?)
                """,
                [(c.sha256, rel_path, c.offset, c.length) for c in chunks],
            )
        self._conn.commit()
        return FileRecord(rel_path, seq, rev, sha256, size, mtime_ns, deleted, now, origin_device, chunks)

    def scan_local_workspace(self) -> list[FileRecord]:
        """Scan notes_dir on disk, indexing new/modified/deleted valid note files."""
        events: list[FileRecord] = []
        disk_files: dict[str, Path] = {}
        for root, dirs, files in os.walk(self.notes_dir):
            # Prune hidden directories
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for fname in files:
                full = Path(root) / fname
                rel = full.relative_to(self.notes_dir).as_posix()
                if not is_ignored_relpath(rel):
                    disk_files[rel] = full

        with self._lock:
            existing_rows = {
                r["rel_path"]: r
                for r in self._conn.execute("SELECT rel_path, size, mtime_ns, sha256, deleted FROM files").fetchall()
            }

            for rel, full in sorted(disk_files.items()):
                try:
                    st = full.stat()
                except OSError:
                    continue
                prev = existing_rows.get(rel)
                if prev is not None and not prev["deleted"] and int(prev["mtime_ns"]) == st.st_mtime_ns and int(prev["size"]) == st.st_size:
                    continue

                ok, _ = validate_document_file(full)
                if not ok:
                    continue

                sha256, size, chunks = chunk_file(full)
                if prev is not None and not prev["deleted"] and prev["sha256"] == sha256:
                    # Only mtime changed (e.g. touch/copy); update mtime silently without bumping seq
                    self._conn.execute(
                        "UPDATE files SET mtime_ns = ?, size = ? WHERE rel_path = ?",
                        (st.st_mtime_ns, size, rel),
                    )
                    self._conn.commit()
                    continue

                rec = self._upsert_file_record(
                    rel_path=rel,
                    sha256=sha256,
                    size=size,
                    mtime_ns=st.st_mtime_ns,
                    chunks=chunks,
                    origin_device=self.device_name,
                    deleted=False,
                )
                events.append(rec)

            for rel, prev in existing_rows.items():
                if not prev["deleted"] and rel not in disk_files:
                    rec = self._upsert_file_record(
                        rel_path=rel,
                        sha256="",
                        size=0,
                        mtime_ns=0,
                        chunks=[],
                        origin_device=self.device_name,
                        deleted=True,
                    )
                    events.append(rec)

        return events

    def move_to_trash(self, rel_path: str) -> None:
        full = self.abs_path(rel_path)
        if not full.exists():
            return
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = self.trash_dir / f"{stamp}_{uuid.uuid4().hex[:6]}" / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(full), str(dest))
        except Exception:
            pass

    # --- Chunk lookup & staging ---

    def has_chunk(self, sha256: str) -> bool:
        staged = self.staging_dir / sha256
        if staged.is_file():
            return True
        with self._lock:
            rows = self._conn.execute(
                "SELECT rel_path, offset, length FROM chunk_index WHERE sha256 = ?",
                (sha256,),
            ).fetchall()
            for row in rows:
                try:
                    p = self.abs_path(row["rel_path"])
                    if not p.is_file():
                        continue
                    data = read_chunk_slice(p, int(row["offset"]), int(row["length"]))
                    if hashlib.sha256(data).hexdigest() == sha256:
                        return True
                except Exception:
                    continue
            return False

    def read_chunk_bytes(self, sha256: str) -> bytes | None:
        staged = self.staging_dir / sha256
        if staged.is_file():
            data = staged.read_bytes()
            if hashlib.sha256(data).hexdigest() == sha256:
                return data
            staged.unlink(missing_ok=True)
        with self._lock:
            rows = self._conn.execute(
                "SELECT rel_path, offset, length FROM chunk_index WHERE sha256 = ?",
                (sha256,),
            ).fetchall()
            for row in rows:
                try:
                    p = self.abs_path(row["rel_path"])
                    if not p.is_file():
                        continue
                    data = read_chunk_slice(p, int(row["offset"]), int(row["length"]))
                    if hashlib.sha256(data).hexdigest() == sha256:
                        return data
                except Exception:
                    continue
        return None

    def store_staged_chunk(self, sha256: str, data: bytes) -> None:
        actual = hashlib.sha256(data).hexdigest()
        if actual != sha256:
            raise ValueError(f"chunk hash mismatch: expected {sha256}, got {actual}")
        target = self.staging_dir / sha256
        if target.exists():
            return
        tmp = self.staging_dir / f".tmp-{uuid.uuid4().hex}"
        tmp.write_bytes(data)
        os.replace(tmp, target)

    def plan_upload(
        self,
        rel_path: str,
        parent_sha256: str,
        new_sha256: str,
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        norm = normalize_rel_path(rel_path)
        if is_ignored_relpath(norm):
            raise ValueError(f"file type not syncable: {norm}")

        with self._lock:
            existing = self.get_file(norm)
            if existing and not existing.deleted and existing.sha256 == new_sha256:
                return {
                    "status": "up_to_date",
                    "missing_hashes": [],
                    "entry": existing.to_dict(),
                }
            conflict = bool(
                existing
                and not existing.deleted
                and existing.sha256 != parent_sha256
            )

        missing: list[str] = []
        seen: set[str] = set()
        for c in chunks:
            h = str(c["sha256"])
            if h in seen:
                continue
            seen.add(h)
            if not self.has_chunk(h):
                missing.append(h)

        return {
            "status": "conflict" if conflict else "ready",
            "missing_hashes": missing,
        }

    def commit_upload(
        self,
        rel_path: str,
        parent_sha256: str,
        new_sha256: str,
        chunks: list[dict[str, Any]],
        origin_device: str,
    ) -> dict[str, Any]:
        norm = normalize_rel_path(rel_path)
        if is_ignored_relpath(norm):
            raise ValueError(f"file type not syncable: {norm}")

        chunk_objs = [ChunkMeta.from_dict(c) for c in chunks]
        with self._lock:
            existing = self.get_file(norm)
            if existing and not existing.deleted and existing.sha256 == new_sha256:
                return {"status": "up_to_date", "entry": existing.to_dict()}

            is_conflict = bool(
                existing
                and not existing.deleted
                and existing.sha256 != parent_sha256
            )
            dest_rel = conflict_filename(norm, origin_device) if is_conflict else norm
            dest_abs = self.abs_path(dest_rel)
            dest_abs.parent.mkdir(parents=True, exist_ok=True)

            tmp_file = self.staging_dir / f".assemble-{uuid.uuid4().hex}"
            full_hash = hashlib.sha256()
            total_size = 0
            try:
                with tmp_file.open("wb") as out:
                    for c in chunk_objs:
                        data = self.read_chunk_bytes(c.sha256)
                        if data is None:
                            raise FileNotFoundError(f"missing chunk {c.sha256}")
                        if len(data) != c.length:
                            raise ValueError(f"chunk length mismatch for {c.sha256}")
                        out.write(data)
                        full_hash.update(data)
                        total_size += len(data)
                    out.flush()
                    os.fsync(out.fileno())

                if full_hash.hexdigest() != new_sha256:
                    raise ValueError("assembled file SHA-256 mismatch")

                ok, reason = validate_document_file(tmp_file)
                if not ok:
                    raise ValueError(f"invalid document structure: {reason}")

                if dest_abs.exists() and not is_conflict:
                    self.move_to_trash(dest_rel)

                os.replace(tmp_file, dest_abs)
            finally:
                tmp_file.unlink(missing_ok=True)

            # Clean used staged chunks
            for c in chunk_objs:
                (self.staging_dir / c.sha256).unlink(missing_ok=True)

            st = dest_abs.stat()
            rec = self._upsert_file_record(
                rel_path=dest_rel,
                sha256=new_sha256,
                size=total_size,
                mtime_ns=st.st_mtime_ns,
                chunks=chunk_objs,
                origin_device=origin_device,
                deleted=False,
            )
            return {
                "status": "conflict" if is_conflict else "committed",
                "conflict_path": dest_rel if is_conflict else None,
                "entry": rec.to_dict(),
            }

    def commit_delete(self, rel_path: str, parent_sha256: str, origin_device: str) -> dict[str, Any]:
        norm = normalize_rel_path(rel_path)
        with self._lock:
            existing = self.get_file(norm)
            if existing is None or existing.deleted:
                return {"status": "already_deleted"}
            if parent_sha256 and existing.sha256 != parent_sha256:
                return {"status": "conflict", "entry": existing.to_dict()}
            self.move_to_trash(norm)
            rec = self._upsert_file_record(
                rel_path=norm,
                sha256="",
                size=0,
                mtime_ns=0,
                chunks=[],
                origin_device=origin_device,
                deleted=True,
            )
            return {"status": "deleted", "entry": rec.to_dict()}

    def commit_move(self, from_path: str, to_path: str, origin_device: str) -> dict[str, Any]:
        src_rel = normalize_rel_path(from_path)
        dst_rel = normalize_rel_path(to_path)
        if is_ignored_relpath(dst_rel):
            raise ValueError(f"destination extension not syncable: {dst_rel}")
        with self._lock:
            src_abs = self.abs_path(src_rel)
            dst_abs = self.abs_path(dst_rel)
            if not src_abs.exists():
                raise FileNotFoundError(f"source missing: {src_rel}")
            if dst_abs.exists():
                raise FileExistsError(f"destination exists: {dst_rel}")
            dst_abs.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src_abs, dst_abs)

            # Reindex src as deleted and dst as new file
            src_rec = self.get_file(src_rel)
            chunks = src_rec.chunks if src_rec else []
            sha256 = src_rec.sha256 if src_rec else ""
            if not sha256:
                sha256, size, chunks = chunk_file(dst_abs)
            else:
                size = dst_abs.stat().st_size
            st = dst_abs.stat()

            del_rec = self._upsert_file_record(src_rel, "", 0, 0, [], origin_device, deleted=True)
            new_rec = self._upsert_file_record(dst_rel, sha256, size, st.st_mtime_ns, chunks, origin_device, deleted=False)
            return {"status": "moved", "deleted": del_rec.to_dict(), "entry": new_rec.to_dict()}

    # --- Device Auth Tokens ---

    @staticmethod
    def hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def register_device(self, device_id: str, name: str, platform_name: str, token: str) -> None:
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO devices(device_id, name, platform, token_hash, created_at, last_seen)
                VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    name=excluded.name,
                    platform=excluded.platform,
                    token_hash=excluded.token_hash,
                    last_seen=excluded.last_seen
                """,
                (device_id, name, platform_name, self.hash_token(token), now, now),
            )
            self._conn.commit()

    def verify_token(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        th = self.hash_token(token)
        with self._lock:
            row = self._conn.execute(
                "SELECT device_id, name, platform, created_at, last_seen FROM devices WHERE token_hash = ?",
                (th,),
            ).fetchone()
            if not row:
                return None
            self._conn.execute("UPDATE devices SET last_seen = ? WHERE device_id = ?", (time.time(), row["device_id"]))
            self._conn.commit()
            return dict(row)

    def list_devices(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT device_id, name, platform, created_at, last_seen FROM devices ORDER BY last_seen DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def revoke_device(self, device_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM devices WHERE device_id = ?", (device_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # --- Client mode sync tracking ---

    def get_client_state(self, rel_path: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM client_sync_state WHERE rel_path = ?", (rel_path,)).fetchone()
            return dict(row) if row else None

    def set_client_state(self, rel_path: str, synced_sha256: str, synced_seq: int, local_mtime_ns: int, deleted: bool = False) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO client_sync_state(rel_path, synced_sha256, synced_seq, local_mtime_ns, deleted)
                VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    synced_sha256=excluded.synced_sha256,
                    synced_seq=excluded.synced_seq,
                    local_mtime_ns=excluded.local_mtime_ns,
                    deleted=excluded.deleted
                """,
                (rel_path, synced_sha256, synced_seq, local_mtime_ns, 1 if deleted else 0),
            )
            self._conn.commit()

    def list_client_states(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM client_sync_state").fetchall()
            return {r["rel_path"]: dict(r) for r in rows}
