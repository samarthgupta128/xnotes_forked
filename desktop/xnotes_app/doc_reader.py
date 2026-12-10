"""Parsers and render-prep helpers for .xnote, .xcanvas, .pdf (including XnotesPdf), and flow.xml."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

_PDF_RENDER_LOCK = threading.Lock()


def _parse_pdf_page_count(pdf_path: Path) -> int:
    try:
        proc = subprocess.run(
            ["pdfinfo", str(pdf_path)],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                if line.startswith("Pages:"):
                    return int(line.split(":", 1)[1].strip())
    except Exception:
        pass
    return 0


def _parse_pdf_page_sizes(pdf_path: Path, count: int) -> list[tuple[float, float]]:
    """Return page dimensions in points (72 DPI) via pdfinfo -f 1 -l N."""
    if count <= 0:
        return []
    sizes: list[tuple[float, float]] = [(595.0, 842.0)] * count
    try:
        proc = subprocess.run(
            ["pdfinfo", "-f", "1", "-l", str(min(count, 500)), str(pdf_path)],
            capture_output=True,
            text=True,
            timeout=8.0,
        )
        if proc.returncode == 0:
            cur_page = None
            for line in proc.stdout.splitlines():
                m_p = re.match(r"Page\s+(\d+)\s+size:\s+([0-9.]+)\s+x\s+([0-9.]+)\s+pts", line)
                if m_p:
                    idx = int(m_p.group(1)) - 1
                    w = float(m_p.group(2))
                    h = float(m_p.group(3))
                    if 0 <= idx < count:
                        sizes[idx] = (w, h)
                else:
                    m_s = re.match(r"Page size:\s+([0-9.]+)\s+x\s+([0-9.]+)\s+pts", line)
                    if m_s and count == 1:
                        sizes[0] = (float(m_s.group(1)), float(m_s.group(2)))
    except Exception:
        pass
    return sizes


def extract_embedded_xnote_from_pdf(pdf_path: Path) -> bytes | None:
    """Check if an XnotesPdf carries an embedded .xnote ZIP stream and return its raw bytes."""
    try:
        size = pdf_path.stat().st_size
        if size < 64:
            return None
        with pdf_path.open("rb") as f:
            tail_len = min(size, 8192)
            f.seek(size - tail_len)
            tail = f.read(tail_len)
            if b"/XNotes" not in tail:
                # Could still have /XNotes in an earlier trailer or be plain PDF
                return None
            # Locate /XNotes << ... /Obj N 0 R ... >>
            m = re.search(rb"/XNotes\s*<<[^>]*?/Obj\s+(\d+)\s+(\d+)\s+R", tail)
            if not m:
                return None
            obj_num = int(m.group(1))
            gen_num = int(m.group(2))
            obj_header = f"{obj_num} {gen_num} obj".encode("ascii")

            # Find last occurrence of `<obj> <gen> obj` in the file
            data = pdf_path.read_bytes()
            pos = data.rfind(obj_header)
            if pos < 0:
                return None
            stream_idx = data.find(b"stream", pos)
            if stream_idx < 0:
                return None
            start = stream_idx + 6
            if data[start : start + 2] == b"\r\n":
                start += 2
            elif data[start : start + 1] in (b"\n", b"\r"):
                start += 1
            endstream_idx = data.find(b"endstream", start)
            if endstream_idx < 0:
                return None
            # Trim trailing newline right before endstream if present
            blob = data[start:endstream_idx]
            if blob.endswith(b"\r\n"):
                blob = blob[:-2]
            elif blob.endswith(b"\n") or blob.endswith(b"\r"):
                blob = blob[:-1]
            if blob.startswith(b"PK\x03\x04"):
                return blob
            # Try scanning for PK header inside slice just in case
            pk = blob.find(b"PK\x03\x04")
            if pk >= 0:
                return blob[pk:]
    except Exception:
        return None
    return None


def parse_flow_xml(xml_bytes: bytes) -> dict[str, Any]:
    """Parse XNotes ODF flow.xml into a lightweight structured JSON tree for rendering."""
    NS = {
        "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
        "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
        "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
        "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
        "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
        "xlink": "http://www.w3.org/1999/xlink",
        "xnotes": "urn:xnotes:flow:1.0",
    }
    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        return {"paragraphs": []}

    def xn(attr: str) -> str:
        return f"{{{NS['xnotes']}}}{attr}"

    def fo(attr: str) -> str:
        return f"{{{NS['fo']}}}{attr}"

    def st(attr: str) -> str:
        return f"{{{NS['style']}}}{attr}"

    def tx(attr: str) -> str:
        return f"{{{NS['text']}}}{attr}"

    text_styles: dict[str, dict[str, Any]] = {}
    para_styles: dict[str, dict[str, Any]] = {}

    auto_styles = root.find("office:automatic-styles", NS)
    if auto_styles is not None:
        for s_el in auto_styles.findall("style:style", NS):
            sname = s_el.attrib.get(st("name"), "")
            fam = s_el.attrib.get(st("family"), "")
            if fam == "text":
                tp = s_el.find("style:text-properties", NS)
                if tp is not None:
                    text_styles[sname] = {
                        "bold": tp.attrib.get(fo("font-weight")) == "bold",
                        "italic": tp.attrib.get(fo("font-style")) == "italic",
                        "underline": tp.attrib.get(st("text-underline-style")) == "solid",
                        "strike": tp.attrib.get(st("text-line-through-style")) == "solid",
                        "code": tp.attrib.get(xn("code")) == "true",
                        "math": tp.attrib.get(xn("math")) == "true",
                        "math_display": tp.attrib.get(xn("math-display")) == "true",
                        "color": tp.attrib.get(fo("color")),
                        "highlight": tp.attrib.get(fo("background-color")),
                        "size_pt": tp.attrib.get(fo("font-size")),
                        "font": tp.attrib.get(st("font-name")),
                    }
            elif fam == "paragraph":
                pp = s_el.find("style:paragraph-properties", NS)
                if pp is not None:
                    para_styles[sname] = {
                        "align": pp.attrib.get(fo("text-align"), "left"),
                        "indent": int(pp.attrib.get(xn("indent"), "0") or 0),
                        "break_before": pp.attrib.get(fo("break-before")) == "page",
                    }

    def collect_runs(el: ET.Element, inherited_style: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        runs: list[dict[str, Any]] = []
        base = dict(inherited_style or {})
        if el.text:
            runs.append({"text": el.text, **base})
        for child in el:
            tag = child.tag
            if tag == f"{{{NS['text']}}}s":
                cnt = int(child.attrib.get(tx("c"), "1") or 1)
                runs.append({"text": " " * cnt, **base})
            elif tag == f"{{{NS['text']}}}tab":
                runs.append({"text": "    ", **base})
            elif tag == f"{{{NS['text']}}}line-break":
                runs.append({"text": "\n", **base})
            elif tag == f"{{{NS['text']}}}span":
                sname = child.attrib.get(tx("style-name"), "")
                merged = {**base, **text_styles.get(sname, {})}
                runs.extend(collect_runs(child, merged))
            elif tag == f"{{{NS['text']}}}a":
                href = child.attrib.get(f"{{{NS['xlink']}}}href", "")
                merged = {**base, "link": href}
                runs.extend(collect_runs(child, merged))
            else:
                runs.extend(collect_runs(child, base))
            if child.tail:
                runs.append({"text": child.tail, **base})
        return runs

    def parse_p(p_el: ET.Element, list_kind: str = "none") -> dict[str, Any]:
        sname = p_el.attrib.get(tx("style-name"), "")
        pstyle = para_styles.get(sname, {})
        heading = 0
        if p_el.tag == f"{{{NS['text']}}}h":
            heading = int(p_el.attrib.get(tx("outline-level"), "1") or 1)
        return {
            "kind": "paragraph",
            "heading": heading,
            "list": p_el.attrib.get(xn("list"), list_kind),
            "checked": p_el.attrib.get(xn("checked")) == "true",
            "code_lang": p_el.attrib.get(xn("code-lang")),
            "quote": p_el.attrib.get(xn("quote")),
            "callout": p_el.attrib.get(xn("callout")),
            "align": pstyle.get("align", "left"),
            "indent": pstyle.get("indent", 0),
            "break_before": pstyle.get("break_before", False),
            "break_to_page": int(p_el.attrib.get(xn("break-to-page"))) if p_el.attrib.get(xn("break-to-page")) else None,
            "runs": collect_runs(p_el),
        }

    blocks: list[dict[str, Any]] = []
    body_text = root.find("office:body/office:text", NS)
    if body_text is not None:
        for child in body_text:
            tag = child.tag
            if tag in (f"{{{NS['text']}}}p", f"{{{NS['text']}}}h"):
                blocks.append(parse_p(child))
            elif tag == f"{{{NS['text']}}}list":
                lkind = child.attrib.get(xn("list"), "bullet")
                for li in child.findall("text:list-item", NS):
                    for sub in li:
                        if sub.tag in (f"{{{NS['text']}}}p", f"{{{NS['text']}}}h"):
                            blocks.append(parse_p(sub, list_kind=lkind))
            elif tag == f"{{{NS['table']}}}table":
                rows: list[list[list[dict[str, Any]]]] = []
                header_rows = child.find("table:table-header-rows", NS)
                row_els: list[ET.Element] = []
                if header_rows is not None:
                    row_els.extend(header_rows.findall("table:table-row", NS))
                row_els.extend(child.findall("table:table-row", NS))
                for r_el in row_els:
                    row_cells: list[list[dict[str, Any]]] = []
                    for c_el in r_el.findall("table:table-cell", NS):
                        cell_ps = [parse_p(p) for p in c_el if p.tag in (f"{{{NS['text']}}}p", f"{{{NS['text']}}}h")]
                        row_cells.append(cell_ps)
                    rows.append(row_cells)
                blocks.append({"kind": "table", "has_header": header_rows is not None, "rows": rows})

    return {
        "margins_mm": {
            "left": float(root.attrib.get(xn("margin-left-mm"), "16") or 16),
            "top": float(root.attrib.get(xn("margin-top-mm"), "16") or 16),
            "right": float(root.attrib.get(xn("margin-right-mm"), "16") or 16),
            "bottom": float(root.attrib.get(xn("margin-bottom-mm"), "16") or 16),
        },
        "default_face": root.attrib.get(xn("default-face"), "sans"),
        "default_size_pt": float(root.attrib.get(xn("default-size-pt"), "11") or 11),
        "default_color": root.attrib.get(xn("default-color")),
        "blocks": blocks,
    }


def parse_markups_xfdf(xfdf_bytes: bytes) -> dict[int, list[dict[str, Any]]]:
    """Parse markups.xfdf into {page_index: [markup_dict, ...]}."""
    by_page: dict[int, list[dict[str, Any]]] = {}
    try:
        root = ET.fromstring(xfdf_bytes)
    except Exception:
        return by_page
    xn_quads = "{urn:xnotes:markups:1.0}quads"
    xn_text = "{urn:xnotes:markups:1.0}text"
    xn_intensity = "{urn:xnotes:markups:1.0}intensity"

    for annots in root.iter():
        if not annots.tag.endswith("annots"):
            continue
        for el in annots:
            kind = el.tag.split("}")[-1]
            if kind not in ("highlight", "underline", "strikeout", "squiggly"):
                continue
            page = int(el.attrib.get("page", "0") or 0)
            color = el.attrib.get("color", "#ffff00")
            opacity = float(el.attrib.get(xn_intensity) or el.attrib.get("opacity") or "0.5")
            quads_raw = el.attrib.get(xn_quads, "")
            quads: list[dict[str, float]] = []
            if quads_raw:
                nums = [float(x) for x in quads_raw.split(",") if x.strip()]
                for i in range(0, len(nums) - 4, 5):
                    quads.append({
                        "left": nums[i],
                        "top": nums[i + 1],
                        "right": nums[i + 2],
                        "bottom": nums[i + 3],
                        "quarter": nums[i + 4],
                    })
            note_text = ""
            for child in el:
                if child.tag.endswith("contents") and child.text:
                    note_text = child.text
            by_page.setdefault(page, []).append(
                {
                    "type": kind,
                    "color": color,
                    "intensity": opacity,
                    "quads": quads,
                    "text": el.attrib.get(xn_text, ""),
                    "note": note_text,
                }
            )
    return by_page


def peek_document_summary(abs_path: Path) -> dict[str, Any]:
    """Fast metadata summary for explorer tiles without decompressing assets."""
    ext = abs_path.suffix.lower()
    st = abs_path.stat()
    info: dict[str, Any] = {
        "name": abs_path.name,
        "stem": abs_path.stem,
        "ext": ext.lstrip("."),
        "size": st.st_size,
        "modified": st.st_mtime,
        "created": st.st_mtime,
        "pages": 0,
        "has_pdf": ext == ".pdf",
        "kind": "pdf" if ext == ".pdf" else ("canvas" if ext == ".xcanvas" else ("template" if ext == ".xtemplate" else "note")),
    }
    try:
        if ext in (".xnote", ".xcanvas"):
            with zipfile.ZipFile(abs_path, "r") as zf:
                with zf.open("manifest.json", "r") as mf:
                    m = json.load(mf)
                info["has_pdf"] = bool(m.get("has_pdf", False))
                if ext == ".xnote":
                    info["pages"] = len(m.get("pages") or [])
                else:
                    info["pages"] = 1
                if m.get("created"):
                    info["created_iso"] = m["created"]
                info["bookmarks"] = len(m.get("bookmarks") or [])
        elif ext == ".pdf":
            info["pages"] = _parse_pdf_page_count(abs_path)
            embedded = extract_embedded_xnote_from_pdf(abs_path)
            info["xnotes_pdf"] = embedded is not None
    except Exception:
        pass
    return info


class DocumentRendererHelper:
    """Loads full document manifests, extracts ZIP assets, and renders cached PDF pages."""

    def __init__(self, data_dir: Path) -> None:
        self.cache_dir = data_dir / "render_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.pdf_cache_dir = self.cache_dir / "pdf_pages"
        self.pdf_cache_dir.mkdir(parents=True, exist_ok=True)
        self.extracted_pdf_dir = self.cache_dir / "extracted_pdfs"
        self.extracted_pdf_dir.mkdir(parents=True, exist_ok=True)

    def _open_note_zip(self, abs_path: Path) -> tuple[zipfile.ZipFile, bool]:
        """Return (ZipFile, is_xnotes_pdf_embedded)."""
        ext = abs_path.suffix.lower()
        if ext in (".xnote", ".xcanvas"):
            return zipfile.ZipFile(abs_path, "r"), False
        if ext == ".pdf":
            embedded = extract_embedded_xnote_from_pdf(abs_path)
            if embedded:
                import io
                return zipfile.ZipFile(io.BytesIO(embedded), "r"), True
        raise ValueError("not a zip-backed xnotes file")

    def load_document(self, abs_path: Path, rel_path: str) -> dict[str, Any]:
        ext = abs_path.suffix.lower()
        if ext == ".pdf":
            embedded = extract_embedded_xnote_from_pdf(abs_path)
            if embedded is None:
                count = _parse_pdf_page_count(abs_path)
                sizes = _parse_pdf_page_sizes(abs_path, count)
                dpi = 150
                scale = dpi / 72.0
                pages = [
                    {
                        "width": round(w * scale, 2),
                        "height": round(h * scale, 2),
                        "pdf_page": idx,
                        "pdf_turn": 0,
                        "items": [],
                        "style": {},
                        "margins": {},
                        "rooms": [],
                    }
                    for idx, (w, h) in enumerate(sizes)
                ]
                return {
                    "format": "xnote",
                    "rel_path": rel_path,
                    "title": abs_path.stem,
                    "source_kind": "plain_pdf",
                    "dpi": dpi,
                    "has_pdf": True,
                    "bookmarks": [],
                    "pages": pages,
                    "style": {},
                    "margins": {},
                    "templates": {},
                    "flow": None,
                    "markups": {},
                }

        zf, from_pdf = self._open_note_zip(abs_path)
        with zf:
            names = set(zf.namelist())
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            templates: dict[str, Any] = {}
            for name in names:
                if name.startswith("templates/") and name.endswith(".xtemplate"):
                    key = name[len("templates/") : -len(".xtemplate")]
                    try:
                        templates[key] = json.loads(zf.read(name).decode("utf-8"))
                    except Exception:
                        pass

            flow_data = None
            if "flow.xml" in names:
                flow_data = parse_flow_xml(zf.read("flow.xml"))

            markups: dict[int, list[dict[str, Any]]] = {}
            if "markups.xfdf" in names:
                markups = parse_markups_xfdf(zf.read("markups.xfdf"))

            manifest["rel_path"] = rel_path
            manifest["title"] = abs_path.stem
            manifest["source_kind"] = "xnotes_pdf" if from_pdf else ext.lstrip(".")
            manifest["templates"] = templates
            manifest["flow"] = flow_data
            manifest["markups"] = {str(k): v for k, v in markups.items()}
            return manifest

    def read_bundle_asset(self, abs_path: Path, asset_name: str) -> tuple[bytes, str]:
        """Read an asset (image/audio) from .xnote / .xcanvas / xnotes PDF."""
        clean = asset_name.lstrip("/")
        if ".." in Path(clean).parts:
            raise ValueError("invalid asset path")
        zf, _ = self._open_note_zip(abs_path)
        with zf:
            data = zf.read(clean)
        low = clean.lower()
        if low.endswith(".svg"):
            mime = "image/svg+xml"
        elif low.endswith(".png"):
            mime = "image/png"
        elif low.endswith(".jpg") or low.endswith(".jpeg"):
            mime = "image/jpeg"
        elif low.endswith(".webp"):
            mime = "image/webp"
        elif low.endswith(".m4a") or low.endswith(".mp4"):
            mime = "audio/mp4"
        elif low.endswith(".ogg"):
            mime = "audio/ogg"
        elif low.endswith(".wav"):
            mime = "audio/wav"
        else:
            mime = "application/octet-stream"
        return data, mime

    def _ensure_source_pdf(self, abs_path: Path, file_sha256: str) -> Path:
        if abs_path.suffix.lower() == ".pdf":
            return abs_path
        cached = self.extracted_pdf_dir / f"{file_sha256}.pdf"
        if cached.is_file() and cached.stat().st_size > 0:
            return cached
        with zipfile.ZipFile(abs_path, "r") as zf:
            data = zf.read("assets/source.pdf")
        tmp = self.extracted_pdf_dir / f".tmp-{file_sha256}.pdf"
        tmp.write_bytes(data)
        os.replace(tmp, cached)
        return cached

    def render_pdf_page_png(
        self,
        abs_path: Path,
        file_sha256: str,
        page_index_zero_based: int,
        dpi: int = 150,
    ) -> bytes:
        dpi = max(72, min(300, int(dpi)))
        page_1 = page_index_zero_based + 1
        cache_file = self.pdf_cache_dir / f"{file_sha256}_p{page_1}_r{dpi}.png"
        if cache_file.is_file():
            return cache_file.read_bytes()

        pdf_file = self._ensure_source_pdf(abs_path, file_sha256)
        with _PDF_RENDER_LOCK:
            if cache_file.is_file():
                return cache_file.read_bytes()
            out_prefix = self.pdf_cache_dir / f".tmp-{file_sha256}-p{page_1}-r{dpi}"
            proc = subprocess.run(
                [
                    "pdftoppm",
                    "-png",
                    "-r",
                    str(dpi),
                    "-f",
                    str(page_1),
                    "-l",
                    str(page_1),
                    "-singlefile",
                    str(pdf_file),
                    str(out_prefix),
                ],
                capture_output=True,
                text=True,
                timeout=30.0,
            )
            produced = Path(f"{out_prefix}.png")
            if proc.returncode != 0 or not produced.is_file():
                raise RuntimeError(f"pdftoppm failed: {proc.stderr.strip()}")
            os.replace(produced, cache_file)
            return cache_file.read_bytes()
