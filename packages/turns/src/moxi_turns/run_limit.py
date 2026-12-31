"""Per-turn time and tool-call limits for stamped sessions.

A launcher stamps `RUN_LIMIT_ENV` with `{"s": seconds, "calls": calls}`, and
`"handoff": path` when the launch names a hand-off file. Zero means no limit of that kind.
The `turns.run-limit` guard checks calls for the open turn, and the guard runner counts
one only after every guard admits it. The call that crosses `run_limit.warn_percent` of
either bound runs with one added line, the warning (`run_limit.warning_text`, by default
naming the hand-off file, else the report), once per turn. The guard refuses every call
after either bound with `REFUSAL`. In a turn with a calls limit, calls another guard refused
have a count of their own (`refuse`, told by the guard runner), once a call by its
`tool_use_id`: at `refused_bound` of them, the calls limit and never under
`REFUSED_FLOOR`, the guard refuses every later call with `REFUSED`. The call that reaches it
keeps its own guard's reason. A refusal of the run limit itself, a call at the ask step and
the listed report command don't count, and refused calls don't count toward the calls
limit. Seconds count from the turn's start, or from when a
steer last started them again in it (`ToolCall.limit_started_at`); the seconds' warning
then comes once more. Both call counts are the turn's and never restart. A reporting child's
listed `moxi turns report` shell command remains available so it can finish.
The guard judges only a stamped session: in a session whose environment holds no
`RUN_LIMIT_ENV` at all, `judge` and `admit` let every call through and count, mark and warn
nothing, so the guard on `guards.run` limits nothing there. The guard fails closed:
`on_error = "deny"`, a stamp that is there and doesn't read (empty, blank or broken)
refuses every call (`BAD_STAMP`), as does a call whose turn start is unknown (`NO_TURN`),
and a stamped session whose table lacks the guard refuses every call other than that
safe report command by its stand-in (`NO_GUARD`: `guards.run.GuardRunner`, and the Claude
runner's own copy, which tells its endpoint). Each of these refusals, and `REFUSAL`, marks
the session in turns' state (`mark_refused`), which `run_limit_reached` reads.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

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
#: A refusal after the turn's refused calls reach their bound (`refused_bound`).
REFUSED = "run limit reached ({refused} calls refused in this turn): finish now"
#: The fewest refused calls a turn with a calls limit is allowed (`refused_bound`).
REFUSED_FLOOR = 5
BAD_STAMP = "this session's run limit does not read, so every call is refused"
NO_TURN = "this session's turn start is not known, so its run limit cannot be checked"
NO_GUARD = ("turns' run-limit guard didn't load, so this session's run limit can't be "
            "checked; nothing ran")
#: The settings for the warning: its percent of either bound (0: none) and its text.
WARN_PERCENT_KEY = "run_limit.warn_percent"
WARNING_TEXT_KEY = "run_limit.warning_text"
WARN_PERCENT_DEFAULT = 80
#: The warning's default text when the launch names a hand-off file, and when it doesn't.
#: `{limit}` is the bounds in words, `{calls}` and `{seconds}` the numbers, `{handoff}` the
#: hand-off file (or "your report").
WARNING_HANDOFF = ("the run limit stops your tools at {limit}; finish the smallest safe "
                   "unit, commit it, write your hand-off to {handoff} with its first line "
                   "`state: left`, `state: blocked: <why>` or `state: done`, and stop")
WARNING_REPORT = ("the run limit stops your tools at {limit}; finish the smallest safe "
                  "unit, commit it, write your hand-off into your report, and stop")
#: The store of run-limit refusals under turns' state directory, one folder a harness.
STORE = "run-limit"


@dataclass(frozen=True)
class Stamp:
    """One turn's limits: seconds and calls, zero meaning none; and the launch's hand-off
    file, None when it names none."""

    seconds: int
    calls: int
    handoff_to: str | None = None


def run_limit_stamp(seconds: int, calls: int, handoff_to: str | None = None) -> str:
    """The compact JSON stamp for `seconds` and `calls`, naming the launch's hand-off file
    `handoff_to` when it has one."""
    data: dict[str, object] = {"s": int(seconds), "calls": int(calls)}
    if handoff_to:
        data["handoff"] = os.fspath(handoff_to)
    return json.dumps(data, separators=(",", ":"))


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
    handoff = data.get("handoff")
    return Stamp(seconds, calls, handoff if isinstance(handoff, str) and handoff else None)


def stamped(env: Mapping[str, str]) -> bool:
    """Whether a session runs the guard: its launch stamped `RUN_LIMIT_ENV`."""
    return bool((env or {}).get(RUN_LIMIT_ENV, "").strip())


_lock = threading.Lock()
_counts: OrderedDict[tuple[object, float], int] = OrderedDict()
#: Each turn's refused calls: how many, and the `tool_use_id`s counted.
_refused: OrderedDict[tuple[object, float], tuple[int, frozenset[str]]] = OrderedDict()
#: Each turn's warning settings (None: no warning), and the start its seconds counted from
#: when it was last warned (None: not yet).
_warned: OrderedDict[tuple[object, float],
                     tuple[tuple[int, str] | None, float | None]] = OrderedDict()
_KEPT = 256
_clock = time.time


def _turn_key(call) -> tuple[object, float] | None:
    started_at = getattr(call, "turn_started_at", None)
    if not isinstance(started_at, (int, float)) or isinstance(started_at, bool) \
            or started_at <= 0:
        return None
    session = call.session_id if call.session_id is not None else id(call.env)
    return session, float(started_at)


def _seconds(call, turn_start: float) -> tuple[int, float]:
    """The whole seconds `call`'s limit has run, and the start they count from: the latest
    restart of the turn's limit, else the turn's start. The restart is read again here,
    after the clock, so one that came since the call was asked counts."""
    now = _clock()
    read = getattr(call, "limit_start", None)
    started = [getattr(call, "limit_started_at", None), read() if read is not None else None]
    start = max([turn_start, *(at for at in started if at is not None)])
    return max(0, int(now - start)), start


def refused_bound(limit: Stamp) -> int:
    """How many refused calls a turn of `limit` is allowed: its calls limit, never under
    `REFUSED_FLOOR`; 0, no bound, with no calls limit."""
    return max(limit.calls, REFUSED_FLOOR) if limit.calls else 0


def calls_spent(session: object, turn_start: float, env: Mapping[str, str] | None) -> bool:
    """Whether the turn of `session` that started at `turn_start` has used every call its
    stamped limit admits, or reached its bound of refused calls; False with no calls
    limit."""
    limit = read_stamp((env or {}).get(RUN_LIMIT_ENV))
    if limit is None or not limit.calls:
        return False
    key = (session, float(turn_start))
    with _lock:
        return _counts.get(key, 0) >= limit.calls or \
            _refused.get(key, (0,))[0] >= refused_bound(limit)


def _reached(limit: Stamp, key: tuple[object, float], elapsed: int) -> str | None:
    """Under the lock: the refusal for a turn `key` of `limit` past a bound at `elapsed`
    seconds, or None."""
    calls = _counts.get(key, 0)
    if (limit.calls and calls >= limit.calls) or (limit.seconds and elapsed >= limit.seconds):
        return REFUSAL.format(calls=calls, seconds=elapsed)
    refused = _refused.get(key, (0,))[0]
    if limit.calls and refused >= refused_bound(limit):
        return REFUSED.format(refused=refused)
    return None


def _report_call(call) -> bool:
    """Whether `call` attempts the reporting child's listed report command."""
    tools = tool_list.read_stamp((call.env or {}).get(tool_list.TOOLS_ENV))
    if tools is None or REPORT_COMMAND not in tools.entries:
        return False
    column = tool_list.tool_map(call.harness, env=call.env)
    return column is not None and call.tool == column.shell and tool_list.report_attempt(
        (call.input or {}).get("command"), tools.entries)


