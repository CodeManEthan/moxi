"""The board: what the rounds page draws, derived from what rounds already says.

The page decides nothing about a step. This module hands it every step's state as a
cell, the short word under its marker and who owes it, each round's lines and group,
the "where it is" phrase, the strip of builds last acted on, and each marker's
record. It reads nothing itself but a question's passage (`passage`): a round's part
(`Part`) is made from what the caller read, the round's show and `seen`, and the
rest is derived from it.

**A part** (`part`) holds one round's show, `seen`, its steps as `steps.of` read them
once and its groups as `next_step.groups` makes them from those steps, without any
step's lines. A record fills one step's lines when it is asked for (`record`).

**Columns** (`columns`): the round's own steps (`design`, `verify-design`, `docket`),
each stage's steps (`commission`, `build`, `check`, any steps of the user's own in
the order the flows list them, `verify-build`, `finish`), then `ratify`, `retro` and
`close`. `close` is not a step: its cell says what holds the round's close.

**Cells** take the first state of `STATES` that fits:

- `yours`: the docket with open questions; `ratify`
  with decisions not ruled that are put to the operator; `close` with open jobs or
  switches for the operator. `count` says how many.
- `none`: the step is skipped, or it is the docket of a round that never had a
  question.
- `done`: the step is done. A finish's word is `landed`, or `still off` while a switch
  of its stage is open; its record lists the open ids.
- `failed`: not settled, and the design's newest verdict for its current version sent
  it back; the check's newest run at the build's tip failed, or CI's newest read
  there is red; every place the project names for its checks that fits the build is used up
  at the tip (word `used up`); the build's newest verdict sent it back; a command step's
  newest run at the tip failed.
- `owed`: the step is ready; `close` while a due switch step the lead owes is open
  (word `switch`), else while a rejected decision's fix is owed (word `fix`).
- `waiting`: the step is waiting.
- `child`: the step is not built and its stage stands for a child round.
- `todo`: the rest, `close` with nothing above among them.

Each cell carries its step's times (`timing`): `from_at`, when it last became due, and
`done_at`, when it last became settled; the close's has neither.

A cell is None where `steps.of` gives no step: a column the round's flow lacks, and
the check of a stage whose repo declares none.

**Who** does a step is `BY`'s for the docket, ratify, commission and check, and for
every other step the `by` of its entry in the round's recorded flow.

**Lines.** The round line holds the round's own cells, its lead stage's stage cells
and the end cells; then a line for each other stage with an open build; then the
other stages, folded. Each line carries its stage's current build's workers and
where that build was started (`staffed`), and each round where its newest build was;
the records of the workers end as every round's logs read together say (`workers`).
Each line carries its stage's open build's `building`, when its builder started and when
it was handed over, each null where no record shows it, read once a round
(`usual_time.building`); `building` is null on a line with no stage, no build or a
build that ended.
Each line carries its stage's facts too (`stage_facts`): its repo, child round, `after`,
`needs` each as that round's log reads it, and its commission's waits, each with its
`kind` and `subject` as `steps` gives them. Each round carries when it opened and its
frozen versions.
**Groups**, first that fits: `yours`, `stuck` (a failed cell; a
stage whose first step not settled is `finish` and waiting; a design changed since
its version was frozen while it still holds a commission to come), `wrapping` (`retro` ready, or every stage of the plan
finished), `moving`.

**The strip** (`strip`): a build's act is the newest event of its round's log that
names its stage, from its commission on, apart from what its finish left behind
(`finish.kept`), which is part of the landing before it. Its `on` is the stage's first
unsettled step and that step's state, or a done `landed` or `dropped` terminal step; the
strip is the ten newest acts.

**A round's card** (`card`) counts what the finishes of its builds left behind
(`finish_actions.kept_of`): worktrees, scratch folders, branches and checkouts of a
target that a merge added, under `kept`.
"""

from __future__ import annotations

import calendar
import functools
import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import (answering, build_place, builds, checking, ci, closing, cloud_check, corrections,
               decisions, drift, findings, finish_actions, flows, holds, leads, log, needs, next_step, pointers,
               questions, report_block, showing, skips, stages, step_workers, steps, switches,
               timing, versions, waits, workers)
from . import build_times, stretches, usual_time
from . import on_hold as held_marks
from . import settings as own
from . import state as states

# -- the columns -------------------------------------------------------------------------

ROUND_PART, STAGE_PART, END_PART = "round", "stage", "end"
CLOSE = "close"
ROUND_STEPS = (steps.DESIGN, steps.VERIFIES, steps.QUESTIONS)
_STAGE_HEAD = (steps.COMMISSION, steps.BUILD, steps.CHECK, steps.RENDER)
_STAGE_TAIL = (steps.VERIFY_BUILD, steps.FINISH)
END_STEPS = (steps.RATIFY, steps.RETRO, CLOSE)
_LABELS = {steps.VERIFIES: "verify", steps.VERIFY_BUILD: "verify"}

# -- the cell states ---------------------------------------------------------------------

YOURS, NONE, DONE, FAILED = "yours", "none", "done", "failed"
OWED, WAITING, CHILD, TODO = "owed", "waiting", "child", "todo"
#: The eight states of a cell, in the order a cell takes the first that fits.
STATES = (YOURS, NONE, DONE, FAILED, OWED, WAITING, CHILD, TODO)
_SETTLED = (DONE, NONE)

# -- who does a step ---------------------------------------------------------------------

OPERATOR, LEAD, BUILDER = next_step.OPERATOR, "lead", "builder"
#: Who does the steps whose flow entry may say no one: the docket and the ratifying
#: are the operator's, a commission the lead's and a check the builder's.
BY = {steps.QUESTIONS: OPERATOR, steps.RATIFY: OPERATOR, steps.COMMISSION: LEAD,
      steps.CHECK: BUILDER}

# -- the groups --------------------------------------------------------------------------

STUCK, WRAPPING, MOVING = "stuck", "wrapping", "moving"
#: The groups, in the order a round takes the first that fits and the board shows them.
GROUPS = (YOURS, STUCK, WRAPPING, MOVING)

#: The phrase's weights: the operator's items, what went wrong, what waits, what moves.
BAD, WAITS, MOVES, QUIET = "bad", "waits", "moves", "quiet"

#: A failed check's word where no place is left to run it.
USED_UP = "used up"

#: How many acts the strip holds.
STRIP_SIZE = 10

#: How many stages besides the lead one and the ones building unfold as one `+N`.
FOLD_MORE = 4

#: The line kinds.
ROUND_LINE, BUILD_LINE, STAGE_LINE = "round", "build", "stage"
FOLD_MORE_WORD, FOLD_LANDED, FOLD_NOT_STARTED = "more", "landed", "not-started"


def columns(flows_of: Iterable[Sequence[Mapping]]) -> list[dict]:
    """The board's columns, the same for every round: `flows_of` holds each open
    round's recorded flow steps. A step of the user's own gets a column only when one
    of those flows has it, before `verify-build`, in the order the flows list them."""
    own: list[str] = []
    for entries in flows_of:
        for entry in entries:
            name = str(entry.get("step"))
            if flows.is_user_step(entry) and name not in own:
                own.append(name)
    found = [{"id": one, "label": _LABELS.get(one, one), "part": ROUND_PART}
             for one in ROUND_STEPS]
    found += [{"id": one, "label": _LABELS.get(one, one), "part": STAGE_PART}
              for one in (*_STAGE_HEAD, *own, *_STAGE_TAIL)]
    found += [{"id": one, "label": one, "part": END_PART} for one in END_STEPS]
    return found


# -- a round's part ----------------------------------------------------------------------

@dataclass(frozen=True)
class Part:
    """One round as the board reads it: the show (`found`), what was read of its open
    builds (`seen`), its steps read once (`every`) and its groups made from them
    without any step's lines (`groups`)."""

    found: showing.Shown
    seen: Mapping
    every: tuple[steps.Step, ...]
    groups: tuple[dict, ...]
    models: Mapping = field(default_factory=dict)

    @property
    def state(self) -> states.State:
        return self.found.state

    @property
    def name(self) -> str:
        return self.found.name

    @functools.cached_property
    def times(self) -> dict[tuple[str, str | None], timing.Times]:
        """Each step's times, by `(step, stage)`, read once (`timing.of`)."""
        return timing.of(self.state, self.every, self.seen,
                         on_closed=self.found.on_closed)

    @functools.cached_property
    def histories(self) -> dict[int, stretches.BuildHistory]:
        """Each build's records, by the line of its commission, read once
        (`stretches.by_build`)."""
        return stretches.by_build(self.state.history)

    @functools.cached_property
    def newest_times(self) -> dict[str, tuple[int, stretches.Stretches]]:
        """Each stage's newest build's stretches, read once (`build_times.newest`)."""
        return build_times.newest(self, self.histories)

    def step(self, column: str, stage: str | None) -> steps.Step | None:
        """The step of the column for the stage; None where the round has none."""
        return next((one for one in self.every
                     if one.step == column and one.stage == stage), None)

    def at(self) -> steps.Step | None:
        """The step the round is at: the first not settled, for an open round."""
        if self.state.status != states.OPEN:
            return None
        return next((one for one in self.every if not one.settled), None)

    @property
    def lead(self) -> dict | None:
        """The round's lead, `{"name", "from"}` as `leads.of` gives it (its own, else
        its project's), or None."""
        return leads.of(self.state, self.found.project_lead)


def step_of(part_: Part) -> dict | None:
    """The step the round is at as data, `{"step", "stage", "state"}`, as `next` reads
    it, with git and the design read; None for a round at no step and one that ended.
    On a round whose `design.md` changed since its version was frozen, `moxi rounds
    list` keeps the step its log alone gives, and this one says the commission waits."""
    at = part_.at()
    return None if at is None else {"step": at.step, "stage": at.stage, "state": at.state}


