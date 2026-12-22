// Today / tomorrow outlook and the suggested runs (top of the Summary tab).
// The outlook is data/today.json (worked out in code every update); the runs and plans are
// the "plan" part of data/summary.json (written by Claude, checked in code). Whether it says
// "Today" or "Tomorrow" is worked out here from the date and the clock at Sunshine, so an
// evening plan turns into "Today" by itself overnight. Open / closed and groomed come live
// from lifts.json, matched on exact names.
const LEVELS = [["beginner", "Beginner", "green"], ["intermediate", "Intermediate", "blue"], ["expert", "Expert", "black"]];
const VIS = { good: "Good", fair: "Fair", flat: "Flat light", poor: "Very poor" };
const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const $ = (s) => document.querySelector(s);
const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const icon = (id, cls = "hi") => `<svg class="${cls}" aria-hidden="true"><use href="#${id}"/></svg>`;
const deg = (v) => (v == null ? "–" : `${Math.round(v) < 0 ? "−" : ""}${Math.abs(Math.round(v))}°`);
const mins = (hhmm) => +hhmm.slice(0, 2) * 60 + +hhmm.slice(3, 5);
const clock = (hhmm) => { const h = +hhmm.slice(0, 2); return `${h % 12 || 12}:${hhmm.slice(3, 5)} ${h < 12 ? "am" : "pm"}`; };
const hourTxt = (h) => `${h % 12 || 12} ${h < 12 ? "am" : "pm"}`;
const hourCol = (h, first) => (h === 12 ? "Noon" : first || h === 13 ? hourTxt(h) : `${h % 12 || 12}`);   // 9 am, 10, 11, Noon, 1 pm, 2 …
const dow = (d) => DOW[new Date(`${d}T12:00:00Z`).getUTCDay()];
const dayDate = (d) => `${dow(d)} ${MON[+d.slice(5, 7) - 1]} ${+d.slice(8, 10)}`;

// Date and time at Sunshine now, whatever time zone the phone is in: "2026-12-21T08:35".
// Uses the file's own local / UTC pair, not the phone's time zone rules: Alberta's changed
// in 2026, and an older phone may still have the old ones.
function resortNow() {
  const off = Date.parse(`${T.written_local}:00Z`) - Date.parse(T.written_utc);
  return new Date(Date.now() + off).toISOString().slice(0, 16);
}

// The two files as one: { date, snow, hours ... } + runs and plan when they are about the same day
function merge(day, sum) {
  if (!day || !day.hours) return null;
  const P = sum && sum.plan && sum.plan.date === day.date ? sum.plan : null;
  const steps = (L) => {
    const S = L.steps.map((s) => ({ at: s.from, lift: s.lift, runs: s.runs, why: s.why, go: s.go, go2: s.go2,
      instead: s.backup && s.backup.runs.length ? `${helpers.shortLift(s.backup.lift)} lift, ${s.backup.runs.map((r) => r.name).join(" or ")}.` : "", alt: s.backup }));
    if (L.lunch && L.lunch.at && S.length) S.push({ at: L.lunch.at, title: L.lunch.place === "Goat's Eye" ? "Goat’s Eye base" : "The Village", why: L.lunch.why, go: L.lunch.go, go2: L.lunch.go2 });
    S.sort((a, b) => a.at.localeCompare(b.at));
    if (S.length && !S[0].lift) S[0].go = S[0].go2 = "";      // lunch first: no stop before to give directions from
    return S;
  };
  return {
    written_local: day.generated_local, written_utc: day.generated_utc, for_date: day.date,
    lifts_open: day.lifts_open, lifts_close: day.lifts_close, best: day.best, outlook: day.outlook, views: day.views,
    snow: { state: day.snow.state === "dry" ? "none" : day.snow.state, text: day.snow.head, detail: day.snow.text },
    hours: day.hours.map((x) => ({ ...x, vis: x.see })),
    plan_local: P && sum.generated_local,
    plan: P && Object.fromEntries(LEVELS.map(([k]) => [k, { steps: steps(P.levels[k]), fallback: P.levels[k].bail_out }])),
  };
}

