from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import date, timedelta
from typing import Any

from garmin_mcp_lite.client import get_client
from garmin_mcp_lite.tools._common import (
    account_days_ago,
    account_today,
    activity_local_date,
    as_dict,
    as_list,
    get_first,
    missing_endpoint,
    schedule_row_fields,
)

# The calendar entry id and the workout-schedule id are different ids on Garmin's
# side. `delete_workout` sends the latter to /workout-service/schedule/{id}; the
# former lives in the calendar service and is answered with 404 there. Say so
# instead of handing back an id that looks right and fails.
_SCHEDULE_ID_NOTE = (
    "schedule_id is the workout-schedule id that garmin_delete_workout needs. "
    "Neither the calendar entry nor the schedule service reported one for this "
    "workout, so it is null; use the schedule_id returned by "
    "garmin_schedule_running_workout / garmin_schedule_cycling_workout. "
    "calendar_item_id is the calendar's own entry id and cannot unschedule."
)

_PLAN_ENTRY_FIELDS = (
    "workout_id",
    "schedule_id",
    "calendar_item_id",
    "name",
    "sport",
    "duration_min",
    "description",
    "target",
)


def _is_workout_item(item: dict) -> bool:
    """The calendar also carries notes and goal markers; keep workouts only."""
    item_type = str(item.get("itemType") or "").lower()
    return not item_type or any(
        part in item_type for part in ("workout", "training", "schedule")
    )


def _fill_schedule_ids(client: Any, day: str, workouts: list[dict]) -> None:
    """Attach the ids the schedule service needs when the calendar omits them.

    The monthly calendar leaves `workoutScheduleId` empty on every entry, while
    `garmin_delete_workout` needs exactly that id. One same-call request to the
    schedule service supplies it, matched on `workoutId`.

    Matching is only trusted when it is unambiguous: the same template scheduled
    twice on one day yields two ids for one `workoutId`, and guessing which entry
    owns which would hand back an id that answers 404. Those stay null.
    """
    if not any(workout["schedule_id"] is None for workout in workouts):
        return
    try:
        rows = client.get_scheduled_workouts_by_period(day, day)
    except Exception:  # the calendar entry stays usable without the id
        return

    by_workout_id: dict[Any, set[Any]] = {}
    for row in as_list(rows):
        if not isinstance(row, dict):
            continue
        fields = schedule_row_fields(row)
        if fields["schedule_id"] and fields["workout_id"]:
            by_workout_id.setdefault(fields["workout_id"], set()).add(fields["schedule_id"])

    for workout in workouts:
        candidates = by_workout_id.get(workout["workout_id"], set())
        if workout["schedule_id"] is None and len(candidates) == 1:
            workout["schedule_id"] = next(iter(candidates))


def get_training_plan(date: str | None = None) -> dict:
    """Get every workout scheduled on a specific date.

    The top-level fields describe the first workout of the day; `workouts` holds
    all of them, since a day can carry two sessions.

    `schedule_id` is the id `garmin_delete_workout` accepts. The monthly calendar
    does not carry it, so one extra request to the schedule service fills it in;
    when that fails it is null and `schedule_id_note` says why.

    Args:
        date: Date in YYYY-MM-DD format. Defaults to today.
    """
    client = get_client()
    if not date:
        date = account_today(client)

    # get_scheduled_workouts requires year and month parameters
    year, month = int(date[:4]), int(date[5:7])
    try:
        calendar_resp = client.get_scheduled_workouts(year, month)
    except Exception as e:
        return {
            "date": date,
            "has_workout": False,
            "message": f"Failed to fetch training plan: {e}",
        }

    # The monthly endpoint wraps its rows in `calendarItems`; a bare list is
    # accepted too so the shape of the installed client does not matter.
    items = (
        as_list(calendar_resp.get("calendarItems"))
        if isinstance(calendar_resp, dict)
        else as_list(calendar_resp)
    )

    workouts = [
        _scheduled_item(client, item)
        for item in items
        if isinstance(item, dict)
        and str(item.get("date") or "").startswith(date)
        and _is_workout_item(item)
    ]

    if not workouts:
        return {
            "date": date,
            "has_workout": False,
            "message": "No training planned for this date.",
        }

    _fill_schedule_ids(client, date, workouts)

    first = workouts[0]
    result = {
        "date": date,
        "has_workout": True,
        "count": len(workouts),
        **{field: first[field] for field in _PLAN_ENTRY_FIELDS},
        "workouts": workouts,
    }
    if first["schedule_id"] is None:
        result["schedule_id_note"] = _SCHEDULE_ID_NOTE
    return result


