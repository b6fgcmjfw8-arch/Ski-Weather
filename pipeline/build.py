"""Fetch all sources and build site/data/forecast.json.

Usage:
  python -m pipeline.build                 # live fetch
  python -m pipeline.build --raw DIR       # reuse raw JSON dumps (dev)
  python -m pipeline.build --save-raw DIR  # also dump raw responses
"""
import argparse
import datetime as dt
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

from . import blend, cams, history, obs, om, physics, score

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_config():
    with open(os.path.join(ROOT, "config", "resort.json")) as f:
        return json.load(f)


# ---------------------------------------------------------------- fetching

def fetch_all(cfg, raw_dir=None, save_raw=None, cache_dir=None, now_utc=None, max_age_h=18):
    """Fetch every model. On failure fall back to the last good copy in cache_dir.

    Returns det, ens, errors, stale where stale maps model key -> fetched_utc of
    the cached copy that was used instead of fresh data.
    """
    pts, tz = cfg["points"], cfg["timezone"]
    det, ens, errors, stale = {}, {}, {}, {}
    daily_limited = {"det": False, "ens": False}

    def load_or_fetch(kind, mid):
        fname = f"{kind}_{mid}.json"
        if raw_dir:
            path = os.path.join(raw_dir, fname)
            if not os.path.exists(path):
                raise RuntimeError("no raw dump")
            with open(path) as f:
                return json.load(f)
        if daily_limited[kind]:
            raise om.DailyLimit("skipped: daily limit already hit this run")
        try:
            if kind == "det":
                data = om.fetch_deterministic(mid, pts, tz)
            else:
                data = om.fetch_ensemble(mid, pts, tz)
        except om.DailyLimit:
            daily_limited[kind] = True
            raise
        for d in (save_raw, cache_dir):
            if d:
                os.makedirs(d, exist_ok=True)
                with open(os.path.join(d, fname), "w") as f:
                    json.dump({"fetched_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "data": data}
                              if d == cache_dir else data, f)
        return data

    def from_cache(kind, mid):
        if not cache_dir:
            return None
        path = os.path.join(cache_dir, f"{kind}_{mid}.json")
        try:
            with open(path) as f:
                c = json.load(f)
            t = dt.datetime.strptime(c["fetched_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
            if (now_utc - t).total_seconds() <= max_age_h * 3600:
                return c["fetched_utc"], c["data"]
        except (OSError, ValueError, KeyError):
            pass
        return None

    jobs = [("det", m["id"]) for m in cfg["deterministic_models"]] + \
           [("ens", m["id"]) for m in cfg["ensemble_models"]]
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(load_or_fetch, k, m): (k, m) for k, m in jobs}
        for fut, (k, m) in futs.items():
            try:
                data = fut.result()
            except Exception as e:  # noqa: BLE001
                errors[f"{k}:{m}"] = str(e)[:200]
                c = from_cache(k, m)
                if not c:
                    continue
                stale[f"{k}:{m}"], data = c
            (det if k == "det" else ens)[m] = data
    return det, ens, errors, stale


# ---------------------------------------------------------------- helpers

def r1(x):
    return None if x is None else round(x, 1)


def r0(x):
    return None if x is None else int(round(x))


def wmean(pairs):
    pairs = [(v, w) for v, w in pairs if v is not None and w > 0]
    tw = sum(w for _, w in pairs)
    return sum(v * w for v, w in pairs) / tw if tw else None


def day_sum(arr, idxs, min_cov=20):
    vals = [arr[i] for i in idxs if i < len(arr) and arr[i] is not None]
    if len(vals) < min(min_cov, len(idxs)):
        return None
    return sum(vals)


# ---------------------------------------------------------------- main build

# Deterministic model each ensemble comes from, for its 700 hPa wind (ECMWF: the AIFS
# run, as Open-Meteo gives IFS no pressure-level wind). Gaps fall back to the blend.
ENS_PARENT = {"ecmwf_ifs025": "ecmwf_aifs025_single", "gfs_seamless": "gfs_global", "gem_global": "gem_global",
              "icon_seamless": "icon_seamless", "ukmo_global_ensemble_20km": "ukmo_seamless"}


REPORT_MAX_DAYS = 10     # an older snow report says nothing about the base or the snow now


def resort_report(hist_dir="history", now_local=None):
    """The latest report, unless it's too old to go by."""
    rep = _resort_report(hist_dir)
    if rep and now_local and rep.get("at") and rep["at"] < (now_local - dt.timedelta(days=REPORT_MAX_DAYS)).strftime("%Y-%m-%dT%H:%M"):
        print(f"resort report from {rep['at']} is too old: ignored", file=sys.stderr)
        return None
    return rep


def _resort_report(hist_dir="history"):
    """Sunshine's snow report: {"at" (local ISO), "source", "upper": {...}, "mid": {...}}.

    Fresh scrape first; if that fails, the last report saved on the data branch.
    """
    try:
        rep = obs.fetch_resort()
        upd = history.parse_updated(rep.get("updated"))
        if upd and (rep.get("upper") or rep.get("mid")):
            return {"at": upd.strftime("%Y-%m-%dT%H:%M"), "source": "report",
                    "upper": rep.get("upper") or {}, "mid": rep.get("mid") or {}}
    except Exception as e:  # noqa: BLE001
        print(f"resort report unavailable ({e})", file=sys.stderr)
    try:
        with open(os.path.join(hist_dir, "obs", "resort.json")) as f:
            db = json.load(f)
        if db:
            key = max(db)
            return {"at": key, "source": "history", "upper": db[key].get("upper") or {}, "mid": db[key].get("mid") or {}}
    except (OSError, ValueError):
        pass
    return None


def base_from(report):
    """Settled base depth (upper mountain, else mid) from the report."""
    if not report:
        return None
    b = (report.get("upper") or {}).get("base") or (report.get("mid") or {}).get("base")
    return {"cm": b, "at": report.get("at"), "source": report.get("source")} if b else None


def last_snow_day(report, hist_dir="history"):
    """Local ISO time of the latest snow report with 5+ cm in 24 h at the Village, or None."""
    try:
        with open(os.path.join(hist_dir, "obs", "resort.json")) as f:
            db = json.load(f)
    except (OSError, ValueError):
        db = {}
    if report and report.get("at"):
        db = {**db, report["at"][:16]: report}
    return max((k for k, v in db.items() if ((v.get("mid") or {}).get("h24") or 0) >= score.SNOW_DAY_CM), default=None)


def load_sensors(hist_dir, now_utc):
    """Sunshine's on-mountain temperatures of the last week: [(local time, elevation m, C)]."""
    out, tz = [], ZoneInfo("America/Edmonton")
    now_l = now_utc.astimezone(tz).replace(tzinfo=None)
    for back in (7, 0):
        p = os.path.join(hist_dir, "obs", "temps", f"{(now_l - dt.timedelta(days=back)):%Y-%m}.json")
        try:
            with open(p) as f:
                db = json.load(f)
        except (OSError, ValueError):
            continue
        for k, v in db.items():
            ts, elev = k.split("|")
            t = dt.datetime.fromisoformat(ts) + obs.SENSOR_LAG
            if now_l - dt.timedelta(days=7) <= t <= now_l + dt.timedelta(minutes=5):
                out.append((t, int(elev), v))
    return sorted(set(out))


TEMP_FIX_MAX = 2.5           # C: a bigger gap than this is more likely a bad sensor
VILLAGE_SENSORS, TOP_SENSORS = (2050, 2150), (2550, 2800)


def temp_lean(sensors, hourly, tindex, elev):
    """How much warmer (+) or colder the mountain has been than the forecast this past week, by
    point: {"base", "mid", "summit"}. Each hour counts once, and few days of readings count for less."""
    pts = sorted(((elev[p], p) for p in hourly))
    def model(t, z):
        i, f = tindex.get(t.strftime("%Y-%m-%dT%H:00")), t.minute / 60
        if i is None:
            return None
        v = []
        for e, p in pts:
            a = hourly[p]["temp"]
            if i + 1 >= len(a) or a[i] is None or a[i + 1] is None:
                return None
            v.append((e, a[i] * (1 - f) + a[i + 1] * f))
        for (z0, t0), (z1, t1) in zip(v, v[1:]):
            if z <= z1 or z1 == v[-1][0]:
                return t0 + (t1 - t0) * (z - z0) / (z1 - z0)
        return v[0][1]
    def lean(lo, hi):
        by = {}
        for t, z, v in sensors or []:
            m = model(t, z) if lo <= z <= hi else None
            if m is not None and abs(v - m) < 12:      # further off is a broken sensor
                by.setdefault((z, t.strftime("%Y-%m-%dT%H")), []).append(v - m)
        days = {k[1][:10] for k in by}
        if len({k[1] for k in by}) < 24 or len(days) < 3:
            return 0.0
        at = {}
        for (z, _), x in by.items():
            at.setdefault(z, []).append(sum(x) / len(x))
        mids = sorted(sorted(x)[len(x) // 2] for x in at.values())   # each sensor's usual gap
        v = mids[len(mids) // 2] * len(days) / (len(days) + 1)
        return round(max(-TEMP_FIX_MAX, min(TEMP_FIX_MAX, v)), 1)
    low, top = lean(*VILLAGE_SENSORS), lean(*TOP_SENSORS)
    return {p: top if p == pts[-1][1] else low for _, p in pts}


def load_pillow(hist_dir="history"):
    try:
        with open(os.path.join(hist_dir, "obs", "pillow.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def observed_snow(H, times, report, pillow, now_i, max_age_h=36):
    """Replace past model snow at the Village with what was measured.

    The resort's mid-mountain report sets the amounts: its 24 h total for the 24 h before
    the report, and its 7-day total minus that for the six days before. The models keep
    deciding *when* it fell inside each window (they are scaled, not replaced). With no
    usable report, the Village snow pillow's daily water gain (06:00 to 06:00) is used,
    turned into snow with the models' own snow-to-water ratio. Returns what was done.
    """
    snow, precip = H["snow"], H.get("precip") or H["snow"]
    idx = {t: i for i, t in enumerate(times)}

    def scale(lo, hi, target):
        lo, hi = max(0, lo), min(hi, len(snow))
        if hi <= lo or target is None:
            return None
        m = sum(snow[i] or 0 for i in range(lo, hi))
        if m >= 0.5:
            f = max(0.25, min(4.0, target / m))
            for i in range(lo, hi):
                snow[i] = (snow[i] or 0) * f
        else:
            for i in range(lo, hi):
                snow[i] = target / (hi - lo)
        return round(m, 1)

    rep = (report or {}).get("mid") or {}
    at = (report or {}).get("at")
    r_i = idx.get(f"{at[:13]}:00") if at else None
    if r_i is not None and rep.get("h24") is not None and now_i - r_i <= max_age_h:
        h24, d7 = rep.get("h24"), rep.get("d7")
        m24 = scale(r_i - 23, r_i + 1, h24)
        mrest = scale(r_i - 24 * 7 + 1, r_i - 23, None if d7 is None else max(0.0, d7 - h24))
        return {"source": "resort", "at": at, "h24": h24, "d7": d7, "model_h24": m24, "model_rest": mrest}
    if pillow:
        done = []
        for day, v in sorted(pillow.items())[-6:]:
            i6 = idx.get(f"{day}T06:00")
            dswe = v.get("swe_delta")
            if i6 is None or dswe is None or i6 > now_i:
                continue
            lo = i6 - 23
            ms = sum(snow[i] or 0 for i in range(max(0, lo), i6 + 1))
            mp = sum(precip[i] or 0 for i in range(max(0, lo), i6 + 1))
            ratio = ms / mp if mp > 0.5 else 1.0
            scale(lo, i6 + 1, max(0.0, dswe) * ratio)
            done.append(day)
        if done:
            return {"source": "pillow", "days": done}
    return None


def build(cfg, det_raw, ens_raw, errors, now_utc, stale=None, base=None, report=None, pillow=None,
          last_snow=None, cam_readings=None, sensors=None):
    stale = stale or {}
    tz = ZoneInfo(cfg["timezone"])
    now_local = now_utc.astimezone(tz)
    pts = [p["key"] for p in cfg["points"]]
    wcfg = cfg["weights"]
    lift0, lift1 = cfg["lift_hours"]

    # Master time axis from the first deterministic model that returned.
    det_models = [m for m in cfg["deterministic_models"] if m["id"] in det_raw]
    ens_models = [m for m in cfg["ensemble_models"] if m["id"] in ens_raw]
    if not det_models:
        raise RuntimeError(f"No deterministic models available: {errors}")
    fresh = [m for m in det_models if f"det:{m['id']}" not in stale] or det_models
    times = det_raw[fresh[0]["id"]][pts[0]]["time"]
    T = len(times)
    tindex = {t: i for i, t in enumerate(times)}
    now_key = now_local.strftime("%Y-%m-%dT%H:00")
    now_i = tindex.get(now_key, 0)
    today = now_local.date()

    # Derived per-model hourly series ----------------------------------
    det = {}  # det[model][pt] -> derived dict aligned to master axis
    for m in det_models:
        det[m["id"]] = {}
        for p in pts:
            d = blend.derive_hourly(det_raw[m["id"]][p])
            if d["time"] != times:  # re-align defensively
                al = {}
                for k, arr in d.items():
                    if k == "time":
                        continue
                    a = [None] * T
                    for t, v in zip(d["time"], arr):
                        if t in tindex:
                            a[tindex[t]] = v
                    al[k] = a
                d = al
            det[m["id"]][p] = d

    ens = {}  # ens[model][pt] -> list of member dicts on master axis
    for m in ens_models:
        ens[m["id"]] = {}
        for p in pts:
            raw = ens_raw[m["id"]][p]
            idx = [tindex.get(t) for t in raw["time"]]
            mlist = []
            for mem in raw["members"]:
                n = len(raw["time"])
                tt = mem.get("temperature_2m") or [None] * n
                rh = mem.get("relative_humidity_2m") or [None] * n
                pr = mem.get("precipitation") or [None] * n
                wd = mem.get("wind_speed_10m") or [None] * n
                out = {k: [None] * T for k in ("temp", "snow", "rain", "precip", "gust", "wind", "cloud", "fzl", "ghi")}
                for j, i in enumerate(idx):
                    if i is None:
                        continue
                    s, r = physics.partition(pr[j], tt[j], rh[j], wd[j])
                    out["temp"][i], out["snow"][i], out["rain"][i], out["precip"][i] = tt[j], s, r, pr[j]
                    out["wind"][i] = wd[j]
                    for src, dst in (("wind_gusts_10m", "gust"), ("cloud_cover", "cloud"), ("freezing_level_height", "fzl"),
                                     ("shortwave_radiation", "ghi")):
                        arr = mem.get(src)
                        if arr:
                            out[dst][i] = arr[j]
                mlist.append(out)
            ens[m["id"]][p] = mlist

    # Coarse models miss much of the snow the Divide wrings out: scale each by its own factor.
    # Before anything is blended or counted, so amounts, chances and scores all agree.
    fix = cfg.get("snow_fix") or {}
    for p in [q for q in pts if q in fix.get("points", ())]:
        runs = [(det[m][p], f) for m, f in fix.get("det", {}).items() if m in det]
        runs += [(mm, f) for e, f in fix.get("ens", {}).items() if e in ens for mm in ens[e][p]]
        for run, f in runs:
            for k in ("precip", "snow", "rain"):
                run[k] = [None if v is None else v * f for v in run[k]]

    # Day structure ------------------------------------------------------
    dates = sorted({t[:10] for t in times})
    day_idx = {d: [i for i, t in enumerate(times) if t.startswith(d)] for d in dates}

    def lead_of(dstr):
        return (dt.date.fromisoformat(dstr) - today).days

    def tier_of_hour(i):
        return blend.tier_for_lead(max(0, lead_of(times[i][:10])), wcfg)

    # Weights per tier, restricted to available models
    def det_w(tier):
        return blend.normalise({k: v for k, v in wcfg[tier]["det"].items() if k in det})

    def ens_w(tier):
        return blend.normalise({k: v for k, v in wcfg[tier]["ens"].items() if k in ens})

    # Daily snow/rain distribution per point ---------------------------
    daily_dist = {p: {} for p in pts}   # [p][date] -> stats
    model_daily = {p: {} for p in pts}  # [p][date] -> {model: snow}
    ens_daily = {p: {} for p in pts}    # [p][date] -> {ensmodel: {p10,p50,p90}}
    for p in pts:
        for d in dates:
            idxs = day_idx[d]
            lead = lead_of(d)
            tier = blend.tier_for_lead(max(0, lead), wcfg)
            share = wcfg[tier]["det_share"]
            dw, ew = det_w(tier), ens_w(tier)
            pool_s, pool_r, md = [], [], {}
            for mid, dd in det.items():
                s = day_sum(dd[p]["snow"], idxs)
                r = day_sum(dd[p]["rain"], idxs)
                md[mid] = r1(s)
                if s is not None and mid in dw and share > 0:
                    pool_s.append([s, dw[mid]])
                    pool_r.append([r, dw[mid]])
            # Renormalise det weights over models actually present that day
            det_tot = sum(w for _, w in pool_s)
            for pair in pool_s + pool_r:
                pair[1] = pair[1] / det_tot * share if det_tot else 0
            ens_pairs_s, ens_pairs_r, ed = [], [], {}
            present = {}
            for eid, mems in ens.items():
                vals = [(day_sum(mm["snow"], idxs), day_sum(mm["rain"], idxs)) for mm in mems[p]]
                vals = [v for v in vals if v[0] is not None]
                if not vals:
                    continue
                q = blend.wquantiles([(v[0], 1) for v in vals], [0.1, 0.5, 0.9])
                ed[eid] = {"p10": r1(q[0]), "p50": r1(q[1]), "p90": r1(q[2])}
                if eid in ew:
                    present[eid] = vals
            ew2 = blend.normalise({k: ew[k] for k in present})
            eshare = (1 - share) if det_tot else 1.0
            for eid, vals in present.items():
                w = eshare * ew2[eid] / len(vals)
                ens_pairs_s += [(v[0], w) for v in vals]
                ens_pairs_r += [(v[1], w) for v in vals]
            pool_s = [tuple(x) for x in pool_s] + ens_pairs_s
            pool_r = [tuple(x) for x in pool_r] + ens_pairs_r
            if not pool_s:  # beyond every model's horizon
                daily_dist[p][d] = None
                model_daily[p][d], ens_daily[p][d] = md, ed
                continue
            p10, p50, p90 = blend.wquantiles(pool_s, [0.1, 0.5, 0.9])
            if tier == "long":
                k = wcfg.get("long_spread_inflation", 1.0)
                p10 = max(0.0, p50 - k * (p50 - p10))
                p90 = p50 + k * (p90 - p50)
            rain50 = blend.wquantiles(pool_r, [0.5])[0] if pool_r else None
            # Agreement among deterministic models on >=5 cm
            det_vals = [(md[m], dw[m]) for m in dw if md.get(m) is not None]
            agree = None
            if det_vals:
                side = p50 >= 5
                agree = sum(w for v, w in det_vals if (v >= 5) == side) / sum(w for _, w in det_vals)
            daily_dist[p][d] = {
                "p10": r1(p10), "p50": r1(p50), "p90": r1(p90),
                "prob5": r0(100 * blend.wprob(pool_s, 5)), "prob15": r0(100 * blend.wprob(pool_s, 15)),
                "prob1": r0(100 * blend.wprob(pool_s, 1)),
                "rain_mm": r1(rain50), "agree": None if agree is None else round(agree, 2),
                "n_det": len(det_vals), "n_ens": len(ens_pairs_s), "tier": tier,
            }
            model_daily[p][d], ens_daily[p][d] = md, ed

    # Hourly blend per point ----------------------------------------------
    hourly = {}
    for p in pts:
        H = {k: [None] * T for k in blend.HOURLY_VARS}
        for i in range(T):
            tier = tier_of_hour(i)
            dw = det_w(tier) if wcfg[tier]["det_share"] > 0 else {}
            ew = ens_w(tier)
            for var in blend.HOURLY_VARS:
                pairs = [(det[m][p][var][i], w) for m, w in dw.items()]
                v = wmean(pairs)
                if v is None and var in ("w700", "cloud_low", "vis"):
                    # Not in ensembles: keep using the long-range deterministic models
                    v = wmean([(det[m][p][var][i], w) for m, w in det_w("mid").items()])
                if v is None and var not in ("cloud_low", "vis", "rh", "w700", "dni", "dhi"):
                    # fall back to ensemble mean
                    ep = []
                    for eid, w in ew.items():
                        vals = [mm[var][i] for mm in ens[eid][p] if mm.get(var) and mm[var][i] is not None]
                        if vals:
                            ep.append((sum(vals) / len(vals), w))
                    v = wmean(ep)
                H[var][i] = v
        # Rescale hourly snow/rain shape so each day sums to the blended p50
        for d in dates:
            st = daily_dist[p].get(d)
            idxs = day_idx[d]
            for var, target in (("snow", st and st["p50"]), ("rain", st and st["rain_mm"])):
                if target is None:
                    continue
                cur = sum(H[var][i] or 0 for i in idxs)
                if cur > 0:
                    f = target / cur
                    for i in idxs:
                        H[var][i] = (H[var][i] or 0) * f
                elif target > 0:
                    for i in idxs:
                        H[var][i] = target / len(idxs)
        hourly[p] = H

    # The models run cold here: move every temperature by the gap Sunshine's own sensors have
    # shown over the past week. Snowfall amounts, worked out above, are left as they were.
    try:
        lean = temp_lean(sensors, hourly, tindex, {q["key"]: q["elev"] for q in cfg["points"]})
    except Exception as e:  # noqa: BLE001  never let this break the build
        print(f"temperature correction skipped: {e}", file=sys.stderr)
        lean = {p: 0.0 for p in pts}
    print(f"temperature correction: {lean}", file=sys.stderr)
    # In full for 5 days, easing to half by day 10: a week's lean says less about week two
    fade = [min(1.0, max(0.5, 1 - (lead_of(t[:10]) - 5) * 0.1)) for t in times]
    for p in pts:
        for series in [hourly[p]] + [det[m][p] for m in det] + [mm for e in ens for mm in ens[e][p]]:
            series["temp"] = [None if v is None else v + lean[p] * f for v, f in zip(series["temp"], fade)]

    # Past snow at the Village: what was measured, not what the models guessed -------
    snow_obs = None
    try:
        snow_obs = observed_snow(hourly[cfg["headline_point"]], times, report, pillow, now_i)
    except Exception as e:  # noqa: BLE001  never let this break the build
        print(f"observed snow skipped: {e}", file=sys.stderr)
    print(f"observed snow: {snow_obs}", file=sys.stderr)

    # Sun elevation for each hour (radiation is a backward hourly mean: use mid-hour)
    lat, lon = next((q["lat"], q["lon"]) for q in cfg["points"] if q["key"] == cfg["headline_point"])
    sun_elev = []
    for t in times:
        u = (dt.datetime.fromisoformat(t).replace(tzinfo=tz) - dt.timedelta(minutes=30)).astimezone(dt.timezone.utc)
        sun_elev.append(round(physics.solar_elevation(u, lat, lon), 1))

    # Estimated wind, wind chill and skier feels-like (wind chill + sun) at each point.
    # Model 10 m winds are smoothed and run light; part of the free-air wind mixes down.
    w700_all = hourly["summit"]["w700"] if "summit" in hourly else None
    for p in pts:
        H = hourly[p]
        k = physics.EXPOSURE.get(p, 0.3)
        w700 = w700_all or H["w700"]
        H["wind_est"] = [None if w is None and r is None else max(w or 0, k * (r or 0)) for w, r in zip(H["wind"], w700)]
        H["wchill"] = [physics.wind_chill(t, w) if t is not None else None for t, w in zip(H["temp"], H["wind_est"])]
        H["feels"] = [physics.feels_like(H["temp"][i], H["wind_est"][i], sun_elev[i], H["ghi"][i], H["dni"][i],
                                         H["dhi"][i], H["cloud"][i]) for i in range(T)]
        H["sun_elev"] = sun_elev

    # How well you can see, hour by hour (0 whiteout - 1 clear), on the same scale as the score
    for p in pts:
        H = hourly[p]
        H["see"] = [score.hour_visibility(H["snow"][i] or 0, H["cloud"][i], H["cloud_low"][i], H["vis"][i], H["rh"][i],
                                          H["ghi"][i], sun_elev[i]) for i in range(T)]

    # Surface state (melt-freeze crust tracking) per point ------------------
    # Summit "felt" wind (gust or 80% of the 700 hPa wind): snow falling in strong wind
    # blows off rather than burying a crust.
    Sm = hourly.get("summit", hourly[cfg["headline_point"]])
    felt = [None if g is None and r is None else max(g or 0, 0.8 * (r or 0)) for g, r in zip(Sm["gust"], Sm["w700"])]
    surface = {p: score.track_surface({**hourly[p], "_times": times, "_felt": felt}) for p in pts}

    # Runs from one weather centre lean the same way: one voice when asking "do the models agree?"
    centre = {m["id"]: m.get("provider", m["id"]) for m in cfg["ensemble_models"] + cfg["deterministic_models"]}

    # Scenario pool for the rating: every deterministic run and ensemble member is a
    # possible future, weighted like the blend for that day's tier.
    def scenario_pool(d, p):
        tier = blend.tier_for_lead(max(0, lead_of(d)), wcfg)
        share = wcfg[tier]["det_share"]
        nine = tindex.get(f"{d}T{cfg['lift_hours'][0]:02d}:00")
        if nine is None:
            return []
        covers = lambda arr: arr[nine - 1] is not None  # noqa: E731  (data up to 9 am)
        dw = blend.normalise({m: w for m, w in det_w(tier).items() if covers(det[m][p]["snow"])}) if share else {}
        ew = blend.normalise({e: w for e, w in ens_w(tier).items()
                              if any(covers(mm["snow"]) for mm in ens[e][p])})
        dshare = share if dw else 0.0
        eshare = (1 - dshare) if ew else 0.0
        pool = []
        for m, w in dw.items():
            P, Sm = det[m][p], det[m].get("summit", det[m][p])
            pool.append({"w": dshare * w, "kind": "det", "src": centre.get(m, m), "snow": P["snow"], "rain": P["rain"], "temp": P["temp"],
                         "wind": P["wind"], "cloud": P["cloud"], "cloud_low": P["cloud_low"], "vis": P["vis"],
                         "gust": Sm["gust"], "w700": Sm["w700"], "wind_s": Sm["wind"],
                         "ghi": P["ghi"], "dni": P["dni"], "dhi": P["dhi"], "rh": P.get("rh")})
        for e, w in ew.items():
            mids, sums = ens[e][p], ens[e].get("summit", ens[e][p])
            # Ensembles have no 700 hPa wind: borrow the parent model's own run rather than
            # the all-model blend, which smooths out-of-step winds into a false calm.
            par = ENS_PARENT.get(e)
            w700 = (det[par].get("summit", det[par][p]).get("w700") if par in det else None)
            pairs = [(mm, sums[k] if k < len(sums) else mm) for k, mm in enumerate(mids) if covers(mm["snow"])]
            for mm, sm in pairs:
                pool.append({"w": eshare * w / len(pairs), "kind": "ens", "src": centre.get(par or e, e), "snow": mm["snow"], "rain": mm["rain"],
                             "temp": mm["temp"], "wind": mm["wind"], "cloud": mm["cloud"], "gust": sm["gust"],
                             "wind_s": sm["wind"], "ghi": mm.get("ghi"), "rh": mm.get("rh"), "w700": w700})
        return pool


    # Ensembles have no low cloud or fog data, so their days look sunnier. Judge each day of
    # the first week with and without that data on the runs that have it, and scale members by
    # the ratio; later days use the week's average, held near what Dec 2026 showed (0.77).
    ens_vis, near = {}, []
    for d in dates:
        full = bare = 0.0
        for m, w in det_w(blend.tier_for_lead(min(max(0, lead_of(d)), 6), wcfg)).items():
            P = det[m][cfg["headline_point"]]
            for i in day_idx[d]:
                if not lift0 <= int(times[i][11:13]) < lift1 or P["cloud"][i] is None or \
                        (P["cloud_low"][i] is None and P["vis"][i] is None):
                    continue
                g = (P["snow"][i] or 0, P["cloud"][i])
                full += w * score.hour_visibility(*g, P["cloud_low"][i], P["vis"][i], P["rh"][i], P["ghi"][i], sun_elev[i])
                bare += w * score.hour_visibility(*g, None, None, P["rh"][i], P["ghi"][i], sun_elev[i])
        if lead_of(d) <= 6 and bare:
            ens_vis[d] = max(0.4, min(1.0, full / bare))
            if lead_of(d) >= 0:
                near.append(ens_vis[d])
    usual = (sum(near) + 7 * 0.77) / (len(near) + 7)
    # What the cameras showed in the lift hours already past
    seen = cams.seen_by_hour(cam_readings or [], times, now_local)

    # Daily summaries ---------------------------------------------------------
    hp = cfg["headline_point"]
    days_out = []
    for d in dates:
        lead = lead_of(d)
        idxs = day_idx[d]
        lift = [i for i in idxs if lift0 <= int(times[i][11:13]) < lift1]
        entry = {"date": d, "lead": lead, "points": {}}
        for p in pts:
            H = hourly[p]
            temps = [H["temp"][i] for i in idxs if H["temp"][i] is not None]
            if not temps:
                continue
            lt = [H["temp"][i] for i in lift if H["temp"][i] is not None]
            lg = [H["gust"][i] for i in lift if H["gust"][i] is not None]
            lr = [H["w700"][i] for i in lift if H["w700"][i] is not None]
            lw = [H["wind"][i] for i in lift if H["wind"][i] is not None]
            lc = [H["cloud"][i] for i in lift if H["cloud"][i] is not None]
            lcl = [H["cloud_low"][i] for i in lift if H["cloud_low"][i] is not None]
            lv = [H["vis"][i] for i in lift if H["vis"][i] is not None]
            fz = [H["fzl"][i] for i in idxs if H["fzl"][i] is not None]
            dist = daily_dist[p].get(d) or {}
            entry["points"][p] = {
                "snow": dist, "tmax": r1(max(temps)), "tmin": r1(min(temps)),
                "t_lift": r1(sum(lt) / len(lt)) if lt else None,
                "feels_min": r0(min(x for x in (H["feels"][i] for i in lift) if x is not None))
                if any(H["feels"][i] is not None for i in lift) else None,
                "feels_lift": r0(sum(x for x in (H["feels"][i] for i in lift) if x is not None) /
                                 max(1, sum(1 for i in lift if H["feels"][i] is not None))),
                "wchill_lift": r0(sum(x for x in (H["wchill"][i] for i in lift) if x is not None) /
                                  max(1, sum(1 for i in lift if H["wchill"][i] is not None))),
                "wchill_min": r0(min(x for x in (H["wchill"][i] for i in lift) if x is not None))
                if any(H["wchill"][i] is not None for i in lift) else None,
                "wind_lift": r0(sum(x for x in (H["wind_est"][i] for i in lift) if x is not None) /
                                max(1, sum(1 for i in lift if H["wind_est"][i] is not None))),
                "gust_max": r0(max(lg)) if lg else None,
                "ridge_max": r0(max(lr)) if lr else None,
                "wind_mean": r0(sum(lw) / len(lw)) if lw else None,
                "cloud": r0(sum(lc) / len(lc)) if lc else None,
                "cloud_low": r0(sum(lcl) / len(lcl)) if lcl else None,
                "vis_min": r1(min(lv)) if lv else None,
                "fzl_max": r0(max(fz)) if fz else None, "fzl_min": r0(min(fz)) if fz else None,
                "surface": surface[p].get(d),
                "models": model_daily[p].get(d), "ens": ens_daily[p].get(d),
            }
        if hp not in entry["points"]:
            continue
        if lead >= 0:
            entry["rating"] = score.ski_rating(d, cfg, hourly, times, day_idx, daily_dist, surface, now_i,
                                               scenario_pool(d, hp), base=base,
                                               seen=seen if lead == 0 else None, ens_vis=ens_vis.get(d, usual),
                                               last_snow=last_snow)
            entry["confidence"] = score.confidence(lead, entry["points"][hp]["snow"])
            entry["sky"] = score.sky(entry["points"][hp], lead)
        days_out.append(entry)

    # Recent snowfall windows (model-estimated) ------------------------------
    recent = {}
    for p in pts:
        sn = hourly[p]["snow"]
        recent[p] = {f"h{h}": r1(sum(sn[i] or 0 for i in range(max(0, now_i - h), now_i))) for h in (12, 24, 48, 72, 168)}

    # Cumulative snow plume at headline point (from now) ---------------------
    plume = build_plume(cfg, det, ens, hourly, hp, now_i, T, lead_of, times)
    storms = storm_watch(cfg, det, ens, hp, dates, day_idx, lead_of, lo=1, hi=14)

    # Compact hourly output (from 7 days ago to end; already that range) -----
    KEEP = ("snow", "rain", "temp", "gust", "wind", "wind_est", "cloud", "cloud_low", "fzl", "w700", "feels", "wchill", "see")
    INT = ("cloud", "cloud_low", "gust", "wind", "wind_est", "fzl", "w700")
    hourly_out = {p: {k: [r0(v) if k in INT else r1(v) for v in hourly[p][k]] for k in KEEP if k in hourly[p]}
                  for p in pts}

    # Per-model hourly at headline point (temp, snow, gust) for comparison charts
    models_hourly = {}
    for m in det_models:
        dd = det[m["id"]][hp]
        sm = det[m["id"]]["summit"] if "summit" in det[m["id"]] else dd
        models_hourly[m["id"]] = {"temp": [r1(v) for v in dd["temp"]], "snow": [r1(v) for v in dd["snow"]],
                                  "gust_summit": [r0(v) for v in sm["gust"]]}

    model_meta = []
    for m in cfg["deterministic_models"]:
        meta = dict(m)
        meta["ok"] = m["id"] in det
        meta["stale"] = stale.get(f"det:{m['id']}")
        if meta["ok"]:
            pr = det[m["id"]][hp]["precip"]
            last = max((i for i, v in enumerate(pr) if v is not None), default=None)
            meta["last_time"] = times[last] if last is not None else None
        model_meta.append(meta)
    ens_meta = []
    for m in cfg["ensemble_models"]:
        meta = dict(m)
        meta["ok"] = m["id"] in ens
        meta["stale"] = stale.get(f"ens:{m['id']}")
        if meta["ok"]:
            meta["members"] = len(ens[m["id"]][hp])
        ens_meta.append(meta)

    # Archive snapshot for verification: 24 h windows ending 06:00 local on date D
    archive = {"run_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "run_local": now_local.strftime("%Y-%m-%dT%H:%M"),
               "snow_fix": fix.get("since"), "points": {}}
    for p in pts:
        ap = {"blend": {}, "models": {}}
        for d in dates:
            end = tindex.get(f"{d}T06:00")
            if end is None or end < 23 or end <= now_i:
                continue
            w = range(end - 23, end + 1)
            ap["blend"][d] = [r1(sum(hourly[p]["snow"][i] or 0 for i in w)),
                              r1(sum(hourly[p]["precip"][i] or 0 for i in w))]
            for mid, dd in det.items():
                if f"det:{mid}" in stale:
                    continue  # reused data: don't count it twice in verification
                sn, pr = day_sum(dd[p]["snow"], w, 24), day_sum(dd[p]["precip"], w, 24)
                if pr is None:
                    continue
                f = fix["det"].get(mid, 1.0) if p in fix.get("points", ()) else 1.0
                sn, pr = None if sn is None else sn / f, pr / f     # as the model had it
                tt = [dd[p]["temp"][i] - lean[p] * fade[i] for i in day_idx.get(d, []) if dd[p]["temp"][i] is not None]   # as the model had it
                ap["models"].setdefault(mid, {})[d] = [r1(sn), r1(pr), r1(max(tt)) if tt else None,
                                                        r1(min(tt)) if tt else None]
        archive["points"][p] = ap

    return {
        "_archive": archive,
        "generated_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_local": now_local.strftime("%Y-%m-%dT%H:%M"),
        "resort": {k: cfg[k] for k in ("name", "region", "timezone", "lift_hours", "points", "headline_point")},
        "times": times, "now_index": now_i,
        "hourly": hourly_out, "models_hourly": models_hourly,
        "days": days_out, "recent": recent, "snow_obs": snow_obs, "plume": plume, "storm_watch": storms,
        "models": model_meta, "ensembles": ens_meta, "errors": errors, "stale": stale,
        "weights": cfg["weights"], "temp_fix": lean,
    }


STORM_CM, BIG_STORM_CM = 15, 30   # 3-day snowfall at the Village


def storm_watch(cfg, det, ens, p, dates, day_idx, lead_of, lo=7, hi=14):
    """Week-2 storm signal from the pooled ensembles.

    For each day in [lo, hi] days ahead: the chance that the 3 days centred on it
    (day before, day, day after) bring >= 15 cm (a storm) or >= 30 cm (a big storm).
    Consecutive days with a real signal are grouped into one storm, and we count how
    many deterministic models show >= 15 cm in that window.
    """
    ew = blend.normalise({k: v for k, v in cfg["weights"]["long"]["ens"].items() if k in ens})

    def daily(series):
        out = {}
        for d in dates:
            idx = day_idx[d]
            vals = [series[i] for i in idx]
            out[d] = None if sum(v is None for v in vals) > 3 else sum(v or 0 for v in vals)
        return out

    members = []  # (weight, {date: snow})
    for e, w in ew.items():
        mems = ens[e][p]
        for mm in mems:
            members.append((w / len(mems), daily(mm["snow"])))
    det_daily = {m: daily(det[m][p]["snow"]) for m in det}

    def win(dd, d):
        i = dates.index(d)
        if i == 0 or i + 1 >= len(dates):
            return None
        vals = [dd.get(dates[j]) for j in (i - 1, i, i + 1)]
        return None if any(v is None for v in vals) else sum(vals)

    days = []
    for d in dates:
        L = lead_of(d)
        if not lo <= L <= hi:
            continue
        pool = [(w, win(dd, d)) for w, dd in members]
        pool = [(w, v) for w, v in pool if v is not None]
        if not pool:
            continue
        W = sum(w for w, _ in pool)
        q = blend.wquantiles([(v, w) for w, v in pool], [0.5, 0.9])
        days.append({"date": d, "lead": L, "p15": round(sum(w for w, v in pool if v >= STORM_CM) / W, 2),
                     "p30": round(sum(w for w, v in pool if v >= BIG_STORM_CM) / W, 2),
                     "med": r1(q[0]), "p90": r1(q[1])})

    # Group days with a signal (>= 25% chance of 15+ cm) into storms
    storms, cur = [], None
    for x in days:
        if x["p15"] >= 0.25:
            if cur and dates.index(x["date"]) == dates.index(cur[-1]["date"]) + 1:
                cur.append(x)
            else:
                cur = [x]
                storms.append(cur)
        else:
            cur = None
    out = []
    for grp in storms:
        peak = max(grp, key=lambda x: x["p15"])
        i = dates.index(peak["date"])
        yes = n = 0
        for m, dd in det_daily.items():
            v = win(dd, peak["date"])
            if v is not None:
                n += 1
                yes += v >= STORM_CM
        out.append({"start": dates[i - 1], "end": dates[i + 1], "peak": peak["date"],
                    "p15": peak["p15"], "p30": peak["p30"], "med": peak["med"], "p90": peak["p90"],
                    "level": "likely" if peak["p15"] >= 0.6 else "possible",
                    "det_yes": yes, "det_n": n})

    # Chance of at least one storm somewhere in the window
    def any_storm(dd, thr):
        return any((v := win(dd, x["date"])) is not None and v >= thr for x in days)
    W = sum(w for w, _ in members) or 1
    return {"lo": lo, "hi": hi, "days": days, "storms": out,
            "p_any15": round(sum(w for w, dd in members if any_storm(dd, STORM_CM)) / W, 2),
            "p_any30": round(sum(w for w, dd in members if any_storm(dd, BIG_STORM_CM)) / W, 2),
            "storm_cm": STORM_CM, "big_storm_cm": BIG_STORM_CM}


def build_plume(cfg, det, ens, hourly, p, now_i, T, lead_fn=None, times=None):
    """Cumulative snowfall from now: ensemble percentiles every 3 h + per-model lines."""
    step = 3
    idx = list(range(now_i, T, step))
    ew = blend.normalise({k: v for k, v in cfg["weights"]["long"]["ens"].items() if k in ens})
    # Per-member cumulative
    pool = []  # (cum_series, weight)
    for eid, w in ew.items():
        mems = ens[eid][p]
        for mm in mems:
            cum, c, valid = [], 0.0, True
            for i in range(now_i, T):
                v = mm["snow"][i]
                if v is None:
                    valid = False
                c += v or 0
                cum.append(None if not valid else c)
            pool.append((cum, w / len(mems)))
    p10, p50, p90 = [], [], []
    for j in range(0, T - now_i, step):
        q = blend.wquantiles([(cum[j], w) for cum, w in pool if cum[j] is not None], [0.1, 0.5, 0.9])
        p10.append(r1(q[0])); p50.append(r1(q[1])); p90.append(r1(q[2]))
    det_lines = {}
    for mid, dd in det.items():
        c, out = 0.0, []
        for j, i in enumerate(range(now_i, T)):
            v = dd[p]["snow"][i]
            if v is None:
                break
            c += v
            if j % step == 0:
                out.append(r1(c))
        det_lines[mid] = out
    # Best estimate: the blend while deterministic models carry weight (days 0-6),
    # then follow the pooled-ensemble median increments. Summing daily medians
    # would understate multi-day totals.
    long_start = cfg["weights"]["tier_bounds_days"]["long"][0]
    blend_line, c, anchor = [], 0.0, None
    for j, i in enumerate(range(now_i, T)):
        c += hourly[p]["snow"][i] or 0
        if j % step == 0:
            k = j // step
            in_long = lead_fn is not None and lead_fn(times[i][:10]) >= long_start
            if in_long and k < len(p50) and p50[k] is not None:
                if anchor is None:
                    anchor = (blend_line[-1] if blend_line else 0.0, p50[k])
                blend_line.append(r1(anchor[0] + max(0.0, p50[k] - anchor[1])))
            else:
                blend_line.append(r1(c))
    return {"start_index": now_i, "step_h": step, "p10": p10, "p50": p50, "p90": p90,
            "models": det_lines, "blend": blend_line}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw")
    ap.add_argument("--save-raw")
    ap.add_argument("--cache", help="dir holding the last good response per model (fallback)")
    ap.add_argument("--out", default=os.path.join(ROOT, "site", "data", "forecast.json"))
    ap.add_argument("--now", help="override current time (UTC ISO) for testing")
    ap.add_argument("--history", default="history", help="data-branch checkout (fallback for the base depth)")
    ap.add_argument("--no-base", action="store_true", help="skip the base depth (testing)")
    args = ap.parse_args()
    cfg = load_config()
    now = dt.datetime.fromisoformat(args.now).replace(tzinfo=dt.timezone.utc) if args.now \
        else dt.datetime.now(dt.timezone.utc)
    det, ens, errors, stale = fetch_all(cfg, raw_dir=args.raw, save_raw=args.save_raw,
                                        cache_dir=args.cache, now_utc=now)
    print(f"deterministic ok: {sorted(det)}", file=sys.stderr)
    print(f"ensembles ok: {sorted(ens)}", file=sys.stderr)
    if errors:
        print(f"errors: {errors}", file=sys.stderr)
    if stale:
        print(f"using cached copies: {stale}", file=sys.stderr)
    if not det:
        print("No deterministic data (fresh or cached <18 h); keeping the previous site.", file=sys.stderr)
        sys.exit(1)
    report = None if args.no_base else resort_report(args.history, now.astimezone(ZoneInfo(cfg["timezone"])))
    base = base_from(report)
    print(f"base depth: {base}", file=sys.stderr)
    out = build(cfg, det, ens, errors, now, stale, base=base, report=report, pillow=load_pillow(args.history),
                last_snow=last_snow_day(report, args.history), cam_readings=cams.all_readings(args.history),
                sensors=load_sensors(args.history, now))
    out["base"] = base
    archive = out.pop("_archive")
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(os.path.join(os.path.dirname(args.out), "archive_snapshot.json"), "w") as f:
        json.dump(archive, f, separators=(",", ":"))
    with open(args.out, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"wrote {args.out} ({os.path.getsize(args.out)//1024} KB)", file=sys.stderr)


if __name__ == "__main__":
    main()
