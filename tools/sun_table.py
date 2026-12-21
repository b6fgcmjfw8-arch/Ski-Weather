"""One-off: when each run is in direct sun, by month. Writes config/sun.json.

For points along each run (OpenStreetMap), traces the terrain skyline (SRTM elevation,
~30 m) and checks whether the sun is above it and shining on the slope. Trees are not
modelled, so treed runs are shadier than this in midwinter.

Usage: python tools/sun_table.py <osm overpass json> <N51W116.hgt>   (needs numpy)
"""
import json
import math
import os
import re
import sys

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
# declination on about the 15th of the month; Alberta stays on UTC-6 all year
DECL = {11: (-18.4, 15.4), 12: (-23.3, 4.7), 1: (-21.2, -9.2), 2: (-12.8, -14.2), 3: (-2.2, -8.9), 4: (9.7, -0.2), 5: (18.8, 3.7)}
HOURS = range(9, 17)
LAT = 51.08

osm, hgt = sys.argv[1:3]
D = np.frombuffer(open(hgt, "rb").read(), ">i2").reshape(3601, 3601).astype(float)
MX = 111200 * math.cos(math.radians(LAT))


def el(la, lo):
    y, x = (52 - la) * 3600, (lo + 116) * 3600
    y, x = np.clip(y, 0, 3599.0), np.clip(x, 0, 3599.0)
    i, j = y.astype(int), x.astype(int)
    a, b = y - i, x - j
    return D[i, j] * (1 - a) * (1 - b) + D[i + 1, j] * a * (1 - b) + D[i, j + 1] * (1 - a) * b + D[i + 1, j + 1] * a * b


def sun(month, h, lon=-115.77):
    d, eot = DECL[month]
    dec, la = math.radians(d), math.radians(LAT)
    ha = math.radians(15 * (h + 6 + lon / 15 + eot / 60 - 12))
    alt = math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha))
    az = math.atan2(math.sin(ha), math.cos(ha) * math.sin(la) - math.tan(dec) * math.cos(la)) + math.pi
    return alt, az


def lit(P, alt, az):
    """Share of points P in direct sun."""
    if alt <= 0:
        return 0.0
    la, lo = P[:, 0:1], P[:, 1:2]
    z = el(la, lo) + 3
    d = np.concatenate([np.arange(60, 3000, 30), np.arange(3000, 20000, 100)])[None, :]
    e = el(la + d * math.cos(az) / 111200, lo + d * math.sin(az) / MX)
    sky = np.arctan2(e - z - d * d / 14e6, d).max(axis=1)
    k = 45
    dn = (el(la + k / 111200, lo) - el(la - k / 111200, lo)) / (2 * k)
    de = (el(la, lo + k / MX) - el(la, lo - k / MX)) / (2 * k)
    face = (-de * math.cos(alt) * math.sin(az) - dn * math.cos(alt) * math.cos(az) + math.sin(alt))[:, 0]
    return float(((alt > sky) & (face > 0)).mean())


norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
W = {}
for e in json.load(open(osm))["elements"]:
    t = e.get("tags", {})
    if e["type"] == "way" and t.get("piste:type") == "downhill" and t.get("name"):
        W.setdefault(norm(t["name"]), []).extend((p["lat"], p["lon"]) for p in e["geometry"])
runs = json.load(open(os.path.join(ROOT, "config", "terrain.json")))["runs"]
out, miss = {}, []
for n in runs:
    P = W.get(norm(n))
    if not P:
        miss.append(n)
        continue
    P = np.array(P[::max(1, len(P) // 40)])
    out[n] = {str(m): [round(100 * lit(P, *sun(m, h + 0.5))) for h in HOURS] for m in DECL}
with open(os.path.join(ROOT, "config", "sun.json"), "w") as f:
    f.write('{"_note": "Percent of each run in direct sun in the middle of each hour from 9 to 16 local, by month. '
            'Made by tools/sun_table.py from OpenStreetMap (ODbL) runs and SRTM elevation; trees not modelled.",\n"runs": {\n')
    f.write(",\n".join(f"{json.dumps(n)}: {json.dumps(v, separators=(',', ':'))}" for n, v in out.items()) + "\n}}\n")
print(len(out), "runs; missing:", miss)
for n in ("Sunshine Coast", "Wildfire", "Bye Bye Bowl", "Creek Run", "Green Run", "Wolverine", "Strawberry Face", "Tin Can Alley", "Wawa Bowl"):
    print(n, out.get(n, {}).get("12"), out.get(n, {}).get("3"))
