"""CLI entrypoint for headless XNotes Desktop Sync Hub Daemon."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from pathlib import Path

from .network import DEFAULT_SYNC_PORT
from .server import SyncHubService


def default_notes_dir() -> Path:
    env = os.environ.get("XNOTES_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / "XNotes"


def default_data_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return base / "xnotes-desktop"


def default_bind_host() -> str:
    return os.environ.get("XNOTES_BIND") or "0.0.0.0"


def default_sync_port() -> int:
    raw = os.environ.get("XNOTES_PORT")
    if raw:
        try:
            return int(raw)
        except ValueError:
            pass
    return DEFAULT_SYNC_PORT


def install_systemd_service(notes_dir: Path, port: int, bind_host: str = "0.0.0.0") -> Path:
    app_root = Path(__file__).resolve().parent.parent
    service_dir = Path.home() / ".config" / "systemd" / "user"
    service_dir.mkdir(parents=True, exist_ok=True)
    unit_path = service_dir / "xnotes-syncd.service"
    has_app = (app_root / "xnotes_app" / "main.py").is_file()
    exec_cmd = (
        f'/usr/bin/env python3 -m xnotes_app.main --headless --notes-dir "{notes_dir}" --bind "{bind_host}" --port {port}'
        if has_app
        else f'/usr/bin/env python3 -m xnotes_sync --notes-dir "{notes_dir}" --bind "{bind_host}" --port {port}'
    )
    unit = (
        "[Unit]\n"
        "Description=XNotes Desktop Private Sync Hub\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"WorkingDirectory={app_root}\n"
        f"Environment=PYTHONPATH={app_root}\n"
        f"Environment=XNOTES_DIR={notes_dir}\n"
        f"Environment=XNOTES_BIND={bind_host}\n"
        f"Environment=XNOTES_PORT={port}\n"
        f"ExecStart={exec_cmd}\n"
        "Restart=on-failure\n"
        "RestartSec=3\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )
    unit_path.write_text(unit, encoding="utf-8")
    return unit_path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="XNotes Desktop Private Sync Hub Daemon")
    p.add_argument("--notes-dir", type=Path, default=default_notes_dir())
    p.add_argument("--data-dir", type=Path, default=default_data_dir())
    p.add_argument("--bind", default=default_bind_host())
    p.add_argument("--port", type=int, default=default_sync_port())
    p.add_argument("--show-pair", action="store_true", help="Print pairing code & URI on startup")
    p.add_argument("--install-service", action="store_true", help="Write systemd --user service unit and exit")
    args = p.parse_args(argv)

    if args.install_service:
        unit = install_systemd_service(args.notes_dir.expanduser().resolve(), args.port, args.bind)
        print(f"Wrote {unit}")
        print("Enable & start with: systemctl --user daemon-reload && systemctl --user enable --now xnotes-syncd")
        return 0

    svc = SyncHubService(args.notes_dir, args.data_dir, bind_host=args.bind, port=args.port)
    svc.start()
    status = svc.status_payload()
    print(json.dumps({"listening_port": svc.port, "notes_dir": status["notes_dir"], "tailscale": status["tailscale"]["self_ips"], "lan": status["lan_ips"]}))
    if args.show_pair:
        pair = svc.ensure_pairing_code()
        print(f"Pairing code: {pair['code']} (expires in {pair['expires_in_sec']}s)")
        print(f"Pair URI: {pair['pair_uri']}")

    stop = False

    def _sig(_signum: int, _frame: object) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)

    try:
        while not stop:
            time.sleep(0.5)
    finally:
        svc.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
