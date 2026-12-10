(function () {
  "use strict";

  const R = window.XNotesRenderer;

  const state = {
    localToken: "",
    notesDir: "",
    files: [],
    currentFolder: "",
    search: "",
    kindFilter: "all",
    sortBy: "modified",
    viewMode: "grid",
    onlyConflicts: false,
    theme: "dark",
    paperTheme: "auto",

    // Viewer state
    openDoc: null,
    openRelPath: "",
    zoom: 0.72,
    tool: "pan", // pan | pen | highlighter | text
    pendingAnnotations: {}, // pageIndex -> [item, ...]
    imageCache: new Map(),
    pdfPageCache: new Map(),
    pageRenderers: [],

    // Infinite canvas state
    infPanX: 0,
    infPanY: 0,
    infZoom: 0.7,
    ws: null,
    isClientConfigured: false,
  };

  const $ = (id) => document.getElementById(id);

  function showToast(msg, ms = 2600) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(t._timer);
    t._timer = setTimeout(() => t.classList.add("hidden"), ms);
  }

  async function apiGet(url) {
    const res = await fetch(url, {
      headers: { "X-Local-Token": state.localToken },
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  }

  async function apiPost(url, body) {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Local-Token": state.localToken,
      },
      body: JSON.stringify(body || {}),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function formatSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatDate(ts) {
    if (!ts) return "";
    const d = new Date(ts * 1000);
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  // --- Explorer ---

  async function loadLibrary() {
    const data = await apiGet("/api/local/library");
    state.files = data.files || [];
    state.notesDir = data.notes_dir || "";
    state.isClientConfigured = Boolean(data.client_configured);
    $("workspace-path-label").textContent = state.notesDir;
    $("workspace-stats-label").textContent = `${state.files.length} documents · ${formatSize(
      state.files.reduce((a, b) => a + (b.size || 0), 0)
    )}`;
    $("btn-sync-now").classList.toggle("hidden", !state.isClientConfigured);
    renderFolderTree();
    renderFiles();
    updateCloudStatusPill(data.cloud_summary);
  }

  function updateCloudStatusPill(summary) {
    if (!summary) return;
    const dot = $("cloud-dot");
    const lbl = $("cloud-label");
    if (summary.tailscale_ip) {
      dot.classList.remove("offline");
      lbl.textContent = `Tailscale · ${summary.tailscale_ip}`;
    } else if (summary.lan_ip) {
      dot.classList.remove("offline");
      lbl.textContent = `Wi-Fi LAN · ${summary.lan_ip}`;
    } else {
      dot.classList.add("offline");
      lbl.textContent = "Local Only";
    }
  }

  function renderFolderTree() {
    const folders = new Set([""]);
    for (const f of state.files) {
      const parts = f.rel_path.split("/");
      parts.pop();
      let acc = "";
      for (const p of parts) {
        acc = acc ? `${acc}/${p}` : p;
        folders.add(acc);
      }
    }
    const sorted = Array.from(folders).sort((a, b) => a.localeCompare(b));
    const tree = $("folder-tree");
    tree.innerHTML = "";
    for (const folder of sorted) {
      const count =
        folder === ""
          ? state.files.length
          : state.files.filter((f) => f.rel_path.startsWith(folder + "/")).length;
      const div = document.createElement("div");
      div.className = "folder-item" + (state.currentFolder === folder && !state.onlyConflicts ? " active" : "");
      div.innerHTML = `<span>${folder === "" ? "📁 All Notes" : "📂 " + folder}</span><span class="muted-small">${count}</span>`;
      div.onclick = () => {
        state.currentFolder = folder;
        state.onlyConflicts = false;
        renderFolderTree();
        renderFiles();
      };
      tree.appendChild(div);
    }
  }

  function filteredFiles() {
    const q = state.search.trim().toLowerCase();
    let list = state.files.filter((f) => {
      if (state.onlyConflicts) return f.rel_path.includes("(conflict ");
      if (state.currentFolder) {
        if (!f.rel_path.startsWith(state.currentFolder + "/")) return false;
      }
      if (state.kindFilter !== "all" && f.kind !== state.kindFilter) return false;
      if (q && !f.rel_path.toLowerCase().includes(q)) return false;
      return true;
    });
    list.sort((a, b) => {
      if (state.sortBy === "name") return a.name.localeCompare(b.name);
      if (state.sortBy === "size") return (b.size || 0) - (a.size || 0);
      return (b.modified || 0) - (a.modified || 0);
    });
    return list;
  }

  function renderFiles() {
    const conflicts = state.files.filter((f) => f.rel_path.includes("(conflict "));
    const banner = $("conflict-banner");
    if (conflicts.length > 0) {
      banner.classList.remove("hidden");
      $("conflict-banner-text").textContent = `${conflicts.length} sync conflict copy(ies) detected — both versions safely kept.`;
    } else {
      banner.classList.add("hidden");
    }

    const list = filteredFiles();
    const container = $("notes-container");
    const empty = $("empty-state");
    container.innerHTML = "";
    container.className = state.viewMode === "grid" ? "notes-grid" : "notes-list";

    if (list.length === 0) {
      empty.classList.remove("hidden");
      return;
    }
    empty.classList.add("hidden");

    for (const f of list) {
      const el = document.createElement("div");
      const badgeLabel = f.xnotes_pdf ? "XNOTES PDF" : f.ext.toUpperCase();
      const pageLabel = f.kind === "canvas" ? "Canvas" : `${f.pages || 1} pg`;
      if (state.viewMode === "grid") {
        el.className = "note-card";
        el.innerHTML = `
          <div class="note-thumb">
            <div class="kind-icon">${f.kind === "canvas" ? "∞" : f.kind === "pdf" ? "PDF" : "✎"}</div>
            <div class="page-pill">${pageLabel}</div>
          </div>
          <div class="note-title" title="${f.rel_path}">${f.stem}</div>
          <div class="note-meta">
            <span>${badgeLabel}</span>
            <span>${formatSize(f.size)}</span>
          </div>
          <div class="note-meta">
            <span>${formatDate(f.modified)}</span>
          </div>
        `;
      } else {
        el.className = "note-row";
        el.innerHTML = `
          <div class="note-title">${f.rel_path}</div>
          <span class="badge">${badgeLabel}</span>
          <span class="muted-small">${pageLabel}</span>
          <span class="muted-small">${formatDate(f.modified)}</span>
          <span class="muted-small">${formatSize(f.size)}</span>
        `;
      }
      el.onclick = () => openDocument(f.rel_path);
      container.appendChild(el);
    }
  }

  // --- Viewer ---

  async function openDocument(relPath) {
    try {
      const doc = await apiGet(`/api/local/document?path=${encodeURIComponent(relPath)}`);
      state.openDoc = doc;
      state.openRelPath = relPath;
      state.pendingAnnotations = {};
      state.imageCache.clear();
      state.pdfPageCache.clear();
      state.pageRenderers = [];

      $("explorer-view").classList.add("hidden");
      $("viewer-view").classList.remove("hidden");
      $("btn-back-explorer").classList.remove("hidden");
      $("brand-title").classList.add("hidden");
      $("doc-title-bar").classList.remove("hidden");
      $("viewer-toolbar").classList.remove("hidden");
      $("doc-title-text").textContent = doc.title || relPath;
      $("doc-kind-badge").textContent = doc.source_kind || doc.format || "xnote";
      $("doc-dirty-dot").classList.add("hidden");
      $("btn-save-edits").classList.add("hidden");

      setTool("pan");

      if (doc.format === "xcanvas") {
        openInfiniteCanvas(doc);
      } else {
        openPagedDocument(doc);
      }
    } catch (err) {
      showToast(`Could not open note: ${err.message}`);
    }
  }

  function closeViewer() {
    state.openDoc = null;
    state.openRelPath = "";
    state.pendingAnnotations = {};
    $("viewer-view").classList.add("hidden");
    $("explorer-view").classList.remove("hidden");
    $("btn-back-explorer").classList.add("hidden");
    $("brand-title").classList.remove("hidden");
    $("doc-title-bar").classList.add("hidden");
    $("viewer-toolbar").classList.add("hidden");
    $("waypoints-select").classList.add("hidden");
    loadLibrary();
  }

  function setTool(tool) {
    state.tool = tool;
    document.querySelectorAll(".tool-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tool === tool);
    });
    const stage = $("viewer-stage");
    stage.style.cursor = tool === "pan" ? "default" : tool === "text" ? "text" : "crosshair";
  }

  function hexToRgba(hex, alpha = 255) {
    const clean = hex.replace("#", "");
    return {
      r: parseInt(clean.slice(0, 2), 16) || 0,
      g: parseInt(clean.slice(2, 4), 16) || 0,
      b: parseInt(clean.slice(4, 6), 16) || 0,
      a: alpha,
    };
  }

  function hasPendingEdits() {
    return Object.values(state.pendingAnnotations).some((arr) => arr && arr.length > 0);
  }

  function markDirty() {
    const dirty = hasPendingEdits();
    $("doc-dirty-dot").classList.toggle("hidden", !dirty);
    $("btn-save-edits").classList.toggle("hidden", !dirty);
  }

  async function savePendingAnnotations() {
    if (!state.openDoc || !hasPendingEdits()) return;
    try {
      await apiPost("/api/local/annotate", {
        path: state.openRelPath,
        pages: state.pendingAnnotations,
      });
      state.pendingAnnotations = {};
      markDirty();
      showToast("Saved & queued for delta sync");
      await openDocument(state.openRelPath);
      if (state.isClientConfigured) {
        apiPost("/api/local/sync-now", {}).catch(() => {});
      }
    } catch (err) {
      showToast(`Save failed: ${err.message}`);
    }
  }

  function openPagedDocument(doc) {
    $("canvas-stage").classList.add("hidden");
    $("pages-scroll").classList.remove("hidden");
    $("waypoints-select").classList.add("hidden");
    $("viewer-sidebar").classList.remove("hidden");

    // Populate sidebar pages & bookmarks & flow
    const pagesPanel = $("tab-pages");
    pagesPanel.innerHTML = "";
    (doc.pages || []).forEach((pg, idx) => {
      const row = document.createElement("div");
      row.className = "thumb-item";
      row.innerHTML = `<span>Page ${idx + 1}</span><span class="muted-small">${Math.round(pg.width)}×${Math.round(pg.height)}</span>`;
      row.onclick = () => {
        const el = document.getElementById(`page-wrap-${idx}`);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      };
      pagesPanel.appendChild(row);
    });

    const bmPanel = $("tab-bookmarks");
    bmPanel.innerHTML = "";
    const bms = doc.bookmarks || [];
    if (bms.length === 0) {
      bmPanel.innerHTML = `<div class="muted-small">No bookmarks in this note.</div>`;
    } else {
      bms.forEach((bm) => {
        const row = document.createElement("div");
        row.className = "thumb-item";
        row.innerHTML = `<span>🔖 ${bm.label || "Page " + (bm.page + 1)}</span><span class="muted-small">p.${bm.page + 1}</span>`;
        row.onclick = () => {
          const el = document.getElementById(`page-wrap-${bm.page}`);
          if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
        };
        bmPanel.appendChild(row);
      });
    }

    const flowPanel = $("tab-flow");
    const flowHtml = R.renderFlowHtml(doc.flow);
    flowPanel.innerHTML = flowHtml || `<div class="muted-small">No rich text flow in this note.</div>`;

    renderPagedScroll();
  }

  function renderPagedScroll() {
    const doc = state.openDoc;
    if (!doc || doc.format === "xcanvas") return;
    const scroll = $("pages-scroll");
    scroll.innerHTML = "";
    state.pageRenderers = [];
    $("zoom-label").textContent = `${Math.round(state.zoom * 100)}%`;

    if (doc.flow && doc.flow.blocks && doc.flow.blocks.length > 0) {
      const sheet = document.createElement("div");
      sheet.className = "flow-sheet";
      sheet.innerHTML = R.renderFlowHtml(doc.flow);
      scroll.appendChild(sheet);
    }

    const pages = doc.pages || [];
    pages.forEach((pg, pageIdx) => {
      const wCss = Math.max(120, Math.round(pg.width * state.zoom));
      const hCss = Math.max(120, Math.round(pg.height * state.zoom));
      const wrap = document.createElement("div");
      wrap.className = "page-wrapper";
      wrap.id = `page-wrap-${pageIdx}`;
      wrap.style.width = `${wCss}px`;
      wrap.style.height = `${hCss}px`;

      const canvas = document.createElement("canvas");
      canvas.className = "page-canvas";
      canvas.style.width = `${wCss}px`;
      canvas.style.height = `${hCss}px`;

      const overlay = document.createElement("div");
      overlay.className = "page-overlay";

      // Audio interactive pills
      (pg.items || []).forEach((item) => {
        if (item.kind === "audio" && item.rect) {
          const chip = document.createElement("button");
          chip.className = "interactive-item audio-chip";
          chip.style.left = `${item.rect[0] * state.zoom}px`;
          chip.style.top = `${item.rect[1] * state.zoom}px`;
          const secs = Math.round((item.duration_ms || 0) / 1000);
          chip.textContent = `▶ ${item.name || "Audio"} (${secs}s)`;
          chip.onclick = (ev) => {
            ev.stopPropagation();
            playAudioAsset(item.asset, item.name || "Recording");
          };
          overlay.appendChild(chip);
        }
      });

      const drawThisPage = () => {
        const dpr = window.devicePixelRatio || 1;
        canvas.width = Math.round(wCss * dpr);
        canvas.height = Math.round(hCss * dpr);
        const ctx = canvas.getContext("2d");
        ctx.setTransform(dpr * state.zoom, 0, 0, dpr * state.zoom, 0, 0);

        const pc = R.paperColors(doc, pg, state.paperTheme, state.theme);
        ctx.fillStyle = pc.bg;
        ctx.fillRect(0, 0, pg.width, pg.height);
        R.drawRuling(ctx, pg.width, pg.height, pc.template, pc.patternColor, pc.spacing);

        // PDF page background if present (invert in dark/oled mode matching Android ViewSettings)
        if (pg.pdf_page !== null && pg.pdf_page !== undefined) {
          const pdfDpi = Math.min(300, Math.max(150, Math.round(150 * state.zoom)));
          const key = `${pg.pdf_page}@${pdfDpi}`;
          const cached = state.pdfPageCache.get(key);
          if (cached && cached.complete && cached.naturalWidth > 0) {
            ctx.save();
            if (pc.mode === "dark" || pc.mode === "oled") {
              ctx.filter = "invert(0.95) hue-rotate(180deg)";
            }
            if (pg.pdf_turn) {
              ctx.translate(pg.width / 2, pg.height / 2);
              ctx.rotate((pg.pdf_turn * Math.PI) / 2);
              const swap = pg.pdf_turn % 2 === 1;
              const dw = swap ? pg.height : pg.width;
              const dh = swap ? pg.width : pg.height;
              ctx.drawImage(cached, -dw / 2, -dh / 2, dw, dh);
            } else {
              ctx.drawImage(cached, 0, 0, pg.width, pg.height);
            }
            ctx.restore();
          } else if (!cached) {
            const img = new Image();
            state.pdfPageCache.set(key, img);
            img.onload = () => drawThisPage();
            img.src = `/api/local/pdf-page?path=${encodeURIComponent(state.openRelPath)}&page=${pg.pdf_page}&dpi=${pdfDpi}&token=${encodeURIComponent(state.localToken)}`;
          }
        }

        // XFDF markups
        const pageMarkups = (doc.markups && doc.markups[String(pageIdx)]) || [];
        R.drawMarkups(ctx, pageMarkups, doc.dpi || 150);

        const allItems = [...(pg.items || []), ...(state.pendingAnnotations[pageIdx] || [])];
        R.renderPageItems(ctx, doc, pg, allItems, {
          paperTheme: state.paperTheme,
          appTheme: state.theme,
          imageCache: state.imageCache,
          requestAsset: (assetName) => {
            if (state.imageCache.has(assetName)) return;
            const im = new Image();
            state.imageCache.set(assetName, im);
            im.onload = () => drawThisPage();
            im.src = `/api/local/asset?path=${encodeURIComponent(state.openRelPath)}&asset=${encodeURIComponent(assetName)}&token=${encodeURIComponent(state.localToken)}`;
          },
        });
      };

      // Pointer handlers: Tape peeling in pan mode + Pen/Highlighter/Text in edit mode
      let drawingStroke = null;
      canvas.addEventListener("pointerdown", (ev) => {
        const rect = canvas.getBoundingClientRect();
        const x = (ev.clientX - rect.left) / state.zoom;
        const y = (ev.clientY - rect.top) / state.zoom;

        if (state.tool === "pan") {
          // Check tape hit-test
          const tapes = (pg.items || []).filter((it) => it.kind === "tape" && it.points && it.points.length >= 2);
          for (let i = tapes.length - 1; i >= 0; i--) {
            const t = tapes[i];
            const half = (t.width || 32) / 2 + 12;
            const xs = t.points.map((p) => p[0]);
            const ys = t.points.map((p) => p[1]);
            if (
              x >= Math.min(...xs) - half &&
              x <= Math.max(...xs) + half &&
              y >= Math.min(...ys) - half &&
              y <= Math.max(...ys) + half
            ) {
              t._peeled = !t._peeled;
              drawThisPage();
              return;
            }
          }
          return;
        }

        if (state.tool === "text") {
          const txt = window.prompt("Enter note text:");
          if (txt && txt.trim()) {
            const list = (state.pendingAnnotations[pageIdx] = state.pendingAnnotations[pageIdx] || []);
            list.push({
              kind: "text",
              pos: [x, y],
              width: Math.max(240, pg.width - x - 60),
              text: txt.trim(),
              rgba: hexToRgba($("ink-color").value, 255),
              point_size: 13.0,
              auto_color: true,
            });
            markDirty();
            drawThisPage();
          }
          return;
        }

        if (state.tool === "pen" || state.tool === "highlighter") {
          canvas.setPointerCapture(ev.pointerId);
          const isHl = state.tool === "highlighter";
          drawingStroke = {
            kind: "stroke",
            tool: isHl ? "highlighter" : "pen",
            config: {
              base_width: isHl ? 24.0 : 4.0,
              pressure_enabled: !isHl,
              pressure_min_factor: 0.4,
              direction_strength: 0.0,
              rgba: hexToRgba($("ink-color").value, 255),
              highlighter_alpha: 0.35,
            },
            samples: [[Math.round(x * 100) / 100, Math.round(y * 100) / 100, ev.pressure || 0.7]],
          };
          const list = (state.pendingAnnotations[pageIdx] = state.pendingAnnotations[pageIdx] || []);
          list.push(drawingStroke);
          markDirty();
          drawThisPage();
        }
      });

      canvas.addEventListener("pointermove", (ev) => {
        if (!drawingStroke) return;
        const rect = canvas.getBoundingClientRect();
        const x = (ev.clientX - rect.left) / state.zoom;
        const y = (ev.clientY - rect.top) / state.zoom;
        drawingStroke.samples.push([Math.round(x * 100) / 100, Math.round(y * 100) / 100, ev.pressure || 0.7]);
        drawThisPage();
      });

      const finishStroke = () => {
        drawingStroke = null;
      };
      canvas.addEventListener("pointerup", finishStroke);
      canvas.addEventListener("pointercancel", finishStroke);

      wrap.appendChild(canvas);
      wrap.appendChild(overlay);
      scroll.appendChild(wrap);
      state.pageRenderers.push({ wrap, draw: drawThisPage, rendered: false });
    });

    // Lazy observe visible pages
    const obs = new IntersectionObserver(
      (entries) => {
        for (const ent of entries) {
          if (ent.isIntersecting) {
            const found = state.pageRenderers.find((r) => r.wrap === ent.target);
            if (found && !found.rendered) {
              found.rendered = true;
              found.draw();
            }
          }
        }
      },
      { root: scroll, rootMargin: "300px" }
    );
    state.pageRenderers.forEach((r) => obs.observe(r.wrap));
  }

  function openInfiniteCanvas(doc) {
    $("pages-scroll").classList.add("hidden");
    $("canvas-stage").classList.remove("hidden");
    $("viewer-sidebar").classList.add("hidden");

    const wpSel = $("waypoints-select");
    const wps = doc.waypoints || [];
    if (wps.length > 0) {
      wpSel.classList.remove("hidden");
      wpSel.innerHTML = `<option value="">Waypoints (${wps.length})</option>`;
      wps.forEach((wp, i) => {
        const opt = document.createElement("option");
        opt.value = String(i);
        opt.textContent = wp.name || `Waypoint ${i + 1}`;
        wpSel.appendChild(opt);
      });
    } else {
      wpSel.classList.add("hidden");
    }

    const v = doc.view || { x: 0, y: 0, zoom: 0.75 };
    state.infPanX = Number(v.x || 0);
    state.infPanY = Number(v.y || 0);
    state.infZoom = Number(v.zoom || 0.75);
    renderInfiniteCanvas();
  }

  function renderInfiniteCanvas() {
    const doc = state.openDoc;
    if (!doc || doc.format !== "xcanvas") return;
    const canvas = $("infinite-canvas");
    const stage = $("canvas-stage");
    const w = stage.clientWidth || 900;
    const h = stage.clientHeight || 650;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    $("zoom-label").textContent = `${Math.round(state.infZoom * 100)}%`;

    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const bgObj = doc.background || {};
    const mode = R.effectivePaperMode(state.paperTheme, state.theme);
    ctx.fillStyle =
      mode === "oled"
        ? "#000000"
        : mode === "dark"
        ? "#181c24"
        : bgObj.paper_color && state.paperTheme === "original"
        ? R.rgbaStr(bgObj.paper_color)
        : "#ffffff";
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.scale(state.infZoom, state.infZoom);
    ctx.translate(-state.infPanX, -state.infPanY);

    R.drawInfiniteRuling(
      ctx,
      state.infPanX,
      state.infPanY,
      w / state.infZoom,
      h / state.infZoom,
      state.infZoom,
      bgObj,
      mode
    );

    R.renderPageItems(ctx, doc, null, doc.items || [], {
      paperTheme: state.paperTheme,
      appTheme: state.theme,
      imageCache: state.imageCache,
      requestAsset: (assetName) => {
        if (state.imageCache.has(assetName)) return;
        const im = new Image();
        state.imageCache.set(assetName, im);
        im.onload = () => renderInfiniteCanvas();
        im.src = `/api/local/asset?path=${encodeURIComponent(state.openRelPath)}&asset=${encodeURIComponent(assetName)}&token=${encodeURIComponent(state.localToken)}`;
      },
    });
    ctx.restore();
  }

  function playAudioAsset(asset, title) {
    const dock = $("audio-dock");
    const player = $("audio-player");
    $("audio-dock-title").textContent = title;
    player.src = `/api/local/asset?path=${encodeURIComponent(state.openRelPath)}&asset=${encodeURIComponent(asset)}&token=${encodeURIComponent(state.localToken)}`;
    dock.classList.remove("hidden");
    player.play().catch(() => {});
  }

  // --- Cloud Modal ---

  async function refreshCloudModal() {
    const data = await apiGet("/api/local/cloud");
    const st = data.status;
    const pair = data.pairing;

    const ts = st.tailscale || {};
    const tsStatus = ts.running
      ? `<span style="color:var(--ok)">● Connected</span> (${ts.self_ips.join(", ")}${ts.self_dns_name ? " · " + ts.self_dns_name : ""})`
      : `<span style="color:var(--warn)">● Not connected</span> (${ts.error || "Tailscale off"})`;

    $("cloud-net-summary").innerHTML = `
      <div><strong>Device:</strong> ${st.device_name}</div>
      <div><strong>Tailscale:</strong> ${tsStatus}</div>
      <div><strong>Same Wi-Fi LAN IPs:</strong> ${(st.lan_ips || []).join(", ") || "None"}</div>
      <div><strong>Notes Folder:</strong> ${st.notes_dir}</div>
      <div><strong>Sync Port:</strong> ${st.port} · <strong>Seq:</strong> ${st.current_seq} · <strong>WS Clients:</strong> ${st.ws_clients}</div>
    `;

    $("pair-qr").innerHTML = pair.qr_svg || "";
    $("pair-code-value").textContent = pair.code;
    const urlLines = [];
    if (pair.tailscale_url) urlLines.push(`Tailscale: <code>${pair.tailscale_url}</code>`);
    if (pair.magic_dns_url) urlLines.push(`MagicDNS: <code>${pair.magic_dns_url}</code>`);
    (pair.lan_urls || []).forEach((u) => urlLines.push(`Wi-Fi LAN: <code>${u}</code>`));
    $("pair-urls").innerHTML = urlLines.join("<br>");

    const tsPeers = $("tailscale-peers");
    tsPeers.innerHTML = "";
    (ts.peers || []).forEach((p) => {
      const row = document.createElement("div");
      row.className = "peer-row";
      row.innerHTML = `
        <span>${p.online ? "🟢" : "⚪"} <strong>${p.hostname}</strong> (${p.os})</span>
        <span class="muted-small">${(p.ips || []).join(", ")}</span>
      `;
      tsPeers.appendChild(row);
    });
    if (!(ts.peers || []).length) {
      tsPeers.innerHTML = `<div class="muted-small">No Tailscale peers visible.</div>`;
    }

    const pairedList = $("paired-devices-list");
    pairedList.innerHTML = "";
    (st.paired_devices || []).forEach((d) => {
      const row = document.createElement("div");
      row.className = "peer-row";
      row.innerHTML = `
        <span><strong>${d.name}</strong> (${d.platform}) · seen ${formatDate(d.last_seen)}</span>
        <button class="icon-btn small" data-revoke="${d.device_id}">Revoke</button>
      `;
      row.querySelector("button").onclick = async () => {
        await apiPost("/api/local/revoke-device", { device_id: d.device_id });
        refreshCloudModal();
      };
      pairedList.appendChild(row);
    });
    if (!(st.paired_devices || []).length) {
      pairedList.innerHTML = `<div class="muted-small">No external devices paired yet.</div>`;
    }

    const disc = st.discovered_hubs || [];
    $("discovered-hubs-list").innerHTML = disc.length
      ? "Discovered on Wi-Fi: " +
        disc
          .map(
            (h) =>
              `<a href="#" class="pick-hub" data-url="http://${h.tailscale_ip || h.sender_ip}:${h.port}">${h.name} (${h.tailscale_ip || h.sender_ip}:${h.port})</a>`
          )
          .join(", ")
      : "No other hubs broadcasting on LAN.";
    document.querySelectorAll(".pick-hub").forEach((a) => {
      a.onclick = (e) => {
        e.preventDefault();
        $("remote-hub-url").value = a.dataset.url;
      };
    });

    $("client-sync-status").textContent = data.remote_hub_url
      ? `Paired to hub: ${data.remote_hub_url}`
      : "Currently acting as standalone Hub.";

    $("sync-events-log").innerHTML = (st.recent_events || [])
      .map((ev) => {
        const name = ev.entry ? ev.entry.path : ev.device || "";
        return `<div>[${formatDate(ev.ts)}] ${ev.type} ${name}</div>`;
      })
      .join("") || `<div class="muted-small">No sync activity yet.</div>`;
  }

  function connectWebSocket() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/api/v1/events?token=${encodeURIComponent(state.localToken)}`);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "change" || msg.type === "sync_complete") {
          loadLibrary();
          if (msg.entry && msg.entry.path === state.openRelPath && !hasPendingEdits()) {
            openDocument(state.openRelPath);
            showToast("Updated from sync");
          }
        }
      } catch (_) {}
    };
    ws.onclose = () => {
      setTimeout(connectWebSocket, 3000);
    };
    state.ws = ws;
  }

  function wireEvents() {
    $("btn-back-explorer").onclick = closeViewer;
    $("btn-refresh").onclick = () => loadLibrary().then(() => showToast("Rescanned folder"));
    $("search-input").oninput = (e) => {
      state.search = e.target.value;
      renderFiles();
    };
    $("sort-select").onchange = (e) => {
      state.sortBy = e.target.value;
      renderFiles();
    };
    document.querySelectorAll(".pill").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll(".pill").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.kindFilter = btn.dataset.kind;
        state.onlyConflicts = false;
        renderFiles();
      };
    });
    $("btn-filter-conflicts").onclick = () => {
      state.onlyConflicts = !state.onlyConflicts;
      renderFolderTree();
      renderFiles();
    };
    $("btn-view-mode").onclick = () => {
      state.viewMode = state.viewMode === "grid" ? "list" : "grid";
      $("btn-view-mode").textContent = state.viewMode === "grid" ? "Grid" : "List";
      renderFiles();
    };
    $("btn-theme-toggle").onclick = () => {
      state.theme = state.theme === "dark" ? "light" : "dark";
      document.body.className = `theme-${state.theme}`;
      if (state.openDoc) {
        if (state.openDoc.format === "xcanvas") renderInfiniteCanvas();
        else renderPagedScroll();
      }
    };

    // Modals
    document.querySelectorAll(".modal-close").forEach((b) => {
      b.onclick = () => $(b.dataset.close).classList.add("hidden");
    });
    $("btn-new-note").onclick = () => $("new-note-modal").classList.remove("hidden");
    $("btn-empty-new").onclick = () => $("new-note-modal").classList.remove("hidden");
    $("btn-create-note-confirm").onclick = async () => {
      try {
        const name = $("new-note-name").value.trim() || "Untitled";
        const folder = $("new-note-folder").value.trim();
        const pattern = $("new-note-pattern").value;
        const text = $("new-note-text").value;
        const res = await apiPost("/api/local/new-note", { name, folder, pattern, text });
        $("new-note-modal").classList.add("hidden");
        $("new-note-name").value = "";
        $("new-note-text").value = "";
        await loadLibrary();
        openDocument(res.rel_path);
      } catch (err) {
        showToast(`Failed: ${err.message}`);
      }
    };

    $("btn-cloud-modal").onclick = () => {
      $("cloud-modal").classList.remove("hidden");
      refreshCloudModal();
    };
    $("btn-new-pair-code").onclick = async () => {
      await apiPost("/api/local/new-pair-code", {});
      refreshCloudModal();
    };
    $("btn-connect-hub").onclick = async () => {
      try {
        const hub_url = $("remote-hub-url").value.trim();
        const code = $("remote-pair-code").value.trim();
        const res = await apiPost("/api/local/pair-remote", { hub_url, code });
        showToast(`Paired & synced (${res.report.pulled} pulled, ${res.report.pushed} pushed)`);
        await loadLibrary();
        refreshCloudModal();
      } catch (err) {
        showToast(`Pair failed: ${err.message}`);
      }
    };
    $("btn-sync-now").onclick = async () => {
      try {
        const res = await apiPost("/api/local/sync-now", {});
        const r = res.report;
        showToast(`Synced: ${r.pulled} pulled, ${r.pushed} pushed (${formatSize(r.bytes_saved_by_delta)} saved)`);
        loadLibrary();
      } catch (err) {
        showToast(`Sync failed: ${err.message}`);
      }
    };

    // Viewer controls
    document.querySelectorAll(".tool-btn").forEach((b) => {
      b.onclick = () => setTool(b.dataset.tool);
    });
    $("btn-save-edits").onclick = savePendingAnnotations;
    $("btn-zoom-in").onclick = () => {
      if (state.openDoc && state.openDoc.format === "xcanvas") {
        state.infZoom = Math.min(4.0, state.infZoom * 1.2);
        renderInfiniteCanvas();
      } else {
        state.zoom = Math.min(3.0, state.zoom * 1.15);
        renderPagedScroll();
      }
    };
    $("btn-zoom-out").onclick = () => {
      if (state.openDoc && state.openDoc.format === "xcanvas") {
        state.infZoom = Math.max(0.15, state.infZoom / 1.2);
        renderInfiniteCanvas();
      } else {
        state.zoom = Math.max(0.25, state.zoom / 1.15);
        renderPagedScroll();
      }
    };
    $("btn-zoom-fit").onclick = () => {
      if (!state.openDoc || state.openDoc.format === "xcanvas") return;
      const first = (state.openDoc.pages || [])[0];
      if (!first) return;
      const stageW = ($("viewer-stage").clientWidth || 900) - 64;
      state.zoom = Math.max(0.3, Math.min(2.0, stageW / first.width));
      renderPagedScroll();
    };
    $("paper-theme-select").onchange = (e) => {
      state.paperTheme = e.target.value;
      if (state.openDoc && state.openDoc.format === "xcanvas") renderInfiniteCanvas();
      else renderPagedScroll();
    };
    $("btn-toggle-sidebar").onclick = () => $("viewer-sidebar").classList.toggle("hidden");
    document.querySelectorAll(".vtab").forEach((t) => {
      t.onclick = () => {
        document.querySelectorAll(".vtab").forEach((x) => x.classList.remove("active"));
        t.classList.add("active");
        ["pages", "bookmarks", "flow"].forEach((k) => {
          $(`tab-${k}`).classList.toggle("hidden", k !== t.dataset.tab);
        });
      };
    });
    $("waypoints-select").onchange = (e) => {
      const idx = e.target.value;
      if (idx === "" || !state.openDoc) return;
      const wp = (state.openDoc.waypoints || [])[Number(idx)];
      if (wp) {
        state.infPanX = Number(wp.x || 0);
        state.infPanY = Number(wp.y || 0);
        state.infZoom = Number(wp.zoom || 0.8);
        renderInfiniteCanvas();
      }
    };

    // Infinite canvas pan & wheel zoom
    const infCanvas = $("infinite-canvas");
    let dragging = false;
    let dragX = 0;
    let dragY = 0;
    infCanvas.addEventListener("pointerdown", (e) => {
      dragging = true;
      dragX = e.clientX;
      dragY = e.clientY;
      infCanvas.setPointerCapture(e.pointerId);
    });
    infCanvas.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      const dx = (e.clientX - dragX) / state.infZoom;
      const dy = (e.clientY - dragY) / state.infZoom;
      dragX = e.clientX;
      dragY = e.clientY;
      state.infPanX -= dx;
      state.infPanY -= dy;
      renderInfiniteCanvas();
    });
    infCanvas.addEventListener("pointerup", () => {
      dragging = false;
    });
    infCanvas.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
        state.infZoom = Math.max(0.1, Math.min(5.0, state.infZoom * factor));
        renderInfiniteCanvas();
      },
      { passive: false }
    );
    window.addEventListener("resize", () => {
      if (state.openDoc && state.openDoc.format === "xcanvas") renderInfiniteCanvas();
    });

    $("audio-dock-close").onclick = () => {
      $("audio-player").pause();
      $("audio-dock").classList.add("hidden");
    };
  }

  async function boot() {
    const bootRes = await fetch("/api/local/bootstrap");
    const bootData = await bootRes.json();
    state.localToken = bootData.local_token;
    wireEvents();
    await loadLibrary();
    connectWebSocket();
  }

  boot().catch((e) => console.error("Boot error:", e));
})();
