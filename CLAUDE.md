# Sunshine Village ski site: notes for future sessions

- `README.md`: how the site runs. `docs/DESIGN.md`: how scores and forecasts work.
- `docs/RUN_KNOWLEDGE.md`: what skiers recommend by level, conditions and time of day, with sources (Dec 2026). Read it before changing the Suggested runs or `config/terrain.json`. Add new findings there with a source and date.
- Suggested runs card: the owner wants run names only, under Morning and Afternoon. No times, lunch, directions or reasons.
- Update times: the owner lets you adjust when things update as the data shows better times (Dec 24, 2026). Write-up times and triggers are in `due()` in `pipeline/summary.py`, crowd checks in `KEY_TIMES` in `pipeline/cams.py`. The run schedule itself is on cron-job.org, which only the owner can change: ask.
