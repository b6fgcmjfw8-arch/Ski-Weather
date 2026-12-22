"""Observations: Sunshine's snow report and the Alberta snow pillow at the Village.

- Resort report (https://www.skibanff.com): overnight / 24 h / 7 day / base, upper
  and mid mountain, plus the resort's own text forecast. Scraped from HTML.
- Alberta Environment snow pillow 05BB803 "Sunshine Village - EPA" (~2190 m):
  snow water equivalent (SW, mm) and precipitation (PC, mm per 15 min), last ~5 days.
  Provisional data, Government of Alberta.
"""
import datetime as dt
import html
import json
import re
import statistics
import urllib.request

RESORT_URL = "https://www.skibanff.com/the-mountain/mountain-report/current-conditions"
PILLOW_URL = "https://rivers.alberta.ca/apps/Basins/data/figures/river/abrivers/stationdata/M_{p}_05BB803_table.json"
UA = "Mozilla/5.0 (compatible; ski-weather-dashboard/1.0; personal non-commercial)"


def _get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def _text(page):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S | re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "\n", t))
    lines = [ln.strip() for ln in t.split("\n")]
    return [ln for ln in lines if ln]


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def parse_resort(page):
    L = _text(page)
    out = {"source": RESORT_URL}

    def block(title, labels):
        try:
            i = L.index(title)
        except ValueError:
            return None
        res = {}
        j = i + 1
        while j < min(len(L), i + 60) and len(res) < len(labels):
            for key, names in labels.items():
                if key not in res and L[j] in names:
                    # value is the next line, unit 'cm' follows
                    if j + 2 < len(L) and L[j + 2] == "cm":
                        res[key] = _num(L[j + 1])
            j += 1
        return res

    labels = {"overnight": {"Overnight"}, "h24": {"24hr", "24 Hours"}, "d7": {"7 Day", "7 Days"},
              "base": {"Base", "Settled Base"}, "season": {"Cumulative"}}
    out["upper"] = block("Upper Mountain Snow Report", labels)
    out["mid"] = block("Mid Mountain Snow Report", labels)
    for ln in L:
        m = re.match(r"Updated:\s*(.+)", ln)
        if m:
            out["updated"] = m.group(1).strip()
            break
    # Resort (forecaster) text forecast
    try:
        i = L.index("Extended Forecast")
        fc = {"periods": []}
        for ln in L[i:i + 6]:
            m = re.match(r"Forecast updated:\s*(.+)", ln)
            if m:
                fc["updated"] = m.group(1)
        if "Summary" in L[i:i + 8]:
            k = L.index("Summary", i)
            fc["summary"] = L[k + 1]
        names = {"Today", "Tonight", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                 "Saturday", "Sunday"}
        names |= {n + " night" for n in list(names)} | {n + " Night" for n in list(names)}
        j = i
        while j < min(len(L), i + 400):
            if L[j] in names and j + 2 < len(L) and L[j + 2] == "°C":
                p = {"name": L[j], "temp": _num(L[j + 1])}
                k = j + 3
                while k < min(len(L), j + 40) and L[k] not in names:
                    if L[k] in ("High", "Low"):
                        p["kind"] = L[k]
                        if k + 1 < len(L):
                            p["text"] = L[k + 1]
                    if L[k].startswith("Freezing level") and k + 2 < len(L) and L[k + 2] == "m":
                        p["fzl"] = _num(L[k + 1])
                    if L[k].startswith("Ridge wind"):
                        p["ridge_dir"] = L[k].replace("Ridge wind", "").strip(" :")
                        for kk in range(k + 1, min(len(L), k + 5)):
                            if kk + 1 < len(L) and L[kk + 1] == "km/h":
                                p["ridge_kmh"] = _num(L[kk])
                                break
                    if L[k].startswith("Precipitation"):
                        nxt = L[k + 1] if k + 1 < len(L) else ""
                        p["precip"] = nxt if nxt not in names else ""
                    k += 1
                fc["periods"].append(p)
                j = k
                continue
            j += 1
        out["forecast"] = fc
    except ValueError:
        pass
    return out


def fetch_resort():
    return parse_resort(_get(RESORT_URL))


def _rows(param):
    data = json.loads(_get(PILLOW_URL.format(p=param)))
    rows = data[0]["data"] if isinstance(data, list) else data["data"]
    if isinstance(rows, str):
        rows = json.loads(rows.replace("'", '"'))
    out = []
    for t, v in rows:
        try:
            out.append((t[:16].replace(" ", "T"), float(v)))
        except (TypeError, ValueError):
            continue
    return out


def fetch_pillow():
    sw, pc = _rows("SW"), _rows("PC")
    return {"station": "05BB803 Sunshine Village (Alberta Environment, provisional)",
            "swe": sw, "precip": pc}


