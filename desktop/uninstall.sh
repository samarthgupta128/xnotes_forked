#!/usr/bin/env bash
set -euo pipefail

XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
INSTALL_DIR="${XNOTES_INSTALL_DIR:-$XDG_DATA_HOME/xnotes-desktop/app}"
DATA_DIR="$XDG_DATA_HOME/xnotes-desktop"
BIN_LINK="$HOME/.local/bin/xnotes-desktop"
DESKTOP_FILE="$XDG_DATA_HOME/applications/xnotes-desktop.desktop"
ICON_FILE="$XDG_DATA_HOME/icons/hicolor/scalable/apps/xnotes-desktop.svg"
UNIT_FILE="$XDG_CONFIG_HOME/systemd/user/xnotes-syncd.service"

PURGE_DATA=0
for arg in "$@"; do
  case "$arg" in
    --purge-data) PURGE_DATA=1 ;;
    -h|--help)
      echo "Usage: ./uninstall.sh [--purge-data]"
      echo "  Removes XNotes Desktop app, launcher, icon, and systemd unit."
      echo "  Your notes directory (~/XNotes or \$XNOTES_DIR) is NEVER deleted."
      echo "  --purge-data also deletes local caches, search index, and sync DB."
      exit 0
      ;;
  esac
done

if command -v systemctl >/dev/null 2>&1 && [[ -f "$UNIT_FILE" ]]; then
  systemctl --user disable --now xnotes-syncd.service >/dev/null 2>&1 || true
fi

rm -f "$UNIT_FILE" "$BIN_LINK" "$DESKTOP_FILE" "$ICON_FILE"
rm -rf "$INSTALL_DIR"

if command -v systemctl >/dev/null 2>&1; then
  systemctl --user daemon-reload >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$XDG_DATA_HOME/applications" >/dev/null 2>&1 || true
fi

if [[ $PURGE_DATA -eq 1 ]]; then
  rm -rf "$DATA_DIR"
  echo "Removed XNotes Desktop and local caches/databases ($DATA_DIR)."
else
  echo "Removed XNotes Desktop. Local data retained at $DATA_DIR."
fi
echo "Your notes folder was NOT modified or deleted."
