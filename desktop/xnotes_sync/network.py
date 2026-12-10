"""Tailscale, LAN discovery, and device pairing utilities."""

from __future__ import annotations

import json
import platform
import secrets
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable

DEFAULT_SYNC_PORT = 8420
DEFAULT_DISCOVERY_PORT = 8421


@dataclass
class TailscalePeer:
    hostname: str
    dns_name: str
    ips: list[str]
    os_name: str
    online: bool


@dataclass
class TailscaleInfo:
    available: bool
    running: bool
    self_hostname: str
    self_dns_name: str
    self_ips: list[str]
    tailnet: str
    peers: list[TailscalePeer]
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "available": self.available,
            "running": self.running,
            "self_hostname": self.self_hostname,
            "self_dns_name": self.self_dns_name,
            "self_ips": self.self_ips,
            "tailnet": self.tailnet,
            "error": self.error,
            "peers": [
                {
                    "hostname": p.hostname,
                    "dns_name": p.dns_name,
                    "ips": p.ips,
                    "os": p.os_name,
                    "online": p.online,
                }
                for p in self.peers
            ],
        }


def get_tailscale_info(timeout: float = 2.5) -> TailscaleInfo:
    """Query local `tailscale status --json` safely without throwing."""
    try:
        proc = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return TailscaleInfo(False, False, socket.gethostname(), "", [], "", [], "tailscale CLI not installed")
    except Exception as exc:
        return TailscaleInfo(True, False, socket.gethostname(), "", [], "", [], str(exc))

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "tailscale not running").strip()
        return TailscaleInfo(True, False, socket.gethostname(), "", [], "", [], err)

    try:
        data = json.loads(proc.stdout)
    except Exception as exc:
        return TailscaleInfo(True, False, socket.gethostname(), "", [], "", [], f"invalid JSON: {exc}")

    backend_state = data.get("BackendState", "")
    self_node = data.get("Self") or {}
    self_ips = [ip for ip in (self_node.get("TailscaleIPs") or []) if ":" not in ip] or list(self_node.get("TailscaleIPs") or [])
    self_host = self_node.get("HostName") or socket.gethostname()
    self_dns = (self_node.get("DNSName") or "").rstrip(".")
    tailnet = (data.get("CurrentTailnet") or {}).get("Name") or ""

    peers: list[TailscalePeer] = []
    for peer in (data.get("Peer") or {}).values():
        ips = [ip for ip in (peer.get("TailscaleIPs") or []) if ":" not in ip] or list(peer.get("TailscaleIPs") or [])
        peers.append(
            TailscalePeer(
                hostname=peer.get("HostName") or "",
                dns_name=(peer.get("DNSName") or "").rstrip("."),
                ips=ips,
                os_name=peer.get("OS") or "",
                online=bool(peer.get("Online", False)),
            )
        )
    peers.sort(key=lambda p: (not p.online, p.hostname.lower()))

    return TailscaleInfo(
        available=True,
        running=(backend_state == "Running"),
        self_hostname=self_host,
        self_dns_name=self_dns,
        self_ips=self_ips,
        tailnet=tailnet,
        peers=peers,
        error="" if backend_state == "Running" else f"state={backend_state}",
    )


