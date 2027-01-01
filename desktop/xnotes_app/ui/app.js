/* XNotes Desktop UI — Material 3 Parity, One-Way Read-Only Mirror */

(function () {
  "use strict";

  const R = window.XNotesRenderer;

  // Material 3 color presets
  const M3_PRESETS = [
    { id: "bubblegum", name: "Bubblegum", seed: "#FF6B9A", secondary: "#7A5CFF" },
    { id: "cobalt", name: "Cobalt", seed: "#2F6FE4", secondary: "#1B275F" },
    { id: "lime", name: "Lime", seed: "#C8F55A", secondary: "#7A5CFF" },
    { id: "aqua", name: "Aqua", seed: "#7DF4EA", secondary: "#2FA6B3" },
    { id: "morning", name: "Morning", seed: "#9A7C42", secondary: "#3D75E6" },
    { id: "evening", name: "Evening", seed: "#FFA142", secondary: "#9A86FD" },
    { id: "sea", name: "Sea", seed: "#0DB57D", secondary: "#57718E" },
    { id: "forest", name: "Forest", seed: "#B1C44F", secondary: "#687D68" },
    { id: "earth", name: "Earth", seed: "#CDA956", secondary: "#88786D" },
    { id: "lavender", name: "Lavender", seed: "#CA80FF", secondary: "#A286FD" },
    { id: "lake", name: "Lake", seed: "#C4B031", secondary: "#499FBC" },
    { id: "desert", name: "Desert", seed: "#E58748", secondary: "#957E50" },
  ];

  // Bubblegum palette overrides for default theme
  const BUBBLEGUM_EXACT = {
    dark: {
      bg: "#0f0d15", surface: "#15121c", surface2: "#1f1b28", surface3: "#2a2435",
      border: "#332c40", text: "#f3eff7", textDim: "#aca3ba",
      accent: "#ffb1c5", onAccent: "#56112a", accentContainer: "#8a1541",
      onAccentContainer: "#ffd9e2", secondaryContainer: "#3a2531", stageBg: "#0a090e",
    },
    light: {
      bg: "#f0f0f0", surface: "#f9f9f9", surface2: "#ffffff", surface3: "#e7e5ea",
      border: "#d7d4dc", text: "#1c1922", textDim: "#615b6b",
      accent: "#b63360", onAccent: "#ffffff", accentContainer: "#ffd9e2",
      onAccentContainer: "#3e0019", secondaryContainer: "#f0dce2", stageBg: "#e2e2e6",
    },
    oled: {
      bg: "#000000", surface: "#070709", surface2: "#111116", surface3: "#1b1a22",
      border: "#26232f", text: "#f6f3fa", textDim: "#a89fb6",
      accent: "#ffb1c5", onAccent: "#56112a", accentContainer: "#8a1541",
      onAccentContainer: "#ffd9e2", secondaryContainer: "#2b1923", stageBg: "#000000",
    },
  };

  function hexToRgb(hex) {
    const h = hex.replace("#", "");
    return {
      r: parseInt(h.slice(0, 2), 16) || 0,
      g: parseInt(h.slice(2, 4), 16) || 0,
      b: parseInt(h.slice(4, 6), 16) || 0,
    };
  }

  function rgbToHex(r, g, b) {
    const c = (x) => Math.max(0, Math.min(255, Math.round(x))).toString(16).padStart(2, "0");
    return `#${c(r)}${c(g)}${c(b)}`;
  }

  function mixHex(a, b, t) {
    const ca = hexToRgb(a), cb = hexToRgb(b);
    return rgbToHex(ca.r + (cb.r - ca.r) * t, ca.g + (cb.g - ca.g) * t, ca.b + (cb.b - ca.b) * t);
  }

  function relLum(hex) {
    const { r, g, b } = hexToRgb(hex);
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  }

  function computePaletteTokens(presetId, mode) {
    const m = mode === "light" || mode === "oled" ? mode : "dark";
    if (presetId === "bubblegum") return BUBBLEGUM_EXACT[m];
    const preset = M3_PRESETS.find((p) => p.id === presetId) || M3_PRESETS[0];
    const seed = preset.seed;
    const sec = preset.secondary;

    if (m === "light") {
      const accent = relLum(seed) > 0.58 ? mixHex(seed, "#1a1726", 0.42) : mixHex(seed, "#1a1726", 0.16);
      const container = mixHex(seed, "#ffffff", 0.72);
      return {
        bg: "#f0f0f0",
        surface: "#f9f9f9",
        surface2: "#ffffff",
        surface3: "#e7e5ec",
        border: "#d6d4dc",
        text: "#1b1921",
        textDim: "#5f5b69",
        accent,
        onAccent: "#ffffff",
        accentContainer: container,
        onAccentContainer: mixHex(seed, "#000000", 0.72),
        secondaryContainer: mixHex(sec, "#ffffff", 0.78),
        stageBg: "#e1e1e5",
      };
    }

    const accent = mixHex(seed, "#ffffff", 0.38);
    const onAccent = mixHex(seed, "#000000", 0.68);
    const container = mixHex(seed, "#0d0c12", 0.52);
    const onContainer = mixHex(seed, "#ffffff", 0.76);
    if (m === "oled") {
      return {
        bg: "#000000",
        surface: "#070709",
        surface2: "#101016",
        surface3: "#1a1a23",
        border: mixHex("#23232c", seed, 0.12),
        text: "#f5f4f8",
        textDim: "#a4a1b0",
        accent,
        onAccent,
        accentContainer: container,
        onAccentContainer: onContainer,
        secondaryContainer: mixHex(sec, "#000000", 0.72),
        stageBg: "#000000",
      };
    }
    return {
      bg: mixHex("#0e0e13", sec, 0.08),
      surface: mixHex("#14141b", sec, 0.09),
      surface2: mixHex("#1e1d27", sec, 0.10),
      surface3: mixHex("#282634", sec, 0.12),
      border: mixHex("#323040", seed, 0.10),
      text: "#f2eff7",
      textDim: "#a9a3b5",
      accent,
      onAccent,
      accentContainer: container,
      onAccentContainer: onContainer,
      secondaryContainer: mixHex(sec, "#16141f", 0.65),
      stageBg: mixHex("#09090d", sec, 0.06),
    };
  }

  // --- App State ---
  const state = {
    localToken: "",
    notesDir: "",
    files: [],
    folders: [],
    currentFolder: "",
    expandedFolders: new Set(),
    search: "",
    searchResults: null, // null when inactive or fallback
    searchMode: "name",
    kindFilter: "all",
    sortBy: "modified",
    viewMode: "grid",
    onlyConflicts: false,
    showAllFlat: false,

    // Local viewer preferences
    mode: "dark",
    preset: "bubblegum",
    paperTheme: "auto",
    adaptInk: false,
    pdfFilter: { contrast: 100, invert: 0, brightness: 100, sepia: 0 },
    pdfFilterManual: false,
    layers: {
      template: true,
      markups: true,
      images: true,
      shapes: true,
      text: true,
      ink: true,
      tape: true,
    },
    recentDocs: [],

    // Viewer + Tabs
    tabs: [], // [{ relPath, title, doc, zoom, scrollTop }]
    openDoc: null,
    openRelPath: "",
    zoom: 0.72,
    zoomLocked: false,
    imageCache: new Map(),
    pdfPageCache: new Map(),
    pageRenderers: [],

    // Split view
    splitActive: false,
    secondaryDoc: null,
    secondaryRelPath: "",
    secondaryImageCache: new Map(),
    secondaryPdfCache: new Map(),
    secondaryRenderers: [],

    // Infinite canvas
    infPanX: 0,
    infPanY: 0,
    infZoom: 0.7,

    // In-doc search
    docFindMatches: [],
    docFindIndex: 0,

    // Presentation mode
    presenting: false,
    presentPage: 0,
    presentLaser: true,

    // Audio playback sync
    audioState: {
      asset: "",
      title: "",
      playing: false,
      currentTime: 0,
      duration: 0,
      peaks: [],
      rec_ms: 0,
    },

    ws: null,
    isClientConfigured: false,
    backendSupportsLocalState: true,
  };

  const $ = (id) => document.getElementById(id);
  let _toastTimer = null;
  let _zoomPillTimer = null;
  let _searchDebounce = null;
  let _thumbObserver = null;
  let _saveStateTimer = null;

  function showToast(msg, ms = 2500) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(_toastTimer);
    _toastTimer = setTimeout(() => t.classList.add("hidden"), ms);
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function apiGet(url) {
    const res = await fetch(url, { headers: { "X-Local-Token": state.localToken } });
    if (!res.ok) {
      const err = new Error(`HTTP ${res.status}`);
      err.status = res.status;
      try {
        const raw = await res.text();
        try {
          const parsed = JSON.parse(raw);
          err.message = parsed.error || raw;
        } catch (_) {
          err.message = raw;
        }
      } catch (_) {}
      throw err;
    }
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
    const text = await res.text();
    let data = {};
    try { data = JSON.parse(text); } catch (_) { data = { error: text }; }
    if (!res.ok) {
      const err = new Error(data.error || `HTTP ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function formatSize(bytes) {
    if (!bytes) return "0 B";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatDate(ts) {
    if (!ts) return "";
    const d = new Date(ts * 1000);
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  // --- Theme & Local State Persistence ---
  function applyTheme() {
    document.body.className = `mode-${state.mode}`;
    const tok = computePaletteTokens(state.preset, state.mode);
    const root = document.documentElement.style;
    root.setProperty("--bg", tok.bg);
    root.setProperty("--surface", tok.surface);
    root.setProperty("--surface-2", tok.surface2);
    root.setProperty("--surface-3", tok.surface3);
    root.setProperty("--border", tok.border);
    root.setProperty("--text", tok.text);
    root.setProperty("--text-dim", tok.textDim);
    root.setProperty("--accent", tok.accent);
    root.setProperty("--on-accent", tok.onAccent);
    root.setProperty("--accent-container", tok.accentContainer);
    root.setProperty("--on-accent-container", tok.onAccentContainer);
    root.setProperty("--accent-hover", mixHex(tok.accent, "#ffffff", 0.12));
    const ar = hexToRgb(tok.accent);
    root.setProperty("--accent-soft", `rgba(${ar.r},${ar.g},${ar.b},0.14)`);
    root.setProperty("--secondary-container", tok.secondaryContainer);
    root.setProperty("--stage-bg", tok.stageBg);

    R.setAudioLook({
      primary: tok.accent,
      onPrimary: tok.onAccent,
      primaryContainer: tok.accentContainer,
      onPrimaryContainer: tok.onAccentContainer,
      paper: tok.surface,
    });

    document.querySelectorAll(".mode-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === state.mode);
    });
    document.querySelectorAll(".preset-card").forEach((c) => {
      c.classList.toggle("active", c.dataset.preset === state.preset);
    });
    syncFilterControlsToUI();
  }

  function renderPresetGrid() {
    const grid = $("preset-grid");
    grid.innerHTML = "";
    M3_PRESETS.forEach((p) => {
      const btn = document.createElement("button");
      btn.className = "preset-card" + (state.preset === p.id ? " active" : "");
      btn.dataset.preset = p.id;
      btn.innerHTML = `
        <span class="preset-swatch">
          <span style="background:${p.seed}"></span>
          <span style="background:${p.secondary}"></span>
        </span>
        <span>${p.name}</span>
      `;
      btn.onclick = () => {
        state.preset = p.id;
        applyTheme();
        redrawActiveViewers();
        persistLocalState();
      };
      grid.appendChild(btn);
    });
  }

  function getEffectivePdfFilter(paperMode) {
    if (state.pdfFilterManual) return state.pdfFilter;
    if (paperMode === "oled") return R.PDF_FILTER_PRESETS.oled;
    if (paperMode === "dark") return R.PDF_FILTER_PRESETS.dark;
    return R.PDF_FILTER_PRESETS.original;
  }

  function syncFilterControlsToUI() {
    $("paper-theme-select").value = state.paperTheme;
    $("chk-adapt-ink").checked = state.adaptInk;
    const f = state.pdfFilter;
    $("pdf-contrast").value = f.contrast;
    $("pdf-invert").value = f.invert;
    $("pdf-brightness").value = f.brightness;
    $("pdf-sepia").value = f.sepia;
    $("pdf-contrast-val").textContent = `${f.contrast}%`;
    $("pdf-invert-val").textContent = `${f.invert}%`;
    $("pdf-brightness-val").textContent = `${f.brightness}%`;
    $("pdf-sepia-val").textContent = `${f.sepia}%`;
  }

  function snapshotLocalState() {
    return {
      mode: state.mode,
      preset: state.preset,
      paperTheme: state.paperTheme,
      adaptInk: state.adaptInk,
      pdfFilter: state.pdfFilter,
      pdfFilterManual: state.pdfFilterManual,
      viewMode: state.viewMode,
      sortBy: state.sortBy,
      expandedFolders: Array.from(state.expandedFolders),
      recentDocs: state.recentDocs.slice(0, 12),
    };
  }

  function hydrateLocalState(data) {
    if (!data || typeof data !== "object") return;
    if (["dark", "light", "oled"].includes(data.mode)) state.mode = data.mode;
    if (M3_PRESETS.some((p) => p.id === data.preset)) state.preset = data.preset;
    if (["auto", "dark", "oled", "light", "original"].includes(data.paperTheme)) state.paperTheme = data.paperTheme;
    if (typeof data.adaptInk === "boolean") state.adaptInk = data.adaptInk;
    if (data.pdfFilter && typeof data.pdfFilter === "object") {
      state.pdfFilter = {
        contrast: Number(data.pdfFilter.contrast ?? 100),
        invert: Number(data.pdfFilter.invert ?? 0),
        brightness: Number(data.pdfFilter.brightness ?? 100),
        sepia: Number(data.pdfFilter.sepia ?? 0),
      };
    }
    if (typeof data.pdfFilterManual === "boolean") state.pdfFilterManual = data.pdfFilterManual;
    if (data.viewMode === "grid" || data.viewMode === "list") {
      state.viewMode = data.viewMode;
      $("btn-view-mode").textContent = state.viewMode === "grid" ? "Grid" : "List";
    }
    if (["modified", "name", "size"].includes(data.sortBy)) {
      state.sortBy = data.sortBy;
      $("sort-select").value = state.sortBy;
    }
    if (Array.isArray(data.expandedFolders)) state.expandedFolders = new Set(data.expandedFolders);
    if (Array.isArray(data.recentDocs)) state.recentDocs = data.recentDocs;
  }

  async function loadLocalState() {
    try {
      const data = await apiGet("/api/local/local-state");
      hydrateLocalState(data.state || data);
      state.backendSupportsLocalState = true;
    } catch (err) {
      if (err.status === 404) state.backendSupportsLocalState = false;
      try {
        const raw = localStorage.getItem("xnotes_local_state_v1");
        if (raw) hydrateLocalState(JSON.parse(raw));
      } catch (_) {}
    }
  }

  function persistLocalState() {
    const snap = snapshotLocalState();
    try { localStorage.setItem("xnotes_local_state_v1", JSON.stringify(snap)); } catch (_) {}
    if (!state.backendSupportsLocalState) return;
    clearTimeout(_saveStateTimer);
    _saveStateTimer = setTimeout(() => {
      apiPost("/api/local/local-state", { state: snap }).catch((err) => {
        if (err.status === 404) state.backendSupportsLocalState = false;
      });
    }, 250);
  }

  // --- Explorer ---
  async function loadLibrary() {
    const data = await apiGet("/api/local/library");
    state.files = data.files || [];
    state.folders = Array.isArray(data.folders) ? data.folders : [];
    state.notesDir = data.notes_dir || "";
    state.isClientConfigured = Boolean(data.client_configured);

    $("workspace-path-label").textContent = state.notesDir;
    $("workspace-stats-label").textContent = `${state.files.length} documents · ${formatSize(
      state.files.reduce((a, b) => a + (b.size || 0), 0)
    )}`;
    $("btn-sync-now").classList.toggle("hidden", !state.isClientConfigured);
    renderFolderTree();
    renderFolderChips();
    renderFiles();
    populateSecondaryDocSelect();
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
      lbl.textContent = `Wi-Fi · ${summary.lan_ip}`;
    } else {
      dot.classList.add("offline");
      lbl.textContent = "Local Only";
    }
  }

  function buildFolderTreeData() {
    const root = { name: "Home", path: "", children: new Map(), count: state.files.length, latestModified: 0 };
    const ensurePath = (folderPath) => {
      if (!folderPath) return root;
      const parts = folderPath.split("/").filter(Boolean);
      let cur = root;
      let acc = "";
      for (const part of parts) {
        acc = acc ? `${acc}/${part}` : part;
        if (!cur.children.has(part)) {
          cur.children.set(part, { name: part, path: acc, children: new Map(), count: 0, latestModified: 0 });
        }
        cur = cur.children.get(part);
      }
      return cur;
    };

    for (const dir of state.folders) ensurePath(dir);
    for (const f of state.files) {
      const mod = Number(f.modified || 0);
      if (mod > root.latestModified) root.latestModified = mod;
      const parts = f.rel_path.split("/");
      parts.pop();
      let cur = root;
      let acc = "";
      for (const part of parts) {
        acc = acc ? `${acc}/${part}` : part;
        if (!cur.children.has(part)) {
          cur.children.set(part, { name: part, path: acc, children: new Map(), count: 0, latestModified: 0 });
        }
        cur = cur.children.get(part);
        cur.count += 1;
        if (mod > cur.latestModified) cur.latestModified = mod;
      }
    }
    return root;
  }

  function findFolderNode(rootNode, path) {
    let cur = rootNode;
    if (!path) return cur;
    for (const part of path.split("/").filter(Boolean)) {
      cur = cur && cur.children.get(part);
    }
    return cur || null;
  }

  function parentDirOf(relPath) {
    const idx = String(relPath || "").lastIndexOf("/");
    return idx >= 0 ? relPath.slice(0, idx) : "";
  }

  function renderFolderTree() {
    const tree = $("folder-tree");
    tree.innerHTML = "";
    const rootNode = buildFolderTreeData();

    const makeRow = (node, depth) => {
      const hasChildren = node.children.size > 0;
      const isExpanded = state.expandedFolders.has(node.path);
      const div = document.createElement("div");
      div.className = "folder-item" + (state.currentFolder === node.path && !state.onlyConflicts ? " active" : "");
      div.style.paddingLeft = `${8 + depth * 14}px`;

      const left = document.createElement("div");
      left.className = "folder-left";

      if (node.path !== "") {
        const twist = document.createElement("span");
        twist.className = "folder-twist" + (hasChildren ? "" : " empty");
        twist.textContent = isExpanded ? "▾" : "▸";
        twist.onclick = (ev) => {
          ev.stopPropagation();
          if (state.expandedFolders.has(node.path)) state.expandedFolders.delete(node.path);
          else state.expandedFolders.add(node.path);
          persistLocalState();
          renderFolderTree();
        };
        left.appendChild(twist);
      }

      const glyph = document.createElement("span");
      glyph.className = "folder-glyph";
      glyph.innerHTML = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>`;
      left.appendChild(glyph);

      const label = document.createElement("span");
      label.className = "folder-name";
      label.textContent = node.name;
      label.title = node.path || "Home";
      left.appendChild(label);

      const countEl = document.createElement("span");
      countEl.className = "muted-small";
      countEl.textContent = String(node.count);

      div.appendChild(left);
      div.appendChild(countEl);
      div.onclick = () => {
        if (hasChildren) {
          if (state.currentFolder === node.path) {
            if (state.expandedFolders.has(node.path)) state.expandedFolders.delete(node.path);
            else state.expandedFolders.add(node.path);
          } else {
            state.expandedFolders.add(node.path);
          }
          persistLocalState();
        }
        state.currentFolder = node.path;
        state.onlyConflicts = false;
        renderFolderTree();
        renderFolderChips();
        renderFiles();
      };
      tree.appendChild(div);

      if (node.path === "" || isExpanded) {
        const kids = Array.from(node.children.values()).sort((a, b) => a.name.localeCompare(b.name));
        for (const child of kids) makeRow(child, node.path === "" ? 0 : depth + 1);
      }
    };
    makeRow(rootNode, 0);
  }

  function renderFolderChips() {
    const row = $("folder-chips-row");
    if (!state.currentFolder) {
      row.classList.add("hidden");
      return;
    }
    row.classList.remove("hidden");
    row.innerHTML = "";

    const navigateTo = (targetPath) => {
      state.currentFolder = targetPath;
      state.onlyConflicts = false;
      if (targetPath) state.expandedFolders.add(targetPath);
      renderFolderTree();
      renderFolderChips();
      renderFiles();
    };

    const parentParts = state.currentFolder.split("/").filter(Boolean);
    parentParts.pop();
    const up = document.createElement("button");
    up.className = "folder-chip";
    up.textContent = "↑ Up";
    up.onclick = () => navigateTo(parentParts.join("/"));
    row.appendChild(up);

    const homeChip = document.createElement("button");
    homeChip.className = "folder-chip";
    homeChip.textContent = "Home";
    homeChip.onclick = () => navigateTo("");
    row.appendChild(homeChip);

    const crumbs = state.currentFolder.split("/").filter(Boolean);
    let acc = "";
    crumbs.forEach((c, idx) => {
      const sep = document.createElement("span");
      sep.className = "crumb-sep";
      sep.textContent = "›";
      row.appendChild(sep);

      acc = acc ? `${acc}/${c}` : c;
      const target = acc;
      const chip = document.createElement("button");
      chip.className = "folder-chip" + (idx === crumbs.length - 1 ? " active" : "");
      chip.textContent = c;
      chip.onclick = () => navigateTo(target);
      row.appendChild(chip);
    });
  }

  async function runExplorerSearch(q) {
    const trimmed = q.trim();
    const hint = $("search-mode-hint");
    if (!trimmed) {
      state.searchResults = null;
      hint.classList.add("hidden");
      renderFiles();
      return;
    }
    try {
      const res = await apiGet(`/api/local/search?q=${encodeURIComponent(trimmed)}`);
      const map = new Map();
      (res.results || []).forEach((r) => map.set(r.rel_path, r.snippet || ""));
      state.searchResults = map;
      state.searchMode = "fts5";
      hint.textContent = `FTS · ${map.size}`;
      hint.classList.remove("hidden");
    } catch (_) {
      state.searchResults = null;
      state.searchMode = "name";
      hint.textContent = "Name match";
      hint.classList.remove("hidden");
    }
    renderFiles();
  }

  function filteredFiles(recursive = true) {
    const q = state.search.trim().toLowerCase();
    let list = state.files.filter((f) => {
      if (state.onlyConflicts) return f.rel_path.includes("(conflict ");
      if (recursive) {
        if (state.currentFolder && !f.rel_path.startsWith(state.currentFolder + "/")) return false;
      } else {
        if (parentDirOf(f.rel_path) !== state.currentFolder) return false;
      }
      if (state.kindFilter === "template") {
        if (f.kind !== "template" && !f.has_template) return false;
      } else if (state.kindFilter !== "all" && f.kind !== state.kindFilter) {
        return false;
      }
      if (q) {
        if (state.searchResults) {
          return state.searchResults.has(f.rel_path) || f.rel_path.toLowerCase().includes(q);
        }
        return f.rel_path.toLowerCase().includes(q);
      }
      return true;
    });

    list.sort((a, b) => {
      if (state.sortBy === "name") return a.name.localeCompare(b.name);
      if (state.sortBy === "size") return (b.size || 0) - (a.size || 0);
      return (b.modified || 0) - (a.modified || 0);
    });
    return list;
  }

  function ensureThumbObserver() {
    if (_thumbObserver) _thumbObserver.disconnect();
    _thumbObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((ent) => {
          if (!ent.isIntersecting) return;
          const img = ent.target;
          const src = img.dataset.src;
          if (src) {
            img.src = src;
            img.removeAttribute("data-src");
          }
          _thumbObserver.unobserve(img);
        });
      },
      { root: $("notes-container"), rootMargin: "220px" }
    );
  }

  function makeFallbackSvg(kind) {
    if (kind === "canvas") {
      return `<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M18.178 8c5.096 0 5.096 8 0 8-5.095 0-7.133-8-12.739-8-4.585 0-4.585 8 0 8 5.606 0 7.644-8 12.74-8z"/></svg>`;
    }
    if (kind === "template") {
      return `<svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="9" y1="21" x2="9" y2="9"/></svg>`;
    }
    return `<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>`;
  }

  function renderFolderCardEl(folder) {
    const subCount = folder.children.size;
    const itemCount = folder.count;
    const el = document.createElement("div");
    const openFolder = () => {
      state.expandedFolders.add(folder.path);
      state.currentFolder = folder.path;
      state.onlyConflicts = false;
      persistLocalState();
      renderFolderTree();
      renderFolderChips();
      renderFiles();
    };
    const countText = itemCount === 1 ? "1 item" : `${itemCount} items`;
    const subText = subCount > 0 ? (subCount === 1 ? "1 folder" : `${subCount} folders`) : "";

    if (state.viewMode === "grid") {
      el.className = "folder-card";
      el.innerHTML = `
        <div class="folder-card-top">
          <div class="folder-icon-badge" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" opacity="0.92"><path d="M10 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2h-8l-2-2z"/></svg>
          </div>
          <svg class="folder-chevron" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>
        </div>
        <div class="folder-card-name" title="${escapeHtml(folder.path)}">${escapeHtml(folder.name)}</div>
        <div class="folder-card-meta">
          <span class="folder-count-pill">${countText}</span>
          ${subText ? `<span class="folder-count-pill">${subText}</span>` : ""}
          ${folder.latestModified ? `<span>${formatDate(folder.latestModified)}</span>` : ""}
        </div>
      `;
    } else {
      el.className = "folder-row";
      el.innerHTML = `
        <div class="folder-row-left" title="${escapeHtml(folder.path)}">
          <span class="folder-row-icon"><svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M10 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2h-8l-2-2z"/></svg></span>
          <span class="folder-name">${escapeHtml(folder.name)}</span>
        </div>
        <span class="muted-small">${countText}</span>
        <span class="muted-small">${subText || "—"}</span>
        <span class="muted-small">${folder.latestModified ? formatDate(folder.latestModified) : ""}</span>
      `;
    }
    el.onclick = openFolder;
    return el;
  }

  function renderNoteCardEl(f, showFolderTag) {
    const el = document.createElement("div");
    const badgeLabel = f.xnotes_pdf ? "XNOTES PDF" : (f.ext || "").toUpperCase();
    const pageLabel = f.kind === "canvas" ? "Canvas" : f.kind === "template" ? "Tpl" : `${f.pages || 1} pg`;
    const snippet = state.searchResults ? state.searchResults.get(f.rel_path) : "";
    const kindLabel = f.kind === "canvas" ? "CANVAS" : f.kind === "pdf" ? (f.xnotes_pdf ? "XNOTES PDF" : "PDF") : f.kind === "template" ? "TPL" : "NOTE";
    const thumbUrl = `/api/local/thumbnail?path=${encodeURIComponent(f.rel_path)}&token=${encodeURIComponent(state.localToken)}`;
    const parentPath = parentDirOf(f.rel_path);

    if (state.viewMode === "grid") {
      el.className = "note-card";
      const aspectCls = f.kind === "canvas" ? " canvas-aspect" : "";
      el.innerHTML = `
        <div class="note-thumb${aspectCls}">
          <div class="thumb-fallback">${makeFallbackSvg(f.kind)}<div class="kind-icon">${kindLabel}</div></div>
          <img alt="" class="hidden" data-src="${thumbUrl}" />
          ${f.bookmarks > 0 ? '<span class="bm-dot" title="Bookmarked"></span>' : ""}
          <div class="page-pill">${pageLabel}</div>
        </div>
        <div class="note-title" title="${escapeHtml(f.rel_path)}">${escapeHtml(f.stem)}</div>
        ${showFolderTag && parentPath ? `<div class="note-folder-tag">${escapeHtml(parentPath.replace(/\//g, " / "))}</div>` : ""}
        ${snippet ? `<div class="note-snippet">${escapeHtml(snippet)}</div>` : ""}
        <div class="note-meta">
          <span>${badgeLabel}${f.template_name ? " · " + escapeHtml(f.template_name) : ""}</span>
          <span>${formatSize(f.size)}</span>
        </div>
        <div class="note-meta"><span>${formatDate(f.modified)}</span></div>
      `;
      const img = el.querySelector("img");
      const fallback = el.querySelector(".thumb-fallback");
      img.onload = () => {
        fallback.classList.add("hidden");
        img.classList.remove("hidden");
      };
      img.onerror = () => {
        img.remove();
      };
      _thumbObserver.observe(img);
    } else {
      el.className = "note-row";
      el.innerHTML = `
        <div class="note-title" title="${escapeHtml(f.rel_path)}">${escapeHtml(showFolderTag ? f.rel_path : f.stem)}</div>
        <span class="badge">${badgeLabel}</span>
        <span class="muted-small">${pageLabel}</span>
        <span class="muted-small">${formatDate(f.modified)}</span>
        <span class="muted-small">${formatSize(f.size)}</span>
      `;
    }
    el.onclick = () => openDocument(f.rel_path);
    return el;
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

    const q = state.search.trim();
    const isFolderBrowse = !q && !state.onlyConflicts && state.kindFilter === "all" && !state.showAllFlat;
    const container = $("notes-container");
    const empty = $("empty-state");
    container.innerHTML = "";
    container.className = "explorer-sections";
    $("btn-flat-toggle").classList.toggle("active", state.showAllFlat);
    $("btn-flat-toggle").textContent = state.showAllFlat ? "Folders" : "All Files";

    const rootNode = buildFolderTreeData();
    const curNode = findFolderNode(rootNode, state.currentFolder);
    const subfolders = isFolderBrowse && curNode
      ? Array.from(curNode.children.values()).sort((a, b) => {
          if (state.sortBy === "modified") return (b.latestModified || 0) - (a.latestModified || 0) || a.name.localeCompare(b.name);
          if (state.sortBy === "size") return (b.count || 0) - (a.count || 0) || a.name.localeCompare(b.name);
          return a.name.localeCompare(b.name);
        })
      : [];

    const filesList = filteredFiles(!isFolderBrowse);
    if (subfolders.length === 0 && filesList.length === 0) {
      empty.classList.remove("hidden");
      const h3 = empty.querySelector("h3");
      if (h3) h3.textContent = isFolderBrowse && state.currentFolder ? "This folder is empty" : "No notes found in this view";
      return;
    }
    empty.classList.add("hidden");
    ensureThumbObserver();

    if (subfolders.length > 0) {
      const sec = document.createElement("div");
      const hdr = document.createElement("div");
      hdr.className = "explorer-section-header";
      hdr.innerHTML = `<span>${state.currentFolder ? "Subfolders" : "Folders"} (${subfolders.length})</span>`;
      const grid = document.createElement("div");
      grid.className = state.viewMode === "grid" ? "folders-grid" : "folders-list";
      subfolders.forEach((sf) => grid.appendChild(renderFolderCardEl(sf)));
      sec.appendChild(hdr);
      sec.appendChild(grid);
      container.appendChild(sec);
    }

    if (filesList.length > 0) {
      const sec = document.createElement("div");
      if (subfolders.length > 0 || !isFolderBrowse) {
        const hdr = document.createElement("div");
        hdr.className = "explorer-section-header";
        const lbl = isFolderBrowse ? "Files" : "Matching Files";
        hdr.innerHTML = `<span>${lbl} (${filesList.length})</span>`;
        sec.appendChild(hdr);
      }
      const grid = document.createElement("div");
      grid.className = state.viewMode === "grid" ? "notes-grid" : "notes-list";
      filesList.forEach((f) => grid.appendChild(renderNoteCardEl(f, !isFolderBrowse)));
      sec.appendChild(grid);
      container.appendChild(sec);
    }
  }

  // --- Tabs & Viewer ---
  function renderTabBar() {
    const bar = $("tab-bar");
    bar.innerHTML = "";
    state.tabs.forEach((tab) => {
      const btn = document.createElement("div");
      btn.className = "doc-tab" + (tab.relPath === state.openRelPath ? " active" : "");
      btn.innerHTML = `
        <span class="doc-tab-title" title="${escapeHtml(tab.relPath)}">${escapeHtml(tab.title)}</span>
        <button class="doc-tab-close" title="Close tab">✕</button>
      `;
      btn.onclick = () => {
        if (tab.relPath !== state.openRelPath) openDocument(tab.relPath);
      };
      btn.querySelector(".doc-tab-close").onclick = (ev) => {
        ev.stopPropagation();
        closeTab(tab.relPath);
      };
      bar.appendChild(btn);
    });
  }

  function closeTab(relPath) {
    const idx = state.tabs.findIndex((t) => t.relPath === relPath);
    if (idx < 0) return;
    state.tabs.splice(idx, 1);
    if (state.openRelPath === relPath) {
      if (state.tabs.length > 0) {
        const next = state.tabs[Math.min(idx, state.tabs.length - 1)];
        openDocument(next.relPath);
      } else {
        closeViewer();
      }
    } else {
      renderTabBar();
    }
  }

  function recordRecent(relPath) {
    state.recentDocs = [relPath, ...state.recentDocs.filter((p) => p !== relPath)].slice(0, 12);
    persistLocalState();
  }

  function bumpZoomPill() {
    const pill = $("zoom-pill");
    if (!state.openDoc) return;
    pill.classList.remove("hidden", "fading");
    clearTimeout(_zoomPillTimer);
    if (!state.zoomLocked) {
      _zoomPillTimer = setTimeout(() => {
        pill.classList.add("fading");
      }, 1500);
    }
  }

  function isFlowOnlyDoc(doc) {
    if (!doc || !doc.flow || !Array.isArray(doc.flow.blocks) || doc.flow.blocks.length === 0) return false;
    if (doc.has_pdf) return false;
    const pages = doc.pages || [];
    return pages.every((p) => !(p.items && p.items.length > 0) && p.pdf_page == null);
  }

  function selectSidebarTab(name) {
    document.querySelectorAll(".vtab").forEach((x) => x.classList.toggle("active", x.dataset.tab === name));
    ["pages", "outline", "bookmarks", "flow", "search"].forEach((k) => {
      $(`tab-${k}`).classList.toggle("hidden", k !== name);
    });
  }

  async function openDocument(relPath) {
    try {
      const existing = state.tabs.find((t) => t.relPath === relPath);
      const doc = existing
        ? existing.doc
        : await apiGet(`/api/local/document?path=${encodeURIComponent(relPath)}`);

      if (!existing) {
        state.tabs.push({ relPath, title: doc.title || relPath, doc, zoom: 0.72 });
      }
      state.openDoc = doc;
      state.openRelPath = relPath;
      state.zoom = existing ? existing.zoom : 0.72;
      state.imageCache.clear();
      state.pdfPageCache.clear();
      state.pageRenderers = [];
      state.docFindMatches = [];
      state.docFindIndex = 0;

      recordRecent(relPath);
      renderTabBar();

      $("explorer-view").classList.add("hidden");
      $("viewer-view").classList.remove("hidden");
      $("btn-back-explorer").classList.remove("hidden");
      $("brand-title").classList.add("hidden");
      $("doc-title-bar").classList.remove("hidden");
      $("viewer-toolbar").classList.remove("hidden");
      $("doc-title-text").textContent = doc.title || relPath;
      $("doc-kind-badge").textContent = doc.source_kind || doc.format || "xnote";

      if (doc.format === "xcanvas") {
        openInfiniteCanvas(doc);
      } else {
        openPagedDocument(doc);
      }
      if (doc.xnotes_warning) {
        showToast(doc.xnotes_warning, 4200);
      }
      bumpZoomPill();
    } catch (err) {
      showToast(`Could not open note: ${err.message}`);
    }
  }

  function closeViewer() {
    state.openDoc = null;
    state.openRelPath = "";
    state.presenting = false;
    $("present-overlay").classList.add("hidden");
    $("viewer-view").classList.add("hidden");
    $("zoom-pill").classList.add("hidden");
    $("doc-find-bar").classList.add("hidden");
    $("explorer-view").classList.remove("hidden");
    $("btn-back-explorer").classList.add("hidden");
    $("brand-title").classList.remove("hidden");
    $("doc-title-bar").classList.add("hidden");
    $("viewer-toolbar").classList.add("hidden");
    $("waypoints-select").classList.add("hidden");
    loadLibrary();
  }

  function openPagedDocument(doc) {
    $("canvas-stage").classList.add("hidden");
    $("pages-scroll").classList.remove("hidden");
    $("waypoints-select").classList.add("hidden");
    $("viewer-sidebar").classList.remove("hidden");

    const bmSet = new Set((doc.bookmarks || []).map((b) => b.page));

    const pagesPanel = $("tab-pages");
    pagesPanel.innerHTML = "";
    (doc.pages || []).forEach((pg, idx) => {
      const row = document.createElement("div");
      row.className = "thumb-item";
      row.innerHTML = `<span>Page ${idx + 1}${bmSet.has(idx) ? " 🔖" : ""}</span><span class="muted-small">${Math.round(pg.width)}×${Math.round(pg.height)}</span>`;
      row.onclick = () => jumpToPage(idx);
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
        row.innerHTML = `<span>${escapeHtml(bm.label || "Page " + (bm.page + 1))}</span><span class="muted-small">p.${bm.page + 1}</span>`;
        row.onclick = () => jumpToPage(bm.page);
        bmPanel.appendChild(row);
      });
    }

    const flowPanel = $("tab-flow");
    const flowHtml = R.renderFlowHtml(doc.flow);
    flowPanel.innerHTML = flowHtml
      ? `<div class="flow-rich">${flowHtml}</div>`
      : `<div class="muted-small">No rich text flow in this note.</div>`;

    loadPdfOutline(state.openRelPath);
    if (isFlowOnlyDoc(doc)) selectSidebarTab("flow");
    else selectSidebarTab("pages");

    renderPagedScroll();
  }

  async function loadPdfOutline(relPath) {
    const outPanel = $("tab-outline");
    outPanel.innerHTML = `<div class="muted-small">Checking outline...</div>`;
    try {
      const data = await apiGet(`/api/local/pdf-outline?path=${encodeURIComponent(relPath)}`);
      const items = data.outline || [];
      if (items.length === 0) {
        outPanel.innerHTML = `<div class="muted-small">No table of contents in this document.</div>`;
        return;
      }
      outPanel.innerHTML = "";
      items.forEach((it) => {
        const row = document.createElement("div");
        row.className = "outline-item";
        row.style.paddingLeft = `${8 + (it.level || 0) * 12}px`;
        row.innerHTML = `<span>${escapeHtml(it.title || "")}</span><span class="muted-small">${(it.page || 0) + 1}</span>`;
        row.onclick = () => jumpToPage(it.page || 0);
        outPanel.appendChild(row);
      });
    } catch (_) {
      outPanel.innerHTML = `<div class="muted-small">Outline unavailable on this server version.</div>`;
    }
  }

  function jumpToPage(pageIdx) {
    const el = document.getElementById(`page-wrap-${pageIdx}`);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function drawPageToCanvas(canvas, doc, pg, pageIdx, zoom, imgCache, pdfCache, onAsyncLoad) {
    const wCss = Math.max(120, Math.round(pg.width * zoom));
    const hCss = Math.max(120, Math.round(pg.height * zoom));
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(wCss * dpr);
    canvas.height = Math.round(hCss * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr * zoom, 0, 0, dpr * zoom, 0, 0);

    const pc = R.paperColors(doc, pg, state.paperTheme, state.mode);
    ctx.fillStyle = pc.bg;
    ctx.fillRect(0, 0, pg.width, pg.height);

    // Template / Ruling layer
    if (state.layers.template) {
      const tplKey = pc.templateKey;
      const tplObj = tplKey && doc.templates && doc.templates[tplKey];
      const drawnTpl = tplObj
        ? R.drawTemplate(ctx, tplObj, tplKey, pg.width, pg.height, doc.dpi || 150, pc, {
            imageCache: imgCache,
            requestAsset: onAsyncLoad,
          })
        : false;
      if (!drawnTpl && pc.template && pc.template !== "none") {
        R.drawRuling(ctx, pg.width, pg.height, pc.template, pc.patternColor, pc.spacing);
      }
      R.drawMargins(ctx, doc, pg, pc);
    }

    // PDF page raster with 4x5 color filter matrix
    if (pg.pdf_page !== null && pg.pdf_page !== undefined) {
      const pdfDpi = Math.min(300, Math.max(150, Math.round(150 * zoom)));
      const key = `${pg.pdf_page}@${pdfDpi}`;
      const cached = pdfCache.get(key);
      if (cached && cached.complete && cached.naturalWidth > 0) {
        const effFilter = getEffectivePdfFilter(pc.mode);
        const filteredSrc = R.applyPdfFilterToCanvas(cached, pg.width, pg.height, effFilter);
        ctx.save();
        if (pg.pdf_turn) {
          ctx.translate(pg.width / 2, pg.height / 2);
          ctx.rotate((pg.pdf_turn * Math.PI) / 2);
          const swap = pg.pdf_turn % 2 === 1;
          const dw = swap ? pg.height : pg.width;
          const dh = swap ? pg.width : pg.height;
          ctx.drawImage(filteredSrc, -dw / 2, -dh / 2, dw, dh);
        } else {
          ctx.drawImage(filteredSrc, 0, 0, pg.width, pg.height);
        }
        ctx.restore();
      } else if (!cached) {
        const img = new Image();
        pdfCache.set(key, img);
        img.onload = () => drawPageToCanvas(canvas, doc, pg, pageIdx, zoom, imgCache, pdfCache, onAsyncLoad);
        img.src = `/api/local/pdf-page?path=${encodeURIComponent(doc.rel_path || state.openRelPath)}&page=${pg.pdf_page}&dpi=${pdfDpi}&token=${encodeURIComponent(state.localToken)}`;
      }
    }

    // XFDF markups
    if (state.layers.markups) {
      const pageMarkups = (doc.markups && doc.markups[String(pageIdx)]) || [];
      R.drawMarkups(ctx, pageMarkups, doc.dpi || 150);
    }

    // Items in layer order
    R.renderPageItems(ctx, doc, pg, pg.items || [], {
      paperTheme: state.paperTheme,
      appTheme: state.mode,
      adaptInk: state.adaptInk,
      layers: state.layers,
      audioState: state.audioState,
      imageCache: imgCache,
      requestAsset: onAsyncLoad,
      drawFlowCallback:
        pageIdx === 0 && doc.flow && Array.isArray(doc.flow.blocks) && doc.flow.blocks.length > 0 && !doc.has_pdf
          ? (c, pm) => R.renderFlowOnPage(c, doc.flow, pg, pm, doc.dpi || 150)
          : null,
    });

    // Bookmark corner notched ribbon
    const isBookmarked = (doc.bookmarks || []).some((b) => b.page === pageIdx);
    if (isBookmarked) R.drawBookmarkCorner(ctx, pg.width, doc.dpi || 150);
  }

  function renderPagedScroll() {
    const doc = state.openDoc;
    if (!doc || doc.format === "xcanvas") return;
    const scroll = $("pages-scroll");
    const prevTop = scroll.scrollTop;
    scroll.innerHTML = "";
    state.pageRenderers = [];
    $("zoom-label").textContent = `${Math.round(state.zoom * 100)}%`;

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

      const requestAsset = (assetName) => {
        if (state.imageCache.has(assetName)) return;
        const im = new Image();
        state.imageCache.set(assetName, im);
        im.onload = () => drawThisPage();
        im.src = `/api/local/asset?path=${encodeURIComponent(state.openRelPath)}&asset=${encodeURIComponent(assetName)}&token=${encodeURIComponent(state.localToken)}`;
      };

      const drawThisPage = () => {
        drawPageToCanvas(canvas, doc, pg, pageIdx, state.zoom, state.imageCache, state.pdfPageCache, requestAsset);
      };

      // Interactive pointer hits: AudioPill + Tape peel (strictly read-only, no ink authoring)
      canvas.addEventListener("pointerdown", (ev) => {
        const rect = canvas.getBoundingClientRect();
        const pt = {
          cx: (ev.clientX - rect.left) / state.zoom,
          cy: (ev.clientY - rect.top) / state.zoom,
        };
        const items = pg.items || [];
        // 1. AudioPill hit-test
        for (let i = items.length - 1; i >= 0; i--) {
          const it = items[i];
          if (it.kind === "audio") {
            const hit = R.audioPillHit(it, pt.cx, pt.cy);
            if (hit) {
              handleAudioPillClick(it, hit);
              return;
            }
          }
        }
        // 2. Tape peel hit-test
        if (state.layers.tape) {
          for (let i = items.length - 1; i >= 0; i--) {
            const it = items[i];
            if (it.kind === "tape" && R.tapeHitTest(it, pt.cx, pt.cy)) {
              it._peeled = !it._peeled;
              drawThisPage();
              return;
            }
          }
        }
      });

      wrap.appendChild(canvas);
      scroll.appendChild(wrap);
      state.pageRenderers.push({ wrap, draw: drawThisPage, rendered: false });
    });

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
      { root: scroll, rootMargin: "320px" }
    );
    state.pageRenderers.forEach((r) => obs.observe(r.wrap));
    if (prevTop > 0) scroll.scrollTop = prevTop;
  }

  function redrawActiveViewers() {
    if (state.openDoc) {
      if (state.openDoc.format === "xcanvas") renderInfiniteCanvas();
      else state.pageRenderers.forEach((r) => { if (r.rendered) r.draw(); });
    }
    if (state.splitActive && state.secondaryDoc) {
      state.secondaryRenderers.forEach((r) => { if (r.rendered) r.draw(); });
    }
    if (state.presenting) renderPresentPage();
  }

  // --- Infinite Canvas ---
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
    const mode = R.effectivePaperMode(state.paperTheme, state.mode);
    ctx.fillStyle =
      mode === "oled"
        ? "#000000"
        : mode === "dark"
        ? "#16141d"
        : bgObj.paper_color && state.paperTheme === "original"
        ? R.rgbaStr(bgObj.paper_color)
        : "#ffffff";
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.scale(state.infZoom, state.infZoom);
    ctx.translate(-state.infPanX, -state.infPanY);

    if (state.layers.template) {
      R.drawInfiniteRuling(ctx, state.infPanX, state.infPanY, w / state.infZoom, h / state.infZoom, state.infZoom, bgObj, mode);
    }

    R.renderPageItems(ctx, doc, null, doc.items || [], {
      paperTheme: state.paperTheme,
      appTheme: state.mode,
      adaptInk: state.adaptInk,
      layers: state.layers,
      audioState: state.audioState,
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

  // --- AudioPill Sync with #audio-player ---
  function handleAudioPillClick(item, hit) {
    const player = $("audio-player");
    const dock = $("audio-dock");
    const sameAsset = state.audioState.asset === item.asset;
    if (!sameAsset) {
      state.audioState.asset = item.asset;
      state.audioState.title = item.name || "Recording";
      state.audioState.peaks = Array.isArray(item.peaks) ? item.peaks : [];
      state.audioState.rec_ms = Number(item.duration_ms || item.rec_ms || 0);
      $("audio-dock-title").textContent = state.audioState.title;
      player.src = `/api/local/asset?path=${encodeURIComponent(state.openRelPath)}&asset=${encodeURIComponent(item.asset)}&token=${encodeURIComponent(state.localToken)}`;
      dock.classList.remove("hidden");
    }
    if (hit.zone === "wave" && player.duration > 0) {
      player.currentTime = hit.ratio * player.duration;
      player.play().catch(() => {});
    } else if (sameAsset && !player.paused) {
      player.pause();
    } else {
      player.play().catch(() => {});
    }
    redrawActiveViewers();
  }

  // --- Split View ---
  function populateSecondaryDocSelect() {
    const sel = $("secondary-doc-select");
    const prev = sel.value;
    sel.innerHTML = `<option value="">Choose reference note...</option>`;
    state.files.forEach((f) => {
      const opt = document.createElement("option");
      opt.value = f.rel_path;
      opt.textContent = f.rel_path;
      sel.appendChild(opt);
    });
    if (prev) sel.value = prev;
  }

  async function openSecondaryDoc(relPath) {
    const scroll = $("secondary-pages-scroll");
    if (!relPath) { scroll.innerHTML = ""; state.secondaryDoc = null; return; }
    try {
      const doc = await apiGet(`/api/local/document?path=${encodeURIComponent(relPath)}`);
      state.secondaryDoc = doc;
      state.secondaryRelPath = relPath;
      state.secondaryImageCache.clear();
      state.secondaryPdfCache.clear();
      state.secondaryRenderers = [];
      scroll.innerHTML = "";

      const z = Math.max(0.32, Math.min(1.0, (($("secondary-pane").clientWidth || 450) - 48) / ((doc.pages && doc.pages[0] && doc.pages[0].width) || 1240)));
      (doc.pages || []).forEach((pg, pageIdx) => {
        const wCss = Math.round(pg.width * z);
        const hCss = Math.round(pg.height * z);
        const wrap = document.createElement("div");
        wrap.className = "page-wrapper";
        wrap.style.width = `${wCss}px`;
        wrap.style.height = `${hCss}px`;
        const canvas = document.createElement("canvas");
        canvas.className = "page-canvas";
        canvas.style.width = `${wCss}px`;
        canvas.style.height = `${hCss}px`;
        const reqAsset = (assetName) => {
          if (state.secondaryImageCache.has(assetName)) return;
          const im = new Image();
          state.secondaryImageCache.set(assetName, im);
          im.onload = () => draw();
          im.src = `/api/local/asset?path=${encodeURIComponent(relPath)}&asset=${encodeURIComponent(assetName)}&token=${encodeURIComponent(state.localToken)}`;
        };
        const draw = () => drawPageToCanvas(canvas, doc, pg, pageIdx, z, state.secondaryImageCache, state.secondaryPdfCache, reqAsset);
        wrap.appendChild(canvas);
        scroll.appendChild(wrap);
        state.secondaryRenderers.push({ wrap, draw, rendered: false });
      });
      const obs = new IntersectionObserver((ents) => {
        ents.forEach((ent) => {
          if (ent.isIntersecting) {
            const f = state.secondaryRenderers.find((r) => r.wrap === ent.target);
            if (f && !f.rendered) { f.rendered = true; f.draw(); }
          }
        });
      }, { root: scroll, rootMargin: "250px" });
      state.secondaryRenderers.forEach((r) => obs.observe(r.wrap));
    } catch (err) {
      showToast(`Split load failed: ${err.message}`);
    }
  }

  // --- In-Document Search (Ctrl+F) ---
  function extractLocalDocPagesText(doc) {
    const out = [];
    (doc.pages || []).forEach((pg, idx) => {
      const parts = [];
      (pg.items || []).forEach((it) => {
        if (it.text) parts.push(it.text);
        if (it.label && it.label.text) parts.push(it.label.text);
      });
      const mks = (doc.markups && doc.markups[String(idx)]) || [];
      mks.forEach((m) => { if (m.text) parts.push(m.text); if (m.note) parts.push(m.note); });
      out.push({ page: idx, text: parts.join(" ") });
    });
    if (doc.flow && Array.isArray(doc.flow.blocks)) {
      const ft = doc.flow.blocks.map((b) => (b.runs || []).map((r) => r.text || "").join("")).join(" ");
      if (ft.trim()) out.push({ page: 0, text: ft });
    }
    return out;
  }

  async function runDocFind(q) {
    const doc = state.openDoc;
    const panel = $("tab-search");
    const countEl = $("doc-find-count");
    if (!doc || !q.trim()) {
      state.docFindMatches = [];
      countEl.textContent = "0 / 0";
      panel.innerHTML = `<div class="muted-small">Type a query in Find (Ctrl+F).</div>`;
      return;
    }
    let pagesText = [];
    try {
      const res = await apiGet(`/api/local/doc-text?path=${encodeURIComponent(state.openRelPath)}`);
      pagesText = res.pages || [];
    } catch (_) {
      pagesText = extractLocalDocPagesText(doc);
    }
    const needle = q.trim().toLowerCase();
    const matches = [];
    pagesText.forEach((p) => {
      const low = String(p.text || "").toLowerCase();
      const pos = low.indexOf(needle);
      if (pos >= 0) {
        const start = Math.max(0, pos - 24);
        const end = Math.min(p.text.length, pos + needle.length + 36);
        matches.push({ page: p.page || 0, snippet: p.text.slice(start, end) });
      }
    });
    state.docFindMatches = matches;
    state.docFindIndex = 0;
    countEl.textContent = matches.length > 0 ? `1 / ${matches.length}` : "0 / 0";
    panel.innerHTML = matches.length === 0
      ? `<div class="muted-small">No matches for "${escapeHtml(q)}".</div>`
      : "";
    matches.forEach((m, i) => {
      const row = document.createElement("div");
      row.className = "thumb-item";
      row.innerHTML = `<span class="muted-small">${escapeHtml(m.snippet)}</span><span class="badge">p.${m.page + 1}</span>`;
      row.onclick = () => {
        state.docFindIndex = i;
        countEl.textContent = `${i + 1} / ${matches.length}`;
        jumpToPage(m.page);
      };
      panel.appendChild(row);
    });
    if (matches.length > 0) jumpToPage(matches[0].page);
  }

  // --- Presentation Mode (F5) ---
  function enterPresentMode() {
    if (!state.openDoc || state.openDoc.format === "xcanvas") {
      showToast("Presentation mode is available for paged notes and PDFs.");
      return;
    }
    state.presenting = true;
    state.presentPage = 0;
    $("present-overlay").classList.remove("hidden");
    renderPresentPage();
  }

  function renderPresentPage() {
    const doc = state.openDoc;
    if (!doc || !state.presenting) return;
    const pages = doc.pages || [];
    const pg = pages[state.presentPage];
    if (!pg) return;
    const vw = window.innerWidth - 24;
    const vh = window.innerHeight - 24;
    const z = Math.min(vw / pg.width, vh / pg.height);
    const canvas = $("present-canvas");
    canvas.style.width = `${Math.round(pg.width * z)}px`;
    canvas.style.height = `${Math.round(pg.height * z)}px`;
    drawPageToCanvas(canvas, doc, pg, state.presentPage, z, state.imageCache, state.pdfPageCache, (a) => {
      if (state.imageCache.has(a)) return;
      const im = new Image();
      state.imageCache.set(a, im);
      im.onload = () => renderPresentPage();
      im.src = `/api/local/asset?path=${encodeURIComponent(state.openRelPath)}&asset=${encodeURIComponent(a)}&token=${encodeURIComponent(state.localToken)}`;
    });
    $("present-page-label").textContent = `${state.presentPage + 1} / ${pages.length}`;
  }

  // --- Command Palette (Ctrl+K) ---
  function openCommandPalette() {
    $("cmd-palette-modal").classList.remove("hidden");
    const inp = $("cmd-input");
    inp.value = "";
    inp.focus();
    renderCmdResults("");
  }

  function renderCmdResults(q) {
    const low = q.trim().toLowerCase();
    const items = [];
    const actions = [
      { label: "Sync Now", meta: "Pull updates from paired hub", run: () => $("btn-sync-now").click() },
      { label: "Toggle Split View", meta: "Viewer", run: () => $("btn-split-view").click() },
      { label: "Enter Presentation Mode", meta: "F5", run: () => enterPresentMode() },
      { label: "Export PDF / PNG", meta: "Viewer", run: () => $("btn-export-modal").classList.remove("hidden") },
      { label: "Mode: Dark", meta: "Theme", run: () => { state.mode = "dark"; applyTheme(); redrawActiveViewers(); persistLocalState(); } },
      { label: "Mode: Light", meta: "Theme", run: () => { state.mode = "light"; applyTheme(); redrawActiveViewers(); persistLocalState(); } },
      { label: "Mode: OLED Black", meta: "Theme", run: () => { state.mode = "oled"; applyTheme(); redrawActiveViewers(); persistLocalState(); } },
      { label: "Private Cloud & Diagnostics", meta: "Sync", run: () => { $("cloud-modal").classList.remove("hidden"); refreshCloudModal(); } },
    ];
    M3_PRESETS.forEach((p) => {
      actions.push({
        label: `Palette: ${p.name}`,
        meta: "Material 3",
        run: () => { state.preset = p.id; applyTheme(); redrawActiveViewers(); persistLocalState(); },
      });
    });

    state.files.forEach((f) => {
      if (!low || f.rel_path.toLowerCase().includes(low)) {
        items.push({ label: f.stem, meta: f.rel_path, run: () => openDocument(f.rel_path) });
      }
    });
    actions.forEach((a) => {
      if (!low || a.label.toLowerCase().includes(low) || a.meta.toLowerCase().includes(low)) {
        items.push(a);
      }
    });

    const box = $("cmd-results");
    box.innerHTML = "";
    items.slice(0, 28).forEach((it, idx) => {
      const div = document.createElement("div");
      div.className = "cmd-item" + (idx === 0 ? " selected" : "");
      div.innerHTML = `<span>${escapeHtml(it.label)}</span><span class="muted-small">${escapeHtml(it.meta)}</span>`;
      div.onclick = () => {
        $("cmd-palette-modal").classList.add("hidden");
        it.run();
      };
      box.appendChild(div);
    });
  }

  // --- Cloud & Diagnostics Modal ---
  async function refreshCloudModal() {
    const data = await apiGet("/api/local/cloud");
    const st = data.status;
    const pair = data.pairing;
    const ts = st.tailscale || {};
    const tsStatus = ts.running
      ? `<span style="color:var(--ok)">● Connected</span> (${ts.self_ips.join(", ")}${ts.self_dns_name ? " · " + ts.self_dns_name : ""})`
      : `<span style="color:var(--warn)">● Not connected</span> (${escapeHtml(ts.error || "Tailscale off")})`;

    $("cloud-net-summary").innerHTML = `
      <div><strong>Device:</strong> ${escapeHtml(st.device_name)}</div>
      <div><strong>Tailscale:</strong> ${tsStatus}</div>
      <div><strong>Wi-Fi LAN IPs:</strong> ${(st.lan_ips || []).join(", ") || "None"}</div>
      <div><strong>Notes Folder:</strong> ${escapeHtml(st.notes_dir)}</div>
      <div><strong>Port:</strong> ${st.port} · <strong>Seq:</strong> ${st.current_seq} · <strong>Mode:</strong> Read-Only Mirror</div>
    `;

    $("pair-qr").innerHTML = pair.qr_svg || "";
    $("pair-code-value").textContent = pair.code;
    const urlLines = [];
    if (pair.tailscale_url) urlLines.push(`Tailscale: <code>${escapeHtml(pair.tailscale_url)}</code>`);
    if (pair.magic_dns_url) urlLines.push(`MagicDNS: <code>${escapeHtml(pair.magic_dns_url)}</code>`);
    (pair.lan_urls || []).forEach((u) => urlLines.push(`Wi-Fi LAN: <code>${escapeHtml(u)}</code>`));
    $("pair-urls").innerHTML = urlLines.join("<br>");

    const tsPeers = $("tailscale-peers");
    tsPeers.innerHTML = "";
    (ts.peers || []).forEach((p) => {
      const row = document.createElement("div");
      row.className = "peer-row";
      row.innerHTML = `<span>${p.online ? "●" : "○"} <strong>${escapeHtml(p.hostname)}</strong> (${escapeHtml(p.os)})</span><span class="muted-small">${(p.ips || []).join(", ")}</span>`;
      tsPeers.appendChild(row);
    });
    if (!(ts.peers || []).length) tsPeers.innerHTML = `<div class="muted-small">No Tailscale peers visible.</div>`;

    const pairedList = $("paired-devices-list");
    pairedList.innerHTML = "";
    (st.paired_devices || []).forEach((d) => {
      const row = document.createElement("div");
      row.className = "peer-row";
      row.innerHTML = `<span><strong>${escapeHtml(d.name)}</strong> (${escapeHtml(d.platform)}) · ${formatDate(d.last_seen)}</span><button class="icon-btn small">Revoke</button>`;
      row.querySelector("button").onclick = async () => {
        await apiPost("/api/local/revoke-device", { device_id: d.device_id });
        refreshCloudModal();
      };
      pairedList.appendChild(row);
    });
    if (!(st.paired_devices || []).length) pairedList.innerHTML = `<div class="muted-small">No external devices paired yet.</div>`;

    const disc = st.discovered_hubs || [];
    $("discovered-hubs-list").innerHTML = disc.length
      ? "Discovered: " + disc.map((h) => `<a href="#" class="pick-hub" data-url="http://${h.tailscale_ip || h.sender_ip}:${h.port}">${escapeHtml(h.name)}</a>`).join(", ")
      : "No other hubs broadcasting on LAN.";
    document.querySelectorAll(".pick-hub").forEach((a) => {
      a.onclick = (e) => { e.preventDefault(); $("remote-hub-url").value = a.dataset.url; };
    });

    $("client-sync-status").textContent = data.remote_hub_url
      ? `Pulling read-only from: ${data.remote_hub_url}`
      : "Acting as standalone Hub (receiving source device pushes).";

    $("sync-events-log").innerHTML = (st.recent_events || [])
      .map((ev) => `<div>[${formatDate(ev.ts)}] ${escapeHtml(ev.type)} ${escapeHtml(ev.entry ? ev.entry.path : ev.device || "")}</div>`)
      .join("") || `<div class="muted-small">No sync activity yet.</div>`;

    const diagBox = $("diagnostics-box");
    try {
      const diag = await apiGet("/api/local/diagnostics");
      diagBox.innerHTML = `
        <div><strong>Backend:</strong> ${diag.read_only ? "Read-only mirror" : "Writable"} · <strong>Indexed docs:</strong> ${diag.indexed_docs ?? "?"}</div>
        <div><strong>Tools:</strong> cairo=${diag.cairo ? "ok" : "missing"}, pdftoppm=${diag.pdftoppm ? "ok" : "missing"}, rsvg=${diag.rsvg_convert ? "ok" : "missing"}</div>
      `;
    } catch (_) {
      diagBox.textContent = "Diagnostics endpoint unavailable — restart the backend service to enable it.";
    }
  }

  // --- WebSocket Live Reload ---
  function connectWebSocket() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/api/v1/events?token=${encodeURIComponent(state.localToken)}`);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "change" || msg.type === "sync_complete") {
          loadLibrary();
          if (msg.entry && msg.entry.path === state.openRelPath) {
            const tabIdx = state.tabs.findIndex((t) => t.relPath === state.openRelPath);
            if (tabIdx >= 0) state.tabs.splice(tabIdx, 1);
            openDocument(state.openRelPath);
            showToast("Updated from sync");
          }
        }
      } catch (_) {}
    };
    ws.onclose = () => setTimeout(connectWebSocket, 3000);
    state.ws = ws;
  }

  // --- Popovers ---
  function closeAllPopovers(exceptId) {
    ["filter-popover", "layers-popover", "theme-popover"].forEach((id) => {
      if (id !== exceptId) $(id).classList.add("hidden");
    });
  }

  function wirePopover(btnId, popId) {
    $(btnId).onclick = (ev) => {
      ev.stopPropagation();
      const pop = $(popId);
      const willOpen = pop.classList.contains("hidden");
      closeAllPopovers(popId);
      pop.classList.toggle("hidden", !willOpen);
    };
    $(popId).onclick = (ev) => ev.stopPropagation();
  }

  function wireEvents() {
    document.addEventListener("click", () => closeAllPopovers(null));
    wirePopover("btn-filter-popover", "filter-popover");
    wirePopover("btn-layers-popover", "layers-popover");
    wirePopover("btn-theme-popover", "theme-popover");

    // Theme surface mode
    document.querySelectorAll(".mode-btn").forEach((b) => {
      b.onclick = () => {
        state.mode = b.dataset.mode;
        applyTheme();
        redrawActiveViewers();
        persistLocalState();
      };
    });

    // Explorer controls
    $("btn-back-explorer").onclick = closeViewer;
    $("btn-refresh").onclick = () => loadLibrary().then(() => showToast("Rescanned folder"));
    $("search-input").oninput = (e) => {
      state.search = e.target.value;
      clearTimeout(_searchDebounce);
      _searchDebounce = setTimeout(() => runExplorerSearch(state.search), 160);
    };
    $("sort-select").onchange = (e) => {
      state.sortBy = e.target.value;
      persistLocalState();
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
    $("btn-flat-toggle").onclick = () => {
      state.showAllFlat = !state.showAllFlat;
      renderFiles();
    };
    $("btn-view-mode").onclick = () => {
      state.viewMode = state.viewMode === "grid" ? "list" : "grid";
      $("btn-view-mode").textContent = state.viewMode === "grid" ? "Grid" : "List";
      persistLocalState();
      renderFiles();
    };

    // Filter popover
    $("paper-theme-select").onchange = (e) => {
      state.paperTheme = e.target.value;
      persistLocalState();
      redrawActiveViewers();
    };
    ["contrast", "invert", "brightness", "sepia"].forEach((k) => {
      $(`pdf-${k}`).oninput = (e) => {
        state.pdfFilterManual = true;
        state.pdfFilter[k] = Number(e.target.value);
        $(`pdf-${k}-val`).textContent = `${state.pdfFilter[k]}%`;
        redrawActiveViewers();
      };
      $(`pdf-${k}`).onchange = () => persistLocalState();
    });
    document.querySelectorAll("#pdf-filter-presets .mini-chip").forEach((btn) => {
      btn.onclick = () => {
        const preset = R.PDF_FILTER_PRESETS[btn.dataset.preset];
        if (!preset) return;
        state.pdfFilterManual = true;
        state.pdfFilter = Object.assign({}, preset);
        syncFilterControlsToUI();
        persistLocalState();
        redrawActiveViewers();
      };
    });
    $("chk-adapt-ink").onchange = (e) => {
      state.adaptInk = e.target.checked;
      persistLocalState();
      redrawActiveViewers();
    };
    $("btn-filter-reset").onclick = () => {
      state.paperTheme = "auto";
      state.adaptInk = false;
      state.pdfFilterManual = false;
      state.pdfFilter = { contrast: 100, invert: 0, brightness: 100, sepia: 0 };
      syncFilterControlsToUI();
      persistLocalState();
      redrawActiveViewers();
    };

    // Layers & Tape popover
    ["template", "markups", "images", "shapes", "text", "ink", "tape"].forEach((k) => {
      $(`chk-layer-${k}`).onchange = (e) => {
        state.layers[k] = e.target.checked;
        redrawActiveViewers();
      };
    });
    const setAllTape = (peeled) => {
      if (!state.openDoc) return;
      const list = state.openDoc.format === "xcanvas"
        ? [{ items: state.openDoc.items || [] }]
        : (state.openDoc.pages || []);
      list.forEach((p) => (p.items || []).forEach((it) => { if (it.kind === "tape") it._peeled = peeled; }));
      redrawActiveViewers();
    };
    $("btn-reveal-all-tape").onclick = () => setAllTape(true);
    $("btn-hide-all-tape").onclick = () => setAllTape(false);

    // Zoom Pill controls
    const changeZoom = (mult) => {
      if (!state.openDoc) return;
      if (state.openDoc.format === "xcanvas") {
        state.infZoom = Math.max(0.12, Math.min(5.0, state.infZoom * mult));
        renderInfiniteCanvas();
      } else {
        state.zoom = Math.max(0.25, Math.min(3.0, state.zoom * mult));
        const curTab = state.tabs.find((t) => t.relPath === state.openRelPath);
        if (curTab) curTab.zoom = state.zoom;
        renderPagedScroll();
      }
      bumpZoomPill();
    };
    $("btn-zoom-in").onclick = () => changeZoom(1.15);
    $("btn-zoom-out").onclick = () => changeZoom(1 / 1.15);
    $("btn-zoom-fit").onclick = () => {
      if (!state.openDoc || state.openDoc.format === "xcanvas") return;
      const first = (state.openDoc.pages || [])[0];
      if (!first) return;
      const stageW = ($("primary-pane").clientWidth || 900) - 56;
      state.zoom = Math.max(0.3, Math.min(2.2, stageW / first.width));
      renderPagedScroll();
      bumpZoomPill();
    };
    $("btn-zoom-lock").onclick = () => {
      state.zoomLocked = !state.zoomLocked;
      $("btn-zoom-lock").classList.toggle("active", state.zoomLocked);
      bumpZoomPill();
    };
    $("viewer-stage").addEventListener("mousemove", (ev) => {
      if (state.openDoc && ev.clientY > window.innerHeight - 120) bumpZoomPill();
    });
    $("pages-scroll").addEventListener(
      "wheel",
      (ev) => {
        if (ev.ctrlKey) {
          ev.preventDefault();
          changeZoom(ev.deltaY < 0 ? 1.1 : 1 / 1.1);
        }
      },
      { passive: false }
    );

    // Sidebar tabs
    $("btn-toggle-sidebar").onclick = () => $("viewer-sidebar").classList.toggle("hidden");
    document.querySelectorAll(".vtab").forEach((t) => {
      t.onclick = () => selectSidebarTab(t.dataset.tab);
    });

    // Split View
    $("btn-split-view").onclick = () => {
      state.splitActive = !state.splitActive;
      $("secondary-pane").classList.toggle("hidden", !state.splitActive);
      $("btn-split-view").classList.toggle("active", state.splitActive);
      if (state.splitActive && !$("secondary-doc-select").value && state.openRelPath) {
        populateSecondaryDocSelect();
      }
    };
    $("secondary-close").onclick = () => {
      state.splitActive = false;
      $("secondary-pane").classList.add("hidden");
      $("btn-split-view").classList.remove("active");
    };
    $("secondary-doc-select").onchange = (e) => openSecondaryDoc(e.target.value);

    // In-doc Find
    const openFind = () => {
      if (!state.openDoc) return;
      $("doc-find-bar").classList.remove("hidden");
      $("doc-find-input").focus();
      selectSidebarTab("search");
    };
    $("btn-doc-find").onclick = openFind;
    $("btn-find-close").onclick = () => $("doc-find-bar").classList.add("hidden");
    $("doc-find-input").oninput = (e) => runDocFind(e.target.value);
    $("btn-find-next").onclick = () => {
      if (!state.docFindMatches.length) return;
      state.docFindIndex = (state.docFindIndex + 1) % state.docFindMatches.length;
      $("doc-find-count").textContent = `${state.docFindIndex + 1} / ${state.docFindMatches.length}`;
      jumpToPage(state.docFindMatches[state.docFindIndex].page);
    };
    $("btn-find-prev").onclick = () => {
      if (!state.docFindMatches.length) return;
      state.docFindIndex = (state.docFindIndex - 1 + state.docFindMatches.length) % state.docFindMatches.length;
      $("doc-find-count").textContent = `${state.docFindIndex + 1} / ${state.docFindMatches.length}`;
      jumpToPage(state.docFindMatches[state.docFindIndex].page);
    };

    // Presentation mode
    $("btn-present-mode").onclick = enterPresentMode;
    $("btn-present-exit").onclick = () => {
      state.presenting = false;
      $("present-overlay").classList.add("hidden");
    };
    $("btn-present-prev").onclick = () => {
      if (state.presentPage > 0) { state.presentPage--; renderPresentPage(); }
    };
    $("btn-present-next").onclick = () => {
      const total = (state.openDoc && state.openDoc.pages ? state.openDoc.pages.length : 1);
      if (state.presentPage < total - 1) { state.presentPage++; renderPresentPage(); }
    };
    $("btn-present-laser").onclick = () => {
      state.presentLaser = !state.presentLaser;
      $("btn-present-laser").classList.toggle("active", state.presentLaser);
      if (!state.presentLaser) $("present-laser").classList.add("hidden");
    };
    $("present-overlay").addEventListener("pointermove", (e) => {
      const laser = $("present-laser");
      if (state.presenting && state.presentLaser) {
        laser.classList.remove("hidden");
        laser.style.left = `${e.clientX}px`;
        laser.style.top = `${e.clientY}px`;
      } else {
        laser.classList.add("hidden");
      }
      $("present-overlay").classList.toggle("show-cursor", !state.presentLaser || e.clientY > window.innerHeight - 90);
    });

    // Export modal
    $("btn-export-modal").onclick = () => {
      $("export-status").textContent = "";
      $("export-modal").classList.remove("hidden");
    };
    $("btn-export-confirm").onclick = async () => {
      if (!state.openRelPath) return;
      const fmt = $("export-format").value;
      const pages = $("export-pages").value.trim();
      const includeTape = $("export-include-tape").checked ? "1" : "0";
      const adaptInk = $("export-adapt-ink").checked ? "1" : "0";
      const url = `/api/local/export?path=${encodeURIComponent(state.openRelPath)}&format=${encodeURIComponent(fmt)}&pages=${encodeURIComponent(pages)}&include_tape=${includeTape}&adapt_ink=${adaptInk}&token=${encodeURIComponent(state.localToken)}`;
      $("export-status").textContent = "Rendering export...";
      try {
        const res = await fetch(url);
        if (!res.ok) throw new Error(res.status === 404 ? "Export endpoint unavailable — restart the backend service to enable it." : await res.text());
        const blob = await res.blob();
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `${(state.openDoc && state.openDoc.title) || "xnote"}.${fmt}`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
        $("export-modal").classList.add("hidden");
        showToast(`Exported ${fmt.toUpperCase()}`);
      } catch (err) {
        $("export-status").textContent = `Export failed: ${err.message}`;
      }
    };

    // Command Palette
    $("btn-cmd-palette").onclick = openCommandPalette;
    $("cmd-input").oninput = (e) => renderCmdResults(e.target.value);
    $("cmd-input").onkeydown = (e) => {
      if (e.key === "Enter") {
        const first = $("cmd-results").querySelector(".cmd-item");
        if (first) first.click();
      }
    };

    // Modals & Cloud
    document.querySelectorAll(".modal-close").forEach((b) => {
      b.onclick = () => $(b.dataset.close).classList.add("hidden");
    });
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
        showToast(`Paired & pulled (${res.report.pulled} pulled)`);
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
        showToast(`Synced: ${r.pulled} pulled (${formatSize(r.bytes_saved_by_delta)} saved)`);
        loadLibrary();
      } catch (err) {
        showToast(`Sync failed: ${err.message}`);
      }
    };

    // Waypoints & Infinite canvas pan/wheel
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
    const infCanvas = $("infinite-canvas");
    let dragging = false, dragX = 0, dragY = 0;
    infCanvas.addEventListener("pointerdown", (e) => {
      dragging = true; dragX = e.clientX; dragY = e.clientY;
      infCanvas.setPointerCapture(e.pointerId);
    });
    infCanvas.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      state.infPanX -= (e.clientX - dragX) / state.infZoom;
      state.infPanY -= (e.clientY - dragY) / state.infZoom;
      dragX = e.clientX; dragY = e.clientY;
      renderInfiniteCanvas();
    });
    infCanvas.addEventListener("pointerup", () => { dragging = false; });
    infCanvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      state.infZoom = Math.max(0.1, Math.min(5.0, state.infZoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12)));
      renderInfiniteCanvas();
      bumpZoomPill();
    }, { passive: false });

    // Audio player event sync back to canvas AudioPills
    const player = $("audio-player");
    ["play", "pause", "ended", "timeupdate", "loadedmetadata"].forEach((evName) => {
      player.addEventListener(evName, () => {
        state.audioState.playing = !player.paused && !player.ended;
        state.audioState.currentTime = player.currentTime || 0;
        state.audioState.duration = Number.isFinite(player.duration) ? player.duration : state.audioState.rec_ms / 1000;
        if (state.openDoc) redrawActiveViewers();
      });
    });
    $("audio-dock-close").onclick = () => {
      player.pause();
      state.audioState.playing = false;
      $("audio-dock").classList.add("hidden");
      redrawActiveViewers();
    };

    // Global Keyboard Shortcuts
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openCommandPalette();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f" && state.openDoc) {
        e.preventDefault();
        openFind();
      } else if (e.key === "F5" && state.openDoc) {
        e.preventDefault();
        enterPresentMode();
      } else if (e.key === "Escape") {
        if (state.presenting) {
          state.presenting = false;
          $("present-overlay").classList.add("hidden");
        } else if (!$("cmd-palette-modal").classList.contains("hidden")) {
          $("cmd-palette-modal").classList.add("hidden");
        } else if (!$("export-modal").classList.contains("hidden")) {
          $("export-modal").classList.add("hidden");
        } else if (!$("cloud-modal").classList.contains("hidden")) {
          $("cloud-modal").classList.add("hidden");
        } else {
          closeAllPopovers(null);
        }
      } else if (state.presenting) {
        if (e.key === "ArrowRight" || e.key === " ") $("btn-present-next").click();
        else if (e.key === "ArrowLeft") $("btn-present-prev").click();
        else if (e.key.toLowerCase() === "l") $("btn-present-laser").click();
      }
    });

    window.addEventListener("resize", () => {
      if (state.openDoc && state.openDoc.format === "xcanvas") renderInfiniteCanvas();
      if (state.presenting) renderPresentPage();
    });
  }

  async function boot() {
    renderPresetGrid();
    const bootRes = await fetch("/api/local/bootstrap");
    const bootData = await bootRes.json();
    state.localToken = bootData.local_token;
    await loadLocalState();
    applyTheme();
    wireEvents();
    await loadLibrary();
    connectWebSocket();
    apiPost("/api/local/on-open-sync", {})
      .then((res) => {
        if (res && (res.local_changes > 0 || (res.report && (res.report.pulled > 0 || res.report.deleted_local > 0)))) {
          loadLibrary();
        }
      })
      .catch(() => {});
  }

  boot().catch((e) => console.error("Boot error:", e));
})();
