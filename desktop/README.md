<p align="center">
  <img src="xnotes_app/ui/xnotes.svg" width="88" height="88" alt="XNotes Desktop logo" />
</p>

<h1 align="center">XNotes Desktop</h1>

<p align="center">
  A lightweight, read-only Linux desktop viewer and private FastCDC delta-sync companion for
  <strong>XNotes</strong> notebooks (<code>.xnote</code>), infinite canvases (<code>.xcanvas</code>),
  templates (<code>.xtemplate</code>), and annotated <strong>XNotes PDFs</strong>.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.0.0-ff6b9a?style=flat-square" alt="Version 1.0.0" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/platform-Linux-fcc624?style=flat-square&logo=linux&logoColor=black" alt="Linux" />
  <img src="https://img.shields.io/badge/sync-FastCDC%20%2B%20Tailscale%20%2F%20LAN-7a5cff?style=flat-square" alt="Sync" />
</p>

---

## Why XNotes Desktop?

- **Faithful rendering**: Matches Android XNotes stroke ribbons (pressure, nib angle, speed modulation, taper, highlighter `screen`/`multiply` compositing, 4-pass neon bloom), exact `PdfColorFilter` 4×5 color matrices, `.xtemplate` parametric layouts, UML shapes/connectors, study tape, `AudioPill` waveform scrubbing, and `BookmarkCorner` ribbons.
- **Strict one-way read-only mirror**: Designed to mirror notes safely from a source device to your desktop—never writes edits, deletions, caches, or theme preferences back into your notes folder.
- **Zero-cloud private delta sync**: Core sync engine runs purely on the Python standard library using deterministic FastCDC chunking over HTTP/WebSocket on **Tailscale** or your **local Wi-Fi LAN**, with QR / 6-digit OTP pairing and hashed device tokens.
- **Clean folder-first desktop UI**: Opens to the top-level folders in your notes library with Material 3 theming (12 presets + `Dark` / `Light` / `OLED`), tabs, side-by-side split view, full-text FTS5 search, `Ctrl+K` quick jump, `Ctrl+F` in-document find, `F5` presentation mode with laser pointer, and vector PDF/PNG export.

---

## Architecture

```mermaid
flowchart LR
    Src["Source Device (e.g. Android XNotes)"] -- "FastCDC delta chunks over Tailscale / LAN (HTTP + WS)" --> Hub["xnotes_sync Hub (Python stdlib, port 8420)"]
    Hub -- "Validated atomic writes" --> Notes["~/XNotes (or $XNOTES_DIR) — Pure note files only"]
    Hub -. "Caches, FTS5, thumbnails, UI prefs" .-> Data["~/.local/share/xnotes-desktop/"]
    Notes --> App["xnotes_app Backend (Loopback-only local UI API)"]
    App --> UI["GTK3 / WebKit2 Shell or Browser (Read-Only Mirror)"]
```

---

## Quick Start

### 1. Install system dependencies (Linux)

| Distribution | Command |
| --- | --- |
| **Ubuntu / Debian** | `sudo apt install python3 python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 poppler-utils python3-cairo python3-pil librsvg2-bin` |
| **Fedora** | `sudo dnf install python3 python3-gobject gtk3 webkit2gtk4.1 poppler-utils python3-cairo python3-pillow librsvg2-tools` |
| **Arch Linux** | `sudo pacman -S python python-gobject gtk3 webkit2gtk-4.1 poppler python-cairo python-pillow librsvg` |

*(Tailscale, `pdftotext`, `mutool`, and `pypdf` are optional. See [docs/INSTALL.md](docs/INSTALL.md) for details.)*

### 2. Run the portable installer (no `sudo` required)

```bash
chmod +x install.sh uninstall.sh xnotes-linux
./install.sh --notes-dir "$HOME/XNotes" --enable-service
```

Launch **XNotes Desktop** from your application menu, or run:

```bash
xnotes-desktop
```

Or run directly from the repo without installing:

```bash
./xnotes-linux --notes-dir /path/to/your/notes
# Browser mode (if GTK/WebKit2 is not installed):
./xnotes-linux --notes-dir /path/to/your/notes --browser
```

---

## CLI & Environment Configuration

| Flag | Environment Variable | Default | Description |
| --- | --- | --- | --- |
| `--notes-dir PATH` | `XNOTES_DIR` | `~/XNotes` | Folder containing mirrored XNotes files |
| `--data-dir PATH` | `XDG_DATA_HOME` | `~/.local/share/xnotes-desktop` | Stores `sync.db`, `search.db`, thumbnails, and `local_state.json` |
| `--bind HOST` | `XNOTES_BIND` | `0.0.0.0` | Network interface for the sync server (`127.0.0.1` for local-only) |
| `--port PORT` | `XNOTES_PORT` | `8420` | HTTP/WebSocket sync port (LAN discovery uses UDP `8421`) |
| `--browser` | — | off | Open UI in default web browser instead of GTK3/WebKit2 |
| `--headless` | — | off | Run sync hub backend with no GUI window |
| `--install-desktop` | — | off | Install desktop entry & icon for the current user |
| `--version` | — | — | Print version and exit |

---

## Documentation

| Guide | Contents |
| --- | --- |
| [docs/INSTALL.md](docs/INSTALL.md) | Distro setup, optional tools, systemd service, uninstall |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Folder-first explorer, viewer, filters, themes, shortcuts, export |
| [docs/SYNC_SETUP.md](docs/SYNC_SETUP.md) | Tailscale & Wi-Fi LAN setup, pairing, firewall rules, hub vs client |
| [docs/SYNC_PROTOCOL.md](docs/SYNC_PROTOCOL.md) | v1 HTTP/WebSocket API, FastCDC spec, auth & integrity checks |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Renderer internals, CW stroke geometry, XNotes PDF extractor |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common issues, diagnostics, logs, and recovery |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development workflow, test suite, and read-only invariants |
| [SECURITY.md](SECURITY.md) | Security model, token handling, and vulnerability reporting |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

---

## Testing

```bash
python3 -m unittest discover -s tests -v
```

*(Optionally verify JS syntax with `node --check xnotes_app/ui/renderer.js xnotes_app/ui/app.js` or `deno eval`.)*

---

## License & Attribution

Released under the [MIT License](LICENSE).

- File formats (`.xnote`, `.xcanvas`, `.xtemplate`, XNotes PDF) and visual design tokens are compatible with upstream [xnotes-android](https://github.com/shardulvs/xnotes-android) (`Copyright (c) 2026 Shardul Vikram Singh`, MIT License).
- XNotes Desktop is an independent read-only desktop companion and FastCDC sync implementation.
