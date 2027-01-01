from __future__ import annotations

from garmin_mcp_lite.tools.activities import get_activity_detail, list_activities


class TestListActivities:
    def test_returns_activities(self) -> None:
        result = list_activities()
        assert result["count"] == 2
        assert len(result["activities"]) == 2
        assert result["activities"][0]["name"] == "Morning Run"

    def test_filters_by_type(self) -> None:
        result = list_activities(activity_type="running")
        assert result["count"] == 1
        assert result["activities"][0]["type"] == "running"

    def test_respects_limit(self) -> None:
        result = list_activities(limit=1)
        assert result["count"] == 1


class TestGetActivityDetail:
    def test_returns_summary(self) -> None:
        result = get_activity_detail(12345)
        assert result["id"] == 12345
        assert result["name"] == "Morning Run"
        assert result["date"] == "2026-06-18 07:30:00"
        assert result["distance_km"] == 5.23
        assert result["elevation_gain_m"] == 35.0

    def test_accepts_optional_fields(self) -> None:
        result = get_activity_detail(12345, fields=["splits"])
        assert "splits" in result

    def test_includes_laps_when_requested(self) -> None:
        result = get_activity_detail(12345, fields=["laps"])
        assert result["laps"]["lapDTOs"][0]["lapIndex"] == 1

    def test_includes_training_load_by_default(self) -> None:
        result = get_activity_detail(12345)
        assert result["training_load"] == 77.4
        assert result["training_effect"]["aerobic"] == 3.0
        assert result["training_effect"]["aerobic_label"] == "AEROBIC_BASE"
        assert result["training_effect"]["anaerobic"] == 0.0

    def test_includes_weather_and_gear_when_requested(self) -> None:
        result = get_activity_detail(12345, fields=["weather", "gear"])
        assert result["weather"]["available"] is True
        assert result["weather"]["temp_c"] == 26.0
        assert result["weather"]["humidity"] == 61.0
        assert result["weather"]["condition"] == "Partly Cloudy"
        assert result["gear"][0]["name"] == "Strong Wind 3.0 TR"
        assert result["gear"][0]["distance_used_km"] == 461.66
        # garmin_gear calls the same value distance_km; keep both names in sync.
        assert result["gear"][0]["distance_km"] == 461.66

    def test_includes_typed_splits_when_requested(self) -> None:
        result = get_activity_detail(12345, fields=["typedSplits"])
        assert result["typed_splits"]["splits"][0]["type"] == "INTERVAL_ACTIVE"

    def test_includes_power_zones_when_requested(self, mock_get_client) -> None:
        zones = [{"zoneNumber": 2, "secsInZone": 1799.962, "zoneLowBoundary": 319}]
        mock_get_client.get_activity_power_in_timezones.return_value = zones
        result = get_activity_detail(12345, fields=["powerZones"])
        mock_get_client.get_activity_power_in_timezones.assert_called_once_with("12345")
        assert result["power_zones"] == zones

    def test_power_zones_upstream_error_is_isolated(self, mock_get_client) -> None:
        mock_get_client.get_activity_power_in_timezones.side_effect = RuntimeError("pz down")
        result = get_activity_detail(12345, fields=["powerZones"])
        assert result["power_zones"] == {"error": "pz down"}

    def test_optional_sections_isolate_upstream_errors(self, mock_get_client) -> None:
        mock_get_client.get_activity_weather.side_effect = Exception("weather down")
        mock_get_client.get_activity_gear_v2.side_effect = Exception("gear down")
        mock_get_client.get_activity_typed_splits.side_effect = Exception("splits down")

        result = get_activity_detail(12345, fields=["weather", "gear", "typedSplits"])

        assert result["weather"]["error"] == "weather down"
        assert result["gear"]["error"] == "gear down"
        assert result["typed_splits"]["error"] == "splits down"


class TestSummaryDynamics:
    def test_running_power_and_dynamics_pass_through_without_extra_calls(self, mock_get_client) -> None:
        summary = dict(mock_get_client.get_activity.return_value["summaryDTO"])
        summary.update({
            "averagePower": 317.0,
            "normalizedPower": 321.0,
            "maxPower": 389.0,
            "groundContactTime": 251.0,
            "strideLength": 107.70999755859376,
            "verticalOscillation": 8.44000015258789,
            "verticalRatio": 7.840000152587891,
            "averageRunCadence": 176.203125,
            "maxRunCadence": 183.0,
        })
        mock_get_client.get_activity.return_value = {
            **mock_get_client.get_activity.return_value,
            "summaryDTO": summary,
        }

        result = get_activity_detail(25522272960)

        mock_get_client.get_activity.assert_called_once_with("25522272960")
        assert result["avg_power_watts"] == 317
        assert result["normalized_power_watts"] == 321
        assert result["max_power_watts"] == 389
        assert result["ground_contact_time_ms"] == 251
        assert result["stride_length_cm"] == 107.71
        assert result["vertical_oscillation_cm"] == 8.44
        assert result["vertical_ratio_pct"] == 7.84
        assert result["cadence"] == 176.2
        assert result["max_cadence"] == 183

    def test_average_run_cadence_wins_over_legacy_key(self, mock_get_client) -> None:
        summary = dict(mock_get_client.get_activity.return_value["summaryDTO"])
        summary["averageRunCadence"] = 176.203125
        summary["averageRunningCadenceInStepsPerMinute"] = 88.1
        mock_get_client.get_activity.return_value = {
            **mock_get_client.get_activity.return_value,
            "summaryDTO": summary,
        }
        assert get_activity_detail(12345)["cadence"] == 176.2

    def test_legacy_cadence_key_still_works(self) -> None:
        # conftest's default summary carries only averageRunningCadenceInStepsPerMinute.
        assert get_activity_detail(12345)["cadence"] == 82

    def test_absent_dynamics_and_power_are_none(self, mock_get_client) -> None:
        summary = dict(mock_get_client.get_activity.return_value["summaryDTO"])
        for key in (
            "averageRunningCadenceInStepsPerMinute",
            "averageRunCadence",
            "maxRunCadence",
            "averagePower",
            "normalizedPower",
            "maxPower",
            "groundContactTime",
            "strideLength",
            "verticalOscillation",
            "verticalRatio",
        ):
            summary.pop(key, None)
        mock_get_client.get_activity.return_value = {
            **mock_get_client.get_activity.return_value,
            "summaryDTO": summary,
        }

        result = get_activity_detail(12345)

        for key in (
            "avg_power_watts",
            "normalized_power_watts",
            "max_power_watts",
            "ground_contact_time_ms",
            "stride_length_cm",
            "vertical_oscillation_cm",
            "vertical_ratio_pct",
            "cadence",
            "max_cadence",
        ):
            assert result[key] is None


class TestPartialUpdate:
    def test_a_field_that_fails_is_named_not_silently_dropped(self, mock_get_client) -> None:
        # The name landed, the type did not: the caller has to know the account
        # is half-updated.
        mock_get_client.set_activity_type.side_effect = RuntimeError("type refused")
        mock_get_client.get_activity.side_effect = RuntimeError("readback down")

        from garmin_mcp_lite.tools.activities import update_activity

        result = update_activity(activity_id=1, name="Morning Run", activity_type="trail_running")

        assert result["updated"] == ["name"]
        assert result["failed_fields"] == ["activity_type"]
