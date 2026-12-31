# Design notes

## Precision by lead time
- **Days 0–3:** 3-hour blocks.
- **Days 4–7:** daily totals with a range.
- **Days 8–14:** probabilities (chance of 5+ cm) plus a temperature trend.

Exact cm at day 12 would be false precision.

## Elevation
- **Temperature:** Open-Meteo's `elevation` parameter applies a lapse-rate
  correction. It breaks down in Arctic inversions; see the v2 inversion flag.
  On top of that, every temperature is moved by the usual gap between the blend
  and Sunshine's own sensors over the past week (`temp_lean` in `build.py`): the
  Village sensors for base and Village, those above 2,550 m for the summit. In
  December 2026 the models ran about 1.6 °C cold at the Village and 2-3 °C cold up
  top, day and night. At most 2.5 °C, less with few days of readings, in full for
  5 days and easing to half by day 10. Snowfall is not touched, and the archive
  keeps the models' own numbers. Sunshine's sensors stamp readings an hour behind
  Alberta time (`SENSOR_LAG`); the stored history keeps their own stamps.
- **Precipitation** is not adjusted for elevation: each point uses its own grid
  cell. The coarse global models under-do orographic snow on the Continental
  Divide, so since 31 Dec 2026 each model and ensemble is multiplied by its own
  factor (`snow_fix` in `config/resort.json`) at the Village and Summit, before
  blending. The Base is left alone (no measurements there).
  - **Evidence:** Feb-Mar 2024, 2025 and 2026, day-ahead model water against the
    gain on Sunshine's snow pillow (243-498 mm on 1 Feb to 418-768 mm on 1 Apr,
    from Alberta's monthly snowpack PDFs). Measured / forecast: GFS 1.6, ICON
    1.75, ECMWF 1.76, Meteo-France 1.9, GDPS 2.15, JMA 2.4; RDPS 1.3 but erratic;
    HRDPS 0.98 and HRRR 1.03, left at 1. The factors make up about 60% of it.
  - **Test** (14-30 Dec 2026, factors from the earlier winters only, weighted
    median, ensembles stood in for by their parent model): average daily miss in
    water fell at every lead, 1.58 to 1.34 mm at 1 day, 2.18 to 1.81 at 2, 2.21 to
    2.09 at 3, 2.19 to 1.56 at 4; no day over by more than 3 mm. In cm the daily
    miss hardly moved. Real runs: scores up 0-4 points.
  - **What it can't do:** 24-28 Dec 2026, when nearly every model missed the
    pattern (about 6 cm forecast a day ahead, 33 reported). Nor does it touch the snow-to-water ratio, which also
    ran low that month (about 16:1 measured, 13:1 used): look at it separately.
  - **Refit on whole winters, not month by month**, and on water, not resort cm.
    The archive keeps the models' own numbers; its blend is corrected from the
    runs marked `snow_fix`. Model weights were tested too and left as they were.
- **Rain vs snow:** split by wet-bulb temperature.
  - At or below 0 °C: all snow.
  - At or above +1.5 °C: all rain.
  - Linear in between.
- **Snow-to-liquid ratio:** set by temperature at that elevation, from about 7:1
  (warm) to 16:1 (−10 to −18 °C). It is reduced 20% in wind over 40 km/h and
  capped at 18:1. Open-Meteo's own `snowfall` is a fixed 7:1, so we don't use it.

## Blend (`config/resort.json` → `weights`)

| Tier | Leads | Weights |
|---|---|---|
| Short | 0–2 d | 85% deterministic (HRDPS 0.35, IFS 0.25, RDPS 0.15, rest small), 15% ensembles |
| Mid | 3–6 d | 55% deterministic, 45% ensembles |
| Long | 7–15 d | Ensembles only (ECMWF 0.5, GEFS 0.25, GEPS 0.25) |

- The **best estimate** is the weighted median, and the **range** runs p10–p90.
- In the long tier the spread is widened ×1.3, because raw ensembles are
  under-dispersive.
- **Confidence** comes from relative spread, the agreement of deterministic
  models on 5+ cm, and a lead-time cap: High is impossible beyond day 5, and
  everything beyond day 9 is Low.

