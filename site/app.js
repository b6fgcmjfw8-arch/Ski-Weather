import { columns, lines, hideTip } from "./charts.js?v=__V__";
import { renderToday } from "./today.js?v=__V__";

const $ = (s) => document.querySelector(s);
const ELEV = "mid"; // everything is shown for the Village (2,160 m)
const state = { day: null };
let F, OBS, LIFTS, SUM, CAMOBS, ALERTS, TODAY, ROADS;

// ---------------------------------------------------------------- icons (inline SVG, themed by CSS)
const CLOUD = (dy = 0, cls = "cl") => `<g transform="translate(0 ${dy})"><circle class="${cls}" cx="8" cy="14.6" r="4.4"/><circle class="${cls}" cx="13.2" cy="11.4" r="5.6"/><circle class="${cls}" cx="18" cy="15" r="3.9"/><rect class="${cls}" x="8" y="14" width="10" height="5" rx="1"/></g>`;
const SUN = (cx, cy, r, ray) => `<circle class="sun" cx="${cx}" cy="${cy}" r="${r}"/>` +
  [0, 45, 90, 135, 180, 225, 270, 315].map((a) => {
    const c = Math.cos((a * Math.PI) / 180), s = Math.sin((a * Math.PI) / 180);
    return `<line class="ray" x1="${(cx + c * (r + 2)).toFixed(1)}" y1="${(cy + s * (r + 2)).toFixed(1)}" x2="${(cx + c * (r + 2 + ray)).toFixed(1)}" y2="${(cy + s * (r + 2 + ray)).toFixed(1)}"/>`;
  }).join("");
const FLAKES = (pts) => pts.map(([x, y]) => `<circle class="pp" cx="${x}" cy="${y}" r="1.35"/>`).join("");
const SKY_SVG = {
  sun: SUN(12, 12, 4.6, 2.6),
  partly: SUN(8.6, 8.4, 3.3, 1.9) + CLOUD(2.2),
  cloud: CLOUD(-1.5, "cl2") + CLOUD(1),
  fog: CLOUD(-3) + `<line class="fg" x1="4.5" y1="19.6" x2="19.5" y2="19.6"/><line class="fg" x1="7" y1="22.6" x2="17" y2="22.6"/>`,
  snow: CLOUD(-3.4) + FLAKES([[8.5, 20.4], [15.5, 20.4], [12, 23]]),
  "snow-heavy": CLOUD(-3.6, "cl2") + FLAKES([[6.5, 19.8], [12, 19.8], [17.5, 19.8], [9.2, 23], [14.8, 23]]),
  rain: CLOUD(-3.4) + `<line class="pl" x1="9" y1="19" x2="8" y2="22.4"/><line class="pl" x1="13" y1="19" x2="12" y2="22.4"/><line class="pl" x1="17" y1="19" x2="16" y2="22.4"/>`,
  mix: CLOUD(-3.4) + `<line class="pl" x1="9" y1="19" x2="8" y2="22.4"/>` + FLAKES([[13, 21.4]]) + `<line class="pl" x1="17" y1="19" x2="16" y2="22.4"/>`,
};
const skyIcon = (k) => (SKY_SVG[k] ? `<svg class="wxi" viewBox="0 0 24 24" aria-hidden="true">${SKY_SVG[k]}</svg>` : "");
const useIcon = (id, cls = "") => `<svg class="${cls}" aria-hidden="true"><use href="#${id}"/></svg>`;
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
const deg = (v) => (v == null ? "–" : `${Math.round(v) < 0 ? "−" : ""}${Math.abs(Math.round(v))}°`);
const dayName = (d) => (d.lead === 0 ? "Today" : d.lead === 1 ? "Tomorrow" : dayShort(d.date));

const ratingTier = (score) => (score == null ? null : score >= 88 ? 4 : score >= 78 ? 3 : score >= 62 ? 2 : score >= 45 ? 1 : 0);
// Score as a ring gauge (0–100): arc length = score, colour = tier.
function ring(score, lg = false) {
  // Every day is a ring: arc length = score. Great / Epic get a thicker arc and a tinted fill.
  const t = ratingTier(score);
  const top = t != null && t >= 3;
  const r = top ? 15 : 15.5, sw = top ? 5 : lg ? 3.4 : 3.6;
  const C = 2 * Math.PI * r;
  const frac = Math.max(0, Math.min(100, score ?? 0)) / 100;
  const fill = top ? `<circle class="tint" cx="19" cy="19" r="${r - sw / 2}"/>` : "";
  const arc = t == null ? "" : `<circle class="arc" cx="19" cy="19" r="${r}" stroke-width="${sw}" stroke-dasharray="${(C * frac).toFixed(1)} ${C.toFixed(1)}"/>`;
  return `<span class="ring t${t ?? "x"}${lg ? " lg" : ""}" title="Ski score ${score ?? "–"}/100"><svg viewBox="0 0 38 38" aria-hidden="true">${fill}<circle class="trk" cx="19" cy="19" r="${r}" stroke-width="${sw}"/>${arc}</svg><b>${score ?? "–"}</b></span>`;
}
// More than a week out one number would look surer than it is: the likely range instead
// (the middle half of the forecast versions, `range` in pipeline/score.py)
const RANGE_LEAD = 8;
const isRange = (d) => d.lead >= RANGE_LEAD && !!(d.rating.range && d.rating.range.length === 2);
const rangeTxt = (d) => { const [a, b] = d.rating.range; return a === b ? `${a}` : `${a}–${b}`; };
const scoreMark = (d) => (isRange(d) ? `<span class="srange" title="Likely ski score ${rangeTxt(d)} out of 100"><span class="sr">Likely score </span>${rangeTxt(d)}</span>` : ring(d.rating.score));
// Temperature colour (Apple-Weather-style ramp, tuned for winter): indigo → blue → cyan → mint → amber → orange
const TSTOPS = [[-30, [91, 92, 214]], [-18, [64, 128, 232]], [-8, [62, 182, 226]], [0, [104, 214, 180]], [6, [242, 192, 64]], [14, [244, 114, 48]]];
function tempColor(v) {
  if (v <= TSTOPS[0][0]) return `rgb(${TSTOPS[0][1]})`;
  for (let i = 1; i < TSTOPS.length; i++) {
    const [b, cb] = TSTOPS[i], [a, ca] = TSTOPS[i - 1];
    if (v <= b) { const f = (v - a) / (b - a); return `rgb(${ca.map((x, k) => Math.round(x + (cb[k] - x) * f)).join(",")})`; }
  }
  return `rgb(${TSTOPS[TSTOPS.length - 1][1]})`;
}
const confDots = (c) => {
  const n = c ? { High: 3, Medium: 2, Low: 1 }[c.level] : 0;
  const lbl = c ? `${c.level} confidence` : "";
  return `<span class="conf" title="${lbl}" aria-label="${lbl}">${[1, 2, 3].map((i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`;
};

// ---------------------------------------------------------------- render
// The clock at Sunshine, whatever zone the phone is in: "2026-12-21T08:35:00.000Z" (Alberta stays on UTC-6)
const nowL = () => new Date(Date.now() - 6 * 36e5).toISOString();
function renderHeader() {
  $("#resort-name").textContent = F.resort.name;
  const g = F.generated_local, old = Math.floor((Date.now() - Date.parse(F.generated_utc)) / 36e5);
  // Hourly updates: more than 3 hours means they have stopped, so say so
  $("#updated").innerHTML = old >= 3 ? `<span class="stale">Forecast is ${old < 48 ? `${old} hours` : `${Math.floor(old / 24)} days`} old</span>` : `Updated ${dayShort(g)} ${fmtHour(hourOf(g))}`;
}

function renderRecent() {
  const rep = OBS && OBS.resort;
  const up = rep && rep.upper;
  const r = F.recent[ELEV];
  const tiles = up
    ? [["Overnight", up.overnight], ["24 hours", up.h24], ["7 days", up.d7], ["Base", up.base]]
    : [["12 hours", r.h12], ["24 hours", r.h24], ["72 hours", r.h72], ["7 days", r.h168]];
  // Before this morning's report is in, the last one's "overnight" is an older night
  if (up && rep.updated_iso && rep.updated_iso.slice(0, 10) < new Date(Date.now() - 6 * 36e5).toISOString().slice(0, 10)) {
    const night = new Date(Date.parse(`${rep.updated_iso.slice(0, 10)}T12:00:00Z`) - 864e5).toISOString().slice(0, 10);
    tiles[0][0] = `${dayShort(night)} night`;
    tiles[1][0] = `24 h to ${dayShort(rep.updated_iso)}`;
  }
  // When Sunshine last updated their report
  let stamp = up ? "Sunshine" : "Model estimate";
  if (up && rep.updated_iso) {
    const u = rep.updated_iso, today = new Date(Date.now() - 6 * 36e5).toISOString().slice(0, 10);   // Alberta stays on UTC-6
    const [y, m, d] = ymd(today);
    const yest = new Date(Date.UTC(y, m - 1, d - 1)).toISOString().slice(0, 10);
    const when = u.slice(0, 10) === today ? "Today" : u.slice(0, 10) === yest ? "Yesterday" : `${dayShort(u)} ${dateShort(u)}`;
    const hh = hourOf(u), mm = u.slice(14, 16);
    stamp = `Sunshine · ${when} ${hh % 12 || 12}:${mm} ${hh < 12 ? "am" : "pm"}`;
  }
  $("#report-time").textContent = stamp;
  $("#recent-tiles").innerHTML = tiles.map(([l, v]) => `<div class="tile"><div class="lbl">${l}</div><div class="val">${v == null ? "–" : Math.round(v)}<small>cm</small></div></div>`).join("");
  // Only speak up when it matters: an unburied melt-freeze crust
  const today = F.days.find((d) => d.lead === 0);
  const s = today && today.points[ELEV] && today.points[ELEV].surface;
  const crust = !!(s && s.crust);
  $("#recent-note").textContent = crust ? "⚠️ Melt-freeze crust" : "";
  $("#recent-note").hidden = !crust;
}

