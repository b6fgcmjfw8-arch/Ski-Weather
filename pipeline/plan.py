"""Which runs may be suggested to whom today, and checks on what the AI guide suggested.

The AI (pipeline/summary.py) only picks from the lists made here and words the reasons.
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
# Never in an itinerary: gated freeride zones (transceiver, shovel, probe and partner needed)
GATED = {"Delirium Dive", "Wild West"}
NO_GREEN_OFF = {"Goat's Eye Express Quad", "Great Divide Express Quad"}   # no easy way down
GONDOLA = "Gondola"
OPEN_AT, CLOSE_AT = "09:30", "16:30"
HOLD_LIKELY, HOLD_POSSIBLE = 50, 35     # summit wind, km/h: exposed chairs (18 Dec 2026: 5 on hold at ~58)
DAY_TEXT_BAN = re.compile(r"\bsafe(ly|st)?\b|delirium|wild west|\bguarantee", re.I)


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
    live = not for_tomorrow and "09:35" <= now_l.strftime("%H:%M") <= CLOSE_AT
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


def candidates(lifts, terr, today, now_l, new_runs=()):
    """{level: {run: facts}} of runs that may be suggested."""
    st, up = run_status(lifts), lift_up(lifts, now_l, today["for"] == "tomorrow")
    opened = lambda n: st.get(n, {}).get("status") == "Open"  # noqa: E731
    out = {k: {} for k in LEVELS}
    for n, r in terr["runs"].items():
        t = st.get(n)
        if not t or not opened(n) or n in GATED or r.get("confidence") == "low":
            continue
        if r.get("character") in ("terrain park", "connector") or r.get("via") is None or r.get("exit_via") is None:
            continue
        if not all(opened(x) for x in r["via"] + r["exit_via"]):
            continue
        need = max(RANK.get(t["level"], 9), REACH.get(r.get("reach_level"), 9), REACH.get(r.get("exit_level"), 9))
        for lvl in LEVELS:
            on = [x for x in r["lifts"] if x in up and not (lvl == "beginner" and x in NO_GREEN_OFF)]
            if need > CAP[lvl] or not on:
                continue
            if lvl == "beginner" and not t.get("groomed"):
                continue                       # ungroomed snow is hard work on greens
            if lvl != "beginner" and r.get("character") == "learning area":
                continue
            out[lvl][n] = {"lifts": on, "level": t["level"], "groomed": bool(t.get("groomed")),
                           "terrain": r.get("terrain"), "faces": r.get("aspect"), "kind": r.get("character"),
                           "length": r.get("long"), "ends_at": r.get("ends_at"), "good_in": r.get("good_in") or [],
                           "avoid_in": r.get("avoid_in") or [], "note": r.get("note"),
                           **({"via": r["via"]} if r["via"] else {}),
                           **({"new": True} if n in new_runs else {})}
    return out


def _h(hhmm):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", hhmm or "")
    return int(m[1]) + int(m[2]) / 60 if m else None


def light_at(today, a, b):
    """Worst light in the hours a-b, and the strongest wind up top."""
    order = ["poor", "flat", "fair", "good"]
    hs = [s for s in today["hours"] if s["h"] < b and s["h"] + 1 > a] or today["hours"][-1:]
    usual = sorted((order.index(s["see"]) for s in hs))
    return order[usual[len(usual) // 2]], max(s["wind_top"] for s in hs)


def unfit(name, f, level, lift, see, wind, terr, today):
    """Why this run doesn't suit those hours, or None."""
    exposed = (terr["lifts"].get(lift) or {}).get("exposure") == "exposed"
    if wind >= HOLD_LIKELY and exposed:
        return f"{lift} is exposed and {wind} km/h up top means a wind hold is likely"
    if see == "poor" and f["terrain"] in ("alpine", "open"):
        return f"{name} is {f['terrain']} terrain and visibility is very poor then"
    if see == "flat" and f["terrain"] in ("alpine", "open") and not (f["groomed"] and level != "beginner"):
        return f"{name} is {f['terrain']} terrain in flat light"
    if level == "beginner" and f["terrain"] == "alpine" and wind >= HOLD_POSSIBLE:
        return f"{name} is open alpine and it is windy ({wind} km/h) for beginners"
    return None


