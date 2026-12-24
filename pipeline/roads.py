"""Road conditions for the drive from Calgary to Sunshine (Highway 1, then Sunshine Road),
as reported by 511 Alberta, in one plain sentence. What is reported, never "safe to drive".

Needs a 511 Alberta developer key in ALBERTA_511_KEY (a GitHub secret). Two calls a run; the
limit is ten a minute. If a call fails the previous file is left as it is, and the page stops
showing it once it is too old.

Usage: python -m pipeline.roads --site site
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Edmonton")
API = "https://511.alberta.ca/api/"
LINK = "https://511.alberta.ca/"
STALE_H = 18                 # a section not reported on for this long says nothing about now
INCIDENT_H = 12              # crashes and the like: only fresh ones (some entries sit there for years)
SNOW_CM = 3                  # snow by 9 am at the bottom of the hill worth leaving earlier for

# The drive, in order: (part, 511 section id, words in its description)
SECTIONS = [
    ("calgary", 1001, ("Hwy 22", "Old Banff Coach")), ("calgary", 238, ("Hwy 40", "Hwy 22")),
    ("calgary", 237, ("Lac des Arcs", "Hwy 40")), ("calgary", 235, ("Banff Park Gates", "Lac des Arcs")),
    ("park", 233, ("BEG", "Town of Banff")), ("park", 85, ("Town of Banff", "Taylor")),
    ("sunshine", 876, ("Upper Sunshine",)),
]
PARTS = ("calgary", "park", "sunshine")
ENDS = {"calgary": "to Canmore", "park": "to the Sunshine turnoff", "sunshine": "on Sunshine Road"}
NAMES = {"calgary": "Highway 1 between Calgary and Canmore", "park": "Highway 1 between Canmore and the Sunshine turnoff",
         "sunshine": "Sunshine Road"}
# Best to worst
COND = ["Bare Dry", "Bare Wet", "Ptly Cvd Snw", "Ptly Cvd Ice", "Cvd Snw", "Cvd Ice", "Travel Not Recommended", "Closed"]
WORDS = {"Bare Dry": "bare and dry", "Bare Wet": "bare but wet", "Ptly Cvd Snw": "partly snow-covered",
         "Ptly Cvd Ice": "partly ice-covered", "Cvd Snw": "snow-covered", "Cvd Ice": "ice-covered"}
# Worst first. "Shoulder Ice/Snow" is left out: it is there most of the winter and isn't the lane.
SLICK = [("Black Ice", "black ice"), ("Slippery", "slippery spots"), ("Packed Snow And Ice", "packed snow and ice"),
         ("Icy Sections", "icy sections"), ("Icy Wheel Paths", "icy wheel tracks"), ("Slush", "slush"), ("Frost", "frost")]
AIR = [("Fog", "fog"), ("Blowing Snow", "blowing snow"), ("Drifting Snow", "drifting snow"), ("Snowing", "falling snow"),
       ("Fog Patches", "fog patches"), ("Smoke", "smoke"), ("Strong Wind", "strong wind")]
# Where Highway 1 and Sunshine Road events count: Calgary's west edge to the hill
LAT, LON = (51.0, 51.25), (-115.80, -114.20)


def fetch(path, key):
    url = f"{API}{path}?{urllib.parse.urlencode({'key': key, 'format': 'json'})}"
    req = urllib.request.Request(url, headers={"User-Agent": "ski-weather-site"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            doc = json.load(r)
    except Exception as e:  # noqa: BLE001  never let the address, which holds the key, into a log
        raise RuntimeError(f"{path}: {type(e).__name__} {getattr(e, 'code', '')}".strip()) from None
    if not isinstance(doc, list):
        raise RuntimeError(f"{path}: unexpected answer")
    return doc


def _find(rows, sid, words):
    """A section by its description, so a renumbering can't point us at another road."""
    ok = [x for x in rows if all(w.lower() in (x.get("LocationDescription") or "").lower() for w in words)
          and re.match(r"(?i)(hwy 1|sunshine rd)\b(?!a)", (x.get("RoadwayName") or "").strip())]
    return next((x for x in ok if x.get("Id") == sid), ok[0] if ok else None)


def part_state(rows, now):
    """{part: {cond, slick, air, updated}}: the worst reported on any of its sections."""
    out = {}
    for part, sid, words in SECTIONS:
        x = _find(rows, sid, words)
        c = x and x.get("Primary Condition")
        if c not in COND or now.timestamp() - (x.get("LastUpdated") or 0) > STALE_H * 3600:
            continue
        more = {(s or "").strip() for s in x.get("Secondary Conditions") or []}
        p = out.setdefault(part, {"cond": c, "more": set(), "poor": False, "updated": x["LastUpdated"]})
        p["cond"] = max(p["cond"], c, key=COND.index)
        if "Travel Not Recommended" in more:
            p["cond"] = max(p["cond"], "Travel Not Recommended", key=COND.index)
        p["more"] |= more
        p["poor"] |= x.get("Visibility") == "Poor"
        p["updated"] = min(p["updated"], x["LastUpdated"])
    return out


def _say(cond, more, poor):
    slick = next((w for k, w in SLICK if k in more), None)
    air = "poor visibility" if poor else next((w for k, w in AIR if k in more), None)
    with_ = f"{slick} and {air}" if slick and poor else slick or air      # one hazard each keeps it a quick read
    base = "mostly bare" if cond == "Bare Dry" and slick else WORDS[cond]
    return f"{base}{' with ' + with_ if with_ else ''}"


