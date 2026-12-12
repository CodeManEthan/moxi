"""Whether a run is at a person's own terminal."""

from __future__ import annotations

import sys

from ._record import keyboard


def person(stdin=None, stdout=None, view=None, run=None) -> bool:
    """True when terminals are on both standard streams and neither an agent harness
    nor anything Moxi started is above `run` (default: this process).

    `view` is the process view used by both tests. `stdin` and `stdout` default to this
    process's standard streams.
    """
    stdout = sys.stdout if stdout is None else stdout
    if not keyboard(stdin) or not keyboard(stdout):
        return False

    from ._walk import agent, walk

    return agent(view, run) is None and walk(view, run) is None
