# Installation Guide

## Requirements

- **Linux** (X11 or Wayland desktop environment)
- **Python 3.10+** (core sync hub and local backend use the Python standard library only)
- **Optional / Recommended**:
  - `GTK3` + `WebKit2 4.1` Python bindings for the native desktop window (without them, `--browser` still works)
  - `poppler-utils` (`pdftoppm`, `pdfinfo`, `pdftotext`) for PDF rendering and full-text PDF search
  - `pycairo` + `Pillow` for vector PDF/PNG export and cached page-0 thumbnails
  - `librsvg` (`rsvg-convert`) for SVG images embedded inside notes during export
  - `mupdf-tools` (`mutool`) or `pypdf` for PDF bookmarks/outlines
  - [Tailscale](https://tailscale.com/) for encrypted cross-network sync

---

## System Packages

### Ubuntu / Debian

```bash
sudo apt update
sudo apt install python3 python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 \
  poppler-utils python3-cairo python3-pil librsvg2-bin
```

Optional PDF outline tool:

```bash
sudo apt install mupdf-tools   # or: pip install pypdf
```

### Fedora

```bash
sudo dnf install python3 python3-gobject gtk3 webkit2gtk4.1 \
  poppler-utils python3-cairo python3-pillow librsvg2-tools
```

### Arch Linux

```bash
sudo pacman -S python python-gobject gtk3 webkit2gtk-4.1 \
  poppler python-cairo python-pillow librsvg
```

---

## Install XNotes Desktop (No `sudo` Needed)

From the repository root:

```bash
./install.sh --check-deps
./install.sh --notes-dir "$HOME/XNotes" --enable-service
```

### Installer Flags

| Flag | Default | Effect |
| --- | --- | --- |
| `--notes-dir DIR` | `$XNOTES_DIR` or `~/XNotes` | Folder storing mirrored notes |
| `--install-dir DIR` | `~/.local/share/xnotes-desktop/app` | Where app modules are copied |
| `--port PORT` | `8420` | Sync hub HTTP/WebSocket port |
| `--bind HOST` | `0.0.0.0` | Sync hub bind host (`127.0.0.1` for local-only) |
| `--enable-service` | off | Writes, enables, and starts `xnotes-syncd.service` |
| `--no-desktop` | off | Skips `.desktop` menu entry and SVG icon |
| `--check-deps` | off | Reports installed/missing dependencies without installing |

Ensure `~/.local/bin` is on your `PATH` so `xnotes-desktop` runs from any terminal.

### Managing the Background Service

```bash
systemctl --user status xnotes-syncd
systemctl --user restart xnotes-syncd
journalctl --user -u xnotes-syncd -n 50 --no-pager
```

When running the app from the menu while `xnotes-syncd.service` is active, the GTK window attaches directly to the running local backend on `127.0.0.1:<port>`.

---

## Python Editable Install (Optional)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[export,pdf]"
xnotes-desktop --notes-dir /path/to/notes
```

---

## Uninstall

```bash
./uninstall.sh
```

This removes the installed app, `~/.local/bin/xnotes-desktop`, `.desktop` entry, icon, and `xnotes-syncd.service` while **never deleting your notes folder**. Add `--purge-data` to also remove `~/.local/share/xnotes-desktop` (`sync.db`, `search.db`, `render_cache/`, and `local_state.json`).
