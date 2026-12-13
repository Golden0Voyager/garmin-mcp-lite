from garmin_mcp_lite.onboarding import probe_garmin, probe_xiaomi


def get_status() -> dict:
    """Check whether the one-time logins are in place before using the other tools.

    Every other tool needs a Garmin token (one-time `garmin-mcp-lite-login`);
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
    """
    garmin = probe_garmin()
    xiaomi = probe_xiaomi()
    return {
        "garmin": garmin,
        "xiaomi": xiaomi,
        "garmin_ready": bool(garmin["ok"]),
    }