function upcoming() { return F.days.filter((d) => d.lead >= 0 && d.rating); }

const stormShade = (p) => (p >= 0.6 ? ["var(--seq-600)", "#fff"] : p >= 0.4 ? ["var(--seq-400)", "#fff"] : ["var(--seq-200)", "#0b0b0b"]);

// The row's figure is snow falling that day; the reasons below it talk about snow already down
function newSnowLine(d) {
  const s = d.points[ELEV].snow || {};
  if (s.p50 == null) return "";
  const lo = Math.round(s.p10 ?? s.p50), hi = Math.round(s.p90 ?? s.p50);
  return `<div class="conf-line">New snow that day: ${hi < 1 ? "none" : `${Math.round(s.p50)} cm${hi > lo ? ` (likely ${lo}–${hi})` : ""}`}${d.confidence ? ` · ${confDots(d.confidence)} ${d.confidence.level.toLowerCase()} confidence` : ""}</div>`;
}

function feelsLine(P) {
  if (P.feels_lift == null) return "";
  const sun = P.wchill_lift != null && P.feels_lift - P.wchill_lift >= 2;
  const txt = sun ? `feels like ${deg(P.feels_lift)} in the sun (${deg(P.wchill_lift)} in shade or wind)` : `feels like ${deg(P.feels_lift)}`;
  return `<div class="conf-line">Village: ${txt} · wind ~${P.wind_lift ?? "–"} km/h</div>`;
}

// What would spoil an otherwise good day, from the score's own parts
function spoilers(R) {
  const out = [];
  if (R.parts.wind <= 0.65) out.push(["i-wind", "Windy"]);
  if (R.parts.vis <= 0.5) out.push(["i-flat", "Flat light"]);
  return out;
}
const useSpoil = (id, t) => `<span title="${t}"><svg class="hi" aria-hidden="true"><use href="#${id}"/></svg><em>${t}</em></span>`;

// The best bet in the next 7 days and the next best (best_bet() in pipeline/summary.py is the same rule).
// Best bet: the day most likely to be great (share of forecast versions scoring 78+),
// which already allows for uncertainty. If no day has a real chance of great, the
// highest score. (Snow-amount confidence isn't used: it says how sure the snow total
// is, not how sure the day is to be good.)
function bestDays() {
  const late = +nowL().slice(11, 13) >= 15;
  const cand = upcoming().filter((d) => d.lead <= 7 && !(late && d.lead === 0));
  const anyGreat = cand.some((d) => (d.rating.p_great || 0) >= 0.15);
  const v = (d) => (anyGreat ? (d.rating.p_great || 0) + d.rating.score / 1e4 : d.rating.score);
  return [...cand].sort((a, b) => v(b) - v(a)).slice(0, 2);
}
// Why the second day is second: the one or two parts it loses most on
function nextBest(a, b) {
  const words = { fresh: "less fresh snow", wind: "windier", vis: "flatter light", temp: a.rating.feels_like > b.rating.feels_like ? "colder" : "warmer", surface: "poorer surface" };
  const W = b.rating.weights || {};
  const why = Object.keys(words).map((k) => [k, (a.rating.parts[k] - b.rating.parts[k]) * (W[k] || 20)]).filter(([, x]) => x >= 1.5).sort((x, y) => y[1] - x[1]).slice(0, 2).map(([k]) => words[k]);
  return `${dayName(b)}, ${b.rating.score}${why.length ? `: ${why.join(", ")}` : ""}`;
}

function detailHTML(d) {
  const R = d.rating, C = d.confidence;
  const W = R.weights || { fresh: 30, wind: 20, vis: 20, temp: 15, surface: 15 };
  const parts = [["Fresh snow", R.parts.fresh, W.fresh], ["Visibility", R.parts.vis, W.vis], ["Wind", R.parts.wind, W.wind], ["Temperature", R.parts.temp, W.temp], ["Surface", R.parts.surface, W.surface]];
  return `<div class="ddetail">
    ${C ? `<div class="conf-line"><b>${isRange(d) ? `Likely score ${rangeTxt(d)}` : R.label}</b></div>` : ""}
    ${newSnowLine(d)}
    ${feelsLine(d.points[ELEV])}
    <ul class="reasons">${R.reasons.map((x) => `<li>${x}</li>`).join("") || "<li>Nothing notable</li>"}</ul>
    <div class="parts">${parts.map(([n, v, wt]) => `<span>${n}</span><span class="meter" role="meter" aria-valuenow="${Math.round(v * 100)}" aria-valuemin="0" aria-valuemax="100" aria-label="${n}"><span style="width:${Math.round(v * 100)}%"></span></span><span>${Math.round(v * wt)}/${wt}</span>`).join("")}</div>
  </div>`;
}

function renderDays() {
  const days = upcoming().filter((d) => d.lead < 14);
  const S = F.storm_watch;
  const stormP = Object.fromEntries(((S && S.days) || []).map((x) => [x.date, x.p15]));
  const wrap = $("#days");
  // Shared temperature scale for the range bars
  const tv = days.flatMap((d) => [d.points[ELEV].tmin, d.points[ELEV].tmax]).filter((v) => v != null);
  const tLo = Math.min(...tv), tHi = Math.max(...tv), tSpan = Math.max(1, tHi - tLo);
  const pct = (v) => (((v - tLo) / tSpan) * 100).toFixed(1);
  wrap.innerHTML = days.map((d) => {
    const P = d.points[ELEV];
    const s = P.snow || {};
    const snowTxt = d.lead >= 8 ? `${s.prob5 ?? "–"}%<small class="u"> 5+cm</small>` : `${s.p50 == null ? "–" : Math.round(s.p50)}<small> cm</small>`;
    const snowy = d.lead >= 8 ? (s.prob5 ?? 0) >= 50 : (s.p50 ?? 0) >= 0.5;
    const spoil = spoilers(d.rating).map(([k, t]) => useSpoil(k, t)).join("");
    const sp = stormP[d.date];
    let chip = "";
    // Only on the days of a flagged storm (as in the "Storm potential" box), not its shoulders
    const inStorm = ((S && S.storms) || []).some((st) => d.date >= st.start && d.date <= st.end);
    if (inStorm && sp != null) {
      const [bg, ink] = stormShade(sp);
      chip = `<span class="chip" style="background:${bg};color:${ink}" title="Storm potential: ${Math.round(sp * 100)}% chance of ${S.storm_cm}+ cm over the 3 days around this day">Storm ${Math.round(sp * 100)}%</span>`;
    }
    const open = d.date === state.day;
    const bar = P.tmin != null && P.tmax != null
      ? `<span class="bar" aria-hidden="true"><i style="left:${pct(P.tmin)}%;right:${(100 - pct(P.tmax)).toFixed(1)}%;background:linear-gradient(90deg,${tempColor(P.tmin)},${tempColor(P.tmax)})"></i></span>`
      : `<span class="bar" aria-hidden="true"></span>`;
    return `<button class="drow${snowy ? " snowy" : ""}" aria-expanded="${open}" data-d="${d.date}">
      <div class="dn"><b>${dayName(d)}</b><small>${dateShort(d.date)} ${confDots(d.confidence)}</small></div>
      <div class="sk">${skyIcon(d.sky)}</div>
      <div class="sc">${scoreMark(d)}</div>
      <div class="sn"><div class="amt">${snowTxt}</div>${chip}${spoil ? `<div class="spoil">${spoil}</div>` : ""}</div>
      <div class="tt"><span class="trange" aria-label="High ${deg(P.tmax)}, low ${deg(P.tmin)}"><span class="lo">${deg(P.tmin)}</span>${bar}<span class="hi">${deg(P.tmax)}</span></span>${P.feels_lift != null ? `<small class="fl">feels ${deg(P.feels_lift)}</small>` : ""}</div>
    </button>${open ? detailHTML(d) : ""}`;
  }).join("");

  // Headlines: best bet in the next 7 days, and any storm potential
  const [best, second] = bestDays();
  let h = best ? `<span class="line best">${ring(best.rating.score, true)}<span><small>Best bet · next 7 days</small><b>${dayName(best)}</b> ${dateShort(best.date)}${second ? `<small class="nb2">Next best: ${nextBest(best, second)}</small>` : ""}</span></span>` : "";
  const storms = ((S && S.storms) || []).filter((st) => days.length && st.start <= days[days.length - 1].date && st.end >= days[0].date);
  for (const st of storms) {
    const open = stormOpen === st.start;
    h += `<button type="button" class="line storm" data-st="${st.start}" aria-expanded="${open}"><span class="sicon">${useIcon("i-flake")}</span><span class="txt"><small>Storm potential</small><b>${dateSpan(st.start, st.end)}</b>${Math.round(st.p15 * 100)}% chance of ${S.storm_cm}+ cm, ~${r0(st.med)} cm</span><svg class="chev" aria-hidden="true"><use href="#i-next"/></svg></button>`;
  }
  const openSt = storms.find((st) => st.start === stormOpen);
  if (openSt) {
    try { h += stormDetail(openSt, S, days); } catch (e) { console.error("storm detail failed", e); }
  }
  $("#best").innerHTML = h;
  $("#best").querySelectorAll(".storm").forEach((b) => b.addEventListener("click", () => {
    stormOpen = stormOpen === b.dataset.st ? null : b.dataset.st;
    renderDays();
  }));

  wrap.querySelectorAll(".drow").forEach((b) => b.addEventListener("click", () => {
    const top = b.getBoundingClientRect().top;
    state.day = state.day === b.dataset.d ? null : b.dataset.d;
    renderDays();
    // The day above may have closed: keep the tapped row under the finger, and the focus on it
    const row = wrap.querySelector(`.drow[data-d="${b.dataset.d}"]`);
    row.focus({ preventScroll: true });
    window.scrollBy({ top: row.getBoundingClientRect().top - top, behavior: "instant" });
  }));
}

