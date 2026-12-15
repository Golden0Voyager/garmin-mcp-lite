from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Protocol


class AccountClock(Protocol):
    """The one thing a Garmin client must provide to cut a day correctly."""

    def today(self) -> date: ...


class AccountNow(Protocol):
    """The one thing a Garmin client must provide to read the account's clock."""

    def now(self) -> datetime: ...


def account_today(client: AccountClock) -> str:
    """Today's calendar date in the Garmin account's timezone.

    Garmin keys its daily payloads — HRV, health, body composition, activity
    windows — by the account's local day, taken from the profile timezone, not
    from the timezone of the machine running this server. A host in another
    zone asking for its own "today" silently gets the neighbouring day.

    `local_today` is the deliberate exception: an artifact that belongs to the
    host rather than to Garmin.
    """
    return client.today().isoformat()


def account_days_ago(client: AccountClock, days: int) -> str:
    """`days` before today, counted in the Garmin account's timezone."""
    return (client.today() - timedelta(days=days)).isoformat()


def account_now(client: AccountNow) -> str:
    """The account's local wall clock, as YYYY-MM-DDTHH:MM:SS.

    A write that carries no explicit time is stamped with this, so the entry
    lands at the hour the user would call "now" in their own zone.
    """
    return client.now().strftime("%Y-%m-%dT%H:%M:%S")


def local_today() -> str:
    """Today's date on this machine — only for artifacts that are local by design.

    The ledger file is named by the day the user is living in, not by the day
    their Garmin account is in, so it uses this and not `account_today`.
    """
    return datetime.now().strftime("%Y-%m-%d")


def schedule_row_fields(row: dict) -> dict[str, Any]:
    """Normalize one schedule row, whichever of Garmin's two shapes sent it.

    The monthly calendar keys the day as `date` and puts `workoutId` at the top
    level; the period endpoint keys it as `calendarDate` and embeds the whole
    workout under `workout`, steps included. Both readers (the plan tools and the
    schedule-conflict check) go through here so a field one of them understands
    is never missing from the other.
    """
    embedded = row.get("workout")
    embedded = embedded if isinstance(embedded, dict) else {}
    sport_type = embedded.get("sportType")
    sport = (sport_type or {}).get("sportTypeKey") if isinstance(sport_type, dict) else None
    return {
        "date": str(row.get("date") or row.get("calendarDate") or row.get("scheduleDate") or "")[:10]
        or None,
        "workout_id": row.get("workoutId") or embedded.get("workoutId"),
        "schedule_id": row.get("workoutScheduleId") or row.get("scheduleId"),
        "calendar_item_id": row.get("id"),
        "name": embedded.get("workoutName") or row.get("title"),
        "sport": sport or row.get("sportTypeKey"),
        "duration": (
            embedded.get("estimatedDurationInSecs")
            or row.get("estimatedDurationInSecs")
            or row.get("estimatedDuration")
        ),
        "description": embedded.get("description"),
        "embedded": embedded,
    }


def as_dict(value: Any) -> dict[str, Any]:
    """Return `value` when it is a dict, otherwise an empty dict.

    Garmin routinely sends an explicit `null` where a nested object is
    documented (e.g. `eventCustomization.customGoal` on an event without a goal),
    so `payload.get("key", {})` is not enough: the key exists, its value is None,
    and the next `.get()` raises AttributeError.
    """
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    """Return `value` when it is a list, otherwise an empty list."""
    return value if isinstance(value, list) else []


def get_first(d: dict | None, *keys: str):
    if not isinstance(d, dict):
        return None
    for key in keys:
        if key in d:
            return d[key]
    return None


def pace_from_speed(avg_speed: float | int | None) -> str | None:
    if not avg_speed or avg_speed <= 0:
        return None
    pace_s_per_km = 1000 / float(avg_speed)
    return f"{int(pace_s_per_km // 60):02d}:{int(pace_s_per_km % 60):02d}"


def format_duration(seconds: float | int | None) -> str | None:
    """Format a duration in seconds as M:SS, or H:MM:SS once it reaches an hour."""
    if seconds is None:
        return None
    total = int(round(float(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_pace(seconds_per_km: float | int | None) -> str | None:
    """Format a per-kilometre pace as zero-padded MM:SS, matching pace_from_speed."""
    if not seconds_per_km or seconds_per_km <= 0:
        return None
    total = int(round(float(seconds_per_km)))
    return f"{total // 60:02d}:{total % 60:02d}"


def activity_type_key(activity: dict) -> str:
    return (activity.get("activityType") or {}).get("typeKey", "").lower()


def activity_local_date(activity: dict) -> str | None:
    start = activity.get("startTimeLocal")
    if isinstance(start, str) and len(start) >= 10:
        return start[:10]
    return None


def summarize_activity(activity: dict, activity_id: int | None = None) -> dict:
    activity_id = activity_id if activity_id is not None else activity.get("activityId")
    distance_m = activity.get("distance")
    duration_s = activity.get("duration")
    return {
        "id": activity_id,
        "name": activity.get("activityName"),
        "type": activity_type_key(activity),
        "date": activity.get("startTimeLocal"),
        "distance_km": round(distance_m / 1000, 2) if distance_m else None,
        "duration_min": int(duration_s // 60) if duration_s else None,
        "calories": int(activity["calories"]) if activity.get("calories") else None,
        "avg_hr": int(activity["averageHR"]) if activity.get("averageHR") else None,
        "max_hr": int(activity["maxHR"]) if activity.get("maxHR") else None,
        "pace": pace_from_speed(activity.get("averageSpeed")),
        "vo2max": activity.get("vO2MaxValue"),
    }


def missing_endpoint(exc: BaseException) -> bool:
    """Whether this failure means "the endpoint is absent", and nothing else.

    Only that may degrade to a slower per-day path. A 401, a 429 or a network
    error is a real failure: degrading would turn one failed request into ninety.
    """
    seen: set[int] = set()
    link: BaseException | None = exc
    while link is not None and id(link) not in seen:
        seen.add(id(link))
        # Only the top-level AttributeError means "the method is absent". One
        # deeper in the chain is usually a bug inside the endpoint's own code.
        if isinstance(link, AttributeError) and link is exc:
            return True
        if getattr(getattr(link, "response", None), "status_code", None) == 404:
            return True
        link = link.__cause__ or link.__context__
    return False
