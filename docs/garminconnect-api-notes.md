# Garmin Connect API Notes

> Historical quick-reference, kept because it explains *why* the tool layer
> re-normalizes Garmin payloads instead of passing them through. It is not a
> style guide: two of its idioms have since been replaced by shared helpers in
> `garmin_mcp_lite/tools/_common.py` — read those first.
>
> Since 0.1.13, **every date default comes from the Garmin account's timezone**
> (`account_today` / `account_days_ago`), not from the machine running the
> server. `local_today` exists only for artifacts that belong to the host (the
> ledger file). A note below that still says "today" means the account's day.

## Method Signatures

### get_scheduled_workouts(year, month)
- **Signature**: `get_scheduled_workouts(year, month)`
- **Positional args required** — not `()`
- Returns list of scheduled workouts for the given month

### get_training_status(cdate)
- **Signature**: `get_training_status(cdate)`
- **Requires date string** (YYYY-MM-DD format)
- Returns training status for the given date

### get_training_readiness(cdate)
- **Signature**: `get_training_readiness(cdate)`
- **Requires date string**
- Returns readiness score (0-100) and details
- Returns `[]` if no data available for that date

### get_max_metrics(cdate)
- **Signature**: `get_max_metrics(cdate)`
- **Requires date string**
- Returns max metrics for the given date
- Returns `[]` if no qualifying activity recorded

### get_gear(userProfileNumber)
- **Signature**: `get_gear(userProfileNumber)`
- **Requires user ID** from `get_user_profile()`
- Returns list of gear items with IDs and names

### get_activity(id)
- **Signature**: `get_activity(id)`
- **Returns nested structure** — all metrics inside `summaryDTO`
- Top-level `distance`/`duration` are `None`
- Must extract from `summaryDTO` for normalized output

## Field Name Drift Examples

### get_activities_by_date() vs get_activity(id)
- `get_activities_by_date()` → `{"distance": 6120, "duration": 2800}`
- `get_activity(id)` → `{"summaryDTO": {"distance": 6120, "duration": 2800}}` (nested!)

### Critical Field Access Pattern
```python
raw = client.get_activity(id)
activity = as_dict(raw.get("summaryDTO"))
activity["activityName"] = raw.get("activityName")  # promote from top-level
```
The live call sites are `tools/activities.py` (`garmin_activity_detail`) and
`tools/dive.py`, which reads `summaryDTO` for dive totals.

## Date Range Query Strategy
Many wrapped-library APIs return empty data for "today" if no qualifying event
occurred. Search backwards through recent *account* days rather than giving up
on the first empty response.

### Example Pattern
```python
# BAD: the day comes from the host clock, and one empty day ends the search
metrics = client.get_max_metrics(datetime.now().strftime("%Y-%m-%d"))
if not metrics:
    return []

# GOOD: walk back over the account's own days
for days_back in range(7):
    metrics = client.get_max_metrics(account_days_ago(client, days_back))
    if metrics:
        return metrics
return []
```
`account_today` / `account_days_ago` (from `tools/_common.py`) take the client
precisely so no call site can pick the machine clock by accident — the
account's zone comes from the Garmin profile, and a host in another zone is off
by one day across midnight.

### Fields That Often Require Backward Search
- `get_max_metrics()` — needs a qualifying activity
- `get_training_readiness()` — needs sleep and activity data
- `get_sleep_data()` — needs sleep recorded
- `get_stress_data()` — needs stress measurements

## Type Safety Issues
`mcp` SDK validates tool schemas strictly, but the wrapped library may return:
- `str` instead of `dict`
- `None` where `float` expected
- Missing keys entirely

### Defensive Access Pattern
The shared helper is `as_dict` in `tools/_common.py` — it returns `{}` for
anything that is not a mapping, so callers never branch on the type:
```python
from garmin_mcp_lite.tools._common import as_dict

summary = as_dict(raw.get("summaryDTO"))
```

### Coercion Before Returning
Tool modules normalize at the boundary rather than letting the raw shape reach
the model. The shape below mirrors `tools/activities.py`:
```python
def normalize_activity(raw):
    """Convert raw API response to normalized tool output."""
    activity = {}

    # Extract from nested structures safely
    summary = as_dict(raw.get("summaryDTO"))
    activity["distance"] = float(summary.get("distance", 0))
    activity["duration"] = int(summary.get("duration", 0))

    # Promote top-level fields
    activity["activityName"] = raw.get("activityName", "")

    # Handle optional fields
    activity["avgHeartRate"] = int(summary.get("avgHeartRate", 0))

    return activity
```
