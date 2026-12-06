/* Lab IDE: Monaco editor with language servers (Terraform, Python) over WebSockets,
   an xterm.js terminal, a file tree with autosave, checks, hints and the reference solution. */
(function () {
  "use strict";
  const CL = window.CL;
  const cfg = window.CL_LAB;
  const base = "/api/labs/" + cfg.course + "/" + cfg.lab;
  const wsBase = "/ws/labs/" + cfg.course + "/" + cfg.lab;
  const storeKey = "cl-lab:" + cfg.course + "/" + cfg.lab;
  const SAVE_DELAY = 700;

  /* Editor and terminal objects live outside Alpine: they must not be wrapped in reactive proxies. */
  const S = {
    monaco: null, editor: null, root: "", models: new Map(), viewStates: new Map(),
    servers: [], lsp: {}, term: null, fit: null, socket: null, retry: 0, diff: null, diffModels: [],
  };
  let ui = null; // the Alpine component (reactive proxy)

  const clamp = function (v, lo, hi) { return Math.max(lo, Math.min(hi, v)); };
  const wsUrl = function (path) { return (location.protocol === "https:" ? "wss://" : "ws://") + location.host + path; };
  const fileUrl = function (path) { return base + "/file?path=" + encodeURIComponent(path); };
  const readStore = function () { try { return JSON.parse(localStorage.getItem(storeKey) || "{}"); } catch (_) { return {}; } };
  const writeStore = function (patch) { localStorage.setItem(storeKey, JSON.stringify(Object.assign(readStore(), patch))); };

  function languageFor(path) {
    const name = path.split("/").pop().toLowerCase();
    const rules = [
      [/\.tf$/, "terraform"], [/\.tfvars$/, "terraform-vars"], [/\.hcl$/, "hcl"], [/\.py$/, "python"],
      [/\.(json|tfstate|backup)$/, "json"], [/\.ya?ml$/, "yaml"], [/\.md$/, "markdown"], [/(\.sh|\.bash|^\.bashrc)$/, "shell"],
      [/^dockerfile$|\.dockerfile$/, "dockerfile"], [/\.js$/, "javascript"], [/\.ts$/, "typescript"], [/\.(toml|ini|cfg)$/, "ini"],
    ];
    for (const [re, lang] of rules) if (re.test(name)) return lang;
    return "plaintext";
  }
  /* Read-only views use look-alike languages so the language servers ignore them. */
  function viewLanguage(path) {
    const lang = languageFor(path);
    return { terraform: "hcl", "terraform-vars": "hcl", python: "python-view" }[lang] || lang;
  }

  /* ------------------------------------------------------------------ Monaco */
  function loadMonaco() {
    return new Promise(function (resolve, reject) {
      window.require.config({ paths: { vs: "/static/vendor/monaco/vs" } });
      window.require(["vs/editor/editor.main"], function (m) { resolve(window.monaco || m); }, reject);
    });
  }

  async function registerLanguages(monaco) {
    const known = monaco.languages.getLanguages();
    const define = async function (id, aliases, source) {
      monaco.languages.register({ id: id, aliases: aliases });
      if (source && source.loader) {
        const mod = await source.loader();
        monaco.languages.setMonarchTokensProvider(id, mod.language);
        monaco.languages.setLanguageConfiguration(id, mod.conf);
      }
    };
    const hcl = known.find(function (l) { return l.id === "hcl"; });
    const python = known.find(function (l) { return l.id === "python"; });
    await define("terraform", ["Terraform"], hcl);
    await define("terraform-vars", ["Terraform variables"], hcl);
    await define("python-view", ["Python"], python);
  }

  /* ------------------------------------------------------------------ theme */
  // Monaco and xterm.js take colours as #rrggbb or #rrggbbaa.
  function hexColor(value) {
    const m = value.match(/^rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)(?:[,\s/]+([\d.]+))?\s*\)$/);
    if (!m) return value;
    const hex = function (n) { return ("0" + Math.round(n).toString(16)).slice(-2); };
    return "#" + hex(m[1]) + hex(m[2]) + hex(m[3]) + (m[4] === undefined ? "" : hex(parseFloat(m[4]) * 255));
  }

  // Monaco's themes have their own greys. These take the app's, so the editor, its tabs and its
  // popups match the page. Redefined from the CSS variables whenever the theme changes.
  function editorTheme() {
    const v = function (name) { return hexColor(CL.cssVar(name)); };
    const dark = CL.isDark();
    const name = dark ? "cloudlearn-dark" : "cloudlearn-light";
    S.monaco.editor.defineTheme(name, {
      base: dark ? "vs-dark" : "vs",
      inherit: true,
      rules: [],
      colors: {
        "editor.background": v("--surface"),
        "editorGutter.background": v("--surface"),
        "editor.lineHighlightBackground": v("--surface-2"),
        "editor.lineHighlightBorder": "#00000000",
        "editorLineNumber.foreground": v("--text-3"),
        "editorLineNumber.activeForeground": v("--text-2"),
        "editorWidget.background": v("--surface-2"),
        "editorWidget.border": v("--border-strong"),
        "editorHoverWidget.background": v("--surface-2"),
        "editorHoverWidget.border": v("--border-strong"),
        "editorSuggestWidget.background": v("--surface-2"),
        "editorSuggestWidget.border": v("--border-strong"),
        "focusBorder": v("--accent"),
        // Solution diff: the app's green and red instead of Monaco's olive.
        "diffEditor.insertedLineBackground": "#0aac231f",
        "diffEditor.insertedTextBackground": "#0aac2338",
        "diffEditor.removedLineBackground": "#dc3c3d1f",
        "diffEditor.removedTextBackground": "#dc3c3d38",
      },
    });
    return name;
  }

  // The terminal is dark in both themes. ANSI colours are VS Code's, readable on dark grey.
  function terminalTheme() {
    const bg = hexColor(CL.cssVar("--terminal-bg"));
    return {
      background: bg, foreground: hexColor(CL.cssVar("--terminal-fg")), cursor: "#84b9f3", cursorAccent: bg,
      selectionBackground: "#2370cd80",
      black: "#000000", red: "#cd3131", green: "#0dbc79", yellow: "#e5e510",
      blue: "#2472c8", magenta: "#bc3fbc", cyan: "#11a8cd", white: "#e5e5e5",
      brightBlack: "#666666", brightRed: "#f14c4c", brightGreen: "#23d18b", brightYellow: "#f5f543",
      brightBlue: "#3b8eea", brightMagenta: "#d670d6", brightCyan: "#29b8db", brightWhite: "#e5e5e5",
    };
  }

  window.addEventListener("cl-theme", function () {
    if (S.monaco) S.monaco.editor.setTheme(editorTheme());
    if (S.term) S.term.options.theme = terminalTheme();
  });

  function createEditor(el) {
    const monaco = S.monaco;
    S.editor = monaco.editor.create(el, {
      model: null,
      theme: editorTheme(),
      automaticLayout: true,
      fontSize: 14,
      fontFamily: getComputedStyle(document.documentElement).getPropertyValue("--mono").trim(),
      minimap: { enabled: false },
      scrollBeyondLastLine: false,
      tabSize: 2,
      fixedOverflowWidgets: true,
      renderWhitespace: "selection",
      padding: { top: 10 },
      quickSuggestions: { other: true, comments: false, strings: true },
      suggest: { showWords: false },
      "semanticHighlighting.enabled": true,
    });
    S.editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, function () { saveAll(); });
  }

  /* ------------------------------------------------------------------ files */
  async function ensureModel(path) {
    if (S.models.has(path)) return S.models.get(path);
    const data = await CL.api("GET", fileUrl(path));
    if (!data) return null;
    const uri = S.monaco.Uri.file(S.root + "/" + path);
    let model = S.monaco.editor.getModel(uri);
    if (model) model.setValue(data.content);
    else model = S.monaco.editor.createModel(data.content, languageFor(path), uri);
    const entry = { model: model, mtime: data.mtime, saved: model.getAlternativeVersionId(), timer: null, remote: false };
    entry.listener = model.onDidChangeContent(function () { onEdit(path, entry); });
    S.models.set(path, entry);
    connectLsp(languageFor(path));
    return entry;
  }

  function dirty(entry) { return entry.model.getAlternativeVersionId() !== entry.saved; }
  function anyDirty() { for (const e of S.models.values()) if (dirty(e)) return true; return false; }

  function onEdit(path, entry) {
    if (entry.remote) return;
    ui.setDirty(path, dirty(entry));
    ui.saveState = anyDirty() ? "unsaved" : "saved";
    clearTimeout(entry.timer);
    entry.timer = setTimeout(function () { save(path); }, SAVE_DELAY);
  }

  async function save(path) {
    const entry = S.models.get(path);
    if (!entry) return true;
    clearTimeout(entry.timer);
    entry.timer = null;
    const version = entry.model.getAlternativeVersionId();
    if (version === entry.saved) return true;
    ui.saveState = "saving";
    const res = await CL.api("PUT", fileUrl(path), { content: entry.model.getValue() });
    if (!res) { ui.saveState = "error"; return false; }
    entry.saved = version;
    entry.mtime = res.mtime;
    ui.setDirty(path, dirty(entry));
    ui.saveState = anyDirty() ? "unsaved" : "saved";
    return true;
  }

  async function saveAll() {
    const results = await Promise.all(Array.from(S.models.keys()).map(save));
    return results.every(Boolean);
  }

  /* Pick up changes made outside the editor (terraform fmt, the terminal, a reset). */
  async function refreshTree(quiet) {
    const data = await CL.api("GET", base + "/tree", undefined, { quiet: quiet });
    if (!data) return;
    ui.entries = data.entries;
    const onDisk = new Map(data.entries.filter(function (e) { return e.type === "file"; }).map(function (e) { return [e.path, e]; }));
    for (const [path, entry] of S.models) {
      const disk = onDisk.get(path);
      if (!disk || !disk.mtime || disk.mtime === entry.mtime || dirty(entry) || entry.timer) continue;
      const file = await CL.api("GET", fileUrl(path), undefined, { quiet: true });
      if (!file || file.content === entry.model.getValue()) { if (file) entry.mtime = file.mtime; continue; }
      entry.remote = true;
      entry.model.pushEditOperations([], [{ range: entry.model.getFullModelRange(), text: file.content }], function () { return null; });
      entry.remote = false;
      entry.saved = entry.model.getAlternativeVersionId();
      entry.mtime = file.mtime;
      ui.setDirty(path, false);
    }
  }

  function closeModel(path) {
    const entry = S.models.get(path);
    if (!entry) return;
    clearTimeout(entry.timer);
    entry.listener.dispose();
    entry.model.dispose();
    S.models.delete(path);
    S.viewStates.delete(path);
  }

  /* ------------------------------------------------------------------ language servers */
  function setLsp(name, state) { ui.lsp = Object.assign({}, ui.lsp, { [name]: state }); }

  async function connectLsp(language) {
    const server = S.servers.find(function (s) { return s.languages.indexOf(language) >= 0; });
    if (!server || S.lsp[server.name] || !S.monaco.lsp) return;
    S.lsp[server.name] = { state: "connecting" };
    setLsp(server.name, "connecting");
    try {
      const transport = await S.monaco.lsp.WebSocketTransport.connectTo({ address: wsUrl(wsBase + "/lsp/" + server.name) });
      const client = new S.monaco.lsp.MonacoLspClient(transport);
      S.lsp[server.name] = { state: "ready", transport: transport, client: client };
      setLsp(server.name, "ready");
      transport.socket.addEventListener("close", function () {
        setLsp(server.name, "closed");
        // The client cannot be shut down and keeps syncing edits: drop them quietly instead of
        // logging an error for each one. "reconnect" in the status bar starts a fresh client.
        transport.socket.send = function () {};
      });
    } catch (err) {
      S.lsp[server.name] = { state: "error" };
      setLsp(server.name, "error");
    }
  }

  /* ------------------------------------------------------------------ terminal */
  function send(message) {
    if (S.socket && S.socket.readyState === WebSocket.OPEN) S.socket.send(JSON.stringify(message));
  }

  function startTerminal(el) {
    const term = new window.Terminal({
      fontFamily: getComputedStyle(document.documentElement).getPropertyValue("--mono").trim(),
      fontSize: 13,
      cursorBlink: true,
      scrollback: 5000,
      theme: terminalTheme(),
    });
    const fit = new window.FitAddon.FitAddon();
    term.loadAddon(fit);
    term.open(el);
    S.term = term;
    S.fit = fit;
    try { fit.fit(); } catch (_) { /* hidden */ }
    term.onData(function (data) {
      if (ui.shellExited) { ui.shellExited = false; term.reset(); send({ t: "restart" }); return; }
      send({ t: "i", d: data });
    });
    term.onResize(function (size) { send({ t: "r", rows: size.rows, cols: size.cols }); });
    if ("ResizeObserver" in window) new ResizeObserver(function () { try { fit.fit(); } catch (_) { /* hidden */ } }).observe(el);
    connectTerminal();
  }

  function connectTerminal() {
    ui.termState = "connecting";
    const ws = new WebSocket(wsUrl(wsBase + "/terminal"));
    ws.binaryType = "arraybuffer";
    S.socket = ws;
    let first = true;
    ws.onopen = function () {
      ui.termState = "connected";
      S.retry = 0;
      send({ t: "r", rows: S.term.rows, cols: S.term.cols });
    };
    ws.onmessage = function (event) {
      if (typeof event.data === "string") {
        let message = {};
        try { message = JSON.parse(event.data); } catch (_) { /* ignore */ }
        if (message.t === "exit") {
          ui.shellExited = true;
          S.term.write("\r\n\x1b[2m[the shell exited — press any key for a new one]\x1b[0m\r\n");
        }
        return;
      }
      if (first) { S.term.reset(); first = false; } // the runner replays recent output when we (re)connect
      S.term.write(new Uint8Array(event.data));
    };
    ws.onclose = function () {
      if (S.socket !== ws) return;
      ui.termState = "disconnected";
      const delay = Math.min(15000, 1000 * Math.pow(2, S.retry++));
      setTimeout(function () { if (S.socket === ws) connectTerminal(); }, delay);
    };
  }

  /* ------------------------------------------------------------------ layout */
  function initGutters(root) {
    const body = root.querySelector(".ide-body");
    const center = root.querySelector(".ide-center");
    const layout = readStore().layout || {};
    if (layout.tree) body.style.setProperty("--tree-w", layout.tree + "px");
    if (layout.panel) body.style.setProperty("--panel-w", layout.panel + "px");
    if (layout.term) center.style.setProperty("--term-h", layout.term + "px");
    root.querySelectorAll("[data-resize]").forEach(function (gutter) {
      gutter.addEventListener("pointerdown", function (e) {
        e.preventDefault();
        gutter.setPointerCapture(e.pointerId);
        gutter.classList.add("dragging");
        const kind = gutter.dataset.resize, x0 = e.clientX, y0 = e.clientY;
        const start = {
          tree: body.querySelector(".ide-tree").offsetWidth,
          panel: body.querySelector(".ide-panel").offsetWidth,
          term: center.querySelector(".terminal-wrap").offsetHeight,
        };
        const sizes = {};
        const move = function (ev) {
          if (kind === "tree") { sizes.tree = clamp(start.tree + ev.clientX - x0, 150, 480); body.style.setProperty("--tree-w", sizes.tree + "px"); }
          if (kind === "panel") { sizes.panel = clamp(start.panel - (ev.clientX - x0), 260, 760); body.style.setProperty("--panel-w", sizes.panel + "px"); }
          if (kind === "term") { sizes.term = clamp(start.term - (ev.clientY - y0), 90, center.offsetHeight - 120); center.style.setProperty("--term-h", sizes.term + "px"); }
        };
        const up = function () {
          gutter.classList.remove("dragging");
          gutter.removeEventListener("pointermove", move);
          gutter.removeEventListener("pointerup", up);
          writeStore({ layout: Object.assign(readStore().layout || {}, sizes) });
        };
        gutter.addEventListener("pointermove", move);
        gutter.addEventListener("pointerup", up);
      });
    });
  }

  async function loadCloud() {
    ui.cloud = await CL.api("GET", "/api/cloud/status", undefined, { quiet: true });
  }

  /* ------------------------------------------------------------------ Alpine component */
  document.addEventListener("alpine:init", function () {
    window.Alpine.data("labIde", function () {
      return {
        cfg: cfg, entries: [], collapsed: {}, tabs: [], active: null,
        panelOpen: readStore().panelOpen !== false, tab: cfg.completed ? "checks" : "guide",
        checks: cfg.checks.map(function (name) {
          const last = (cfg.lastResults || []).find(function (r) { return r.name === name; });
          return { name: name, status: last ? (last.passed ? "pass" : "fail") : "pending", output: "", hint_html: null, open: false, duration: "" };
        }),
        checking: false, completed: cfg.completed, hints: cfg.hints.slice(), hintsTotal: cfg.hintsTotal,
        solutionViewed: cfg.solutionViewed, solution: null, termState: "connecting", shellExited: false,
        lsp: {}, saveState: "saved", ready: false, error: null, cloud: null,

        get rows() {
          return this.entries.map(function (e) {
            const parts = e.path.split("/");
            return Object.assign({}, e, { name: parts[parts.length - 1], depth: parts.length - 1 });
          });
        },
        get visibleRows() {
          const collapsed = this.collapsed;
          return this.rows.filter(function (r) {
            const parts = r.path.split("/");
            for (let i = 1; i < parts.length; i++) if (collapsed[parts.slice(0, i).join("/")]) return false;
            return true;
          });
        },
        get passedCount() { return this.checks.filter(function (c) { return c.status === "pass"; }).length; },
        get saveLabel() { return { saved: this.tabs.length ? "All saved" : "", saving: "Saving…", unsaved: "Unsaved", error: "Save failed" }[this.saveState]; },
        get cloudState() { return this.cloud === null ? "" : this.cloud && this.cloud.up ? "ok" : "bad"; },
        get cloudLabel() { return this.cloud === null ? "AWS…" : this.cloud && this.cloud.up ? this.cloud.name : "AWS offline"; },
        get cloudTitle() { return this.cloud && this.cloud.up ? "AWS emulator at " + this.cloud.endpoint : "The AWS emulator is not reachable"; },

        init: async function () {
          ui = this;
          initGutters(this.$root);
          const lab = await CL.api("POST", base + "/init", { force: false });
          loadCloud();
          setInterval(loadCloud, 60000);
          if (!lab) { this.error = "Could not prepare the lab workspace. Is the lab runner running?"; return; }
          S.root = lab.root;
          this.entries = lab.entries;
          const info = await CL.api("GET", "/api/runner/info", undefined, { quiet: true });
          S.servers = (info && info.lsp) || [];
          startTerminal(this.$refs.terminal);
          try {
            S.monaco = await loadMonaco();
            await registerLanguages(S.monaco);
          } catch (err) {
            this.error = "The code editor could not be loaded (" + err + ").";
            return;
          }
          createEditor(this.$refs.editor);
          this.ready = true;
          const files = new Set(this.entries.filter(function (e) { return e.type === "file"; }).map(function (e) { return e.path; }));
          const saved = readStore();
          let open = (saved.tabs || []).filter(function (p) { return files.has(p); });
          if (!open.length) open = cfg.open.filter(function (p) { return files.has(p); });
          if (!open.length) {
            const first = Array.from(files).find(function (p) { return p.endsWith(".tf"); }) || Array.from(files)[0];
            if (first) open = [first];
          }
          for (const path of open) await this.openFile(path, true);
          const active = saved.active && open.indexOf(saved.active) >= 0 ? saved.active : open[0];
          if (active) this.activate(active);
          setInterval(function () { if (!document.hidden) refreshTree(true); }, 3000);
          window.addEventListener("beforeunload", function (e) { if (anyDirty()) { saveAll(); e.preventDefault(); } });
        },

        persistTabs: function () { writeStore({ tabs: this.tabs.map(function (t) { return t.path; }), active: this.active }); },
        setDirty: function (path, flag) { const tab = this.tabs.find(function (t) { return t.path === path; }); if (tab) tab.dirty = flag; },
        rowIcon: function (row) { return CL.icon(row.type === "dir" ? "folder" : "file", "sm"); },
        toggleDir: function (row) { if (!row.hidden) this.collapsed = Object.assign({}, this.collapsed, { [row.path]: !this.collapsed[row.path] }); },

        openFile: async function (path, background) {
          if (!S.monaco) return;
          const entry = await ensureModel(path);
          if (!entry) return;
          if (!this.tabs.find(function (t) { return t.path === path; })) this.tabs.push({ path: path, dirty: false });
          if (!background) this.activate(path);
          this.persistTabs();
        },
        activate: function (path) {
          const entry = S.models.get(path);
          if (!entry) { this.openFile(path); return; }
          if (this.active && S.models.has(this.active)) S.viewStates.set(this.active, S.editor.saveViewState());
          S.editor.setModel(entry.model);
          const view = S.viewStates.get(path);
          if (view) S.editor.restoreViewState(view);
          S.editor.focus();
          this.active = path;
          this.persistTabs();
        },
        closeTab: async function (path) {
          await save(path);
          const index = this.tabs.findIndex(function (t) { return t.path === path; });
          if (index < 0) return;
          this.tabs.splice(index, 1);
          if (this.active === path) {
            const next = this.tabs[Math.min(index, this.tabs.length - 1)];
            if (next) this.activate(next.path);
            else { this.active = null; S.editor.setModel(null); }
          }
          closeModel(path);
          this.persistTabs();
        },
        closeUnder: function (prefix) {
          const self = this;
          this.tabs.filter(function (t) { return t.path === prefix || t.path.startsWith(prefix + "/"); }).forEach(function (t) {
            const index = self.tabs.indexOf(t);
            self.tabs.splice(index, 1);
            closeModel(t.path);
          });
          if (this.active && !S.models.has(this.active)) {
            this.active = null;
            S.editor.setModel(null);
            if (this.tabs.length) this.activate(this.tabs[0].path);
          }
          this.persistTabs();
        },

        refreshTree: function () { return refreshTree(false); },
        folderOfActive: function () { return this.active && this.active.indexOf("/") >= 0 ? this.active.slice(0, this.active.lastIndexOf("/") + 1) : ""; },
        newFile: async function () {
          const path = prompt("New file (path inside the lab folder):", this.folderOfActive());
          if (!path || path.endsWith("/")) return;
          if (!(await CL.api("PUT", fileUrl(path.trim()), { content: "" }))) return;
          await refreshTree(false);
          this.openFile(path.trim());
        },
        newFolder: async function () {
          const path = prompt("New folder (path inside the lab folder):", this.folderOfActive());
          if (!path) return;
          if (await CL.api("POST", base + "/mkdir", { path: path.trim().replace(/\/+$/, "") })) refreshTree(false);
        },
        renamePath: async function (row) {
          const destination = prompt("Rename or move “" + row.path + "” to:", row.path);
          if (!destination || destination === row.path) return;
          await saveAll();
          if (!(await CL.api("POST", base + "/rename", { source: row.path, destination: destination.trim() }))) return;
          const wasOpen = this.tabs.some(function (t) { return t.path === row.path; });
          this.closeUnder(row.path);
          await refreshTree(false);
          if (wasOpen && row.type === "file") this.openFile(destination.trim());
        },
        deletePath: async function (row) {
          if (!confirm("Delete “" + row.path + "”" + (row.type === "dir" ? " and everything in it" : "") + "?")) return;
          if (!(await CL.api("DELETE", fileUrl(row.path)))) return;
          this.closeUnder(row.path);
          refreshTree(false);
        },
        resetWorkspace: async function () {
          if (!confirm("Restore the starter files? Your changes in this lab are deleted and the terminal restarts.\n\nResources you created in the AWS emulator stay: run `terraform destroy` first if you want them gone.")) return;
          const lab = await CL.api("POST", base + "/init", { force: true });
          if (!lab) return;
          this.closeUnder("");
          for (const t of this.tabs.slice()) this.closeUnder(t.path);
          this.entries = lab.entries;
          for (const path of cfg.open) await this.openFile(path, true);
          if (this.tabs.length) this.activate(this.tabs[0].path);
          CL.toast({ title: "Lab files restored" });
        },

        runAction: async function (action) {
          if (action.confirm && !confirm("Run “" + action.command + "”?")) return;
          await saveAll();
          S.term.focus();
          send({ t: "i", d: action.command + "\r" });
        },
        clearTerminal: function () { S.term.clear(); S.term.focus(); },
        restartTerminal: function () { S.term.reset(); send({ t: "restart" }); S.term.focus(); },
        reconnectLsp: async function () { await saveAll(); location.reload(); },
        relayout: function () { writeStore({ panelOpen: this.panelOpen }); },

        runChecks: async function () {
          if (this.checking || !this.ready) return;
          this.tab = "checks";
          if (!this.panelOpen) { this.panelOpen = true; this.relayout(); }
          await saveAll();
          this.checking = true;
          this.checks = this.checks.map(function (c) { return Object.assign({}, c, { status: "running", output: "", hint_html: null, open: false, duration: "" }); });
          const anchor = document.activeElement;
          const res = await CL.api("POST", base + "/check");
          this.checking = false;
          if (!res) { this.checks = this.checks.map(function (c) { return Object.assign({}, c, { status: "pending" }); }); return; }
          this.checks = res.results.map(function (r) {
            return {
              name: r.name, status: r.passed ? "pass" : "fail", output: r.output, hint_html: r.hint_html,
              open: !r.passed && !!r.output, duration: (r.duration_ms / 1000).toFixed(1) + "s" + (r.timed_out ? " · timed out" : ""),
            };
          });
          if (res.completed) {
            this.completed = true;
            CL.confetti(220);
            CL.toast({ emoji: "🧪", title: "Lab complete!", body: res.unassisted ? "Solved without hints or the solution — bonus XP." : "Every check passes.", kind: "xp", timeout: 6500 });
          } else if (res.passed) {
            CL.toast({ title: "All checks pass" });
          }
          CL.reward(res.reward, anchor);
          refreshTree(true);
        },
        revealHint: async function () {
          if (!this.hints.length && !this.completed && !this.solutionViewed &&
              !confirm("Hints are there to help — but using one gives up the +" + cfg.bonus + " XP no-hints bonus. Show the first hint?")) return;
          const res = await CL.api("POST", base + "/hint");
          if (res) this.hints = res.hints;
        },
        showSolution: async function () {
          if (!this.completed && !confirm("Comparing with the solution gives up the no-hints bonus, and you learn more by finishing it yourself.\n\nShow the solution anyway?")) return;
          await saveAll();
          const res = await CL.api("POST", base + "/solution");
          if (!res) return;
          if (!res.files.length) { CL.toast({ title: "This lab has no solution files" }); return; }
          this.solutionViewed = true;
          this.solution = { files: res.files, current: null };
          const self = this;
          this.$nextTick(function () { self.showDiff(res.files[0].path); });
        },
        showDiff: async function (path) {
          const file = this.solution.files.find(function (f) { return f.path === path; });
          this.solution.current = path;
          let mine = "";
          const entry = S.models.get(path);
          if (entry) mine = entry.model.getValue();
          else {
            const data = await CL.api("GET", fileUrl(path), undefined, { quiet: true });
            mine = data ? data.content : "";
          }
          disposeDiff();
          const lang = viewLanguage(path);
          const original = S.monaco.editor.createModel(file.content, lang);
          const modified = S.monaco.editor.createModel(mine, lang);
          S.diffModels = [original, modified];
          S.diff = S.monaco.editor.createDiffEditor(this.$refs.diff, {
            readOnly: true, originalEditable: false, automaticLayout: true, renderSideBySide: true,
            minimap: { enabled: false }, scrollBeyondLastLine: false, fontSize: 13, renderOverviewRuler: false,
          });
          S.diff.setModel({ original: original, modified: modified });
        },
        copySolutionFile: async function () {
          const path = this.solution && this.solution.current;
          if (!path || !confirm("Replace your “" + path + "” with the solution's version?")) return;
          const file = this.solution.files.find(function (f) { return f.path === path; });
          const entry = S.models.get(path);
          if (entry) {
            entry.model.pushEditOperations([], [{ range: entry.model.getFullModelRange(), text: file.content }], function () { return null; });
            await save(path);
          } else {
            await CL.api("PUT", fileUrl(path), { content: file.content });
          }
          await refreshTree(true);
          this.showDiff(path);
        },
        closeSolution: function () { disposeDiff(); this.solution = null; },

        onKey: function (e) {
          if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); saveAll(); }
        },
      };
    });
  });

  function disposeDiff() {
    if (S.diff) { S.diff.dispose(); S.diff = null; }
    S.diffModels.forEach(function (m) { m.dispose(); });
    S.diffModels = [];
  }
})();
