import { columns, lines, hideTip } from "./charts.js";

const $ = (s) => document.querySelector(s);
const state = { elev: localStorage.getItem("elev") || "mid", day: null };
let F, OBS, VER;

const SKY = { sun: "☀️", partly: "⛅", cloud: "☁️", fog: "🌫️", snow: "🌨️", "snow-heavy": "❄️", rain: "🌧️", mix: "🌨️", unknown: "·" };
const ELEV_COLOR = { base: "var(--series-1)", mid: "var(--series-2)", summit: "var(--series-3)" };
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
const point = (k) => F.resort.points.find((p) => p.key === k);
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
  return `<span class="conf" title="${c ? c.level + " confidence" : ""}" aria-label="${c ? c.level + " confidence" : ""}">${[1, 2, 3].map((i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`;
};
function heatColor(v) {
  if (v == null || v < 0.5) return null;
  const steps = [[2, "--seq-100"], [5, "--seq-200"], [10, "--seq-300"], [15, "--seq-400"], [20, "--seq-500"], [30, "--seq-600"], [Infinity, "--seq-700"]];
  const [, c] = steps.find(([t]) => v < t);
  return { bg: `var(${c})`, ink: v >= 10 ? "#fff" : "#0b0b0b" };
}

// ---------------------------------------------------------------- render
function renderHeader() {
  $("#resort-name").textContent = F.resort.name;
  const g = F.generated_local;
  const okModels = F.models.filter((m) => m.ok).length;
  const okEns = F.ensembles.filter((m) => m.ok);
  const members = okEns.reduce((a, m) => a + (m.members || 0), 0);
  const nStale = [...F.models, ...F.ensembles].filter((m) => m.ok && m.stale).length;
  $("#updated").textContent = `Updated ${dayShort(g)} ${fmtHour(hourOf(g))} · ${okModels} models + ${okEns.length} ensembles (${members} runs)` +
    (nStale ? ` · ${nStale} from an earlier run` : "");
  const seg = $("#elev-seg");
  seg.innerHTML = F.resort.points.map((p) => `<button role="tab" data-k="${p.key}" aria-selected="${p.key === state.elev}">${p.short}<small>${p.elev.toLocaleString()} m</small></button>`).join("");
  seg.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    state.elev = b.dataset.k; localStorage.setItem("elev", state.elev); renderAll();
  }));
}

function renderRecent() {
  const p = point(state.elev);
  const rep = OBS && OBS.resort;
  const tiles = [];
  const up = rep && rep.upper;
  if (up) {
    tiles.push(["Overnight", up.overnight, "cm"], ["24 hours", up.h24, "cm"], ["7 days", up.d7, "cm"], ["Base", up.base, "cm"]);
  } else {
    const r = F.recent[state.elev];
    tiles.push(["12 hours", r.h12, "cm"], ["24 hours", r.h24, "cm"], ["72 hours", r.h72, "cm"], ["7 days", r.h168, "cm"]);
  }
  $("#recent-tiles").innerHTML = tiles.map(([l, v, u]) => `<div class="tile"><div class="lbl">${l}</div><div class="val">${v == null ? "–" : Math.round(v)}<small>${u}</small></div></div>`).join("");

  const notes = [];
  if (up) notes.push(`<b>Resort snow report</b> (upper mountain), ${rep.updated || ""}.`);
  else notes.push(`<b>Model-estimated snowfall</b> at ${p.short} (resort report unavailable).`);
  const pl = OBS && OBS.pillow;
  if (pl && pl.change) {
    const c = pl.change;
    notes.push(`Snow pillow at the Village measured <b>+${r0(c.h24)} mm</b> water in 24 h, <b>+${r0(c.h72)} mm</b> in 72 h (≈ ${r0((c.h24 || 0) * 1.3)} / ${r0((c.h72 || 0) * 1.3)} cm of snow).`);
  }
  const r = F.recent[state.elev];
  notes.push(`Models estimate ${cm(r.h24)} cm (24 h), ${cm(r.h72)} cm (72 h), ${cm(r.h168)} cm (7 days) at ${p.short}.`);
  const today = F.days.find((d) => d.lead === 0);
  const s = today && today.points[state.elev] && today.points[state.elev].surface;
  if (s) {
    if (s.crust) notes.push(`⚠️ Melt-freeze crust at ${p.short} from ${s.last_melt ? dateShort(s.last_melt) : "recent warmth"}${s.buried_cm >= 1 ? `, ${r0(s.buried_cm)} cm of new snow on top` : ""}.`);
    else if (s.melting) notes.push(`Snow is warm or melting at ${p.short}.`);
    else notes.push(`No recent melt-freeze crust at ${p.short}.`);
  }
  $("#recent-note").innerHTML = notes.join("<br>");
}

