"""Which runs may be suggested to whom today, and checks on what the AI guide suggested.

The AI (pipeline/summary.py) only picks from the lists made here.
Everything it picks is checked again: open, right level, reachable at that level, the lift
running, suitable light and wind. Terrain facts are in config/terrain.json (researched from
Sunshine's trail map and OpenStreetMap; see its field_notes and hazards).
"""
import datetime as dt
import glob
import json
import os
import re

RANK = {"Easiest": 1, "More Difficult": 2, "Most Difficult": 3, "Experts Only": 4}
REACH = {"green": 1, "blue": 2, "black": 3, "double": 4}
CAP = {"beginner": 1, "intermediate": 2, "expert": 3}
LEVELS = tuple(CAP)
OPENNESS = ["trees", "mixed", "open", "alpine"]
SKIP = {"beginner": {"Springhill"}}     # green but narrow with fast traffic
# Never in an itinerary: gated freeride zones (transceiver, shovel, probe and partner needed)
GATED = {"Delirium Dive", "Wild West"}
NO_GREEN_OFF = {"Goat's Eye Express Quad", "Great Divide Express Quad"}   # no easy way down
GONDOLA = "Gondola"
OPEN_AT, CLOSE_AT = "09:30", "16:30"
DEPENDABLE = {"Wolverine Express Quad", "Jackrabbit Fixed Grip Quad", "Wawa Fixed Grip Quad"}   # low and tucked away
UNHEATED_HIGH = {"Goat's Eye Express Quad", "Great Divide Express Quad"}   # long, open, no bubble or seat heat
GOAT = "Goat's Eye Express Quad"
HEATED = {"Super Angel Luxury Express Six Pack", "Teepee Town Luxury Express Quad"}   # bubble and warm seats
VERY_COLD = -28                         # wind chill up top: ride the heated chairs, if it is calm enough
FRESH_CM = 5                            # that much new snow by opening makes it a powder morning
CALM = 25                               # km/h up top: above this the cold is biting on the runs too, heated chair or not
GROOMED_DAYS = 2                        # groomed this recently still counts as smooth
DEEP_COLD = -32                         # wind chill on those chairs: too cold at any hour
HOLD_LIKELY, HOLD_POSSIBLE = 50, 35     # summit wind, km/h: exposed chairs (18 Dec 2026: 5 on hold at ~58)
HOLD_WORTH_SAYING = 45                  # the write-up warns from here: 37-46 brought no clear wind hold 23-27 Dec 2026
DAY_TEXT_BAN = re.compile(r"\bsafe(ly|st)?\b|delirium|wild west|\bguarantee|\b(keeps?|stays?) (running|turning|spinning)|won't (close|stop|go on hold)", re.I)
BAN_TEXT = "wording: don't call anything safe, promise that a lift keeps running, or mention gated zones"
NEW_MIN = 3                             # that many new runs off one lift count as newly opened terrain


# Area each lift starts from, for travel time
AREA = {"Goat's Eye Express Quad": "goat", "Wolverine Express Quad": "lower", "Jackrabbit Fixed Grip Quad": "lower",
        "Teepee Town Luxury Express Quad": "teepee", "Great Divide Express Quad": "divide"}   # the rest: "village"
PLACE = {"village": "the Village", "goat": "Goat's Eye base", "lower": "Wolverine / Jackrabbit", "teepee": "Teepee Town chair",
         "divide": "Great Divide chair"}
# Minutes from one area to the next lift line (from config/terrain.json "connections").
# Our estimates, on the generous side. Greens unless the area itself needs a blue.
TRAVEL = {
    ("village", "lower"): 10,
    ("village", "goat"): 25,
    ("village", "teepee"): 20,
    ("village", "divide"): 15,
    ("lower", "village"): 20,
    ("lower", "goat"): 10,
    ("lower", "teepee"): 10,
    ("lower", "divide"): 30,
    ("goat", "village"): 20,
    ("goat", "lower"): 10,
    ("goat", "teepee"): 20,
    ("goat", "divide"): 35,
    ("teepee", "village"): 10,
    ("teepee", "lower"): 10,
    ("teepee", "goat"): 20,
    ("teepee", "divide"): 15,
    ("divide", "village"): 15,
    ("divide", "lower"): 25,
    ("divide", "goat"): 35,
    ("divide", "teepee"): 25,
}

