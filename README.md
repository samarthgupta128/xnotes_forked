# XNotes Cloud Sync Suite (Android + Linux Desktop)
NOTE : Completely slopped , made for personal use. 
A local-first, private-cloud extension of **[xnotes-android](https://github.com/shardulvs/xnotes-android)** adding **Tailscale & same-Wi-Fi FastCDC delta sync** plus a **native Linux Desktop viewer/app**, while keeping every existing Android feature intact.

---

## Features

### Android App (`app/`)
- **All original XNotes features preserved**: pressure-sensitive ink, neon glow, disappearing ink, tape, shape snapping, PDF import & annotation, rich Markdown/LaTeX/tables (`flow.xml`), audio recording + ink sync, 20+ templates, Material You themes, and offline-first file storage.
- **Built-in Private Cloud Sync (`com.xnotes.sync`)**:
  - **Opt-in & non-blocking**: does nothing until you pair with a hub.
  - **FastCDC Sub-File Delta Sync**: deterministic 16 KiB–256 KiB content-defined chunking transfers only modified chunks (e.g., ~KB instead of re-uploading a 50 MB PDF-backed `.xnote`).
  - **Works with both App Storage & external SAF folders** via `SafWorkspace`.
  - **Tailscale + Wi-Fi LAN discovery**: pairs via 6-digit code or `xnotes://pair?...` URI, discovers hubs on the same Wi-Fi (UDP `8421`), and falls back automatically between Tailscale and LAN.
  - **Conflict-safe**: divergent offline edits never overwrite each other — preserved safely as `<name> (conflict <device> <timestamp>).<ext>`.

### Linux Desktop App & Sync Hub (`desktop/`)
- **Native GTK3 + WebKit2 Desktop App** (`desktop/xnotes-linux`):
  - Folder tree, Grid/List explorer, search, sorting, conflict alerts, and `+ New Note`.
  - Renders `.xnote`, `.xcanvas`, plain `.pdf`, and `XnotesPdf` embedded `.xnote` streams (including vector strokes, shapes, connectors, rich `flow.xml`, `markups.xfdf`, images, clickable **Tape** peeling, inline `.m4a` **Audio** playback, and cached `pdftoppm` PDF pages).
  - **Theme-aware paper & ink**: automatically matches dark/light paper and PDF inversion (`invert(0.95)`) to Android dark mode, with manual `Match Theme / Dark / OLED / Light / Original` selector.
  - **Quick Annotate mode**: quick pen, highlighter, and text annotations saved cleanly back into `.xnote` without moving front media assets.
- **Headless Sync Hub Daemon** (`python3 -m xnotes_sync`):
  - Always-on HTTP/WebSocket Private Cloud Hub (`0.0.0.0:8420`) + UDP LAN beacon (`8421`), SQLite WAL state store, QR code SVG generator, and `systemd --user` unit installer.

---

## Repository Structure

```text
.
├── app/                     # Android app (Kotlin/Compose + C++ PDFium/Tree-sitter)
├── desktop/
│   ├── xnotes_sync/         # FastCDC, SQLite SyncStore, HTTP/WS server & client, QR, Tailscale/LAN
│   ├── xnotes_app/          # GTK3 + WebKit2 desktop shell, .xnote/.xcanvas/.pdf reader & HTML5 UI
│   ├── tests/               # End-to-end sync, FastCDC, PDF, WebSocket, and GTK smoke tests
│   └── xnotes-linux         # Linux desktop launcher script
├── docs/
│   └── SYNC_ARCHITECTURE.md # Detailed protocol & cross-platform architecture spec
├── releases/
│   └── xnotes-android-debug.apk # Prebuilt Android debug APK (installs alongside release APK)
├── gradle/                  # Gradle wrapper & dependency catalog
├── tools/                   # PDFium vendor scripts & patches
├── build.gradle.kts
├── settings.gradle.kts
└── README.md
```

---

## Quick Start

### 1. Linux Desktop App (Hub)
Requires Python 3.10+, `python3-gi` (`Gtk 3.0`, `WebKit2 4.1`), and `poppler-utils` (`pdftoppm`, `pdfinfo`) — preinstalled on standard Ubuntu/GNOME desktops.

```bash
# Launch the Linux desktop app (syncs ~/XNotes on port 8420)
./desktop/xnotes-linux

# Optional: add "XNotes" to your desktop application menu
./desktop/xnotes-linux --install-desktop

# Optional: run headless background sync daemon via systemd --user
PYTHONPATH=desktop python3 -m xnotes_sync --install-service
systemctl --user daemon-reload && systemctl --user enable --now xnotes-syncd
```

If `ufw` firewall is active on Linux, allow Tailscale and/or local Wi-Fi traffic:
```bash
sudo ufw allow in on tailscale0
```

### 2. Android App (Tablet / Phone)
You can either install the prebuilt APK in [`releases/xnotes-android-debug.apk`](releases/xnotes-android-debug.apk) or build from source.

**Build from source** (requires JDK 17, Android SDK 36, NDK `27.0.12077973`, CMake `3.22.1`):
```bash
JAVA_HOME=/path/to/jdk-17 ANDROID_HOME=/path/to/Android/Sdk ./gradlew testDebugUnitTest assembleDebug
```

**Install via ADB**:
```bash
adb install releases/xnotes-android-debug.apk
```
*(Debug builds use `com.xnotes.debug`, so it installs side-by-side without overwriting an existing stock XNotes installation.)*

### 3. Pair & Sync Over Tailscale or Same Wi-Fi
1. Ensure **Tailscale** is active on both your Linux machine and Android device (or connect both to the same Wi-Fi network).
2. Open **XNotes** on Linux (`./desktop/xnotes-linux`) and click **Private Cloud** in the top-right to view the **6-digit pairing code** and URL (e.g. `http://100.x.y.z:8420`).
3. On Android XNotes, go to **Preferences → Private Cloud & Sync**:
   - Enter your Linux Hub URL (or tap **Find on Wi-Fi**),
   - Enter the **6-digit pairing code** (or paste the `xnotes://pair?...` URI),
   - Tap **Pair & Sync**.

---

## Running Tests

```bash
# Linux sync engine & desktop app tests
python3 -m unittest discover -s desktop/tests -v

# Android unit tests (including Python<->Kotlin FastCDC parity test)
JAVA_HOME=/path/to/jdk-17 ANDROID_HOME=/path/to/Android/Sdk ./gradlew testDebugUnitTest
```

---

## Credits & License

- Built on top of **[shardulvs/xnotes-android](https://github.com/shardulvs/xnotes-android)**.
- Licensed under the [MIT License](LICENSE).