let T, LIFTS, helpers, level = "intermediate";
try { const s = localStorage.getItem("level"); if (LEVELS.some(([k]) => k === s)) level = s; } catch {}

// ctx: which day this is about, and where we are in it
function context() {
  const now = resortNow(), today = now.slice(0, 10);
  const isToday = T.for_date === today;
  const m = isToday ? mins(now.slice(11)) : null;     // minutes since midnight, only on the day itself
  return { now, today, isToday, m, old: T.for_date < today, closed: isToday && m >= mins(T.lifts_close || "16:30"),
    dayWord: isToday ? "Today" : "Tomorrow", stamp: (iso) => `${iso.slice(0, 10) === today ? "" : `${dow(iso.slice(0, 10))} `}${clock(iso.slice(11))}` };
}

// Live status of a run or lift. Closures are only flagged while the resort's report is about
// this day (before about 9 it still shows yesterday, and overnight every lift reads
// "Closed"), and for lifts only once they should be running.
const live = (c) => !!(c.isToday && !c.closed && LIFTS && LIFTS.checked_local >= `${T.for_date}T09:00`);
function runInfo(r, c) {
  const name = typeof r === "string" ? r : r.name;
  const t = LIFTS && LIFTS.areas.flatMap((a) => a.trails).find((x) => x.name === name);
  return { name, level: (t || r).level, groomed: t ? t.groomed : r.groomed, last: t && t.last_groomed, closed: !!(live(c) && t && t.status !== "Open") };
}
// Today's grooming list is only out around 9: until then say it's the last one we have
const groomTxt = (x, c) => { const seen = ((LIFTS && LIFTS.groomed_seen) || {}).at || ""; 
  if (x.last) {
    const ago = Math.round((Date.parse(c.today) - Date.parse(x.last)) / 864e5);
    // On tomorrow's card "today" would be read as the ski day: name the day instead
    return !c.isToday && ago < 7 ? `Groomed ${dow(x.last)}` : ago <= 0 ? "Groomed today" : ago === 1 ? "Groomed yesterday" : ago < 15 ? `Groomed ${ago} days ago` : "Not groomed lately";
  }
  return !x.groomed ? "Not groomed" : c.isToday && seen.slice(0, 10) === T.for_date ? "Groomed" : "Groomed at last report"; };
const both = (tags) => (tags.length !== 2 ? tags[0] : tags[0] === "Not groomed" ? "Neither groomed" : tags[0].replace(/^Groomed/, "Both groomed"));
function liftDown(name, c) {   // "" when running, else "closed" or "on hold"
  const l = LIFTS && LIFTS.lifts.find((x) => x.name === name);
  // Chairs start at 9:30; the gondola runs from 8, so its status counts as soon as today's report is in
  if (!live(c) || (name !== "Gondola" && c.m < mins(T.lifts_open || "09:30") + 15) || !l || l.status === "Open") return "";
  return /stand/i.test(l.status) ? "on hold" : "closed";
}
const marker = (lv) => { const [cls, lbl] = helpers.LEVEL[lv] || ["", ""]; return `<span class="lvl ${cls}" role="img" aria-label="${lbl}"></span>`; };

// Lifts and runs a sentence sends people to that are not running now
const names = (text, n) => new RegExp(`(^|[^\\w])${n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w]| (?:base|mid))`).test(text);   // "Goat's Eye base" is a place, not the lift
const liftsDown = (c) => (LIFTS ? LIFTS.lifts : []).map((l) => [helpers.shortLift(l.name), liftDown(l.name, c), l.name]).filter(([, d]) => d);
function stopped(text, c) {
  const lifts = liftsDown(c).filter(([n]) => names(text, n));
  const short = new Set((LIFTS ? LIFTS.lifts : []).map((l) => helpers.shortLift(l.name)));
  const runs = live(c) ? LIFTS.areas.flatMap((a) => a.trails).filter((t) => t.status !== "Open" && !short.has(t.name) && names(text, t.name)) : [];
  return [...lifts.map(([n, d]) => `${n} is ${d}`), ...runs.map((t) => `${t.name} is closed`)];
}
// The more sheltered lifts (DEPENDABLE in pipeline/plan.py) that are turning
const SHELTERED = ["Wolverine", "Jackrabbit", "Wawa"];
const running = (c) => SHELTERED.filter((n) => LIFTS.lifts.some((l) => helpers.shortLift(l.name) === n && l.status === "Open") && !liftsDown(c).some(([x]) => x === n));
const list = (a) => (a.length < 2 ? a.join("") : `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}`);

