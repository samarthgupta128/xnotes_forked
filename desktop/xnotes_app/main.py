"""XNotes Linux Desktop App (GTK3 + WebKit2 native shell + Private Cloud Sync Hub)."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

# Ensure desktop/ is importable when invoked directly
_DESKTOP_ROOT = Path(__file__).resolve().parent.parent
if str(_DESKTOP_ROOT) not in sys.path:
    sys.path.insert(0, str(_DESKTOP_ROOT))

from xnotes_sync.__main__ import default_data_dir, default_notes_dir
from xnotes_sync.client import SyncClient
from xnotes_sync.network import DEFAULT_SYNC_PORT
from xnotes_sync.server import SyncHubService
from xnotes_sync.store import normalize_rel_path
from xnotes_sync.ws import connect_ws_listener

from .doc_reader import DocumentRendererHelper, peek_document_summary
from .doc_writer import append_items_to_xnote, create_blank_xnote

UI_DIR = Path(__file__).resolve().parent / "ui"


class XNotesDesktopBackend:
    """Combines SyncHubService with local viewer/explorer APIs and optional client sync."""

    def __init__(
        self,
        notes_dir: Path,
        data_dir: Path,
        bind_host: str = "0.0.0.0",
        port: int = DEFAULT_SYNC_PORT,
    ) -> None:
        self.notes_dir = notes_dir.expanduser().resolve()
        self.data_dir = data_dir.expanduser().resolve()
        self.renderer = DocumentRendererHelper(self.data_dir)
        self.service = SyncHubService(
            notes_dir=self.notes_dir,
            data_dir=self.data_dir,
            bind_host=bind_host,
            port=port,
            extra_get=self._handle_local_get,
            extra_post=self._handle_local_post,
        )
        self.client = SyncClient(
            self.service.store,
            on_event=lambda ev: self.service.record_event("client_sync", ev),
        )
        self._client_ws_stop = threading.Event()
        self._client_ws_thread: threading.Thread | None = None

    def start(self) -> None:
        self.service.start()
        if self.client.hub_url and self.client.token:
            self._start_client_ws()

    def stop(self) -> None:
        self._client_ws_stop.set()
        self.service.stop()

    def _start_client_ws(self) -> None:
        if self._client_ws_thread and self._client_ws_thread.is_alive():
            return
        parsed = urllib.parse.urlparse(self.client.hub_url)
        host = parsed.hostname or ""
        port = parsed.port or DEFAULT_SYNC_PORT
        if not host:
            return
        self._client_ws_stop.clear()

        def _on_msg(txt: str) -> None:
            try:
                msg = json.loads(txt)
                if msg.get("type") == "change":
                    self.client.sync_once()
            except Exception:
                pass

        self._client_ws_thread = threading.Thread(
            target=connect_ws_listener,
            args=(host, port, "/api/v1/events", self.client.token, _on_msg, self._client_ws_stop),
            name="xnotes-client-ws",
            daemon=True,
        )
        self._client_ws_thread.start()

    def _check_local_token(self, handler: BaseHTTPRequestHandler, qs: dict[str, list[str]] | None = None) -> bool:
        tok = handler.headers.get("X-Local-Token") or ""
        if not tok and qs:
            tok = (qs.get("token") or [""])[0]
        return tok == self.service.local_ui_token

    def _handle_local_get(
        self,
        handler: BaseHTTPRequestHandler,
        path: str,
        parsed: urllib.parse.ParseResult,
    ) -> bool:
        static_map = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/index.html": ("index.html", "text/html; charset=utf-8"),
            "/app.css": ("app.css", "text/css; charset=utf-8"),
            "/renderer.js": ("renderer.js", "application/javascript; charset=utf-8"),
            "/app.js": ("app.js", "application/javascript; charset=utf-8"),
        }
        if path in static_map:
            fname, ctype = static_map[path]
            body = (UI_DIR / fname).read_bytes()
            handler._send_bytes(200, body, content_type=ctype)
            return True

        if path == "/api/local/bootstrap":
            handler._send_json(200, {"local_token": self.service.local_ui_token})
            return True

        qs = urllib.parse.parse_qs(parsed.query)
        if path.startswith("/api/local/") and not self._check_local_token(handler, qs):
            handler._send_json(401, {"error": "invalid local UI token"})
            return True

        try:
            if path == "/api/local/library":
                self.service.store.scan_local_workspace()
                recs = self.service.store.list_files(include_deleted=False)
                files = []
                for r in recs:
                    abs_p = self.service.store.abs_path(r.rel_path)
                    if not abs_p.is_file():
                        continue
                    summary = peek_document_summary(abs_p)
                    summary["rel_path"] = r.rel_path
                    summary["sha256"] = r.sha256
                    summary["rev"] = r.rev
                    files.append(summary)
                st = self.service.status_payload()
                ts = st["tailscale"]
                handler._send_json(
                    200,
                    {
                        "notes_dir": str(self.notes_dir),
                        "files": files,
                        "client_configured": bool(self.client.hub_url and self.client.token),
                        "cloud_summary": {
                            "tailscale_ip": ts["self_ips"][0] if ts["running"] and ts["self_ips"] else "",
                            "lan_ip": st["lan_ips"][0] if st["lan_ips"] else "",
                        },
                    },
                )
                return True

            if path == "/api/local/document":
                rel = (qs.get("path") or [""])[0]
                abs_p = self.service.store.abs_path(rel)
                doc = self.renderer.load_document(abs_p, normalize_rel_path(rel))
                handler._send_json(200, doc)
                return True

            if path == "/api/local/asset":
                rel = (qs.get("path") or [""])[0]
                asset = (qs.get("asset") or [""])[0]
                abs_p = self.service.store.abs_path(rel)
                data, mime = self.renderer.read_bundle_asset(abs_p, asset)
                handler._send_bytes(200, data, content_type=mime)
                return True

            if path == "/api/local/pdf-page":
                rel = (qs.get("path") or [""])[0]
                page_idx = int((qs.get("page") or ["0"])[0])
                dpi = int((qs.get("dpi") or ["150"])[0])
                abs_p = self.service.store.abs_path(rel)
                rec = self.service.store.get_file(rel)
                sha = rec.sha256 if rec else str(abs_p.stat().st_mtime_ns)
                png = self.renderer.render_pdf_page_png(abs_p, sha, page_idx, dpi=dpi)
                handler._send_bytes(200, png, content_type="image/png")
                return True

            if path == "/api/local/cloud":
                handler._send_json(
                    200,
                    {
                        "status": self.service.status_payload(),
                        "pairing": self.service.ensure_pairing_code(force_new=False),
                        "remote_hub_url": self.client.hub_url,
                    },
                )
                return True
        except FileNotFoundError as exc:
            handler._send_json(404, {"error": str(exc)})
            return True
        except Exception as exc:
            handler._send_json(500, {"error": str(exc)})
            return True

        return False

    def _handle_local_post(self, handler: BaseHTTPRequestHandler, path: str, body: dict[str, Any]) -> bool:
        if not path.startswith("/api/local/"):
            return False
        if not self._check_local_token(handler):
            handler._send_json(401, {"error": "invalid local UI token"})
            return True

        try:
            if path == "/api/local/new-note":
                raw_name = str(body.get("name") or "Untitled").strip()
                folder = str(body.get("folder") or "").strip().strip("/")
                pattern = str(body.get("pattern") or "lines")
                text = str(body.get("text") or "")
                fname = raw_name if raw_name.lower().endswith(".xnote") else f"{raw_name}.xnote"
                rel = f"{folder}/{fname}" if folder else fname
                norm = normalize_rel_path(rel)
                abs_p = self.service.store.abs_path(norm)
                if abs_p.exists():
                    stem = abs_p.stem
                    abs_p = abs_p.with_name(f"{stem}-{int(time.time())}.xnote")
                    norm = abs_p.relative_to(self.notes_dir).as_posix()
                create_blank_xnote(abs_p, pattern=pattern, initial_text=text)
                events = self.service.store.scan_local_workspace()
                for ev in events:
                    self.service.broadcast_change(ev.to_dict())
                handler._send_json(200, {"ok": True, "rel_path": norm})
                return True

            if path == "/api/local/annotate":
                rel = normalize_rel_path(str(body.get("path") or ""))
                pages_map = body.get("pages") or {}
                abs_p = self.service.store.abs_path(rel)
                for pg_str, items in pages_map.items():
                    if items:
                        append_items_to_xnote(abs_p, int(pg_str), list(items))
                events = self.service.store.scan_local_workspace()
                for ev in events:
                    self.service.broadcast_change(ev.to_dict())
                handler._send_json(200, {"ok": True})
                return True

            if path == "/api/local/new-pair-code":
                pair = self.service.ensure_pairing_code(force_new=True)
                handler._send_json(200, pair)
                return True

            if path == "/api/local/revoke-device":
                dev_id = str(body.get("device_id") or "")
                ok = self.service.store.revoke_device(dev_id)
                handler._send_json(200, {"ok": ok})
                return True

            if path == "/api/local/pair-remote":
                hub_url = str(body.get("hub_url") or "").strip()
                code = str(body.get("code") or "").strip()
                self.client.pair(hub_url, code, platform_name="linux")
                self._start_client_ws()
                report = self.client.sync_once()
                handler._send_json(200, {"ok": True, "report": report.to_dict()})
                return True

            if path == "/api/local/sync-now":
                report = self.client.sync_once()
                handler._send_json(200, {"ok": True, "report": report.to_dict()})
                return True
        except Exception as exc:
            handler._send_json(400, {"error": str(exc)})
            return True

        return False


def install_desktop_entry(notes_dir: Path, port: int) -> Path:
    apps_dir = Path.home() / ".local" / "share" / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    desktop_file = apps_dir / "xnotes-desktop.desktop"
    main_py = Path(__file__).resolve()
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=XNotes\n"
        "Comment=View and sync XNotes across Tailscale and Wi-Fi\n"
        f"Exec={sys.executable} {main_py} --notes-dir \"{notes_dir}\" --port {port}\n"
        "Icon=accessories-text-editor\n"
        "Terminal=false\n"
        "Categories=Office;Utility;\n"
    )
    desktop_file.write_text(content, encoding="utf-8")
    return desktop_file


def launch_gtk_window(url: str, title: str = "XNotes", auto_close_ms: int = 0) -> None:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2

    win = Gtk.Window(title=title)
    win.set_default_size(1280, 840)

    webview = WebKit2.WebView()
    settings = webview.get_settings()
    settings.set_enable_developer_extras(True)
    settings.set_javascript_can_access_clipboard(True)
    webview.load_uri(url)

    win.add(webview)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()

    if auto_close_ms > 0:
        GLib.timeout_add(auto_close_ms, Gtk.main_quit)

    Gtk.main()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="XNotes Linux Desktop App")
    p.add_argument("--notes-dir", type=Path, default=default_notes_dir())
    p.add_argument("--data-dir", type=Path, default=default_data_dir())
    p.add_argument("--bind", default="0.0.0.0")
    p.add_argument("--port", type=int, default=DEFAULT_SYNC_PORT)
    p.add_argument("--browser", action="store_true", help="Open in default web browser instead of GTK WebKit window")
    p.add_argument("--headless", action="store_true", help="Run server without opening a GUI window")
    p.add_argument("--auto-close-ms", type=int, default=0, help="Auto-close GTK window after N ms (for smoke tests)")
    p.add_argument("--install-desktop", action="store_true", help="Install ~/.local/share/applications/xnotes-desktop.desktop")
    args = p.parse_args(argv)

    if args.install_desktop:
        df = install_desktop_entry(args.notes_dir.expanduser().resolve(), args.port)
        print(f"Installed desktop entry: {df}")
        return 0

    backend = XNotesDesktopBackend(args.notes_dir, args.data_dir, bind_host=args.bind, port=args.port)
    backend.start()
    local_url = f"http://127.0.0.1:{backend.service.port}/"

    try:
        if args.headless:
            stop = False

            def _sig(_s: int, _f: object) -> None:
                nonlocal stop
                stop = True

            signal.signal(signal.SIGINT, _sig)
            signal.signal(signal.SIGTERM, _sig)
            print(f"XNotes headless backend listening on {local_url}")
            while not stop:
                time.sleep(0.5)
        elif args.browser:
            webbrowser.open(local_url)
            print(f"Opened {local_url}. Press Ctrl+C to exit.")
            while True:
                time.sleep(0.5)
        else:
            launch_gtk_window(local_url, auto_close_ms=args.auto_close_ms)
    except KeyboardInterrupt:
        pass
    finally:
        backend.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