def area(lift):
    return AREA.get(lift, "village")


def travel(a, b):
    return 0 if a == b else TRAVEL[(a, b)]


def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def terrain(root=os.path.join(os.path.dirname(__file__), "..")):
    return _load(os.path.join(root, "config", "terrain.json"))


def run_status(lifts):
    return {t["name"]: t for a in lifts.get("areas", []) for t in a["trails"]}


def lift_up(lifts, now_l, for_tomorrow):
    """Lifts that can go in a plan. Status is only live during lift hours: outside them the page
    keeps the last word of the day (a wind hold stays 'Standby' until morning), so then only
    'Closed' rules a lift out."""
    live = not for_tomorrow and "07:45" <= now_l.strftime("%H:%M") <= CLOSE_AT
    return {x["name"] for x in lifts.get("lifts", [])
            if x.get("status") == "Open" or (not live and x.get("status") == "Standby")}


def news(hist, day):
    """Lifts and runs that opened in the last two days, from our own record of the lift report.
    Needs four earlier days, so a run that reopened after a day's rest isn't called new."""
    files = sorted(glob.glob(os.path.join(hist or "", "obs", "lifts", "*.json")))
    lifts, runs, days = {}, {}, []
    for p in files:
        d = os.path.basename(p)[:10]
        if d > day:
            continue
        days.append(d)
        for k, s in sorted((_load(p) or {}).items()):
            for n, v in s.get("lifts", {}).items():
                if v == "Open":
                    lifts.setdefault(n, k)
            for n in s.get("open_trails", []):
                runs.setdefault(n, k)
    if len(days) < 5:
        return {"lifts": {}, "runs": {}}
    since = (dt.date.fromisoformat(day) - dt.timedelta(days=2)).isoformat()
    new = lambda x: {n: k for n, k in x.items() if k[:10] >= since and days[0] < since}  # noqa: E731
    return {"lifts": new(lifts), "runs": new(runs)}


def sun_hours(share):
    """[from, to] while at least half the run is in direct sun (9 = first value), or []."""
    on = [9 + i for i, v in enumerate(share) if v >= 50]
    return [on[0], on[-1] + 1] if on else []


def since_groomed(t, day, snow):
    """For a run off the current groomed list: days since it was last groomed and the snow since."""
    if t.get("groomed") or not t.get("last_groomed"):
        return {}
    n = (dt.date.fromisoformat(day) - dt.date.fromisoformat(t["last_groomed"])).days
    if n < 1:
        return {}
    fell = [v for d, v in snow.items() if t["last_groomed"] < d <= day and v is not None]
    return {"groomed_days_ago": n, **({"snow_since_cm": round(sum(fell))} if fell else {})}


def candidates(lifts, terr, today, now_l, new_runs=(), snow=None):
    """{level: {run: facts}} of runs that may be suggested. snow: {date: cm in the 24 h to that morning}."""
    st, up = run_status(lifts), lift_up(lifts, now_l, today["for"] == "tomorrow")
    sun = (_load(os.path.join(os.path.dirname(__file__), "..", "config", "sun.json")) or {}).get("runs", {})
    month = str(int(today["date"][5:7]))
    opened = lambda n: st.get(n, {}).get("status") == "Open"  # noqa: E731
    out = {k: {} for k in LEVELS}

    def reachable(n, seen=()):
        """The run and everything skied to get to it are open and well enough known."""
        r = terr["runs"].get(n) or {}
        if n in seen or not opened(n) or r.get("via") is None or r.get("confidence") == "low":
            return False
        return all(reachable(x, (*seen, n)) for x in r["via"])

    def worst_terrain(n):
        """The most open ground on the run or on the way to it."""
        seen, todo = set(), [n]
        while todo:
            x = todo.pop()
            if x not in seen:
                seen.add(x)
                todo += (terr["runs"].get(x) or {}).get("via") or []
        return max(((terr["runs"].get(x) or {}).get("terrain") or "mixed" for x in seen), key=OPENNESS.index)

    for n, r in terr["runs"].items():
        t = st.get(n)
        if not t or not opened(n) or n in GATED or r.get("confidence") == "low":
            continue
        if r.get("character") in ("terrain park", "connector", "learning area") or r.get("exit_via") is None or not reachable(n):
            continue
        if not all(opened(x) for x in r["exit_via"]):
            continue
        need = max(RANK.get(t["level"], 9), REACH.get(r.get("reach_level"), 9), REACH.get(r.get("exit_level"), 9))
        for lvl in LEVELS:
            shut = {x for c in terr.get("closed_links") or [] if lvl in c["levels"] and n not in c["except"]
                    and c["run"] in (n, *r["via"]) for x in c["not_from"]}      # a way across the report doesn't list
            on = [x for x in r["lifts"] if x in up and x not in shut and not (lvl == "beginner" and x in NO_GREEN_OFF)]
            if need > CAP[lvl] or not on or n in SKIP.get(lvl, ()):
                continue
            if lvl == "beginner" and not t.get("groomed"):
                continue                       # ungroomed snow is hard work on greens
            out[lvl][n] = {"lifts": on, "level": t["level"], "groomed": bool(t.get("groomed")),
                           **since_groomed(t, today["date"], snow or {}),
                           "terrain": worst_terrain(n), "faces": r.get("aspect"), "kind": r.get("character"),
                           "length": r.get("long"), "ends_at": r.get("ends_at"), "good_in": r.get("good_in") or [],
                           "avoid_in": r.get("avoid_in") or [], "note": r.get("note"),
                           **({"sun": sun_hours(sun[n][month])} if n in sun and month in sun[n] else {}),
                           **({"via": r["via"]} if r["via"] else {}),
                           **({"new": True} if n in new_runs else {})}
    return out


