import { columns, lines, hideTip } from "./charts.js?v=__V__";

const $ = (s) => document.querySelector(s);
const ELEV = "mid"; // everything is shown for the Village (2,160 m)
const state = { day: null };
let F, OBS;

const SKY = { sun: "☀️", partly: "⛅", cloud: "☁️", fog: "🌫️", snow: "🌨️", "snow-heavy": "❄️", rain: "🌧️", mix: "🌨️", unknown: "·" };
const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const DOW_LONG = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// ---------------------------------------------------------------- helpers
const ymd = (s) => s.slice(0, 10).split("-").map(Number);
const dowOf = (s) => { const [y, m, d] = ymd(s); return new Date(Date.UTC(y, m - 1, d)).getUTCDay(); };
const dayShort = (s) => DOW[dowOf(s)];
const dateShort = (s) => { const [, m, d] = ymd(s); return `${MON[m - 1]} ${d}`; };
const tms = (s) => { const [y, m, d] = ymd(s); return Date.UTC(y, m - 1, d, +s.slice(11, 13) || 0); };
const hourOf = (s) => +s.slice(11, 13);
const fmtHour = (h) => (h === 0 ? "12 am" : h < 12 ? `${h} am` : h === 12 ? "12 pm" : `${h - 12} pm`);
const r0 = (v) => (v == null ? "–" : Math.round(v));
const r1 = (v) => (v == null ? "–" : (Math.round(v * 10) / 10).toString());
const cm = (v) => (v == null ? "–" : v < 0.5 ? "0" : v < 10 ? r1(v) : r0(v));
const deg = (v) => (v == null ? "–" : `${Math.round(v)}°`);
const dayName = (d) => (d.lead === 0 ? "Today" : d.lead === 1 ? "Tomorrow" : dayShort(d.date));

function ratingStyle(score) {
  if (score == null) return "background:var(--axis);color:var(--text-primary)";
  if (score >= 85) return "background:var(--seq-700);color:#fff";
  if (score >= 70) return "background:var(--seq-600);color:#fff";
  if (score >= 55) return "background:var(--seq-500);color:#fff";
  if (score >= 40) return "background:var(--seq-300);color:#0b0b0b";
  return "background:#9aa3ad;color:#0b0b0b";
}
const confDots = (c) => {
  const n = c ? { High: 3, Medium: 2, Low: 1 }[c.level] : 0;
  const lbl = c ? `${c.level} confidence` : "";
  return `<span class="conf" title="${lbl}" aria-label="${lbl}">${[1, 2, 3].map((i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`;
};

// ---------------------------------------------------------------- render
function renderHeader() {
  $("#resort-name").textContent = F.resort.name;
  const g = F.generated_local;
  $("#updated").textContent = `Updated ${dayShort(g)} ${fmtHour(hourOf(g))}`;
}

function renderRecent() {
  const rep = OBS && OBS.resort;
  const up = rep && rep.upper;
  const r = F.recent[ELEV];
  const tiles = up
    ? [["Overnight", up.overnight], ["24 hours", up.h24], ["7 days", up.d7], ["Base", up.base]]
    : [["12 hours", r.h12], ["24 hours", r.h24], ["72 hours", r.h72], ["7 days", r.h168]];
  $("#recent-tiles").innerHTML = tiles.map(([l, v]) => `<div class="tile"><div class="lbl">${l}</div><div class="val">${v == null ? "–" : Math.round(v)}<small>cm</small></div></div>`).join("");
  // Only speak up when it matters: an unburied melt-freeze crust
  const today = F.days.find((d) => d.lead === 0);
  const s = today && today.points[ELEV] && today.points[ELEV].surface;
  const crust = !!(s && s.crust);
  $("#recent-note").textContent = crust ? "⚠️ Melt-freeze crust" : "";
  $("#recent-note").hidden = !crust;
}