def swe_at(sw, ts, window_h=1):
    """Median SWE within +/- window of a local timestamp 'YYYY-MM-DDTHH:MM' (noise-robust)."""
    import datetime as dt
    t0 = dt.datetime.fromisoformat(ts)
    vals = [v for t, v in sw if abs((dt.datetime.fromisoformat(t) - t0).total_seconds()) <= window_h * 3600]
    return statistics.median(vals) if vals else None


# ------------------------------------------------------------------ lifts & trails

# Sunshine's sensors stamp their readings in standard time, an hour behind Alberta's clocks
# (UTC-6 all year since 2026). The stored history keeps their own stamps.
SENSOR_LAG = dt.timedelta(hours=1)

WEBCAMS_URL = "https://www.skibanff.com/the-mountain/mountain-report/webcams"


def parse_webcam_temps(page):
    """Temperature, elevation and time shown with each webcam on Sunshine's webcam page.

    The cameras share a few on-mountain sensors (the Village cams all show one reading).
    Returns [{id, name, elev_m, time (local 'YYYY-MM-DDTHH:MM'), temp_c}].
    """
    out = []
    for m in re.finditer(
            r'cameras\.skibanff\.com/dynamic/(\d+)m[^"]*"\s+alt="([^"]*)".*?<span class="d-block h4 m-b-1">\s*(\d+)M[^<]*</span>'
            r'\s*([\d-]+ [\d:]+)\s*</div>\s*<div class="d-flex temps">\s*<div class="lh-1 weather-data">\s*'
            r'<span class="value">\s*(-?[\d.]+)\s*</span>\s*<sup class="t-label unit">\s*&deg;C', page, re.S):
        cid, name, elev, when, temp = m.groups()
        out.append({"id": cid, "name": html.unescape(name).strip(), "elev_m": int(elev),
                    "time": when.strip().replace(" ", "T")[:16], "temp_c": float(temp)})
    return out


def fetch_webcam_temps():
    return parse_webcam_temps(_get(WEBCAMS_URL))


LIFTS_URL = "https://www.skibanff.com/the-mountain/mountain-report/lifts-trails-report"


def _hidden(block, cls):
    m = re.search(cls + r'[^>]*>\s*<span class="visually-hidden">\s*([^<]+?)\s*</span>', block)
    return html.unescape(m.group(1).strip()) if m else None


def _title(block):
    """Name = first text run inside the title div, after an optional difficulty icon."""
    m = re.search(r'class="h4 m-0 title">\s*(?:<div class="f-icon icon-level.*?</div>)?\s*([^<]+)', block, re.S)
    return html.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else None


def parse_lifts(page):
    """Sunshine's Lifts & Trails Report (server-rendered Drupal)."""
    out = {"source": LIFTS_URL, "lifts": [], "areas": []}
    lifts_part = page.split('class="row trails"')[0]
    trails_part = page.split('class="row trails"')[1] if 'class="row trails"' in page else ""
    for blk in re.split(r'(?=<div data-history-node-id="\d+" class="node node--type-lift)', lifts_part)[1:]:
        name = _title(blk)
        hours = re.search(r'class="t-micetype[^"]*hours">\s*([^<]+?)\s*</div>', blk)
        out["lifts"].append({"name": name, "hours": hours.group(1).strip() if hours else None,
                             "status": _hidden(blk, "icon-status")})
    for sec in re.split(r"(?=<details>)", trails_part)[1:]:
        sm = re.search(r"<summary[^>]*>(.*?)</summary>", sec, re.S)
        area = html.unescape(re.sub(r"<[^>]+>", "", sm.group(1))).strip() if sm else "Other"
        trails = []
        for blk in re.split(r'(?=<div data-history-node-id="\d+" class="node node--type-trail)', sec)[1:]:
            trails.append({"name": _title(blk), "level": _hidden(blk, "icon-level"),
                           "groomed": _hidden(blk, "icon-condition") == "Groomed",
                           "status": _hidden(blk, "icon-status")})
        if trails:
            out["areas"].append({"name": area, "trails": trails})
    lifts, trails = out["lifts"], [t for a in out["areas"] for t in a["trails"]]
    out["summary"] = {
        "lifts_open": sum(1 for x in lifts if x["status"] == "Open"), "lifts_total": len(lifts),
        "trails_open": sum(1 for t in trails if t["status"] == "Open"), "trails_total": len(trails),
        "groomed": sum(1 for t in trails if t["groomed"] and t["status"] == "Open"),
    }
    return out


def fetch_lifts():
    import time
    return parse_lifts(_get(f"{LIFTS_URL}?t={int(time.time())}"))  # bypass their CDN cache
