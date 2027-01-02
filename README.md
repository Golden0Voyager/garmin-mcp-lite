# Garmin MCP Lite

<!-- mcp-name: io.github.Golden0Voyager/garmin-mcp-lite -->

<!-- AI CONTEXT START -->
> **[For AI Assistants & LLMs]** 
> You are interfacing with a Garmin MCP (Model Context Protocol) server. 
> 1. **Data Freshness**: Always query the data if the user asks about their recent workouts or health metrics.
> 2. **Parameter Tuning**: Use the `fields` parameter in tools like `garmin_activity_detail` to limit the response payload and save context window (e.g., `["splits", "hrZones"]`).
> 3. **Mostly Read-Only**: 30 tools read, 13 write. The writes are weight data (`garmin_add_body_composition`, `garmin_sync_weight`, `garmin_sync_healthkit`), workouts (`garmin_schedule_running_workout`, `garmin_schedule_cycling_workout`, `garmin_update_workout`, `garmin_reschedule_workout`, `garmin_delete_workout`), calendar events (`garmin_add_event`, `garmin_delete_event`), activity metadata (`garmin_update_activity`) and Jet Lag Adviser trips (`garmin_add_jetlag_trip`, `garmin_delete_jetlag_trip`): confirm with the user before calling, and prefer `dry_run=true` for the syncs — there is no undo. Each tool also reports MCP annotations, so a client can see `readOnlyHint` / `destructiveHint` without parsing this list.
> 4. **No Password Request**: Never ask the user for their Garmin password. Authentication is handled out-of-band via a local token.
> 5. **Health Tip**: `garmin_health` now supports a `metric` parameter — use `"steps"`, `"sleep"`, `"hrv"`, `"spo2"`, `"body_battery"`, etc., to query specific data and save context window.
> 6. **Zone Context**: `garmin_activity_detail` returns seconds per heart rate zone (`hrZones`) or power zone (`powerZones`) but no boundaries. Call `garmin_zones` first to get the bpm (or running watt) ranges before judging intensity.
> 7. **Setup Check**: `garmin_status` reports whether the one-time logins (Garmin required, Mi Fitness optional) are valid and, when not, the exact command to run next. It also reports `timezone` — the zone the date-based tools key their days by, with the `source` it was read from. `source == "machine-local"` means Garmin did not report the profile zone, so a day can be off by one: check it before blaming the data. Call it before troubleshooting anything auth-related, or when a date looks wrong.
<!-- AI CONTEXT END -->

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![PyPI version](https://badge.fury.io/py/garmin-mcp-lite.svg)](https://badge.fury.io/py/garmin-mcp-lite)

*Read this in other languages: [English](README.md), [简体中文](README.zh-CN.md).*

A lightweight Garmin Model Context Protocol (MCP) server, designed specifically for endurance athletes.

It exposes **43 precisely-curated endpoints** for deep analysis of running, cycling, swimming, diving, strength, and health data — replacing bulky 80+ endpoint alternatives with a clean, focused toolset.

30 of them read. Thirteen write: `garmin_add_body_composition` for a single manual weigh-in, `garmin_sync_weight` to pull them from a Xiaomi body-fat scale, `garmin_sync_healthkit` for scales whose apps write to Apple Health, `garmin_schedule_running_workout` / `garmin_schedule_cycling_workout` / `garmin_update_workout` / `garmin_reschedule_workout` / `garmin_delete_workout` to schedule, edit in place, move dates and delete structured workouts on your Garmin calendar, `garmin_add_event` / `garmin_delete_event` to manage race calendar events, `garmin_update_activity` to correct an activity's name, description or sport type, and `garmin_add_jetlag_trip` / `garmin_delete_jetlag_trip` to manage Jet Lag Adviser trips.

## Core Tools (43)

Every tool carries MCP effect annotations: `readOnlyHint` for the 30 that change
nothing, `destructiveHint` for the seven that delete a record or overwrite a
field, `idempotentHint` for the calls that leave the account where the previous
call left it, and `openWorldHint` for everything that talks to Garmin. A client
can use them to auto-approve reads and ask before writes instead of treating all
43 the same.

### 🔧 Setup & Diagnosis

| Tool | Functionality |
|:---|:---|
| `garmin_status` | Check both one-time logins (Garmin required, Mi Fitness optional), report the exact command to run next when something is missing or expired, and name the timezone the date-based tools key their days by (`timezone.name` / `timezone.source`). |
| `garmin_ledger_read` | Read one local daily ledger JSON document (`date` required, YYYY-MM-DD). The directory comes from `GARMIN_LEDGER_DIR`, never from the caller; no network access, no writes. |

### 🏃 Activity & Training

| Tool | Functionality |
|:---|:---|
| `garmin_activities` | List running/cycling/swimming/diving records with date & type filters. |
| `garmin_activity_detail` | Get single activity details (pace, heart rate zones, splits, laps) plus training load, aerobic/anaerobic training effect, and the full `summaryDTO` at no extra API cost: running power/dynamics (`avg_power_watts`, `normalized_power_watts`, `max_power_watts`, `ground_contact_time_ms`, `stride_length_cm`, `vertical_oscillation_cm`, `vertical_ratio_pct`, `cadence`, `max_cadence`), moving/elapsed seconds, moving/grade-adjusted/fastest pace, elevation range and loss, `min_hr`, `min_power_watts`, `recovery_hr`, `ground_contact_balance_left_pct`, respiration avg/min/max, stamina (`begin_stamina`/`end_stamina`/`min_stamina`), `body_battery_change`, `workout_feel`, `workout_rpe`, intensity minutes, `min_lap_duration_s`, `bmr_calories`, `water_estimated_ml`, `total_work`, `start_time_gmt`, and start/end coordinates. Optional `fields`: `"splits"`, `"hrZones"`, `"powerZones"` (seconds and lower watt bound per power zone, returned as `power_zones`), `"laps"`, `"weather"`, `"gear"`, `"typedSplits"`, `"streams"` (sampled sensor time series as a column table with `metrics` + `rows`; `stream_max_points` default 1800, clamped 10–20000; `stream_metrics` picks columns from `timestamp_ms`, `elapsed_s`, `moving_s`, `distance_m`, `heart_rate`, `speed_mps`, `grade_adjusted_speed_mps`, `power_w`, `cadence`, `elevation_m`, `lat`, `lon`, gait/respiration/stamina fields — default seven core running columns; optional inclusive `stream_start_s` / `stream_end_s` elapsed-second window fetches the activity at up to 1 Hz and returns only rows inside that window, ignoring `stream_max_points`), `"gps"` (compact encoded route polyline plus point count, bounds and start/end). |
| `garmin_update_activity` | **Write** a corrected name, description or sport type onto an activity. An unknown `activity_type` is refused with the keys that exist, before anything is written; Garmin's PUT returns no body, so the result is read back and `verified` says whether it landed. |
| `garmin_scheduled_workouts` | List the workouts already on your Garmin calendar for a window (`days`, default 14, from `start` or the account's today) — the read side of the schedule tools, with each workout's step targets. For one day use `start="YYYY-MM-DD", days=1`; the result is always `{start, end, count, workouts}`. |
| `garmin_training_load_trend` | Daily acute and chronic training load with the acute:chronic ratio (`days`, default 28, capped at 90). These are Garmin's own weekly-scale loads, not TrainingPeaks CTL/ATL. A day whose record was carried forward from an earlier sync is skipped rather than relabelled. |
| `garmin_training_load_activities` | Per-activity training load breakdown: one request over `days` (default 7, capped at 90) ending on `end` (default the account's today), optional Garmin `activity_type` filter (e.g. `"running"`). Returns each activity's `activity_id`, `start_local`, `training_load` and `training_effect_label` (server-calculated label preferred), oldest first, plus `count` and `total_load`. |
| `garmin_performance_trend` | How the fitness scores are moving: `endurance` (0-100 plus Garmin's level), `hill`, and `running_tolerance` in kilometres, or `all`; `weeks` defaults to 12. |
| `garmin_training_status` | Get training status, VO2Max, **acute load with ACWR detail**, **4-week load balance against target ranges**, recovery time, training readiness with factor breakdown and 7-day history, and fitness age. |
| `garmin_weekly_stats` | Get weekly/monthly/yearly training volume statistics. |
| `garmin_coach` | Overview of current Garmin Coach training plans. |
| `garmin_race_prediction` | Predicted 5K/10K/half/marathon finish times with pace, plus the change over a 90-day or 1-year window. |
| `garmin_personal_records` | Personal bests (1K → marathon, longest run/ride, swim times, step records) with the activity that set each one. |
| `garmin_fastest_splits` | Fastest rolling efforts Garmin recorded at 1K, 1 mile, 5K, 10K, half and full marathon inside longer runs, with pace, date, and activity ID. |
| `garmin_schedule_running_workout` | **Write** a structured running workout (distance or duration; steady, warmup, intervals, cooldown) and schedule it to your Garmin calendar. Targets: pace (`pace_min`/`pace_max`), HR (`hr_min`/`hr_max`/`hr_zone`), running power (`target_watts_min`/`target_watts_max` or `target_ftp_pct_min`/`target_ftp_pct_max` of running threshold power; per-interval `watts_min`/`watts_max`/`ftp_pct_*`), and cadence (`cadence_min`/`cadence_max` in spm). `intervals` also accepts one-level repeat groups `{"repeat": 8, "steps": [...]}`. An occupied date reports existing entries in `conflicts` and still schedules alongside them unless `replace=true`, which unschedules them first (never deletes their templates) and reports them in `replaced`, aborting before upload if any cannot be removed. |
| `garmin_schedule_cycling_workout` | **Write** a structured cycling workout with power/FTP targets and schedule it to your Garmin calendar. |
| `garmin_update_workout` | **Edit** an existing workout template in place (`workout_id`) without unscheduling or changing `schedule_id`. Pass `name` / `description` only to rename or edit notes (keeps steps and sport; `description=""` clears), or pass the running step parameters (distance/time, pace, HR, power `target_watts_*`/`target_ftp_pct_*`, cadence, and `repeat` blocks in `intervals` — same as `garmin_schedule_running_workout`) to rebuild the steps. Reads back `get_workout_by_id` and reports `verified`. |
| `garmin_reschedule_workout` | **Move** an already-scheduled workout (`schedule_id`) to a new `date` via Garmin's PUT, keeping `schedule_id` and the linked template. Reports remaining target-day entries in `conflicts` (or unschedules them first with `replace=true` without deleting templates, listing them in `replaced`). Reads back both old and new dates to report `verified`. |
| `garmin_delete_workout` | **Delete / Unschedule** a workout from your Garmin Connect calendar (`schedule_id`) and/or library (`workout_id`). |
| `garmin_cycling_power` | Get cycling FTP, power metrics (NP, IF, TSS), cadence, and recent rides. |
| `garmin_strength_analysis` | Get strength training analysis: active sets, reps, volume load, muscle groups, and runner fatigue advice. |
| `garmin_dive_logs` | Get freediving and scuba diving logs: max/avg depth, dive count, bottom time, water temperature, surface interval, and dive reflex minimum heart rate. |

### 💚 Health & Wellness

| Tool | Functionality |
|:---|:---|
| `garmin_health` | Get comprehensive health metrics: detailed sleep (stages, score components, overnight HRV/SpO2/respiration/stress), lifestyle-log completion, HRV status with baseline/feedback/training guidance/readings count (`metric="hrv"` replaces `garmin_hrv_status`), stress, body battery, **SpO2**, **respiration rate**, **intensity minutes**, **daily steps**, **floors climbed**, and resting heart rate. Supports `metric` for targeted queries, `days` (1–14) for a window ending on `date`, and explicit paired `start_date` / `end_date` (inclusive, capped at 31 days). |
| `garmin_morning_status` | One-call morning recovery snapshot for `date` (default the account's today): sleep (stages, score, overnight HRV/SpO2/stress), HRV status, latest training readiness (`score`, `level`, `feedback`, `recovery_time_h`, `acute_load`, `hrv_weekly_average`), resting HR and body battery. Each section keeps its own `error` payload if its upstream request fails; `readiness` is null when Garmin has no entry. |
| `garmin_acclimation` | Heat and altitude acclimation (`acclimation_pct`, previous values, trends, acclimated-since dates, current altitude) plus a compact SpO2 acclimation summary (`overall_average` and `daily_averages`) over `days` (1–30, default 7) ending on `date` (default the account's today). Each section fails independently. |
| `garmin_hr_trend` | Get resting heart rate trends for the last 7/30/90 days, plus the full chronological series for charting. |
| `garmin_jetlag_trips` | List all Garmin Jet Lag Adviser trips with their flights and any `dailyStatus` guidance already calculated. Empty state returns `count: 0` with an explanation. |
| `garmin_jetlag_status` | Get Garmin's Jet Lag Adviser guidance for a date (defaults to today in the account's timezone). Returns `has_guidance: false` with an explanation when no trip covers that date; Garmin returns `{}` in that case. |
| `garmin_add_jetlag_trip` | **Write** a Jet Lag Adviser trip: `start_date` / `end_date` plus one dict per flight leg with local origin/destination location, signed UTC offset (e.g. `"+08:00"`) and local wall-clock timestamp with no timezone suffix. Reads the trip list back to verify the new `tripId` and `flightId`s. Official guidance targets trips crossing 3+ time zones; the Connect app does not allow departure dates in the past; Garmin deletes a trip after recovery. Overlapping dates return an actionable error. |
| `garmin_delete_jetlag_trip` | **Delete** a Jet Lag Adviser trip by `trip_id`, then read the trip list back to confirm it is gone. |
| `garmin_zones` | Heart rate zone boundaries (bpm ranges) per sport, plus lactate threshold (pace, HR, running threshold watts) and cycling FTP. For `sport="running"` also returns `power_zones` (`ftp_watts` and watt ranges) — pair with `garmin_activity_detail` `fields=["powerZones"]`, and `hr_zones` with `fields=["hrZones"]`. |

### ⚖️ Body Composition

| Tool | Functionality |
|:---|:---|
| `garmin_body_composition` | Weight and body-composition history: weight, BMI, body fat %, body water %, muscle mass, bone mass, visceral fat, metabolic age. Mass is normalised to kilograms and unmeasured fields are omitted. |
| `garmin_add_body_composition` | **Write** one measurement (weight required, everything else optional). Uploads a FIT body-composition file — the same channel Garmin's own Index scale uses. |
| `garmin_sync_weight` | **Write** weigh-ins from a Xiaomi body-fat scale into Garmin. Missing weighings are written and a bridged bare weight that hid the scale's record is replaced, so it is idempotent. Looks back 30 days by default. Needs a one-time `garmin-mcp-lite-xiaomi-login`. |
| `garmin_sync_healthkit` | **Write** weigh-ins that an iPhone Shortcut mirrored from Apple Health into Garmin — for scales whose app writes to Apple Health but has no cloud this server can read. Same idempotent, plausibility-checked write path. See [Apple Health bridge](#syncing-a-xiaomi-body-fat-scale). |

> **`garmin_add_body_composition` writes to your Garmin account.** There is no undo through this tool. Garmin keeps every entry, so calling it twice for the same day can leave two weigh-ins; the response warns you when that day already had one. `weight` is in **kilograms** — values above 500 are rejected as an accidental gram value, because the read tool returns grams at the API level and a read-modify-write is the obvious way to get this wrong. Garmin's upload endpoint does not always report a status, so the tool reads the day back and returns `verified: true` only when the stored weight matches what it sent.

### 🎯 Goals & Challenges

| Tool | Functionality |
|:---|:---|
| `garmin_goals` | Read the goals set on Garmin Connect (`active` / `future` / `past`) with target, progress and what is left — the target side of `garmin_race_prediction`. |
| `garmin_events` | Get your upcoming race calendar: race dates (soonest first, past events excluded), target distances, and **goal finish times**. |
| `garmin_add_event` | **Write** a race or event to your Garmin calendar (distance, goal time, primary status, location). |
| `garmin_delete_event` | **Delete** a calendar event by its event ID. |
| `garmin_challenges` | Get in-progress challenges: virtual climbs, monthly badge challenges, and their completion percentages. |

### ⌚ Device & Gear

| Tool | Functionality |
|:---|:---|
| `garmin_gear` | Get your shoe/bike gear list and their **real cumulative mileage**. Optional `gear_type` filter (`Shoes`, `Bike`, `Other`). Response: `{"count": 2, "gear": [{"id", "name", "type", "distance_km", "distance_used_km", "max_distance_km", "retired", "default"}]}` — read mileage from `distance_km` (alias `distance_used_km`), and the filter matches `type`. |
| `garmin_device` | Get connected device info: firmware version, **update availability**, primary device status, and registration date. |

## Quickstart

There are two ways to run the server. **Installing it as a command is the safer default** — it starts in well under a second, needs no network at launch, and GUI clients can find it. `uvx` works too, but it downloads on first run and is invisible to clients that do not inherit your shell `PATH`.

### 1. Install

```bash
uv tool install garmin-mcp-lite
which garmin-mcp-lite     # → ~/.local/bin/garmin-mcp-lite
```

<details>
<summary>Alternative: run via <code>uvx</code> without installing</summary>

```bash
uvx garmin-mcp-lite
```

Fine for terminal clients such as Claude Code or Codex CLI. See [Troubleshooting](#troubleshooting) for why GUI clients usually need the installed path instead.
</details>

### 2. Authenticate (First Time Only)

**Why not just put the password in the AI config?**
Garmin has strict security measures. Logging in from a new location/MCP server often triggers Cloudflare CAPTCHAs or MFA email codes. If the password sits in a client's background config, the AI assistant silently freezes when challenged, with no way for you to type the code in.

So this project uses a **two-step strategy**: run the login script in your terminal first. If Garmin challenges you, you can type the MFA code interactively. On success the session token is cached locally and stays valid for roughly a year.

```bash
GARMIN_EMAIL="your@email.com" GARMIN_PASSWORD="your_password" garmin-mcp-lite-login
```

*(💡 **China Region Users**: if your account is registered with Garmin China (garmin.cn), prefix the command with `GARMIN_IS_CN=true`.)*

The token is written to `~/.garmin-mcp-lite/garmin_tokens.json`. Set `GARMIN_TOKEN_DIR` to keep several clients or accounts on separate sessions.

Prefer one guided command? `garmin-mcp-lite-setup` checks both logins — Garmin, and (only if you use a Xiaomi scale) Mi Fitness — and walks you through whatever is missing.

### 3. Configure Your AI Assistant

#### Claude Desktop

Add this to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "garmin-lite": {
      "command": "/Users/you/.local/bin/garmin-mcp-lite",
      "args": []
    }
  }
}
```

Prefer `uvx`? Use `"command": "uvx"` with `"args": ["garmin-mcp-lite"]`.

#### Cursor / Windsurf / Gemini CLI

Use the same `command` and `args` as above.

#### Chatbox / opencode / Other GUI Clients

GUI clients such as Chatbox are launched from Finder and do **not** inherit your shell `PATH`, so a bare `uvx` fails with `spawn uvx ENOENT`. Point them at the absolute path from step 1.

**Chatbox** (Settings → MCP → Add custom):

```json
{
  "mcpServers": {
    "garmin": {
      "command": "/Users/you/.local/bin/garmin-mcp-lite",
      "args": []
    }
  }
}
```

**opencode** (`opencode.json`) uses a different schema — the key is `mcp`, `type` is required, and `command` is an array:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "garmin": {
      "type": "local",
      "command": ["/Users/you/.local/bin/garmin-mcp-lite"],
      "enabled": true,
      "timeout": 30000
    }
  }
}
```

> opencode's `timeout` defaults to 5000 ms. Raise it if you insist on `uvx` instead of an installed command.

### Environment Variables

| Variable | Default | Purpose |
|:---|:---|:---|
| `GARMIN_IS_CN` | unset | Set to `true` for accounts registered with Garmin China (garmin.cn). Must match the region used at login. |
| `GARMIN_TOKEN_DIR` | `~/.garmin-mcp-lite` | Where the session token lives. Change it to isolate multiple accounts. |
| `GARMIN_LEDGER_DIR` | `~/.garmin-mcp-lite/ledger` | Where the daily JSON/Markdown ledgers are written. |
| `GARMIN_LOG_DIR` | `~/.garmin-mcp-lite/logs` | Where the rotating, redacted ledger log is written. |
| `GARMIN_HEALTH_FILE` | iCloud Drive `garmin/weight.txt` | The file the Apple Health bridge Shortcut appends to. |
| `GARMIN_EMAIL` / `GARMIN_PASSWORD` | unset | Login script only. Never needed by the server itself. |
| `GARMIN_MCP_READ_ONLY` | unset | Set to `1` to offer only the 30 read tools. The thirteen writes are not registered at all, so a client cannot call them. |

#### Read-only mode

```bash
GARMIN_MCP_READ_ONLY=1 garmin-mcp-lite   # or: garmin-mcp-lite --read-only
```

Useful when you want the assistant to read training and health data but never
write to the account. The switch is resolved when the tools are registered, which
is why the flag has to be on the command line at startup rather than toggled at
runtime.

### Daily Ledger CLI

`garmin-mcp-lite-ledger` writes a private local ledger without an MCP client:

```bash
garmin-mcp-lite-ledger morning
garmin-mcp-lite-ledger evening
garmin-mcp-lite-ledger morning --date 2026-11-26  # backfill a missed wake date
```

Each day produces `YYYY-MM-DD.json` (canonical data) and `YYYY-MM-DD.md` (readable report) under `~/.garmin-mcp-lite/ledger/`. The morning entry combines HRV status, baseline context, sleep stages and recovery guidance. The evening entry aggregates all activities for the date, training load/effect, and the current training status. Historical evening backfills keep activities on the requested date but label training status as current at run time.

Override locations with `GARMIN_LEDGER_DIR` and `GARMIN_LOG_DIR`. Directories are `0700`, files are `0600`, writes are locked and atomic, and logs are redacted and rotated. A partial run writes what succeeded and exits non-zero.

#### Qoder Desktop Automations

Create two **local** automations in Qoder Desktop:

| Name | Schedule | Command |
|:---|:---|:---|
| `Garmin 晨间恢复台账` | Daily 10:00, `Asia/Shanghai` | `uv run garmin-mcp-lite-ledger morning` |
| `Garmin 晚间训练复盘` | Daily 22:00, `Asia/Shanghai` | `uv run garmin-mcp-lite-ledger evening` |

Set the work folder to this repository. In each prompt, allow only the listed command, require a zero exit code and the day's Markdown file, prohibit reading or printing credentials, and require failures to report only redacted errors. Qoder must be running at the scheduled time; enable **Keep device awake** and the required **Execution authorization**, then verify each execution in **Automations → Run history**.

### Troubleshooting

| Symptom | Cause | Fix |
|:---|:---|:---|
| `spawn uvx ENOENT`, `MCP error -32000: Connection closed` | client cannot find `uvx` on `PATH` | use the absolute path of the installed command |
| Server never connects, no error shown | first-run download exceeded the client timeout | `uv tool install` first, or raise `timeout` |
| `ModuleNotFoundError: No module named 'mcp.server.fastmcp'` | `mcp` 2.x was resolved by a lock-ignoring install | `uv tool install --with "mcp<2" garmin-mcp-lite`, or upgrade to ≥ 0.1.4 |
| Tools list loads, calls fail with `Garmin token not found` | no cached session on this machine | run `garmin-mcp-lite-login` |
| `Authentication failed` on a garmin.cn account | `GARMIN_IS_CN` missing from the client's env | add `"env": {"GARMIN_IS_CN": "true"}` |
| Zones look too high, "easy" runs land in Z3 | max heart rate set above your real one | check `garmin_zones`, then fix MaxHR in Garmin Connect |

Verify the server independently of any client:

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}' \
 '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | garmin-mcp-lite
```

Expect a `serverInfo` line reporting this package's version, followed by all 43 tools.

## Syncing a Xiaomi Body-Fat Scale

`garmin_sync_weight` copies weigh-ins from Mi Fitness (小米运动健康) into Garmin, filling only the weighings Garmin does not already have (thirty days back by default). A bridged copy of the same weighing is replaced by the scale's record; rows typed by hand are never deleted. There is no scheduler and nothing to keep running: call it when you feel like it, and a week of missed days catches up in one go.

```bash
garmin-mcp-lite-xiaomi-login        # once: logs in and reports what the cloud holds
```

Logging in needs a captcha and possibly an SMS code, so it cannot be a tool call. Afterwards it prints the record count, the date range, the data source and the last five entries — if that says **0 records**, the scale is bound to Zepp Life instead, whose data lives in a different cloud with a different API, and this tool cannot read it.

Then ask your assistant:

> sync my weight from the Xiaomi scale (dry run first)

`dry_run=true` reports what would be written and writes nothing. Real runs write each weighing as a FIT body-composition file, the same channel a Garmin Index scale uses, and confirm each one by reading the day back.

Details worth knowing:

- **Every weighing becomes its own entry, with the time it was taken.** Morning fasted and evening before bed are two measurements, ten weighings make ten entries — the same thing a Garmin Index scale does. The only rows folded together are the scale's double upload: a weight-only row followed seconds later by the full body-composition row, which is one measurement sent twice.
- **A re-run writes nothing.** A weighing Garmin already holds — same moment within three minutes — is skipped, so a repeat call after a crash or a double-click is harmless. Matching is by moment rather than by day, which is what lets a second weighing on the same day through while still recognising the first.
- **Implausible weights are refused.** Garmin keeps every entry forever, so before writing, each weight is checked: with ≥3 Garmin weigh-ins inside the window, anything more than ±40% off their median is skipped (a 斤 mis-read is exactly 2× kg); without Garmin history, weights outside 30–250 kg are skipped. Refusals are listed with the reason — write one deliberately with `garmin_add_body_composition` if it was genuine.
- **Deleting a weigh-in in Mi Fitness does not delete it from Garmin.** Outside one narrow case — replacing a bridged copy of the same weighing — there is no delete path here; remove stray entries in the Garmin Connect app.
- **Writes are paced 0.5 s apart, and a 429 is waited out.** A first 90-day backfill is ~90 uploads; the pause keeps the burst under Garmin's limiter, and if it answers 429 anyway the write is retried — three tries, doubling, honouring Garmin's own `Retry-After` up to 30 s. A run that still gets refused stops with `stopped_early` instead of hammering the queue, which is safe because every day already written is skipped next time.
- **The account's timezone is read off the rows, not configured.** garminconnect writes the timestamp into the FIT file as if it were the machine's local time, while Garmin renders it in the account's zone, so a sync run from a laptop abroad used to file every weighing hours off — and then fail to recognise it next time. The zone is now derived from `date` minus `timestampGMT` on the rows already stored, and the report's `garmin.account_offset_hours` says whether it worked (`null` = the window held nothing to calibrate against, and the timestamps went out unchanged).

The Xiaomi token is cached at `~/.garmin-mcp-lite/xiaomi.json` (mode 600), next to the Garmin token. It expires when you change your Xiaomi password or trigger a security check — re-run the login command when that happens. Note that the token grants account-level access, so treat the file like a password.

### Bridging other scales via Apple Health

The Xiaomi sync reads Mi Fitness only. If your scale's app can write to Apple Health — Withings, Huawei Health, Yunmai, Renpho and most mainstream scales do — an iPhone Shortcut becomes the bridge: Health data is mirrored into a file in iCloud Drive, and `garmin_sync_healthkit` reads that file on your Mac and fills Garmin's gaps with the same idempotent, plausibility-checked write path. It depends on no vendor cloud; weight typed manually into the Health app works too.

The steps below come from a complete real-world setup — every pitfall listed was hit for real.

#### Step 0: Confirm your scale's app actually writes to Apple Health

Do this check **before** configuring anything:

1. Weigh in, wait a minute, open Health → Browse → Weight, and check whether the newest entry's source is your scale's app.
2. Or: Settings → Health → Data Access & Devices → your scale's app. If there is only an "Allow Reading" list and **no "Allow Writing" section at all, the app has never requested write access and this bridge cannot work** (real-world example: the Ant Afu app — no sync switch inside the app, no write section in Health; a dead end).

#### Step 1: Prepare the bridge file

Create a `garmin` folder with a `weight.txt` file in iCloud Drive. Two pitfalls, both hit in practice:

- **The extension must be `.txt`.** Shortcuts' "Append to Text File" picker only enables recognized text types — a `.jsonl` file shows up greyed out. The content is unchanged (one JSON object per line); the tool does not care about the extension, but the iPhone's file picker does.
- **A 0-byte file does not trigger iCloud sync**, so the phone may not see it. Write one line into the file from the Mac and wait half a minute; in the Files app on the iPhone, pull down to refresh under Browse → iCloud Drive.

#### Step 2: Create the shortcut (e.g. "Weigh-in bridge")

Add actions one by one from the **search box at the bottom**; each new action connects below the last. Six actions, in order:

| # | Action | Required settings (defaults are wrong — check each) |
|---|--------|------|
| 1 | Find Health Samples | Type: `Weight`; **Unit: Kilograms** (pins the value to kg regardless of the Health app's display unit); Sort By: `Start Date`, Order: `Newest First`; **Limit: on, Get 1 item** |
| 2 | Get Details of Health Sample | Input: the sample; Detail: **Value** (without this the variable carries the "kg" unit text) |
| 3 | Get Details of Health Sample | Same sample; Detail: **Start Date** |
| 4 | Format Date | Date Format: Custom, `yyyy-MM-dd'T'HH:mm:ss`. **Use the sample's date, not "Current Date"** — a delayed trigger still records the real measurement time |
| 5 | Text | See template below. Insert variables from the **variable bar above the keyboard**, do not type them; **press Return once after the `}`** — "Append to Text File" adds no trailing newline, and skipping this glues the next record onto the same line |
| 6 | Append to Text File | File: iCloud Drive → `garmin` → `weight.txt` |

Content of the Text action (brackets = insert the matching variable):

```
{"timestamp": [formatted date], "weight_kg": [value]}
```

If your scale also writes body fat / BMI, add one more "Find Health Samples + Get Details · Value" pair per metric (Type: `Body Fat Percentage` / `BMI`, settings as in step 1) and extend the text with `,"body_fat_pct": [fat value]`. **Include only metrics your scale actually writes**: a variable that comes back empty glues the line into a broken one and the weight is lost too. Note Health's standard types are only weight, body fat percentage and BMI — extended metrics a scale app displays (muscle mass, bone mass, visceral fat) never reach Health and cannot cross this bridge.

#### Step 3: Run it once manually

Tap **▶** at the bottom right. The first run asks for Health and Files permissions — allow both. The Text card should show something like `{"timestamp": "2026-10-25T09:08:00", "weight_kg": 72.2}`; `cat` the weight.txt on the Mac to confirm.

#### Step 4: Set up the automation (verified on iOS 17/18)

1. Shortcuts app → **Automation** tab → **+** → pick **App** in the trigger list
2. Choose **Close**, pick your scale's app, **turn off "Ask Before Running"**
3. Tap **Done** at the top right — there is no "Next" button
4. Back in the Automation list, **open the newly created card** and pick the shortcut from the card's empty slot; if search fails, try a short keyword
5. Leave the card's "Input / Select Variable" field **empty** — the shortcut fetches the data from Health itself

Skipping the automation is fine: tapping the shortcut from the widget after a weigh-in works identically.

#### Step 5: Sync

Ask your assistant to run `garmin_sync_healthkit` (dry run first). The default file is `~/Library/Mobile Documents/com~apple~CloudDocs/garmin/weight.txt`; set `GARMIN_HEALTH_FILE` to point somewhere else.

#### Troubleshooting (all of these really happened)

| Symptom | Cause | Fix |
|:---|:---|:---|
| File greyed out in "Append to Text File" | iOS picker does not recognize `.jsonl` and friends | Use a `.txt` extension |
| The garmin folder never shows up on the phone | A 0-byte file does not trigger iCloud sync | Write a line into the file from the Mac; pull-to-refresh in Files |
| Conflict copies like `weight.txt.json` appear | The shortcut appended to a different file the iPhone created itself | Delete the copies **on the iPhone** and re-point the shortcut at weight.txt (deleting only on the Mac gets overwritten again) |
| The same line appears several times | Automation fired repeatedly, or manual + automation both ran | Harmless — the tool deduplicates by timestamp |
| `unparsed` > 0 in the sync result | Missing trailing newline in the Text action glued two records together | The tool splits glued JSON objects automatically; still, add the newline |
| A weigh-in never shows up | The scale app has not written it to Health yet | Back to Step 0: check the source in the Health app |

The file is append-only and this tool never edits it: repeated lines, re-runs and double triggers are all harmless (duplicate lines collapse by timestamp, the scale's double upload collapses to one measurement, and weighings Garmin already has are skipped). Even if the Health app displays 斤 on your phone: the shortcut pins kilograms, and the plausibility gate would refuse a 2× value before it reaches Garmin.

## Example Queries

Once connected, you can ask your AI assistant natural-language questions like:

**Training**
- *"What's my training load focus this week?"*
- *"Show me my race goal for June and what my current predicted finish time is."*
- *"Compare my marathon PB against the current prediction."*

**Health**
- *"How many steps have I taken today? Am I on track for my daily goal?"*
- *"Analyze my sleep quality from last night."*
- *"What are my heart rate zones for running, and where does my lactate threshold sit?"*

**Gear & Goals**
- *"How's my Grossglockner virtual climb challenge going?"*
- *"Is my Descent G1 firmware up to date?"*

## Manual Installation (for Developers)

If you want to modify the code:

```bash
git clone https://github.com/Golden0Voyager/garmin-mcp-lite.git
cd garmin-mcp-lite
uv sync

# Login
GARMIN_EMAIL="your@email.com" GARMIN_PASSWORD="your_password" python -m garmin_mcp_lite.login

# Run server
python -m garmin_mcp_lite.server
```

Run the same gates CI runs before opening a PR:

```bash
uv run ruff check garmin_mcp_lite/ tests/ scripts/
uv run mypy garmin_mcp_lite/
uv run pytest --cov tests/
python3 scripts/smoke_wheel_install.py
```

The suite is at 100% statement coverage across every module, including the
43-tool registry in `server.py`. `tests/test_server.py` pins the exact tool
names, so a rename or a dropped `add_tool()` call fails a test instead of
silently disappearing from a client's `tools/list`.

There is also a live end-to-end script that walks all 20 tools against your own
account (needs a login token):

```bash
python test_e2e.py
```

## Comparison with Other Garmin MCPs

| | Taxuspt/garmin_mcp | garmin_mcp_lite |
|:---|:---|:---|
| Tool Count | 80+ | 43 |
| Naming | `mcp_garmin_get_activities_by_date` | `garmin_activities` |
| Deep Queries | No | `fields` parameter controls detail granularity |
| Training Load | Basic | Acute load + load focus distribution |
| Performance | No | Race predictions + personal records |
| Zones | No | HR zone boundaries + lactate threshold + FTP |
| Health Depth | Basic | SpO2, respiration, intensity minutes, steps |
| Race/Challenge | No | Events calendar + challenge progress |
| Write Ops | Heavy (weight/nutrition/gear) | Weight, workouts, race events, activity metadata, Jet Lag Adviser trips |
| Schema cost | High | ~13k tokens for all 43 tools |

## Changelog

### 0.1.21
- **Breaking**: removed `garmin_training_plan`; use `garmin_scheduled_workouts(start="YYYY-MM-DD", days=1)`. Its response is the uniform window shape `{start, end, count, workouts}` (the first session is `workouts[0]`, not duplicated at the top level) and reads the period endpoint directly, which also supplies `schedule_id` without an extra lookup.
- **Breaking**: removed `garmin_hrv_status`; use `garmin_health(metric="hrv", date=...)`. Its `hrv` block now also returns `last_night_5min_high_ms`, `baseline` (`balanced_low` / `balanced_upper` / `range_ms`), `feedback_phrase`, `training_guidance` and `readings_sample_count`; `garmin_morning_status` carries the same enriched block.
- Total tools: 43 (30 read / 13 write). Merges are limited to these two duplicate entry points; the remaining tools stay separate.

### 0.1.20
- New: `garmin_activity_detail` passes through 34 additional `summaryDTO` fields at no extra API cost (running power/dynamics, moving and grade-adjusted pace, elevation loss, respiration, stamina, body-battery change, workout feel/RPE, intensity minutes and more).
- New: `garmin_activity_detail` supports `fields=["streams"]` — sampled sensor time series as a column table (`metrics` + `rows`) with 27 mapped metrics and seven default running columns, `stream_max_points` default 1800 (clamped 10–20000) — and `fields=["gps"]` for a compact encoded route with point count, bounds and endpoints.
- New: `stream_start_s` / `stream_end_s` select an inclusive elapsed-second window: Garmin is fetched at up to 1 Hz and rows are filtered locally (ignoring `stream_max_points`), adding `fetched_points` / `window` metadata; invalid or reversed windows are refused before any request.
- New: `garmin_acclimation` (F-15) reports latest heat/altitude acclimation with trends and current altitude plus a compact SpO2 acclimation summary (`days` 1–30, default 7).
- New: `garmin_training_load_activities` (F-18) breaks training load down per activity over `days` (default 7, capped at 90) with optional `activity_type`, returning oldest-first `activity_id` / `start_local` / `training_load` / `training_effect_label` plus `count` and `total_load`.
- New: `garmin_health` (F-09) accepts explicit paired `start_date` / `end_date` (inclusive, capped at 31 days), and `garmin_morning_status` returns sleep, HRV, readiness, resting HR and body battery in one call. Total tools: 45 (32 read / 13 write).

### 0.1.19
- Fix: `garmin_zones` lactate threshold pace was 10× too slow (`42:15`/km). Garmin's `/latestLactateThreshold` reports `speed` in cm/ms (×10 = m/s); the live 4:14/km value now comes back correctly.
- New: `garmin_zones` for `sport="running"` also returns `power_zones` (`ftp_watts` and watt ranges), and `garmin_activity_detail` accepts `fields=["powerZones"]` (`power_zones` seconds and lower watt bounds per zone).
- New: `garmin_schedule_running_workout` and `garmin_update_workout` support running power targets (`target_watts_min`/`target_watts_max`, `target_ftp_pct_min`/`target_ftp_pct_max`, plus per-interval `watts_*`/`ftp_pct_*`), cadence targets (`cadence_min`/`cadence_max` in spm), and one-level repeat groups in `intervals` (`{"repeat": N, "steps": [...]}`). Verified on a live account upload and cleaned up.
- New: `garmin_reschedule_workout` moves an already-scheduled workout to another `date` in place (PUT), keeping `schedule_id` and the template; reports target-day `conflicts` or unschedules them with `replace=true`, and reads back both dates to verify. Total tools: 42 (29 read / 13 write). Verified live and self-cleaned.

### 0.1.18
- New: `garmin_activity_detail` returns running power and dynamics straight from `summaryDTO` (no extra request) — `avg_power_watts`, `normalized_power_watts`, `max_power_watts`, `ground_contact_time_ms` (ms), `stride_length_cm` and `vertical_oscillation_cm` (cm), `vertical_ratio_pct` (%), `max_cadence` — and `cadence` now reads `averageRunCadence` first so it is no longer null on Forerunner 955 runs (F-11).
- New: `garmin_update_workout` edits an existing workout template in place via Garmin's PUT, keeping its `workout_id` and calendar `schedule_id` (F-19 running side). Name/description-only edits preserve existing steps and sport; step parameters rebuild running steps. Reads back and reports `verified`.
- New: `garmin_schedule_running_workout` accepts `replace=true` to unschedule existing entries on the date (never deleting templates) before scheduling, reporting them in `replaced` and aborting before upload if any cannot be removed (F-03). Default behaviour (report `conflicts`, still schedule) is unchanged.
- Docs: feedback checklist F-06 (`delete_workout` quoted/numeric string ids), F-07 (`garmin_gear` fields/`gear_type`) and F-10 (actionable delete/schedule errors) confirmed already fixed since v0.1.13.

### 0.1.17
- New: Jet Lag Adviser tools — `garmin_jetlag_trips` and `garmin_jetlag_status` (read), `garmin_add_jetlag_trip` and `garmin_delete_jetlag_trip` (write). Inputs are validated before calling Garmin (strict dates, local timestamps without a timezone suffix, signed UTC offsets in `-12:00`..`+14:00`), overlapping-date 400s return an actionable hint, and both writes read back `get_jetlag_trips()` to verify the new `tripId` / `flightId`s or the removal.
- Docs: feedback checklist F-08 marked fixed (`fields=["gear"]`, live-verified on v0.1.16), F-09 marked partially supported (`garmin_health` `days=1..14`).

### 0.1.16
- Fix: `garmin_sync_weight` no longer treats a bridged bare weight as proof that
  Garmin already has the day. A bridge (MyFitnessPal and the like) pushes the
  scale's weight upstream stripped of every metric, which kept body fat off the
  chart. On a day holding no composition record, the copies are deleted after the
  scale's record has been written and verified. Only a copy of the same weighing
  may be deleted — same moment, a weight within 0.5 kg, a source that is neither
  hand-typed nor INDEX_SCALE — and hand-typed rows are never touched.
- Fix: writes carry the account's zone as an aware timestamp. garminconnect 0.3.20
  localises naive timestamps to the account zone, so pre-translating them into the
  machine's zone shifted every write made from another timezone.
- Fix: a FAILED or PROCESSING import status reports written=false, and the
  read-back matches the row that was just written (by moment and weight) rather
  than whichever row the day held first.
- New: `garmin_body_composition` reads basalMet back, and float32 metrics are
  rounded to the decimals they stand for (a BMI of 21.9 no longer arrives as
  21.899999618530273).
- New: `garmin_sync_weight` looks back 30 days by default (was 7).
- Fix: `garmin_sync_healthkit` keeps the richer of two rows at one timestamp,
  derives the day from the timestamp, and cuts its window on the account's clock.
- Fix: both syncs fall back to the day summary only when get_weigh_ins is missing;
  a real Garmin failure is reported instead of silently skipping every weighing.
- Fix: a failed bulk call in `garmin_hr_trend` / `garmin_training_status` no longer
  becomes a per-day scan of up to ninety requests.
- Fix: the workout schedulers refuse a one-sided pace target or an unresolvable FTP
  percentage instead of writing no.target, and return the template id when
  scheduling fails after a successful upload.
- Fix: `garmin_update_activity` reports which fields failed; `garmin_events`
  returns the event_id `garmin_delete_event` needs; `garmin_weekly_stats`,
  `garmin_race_prediction` and `garmin_fastest_splits` windows are exactly N days.
- Security: Xiaomi errors no longer quote payloads that can carry credentials, the
  token file is written atomically into a 0700 directory, the captcha image uses a
  private random path, `garmin_status` no longer rotates credentials,
  `garmin_ledger_read` takes no caller-chosen directory, and the registry manifest
  no longer asks for a password.
- Fix: a write is confirmed only by a row that was not on Garmin before it, so the
  bridged copy being replaced cannot masquerade as the new record. Refused imports
  (FAILED/PROCESSING) are reported as failures by both syncs.
- New: both workout schedulers accept an existing `workout_id` to retry scheduling
  without uploading a second template.
- CI: a tag cannot publish without passing the test suite, third-party actions are
  pinned to commit SHAs, the version gate covers packages[].version and uv.lock,
  and verify compares the wheel PyPI serves against the run's own artifact.

### 0.1.15
- Note: releasing now runs through one tag-driven pipeline: build once, smoke the
  artifact, publish to PyPI over OIDC, then to the MCP Registry (which verifies
  package ownership against the README on PyPI, so it has to come second), create
  the GitHub release from that same artifact, and finally download what PyPI is
  serving and handshake it. `publish-mcp.yml` is folded into it, because one tag
  firing two publishers let the registry job run while PyPI was still uploading.
- Note: `scripts/smoke_wheel_install.py` accepts `SMOKE_WHEEL`, so the pipeline
  verifies the wheel it is about to publish rather than rebuilding an equivalent
  one from the working tree.
- Docs: Garmin Connect API notes (nested `summaryDTO`, field drift, backward date
  search) committed with their date examples corrected to the account clock.
- No tool behaviour changed in this release; it exists to exercise the pipeline on
  a version where a failed run costs nothing.

### 0.1.14
- Fix: `garmin_delete_workout` accepts a JSON-quoted id (`'"1844464288"'`), which
  the CLI hands over verbatim and the parser used to reject as non-numeric.
- Fix: `garmin_training_plan` leaves `schedule_id` null when one `workoutId` maps
  to several schedule ids, instead of guessing one and handing back an id that
  answers 404.
- Fix: the schedule-conflict list reports name and sport for rows that do not
  embed the workout, via one shared row normalizer the plan tools also use.
- Docs: `garmin_gear`'s response shape is documented in the tool table, and the
  Chinese changelog no longer claims `conflicts` is an empty list on a failed
  lookup — it is null, as the code returns.

### 0.1.13
- Fix: `garmin_hrv_status` defaulted `date` to the machine's calendar day, while
  Garmin keys overnight HRV by the account's day. A host in another timezone
  therefore returned the neighbouring night — off by one across the date line.
  The default is now `client.today()`, the timezone on the Garmin profile.
- Fix: every other tool that defaults a date drew "today" from the machine's
  clock, while Garmin keys its daily payloads by the account's timezone. On a
  host in another zone those returned the neighbouring day, and the window tools
  (`garmin_activities`, `garmin_body_composition`, `garmin_fastest_splits`,
  `garmin_sync_weight`, `garmin_sync_healthkit`) dropped the current day
  outright. `today_str` / `days_ago_str` are replaced by `account_today` /
  `account_days_ago`, which take the client, so no call site can pick the machine
  clock by default; `local_today` is the explicit exception for the ledger file,
  which is named by the day the user is living in.
- Fix: the same clock leaked into the remaining date windows — `garmin_hr_trend`,
  `garmin_race_prediction`, `garmin_weekly_stats`, `garmin_events`,
  `garmin_challenges`, and the activity/readiness scans inside
  `garmin_training_status` — and into the timestamp of a weigh-in written with no
  date. All of them read the account clock now. The ledger file, the local Apple
  Health bridge file and the local Mi Fitness cache keep the machine clock: they
  describe this host, not the Garmin account.
- New: `garmin_status` now reports `timezone` — the zone Garmin evaluates
  calendar dates in, with the `source` it was read from. When the profile zone is
  unreadable, garminconnect substitutes the machine's zone without saying so and
  every date default drifts with it; `source` turns that silent substitution into
  a field the assistant can check.
- New: every tool now declares MCP effect annotations — `readOnlyHint`,
  `destructiveHint`, `idempotentHint` and `openWorldHint` — from the split kept in
  `tool_annotations.py`. `annotations_for` refuses a name it does not know, so a
  new tool cannot reach a client with an implicit "assume the worst" profile.
- New: `GARMIN_MCP_READ_ONLY=1` (or `--read-only`) registers only the 27 tools
  that change nothing. The nine writes are never offered, so a client cannot
  call them at all.
- New: `garmin_scheduled_workouts` — read back what is already on the calendar.
  The schedule tools could write but nothing could read, so a session could
  neither confirm what was planned nor avoid adding a duplicate.
- New: `garmin_goals` — the goals set on Garmin Connect with target, progress and
  remainder, so a `garmin_race_prediction` can be read against the goal.
- New: `garmin_training_load_trend` — daily acute/chronic load and their ratio,
  in Garmin's own weekly-scale units rather than a rescaled TrainingPeaks TSB.
  A day whose record was carried forward from an earlier sync is skipped instead
  of being relabelled as today.
- New: `garmin_performance_trend` — endurance, hill and running tolerance over a
  window: the direction behind the single-day values `garmin_training_status`
  reports.
- New: `garmin_update_activity` — fix an activity's name, description or sport
  type. An unknown type is refused with the keys that exist before anything is
  written, and every field is read back because Garmin's PUT returns no body.
- Fix: `garmin_training_plan` returned the calendar entry id as `schedule_id`,
  but `garmin_delete_workout` sends that value to the schedule service, which
  answers 404 — the id that unschedules is the `workoutScheduleId` from the
  schedule call, a different id on Garmin's side. `schedule_id` now carries only
  that id (or null, with a note saying where to get it), and the calendar entry
  id is reported separately as `calendar_item_id`.
- New: `garmin_training_plan` returns every workout of the day in `workouts`.
  Only the first was returned before, so a second session — or a newly scheduled
  workout — could not be read back, which made re-reading useless as a check
  that a change had landed. The top-level fields still describe the first entry.
- Note: `garmin_scheduled_workouts` documents that its `schedule_id` is valid
  only for the call that returned it; Garmin reindexes the schedule between
  queries, so an id kept from an earlier read can be rejected.
- Fix: `garmin_scheduled_workouts` read the monthly calendar's keys (`date`,
  `workoutId`) against the period endpoint, whose rows key the day as
  `calendarDate` and embed the whole workout under `workout`, steps included —
  so date, workout id, name and sport came back null against the real API. Both
  shapes are normalized now, and an embedded workout needs no second request.
- Fix: `garmin_training_plan` fills `schedule_id` from a same-call request to the
  schedule service. The monthly calendar leaves `workoutScheduleId` empty on
  every entry, which is the id `garmin_delete_workout` needs — so a plan that
  could be read could not be unscheduled.
- New: scheduling onto an occupied day reports the sessions already there in
  `conflicts` instead of silently adding a parallel one. Two sessions a day is
  legitimate, so it is reported rather than refused; a failed lookup leaves it
  null (unknown) rather than claiming the day is free.
- New: schedule responses carry `schedule_id_note` — Garmin indexes a new
  schedule asynchronously, so an immediate delete can answer 404 until it
  catches up.
- Fix: a failed `garmin_delete_workout` now reports which steps completed, the
  ids attempted, and the likely cause, instead of a bare error string.
- New: `garmin_health` accepts `days` (1–14) ending on `date`, returning one
  single-day result per day in `days` instead of one call per day. `days=1`
  keeps the single-day response unchanged.
- New: `garmin_gear` accepts `gear_type` (`Shoes`, `Bike`, `Other`), and both it
  and `garmin_activity_detail` now expose both `distance_km` and
  `distance_used_km` for the same value.

### 0.1.12
- New: `garmin_fastest_splits` — fastest rolling efforts at 1K, 1 mile, 5K, 10K, half and full marathon, with pace, date, and source activity.
- `garmin_health`: sleep now includes full stage breakdown, score components, sleep window, overnight SpO2/respiration/stress/HRV, restless moments, and body-battery change; new `lifestyle` metric reports daily-log completion counts and tracked items.
- `garmin_training_status`: training readiness now includes level, feedback, per-factor percentages, and a 7-day history; load balance includes 4-week target ranges; acute load gains ACWR ratio/min/max; adds fitness age with its components.
- `garmin_hr_trend`: resting HR now comes from one bulk request instead of a per-day scan (6-worker scan kept as fallback), and returns the full chronological `series`.
- `garmin_activity_detail`: training load and aerobic/anaerobic training effect are now returned by default; optional `fields` gain `"weather"`, `"gear"`, and `"typedSplits"`.
- Fix: sleep stage minutes were guessed from magnitude, so a 21-minute awake period reported as 1260 minutes. Seconds fields are now divided explicitly.
- Fix: `garmin_status` returned a bare `ready` that only meant "the Garmin login is
  in place", which an agent reading the payload alone could take as "both logins
  are in place". The flag is now `garmin_ready`, naming the side it describes; a
  missing Xiaomi token stays `xiaomi.ok == false` and only makes
  `garmin_sync_weight` unavailable.

### 0.1.10
- New: `garmin_schedule_running_workout` — write and schedule structured running workouts (steady, warmup, intervals, cooldown with pace zones) to your Garmin calendar.
- New: `garmin_schedule_cycling_workout` — write and schedule structured cycling workouts with target watts or % of FTP to your Garmin calendar.
- New: `garmin_add_event` & `garmin_delete_event` — add and remove race calendar events with target distance, goal finish time, and primary status.
- New: `garmin_hrv_status` — overnight HRV status, 7-day dynamic baseline range, and recovery guidance.
- New: `garmin_dive_logs` — freediving (Apnea) and scuba diving logs: depth, dive count, bottom time, water temperature, surface interval, and dive reflex heart rate.
- New: `garmin_cycling_power` — current FTP, W/kg, NP, IF, TSS, and cadence analytics.
- New: `garmin_strength_analysis` — active sets, reps, volume load, exercise categorization, and runner fatigue conflict alerts.
- Fix: `garmin_events` normalized race distances when Garmin reports in meters instead of kilometers.
- Test: test suite expanded from 367 to 423 tests; reached 100.00% test coverage across all 28 tools.

### 0.1.9
- Fix: a weighing written from a machine in another timezone landed at the wrong
  hour. garminconnect builds the FIT file with `time.mktime(dt.timetuple())`,
  which reads a naive datetime as the *machine's* local time, while Garmin
  renders the result in the *account's* display zone — measured on the live
  account, the same 07:30 sent from a laptop in New York came back as 19:30.
  `garmin_sync_weight` now reads the account's zone off the rows already stored
  (`date` minus `timestampGMT`, which *is* the zone) and sends the instant that
  comes back as the wall clock the scale showed. Nothing is configured, nothing
  can go stale, and `garmin.account_offset_hours` reports what it calibrated to.
- Fix: a 429 lost the rest of a backfill. garminconnect retries 5xx and network
  errors itself but hands a 429 straight back by design ("caller actionable"), so
  a first sync of a long window could stop halfway and report every remaining day
  as failed. Writes now wait it out — three tries, doubling, preferring Garmin's
  own `Retry-After` and capping it at 30 s — and a run that is still refused stops
  with `stopped_early` instead of hammering the queue.
- Fix: `72.8` was stored as `72.79`. garminconnect's FIT encoder truncates a float
  into a hundredths field rather than rounding it, so every value is padded by a
  millionth before upload.
- Fix: a second weighing on the same day was dropped. The sync kept one entry per
  day, so morning fasted and evening before bed collapsed into a single point —
  which a Garmin Index scale does not do, and which silently lost data on any day
  weighed twice. Every weighing is now its own entry with the time it was taken,
  and dedup matches on the moment (within three minutes) instead of the day, which
  is what lets the second one through while still recognising the first. The only
  rows still folded together are the scale's double upload — a weight-only row
  followed seconds later by the full body-composition row. Both syncs share the
  rule, and the report's `measurements` / `days` / `duplicates_merged` counts make
  the difference visible.

### 0.1.8
- New: `garmin_sync_healthkit` — copies weigh-ins that an iPhone Shortcut mirrored
  from Apple Health (one JSON line per measurement in an iCloud Drive file) into
  Garmin. Built for scales whose app has no readable cloud but does write to
  Apple Health — check that first: 蚂蚁阿福, the original target, turned out not to.
  Shares the Xiaomi sync's per-day dedup, plausibility gate, paced writes and
  read-back verification; the bridge file is append-only and never edited by the
  tool, so re-runs and double triggers are harmless.

### 0.1.7
- New: `garmin_body_composition` — weight/BMI/body-fat/muscle-mass history. Garmin
  returns mass in grams; it is normalised to kilograms and null fields are dropped.
- New: `garmin_add_body_composition` — the first (and only) write tool. Uploads a FIT
  body-composition file, the same channel the Garmin Index scale uses. Weights above
  500 kg are rejected as an accidental gram value, and the response warns when the
  day already had an entry.
- New: `garmin_sync_weight` — pulls weigh-ins from a Xiaomi body-fat scale into Garmin.
  Only days Garmin lacks are written, so it is idempotent. Adds
  `garmin_mcp_lite.xiaomi`, a read-only client for Mi Fitness's private RC4/SHA1-signed
  protocol (undocumented; reimplemented here so nothing beyond `requests` is needed),
  and the `garmin-mcp-lite-xiaomi-login` console script for the one-time interactive
  login that a captcha makes unavoidable.
- New: `garmin_status` — reports whether the one-time logins (Garmin, Mi Fitness)
  are in place and still valid, and names the exact command to run next. `ready`
  reflects the Garmin side only: a missing Xiaomi token is a valid configuration
  for anyone without the scale.
- New: `garmin-mcp-lite-setup` — one guided command for both logins: Garmin first
  (env vars or interactive prompt), then an optional, skippable Mi Fitness login.
- Sync hardening (`garmin_sync_weight`): implausible weights are refused before
  writing (±40% off the recent Garmin median with ≥3 points — a 斤 mis-read is
  exactly 2× kg — otherwise the 30–250 kg band); writes are paced 0.5 s apart so
  a 90-day backfill cannot trip Garmin's rate limiter; a written-but-unverifiable
  day raises a timezone-mismatch warning; skipped days carry their reason.
- Mi client hardening: pagination stops after 200 pages instead of hanging on a
  runaway cursor; 13-digit (millisecond) timestamps are scaled to seconds.
- Fix: `garmin_hr_trend` fetched its window one serial request per day — a 90-day
  call was minutes of waiting and rate-limit bait; days are now fetched six at a
  time. `garmin_training_status` scans its 7 readiness days in parallel too.
- Fix: `garmin_events` promised "upcoming" but returned the whole calendar, past
  events included; it now drops them and sorts soonest first.
- Fix: `garmin_activity_detail` documented a "gps" value for `fields` that never
  existed; the docstring no longer suggests it.
- `test_e2e.py` grew a `--write-test` flag; the write path is opt-in so a routine
  end-to-end run never touches account data. `garmin_sync_weight` runs in `dry_run`
  mode by default there, skips when no Xiaomi account is configured, and the run
  now opens with a `garmin_status` step.

### 0.1.6
- Fix: `garmin_events` crashed with `'NoneType' object has no attribute 'get'` on any
  event without a custom goal — Garmin sends `customGoal: null` rather than omitting
  the key, so `.get(key, {})` never applied. Affected most real calendars.
- Fix: `garmin_zones` crashed with `'Garmin' object has no attribute
  'get_heart_rate_zones'`. That method is absent in `garminconnect` 0.3.3 (still
  within the supported range); the tool now reads
  `/biometric-service/heartRateZones` directly, which is stable across versions.
- Fix: a missing intermediate zone floor no longer makes the zone below it extend
  all the way to max HR and overlap every zone above it.
- Fix: nested payloads that Garmin sends as `null` (`summaryDTO`, `metadataDTO`,
  `dailySleepDTO`, `sleepScores`, `hrvSummary`, `userData`, `workoutSteps`,
  `acuteTrainingLoadDTO`, training load balance map) are now coerced to empty
  containers instead of raising.
- Test: statement coverage 90% → 100% (171 tests). `server.py` is measured now
  instead of omitted, so the 15 tool registrations are actually asserted.
- Test: `tests/test_client.py` no longer reloads the client module, which is why
  CI had to skip it with `-k 'not test_get_client'`; that filter is gone.
- Test: `test_e2e.py` covers all 18 tools (was 9) and keeps going after a failure
  so one broken tool does not hide the rest.
- Repackage: the 0.1.5 sdist accidentally shipped a local notes file.

### 0.1.5
- New: `garmin_race_prediction` — predicted 5K/10K/half/marathon times, with 90-day and 1-year trends.
- New: `garmin_personal_records` — personal bests with the activity that set each one.
- New: `garmin_zones` — per-sport heart rate zone boundaries, lactate threshold, and FTP.
- Fix: `serverInfo.version` reported the `mcp` dependency's version instead of this package's.
- Docs: client setup for Chatbox and opencode, troubleshooting table, environment variables.

### 0.1.4
- Cap `mcp<2.0` so lock-ignoring installers (`uvx`, `pip`) stop resolving `mcp` 2.x.

## 🔗 Glama Score & Online Testing

[![Golden0Voyager/garmin-mcp-lite MCP server](https://glama.ai/mcp/servers/Golden0Voyager/garmin-mcp-lite/badges/score.svg)](https://glama.ai/mcp/servers/Golden0Voyager/garmin-mcp-lite)

On the Glama listing page you can:

- browse the tools this server provides and its quality score;
- test tool calls online via the [MCP Inspector](https://glama.ai/mcp/inspector) (credential-backed tools require your own Garmin credentials configured as environment variables; no credentials are bundled with this project).

---

## License

[MIT](LICENSE) © 2026 Haining Yu

This project is built on top of the excellent [garminconnect](https://github.com/cyberjunky/python-garminconnect) library. It is not an official Garmin product. Please adhere to Garmin Connect's terms of service when using this tool.
