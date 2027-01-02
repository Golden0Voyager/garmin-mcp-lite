"""Tests for the window-level trend tools."""

from __future__ import annotations

import datetime
from unittest.mock import MagicMock

import pytest

from garmin_mcp_lite.tools.trends import (
    _window,
    performance_trend,
    training_load_activities,
    training_load_trend,
)


def _today() -> datetime.date:
    return datetime.datetime.now().date()


def _status(calendar_date: str | None, acute: float = 280, chronic: float = 636) -> dict:
    entry: dict = {
        "primaryTrainingDevice": True,
        "acuteTrainingLoadDTO": {
            "dailyTrainingLoadAcute": acute,
            "dailyTrainingLoadChronic": chronic,
            "dailyAcuteChronicWorkloadRatio": 0.9,
            "acwrStatus": "OPTIMAL",
        },
    }
    if calendar_date is not None:
        entry["calendarDate"] = calendar_date
    return {"mostRecentTrainingStatus": {"latestTrainingStatusData": {"dev1": entry}}}


class TestWindow:
    def test_ends_today_by_default(self) -> None:
        first, last = _window(28, None, _today().isoformat())
        assert last == _today().isoformat()
        assert first == (_today() - datetime.timedelta(days=27)).isoformat()

    def test_end_can_be_moved(self) -> None:
        assert _window(7, "2026-06-30", "2026-12-14") == ("2026-06-24", "2026-06-30")

    @pytest.mark.parametrize("days", [0, 91])
    def test_impossible_spans_are_refused(self, days: int) -> None:
        with pytest.raises(ValueError, match="days is"):
            _window(days, None, "2026-06-30")


