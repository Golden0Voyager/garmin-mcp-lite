from typing import Any, Literal

from garmin_mcp_lite.client import get_client
from garmin_mcp_lite.tools._common import (
    account_days_ago,
    account_today,
    activity_type_key,
    as_dict,
    as_list,
    pace_from_speed,
    summarize_activity,
)

# Friendly stream column names -> (Garmin metricDescriptors key, decimal digits;
# None formats as an integer). Covers every metric a Forerunner 955 emits.
_STREAM_METRICS: dict[str, tuple[str, int | None]] = {
    "timestamp_ms": ("directTimestamp", None),
    "elapsed_s": ("sumElapsedDuration", None),
    "moving_s": ("sumMovingDuration", None),
    "duration_s": ("sumDuration", None),
    "distance_m": ("sumDistance", None),
    "lat": ("directLatitude", 6),
    "lon": ("directLongitude", 6),
    "elevation_m": ("directElevation", 1),
    "speed_mps": ("directSpeed", 2),
    "grade_adjusted_speed_mps": ("directGradeAdjustedSpeed", 2),
    "vertical_speed_mps": ("directVerticalSpeed", 2),
    "heart_rate": ("directHeartRate", None),
    "power_w": ("directPower", None),
    "accumulated_power": ("sumAccumulatedPower", None),
    "cadence": ("directDoubleCadence", None),
    "run_cadence": ("directRunCadence", None),
    "fractional_cadence": ("directFractionalCadence", 1),
    "ground_contact_time_ms": ("directGroundContactTime", None),
    "ground_contact_balance_left_pct": ("directGroundContactBalanceLeft", 1),
    "vertical_oscillation_cm": ("directVerticalOscillation", 2),
    "vertical_ratio_pct": ("directVerticalRatio", 2),
    "stride_length_cm": ("directStrideLength", 1),
    "respiration": ("directRespirationRate", 1),
    "body_battery": ("directBodyBattery", None),
    "stamina": ("directPotentialStamina", 1),
    "available_stamina": ("directAvailableStamina", 1),
    "performance_condition": ("directPerformanceCondition", None),
}
_DEFAULT_STREAM_METRICS = (
    "elapsed_s",
    "distance_m",
    "heart_rate",
    "speed_mps",
    "power_w",
    "cadence",
    "elevation_m",
)
_DEFAULT_STREAM_POINTS = 1800
_MAX_STREAM_POINTS = 20000
_STREAM_WINDOW_BUFFER_S = 120


def _streams_summary(
    raw: Any,
    requested: list[str],
    points: int,
    start_s: int | None = None,
    end_s: int | None = None,
) -> dict:
    """Turn Garmin's parallel metric arrays into a compact column-oriented table."""
    payload = as_dict(raw)
    indices: dict[str, int] = {}
    for descriptor in as_list(payload.get("metricDescriptors")):
        if not isinstance(descriptor, dict):
            continue
        key = descriptor.get("key")
        index = descriptor.get("metricsIndex")
        if isinstance(key, str) and isinstance(index, int):
            indices[key] = index
    raw_rows: list[list[Any]] = []
    for item in as_list(payload.get("activityDetailMetrics")):
        if isinstance(item, dict):
            raw_rows.append(as_list(item.get("metrics")))

    window_active = start_s is not None or end_s is not None
    if window_active:
        elapsed_idx = indices.get("sumElapsedDuration")
        if elapsed_idx is None:
            return {
                "error": (
                    "stream_start_s/stream_end_s require the elapsed duration metric, "
                    "which this activity does not provide."
                )
            }
        selected_rows: list[list[Any]] = []
        for row in raw_rows:
            elapsed = row[elapsed_idx] if elapsed_idx < len(row) else None
            if not isinstance(elapsed, (int, float)) or isinstance(elapsed, bool):
                continue
            if start_s is not None and elapsed < start_s:
                continue
            if end_s is not None and elapsed > end_s:
                continue
            selected_rows.append(row)
    else:
        selected_rows = raw_rows

    present = [name for name in requested if _STREAM_METRICS[name][0] in indices]
    missing = [name for name in requested if name not in present]
    columns: list[list[Any]] = []
    for name in present:
        raw_key, digits = _STREAM_METRICS[name]
        idx = indices[raw_key]
        if digits is None:
            columns.append([_int_metric(row[idx] if idx < len(row) else None) for row in selected_rows])
        else:
            columns.append([_round_metric(row[idx] if idx < len(row) else None, digits) for row in selected_rows])
    rows = [list(row) for row in zip(*columns, strict=False)] if columns else []
    total = _int_metric(payload.get("totalMetricsCount"))
    summary: dict[str, Any] = {
        "source": "get_activity_details",
        "requested_points": points,
        "fetched_points": len(raw_rows),
        "returned_points": len(selected_rows),
        "total_points": total,
        "sampled": bool(total and total > len(raw_rows)),
        "metrics": present,
        "rows": rows,
    }
    if window_active:
        summary["window"] = {"start_s": start_s, "end_s": end_s}
    if missing:
        summary["missing_metrics"] = missing
    return summary


