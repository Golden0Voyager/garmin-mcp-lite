from __future__ import annotations

from unittest.mock import MagicMock

from garmin_mcp_lite.tools.jetlag import (
    _parse_iso_date,
    _valid_offset,
    _validate_flights,
    _validate_timestamp,
    add_jetlag_trip,
    delete_jetlag_trip,
    get_jetlag_status,
    get_jetlag_trips,
)


def _flight(**overrides: object) -> dict:
    flight = {
        "originLocation": "Shanghai",
        "originTimezone": "+08:00",
        "originTimestamp": "2027-02-26T14:00:00",
        "destinationLocation": "Chiang Mai",
        "destinationTimezone": "+07:00",
        "destinationTimestamp": "2027-02-26T17:30:00",
    }
    flight.update(overrides)
    return flight


def _trip() -> dict:
    return {
        "tripId": 501,
        "startDate": "2027-02-26",
        "endDate": "2027-03-05",
        "flights": [{"flightId": 9001, **_flight()}],
    }


class TestValidationHelpers:
    def test_parse_iso_date_accepts_strict_dates(self) -> None:
        assert _parse_iso_date("2027-02-26", "date") == ("2027-02-26", None)

    def test_parse_iso_date_rejects_bad_formats(self) -> None:
        for raw in ("2027-02-30", "2027/02/26", "20270226", 20270226, None, ""):
            text, err = _parse_iso_date(raw, "date")
            assert err is not None
            assert text == (raw.strip() if isinstance(raw, str) else "")

    def test_valid_offset(self) -> None:
        assert _valid_offset("+08:00") is True
        assert _valid_offset("-12:00") is True
        assert _valid_offset("+14:00") is True
        assert _valid_offset("-12:01") is False
        assert _valid_offset("+14:01") is False
        assert _valid_offset("+08:60") is False
        assert _valid_offset("08:00") is False
        assert _valid_offset("UTC+8") is False
        assert _valid_offset(8) is False

    def test_validate_timestamp(self) -> None:
        assert _validate_timestamp("2027-02-26T14:00:00", "t") is None
        assert _validate_timestamp("2027-02-26", "t") is not None
        assert _validate_timestamp(123, "t") is not None
        assert _validate_timestamp("2027-02-26Tbad", "t") is not None
        assert _validate_timestamp("2027-02-26T14:00:00+08:00", "t") is not None
        assert _validate_timestamp("2027-02-26T14:00:00Z", "t") is not None

    def test_validate_flights(self) -> None:
        assert _validate_flights(None) is not None
        assert _validate_flights([]) is not None
        assert _validate_flights(["x"]) is not None
        assert _validate_flights([{}]) is not None
        assert _validate_flights([_flight(originLocation=123)]) is not None
        assert _validate_flights([_flight(originTimezone="+08:00")]) is None
        assert _validate_flights([_flight(destinationTimezone="07:00")]) is not None
        assert _validate_flights([_flight(originTimestamp="2027-02-26")]) is not None
        assert _validate_flights([_flight(destinationTimestamp="bad")]) is not None
        assert _validate_flights([_flight(), _flight(originLocation="Bangkok")]) is None


