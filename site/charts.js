// Minimal, dependency-free SVG charts: columns with range whiskers, lines with bands.
// Hover/touch crosshair + tooltip on every chart.

const NS = "http://www.w3.org/2000/svg";
let washId = 0;
const tip = () => document.getElementById("tip");

function el(tag, attrs = {}, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

function niceMax(v, steps = 4) {
  if (!(v > 0)) return steps;
  const raw = v / steps;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const n = [1, 2, 2.5, 5, 10].find((m) => m * mag >= raw) * mag;
  return n * steps;
}

function niceRange(lo, hi, steps = 4) {
  if (lo === hi) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / steps;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].find((m) => m * mag >= raw) * mag;
  return [Math.floor(lo / step) * step, Math.ceil(hi / step) * step, step];
}

function showTip(html, x, y) {
  const t = tip();
  t.innerHTML = html;
  t.hidden = false;
  const r = t.getBoundingClientRect();
  let left = x + 14, top = y - r.height - 10;
  if (left + r.width > window.innerWidth - 8) left = x - r.width - 14;
  if (left < 8) left = 8;
  if (top < 8) top = y + 16;
  t.style.left = `${left}px`;
  t.style.top = `${top}px`;
}
export function hideTip() { tip().hidden = true; }

function frame(container, height, pad) {
  container.innerHTML = "";
  const W = Math.max(280, container.clientWidth || 340);
  const H = height;
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img" }, container);
  const plot = { x0: pad.l, x1: W - pad.r, y0: pad.t, y1: H - pad.b, W, H };
  return { svg, plot };
}

function yAxis(svg, plot, lo, hi, step, fmt) {
  const g = el("g", {}, svg);
  for (let v = lo; v <= hi + 1e-9; v += step) {
    const y = plot.y1 - ((v - lo) / (hi - lo)) * (plot.y1 - plot.y0);
    el("line", { x1: plot.x0, x2: plot.x1, y1: y, y2: y, class: Math.abs(v) < 1e-9 ? "axis" : "grid" }, g);
    const t = el("text", { x: plot.x0 - 6, y: y + 3.5, "text-anchor": "end" }, g);
    t.textContent = fmt(v);
  }
}

function attachHover(svg, plot, n, xOf, html, onPick, onHide) {
  const cross = el("line", { y1: plot.y0, y2: plot.y1, class: "cross", visibility: "hidden" }, svg);
  const hit = el("rect", { x: plot.x0, y: 0, width: plot.x1 - plot.x0, height: plot.H, fill: "transparent" }, svg);
  hit.style.cursor = "crosshair";
  hit.style.touchAction = "pan-y";
  const pick = (ev) => {
    const r = svg.getBoundingClientRect();
    const sx = ((ev.clientX - r.left) / r.width) * plot.W;
    let best = 0, bd = Infinity;
    for (let i = 0; i < n; i++) {
      const d = Math.abs(xOf(i) - sx);
      if (d < bd) { bd = d; best = i; }
    }
    const h = html(best);
    if (!h) { cross.setAttribute("visibility", "hidden"); hideTip(); if (onHide) onHide(); return; }
    cross.setAttribute("x1", xOf(best)); cross.setAttribute("x2", xOf(best));
    cross.setAttribute("visibility", "visible");
    showTip(h, ev.clientX, ev.clientY);
    if (onPick) onPick(best);
  };
  hit.addEventListener("pointermove", pick);
  hit.addEventListener("pointerdown", pick);
  hit.addEventListener("pointerleave", (ev) => {
    if (ev.pointerType === "mouse") { cross.setAttribute("visibility", "hidden"); hideTip(); if (onHide) onHide(); }
  });
}

document.addEventListener("pointerdown", (ev) => {
  if (!(ev.target instanceof SVGElement)) hideTip();
});
window.addEventListener("scroll", hideTip, { passive: true });

/**
 * Column chart.
 * opts: { values[], lo[]?, hi[]?, labels[] (x tick text), color, colors[]?, fade[]? (bool per column),
 *         stack?: {values[], color} (drawn on top, e.g. rain), yFmt, tooltip(i), height, refs[], topLabels[]?,
 *         divider?: index where "now" begins }
 */
