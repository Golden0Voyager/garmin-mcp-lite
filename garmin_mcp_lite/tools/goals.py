from __future__ import annotations

from typing import Any, Literal

from garmin_mcp_lite.client import get_client
from garmin_mcp_lite.tools._common import as_dict, as_list, format_duration


def _km(meters: Any) -> float | None:
    """Meters to kilometres; None for anything Garmin did not fill in."""
    if isinstance(meters, bool) or not isinstance(meters, (int, float)):
        return None
    return round(float(meters) / 1000.0, 2)


def _compact(block: dict[str, Any]) -> dict[str, Any]:
    """Drop the nulls Garmin sends for every unit a goal does not track."""
    return {key: value for key, value in block.items() if value is not None}


def _amounts(raw: dict[str, Any]) -> dict[str, Any]:
    """The units a Garmin goal can be measured in, normalised."""
    return _compact(
        {
            "distance_km": _km(raw.get("distanceInMeters")),
            "duration": format_duration(raw.get("durationInSeconds")),
            "calories": raw.get("caloriesInKiloCalories"),
            "activities": raw.get("numberOfActivities"),
            "days": raw.get("days"),
        }
    )


def _goal(raw: Any) -> dict[str, Any]:
    """One goal, with the target, the progress and the remainder kept apart."""
    goal = as_dict(raw)
    entry = _compact(
        {
            "id": goal.get("id"),
            "name": goal.get("name"),
            "type": goal.get("type"),
            "activity_type": goal.get("activityType"),
            "period": goal.get("period"),
            "start_date": goal.get("startDate"),
            "end_date": goal.get("endDate"),
            "active": goal.get("active"),
            "completed": goal.get("completed"),
        }
    )

    target = _amounts(goal)
    if target:
        entry["target"] = target

    # Older payloads keep the target at the top level and omit these entirely.
    for name in ("progress", "remaining", "overage"):
        block = as_dict(goal.get(name))
        if not block:
            continue
        shaped = _amounts(block)
        if block.get("percent") is not None:
            shaped["percent"] = block["percent"]
        if shaped:
            entry[name] = shaped

    return entry


def get_goals(status: Literal["active", "future", "past"] = "active") -> dict:
    """Read the goals set on Garmin Connect, with progress and what is left.

    Goals are the target side of what `garmin_race_prediction` forecasts: a goal
    of 3:30 beside a prediction of 3:41 is the answer to "am I on track".

    Garmin only returns its Connect-UI goals (named distance/duration
    accumulation targets) to a request carrying the browser's fetch-metadata
    header. garminconnect sends it, so an empty list here means the account
    genuinely has no goal in that state — not that the request was dropped.

    Args:
        status: active (default), future, or past.
    """
    client = get_client()
    try:
        raw = client.get_goals(status)
    except Exception as e:
        return {"error": str(e)}

    goals = [_goal(item) for item in as_list(raw)]
    return {"status": status, "count": len(goals), "goals": goals}
