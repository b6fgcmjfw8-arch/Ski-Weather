"""Ski-day rating, melt-freeze surface tracking, confidence and sky summary."""
import datetime as dt
import math
from .physics import EXPOSURE, chair_chill, sun_bonus, wet_bulb, wind_chill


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

# Surface tracking constants (reviewed with a ski-conditions advisor, Dec 2026)
MELT_DH = 3.0          # wet-bulb degree-hours above 0 C in one warm spell = a melt
MELT_MIN_FZL = 2100    # ignore a "melt" the models put below the Village (freezing level < 2,100 m)
HARD_FZL = 2700        # freezing level above the summit: the whole mountain melted
CRUST_T = -2.0         # refreeze below this sets a crust
BURY_START, BURY_FULL = 5.0, 20.0   # cm of calm new snow: crust starts to be covered / fully buried
BURY_WIND = 45         # summit felt wind (km/h) above which falling snow blows off instead of burying


def track_surface(H):
    """Walk the hourly blend and report, for each date at 09:00, the snow surface.

    Melt event: wet-bulb degree-hours above 0 C reach MELT_DH in one warm spell (dry
    air keeps snow frozen even a little above 0), or >= 0.5 mm rain in an hour.
    A crust forms when the temperature then drops below -2 C. It is "hard" after
    rain, a thaw above +4 C, or a freezing level above the summit; otherwise "light".
    Snow falling in calm-ish wind (summit < 45 km/h) after the melt buries it,
    including snow that falls while it is still cooling; 20 cm buries it fully.
    """
    times, temp, rain, snow = H.get("_times"), H["temp"], H["rain"], H["snow"]
    rh, fzl, felt = H.get("rh"), H.get("fzl"), H.get("_felt")
    out = {}
    melt_dh, melted, crust, since = 0.0, False, False, 0.0
    melt_peak = fzl_peak = last_melt = severity = crust_i = None
    rain_melt = False
    for i, t in enumerate(temp):
        ts = times[i] if times else None
        r, s = rain[i] or 0, snow[i] or 0
        if t is not None:
            tw = wet_bulb(t, rh[i] if rh else None)
            melt_dh = melt_dh + tw if tw > 0 else 0.0
            z = fzl[i] if fzl else None
            if r >= 0.5 or (melt_dh >= MELT_DH and (z is None or z >= MELT_MIN_FZL)):
                if not melted:   # a new melt event
                    melt_peak, fzl_peak, rain_melt = None, None, False
                melted, crust, since = True, False, 0.0
                melt_peak = t if melt_peak is None else max(melt_peak, t)
                if z is not None:
                    fzl_peak = z if fzl_peak is None else max(fzl_peak, z)
                rain_melt = rain_melt or r >= 0.5
                last_melt = ts[:10] if ts else None
            elif melted and t < CRUST_T:
                crust, melted, crust_i = True, False, i   # keep `since`: snow that fell while cooling counts
                severity = "hard" if (rain_melt or (melt_peak or 0) > 4 or (fzl_peak or 0) >= HARD_FZL) else "light"
        if s > 0 and (crust or (melted and t is not None and t <= 0)):
            w = felt[i] if felt else None
            if w is None or w < BURY_WIND:
                since += s
        if crust and since >= BURY_FULL:
            crust, severity = False, None
        if ts and ts.endswith("T09:00"):
            out[ts[:10]] = {
                "crust": crust, "severity": severity if crust else None,
                "buried_cm": round(since, 1) if crust else None,
                "age_d": round((i - crust_i) / 24, 1) if crust else None,
                "melting": melted, "melt_peak": None if melt_peak is None else round(melt_peak, 1),
                "fzl_peak": None if fzl_peak is None else round(fzl_peak), "last_melt": last_melt,
            }
    return out


# Bump when the scoring method changes, so score history can be compared like with like.
SCORE_VERSION = "2026-12-23"


# ------------------------------------------------------------------ rating
#
# A comfort-and-conditions score for a recreational skier at the Village during
# lift hours. Thresholds reviewed against what typical skiers tolerate; see
# docs/DESIGN.md for the reasoning.

