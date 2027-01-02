from __future__ import annotations

import datetime

from garmin_mcp_lite.tools.health import get_acclimation, get_health_data, get_morning_status


class TestGetHealthData:
    def test_returns_sleep(self) -> None:
        result = get_health_data(metric="sleep")
        assert result["sleep"]["score"] == 78
        assert result["sleep"]["duration_min"] == 420

    def test_sleep_includes_detailed_recovery_context(self) -> None:
        sleep = get_health_data(metric="sleep")["sleep"]
        assert sleep["score_quality"] == "FAIR"
        assert sleep["light_min"] == 200
        assert sleep["rem_min"] == 105
        assert sleep["awake_min"] == 21
        assert sleep["avg_spo2"] == 96.0
        assert sleep["avg_stress"] == 18
        assert sleep["avg_overnight_hrv"] == 52.0
        assert sleep["restless_moments"] == 6
        assert sleep["sleep_start_local"] == "2026-06-17T23:00:00.0"
        assert sleep["score_components"]["deepPercentage"] == {
            "value": 22,
            "qualifier": "EXCELLENT",
        }

    def test_sleep_prefers_explicit_minute_fields(self, mock_get_client) -> None:
        mock_get_client.get_sleep_data.return_value["dailySleepDTO"]["sleepTimeInMinutes"] = 420

        result = get_health_data(metric="sleep")

        assert result["sleep"]["duration_min"] == 420

    def test_lifestyle_reports_upstream_errors(self, mock_get_client) -> None:
        mock_get_client.get_lifestyle_logging_data.side_effect = Exception("boom")

        result = get_health_data(metric="lifestyle")

        assert result["lifestyle"]["error"] == "boom"

    def test_returns_lifestyle(self) -> None:
        lifestyle = get_health_data(metric="lifestyle", date="2026-11-27")["lifestyle"]
        assert lifestyle["tracked"] == 15
        assert lifestyle["completed"] == 1
        assert lifestyle["items"][2] == {
            "name": "Screens Before Bed",
            "category": "SLEEP_RELATED",
            "measurement_type": "NONE",
            "sleep_related": True,
        }
        assert len(lifestyle["completion_stats"]) == 2

    def test_returns_hrv(self) -> None:
        result = get_health_data(metric="hrv")
        assert result["hrv"]["weekly_avg"] == 52.3
        assert result["hrv"]["status"] == "BALANCED"
        assert result["hrv"]["last_night_avg"] == 48.0
        assert result["hrv"]["last_night_5min_high_ms"] == 64
        assert result["hrv"]["baseline"] == {
            "balanced_low": 50,
            "balanced_upper": 66,
            "range_ms": "50 - 66 ms",
        }
        assert result["hrv"]["feedback_phrase"] == "HRV_BALANCED"
        assert "良好" in result["hrv"]["training_guidance"]
        assert result["hrv"]["readings_sample_count"] == 1

    def test_hrv_without_summary_explains_no_data(self, mock_get_client) -> None:
        mock_get_client.get_hrv_data.return_value = {}

        result = get_health_data(metric="hrv", date="2026-11-05")

        assert result["hrv"]["status"] == "NO_DATA"
        assert result["hrv"]["weekly_avg"] is None
        assert result["hrv"]["last_night_avg"] is None
        assert "No HRV summary" in result["hrv"]["message"]

    def test_returns_stress(self) -> None:
        result = get_health_data(metric="stress")
        assert result["stress"]["avg_level"] == 35

    def test_returns_body_battery(self) -> None:
        result = get_health_data(metric="body_battery")
        assert result["body_battery"]["last_level"] == 65

    def test_returns_spo2(self) -> None:
        result = get_health_data(metric="spo2")
        assert result["spo2"]["avg"] == 97.0

    def test_returns_respiration(self) -> None:
        result = get_health_data(metric="respiration")
        assert result["respiration"]["avg"] == 14.2

    def test_returns_intensity(self) -> None:
        result = get_health_data(metric="intensity")
        assert result["intensity"]["weekly_total"] == 320

    def test_returns_steps(self) -> None:
        result = get_health_data(metric="steps")
        assert result["daily_summary"]["steps"] == 8542

    def test_returns_all(self) -> None:
        result = get_health_data(metric="all")
        assert "sleep" in result
        assert "hrv" in result
        assert "stress" in result
        assert "body_battery" in result
        assert "lifestyle" in result

    def test_days_window_returns_each_day_oldest_first(self) -> None:
        result = get_health_data(metric="hrv", date="2026-12-15", days=3)
        assert result["start"] == "2026-12-13"
        assert result["end"] == "2026-12-15"
        assert result["count"] == 3
        assert [day["date"] for day in result["days"]] == [
            "2026-12-13",
            "2026-12-14",
            "2026-12-15",
        ]
        assert result["days"][0]["hrv"]["weekly_avg"] == 52.3

    def test_single_day_shape_is_unchanged_with_days_one(self) -> None:
        # days=1 keeps the flat shape existing callers parse.
        result = get_health_data(metric="steps", date="2026-12-15", days=1)
        assert result["date"] == "2026-12-15"
        assert "days" not in result
        assert result["daily_summary"]["steps"] == 8542

    def test_days_outside_the_cap_are_refused(self) -> None:
        assert "error" in get_health_data(days=0)
        assert "error" in get_health_data(days=15)
        assert "error" in get_health_data(date="2026-12-15", days=-1)

    def test_invalid_date_is_refused(self) -> None:
        assert "error" in get_health_data(date="15/12/2026", days=3)

    def test_explicit_range_returns_oldest_first_window(self, mock_get_client) -> None:
        result = get_health_data(metric="hrv", start_date="2026-12-13", end_date="2026-12-15")

        assert result["start"] == "2026-12-13"
        assert result["end"] == "2026-12-15"
        assert result["count"] == 3
        assert [day["date"] for day in result["days"]] == [
            "2026-12-13",
            "2026-12-14",
            "2026-12-15",
        ]
        assert result["days"][0]["hrv"]["weekly_avg"] == 52.3
        assert mock_get_client.get_hrv_data.call_count == 3

    def test_single_day_explicit_range_keeps_range_shape(self) -> None:
        result = get_health_data(metric="steps", start_date="2026-12-15", end_date="2026-12-15")

        assert result["count"] == 1
        assert result["days"][0]["date"] == "2026-12-15"
        assert "date" not in result

    def test_range_requires_both_bounds(self, mock_get_client) -> None:
        missing_end = get_health_data(metric="hrv", start_date="2026-12-13")
        missing_start = get_health_data(metric="hrv", end_date="2026-12-15")

        assert "start_date and end_date" in missing_end["error"]
        assert "start_date and end_date" in missing_start["error"]
        mock_get_client.get_hrv_data.assert_not_called()

    def test_range_rejects_bad_dates_and_reversed_order(self, mock_get_client) -> None:
        assert "error" in get_health_data(metric="hrv", start_date="13/12/2026", end_date="2026-12-15")
        assert "error" in get_health_data(metric="hrv", start_date="2026-12-15", end_date="2026-12-13")
        mock_get_client.get_hrv_data.assert_not_called()

    def test_range_is_capped_at_31_days(self, mock_get_client) -> None:
        result = get_health_data(metric="hrv", start_date="2026-12-01", end_date="2027-01-01")

        assert "31" in result["error"]
        mock_get_client.get_hrv_data.assert_not_called()


