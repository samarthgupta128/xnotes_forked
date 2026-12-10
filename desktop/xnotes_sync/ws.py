"""Minimal RFC 6455 WebSocket server & client in pure Python stdlib."""

from __future__ import annotations

import base64
import hashlib
import os
import socket
import struct
import threading
from typing import Callable

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def compute_accept_key(key: str) -> str:
    raw = (key.strip() + _WS_GUID).encode("ascii")
    return base64.b64encode(hashlib.sha1(raw).digest()).decode("ascii")


def encode_frame(payload: bytes, opcode: int = 0x1, mask: bool = False) -> bytes:
    """Encode an RFC 6455 single-frame message (text=0x1, close=0x8, ping=0x9, pong=0xA)."""
    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload)
    mask_bit = 0x80 if mask else 0x00
    if length < 126:
        header.append(mask_bit | length)
    elif length <= 0xFFFF:
        header.append(mask_bit | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack("!Q", length))

    if mask:
        key = os.urandom(4)
        header.extend(key)
        masked = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
        return bytes(header) + masked
    return bytes(header) + payload


def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except OSError:
            return None
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def read_frame(sock: socket.socket) -> tuple[int, bytes] | None:
    """Read one WebSocket frame; returns (opcode, unmasked_payload) or None on EOF."""
    first2 = _recv_exact(sock, 2)
    if first2 is None:
        return None
    b0, b1 = first2[0], first2[1]
    opcode = b0 & 0x0F
    masked = (b1 & 0x80) != 0
    length = b1 & 0x7F
    if length == 126:
        ext = _recv_exact(sock, 2)
        if ext is None:
            return None
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = _recv_exact(sock, 8)
        if ext is None:
            return None
        length = struct.unpack("!Q", ext)[0]
    if length > 16 * 1024 * 1024:
        return None

    mask_key = _recv_exact(sock, 4) if masked else b""
    if masked and mask_key is None:
        return None
    payload = _recv_exact(sock, length) if length > 0 else b""
    if payload is None:
        return None
    if masked and mask_key:
        payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return opcode, payload


class WebSocketClientHub:
    """Thread-safe registry of connected WebSocket clients for live sync broadcasts."""

    def __init__(self) -> None:
        self._clients: set[socket.socket] = set()
        self._lock = threading.Lock()

    def add(self, sock: socket.socket) -> None:
        with self._lock:
            self._clients.add(sock)

    def remove(self, sock: socket.socket) -> None:
        with self._lock:
            self._clients.discard(sock)

    def count(self) -> int:
        with self._lock:
            return len(self._clients)

    def close_all(self) -> None:
        close_frame = encode_frame(b"", opcode=0x8, mask=False)
        with self._lock:
            for s in list(self._clients):
                try:
                    s.sendall(close_frame)
                except OSError:
                    pass
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    s.close()
                except OSError:
                    pass
            self._clients.clear()

    def broadcast_text(self, text: str) -> None:
        frame = encode_frame(text.encode("utf-8"), opcode=0x1, mask=False)
        dead: list[socket.socket] = []
        with self._lock:
            for s in self._clients:
                try:
                    s.sendall(frame)
                except OSError:
                    dead.append(s)
            for s in dead:
                self._clients.discard(s)


def connect_ws_listener(
    host: str,
    port: int,
    path: str,
    token: str,
    on_message: Callable[[str], None],
    stop_event: threading.Event,
) -> None:
    """Blocking WebSocket client loop with automatic reconnect for SyncClient."""
    backoff = 1.0
    while not stop_event.is_set():
        sock: socket.socket | None = None
        try:
            sock = socket.create_connection((host, port), timeout=10.0)
            ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {ws_key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n"
                f"Authorization: Bearer {token}\r\n"
                f"\r\n"
            ).encode("ascii")
            sock.sendall(req)

            buf = bytearray()
            while b"\r\n\r\n" not in buf and len(buf) < 8192:
                chunk = sock.recv(1024)
                if not chunk:
                    raise ConnectionError("EOF during WS handshake")
                buf.extend(chunk)
            header_text = buf.split(b"\r\n\r\n", 1)[0].decode("latin1")
            if "101 " not in header_text.splitlines()[0]:
                raise ConnectionError(f"WS upgrade failed: {header_text.splitlines()[0]}")

            sock.settimeout(30.0)
            backoff = 1.0
            while not stop_event.is_set():
                try:
                    res = read_frame(sock)
                except socket.timeout:
                    sock.sendall(encode_frame(b"ping", opcode=0x9, mask=True))
                    continue
                if res is None:
                    break
                opcode, payload = res
                if opcode == 0x8:
                    break
                if opcode == 0x9:
                    sock.sendall(encode_frame(payload, opcode=0xA, mask=True))
                elif opcode == 0x1:
                    on_message(payload.decode("utf-8", errors="replace"))
        except Exception:
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        if not stop_event.is_set():
            stop_event.wait(backoff)
            backoff = min(backoff * 2.0, 20.0)