def part(found: showing.Shown, seen: Mapping, *, models: Mapping | None = None) -> Part:
    """The part of the round `found`, readable, with `seen` as `checking.seen_of`
    read it: its steps, read once, and its groups made from them without any step's
    lines. Reads nothing."""
    every = steps.of(found.state, name=found.name, on_closed=found.on_closed,
                     register=found.register, seen=seen)
    models = dict(models or {})
    made = next_step.groups(found, every, models, seen, fill=False)
    return Part(found, seen, every, tuple(made), models)


# -- the operator's items ----------------------------------------------------------------

@dataclass(frozen=True)
class Items:
    """What of the operator's a round holds, as what waits on the operator gives it:
    open `questions`, `decisions` not ruled that are put to the operator, open `jobs`,
    and the `switches` that are the operator's (waiting on an on or off, a due step
    only the operator does, or a mark), each a tuple of ids. `switch_marks` is the
    subset whose answered-off install question only needs its mark."""

    questions: tuple[str, ...] = ()
    decisions: tuple[str, ...] = ()
    jobs: tuple[str, ...] = ()
    switches: tuple[str, ...] = ()
    switch_marks: tuple[str, ...] = ()

    @property
    def count(self) -> int:
        return (len(self.questions) + len(self.decisions) + len(self.jobs)
                + len(self.switches))


def items_of(waiting: Mapping, name: str) -> Items:
    """The round `name`'s items in `waiting`, the board's value of what waits on the
    operator. A decision row that says why it is not put to the operator (`not_put`)
    is not the operator's, so it is left out."""
    return Items(
        questions=tuple(one["id"] for one in waiting.get("questions", ())
                        if one.get("holder") == name),
        decisions=tuple(one["id"] for one in waiting.get("decisions", ())
                        if one.get("holder") == name and one.get("not_put") is None),
        jobs=tuple(one["id"] for one in waiting.get("waits", ())
                   if one.get("round") == name and waits.is_job(one["id"])),
        switches=tuple(one["id"] for one in waiting.get("switches", ())
                       if one.get(ROUND_PART) == name),
        switch_marks=tuple(one["id"] for one in waiting.get("switches", ())
                           if one.get(ROUND_PART) == name and one.get("asks") == "mark"))


def still_off(state: states.State, stage: str) -> tuple[str, ...]:
    """The ids of the open switches of `stage`: while any is, its finish reads `still
    off`."""
    return tuple(one.id for one in switches.open_of(state) if one.stage == stage)


def switch_steps_owed(state: states.State, items: Items) -> tuple[str, ...]:
    """The ids of the due switch steps that are open and not the operator's (`items`),
    the lead's."""
    return tuple(one.id for one in switches.steps_of(state)
                 if one.id not in items.switches)


def _lead_owes_only_marks(state: states.State, items: Items) -> bool:
    with switches.one_show_per_module():
        owed = [switches.obligation(one) for one in switches.steps_of(state)
                if one.id not in items.switches]
    return bool(owed) and all(one is not None and one.what == switches.MARK_OWED
                              for one in owed)


def _switches_by(part_: Part, items: Items) -> str:
    """Who the close cell names for its non-operator switch steps."""
    owed = [switches.obligation(one) for one in switches.steps_of(part_.state)
            if one.id not in items.switches]
    if owed and all(one is not None and one.by == switches.DIRECTOR for one in owed):
        settings = own.load() if part_.found.settings is None else part_.found.settings
        director = own.build_setting(settings, part_.found.project, "director")
        return director or (part_.lead or {}).get("name") or switches.DIRECTOR
    return LEAD


def fixes_owed(state: states.State) -> tuple[waits.Wait, ...]:
    """The fixes a rejected decision owes that are not marked done, the lead's."""
    return tuple(one for one in waits.open_of(state) if not waits.is_job(one.key))


# -- the cells ---------------------------------------------------------------------------

def _build(part_: Part, stage: str | None) -> builds.Build | None:
    if stage is None:
        return None
    one = builds.current(part_.state, stage)
    return None if one is None or one.ended is not None else one


def _head(part_: Part, stage: str | None) -> str | None:
    seen = (part_.seen or {}).get(stage) if stage is not None else None
    if seen is None or seen.problem is not None:
        return None
    return seen.head


def known_workers(parts: Iterable[Part]) -> workers.Workers:
    """The workers of every build of `parts`, each record ended as their logs read
    together say."""
    return workers.read({one.name: one.state.history for one in parts})


def staffed(part_: Part, stage: str | None,
            known: workers.Workers | None = None) -> tuple[list[dict], dict | None]:
    """The workers of the stage's current build, newest first, and where that build was
    started; none for a stage with no build. `known` holds the workers as every round's
    logs read them (`known_workers`); without it they are read from this round's log
    alone."""
    one = None if stage is None else builds.current(part_.state, stage)
    if one is None:
        return [], None
    known = known_workers([part_]) if known is None else known
    build = workers.build_id(part_.state, one)
    return known.of(part_.name, build), known.started_in(part_.name, build)


def _places_left(part_: Part, stage: str):
    """What the check of the stage has left of its project's places at the tip, once one of
    them cut it there (`check_places.PlacesLeft`); else None."""
    seen = (part_.seen or {}).get(stage)
    return None if seen is None else seen.places_left


def _run_failed(part_: Part, stage: str, step: str) -> bool:
    build, head = _build(part_, stage), _head(part_, stage)
    if build is None or head is None:
        return False
    run = showing.check_run(part_.state, build, step)
    return run is not None and run["commit"] == head and run["exit_code"] != 0


def _ci_at_head(part_: Part, stage: str) -> str | None:
    """CI's newest reading of the stage's build, where it was read at its head."""
    head = _head(part_, stage)
    if _build(part_, stage) is None or head is None:
        return None
    newest = ci.newest(part_.state, stage)
    if newest is None or newest.get("commit") != head:
        return None
    return newest.get("reading")


def _build_sent_back(part_: Part, stage: str) -> bool:
    build = _build(part_, stage)
    newest = None if build is None else drift.newest_verdict(part_.state, build)
    return newest is not None and newest.verdict == report_block.FOLD_FIRST


def _design_sent_back(state: states.State) -> bool:
    version = versions.current(state)
    read = () if version is None else versions.design_verdicts(state, version.n)
    return bool(read) and read[-1].verdict == report_block.FOLD_FIRST


def _drift_owed(part_: Part, stage: str) -> bool:
    seen = (part_.seen or {}).get(stage)
    moved = None if seen is None else seen.drift
    return bool(getattr(moved, "owed", False))


def _failed(part_: Part, step: steps.Step) -> str | None:
    """The word of a step that failed, or None."""
    if step.step == steps.VERIFIES and _design_sent_back(part_.state):
        return "back"
    if step.stage is None:
        return None
    if step.step == steps.CHECK:
        left = _places_left(part_, step.stage)
        if left is not None:
            return USED_UP if left.is_used_up else None
        if _run_failed(part_, step.stage, checking.CHECK):
            return "failed"
        if _ci_at_head(part_, step.stage) == ci.RED:
            return "red"
    if step.step == steps.VERIFY_BUILD and _build_sent_back(part_, step.stage):
        return "back"
    entry = step.entry
    if (entry is not None and flows.is_user_step(entry)
            and entry.get("does") == flows.COMMAND
            and _run_failed(part_, step.stage, step.step)):
        return "failed"
    return None


def _done_word(part_: Part, step: steps.Step) -> str | None:
    if step.step == steps.DESIGN:
        version = versions.current(part_.state)
        return None if version is None else f"v{version.n}"
    if step.step in (steps.VERIFIES, steps.VERIFY_BUILD):
        return "pub"
    if step.step == steps.CHECK and step.stage is not None:
        build = builds.current(part_.state, step.stage)
        newest = None if build is None else ci.newest(part_.state, step.stage)
        return "green" if newest is not None and newest.get("reading") == ci.GREEN else None
    if step.step == steps.FINISH:
        if step.stage is not None and still_off(part_.state, step.stage):
            return "still off"
        return "landed"
    return None


def _owed_word(part_: Part, step: steps.Step) -> str | None:
    if step.step == steps.BUILD:
        return "building"
    if step.step == steps.CHECK:
        return "pending" if _ci_at_head(part_, step.stage) == ci.PENDING else "owed"
    if step.step == steps.VERIFY_BUILD:
        return "drift" if _drift_owed(part_, step.stage) else "owed"
    if step.step == steps.COMMISSION:
        return "ready"
    if step.step == steps.RETRO:
        return "owed"
    return None


def by_of(step: steps.Step) -> str | None:
    """Who does `step`: `BY`'s, else its entry's in the round's recorded flow."""
    return BY.get(step.step) or (step.entry or {}).get("by")


def _who(part_: Part, step: steps.Step) -> str | None:
    """The name rounds knows for who does the step: the builder of the stage's build,
    from its commission or latest `step.worker` mark (None when queued)."""
    build = _build(part_, step.stage)
    if build is None or step.step in BY:
        return None
    return step_workers.build_worker(part_.state, build).builder


def _cell(state_word: str, *, word=None, count=None, step=None, by=None, who=None,
          times: timing.Times = timing.NO_TIMES) -> dict:
    return {"state": state_word, "word": word, "count": count,
            "settled": state_word in _SETTLED, "here": False,
            "step_state": None if step is None else step.state, "by": by, "who": who,
            **times.data()}


