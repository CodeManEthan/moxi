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
   the main loop can have run the command; otherwise false.
3. **The act's id** (`new_act`): 16 random hex. The verb writes it in its event and prints
   it on its last line (`act_line`), and nothing else in rounds prints it.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass

#: The turns interface this module reads: `find(pid=)` and `Session.agents()`.
TURNS_INTERFACE = 2

#: An agents entry of this kind is a background shell, which runs no rounds command
#: of its own.
SHELL = "shell"


@dataclass(frozen=True)
class Caller:
    """Who took an act: the `harness` and `session` turns found above this process, both
    None where it found none, and `sole`, the agents gate's answer."""

    harness: str | None
    session: str | None
    sole: bool

    @property
    def has_session(self) -> bool:
        return self.session is not None


#: No session: what an act records where turns found none.
NO_SESSION = Caller(None, None, sole=False)


def _turns():
    from moxi import modules

    found = modules.load("turns", interface=TURNS_INTERFACE)
    return found.api if found.ok else None


def caller(pid: int | None = None, *, turns=None) -> Caller:
    """The session above the process `pid` (this one by default), and the agents gate's
    answer for it. `turns` stands in for turns' API. Never raises for turns: what it
    can't answer is no session, or `sole` false."""
    turns = _turns() if turns is None else turns
    if turns is None:
        return NO_SESSION
    try:
        session_obj = turns.find(pid=os.getpid() if pid is None else pid)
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
        except Exception:  # noqa: BLE001 - an unread list is not a complete one
            return Caller(harness, session, sole=False)
        return Caller(harness, session, sole=is_sole(agents))
    finally:
        session_obj.close()


def is_sole(agents) -> bool:
    """Whether only the main loop can have run a command, by turns' agents list
    `agents`: the list is complete and no entry but a shell is busy."""
    if not getattr(agents, "complete", False):
        return False
    return not any(one.busy and one.kind != SHELL for one in agents.entries)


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


def no_session_line(what: str) -> str:
    """What a verb says when its act found no session."""
    return (f"no session turns serves was found above this command, so the build will "
            f"show no session for this {what}")


__all__ = ["TURNS_INTERFACE", "SHELL", "Caller", "NO_SESSION", "caller", "is_sole",
           "new_act", "act_line", "ends_with_act", "no_session_line"]
