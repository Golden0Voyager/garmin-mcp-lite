from __future__ import annotations

from contextlib import suppress
from datetime import date
from typing import Any

from garmin_mcp_lite.client import get_client
from garmin_mcp_lite.tools._common import as_dict, as_list, schedule_row_fields


def _event_day(raw: Any) -> date | None:
    try:
        return date.fromisoformat(str(raw or "")[:10])
    except ValueError:
        return None


def _pace_to_speed(pace_str: str | None) -> float | None:
    """Convert pace string 'MM:SS' or 'M:SS' to speed in meters per second (m/s)."""
    if not pace_str or not isinstance(pace_str, str):
        return None
    parts = [p.strip() for p in pace_str.split(":") if p.strip()]
    try:
        if len(parts) == 2:
            m, s = int(parts[0]), int(parts[1])
            total_seconds = m * 60 + s
            if total_seconds <= 0:
                return None
            return round(1000.0 / total_seconds, 3)
    except ValueError:
        return None
    return None


def _hr_bounds(hr_min: int | None, hr_max: int | None) -> tuple[float, float] | None:
    """Resolve lower/upper bpm bounds for a custom Garmin HR target."""
    if hr_min is not None and hr_max is not None:
        return float(min(hr_min, hr_max)), float(max(hr_min, hr_max))
    if hr_max is not None:
        return float(min(60, hr_max)), float(hr_max)
    if hr_min is not None:
        return float(hr_min), float(max(hr_min, 200))
    return None


