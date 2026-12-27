"""Claude Code's prompt-free plan limits and the fetch time of its cached answer."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from math import isfinite
from typing import TYPE_CHECKING

from moxi import modules, paths

from . import accounts, signin
from .readings import CLAUDE_USAGE, Reading, epoch, spans_of
from .windows import CLAUDE, FIVE_HOUR, PLAN_LIMIT, SEVEN_DAY, percent

if TYPE_CHECKING:
    import sqlite3

    from .limit_commands import Decoded

_REQUEST_ID = "moxi-usage"
STDIN = json.dumps({
    "type": "control_request",
    "request_id": _REQUEST_ID,
    "request": {"subtype": "get_usage", "skip_behaviors": True},
}) + "\n"
NO_WINDOW = "Claude reports no such window for this account now"
NO_PLAN = "no-plan"
OLD_ANSWER = "old-answer"
WRONG_SIGNIN = "wrong-signin"
_MAX_CACHE_AGE_S = 300.0
_WINDOWS = {"five_hour": FIVE_HOUR, "seven_day": SEVEN_DAY}
_OTHER_SIGNIN = frozenset({
    "CLAUDE_CODE_OAUTH_REFRESH_TOKEN",
    "CLAUDE_CODE_OAUTH_SCOPES",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST",
})


def refusal(conn: sqlite3.Connection, usage_account_id: str, *, now: float,
            env: Mapping[str, str] | None) -> str | None:
    """The stored sign-in outcomes that rule out starting Claude Code."""
    from .limit_commands import NOT_SIGNED_IN

    status = signin.state_of(usage_account_id, now=now, env=env)
    if status is not None and status.state == signin.SIGNED_OUT:
        return NOT_SIGNED_IN
    if any(end is None for _, end in spans_of(conn, [usage_account_id]).get(usage_account_id, ())):
        return WRONG_SIGNIN
    return None


def account_env(usage_account_id: str, env: Mapping[str, str] | None) -> dict[str, str]:
    """Select the same account home as sign-in status, with other sign-ins stripped."""
    account = accounts.by_id(usage_account_id, env=env)
    variable, value = signin._home_variable(account, env)
    normalize = str.upper if os.name == "nt" else str
    drop = {normalize(name) for name in modules.session_env() | _OTHER_SIGNIN}
    if variable is not None:
        drop.add(normalize(variable))
    child_env = {
        name: value for name, value in modules.scrub_claude(
            os.environ if env is None else env).items()
        if normalize(name) not in drop
        and not normalize(name).startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_"))
    }
    if variable is not None and value is not None:
        child_env[variable] = value
        # Implicit accounts can get a home relative to the caller's working directory.
        # Claude Code starts in the commands directory.
        child_env[variable] = str(paths.claude_home(child_env).resolve())
    return child_env


def decode(stdout: bytes | str, *, observed_at: float, usage_account_id: str,
           source_root: str, started_at: float, child_env: Mapping[str, str]) -> Decoded:
    """Decode both main windows together, dated by Claude Code's own cache."""
    from .limit_commands import UNSUPPORTED, Decoded

    body = _response(stdout)
    if not isinstance(body, dict):
        return Decoded(outcome=UNSUPPORTED)
    if body.get("rate_limits_available") is False:
        return Decoded(outcome=NO_PLAN)
    windows = body.get("rate_limits")
    if windows is None and "rate_limits" in body and body.get("rate_limits_available") is True:
        return Decoded(outcome=OLD_ANSWER)
    if not isinstance(windows, dict) or not _WINDOWS.keys() <= windows.keys():
        return Decoded(outcome=UNSUPPORTED)
    fetched_at = _fetched_at(child_env)
    if fetched_at is None:
        return Decoded(outcome=UNSUPPORTED)
    if fetched_at < started_at - _MAX_CACHE_AGE_S:
        return Decoded(outcome=OLD_ANSWER)
    readings = []
    for slot, minutes in _WINDOWS.items():
        part = windows[slot]
        used, resets_at = None, None
        if part is not None:
            if not isinstance(part, dict):
                return Decoded(outcome=UNSUPPORTED)
            used = percent(part.get("utilization_precise"))
            if used is None:
                used = percent(part.get("utilization"))
            resets_at = epoch(part.get("resets_at"))
            if used is None or resets_at is None or not isfinite(resets_at):
                return Decoded(outcome=UNSUPPORTED)
        readings.append(Reading(
            CLAUDE, PLAN_LIMIT, minutes, slot, used, resets_at,
            min(fetched_at, observed_at), CLAUDE_USAGE,
            usage_account_id=usage_account_id, source_root=source_root))
    return Decoded(readings=tuple(readings))


def _response(stdout: bytes | str) -> object:
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", errors="replace")
    for line in stdout.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict) or item.get("type") != "control_response":
            continue
        response = item.get("response")
        if isinstance(response, dict) and response.get("request_id") == _REQUEST_ID:
            return response.get("response")
    return None


def _fetched_at(env: Mapping[str, str]) -> float | None:
    # With a home override Claude Code writes inside it. Its default file is in HOME,
    # beside the default .claude folder.
    from moxi.harnesses import built_in

    variable = built_in()[CLAUDE].own_dir_env
    config_dir = paths.claude_home(env) if variable and env.get(variable) else paths.home(env)
    try:
        record = json.loads((config_dir / ".claude.json").read_text(encoding="utf-8"))
        cache = record.get("cachedUsageUtilization") if isinstance(record, dict) else None
        fetched_at_ms = percent(cache.get("fetchedAtMs")) if isinstance(cache, dict) else None
    except (OSError, ValueError, OverflowError):
        return None
    return None if fetched_at_ms is None or fetched_at_ms <= 0 else fetched_at_ms / 1000.0