def _h(hhmm):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", hhmm or "")
    return int(m[1]) + int(m[2]) / 60 if m else None


def light_at(today, a, b):
    """The worst light, strongest wind up top and coldest upper chair in the hours a-b."""
    order = ["poor", "flat", "fair", "good"]
    hs = [s for s in today["hours"] if s["h"] < b and s["h"] + 1 > a] or today["hours"][-1:]
    return (order[min(order.index(s["see"]) for s in hs)], max(s["wind_top"] for s in hs),
            min((s["chair_top"] for s in hs if s.get("chair_top") is not None), default=0))


def unfit(name, f, level, lift, wx, a, terr, backup=False):
    """Why this run doesn't suit those hours, or None."""
    see, wind, chair = wx
    exposed = (terr["lifts"].get(lift) or {}).get("exposure") == "exposed"
    if wind >= HOLD_LIKELY and lift not in DEPENDABLE:
        return f"{wind} km/h up top: {lift} may well be on wind hold; only {sorted(DEPENDABLE)} are dependable"
    if backup and wind >= HOLD_POSSIBLE and lift not in DEPENDABLE:
        return f"with {wind} km/h up top a backup must be on one of {sorted(DEPENDABLE)}"
    if see == "poor" and exposed:
        return f"{lift} tops out above treeline and visibility is very poor then"
    if see == "flat" and exposed and level == "beginner":
        return f"{lift} tops out above treeline: not for beginners in flat light"
    if see == "poor" and (f["terrain"] in ("alpine", "open") or {"flat light", "storm"} & set(f["avoid_in"])):
        return f"{name} is a poor choice in very poor visibility"
    if see == "flat" and not (f["groomed"] and level != "beginner") and (
            f["terrain"] in ("alpine", "open") or "flat light" in f["avoid_in"]):
        return f"{name} is a poor choice in flat light"
    if "wind" in f["avoid_in"] and wind >= (HOLD_POSSIBLE if level == "beginner" else HOLD_LIKELY):
        return f"{name} is no fun in {wind} km/h wind"
    if chair <= DEEP_COLD and lift in UNHEATED_HIGH:
        return f"the {lift} feels like {chair} C then: use a lower lift, or go up once it is milder"
    return None


def suited(cands, today, terr, now_l):
    """The candidates with only the lifts and hours the weather allows: {level: {run: facts}}.
    "hours" is given when a run suits only part of the day."""
    hs = [s["h"] for s in today["hours"] if s["h"] + 1 > start_hour(today, now_l) and s["h"] < 16]
    out = {}
    for level, runs in cands.items():
        out[level] = {}
        for n, f in runs.items():
            fit = {x: [h for h in hs if unfit(n, f, level, x, light_at(today, h, h + 1), h, terr) is None] for x in f["lifts"]}
            fit = {x: h for x, h in fit.items() if len(h) >= min(2, len(hs))}
            if not fit:
                continue
            all_h = sorted({h for v in fit.values() for h in v})
            out[level][n] = {**f, "lifts": list(fit), **({} if all_h == hs else {"hours": all_h})}
    return out


