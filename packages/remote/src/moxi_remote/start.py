"""The start line: how a session started here runs a live check on a test machine.

turns asks `answer(event)` at each session start, resume, clear and compaction, while
`remote` is on its `start.order` (the row is in `moxi_remote.listeners`). machines' own
line names the machines and how to reach each; this one names the command that runs a
check on one of them and cleans up after it. It reads machines' record and nothing else.

With no test machine reached by ssh (role `test`) there is no line (None), and a record
that can't be read gives none either: machines' own line says so.

`preview(request)` answers turns' start count (the group `moxi.turns.start_previews`)
with the line `answer` would give for the same environment, as one `StartPart`, or None
where `answer` gives none. It reads machines' record and nothing else: it writes nothing,
starts no program, logs nothing and asks no machine whether it answers. It takes
`StartPart` from turns, loaded at the call through `moxi.modules` at interface
`TURNS_INTERFACE`, and gives None where that turns isn't there.
"""

from __future__ import annotations

from collections.abc import Mapping

#: The most test machines the line names; past that, it counts the rest.
MOST_NAMED = 8
#: The interface of turns that carries `StartPart`, which `preview` answers in.
TURNS_INTERFACE = 16
#: The preview's note, and what the agent misses without the line.
NOTE = "how to run a check on a test machine"
IF_OFF = "it won't know that moxi remote run does a check on a test machine"
LINE = ("For a live check on a test machine ({names}), use moxi remote run NAME -- "
        "<command> (or --line TEXT for one far-shell line). It ships this worktree's "
        "tracked and unignored files, runs the command in a work folder of its own on "
        "that machine, returns its output and exit code, and removes the folder however "
        "the run ends. Work on a test machine over plain ssh only when moxi remote run "
        "can't do the check.")


def text(machines) -> str | None:
    """The line for the record's `machines`; None when none is a test machine reached by
    ssh."""
    tests = [machine.name for machine in machines if machine.is_test and machine.by_ssh]
    if not tests:
        return None
    names = ", ".join(tests[:MOST_NAMED])
    if len(tests) > MOST_NAMED:
        names += f" and {len(tests) - MOST_NAMED} more"
    return LINE.format(names=names)


def start_line(env: Mapping[str, str] | None = None) -> str | None:
    """The start line for the record in `env`'s config root (this process's when None)."""
    from moxi import config
    from moxi_machines import api

    try:
        return text(api.machines(env))
    except config.ConfigError:
        return None


def _session_env(env: Mapping[str, str] | None) -> Mapping[str, str] | None:
    """The environment a session's record is read in: `env`, or this process's (None)
    where it is missing or empty."""
    return env or None


def answer(event) -> str | None:
    """turns' `start` row: the start line, read in the session's environment."""
    return start_line(_session_env(getattr(event, "env", None)))


def preview(request) -> list | None:
    """turns' start preview: the line `answer` gives for `request.env`, as one
    `StartPart`, or None for no line or no turns at `TURNS_INTERFACE`. Reads machines'
    record and changes nothing."""
    from moxi import modules

    turns = modules.load("turns", interface=TURNS_INTERFACE)
    if not turns.ok:
        return None
    line = start_line(_session_env(request.env))
    if line is None:
        return None
    return [turns.api.StartPart(kind="text", text=line, note=NOTE, if_off=IF_OFF)]


__all__ = ["IF_OFF", "LINE", "MOST_NAMED", "NOTE", "TURNS_INTERFACE", "answer", "preview",
           "start_line", "text"]
