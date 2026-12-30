"""A queued launch's harness-turn result.

The comms headless adapter writes each answer until the authoritative first turn error
for a wrapped launch.
Plain headless harnesses report their one turn through their exit status and run log.
This is the queue's one adapter over both forms: it returns a completed turn, an ordinary
turn failure, a rate-limited turn failure, an outage (a server error or a dropped
connection, read from the harness's own error and never from a tool's output), or proof
that a Claude session contains only synthetic API-error replies and no model request.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import catalog, targets

RESULT_SUFFIX = targets.TURN_RESULT_FILE
LOG_TAIL_BYTES = 128 * 1024
_ERROR_WITH_NO_DETAIL = "error with no detail"
_RATE_LIMIT = re.compile(
    r"(?:\b(?:http(?: status)?\s*)?(?:429|529)\b|rate[- _]?limit(?:ed|ing)?|"
    r"too many requests|overload(?:ed|ing)?|server[- _]?overloaded|at capacity)",
    re.IGNORECASE)
#: The JSON blocks that carry what a tool call returned. What a tool returned is the
#: session's business, never the harness's error or rate limit.
_TOOL_RESULTS = frozenset({"tool_result", "mcp_tool_result"})
#: A Claude Code `rate_limit_event`'s statuses that let the request through.
_LIMIT_ALLOWED = frozenset({"allowed", "allowed_warning"})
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
#: The harness's own error line for an outage that is no rate limit: HTTP 500, 502, 503
#: or 504, or a server or connection failure in words. A status number counts only after
#: `http` or an `error:` prefix, so a tool's line that starts with one (`500 passed`) is
#: no outage.
_OUTAGE_LINE = re.compile(
    r"^(?:"
    r"(?:(?:api\s+|stream\s+)?error:\s*)(?:http(?: status)?\s*)?(?:500|502|503|504)\b.*|"
    r"(?:(?:api\s+|stream\s+)?error:\s*)?http(?: status)?\s*(?:500|502|503|504)\b.*|"
    r"(?:(?:api\s+|stream\s+)?error:\s*)?"
    r"(?:internal server error|service unavailable|bad gateway|connection error|"
    r"connection reset|stream disconnected)\b.*"
    r")$",
    re.IGNORECASE)

#: Harnesses whose sessions reader marks replies made without a model request. Claude
#: Code is the only one with that record shape today.
SYNTHETIC_HARNESSES = ("claude",)
LOOK = object()


@dataclass(frozen=True)
class Result:
    """The recorded harness turn: completed, or failed with one-line `error`; `outage`
    when that error is an outage that is no rate limit (`is_outage`)."""

    completed: bool
    error: str | None = None
    rate_limited: bool = False
    reported: bool = True
    phase: str = "brief"
    brief_completed: bool = False
    outage: bool = False


@dataclass(frozen=True)
class Synthetic:
    """The newest synthetic API error and how many such replies the session holds."""

    words: str
    replies: int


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


def is_outage(error: str | None) -> bool:
    """Whether the harness's error line `error` is an outage that is no rate limit: HTTP
    500, 502, 503 or 504 after `http` or an `error:` prefix, an internal server error, a
    service unavailable, a bad gateway, a connection error or reset, or a disconnected
    stream."""
    return bool(error and not is_rate_limited(error) and _OUTAGE_LINE.fullmatch(error))


def _failed(error: str, **fields: Any) -> Result:
    """A failed turn with `error`, read for a rate limit and an outage."""
    return Result(completed=False, error=error, rate_limited=is_rate_limited(error),
                  outage=is_outage(error), **fields)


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
    return _failed(error, reported=True, phase=phase, brief_completed=brief_completed)


def from_end(request_id: str, *, argv: Sequence[str], status: object, signal: object,
             slot: bool = False, env: Mapping[str, str] | None = None) -> Result:
    """Adapt a launch end to its harness-turn result.

    A wrapped headless launch's adapter writes its authoritative record. With none, a
    log whose last Claude Code ``result`` record is a ``success`` that is not
    ``is_error`` completed its turn; any other wrapped launch failed. A plain harness's
    zero exit, or a slot's clean end, is successful regardless of free text in its log
    unless the harness emitted a JSON record with ``is_error`` true or type ``error``.
    Only a run already failed by a nonzero exit, a missing wrapped record, or a
    structured error uses log text to distinguish a rate limit from another failure.
    A tool call's result is never read as either, and a ``rate_limit_event`` counts only
    when its status refuses the request.
    """
    recorded = read(request_id, env=env)
    if recorded is not None:
        return recorded
    if wrapped_headless(argv):
        if _last_result_succeeded(_log_lines(request_id, env)):
            return Result(completed=True, brief_completed=True)
        error = _log_error(request_id, failed=True, env=env)
        if error:
            return _failed(error, reported=True)
        return Result(completed=False,
                      error="host stopped before its first turn completed", reported=True)
    failed = status != 0 and not slot
    error = _log_error(request_id, failed=failed, env=env)
    if error:
        return _failed(error, reported=True)
    if not failed:
        return Result(completed=True, brief_completed=True)
    fallback = (f"signal {signal}" if signal else
                f"exit {status}" if status is not None else "exit unknown")
    return Result(completed=False, error=fallback, reported=False)


def synthetic_only(harness: str, session_id: str | None, row: Any, *,
                   sessions: Any = LOOK,
                   env: Mapping[str, str] | None = None) -> Synthetic | None:
    """Read a session that contains synthetic API-error replies and no model request.

    A fork launch (`fork_of` on `row`) starts with a copy of the transcript of the session
    it forked, real requests and replies included, so for one only the records dated
    after its harness started (the row's `pid_started`, `_launched_at`) count, the
    synthetic replies too. A record with no date counts, and so does every record of a
    fork whose row holds no start time, as for a launch that is no fork.

    None also covers a missing sessions reader, a missing or bounded read, an ordinary
    assistant reply, and any read failure. The queue must keep its existing outcome
    whenever this read cannot prove the narrower result.
    """
    if harness not in SYNTHETIC_HARNESSES or not session_id or row is None:
        return None
    if sessions is LOOK:
        from . import joiner

        sessions = joiner.sessions_api()
    if sessions is None:
        return None
    try:
        from . import joiner

        root = joiner.transcripts_root(
            sessions, row, os.environ if env is None else env, session_id=session_id)
        found = sessions.find(harness, session_id, root=root)
        launched = _launched_at(row)
        replies = 0
        newest: tuple[tuple[int, float], str] | None = None
        for hit in found.hits:
            if hit.compressed or getattr(hit.source, "agent_id", None) is not None:
                continue
            last = sessions.last_request(hit.source)
            if last.request is not None:
                if not _before(last.request, launched):
                    return None
            elif last.ended != "start":
                return None
            back = sessions.records_back(hit.source, kinds=("message",))
            try:
                for message in back:
                    if getattr(message, "agent_id", None) is not None \
                            or getattr(message, "role", None) != "assistant":
                        continue
                    if _before(message, launched):
                        continue
                    if getattr(message, "synthetic", None) is not True:
                        return None
                    flags = getattr(message, "flags", {})
                    if not isinstance(flags, Mapping) \
                            or flags.get("isApiErrorMessage") is not True:
                        continue
                    replies += 1
                    when = getattr(message, "time", None)
                    rank = ((1, float(when))
                            if isinstance(when, (int, float)) and not isinstance(when, bool)
                            else (0, 0.0))
                    words = one_line(getattr(message, "text", None),
                                     fallback="synthetic API error")
                    if newest is None or rank > newest[0]:
                        newest = (rank, words)
            finally:
                close = getattr(back, "close", None)
                if callable(close):
                    close()
        return Synthetic(newest[1], replies) if newest is not None and replies else None
    except Exception:  # noqa: BLE001 -- an unprovable result keeps today's outcome
        return None


def _launched_at(row: Any) -> float | None:
    """When the harness of fork launch `row` started, in epoch seconds: its row's
    `pid_started`, the start of the process that writes the transcript, which a launch
    that waited sets later than the row's `created_at`. None for a launch that is no
    fork, and for one whose row holds no start time."""
    if not getattr(row, "fork_of", None):
        return None
    started = getattr(row, "pid_started", None)
    return float(started) if _is_epoch(started) else None


def _before(record: Any, launched: float | None) -> bool:
    """Whether `record` is dated before `launched`; never for an undated record."""
    when = getattr(record, "time", None)
    return launched is not None and _is_epoch(when) and float(when) < launched


def _is_epoch(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def wrapped_headless(argv: Sequence[str]) -> bool:
    """Whether `argv` is one of comms' headless harness wrappers: `comms <harness>`
    for every harness the catalog's files declare, with `--headless`."""
    pairs = {("comms", harness) for harness in catalog.HARNESSES}
    return "--headless" in argv and any(
        tuple(argv[index:index + 2]) in pairs
        for index in range(max(0, len(argv) - 1)))


def _log_lines(request_id: str, env: Mapping[str, str] | None = None) -> list[str]:
    """The non-empty lines of the run log's last `LOG_TAIL_BYTES`, or none."""
    path = targets.run_log(request_id, env)
    try:
        with path.open("rb") as log_fh:
            log_fh.seek(0, 2)
            size = log_fh.tell()
            log_fh.seek(max(0, size - LOG_TAIL_BYTES))
            text = log_fh.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]


