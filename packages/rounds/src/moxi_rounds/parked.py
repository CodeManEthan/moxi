"""Parked: work that waits on purpose, because a ruling says so.

A park is a mark anyone may make, with the pointer to the ruling it follows or a reason
in words (`marking.set_hold`, `mark --park`): of one stage, in its round's log, or of a
project, in the project's log, where it covers every stage of every round of the project,
the ones opened or added later included. Either is taken off by the same mark the other
way (`mark --release`). A stage whose open build is at the level that never runs (its
level's `as_set`, `levels.recorded`) is parked by its level, whatever mark it has.

**Whose mark wins.** A stage's own mark, parked or released, always wins over its
project's, whichever came first. So a stage released by name stays unparked when its
project is parked again. A commission of a parked stage is its release by name.

**What it does.** It is shown, and refuses no command of a person's or a lead's. The
self-start (`starting`) starts no parked stage. It is neither the launcher's
held job nor a held member of a merge queue, and each keeps its own words.

`of(state, register, stage_id)` is the read: whether a stage is parked, by whose mark
or by its level, and under which pointer. It reads two folded logs, the round's and its
project's, and no file. `of_project(register)` says the same of a project, and
`listed(summary, project)` gives every parked stage of a round from the index, and
`is_project_parked(project)` whether its project is, with no log read. A stage whose build
finished (`finished`) waits for nothing: what lists parked stages leaves it out.

The module `on_hold` gives the same names, under the module's older name.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass

from . import builds, levels
from . import state as states

#: What parks a stage: its own mark, its project's, or its open build's level.
STAGE = "stage"
PROJECT = "project"
LEVEL = "level"
#: The `runs` of the level that parks a build.
NEVER = "never"
#: Before a stage's id, the id of the index row of a stage parked by its level.
_BY_LEVEL = "level:"

#: What a parked stage is called wherever it is shown.
WORDS = "parked"


@dataclass(frozen=True)
class Hold:
    """Why a stage is parked: what parks it (`whose`: `STAGE` or `PROJECT` for a mark,
    `LEVEL` for its build's level), the pointer the mark or level line carries
    (`record`), who made it (`by`) and when (`at`), the `reason` in words it gave, and
    for `LEVEL` the `level`'s name and the build's `kind`."""

    whose: str
    record: str | None
    by: str | None
    at: str | None
    reason: str | None = None
    level: str | None = None
    kind: str | None = None

    def data(self) -> dict:
        return asdict(self)


def of_project(register: states.State | None) -> Hold | None:
    """The park of the project whose log folds to `register`, or None while it is not
    parked."""
    return None if register is None else _standing(None, register.hold_marks.get(None))


def of(state: states.State, register: states.State | None, stage_id: str) -> Hold | None:
    """The park the stage `stage_id` is under, or None for a stage that is not parked:
    its own mark, or its project's while it has none of its own, and else its open
    build's level when that never runs. `state` is its round's log, folded, and
    `register` its project's. With `register` None, a project's log that can't be read,
    only the stage's own mark and its level are known."""
    own = state.hold_marks.get(stage_id)
    marked = _standing(own, None if register is None else register.hold_marks.get(None))
    return marked if marked is not None else by_level(state, stage_id)


def finished(state: states.State, stage_id: str) -> bool:
    """Whether the stage's current build is finished, its finish on record: such a stage
    waits for nothing, so the list, `show` and the build's level leave its park out. The
    index keeps it on the stage's row (`finished`), which `listed` reads."""
    build = builds.current(state, stage_id)
    return build is not None and build.ended == builds.FINISHED


def by_level(state: states.State, stage_id: str) -> Hold | None:
    """The park of the stage's open build by its level: its newest level line, while
    that level never runs as it was set; None otherwise."""
    line = levels.recorded(state, stage_id)
    if line is None or (line.get("as_set") or {}).get("runs") != NEVER:
        return None
    return Hold(LEVEL, line.get("record"), line.get("by"), line.get("at"),
                line.get("reason"), line.get("level"), line.get("kind"))


def _standing(own: states.HoldMark | None,
              project: states.HoldMark | None) -> Hold | None:
    mark, whose = (project, PROJECT) if own is None else (own, STAGE)
    if mark is None or mark.state != states.HELD:
        return None
    return Hold(whose, mark.record, mark.by, mark.at, mark.reason)


# -- from the index ----------------------------------------------------------------------

def items(state: states.State) -> Iterable[tuple[str, Mapping]]:
    """Each hold mark that stands in a log, released ones too, as `(id, body)` for the
    index: the stage's id, or an empty one for a project's own; and each stage parked by
    its open build's level (`by_level`), under its id after `level:`, as `Hold.data`."""
    for stage, mark in state.hold_marks.items():
        yield stage or "", asdict(mark)
    for stage in dict.fromkeys(one.stage for one in builds.builds(state)):
        hold = by_level(state, stage)
        if hold is not None:
            yield _BY_LEVEL + stage, hold.data()


def listed(summary, project) -> tuple[dict, ...]:
    """Every parked stage of the round whose index summary is `summary`, in the plan's
    order, each as `Hold.data` with its `stage`; `project` is the summary of its
    project's log. A stage whose build finished waits for nothing and is left out."""
    from . import index

    rows = summary.of(index.HOLD)
    marks = {item.id: states.HoldMark(**item.body) for item in rows
             if not item.id.startswith(_BY_LEVEL)}
    by_levels = {item.id[len(_BY_LEVEL):]: Hold(**item.body) for item in rows
                 if item.id.startswith(_BY_LEVEL)}
    held = _project_mark(project)
    found = []
    for item in summary.of(index.STAGE):
        hold = (None if item.body.get("finished")
                else _standing(marks.get(item.id), held) or by_levels.get(item.id))
        if hold is not None:
            found.append({"stage": item.id, **hold.data()})
    return tuple(found)


def is_project_parked(project) -> bool:
    """Whether the project whose log's index summary is `project` is parked, as
    `of_project` reads it of the log: also with no round, or no stage, for it to cover."""
    return _standing(None, _project_mark(project)) is not None


def _project_mark(project) -> states.HoldMark | None:
    from . import index

    return next((states.HoldMark(**item.body) for item in project.of(index.HOLD)
                 if not item.id), None)


# -- in words ----------------------------------------------------------------------------

def said(hold: Mapping) -> str:
    """Whose mark parks a stage (`own mark` for the stage's, `project's mark`), or the
    level that parks it, and its pointer or reason, as `next` says it; `hold` is what
    `Hold.data` gives."""
    if hold.get("whose") == LEVEL:
        head = ", ".join([f"level {hold.get('level')}",
                          *([f"kind {hold['kind']}"] if hold.get("kind") else [])])
    else:
        head = "own mark" if hold.get("whose") == STAGE else f"{hold['whose']}'s mark"
    why = (f"record {hold['record']}" if hold.get("record")
           else f"reason {hold['reason']}" if hold.get("reason") else None)
    return head if why is None else f"{head}, {why}"


def listed_said(held: Iterable[Mapping]) -> str:
    """The stages `listed` gives, as a round's line of the list says them: the ones one
    mark parks together, then whose mark it is."""
    together: dict[str, list[str]] = {}
    for one in held:
        together.setdefault(said(one), []).append(one["stage"])
    return "; ".join(f"{', '.join(ids)} ({mark})" for mark, ids in together.items())


__all__ = ["STAGE", "PROJECT", "LEVEL", "NEVER", "WORDS", "Hold", "of", "of_project",
           "finished", "by_level", "items", "is_project_parked", "listed", "said",
           "listed_said"]
