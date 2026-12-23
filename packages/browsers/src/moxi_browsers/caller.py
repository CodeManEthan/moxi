"""Who runs a browsers command: the agent session above it, or an unplaced caller.

`find()` asks turns' `find(pid=os.getpid())`, reached through `moxi.modules.load` at
`TURNS_INTERFACE`, the lowest interface that offers it. turns walks up from this
process and answers with the nearest session whose endpoint answers. That session is an
`AgentSession`, its id, harness and the harness's process id where turns knows it; the
session object turns gives is closed before `find` returns.

Anything else is an `Unplaced` caller, with the reason (`Unplaced.reason`, one of
`UNPLACED_REASONS`) and the words of what was found:

- `NO_TURNS`: turns is not installed;
- `TURNS_UNUSABLE`: turns is too old to offer `TURNS_INTERFACE`, or it can't be loaded;
- `LOOKUP_FAILED`: the lookup raised, an endpoint that speaks an old turns protocol
  version among the causes, or the session it found gave no id or harness;
- `NO_SESSION`: no session answers above this process, as for a process detached from
  the session that started it.

An unplaced caller is treated as an agent with no session. No session found is not proof
that a person ran the command: nothing here tells who did. A command an agent runs keeps
its session's environment, so turns looks where that session's endpoint is, under the
same runtime folder whether or not `XDG_RUNTIME_DIR` is set. The test fence's own error
(`moxi.paths.UnfencedTest`) is raised on, never read as no session.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from moxi import modules
from moxi.paths import UnfencedTest

#: The turns interface `find` loads: the lowest that offers `find(pid=)`.
TURNS_INTERFACE = 2
#: turns is not installed.
NO_TURNS = "no-turns"
#: turns is installed but too old for `TURNS_INTERFACE`, or can't be loaded.
TURNS_UNUSABLE = "turns-unusable"
#: turns' lookup raised, or the session it found named no id or harness.
LOOKUP_FAILED = "lookup-failed"
#: No session answers above this process.
NO_SESSION = "no-session"
#: Every reason an `Unplaced` caller carries.
UNPLACED_REASONS = (NO_TURNS, TURNS_UNUSABLE, LOOKUP_FAILED, NO_SESSION)


@dataclass(frozen=True)
class AgentSession:
    """The agent session a command runs in, as turns found it."""

    #: The session's id.
    session: str
    harness: str
    #: The harness's process id, which an agent's open lives no longer than; None when
    #: turns doesn't know it.
    pid: int | None = None


@dataclass(frozen=True)
class Unplaced:
    """A caller no session was found for: an agent with no session."""

    #: One of `UNPLACED_REASONS`.
    reason: str
    #: What was found, in words.
    detail: str


def find() -> AgentSession | Unplaced:
    """The session above this process, or an unplaced caller with the reason. Raises
    nothing but `UnfencedTest`."""
    found = modules.load("turns", interface=TURNS_INTERFACE)
    if not found.ok:
        if found.state == modules.ABSENT:
            return Unplaced(NO_TURNS, "turns is not installed")
        return Unplaced(TURNS_UNUSABLE, f"turns can't be used: {found.reason}")
    try:
        session_obj = found.api.find(pid=os.getpid())
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - a lookup that fails places no caller
        return Unplaced(LOOKUP_FAILED, f"turns' lookup failed: {_describe(exc)}")
    if session_obj is None:
        return Unplaced(NO_SESSION, "no session answers above this process")
    try:
        session = session_obj.session_id
        harness = session_obj.harness
        pid = getattr(session_obj, "pid", None)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - an unread answer places no caller
        return Unplaced(LOOKUP_FAILED, f"the session turns found can't be read: "
                                       f"{_describe(exc)}")
    finally:
        _close(session_obj)
    if not isinstance(session, str) or not session or not isinstance(harness, str) \
            or not harness:
        return Unplaced(LOOKUP_FAILED, "the session turns found names no id or harness")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        pid = None
    return AgentSession(session=session, harness=harness, pid=pid)


def _close(session_obj) -> None:
    """Closes turns' session object; a close that fails changes no answer."""
    try:
        session_obj.close()
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001, S110 - the answer is read already
        pass


def _describe(exc: BaseException) -> str:
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


__all__ = [
    "LOOKUP_FAILED",
    "NO_SESSION",
    "NO_TURNS",
    "TURNS_INTERFACE",
    "TURNS_UNUSABLE",
    "UNPLACED_REASONS",
    "AgentSession",
    "Unplaced",
    "find",
]