class TestGetJetlagTrips:
    def test_lists_trips(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_trips.return_value = [_trip()]
        result = get_jetlag_trips()
        assert result == {"count": 1, "trips": [_trip()]}

    def test_empty_state_carries_a_message(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_trips.return_value = []
        result = get_jetlag_trips()
        assert result["count"] == 0
        assert result["trips"] == []
        assert "No jet lag trips found" in result["message"]

    def test_non_list_response_is_treated_as_empty(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_trips.return_value = None
        assert get_jetlag_trips()["count"] == 0

    def test_api_failure_returns_error(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_trips.side_effect = RuntimeError("boom")
        assert get_jetlag_trips() == {"error": "Failed to fetch jet lag trips: boom"}


class TestGetJetlagStatus:
    def test_defaults_to_account_today(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_status.return_value = {"plan": ["sleep early"]}
        result = get_jetlag_status()
        expected_date = mock_get_client.today.return_value.isoformat()
        mock_get_client.get_jetlag_status.assert_called_once_with(expected_date)
        assert result["date"] == expected_date
        assert result["has_guidance"] is True
        assert result["guidance"] == {"plan": ["sleep early"]}

    def test_blank_date_also_defaults_to_account_today(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_status.return_value = {}
        result = get_jetlag_status("   ")
        assert result["date"] == mock_get_client.today.return_value.isoformat()

    def test_explicit_date_and_empty_payload(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_status.return_value = {}
        result = get_jetlag_status("2027-03-01")
        mock_get_client.get_jetlag_status.assert_called_once_with("2027-03-01")
        assert result["date"] == "2027-03-01"
        assert result["has_guidance"] is False
        assert "empty payload" in result["message"]

    def test_invalid_date_is_refused_before_the_api(self, mock_get_client: MagicMock) -> None:
        result = get_jetlag_status("2026/12/28")
        assert "error" in result
        mock_get_client.get_jetlag_status.assert_not_called()

    def test_api_failure_returns_error(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_status.side_effect = RuntimeError("down")
        result = get_jetlag_status("2027-03-01")
        assert result == {"error": "Failed to fetch jet lag status for 2027-03-01: down"}


class TestAddJetlagTrip:
    def test_invalid_dates_are_refused(self, mock_get_client: MagicMock) -> None:
        assert "error" in add_jetlag_trip("bad", "2027-03-05", [_flight()])
        assert "error" in add_jetlag_trip("2027-02-26", "bad", [_flight()])
        assert "after end_date" in add_jetlag_trip("2027-03-06", "2027-03-05", [_flight()])["error"]
        mock_get_client.add_jetlag_trip.assert_not_called()

    def test_invalid_flights_are_refused(self, mock_get_client: MagicMock) -> None:
        result = add_jetlag_trip("2027-02-26", "2027-03-05", [])
        assert "non-empty list" in result["error"]
        mock_get_client.add_jetlag_trip.assert_not_called()

    def test_success_verifies_trip_and_flight_ids(self, mock_get_client: MagicMock) -> None:
        mock_get_client.add_jetlag_trip.return_value = {
            "tripId": 501,
            "flights": [{"flightId": 9001}],
        }
        mock_get_client.get_jetlag_trips.return_value = ["junk", _trip()]

        result = add_jetlag_trip("2027-02-26", "2027-03-05", [_flight()])

        mock_get_client.add_jetlag_trip.assert_called_once_with(
            "2027-02-26", "2027-03-05", [_flight()]
        )
        assert result["ok"] is True
        assert result["trip_id"] == 501
        assert result["verified"] is True
        assert result["trip"] == _trip()
        assert "dailyStatus" in result["note"]

    def test_readback_failure_keeps_the_write_but_flags_it(self, mock_get_client: MagicMock) -> None:
        mock_get_client.add_jetlag_trip.return_value = {"tripId": 501}
        mock_get_client.get_jetlag_trips.side_effect = RuntimeError("down")
        result = add_jetlag_trip("2027-02-26", "2027-03-05", [_flight()])
        assert result["ok"] is True
        assert result["verified"] is False
        assert "read-back failed: down" in result["warning"]

    def test_missing_trip_in_readback_is_reported(self, mock_get_client: MagicMock) -> None:
        mock_get_client.add_jetlag_trip.return_value = {"tripId": 501}
        mock_get_client.get_jetlag_trips.return_value = []
        result = add_jetlag_trip("2027-02-26", "2027-03-05", [_flight()])
        assert result["ok"] is True
        assert result["verified"] is False
        assert "not found" in result["warning"]

    def test_missing_flight_id_in_readback_is_reported(self, mock_get_client: MagicMock) -> None:
        mock_get_client.add_jetlag_trip.return_value = {
            "tripId": 501,
            "flights": [{"flightId": 9001}],
        }
        stale = _trip()
        stale["flights"] = [{"flightId": 9999}]
        mock_get_client.get_jetlag_trips.return_value = [stale]
        result = add_jetlag_trip("2027-02-26", "2027-03-05", [_flight()])
        assert result["ok"] is True
        assert result["verified"] is False
        assert "flightId" in result["warning"]

    def test_response_without_trip_id_is_an_error(self, mock_get_client: MagicMock) -> None:
        for response in ({}, "not-a-dict"):
            mock_get_client.add_jetlag_trip.return_value = response
            result = add_jetlag_trip("2027-02-26", "2027-03-05", [_flight()])
            assert "did not return a tripId" in result["error"]
        mock_get_client.get_jetlag_trips.assert_not_called()

    def test_overlapping_trip_error_carries_actionable_hint(self, mock_get_client: MagicMock) -> None:
        mock_get_client.add_jetlag_trip.side_effect = RuntimeError(
            "API Error 400 - A trip already exists for this date range"
        )
        result = add_jetlag_trip("2027-02-26", "2027-03-05", [_flight()])
        assert "already exists" in result["error"]
        assert "garmin_jetlag_trips" in result["hint"]
        assert "garmin_delete_jetlag_trip" in result["hint"]

    def test_other_api_error_has_no_overlap_hint(self, mock_get_client: MagicMock) -> None:
        mock_get_client.add_jetlag_trip.side_effect = RuntimeError("network down")
        result = add_jetlag_trip("2027-02-26", "2027-03-05", [_flight()])
        assert result == {"error": "Failed to add jet lag trip: network down"}


class TestDeleteJetlagTrip:
    def test_invalid_ids_are_refused(self, mock_get_client: MagicMock) -> None:
        for raw in ("abc", 0, -5, None):
            result = delete_jetlag_trip(raw)
            assert "expected positive integer" in result["error"]
        mock_get_client.delete_jetlag_trip.assert_not_called()

    def test_delete_verifies_removal(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_trips.return_value = ["junk", {"tripId": 777}]
        result = delete_jetlag_trip('"501"')
        mock_get_client.delete_jetlag_trip.assert_called_once_with(501)
        assert result == {
            "ok": True,
            "trip_id": 501,
            "deleted": True,
            "verified": True,
        }

    def test_readback_failure_keeps_the_delete_but_flags_it(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_trips.side_effect = RuntimeError("down")
        result = delete_jetlag_trip(501)
        assert result["ok"] is True
        assert result["verified"] is False
        assert "read-back failed: down" in result["warning"]

    def test_still_present_after_delete_is_reported(self, mock_get_client: MagicMock) -> None:
        mock_get_client.get_jetlag_trips.return_value = [_trip()]
        result = delete_jetlag_trip(501)
        assert result["ok"] is True
        assert result["verified"] is False
        assert "still appears" in result["warning"]

    def test_api_failure_returns_error_with_id(self, mock_get_client: MagicMock) -> None:
        mock_get_client.delete_jetlag_trip.side_effect = RuntimeError("not found")
        result = delete_jetlag_trip(501)
        assert result == {
            "error": "Failed to delete jet lag trip 501: not found",
            "trip_id": 501,
        }