def _has_stamp(call) -> bool:
    """Whether `call`'s environment holds `RUN_LIMIT_ENV` at all, read or not: a variable
    that is set, empty and blank included, is a stamp."""
    return RUN_LIMIT_ENV in (call.env or {})


def judge(call):
    """Refuse a call after the stamped turn's seconds, admitted-call limit or bound of
    refused calls, without counting it; let every call of a session with no stamp through
    (`_has_stamp`). `admit` counts it after every guard admits the call, `refuse` after
    another guard refused it."""
    from .guards import Deny

    if not _has_stamp(call) or _report_call(call):
        return None
    limit = read_stamp((call.env or {}).get(RUN_LIMIT_ENV))
    if limit is None:
        _mark(call)
        return Deny(BAD_STAMP)
    key = _turn_key(call)
    if key is None:
        _mark(call)
        return Deny(NO_TURN)
    elapsed, _ = _seconds(call, key[1])
    with _lock:
        reached = _reached(limit, key, elapsed)
    if reached is not None:
        _mark(call)
        return Deny(reached)
    return None


def refuse(call) -> None:
    """Count `call`, which another guard refused after `judge` let it through, among its
    turn's refused calls: only in a turn with a calls limit, once a `tool_use_id`, and none
    past the bound. The listed report command, and a call of a session with no stamp, a
    stamp that doesn't read or an unknown turn, count nothing."""
    if not _has_stamp(call) or _report_call(call):
        return
    limit = read_stamp((call.env or {}).get(RUN_LIMIT_ENV))
    key = _turn_key(call)
    if limit is None or not limit.calls or key is None:
        return
    use_id = call.tool_use_id if isinstance(call.tool_use_id, str) and call.tool_use_id \
        else None
    with _lock:
        refused, ids = _refused.get(key, (0, frozenset()))
        if refused >= refused_bound(limit) or use_id in ids:
            return
        _refused[key] = (refused + 1, ids | {use_id} if use_id is not None else ids)
        _refused.move_to_end(key)
        while len(_refused) > _KEPT:
            _refused.popitem(last=False)


