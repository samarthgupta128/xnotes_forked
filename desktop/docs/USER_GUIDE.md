# User Guide

XNotes Desktop is a **read-only mirror** of your XNotes library. You browse, search, present, and export notes on your desktop while authoring stays on your source device.

---

## Explorer (Home)

- **Folder-first Home**: Opening the app shows the **top-level folders** inside your configured notes directory as Material 3 cards with item counts, subfolder counts, and latest modified timestamps. Loose files placed directly at root appear in a `Files` section underneath.
- **Drilling into folders**: Click any folder card to view only that folder's immediate subfolders and direct files. Use the **↑ Up** button or clickable **Home › Folder › Subfolder** breadcrumbs to move back up.
- **Collapsible sidebar tree**: Expand or collapse nested folders with `▸` / `▾`. Empty folders are shown so your folder hierarchy matches your source device.
- **All Files toggle**: Click **All Files** in the toolbar to switch temporarily to a flat recursive list, or click **Folders** to return to directory browsing.
- **Grid / List view**: Toggle between aspect-ratio thumbnail cards (`100:141` for pages/PDFs, `141:100` for infinite canvases) and compact list rows.
- **Smart filter pills**: Filter recursively by `All`, `Notes`, `Canvases`, `PDFs`, or `Templates`.
- **Full-text search (FTS5)**: Typing in the search bar queries indexed document text, typed flow text, shape labels, and PDF markups/text (falling back to filename matching if needed).

---

## Viewer

- **Multi-tab bar (`36px`)**: Open multiple documents simultaneously, switch quickly between tabs, and close tabs individually.
- **Sidebar tabs**:
  - `Pages`: Page list with bookmark badges.
  - `Outline`: PDF table of contents (when `mutool` or `pypdf` is available).
  - `Marks`: Saved bookmarks.
  - `Text Flow`: Rich ODF flow text (`flow.xml`). Flow-only notes auto-open this tab.
  - `Find`: In-document search hits.
- **ZoomPill**: Auto-hiding floating control at the bottom center (`1500ms` linger). Click the lock icon to pin it open. `Ctrl` + scroll wheel zooms smoothly on paged docs; scroll wheel zooms on infinite canvases.
- **Split View**: Click **Split** to open a second read-only reference note side-by-side.
- **Presentation Mode (`F5`)**: Fullscreen slide-like presentation for paged notes and PDFs with arrow-key / spacebar navigation and a toggleable **Laser Pointer (`L`)**.
- **Interactive items (read-only)**:
  - **AudioPill**: Click the circular play/pause disc to play embedded lecture recordings; click anywhere along the waveform bars to seek.
  - **Study Tape**: Click any tape strip to peel/unpeel it locally for self-testing, or use **Layers ▾ → Reveal Tape / Hide Tape**.

---

## Filter, Ink Fidelity & Themes

- **Filter ▾ popover**:
  - `Paper Mode`: `Match Theme`, `Dark`, `OLED Black`, `Light`, or `Original`.
  - `PDF Colour Filter`: Exact 4×5 matrix sliders (`Contrast`, `Invert`, `Brightness`, `Sepia`) plus quick presets (`Original`, `Dark`, `OLED`, `Sepia`).
  - `Adapt opposite-theme ink`: **Off by default** so ink colors render identically to the source device. Enable only if you want near-black/near-white strokes lifted/darkened when viewing against the opposite paper theme.
- **Layers ▾ popover**: Show/hide template ruling, PDF markups, images, shapes/connectors, text boxes, handwriting ink, and study tape.
- **Theme ▾ popover**: Pick `Dark`, `Light`, or `OLED` surface mode and any of the **12 Material 3 color presets** (`Bubblegum` default, `Cobalt`, `Lime`, `Aqua`, `Morning`, `Evening`, `Sea`, `Forest`, `Earth`, `Lavender`, `Lake`, `Desert`). Preferences persist locally in `data_dir/local_state.json`.

---

## Export

Click **Export** to save a vector **PDF** or **PNG** (optional page range such as `1-3` or `2`).

- `Include study tape masks`: **Off by default** (matches Android export).
- `Adapt opposite-theme ink`: **Off by default** (preserves exact source colors).

Requires `pycairo` (and `Pillow` / `rsvg-convert` for images/SVGs).

---

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+K` / `Cmd+K` | Open Command Palette (jump to notes, themes, actions) |
| `Ctrl+F` / `Cmd+F` | Find in current document |
| `F5` | Enter Presentation Mode |
| `→` / `←` / `Space` | Next / previous page in Presentation Mode |
| `L` | Toggle Laser Pointer in Presentation Mode |
| `Ctrl` + Scroll | Zoom paged document |
| `Esc` | Close modal, popover, or exit Presentation Mode |
