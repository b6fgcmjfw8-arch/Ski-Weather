"""Ski-day rating, melt-freeze surface tracking, confidence and sky summary."""
from .physics import wind_chill


def interp(x, pts):
    """Piecewise-linear interpolation over [(x, y), ...] sorted by x."""
    if x is None:
        return None
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


# ------------------------------------------------------------------ surface

def track_surface(H):
    """Walk the hourly blend and report, for each date at 09:00, the snow surface.

    Melt event: >= 3 consecutive hours above +1 C, or >= 0.5 mm rain in an hour.
    Crust forms when temperature then drops below -2 C after a melt event.
    A crust is buried (no longer matters) once >= 10 cm of new snow falls on it.
    """
    times, temp, rain, snow = H.get("_times"), H["temp"], H["rain"], H["snow"]
    out = {}
    warm_run, melted, crust, since = 0, False, False, 0.0
    melt_peak, last_melt = None, None
    for i, t in enumerate(temp):
        ts = times[i] if times else None
        r, s = rain[i] or 0, snow[i] or 0
        if t is not None:
            warm_run = warm_run + 1 if t > 1 else 0
            if warm_run >= 3 or r >= 0.5:
                melted, crust, since = True, False, 0.0
                melt_peak = max(melt_peak or t, t)
                last_melt = ts[:10] if ts else None
            elif melted and t < -2:
                crust, melted, since = True, False, 0.0
        if crust:
            since += s
            if since >= 10:
                crust, melt_peak = False, None
        if ts and ts.endswith("T09:00"):
            out[ts[:10]] = {
                "crust": crust, "buried_cm": round(since, 1) if crust else None,
                "melting": melted, "melt_peak": None if melt_peak is None else round(melt_peak, 1),
                "last_melt": last_melt,
            }
    return out


# ------------------------------------------------------------------ rating

FRESH = [(0, 0), (5, 0.4), (10, 0.7), (20, 1.0)]
FRESH_WINDOW_H = 96  # snow older than this no longer counts as fresh
WIND = [(40, 1.0), (60, 0.6), (80, 0.25), (95, 0.0)]
TEMP = [(-28, 0.0), (-20, 0.5), (-12, 1.0), (-3, 1.0), (0, 0.6), (5, 0.4)]
LABELS = [(85, "Epic"), (70, "Great"), (55, "Good"), (40, "Fair"), (0, "Poor")]