def cell(part_: Part, step: steps.Step, items: Items) -> dict:
    """The cell of `step`: the first of `STATES` that fits it."""
    by, who = by_of(step), _who(part_, step)
    made = {"step": step, "by": by, "who": who,
            "times": part_.times.get((step.step, step.stage), timing.NO_TIMES)}
    if step.step == steps.QUESTIONS and step.stage is None:
        count = len(items.questions)
        if count:
            return _cell(YOURS, count=count, **made)
    if step.step == steps.RATIFY and items.decisions:
        return _cell(YOURS, count=len(items.decisions), **made)
    if step.state == steps.SKIPPED:
        return _cell(NONE, word="skipped", **made)
    if step.step == steps.QUESTIONS and not part_.state.questions:
        return _cell(NONE, **made)
    if step.state == steps.DONE:
        return _cell(DONE, word=_done_word(part_, step), **made)
    failed = _failed(part_, step)
    if failed is not None:
        return _cell(FAILED, word=failed, **made)
    if step.state == steps.READY:
        return _cell(OWED, word=_owed_word(part_, step), **made)
    if step.state == steps.WAITING:
        held = (step.step in steps.HELD and step.stage is not None
                and holds.on_stage(part_.state, step.stage,
                                   on_closed=part_.found.on_closed))
        return _cell(WAITING, word="held" if held else "waits", **made)
    planned = None if step.stage is None else stages.find(part_.state, step.stage)
    if step.state == steps.NOT_BUILT and planned is not None and planned.round is not None:
        return _cell(CHILD, word="child", **made)
    return _cell(TODO, word="not built" if step.state == steps.NOT_BUILT else None, **made)


def close_cell(part_: Part, items: Items) -> dict:
    """The close's cell: what holds the round's close."""
    if items.jobs or items.switches:
        marks_only = (not items.jobs and len(items.switch_marks) == len(items.switches))
        return _cell(YOURS, word="mark" if marks_only else None,
                     count=len(items.jobs) + len(items.switches), by=OPERATOR)
    if switch_steps_owed(part_.state, items):
        return _cell(OWED, word="mark" if _lead_owes_only_marks(part_.state, items)
                     else "switch", by=_switches_by(part_, items))
    if fixes_owed(part_.state):
        return _cell(OWED, word="fix", by=LEAD)
    return _cell(TODO)


def cells(part_: Part, items: Items) -> dict[tuple[str, str | None], dict]:
    """Every cell of the round, by `(column, stage)`: one for each step `steps.of`
    gives, and the close's under `(close, None)`."""
    found = {(one.step, one.stage): cell(part_, one, items) for one in part_.every}
    found[(CLOSE, None)] = close_cell(part_, items)
    return found


# -- the lines ---------------------------------------------------------------------------

def _first_unsettled(part_: Part, stage: str) -> steps.Step | None:
    return next((one for one in part_.every if one.stage == stage and not one.settled),
                None)


def lead_stage(part_: Part) -> str | None:
    """The stage the round line carries, the first that fits: the stage of the round's
    step; the first with an open build; the only one; the first with no build and no
    child round, while the round has no build at all; the last. None with no plan."""
    plan = stages.in_plan(part_.state)
    if not plan:
        return None
    at = part_.at()
    if at is not None and at.stage is not None:
        return at.stage
    building = [one.id for one in plan
                if stages.build_of(part_.state, one.id) == stages.BUILDING]
    if building:
        return building[0]
    if len(plan) == 1:
        return plan[0].id
    if not builds.builds(part_.state):
        fresh = [one.id for one in plan if one.round is None]
        if fresh:
            return fresh[0]
    return plan[-1].id


def wait_of(one) -> dict:
    """A commission wait as the board serves it: its kind, subject, reason and fix."""
    return {"kind": one.kind, "subject": one.subject, "reason": one.reason,
            "fix": one.fix}


def stage_facts(part_: Part, stage: str | None,
                reader: needs.Reader | None = None) -> dict:
    """What a line says of its stage beside its cells: its `repo`, the child round it
    stands for, its `after`, its `needs` each with how it reads (`reader`, else
    `needs.read`, from that round's log), and its commission's `waits` as `next` gives
    them. A line with no stage, or a stage the plan no longer holds, has none."""
    planned = None if stage is None else stages.find(part_.state, stage)
    if planned is None:
        return {"repo": None, "round": None, "after": [], "needs": [], "waits": []}
    reader = needs.read if reader is None else reader
    commission = part_.step(steps.COMMISSION, stage)
    return {"repo": planned.repo, "round": planned.round, "after": list(planned.after),
            "needs": [{"need": one, "state": reader(one)} for one in planned.needs],
            "waits": [] if commission is None else [wait_of(one)
                                                   for one in commission.waits]}


def _row(columns_: Sequence[Mapping], found: Mapping, *, parts: Sequence[str],
         stage: str | None, here: Iterable[tuple[str, str | None]]) -> list[dict | None]:
    here = set(here)
    row = []
    for column in columns_:
        if column["part"] not in parts:
            row.append(None)
            continue
        key = (column["id"], stage if column["part"] == STAGE_PART else None)
        one = found.get(key)
        if one is not None:
            one = {**one, "here": key in here}
        row.append(one)
    return row


def _key(step: steps.Step | None) -> tuple[str, str | None] | None:
    return None if step is None else (step.step, step.stage)


def lines(part_: Part, columns_: Sequence[Mapping], items: Items,
          found: Mapping | None = None,
          known: workers.Workers | None = None,
          reader: needs.Reader | None = None) -> tuple[list[dict], dict]:
    """The round's lines, each `{kind, stage, branch, fold, phrase, cells, workers,
    started_in, building, times}` and its stage's facts (`stage_facts`, reading needs with
    `reader`), and its `folds`: the round line, a line for each other stage with an
    open build, then the rest of the stages folded (`more` with `FOLD_MORE` or fewer of
    them, else the finished ones `landed` and the others `not-started`). A line's
    `workers` and `started_in` are its stage's current build's (`staffed`), with
    `known` as `staffed` takes it, its `building` the span of its stage's open
    build, and its `times` its stage's newest build's stretches (`build_times.served`),
    empty with none."""
    found = cells(part_, items) if found is None else found
    known = known_workers([part_]) if known is None else known
    spans = usual_time.building(part_.state)

    def staff(stage: str | None) -> dict:
        listed, started = staffed(part_, stage, known)
        newest = None if stage is None else part_.newest_times.get(stage)
        return {"workers": listed, "started_in": started,
                "building": None if stage is None else spans.get(stage),
                "times": [] if newest is None else build_times.served(newest[1]),
                **stage_facts(part_, stage, reader)}

    state = part_.state
    plan = stages.in_plan(state)
    lead = lead_stage(part_)
    by_id = {one.id: one for one in plan}
    at = part_.at()

    def stage_line(kind: str, stage: str, fold: str | None) -> dict:
        first = _first_unsettled(part_, stage)
        return {"kind": kind, "stage": stage, "branch": by_id[stage].branch, "fold": fold,
                "phrase": phrase(part_, found, items, stage=stage),
                "cells": _row(columns_, found, parts=(STAGE_PART,), stage=stage,
                              here=[k for k in (_key(first),) if k]),
                **staff(stage)}

    here = [k for k in (_key(at), _key(_first_unsettled(part_, lead) if lead else None))
            if k]
    first = {"kind": ROUND_LINE, "stage": lead,
             "branch": None if lead is None else by_id[lead].branch, "fold": None,
             "phrase": phrase(part_, found, items),
             "cells": _row(columns_, found, parts=(ROUND_PART, STAGE_PART, END_PART),
                           stage=lead, here=here),
             **staff(lead)}
    made = [first]
    others = [one.id for one in plan if one.id != lead]
    building = [one for one in others
                if stages.build_of(state, one) == stages.BUILDING]
    made += [stage_line(BUILD_LINE, one, None) for one in building]
    rest = [one for one in others if one not in building]
    finished = questions.finished_stages(state)
    folds = {"more": 0, "landed": 0,
             "not_started": {"n": 0, "ready": 0, "held": 0, "child": 0}}
    for one in rest:
        if len(rest) <= FOLD_MORE:
            fold = FOLD_MORE_WORD
            folds["more"] += 1
        elif one in finished:
            fold = FOLD_LANDED
            folds["landed"] += 1
        else:
            fold = FOLD_NOT_STARTED
            counted = folds["not_started"]
            counted["n"] += 1
            commission = found.get((steps.COMMISSION, one))
            counted["ready"] += commission is not None and commission["state"] == OWED
            counted["held"] += bool(holds.on_stage(state, one,
                                                   on_closed=part_.found.on_closed))
            counted["child"] += by_id[one].round is not None
        made.append(stage_line(STAGE_LINE, one, fold))
    return made, folds


# -- the group and the phrase ------------------------------------------------------------

def design_moved(part_: Part):
    """What `commission` refuses on while the design changed since its version was
    frozen, as `seen` read it; None when it did not change or was not read."""
    seen = (part_.seen or {}).get(None)
    return None if seen is None else seen.design


def design_holds(part_: Part) -> bool:
    """Whether a design changed since its version was frozen still holds something: the
    plan holds no stage yet, or a stage of it has its commission to come. A round whose
    every stage is past its commission is held by nothing a moved design refuses."""
    plan = stages.in_plan(part_.state)
    if not plan:
        return True
    for one in plan:
        commission_step = part_.step(steps.COMMISSION, one.id)
        if commission_step is not None and not commission_step.settled:
            return True
    return False


def _held_at_finish(part_: Part) -> list[steps.Step]:
    found = []
    for one in stages.in_plan(part_.state):
        first = _first_unsettled(part_, one.id)
        if (first is not None and first.step == steps.FINISH
                and first.state == steps.WAITING):
            found.append(first)
    return found


def group(part_: Part, found: Mapping, items: Items) -> str:
    """The round's group: `yours`, `stuck`, `wrapping` or `moving`, the first that
    fits."""
    if items.count:
        return YOURS
    if (any(one["state"] == FAILED for one in found.values()) or _held_at_finish(part_)
            or (design_moved(part_) is not None and design_holds(part_))):
        return STUCK
    retro = part_.step(steps.RETRO, None)
    plan = stages.in_plan(part_.state)
    finished = questions.finished_stages(part_.state)
    if ((retro is not None and retro.state == steps.READY)
            or (plan and all(one.id in finished for one in plan))):
        return WRAPPING
    return MOVING