## Day rating
Comfort-and-conditions score for a recreational skier at the Village, lift hours 9–16. Reviewed by an expert pass (Fable), the owner, and five reviewers (forecaster, patroller, data scientist, coach, everyday skier; Dec 2026), whose shared findings are the wind and whiteout caps, clock-proof scoring, long-range visibility, surface ageing and the 30/15 snow/temperature split.

| Part | Points | Rule |
|---|---|---|
| Fresh snow | 30 | Wind-adjusted snow in 24 h buckets back from 9 am (each hour reduced by the strongest 3-hour summit wind after it fell: 45 km/h → 1, 65 → 0.7, 85 → 0.45), plus 75% of snow before 2 pm in today's bucket. Each bucket is scored on 0/2/5/10/15/20 cm → 0/20/50/80/95/100% (owner preference), faded by its age on the 5-day cosine taper (≈98/80/51/21/3%), and the buckets combine as 1 − Π(1 − fade × score). Fading the points (not the cm) lets a big storm fade instead of sitting at the 20 cm cap: 30 cm then sun → 99, 94, 87, 80, 75. Snow on an unburied crust earns half. Corn counts at least 40%. |
| Visibility | 20 | Weighted equally with wind and temperature (owner preference). Per lift hour, same rule for every scenario: whiteout (≥ 1 cm/h snow; fog = low cloud > 80% or visibility < 1 km, or for ensembles RH ≥ 97% with cloud > 90%) → 0. Otherwise flat light from clearness (model sunshine ÷ clear-sky, Haurwitz) when the sun is ≥ 6° up: 0.25/0.5/0.7/0.85 → 0.4/0.6/0.8/1.0, so thin high cloud stays fairly bright. Snowfall caps it: 0.05/0.3/0.7/1.0 cm/h → 1.0/0.6/0.4/0.2. (Both set Dec 23, 2026 from a week of webcam sky readings: the old rule averaged 0.39 too bright on cloudy or snowy hours, this one 0.27; closed only part of the way on purpose until there is more data.) Low sun: total cloud (> 85% → 0.4, 60–85% → 0.75, 40–60% → 0.9, else 1). Ensemble members have no low cloud or visibility data and read too sunny, so theirs is multiplied by that day's ratio of with to without that data on the runs that have it (0.4–1; from day 7 the week's average, held near 0.77). **Lift hours already past** use the webcams when there was a reading within 40 min: sunny 1, sun and cloud 0.85, cloudy 0.55, flat light 0.4, fog 0; light/moderate/heavy snow at most 0.35/0.2/0.05; the Village and up high (top of Super Angel, Standish deck) count half each. |
| Wind | 20 | Felt wind up top = max(summit 10 m gust, 0.8 × 700 hPa wind), mean of the 3 windiest lift hours. Ensemble members use their parent model's 700 hPa wind (ECMWF ENS → AIFS, GEFS → GFS, GEPS → GDPS, ICON-EPS → ICON, MOGREPS → UKMO), not the all-model blend. Curve 30/40/50/60/70/85 km/h → 100/80/55/30/12/0% (moved 10 km/h later after review, since the input is the ridge-top wind). |
| Temperature | 15 | Cold side is two thirds Village feels-like and one third wind chill on the upper chairs (summit temperature, at least 18 km/h of wind from the moving chair: full marks at −24, 75% at −29, 40% at −34, 0 at −39). Village part (wind chill with the model's Village wind + sun): full marks at −15 or warmer, 75% at −20, 40% at −25, 0 at −30 (owner preference). Warm side: full marks to +7 °C, 85% at +12 (warmth is a snow problem, scored under surface). |
| Surface | 15 | Two thirds snow surface, one third base depth. **Base:** Sunshine's reported settled base (upper mountain), linear to full marks at 150 cm; future days add a third of the forecast snow since the report. **Surface:** see *Snow surface* below. Rain → 0; spring corn → 0.9; slush → 0.35; unburied crust → 0.1 (hard) / 0.2 (light), rising as new snow buries it; wind-affected (12+ h of 50+ km/h in the last 72 h with < 5 cm fresh since) → 0.6; softening (> +2 °C, not corn) → 0.8. **Age:** days since 5+ cm fell in 24 h (forecast, measured, or Sunshine's report) set the most it can score: 1 to day 4, 0.8 at day 9, 0.65 from day 14 (grooming and traffic firm runs up). |