def admit(call):
    """Count `call` atomically after every guard admitted it, or refuse it if a bound was
    reached since `judge` checked it. The call that crosses `run_limit.warn_percent` of
    either bound is answered `Allow(warning)`, once per turn, and again by the seconds
    alone after each restart of them; any other admitted call None. A call of a session
    with no stamp is None, and nothing is counted for it."""
    from .guards import Allow, Deny

    if not _has_stamp(call) or _report_call(call):
        return None
    limit = read_stamp((call.env or {}).get(RUN_LIMIT_ENV))
    if limit is None:
        _mark(call)
        return Deny(BAD_STAMP)
    key = _turn_key(call)
    if key is None:
        _mark(call)
        return Deny(NO_TURN)
    elapsed, start = _seconds(call, key[1])
    with _lock:
        known = _warned.get(key)
    conf, warned_from = known if known is not None else (_warn_settings(call.env), None)
    warn = False
    with _lock:
        calls = _counts.get(key, 0)
        reached = _reached(limit, key, elapsed)
        if reached is None:
            _counts[key] = calls + 1
            _counts.move_to_end(key)
            while len(_counts) > _KEPT:
                _counts.popitem(last=False)
            conf, warned_from = _warned.get(key, (conf, warned_from))
            if conf is not None and (warned_from is None or start > warned_from):
                # A turn warned before its seconds started again warns by them alone.
                warn = _crosses(limit, calls + 1 if warned_from is None else 0, elapsed,
                                conf[0])
            _warned[key] = (conf, start if warn else warned_from)
            _warned.move_to_end(key)
            while len(_warned) > _KEPT:
                _warned.popitem(last=False)
    if reached is not None:
        _mark(call)
        return Deny(reached)
    if warn and conf is not None:
        return Allow(warning(limit, conf[1]))
    return None


def _crosses(limit: Stamp, calls: int, elapsed: int, percent: int) -> bool:
    """Whether `calls` admitted calls or `elapsed` seconds reach `percent` of a bound."""
    if percent <= 0:
        return False
    return bool((limit.calls and calls * 100 >= percent * limit.calls)
                or (limit.seconds and elapsed * 100 >= percent * limit.seconds))


def _warn_settings(env: Mapping[str, str] | None) -> tuple[int, str] | None:
    """The warning's percent and text from turns' settings, None when the percent is 0.
    Settings that don't read give the defaults."""
    percent, text = WARN_PERCENT_DEFAULT, ""
    try:
        from . import config

        settings = config.load(env)
        percent, text = int(settings[WARN_PERCENT_KEY]), str(settings[WARNING_TEXT_KEY] or "")
    except Exception:  # noqa: BLE001 - unreadable settings warn by the defaults
        pass
    return None if percent <= 0 else (percent, text)


def _bounds(limit: Stamp) -> str:
    """`limit`'s bounds in words: "6 calls or 5400 seconds", or the one it sets."""
    parts = [f"{limit.calls} calls" if limit.calls else "",
             f"{limit.seconds} seconds" if limit.seconds else ""]
    return " or ".join(p for p in parts if p)


