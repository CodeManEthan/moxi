"""The line one long-lived turns process owes its session's main agent once it holds old
Moxi code.

A launcher that wants an old session to finish, write its handoff and restart stamps the
line in the session's environment (`OLD_CODE_LINE_ENV`). turns only gives it: once this
process's held-code reading says `old`, the line is owed, and the endpoint hands it with
the next prompt answer or main-agent tool result it knows went out (`endpoint.py`). It is
given at most twice: a second time when the session is still old `SECOND_AFTER_S` after
the first, and never a third time. Old is final for a process, and the count is this
process's alone.

A session started from another session's own shell inherits that session's
environment, line included. `Line.read` drops it then: it walks the process tree up from
the session's harness, not from this process (a Claude or Pi endpoint always has its own
harness above it), and drops the line when the core's agent test (`moxi.terminal.agent`)
finds a harness there. A tree it can't read keeps the line.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping

log = logging.getLogger("moxi.turns.old_code")

#: The variable a launcher stamps with the line, per launch.
OLD_CODE_LINE_ENV = "MOXI_TURNS_OLD_CODE_LINE"
#: How long after the first line a session still old, and at work, is given it again.
SECOND_AFTER_S = 2 * 60 * 60
#: The most times one process gives the line.
MOST = 2


def harness_above(harness_pid: int, env: Mapping[str, str], view=None) -> str | None:
    """The agent harness above the session's own harness `harness_pid`, or None: none
    there, or a tree that can't be read. Never raises."""
    try:
        from moxi import terminal

        run = terminal.Run(harness_pid, "", "", None,
                           test_run_pid=env.get(terminal.TEST_RUN_PID_ENV))
        return terminal.agent(view=view, run=run)
    except Exception as exc:  # noqa: BLE001 -- an unread tree does not lose the line
        log.info("the process tree above pid %s could not be read: %s", harness_pid, exc)
        return None


def read_line(env: Mapping[str, str], harness_pid: int, view=None) -> str | None:
    """The line this process may owe: the stamp's value, unless it is unset or empty or
    the session runs inside another agent's session."""
    line = env.get(OLD_CODE_LINE_ENV)
    if not line:
        return None
    above = harness_above(harness_pid, env, view)
    if above is not None:
        log.info("%s inherited from a %s session above this one: never asked",
                 OLD_CODE_LINE_ENV, above)
        return None
    return line


class Line:
    """The line's state in one process. The endpoint calls it under its own lock."""

    def __init__(self, line: str | None, *, clock=time.time):
        self.line = line
        self._clock = clock
        #: Whether the held code has read `old` once; never unset.
        self.old = False
        #: Whether an answer holds the line and has not yet been counted or put back.
        self.lent = False
        #: The Unix times the line was counted as given.
        self.asked: list[float] = []
        #: Whether the floor map last handed to the harness named the line's row.
        self.floor = False

    @property
    def held(self) -> bool:
        """Whether this process holds a line for its session (`asks` in `code`)."""
        return self.line is not None

    def saw(self, reading: Mapping) -> None:
        """Keep that the held code is old once a reading says so."""
        if reading.get("state") == "old":
            self.old = True

    def owed(self) -> bool:
        """Whether the line is due now: held, old, not lent, given fewer than `MOST`
        times, and the second only `SECOND_AFTER_S` after the first."""
        if self.line is None or not self.old or self.lent or len(self.asked) >= MOST:
            return False
        return not self.asked or self._clock() - self.asked[0] >= SECOND_AFTER_S

    def take(self) -> str | None:
        """Lend the due line to one answer, not yet counted as given."""
        if not self.owed():
            return None
        self.lent = True
        return self.line

    def given(self) -> None:
        """Count the lent line as given: its answer went out."""
        if self.lent:
            self.lent = False
            self.asked.append(self._clock())

    def back(self) -> None:
        """Put a lost answer's line back, owed again."""
        self.lent = False


__all__ = ["MOST", "OLD_CODE_LINE_ENV", "SECOND_AFTER_S", "Line", "harness_above",
           "read_line"]