def _plural(count: int, word: str, many: str | None = None) -> str:
    return f"{count} {word if count == 1 else many or word + 's'}"


def _part(text: str, code: str, weight: str) -> dict:
    return {"text": text, "code": code, "weight": weight}


def _role_code(role: str | None) -> str:
    return {LEAD: "L", BUILDER: "B", "checker": "C"}.get(role, role or "")


def _step_code(step: str) -> str:
    return "verify" if step in (steps.VERIFIES, steps.VERIFY_BUILD) else step


def _code(*parts: str | None) -> str:
    return " ".join(part for part in parts if part)


def _ci_red_name(part_: Part, stage: str) -> str:
    newest = ci.newest(part_.state, stage) or {}
    for flow in newest.get("workflows") or ():
        for job in flow.get("jobs") or ():
            if job.get("reading") == ci.RED:
                return str(job.get("name"))
        if flow.get("reading") == ci.RED:
            return Path(str(flow.get("path"))).stem
    return ""


def phrase(part_: Part, found: Mapping, items: Items, *,
           stage: str | None = None) -> list[dict]:
    """The "where it is" words, as parts in order, each its words (`text`), its short
    code (`code`, such as `2Q` or `B2 check failed`) and its weight: the operator's
    items, what went wrong, what waits, what moves; `nothing owed` (`-`) with none.
    With `stage`, made from that stage alone, its codes leaving out the stage id."""
    made: list[dict] = []
    if stage is None:
        for count, word, many, suffix in (
                (len(items.questions), "question", None, "Q"),
                (len(items.decisions), "decision", None, "D"),
                (len(items.jobs), "job for you", "jobs for you", "J"),
                (len(items.switches), "switch for you", "switches for you", "N")):
            if count:
                made.append(_part(_plural(count, word, many), f"{count}{suffix}", YOURS))
    stage_ids = ([stage] if stage is not None
                 else [one.id for one in stages.in_plan(part_.state)])
    if stage is None and found.get((steps.VERIFIES, None), {}).get("state") == FAILED:
        made.append(_part("design sent back", "design back", BAD))
    for one in stage_ids:
        for column in [one_step.step for one_step in part_.every if one_step.stage == one]:
            got = found.get((column, one))
            if got is None or got["state"] != FAILED:
                continue
            if got["word"] == "red":
                name = _ci_red_name(part_, one)
                code = _code(None if stage is not None else one, "CI", "red")
                made.append(_part(f"CI {name + ' ' if name else ''}red on {one}",
                                  code, BAD))
            elif got["word"] == USED_UP:
                code = _code(None if stage is not None else one, "check", USED_UP)
                made.append(_part(f"every place for the check of {one} is used up: "
                                  f"{_places_left(part_, one).causes}", code, BAD))
            elif got["word"] == "back":
                made.append(_part(f"{one} sent back",
                                  _code(None if stage is not None else one, "back"), BAD))
            else:
                code = _code(None if stage is not None else one, _step_code(column),
                             "failed")
                made.append(_part(f"{column} failed on {one}", code, BAD))
    for step in _held_at_finish(part_):
        if step.stage in stage_ids and step.waits:
            code = _code(None if stage is not None else step.stage, "waits")
            made.append(_part(f"{step.step} of {step.stage} waits: "
                              f"{step.waits[0].reason}", code, WAITS))
    moved = design_moved(part_)
    if moved is not None and stage is None:
        made.append(_part(moved.reason, "design changed", WAITS))
    made += _moving(part_, found, stage_ids, round_too=stage is None)
    return made or [_part("nothing owed", "-", QUIET)]


def _moving(part_: Part, found: Mapping, stage_ids: Sequence[str], *,
            round_too: bool) -> list[dict]:
    owed: list[tuple[steps.Step, dict]] = []
    at = part_.at()
    keys = [_key(_first_unsettled(part_, one)) for one in stage_ids]
    if round_too and at is not None and at.stage is None:
        keys.insert(0, _key(at))
    if round_too:
        keys += [(one.step, None) for one in part_.every
                 if one.stage is None and one.state == steps.READY]
    for key in dict.fromkeys(k for k in keys if k):
        got = found.get(key)
        step = part_.step(*key)
        if got is not None and step is not None and got["state"] == OWED \
                and got["by"] != OPERATOR:
            owed.append((step, got))
    made = []
    for name in dict.fromkeys(step.step for step, _got in owed):
        these = [(step, got) for step, got in owed if step.step == name]
        role = these[0][1]["by"]
        said = f" ({role})" if role else ""
        role_code = _role_code(role)
        stage_code = these[0][0].stage if round_too else None
        if name == steps.COMMISSION:
            text = (f"{these[0][0].stage} ready to start{said}" if len(these) == 1
                    else f"{len(these)} stages ready to start{said}")
            code = (_code(stage_code, "start", role_code) if len(these) == 1
                    else _code(str(len(these)), "start", role_code))
        elif len(these) > 1:
            text = f"{len(these)} {name}s owed"
            code = _code(str(len(these)), _step_code(name))
        elif these[0][0].stage is not None and name != steps.CHECK:
            text = f"{name} of {these[0][0].stage} owed{said}"
            code = _code(stage_code, _step_code(name), role_code)
        else:
            text = f"{name} owed{said}"
            code = _code(_step_code(name), role_code)
        made.append(_part(text, code, MOVES))
    return made


# -- the round as the board shows it -----------------------------------------------------

def last_at(part_: Part) -> str | None:
    """When the round's newest event was written."""
    history = part_.state.history
    return history[-1].get("at") if history else None


def rev(value: Mapping) -> str:
    """A short hash of a value, so the page knows when an open record is stale."""
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def opened_at(state: states.State) -> str | None:
    """When the round opened: the time of its `round.opened` event, in every flow."""
    return next((event.get("at") for event in state.history
                 if event.get("type") == "round.opened"), None)


def round_value(part_: Part, columns_: Sequence[Mapping], items: Items, *,
                step: Mapping | None, counts: Mapping, stalls: Sequence[Mapping] = (),
                on_hold: Sequence[Mapping] = (),
                known: workers.Workers | None = None,
                reader: needs.Reader | None = None) -> dict:
    """The round as the board shows it: what its show says of it, its lead, `step` and
    `counts` as the rounds listing gives them, and its parked stages `on_hold`, each with
    what parks it in the words the list says it in (`said`), its group, phrase, lines and folds, where its
    newest build was started (`started_in`), when it opened (`opened_at`), its frozen
    versions, each `{n, at}`, oldest first, and its design's and asks' spans
    (`build_times.spans`). `known` is as `staffed` takes it, and
    `reader` as `stage_facts` does."""
    state = part_.state
    found = cells(part_, items)
    made_lines, folds = lines(part_, columns_, items, found, known, reader)
    version = versions.current(state)
    value = {"name": part_.name, "project": part_.found.project, "slug": part_.found.slug,
             "description": state.description, "flow": state.flow,
             "standing": str(versions.standing(state)),
             "version": None if version is None else version.n,
             "step": None if step is None else dict(step), "counts": dict(counts),
             "stalls": [dict(one) for one in stalls],
             "on_hold": _on_hold(on_hold),
             "lead": part_.lead, "group": group(part_, found, items),
             "phrase": phrase(part_, found, items), "mine": items.count,
             "last_at": last_at(part_), "lines": made_lines, "folds": folds,
             "started_in": workers.round_started_in(state.history),
             "opened_at": opened_at(state),
             "versions": [{"n": one.n, "at": one.at} for one in state.versions],
             "spans": build_times.spans(state)}
    value["rev"] = rev(value)
    return value


def line_builds(part_: Part, value: Mapping) -> tuple[str | None, ...]:
    """The id of each line's stage's current build, for the lines of `value`
    (`round_value`) in their order; None for a stage with no build."""
    found = []
    for line in value["lines"]:
        one = None if line["stage"] is None else builds.current(part_.state, line["stage"])
        found.append(None if one is None else workers.build_id(part_.state, one))
    return tuple(found)


def handed(value: Mapping, was: Sequence[Mapping], line_builds_: Sequence[str | None],
           columns_: Sequence[Mapping], *, counts: Mapping, stalls: Sequence[Mapping],
           on_hold: Sequence[Mapping], known: workers.Workers) -> Mapping:
    """`value`, a round as `round_value` made it under the columns `was`, as it makes it
    under `columns_` with these `counts`, `stalls` and `on_hold` and the workers `known`,
    without the round's log: `was` holds a column for each step of the round's own, so
    a column it lacks has no cell of this round; `line_builds_` is what `line_builds`
    gives of it. `value` itself when nothing differs."""
    at = {(one["part"], one["id"]): place for place, one in enumerate(was)}
    places = [at.get((one["part"], one["id"])) for one in columns_]
    made = {**value, "counts": dict(counts), "stalls": [dict(one) for one in stalls],
            "on_hold": _on_hold(on_hold),
            "lines": [{**line,
                       "cells": [None if place is None else line["cells"][place]
                                 for place in places],
                       "workers": known.of(value["name"], build),
                       "started_in": known.started_in(value["name"], build)}
                      for line, build in zip(value["lines"], line_builds_, strict=True)]}
    if made == value:
        return value
    del made["rev"]
    made["rev"] = rev(made)
    return made


def _on_hold(on_hold: Sequence[Mapping]) -> list[dict]:
    """The parked stages, each with what parks it in the words the list says it in."""
    return [{**one, "said": held_marks.said(one)} for one in on_hold]