// ---------------------------------------------------------------- storm breakdown
let stormOpen = null;   // start date of the storm whose breakdown is open
const addDays = (d, n) => { const t = new Date(`${d}T12:00:00Z`); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10); };
// "Fri afternoon", "Fri night" (small hours count as the night before)
function partOfDay(ts) {
  const h = hourOf(ts), d = ts.slice(0, 10);
  if (h < 5) return `${dayShort(addDays(d, -1))} night`;
  return `${dayShort(d)} ${h < 11 ? "morning" : h < 17 ? "afternoon" : h < 21 ? "evening" : "night"}`;
}
function stormTiming(st) {
  // From the best-estimate running total (the Snow forecast chart): when 10% and 90% of
  // the storm's snow has fallen, and the snowiest 6 hours.
  const P = F.plume, T = F.times;
  if (!P || !P.blend) return null;
  const lo = `${addDays(st.start, -1)}T12:00`, hi = `${addDays(st.end, 1)}T12:00`;
  const steps = [];
  for (let k = 1; k < P.blend.length; k++) {
    const ts = T[P.start_index + k * P.step_h];
    if (!ts || ts <= lo || ts > hi) continue;
    steps.push({ ts, tsStart: T[P.start_index + (k - 1) * P.step_h], inc: Math.max(0, (P.blend[k] ?? 0) - (P.blend[k - 1] ?? 0)) });
  }
  const total = steps.reduce((a, x) => a + x.inc, 0);
  if (total < 1) return null;
  let cum = 0, start = null, end = null;
  for (const x of steps) {
    cum += x.inc;
    if (!start && cum >= 0.1 * total) start = x.tsStart;
    if (!end && cum >= 0.9 * total) end = x.ts;
  }
  let peak = null, pv = -1;
  for (let k = 0; k + 1 < steps.length; k++) {
    const v = steps[k].inc + steps[k + 1].inc;
    if (v > pv) { pv = v; peak = steps[k].tsStart; }
  }
  return { start, end, peak };
}
function stormDetail(st, S, days) {
  const win = days.filter((d) => d.date >= addDays(st.start, -1) && d.date <= addDays(st.end, 1));
  const core = win.filter((d) => d.date >= st.start && d.date <= st.end);
  const pts = core.map((d) => d.points[ELEV]);
  const sm = core.map((d) => d.points.summit || {});
  const lead = (core[0] || {}).lead ?? 7;
  const conf = lead <= 2 ? "High" : lead <= 5 ? "Medium" : "Low";
  const confTxt = { High: "High: details should hold", Medium: "Medium: amounts may shift", Low: "Low: timing and amounts will shift" }[conf];

  const tm = stormTiming(st);
  const timing = tm ? `<div class="sd-row"><span>Timing</span><b>${partOfDay(tm.start)} to ${partOfDay(tm.end)} · heaviest ${partOfDay(tm.peak)}</b></div>` : "";

  const maxP90 = Math.max(1, ...win.map((d) => (d.points[ELEV].snow || {}).p90 || 0));
  const rows = win.map((d) => {
    const sn = d.points[ELEV].snow || {};
    const inStorm = d.date >= st.start && d.date <= st.end;
    return `<div class="sd-day${inStorm ? "" : " edge"}"><span class="sd-dn">${dayShort(d.date)} <small>${dateShort(d.date)}</small></span>
      <span class="sd-bar"><i class="rng" style="left:${(100 * (sn.p10 || 0) / maxP90).toFixed(1)}%;width:${(100 * Math.max(0, (sn.p90 || 0) - (sn.p10 || 0)) / maxP90).toFixed(1)}%"></i><i class="mid" style="left:${(100 * (sn.p50 || 0) / maxP90).toFixed(1)}%"></i></span>
      <span class="sd-amt"><b>${r0(sn.p50)}</b> cm <small>${r0(sn.p10)}–${r0(sn.p90)}</small></span></div>`;
  }).join("");

  const tmin = Math.min(...pts.map((p) => p.tmin ?? 99)), tmax = Math.max(...pts.map((p) => p.tmax ?? -99));
  const fzl = Math.max(...pts.map((p) => p.fzl_max ?? 0));
  const rain = pts.reduce((a, p) => a + ((p.snow || {}).rain_mm || 0), 0);
  const wind = Math.max(...sm.map((p) => Math.max(p.gust_max || 0, 0.8 * (p.ridge_max || 0))));
  const vil = F.resort.points.find((p) => p.key === ELEV || p.short === "Village") || { elev: 2160 };
  const snowLine = rain >= 1 || fzl > vil.elev
    ? `freezing level up to ${Math.round(fzl / 100) * 100} m: rain possible at the Village`
    : `freezing level below ${Math.ceil(Math.max(fzl, 100) / 100) * 100} m: all snow`;
  const windTxt = wind >= 50 ? `windy up top (to ~${Math.round(wind)} km/h): new snow will be wind-affected`
    : wind >= 30 ? `breezy up top (to ~${Math.round(wind)} km/h)` : `light wind up top`;

  return `<div class="storm-detail">
    <div class="sd-stats">
      <div><b>${Math.round(st.p15 * 100)}%</b><small>chance of ${S.storm_cm}+ cm</small></div>
      <div><b>${Math.round(st.p30 * 100)}%</b><small>chance of ${S.big_storm_cm}+ cm</small></div>
      <div><b>~${r0(st.med)}</b><small>cm most likely, up to ~${r0(st.p90)}</small></div>
    </div>
    ${timing}
    <div class="sd-days"><div class="sd-h">Snow per day <small>most likely · range</small></div>${rows}</div>
    <div class="sd-row"><span>Conditions</span><b>Village ${deg(tmin)} to ${deg(tmax)} · ${snowLine} · ${windTxt}</b></div>
    <div class="sd-row"><span>Models</span><b>${st.det_yes} of ${st.det_n} main models show ${S.storm_cm}+ cm</b></div>
    <div class="sd-row"><span>Confidence</span><b>${confTxt}</b></div>
  </div>`;
}

const PAD_L = 36;   // shared left padding so both snow charts line up
const DAYS = 7;

function renderSnowTotals() {
  const P = F.plume;
  const k7 = Math.min(P.blend.length - 1, (DAYS * 24) / P.step_h);
  const k14 = Math.min(P.blend.length - 1, (14 * 24) / P.step_h);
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
    values: vals, labels, color: "var(--snow)", height: 170, minMax: 2, forceLabels: true, padL: PAD_L,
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
  series.push({ values: best, color: "var(--snow)", width: 2.5, name: "Best estimate", endLabel: true });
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
  $("#plume-legend").innerHTML = `<span><i style="background:var(--snow)"></i>Best estimate</span><span><i class="box" style="background:var(--band)"></i>Likely range</span><span><i style="background:var(--muted-line)"></i>Each model</span>`;
}

function renderTemp(el) {
  // Village temperature, next 7 days, hourly
  const T = F.times, H = F.hourly[ELEV];
  const i0 = F.now_index, i1 = Math.min(T.length, i0 + 7 * 24 + 1);
  const ts = T.slice(i0, i1);
  const vals = H.temp.slice(i0, i1);
  const feels = (H.feels || []).slice(i0, i1);
  const wind = (H.wind_est || H.wind).slice(i0, i1);
  const series = [{ values: vals, color: "var(--temp)", name: "Temperature" }];
  if (feels.length) series.push({ values: feels, color: "var(--feels)", name: "Feels like" });
  lines(el, {
    t: ts.map(tms), tz: true, hourOf: (i) => hourOf(ts[i]), dayLabel: (i) => dayShort(ts[i]),
    series, refs: [{ y: 0, label: "Freezing" }], height: 200, unit: "°C",
    yFmt: (v) => `${v < 0 ? "−" : ""}${Math.abs(v)}°`,
    tooltip: (i) => `<b>${dayShort(ts[i])} ${fmtHour(hourOf(ts[i]))}</b>` +
      `<div class="row"><span class="sw" style="background:var(--temp)"></span>Temperature <b>${deg(vals[i])}</b></div>` +
      (feels.length ? `<div class="row"><span class="sw" style="background:var(--feels)"></span>Feels like <b>${deg(feels[i])}</b></div><div>Wind ~${r0(wind[i])} km/h</div>` : ""),
  });
  const leg = document.createElement("div");
  leg.className = "legend";
  leg.innerHTML = series.map((x) => `<span><i style="background:${x.color}"></i>${x.name}</span>`).join("");
  el.appendChild(leg);
}