class TestMorningStatus:
    def test_combines_sleep_hrv_readiness_and_body_battery(self) -> None:
        result = get_morning_status(date="2026-06-18")

        assert result["date"] == "2026-06-18"
        assert result["sleep"]["score"] == 78
        assert result["hrv"]["status"] == "BALANCED"
        assert result["hrv"]["baseline"]["balanced_low"] == 50
        assert "良好" in result["hrv"]["training_guidance"]
        assert result["body_battery"]["last_level"] == 65
        assert result["resting_hr"] == 45
        assert result["readiness"]["score"] == 85
        assert result["readiness"]["date"] == "2026-06-18"
        assert result["readiness"]["recovery_time_h"] == 12.0

    def test_defaults_to_account_today(self, mock_get_client) -> None:
        result = get_morning_status()

        assert result["date"] == mock_get_client.today.return_value.isoformat()

    def test_readiness_picks_most_recent_and_falls_back_to_short_feedback(self, mock_get_client) -> None:
        mock_get_client.get_training_readiness.return_value = [
            {
                "score": 60,
                "timestampLocal": "2026-06-18T05:00:00",
                "recoveryTime": "n/a",
            },
            {
                "score": 85,
                "level": "HIGH",
                "feedbackShort": "READY",
                "timestampLocal": "2026-06-18T08:00:00",
                "recoveryTime": 720,
                "acuteLoad": 280,
                "hrvWeeklyAverage": 52,
                "sleepScore": 82,
            },
        ]

        result = get_morning_status(date="2026-06-18")

        assert result["readiness"] == {
            "date": "2026-06-18",
            "score": 85,
            "level": "HIGH",
            "feedback": "READY",
            "sleep_score": 82,
            "recovery_time_h": 12.0,
            "acute_load": 280,
            "hrv_weekly_average": 52,
        }

    def test_readiness_without_entries_is_null(self, mock_get_client) -> None:
        mock_get_client.get_training_readiness.return_value = []

        assert get_morning_status(date="2026-06-18")["readiness"] is None

    def test_readiness_error_is_isolated(self, mock_get_client) -> None:
        mock_get_client.get_training_readiness.side_effect = RuntimeError("readiness down")

        result = get_morning_status(date="2026-06-18")

        assert result["readiness"] == {"error": "readiness down"}
        assert result["sleep"]["score"] == 78

    def test_resting_hr_falls_back_to_daily_summary(self, mock_get_client) -> None:
        mock_get_client.get_sleep_data.return_value["restingHeartRate"] = None

        assert get_morning_status(date="2026-06-18")["resting_hr"] == 52

    def test_invalid_date_is_refused(self, mock_get_client) -> None:
        assert "error" in get_morning_status(date="18/06/2026")
        mock_get_client.get_sleep_data.assert_not_called()
        mock_get_client.get_training_readiness.assert_not_called()


