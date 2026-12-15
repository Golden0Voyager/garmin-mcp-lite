from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import MagicMock

from garmin_mcp_lite.tools.weekly_stats import get_weekly_stats


class TestGetWeeklyStats:
    def test_returns_stats(self) -> None:
        result = get_weekly_stats(period="week")
        assert result["total_activities"] == 2
        assert result["total_distance_km"] == 30.3
        assert result["total_duration_hours"] == 1.6


class TestWindowBoundaries:
    def test_a_week_is_seven_days_not_eight(self, mock_get_client: MagicMock) -> None:
        # start = end - days produces days+1 calendar days: a "week" used to
        # cover eight of them.
        mock_get_client.today.return_value = datetime(2026, 10, 30, tzinfo=UTC).date()

        get_weekly_stats(period="week")

        start, end = mock_get_client.get_activities_by_date.call_args.args[:2]
        assert (date.fromisoformat(end) - date.fromisoformat(start)).days == 6
