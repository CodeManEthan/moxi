"""The safety limit on context: one percent of its window past which every session Moxi
starts is told to hand off, and whoever leads it is told `LEAD_POINTS` points later.

The limit is usage's machine setting `marks.safety_limit_percent`, a whole percent from 0
to 80, 0 for no limit (`moxi_usage.settings.checked_safety_limit`); `safety_limit_percent`
reads it, and the launcher stamps it on each
launch as `MOXI_USAGE_SAFETY_AT` (`moxi_usage.mark.SAFETY_AT_ENV`), a percent mark `<n>%`.
The listener (`moxi_usage.mark`) reads only the stamp and tells the main session once per
rise past n% of its window, in one line: `line`, or `near_line` where the launch's own
notice speaks for both. This module holds those words, the setting's read, and
`session_safety`, the reading from outside the session that the launcher's watch makes to
tell the lead at n + `LEAD_POINTS`.

The window is the one the listener measures a percent mark against: the harness-reported
one, else the model table's row for the model id, else the previous version's, else an
assumed one, the last two with words that say they are an estimate.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from moxi_sessions.api import UNKNOWN

#: How many points past the limit the lead is told.
LEAD_POINTS = 10
#: The rise of a session that has no file, or no rise in it: the fold's cycle.
CYCLE_RISE = "cycle-{cycle}"


# --- the words --------------------------------------------------------------------------

def handoff_sentence(env: Mapping[str, str]) -> str:
    """What the session is told to do, by its launch's own stamps, first match: a queued
    run whose stop's way out is the queue writes its hand-off file and ends; a launch that
    may relaunch itself (a handoff folder or a crossing stamped) writes its handoff and
    relaunches; any other writes a handoff and ends, or relaunches."""
    from . import mark

    if env.get(mark.STOP_WAY_OUT_ENV) == mark.QUEUE_STOP_WAY_OUT:
        handoff = env.get(mark.STOP_HANDOFF_ENV)
        to = f" to {handoff}" if handoff else ""
        return f"Write your hand-off{to} and end; the queue starts a fresh run."
    handoff_dir = env.get(mark.STOP_HANDOFFS_ENV)
    if handoff_dir or mark.selected(env)[1] is not None:
        where = f" in {handoff_dir}" if handoff_dir else ""
        return (f"Write your handoff{where} and relaunch with moxi launcher relaunch --self "
                "--handoff FILE.")
    return "Write a handoff and end this session, or relaunch."


def shown_percent(tokens: int, window: int) -> int:
    """`tokens` as a whole percent of `window`, rounded down, so a context at n% never
    reads as less."""
    return int(tokens) * 100 // int(window)


def line(tokens: int, window: int, n: int, *, words: str | None,
         env: Mapping[str, str]) -> str:
    """`context 121k (60% of 200,000): past this machine's safety limit of 60%.` and the
    hand-off sentence; a borrowed or assumed window's `words` in brackets before the
    period."""
    from .mark import thousands

    head = (f"context {thousands(tokens)}k ({shown_percent(tokens, window)}% of "
            f"{window:,}): past this machine's safety limit of {n}%")
    if words:
        head += f" ({words})"
    return f"{head}. {handoff_sentence(env)}"


def near_line(notice: str, n: int, *, env: Mapping[str, str]) -> str:
    """The launch's notice line `notice` when it speaks for the safety too: `<notice>,
    near this machine's safety limit of 60%.` and the hand-off sentence."""
    return f"{notice}, near this machine's safety limit of {n}%. {handoff_sentence(env)}"


# --- the setting ------------------------------------------------------------------------

def safety_limit_percent(*, env: Mapping[str, str] | None = None) -> int:
    """This machine's safety limit, a whole percent from 1 to 80, or 0 for no limit, read
    from usage's config under `env`. Raises `moxi.config.ConfigError` when the config
    can't be read or holds a value outside 0 to 80."""
    from .settings import checked_safety_limit, current

    return checked_safety_limit(current(env))


# --- a session from outside -------------------------------------------------------------

