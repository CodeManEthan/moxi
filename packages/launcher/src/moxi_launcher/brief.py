"""A queued launch's harness-turn result.

The comms headless adapter writes each answer until the authoritative first turn error
for a wrapped launch.
Plain headless harnesses report their one turn through their exit status and run log.
This is the queue's one adapter over both forms: it returns a completed turn, an ordinary
turn failure, or a rate-limited turn failure.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import targets

RESULT_SUFFIX = targets.TURN_RESULT_FILE
LOG_TAIL_BYTES = 128 * 1024
_RATE_LIMIT = re.compile(
    r"(?:\b(?:http(?: status)?\s*)?(?:429|529)\b|rate[- _]?limit(?:ed|ing)?|"
    r"too many requests|overload(?:ed|ing)?|server[- _]?overloaded|at capacity)",
    re.IGNORECASE)


@dataclass(frozen=True)
class Result:
    """The recorded harness turn: completed, or failed with one-line `error`."""

    completed: bool
    error: str | None = None
    rate_limited: bool = False
    reported: bool = True
    phase: str = "brief"
    brief_completed: bool = False


def result_path(request_id: str, env: Mapping[str, str] | None = None) -> Path:
    """The harness-turn adapter record for `request_id`, whether or not it exists."""
    return targets.runs_dir(env) / f"{request_id}{RESULT_SUFFIX}"


def one_line(value: object, *, fallback: str = "the brief's turn ended error") -> str:
    """`value` as one non-empty line, bounded for a queue event and notice."""
    words = " ".join(str(value or "").split())
    return (words or fallback)[:1000]


def is_rate_limited(error: str | None) -> bool:
    """Whether `error` clearly names overload or a harness rate limit."""
    return bool(error and _RATE_LIMIT.search(error))


def read(request_id: str, *, env: Mapping[str, str] | None = None) -> Result | None:
    """Read an adapter result, or None when none was written or it is unreadable."""
    try:
        raw = json.loads(result_path(request_id, env).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict):
        return None
    outcome = raw.get("outcome")
    phase = raw.get("turn") if raw.get("turn") in ("brief", "later") else "brief"
    brief_completed = raw.get("brief_completed") is True
    if outcome == "answer":
        return Result(completed=True, phase=phase,
                      brief_completed=brief_completed or phase == "brief")
    if outcome not in ("aborted", "error", "refusal"):
        return None
    which = "brief" if phase == "brief" else "later"
    error = one_line(raw.get("error"), fallback=f"the {which} turn ended {outcome}")
    return Result(completed=False, error=error, rate_limited=is_rate_limited(error),
                  reported=True, phase=phase, brief_completed=brief_completed)


def from_end(request_id: str, *, argv: Sequence[str], status: object, signal: object,
             slot: bool = False, env: Mapping[str, str] | None = None) -> Result:
    """Adapt a launch end to its harness-turn result.

    A wrapped headless launch must have written its authoritative record. A plain
    harness's zero exit (and a slot's observed end) means its opening turn completed;
    otherwise its native error is read from the run log.
    """
    recorded = read(request_id, env=env)
    if recorded is not None:
        return recorded
    if wrapped_headless(argv):
        error = _log_error(request_id, env=env)
        if error:
            return Result(completed=False, error=error,
                          rate_limited=is_rate_limited(error), reported=True)
        return Result(completed=False,
                      error="host stopped before its first turn completed", reported=True)
    error = _log_error(request_id, env=env, fallback=False)
    if error:
        return Result(completed=False, error=error,
                      rate_limited=is_rate_limited(error), reported=True)
    if status == 0 or slot:
        return Result(completed=True, brief_completed=True)
    fallback = (f"signal {signal}" if signal else
                f"exit {status}" if status is not None else "exit unknown")
    error = _log_error(request_id, env=env) or fallback
    return Result(completed=False, error=error, rate_limited=is_rate_limited(error),
                  reported=error != fallback)


def wrapped_headless(argv: Sequence[str]) -> bool:
    """Whether `argv` is one of comms' headless harness wrappers."""
    return "--headless" in argv and any(
        tuple(argv[index:index + 2]) in (("comms", "claude"), ("comms", "codex"),
                                        ("comms", "grok"), ("comms", "muse"))
        for index in range(max(0, len(argv) - 1)))


def _log_error(request_id: str, *, env: Mapping[str, str] | None = None,
               fallback: bool = True) -> str | None:
    path = targets.run_log(request_id, env)
    try:
        with path.open("rb") as log_fh:
            log_fh.seek(0, 2)
            size = log_fh.tell()
            log_fh.seek(max(0, size - LOG_TAIL_BYTES))
            text = log_fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in reversed(lines):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        error = _json_error(value)
        if error:
            return one_line(error)
    for line in reversed(lines):
        if is_rate_limited(line) or "error" in line.casefold() or "failed" in line.casefold():
            return one_line(line)
    return one_line(lines[-1]) if fallback and lines else None


def _json_error(value: Any) -> object | None:
    """The native error inside a Claude, Codex, Grok or Muse JSON result."""
    if isinstance(value, dict):
        for key in ("error", "message", "api_error_status", "result"):
            found = value.get(key)
            if isinstance(found, str) and found.strip():
                return found
            nested = _json_error(found)
            if nested is not None:
                return nested
        for found in value.values():
            nested = _json_error(found)
            if nested is not None:
                return nested
    elif isinstance(value, list):
        for found in value:
            nested = _json_error(found)
            if nested is not None:
                return nested
    return None


__all__ = ["RESULT_SUFFIX", "Result", "from_end", "is_rate_limited", "one_line",
           "read", "result_path", "wrapped_headless"]
