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
_ERROR_WITH_NO_DETAIL = "error with no detail"
_RATE_LIMIT = re.compile(
    r"(?:\b(?:http(?: status)?\s*)?(?:429|529)\b|rate[- _]?limit(?:ed|ing)?|"
    r"too many requests|overload(?:ed|ing)?|server[- _]?overloaded|at capacity)",
    re.IGNORECASE)
_API_ERROR_LINE = re.compile(
    r"^(?:"
    r"(?:api\s+)?error:\s*(?:429|529)\b.*|"
    r"exceeded retry limit,\s*last status:\s*(?:429|529)\b.*|"
    r"(?:429|529)\b(?:\s+.*)?|"
    r"(?:api\s+)?error:\s*server[- _]overloaded\b.*|"
    r"server[- _]overloaded(?:\s*[:(.].*)?|"
    r"(?:api\s+)?error:\s*selected model is at capacity\b.*|"
    r"selected model is at capacity(?:\s*[:(.].*)?|"
    r"rate[- _]?limit(?:ed)?(?:\s+exceeded|\s*[:(.].*)?"
    r")$",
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
    harness's zero exit, or a slot's clean end, is successful regardless of free text in
    its log unless the harness emitted a JSON record with ``is_error`` true or type
    ``error``. Only a run already failed by a nonzero exit, a missing wrapped record, or
    a structured error uses log text to distinguish a rate limit from another failure.
    """
    recorded = read(request_id, env=env)
    if recorded is not None:
        return recorded
    if wrapped_headless(argv):
        error = _log_error(request_id, failed=True, env=env)
        if error:
            return Result(completed=False, error=error,
                          rate_limited=is_rate_limited(error), reported=True)
        return Result(completed=False,
                      error="host stopped before its first turn completed", reported=True)
    failed = status != 0 and not slot
    error = _log_error(request_id, failed=failed, env=env)
    if error:
        return Result(completed=False, error=error,
                      rate_limited=is_rate_limited(error), reported=True)
    if not failed:
        return Result(completed=True, brief_completed=True)
    fallback = (f"signal {signal}" if signal else
                f"exit {status}" if status is not None else "exit unknown")
    return Result(completed=False, error=fallback, reported=False)


def wrapped_headless(argv: Sequence[str]) -> bool:
    """Whether `argv` is one of comms' headless harness wrappers."""
    return "--headless" in argv and any(
        tuple(argv[index:index + 2]) in (("comms", "claude"), ("comms", "codex"),
                                        ("comms", "grok"), ("comms", "muse"))
        for index in range(max(0, len(argv) - 1)))


def _log_error(request_id: str, *, failed: bool,
               env: Mapping[str, str] | None = None) -> str | None:
    """A structured log error, or a native error line when the run already failed."""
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
    if not failed:
        return None
    for line in reversed(lines):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        error = _json_rate_limit(value)
        if error:
            return one_line(error)
    for line in reversed(lines):
        if _API_ERROR_LINE.fullmatch(line):
            return one_line(line)
    return None


def _json_error(value: Any) -> object | None:
    """The error inside a JSON record explicitly marked as a harness error."""
    if isinstance(value, list):
        for found in value:
            nested = _json_error(found)
            if nested is not None:
                return nested
        return None
    if not isinstance(value, dict):
        return None
    kind = value.get("type")
    is_error_record = (
        value.get("is_error") is True
        or isinstance(kind, str) and kind.casefold() == "error")
    if is_error_record:
        return one_line(_error_text(value), fallback=_ERROR_WITH_NO_DETAIL)
    for found in value.values():
        nested = _json_error(found)
        if nested is not None:
            return nested
    return None


def _json_rate_limit(value: Any) -> object | None:
    """Rate-limit text in JSON from a run already known to have failed."""
    if isinstance(value, str):
        return value if is_rate_limited(value) else None
    if isinstance(value, list):
        for found in value:
            error = _json_rate_limit(found)
            if error is not None:
                return error
        return None
    if isinstance(value, dict):
        for found in value.values():
            error = _json_rate_limit(found)
            if error is not None:
                return error
    return None


def _error_text(value: Any) -> object | None:
    """The useful text or status held by a JSON value already known to be an error."""
    if isinstance(value, str):
        return value if value.strip() else None
    if isinstance(value, list):
        for found in value:
            error = _error_text(found)
            if error is not None:
                return error
        return None
    if not isinstance(value, dict):
        return value if value is not None and not isinstance(value, bool) else None
    for key in ("error", "message", "result", "detail", "error_info",
                "api_error_status", "status", "code"):
        error = _error_text(value.get(key))
        if error is not None:
            return error
    kind = value.get("type")
    if isinstance(kind, str) and kind.casefold() not in ("error", "result", "message"):
        return kind
    for key, found in value.items():
        if key not in ("type", "is_error", "subtype"):
            error = _error_text(found)
            if error is not None:
                return error
    return None


__all__ = ["RESULT_SUFFIX", "Result", "from_end", "is_rate_limited", "one_line",
           "read", "result_path", "wrapped_headless"]
