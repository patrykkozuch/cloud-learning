/* Single-series column charts (SVG) with per-bar hover/focus tooltips.
   Marks follow the data-viz spec: bars <= 24px, 4px rounded data end, square at the baseline,
   >= 2px surface gap, hairline grid, recessive axis text. */
(function () {
  "use strict";
  const CL = window.CL;

  function niceScale(max) {
    if (max <= 0) return { top: 4, step: 1 };
    const raw = max / 4;
    const pow = Math.pow(10, Math.floor(Math.log10(raw)));
    const n = raw / pow;
    const step = Math.max(1, (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * pow);
    return { top: Math.ceil(max / step) * step, step: step };
  }

  function roundedTop(x, y, w, h, r) {
    r = Math.max(0, Math.min(r, w / 2, h));
    return "M" + x + "," + (y + h) + "V" + (y + r) + "Q" + x + "," + y + " " + (x + r) + "," + y +
      "H" + (x + w - r) + "Q" + (x + w) + "," + y + " " + (x + w) + "," + (y + r) + "V" + (y + h) + "Z";
  }

  function draw(el, spec) {
    const width = Math.max(280, el.clientWidth || 0), height = 210;
    const m = { top: 10, right: 6, bottom: 26, left: 34 };
    const n = spec.points.length;
    const scale = niceScale(Math.max.apply(null, spec.points.concat([0])));
    const iw = width - m.left - m.right, ih = height - m.top - m.bottom, band = iw / n;
    const bw = Math.max(2, Math.min(24, band - 2));
    const y = function (v) { return m.top + ih - (v / scale.top) * ih; };
    const parts = ['<svg viewBox="0 0 ' + width + " " + height + '" width="' + width + '" height="' + height + '" aria-hidden="true">'];
    for (let t = 0; t <= scale.top; t += scale.step) {
      const yy = Math.round(y(t)) + 0.5;
      parts.push('<line class="' + (t === 0 ? "baseline" : "gridline") + '" x1="' + m.left + '" x2="' + (width - m.right) + '" y1="' + yy + '" y2="' + yy + '"/>');
      parts.push('<text class="tick" x="' + (m.left - 7) + '" y="' + (yy + 4) + '" text-anchor="end">' + t.toLocaleString() + "</text>");
    }
    const every = Math.max(1, Math.ceil(n / 6));
    for (let i = 0; i < n; i++) {
      const v = spec.points[i], x0 = m.left + i * band;
      parts.push('<rect class="bar-hit" data-i="' + i + '" x="' + x0 + '" y="' + m.top + '" width="' + band + '" height="' + ih + '" tabindex="' + (i === n - 1 ? 0 : -1) + '"/>');
      if (v > 0) {
        const h = (v / scale.top) * ih;
        parts.push('<path class="bar" d="' + roundedTop(x0 + (band - bw) / 2, m.top + ih - h, bw, h, 4) + '"/>');
      }
      if ((n - 1 - i) % every === 0) {
        parts.push('<text class="tick" x="' + (x0 + band / 2) + '" y="' + (height - 7) + '" text-anchor="middle">' + CL.formatDay(spec.dates[i]) + "</text>");
      }
    }
    parts.push("</svg>");
    if (spec.empty && !spec.points.some(function (v) { return v > 0; })) parts.push('<div class="chart-empty"><span>' + spec.empty + "</span></div>");
    el.innerHTML = parts.join("");

    const hits = Array.prototype.slice.call(el.querySelectorAll(".bar-hit"));
    const show = function (rect) {
      const i = Number(rect.dataset.i);
      const r = rect.getBoundingClientRect();
      let body = CL.formatDay(spec.dates[i], true);
      if (spec.extra) body = spec.extra[i] + " " + spec.extraLabel + " · " + body;
      const barTop = r.top + (y(spec.points[i]) - m.top) * (r.height / ih);
      CL.tooltip.show(spec.points[i].toLocaleString() + " " + spec.label, body, r.left + r.width / 2, Math.min(barTop, r.bottom - 4));
    };
    hits.forEach(function (rect) {
      rect.addEventListener("pointerenter", function () { show(rect); });
      rect.addEventListener("pointerleave", CL.tooltip.hide);
      rect.addEventListener("focus", function () { show(rect); });
      rect.addEventListener("blur", CL.tooltip.hide);
      rect.addEventListener("keydown", function (e) {
        const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        const next = hits[Number(rect.dataset.i) + step];
        if (!step || !next) return;
        e.preventDefault();
        rect.tabIndex = -1; next.tabIndex = 0; next.focus();
      });
    });
  }

  function init() {
    const specs = window.CL_CHARTS || {};
    document.querySelectorAll("[data-bar-chart]").forEach(function (el) {
      const spec = specs[el.dataset.barChart];
      if (!spec) return;
      let lastWidth = 0;
      const render = function () {
        const w = el.clientWidth;
        if (w && w !== lastWidth) { lastWidth = w; draw(el, spec); }
      };
      render();
      if ("ResizeObserver" in window) new ResizeObserver(render).observe(el);
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
