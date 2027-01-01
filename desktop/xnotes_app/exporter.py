"""Vector PDF/PNG exporter & cached thumbnail generator for XNotes Desktop."""

from __future__ import annotations

import hashlib
import io
import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .stroke_and_template import (
    PAGE_DEFAULT_ACCENT_COLOR,
    PAGE_DEFAULT_PATTERN_COLOR,
    PAGE_DEFAULT_SPACING,
    PAGE_DOT_RADIUS,
    PAGE_LINE_THICKNESS,
    PAGE_MAX_SPACING,
    PAGE_MIN_SPACING,
    TAPE_DOT_PITCH,
    TAPE_DOT_RADIUS,
    TAPE_GRID_LINE,
    TAPE_GRID_PITCH,
    TAPE_STRIPE_BAND,
    TAPE_STRIPE_PITCH,
    adapt_ink_rgba,
    apply_pdf_filter_pil,
    build_stroke_geometry,
    clamp,
    eval_template_expr,
    parse_color_rgba,
    pdf_filter_preset_matrix,
    tape_print_color,
)

try:
    import cairo  # type: ignore

    HAS_CAIRO = True
except Exception:
    cairo = None
    HAS_CAIRO = False

HAS_RSVG = shutil.which("rsvg-convert") is not None


def _rgba_f(c: tuple[int, int, int, int], alpha_override: float | None = None) -> tuple[float, float, float, float]:
    a = alpha_override if alpha_override is not None else c[3] / 255.0
    return (c[0] / 255.0, c[1] / 255.0, c[2] / 255.0, clamp(a, 0.0, 1.0))


def _resolve_page_style(doc: dict[str, Any], page: dict[str, Any]) -> dict[str, Any]:
    ps = page.get("style") or {}
    ds = doc.get("style") or {}
    p_tpl = ps.get("template") or ps.get("template_id")
    d_tpl = ds.get("template") or ds.get("template_id")
    same_tpl = (not p_tpl) or (not d_tpl) or (p_tpl == d_tpl)
    tpl_key = p_tpl or d_tpl

    if "pattern" in ps:
        pattern = ps["pattern"]
    elif tpl_key and tpl_key not in ("lines", "grid", "dots", "cornell", "none"):
        pattern = "none"
    elif same_tpl and "pattern" in ds:
        pattern = ds["pattern"]
    elif tpl_key in ("lines", "grid", "dots"):
        pattern = tpl_key
    else:
        pattern = "none"

    spacing = clamp(float(ps.get("spacing") if "spacing" in ps else (ds.get("spacing", PAGE_DEFAULT_SPACING) if same_tpl else PAGE_DEFAULT_SPACING)), PAGE_MIN_SPACING, PAGE_MAX_SPACING)
    pat_col = ps.get("pattern_color") or (ds.get("pattern_color") if same_tpl else None)
    acc_col = ps.get("accent_color") or (ds.get("accent_color") if same_tpl else None) or PAGE_DEFAULT_ACCENT_COLOR
    page_col = ps.get("page_color") or ds.get("page_color")
    tpl_vars = {}
    if same_tpl:
        tpl_vars.update(ds.get("template_vars") or ds.get("vars") or {})
    tpl_vars.update(ps.get("template_vars") or ps.get("vars") or {})
    return {
        "template_key": tpl_key,
        "pattern": pattern or "none",
        "spacing": spacing,
        "pattern_color": parse_color_rgba(pat_col, PAGE_DEFAULT_PATTERN_COLOR),
        "accent_color": parse_color_rgba(acc_col, PAGE_DEFAULT_ACCENT_COLOR),
        "page_color": parse_color_rgba(page_col, (255, 255, 255, 255)) if page_col else None,
        "template_vars": tpl_vars,
    }