function hourlyAxis() {
  const T = F.times;
  return { t: T.map(tms), hourOf: (i) => hourOf(T[i]), dayLabel: (i) => dayShort(T[i]), tz: true, nowIndex: F.now_index };
}

function renderFzl() {
  const T = F.times, H = F.hourly[ELEV];
  lines($("#chart-fzl"), {
    ...hourlyAxis(), height: 190, yMin: 0, unit: "m", nowLabels: true,
    series: [{ values: H.fzl, color: "var(--temp)", name: "Freezing level", area: true }],
    refs: F.resort.points.map((p) => ({ y: p.elev, label: `${p.short} ${p.elev} m` })),
    yFmt: (v) => (v >= 1000 ? `${(v / 1000).toFixed(1)}k` : `${v}`),
    tooltip: (i) => `<b>${dayShort(T[i])} ${fmtHour(hourOf(T[i]))}</b><br>Freezing level <b>${r0(H.fzl[i])} m</b>`,
  });
}

// What the summit wind feels like (gusts), on the chart's own grid lines
const WIND_REFS = [{ y: 40, label: "Breezy" }, { y: 55, label: "Windy" }, { y: 70, label: "Strong" }];
function renderWind(el) {
  // Summit wind, next 7 days (same window as the temperature chart).
  // Models smooth the peaks, so their near-ground wind up top runs light. Use the same
  // exposed-terrain estimates as the day scores: wind = max(10 m wind, 0.6 × ridge-top
  // wind), gusts = max(model gust, 0.8 × ridge-top wind).
  const T = F.times, S = F.hourly.summit;
  const i0 = F.now_index, i1 = Math.min(T.length, i0 + 7 * 24 + 1);
  const ts = T.slice(i0, i1);
  const w700 = (S.w700 || []).slice(i0, i1);
  const wind = (S.wind_est || S.wind).slice(i0, i1);
  const gust = S.gust.slice(i0, i1).map((g, k) => {
    const r = w700[k] != null ? 0.8 * w700[k] : null;
    return g == null ? r : r == null ? g : Math.max(g, r);
  });
  const windS = { values: wind, color: "var(--gust)", name: "Wind", area: true };
  const gustS = { values: gust, color: "var(--ridge)", name: "Gusts", width: 1.5 };
  lines(el, {
    t: ts.map(tms), tz: true, hourOf: (i) => hourOf(ts[i]), dayLabel: (i) => dayShort(ts[i]),
    height: 200, yMin: 0, yMax: 90, unit: "km/h", refGutter: 46,
    series: [gustS, windS], refs: WIND_REFS,
    tooltip: (i) => `<b>${dayShort(ts[i])} ${fmtHour(hourOf(ts[i]))}</b><br>Wind <b>${r0(wind[i])} km/h</b><br>Gusts ${r0(gust[i])} km/h`,
  });
  const leg = document.createElement("div");
  leg.className = "legend";
  leg.innerHTML = [windS, gustS].map((x) => `<span><i style="background:${x.color}"></i>${x.name}</span>`).join("");
  el.appendChild(leg);
}

// Cloud cover at the Village, next 7 days (flat light)
const CLOUD_REFS = [{ y: 60, label: "Cloudy" }, { y: 85, label: "Overcast" }];
function renderCloud(el) {
  const T = F.times, H = F.hourly[ELEV];
  const i0 = F.now_index, i1 = Math.min(T.length, i0 + 7 * 24 + 1);
  const ts = T.slice(i0, i1), cloud = H.cloud.slice(i0, i1);
  lines(el, {
    t: ts.map(tms), tz: true, hourOf: (i) => hourOf(ts[i]), dayLabel: (i) => dayShort(ts[i]),
    height: 200, yMin: 0, yMax: 100, unit: "%", refGutter: 58,
    series: [{ values: cloud, color: "var(--ridge)", name: "Cloud cover", area: true }], refs: CLOUD_REFS,
    tooltip: (i) => `<b>${dayShort(ts[i])} ${fmtHour(hourOf(ts[i]))}</b><br>Cloud cover <b>${r0(cloud[i])}%</b>`,
  });
}

// One card, three charts: temperature at the Village, wind at the summit, cloud cover
const TW = {
  temp: ["i-therm", "Temperature", renderTemp],
  wind: ["i-wind", "Summit wind", renderWind],
  cloud: ["i-cloud", "Cloud cover", renderCloud],
};
let twMode = (() => { try { const m = localStorage.getItem("tw"); return m in TW ? m : "temp"; } catch { return "temp"; } })();
function renderTW() {
  const [icon, title, draw] = TW[twMode];
  $("#tw-title").innerHTML = `<svg class="hi" aria-hidden="true"><use href="#${icon}"/></svg>${title}`;
  for (const b of document.querySelectorAll("#tw-card [data-tw]")) b.setAttribute("aria-selected", String(b.dataset.tw === twMode));
  const el = $("#chart-tw");
  el.innerHTML = "";
  draw(el);
}
// "Ski score" explainer: a small button beside "Next 14 days" opens a short key
function setupScoreInfo() {
  const btn = $("#score-info-btn"), box = $("#score-info");
  if (!btn || !box) return;
  btn.addEventListener("click", () => {
    const open = box.hidden;
    if (open && !box.innerHTML) {
      const W = (F && F.days.find((d) => d.rating) || {}).rating?.weights || { fresh: 30, wind: 20, vis: 20, temp: 15, surface: 15 };
      const tiers = [[92, "Epic", "88+"], [82, "Great", "78+"], [70, "Good", "62+"], [52, "Fair", "45+"], [35, "Poor", ""]];
      box.innerHTML = `<p>How good a day is likely to be for skiing, out of 100.</p>
        <div class="si-tiers">${tiers.map(([v, n, r]) => `<span>${ring(v)}<b>${n}</b>${r ? ` ${r}` : ""}</span>`).join("")}</div>
        <p class="si-parts">Fresh snow ${W.fresh} · Wind ${W.wind} · Visibility ${W.vis} · Temperature ${W.temp} · Surface ${W.surface}</p>
        <p class="si-tip spoil">${useSpoil("i-wind", "Windy")} ${useSpoil("i-flat", "Flat light")} mark what could spoil a day. The dots beside the date show how sure the snow amount is. Tap a day for its breakdown.</p>
        <p class="si-parts">Wind that may stop lifts, whiteouts, rain and deep cold hold a day's score down. From day ${RANGE_LEAD} you see a likely range, not one score.</p>`;
    }
    box.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
  });
}

function setupTW() {
  document.querySelector("#tw-card .tog")?.addEventListener("click", (e) => {
    const b = e.target.closest("[data-tw]");
    if (!b || b.dataset.tw === twMode) return;
    twMode = b.dataset.tw;
    try { localStorage.setItem("tw", twMode); } catch {}
    renderTW();
  });
}

// ---------------------------------------------------------------- what's open
const LEVEL = { "Easiest": ["green", "Easiest"], "More Difficult": ["blue", "More difficult"], "Most Difficult": ["black", "Most difficult"], "Experts Only": ["dbl", "Experts only"] };
const LEVEL_ORDER = ["Easiest", "More Difficult", "Most Difficult", "Experts Only"];
const statusChip = (st) => {
  const k = (st || "").toLowerCase();
  return `<span class="st ${esc(k)}"><span class="dot"></span>${esc(st || "–")}</span>`;
};
function shortLift(n) {
  return n.replace(/ (Luxury )?(Express |Fixed Grip )?(Quad|Six Pack|Conveyor)$/i, (m) => (/Conveyor/i.test(m) ? " (carpet)" : ""));
}
function stampFor(iso) {
  if (!iso) return "";
  const today = nowL().slice(0, 10);
  const when = iso.slice(0, 10) === today ? "" : `${dayShort(iso)} `;
  const hh = hourOf(iso), mm = iso.slice(14, 16);
  return `${when}${hh % 12 || 12}:${mm} ${hh < 12 ? "am" : "pm"}`;
}

// ---------------------------------------------------------------- webcam readings (Claude)
const SKY_TXT = { sunny: "Sunny", partly_cloudy: "Partly cloudy", overcast: "Overcast, good contrast", flat_light: "Flat light", fog: "In the fog", dark: "Dark", unknown: "Can't tell" };
const SNOWING_TXT = { light: "light snow", moderate: "snowing", heavy: "heavy snow" };
const PEAKS_TXT = { clear: "distant peaks clear", partly_hidden: "distant peaks partly hidden", hidden: "distant peaks hidden" };
const LEVEL_TXT = { none: "No line", short: "Short", moderate: "Moderate", long: "Long", very_long: "Very long", unknown: "Can't tell" };
const LIFT_NAME = { goats_eye: "Goat's Eye", strawberry: "Strawberry", standish: "Standish", jackrabbit: "Jackrabbit / Wolverine area", village: "Village" };
const CROWD_TXT = { quiet: "Quiet", moderate: "Moderate", busy: "Busy", very_busy: "Very busy" };
const CROWD_N = { quiet: 0, moderate: 2, busy: 3, very_busy: 4 };
const ageMin = (utc) => (utc ? (Date.now() - Date.parse(utc)) / 60000 : Infinity);
// Temperatures shown with Sunshine's webcams (on-mountain sensors), from obs.json
function camTemps() {
  const T = (OBS && OBS.cam_temps) || [];
  if (!T.length || !F) return null;
  // local time -> age in minutes, using the forecast's own local/UTC offset
  const off = Date.parse(`${F.generated_local}:00Z`) - Date.parse(F.generated_utc);
  const age = (t) => (Date.now() - (Date.parse(`${t}:00Z`) - off)) / 60000;
  const fresh = T.filter((x) => age(x.time) <= 150 && x.elev_m < 3000);   // Assiniboine view's 3,618 m is the peak, not the sensor
  const pick = (ok) => fresh.filter(ok).sort((a, b) => b.elev_m - a.elev_m)[0];
  return { village: pick((x) => x.elev_m <= 2150), top: pick((x) => x.elev_m >= 2300), byId: Object.fromEntries(fresh.map((x) => [x.id, x])) };
}
const tdeg = (v) => (v == null ? "–" : `${v < 0 ? "−" : ""}${Math.abs(Math.round(v))}°`);