// ---------------------------------------------------------------- hourly strip
const sky = (x) => (x.rain >= 0.2 ? "rain" : x.vis === "poor" && x.snow < 0.1 ? "fog" : x.snow >= 1 ? "snow-heavy" : x.snow >= 0.1 ? "snow" : x.cloud >= 75 ? "cloud" : x.cloud >= 30 ? "partly" : "sun");
const SKY_LBL = { rain: "rain", fog: "fog", "snow-heavy": "heavy snow", snow: "snow", cloud: "cloudy", partly: "sun and cloud", sun: "sunny" };
function strip(c) {
  const H = T.hours, n = H.length, cell = (x) => (c.m == null ? "" : c.closed || c.m >= (x.h + 1) * 60 ? "past" : c.m >= x.h * 60 ? "now" : "");
  const span = (cls, k, body) => `<td colspan="${k}"${cls ? ` class="${cls}"` : ""}>${body}</td>`;
  const label = (t) => `<tr class="lb"><th colspan="${n}" scope="rowgroup">${t}</th></tr>`;
  // Best light: a pill over the hours it covers
  let best = "", i = 0;
  const wins = (T.best || []).map((b) => [H.findIndex((x) => x.h >= b.from), H.filter((x) => x.h < b.to).length]).filter(([a, b]) => a >= 0 && b > a);
  for (const [a, b] of wins) { if (a > i) best += span("", a - i, ""); best += span(`best${cell(H[b - 1]) === "past" ? " over" : ""}`, b - a, `<span>${b - a > 1 ? "Best light" : "Best"}</span>`); i = b; }
  if (i < n) best += span("", n - i, "");
  // Visibility: neighbouring hours with the same grade share one labelled bar
  let vis = "";
  for (let a = 0; a < n;) { let b = a; while (b < n && H[b].vis === H[a].vis) b++; vis += span(`v-${H[a].vis}${b - a > 1 ? "" : " one"}`, b - a, `<span>${VIS[H[a].vis] || "–"}</span>`); a = b; }
  const max = Math.max(1, ...H.map((x) => x.snow)), snowy = H.some((x) => x.snow >= 0.1);
  return `<table class="strip"><caption class="sr">Hour by hour while the lifts run</caption>
    <thead><tr>${H.map((x, k) => `<th scope="col" class="${cell(x)}">${cell(x) === "now" ? `<span class="sr">${hourTxt(x.h)}, </span>Now` : `<span class="sr">${hourTxt(x.h)}</span><span aria-hidden="true">${hourCol(x.h, !k)}</span>`}</th>`).join("")}</tr></thead>
    ${wins.length ? `<tbody class="s-best"><tr>${best}</tr></tbody>` : ""}
    <tbody><tr class="s-sky">${H.map((x) => `<td class="${cell(x)}">${helpers.skyIcon(sky(x))}<span class="sr">${SKY_LBL[sky(x)]}</span></td>`).join("")}</tr></tbody>
    ${snowy ? `<tbody class="s-snow">${label("Snow each hour, cm")}<tr>${H.map((x) => `<td class="${cell(x)}">${x.snow >= 0.1 ? `<b>${x.snow.toFixed(1)}</b><i style="height:${Math.max(3, Math.round((22 * x.snow) / max))}px"></i>` : `<b class="z">0</b>`}</td>`).join("")}</tr></tbody>` : ""}
    <tbody class="s-vis">${label("Visibility")}<tr>${vis}</tr></tbody>
    <tbody class="s-feels">${label("Feels like at the Village, °C")}<tr>${H.map((x) => `<td class="${cell(x)}">${deg(x.feels)}</td>`).join("")}</tr></tbody>
  </table>`;
}
function facts(c) {
  const H = c.m == null ? T.hours : T.hours.filter((x) => c.m < (x.h + 1) * 60);
  if (!H.length) return "";
  const lo = Math.min(...H.map((x) => x.temp)), hi = Math.max(...H.map((x) => x.temp)), w = Math.max(...H.map((x) => x.wind_top));
  // Same words as the Summit wind chart; the number only when it matters
  const wind = w >= 40 ? `${w >= 70 ? "Strong wind" : w >= 55 ? "Windy" : "Breezy"} up top, to ${Math.round(w)} km/h` : "Light wind up top";
  // An upper chair in deep cold: worth a warning even when "feels like" at the Village is mild
  const C = H.filter((x) => x.chair_top != null), ch = Math.min(...C.map((x) => x.chair_top));
  const cold = C.filter((x) => x.chair_top <= -28), noon = (h) => (h === 12 ? "noon" : hourTxt(h));
  let when = "";
  if (cold.length && cold[cold.length - 1] !== C[C.length - 1]) when = ` until ${noon(cold[cold.length - 1].h + 1)}`;
  else if (cold.length) {
    const after = C.slice(C.findIndex((x) => x.chair_top === ch) + 1), up = Math.max(...after.map((x) => x.chair_top));
    if (after.length && up - ch >= 4) when = `, ${deg(up)}C by ${noon(after.find((x) => x.chair_top === up).h)}`;
  }
  // What the cameras see at each place, while the reading is recent and lifts are open
  const V = T.views, seen = V && c.isToday && !c.closed && mins(c.now.slice(11)) - mins(V.at.slice(11)) <= 90;
  return `${seen ? `<p class="views">${icon("i-cam")}<span>${esc(V.text)} <small>Webcams, ${clock(V.at.slice(11))}</small></span></p>` : ""}<div class="facts"><span>${icon("i-therm")}Air at the Village ${hi - lo < 2 ? "" : `${deg(lo)} to `}${deg(hi)}C</span>
    <span>${icon("i-wind")}${wind}</span>
    ${ch <= -28 ? `<span class="cold">${icon("i-lift")}Upper chairs feel like ${deg(ch)}C${when}. Cover all skin</span>` : ""}</div>`;
}

