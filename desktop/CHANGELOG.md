# Changelog

All notable changes to **XNotes Desktop** are documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2027-01-01

### Added
- **Folder-first Home Explorer**: Opens to top-level folders as Material 3 cards with item counts, subfolder counts, latest modified timestamps, clickable `Home › ...` breadcrumbs, `↑ Up` navigation, collapsible sidebar tree (including empty folders), and an `All Files` / `Folders` flat toggle.
- **Android-parity Canvas Renderer (`xnotes_app/ui/renderer.js`)**:
  - Variable-width `StrokeEngine` ribbon builder with logistic pressure, nib direction thinning, speed modulation (`samples[4]` / `samples[3]`), and smooth start/end taper.
  - Offscreen scratch compositing for opaque highlighters (`screen` / `multiply`) and translucent strokes, plus 4-pass neon bloom.
  - Exact 4×5 `PdfColorFilter` matrix pipeline with cached offscreen canvases and `Original` / `Dark` / `OLED` / `Sepia` presets + sliders.
  - Safe recursive-descent `.xtemplate` evaluator (zero `eval()` / `new Function()`).
  - Margin-strip ruling on expanded PDF pages, UML connector heads, image orientation/flip/crop, study tape patterns with click-to-peel, interactive canvas `AudioPill` waveform scrubbing, `BookmarkCorner` ribbons, and `PageLayers` ordering.
- **Material 3 Desktop UI**: Default Bubblegum palette with `Dark`, `Light`, and `OLED` surface modes, all 12 preset palettes, `36px` multi-tab bar, auto-hiding `ZoomPill` (`1500ms` linger + pin lock), `Filter ▾`, `Layers ▾`, side-by-side Split View, `Ctrl+F` find, `Ctrl+K` command palette, and `F5` presentation mode with laser pointer.
- **Hardened `XNotes PDF` Support**: Validates embedded `.xnote` ZIP streams (`manifest.json` check), handles direct/indirect `/Length`, `/Filter /FlateDecode` decompression, word-boundary object matching, incremental updates, multiple `endstream` candidates, EOCD-bounded recovery, and graceful base-PDF fallback with toast notice.
- **Vector Export & Thumbnails (`xnotes_app/exporter.py`)**: Cairo/PIL PDF & PNG export (`include_tape=False` and `adapt_ink=False` by default matching Android) with cached page-0 thumbnails.
- **PC-local SQLite FTS5 Search (`xnotes_app/search_index.py`)**: Incremental SHA-256 search index across notes, flow text, markups, and PDFs stored strictly outside the synced notes folder.
- **Strict One-Way Read-Only Mirror**: Enforced across both UI and backend (`SyncClient(read_only=True)`, HTTP `403` on legacy write routes, local state stored in `data_dir/local_state.json`).
- **Private FastCDC Sync Hub (`xnotes_sync`)**: Pure Python stdlib deterministic Gear-hash chunking, WebSocket live updates, Tailscale status detection, UDP LAN discovery, QR/OTP pairing, and device revocation.
- **Release Packaging & Docs**: `pyproject.toml`, portable `install.sh` / `uninstall.sh`, systemd example, GitHub Actions CI, issue/PR templates, and full `docs/` suite.

### Fixed
- Reversed stroke segment quad winding to strictly clockwise (`+1`) in both `renderer.js` and `exporter.py` to match `arc(..., false)`, eliminating holes punched at stroke joints under the nonzero fill rule.
- Restored `ensureThumbObserver()` in `app.js` so the folder-first explorer renders reliably.
- Styled `<select>` dropdowns explicitly with `color-scheme` and dark surface colors to prevent white-on-light native WebKitGTK dropdowns in dark/OLED modes.
- Unwrapped JSON error bodies in `apiGet()` for clean user-facing error toasts.