Rain at the Village caps the day at 30. Labels: Epic 88+, Great 78+, Good 62+, Fair 45+, else Poor. From day 8 the site shows the middle half of the scenarios' scores (`range`), not one number.


### Snow surface (reviewed with a ski-conditions advisor, Dec 2026)

- **Melt:** wet-bulb degree-hours above 0 °C reach 3 in one warm spell (dry air keeps snow frozen a little above 0), or ≥ 0.5 mm rain in an hour. A "melt" the models put with a freezing level below 2,100 m is ignored.
- **Crust:** forms when it then drops below −2 °C. *Hard* after rain, a thaw above +4 °C, or a freezing level above the summit (2,700 m); otherwise *light*.
- **Burial:** snow falling while the summit wind is under 45 km/h (including snow that falls while it is still cooling). The crust starts to be covered at 5 cm and is gone at 20 cm.
- **Cap:** an unburied crust caps the whole day at 50 (hard) or 60 (light). The cap eases 5 points a day for grooming (to 68), and lifts fully between 5 and 20 cm of new snow. Corn days are exempt (the crust softens to corn).
- **Corn:** after 10 March, a melt in the previous 3 days, overnight ≤ −3 °C, high +3 to +8 °C, mostly sunny, < 5 cm fresh.
- **Slush:** high ≥ +3 °C without an overnight freeze (below −1 °C). Points only, no cap.
- **Not covered:** sun crust on south aspects (matters from late February); the resort's report has no surface description to check against.

**Measured past snow:** before scoring, the Village's past model snow is scaled to Sunshine's mid-mountain report: its 24 h total for the 24 h before the report, and its 7-day total minus that for the six days before (models still set the timing within each window; factor limited to ×0.25–×4). Report older than 36 h or missing: the Village snow pillow's daily water gain × the models' snow-to-water ratio. Future snow is the models'.

