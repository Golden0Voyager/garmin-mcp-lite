from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from garmin_mcp_lite.tools.workouts import (
    _build_target,
    _pace_to_speed,
    delete_workout,
    reschedule_workout,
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


class TestRunningPowerAndCadenceTargets:
    def test_watts_pair_sets_power_zone_target(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}
        res = schedule_running_workout(
            name="Power Run", date="2026-11-10", steady_km=8.0,
            target_watts_min=280, target_watts_max=300,
        )
        assert res["ok"] is True
        step = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"][0]
        assert step["targetType"]["workoutTargetTypeKey"] == "power.zone"
        assert step["targetType"]["workoutTargetTypeId"] == 2
        assert step["targetValueOne"] == 280.0
        assert step["targetValueTwo"] == 300.0

    def test_single_watts_bound_uses_pm5pct_band_like_cycling(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}
        for kwargs in ({"target_watts_min": 200.0}, {"target_watts_max": 200.0}):
            res = schedule_running_workout(name="P", date="2026-11-10", steady_km=5.0, **kwargs)
            assert res["ok"] is True
            step = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"][0]
            assert step["targetType"]["workoutTargetTypeKey"] == "power.zone"
            assert step["targetValueOne"] == 190.0
            assert step["targetValueTwo"] == 210.0

    def test_ftp_percentage_resolves_running_threshold_power(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_power_zones_for_sport.return_value = {"functionalThresholdPower": 400.0}
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}
        res = schedule_running_workout(
            name="TP", date="2026-11-10", steady_min=30.0,
            target_ftp_pct_min=85.0, target_ftp_pct_max=95.0,
        )
        assert res["ok"] is True
        mock_get_client.get_power_zones_for_sport.assert_called_once_with("running")
        step = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"][0]
        assert step["targetType"]["workoutTargetTypeKey"] == "power.zone"
        assert step["targetValueOne"] == 340.0
        assert step["targetValueTwo"] == 380.0

    def test_ftp_percentage_unresolved_aborts_before_upload(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_power_zones_for_sport.return_value = {"functionalThresholdPower": None}
        res = schedule_running_workout(
            name="TP", date="2026-11-10", steady_min=30.0, target_ftp_pct_min=85.0
        )
        assert "threshold power" in res["error"].lower()
        mock_get_client.upload_workout.assert_not_called()

    def test_ftp_lookup_exception_aborts_before_upload(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_power_zones_for_sport.side_effect = RuntimeError("ftp down")
        res = schedule_running_workout(
            name="TP", date="2026-11-10", steady_min=30.0, target_ftp_pct_max=90.0
        )
        assert "ftp down" in res["error"]
        mock_get_client.upload_workout.assert_not_called()

    def test_interval_power_and_cadence_keys_override_top_level_targets(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}
        res = schedule_running_workout(
            name="Mix", date="2026-11-10",
            steady_km=2.0, pace_min="5:00", pace_max="5:30",
            intervals=[
                {"distance_km": 0.4, "watts_min": 330, "watts_max": 350},
                {"distance_km": 0.4, "cadence_min": 175, "cadence_max": 185},
                {"distance_km": 0.4},
            ],
        )
        assert res["ok"] is True
        steps = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"]
        assert steps[0]["targetType"]["workoutTargetTypeKey"] == "power.zone"
        assert steps[0]["targetValueOne"] == 330.0
        assert steps[1]["targetType"]["workoutTargetTypeKey"] == "cadence"
        assert steps[1]["targetType"]["workoutTargetTypeId"] == 3
        assert steps[1]["targetValueOne"] == 175.0
        assert steps[1]["targetValueTwo"] == 185.0
        # Third item has no target keys of its own, so it inherits top-level pace.
        assert steps[2]["targetType"]["workoutTargetTypeKey"] == "pace.zone"

    def test_one_sided_cadence_is_refused(self, mock_get_client: MagicMock) -> None:
        res = schedule_running_workout(
            name="C", date="2026-11-10", steady_km=5.0, cadence_min=175
        )
        assert "cadence_min and cadence_max" in res["error"]
        assert "error" in schedule_running_workout(
            name="C", date="2026-11-10", steady_km=5.0, cadence_max=185
        )
        assert "error" in schedule_running_workout(
            name="C", date="2026-11-10",
            intervals=[{"distance_km": 1, "cadence_min": 170}],
        )
        mock_get_client.upload_workout.assert_not_called()
        with pytest.raises(ValueError, match="cadence_min and cadence_max"):
            _build_target(cadence_min=175)

    def test_ftp_requested_but_nonpositive_is_refused(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_power_zones_for_sport.return_value = {"functionalThresholdPower": 0}
        res = schedule_running_workout(
            name="TP", date="2026-11-10", steady_min=20, target_ftp_pct_min=80
        )
        assert "error" in res
        mock_get_client.upload_workout.assert_not_called()


class TestRepeatGroups:
    def test_repeat_block_builds_repeat_group_dto(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}
        res = schedule_running_workout(
            name="8x400", date="2026-11-10",
            warmup_km=2.0,
            intervals=[
                "junk",  # non-dict entries are still skipped
                {
                    "repeat": 8,
                    "steps": [
                        {"distance_km": 0.4, "pace_min": "3:50", "pace_max": "4:00"},
                        {"duration_min": 1.5, "step_type": "recovery"},
                    ],
                },
            ],
            cooldown_min=5,
        )
        assert res["ok"] is True
        # Top-level steps: warmup + repeat group + cooldown; steps_count counts top-level entries.
        assert res["steps_count"] == 3
        top = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"]
        assert [s["stepOrder"] for s in top] == [1, 2, 3]
        group = top[1]
        assert group["type"] == "RepeatGroupDTO"
        assert group["stepType"] == {"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6}
        assert group["numberOfIterations"] == 8
        assert group["endCondition"] == {
            "conditionTypeId": 7, "conditionTypeKey": "iterations",
            "displayOrder": 7, "displayable": False,
        }
        assert group["endConditionValue"] == 8.0
        children = group["workoutSteps"]
        assert len(children) == 2
        assert [c["stepOrder"] for c in children] == [1, 2]
        assert children[0]["endConditionValue"] == 400.0
        assert children[1]["stepType"]["stepTypeKey"] == "recovery"

    def test_invalid_repeat_specs_are_refused_before_upload(self, mock_get_client: MagicMock) -> None:
        bad = [
            {"repeat": 0, "steps": [{"distance_km": 0.4}]},
            {"repeat": -1, "steps": [{"distance_km": 0.4}]},
            {"repeat": "four", "steps": [{"distance_km": 0.4}]},
            {"repeat": 2.5, "steps": [{"distance_km": 0.4}]},
            {"repeat": 3},
            {"repeat": 3, "steps": []},
            {"repeat": 3, "steps": ["not-a-dict"]},
            {"repeat": 3, "steps": [{"repeat": 2, "steps": [{"distance_km": 1}]}]},
        ]
        for item in bad:
            res = schedule_running_workout(name="R", date="2026-11-10", intervals=[item])
            assert "error" in res, item
        mock_get_client.upload_workout.assert_not_called()

    def test_repeat_steps_can_inherit_top_level_targets(self, mock_get_client: MagicMock) -> None:
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}
        res = schedule_running_workout(
            name="P", date="2026-11-10",
            target_watts_min=280, target_watts_max=300,
            intervals=[
                {
                    "repeat": 4,
                    "steps": [
                        {"duration_min": 3, "watts_min": 320, "watts_max": 330},
                        {"duration_min": 2, "step_type": "recovery"},
                    ],
                }
            ],
        )
        assert res["ok"] is True
        group = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"][0]
        assert group["workoutSteps"][0]["targetValueOne"] == 320.0
        # Recovery child has no own target and no pace inherited -> inherits top-level watts.
        assert group["workoutSteps"][1]["targetType"]["workoutTargetTypeKey"] == "power.zone"

    def test_update_workout_supports_power_and_repeat(self, mock_get_client: MagicMock) -> None:
        existing = {
            "workoutId": 777, "workoutName": "Old",
            "sportType": {"sportTypeKey": "running"},
            "workoutSegments": [{"workoutSteps": [{"stepOrder": 1}]}],
        }
        stored = {
            **existing,
            "workoutSegments": [{"workoutSteps": [{"stepOrder": 1, "type": "RepeatGroupDTO"}]}],
        }
        mock_get_client.get_workout_by_id.side_effect = [existing, stored]
        res = update_workout(
            777,
            intervals=[
                {"repeat": 4, "steps": [{"duration_min": 3, "watts_min": 300, "watts_max": 320}, {"duration_min": 2}]}
            ],
        )
        assert res["ok"] is True and res["verified"] is True
        payload = mock_get_client.update_workout.call_args[0][1]
        group = payload["workoutSegments"][0]["workoutSteps"][0]
        assert group["type"] == "RepeatGroupDTO"
        assert group["workoutSteps"][0]["targetType"]["workoutTargetTypeKey"] == "power.zone"

    def test_update_workout_rejects_unresolved_ftp_or_bad_cadence(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_power_zones_for_sport.return_value = {}
        assert "error" in update_workout(777, steady_min=20, target_ftp_pct_min=90)
        assert "error" in update_workout(777, steady_km=5, cadence_min=170)
        mock_get_client.update_workout.assert_not_called()


class TestRescheduleWorkout:
    def _current(self) -> dict:
        return {
            "workoutScheduleId": 501,
            "calendarDate": "2027-03-15",
            "workout": {"workoutId": 888},
        }

    def test_invalid_args_do_not_touch_client(self, mock_get_client: MagicMock) -> None:
        assert "error" in reschedule_workout("abc", "2027-03-20")
        assert "error" in reschedule_workout(0, "2027-03-20")
        assert "error" in reschedule_workout(501, "bad-date")
        mock_get_client.get_scheduled_workout_by_id.assert_not_called()

    def test_unreadable_schedule_returns_hint_without_moving(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.side_effect = RuntimeError("404 no schedule")
        res = reschedule_workout(501, "2027-03-20")
        assert "404 no schedule" in res["error"]
        assert res["schedule_id"] == 501
        assert "hint" in res
        mock_get_client.reschedule_workout.assert_not_called()

    def test_moves_to_new_date_and_verifies_old_day_cleared(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        mock_get_client.get_scheduled_workouts_by_period.side_effect = [
            [],  # conflicts check on target day
            ["junk", {"workoutScheduleId": 501, "workoutId": 888}],  # new day read-back
            [],  # old day read-back
        ]
        res = reschedule_workout('"501"', "2027-03-20")
        assert res == {
            "ok": True,
            "schedule_id": 501,
            "workout_id": 888,
            "from_date": "2027-03-15",
            "date": "2027-03-20",
            "verified": True,
            "conflicts": [],
        }
        mock_get_client.reschedule_workout.assert_called_once_with(501, "2027-03-20")

    def test_reports_remaining_conflicts_on_target_day(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        other = {
            "calendarDate": "2027-03-20", "workoutScheduleId": 999, "workoutId": 777,
            "workout": {"workoutId": 777, "workoutName": "Other Run", "sportType": {"sportTypeKey": "running"}},
        }
        mock_get_client.get_scheduled_workouts_by_period.side_effect = [
            [other, {"workoutScheduleId": 501, "workoutId": 888}],
            [{"workoutScheduleId": 501}, other],
            [],
        ]
        res = reschedule_workout(501, "2027-03-20", replace=False)
        assert res["ok"] is True and res["verified"] is True
        assert res["conflicts"] == [
            {"schedule_id": 999, "workout_id": 777, "name": "Other Run", "sport": "running"}
        ]
        mock_get_client.unschedule_workout.assert_not_called()

    def test_replace_unschedules_target_conflicts_except_self(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        other = {
            "calendarDate": "2027-03-20", "workoutScheduleId": 999, "workoutId": 777,
            "workout": {"workoutId": 777, "workoutName": "Other Run", "sportType": {"sportTypeKey": "running"}},
        }
        self_row = {"calendarDate": "2027-03-20", "workoutScheduleId": 501, "workoutId": 888}
        mock_get_client.get_scheduled_workouts_by_period.side_effect = [
            [other, self_row],
            [{"workoutScheduleId": 501}, other],
            [],
        ]
        res = reschedule_workout(501, "2027-03-20", replace=True)
        assert res["verified"] is True
        assert [r["schedule_id"] for r in res["replaced"]] == [999]
        mock_get_client.unschedule_workout.assert_called_once_with(999)

    def test_replace_aborts_if_conflict_has_no_schedule_id(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        mock_get_client.get_scheduled_workouts_by_period.return_value = [
            {"calendarDate": "2027-03-20", "workoutId": 777},
        ]
        res = reschedule_workout(501, "2027-03-20", replace=True)
        assert "error" in res
        assert res["replaced"] == []
        mock_get_client.unschedule_workout.assert_not_called()
        mock_get_client.reschedule_workout.assert_not_called()

    def test_replace_reports_partial_unschedule_failure_before_moving(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        rows = [
            {"calendarDate": "2027-03-20", "workoutScheduleId": 901, "workoutId": 1},
            {"calendarDate": "2027-03-20", "workoutScheduleId": 902, "workoutId": 2},
        ]
        mock_get_client.get_scheduled_workouts_by_period.return_value = rows
        mock_get_client.unschedule_workout.side_effect = [None, RuntimeError("unsched fail")]
        res = reschedule_workout(501, "2027-03-20", replace=True)
        assert "unsched fail" in res["error"]
        assert [r["schedule_id"] for r in res["replaced"]] == [901]
        assert "hint" in res
        mock_get_client.reschedule_workout.assert_not_called()

    def test_move_api_failure_returns_error_with_context(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        mock_get_client.get_scheduled_workouts_by_period.return_value = []
        mock_get_client.reschedule_workout.side_effect = RuntimeError("PUT 500")
        res = reschedule_workout(501, "2027-03-20")
        assert "PUT 500" in res["error"]
        assert res["schedule_id"] == 501
        assert res["date"] == "2027-03-20"
        assert res["replaced"] == []

    def test_readback_failure_flags_unverified(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        mock_get_client.get_scheduled_workouts_by_period.side_effect = [
            [],  # conflict check
            RuntimeError("readback down"),
        ]
        res = reschedule_workout(501, "2027-03-20")
        assert res["ok"] is True and res["verified"] is False
        assert "readback down" in res["warning"]

    def test_still_on_old_day_flags_unverified(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        mock_get_client.get_scheduled_workouts_by_period.side_effect = [
            [],
            [{"workoutScheduleId": 501}],
            [{"workoutScheduleId": 501}],
        ]
        res = reschedule_workout(501, "2027-03-20")
        assert res["ok"] is True and res["verified"] is False
        assert "warning" in res

    def test_same_day_move_is_noop_success(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = self._current()
        res = reschedule_workout(501, "2027-03-15")
        assert res["ok"] is True and res["verified"] is True and res["unchanged"] is True
        mock_get_client.reschedule_workout.assert_not_called()


class TestStepPowerBackstops:
    def test_pct_without_ftp_raises_even_when_called_directly(self) -> None:
        from garmin_mcp_lite.tools.workouts import _step_power_bounds
        with pytest.raises(ValueError, match="threshold power"):
            _step_power_bounds(None, None, 85, 95, None)

    def test_explicit_watts_beat_pct_when_both_given(self) -> None:
        from garmin_mcp_lite.tools.workouts import _step_power_bounds
        assert _step_power_bounds(280, 300, 90, 100, 400) == (280, 300)

    def test_interval_and_repeat_child_ftp_pct_trigger_ftp_lookup(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_power_zones_for_sport.return_value = {"functionalThresholdPower": 400.0}
        mock_get_client.upload_workout.return_value = {"workoutId": 1001}
        mock_get_client.schedule_workout.return_value = {"workoutScheduleId": 2001}
        res = schedule_running_workout(
            name="FtpMix", date="2026-11-10",
            intervals=[
                {"distance_km": 1.0, "ftp_pct_min": 90, "ftp_pct_max": 95},
                {"repeat": 2, "steps": [{"duration_min": 1, "ftp_pct_max": 110}]},
            ],
        )
        assert res["ok"] is True
        mock_get_client.get_power_zones_for_sport.assert_called_once_with("running")
        top = mock_get_client.upload_workout.call_args[0][0]["workoutSegments"][0]["workoutSteps"]
        assert top[0]["targetValueOne"] == 360.0
        assert top[1]["workoutSteps"][0]["targetType"]["workoutTargetTypeKey"] == "power.zone"

    def test_reschedule_conflict_lookup_failure_aborts(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_scheduled_workout_by_id.return_value = {
            "workoutScheduleId": 501, "calendarDate": "2027-03-15", "workout": {"workoutId": 888}
        }
        mock_get_client.get_scheduled_workouts_by_period.side_effect = RuntimeError("byPeriod down")
        res = reschedule_workout(501, "2027-03-20")
        assert "error" in res
        mock_get_client.reschedule_workout.assert_not_called()
