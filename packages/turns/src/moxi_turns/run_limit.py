"""Per-turn time and tool-call limits for stamped sessions.

A launcher stamps `RUN_LIMIT_ENV` with `{"s": seconds, "calls": calls}`. Zero means no
limit of that kind. The `turns.run-limit` guard checks calls for the open turn, and the
guard runner counts one only after every guard admits it. The guard refuses every call
after either bound with `REFUSAL`. A reporting child's listed `moxi turns report` shell
command remains available so it can finish.
The guard fails closed: `on_error = "deny"`, and a stamped session whose table lacks the
guard refuses every call other than that safe report command by its stand-in
(`guards.run.GuardRunner`, and the Claude runner's own copy).
"""

from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass

from . import tool_list

#: The variable a launcher stamps with one turn's limits.
RUN_LIMIT_ENV = "MOXI_TURNS_RUN_LIMIT"
#: The run-limit guard's table id.
GUARD_ID = "turns.run-limit"
#: The stand-in's name on the leg (`stand_in`) for a stamped session whose table lacks the
#: guard.
STAND_IN = "run_limit"
#: The listed command that remains available after a limit is reached.
REPORT_COMMAND = "command:moxi turns report"
#: A refusal after a limit is reached: calls already admitted and whole elapsed seconds.
REFUSAL = "run limit reached ({calls} calls, {seconds} s): finish now"
BAD_STAMP = "this session's run limit does not read, so every call is refused"
NO_TURN = "this session's turn start is not known, so its run limit cannot be checked"
NO_GUARD = ("turns' run-limit guard didn't load, so this session's run limit can't be "
            "checked; nothing ran")


@dataclass(frozen=True)
class Stamp:
    """One turn's limits: seconds and calls, zero meaning none."""

    seconds: int
    calls: int


def run_limit_stamp(seconds: int, calls: int) -> str:
    """The compact JSON stamp for `seconds` and `calls`."""
    return json.dumps({"s": int(seconds), "calls": int(calls)}, separators=(",", ":"))


def read_stamp(value: object) -> Stamp | None:
    """`value` as a valid nonempty stamp, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    seconds, calls = data.get("s"), data.get("calls")
    if any(isinstance(number, bool) or not isinstance(number, int) or number < 0
           for number in (seconds, calls)):
        return None
    if not seconds and not calls:
        return None
    return Stamp(seconds, calls)


def stamped(env: Mapping[str, str]) -> bool:
    """Whether a session runs the guard: its launch stamped `RUN_LIMIT_ENV`."""
    return bool((env or {}).get(RUN_LIMIT_ENV, "").strip())


_lock = threading.Lock()
_counts: OrderedDict[tuple[object, float], int] = OrderedDict()
_KEPT = 256
_clock = time.time


def _turn_key(call) -> tuple[object, float] | None:
    started_at = getattr(call, "turn_started_at", None)
    if not isinstance(started_at, (int, float)) or isinstance(started_at, bool) \
            or started_at <= 0:
        return None
    session = call.session_id if call.session_id is not None else id(call.env)
    return session, float(started_at)


def _report_call(call) -> bool:
    """Whether `call` attempts the reporting child's listed report command."""
    tools = tool_list.read_stamp((call.env or {}).get(tool_list.TOOLS_ENV))
    if tools is None or REPORT_COMMAND not in tools.entries:
        return False
    column = tool_list.tool_map(call.harness, env=call.env)
    return column is not None and call.tool == column.shell and tool_list.report_attempt(
        (call.input or {}).get("command"), tools.entries)


def judge(call):
    """Refuse a call after the stamped turn's seconds or admitted-call limit, without
    counting it. `admit` counts it after every guard admits the call."""
    from .guards import Deny

    if _report_call(call):
        return None
    limit = read_stamp((call.env or {}).get(RUN_LIMIT_ENV))
    if limit is None:
        return Deny(BAD_STAMP)
    key = _turn_key(call)
    if key is None:
        return Deny(NO_TURN)
    elapsed = max(0, int(_clock() - key[1]))
    with _lock:
        calls = _counts.get(key, 0)
        if (limit.calls and calls >= limit.calls) or \
                (limit.seconds and elapsed >= limit.seconds):
            return Deny(REFUSAL.format(calls=calls, seconds=elapsed))
    return None


def admit(call):
    """Count `call` atomically after every guard admitted it, or refuse it if a bound was
    reached since `judge` checked it."""
    from .guards import Deny

    if _report_call(call):
        return None
    limit = read_stamp((call.env or {}).get(RUN_LIMIT_ENV))
    if limit is None:
        return Deny(BAD_STAMP)
    key = _turn_key(call)
    if key is None:
        return Deny(NO_TURN)
    elapsed = max(0, int(_clock() - key[1]))
    with _lock:
        calls = _counts.get(key, 0)
        if (limit.calls and calls >= limit.calls) or \
                (limit.seconds and elapsed >= limit.seconds):
            return Deny(REFUSAL.format(calls=calls, seconds=elapsed))
        _counts[key] = calls + 1
        _counts.move_to_end(key)
        while len(_counts) > _KEPT:
            _counts.popitem(last=False)
    return None


def stand_in_admits(call) -> bool:
    """Whether `call` is the reporting child's listed safe `moxi turns report` command,
    which stays available even when the run-limit guard did not load."""
    tools = tool_list.read_stamp((call.env or {}).get(tool_list.TOOLS_ENV))
    if tools is None or REPORT_COMMAND not in tools.entries:
        return False
    column = tool_list.tool_map(call.harness, env=call.env)
    return (column is not None and call.tool == column.shell
            and tool_list.report_admitted(call.input or {}, tools.entries))


def stand_in_judge(call):
    """The stand-in judge for a stamped session whose table lacks `turns.run-limit`."""
    from .guards import Deny

    return None if stand_in_admits(call) else Deny(NO_GUARD)


def _reset() -> None:
    """Clear the endpoint-process counts (tests)."""
    with _lock:
        _counts.clear()


__all__ = ["RUN_LIMIT_ENV", "GUARD_ID", "STAND_IN", "REPORT_COMMAND", "REFUSAL",
           "BAD_STAMP", "NO_TURN", "NO_GUARD", "Stamp", "run_limit_stamp", "read_stamp",
           "stamped", "stand_in_admits", "stand_in_judge", "judge", "admit"]
