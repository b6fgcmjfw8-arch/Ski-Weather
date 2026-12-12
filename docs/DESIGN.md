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

## Day rating: fresh snow
Snow from the 96 h before 9 am, each hour weighted 1 − age/96: 100% just before 9 am, 75% a day old, 50% two days, 25% three days, 0% after four. The weighted total maps to points: 0 cm 0%, 5 cm 40%, 10 cm 70%, 20+ cm 100% of 35.

Whole-day scenarios: every deterministic run and ensemble member (weighted like that day's blend tier) is rated as a full day: fresh snow, ridge wind, flat light, temperature/wind chill and rain, with the lift-hold and rain caps applied per scenario. Past hours come from the blend. The headline score is the weighted average; P(80+), P(lift hold) and P(rain) are weighted shares. Ridge wind = max(10 m gust, 700 hPa wind); ensemble members lack 700 hPa wind and use the blended value (a fixed gust→ridge multiplier was tried and rejected: GFS's very low 10 m gusts made it triple realistic ECMWF gusts). Using medians instead under-scores later days, because the median of skewed snowfall is ~0 and sums of medians understate totals. The melt-freeze crust is still tracked on the blend.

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