FRESH = [(0, 0), (2, 0.2), (5, 0.5), (10, 0.8), (15, 0.95), (20, 1.0)]   # fresh cm -> share of points
FRESH_WINDOW_H = 120         # snow older than this (5 days) no longer counts as fresh
def fresh_weight(age_h):
    """Share of snow that fell age_h hours before 9 am still counting as fresh."""
    return 0.5 * (1 + math.cos(math.pi * min(age_h - 0.5, FRESH_WINDOW_H) / FRESH_WINDOW_H))


# felt wind, km/h. Applied to the ridge-top "felt" wind (stronger than most runs), so it
# starts 10 km/h later than a skin-level curve would (review, Dec 2026).
def clearness(ghi, elev):
    """Sunshine reaching the ground as a share of a clear sky (Haurwitz), or None at low sun."""
    if ghi is None or elev is None or elev < 6:
        return None
    sh = math.sin(math.radians(elev))
    clear = 1098 * sh * math.exp(-0.057 / sh)
    return min(1.2, ghi / clear) if clear > 0 else None


WIND = [(30, 1.0), (40, 0.8), (50, 0.55), (60, 0.3), (70, 0.12), (85, 0.0)]
WIND_ON_SNOW = [(45, 1.0), (65, 0.7), (85, 0.45)]                      # wind-affected powder
COLD = [(-30, 0.0), (-25, 0.4), (-20, 0.75), (-15, 1.0)]                # feels-like (wind chill + sun), C
CHAIR_COLD = [(-39, 0.0), (-34, 0.4), (-29, 0.75), (-24, 1.0)]          # wind chill on the upper chairs, C
CHAIR_SHARE = 1 / 3                                                     # of the cold side of the temperature part
WARM = [(7, 1.0), (12, 0.85)]   # actual temp, C: warmth is mostly a snow problem, scored under surface
LABELS = [(88, "Epic"), (78, "Great"), (62, "Good"), (45, "Fair"), (0, "Poor")]
GREAT = 78
# Lift holds. On 18 Dec 2026, the only hold day on record so far, felt wind of ~58 km/h put five
# main chairs on standby. Kept moderate on purpose; revisit as more windy days are logged.
HOLD_DAYS = 3        # further out than this, a possible wind closure isn't worth a mention
HOLD_KMH = 55                # two lift hours at this felt wind: upper lifts may go on hold
HOLD_CAP = [(50, 100), (55, 72), (60, 60), (70, 45), (85, 30)]   # felt wind -> highest day score
WHITEOUT_CAP = [(0.0, 58), (0.2, 75), (0.35, 100)]   # day's visibility -> highest day score (most runs are above treeline)
RAIN_CAP = 30
SNOW_DAY_CM = 5              # this much in 24 h refreshes the surface
SURFACE_AGE = [(4, 1.0), (9, 0.8), (14, 0.65)]   # days since then -> surface: grooming and traffic firm it up
# Both set from a week of webcam sky readings (17-22 Dec 2026), on purpose only part of the way:
# snow in the air always meant flat light, and thin or broken cloud was scored almost like sun.
VIS_KT = [(0.25, 0.4), (0.5, 0.6), (0.7, 0.8), (0.85, 1.0)]   # clearness (sunshine / clear-sky) -> visibility: shadows need direct sun
VIS_SNOW = [(0.05, 1.0), (0.3, 0.6), (0.7, 0.4), (1.0, 0.2)]  # snowfall, cm/h -> the best visibility can be
COLD_CAP = [(-32, 40), (-27, 55), (-24, 100)]   # lift-hour feels-like (C) -> highest day score
FROSTBITE, FROSTBITE_HIGH = -28, -40           # wind chill on the upper chairs, for the flag
FRESH_DAY_W = [fresh_weight(12 + 24 * k) for k in range(5)]   # taper per 24 h bucket (~.98/.79/.50/.21/.02)
LONG_LEAD = 8                                  # from this lead, Great/Epic need half the scenarios to agree, and the site shows a range
CRUST_CAP = {"hard": 50, "light": 60}   # highest day score on an unburied crust
CRUST_CAP_GROOMED = 68                   # grooming: the cap eases 5 points a day, up to this
WIND_DAMAGE_KMH, WIND_DAMAGE_H = 50, 12  # 12+ h of 50+ km/h in 72 h, little fresh: wind-affected
BASE_FULL_CM = 150      # settled base for full base marks (owner preference); linear below
BASE_SHARE = 1 / 3      # base is a third of the surface part (5 of 15 points)
BASE_SETTLE = 0.35      # forecast new snow adds about a third of its depth to the settled base
# Points per part: five moved from temperature (near full marks most days) to snow after the
# five-reviewer pass of Dec 2026.
WEIGHTS = {"fresh": 30, "wind": 20, "vis": 20, "temp": 15, "surface": 15}