def ordered(values: Iterable[Mapping]) -> list[Mapping]:
    """The rounds in board order: by group; within `yours` by the operator's items, most
    first, then oldest event first; within the others oldest event first."""
    def key(one: Mapping):
        mine = -one["mine"] if one["group"] == YOURS else 0
        return (GROUPS.index(one["group"]), mine, one["last_at"] or "", one["name"])
    return sorted(values, key=key)


# -- the strip ---------------------------------------------------------------------------

def _stages_named(event: Mapping) -> Iterator[object]:
    """What `event` may name as its stage: its `stage`, and what stands before a dot of
    its `id` and of what it `rules`, as `B2` in `B2.M1`."""
    yield event.get("stage")
    for key in ("id", "rules"):
        value = event.get(key)
        if isinstance(value, str):
            at = value.find(".")
            while at != -1:
                yield value[:at]
                at = value.find(".", at + 1)


def acts(part_: Part) -> list[dict]:
    """Each build of the round with its act: the newest event of the log that names its
    stage, from its commission up to the next commission of that stage, a record of
    what its finish left behind apart. One pass over the log finds them all."""
    every = builds.builds(part_.state)
    # Each stage's builds with the line each ends before, by their place in `every`.
    spans: dict[object, list[tuple[int, int, int | None]]] = {}
    for place, one in enumerate(every):
        later = [other.n for other in every if other.stage == one.stage and other.n > one.n]
        spans.setdefault(one.stage, []).append(
            (place, one.n, min(later) if later else None))
    newest: dict[int, dict] = {}
    for event in part_.state.history:
        if event.get("type") == finish_actions.KEPT:
            continue
        n = event.get("n", 0)
        for stage in _stages_named(event):
            try:
                held = spans.get(stage, ())
            except TypeError:  # a stage that is no build's
                continue
            for place, begins, end in held:
                if n >= begins and (end is None or n < end):
                    newest[place] = event
    return [{"build": one, "event": newest[place]}
            for place, one in enumerate(every) if place in newest]


#: The build events a day's list holds, each with its kind: what a build did (`build`)
#: and what the merge queue did with it (`landing`).
DAY_KINDS: dict[str, str] = {
    "build.commissioned": "build",
    "build.dropped": "build",
    "build.handed_in": "build",
    "check.ran": "build",
    "finish.done": "build",
    "queue.batch": "landing",
    "queue.ejected": "landing",
    "queue.join": "landing",
    "queue.landed": "landing",
    "verdict.recorded": "build",
}
#: How long back the day's list reaches, in seconds.
DAY_S = 24 * 60 * 60
#: The most acts the day's list holds.
DAY_MAX = 100


def day_since(now: str | None = None) -> str:
    """When the day's list begins: `DAY_S` before `now` (an event's `at`; the clock's
    time, with none), in the same form."""
    when_s = time.time() if now is None else calendar.timegm(
        time.strptime(now, "%Y-%m-%dT%H:%M:%SZ"))
    return log.stamp(when_s - DAY_S)


def day_acts(part_: Part, since: str) -> tuple[dict, ...]:
    """The round's build events written at or after `since` (`DAY_KINDS`, each naming a
    stage; a verdict only of a stage), newest first, each with its round, project,
    stage, line (`n`), time, kind and act in words (`act_words`). The log is read from
    its end and the reading stops at the first event written before `since`. A build the
    queue landed is said once, by the queue's own `queue.landed`: its `finish.done` is
    left out."""
    found: list[dict] = []
    for event in reversed(part_.state.history):
        at = event.get("at")
        if isinstance(at, str) and at < since:
            break
        if (event.get("type") in DAY_KINDS and isinstance(event.get("stage"), str)
                and isinstance(at, str)):
            found.append(event)
    # Each event with its build, told apart by the commissions of its stage before it.
    built: dict[str, int] = {}
    placed: list[tuple[dict, tuple[str, int]]] = []
    for event in reversed(found):
        stage = event["stage"]
        if event["type"] == "build.commissioned":
            built[stage] = built.get(stage, 0) + 1
        placed.append((event, (stage, built.get(stage, 0))))
    queued = {build for event, build in placed if event["type"] == "queue.landed"}
    return tuple(
        {"round": part_.name, "project": part_.found.project, "stage": event["stage"],
         "n": event.get("n", 0), "at": event["at"], "kind": DAY_KINDS[event["type"]],
         "act": act_words(event)}
        for event, build in reversed(placed)
        if not (event["type"] == "finish.done" and build in queued))


def day_of(lists: Iterable[Sequence[Mapping]], since: str, *,
           size: int = DAY_MAX) -> list[dict]:
    """The acts of `lists` (each a round's `day_acts`) written at or after `since`, newest
    first, ties to the later event in its log, `size` of them."""
    every = [one for acts_ in lists for one in acts_ if one["at"] >= since]
    every.sort(key=lambda one: (one["at"], one["n"]), reverse=True)
    return [dict(one) for one in every[:size]]


#: Each type of event in a few words, as the strip says it when the type's fields add
#: nothing; `act_words` adds them for the types whose fields say more. A card's act is
#: always words, never the event's name.
ACT_WORDS: dict[str, str] = {
    "round.opened": "round opened", "flow.changed": "flow changed",
    "round.broken": "marked a fix for something broken",
    "design.frozen": "design frozen", "verdict.recorded": "verdict recorded",
    "question.asked": "question asked", "question.changed": "question changed",
    "question.answered": "question marked answered",
    "question.replied": "question marked replied to",
    "question.put": "question put by a message",
    "stage.declared": "stage declared", "stage.changed": "stage changed",
    "stage.start_set": "self-start set",
    "hold.marked": "park marked",
    "stage.parked": "park marked",
    "fix.added": "small fix added",
    "fix.back": "small fix sent back",
    "fix.grouped": "small fixes grouped",
    "fix.off": "small fix taken off",
    "later.added": "put off",
    "later.due": "put-off item due",
    "later.ended": "put-off item ended",
    "later.taken": "put-off item taken over",
    "later.telling": "put-off item being told",
    "later.told": "put-off item told",
    "later.unread": "put-off wait read",
    "later.waits": "put-off item waits again",
    "ruling.recorded": "ruling recorded", "ruling.shown": "rulings shown",
    "ruling.tagged": "ruling tagged",
    "build.commissioned": "commissioned", "build.claimed": "claimed",
    "build.handed_in": "handed in",
    "build.level": "level set",
    "drive.did": "driver acted", "drive.ended": "queue job ended",
    "step.claimed": "step claimed", "step.worker": "step worker set",
    "build.placed": "build placed",
    "build.sending": "build being sent to a cloud session",
    "build.sent": "build's send to a cloud session ended",
    "build.taken_in": "cloud build taken in",
    "act.agent": "worker's agent settled", "check.ran": "check ran",
    "check.requested": "check asked of a cloud session", "ci.read": "CI read",
    "check.sending": "check being sent to a cloud session",
    "check.sent": "send to a cloud session ended",
    "check.split-requested": "check asked of two cloud sessions",
    "check.unfinished": "check in a cloud session not finished",
    "precheck.ran": "pre-check part recorded",
    "precheck.started": "pre-check part started",
    "render.ran": "render command ran",
    "systems.read": "target systems read",
    "done_when.answered": "done-when answered",
    "finding.marked": "finding marked", "wait.marked": "job marked",
    "wait.misfiled": "job marked misfiled",
    "brief.sized": "brief sized", "finish.action": "finish step run",
    "finish.done": "landed", "finish.kept": "left at finish",
    "finished.asked": "finished line asked for",
    "finished.began": "finished lines first listed",
    "finished.line": "finished line recorded",
    "install.checked": "install checked",
    "lock.cleared": "finish lock cleared",
    "build.dropped": "dropped", "round.dropped": "round dropped",
    "thread.decided": "thread decided", "repair": "record repaired",
    "round.closed": "round closed", "lead.changed": "lead changed",
    "idea.noted": "idea noted", "idea.later": "idea put off",
    "idea.taken_in": "idea taken in",
    "round.started": "go recorded", "go.tried": "worker asked for",
    "go.told": "go told",
    "queue.join": "joined the queue", "queue.urgent": "marked urgent",
    "queue.left": "left the queue",
    "queue.batch": "batched", "queue.landed": "landed by the queue",
    "queue.ejected": "ejected from the queue", "queue.requeued": "back in the queue",
    "queue.held": "held aside by the queue", "queue.released": "released by the queue",
    "decision.settled": "decision settled", "decision.raised": "decision made major",
    "switch.answered": "switch answered at the install",
    "switch.changed": "switch changed",
    "switch.marked": "switch marked",
    "switch.recorded": "switch recorded"}


def act_words(event: Mapping) -> str:
    """An act in words: `landed`, `CI red`, `local check passed`, `verify passed`,
    `re-check passed`, `drift re-check passed`, `sent back`, `<id> marked fixed`,
    `job marked done`, `finish: merge ok`, `brief sized`, `ruling recorded`, `check here
    gave no result` for a machine's `check.unfinished`, and so on from `ACT_WORDS`; a type it has no words for reads as its name in words."""
    kind = str(event.get("type"))
    if kind == ci.READ and event.get("reading"):
        return f"CI {event.get('reading')}"
    if kind == checking.RAN:
        step = event.get("step") or checking.CHECK
        name = "local check" if step == ci.LOCAL else step
        code = event.get("exit_code")
        return f"{name} passed" if code == 0 else f"{name} failed"
    if kind == "verdict.recorded" and event.get("stage") is not None:
        if event.get("verdict") == report_block.FOLD_FIRST:
            return "sent back"
        if event.get("verdict") == report_block.PUBLISHABLE:
            if event.get("pass") == report_block.RECHECK:
                return "re-check passed"
            if event.get("pass") == report_block.DRIFT:
                return "drift re-check passed"
            return "verify passed"
    if kind == findings.MARKED and event.get("id") and event.get("state"):
        return f"{event.get('id')} marked {event.get('state')}"
    if kind == "wait.marked" and event.get("state"):
        return f"job marked {event.get('state')}"
    if kind == finish_actions.ACTION and event.get("kind") and event.get("state"):
        return f"finish: {event.get('kind')} {event.get('state')}"
    return _kind_words(event)


