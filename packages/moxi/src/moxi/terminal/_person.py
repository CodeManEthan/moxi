"""Whether a run is at a person's own terminal."""

from __future__ import annotations

import sys

from ._record import _stream_terminal


def person(stdin=None, stdout=None, view=None, run=None) -> bool:
    """True when terminals are on both standard streams, neither an agent harness nor
    anything Moxi started is above `run` (default: this process), and the process walk
    can place the run.

    `view` is the process view used by both tests. `stdin` and `stdout` default to this
    process's standard streams.
    """
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    if (not _stream_terminal(stdin, is_output=False)
            or not _stream_terminal(stdout, is_output=True)):
        return False

    from . import _view
    from ._walk import agent, walk

    view = _view.default_view() if view is None else view
    return agent(view, run) is None and walk(view, run) is None