def hour_visibility(snow, cloud, cloud_low, vis, rh, ghi, elev):
    """How well you can see the snow in one hour, 0 (whiteout or fog) to 1 (clear shadows).

    Whiteout: 1+ cm/h or fog / socked-in low cloud. Lighter snowfall caps it. Otherwise flat light judged from how much
    sunshine gets through (clearness: thin high cloud stays bright, thick grey doesn't). Low
    sun or no radiation: fall back to cloud cover.
    """
    fog = (cloud_low is not None and cloud_low > 80) or (vis is not None and vis < 1.0) or \
        (cloud_low is None and vis is None and rh is not None and rh >= 97 and cloud is not None and cloud > 90)
    if snow >= 1.0 or fog:
        return 0.0
    cap = interp(snow, VIS_SNOW)
    kt = clearness(ghi, elev)
    if kt is not None:
        return min(cap, interp(kt, VIS_KT))
    if cloud is not None and cloud > 85:
        return min(cap, 0.4)       # overcast: flat light up high
    if cloud is not None and cloud > 60:
        return min(cap, 0.75)      # mostly cloudy
    if cloud is not None and cloud >= 40:
        return min(cap, 0.9)
    return cap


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


def chair_when(chill):
    """When deep cold on the chairs eases, from {hour: wind chill}: ' until 11 am', ' at 9 am, −29° by 1 pm' or ''."""
    clock = lambda h: "noon" if h == 12 else f"{h % 12 or 12} {'am' if h < 12 else 'pm'}"  # noqa: E731
    cold = [h for h, v in chill.items() if v <= FROSTBITE]
    if cold[-1] < max(chill):
        return f" until {clock(cold[-1] + 1)}"
    low = min(chill, key=chill.get)
    later = {h: v for h, v in chill.items() if h > low}
    if later and max(later.values()) - chill[low] >= 4:
        h = max(later, key=later.get)
        return f" at {clock(low)}, \u2212{-later[h]}° by {clock(h)}"
    return ""


