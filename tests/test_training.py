from __future__ import annotations

from garmin_mcp_lite.tools.training import get_training_plan, get_training_status


class TestGetTrainingPlan:
    def test_returns_workout(self) -> None:
        result = get_training_plan(date="2026-06-19")
        assert result["has_workout"] is True
        assert result["name"] == "Easy Recovery Run"
        assert result["duration_min"] == 45
        assert result["target"]["steps"][0]["type"] == "pace"
        assert result["target"]["steps"][0]["min"] == 5.5

    def test_ignores_non_dict_workout_steps(self, mock_get_client) -> None:
        mock_get_client.get_workout_by_id.return_value = {
            "workoutName": "Mixed Steps",
            "workoutSegments": [
                {
                    "workoutSteps": [
                        None,
                        {
                            "stepOrder": 1,
                            "targetType": {"workoutTargetTypeKey": "pace"},
                            "targetValueOne": 5.5,
                            "targetValueTwo": 6.5,
                            "targetValueUnit": "min/km",
                        },
                    ]
                }
            ],
        }

        result = get_training_plan(date="2026-06-19")

        assert result["target"]["steps"][0]["min"] == 5.5

    def test_no_workout_returns_false(self) -> None:
        result = get_training_plan(date="2026-12-25")
        assert result["has_workout"] is False

    def test_schedule_id_is_filled_from_the_schedule_service(self) -> None:
        # The monthly calendar leaves workoutScheduleId empty; the same-call
        # lookup supplies the id garmin_delete_workout needs.
        result = get_training_plan(date="2026-06-19")
        assert result["schedule_id"] == 7001
        assert "schedule_id_note" not in result

    def test_no_lookup_when_the_calendar_already_carries_the_id(self, mock_get_client) -> None:
        mock_get_client.get_scheduled_workouts.return_value = {
            "calendarItems": [
                {
                    "date": "2026-12-15",
                    "itemType": "workout",
                    "workoutId": 7,
                    "workoutScheduleId": 99,
                    "title": "Run",
                }
            ]
        }
        result = get_training_plan(date="2026-12-15")
        assert result["schedule_id"] == 99
        mock_get_client.get_scheduled_workouts_by_period.assert_not_called()

    def test_unresolvable_schedule_id_is_null_and_explained(self, mock_get_client) -> None:
        mock_get_client.get_scheduled_workouts_by_period.side_effect = RuntimeError("down")
        result = get_training_plan(date="2026-06-19")
        assert result["schedule_id"] is None
        assert "schedule_id_note" in result

    def test_an_ambiguous_schedule_id_stays_null(self, mock_get_client) -> None:
        # The same template scheduled twice on one day gives two ids for one
        # workoutId; picking either would hand back an id that answers 404.
        mock_get_client.get_scheduled_workouts_by_period.return_value = [
            {"calendarDate": "2026-06-19", "workoutScheduleId": 7001, "workout": {"workoutId": 999}},
            {"calendarDate": "2026-06-19", "workoutScheduleId": 7002, "workout": {"workoutId": 999}},
        ]
        result = get_training_plan(date="2026-06-19")
        assert result["schedule_id"] is None
        assert "schedule_id_note" in result

    def test_schedule_service_rows_that_are_not_objects_are_skipped(
        self, mock_get_client
    ) -> None:
        # A stray entry in the schedule payload must not break the whole plan.
        mock_get_client.get_scheduled_workouts_by_period.return_value = ["junk", None]
        result = get_training_plan(date="2026-06-19")
        assert result["schedule_id"] is None

    def test_every_workout_of_the_day_is_returned(self, mock_get_client) -> None:
        # Two sessions on one day used to collapse to whichever came first, so a
        # newly scheduled workout could not be read back to confirm it landed.
        mock_get_client.get_scheduled_workouts.return_value = {
            "calendarItems": [
                {"date": "2026-12-15", "itemType": "workout", "workoutId": 11, "title": "Easy 7K"},
                {"date": "2026-12-15", "itemType": "workout", "workoutId": 22, "title": "MP Primer"},
            ]
        }
        mock_get_client.get_workout_by_id.side_effect = lambda wid: {
            "workoutId": wid,
            "workoutName": f"Workout {wid}",
            "sportType": {"sportTypeKey": "running"},
        }

        result = get_training_plan(date="2026-12-15")

        assert result["count"] == 2
        assert [w["workout_id"] for w in result["workouts"]] == [11, 22]
        assert result["name"] == "Workout 11"  # top level keeps the first entry
        assert result["workouts"][1]["name"] == "Workout 22"

    def test_pace_zone_mps_conversion_and_hr_targets_and_ids(self, mock_get_client) -> None:
        mock_get_client.get_scheduled_workouts.return_value = {
            "calendarItems": [
                {
                    "id": 1844464288,
                    "date": "2026-12-04",
                    "itemType": "workout",
                    "workoutId": 1765464531,
                }
            ]
        }
        mock_get_client.get_workout_by_id.return_value = {
            "workoutId": 1765464531,
            "workoutName": "Mixed Zones",
            "sportType": {"sportTypeKey": "running"},
            "workoutSegments": [
                {
                    "workoutSteps": [
                        {
                            "stepOrder": 1,
                            "targetType": {"workoutTargetTypeKey": "pace.zone"},
                            "targetValueOne": 3.226,
                            "targetValueTwo": 3.03,
                        },
                        {
                            "stepOrder": 2,
                            "targetType": {"workoutTargetTypeKey": "heart.rate.zone"},
                            "targetValueOne": 60.0,
                            "targetValueTwo": 138.0,
                        },
                        {
                            "stepOrder": 3,
                            "targetType": {"workoutTargetTypeKey": "heart.rate.zone"},
                            "zoneNumber": 2,
                        },
                    ]
                }
            ],
        }

        result = get_training_plan(date="2026-12-04")
        # A calendar entry id is not a workout-schedule id: it must not pose as
        # `schedule_id`, because delete_workout answers 404 for it.
        assert result["schedule_id"] is None
        assert result["calendar_item_id"] == 1844464288
        assert "schedule_id_note" in result
        steps = result["target"]["steps"]
        assert steps[0] == {
            "step": 1,
            "type": "pace.zone",
            "min": 3.03,
            "max": 3.226,
            "unit": "m/s",
            "pace_min": "5:10",
            "pace_max": "5:30",
        }
        assert steps[1] == {
            "step": 2,
            "type": "heart.rate.zone",
            "min": 60.0,
            "max": 138.0,
            "unit": "bpm",
        }
        assert steps[2]["zone"] == 2
        assert steps[2]["unit"] == "zone"