def _draw_ruling_clipped(
    ctx: Any,
    w: float,
    h: float,
    pattern: str,
    color_rgba: tuple[int, int, int, int],
    spacing: float,
    clip_rect: tuple[float, float, float, float] | None = None,
) -> None:
    if not pattern or pattern == "none":
        return
    step = clamp(float(spacing or PAGE_DEFAULT_SPACING), PAGE_MIN_SPACING, PAGE_MAX_SPACING)
    rx, ry, rw, rh = clip_rect if clip_rect else (0.0, 0.0, w, h)
    ctx.save()
    if clip_rect:
        ctx.rectangle(rx, ry, rw, rh)
        ctx.clip()
    ctx.set_source_rgba(*_rgba_f(color_rgba))
    ctx.set_line_width(PAGE_LINE_THICKNESS)
    y = math.ceil(ry / step) * step
    x0 = math.ceil(rx / step) * step
    if pattern == "lines":
        while y < ry + rh:
            if y > ry + 0.5 or clip_rect:
                ctx.move_to(rx, y)
                ctx.line_to(rx + rw, y)
            y += step
        ctx.stroke()
    elif pattern == "grid":
        x = x0
        while x < rx + rw:
            if x > rx + 0.5 or clip_rect:
                ctx.move_to(x, ry)
                ctx.line_to(x, ry + rh)
            x += step
        while y < ry + rh:
            if y > ry + 0.5 or clip_rect:
                ctx.move_to(rx, y)
                ctx.line_to(rx + rw, y)
            y += step
        ctx.stroke()
    elif pattern == "dots":
        while y < ry + rh:
            if y > ry + 0.5 or clip_rect:
                x = x0
                while x < rx + rw:
                    if x > rx + 0.5 or clip_rect:
                        ctx.new_sub_path()
                        ctx.arc(x, y, PAGE_DOT_RADIUS, 0, math.tau)
                    x += step
            y += step
        ctx.fill()
    ctx.restore()


def _draw_xtemplate_node(ctx: Any, node: dict[str, Any], env: dict[str, Any]) -> None:
    if not isinstance(node, dict):
        return
    if "when" in node and not eval_template_expr(node["when"], env):
        return
    kind = str(node.get("type") or node.get("kind") or "").lower()
    if kind in ("repeat", "for") or "repeat" in node:
        rep = node.get("repeat") if isinstance(node.get("repeat"), dict) else node
        vname = str(rep.get("var") or rep.get("as") or "i")
        start = int(round(eval_template_expr(rep.get("from", rep.get("start", 0)), env)))
        if "count" in rep:
            count = int(round(eval_template_expr(rep["count"], env)))
            end = start + count
        else:
            end = int(round(eval_template_expr(rep.get("to", rep.get("end", 0)), env)))
            count = None
        step = max(0.01, eval_template_expr(rep.get("step", 1), env))
        children = node.get("items") or node.get("children") or ([node["draw"]] if "draw" in node else [])
        guard = 0
        v = float(start)
        while (guard < count if count is not None else v < end) and guard < 1500:
            sub_env = dict(env)
            sub_env[vname] = v
            for ch in children:
                _draw_xtemplate_node(ctx, ch, sub_env)
            v += step
            guard += 1
        return

    def val(k: str, default: float = 0.0) -> float:
        return eval_template_expr(node.get(k, default), env)

    colors_map = env.get("_colors") or {}

    def col(raw: Any, fallback: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        if isinstance(raw, str):
            key = raw[1:] if raw.startswith("$") else raw
            if key in colors_map:
                return parse_color_rgba(colors_map[key], fallback)
        return parse_color_rgba(raw, fallback) if raw else fallback

    stroke_c = col(node.get("stroke") or node.get("color") or node.get("stroke_color"), env["_stroke_default"])
    fill_raw = node.get("fill") or node.get("fill_color")
    fill_c = col(fill_raw, (0, 0, 0, 0)) if fill_raw else None
    lw = max(0.5, eval_template_expr(node.get("width", node.get("stroke_width", node.get("thickness", 1.4))), env))

    ctx.save()
    ctx.set_line_width(lw)
    if isinstance(node.get("dash"), list) and node["dash"]:
        ctx.set_dash([max(1.0, eval_template_expr(d, env)) for d in node["dash"]])

    if kind == "line":
        x1 = eval_template_expr(node.get("x1", (node.get("from") or [0, 0])[0]), env)
        y1 = eval_template_expr(node.get("y1", (node.get("from") or [0, 0])[1]), env)
        x2 = eval_template_expr(node.get("x2", (node.get("to") or [env["w"], y1])[0]), env)
        y2 = eval_template_expr(node.get("y2", (node.get("to") or [env["w"], y1])[1]), env)
        ctx.set_source_rgba(*_rgba_f(stroke_c))
        ctx.move_to(x1, y1)
        ctx.line_to(x2, y2)
        ctx.stroke()
    elif kind in ("rect", "box"):
        x, y, w, h = val("x"), val("y"), val("w", val("width")), val("h", val("height"))
        ctx.rectangle(x, y, w, h)
        if fill_c:
            ctx.set_source_rgba(*_rgba_f(fill_c))
            ctx.fill_preserve()
        if node.get("stroke") != "none":
            ctx.set_source_rgba(*_rgba_f(stroke_c))
            ctx.stroke()
        else:
            ctx.new_path()
    elif kind in ("circle", "dot"):
        cx, cy, r = val("cx", val("x")), val("cy", val("y")), max(0.5, val("r", val("radius", 3)))
        ctx.arc(cx, cy, r, 0, math.tau)
        if fill_c or kind == "dot":
            ctx.set_source_rgba(*_rgba_f(fill_c or stroke_c))
            ctx.fill_preserve()
        if node.get("stroke") and node.get("stroke") != "none":
            ctx.set_source_rgba(*_rgba_f(stroke_c))
            ctx.stroke()
        else:
            ctx.new_path()
    elif kind == "hatch":
        x, y, w, h = val("x"), val("y"), val("w", env["w"]), val("h", env["h"])
        step = max(4.0, val("spacing", val("step", 16.0)))
        deg = val("angle", 45.0)
        ctx.rectangle(x, y, w, h)
        ctx.clip()
        diag = math.hypot(w, h)
        ctx.translate(x + w * 0.5, y + h * 0.5)
        ctx.rotate(math.radians(deg))
        ctx.set_source_rgba(*_rgba_f(stroke_c))
        xx = -diag
        while xx <= diag:
            ctx.move_to(xx, -diag)
            ctx.line_to(xx, diag)
            xx += step
        ctx.stroke()
    elif kind == "text":
        x, y = val("x"), val("y")
        sz = max(8.0, val("size", val("font_size", 14.0)))
        ctx.set_source_rgba(*_rgba_f(col(node.get("color") or node.get("fill") or node.get("stroke"), env["_stroke_default"])))
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if node.get("bold") else cairo.FONT_WEIGHT_NORMAL)
        ctx.set_font_size(sz)
        ctx.move_to(x, y)
        ctx.show_text(str(node.get("text") or ""))
    ctx.restore()