def check(plan, cands, terr, today, now_l):
    """Problems with an AI plan, as {where: [problems]}. Empty means it can be published."""
    bad = {}
    add = lambda k, m: bad.setdefault(k, []).append(m)  # noqa: E731
    start = max(_h(OPEN_AT), now_l.hour + now_l.minute / 60 - 0.75) if today["for"] == "today" else _h(OPEN_AT)

    def pick(where, level, lift, runs, a, b):
        see, wind = light_at(today, a, b)
        if not runs:
            add(where, "no runs")
        for n in runs:
            f = cands[level].get(n)
            if not f:
                add(where, f"{n!r} is not on the {level} list")
            elif lift not in f["lifts"]:
                add(where, f"{n} is not off {lift}; use {f['lifts']}")
            else:
                why = unfit(n, f, level, lift, see, wind, terr, today)
                if why:
                    add(where, why)

    for level in LEVELS:
        p = (plan.get("levels") or {}).get(level) or {}
        last = 0.0
        for k, s in enumerate(p.get("steps") or []):
            where = f"{level}.{k}"
            a, b = _h(s.get("from")), _h(s.get("to"))
            if a is None or b is None or b <= a or a < start - 0.01 or b > _h(CLOSE_AT) + 0.01 or a < last - 0.01:
                add(where, f"times {s.get('from')}-{s.get('to')} must be in order, after {int(start)}:{int(start % 1 * 60):02d} and before {CLOSE_AT}")
                a, b = a or 9.5, b or 16.5
            last = b
            pick(where, level, s["lift"], s["runs"], a, b)
            if DAY_TEXT_BAN.search(s["why"]):
                add(where, "wording: don't promise safety or mention gated zones")
            bk = s.get("backup") or {}
            if bk.get("lift") == s["lift"]:
                add(where + ".backup", "the backup must use a different lift")
            pick(where + ".backup", level, bk.get("lift"), bk.get("runs") or [], a, b)
        if DAY_TEXT_BAN.search(p.get("bail_out") or ""):
            add(f"{level}.bail_out", "wording: don't promise safety or mention gated zones")
    for k, r in enumerate(plan.get("runs_of_day") or []):
        where = f"run.{k}"
        level = "expert" if r.get("for") == "experts" else "intermediate"
        a, b = _h(r.get("from")), _h(r.get("to"))
        if a is None or b is None or b <= a or a < start - 0.01:
            add(where, "needs a time window still ahead, e.g. 13:00-15:00")
            continue
        pick(where, level, r["lift"], [r["run"]], a, b)
        f = cands[level].get(r["run"]) or {}
        if f and RANK[f["level"]] < 2:
            add(where, f"{r['run']} is a green; pick a blue for most skiers")
        if f and r.get("for") == "experts" and RANK[f["level"]] < 3:
            add(where, f"{r['run']} is not an expert run")
        if DAY_TEXT_BAN.search(r["why"] + r["unless"]):
            add(where, "wording: don't promise safety or mention gated zones")
    return bad


def prune(plan, bad):
    """Drop whatever still fails; keep the rest."""
    hit = lambda k: k in bad  # noqa: E731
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
        if hit(f"{level}.bail_out"):
            p["bail_out"] = ""
    plan["runs_of_day"] = [r for k, r in enumerate(plan["runs_of_day"]) if not hit(f"run.{k}")]
    return plan


def decorate(plan, cands):
    """Difficulty and grooming come from the resort's report, never from the AI."""
    tag = lambda lvl, n: {"name": n, "level": cands[lvl][n]["level"], "groomed": cands[lvl][n]["groomed"]}  # noqa: E731
    for level in LEVELS:
        for s in plan["levels"][level]["steps"]:
            s["runs"] = [tag(level, n) for n in s["runs"]]
            if s.get("backup"):
                s["backup"]["runs"] = [tag(level, n) for n in s["backup"]["runs"]]
    for r in plan["runs_of_day"]:
        r.update(tag("expert" if r["for"] == "experts" else "intermediate", r.pop("run")))
    return plan
