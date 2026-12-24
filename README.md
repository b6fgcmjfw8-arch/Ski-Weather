# Sunshine Village ski forecast

A personal, phone-first 14-day forecast for Banff Sunshine Village. It blends many
weather models, works at three elevations, rates each upcoming ski day, and keeps
score of which models are most accurate for this hill.

**Site:** served from GitHub Pages from `main`. It rebuilds every hour (see *Scheduling* below).

## What it does
- **Sources:** 12 deterministic models and 5 ensembles (161 members) via
  [Open-Meteo](https://open-meteo.com):
  - Deterministic: HRDPS 2.5 km, HRRR, RDPS, GDPS, ECMWF IFS 9 km, ECMWF AIFS,
    GFS, ICON, UKMO, Météo-France, JMA, CMA.
  - Ensembles: ECMWF ENS, GEFS, GEPS, ICON EPS, MOGREPS-G.
- **Elevation:** each model is queried at Base 1,660 m, Village 2,160 m and
  Summit 2,730 m. Rain/snow is split by wet-bulb temperature, and snow density
  (snow-to-liquid ratio) comes from the temperature at each elevation.
  Temperatures are corrected by what Sunshine's own sensors showed over the past week.
- **Blend:**
  - Days 0–2 weight the high-resolution models.
  - Days 3–6 mix global models and ensembles.
  - Days 7+ use ensembles only, with their spread widened.
  - The output is a weighted median, a p10–p90 range, chances of 5+ and 15+ cm,
    and a confidence level.
- **Day rating (0–100):** fresh snow 30 (last 5 days fading, plus snow during
  the day, reduced by wind); visibility and wind 20 each; temperature 15
  (temperature is two thirds feels-like at the Village, one third wind chill on
  the upper chairs); snow surface 15 (crust, corn, slush, rain, days since
  snow, base depth). Rain caps the day at 30; lift-stopping wind, whiteouts and
  deep cold cap it too. From day 8 the site shows a likely range. Epic 88+, Great 78+, Good 62+, Fair 45+. Details in
  `docs/DESIGN.md`.
- **Observations:**
  - Alberta Environment snow pillow 05BB803 at the Village (water equivalent).
  - The Sunshine snow report and the resort forecaster's text.
- **Summary tab:** a short plain-English summary written by Claude
  (`pipeline/summary.py`, model `claude-opus-5-5`). It covers the last week's
  snow, expected conditions today, the next few days, weather events ahead
  (storms, cold snaps, wind, warm-ups), the best day, and events from Sunshine's
  events calendar for the next 14 days. It's built only from the site's own
  data plus that calendar, regenerated about every 6 hours, and needs an
  `ANTHROPIC_API_KEY` repository secret; without it the tab says it isn't set
  up.
- **Mountain tab:** Sunshine's webcams, then lifts (hours and status) and runs (difficulty, groomed,
  open or closed) by area, from Sunshine's Lifts & Trails Report. Re-checked
  every 30 minutes, 7:05 am to 4:35 pm, by `.github/workflows/lifts.yml`. That job
  only reads the lifts page, not the weather models. Snapshots are saved on the
  `data` branch under `obs/lifts/` so wind-hold thresholds can be checked
  against what actually happened.
- **Verification:** every run is archived on the `data` branch and scored
  against the snow pillow (mm of water) and the resort's 24 h report (cm),
  by forecast lead time.

## Layout
- `config/resort.json`: points, models and blend weights.
- `pipeline/`: Python standard library only.
  - `build.py`: fetch, blend, rate, and write `site/data/forecast.json`.
  - `history.py`: archive runs, fetch observations, and score the models.
- `site/`: static page (vanilla JS, SVG charts, no build step).
- `.github/workflows/update.yml`: runs hourly, deploys to Pages and commits
  history to the `data` branch.