function upcoming() { return F.days.filter((d) => d.lead >= 0 && d.rating); }

function renderDays() {
  const days = upcoming();
  if (state.day == null || !days.find((d) => d.date === state.day)) state.day = days[0] && days[0].date;
  const wrap = $("#days");
  wrap.innerHTML = days.map((d) => {
    const P = d.points[ELEV];
    const s = P.snow || {};
    const g = d.points.summit;
    const snowTxt = d.lead >= 8 ? `${s.prob5 ?? "–"}%<small> 5+ cm</small>` : `${cm(s.p50)}<small> cm</small>`;
    const wind = Math.max(g.gust_max || 0, g.ridge_max || 0);
    const pg = d.lead >= 1 && d.rating.p_great != null ? `<span class="pgreat">${Math.round(d.rating.p_great * 100)}% 80+</span>` : "";
    return `<button class="day" aria-pressed="${d.date === state.day}" data-d="${d.date}">
      <div class="dname">${dayName(d)}</div>
      <div class="ddate">${dateShort(d.date)} ${confDots(d.confidence)}</div>
      <div class="sky" aria-hidden="true">${SKY[d.sky] || ""}</div>
      <div><span class="rating" style="${ratingStyle(d.rating.score)}">${d.rating.score}</span>${pg}</div>
      <div class="snow">${snowTxt}</div>
      <div class="temps">${deg(P.tmax)} / ${deg(P.tmin)}</div>
      <div class="wind">💨 ${r0(wind)} km/h${d.rating.flags.includes("lift-hold") ? " ⚠️" : ""}</div>
    </button>`;
  }).join("");

  // Best bet in the next 7 days (confidence-weighted so a far-off long shot doesn't win)
  const w = { High: 1, Medium: 0.93, Low: 0.85 };
  const late = hourOf(F.generated_local) >= 15;
  const best = days.filter((d) => d.lead <= 7 && !(late && d.lead === 0)).reduce((a, d) => {
    const v = d.rating.score * (d.confidence ? w[d.confidence.level] : 0.85);
    return !a || v > a.v ? { d, v } : a;
  }, null);
  $("#best").innerHTML = best
    ? `<b>Best bet:</b> ${dayName(best.d)} ${dateShort(best.d.date)} <span class="rating" style="${ratingStyle(best.d.rating.score)}">${best.d.rating.score}</span>`
    : "";

  wrap.querySelectorAll(".day").forEach((b) => b.addEventListener("click", () => {
    state.day = b.dataset.d;
    wrap.querySelectorAll(".day").forEach((x) => x.setAttribute("aria-pressed", x.dataset.d === state.day));
    renderDetail();
  }));
}

function renderDetail() {
  const d = F.days.find((x) => x.date === state.day);
  if (!d) { $("#day-detail").innerHTML = ""; return; }
  const R = d.rating, C = d.confidence;
  const [, m, dd] = ymd(d.date);
  const parts = [["Fresh snow", R.parts.fresh, 35], ["Wind", R.parts.wind, 20], ["Visibility", R.parts.vis, 15], ["Temperature", R.parts.temp, 15], ["Surface", R.parts.surface, 15]];
  $("#day-detail").innerHTML = `
    <div class="detail-head">
      <span class="rating" style="${ratingStyle(R.score)}">${R.score}</span>
      <div><h2>${R.label} · ${DOW_LONG[dowOf(d.date)]}, ${MON[m - 1]} ${dd}</h2>
      ${C ? `<div class="sub" style="margin:0">${confDots(C)} ${C.level} confidence</div>` : ""}</div>
    </div>
    <ul class="reasons">${R.reasons.map((x) => `<li>${x}</li>`).join("") || "<li>Nothing notable</li>"}</ul>
    <div class="parts">${parts.map(([n, v, wt]) => `<span>${n}</span><span class="meter" role="meter" aria-valuenow="${Math.round(v * 100)}" aria-valuemin="0" aria-valuemax="100" aria-label="${n}"><span style="width:${Math.round(v * 100)}%"></span></span><span>${Math.round(v * wt)}/${wt}</span>`).join("")}</div>`;
}

