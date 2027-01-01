#!/usr/bin/env bash
set -euo pipefail

# Portable, no-sudo user installer for XNotes Desktop (Linux)
VERSION="1.0.0"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
INSTALL_DIR="${XNOTES_INSTALL_DIR:-$XDG_DATA_HOME/xnotes-desktop/app}"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$XDG_DATA_HOME/applications"
ICONS_DIR="$XDG_DATA_HOME/icons/hicolor/scalable/apps"
SYSTEMD_DIR="$XDG_CONFIG_HOME/systemd/user"

NOTES_DIR="${XNOTES_DIR:-$HOME/XNotes}"
PORT="${XNOTES_PORT:-8420}"
BIND_HOST="${XNOTES_BIND:-0.0.0.0}"
ENABLE_SERVICE=0
CHECK_DEPS_ONLY=0
NO_DESKTOP=0

usage() {
  cat <<EOF
XNotes Desktop v${VERSION} Installer

Usage: ./install.sh [options]

Options:
  --notes-dir DIR     Default notes mirror directory (default: \$XNOTES_DIR or ~/XNotes)
  --install-dir DIR   App install directory (default: ~/.local/share/xnotes-desktop/app)
  --port PORT         Sync hub HTTP/WebSocket port (default: 8420)
  --bind HOST         Bind address for sync hub (default: 0.0.0.0)
  --enable-service    Install and start systemd --user service (xnotes-syncd.service)
  --no-desktop        Skip .desktop launcher & icon installation
  --check-deps        Only check system dependencies and exit
  -h, --help          Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --notes-dir) NOTES_DIR="$2"; shift 2 ;;
    --install-dir) INSTALL_DIR="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --bind) BIND_HOST="$2"; shift 2 ;;
    --enable-service) ENABLE_SERVICE=1; shift ;;
    --no-desktop) NO_DESKTOP=1; shift ;;
    --check-deps) CHECK_DEPS_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

check_deps() {
  local missing_req=0
  echo "Checking dependencies..."

  if command -v python3 >/dev/null 2>&1; then
    echo "  [ok] python3: $(python3 --version 2>&1)"
  else
    echo "  [missing] python3 (>= 3.10 required)"
    missing_req=1
  fi

  if python3 - <<'PY' >/dev/null 2>&1
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2
PY
  then
    echo "  [ok] GTK3 + WebKit2 4.1 bindings"
  else
    echo "  [missing] GTK3 / WebKit2 4.1 (needed for native window; --browser still works)"
  fi

  for tool in pdftoppm pdfinfo pdftotext rsvg-convert tailscale mutool; do
    if command -v "$tool" >/dev/null 2>&1; then
      echo "  [ok] $tool"
    else
      echo "  [optional] $tool not found"
    fi
  done

  for mod in cairo PIL pypdf; do
    if python3 -c "import ${mod}" >/dev/null 2>&1; then
      echo "  [ok] python module: ${mod}"
    else
      echo "  [optional] python module not found: ${mod}"
    fi
  done

  if [[ $missing_req -ne 0 ]]; then
    echo ""
    echo "Install missing packages (choose your distro):"
    echo "  Ubuntu/Debian: sudo apt install python3 python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 poppler-utils python3-cairo python3-pil librsvg2-bin"
    echo "  Fedora:        sudo dnf install python3 python3-gobject gtk3 webkit2gtk4.1 poppler-utils python3-cairo python3-pillow librsvg2-tools"
    echo "  Arch:          sudo pacman -S python python-gobject gtk3 webkit2gtk-4.1 poppler python-cairo python-pillow librsvg"
    return 1
  fi
  return 0
}

check_deps
if [[ $CHECK_DEPS_ONLY -eq 1 ]]; then
  exit 0
fi

NOTES_DIR="${NOTES_DIR/#\~/$HOME}"
INSTALL_DIR="${INSTALL_DIR/#\~/$HOME}"
mkdir -p "$NOTES_DIR" "$INSTALL_DIR" "$BIN_DIR"

echo "Installing XNotes Desktop v${VERSION} to ${INSTALL_DIR}..."
rm -rf "$INSTALL_DIR/xnotes_app" "$INSTALL_DIR/xnotes_sync"
cp -R "$REPO_DIR/xnotes_app" "$INSTALL_DIR/xnotes_app"
cp -R "$REPO_DIR/xnotes_sync" "$INSTALL_DIR/xnotes_sync"
cp "$REPO_DIR/xnotes-linux" "$INSTALL_DIR/xnotes-linux"
chmod +x "$INSTALL_DIR/xnotes-linux"

find "$INSTALL_DIR" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

ln -sf "$INSTALL_DIR/xnotes-linux" "$BIN_DIR/xnotes-desktop"
echo "  Linked CLI launcher: $BIN_DIR/xnotes-desktop"

if [[ $NO_DESKTOP -eq 0 ]]; then
  mkdir -p "$APPS_DIR" "$ICONS_DIR"
  cp "$INSTALL_DIR/xnotes_app/ui/xnotes.svg" "$ICONS_DIR/xnotes-desktop.svg"
  cat > "$APPS_DIR/xnotes-desktop.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=XNotes Desktop
GenericName=Note Viewer
Comment=Read-only desktop viewer and FastCDC Tailscale/LAN sync mirror for XNotes
Exec="$INSTALL_DIR/xnotes-linux" --notes-dir "$NOTES_DIR" --bind "$BIND_HOST" --port $PORT
Icon=xnotes-desktop
StartupWMClass=xnotes-desktop
Terminal=false
Categories=Office;Utility;
EOF
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
  fi
  echo "  Installed desktop entry: $APPS_DIR/xnotes-desktop.desktop"
fi

if [[ $ENABLE_SERVICE -eq 1 ]]; then
  mkdir -p "$SYSTEMD_DIR"
  cat > "$SYSTEMD_DIR/xnotes-syncd.service" <<EOF
[Unit]
Description=XNotes Desktop Private Sync Hub
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$INSTALL_DIR
Environment=PYTHONPATH=$INSTALL_DIR
Environment=XNOTES_DIR=$NOTES_DIR
Environment=XNOTES_PORT=$PORT
Environment=XNOTES_BIND=$BIND_HOST
ExecStart=/usr/bin/env python3 -m xnotes_app.main --headless --notes-dir "$NOTES_DIR" --bind "$BIND_HOST" --port $PORT
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
EOF
  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload
    systemctl --user enable --now xnotes-syncd.service
    echo "  Enabled & started systemd unit: xnotes-syncd.service"
  else
    echo "  Wrote $SYSTEMD_DIR/xnotes-syncd.service (systemctl not available to start it)"
  fi
fi

echo ""
echo "Done! Launch with:"
echo "  xnotes-desktop --notes-dir \"$NOTES_DIR\" --port $PORT"
echo "Or open \"XNotes Desktop\" from your application menu."
echo "Make sure $BIN_DIR is in your PATH."
