"""Open-Meteo fetching helpers (stdlib only)."""
import json
import time
import urllib.parse
import urllib.request

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"

DET_HOURLY = [
    "temperature_2m", "relative_humidity_2m", "precipitation", "rain", "snowfall",
    "snow_depth", "freezing_level_height", "wind_speed_10m", "wind_gusts_10m",
    "wind_direction_10m", "visibility", "cloud_cover", "cloud_cover_low", "weather_code",
    "wind_speed_700hPa", "wind_direction_700hPa",
]
ENS_HOURLY = [
    "temperature_2m", "relative_humidity_2m", "precipitation", "wind_speed_10m",
    "wind_gusts_10m", "cloud_cover", "freezing_level_height",
]

UA = "ski-weather-dashboard/1.0 (personal, non-commercial)"


def _get(url, params, retries=3):
    q = urllib.parse.urlencode(params, safe=",")
    full = f"{url}?{q}"
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(full, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read().decode("utf-8"))
            if isinstance(data, dict) and data.get("error"):
                raise RuntimeError(data.get("reason", "error"))
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"{url} failed: {last}")


def _loc_params(points):
    return {
        "latitude": ",".join(str(p["lat"]) for p in points),
        "longitude": ",".join(str(p["lon"]) for p in points),
        "elevation": ",".join(str(p["elev"]) for p in points),
    }


def fetch_deterministic(model, points, tz, past_days=7, forecast_days=16):
    params = {
        **_loc_params(points),
        "hourly": ",".join(DET_HOURLY),
        "models": model,
        "past_days": past_days,
        "forecast_days": forecast_days,
        "timezone": tz,
    }
    data = _get(FORECAST_URL, params)
    locs = data if isinstance(data, list) else [data]
    return {p["key"]: loc["hourly"] for p, loc in zip(points, locs)}


def fetch_ensemble(model, points, tz, past_days=2, forecast_days=16):
    params = {
        **_loc_params(points),
        "hourly": ",".join(ENS_HOURLY),
        "models": model,
        "past_days": past_days,
        "forecast_days": forecast_days,
        "timezone": tz,
    }
    data = _get(ENSEMBLE_URL, params)
    locs = data if isinstance(data, list) else [data]
    out = {}
    for p, loc in zip(points, locs):
        h = loc["hourly"]
        # Split into members: control is the bare name, others are _memberNN.
        members = {}
        for k, v in h.items():
            if k == "time":
                continue
            if "_member" in k:
                var, mem = k.rsplit("_member", 1)
                mem = int(mem)
            else:
                var, mem = k, 0
            members.setdefault(mem, {})[var] = v
        # Drop members with no precipitation data at all.
        mlist = [m for _, m in sorted(members.items())
                 if any(x is not None for x in m.get("precipitation", []))]
        out[p["key"]] = {"time": h["time"], "members": mlist}
    return out
