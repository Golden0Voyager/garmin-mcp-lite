import os
import sys
from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from mcp.server.fastmcp import FastMCP

from garmin_mcp_lite.tool_annotations import annotations_for
from garmin_mcp_lite.tools import (
    activities,
    body,
    challenges,
    coach,
    cycling,
    device,
    dive,
    events,
    gear,
    goals,
    health,
    healthkit,
    hr_trend,
    hrv,
    jetlag,
    ledger,
    race_prediction,
    records,
    status,
    strength,
    training,
    trends,
    weekly_stats,
    weight_sync,
    workouts,
    zones,
)


def _package_version() -> str:
    try:
        return version("garmin-mcp-lite")
    except PackageNotFoundError:  # running from a source tree with no install
        return "0.0.0+unknown"


mcp = FastMCP("garmin-mcp-lite")

# FastMCP takes no `version` argument, so the low-level server falls back to the
# version of the `mcp` package itself — clients then show serverInfo.version as
# e.g. "1.30.0", which is misleading in bug reports. InitializationOptions are
# built lazily inside run(), so assigning the attribute here is sufficient.
mcp._mcp_server.version = _package_version()

#: The public tool list, in the order clients see it. `tests/test_server.py`
#: pins these names, because they are the contract a client calls.
_TOOLS: tuple[tuple[str, Callable[..., Any]], ...] = (
    ("garmin_status", status.get_status),
    ("garmin_activities", activities.list_activities),
    ("garmin_activity_detail", activities.get_activity_detail),
    ("garmin_update_activity", activities.update_activity),
    ("garmin_training_plan", training.get_training_plan),
    ("garmin_training_status", training.get_training_status),
    ("garmin_scheduled_workouts", training.list_scheduled_workouts),
    ("garmin_training_load_trend", trends.training_load_trend),
    ("garmin_training_load_activities", trends.training_load_activities),
    ("garmin_performance_trend", trends.performance_trend),
    ("garmin_health", health.get_health_data),
    ("garmin_morning_status", health.get_morning_status),
    ("garmin_acclimation", health.get_acclimation),
    ("garmin_gear", gear.get_gear_list),
    ("garmin_device", device.get_device_info),
    ("garmin_hr_trend", hr_trend.get_hr_trend),
    ("garmin_weekly_stats", weekly_stats.get_weekly_stats),
    ("garmin_coach", coach.get_coach_plans),
    ("garmin_events", events.get_events),
    ("garmin_add_event", events.add_event),
    ("garmin_delete_event", events.delete_event),
    ("garmin_schedule_running_workout", workouts.schedule_running_workout),
    ("garmin_schedule_cycling_workout", workouts.schedule_cycling_workout),
    ("garmin_update_workout", workouts.update_workout),
    ("garmin_reschedule_workout", workouts.reschedule_workout),
    ("garmin_delete_workout", workouts.delete_workout),
    ("garmin_cycling_power", cycling.get_cycling_power),
    ("garmin_strength_analysis", strength.get_strength_analysis),
    ("garmin_goals", goals.get_goals),
    ("garmin_challenges", challenges.get_challenges),
    ("garmin_race_prediction", race_prediction.get_race_prediction),
    ("garmin_personal_records", records.get_personal_records),
    ("garmin_fastest_splits", records.get_fastest_splits),
    ("garmin_zones", zones.get_zones),
    ("garmin_body_composition", body.get_body_composition),
    ("garmin_add_body_composition", body.add_body_composition),
    ("garmin_sync_weight", weight_sync.sync_weight),
    ("garmin_sync_healthkit", healthkit.sync_healthkit),
    ("garmin_hrv_status", hrv.get_hrv_status),
    ("garmin_dive_logs", dive.get_dive_logs),
    ("garmin_ledger_read", ledger.read_ledger),
    ("garmin_jetlag_trips", jetlag.get_jetlag_trips),
    ("garmin_jetlag_status", jetlag.get_jetlag_status),
    ("garmin_add_jetlag_trip", jetlag.add_jetlag_trip),
    ("garmin_delete_jetlag_trip", jetlag.delete_jetlag_trip),
)

#: Offer only the tools that change nothing, for a client that should never be
#: able to write to the account.
READ_ONLY_ENV = "GARMIN_MCP_READ_ONLY"

_TRUTHY = ("1", "true", "yes")


def _read_only_requested() -> bool:
    """Whether this process asked for the read-only tool set.

    Resolved while the module is imported, because that is when the tools are
    registered: a flag parsed inside `main()` would arrive after the list is
    already built.
    """
    if os.environ.get(READ_ONLY_ENV, "").strip().lower() in _TRUTHY:
        return True
    return "--read-only" in sys.argv


def register_tools(target: FastMCP = mcp, *, read_only: bool | None = None) -> None:
    """Register every tool with its effect annotations.

    With `read_only`, the additive and destructive tools are left out entirely —
    a client cannot call what it was never offered, which is stronger than
    refusing at call time.
    """
    if read_only is None:
        read_only = _read_only_requested()
    for name, fn in _TOOLS:
        annotations = annotations_for(name)
        if read_only and not annotations.readOnlyHint:
            continue
        target.add_tool(fn, name=name, annotations=annotations)


register_tools()


def main():
    mcp.run()


if __name__ == "__main__":
    main()  # pragma: no cover - only reached when run as a script
