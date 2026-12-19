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
    Only the current list and that time are kept, not a history of grooming."""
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
    # with no earlier check we only know the list was already there
    return {"at": st["seen_local"], "after": st.get("prev_check_local")}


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
        data["groomed_seen"] = grooming_seen(hist, data)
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
