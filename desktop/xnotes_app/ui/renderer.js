/* XNotes Vector & Page Canvas Renderer (supports .xnote, .xcanvas, .pdf) */

(function () {
  "use strict";

  function rgbaStr(c, alphaOverride) {
    if (!c) return "rgba(0,0,0,1)";
    const a = alphaOverride !== undefined ? alphaOverride : (c.a !== undefined ? c.a : 255) / 255;
    return `rgba(${c.r || 0},${c.g || 0},${c.b || 0},${a})`;
  }

  function effectivePaperMode(paperTheme, appTheme) {
    if (!paperTheme || paperTheme === "auto") {
      return appTheme === "light" ? "light" : "dark";
    }
    return paperTheme;
  }

  function luminance(c) {
    return (0.299 * (c.r || 0) + 0.587 * (c.g || 0) + 0.114 * (c.b || 0)) / 255;
  }

  function adaptInkRgba(c, paperMode) {
    if (!c) return null;
    if (paperMode === "original") return c;
    const lum = luminance(c);
    // On dark/oled paper, lift near-black ink (e.g. #141414 / #1A1726) so it reads like InkPalette.dark
    if ((paperMode === "dark" || paperMode === "oled") && lum < 0.18) {
      return {
        r: Math.min(255, 242 - Math.round((c.r || 0) * 0.6)),
        g: Math.min(255, 238 - Math.round((c.g || 0) * 0.6)),
        b: Math.min(255, 230 - Math.round((c.b || 0) * 0.6)),
        a: c.a !== undefined ? c.a : 255,
      };
    }
    // On light paper, darken near-white ink (e.g. #F2EEE6 / #ECECEC drawn on dark Android theme)
    if (paperMode === "light" && lum > 0.85) {
      return {
        r: Math.max(0, 26 + Math.round((255 - (c.r || 255)) * 0.5)),
        g: Math.max(0, 23 + Math.round((255 - (c.g || 255)) * 0.5)),
        b: Math.max(0, 38 + Math.round((255 - (c.b || 255)) * 0.5)),
        a: c.a !== undefined ? c.a : 255,
      };
    }
    return c;
  }

  function resolveColor(c, paperMode, autoColor, adaptStroke = false) {
    if (!c) {
      return paperMode === "dark" || paperMode === "oled" ? "rgba(242,238,230,1)" : "rgba(26,23,38,1)";
    }
    if (adaptStroke || autoColor) {
      return rgbaStr(adaptInkRgba(c, paperMode));
    }
    return rgbaStr(c);
  }

  function paperColors(doc, page, paperTheme, appTheme) {
    const mode = effectivePaperMode(paperTheme, appTheme);
    const pStyle = (page && page.style) || {};
    const dStyle = (doc && doc.style) || {};
    const customBg = pStyle.page_color || dStyle.page_color;
    let bg = "#ffffff";
    let fg = "#1a1726";
    let gridDefault = "rgba(150,150,150,0.45)";

    if (mode === "dark") {
      bg = customBg && paperTheme === "auto" ? rgbaStr(customBg) : "#1c1e26";
      fg = "#e5e9f2";
      gridDefault = "rgba(180,190,210,0.22)";
    } else if (mode === "oled") {
      bg = "#000000";
      fg = "#eaeef7";
      gridDefault = "rgba(170,180,200,0.20)";
    } else if (customBg) {
      bg = rgbaStr(customBg);
    }

    const template = pStyle.template || dStyle.template || "none";
    const patternColor = pStyle.pattern_color || dStyle.pattern_color;
    const spacing = pStyle.spacing || dStyle.spacing || 64;
    return {
      mode,
      bg,
      fg,
      template,
      patternColor: patternColor ? rgbaStr(patternColor) : gridDefault,
      spacing,
    };
  }

  function drawRuling(ctx, w, h, template, colorStr, spacing) {
    if (!template || template === "none") return;
    const step = Math.max(16, Math.min(200, Number(spacing) || 64));
    ctx.save();
    ctx.fillStyle = colorStr;
    ctx.strokeStyle = colorStr;
    ctx.lineWidth = 1.4;

    if (template === "lines") {
      ctx.beginPath();
      for (let y = step; y < h; y += step) {
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
      }
      ctx.stroke();
    } else if (template === "grid") {
      ctx.beginPath();
      for (let x = step; x < w; x += step) {
        ctx.moveTo(x, 0);
        ctx.lineTo(x, h);
      }
      for (let y = step; y < h; y += step) {
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
      }
      ctx.stroke();
    } else if (template === "dots") {
      for (let y = step; y < h; y += step) {
        for (let x = step; x < w; x += step) {
          ctx.beginPath();
          ctx.arc(x, y, 2.0, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
    ctx.restore();
  }

  function drawInfiniteRuling(ctx, viewX, viewY, viewW, viewH, zoom, bgObj, paperMode) {
    const pattern = (bgObj && bgObj.pattern) || "grid";
    if (pattern === "none") return;
    const step = Math.max(16, Math.min(200, Number((bgObj && bgObj.spacing) || 64)));
    let colorStr = "rgba(150,150,150,0.28)";
    if (bgObj && bgObj.pattern_color) {
      colorStr = rgbaStr(bgObj.pattern_color);
    } else if (paperMode === "dark" || paperMode === "oled") {
      colorStr = "rgba(180,190,210,0.20)";
    }

    const startX = Math.floor(viewX / step) * step;
    const startY = Math.floor(viewY / step) * step;
    const endX = viewX + viewW;
    const endY = viewY + viewH;

    ctx.save();
    ctx.strokeStyle = colorStr;
    ctx.fillStyle = colorStr;
    ctx.lineWidth = 1.2 / Math.max(0.25, zoom);

    if (pattern === "lines") {
      ctx.beginPath();
      for (let y = startY; y <= endY; y += step) {
        ctx.moveTo(viewX, y);
        ctx.lineTo(endX, y);
      }
      ctx.stroke();
    } else if (pattern === "grid") {
      ctx.beginPath();
      for (let x = startX; x <= endX; x += step) {
        ctx.moveTo(x, viewY);
        ctx.lineTo(x, endY);
      }
      for (let y = startY; y <= endY; y += step) {
        ctx.moveTo(viewX, y);
        ctx.lineTo(endX, y);
      }
      ctx.stroke();
    } else if (pattern === "dots") {
      const r = 2.0 / Math.max(0.4, Math.min(1.5, zoom));
      for (let y = startY; y <= endY; y += step) {
        for (let x = startX; x <= endX; x += step) {
          ctx.beginPath();
          ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
    ctx.restore();
  }

  function strokeWidthAt(cfg, p, prev, cur, next, idx, total) {
    let w = Number(cfg.base_width || 3.0);
    if (cfg.pressure_enabled !== false && p !== undefined && p !== null) {
      const minF = Number(cfg.pressure_min_factor !== undefined ? cfg.pressure_min_factor : 0.35);
      const clamped = Math.max(0, Math.min(1, Number(p)));
      // Logistic-like S curve matching StrokeEngine.PRESSURE_CURVE_K feel
      const k = 8.0;
      const sig = 1 / (1 + Math.exp(-k * (clamped - 0.5)));
      const s0 = 1 / (1 + Math.exp(k * 0.5));
      const s1 = 1 / (1 + Math.exp(-k * 0.5));
      const eased = (sig - s0) / (s1 - s0);
      w *= minF + (1 - minF) * eased;
    }
    if (cfg.direction_strength && prev && next) {
      const dx = next[0] - prev[0];
      const dy = next[1] - prev[1];
      const len = Math.hypot(dx, dy);
      if (len > 1e-4) {
        const dirY = Math.abs(dy / len);
        const factor = Math.max(0.1, 1 - Number(cfg.direction_strength) * (1 - dirY));
        w *= factor;
      }
    }
    if (cfg.taper_enabled && total > 4) {
      const minTip = Number(cfg.taper_min_factor !== undefined ? cfg.taper_min_factor : 0.15);
      const edge = Math.min(6, Math.floor(total / 3));
      if (idx < edge) {
        w *= minTip + (1 - minTip) * (idx / edge);
      } else if (total - 1 - idx < edge) {
        w *= minTip + (1 - minTip) * ((total - 1 - idx) / edge);
      }
    }
    return Math.max(0.6, w);
  }

  function drawStroke(ctx, s, paperMode) {
    const samples = s.samples || [];
    if (samples.length === 0) return;
    const cfg = s.config || {};
    const tool = s.tool || "pen";
    const isHl = tool === "highlighter";
    const baseAlpha = isHl
      ? Number(cfg.highlighter_alpha !== undefined ? cfg.highlighter_alpha : 0.35)
      : cfg.opacity !== undefined
      ? Number(cfg.opacity)
      : ((cfg.rgba && cfg.rgba.a !== undefined ? cfg.rgba.a : 255) / 255);

    const color = resolveColor(cfg.rgba, paperMode, false, !isHl);
    ctx.save();
    ctx.lineCap = isHl ? "square" : "round";
    ctx.lineJoin = "round";
    ctx.globalAlpha = Math.max(0.03, Math.min(1, baseAlpha));

    if (tool === "dashed" && cfg.dash_length) {
      ctx.setLineDash([Number(cfg.dash_length || 12), Number(cfg.dash_gap || 8)]);
    }

    if (cfg.neon) {
      const strength = Number(cfg.neon_strength !== undefined ? cfg.neon_strength : 0.6);
      ctx.shadowColor = rgbaStr(cfg.rgba, 0.95);
      ctx.shadowBlur = (cfg.base_width || 3) * (2.5 + strength * 4.0);
    }

    if (samples.length === 1) {
      const pt = samples[0];
      const r = strokeWidthAt(cfg, pt[2], null, pt, null, 0, 1) / 2;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(pt[0], pt[1], r, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      return;
    }

    // Fast path when uniform width or dashed/highlighter
    const uniform = isHl || tool === "dashed" || (cfg.pressure_enabled === false && !cfg.direction_strength && !cfg.taper_enabled);
    if (uniform) {
      ctx.strokeStyle = color;
      ctx.lineWidth = Number(cfg.base_width || 3);
      ctx.beginPath();
      ctx.moveTo(samples[0][0], samples[0][1]);
      for (let i = 1; i < samples.length - 1; i++) {
        const mx = (samples[i][0] + samples[i + 1][0]) * 0.5;
        const my = (samples[i][1] + samples[i + 1][1]) * 0.5;
        ctx.quadraticCurveTo(samples[i][0], samples[i][1], mx, my);
      }
      const last = samples[samples.length - 1];
      ctx.lineTo(last[0], last[1]);
      ctx.stroke();
    } else {
      ctx.strokeStyle = color;
      for (let i = 0; i < samples.length - 1; i++) {
        const a = samples[i];
        const b = samples[i + 1];
        const prev = i > 0 ? samples[i - 1] : null;
        const next = i + 2 < samples.length ? samples[i + 2] : null;
        const w = strokeWidthAt(cfg, (a[2] + b[2]) * 0.5, prev, a, next, i, samples.length);
        ctx.lineWidth = w;
        ctx.beginPath();
        ctx.moveTo(a[0], a[1]);
        ctx.lineTo(b[0], b[1]);
        ctx.stroke();
      }
    }

    // Neon white-hot core
    if (cfg.neon) {
      ctx.shadowBlur = 0;
      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.lineWidth = Math.max(1.0, Number(cfg.base_width || 3) * 0.38);
      ctx.beginPath();
      ctx.moveTo(samples[0][0], samples[0][1]);
      for (let i = 1; i < samples.length; i++) ctx.lineTo(samples[i][0], samples[i][1]);
      ctx.stroke();
    }

    ctx.restore();
  }

  function drawArrowHead(ctx, tipX, tipY, fromX, fromY, headKind, strokeWidth, color) {
    if (!headKind || headKind === "none") return;
    const angle = Math.atan2(tipY - fromY, tipX - fromX);
    const size = Math.max(10, strokeWidth * 3.6);
    ctx.save();
    ctx.translate(tipX, tipY);
    ctx.rotate(angle);
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = strokeWidth;
    if (headKind === "dot" || headKind === "circle") {
      ctx.beginPath();
      ctx.arc(0, 0, size * 0.35, 0, Math.PI * 2);
      ctx.fill();
    } else if (headKind === "filled" || headKind === "triangle") {
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(-size, -size * 0.45);
      ctx.lineTo(-size, size * 0.45);
      ctx.closePath();
      ctx.fill();
    } else {
      ctx.beginPath();
      ctx.moveTo(-size, -size * 0.45);
      ctx.lineTo(0, 0);
      ctx.lineTo(-size, size * 0.45);
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawShape(ctx, s, paperMode) {
    ctx.save();
    const strokeColor = resolveColor(s.stroke_rgba || { r: 0, g: 200, b: 120, a: 255 }, paperMode, false, true);
    const fillColor = s.fill_rgba ? rgbaStr(s.fill_rgba) : null;
    const sw = Number(s.stroke_width || 3);
    ctx.strokeStyle = strokeColor;
    ctx.lineWidth = sw;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";

    if (s.dashed) ctx.setLineDash([Number(s.dash_length || 10), Number(s.dash_gap || 8)]);
    if (s.neon) {
      ctx.shadowColor = strokeColor;
      ctx.shadowBlur = sw * (2.5 + Number(s.neon_strength || 0.6) * 4);
    }

    // Connector item
    if (s.connector) {
      const c = s.connector;
      const fromPt = (c.from && c.from.at) || s.start || [0, 0];
      const toPt = (c.to && c.to.at) || s.end || [0, 0];
      let pts = [];
      if (c.routing === "orthogonal" && c.coords && c.coords.length > 0) {
        pts = [fromPt];
        let horiz = c.axis !== "v";
        let cx = fromPt[0];
        let cy = fromPt[1];
        for (const v of c.coords) {
          if (horiz) {
            pts.push([v, cy]);
            cx = v;
          } else {
            pts.push([cx, v]);
            cy = v;
          }
          horiz = !horiz;
        }
        pts.push(toPt);
      } else {
        pts = [fromPt, ...(c.waypoints || []), toPt];
      }
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
      ctx.stroke();
      if (pts.length >= 2) {
        drawArrowHead(ctx, pts[0][0], pts[0][1], pts[1][0], pts[1][1], s.head_start, sw, strokeColor);
        const last = pts[pts.length - 1];
        const prev = pts[pts.length - 2];
        drawArrowHead(ctx, last[0], last[1], prev[0], prev[1], s.head_end, sw, strokeColor);
      }
      ctx.restore();
      return;
    }

    const kind = s.geom || s.flip_geom || s.shape || "rect";
    const start = s.start || [0, 0];
    const end = s.end || [100, 100];
    const rect = s.rect || [
      Math.min(start[0], end[0]),
      Math.min(start[1], end[1]),
      Math.abs(end[0] - start[0]),
      Math.abs(end[1] - start[1]),
    ];
    const [rx, ry, rw, rh] = rect;

    if (s.angle) {
      const cx = rx + rw / 2;
      const cy = ry + rh / 2;
      ctx.translate(cx, cy);
      ctx.rotate(Number(s.angle));
      ctx.translate(-cx, -cy);
    }

    if (s.path && typeof Path2D !== "undefined") {
      ctx.save();
      ctx.translate(rx, ry);
      ctx.scale(rw || 1, rh || 1);
      const p2 = new Path2D(s.path);
      if (fillColor) {
        ctx.fillStyle = fillColor;
        ctx.fill(p2);
      }
      ctx.restore();
      if (s.kind !== "fill") {
        ctx.save();
        ctx.translate(rx, ry);
        ctx.scale(rw || 1, rh || 1);
        ctx.stroke(new Path2D(s.path));
        ctx.restore();
      }
    } else if (kind === "line" || kind === "arrow") {
      ctx.beginPath();
      ctx.moveTo(start[0], start[1]);
      ctx.lineTo(end[0], end[1]);
      ctx.stroke();
      drawArrowHead(ctx, start[0], start[1], end[0], end[1], s.head_start, sw, strokeColor);
      drawArrowHead(
        ctx,
        end[0],
        end[1],
        start[0],
        start[1],
        s.head_end || (kind === "arrow" ? "chevron" : "none"),
        sw,
        strokeColor
      );
    } else if (s.points && s.points.length >= 2) {
      ctx.beginPath();
      ctx.moveTo(s.points[0][0], s.points[0][1]);
      for (let i = 1; i < s.points.length; i++) ctx.lineTo(s.points[i][0], s.points[i][1]);
      if (kind !== "polyline" && kind !== "curve") ctx.closePath();
      if (fillColor && kind !== "polyline" && kind !== "curve") {
        ctx.fillStyle = fillColor;
        ctx.fill();
      }
      ctx.stroke();
    } else if (kind === "circle" || kind === "ellipse" || kind === "oval") {
      ctx.beginPath();
      ctx.ellipse(rx + rw / 2, ry + rh / 2, Math.abs(rw / 2), Math.abs(rh / 2), 0, 0, Math.PI * 2);
      if (fillColor) {
        ctx.fillStyle = fillColor;
        ctx.fill();
      }
      ctx.stroke();
    } else if (kind === "triangle") {
      ctx.beginPath();
      ctx.moveTo(rx + rw / 2, ry);
      ctx.lineTo(rx + rw, ry + rh);
      ctx.lineTo(rx, ry + rh);
      ctx.closePath();
      if (fillColor) {
        ctx.fillStyle = fillColor;
        ctx.fill();
      }
      ctx.stroke();
    } else if (kind === "diamond" || kind === "rhombus") {
      ctx.beginPath();
      ctx.moveTo(rx + rw / 2, ry);
      ctx.lineTo(rx + rw, ry + rh / 2);
      ctx.lineTo(rx + rw / 2, ry + rh);
      ctx.lineTo(rx, ry + rh / 2);
      ctx.closePath();
      if (fillColor) {
        ctx.fillStyle = fillColor;
        ctx.fill();
      }
      ctx.stroke();
    } else if (kind === "star") {
      const spikes = Number(s.n || 5);
      const cx = rx + rw / 2;
      const cy = ry + rh / 2;
      const outerR = Math.min(rw, rh) / 2;
      const innerR = outerR * 0.42;
      ctx.beginPath();
      for (let i = 0; i < spikes * 2; i++) {
        const r = i % 2 === 0 ? outerR : innerR;
        const a = (i * Math.PI) / spikes - Math.PI / 2;
        const px = cx + Math.cos(a) * r;
        const py = cy + Math.sin(a) * r;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      if (fillColor) {
        ctx.fillStyle = fillColor;
        ctx.fill();
      }
      ctx.stroke();
    } else {
      // Rectangle / Rounded Rectangle fallback
      const rad = kind === "rounded_rect" ? Math.min(18, Math.min(rw, rh) * 0.18) : 0;
      ctx.beginPath();
      if (rad > 0 && ctx.roundRect) {
        ctx.roundRect(rx, ry, rw, rh, rad);
      } else {
        ctx.rect(rx, ry, rw, rh);
      }
      if (fillColor) {
        ctx.fillStyle = fillColor;
        ctx.fill();
      }
      ctx.stroke();
    }

    if (s.label && s.label.text) {
      const lbl = s.label;
      const fontSize = (Number(lbl.point_size || 12) * 150) / 72;
      ctx.font = `${fontSize}px Inter, system-ui, sans-serif`;
      ctx.fillStyle = resolveColor(lbl.rgba || s.stroke_rgba, paperMode, false, true);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(lbl.text, rx + rw / 2, ry + rh / 2, Math.max(40, rw - 8));
    }

    ctx.restore();
  }

  function drawTextItem(ctx, t, paperMode) {
    const pos = t.pos || [0, 0];
    const width = Number(t.width || 300);
    const ptSize = Number(t.point_size || 12);
    const pxSize = (ptSize * 150) / 72;
    const lineH = pxSize * 1.32;
    const face =
      t.font_face === "mono"
        ? "ui-monospace, monospace"
        : t.font_face === "serif"
        ? "Georgia, serif"
        : "Inter, system-ui, sans-serif";

    ctx.save();
    ctx.font = `${pxSize}px ${face}`;
    const rawLines = String(t.text || "").split("\n");
    const wrapped = [];
    for (const para of rawLines) {
      const words = para.split(" ");
      let line = "";
      for (const word of words) {
        const test = line ? `${line} ${word}` : word;
        if (ctx.measureText(test).width > width - 16 && line) {
          wrapped.push(line);
          line = word;
        } else {
          line = test;
        }
      }
      wrapped.push(line);
    }
    const boxH = Math.max(lineH + 14, wrapped.length * lineH + 14);
    if (t.box_fill || (t.box_border && t.box_border_width > 0)) {
      const rad = Number(t.box_corner || 6);
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(pos[0] - 8, pos[1] - 6, width + 16, boxH, rad);
      else ctx.rect(pos[0] - 8, pos[1] - 6, width + 16, boxH);
      if (t.box_fill) {
        ctx.fillStyle = rgbaStr(t.box_fill);
        ctx.fill();
      }
      if (t.box_border && t.box_border_width > 0) {
        ctx.strokeStyle = rgbaStr(t.box_border);
        ctx.lineWidth = Number(t.box_border_width);
        ctx.stroke();
      }
    }

    ctx.fillStyle = resolveColor(t.rgba, paperMode, Boolean(t.auto_color), true);
    ctx.textBaseline = "top";
    wrapped.forEach((line, idx) => {
      ctx.fillText(line, pos[0], pos[1] + idx * lineH);
    });
    ctx.restore();
  }

  function drawTape(ctx, t) {
    const pts = t.points || [];
    if (pts.length < 2) return;
    const w = Number(t.width || 32);
    const peeled = Boolean(t._peeled);
    ctx.save();
    ctx.lineCap = t.mode === "rectangle" ? "butt" : "round";
    ctx.lineJoin = "round";

    if (peeled) {
      ctx.strokeStyle = rgbaStr(t.rgba, 0.55);
      ctx.lineWidth = 2;
      ctx.setLineDash([7, 5]);
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
      ctx.stroke();
    } else {
      ctx.strokeStyle = rgbaStr(t.rgba);
      ctx.lineWidth = w;
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
      ctx.stroke();

      if (t.pattern && t.pattern !== "solid") {
        ctx.strokeStyle = "rgba(255,255,255,0.28)";
        ctx.lineWidth = 2;
        ctx.setLineDash(t.pattern === "dots" ? [2, 8] : [6, 6]);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  function drawImageItem(ctx, item, imageCache, onLoaded) {
    const r = item.rect;
    if (!r) return;
    const imgObj = imageCache.get(item.asset);
    if (!imgObj) {
      if (onLoaded) onLoaded(item.asset);
      ctx.save();
      ctx.strokeStyle = "rgba(128,128,128,0.4)";
      ctx.strokeRect(r[0], r[1], r[2], r[3]);
      ctx.restore();
      return;
    }
    if (!imgObj.complete || imgObj.naturalWidth === 0) return;

    ctx.save();
    const cx = r[0] + r[2] / 2;
    const cy = r[1] + r[3] / 2;
    ctx.translate(cx, cy);
    if (item.angle) ctx.rotate(Number(item.angle));
    const sx = item.flip === "h" || item.flip === "hv" ? -1 : 1;
    const sy = item.flip === "v" || item.flip === "hv" ? -1 : 1;
    ctx.scale(sx, sy);

    if (item.part) {
      const [px, py, pw, ph] = item.part;
      ctx.drawImage(
        imgObj,
        px * imgObj.naturalWidth,
        py * imgObj.naturalHeight,
        pw * imgObj.naturalWidth,
        ph * imgObj.naturalHeight,
        -r[2] / 2,
        -r[3] / 2,
        r[2],
        r[3]
      );
    } else {
      ctx.drawImage(imgObj, -r[2] / 2, -r[3] / 2, r[2], r[3]);
    }
    ctx.restore();
  }

  function drawMarkups(ctx, markups, dpi) {
    if (!markups || markups.length === 0) return;
    const scale = (dpi || 150) / 72.0;
    ctx.save();
    for (const m of markups) {
      ctx.fillStyle = m.color || "#ffff00";
      ctx.strokeStyle = m.color || "#ffff00";
      for (const q of m.quads || []) {
        const l = q.left * scale;
        const t = q.top * scale;
        const r = q.right * scale;
        const b = q.bottom * scale;
        if (m.type === "highlight") {
          ctx.globalAlpha = Math.max(0.15, Math.min(0.65, Number(m.intensity || 0.35)));
          ctx.fillRect(l, t, r - l, b - t);
        } else if (m.type === "underline") {
          ctx.globalAlpha = 0.9;
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(l, b);
          ctx.lineTo(r, b);
          ctx.stroke();
        } else if (m.type === "strikeout") {
          ctx.globalAlpha = 0.9;
          ctx.lineWidth = 2;
          const mid = (t + b) / 2;
          ctx.beginPath();
          ctx.moveTo(l, mid);
          ctx.lineTo(r, mid);
          ctx.stroke();
        }
      }
    }
    ctx.restore();
  }

  function renderPageItems(ctx, doc, page, items, opts) {
    const paperMode = effectivePaperMode(opts.paperTheme || "auto", opts.appTheme || "dark");
    for (const item of items || []) {
      switch (item.kind) {
        case "stroke":
          drawStroke(ctx, item, paperMode);
          break;
        case "shape":
        case "glyphs":
        case "fill":
          drawShape(ctx, item, paperMode);
          break;
        case "text":
          drawTextItem(ctx, item, paperMode);
          break;
        case "tape":
          drawTape(ctx, item);
          break;
        case "image":
          drawImageItem(ctx, item, opts.imageCache, opts.requestAsset);
          break;
        default:
          break;
      }
    }
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderFlowRuns(runs) {
    return (runs || [])
      .map((r) => {
        let html = escapeHtml(r.text || "");
        if (r.code) html = `<code>${html}</code>`;
        if (r.math) html = `<span class="math-inline">${html}</span>`;
        if (r.bold) html = `<strong>${html}</strong>`;
        if (r.italic) html = `<em>${html}</em>`;
        if (r.underline) html = `<u>${html}</u>`;
        if (r.strike) html = `<s>${html}</s>`;
        const styleParts = [];
        if (r.color) styleParts.push(`color:${r.color}`);
        if (r.highlight) styleParts.push(`background:${r.highlight};padding:0 2px;border-radius:3px`);
        if (styleParts.length) html = `<span style="${styleParts.join(";")}">${html}</span>`;
        if (r.link) html = `<a href="${escapeHtml(r.link)}" target="_blank">${html}</a>`;
        return html;
      })
      .join("");
  }

  function renderFlowHtml(flow) {
    if (!flow || !flow.blocks || flow.blocks.length === 0) return "";
    return flow.blocks
      .map((b) => {
        if (b.kind === "table") {
          const rowsHtml = (b.rows || [])
            .map((row, rIdx) => {
              const tag = b.has_header && rIdx === 0 ? "th" : "td";
              const cells = row
                .map((ps) => `<${tag}>${ps.map((p) => renderFlowRuns(p.runs)).join("<br>")}</${tag}>`)
                .join("");
              return `<tr>${cells}</tr>`;
            })
            .join("");
          return `<table>${rowsHtml}</table>`;
        }
        const inner = renderFlowRuns(b.runs) || "&nbsp;";
        if (b.heading > 0) {
          const lvl = Math.min(6, Math.max(1, b.heading));
          return `<h${lvl}>${inner}</h${lvl}>`;
        }
        if (b.code_lang !== null && b.code_lang !== undefined) {
          return `<pre><code>${inner}</code></pre>`;
        }
        if (b.quote || b.callout) {
          return `<blockquote>${inner}</blockquote>`;
        }
        if (b.list && b.list !== "none") {
          const prefix = b.list === "check" ? (b.checked ? "☑ " : "☐ ") : b.list === "number" ? "• " : "• ";
          return `<div style="margin-left:${16 + (b.indent || 0) * 18}px">${prefix}${inner}</div>`;
        }
        return `<p style="text-align:${b.align || "left"};margin-left:${(b.indent || 0) * 18}px">${inner}</p>`;
      })
      .join("");
  }

  window.XNotesRenderer = {
    effectivePaperMode,
    paperColors,
    drawRuling,
    drawInfiniteRuling,
    drawStroke,
    drawMarkups,
    renderPageItems,
    renderFlowHtml,
    rgbaStr,
  };
})();