def _gps_summary(raw: Any) -> dict:
    g = as_dict(as_dict(raw).get("gPolyline"))
    return {
        "number_of_points": g.get("numberOfPoints"),
        "bounds": {
            "min_lat": g.get("minLat"),
            "min_lon": g.get("minLon"),
            "max_lat": g.get("maxLat"),
            "max_lon": g.get("maxLon"),
        },
        "start": {"lat": g.get("startLat"), "lon": g.get("startLon")},
        "end": {"lat": g.get("endLat"), "lon": g.get("endLon")},
        "encoded_polyline": g.get("encodedSamples"),
        "encoded_levels": g.get("encodedLevels"),
    }


def _int_metric(value: Any) -> int | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return int(round(float(value)))


def _round_metric(value: Any, digits: int) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return round(float(value), digits)


def _weather_summary(raw: Any) -> dict:
    """Garmin fills every field with null when no station data was attached."""
    weather = as_dict(raw)
    condition = as_dict(weather.get("weatherTypeDTO"))
    fields = ("temp", "apparentTemp", "relativeHumidity", "windSpeed")
    return {
        "available": any(weather.get(field) is not None for field in fields) or bool(condition),
        "temp_c": weather.get("temp"),
        "apparent_c": weather.get("apparentTemp"),
        "humidity": weather.get("relativeHumidity"),
        "wind_speed": weather.get("windSpeed"),
        "wind_direction": weather.get("windDirectionCompassPoint") or weather.get("windDirection"),
        "condition": condition.get("desc") or condition.get("weatherType"),
    }


def _gear_summary(rows: Any) -> list[dict]:
    gear = []
    for item in as_list(rows):
        if not isinstance(item, dict):
            continue
        used = item.get("distanceUsedMeters")
        max_distance = item.get("maxUsageDistanceMeters")
        used_km = round(used / 1000, 2) if isinstance(used, (int, float)) else None
        gear.append({
            "name": item.get("name"),
            "type": item.get("gearType"),
            "brand": item.get("brand"),
            "model": item.get("model"),
            # Same value under both names: garmin_gear calls it distance_km.
            "distance_used_km": used_km,
            "distance_km": used_km,
            "max_distance_km": (
                round(max_distance / 1000, 1)
                if isinstance(max_distance, (int, float)) and max_distance
                else None
            ),
            "activities_linked": item.get("numActivitiesLinked"),
        })
    return gear


