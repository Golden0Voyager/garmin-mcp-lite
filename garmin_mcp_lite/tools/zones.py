from typing import Any, Literal

from garmin_mcp_lite.client import get_client
from garmin_mcp_lite.tools._common import as_dict, format_pace

_ZONE_LABELS = {1: "recovery", 2: "aerobic", 3: "tempo", 4: "threshold", 5: "anaerobic"}

# garminconnect only grew `Garmin.get_heart_rate_zones()` recently (it is absent
# in 0.3.3, which this project still supports). The raw endpoint is stable
# across versions and returns the same per-sport zone floors, so call it
# directly rather than depend on a method that may not exist.
_ZONES_ENDPOINT = "/biometric-service/heartRateZones"

_SPORT_KEYS = {
    "running": "RUNNING",
    "cycling": "CYCLING",
    "swimming": "SWIMMING",
    "default": "DEFAULT",
}


def _zone_ranges(entry: dict) -> list[dict[str, Any]]:
    """Turn Garmin's per-zone floor values into explicit [min, max] bpm ranges."""
    floors = [entry.get(f"zone{i}Floor") for i in range(1, 6)]
    max_hr = entry.get("maxHeartRateUsed")
    ranges: list[dict[str, Any]] = []
    for index, floor in enumerate(floors, start=1):
        if not isinstance(floor, (int, float)):
            continue
        # Skip over missing floors when closing this zone: taking the immediate
        # next index would make a zone straddle the gap and swallow every zone
        # above it (e.g. a missing zone3Floor pushed zone 2 up to max HR).
        next_floor = next((f for f in floors[index:] if isinstance(f, (int, float))), None)
        upper = next_floor - 1 if isinstance(next_floor, (int, float)) else max_hr
        ranges.append({
            "zone": index,
            "label": _ZONE_LABELS[index],
            "min": int(floor),
            "max": int(upper) if isinstance(upper, (int, float)) else None,
        })
    return ranges


def get_zones(
    sport: Literal["running", "cycling", "swimming", "default"] = "running",
) -> dict:
    """Get heart rate (and for running, power) zone boundaries and thresholds.

    For `sport="running"`, also returns `power_zones` (`ftp_watts` and Z1+ watt ranges
    from `get_power_zones_for_sport("running")`) alongside `lactate_threshold`.

    Use this to interpret the heart-rate-zone durations returned by
    `garmin_activity_detail` (fields=["hrZones"]), which only contain seconds
    per zone and no boundaries.

    Args:
        sport: Which zone configuration to return. One of: running, cycling,
               swimming, default (Garmin's account-wide default).
    """
    client = get_client()
    sport_key = _SPORT_KEYS[sport]

    try:
        all_zones = client.connectapi(_ZONES_ENDPOINT)
    except Exception as e:
        return {"error": str(e)}

    result: dict[str, Any] = {"sport": sport_key}

    entry = next((z for z in all_zones or [] if isinstance(z, dict) and z.get("sport") == sport_key), None)
    if entry is None:
        result["hr_zones"] = {"error": f"No heart rate zones configured for {sport_key}."}
    else:
        result["hr_zones"] = {
            "method": entry.get("trainingMethod"),
            "max_hr": entry.get("maxHeartRateUsed"),
            "resting_hr": entry.get("restingHeartRateUsed"),
            "lthr": entry.get("lactateThresholdHeartRateUsed"),
            "zones": _zone_ranges(entry),
        }

    if sport == "running":
        try:
            pz = as_dict(client.get_power_zones_for_sport("running"))
            ftp = pz.get("functionalThresholdPower")
            floors: list[tuple[int, float]] = []
            for i in range(1, 8):
                fval = pz.get(f"zone{i}Floor")
                if isinstance(fval, (int, float)) and fval > 0:
                    floors.append((i, float(fval)))
            result["power_zones"] = {
                "ftp_watts": int(ftp) if isinstance(ftp, (int, float)) else None,
                "zones": [
                    {
                        "zone": idx,
                        "label": _ZONE_LABELS.get(idx, f"zone{idx}"),
                        "min": int(fval),
                        "max": (int(floors[pos + 1][1]) - 1) if pos + 1 < len(floors) else None,
                    }
                    for pos, (idx, fval) in enumerate(floors)
                ],
            }
        except Exception as e:
            result["power_zones"] = {"error": str(e)}

    if sport in ("running", "default"):
        try:
            lt = client.get_lactate_threshold(latest=True)
            speed_and_hr = lt.get("speed_and_heart_rate") or {}
            power = lt.get("power") or {}
            # Garmin /latestLactateThreshold reports speed in cm/ms
            # (1 cm/ms = 10 m/s): live 0.39444334 -> 3.944 m/s -> 4:13/km.
            speed = speed_and_hr.get("speed")
            speed_mps = speed * 10 if isinstance(speed, (int, float)) and speed > 0 else None
            result["lactate_threshold"] = {
                "heart_rate": speed_and_hr.get("heartRate"),
                "pace_per_km": format_pace(1000 / speed_mps) if speed_mps else None,
                "running_power_w": power.get("functionalThresholdPower"),
                "stale": power.get("isStale"),
            }
        except Exception as e:
            result["lactate_threshold"] = {"error": str(e)}

    if sport == "cycling":
        try:
            ftp_raw = client.get_cycling_ftp()
            # The library annotates this as dict | list[dict]; the endpoint has
            # returned a single dict for every version this project supports.
            ftp = as_dict(ftp_raw[0]) if isinstance(ftp_raw, list) and ftp_raw else as_dict(ftp_raw)
            result["ftp"] = {
                "watts": ftp.get("functionalThresholdPower"),
                "date": (ftp.get("calendarDate") or "")[:10] or None,
                "stale": ftp.get("isStale"),
            }
        except Exception as e:
            result["ftp"] = {"error": str(e)}

    return result
