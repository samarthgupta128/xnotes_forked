"""Pure-Python 1:1 port of StrokeEngine, PdfColorFilter, TapeGeometry, and TemplateEval."""

from __future__ import annotations

import math
from typing import Any

# PageStyle constants
PAGE_DEFAULT_SPACING = 64.0
PAGE_MIN_SPACING = 16.0
PAGE_MAX_SPACING = 200.0
PAGE_DEFAULT_PATTERN_COLOR = (150, 150, 150, 128)
PAGE_DEFAULT_ACCENT_COLOR = (214, 72, 72, 150)
PAGE_LINE_THICKNESS = 1.5
PAGE_DOT_RADIUS = 2.0

# TapeGeometry constants
TAPE_CORNER = 4.0
TAPE_STRIPE_PITCH = 14.0
TAPE_STRIPE_BAND = 6.0
TAPE_DOT_PITCH = 12.0
TAPE_DOT_RADIUS = 2.2
TAPE_GRID_PITCH = 12.0
TAPE_GRID_LINE = 1.4
TAPE_OUTLINE_WIDTH = 1.6
TAPE_DASH_ON = 7.0
TAPE_DASH_GAP = 5.0

# PdfColorFilter presets
PDF_FILTER_PRESETS: dict[str, dict[str, float]] = {
    "original": {"contrast": 100.0, "invert": 0.0, "brightness": 100.0, "sepia": 0.0},
    "dark": {"contrast": 100.0, "invert": 95.0, "brightness": 100.0, "sepia": 0.0},
    "oled": {"contrast": 110.0, "invert": 100.0, "brightness": 100.0, "sepia": 0.0},
    "sepia": {"contrast": 100.0, "invert": 0.0, "brightness": 96.0, "sepia": 60.0},
}


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def parse_color_rgba(c: Any, fallback: tuple[int, int, int, int] = (0, 0, 0, 255)) -> tuple[int, int, int, int]:
    """Parse dict/list/hex color into (r, g, b, a) 0..255."""
    if not c:
        return fallback
    if isinstance(c, dict):
        return (
            int(clamp(float(c.get("r", 0)), 0, 255)),
            int(clamp(float(c.get("g", 0)), 0, 255)),
            int(clamp(float(c.get("b", 0)), 0, 255)),
            int(clamp(float(c.get("a", 255)), 0, 255)),
        )
    if isinstance(c, (list, tuple)):
        r = int(clamp(float(c[0]), 0, 255)) if len(c) > 0 else 0
        g = int(clamp(float(c[1]), 0, 255)) if len(c) > 1 else 0
        b = int(clamp(float(c[2]), 0, 255)) if len(c) > 2 else 0
        a = int(clamp(float(c[3]), 0, 255)) if len(c) > 3 else 255
        return (r, g, b, a)
    if isinstance(c, str):
        s = c.strip()
        if s.startswith("#"):
            hx = s[1:]
            if len(hx) == 3:
                return (int(hx[0] * 2, 16), int(hx[1] * 2, 16), int(hx[2] * 2, 16), 255)
            if len(hx) == 6:
                return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16), 255)
            if len(hx) == 8:
                return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16), int(hx[6:8], 16))
    return fallback


def luminance_rgba(c: tuple[int, int, int, int]) -> float:
    return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255.0


def mix_rgba(a: tuple[int, int, int, int], b: tuple[int, int, int, int], t: float) -> tuple[int, int, int, int]:
    k = clamp(t, 0.0, 1.0)
    return (
        int(round(a[0] + (b[0] - a[0]) * k)),
        int(round(a[1] + (b[1] - a[1]) * k)),
        int(round(a[2] + (b[2] - a[2]) * k)),
        int(round(a[3] + (b[3] - a[3]) * k)),
    )


def tape_print_color(c: Any) -> tuple[int, int, int, int]:
    base = parse_color_rgba(c, (255, 196, 120, 255))
    if luminance_rgba(base) > 0.3:
        return mix_rgba(base, (0, 0, 0, 255), 0.28)
    return mix_rgba(base, (255, 255, 255, 255), 0.32)