def new_terrain(cands, today, terr, now_l, new_lifts=()):
    """Where newly opened terrain belongs in the expert suggestion: {lift: first hour it suits}."""
    fits, out = suited(cands, today, terr, now_l)["expert"], {}
    for x in {x for f in fits.values() for x in f["lifts"]}:
        runs = [f for f in fits.values() if x in f["lifts"] and RANK[f["level"]] >= 3 and (f.get("new") or x in new_lifts)]
        if len(runs) >= NEW_MIN or (runs and x in new_lifts):
            out[x] = min(min(f.get("hours") or [0]) for f in runs)
    start = start_hour(today, now_l)
    for x, h in out.items():      # new or not, a bitterly cold open chair waits for the afternoon
        h = max(h, start)
        if x in UNHEATED_HIGH and h < 12.75 and light_at(today, h, h + 1)[2] <= VERY_COLD:
            out[x] = 12.75
    return {x: max(h, start) for x, h in out.items()}


def goat_time(today, busy=False, firm=False):
    """When to ski Goat's Eye: early for new snow or to beat the crowd, which gets there after
    about 1:30; otherwise late, once the sun is on it. See docs/RUN_KNOWLEDGE.md."""
    fresh = today["snow"].get("fresh_cm") or 0
    see, _, chair = light_at(today, 10, 12)
    if see in ("flat", "poor"):
        return {"when": "whenever it clears", "because": "flat light in the morning, and its top is above the trees"}
    if chair <= VERY_COLD:
        return {"when": "afternoon", "because": "very cold on that chair in the morning"}
    if fresh >= FRESH_CM:
        return {"when": "morning", "because": f"{round(fresh)} cm of new snow by opening"}
    if firm:
        return {"when": "afternoon", "because": "refrozen snow there needs the sun first"}
    if busy:
        return {"when": "morning", "because": "a busy day: most people get there after about 1:30"}
    return {"when": "afternoon", "because": "it faces southwest, so the sun reaches it late"}


def smooth(f):
    """On the current groomed list, or groomed in the last couple of days with little snow since."""
    return f["groomed"] or (f.get("groomed_days_ago", 99) <= GROOMED_DAYS and f.get("snow_since_cm", 0) < FRESH_CM)


def frozen_hours(today):
    """Hours when unfit() turns down the high unheated chairs for the cold."""
    return [s["h"] for s in today["hours"] if s.get("chair_top") is not None and s["chair_top"] <= DEEP_COLD]


def heated_hours(today):
    """Hours so cold up top that the heated chairs are the ones to ride, with little wind to stop them."""
    return [s["h"] for s in today["hours"] if s.get("chair_top") is not None and s["chair_top"] <= VERY_COLD
            and s["wind_top"] <= CALM]