function renderNow() {
  const L = CAMOBS && CAMOBS.latest;
  const items = [];
  const fresh = (x, maxMin) => x && ageMin(x.at_utc) <= maxMin;
  if (fresh(L && L.board, 200)) {
    const b = L.board;
    // When the board was last cleared: seen on the camera, or Sunshine's daily 3 pm schedule
    const c = b.cleared || {};
    const rd = b.at.slice(0, 10);
    const cdate = c.date || (+b.at.slice(11, 13) >= 15 ? rd : (() => { const t = new Date(`${rd}T12:00:00Z`); t.setUTCDate(t.getUTCDate() - 1); return t.toISOString().slice(0, 10); })());
    const seen = c.how === "camera";
    const hr = c.time ? +c.time.slice(0, 2) : 15;
    const clearTxt = (seen ? `cleared by ${dayShort(cdate)} ${fmtHour(hr)} · seen on camera` : `cleared ${dayShort(cdate)} 3 pm · daily schedule`)
      + ((c.skipped || []).length ? ` (not cleared ${[...c.skipped].sort().map(dayShort).join(", ")})` : "");
    const OBS = { frost: "frost on the lens", snow_on_lens: "snow on the lens", glare: "glare", dark: "too dark", camera_down: "Sunshine's camera is down" };
    const val = b.readable && b.cm != null ? `~${Math.round(b.cm)} cm` : b.obstruction === "camera_down" ? "Camera down" : "Can't read";
    const sub = [b.readable && b.cm != null && (b.sticks_agree === false || b.confidence === "low") ? "uncertain" : "",
      !b.readable && OBS[b.obstruction] ? OBS[b.obstruction] : "", stampFor(b.at)].filter(Boolean).join(" · ");
    items.push(`<div class="now-item"><small>Storm Board</small><b>${val}</b><span>since ${clearTxt}<br>read ${esc(sub)}</span></div>`);
  }
  // Right now: measured temperatures + the camera's sky (daytime) + forecast feels-like / wind
  {
    const ct = camTemps();
    const i = F ? F.now_index : null;
    const feels = F && F.hourly[ELEV].feels ? F.hourly[ELEV].feels[i] : null;
    const S = F && F.hourly.summit, w = S ? Math.max(S.gust[i] || 0, 0.8 * (S.w700[i] || 0)) : null;
    const sky = fresh(L && L.sky, 90) && L.sky.village && L.sky.village.shown && L.sky.village.sky !== "dark" ? L.sky : null;
    const v = sky ? sky.village : {};
    const tV = ct && ct.village ? ct.village.temp_c : F ? F.hourly[ELEV].temp[i] : null;
    const temps = ct && ct.village
      ? `${tdeg(ct.village.temp_c)} Village${ct.top ? ` · ${tdeg(ct.top.temp_c)} up top` : ""}`
      : `${tdeg(tV)} Village (forecast)`;
    const head = sky ? SKY_TXT[v.sky] || tdeg(tV) : tdeg(tV);
    const extra = [sky ? temps : `at the Village${ct && ct.village ? "" : " (forecast)"}${ct && ct.top ? ` · ${tdeg(ct.top.temp_c)} up top` : ""}`,
      feels != null ? `feels ${tdeg(feels)}` : "",
      w != null ? `wind up top ~${Math.round(w)} km/h` : "",
      sky && SNOWING_TXT[v.snowing] ? SNOWING_TXT[v.snowing] : "",
      sky && sky.assiniboine && sky.assiniboine.shown && PEAKS_TXT[sky.assiniboine.distant_peaks] ? PEAKS_TXT[sky.assiniboine.distant_peaks] : ""].filter(Boolean);
    if (F) items.push(`<div class="now-item"><small>Right now${ct && ct.village ? ` · ${stampFor(ct.village.time)}` : ""}</small><b>${esc(head)}</b><span>${extra.map(esc).join(" · ")}</span></div>`);
  }
  if (fresh(L && L.lines, 45)) {
    const lifts = L.lines.lifts || {};
    const rows = ["village", "goats_eye", "strawberry", "standish", "jackrabbit"].filter((k) => lifts[k]).map((k) => {
      const x = lifts[k];
      if (!x.running) return `<span class="ln off"><b>${LIFT_NAME[k]}</b> Not running</span>`;
      if (!x.visible || x.level === "unknown" || x.crowd === "unknown") return `<span class="ln off"><b>${LIFT_NAME[k]}</b> Can't see</span>`;
      if (k === "village") return `<span class="ln lv${CROWD_N[x.crowd] ?? 0}"><b>${LIFT_NAME[k]}</b> ${CROWD_TXT[x.crowd] || ""}${x.people_in_view ? ` · ~${x.people_in_view} people` : ""}</span>`;
      if (k === "jackrabbit") return `<span class="ln lv${CROWD_N[x.crowd] ?? 0}"><b>${LIFT_NAME[k]}</b> ${CROWD_TXT[x.crowd] || ""}${x.skiers_in_view ? ` · ~${x.skiers_in_view} skiers` : ""}</span>`;
      return `<span class="ln lv${LEVEL_N[x.level] ?? 0}"><b>${LIFT_NAME[k]}</b> ${LEVEL_TXT[x.level] || ""}</span>`;
    }).join("");
    if (rows) items.push(`<div class="now-item wide"><small>Lift lines · ${stampFor(L.lines.at)}</small><div class="lns">${rows}</div></div>`);
  }
  // Readings stopped: say so instead of quietly showing nothing
  const S = (CAMOBS && CAMOBS.status) || {};
  const okT = Math.max(...["last_ok_hourly", "last_ok_lines"].map((k) => (S[k] ? Date.parse(S[k]) : 0)));
  const errs = ["last_error_hourly", "last_error_lines"].map((k) => S[k]).filter((e) => e && Date.parse(e.at_utc) > okT);
  if (!items.length && errs.length && okT) {
    const d = new Date(okT);
    items.push(`<div class="now-item wide"><small>Webcam readings</small><b>Paused</b><span>No readings since ${dayShort(d.toISOString())} ${fmtHour(d.getHours())}</span></div>`);
  }
  $("#now-card").hidden = !items.length;
  $("#now-grid").innerHTML = items.join("");
}
const LEVEL_N = { none: 0, short: 1, moderate: 2, long: 3, very_long: 4 };
function renderCrowds() {
  const C = CAMOBS && CAMOBS.crowds;
  if (!C || !CAMOBS.latest || (!CAMOBS.latest.lines && !C.n_days)) { $("#crowds-card").hidden = true; return; }
  $("#crowds-card").hidden = false;
  if (C.n_days < 5) {
    $("#crowds").innerHTML = `<p class="note">Collecting lift-line readings: ${C.n_days} full day${C.n_days === 1 ? "" : "s"} so far. Busiest and quietest days and times appear after about a week.</p>`;
    return;
  }
  // Bars from ordered [label, value] pairs; values printed (hover titles don't work on phones)
  const bars = (pairs, fmt = (v) => v) => {
    const max = Math.max(1, ...pairs.map(([, v]) => v));
    return `<div class="cbars">${pairs.map(([k, v]) => `<div class="cb"><em>${fmt(v)}</em><i style="height:${Math.max(3, Math.round((48 * v) / max))}px"></i><span>${k}</span></div>`).join("")}</div>`;
  };
  let h = "";
  // Best times to ski: half hours usually quietest / busiest (overall busyness 1-10)
  const bt = Object.entries(C.busyness_by_time || {});
  if (bt.length >= 6) {
    const fmtSlot = (k) => { const hh = +k.slice(0, 2), mm = k.slice(3); return `${hh > 12 ? hh - 12 : hh}${mm === "30" ? ":30" : ""}`; };
    const lo = Math.min(...bt.map(([, v]) => v)), hi = Math.max(...bt.map(([, v]) => v));
    const runs = (ok) => {   // group consecutive half hours into "9:30–10:30"
      const out = []; let cur = null;
      for (const [k, v] of bt) {
        if (ok(v)) { if (cur && cur.next === k) { cur.end = k; } else { cur = { start: k, end: k }; out.push(cur); } const [hh, mm] = k.split(":").map(Number); cur.next = `${String(mm === 30 ? hh + 1 : hh).padStart(2, "0")}:${mm === 30 ? "00" : "30"}`; }
      }
      return out.map((r) => `${fmtSlot(r.start)}–${fmtSlot(r.next)}`).join(", ");
    };
    const span = hi - lo;
    if (span >= 1) h += `<div class="c-h">Best times to ski</div><p class="c-days"><b>Usually quietest:</b> ${runs((v) => v <= lo + 0.3 * span)}<br><b>Usually busiest:</b> ${runs((v) => v >= hi - 0.25 * span)}</p>`;
  }
  const wk = Object.entries(C.by_weekday || {});
  if (wk.length >= 3) h += `<div class="c-h">Busyness by day of week <small>100 = a normal day · holidays left out</small></div>${bars(wk)}`;
  for (const [lift, slots] of Object.entries(C.by_time || {})) {
    const byHour = new Map();
    for (const [slot, v] of Object.entries(slots).sort()) {
      const hr = +slot.slice(0, 2);
      byHour.set(hr, [...(byHour.get(hr) || []), v]);
    }
    const pairs = [...byHour.entries()].sort((a, b) => a[0] - b[0])
      .map(([hr, vs]) => [hr === 12 ? "12p" : hr > 12 ? `${hr - 12}p` : `${hr}a`, Math.round(vs.reduce((a, b) => a + b, 0) / vs.length)]);
    const top = Object.entries(slots).sort((a, b) => b[1] - a[1])[0];
    h += `<div class="c-h">${LIFT_NAME[lift] || esc(lift)} through the day <small>${lift === "jackrabbit" ? "skiers in view" : lift === "village" ? "people in view" : "people in line"}${top ? ` · busiest around ${fmtHour(+top[0].slice(0, 2))}` : ""}</small></div>${bars(pairs)}`;
  }
  const d = (x) => `${x.dow} ${dateShort(x.date)}${x.type === "holiday" ? " (holiday)" : ""}`;
  const nTop = Math.min(3, Math.floor(C.n_days / 2));   // never the same day on both lists
  if (nTop && (C.busiest_days || []).length) h += `<p class="c-days"><b>Busiest:</b> ${C.busiest_days.slice(0, nTop).map(d).join(", ")}<br><b>Quietest:</b> ${C.quietest_days.slice(0, nTop).map(d).join(", ")}</p>`;
  $("#crowds").innerHTML = h;
}