def warning(limit: Stamp, text: str = "") -> str:
    """The warning line for `limit`: `text` (turns' `run_limit.warning_text`) with its
    placeholders filled, or the default for a launch with or without a hand-off file."""
    if not text:
        text = WARNING_HANDOFF if limit.handoff_to else WARNING_REPORT
    for name, value in (("{limit}", _bounds(limit)), ("{calls}", str(limit.calls)),
                        ("{seconds}", str(limit.seconds)),
                        ("{handoff}", limit.handoff_to or "your report")):
        text = text.replace(name, value)
    return text


def store_dir(harness: str, env: Mapping[str, str] | None = None) -> Path:
    """``STATE/turns/run-limit/<harness>`` for `env`."""
    from moxi.paths import Layout

    from .config import MODULE

    return Layout(MODULE).state_dir(env) / STORE / harness


def _mark_path(harness: str, session_id: str, env: Mapping[str, str] | None) -> Path:
    from .hookresults import file_name

    return store_dir(harness, env) / f"{file_name(session_id)}.jsonl"


def _mark(call) -> None:
    """Note that `call`'s session had a run-limit refusal (`mark_refused`)."""
    mark_refused(getattr(call, "harness", None), getattr(call, "session_id", None),
                 env=getattr(call, "env", None))


def mark_refused(harness: object, session: object, *,
                 env: Mapping[str, str] | None = None) -> None:
    """Note that `session` on `harness` had a run-limit refusal, once a session: a bound
    reached, or a fail-closed refusal (`BAD_STAMP`, `NO_TURN`, `NO_GUARD`). Best effort: a
    session id missing or a write that fails leaves no mark."""
    if not isinstance(session, str) or not session or not isinstance(harness, str) \
            or harness not in _HARNESSES:
        return
    try:
        from moxi import files

        path = _mark_path(harness, session, env)
        if path.is_file():
            return
        files.append_record(path, {"at": _clock(), "session_id": session})
    except Exception:  # noqa: BLE001 - the refusal stands without its mark
        import logging

        logging.getLogger(__name__).warning("run limit: could not mark session %s",
                                            session, exc_info=True)


_HARNESSES = ("claude", "codex", "opencode", "pi")


def run_limit_reached(harness: str, session_id: str, *,
                      env: Mapping[str, str] | None = None) -> bool | None:
    """Whether turns refused a call of `session_id` on `harness` for its run limit: True
    when it did, False when turns' record reads and holds none, None when turns can't
    tell (an unknown harness, an empty id, or a record that doesn't read)."""
    if harness not in _HARNESSES or not isinstance(session_id, str) or not session_id:
        return None
    try:
        path = _mark_path(harness, session_id, env)
        if path.is_file():
            return True
        harness_dir = path.parent
        if harness_dir.exists() and not harness_dir.is_dir():
            return None
        if harness_dir.is_dir():
            os.listdir(harness_dir)
        return False
    except OSError:
        return None


def run_limit_covers(harness: str) -> bool:
    """Whether turns' shipped run-limit guard judges every call of `harness`."""
    from .guards import GUARDS

    return any(g.name == "run-limit" and "*" in tuple(g.calls.get(harness) or ())
               for g in GUARDS)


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

    if stand_in_admits(call):
        return None
    _mark(call)
    return Deny(NO_GUARD)


def _reset() -> None:
    """Clear the endpoint-process counts (tests)."""
    with _lock:
        _counts.clear()
        _refused.clear()
        _warned.clear()


__all__ = ["RUN_LIMIT_ENV", "GUARD_ID", "STAND_IN", "REPORT_COMMAND", "REFUSAL",
           "REFUSED", "REFUSED_FLOOR", "refuse", "refused_bound",
           "BAD_STAMP", "NO_TURN", "NO_GUARD", "Stamp", "run_limit_stamp", "read_stamp",
           "stamped", "stand_in_admits", "stand_in_judge", "judge", "admit", "calls_spent",
           "WARN_PERCENT_KEY", "WARNING_TEXT_KEY", "WARN_PERCENT_DEFAULT", "WARNING_HANDOFF",
           "WARNING_REPORT", "STORE", "warning", "store_dir", "mark_refused",
           "run_limit_reached", "run_limit_covers"]
