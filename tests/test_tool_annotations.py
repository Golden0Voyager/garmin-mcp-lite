"""Tests for the MCP effect annotations and the read-only tool set.

Without annotations a client has to treat every tool as equally risky, so the
registry is checked from both ends: every registered tool has an entry, and no
entry names a tool that is not registered. A typo on either side would otherwise
leave one tool offering the conservative "unknown" profile without anyone
noticing.
"""

from __future__ import annotations

import pytest
from mcp.server.fastmcp import FastMCP

from garmin_mcp_lite import server
from garmin_mcp_lite.tool_annotations import (
    ADDITIVE,
    ALL_TOOLS,
    DESTRUCTIVE,
    IDEMPOTENT,
    LOCAL_ONLY,
    READ_ONLY,
    annotations_for,
)


def _names(target: FastMCP) -> set[str]:
    return {tool.name for tool in target._tool_manager.list_tools()}


class TestRegistry:
    def test_registry_covers_exactly_the_registered_tools(self) -> None:
        assert _names(server.mcp) == set(ALL_TOOLS)

    def test_categories_do_not_overlap(self) -> None:
        assert not READ_ONLY & ADDITIVE
        assert not READ_ONLY & DESTRUCTIVE
        assert not ADDITIVE & DESTRUCTIVE

    def test_idempotent_names_are_writes(self) -> None:
        assert IDEMPOTENT <= (ADDITIVE | DESTRUCTIVE)

    def test_local_names_are_reads(self) -> None:
        assert LOCAL_ONLY <= READ_ONLY

    def test_overwriting_a_field_counts_as_destructive(self) -> None:
        # The old name or description is gone once the call returns; a client
        # should be able to see that before calling.
        annotations = annotations_for("garmin_update_activity")
        assert annotations.readOnlyHint is False
        assert annotations.destructiveHint is True

    def test_read_tools_outnumber_the_writes(self) -> None:
        # The README's "30 read / 13 write" split is only true while this holds.
        assert len(READ_ONLY) == 30
        assert len(ADDITIVE) + len(DESTRUCTIVE) == 13

    def test_unknown_name_is_refused(self) -> None:
        # Returning None would hand the client an "unknown risk" profile, which
        # is exactly the silent default this module exists to remove.
        with pytest.raises(KeyError, match="garmin_nope"):
            annotations_for("garmin_nope")


class TestAnnotations:
    def test_read_tool_changes_nothing(self) -> None:
        annotations = annotations_for("garmin_health")
        assert annotations.readOnlyHint is True
        assert annotations.destructiveHint is False
        assert annotations.idempotentHint is None
        assert annotations.openWorldHint is True

    def test_additive_tool_writes_without_destroying(self) -> None:
        annotations = annotations_for("garmin_add_body_composition")
        assert annotations.readOnlyHint is False
        assert annotations.destructiveHint is False
        # Another call adds another measurement.
        assert annotations.idempotentHint is False

    def test_delete_tool_is_destructive_and_idempotent(self) -> None:
        annotations = annotations_for("garmin_delete_workout")
        assert annotations.readOnlyHint is False
        assert annotations.destructiveHint is True
        assert annotations.idempotentHint is True

    def test_update_workout_overwrites_in_place_and_is_idempotent(self) -> None:
        annotations = annotations_for("garmin_update_workout")
        assert annotations.readOnlyHint is False
        assert annotations.destructiveHint is True
        assert annotations.idempotentHint is True

    def test_reschedule_workout_moves_date_and_is_idempotent(self) -> None:
        annotations = annotations_for("garmin_reschedule_workout")
        assert annotations.readOnlyHint is False
        assert annotations.destructiveHint is True
        assert annotations.idempotentHint is True

    def test_sync_is_idempotent_because_it_skips_what_garmin_holds(self) -> None:
        for name in ("garmin_sync_weight", "garmin_sync_healthkit"):
            assert annotations_for(name).idempotentHint is True

    def test_a_sync_that_can_delete_rows_is_destructive(self) -> None:
        # garmin_sync_weight deletes a bridged bare weight before writing the
        # scale's record; a client must see that before calling.
        annotations = annotations_for("garmin_sync_weight")
        assert annotations.readOnlyHint is False
        assert annotations.destructiveHint is True
        assert annotations.idempotentHint is True

    def test_local_tool_is_not_open_world(self) -> None:
        assert annotations_for("garmin_ledger_read").openWorldHint is False

    def test_every_registered_tool_carries_annotations(self) -> None:
        for tool in server.mcp._tool_manager.list_tools():
            assert tool.annotations is not None, f"{tool.name} reached a client unannotated"
            assert tool.annotations.readOnlyHint is not None


class TestReadOnlySwitch:
    def test_read_only_offers_every_read_tool_and_no_write(self) -> None:
        probe = FastMCP("read-only-probe")
        server.register_tools(probe, read_only=True)
        assert _names(probe) == set(READ_ONLY)

    def test_full_mode_registers_the_writes_too(self) -> None:
        probe = FastMCP("full-probe")
        server.register_tools(probe, read_only=False)
        assert _names(probe) == set(ALL_TOOLS)

    def test_env_var_turns_it_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(server.READ_ONLY_ENV, " yes ")
        monkeypatch.setattr(server.sys, "argv", ["garmin-mcp-lite"])
        assert server._read_only_requested() is True

    def test_flag_turns_it_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv(server.READ_ONLY_ENV, raising=False)
        monkeypatch.setattr(server.sys, "argv", ["garmin-mcp-lite", "--read-only"])
        assert server._read_only_requested() is True

    def test_neither_means_every_tool(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(server.READ_ONLY_ENV, "0")
        monkeypatch.setattr(server.sys, "argv", ["garmin-mcp-lite"])
        assert server._read_only_requested() is False