def _draw_xtemplate_layers(ctx: Any, tpl: dict[str, Any], w: float, h: float, dpi: float, rs: dict[str, Any]) -> bool:
    if not isinstance(tpl, dict):
        return False
    env: dict[str, Any] = {
        "w": w,
        "h": h,
        "width": w,
        "height": h,
        "dpi": dpi,
        "mm": dpi / 25.4,
        "pt": dpi / 72.0,
        "spacing": rs["spacing"],
        "_colors": dict(
            {
                "line": rs["pattern_color"],
                "accent": rs["accent_color"],
                "fg": (26, 23, 38, 255),
                "bg": (255, 255, 255, 255),
            },
            **(tpl.get("colors") or {}),
        ),
        "_stroke_default": rs["pattern_color"],
    }
    env.update(tpl.get("defaults") or tpl.get("vars") or {})
    env.update(rs.get("template_vars") or {})

    nodes: list[dict[str, Any]] = []
    if isinstance(tpl.get("layers"), list):
        for layer in tpl["layers"]:
            if not isinstance(layer, dict) or layer.get("visible") is False:
                continue
            for key in ("items", "elements", "draw"):
                if isinstance(layer.get(key), list):
                    nodes.extend(layer[key])
                    break
            else:
                if layer.get("type") or layer.get("kind"):
                    nodes.append(layer)
    else:
        for key in ("items", "elements", "draw"):
            if isinstance(tpl.get(key), list):
                nodes.extend(tpl[key])
                break
    if not nodes:
        return False
    for node in nodes:
        _draw_xtemplate_node(ctx, node, env)
    return True


