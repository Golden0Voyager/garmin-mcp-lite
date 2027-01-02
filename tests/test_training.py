from __future__ import annotations

from garmin_mcp_lite.tools.training import get_training_status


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
