<p align="center">
  <img src="desktop/xnotes_app/ui/xnotes.svg" width="88" height="88" alt="XNotes logo" />
</p>

<h1 align="center">XNotes Cloud Sync Suite</h1>

<p align="center">
  A local-first, private-cloud suite extending <strong>XNotes</strong> (<code>.xnote</code>, <code>.xcanvas</code>, <code>.xtemplate</code>, and annotated <strong>XNotes PDFs</strong>) with <strong>Tailscale &amp; LAN FastCDC delta sync</strong> and a lightweight, read-only <strong>Linux Desktop viewer (<code>v1.0.0</code>)</strong>.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/desktop-v1.0.0-ff6b9a?style=flat-square" alt="Desktop v1.0.0" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/platform-Android%20%2B%20Linux-fcc624?style=flat-square" alt="Android + Linux" />
  <img src="https://img.shields.io/badge/sync-FastCDC%20%2B%20Tailscale%20%2F%20LAN-7a5cff?style=flat-square" alt="FastCDC + Tailscale / LAN" />
</p>

---

## Why XNotes Cloud Sync Suite?

- **Faithful desktop rendering**: Matches Android XNotes stroke ribbons (pressure, nib angle, speed modulation, taper, `screen`/`multiply` highlighter compositing, 4-pass neon bloom), exact `PdfColorFilter` 4×5 color matrices, `.xtemplate` parametric layouts, UML shapes/connectors, click-to-peel study tape, inline `AudioPill` waveform scrubbing, and `BookmarkCorner` ribbons.
- **Strict one-way read-only mirror (`desktop/`)**: Mirrors notes safely from a source device to Linux—never writes edits, deletions, caches, or UI preferences back into your notes folder (HTTP `403` on write routes).
- **Zero-cloud private delta sync**: Core sync engine runs purely on the Python standard library using deterministic FastCDC chunking (16 KiB–256 KiB) over HTTP/WebSocket on **Tailscale** or **local Wi-Fi LAN**, with 6-digit OTP / QR pairing and hashed device tokens.
- **Full Android app preserved (`app/`)**: Keeps every original XNotes Android feature intact while adding opt-in, non-blocking `com.xnotes.sync` (App Storage & SAF folders via `SafWorkspace`, automatic Tailscale/LAN fallback, and conflict-safe sibling copies).
- **Clean folder-first desktop UI**: Opens to top-level folders with Material 3 theming (12 presets + `Dark` / `Light` / `OLED`), multi-document tabs, side-by-side split view, FTS5 full-text search, `Ctrl+K` quick jump, `Ctrl+F` in-document find, `F5` presentation mode with laser pointer, and vector PDF/PNG export.

---

## Architecture

```mermaid
flowchart LR
    Src["Android XNotes (app/) — Full editor + com.xnotes.sync"] -- "FastCDC delta chunks over Tailscale / LAN (HTTP + WS)" --> Hub["xnotes_sync Hub (Python stdlib, port 8420)"]
    Hub -- "Validated atomic writes" --> Notes["~/XNotes (or $XNOTES_DIR) — Pure note files only"]
    Hub -. "Caches, FTS5, thumbnails, UI prefs" .-> Data["~/.local/share/xnotes-desktop/"]
    Notes --> App["xnotes_app Backend (Loopback-only local UI API)"]
    App --> UI["GTK3 / WebKit2 Shell or Browser (Read-Only Mirror)"]
```

---

## Quick Start

### 1. Linux Desktop App (`desktop/`)

| Distribution | Command |
| --- | --- |
| **Ubuntu / Debian** | `sudo apt install python3 python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 poppler-utils python3-cairo python3-pil librsvg2-bin` |
| **Fedora** | `sudo dnf install python3 python3-gobject gtk3 webkit2gtk4.1 poppler-utils python3-cairo python3-pillow librsvg2-tools` |
| **Arch Linux** | `sudo pacman -S python python-gobject gtk3 webkit2gtk-4.1 poppler python-cairo python-pillow librsvg` |

*(Tailscale, `pdftotext`, `mutool`, and `pypdf` are optional. See [desktop/docs/INSTALL.md](desktop/docs/INSTALL.md) for details.)*

```bash
cd desktop
chmod +x install.sh uninstall.sh xnotes-linux

# Portable user install (no sudo required)
./install.sh --notes-dir "$HOME/XNotes" --enable-service

# Or launch directly without installing
./xnotes-linux --notes-dir /path/to/your/notes
# Browser mode (if GTK/WebKit2 is not installed):
./xnotes-linux --notes-dir /path/to/your/notes --browser
```

*(If `ufw` is enabled on Linux, allow Tailscale traffic with `sudo ufw allow in on tailscale0`.)*