@dataclass(frozen=True)
class SessionSafety:
    """A launched session's context against its safety limit, read from outside it.

    `limit_percent` is n, the stamp's; `tokens`, `window` and `percent` the context on
    the window the listener uses, each `UNKNOWN` with `reason` when it can't be said, and
    `words` that window's words when it is borrowed or assumed. `is_past_lead` is true at
    or past n + `LEAD_POINTS`. `rise` is the session's file's `safety_armed_at`, the UTC
    time the safety was last armed; only with no such file or time, and only past the
    lead's mark, `cycle-<n>`, the cycle of the session's fold; else None. `told` is
    whether the session was told in this rise, None when no file says so, and
    `told_percent` the percent it was told at."""

    session_id: str
    harness: str | None
    limit_percent: int
    tokens: Any = UNKNOWN
    window: Any = UNKNOWN
    percent: Any = UNKNOWN
    words: str | None = None
    is_past_lead: bool = False
    rise: str | None = None
    told: bool | None = None
    told_percent: int | None = None
    reason: str | None = None

    @property
    def lead_percent(self) -> int:
        """The percent past which the lead is told."""
        return self.limit_percent + LEAD_POINTS

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready: an `UNKNOWN` fact is left out and named in `"unknown"`."""
        out: dict[str, Any] = {"session_id": self.session_id, "harness": self.harness,
                               "limit_percent": self.limit_percent,
                               "lead_percent": self.lead_percent,
                               "is_past_lead": self.is_past_lead, "rise": self.rise,
                               "told": self.told, "told_percent": self.told_percent}
        unknown = []
        for name in ("tokens", "window", "percent"):
            value = getattr(self, name)
            if value is UNKNOWN:
                unknown.append(name)
            else:
                out[name] = value
        for name in ("words", "reason"):
            if getattr(self, name) is not None:
                out[name] = getattr(self, name)
        if unknown:
            out["unknown"] = unknown
        return out


def session_safety(session_id: str, *, harness: str | None = None,
                   env: Mapping[str, str] | None = None) -> SessionSafety | None:
    """The session's context against the safety limit its launch stamped in `env` (the
    process environment when None), read under `env` and `harness` as `moxi_usage.marks.
    mark` reads a session; None when `env` holds no safety stamp. It creates and changes
    nothing. Raises `moxi.config.ConfigError` when sessions' or usage's config can't be
    read."""
    from . import mark

    stamps = os.environ if env is None else env
    stamped = mark.safety_selected(stamps)
    if stamped is None:
        return None
    return _measure(session_id, harness, stamped, env)[0]


def _window(model: Any, window: Any, env) -> tuple[Any, str | None, bool]:
    """The window a percent mark of the listener's is measured against, the words of a
    borrowed or assumed one, and whether it is assumed: `window`, the one `context`
    found, else the previous version's row or the assumed one."""
    if window is not UNKNOWN:
        return window, None, False
    from . import estimates
    from .models import table
    from .thresholds import ASSUMED_WINDOW_TOKENS

    found, words = estimates.percent_window(model if model is not UNKNOWN else None,
                                            table=table(env), env=env)
    assumed = found == ASSUMED_WINDOW_TOKENS and words.startswith(
        "estimated from an assumed")
    return found, words, assumed


def _measure(session_id: str, harness: str | None, stamped: str,
             env: Mapping[str, str] | None) -> tuple[SessionSafety, bool]:
    """`session_safety` at the safety mark `stamped`, and whether its window is assumed."""
    from . import mark as listener
    from .context import context
    from .marks import _record, session_restart_point
    from .thresholds import window_percent

    n = window_percent(stamped)
    ctx = context(session_id, harness=harness, env=env)
    held_by = ctx.harness or harness
    doc, _path, file_harness = _record(session_id, held_by, env)
    held_by = held_by or file_harness
    tokens, window, percent, words, assumed = ctx.tokens, UNKNOWN, UNKNOWN, None, False
    reason = ctx.reason if ctx.tokens is UNKNOWN else None
    if tokens is not UNKNOWN:
        window, words, assumed = _window(ctx.model, ctx.window, env)
        percent = 100.0 * tokens / window
    past = (tokens is not UNKNOWN
            and tokens * 100 >= window * (n + LEAD_POINTS))
    rise = doc.get(listener.ARMED_AT_KEY) if isinstance(doc, dict) else None
    rise = rise if isinstance(rise, str) and rise else None
    if rise is None and past:
        point = session_restart_point(session_id, harness=held_by, env=env,
                                      marks=[stamped]).point
        if point is not None:
            rise = CYCLE_RISE.format(cycle=point.cycle)
    told = told_percent = None
    if isinstance(doc, dict):
        readers = doc.get("readers")
        main = readers.get(listener.MAIN_READER) if isinstance(readers, dict) else None
        rec = main.get(listener.SAFETY) if isinstance(main, dict) else None
        told = isinstance(rec, dict) and rec.get("fired_at") is not None
        if told:
            at, seen = rec.get("tokens"), rec.get("window")
            seen = seen if _whole(seen) and seen > 0 else (
                window if window is not UNKNOWN else None)
            told_percent = shown_percent(at, seen) if _whole(at) and seen else None
    return SessionSafety(session_id, held_by, n, tokens, window, percent, words, past,
                         rise, told, told_percent, reason), assumed


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class Stamped:
    """The kept marks files of sessions with a safety stamp: how many, how many whose
    size can't be read, and how many on an assumed window."""

    sessions: int = 0
    unreadable: int = 0
    assumed: int = 0


def stamped_sessions(env: Mapping[str, str] | None = None) -> Stamped:
    """Count the sessions whose marks file records a safety stamp, each read as
    `session_safety` reads it, for the doctor's `marks` row. A session whose read raises
    counts as one whose size can't be read."""
    from . import mark
    from .marks import fired

    sessions = unreadable = assumed = 0
    for found in fired(env):
        stamped = found.marks.get(mark.SAFETY)
        if not isinstance(stamped, str) or mark.safety_selected(
                {mark.SAFETY_AT_ENV: stamped}) is None:
            continue
        if not isinstance(found.session_id, str):
            continue
        sessions += 1
        try:
            reading, on_assumed = _measure(found.session_id, found.harness, stamped, env)
        except Exception:  # noqa: BLE001 - a session the doctor can't read is counted so
            unreadable += 1
            continue
        if reading.tokens is UNKNOWN:
            unreadable += 1
        elif on_assumed:
            assumed += 1
    return Stamped(sessions, unreadable, assumed)


__all__ = [
    "CYCLE_RISE",
    "LEAD_POINTS",
    "SessionSafety",
    "Stamped",
    "handoff_sentence",
    "line",
    "near_line",
    "safety_limit_percent",
    "session_safety",
    "shown_percent",
    "stamped_sessions",
]