def _scheduled_item(client: Any, item: dict) -> dict:
    """One scheduled entry, normalized across the two shapes Garmin returns.

    The field extraction lives in `_common.schedule_row_fields` so the schedule
    tools and the conflict check cannot drift apart. The monthly calendar needs a
    second request for the steps; the period endpoint embeds the whole workout,
    which this skips.
    """
    fields = schedule_row_fields(item)
    detail = fields["embedded"]

    workout_id = fields["workout_id"]
    if not detail and workout_id:
        try:
            fetched = client.get_workout_by_id(workout_id)
        except Exception:  # a deleted workout must not hide the rest of the week
            fetched = None
        if isinstance(fetched, dict):
            detail = fetched

    sport = None
    sport_type = detail.get("sportType")
    if isinstance(sport_type, dict):
        sport = sport_type.get("sportTypeKey")

    duration = (
        detail.get("estimatedDurationInSecs")
        or fields["duration"]
    )

    return {
        "date": fields["date"],
        "workout_id": workout_id,
        # The id `delete_workout` needs. The calendar's own entry id is a
        # different id and is reported separately rather than posing as this one.
        "schedule_id": fields["schedule_id"],
        "calendar_item_id": fields["calendar_item_id"],
        "name": detail.get("workoutName") or fields["name"],
        "sport": sport or fields["sport"],
        "duration_min": int(duration) // 60 if duration else None,
        "description": detail.get("description") or fields["description"],
        "target": _extract_target(detail or item),
    }


def list_scheduled_workouts(days: int = 14, start: str | None = None) -> dict:
    """List the workouts already on the Garmin calendar for a date window.

    `garmin_schedule_running_workout` and `garmin_schedule_cycling_workout` can
    put a workout on the calendar, but nothing read it back — so a session could
    neither confirm what was scheduled nor avoid adding a duplicate. Use
    `garmin_training_plan` for a single day; this covers a window.

    `days` is the window length (default 14; values below 1 are treated as 1)
    and `start` its first day (YYYY-MM-DD, default:
    the account's today). Each workout carries the plan step targets in the same
    shape `garmin_training_plan` returns.

    Treat `schedule_id` as valid only for the call that returned it: Garmin
    reindexes its schedule between queries, and an id saved from an earlier read
    can be rejected. `calendar_item_id` is the calendar's own entry id and cannot
    unschedule anything.
    """
    client = get_client()
    first = start or account_today(client)
    try:
        end_day = date.fromisoformat(first) + timedelta(days=max(days, 1) - 1)
    except ValueError:
        return {"error": f"Invalid start date {start!r}: expected YYYY-MM-DD."}
    last = end_day.isoformat()

    try:
        raw = client.get_scheduled_workouts_by_period(first, last)
    except Exception as e:
        return {"error": str(e)}

    items = as_list(raw)
    if not items and isinstance(raw, dict):
        items = as_list(raw.get("calendarItems"))

    workouts = [
        _scheduled_item(client, item)
        for item in items
        if isinstance(item, dict) and _is_workout_item(item)
    ]

    workouts.sort(key=lambda w: (w["date"] or "", w["name"] or ""))
    result = {"start": first, "end": last, "count": len(workouts), "workouts": workouts}
    if any(w["schedule_id"] is None for w in workouts):
        result["schedule_id_note"] = _SCHEDULE_ID_NOTE
    return result


def _readiness_for_day(client: Any, day: str) -> list[Any]:
    """One day's training-readiness entries; empty when the API has nothing."""
    try:
        entries = client.get_training_readiness(day)
        return entries if isinstance(entries, list) else []
    except Exception:
        return []


