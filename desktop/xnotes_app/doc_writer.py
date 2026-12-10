"""Safe, asset-preserving .xnote creation and annotation writer matching DocumentCodec.kt."""

from __future__ import annotations

import json
import os
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any


def create_blank_xnote(
    dest_path: Path,
    pattern: str = "lines",
    title: str = "",
    initial_text: str = "",
) -> None:
    """Create a valid, DocumentCodec-compatible .xnote bundle atomically."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    if initial_text.strip():
        items.append(
            {
                "kind": "text",
                "pos": [96.0, 110.0],
                "width": 1048.0,
                "text": initial_text,
                "rgba": [28, 30, 36, 255],
                "point_size": 14.0,
                "auto_color": True,
            }
        )

    manifest = {
        "format": "xnote",
        "version": 1,
        "writer": 45,
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dpi": 150,
        "has_pdf": False,
        "bookmarks": [],
        "pages": [
            {
                "width": 1240.0,
                "height": 1754.0,
                "pdf_page": None,
                "items": items,
            }
        ],
    }
    if pattern and pattern != "none":
        manifest["style"] = {"template": pattern}

    tmp = dest_path.parent / f".tmp-{uuid.uuid4().hex}.xnote"
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")).encode("utf-8"))
        os.replace(tmp, dest_path)
    finally:
        tmp.unlink(missing_ok=True)


def append_items_to_xnote(
    note_path: Path,
    page_index: int,
    new_items: list[dict[str, Any]],
) -> None:
    """Append strokes or text items to a page in .xnote while keeping front assets byte-identical."""
    if not new_items:
        return
    ext = note_path.suffix.lower()
    if ext not in (".xnote", ".xcanvas"):
        raise ValueError("can only append items to .xnote or .xcanvas")

    tmp = note_path.parent / f".tmp-{uuid.uuid4().hex}{ext}"
    try:
        with zipfile.ZipFile(note_path, "r") as src_zf:
            manifest = json.loads(src_zf.read("manifest.json").decode("utf-8"))
            if ext == ".xnote":
                pages = manifest.get("pages") or []
                if not (0 <= page_index < len(pages)):
                    raise IndexError(f"page_index {page_index} out of range")
                pages[page_index].setdefault("items", []).extend(new_items)
            else:
                manifest.setdefault("items", []).extend(new_items)

            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as dst_zf:
                for info in src_zf.infolist():
                    if info.filename == "manifest.json":
                        continue
                    data = src_zf.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.compress_type = (
                        zipfile.ZIP_STORED if info.filename.startswith("assets/") else zipfile.ZIP_DEFLATED
                    )
                    dst_zf.writestr(out_info, data)
                dst_zf.writestr(
                    "manifest.json",
                    json.dumps(manifest, separators=(",", ":")).encode("utf-8"),
                )
        os.replace(tmp, note_path)
    finally:
        tmp.unlink(missing_ok=True)