// When the grooming report changed: Sunshine gives no time, so it's the window between the
// last check that had the old list and the first that had the new one.
function groomedWhen(g) {
  if (!g || !g.at) return "";
  return g.after ? `Grooming report posted ${stampFor(g.at)}` : `Grooming list unchanged since ${stampFor(g.at)}`;
}

function renderOpen() {
  const L = LIFTS;
  if (!L) { $("#open-tiles").innerHTML = `<p class="note">Lift status not available yet.</p>`; return; }
  const S = L.summary, now = nowL(), day = now.slice(0, 10), hm = now.slice(11, 16);
  const wasOpen = new Set([...document.querySelectorAll("#run-areas details[open]")].map((d) => d.dataset.a));
  // Overnight Sunshine's page still says "Open" for the day before
  const shut = hm < "09:00" || hm >= "16:30";
  const note = hm < "09:00" ? "Lifts aren’t running yet. This is the last list from yesterday; today’s is usually out by about 9 am."
    : L.checked_local < `${day}T09:00` ? `Not updated since ${stampFor(L.checked_local)}.`
    : shut ? "Lifts have closed for the day. This is today’s list." : "";
  $("#lifts-note").textContent = note; $("#lifts-note").hidden = !note;
  $("#tab-open").classList.toggle("shut", shut);
  $("#lifts-time").textContent = `Sunshine · checked ${stampFor(L.checked_local)}`;
  const tile = (lbl, a, b) => `<div class="tile"><div class="lbl">${lbl}</div><div class="val">${a}${b != null ? `<span class="of"> / ${b}</span>` : ""}</div>${b ? `<span class="tbar" aria-hidden="true"><i style="width:${Math.round((a / b) * 100)}%"></i></span>` : ""}</div>`;
  $("#open-tiles").innerHTML = tile("Lifts", S.lifts_open, S.lifts_total) + tile("Runs", S.trails_open, S.trails_total) + tile("Groomed", S.groomed, null);
  const gt = $("#groom-time");
  if (gt) { gt.textContent = groomedWhen(L.groomed_seen); gt.hidden = !gt.textContent; }

  const lifts = [...L.lifts].sort((a, b) => (a.status === "Open" ? 0 : 1) - (b.status === "Open" ? 0 : 1) || a.name.localeCompare(b.name));
  $("#lift-list").innerHTML = lifts.map((x) => `<div class="orow ${esc((x.status || "").toLowerCase())}">
      <div class="nm">${esc(shortLift(x.name))}</div><div class="hrs">${esc(x.hours)}</div>${statusChip(x.status)}</div>`).join("");

  $("#run-areas").innerHTML = L.areas.map((a, k) => {
    const open = a.trails.filter((t) => t.status === "Open");
    const closed = a.trails.filter((t) => t.status !== "Open");
    const byLevel = (x, y) => LEVEL_ORDER.indexOf(x.level) - LEVEL_ORDER.indexOf(y.level) || x.name.localeCompare(y.name);
    const row = (t) => {
      const [cls, lbl] = LEVEL[t.level] || ["", t.level || ""];
      return `<div class="run ${t.status === "Open" ? "" : "closed"}"><span class="lvl ${cls}" title="${lbl}" aria-label="${lbl}"></span>
        <span>${esc(t.name)}</span><span class="grm">${t.groomed ? "Groomed" : ""}</span>${t.status === "Open" ? "<span></span>" : statusChip(t.status)}</div>`;
    };
    return `<details class="area"${wasOpen.has(a.name) ? " open" : ""} data-a="${esc(a.name)}"><summary><span>${esc(a.name)}</span><span class="cnt">${open.length} of ${a.trails.length} open</span><span class="abar" aria-hidden="true"><i style="width:${a.trails.length ? Math.round((open.length / a.trails.length) * 100) : 0}%"></i></span></summary>
      ${open.sort(byLevel).map(row).join("")}
      ${closed.length ? `<button class="toggle-closed" data-k="${k}">Show ${closed.length} closed</button><div class="closed-list" id="closed-${k}" hidden>${closed.sort(byLevel).map(row).join("")}</div>` : ""}
    </details>`;
  }).join("");
  $("#run-areas").querySelectorAll(".toggle-closed").forEach((b) => b.addEventListener("click", () => {
    const el = document.getElementById(`closed-${b.dataset.k}`);
    el.hidden = !el.hidden;
    b.textContent = el.hidden ? `Show ${el.children.length} closed` : "Hide closed";
  }));
}

// ---------------------------------------------------------------- map (own radar + forecast)
let mapMod = null;
async function openMapTab() {
  if (!mapMod) mapMod = await import("./map.js?v=__V__");
  const p = (F && F.resort.points.find((x) => x.key === ELEV)) || { lat: 51.0793, lon: -115.7818 };
  mapMod.openMap({ lat: p.lat, lon: p.lon });
}

