# Architecture Overview

## Module Layout

```text
xnotes_sync/                # Pure-stdlib sync engine
├── fastcdc.py              # Deterministic Gear-hash content-defined chunking
├── integrity.py            # Extension filtering & structural validation
├── store.py                # SQLite WAL index, chunk lookup, atomic commit, trash
├── watcher.py              # Debounced filesystem watcher (torn-write guard)
├── ws.py                   # Minimal RFC 6455 WebSocket server & reconnect client
├── network.py              # Tailscale CLI probe, LAN IPs, OTP, UDP beacon
├── qr.py                   # Pure-Python ISO/IEC 18004 QR SVG generator
├── server.py               # Threaded HTTP/WS server
├── client.py               # Delta sync client (supports read_only=True mirror)
└── __main__.py             # Headless daemon & systemd unit helper

xnotes_app/                 # Viewer, renderer, search, export, desktop shell
├── doc_reader.py           # .xnote/.xcanvas/.xtemplate/XNotes PDF loader + folders
├── stroke_and_template.py  # Pure-Python StrokeEngine, PdfColorFilter, TemplateEval
├── search_index.py         # PC-local SQLite FTS5 incremental search index
├── exporter.py             # Cairo/PIL vector PDF/PNG export & cached thumbnails
├── main.py                 # Loopback local API, GTK3/WebKit2 window, CLI
└── ui/
    ├── index.html          # Single-page UI (zero edit modals/routes)
    ├── app.css             # Material 3 CSS tokens (Dark / Light / OLED)
    ├── renderer.js         # Self-contained HTML5 Canvas renderer (zero eval)
    ├── app.js              # Folder-first explorer, tabs, viewer, sync UI
    └── xnotes.svg          # App icon
```

## Storage Separation

Your notes folder (`XNOTES_DIR`, default `~/XNotes`) contains **only** synced document files. All runtime state lives under `XDG_DATA_HOME/xnotes-desktop/`:

- `sync.db` — FastCDC chunk map, sequence log, hashed device tokens
- `search.db` — SQLite FTS5 full-text search index
- `local_state.json` — Theme mode, preset, filter sliders, expanded folders, recents
- `render_cache/` — Extracted source PDFs, rasterized PDF pages, cached thumbnails
- `staging_chunks/` — In-flight uploads/downloads (cleaned on commit)
- `trash/` — Safely archived superseded/deleted files

## Rendering Pipeline Fidelity

1. **Page Style Resolution**: Respects per-page vs document-level `template` keys so document settings never leak onto pages with a different template.
2. **Templates & Rulings**: Safe recursive-descent expression parser evaluates `.xtemplate` shapes, hatches, repeats, paths, and images (`template:<key>/<src>`). Margin-strip ruling paints expanded PDF note bands.
3. **PDF Colour Filter**: Exact 4×5 matrix transform (`contrast`, `invert`, `brightness`, `sepia`) applied in `[0..255]` space and cached on offscreen canvases (JS) or via PIL (Python export).
4. **Stroke Ribbon Geometry (`StrokeEngine`)**:
   - Modulates width with logistic pressure (`k=8.0`), nib direction thinning, `samples[4]` speed `widthFactor` (or `samples[3]` velocity fallback), and start/end taper.
   - Every segment quad uses **strictly clockwise (`+1`) winding** in screen coordinates (`x` right, `y` down) to match `arc(..., false)` so overlapping quads and swept corner discs sum to `≥ +1` and never punch holes under nonzero fill.
   - Highlighters and translucent strokes paint opaquely into a scratch layer first, then composite once (`screen` for inverse highlighter, `multiply` for standard highlighter, `source-over` otherwise).
   - Neon strokes layer 3 halo passes + a crisp white-hot core.
5. **Layer Order**: Template/ruling → PDF raster → XFDF markups → `fill` shapes → flow text → images → shapes/glyphs → text items → strokes → study tape → `AudioPill` → `BookmarkCorner`.

## Hardened XNotes PDF Extraction

`extract_embedded_xnote_from_pdf()` supports direct and indirect `/XNotes` dictionary references, exact word-boundary object matching (`(?<!\d)N\s+G\s+obj`), direct and indirect `/Length`, `/Filter /FlateDecode` (and raw zlib detection), multi-candidate `endstream` scanning, and EOCD (`PK\x05\x06`) bounded slicing. Every candidate is validated with `zipfile.ZipFile` + `"manifest.json" in zf.namelist()`. If an embedded overlay is genuinely unreadable, `load_document()` falls back gracefully to the base PDF with an `xnotes_warning` notice.
