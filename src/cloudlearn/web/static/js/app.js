/* CloudLearn core: API helper, rewards (XP, levels, achievements), toasts, theme and shared Alpine components. */
(function () {
  "use strict";
  const CL = (window.CL = window.CL || {});

  CL.icon = function (name, cls) {
    const body = (window.CL_ICONS || {})[name] || "";
    return '<svg class="icon ' + (cls || "") + '" viewBox="0 0 24 24" aria-hidden="true">' + body + "</svg>";
  };

  /* ------------------------------------------------------------------ API */
  CL.api = async function (method, url, body, opts) {
    opts = opts || {};
    let response;
    try {
      response = await fetch(url, {
        method: method,
        headers: body !== undefined ? { "Content-Type": "application/json" } : {},
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch (err) {
      if (!opts.quiet) CL.toast({ title: "Connection problem", body: "The CloudLearn server did not answer.", kind: "error" });
      if (opts.throw) throw err;
      return null;
    }
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (_) { data = { detail: text }; }
    if (!response.ok) {
      let message = data && data.detail;
      if (Array.isArray(message)) message = message.map((d) => d.msg || JSON.stringify(d)).join("; ");
      message = message || response.statusText;
      if (!opts.quiet) CL.toast({ title: "Something went wrong", body: String(message), kind: "error", timeout: 7000 });
      if (opts.throw) { const err = new Error(message); err.status = response.status; throw err; }
      return null;
    }
    return data;
  };

  /* ------------------------------------------------------------------ toasts */
  CL.toast = function (t) {
    const host = document.getElementById("toasts");
    if (!host) return;
    const el = document.createElement("div");
    el.className = "toast " + (t.kind || "");
    el.setAttribute("role", t.kind === "error" ? "alert" : "status");
    const lead = t.emoji ? '<span class="emoji" aria-hidden="true"></span>' : t.kind === "error" ? CL.icon("alert") : "";
    el.innerHTML = lead + '<div><div class="t-title"></div><div class="t-body"></div></div>';
    if (t.emoji) el.querySelector(".emoji").textContent = t.emoji;
    el.querySelector(".t-title").textContent = t.title || "";
    el.querySelector(".t-body").textContent = t.body || "";
    if (!t.body) el.querySelector(".t-body").remove();
    host.appendChild(el);
    setTimeout(function () { el.classList.add("leaving"); setTimeout(function () { el.remove(); }, 300); }, t.timeout || 4500);
  };

  /* ------------------------------------------------------------------ rewards */
  CL.floatXp = function (amount, anchor) {
    let x = window.innerWidth - 140, y = window.innerHeight - 90;
    if (anchor && anchor.getBoundingClientRect && document.body.contains(anchor)) {
      const r = anchor.getBoundingClientRect();
      x = r.left + r.width / 2 - 24; y = r.top - 8;
    }
    const el = document.createElement("div");
    el.className = "xp-float";
    el.textContent = "+" + amount + " XP";
    el.style.left = Math.max(8, x) + "px";
    el.style.top = Math.max(8, y) + "px";
    document.body.appendChild(el);
    setTimeout(function () { el.remove(); }, 1400);
  };

  function updateChrome(r) {
    const streak = document.querySelector("#chrome-streak");
    if (streak && r.streak !== undefined) {
      streak.querySelector(".v").textContent = r.streak;
      streak.classList.remove("cold", "at-risk");
    }
    const goal = document.querySelector("#chrome-goal");
    if (goal && r.daily_goal) {
      goal.querySelector(".fill").style.width = Math.min(100, Math.round((100 * r.daily_xp) / r.daily_goal)) + "%";
      goal.querySelector(".v").textContent = r.daily_xp + "/" + r.daily_goal + " XP";
      goal.classList.toggle("done", r.daily_xp >= r.daily_goal);
    }
    const level = document.querySelector("#chrome-level .v");
    if (level && r.level) level.textContent = "Level " + r.level;
  }

  CL.reward = function (reward, anchor) {
    if (!reward) return;
    if (reward.xp) CL.floatXp(reward.xp, anchor);
    updateChrome(reward);
    let delay = 250;
    if (reward.goal_reached) {
      setTimeout(function () {
        CL.toast({ emoji: "🎯", title: "Daily goal reached!", body: reward.daily_xp + " XP today. Anything more is a bonus.", kind: "xp" });
      }, delay);
      delay += 500;
    }
    (reward.achievements || []).forEach(function (a) {
      setTimeout(function () {
        CL.toast({ emoji: a.icon, title: "Achievement unlocked: " + a.title, body: a.description, kind: "xp", timeout: 7000 });
        CL.confetti(90);
      }, delay);
      delay += 700;
    });
    if (reward.level_up) setTimeout(function () { CL.levelUp(reward); }, delay);
  };

  CL.queueReward = function (reward) {
    if (!reward) return;
    const queued = JSON.parse(sessionStorage.getItem("cl-rewards") || "[]");
    queued.push(reward);
    sessionStorage.setItem("cl-rewards", JSON.stringify(queued));
  };

  CL.levelUp = function (reward) {
    const wrap = document.createElement("div");
    wrap.className = "modal-backdrop";
    wrap.innerHTML =
      '<div class="modal" role="dialog" aria-modal="true" aria-label="Level up"><div class="levelup">' +
      '<div class="badge-big"></div><h2>Level up!</h2><p class="muted">You reached level <span class="lvl"></span> — <strong></strong>.</p>' +
      '<button class="btn primary lg" type="button">Keep going</button></div></div>';
    wrap.querySelector(".badge-big").textContent = reward.level;
    wrap.querySelector(".lvl").textContent = reward.level;
    wrap.querySelector("strong").textContent = reward.level_title;
    const close = function () { wrap.remove(); document.removeEventListener("keydown", onKey); };
    const onKey = function (e) { if (e.key === "Escape") close(); };
    wrap.addEventListener("click", function (e) { if (e.target === wrap) close(); });
    wrap.querySelector("button").addEventListener("click", close);
    document.addEventListener("keydown", onKey);
    document.body.appendChild(wrap);
    wrap.querySelector("button").focus();
    CL.confetti(180);
  };

  CL.confetti = function (count) {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const canvas = document.createElement("canvas");
    canvas.className = "confetti";
    const dpr = window.devicePixelRatio || 1;
    canvas.width = window.innerWidth * dpr;
    canvas.height = window.innerHeight * dpr;
    document.body.appendChild(canvas);
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    const colors = ["#338ced", "#6a4ce2", "#0aac23", "#f47230", "#f2a600", "#ee7fac"];
    const parts = [];
    for (let i = 0; i < (count || 120); i++) {
      parts.push({
        x: window.innerWidth / 2 + (Math.random() - 0.5) * 240, y: window.innerHeight * 0.35,
        vx: (Math.random() - 0.5) * 13, vy: -Math.random() * 13 - 4, s: 5 + Math.random() * 6,
        r: Math.random() * Math.PI, vr: (Math.random() - 0.5) * 0.35, c: colors[i % colors.length],
      });
    }
    const start = performance.now();
    (function frame(now) {
      const t = now - start;
      ctx.clearRect(0, 0, window.innerWidth, window.innerHeight);
      parts.forEach(function (p) {
        p.vy += 0.32; p.vx *= 0.99; p.x += p.vx; p.y += p.vy; p.r += p.vr;
        ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r);
        ctx.globalAlpha = Math.max(0, 1 - t / 2600);
        ctx.fillStyle = p.c; ctx.fillRect(-p.s / 2, -p.s / 4, p.s, p.s / 2);
        ctx.restore();
      });
      if (t < 2600) requestAnimationFrame(frame); else canvas.remove();
    })(start);
  };

  /* ------------------------------------------------------------------ theme */
  // "dark" (the default), "light", or "system" to follow the operating system. base.html applies
  // the stored choice before the stylesheet loads, so pages never flash the other theme.
  function themeMode() {
    const stored = localStorage.getItem("cl-theme");
    return stored === "light" || stored === "system" ? stored : "dark";
  }
  CL.isDark = function () {
    const t = document.documentElement.dataset.theme;
    return t ? t === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  };
  CL.setTheme = function (mode) {
    if (mode !== "light" && mode !== "system") mode = "dark";
    if (mode === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = mode;
    localStorage.setItem("cl-theme", mode);
    window.dispatchEvent(new CustomEvent("cl-theme"));
  };
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () {
    window.dispatchEvent(new CustomEvent("cl-theme"));
  });

  /* ------------------------------------------------------------------ tooltip */
  CL.tooltip = (function () {
    let el = null;
    return {
      show: function (title, body, x, y) {
        if (!el) { el = document.createElement("div"); el.className = "tooltip"; el.setAttribute("role", "tooltip"); document.body.appendChild(el); }
        el.innerHTML = "<strong></strong><span></span>";
        el.firstChild.textContent = title;
        el.lastChild.textContent = body || "";
        el.style.display = "block";
        const w = el.offsetWidth, h = el.offsetHeight;
        el.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, x - w / 2)) + "px";
        el.style.top = (y - h - 12 < 8 ? y + 18 : y - h - 12) + "px";
      },
      hide: function () { if (el) el.style.display = "none"; },
    };
  })();

  CL.formatDay = function (iso, long) {
    const d = new Date(iso + "T00:00:00");
    return d.toLocaleDateString(undefined, long ? { weekday: "short", day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" });
  };

  /* Heatmap: tooltip on hover/focus, arrow keys move between days. */
  function initHeatmaps() {
    document.querySelectorAll("[data-heatmap]").forEach(function (map) {
      const cells = Array.prototype.slice.call(map.querySelectorAll(".cell[data-date]"));
      if (!cells.length) return;
      const show = function (cell) {
        const r = cell.getBoundingClientRect();
        const xp = Number(cell.dataset.xp);
        CL.tooltip.show(xp + " XP", CL.formatDay(cell.dataset.date, true), r.left + r.width / 2, r.top);
      };
      const last = map.querySelector(".cell.today") || cells[cells.length - 1];
      last.tabIndex = 0;
      map.addEventListener("pointerover", function (e) { const c = e.target.closest(".cell[data-date]"); if (c) show(c); });
      map.addEventListener("pointerleave", CL.tooltip.hide);
      map.addEventListener("focusin", function (e) { const c = e.target.closest(".cell[data-date]"); if (c) show(c); });
      map.addEventListener("focusout", CL.tooltip.hide);
      map.addEventListener("keydown", function (e) {
        const moves = { ArrowUp: -1, ArrowDown: 1, ArrowLeft: -7, ArrowRight: 7 };
        if (!(e.key in moves)) return;
        const i = cells.indexOf(document.activeElement);
        const next = cells[i + moves[e.key]];
        if (i < 0 || !next) return;
        e.preventDefault();
        document.activeElement.tabIndex = -1;
        next.tabIndex = 0;
        next.focus();
      });
    });
  }

  /* ------------------------------------------------------------------ page helpers */
  document.addEventListener("click", function (e) {
    const btn = e.target.closest("[data-copy]");
    if (!btn) return;
    const pre = btn.closest(".code-block").querySelector("pre");
    navigator.clipboard.writeText(pre.innerText).then(function () {
      btn.textContent = "Copied";
      setTimeout(function () { btn.textContent = "Copy"; }, 1500);
    });
  });

  /* ------------------------------------------------------------------ diagrams */
  // Mermaid's own themes do not match the app (its dark theme puts grey boxes behind edge
  // labels). Its "base" theme takes colours instead: they come from the CSS variables, and the
  // diagrams are drawn again when the theme changes.
  CL.cssVar = function (name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  };

  function mermaidConfig() {
    const v = CL.cssVar;
    const surface = v("--surface"), panel = v("--surface-2"), text = v("--text"), border = v("--diagram-border");
    return {
      startOnLoad: false,
      securityLevel: "strict",
      theme: "base",
      fontFamily: v("--font"),
      themeVariables: {
        darkMode: CL.isDark(),
        background: surface,
        fontFamily: v("--font"),
        fontSize: "15px",
        primaryColor: v("--diagram-node"),
        primaryTextColor: text,
        primaryBorderColor: border,
        secondaryColor: panel,
        tertiaryColor: panel,
        lineColor: v("--diagram-line"),
        textColor: text,
        edgeLabelBackground: surface,
        clusterBkg: panel,
        clusterBorder: border,
        noteBkgColor: panel,
        noteTextColor: text,
        noteBorderColor: border,
        dropShadow: "none", // the default is a light grey shadow, which glows on dark backgrounds
      },
    };
  }

  function initMermaid() {
    const nodes = Array.prototype.slice.call(document.querySelectorAll("pre.mermaid"));
    if (!nodes.length) return;
    nodes.forEach(function (node) { node.dataset.source = node.textContent; });
    let drawing = Promise.resolve();
    function render() {
      // One drawing at a time: quick theme switches queue up instead of racing.
      drawing = drawing.then(function () {
        nodes.forEach(function (node) { node.removeAttribute("data-processed"); node.textContent = node.dataset.source; });
        window.mermaid.initialize(mermaidConfig());
        return window.mermaid.run({ nodes: nodes });
      }).catch(function (err) { console.warn("diagram", err); });
    }
    const script = document.createElement("script");
    script.src = "/static/vendor/mermaid/mermaid.min.js";
    script.onload = function () {
      render();
      window.addEventListener("cl-theme", render);
    };
    document.head.appendChild(script);
  }

  function flushRewards() {
    const queued = JSON.parse(sessionStorage.getItem("cl-rewards") || "[]");
    sessionStorage.removeItem("cl-rewards");
    queued.forEach(function (r) { CL.reward(r); });
  }

  function detectTimezone() {
    if (!window.CL_TZ_AUTO || localStorage.getItem("cl-tz-detected")) return;
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    localStorage.setItem("cl-tz-detected", "1");
    if (zone) CL.api("POST", "/api/settings", { timezone: zone }, { quiet: true });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initHeatmaps();
    initMermaid();
    flushRewards();
    detectTimezone();
  });

  /* ------------------------------------------------------------------ shared Alpine components */
  document.addEventListener("alpine:init", function () {
    const Alpine = window.Alpine;

    Alpine.data("themeToggle", function () {
      return {
        mode: themeMode(),
        init: function () { const self = this; window.addEventListener("cl-theme", function () { self.mode = themeMode(); }); },
        cycle: function () { this.set({ dark: "light", light: "system", system: "dark" }[this.mode]); },
        set: function (mode) { CL.setTheme(mode); this.mode = themeMode(); },
      };
    });

    Alpine.data("envStatus", function () {
      return {
        loading: true, cloud: {}, runner: {},
        load: async function (refresh) {
          this.loading = true;
          const results = await Promise.all([
            CL.api("GET", "/api/cloud/status", undefined, { quiet: true }),
            CL.api("GET", "/api/runner/info" + (refresh ? "?refresh=true" : ""), undefined, { quiet: true }),
          ]);
          this.cloud = results[0] || { up: false };
          this.runner = results[1] || { up: false };
          this.loading = false;
        },
        resetCloud: async function () {
          if (!confirm("Delete every resource in the AWS emulator?\n\nTerraform state files in your lab workspaces will no longer match; re-apply or reset those labs.")) return;
          const res = await CL.api("POST", "/api/cloud/reset");
          if (res) CL.toast({ title: res.ok ? "Emulator reset" : "Reset failed", body: res.message, kind: res.ok ? "" : "error" });
          this.load();
        },
      };
    });

    Alpine.data("contentStatus", function (errors) {
      return {
        errors: errors,
        reload: async function () {
          const res = await CL.api("POST", "/api/content/reload");
          if (!res) return;
          CL.toast({ title: "Content reloaded", body: res.courses + " course(s), " + res.errors.length + " issue(s)." });
          setTimeout(function () { location.reload(); }, 800);
        },
      };
    });

    Alpine.data("settingsPage", function (prefs) {
      return {
        prefs: Object.assign({}, prefs), timer: null,
        save: function () {
          const self = this;
          clearTimeout(this.timer);
          this.timer = setTimeout(async function () {
            const res = await CL.api("POST", "/api/settings", self.prefs);
            if (res) { self.prefs = Object.assign({}, res.preferences); CL.toast({ title: "Saved", timeout: 1400 }); }
          }, 300);
        },
        importFile: function (ev) {
          const file = ev.target.files[0];
          ev.target.value = "";
          if (!file) return;
          const reader = new FileReader();
          reader.onload = async function () {
            let data;
            try { data = JSON.parse(reader.result); } catch (_) { CL.toast({ title: "Not a JSON file", kind: "error" }); return; }
            if (!confirm("Replace ALL current progress with this backup?")) return;
            const res = await CL.api("POST", "/api/import", data);
            if (res) { CL.toast({ title: "Backup restored" }); setTimeout(function () { location.href = "/"; }, 800); }
          };
          reader.readAsText(file);
        },
        resetAll: async function () {
          const answer = prompt("This deletes all progress, XP, notes and settings.\nType RESET to confirm.");
          if (answer !== "RESET") return;
          const res = await CL.api("POST", "/api/reset", { confirm: answer });
          if (res) location.href = "/";
        },
      };
    });
  });
})();
