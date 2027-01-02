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


class TestSummaryExtras:
    def test_remaining_summary_fields_pass_through_without_extra_calls(self, mock_get_client) -> None:
        summary = dict(mock_get_client.get_activity.return_value["summaryDTO"])
        summary.update({
            "averageMovingSpeed": 3.75,
            "avgElevation": 12.34,
            "avgGradeAdjustedSpeed": 3.5,
            "avgRespirationRate": 39.42,
            "beginPotentialStamina": 99.0,
            "bmrCalories": 270.0,
            "differenceBodyBattery": -40,
            "directWorkoutFeel": 3,
            "directWorkoutRpe": 90,
            "elapsedDuration": 11599.41,
            "elevationLoss": 2302.0,
            "endLatitude": 22.762877102941275,
            "endLongitude": 108.3899007551372,
            "endPotentialStamina": 1.0,
            "groundContactBalanceLeft": 49.68000030517578,
            "maxElevation": 81.24,
            "maxRespirationRate": 52.74,
            "maxSpeed": 5.0,
            "maxVerticalSpeed": 0.42,
            "minActivityLapDuration": 69.175,
            "minAvailableStamina": 1.0,
            "minElevation": -3.2,
            "minHR": 123.0,
            "minPower": 45.0,
            "minRespirationRate": 31.969999313354492,
            "moderateIntensityMinutes": 0,
            "movingDuration": 11542.878,
            "recoveryHeartRate": 54,
            "startLatitude": 22.815822903066874,
            "startLongitude": 108.32804063335061,
            "startTimeGMT": "2026-12-19T23:31:21.0",
            "totalWork": 1007.6324218022827,
            "vigorousIntensityMinutes": 190,
            "waterEstimated": 3207.0,
        })
        mock_get_client.get_activity.return_value = {
            **mock_get_client.get_activity.return_value,
            "summaryDTO": summary,
        }

        result = get_activity_detail(12345)

        mock_get_client.get_activity.assert_called_once_with("12345")
        assert result["moving_duration_s"] == 11543
        assert result["elapsed_duration_s"] == 11599
        assert result["moving_pace"] == "04:26"
        assert result["grade_adjusted_pace"] == "04:45"
        assert result["fastest_pace"] == "03:20"
        assert result["avg_elevation_m"] == 12.3
        assert result["min_elevation_m"] == -3.2
        assert result["max_elevation_m"] == 81.2
        assert result["elevation_loss_m"] == 2302.0
        assert result["max_vertical_speed_mps"] == 0.42
        assert result["min_hr"] == 123
        assert result["min_power_watts"] == 45
        assert result["recovery_hr"] == 54
        assert result["ground_contact_balance_left_pct"] == 49.7
        assert result["avg_respiration"] == 39.4
        assert result["min_respiration"] == 32.0
        assert result["max_respiration"] == 52.7
        assert result["begin_stamina"] == 99.0
        assert result["end_stamina"] == 1.0
        assert result["min_stamina"] == 1.0
        assert result["body_battery_change"] == -40
        assert result["workout_feel"] == 3
        assert result["workout_rpe"] == 90
        assert result["moderate_intensity_min"] == 0
        assert result["vigorous_intensity_min"] == 190
        assert result["min_lap_duration_s"] == 69.2
        assert result["bmr_calories"] == 270
        assert result["water_estimated_ml"] == 3207
        assert result["total_work"] == 1007.6
        assert result["start_time_gmt"] == "2026-12-19T23:31:21.0"
        assert result["start_lat"] == 22.815823
        assert result["start_lon"] == 108.328041
        assert result["end_lat"] == 22.762877
        assert result["end_lon"] == 108.389901

    def test_absent_summary_extras_are_none(self) -> None:
        result = get_activity_detail(12345)

        for key in (
            "moving_duration_s",
            "elapsed_duration_s",
            "moving_pace",
            "grade_adjusted_pace",
            "fastest_pace",
            "avg_elevation_m",
            "min_elevation_m",
            "max_elevation_m",
            "elevation_loss_m",
            "max_vertical_speed_mps",
            "min_hr",
            "min_power_watts",
            "recovery_hr",
            "ground_contact_balance_left_pct",
            "avg_respiration",
            "min_respiration",
            "max_respiration",
            "begin_stamina",
            "end_stamina",
            "min_stamina",
            "body_battery_change",
            "workout_feel",
            "workout_rpe",
            "moderate_intensity_min",
            "vigorous_intensity_min",
            "min_lap_duration_s",
            "bmr_calories",
            "water_estimated_ml",
            "total_work",
            "start_time_gmt",
            "start_lat",
            "start_lon",
            "end_lat",
            "end_lon",
        ):
            assert result[key] is None


