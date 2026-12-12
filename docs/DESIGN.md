# Design notes

## Precision by lead time
- **Days 0–3:** 3-hour blocks.
- **Days 4–7:** daily totals with a range.
- **Days 8–14:** probabilities (chance of 5+ cm) plus a temperature trend.

Exact cm at day 12 would be false precision.

## Elevation
- **Temperature:** Open-Meteo's `elevation` parameter applies a lapse-rate
  correction. It breaks down in Arctic inversions; see the v2 inversion flag.
- **Precipitation** is not adjusted for elevation. Each point uses its own grid
  cell, and the coarse global models under-do orographic snow on the
  Continental Divide.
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
Comfort-and-conditions score for a recreational skier at the Village, lift hours 9–16. Reviewed by an expert pass (Fable) and the owner; wind is about comfort, not lift holds.

| Part | Points | Rule |
|---|---|---|
| Fresh snow | 35 | Snow of the last 96 h before 9 am, each hour weighted 1 − age/96, plus 75% of snow falling before 2 pm. Multiplied by a wind factor (45 km/h → 1, 65 → 0.7, 85 → 0.45: wind-scoured/packed snow). 0/5/10/20/30 cm → 0/25/50/85/100%. A clean spring corn cycle counts at least 40%. |
| Wind | 20 | Felt wind up top = max(summit 10 m gust, 0.8 × 700 hPa wind), mean of the 3 windiest lift hours. 25/40/55/70/90 km/h → 100/75/45/20/0%. No lift-hold cap; 100+ km/h for 2+ hours only adds an informational flag. |
| Visibility | 15 | Graded per hour: fog / low cloud > 80% / heavy snow ≥ 1 cm/h → 0.3; cloud > 85% → 0.65; 40–85% → 0.9; clearer → 1.0. |
| Temperature | 15 | Cold side uses feels-like (wind chill from Village temperature and max(summit 10 m wind, 0.6 × 700 hPa wind)): −15 → 100%, −25 → 70%, −32 → 30%, −40 → 0. Warm side uses actual temperature: −2 → 100%, 0 → 80%, +5 → 60%. |
| Surface | 15 | Rain → 0; spring corn (overnight ≤ −3 °C, day max 0 to +7 °C, mostly sunny) → 0.9; slush (no overnight freeze) → 0.35; unburied melt-freeze crust → 0.1–0.2 (partial credit as new snow buries it); softening → 0.6. |

Rain at the Village caps the day at 30. Labels: Epic 88+, Great 78+, Good 62+, Fair 45+, else Poor. "% great" is the share of scenarios scoring 78+.

Whole-day scenarios: every deterministic run and ensemble member (weighted like that day's blend tier) is rated as a full day and the headline is the weighted average. Past hours come from the blend. Ensemble members lack 700 hPa wind and use the blended value. Long-range reasons quote probabilities ("X% chance of 5+ cm fresh") rather than the ensemble mean, which is inflated by a few snowy members.

Sanity checks (synthetic days): bluebird 25 cm overnight → 96 Epic; same but overcast → 91; 25 cm with 70 km/h wind → 70; snowing 15 cm all day → 68; dry sunny −8 calm → 65; sunny −25 calm → 53; −15 with 45 km/h → 53; spring corn → 76; slush → 49; rain → 30.

## Village wind and feels-like
Model 10 m winds are smoothed over the terrain and run light (4–9 km/h at the Village while free-air wind at that height is 30–60 km/h). Estimated wind at each point = max(model 10 m wind, k × 700 hPa wind) with exposure k = 0.2 base, 0.3 Village (partly sheltered bowl), 0.6 summit. These are judgement calls to tune if a Village anemometer feed turns up. Feels-like = Environment Canada wind chill from that point's temperature and estimated wind. The day list shows the coldest feels-like at the Village during lift hours. The rating's temperature part still uses upper-mountain exposure (summit wind), since that's what you feel on the lifts.

## Extended forecast (days 7–14)
A "storm" is 15+ cm in 3 days at the Village (big storm: 30+ cm). For each day 7–14 days out, the pooled long-range ensembles (ECMWF 0.5, GEFS 0.25, GEPS 0.25) give the chance that the 3 days centred on it reach that. Consecutive days with at least a 25% chance are grouped into one storm, labelled "likely" at 60%+ and "possible" otherwise, with the median and 90th-percentile 3-day totals and how many deterministic models show 15+ cm in that window. Ensembles can't time week-2 storms to the day; they are better at flagging that one is likely around a date.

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