def _kind_words(event: Mapping) -> str:
    """The type of `event` in words (`type_words`), a `check.unfinished` of a machine told
    apart from one of a cloud session."""
    if event.get("type") == cloud_check.UNFINISHED_EVENT:
        place = cloud_check.cut_place(event)
        if place != checking.BY_CLOUD:
            return ("check here gave no result" if place == checking.HERE
                    else f"check on lane {place} gave no result")
    return type_words(event.get("type"))


def type_words(kind: Any) -> str:
    """A type of event in words, as `ACT_WORDS` says it; a type it has no words for
    reads as its name with the dots and underscores as spaces."""
    words = ACT_WORDS.get(str(kind))
    return words if words is not None else str(kind).replace(".", " ").replace("_", " ")


def strip(parts: Iterable[Part], *, size: int = STRIP_SIZE) -> list[dict]:
    """The builds last acted on, newest first, `size` of them, ties to the later event
    in its log: each with its round, stage, the line of its commission (`build`), which
    tells two builds of one stage apart, whether its round has closed, its act and
    when, the step it is on, the builder and branch, its workers, and its stage's cells
    as they read now."""
    parts = list(parts)
    return strip_of([entry for one in parts for entry in strip_entries(one)],
                    known_workers(parts), size=size)


def strip_entries(part_: Part) -> list[tuple[tuple[str, int], dict, str | None]]:
    """Each build of the round `part_` with its act as the strip shows it, but for its
    workers: `(when, the entry, the build's id)`, `when` being what the strip sorts
    by. The entry also holds, under `landed`, a landed build's repo and commission time,
    which `strip_of` leaves out."""
    made = []
    commissioned = {one.get("n"): one.get("at") for one in part_.state.history
                    if one.get("type") == "build.commissioned"}
    for act in acts(part_):
        build, event = act["build"], act["event"]
        stage_steps = [step for step in part_.every if step.stage == build.stage]
        # What the page asks usage of a landed build (`page_usage.landed_of`); the strip
        # itself never gives it.
        landed = ({"repo": build.repo, "commissioned_at": commissioned.get(build.n)}
                  if build.ended == builds.FINISHED else None)
        made.append(((event.get("at") or "", event.get("n", 0)), {
            "round": part_.name, "project": part_.found.project,
            "stage": build.stage, "build": build.n,
            "closed": states.ended(part_.state.status),
            "act_at": event.get("at"), "act": act_words(event),
            "on": build_on(part_, build),
            "builder": step_workers.build_worker(part_.state, build).builder,
            "branch": build.branch,
            "steps": [step.step for step in stage_steps],
            "cells": [cell(part_, step, Items()) for step in stage_steps],
            "landed": landed},
            workers.build_id(part_.state, build)))
    return made


def strip_of(entries: Iterable[tuple[tuple[str, int], dict, str | None]],
             known: workers.Workers, *, size: int = STRIP_SIZE) -> list[dict]:
    """The strip of the entries `strip_entries` gives, each with its workers as `known`
    holds them, newest first, `size` of them."""
    found = sorted(entries, key=lambda one: one[0], reverse=True)
    made = []
    for _when, entry, build_id in found[:size]:
        made.append({**entry, "workers": known.of(entry["round"], build_id)})
        # The keys in the order the strip has always given them.
        made[-1] = {key: made[-1][key] for key in _STRIP_KEYS}
    return made


_STRIP_KEYS = ("round", "project", "stage", "build", "closed", "act_at", "act", "on",
               "builder", "branch", "workers", "steps", "cells")


def build_on(part_: Part, build: builds.Build) -> dict:
    """The step `build` of the round `part_` is on, `{"step", "state"}`, as the strip has
    it: the first unsettled step of its stage, or its terminal step (`landed` or
    `dropped`)."""
    if build.ended == builds.DROPPED:
        return {"step": "dropped", "state": steps.DONE}
    if build.ended == builds.FINISHED:
        return {"step": "landed", "state": steps.DONE}
    step = _first_unsettled(part_, build.stage)
    return ({"step": "landed", "state": steps.DONE} if step is None
            else {"step": step.step, "state": step.state})


def tenth_act(parts: Iterable[Part], *, size: int = STRIP_SIZE) -> str | None:
    """When the `size`th newest act of `parts` was written; None with fewer acts."""
    times = sorted((act["event"].get("at") or "" for one in parts for act in acts(one)),
                   reverse=True)
    return times[size - 1] if len(times) >= size else None


# -- which step an event belongs to ------------------------------------------------------

#: The step each type of event belongs to, for a record's events; None for one that
#: belongs to the round's card alone. `verdict.recorded`, `ruling.recorded`,
#: `check.ran`, `brief.sized`, `step.claimed` and `step.worker` are read by
#: `event_step`, since their fields say.
EVENT_STEPS: dict[str, str | None] = {
    "round.opened": steps.DESIGN, "flow.changed": None, "design.frozen": steps.DESIGN,
    "round.broken": None,
    "thread.decided": steps.VERIFIES, "question.asked": steps.QUESTIONS,
    "question.changed": steps.QUESTIONS, "ruling.shown": steps.QUESTIONS,
    "question.answered": steps.QUESTIONS, "question.replied": steps.QUESTIONS,
    "question.put": steps.QUESTIONS,
    "stage.declared": steps.COMMISSION, "stage.changed": steps.COMMISSION,
    "stage.start_set": steps.COMMISSION,
    "hold.marked": steps.COMMISSION,
    "stage.parked": steps.COMMISSION,
    "fix.added": None,
    "fix.back": None,
    "fix.grouped": None,
    "fix.off": None,
    "later.added": None,
    "later.due": None,
    "later.ended": None,
    "later.taken": None,
    "later.telling": None,
    "later.told": None,
    "later.unread": None,
    "later.waits": None,
    "build.commissioned": steps.COMMISSION, "build.dropped": steps.COMMISSION,
    "build.claimed": None, "step.claimed": None, "step.worker": None,
    "build.placed": steps.COMMISSION,
    "build.sending": steps.BUILD, "build.sent": steps.BUILD,
    "build.taken_in": steps.BUILD,
    "build.handed_in": steps.VERIFY_BUILD,
    "build.level": steps.COMMISSION,
    "drive.did": None, "drive.ended": None,
    "act.agent": None,
    "ci.read": steps.CHECK, "done_when.answered": steps.FINISH,
    "finding.marked": steps.VERIFY_BUILD,
    "check.requested": steps.CHECK,
    "check.sending": steps.CHECK,
    "check.sent": steps.CHECK,
    "check.split-requested": steps.CHECK,
    "check.unfinished": steps.CHECK,
    "precheck.ran": steps.CHECK,
    "precheck.started": steps.CHECK,
    "systems.read": steps.CHECK,
    "render.ran": steps.RENDER,
    "wait.marked": CLOSE, "wait.misfiled": CLOSE, "finish.action": steps.FINISH,
    "finish.done": steps.FINISH, "finish.kept": steps.FINISH,
    "lock.cleared": steps.FINISH, "repair": None, "round.closed": CLOSE,
    "idea.noted": None, "idea.later": None, "idea.taken_in": None,
    "round.started": None,
    "go.tried": None, "go.told": None,
    "round.dropped": CLOSE, "verdict.recorded": None, "ruling.recorded": None,
    "check.ran": None, "brief.sized": None, "lead.changed": None,
    "owned.branch": steps.CHECK,
    "finished.asked": None,
    "finished.began": None,
    "finished.line": None,
    "install.checked": None,
    "ruling.tagged": None,
    "queue.join": steps.FINISH, "queue.urgent": steps.FINISH,
    "queue.left": steps.FINISH, "queue.batch": steps.FINISH,
    "queue.landed": steps.FINISH, "queue.ejected": steps.FINISH,
    "queue.requeued": steps.FINISH,
    "queue.held": steps.FINISH, "queue.released": steps.FINISH,
    "decision.settled": steps.RATIFY, "decision.raised": steps.RATIFY,
    "switch.answered": CLOSE,
    "switch.changed": None,
    "switch.marked": CLOSE,
    "switch.recorded": None}


def event_step(event: Mapping) -> tuple[str | None, str | None]:
    """The `(step, stage)` an event belongs to; `(None, None)` for the card alone."""
    kind = event.get("type")
    stage = event.get("stage")
    for key in ("id", "rules"):
        value = event.get(key)
        found = re.match(r"(B[1-9][0-9]*)\.", value) if isinstance(value, str) else None
        if stage is None and found:
            stage = found.group(1)
    if kind == "verdict.recorded":
        made = {report_block.DESIGN: steps.VERIFIES,
                report_block.BUILD: steps.VERIFY_BUILD,
                report_block.STEP: event.get("step"), report_block.MAJORS: steps.RATIFY,
                report_block.RETRO: steps.RETRO}.get(event.get("kind"))
        return made, None if made in (steps.VERIFIES, steps.RATIFY, steps.RETRO) else stage
    if kind == "ruling.recorded":
        rules = event.get("rules")
        if isinstance(rules, str) and decisions.KEY.fullmatch(rules):
            return steps.RATIFY, None
        return steps.QUESTIONS, None
    if kind == checking.RAN:
        step = event.get("step")
        return (steps.CHECK if step in (None, checking.CHECK, ci.LOCAL) else step), stage
    if kind == "brief.sized":
        return (steps.VERIFY_BUILD if event.get("verify") else steps.BUILD), stage
    if kind == "step.claimed":
        step = event.get("step")
        return (step if isinstance(step, str) else None), None
    if kind in (step_workers.EVENT, "drive.did", "drive.ended"):
        step = event.get("step")
        return (step if isinstance(step, str) else None), stage
    if kind == "wait.marked" and isinstance(event.get("id"), str) \
            and not waits.is_job(event["id"]):
        return CLOSE, None
    made = EVENT_STEPS.get(str(kind))
    if made in (CLOSE, steps.DESIGN, steps.VERIFIES, steps.QUESTIONS, steps.RATIFY,
                None):
        return made, None
    return made, stage