class TestTrainingLoadTrend:
    def test_each_day_carries_the_garmin_loads(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_training_status.side_effect = lambda day: _status(day)
        result = training_load_trend(days=7)
        assert result["days_with_data"] == 7
        assert result["latest"]["chronic"] == 636
        assert result["latest"]["acwr_status"] == "OPTIMAL"
        assert len(result["series"]) == 7

    def test_a_record_carried_forward_is_not_relabelled(self, mock_get_client: MagicMock) -> None:
        # Garmin answers a per-day request with the latest record it has; keeping
        # it would report an older day's load as today's.
        mock_get_client.get_training_status.side_effect = lambda day: _status("2026-06-01")
        result = training_load_trend(days=3, end="2026-06-30")
        assert result == {"start": "2026-06-28", "end": "2026-06-30", "days_with_data": 0, "series": []}

    def test_a_record_without_a_load_is_skipped(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_training_status.side_effect = lambda day: {
            "mostRecentTrainingStatus": {"latestTrainingStatusData": {"dev1": {"calendarDate": day}}}
        }
        assert training_load_trend(days=2, end="2026-06-30")["days_with_data"] == 0

    def test_a_failed_day_does_not_cost_the_series(self, mock_get_client: MagicMock) -> None:
        def flaky(day: str) -> dict:
            if day.endswith("29"):
                raise RuntimeError("rate limited")
            return _status(day)

        mock_get_client.get_training_status.side_effect = flaky
        result = training_load_trend(days=3, end="2026-06-30")
        assert result["days_with_data"] == 2

    def test_every_request_failing_is_an_error_not_an_empty_trend(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_training_status.side_effect = RuntimeError("token expired")
        assert training_load_trend(days=3) == {"error": "token expired"}

    def test_chronic_change_spans_the_window(self, mock_get_client: MagicMock) -> None:
        loads = {"2026-06-29": 600, "2026-06-30": 660}
        mock_get_client.get_training_status.side_effect = lambda day: _status(day, chronic=loads[day])
        assert training_load_trend(days=2, end="2026-06-30")["chronic_change"] == 60.0

    def test_an_impossible_window_is_an_error_payload(self, mock_get_client: MagicMock) -> None:
        assert "error" in training_load_trend(days=200)
        assert "error" in training_load_trend(end="30/06/2026")


class TestTrainingLoadActivities:
    def test_breaks_down_each_activity_with_normalized_fields(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_training_load_activities.return_value = [
            {
                "activityId": 2,
                "startLocal": "2026-06-30T07:00:00",
                "activityTrainingLoad": 62.377,
                "trainingEffectLabel": "AEROBIC_BASE",
                "trainingEffectLabelSrvrCalc": None,
            },
            {
                "activityId": 1,
                "startLocal": "2026-06-29T18:00:00",
                "activityTrainingLoad": 53.0307,
                "trainingEffectLabel": "ANAEROBIC_CAPACITY",
                "trainingEffectLabelSrvrCalc": "SERVER_LABEL",
            },
            None,
            {"activityId": 3, "startLocal": "2026-06-30T09:00:00"},
        ]

        result = training_load_activities(days=2, end="2026-06-30")

        mock_get_client.get_training_load_activities.assert_called_once_with("2026-06-29", "2026-06-30")
        assert result == {
            "start": "2026-06-29",
            "end": "2026-06-30",
            "activity_type": None,
            "count": 3,
            "total_load": 115.4,
            "activities": [
                {
                    "activity_id": 1,
                    "start_local": "2026-06-29T18:00:00",
                    "training_load": 53.0,
                    "training_effect_label": "SERVER_LABEL",
                },
                {
                    "activity_id": 2,
                    "start_local": "2026-06-30T07:00:00",
                    "training_load": 62.4,
                    "training_effect_label": "AEROBIC_BASE",
                },
                {
                    "activity_id": 3,
                    "start_local": "2026-06-30T09:00:00",
                    "training_load": None,
                    "training_effect_label": None,
                },
            ],
        }

    def test_activity_type_filter_is_passed_through(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_training_load_activities.return_value = []

        result = training_load_activities(days=1, end="2026-06-30", activity_type="running")

        mock_get_client.get_training_load_activities.assert_called_once_with(
            "2026-06-30", "2026-06-30", activitytype="running"
        )
        assert result["activity_type"] == "running"
        assert result["count"] == 0
        assert result["total_load"] == 0.0
        assert result["activities"] == []

    def test_upstream_error_is_returned(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_training_load_activities.side_effect = RuntimeError("loads down")

        assert training_load_activities(days=2) == {"error": "loads down"}

    def test_invalid_window_is_refused(self, mock_get_client: MagicMock) -> None:
        assert "error" in training_load_activities(days=0)
        assert "error" in training_load_activities(end="30/06/2026")
        mock_get_client.get_training_load_activities.assert_not_called()


class TestPerformanceTrend:
    def test_endurance_reports_the_level_label(self) -> None:
        endurance = performance_trend("endurance")["endurance"]
        assert endurance["latest"] == {"date": "2026-06-20", "score": 5400, "level": "trained"}
        assert [week["avg"] for week in endurance["series"]] == [5000, 5200]

    def test_hill_reads_the_period_average_and_sorts_the_days(self) -> None:
        hill = performance_trend("hill")["hill"]
        assert hill["avg"] == 62
        assert hill["latest"]["overall"] == 62
        assert [day["date"] for day in hill["series"]] == ["2026-06-15", "2026-06-22"]

    def test_running_tolerance_is_expressed_in_km(self) -> None:
        tolerance = performance_trend("running_tolerance")["running_tolerance"]
        assert tolerance["latest"] == {
            "date": "2026-06-22",
            "tolerance_km": 45.0,
            "acute_load_km": 40.0,
            "distance_km": 36.0,
        }

    def test_all_metrics_by_default(self) -> None:
        result = performance_trend()
        assert set(result) == {"start", "end", "endurance", "hill", "running_tolerance"}

    def test_one_failing_metric_leaves_the_others_intact(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_hill_score.side_effect = RuntimeError("no hill data")
        result = performance_trend()
        assert result["hill"] == {"error": "no hill data"}
        assert "latest" in result["endurance"]

    def test_a_window_past_the_cap_is_refused(self) -> None:
        assert "error" in performance_trend(weeks=14)

    def test_non_numeric_payload_values_become_null(self, mock_get_client: MagicMock) -> None:
        # Garmin sends strings where a number belongs when a metric has no value;
        # passing them on would have an agent compare "n/a" to a score.
        mock_get_client.get_endurance_score.return_value = {
            "avg": "n/a",
            "enduranceScoreDTO": {"classification": None, "overallScore": "n/a"},
        }
        endurance = performance_trend("endurance")["endurance"]
        assert endurance["avg"] is None
        assert endurance["latest"] == {"date": None, "score": None, "level": None}
