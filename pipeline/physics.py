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
    if t is None or wind_kmh is None or t > 10 or wind_kmh < 5:
        return t
    v = wind_kmh ** 0.16
    return 13.12 + 0.6215 * t - 11.37 * v + 0.3965 * t * v