// Lifts the resort has on hold right now: the forecast's "may go on hold" is then old news
function holds(c) {
  const up = LIFTS ? LIFTS.lifts.filter((l) => liftDown(l.name, c) === "on hold").map((l) => helpers.shortLift(l.name)) : [];
  return up.length ? `<p class="note warn">On hold now: ${esc(up.join(", "))}.</p>` : "";
}

// ---------------------------------------------------------------- cards
function renderOutlook(c) {
  $("#today-card").innerHTML = `<div class="card-head"><h2>${icon("i-clock")}${c.dayWord}, ${dayDate(T.for_date)}</h2><span class="stamp">Updated ${c.stamp(T.written_local)}</span></div>
    <p class="answer">${icon(T.snow.state === "none" ? "i-sun" : T.snow.state === "rain" ? "i-cloud" : "i-flake", `ans${T.snow.state === "none" ? " dry" : ""}`)}<span><b>${esc(T.snow.text)}</b>${T.snow.detail ? `<small>${esc(T.snow.detail)}</small>` : ""}</span></p>
    ${T.outlook ? `<p class="outlook">${esc(holds(c) ? T.outlook.replace(/Upper lifts may (go on wind hold|close because of wind)\./, "") : T.outlook)}</p>` : ""}
    ${strip(c)}${facts(c)}${holds(c)}`;
}

// How current the open / groomed list behind the plan is
function basis(c) {
  const seen = ((LIFTS && LIFTS.groomed_seen) || {}).at || "";
  if (!c.isToday) return `Based on ${dow(T.plan_local.slice(0, 10))}’s open runs. Check what’s open and groomed after 9 am. `;
  return seen.slice(0, 10) === T.for_date ? "Picked from the forecast and Sunshine’s report. " : "Based on yesterday’s open runs; today’s list is usually out by about 9 am. ";
}

