from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from garmin_mcp_lite.tools.workouts import (
    _build_target,
    _pace_to_speed,
    delete_workout,
    schedule_cycling_workout,
    schedule_running_workout,
    update_workout,
)


class TestPaceToSpeed:
    def test_valid_paces(self) -> None:
        # 5:00 /km -> 1000 / 300 = 3.333 m/s
        assert _pace_to_speed("5:00") == 3.333
        # 4:10 /km -> 1000 / 250 = 4.0 m/s
        assert _pace_to_speed("04:10") == 4.0
        # 3:20 /km -> 1000 / 200 = 5.0 m/s
        assert _pace_to_speed("3:20") == 5.0

    def test_invalid_paces(self) -> None:
        assert _pace_to_speed("") is None
        assert _pace_to_speed("abc") is None
        assert _pace_to_speed("a:b") is None
        assert _pace_to_speed("0:00") is None
        assert _pace_to_speed("1:2:3") is None
        assert _pace_to_speed(None) is None


class TestScheduleRunningWorkout:
    def test_steady_run_upload_and_schedule_success(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1001, "workoutName": "E 10K"}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}

        res = schedule_running_workout(
            name="E 10K",
            date="2026-11-10",
            description="Easy run",
            steady_km=10.0,
            pace_min="5:20",
            pace_max="5:35",
        )

        assert res["ok"] is True
        assert res["workout_id"] == 1001
        assert res["schedule_id"] == 2001
        assert res["steps_count"] == 1

        mock_get_client.upload_workout.assert_called_once()
        payload = mock_get_client.upload_workout.call_args[0][0]
        assert payload["workoutName"] == "E 10K"
        assert payload["sportType"]["sportTypeKey"] == "running"

        steps = payload["workoutSegments"][0]["workoutSteps"]
        assert len(steps) == 1
        step = steps[0]
        assert step["stepType"]["stepTypeKey"] == "interval"
        assert step["endCondition"]["conditionTypeKey"] == "distance"
        assert step["endConditionValue"] == 10000.0
        assert step["targetType"]["workoutTargetTypeKey"] == "pace.zone"
        # 5:20 is ~3.125 m/s, 5:35 is ~2.985 m/s
        assert step["targetValueOne"] == 3.125
        assert step["targetValueTwo"] == 2.985

        mock_get_client.schedule_workout.assert_called_once_with(1001, "2026-11-10")

    def test_interval_with_warmup_and_cooldown(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1002}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2002}

        res = schedule_running_workout(
            name="Tempo 10K",
            date="2026-11-11",
            warmup_km=2.0,
            warmup_pace_min="5:30",
            warmup_pace_max="6:00",
            intervals=[
                {
                    "distance_km": 6.0,
                    "pace_min": "4:25",
                    "pace_max": "4:30",
                    "description": "Tempo block",
                }
            ],
            cooldown_km=2.0,
            cooldown_pace_min="5:30",
            cooldown_pace_max="6:00",
        )

        assert res["ok"] is True
        assert res["steps_count"] == 3

        payload = mock_get_client.upload_workout.call_args[0][0]
        steps = payload["workoutSegments"][0]["workoutSteps"]
        assert len(steps) == 3

        assert steps[0]["stepType"]["stepTypeKey"] == "warmup"
        assert steps[0]["endConditionValue"] == 2000.0

        assert steps[1]["stepType"]["stepTypeKey"] == "interval"
        assert steps[1]["endConditionValue"] == 6000.0
        assert steps[1]["description"] == "Tempo block"
        assert steps[1]["targetValueOne"] == 3.774
        assert steps[1]["targetValueTwo"] == 3.704

        assert steps[2]["stepType"]["stepTypeKey"] == "cooldown"
        assert steps[2]["endConditionValue"] == 2000.0

    def test_duration_and_lap_button_intervals(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1004}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2004}

        res = schedule_running_workout(
            name="Mixed Intervals",
            date="2026-11-10",
            intervals=[
                "not-a-dict",  # triggers continue on non-dict
                {"duration_min": 15.0, "pace_min": "5:00", "pace_max": "5:30"},
                {"description": "Open lap run"},  # triggers lap button fallback
            ],
        )

        assert res["ok"] is True
        assert res["steps_count"] == 2
        payload = mock_get_client.upload_workout.call_args[0][0]
        steps = payload["workoutSegments"][0]["workoutSteps"]
        assert steps[0]["endCondition"]["conditionTypeKey"] == "time"
        assert steps[0]["endConditionValue"] == 900.0
        assert steps[1]["endCondition"]["conditionTypeKey"] == "lap.button"
        assert steps[1]["endConditionValue"] == 1.0

    def test_validation_errors(self) -> None:
        assert "error" in schedule_running_workout(name="", date="2026-11-10", steady_km=5.0)
        assert "error" in schedule_running_workout(name="Run", date="bad-date", steady_km=5.0)
        assert "error" in schedule_running_workout(name="Run", date="2026-11-10")  # no steps

    def test_upload_failure_returns_error(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"error": "quota exceeded"}
        res = schedule_running_workout(name="Run", date="2026-11-10", steady_km=5.0)
        assert "error" in res

    def test_schedule_exception_returns_error(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1003}
        mock_get_client.schedule_workout.side_effect = RuntimeError("schedule endpoint 500")
        res = schedule_running_workout(name="Run", date="2026-11-10", steady_km=5.0)
        assert "error" in res
        assert "schedule endpoint 500" in res["error"]

    def test_a_schedule_failure_still_returns_the_uploaded_template_id(self, mock_get_client: MagicMock) -> None:
        # The template is already on Garmin. Without its id, a retry uploads a
        # second one and the first is orphaned.
        mock_get_client.upload_workout.return_value = {"workoutId": 1003}
        mock_get_client.schedule_workout.side_effect = RuntimeError("schedule endpoint 500")

        res = schedule_running_workout(name="Run", date="2026-11-10", steady_km=5.0)

        assert res["workout_id"] == 1003
        assert res["uploaded"] is True

    def test_a_conflict_without_an_embedded_workout_still_names_itself(
        self, mock_get_client: MagicMock
    ) -> None:
        # The period endpoint embeds the workout; the monthly calendar does not.
        # Reading only the embedded shape reported null name/sport for the rest.
        mock_get_client.upload_workout.return_value = {"workoutId": 1020}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 3020}
        mock_get_client.get_scheduled_workouts_by_period.return_value = [
            {"calendarDate": "2026-11-10", "id": 7003, "workoutId": 9003, "title": "Tempo Run", "sportTypeKey": "running"}
        ]
        res = schedule_running_workout(name="Easy", date="2026-11-10", steady_km=5.0)
        assert res["conflicts"] == [
            {"schedule_id": None, "workout_id": 9003, "name": "Tempo Run", "sport": "running"}
        ]

    def test_existing_sessions_on_the_day_are_reported_as_conflicts(
        self, mock_get_client: MagicMock
    ) -> None:
        # A parallel session is legitimate, but it must be visible rather than
        # silently added alongside the existing one.
        mock_get_client.upload_workout.return_value = {"workoutId": 1009}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 3009}
        mock_get_client.get_scheduled_workouts_by_period.return_value = [
            {
                "workoutScheduleId": 8001,
                "calendarDate": "2026-11-10",
                "workout": {
                    "workoutId": 9001,
                    "workoutName": "Easy Recovery Run",
                    "sportType": {"sportTypeKey": "running"},
                },
            },
            "not an object",
        ]
        res = schedule_running_workout(name="Tempo", date="2026-11-10", steady_km=5.0)
        assert res["ok"] is True
        assert res["conflicts"] == [
            {
                "schedule_id": 8001,
                "workout_id": 9001,
                "name": "Easy Recovery Run",
                "sport": "running",
            }
        ]
        mock_get_client.get_scheduled_workouts_by_period.assert_called_once_with(
            "2026-11-10", "2026-11-10"
        )

    def test_a_free_day_reports_no_conflicts_and_still_schedules(
        self, mock_get_client: MagicMock
    ) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1010}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 3010}
        mock_get_client.get_scheduled_workouts_by_period.return_value = []
        res = schedule_running_workout(name="Tempo", date="2026-11-10", steady_km=5.0)
        assert res["ok"] is True
        assert res["conflicts"] == []
        mock_get_client.schedule_workout.assert_called_once_with(1010, "2026-11-10")

    def test_a_failed_occupancy_lookup_schedules_without_conflicts(
        self, mock_get_client: MagicMock
    ) -> None:
        # The check is advisory; an outage must not block scheduling, and must
        # not be reported as "the day is free" either — null means unknown.
        mock_get_client.upload_workout.return_value = {"workoutId": 1011}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 3011}
        mock_get_client.get_scheduled_workouts_by_period.side_effect = RuntimeError("down")
        res = schedule_running_workout(name="Tempo", date="2026-11-10", steady_km=5.0)
        assert res["ok"] is True
        assert res["conflicts"] is None

    def test_schedule_response_warns_about_indexing_delay(
        self, mock_get_client: MagicMock
    ) -> None:
        # A just-created schedule id can 404 on immediate delete; say so instead
        # of handing it back as if it were usable at once.
        mock_get_client.upload_workout.return_value = {"workoutId": 1012}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 3012}
        res = schedule_running_workout(name="Tempo", date="2026-11-10", steady_km=5.0)
        assert "asynchronously" in res["schedule_id_note"]
        assert "garmin_scheduled_workouts" in res["schedule_id_note"]

    def test_the_uploaded_template_itself_is_not_a_conflict(
        self, mock_get_client: MagicMock
    ) -> None:
        # If the schedule service already lists the new template, it is this
        # workout, not a parallel one.
        mock_get_client.upload_workout.return_value = {"workoutId": 1013}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 3013}
        mock_get_client.get_scheduled_workouts_by_period.return_value = [
            {
                "workoutScheduleId": 8013,
                "calendarDate": "2026-11-10",
                "workout": {"workoutId": 1013, "workoutName": "Tempo"},
            }
        ]
        res = schedule_running_workout(name="Tempo", date="2026-11-10", steady_km=5.0)
        assert res["conflicts"] == []

    def test_steady_min_with_hr_max_and_hr_zone(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1005}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2005}

        res = schedule_running_workout(
            name="R Recovery 30min",
            date="2026-12-04",
            steady_min=30.0,
            hr_max=128,
        )
        assert res["ok"] is True
        steps = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"]
        assert steps[0]["endCondition"]["conditionTypeKey"] == "time"
        assert steps[0]["endConditionValue"] == 1800.0
        assert steps[0]["targetType"]["workoutTargetTypeKey"] == "heart.rate.zone"
        assert steps[0]["targetValueOne"] == 60.0
        assert steps[0]["targetValueTwo"] == 128.0

        res_zone = schedule_running_workout(
            name="Z2 Timed Warmup Cooldown",
            date="2026-12-05",
            warmup_min=10.0,
            warmup_hr_zone=2,
            intervals=[
                {"distance_km": 2.5, "pace_min": "4:28", "pace_max": "4:32"},
                {"distance_km": 0.6, "hr_min": 115, "hr_max": 135, "step_type": "recovery"},
                {"duration_min": 5.0, "hr_min": 140},
            ],
            cooldown_min=5.0,
            cooldown_hr_min=105,
            cooldown_hr_max=130,
        )
        assert res_zone["ok"] is True
        steps_z = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"]
        assert len(steps_z) == 5
        assert steps_z[0]["zoneNumber"] == 2
        assert steps_z[1]["targetType"]["workoutTargetTypeKey"] == "pace.zone"
        assert steps_z[2]["targetValueOne"] == 115.0
        assert steps_z[2]["targetValueTwo"] == 135.0
        assert steps_z[3]["targetValueOne"] == 140.0
        assert steps_z[3]["targetValueTwo"] == 200.0
        assert steps_z[4]["targetValueOne"] == 105.0
        assert steps_z[4]["targetValueTwo"] == 130.0


