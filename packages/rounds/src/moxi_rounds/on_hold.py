"""On hold: work that waits on purpose, because a ruling says so.

A hold is a mark anyone may make, with the pointer to the ruling it follows
(`marking.set_hold`): of one stage, in its round's log, or of a project, in the
project's log, where it covers every stage of every round of the project, the ones
opened or added later included. Either is taken off by the same mark the other way.

**Whose mark wins.** A stage's own mark, held or released, always wins over its
project's, whichever came first. So a stage released by name stays off hold when its
project is held again. A commission of a stage on hold is its release by name.

**What it does.** It is shown, and refuses no command of a person's or a lead's. The
self-start (`starting`) starts no stage on hold. It is neither the launcher's
held job nor a held member of a merge queue, and each keeps its own words.

`of(state, register, stage_id)` is the read: whether a stage is on hold, by whose mark
and under which pointer. It reads two folded logs, the round's and its project's, and no
file. `of_project(register)` says the same of a project.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from . import state as states

#: Whose mark holds a stage: its own, or its project's.
STAGE = "stage"
PROJECT = "project"

#: What a stage on hold is called wherever it is shown.
WORDS = "on hold"


@dataclass(frozen=True)
class Hold:
    """Why a stage is on hold: `whose` mark holds it, `STAGE` or `PROJECT`, the pointer
    the mark carries (`record`), and who made it (`by`) and when (`at`)."""

    whose: str
    record: str | None
    by: str | None
    at: str | None

    def data(self) -> dict:
        return asdict(self)


def of_project(register: states.State | None) -> Hold | None:
    """The hold of the project whose log folds to `register`, or None while it is not
    held."""
    return None if register is None else _standing(None, register.hold_marks.get(None))


def of(state: states.State, register: states.State | None, stage_id: str) -> Hold | None:
    """The hold the stage `stage_id` is under, or None for a stage that is not on hold.
    `state` is its round's log, folded, and `register` its project's. With `register`
    None, a project's log that can't be read, only the stage's own mark is known."""
    own = state.hold_marks.get(stage_id)
    return _standing(own, None if register is None else register.hold_marks.get(None))


def _standing(own: states.HoldMark | None,
              project: states.HoldMark | None) -> Hold | None:
    mark, whose = (project, PROJECT) if own is None else (own, STAGE)
    if mark is None or mark.state != states.HELD:
        return None
    return Hold(whose, mark.record, mark.by, mark.at)


# -- in words ----------------------------------------------------------------------------

def said(hold: Mapping) -> str:
    """Whose mark a hold is, and its pointer, as `next` says it; `hold` is what
    `Hold.data` gives."""
    return f"{hold['whose']}'s mark, record {hold['record']}"


__all__ = ["STAGE", "PROJECT", "WORDS", "Hold", "of", "of_project", "said"]