def get_lan_ips() -> list[str]:
    """Return likely non-loopback, non-Tailscale local IPv4 addresses."""
    ips: list[str] = []
    # Primary outbound interface probe (no packets actually sent on UDP)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127.") and not ip.startswith("100."):
                ips.append(ip)
    except Exception:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("100.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


def device_name() -> str:
    return socket.gethostname() or platform.node() or "xnotes-desktop"


def generate_pairing_code() -> str:
    """6-digit human-friendly OTP pairing code."""
    return f"{secrets.randbelow(1_000_000):06d}"


def build_pair_uri(
    port: int,
    code: str,
    ts_info: TailscaleInfo | None = None,
    lan_ips: list[str] | None = None,
) -> str:
    """Build a compact pairing URI for QR scanning on Android/Windows."""
    from urllib.parse import urlencode

    ts = ts_info or get_tailscale_info()
    lans = lan_ips if lan_ips is not None else get_lan_ips()
    params: dict[str, str] = {
        "name": ts.self_hostname or device_name(),
        "port": str(port),
        "code": code,
    }
    if ts.running and ts.self_ips:
        params["ts"] = ts.self_ips[0]
    if ts.running and ts.self_dns_name:
        params["dns"] = ts.self_dns_name
    if lans:
        params["lan"] = lans[0]
    return f"xnotes://pair?{urlencode(params)}"


class LanDiscoveryBeacon:
    """Broadcasts/listens for XNotes hubs on the same Wi-Fi/LAN via UDP."""

    MAGIC = "XNOTES_SYNC_V1"

    def __init__(
        self,
        port: int = DEFAULT_SYNC_PORT,
        discovery_port: int = DEFAULT_DISCOVERY_PORT,
        hub_id: str = "",
        name: str | None = None,
        is_hub: bool = True,
        on_peer: Callable[[dict], None] | None = None,
    ) -> None:
        self.port = port
        self.discovery_port = discovery_port
        self.hub_id = hub_id
        self.name = name or device_name()
        self.is_hub = is_hub
        self.on_peer = on_peer
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._discovered: dict[str, dict] = {}
        self._lock = threading.Lock()

    def start(self) -> None:
        self._stop.clear()
        t_listen = threading.Thread(target=self._listen_loop, name="xnotes-lan-listen", daemon=True)
        t_listen.start()
        self._threads.append(t_listen)
        if self.is_hub:
            t_bcast = threading.Thread(target=self._broadcast_loop, name="xnotes-lan-bcast", daemon=True)
            t_bcast.start()
            self._threads.append(t_bcast)

    def stop(self) -> None:
        self._stop.set()

    def discovered_hubs(self, max_age: float = 20.0) -> list[dict]:
        now = time.time()
        with self._lock:
            stale = [k for k, v in self._discovered.items() if now - v.get("seen_at", 0.0) > max_age]
            for k in stale:
                del self._discovered[k]
            return list(self._discovered.values())

    def _payload(self) -> bytes:
        ts = get_tailscale_info(timeout=1.0)
        msg = {
            "magic": self.MAGIC,
            "hub_id": self.hub_id,
            "name": self.name,
            "port": self.port,
            "tailscale_ip": ts.self_ips[0] if ts.running and ts.self_ips else "",
            "tailscale_dns": ts.self_dns_name if ts.running else "",
            "lan_ips": get_lan_ips(),
            "is_hub": self.is_hub,
        }
        return json.dumps(msg, separators=(",", ":")).encode("utf-8")

    def _broadcast_loop(self) -> None:
        while not self._stop.is_set():
            try:
                data = self._payload()
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    sock.settimeout(1.0)
                    sock.sendto(data, ("255.255.255.255", self.discovery_port))
            except Exception:
                pass
            self._stop.wait(4.0)

    def _listen_loop(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except Exception:
                pass
            sock.bind(("", self.discovery_port))
            sock.settimeout(1.0)
        except Exception:
            return

        with sock:
            while not self._stop.is_set():
                try:
                    raw, addr = sock.recvfrom(4096)
                except socket.timeout:
                    continue
                except Exception:
                    break
                try:
                    info = json.loads(raw.decode("utf-8"))
                    if info.get("magic") != self.MAGIC:
                        continue
                    if info.get("hub_id") == self.hub_id and self.hub_id:
                        continue
                    info["sender_ip"] = addr[0]
                    info["seen_at"] = time.time()
                    key = info.get("hub_id") or f"{addr[0]}:{info.get('port')}"
                    with self._lock:
                        self._discovered[key] = info
                    if self.on_peer:
                        self.on_peer(info)
                except Exception:
                    continue