class TestDeleteWorkout:
    def test_delete_both_schedule_and_workout(self, mock_get_client: MagicMock) -> None:
        res = delete_workout(workout_id=1765464531, schedule_id=1844464288)
        assert res == {
            "ok": True,
            "workout_id": 1765464531,
            "schedule_id": 1844464288,
            "unscheduled": True,
            "deleted": True,
        }
        mock_get_client.unschedule_workout.assert_called_once_with(1844464288)
        mock_get_client.delete_workout.assert_called_once_with(1765464531)

    def test_unschedule_only_or_delete_only(self, mock_get_client: MagicMock) -> None:
        res_sched = delete_workout(schedule_id="1844464288")
        assert res_sched["unscheduled"] is True
        assert res_sched["deleted"] is False
        mock_get_client.delete_workout.assert_not_called()

        res_tpl = delete_workout(workout_id="1765464531")
        assert res_tpl["unscheduled"] is False
        assert res_tpl["deleted"] is True

    def test_delete_workout_validation_errors(self) -> None:
        assert "error" in delete_workout()
        assert "Invalid workout_id" in delete_workout(workout_id="abc")["error"]
        assert "Invalid workout_id" in delete_workout(workout_id=0)["error"]
        assert "Invalid schedule_id" in delete_workout(schedule_id=-1)["error"]

    def test_json_quoted_ids_are_accepted(self, mock_get_client: MagicMock) -> None:
        # The CLI takes JSON, so an id arrives as '"1844464288"' and used to be
        # rejected as non-numeric before it ever reached Garmin.
        res = delete_workout(workout_id='"12345"', schedule_id="' 54321 '")
        assert res["ok"] is True
        assert res["workout_id"] == 12345
        assert res["schedule_id"] == 54321
        mock_get_client.unschedule_workout.assert_called_once_with(54321)
        mock_get_client.delete_workout.assert_called_once_with(12345)

    def test_delete_workout_exception(self, mock_get_client: MagicMock) -> None:
        mock_get_client.delete_workout.side_effect = RuntimeError("delete failed")
        res = delete_workout(workout_id=12345)
        assert "error" in res
        assert "delete failed" in res["error"]
        assert res["completed"] == []
        assert res["attempted"] == {"workout_id": 12345, "schedule_id": None}
        assert "garmin_scheduled_workouts" in res["hint"]

    def test_a_partially_applied_delete_reports_what_completed(
        self, mock_get_client: MagicMock
    ) -> None:
        # Unscheduling succeeded before the template delete failed; the reply
        # must say so, and must not claim the whole thing failed.
        mock_get_client.delete_workout.side_effect = RuntimeError("API Error 404")
        res = delete_workout(workout_id=12345, schedule_id=54321)
        assert "error" in res
        assert res["completed"] == ["unscheduled"]
        assert res["attempted"] == {"workout_id": 12345, "schedule_id": 54321}