// ---------------------------------------------------------------- summary (AI)
function esc(x) { return String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
// Weather-event tiles: line icon on a tint of the matching series colour
const WX_ICON = {
  storm: ["i-flake", "var(--snow)"], snow: ["i-flake", "var(--snow)"], cold: ["i-therm", "var(--feels)"],
  wind: ["i-wind", "var(--accent)"], warm: ["i-therm", "var(--temp)"], clear: ["i-sun", "var(--sun)"], flat_light: ["i-flat", "var(--text-secondary)"],
};
const wxTile = (k) => { const [id, c] = WX_ICON[k] || ["i-list", "var(--text-secondary)"]; return `<div class="ic" style="--k:${c}" aria-hidden="true">${useIcon(id)}</div>`; };
function dateSpan(a, b) {
  const ok = (x) => /^\d{4}-\d{2}-\d{2}/.test(x || "");
  if (!ok(a)) return esc(a);
  if (!ok(b) || b === a) return `${dayShort(a)} ${dateShort(a)}`;
  return `${dayShort(a)}–${dayShort(b)}, ${dateShort(a)}–${a.slice(0, 7) === b.slice(0, 7) ? ymd(b)[2] : dateShort(b)}`;
}
// Environment Canada alerts for Sunshine / Banff, at the top of the Summary page.
// Warnings get their risk colour (yellow/orange/red); watches, advisories and statements are amber.
function renderAlerts() {
  const box = $("#wx-alerts");
  const list = ((ALERTS && ALERTS.alerts) || []).filter((a) => !a.ends_local || a.ends_local.slice(0, 16) > nowL().slice(0, 16));
  box.hidden = !list.length;
  const key = JSON.stringify(list);
  if (key === box.dataset.key) return;   // unchanged: leave any opened details open
  box.dataset.key = key;
  if (!list.length) { box.innerHTML = ""; return; }
  const boiler = /^(Please continue to monitor|To report severe weather|###)/i;
  box.innerHTML = list.map((a) => {
    const paras = (a.text || "").split(/\n\s*\n/).map((p) => p.trim()).filter((p) => p && !boiler.test(p));
    const lead = paras.shift() || "";
    const tone = a.type === "warning" ? (a.colour === "red" ? "red" : a.colour === "orange" ? "orange" : "warn") : "watch";
    const when = a.ends_local ? `until ${stampFor(a.ends_local)}` : a.issued_local ? `issued ${stampFor(a.issued_local)}` : "";
    return `<details class="wx-alert ${tone}"><summary>
        <svg class="hi" aria-hidden="true"><use href="#i-alert"/></svg>
        <div><div class="t">${esc(a.name)}${a.type === "warning" && a.colour ? ` <small>${esc(a.colour)}</small>` : ""}</div>
        <div class="l">${esc(lead)}</div>
        <div class="m">Environment Canada${when ? ` · <span class="nb">${esc(when)}</span>` : ""} <span class="more">Details</span></div></div></summary>
      ${paras.map((p) => `<p>${esc(p)}</p>`).join("")}
      <p class="m">${a.issued_local ? `Issued ${esc(stampFor(a.issued_local))} · ` : ""}${esc(a.zone || "")} · <a href="${ALERTS.source}" target="_blank" rel="noopener">Environment Canada forecast for Banff</a></p>
    </details>`;
  }).join("");
}

// The drive from Calgary as 511 Alberta reports it. Hidden once it's too old to mean anything.
function renderRoads() {
  const box = $("#roads"), R = ROADS;
  const ok = R && Date.now() - Date.parse(R.checked_utc) < 4 * 36e5 && (R.line || (R.notices || []).length);
  box.hidden = !ok;
  if (!ok) { box.innerHTML = ""; return; }
  const stop = (R.notices || []).length > 0;
  box.className = `roads${stop ? " stop" : ""}`;
  box.innerHTML = `<svg class="hi" aria-hidden="true"><use href="#${stop ? "i-alert" : "i-car"}"/></svg>
    <div><b class="t">Drive from Calgary</b>
    ${(R.notices || []).map((n) => `<p class="n">${esc(n)}</p>`).join("")}
    ${R.line ? `<p>${esc(R.line)}</p>` : ""}
    ${R.snow ? `<p>${esc(R.snow)}</p>` : ""}
    <p class="m">${R.updated_local ? `Reported ${esc(stampFor(R.updated_local))} · ` : ""}<a href="${esc(R.source)}" target="_blank" rel="noopener">511 Alberta</a></p></div>`;
}

function renderSummary() {
  const fields = ["#ai-conditions", "#ai-ahead", "#ai-best"];
  if (!SUM) {
    $("#ai-headline").textContent = "Summary not available yet.";
    for (const id of fields) $(id).innerHTML = "";
    $("#ai-conditions").textContent = "It's written automatically a few times a day.";
    $("#ai-time").textContent = "";
    $("#ai-wx").innerHTML = "";
    $("#ai-wx-card").hidden = true;
    $("#ai-events-card").hidden = true;
    return;
  }
  $("#ai-headline").textContent = SUM.headline || "";
  $("#ai-time").textContent = SUM.generated_local ? `Updated ${stampFor(SUM.generated_local)}` : "";
  // Bullets (current format) or a paragraph (older summaries); "Mon: …" leads are bolded
  const bullets = (v) => Array.isArray(v)
    ? `<ul class="ai-list">${v.map((b) => { const m = /^([A-Z][a-z]{2,8}(?: \d{1,2})?):\s*(.*)$/.exec(b);
        return `<li>${m ? `<b>${esc(m[1])}</b> ${esc(m[2])}` : esc(b)}</li>`; }).join("")}</ul>`
    : v ? `<p>${esc(v)}</p>` : "";
  // One short paragraph (current format); older summaries fall back to their "today" text
  const old = [].concat(SUM.today || SUM.now || []).join(" ");
  // Write-up: short paragraphs [{lead, text}], or one plain paragraph (older summaries)
  $("#ai-conditions").innerHTML = Array.isArray(SUM.writeup) && SUM.writeup.length
    ? SUM.writeup.map((p) => `<p><b>${esc(p.lead)}<i>.</i></b> ${esc(p.text)}</p>`).join("") : `<p>${esc(SUM.conditions || old)}</p>`;
  $("#ai-ahead").innerHTML = bullets(SUM.ahead);
  // The same best bet as the Forecast tab. The written reason is used while it's still about that day.
  const [b1, b2] = F ? bestDays() : [];
  const fits = b1 && SUM.best_day && SUM.best_day.startsWith(dayShort(b1.date)) && (!SUM.best_date || SUM.best_date === b1.date);
  const bestTxt = !b1 || fits ? SUM.best_day : `${dayShort(b1.date)} ${dateShort(b1.date)}, ${b1.rating.score}: ${b1.rating.reasons.slice(0, 2).join(", ")}.`;
  $("#ai-best").innerHTML = bestTxt ? `<b>Best day</b> ${esc(bestTxt)}${b2 ? `<small>Next best: ${nextBest(b1, b2)}</small>` : ""}` : "";
  $("#ai-wx-card").hidden = !(SUM.ahead || (SUM.weather_events || []).length);
  $("#ai-wx").innerHTML = (SUM.weather_events || []).map((w) => `<div class="wx">${wxTile(w.kind)}
      <div><div class="t">${esc(w.title)}<small>${dateSpan(w.start_date, w.end_date)}</small></div><div class="n">${esc(w.detail)}</div></div></div>`).join("");
  // Every event in the next two weeks. Ones that are over drop off by the clock at Sunshine.
  const day = new Date(Date.now() - 6 * 36e5).toISOString().slice(0, 10);   // Alberta stays on UTC-6
  const ev = (SUM.events || []).filter((e) => (e.end || e.date) >= day);
  $("#ai-events-card").hidden = !ev.length;
  $("#ai-events").innerHTML = ev.map((e) => {
    const ok = /^\d{4}-\d{2}-\d{2}/.test(e.date || ""), many = ok && e.end && e.end > e.date, on = many && e.date < day;
    const [, m, dd] = ok ? ymd(e.date) : [];
    const span = on ? `until ${dayShort(e.end)} ${MON[ymd(e.end)[1] - 1]} ${ymd(e.end)[2]}` : many ? dateSpan(e.date, e.end) : "";
    return `<div class="ev"><div class="d">${on ? `<span class="dw">On</span><span class="dd now">now</span>` : ok ? `<span class="dw">${dayShort(e.date)}</span><span class="dd">${dd}</span><span class="dm">${MON[m - 1]}</span>` : `<span class="dm">${esc(e.date)}</span>`}</div>
      <div><div class="t">${esc(e.title)}</div><div class="n">${[on ? span[0].toUpperCase() + span.slice(1) : span, e.time, e.note].filter(Boolean).map(esc).join(" · ")}</div></div></div>`;
  }).join("");
  const more = ev.length - 6;
  $("#ai-events").classList.toggle("cap", more > 1 && !state.allEvents);
  if (more > 1 && !state.allEvents) {
    $("#ai-events").insertAdjacentHTML("beforeend", `<button type="button" class="toggle-closed">Show ${more} more</button>`);
    $("#ai-events .toggle-closed").addEventListener("click", () => { state.allEvents = true; renderSummary(); });
  }
}

// Today card and ski plan (today.js)
function drawToday() {
  try {
    const note = renderToday(TODAY, SUM, LIFTS, { skyIcon, shortLift, LEVEL });
    $("#ai-since").textContent = note || "";
    $("#ai-since").hidden = !note;
  } catch (e) { console.error("renderToday failed", e); }
}

// ---------------------------------------------------------------- tabs
// ---------------------------------------------------------------- webcams
// Sunshine's own cameras, loaded live from their camera server (it allows other
// sites to load them). Small images in the grid, large ones when tapped.
const CAM_HOST = "https://cameras.skibanff.com/dynamic/";
const CAMS = [
  ["131", "Village & Mountain Lodge"], ["135", "Storm Board"], ["17", "Mount Assiniboine"],
  ["182", "Super Angel & Divide"], ["181", "Standish deck"], ["50", "Divide Terrain Park"], ["6", "Goat's Eye Express"], ["15", "Standish Express"],
  ["16", "Jackrabbit"], ["136", "Strawberry & Standish"], ["10", "Aurora Cam"],
];
const LIVE = [
  ["fiQYxVCs_1I", "Village from Wardens Cabin"], ["o6_BZMJWZKc", "Goat's Eye Base"],
  ["MoqbQfOSTF8", "Standish & Strawberry"], ["JjV6H58JjN0", "Aurora Cam"],
];
const CAM_REFRESH_MS = 300000;
const camUrl = (id, size) => `${CAM_HOST}${id}${size}?t=${Math.floor(Date.now() / 60000)}`;
function camAgo(lm) {
  const d = lm ? new Date(lm) : null;
  if (!d || isNaN(d)) return "";
  const min = Math.round((Date.now() - d) / 60000);
  if (min < 1) return "now";
  if (min < 60) return `${min} min ago`;
  if (min < 24 * 60) return `${Math.round(min / 60)} h ago`;
  return "offline";
}
async function loadCam(img, url, timeEl) {
  try {
    const r = await fetch(url);
    if (!r.ok) throw new Error(r.status);
    const blob = await r.blob();
    const prev = img.dataset.obj;
    img.src = img.dataset.obj = URL.createObjectURL(blob);
    if (prev) setTimeout(() => URL.revokeObjectURL(prev), 1000);
    if (timeEl && img.isConnected) timeEl.textContent = camAgo(r.headers.get("last-modified"));   // not if another camera was opened meanwhile
  } catch (e) {
    img.src = url;   // fall back to a plain image load (no time stamp)
    if (timeEl && img.isConnected) timeEl.textContent = "";
  }
}
let camsBuilt = false, camsAt = 0;
function buildCams() {
  if (camsBuilt || !$("#cams")) return;
  camsBuilt = true;
  $("#cams").innerHTML = CAMS.map(([id, name], k) => `<button type="button" class="cam" data-k="${k}">
      <img alt="${esc(name)} webcam" decoding="async"><span class="cn">${esc(name)}</span><span class="ct"></span></button>`).join("");
  $("#live").innerHTML = `<span class="live-h">Live video</span>` + LIVE.map(([yt, name]) =>
    `<button type="button" class="lv" data-yt="${yt}"><svg aria-hidden="true"><use href="#i-play"/></svg>${esc(name)}</button>`).join("");
  $("#cams").addEventListener("click", (e) => { const b = e.target.closest(".cam"); if (b) openCam(+b.dataset.k); });
  $("#live").addEventListener("click", (e) => { const b = e.target.closest(".lv"); if (b) openLive(b.dataset.yt, b.textContent.trim()); });
  const dlg = $("#cam-dlg");
  $("#cam-dlg-close").addEventListener("click", () => dlg.close());
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });   // tap outside
  dlg.addEventListener("close", () => { $("#cam-dlg-body").innerHTML = ""; });       // stops video
  setInterval(() => { if (!$("#tab-open").hidden && document.visibilityState === "visible") refreshCams(); }, CAM_REFRESH_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && !$("#tab-open").hidden && Date.now() - camsAt > CAM_REFRESH_MS) refreshCams();
  });
}
function refreshCams() {
  camsAt = Date.now();
  document.querySelectorAll("#cams .cam").forEach((b) => {
    const [id] = CAMS[+b.dataset.k];
    loadCam(b.querySelector("img"), camUrl(id, "s"), b.querySelector(".ct")).then(() => {
      const t = (camTemps() || { byId: {} }).byId[id];
      const ct = b.querySelector(".ct");
      if (t && ct) ct.textContent = [ct.textContent, tdeg(t.temp_c)].filter(Boolean).join(" · ");
    });
  });
}
function showCams() {
  buildCams();
  if (Date.now() - camsAt > 30000) refreshCams();
}
function openCam(k) {
  const [id, name] = CAMS[k];
  $("#cam-dlg-title").textContent = name;
  $("#cam-dlg-time").textContent = "";
  $("#cam-dlg-body").innerHTML = `<img alt="${esc(name)} webcam">`;
  loadCam($("#cam-dlg-body img"), camUrl(id, "l"), $("#cam-dlg-time"));
  $("#cam-dlg").showModal();
}
function openLive(yt, name) {
  $("#cam-dlg-title").textContent = name;
  $("#cam-dlg-time").textContent = "Live";
  $("#cam-dlg-body").innerHTML = `<div class="yt"><iframe src="https://www.youtube-nocookie.com/embed/${yt}?autoplay=1&mute=1&rel=0&playsinline=1" title="${esc(name)} live webcam" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen></iframe></div>`;
  $("#cam-dlg").showModal();
}

