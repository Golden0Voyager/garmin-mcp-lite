from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from garmin_mcp_lite.client import get_client
from garmin_mcp_lite.tools._common import account_today, as_list

_FLIGHT_KEYS = (
    "originLocation",
    "originTimezone",
    "originTimestamp",
    "destinationLocation",
    "destinationTimezone",
    "destinationTimestamp",
)
_UTC_OFFSET_RE = re.compile(r"^([+-])(\d{2}):(\d{2})$")
_UTC_OFFSET_MIN_MINUTES = -12 * 60
_UTC_OFFSET_MAX_MINUTES = 14 * 60
_OVERLAP_HINT = (
    "A jet lag trip already overlaps this date range. Read garmin_jetlag_trips to see "
    "existing trips, then choose non-overlapping dates or delete the conflicting trip "
    "with garmin_delete_jetlag_trip."
)


def _parse_iso_date(raw: Any, label: str) -> tuple[str, str | None]:
    """Validate a strict YYYY-MM-DD date and return (text, error)."""
    text = raw.strip() if isinstance(raw, str) else ""
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return text, f"Invalid {label} '{raw}': expected YYYY-MM-DD"
    if parsed.isoformat() != text:
        return text, f"Invalid {label} '{raw}': expected YYYY-MM-DD"
    return text, None


def _valid_offset(raw: Any) -> bool:
    """Whether raw is a signed UTC offset within Garmin's -12:00..+14:00 range."""
    if not isinstance(raw, str):
        return False
    match = _UTC_OFFSET_RE.fullmatch(raw)
    if not match:
        return False
    minutes = int(match.group(3))
    if minutes > 59:
        return False
    sign = -1 if match.group(1) == "-" else 1
    total = sign * (int(match.group(2)) * 60 + minutes)
    return _UTC_OFFSET_MIN_MINUTES <= total <= _UTC_OFFSET_MAX_MINUTES


def _validate_timestamp(raw: Any, name: str) -> str | None:
    """Return an error message for an invalid local timestamp, else None."""
    if not isinstance(raw, str) or "T" not in raw:
        return f"Invalid {name} {raw!r}: expected a local date and time such as '2027-02-26T14:00:00'"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return f"Invalid {name} {raw!r}: expected a local date and time such as '2027-02-26T14:00:00'"
    if parsed.tzinfo is not None:
        return f"Invalid {name} {raw!r}: must be local time without a timezone suffix"
    return None


def _validate_flights(flights: Any) -> str | None:
    """Validate the flight list before sending it to Garmin; return an error or None."""
    if not isinstance(flights, list) or not flights:
        return "flights must be a non-empty list of flight objects"
    for index, flight in enumerate(flights):
        name = f"flights[{index}]"
        if not isinstance(flight, dict):
            return f"{name} must be an object with {', '.join(_FLIGHT_KEYS)}"
        missing = [key for key in _FLIGHT_KEYS if not flight.get(key)]
        if missing:
            return f"{name} is missing {', '.join(missing)}"
        for side in ("origin", "destination"):
            location = flight[f"{side}Location"]
            if not isinstance(location, str) or not location.strip():
                return f"{name}.{side}Location must be a non-empty city or airport name"
            offset = flight[f"{side}Timezone"]
            if not _valid_offset(offset):
                return (
                    f"{name}.{side}Timezone must be a signed UTC offset between "
                    f"'-12:00' and '+14:00', such as '+08:00', got {offset!r}"
                )
            timestamp_error = _validate_timestamp(flight[f"{side}Timestamp"], f"{name}.{side}Timestamp")
            if timestamp_error:
                return timestamp_error
    return None


def _api_error(action: str, exc: Exception) -> dict[str, Any]:
    """Turn a Garmin write failure into an actionable error payload."""
    message = str(exc)
    if "already exists" in message.lower():
        return {"error": f"Failed to {action}: {message}", "hint": _OVERLAP_HINT}
    return {"error": f"Failed to {action}: {message}"}


def get_jetlag_trips() -> dict[str, Any]:
    """List all Garmin Jet Lag Adviser trips, with their flights and any daily guidance.

    Garmin calculates ``dailyStatus`` only after travel starts; it is absent on a
    newly created trip and appears here later. A trip is deleted automatically
    after it ends and the user has adjusted back to the home timezone.

    Returns ``{"count": int, "trips": [...]}``. When there are no trips, the
    response also carries a ``message`` explaining the empty state.
    """
    client = get_client()
    try:
        trips = as_list(client.get_jetlag_trips())
    except Exception as e:
        return {"error": f"Failed to fetch jet lag trips: {e}"}

    result: dict[str, Any] = {"count": len(trips), "trips": trips}
    if not trips:
        result["message"] = (
            "No jet lag trips found. Garmin's Jet Lag Adviser gives full guidance "
            "only for trips crossing 3 or more time zones."
        )
    return result


def get_jetlag_status(date: str | None = None) -> dict[str, Any]:
    """Get Garmin's Jet Lag Adviser guidance for a calendar date.

    Args:
        date: Date in YYYY-MM-DD format, read as the Garmin account's calendar
            date (the timezone on the Garmin profile, not the caller's). Defaults
            to today in that timezone.

    Returns ``{"date", "has_guidance": False, "message"}`` when no trip covers
    the date — Garmin's endpoint returns ``{}`` in that case, which is a normal
    empty state, not an error. Otherwise returns ``{"date", "has_guidance": True,
    "guidance": {...}}`` with Garmin's payload.
    """
    client = get_client()
    if date is not None and str(date).strip():
        target_date, err = _parse_iso_date(date, "date")
        if err:
            return {"error": err}
    else:
        target_date = account_today(client)

    try:
        data = client.get_jetlag_status(target_date)
    except Exception as e:
        return {"error": f"Failed to fetch jet lag status for {target_date}: {e}"}

    if not data:
        return {
            "date": target_date,
            "has_guidance": False,
            "message": (
                f"No jet lag guidance for {target_date}: Garmin returns an empty payload "
                "when no jet lag trip covers that date."
            ),
        }
    return {"date": target_date, "has_guidance": True, "guidance": data}