class TestAcclimation:
    def test_returns_latest_acclimation_and_spo2_daily_averages(self, mock_get_client) -> None:
        mock_get_client.get_heat_altitude_acclimation.return_value = {
            "calendarDate": "2027-01-02",
            "altitudeAcclimationDate": "2027-01-02",
            "previousAltitudeAcclimationDate": "2027-01-02",
            "heatAcclimationDate": "2027-01-02",
            "previousHeatAcclimationDate": "2027-01-01",
            "heatAcclimationPercentage": 37,
            "previousHeatAcclimationPercentage": 35,
            "heatTrend": "INCREASING",
            "altitudeAcclimation": 12,
            "previousAltitudeAcclimation": 10,
            "altitudeTrend": "INCREASING",
            "currentAltitude": 1200,
            "previousAltitude": 1100,
            "altitudeAcclimationLocalTimestamp": "2027-01-02T12:02:37.0",
        }
        mock_get_client.get_acclimation_stats.return_value = {
            "overallSpo2Average": 93.0,
            "spo2DailyAverageArray": [
                ["2026-12-27", 92.0],
                ["2026-12-28", 93.0],
                None,
                ["bad"],
                ["2026-12-29"],
            ],
        }

        result = get_acclimation(date="2027-01-02", days=7)

        mock_get_client.get_heat_altitude_acclimation.assert_called_once_with("2027-01-02")
        mock_get_client.get_acclimation_stats.assert_called_once_with("2026-12-27", "2027-01-02")
        assert result == {
            "start": "2026-12-27",
            "end": "2027-01-02",
            "acclimation": {
                "date": "2027-01-02",
                "heat": {
                    "acclimation_pct": 37,
                    "previous_pct": 35,
                    "trend": "INCREASING",
                    "acclimated_since": "2027-01-02",
                    "previous_date": "2027-01-01",
                },
                "altitude": {
                    "acclimation": 12,
                    "previous": 10,
                    "trend": "INCREASING",
                    "acclimated_since": "2027-01-02",
                    "previous_date": "2027-01-02",
                    "current_altitude_m": 1200,
                    "previous_altitude_m": 1100,
                    "local_timestamp": "2027-01-02T12:02:37.0",
                },
            },
            "spo2": {
                "overall_average": 93.0,
                "daily_averages": [
                    {"date": "2026-12-27", "avg": 92.0},
                    {"date": "2026-12-28", "avg": 93.0},
                ],
            },
        }

    def test_defaults_to_account_today_and_accepts_legacy_heat_key(self, mock_get_client) -> None:
        mock_get_client.get_heat_altitude_acclimation.return_value = {
            "calendarDate": "2026-06-18",
            "heatAcclimation": 44,
        }
        mock_get_client.get_acclimation_stats.return_value = {}

        result = get_acclimation()

        today = mock_get_client.today.return_value.isoformat()
        start = (mock_get_client.today.return_value - datetime.timedelta(days=6)).isoformat()
        mock_get_client.get_heat_altitude_acclimation.assert_called_once_with(today)
        mock_get_client.get_acclimation_stats.assert_called_once_with(start, today)
        assert result["start"] == start
        assert result["end"] == today
        assert result["acclimation"]["heat"]["acclimation_pct"] == 44
        assert result["spo2"] == {"overall_average": None, "daily_averages": []}

    def test_upstream_errors_are_isolated(self, mock_get_client) -> None:
        mock_get_client.get_heat_altitude_acclimation.side_effect = RuntimeError("heat down")
        mock_get_client.get_acclimation_stats.side_effect = RuntimeError("stats down")

        result = get_acclimation(date="2027-01-02")

        assert result["acclimation"] == {"error": "heat down"}
        assert result["spo2"] == {"error": "stats down"}

    def test_invalid_inputs_are_refused(self, mock_get_client) -> None:
        assert "error" in get_acclimation(days=0)
        assert "error" in get_acclimation(days=31)
        assert "error" in get_acclimation(date="02/01/2027")
        mock_get_client.get_heat_altitude_acclimation.assert_not_called()