def _fill_disk_ribbon_cairo(
    ctx: Any,
    geo: dict[str, Any],
    rgba: tuple[float, float, float, float],
    width_scale: float = 1.0,
    square_caps: bool = False,
) -> None:
    xs, ys, widths, n = geo["xs"], geo["ys"], geo["widths"], geo["n"]
    ctx.set_source_rgba(*rgba)
    if n == 1:
        r = max(0.4, widths[0] * 0.5 * width_scale)
        ctx.arc(xs[0], ys[0], r, 0, math.tau)
        ctx.fill()
        return

    ctx.new_path()
    for i in range(n - 1):
        x0, y0, x1, y1 = xs[i], ys[i], xs[i + 1], ys[i + 1]
        r0 = max(0.3, widths[i] * 0.5 * width_scale)
        r1 = max(0.3, widths[i + 1] * 0.5 * width_scale)
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy)
        if ln < 1e-4:
            ctx.new_sub_path()
            ctx.arc(x0, y0, r0, 0, math.tau)
            continue
        nx, ny = -dy / ln, dx / ln
        # CW winding (+1 in screen coords x-right, y-down) to match ctx.arc(..., 0, math.tau)
        # so overlapping quads and swept discs never cancel to 0 under Cairo's nonzero fill rule.
        ctx.move_to(x0 + nx * r0, y0 + ny * r0)
        ctx.line_to(x0 - nx * r0, y0 - ny * r0)
        ctx.line_to(x1 - nx * r1, y1 - ny * r1)
        ctx.line_to(x1 + nx * r1, y1 + ny * r1)
        ctx.close_path()
        if not square_caps:
            ctx.new_sub_path()
            ctx.arc(x0, y0, r0, 0, math.tau)
            if i == n - 2:
                ctx.new_sub_path()
                ctx.arc(x1, y1, r1, 0, math.tau)
    ctx.fill()


def _draw_stroke_cairo(ctx: Any, s: dict[str, Any], paper_mode: str = "light", adapt_ink: bool = False) -> None:
    geo = build_stroke_geometry(s)
    if geo is None:
        return
    cfg = s.get("config") or {}
    is_hl = geo["is_hl"]
    raw_c = parse_color_rgba(cfg.get("rgba"), (26, 23, 38, 255))
    base_alpha = float(cfg.get("highlighter_alpha", 0.35)) if is_hl else float(cfg.get("opacity", raw_c[3] / 255.0))
    col = adapt_ink_rgba(raw_c, paper_mode) if (adapt_ink and not is_hl) else raw_c
    opaque = (col[0] / 255.0, col[1] / 255.0, col[2] / 255.0, 1.0)

    if cfg.get("neon"):
        strength = clamp(float(cfg.get("neon_strength", 0.6)), 0.1, 1.5)
        ctx.save()
        for scale, a in ((2.8 + strength * 1.4, 0.14 * strength), (1.9 + strength * 0.6, 0.28 * strength), (1.25, 0.58)):
            ctx.push_group()
            _fill_disk_ribbon_cairo(ctx, geo, opaque, scale, False)
            ctx.pop_group_to_source()
            ctx.set_operator(cairo.OPERATOR_OVER if paper_mode == "light" else cairo.OPERATOR_SCREEN)
            ctx.paint_with_alpha(clamp(a, 0.02, 1.0))
        _fill_disk_ribbon_cairo(ctx, geo, (1.0, 1.0, 1.0, 0.92), 0.42, False)
        ctx.restore()
        return

    if is_hl:
        ctx.save()
        ctx.push_group()
        _fill_disk_ribbon_cairo(ctx, geo, opaque, 1.0, True)
        ctx.pop_group_to_source()
        ctx.set_operator(cairo.OPERATOR_SCREEN if cfg.get("highlighter_inverse") else cairo.OPERATOR_MULTIPLY)
        ctx.paint_with_alpha(clamp(base_alpha, 0.02, 1.0))
        ctx.restore()
    elif base_alpha < 0.99:
        ctx.save()
        ctx.push_group()
        _fill_disk_ribbon_cairo(ctx, geo, opaque, 1.0, False)
        ctx.pop_group_to_source()
        ctx.set_operator(cairo.OPERATOR_OVER)
        ctx.paint_with_alpha(clamp(base_alpha, 0.02, 1.0))
        ctx.restore()
    else:
        _fill_disk_ribbon_cairo(ctx, geo, opaque, 1.0, False)


