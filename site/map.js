// Map tab: live Environment Canada radar (last ~2 h) followed by forecast
// precipitation (by type) out to 7 days, on one timeline.
//
// Data: ECCC GeoMet WMS (geo.weather.gc.ca, CORS-enabled, no key).
//   Radar:    RADAR_1KM_RRAI + RADAR_1KM_RSNO   (6-min steps, last 3 h)
//   Forecast: RDPS_10km_PrecipType-Significant3h (to ~84 h), then
//             GDPS_15km_PrecipType-Significant3h (to day 7)
// Base map: OpenStreetMap via Leaflet (vendored).

const WMS = "https://geo.weather.gc.ca/geomet";
const TZ = "America/Edmonton";
const RADAR_LAYERS = ["RADAR_1KM_RRAI", "RADAR_1KM_RSNO"]; // GeoMet: one layer per GetMap
const RDPS = "RDPS_10km_PrecipType-Significant3h";
const GDPS = "GDPS_15km_PrecipType-Significant3h";
const RADAR_HOURS = 2;      // how much radar history to show
const RADAR_STEP_MIN = 12;  // every other 6-min scan keeps the loop light
const FORECAST_DAYS = 7;

let L = null;               // Leaflet global, loaded on first open
let map = null;
const overlays = [];
const st = { frames: [], i: 0, playing: false, timer: null, cache: new Map() };

const fmtDay = new Intl.DateTimeFormat("en-US", { timeZone: TZ, weekday: "short" });
const fmtHM = new Intl.DateTimeFormat("en-US", { timeZone: TZ, hour: "numeric", minute: "2-digit" });
const fmtH = new Intl.DateTimeFormat("en-US", { timeZone: TZ, hour: "numeric" });
const low = (s) => s.replace(" AM", " am").replace(" PM", " pm");
const fmtShort = fmtDay;

function loading(text) {
  const el = document.getElementById("map-loading");
  if (!el) return;
  if (text) {
    document.getElementById("map-loading-text").textContent = text;
    el.classList.remove("done");
  } else {
    el.classList.add("done");
  }
}

function progress() {
  const el = document.getElementById("map-progress");
  const n = st.frames.length, ready = st.frames.filter((f) => f.ready).length;
  if (!n || ready >= n) { el.hidden = true; return; }
  el.hidden = false;
  el.textContent = `Loading frames ${ready}/${n}`;
}

function loadLeaflet() {
  if (window.L) return Promise.resolve(window.L);
  return new Promise((resolve, reject) => {
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = "vendor/leaflet/leaflet.css";
    document.head.appendChild(css);
    const s = document.createElement("script");
    s.src = "vendor/leaflet/leaflet.js";
    s.onload = () => resolve(window.L);
    s.onerror = reject;
    document.head.appendChild(s);
  });
}

// Parse a WMS time dimension: "start/end/PTnM|PTnH" intervals or a comma list.
function parseTimes(dim) {
  const out = [];
  for (const part of dim.split(",")) {
    const p = part.trim();
    if (!p) continue;
    if (p.includes("/")) {
      const [a, b, per] = p.split("/");
      const m = /PT(\d+)([HM])/.exec(per || "PT1H");
      const step = (m ? +m[1] : 1) * (m && m[2] === "M" ? 60e3 : 3600e3);
      for (let t = Date.parse(a); t <= Date.parse(b); t += step) out.push(t);
    } else {
      out.push(Date.parse(p));
    }
  }
  return out;
}

async function layerTimes(layer) {
  const r = await fetch(`${WMS}?service=WMS&version=1.3.0&request=GetCapabilities&layer=${layer}`);
  const x = await r.text();
  const m = /<Dimension name="time"[^>]*>([^<]+)<\/Dimension>/.exec(x);
  return m ? parseTimes(m[1]) : [];
}

