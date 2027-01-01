"""Release verification suite for XNotes Desktop v1.0.0.

Tests FastCDC chunking, strict one-way read-only mirror sync, XnotesPdf
extraction & graceful fallback, StrokeEngine/PdfColorFilter/TemplateEval,
SQLite FTS5 search isolation, local HTTP API endpoints, and release hygiene.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from pathlib import Path

from xnotes_app.doc_reader import (
    DocumentRendererHelper,
    extract_embedded_xnote_from_pdf,
    list_workspace_folders,
)
from xnotes_app.search_index import SearchIndex
from xnotes_app.stroke_and_template import (
    build_pdf_filter_matrix,
    build_stroke_geometry,
    eval_template_expr,
    pdf_filter_preset_matrix,
)
from xnotes_app.main import XNotesDesktopBackend
from xnotes_sync.client import SyncClient
from xnotes_sync.fastcdc import chunk_stream, iter_chunks_bytes
from xnotes_sync.integrity import is_ignored_relpath, validate_document_file
from xnotes_sync.server import SyncHubService

RELEASE_ROOT = Path(__file__).resolve().parent.parent


def _make_xnote_bytes(title: str = "Sample", text: str = "Hello world") -> bytes:
    buf = io.BytesIO()
    manifest = {
        "format": "xnote",
        "version": 1,
        "dpi": 150,
        "has_pdf": False,
        "title": title,
        "bookmarks": [{"page": 0, "label": "Start"}],
        "pages": [
            {
                "width": 1240.0,
                "height": 1754.0,
                "style": {"pattern": "dots", "spacing": 64},
                "margins": {},
                "items": [
                    {
                        "kind": "text",
                        "pos": [100, 120],
                        "width": 400,
                        "point_size": 14,
                        "text": text,
                    },
                    {
                        "kind": "stroke",
                        "tool": "pen",
                        "config": {"base_width": 4.0, "rgba": [20, 20, 30, 255]},
                        "samples": [
                            [10, 10, 0.5, 0, 1.0],
                            [50, 10, 0.6, 20, 1.0],
                            [90, 20, 0.7, 40, 1.0],
                        ],
                    },
                ],
            }
        ],
    }
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
    return buf.getvalue()


def _make_xnotes_pdf(
    xnote_blob: bytes,
    *,
    obj_num: int = 5,
    decoy_obj_num: int | None = None,
    indirect_length: bool = False,
    flate: bool = False,
    indirect_xnotes_dict: bool = False,
    corrupt_stream: bool = False,
) -> bytes:
    payload = xnote_blob
    if corrupt_stream:
        payload = b"NOT-A-VALID-ZIP-PAYLOAD"
    if flate:
        payload = zlib.compress(payload)

    parts: list[bytes] = [b"%PDF-1.4\n"]
    if decoy_obj_num is not None:
        parts.append(
            f"{decoy_obj_num} 0 obj\n<< /Length 5 >>\nstream\nDECOY\nendstream\nendobj\n".encode("ascii")
        )

    header_extra = b" /Filter /FlateDecode" if flate else b""
    if indirect_length:
        len_obj_num = obj_num + 50
        parts.append(
            f"{len_obj_num} 0 obj\n{len(payload)}\nendobj\n".encode("ascii")
        )
        stream_hdr = f"{obj_num} 0 obj\n<< /Length {len_obj_num} 0 R".encode("ascii") + header_extra + b" >>\nstream\n"
    else:
        stream_hdr = f"{obj_num} 0 obj\n<< /Length {len(payload)}".encode("ascii") + header_extra + b" >>\nstream\n"

    parts.append(stream_hdr + payload + b"\nendstream\nendobj\n")

    if indirect_xnotes_dict:
        dict_num = obj_num + 60
        parts.append(
            f"{dict_num} 0 obj\n<< /Obj {obj_num} 0 R >>\nendobj\n".encode("ascii")
        )
        parts.append(f"1 0 obj\n<< /Type /Catalog /XNotes {dict_num} 0 R >>\nendobj\n".encode("ascii"))
    else:
        parts.append(f"1 0 obj\n<< /Type /Catalog /XNotes << /Obj {obj_num} 0 R >> >>\nendobj\n".encode("ascii"))

    parts.append(b"trailer\n<< /Root 1 0 R >>\n%%EOF\n")
    return b"".join(parts)


class TestFastCDCAndIntegrity(unittest.TestCase):
    def test_fastcdc_bytes_matches_stream(self) -> None:
        data = (b"XNotes-FastCDC-block-" * 5000) + bytes(range(256)) * 200
        byte_chunks = [meta for meta, _ in iter_chunks_bytes(data)]
        full_sha, total_len, stream_chunks = chunk_stream(io.BytesIO(data))
        self.assertEqual(full_sha, hashlib.sha256(data).hexdigest())
        self.assertEqual(total_len, len(data))
        self.assertEqual(byte_chunks, stream_chunks)
        self.assertGreater(len(stream_chunks), 1)

    def test_integrity_filters_and_validation(self) -> None:
        self.assertFalse(is_ignored_relpath("folder/lecture.xnote"))
        self.assertFalse(is_ignored_relpath("deck.pdf"))
        self.assertTrue(is_ignored_relpath(".hidden/note.xnote"))
        self.assertTrue(is_ignored_relpath("note.xnote.tmp"))
        self.assertTrue(is_ignored_relpath("readme.txt"))

        with tempfile.TemporaryDirectory() as td:
            p_ok = Path(td) / "good.xnote"
            p_ok.write_bytes(_make_xnote_bytes())
            self.assertTrue(validate_document_file(p_ok)[0])

            p_bad = Path(td) / "bad.xnote"
            p_bad.write_bytes(b"corrupt")
            self.assertFalse(validate_document_file(p_bad)[0])

            p_pdf_ok = Path(td) / "ok.pdf"
            p_pdf_ok.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n")
            self.assertTrue(validate_document_file(p_pdf_ok)[0])

            p_pdf_bad = Path(td) / "trunc.pdf"
            p_pdf_bad.write_bytes(b"%PDF-1.4\n1 0 obj\n")
            self.assertFalse(validate_document_file(p_pdf_bad)[0])


class TestXnotesPdfExtraction(unittest.TestCase):
    def _make_xnote_with_literal_endstream(self) -> bytes:
        buf = io.BytesIO()
        manifest = {"format": "xnote", "version": 1, "pages": [{"width": 1000, "height": 1400, "items": []}]}
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest))
            zf.writestr("assets/marker.bin", b"prefix\nendstream\nsuffix")
        return buf.getvalue()

    def test_direct_indirect_flate_and_boundaries(self) -> None:
        blob = _make_xnote_bytes(title="MOS", text="Annotated PDF note")
        with tempfile.TemporaryDirectory() as td:
            cases = [
                ("direct.pdf", _make_xnotes_pdf(blob, obj_num=5, decoy_obj_num=15)),
                ("indirect_len.pdf", _make_xnotes_pdf(blob, obj_num=5, indirect_length=True)),
                ("flate.pdf", _make_xnotes_pdf(blob, obj_num=7, flate=True)),
                ("indirect_dict.pdf", _make_xnotes_pdf(blob, obj_num=6, indirect_xnotes_dict=True)),
            ]
            for name, raw in cases:
                with self.subTest(name=name):
                    p = Path(td) / name
                    p.write_bytes(raw)
                    extracted = extract_embedded_xnote_from_pdf(p)
                    self.assertIsNotNone(extracted)
                    with zipfile.ZipFile(io.BytesIO(extracted), "r") as zf:
                        self.assertIn("manifest.json", zf.namelist())

    def test_literal_endstream_inside_zip(self) -> None:
        blob = self._make_xnote_with_literal_endstream()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "embedded_endstream.pdf"
            p.write_bytes(_make_xnotes_pdf(blob, obj_num=8))
            extracted = extract_embedded_xnote_from_pdf(p)
            self.assertIsNotNone(extracted)
            with zipfile.ZipFile(io.BytesIO(extracted), "r") as zf:
                self.assertEqual(zf.read("assets/marker.bin"), b"prefix\nendstream\nsuffix")

    def test_corrupt_overlay_falls_back_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            notes = Path(td) / "notes"
            data = Path(td) / "data"
            notes.mkdir()
            pdf = notes / "broken.pdf"
            pdf.write_bytes(_make_xnotes_pdf(b"", obj_num=5, corrupt_stream=True))
            helper = DocumentRendererHelper(data)
            self.assertIsNone(extract_embedded_xnote_from_pdf(pdf))
            doc = helper.load_document(pdf, "broken.pdf")
            self.assertEqual(doc["source_kind"], "plain_pdf")
            self.assertTrue(doc["has_pdf"])


class TestStrokeTemplateAndSearch(unittest.TestCase):
    def test_stroke_width_factor_and_filter_matrix(self) -> None:
        stroke = {
            "tool": "pen",
            "config": {"base_width": 10.0, "pressure_enabled": False},
            "samples": [
                [0, 0, 0.5, 0, 0.5],
                [20, 0, 0.5, 10, 1.5],
            ],
        }
        geo = build_stroke_geometry(stroke)
        self.assertIsNotNone(geo)
        self.assertAlmostEqual(geo["widths"][0], 5.0, places=3)
        self.assertAlmostEqual(geo["widths"][1], 15.0, places=3)

        id_mat = pdf_filter_preset_matrix("original")
        self.assertEqual(id_mat, build_pdf_filter_matrix(100, 0, 100, 0))
        dark_mat = pdf_filter_preset_matrix("dark")
        self.assertLess(dark_mat[0], 0.0)
        self.assertGreater(dark_mat[4], 200.0)

    def test_safe_template_expr(self) -> None:
        env = {"w": 1000, "spacing": 50, "i": 3}
        self.assertAlmostEqual(eval_template_expr("i * spacing + clamp(w, 0, 500)", env), 650.0)
        self.assertAlmostEqual(eval_template_expr("i > 2 ? 10 : 20", env), 10.0)
        self.assertAlmostEqual(eval_template_expr("__import__('os').system('echo bad')", env), 0.0)

    def test_search_index_isolated_in_data_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            notes = Path(td) / "notes"
            data = Path(td) / "data"
            notes.mkdir()
            note = notes / "physics.xnote"
            note.write_bytes(_make_xnote_bytes(title="Optics", text="Snell refraction index derivation"))
            idx = SearchIndex(data)
            try:
                idx.sync_records([("physics.xnote", "sha1", note)])
                self.assertEqual(idx.count(), 1)
                hits = idx.search("refraction")
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["rel_path"], "physics.xnote")
                self.assertTrue((data / "search.db").is_file())
                self.assertFalse((notes / "search.db").exists())
            finally:
                idx.close()


class TestOneWayMirrorAndLocalAPI(unittest.TestCase):
    def test_read_only_client_pulls_and_never_pushes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hub_notes = Path(td) / "hub_notes"
            hub_data = Path(td) / "hub_data"
            cli_notes = Path(td) / "cli_notes"
            cli_data = Path(td) / "cli_data"
            hub_notes.mkdir()
            cli_notes.mkdir()

            (hub_notes / "remote.xnote").write_bytes(_make_xnote_bytes("Remote", "From source"))
            (cli_notes / "local_only.xnote").write_bytes(_make_xnote_bytes("Local", "Must not push"))

            hub = SyncHubService(hub_notes, hub_data, bind_host="127.0.0.1", port=0, enable_beacon=False)
            hub.start()
            backend = XNotesDesktopBackend(cli_notes, cli_data, bind_host="127.0.0.1", port=0, read_only=True)
            backend.start()
            try:
                code = hub.ensure_pairing_code()["code"]
                hub_url = f"http://127.0.0.1:{hub.port}"
                backend.client.pair(hub_url, code, platform_name="linux")
                rep = backend.client.sync_once()
                self.assertEqual(rep.pulled, 1)
                self.assertEqual(rep.pushed, 0)
                self.assertTrue((cli_notes / "remote.xnote").is_file())
                self.assertFalse((hub_notes / "local_only.xnote").exists())

                # Verify remote deletion propagates locally without affecting hub
                (hub_notes / "remote.xnote").unlink()
                hub.store.scan_local_workspace()
                rep2 = backend.client.sync_once()
                self.assertEqual(rep2.deleted_local, 1)
                self.assertFalse((cli_notes / "remote.xnote").exists())
            finally:
                backend.stop()
                hub.stop()

    def test_local_http_api_and_readonly_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            notes = Path(td) / "notes"
            data = Path(td) / "data"
            (notes / "empty_folder").mkdir(parents=True)
            (notes / "sub").mkdir(parents=True)
            (notes / "sub" / "hello.xnote").write_bytes(_make_xnote_bytes("Hello", "Alpha beta gamma"))

            backend = XNotesDesktopBackend(notes, data, bind_host="127.0.0.1", port=0, read_only=True)
            backend.start()
            base = f"http://127.0.0.1:{backend.service.port}"
            try:
                with urllib.request.urlopen(f"{base}/xnotes.svg") as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn(b"<svg", resp.read())

                with urllib.request.urlopen(f"{base}/api/local/bootstrap") as resp:
                    boot = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(boot["read_only"])
                tok = boot["local_token"]
                hdrs = {"X-Local-Token": tok}

                # Unauthenticated call must fail with 401
                with self.assertRaises(urllib.error.HTTPError) as ctx401:
                    urllib.request.urlopen(f"{base}/api/local/library")
                self.assertEqual(ctx401.exception.code, 401)
                ctx401.exception.close()

                # Library includes empty folders
                req = urllib.request.Request(f"{base}/api/local/library", headers=hdrs)
                with urllib.request.urlopen(req) as resp:
                    lib = json.loads(resp.read().decode("utf-8"))
                self.assertIn("empty_folder", lib["folders"])
                self.assertIn("empty_folder", list_workspace_folders(notes))
                self.assertEqual(len(lib["files"]), 1)

                # Diagnostics & local-state persistence
                req_d = urllib.request.Request(f"{base}/api/local/diagnostics", headers=hdrs)
                with urllib.request.urlopen(req_d) as resp:
                    diag = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(diag["read_only"])

                req_s = urllib.request.Request(
                    f"{base}/api/local/local-state",
                    data=json.dumps({"state": {"mode": "oled", "preset": "cobalt"}}).encode("utf-8"),
                    headers={**hdrs, "Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req_s) as resp:
                    self.assertEqual(resp.status, 200)
                req_sg = urllib.request.Request(f"{base}/api/local/local-state", headers=hdrs)
                with urllib.request.urlopen(req_sg) as resp:
                    st_data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(st_data["state"]["mode"], "oled")
                self.assertFalse((notes / "local_state.json").exists())

                # Write routes strictly blocked with HTTP 403
                for route in ("/api/local/new-note", "/api/local/annotate"):
                    req_ro = urllib.request.Request(
                        f"{base}{route}",
                        data=b"{}",
                        headers={**hdrs, "Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx403:
                        urllib.request.urlopen(req_ro)
                    self.assertEqual(ctx403.exception.code, 403)
                    ctx403.exception.close()
            finally:
                backend.stop()


class TestReleaseHygieneAndInvariants(unittest.TestCase):
    def test_ui_readonly_and_renderer_invariants(self) -> None:
        ui_dir = RELEASE_ROOT / "xnotes_app" / "ui"
        index_html = (ui_dir / "index.html").read_text(encoding="utf-8")
        app_js = (ui_dir / "app.js").read_text(encoding="utf-8")
        renderer_js = (ui_dir / "renderer.js").read_text(encoding="utf-8")
        exporter_py = (RELEASE_ROOT / "xnotes_app" / "exporter.py").read_text(encoding="utf-8")

        combined_ui = index_html + "\n" + app_js + "\n" + renderer_js
        for forbidden in (
            "new-note-modal",
            "doc-dirty-dot",
            "savePendingAnnotations",
            "/api/local/new-note",
            "/api/local/annotate",
        ):
            self.assertNotIn(forbidden, combined_ui)

        # Renderer must not use dynamic code execution
        self.assertNotIn("eval(", renderer_js)
        self.assertNotIn("new Function", renderer_js)

        # Required API hooks and parity identifiers
        for required in (
            "Array.isArray",
            ".cx",
            ".cy",
            "peaks",
            "rec_ms",
            "ensureThumbObserver",
            "/api/local/search",
            "/api/local/doc-text",
            "/api/local/pdf-outline",
            "/api/local/local-state",
            "/api/local/export",
            "/api/local/diagnostics",
        ):
            self.assertIn(required, combined_ui)
        self.assertRegex(combined_ui, r"style\??\.\s*pattern\b")

        # Clockwise quad winding order matching arc(..., false) / ctx.arc(..., 0, math.tau)
        cw_js = [
            "ctx.moveTo(x0 + nx * r0, y0 + ny * r0);",
            "ctx.lineTo(x0 - nx * r0, y0 - ny * r0);",
            "ctx.lineTo(x1 - nx * r1, y1 - ny * r1);",
            "ctx.lineTo(x1 + nx * r1, y1 + ny * r1);",
        ]
        for line in cw_js:
            self.assertIn(line, renderer_js)
        cw_py = [
            "ctx.move_to(x0 + nx * r0, y0 + ny * r0)",
            "ctx.line_to(x0 - nx * r0, y0 - ny * r0)",
            "ctx.line_to(x1 - nx * r1, y1 - ny * r1)",
            "ctx.line_to(x1 + nx * r1, y1 + ny * r1)",
        ]
        for line in cw_py:
            self.assertIn(line, exporter_py)

    def test_no_personal_identifiers_in_release(self) -> None:
        # Construct needles indirectly so this file does not self-match
        forbidden_tokens = [
            "trail" + "-" + "blazer",
            "FE" + "FET",
            "HE" + "MTs",
            "vasi " + "textbook",
            "hydr" + "ify",
            "micro " + "controllers",
            "sem " + "4",
        ]
        # Match Tailscale CGNAT /10 literals while allowing placeholder "100.x.y.z"
        ts_ip_re = re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b")

        for path in RELEASE_ROOT.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(RELEASE_ROOT)
            if any(part in (".git", "__pycache__") for part in rel.parts):
                continue
            if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".pdf", ".db", ".pyc"):
                self.fail(f"Unexpected binary/cache artifact in release: {rel}")
            text = path.read_text(encoding="utf-8", errors="ignore")
            low = text.lower()
            for tok in forbidden_tokens:
                self.assertNotIn(tok.lower(), low, f"Personal token found in {rel}")
            self.assertIsNone(ts_ip_re.search(text), f"Hardcoded Tailscale IP found in {rel}")


if __name__ == "__main__":
    unittest.main()
