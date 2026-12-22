"""Archive forecast runs, collect observations, and verify models against them.

history/ (persisted on the `data` branch):
  runs/YYYY-MM/DDTHHMMZ.json   one snapshot per pipeline run (24 h windows ending 06:00)
  obs/resort.json              resort snow reports keyed by their "Updated" stamp
  obs/pillow.json              per-date SWE at 06:00 and gauge totals from the snow pillow
site/data/ (served):
  obs.json                     latest observations for the page
  verification.json            model scores
"""
import argparse
import datetime as dt
import glob
import json
import math
import os
import re
import sys
from zoneinfo import ZoneInfo

from . import lifts, obs, scorelog

TZ = ZoneInfo("America/Edmonton")

BUCKETS = [("1 day", 1, 1), ("2–3 days", 2, 3), ("4–6 days", 4, 6), ("7–10 days", 7, 10), ("11–15 days", 11, 15)]


def jload(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jsave(path, data, compact=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        if compact:
            json.dump(data, f, separators=(",", ":"))
        else:
            json.dump(data, f, indent=1)


def parse_updated(s):
    """'Saturday, December 12th, 2026 8:44 AM' -> datetime (naive local)."""
    if not s:
        return None
    s = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", s)
    for fmt in ("%A, %B %d, %Y %I:%M %p", "%B %d, %Y %I:%M %p"):
        try:
            return dt.datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return None


# ------------------------------------------------------------------ observations

def update_obs(hist):
    out = {"errors": {}}
    resort_db = jload(os.path.join(hist, "obs", "resort.json"), {})
    try:
        rep = obs.fetch_resort()
        upd = parse_updated(rep.get("updated"))
        if upd and (rep.get("upper") or rep.get("mid")):
            key = upd.strftime("%Y-%m-%dT%H:%M")
            resort_db[key] = {k: rep.get(k) for k in ("upper", "mid")}
            rep["updated_iso"] = key
        out["resort"] = rep
    except Exception as e:  # noqa: BLE001
        out["errors"]["resort"] = str(e)[:200]
    jsave(os.path.join(hist, "obs", "resort.json"), resort_db, compact=False)

    # Temperatures shown with Sunshine's webcams (on-mountain sensors): latest for the site,
    # every reading kept by month, for checking the forecast temperatures later
    try:
        temps = obs.fetch_webcam_temps()
        # On the page: Alberta time (unless Sunshine has fixed its clock)
        now_l = dt.datetime.now(TZ).replace(tzinfo=None)
        def local(ts):
            t = dt.datetime.fromisoformat(ts) + obs.SENSOR_LAG
            return t.strftime("%Y-%m-%dT%H:%M") if t <= now_l + dt.timedelta(minutes=5) else ts
        out["cam_temps"] = [{**x, "time": local(x["time"])} for x in temps]
        tpath = os.path.join(hist, "obs", "temps", f"{dt.date.today():%Y-%m}.json")
        tdb = jload(tpath, {})
        for x in temps:
            tdb.setdefault(f"{x['time']}|{x['elev_m']}", x["temp_c"])
        jsave(tpath, tdb)
    except Exception as e:  # noqa: BLE001
        out["errors"]["cam_temps"] = str(e)[:200]

    pillow_db = jload(os.path.join(hist, "obs", "pillow.json"), {})
    try:
        pl = obs.fetch_pillow()
        sw, pc = pl["swe"], pl["precip"]
        dates = sorted({t[:10] for t, _ in sw})
        for d in dates:
            v = obs.swe_at(sw, f"{d}T06:00")
            if v is None:
                continue
            rec = pillow_db.setdefault(d, {})
            rec["swe06"] = v
            # gauge total for the 24 h ending 06:00 on d
            end = dt.datetime.fromisoformat(f"{d}T06:00")
            start = end - dt.timedelta(hours=24)
            win = [x for t, x in pc if start < dt.datetime.fromisoformat(t) <= end]
            if len(win) >= 90:  # ~full day of 15-min values
                rec["gauge24"] = round(sum(win), 1)
        # Hourly SWE series (last 5 days) for the page
        hourly = {}
        for t, v in sw:
            hourly.setdefault(t[:13], []).append(v)
        series = [[h + ":00", round(sorted(vs)[len(vs) // 2], 1)] for h, vs in sorted(hourly.items())]
        last_t = sw[-1][0] if sw else None
        def swe_change(hours):
            if not sw:
                return None
            t_end = dt.datetime.fromisoformat(last_t)
            a = obs.swe_at(sw, (t_end - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M"))
            b = obs.swe_at(sw, last_t, window_h=0.5)
            return None if a is None or b is None else round(b - a, 1)
        out["pillow"] = {"station": pl["station"], "last": last_t, "swe_now": sw[-1][1] if sw else None,
                         "change": {f"h{h}": swe_change(h) for h in (24, 48, 72, 96)}, "series": series}
    except Exception as e:  # noqa: BLE001
        out["errors"]["pillow"] = str(e)[:200]
    for d in sorted(pillow_db):
        prev = (dt.date.fromisoformat(d) - dt.timedelta(days=1)).isoformat()
        if prev in pillow_db and "swe06" in pillow_db[prev] and "swe06" in pillow_db[d]:
            pillow_db[d]["swe_delta"] = round(pillow_db[d]["swe06"] - pillow_db[prev]["swe06"], 1)
    jsave(os.path.join(hist, "obs", "pillow.json"), pillow_db, compact=False)
    return out, resort_db, pillow_db


def truth_by_date(resort_db, pillow_db):
    """Per-date truth for the 24 h ending ~06:00 on that date."""
    truth = {}
    # Resort: last report of the morning (05:00-11:59) on date D. The 5 am one is a draft:
    # on 19 Dec 2026 it said 6 cm up top and the 7:48 report said 19.
    for key in sorted(resort_db):
        t = dt.datetime.fromisoformat(key)
        if not 5 <= t.hour < 12:
            continue
        d = key[:10]
        r = resort_db[key]
        up = (r.get("upper") or {}).get("h24")
        md = (r.get("mid") or {}).get("h24")
        if up is not None:
            truth.setdefault(d, {})["resort_h24"] = up
        if md is not None:
            truth.setdefault(d, {})["resort_mid_h24"] = md
    for d, rec in pillow_db.items():
        if "swe_delta" in rec:
            # Small negatives are settlement/noise; clamp at 0 for "new water"
            truth.setdefault(d, {})["swe_mm"] = max(0.0, rec["swe_delta"])
        if "gauge24" in rec:
            truth.setdefault(d, {})["gauge_mm"] = rec["gauge24"]
    return truth


# ------------------------------------------------------------------ verification

def archive_run(hist, site):
    snap_path = os.path.join(site, "data", "archive_snapshot.json")
    snap = jload(snap_path, None)
    if not snap:
        return None
    run = dt.datetime.strptime(snap["run_utc"], "%Y-%m-%dT%H:%M:%SZ")
    path = os.path.join(hist, "runs", run.strftime("%Y-%m"), run.strftime("%dT%H%MZ") + ".json")
    jsave(path, snap)
    os.remove(snap_path)
    return path


def lead_days(run_local, d):
    end = dt.datetime.fromisoformat(f"{d}T06:00")
    hrs = (end - dt.datetime.fromisoformat(run_local)).total_seconds() / 3600
    return max(1, math.ceil(hrs / 24))


def verify(hist, truth, point="mid"):
    runs = sorted(glob.glob(os.path.join(hist, "runs", "*", "*.json")))
    # samples[(source, date, lead)] = (run_local, snow, precip)  latest run wins
    samples = {}
    for path in runs:
        snap = jload(path, None)
        if not snap or point not in snap.get("points", {}):
            continue
        rl = snap["run_local"]
        P = snap["points"][point]
        sources = {"Blend": P.get("blend", {})}
        sources.update(P.get("models", {}))
        for src, days in sources.items():
            for d, vals in days.items():
                if d not in truth:
                    continue
                L = lead_days(rl, d)
                k = (src, d, L)
                if k not in samples or samples[k][0] < rl:
                    samples[k] = (rl, vals[0], vals[1])

    def stats(pairs):
        pairs = [(f, o) for f, o in pairs if f is not None and o is not None]
        if not pairs:
            return None
        err = [f - o for f, o in pairs]
        hits = sum(1 for f, o in pairs if f >= 5 and o >= 5)
        events = sum(1 for _, o in pairs if o >= 5)
        fcst_ev = sum(1 for f, _ in pairs if f >= 5)
        return {"n": len(pairs), "mae": round(sum(abs(e) for e in err) / len(err), 2),
                "bias": round(sum(err) / len(err), 2), "events": events,
                "pod": round(hits / events, 2) if events else None,
                "far": round((fcst_ev - hits) / fcst_ev, 2) if fcst_ev else None}

    scores = {"swe_mm": {}, "resort_cm": {}}
    for metric, tkey, idx in (("swe_mm", "swe_mm", 2), ("resort_cm", "resort_h24", 1)):
        by = {}
        for (src, d, L), v in samples.items():
            o = truth[d].get(tkey)
            if o is None:
                continue
            for name, lo, hi in BUCKETS:
                if lo <= L <= hi:
                    by.setdefault(src, {}).setdefault(name, []).append((v[idx], o))
        for src, bk in by.items():
            scores[metric][src] = {name: stats(pairs) for name, pairs in bk.items()}

    # Ranking: MAE over leads 1-3 days on SWE (objective), fall back to resort cm
    def rank(metric):
        rows = []
        for src, bk in scores[metric].items():
            pairs = [s for name, s in bk.items() if name in ("1 day", "2–3 days") and s]
            n = sum(s["n"] for s in pairs)
            if not n:
                continue
            mae = sum(s["mae"] * s["n"] for s in pairs) / n
            bias = sum(s["bias"] * s["n"] for s in pairs) / n
            rows.append({"source": src, "mae": round(mae, 2), "bias": round(bias, 2), "n": n})
        return sorted(rows, key=lambda r: r["mae"])

    return {"scores": scores, "ranking_swe": rank("swe_mm"), "ranking_resort": rank("resort_cm"),
            "n_runs": len(runs), "first_run": os.path.basename(runs[0]) if runs else None,
            "first_month": os.path.basename(os.path.dirname(runs[0])) if runs else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", default="history")
    ap.add_argument("--site", default="site")
    args = ap.parse_args()
    hist, site = args.history, args.site

    saved = archive_run(hist, site)
    print(f"archived: {saved}", file=sys.stderr)
    o, resort_db, pillow_db = update_obs(hist)
    lifts.update(hist, site)
    try:
        sstats = scorelog.update(hist, site)["current_method"]
        print(f"score history: {sstats.get('n_days')} days, mean {sstats.get('mean')}, sd {sstats.get('sd')}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001  score history must never break the run
        print(f"score history failed: {e}", file=sys.stderr)
    print(f"obs errors: {o['errors']}", file=sys.stderr)
    truth = truth_by_date(resort_db, pillow_db)
    v = verify(hist, truth)
    v["truth"] = [{"date": d, **truth[d]} for d in sorted(truth)][-30:]
    v["generated_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    o["generated_utc"] = v["generated_utc"]
    jsave(os.path.join(site, "data", "obs.json"), o)
    jsave(os.path.join(site, "data", "verification.json"), v)
    print(f"verification: {v['n_runs']} runs, {len(truth)} truth days, ranking {v['ranking_swe'][:3]}", file=sys.stderr)


if __name__ == "__main__":
    main()
