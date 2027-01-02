"""MCP effect annotations for every registered tool, keyed by its public name.

The specification treats annotations as hints, but a client that receives none
has to assume the most conservative risk profile: it cannot tell `garmin_health`
from `garmin_sync_weight`, so every call is equally suspect. These sets are the
single source of truth for that distinction, and `annotations_for` refuses a name
it does not know — a new tool cannot reach a client with an implicit "unknown"
profile merely because nobody remembered this file.

Names are the strings clients call (`add_tool(name=...)`), because those are what
appear in `tools/list` and in a call.
"""

from __future__ import annotations

from mcp.types import ToolAnnotations

# Read a Garmin payload and change nothing.
READ_ONLY: frozenset[str] = frozenset(
    {
        "garmin_acclimation",
        "garmin_activities",
        "garmin_activity_detail",
        "garmin_body_composition",
        "garmin_challenges",
        "garmin_coach",
        "garmin_cycling_power",
        "garmin_device",
        "garmin_dive_logs",
        "garmin_events",
        "garmin_fastest_splits",
        "garmin_gear",
        "garmin_goals",
        "garmin_health",
        "garmin_hr_trend",
        "garmin_hrv_status",
        "garmin_jetlag_status",
        "garmin_jetlag_trips",
        "garmin_ledger_read",
        "garmin_morning_status",
        "garmin_performance_trend",
        "garmin_personal_records",
        "garmin_race_prediction",
        "garmin_scheduled_workouts",
        "garmin_status",
        "garmin_strength_analysis",
        "garmin_training_load_activities",
        "garmin_training_load_trend",
        "garmin_training_plan",
        "garmin_training_status",
        "garmin_weekly_stats",
        "garmin_zones",
    }
)

# Write a new record or schedule a new resource. Repeating one of these can add
# another record, so they are not assumed idempotent.
ADDITIVE: frozenset[str] = frozenset(
    {
        "garmin_add_body_composition",
        "garmin_add_event",
        "garmin_add_jetlag_trip",
        "garmin_schedule_cycling_workout",
        "garmin_schedule_running_workout",
        "garmin_sync_healthkit",
    }
)

# Remove state that already exists, or overwrite a field whose previous value is
# gone once the call returns.
DESTRUCTIVE: frozenset[str] = frozenset(
    {
        "garmin_delete_event",
        "garmin_delete_jetlag_trip",
        "garmin_delete_workout",
        "garmin_update_activity",
        # Overwrites the template's steps/name in place; the old steps are gone.
        "garmin_update_workout",
        # Moves a schedule entry off its old date to a new one.
        "garmin_reschedule_workout",
        # It may delete a bridged bare weight after writing the scale's record.
        "garmin_sync_weight",
    }
)

# Repeat calls that leave the account where the first call left it. The two
# syncs skip a weighing Garmin already holds (same moment within three minutes),
# so re-running writes nothing. A repeated delete may raise because the target is
# gone, but it changes nothing further.
IDEMPOTENT: frozenset[str] = frozenset(
    {
        "garmin_delete_event",
        "garmin_delete_jetlag_trip",
        "garmin_delete_workout",
        "garmin_sync_healthkit",
        "garmin_sync_weight",
        # Setting the same name, description or type twice leaves the field
        # where the first call left it.
        "garmin_update_activity",
        # Re-sending the same template body leaves the template unchanged.
        "garmin_update_workout",
        # Moving an already-moved schedule to the same date is a no-op.
        "garmin_reschedule_workout",
    }
)

# Tools that never leave this machine.
LOCAL_ONLY: frozenset[str] = frozenset({"garmin_ledger_read"})

ALL_TOOLS: frozenset[str] = READ_ONLY | ADDITIVE | DESTRUCTIVE


def annotations_for(name: str) -> ToolAnnotations:
    """Return the annotations for a registered tool name.

    Raises:
        KeyError: the name is in neither category set. That is deliberate: an
            unannotated tool would silently inherit the most conservative
            profile, which is the state this module exists to end.
    """
    if name not in ALL_TOOLS:
        raise KeyError(f"{name!r} has no MCP annotations; add it to tool_annotations.py")
    read_only = name in READ_ONLY
    return ToolAnnotations(
        readOnlyHint=read_only,
        destructiveHint=name in DESTRUCTIVE,
        # Unset for reads: the specification ignores it when readOnlyHint is
        # true. For writes it is a real claim either way, so only the five that
        # survive a repeat say True.
        idempotentHint=None if read_only else name in IDEMPOTENT,
        openWorldHint=name not in LOCAL_ONLY,
    )