export function columns(container, o) {
  const pad = { l: o.padL ?? 34, r: 8, t: o.topLabels ? 18 : 10, b: 24 };
  const { svg, plot } = frame(container, o.height || 200, pad);
  const n = o.values.length;
  const tops = o.values.map((v, i) => Math.max(v || 0, (o.hi && o.hi[i]) || 0) + ((o.stack && o.stack.values[i]) || 0));
  const max = niceMax(Math.max(o.minMax || 5, ...tops));
  const step = max / 4;
  yAxis(svg, plot, 0, max, step, o.yFmt || ((v) => v));
  const band = (plot.x1 - plot.x0) / n;
  const bw = Math.min(24, Math.max(4, band - 4));
  const xOf = (i) => plot.x0 + band * (i + 0.5);
  const yOf = (v) => plot.y1 - (v / max) * (plot.y1 - plot.y0);

  if (o.divider != null && o.divider > 0) {
    el("rect", { x: plot.x0, y: plot.y0, width: band * o.divider, height: plot.y1 - plot.y0, class: "past" }, svg);
    el("line", { x1: plot.x0 + band * o.divider, x2: plot.x0 + band * o.divider, y1: plot.y0 - 4, y2: plot.y1, class: "now" }, svg);
  }
  const g = el("g", {}, svg);
  for (let i = 0; i < n; i++) {
    const v = o.values[i] || 0;
    const x = xOf(i) - bw / 2;
    const color = (o.colors && o.colors[i]) || o.color;
    const op = o.fade && o.fade[i] ? 0.45 : 1;
    let yb = plot.y1;
    if (v > 0) {
      const y = yOf(v);
      const r = Math.min(4, (plot.y1 - y) / 2, bw / 2);
      const hasStack = o.stack && (o.stack.values[i] || 0) > 0;
      el("path", { d: roundTop(x, y, bw, plot.y1 - y, hasStack ? 0 : r), fill: color, opacity: op }, g);
      yb = y;
    }
    if (o.stack && (o.stack.values[i] || 0) > 0) {
      const sv = o.stack.values[i];
      const y = yOf(v + sv);
      const h = yb - y - (v > 0 ? 2 : 0);
      if (h > 0) el("path", { d: roundTop(x, y, bw, h, Math.min(4, h / 2, bw / 2)), fill: o.stack.color, opacity: op }, g);
    }
    if (o.lo && o.hi && o.hi[i] != null && o.hi[i] > (o.lo[i] || 0) + 0.2) {
      const cx = xOf(i);
      el("line", { x1: cx, x2: cx, y1: yOf(o.lo[i] || 0), y2: yOf(o.hi[i]), stroke: "var(--text-secondary)", "stroke-width": 1.5, opacity: 0.8 }, g);
      el("line", { x1: cx - 4, x2: cx + 4, y1: yOf(o.hi[i]), y2: yOf(o.hi[i]), stroke: "var(--text-secondary)", "stroke-width": 1.5, opacity: 0.8 }, g);
    }
    if (o.topLabels && o.topLabels[i]) {
      const t = el("text", { x: xOf(i), y: Math.min(yOf(tops[i]) - 5, plot.y1 - 4), "text-anchor": "middle", style: "font-size:10px" }, g);
      t.textContent = o.topLabels[i];
    }
  }
  // x ticks
  const every = Math.max(1, Math.ceil(n / Math.floor((plot.x1 - plot.x0) / 34)));
  for (let i = 0; i < n; i++) {
    if (o.labels[i] && (i % every === 0 || o.forceLabels)) {
      const t = el("text", { x: xOf(i), y: plot.y1 + 15, "text-anchor": "middle" }, svg);
      t.textContent = o.labels[i];
    }
  }
  (o.refs || []).forEach((r) => refLine(svg, plot, yOf(r.y), r.label));
  attachHover(svg, plot, n, xOf, o.tooltip);
}