const PAD_L = 36;   // shared left padding so both snow charts line up
const DAYS = 7;

function renderSnowTotals() {
  const P = F.plume;
  const k7 = Math.min(P.blend.length - 1, (DAYS * 24) / P.step_h);
  const k14 = P.blend.length - 1;
  const tile = (lbl, k) => {
    const b = P.blend[k];
    const lo = Math.min(P.p10[k] ?? b, b), hi = Math.max(P.p90[k] ?? b, b);
    return `<div class="tile"><div class="lbl">${lbl}</div><div class="val">${r0(b)}<small>cm</small></div><div class="rng">likely ${r0(lo)}–${r0(hi)}</div></div>`;
  };
  $("#snow-totals").innerHTML = tile("Next 7 days", k7) + tile("Next 14 days", k14);
}

function renderTiming() {
  // 3-hour blocks for the next 7 days, aligned with the plume's 3-hour steps
  const H = F.hourly[ELEV];
  const T = F.times, P = F.plume;
  const start = P.start_index;
  const n = (DAYS * 24) / P.step_h;
  const vals = [], labels = [], idx = [];
  for (let j = 0; j < n; j++) {
    const i = start + j * P.step_h;
    let sn = 0, rn = 0;
    for (let k = i; k < i + P.step_h && k < T.length; k++) { sn += H.snow[k] || 0; rn += H.rain[k] || 0; }
    vals.push(Math.round(sn * 10) / 10); idx.push([i, rn]);
    labels.push(hourOf(T[i]) < P.step_h ? dayShort(T[i]) : "");
  }
  columns($("#chart-3h"), {
    values: vals, labels, color: "var(--series-1)", height: 170, minMax: 2, forceLabels: true, padL: PAD_L,
    tooltip: (j) => {
      const [i, rn] = idx[j];
      const t = T[i];
      let h = `<b>${dayShort(t)} ${fmtHour(hourOf(t))} – ${fmtHour((hourOf(t) + 3) % 24)}</b><br>Snow <b>${r1(vals[j])} cm</b>`;
      if (rn >= 0.2) h += `<br>Rain ${r1(rn)} mm`;
      h += `<br>${deg(H.temp[i])} · wind ${r0(F.hourly.summit.gust[i])} km/h`;
      return h;
    },
  });
  return n;
}

function renderPlume(n) {
  // Running total over the same 7 days, points at the centre of each 3-hour bar.
  // Value at block j = snow accumulated by the end of that block.
  const P = F.plume;
  const T = F.times;
  const at = (arr, j) => (arr && j + 1 < arr.length ? arr[j + 1] : null);
  const ts = Array.from({ length: n }, (_, j) => T[P.start_index + j * P.step_h]);
  const series = Object.entries(P.models).map(([id, v]) => ({ values: Array.from({ length: n }, (_, j) => at(v, j)), color: "var(--muted-line)", width: 1.25, muted: true, id }));
  const best = Array.from({ length: n }, (_, j) => at(P.blend, j));
  series.push({ values: best, color: "var(--series-1)", width: 2.5, name: "Best estimate", endLabel: true });
  const label = Object.fromEntries(F.models.map((m) => [m.id, m.label]));
  lines($("#chart-plume"), {
    t: ts.map((_, j) => j), series, height: 190, yMin: 0, tz: true, padL: PAD_L, bandInset: n, centerLabels: true,
    band: { lo: Array.from({ length: n }, (_, j) => at(P.p10, j)), hi: Array.from({ length: n }, (_, j) => at(P.p90, j)) },
    hourOf: (j) => (hourOf(ts[j]) < P.step_h ? 0 : 1), dayLabel: (j) => dayShort(ts[j]),
    tooltip: (j) => {
      const mv = Object.entries(P.models).filter(([, v]) => at(v, j) != null).sort((a, b) => at(b[1], j) - at(a[1], j));
      const end = T[P.start_index + (j + 1) * P.step_h] || ts[j];
      let h = `<b>By ${dayShort(end)} ${fmtHour(hourOf(end))}</b><br>Best estimate <b>${r0(best[j])} cm</b><br>Likely ${r0(at(P.p10, j))}–${r0(at(P.p90, j))} cm`;
      if (mv.length) h += `<br>Most: ${label[mv[0][0]]} ${r0(at(mv[0][1], j))} cm<br>Least: ${label[mv[mv.length - 1][0]]} ${r0(at(mv[mv.length - 1][1], j))} cm`;
      return h;
    },
  });
  $("#plume-legend").innerHTML = `<span><i style="background:var(--series-1)"></i>Best estimate</span><span><i class="box" style="background:var(--band)"></i>Likely range</span><span><i style="background:var(--muted-line)"></i>Each model</span>`;
}

