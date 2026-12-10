"""CLI entrypoint for headless XNotes Private Cloud Sync Daemon."""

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
        return Path(env)
    return Path.home() / "XNotes"


def default_data_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "xnotes-desktop"


def install_systemd_service(notes_dir: Path, port: int) -> Path:
    repo_desktop = Path(__file__).resolve().parent.parent
    service_dir = Path.home() / ".config" / "systemd" / "user"
    service_dir.mkdir(parents=True, exist_ok=True)
    unit_path = service_dir / "xnotes-syncd.service"
    unit = (
        "[Unit]\n"
        "Description=XNotes Private Cloud Sync Hub\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"WorkingDirectory={repo_desktop}\n"
        f"Environment=PYTHONPATH={repo_desktop}\n"
        f"ExecStart={sys.executable} -m xnotes_sync --notes-dir \"{notes_dir}\" --port {port}\n"
        "Restart=on-failure\n"
        "RestartSec=3\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )
    unit_path.write_text(unit, encoding="utf-8")
    return unit_path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="XNotes Private Cloud Sync Hub Daemon")
    p.add_argument("--notes-dir", type=Path, default=default_notes_dir())
    p.add_argument("--data-dir", type=Path, default=default_data_dir())
    p.add_argument("--bind", default="0.0.0.0")
    p.add_argument("--port", type=int, default=DEFAULT_SYNC_PORT)
    p.add_argument("--show-pair", action="store_true", help="Print pairing code & URI on startup")
    p.add_argument("--install-service", action="store_true", help="Write systemd --user service unit and exit")
    args = p.parse_args(argv)

    if args.install_service:
        unit = install_systemd_service(args.notes_dir.expanduser().resolve(), args.port)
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