def _event(event: Mapping) -> dict:
    return {"n": event.get("n"), "at": event.get("at"), "by": event.get("actor"),
            "type": event.get("type"), "words": _kind_words(event),
            "of": showing.history_of(dict(event), here=True)}


def events_of(part_: Part, column: str | None, stage: str | None) -> list[dict]:
    """The events of the step, oldest first; with `column` None, every event."""
    return [_event(one) for one in part_.state.history
            if column is None or event_step(one) == (column, stage)]


# -- records -----------------------------------------------------------------------------

STEP, CARD, QUESTION, DECISION, WAIT, RULING, SWITCH = (
    "step", "card", "question", "decision", "wait", "ruling", "switch")
#: What a record can be of.
WHATS = (STEP, CARD, QUESTION, DECISION, WAIT, RULING, SWITCH)


def _by_severity(listed: Iterable[Mapping]) -> dict:
    counted = {one: 0 for one in report_block.SEVERITIES}
    for one in listed:
        counted[one.get("severity")] = counted.get(one.get("severity"), 0) + 1
    return counted


def _facts(part_: Part, column: str, stage: str | None,
           now: Mapping | None) -> list[dict]:
    state = part_.state
    facts: list[list] = []
    if column == steps.DESIGN:
        opened = next((one for one in state.history if one.get("type") == "round.opened"),
                      {})
        facts += [["description", state.description],
                  ["versions", ", ".join(f"v{one.n}" + (" (records only)"
                                                         if one.records_only else "")
                                         for one in state.versions) or "none"],
                  ["standing", str(versions.standing(state))], ["flow", state.flow],
                  ["opened", opened.get("at")]]
    elif column == steps.COMMISSION and stage is not None:
        build = builds.current(state, stage)
        if build is not None:
            said = checking.commission_of(state, build)
            builder = step_workers.build_worker(state, build).builder
            facts += [["builder", builder], ["host", said.get("host")],
                      ["branch", build.branch], ["target", build.target],
                      ["worktree", said.get("worktree")],
                      ["commissioned", said.get("at")]]
        else:
            planned = stages.find(state, stage)
            held = holds.on_stage(state, stage, on_closed=part_.found.on_closed)
            facts += [["why", None if planned is None else planned.why],
                      ["after", ", ".join(planned.after) if planned else None],
                      ["held by", ", ".join(one.id for one in held) or None],
                      ["child round", None if planned is None else planned.round]]
    elif column == steps.BUILD and stage is not None:
        read = (now or {}).get(stage)
        data = {} if read is None else read.data()
        facts += [["state", data.get("state")], ["why", data.get("why")],
                  ["head", data.get("head")], ["idle", data.get("idle")],
                  ["shares", ", ".join(f"{one['round']} {one['stage']}"
                                       for one in data.get("shares", ())) or None],
                  ["problem", (data.get("problem") or {}).get("reason")],
                  ["placed", build_place.placed_words(build_place.placed_of(state, stage))]]
    elif column == steps.FINISH and stage is not None:
        facts += [["still off", ", ".join(still_off(state, stage)) or None]]
    return [{"key": key, "value": _fact_word(value)} for key, value in facts
            if value is not None]


