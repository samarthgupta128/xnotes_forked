"""Comprehensive end-to-end test suite for XNotes Sync & Linux Desktop App."""

from __future__ import annotations

import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

DESKTOP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DESKTOP_DIR))

from xnotes_app.doc_reader import DocumentRendererHelper, parse_flow_xml, parse_markups_xfdf, peek_document_summary
from xnotes_app.doc_writer import append_items_to_xnote, create_blank_xnote
from xnotes_app.main import XNotesDesktopBackend
from xnotes_sync.client import SyncClient
from xnotes_sync.fastcdc import chunk_file, chunk_stream, iter_chunks_bytes
from xnotes_sync.integrity import validate_document_file
from xnotes_sync.network import get_lan_ips, get_tailscale_info
from xnotes_sync.qr import qr_svg
from xnotes_sync.server import SyncHubService


def make_large_xnote(path: Path, asset_bytes: bytes, stroke_count: int = 2) -> None:
    """Create a realistic .xnote with a stored binary asset at the front and manifest.json last."""
    strokes = []
    for i in range(stroke_count):
        strokes.append(
            {
                "kind": "stroke",
                "tool": "pen",
                "config": {
                    "base_width": 4.0,
                    "pressure_enabled": True,
                    "pressure_min_factor": 0.35,
                    "direction_strength": 0.0,
                    "rgba": {"r": 20, "g": 90, "b": 220, "a": 255},
                },
                "samples": [[50.0 + i * 20, 80.0, 0.5], [140.0 + i * 20, 140.0, 0.8]],
            }
        )
    strokes.append(
        {
            "kind": "image",
            "asset": "assets/image-000.png",
            "rect": [40.0, 200.0, 300.0, 200.0],
            "src_w": 300,
            "src_h": 200,
        }
    )
    manifest = {
        "format": "xnote",
        "version": 1,
        "writer": 45,
        "created": "2026-12-10T05:00:00Z",
        "dpi": 150,
        "has_pdf": False,
        "bookmarks": [{"page": 0, "label": "Intro"}],
        "pages": [{"width": 1240.0, "height": 1754.0, "pdf_page": None, "items": strokes}],
        "style": {"template": "grid"},
    }
    flow_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        'xmlns:xnotes="urn:xnotes:flow:1.0">'
        "<office:body><office:text>"
        '<text:h text:outline-level="1">Physics Notes</text:h>'
        "<text:p>Energy is conserved.</text:p>"
        "</office:text></office:body></office:document-content>"
    ).encode("utf-8")

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        info = zipfile.ZipInfo("assets/image-000.png")
        info.compress_type = zipfile.ZIP_STORED
        zf.writestr(info, asset_bytes)
        zf.writestr("flow.xml", flow_xml)
        zf.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")).encode("utf-8"))


