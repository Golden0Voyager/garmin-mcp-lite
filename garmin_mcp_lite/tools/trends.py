"""Trends over a window, where the single-day tools only report a snapshot.

`garmin_training_status` answers "what is my load today". These answer "which way
is it going", which is what a training block is actually judged by.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any, Literal

from garmin_mcp_lite.client import get_client
from garmin_mcp_lite.tools._common import account_today, as_dict, as_list

#: Garmin stops serving these endpoints past 90 days, and a longer per-day scan
#: would cost more requests than the answer is worth.
MAX_DAYS = 90

#: Garmin's own banding for the endurance score, as labelled in Connect.
_ENDURANCE_LEVELS = {
    1: "recreational",
    2: "intermediate",
    3: "trained",
    4: "well_trained",
    5: "expert",
    6: "superior",
    7: "elite",
}


def _window(days: int, end: str | None, today: str) -> tuple[str, str]:
    """Resolve a window ending at `end` (default: the account's today)."""
    if days < 1:
        raise ValueError(f"days is {days}; it has to be at least 1.")
    if days > MAX_DAYS:
        raise ValueError(f"days is {days}; the maximum is {MAX_DAYS}.")
    last_day = date.fromisoformat(end or today)
    first = (last_day - timedelta(days=days - 1)).isoformat()
    return first, last_day.isoformat()


def _number(value: Any) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _device_entry(payload: Any) -> dict:
    """The primary training device's record, or the first one Garmin lists."""
    devices = as_dict(as_dict(as_dict(payload).get("mostRecentTrainingStatus")).get("latestTrainingStatusData"))
    entries = [value for value in devices.values() if isinstance(value, dict)]
    return next((entry for entry in entries if entry.get("primaryTrainingDevice")), entries[0] if entries else {})


def training_load_trend(days: int = 28, end: str | None = None) -> dict:
    """Daily acute and chronic training load, and the ratio Garmin derives from them.

    These are Garmin's `dailyTrainingLoadAcute` / `dailyTrainingLoadChronic`
    values, not TrainingPeaks CTL/ATL. They sit on Garmin's weekly load scale, so
    their difference is not comparable to a TrainingPeaks TSB and TSB form
    thresholds do not apply. Read the direction of `chronic` and the
    `acwr_status` Garmin reports instead.

    A day is listed only when the training-status record belongs to that day.
    Garmin answers a per-day request with the latest record it has, so a day
    whose record carries an earlier `calendarDate` is skipped rather than
    relabelled — otherwise yesterday's load would be reported as today's.

    `days` defaults to 28; values above 90 return an error. `end` defaults to the account's
    today. Cost: one request per day in the window, six at a time.
    """
    client = get_client()
    try:
        first, last = _window(days, end, account_today(client))
    except ValueError as e:
        return {"error": str(e)}

    first_day = date.fromisoformat(first)
    span = (date.fromisoformat(last) - first_day).days + 1
    window = [(first_day + timedelta(days=offset)).isoformat() for offset in range(span)]

    failures: list[str] = []

    def _one(day: str) -> dict | None:
        try:
            payload = client.get_training_status(day)
        except Exception as e:  # one bad day must not cost the whole series
            failures.append(str(e))
            return None
        entry = _device_entry(payload)
        record_day = str(entry.get("calendarDate") or "")[:10]
        if record_day and record_day != day:
            return None  # carried forward from an earlier sync
        load = as_dict(entry.get("acuteTrainingLoadDTO"))
        if not load:
            return None
        return {
            "date": day,
            "acute": _number(load.get("dailyTrainingLoadAcute")),
            "chronic": _number(load.get("dailyTrainingLoadChronic")),
            "acwr": _number(load.get("dailyAcuteChronicWorkloadRatio")),
            "acwr_status": load.get("acwrStatus"),
        }

    with ThreadPoolExecutor(max_workers=min(len(window), 6)) as pool:
        series = [row for row in pool.map(_one, window) if row]

    if not series:
        # Distinguish "the device recorded nothing" from "every request failed".
        return {"error": failures[0]} if failures else {"start": first, "end": last, "days_with_data": 0, "series": []}

    result: dict[str, Any] = {
        "start": first,
        "end": last,
        "days_with_data": len(series),
        "latest": series[-1],
        "series": series,
    }
    start_chronic, end_chronic = _number(series[0]["chronic"]), _number(series[-1]["chronic"])
    if start_chronic is not None and end_chronic is not None:
        result["chronic_change"] = round(float(end_chronic) - float(start_chronic), 1)
    return result


def training_load_activities(
    days: int = 7,
    end: str | None = None,
    activity_type: str | None = None,
) -> dict:
    """Individual activities and the training load Garmin assigns to each.

    One request over the window (`get_training_load_activities`). `days`
    defaults to 7 and is capped at 90; `end` defaults to the account's today.
    `activity_type` optionally passes Garmin's activity type filter (for
    example `"running"`). Activities are returned oldest first, with Garmin's
    `trainingEffectLabelSrvrCalc` preferred over `trainingEffectLabel` when
    present.
    """
    client = get_client()
    try:
        first, last = _window(days, end, account_today(client))
    except ValueError as e:
        return {"error": str(e)}

    try:
        if activity_type:
            rows = client.get_training_load_activities(first, last, activitytype=activity_type)
        else:
            rows = client.get_training_load_activities(first, last)
    except Exception as e:
        return {"error": str(e)}

    activities: list[dict[str, Any]] = []
    for item in as_list(rows):
        if not isinstance(item, dict):
            continue
        load = _number(item.get("activityTrainingLoad"))
        activities.append(
            {
                "activity_id": item.get("activityId"),
                "start_local": item.get("startLocal"),
                "training_load": round(float(load), 1) if load is not None else None,
                "training_effect_label": item.get("trainingEffectLabelSrvrCalc") or item.get("trainingEffectLabel"),
            }
        )
    activities.sort(key=lambda entry: str(entry.get("start_local") or ""))
    total_load = sum(float(entry["training_load"]) for entry in activities if entry["training_load"] is not None)
    return {
        "start": first,
        "end": last,
        "activity_type": activity_type,
        "count": len(activities),
        "total_load": round(total_load, 1),
        "activities": activities,
    }


def _endurance(first: str, last: str) -> dict:
    payload = as_dict(get_client().get_endurance_score(first, last, "weekly"))
    latest = as_dict(payload.get("enduranceScoreDTO"))
    series = []
    for week_start, week in sorted(as_dict(payload.get("groupMap")).items()):
        block = as_dict(week)
        series.append(
            {
                "week_start": week_start,
                "avg": _number(block.get("groupAverage")),
                "max": _number(block.get("groupMax")),
            }
        )
    level_id = latest.get("classification")
    return {
        "avg": _number(payload.get("avg")),
        "max": _number(payload.get("max")),
        "latest": {
            "date": latest.get("calendarDate"),
            "score": _number(latest.get("overallScore")),
            "level": _ENDURANCE_LEVELS.get(level_id, level_id) if level_id is not None else None,
        },
        "series": series,
    }


def _hill(first: str, last: str) -> dict:
    payload = as_dict(get_client().get_hill_score(first, last))
    daily = [entry for entry in as_list(payload.get("hillScoreDTOList")) if isinstance(entry, dict)]
    daily.sort(key=lambda entry: str(entry.get("calendarDate") or ""))
    latest = daily[-1] if daily else {}
    period_avg = as_dict(payload.get("periodAvgScore"))
    return {
        "avg": _number(next(iter(period_avg.values()), None)),
        "max": _number(payload.get("maxScore")),
        "latest": {
            "date": latest.get("calendarDate"),
            "overall": _number(latest.get("overallScore")),
            "strength": _number(latest.get("strengthScore")),
            "endurance": _number(latest.get("enduranceScore")),
            # Left as Garmin's id: its labels differ from the endurance score's.
            "classification_id": latest.get("hillScoreClassificationId"),
        },
        "series": [
            {
                "date": entry.get("calendarDate"),
                "overall": _number(entry.get("overallScore")),
                "strength": _number(entry.get("strengthScore")),
                "endurance": _number(entry.get("enduranceScore")),
            }
            for entry in daily
        ],
    }


def _running_tolerance(first: str, last: str) -> dict:
    entries = [entry for entry in as_list(get_client().get_running_tolerance(first, last, "weekly")) if isinstance(entry, dict)]
    entries.sort(key=lambda entry: str(entry.get("calendarDate") or ""))
    latest = entries[-1] if entries else {}
    return {
        "latest": {
            "date": latest.get("calendarDate"),
            "tolerance_km": _km(latest.get("acuteTolerance")),
            "acute_load_km": _km(latest.get("acuteImpactLoad")),
            "distance_km": _km(latest.get("acuteDistance")),
        },
        "series": [
            {
                "date": entry.get("calendarDate"),
                "tolerance_km": _km(entry.get("acuteTolerance")),
                "acute_load_km": _km(entry.get("acuteImpactLoad")),
                "distance_km": _km(entry.get("acuteDistance")),
            }
            for entry in entries
        ],
    }


def _km(meters: Any) -> float | None:
    """Metres to kilometres; Garmin expresses these three in metres."""
    value = _number(meters)
    return round(float(value) / 1000.0, 2) if value is not None else None


def performance_trend(
    metric: Literal["endurance", "hill", "running_tolerance", "all"] = "all",
    weeks: int = 12,
) -> dict:
    """How the fitness scores behind training status are moving.

    `endurance` and `hill` are Garmin's 0-100 scores; `running_tolerance` is the
    running load an athlete can currently absorb, against the load recent runs
    produced. Endurance and hill are unitless 0-100 scores; only
    running_tolerance is expressed in kilometres.

    `garmin_training_status` reports today's values; this reports the direction
    over a window. `weeks` defaults to 12; values above 13 (90 days) return an error.

    A metric Garmin cannot serve for the window reports its own `error` under
    that key instead of failing the whole call.
    """
    client = get_client()
    try:
        first, last = _window(weeks * 7, None, account_today(client))
    except ValueError as e:
        return {"error": str(e)}

    builders = {
        "endurance": _endurance,
        "hill": _hill,
        "running_tolerance": _running_tolerance,
    }
    wanted = builders if metric == "all" else {metric: builders[metric]}

    result: dict[str, Any] = {"start": first, "end": last}
    for name, build in wanted.items():
        try:
            result[name] = build(first, last)
        except Exception as e:
            result[name] = {"error": str(e)}
    return result