def ski_rating(d, cfg, hourly, times, day_idx, daily_dist, surface, now_i, pool=None, base=None,
               seen=None, ens_vis=1.0, last_snow=None):
    """Rate a ski day 0-100.

    Every scenario (each deterministic run and ensemble member, weighted like the
    blend) is rated as a whole day; the headline is the weighted average, and we
    report the chance of a great day (78+). The ski day's own hours always use each
    scenario's own weather, past or not: an average of many skies has less fog and flat
    light than any of them, so switching to it made the score climb through the day.
    Only snow already on the ground is measured (the blend).

    seen: {hour index: visibility read off the webcams} for hours already past.
    ens_vis: correction for ensemble members, which have no low cloud or fog data.
    last_snow: ISO time of the last report of 5+ cm in 24 h, for spells longer than the data.

    Components (points): see WEIGHTS. Rain at the Village caps the day at 30; an unburied
    melt-freeze crust caps it at 50 (hard) or 60 (light), easing with grooming and new
    snow; wind that stops lifts, whiteouts and deep cold cap it too.
    """
    hp = cfg["headline_point"]
    H, S = hourly[hp], hourly.get("summit", hourly[hp])
    lift0, lift1 = cfg["lift_hours"]
    idxs = day_idx[d]
    lift = [i for i in idxs if lift0 <= int(times[i][11:13]) < lift1]
    if not lift:
        return None
    i9 = lift[0]
    early = [i for i in lift if int(times[i][11:13]) < 14]      # snow you still get to ski
    night = [i for i in idxs if int(times[i][11:13]) < lift0]     # 00-09 for the refreeze
    sn = H["snow"]
    s24 = sum(sn[i] or 0 for i in range(max(0, i9 - 24), i9))
    s96 = sum(sn[i] or 0 for i in range(max(0, i9 - FRESH_WINDOW_H), i9))
    overnight = sum(sn[i] or 0 for i in range(max(0, i9 - 17), i9))  # 16:00 -> 09:00
    during = sum(sn[i] or 0 for i in lift)

    blend_scn = {"w": 1.0, "kind": "blend", "snow": sn, "rain": H["rain"], "temp": H["temp"],
                 "wind": H["wind"], "cloud": H["cloud"], "cloud_low": H["cloud_low"], "vis": H["vis"],
                 "gust": S["gust"], "w700": S["w700"], "wind_s": S["wind"],
                 "ghi": H.get("ghi"), "dni": H.get("dni"), "dhi": H.get("dhi"), "rh": H.get("rh")}
    elev = H.get("sun_elev") or [None] * len(sn)
    kv = EXPOSURE.get(hp, 0.3)

    def val(sc, key, i):
        """Scenario value at hour i. Snow already fallen, days before this one and gaps use the blend."""
        arr = sc.get(key)
        own = i >= now_i or (key != "snow" and i >= idxs[0])
        v = arr[i] if arr is not None and own else None
        if v is None:
            b = blend_scn.get(key)
            v = b[i] if b is not None else None
        return v

    # ---- surface state from the tracker (blend): crust severity, burial, age
    surf = surface[hp].get(d, {})
    if surf.get("crust"):
        buried = surf.get("buried_cm") or 0
        sev = surf.get("severity") or "light"
        cb = 0.1 if sev == "hard" else 0.2
        crust_score = cb + (1 - cb) * min(1, buried / BURY_FULL)
        cap0 = CRUST_CAP[sev]
        crust_cap = max(min(cap0 + 5 * (surf.get("age_d") or 0), CRUST_CAP_GROOMED),
                        interp(buried, [(BURY_START, cap0), (BURY_FULL, 100)]))
        dust = 0.5 + 0.5 * min(1, max(0, (buried - BURY_START) / (BURY_FULL - BURY_START)))
    else:
        crust_score, crust_cap, dust = 1.0, 100, 1.0
    # ---- base depth: the resort's settled base, plus a third of the forecast snow since
    base_cm = base_f = None
    if base and base.get("cm"):
        base_cm = float(base["cm"])
        at = base.get("at")
        r_i = next((k for k, ts in enumerate(times) if at and ts >= at[:13] + ":00"), None)
        if r_i is not None and i9 > r_i:
            base_cm += BASE_SETTLE * sum(sn[k] or 0 for k in range(r_i, i9))
        base_f = min(1.0, base_cm / BASE_FULL_CM)
    def snow_age(sc):
        """Days from the last SNOW_DAY_CM in 24 h to 9 am on the day (at least this, if the data starts later)."""
        run = 0.0
        last = 0
        s = [val(sc, "snow", i) or 0 for i in range(i9)]
        for i, x in enumerate(s):
            run += x - (s[i - 24] if i >= 24 else 0)
            if run >= SNOW_DAY_CM - 1e-6:
                last = i
        age = (i9 - last) / 24
        if last_snow:
            gap = dt.datetime.fromisoformat(times[i9]) - dt.datetime.fromisoformat(last_snow)
            if gap.total_seconds() >= 0:
                known = gap.total_seconds() / 86400
                age = known if last == 0 else min(age, known)
        return age
    md = (int(d[5:7]), int(d[8:10]))
    spring = (3, 10) <= md <= (6, 30)
    lm = surf.get("last_melt")
    recent_melt = bool(lm) and 0 <= (dt.date.fromisoformat(d) - dt.date.fromisoformat(lm)).days <= 3

    def rate(sc):
        ens = sc["kind"] == "ens"
        # ---- fresh snow: last 5 days on a smooth taper (cosine: gentle at the start and the
        # end, no cliff), plus 75% of what falls before 2 pm
        # Felt wind up top for every hour from 5 days back to the end of lift hours:
        # summit gust or 80% of free-air wind at summit height
        lo, hi = max(0, i9 - FRESH_WINDOW_H), lift[-1]

        def felt_at(i):
            r700 = val(sc, "w700", i)   # members carry their parent model's 700 hPa wind
            g = val(sc, "gust", i)
            return None if g is None and r700 is None else max(g or 0, 0.8 * (r700 or 0))
        fw = [felt_at(i) for i in range(lo, hi + 1)]
        # Wind history on the snow: for snow falling at hour i, the strongest 3-hour wind
        # between then and the end of the ski day (wind-packed / scoured snow)
        r3 = []
        for k in range(len(fw)):
            win = [x for x in fw[max(0, k - 2):k + 1] if x is not None]
            r3.append(sum(win) / len(win) if win else 0)
        smax = r3[:]
        for k in range(len(smax) - 2, -1, -1):
            smax[k] = max(smax[k], smax[k + 1])
        wfac = lambda i: interp(smax[i - lo], WIND_ON_SNOW)  # noqa: E731

        fresh = fresh_eff = 0.0
        for age in range(1, FRESH_WINDOW_H + 1):
            i = i9 - age
            if i < lo:
                break
            sv = (val(sc, "snow", i) or 0) * fresh_weight(age)
            fresh += sv
            fresh_eff += sv * wfac(i)
        early_snow = [(i, val(sc, "snow", i) or 0) for i in early]
        fresh_raw = fresh + 0.75 * sum(x for _, x in early_snow)
        fresh_eff += 0.75 * sum(x * wfac(i) for i, x in early_snow)
        # Fresh-snow points: wind-adjusted snow in 24 h buckets back from 9 am; each bucket
        # scored on the snow curve, then faded by its age (so a big storm still fades: the
        # 20 cm cap no longer hides the taper). Buckets combine like independent chances.
        buckets = [0.0] * 5
        for age in range(1, FRESH_WINDOW_H + 1):
            i = i9 - age
            if i < lo:
                break
            buckets[min(4, (age - 1) // 24)] += (val(sc, "snow", i) or 0) * wfac(i)
        buckets[0] += 0.75 * sum(x * wfac(i) for i, x in early_snow)
        keep = 1.0
        for k, cm in enumerate(buckets):
            keep *= 1 - FRESH_DAY_W[k] * interp(cm, FRESH)
        f_points = 1 - keep

        # ---- felt wind for comfort: mean of the three windiest lift hours
        felt = [fw[i - lo] or 0 for i in lift]
        vwind = []
        for i in lift:
            r700 = val(sc, "w700", i)
            vwind.append(max(val(sc, "wind", i) or 0, kv * (r700 or 0)))   # estimated Village wind
        top = sorted(felt, reverse=True)[:3]
        wfelt = sum(top) / len(top) if top else None
        n_hold = sum(1 for g in felt if g >= HOLD_KMH)
        # Wind-affected surface: a long windy spell lately and little fresh snow since
        windy_h = sum(1 for k in range(max(0, i9 - 72 - lo), i9 - lo) if (fw[k] or 0) >= WIND_DAMAGE_KMH)
        wind_hit = windy_h >= WIND_DAMAGE_H and fresh_eff < 5

        # ---- visibility, graded per hour, on the same footing for every scenario:
        # whiteout (heavy snow, fog) -> 0; otherwise flat light judged from how much
        # sunshine gets through (clearness: thin high cloud stays bright, thick grey
        # doesn't). Low sun or no radiation: fall back to cloud cover.
        vis_scores, flat = [], 0
        for i in lift:
            cl, v = val(sc, "cloud_low", i), val(sc, "vis", i)
            if ens:
                cl, v = None, None  # members have neither: fog from humidity + cloud below
            own = sc["snow"][i] if sc["snow"][i] is not None else val(sc, "snow", i)
            x = hour_visibility(own or 0, val(sc, "cloud", i), cl, v, val(sc, "rh", i), val(sc, "ghi", i), elev[i])
            if ens:
                x *= ens_vis
            if seen and i in seen:      # what the cameras showed beats any model
                x = seen[i]
            flat += x <= 0.05
            vis_scores.append(x)
        f_vis = sum(vis_scores) / len(vis_scores)
        clouds = [x for x in (val(sc, "cloud", i) for i in lift) if x is not None]
        cmean = sum(clouds) / len(clouds) if clouds else None

        # ---- temperature: cold side two thirds Village feels-like (wind chill + sun), one
        # third wind chill on the upper chairs; actual temperature on the warm side
        lt = [x for x in (val(sc, "temp", i) for i in lift) if x is not None]
        tmean = sum(lt) / len(lt) if lt else None
        tmax = max(lt) if lt else None
        feels, chills = [], []
        for k, i in enumerate(lift):
            t = val(sc, "temp", i)
            if t is None:
                continue
            w = vwind[k]
            wc = wind_chill(t, w)
            if ens:   # members have total sunshine only; split it ourselves
                bonus = sun_bonus(w, elev[i], val(sc, "ghi", i), None, None, val(sc, "cloud", i))
            else:
                bonus = sun_bonus(w, elev[i], val(sc, "ghi", i), val(sc, "dni", i), val(sc, "dhi", i), val(sc, "cloud", i))
            chills.append(wc)
            feels.append(wc + bonus)
        fmean = sum(feels) / len(feels) if feels else tmean
        wcmin = min(chills) if chills else None
        # Up top: the same chairs, this scenario's temperature
        ups = [x for i in lift if (b := blend_scn["temp"][i]) is not None and (t := val(sc, "temp", i)) is not None
               and (x := chair_chill(S, i, t - b)) is not None]
        f_cold = None if fmean is None else interp(fmean, COLD)
        if ups and f_cold is not None:
            f_cold = (1 - CHAIR_SHARE) * f_cold + CHAIR_SHARE * interp(sum(ups) / len(ups), CHAIR_COLD)
        f_temp = 0.7 if tmean is None else min(f_cold, interp(tmean, WARM))
        nt = [x for x in (val(sc, "temp", i) for i in night) if x is not None]
        nmin = min(nt) if nt else None

        rain = sum(val(sc, "rain", i) or 0 for i in lift)
        # Corn: a real spring melt-freeze cycle (after ~10 March, recent melts, hard freeze
        # overnight, +3 to +8 C and mostly sunny, little new snow on top)
        corn = (spring and recent_melt and rain < 1 and nmin is not None and nmin <= -3
                and tmax is not None and 3 <= tmax <= 8 and (cmean is None or cmean < 50) and fresh_raw < 5)
        slush = (not corn and rain < 1 and tmax is not None and tmax >= 3 and nmin is not None and nmin > -1)
        f_fresh = f_points * dust    # dust on crust skis like the crust
        if corn:
            f_temp = max(f_temp, 0.9)
            f_fresh = max(f_fresh, 0.4)   # a good corn cycle is its own kind of good snow
        f = {"fresh": f_fresh, "wind": interp(wfelt, WIND) if wfelt is not None else 0.7,
             "vis": f_vis, "temp": f_temp}
        return {"f": f, "fresh": fresh_raw, "during": sum(val(sc, "snow", i) or 0 for i in lift), "fresh_eff": fresh_eff, "wfelt": wfelt, "hold": n_hold >= 2, "age": snow_age(sc),
                "flat": flat / len(lift), "cmean": cmean, "tmean": tmean, "tmax": tmax, "feels": fmean, "wcmin": wcmin,
                "rain": rain, "corn": corn, "slush": slush, "wind_hit": wind_hit}

    scens = []
    if pool:
        for sc in pool:
            if sc["w"] > 0:
                scens.append((sc["w"], rate(sc)))
    if not scens:
        scens = [(1.0, rate(blend_scn))]
    W = sum(w for w, _ in scens)
    scens = [(w / W, r) for w, r in scens]

    # ---- surface per scenario (crust from the tracker above; corn / slush / rain / wind here)
    totals = []
    for w, r in scens:
        cap = 100
        if r["rain"] >= 1:
            fs, cap = 0.0, RAIN_CAP
        elif r["corn"]:
            fs = 0.9          # the overnight crust softens to corn: no crust cap
        else:
            fs = interp(r["age"], SURFACE_AGE)
            if r["slush"]:
                fs = min(fs, 0.35)     # soft and wet; no cap (pleasant enough for most skiers)
            elif r["tmax"] is not None and r["tmax"] > 2:
                fs = min(fs, 0.8)      # softening, not a clean corn cycle
            if crust_score < 1.0:
                fs, cap = min(fs, crust_score), crust_cap
            if r["wind_hit"]:
                fs = min(fs, 0.6)
        r["f"]["cond"] = fs
        if base_f is not None:
            fs = (1 - BASE_SHARE) * fs + BASE_SHARE * base_f
        r["f"]["surface"] = fs
        if r["feels"] is not None:
            cap = min(cap, interp(r["feels"], COLD_CAP))   # a brutally cold day isn't saved by sun
        if r["wfelt"] is not None:
            cap = min(cap, interp(r["wfelt"], HOLD_CAP))   # nor new snow by chairs that aren't turning
        cap = min(cap, interp(r["f"]["vis"], WHITEOUT_CAP))
        t = min(sum(WEIGHTS[k] * (fs if k == "surface" else r["f"][k]) for k in WEIGHTS), cap)
        totals.append((w, t))

    total = int(round(_wmean(totals)))
    share = lambda cond: sum(w for w, r in scens if cond(r))  # noqa: E731
    # Chance of a great (78+) / epic (88+) day, smoothed: each scenario counts by how far
    # it sits from the line (6 points ~ the score's own uncertainty), not just which side.
    phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))  # noqa: E731
    p_great = sum(w * phi((t - GREAT) / 6) for w, t in totals)
    p_epic = sum(w * phi((t - 88) / 6) for w, t in totals)
    # Long range: averaging many futures can land a day in Great on a minority of good
    # ones. From LONG_LEAD days out, Great / Epic need at least half the chance behind them.
    lead_d = (dt.date.fromisoformat(d) - dt.date.fromisoformat(times[min(now_i, len(times) - 1)][:10])).days
    if lead_d >= LONG_LEAD:
        if total >= 88 and p_epic < 0.5:
            total = 87
        if total >= GREAT and p_great < 0.5:
            total = GREAT - 1
    # The middle half of the futures: what the site shows instead of one number from LONG_LEAD
    lo_hi, c = [], 0.0
    for t, w in sorted((t, w) for w, t in totals):
        c += w
        while len(lo_hi) < 2 and c >= (0.25, 0.75)[len(lo_hi)] - 1e-9:
            lo_hi.append(round(t))
    p_hold = share(lambda r: r["hold"])
    # Members of one ensemble share their parent model's ridge wind, so one windy model can look
    # like half the futures: count the separate models behind it
    src = [(sc.get("src"), r["hold"]) for sc, (_, r) in zip([s for s in pool or [] if s["w"] > 0], scens)]
    fam = {k: [h for q, h in src if q == k] for k in {q for q, _ in src}}
    hold_models = sum(sum(v) * 2 >= len(v) for v in fam.values())
    p_rain = share(lambda r: r["rain"] >= 1)
    p10 = share(lambda r: r["fresh"] >= 10)
    p5 = share(lambda r: r["fresh"] >= 5)
    p_corn, p_slush = share(lambda r: r["corn"]), share(lambda r: r["slush"])
    parts = {k: round(_wmean([(w, r["f"][k]) for w, r in scens]), 2) for k in ("fresh", "wind", "vis", "temp", "surface")}
    if base_f is not None:
        parts["base"] = round(base_f, 2)
    fresh_cm = _wmean([(w, r["fresh"]) for w, r in scens])
    fresh_med = _wmedian([(w, r["fresh"]) for w, r in scens])
    wmed = _wmedian([(w, r["wfelt"]) for w, r in scens if r["wfelt"] is not None])
    flat = _wmean([(w, r["flat"]) for w, r in scens])
    tmean = _wmedian([(w, r["tmean"]) for w, r in scens if r["tmean"] is not None])
    feels = _wmedian([(w, r["feels"]) for w, r in scens if r["feels"] is not None])
    cmean = _wmedian([(w, r["cmean"]) for w, r in scens if r["cmean"] is not None])
    forecast = len(scens) > 1

    # ---- reasons & flags
    reasons, flags = [], []
    future_frac = min(1.0, max(0, i9 - now_i) / FRESH_WINDOW_H)
    if future_frac > 0.5 and forecast:
        if p10 >= 0.15:
            reasons.append(f"{round(p10 * 100)}% chance of 10+ cm of fresh on the ground")
        elif p5 >= 0.2:
            reasons.append(f"{round(p5 * 100)}% chance of 5+ cm of fresh on the ground")
        elif (fresh_med or 0) < 1:
            reasons.append("probably no new snow")
    else:
        if overnight >= 10:
            reasons.append(f"{overnight:.0f} cm overnight")
        elif s24 >= 3:
            reasons.append(f"{s24:.0f} cm in the 24 h before lifts open")
        if s96 >= max(5, s24 + 3):
            reasons.append(f"{s96:.0f} cm in the {FRESH_WINDOW_H // 24} days before")
        elif s96 < 1 and during < 2:
            reasons.append("no new snow")
    dur = _wmedian([(w, r["during"]) for w, r in scens])
    if dur is not None and dur >= 5:
        reasons.append(f"~{dur:.0f} cm falling during the day")

    if wmed is not None:
        if wmed >= 70:
            reasons.append(f"very windy up top (~{wmed:.0f} km/h)")
        elif wmed >= 55:
            reasons.append(f"windy up top (~{wmed:.0f} km/h)")
        elif wmed >= 40:
            reasons.append(f"breezy up top (~{wmed:.0f} km/h)")
        elif wmed < 25:
            reasons.append("light wind")
    if p_hold >= 0.3 and hold_models >= min(2, len(fam) or 1) and lead_d <= HOLD_DAYS:
        flags.append("lift-hold")
        reasons.append("upper lifts may close because of wind")

    if flat >= 0.5:
        reasons.append("flat light likely" + (" (ski the trees)" if (fresh_med or 0) >= 10 else ""))
    elif parts["vis"] <= 0.5:
        reasons.append("overcast, flat light")
    elif parts["vis"] <= 0.8:
        reasons.append("cloudy, some flat light")
    elif cmean is not None and cmean < 25:
        reasons.append("sunny")

    # Frostbite: judged on the upper chairs, as on the Today card
    chill = {int(times[i][11:13]): round(x) for i in lift if (x := chair_chill(S, i)) is not None}
    wc_top = min(chill.values()) if chill else None
    wcmin = _wmedian([(w, r["wcmin"]) for w, r in scens if r["wcmin"] is not None])
    if wc_top is not None and wc_top <= FROSTBITE:
        flags.append("frostbite")
        reasons.append(f"upper chairs feel like \u2212{-wc_top}°{chair_when(chill) if lead_d <= 3 else ''}: "
                       f"{'high ' if wc_top <= FROSTBITE_HIGH else ''}frostbite risk")
    elif feels is not None and feels <= -25:
        reasons.append(f"cold (feels like {feels:.0f}°)")

    if p_rain >= 0.5:
        flags.append("rain")
        reasons.append("rain likely at the Village" if forecast else "rain at the Village")
    elif p_rain >= 0.15:
        reasons.append(f"{round(p_rain * 100)}% chance of rain at the Village")
    if p_corn >= 0.5:
        reasons.append("spring corn (best 11 am–2 pm)")
    elif p_slush >= 0.5:
        reasons.append("slushy, no overnight freeze")
    elif surf.get("crust"):
        flags.append("crust")
        b = surf.get("buried_cm") or 0
        reasons.append(("hard crust" if surf.get("severity") == "hard" else "melt-freeze crust")
                       + (f", {b:.0f} cm on top" if b >= 2 else ""))
    if share(lambda r: r["wind_hit"]) >= 0.5:
        reasons.append("wind-affected snow")
    age = _wmedian([(w, r["age"]) for w, r in scens])
    if age >= 7 and not surf.get("crust") and p_corn < 0.5 and p_slush < 0.5:
        reasons.append("runs getting firmer if it stays dry" if lead_d >= LONG_LEAD else
                       f"firmer runs: {age:.0f} days since a good snowfall")
    if base_cm is not None and base_cm < 80:
        reasons.append(f"thin base (~{base_cm:.0f} cm)")

    label = next(lbl for thr, lbl in LABELS if total >= thr)
    return {
        "score": total, "label": label, "reasons": reasons[:5], "flags": flags, "parts": parts, "weights": WEIGHTS,
        "range": lo_hi, "p_great": round(p_great, 2), "great_at": GREAT, "p_hold": round(p_hold, 2), "p_rain": round(p_rain, 2),
        "n_scenarios": len(scens),
        "fresh_cm": round(fresh_cm, 1), "p_fresh10": round(p10, 2), "snow_24h": round(s24, 1),
        "snow_96h": round(s96, 1), "overnight_cm": round(overnight, 1), "during_cm": round(during, 1),
        "wind_felt": None if wmed is None else round(wmed),
        "t_lift": None if tmean is None else round(tmean, 1),
        "feels_like": None if feels is None else round(feels),
        "wind_chill_min": None if wcmin is None else round(wcmin),
        "wind_chill_top": None if wc_top is None else round(wc_top),
        "p_epic": round(p_epic, 2), "snow_age_d": round(age, 1), "from_cams_h": len([i for i in lift if seen and i in seen]),
        "base_cm": None if base_cm is None else round(base_cm),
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
