"""Threaded HTTP/WebSocket Private Cloud Sync Server for XNotes."""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .network import (
    DEFAULT_DISCOVERY_PORT,
    DEFAULT_SYNC_PORT,
    LanDiscoveryBeacon,
    build_pair_uri,
    device_name,
    generate_pairing_code,
    get_lan_ips,
    get_tailscale_info,
)
from .qr import qr_svg
from .store import SyncStore
from .watcher import WorkspaceWatcher
from .ws import WebSocketClientHub, compute_accept_key, encode_frame, read_frame

MAX_JSON_BODY = 32 * 1024 * 1024
PAIR_TTL_SEC = 600.0


class SyncHubService:
    """Coordinates SyncStore, WorkspaceWatcher, LAN Beacon, Pairing, and HTTP/WS server."""

    def __init__(
        self,
        notes_dir: Path,
        data_dir: Path,
        bind_host: str = "0.0.0.0",
        port: int = DEFAULT_SYNC_PORT,
        discovery_port: int = DEFAULT_DISCOVERY_PORT,
        enable_beacon: bool = True,
        extra_get: Callable[[BaseHTTPRequestHandler, str, urllib.parse.ParseResult], bool] | None = None,
        extra_post: Callable[[BaseHTTPRequestHandler, str, dict[str, Any]], bool] | None = None,
    ) -> None:
        self.dev_name = device_name()
        self.store = SyncStore(notes_dir, data_dir, self.dev_name)
        self.bind_host = bind_host
        self.port = port
        self.discovery_port = discovery_port
        self.enable_beacon = enable_beacon
        self.extra_get = extra_get
        self.extra_post = extra_post

        self.ws_hub = WebSocketClientHub()
        self.local_ui_token = secrets.token_urlsafe(24)
        self._pairing_lock = threading.Lock()
        self._pairing_code: str = ""
        self._pairing_expires_at: float = 0.0
        self._recent_events: list[dict[str, Any]] = []
        self._events_lock = threading.Lock()

        self.watcher = WorkspaceWatcher(
            self.store,
            poll_interval=1.2,
            debounce_sec=0.7,
            on_changes=self._on_local_changes,
        )
        self.beacon: LanDiscoveryBeacon | None = None
        if enable_beacon:
            self.beacon = LanDiscoveryBeacon(
                port=self.port,
                discovery_port=self.discovery_port,
                hub_id=self.store.hub_id(),
                name=self.dev_name,
                is_hub=True,
            )

        self._httpd: ThreadingHTTPServer | None = None
        self._serve_thread: threading.Thread | None = None

    def start(self) -> None:
        self.store.scan_local_workspace()
        self.watcher.start()
        if self.beacon:
            self.beacon.start()

        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _is_loopback(self) -> bool:
                ip = self.client_address[0]
                return ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

            def _send_bytes(
                self,
                status: int,
                body: bytes,
                content_type: str = "application/json; charset=utf-8",
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _send_json(self, status: int, payload: Any) -> None:
                raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                self._send_bytes(status, raw)

            def _read_body(self) -> bytes:
                length = int(self.headers.get("Content-Length") or "0")
                if length < 0 or length > MAX_JSON_BODY:
                    raise ValueError("payload too large")
                return self.rfile.read(length) if length > 0 else b""

            def _read_json(self) -> dict[str, Any]:
                raw = self._read_body()
                if not raw:
                    return {}
                return json.loads(raw.decode("utf-8"))

            def _bearer_token(self) -> str:
                auth = self.headers.get("Authorization") or ""
                if auth.lower().startswith("bearer "):
                    return auth[7:].strip()
                return ""

            def _auth_sync_peer(self) -> dict[str, Any] | None:
                tok = self._bearer_token()
                if tok and hmac.compare_digest(tok, service.local_ui_token) and self._is_loopback():
                    return {"device_id": "local-ui", "name": service.dev_name, "platform": "linux-local"}
                return service.store.verify_token(tok)

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path

                # WebSocket upgrade endpoint
                if path == "/api/v1/events":
                    self._handle_websocket(parsed)
                    return

                # Public minimal health check
                if path == "/api/v1/health":
                    self._send_json(
                        200,
                        {
                            "service": "xnotes-sync",
                            "protocol_version": 1,
                            "hub_id": service.store.hub_id(),
                            "device_name": service.dev_name,
                            "requires_auth": True,
                        },
                    )
                    return

                # Local desktop UI extensions (loopback only)
                if not path.startswith("/api/v1/"):
                    if not self._is_loopback():
                        self._send_json(403, {"error": "local UI is loopback-only"})
                        return
                    if service.extra_get and service.extra_get(self, path, parsed):
                        return
                    self._send_json(404, {"error": "not found"})
                    return

                # Authenticated Sync v1 GET routes
                peer = self._auth_sync_peer()
                if peer is None:
                    self._send_json(401, {"error": "unauthorized"})
                    return

                try:
                    self._handle_sync_get(path, parsed, peer)
                except FileNotFoundError as exc:
                    self._send_json(404, {"error": str(exc)})
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"error": str(exc)})

            def do_POST(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path

                if path == "/api/v1/pair":
                    try:
                        body = self._read_json()
                        code = str(body.get("code") or "").strip()
                        dev_id = str(body.get("device_id") or "").strip() or secrets.token_hex(12)
                        dev_name = str(body.get("device_name") or "unknown").strip()[:64]
                        plat = str(body.get("platform") or "unknown").strip()[:32]
                        token = service.redeem_pairing_code(code, dev_id, dev_name, plat)
                        if not token:
                            self._send_json(403, {"error": "invalid or expired pairing code"})
                            return
                        service.record_event("device_paired", {"device": dev_name, "platform": plat})
                        self._send_json(
                            200,
                            {
                                "token": token,
                                "hub_id": service.store.hub_id(),
                                "hub_name": service.dev_name,
                                "device_id": dev_id,
                            },
                        )
                    except Exception as exc:
                        self._send_json(400, {"error": str(exc)})
                    return

                if not path.startswith("/api/v1/"):
                    if not self._is_loopback():
                        self._send_json(403, {"error": "local UI is loopback-only"})
                        return
                    try:
                        body = self._read_json()
                    except Exception as exc:
                        self._send_json(400, {"error": str(exc)})
                        return
                    if service.extra_post and service.extra_post(self, path, body):
                        return
                    self._send_json(404, {"error": "not found"})
                    return

                peer = self._auth_sync_peer()
                if peer is None:
                    self._send_json(401, {"error": "unauthorized"})
                    return

                try:
                    body = self._read_json()
                    self._handle_sync_post(path, body, peer)
                except FileNotFoundError as exc:
                    self._send_json(404, {"error": str(exc)})
                except FileExistsError as exc:
                    self._send_json(409, {"error": str(exc)})
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(500, {"error": str(exc)})

            def do_PUT(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                peer = self._auth_sync_peer()
                if peer is None:
                    self._send_json(401, {"error": "unauthorized"})
                    return
                if path.startswith("/api/v1/chunks/"):
                    sha = path.split("/api/v1/chunks/", 1)[1].strip()
                    try:
                        raw = self._read_body()
                        if (self.headers.get("Content-Encoding") or "").lower() == "gzip":
                            raw = gzip.decompress(raw)
                        service.store.store_staged_chunk(sha, raw)
                        self._send_json(200, {"ok": True, "sha256": sha, "size": len(raw)})
                    except Exception as exc:
                        self._send_json(400, {"error": str(exc)})
                    return
                self._send_json(404, {"error": "not found"})

            def _handle_sync_get(self, path: str, parsed: urllib.parse.ParseResult, peer: dict[str, Any]) -> None:
                qs = urllib.parse.parse_qs(parsed.query)
                if path == "/api/v1/status":
                    self._send_json(200, service.status_payload())
                    return

                if path == "/api/v1/changes":
                    since = int((qs.get("since") or ["0"])[0])
                    cur_seq, records = service.store.changes_since(since)
                    self._send_json(
                        200,
                        {
                            "current_seq": cur_seq,
                            "changes": [r.to_dict(include_chunks=False) for r in records],
                        },
                    )
                    return

                if path == "/api/v1/files":
                    records = service.store.list_files(include_deleted=False)
                    self._send_json(
                        200,
                        {
                            "current_seq": service.store.current_seq(),
                            "files": [r.to_dict(include_chunks=False) for r in records],
                        },
                    )
                    return

                if path == "/api/v1/files/chunks":
                    rel = (qs.get("path") or [""])[0]
                    rec = service.store.get_file(rel)
                    if rec is None or rec.deleted:
                        raise FileNotFoundError(f"file not found: {rel}")
                    self._send_json(200, rec.to_dict(include_chunks=True))
                    return

                if path == "/api/v1/files/raw":
                    rel = (qs.get("path") or [""])[0]
                    abs_p = service.store.abs_path(rel)
                    if not abs_p.is_file():
                        raise FileNotFoundError(f"file not found: {rel}")
                    data = abs_p.read_bytes()
                    self._send_bytes(200, data, content_type="application/octet-stream")
                    return

                if path.startswith("/api/v1/chunks/"):
                    sha = path.split("/api/v1/chunks/", 1)[1].strip()
                    data = service.store.read_chunk_bytes(sha)
                    if data is None:
                        raise FileNotFoundError(f"chunk not found: {sha}")
                    self._send_bytes(200, data, content_type="application/octet-stream")
                    return

                self._send_json(404, {"error": "not found"})

            def _handle_sync_post(self, path: str, body: dict[str, Any], peer: dict[str, Any]) -> None:
                origin = str(body.get("origin_device") or peer.get("name") or "peer")

                if path == "/api/v1/sync/plan":
                    res = service.store.plan_upload(
                        rel_path=str(body["path"]),
                        parent_sha256=str(body.get("parent_sha256") or ""),
                        new_sha256=str(body["new_sha256"]),
                        chunks=list(body.get("chunks") or []),
                    )
                    self._send_json(200, res)
                    return

                if path == "/api/v1/chunks/batch":
                    chunks_map = body.get("chunks") or {}
                    saved = 0
                    for sha, b64 in chunks_map.items():
                        raw = gzip.decompress(base64.b64decode(b64))
                        service.store.store_staged_chunk(str(sha), raw)
                        saved += 1
                    self._send_json(200, {"ok": True, "stored": saved})
                    return

                if path == "/api/v1/chunks/fetch":
                    hashes = list(body.get("hashes") or [])
                    out: dict[str, str] = {}
                    for h in hashes:
                        data = service.store.read_chunk_bytes(str(h))
                        if data is not None:
                            out[str(h)] = base64.b64encode(gzip.compress(data, compresslevel=3)).decode("ascii")
                    self._send_json(200, {"chunks": out})
                    return

                if path == "/api/v1/sync/commit":
                    res = service.store.commit_upload(
                        rel_path=str(body["path"]),
                        parent_sha256=str(body.get("parent_sha256") or ""),
                        new_sha256=str(body["new_sha256"]),
                        chunks=list(body.get("chunks") or []),
                        origin_device=origin,
                    )
                    entry = res.get("entry")
                    if entry and res["status"] in ("committed", "conflict"):
                        service.broadcast_change(entry)
                    self._send_json(200, res)
                    return

                if path == "/api/v1/files/delete":
                    res = service.store.commit_delete(
                        rel_path=str(body["path"]),
                        parent_sha256=str(body.get("parent_sha256") or ""),
                        origin_device=origin,
                    )
                    entry = res.get("entry")
                    if entry and res["status"] == "deleted":
                        service.broadcast_change(entry)
                    self._send_json(200, res)
                    return

                if path == "/api/v1/files/move":
                    res = service.store.commit_move(
                        from_path=str(body["from_path"]),
                        to_path=str(body["to_path"]),
                        origin_device=origin,
                    )
                    if res.get("deleted"):
                        service.broadcast_change(res["deleted"])
                    if res.get("entry"):
                        service.broadcast_change(res["entry"])
                    self._send_json(200, res)
                    return

                self._send_json(404, {"error": "not found"})

            def _handle_websocket(self, parsed: urllib.parse.ParseResult) -> None:
                qs = urllib.parse.parse_qs(parsed.query)
                tok = self._bearer_token() or (qs.get("token") or [""])[0]
                is_local = self._is_loopback() and tok and hmac.compare_digest(tok, service.local_ui_token)
                peer = {"name": "local-ui"} if is_local else service.store.verify_token(tok)
                if peer is None:
                    self._send_json(401, {"error": "unauthorized"})
                    return

                ws_key = self.headers.get("Sec-WebSocket-Key")
                if not ws_key:
                    self._send_json(400, {"error": "missing Sec-WebSocket-Key"})
                    return

                accept = compute_accept_key(ws_key)
                resp = (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n"
                    "\r\n"
                ).encode("ascii")
                self.wfile.write(resp)
                self.wfile.flush()

                sock = self.connection
                service.ws_hub.add(sock)
                try:
                    sock.sendall(
                        encode_frame(
                            json.dumps(
                                {
                                    "type": "hello",
                                    "hub_id": service.store.hub_id(),
                                    "current_seq": service.store.current_seq(),
                                }
                            ).encode("utf-8")
                        )
                    )
                    while True:
                        frame = read_frame(sock)
                        if frame is None:
                            break
                        opcode, payload = frame
                        if opcode == 0x8:
                            break
                        if opcode == 0x9:
                            sock.sendall(encode_frame(payload, opcode=0xA))
                except OSError:
                    pass
                finally:
                    service.ws_hub.remove(sock)
                    self.close_connection = True

        ThreadingHTTPServer.allow_reuse_address = True
        ThreadingHTTPServer.daemon_threads = True
        self._httpd = ThreadingHTTPServer((self.bind_host, self.port), Handler)
        self.port = self._httpd.server_address[1]
        if self.beacon:
            self.beacon.port = self.port
        self._serve_thread = threading.Thread(target=self._httpd.serve_forever, name="xnotes-httpd", daemon=True)
        self._serve_thread.start()

    def stop(self) -> None:
        self.watcher.stop()
        if self.beacon:
            self.beacon.stop()
        self.ws_hub.close_all()
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        self.store.close()

    # --- Pairing & status ---

    def ensure_pairing_code(self, force_new: bool = False) -> dict[str, Any]:
        with self._pairing_lock:
            now = time.time()
            if force_new or not self._pairing_code or now >= self._pairing_expires_at:
                self._pairing_code = generate_pairing_code()
                self._pairing_expires_at = now + PAIR_TTL_SEC
            code = self._pairing_code
            expires_in = max(0, int(self._pairing_expires_at - now))

        ts = get_tailscale_info(timeout=1.5)
        lans = get_lan_ips()
        uri = build_pair_uri(self.port, code, ts, lans)
        return {
            "code": code,
            "expires_in_sec": expires_in,
            "pair_uri": uri,
            "qr_svg": qr_svg(uri, module_px=5, border=3),
            "tailscale_url": f"http://{ts.self_ips[0]}:{self.port}" if ts.running and ts.self_ips else "",
            "magic_dns_url": f"http://{ts.self_dns_name}:{self.port}" if ts.running and ts.self_dns_name else "",
            "lan_urls": [f"http://{ip}:{self.port}" for ip in lans],
        }

    def redeem_pairing_code(self, code: str, device_id: str, device_name_str: str, platform_name: str) -> str | None:
        with self._pairing_lock:
            if not self._pairing_code or time.time() > self._pairing_expires_at:
                return None
            if not hmac.compare_digest(code, self._pairing_code):
                return None
        token = secrets.token_urlsafe(32)
        self.store.register_device(device_id, device_name_str, platform_name, token)
        return token

    def record_event(self, kind: str, detail: dict[str, Any]) -> None:
        ev = {"type": kind, "ts": time.time(), **detail}
        with self._events_lock:
            self._recent_events.insert(0, ev)
            del self._recent_events[40:]
        self.ws_hub.broadcast_text(json.dumps(ev, separators=(",", ":")))

    def broadcast_change(self, entry: dict[str, Any]) -> None:
        self.record_event("change", {"entry": entry})

    def _on_local_changes(self, records: list[Any]) -> None:
        for rec in records:
            self.broadcast_change(rec.to_dict())

    def status_payload(self) -> dict[str, Any]:
        ts = get_tailscale_info(timeout=1.5)
        lans = get_lan_ips()
        files = self.store.list_files(include_deleted=False)
        total_bytes = sum(f.size for f in files)
        with self._events_lock:
            recent = list(self._recent_events[:20])
        return {
            "hub_id": self.store.hub_id(),
            "device_name": self.dev_name,
            "notes_dir": str(self.store.notes_dir),
            "port": self.port,
            "current_seq": self.store.current_seq(),
            "note_count": len(files),
            "total_bytes": total_bytes,
            "ws_clients": self.ws_hub.count(),
            "tailscale": ts.to_dict(),
            "lan_ips": lans,
            "paired_devices": self.store.list_devices(),
            "discovered_hubs": self.beacon.discovered_hubs() if self.beacon else [],
            "recent_events": recent,
        }