def get_training_status() -> dict:
    """Get current training status summary.

    Returns training status label, VO2Max, acute training load, load focus
    distribution (aerobic_low / aerobic_high / anaerobic) with 4-week targets,
    recovery time, training readiness score with factor breakdown and a
    7-day history, fitness age, and sleep score.

    Cost: ~5 API requests. Readiness is fetched in one range call; the
    per-day scan is only a fallback for Garmin builds without that endpoint.
    """
    client = get_client()
    today = account_today(client)

    # Fetch VO2Max using the get_max_metrics API.
    # Try multiple dates (today + recent activity dates) as the API
    # may not have data for every day.
    max_metrics = None
    dates_to_try = [today]

    # Supplement candidate dates from recent activities (avoids extra login/API calls)
    try:
        acts = client.get_activities_by_date(
            account_days_ago(client, 30),
            today,
        ) or []
        for act in acts:
            act_date = activity_local_date(act)
            if not act_date or act_date in dates_to_try:
                continue
            dates_to_try.append(act_date)
            if len(dates_to_try) >= 5:
                break
    except Exception:
        pass

    for test_date in dates_to_try:
        try:
            max_metrics = client.get_max_metrics(test_date)
            if max_metrics:
                break
        except Exception:
            pass

    status = {}
    try:
        status = client.get_training_status(today)
    except Exception:
        status = {}

    # 解析 VO2Max（list 取首元素，dict 直接用）
    vo2max_value = None
    metrics_root = (
        max_metrics[0] if isinstance(max_metrics, list) and max_metrics
        else max_metrics if isinstance(max_metrics, dict)
        else None
    )
    if isinstance(metrics_root, dict):
        generic = metrics_root.get("generic", {})
        if isinstance(generic, dict):
            vo2max_value = generic.get("vo2MaxValue") or generic.get("vo2MaxPreciseValue")

    # ── Parse training status ────────────────────────────────────────────────
    # API response: status["mostRecentTrainingStatus"]["latestTrainingStatusData"]
    # is a dict keyed by device ID. Prefer the entry where primaryTrainingDevice=True,
    # fall back to the first entry.
    _training_status_map = {
        0: "Unknown", 1: "No Status", 2: "Overreaching", 3: "Detraining",
        4: "Maintaining", 5: "Recovery", 6: "Productive", 7: "Peaking",
        8: "Unproductive",
    }
    training_status_raw = get_first(status, "mostRecentTrainingStatus")
    training_status_value = None
    training_status_phrase = None
    if isinstance(training_status_raw, dict):
        device_map = training_status_raw.get("latestTrainingStatusData", {})
        if isinstance(device_map, dict) and device_map:
            # 优先取 primaryTrainingDevice=True 的条目
            primary = next(
                (v for v in device_map.values() if isinstance(v, dict) and v.get("primaryTrainingDevice")),
                next(iter(device_map.values()), None),
            )
            if isinstance(primary, dict):
                raw_code = primary.get("trainingStatus")
                # _training_status_map is keyed by int; non-int codes fall through to the
                # raw value exactly as the untyped .get(code, code) default always did.
                training_status_value = _training_status_map.get(raw_code, raw_code) if isinstance(raw_code, int) else raw_code
                training_status_phrase = primary.get("trainingStatusFeedbackPhrase")

    # ── Parse training load ──────────────────────────────────────────────────
    load_raw = get_first(status, "mostRecentTrainingLoadBalance")
    load_value = None
    if isinstance(load_raw, dict):
        load_value = load_raw.get("trainingLoad")

    # ── Parse training readiness (pick the most recent entry) ────────────────
    # One range call covers the week. Older garminconnect builds / mocks
    # without get_training_readiness_range fall back to the per-day scan.
    readiness = {}
    readiness_candidates: list[Any] = []
    scan_start = account_days_ago(client, 6)
    try:
        range_entries = client.get_training_readiness_range(scan_start, today)
    except Exception as exc:
        if not missing_endpoint(exc):
            # One failed range call must not fan out into seven per-day requests.
            return {"error": f"Could not read training readiness: {exc}"}
        range_entries = None
    if isinstance(range_entries, list):
        readiness_candidates = [entry for entry in range_entries if isinstance(entry, dict)]
    else:
        scan_days = [account_days_ago(client, i) for i in range(7)]
        with ThreadPoolExecutor(max_workers=len(scan_days)) as pool:
            for entries in pool.map(lambda day: _readiness_for_day(client, day), scan_days):
                readiness_candidates.extend(entries)
    if readiness_candidates:
        # Sort by timestampLocal descending, pick the most recent entry
        def _ts(r):
            return r.get("timestampLocal") or r.get("timestamp") or ""
        readiness = max(readiness_candidates, key=_ts)

    # Load Focus (Training Load Balance)
    load_focus = {}
    lb_data = load_raw if isinstance(load_raw, dict) else {}
    lb_map = as_dict(lb_data.get("metricsTrainingLoadBalanceDTOMap"))
    # Find load balance stats for the primary training device
    lb_stats = None
    for _dev_id, stats in lb_map.items():
        if isinstance(stats, dict) and stats.get("primaryTrainingDevice"):
            lb_stats = stats
            break

    if lb_stats:
        load_focus = {
            "anaerobic": round(lb_stats.get("monthlyLoadAnaerobic", 0)),
            "aerobic_high": round(lb_stats.get("monthlyLoadAerobicHigh", 0)),
            "aerobic_low": round(lb_stats.get("monthlyLoadAerobicLow", 0)),
            "focus_phrase": lb_stats.get("trainingBalanceFeedbackPhrase"),
        }

    # Acute Training Load
    acute_load = None
    acwr_status = None
    acute_dto: dict[str, Any] = {}
    if isinstance(training_status_raw, dict):
        # Find acute load data for the primary training device
        device_map = training_status_raw.get("latestTrainingStatusData", {})
        primary_dev = next(
            (v for v in device_map.values() if isinstance(v, dict) and v.get("primaryTrainingDevice")),
            next(iter(device_map.values()), None),
        )
        if isinstance(primary_dev, dict):
            acute_dto = as_dict(primary_dev.get("acuteTrainingLoadDTO"))
            acute_load = acute_dto.get("dailyTrainingLoadAcute")
            acwr_status = acute_dto.get("acwrStatus")

    acute_load_detail = (
        {
            "acute": acute_load,
            "chronic": acute_dto.get("dailyTrainingLoadChronic"),
            "ratio": acute_dto.get("dailyAcuteChronicWorkloadRatio"),
            "percent": acute_dto.get("acwrPercent"),
            "status": acwr_status,
            "chronic_min": acute_dto.get("minTrainingLoadChronic"),
            "chronic_max": acute_dto.get("maxTrainingLoadChronic"),
        }
        if acute_dto
        else None
    )

    # Readiness factor breakdown and 7-day history (newest last)
    readiness_detail = None
    readiness_history: list[dict[str, Any]] = []
    if isinstance(readiness, dict) and readiness:
        readiness_detail = {
            "date": readiness.get("calendarDate"),
            "score": readiness.get("score"),
            "level": readiness.get("level"),
            "feedback_short": readiness.get("feedbackShort"),
            "feedback_long": readiness.get("feedbackLong"),
            "sleep_score": readiness.get("sleepScore"),
            "hrv_weekly_average": readiness.get("hrvWeeklyAverage"),
            "factors": {
                "sleep": {
                    "percent": readiness.get("sleepScoreFactorPercent"),
                    "feedback": readiness.get("sleepScoreFactorFeedback"),
                },
                "recovery_time": {
                    "percent": readiness.get("recoveryTimeFactorPercent"),
                    "feedback": readiness.get("recoveryTimeFactorFeedback"),
                },
                "acwr": {
                    "percent": readiness.get("acwrFactorPercent"),
                    "feedback": readiness.get("acwrFactorFeedback"),
                },
                "stress_history": {
                    "percent": readiness.get("stressHistoryFactorPercent"),
                    "feedback": readiness.get("stressHistoryFactorFeedback"),
                },
                "hrv": {
                    "percent": readiness.get("hrvFactorPercent"),
                    "feedback": readiness.get("hrvFactorFeedback"),
                },
                "sleep_history": {
                    "percent": readiness.get("sleepHistoryFactorPercent"),
                    "feedback": readiness.get("sleepHistoryFactorFeedback"),
                },
            },
        }
        for entry in readiness_candidates:
            recovery = entry.get("recoveryTime")
            readiness_history.append({
                "date": entry.get("calendarDate") or (entry.get("timestampLocal") or "")[:10] or None,
                "score": entry.get("score"),
                "level": entry.get("level"),
                "sleep_score": entry.get("sleepScore"),
                "recovery_time_h": (
                    round(recovery / 60, 1) if isinstance(recovery, (int, float)) else None
                ),
                "hrv_weekly_average": entry.get("hrvWeeklyAverage"),
            })
        readiness_history.sort(key=lambda entry: entry["date"] or "")

    # Four-week load balance with target ranges (dedicated endpoint)
    four_week_load = None
    try:
        load_balance = getattr(client, "get_training_four_week_load_balance", None)
        if callable(load_balance):
            fw_raw = as_dict(load_balance(today))
        else:
            # Older garminconnect releases lack the typed helper but retain
            # connectapi, so use the endpoint directly instead of returning None.
            fw_raw = as_dict(
                client.connectapi(f"/metrics-service/metrics/trainingloadbalance/latest/{today}")
            )
        fw_map = as_dict(fw_raw.get("metricsTrainingLoadBalanceDTOMap"))
        fw_stats = next(
            (v for v in fw_map.values() if isinstance(v, dict) and v.get("primaryTrainingDevice")),
            next((v for v in fw_map.values() if isinstance(v, dict)), None),
        )
        if fw_stats:
            four_week_load = {
                "date": fw_stats.get("calendarDate"),
                "feedback": fw_stats.get("trainingBalanceFeedbackPhrase"),
                "aerobic_low": {
                    "load": round(fw_stats.get("monthlyLoadAerobicLow", 0)),
                    "target_min": fw_stats.get("monthlyLoadAerobicLowTargetMin"),
                    "target_max": fw_stats.get("monthlyLoadAerobicLowTargetMax"),
                },
                "aerobic_high": {
                    "load": round(fw_stats.get("monthlyLoadAerobicHigh", 0)),
                    "target_min": fw_stats.get("monthlyLoadAerobicHighTargetMin"),
                    "target_max": fw_stats.get("monthlyLoadAerobicHighTargetMax"),
                },
                "anaerobic": {
                    "load": round(fw_stats.get("monthlyLoadAnaerobic", 0)),
                    "target_min": fw_stats.get("monthlyLoadAnaerobicTargetMin"),
                    "target_max": fw_stats.get("monthlyLoadAnaerobicTargetMax"),
                },
            }
    except Exception:
        pass

    # Fitness age and the components Garmin derives it from
    fitness_age = None
    try:
        fa_raw = as_dict(client.get_fitnessage_data(today))
        if fa_raw:
            comps = as_dict(fa_raw.get("components"))

            def _component(name: str) -> Any:
                return as_dict(comps.get(name)).get("value")

            def _round1(value: Any) -> float | None:
                return round(value, 1) if isinstance(value, (int, float)) else None

            fitness_age = {
                "chronological_age": fa_raw.get("chronologicalAge"),
                "fitness_age": _round1(fa_raw.get("fitnessAge")),
                "achievable_fitness_age": _round1(fa_raw.get("achievableFitnessAge")),
                "previous_fitness_age": _round1(fa_raw.get("previousFitnessAge")),
                "last_updated": fa_raw.get("lastUpdated"),
                "components": {
                    "resting_hr": _component("rhr"),
                    "body_fat": _component("bodyFat"),
                    "vigorous_days_avg": _component("vigorousDaysAvg"),
                    "vigorous_minutes_avg": _component("vigorousMinutesAvg"),
                },
            }
    except Exception:
        pass

    resting_hr = get_first(readiness, "restingHeartRate") if isinstance(readiness, dict) else None
    if resting_hr is None:
        with suppress(Exception):
            resting_hr = client.get_user_summary(today).get("restingHeartRate")

    return {
        "training_status": training_status_value,
        "training_status_phrase": training_status_phrase,
        "vo2max": vo2max_value,
        "acute_load": acute_load,
        "acute_load_status": acwr_status,
        "acute_load_detail": acute_load_detail,
        "load_focus": load_focus,
        "load": load_value,
        "four_week_load": four_week_load,
        "fitness_age": fitness_age,
        "readiness": readiness_detail,
        "readiness_history": readiness_history,
        "recovery_time_h": (
            round(readiness["recoveryTime"] / 60, 1)
            if isinstance(readiness, dict) and isinstance(readiness.get("recoveryTime"), (int, float))
            else None
        ),
        "recovery_time_updated_at": (
            readiness.get("timestampLocal") or readiness.get("timestamp")
            if isinstance(readiness, dict) else None
        ),
        "readiness_score": get_first(readiness, "score") if isinstance(readiness, dict) else None,
        "sleep_score": get_first(readiness, "sleepScore") if isinstance(readiness, dict) else None,
        "resting_hr": resting_hr,
        "source_dates": {
            "status": today,
            "vo2max_candidates": dates_to_try,
            "readiness": (
                get_first(readiness, "calendarDate")
                if isinstance(readiness, dict)
                else None
            ),
        },
    }