def list_activities(
    start_date: str | None = None,
    end_date: str | None = None,
    activity_type: Literal["running", "cycling", "swimming", "diving", "all"] = "all",
    limit: int = 10,
) -> dict:
    """List recent activities filtered by date range and type.

    Args:
        start_date: Start date in YYYY-MM-DD format. Defaults to 7 days ago.
        end_date: End date in YYYY-MM-DD format. Defaults to today.
        activity_type: Filter by sport type. One of: running, cycling, swimming, diving, all.
        limit: Maximum number of activities to return.
    """
    client = get_client()

    if not end_date:
        end_date = account_today(client)
    if not start_date:
        start_date = account_days_ago(client, 7)
    limit = max(1, limit)

    activities = client.get_activities_by_date(start_date, end_date) or []

    # 类型映射（与 sugarbee 保持一致）
    type_map = {
        "running": ["running", "treadmill_running", "trail_running"],
        "cycling": ["cycling", "road_biking", "indoor_cycling", "mountain_biking"],
        "swimming": ["swimming", "lap_swimming", "open_water_swimming"],
        "diving": ["diving", "apnea_diving", "freediving"],
    }

    filtered = []
    for act in activities:
        type_key = activity_type_key(act)

        if activity_type != "all":
            allowed = type_map.get(activity_type, [])
            if not any(a in type_key for a in allowed):
                continue

        filtered.append(summarize_activity(act))

        if len(filtered) >= limit:
            break

    return {
        "count": len(filtered),
        "period": f"{start_date} ~ {end_date}",
        "activities": filtered,
    }


