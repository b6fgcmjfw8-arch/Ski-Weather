"""Lifts & runs status from Sunshine's report.

Writes site/data/lifts.json for the "What's open" tab and appends a compact
snapshot to history/obs/lifts/YYYY-MM-DD.json (lift status through the day lets
us later check wind-hold thresholds against what actually happened).

Usage: python -m pipeline.lifts --history history --site site
"""
import argparse
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

from . import obs

TZ = ZoneInfo("America/Edmonton")


def grooming_seen(hist, data):
    """When the groomed-runs list last changed. Sunshine's page carries no timestamp for the
    grooming report, so we note the first check that saw a new list: the report went up
    between the previous check and that one (checks run at least hourly, day and night).
    grooming_log() keeps the list for each day."""
    groomed = sorted(t["name"] for a in data["areas"] for t in a["trails"] if t["groomed"])
    path = os.path.join(hist, "obs", "groomed_state.json")
    try:
        with open(path) as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = None
    if not st or st.get("groomed") != groomed:
        st = {"groomed": groomed, "seen_local": data["checked_local"],
              "prev_check_local": st.get("last_check_local") if st else None}
    st["last_check_local"] = data["checked_local"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(st, f, separators=(",", ":"))
    grooming_log(hist, data, st)
    # with no earlier check we only know the list was already there
    return {"at": st["seen_local"], "after": st.get("prev_check_local")}


def grooming_log(hist, data, st):
    """Keep one groomed list a day (history/obs/groomed_days.json, from 21 Dec 2026) and put each
    run's latest groomed date on it as last_groomed. A list belongs to the day it went up; one
    that appears after 5 pm is for the next morning. A day whose list never changed is left out:
    we can't tell a repeat from a report nobody updated."""
    path = os.path.join(hist, "obs", "groomed_days.json")
    days = {}
    if os.path.exists(path):
        with open(path) as f:
            days = json.load(f)      # unreadable: stop here rather than overwrite the history
    if st["groomed"]:                # an empty list is a page problem, not a day without grooming
        day = (dt.datetime.fromisoformat(st["seen_local"]) + dt.timedelta(hours=7)).date().isoformat()
        days[day] = {"seen_local": st["seen_local"], "runs": st["groomed"]}
        with open(path, "w") as f:
            json.dump(days, f, separators=(",", ":"), sort_keys=True)
    last = {}
    for d in sorted(days):
        for n in days[d]["runs"]:
            last[n] = d
    for a in data["areas"]:
        for t in a["trails"]:
            if t["name"] in last:
                t["last_groomed"] = last[t["name"]]
    if days:
        data["groom_log"] = {"from": min(days), "latest": max(days), "days": len(days)}


def update(hist, site):
    now = dt.datetime.now(dt.timezone.utc)
    try:
        data = obs.fetch_lifts()
    except Exception as e:  # noqa: BLE001
        print(f"lifts: fetch failed: {e}", file=sys.stderr)
        return False
    if not data["lifts"]:
        print("lifts: page parsed but no lifts found; keeping previous", file=sys.stderr)
        return False
    data["checked_utc"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    data["checked_local"] = now.astimezone(TZ).strftime("%Y-%m-%dT%H:%M")
    if hist:
        try:
            data["groomed_seen"] = grooming_seen(hist, data)
        except Exception as e:  # noqa: BLE001  open / closed matters more
            print(f"lifts: grooming record failed: {e}", file=sys.stderr)
    os.makedirs(os.path.join(site, "data"), exist_ok=True)
    with open(os.path.join(site, "data", "lifts.json"), "w") as f:
        json.dump(data, f, separators=(",", ":"))
    if hist:
        day = now.astimezone(TZ).strftime("%Y-%m-%d")
        path = os.path.join(hist, "obs", "lifts", f"{day}.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path) as f:
                snaps = json.load(f)
        except (OSError, ValueError):
            snaps = {}
        snaps[data["checked_local"]] = {
            "lifts": {x["name"]: x["status"] for x in data["lifts"]},
            "open_trails": sorted(t["name"] for a in data["areas"] for t in a["trails"] if t["status"] == "Open"),
            "summary": data["summary"],
        }
        with open(path, "w") as f:
            json.dump(snaps, f, separators=(",", ":"))
    print(f"lifts: {data['summary']}", file=sys.stderr)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", default=None)
    ap.add_argument("--site", default="site")
    args = ap.parse_args()
    update(args.history, args.site)


if __name__ == "__main__":
    main()
