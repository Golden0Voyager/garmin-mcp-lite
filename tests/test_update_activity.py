"""Tests for correcting an activity's name, description or type."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from garmin_mcp_lite.tools.activities import _type_entries, update_activity

_TYPES = {
    "activityTypes": [
        {"typeId": 1, "typeKey": "running", "parentTypeId": 17},
        {"typeId": 2, "typeKey": "trail_running", "parentTypeId": 1},
    ]
}


def _stored(**overrides) -> dict:
    detail = {"activityName": "Easy Run", "description": "steady", "activityTypeDTO": {"typeKey": "trail_running"}}
    detail.update(overrides)
    return detail


class TestTypeEntries:
    def test_reads_a_wrapped_payload(self) -> None:
        keys = {entry["typeKey"] for entry in _type_entries(_TYPES)}
        assert keys == {"running", "trail_running"}

    def test_reads_a_bare_list(self) -> None:
        assert len(_type_entries([{"typeKey": "cycling", "typeId": 3, "parentTypeId": 18}])) == 1

    def test_ignores_nodes_without_a_type_key(self) -> None:
        assert _type_entries({"activityTypes": [{"typeId": 9}]}) == []


class TestUpdateActivity:
    def test_nothing_to_change_is_refused_before_any_write(self, mock_get_client: MagicMock) -> None:
        result = update_activity(123)
        assert "error" in result
        mock_get_client.set_activity_name.assert_not_called()

    def test_rename_is_written_and_verified(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_activity.return_value = _stored(activityName="Easy Run")
        result = update_activity(123, name="Easy Run")
        mock_get_client.set_activity_name.assert_called_once_with("123", "Easy Run")
        assert result["updated"] == ["name"]
        assert result["verified"] is True

    def test_a_mismatched_read_back_is_not_verified(self, mock_get_client: MagicMock) -> None:
        # Garmin's update endpoints return no body, so the read-back is the only
        # evidence the write landed.
        mock_get_client.get_activity.return_value = _stored()
        assert update_activity(123, name="Tempo Run")["verified"] is False

    def test_a_failed_read_back_is_reported_not_raised(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_activity.side_effect = RuntimeError("throttled")
        result = update_activity(123, name="Tempo Run")
        assert result["readback_error"] == "throttled"
        assert "verified" not in result

    def test_type_that_garmin_knows_is_resolved_to_its_ids(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_activity_types.return_value = _TYPES
        mock_get_client.get_activity.return_value = _stored()
        result = update_activity(123, activity_type="TRAIL_RUNNING")
        mock_get_client.set_activity_type.assert_called_once_with("123", 2, "trail_running", 1)
        assert result["updated"] == ["activity_type"]
        assert result["verified"] is True

    def test_an_unknown_type_lists_the_ones_that_exist_and_writes_nothing(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_activity_types.return_value = _TYPES
        result = update_activity(123, name="X", activity_type="skipping")
        assert "Unknown activity_type" in result["error"]
        assert result["known_types"] == ["running", "trail_running"]
        # The name must not be written either: a rejected field aborts the call.
        mock_get_client.set_activity_name.assert_not_called()

    def test_description_can_be_cleared(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_activity.return_value = _stored(description=None)
        result = update_activity(123, description="")
        mock_get_client.set_activity_description.assert_called_once_with("123", "")
        # Garmin stores a cleared description as null, which is the same state.
        assert result["verified"] is True

    def test_type_is_read_from_either_payload_shape(self, mock_get_client: MagicMock) -> None:
        # Older payloads put the type under `activityType`, newer ones under
        # `activityTypeDTO`; both mean the same thing.
        mock_get_client.get_activity.return_value = {"activityName": "Run", "activityType": {"typeKey": "running"}}
        assert update_activity(123, name="Run")["verified"] is True

    def test_a_detail_without_a_type_is_tolerated(self, mock_get_client: MagicMock) -> None:
        # The read-back only has to prove the fields that were sent.
        mock_get_client.get_activity.return_value = {"activityName": "Run"}
        result = update_activity(123, name="Run")
        assert result["stored"] == {"name": "Run"}
        assert result["verified"] is True

    @pytest.mark.parametrize("field", ["name", "description", "activity_type"])
    def test_each_field_is_reported_as_updated(self, mock_get_client: MagicMock, field: str) -> None:
        mock_get_client.get_activity_types.return_value = _TYPES
        mock_get_client.get_activity.return_value = _stored()
        result = update_activity(123, **{field: {"name": "n", "description": "d", "activity_type": "running"}[field]})
        assert result["updated"] == [field]