def _last_result_succeeded(lines: Sequence[str]) -> bool:
    """Whether the last Claude Code `result` record in `lines` ended its turn: subtype
    `success` and `is_error` false."""
    for line in reversed(lines):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and value.get("type") == "result":
            return value.get("subtype") == "success" and value.get("is_error") is False
    return False


def _log_error(request_id: str, *, failed: bool,
               env: Mapping[str, str] | None = None) -> str | None:
    """A structured log error, or a native error line when the run already failed."""
    lines = _log_lines(request_id, env)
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
        if _API_ERROR_LINE.fullmatch(line) or _OUTAGE_LINE.fullmatch(line):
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
    if kind in _TOOL_RESULTS:
        return None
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
        kind = value.get("type")
        if kind in _TOOL_RESULTS:
            return None
        if kind == "rate_limit_event":
            return _refused_limit(value.get("rate_limit_info"))
        for found in value.values():
            error = _json_rate_limit(found)
            if error is not None:
                return error
    return None


def _refused_limit(info: Any) -> str | None:
    """The words for a Claude Code `rate_limit_event` that refused the request, or None
    for one whose status lets it through or names none."""
    status = info.get("status") if isinstance(info, dict) else None
    if not isinstance(status, str) or not status or status in _LIMIT_ALLOWED:
        return None
    kind = info.get("rateLimitType")
    return f"rate limit {status}" + (f" ({kind})" if isinstance(kind, str) and kind else "")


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


__all__ = ["RESULT_SUFFIX", "SYNTHETIC_HARNESSES", "Result", "Synthetic", "from_end",
           "is_outage", "is_rate_limited", "one_line", "read", "result_path",
           "synthetic_only", "wrapped_headless"]
