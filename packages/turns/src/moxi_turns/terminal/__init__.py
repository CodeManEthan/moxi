"""The terminal host: an agent tool in the person's own terminal, and a way for another
agent's message into the conversation it shows (`host`). Each tool it knows has a
module of its own beside it, which holds everything that is that tool's (`grok`).

`rows()` is the doctor's: a leader a terminal host left behind when it was killed.
"""

from __future__ import annotations

from collections.abc import Iterator


def rows() -> Iterator:
    """One row for each leader a gone terminal host left on its socket, with its pid and
    what ends it. Ends nothing; with none left there is no row."""
    from moxi import doctor as moxi_doctor

    from ..doctor import MODULE
    from .host import PROG, left_behind

    for left in left_behind():
        yield moxi_doctor.Row(
            MODULE, "terminal-leader", "warn",
            f"a {left.record.harness} leader (pid {left.leader_pid}) on {left.socket} was "
            f"left by a terminal host that is gone (pid {left.record.pid})",
            problem="An agent's process is still running after its terminal host ended",
            fix_words=f"The next start of a terminal host ({PROG}), in any folder, ends it")


__all__ = ["rows"]
