"""Pure-Python ISO/IEC 18004 QR Code SVG generator (Versions 1-10, Byte mode, ECC-L)."""

from __future__ import annotations

# GF(256) with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11d)
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_gen_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        factor = _EXP[i]
        for j, c in enumerate(poly):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, factor)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_gen_poly(ec_len)
    res = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data) :]


# (version, size, [(count, data_cw, ec_cw), ...], align_centers)
_VERSIONS_L: list[tuple[int, int, list[tuple[int, int, int]], list[int]]] = [
    (1, 21, [(1, 19, 7)], []),
    (2, 25, [(1, 34, 10)], [6, 18]),
    (3, 29, [(1, 55, 15)], [6, 22]),
    (4, 33, [(1, 80, 20)], [6, 26]),
    (5, 37, [(1, 108, 26)], [6, 30]),
    (6, 41, [(2, 68, 18)], [6, 34]),
    (7, 45, [(2, 78, 20)], [6, 22, 38]),
    (8, 49, [(2, 97, 24)], [6, 24, 42]),
    (9, 53, [(2, 116, 30)], [6, 26, 46]),
    (10, 57, [(2, 68, 18), (2, 69, 18)], [6, 28, 50]),
]


def _encode_codewords(payload: bytes) -> tuple[int, int, list[int], list[int]]:
    n = len(payload)
    chosen = None
    for ver, size, groups, align in _VERSIONS_L:
        total_data = sum(cnt * dcw for cnt, dcw, _ in groups)
        header_bits = 4 + (8 if ver <= 9 else 16)
        if header_bits + n * 8 <= total_data * 8:
            chosen = (ver, size, groups, align, total_data)
            break
    if chosen is None:
        raise ValueError(f"payload too long for QR V1-10 ({n} bytes)")

    ver, size, groups, align, total_data = chosen
    bits: list[int] = []

    def push_bits(val: int, width: int) -> None:
        for b in range(width - 1, -1, -1):
            bits.append((val >> b) & 1)

    push_bits(0b0100, 4)  # Byte mode
    push_bits(n, 8 if ver <= 9 else 16)
    for byte in payload:
        push_bits(byte, 8)

    cap_bits = total_data * 8
    term = min(4, cap_bits - len(bits))
    push_bits(0, term)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw: list[int] = []
    for i in range(0, len(bits), 8):
        val = 0
        for j in range(8):
            val = (val << 1) | bits[i + j]
        data_cw.append(val)

    pad_cycle = (0xEC, 0x11)
    idx = 0
    while len(data_cw) < total_data:
        data_cw.append(pad_cycle[idx & 1])
        idx += 1

    blocks_data: list[list[int]] = []
    blocks_ec: list[list[int]] = []
    pos = 0
    for cnt, dcw, ecw in groups:
        for _ in range(cnt):
            blk = data_cw[pos : pos + dcw]
            pos += dcw
            blocks_data.append(blk)
            blocks_ec.append(_rs_remainder(blk, ecw))

    interleaved: list[int] = []
    max_d = max(len(b) for b in blocks_data)
    for i in range(max_d):
        for b in blocks_data:
            if i < len(b):
                interleaved.append(b[i])
    max_e = max(len(b) for b in blocks_ec)
    for i in range(max_e):
        for b in blocks_ec:
            if i < len(b):
                interleaved.append(b[i])

    return ver, size, interleaved, align


def _bch_format(ecc_bits: int, mask_id: int) -> int:
    data = (ecc_bits << 3) | mask_id
    d = data << 10
    gen = 0x537
    for i in range(14, 9, -1):
        if (d >> i) & 1:
            d ^= gen << (i - 10)
    return ((data << 10) | d) ^ 0x5412


def _bch_version(ver: int) -> int:
    d = ver << 12
    gen = 0x1F25
    for i in range(17, 11, -1):
        if (d >> i) & 1:
            d ^= gen << (i - 12)
    return (ver << 12) | d


