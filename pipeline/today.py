"""Outlook for the ski day: when the snow stops, cloud, how well you can see, wind and cold.

Worked out in code from the hourly forecast every time the site updates (no AI), then
corrected by the latest webcam reading. After the lifts close it covers tomorrow.

Writes site/data/today.json. The AI writer (pipeline/summary.py) builds on the same facts.

Usage: python -m pipeline.today --site site
"""
import argparse
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

from .physics import chair_chill, solar_elevation

TZ = ZoneInfo("America/Edmonton")
ROLL_MIN = 16 * 60 + 15      # from 4:15 pm the outlook (and the AI plan) is about tomorrow
LIFTS_OPEN, LIFTS_CLOSE = "09:30", "16:30"
SLOTS = range(9, 17)         # hours shown: 9-10 am ... 4-5 pm (lifts 9:30-4:30)
SNOWING, FLURRY = 0.25, 0.1  # cm in an hour: webcams call it snowing from about 0.25
GAP_H = 2                    # a break this short is still the same snowfall
CAM_FRESH_MIN = 80
SEE_WORD = {"good": "Good", "fair": "Fair", "flat": "Flat light", "poor": "Very poor"}


def load(site, name):
    try:
        with open(os.path.join(site, "data", name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def clock(h):
    """13 -> '1 pm'; hours past midnight wrap."""
    h = int(h) % 24
    return "noon" if h == 12 else "midnight" if h == 0 else f"{h % 12 or 12} {'am' if h < 12 else 'pm'}"


def span(a, b):
    """'9 am-noon', '1-4 pm'"""
    x, y = clock(a), clock(b)
    if x[-2:] == y[-2:] and x[-2:] in ("am", "pm"):
        x = x[:-3]
    return f"{x}\u2013{y}"


def see_grade(see, cloud, snow):
    """good / fair / flat / poor. Stricter than the score's visibility scale: checked against
    webcam readings, the models' sunshine is too generous under heavy cloud, and falling snow
    always meant flat light. Thick cloud alone isn't enough: from 80% cloud, 9 of 21 "flat"
    hours looked fine on the cameras; from 85% with weak sun, 2 of 14 (20-27 Dec 2026)."""
    if (see is not None and see <= 0.05) or snow >= 1.0:
        return "poor"
    if snow >= SNOWING or ((cloud or 0) >= 85 and (see is None or see < 0.75)) or (see is not None and see < 0.55):
        return "flat"
    if snow >= FLURRY or (cloud or 0) >= 50 or (see is not None and see < 0.8):
        return "fair"
    return "good"


def _wq(pairs, q):
    pairs = sorted(pairs)
    W, c = sum(w for _, w in pairs), 0.0
    for v, w in pairs:
        c += w
        if c >= q * W:
            return v
    return pairs[-1][0]


def _spell(arr, i0, i1, thr):
    """First snowfall at or after i0: (start, end) indexes of hourly totals, short gaps bridged."""
    start = end = None
    for i in range(i0, min(i1, len(arr))):
        if (arr[i] or 0) >= thr:
            start, end = (i if start is None else start), i
        elif start is not None and i - end > GAP_H:
            break
    return None if start is None else (start, end)


def snow_answer(F, i0, day_end, cam):
    """When does it stop snowing? Hourly totals are for the hour before each timestamp, so
    snow whose last hour is stamped 14:00 stops at 2 pm."""
    T, B = F["times"], F["hourly"]["mid"]["snow"]
    limit = min(len(T), i0 + 36)
    out = {"now": cam, "state": "dry", "total_cm": round(sum(x or 0 for x in B[i0:day_end + 1]), 1)}
    ep = _spell(B, i0, limit, SNOWING)
    light = ep is None or ep[0] > day_end        # a later storm isn't this day's answer
    if light:
        ep = _spell(B, i0, limit, FLURRY)
    if ep is None or ep[0] > day_end:
        out["state"] = "snowing_dry_models" if cam in ("light", "moderate", "heavy") else "dry"
        return out
    # Each model's own stop time, for the spread: its last snowy hour in the same snowfall
    W = ((F.get("weights") or {}).get("short") or {}).get("det") or {}
    stops, dry_w, all_w = [], 0.0, 0.0
    for m, d in F["models_hourly"].items():
        seg = d["snow"][i0:limit]
        if sum(v is not None for v in seg[:12]) < min(12, len(seg)) or m in str(F.get("stale") or {}):
            continue
        if cam in ("light", "moderate", "heavy") and (d["snow"][i0 - 1] or 0) == 0:
            continue                     # it has this hour dry, and the webcam shows snow
        w = W.get(m, 0.02)
        all_w += w
        sp = _spell(d["snow"], max(i0, ep[0] - 3), limit, SNOWING if not light else FLURRY)
        if sp is None or sp[0] > ep[1] + 3:
            dry_w += w
        else:
            stops.append((sp[1], w))
    started = ep[0] <= i0
    after = [i for i in range(ep[1] + 1, min(limit, ep[1] + 4)) if (B[i] or 0) >= FLURRY]
    out.update({"state": ("flurries" if light else "snowing") if started else ("flurries_later" if light else "starts"),
                "start_local": T[max(ep[0] - 1, 0)], "stop_local": T[ep[1]],
                "total_cm": round(sum(x or 0 for x in B[ep[0]:ep[1] + 1]), 1),
                "day_cm": round(sum(x or 0 for x in B[i0:day_end + 1]), 1),
                "peak_cm_h": round(max(x or 0 for x in B[ep[0]:ep[1] + 1]), 1),
                "tapers": not light and len(after) >= 2,     # flurries carry on after the snow proper
                "models_dry": round(dry_w / all_w, 2) if all_w else None})
    if stops:
        lo, mid, hi = (_wq(stops, q) for q in (0.2, 0.5, 0.8))
        out.update({"stop_local": T[mid], "stop_early": T[lo], "stop_late": T[hi], "spread_h": hi - lo})
        # when it eases: from this hour on, never above half the peak still to come
        rest = [B[i] or 0 for i in range(ep[0], mid + 1)]
        top = max(rest, default=0)
        if top >= 0.5:
            k = next((k for k in range(len(rest)) if max(rest[k:]) <= top / 2), None)
            if k and k < len(rest) - 1:
                out["eases_local"] = T[ep[0] + k - 1]
    return out


def snow_text(s, day, now_l, roll):
    """Short answer (bold line) and one supporting line. No "today" or "tomorrow": the page says
    which day it is, and an evening text is still on the page after midnight."""
    cam_on = s["now"] in ("light", "moderate", "heavy")
    cam_off = s["now"] == "none"

    def when(ts):
        t = dt.datetime.fromisoformat(ts)
        d = (t.date() - dt.date.fromisoformat(day)).days
        if d <= 0 and t.date() == now_l.date():
            return f"around {clock(t.hour)}" + (" tonight" if t.hour >= 18 else "")
        if d == 0:
            return "around " + clock(t.hour)
        if t.hour <= 5:
            return "overnight"
        return f"around {clock(t.hour)} {t.strftime('%A')}"

    if s["state"] == "dry":
        return (f"No {'more ' if s.get('fell_cm', 0) >= 0.5 else ''}snow expected", "")
    if s["state"] == "snowing_dry_models":
        return ("Snowing on the webcam now", "The models have it dry from here, so it should stop soon.")
    cm = s["day_cm"]
    amount = "under 1 cm" if cm < 1 else f"about {round(cm)} cm"
    if s["state"] in ("flurries", "flurries_later"):
        return ("Only flurries left" if s.get("fell_cm", 0) >= 1 else "Just flurries", f"Little to add: {amount} during the ski day." if cm >= 0.2 else "")
    stop_t = dt.datetime.fromisoformat(s["stop_local"])
    past_close = stop_t.date().isoformat() > day or stop_t.hour >= 17
    if s["tapers"]:
        stop_word, linger = "Snow tapers off", "Flurries may linger."
    else:
        stop_word, linger = "Snow stops", ""
    rng = ""
    if (s.get("models_dry") or 0) >= 0.3 and s["state"] == "starts":
        rng = "Not certain: some models keep it dry."
    elif s.get("spread_h", 0) >= 3:
        a, b = dt.datetime.fromisoformat(s["stop_early"]), dt.datetime.fromisoformat(s["stop_late"])
        rng = f"Models range from {clock(a.hour)} to {clock(b.hour)}" + (" the next day" if b.date() > a.date() else "") + "."
    if s["state"] == "starts":
        st = dt.datetime.fromisoformat(s["start_local"])
        head = f"Snow starts around {clock(st.hour)}" if st.date().isoformat() == day else "Snowing by the time lifts open"
        tail = f"Stops {when(s['stop_local'])}, {amount} during the ski day."
        return (head, f"{tail} {rng}".strip())
    if cam_off and not roll and s["peak_cm_h"] < 0.5:
        return ("It has stopped for now", f"The models still have light snow until {when(s['stop_local']).replace('around ', 'about ')}, {amount}.")
    if past_close:
        head = "Snow through the rest of the day" if not roll and now_l.hour >= 11 else "Snow all day"
        ease = s.get("eases_local")
        tail = f"Stops {when(s['stop_local'])}."
        if ease and ease[:10] == day and 10 <= int(ease[11:13]) <= 16:
            tail = f"Lighter from about {clock(int(ease[11:13]))}. " + tail
        return (head, f"{amount[0].upper() + amount[1:]} more during the ski day. {tail} {rng}".strip())
    head = f"{stop_word} {when(s['stop_local'])}"
    ease = s.get("eases_local")
    bits = [f"{amount[0].upper() + amount[1:]} {'more ' if cam_on or not roll else ''}to come."]
    if ease and ease < s["stop_local"]:
        bits.insert(0, f"Easing from about {clock(int(ease[11:13]))}.")
    return (head, " ".join(bits + [x for x in (linger, rng) if x]))


def light_text(slots, rest=False):
    """One line on cloud and visibility across the (remaining) ski day."""
    if not slots:
        return ("", "")
    runs = []
    for s in slots:
        if runs and runs[-1][0] == s["see"]:
            runs[-1][2] = s["h"] + 1
        else:
            runs.append([s["see"], s["h"], s["h"] + 1])
    good = {"good": 3, "fair": 2, "flat": 1, "poor": 0}
    kinds = {r[0] for r in runs}
    cl = sum(s["cloud"] for s in slots) / len(slots)
    sky = "clear" if cl < 25 else "a mix of sun and cloud" if cl < 60 else "mostly cloudy" if cl < 80 else "cloudy"
    if len(kinds) == 1:
        k = runs[0][0]
        return ({"good": "Good visibility", "fair": "Fair visibility", "flat": "Flat light",
                 "poor": "Very poor visibility"}[k] + (" for the rest of the day" if rest else " all day"),
                sky.capitalize() + ".")
    best = max(kinds, key=good.get)
    r = max((r for r in runs if r[0] == best), key=lambda r: r[2] - r[1])
    first = runs[0]
    name = {"good": "Good visibility", "fair": "Best light", "flat": "Flat light"}[best]
    to_end, from_start = r[2] >= slots[-1]["h"] + 1, r[1] <= slots[0]["h"]
    when = f"until about {clock(r[2])}" if from_start else f"from about {clock(r[1])}" if to_end else span(r[1], r[2])
    other = min((x for x in runs if x is not r), key=lambda x: good[x[0]])
    tail = {"fair": "Cloudier", "flat": "Flat light", "poor": "Very poor visibility"}[other[0]] if other[0] != "good" else ""
    return (f"{name} {when}", f"{sky.capitalize()}." + (f" {tail} {'before that' if to_end and first is not r else 'after that' if from_start else 'either side'}." if tail else ""))


def outlook_text(light, left, fog_up=False):
    """Cloud and visibility, with what to do about it. fog_up: the cameras see fog up high right now."""
    kinds = [s["see"] for s in left]
    head, good = light["head"], kinds.count("good")
    worst = "poor" if kinds.count("poor") >= 2 else "flat" if kinds.count("flat") >= 2 else None
    if head.startswith("Good") and 2 <= good < len(kinds):
        windy = max(s["wind_top"] for s in left if s["see"] == "good") >= 50      # the high chairs may not be turning
        line = f"{head}." if windy else f"{head}: the time to go high."
        if worst:
            line += " Until then, stay near trees." if kinds[0] != "good" else " After that, stay near trees."
    elif head.startswith("Best light"):
        line = f"{head}, though not full sun." + (" Stay near trees the rest of the time." if worst else "")
    elif worst:
        line = f"{head}: stick to trees and groomed edges." if worst == "flat" else f"{head}: stay on the lower lifts, near trees."
    else:
        line = head + "."
    if fog_up and kinds[0] != "poor":      # the hours below describe the Village
        line = "In fog up high right now: better light on the lower lifts."
    cl = sum(s["cloud"] for s in left) / len(left)
    sky = "" if fog_up else "Clear skies." if cl < 25 else "A mix of sun and cloud." if cl < 60 else "Mostly cloudy." if cl < 80 else ""
    if sum(s["snow"] >= FLURRY for s in left) * 2 >= len(left):
        sky = ""       # snow icons all along the strip: "sun and cloud" would contradict them
    dim = [s["h"] for s in left if s.get("dim") and s["h"] < 12]
    bits = [line, sky, f"Dim until about {clock(max(dim) + 1)}, while the sun is still low." if dim and not worst else ""]
    if max(s["wind_top"] for s in left) >= 50:
        bits.append("Upper lifts may close because of wind.")
    return " ".join(b for b in bits if b)


def best_windows(left):
    """The stretch worth planning around: the best-light run of 2+ hours, only if the rest is worse."""
    order = ["poor", "flat", "fair", "good"]
    top = max(order.index(s["see"]) for s in left)
    if top < 2 or all(order.index(s["see"]) == top for s in left):
        return []
    runs = []
    for s in left:
        if order.index(s["see"]) == top:
            if runs and runs[-1][1] == s["h"]:
                runs[-1][1] = s["h"] + 1
            else:
                runs.append([s["h"], s["h"] + 1])
    a, b = max(runs, key=lambda r: r[1] - r[0])
    return [{"from": a, "to": b}] if 2 <= b - a <= 5 else []


PLACE = {"village": "the Village", "goats_eye": "Goat's Eye base", "standish": "Standish", "angel": "the top of Super Angel"}
SEEN_WORD = [("fog", "Fog"), ("flat_light", "Flat light"), ("overcast", "Cloudy"), ("partly_cloudy", "Sun and cloud"), ("sunny", "Sunny")]


def views(C, now_utc):
    """The light the cameras see, place by place: 'Fog at the top of Super Angel. Sunny at the Village.'"""
    L = ((C or {}).get("latest") or {}).get("light")
    if not L or not L.get("at_utc"):
        return None
    age = (now_utc - dt.datetime.fromisoformat(L["at_utc"].replace("Z", "+00:00"))).total_seconds() / 60
    P = {k: L["places"][k] for k in PLACE if k in L["places"]}
    if age > 75 or len(P) < 2:
        return None
    out = []
    for sky, word in SEEN_WORD:
        at = [PLACE[k] for k, x in P.items() if x["sky"] == sky]
        if len(at) == len(PLACE):
            out.append(f"{word} everywhere the webcams look.")
        elif at:
            out.append(f"{word} at {', '.join(at[:-1]) + ' and ' if at[1:] else ''}{at[-1]}.")
    return {"at": L["at"], "text": " ".join(out), "village": (P.get("village") or {}).get("sky"), "fog_up": any(P.get(k, {}).get("sky") == "fog" for k in ("angel", "standish"))}


def build(site, now_utc):
    F, L, C = load(site, "forecast.json"), load(site, "lifts.json"), load(site, "cams.json")
    if not F:
        return None
    now_l = now_utc.astimezone(TZ)
    roll = now_l.hour * 60 + now_l.minute >= ROLL_MIN
    day = (now_l.date() + dt.timedelta(days=1 if roll else 0)).isoformat()
    T = F["times"]
    ix = {t: i for i, t in enumerate(T)}
    if f"{day}T17:00" not in ix:
        return None
    M, S = F["hourly"]["mid"], F["hourly"]["summit"]
    now_i = ix.get(now_l.strftime("%Y-%m-%dT%H:00"), F["now_index"])

    # webcam: what it is doing right now (only useful on the day itself)
    sky, cam = ((C or {}).get("latest") or {}).get("sky") or {}, None
    v = sky.get("village") or {}
    if not roll and v.get("shown") and sky.get("at_utc"):
        at = dt.datetime.fromisoformat(sky["at_utc"].replace("Z", "+00:00"))
        if (now_utc - at).total_seconds() / 60 <= CAM_FRESH_MIN:
            cam = {"at": sky["at"], "sky": v.get("sky"), "snowing": v.get("snowing")}
    V = None if roll else views(C, now_utc)
    if V and V["village"] and (not cam or V["at"] > cam["at"]):      # the half-hour reading is newer
        cam = {"at": V["at"], "sky": V["village"], "snowing": (cam or {}).get("snowing")}

    slots = []
    for h in SLOTS:
        i = ix[f"{day}T{h:02d}:00"]
        mean = lambda a: None if a[i] is None or a[i + 1] is None else (a[i] + a[i + 1]) / 2  # noqa: E731
        snow, cloud = M["snow"][i + 1] or 0, mean(M["cloud"]) or 0
        see = (M.get("see") or [None] * len(T))[i + 1]
        winds = [max(S["gust"][k] or 0, 0.8 * (S["w700"][k] or 0)) for k in (i, i + 1)]
        slots.append({"h": h, "snow": round(snow, 1), "rain": round(M["rain"][i + 1] or 0, 1), "cloud": round(cloud), "see": see_grade(see, cloud, snow),
                      "temp": round(mean(M["temp"])), "feels": round(mean(M["feels"])),
                      "temp_top": round(mean(S["temp"])),
                      "chair_top": round(chair_chill(S, i)),
                      "wind_top": round(max(winds)), "past": not roll and h < now_l.hour})
    for a, b, c in zip(slots, slots[1:], slots[2:]):      # one odd hour between two alike is noise
        if a["see"] == c["see"] != b["see"] and b["see"] != "poor" and a["see"] != "poor":
            b["see"] = a["see"]
    for s in slots:      # sun still behind the ridges
        mid = dt.datetime.fromisoformat(f"{day}T{s['h']:02d}:30").replace(tzinfo=TZ).astimezone(dt.timezone.utc)
        if solar_elevation(mid, 51.08, -115.78) < 3:
            s["dim"] = True
    # The webcam overrules the models for this hour, and drags the next one with it: light
    # rarely changes in a few minutes
    if cam and cam["sky"] in ("flat_light", "fog", "overcast", "sunny", "partly_cloudy"):
        seen = {"flat_light": "flat", "fog": "poor", "overcast": "fair", "sunny": "good", "partly_cloudy": "good"}[cam["sky"]]
        order = ["poor", "flat", "fair", "good"]
        for s in slots:
            if s["h"] == now_l.hour:
                s["see"], s["from_cam"] = seen, True
            elif s["h"] == now_l.hour + 1 and abs(order.index(s["see"]) - order.index(seen)) >= 2:
                s["see"] = "fair"
    left = [s for s in slots if not s["past"]] or slots[-1:]

    night = roll or now_l.hour < 6      # lifts are hours away: what falls before 9 is its own line
    i0 = ix[f"{day}T09:00"] + 1 if night else now_i + 1
    snow = snow_answer(F, i0, ix[f"{day}T17:00"], (cam or {}).get("snowing"))
    if night:      # what lands before the lifts open
        snow["before_cm"] = round(sum(x or 0 for x in M["snow"][now_i + 1:ix[f"{day}T09:00"] + 1]), 1)
    else:
        snow["fell_cm"] = round(sum(x or 0 for x in M["snow"][ix[f"{day}T06:00"]:now_i + 1]), 1)
    since = ix.get((dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat() + "T17:00")
    down = 0 if roll or since is None else sum(x or 0 for x in M["snow"][since + 1:min(now_i, ix[f"{day}T09:00"]) + 1])
    snow["head"], snow["text"] = snow_text(snow, day, now_l, night)
    before = round(snow.get("before_cm", 0))
    if before >= 2 and snow["state"] == "dry":
        snow["head"], snow["text"] = f"About {before} cm overnight, then dry", "Done before the lifts open."
    elif before >= 1:
        snow["text"] = f"About {before} cm {'overnight' if roll else 'more'} before lifts open. {snow['text']}".strip()
    # Measured overnight snow first, once this morning's report is in
    rep = (load(site, "obs.json") or {}).get("resort") or {}
    got = (rep.get("upper") or {}).get("overnight")
    fell = ""
    if not roll and got is not None and (rep.get("updated_iso") or "")[:10] == day:
        snow["overnight_cm"] = got
        fell = f"{round(got)} cm overnight" if got >= 1 else ""
    elif not roll and down >= 1 and now_l.hour < 12:      # no report yet this morning
        fell = f"About {round(down)} cm overnight"
    # New snow waiting when the lifts open: measured once the report is in, else from the forecast
    snow["fresh_cm"] = round(snow.get("overnight_cm", down) + snow.get("before_cm", 0), 1)
    if fell and round(got if "overnight_cm" in snow else down) >= 2:      # new snow is the headline
        snow["head"], snow["text"] = fell, f"{snow['head']}. {snow['text']}".strip()
    elif fell:
        snow["text"] = f"{fell}. {snow['text']}".strip()
    # Rain on the ski day outranks everything else
    wet = [s["h"] for s in slots if s["rain"] >= 0.2 and not s["past"]]
    if wet:
        said = "" if snow["head"].startswith("No ") else f"{snow['head']}. "
        snow["head"], snow["text"] = f"Rain {span(wet[0], wet[-1] + 1)}" if len(wet) > 1 else f"Rain around {clock(wet[0])}", f"{said}{snow['text']}".strip()
        snow["state"] = "rain"
    light = dict(zip(("head", "text"), light_text(left, rest=left[0]["h"] >= 11)))
    wind = max(s["wind_top"] for s in left)
    cold = min(left, key=lambda s: s["feels"])
    warm = max(left, key=lambda s: s["feels"])
    d = next((x for x in F["days"] if x["date"] == day), {})
    return {
        "generated_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), "lifts_open": LIFTS_OPEN, "lifts_close": LIFTS_CLOSE,
        "outlook": outlook_text(light, left, bool(V and V["fog_up"])), "best": best_windows(left),
        "generated_local": now_l.strftime("%Y-%m-%dT%H:%M"), "date": day, "for": "tomorrow" if roll else "today",
        "forecast_local": F.get("generated_local"), "cam": cam, "views": V, "snow": snow, "light": light,
        "wind": {"top_kmh": wind, "word": "Calm" if wind < 20 else "Light" if wind < 30 else "Breezy" if wind < 45 else
                 "Windy" if wind < 60 else "Strong"},
        "cold": {"village": [min(s["temp"] for s in left), max(s["temp"] for s in left)],
                 "feels": [cold["feels"], warm["feels"]], "chair_top": [min(s["chair_top"] for s in left), max(s["chair_top"] for s in left)]},
        "score": (d.get("rating") or {}).get("score"), "label": (d.get("rating") or {}).get("label"),
        "hours": slots,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    ap.add_argument("--now", help="override the time (UTC ISO) for testing")
    args = ap.parse_args()
    now = dt.datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else dt.datetime.now(dt.timezone.utc)
    out = build(args.site, now)
    if not out:
        print("today: no usable forecast; nothing written", file=sys.stderr)
        return
    with open(os.path.join(args.site, "data", "today.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"today: {out['for']} {out['date']}: {out['snow']['head']} | {out['light']['head']}", file=sys.stderr)


if __name__ == "__main__":
    main()