def ski_rating(d, cfg, hourly, times, day_idx, daily_dist, surface, now_i, pool=None):
    hp = cfg["headline_point"]
    H, S = hourly[hp], hourly.get("summit", hourly[hp])
    lift0, lift1 = cfg["lift_hours"]
    idxs = day_idx[d]
    lift = [i for i in idxs if lift0 <= int(times[i][11:13]) < lift1]
    if not lift:
        return None
    i9 = lift[0]
    sn = H["snow"]
    s24 = sum(sn[i] or 0 for i in range(max(0, i9 - 24), i9))
    s96 = sum(sn[i] or 0 for i in range(max(0, i9 - FRESH_WINDOW_H), i9))
    overnight = sum(sn[i] or 0 for i in range(max(0, i9 - 17), i9))  # 16:00 -> 09:00
    during = sum(sn[i] or 0 for i in lift)
    # Fresh snow: everything from the last 4 days, each hour's snow weighted by a
    # straight-line fade from 100% (just before 9 am) to 0% (96 h earlier).
    def fresh_of(series):
        tot = 0.0
        for age in range(1, FRESH_WINDOW_H + 1):
            i = i9 - age
            if i < 0:
                break
            v = sn[i] if (i < now_i or series is sn) else series[i]
            if v is None:
                return None
            tot += v * (1 - (age - 0.5) / FRESH_WINDOW_H)
        return tot

    # Hours already past use the blend (closest thing to what fell); future hours
    # come from each scenario. Points are averaged over scenarios (expected score),
    # so a 20% chance of a dump earns partial credit instead of being lost in a median.
    scen = []
    if pool and i9 > now_i:
        for w, series in pool:
            f = fresh_of(series)
            if f is not None and w > 0:
                scen.append((w, f))
    if scen:
        W = sum(w for w, _ in scen)
        f_fresh = sum(w * interp(f, FRESH) for w, f in scen) / W
        fresh_cm = sum(w * f for w, f in scen) / W
        p10 = sum(w for w, f in scen if f >= 10) / W
    else:
        fresh_cm = fresh_of(sn) or 0.0
        f_fresh = interp(fresh_cm, FRESH)
        p10 = 1.0 if fresh_cm >= 10 else 0.0
    future_frac = min(1.0, max(0, i9 - now_i) / FRESH_WINDOW_H)
    reasons, flags = [], []

    if future_frac > 0.5 and scen:
        # Mostly forecast: describe it probabilistically
        if p10 >= 0.15:
            reasons.append(f"{round(p10 * 100)}% chance of 10+ cm fresh")
        elif fresh_cm >= 3:
            reasons.append(f"~{fresh_cm:.0f} cm fresh expected")
        elif s96 < 1:
            reasons.append("probably no new snow")
    else:
        if overnight >= 10:
            reasons.append(f"{overnight:.0f} cm overnight")
        elif s24 >= 3:
            reasons.append(f"{s24:.0f} cm in 24 h")
        if s96 >= max(5, s24 + 3):
            reasons.append(f"{s96:.0f} cm over 4 days")
        elif s96 < 1:
            reasons.append("no new snow")

    # Model 10 m gusts are smoothed over a grid cell and run light on an exposed
    # ridge; free-air wind at summit height (700 hPa) is a better ridge proxy.
    gusts = [max(S["gust"][i] or 0, S["w700"][i] or 0) for i in lift
             if S["gust"][i] is not None or S["w700"][i] is not None]
    gmax = max(gusts) if gusts else None
    f_wind = interp(gmax, WIND) if gmax is not None else 0.7
    if gmax is not None:
        if gmax >= 80:
            flags.append("lift-hold")
            reasons.append(f"ridge wind {gmax:.0f} km/h: lift holds likely")
        elif gmax >= 60:
            reasons.append(f"windy up top ({gmax:.0f} km/h)")
        elif gmax < 35:
            reasons.append("light wind")

    flat = 0
    for i in lift:
        cl, c, v = H["cloud_low"][i], H["cloud"][i], H["vis"][i]
        heavy = (sn[i] or 0) >= 1.0
        if heavy or (cl is not None and cl > 80) or (v is not None and v < 1.0) or \
                (cl is None and c is not None and c > 90 and (sn[i] or 0) > 0.2):
            flat += 1
    frac = flat / len(lift)
    f_vis = 1 - 0.7 * frac
    cloud = [H["cloud"][i] for i in lift if H["cloud"][i] is not None]
    cmean = sum(cloud) / len(cloud) if cloud else None
    if frac >= 0.5:
        reasons.append("flat light likely" + (" (ski the trees)" if fresh_cm >= 10 else ""))
    elif cmean is not None and cmean < 25:
        reasons.append("sunny")

    lt = [H["temp"][i] for i in lift if H["temp"][i] is not None]
    tmean = sum(lt) / len(lt) if lt else None
    f_temp = interp(tmean, TEMP) if tmean is not None else 0.7
    lw = [H["wind"][i] for i in lift if H["wind"][i] is not None]
    wc = wind_chill(min(lt), max(lw)) if lt and lw else None
    if wc is not None and wc < -35:
        f_temp = 0.0
        flags.append("extreme-cold")
        reasons.append(f"wind chill {wc:.0f}")
    elif tmean is not None:
        if tmean < -18:
            reasons.append(f"very cold ({tmean:.0f}°)")
        elif tmean > 0:
            reasons.append(f"above freezing ({tmean:.0f}°)")

    surf = surface[hp].get(d, {})
    rain_lift = sum(H["rain"][i] or 0 for i in lift)
    if rain_lift >= 1:
        f_surf = 0.0
        flags.append("rain")
        reasons.append(f"rain at the Village ({rain_lift:.0f} mm)")
    elif surf.get("crust"):
        buried = surf.get("buried_cm") or 0
        base = 0.1 if (surf.get("melt_peak") or 0) > 4 else 0.2
        f_surf = base + (1 - base) * min(1, buried / 10)
        flags.append("crust")
        reasons.append("melt-freeze crust" + (f", {buried:.0f} cm on top" if buried >= 2 else ""))
    elif tmean is not None and tmean > 0.5:
        f_surf = 0.5
        reasons.append("soft / wet snow")
    else:
        f_surf = 1.0

    total = 35 * f_fresh + 20 * f_wind + 15 * f_vis + 15 * f_temp + 15 * f_surf
    if "lift-hold" in flags:
        total = min(total, 40)
    if "rain" in flags:
        total = min(total, 30)
    total = int(round(total))
    label = next(lbl for thr, lbl in LABELS if total >= thr)
    return {
        "score": total, "label": label, "reasons": reasons[:4], "flags": flags,
        "parts": {"fresh": round(f_fresh, 2), "wind": round(f_wind, 2), "vis": round(f_vis, 2),
                  "temp": round(f_temp, 2), "surface": round(f_surf, 2)},
        "fresh_cm": round(fresh_cm, 1), "p_fresh10": round(p10, 2), "snow_24h": round(s24, 1), "snow_96h": round(s96, 1),
        "overnight_cm": round(overnight, 1),
        "during_cm": round(during, 1), "gust_max": None if gmax is None else round(gmax),
        "t_lift": None if tmean is None else round(tmean, 1),
        "wind_chill": None if wc is None else round(wc),
    }


# ------------------------------------------------------------------ confidence

def confidence(lead, st):
    if not st or st.get("p50") is None:
        return None
    p10, p50, p90 = st["p10"], st["p50"], st["p90"]
    rel = (p90 - p10) / max(p50, 5)
    agree = st.get("agree")
    if rel <= 0.8 and (agree is None or agree >= 0.8):
        level = 3
    elif rel <= 1.6 and (agree is None or agree >= 0.6):
        level = 2
    else:
        level = 1
    if lead > 5:
        level = min(level, 2)
    if lead > 9:
        level = 1
    name = {3: "High", 2: "Medium", 1: "Low"}[level]

    lo, hi = round(p10), round(p90)
    if p90 < 1:
        text = "Dry"
    elif p50 < 1:
        text = f"Probably dry, {st.get('prob5', 0)}% chance of 5+ cm"
    elif level == 3:
        text = f"Models agree: {lo}–{hi} cm"
    elif level == 2:
        text = f"Likely {lo}–{hi} cm"
    else:
        text = f"Uncertain: {lo}–{hi} cm, {st.get('prob5', 0)}% chance of 5+ cm"
    return {"level": name, "rel_spread": round(rel, 2), "text": text}


def sky(pt, lead):
    st = pt.get("snow") or {}
    snow, rain = st.get("p50") or 0, st.get("rain_mm") or 0
    if snow >= 1 and rain >= 1:
        return "mix"
    if snow >= 5:
        return "snow-heavy"
    if snow >= 1:
        return "snow"
    if rain >= 1:
        return "rain"
    if (pt.get("cloud_low") or 0) > 80 or (pt.get("vis_min") is not None and pt["vis_min"] < 1):
        return "fog"
    c = pt.get("cloud")
    if c is None:
        return "unknown"
    return "sun" if c < 25 else "partly" if c < 65 else "cloud"