function renderTemp() {
  // Village temperature, next 7 days, hourly
  const T = F.times, H = F.hourly[ELEV];
  const i0 = F.now_index, i1 = Math.min(T.length, i0 + 7 * 24 + 1);
  const ts = T.slice(i0, i1);
  const vals = H.temp.slice(i0, i1);
  lines($("#chart-temp"), {
    t: ts.map(tms), tz: true, hourOf: (i) => hourOf(ts[i]), dayLabel: (i) => dayShort(ts[i]),
    series: [{ values: vals, color: "var(--series-2)", name: "Village" }],
    refs: [{ y: 0, label: "0°C" }], height: 190,
    yFmt: (v) => `${v}°`,
    tooltip: (i) => `<b>${dayShort(ts[i])} ${fmtHour(hourOf(ts[i]))}</b><br><b>${deg(vals[i])}</b> at the Village`,
  });
}

function renderStorms() {
  const S = F.storm_watch;
  if (!S) return;
  const range = (a, b) => `${dayShort(a)}–${dayShort(b)}, ${dateShort(a)}–${ymd(b)[2]}`;
  let h = "";
  if (S.storms.length) {
    for (const st of S.storms) {
      const big = st.p30 >= 0.3 ? `, ${Math.round(st.p30 * 100)}% chance of ${S.big_storm_cm}+` : "";
      h += `<div class="storm"><div class="ic">${st.level === "likely" ? "❄️" : "🌨️"}</div><div>
        <div class="hd">Storm potential ${range(st.start, st.end)}</div>
        <div class="sd">${Math.round(st.p15 * 100)}% chance of ${S.storm_cm}+ cm${big} · ~${r0(st.med)} cm, up to ${r0(st.p90)}</div>
      </div></div>`;
    }
  } else {
    h = `<div class="storm"><div class="ic">☀️</div><div><div class="hd">No storm in sight</div>
      <div class="sd">${Math.round(S.p_any15 * 100)}% chance of a ${S.storm_cm}+ cm storm in days 7–14</div></div></div>`;
  }
  $("#storms").innerHTML = h;
  // One row per day: storm chance (3 days around the day) + Village high / low
  const shade = (p) => (p >= 0.6 ? ["var(--seq-600)", "#fff"] : p >= 0.4 ? ["var(--seq-400)", "#fff"] : p >= 0.25 ? ["var(--seq-200)", "#0b0b0b"] : p >= 0.1 ? ["var(--seq-100)", "#0b0b0b"] : [null, null]);
  const byDate = Object.fromEntries(F.days.map((d) => [d.date, d]));
  $("#ext-rows").innerHTML = S.days.slice(0, 8).map((x) => {
    const [bg, ink] = shade(x.p15);
    const P = byDate[x.date] && byDate[x.date].points[ELEV];
    return `<div class="row"><div class="dn">${dayShort(x.date)}<small>${dateShort(x.date)}</small></div>
      <div class="chip" style="${bg ? `background:${bg};color:${ink}` : ""}" title="Chance of ${S.storm_cm}+ cm in the 3 days around this day">❄ ${Math.round(x.p15 * 100)}%</div>
      <div class="tt"><b>${P ? deg(P.tmax) : "–"}</b> <span>/ ${P ? deg(P.tmin) : "–"}</span></div></div>`;
  }).join("");
}

