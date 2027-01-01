# Security Policy

## Security Model

XNotes Desktop is designed for **private, self-hosted, local-network or Tailscale mesh use**—there is no central cloud service or telemetry.

- **Local UI isolation**: All `/api/local/*` routes are strictly restricted to loopback clients (`127.0.0.1` / `::1`) and require a per-process random `X-Local-Token` issued by `/api/local/bootstrap`.
- **Device authentication**: External sync clients pair using a short-lived 6-digit OTP (10-minute TTL, constant-time `hmac.compare_digest`). Paired bearer tokens are stored only as SHA-256 hashes in `sync.db` and can be revoked anytime.
- **Path traversal protection**: All relative file and asset paths pass through `normalize_rel_path()` and `abs_path()`, rejecting `..`, empty segments, and symlinks/paths escaping `notes_dir`.
- **Safe template evaluation**: `.xtemplate` math expressions are parsed with bounded recursive-descent parsers—never `eval()` or `new Function()`.
- **No external network calls**: The bundled UI, renderer, and SVG icons render completely offline with zero external CDNs or fonts.
- **Transport encryption**: Sync HTTP/WebSocket traffic is plain HTTP over the chosen interface. **Do not expose port `8420` directly to the public internet.** Use [Tailscale](https://tailscale.com/) (WireGuard encrypted) or a trusted LAN/VPN.

## Reporting a Vulnerability

If you discover a security issue, please **do not** open a public issue with exploit details. Instead, report it privately via GitHub Security Advisories on the repository (or contact the maintainer directly) with:

- Affected version / commit
- Reproduction steps
- Expected vs actual impact

Please allow reasonable time for a fix and disclosure coordination.