def sentence(st):
    """One sentence for the whole drive; neighbouring parts in the same state are said once."""
    segs = []
    for p in PARTS:
        s = st.get(p)
        if not s or s["cond"] not in WORDS:
            continue
        bare = {"Bare Dry", "Bare Wet"}         # wet or dry isn't worth a stretch of its own
        if segs and (segs[-1]["cond"] == s["cond"] or {segs[-1]["cond"], s["cond"]} <= bare):
            segs[-1]["parts"].append(p)
            segs[-1]["cond"] = max(segs[-1]["cond"], s["cond"], key=COND.index)
            segs[-1]["more"] = segs[-1]["more"] | s["more"]
            segs[-1]["poor"] |= s["poor"]
        else:
            segs.append({"cond": s["cond"], "more": set(s["more"]), "poor": s["poor"], "parts": [p]})
    if not segs:
        return None
    if len(segs) == 1 and len(segs[0]["parts"]) == 3:
        text = f"{_say(segs[0]['cond'], segs[0]['more'], segs[0]['poor'])} all the way"
    else:
        bits = []
        for s in segs:
            first, last = s["parts"][0], s["parts"][-1]
            end = "to Sunshine" if last == "sunshine" and first != "sunshine" else ENDS[last]
            if not bits and first == "park":              # nothing reported before Canmore
                end = f"from Canmore {end}"
            bits.append(f"{_say(s['cond'], s['more'], s['poor'])} {end}")
        text = bits[0] if len(bits) == 1 else f"{', '.join(bits[:-1])}, then {bits[-1]}"
    return text[0].upper() + text[1:] + "."


def notices(st, events, now):
    """Closures, travel advisories and fresh incidents on the way: what may change the plan."""
    out = []
    for p in PARTS:
        c = st.get(p, {}).get("cond")
        if c == "Closed":
            out.append(f"{NAMES[p]} is reported closed.")
        elif c == "Travel Not Recommended":
            out.append(f"Travel is not recommended on {NAMES[p]}.")
    t = now.timestamp()
    for e in events:
        road, where = (e.get("RoadwayName") or "").strip(), (e.get("Latitude") or 0, e.get("Longitude") or 0)
        if not re.fullmatch(r"(?i)hwy[- ]1|sunshine (rd|road)\.?", road) or not (LAT[0] < where[0] < LAT[1] and LON[0] < where[1] < LON[1]):
            continue
        if (e.get("StartDate") or 0) > t or (e.get("PlannedEndDate") or t + 1) < t:
            continue
        fresh = t - max(e.get("StartDate") or 0, e.get("Reported") or 0) < INCIDENT_H * 3600
        if e.get("IsFullClosure") or (e.get("EventType") == "accidentsAndIncidents" and fresh):
            what = re.split(r"\s{2,}|\s*Activities:", (e.get("Description") or "").strip())[0].rstrip(". ")
            what = re.sub(r"(?i)\bhwy[- ]1\b", "Highway 1", what)
            if what and f"{what}." not in out:
                out.append(f"{what}.")
    return out[:3]


def overnight_snow(site, now_l):
    """Snow in the forecast at the bottom of the hill from now to 9 am, from mid-afternoon on."""
    if 9 <= now_l.hour < 15:
        return None
    try:
        with open(os.path.join(site, "data", "forecast.json")) as f:
            F = json.load(f)
        end = now_l.date() + dt.timedelta(days=now_l.hour >= 15)
        a, b = now_l.strftime("%Y-%m-%dT%H:%M"), f"{end}T09:00"
        cm = sum(s or 0 for t, s in zip(F["times"], F["hourly"]["base"]["snow"]) if a < t <= b)
    except (OSError, ValueError, KeyError):
        return None
    if cm < SNOW_CM:
        return None
    return f"About {round(cm)} cm of snow is forecast near Sunshine by 9 am{' tomorrow' if now_l.hour >= 15 else ''}: allow extra time."


def build(rows, events, site, now):
    now_l = now.astimezone(TZ)
    st = part_state(rows, now)
    loc = lambda s: dt.datetime.fromtimestamp(s, TZ).strftime("%Y-%m-%dT%H:%M")  # noqa: E731
    return {"checked_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": LINK,
            "updated_local": loc(min(s["updated"] for s in st.values())) if st else None,
            "line": sentence(st), "notices": notices(st, events, now), "snow": overnight_snow(site, now_l),
            "parts": {p: {"cond": s["cond"], "more": sorted(s["more"]), "updated_local": loc(s["updated"])} for p, s in st.items()}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    args = ap.parse_args()
    key = (os.environ.get("ALBERTA_511_KEY") or "").strip()
    if not key:
        print("roads: ALBERTA_511_KEY not set; skipping", file=sys.stderr)
        return
    now = dt.datetime.now(dt.timezone.utc)
    try:
        out = build(fetch("v3/get/winterroads", key), fetch("v2/get/event", key), args.site, now)
    except Exception as e:  # noqa: BLE001
        print(f"roads: keeping previous: {e}", file=sys.stderr)
        return
    os.makedirs(os.path.join(args.site, "data"), exist_ok=True)
    with open(os.path.join(args.site, "data", "roads.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"roads: {out['line']} {out['notices']} {out['snow'] or ''}", file=sys.stderr)


if __name__ == "__main__":
    main()
