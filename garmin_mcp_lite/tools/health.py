from datetime import date as _date
from datetime import timedelta as _timedelta
from typing import Any, Literal

from garmin_mcp_lite.client import get_client
from garmin_mcp_lite.tools._common import account_today, as_dict, as_list, get_first
from garmin_mcp_lite.tools.hrv import summarize_hrv


def _stage_minutes(sleep: dict, minutes_key: str, seconds_key: str) -> int | None:
    """Prefer explicit minute fields; Garmin's seconds fields must be divided.

    Do not guess from the value's magnitude: a 21-minute awake period is 1260
    seconds, which sits below any "looks like seconds" threshold.
    """
    value = sleep.get(minutes_key)
    if isinstance(value, (int, float)):
        return int(value)
    value = sleep.get(seconds_key)
    if isinstance(value, (int, float)):
        return int(value // 60)
    return None


def get_health_data(
    metric: Literal["sleep", "hrv", "stress", "body_battery", "spo2", "respiration", "intensity", "steps", "lifestyle", "all"] = "all",
    date: str | None = None,
    days: int = 1,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict:
    """Get health metrics for one day, or a window ending on that day.

    Args:
        metric: The health metric to retrieve. Options:
                - "sleep"        : Sleep duration, stages, score, overnight HRV,
                                   SpO2, respiration, stress and restlessness.
                - "hrv"          : HRV status, weekly and last-night averages, baseline, feedback, training guidance and readings count.
                - "stress"       : Average and peak stress levels.
                - "body_battery" : Body battery charge/drain and current level.
                - "spo2"         : Blood oxygen saturation (average, lowest, latest).
                - "respiration"  : Respiration rate (average, min, max).
                - "intensity"    : Weekly intensity minutes vs. goal (moderate + vigorous).
                - "steps"        : Daily step count vs. goal, floors climbed, and resting HR.
                - "lifestyle"    : Garmin lifestyle-log completion counts and tracked items.
                                   Garmin exposes counts and item definitions here, not the
                                   logged quantities.
                - "all"          : All of the above combined (default).
        date: Last day of the window in YYYY-MM-DD format. Defaults to today.
        days: Window length in days, 1 to 14. With 1 (the default) the
            single-day shape is returned unchanged; with more, the result is
            `{"start", "end", "count", "days": [...]}` with one single-day
            result per day, oldest first. Each day costs one request per
            metric, so the cap keeps a wide `all` window bounded.
        start_date: Start of an explicit inclusive YYYY-MM-DD range. Must be
            paired with `end_date`; when either bound is supplied, `date` and
            `days` are ignored. Ranges are capped at 31 days and always use
            the `{"start", "end", "count", "days": [...]}` window shape.
        end_date: End of the explicit inclusive YYYY-MM-DD range.
    """
    if start_date is not None or end_date is not None:
        return _health_for_range(metric, start_date, end_date)
    if not 1 <= days <= 14:
        return {"error": f"Invalid days {days}: expected between 1 and 14."}

    client = get_client()
    end = date if date is not None else account_today(client)

    if days == 1:
        return _health_for_day(client, metric, end)

    try:
        end_day = _date.fromisoformat(end)
    except ValueError:
        return {"error": f"Invalid date {date!r}: expected YYYY-MM-DD."}

    window = [
        _health_for_day(client, metric, (end_day - _timedelta(days=offset)).isoformat())
        for offset in range(days - 1, -1, -1)
    ]
    return {"start": window[0]["date"], "end": end, "count": days, "days": window}


def _health_for_range(metric: str, start_date: str | None, end_date: str | None) -> dict:
    if start_date is None or end_date is None:
        return {"error": "start_date and end_date must be provided together."}
    try:
        first_day = _date.fromisoformat(start_date)
        last_day = _date.fromisoformat(end_date)
    except ValueError:
        return {"error": f"Invalid date range {start_date!r}..{end_date!r}: expected YYYY-MM-DD."}
    if first_day > last_day:
        return {"error": f"Invalid date range: start_date {start_date} is after end_date {end_date}."}
    span = (last_day - first_day).days + 1
    if span > 31:
        return {"error": f"Invalid date range: {span} days exceeds the 31-day limit."}

    client = get_client()
    window = [
        _health_for_day(client, metric, (first_day + _timedelta(days=offset)).isoformat())
        for offset in range(span)
    ]
    return {"start": start_date, "end": end_date, "count": span, "days": window}


def get_morning_status(date: str | None = None) -> dict:
    """One-call morning recovery snapshot: sleep, HRV, readiness, HR and battery.

    Combines the sleep, HRV, body-battery and resting-HR readings already used
    by `garmin_health` with the latest training-readiness entry for `date`
    (defaults to the account's today). Each section keeps its own `error`
    payload if its upstream request fails; `readiness` is null when Garmin has
    no entry for the day.
    """
    client = get_client()
    day = date if date is not None else account_today(client)
    try:
        _date.fromisoformat(day)
    except ValueError:
        return {"error": f"Invalid date {date!r}: expected YYYY-MM-DD."}

    sleep = _health_for_day(client, "sleep", day).get("sleep")
    hrv = _health_for_day(client, "hrv", day).get("hrv")
    body_battery = _health_for_day(client, "body_battery", day).get("body_battery")
    daily = _health_for_day(client, "steps", day).get("daily_summary") or {}

    readiness: Any
    try:
        entries = client.get_training_readiness(day)
    except Exception as e:
        readiness = {"error": str(e)}
    else:
        candidates = [entry for entry in as_list(entries) if isinstance(entry, dict)]
        if not candidates:
            readiness = None
        else:
            latest = max(candidates, key=lambda entry: entry.get("timestampLocal") or entry.get("timestamp") or "")
            recovery = latest.get("recoveryTime")
            readiness = {
                "date": latest.get("calendarDate") or day,
                "score": latest.get("score"),
                "level": latest.get("level"),
                "feedback": latest.get("feedbackLong") or latest.get("feedbackShort"),
                "sleep_score": latest.get("sleepScore"),
                "recovery_time_h": (
                    round(recovery / 60, 1)
                    if isinstance(recovery, (int, float)) and not isinstance(recovery, bool)
                    else None
                ),
                "acute_load": latest.get("acuteLoad"),
                "hrv_weekly_average": latest.get("hrvWeeklyAverage"),
            }

    resting_hr = sleep.get("resting_hr") if isinstance(sleep, dict) else None
    if resting_hr is None:
        resting_hr = daily.get("resting_hr")
    return {
        "date": day,
        "sleep": sleep,
        "hrv": hrv,
        "readiness": readiness,
        "resting_hr": resting_hr,
        "body_battery": body_battery,
    }


def get_acclimation(date: str | None = None, days: int = 7) -> dict:
    """Heat and altitude acclimation, plus a compact SpO2 acclimation summary.

    `date` is the last day of the window (defaults to the account's today) and
    `days` is 1..30 (default 7). The latest acclimation snapshot supplies heat
    percentage, altitude acclimation and their trends/dates; the range stats
    supply the overall SpO2 average and daily averages. Each section is
    isolated so one failing upstream call does not drop the other.
    """
    if not 1 <= days <= 30:
        return {"error": f"Invalid days {days}: expected between 1 and 30."}

    client = get_client()
    end = date if date is not None else account_today(client)
    try:
        end_day = _date.fromisoformat(end)
    except ValueError:
        return {"error": f"Invalid date {date!r}: expected YYYY-MM-DD."}
    first = (end_day - _timedelta(days=days - 1)).isoformat()

    result: dict[str, Any] = {"start": first, "end": end}
    try:
        raw = as_dict(client.get_heat_altitude_acclimation(end))
        result["acclimation"] = {
            "date": raw.get("calendarDate"),
            "heat": {
                "acclimation_pct": get_first(raw, "heatAcclimationPercentage", "heatAcclimation"),
                "previous_pct": get_first(raw, "previousHeatAcclimationPercentage", "previousHeatAcclimation"),
                "trend": raw.get("heatTrend"),
                "acclimated_since": raw.get("heatAcclimationDate"),
                "previous_date": raw.get("previousHeatAcclimationDate"),
            },
            "altitude": {
                "acclimation": raw.get("altitudeAcclimation"),
                "previous": raw.get("previousAltitudeAcclimation"),
                "trend": raw.get("altitudeTrend"),
                "acclimated_since": raw.get("altitudeAcclimationDate"),
                "previous_date": raw.get("previousAltitudeAcclimationDate"),
                "current_altitude_m": raw.get("currentAltitude"),
                "previous_altitude_m": raw.get("previousAltitude"),
                "local_timestamp": raw.get("altitudeAcclimationLocalTimestamp"),
            },
        }
    except Exception as e:
        result["acclimation"] = {"error": str(e)}

    try:
        stats = as_dict(client.get_acclimation_stats(first, end))
        daily = [
            {"date": row[0], "avg": row[1]}
            for row in as_list(stats.get("spo2DailyAverageArray"))
            if isinstance(row, list) and len(row) >= 2
        ]
        result["spo2"] = {
            "overall_average": stats.get("overallSpo2Average"),
            "daily_averages": daily,
        }
    except Exception as e:
        result["spo2"] = {"error": str(e)}
    return result


def _hrv_health(data: Any, date: str) -> dict[str, Any]:
    """Shape the shared HRV summary for `garmin_health(metric="hrv")`."""
    summary = summarize_hrv(data, date)
    if summary.get("status") == "NO_DATA":
        return {
            "date": summary.get("date", date),
            "status": "NO_DATA",
            "weekly_avg": None,
            "last_night_avg": None,
            "message": summary.get("message"),
        }
    return {
        "date": summary["date"],
        "status": summary["status"],
        "weekly_avg": summary["weekly_avg_ms"],
        "last_night_avg": summary["last_night_avg_ms"],
        "last_night_5min_high_ms": summary["last_night_5min_high_ms"],
        "baseline": summary["baseline"],
        "feedback_phrase": summary["feedback_phrase"],
        "training_guidance": summary["training_guidance"],
        "readings_sample_count": summary["readings_sample_count"],
    }


def _health_for_day(client: Any, metric: str, date: str) -> dict[str, Any]:

    # Annotated: the initial {"date": str} alone would infer dict[str, str], but every
    # branch below assigns a nested dict, so mypy rejects the whole function without this.
    result: dict[str, Any] = {"date": date}

    if metric in ("sleep", "all"):
        try:
            sleep_raw = as_dict(client.get_sleep_data(date))
            # 数据在 dailySleepDTO 子对象中
            sleep = as_dict(sleep_raw.get("dailySleepDTO"))
            # 睡眠分数可能在 sleepScore 或 sleepScores.overall.value 中
            scores = as_dict(sleep.get("sleepScores"))
            overall = as_dict(scores.get("overall"))
            score = sleep.get("sleepScore") if sleep.get("sleepScore") is not None else overall.get("value")

            detail: dict[str, Any] = {
                "score": score,
                "score_quality": overall.get("qualifierKey"),
                "duration_min": _stage_minutes(sleep, "sleepTimeInMinutes", "sleepTimeSeconds"),
                "deep_min": _stage_minutes(sleep, "deepSleepMinutes", "deepSleepSeconds"),
                "light_min": _stage_minutes(sleep, "lightSleepMinutes", "lightSleepSeconds"),
                "rem_min": _stage_minutes(sleep, "remSleepMinutes", "remSleepSeconds"),
                "awake_min": _stage_minutes(sleep, "awakeSleepMinutes", "awakeSleepSeconds"),
                "awake_count": get_first(sleep, "awakeCount", "awake"),
                "sleep_start_local": sleep.get("sleepStartTimestampLocal"),
                "sleep_end_local": sleep.get("sleepEndTimestampLocal"),
                "avg_spo2": sleep.get("averageSpO2Value"),
                "lowest_spo2": sleep.get("lowestSpO2Value"),
                "avg_respiration": sleep.get("averageRespirationValue"),
                "lowest_respiration": sleep.get("lowestRespirationValue"),
                "highest_respiration": sleep.get("highestRespirationValue"),
                "avg_stress": sleep.get("avgSleepStress"),
                "restless_moments": sleep_raw.get("restlessMomentsCount"),
                "avg_overnight_hrv": sleep_raw.get("avgOvernightHrv"),
                "hrv_status": sleep_raw.get("hrvStatus"),
                "body_battery_change": sleep_raw.get("bodyBatteryChange"),
                "resting_hr": sleep_raw.get("restingHeartRate"),
            }

            components = {
                key: {
                    "qualifier": as_dict(scores.get(key)).get("qualifierKey"),
                    "value": as_dict(scores.get(key)).get("value"),
                }
                for key in (
                    "deepPercentage",
                    "remPercentage",
                    "lightPercentage",
                    "restlessness",
                    "stress",
                    "awakeCount",
                    "totalDuration",
                )
                if as_dict(scores.get(key))
            }
            if components:
                detail["score_components"] = components

            result["sleep"] = detail
        except Exception as e:
            result["sleep"] = {"error": str(e)}

    if metric in ("lifestyle", "all"):
        try:
            raw = as_dict(client.get_lifestyle_logging_data(date))
            items = [
                {
                    "name": item.get("name"),
                    "category": item.get("category"),
                    "measurement_type": item.get("measurementType"),
                    "sleep_related": item.get("sleepRelated"),
                }
                for item in as_list(raw.get("dailyLogsReport"))
                if isinstance(item, dict)
            ]
            stats = [item for item in as_list(raw.get("completionStats")) if isinstance(item, dict)]
            today_stats = next(
                (item for item in stats if item.get("calendarDate") == date),
                None,
            )
            result["lifestyle"] = {
                "date": date,
                "tracked": today_stats.get("totalTracking") if today_stats else len(items),
                "completed": today_stats.get("completedTracking") if today_stats else None,
                "items": items,
                "completion_stats": [
                    {
                        "date": item.get("calendarDate"),
                        "completed": item.get("completedTracking"),
                        "tracked": item.get("totalTracking"),
                    }
                    for item in stats
                ],
            }
        except Exception as e:
            result["lifestyle"] = {"error": str(e)}

    if metric in ("hrv", "all"):
        try:
            result["hrv"] = _hrv_health(client.get_hrv_data(date), date)
        except Exception as e:
            result["hrv"] = {"error": str(e)}

    if metric in ("stress", "all"):
        try:
            stress = client.get_stress_data(date)
            result["stress"] = {
                "avg_level": get_first(stress, "avgStressLevel", "average"),
                "max_level": get_first(stress, "maxStressLevel", "max"),
                "rest_stress": get_first(stress, "restStressLevel", "rest"),
            }
        except Exception as e:
            result["stress"] = {"error": str(e)}

    if metric in ("body_battery", "all"):
        try:
            bb_raw = client.get_body_battery(date)
            # Body Battery 可能是列表，取第一项
            bb = bb_raw[0] if isinstance(bb_raw, list) and bb_raw else bb_raw
            if not isinstance(bb, dict):
                bb = {}

            # 提取最后电量：从 bodyBatteryValuesArray 或 bodyBatteryValues
            values = get_first(bb, "bodyBatteryValuesArray", "bodyBatteryValues") or []
            last_level = None
            if values and isinstance(values[-1], (list, tuple)) and len(values[-1]) >= 2:
                last_level = values[-1][1]
            elif values and isinstance(values[-1], dict):
                last_level = values[-1].get("bodyBatteryLevel")

            result["body_battery"] = {
                "last_level": get_first(bb, "bodyBatteryMostRecentValue") or last_level,
                "charged": get_first(bb, "bodyBatteryChargedValue", "charged"),
                "drained": get_first(bb, "bodyBatteryDrainedValue", "drained"),
            }
        except Exception as e:
            result["body_battery"] = {"error": str(e)}

    if metric in ("spo2", "all"):
        try:
            spo2 = client.get_spo2_data(date)
            result["spo2"] = {
                "avg": spo2.get("averageSpO2"),
                "min": spo2.get("lowestSpO2"),
                "latest": spo2.get("latestSpO2"),
                "avg_7d": round(spo2.get("lastSevenDaysAvgSpO2", 0), 1) if spo2.get("lastSevenDaysAvgSpO2") else None,
            }
        except Exception as e:
            result["spo2"] = {"error": str(e)}

    if metric in ("respiration", "all"):
        try:
            resp = client.get_respiration_data(date)
            result["respiration"] = {
                "avg": resp.get("avgWakingRespirationValue"),
                "min": resp.get("lowestRespirationValue"),
                "max": resp.get("highestRespirationValue"),
            }
        except Exception as e:
            result["respiration"] = {"error": str(e)}

    if metric in ("intensity", "all"):
        try:
            im = client.get_intensity_minutes_data(date)
            result["intensity"] = {
                "weekly_total": im.get("weeklyTotal"),
                "weekly_goal": im.get("weekGoal"),
                "weekly_vigorous": im.get("weeklyVigorous"),
                "weekly_moderate": im.get("weeklyModerate"),
            }
        except Exception as e:
            result["intensity"] = {"error": str(e)}

    if metric == "all":
        try:
            profile = client.get_user_profile()
            result["vo2max"] = as_dict(profile.get("userData")).get("vo2MaxRunning")
        except Exception:
            pass

    # 基础日常指标 (步数, 楼层, 静息心率)
    if metric in ("steps", "all"):
        try:
            summary = client.get_user_summary(date)
            result["daily_summary"] = {
                "steps": summary.get("totalSteps"),
                "step_goal": summary.get("dailyStepGoal"),
                "floors": summary.get("floorsAscended"),
                "floor_goal": summary.get("userFloorsAscendedGoal"),
                "resting_hr": summary.get("restingHeartRate"),
            }
        except Exception:
            pass

    return result
