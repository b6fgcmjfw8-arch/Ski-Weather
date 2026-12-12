"""Model blending: weighted quantiles over deterministic models + ensemble members."""
from . import physics

HOURLY_VARS = ["temp", "rh", "gust", "wind", "cloud", "cloud_low", "vis", "fzl", "snow", "rain", "precip", "w700", "ghi", "dni", "dhi"]


def wquantiles(pairs, qs):
    """Weighted quantiles. pairs: list of (value, weight)."""
    pairs = [(v, w) for v, w in pairs if v is not None and w > 0]
    if not pairs:
        return [None] * len(qs)
    pairs.sort()
    total = sum(w for _, w in pairs)
    # Midpoint cumulative positions in [0,1]
    pos, c = [], 0.0
    for _, w in pairs:
        pos.append((c + w / 2) / total)
        c += w
    out = []
    for q in qs:
        if q <= pos[0]:
            out.append(pairs[0][0])
        elif q >= pos[-1]:
            out.append(pairs[-1][0])
        else:
            for i in range(1, len(pos)):
                if pos[i] >= q:
                    f = (q - pos[i - 1]) / (pos[i] - pos[i - 1])
                    out.append(pairs[i - 1][0] + f * (pairs[i][0] - pairs[i - 1][0]))
                    break
    return out


def wprob(pairs, threshold):
    pairs = [(v, w) for v, w in pairs if v is not None and w > 0]
    tot = sum(w for _, w in pairs)
    if not tot:
        return None
    return sum(w for v, w in pairs if v >= threshold) / tot


def derive_hourly(h):
    """From an Open-Meteo hourly dict (one model, one point) produce our variables."""
    n = len(h["time"])
    g = lambda k: h.get(k) or [None] * n  # noqa: E731
    t, rh, p = g("temperature_2m"), g("relative_humidity_2m"), g("precipitation")
    wind, gust = g("wind_speed_10m"), g("wind_gusts_10m")
    snow, rain = [], []
    for i in range(n):
        s, r = physics.partition(p[i], t[i], rh[i], wind[i])
        snow.append(s)
        rain.append(r)
    vis = [None if v is None else v / 1000.0 for v in g("visibility")]
    return {
        "time": h["time"], "temp": t, "rh": rh, "precip": p, "snow": snow, "rain": rain,
        "wind": wind, "gust": gust, "cloud": g("cloud_cover"), "cloud_low": g("cloud_cover_low"),
        "vis": vis, "fzl": g("freezing_level_height"), "om_snow": g("snowfall"),
        "snow_depth": g("snow_depth"), "code": g("weather_code"),
        "w700": g("wind_speed_700hPa"), "d700": g("wind_direction_700hPa"),
        "ghi": g("shortwave_radiation"), "dni": g("direct_normal_irradiance"), "dhi": g("diffuse_radiation"),
    }


def tier_for_lead(lead, wcfg):
    b = wcfg["tier_bounds_days"]
    if lead <= b["short"][1]:
        return "short"
    if lead <= b["mid"][1]:
        return "mid"
    return "long"


def normalise(d):
    s = sum(d.values())
    return {k: v / s for k, v in d.items()} if s else {}
