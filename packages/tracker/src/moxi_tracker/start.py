"""Tracker's start line: one line for a launch switched on for the tracker, and nothing for
every other session.

The line says where to read the person's place and whether they are asleep or driving,
and never holds a place or a state itself, which would grow old in a session's start
text. Who gets it is decided from the session's environment alone (`access.switched_on`):
the launcher's tracker stamp on, in a run that is no job of the launcher's queue. A session
without the stamp, a queued job that inherited one, and an agent opened by hand get
nothing.
"""

from __future__ import annotations

from collections.abc import Mapping

LINE = ("`moxi tracker now` says where the person is and whether they are asleep or "
        "driving, each with its age: read it rather than assume.")


def start_line(env: Mapping[str, str]) -> str | None:
    """The start line for a session of `env`, or None when that session gets none."""
    from .access import switched_on

    return LINE if switched_on(env) else None


def answer(event) -> str | None:
    """turns' `start` row: the line for the session's environment."""
    return start_line(getattr(event, "env", None) or {})


__all__ = ["LINE", "answer", "start_line"]