def make_xcanvas(path: Path) -> None:
    manifest = {
        "format": "xcanvas",
        "version": 1,
        "writer": 45,
        "dpi": 150,
        "background": {
            "pattern": "dots",
            "pattern_color": {"r": 120, "g": 120, "b": 140, "a": 128},
            "spacing": 64.0,
        },
        "view": {"x": 0.0, "y": 0.0, "zoom": 1.0},
        "waypoints": [{"name": "Start", "x": 0.0, "y": 0.0, "zoom": 1.0}],
        "items": [
            {
                "kind": "shape",
                "shape": "star",
                "start": [100.0, 100.0],
                "end": [240.0, 240.0],
                "stroke_rgba": {"r": 255, "g": 180, "b": 0, "a": 255},
                "stroke_width": 4.0,
                "fill_rgba": {"r": 255, "g": 220, "b": 80, "a": 120},
                "n": 5,
            }
        ],
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")).encode("utf-8"))


class XNotesSyncAndAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="xnotes_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fastcdc_stream_equals_buffer(self) -> None:
        rng = random.Random(42)
        for size in (0, 1, 16384, 65536, 262144, 710_000):
            data = rng.randbytes(size)
            buf_chunks = [c for c, _ in iter_chunks_bytes(data)]
            s_sha, s_len, s_chunks = chunk_stream(io.BytesIO(data))
            self.assertEqual(s_len, size)
            self.assertEqual(buf_chunks, s_chunks)
            self.assertEqual(sum(c.length for c in s_chunks), size)

    def test_integrity_and_torn_write_guard(self) -> None:
        note = self.tmp / "good.xnote"
        create_blank_xnote(note, pattern="lines", initial_text="Hello")
        ok, msg = validate_document_file(note)
        self.assertTrue(ok, msg)

        # Truncate end of zip (simulate torn ZipTail write)
        torn = self.tmp / "torn.xnote"
        raw = note.read_bytes()
        torn.write_bytes(raw[:-30])
        ok2, _ = validate_document_file(torn)
        self.assertFalse(ok2)

    def test_delta_sync_conflict_and_delete(self) -> None:
        hub_notes = self.tmp / "hub_notes"
        hub_data = self.tmp / "hub_data"
        cli_notes = self.tmp / "cli_notes"
        cli_data = self.tmp / "cli_data"
        hub_notes.mkdir()
        cli_notes.mkdir()

        # 1.2 MiB pseudo-random asset (incompressible, realistic textbook/image payload)
        rng = random.Random(12345)
        asset_blob = rng.randbytes(1_200_000)
        make_large_xnote(hub_notes / "Physics" / "Lecture1.xnote" if False else hub_notes / "Lecture1.xnote", asset_blob)
        (hub_notes / "Math").mkdir()
        make_xcanvas(hub_notes / "Math" / "Mindmap.xcanvas")

        hub = SyncHubService(hub_notes, hub_data, bind_host="127.0.0.1", port=0, enable_beacon=False)
        hub.start()
        try:
            hub_url = f"http://127.0.0.1:{hub.port}"

            # Unauthenticated request must return 401
            req = urllib.request.Request(f"{hub_url}/api/v1/changes?since=0")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            pair_info = hub.ensure_pairing_code()
            from xnotes_sync.store import SyncStore

            cli_store = SyncStore(cli_notes, cli_data, "test-client")
            client = SyncClient(cli_store, device_name="test-client")

            # Wrong pairing code fails
            with self.assertRaises(RuntimeError):
                client.pair(hub_url, "000000")

            # Valid pairing code succeeds
            client.pair(hub_url, pair_info["code"], platform_name="linux")

            # Initial pull sync
            rep1 = client.sync_once()
            self.assertEqual(rep1.errors, [])
            self.assertEqual(rep1.pulled, 2)
            self.assertTrue((cli_notes / "Lecture1.xnote").is_file())
            self.assertTrue((cli_notes / "Math" / "Mindmap.xcanvas").is_file())

            # Append 1 stroke on client to the 1.2 MB note and verify delta transfer!
            append_items_to_xnote(
                cli_notes / "Lecture1.xnote",
                0,
                [
                    {
                        "kind": "stroke",
                        "tool": "pen",
                        "config": {"base_width": 3.0, "rgba": {"r": 255, "g": 0, "b": 0, "a": 255}},
                        "samples": [[10.0, 10.0, 0.5], [100.0, 100.0, 0.8]],
                    }
                ],
            )
            rep2 = client.sync_once()
            self.assertEqual(rep2.errors, [])
            self.assertEqual(rep2.pushed, 1)
            self.assertLess(rep2.bytes_transferred, 150_000)
            self.assertGreater(rep2.bytes_saved_by_delta, 900_000)

            hub_sha, _, _ = chunk_file(hub_notes / "Lecture1.xnote")
            cli_sha, _, _ = chunk_file(cli_notes / "Lecture1.xnote")
            self.assertEqual(hub_sha, cli_sha)

            # Conflict test: modify both sides offline before syncing
            append_items_to_xnote(
                hub_notes / "Lecture1.xnote",
                0,
                [{"kind": "text", "pos": [20.0, 20.0], "width": 200.0, "text": "Hub edit"}],
            )
            hub.store.scan_local_workspace()
            append_items_to_xnote(
                cli_notes / "Lecture1.xnote",
                0,
                [{"kind": "text", "pos": [40.0, 40.0], "width": 200.0, "text": "Client edit"}],
            )
            rep3 = client.sync_once()
            self.assertEqual(rep3.errors, [])
            self.assertTrue(len(rep3.conflicts) >= 1)
            conflict_files = list(cli_notes.glob("Lecture1 (conflict *).xnote"))
            self.assertTrue(len(conflict_files) >= 1)

            # Delete propagation test
            (cli_notes / "Math" / "Mindmap.xcanvas").unlink()
            rep4 = client.sync_once()
            self.assertEqual(rep4.errors, [])
            self.assertEqual(rep4.deleted_remote, 1)
            self.assertFalse((hub_notes / "Math" / "Mindmap.xcanvas").exists())
            cli_store.close()
        finally:
            hub.stop()

    def test_qr_network_and_desktop_backend(self) -> None:
        svg = qr_svg("xnotes://pair?name=trail-blazer&port=8420&code=123456&ts=100.66.52.112")
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        ts = get_tailscale_info()
        self.assertIsInstance(ts.to_dict(), dict)
        self.assertIsInstance(get_lan_ips(), list)

        notes_dir = self.tmp / "desktop_notes"
        data_dir = self.tmp / "desktop_data"
        notes_dir.mkdir()
        make_large_xnote(notes_dir / "Sample.xnote", b"\x89PNG\r\n\x1a\n" + b"0" * 1024)

        backend = XNotesDesktopBackend(notes_dir, data_dir, bind_host="127.0.0.1", port=0)
        backend.start()
        try:
            base = f"http://127.0.0.1:{backend.service.port}"
            boot = json.loads(urllib.request.urlopen(f"{base}/api/local/bootstrap").read().decode("utf-8"))
            tok = boot["local_token"]

            def get_local(path: str) -> dict:
                req = urllib.request.Request(f"{base}{path}", headers={"X-Local-Token": tok})
                return json.loads(urllib.request.urlopen(req).read().decode("utf-8"))

            lib = get_local("/api/local/library")
            self.assertEqual(len(lib["files"]), 1)
            self.assertEqual(lib["files"][0]["rel_path"], "Sample.xnote")

            doc = get_local("/api/local/document?path=Sample.xnote")
            self.assertEqual(doc["format"], "xnote")
            self.assertIsNotNone(doc["flow"])
            self.assertEqual(doc["flow"]["blocks"][0]["heading"], 1)

            cloud = get_local("/api/local/cloud")
            self.assertIn("qr_svg", cloud["pairing"])
            self.assertEqual(len(cloud["pairing"]["code"]), 6)

            # Create new note + annotate via local API
            req_new = urllib.request.Request(
                f"{base}/api/local/new-note",
                data=json.dumps({"name": "Quick", "pattern": "dots", "text": "Linux note"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Local-Token": tok},
                method="POST",
            )
            created = json.loads(urllib.request.urlopen(req_new).read().decode("utf-8"))
            self.assertEqual(created["rel_path"], "Quick.xnote")
            self.assertTrue((notes_dir / "Quick.xnote").is_file())
        finally:
            backend.stop()

    def test_pdf_and_xnotes_pdf_and_ws_push(self) -> None:
        # Build a valid single-page PDF + an XnotesPdf carrying an embedded .xnote
        pdf_path = self.tmp / "plain.pdf"
        content = b"BT /F1 18 Tf 72 720 Td (XNotes PDF Test) Tj ET"
        objs = [
            b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
            f"4 0 obj << /Length {len(content)} >> stream\n".encode("ascii") + content + b"\nendstream endobj\n",
            b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        ]
        buf = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for o in objs:
            offsets.append(len(buf))
            buf.extend(o)
        xref_pos = len(buf)
        buf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
        for off in offsets[1:]:
            buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        buf.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
        pdf_path.write_bytes(bytes(buf))

        ok, msg = validate_document_file(pdf_path)
        self.assertTrue(ok, msg)

        helper = DocumentRendererHelper(self.tmp / "cache")
        plain_doc = helper.load_document(pdf_path, "plain.pdf")
        self.assertEqual(plain_doc["source_kind"], "plain_pdf")
        self.assertEqual(len(plain_doc["pages"]), 1)

        png = helper.render_pdf_page_png(pdf_path, "plainsha", 0, dpi=150)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))

        # Now create an XnotesPdf-style incremental tail carrying an embedded .xnote
        embedded_xnote = self.tmp / "emb.xnote"
        create_blank_xnote(embedded_xnote, pattern="grid", initial_text="Embedded PDF Note")
        xnote_bytes = embedded_xnote.read_bytes()

        xnotes_pdf = self.tmp / "annotated.pdf"
        xbuf = bytearray(pdf_path.read_bytes())
        obj6_off = len(xbuf)
        xbuf.extend(f"6 0 obj << /Type /EmbeddedFile /Length {len(xnote_bytes)} >> stream\n".encode("ascii"))
        xbuf.extend(xnote_bytes)
        xbuf.extend(b"\nendstream\nendobj\n")
        xref2_pos = len(xbuf)
        xbuf.extend(b"xref\n6 1\n")
        xbuf.extend(f"{obj6_off:010d} 00000 n \n".encode("ascii"))
        xbuf.extend(
            f"trailer << /Size 7 /Root 1 0 R /Prev {xref_pos} /XNotes << /V 1 /Obj 6 0 R /Len 0000000000000 >> >>\n"
            f"startxref\n{xref2_pos}\n%%EOF\n".encode("ascii")
        )
        xnotes_pdf.write_bytes(bytes(xbuf))

        ann_doc = helper.load_document(xnotes_pdf, "annotated.pdf")
        self.assertEqual(ann_doc["source_kind"], "xnotes_pdf")
        self.assertEqual(ann_doc["pages"][0]["items"][0]["text"], "Embedded PDF Note")

        # WebSocket live push test
        hub_notes = self.tmp / "ws_hub_notes"
        hub_data = self.tmp / "ws_hub_data"
        hub_notes.mkdir()
        hub = SyncHubService(hub_notes, hub_data, bind_host="127.0.0.1", port=0, enable_beacon=False)
        hub.start()
        try:
            from xnotes_sync.ws import connect_ws_listener

            received: list[dict] = []
            got_change = threading.Event()
            stop_ws = threading.Event()
            t = threading.Thread(
                target=connect_ws_listener,
                args=(
                    "127.0.0.1",
                    hub.port,
                    "/api/v1/events",
                    hub.local_ui_token,
                    lambda txt: (received.append(json.loads(txt)), got_change.set() if '"change"' in txt else None),
                    stop_ws,
                ),
                daemon=True,
            )
            t.start()
            time.sleep(0.25)
            create_blank_xnote(hub_notes / "LivePush.xnote", initial_text="WS Test")
            events = hub.store.scan_local_workspace()
            for ev in events:
                hub.broadcast_change(ev.to_dict())
            self.assertTrue(got_change.wait(3.0), f"did not receive WS change: {received}")
            stop_ws.set()
            t.join(timeout=2.0)
        finally:
            hub.stop()

    def test_gtk_webkit_window_smoke(self) -> None:
        if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            self.skipTest("No display server available")
        notes_dir = self.tmp / "gtk_notes"
        data_dir = self.tmp / "gtk_data"
        notes_dir.mkdir()
        create_blank_xnote(notes_dir / "Hello.xnote", pattern="grid", initial_text="Hello XNotes Linux!")
        env = os.environ.copy()
        env["PYTHONPATH"] = str(DESKTOP_DIR)
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "xnotes_app.main",
                "--notes-dir",
                str(notes_dir),
                "--data-dir",
                str(data_dir),
                "--bind",
                "127.0.0.1",
                "--port",
                "0",
                "--auto-close-ms",
                "1200",
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=15.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