def _draw_tape_cairo(ctx: Any, t: dict[str, Any]) -> None:
    pts = t.get("points") or []
    if len(pts) < 2:
        return
    w = float(t.get("width") or 32.0)
    base_c = parse_color_rgba(t.get("rgba"), (255, 196, 120, 255))
    print_c = tape_print_color(base_c)
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    mode = t.get("mode") or "straight"
    bx = min(xs) if mode == "rectangle" else min(xs) - w * 0.5
    by = min(ys) if mode == "rectangle" else min(ys) - w * 0.5
    bw = max(4.0, (max(xs) - min(xs)) if mode == "rectangle" else (max(xs) - min(xs) + w))
    bh = max(4.0, (max(ys) - min(ys)) if mode == "rectangle" else (max(ys) - min(ys) + w))

    ctx.save()
    ctx.set_source_rgba(*_rgba_f(base_c))
    if mode == "rectangle":
        ctx.rectangle(bx, by, bw, bh)
        ctx.fill_preserve()
        ctx.clip()
    else:
        ctx.set_line_width(w)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.move_to(xs[0], ys[0])
        for i in range(1, len(xs)):
            ctx.line_to(xs[i], ys[i])
        ctx.stroke()
        ctx.rectangle(bx, by, bw, bh)
        ctx.clip()

    pat = t.get("pattern") or "solid"
    ctx.set_source_rgba(*_rgba_f(print_c, 0.9))
    if pat == "stripes":
        ctx.set_line_width(TAPE_STRIPE_BAND)
        d = -bh
        while d < bw + bh:
            ctx.move_to(bx + d, by + bh)
            ctx.line_to(bx + d + bh, by)
            d += TAPE_STRIPE_PITCH
        ctx.stroke()
    elif pat == "dots":
        y = by + TAPE_DOT_PITCH * 0.5
        while y < by + bh:
            x = bx + TAPE_DOT_PITCH * 0.5
            while x < bx + bw:
                ctx.new_sub_path()
                ctx.arc(x, y, TAPE_DOT_RADIUS, 0, math.tau)
                x += TAPE_DOT_PITCH
            y += TAPE_DOT_PITCH
        ctx.fill()
    elif pat == "grid":
        ctx.set_line_width(TAPE_GRID_LINE)
        x = bx
        while x < bx + bw:
            ctx.move_to(x, by)
            ctx.line_to(x, by + bh)
            x += TAPE_GRID_PITCH
        y = by
        while y < by + bh:
            ctx.move_to(bx, y)
            ctx.line_to(bx + bw, y)
            y += TAPE_GRID_PITCH
        ctx.stroke()
    ctx.restore()


def _load_image_surface(helper: Any, abs_path: Path, asset: str) -> Any:
    try:
        data, mime = helper.read_bundle_asset(abs_path, asset)
        if mime == "image/svg+xml" and HAS_RSVG:
            proc = subprocess.run(["rsvg-convert", "-f", "png"], input=data, capture_output=True, timeout=10.0)
            if proc.returncode == 0:
                data = proc.stdout
        from PIL import Image

        im = Image.open(io.BytesIO(data)).convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        buf.seek(0)
        return cairo.ImageSurface.create_from_png(buf)
    except Exception:
        return None