class TestScheduleCyclingWorkout:
    def test_steady_watts_cycling_workout(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 3001, "workoutName": "Z2 Ride"}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 4001}

        res = schedule_cycling_workout(
            name="Z2 Ride",
            date="2026-11-12",
            description="Endurance ride",
            steady_min=45.0,
            target_watts_min=140.0,
            target_watts_max=155.0,
        )

        assert res["ok"] is True
        assert res["workout_id"] == 3001
        assert res["schedule_id"] == 4001
        assert res["steps_count"] == 1

        payload = mock_get_client.upload_workout.call_args[0][0]
        assert payload["sportType"]["sportTypeId"] == 2
        assert payload["sportType"]["sportTypeKey"] == "cycling"

        step = payload["workoutSegments"][0]["workoutSteps"][0]
        assert step["endCondition"]["conditionTypeKey"] == "time"
        assert step["endConditionValue"] == 2700.0  # 45 * 60
        assert step["targetType"]["workoutTargetTypeKey"] == "power.zone"
        assert step["targetValueOne"] == 140.0
        assert step["targetValueTwo"] == 155.0

    def test_cycling_workout_with_ftp_percentage(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_cycling_ftp.return_value = {"functionalThresholdPower": 200.0}
        mock_get_client.upload_workout.return_value = {"workoutId": 3002}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 4002}

        res = schedule_cycling_workout(
            name="FTP Intervals",
            date="2026-11-12",
            warmup_min=10.0,
            warmup_watts=120.0,
            intervals=[
                "invalid-item",  # triggers non-dict continue
                {"duration_min": 5.0, "ftp_pct_min": 95, "ftp_pct_max": 105, "description": "Threshold interval"},
                {"distance_km": 10.0, "description": "Open spin"},  # distance end condition
                {"description": "Lap finish"},  # lap button end condition
            ],
            cooldown_min=5.0,
        )

        assert res["ok"] is True
        assert res["steps_count"] == 5

        payload = mock_get_client.upload_workout.call_args[0][0]
        steps = payload["workoutSegments"][0]["workoutSteps"]
        # Warmup
        assert steps[0]["stepType"]["stepTypeKey"] == "warmup"
        assert steps[0]["targetValueOne"] == 120.0
        assert steps[0]["targetValueTwo"] == 120.0
        # Interval 1 (95% - 105% of 200W = 190W - 210W)
        assert steps[1]["targetValueOne"] == 190.0
        assert steps[1]["targetValueTwo"] == 210.0
        # Interval 2 (distance condition)
        assert steps[2]["endCondition"]["conditionTypeKey"] == "distance"
        assert steps[2]["endConditionValue"] == 10000.0
        # Interval 3 (lap button)
        assert steps[3]["endCondition"]["conditionTypeKey"] == "lap.button"
        # Cooldown
        assert steps[4]["stepType"]["stepTypeKey"] == "cooldown"
        assert steps[4]["endConditionValue"] == 300.0


    def test_cycling_workout_steady_ftp_percentage(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_cycling_ftp.return_value = {"functionalThresholdPower": 200.0}
        mock_get_client.upload_workout.return_value = {"workoutId": 3004}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 4004}

        res = schedule_cycling_workout(
            name="Z2 FTP Ride",
            date="2026-11-12",
            steady_min=30.0,
            target_ftp_pct_min=70.0,
            target_ftp_pct_max=80.0,
        )

        assert res["ok"] is True
        payload = mock_get_client.upload_workout.call_args[0][0]
        step = payload["workoutSegments"][0]["workoutSteps"][0]
        assert step["targetValueOne"] == 140.0
        assert step["targetValueTwo"] == 160.0

    def test_cycling_workout_ftp_exception_fallback(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_cycling_ftp.side_effect = RuntimeError("FTP service unavailable")
        mock_get_client.upload_workout.return_value = {"workoutId": 3006}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 4006}

        res = schedule_cycling_workout(
            name="Ride without FTP",
            date="2026-11-12",
            steady_min=30.0,
            target_ftp_pct_min=70.0,
            target_watts_min=130.0,
            target_watts_max=150.0,
        )
        assert res["ok"] is True
    def test_cycling_single_target_watt(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 3005}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 4005}

        res = schedule_cycling_workout(
            name="Target Watt",
            date="2026-11-12",
            steady_min=20.0,
            target_watts_min=150.0,
        )

        assert res["ok"] is True
        payload = mock_get_client.upload_workout.call_args[0][0]
        step = payload["workoutSegments"][0]["workoutSteps"][0]
        assert step["targetValueOne"] == 142.5  # 150 * 0.95
        assert step["targetValueTwo"] == 157.5  # 150 * 1.05
    def test_cycling_validation_errors(self) -> None:
        assert "error" in schedule_cycling_workout(name="", date="2026-11-12", steady_min=30.0)
        assert "error" in schedule_cycling_workout(name="Ride", date="bad-date", steady_min=30.0)
        assert "error" in schedule_cycling_workout(name="Ride", date="2026-11-12")  # no steps

    def test_cycling_upload_failure(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"error": "upload failed"}
        res = schedule_cycling_workout(name="Ride", date="2026-11-12", steady_min=30.0)
        assert "error" in res

    def test_cycling_schedule_exception(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 3003}
        mock_get_client.schedule_workout.side_effect = RuntimeError("500 schedule")
        res = schedule_cycling_workout(name="Ride", date="2026-11-12", steady_min=30.0)
        assert "error" in res
        assert "500 schedule" in res["error"]