class TestGetTrainingStatus:
    def test_returns_status(self) -> None:
        result = get_training_status()
        assert result["training_status"] == "Productive"
        assert result["vo2max"] == 48
        assert result["readiness_score"] == 85
        assert result["recovery_time_h"] == 12.0
        assert result["resting_hr"] == 48

    def test_resting_hr_falls_back_to_daily_summary(self, mock_get_client) -> None:
        mock_get_client.get_training_readiness_range.side_effect = AttributeError("no range endpoint")
        mock_get_client.get_training_readiness.return_value = [
            {"score": 85, "recoveryTime": 720, "sleepScore": 82, "calendarDate": "2026-06-18"}
        ]

        result = get_training_status()

        assert result["resting_hr"] == 52

    def test_readiness_exposes_factors(self) -> None:
        readiness = get_training_status()["readiness"]
        assert readiness["score"] == 85
        assert readiness["level"] == "HIGH"
        assert readiness["hrv_weekly_average"] == 52
        assert readiness["factors"]["hrv"] == {"percent": 53, "feedback": "MODERATE"}
        assert readiness["factors"]["recovery_time"] == {"percent": 90, "feedback": "GOOD"}

    def test_readiness_history_is_chronological(self) -> None:
        history = get_training_status()["readiness_history"]
        assert [entry["date"] for entry in history] == ["2026-06-17", "2026-06-18"]
        assert history[-1]["score"] == 85
        assert history[-1]["recovery_time_h"] == 12.0

    def test_acute_load_includes_acwr_detail(self) -> None:
        detail = get_training_status()["acute_load_detail"]
        assert detail["acute"] == 280
        assert detail["chronic"] == 636
        assert detail["ratio"] == 0.9
        assert detail["percent"] == 38
        assert detail["status"] == "OPTIMAL"
        assert detail["chronic_min"] == 508.8
        assert detail["chronic_max"] == 954.0

    def test_four_week_load_includes_targets(self) -> None:
        four_week = get_training_status()["four_week_load"]
        assert four_week["date"] == "2026-06-18"
        assert four_week["feedback"] == "ANAEROBIC_SHORTAGE"
        assert four_week["aerobic_low"] == {"load": 1252, "target_min": 433, "target_max": 952}
        assert four_week["anaerobic"]["target_min"] == 173

    def test_four_week_load_falls_back_to_connectapi_for_older_clients(self, mock_get_client, monkeypatch) -> None:
        payload = mock_get_client.get_training_four_week_load_balance.return_value
        del mock_get_client.get_training_four_week_load_balance
        mock_get_client.connectapi.side_effect = None
        mock_get_client.connectapi.return_value = payload
        monkeypatch.setattr("garmin_mcp_lite.tools.training.account_today", lambda client: "2026-06-18")

        four_week = get_training_status()["four_week_load"]

        assert four_week["aerobic_low"] == {"load": 1252, "target_min": 433, "target_max": 952}
        mock_get_client.connectapi.assert_called_once_with(
            "/metrics-service/metrics/trainingloadbalance/latest/2026-06-18"
        )

    def test_fitness_age_components(self) -> None:
        fitness = get_training_status()["fitness_age"]
        assert fitness["chronological_age"] == 38
        assert fitness["fitness_age"] == 30.1
        assert fitness["achievable_fitness_age"] == 32.6
        assert fitness["components"]["resting_hr"] == 43
        assert fitness["components"]["body_fat"] == 16.5
        assert fitness["components"]["vigorous_days_avg"] == 5.0

    def test_optional_context_failures_do_not_break_status(self, mock_get_client) -> None:
        mock_get_client.get_training_four_week_load_balance.side_effect = Exception("load down")
        mock_get_client.get_fitnessage_data.side_effect = Exception("age down")

        result = get_training_status()

        assert result["four_week_load"] is None
        assert result["fitness_age"] is None
        assert result["readiness"]["score"] == 85


class TestNoRequestStorm:
    def test_a_failed_range_call_is_not_retried_day_by_day(self, mock_get_client) -> None:
        # Seven per-day requests after one failure is how a rate limit turns into
        # a block.
        mock_get_client.get_training_readiness_range.side_effect = Exception("429")

        result = get_training_status()

        assert "error" in result
        assert mock_get_client.get_training_readiness.call_count == 0
