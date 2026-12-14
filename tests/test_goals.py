"""Tests for reading Garmin Connect goals and their progress."""

from __future__ import annotations

from unittest.mock import MagicMock

from garmin_mcp_lite.tools.goals import _goal, get_goals


class TestGoalShaping:
    def test_target_and_progress_stay_in_their_own_blocks(self) -> None:
        entry = _goal(
            {
                "id": 7,
                "name": "Monthly running distance",
                "distanceInMeters": 200000.0,
                "progress": {"percent": 42.5, "distanceInMeters": 85000.0},
            }
        )
        assert entry["target"] == {"distance_km": 200.0}
        assert entry["progress"] == {"percent": 42.5, "distance_km": 85.0}

    def test_other_units_are_formatted(self) -> None:
        entry = _goal(
            {
                "id": 8,
                "durationInSeconds": 5400,
                "numberOfActivities": 12,
                "progress": {"durationInSeconds": 1800},
            }
        )
        assert entry["target"] == {"duration": "1:30:00", "activities": 12}
        assert entry["progress"] == {"duration": "30:00"}

    def test_untracked_units_are_omitted_rather_than_nulled(self) -> None:
        # Garmin sends every unit key on every goal; an agent reading nulls
        # learns nothing and wastes context.
        entry = _goal({"id": 9, "name": "Race goal", "durationInSeconds": None})
        assert "target" not in entry
        assert "progress" not in entry

    def test_remaining_and_overage_are_reported(self) -> None:
        entry = _goal(
            {
                "id": 10,
                "remaining": {"percent": 57.5, "distanceInMeters": 115000.0, "days": 11},
                "overage": {"percent": 120.0},
            }
        )
        assert entry["remaining"] == {"percent": 57.5, "distance_km": 115.0, "days": 11}
        assert entry["overage"] == {"percent": 120.0}

    def test_a_distance_that_is_not_a_number_is_dropped(self) -> None:
        assert _goal({"id": 11, "distanceInMeters": "far"}) == {"id": 11}


class TestGetGoals:
    def test_lists_every_goal_with_its_identifier_fields(self) -> None:
        result = get_goals()
        assert result["status"] == "active"
        assert result["count"] == 2
        first = result["goals"][0]
        assert first["name"] == "Monthly running distance"
        assert first["activity_type"] == "running"
        assert first["period"] == "MONTHLY"
        assert first["end_date"] == "2026-06-30"

    def test_a_goal_without_progress_carries_no_progress_block(self) -> None:
        assert "progress" not in get_goals()["goals"][1]

    def test_status_is_passed_through(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_goals.return_value = []
        assert get_goals("past") == {"status": "past", "count": 0, "goals": []}

    def test_failure_becomes_an_error(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_goals.side_effect = RuntimeError("token expired")
        assert get_goals() == {"error": "token expired"}