const TABS = ["summary", "forecast", "open", "radar"];
function showTab(name) {
  if (name === "map") name = "radar";   // old links
  if (name === "lifts" || name === "mountain" || name === "cams") name = "open";
  const t = TABS.includes(name) ? name : "summary";
  document.querySelectorAll("nav.seg button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === t)));
  for (const x of TABS) $(`#tab-${x}`).hidden = t !== x;
  hideTip();
  if (t === "open") { try { showCams(); } catch (e) { console.error("webcams failed", e); } }
  if (t === "radar") openMapTab();
  else if (mapMod) mapMod.pauseMap();
  if (t === "forecast" && F) renderAll();   // charts need a visible container to size
}

function renderAll() {
  hideTip();
  // Each card renders on its own: one failure must not blank the rest of the page.
  const steps = [renderHeader, renderRecent, renderDays, renderSnowTotals,
    () => renderPlume(renderTiming()), renderTW, renderFzl];
  for (const fn of steps) {
    try { fn(); } catch (e) { console.error(`${fn.name || "render"} failed`, e); }
  }
}

// "Today" and "now" by the clock at Sunshine, not by when the file was made
function rebase() {
  const now = nowL();
  for (const d of F.days) d.lead = Math.round((Date.parse(d.date) - Date.parse(now.slice(0, 10))) / 864e5);
  const i = F.times.indexOf(`${now.slice(0, 13)}:00`);
  if (i >= 0) F.now_index = i;
}

async function getJSON(url) {
  const c = new AbortController(), t = setTimeout(() => c.abort(), 15000);
  const r = await fetch(`${url}?t=${Math.floor(Date.now() / 600000)}`, { signal: c.signal });
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  const x = await r.json();
  clearTimeout(t);
  return x;
}

// Auto-update: phones may keep an old copy of the page for a while. On every open,
// ask for the current build id (never cached) and reload once if we're behind.
const BUILD = "__V__";
async function ensureLatest() {
  if (BUILD.startsWith("__")) return; // local dev
  try {
    const r = await fetch(`version.txt?t=${Date.now()}`, { cache: "no-store" });
    const live = (await r.text()).trim();
    if (!r.ok || !/^[0-9a-f]{7,40}$/.test(live)) return;   // an error page, not a build id
    // The page itself can be stale too (an old cached index.html running newer scripts),
    // so compare the build in the page's own script tag as well, and reload with a
    // query string that bypasses the cached page.
    const page = (document.querySelector('script[src*="app.js?v="]')?.getAttribute("src").match(/v=([^&]+)/) || [])[1];
    const key = `reloaded-for-${live}`;
    if (live && (live !== BUILD || (page && page !== live)) && !sessionStorage.getItem(key)) {
      sessionStorage.setItem(key, "1");
      location.replace(`${location.pathname}?v=${live}${location.hash}`);
    }
  } catch (e) { /* offline: keep what we have */ }
}

// ---------------------------------------------------------------- loading and refreshing
const REFRESH_MS = 10 * 60000;
let fetchedAt = 0, busy = false, drawnHour = "";
const attempt = (name, f) => { try { f(); } catch (e) { console.error(`${name} failed`, e); } };
async function refresh(first) {
  if (busy || (first !== true && document.visibilityState !== "visible")) return;
  if (first !== true && Date.now() - fetchedAt < REFRESH_MS) {
    // Nothing to fetch, but the hour or the day may have turned
    if (nowL().slice(0, 13) !== drawnHour) draw(); else if (new Date().getUTCMinutes() % 5 === 0) drawToday();
    return;
  }
  busy = true;
  try {
    const get = (n) => getJSON(`data/${n}.json`).catch(() => null);
    const small = ["summary", "alerts", "today", "roads"].map(get), rest = ["obs", "lifts", "cams"].map(get);
    // The big file: only when there's a newer one (today.json says which forecast it came from)
    const need = async () => {
      const d = await small[2];
      return !F || !d || !d.forecast_local || d.forecast_local !== F.generated_local || Date.now() - Date.parse(F.generated_utc) > 70 * 60000;
    };
    const [f, s, a, t, r] = await Promise.all([first === true ? get("forecast") : need().then((y) => (y ? get("forecast") : null)), ...small]);
    F = f || F; SUM = s || SUM; ALERTS = a || ALERTS; TODAY = t || TODAY; ROADS = r || ROADS;
    if (first === true && !f) $("#updated").innerHTML = `<span class="err">Couldn’t load the forecast. Trying again soon.</span>`;
    if (first === true) {
      document.body.classList.remove("wait");
      draw();
      if (!SUM && !location.hash) showTab("forecast");
    }
    const [o, l, c] = await Promise.all(rest);
    OBS = o || OBS; LIFTS = l || LIFTS; CAMOBS = c || CAMOBS;
    // No network yet (a phone waking up): try again in a minute
    if (F && (f || s || t || l)) fetchedAt = Date.now();
    draw();
  } finally { busy = false; }
}
function draw() {
  drawnHour = nowL().slice(0, 13);
  if (F) { rebase(); attempt("header", renderHeader); }
  attempt("alerts", renderAlerts); attempt("roads", renderRoads); attempt("summary", renderSummary);
  drawToday();
  attempt("lifts", renderOpen); attempt("now", renderNow); attempt("crowds", renderCrowds);
  if (F && !$("#tab-forecast").hidden) renderAll();   // charts need a visible container to size
}

async function main() {
  ensureLatest();
  setupTW();
  setupScoreInfo();
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") ensureLatest(); });
  let theme = null;
  try { theme = localStorage.getItem("theme"); } catch {}
  if (theme) document.documentElement.dataset.theme = theme;
  $("#theme-btn").addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme
      ? document.documentElement.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("theme", document.documentElement.dataset.theme); } catch {}
  });
  document.querySelectorAll("nav.seg button").forEach((b) => b.addEventListener("click", () => {
    history.replaceState(null, "", `#${b.dataset.tab === "open" ? "mountain" : b.dataset.tab}`);
    showTab(b.dataset.tab);
  }));
  showTab(location.hash.slice(1) || "summary");   // the right tab at once; cards fill in as data lands
  await refresh(true);
  // Left open, or reopened: keep "today" and "now" right by the clock, and fetch what's new
  setInterval(refresh, 60000);
  document.addEventListener("visibilitychange", () => refresh());
  let w = window.innerWidth;
  window.addEventListener("resize", () => { if (Math.abs(window.innerWidth - w) > 30) { w = window.innerWidth; if (!$("#tab-forecast").hidden) renderAll(); } });
}

main();
