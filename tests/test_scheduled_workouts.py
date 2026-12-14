"""Tests for reading back the workouts already on the Garmin calendar.

The write tools could put a workout on the calendar with no way to read it back,
so a session could not confirm what was scheduled or avoid adding a duplicate.
"""

from __future__ import annotations

import datetime
from unittest.mock import MagicMock

from garmin_mcp_lite.tools.training import list_scheduled_workouts


def _detail(workout_id: int, name: str) -> dict:
    return {
        "workoutId": workout_id,
        "workoutName": name,
        "sportType": {"sportTypeKey": "running"},
        "estimatedDurationInSecs": 2700,
        "description": "Steady effort.",
        "workoutSegments": [
            {
                "workoutSteps": [
                    {
                        "stepOrder": 1,
                        "targetType": {"workoutTargetTypeKey": "pace"},
                        "targetValueOne": 5.5,
                        "targetValueTwo": 6.5,
                        "targetValueUnit": "min/km",
                    }
                ]
            }
        ],
    }


class TestWindow:
    def test_defaults_to_the_account_day_plus_two_weeks(self) -> None:
        result = list_scheduled_workouts()
        today = datetime.datetime.now().date()
        assert result["start"] == today.isoformat()
        assert result["end"] == (today + datetime.timedelta(days=13)).isoformat()

    def test_start_moves_the_window(self) -> None:
        result = list_scheduled_workouts(days=7, start="2026-06-19")
        assert result["start"] == "2026-06-19"
        assert result["end"] == "2026-06-25"

    def test_days_shorter_than_one_still_covers_a_day(self) -> None:
        result = list_scheduled_workouts(days=0, start="2026-06-19")
        assert result["end"] == "2026-06-19"

    def test_bad_start_is_refused(self) -> None:
        assert "error" in list_scheduled_workouts(start="19/06/2026")

    def test_endpoint_failure_becomes_an_error(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workouts_by_period.side_effect = RuntimeError("boom")
        assert list_scheduled_workouts() == {"error": "boom"}


class TestEntries:
    def test_only_workout_entries_are_listed(self) -> None:
        # The same calendar carries notes and goal markers.
        result = list_scheduled_workouts()
        assert result["count"] == 2
        assert [w["workout_id"] for w in result["workouts"]] == [999, 1000]

    def test_workouts_are_sorted_by_day(self) -> None:
        result = list_scheduled_workouts()
        assert [w["date"] for w in result["workouts"]] == ["2026-06-19", "2026-06-22"]

    def test_detail_is_merged_into_the_calendar_entry(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_workout_by_id.side_effect = lambda wid: _detail(wid, f"Workout {wid}")
        first = list_scheduled_workouts()["workouts"][0]
        assert first["name"] == "Workout 999"
        assert first["sport"] == "running"
        assert first["duration_min"] == 45
        assert first["description"] == "Steady effort."
        assert first["target"]["steps"][0]["unit"] == "min/km"

    def test_schedule_id_is_the_workout_schedule_id(self) -> None:
        # The calendar entry id (5001) is a different id and cannot unschedule;
        # only workoutScheduleId can, so it must not be shadowed by the item id.
        first = list_scheduled_workouts()["workouts"][0]
        assert first["schedule_id"] == 7001
        assert first["calendar_item_id"] == 5001

    def test_unusable_id_is_null_and_explained(self) -> None:
        # Entry 1000 carries no workoutScheduleId: report null plus the note
        # rather than a calendar id that would 404 in delete_workout.
        result = list_scheduled_workouts()
        second = result["workouts"][1]
        assert second["schedule_id"] is None
        assert second["calendar_item_id"] == 5002
        assert "calendar_item_id" in result["schedule_id_note"]

    def test_a_wrapped_calendar_payload_is_unwrapped(self, mock_get_client: MagicMock) -> None:
        # The monthly endpoint answers with {"calendarItems": [...]}; the period
        # endpoint answers with a bare list. Accept both rather than depend on
        # which one the installed client returns.
        mock_get_client.get_scheduled_workouts_by_period.return_value = {
            "calendarItems": [
                {"date": "2026-06-19", "itemType": "workout", "workoutId": 999, "id": 1, "title": "Run"},
            ]
        }
        assert list_scheduled_workouts()["count"] == 1

    def test_non_mapping_entries_are_skipped(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workouts_by_period.return_value = [
            None,
            "junk",
            {"date": "2026-06-19", "itemType": "workout", "workoutId": 999, "id": 1, "title": "Run"},
        ]
        result = list_scheduled_workouts()
        assert result["count"] == 1
        assert result["workouts"][0]["workout_id"] == 999

    def test_a_workout_that_no_longer_loads_still_lists(self, mock_get_client: MagicMock) -> None:
        # A scheduled workout can be deleted while still on the calendar; the
        # rest of the window must not disappear with it.
        mock_get_client.get_workout_by_id.side_effect = RuntimeError("gone")
        first = list_scheduled_workouts()["workouts"][0]
        assert first["name"] == "Easy Recovery Run"
        assert first["sport"] == "running"
        assert first["duration_min"] is None
        assert first["target"] == {"steps": []}