def get_activity_detail(
    activity_id: int,
    fields: list[str] | None = None,
    stream_metrics: list[str] | None = None,
    stream_max_points: int = _DEFAULT_STREAM_POINTS,
    stream_start_s: int | None = None,
    stream_end_s: int | None = None,
) -> dict:
    """Get detailed metrics for a single activity by ID.

    Args:
        activity_id: The Garmin activity ID.
        fields: Optional list of extra data sections to include.
                Supported values: "splits", "hrZones", "powerZones", "laps",
                "weather", "gear", "typedSplits", "streams", "gps".
                "streams" returns sampled high-frequency sensor samples as a
                compact column table (Garmin's own maxchart sampling across the
                full activity); "gps" returns the compact encoded route polyline
                plus bounds and start/end points. Omit to return the summary and
                training-load metrics only.
        stream_metrics: Optional column subset for "streams". Friendly names:
                timestamp_ms, elapsed_s, moving_s, duration_s, distance_m, lat,
                lon, elevation_m, speed_mps, grade_adjusted_speed_mps,
                vertical_speed_mps, heart_rate, power_w, accumulated_power,
                cadence, run_cadence, fractional_cadence,
                ground_contact_time_ms, ground_contact_balance_left_pct,
                vertical_oscillation_cm, vertical_ratio_pct, stride_length_cm,
                respiration, body_battery, stamina, available_stamina,
                performance_condition. Defaults to elapsed_s, distance_m,
                heart_rate, speed_mps, power_w, cadence, elevation_m.
        stream_max_points: Target sample count for "streams" (clamped to
                10..20000, default 1800). Garmin samples the full activity down
                to roughly this many points; totals are reported in total_points.
                Ignored when a time window is requested.
        stream_start_s: Optional inclusive start of a 1-second-resolution
                "streams" time window, in elapsed seconds. When either window
                bound is set, the whole activity is fetched at up to 1 Hz and
                only rows inside the window are returned (requires Garmin's
                elapsed-duration metric).
        stream_end_s: Optional inclusive end of the "streams" time window, in
                elapsed seconds.

    The summary also carries running power and dynamics straight from
    `summaryDTO` (no extra request): `avg_power_watts` / `normalized_power_watts`
    / `max_power_watts` (W), `ground_contact_time_ms` (ms), `stride_length_cm`
    and `vertical_oscillation_cm` (cm, not mm), `vertical_ratio_pct` (%),
    `cadence` (spm, from `averageRunCadence`) and `max_cadence` (spm). Fields a
    sport does not record are returned as null.

    Remaining `summaryDTO` metrics are passed through without extra requests:
    `moving_duration_s` / `elapsed_duration_s` (s), `moving_pace` /
    `grade_adjusted_pace` / `fastest_pace` (min/km), terrain
    (`avg_elevation_m`, `min_elevation_m`, `max_elevation_m`, `elevation_loss_m`,
    `max_vertical_speed_mps`), `min_hr`, `min_power_watts`, `recovery_hr`,
    `ground_contact_balance_left_pct`, respiration (`avg_respiration`,
    `min_respiration`, `max_respiration` breaths/min), stamina
    (`begin_stamina`, `end_stamina`, `min_stamina`, `body_battery_change`),
    `workout_feel`, `workout_rpe`, `moderate_intensity_min`,
    `vigorous_intensity_min`, `min_lap_duration_s`, `bmr_calories`,
    `water_estimated_ml`, `total_work`, `start_time_gmt`, and
    `start_lat`/`start_lon`/`end_lat`/`end_lon`.
    """
    client = get_client()
    # garminconnect treats activity IDs as path segments; pass the str form it
    # declares so the int this MCP exposes does not trip the type checker.
    raw = client.get_activity(str(activity_id))

    # get_activity 返回的数据在 summaryDTO 子对象中
    activity = as_dict(raw.get("summaryDTO"))
    activity["activityName"] = raw.get("activityName")
    activity["activityType"] = raw.get("activityTypeDTO")
    activity["startTimeLocal"] = activity.get("startTimeLocal") or as_dict(raw.get("metadataDTO")).get("startTimeLocal")

    cadence = activity.get("averageRunCadence") or activity.get("averageRunningCadenceInStepsPerMinute")
    result = summarize_activity(activity, activity_id=activity_id)
    result.update(
        {
            "elevation_gain_m": activity.get("elevationGain"),
            "steps": int(activity["steps"]) if activity.get("steps") else None,
            "cadence": _round_metric(cadence, 1),
            "max_cadence": _int_metric(activity.get("maxRunCadence")),
            "avg_power_watts": _int_metric(activity.get("averagePower")),
            "normalized_power_watts": _int_metric(activity.get("normalizedPower")),
            "max_power_watts": _int_metric(activity.get("maxPower")),
            "ground_contact_time_ms": _int_metric(activity.get("groundContactTime")),
            "stride_length_cm": _round_metric(activity.get("strideLength"), 2),
            "vertical_oscillation_cm": _round_metric(activity.get("verticalOscillation"), 2),
            "vertical_ratio_pct": _round_metric(activity.get("verticalRatio"), 2),
            "training_load": activity.get("activityTrainingLoad"),
            "training_effect": {
                "aerobic": activity.get("trainingEffect"),
                "aerobic_label": activity.get("trainingEffectLabel"),
                "aerobic_message": activity.get("aerobicTrainingEffectMessage"),
                "anaerobic": activity.get("anaerobicTrainingEffect"),
                "anaerobic_message": activity.get("anaerobicTrainingEffectMessage"),
            },
            "moving_duration_s": _int_metric(activity.get("movingDuration")),
            "elapsed_duration_s": _int_metric(activity.get("elapsedDuration")),
            "moving_pace": pace_from_speed(activity.get("averageMovingSpeed")),
            "grade_adjusted_pace": pace_from_speed(activity.get("avgGradeAdjustedSpeed")),
            "fastest_pace": pace_from_speed(activity.get("maxSpeed")),
            "avg_elevation_m": _round_metric(activity.get("avgElevation"), 1),
            "min_elevation_m": _round_metric(activity.get("minElevation"), 1),
            "max_elevation_m": _round_metric(activity.get("maxElevation"), 1),
            "elevation_loss_m": _round_metric(activity.get("elevationLoss"), 1),
            "max_vertical_speed_mps": _round_metric(activity.get("maxVerticalSpeed"), 2),
            "min_hr": _int_metric(activity.get("minHR")),
            "min_power_watts": _int_metric(activity.get("minPower")),
            "recovery_hr": _int_metric(activity.get("recoveryHeartRate")),
            "ground_contact_balance_left_pct": _round_metric(activity.get("groundContactBalanceLeft"), 1),
            "avg_respiration": _round_metric(activity.get("avgRespirationRate"), 1),
            "min_respiration": _round_metric(activity.get("minRespirationRate"), 1),
            "max_respiration": _round_metric(activity.get("maxRespirationRate"), 1),
            "begin_stamina": _round_metric(activity.get("beginPotentialStamina"), 1),
            "end_stamina": _round_metric(activity.get("endPotentialStamina"), 1),
            "min_stamina": _round_metric(activity.get("minAvailableStamina"), 1),
            "body_battery_change": _int_metric(activity.get("differenceBodyBattery")),
            "workout_feel": _int_metric(activity.get("directWorkoutFeel")),
            "workout_rpe": _int_metric(activity.get("directWorkoutRpe")),
            "moderate_intensity_min": _int_metric(activity.get("moderateIntensityMinutes")),
            "vigorous_intensity_min": _int_metric(activity.get("vigorousIntensityMinutes")),
            "min_lap_duration_s": _round_metric(activity.get("minActivityLapDuration"), 1),
            "bmr_calories": _int_metric(activity.get("bmrCalories")),
            "water_estimated_ml": _int_metric(activity.get("waterEstimated")),
            "total_work": _round_metric(activity.get("totalWork"), 1),
            "start_time_gmt": activity.get("startTimeGMT"),
            "start_lat": _round_metric(activity.get("startLatitude"), 6),
            "start_lon": _round_metric(activity.get("startLongitude"), 6),
            "end_lat": _round_metric(activity.get("endLatitude"), 6),
            "end_lon": _round_metric(activity.get("endLongitude"), 6),
        }
    )

    # 可选扩展字段
    if fields:
        requested = set(fields)
        if "splits" in requested:
            try:
                result["splits"] = client.get_activity_splits(str(activity_id))
            except Exception as e:
                result["splits"] = {"error": str(e)}
        if "hrZones" in requested:
            try:
                result["hr_zones"] = client.get_activity_hr_in_timezones(str(activity_id))
            except Exception as e:
                result["hr_zones"] = {"error": str(e)}
        if "powerZones" in requested:
            try:
                result["power_zones"] = client.get_activity_power_in_timezones(str(activity_id))
            except Exception as e:
                result["power_zones"] = {"error": str(e)}
        if "laps" in requested:
            try:
                result["laps"] = client.get_activity_laps(str(activity_id))
            except Exception as e:
                result["laps"] = {"error": str(e)}
        if "weather" in requested:
            try:
                result["weather"] = _weather_summary(client.get_activity_weather(str(activity_id)))
            except Exception as e:
                result["weather"] = {"error": str(e)}
        if "gear" in requested:
            try:
                result["gear"] = _gear_summary(client.get_activity_gear_v2(str(activity_id)))
            except Exception as e:
                result["gear"] = {"error": str(e)}
        if "typedSplits" in requested:
            try:
                result["typed_splits"] = client.get_activity_typed_splits(str(activity_id))
            except Exception as e:
                result["typed_splits"] = {"error": str(e)}
        if "streams" in requested:
            requested_metrics = list(stream_metrics) if stream_metrics else list(_DEFAULT_STREAM_METRICS)
            unknown = [name for name in requested_metrics if name not in _STREAM_METRICS]
            window_active = stream_start_s is not None or stream_end_s is not None
            invalid_window = (
                (stream_start_s is not None and stream_start_s < 0)
                or (stream_end_s is not None and stream_end_s < 0)
                or (
                    stream_start_s is not None
                    and stream_end_s is not None
                    and stream_start_s > stream_end_s
                )
            )
            if invalid_window:
                result["streams"] = {
                    "error": (
                        "Invalid stream window: stream_start_s and stream_end_s must be "
                        "non-negative and stream_start_s <= stream_end_s."
                    )
                }
            elif unknown:
                result["streams"] = {
                    "error": f"Unknown stream_metrics: {', '.join(unknown)}.",
                    "supported_metrics": sorted(_STREAM_METRICS),
                }
            else:
                if window_active:
                    duration = _int_metric(activity.get("duration"))
                    points = (
                        max(10, min(_MAX_STREAM_POINTS, duration + _STREAM_WINDOW_BUFFER_S))
                        if duration
                        else _MAX_STREAM_POINTS
                    )
                else:
                    points = max(10, min(_MAX_STREAM_POINTS, stream_max_points))
                try:
                    raw_streams = client.get_activity_details(str(activity_id), maxchart=points, maxpoly=0)
                except Exception as e:
                    result["streams"] = {"error": str(e)}
                else:
                    result["streams"] = _streams_summary(
                        raw_streams, requested_metrics, points, stream_start_s, stream_end_s
                    )
        if "gps" in requested:
            try:
                result["gps"] = _gps_summary(client.get_activity_polyline(str(activity_id)))
            except Exception as e:
                result["gps"] = {"error": str(e)}

    return result


