"""usage's listeners on turns' session events, and its registration with turns.

`LISTENERS` is what turns reads from the `moxi.turns.listeners` entry `usage`: the
warn-at mark on `after-tool`, with its floor (`moxi_usage.mark`), which gives the lines
still waiting at a `prompt`, notes each main-loop `turn`'s end for the crossing's
reminder and forgets its sessions at `gone`, and the two limits readings below.

The `after-tool` row names the tools `Agent` and `Task` (its `tools` option), so turns
hands it the input and result of every call of a subagent on Claude Code, up to 4 MiB:
the mark reads from the result whether a subagent ended, to ask the crossing's handlers
again while the crossing stands. It changes no mark and no stop.

Each is a plain function of one event object, the `SessionEvent` turns hands its listener
rows. turns ignores what the two below return, and each one fails open: a problem is
logged and the event goes on.

* `usage(event)`: Claude's `usage` event, one `$.session.usage()` result (`event.usage`)
  with the time turns received it (`event.received_at`). Its `rateLimits` entries become
  readings with source `session-usage`, observed at that time; a result identical to the
  session's previous one is not stored again.
* `codex_limits(event)`: Codex's `codex_limits` event, one `account/rateLimits/read`
  answer or `account/rateLimits/updated` push (`event.payload`) with its receive time
  (`event.received_at`). sessions maps it to limits records, which are stored as
  app-server readings.

Importing this module imports nothing beyond `typing`, so a process that loads it to
call a listener pays next to nothing: the readings store and sessions load on the first
event, and `logging` (about 13 ms to import on its own) only when a listener has a
problem to log.
"""

from __future__ import annotations

from typing import Any

#: usage's rows for turns: (events, function[, options]).
LISTENERS = (
    (("after-tool",), "moxi_usage.mark:on_tool",
     {"floor": "moxi_usage.mark:floor", "tools": ["Agent", "Task"]}),
    (("prompt",), "moxi_usage.mark:on_prompt"),
    (("turn",), "moxi_usage.mark:on_turn"),
    (("gone",), "moxi_usage.mark:gone"),
    (("usage",), "moxi_usage.listeners:usage"),
    (("codex_limits",), "moxi_usage.listeners:codex_limits"),
)

#: The logger a listener's problem goes to.
LOGGER = "moxi.usage"


def _warn(message: str) -> None:
    import logging

    logging.getLogger(LOGGER).warning(message, exc_info=True)


def usage(event: Any) -> None:
    """Store the Claude rate-limit readings of one `usage` event."""
    if getattr(event, "harness", None) not in (None, "claude"):
        return None
    report = getattr(event, "usage", None)
    received = _seconds(getattr(event, "received_at", None))
    if not isinstance(report, dict) or received is None:
        return None
    rate_limits = report.get("rateLimits")
    if not isinstance(rate_limits, list) or not rate_limits:
        return None                       # empty at session start and off a subscription
    try:
        from moxi_sessions import api as sessions

        from . import readings

        event_env = getattr(event, "env", None)
        readings.add_claude(rate_limits, observed_at=received,
                            session_id=getattr(event, "session_id", None), now=received,
                            source_root=str(sessions.root("claude", event_env)))
    except Exception:  # noqa: BLE001 - a listener fails open
        _warn("usage: the Claude limits reading was not stored")
    return None


def codex_limits(event: Any) -> None:
    """Store the Codex app-server readings of one `codex_limits` event."""
    payload = getattr(event, "payload", None)
    received = _seconds(getattr(event, "received_at", None))
    if not isinstance(payload, dict) or received is None:
        return None
    try:
        from moxi_sessions.api import codex
        from moxi_sessions import api as sessions

        from . import readings

        records = codex.limits_from_app_server(payload, received)
        readings.add_codex(
            records, now=received,
            source_root=str(sessions.root("codex", getattr(event, "env", None))))
    except Exception:  # noqa: BLE001 - a listener fails open
        _warn("usage: the Codex app-server limits reading was not stored")
    return None


def _seconds(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


__all__ = ["LISTENERS", "usage", "codex_limits"]