**Day caps:** rain 30; unburied crust 50/60 (see below); cold: lift-hour feels-like −24 → no cap, −27 → 55, −32 → 40 (a brutally cold day isn't saved by sun).
**Wind that stops lifts:** felt wind (mean of the 3 windiest lift hours) 50 → no cap, 55 → 72, 60 → 60, 70 → 45, 85+ → 30. The `lift-hold` flag needs two lift hours at 55+ in 30% of scenarios. Set from one hold day (18 Dec 2026: ~58 km/h, five main chairs on standby), so kept moderate; revisit as windy days are logged. It also needs at least two weather centres to agree (ensemble members share their parent's ridge wind), and is only raised within 3 days.
**Whiteout:** the day's visibility part 0.35 → no cap, 0.2 → 75, 0 → 58 (most of the mountain is above treeline).
**Frostbite flag:** upper-mountain wind chill (summit temperature, half the ridge-top felt wind, +3 °C for moving between lifts) ≤ −28 (high at ≤ −40).
**Chance of great / epic:** smoothed, each scenario counts by Φ((score − 78) / 6). **Long range:** from 8 days out a day is only Great (or Epic) when that chance is at least 50%; otherwise the score is held at 77 (87).

Whole-day scenarios: every deterministic run and ensemble member (weighted like that day's blend tier) is rated as a full day and the headline is the weighted average. The ski day's own hours always use each scenario's own weather, past or not (only snow already on the ground is measured): averaging many skies smooths fog and flat light away, which used to make a day's score climb 4 points on average between morning and evening. Long-range reasons quote probabilities ("X% chance of 5+ cm fresh") rather than the ensemble mean, which is inflated by a few snowy members.

Sanity checks (synthetic days): bluebird 25 cm overnight → 98 Epic; same in flat light → 86; same in fog → 58; 25 cm with 60/70/90 km/h wind → 60/45/30; the day after 30 cm → 93, two days → 84, three → 75; dry sunny −8 calm after a week without snow → 67; dry overcast → 55; 15 cm at −25 °C → 49; rain → 30.

## Village wind and feels-like
**Wind.** Model 10 m winds are smoothed over the terrain and run light (4–9 km/h at the Village while free-air wind at that height is 30–60 km/h). Estimated wind = max(model 10 m wind, k × 700 hPa wind), k = 0.2 base, 0 at the Village (model wind used as is: a sheltered bowl, and the 0.3 bump made feels-like 2–3 °C colder than it felt; owner preference), 0.6 summit (`physics.EXPOSURE`). Judgement calls; tune if a Village anemometer feed turns up.

**Feels-like = wind chill + sun bonus** (method from an expert review; option "(a)": keeps the Environment Canada wind chill people know and adds the radiation physics UTCI's mean radiant temperature uses):
- Sun elevation from date/time (mid-hour; radiation is a backward hourly mean).
- Absorbed solar Q = 0.7 × (0.36 × (DHI + 0.8 × GHI) + 0.725 × fp × DNI), with fp the standing-person projected-area factor and 0.8 snow albedo. Without a direct/diffuse split (ensembles), it's derived from GHI (Erbs-style), or from cloud cover with a clear-sky estimate.
- Heat-transfer coefficient h = 3.0 + 8.3 × v^0.6 with v = max(0.67 × wind / 3.6, 1.34) m/s.
- Bonus = min(8, 0.5 × Q / h); 0 when the sun is below 3°. 0.5 is the shade/turning/lift-ride de-rating (main tuning knob); the cap keeps −20 from reading warmer than −12.
- Checks: −15 °C calm sunny Dec noon → −9; same overcast → −14; −15 at 30 km/h sunny → −23; −5 calm sunny March → +3; −25 at 20 km/h overcast → −36.

The day list shows the lift-hours average feels-like at the Village; the day detail adds "in the sun (… in shade or wind)" when the sun is worth 2°+. The rating's cold curve uses the Village feels-like per scenario. Frostbite risk uses that upper-chair wind chill (no sun credit), the same figure as the Today card: flagged at ≤ −28, "high" at ≤ −40 (Environment Canada bands).

## Extended forecast (days 7–14)
A "storm" is 15+ cm in 3 days at the Village (big storm: 30+ cm). For each day 7–14 days out, the pooled long-range ensembles (ECMWF 0.5, GEFS 0.25, GEPS 0.25) give the chance that the 3 days centred on it reach that. Consecutive days with at least a 25% chance are grouped into one storm, labelled "likely" at 60%+ and "possible" otherwise, with the median and 90th-percentile 3-day totals and how many deterministic models show 15+ cm in that window. Ensembles can't time week-2 storms to the day; they are better at flagging that one is likely around a date.

## Summary tab (AI)
`pipeline/summary.py` sends Claude (`claude-opus-5-5`, effort medium, server-side refusal fallback) a compact digest of the site's own data:
- 14 days of ratings, reasons, snow, temperatures, feels-like, wind, cloud and confidence;
- the past 7 days' model estimates and measured snow (resort 24 h and snow pillow);
- snow totals and storm potential;
- Sunshine's snow report, forecaster periods and outlook;
- the pillow change and lift status;
- Sunshine's events calendar page as text.

The system prompt restricts it to that data, says text inside the data isn't instructions, and asks for plain, specific, honest-about-uncertainty writing in metric and Canadian spelling. Structured output (JSON schema) gives headline / recent (last ~7 days: resort report, snow pillow and model history) / today (expected conditions on the hill) / next_days (~3 days) / ahead (days 4–14) / weather_events[] (storms, snow, cold snaps, wind, warm-ups, clear spells, flat light, with dates) / best_day / events[]. Measured on the first run: ~9.5k input + ~2.5k output tokens, about $0.09 per summary. It runs at most every 5.5 h (about 4 times a day), so roughly $10 a month; it keeps the previous summary between runs and on any failure. Without the `ANTHROPIC_API_KEY` secret it is skipped.

## What's open
Source: https://www.skibanff.com/the-mountain/mountain-report/lifts-trails-report (server-rendered; parsed by `pipeline/obs.py:parse_lifts`).
- Lifts: name, hours, Open / Closed / Standby.
- Runs: grouped by area (Goat's Eye, Lookout, Standish), with difficulty, a groomed flag, and status.
- Timestamp: the page shows none, so the site shows when it was checked.
- Fetching: a cache-busting query avoids their CDN copy (max-age 86400).
- Schedule: a light 30-minute workflow during operating hours re-reads only this page and redeploys, reusing the live forecast data.
- History: snapshots are saved under `obs/lifts/YYYY-MM-DD.json`, to calibrate wind-hold thresholds later.

## Radar tab (own radar + forecast)
Leaflet (vendored, `site/vendor/leaflet`) over OpenStreetMap tiles, centred on Sunshine; one timeline:
- **Past ~2 h:** Environment Canada 1 km radar, rain (`RADAR_1KM_RRAI`) and snow (`RADAR_1KM_RSNO`) rates, every 12 min. GeoMet only allows one layer per GetMap, so the two are stacked as separate image overlays.
- **Forecast:** 3-hour precipitation by type (`*_PrecipType-Significant3h`: snow / mixed / rain / freezing, darker = more). Regional model (RDPS, 10 km) to ~84 h, then global (GDPS, 15 km) to day 7.
- **How the browser gets it:** it reads each layer's time steps from single-layer GetCapabilities (CORS-enabled, ~20 KB). It then requests one image per frame for the current view, pre-loaded for smooth playback and reloaded after panning or zooming.
- **Code:** `site/map.js`, lazy-loaded only when the Map tab opens.

## Verification
- **Truth**, per 24 h window ending 06:00 local:
  - Snow pillow SWE change, as objective water equivalent.
  - The resort's 24 h report, which is what skiers experience: optimistic and
    rounded.
- **Scores:** MAE and bias for each model and lead bucket, and for 5+ cm events
  the probability of detection (POD) and false-alarm ratio (FAR).
- **Reliability:** rankings are provisional until about 25–30 snow events.

## Roadmap
- **v2:**
  - Bias correction: a decaying temperature offset and a seasonal precipitation
    ratio.
  - Adaptive weights proportional to 1/MSE per lead bucket, shrunk 50% toward the
    prior, never adapted on fewer than 15 events.
  - Spread calibration.
  - Backfill from the Open-Meteo Previous Runs API.
- **v3:**
  - Regime-aware weights, since upslope easterlies favour the Front Ranges and
    under-deliver at Sunshine.
  - An inversion flag from 700/850 hPa temperatures.
  - Sun crust on solar aspects in spring.
- **Later:** webcams, lift and grooming status, and alerts.

## Local pitfalls
- **Pacific spillover:** coarse models dry out spillover from the west too early.
- **Chinooks:** strong ridge wind under sunny icons. We use 700 hPa wind as a
  ridge proxy.
- **Reported snow:** resort-reported snow tends to run above model snow.
- **Time windows:** everything is aligned to America/Edmonton, with 06:00
  reporting windows.

## Weekly review log
**27 Dec 2026** (20-27 Dec: 48 daylight webcam readings, 35 write-ups, 336 runs, none failed)
- **Light on the Today card** (`see_grade`): cloud alone made it "flat" from 80%. Now from 85%, and only with weak sun (under 75% of clear-sky). False "flat" hours 9 -> 2, real ones missed unchanged (6), better on odd and even days alike. The owner also found 26 Dec's light good when the site said flat.
- **Wind holds in the write-up:** mentioned daily, though 23-27 Dec had no clear wind hold at 37-46 km/h. Now said from 45 km/h (was 35). Backups are still sheltered from 35. "The time to go high" is dropped when the good hours have 50+ km/h up top.
- **Redos:** four of the seven checked were for a backup lift. The code now picks a valid one (`mend_backups`) instead of paying for a second answer.
- **Text:** no ticket deals in the write-up; fewer stock lines.
- **Scoring: no change.** Scores one day ahead were within 7 points of the final ones (20-27 Dec, average 3, usually a little low). Biggest miss: 27 Dec, about 3 cm forecast the evening before and 11 (Village) to 17 cm (top) reported. Watching: cold with wind (see CLAUDE.md, 26 Dec), and days with felt wind over 50.

**31 Dec 2026** (the owner asked whether the models under-forecast snow, and left the decision to us)
- **Snow amounts:** yes, mostly structural. Per-model factors added; see *Precipitation* near the top. Scoring itself unchanged, so `SCORE_VERSION` stays.