function hourlyAxis() {
  const T = F.times;
  return { t: T.map(tms), hourOf: (i) => hourOf(T[i]), dayLabel: (i) => dayShort(T[i]), tz: true, nowIndex: F.now_index };
}

function renderFzl() {
  const T = F.times, H = F.hourly[ELEV];
  lines($("#chart-fzl"), {
    ...hourlyAxis(), height: 190, yMin: 0,
    series: [{ values: H.fzl, color: "var(--series-1)", name: "Freezing level" }],
    refs: F.resort.points.map((p) => ({ y: p.elev, label: `${p.short} ${p.elev} m` })),
    yFmt: (v) => (v >= 1000 ? `${(v / 1000).toFixed(1)}k` : `${v}`),
    tooltip: (i) => `<b>${dayShort(T[i])} ${fmtHour(hourOf(T[i]))}</b><br>Freezing level <b>${r0(H.fzl[i])} m</b>`,
  });
}

function renderWind() {
  const T = F.times, S = F.hourly.summit;
  const hasRidge = S.w700 && S.w700.some((v) => v != null);
  const series = [{ values: S.gust, color: "var(--series-1)", name: "Gusts" }];
  if (hasRidge) series.push({ values: S.w700, color: "var(--series-2)", name: "Ridge wind" });
  lines($("#chart-wind"), {
    ...hourlyAxis(), height: 190, yMin: 0, yMax: 90,
    series, refs: [{ y: 80, label: "lift holds", include: false }],
    tooltip: (i) => `<b>${dayShort(T[i])} ${fmtHour(hourOf(T[i]))}</b><br>Gusts <b>${r0(S.gust[i])} km/h</b>${hasRidge ? `<br>Ridge wind ${r0(S.w700[i])} km/h` : ""}`,
  });
  const leg = document.createElement("div");
  leg.className = "legend";
  leg.innerHTML = series.map((s) => `<span><i style="background:${s.color}"></i>${s.name}</span>`).join("");
  $("#chart-wind").appendChild(leg);
}

function renderAll() {
  hideTip();
  // Each card renders on its own: one failure must not blank the rest of the page.
  const steps = [renderHeader, renderRecent, renderDays, renderDetail, renderSnowTotals,
    () => renderPlume(renderTiming()), renderTemp, renderStorms, renderFzl, renderWind];
  for (const fn of steps) {
    try { fn(); } catch (e) { console.error(`${fn.name || "render"} failed`, e); }
  }
}

async function getJSON(url) {
  const r = await fetch(`${url}?t=${Math.floor(Date.now() / 600000)}`);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

async function main() {
  const theme = localStorage.getItem("theme");
  if (theme) document.documentElement.dataset.theme = theme;
  $("#theme-btn").addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme
      ? document.documentElement.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = dark ? "light" : "dark";
    localStorage.setItem("theme", document.documentElement.dataset.theme);
  });
  try {
    F = await getJSON("data/forecast.json");
  } catch (e) {
    $("#updated").innerHTML = `<span class="err">Could not load forecast: ${e.message}</span>`;
    return;
  }
  OBS = await getJSON("data/obs.json").catch(() => null);
  renderAll();
  let w = window.innerWidth;
  window.addEventListener("resize", () => { if (Math.abs(window.innerWidth - w) > 30) { w = window.innerWidth; renderAll(); } });
}

main();
