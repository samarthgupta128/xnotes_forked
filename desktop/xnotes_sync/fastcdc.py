"""Deterministic FastCDC content-defined chunking.

Uses a fixed, deterministic 256-entry Gear hash table derived via SplitMix64 from
a fixed seed so Linux, Windows, and Android (Kotlin) produce identical chunk
boundaries for the exact same byte stream.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Iterator

MIN_SIZE = 16 * 1024       # 16 KiB
AVG_SIZE = 64 * 1024       # 64 KiB
MAX_SIZE = 256 * 1024      # 256 KiB

# Masks calibrated for AVG_SIZE = 64 KiB (2^16):
# MASK_S (more 1-bits -> harder to match -> stretches past avg) = 17 bits
# MASK_L (fewer 1-bits -> easier to match -> cuts near avg)   = 15 bits
_MASK_S = 0x0000D90003530000
_MASK_L = 0x0000D90003500000
_U64_MASK = 0xFFFFFFFFFFFFFFFF


def _build_gear_table() -> tuple[int, ...]:
    """Generate a deterministic 256-entry 64-bit Gear table."""
    state = 0x584E4F5445534344  # "XNOTESCD"
    table: list[int] = []
    for _ in range(256):
        state = (state + 0x9E3779B97F4A7C15) & _U64_MASK
        z = state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _U64_MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _U64_MASK
        z = z ^ (z >> 31)
        table.append(z)
    return tuple(table)


GEAR_TABLE = _build_gear_table()


@dataclass(frozen=True)
class ChunkMeta:
    sha256: str
    offset: int
    length: int

    def to_dict(self) -> dict:
        return {"sha256": self.sha256, "offset": self.offset, "length": self.length}

    @classmethod
    def from_dict(cls, d: dict) -> ChunkMeta:
        return cls(sha256=str(d["sha256"]), offset=int(d["offset"]), length=int(d["length"]))


def _find_cut_point(buf: memoryview, start: int, end: int) -> int:
    """Return cut index within buf[start:end] using FastCDC normalized chunking."""
    n = end - start
    if n <= MIN_SIZE:
        return end

    max_end = start + min(n, MAX_SIZE)
    normal_end = start + min(n, AVG_SIZE)

    fp = 0
    table = GEAR_TABLE
    pos = start + MIN_SIZE

    while pos < normal_end:
        fp = ((fp << 1) + table[buf[pos]]) & _U64_MASK
        if (fp & _MASK_S) == 0:
            return pos + 1
        pos += 1

    while pos < max_end:
        fp = ((fp << 1) + table[buf[pos]]) & _U64_MASK
        if (fp & _MASK_L) == 0:
            return pos + 1
        pos += 1

    return max_end


def iter_chunks_bytes(data: bytes | bytearray | memoryview) -> Iterator[tuple[ChunkMeta, memoryview]]:
    """Yield (ChunkMeta, slice_view) across an in-memory buffer."""
    view = memoryview(data)
    total = len(view)
    if total == 0:
        return
    offset = 0
    while offset < total:
        cut = _find_cut_point(view, offset, total)
        piece = view[offset:cut]
        digest = hashlib.sha256(piece).hexdigest()
        yield ChunkMeta(sha256=digest, offset=offset, length=cut - offset), piece
        offset = cut


def chunk_stream(stream: BinaryIO, read_window: int = 4 * 1024 * 1024) -> tuple[str, int, list[ChunkMeta]]:
    """Stream-chunk a file-like object and return (full_sha256, total_size, chunks)."""
    full_hash = hashlib.sha256()
    chunks: list[ChunkMeta] = []
    buf = bytearray()
    global_offset = 0
    eof = False

    while not eof or len(buf) > 0:
        while not eof and len(buf) < MAX_SIZE * 2:
            block = stream.read(read_window)
            if not block:
                eof = True
                break
            full_hash.update(block)
            buf.extend(block)

        if not buf:
            break

        avail = len(buf)
        if not eof and avail < MAX_SIZE:
            continue

        # Only cut up to MAX_SIZE unless at EOF and remaining <= MAX_SIZE
        with memoryview(buf) as view:
            limit = avail if eof else min(avail, MAX_SIZE)
            if eof and avail <= MIN_SIZE:
                cut = avail
            else:
                cut = _find_cut_point(view, 0, limit)
            digest = hashlib.sha256(view[:cut]).hexdigest()

        chunks.append(ChunkMeta(sha256=digest, offset=global_offset, length=cut))
        global_offset += cut
        del buf[:cut]

    return full_hash.hexdigest(), global_offset, chunks


def chunk_file(path: Path) -> tuple[str, int, list[ChunkMeta]]:
    """Compute full SHA-256, byte size, and FastCDC chunks for a file."""
    with path.open("rb") as f:
        return chunk_stream(f)


def read_chunk_slice(path: Path, offset: int, length: int) -> bytes:
    """Read an exact byte range from disk."""
    with path.open("rb") as f:
        f.seek(offset)
        return f.read(length)