class TestActivityStreams:
    @staticmethod
    def _raw_streams() -> dict:
        return {
            "totalMetricsCount": 11552,
            "metricDescriptors": [
                None,
                {"metricsIndex": 6, "key": "directElevation"},
                {"metricsIndex": 0, "key": "sumElapsedDuration"},
                {"metricsIndex": 5, "key": "directDoubleCadence"},
                {"metricsIndex": 2, "key": "directHeartRate"},
                {"metricsIndex": 1, "key": "sumDistance"},
                {"metricsIndex": 4, "key": "directPower"},
                {"metricsIndex": 3, "key": "directSpeed"},
                {"metricsIndex": 7, "key": "directLatitude"},
            ],
            "activityDetailMetrics": [
                {"metrics": [0.2, 0.4, 148.4, 3.14159, 300.4, 176.4, 12.34, 22.8158229]},
                {"metrics": [60.2, 1234.6, None, 2.999, 350.6, 180.0, None, 22.82]},
            ],
        }

    def test_streams_return_default_columns_and_metadata(self, mock_get_client) -> None:
        mock_get_client.get_activity_details.return_value = self._raw_streams()

        result = get_activity_detail(12345, fields=["streams"])

        mock_get_client.get_activity_details.assert_called_once_with("12345", maxchart=1800, maxpoly=0)
        streams = result["streams"]
        assert streams["source"] == "get_activity_details"
        assert streams["requested_points"] == 1800
        assert streams["returned_points"] == 2
        assert streams["total_points"] == 11552
        assert streams["sampled"] is True
        assert streams["metrics"] == [
            "elapsed_s",
            "distance_m",
            "heart_rate",
            "speed_mps",
            "power_w",
            "cadence",
            "elevation_m",
        ]
        assert streams["rows"] == [
            [0, 0, 148, 3.14, 300, 176, 12.3],
            [60, 1235, None, 3.0, 351, 180, None],
        ]
        assert "missing_metrics" not in streams

    def test_custom_metrics_and_point_clamps(self, mock_get_client) -> None:
        mock_get_client.get_activity_details.return_value = self._raw_streams()

        result = get_activity_detail(
            12345, fields=["streams"], stream_metrics=["lat", "heart_rate"], stream_max_points=5
        )

        mock_get_client.get_activity_details.assert_called_once_with("12345", maxchart=10, maxpoly=0)
        streams = result["streams"]
        assert streams["requested_points"] == 10
        assert streams["metrics"] == ["lat", "heart_rate"]
        assert streams["rows"] == [[22.815823, 148], [22.82, None]]

        mock_get_client.get_activity_details.reset_mock()
        get_activity_detail(12345, fields=["streams"], stream_max_points=99999)
        mock_get_client.get_activity_details.assert_called_once_with("12345", maxchart=20000, maxpoly=0)

    def test_window_fetches_full_resolution_and_filters_seconds(self, mock_get_client) -> None:
        mock_get_client.get_activity_details.return_value = {
            "totalMetricsCount": 6,
            "metricDescriptors": [
                {"metricsIndex": 0, "key": "sumElapsedDuration"},
                {"metricsIndex": 1, "key": "directHeartRate"},
            ],
            "activityDetailMetrics": [
                {"metrics": [0.0, 120.0]},
                {"metrics": [5.0, 130.0]},
                {"metrics": [10.0, 140.0]},
                {"metrics": [15.0, 145.0]},
                {"metrics": [20.0, 150.0]},
                {"metrics": [25.0, 155.0]},
                {"metrics": [None, 160.0]},
                {"metrics": [12.0, None]},
            ],
        }

        result = get_activity_detail(
            12345,
            fields=["streams"],
            stream_metrics=["elapsed_s", "heart_rate"],
            stream_start_s=10,
            stream_end_s=20,
        )

        # conftest summary duration=1860: window requests duration+120 points so 1s is preserved.
        mock_get_client.get_activity_details.assert_called_once_with("12345", maxchart=1980, maxpoly=0)
        streams = result["streams"]
        assert streams["requested_points"] == 1980
        assert streams["fetched_points"] == 8
        assert streams["returned_points"] == 4
        assert streams["sampled"] is False
        assert streams["window"] == {"start_s": 10, "end_s": 20}
        assert streams["rows"] == [[10, 140], [15, 145], [20, 150], [12, None]]

    def test_window_accepts_single_bound(self, mock_get_client) -> None:
        mock_get_client.get_activity_details.return_value = {
            "totalMetricsCount": 3,
            "metricDescriptors": [
                {"metricsIndex": 0, "key": "sumElapsedDuration"},
                {"metricsIndex": 1, "key": "directHeartRate"},
            ],
            "activityDetailMetrics": [
                {"metrics": [0.0, 120.0]},
                {"metrics": [10.0, 140.0]},
                {"metrics": [20.0, 150.0]},
            ],
        }

        result = get_activity_detail(
            12345, fields=["streams"], stream_metrics=["elapsed_s", "heart_rate"], stream_end_s=10
        )

        streams = result["streams"]
        assert streams["window"] == {"start_s": None, "end_s": 10}
        assert streams["rows"] == [[0, 120], [10, 140]]

    def test_window_rejects_reversed_bounds_before_request(self, mock_get_client) -> None:
        result = get_activity_detail(12345, fields=["streams"], stream_start_s=20, stream_end_s=10)

        mock_get_client.get_activity_details.assert_not_called()
        assert "stream_start_s" in result["streams"]["error"]

    def test_window_rejects_negative_bounds_before_request(self, mock_get_client) -> None:
        result = get_activity_detail(12345, fields=["streams"], stream_start_s=-1)

        mock_get_client.get_activity_details.assert_not_called()
        assert "non-negative" in result["streams"]["error"]

    def test_window_without_summary_duration_requests_max_points(self, mock_get_client) -> None:
        mock_get_client.get_activity.return_value = {
            "summaryDTO": {"duration": None},
            "activityName": "No duration",
            "activityTypeDTO": {"typeKey": "running"},
        }
        mock_get_client.get_activity_details.return_value = self._raw_streams()

        result = get_activity_detail(
            12345, fields=["streams"], stream_start_s=0, stream_end_s=10
        )

        mock_get_client.get_activity_details.assert_called_once_with("12345", maxchart=20000, maxpoly=0)
        assert result["streams"]["requested_points"] == 20000

    def test_window_without_elapsed_metric_returns_error(self, mock_get_client) -> None:
        mock_get_client.get_activity_details.return_value = {
            "totalMetricsCount": 1,
            "metricDescriptors": [{"metricsIndex": 0, "key": "directHeartRate"}],
            "activityDetailMetrics": [{"metrics": [140.0]}],
        }

        result = get_activity_detail(
            12345, fields=["streams"], stream_metrics=["heart_rate"], stream_start_s=0, stream_end_s=10
        )

        assert "elapsed" in result["streams"]["error"]

    def test_unknown_stream_metric_is_rejected_before_request(self, mock_get_client) -> None:
        result = get_activity_detail(12345, fields=["streams"], stream_metrics=["heart_rate", "bogus"])

        mock_get_client.get_activity_details.assert_not_called()
        assert "bogus" in result["streams"]["error"]
        assert "heart_rate" in result["streams"]["supported_metrics"]

    def test_unavailable_metric_is_reported_not_silently_zero_filled(self, mock_get_client) -> None:
        mock_get_client.get_activity_details.return_value = {
            "totalMetricsCount": 2,
            "metricDescriptors": [{"metricsIndex": 0, "key": "directHeartRate"}],
            "activityDetailMetrics": [{"metrics": [148.4]}, {"metrics": [150.6]}],
        }

        result = get_activity_detail(12345, fields=["streams"], stream_metrics=["heart_rate", "power_w"])

        streams = result["streams"]
        assert streams["metrics"] == ["heart_rate"]
        assert streams["missing_metrics"] == ["power_w"]
        assert streams["rows"] == [[148], [151]]
        assert streams["sampled"] is False

    def test_stream_upstream_error_is_isolated(self, mock_get_client) -> None:
        mock_get_client.get_activity_details.side_effect = RuntimeError("streams down")

        result = get_activity_detail(12345, fields=["streams"])

        assert result["streams"] == {"error": "streams down"}

    def test_gps_returns_compact_encoded_polyline(self, mock_get_client) -> None:
        mock_get_client.get_activity_polyline.return_value = {
            "gPolyline": {
                "numberOfPoints": 1100,
                "activityId": 12345,
                "encodedSamples": "abc",
                "encodedLevels": "lvl",
                "maxLat": 22.82,
                "maxLon": 108.42,
                "minLat": 22.75,
                "minLon": 108.32,
                "startLat": 22.8158229,
                "startLon": 108.3280406,
                "endLat": 22.7629189,
                "endLon": 108.3899282,
            }
        }

        result = get_activity_detail(12345, fields=["gps"])

        mock_get_client.get_activity_polyline.assert_called_once_with("12345")
        assert result["gps"] == {
            "number_of_points": 1100,
            "bounds": {
                "min_lat": 22.75,
                "min_lon": 108.32,
                "max_lat": 22.82,
                "max_lon": 108.42,
            },
            "start": {"lat": 22.8158229, "lon": 108.3280406},
            "end": {"lat": 22.7629189, "lon": 108.3899282},
            "encoded_polyline": "abc",
            "encoded_levels": "lvl",
        }

    def test_gps_upstream_error_is_isolated(self, mock_get_client) -> None:
        mock_get_client.get_activity_polyline.side_effect = RuntimeError("gps down")

        result = get_activity_detail(12345, fields=["gps"])

        assert result["gps"] == {"error": "gps down"}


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