def _draw_shape_cairo(ctx: Any, s: dict[str, Any], paper_mode: str = "light", adapt_ink: bool = False) -> None:
    raw_sc = s.get("stroke_rgba") or (0, 200, 120, 255)
    sc = adapt_ink_rgba(raw_sc, paper_mode) if adapt_ink else parse_color_rgba(raw_sc, (0, 200, 120, 255))
    fc = parse_color_rgba(s["fill_rgba"]) if s.get("fill_rgba") else None
    sw = max(0.6, float(s.get("stroke_width") or 3.0))
    start = s.get("start") or [0, 0]
    end = s.get("end") or [100, 100]
    rect = s.get("rect") or [
        min(float(start[0]), float(end[0])),
        min(float(start[1]), float(end[1])),
        abs(float(end[0]) - float(start[0])),
        abs(float(end[1]) - float(start[1])),
    ]
    rx, ry, rw, rh = [float(v) for v in rect]
    kind = str(s.get("geom") or s.get("flip_geom") or s.get("shape") or "rect").lower()

    ctx.save()
    ctx.set_line_width(sw)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    if s.get("dashed"):
        ctx.set_dash([float(s.get("dash_length") or 10), float(s.get("dash_gap") or 8)])

    cx, cy = rx + rw * 0.5, ry + rh * 0.5
    if s.get("angle") or s.get("flip"):
        ctx.translate(cx, cy)
        if s.get("angle"):
            ctx.rotate(float(s["angle"]))
        sx = -1.0 if s.get("flip") in ("h", "hv") else 1.0
        sy = -1.0 if s.get("flip") in ("v", "hv") else 1.0
        ctx.scale(sx, sy)
        ctx.translate(-cx, -cy)

    if s.get("connector"):
        c = s["connector"]
        fpt = (c.get("from") or {}).get("at") or start
        tpt = (c.get("to") or {}).get("at") or end
        pts = [fpt, *(c.get("waypoints") or []), tpt]
        ctx.move_to(float(pts[0][0]), float(pts[0][1]))
        for p in pts[1:]:
            ctx.line_to(float(p[0]), float(p[1]))
    elif kind in ("line", "arrow"):
        ctx.move_to(float(start[0]), float(start[1]))
        ctx.line_to(float(end[0]), float(end[1]))
    elif isinstance(s.get("points"), list) and len(s["points"]) >= 2:
        pts = s["points"]
        ctx.move_to(float(pts[0][0]), float(pts[0][1]))
        for p in pts[1:]:
            ctx.line_to(float(p[0]), float(p[1]))
        if kind not in ("polyline", "curve"):
            ctx.close_path()
    elif kind in ("circle", "ellipse", "oval"):
        ctx.save()
        ctx.translate(cx, cy)
        ctx.scale(max(0.5, abs(rw * 0.5)), max(0.5, abs(rh * 0.5)))
        ctx.arc(0, 0, 1.0, 0, math.tau)
        ctx.restore()
    elif kind == "triangle":
        ctx.move_to(cx, ry)
        ctx.line_to(rx + rw, ry + rh)
        ctx.line_to(rx, ry + rh)
        ctx.close_path()
    elif kind in ("diamond", "rhombus"):
        ctx.move_to(cx, ry)
        ctx.line_to(rx + rw, cy)
        ctx.line_to(cx, ry + rh)
        ctx.line_to(rx, cy)
        ctx.close_path()
    else:
        ctx.rectangle(rx, ry, rw, rh)

    if fc:
        ctx.set_source_rgba(*_rgba_f(fc))
        ctx.fill_preserve()
    if s.get("kind") != "fill":
        ctx.set_source_rgba(*_rgba_f(sc))
        ctx.stroke()
    else:
        ctx.new_path()
    ctx.restore()


