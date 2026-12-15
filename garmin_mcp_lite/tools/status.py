from garmin_mcp_lite.onboarding import probe_garmin, probe_timezone, probe_xiaomi


def get_status() -> dict:
    """Check whether the one-time logins are in place before using the other tools.

    Every Garmin-backed tool needs a Garmin token (one-time `garmin-mcp-lite-login`);
    only `garmin_sync_weight` additionally needs a Mi Fitness token (one-time
    `garmin-mcp-lite-xiaomi-login`, captcha + SMS, so it cannot happen from a
    tool call). Call this first when a tool failed with an auth error, or when
    you are unsure which setup steps remain: each side reports `ok`, what is
    wrong (`detail`), and the exact command to run next (`next`, null when
    nothing is needed).

    There is no bare `ready`: the Garmin flag is named `garmin_ready` because
    the Garmin token is the only one that gates the other tools. A missing
    Xiaomi token is a normal configuration for anyone without the scale — it is
    reported as `xiaomi.ok == false` and only makes `garmin_sync_weight`
    unavailable, so it is not an incomplete setup.

    `timezone` names the clock the date-based tools key their days by:
    `source == "garmin-profile"` means Garmin reports the account's zone in
    `name`, while `source == "machine-local"` means that lookup failed and the
    days follow `machine_offset` instead, off by one near midnight. Check it when
    a date-scoped tool returns a neighbouring day.
    """
    garmin = probe_garmin()
    xiaomi = probe_xiaomi()
    return {
        "garmin": garmin,
        "xiaomi": xiaomi,
        "garmin_ready": bool(garmin["ok"]),
        "timezone": probe_timezone(),
    }