def _iter_workout_steps(steps: list[Any]):
    """Yield steps and any repeat-group children in their declared order."""
    for step in steps:
        if not isinstance(step, dict):
            continue
        yield step
        yield from _iter_workout_steps(as_list(step.get("workoutSteps")))


def _speed_to_pace(speed_mps: float) -> str:
    """Convert positive speed in m/s to 'M:SS' min/km pace string."""
    total_sec = round(1000.0 / speed_mps)
    minutes, seconds = divmod(total_sec, 60)
    return f"{minutes}:{seconds:02d}"


def _extract_target(workout: dict) -> dict:
    """Extract pace/heart-rate zone targets from a workout structure."""
    # Newer Garmin responses nest the steps under workoutSegments; older
    # payloads keep them at the top level.
    segments = as_list(workout.get("workoutSegments"))
    if segments:
        steps = [
            step
            for segment in segments
            if isinstance(segment, dict)
            for step in _iter_workout_steps(as_list(segment.get("workoutSteps")))
        ]
    else:
        steps = list(_iter_workout_steps(as_list(workout.get("workoutSteps"))))

    targets = []
    for step in steps:
        target = as_dict(step.get("targetType"))
        if target:
            t_key = target.get("workoutTargetTypeKey")
            v1 = target.get("targetValue") or target.get("targetValueOne") or step.get("targetValue") or step.get("targetValueOne")
            v2 = target.get("targetValueHigh") or target.get("targetValueTwo") or step.get("targetValueHigh") or step.get("targetValueTwo")
            unit = target.get("targetValueUnit") or step.get("targetValueUnit")
            entry: dict[str, Any] = {
                "step": step.get("stepOrder"),
                "type": t_key,
                "min": v1,
                "max": v2,
                "unit": unit,
            }
            if (
                t_key == "pace.zone"
                and unit is None
                and isinstance(v1, (int, float))
                and not isinstance(v1, bool)
                and isinstance(v2, (int, float))
                and not isinstance(v2, bool)
                and v1 > 0
                and v2 > 0
            ):
                # Garmin stores m/s in targetValueOne (faster) and targetValueTwo (slower).
                lo_mps = min(float(v1), float(v2))
                hi_mps = max(float(v1), float(v2))
                entry["min"] = lo_mps
                entry["max"] = hi_mps
                entry["unit"] = "m/s"
                entry["pace_min"] = _speed_to_pace(hi_mps)
                entry["pace_max"] = _speed_to_pace(lo_mps)
            elif t_key == "heart.rate.zone":
                zone_num = step.get("zoneNumber") or target.get("zoneNumber")
                if zone_num is not None:
                    entry["zone"] = zone_num
                    entry["unit"] = unit or "zone"
                elif isinstance(v1, (int, float)) and isinstance(v2, (int, float)):
                    entry["min"] = min(v1, v2)
                    entry["max"] = max(v1, v2)
                    entry["unit"] = unit or "bpm"
            targets.append(entry)
    return {"steps": targets}