def _type_entries(payload: Any) -> list[dict]:
    """Every {typeKey, typeId, parentTypeId} record in an activity-types payload.

    Garmin has answered with a bare list and with a wrapped dict across builds;
    walking both keeps the caller from depending on which one it gets.
    """
    found: list[dict] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("typeKey"):
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(payload)
    return found


def _stored_type(detail: dict) -> str | None:
    """The activity's type key, wherever the payload puts it."""
    direct = (detail.get("activityType") or {}).get("typeKey")
    if direct:
        return str(direct)
    nested = (detail.get("activityTypeDTO") or {}).get("typeKey")
    return str(nested) if nested else None


def update_activity(
    activity_id: int | str,
    name: str | None = None,
    description: str | None = None,
    activity_type: str | None = None,
) -> dict:
    """Rename an activity, edit its description, or correct its sport type.

    A mislabelled activity was otherwise unfixable from here: the read tools
    showed the wrong type and nothing could change it. Pass only the fields that
    should change; an empty string clears the description.

    An `activity_type` Garmin does not recognise is refused before anything is
    written, and the reply lists the keys that do exist — silently ignoring it
    would leave the caller believing the sport changed.

    Garmin's update endpoints return no body, so every field is read back and
    `verified` is true only when the stored value matches what was sent.
    """
    client = get_client()
    # garminconnect's setters are typed for str; coerce once so every call and
    # the echoed id agree on the type.
    target = str(activity_id)

    if name is None and description is None and activity_type is None:
        return {"error": "Nothing to update: pass name, description, or activity_type."}

    resolved_type: dict | None = None
    if activity_type is not None:
        entries = _type_entries(client.get_activity_types())
        wanted = activity_type.strip().lower()
        resolved_type = next(
            (entry for entry in entries if str(entry.get("typeKey", "")).lower() == wanted),
            None,
        )
        if resolved_type is None:
            known = sorted({str(entry.get("typeKey")) for entry in entries if entry.get("typeKey")})
            return {
                "error": f"Unknown activity_type {activity_type!r}.",
                "known_types": known,
            }

    updated: list[str] = []
    failed_fields: list[str] = []
    # Each field is written independently: a refusal on one must not erase the
    # report of the ones that already landed.
    writes: list[tuple[str, Any]] = []
    if name is not None:
        writes.append(("name", lambda: client.set_activity_name(target, name)))
    if description is not None:
        writes.append(("description", lambda: client.set_activity_description(target, description)))
    if resolved_type is not None:
        writes.append(
            (
                "activity_type",
                lambda: client.set_activity_type(
                    target, resolved_type["typeId"], resolved_type["typeKey"], resolved_type["parentTypeId"]
                ),
            )
        )
    for field, write in writes:
        try:
            write()
        except Exception:
            failed_fields.append(field)
        else:
            updated.append(field)

    result: dict[str, Any] = {"activity_id": target, "updated": updated}
    if failed_fields:
        result["failed_fields"] = failed_fields
    try:
        detail = as_dict(client.get_activity(target))
    except Exception as e:  # the write may well have landed; say so instead of failing
        result["readback_error"] = str(e)
        return result

    expected = {
        "name": name,
        "description": description,
        "activity_type": resolved_type["typeKey"] if resolved_type else None,
    }
    stored = {
        "name": detail.get("activityName"),
        "description": detail.get("description"),
        "activity_type": _stored_type(detail),
    }

    checks = []
    for field, wanted_value in expected.items():
        if wanted_value is None:
            continue
        got = stored[field]
        # Garmin stores a cleared description as null, which is the same state.
        if field == "description":
            checks.append((got or "") == wanted_value)
        else:
            checks.append(got == wanted_value)

    result["stored"] = {field: stored[field] for field, wanted_value in expected.items() if wanted_value is not None}
    result["verified"] = all(checks)
    return result
