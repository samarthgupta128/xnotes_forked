"""File filtering and structural integrity guards for XNotes documents.

Prevents torn writes (e.g. mid-save ZipTail or XnotesPdf incremental updates)
from being indexed or synced across devices.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

SYNCABLE_EXTENSIONS = frozenset({".xnote", ".xcanvas", ".pdf", ".xtemplate"})
IGNORED_NAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})
IGNORED_PREFIXES = (".", "~$")
IGNORED_SUFFIXES = (".tmp", ".part", ".swp", ".lock")


def is_ignored_relpath(rel_path: str) -> bool:
    """True if any path component is hidden/temp or extension isn't a synced note asset."""
    parts = Path(rel_path).parts
    if not parts:
        return True
    for part in parts:
        if part in IGNORED_NAMES:
            return True
        if any(part.startswith(p) for p in IGNORED_PREFIXES):
            return True
    name = parts[-1]
    low = name.lower()
    if any(low.endswith(s) for s in IGNORED_SUFFIXES):
        return True
    ext = Path(low).suffix
    return ext not in SYNCABLE_EXTENSIONS


def validate_document_file(path: Path) -> tuple[bool, str]:
    """Verify a file is structurally complete before syncing or committing."""
    if not path.is_file():
        return False, "not a regular file"
    size = path.stat().st_size
    if size == 0:
        return False, "empty file"

    ext = path.suffix.lower()
    if ext in (".xnote", ".xcanvas"):
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = set(zf.namelist())
                if "manifest.json" not in names:
                    return False, "missing manifest.json"
                with zf.open("manifest.json", "r") as mf:
                    data = json.load(mf)
                expected_fmt = "xnote" if ext == ".xnote" else "xcanvas"
                if data.get("format") != expected_fmt:
                    return False, f"unexpected format {data.get('format')!r}"
            return True, "ok"
        except Exception as exc:
            return False, f"invalid zip bundle: {exc}"

    if ext == ".pdf":
        try:
            with path.open("rb") as f:
                head = f.read(16)
                if not head.startswith(b"%PDF-"):
                    return False, "missing %PDF- header"
                tail_len = min(size, 4096)
                f.seek(size - tail_len)
                tail = f.read(tail_len)
                if b"%%EOF" not in tail:
                    return False, "missing %%EOF trailer"
            return True, "ok"
        except Exception as exc:
            return False, f"unreadable pdf: {exc}"

    if ext == ".xtemplate":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "xtemplate" not in data:
                return False, "missing xtemplate key"
            return True, "ok"
        except Exception as exc:
            return False, f"invalid xtemplate: {exc}"

    return True, "ok"
