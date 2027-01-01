# Sync Setup (Tailscale & Local Wi-Fi)

XNotes Desktop uses a **private, peer-to-peer FastCDC delta sync** engine—no cloud account, no relay storage, and no third-party servers.

---

## Sync Topologies

### Option A: Desktop as Hub (Recommended for Tablet → PC Mirror)

1. Your desktop runs the sync hub on TCP port `8420` (and UDP `8421` for optional LAN discovery).
2. Your mobile/source device pairs with the desktop using the QR code or 6-digit one-time pairing code shown in **Private Cloud**.
3. The source device pushes delta chunks directly into your desktop's `notes_dir` (e.g., `~/XNotes`). Using `force_mirror=true` makes the source device authoritative with no conflict duplicates on the desktop.

### Option B: Desktop as Read-Only Pull Client

If another device hosts the sync hub:

1. Open **Private Cloud** on XNotes Desktop.
2. Under **Optional: Pull from Remote Hub (Read-Only)**, enter the hub URL (e.g. `http://<hub-ip>:8420`) and its 6-digit pairing code, then click **Pair & Pull**.
3. XNotes Desktop connects with `SyncClient(..., read_only=True)`: it **pulls** updates and deletes from the remote hub and **never pushes** local files or deletions back.

---

## Setup Over Tailscale (Works Anywhere)

1. Install [Tailscale](https://tailscale.com/download) on both devices and sign in to the same tailnet.
2. Verify Tailscale is running on Linux:
   ```bash
   tailscale status
   ```
3. Start XNotes Desktop (or `systemctl --user restart xnotes-syncd`).
4. Click the **Tailscale · `<ip>`** pill in the top-right bar to open **Private Cloud**:
   - You will see your Tailscale IPv4 address, MagicDNS URL, online peers, QR code, and 6-digit OTP code.
5. On your source device, scan the QR code or enter `http://<tailscale-ip>:8420` (or MagicDNS URL) and the 6-digit pairing code.

> **Tip**: Because Tailscale encrypts traffic end-to-end with WireGuard, your notes stay private even on public Wi-Fi or cellular connections.

---

## Setup Over Same Wi-Fi / LAN

1. Connect both devices to the same trusted local network.
2. Open **Private Cloud** and use one of the listed **Wi-Fi LAN** URLs (or pick a discovered hub broadcast via UDP port `8421`).
3. If your Linux firewall (`ufw` / `firewalld`) blocks incoming connections, allow ports only on your trusted interface (or Tailscale interface `tailscale0`):

   ```bash
   # UFW (allow on Tailscale only — recommended)
   sudo ufw allow in on tailscale0 to any port 8420 proto tcp

   # Or allow on a trusted local LAN subnet
   sudo ufw allow from 192.168.0.0/16 to any port 8420 proto tcp
   sudo ufw allow from 192.168.0.0/16 to any port 8421 proto udp
   ```

> **Warning**: Never port-forward `8420` directly to the public internet. Run over Tailscale, WireGuard, or a trusted LAN.

---

## Device Management & Revocation

- Pairing codes expire after **10 minutes** and can be rotated anytime with **Regenerate Code**.
- Paired devices appear under **Paired Devices** in **Private Cloud**. Click **Revoke** to invalidate a device token immediately.
- Replaced/deleted files on the desktop are moved to `data_dir/trash/` rather than permanently unlinked immediately.

---

## Local-Only Mode (No Network Sync)

To inspect an existing folder of `.xnote` / `.xcanvas` / `.pdf` files with zero network exposure:

```bash
xnotes-desktop --notes-dir /path/to/notes --bind 127.0.0.1 --port 8420
```
