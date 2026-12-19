"""Environment Canada weather alerts (warnings, watches, advisories, special weather
statements) in effect for Sunshine Village or the town of Banff.

Source: MSC GeoMet's OGC API "weather-alerts" collection, which returns each alert with
the polygon of the forecast zone it covers. We keep alerts whose zone contains either
point and that haven't ended or been cancelled.

Writes site/data/alerts.json. If the fetch fails the previous file is left as it is, so a
brief outage doesn't drop an alert that's still in effect (the page shows when it was
last checked).

Usage: python -m pipeline.alerts --site site
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Edmonton")
URL = ("https://api.weather.gc.ca/collections/weather-alerts/items"
       "?f=json&lang=en&limit=100&bbox=-116.0,50.9,-115.3,51.4")
POINTS = {"Sunshine Village": (51.0785, -115.7631), "Banff": (51.1784, -115.5708)}
LINK = "https://weather.gc.ca/en/location/index.html?coords=51.178,-115.571"
ORDER = {"warning": 0, "watch": 1, "advisory": 2, "statement": 3}


def _in_ring(lon, lat, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def covers(geom, lat, lon):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    return any(_in_ring(lon, lat, p[0]) and not any(_in_ring(lon, lat, h) for h in p[1:])
               for p in polys)


def _local(iso):
    if not iso:
        return None
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t.astimezone(TZ).strftime("%Y-%m-%dT%H:%M")


def parse(doc, now):
    out = {}
    for f in doc.get("features", []):
        p, g = f["properties"], f.get("geometry")
        if (p.get("status_en") or "").lower() in ("ended", "cancelled"):
            continue
        exp = p.get("expiration_datetime")
        if exp and dt.datetime.fromisoformat(exp.replace("Z", "+00:00")) < now:
            continue
        where = [n for n, (lat, lon) in POINTS.items() if g and covers(g, lat, lon)]
        if not where:
            continue
        key = (p.get("alert_code"), p.get("alert_text_en"))   # same alert, several zones
        a = out.setdefault(key, {
            "type": p.get("alert_type"),
            "name": (p.get("alert_name_en") or "").capitalize(),
            "short": p.get("alert_short_name_en"),
            "colour": p.get("risk_colour_en"),
            "confidence": p.get("confidence_en"),
            "impact": p.get("impact_en"),
            "status": p.get("status_en"),
            "text": (p.get("alert_text_en") or "").strip(),
            "zone": p.get("feature_name_en"),
            "issued_local": _local(p.get("publication_datetime")),
            "starts_local": _local(p.get("validity_datetime")),
            "ends_local": _local(p.get("event_end_datetime")),
            "covers": [],
        })
        a["covers"] = sorted(set(a["covers"]) | set(where))
    return sorted(out.values(), key=lambda a: (ORDER.get(a["type"], 9), a["issued_local"] or ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    args = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "ski-weather-site"})
        with urllib.request.urlopen(req, timeout=40) as r:
            alerts = parse(json.load(r), now)
    except Exception as e:  # noqa: BLE001
        print(f"alerts: fetch failed, keeping previous: {e}", file=sys.stderr)
        return
    os.makedirs(os.path.join(args.site, "data"), exist_ok=True)
    with open(os.path.join(args.site, "data", "alerts.json"), "w") as f:
        json.dump({"checked_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "checked_local": now.astimezone(TZ).strftime("%Y-%m-%dT%H:%M"),
                   "source": LINK, "alerts": alerts}, f, separators=(",", ":"))
    print(f"alerts: {len(alerts)} in effect: {[a['name'] for a in alerts]}", file=sys.stderr)


if __name__ == "__main__":
    main()