class TestPublishFailure:
    def test_an_upload_exception_is_reported(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.side_effect = RuntimeError("upload down")

        res = schedule_running_workout(name="Run", date="2026-11-10", steady_km=5.0)

        assert "upload down" in res["error"]

    def test_a_cycling_upload_exception_is_reported(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.side_effect = RuntimeError("upload down")

        res = schedule_cycling_workout(name="Ride", date="2026-11-10", steady_min=30)

        assert "upload down" in res["error"]


class TestTargetResolution:
    def test_a_single_pace_bound_is_rejected_instead_of_dropped(self, mock_get_client: MagicMock) -> None:
        # Silently writing no.target produces a workout that does not do what
        # was asked.
        res = schedule_running_workout(name="Run", date="2026-11-10", steady_km=5.0, pace_max="6:00")

        assert "error" in res
        mock_get_client.upload_workout.assert_not_called()

    def test_an_ftp_request_that_cannot_be_resolved_is_an_error(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_cycling_ftp.side_effect = RuntimeError("no FTP endpoint")

        res = schedule_cycling_workout(name="Ride", date="2026-11-10", steady_min=30, target_ftp_pct_min=90)

        assert "FTP" in res["error"]
        mock_get_client.upload_workout.assert_not_called()


class TestTargetBackstop:
    def test_the_target_builder_itself_refuses_a_one_sided_pace(self) -> None:
        # Direct call, so the guard is covered even when a caller validates first.
        with pytest.raises(ValueError, match="pace_min and pace_max"):
            _build_target(pace_min="5:30")


class TestRetryWithExistingTemplate:
    def test_an_existing_template_is_scheduled_without_uploading_again(self, mock_get_client: MagicMock) -> None:
        # PR54 returned the id but nothing accepted it, so a retry uploaded a
        # second template and orphaned the first.
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 9001}

        res = schedule_running_workout(name="Run", date="2026-11-10", workout_id=1003)

        mock_get_client.upload_workout.assert_not_called()
        mock_get_client.schedule_workout.assert_called_once_with(1003, "2026-11-10")
        assert res["schedule_id"] == 9001
        assert res["workout_id"] == 1003

    def test_cycling_can_reuse_a_template_too(self, mock_get_client: MagicMock) -> None:
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 9002}

        res = schedule_cycling_workout(name="Ride", date="2026-11-10", workout_id=3006)

        mock_get_client.upload_workout.assert_not_called()
        assert res["schedule_id"] == 9002


class TestRetryFailure:
    def test_a_failed_retry_reports_the_template_id(self, mock_get_client: MagicMock) -> None:
        mock_get_client.schedule_workout.side_effect = RuntimeError("still down")

        res = schedule_running_workout(name="Run", date="2026-11-10", workout_id=1003)

        assert "still down" in res["error"]
        assert res["workout_id"] == 1003
        assert res["uploaded"] is True


def _scheduled_row(schedule_id: int | None, workout_id: int, name: str) -> dict:
    return {
        "calendarDate": "2026-11-10",
        "itemType": "workout",
        "id": (schedule_id or 0) + 1,
        "workoutScheduleId": schedule_id,
        "workoutId": workout_id,
        "workout": {
            "workoutId": workout_id,
            "workoutName": name,
            "sportType": {"sportTypeKey": "running"},
        },
    }


class TestScheduleReplace:
    def test_replace_unschedules_existing_before_scheduling_new(self, mock_get_client: MagicMock) -> None:
        rows = [
            "not-a-dict",  # non-dict rows from Garmin are ignored
            _scheduled_row(7001, 9001, "Old Easy"),
            _scheduled_row(7002, 9002, "Old Strength"),
        ]
        mock_get_client.get_scheduled_workouts_by_period.side_effect = [rows, []]
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}

        res = schedule_running_workout(
            name="New MP", date="2026-11-10", steady_km=8.0, replace=True
        )

        assert res["ok"] is True
        assert res["replaced"] == [
            {"schedule_id": 7001, "workout_id": 9001, "name": "Old Easy", "sport": "running"},
            {"schedule_id": 7002, "workout_id": 9002, "name": "Old Strength", "sport": "running"},
        ]
        assert res["conflicts"] == []
        # Templates are unscheduled, never deleted from the library.
        mock_get_client.delete_workout.assert_not_called()

        calls = mock_get_client.method_calls
        unschedule_calls = [c for c in calls if c[0] == "unschedule_workout"]
        assert [c.args for c in unschedule_calls] == [(7001,), (7002,)]
        unschedule_indices = [i for i, c in enumerate(calls) if c[0] == "unschedule_workout"]
        upload_index = next(i for i, c in enumerate(calls) if c[0] == "upload_workout")
        schedule_index = next(i for i, c in enumerate(calls) if c[0] == "schedule_workout")
        assert unschedule_indices == sorted(unschedule_indices)
        assert max(unschedule_indices) < upload_index < schedule_index

    def test_replace_on_free_day_reports_empty_replaced(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workouts_by_period.side_effect = [[], []]
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}

        res = schedule_running_workout(
            name="New", date="2026-11-10", steady_km=5.0, replace=True
        )
        assert res["ok"] is True
        assert res["replaced"] == []
        mock_get_client.unschedule_workout.assert_not_called()

    def test_replace_without_replace_leaves_schedule_untouched(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}
        res = schedule_running_workout(name="New", date="2026-11-10", steady_km=5.0)
        assert "replaced" not in res
        mock_get_client.unschedule_workout.assert_not_called()

    def test_replace_aborts_before_writes_when_day_lookup_fails(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workouts_by_period.side_effect = RuntimeError("calendar down")
        res = schedule_running_workout(
            name="New", date="2026-11-10", steady_km=5.0, replace=True
        )
        assert "calendar down" in res["error"]
        assert res["replaced"] == []
        mock_get_client.unschedule_workout.assert_not_called()
        mock_get_client.upload_workout.assert_not_called()
        mock_get_client.schedule_workout.assert_not_called()

    def test_replace_refuses_rows_without_schedule_id_before_unscheduling(self, mock_get_client: MagicMock) -> None:
        rows = [_scheduled_row(7001, 9001, "Known"), _scheduled_row(None, 9002, "No sid")]
        mock_get_client.get_scheduled_workouts_by_period.return_value = rows
        res = schedule_running_workout(
            name="New", date="2026-11-10", steady_km=5.0, replace=True
        )
        assert "no schedule_id" in res["error"]
        assert res["replaced"] == []
        mock_get_client.unschedule_workout.assert_not_called()
        mock_get_client.upload_workout.assert_not_called()

    def test_replace_stops_on_unschedule_failure_and_reports_partial_removal(self, mock_get_client: MagicMock) -> None:
        rows = [_scheduled_row(7001, 9001, "First"), _scheduled_row(7002, 9002, "Second")]
        mock_get_client.get_scheduled_workouts_by_period.return_value = rows
        mock_get_client.unschedule_workout.side_effect = [None, RuntimeError("404 stale")]

        res = schedule_running_workout(
            name="New", date="2026-11-10", steady_km=5.0, replace=True
        )

        assert "404 stale" in res["error"]
        assert [item["schedule_id"] for item in res["replaced"]] == [7001]
        assert res["failed_to_unschedule"]["schedule_id"] == 7002
        assert "hint" in res
        mock_get_client.upload_workout.assert_not_called()
        mock_get_client.schedule_workout.assert_not_called()

    def test_replace_works_with_reused_template_and_reports_replaced_on_failure(self, mock_get_client: MagicMock) -> None:
        rows = [_scheduled_row(7001, 9001, "Old")]
        mock_get_client.get_scheduled_workouts_by_period.return_value = rows
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}

        ok_res = schedule_running_workout(
            name="Reused", date="2026-11-10", workout_id=555, replace=True
        )
        assert ok_res["ok"] is True
        assert ok_res["reused_template"] is True
        assert ok_res["replaced"][0]["schedule_id"] == 7001
        mock_get_client.upload_workout.assert_not_called()

        mock_get_client.get_scheduled_workouts_by_period.return_value = rows
        mock_get_client.schedule_workout.side_effect = RuntimeError("still down")
        fail_res = schedule_running_workout(
            name="Reused", date="2026-11-10", workout_id=555, replace=True
        )
        assert "still down" in fail_res["error"]
        assert fail_res["replaced"][0]["schedule_id"] == 7001