function upcoming() { return F.days.filter((d) => d.lead >= 0 && d.rating); }

function renderDays() {
  const days = upcoming();
  if (state.day == null || !days.find((d) => d.date === state.day)) state.day = days[0] && days[0].date;
  const wrap = $("#days");
  wrap.innerHTML = days.map((d) => {
    const P = d.points[state.elev];
    const s = P.snow || {};
    const g = d.points.summit;
    const snowTxt = d.lead >= 8
      ? `${s.prob5 ?? "–"}%<small> 5+ cm</small>`
      : `${cm(s.p50)}<small> cm${s.p90 >= 1 && d.lead > 0 ? ` (${r0(s.p10)}–${r0(s.p90)})` : ""}</small>`;
    const wind = Math.max(g.gust_max || 0, g.ridge_max || 0);
    return `<button class="day" aria-pressed="${d.date === state.day}" data-d="${d.date}">
      <div class="dname">${dayName(d)}</div>
      <div class="ddate">${dateShort(d.date)} ${confDots(d.confidence)}</div>
      <div class="sky" aria-hidden="true">${SKY[d.sky] || ""}</div>
      <div><span class="rating" style="${ratingStyle(d.rating.score)}">${d.rating.score}</span>${d.lead >= 1 && d.rating.p_great != null ? `<span class="pgreat" title="Chance of a great day (80+)">${Math.round(d.rating.p_great * 100)}% 80+</span>` : ""}</div>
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
  const fc = OBS && OBS.resort && OBS.resort.forecast;
  $("#best").innerHTML = (best ? `<b>Best bet this week:</b> ${dayName(best.d)} ${dateShort(best.d.date)}, <span class="rating" style="${ratingStyle(best.d.rating.score)}">${best.d.rating.score}</span> ${best.d.rating.label}${best.d.rating.reasons.length ? ` (${best.d.rating.reasons.slice(0, 2).join(", ")})` : ""}.` : "") +
    (fc && fc.summary ? `<br><b>Resort forecaster:</b> ${fc.summary}` : "");
  wrap.querySelectorAll(".day").forEach((b) => b.addEventListener("click", () => {
    state.day = b.dataset.d;
    wrap.querySelectorAll(".day").forEach((x) => x.setAttribute("aria-pressed", x.dataset.d === state.day));
    renderDetail();
  }));
}

function renderDetail() {
  const d = F.days.find((x) => x.date === state.day);
  if (!d) { $("#day-detail").innerHTML = ""; return; }
  const R = d.rating, P = d.points[state.elev], s = P.snow || {}, C = d.confidence;
  const [y, m, dd] = ymd(d.date);
  const parts = [["Fresh snow", R.parts.fresh, 35], ["Wind", R.parts.wind, 20], ["Visibility", R.parts.vis, 15], ["Temperature", R.parts.temp, 15], ["Surface", R.parts.surface, 15]];
  const pts = F.resort.points;
  const facts = [
    [`Snow at ${point(state.elev).short}`, s.p50 == null ? "–" : `${cm(s.p50)} cm`, s.p90 != null && s.p90 >= 1 ? `range ${r0(s.p10)}–${r0(s.p90)} · ${s.prob5}% chance 5+ cm` : ""],
    ["Overnight before", `${cm(R.overnight_cm)} cm`, "4 pm – 9 am, Village"],
    ["Fresh snow", `${cm(R.fresh_cm)} cm`, d.lead >= 2 ? `expected · ${Math.round((R.p_fresh10 || 0) * 100)}% chance of 10+ cm` : `weighted, from ${cm(R.snow_96h)} cm in 4 days`],
    ...(d.lead >= 1 && R.p_great != null ? [["Chance of a great day", `${Math.round(R.p_great * 100)}%`, `scoring 80+, across ${R.n_scenarios} scenarios`]] : []),
    ["Ridge wind (max)", `${r0(R.gust_max)} km/h`, d.lead >= 1 ? `typical · ${Math.round((R.p_hold || 0) * 100)}% chance of lift holds` : "lift hours"],
    ["Freezing level", P.fzl_max == null ? "–" : `${r0(P.fzl_min)}–${r0(P.fzl_max)} m`, ""],
    ["Low cloud", P.cloud_low == null ? (P.cloud == null ? "–" : `${P.cloud}% cloud`) : `${P.cloud_low}%`, "lift hours"],
    ["Rain", s.rain_mm >= 0.5 ? `${r1(s.rain_mm)} mm` : "none", d.lead >= 1 && R.p_rain ? `${Math.round(R.p_rain * 100)}% chance during lift hours` : ""],
    ...pts.map((p) => [`${p.short} ${p.elev} m`, `${deg(d.points[p.key].tmax)} / ${deg(d.points[p.key].tmin)}`, "high / low"]),
  ];
  if (R.wind_chill != null && R.wind_chill < -20) facts.push(["Wind chill", `${R.wind_chill}°`, "coldest, Village"]);
  // Resort forecaster text for the matching period
  let rf = "";
  const fc = OBS && OBS.resort && OBS.resort.forecast;
  if (fc && fc.periods) {
    const want = d.lead === 0 ? "Today" : DOW_LONG[dowOf(d.date)];
    const per = fc.periods.find((p) => p.name === want);
    if (per && per.text) rf = `<p class="note"><b>Resort forecaster:</b> ${per.text}${per.fzl != null ? ` Freezing level ${per.fzl} m.` : ""}</p>`;
  }
  $("#day-detail").innerHTML = `
    <div class="detail-head">
      <span class="rating" style="${ratingStyle(R.score)}">${R.score}</span>
      <div><h2>${R.label} · ${DOW_LONG[dowOf(d.date)]}, ${MON[m - 1]} ${dd}</h2>
      <div class="sub" style="margin:0">${C ? `${C.level} confidence. ${C.text}` : ""}</div></div>
    </div>
    <ul class="reasons">${R.reasons.map((x) => `<li>${x}</li>`).join("") || "<li>Nothing notable</li>"}</ul>
    <div class="parts">${parts.map(([n, v, w]) => `<span>${n}</span><span class="meter" role="meter" aria-valuenow="${Math.round(v * 100)}" aria-valuemin="0" aria-valuemax="100" aria-label="${n}"><span style="width:${Math.round(v * 100)}%"></span></span><span>${Math.round(v * w)}/${w}</span>`).join("")}</div>
    ${rf}
    <div class="facts">${facts.map(([l, v, sub]) => `<div class="fact"><div class="lbl">${l}</div><div class="val">${v}</div>${sub ? `<div class="lbl">${sub}</div>` : ""}</div>`).join("")}</div>`;
}

function truthFor(date) {
  if (!VER || !VER.truth) return null;
  return VER.truth.find((t) => t.date === date);
}

function renderDaily() {
  const days = F.days.filter((d) => d.points[state.elev] && d.points[state.elev].snow && d.points[state.elev].snow.p50 != null);
  const div = days.findIndex((d) => d.lead >= 0);
  const S = days.map((d) => d.points[state.elev].snow);
  columns($("#chart-daily"), {
    values: S.map((s) => s.p50),
    lo: S.map((s, i) => (days[i].lead >= 0 ? s.p10 : null)),
    hi: S.map((s, i) => (days[i].lead >= 0 ? s.p90 : null)),
    labels: days.map((d) => (d.lead === 0 ? "Today" : dayShort(d.date).slice(0, 2) + " " + ymd(d.date)[2])),
    color: "var(--series-1)",
    fade: days.map((d) => d.lead >= 8),
    topLabels: days.map((d, i) => (d.lead >= 8 && S[i].prob5 >= 10 ? `${S[i].prob5}%` : "")),
    divider: div,
    height: 210,
    yFmt: (v) => `${v}`,
    tooltip: (i) => {
      const d = days[i], s = S[i];
      let h = `<b>${dayName(d)}, ${dateShort(d.date)}</b> · ${point(state.elev).short}<br>`;
      h += `Best estimate <b>${cm(s.p50)} cm</b>`;
      if (d.lead >= 0) h += `<br>Likely range ${r0(s.p10)}–${r0(s.p90)} cm<br>Chance of 5+ cm: ${s.prob5}% · 15+ cm: ${s.prob15}%`;
      if (s.rain_mm >= 0.5) h += `<br>Rain ${r1(s.rain_mm)} mm`;
      if (d.confidence) h += `<br>${d.confidence.level} confidence`;
      if (d.lead < 0) {
        h += `<br><i>Model estimate (past)</i>`;
        const t = truthFor(days[i + 1] ? days[i + 1].date : null);
        if (t) h += `<br>Measured next morning: ${t.resort_h24 != null ? `resort ${t.resort_h24} cm, ` : ""}${t.swe_mm != null ? `pillow ${t.swe_mm} mm water` : ""}`;
      }
      return h;
    },
  });
  $("#snow-sub").textContent = `${point(state.elev).name}, ${point(state.elev).elev} m. Bars are the best estimate, whiskers the likely range (8 in 10). Faded bars (day 8+) are low-confidence; the % is the chance of 5+ cm. Shaded = past (model estimate).`;
}

function render3h() {
  const H = F.hourly[state.elev];
  const T = F.times, now = F.now_index;
  const start = now - (now % 3);
  const vals = [], labels = [], idx = [];
  for (let i = start; i < Math.min(T.length, start + 72); i += 3) {
    let sn = 0, rn = 0;
    for (let k = i; k < i + 3 && k < T.length; k++) { sn += H.snow[k] || 0; rn += H.rain[k] || 0; }
    vals.push(Math.round(sn * 10) / 10); idx.push([i, rn]);
    const h = hourOf(T[i]);
    labels.push(h === 0 ? dayShort(T[i]) : h === 12 ? "noon" : "");
  }
  columns($("#chart-3h"), {
    values: vals, labels, color: "var(--series-1)", height: 180, minMax: 2, forceLabels: true,
    yFmt: (v) => `${v}`,
    tooltip: (j) => {
      const [i, rn] = idx[j];
      const t = T[i];
      let h = `<b>${dayShort(t)} ${fmtHour(hourOf(t))} – ${fmtHour((hourOf(t) + 3) % 24)}</b><br>Snow <b>${r1(vals[j])} cm</b>`;
      if (rn >= 0.2) h += `<br>Rain ${r1(rn)} mm`;
      h += `<br>Temp ${deg(H.temp[i])} · gusts ${r0(F.hourly.summit.gust[i])} km/h (summit)`;
      return h;
    },
  });
}

function renderPlume() {
  const P = F.plume;
  const T = F.times;
  const n = P.p50.length;
  const t = [], ts = [];
  for (let j = 0; j < n; j++) { const s = T[P.start_index + j * P.step_h]; ts.push(s); t.push(tms(s)); }
  const series = Object.entries(P.models).map(([id, v]) => ({ values: Array.from({ length: n }, (_, j) => (j < v.length ? v[j] : null)), color: "var(--muted-line)", width: 1.25, muted: true, id }));
  series.push({ values: P.blend.slice(0, n), color: "var(--series-1)", width: 2.5, name: "Best estimate", endLabel: true });
  const label = Object.fromEntries(F.models.map((m) => [m.id, m.label]));
  lines($("#chart-plume"), {
    t, series, band: { lo: P.p10, hi: P.p90 }, height: 220, yMin: 0, tz: true,
    hourOf: (i) => hourOf(ts[i]), dayLabel: (i) => (i === 0 ? "" : dayShort(ts[i])),
    yFmt: (v) => `${v}`,
    tooltip: (j) => {
      const mv = Object.entries(P.models).filter(([, v]) => j < v.length && v[j] != null).sort((a, b) => b[1][j] - a[1][j]);
      let h = `<b>By ${dayShort(ts[j])} ${fmtHour(hourOf(ts[j]))}</b> · Village<br>Best estimate <b>${r0(P.blend[j])} cm</b><br>Ensemble range ${r0(P.p10[j])}–${r0(P.p90[j])} cm`;
      if (mv.length) h += `<br>Wettest: ${label[mv[0][0]]} ${r0(mv[0][1][j])} cm<br>Driest: ${label[mv[mv.length - 1][0]]} ${r0(mv[mv.length - 1][1][j])} cm`;
      return h;
    },
  });
  $("#plume-legend").innerHTML = `<span><i style="background:var(--series-1)"></i>Best estimate</span><span><i class="box" style="background:var(--band)"></i>Ensemble 8-in-10 range</span><span><i style="background:var(--muted-line)"></i>Individual models</span>`;
}

function hourlyAxis() {
  const T = F.times;
  return { t: T.map(tms), hourOf: (i) => hourOf(T[i]), dayLabel: (i) => dayShort(T[i]), tz: true, nowIndex: F.now_index };
}

function renderTemp() {
  const ax = hourlyAxis();
  const T = F.times;
  const pts = F.resort.points;
  lines($("#chart-temp"), {
    ...ax, height: 210,
    series: pts.map((p) => ({ values: F.hourly[p.key].temp, color: ELEV_COLOR[p.key], name: p.short })),
    refs: [{ y: 0, label: "0°C" }],
    yFmt: (v) => `${v}°`,
    tooltip: (i) => `<b>${dayShort(T[i])} ${dateShort(T[i])}, ${fmtHour(hourOf(T[i]))}</b>` +
      pts.map((p) => `<div class="row"><span class="sw" style="background:${ELEV_COLOR[p.key]}"></span>${p.short}: <b>${deg(F.hourly[p.key].temp[i])}</b></div>`).join(""),
  });
  $("#temp-legend").innerHTML = pts.map((p) => `<span><i style="background:${ELEV_COLOR[p.key]}"></i>${p.short} (${p.elev} m)</span>`).join("");
}

function renderFzl() {
  const ax = hourlyAxis();
  const T = F.times, H = F.hourly.mid;
  lines($("#chart-fzl"), {
    ...ax, height: 190, yMin: 0,
    series: [{ values: H.fzl, color: "var(--series-1)", name: "Freezing level" }],
    refs: F.resort.points.map((p) => ({ y: p.elev, label: `${p.short} ${p.elev} m` })),
    yFmt: (v) => (v >= 1000 ? `${(v / 1000).toFixed(1)}k` : `${v}`),
    tooltip: (i) => `<b>${dayShort(T[i])} ${fmtHour(hourOf(T[i]))}</b><br>Freezing level <b>${r0(H.fzl[i])} m</b>`,
  });
}

function renderWind() {
  const ax = hourlyAxis();
  const T = F.times, S = F.hourly.summit;
  const hasRidge = S.w700 && S.w700.some((v) => v != null);
  const series = [{ values: S.gust, color: "var(--series-1)", name: "Gusts (10 m)" }];
  if (hasRidge) series.push({ values: S.w700, color: "var(--series-2)", name: "Free-air wind at summit height" });
  lines($("#chart-wind"), {
    ...ax, height: 190, yMin: 0, yMax: 90,
    series, refs: [{ y: 60, label: "windy", include: false }, { y: 80, label: "lift holds likely", include: false }],
    tooltip: (i) => `<b>${dayShort(T[i])} ${fmtHour(hourOf(T[i]))}</b><br>Gusts <b>${r0(S.gust[i])} km/h</b>${hasRidge ? `<br>Free-air wind ${r0(S.w700[i])} km/h` : ""}`,
  });
  const leg = document.createElement("div");
  leg.className = "legend";
  leg.innerHTML = series.map((s) => `<span><i style="background:${s.color}"></i>${s.name}</span>`).join("");
  $("#chart-wind").appendChild(leg);
}

function renderHeat() {
  const days = F.days.filter((d) => d.lead >= 0);
  const e = state.elev;
  const row = (name, vals, cls = "") => `<tr class="${cls}"><th class="m">${name}</th>${vals.map((v) => {
    const c = heatColor(v);
    return `<td style="${c ? `background:${c.bg};color:${c.ink}` : ""}">${v == null ? "" : v < 0.5 ? "·" : Math.round(v)}</td>`;
  }).join("")}</tr>`;
  let h = `<table class="heat"><thead><tr><th class="m"></th>${days.map((d) => `<th>${d.lead === 0 ? "Tdy" : dayShort(d.date).slice(0, 2)}<br>${ymd(d.date)[2]}</th>`).join("")}</tr></thead><tbody>`;
  h += row("Blend", days.map((d) => d.points[e].snow && d.points[e].snow.p50), "blend");
  h += `<tr class="sep"><th class="m" colspan="${days.length + 1}">Models</th></tr>`;
  for (const m of F.models.filter((x) => x.ok)) h += row(m.label + (m.stale ? " *" : ""), days.map((d) => (d.points[e].models || {})[m.id]));
  h += `<tr class="sep"><th class="m" colspan="${days.length + 1}">Ensemble medians</th></tr>`;
  for (const m of F.ensembles.filter((x) => x.ok)) h += row(m.label + (m.stale ? " *" : ""), days.map((d) => { const x = (d.points[e].ens || {})[m.id]; return x ? x.p50 : null; }));
  h += "</tbody></table>";
  if ([...F.models, ...F.ensembles].some((m) => m.ok && m.stale)) h += `<p class="note">* Couldn't be refreshed this time; showing that model's previous run.</p>`;
  $("#heat").innerHTML = h;
  $("#models-sub").textContent = `Daily snowfall (cm) at ${point(e).short} by model. Darker = more snow. Blank = beyond that model's range.`;
}

function renderVerify() {
  const el = $("#verify");
  if (!VER) { el.innerHTML = `<p class="note">Verification data not available yet.</p>`; return; }
  const label = Object.fromEntries([...F.models.map((m) => [m.id, m.label]), ["Blend", "Blend (this site)"]]);
  let h = "";
  const rk = VER.ranking_swe || [];
  if (rk.length) {
    const prov = rk[0].n < 30;
    h += `<p class="sub">Average error of 1–3 day forecasts of water content (mm) vs the Village snow pillow. Lower is better.${prov ? " <b>Provisional</b>: too few days for firm rankings yet." : ""}</p>`;
    h += `<table class="score"><thead><tr><th>Source</th><th>Avg error</th><th>Bias</th><th>Days</th></tr></thead><tbody>`;
    h += rk.map((r) => `<tr${r.source === "Blend" ? ' style="font-weight:650"' : ""}><td>${label[r.source] || r.source}</td><td>${r1(r.mae)} mm</td><td>${r.bias > 0 ? "+" : ""}${r1(r.bias)}</td><td>${r.n}</td></tr>`).join("");
    h += `</tbody></table>`;
    const rr = VER.ranking_resort || [];
    if (rr.length) {
      h += `<p class="sub" style="margin-top:12px">Same, in cm of snow vs the resort's 24 h report.</p><table class="score"><thead><tr><th>Source</th><th>Avg error</th><th>Bias</th><th>Days</th></tr></thead><tbody>`;
      h += rr.map((r) => `<tr><td>${label[r.source] || r.source}</td><td>${r1(r.mae)} cm</td><td>${r.bias > 0 ? "+" : ""}${r1(r.bias)}</td><td>${r.n}</td></tr>`).join("");
      h += `</tbody></table>`;
    }
  } else {
    h += `<p class="note">Collecting data: ${VER.n_runs} forecast run${VER.n_runs === 1 ? "" : "s"} archived so far. Every run is saved and compared with what actually fell at the Village (snow pillow water content + the resort's 24 h report). Rankings appear after a few days; they become meaningful after ~25 snow days.</p>`;
  }
  const tr = (VER.truth || []).slice(-7).reverse();
  if (tr.length) {
    h += `<p class="sub" style="margin-top:12px">Recent measurements (24 h to ~6 am)</p><table class="score"><thead><tr><th>Morning of</th><th>Resort 24 h</th><th>Pillow water</th></tr></thead><tbody>`;
    h += tr.map((t) => `<tr><td>${dayShort(t.date)} ${dateShort(t.date)}</td><td>${t.resort_h24 != null ? t.resort_h24 + " cm" : "–"}</td><td>${t.swe_mm != null ? t.swe_mm + " mm" : "–"}</td></tr>`).join("");
    h += `</tbody></table>`;
  }
  el.innerHTML = h;
}

function renderAbout() {
  $("#about").innerHTML = `
    <p><b>Sources.</b> Weather models via <a href="https://open-meteo.com/">Open-Meteo</a> (CC BY 4.0): ${F.models.filter((m) => m.ok).map((m) => `${m.label} (${m.provider})`).join(", ")}. Ensembles: ${F.ensembles.filter((m) => m.ok).map((m) => `${m.label} ×${m.members}`).join(", ")}. Snow pillow: Alberta Environment and Protected Areas, station 05BB803 (provisional data). Snow report and forecaster text: Banff Sunshine Village.</p>
    <p><b>Elevation.</b> Each model is queried separately at the base, Village and summit, with temperature adjusted to that height. Rain vs snow and snow density (snow-to-water ratio, 7:1 to 16:1 by temperature) are computed per elevation from temperature and humidity, not taken from the models' fixed 7:1.</p>
    <p><b>Blending.</b> Days 0–2 lean on high-resolution models (HRDPS 2.5 km, ECMWF 9 km, RDPS); days 3–6 mix global models with ensembles; days 7+ use ensembles only, with their spread widened because raw ensembles are over-confident. The best estimate is a weighted median; the range covers 8 in 10 outcomes.</p>
    <p><b>Day rating.</b> Every model run and ensemble member (~100–170 scenarios) is rated as a full day, and the score is their weighted average; "80+ %" is the share of scenarios that make it a great day, and lift-hold and rain chances come out the same way. Fresh snow (35): snow from the last 4 days, fading linearly from 100% (fell just before 9 am) to 0% (4 days old); 20+ cm of weighted snow is full marks. Wind (20), visibility (15), temperature (15) and snow surface (15). Likely lift holds cap the day at 40; rain at the Village caps it at 30. Confidence dots: ●●● high, ●●○ medium, ●○○ low.</p>
    <p>Updated every 3 hours. A personal tool, not an official forecast. Check the resort and Avalanche Canada before heading out.</p>`;
}

function renderAll() {
  hideTip();
  renderHeader();
  renderRecent();
  renderDays();
  renderDetail();
  renderDaily();
  render3h();
  renderPlume();
  renderTemp();
  renderFzl();
  renderWind();
  renderHeat();
  renderVerify();
  renderAbout();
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
  [OBS, VER] = await Promise.all([getJSON("data/obs.json").catch(() => null), getJSON("data/verification.json").catch(() => null)]);
  renderAll();
  let w = window.innerWidth;
  window.addEventListener("resize", () => { if (Math.abs(window.innerWidth - w) > 30) { w = window.innerWidth; renderAll(); } });
}

main();
