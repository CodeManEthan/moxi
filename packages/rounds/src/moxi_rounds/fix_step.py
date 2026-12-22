"""The `fix` step of a stage: the fixer's pass over the findings a checker's report of
the build sent to a fixer.

The checker tags each open finding of a build report with where it `goes`
(`report_block.GOES`): `fix`, `design`, `question` or `later`. A finding tagged `fix`
goes to a fixer with nobody deciding it again, and the fixer gets one brief holding every
finding sent to it, in the report's order. Where the report also holds a finding that
goes to a design change or a question, or one that says nowhere it goes (a report
recorded before the tag was asked for, `report_block.LEAD`), the fix waits until the
whole report is settled, so that one brief holds all the fixer gets.

**What the step reads** is the stage's newest build verdict (`drift.newest_verdict`: a
report of the build itself, not of another step), at the tip the caller read. `read`
gives that verdict, whether it owes a fix now, and the open findings it lists by where
they go, each as the newest report that lists it leaves it (`findings.of_build`). A
fix is owed while the verdict is `fold-first` and the tip is still the head it read:
once a commit moves the tip, or a `publishable` verdict is recorded, nothing is owed.
`steps` makes the step's state of this, and `verify-build` waits on it.

**The command** that writes the fixer's brief (`brief_line`) names the recorded report
as a path that works from any folder, quoted for the shell it is shown in.

Nothing here reads a file, the config or git.
"""

from __future__ import annotations

import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from . import builds, drift, findings, flows, places, report_block
from . import state as states

#: The step's name.
FIX = flows.FIX


@dataclass(frozen=True)
class Reading:
    """What the `fix` step reads of a build: its newest build `verdict` (None with
    none), whether a fix of it is `owed` now, and the open findings it lists by where
    they go: `fixes` (`fix`), `later` (`later`) and `others` (`design`, `question`, or
    the lead's where untagged), each in the report's order; `opened` holds them all."""

    verdict: states.Verdict | None
    owed: bool = False
    opened: tuple[findings.Finding, ...] = ()
    fixes: tuple[findings.Finding, ...] = ()
    later: tuple[findings.Finding, ...] = ()
    others: tuple[findings.Finding, ...] = ()


def in_flow(steps) -> bool:
    """Whether a flow whose entries are `steps` has the built-in `fix` step: it has
    `verify-build`, or lists `fix`, and no step of the user's own is called `fix`."""
    entry = flows.entry_of(steps, FIX)
    return entry is not None and not flows.is_user_step(entry)


def read(state: states.State, build: builds.Build, head: str | None) -> Reading:
    """What the `fix` step reads of `build` at the tip `head`: its newest build verdict,
    and while that is `fold-first` at `head`, the open findings it lists by where they
    go."""
    verdict = drift.newest_verdict(state, build)
    if (verdict is None or verdict.verdict != report_block.FOLD_FIRST
            or head is None or head != verdict.head):
        return Reading(verdict)
    listed = [one.get("id") for one in verdict.findings]
    held = {one.id: one for one in findings.of_build(state, build) if one.open}
    opened = [held[id_] for id_ in listed if id_ in held]
    return Reading(
        verdict, owed=True, opened=tuple(opened),
        fixes=tuple(one for one in opened if one.goes == report_block.FIX),
        later=tuple(one for one in opened if one.goes == report_block.LATER),
        others=tuple(one for one in opened
                     if one.goes not in (report_block.FIX, report_block.LATER)))


def goes_line(listed) -> str:
    """Findings with where each goes, in words: each id, then the word in brackets,
    one after another with commas."""
    return ", ".join(f"{one.id} ({one.goes})" for one in listed)


def report_path(verdict: states.Verdict, round_dir: Path) -> str:
    """The report a verdict recorded, as a path that works from any folder: the log
    holds it from the round's folder or with `~`."""
    expanded = places.expand_home(str(verdict.report))
    path = Path(expanded)
    return str(path if path.is_absolute() else Path(round_dir) / path)


#: The characters a word may hold and be shown bare.
_BARE = re.compile(r"[A-Za-z0-9_@%+=:,./\\-]+\Z")


def quoted(word: str, *, shell: str | None = None) -> str:
    """`word` as one argument of a command shown in the shell of the platform (`shell`,
    as `sys.platform` names it): bare where nothing in it needs quoting; else in POSIX
    single quotes, or in PowerShell's, on Windows, where an apostrophe is doubled."""
    which = sys.platform if shell is None else shell
    if which == "win32":
        return word if _BARE.match(word) else "'" + word.replace("'", "''") + "'"
    return shlex.quote(word)


def brief_line(name: str, stage: str, report: str, *, shell: str | None = None) -> str:
    """The command that writes the fixer's brief of the stage from the report
    `report`: the findings it sends to a fixer, in its order."""
    return (f"moxi rounds brief {name} {stage} --role {FIX} --report "
            f"{quoted(report, shell=shell)} --goes {report_block.FIX}")


__all__ = ["FIX", "Reading", "brief_line", "goes_line", "in_flow", "quoted", "read",
           "report_path"]