class TestUpdateWorkout:
    def _stored(self, name: str = "Old Name", desc: str = "old desc", steps: list | None = None) -> dict:
        return {
            "workoutId": 1810816633,
            "workoutName": name,
            "description": desc,
            "sportType": {"sportTypeId": 1, "sportTypeKey": "running"},
            "workoutSegments": [
                {"segmentOrder": 1, "workoutSteps": steps if steps is not None else [{"stepOrder": 1}, {"stepOrder": 2}]}
            ],
        }

    def test_rebuilds_running_steps_in_place_without_touching_calendar(self, mock_get_client: MagicMock) -> None:
        updated = self._stored(name="New 12K", desc="zone 2", steps=[{"stepOrder": 1}])
        mock_get_client.get_workout_by_id.side_effect = [self._stored(), updated]

        res = update_workout(
            1810816633,
            name="New 12K",
            description="zone 2",
            steady_km=12.0,
            pace_min="5:00",
            pace_max="5:20",
        )

        mock_get_client.update_workout.assert_called_once()
        wid_arg, payload = mock_get_client.update_workout.call_args[0]
        assert wid_arg == 1810816633
        assert payload["workoutName"] == "New 12K"
        assert payload["description"] == "zone 2"
        assert payload["sportType"]["sportTypeKey"] == "running"
        steps = payload["workoutSegments"][0]["workoutSteps"]
        assert len(steps) == 1
        assert steps[0]["endConditionValue"] == 12000.0
        mock_get_client.schedule_workout.assert_not_called()
        mock_get_client.unschedule_workout.assert_not_called()
        mock_get_client.upload_workout.assert_not_called()

        assert res["ok"] is True
        assert res["verified"] is True
        assert res["workout_id"] == 1810816633
        assert res["steps_count"] == 1
        assert set(res["updated"]) == {"name", "description", "steps"}

    def test_name_and_description_only_preserve_existing_steps_and_sport(self, mock_get_client: MagicMock) -> None:
        existing = self._stored(steps=[{"stepOrder": 1}, {"stepOrder": 2}])
        stored_after = {**existing, "workoutName": "Renamed", "description": ""}
        mock_get_client.get_workout_by_id.side_effect = [existing, stored_after]

        res = update_workout("1810816633", name="Renamed", description="")

        payload = mock_get_client.update_workout.call_args[0][1]
        assert payload["workoutName"] == "Renamed"
        assert payload["description"] == ""
        assert payload["workoutSegments"] == existing["workoutSegments"]
        assert set(res["updated"]) == {"name", "description"}
        assert res["verified"] is True

    def test_description_only_keeps_existing_name(self, mock_get_client: MagicMock) -> None:
        existing = self._stored(name="Keep Me")
        mock_get_client.get_workout_by_id.side_effect = [existing, {**existing, "description": "new note"}]
        res = update_workout(1810816633, description="new note")
        assert mock_get_client.update_workout.call_args[0][1]["workoutName"] == "Keep Me"
        assert res["verified"] is True

    def test_validation_errors_do_not_call_api(self, mock_get_client: MagicMock) -> None:
        assert "error" in update_workout("abc", name="X")
        assert "error" in update_workout(0, name="X")
        assert "Nothing to update" in update_workout(999)["error"]
        assert "blank" in update_workout(999, name="   ")["error"]
        assert "pace_min and pace_max" in update_workout(999, pace_min="5:00")["error"]
        assert "at least one step" in update_workout(999, steady_km=0)["error"]
        assert "pace_min and pace_max" in update_workout(999, steady_km=5.0, pace_min="5:00")["error"]
        mock_get_client.get_workout_by_id.assert_not_called()
        mock_get_client.update_workout.assert_not_called()

    def test_missing_template_returns_hint_before_writing(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_workout_by_id.side_effect = RuntimeError("API Error 404")
        res = update_workout(999999, steady_km=5.0)
        assert "404" in res["error"]
        assert res["workout_id"] == 999999
        assert "hint" in res
        mock_get_client.update_workout.assert_not_called()

    def test_update_failure_returns_error_with_id(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_workout_by_id.return_value = self._stored()
        mock_get_client.update_workout.side_effect = RuntimeError("500 boom")
        res = update_workout(1810816633, steady_km=5.0)
        assert "500 boom" in res["error"]
        assert res["workout_id"] == 1810816633

    def test_readback_failure_flags_unverified(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_workout_by_id.side_effect = [self._stored(), RuntimeError("read down")]
        res = update_workout(1810816633, name="Changed")
        assert res["ok"] is True
        assert res["verified"] is False
        assert "read down" in res["warning"]

    def test_readback_mismatch_flags_unverified(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_workout_by_id.side_effect = [
            self._stored(),
            self._stored(name="Still Old", steps=[{"stepOrder": 1}, {"stepOrder": 2}]),
        ]
        res = update_workout(1810816633, name="Wanted", steady_km=5.0)
        assert res["ok"] is True
        assert res["verified"] is False
        assert "warning" in res
