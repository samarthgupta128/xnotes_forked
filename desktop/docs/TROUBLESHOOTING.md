# Troubleshooting

## App opens to a blank explorer or old UI

1. Reload or close and reopen **XNotes Desktop** so WebKit2 fetches fresh static files (`index.html`, `app.css`, `app.js`, `renderer.js`).
2. Confirm the background service is running the latest installed code:
   ```bash
   systemctl --user restart xnotes-syncd
   systemctl --user status xnotes-syncd --no-pager
   ```
3. Check recent backend logs:
   ```bash
   journalctl --user -u xnotes-syncd -n 50 --no-pager
   ```

## Dropdown menus appear white in Dark / OLED mode

Ensure `app.css` includes `color-scheme: dark` and explicit `background-color` on `.compact-select` / `select option` (included in v1.0.0+). Restart/reopen the window to reload CSS.

## `XNotes PDF` shows a warning toast or opens base PDF only

- Restart `xnotes-syncd` if you recently upgraded so the hardened `doc_reader.py` extractor is active.
- Check the file's structure on your source device—if the PDF was re-saved by another PDF editor that stripped or rewrote the `/XNotes` stream, the embedded `.xnote` ZIP may no longer be intact; XNotes Desktop opens the base PDF so your document remains readable.

## Thumbnails show generic icons instead of page previews

Open **Private Cloud** and check **Health & Renderer Diagnostics**:
- `cairo=missing`: install `python3-cairo` (Ubuntu/Debian), `python3-cairo` (Fedora), or `python-cairo` (Arch), and `Pillow` (`python3-pil` / `python3-pillow`).
- `pdftoppm=missing`: install `poppler-utils` (or `poppler` on Arch).
- After fixing packages, restart `xnotes-syncd`. To regenerate previously cached thumbnails, delete `~/.local/share/xnotes-desktop/render_cache/thumbnails/`.

## Handwriting still looks dotted on an old thumbnail

Clear cached thumbnails (`rm -rf ~/.local/share/xnotes-desktop/render_cache/thumbnails/*`) and restart `xnotes-syncd` so thumbnails regenerate with the v1.0.0 clockwise stroke ribbon renderer.

## Tailscale shows "Not connected" or peer cannot reach hub

1. Confirm Tailscale is running on both devices:
   ```bash
   tailscale status
   ```
2. Verify port `8420` is listening:
   ```bash
   curl -s http://127.0.0.1:8420/api/v1/health
   ```
3. Check firewall rules (see [docs/SYNC_SETUP.md](SYNC_SETUP.md)).

## GTK3 / WebKit2 missing

Launch in browser mode instead:

```bash
xnotes-desktop --browser
```

Or install the distribution packages listed in [docs/INSTALL.md](INSTALL.md).