async function buildFrames() {
  const [radar, rdps, gdps] = await Promise.all([
    layerTimes("RADAR_1KM_RSNO").catch(() => []),
    layerTimes(RDPS).catch(() => []),
    layerTimes(GDPS).catch(() => []),
  ]);
  const frames = [];
  const now = Date.now();
  if (radar.length) {
    const end = radar[radar.length - 1];
    const start = end - RADAR_HOURS * 3600e3;
    radar.filter((t) => t >= start && Math.round((end - t) / 60e3) % RADAR_STEP_MIN === 0)
      .forEach((t) => frames.push({ t, kind: "radar", layers: RADAR_LAYERS }));
  }
  const after = frames.length ? frames[frames.length - 1].t : now - 3600e3;
  const horizon = now + FORECAST_DAYS * 86400e3;
  // 3-hour totals are stamped at the END of their window: show those ending after "now"
  const rd = rdps.filter((t) => t > after && t <= horizon);
  rd.forEach((t) => frames.push({ t, kind: "forecast", layers: [RDPS], model: "Regional model (10 km)" }));
  const rdEnd = rd.length ? rd[rd.length - 1] : after;
  gdps.filter((t) => t > rdEnd && t <= horizon)
    .forEach((t) => frames.push({ t, kind: "forecast", layers: [GDPS], model: "Global model (15 km)" }));
  return frames;
}

function frameURL(f, layer) {
  const b = map.getBounds();
  const crs = map.options.crs;
  const sw = crs.project(b.getSouthWest());
  const ne = crs.project(b.getNorthEast());
  const size = map.getSize();
  const scale = Math.min(1, 1024 / Math.max(size.x, size.y));
  const q = new URLSearchParams({
    service: "WMS", version: "1.3.0", request: "GetMap", layers: layer, styles: "",
    crs: "EPSG:3857", bbox: [sw.x, sw.y, ne.x, ne.y].map((v) => v.toFixed(0)).join(","),
    width: Math.round(size.x * scale), height: Math.round(size.y * scale),
    format: "image/png", transparent: "true", time: new Date(f.t).toISOString().replace(".000", ""),
  });
  return `${WMS}?${q}`;
}

function preload() {
  // Download every frame up front (current one first) so playback is smooth.
  st.gen = (st.gen || 0) + 1;
  const gen = st.gen;
  st.cache.clear();
  const order = st.frames.map((_, k) => k).sort((a, b) => Math.abs(a - st.i) - Math.abs(b - st.i));
  st.frames.forEach((f) => { f.urls = f.layers.map((ly) => frameURL(f, ly)); f.ready = false; });
  for (const k of order) {
    const f = st.frames[k];
    let left = f.urls.length;
    const done = () => {
      if (gen !== st.gen) return;           // view changed: stale request
      if (--left > 0) return;
      f.ready = true;
      progress();
      if (k === st.i) loading(null);         // current frame is in: hide the spinner
    };
    st.cache.set(k, f.urls.map((u) => { const img = new Image(); img.onload = done; img.onerror = done; img.src = u; return img; }));
  }
  progress();
}

function show(i) {
  if (!st.frames.length) return;
  st.i = (i + st.frames.length) % st.frames.length;
  const f = st.frames[st.i];
  const urls = f.urls || f.layers.map((ly) => frameURL(f, ly));
  if (!f.ready) loading("Loading frame…");
  const bounds = map.getBounds();
  for (let k = 0; k < Math.max(urls.length, overlays.length); k++) {
    if (k >= urls.length) { overlays[k].setOpacity(0); continue; }
    if (!overlays[k]) {
      overlays[k] = L.imageOverlay(urls[k], bounds, { opacity: 0.75, interactive: false }).addTo(map);
      // An empty or failed frame should show nothing, not a broken-image icon
      overlays[k].on("error", (e) => { e.target.getElement().style.visibility = "hidden"; });
      overlays[k].on("load", (e) => { e.target.getElement().style.visibility = "visible"; });
    } else {
      overlays[k].setUrl(urls[k]);
      overlays[k].setBounds(bounds);
      overlays[k].setOpacity(0.75);
    }
  }
  const el = document.getElementById("map-time");
  const d = new Date(f.t);
  if (f.kind === "radar") {
    el.innerHTML = `<b>Radar</b> · ${fmtDay.format(d)} ${low(fmtHM.format(d))}`;
  } else {
    const a = new Date(f.t - 3 * 3600e3);
    el.innerHTML = `<b>Forecast</b> · ${fmtDay.format(a)} ${low(fmtH.format(a))}–${low(fmtH.format(d))} <span class="mdl">${f.model}</span>`;
  }
  document.getElementById("map-slider").value = st.i;
  document.getElementById("map-legend-radar").hidden = f.kind !== "radar";
  document.getElementById("map-legend-fc").hidden = f.kind !== "forecast";
}