function renderPlan(c) {
  $("#plan-title").textContent = c.isToday ? "Suggested runs" : `Suggested runs for ${c.dayWord.toLowerCase()}`;
  $("#plan-time").textContent = T.plan_local ? `Written ${c.stamp(T.plan_local)}` : "";
  $("#plan-level").hidden = !T.plan;
  if (!T.plan) { $("#plan-body").innerHTML = `<p class="note">The runs for ${dayDate(T.for_date)} aren’t picked yet.</p>`; return; }
  const P = (T.plan || {})[level], label = LEVELS.find(([k]) => k === level)[1];
  if (!P || !P.steps.length) { $("#plan-body").innerHTML = `<p class="note">${c.closed ? "Lifts have closed for the day." : `No ${label.toLowerCase()} runs suggested: too few lifts or runs suited when this was written. The Mountain tab shows what’s open now.`}</p>`; return; }
  const gone = [];
  // Shown by part of the day, split by lunch; the planned times only decide when the morning is over
  const L = P.steps.findIndex((s) => !s.lift), pm = (s, i) => (L >= 0 ? i > L : mins(s.at) >= 720);
  const first = P.steps.findIndex((s, i) => s.lift && pm(s, i));
  const cur = first > 0 && c.m != null && c.m >= mins(P.steps[first].at) ? first : 0;
  // Directions start from where the stop before leaves you, or its replacement when that was used
  let swapped = false;
  const way = (x) => {
    const go = (swapped ? x.go2 : x.go) || "", off = liftsDown(c).filter(([n]) => new RegExp(`(ride|Ride) ${n}|${n} chair, ride`).test(go));
    return off.length ? `The usual way uses ${list(off.map(([n]) => n))}, not running now.` : go;
  };
  const steps = P.steps.map((s, i) => {
    const down = s.lift ? liftDown(s.lift, c) : "", runs = (s.runs || []).map((r) => runInfo(r, c));
    const skip = down || (runs.length && runs.every((x) => x.closed));
    if (i >= cur) gone.push(...(down ? [`${helpers.shortLift(s.lift)} lift is ${down}`] : runs.filter((x) => x.closed).map((x) => `${x.name} is closed`)));
    // The backup is only worth giving if it is running itself
    const alt = s.instead && s.alt && !liftDown(s.alt.lift, c) && s.alt.runs.some((r) => !runInfo(r, c).closed);
    // Grooming: once for the step when all its runs match, otherwise beside each run
    const tags = !down && !(c.closed || i < cur) && runs.length ? runs.filter((x) => !x.closed).map((x) => groomTxt(x, c)) : null;
    const same = tags && tags.length === runs.length && tags.every((x) => x === tags[0]);
    const go = skip && alt ? way(s.alt) : way(s);
    if (s.lift) swapped = !!(skip && alt);
    const st = c.closed || i < cur ? "past" : "";
    const part = !s.lift ? "Lunch" : pm(s, i) ? "Afternoon" : "Morning", again = s.lift && i > 0 && P.steps[i - 1].lift && pm(P.steps[i - 1], i - 1) === pm(s, i);
    return `<li class="step ${st}"><div class="at">${again ? `<span class="sr">${part}</span>` : part}</div>
      <div class="bd"><div class="lf">${esc(s.lift ? helpers.shortLift(s.lift) : s.title)}${down ? `<span class="shut-tag">Lift ${down} now</span>` : ""}</div>
      ${go && !skip && st !== "past" ? `<div class="go">${esc(go)}</div>` : ""}
      ${runs.length ? `<ul class="rl">${runs.map((x) => `<li class="${x.closed || down ? "shut" : ""}">${marker(x.level)}<span>${esc(x.name)}</span>${x.closed && !down ? `<span class="shut-tag">Closed now</span>` : tags && !same && !x.closed ? `<span class="grt">${groomTxt(x, c)}</span>` : ""}</li>`).join("")}${tags && same ? `<li class="grt">${both(tags)}</li>` : ""}</ul>` : ""}
      <p>${!skip ? esc(s.why) : alt ? `<b>Instead:</b> ${esc(s.instead)}` : "Skip this stop unless it reopens."}</p>${skip && alt && go && st !== "past" ? `<div class="go">${esc(go)}</div>` : ""}</div></li>`;
  }).join("");
  const changed = [...new Set(gone)];
  // The gondola is the way up and, for most, the way down
  const G = LIFTS && LIFTS.lifts.find((l) => l.name === "Gondola"), hrs = G && /^(\d+):(\d+)am-(\d+):(\d+)pm$/.exec(G.hours || "");
  const t12 = (h, m, ap) => `${h}${m === "00" ? "" : `:${m}`} ${ap}`;
  const gondola = G && liftDown("Gondola", c) ? `Gondola ${liftDown("Gondola", c)} now.` : hrs && !c.closed ? `Gondola up and down: ${t12(hrs[1], hrs[2], "am")} to ${t12(hrs[3], hrs[4], "pm")}.` : "";
  const no = P.fallback && !c.closed ? stopped(P.fallback, c) : [], ok = no.length ? running(c) : [];
  $("#plan-body").innerHTML = `${changed.length ? `<p class="note warn">Changed since this was written: ${esc(changed.join(", "))}.</p>` : ""}
    ${gondola ? `<p class="gondola">${icon("i-lift")}${gondola}</p>` : ""}
    <ol class="steps">${steps}</ol>
    ${P.fallback ? `<p class="ai-best alt"><b>If it changes</b>${no.length ? `${esc(list(no))} now. ${ok.length ? `Try ${esc(list(ok))} instead.` : "Check the Mountain tab for what’s running."}` : esc(P.fallback)}</p>` : ""}
    <p class="plan-foot">${basis(c)}Signs, ropes and patrol come first.</p>`;
}