def _draw_page_cairo(
    ctx: Any,
    helper: Any,
    abs_path: Path,
    sha256: str,
    doc: dict[str, Any],
    pg: dict[str, Any],
    page_idx: int,
    paper_mode: str = "light",
    include_tape: bool = False,
    adapt_ink: bool = False,
    pdf_preset: str = "original",
) -> None:
    w = float(pg.get("width") or 1240.0)
    h = float(pg.get("height") or 1754.0)
    dpi = float(doc.get("dpi") or 150.0)
    rs = _resolve_page_style(doc, pg)

    bg_c = rs["page_color"] or ((26, 25, 33, 255) if paper_mode == "dark" else (0, 0, 0, 255) if paper_mode == "oled" else (255, 255, 255, 255))
    ctx.set_source_rgba(*_rgba_f(bg_c))
    ctx.rectangle(0, 0, w, h)
    ctx.fill()

    tpl_key = rs["template_key"]
    tpl_obj = (doc.get("templates") or {}).get(tpl_key) if tpl_key else None
    drew_tpl = _draw_xtemplate_layers(ctx, tpl_obj, w, h, dpi, rs) if tpl_obj else False
    if not drew_tpl and rs["pattern"] != "none":
        _draw_ruling_clipped(ctx, w, h, rs["pattern"], rs["pattern_color"], rs["spacing"])

    # Margin-strip ruling on expanded PDF pages
    m = pg.get("margins") or {}
    ml, mt, mr, mb = float(m.get("left") or 0), float(m.get("top") or 0), float(m.get("right") or 0), float(m.get("bottom") or 0)
    mpat = m.get("pattern") or rs["pattern"]
    mcol = parse_color_rgba(m.get("pattern_color"), rs["pattern_color"])
    mstep = float(m.get("spacing") or rs["spacing"])
    if mpat and mpat != "none":
        if mt > 0:
            _draw_ruling_clipped(ctx, w, h, mpat, mcol, mstep, (0, 0, w, mt))
        if mb > 0:
            _draw_ruling_clipped(ctx, w, h, mpat, mcol, mstep, (0, h - mb, w, mb))
        if ml > 0:
            _draw_ruling_clipped(ctx, w, h, mpat, mcol, mstep, (0, mt, ml, h - mt - mb))
        if mr > 0:
            _draw_ruling_clipped(ctx, w, h, mpat, mcol, mstep, (w - mr, mt, mr, h - mt - mb))

    # PDF page raster background
    if pg.get("pdf_page") is not None:
        try:
            png = helper.render_pdf_page_png(abs_path, sha256, int(pg["pdf_page"]), dpi=int(dpi))
            from PIL import Image

            im = Image.open(io.BytesIO(png)).convert("RGBA")
            im = apply_pdf_filter_pil(im, pdf_filter_preset_matrix(pdf_preset))
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            buf.seek(0)
            surf = cairo.ImageSurface.create_from_png(buf)
            ctx.save()
            turn = int(pg.get("pdf_turn") or 0)
            if turn:
                ctx.translate(w * 0.5, h * 0.5)
                ctx.rotate(turn * math.pi * 0.5)
                dw, dh = (h, w) if turn % 2 == 1 else (w, h)
                ctx.translate(-dw * 0.5, -dh * 0.5)
                ctx.scale(dw / surf.get_width(), dh / surf.get_height())
            else:
                ctx.scale(w / surf.get_width(), h / surf.get_height())
            ctx.set_source_surface(surf, 0, 0)
            ctx.paint()
            ctx.restore()
        except Exception:
            pass

    for item in pg.get("items") or []:
        kind = item.get("kind")
        if kind == "stroke":
            _draw_stroke_cairo(ctx, item, paper_mode=paper_mode, adapt_ink=adapt_ink)
        elif kind in ("shape", "glyphs", "fill"):
            _draw_shape_cairo(ctx, item, paper_mode=paper_mode, adapt_ink=adapt_ink)
        elif kind == "tape" and include_tape:
            _draw_tape_cairo(ctx, item)
        elif kind == "image" and item.get("rect") and item.get("asset"):
            surf = _load_image_surface(helper, abs_path, str(item["asset"]))
            if surf is not None:
                rx, ry, rw, rh = [float(x) for x in item["rect"]]
                ctx.save()
                ctx.translate(rx + rw * 0.5, ry + rh * 0.5)
                rot = float(item.get("angle") or 0.0)
                orient = item.get("orientation")
                if orient:
                    ov = float(orient)
                    rot += math.radians(ov) if abs(ov) > 7 else (ov * math.pi * 0.5 if ov in (1, 2, 3) else ov)
                if rot:
                    ctx.rotate(rot)
                sx = -1.0 if item.get("flip") in ("h", "hv") else 1.0
                sy = -1.0 if item.get("flip") in ("v", "hv") else 1.0
                ctx.scale(sx * (rw / surf.get_width()), sy * (rh / surf.get_height()))
                ctx.set_source_surface(surf, -surf.get_width() * 0.5, -surf.get_height() * 0.5)
                ctx.paint()
                ctx.restore()
        elif kind == "text" and item.get("text"):
            pos = item.get("pos") or [0, 0]
            pt_sz = float(item.get("point_size") or 12.0) * (dpi / 72.0)
            c = adapt_ink_rgba(item.get("rgba"), paper_mode) if adapt_ink else parse_color_rgba(item.get("rgba"), (26, 23, 38, 255))
            ctx.save()
            ctx.set_source_rgba(*_rgba_f(c))
            ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            ctx.set_font_size(pt_sz)
            for li, line in enumerate(str(item["text"]).splitlines()):
                ctx.move_to(float(pos[0]), float(pos[1]) + pt_sz + li * pt_sz * 1.32)
                ctx.show_text(line)
            ctx.restore()


def _parse_page_selection(spec: str, total: int) -> list[int]:
    if not spec.strip():
        return list(range(total))
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_s, b_s = part.split("-", 1)
            a, b = max(1, int(a_s)), min(total, int(b_s))
            out.extend(range(a - 1, b))
        else:
            idx = int(part) - 1
            if 0 <= idx < total:
                out.append(idx)
    return sorted(set(out)) or list(range(total))