function play(on) {
  st.playing = on;
  document.getElementById("map-play").innerHTML = `<svg aria-hidden="true"><use href="#${on ? "i-pause" : "i-play"}"/></svg>`;
  document.getElementById("map-play").setAttribute("aria-label", on ? "Pause" : "Play");
  clearTimeout(st.timer);
  if (!on) return;
  const tick = () => {
    const next = st.i + 1 >= st.frames.length ? 0 : st.i + 1;
    if (!st.frames[next].ready) { st.timer = setTimeout(tick, 200); return; }  // don't flash blank frames
    show(next);
    // linger on the last radar frame ("now") and at the end of the loop
    const f = st.frames[next], nf = st.frames[next + 1];
    const pause = next === st.frames.length - 1 ? 1500 : f.kind === "radar" && nf && nf.kind === "forecast" ? 1200 : f.kind === "radar" ? 350 : 550;
    st.timer = setTimeout(tick, pause);
  };
  st.timer = setTimeout(tick, 400);
}

function nowIndex() {
  // Last radar frame = "now"; if no radar, the first forecast frame
  let k = -1;
  st.frames.forEach((f, j) => { if (f.kind === "radar") k = j; });
  return k >= 0 ? k : 0;
}

export async function openMap(center) {
  const box = document.getElementById("map-box");
  if (map) { map.invalidateSize(); return; }
  loading("Loading map…");
  try {
    L = await loadLeaflet();
  } catch (e) {
    box.innerHTML = `<p class="note">Couldn't load the map.</p>`;
    return;
  }
  map = L.map(box, { zoomControl: true, attributionControl: true }).setView([center.lat - 0.2, center.lon], 7);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 12, minZoom: 4,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · Radar & forecast © <a href="https://eccc-msc.github.io/open-data/licence/readme_en/">Environment Canada</a>',
  }).addTo(map);
  L.circleMarker([center.lat, center.lon], { radius: 6, color: "#fff", weight: 2, fillColor: "#1b64be", fillOpacity: 1 })
    .addTo(map).bindTooltip("Sunshine Village", { permanent: true, direction: "right", offset: [8, 0], className: "map-label" });

  loading("Loading radar & forecast…");
  st.frames = await buildFrames();
  if (!st.frames.length) {
    loading("Radar and forecast are unavailable right now. Try again later.");
    document.querySelector("#map-loading .spin").hidden = true;
    return;
  }
  const slider = document.getElementById("map-slider");
  slider.max = st.frames.length - 1;
  // Tick marks: "Now" and each day boundary
  const ticks = document.getElementById("map-ticks");
  const now = nowIndex();
  let lastDay = null;
  ticks.innerHTML = st.frames.map((f, k) => {
    const day = fmtShort.format(new Date(f.t));
    let lbl = "";
    if (k === now) lbl = "Now";
    else if (f.kind === "forecast" && day !== lastDay && (k - now) / (st.frames.length - 1) > 0.07) lbl = day;
    lastDay = day;
    return lbl ? `<span style="left:${(k / (st.frames.length - 1)) * 100}%">${lbl}</span>` : "";
  }).join("");
  slider.addEventListener("input", () => { play(false); show(+slider.value); });
  document.getElementById("map-play").addEventListener("click", () => play(!st.playing));
  document.getElementById("map-prev").addEventListener("click", () => { play(false); show(st.i - 1); });
  document.getElementById("map-next").addEventListener("click", () => { play(false); show(st.i + 1); });
  map.on("moveend", () => { preload(); show(st.i); });
  st.i = now;
  loading("Loading first frame…");
  preload();
  show(now);
}

export function pauseMap() { if (map) play(false); }