// The level switch is a group of real radio buttons: arrow keys, focus and screen
// readers work without any extra code.
function buildLevels() {
  const box = $("#plan-level");
  if (box.childElementCount) return;
  box.innerHTML = `<legend class="sr">Your level</legend>` + LEVELS.map(([k, name, cls]) =>
    `<label><input type="radio" name="level" value="${k}"${k === level ? " checked" : ""}><span><i class="lvl ${cls}" aria-hidden="true"></i>${name}</span></label>`).join("");
  box.addEventListener("change", (e) => {
    level = e.target.value;
    try { localStorage.setItem("level", level); } catch {}
    renderPlan(context());
    $("#plan-said").textContent = `${LEVELS.find(([k]) => k === level)[1]} runs shown`;
  });
}

// day = today.json, sum = summary.json, lifts = lifts.json (any may be null); call again when one changes.
export function renderToday(day, sum, lifts, h) {
  LIFTS = lifts; helpers = h; T = merge(day, sum);
  const c = T && context(), ok = !!(c && !c.old && T.hours && T.hours.length);
  $("#today-card").hidden = $("#plan-card").hidden = !ok;
  $("#tab-summary").classList.toggle("has-today", ok);
  const k = $("#day-note");
  k.hidden = !ok || !c.closed;     // the card titles already say Tomorrow
  if (!ok) return "";
  k.innerHTML = `${icon("i-moon")}<span>Lifts have closed for the day. The runs for tomorrow aren’t picked yet.</span>`;
  renderOutlook(c); buildLevels(); renderPlan(c);
  // For the Conditions card: lifts its text names that have stopped since it was written
  const said = ((sum && sum.writeup) || []).map((p) => p.text).join(" ").replace(/([.!?;])\s+/g, "$1\n").split("\n").filter((x) => !/clos|hold/i.test(x)).join(" "), at = (sum && sum.generated_local) || "";
  const was = at >= `${T.for_date}T09:45` ? new Set((sum.basis || {}).down || []) : new Set();
  const off = c.closed ? [] : liftsDown(c).filter(([n, , full]) => !was.has(full) && names(said, n));
  return off.length ? `Since this was written: ${list(off.map(([n, d]) => `${n} ${d}`))}.` : "";
}