def _fact_word(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _verdicts(part_: Part, column: str, stage: str | None) -> list[dict]:
    state = part_.state
    if column == steps.VERIFIES:
        return [{"version": one.design, "verdict": one.verdict, "pass": one.pass_,
                 "findings": _by_severity(one.findings or ())}
                for one in versions.design_verdicts(state)]
    build = None if stage is None else builds.current(state, stage)
    if column != steps.VERIFY_BUILD or build is None:
        return []
    newest = showing.build_verdict(state, build)
    if newest is None:
        return []
    listed = [one.data() for one in findings.of_build(state, build)]
    return [{**{key: newest[key] for key in ("verdict", "pass", "at", "by", "model",
                                             "report")},
             "findings": _by_severity(listed),
             "open": sum(one["state"] == report_block.OPEN for one in listed)}]


def _findings(part_: Part, column: str, stage: str | None) -> dict | None:
    build = None if stage is None else builds.current(part_.state, stage)
    if column != steps.VERIFY_BUILD or build is None:
        return None
    # The page is given a finding without where it goes.
    listed = [{key: value for key, value in one.data().items() if key != "goes"}
              for one in findings.of_build(part_.state, build)]
    open_ = sorted((one for one in listed if one["state"] == report_block.OPEN),
                   key=lambda one: report_block.SEVERITIES.index(one["severity"])
                   if one["severity"] in report_block.SEVERITIES else 9)
    return {"open": open_, "rest": len(listed) - len(open_)}


_CI_ORDER = (ci.RED, ci.ABSENT, ci.PENDING, ci.GREEN, ci.SKIPPED)


def _ci(part_: Part, column: str, stage: str | None) -> dict | None:
    if column != steps.CHECK or stage is None:
        return None
    newest = ci.newest(part_.state, stage)
    if newest is None:
        return None
    jobs = []
    for flow in newest.get("workflows") or ():
        for job in flow.get("jobs") or [{"name": flow.get("path"),
                                         "reading": flow.get("reading"),
                                         "url": flow.get("url")}]:
            jobs.append({**job, "workflow": flow.get("path")})
    jobs.sort(key=lambda one: _CI_ORDER.index(one.get("reading"))
              if one.get("reading") in _CI_ORDER else len(_CI_ORDER))
    return {"commit": newest.get("commit"), "at": newest.get("at"),
            "reading": newest.get("reading"), "jobs": jobs}


def _runs(part_: Part, column: str, stage: str | None) -> list[dict]:
    build = None if stage is None else builds.current(part_.state, stage)
    if build is None or column == steps.FINISH:
        return []
    state = part_.state
    names = [checking.CHECK, *showing.command_steps(state), ci.LOCAL]
    if column != steps.CHECK:
        names = [column] if column in names else []
    later = [one.n for one in builds.builds(state)
             if one.stage == build.stage and one.n > build.n]
    end = min(later) if later else None
    return [{key: event.get(key) for key in ("step", "exit_code", "duration_s", "commit",
                                            "at", "output", "lane")}
            for event in state.history
            if event.get("type") == checking.RAN and event.get("stage") == stage
            and event["n"] > build.n and (end is None or event["n"] < end)
            and (event.get("step") or checking.CHECK) in names]


def _drift(part_: Part, column: str, stage: str | None) -> dict | None:
    seen = None if stage is None else (part_.seen or {}).get(stage)
    moved = None if seen is None else seen.drift
    if column != steps.VERIFY_BUILD or moved is None:
        return None
    return {"why": moved.why, "owed": moved.owed, "moved": moved.moved,
            "meeting": list(moved.meeting), "shared": list(moved.shared),
            "ignored": list(moved.ignored)}


def _gates(part_: Part, step: steps.Step | None, now: Mapping | None) -> dict | None:
    if step is None or step.step != steps.FINISH or step.stage is None:
        return None
    unmet = [{"number": number, "reason": wait.reason, "fix": wait.fix}
             for number, wait in zip(step.gates, step.waits, strict=False)]
    build = _build(part_, step.stage)
    read = (now or {}).get(step.stage)
    head = None if read is None or read.status is None else read.status.head
    actions = [] if build is None else showing.finish_actions_of(part_.state, build, head)
    return {"unmet": unmet, "actions": actions}


def _decisions(part_: Part, stage: str | None) -> dict | None:
    if stage is None:
        return None
    listed = [one for one in decisions.of_round(part_.state) if one.stage == stage]
    return {"n": len(listed),
            "majors": sum(one.weight == report_block.MAJOR for one in listed),
            "unruled": sum(one.state == decisions.OPEN for one in listed)}


def _next(part_: Part, step: steps.Step | None) -> dict | None:
    """The `next` group of the step, its lines filled now for this one step, with no
    numbers of a retrospective."""
    if step is None:
        return None
    if not any((one["step"], one["stage"]) == (step.step, step.stage)
               for one in part_.groups):
        return None
    made = next_step.group(part_.found, step, part_.models, part_.seen,
                           count_numbers=False)
    return {"state": made["state"], "by": by_of(step), "who": _who(part_, step),
            "waits": made["waits"], "then": made["then"], "reads": made["reads"],
            "write": made["write"], "questions": made["questions"]}


def record(part_: Part, column: str, stage: str | None, items: Items, *,
           now: Mapping | None = None, settings=None,
           known: workers.Workers | None = None) -> dict:
    """The record of the marker at `column` and `stage`: its head (the step, stage,
    round and the cell's state), and each section, empty or None when it has nothing.
    `now` holds the round's open builds as the newest gather read them, by stage. A
    stage's step carries its build's `workers` and `started_in` (`staffed`, with
    `known` as it takes it); every other marker none."""
    step = part_.step(column, stage) if column != CLOSE else None
    # Only this marker's cell is made: a round of many stages has many cells.
    own = part_.step(column, None if column in (*ROUND_STEPS, *END_STEPS) else stage)
    found = (close_cell(part_, items) if column == CLOSE
             else None if own is None else cell(part_, own, items))
    state = part_.state
    made = {"round": part_.name, "column": column, "stage": stage,
            "state": None if found is None else found["state"],
            "word": None if found is None else found["word"],
            "next": _next(part_, step),
            "facts": _facts(part_, column, stage, now),
            "verdicts": _verdicts(part_, column, stage),
            "findings": _findings(part_, column, stage),
            "ci": _ci(part_, column, stage), "runs": _runs(part_, column, stage),
            "drift": _drift(part_, column, stage),
            "gates": _gates(part_, step, now),
            "decisions": _decisions(part_, stage) if column == steps.RATIFY or stage
            else None,
            "items": [], "settled": [], "close": [], "fixes": [],
            "events": events_of(part_, column, None if column in (*ROUND_STEPS, *END_STEPS)
                                else stage)}
    own_stage = None if column in (*ROUND_STEPS, *END_STEPS, CLOSE) else stage
    made["workers"], made["started_in"] = staffed(part_, own_stage, known)
    if column == steps.QUESTIONS:
        made["items"] = list(items.questions)
        made["settled"] = [
            {"id": one.id, "text": one.text, "chose": one.chose, "ruling": one.ruling}
            for one in state.questions
            if questions.current(one, state, on_closed=part_.found.on_closed)
            == questions.RULED]
    elif column == steps.RATIFY:
        made["items"] = list(items.decisions)
    elif column == CLOSE:
        made["items"] = [*items.jobs, *items.switches]
        ratify = (closing.RATIFY_DEFAULT if settings is None
                  else closing.ratify_of(settings, part_.name))
        # The part's steps were read with this `seen`, which holds the ratify setting
        # wherever the flow has a step that reads it, so the close reads them again
        # only for a part read without the settings.
        every = (part_.every if None in part_.seen or not flows.has(state.steps, steps.RATIFY)
                 else None)
        made["close"] = list(closing.waits(state, on_closed=part_.found.on_closed,
                                           ratify=ratify, seen=part_.seen, every=every))
        made["fixes"] = [{"id": one.key, "since": one.at} for one in fixes_owed(state)]
    return made


def answer_line(what: str, name: str, entry: Mapping) -> str:
    """The command that records an answer today, with `PTR` for the pointer."""
    if what == QUESTION:
        how = "--chose K" if entry.get("options") else corrections.TEXT_AND_SAID.lstrip()
        return f"moxi rounds rule {name} {entry['id']} {how} --record PTR"
    if what == DECISION:
        return decisions.rule_line(name, entry["id"])
    if what == WAIT:
        return waits.mark_line(name, entry["id"])
    if what == SWITCH:
        if entry.get("asks") in ("mark", "step"):
            return switches.mark_line(name, entry["id"])
        return switches.rule_line(name, entry["id"])
    raise ValueError(what)


def item_record(what: str, entry: Mapping, *, round_dir: Path | None,
                max_chars: int) -> dict:
    """The record of one waiting item: the item as what waits on the operator has it,
    the command that records an answer, and for a question its passage."""
    holder = entry.get("holder") or entry.get("round")
    made = {"what": what, "item": dict(entry), "answer": answer_line(what, holder, entry),
            "passage": None}
    if what == QUESTION and round_dir is not None:
        made["passage"] = passage(round_dir, entry.get("from"), entry["id"],
                                  text=entry.get("text"), max_chars=max_chars)
    return made


def question_entry(holder: str, question: states.Question, state: states.State, *,
                   on_closed: Callable[[str], bool] | None = None) -> dict:
    """A question of `state`, the log `holder` names, as an entry of what waits on the
    operator has it, in whatever state it reads now: open, parked, ruled, withdrawn or
    moved. `prepared` is the newest answer prepared for it, None when there is none, and
    `see` its references."""
    blocks = question.blocks
    return {"holder": holder, "id": question.id, "text": question.text,
            "from": question.origin,
            "blocks": list(blocks) if isinstance(blocks, (list, tuple)) else [],
            "blocks_word": blocks if isinstance(blocks, str) else None,
            "state": questions.current(question, state, on_closed=on_closed),
            "by": question.by, "at": question.at, "until": question.until,
            "options": [{"key": key, "text": text} for key, text in question.options],
            "prepared": questions.prepared_data(question), "see": list(question.see)}


def ruling_of(question: states.Question, state: states.State) -> dict | None:
    """The ruling that put `question` in the state it reads as (`corrections.put_by`):
    as `ruling_data` gives it, read from `state`, the log that holds the question. None
    when no ruling did: the question was asked so, or a change that is no ruling made it
    so."""
    ruling_id = corrections.put_by(question)
    if ruling_id is None:
        return None
    found = corrections.find(state, ruling_id)
    if found is None:
        return {"id": ruling_id, "text": None, "record": None, "actor": None, "at": None,
                "said": None, "answers": None}
    return ruling_data(found, held=state)


def ruling_data(ruling: states.Ruling, *, held: states.State) -> dict:
    """A ruling as a record gives it: its `id`, its sentence, its pointer (`record`),
    who recorded it (`actor`) and when, the operator's words kept with it (`said`), and the
    question or decision it `answers` with the option it chose (`answering.of`), read
    from `held`, the state of the log that holds it."""
    return {"id": ruling.id, "text": ruling.text or ruling.rules, "record": ruling.record,
             "actor": ruling.actor, "at": ruling.at,
             "said": ruling.said, "answers": answering.of(ruling, held)}


def ruling_record(holder: str, ruling: states.Ruling, state: states.State) -> dict:
    """The record of `ruling`, one of `state`, the log `holder` names: the ruling as
    `ruling_data` gives it, and in `replaced_by` the newest ruling that replaces it
    (`corrections.newest_replacing`) the same way; None while nothing has replaced it."""
    newest = corrections.newest_replacing(state, ruling.id)
    return {"what": RULING, "holder": holder,
            "ruling": ruling_data(ruling, held=state),
            "replaced_by": (None if newest is None
                            else ruling_data(newest, held=state))}


def card(part_: Part, items: Items, found: Mapping | None = None) -> dict:
    """A round's card: what it is for, its project, its lead, flow, when it opened, its
    standing, its stages counted, what the finishes of its builds left behind counted
    (`kept`), its rulings counted and the three newest, each with the operator's words
    kept with it (`said`) and what it answers (`answering.of`), its phrase and its
    events; for a round that has ended, how and when, and how each stage ended."""
    state = part_.state
    found = cells(part_, items) if found is None else found
    plan = stages.in_plan(state)
    finished = questions.finished_stages(state)
    building = [one.id for one in plan if stages.build_of(state, one.id) == stages.BUILDING]
    opened = next((one for one in state.history if one.get("type") == "round.opened"), {})
    made = {"name": part_.name, "project": part_.found.project, "lead": part_.lead,
            "description": state.description, "flow": state.flow,
            "opened": opened.get("at"), "standing": str(versions.standing(state)),
            "stages": {"finished": sum(one.id in finished for one in plan),
                       "building": len(building),
                       "not_started": sum(one.id not in finished and one.id not in building
                                          for one in plan)},
            "kept": sum(len(finish_actions.kept_of(state, one))
                        for one in builds.builds(state)),
            "rulings": len(state.rulings),
            "newest_rulings": [{"id": one.id, "text": one.text or one.rules,
                                "at": one.at, "said": one.said,
                                "answers": answering.of(one, state)}
                               for one in list(state.rulings)[-3:][::-1]],
            "phrase": phrase(part_, found, items),
            "events": events_of(part_, None, None), "ended": None, "ends": []}
    if state.ended is not None:
        made["ended"] = {"how": state.ended.how, "at": state.ended.at}
        left = questions.left_stages(state)
        dropped = {one.stage for one in builds.builds(state)
                   if one.ended == builds.DROPPED}
        made["ends"] = [{"stage": one.id,
                         "how": ("landed" if one.id in finished else
                                 "left the plan" if one.id in left else
                                 "dropped" if one.id in dropped else "not built")}
                        for one in state.stages]
    return made


# -- a question's passage ----------------------------------------------------------------

_FRONT = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
_BLOCK = re.compile(r"^```toml rounds\n.*?^```\n?", re.DOTALL | re.MULTILINE)


def passage(round_dir: Path | str, pointer: str | None, question_id: str, *,
            text: str | None = None, max_chars: int) -> str | None:
    """The paragraphs of the file a question's `file:` pointer names that mention its
    id, outside the front matter and the data block, the one quoting its `text` first,
    cut to `max_chars`. None where the pointer names no file of the round's folder,
    the file is not there, or no paragraph mentions the id."""
    if not isinstance(pointer, str) or pointers.shape(pointer) != pointers.FILE:
        return None
    relative = pointer[len("file:"):].partition("#")[0]
    root = Path(round_dir).resolve()
    path = (root / relative).resolve()
    if root not in path.parents:
        return None
    try:
        body = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    body = _BLOCK.sub("", _FRONT.sub("", body))
    mention = re.compile(rf"(?<![A-Za-z0-9]){re.escape(question_id)}(?![0-9])")
    found = [one.strip() for one in re.split(r"\n\s*\n", body) if mention.search(one)]
    if not found:
        return None
    if text:
        found.sort(key=lambda one: text not in one)
    joined = "\n\n".join(found)
    return joined if len(joined) <= max_chars else joined[:max_chars - 1] + "…"


__all__ = ["ROUND_PART", "STAGE_PART", "END_PART", "CLOSE", "STATES", "YOURS", "NONE",
           "DONE", "FAILED", "OWED", "WAITING", "CHILD", "TODO", "BY", "GROUPS", "STUCK",
           "WRAPPING", "MOVING", "Part", "part", "step_of", "Items", "items_of",
           "fixes_owed", "columns", "cell", "close_cell", "cells", "lead_stage", "lines",
           "group", "phrase", "round_value", "known_workers", "staffed", "ordered", "acts", "ACT_WORDS", "act_words",
           "strip", "strip_entries", "strip_of", "build_on", "tenth_act", "EVENT_STEPS",
           "event_step", "events_of", "record",
           "item_record", "answer_line", "question_entry", "ruling_of", "ruling_data",
           "ruling_record", "card", "passage", "by_of", "design_moved", "design_holds", "last_at", "rev",
           "WHATS"]