def preferences(level, steps, cands, today, terr, start, fresh_lifts=None):
    """What skiers would do differently, as {where: problem}. Worth asking Claude once more, never
    worth dropping a run for: prune() leaves these alone."""
    out, new = {}, fresh_lifts or {}
    if level == "beginner":                 # no green off Goat's Eye, and the heated chairs go too high in the cold
        return out
    span = [(s["lift"], _h(s["from"]), _h(s["to"])) for s in steps if _h(s.get("from")) is not None and _h(s.get("to")) is not None]
    fits = lambda lifts, a, b: any(unfit(n, f, level, x, light_at(today, a, b), a, terr) is None  # noqa: E731
                                   for n, f in cands[level].items() for x in f["lifts"] if x in lifts)
    if level == "intermediate" and (today["snow"].get("fresh_cm") or 0) < FRESH_CM:      # new snow is worth more than corduroy
        rough = {}
        for s in steps:
            a, b, runs = _h(s.get("from")), _h(s.get("to")), [cands[level][n] for n in s["runs"] if n in cands[level]]
            if a is None or b is None or not runs or any(smooth(f) for f in runs):
                continue
            better = [n for n, f in cands[level].items() if s["lift"] in f["lifts"] and smooth(f) and RANK[f["level"]] == 2
                      and unfit(n, f, level, s["lift"], light_at(today, a, b), a, terr) is None]
            if better:
                rough[s["lift"]] = better[:6]
        if rough:
            out["groomed"] = f"no recently groomed run in these steps; include one of these: {rough}"
    goat, when = [a for x, a, _ in span if x == GOAT], today.get("goat")
    if when and start < 11 and GOAT not in new:
        if when["when"] == "morning" and fits({GOAT}, max(start, 10), 12) and not any(a < 11.5 for a in goat):
            out["goat"] = f"{GOAT} belongs in the morning today ({when['because']}): start there before 11:00"
        elif when["when"] == "afternoon" and any(a < 12 for a in goat) and fits({GOAT}, 13, 15):
            out["goat"] = f"{GOAT} belongs in the afternoon today ({when['because']}): start there after 12:30"
    cold = set(heated_hours(today))
    in_cold = [(x, a, b) for x, a, b in span if a is not None and any(h + 1 > a and h < b for h in cold)]
    warm = [(x, a, b) for x, a, b in in_cold if fits(HEATED, a, b)]
    if warm and (not any(x in HEATED for x, _, _ in in_cold) or any(x in UNHEATED_HIGH and x not in new for x, _, _ in warm)):
        out["heated"] = (f"it feels like {VERY_COLD} C or colder up top with little wind: ride a heated chair ({' or '.join(sorted(HEATED))}) "
                         f"in those hours, and leave {' and '.join(sorted(UNHEATED_HIGH))} until it is milder")
    return out