def export_document_bytes(
    helper: Any,
    abs_path: Path,
    rel_path: str,
    sha256: str,
    fmt: str = "pdf",
    pages_spec: str = "",
    include_tape: bool = False,
    adapt_ink: bool = False,
    paper_mode: str = "light",
    pdf_preset: str = "original",
) -> tuple[bytes, str]:
    """Export document as vector PDF or PNG (tape off, adapt_ink off by default)."""
    if not HAS_CAIRO:
        raise RuntimeError("pycairo is required for PDF/PNG export")
    doc = helper.load_document(abs_path, rel_path)
    pages = doc.get("pages") or []
    if not pages:
        pages = [{"width": 1240.0, "height": 1754.0, "items": doc.get("items") or []}]
    chosen = _parse_page_selection(pages_spec, len(pages))

    fmt_low = fmt.lower()
    if fmt_low == "png":
        p_idx = chosen[0]
        pg = pages[p_idx]
        w, h = int(round(float(pg.get("width") or 1240))), int(round(float(pg.get("height") or 1754)))
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, w), max(1, h))
        ctx = cairo.Context(surf)
        _draw_page_cairo(ctx, helper, abs_path, sha256, doc, pg, p_idx, paper_mode, include_tape, adapt_ink, pdf_preset)
        buf = io.BytesIO()
        surf.write_to_png(buf)
        return buf.getvalue(), "image/png"

    buf = io.BytesIO()
    dpi = float(doc.get("dpi") or 150.0)
    scale = 72.0 / dpi
    first_pg = pages[chosen[0]]
    surf = cairo.PDFSurface(buf, float(first_pg.get("width") or 1240) * scale, float(first_pg.get("height") or 1754) * scale)
    ctx = cairo.Context(surf)
    for p_idx in chosen:
        pg = pages[p_idx]
        pw, ph = float(pg.get("width") or 1240), float(pg.get("height") or 1754)
        surf.set_size(pw * scale, ph * scale)
        ctx.save()
        ctx.scale(scale, scale)
        _draw_page_cairo(ctx, helper, abs_path, sha256, doc, pg, p_idx, paper_mode, include_tape, adapt_ink, pdf_preset)
        ctx.restore()
        ctx.show_page()
    surf.finish()
    return buf.getvalue(), "application/pdf"


def render_document_thumbnail_png(
    helper: Any,
    abs_path: Path,
    rel_path: str,
    sha256: str,
    width: int = 300,
) -> bytes:
    """Render and cache a crisp page-0 PNG thumbnail in data_dir/render_cache/thumbnails/."""
    thumb_dir = getattr(helper, "thumb_cache_dir", helper.cache_dir / "thumbnails")
    thumb_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f"{sha256}:{width}:v2".encode("utf-8")).hexdigest()[:24]
    cached = thumb_dir / f"{key}.png"
    if cached.is_file() and cached.stat().st_size > 0:
        return cached.read_bytes()

    if HAS_CAIRO:
        doc = helper.load_document(abs_path, rel_path)
        pages = doc.get("pages") or [{"width": 1240.0, "height": 1754.0, "items": doc.get("items") or []}]
        pg = pages[0]
        pw, ph = float(pg.get("width") or 1240.0), float(pg.get("height") or 1754.0)
        sc = float(width) / max(1.0, pw)
        th = max(64, int(round(ph * sc)))
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(width), th)
        ctx = cairo.Context(surf)
        ctx.scale(sc, sc)
        _draw_page_cairo(ctx, helper, abs_path, sha256, doc, pg, 0, paper_mode="light", include_tape=True, adapt_ink=False, pdf_preset="original")
        buf = io.BytesIO()
        surf.write_to_png(buf)
        png = buf.getvalue()
    elif abs_path.suffix.lower() == ".pdf":
        raw = helper.render_pdf_page_png(abs_path, sha256, 0, dpi=72)
        from PIL import Image

        im = Image.open(io.BytesIO(raw))
        im.thumbnail((width, width * 2))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        png = buf.getvalue()
    else:
        raise FileNotFoundError("no thumbnail renderer available")

    tmp = thumb_dir / f".tmp-{key}.png"
    tmp.write_bytes(png)
    os.replace(tmp, cached)
    return png