def _build_target(
    pace_min: str | None = None,
    pace_max: str | None = None,
    hr_min: int | None = None,
    hr_max: int | None = None,
    hr_zone: int | None = None,
    watts_min: float | None = None,
    watts_max: float | None = None,
    cadence_min: float | None = None,
    cadence_max: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build Garmin targetType and target values (power, pace, HR, cadence or no.target).

    Pair checks run first so a one-sided pace or cadence is refused even when
    another target type on the same step would take precedence. Precedence when
    several complete targets are supplied: watts > pace > HR > cadence > HR zone.
    """
    speed_fast = _pace_to_speed(pace_min)
    speed_slow = _pace_to_speed(pace_max)
    if (speed_fast is None) != (speed_slow is None):
        raise ValueError("Pace targets need both pace_min and pace_max (or neither).")
    if (cadence_min is None) != (cadence_max is None):
        raise ValueError("Cadence targets need both cadence_min and cadence_max (or neither).")

    power_target = {"workoutTargetTypeId": 2, "workoutTargetTypeKey": "power.zone", "displayOrder": 2}
    if watts_min is not None and watts_max is not None:
        w_low, w_high = min(float(watts_min), float(watts_max)), max(float(watts_min), float(watts_max))
        return (power_target, {"targetValueOne": w_low, "targetValueTwo": w_high})
    if watts_min is not None:
        base = float(watts_min)
        return (power_target, {"targetValueOne": round(base * 0.95, 1), "targetValueTwo": round(base * 1.05, 1)})
    if watts_max is not None:
        base = float(watts_max)
        return (power_target, {"targetValueOne": round(base * 0.95, 1), "targetValueTwo": round(base * 1.05, 1)})

    if speed_fast is not None and speed_slow is not None:
        return (
            {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone", "displayOrder": 6},
            {"targetValueOne": max(speed_fast, speed_slow), "targetValueTwo": min(speed_fast, speed_slow)},
        )

    bounds = _hr_bounds(hr_min, hr_max)
    if bounds is not None:
        return (
            {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone", "displayOrder": 4},
            {"targetValueOne": bounds[0], "targetValueTwo": bounds[1]},
        )

    if cadence_min is not None and cadence_max is not None:
        return (
            {"workoutTargetTypeId": 3, "workoutTargetTypeKey": "cadence", "displayOrder": 3},
            {
                "targetValueOne": float(min(cadence_min, cadence_max)),
                "targetValueTwo": float(max(cadence_min, cadence_max)),
            },
        )

    if hr_zone is not None and 1 <= int(hr_zone) <= 5:
        return (
            {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone", "displayOrder": 4},
            {"zoneNumber": int(hr_zone)},
        )

    return ({"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target", "displayOrder": 1}, {})


def _build_step(
    step_order: int,
    step_type_key: str,
    distance_km: float | None = None,
    duration_seconds: float | None = None,
    pace_min: str | None = None,
    pace_max: str | None = None,
    hr_min: int | None = None,
    hr_max: int | None = None,
    hr_zone: int | None = None,
    description: str = "",
    watts_min: float | None = None,
    watts_max: float | None = None,
    cadence_min: float | None = None,
    cadence_max: float | None = None,
) -> dict[str, Any]:
    """Build a single ExecutableStepDTO for Garmin workout."""
    step_type_ids = {
        "warmup": (1, "warmup", 1),
        "cooldown": (2, "cooldown", 2),
        "interval": (3, "interval", 3),
        "recovery": (4, "recovery", 4),
    }
    type_id, type_key, display_order = step_type_ids.get(step_type_key, (3, "interval", 3))

    step: dict[str, Any] = {
        "type": "ExecutableStepDTO",
        "stepOrder": step_order,
        "stepType": {
            "stepTypeId": type_id,
            "stepTypeKey": type_key,
            "displayOrder": display_order,
        },
        "description": description or "",
    }

    # Condition: distance or time
    if distance_km is not None and distance_km > 0:
        step["endCondition"] = {
            "conditionTypeId": 1,
            "conditionTypeKey": "distance",
            "displayOrder": 1,
            "displayable": True,
        }
        step["endConditionValue"] = round(float(distance_km) * 1000.0, 1)
    elif duration_seconds is not None and duration_seconds > 0:
        step["endCondition"] = {
            "conditionTypeId": 2,
            "conditionTypeKey": "time",
            "displayOrder": 2,
            "displayable": True,
        }
        step["endConditionValue"] = round(float(duration_seconds), 1)
    else:
        # Default fallback: lap button press
        step["endCondition"] = {
            "conditionTypeId": 3,
            "conditionTypeKey": "lap.button",
            "displayOrder": 3,
            "displayable": True,
        }
        step["endConditionValue"] = 1.0

    target_type, target_values = _build_target(
        pace_min=pace_min,
        pace_max=pace_max,
        hr_min=hr_min,
        hr_max=hr_max,
        hr_zone=hr_zone,
        watts_min=watts_min,
        watts_max=watts_max,
        cadence_min=cadence_min,
        cadence_max=cadence_max,
    )
    step["targetType"] = target_type
    step.update(target_values)

    return step


def _parse_positive_id(raw: int | str, label: str) -> tuple[int | None, str | None]:
    """Parse a positive numeric ID; returns (parsed_id, error_message).

    Quotes are stripped first: the CLI takes JSON, so an id often arrives as
    `'"1844464288"'` and an unstripped string would be rejected as non-numeric.
    """
    try:
        val = int(str(raw).strip().strip("\"'"))
    except (ValueError, TypeError):
        return None, f"Invalid {label} '{raw}': expected positive integer"
    if val <= 0:
        return None, f"Invalid {label} '{raw}': expected positive integer"
    return val, None


def _conflicts_on(
    client: Any, day: str, skip_workout_id: Any
) -> list[dict[str, Any]] | None:
    """Sessions already on `day`, excluding the template just uploaded.

    Two sessions on one day is legitimate (a run and a ride), so occupancy is
    reported rather than refused. Returns `None` when the lookup itself fails:
    an empty list would read as "the day is free", which the check did not
    establish.
    """
    try:
        rows = client.get_scheduled_workouts_by_period(day, day)
    except Exception:
        return None

    conflicts: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        # Same normalization the plan tools use, so a row without an embedded
        # workout still reports its name and sport instead of nulls.
        fields = schedule_row_fields(row)
        if fields["workout_id"] == skip_workout_id:
            continue
        conflicts.append(
            {
                "schedule_id": fields["schedule_id"],
                "workout_id": fields["workout_id"],
                "name": fields["name"],
                "sport": fields["sport"],
            }
        )
    return conflicts


def _publish_workout(
    client: Any, payload: dict[str, Any], name: str, day: str, steps_count: int
) -> dict[str, Any]:
    """Upload a template and put it on the calendar, reporting what is there.

    `conflicts` lists the sessions already on that day before this one, excluding
    the template just uploaded. `schedule_id_note` says it may not be usable
    immediately: Garmin indexes a new schedule asynchronously, so an immediate
    `garmin_delete_workout` can answer 404 until the index catches up.
    """
    upload_resp = client.upload_workout(payload)
    workout_id = upload_resp.get("workoutId") if isinstance(upload_resp, dict) else None
    if not workout_id:
        return {"error": f"Failed to upload workout: {upload_resp}"}

    conflicts = _conflicts_on(client, day, skip_workout_id=workout_id)

    try:
        sched_resp = client.schedule_workout(workout_id, day)
    except Exception as exc:
        # The template is already uploaded. Hand its id back so the caller can
        # retry the scheduling instead of uploading a second copy.
        return {
            "error": f"Workout uploaded but scheduling failed: {exc}",
            "uploaded": True,
            "workout_id": workout_id,
            "name": name,
            "date": day,
            "conflicts": conflicts,
        }
    sched_id = sched_resp.get("workoutScheduleId") if isinstance(sched_resp, dict) else None

    return {
        "ok": True,
        "workout_id": workout_id,
        "schedule_id": sched_id,
        "name": name,
        "date": day,
        "steps_count": steps_count,
        "conflicts": conflicts,
        "schedule_id_note": (
            "Garmin indexes a new schedule asynchronously; if an immediate "
            "garmin_delete_workout answers 404, wait and retry with this "
            "schedule_id, or read back with garmin_scheduled_workouts."
        ),
    }


_ITEM_TARGET_KEYS = (
    "pace_min", "pace_max", "hr_min", "hr_max", "hr_zone",
    "watts_min", "watts_max", "ftp_pct_min", "ftp_pct_max",
    "cadence_min", "cadence_max",
)


def _interval_specs(intervals: Any) -> list[dict[str, Any]]:
    """All interval item dicts plus any one-level repeat-group child dicts."""
    specs: list[dict[str, Any]] = []
    for item in as_list(intervals):
        if not isinstance(item, dict):
            continue
        specs.append(item)
        if isinstance(item.get("steps"), list):
            specs.extend(c for c in item["steps"] if isinstance(c, dict))
    return specs


def _resolve_running_ftp(
    client: Any,
    ftp_pct_min: float | None,
    ftp_pct_max: float | None,
    intervals: Any,
) -> tuple[float | None, dict[str, Any] | None]:
    """Look up running threshold power once, only when an FTP% target needs it."""
    needs_ftp = ftp_pct_min is not None or ftp_pct_max is not None or any(
        s.get("ftp_pct_min") is not None or s.get("ftp_pct_max") is not None
        for s in _interval_specs(intervals)
    )
    if not needs_ftp:
        return None, None
    try:
        pz = as_dict(client.get_power_zones_for_sport("running"))
        ftp = pz.get("functionalThresholdPower")
    except Exception as exc:
        return None, {"error": f"Failed to read running threshold power for FTP% targets: {exc}"}
    if isinstance(ftp, (int, float)) and not isinstance(ftp, bool) and ftp > 0:
        return float(ftp), None
    return None, {
        "error": (
            "A threshold-power percentage target needs your running threshold power, "
            "and Garmin did not return it. Pass target_watts_min/target_watts_max instead."
        )
    }


def _step_power_bounds(
    watts_min: float | None,
    watts_max: float | None,
    ftp_pct_min: float | None,
    ftp_pct_max: float | None,
    running_ftp: float | None,
) -> tuple[float | None, float | None]:
    """Convert optional threshold-power percentages into watts bounds."""
    if watts_min is None and watts_max is None and (ftp_pct_min is not None or ftp_pct_max is not None):
        if not running_ftp:
            raise ValueError(
                "A threshold-power percentage target needs your running threshold power. "
                "Pass target_watts_min/target_watts_max instead."
            )
        watts_min = round(running_ftp * float(ftp_pct_min) / 100.0, 1) if ftp_pct_min is not None else None
        watts_max = round(running_ftp * float(ftp_pct_max) / 100.0, 1) if ftp_pct_max is not None else None
    return watts_min, watts_max


def _interval_step(
    step_order: int,
    item: dict[str, Any],
    defaults: dict[str, Any],
    top_watts: tuple[float | None, float | None],
    running_ftp: float | None,
) -> dict[str, Any]:
    """Build one interval ExecutableStepDTO, falling back to top-level targets."""
    has_item_target = any(item.get(k) is not None for k in _ITEM_TARGET_KEYS)
    dist = item.get("distance_km")
    dur_min = item.get("duration_min")
    if has_item_target:
        w_min, w_max = _step_power_bounds(
            item.get("watts_min"), item.get("watts_max"),
            item.get("ftp_pct_min"), item.get("ftp_pct_max"), running_ftp,
        )
        pace_min_v, pace_max_v = item.get("pace_min"), item.get("pace_max")
        hr_min_v, hr_max_v = item.get("hr_min"), item.get("hr_max")
        hr_zone_v, cad_min_v, cad_max_v = (
            item.get("hr_zone"), item.get("cadence_min"), item.get("cadence_max"),
        )
    else:
        w_min, w_max = top_watts
        pace_min_v, pace_max_v = defaults["pace_min"], defaults["pace_max"]
        hr_min_v, hr_max_v = defaults["hr_min"], defaults["hr_max"]
        hr_zone_v, cad_min_v, cad_max_v = defaults["hr_zone"], defaults["cadence_min"], defaults["cadence_max"]
    return _build_step(
        step_order=step_order,
        step_type_key=item.get("step_type", "interval"),
        distance_km=float(dist) if dist is not None else None,
        duration_seconds=float(dur_min) * 60.0 if dur_min is not None else None,
        pace_min=pace_min_v,
        pace_max=pace_max_v,
        hr_min=hr_min_v,
        hr_max=hr_max_v,
        hr_zone=hr_zone_v,
        watts_min=w_min,
        watts_max=w_max,
        cadence_min=cad_min_v,
        cadence_max=cad_max_v,
        description=item.get("description", ""),
    )


def _build_repeat_group(
    step_order: int,
    item: dict[str, Any],
    defaults: dict[str, Any],
    top_watts: tuple[float | None, float | None],
    running_ftp: float | None,
) -> dict[str, Any]:
    """Build a Garmin RepeatGroupDTO matching garminconnect.workout.create_repeat_group."""
    iterations = item.get("repeat")
    if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations < 1:
        raise ValueError("Repeat group 'repeat' must be a positive integer.")
    raw_steps = item.get("steps")
    if (
        not isinstance(raw_steps, list)
        or not raw_steps
        or not all(isinstance(c, dict) for c in raw_steps)
    ):
        raise ValueError("Repeat group 'steps' must be a non-empty list of step dicts.")
    if any("repeat" in c for c in raw_steps):
        raise ValueError("Nested repeat groups are not supported; flatten inner repeats.")
    children = [
        _interval_step(idx, child, defaults, top_watts, running_ftp)
        for idx, child in enumerate(raw_steps, start=1)
    ]
    return {
        "type": "RepeatGroupDTO",
        "stepOrder": step_order,
        "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6},
        "numberOfIterations": iterations,
        "workoutSteps": children,
        "endCondition": {
            "conditionTypeId": 7,
            "conditionTypeKey": "iterations",
            "displayOrder": 7,
            "displayable": False,
        },
        "endConditionValue": float(iterations),
        "smartRepeat": False,
    }


def _build_running_steps(
    *,
    steady_km: float | None = None,
    steady_min: float | None = None,
    pace_min: str | None = None,
    pace_max: str | None = None,
    hr_min: int | None = None,
    hr_max: int | None = None,
    hr_zone: int | None = None,
    warmup_km: float | None = None,
    warmup_min: float | None = None,
    warmup_pace_min: str | None = None,
    warmup_pace_max: str | None = None,
    warmup_hr_min: int | None = None,
    warmup_hr_max: int | None = None,
    warmup_hr_zone: int | None = None,
    intervals: list[dict[str, Any]] | None = None,
    cooldown_km: float | None = None,
    cooldown_min: float | None = None,
    cooldown_pace_min: str | None = None,
    cooldown_pace_max: str | None = None,
    cooldown_hr_min: int | None = None,
    cooldown_hr_max: int | None = None,
    cooldown_hr_zone: int | None = None,
    target_watts_min: float | None = None,
    target_watts_max: float | None = None,
    target_ftp_pct_min: float | None = None,
    target_ftp_pct_max: float | None = None,
    cadence_min: float | None = None,
    cadence_max: float | None = None,
    running_ftp: float | None = None,
) -> list[dict[str, Any]]:
    """Build running step/repeat-group DTOs (warmup, intervals/steady, cooldown).

    Validates pair constraints before building any step and raises ValueError on
    invalid repeat groups so callers can refuse before uploading to Garmin.
    `intervals` accepts plain step dicts or {"repeat": N, "steps": [...]} blocks.
    """
    specs = _interval_specs(intervals)
    pace_pairs = [
        (pace_min, pace_max),
        (warmup_pace_min, warmup_pace_max),
        (cooldown_pace_min, cooldown_pace_max),
    ] + [(s.get("pace_min"), s.get("pace_max")) for s in specs]
    if any((low is None) != (high is None) for low, high in pace_pairs):
        raise ValueError("Pace targets need both pace_min and pace_max (or neither).")
    cadence_pairs = [(cadence_min, cadence_max)] + [
        (s.get("cadence_min"), s.get("cadence_max")) for s in specs
    ]
    if any((low is None) != (high is None) for low, high in cadence_pairs):
        raise ValueError("Cadence targets need both cadence_min and cadence_max (or neither).")

    top_w_min, top_w_max = _step_power_bounds(
        target_watts_min, target_watts_max, target_ftp_pct_min, target_ftp_pct_max, running_ftp
    )
    target_defaults = {
        "pace_min": pace_min,
        "pace_max": pace_max,
        "hr_min": hr_min,
        "hr_max": hr_max,
        "hr_zone": hr_zone,
        "cadence_min": cadence_min,
        "cadence_max": cadence_max,
    }
    top_watts = (top_w_min, top_w_max)

    steps: list[dict[str, Any]] = []
    order = 1

    if (warmup_km is not None and warmup_km > 0) or (warmup_min is not None and warmup_min > 0):
        steps.append(
            _build_step(
                step_order=order,
                step_type_key="warmup",
                distance_km=warmup_km,
                duration_seconds=float(warmup_min) * 60.0 if warmup_min is not None else None,
                pace_min=warmup_pace_min,
                pace_max=warmup_pace_max,
                hr_min=warmup_hr_min,
                hr_max=warmup_hr_max,
                hr_zone=warmup_hr_zone,
                description="慢跑热身",
            )
        )
        order += 1

    if intervals and isinstance(intervals, list):
        for item in intervals:
            if not isinstance(item, dict):
                continue
            if "repeat" in item:
                steps.append(_build_repeat_group(order, item, target_defaults, top_watts, running_ftp))
            else:
                steps.append(_interval_step(order, item, target_defaults, top_watts, running_ftp))
            order += 1
    elif (steady_km is not None and steady_km > 0) or (steady_min is not None and steady_min > 0):
        steps.append(
            _build_step(
                step_order=order,
                step_type_key="interval",
                distance_km=steady_km,
                duration_seconds=float(steady_min) * 60.0 if steady_min is not None else None,
                pace_min=pace_min,
                pace_max=pace_max,
                hr_min=hr_min,
                hr_max=hr_max,
                hr_zone=hr_zone,
                watts_min=top_w_min,
                watts_max=top_w_max,
                cadence_min=cadence_min,
                cadence_max=cadence_max,
                description="匀速跑步",
            )
        )
        order += 1

    if (cooldown_km is not None and cooldown_km > 0) or (cooldown_min is not None and cooldown_min > 0):
        steps.append(
            _build_step(
                step_order=order,
                step_type_key="cooldown",
                distance_km=cooldown_km,
                duration_seconds=float(cooldown_min) * 60.0 if cooldown_min is not None else None,
                pace_min=cooldown_pace_min,
                pace_max=cooldown_pace_max,
                hr_min=cooldown_hr_min,
                hr_max=cooldown_hr_max,
                hr_zone=cooldown_hr_zone,
                description="慢跑冷身",
            )
        )
        order += 1

    return steps


def _step_params_requested(**params: Any) -> bool:
    return any(value is not None for value in params.values())


def _replace_day(
    client: Any, day: str
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Unschedule every entry on `day` for `replace=True`, without deleting templates.

    Nothing is unscheduled until every row on the day has a usable
    `schedule_id`. On a mid-way unschedule failure the already-removed entries
    are reported in `replaced` so the caller sees the partial calendar change.
    """
    try:
        rows = client.get_scheduled_workouts_by_period(day, day)
    except Exception as exc:
        return [], {
            "error": f"Failed to read existing workouts on {day} before replacing: {exc}",
            "date": day,
            "replaced": [],
        }

    items: list[dict[str, Any]] = []
    for row in as_list(rows):
        if not isinstance(row, dict):
            continue
        fields = schedule_row_fields(row)
        items.append(
            {
                "schedule_id": fields["schedule_id"],
                "workout_id": fields["workout_id"],
                "name": fields["name"],
                "sport": fields["sport"],
            }
        )

    missing = [item for item in items if item["schedule_id"] is None]
    if missing:
        return [], {
            "error": f"Cannot replace workouts on {day}: an existing entry has no schedule_id.",
            "date": day,
            "replaced": [],
            "entries_without_schedule_id": missing,
            "hint": "Unschedule those entries manually after re-reading with garmin_scheduled_workouts.",
        }

    done: list[dict[str, Any]] = []
    for item in items:
        sid = item["schedule_id"]
        try:
            client.unschedule_workout(sid)
        except Exception as exc:
            return [], {
                "error": f"Failed to unschedule workout {sid} on {day}: {exc}",
                "date": day,
                "replaced": done,
                "failed_to_unschedule": item,
                "hint": (
                    "Only unscheduling failed partway; templates were not deleted. "
                    "Re-read with garmin_scheduled_workouts to see what is left, "
                    "then retry with replace=true."
                ),
            }
        done.append(item)
    return done, None


def schedule_running_workout(
    name: str,
    date: str,
    description: str = "",
    steady_km: float | None = None,
    steady_min: float | None = None,
    pace_min: str | None = None,
    pace_max: str | None = None,
    hr_min: int | None = None,
    hr_max: int | None = None,
    hr_zone: int | None = None,
    warmup_km: float | None = None,
    warmup_min: float | None = None,
    warmup_pace_min: str | None = None,
    warmup_pace_max: str | None = None,
    warmup_hr_min: int | None = None,
    warmup_hr_max: int | None = None,
    warmup_hr_zone: int | None = None,
    intervals: list[dict[str, Any]] | None = None,
    cooldown_km: float | None = None,
    cooldown_min: float | None = None,
    cooldown_pace_min: str | None = None,
    cooldown_pace_max: str | None = None,
    cooldown_hr_min: int | None = None,
    cooldown_hr_max: int | None = None,
    cooldown_hr_zone: int | None = None,
    target_watts_min: float | None = None,
    target_watts_max: float | None = None,
    target_ftp_pct_min: float | None = None,
    target_ftp_pct_max: float | None = None,
    cadence_min: float | None = None,
    cadence_max: float | None = None,
    workout_id: int | None = None,
    replace: bool = False,
) -> dict[str, Any]:
    """Create a structured running workout and schedule it to Garmin Connect calendar.

    Supports distance (`steady_km`/`warmup_km`/`cooldown_km`) or time (`steady_min`/`warmup_min`/`cooldown_min`),
    and pace targets (`pace_min`/`pace_max`) or heart rate targets (`hr_min`/`hr_max` bpm, or `hr_zone` 1..5).
    When only `hr_max` is provided, `hr_min` defaults to min(60, hr_max) to avoid false low-HR alerts.

    Args:
        name: Workout name (e.g. 'W1D2-E有氧跑10K').
        date: Schedule date in YYYY-MM-DD format.
        description: Description of the workout.
        steady_km: Distance in km for a simple steady run (e.g. 10.0).
        steady_min: Duration in minutes for a time-based steady run (e.g. 30.0).
        pace_min: Faster pace bound (e.g. '5:20').
        pace_max: Slower pace bound (e.g. '5:35').
        hr_min: Lower heart rate bound in bpm (optional).
        hr_max: Upper heart rate bound in bpm (optional).
        hr_zone: Garmin heart rate zone number 1..5 (optional, used if hr_min/hr_max not given).
        warmup_km: Warmup distance in km (optional).
        warmup_min: Warmup duration in minutes (optional).
        warmup_pace_min: Warmup faster pace bound (optional).
        warmup_pace_max: Warmup slower pace bound (optional).
        warmup_hr_min: Warmup lower HR bound in bpm (optional).
        warmup_hr_max: Warmup upper HR bound in bpm (optional).
        warmup_hr_zone: Warmup HR zone 1..5 (optional).
        intervals: List of interval dicts ({'distance_km': 6.0, 'pace_min': '4:28', 'pace_max': '4:32'})
                   or repeat blocks {'repeat': 8, 'steps': [...]} (one level, no nested repeats).
                   Per-item target keys: pace_min/pace_max, hr_min/hr_max/hr_zone,
                   watts_min/watts_max, ftp_pct_min/ftp_pct_max, cadence_min/cadence_max.
        cooldown_km: Cooldown distance in km (optional).
        cooldown_min: Cooldown duration in minutes (optional).
        cooldown_pace_min: Cooldown faster pace bound (optional).
        cooldown_pace_max: Cooldown slower pace bound (optional).
        cooldown_hr_min: Cooldown lower HR bound in bpm (optional).
        cooldown_hr_max: Cooldown slower pace bound (optional).
        cooldown_hr_zone: Cooldown HR zone 1..5 (optional).
        workout_id: Reuse an already-uploaded template id instead of uploading a new one.
        target_watts_min / target_watts_max: Running power target in watts for the steady run
                 (and inherited by intervals without their own target). A single bound uses a ±5% band.
        target_ftp_pct_min / target_ftp_pct_max: Percent of running threshold power (from
                 get_power_zones_for_sport("running")) converted to watts before upload.
        cadence_min / cadence_max: Cadence target in steps/min (pass both together).
        replace: When False (default), an occupied day only reports existing entries in `conflicts`
                 and still schedules alongside them. When True, unschedule every workout already on
                 `date` first (removes from calendar, does NOT delete templates from the library) and
                 report them in `replaced`; aborts before uploading if the day cannot be read or an
                 existing entry cannot be unscheduled.
    """
    if not date or not _event_day(date):
        return {"error": "Invalid date format, expected YYYY-MM-DD"}
    day_str = date[:10]
    client = get_client()

    steps: list[dict[str, Any]] | None = None
    if workout_id is None:
        if not name or not str(name).strip():
            return {"error": "Workout name must not be blank"}
        running_ftp, ftp_error = _resolve_running_ftp(
            client, target_ftp_pct_min, target_ftp_pct_max, intervals
        )
        if ftp_error is not None:
            return ftp_error
        try:
            steps = _build_running_steps(
                steady_km=steady_km,
                steady_min=steady_min,
                pace_min=pace_min,
                pace_max=pace_max,
                hr_min=hr_min,
                hr_max=hr_max,
                hr_zone=hr_zone,
                warmup_km=warmup_km,
                warmup_min=warmup_min,
                warmup_pace_min=warmup_pace_min,
                warmup_pace_max=warmup_pace_max,
                warmup_hr_min=warmup_hr_min,
                warmup_hr_max=warmup_hr_max,
                warmup_hr_zone=warmup_hr_zone,
                intervals=intervals,
                cooldown_km=cooldown_km,
                cooldown_min=cooldown_min,
                cooldown_pace_min=cooldown_pace_min,
                cooldown_pace_max=cooldown_pace_max,
                cooldown_hr_min=cooldown_hr_min,
                cooldown_hr_max=cooldown_hr_max,
                cooldown_hr_zone=cooldown_hr_zone,
                target_watts_min=target_watts_min,
                target_watts_max=target_watts_max,
                target_ftp_pct_min=target_ftp_pct_min,
                target_ftp_pct_max=target_ftp_pct_max,
                cadence_min=cadence_min,
                cadence_max=cadence_max,
                running_ftp=running_ftp,
            )
        except ValueError as exc:
            return {"error": str(exc)}
        if not steps:
            return {"error": "Workout must contain at least one step (specify steady_km, steady_min, intervals, or warmup/cooldown)"}

    replaced: list[dict[str, Any]] | None = None
    if replace:
        replaced, replace_error = _replace_day(client, day_str)
        if replace_error is not None:
            return replace_error

    extra = {"replaced": replaced} if replaced is not None else {}

    if workout_id is not None:
        # A previous run uploaded the template but failed to schedule it.
        return {**_schedule_existing(client, int(workout_id), day_str, name), **extra}

    assert steps is not None
    workout_payload: dict[str, Any] = {
        "workoutName": str(name).strip(),
        "description": str(description or "").strip(),
        "sportType": {"sportTypeId": 1, "sportTypeKey": "running"},
        "workoutSegments": [
            {
                "segmentOrder": 1,
                "sportType": {"sportTypeId": 1, "sportTypeKey": "running"},
                "workoutSteps": steps,
            }
        ],
    }

    try:
        result = _publish_workout(client, workout_payload, name, day_str, len(steps))
    except Exception as e:
        result = {"error": f"Failed to schedule workout: {e}"}
    return {**result, **extra}


def _segment_step_count(segments: Any) -> int:
    return sum(len(as_list(as_dict(seg).get("workoutSteps"))) for seg in as_list(segments))


def update_workout(
    workout_id: int | str,
    name: str | None = None,
    description: str | None = None,
    steady_km: float | None = None,
    steady_min: float | None = None,
    pace_min: str | None = None,
    pace_max: str | None = None,
    hr_min: int | None = None,
    hr_max: int | None = None,
    hr_zone: int | None = None,
    warmup_km: float | None = None,
    warmup_min: float | None = None,
    warmup_pace_min: str | None = None,
    warmup_pace_max: str | None = None,
    warmup_hr_min: int | None = None,
    warmup_hr_max: int | None = None,
    warmup_hr_zone: int | None = None,
    intervals: list[dict[str, Any]] | None = None,
    cooldown_km: float | None = None,
    cooldown_min: float | None = None,
    cooldown_pace_min: str | None = None,
    cooldown_pace_max: str | None = None,
    cooldown_hr_min: int | None = None,
    cooldown_hr_max: int | None = None,
    cooldown_hr_zone: int | None = None,
    target_watts_min: float | None = None,
    target_watts_max: float | None = None,
    target_ftp_pct_min: float | None = None,
    target_ftp_pct_max: float | None = None,
    cadence_min: float | None = None,
    cadence_max: float | None = None,
) -> dict[str, Any]:
    """Edit an existing workout template in place, keeping its workout_id and schedule.

    Unlike delete-and-reschedule, this calls Garmin's PUT update on the template:
    the `workout_id` stays the same and every calendar entry already pointing at
    it (and its `schedule_id`) stays attached. Changing step parameters rebuilds
    the workout as a running workout with the same step/pace/HR options as
    `garmin_schedule_running_workout`.

    Pass `name` and/or `description` without any step parameters to rename or
    edit the notes while keeping the existing steps and sport untouched. Pass
    `description=""` to clear the description. The result is read back from
    Garmin: `verified` is true only when the stored name, description and step
    count match what was sent.

    Args:
        workout_id: Template id (`workout_id` from schedule/plan tools, not `schedule_id`).
            Numeric strings (including JSON-quoted ones) are accepted.
        name: New workout name (optional, keeps existing when omitted).
        description: New description (optional; "" clears it, omitted keeps existing).
        steady_km: Main run distance in km.
        steady_min: Main run duration in minutes.
        pace_min: Faster pace bound ('MM:SS' per km); pass with pace_max.
        pace_max: Slower pace bound ('MM:SS' per km).
        hr_min: Lower heart-rate target in bpm.
        hr_max: Upper heart-rate target in bpm.
        hr_zone: Garmin heart-rate zone 1..5.
        warmup_km: Warmup distance in km.
        warmup_min: Warmup duration in minutes.
        warmup_pace_min: Warmup faster pace bound.
        warmup_pace_max: Warmup slower pace bound.
        warmup_hr_min: Warmup lower HR bound in bpm.
        warmup_hr_max: Warmup upper HR bound in bpm.
        warmup_hr_zone: Warmup HR zone 1..5.
        intervals: Optional interval or {'repeat': N, 'steps': [...]} dicts (same keys as garmin_schedule_running_workout).
        target_watts_min / target_watts_max: Running power target in watts (±5% band if only one bound).
        target_ftp_pct_min / target_ftp_pct_max: Percent of running threshold power.
        cadence_min / cadence_max: Cadence target in spm (pass both together).
        cooldown_km: Cooldown distance in km.
        cooldown_min: Cooldown duration in minutes.
        cooldown_pace_min: Cooldown faster pace bound.
        cooldown_pace_max: Cooldown slower pace bound.
        cooldown_hr_min: Cooldown lower HR bound in bpm.
        cooldown_hr_max: Cooldown upper HR bound in bpm.
        cooldown_hr_zone: Cooldown HR zone 1..5.
    """
    wid, id_err = _parse_positive_id(workout_id, "workout_id")
    if id_err or wid is None:
        return {"error": id_err}

    steps_requested = _step_params_requested(
        steady_km=steady_km,
        steady_min=steady_min,
        pace_min=pace_min,
        pace_max=pace_max,
        hr_min=hr_min,
        hr_max=hr_max,
        hr_zone=hr_zone,
        warmup_km=warmup_km,
        warmup_min=warmup_min,
        warmup_pace_min=warmup_pace_min,
        warmup_pace_max=warmup_pace_max,
        warmup_hr_min=warmup_hr_min,
        warmup_hr_max=warmup_hr_max,
        warmup_hr_zone=warmup_hr_zone,
        intervals=intervals,
        cooldown_km=cooldown_km,
        cooldown_min=cooldown_min,
        cooldown_pace_min=cooldown_pace_min,
        cooldown_pace_max=cooldown_pace_max,
        cooldown_hr_min=cooldown_hr_min,
        cooldown_hr_max=cooldown_hr_max,
        cooldown_hr_zone=cooldown_hr_zone,
        target_watts_min=target_watts_min,
        target_watts_max=target_watts_max,
        target_ftp_pct_min=target_ftp_pct_min,
        target_ftp_pct_max=target_ftp_pct_max,
        cadence_min=cadence_min,
        cadence_max=cadence_max,
    )
    if name is None and description is None and not steps_requested:
        return {"error": "Nothing to update: pass name, description, or step parameters."}
    if name is not None and not str(name).strip():
        return {"error": "Workout name must not be blank"}

    client = get_client()
    steps: list[dict[str, Any]] | None = None
    if steps_requested:
        running_ftp, ftp_error = _resolve_running_ftp(
            client, target_ftp_pct_min, target_ftp_pct_max, intervals
        )
        if ftp_error is not None:
            return ftp_error
        try:
            steps = _build_running_steps(
                steady_km=steady_km,
                steady_min=steady_min,
                pace_min=pace_min,
                pace_max=pace_max,
                hr_min=hr_min,
                hr_max=hr_max,
                hr_zone=hr_zone,
                warmup_km=warmup_km,
                warmup_min=warmup_min,
                warmup_pace_min=warmup_pace_min,
                warmup_pace_max=warmup_pace_max,
                warmup_hr_min=warmup_hr_min,
                warmup_hr_max=warmup_hr_max,
                warmup_hr_zone=warmup_hr_zone,
                intervals=intervals,
                cooldown_km=cooldown_km,
                cooldown_min=cooldown_min,
                cooldown_pace_min=cooldown_pace_min,
                cooldown_pace_max=cooldown_pace_max,
                cooldown_hr_min=cooldown_hr_min,
                cooldown_hr_max=cooldown_hr_max,
                cooldown_hr_zone=cooldown_hr_zone,
                target_watts_min=target_watts_min,
                target_watts_max=target_watts_max,
                target_ftp_pct_min=target_ftp_pct_min,
                target_ftp_pct_max=target_ftp_pct_max,
                cadence_min=cadence_min,
                cadence_max=cadence_max,
                running_ftp=running_ftp,
            )
        except ValueError as exc:
            return {"error": str(exc)}
        if not steps:
            return {"error": "Workout must contain at least one step (specify steady_km, steady_min, intervals, or warmup/cooldown)"}

    try:
        existing = as_dict(client.get_workout_by_id(wid))
    except Exception as e:
        return {
            "error": f"Failed to read workout {wid} before updating: {e}",
            "workout_id": wid,
            "hint": "workout_id is the template id, not schedule_id; find it with garmin_scheduled_workouts or garmin_training_plan.",
        }

    resolved_name = str(name).strip() if name is not None else str(existing.get("workoutName") or "")
    resolved_desc = str(description) if description is not None else str(existing.get("description") or "")

    if steps is not None:
        sport_type: dict[str, Any] = {"sportTypeId": 1, "sportTypeKey": "running"}
        segments: list[dict[str, Any]] = [
            {
                "segmentOrder": 1,
                "sportType": dict(sport_type),
                "workoutSteps": steps,
            }
        ]
        expected_steps = len(steps)
    else:
        raw_sport = existing.get("sportType")
        sport_type = dict(raw_sport) if isinstance(raw_sport, dict) else {"sportTypeId": 1, "sportTypeKey": "running"}
        segments = [seg for seg in as_list(existing.get("workoutSegments")) if isinstance(seg, dict)]
        expected_steps = _segment_step_count(segments)

    payload = {
        "workoutId": wid,
        "workoutName": resolved_name,
        "description": resolved_desc,
        "sportType": sport_type,
        "workoutSegments": segments,
    }
    updated = [field for field, value in (("name", name), ("description", description)) if value is not None]
    if steps_requested:
        updated.append("steps")

    try:
        client.update_workout(wid, payload)
    except Exception as e:
        return {"error": f"Failed to update workout {wid}: {e}", "workout_id": wid}

    result: dict[str, Any] = {
        "ok": True,
        "workout_id": wid,
        "name": resolved_name,
        "steps_count": expected_steps,
        "updated": updated,
        "verified": False,
    }
    try:
        stored = as_dict(client.get_workout_by_id(wid))
    except Exception as e:
        result["warning"] = f"Update was sent, but read-back failed: {e}"
        return result

    stored_name = str(stored.get("workoutName") or "")
    stored_desc = str(stored.get("description") or "")
    stored_steps = _segment_step_count(stored.get("workoutSegments"))
    if stored_name == resolved_name and stored_desc == resolved_desc and stored_steps == expected_steps:
        result["verified"] = True
    else:
        result["warning"] = "Update was sent, but read-back values differ from what was sent."
        result["stored"] = {
            "name": stored_name,
            "description": stored_desc,
            "steps_count": stored_steps,
        }
    return result



def _schedule_existing(client: Any, workout_id: int, day: str, name: str) -> dict[str, Any]:
    """Schedule a template that is already on Garmin, without uploading another.

    A failed schedule leaves the template behind; without this path, retrying
    uploads a second copy and orphans the first.
    """
    try:
        resp = client.schedule_workout(workout_id, day)
    except Exception as exc:
        return {"error": f"Failed to schedule workout: {exc}", "workout_id": workout_id, "uploaded": True}
    return {
        "ok": True,
        "workout_id": workout_id,
        "schedule_id": resp.get("workoutScheduleId") if isinstance(resp, dict) else None,
        "name": name,
        "date": day,
        "reused_template": True,
    }


def delete_workout(
    workout_id: int | str | None = None,
    schedule_id: int | str | None = None,
) -> dict[str, Any]:
    """Unschedule and/or delete a workout from Garmin Connect.

    Provide `schedule_id` to remove a workout from the calendar, `workout_id` to
    delete the workout template from the library, or both.

    Args:
        workout_id: Workout template ID (from garmin_training_plan or schedule response).
        schedule_id: The `workoutScheduleId` returned by
            garmin_schedule_running_workout / garmin_schedule_cycling_workout.
            This is not the calendar entry id that garmin_training_plan reports
            as `calendar_item_id`; Garmin answers 404 for that one. An id read
            back earlier can also be rejected after Garmin reindexes, in which
            case re-read with garmin_scheduled_workouts and retry.
    """
    wid: int | None = None
    sid: int | None = None
    if workout_id is not None:
        wid, err = _parse_positive_id(workout_id, "workout_id")
        if err:
            return {"error": err}
    if schedule_id is not None:
        sid, err = _parse_positive_id(schedule_id, "schedule_id")
        if err:
            return {"error": err}
    if wid is None and sid is None:
        return {"error": "Provide at least one of workout_id or schedule_id"}

    client = get_client()
    done: list[str] = []
    try:
        if sid is not None:
            client.unschedule_workout(sid)
            done.append("unscheduled")
        if wid is not None:
            client.delete_workout(wid)
            done.append("deleted")
    except Exception as e:
        return {
            "error": f"Failed to delete workout: {e}",
            "completed": done,
            "attempted": {"workout_id": wid, "schedule_id": sid},
            "hint": "A 404 here usually means the schedule id is stale or not yet "
            "indexed: re-read with garmin_scheduled_workouts and retry, and use "
            "the workoutScheduleId from a schedule response rather than a "
            "calendar entry id.",
        }
    return {
        "ok": True,
        "workout_id": wid,
        "schedule_id": sid,
        "unscheduled": sid is not None,
        "deleted": wid is not None,
    }

def _build_cycling_step(
    step_order: int,
    step_type_key: str,
    duration_seconds: float | None = None,
    distance_km: float | None = None,
    target_watts_min: float | None = None,
    target_watts_max: float | None = None,
    description: str = "",
) -> dict[str, Any]:
    """Build a single ExecutableStepDTO for cycling workout with power targets."""
    step_type_ids = {
        "warmup": (1, "warmup", 1),
        "cooldown": (2, "cooldown", 2),
        "interval": (3, "interval", 3),
        "recovery": (4, "recovery", 4),
    }
    type_id, type_key, display_order = step_type_ids.get(step_type_key, (3, "interval", 3))

    step: dict[str, Any] = {
        "type": "ExecutableStepDTO",
        "stepOrder": step_order,
        "stepType": {
            "stepTypeId": type_id,
            "stepTypeKey": type_key,
            "displayOrder": display_order,
        },
        "description": description or "",
    }

    if duration_seconds is not None and duration_seconds > 0:
        step["endCondition"] = {
            "conditionTypeId": 2,
            "conditionTypeKey": "time",
            "displayOrder": 2,
            "displayable": True,
        }
        step["endConditionValue"] = round(float(duration_seconds), 1)
    elif distance_km is not None and distance_km > 0:
        step["endCondition"] = {
            "conditionTypeId": 1,
            "conditionTypeKey": "distance",
            "displayOrder": 1,
            "displayable": True,
        }
        step["endConditionValue"] = round(float(distance_km) * 1000.0, 1)
    else:
        step["endCondition"] = {
            "conditionTypeId": 3,
            "conditionTypeKey": "lap.button",
            "displayOrder": 3,
            "displayable": True,
        }
        step["endConditionValue"] = 1.0

    if target_watts_min is not None and target_watts_max is not None:
        w_low = min(target_watts_min, target_watts_max)
        w_high = max(target_watts_min, target_watts_max)
        step["targetType"] = {
            "workoutTargetTypeId": 2,
            "workoutTargetTypeKey": "power.zone",
            "displayOrder": 2,
        }
        step["targetValueOne"] = float(w_low)
        step["targetValueTwo"] = float(w_high)
    elif target_watts_min is not None:
        step["targetType"] = {
            "workoutTargetTypeId": 2,
            "workoutTargetTypeKey": "power.zone",
            "displayOrder": 2,
        }
        step["targetValueOne"] = round(float(target_watts_min) * 0.95, 1)
        step["targetValueTwo"] = round(float(target_watts_min) * 1.05, 1)
    else:
        step["targetType"] = {
            "workoutTargetTypeId": 1,
            "workoutTargetTypeKey": "no.target",
            "displayOrder": 1,
        }

    return step


def schedule_cycling_workout(
    name: str,
    date: str,
    description: str = "",
    steady_min: float | None = None,
    target_watts_min: float | None = None,
    target_watts_max: float | None = None,
    target_ftp_pct_min: float | None = None,
    target_ftp_pct_max: float | None = None,
    warmup_min: float | None = None,
    warmup_watts: float | None = None,
    intervals: list[dict[str, Any]] | None = None,
    cooldown_min: float | None = None,
    workout_id: int | None = None,
) -> dict[str, Any]:
    """Create a structured cycling workout with power/FTP targets and schedule it to Garmin Connect calendar.

    Args:
        name: Workout name (e.g. 'FTP 75% 有氧骑行').
        date: Schedule date in YYYY-MM-DD format.
        description: Description of the workout.
        steady_min: Duration in minutes for a steady state ride (e.g. 45.0).
        target_watts_min: Lower power target in watts (e.g. 140.0).
        target_watts_max: Upper power target in watts (e.g. 155.0).
        target_ftp_pct_min: Lower power target as % of FTP (e.g. 70 for 70% FTP).
        target_ftp_pct_max: Upper power target as % of FTP (e.g. 80 for 80% FTP).
        warmup_min: Warmup duration in minutes (optional).
        warmup_watts: Warmup target watts (optional).
        intervals: List of interval dicts, each with keys like:
                   {'duration_min': 5.0, 'watts_min': 180, 'watts_max': 200, 'description': 'Z4 Interval'}
                   or {'ftp_pct_min': 100, 'ftp_pct_max': 105, ...}.
        cooldown_min: Cooldown duration in minutes (optional).
    """
    if workout_id is not None:
        return _schedule_existing(get_client(), int(workout_id), date[:10], name)
    if not name or not str(name).strip():
        return {"error": "Workout name must not be blank"}
    if not date or not _event_day(date):
        return {"error": "Invalid date format, expected YYYY-MM-DD"}

    client = get_client()

    # Resolve FTP if percentage specified
    ftp_val: float | None = None
    has_ftp_request = (
        target_ftp_pct_min is not None
        or target_ftp_pct_max is not None
        or (isinstance(intervals, list) and any(isinstance(it, dict) and (it.get("ftp_pct_min") is not None or it.get("ftp_pct_max") is not None) for it in intervals))
    )
    if has_ftp_request:
        with suppress(Exception):
            ftp_resp = client.get_cycling_ftp()
            if isinstance(ftp_resp, dict) and ftp_resp.get("functionalThresholdPower"):
                ftp_val = float(ftp_resp["functionalThresholdPower"])
        if ftp_val and ftp_val > 0:
            if target_ftp_pct_min is not None and target_watts_min is None:
                target_watts_min = round(ftp_val * (float(target_ftp_pct_min) / 100.0), 1)
            if target_ftp_pct_max is not None and target_watts_max is None:
                target_watts_max = round(ftp_val * (float(target_ftp_pct_max) / 100.0), 1)
        else:
            # Only an unresolvable percentage is an error: a caller who already
            # gave explicit watts for every percentage asked for needs no FTP.
            unresolved = (target_ftp_pct_min is not None and target_watts_min is None) or (
                target_ftp_pct_max is not None and target_watts_max is None
            )
            unresolved = unresolved or any(
                isinstance(item, dict)
                and (
                    (item.get("ftp_pct_min") is not None and item.get("watts_min") is None)
                    or (item.get("ftp_pct_max") is not None and item.get("watts_max") is None)
                )
                for item in intervals or []
            )
            if unresolved:
                return {
                    "error": "An FTP-percentage target needs your FTP, and Garmin did not return one. Set FTP on Garmin Connect, or pass target_watts_min/max."
                }

    steps: list[dict[str, Any]] = []
    order = 1

    # 1. Warmup
    if warmup_min is not None and warmup_min > 0:
        steps.append(
            _build_cycling_step(
                step_order=order,
                step_type_key="warmup",
                duration_seconds=float(warmup_min) * 60.0,
                target_watts_min=warmup_watts,
                target_watts_max=warmup_watts,
                description="热身骑行",
            )
        )
        order += 1

    # 2. Intervals or Steady ride
    if intervals and isinstance(intervals, list):
        for item in intervals:
            if not isinstance(item, dict):
                continue
            dur_min = item.get("duration_min")
            dur_sec = float(dur_min) * 60.0 if dur_min is not None else None
            dist_km = item.get("distance_km")

            w_min = item.get("watts_min") or target_watts_min
            w_max = item.get("watts_max") or target_watts_max

            if ftp_val and ftp_val > 0:
                if item.get("ftp_pct_min") is not None and item.get("watts_min") is None:
                    w_min = round(ftp_val * (float(item["ftp_pct_min"]) / 100.0), 1)
                if item.get("ftp_pct_max") is not None and item.get("watts_max") is None:
                    w_max = round(ftp_val * (float(item["ftp_pct_max"]) / 100.0), 1)

            desc = item.get("description", "")
            step_type = item.get("step_type", "interval")
            steps.append(
                _build_cycling_step(
                    step_order=order,
                    step_type_key=step_type,
                    duration_seconds=dur_sec,
                    distance_km=float(dist_km) if dist_km is not None else None,
                    target_watts_min=w_min,
                    target_watts_max=w_max,
                    description=desc,
                )
            )
            order += 1
    elif steady_min is not None and steady_min > 0:
        steps.append(
            _build_cycling_step(
                step_order=order,
                step_type_key="interval",
                duration_seconds=float(steady_min) * 60.0,
                target_watts_min=target_watts_min,
                target_watts_max=target_watts_max,
                description="巡航骑行",
            )
        )
        order += 1

    # 3. Cooldown
    if cooldown_min is not None and cooldown_min > 0:
        steps.append(
            _build_cycling_step(
                step_order=order,
                step_type_key="cooldown",
                duration_seconds=float(cooldown_min) * 60.0,
                description="放松骑行",
            )
        )
        order += 1

    if not steps:
        return {"error": "Cycling workout must contain at least one step (specify steady_min, intervals, or warmup/cooldown)"}

    workout_payload: dict[str, Any] = {
        "workoutName": str(name).strip(),
        "description": str(description or "").strip(),
        "sportType": {"sportTypeId": 2, "sportTypeKey": "cycling"},
        "workoutSegments": [
            {
                "segmentOrder": 1,
                "sportType": {"sportTypeId": 2, "sportTypeKey": "cycling"},
                "workoutSteps": steps,
            }
        ],
    }

    try:
        return _publish_workout(client, workout_payload, name, date[:10], len(steps))
    except Exception as e:
        return {"error": f"Failed to schedule cycling workout: {e}"}


def reschedule_workout(
    schedule_id: int | str,
    date: str,
    replace: bool = False,
) -> dict[str, Any]:
    """Move an already-scheduled workout to another date, keeping its schedule_id.

    Unlike unschedule + schedule (or `replace=true` on the schedule tool), the
    calendar schedule row itself is updated via Garmin's PUT, so `schedule_id`
    and the linked template stay the same. Defaults to reporting any sessions
    already on the target date in `conflicts` and moving alongside them; with
    `replace=True`, target-day conflicts are unscheduled first (templates are
    not deleted) and listed in `replaced`. Reads back both the new and old date
    to set `verified`.

    Args:
        schedule_id: The `workoutScheduleId` of the scheduled entry to move
            (from garmin_scheduled_workouts / schedule responses, not workout_id).
        date: New calendar date in YYYY-MM-DD format.
        replace: Unschedule existing workouts already on the target date first.
    """
    sid, err = _parse_positive_id(schedule_id, "schedule_id")
    if err or sid is None:
        return {"error": err}
    if not date or not _event_day(date):
        return {"error": "Invalid date format, expected YYYY-MM-DD"}
    day = date[:10]

    client = get_client()
    try:
        current = as_dict(client.get_scheduled_workout_by_id(sid))
    except Exception as e:
        return {
            "error": f"Failed to read scheduled workout {sid}: {e}",
            "schedule_id": sid,
            "hint": "schedule_id is workoutScheduleId; find it with garmin_scheduled_workouts.",
        }

    old_day = str(current.get("calendarDate") or "")[:10]
    wid = as_dict(current.get("workout")).get("workoutId")
    if old_day == day:
        return {
            "ok": True,
            "schedule_id": sid,
            "workout_id": wid,
            "from_date": old_day,
            "date": day,
            "verified": True,
            "unchanged": True,
        }

    raw_conflicts = _conflicts_on(client, day, skip_workout_id=None)
    if raw_conflicts is None:
        return {
            "error": f"Could not read existing workouts on target date {day} before moving.",
            "schedule_id": sid,
            "date": day,
            "replaced": [],
        }
    conflicts = [c for c in raw_conflicts if c.get("schedule_id") != sid]

    replaced: list[dict[str, Any]] = []
    if replace and conflicts:
        missing = [c for c in conflicts if c.get("schedule_id") is None]
        if missing:
            return {
                "error": f"Cannot replace workouts on {day}: an entry has no schedule_id.",
                "schedule_id": sid,
                "date": day,
                "replaced": [],
            }
        for item in conflicts:
            try:
                client.unschedule_workout(item["schedule_id"])
            except Exception as e:
                return {
                    "error": f"Failed to unschedule workout {item['schedule_id']} on {day}: {e}",
                    "schedule_id": sid,
                    "date": day,
                    "replaced": replaced,
                    "hint": "Target-day cleanup failed partway; the workout has NOT been moved. Re-read with garmin_scheduled_workouts.",
                }
            replaced.append(item)

    try:
        client.reschedule_workout(sid, day)
    except Exception as e:
        return {
            "error": f"Failed to move schedule {sid} to {day}: {e}",
            "schedule_id": sid,
            "date": day,
            "replaced": replaced,
        }

    result: dict[str, Any] = {
        "ok": True,
        "schedule_id": sid,
        "workout_id": wid,
        "from_date": old_day or None,
        "date": day,
        "verified": False,
    }
    if replace:
        result["replaced"] = replaced

    try:
        new_rows = client.get_scheduled_workouts_by_period(day, day)
        old_rows = client.get_scheduled_workouts_by_period(old_day, old_day) if old_day else []
    except Exception as e:
        result["warning"] = f"Move was sent, but read-back failed: {e}"
        return result

    on_new = any(
        isinstance(r, dict) and schedule_row_fields(r)["schedule_id"] == sid for r in new_rows or []
    )
    on_old = any(
        isinstance(r, dict) and schedule_row_fields(r)["schedule_id"] == sid for r in old_rows or []
    )
    remaining_conflicts: list[dict[str, Any]] = []
    for r in new_rows or []:
        if not isinstance(r, dict):
            continue
        f = schedule_row_fields(r)
        if f["schedule_id"] != sid:
            remaining_conflicts.append(
                {"schedule_id": f["schedule_id"], "workout_id": f["workout_id"], "name": f["name"], "sport": f["sport"]}
            )
    result["conflicts"] = remaining_conflicts
    if on_new and not on_old:
        result["verified"] = True
    else:
        result["warning"] = "Move was sent, but read-back did not find it cleanly on the target date."
    return result
