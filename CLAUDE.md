# Sunshine Village ski site: notes for future sessions

- `README.md`: how the site runs. `docs/DESIGN.md`: how scores and forecasts work.
- `docs/RUN_KNOWLEDGE.md`: what skiers recommend by level, conditions and time of day, with sources (Dec 2026). Read it before changing the Suggested runs or `config/terrain.json`. Add new findings there with a source and date.
- Suggested runs card: the owner wants run names only, under Morning and Afternoon. No times, lunch, directions or reasons.
- Update times: the owner lets you adjust when things update as the data shows better times (Dec 24, 2026). Write-up times and triggers are in `due()` in `pipeline/summary.py`, crowd checks in `KEY_TIMES` in `pipeline/cams.py`. The run schedule itself is on cron-job.org, which only the owner can change: ask.
- Scoring and the Conditions text: the owner wants both adjusted over time as we learn more (Dec 24, 2026). Go by evidence over several days, in small steps, tested before and after on saved data; bump `SCORE_VERSION`, note it in `docs/DESIGN.md` and tell the owner. Ask first before changing what the owner chose (points per part, base full at 150 cm, 5-day snow taper, how snow amounts score) or anything that moves typical day scores by more than about 5 points.
- Lift holds when tuning wind: "Standby" doesn't always mean wind. Dec 25, 2026: Goat's Eye was on standby 9:35 to about 12:05 with only about 35 km/h felt up top, the other upper chairs running, and more wind once it had opened. Cause unknown; don't count it as a wind hold.
