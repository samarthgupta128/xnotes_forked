# XNotes Sync Protocol v1 Specification

Pure HTTP/1.1 + RFC 6455 WebSocket + deterministic FastCDC chunking.

---

## 1. Deterministic FastCDC Parameters

All peers (Linux, Windows, Android) generate identical chunk boundaries using a fixed 64-bit Gear hash table seeded via SplitMix64 from `0x584E4F5445534344` (`"XNOTESCD"`):

| Parameter | Value |
| --- | --- |
| Minimum chunk size | `16 KiB` (`16384`) |
| Target average size | `64 KiB` (`65536`) |
| Maximum chunk size | `256 KiB` (`262144`) |
| Normal mask (`MASK_S`) | `0x0000D90003530000` (17 bits) |
| Stretch mask (`MASK_L`) | `0x0000D90003500000` (15 bits) |
| Chunk digest | lowercase hex `SHA-256` |

## 2. Syncable Files & Integrity Guards

Allowed extensions: `.xnote`, `.xcanvas`, `.pdf`, `.xtemplate`.

Ignored automatically: hidden entries (leading `.`), `~$*`, `.DS_Store`, `Thumbs.db`, `desktop.ini`, and suffixes `.tmp`, `.part`, `.swp`, `.lock`.

Before indexing or committing any file, `validate_document_file()` checks:
- `.xnote` / `.xcanvas`: readable ZIP containing `manifest.json` with matching `"format"`.
- `.pdf`: starts with `%PDF-` and contains `%%EOF` within the last 4 KiB.
- `.xtemplate`: valid JSON object containing `"xtemplate"`.

## 3. Authentication

- **Pairing**: `POST /api/v1/pair` (unauthenticated, requires active 6-digit OTP; returns bearer `token`).
- **Sync routes (`/api/v1/*`)**: Require `Authorization: Bearer <token>`. Server stores only `SHA-256(token)`.
- **Local UI routes (`/api/local/*`)**: Loopback-only (`127.0.0.1` / `::1`) and require `X-Local-Token` (or `?token=` for `<img>`/`<audio>`/download URLs) fetched from `GET /api/local/bootstrap`.
- **Health**: `GET /api/v1/health` is minimal & unauthenticated for liveness checks.

## 4. Sync v1 Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Service liveness & `hub_id` |
| `POST` | `/api/v1/pair` | Exchange 6-digit OTP for bearer token |
| `GET` | `/api/v1/status` | Hub metadata, sequence, Tailscale & LAN info |
| `GET` | `/api/v1/changes?since=<seq>` | Incremental change log |
| `GET` | `/api/v1/files` | List live indexed files |
| `GET` | `/api/v1/files/chunks?path=<rel>` | File manifest & ordered FastCDC chunk list |
| `GET` | `/api/v1/files/raw?path=<rel>` | Download full file bytes |
| `GET` | `/api/v1/chunks/<sha256>` | Fetch single chunk bytes |
| `PUT` | `/api/v1/chunks/<sha256>` | Stage single chunk (supports `Content-Encoding: gzip`) |
| `POST` | `/api/v1/chunks/batch` | Stage gzip+base64 chunk map |
| `POST` | `/api/v1/chunks/fetch` | Fetch gzip+base64 chunk map |
| `POST` | `/api/v1/sync/plan` | Compare hashes; return `ready` / `up_to_date` / `conflict` & `missing_hashes` |
| `POST` | `/api/v1/sync/commit` | Assemble atomically, validate, fsync, commit (`force_mirror` supported) |
| `POST` | `/api/v1/files/delete` | Soft-delete to `trash/` (`force_mirror` supported) |
| `POST` | `/api/v1/files/move` | Atomic rename/move & reindex |
| `WS` | `/api/v1/events` | Live JSON event stream (`hello`, `change`, `sync_complete`) |

## 5. Pairing URI Format

```text
xnotes://pair?name=<hostname>&port=<port>&code=<6-digit-otp>&ts=<tailscale-ip>&dns=<magic-dns>&lan=<lan-ip>
```

Rendered locally as an ISO/IEC 18004 QR SVG (Versions 1–10, Byte mode, ECC-L) in pure Python (`xnotes_sync/qr.py`).

## 6. LAN Discovery Beacon

UDP broadcast every 4 seconds on port `8421`:

```json
{
  "magic": "XNOTES_SYNC_V1",
  "hub_id": "<hex>",
  "name": "<device-name>",
  "port": 8420,
  "tailscale_ip": "",
  "tailscale_dns": "",
  "lan_ips": [],
  "is_hub": true
}
```
