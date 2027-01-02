"""An act on a build: the session that took it and, later, the agent of that session.

A worker is recorded as working on a build only from an act it takes on that build
through rounds: `moxi rounds claim` for a worker, `moxi rounds commission` for whoever
starts the build. Both run this module's steps the same way, on every harness:

1. **The session** (`caller`): turns walks up from this process to the nearest harness
   process an endpoint serves and answers that endpoint's harness and session id. A
   harness's environment is never read for it, since a nested session's commands see the
   variables of the session around it. Where turns is not installed, can't be read, or
   serves no session above this process, the act has no session; it is still recorded.
2. **The agents gate** (`caller`'s `sole`): the session's agents as turns lists them.
   `sole` is true when the list is complete and no entry but a shell is busy, so only
   the main loop can have run the command; otherwise false. `busy` is its other half:
   true only when the list is complete and an entry other than a shell is busy, so a
   subagent may have run it.
3. **The act's id** (`new_act`): 16 random hex. The verb writes it in its event and prints
   it on its last line (`act_line`), and nothing else in rounds prints it.
4. **The settler** (`start_settler`): one detached process per act, which reads the
   session's records through sessions until it sees the act's line as a call's result,
   and records whose record held it (`settler.py`). It is started only where the act
   has a session and sessions is installed.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import time
from dataclasses import dataclass

from .errors import UnfencedTest

#: How long the settler looks for the act's call result, from the act.
SETTLE_S = 60

#: The turns interface this module reads: `find(pid=)` and `Session.agents()`.
TURNS_INTERFACE = 2
#: The sessions interface the settler reads: `find`, `subagents` and `records_since`.
SESSIONS_INTERFACE = 6
#: The launcher interface whose `REQUEST_ENV` constant names the launch stamp.
LAUNCHER_INTERFACE = 1

#: An agents entry of this kind is a background shell, which runs no rounds command
#: of its own.
SHELL = "shell"


@dataclass(frozen=True)
class Caller:
    """Who took an act: the `harness` and `session` turns found above this process, both
    None where it found none, and `sole`, the agents gate's answer. `busy` is true only
    where the agents list is complete and an agent other than a shell is busy, so a
    subagent may have run the command; false also where the list can't be read."""

    harness: str | None
    session: str | None
    sole: bool
    busy: bool = False

    @property
    def has_session(self) -> bool:
        return self.session is not None


#: No session: what an act records where turns found none.
NO_SESSION = Caller(None, None, sole=False)


def _turns():
    from moxi import modules

    found = modules.load("turns", interface=TURNS_INTERFACE)
    return found.api if found.ok else None


def sessions_api():
    """sessions' API at the interface the settler reads, or None when sessions is not
    installed or can't be loaded."""
    from moxi import modules

    found = modules.load("sessions", interface=SESSIONS_INTERFACE)
    return found.api if found.ok else None


def _launcher():
    from moxi import modules

    if not modules.available("launcher"):
        return None
    found = modules.load("launcher", interface=LAUNCHER_INTERFACE)
    return found.api if found.ok else None


def launch_id(env=None, *, launcher=None) -> str | None:
    """The launcher's request id stamped on this session, read from the environment
    variable named by the launcher API's `REQUEST_ENV` constant; None when launcher is
    absent, can't be loaded, or the stamp is unset."""
    launcher = _launcher() if launcher is None else launcher
    if launcher is None:
        return None
    var = getattr(launcher, "REQUEST_ENV", None)
    if not isinstance(var, str) or not var:
        return None
    source = os.environ if env is None else env
    value = source.get(var)
    if not isinstance(value, str):
        return None
    return value.strip() or None


def caller(pid: int | None = None, *, turns=None) -> Caller:
    """The session above the process `pid` (this one by default), and the agents gate's
    answer for it. `turns` stands in for turns' API. Never raises for turns: what it
    can't answer is no session, or `sole` false."""
    turns = _turns() if turns is None else turns
    if turns is None:
        return NO_SESSION
    try:
        session_obj = turns.find(pid=os.getpid() if pid is None else pid)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - a claim never refuses for want of a session
        return NO_SESSION
    if session_obj is None:
        return NO_SESSION
    try:
        session = session_obj.session_id
        harness = session_obj.harness or None
        if not session or harness is None:
            return NO_SESSION
        try:
            agents = session_obj.agents()
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 - an unread list is not a complete one
            return Caller(harness, session, sole=False)
        return Caller(harness, session, sole=is_sole(agents), busy=is_busy(agents))
    finally:
        session_obj.close()


def is_sole(agents) -> bool:
    """Whether only the main loop can have run a command, by turns' agents list
    `agents`: the list is complete and no entry but a shell is busy."""
    if not getattr(agents, "complete", False):
        return False
    return not any(one.busy and one.kind != SHELL for one in agents.entries)


def is_busy(agents) -> bool:
    """Whether turns' agents list `agents` is complete and shows an agent other than a
    shell busy, so a subagent may have run a command."""
    if not getattr(agents, "complete", False):
        return False
    return any(one.busy and one.kind != SHELL for one in agents.entries)


def new_act() -> str:
    """A new act id: 16 random hex digits."""
    return secrets.token_hex(8)


def act_line(said: str, act: str) -> str:
    """The act's line, the last a verb prints: what it did, then the act's id."""
    return f"{said}; act {act}"


def ends_with_act(output: str, act: str) -> bool:
    """Whether the last line of `output` with any text on it is an act's line for
    `act`."""
    for line in reversed(output.splitlines()):
        if line.strip():
            return line.rstrip().endswith(f"; act {act}")
    return False


def no_session_line(what: str, *, of: str = "build") -> str:
    """What a verb says when its act found no session."""
    return (f"no session turns serves was found above this command, so the {of} will "
            f"show no session for this {what}")


def start_settler(*, name: str, stage: str | None, build: str | None, act: str,
                  verb: str, caller_: Caller, step: str | None = None,
                  at_s: float | None = None, spawn=None) -> bool:
    """Start the act's settler, detached, and return at once: True when one started.
    None starts for an act with no session, or where sessions is not installed; then
    the act's agent is not known. `spawn` stands in for `moxi.proc.spawn`."""
    if not caller_.has_session or sessions_api() is None:
        return False
    at_s = time.time() if at_s is None else at_s
    given = {"name": name, "stage": stage, "build": build, "step": step, "act": act,
             "verb": verb, "harness": caller_.harness, "session": caller_.session,
             "sole": caller_.sole, "deadline_s": at_s + SETTLE_S}
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    if spawn is None:
        import moxi.proc

        spawn = moxi.proc.spawn
    try:
        spawn([sys.executable, "-P", "-m", "moxi_rounds.settler", json.dumps(given)],
              env=env, detached=True, output=os.devnull)
    except OSError:
        return False
    return True


__all__ = ["SETTLE_S", "TURNS_INTERFACE", "SESSIONS_INTERFACE", "LAUNCHER_INTERFACE",
           "SHELL", "Caller", "NO_SESSION", "sessions_api", "launch_id", "caller",
           "is_busy", "is_sole", "new_act", "act_line", "ends_with_act", "no_session_line",
           "start_settler"]
