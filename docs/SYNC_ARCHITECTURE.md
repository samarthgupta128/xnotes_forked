# XNotes Private Cloud & Multi-Device Sync Architecture

This document defines the end-to-end architecture for syncing XNotes (`.xnote`, `.xcanvas`, `.pdf`, `.xtemplate`, and folders) across **Linux Desktop**, **Windows Desktop**, and **multiple Android devices** over **Tailscale** and **same-network Wi-Fi**, while keeping full local-first storage and transferring **only deltas/changes**.

---

## 1. Core Principles & Decisions (Zero Mistakes)

1. **Local-First Storage on Every Device**
   - Every device keeps its own full local copy of the notes folder (e.g., `~/XNotes` on Linux, `%USERPROFILE%\XNotes` on Windows, user-selected SAF/App folder on Android).
   - Opening, reading, zooming, peeling tape, playing audio, or annotating works **100% offline** with zero network latency.

2. **Private Cloud Topology: Hub-and-Spoke over Tailscale + LAN Discovery**
   - **Why Hub-and-Spoke beats pure P2P**:
     - Mobile devices sleep and go offline frequently. If Phone A edits a note while Phone B is asleep, pure P2P cannot sync when Phone A later sleeps.
     - With your **Linux Workstation (`xnotes-syncd` / XNotes Linux)** acting as the **always-available Private Cloud Hub** on your Tailnet (e.g. `http://trail-blazer:8420` or `http://100.66.52.112:8420`), any device pushes/pulls changes whenever it wakes up or connects.
     - When on the **same Wi-Fi**, Tailscale automatically upgrades connections to **direct LAN peer-to-peer UDP** (full Wi-Fi bandwidth, zero DERP relay). In addition, a lightweight **UDP LAN mDNS/beacon discovery (`8421`)** allows same-Wi-Fi discovery even if Tailscale is temporarily paused.
     - Optional future upgrade: Any desktop node (Windows or Linux) can run in `hub` mode or `client` mode; only the Hub role needs to be enabled on one primary machine.

3. **Security & Pairing (Never Expose Raw Notes on Wi-Fi)**
   - Tailscale already provides WireGuard encryption + device-level ACLs.
   - Because the sync daemon also listens on LAN for same-Wi-Fi discovery, **every API and WebSocket request requires `Authorization: Bearer <token>`** (32-byte CSPRNG secret).
   - Pairing uses a short-lived **6-digit pairing code** or **QR payload** (`xnotes://pair?host=<tailscale_ip>&lan=<lan_ip>&port=8420&code=<otp>`) exchanged once via `POST /api/v1/pair` to issue a per-device bearer token stored locally.

4. **Delta Sync Protocol ("Only Sync Changes in Notes")**
   - **Change Feed (`GET /api/v1/changes?since=<seq>`)**:
     - Server maintains a monotonic SQLite sequence log (`seq = 1, 2, 3, ...`) tracking `rel_path`, `rev`, `sha256`, `size`, `mtime_ns`, `deleted`, `origin_device`.
     - Unchanged notes transfer **0 bytes** — only a tiny JSON cursor check.
   - **FastCDC Content-Defined Chunking (Sub-file Delta Transfer)**:
     - Both `.xnote`/`.xcanvas` (per `ZipTail.kt`: assets at front, `manifest.json` at tail) and annotated `.pdf` (per `XnotesPdf.kt`: incremental tail appended at end) keep unchanged media/PDF bytes intact while modifying only the tail or inserted assets.
     - Using deterministic **FastCDC (Gear-hash chunking: min 16 KB, avg 64 KB, max 256 KB)**:
       - When a 50 MB PDF-backed `.xnote` gets new ink strokes, ~99.8% of chunks match the previous version's SHA-256 chunk list.
       - `POST /api/v1/sync/plan` checks which chunk hashes the server already holds (from the prior file version or chunk cache).
       - Client uploads **only missing chunks** (`PUT /api/v1/chunks/{sha256}` / batch upload) and commits (`POST /api/v1/sync/commit`).
       - Downloads work identically in reverse (`GET /api/v1/files/chunks?path=...` + `POST /api/v1/chunks/batch`), reusing identical chunks from the device's existing local file!
       - Receiver verifies **full-file SHA-256** after stitching before atomically swapping (`temp -> fsync -> replace`).

5. **Conflict Safety & Torn-Write Protection**
   - **Optimistic Concurrency**: Every commit carries `parent_sha256` (last synced hash).
   - If `server.current_sha256 != parent_sha256` and `server.current_sha256 != new_sha256`, **both versions are preserved**: the incoming divergent version is saved as `<stem> (conflict <device> <timestamp>).<ext>` so zero handwritten ink or notes are ever lost.
   - **Torn-Write Guard**: Because `ZipTail` and `XnotesPdf` rewrite tails in place, the file watcher debounces edits (800 ms stability window) AND validates ZIP EOCD / PDF `%%EOF` structure before computing chunks or syncing.
   - **Delete Propagation + Safety Net**: Deletions propagate via `deleted=1` tombstones in `sync_index.db`, while moving replaced/deleted local files into `.xnotes-trash/` (auto-pruned after 30 days) for local recovery.

