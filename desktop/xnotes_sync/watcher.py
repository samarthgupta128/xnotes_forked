"""Debounced filesystem watcher for notes_dir with torn-write stability checks."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Callable

from .integrity import is_ignored_relpath
from .store import FileRecord, SyncStore


class WorkspaceWatcher:
    """Watches notes_dir for stabilized changes and triggers SyncStore scans."""

    def __init__(
        self,
        store: SyncStore,
        poll_interval: float = 1.5,
        debounce_sec: float = 0.7,
        on_changes: Callable[[list[FileRecord]], None] | None = None,
    ) -> None:
        self.store = store
        self.poll_interval = poll_interval
        self.debounce_sec = debounce_sec
        self.on_changes = on_changes
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pending_stats: dict[str, tuple[int, int, float]] = {}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="xnotes-watcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _snapshot_disk(self) -> dict[str, tuple[int, int]]:
        snap: dict[str, tuple[int, int]] = {}
        for root, dirs, files in os.walk(self.store.notes_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in files:
                p = Path(root) / name
                rel = p.relative_to(self.store.notes_dir).as_posix()
                if is_ignored_relpath(rel):
                    continue
                try:
                    st = p.stat()
                    snap[rel] = (st.st_size, st.st_mtime_ns)
                except OSError:
                    continue
        return snap

    def _run(self) -> None:
        last_snap = self._snapshot_disk()
        while not self._stop.wait(self.poll_interval):
            now = time.monotonic()
            cur = self._snapshot_disk()
            ready_to_scan = False

            # Detect added/modified files and wait until size+mtime stay stable for debounce_sec
            for rel, meta in cur.items():
                if last_snap.get(rel) != meta:
                    self._pending_stats[rel] = (meta[0], meta[1], now)

            # Check deletions
            for rel in list(last_snap.keys()):
                if rel not in cur:
                    self._pending_stats.pop(rel, None)
                    ready_to_scan = True

            for rel, (sz, mt, changed_at) in list(self._pending_stats.items()):
                cur_meta = cur.get(rel)
                if cur_meta != (sz, mt):
                    if cur_meta is None:
                        del self._pending_stats[rel]
                        ready_to_scan = True
                    else:
                        self._pending_stats[rel] = (cur_meta[0], cur_meta[1], now)
                elif (now - changed_at) >= self.debounce_sec:
                    del self._pending_stats[rel]
                    ready_to_scan = True

            last_snap = cur
            if ready_to_scan:
                try:
                    events = self.store.scan_local_workspace()
                    if events and self.on_changes:
                        self.on_changes(events)
                except Exception:
                    pass