function roundTop(x, y, w, h, r) {
  if (h <= 0) return "";
  r = Math.max(0, Math.min(r, h, w / 2));
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

function refLine(svg, plot, y, label, outside = false) {
  el("line", { x1: plot.x0, x2: plot.x1, y1: y, y2: y, class: "ref" }, svg);
  if (label) {
    const t = outside
      ? el("text", { x: plot.x1 + 5, y: y + 3.5, "text-anchor": "start", class: "ref-label" }, svg)
      : el("text", { x: plot.x1 - 2, y: y - 4, "text-anchor": "end", class: "ref-label" }, svg);
    t.textContent = label;
  }
}

/**
 * Line chart over a time axis.
 * opts: { t[] (ms), series: [{values[], color, width?, muted?, name}], band?: {lo[], hi[]},
 *         refs: [{y, label}], nowT?, nowLabels?, yFmt, unit?, tooltip(i), height, yMin?, yMax?, dayTicks: true }
 */
export function lines(container, o) {
  // refGutter: room on the right for reference labels, so they never sit on the data
  const pad = { l: o.padL ?? 38, r: o.refGutter ?? 8, t: o.unit || o.nowLabels ? 22 : 10, b: 24 };
  const { svg, plot } = frame(container, o.height || 200, pad);
  const n = o.t.length;
  // Optional: line up points with the centres of a column chart that has `bandInset` bars
  const full = { x0: plot.x0, x1: plot.x1 };
  if (o.bandInset) {
    const band = (plot.x1 - plot.x0) / o.bandInset;
    plot.x0 += band / 2;
    plot.x1 -= band / 2;
  }
  let lo = Infinity, hi = -Infinity;
  const consider = (v) => { if (v != null && isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); } };
  o.series.forEach((s) => s.values.forEach(consider));
  if (o.band) { o.band.lo.forEach(consider); o.band.hi.forEach(consider); }
  (o.refs || []).forEach((r) => { if (r.include !== false) consider(r.y); });
  if (o.yMin != null) lo = Math.min(lo, o.yMin);
  if (o.yMax != null) hi = Math.max(hi, o.yMax);
  if (!isFinite(lo)) { lo = 0; hi = 1; }
  const [ylo, yhi, step] = niceRange(lo, hi, 4);
  yAxis(svg, { ...plot, x0: full.x0, x1: full.x1 }, ylo, yhi, step, o.yFmt || ((v) => v));
  if (o.unit) {  // unit above the y-axis labels, e.g. "°C", "km/h"
    const u = el("text", { x: full.x0 - 6, y: plot.y0 - 10, "text-anchor": "end", class: "unit" }, svg);
    u.textContent = o.unit;
  }
  const t0 = o.t[0], t1 = o.t[n - 1];
  const xOf = (i) => plot.x0 + ((o.t[i] - t0) / (t1 - t0)) * (plot.x1 - plot.x0);
  const yOf = (v) => plot.y1 - ((v - ylo) / (yhi - ylo)) * (plot.y1 - plot.y0);

  // day ticks
  const dayMs = 86400000;
  const nDays = (t1 - t0) / dayMs;
  const every = Math.max(1, Math.ceil(nDays / Math.floor((plot.x1 - plot.x0) / 30)));
  let k = 0;
  for (let i = 0; i < n; i++) {
    const d = new Date(o.t[i]);
    if (o.tz ? o.hourOf(i) === 0 : d.getHours() === 0) {
      if (k % every === 0 || o.centerLabels) {
        if (i > 0) el("line", { x1: xOf(i), x2: xOf(i), y1: plot.y0, y2: plot.y1, class: "vgrid" }, svg);
        const x = xOf(i);
        if (o.centerLabels) {
          const t = el("text", { x, y: plot.y1 + 15, "text-anchor": "middle" }, svg);
          t.textContent = o.dayLabel(i);
        } else {
          el("line", { x1: x, x2: x, y1: plot.y1, y2: plot.y1 + 4, class: "axis" }, svg);
          const t = el("text", { x: x + 2, y: plot.y1 + 15, "text-anchor": "start" }, svg);
          t.textContent = o.dayLabel(i);
        }
      }
      k++;
    }
  }
  if (o.nowIndex != null) {
    const x = xOf(o.nowIndex);
    el("rect", { x: plot.x0, y: plot.y0, width: x - plot.x0, height: plot.y1 - plot.y0, class: "past" }, svg);
    el("line", { x1: x, x2: x, y1: plot.y0 - 4, y2: plot.y1, class: "now" }, svg);
    if (o.nowLabels) {  // "Past | Forecast" either side of the now line, above the plot
      const y = plot.y0 - 10;
      if (x - plot.x0 > 34) el("text", { x: x - 6, y, "text-anchor": "end", class: "when" }, svg).textContent = "Past";
      el("text", { x: x + 6, y, "text-anchor": "start", class: "when" }, svg).textContent = "Forecast";
    }
  }
  if (o.band) {
    let d = "";
    for (let i = 0; i < n; i++) if (o.band.hi[i] != null) d += `${d ? "L" : "M"}${xOf(i)},${yOf(o.band.hi[i])}`;
    for (let i = n - 1; i >= 0; i--) if (o.band.lo[i] != null) d += `L${xOf(i)},${yOf(o.band.lo[i])}`;
    if (d) el("path", { d: d + "Z", fill: o.band.color || "var(--band)" }, svg);
  }
  (o.refs || []).filter((r) => r.y >= ylo && r.y <= yhi).forEach((r) => refLine(svg, plot, yOf(r.y), r.label, !!o.refGutter));
  const sorted = [...o.series].sort((a, b) => (b.muted ? 1 : 0) - (a.muted ? 1 : 0));
  // Soft vertical wash under series flagged `area` (weather-app style)
  for (const s of o.series.filter((x) => x.area)) {
    const id = `wash${++washId}`;
    const defs = el("defs", {}, svg);
    const lg = el("linearGradient", { id, x1: 0, x2: 0, y1: 0, y2: 1 }, defs);
    el("stop", { offset: "0%", "stop-color": s.color, "stop-opacity": 0.22 }, lg);
    el("stop", { offset: "100%", "stop-color": s.color, "stop-opacity": 0.02 }, lg);
    let d = "", first = null, last = null;
    for (let i = 0; i < n; i++) {
      const v = s.values[i];
      if (v == null) continue;
      if (first == null) first = i;
      last = i;
      d += `${d ? "L" : "M"}${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}`;
    }
    if (d) el("path", { d: `${d}L${xOf(last).toFixed(1)},${plot.y1}L${xOf(first).toFixed(1)},${plot.y1}Z`, fill: `url(#${id})` }, svg);
  }
  for (const s of sorted) {
    let d = "", pen = false;
    for (let i = 0; i < n; i++) {
      const v = s.values[i];
      if (v == null) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${xOf(i).toFixed(1)},${yOf(v).toFixed(1)}`;
      pen = true;
    }
    el("path", {
      d, fill: "none", stroke: s.color, "stroke-width": s.width || 2, "stroke-linejoin": "round",
      "stroke-linecap": "round", opacity: s.muted ? 0.9 : 1,
    }, svg);
    if (s.endLabel) {
      let last = n - 1;
      while (last > 0 && s.values[last] == null) last--;
      const v = s.values[last];
      if (v != null) {
        el("circle", { cx: xOf(last), cy: yOf(v), r: 4, fill: s.color, stroke: "var(--surface-1)", "stroke-width": 2 }, svg);
      }
    }
  }
  // Hover dots ride each named series at the crosshair
  const dots = o.series.filter((x) => !x.muted).map((x) => ({ s: x, c: el("circle", { r: 4.5, fill: x.color, class: "hdot", visibility: "hidden" }, svg) }));
  attachHover(svg, plot, n, xOf, o.tooltip, (i) => {
    for (const { s: x, c } of dots) {
      const v = x.values[i];
      if (v == null) { c.setAttribute("visibility", "hidden"); continue; }
      c.setAttribute("cx", xOf(i)); c.setAttribute("cy", yOf(v)); c.setAttribute("visibility", "visible");
    }
  }, () => dots.forEach(({ c }) => c.setAttribute("visibility", "hidden")));
}
