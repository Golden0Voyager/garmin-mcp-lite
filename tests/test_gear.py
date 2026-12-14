from __future__ import annotations

from unittest.mock import MagicMock

from garmin_mcp_lite.tools.gear import get_gear_list


class TestGetGearList:
    def test_returns_gear(self) -> None:
        result = get_gear_list()
        assert result["count"] == 1
        item = result["gear"][0]
        assert item["name"] == "Nike Vaporfly 3"
        assert item["distance_km"] == 450.0
        assert item["retired"] is False

    def test_distance_used_km_mirrors_distance_km(self) -> None:
        # garmin_activity_detail's gear section calls this distance_used_km;
        # both names must carry the same value or one of the tools reads empty.
        item = get_gear_list()["gear"][0]
        assert item["distance_used_km"] == item["distance_km"] == 450.0

    def test_filter_by_type_keeps_only_matches(self, mock_get_client: MagicMock) -> None:
        # Real gearTypeName values are "Shoes" / "Bike" / "Other", not a shoe subtype.
        mock_get_client.get_gear.return_value = [
            {"uuid": "g1", "customMakeModel": "Run Shoe", "gearTypeName": "Shoes"},
            {"uuid": "g2", "customMakeModel": "Bike", "gearTypeName": "Bike"},
        ]
        mock_get_client.get_gear_stats.return_value = {"totalDistance": 1000}

        shoes = get_gear_list(gear_type="shoes")
        assert shoes["count"] == 1
        assert shoes["gear"][0]["name"] == "Run Shoe"

        # Case-insensitive, and a miss is an empty list rather than an error.
        assert get_gear_list(gear_type="SHOES")["count"] == 1
        assert get_gear_list(gear_type="other") == {"count": 0, "gear": []}
