"""Tracker's start line: one line for a launch switched on for the tracker, and nothing for
every other session.

The line says where to read the person's place and whether they are asleep or driving,
and never holds a place or a state itself, which would grow old in a session's start
text. Who gets it is decided from the session's environment alone (`access.switched_on`):
the launcher's tracker stamp on, in a run that is no job of the launcher's queue. A session
without the stamp, a queued job that inherited one, and an agent opened by hand get
nothing.

`preview` is the tracker's entry in turns' start count (`moxi.turns.start_previews`): the
line `answer` would give for the launch's environment, so the count before a launch is
the start's.
"""

from __future__ import annotations

from collections.abc import Mapping

#: The turns interface that holds the start count's part type.
TURNS_INTERFACE = 16
#: What the agent misses without the line, as the preview says it.
IF_OFF = "it won't know to read where you are, or whether you are asleep or driving"
LINE = ("`moxi tracker now` says where the person is and whether they are asleep or "
        "driving, each with its age: read it rather than assume.")


def start_line(env: Mapping[str, str]) -> str | None:
    """The start line for a session of `env`, or None when that session gets none."""
    from .access import switched_on

    return LINE if switched_on(env) else None


def answer(event) -> str | None:
    """turns' `start` row: the line for the session's environment."""
    return start_line(getattr(event, "env", None) or {})


def preview(request) -> list | None:
    """turns' start preview: the line `answer` gives for `request.env`, as one
    `StartPart`, or None for no line or no turns at `TURNS_INTERFACE`. Changes nothing."""
    from moxi import modules

    line = start_line(getattr(request, "env", None) or {})
    if line is None:
        return None
    turns = modules.load("turns", interface=TURNS_INTERFACE)
    if not turns.ok:
        return None
    return [turns.api.StartPart(kind="text", text=line, note="where to read your place",
                                if_off=IF_OFF)]


__all__ = ["IF_OFF", "LINE", "TURNS_INTERFACE", "answer", "preview", "start_line"]