def adapt_ink_rgba(c: Any, paper_mode: str) -> tuple[int, int, int, int]:
    obj = parse_color_rgba(c)
    if paper_mode == "original":
        return obj
    lum = luminance_rgba(obj)
    if paper_mode in ("dark", "oled") and lum < 0.18:
        return (
            min(255, 242 - round(obj[0] * 0.6)),
            min(255, 238 - round(obj[1] * 0.6)),
            min(255, 230 - round(obj[2] * 0.6)),
            obj[3],
        )
    if paper_mode == "light" and lum > 0.85:
        return (
            max(0, 26 + round((255 - obj[0]) * 0.5)),
            max(0, 23 + round((255 - obj[1]) * 0.5)),
            max(0, 38 + round((255 - obj[2]) * 0.5)),
            obj[3],
        )
    return obj


def logistic_pressure(p: float) -> float:
    c = clamp(p, 0.0, 1.0)
    k = 8.0
    sig = 1.0 / (1.0 + math.exp(-k * (c - 0.5)))
    s0 = 1.0 / (1.0 + math.exp(k * 0.5))
    s1 = 1.0 / (1.0 + math.exp(-k * 0.5))
    return (sig - s0) / (s1 - s0)


def build_stroke_geometry(stroke: dict[str, Any]) -> dict[str, Any] | None:
    """Compute per-sample positions, modulated widths, and bounding box matching renderer.js."""
    samples = stroke.get("samples") or []
    if not samples:
        return None
    cfg = stroke.get("config") or {}
    tool = stroke.get("tool") or "pen"
    is_hl = tool == "highlighter"
    n = len(samples)

    xs = [float(s[0]) for s in samples]
    ys = [float(s[1]) for s in samples]
    widths: list[float] = []

    base_w = max(0.6, float(cfg.get("base_width") or 3.0))
    min_p = float(cfg.get("pressure_min_factor", 0.35))
    dir_str = float(cfg.get("direction_strength") or 0.0)
    taper_on = bool(cfg.get("taper_enabled", False)) and not is_hl
    taper_min = float(cfg.get("taper_min_factor", 0.15))
    speed_on = bool(cfg.get("speed_enabled") or cfg.get("speed_strength")) and not is_hl
    speed_str = float(cfg.get("speed_strength", 0.35))
    pressure_on = cfg.get("pressure_enabled", True) is not False

    min_x = max_x = xs[0]
    min_y = max_y = ys[0]
    max_r = base_w * 0.5

    for i, s in enumerate(samples):
        w = base_w
        if not is_hl and pressure_on and len(s) > 2 and s[2] is not None:
            w *= min_p + (1.0 - min_p) * logistic_pressure(float(s[2]))

        if not is_hl and dir_str > 0.0 and n > 2:
            a_i = i - 1 if i > 0 else i
            b_i = i + 1 if i + 1 < n else i
            dx = xs[b_i] - xs[a_i]
            dy = ys[b_i] - ys[a_i]
            ln = math.hypot(dx, dy)
            if ln > 1e-4:
                dir_y = abs(dy / ln)
                w *= max(0.12, 1.0 - dir_str * (1.0 - dir_y))

        used_wf = False
        if len(s) > 4 and s[4] is not None:
            try:
                wf = float(s[4])
                if math.isfinite(wf) and wf > 0:
                    w *= clamp(wf, 0.15, 2.5)
                    used_wf = True
            except (TypeError, ValueError):
                pass
        if not used_wf and speed_on and i > 0 and len(s) > 3 and len(samples[i - 1]) > 3:
            if s[3] is not None and samples[i - 1][3] is not None:
                dt = float(s[3]) - float(samples[i - 1][3])
                if dt > 0.5:
                    dist = math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1])
                    vel = dist / dt
                    w *= clamp(1.0 - speed_str * clamp(vel / 2.2, 0.0, 1.0), 0.3, 1.15)

        if taper_on and n > 4:
            edge = min(8, n // 3)
            if edge > 0:
                if i < edge:
                    w *= taper_min + (1.0 - taper_min) * (i / edge)
                elif n - 1 - i < edge:
                    w *= taper_min + (1.0 - taper_min) * ((n - 1 - i) / edge)

        w = max(0.6, w)
        widths.append(w)
        r = w * 0.5
        if r > max_r:
            max_r = r
        if xs[i] < min_x:
            min_x = xs[i]
        if xs[i] > max_x:
            max_x = xs[i]
        if ys[i] < min_y:
            min_y = ys[i]
        if ys[i] > max_y:
            max_y = ys[i]

    return {
        "xs": xs,
        "ys": ys,
        "widths": widths,
        "n": n,
        "min_x": min_x - max_r - 2.0,
        "min_y": min_y - max_r - 2.0,
        "max_x": max_x + max_r + 2.0,
        "max_y": max_y + max_r + 2.0,
        "max_r": max_r,
        "is_hl": is_hl,
    }


def _identity_mat4x5() -> list[float]:
    return [
        1.0, 0.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 0.0, 1.0, 0.0,
    ]


def _mul_mat4x5(a: list[float], b: list[float]) -> list[float]:
    out = [0.0] * 20
    for r in range(4):
        roff = r * 5
        for c in range(4):
            out[roff + c] = (
                a[roff] * b[c]
                + a[roff + 1] * b[5 + c]
                + a[roff + 2] * b[10 + c]
                + a[roff + 3] * b[15 + c]
            )
        out[roff + 4] = (
            a[roff] * b[4]
            + a[roff + 1] * b[9]
            + a[roff + 2] * b[14]
            + a[roff + 3] * b[19]
            + a[roff + 4]
        )
    return out


def build_pdf_filter_matrix(
    contrast: float = 100.0,
    invert: float = 0.0,
    brightness: float = 100.0,
    sepia: float = 0.0,
) -> list[float]:
    c_val = clamp(float(contrast), 10.0, 300.0) / 100.0
    i_val = clamp(float(invert), 0.0, 100.0) / 100.0
    b_val = clamp(float(brightness), 10.0, 300.0) / 100.0
    s_val = clamp(float(sepia), 0.0, 100.0) / 100.0

    m = _identity_mat4x5()
    if abs(c_val - 1.0) > 1e-4:
        t = 127.5 * (1.0 - c_val)
        cm = _identity_mat4x5()
        cm[0] = cm[6] = cm[12] = c_val
        cm[4] = cm[9] = cm[14] = t
        m = _mul_mat4x5(cm, m)
    if i_val > 1e-4:
        s = 1.0 - 2.0 * i_val
        t = 255.0 * i_val
        im = _identity_mat4x5()
        im[0] = im[6] = im[12] = s
        im[4] = im[9] = im[14] = t
        m = _mul_mat4x5(im, m)
    if abs(b_val - 1.0) > 1e-4:
        bm = _identity_mat4x5()
        bm[0] = bm[6] = bm[12] = b_val
        m = _mul_mat4x5(bm, m)
    if s_val > 1e-4:
        inv = 1.0 - s_val
        sm = [
            inv + s_val * 0.393, s_val * 0.769, s_val * 0.189, 0.0, 0.0,
            s_val * 0.349, inv + s_val * 0.686, s_val * 0.168, 0.0, 0.0,
            s_val * 0.272, s_val * 0.534, inv + s_val * 0.131, 0.0, 0.0,
            0.0, 0.0, 0.0, 1.0, 0.0,
        ]
        m = _mul_mat4x5(sm, m)
    return m


def pdf_filter_preset_matrix(preset: str) -> list[float]:
    cfg = PDF_FILTER_PRESETS.get(preset, PDF_FILTER_PRESETS["original"])
    return build_pdf_filter_matrix(
        contrast=cfg["contrast"],
        invert=cfg["invert"],
        brightness=cfg["brightness"],
        sepia=cfg["sepia"],
    )


def apply_pdf_filter_pil(img: Any, matrix: list[float]) -> Any:
    """Apply a 4x5 PdfColorFilter matrix to a PIL Image safely."""
    is_id = all(abs(matrix[i] - ref) < 1e-4 for i, ref in enumerate(_identity_mat4x5()))
    if is_id:
        return img
    rgba = img.convert("RGBA")
    _r, _g, _b, a = rgba.split()
    rgb = img.convert("RGB")
    m12 = (
        matrix[0], matrix[1], matrix[2], matrix[4],
        matrix[5], matrix[6], matrix[7], matrix[9],
        matrix[10], matrix[11], matrix[12], matrix[14],
    )
    out_rgb = rgb.convert("RGB", m12)
    out_r, out_g, out_b = out_rgb.split()
    from PIL import Image

    return Image.merge("RGBA", (out_r, out_g, out_b, a))


_TEMPLATE_FUNCS = {
    "min": min,
    "max": max,
    "abs": abs,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "sqrt": lambda x: math.sqrt(max(0.0, float(x))),
    "clamp": lambda v, lo, hi: clamp(float(v), float(lo), float(hi)),
    "pow": math.pow,
}


class _ExprParser:
    """Safe recursive-descent arithmetic/logical parser for .xtemplate expressions."""

    def __init__(self, src: str, env: dict[str, Any]) -> None:
        self.src = src
        self.n = len(src)
        self.pos = 0
        self.env = env

    def _ws(self) -> None:
        while self.pos < self.n and self.src[self.pos].isspace():
            self.pos += 1

    def _peek(self) -> str:
        self._ws()
        return self.src[self.pos] if self.pos < self.n else ""

    def _match(self, token: str) -> bool:
        self._ws()
        if self.src.startswith(token, self.pos):
            self.pos += len(token)
            return True
        return False

    def parse(self) -> float:
        val = self._ternary()
        return val if math.isfinite(val) else 0.0

    def _ternary(self) -> float:
        cond = self._or()
        if self._match("?"):
            a = self._ternary()
            if self._match(":"):
                b = self._ternary()
                return a if cond else b
            return a
        return cond

    def _or(self) -> float:
        left = self._and()
        while self._match("||"):
            r = self._and()
            left = 1.0 if (left or r) else 0.0
        return left

    def _and(self) -> float:
        left = self._cmp()
        while self._match("&&"):
            r = self._cmp()
            left = 1.0 if (left and r) else 0.0
        return left

    def _cmp(self) -> float:
        left = self._add()
        while True:
            if self._match("<="):
                left = 1.0 if left <= self._add() else 0.0
            elif self._match(">="):
                left = 1.0 if left >= self._add() else 0.0
            elif self._match("=="):
                left = 1.0 if abs(left - self._add()) < 1e-9 else 0.0
            elif self._match("!="):
                left = 1.0 if abs(left - self._add()) >= 1e-9 else 0.0
            elif self._match("<"):
                left = 1.0 if left < self._add() else 0.0
            elif self._match(">"):
                left = 1.0 if left > self._add() else 0.0
            else:
                break
        return left

    def _add(self) -> float:
        left = self._mul()
        while True:
            if self._match("+"):
                left += self._mul()
            elif self._match("-"):
                left -= self._mul()
            else:
                break
        return left

    def _mul(self) -> float:
        left = self._unary()
        while True:
            if self._match("*"):
                left *= self._unary()
            elif self._match("/"):
                d = self._unary()
                left = left / d if abs(d) > 1e-9 else 0.0
            elif self._match("%"):
                d = self._unary()
                left = left % d if abs(d) > 1e-9 else 0.0
            else:
                break
        return left

    def _unary(self) -> float:
        if self._match("-"):
            return -self._unary()
        if self._match("+"):
            return self._unary()
        if self._match("!"):
            return 0.0 if self._unary() else 1.0
        return self._primary()

    def _primary(self) -> float:
        ch = self._peek()
        if ch == "(":
            self.pos += 1
            v = self._ternary()
            self._match(")")
            return v
        if ch.isdigit() or ch == ".":
            start = self.pos
            while self.pos < self.n and (self.src[self.pos].isdigit() or self.src[self.pos] in ".eE"):
                self.pos += 1
            try:
                return float(self.src[start : self.pos])
            except ValueError:
                return 0.0
        if ch.isalpha() or ch in "_$":
            start = self.pos
            while self.pos < self.n and (self.src[self.pos].isalnum() or self.src[self.pos] in "_.$"):
                self.pos += 1
            ident = self.src[start : self.pos]
            if self._match("("):
                args: list[float] = []
                if self._peek() != ")":
                    while True:
                        args.append(self._ternary())
                        if not self._match(","):
                            break
                self._match(")")
                fn = _TEMPLATE_FUNCS.get(ident.lower())
                if fn is None:
                    return 0.0
                try:
                    return float(fn(*args))
                except Exception:
                    return 0.0
            if ident == "true":
                return 1.0
            if ident == "false":
                return 0.0
            if ident in ("pi", "PI"):
                return math.pi
            val = self.env.get(ident, 0.0)
            try:
                return float(val)
            except (TypeError, ValueError):
                return 0.0
        return 0.0


def eval_template_expr(expr: Any, env: dict[str, Any]) -> float:
    if isinstance(expr, bool):
        return 1.0 if expr else 0.0
    if isinstance(expr, (int, float)):
        return float(expr) if math.isfinite(float(expr)) else 0.0
    s = str(expr or "").strip()
    if not s:
        return 0.0
    try:
        return _ExprParser(s, env).parse()
    except Exception:
        return 0.0