def _build_matrix(ver: int, size: int, codewords: list[int], align: list[int]) -> list[list[int]]:
    grid = [[-1] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def set_mod(r: int, c: int, val: int, is_func: bool = True) -> None:
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = val
            if is_func:
                func[r][c] = True

    def place_finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = (
                        dr in (0, 6)
                        or dc in (0, 6)
                        or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    set_mod(r, c, 1 if dark else 0)
                else:
                    set_mod(r, c, 0)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    for i in range(8, size - 8):
        val = 1 if (i % 2 == 0) else 0
        set_mod(6, i, val)
        set_mod(i, 6, val)

    set_mod(size - 8, 8, 1)  # Dark module

    for r in align:
        for c in align:
            if (r < 9 and c < 9) or (r < 9 and c > size - 10) or (r > size - 10 and c < 9):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_mod(r + dr, c + dc, 1 if dark else 0)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            func[8][i] = True
            func[i][8] = True
    for i in range(size - 8, size):
        func[8][i] = True
    for i in range(size - 7, size):
        func[i][8] = True

    if ver >= 7:
        vbits = _bch_version(ver)
        for i in range(18):
            bit = (vbits >> i) & 1
            r = i // 3
            c = size - 11 + (i % 3)
            set_mod(r, c, bit)
            set_mod(c, r, bit)

    # Place data bits
    all_bits: list[int] = []
    for cw in codewords:
        for b in range(7, -1, -1):
            all_bits.append((cw >> b) & 1)

    bit_idx = 0
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not func[r][c]:
                    grid[r][c] = all_bits[bit_idx] if bit_idx < len(all_bits) else 0
                    bit_idx += 1
        up = not up
        col -= 2

    def mask_fn(m: int, r: int, c: int) -> bool:
        if m == 0:
            return (r + c) % 2 == 0
        if m == 1:
            return r % 2 == 0
        if m == 2:
            return c % 3 == 0
        if m == 3:
            return (r + c) % 3 == 0
        if m == 4:
            return ((r // 2) + (c // 3)) % 2 == 0
        if m == 5:
            return ((r * c) % 2 + (r * c) % 3) == 0
        if m == 6:
            return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
        return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0

    def apply_mask_and_score(m: int) -> tuple[int, list[list[int]]]:
        cand = [row[:] for row in grid]
        for r in range(size):
            for c in range(size):
                if not func[r][c] and mask_fn(m, r, c):
                    cand[r][c] ^= 1
        fmt = _bch_format(0b01, m)  # ECC Level L = 01
        for i in range(6):
            bit = (fmt >> (14 - i)) & 1
            cand[8][i] = bit
            cand[size - 1 - i][8] = bit
        cand[8][7] = (fmt >> 8) & 1
        cand[8][8] = (fmt >> 7) & 1
        cand[7][8] = (fmt >> 6) & 1
        cand[size - 7][8] = (fmt >> 8) & 1
        for i in range(6):
            bit = (fmt >> (5 - i)) & 1
            cand[5 - i][8] = bit
            cand[8][size - 6 + i] = bit
        cand[8][size - 8] = (fmt >> 7) & 1
        cand[8][size - 7] = (fmt >> 6) & 1

        # Penalty score (simplified rules 1+3+4 sufficient for clean contrast)
        pen = 0
        for r in range(size):
            run = 1
            for c in range(1, size):
                if cand[r][c] == cand[r][c - 1]:
                    run += 1
                    if run == 5:
                        pen += 3
                    elif run > 5:
                        pen += 1
                else:
                    run = 1
        for c in range(size):
            run = 1
            for r in range(1, size):
                if cand[r][c] == cand[r - 1][c]:
                    run += 1
                    if run == 5:
                        pen += 3
                    elif run > 5:
                        pen += 1
                else:
                    run = 1
        dark = sum(sum(row) for row in cand)
        pct = (dark * 100) // (size * size)
        pen += (abs(pct - 50) // 5) * 10
        return pen, cand

    best = min((apply_mask_and_score(m) for m in range(8)), key=lambda x: x[0])
    return best[1]


def qr_matrix(text: str) -> list[list[int]]:
    ver, size, cw, align = _encode_codewords(text.encode("utf-8"))
    return _build_matrix(ver, size, cw, align)


def qr_svg(text: str, module_px: int = 6, border: int = 3) -> str:
    mat = qr_matrix(text)
    n = len(mat)
    total = (n + border * 2) * module_px
    rects: list[str] = []
    for r, row in enumerate(mat):
        for c, val in enumerate(row):
            if val:
                x = (c + border) * module_px
                y = (r + border) * module_px
                rects.append(f'<rect x="{x}" y="{y}" width="{module_px}" height="{module_px}"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#111111">{"".join(rects)}</g></svg>'
    )
