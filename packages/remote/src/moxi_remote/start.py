"""The start line: how a session started here runs a live check on a test machine.

turns asks `answer(event)` at each session start, resume, clear and compaction, while
`remote` is on its `start.order` (the row is in `moxi_remote.listeners`). machines' own
line names the machines and how to reach each; this one names the command that runs a
check on one of them and cleans up after it. It reads machines' record and nothing else.

With no test machine reached by ssh (role `test`) there is no line (None), and a record
that can't be read gives none either: machines' own line says so.
"""

from __future__ import annotations

from collections.abc import Mapping

#: The most test machines the line names; past that, it counts the rest.
MOST_NAMED = 8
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


def answer(event) -> str | None:
    """turns' `start` row: the start line, read in the session's environment."""
    return start_line(getattr(event, "env", None) or None)


__all__ = ["LINE", "MOST_NAMED", "answer", "start_line", "text"]
