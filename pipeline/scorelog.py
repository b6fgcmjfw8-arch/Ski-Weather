"""Score history: what each day scored, so we can see the spread over a season.

Every hourly run records, per date:
  - "day_of": the last score computed before lifts open (09:00) on that day, with its
    parts and label: the score you would have used that morning;
  - "final": the last score computed on that day (with the hours already past);
  - "leads": the latest score seen at each lead (1..15 days out), to see how forecasts
    drift as the day approaches.
Each entry carries SCORE_VERSION so changes to the method can be told apart.

Files: HISTORY/scores/log.json (all dates) and SITE/data/score_stats.json (summary).
"""
import datetime as dt
import json
import os
import statistics as st

from . import score

LABELS = [lbl for _, lbl in score.LABELS]


def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, data, compact=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, separators=(",", ":")) if compact else json.dump(data, f, indent=1)


def _entry(r, gen):
    return {"score": r["score"], "label": r["label"], "p_great": r.get("p_great"),
            "parts": r.get("parts"), "at": gen, "v": score.SCORE_VERSION,
            # the day's weather, for relating crowds (and anything else) to conditions
            "wx": {k: r.get(k) for k in ("t_lift", "feels_like", "wind_felt", "snow_24h", "overnight_cm", "fresh_cm", "during_cm", "p_hold", "snow_age_d", "from_cams_h")}}


def record(log, forecast):
    gen = forecast.get("generated_local") or ""
    for d in forecast.get("days", []):
        r = d.get("rating")
        if not r:
            continue
        e = log.setdefault(d["date"], {})
        lead = d.get("lead")
        if lead == 0:
            if gen < f"{d['date']}T09:00":
                e["day_of"] = _entry(r, gen)
            e["final"] = _entry(r, gen)
        elif lead is not None and lead > 0:
            e.setdefault("leads", {})[str(lead)] = {"score": r["score"], "label": r["label"], "at": gen}
    return log


def summarise(log, version=None):
    days = sorted(d for d, e in log.items() if "day_of" in e and (version is None or e["day_of"].get("v") == version))
    s = [log[d]["day_of"]["score"] for d in days]
    out = {"version": version, "n_days": len(s), "first": days[0] if days else None, "last": days[-1] if days else None}
    if not s:
        return out
    out.update({
        "mean": round(st.mean(s), 1), "sd": round(st.pstdev(s), 1), "min": min(s), "max": max(s),
        "labels": {lbl: sum(1 for d in days if log[d]["day_of"]["label"] == lbl) for lbl in LABELS},
        "histogram": {f"{b}-{b + 9 + (b == 90)}": sum(1 for x in s if b <= x <= b + 9 + (b == 90)) for b in range(0, 100, 10)},
        "parts_mean": {k: round(st.mean(log[d]["day_of"]["parts"][k] for d in days), 2)
                       for k in ("fresh", "wind", "vis", "temp", "surface")},
        "parts_sd": {k: round(st.pstdev(log[d]["day_of"]["parts"][k] for d in days), 2)
                     for k in ("fresh", "wind", "vis", "temp", "surface")},
    })
    # Forecast drift: mean absolute difference between the score N days out and the day-of score
    drift = {}
    for lead in ("1", "3", "7", "10", "14"):
        diffs = [log[d]["leads"][lead]["score"] - log[d]["day_of"]["score"] for d in days
                 if lead in log[d].get("leads", {})]
        if diffs:
            drift[lead] = {"n": len(diffs), "mean": round(st.mean(diffs), 1),
                           "mae": round(st.mean(abs(x) for x in diffs), 1)}
    out["forecast_drift"] = drift
    out["recent"] = [{"date": d, **{k: log[d]["day_of"][k] for k in ("score", "label")}} for d in days[-30:]]
    return out


def update(hist, site):
    path = os.path.join(hist, "scores", "log.json")
    log = _load(path, {})
    fc = _load(os.path.join(site, "data", "forecast.json"), None)
    if fc:
        record(log, fc)
        _save(path, log, compact=False)
    stats = {"generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "current_method": summarise(log, score.SCORE_VERSION), "all_methods": summarise(log)}
    _save(os.path.join(site, "data", "score_stats.json"), stats)
    return stats