def fit_times(plan, today, now_l):
    """Nudge steps that start before the skier could get there; small slips aren't worth asking Claude again."""
    t = lambda h: f"{int(h + 1e-6):02d}:{round(h % 1 * 60) % 60:02d}"  # noqa: E731
    start = start_hour(today, now_l)
    for level in LEVELS:
        p = plan["levels"][level]
        prev = None
        for s in p["steps"]:
            a, b = _h(s["from"]), _h(s["to"])
            if a is None or b is None:
                prev = None
                continue
            soonest = start
            if prev:
                soonest = prev["b"] + gap(prev["lift"], s["lift"])
            if a < soonest:
                new = -(-round(soonest * 60) // 5) * 5 / 60      # up to the next 5 minutes
                if b - new >= 0.5 and new - a <= 0.75:
                    s["from"], a = t(new), new
            prev = {"lift": s["lift"], "b": b}
    return plan


def gap(from_lift, to_lift):
    """Hours to get from one step to the next."""
    return travel(area(from_lift), area(to_lift)) / 60


def start_hour(today, now_l):
    """Earliest a plan may start: opening, or now when the day is under way."""
    if today["for"] != "today":
        return _h(OPEN_AT)
    return max(_h(OPEN_AT), now_l.hour + now_l.minute / 60 - 0.25)


def steps_wanted(today, now_l):
    left = _h("15:45") - start_hour(today, now_l)
    return 3 if left >= 4 else 2 if left >= 2 else 1 if left >= 0.75 else 0


def check(plan, cands, terr, today, now_l, fresh_lifts=None):
    """Problems with an AI plan, as {where: [problems]}. Empty means it can be published.
    fresh_lifts: from new_terrain()."""
    bad = {}
    add = lambda k, m: bad.setdefault(k, []).append(m)  # noqa: E731
    start, want = start_hour(today, now_l), steps_wanted(today, now_l)
    t = lambda h: f"{int(h)}:{round(h % 1 * 60):02d}"  # noqa: E731

    def pick(where, level, lift, runs, a, b, backup=False):
        wx = light_at(today, a, b)
        if not runs:
            add(where, "no runs")
        for n in runs:
            f = cands[level].get(n)
            if not f:
                add(where, f"{n!r} is not on the {level} list")
            elif lift not in f["lifts"]:
                add(where, f"{n} is not off {lift}; use {f['lifts']}")
            else:
                no = unfit(n, f, level, lift, wx, a, terr, backup)
                if no:
                    add(where, no)

    for level in LEVELS:
        p = (plan.get("levels") or {}).get(level) or {}
        steps = p.get("steps") or []
        if want and not steps and any(
                unfit(n, f, level, x, light_at(today, max(start, 11), 15), 11, terr) is None
                for n, f in cands[level].items() for x in f["lifts"]):
            add(f"{level}.plan", f"write about {want} steps from {t(start)}")
        prev = None
        for k, s in enumerate(steps):
            where = f"{level}.{k}"
            a, b = _h(s.get("from")), _h(s.get("to"))
            if a is None or b is None or not 0.4 <= b - a <= 3 or a < start - 0.01 or b > _h(CLOSE_AT) + 0.01:
                add(where, f"times {s.get('from')}-{s.get('to')} must be 30 min to 3 h long, after {t(start)} and before {CLOSE_AT}")
                a, b = a if a is not None else 9.5, b if b is not None else 16.5
            if prev:
                if prev["lift"] == s["lift"]:
                    add(where, "same lift as the step before; change lifts or merge the steps")
                need = gap(prev["lift"], s["lift"])
                if a - prev["b"] < need - 0.09:
                    add(where, f"needs to start about {round(need * 60)} min after the step before ends at {t(prev['b'])} (getting there)")
            if where not in bad:
                prev = {"lift": s["lift"], "b": b}
            pick(where, level, s["lift"], s["runs"], a, b)
            bk = s.get("backup") or {}
            if bk.get("lift") == s["lift"]:
                add(where + ".backup", "the backup must use a different lift")
            pick(where + ".backup", level, bk.get("lift"), bk.get("runs") or [], a, b, backup=True)
        if level == "expert" and fresh_lifts and steps and not any(
                s["lift"] in fresh_lifts and (_h(s["from"]) or 24) <= fresh_lifts[s["lift"]] + 0.75 for s in steps):
            x, h = min(fresh_lifts.items(), key=lambda kv: kv[1])
            add("expert.new", f"newly opened terrain off {x} suits from {t(h)}: go there by then")
        for k, m in preferences(level, steps, cands, today, terr, start, fresh_lifts).items():
            add(f"{level}.{k}", m)
    for where, text in [("headline", plan.get("headline"))] + list((plan.get("writeup") or {}).items()):
        if DAY_TEXT_BAN.search(text or ""):
            add(where, BAN_TEXT)
    return bad


def mend_backups(plan, bad, cands, terr, today):
    """Swap backups the checker turned down for ones it accepts, so they never cost a second AI call.
    Easiest-to-reach first: a lift near the step's own, then smooth runs."""
    for level in LEVELS:
        for k, s in enumerate(plan["levels"][level]["steps"]):
            a, b = _h(s.get("from")), _h(s.get("to"))
            if f"{level}.{k}.backup" not in bad or a is None or b is None:
                continue
            wx = light_at(today, a, b)
            fits = [(gap(s["lift"], x), not smooth(f), n, x) for n, f in cands[level].items() if n not in s["runs"]
                    for x in f["lifts"] if x != s["lift"] and unfit(n, f, level, x, wx, a, terr, backup=True) is None]
            if fits:
                _, _, n, x = min(fits)
                s["backup"] = {"lift": x, "runs": [n]}
    return plan


def prune(plan, bad, today):
    """Drop whatever still fails; keep the rest."""
    hit = lambda k: k in bad  # noqa: E731
    if hit("headline"):
        plan["headline"] = today["snow"]["head"]
    for k in set(bad) & set(plan.get("writeup") or {}):      # drop only the sentence at fault
        plan["writeup"][k] = " ".join(x for x in re.split(r"(?<=[.!?])\s+", plan["writeup"][k]) if not DAY_TEXT_BAN.search(x))
    for level in LEVELS:
        p = plan["levels"][level]
        steps = []
        for k, s in enumerate(p["steps"]):
            if hit(f"{level}.{k}"):
                continue
            if hit(f"{level}.{k}.backup"):
                s["backup"] = None
            steps.append(s)
        p["steps"] = steps
    return plan


def decorate(plan, cands):
    """Difficulty and grooming come from the resort's report, never from the AI."""
    tag = lambda lvl, n: {"name": n, "level": cands[lvl][n]["level"], "groomed": cands[lvl][n]["groomed"]}  # noqa: E731
    for level in LEVELS:
        for s in plan["levels"][level]["steps"]:
            for x in (s, s.get("backup")):
                if x:
                    x["runs"] = [tag(level, n) for n in x["runs"]]
                    if level != "expert":          # smoothest first
                        x["runs"].sort(key=lambda r: not smooth(cands[level][r["name"]]))
    return plan