### 2. Android App (`app/` & `releases/`)

- **Prebuilt APK**: `adb install releases/xnotes-android-debug.apk` (uses `com.xnotes.debug`, so it installs alongside stock XNotes).
- **Build from source** (JDK 17, Android SDK 36, NDK `27.0.12077973`, CMake `3.22.1`):

```bash
JAVA_HOME=/path/to/jdk-17 ANDROID_HOME=/path/to/Android/Sdk ./gradlew testDebugUnitTest assembleDebug
```

### 3. Pair & Sync Over Tailscale or Same Wi-Fi

1. Ensure **Tailscale** is active on both devices (or connect both to the same Wi-Fi network).
2. Open **XNotes Desktop** and click **Private Cloud** in the top-right to view the **6-digit pairing code**, QR code, and URL (e.g. `http://100.x.y.z:8420`).
3. On Android XNotes, open **Preferences → Private Cloud & Sync**, enter the hub URL (or discover on Wi-Fi) and 6-digit code, then tap **Pair & Sync**.

---

## Desktop CLI & Environment Configuration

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

## Repository Structure

```text
.
├── app/                     # Android app (Kotlin/Compose + C++ PDFium/Tree-sitter + com.xnotes.sync)
├── desktop/                 # Standalone XNotes Desktop v1.0.0 release package (read-only mirror)
│   ├── xnotes_sync/         # FastCDC, SQLite SyncStore, HTTP/WS server & client, QR, Tailscale/LAN
│   ├── xnotes_app/          # GTK3 + WebKit2 shell, hardened XnotesPdf reader, Cairo exporter & UI
│   ├── docs/                # INSTALL, USER_GUIDE, SYNC_SETUP, SYNC_PROTOCOL, ARCHITECTURE, TROUBLESHOOTING
│   ├── examples/            # systemd --user service & env templates
│   ├── tests/               # Release verification suite (test_release_suite.py)
│   ├── install.sh           # Portable no-sudo Linux installer
│   ├── uninstall.sh         # Clean uninstaller (preserves notes)
│   └── xnotes-linux         # Linux desktop launcher script
├── docs/                    # Architecture spec & Android screenshots
├── releases/                # Prebuilt Android debug APK
├── gradle/                  # Gradle wrapper & dependency catalog
├── tools/                   # PDFium vendor scripts & patches
└── .github/workflows/       # Desktop CI workflow (desktop-ci.yml)
```

---

## Documentation

| Guide | Contents |
| --- | --- |
| [desktop/README.md](desktop/README.md) | Standalone Linux Desktop v1.0.0 overview |
| [desktop/docs/INSTALL.md](desktop/docs/INSTALL.md) | Distro setup, optional tools, systemd service, uninstall |
| [desktop/docs/USER_GUIDE.md](desktop/docs/USER_GUIDE.md) | Folder-first explorer, viewer, filters, themes, shortcuts, export |
| [desktop/docs/SYNC_SETUP.md](desktop/docs/SYNC_SETUP.md) | Tailscale & Wi-Fi LAN setup, pairing, firewall rules, hub vs client |
| [desktop/docs/SYNC_PROTOCOL.md](desktop/docs/SYNC_PROTOCOL.md) | v1 HTTP/WebSocket API, FastCDC spec, auth & integrity checks |
| [desktop/docs/ARCHITECTURE.md](desktop/docs/ARCHITECTURE.md) | Renderer internals, CW stroke geometry, XNotes PDF extractor |
| [desktop/docs/TROUBLESHOOTING.md](desktop/docs/TROUBLESHOOTING.md) | Common issues, diagnostics, logs, and recovery |
| [docs/SYNC_ARCHITECTURE.md](docs/SYNC_ARCHITECTURE.md) | Cross-platform protocol & architecture specification |
| [desktop/SECURITY.md](desktop/SECURITY.md) | Security model, token handling, and vulnerability reporting |
| [desktop/CHANGELOG.md](desktop/CHANGELOG.md) | Desktop release history |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development workflow & contribution guidelines |

---

## Testing

```bash
# Linux desktop v1.0.0 release suite
cd desktop && python3 -m unittest discover -s tests -v

# Android unit tests
JAVA_HOME=/path/to/jdk-17 ANDROID_HOME=/path/to/Android/Sdk ./gradlew testDebugUnitTest
```

---

## License & Attribution

Released under the [MIT License](LICENSE).

- Built on top of upstream **[shardulvs/xnotes-android](https://github.com/shardulvs/xnotes-android)** (`Copyright (c) 2026 Shardul Vikram Singh`, MIT License).
- Linux Desktop companion and FastCDC sync implementation are included under [`desktop/`](desktop/).
