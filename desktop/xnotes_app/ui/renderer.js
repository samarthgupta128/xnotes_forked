/* XNotes Vector, Template, PDF Filter & Page Canvas Renderer
 * Supports .xnote, .xcanvas, .xtemplate, .pdf (including XnotesPdf).
 * Self-contained: zero external deps, zero dynamic code execution.
 */

(function () {
  "use strict";

  // --- Renderer Constants ---
  const PAGE_DEFAULT_SPACING = 64;
  const PAGE_MIN_SPACING = 16;
  const PAGE_MAX_SPACING = 200;
  const PAGE_DEFAULT_PATTERN_COLOR = { r: 150, g: 150, b: 150, a: 128 };
  const PAGE_DEFAULT_ACCENT_COLOR = { r: 214, g: 72, b: 72, a: 150 };
  const PAGE_LINE_THICKNESS = 1.5;
  const PAGE_DOT_RADIUS = 2.0;

  // Tape geometry
  const TAPE_CORNER = 4;
  const TAPE_STRIPE_PITCH = 14;
  const TAPE_STRIPE_BAND = 6;
  const TAPE_DOT_PITCH = 12;
  const TAPE_DOT_RADIUS = 2.2;
  const TAPE_GRID_PITCH = 12;
  const TAPE_GRID_LINE = 1.4;
  const TAPE_OUTLINE_WIDTH = 1.6;
  const TAPE_DASH_ON = 7;
  const TAPE_DASH_GAP = 5;

  // Audio pill geometry
  const AUDIO_PAD_LEFT = 0.1875;
  const AUDIO_DISC = 0.625;
  const AUDIO_DISC_GAP = 0.1875;
  const AUDIO_PAD_RIGHT = 0.34;
  const AUDIO_ROW_TOP = 0.17;
  const AUDIO_NAME_LINE = 0.235;
  const AUDIO_TIME_LINE = 0.215;
  const AUDIO_NAME_TIME_GAP = 0.12;
  const AUDIO_WAVE_Y = 0.665;
  const AUDIO_WAVE_H = 0.28;
  const AUDIO_BAR_W = 0.047;
  const AUDIO_BAR_GAP = 0.031;
  const AUDIO_BAR_MIN = 0.047;

  // Bookmark ribbon geometry
  const BM_RIBBON_W_DP = 14;
  const BM_RIBBON_H_DP = 22;
  const BM_RIBBON_INSET_DP = 16;
  const BM_RIBBON_NOTCH_DP = 5;

  // PdfColorFilter presets
  const PDF_FILTER_PRESETS = {
    original: { contrast: 100, invert: 0, brightness: 100, sepia: 0 },
    dark: { contrast: 100, invert: 95, brightness: 100, sepia: 0 },
    oled: { contrast: 110, invert: 100, brightness: 100, sepia: 0 },
    sepia: { contrast: 100, invert: 0, brightness: 96, sepia: 60 },
  };

  // --- Color Utilities ---
  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function parseColorObj(c, fallback) {
    if (!c) return fallback || { r: 0, g: 0, b: 0, a: 255 };
    if (typeof c === "string") {
      const s = c.trim();
      if (s.startsWith("#")) {
        const hex = s.slice(1);
        if (hex.length === 3) {
          return {
            r: parseInt(hex[0] + hex[0], 16) || 0,
            g: parseInt(hex[1] + hex[1], 16) || 0,
            b: parseInt(hex[2] + hex[2], 16) || 0,
            a: 255,
          };
        }
        if (hex.length === 6) {
          return {
            r: parseInt(hex.slice(0, 2), 16) || 0,
            g: parseInt(hex.slice(2, 4), 16) || 0,
            b: parseInt(hex.slice(4, 6), 16) || 0,
            a: 255,
          };
        }
        if (hex.length === 8) {
          // Support #RRGGBBAA
          return {
            r: parseInt(hex.slice(0, 2), 16) || 0,
            g: parseInt(hex.slice(2, 4), 16) || 0,
            b: parseInt(hex.slice(4, 6), 16) || 0,
            a: parseInt(hex.slice(6, 8), 16),
          };
        }
      }
      const m = s.match(/rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*([0-9.]+))?\s*\)/i);
      if (m) {
        return {
          r: Math.round(Number(m[1])),
          g: Math.round(Number(m[2])),
          b: Math.round(Number(m[3])),
          a: m[4] !== undefined ? Math.round(clamp(Number(m[4]), 0, 1) * 255) : 255,
        };
      }
      return fallback || { r: 0, g: 0, b: 0, a: 255 };
    }
    if (Array.isArray(c)) {
      return {
        r: c[0] !== undefined ? Math.round(c[0]) : 0,
        g: c[1] !== undefined ? Math.round(c[1]) : 0,
        b: c[2] !== undefined ? Math.round(c[2]) : 0,
        a: c[3] !== undefined ? Math.round(c[3]) : 255,
      };
    }
    return {
      r: c.r !== undefined ? Math.round(c.r) : 0,
      g: c.g !== undefined ? Math.round(c.g) : 0,
      b: c.b !== undefined ? Math.round(c.b) : 0,
      a: c.a !== undefined ? Math.round(c.a) : 255,
    };
  }

  function rgbaStr(c, alphaOverride) {
    if (!c) return "rgba(0,0,0,1)";
    const obj = parseColorObj(c);
    const a = alphaOverride !== undefined ? alphaOverride : (obj.a !== undefined ? obj.a : 255) / 255;
    return `rgba(${obj.r},${obj.g},${obj.b},${clamp(a, 0, 1)})`;
  }

  function mixColor(a, b, t) {
    const ca = parseColorObj(a);
    const cb = parseColorObj(b);
    const k = clamp(t, 0, 1);
    return {
      r: Math.round(ca.r + (cb.r - ca.r) * k),
      g: Math.round(ca.g + (cb.g - ca.g) * k),
      b: Math.round(ca.b + (cb.b - ca.b) * k),
      a: Math.round(ca.a + (cb.a - ca.a) * k),
    };
  }

  function luminance(c) {
    const obj = parseColorObj(c);
    return (0.299 * obj.r + 0.587 * obj.g + 0.114 * obj.b) / 255;
  }

  function tapePrintColor(c) {
    const obj = parseColorObj(c);
    const lum = luminance(obj);
    return lum > 0.3
      ? mixColor(obj, { r: 0, g: 0, b: 0, a: 255 }, 0.28)
      : mixColor(obj, { r: 255, g: 255, b: 255, a: 255 }, 0.32);
  }

  // AudioLook
  let _audioLook = buildAudioLook({
    primary: "#ffb1c5",
    onPrimary: "#56112a",
    primaryContainer: "#8a1541",
    onPrimaryContainer: "#ffd9e2",
    paper: "#15121c",
  });

  function buildAudioLook(p) {
    const primary = parseColorObj(p.primary || "#ffb1c5");
    const onPrimary = parseColorObj(p.onPrimary || "#56112a");
    const primaryContainer = parseColorObj(p.primaryContainer || "#8a1541");
    const onPrimaryContainer = parseColorObj(p.onPrimaryContainer || "#ffd9e2");
    const paper = parseColorObj(p.paper || "#15121c");
    const body = mixColor(primaryContainer, paper, 0.5);
    return {
      body: rgbaStr(body, 0.96),
      disc: rgbaStr(primary, 1),
      glyph: rgbaStr(onPrimary, 1),
      name: rgbaStr(onPrimaryContainer, 1),
      time: rgbaStr(mixColor(onPrimaryContainer, body, 0.25), 1),
      timeActive: rgbaStr(primary, 1),
      bar: rgbaStr(mixColor(primary, body, 0.6), 1),
      barPlayed: rgbaStr(primary, 1),
      barPending: rgbaStr(mixColor(primary, body, 0.8), 1),
      border: rgbaStr(mixColor(primary, body, 0.55), 0.55),
    };
  }

  function setAudioLook(palette) {
    if (palette) _audioLook = buildAudioLook(palette);
  }

  function getAudioLook() {
    return _audioLook;
  }

  function effectivePaperMode(paperTheme, appTheme) {
    if (!paperTheme || paperTheme === "auto") {
      return appTheme === "light" ? "light" : appTheme === "oled" ? "oled" : "dark";
    }
    return paperTheme;
  }

  function adaptInkRgba(c, paperMode) {
    if (!c) return null;
    const obj = parseColorObj(c);
    if (paperMode === "original") return obj;
    const lum = luminance(obj);
    if ((paperMode === "dark" || paperMode === "oled") && lum < 0.18) {
      return {
        r: Math.min(255, 242 - Math.round(obj.r * 0.6)),
        g: Math.min(255, 238 - Math.round(obj.g * 0.6)),
        b: Math.min(255, 230 - Math.round(obj.b * 0.6)),
        a: obj.a,
      };
    }
    if (paperMode === "light" && lum > 0.85) {
      return {
        r: Math.max(0, 26 + Math.round((255 - obj.r) * 0.5)),
        g: Math.max(0, 23 + Math.round((255 - obj.g) * 0.5)),
        b: Math.max(0, 38 + Math.round((255 - obj.b) * 0.5)),
        a: obj.a,
      };
    }
    return obj;
  }

  function resolveColor(c, paperMode, autoColor, adaptInk) {
    if (!c) {
      return paperMode === "dark" || paperMode === "oled"
        ? "rgba(242,238,230,1)"
        : "rgba(26,23,38,1)";
    }
    const obj = parseColorObj(c);
    // Strict fidelity: only adapt when user explicitly enables adaptInk (default false)
    if (adaptInk || (autoColor && paperMode !== "original" && adaptInk === true)) {
      return rgbaStr(adaptInkRgba(obj, paperMode));
    }
    return rgbaStr(obj);
  }

  // --- PageStyle settingLevels ---
  function resolvePageStyle(doc, page) {
    const style = (page && page.style) || {};
    const dStyle = (doc && doc.style) || {};
    const pTpl = style.template || style.template_id || null;
    const dTpl = dStyle.template || dStyle.template_id || null;
    // Prevent document-level template settings from leaking onto a page with a different template
    const sameTemplate = !pTpl || !dTpl || pTpl === dTpl;
    const docSetting = (key, fallback) =>
      sameTemplate && dStyle[key] !== undefined ? dStyle[key] : fallback;

    const templateKey = pTpl || dTpl || null;
    const pattern =
      style.pattern !== undefined
        ? style.pattern
        : templateKey && !["lines", "grid", "dots", "cornell", "none"].includes(templateKey)
        ? "none"
        : docSetting("pattern", templateKey === "lines" || templateKey === "grid" || templateKey === "dots" ? templateKey : "none");

    const spacingRaw = style.spacing !== undefined ? style.spacing : docSetting("spacing", PAGE_DEFAULT_SPACING);
    const spacing = clamp(Number(spacingRaw) || PAGE_DEFAULT_SPACING, PAGE_MIN_SPACING, PAGE_MAX_SPACING);
    const patternColor = style.pattern_color || docSetting("pattern_color", null);
    const accentColor = style.accent_color || docSetting("accent_color", PAGE_DEFAULT_ACCENT_COLOR);
    const pageColor = style.page_color || dStyle.page_color || null;
    const templateVars = Object.assign(
      {},
      sameTemplate ? dStyle.template_vars || dStyle.vars || {} : {},
      style.template_vars || style.vars || {}
    );
    const marginStyle = (page && page.margins) || (doc && doc.margins) || {};

    return {
      templateKey,
      pattern: pattern || "none",
      spacing,
      patternColor,
      accentColor,
      pageColor,
      templateVars,
      marginStyle,
    };
  }

  function paperColors(doc, page, paperTheme, appTheme) {
    const mode = effectivePaperMode(paperTheme, appTheme);
    const rs = resolvePageStyle(doc, page);
    let bg = "#ffffff";
    let fg = "#1a1726";
    let gridDefault = rgbaStr(PAGE_DEFAULT_PATTERN_COLOR);

    if (mode === "dark") {
      bg = rs.pageColor && paperTheme === "auto" ? rgbaStr(rs.pageColor) : "#1a1921";
      fg = "#ece8f1";
      gridDefault = "rgba(180,175,195,0.22)";
    } else if (mode === "oled") {
      bg = "#000000";
      fg = "#f0ecf5";
      gridDefault = "rgba(170,165,185,0.20)";
    } else if (mode === "original" && rs.pageColor) {
      bg = rgbaStr(rs.pageColor);
    } else if (rs.pageColor) {
      bg = rgbaStr(rs.pageColor);
    }

    return {
      mode,
      bg,
      fg,
      template: rs.pattern,
      templateKey: rs.templateKey,
      patternColor: rs.patternColor ? rgbaStr(rs.patternColor) : gridDefault,
      accentColor: rs.accentColor ? rgbaStr(rs.accentColor) : rgbaStr(PAGE_DEFAULT_ACCENT_COLOR),
      spacing: rs.spacing,
      templateVars: rs.templateVars,
      marginStyle: rs.marginStyle,
    };
  }

  // --- PdfColorFilter 4x5 matrix ---
  function mulMat4x5(a, b) {
    const out = new Float32Array(20);
    for (let r = 0; r < 4; r++) {
      const rOff = r * 5;
      for (let c = 0; c < 4; c++) {
        out[rOff + c] =
          a[rOff] * b[c] +
          a[rOff + 1] * b[5 + c] +
          a[rOff + 2] * b[10 + c] +
          a[rOff + 3] * b[15 + c];
      }
      out[rOff + 4] =
        a[rOff] * b[4] +
        a[rOff + 1] * b[9] +
        a[rOff + 2] * b[14] +
        a[rOff + 3] * b[19] +
        a[rOff + 4];
    }
    return out;
  }

  function identityMat4x5() {
    const m = new Float32Array(20);
    m[0] = 1; m[6] = 1; m[12] = 1; m[18] = 1;
    return m;
  }

  function buildPdfFilterMatrix(cfg) {
    const f = cfg || {};
    const contrast = clamp(Number(f.contrast !== undefined ? f.contrast : 100), 10, 300) / 100;
    const invert = clamp(Number(f.invert !== undefined ? f.invert : 0), 0, 100) / 100;
    const brightness = clamp(Number(f.brightness !== undefined ? f.brightness : 100), 10, 300) / 100;
    const sepia = clamp(Number(f.sepia !== undefined ? f.sepia : 0), 0, 100) / 100;

    let m = identityMat4x5();
    if (Math.abs(contrast - 1) > 1e-4) {
      const t = 127.5 * (1 - contrast);
      const cm = identityMat4x5();
      cm[0] = contrast; cm[6] = contrast; cm[12] = contrast;
      cm[4] = t; cm[9] = t; cm[14] = t;
      m = mulMat4x5(cm, m);
    }
    if (invert > 1e-4) {
      const s = 1 - 2 * invert;
      const t = 255 * invert;
      const im = identityMat4x5();
      im[0] = s; im[6] = s; im[12] = s;
      im[4] = t; im[9] = t; im[14] = t;
      m = mulMat4x5(im, m);
    }
    if (Math.abs(brightness - 1) > 1e-4) {
      const bm = identityMat4x5();
      bm[0] = brightness; bm[6] = brightness; bm[12] = brightness;
      m = mulMat4x5(bm, m);
    }
    if (sepia > 1e-4) {
      const inv = 1 - sepia;
      const sm = new Float32Array([
        inv + sepia * 0.393, sepia * 0.769, sepia * 0.189, 0, 0,
        sepia * 0.349, inv + sepia * 0.686, sepia * 0.168, 0, 0,
        sepia * 0.272, sepia * 0.534, inv + sepia * 0.131, 0, 0,
        0, 0, 0, 1, 0,
      ]);
      m = mulMat4x5(sm, m);
    }
    return m;
  }

  function isIdentityPdfFilter(cfg) {
    if (!cfg) return true;
    return (
      Math.abs((cfg.contrast ?? 100) - 100) < 0.5 &&
      Math.abs(cfg.invert ?? 0) < 0.5 &&
      Math.abs((cfg.brightness ?? 100) - 100) < 0.5 &&
      Math.abs(cfg.sepia ?? 0) < 0.5
    );
  }

  const _pdfFilterCache = new Map();
  function applyPdfFilterToCanvas(img, dw, dh, cfg) {
    if (typeof document === "undefined" || isIdentityPdfFilter(cfg)) return img;
    const key = `${img.src}|${Math.round(dw)}x${Math.round(dh)}|${cfg.contrast || 100}|${cfg.invert || 0}|${cfg.brightness || 100}|${cfg.sepia || 0}`;
    if (_pdfFilterCache.has(key)) return _pdfFilterCache.get(key);

    const w = Math.max(1, Math.min(2048, Math.round(img.naturalWidth || dw)));
    const h = Math.max(1, Math.min(2048, Math.round(img.naturalHeight || dh)));
    const off = document.createElement("canvas");
    off.width = w;
    off.height = h;
    const octx = off.getContext("2d");
    octx.drawImage(img, 0, 0, w, h);
    const imgData = octx.getImageData(0, 0, w, h);
    const d = imgData.data;
    const m = buildPdfFilterMatrix(cfg);
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], g = d[i + 1], b = d[i + 2], a = d[i + 3];
      d[i] = clamp(m[0] * r + m[1] * g + m[2] * b + m[3] * a + m[4], 0, 255);
      d[i + 1] = clamp(m[5] * r + m[6] * g + m[7] * b + m[8] * a + m[9], 0, 255);
      d[i + 2] = clamp(m[10] * r + m[11] * g + m[12] * b + m[13] * a + m[14], 0, 255);
      d[i + 3] = clamp(m[15] * r + m[16] * g + m[17] * b + m[18] * a + m[19], 0, 255);
    }
    octx.putImageData(imgData, 0, 0);

    if (_pdfFilterCache.size > 36) {
      const oldest = _pdfFilterCache.keys().next().value;
      _pdfFilterCache.delete(oldest);
    }
    _pdfFilterCache.set(key, off);
    return off;
  }

  // --- Ruling & Margin-Strip Painting ---
  function drawRuling(ctx, w, h, template, colorStr, spacing, clipRect, originX = 0, originY = 0) {
    if (!template || template === "none") return;
    const step = clamp(Number(spacing) || PAGE_DEFAULT_SPACING, PAGE_MIN_SPACING, PAGE_MAX_SPACING);
    const rx = clipRect ? clipRect[0] : 0;
    const ry = clipRect ? clipRect[1] : 0;
    const rw = clipRect ? clipRect[2] : w;
    const rh = clipRect ? clipRect[3] : h;

    ctx.save();
    if (clipRect) {
      ctx.beginPath();
      ctx.rect(rx, ry, rw, rh);
      ctx.clip();
    }
    ctx.fillStyle = colorStr;
    ctx.strokeStyle = colorStr;
    ctx.lineWidth = PAGE_LINE_THICKNESS;

    const firstY = originY + Math.ceil((ry - originY) / step) * step;
    const firstX = originX + Math.ceil((rx - originX) / step) * step;

    if (template === "lines") {
      ctx.beginPath();
      for (let y = firstY; y < ry + rh; y += step) {
        if (y <= ry + 0.5 && !clipRect) continue;
        ctx.moveTo(rx, y);
        ctx.lineTo(rx + rw, y);
      }
      ctx.stroke();
    } else if (template === "grid") {
      ctx.beginPath();
      for (let x = firstX; x < rx + rw; x += step) {
        if (x <= rx + 0.5 && !clipRect) continue;
        ctx.moveTo(x, ry);
        ctx.lineTo(x, ry + rh);
      }
      for (let y = firstY; y < ry + rh; y += step) {
        if (y <= ry + 0.5 && !clipRect) continue;
        ctx.moveTo(rx, y);
        ctx.lineTo(rx + rw, y);
      }
      ctx.stroke();
    } else if (template === "dots") {
      ctx.beginPath();
      for (let y = firstY; y < ry + rh; y += step) {
        if (y <= ry + 0.5 && !clipRect) continue;
        for (let x = firstX; x < rx + rw; x += step) {
          if (x <= rx + 0.5 && !clipRect) continue;
          ctx.moveTo(x + PAGE_DOT_RADIUS, y);
          ctx.arc(x, y, PAGE_DOT_RADIUS, 0, Math.PI * 2);
        }
      }
      ctx.fill();
    }
    ctx.restore();
  }

  function drawMargins(ctx, doc, page, pc) {
    const m = (page && page.margins) || {};
    const ml = Number(m.left || 0), mt = Number(m.top || 0), mr = Number(m.right || 0), mb = Number(m.bottom || 0);
    if (ml <= 0 && mt <= 0 && mr <= 0 && mb <= 0) return;
    const w = page.width, h = page.height;
    const pat = m.pattern || pc.template || "none";
    const col = m.pattern_color ? rgbaStr(m.pattern_color) : pc.patternColor;
    const step = m.spacing || pc.spacing || PAGE_DEFAULT_SPACING;
    if (m.fill || m.color) {
      ctx.save();
      ctx.fillStyle = rgbaStr(m.fill || m.color);
      if (mt > 0) ctx.fillRect(0, 0, w, mt);
      if (mb > 0) ctx.fillRect(0, h - mb, w, mb);
      if (ml > 0) ctx.fillRect(0, mt, ml, h - mt - mb);
      if (mr > 0) ctx.fillRect(w - mr, mt, mr, h - mt - mb);
      ctx.restore();
    }
    if (pat && pat !== "none") {
      if (mt > 0) drawRuling(ctx, w, h, pat, col, step, [0, 0, w, mt], 0, 0);
      if (mb > 0) drawRuling(ctx, w, h, pat, col, step, [0, h - mb, w, mb], 0, 0);
      if (ml > 0) drawRuling(ctx, w, h, pat, col, step, [0, mt, ml, h - mt - mb], 0, 0);
      if (mr > 0) drawRuling(ctx, w, h, pat, col, step, [w - mr, mt, mr, h - mt - mb], 0, 0);
    }
  }

  function drawInfiniteRuling(ctx, viewX, viewY, viewW, viewH, zoom, bgObj, paperMode) {
    const pattern = (bgObj && bgObj.pattern) || "grid";
    if (pattern === "none") return;
    const step = clamp(Number((bgObj && bgObj.spacing) || PAGE_DEFAULT_SPACING), PAGE_MIN_SPACING, PAGE_MAX_SPACING);
    let colorStr = rgbaStr(PAGE_DEFAULT_PATTERN_COLOR);
    if (bgObj && bgObj.pattern_color) {
      colorStr = rgbaStr(bgObj.pattern_color);
    } else if (paperMode === "dark" || paperMode === "oled") {
      colorStr = "rgba(180,175,195,0.20)";
    }

    const startX = Math.floor(viewX / step) * step;
    const startY = Math.floor(viewY / step) * step;
    const endX = viewX + viewW;
    const endY = viewY + viewH;

    ctx.save();
    ctx.strokeStyle = colorStr;
    ctx.fillStyle = colorStr;
    ctx.lineWidth = PAGE_LINE_THICKNESS / Math.max(0.3, Math.min(2.0, zoom));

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
      const r = PAGE_DOT_RADIUS / Math.max(0.4, Math.min(1.5, zoom));
      ctx.beginPath();
      for (let y = startY; y <= endY; y += step) {
        for (let x = startX; x <= endX; x += step) {
          ctx.moveTo(x + r, y);
          ctx.arc(x, y, r, 0, Math.PI * 2);
        }
      }
      ctx.fill();
    }
    ctx.restore();
  }

  // --- Safe Recursive-Descent Expression Evaluator for .xtemplate (NO eval) ---
  function evalTemplateExpr(expr, env) {
    if (typeof expr === "number") return Number.isFinite(expr) ? expr : 0;
    if (typeof expr === "boolean") return expr ? 1 : 0;
    const src = String(expr || "").trim();
    if (!src) return 0;

    let pos = 0;
    const len = src.length;
    const skipWs = () => { while (pos < len && /\s/.test(src[pos])) pos++; };
    const peek = () => { skipWs(); return src[pos] || ""; };
    const match = (s) => {
      skipWs();
      if (src.startsWith(s, pos)) { pos += s.length; return true; }
      return false;
    };

    const funcs = {
      min: Math.min,
      max: Math.max,
      abs: Math.abs,
      floor: Math.floor,
      ceil: Math.ceil,
      round: Math.round,
      sin: Math.sin,
      cos: Math.cos,
      tan: Math.tan,
      sqrt: (x) => Math.sqrt(Math.max(0, x)),
      clamp: (v, lo, hi) => clamp(v, lo, hi),
      pow: Math.pow,
    };

    function parseTernary() {
      const cond = parseOr();
      if (match("?")) {
        const a = parseTernary();
        if (match(":")) {
          const b = parseTernary();
          return cond ? a : b;
        }
        return a;
      }
      return cond;
    }
    function parseOr() {
      let left = parseAnd();
      while (match("||")) { const r = parseAnd(); left = left || r ? 1 : 0; }
      return left;
    }
    function parseAnd() {
      let left = parseCmp();
      while (match("&&")) { const r = parseCmp(); left = left && r ? 1 : 0; }
      return left;
    }
    function parseCmp() {
      let left = parseAdd();
      for (;;) {
        if (match("<=")) left = left <= parseAdd() ? 1 : 0;
        else if (match(">=")) left = left >= parseAdd() ? 1 : 0;
        else if (match("==")) left = Math.abs(left - parseAdd()) < 1e-9 ? 1 : 0;
        else if (match("!=")) left = Math.abs(left - parseAdd()) >= 1e-9 ? 1 : 0;
        else if (match("<")) left = left < parseAdd() ? 1 : 0;
        else if (match(">")) left = left > parseAdd() ? 1 : 0;
        else break;
      }
      return left;
    }
    function parseAdd() {
      let left = parseMul();
      for (;;) {
        if (match("+")) left += parseMul();
        else if (match("-")) left -= parseMul();
        else break;
      }
      return left;
    }
    function parseMul() {
      let left = parseUnary();
      for (;;) {
        if (match("*")) left *= parseUnary();
        else if (match("/")) { const d = parseUnary(); left = Math.abs(d) > 1e-9 ? left / d : 0; }
        else if (match("%")) { const d = parseUnary(); left = Math.abs(d) > 1e-9 ? left % d : 0; }
        else break;
      }
      return left;
    }
    function parseUnary() {
      if (match("-")) return -parseUnary();
      if (match("+")) return parseUnary();
      if (match("!")) return parseUnary() ? 0 : 1;
      return parsePrimary();
    }
    function parsePrimary() {
      const ch = peek();
      if (ch === "(") {
        pos++;
        const v = parseTernary();
        match(")");
        return v;
      }
      if ((ch >= "0" && ch <= "9") || ch === ".") {
        const start = pos;
        while (pos < len && /[0-9.eE]/.test(src[pos])) pos++;
        const n = Number(src.slice(start, pos));
        return Number.isFinite(n) ? n : 0;
      }
      if (/[a-zA-Z_$]/.test(ch)) {
        const start = pos;
        while (pos < len && /[a-zA-Z0-9_.$]/.test(src[pos])) pos++;
        const ident = src.slice(start, pos);
        if (match("(")) {
          const args = [];
          if (peek() !== ")") {
            do {
              args.push(parseTernary());
            } while (match(","));
          }
          match(")");
          const fn = funcs[ident.toLowerCase()];
          return fn ? Number(fn(...args)) || 0 : 0;
        }
        if (ident === "true") return 1;
        if (ident === "false") return 0;
        if (ident === "pi" || ident === "PI") return Math.PI;
        return env && env[ident] !== undefined ? Number(env[ident]) || 0 : 0;
      }
      return 0;
    }

    try {
      const res = parseTernary();
      return Number.isFinite(res) ? res : 0;
    } catch (_) {
      return 0;
    }
  }

  function resolveTplVal(v, env) {
    if (typeof v === "number") return v;
    if (typeof v === "string") {
      if (/^[0-9.\-+]+$/.test(v.trim())) return Number(v);
      return evalTemplateExpr(v, env);
    }
    return 0;
  }

  function resolveTplColor(c, env, fallback) {
    if (!c) return fallback || "rgba(150,150,150,0.5)";
    if (typeof c === "string" && c.startsWith("$") && env && env._colors && env._colors[c.slice(1)]) {
      return rgbaStr(env._colors[c.slice(1)]);
    }
    if (typeof c === "string" && env && env._colors && env._colors[c]) {
      return rgbaStr(env._colors[c]);
    }
    return rgbaStr(c);
  }

  function drawTemplateNode(ctx, node, env, tplKey, opts) {
    if (!node || typeof node !== "object") return;
    if (node.when !== undefined && !evalTemplateExpr(node.when, env)) return;

    const kind = (node.type || node.kind || "").toLowerCase();
    if (kind === "repeat" || kind === "for" || node.repeat) {
      const rep = node.repeat || node;
      const varName = rep.var || rep.as || "i";
      const start = Math.round(resolveTplVal(rep.from ?? rep.start ?? 0, env));
      const count = rep.count !== undefined ? Math.round(resolveTplVal(rep.count, env)) : null;
      const end = count !== null ? start + count : Math.round(resolveTplVal(rep.to ?? rep.end ?? 0, env));
      const step = Math.max(0.01, resolveTplVal(rep.step ?? 1, env));
      const children = node.items || node.children || (node.draw ? [node.draw] : []);
      let guard = 0;
      for (let v = start; (count !== null ? guard < count : v < end) && guard < 1500; v += step, guard++) {
        const subEnv = Object.assign({}, env, { [varName]: v });
        for (const ch of children) drawTemplateNode(ctx, ch, subEnv, tplKey, opts);
      }
      return;
    }

    const strokeCol = resolveTplColor(node.stroke || node.color || node.stroke_color, env, env._strokeDefault);
    const fillCol = node.fill || node.fill_color ? resolveTplColor(node.fill || node.fill_color, env, null) : null;
    const lw = Math.max(0.5, resolveTplVal(node.width ?? node.stroke_width ?? node.thickness ?? 1.4, env));

    ctx.save();
    ctx.strokeStyle = strokeCol;
    ctx.lineWidth = lw;
    if (Array.isArray(node.dash) && node.dash.length) {
      ctx.setLineDash(node.dash.map((d) => resolveTplVal(d, env)));
    }
    if (node.opacity !== undefined || node.alpha !== undefined) {
      ctx.globalAlpha = clamp(resolveTplVal(node.opacity ?? node.alpha, env), 0, 1);
    }

    if (kind === "line") {
      const x1 = resolveTplVal(node.x1 ?? (node.from && node.from[0]) ?? 0, env);
      const y1 = resolveTplVal(node.y1 ?? (node.from && node.from[1]) ?? 0, env);
      const x2 = resolveTplVal(node.x2 ?? (node.to && node.to[0]) ?? env.w, env);
      const y2 = resolveTplVal(node.y2 ?? (node.to && node.to[1]) ?? y1, env);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    } else if (kind === "rect" || kind === "box") {
      const x = resolveTplVal(node.x ?? 0, env);
      const y = resolveTplVal(node.y ?? 0, env);
      const w = resolveTplVal(node.w ?? node.width ?? 0, env);
      const h = resolveTplVal(node.h ?? node.height ?? 0, env);
      const r = resolveTplVal(node.r ?? node.radius ?? 0, env);
      ctx.beginPath();
      if (r > 0 && ctx.roundRect) ctx.roundRect(x, y, w, h, r);
      else ctx.rect(x, y, w, h);
      if (fillCol) { ctx.fillStyle = fillCol; ctx.fill(); }
      if (node.stroke !== "none" && (node.stroke || node.color || !fillCol)) ctx.stroke();
    } else if (kind === "circle" || kind === "dot") {
      const cx = resolveTplVal(node.cx ?? node.x ?? 0, env);
      const cy = resolveTplVal(node.cy ?? node.y ?? 0, env);
      const r = resolveTplVal(node.r ?? node.radius ?? 3, env);
      ctx.beginPath();
      ctx.arc(cx, cy, Math.max(0.5, r), 0, Math.PI * 2);
      if (fillCol || kind === "dot") { ctx.fillStyle = fillCol || strokeCol; ctx.fill(); }
      if (node.stroke && node.stroke !== "none") ctx.stroke();
    } else if (kind === "ellipse") {
      const cx = resolveTplVal(node.cx ?? node.x ?? 0, env);
      const cy = resolveTplVal(node.cy ?? node.y ?? 0, env);
      const rx = resolveTplVal(node.rx ?? 10, env);
      const ry = resolveTplVal(node.ry ?? 10, env);
      ctx.beginPath();
      ctx.ellipse(cx, cy, Math.max(0.5, rx), Math.max(0.5, ry), 0, 0, Math.PI * 2);
      if (fillCol) { ctx.fillStyle = fillCol; ctx.fill(); }
      if (node.stroke !== "none") ctx.stroke();
    } else if (kind === "hatch") {
      const x = resolveTplVal(node.x ?? 0, env);
      const y = resolveTplVal(node.y ?? 0, env);
      const w = resolveTplVal(node.w ?? env.w, env);
      const h = resolveTplVal(node.h ?? env.h, env);
      const step = Math.max(4, resolveTplVal(node.spacing ?? node.step ?? 16, env));
      const deg = resolveTplVal(node.angle ?? 45, env);
      ctx.beginPath();
      ctx.rect(x, y, w, h);
      ctx.clip();
      const diag = Math.hypot(w, h);
      ctx.translate(x + w / 2, y + h / 2);
      ctx.rotate((deg * Math.PI) / 180);
      ctx.beginPath();
      for (let xx = -diag; xx <= diag; xx += step) {
        ctx.moveTo(xx, -diag);
        ctx.lineTo(xx, diag);
      }
      ctx.stroke();
    } else if (kind === "path" && node.d && typeof Path2D !== "undefined") {
      const p2 = new Path2D(String(node.d));
      if (fillCol) { ctx.fillStyle = fillCol; ctx.fill(p2); }
      if (node.stroke !== "none") ctx.stroke(p2);
    } else if (kind === "text") {
      const x = resolveTplVal(node.x ?? 0, env);
      const y = resolveTplVal(node.y ?? 0, env);
      const sz = Math.max(8, resolveTplVal(node.size ?? node.font_size ?? 14, env));
      ctx.font = `${node.bold ? "700 " : ""}${sz}px ${node.font || "Inter, system-ui, sans-serif"}`;
      ctx.fillStyle = resolveTplColor(node.color || node.fill || node.stroke, env, env._strokeDefault);
      ctx.textAlign = node.align || "left";
      ctx.textBaseline = node.baseline || "alphabetic";
      ctx.fillText(String(node.text || ""), x, y);
    } else if (kind === "image" && node.src && opts && opts.imageCache) {
      const x = resolveTplVal(node.x ?? 0, env);
      const y = resolveTplVal(node.y ?? 0, env);
      const w = resolveTplVal(node.w ?? env.w, env);
      const h = resolveTplVal(node.h ?? env.h, env);
      const assetKey = tplKey && !String(node.src).includes(":") ? `template:${tplKey}/${node.src}` : String(node.src);
      const im = opts.imageCache.get(assetKey);
      if (im && im.complete && im.naturalWidth > 0) {
        ctx.drawImage(im, x, y, w, h);
      } else if (!im && opts.requestAsset) {
        opts.requestAsset(assetKey);
      }
    }
    ctx.restore();
  }

  function drawTemplate(ctx, tpl, tplKey, w, h, dpi, pc, opts) {
    if (!tpl || typeof tpl !== "object") return false;
    const mm = (dpi || 150) / 25.4;
    const pt = (dpi || 150) / 72.0;
    const vars = Object.assign({}, tpl.defaults || tpl.vars || {}, (pc && pc.templateVars) || {});
    const env = Object.assign(
      {
        w,
        h,
        width: w,
        height: h,
        dpi: dpi || 150,
        mm,
        pt,
        spacing: (pc && pc.spacing) || PAGE_DEFAULT_SPACING,
        _colors: Object.assign(
          {
            line: (pc && pc.patternColor) || rgbaStr(PAGE_DEFAULT_PATTERN_COLOR),
            accent: (pc && pc.accentColor) || rgbaStr(PAGE_DEFAULT_ACCENT_COLOR),
            fg: (pc && pc.fg) || "#1a1726",
            bg: (pc && pc.bg) || "#ffffff",
          },
          tpl.colors || {}
        ),
        _strokeDefault: (pc && pc.patternColor) || rgbaStr(PAGE_DEFAULT_PATTERN_COLOR),
      },
      vars
    );

    const drawList = [];
    if (Array.isArray(tpl.layers)) {
      for (const layer of tpl.layers) {
        if (layer && layer.visible === false) continue;
        if (Array.isArray(layer.items)) drawList.push(...layer.items);
        else if (Array.isArray(layer.elements)) drawList.push(...layer.elements);
        else if (Array.isArray(layer.draw)) drawList.push(...layer.draw);
        else if (layer.type || layer.kind) drawList.push(layer);
      }
    } else if (Array.isArray(tpl.items)) {
      drawList.push(...tpl.items);
    } else if (Array.isArray(tpl.elements)) {
      drawList.push(...tpl.elements);
    } else if (Array.isArray(tpl.draw)) {
      drawList.push(...tpl.draw);
    }

    if (drawList.length === 0) return false;
    for (const node of drawList) {
      drawTemplateNode(ctx, node, env, tplKey, opts);
    }
    return true;
  }

  // --- StrokeEngine Ribbon & Pressure/Speed/Taper ---
  const _geoCache = new WeakMap();

  function logisticPressure(p) {
    const c = clamp(p, 0, 1);
    const k = 8.0;
    const sig = 1 / (1 + Math.exp(-k * (c - 0.5)));
    const s0 = 1 / (1 + Math.exp(k * 0.5));
    const s1 = 1 / (1 + Math.exp(-k * 0.5));
    return (sig - s0) / (s1 - s0);
  }

  function buildStrokeGeometry(stroke) {
    if (stroke && typeof stroke === "object" && _geoCache.has(stroke)) {
      return _geoCache.get(stroke);
    }
    const samples = (stroke && Array.isArray(stroke.samples)) ? stroke.samples : [];
    const cfg = (stroke && stroke.config) || {};
    const tool = (stroke && stroke.tool) || "pen";
    const isHl = tool === "highlighter";
    const n = samples.length;
    if (n === 0) return null;

    const xs = new Float64Array(n);
    const ys = new Float64Array(n);
    const widths = new Float64Array(n);
    const baseW = Math.max(0.6, Number(cfg.base_width || 3.0));
    const minP = Number(cfg.pressure_min_factor !== undefined ? cfg.pressure_min_factor : 0.35);
    const dirStr = Number(cfg.direction_strength || 0);
    const taperOn = Boolean(cfg.taper_enabled) && !isHl;
    const taperMin = Number(cfg.taper_min_factor !== undefined ? cfg.taper_min_factor : 0.15);
    const speedOn = Boolean(cfg.speed_enabled || cfg.speed_strength) && !isHl;
    const speedStr = Number(cfg.speed_strength !== undefined ? cfg.speed_strength : 0.35);

    for (let i = 0; i < n; i++) {
      const s = samples[i];
      xs[i] = Number(s[0]) || 0;
      ys[i] = Number(s[1]) || 0;
    }

    let minX = xs[0], maxX = xs[0], minY = ys[0], maxY = ys[0];
    let maxR = baseW * 0.5;

    for (let i = 0; i < n; i++) {
      const s = samples[i];
      let w = baseW;

      if (!isHl && cfg.pressure_enabled !== false && s[2] !== undefined && s[2] !== null) {
        w *= minP + (1 - minP) * logisticPressure(Number(s[2]));
      }

      if (!isHl && dirStr > 0 && n > 2) {
        const aIdx = i > 0 ? i - 1 : i;
        const bIdx = i + 1 < n ? i + 1 : i;
        const dx = xs[bIdx] - xs[aIdx];
        const dy = ys[bIdx] - ys[aIdx];
        const len = Math.hypot(dx, dy);
        if (len > 1e-4) {
          const dirY = Math.abs(dy / len);
          w *= Math.max(0.12, 1 - dirStr * (1 - dirY));
        }
      }

      // Speed width modulation: prefer samples[4] widthFactor, else samples[3] timing fallback
      if (s[4] !== undefined && s[4] !== null && Number.isFinite(Number(s[4])) && Number(s[4]) > 0) {
        w *= clamp(Number(s[4]), 0.15, 2.5);
      } else if (speedOn && i > 0 && s[3] !== undefined && samples[i - 1][3] !== undefined) {
        const dt = Number(s[3]) - Number(samples[i - 1][3]);
        if (dt > 0.5) {
          const dist = Math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1]);
          const vel = dist / dt; // px/ms
          const sf = clamp(1 - speedStr * clamp(vel / 2.2, 0, 1), 0.3, 1.15);
          w *= sf;
        }
      }

      if (taperOn && n > 4) {
        const edge = Math.min(8, Math.floor(n / 3));
        if (edge > 0) {
          if (i < edge) w *= taperMin + (1 - taperMin) * (i / edge);
          else if (n - 1 - i < edge) w *= taperMin + (1 - taperMin) * ((n - 1 - i) / edge);
        }
      }

      w = Math.max(0.6, w);
      widths[i] = w;
      const r = w * 0.5;
      if (r > maxR) maxR = r;
      if (xs[i] < minX) minX = xs[i];
      if (xs[i] > maxX) maxX = xs[i];
      if (ys[i] < minY) minY = ys[i];
      if (ys[i] > maxY) maxY = ys[i];
    }

    const geo = {
      xs,
      ys,
      widths,
      n,
      minX: minX - maxR - 2,
      minY: minY - maxR - 2,
      maxX: maxX + maxR + 2,
      maxY: maxY + maxR + 2,
      maxR,
      isHl,
    };
    if (stroke && typeof stroke === "object") _geoCache.set(stroke, geo);
    return geo;
  }

  function fillDiskRibbon(ctx, geo, colorStr, widthScale = 1, lineCapSquare = false) {
    const { xs, ys, widths, n } = geo;
    ctx.fillStyle = colorStr;
    if (n === 1) {
      const r = Math.max(0.4, widths[0] * 0.5 * widthScale);
      ctx.beginPath();
      ctx.arc(xs[0], ys[0], r, 0, Math.PI * 2);
      ctx.fill();
      return;
    }

    // Build consistently wound quad strip + swept corner discs via single fill path
    ctx.beginPath();
    for (let i = 0; i < n - 1; i++) {
      const x0 = xs[i], y0 = ys[i], x1 = xs[i + 1], y1 = ys[i + 1];
      const r0 = Math.max(0.3, widths[i] * 0.5 * widthScale);
      const r1 = Math.max(0.3, widths[i + 1] * 0.5 * widthScale);
      const dx = x1 - x0, dy = y1 - y0;
      const len = Math.hypot(dx, dy);
      if (len < 1e-4) {
        ctx.moveTo(x0 + r0, y0);
        ctx.arc(x0, y0, r0, 0, Math.PI * 2);
        continue;
      }
      const nx = -dy / len, ny = dx / len;
      if (lineCapSquare && (i === 0 || i === n - 2)) {
        const ux = dx / len, uy = dy / len;
        const sx0 = i === 0 ? x0 - ux * r0 * 0.2 : x0;
        const sy0 = i === 0 ? y0 - uy * r0 * 0.2 : y0;
        const sx1 = i === n - 2 ? x1 + ux * r1 * 0.2 : x1;
        const sy1 = i === n - 2 ? y1 + uy * r1 * 0.2 : y1;
        // CW winding (+1 in screen coords x-right, y-down) to match arc(..., false)
        ctx.moveTo(sx0 + nx * r0, sy0 + ny * r0);
        ctx.lineTo(sx0 - nx * r0, sy0 - ny * r0);
        ctx.lineTo(sx1 - nx * r1, sy1 - ny * r1);
        ctx.lineTo(sx1 + nx * r1, sy1 + ny * r1);
        ctx.closePath();
      } else {
        // CW winding (+1 in screen coords x-right, y-down) to match arc(..., false)
        // so overlapping quads and swept discs sum to >= +1 instead of cancelling to 0!
        ctx.moveTo(x0 + nx * r0, y0 + ny * r0);
        ctx.lineTo(x0 - nx * r0, y0 - ny * r0);
        ctx.lineTo(x1 - nx * r1, y1 - ny * r1);
        ctx.lineTo(x1 + nx * r1, y1 + ny * r1);
        ctx.closePath();
        // Swept disc at segment origin & last point for smooth round caps/joins (CW)
        ctx.moveTo(x0 + r0, y0);
        ctx.arc(x0, y0, r0, 0, Math.PI * 2, false);
        if (i === n - 2) {
          ctx.moveTo(x1 + r1, y1);
          ctx.arc(x1, y1, r1, 0, Math.PI * 2, false);
        }
      }
    }
    ctx.fill("nonzero");
  }

  // Reusable scratch canvas for opaque stroke groups (prevents overlapping-joint darkening)
  let _scratchCanvas = null;
  function compositeBoxedGroup(ctx, minX, minY, maxX, maxY, alpha, blendOp, drawOpaqueFn) {
    if (typeof document === "undefined") {
      ctx.save();
      ctx.globalAlpha = clamp(alpha, 0.02, 1);
      ctx.globalCompositeOperation = blendOp;
      drawOpaqueFn(ctx);
      ctx.restore();
      return;
    }
    const pad = 4;
    const x0 = Math.floor(minX - pad);
    const y0 = Math.floor(minY - pad);
    const w = Math.max(2, Math.ceil(maxX - minX + pad * 2));
    const h = Math.max(2, Math.ceil(maxY - minY + pad * 2));
    if (w > 4096 || h > 4096) {
      ctx.save();
      ctx.globalAlpha = clamp(alpha, 0.02, 1);
      ctx.globalCompositeOperation = blendOp;
      drawOpaqueFn(ctx);
      ctx.restore();
      return;
    }
    if (!_scratchCanvas) _scratchCanvas = document.createElement("canvas");
    if (_scratchCanvas.width < w) _scratchCanvas.width = Math.min(4096, Math.max(w, _scratchCanvas.width));
    if (_scratchCanvas.height < h) _scratchCanvas.height = Math.min(4096, Math.max(h, _scratchCanvas.height));
    const sctx = _scratchCanvas.getContext("2d");
    sctx.save();
    sctx.setTransform(1, 0, 0, 1, 0, 0);
    sctx.clearRect(0, 0, w, h);
    sctx.translate(-x0, -y0);
    sctx.globalAlpha = 1;
    sctx.globalCompositeOperation = "source-over";
    drawOpaqueFn(sctx);
    sctx.restore();

    ctx.save();
    ctx.globalAlpha = clamp(alpha, 0.02, 1);
    ctx.globalCompositeOperation = blendOp;
    ctx.drawImage(_scratchCanvas, 0, 0, w, h, x0, y0, w, h);
    ctx.restore();
  }

  function drawStroke(ctx, s, paperMode, adaptInk = false) {
    const geo = buildStrokeGeometry(s);
    if (!geo) return;
    const cfg = s.config || {};
    const tool = s.tool || "pen";
    const isHl = geo.isHl;

    const rawRgba = parseColorObj(cfg.rgba || { r: 26, g: 23, b: 38, a: 255 });
    const baseAlpha = isHl
      ? Number(cfg.highlighter_alpha !== undefined ? cfg.highlighter_alpha : 0.35)
      : cfg.opacity !== undefined
      ? Number(cfg.opacity)
      : rawRgba.a / 255;

    const rgbOnly = adaptInk && !isHl ? adaptInkRgba(rawRgba, paperMode) : rawRgba;
    const opaqueStr = `rgba(${rgbOnly.r},${rgbOnly.g},${rgbOnly.b},1)`;

    // 4-pass Neon bloom
    if (cfg.neon) {
      const strength = clamp(Number(cfg.neon_strength !== undefined ? cfg.neon_strength : 0.6), 0.1, 1.5);
      const pad = geo.maxR * (3.5 + strength * 3);
      ctx.save();
      ctx.globalCompositeOperation = paperMode === "light" ? "source-over" : "screen";
      // Pass 1: wide outer halo
      compositeBoxedGroup(ctx, geo.minX - pad, geo.minY - pad, geo.maxX + pad, geo.maxY + pad, 0.14 * strength, "source-over", (sc) => {
        fillDiskRibbon(sc, geo, opaqueStr, 2.8 + strength * 1.4, false);
      });
      // Pass 2: mid bloom
      compositeBoxedGroup(ctx, geo.minX - pad, geo.minY - pad, geo.maxX + pad, geo.maxY + pad, 0.28 * strength, "source-over", (sc) => {
        fillDiskRibbon(sc, geo, opaqueStr, 1.9 + strength * 0.6, false);
      });
      // Pass 3: tight glow
      compositeBoxedGroup(ctx, geo.minX - pad, geo.minY - pad, geo.maxX + pad, geo.maxY + pad, 0.58, "source-over", (sc) => {
        fillDiskRibbon(sc, geo, opaqueStr, 1.25, false);
      });
      // Pass 4: white-hot core
      fillDiskRibbon(ctx, geo, "rgba(255,255,255,0.92)", 0.42, false);
      ctx.restore();
      return;
    }

    if (tool === "dashed" && cfg.dash_length) {
      ctx.save();
      ctx.strokeStyle = opaqueStr;
      ctx.globalAlpha = clamp(baseAlpha, 0.03, 1);
      ctx.lineWidth = Number(cfg.base_width || 3);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.setLineDash([Number(cfg.dash_length || 12), Number(cfg.dash_gap || 8)]);
      ctx.beginPath();
      ctx.moveTo(geo.xs[0], geo.ys[0]);
      for (let i = 1; i < geo.n; i++) ctx.lineTo(geo.xs[i], geo.ys[i]);
      ctx.stroke();
      ctx.restore();
      return;
    }

    if (isHl) {
      const blendOp = cfg.highlighter_inverse ? "screen" : "multiply";
      compositeBoxedGroup(ctx, geo.minX, geo.minY, geo.maxX, geo.maxY, baseAlpha, blendOp, (sc) => {
        fillDiskRibbon(sc, geo, opaqueStr, 1.0, true);
      });
      return;
    }

    if (baseAlpha < 0.99) {
      compositeBoxedGroup(ctx, geo.minX, geo.minY, geo.maxX, geo.maxY, baseAlpha, "source-over", (sc) => {
        fillDiskRibbon(sc, geo, opaqueStr, 1.0, false);
      });
    } else {
      ctx.save();
      fillDiskRibbon(ctx, geo, opaqueStr, 1.0, false);
      ctx.restore();
    }
  }

  // --- UML Arrow / Connector Heads ---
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
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    const k = String(headKind).toLowerCase();
    if (k === "dot" || k === "circle" || k === "filled_circle") {
      ctx.beginPath();
      ctx.arc(-size * 0.3, 0, size * 0.32, 0, Math.PI * 2);
      ctx.fill();
    } else if (k === "open_circle" || k === "hollow_circle") {
      ctx.beginPath();
      ctx.arc(-size * 0.35, 0, size * 0.32, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.stroke();
    } else if (k === "filled" || k === "triangle" || k === "solid") {
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(-size, -size * 0.45);
      ctx.lineTo(-size, size * 0.45);
      ctx.closePath();
      ctx.fill();
    } else if (k === "open_triangle" || k === "hollow_triangle" || k === "inheritance") {
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(-size * 1.1, -size * 0.5);
      ctx.lineTo(-size * 1.1, size * 0.5);
      ctx.closePath();
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.stroke();
    } else if (k === "diamond" || k === "hollow_diamond" || k === "aggregation") {
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(-size * 0.65, -size * 0.36);
      ctx.lineTo(-size * 1.3, 0);
      ctx.lineTo(-size * 0.65, size * 0.36);
      ctx.closePath();
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.stroke();
    } else if (k === "filled_diamond" || k === "composition") {
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(-size * 0.65, -size * 0.36);
      ctx.lineTo(-size * 1.3, 0);
      ctx.lineTo(-size * 0.65, size * 0.36);
      ctx.closePath();
      ctx.fill();
    } else if (k === "bar" || k === "tee") {
      ctx.beginPath();
      ctx.moveTo(0, -size * 0.45);
      ctx.lineTo(0, size * 0.45);
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.moveTo(-size, -size * 0.45);
      ctx.lineTo(0, 0);
      ctx.lineTo(-size, size * 0.45);
      ctx.stroke();
    }
    ctx.restore();
  }

  function traceSmoothCurve(ctx, pts) {
    ctx.moveTo(pts[0][0], pts[0][1]);
    if (pts.length === 2) {
      ctx.lineTo(pts[1][0], pts[1][1]);
      return;
    }
    for (let i = 1; i < pts.length - 1; i++) {
      const mx = (pts[i][0] + pts[i + 1][0]) * 0.5;
      const my = (pts[i][1] + pts[i + 1][1]) * 0.5;
      ctx.quadraticCurveTo(pts[i][0], pts[i][1], mx, my);
    }
    const last = pts[pts.length - 1];
    ctx.lineTo(last[0], last[1]);
  }

  function drawShape(ctx, s, paperMode, adaptInk = false) {
    ctx.save();
    const strokeColor = resolveColor(s.stroke_rgba || { r: 0, g: 200, b: 120, a: 255 }, paperMode, false, adaptInk);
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

    if (s.connector) {
      const c = s.connector;
      const fromPt = (c.from && c.from.at) || s.start || [0, 0];
      const toPt = (c.to && c.to.at) || s.end || [0, 0];
      let pts = [];
      if (c.routing === "orthogonal" && Array.isArray(c.coords) && c.coords.length > 0) {
        pts = [fromPt];
        let horiz = c.axis !== "v";
        let cx = fromPt[0], cy = fromPt[1];
        for (const v of c.coords) {
          if (horiz) { pts.push([v, cy]); cx = v; }
          else { pts.push([cx, v]); cy = v; }
          horiz = !horiz;
        }
        pts.push(toPt);
      } else {
        pts = [fromPt, ...(Array.isArray(c.waypoints) ? c.waypoints : []), toPt];
      }
      ctx.beginPath();
      if (c.routing === "curved" && pts.length >= 3) traceSmoothCurve(ctx, pts);
      else {
        ctx.moveTo(pts[0][0], pts[0][1]);
        for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
      }
      ctx.stroke();
      if (pts.length >= 2) {
        drawArrowHead(ctx, pts[0][0], pts[0][1], pts[1][0], pts[1][1], s.head_start, sw, strokeColor);
        const last = pts[pts.length - 1];
        const prev = pts[pts.length - 2];
        drawArrowHead(ctx, last[0], last[1], prev[0], prev[1], s.head_end, sw, strokeColor);
      }
      if (s.label && s.label.text && pts.length >= 2) {
        const at = clamp(Number(s.label.at ?? 0.5), 0, 1);
        const idx = Math.min(pts.length - 2, Math.floor(at * (pts.length - 1)));
        const lx = (pts[idx][0] + pts[idx + 1][0]) * 0.5;
        const ly = (pts[idx][1] + pts[idx + 1][1]) * 0.5;
        drawShapeLabel(ctx, s.label, lx, ly, 300, paperMode, s.stroke_rgba, adaptInk);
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
    const cx = rx + rw / 2;
    const cy = ry + rh / 2;

    if (s.angle || s.flip) {
      ctx.translate(cx, cy);
      if (s.angle) ctx.rotate(Number(s.angle));
      const fx = s.flip === "h" || s.flip === "hv" ? -1 : 1;
      const fy = s.flip === "v" || s.flip === "hv" ? -1 : 1;
      if (fx !== 1 || fy !== 1) ctx.scale(fx, fy);
      ctx.translate(-cx, -cy);
    }

    if (s.path && typeof Path2D !== "undefined") {
      const p2 = new Path2D(s.path);
      const normalized = s.path_space === "unit" || (!s.path_space && (s.role === "fill" || s.kind === "glyphs"));
      ctx.save();
      if (normalized) {
        ctx.translate(rx, ry);
        ctx.scale(rw || 1, rh || 1);
      }
      if (fillColor) { ctx.fillStyle = fillColor; ctx.fill(p2); }
      if (s.kind !== "fill") ctx.stroke(p2);
      ctx.restore();
    } else if (kind === "line" || kind === "arrow") {
      ctx.beginPath();
      ctx.moveTo(start[0], start[1]);
      ctx.lineTo(end[0], end[1]);
      ctx.stroke();
      drawArrowHead(ctx, start[0], start[1], end[0], end[1], s.head_start, sw, strokeColor);
      drawArrowHead(ctx, end[0], end[1], start[0], start[1], s.head_end || (kind === "arrow" ? "chevron" : "none"), sw, strokeColor);
    } else if (Array.isArray(s.points) && s.points.length >= 2) {
      ctx.beginPath();
      if (kind === "curve") {
        traceSmoothCurve(ctx, s.points);
      } else {
        ctx.moveTo(s.points[0][0], s.points[0][1]);
        for (let i = 1; i < s.points.length; i++) ctx.lineTo(s.points[i][0], s.points[i][1]);
      }
      if (kind !== "polyline" && kind !== "curve") ctx.closePath();
      if (fillColor && kind !== "polyline" && kind !== "curve") { ctx.fillStyle = fillColor; ctx.fill(); }
      ctx.stroke();
      if (kind === "curve" || kind === "polyline") {
        drawArrowHead(ctx, s.points[0][0], s.points[0][1], s.points[1][0], s.points[1][1], s.head_start, sw, strokeColor);
        const lp = s.points[s.points.length - 1], pp = s.points[s.points.length - 2];
        drawArrowHead(ctx, lp[0], lp[1], pp[0], pp[1], s.head_end, sw, strokeColor);
      }
    } else if (kind === "circle" || kind === "ellipse" || kind === "oval") {
      ctx.beginPath();
      ctx.ellipse(cx, cy, Math.abs(rw / 2), Math.abs(rh / 2), 0, 0, Math.PI * 2);
      if (fillColor) { ctx.fillStyle = fillColor; ctx.fill(); }
      if (s.kind !== "fill") ctx.stroke();
    } else if (kind === "triangle") {
      ctx.beginPath();
      ctx.moveTo(cx, ry);
      ctx.lineTo(rx + rw, ry + rh);
      ctx.lineTo(rx, ry + rh);
      ctx.closePath();
      if (fillColor) { ctx.fillStyle = fillColor; ctx.fill(); }
      if (s.kind !== "fill") ctx.stroke();
    } else if (kind === "diamond" || kind === "rhombus") {
      ctx.beginPath();
      ctx.moveTo(cx, ry);
      ctx.lineTo(rx + rw, cy);
      ctx.lineTo(cx, ry + rh);
      ctx.lineTo(rx, cy);
      ctx.closePath();
      if (fillColor) { ctx.fillStyle = fillColor; ctx.fill(); }
      if (s.kind !== "fill") ctx.stroke();
    } else if (kind === "star") {
      const spikes = Math.max(3, Number(s.n || 5));
      const outerR = Math.min(rw, rh) / 2;
      const innerR = outerR * 0.42;
      ctx.beginPath();
      for (let i = 0; i < spikes * 2; i++) {
        const r = i % 2 === 0 ? outerR : innerR;
        const a = (i * Math.PI) / spikes - Math.PI / 2;
        const px = cx + Math.cos(a) * r, py = cy + Math.sin(a) * r;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.closePath();
      if (fillColor) { ctx.fillStyle = fillColor; ctx.fill(); }
      if (s.kind !== "fill") ctx.stroke();
    } else {
      const rad = kind === "rounded_rect" ? Math.min(18, Math.min(rw, rh) * 0.18) : 0;
      ctx.beginPath();
      if (rad > 0 && ctx.roundRect) ctx.roundRect(rx, ry, rw, rh, rad);
      else ctx.rect(rx, ry, rw, rh);
      if (fillColor) { ctx.fillStyle = fillColor; ctx.fill(); }
      if (s.kind !== "fill") ctx.stroke();
    }

    if (s.label && s.label.text) {
      const at = Array.isArray(s.label.at) ? s.label.at : [0.5, 0.5];
      drawShapeLabel(ctx, s.label, rx + rw * at[0], ry + rh * at[1], Math.max(40, rw - 8), paperMode, s.stroke_rgba, adaptInk);
    }
    ctx.restore();
  }

  function fontStack(face) {
    if (face === "mono") return "ui-monospace, SFMono-Regular, Menlo, monospace";
    if (face === "serif") return "Georgia, Cambria, serif";
    return "Inter, system-ui, -apple-system, sans-serif";
  }

  function drawShapeLabel(ctx, lbl, x, y, maxW, paperMode, fallbackRgba, adaptInk) {
    const fontSize = (Number(lbl.point_size || 12) * 150) / 72;
    ctx.font = `${lbl.bold ? "700 " : ""}${fontSize}px ${fontStack(lbl.font_face)}`;
    ctx.fillStyle = resolveColor(lbl.rgba || fallbackRgba, paperMode, false, adaptInk);
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(lbl.text, x, y, maxW);
  }

  function drawTextItem(ctx, t, paperMode, adaptInk = false) {
    const pos = t.pos || [0, 0];
    const width = Number(t.width || 300);
    const ptSize = Number(t.point_size || 12);
    const pxSize = (ptSize * 150) / 72;
    const lineH = pxSize * 1.32;
    ctx.save();
    ctx.font = `${t.bold ? "700 " : ""}${t.italic ? "italic " : ""}${pxSize}px ${fontStack(t.font_face)}`;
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
        } else line = test;
      }
      wrapped.push(line);
    }
    const boxH = Math.max(lineH + 14, wrapped.length * lineH + 14);
    if (t.box_fill || (t.box_border && t.box_border_width > 0)) {
      const rad = Number(t.box_corner || 6);
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(pos[0] - 8, pos[1] - 6, width + 16, boxH, rad);
      else ctx.rect(pos[0] - 8, pos[1] - 6, width + 16, boxH);
      if (t.box_fill) { ctx.fillStyle = rgbaStr(t.box_fill); ctx.fill(); }
      if (t.box_border && t.box_border_width > 0) {
        ctx.strokeStyle = rgbaStr(t.box_border);
        ctx.lineWidth = Number(t.box_border_width);
        ctx.stroke();
      }
    }
    ctx.fillStyle = resolveColor(t.rgba, paperMode, Boolean(t.auto_color), adaptInk);
    ctx.textBaseline = "top";
    wrapped.forEach((line, idx) => ctx.fillText(line, pos[0], pos[1] + idx * lineH));
    ctx.restore();
  }

  // --- Tape geometry ---
  function tapeBounds(t) {
    const pts = Array.isArray(t.points) ? t.points : [];
    if (pts.length === 0) return null;
    const w = Number(t.width || 32);
    const half = w * 0.5;
    let minX = pts[0][0], maxX = pts[0][0], minY = pts[0][1], maxY = pts[0][1];
    for (const p of pts) {
      if (p[0] < minX) minX = p[0];
      if (p[0] > maxX) maxX = p[0];
      if (p[1] < minY) minY = p[1];
      if (p[1] > maxY) maxY = p[1];
    }
    return t.mode === "rectangle"
      ? [minX, minY, Math.max(4, maxX - minX), Math.max(4, maxY - minY)]
      : [minX - half, minY - half, maxX - minX + w, maxY - minY + w];
  }

  function tapeHitTest(t, x, y) {
    const b = tapeBounds(t);
    if (!b) return false;
    const pad = 10;
    return x >= b[0] - pad && x <= b[0] + b[2] + pad && y >= b[1] - pad && y <= b[1] + b[3] + pad;
  }

  function drawTape(ctx, t) {
    const pts = Array.isArray(t.points) ? t.points : [];
    if (pts.length < 2) return;
    const w = Number(t.width || 32);
    const peeled = Boolean(t._peeled);
    const mode = t.mode || "straight";
    const baseCol = parseColorObj(t.rgba || { r: 255, g: 196, b: 120, a: 255 });
    const printCol = rgbaStr(tapePrintColor(baseCol), 0.9);

    ctx.save();
    if (peeled) {
      ctx.strokeStyle = rgbaStr(baseCol, 0.72);
      ctx.lineWidth = TAPE_OUTLINE_WIDTH;
      ctx.setLineDash([TAPE_DASH_ON, TAPE_DASH_GAP]);
      if (mode === "rectangle") {
        const b = tapeBounds(t);
        if (b) {
          ctx.beginPath();
          if (ctx.roundRect) ctx.roundRect(b[0], b[1], b[2], b[3], TAPE_CORNER);
          else ctx.rect(b[0], b[1], b[2], b[3]);
          ctx.stroke();
        }
      } else {
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1]);
        for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
        ctx.stroke();
      }
      ctx.restore();
      return;
    }

    // Build clip region for filled tape pattern
    const b = tapeBounds(t);
    if (!b) { ctx.restore(); return; }
    if (mode === "rectangle") {
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(b[0], b[1], b[2], b[3], TAPE_CORNER);
      else ctx.rect(b[0], b[1], b[2], b[3]);
      ctx.fillStyle = rgbaStr(baseCol);
      ctx.fill();
      ctx.clip();
    } else {
      ctx.strokeStyle = rgbaStr(baseCol);
      ctx.lineWidth = w;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
      ctx.stroke();
      // Clip pattern roughly inside tape bounds
      ctx.beginPath();
      ctx.rect(b[0], b[1], b[2], b[3]);
      ctx.clip();
    }

    const pat = t.pattern || "solid";
    if (pat === "stripes") {
      ctx.strokeStyle = printCol;
      ctx.lineWidth = TAPE_STRIPE_BAND;
      const diag = b[2] + b[3];
      ctx.beginPath();
      for (let d = -b[3]; d < diag; d += TAPE_STRIPE_PITCH) {
        ctx.moveTo(b[0] + d, b[1] + b[3]);
        ctx.lineTo(b[0] + d + b[3], b[1]);
      }
      ctx.stroke();
    } else if (pat === "dots") {
      ctx.fillStyle = printCol;
      ctx.beginPath();
      for (let y = b[1] + TAPE_DOT_PITCH / 2; y < b[1] + b[3]; y += TAPE_DOT_PITCH) {
        for (let x = b[0] + TAPE_DOT_PITCH / 2; x < b[0] + b[2]; x += TAPE_DOT_PITCH) {
          ctx.moveTo(x + TAPE_DOT_RADIUS, y);
          ctx.arc(x, y, TAPE_DOT_RADIUS, 0, Math.PI * 2);
        }
      }
      ctx.fill();
    } else if (pat === "grid") {
      ctx.strokeStyle = printCol;
      ctx.lineWidth = TAPE_GRID_LINE;
      ctx.beginPath();
      for (let x = b[0]; x < b[0] + b[2]; x += TAPE_GRID_PITCH) {
        ctx.moveTo(x, b[1]);
        ctx.lineTo(x, b[1] + b[3]);
      }
      for (let y = b[1]; y < b[1] + b[3]; y += TAPE_GRID_PITCH) {
        ctx.moveTo(b[0], y);
        ctx.lineTo(b[0] + b[2], y);
      }
      ctx.stroke();
    }
    ctx.restore();
  }

  // --- ImageItem (with orientation + flip + part crop) ---
  function drawImageItem(ctx, item, imageCache, onLoaded) {
    const r = item.rect;
    if (!r) return;
    const imgObj = imageCache.get(item.asset);
    if (!imgObj) {
      if (onLoaded) onLoaded(item.asset);
      ctx.save();
      ctx.strokeStyle = "rgba(128,128,128,0.35)";
      ctx.setLineDash([5, 4]);
      ctx.strokeRect(r[0], r[1], r[2], r[3]);
      ctx.restore();
      return;
    }
    if (!imgObj.complete || imgObj.naturalWidth === 0) return;

    ctx.save();
    const cx = r[0] + r[2] / 2, cy = r[1] + r[3] / 2;
    ctx.translate(cx, cy);
    let rot = Number(item.angle || 0);
    if (item.orientation) {
      const o = Number(item.orientation);
      if (Math.abs(o) > 7) rot += (o * Math.PI) / 180; // degrees (90/180/270)
      else if (o === 1 || o === 2 || o === 3) rot += (o * Math.PI) / 2; // quarter turns
      else rot += o;
    }
    if (rot) ctx.rotate(rot);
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

  // --- AudioPill Canvas Renderer & Hit Tester ---
  function formatMs(ms) {
    const total = Math.max(0, Math.floor((ms || 0) / 1000));
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function audioPillGeom(item) {
    const r = item.rect || [0, 0, 220, 64];
    const [x, y, w, h] = r;
    const discD = h * AUDIO_DISC;
    const discCx = x + h * AUDIO_PAD_LEFT + discD * 0.5;
    const discCy = y + h * 0.5;
    const textX = x + h * (AUDIO_PAD_LEFT + AUDIO_DISC + AUDIO_DISC_GAP);
    const textRight = x + w - h * AUDIO_PAD_RIGHT;
    const waveX = textX;
    const waveW = Math.max(10, textRight - waveX);
    const waveY = y + h * AUDIO_WAVE_Y;
    const waveH = h * AUDIO_WAVE_H;
    return { x, y, w, h, discD, discCx, discCy, textX, textRight, waveX, waveW, waveY, waveH };
  }

  function audioPillHit(item, px, py) {
    if (!item || !item.rect) return null;
    const g = audioPillGeom(item);
    if (px < g.x || px > g.x + g.w || py < g.y || py > g.y + g.h) return null;
    if (Math.hypot(px - g.discCx, py - g.discCy) <= g.discD * 0.62) {
      return { zone: "disc", ratio: 0 };
    }
    if (px >= g.waveX && px <= g.waveX + g.waveW && py >= g.waveY - g.waveH * 0.3 && py <= g.waveY + g.waveH) {
      return { zone: "wave", ratio: clamp((px - g.waveX) / g.waveW, 0, 1) };
    }
    return { zone: "body", ratio: 0 };
  }

  function drawAudioPill(ctx, item, playbackState) {
    if (!item || !item.rect) return;
    const g = audioPillGeom(item);
    const look = _audioLook;
    const durMs = Number(item.duration_ms || item.rec_ms || 0);
    const isThis = playbackState && playbackState.asset === item.asset;
    const playing = isThis && playbackState.playing;
    const progress = isThis && playbackState.duration > 0
      ? clamp(playbackState.currentTime / playbackState.duration, 0, 1)
      : 0;

    ctx.save();
    // Pill body
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(g.x, g.y, g.w, g.h, g.h * 0.5);
    else ctx.rect(g.x, g.y, g.w, g.h);
    ctx.fillStyle = look.body;
    ctx.fill();
    ctx.strokeStyle = look.border;
    ctx.lineWidth = Math.max(1, g.h * 0.02);
    ctx.stroke();

    // Play/Pause disc
    ctx.beginPath();
    ctx.arc(g.discCx, g.discCy, g.discD * 0.5, 0, Math.PI * 2);
    ctx.fillStyle = look.disc;
    ctx.fill();

    ctx.fillStyle = look.glyph;
    const gr = g.discD * 0.19;
    if (playing) {
      const bw = gr * 0.45;
      ctx.fillRect(g.discCx - gr * 0.72, g.discCy - gr, bw, gr * 2);
      ctx.fillRect(g.discCx + gr * 0.27, g.discCy - gr, bw, gr * 2);
    } else {
      ctx.beginPath();
      ctx.moveTo(g.discCx - gr * 0.55, g.discCy - gr);
      ctx.lineTo(g.discCx + gr * 0.95, g.discCy);
      ctx.lineTo(g.discCx - gr * 0.55, g.discCy + gr);
      ctx.closePath();
      ctx.fill();
    }

    // Name & time row
    const nameStr = String(item.name || "Recording");
    const timeStr = isThis && playbackState.duration > 0
      ? `${formatMs(playbackState.currentTime * 1000)} / ${formatMs(playbackState.duration * 1000)}`
      : formatMs(durMs);

    const timeSize = Math.max(9, g.h * AUDIO_TIME_LINE);
    ctx.font = `600 ${timeSize}px Inter, system-ui, sans-serif`;
    const timeW = ctx.measureText(timeStr).width;
    ctx.fillStyle = playing ? look.timeActive : look.time;
    ctx.textAlign = "right";
    ctx.textBaseline = "top";
    ctx.fillText(timeStr, g.textRight, g.y + g.h * AUDIO_ROW_TOP);

    const nameSize = Math.max(10, g.h * AUDIO_NAME_LINE);
    ctx.font = `600 ${nameSize}px Inter, system-ui, sans-serif`;
    ctx.fillStyle = look.name;
    ctx.textAlign = "left";
    const maxNameW = Math.max(20, g.textRight - g.textX - timeW - g.h * AUDIO_NAME_TIME_GAP);
    ctx.fillText(nameStr, g.textX, g.y + g.h * AUDIO_ROW_TOP, maxNameW);

    // Waveform peaks bars
    const peaks = Array.isArray(item.peaks) && item.peaks.length > 0
      ? item.peaks
      : [0.3, 0.55, 0.4, 0.8, 0.6, 0.35, 0.72, 0.5, 0.9, 0.45, 0.65, 0.3, 0.5, 0.7, 0.4, 0.25];
    const barW = Math.max(1.5, g.h * AUDIO_BAR_W);
    const barGap = Math.max(1.0, g.h * AUDIO_BAR_GAP);
    const step = barW + barGap;
    const numBars = Math.max(4, Math.floor(g.waveW / step));
    const midY = g.waveY + g.waveH * 0.1;

    for (let i = 0; i < numBars; i++) {
      const pIdx = Math.min(peaks.length - 1, Math.floor((i / numBars) * peaks.length));
      const amp = clamp(Number(peaks[pIdx]) || 0.2, 0, 1);
      const bh = Math.max(g.h * AUDIO_BAR_MIN, g.waveH * amp);
      const bx = g.waveX + i * step;
      const frac = i / numBars;
      ctx.fillStyle = isThis ? (frac <= progress ? look.barPlayed : look.barPending) : look.bar;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(bx, midY - bh * 0.5, barW, bh, barW * 0.5);
      else ctx.rect(bx, midY - bh * 0.5, barW, bh);
      ctx.fill();
    }
    ctx.restore();
  }

  // --- Bookmark Corner Notched Ribbon ---
  function drawBookmarkCorner(ctx, pageW, dpi) {
    const sc = (dpi || 150) / 160;
    const rw = BM_RIBBON_W_DP * sc * 1.4;
    const rh = BM_RIBBON_H_DP * sc * 1.4;
    const inset = BM_RIBBON_INSET_DP * sc * 1.4;
    const notch = BM_RIBBON_NOTCH_DP * sc * 1.4;
    const x = pageW - inset - rw;
    ctx.save();
    ctx.fillStyle = _audioLook.disc || "#ff6b9a";
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x + rw, 0);
    ctx.lineTo(x + rw, rh);
    ctx.lineTo(x + rw * 0.5, rh - notch);
    ctx.lineTo(x, rh);
    ctx.closePath();
    ctx.fill();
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
        const l = q.left * scale, t = q.top * scale, r = q.right * scale, b = q.bottom * scale;
        if (m.type === "highlight") {
          ctx.globalAlpha = clamp(Number(m.intensity || 0.35), 0.15, 0.65);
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

  // --- Layer ordering: fill -> flow -> images -> shapes -> text -> strokes -> tape -> audio ---
  function renderPageItems(ctx, doc, page, items, opts) {
    const o = opts || {};
    const paperMode = effectivePaperMode(o.paperTheme || "auto", o.appTheme || "dark");
    const adaptInk = Boolean(o.adaptInk);
    const layers = o.layers || {};
    const show = (k) => layers[k] !== false;

    const list = Array.isArray(items) ? items : [];
    const fills = [];
    const rest = [];
    for (const it of list) {
      if (it && it.kind === "fill") fills.push(it);
      else rest.push(it);
    }

    if (show("shapes")) {
      for (const it of fills) drawShape(ctx, it, paperMode, adaptInk);
    }

    if (typeof o.drawFlowCallback === "function") {
      o.drawFlowCallback(ctx, paperMode);
    }

    for (const item of rest) {
      if (!item) continue;
      switch (item.kind) {
        case "image":
          if (show("images")) drawImageItem(ctx, item, o.imageCache, o.requestAsset);
          break;
        case "shape":
        case "glyphs":
          if (show("shapes")) drawShape(ctx, item, paperMode, adaptInk);
          break;
        case "text":
          if (show("text")) drawTextItem(ctx, item, paperMode, adaptInk);
          break;
        case "stroke":
          if (show("ink")) drawStroke(ctx, item, paperMode, adaptInk);
          break;
        case "tape":
          if (show("tape")) drawTape(ctx, item);
          break;
        case "audio":
          drawAudioPill(ctx, item, o.audioState);
          break;
        default:
          break;
      }
    }
  }

  // --- Rich Flow HTML (for sidebar Text Flow tab) ---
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
        if (r.link) html = `<a href="${escapeHtml(r.link)}" target="_blank" rel="noopener">${html}</a>`;
        return html;
      })
      .join("");
  }

  function renderFlowHtml(flow) {
    if (!flow || !Array.isArray(flow.blocks) || flow.blocks.length === 0) return "";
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
          const prefix = b.list === "check" ? (b.checked ? "☑ " : "☐ ") : "• ";
          return `<div style="margin-left:${14 + (b.indent || 0) * 16}px">${prefix}${inner}</div>`;
        }
        return `<p style="text-align:${b.align || "left"};margin-left:${(b.indent || 0) * 16}px">${inner}</p>`;
      })
      .join("");
  }

  // Render text flow directly on canvas page 0 when a page has flow blocks
  function renderFlowOnPage(ctx, flow, page, paperMode, dpi) {
    if (!flow || !Array.isArray(flow.blocks) || flow.blocks.length === 0) return;
    const mm = (dpi || 150) / 25.4;
    const m = flow.margins_mm || { left: 16, top: 16, right: 16, bottom: 16 };
    const x0 = m.left * mm;
    let y = m.top * mm;
    const maxW = Math.max(120, page.width - (m.left + m.right) * mm);
    const defaultPx = ((Number(flow.default_size_pt || 11) * (dpi || 150)) / 72);
    const defaultColor = flow.default_color
      ? rgbaStr(flow.default_color)
      : paperMode === "light" ? "#1a1726" : "#ece8f1";

    ctx.save();
    ctx.textBaseline = "top";
    for (const b of flow.blocks) {
      if (b.kind === "table") {
        y += defaultPx * 0.6;
        continue;
      }
      const txt = (b.runs || []).map((r) => r.text || "").join("");
      if (!txt.trim()) { y += defaultPx * 0.9; continue; }
      const scale = b.heading === 1 ? 1.65 : b.heading === 2 ? 1.35 : b.heading >= 3 ? 1.15 : 1;
      const px = defaultPx * scale;
      ctx.font = `${b.heading > 0 ? "700 " : ""}${px}px ${fontStack(flow.default_face)}`;
      ctx.fillStyle = defaultColor;
      const indentX = x0 + (b.indent || 0) * 20;
      const words = txt.split(/\s+/);
      let line = "";
      for (const word of words) {
        const test = line ? `${line} ${word}` : word;
        if (ctx.measureText(test).width > maxW - (indentX - x0) && line) {
          ctx.fillText(line, indentX, y);
          y += px * 1.36;
          line = word;
        } else line = test;
      }
      if (line) {
        ctx.fillText(line, indentX, y);
        y += px * 1.48;
      }
      if (y > page.height - m.bottom * mm) break;
    }
    ctx.restore();
  }

  window.XNotesRenderer = {
    PDF_FILTER_PRESETS,
    effectivePaperMode,
    paperColors,
    resolvePageStyle,
    buildPdfFilterMatrix,
    applyPdfFilterToCanvas,
    drawRuling,
    drawMargins,
    drawInfiniteRuling,
    drawTemplate,
    buildStrokeGeometry,
    drawStroke,
    drawMarkups,
    drawAudioPill,
    audioPillHit,
    drawBookmarkCorner,
    setAudioLook,
    getAudioLook,
    tapeHitTest,
    renderPageItems,
    renderFlowHtml,
    renderFlowOnPage,
    rgbaStr,
  };
})();
