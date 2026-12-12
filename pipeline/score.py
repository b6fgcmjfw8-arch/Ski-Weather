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


def _wmean(pairs):
    W = sum(w for w, _ in pairs)
    return sum(w * v for w, v in pairs) / W if W else None


def _wmedian(pairs):
    pairs = sorted((v, w) for w, v in pairs)
    W, c = sum(w for _, w in pairs), 0.0
    for v, w in pairs:
        c += w
        if c >= W / 2:
            return v
    return None


def ski_rating(d, cfg, hourly, times, day_idx, daily_dist, surface, now_i, pool=None):
    """Rate a ski day 0-100.

    Every scenario (each deterministic run and ensemble member, weighted like the
    blend) is rated as a whole day: fresh snow, ridge wind, flat light, temperature
    and rain. The headline score is the weighted average; we also report the chance
    of a great day (80+) and of lift holds. Hours already past use the blend.
    Ensemble members have no free-air (700 hPa) wind; they use the blended one.
    """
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

    blend_scn = {"w": 1.0, "kind": "blend", "snow": sn, "rain": H["rain"], "temp": H["temp"],
                 "wind": H["wind"], "cloud": H["cloud"], "cloud_low": H["cloud_low"], "vis": H["vis"],
                 "gust": S["gust"], "w700": S["w700"]}

    def val(sc, key, i):
        """Scenario value at hour i; past hours and gaps fall back to the blend."""
        arr = sc.get(key)
        v = arr[i] if (arr is not None and i >= now_i) else None
        if v is None:
            b = blend_scn.get(key)
            v = b[i] if b is not None else None
        return v

    def rate(sc):
        # Fresh snow: last 4 days, linear fade 100% -> 0% at 96 h
        fresh = 0.0
        for age in range(1, FRESH_WINDOW_H + 1):
            i = i9 - age
            if i < 0:
                break
            fresh += (val(sc, "snow", i) or 0) * (1 - (age - 0.5) / FRESH_WINDOW_H)
        # Ridge wind
        g = []
        for i in lift:
            gu = val(sc, "gust", i)
            # Ridge wind = max(10 m gust, free-air wind at summit height). Ensemble
            # members have no 700 hPa wind, so they use the blended free-air wind.
            r700 = val(sc, "w700", i) if sc["kind"] != "ens" else S["w700"][i]
            g.append(max(gu or 0, r700 or 0))
        gmax = max(g) if g else None
        # Flat light
        flat = 0
        for i in lift:
            cl, c, v, snh = val(sc, "cloud_low", i), val(sc, "cloud", i), val(sc, "vis", i), val(sc, "snow", i) or 0
            if sc["kind"] == "ens":
                cl, v = None, None  # ensembles have neither; judge from total cloud + snow
            if snh >= 1.0 or (cl is not None and cl > 80) or (v is not None and v < 1.0) or \
                    (cl is None and c is not None and c > 90 and snh > 0.2):
                flat += 1
        frac = flat / len(lift)
        # Temperature (+ wind chill)
        lt = [x for x in (val(sc, "temp", i) for i in lift) if x is not None]
        tmean = sum(lt) / len(lt) if lt else None
        f_temp = interp(tmean, TEMP) if tmean is not None else 0.7
        lw = [x for x in (val(sc, "wind", i) for i in lift) if x is not None]
        wc = wind_chill(min(lt), max(lw)) if lt and lw else None
        if wc is not None and wc < -35:
            f_temp = 0.0
        rain = sum(val(sc, "rain", i) or 0 for i in lift)
        f = {"fresh": interp(fresh, FRESH), "wind": interp(gmax, WIND) if gmax is not None else 0.7,
             "vis": 1 - 0.7 * frac, "temp": f_temp}
        return {"f": f, "fresh": fresh, "gmax": gmax, "frac": frac, "tmean": tmean, "wc": wc, "rain": rain}

    scens = []
    if pool and lift[-1] >= now_i:
        for sc in pool:
            if sc["w"] > 0:
                scens.append((sc["w"], rate(sc)))
    if not scens:
        scens = [(1.0, rate(blend_scn))]
    W = sum(w for w, _ in scens)
    scens = [(w / W, r) for w, r in scens]

    # Surface (melt-freeze crust) is tracked on the blend; rain is per scenario
    surf = surface[hp].get(d, {})
    if surf.get("crust"):
        buried = surf.get("buried_cm") or 0
        base = 0.1 if (surf.get("melt_peak") or 0) > 4 else 0.2
        surf_base = base + (1 - base) * min(1, buried / 10)
    else:
        surf_base = 1.0

    totals = []
    for w, r in scens:
        f_surf = 0.0 if r["rain"] >= 1 else (0.5 if surf_base == 1.0 and r["tmean"] is not None and r["tmean"] > 0.5 else surf_base)
        r["f"]["surface"] = f_surf
        t = 35 * r["f"]["fresh"] + 20 * r["f"]["wind"] + 15 * r["f"]["vis"] + 15 * r["f"]["temp"] + 15 * f_surf
        if r["gmax"] is not None and r["gmax"] >= 80:
            t = min(t, 40)
        if r["rain"] >= 1:
            t = min(t, 30)
        totals.append((w, t))

    total = int(round(_wmean(totals)))
    p_great = sum(w for w, t in totals if t >= 80)
    p_hold = sum(w for w, r in scens if r["gmax"] is not None and r["gmax"] >= 80)
    p_rain = sum(w for w, r in scens if r["rain"] >= 1)
    p10 = sum(w for w, r in scens if r["fresh"] >= 10)
    parts = {k: round(_wmean([(w, r["f"][k]) for w, r in scens]), 2) for k in ("fresh", "wind", "vis", "temp", "surface")}
    fresh_cm = _wmean([(w, r["fresh"]) for w, r in scens])
    gmed = _wmedian([(w, r["gmax"]) for w, r in scens if r["gmax"] is not None])
    frac = _wmean([(w, r["frac"]) for w, r in scens])
    tmean = _wmedian([(w, r["tmean"]) for w, r in scens if r["tmean"] is not None])
    wc = _wmedian([(w, r["wc"]) for w, r in scens if r["wc"] is not None])
    forecast = len(scens) > 1

    # ---- reasons & flags
    reasons, flags = [], []
    future_frac = min(1.0, max(0, i9 - now_i) / FRESH_WINDOW_H)
    if future_frac > 0.5 and forecast:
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

    if p_hold >= 0.5:
        flags.append("lift-hold")
        reasons.append(f"lift holds likely ({round(p_hold * 100)}% chance of 80+ km/h ridge wind)" if forecast
                       else f"ridge wind {gmed:.0f} km/h: lift holds likely")
    elif p_hold >= 0.15:
        reasons.append(f"{round(p_hold * 100)}% chance of lift holds")
    elif gmed is not None and gmed >= 60:
        reasons.append(f"windy up top (~{gmed:.0f} km/h)")
    elif gmed is not None and gmed < 35:
        reasons.append("light wind")

    cloud = [H["cloud"][i] for i in lift if H["cloud"][i] is not None]
    cmean = sum(cloud) / len(cloud) if cloud else None
    if frac >= 0.5:
        reasons.append("flat light likely" + (" (ski the trees)" if fresh_cm >= 10 else ""))
    elif frac >= 0.3:
        reasons.append("some flat light")
    elif cmean is not None and cmean < 25:
        reasons.append("sunny")

    if wc is not None and wc < -35:
        flags.append("extreme-cold")
        reasons.append(f"wind chill {wc:.0f}")
    elif tmean is not None:
        if tmean < -18:
            reasons.append(f"very cold ({tmean:.0f}°)")
        elif tmean > 0:
            reasons.append(f"above freezing ({tmean:.0f}°)")

    if p_rain >= 0.5:
        flags.append("rain")
        reasons.append("rain likely at the Village" if forecast else "rain at the Village")
    elif p_rain >= 0.15:
        reasons.append(f"{round(p_rain * 100)}% chance of rain at the Village")
    if surf.get("crust"):
        flags.append("crust")
        b = surf.get("buried_cm") or 0
        reasons.append("melt-freeze crust" + (f", {b:.0f} cm on top" if b >= 2 else ""))
    elif parts["surface"] < 0.8 and p_rain < 0.15:
        reasons.append("soft / wet snow")

    label = next(lbl for thr, lbl in LABELS if total >= thr)
    return {
        "score": total, "label": label, "reasons": reasons[:5], "flags": flags, "parts": parts,
        "p_great": round(p_great, 2), "p_hold": round(p_hold, 2), "p_rain": round(p_rain, 2),
        "n_scenarios": len(scens),
        "fresh_cm": round(fresh_cm, 1), "p_fresh10": round(p10, 2), "snow_24h": round(s24, 1),
        "snow_96h": round(s96, 1), "overnight_cm": round(overnight, 1), "during_cm": round(during, 1),
        "gust_max": None if gmed is None else round(gmed),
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
