"""Snow/rain partition and snow-to-liquid ratio at a given elevation.

We do NOT use Open-Meteo's `snowfall` field (it is liquid x 0.7 at the
model's grid elevation). Instead each elevation gets its own wet-bulb based
phase split and a temperature-dependent snow-to-liquid ratio (SLR).
"""
import math


def wet_bulb(t, rh):
    """Stull (2011) wet-bulb temperature, deg C. t in C, rh in %."""
    if t is None:
        return None
    if rh is None:
        return t - 1.0  # crude fallback: assume modest sub-saturation
    rh = max(5.0, min(100.0, rh))
    return (t * math.atan(0.151977 * math.sqrt(rh + 8.313659))
            + math.atan(t + rh) - math.atan(rh - 1.676331)
            + 0.00391838 * rh ** 1.5 * math.atan(0.023101 * rh) - 4.686035)


def snow_fraction(tw):
    """Fraction of precipitation falling as snow from wet-bulb temperature."""
    if tw is None:
        return 0.0
    if tw <= 0.0:
        return 1.0
    if tw >= 1.5:
        return 0.0
    return 1.0 - tw / 1.5


# (temperature C, SLR) anchor points; linear interpolation between them.
_SLR_TABLE = [(-30, 11), (-20, 12), (-18, 16), (-10, 16), (-7.5, 14),
              (-5, 13), (-3, 11), (-1, 9), (0, 8), (2, 7)]


def slr(t, wind_kmh=None):
    """Snow-to-liquid ratio (cm of snow per cm of water)."""
    if t is None:
        return 10.0
    pts = _SLR_TABLE
    if t <= pts[0][0]:
        r = pts[0][1]
    elif t >= pts[-1][0]:
        r = pts[-1][1]
    else:
        r = pts[-1][1]
        for (t0, r0), (t1, r1) in zip(pts, pts[1:]):
            if t0 <= t <= t1:
                r = r0 + (r1 - r0) * (t - t0) / (t1 - t0)
                break
    if wind_kmh is not None and wind_kmh > 40:
        r *= 0.8  # wind-packed, broken crystals
    return min(r, 18.0)


def partition(precip_mm, t, rh, wind):
    """Return (snow_cm, rain_mm) for one hour."""
    if precip_mm is None:
        return None, None
    if precip_mm <= 0:
        return 0.0, 0.0
    f = snow_fraction(wet_bulb(t, rh))
    snow_cm = precip_mm * f * slr(t, wind) / 10.0
    rain_mm = precip_mm * (1.0 - f)
    return snow_cm, rain_mm


def wind_chill(t, wind_kmh):
    if t is None or wind_kmh is None or t > 10:
        return t
    if wind_kmh < 5:      # Environment Canada's low-wind formula: meets the usual one at 5 km/h
        return t + (-1.59 + 0.1345 * t) / 5 * wind_kmh
    v = wind_kmh ** 0.16
    return 13.12 + 0.6215 * t - 11.37 * v + 0.3965 * t * v


CHAIR_KMH = 18               # a moving express chair makes its own wind, even on a calm day


def chair_chill(H, i, warmer=0.0):
    """Wind chill on an upper chair over the hour from index i. H is the summit's hourly data.
    The one measure of cold up top for the whole site."""
    def mean(a):
        return None if not a or i + 1 >= len(a) or a[i] is None or a[i + 1] is None else (a[i] + a[i + 1]) / 2
    t = mean(H["temp"])
    return None if t is None else wind_chill(t + warmer, max(mean(H.get("wind_est")) or 0, CHAIR_KMH))


# ------------------------------------------------------------------ sun
#
# Feels-like for a skier = wind chill + a sun bonus. Method (reviewed by an expert
# pass): absorbed solar on a standing person from direct, diffuse and snow-reflected
# light, divided by a wind-dependent heat-transfer coefficient, de-rated for shade /
# turning / lift rides and capped so it can't make -20 feel like spring.

SUN_FACTOR = 0.5     # exposure de-rating (main tuning knob)
# Share of the free-air (700 hPa) wind that reaches each point, on top of the model's
# smoothed 10 m wind. Judgement calls: treed base, partly sheltered Village bowl, ridge.
EXPOSURE = {"base": 0.2, "mid": 0.0, "summit": 0.6}   # Village: model wind as is (owner preference)
SUN_CAP = 8.0        # max bonus, C
SNOW_ALBEDO = 0.8


def solar_elevation(utc_dt, lat, lon):
    """Solar elevation angle in degrees (NOAA-style approximation, ~0.5 deg)."""
    n = utc_dt.timetuple().tm_yday
    hour = utc_dt.hour + utc_dt.minute / 60
    B = math.radians(360 / 365 * (n - 81))
    eot = 9.87 * math.sin(2 * B) - 7.53 * math.cos(B) - 1.5 * math.sin(B)  # minutes
    decl = math.radians(23.44) * math.sin(math.radians(360 / 365 * (n - 81)))
    solar_time = hour + lon / 15 + eot / 60
    H = math.radians(15 * (solar_time - 12))
    phi = math.radians(lat)
    s = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(H)
    return math.degrees(math.asin(max(-1.0, min(1.0, s))))


def sun_bonus(wind_kmh, elev, ghi=None, dni=None, dhi=None, cloud=None):
    """Degrees C the sun adds to how warm it feels. 0 at night / low sun."""
    if elev is None or elev < 3:
        return 0.0
    s = math.sin(math.radians(elev))
    if ghi is None:
        if cloud is None:
            return 0.0
        c = max(0.0, min(1.0, cloud / 100))
        ghi = 1200 * s * math.exp(-0.06 / s) * (1 - 0.75 * c ** 3.4)
    if ghi < 20:
        return 0.0
    if dni is None or dhi is None:
        kt = ghi / (1361 * s)
        fd = max(0.15, min(1.0, 1.4 - 1.6 * kt))
        dhi = fd * ghi
        dni = (ghi - dhi) / max(s, 0.1)
    fp = 0.308 * math.cos(math.radians(elev * (0.998 - elev ** 2 / 50000)))   # projected area
    q = 0.7 * (0.36 * (dhi + SNOW_ALBEDO * ghi) + 0.725 * fp * dni)        # absorbed, W/m2
    v = max(0.67 * (wind_kmh or 0) / 3.6, 1.34)                             # m/s at body height
    h = 3.0 + 8.3 * v ** 0.6                                                # W/m2K
    return min(SUN_CAP, SUN_FACTOR * q / h)


def feels_like(t, wind_kmh, elev=None, ghi=None, dni=None, dhi=None, cloud=None):
    """Skier feels-like: wind chill plus sun bonus."""
    if t is None:
        return None
    return wind_chill(t, wind_kmh) + sun_bonus(wind_kmh, elev, ghi, dni, dhi, cloud)
