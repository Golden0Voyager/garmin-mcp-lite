"""Shared login probes and next-step instructions.

The `garmin_status` tool reports these probes to the assistant; the
`garmin-mcp-lite-setup` command drives them interactively. Both live here so
the wording of "what to run next" cannot drift between the two.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from garmin_mcp_lite.client import TOKEN_FILE, get_client
from garmin_mcp_lite.xiaomi import TOKEN_PATH, MiCloud, XiaomiError, load_token, save_token

GARMIN_LOGIN_CMD = "GARMIN_EMAIL=your@email.com GARMIN_PASSWORD=xxx garmin-mcp-lite-login"
XIAOMI_LOGIN_CMD = "garmin-mcp-lite-xiaomi-login"
SETUP_CMD = "garmin-mcp-lite-setup"


def probe_garmin() -> dict[str, Any]:
    """Try to establish a Garmin session from the cached token. Never raises."""
    result: dict[str, Any] = {
        "ok": False,
        "token_file": str(TOKEN_FILE),
        "next": GARMIN_LOGIN_CMD,
    }
    if not TOKEN_FILE.exists():
        result["detail"] = f"No Garmin token at {TOKEN_FILE} — the login command has not been run yet."
        return result
    try:
        account = get_client().get_full_name()
    except Exception as e:
        # get_client() wraps the common failures in a RuntimeError that already
        # names the command to re-run, so pass the text through untouched.
        result["detail"] = str(e)
        return result
    result.update({"ok": True, "next": None, "account": str(account), "detail": "token valid"})
    return result

def _utc_offset_label(offset: timedelta | None) -> str:
    """Render a UTC offset the way a person reads it: 'UTC+08:00'."""
    seconds = int((offset or timedelta()).total_seconds())
    sign = "-" if seconds < 0 else "+"
    seconds = abs(seconds)
    return f"UTC{sign}{seconds // 3600:02d}:{seconds % 3600 // 60:02d}"


def probe_timezone() -> dict[str, Any]:
    """Report which timezone Garmin evaluates calendar dates in. Never raises.

    The date-based tools cut their default days from the account's clock. That
    holds only while Garmin reports the profile timezone: when it does not,
    garminconnect substitutes this machine's zone without saying so, and the days
    drift by one near midnight. Reporting `source` is what keeps that
    substitution visible — a bare zone name could not tell the two apart.

    The machine offset is read from the machine clock on purpose: it describes
    this host, which is the point of the fallback branch.
    """
    result: dict[str, Any] = {
        "name": None,
        "source": "machine-local",
        "machine_offset": _utc_offset_label(datetime.now().astimezone().utcoffset()),
    }
    try:
        name = get_client().get_user_timezone()
    except Exception as e:
        # `garmin_status` must answer even when the login is gone, and that is
        # exactly the state in which the date defaults degrade.
        result["detail"] = str(e)
        return result
    if name:
        result.update(
            {
                "name": name,
                "source": "garmin-profile",
                "detail": f"Garmin reports {name}; date-based tools key their days by it.",
            }
        )
        return result
    result["detail"] = (
        f"Garmin reported no profile timezone, so date-based tools follow this machine's "
        f"{result['machine_offset']} and a day can be off by one near midnight."
    )
    return result


def probe_xiaomi() -> dict[str, Any]:
    """Validate the Mi Fitness token, rotating and re-saving it. Never raises."""
    result: dict[str, Any] = {
        "ok": False,
        "optional": True,
        "needed_for": "garmin_sync_weight",
        "token_file": str(TOKEN_PATH),
        "next": XIAOMI_LOGIN_CMD,
    }
    token = load_token()
    if token is None:
        result["detail"] = f"No Mi Fitness token at {TOKEN_PATH} — the Xiaomi login command has not been run."
        return result
    try:
        cloud = MiCloud(token)
        # refresh() rotates the token, so persist the new one exactly like
        # fetch_weights() does on every sync.
        save_token(cloud.refresh())
    except XiaomiError as e:
        # The message already says to run `garmin-mcp-lite-xiaomi-login` again.
        result["detail"] = str(e)
        return result
    except Exception as e:  # network, DNS, TLS — worth reporting, never worth raising
        result["detail"] = f"Could not reach Mi Fitness: {e}"
        return result
    result.update({"ok": True, "next": None, "detail": "token valid"})
    return result