**Scheduling:** GitHub's own `schedule:` trigger never fired for this repository,
so both workflows are started by cron-job.org, which calls GitHub's
`workflow_dispatch` API (`POST /repos/b6fgcmjfw8-arch/Ski-Weather/actions/workflows/<file>/dispatches`,
body `{"ref":"main"}`) with a fine-grained token limited to this repository
(Actions: read and write). Forecast: minute 23 of every hour. Lifts: minutes 5
and 35, 07:00-16:59 America/Edmonton. The token expires after a year; renew it
in GitHub settings and paste the new one into both cron-job.org jobs.
- `docs/DESIGN.md`: the method and roadmap.
- **Today card:** `pipeline/today.py` works out the ski day hour by hour in code (snow, when it stops, cloud, visibility, wind, wind chill), corrected by the webcam. From 4:15 pm it covers the next day. Writes `site/data/today.json`.
- **Suggested runs:** `pipeline/plan.py` lists the open runs that suit each level, the light and the wind, from `config/terrain.json` (run facts) and `config/sun.json` (direct-sun hours, made by `tools/sun_table.py`). Goat's Eye goes in the morning on powder and busy days, the heated chairs come first when it is very cold and calm, and intermediates get at least one recently groomed run per stop (`preferences()`). Claude picks from that list in `pipeline/summary.py`; every pick is checked before it is published. Written at about 6:23, 9:23, 12:23, 16:23 and 21:23, and when alerts change, a planned lift goes down, a main lift opens, the day's groomed list comes in late, or the new snow (3+ cm on the day, 5+ cm the day before) or day score (10+ points) moves (at most 8 a day; see `due()`).
- **Grooming history:** `pipeline/lifts.py` saves each day's groomed list to `obs/groomed_days.json` on the data branch (from 21 Dec 2026). Runs show when they were last groomed, and the planner gets the snow since then.
- **Weather alerts:** `pipeline/alerts.py` checks Environment Canada's alerts (MSC GeoMet `weather-alerts` API) every run, keeps warnings, watches, advisories and special weather statements whose zone covers Sunshine Village or Banff, and writes `site/data/alerts.json`. Shown as a banner at the top of the Summary page and passed to the AI summary.
- **Road conditions:** `pipeline/roads.py` reads 511 Alberta (secret `ALBERTA_511_KEY`, two calls a run) for Highway 1 from Calgary's west edge to the Sunshine turnoff and for Sunshine Road, and writes one sentence plus any closure, travel advisory or fresh incident to `site/data/roads.json`. From mid-afternoon to 9 am it adds forecast snow of 3+ cm. It reports conditions, never whether it is safe to drive. No AI cost.
- **Webcam readings (Claude):** `pipeline/cams.py` sends Sunshine webcam images to Claude Opus 5.5 (structured JSON out). Hourly: the Storm Board (new snow since it is cleared at 3 pm) and, in daylight, the Village and the high cams at the top of Super Angel and the Standish deck (sky, flat light, fog, snowing, blowing snow), plus Mount Assiniboine three times a day. Every 30 min from 8:30 am to 4:15 pm (lifts job), plus :23 past the hour at key times (`KEY_TIMES`: mid-morning and early afternoon): Goat's Eye and Strawberry / Standish load cams (people in line), the Jackrabbit unload cam (how full the chairs arrive, skiers in view: busyness of the Jackrabbit / Wolverine area), and the Village overview cam (people in view). Each lines reading also carries an overall busyness 1-10; obs/crowds/daily.json keeps one record per day with conditions. Readings go to `obs/cams/` on the `data` branch; `site/data/cams.json` has the latest readings, crowd patterns and the running cost. The lines job also reads the light at the Village and Goat's Eye base and whether chairs look stopped. Light and snowfall set today's visibility score for hours already past and the "Webcams" line on the Today card; blowing snow and stopped chairs are only logged for now. `--try-out` prints a reading of every camera without saving.
- **Score history:** every run records each date's score before lifts open (and how it was forecast 1–15 days out) in `scores/log.json` on the `data` branch, tagged with `SCORE_VERSION`. `site/data/score_stats.json` summarises the spread (labels, histogram, parts, forecast drift) for the current method.

## Run locally
```
python -m pipeline.build --save-raw raw
python -m pipeline.history --history history --site site
cd site && python -m http.server
```

Data: Open-Meteo (CC BY 4.0) and the national weather services behind it;
Alberta Environment and Protected Areas (provisional data); Banff Sunshine
Village. This is a personal tool, not an official forecast.
