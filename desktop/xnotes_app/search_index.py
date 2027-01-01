"""PC-local SQLite FTS5 full-text search index for XNotes documents (never writes into notes_dir)."""

from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import threading
import zipfile
from pathlib import Path
from typing import Any

from .doc_reader import extract_embedded_xnote_from_pdf, parse_flow_xml, parse_markups_xfdf


def _extract_pdf_text_pages(pdf_path: Path, max_pages: int = 200) -> list[str]:
    """Extract per-page text from a PDF using pdftotext when installed."""
    try:
        proc = subprocess.run(
            ["pdftotext", "-l", str(max_pages), str(pdf_path), "-"],
            capture_output=True,
            text=True,
            timeout=15.0,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.split("\f")
    except Exception:
        pass
    return []


def extract_document_text_pages(abs_path: Path) -> list[dict[str, Any]]:
    """Return [{page: int, text: str}, ...] across .xnote, .xcanvas, .xtemplate, and .pdf."""
    ext = abs_path.suffix.lower()
    pages_out: list[dict[str, Any]] = []
    try:
        if ext in (".xnote", ".xcanvas"):
            with zipfile.ZipFile(abs_path, "r") as zf:
                names = set(zf.namelist())
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                raw_pages = manifest.get("pages") or ([{"items": manifest.get("items") or []}] if ext == ".xcanvas" else [])
                markups = parse_markups_xfdf(zf.read("markups.xfdf")) if "markups.xfdf" in names else {}

                for idx, pg in enumerate(raw_pages):
                    parts: list[str] = []
                    for it in pg.get("items") or []:
                        if it.get("text"):
                            parts.append(str(it["text"]))
                        lbl = it.get("label")
                        if isinstance(lbl, dict) and lbl.get("text"):
                            parts.append(str(lbl["text"]))
                    for mk in markups.get(idx, []):
                        if mk.get("text"):
                            parts.append(str(mk["text"]))
                        if mk.get("note"):
                            parts.append(str(mk["note"]))
                    pages_out.append({"page": idx, "text": "\n".join(parts)})

                if "flow.xml" in names:
                    flow = parse_flow_xml(zf.read("flow.xml"))
                    flow_lines: list[str] = []
                    for b in flow.get("blocks") or []:
                        if b.get("kind") == "table":
                            for row in b.get("rows") or []:
                                for cell in row:
                                    for p in cell:
                                        flow_lines.append("".join(r.get("text", "") for r in p.get("runs") or []))
                        else:
                            flow_lines.append("".join(r.get("text", "") for r in b.get("runs") or []))
                    ftext = "\n".join(x for x in flow_lines if x.strip())
                    if ftext:
                        if pages_out:
                            pages_out[0]["text"] = (pages_out[0]["text"] + "\n" + ftext).strip()
                        else:
                            pages_out.append({"page": 0, "text": ftext})
        elif ext == ".pdf":
            embedded = extract_embedded_xnote_from_pdf(abs_path)
            markups_map: dict[int, list[dict[str, Any]]] = {}
            extra_by_page: dict[int, list[str]] = {}
            if embedded:
                with zipfile.ZipFile(io.BytesIO(embedded), "r") as zf:
                    names = set(zf.namelist())
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                    if "markups.xfdf" in names:
                        markups_map = parse_markups_xfdf(zf.read("markups.xfdf"))
                    for idx, pg in enumerate(manifest.get("pages") or []):
                        for it in pg.get("items") or []:
                            if it.get("text"):
                                extra_by_page.setdefault(idx, []).append(str(it["text"]))
                            lbl = it.get("label")
                            if isinstance(lbl, dict) and lbl.get("text"):
                                extra_by_page.setdefault(idx, []).append(str(lbl["text"]))
            pdf_pages = _extract_pdf_text_pages(abs_path)
            total = max(len(pdf_pages), max(extra_by_page.keys(), default=-1) + 1, max(markups_map.keys(), default=-1) + 1)
            for idx in range(total):
                parts = []
                if idx < len(pdf_pages) and pdf_pages[idx].strip():
                    parts.append(pdf_pages[idx].strip())
                parts.extend(extra_by_page.get(idx, []))
                for mk in markups_map.get(idx, []):
                    if mk.get("text"):
                        parts.append(str(mk["text"]))
                    if mk.get("note"):
                        parts.append(str(mk["note"]))
                if parts:
                    pages_out.append({"page": idx, "text": "\n".join(parts)})
        elif ext == ".xtemplate":
            data = json.loads(abs_path.read_text(encoding="utf-8"))
            title = str(data.get("name") or data.get("title") or abs_path.stem)
            pages_out.append({"page": 0, "text": title})
    except Exception:
        pass
    return pages_out


class SearchIndex:
    """Thread-safe SQLite FTS5 search index under data_dir/search.db."""

    def __init__(self, data_dir: Path) -> None:
        self.db_path = data_dir / "search.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS indexed_meta (
                    rel_path TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts
                USING fts5(rel_path UNINDEXED, title, body, tokenize='unicode61')
                """
            )
            self._conn.commit()

    def sync_records(self, records: list[tuple[str, str, Path]]) -> None:
        """Incrementally index [(rel_path, sha256, abs_path), ...]."""
        with self._lock:
            existing = {
                row[0]: row[1]
                for row in self._conn.execute("SELECT rel_path, sha256 FROM indexed_meta").fetchall()
            }
            live_paths = set()
            for rel_path, sha256, abs_path in records:
                live_paths.add(rel_path)
                if existing.get(rel_path) == sha256:
                    continue
                if not abs_path.is_file():
                    continue
                pages = extract_document_text_pages(abs_path)
                body = "\n".join(p["text"] for p in pages if p.get("text"))
                self._conn.execute("DELETE FROM docs_fts WHERE rel_path = ?", (rel_path,))
                self._conn.execute(
                    "INSERT INTO docs_fts (rel_path, title, body) VALUES (?, ?, ?)",
                    (rel_path, abs_path.stem, body),
                )
                self._conn.execute(
                    "INSERT OR REPLACE INTO indexed_meta (rel_path, sha256) VALUES (?, ?)",
                    (rel_path, sha256),
                )
            for stale in set(existing.keys()) - live_paths:
                self._conn.execute("DELETE FROM docs_fts WHERE rel_path = ?", (stale,))
                self._conn.execute("DELETE FROM indexed_meta WHERE rel_path = ?", (stale,))
            self._conn.commit()

    def count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) FROM indexed_meta").fetchone()
            return int(row[0]) if row else 0

    def search(self, query: str, limit: int = 50) -> list[dict[str, Any]]:
        tokens = [t.replace('"', "") for t in query.strip().split() if t.strip()]
        if not tokens:
            return []
        fts_q = " ".join(f'"{t}"*' for t in tokens[:8])
        with self._lock:
            try:
                rows = self._conn.execute(
                    """
                    SELECT rel_path, snippet(docs_fts, 2, '', '', '…', 14)
                    FROM docs_fts
                    WHERE docs_fts MATCH ?
                    LIMIT ?
                    """,
                    (fts_q, int(limit)),
                ).fetchall()
                return [{"rel_path": r[0], "snippet": r[1] or ""} for r in rows]
            except sqlite3.OperationalError:
                like_q = f"%{query.strip()}%"
                rows = self._conn.execute(
                    "SELECT rel_path, substr(body, 1, 90) FROM docs_fts WHERE title LIKE ? OR body LIKE ? LIMIT ?",
                    (like_q, like_q, int(limit)),
                ).fetchall()
                return [{"rel_path": r[0], "snippet": r[1] or ""} for r in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