def add_jetlag_trip(
    start_date: str,
    end_date: str,
    flights: list[dict[str, Any]],
) -> dict[str, Any]:
    """Create a Jet Lag Adviser trip and verify it by reading the trip list back.

    Garmin's official guidance is designed for trips crossing 3 or more time
    zones, and the Connect app does not allow a departure date in the past.
    A trip is deleted automatically after it ends and the user has adjusted back
    to the home timezone. ``dailyStatus`` guidance appears only after travel
    starts and is absent from the create response.

    Args:
        start_date: Trip start date in YYYY-MM-DD format.
        end_date: Trip end date in YYYY-MM-DD format (not before start_date).
        flights: One dict per flight leg (a connection is two entries). Each leg
            requires six keys: ``originLocation`` / ``destinationLocation``
            (free-text city or airport name), ``originTimezone`` /
            ``destinationTimezone`` (signed UTC offset at that place on that
            date, e.g. ``"+08:00"``, in the range ``-12:00``..``+14:00``), and
            ``originTimestamp`` / ``destinationTimestamp`` (local wall-clock
            time such as ``"2027-02-26T14:00:00"``, with no timezone suffix).

    Returns ``{"ok": True, "trip_id", "verified": True, "trip": {...}, ...}``
    after reading the new trip back. If the create call succeeded but the
    read-back failed or missed the trip, ``verified`` is False and ``warning``
    explains what to check before retrying.
    """
    start, err = _parse_iso_date(start_date, "start_date")
    if err:
        return {"error": err}
    end, err = _parse_iso_date(end_date, "end_date")
    if err:
        return {"error": err}
    if start > end:
        return {"error": f"Invalid date range: start_date {start} is after end_date {end}"}

    flight_error = _validate_flights(flights)
    if flight_error:
        return {"error": flight_error}

    client = get_client()
    try:
        response = client.add_jetlag_trip(start, end, flights)
    except Exception as e:
        return _api_error("add jet lag trip", e)

    if not isinstance(response, dict) or response.get("tripId") is None:
        return {"error": f"Garmin did not return a tripId for the new trip: {response}"}

    trip_id = response["tripId"]
    result: dict[str, Any] = {
        "ok": True,
        "trip_id": trip_id,
        "start_date": start,
        "end_date": end,
        "verified": False,
        "note": (
            "Garmin calculates dailyStatus only after travel starts; it appears in "
            "garmin_jetlag_trips then."
        ),
    }

    try:
        trips = as_list(client.get_jetlag_trips())
    except Exception as e:
        result["warning"] = f"Trip created but read-back failed: {e}"
        return result

    matched = next(
        (
            trip
            for trip in trips
            if isinstance(trip, dict) and str(trip.get("tripId")) == str(trip_id)
        ),
        None,
    )
    if matched is None:
        result["warning"] = (
            f"Trip {trip_id} was created but not found in garmin_jetlag_trips read-back; "
            "check the trip list before retrying."
        )
        return result

    created_flight_ids = [
        flight.get("flightId")
        for flight in as_list(response.get("flights"))
        if isinstance(flight, dict) and flight.get("flightId") is not None
    ]
    stored_flight_ids = {
        flight.get("flightId")
        for flight in as_list(matched.get("flights"))
        if isinstance(flight, dict)
    }
    if any(flight_id not in stored_flight_ids for flight_id in created_flight_ids):
        result["warning"] = (
            f"Trip {trip_id} was found in read-back, but not every new flightId appears "
            "there; check garmin_jetlag_trips before relying on it."
        )
        return result

    result["verified"] = True
    result["trip"] = matched
    return result


def delete_jetlag_trip(trip_id: int | str) -> dict[str, Any]:
    """Delete a Jet Lag Adviser trip by trip ID and confirm it is gone.

    Args:
        trip_id: The numeric ``tripId`` from garmin_jetlag_trips (int or numeric
            string).

    Returns ``{"ok": True, "trip_id", "deleted": True, "verified": True}`` when
    the trip no longer appears in the trip list. If the delete call succeeded
    but the read-back still shows the trip or cannot be read, ``verified`` is
    False and ``warning`` explains what to check.
    """
    try:
        tid = int(str(trip_id).strip().strip("\"'"))
    except (ValueError, TypeError):
        return {"error": f"Invalid trip_id '{trip_id}': expected positive integer"}
    if tid <= 0:
        return {"error": f"Invalid trip_id '{trip_id}': expected positive integer"}

    client = get_client()
    try:
        client.delete_jetlag_trip(tid)
    except Exception as e:
        return {"error": f"Failed to delete jet lag trip {tid}: {e}", "trip_id": tid}

    result: dict[str, Any] = {
        "ok": True,
        "trip_id": tid,
        "deleted": True,
        "verified": False,
    }
    try:
        trips = as_list(client.get_jetlag_trips())
    except Exception as e:
        result["warning"] = f"Trip deleted but read-back failed: {e}"
        return result

    if any(isinstance(trip, dict) and str(trip.get("tripId")) == str(tid) for trip in trips):
        result["warning"] = f"Trip {tid} still appears in garmin_jetlag_trips after delete."
        return result

    result["verified"] = True
    return result