---

## 2. Max-Productivity Cross-Platform Route

| Layer | Linux (Phase 1) | Android (Phase 2) | Windows (Phase 3) |
|---|---|---|---|
| **Sync Engine & Protocol** | Python `xnotes_sync` package (HTTP/WS Hub + Client + FastCDC + SQLite + systemd daemon) | Native Kotlin `SyncEngine` inside `xnotes-android` speaking the exact same HTTP/WS + FastCDC API | Same Python `xnotes_sync` package (or packaged binary), identical protocol |
| **Desktop Viewer / App UI** | Native GTK3 + WebKit2 desktop window (`xnotes-desktop`) hosting shared HTML5 Canvas/SVG/Audio/PDF viewer + Sync Hub UI | Existing Jetpack Compose + GLES `xnotes-android` editor + Sync Settings / Status sheet | Native Edge WebView2 desktop window hosting the **exact same HTML5/JS UI + Python backend** (~95% code reuse) |

---

## 3. Sync API Contract (`v1`)

- `GET /api/v1/health` (unauthenticated minimal status: `service`, `protocol_version`, `device_name`, `requires_auth`)
- `POST /api/v1/pair` (exchanges one-time pairing code -> persistent `device_token`)
- `GET /api/v1/status` (device info, Tailscale IP, LAN IP, folder stats, connected peers, recent activity)
- `GET /api/v1/changes?since=<seq>` (incremental file events + tombstones)
- `GET /api/v1/files/chunks?path=<rel_path>` (ordered FastCDC chunk list `[hash, size]` + `sha256` + `rev`)
- `POST /api/v1/sync/plan` (`{ path, parent_sha256, new_sha256, chunks: [{hash, size}] }` -> `{ status, missing_hashes }`)
- `PUT /api/v1/chunks/{sha256}` & `POST /api/v1/chunks/batch` (upload missing chunks, gzip-supported)
- `POST /api/v1/chunks/fetch` (download missing chunks in batch for a file)
- `POST /api/v1/sync/commit` (stitches file from base + uploaded chunks, verifies `new_sha256`, atomically replaces or creates conflict copy, emits WS broadcast)
- `POST /api/v1/files/delete` (`{ path, parent_sha256 }` -> tombstone + trash)
- `POST /api/v1/files/move` (`{ from_path, to_path }` -> atomic move/rename)
- `WS /api/v1/events` (real-time push notifications `{ type: "change", seq, path }`)

---

## 4. Phased Delivery Roadmap

### Phase 1: Linux Private Cloud Hub + Native Linux Desktop App (Current)
- `desktop/xnotes_sync/`: FastCDC chunker, SQLite state store, ZIP/PDF integrity validator, HTTP/WebSocket sync server & client, Tailscale/LAN discovery & pairing, systemd user daemon installer.
- `desktop/xnotes_app/`: Native GTK3 + WebKit2 Linux desktop app with:
  - Note Explorer (folders, grid/list view, search, sort, file metadata, sync badges, conflict viewer).
  - High-fidelity Document Viewer for `.xnote`, `.xcanvas`, and `.pdf` (including embedded `.xnote` annotations inside xnotes PDFs):
    - Pressure-sensitive & calligraphic strokes, neon glow, highlighter (normal & inverse), dashed strokes, taper.
    - Geometric shapes (rect, circle, triangle, polygon, star, line, arrow, connectors, freehand SVG paths, labels).
    - Rich text boxes & `flow.xml` document flow (headings, lists, checkboxes, tables, code blocks, quotes, LaTeX display).
    - Embedded images (PNG/SVG with crop/flip/rotation), interactive Tape (click to peel/cover!), inline Audio player (`.m4a` playback + waveform peaks), PDF page backgrounds (`pdftoppm` crisp zoom rendering), bookmarks sidebar, dark/light/paper modes, zoom/pan, keyboard shortcuts.
  - Private Cloud Control Center: Tailscale status, LAN IP, one-click pairing code / QR display, remote hub connection mode (so Linux can ALSO act as a client to another hub if desired!), live sync log, manual "Sync Now".

### Phase 2: Extend `xnotes-android`
- Add `INTERNET` + `ACCESS_NETWORK_STATE` + optional `NEARBY_WIFI_DEVICES` / mDNS discovery (`NsdManager`) to `AndroidManifest.xml`.
- Implement Kotlin `FastCdc.kt`, `SyncClient.kt`, `SyncStateStore.kt`, and `WorkManager` background sync + foreground save-hook sync against SAF `DocumentFile` / `AppStorageDocumentsProvider`.
- Add "Cloud & Sync" section in `PreferencesPane.kt` / `Backstage.kt`: scan QR or enter Tailscale/LAN host + pairing code, show sync status badges in explorer, surface conflict copies cleanly.

### Phase 3: Windows Desktop App
- Package `desktop/xnotes_sync` + `desktop/xnotes_app` UI inside a lightweight Windows Edge WebView2 launcher (`xnotes-windows`), using Windows Tailscale/LAN discovery, `%USERPROFILE%\XNotes`, and `.exe` installer/shortcut.
