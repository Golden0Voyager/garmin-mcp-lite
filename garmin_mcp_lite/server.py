from importlib.metadata import PackageNotFoundError, version

from mcp.server.fastmcp import FastMCP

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
    health,
    healthkit,
    hr_trend,
    hrv,
    ledger,
    race_prediction,
    records,
    status,
    strength,
    training,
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

mcp.add_tool(status.get_status, name="garmin_status")
mcp.add_tool(activities.list_activities, name="garmin_activities")
mcp.add_tool(activities.get_activity_detail, name="garmin_activity_detail")
mcp.add_tool(training.get_training_plan, name="garmin_training_plan")
mcp.add_tool(training.get_training_status, name="garmin_training_status")
mcp.add_tool(health.get_health_data, name="garmin_health")
mcp.add_tool(gear.get_gear_list, name="garmin_gear")
mcp.add_tool(device.get_device_info, name="garmin_device")
mcp.add_tool(hr_trend.get_hr_trend, name="garmin_hr_trend")
mcp.add_tool(weekly_stats.get_weekly_stats, name="garmin_weekly_stats")
mcp.add_tool(coach.get_coach_plans, name="garmin_coach")
mcp.add_tool(events.get_events, name="garmin_events")
mcp.add_tool(events.add_event, name="garmin_add_event")
mcp.add_tool(events.delete_event, name="garmin_delete_event")
mcp.add_tool(workouts.schedule_running_workout, name="garmin_schedule_running_workout")
mcp.add_tool(workouts.schedule_cycling_workout, name="garmin_schedule_cycling_workout")
mcp.add_tool(workouts.delete_workout, name="garmin_delete_workout")
mcp.add_tool(cycling.get_cycling_power, name="garmin_cycling_power")
mcp.add_tool(strength.get_strength_analysis, name="garmin_strength_analysis")
mcp.add_tool(challenges.get_challenges, name="garmin_challenges")
mcp.add_tool(race_prediction.get_race_prediction, name="garmin_race_prediction")
mcp.add_tool(records.get_personal_records, name="garmin_personal_records")
mcp.add_tool(records.get_fastest_splits, name="garmin_fastest_splits")
mcp.add_tool(zones.get_zones, name="garmin_zones")
mcp.add_tool(body.get_body_composition, name="garmin_body_composition")
mcp.add_tool(body.add_body_composition, name="garmin_add_body_composition")
mcp.add_tool(weight_sync.sync_weight, name="garmin_sync_weight")
mcp.add_tool(healthkit.sync_healthkit, name="garmin_sync_healthkit")
mcp.add_tool(hrv.get_hrv_status, name="garmin_hrv_status")
mcp.add_tool(dive.get_dive_logs, name="garmin_dive_logs")
mcp.add_tool(ledger.read_ledger, name="garmin_ledger_read")


def main():
    mcp.run()


if __name__ == "__main__":
    main()  # pragma: no cover - only reached when run as a script
