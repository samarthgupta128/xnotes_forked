"""XNotes Desktop Linux App (GTK3 + WebKit2 native shell + Read-Only Sync Mirror)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

# Ensure app root is importable when invoked directly
_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from xnotes_sync.__main__ import (
    default_bind_host,
    default_data_dir,
    default_notes_dir,
    default_sync_port,
)
from xnotes_sync.client import SyncClient
from xnotes_sync.server import SyncHubService
from xnotes_sync.store import normalize_rel_path
from xnotes_sync.ws import connect_ws_listener

from xnotes_app import __version__
from xnotes_app.doc_reader import (
    DocumentRendererHelper,
    list_workspace_folders,
    parse_pdf_outline,
    peek_document_summary,
)
from xnotes_app.exporter import HAS_CAIRO, HAS_RSVG, export_document_bytes, render_document_thumbnail_png
from xnotes_app.search_index import SearchIndex, extract_document_text_pages

UI_DIR = Path(__file__).resolve().parent / "ui"


class XNotesDesktopBackend:
    """Combines SyncHubService with read-only local viewer, FTS5 search, thumbnails, and export APIs."""

    def __init__(
        self,
        notes_dir: Path,
        data_dir: Path,
        bind_host: str = "0.0.0.0",
        port: int = 8420,
        read_only: bool = True,
    ) -> None:
        self.notes_dir = notes_dir.expanduser().resolve()
        self.data_dir = data_dir.expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        # Strict read-only mirror enforced regardless of caller flag
        self.read_only = True
        self.local_state_path = self.data_dir / "local_state.json"
        self.renderer = DocumentRendererHelper(self.data_dir)
        self.search_index = SearchIndex(self.data_dir)
        self._index_lock = threading.Lock()
        self._indexing = False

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
            read_only=True,
        )
        self._client_ws_stop = threading.Event()
        self._client_ws_thread: threading.Thread | None = None

    def start(self) -> None:
        self.service.start()
        self._schedule_index_refresh()
        if self.client.hub_url and self.client.token:
            self._start_client_ws()

    def stop(self) -> None:
        self._client_ws_stop.set()
        self.service.stop()
        self.search_index.close()

    def _schedule_index_refresh(self) -> None:
        with self._index_lock:
            if self._indexing:
                return
            self._indexing = True

        def _worker() -> None:
            try:
                recs = self.service.store.list_files(include_deleted=False)
                items = [(r.rel_path, r.sha256, self.service.store.abs_path(r.rel_path)) for r in recs]
                self.search_index.sync_records(items)
            except Exception:
                pass
            finally:
                with self._index_lock:
                    self._indexing = False

        threading.Thread(target=_worker, name="xnotes-fts-index", daemon=True).start()

    def _start_client_ws(self) -> None:
        if self._client_ws_thread and self._client_ws_thread.is_alive():
            return
        parsed = urllib.parse.urlparse(self.client.hub_url)
        host = parsed.hostname or ""
        port = parsed.port or 8420
        if not host:
            return
        self._client_ws_stop.clear()

        def _on_msg(txt: str) -> None:
            try:
                msg = json.loads(txt)
                if msg.get("type") == "change":
                    self.client.sync_once()
                    self._schedule_index_refresh()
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

    def _read_local_state(self) -> dict[str, Any]:
        if not self.local_state_path.is_file():
            return {}
        try:
            data = json.loads(self.local_state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write_local_state(self, state_obj: dict[str, Any]) -> None:
        tmp = self.local_state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state_obj, indent=2), encoding="utf-8")
        os.replace(tmp, self.local_state_path)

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
            "/xnotes.svg": ("xnotes.svg", "image/svg+xml"),
        }
        if path in static_map:
            fname, ctype = static_map[path]
            body = (UI_DIR / fname).read_bytes()
            handler._send_bytes(200, body, content_type=ctype)
            return True

        if path == "/api/local/bootstrap":
            handler._send_json(
                200,
                {"local_token": self.service.local_ui_token, "read_only": self.read_only, "version": __version__},
            )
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
                self._schedule_index_refresh()
                st = self.service.status_payload()
                ts = st["tailscale"]
                handler._send_json(
                    200,
                    {
                        "notes_dir": str(self.notes_dir),
                        "folders": list_workspace_folders(self.notes_dir),
                        "files": files,
                        "read_only": self.read_only,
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

            if path == "/api/local/thumbnail":
                rel = (qs.get("path") or [""])[0]
                width = max(120, min(600, int((qs.get("width") or ["300"])[0])))
                norm = normalize_rel_path(rel)
                abs_p = self.service.store.abs_path(norm)
                rec = self.service.store.get_file(norm)
                sha = rec.sha256 if rec else str(abs_p.stat().st_mtime_ns)
                png = render_document_thumbnail_png(self.renderer, abs_p, norm, sha, width=width)
                handler._send_bytes(200, png, content_type="image/png")
                return True

            if path == "/api/local/search":
                q = (qs.get("q") or [""])[0]
                results = self.search_index.search(q)
                handler._send_json(200, {"query": q, "results": results})
                return True

            if path == "/api/local/doc-text":
                rel = (qs.get("path") or [""])[0]
                abs_p = self.service.store.abs_path(rel)
                handler._send_json(200, {"path": normalize_rel_path(rel), "pages": extract_document_text_pages(abs_p)})
                return True

            if path == "/api/local/pdf-outline":
                rel = (qs.get("path") or [""])[0]
                norm = normalize_rel_path(rel)
                abs_p = self.service.store.abs_path(norm)
                outline: list[dict[str, Any]] = []
                if abs_p.suffix.lower() == ".pdf":
                    outline = parse_pdf_outline(abs_p)
                else:
                    rec = self.service.store.get_file(norm)
                    sha = rec.sha256 if rec else str(abs_p.stat().st_mtime_ns)
                    try:
                        pdf_p = self.renderer._ensure_source_pdf(abs_p, sha)
                        outline = parse_pdf_outline(pdf_p)
                    except Exception:
                        outline = []
                handler._send_json(200, {"path": norm, "outline": outline})
                return True

            if path == "/api/local/local-state":
                handler._send_json(200, {"state": self._read_local_state()})
                return True

            if path == "/api/local/export":
                rel = (qs.get("path") or [""])[0]
                norm = normalize_rel_path(rel)
                abs_p = self.service.store.abs_path(norm)
                rec = self.service.store.get_file(norm)
                sha = rec.sha256 if rec else str(abs_p.stat().st_mtime_ns)
                fmt = (qs.get("format") or ["pdf"])[0]
                pages_spec = (qs.get("pages") or [""])[0]
                include_tape = (qs.get("include_tape") or ["0"])[0] in ("1", "true", "yes")
                adapt_ink = (qs.get("adapt_ink") or ["0"])[0] in ("1", "true", "yes")
                paper_mode = (qs.get("paper_mode") or ["light"])[0]
                pdf_preset = (qs.get("pdf_preset") or ["original"])[0]
                blob, mime = export_document_bytes(
                    self.renderer,
                    abs_p,
                    norm,
                    sha,
                    fmt=fmt,
                    pages_spec=pages_spec,
                    include_tape=include_tape,
                    adapt_ink=adapt_ink,
                    paper_mode=paper_mode,
                    pdf_preset=pdf_preset,
                )
                ext = "png" if fmt.lower() == "png" else "pdf"
                handler._send_bytes(
                    200,
                    blob,
                    content_type=mime,
                    extra_headers={"Content-Disposition": f'attachment; filename="{abs_p.stem}.{ext}"'},
                )
                return True

            if path == "/api/local/diagnostics":
                handler._send_json(
                    200,
                    {
                        "version": __version__,
                        "read_only": self.read_only,
                        "indexed_docs": self.search_index.count(),
                        "cairo": HAS_CAIRO,
                        "pdftoppm": shutil.which("pdftoppm") is not None,
                        "pdftotext": shutil.which("pdftotext") is not None,
                        "rsvg_convert": HAS_RSVG,
                    },
                )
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
            if path in ("/api/local/new-note", "/api/local/annotate"):
                handler._send_json(403, {"error": "Desktop viewer is read-only (one-way mirror)"})
                return True

            if path == "/api/local/local-state":
                st_obj = body.get("state")
                if not isinstance(st_obj, dict):
                    handler._send_json(400, {"error": "state must be an object"})
                    return True
                self._write_local_state(st_obj)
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
                self._schedule_index_refresh()
                handler._send_json(200, {"ok": True, "report": report.to_dict()})
                return True

            if path == "/api/local/sync-now":
                report = self.client.sync_once()
                self._schedule_index_refresh()
                handler._send_json(200, {"ok": True, "report": report.to_dict()})
                return True

            if path == "/api/local/on-open-sync":
                events = self.service.store.scan_local_workspace()
                for ev in events:
                    self.service.broadcast_change(ev.to_dict())
                self.service.record_event("sync_request", {"reason": "app_open"})
                report_dict = None
                if self.client.hub_url and self.client.token:
                    report_dict = self.client.sync_once().to_dict()
                self._schedule_index_refresh()
                handler._send_json(200, {"ok": True, "local_changes": len(events), "report": report_dict})
                return True
        except Exception as exc:
            handler._send_json(400, {"error": str(exc)})
            return True

        return False


def install_desktop_entry(notes_dir: Path, port: int, bind_host: str = "0.0.0.0") -> Path:
    icons_dir = Path.home() / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps"
    icons_dir.mkdir(parents=True, exist_ok=True)
    icon_src = UI_DIR / "xnotes.svg"
    if icon_src.is_file():
        shutil.copy2(icon_src, icons_dir / "xnotes-desktop.svg")

    apps_dir = Path.home() / ".local" / "share" / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    desktop_file = apps_dir / "xnotes-desktop.desktop"
    launcher = _APP_ROOT / "xnotes-linux"
    exec_line = (
        f'"{launcher}" --notes-dir "{notes_dir}" --bind "{bind_host}" --port {port}'
        if launcher.is_file()
        else f'env PYTHONPATH="{_APP_ROOT}" "{sys.executable}" -m xnotes_app.main --notes-dir "{notes_dir}" --bind "{bind_host}" --port {port}'
    )
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=XNotes Desktop\n"
        "GenericName=Note Viewer\n"
        "Comment=Read-only desktop viewer and FastCDC Tailscale/LAN sync mirror for XNotes\n"
        f"Exec={exec_line}\n"
        "Icon=xnotes-desktop\n"
        "StartupWMClass=xnotes-desktop\n"
        "Terminal=false\n"
        "Categories=Office;Utility;\n"
    )
    desktop_file.write_text(content, encoding="utf-8")
    return desktop_file


def is_backend_running(port: int) -> bool:
    if port <= 0:
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=0.8) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("service") == "xnotes-sync"
    except Exception:
        return False


def launch_gtk_window(url: str, title: str = "XNotes Desktop", auto_close_ms: int = 0) -> None:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2

    GLib.set_prgname("xnotes-desktop")
    GLib.set_application_name("XNotes Desktop")

    win = Gtk.Window(title=title)
    win.set_default_size(1280, 840)
    icon_path = UI_DIR / "xnotes.svg"
    if icon_path.is_file():
        try:
            win.set_icon_from_file(str(icon_path))
        except Exception:
            pass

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
    p = argparse.ArgumentParser(description="XNotes Desktop — Read-only viewer and sync mirror")
    p.add_argument("--version", action="version", version=f"XNotes Desktop {__version__}")
    p.add_argument("--notes-dir", type=Path, default=default_notes_dir())
    p.add_argument("--data-dir", type=Path, default=default_data_dir())
    p.add_argument("--bind", default=default_bind_host())
    p.add_argument("--port", type=int, default=default_sync_port())
    p.add_argument("--browser", action="store_true", help="Open in default web browser instead of GTK3/WebKit2 window")
    p.add_argument("--headless", action="store_true", help="Run server without opening a GUI window")
    p.add_argument("--auto-close-ms", type=int, default=0, help="Auto-close GTK window after N ms (smoke testing)")
    p.add_argument("--install-desktop", action="store_true", help="Install ~/.local/share/applications/xnotes-desktop.desktop")
    args = p.parse_args(argv)

    if args.install_desktop:
        df = install_desktop_entry(args.notes_dir.expanduser().resolve(), args.port, args.bind)
        print(f"Installed desktop entry: {df}")
        return 0

    if not args.headless and is_backend_running(args.port):
        local_url = f"http://127.0.0.1:{args.port}/"
        if args.browser:
            webbrowser.open(local_url)
        else:
            launch_gtk_window(local_url, auto_close_ms=args.auto_close_ms)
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
            print(f"XNotes Desktop v{__version__} headless backend listening on {local_url}")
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
