"""Freezing a design: `fold`, which makes the design's file a numbered version and adds
what its block declares to the round's record.

`freeze("<project>/<slug>", actor=...)` reads the data block of `design.md` in the
round's folder, copies the file to `versions/design-v<N>.md` and appends one event,
`design.frozen`. That event is the whole of the freezing: it holds the version's number,
the SHA-256 of the file, what the block declared, what of that is new to the record,
and what the block took away. The fold of the log adds the new part from it, so a verb
stopped right after its append has left nothing half done.

**A freezing adds, and takes nothing away.** Added at once: a question the record does
not have (open, asked by this freezing, its origin the frozen file), a stage it does
not have, a stage another now waits for, and a question's wider hold. Recorded as
pending, and changing nothing: a question an earlier version carried and this block
leaves out, a recorded stage it leaves out, a stage another waits for no longer, and a
question that holds up fewer stages in the block than on record. `plan` is the function
that says which is which.

**It adds what the edit added, stage by stage.** Of the stages a question holds up
and the stages a stage waits for, a freezing adds the ones the block's list gained
since the version before; for a first version, and for an entry the version before
did not have, that is the whole list. A list that holds up every stage counts as the
stages its own block declares, and one that holds up none as no stage. So a stage
the list carries unchanged, which the record no longer has because a ruling took it
off, stays off: the ruling outlasts a block nobody edited there, however else the
entry changed. A need the operator's `unafter` ruling took off stays off whatever
the version before listed, until a mark makes the stage need it again.
`Plan.kept_off` names each such stage with its ruling. Holding it again is an act of
its own, by the verbs that widen a hold or add a wait.

Three things a block may not say of a stage, each refused: a recorded stage's id with
another repo, branch, child round, `render_pages` or `systems` (or, once it is
commissioned, another done-when line, `touches` or `done_run`,
`done_when.keeps_its_line`); the id of a stage that
left the plan; and, in a round whose flow does not verify its design, a second stage in
one repo. And a wait is added only while it can still be met: one for a stage that left
the plan, or one that closes a circle with the waits on record, is refused as the verb
that adds a wait by hand refuses it.

Options are no declaration. A block that gives a question options adds the keys the
question does not have and retires each key it leaves out; a block that gives it none
changes none. A key that was retired is never used again: the block's entry for it is
left out, the freezing says which key that was, and the rest of the block is read.

A prepared answer is no declaration either. A question's `[question.prepared]` is
recorded on the question as `ask --prepared` records one, and checked the same way
against the options the question offers once the block's own are applied; a question
that offers none takes them from the answer. One that is the newest on record and
current adds nothing.

The copy is the verb's act outside the log, done before the append. A verb stopped
between the two is run again: the file it left is kept when it has the bytes of the
design, and written again when the design changed meanwhile, since no event had made
it a version.

**A change of records only.** A version may be frozen as one, with a pointer to the
record of the change: no pass is asked for over it, and the design stands at what the
version before it gave (`versions.standing`). It is one only when what the gates read
is as the version before declared it; `brake.differences` says what is not, and each
difference refuses the freezing. Options and a prepared answer are no such
difference.

**The done-when line.** A build stage the block declares for the first time says when
it is done, and a stage that touches the fleet, a harness, an outside program or another
system names a real check there; a round whose version first declares a build stage
and then plans two or more has a line of its own (`done_when.CHECKS`). The lines are
recorded with the stage and the version, as the event declares them. A stage with no
build yet takes another line, `touches` or `done_run` from a later block, and a round
another line of its own; the freezing records each change in what it added
(`done_when.CHANGED`, `done_when.ROUND_CHANGED`). A round's line, once on record, is
never dropped.

A sentence in the block that differs from the one on record for the same id changes
nothing: a question on record keeps its sentence, and the freezing says which ids
differ.

**What exists.** Where the round's home project asks for it (`exists_check`, read at
the freezing), every build stage the block declares that the log does not record as
finished or left is named by an `[[exists]]` row; and whatever the setting, each path a
row names is a file of the tree of its repo at `exists_at`, with its line, read from
git's objects (`exists.problems`). A version frozen as records only is asked for rows
as any other. The event's `declared` holds the rows, `exists_at` and a question's
`rebuilds` as the block gives them, each only where it does; no gate reads them, so a
change of them is no difference to a change of records only.

**The trace check.** Where the round's project asks for it, the version's trace rows
are checked as it is frozen (`tracing.check`) and the event holds what was found;
where it does not, the event says the check was not asked for. A version that fails
is frozen all the same: the result is a record, and what waits on it reads it there.
The setting is read at the freezing, so a change to it reaches the next version and
no version already frozen.

**The ruling search.** The freezing runs each `[[search]]` of the block itself, as
`searching.search_logs` does: over the project's logs as they stand at that moment,
read once, and without writing the index. The event holds each search with the ids of
its hits (`searches`). Where the check is asked for and the round's opening holds it to the
search (`State.ruling_search`), the check reads those hits, so a ruling recorded
after the draft was searched is found at the next freezing. A trace row that cites a
ruling of another round (`<project>/<slug>:C<n>`) is refused when it names another
project, this round, or a round the project does not have or whose log can't be read.

**Slices over the limit.** A freezing records each stage's slices as the block gives
them, and says which of the block's slices are given more minutes than the round's
project allows one (`slice_minutes`, read at the freezing): `Frozen.oversized`. That is
a warning and refuses nothing: whether each slice is one piece is the design pass's
judgment, and a brief for a slice over the limit is refused when it is sized.

**Stages over the cap.** A build stage may declare its `files` and `packages`, the
design's own count of what it changes. A freezing says which stages declare more than
the round's project caps one stage at (`stage_files`, `stage_packages`, read at the
freezing; 0 is no cap), and, while a cap is set, which declare no count for it:
`Frozen.over_cap`. That too is a warning and refuses nothing: rounds measures no diff,
so the cap is applied by the design pass, which checks each count against the design.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from moxi import files

from moxi import words

from . import (brake, corrections, design_block, ending, folders, log, options, pointers,
               preparing, questions, searching, stages, stepping, tracing, versions,
               write)
from . import checklist, done_when, exists
from . import settings as own
from . import state as states
from .errors import BadArgument, BadBlock, NoLog, NoRound, Problem, RoundsError, Unmet

#: The step a round's flow must have for its design to be frozen.
DESIGN = "design"

#: What a `KeptOff` is of when the stage does not need a build of another round again.
NEEDS = "needs"

#: The states in which a question is still asked, so that its record can change.
_ASKED = (questions.OPEN, questions.PARKED)


@dataclass(frozen=True)
class KeptOff:
    """One stage a block lists that a freezing does not add back: `what` is
    `state.BLOCKS` (the question `id` does not hold up `stage` again), `state.AFTER`
    (the stage `id` does not wait for `stage` again) or `NEEDS` (the stage `id`
    does not need `stage`, a build of another round, again), and `ruling` the id of
    the ruling that took it off and stands, None when none is found."""

    what: str
    id: str
    stage: str
    ruling: str | None = None


@dataclass(frozen=True)
class Plan:
    """What freezing a block would do to a record.

    - `declared`: the block as the event holds it.
    - `added`: what is new to the record, as the event holds it: `questions` and
      `stages` (ids), `after` (stage id -> the stages it now also waits for), `needs`
      (stage id -> the builds of other rounds it now also needs), `blocks`
      (question id -> what it now holds up), `options` (question id -> `options`
      added and keys `retired`), `prepared` (question id -> the answer the block
      prepares, as an event stores it), `done_when` (the ids of stages that gain a
      line), `done_when_changed` (stage id -> key -> `{"was", "now"}`) and
      `round_done_when_changed` (`{"was", "now"}`); a key is there only when it has
      something.
    - `pending`: what the block took away.
    - `problems`: why the block can't be frozen onto this record; with any, nothing
      is frozen.
    - `refused`: each `(question id, key)` the block lists that was retired from the
      question and is not used again.
    - `reworded`: the ids of the questions whose sentence in the block is not the one
      on record, which the record keeps.
    - `kept_off`: each stage a list of the block carries from the version before
      that the record no longer has there, and that is not added back.
    """

    declared: dict
    added: dict
    pending: tuple[states.Pending, ...]
    problems: tuple[Problem, ...] = ()
    refused: tuple[tuple[str, str], ...] = ()
    reworded: tuple[str, ...] = ()
    kept_off: tuple[KeptOff, ...] = ()


#: More checks of a block against the record, each `check(state, block) -> problems`:
#: what a block may not say of a stage, and whatever a later check adds here.
CHECKS: list[Callable[[states.State, design_block.DesignBlock], list[Problem]]] = [
    *stages.CHECKS, *done_when.CHECKS]


@dataclass(frozen=True)
class Frozen:
    """A design as it was frozen: the round's `name`, the `version`'s number, the
    frozen `file` and its `digest`, the `plan` that was carried out, the `event`
    written, the design's `standing` after it, and `trace`, what the check of its
    trace rows found, as `tracing.shown` gives it. `failed` pairs each after-append
    callback that raised with what it raised."""

    name: str
    version: int
    file: Path
    digest: str
    plan: Plan
    event: dict
    standing: versions.Standing | None = None
    trace: dict | None = None
    failed: tuple[tuple[Callable, Exception], ...] = ()
    #: Each slice of the block over the limit, as `{"stage", "slice", "minutes"}`.
    oversized: tuple[dict, ...] = ()
    #: The limit of one slice's minutes, as the freezing read it.
    slice_minutes: int | None = None
    #: Each stage of the block over a cap, or with no count while one is set, as
    #: `over_cap` gives it.
    over_cap: tuple[dict, ...] = ()
    #: The caps of one stage, as the freezing read them: `stage_caps` gives them.
    caps: dict | None = None


def oversized(declared: dict, limit: int) -> tuple[dict, ...]:
    """Each slice of a block as an event declares it whose minutes are over `limit`,
    in the block's order."""
    return tuple({"stage": stage.get("id"), "slice": piece.get("id"),
                  "minutes": piece.get("minutes")}
                 for stage in declared.get("stage") or ()
                 for piece in stage.get("slices") or ()
                 if isinstance(piece.get("minutes"), int) and piece["minutes"] > limit)


def stage_caps(settings, project: str) -> dict[str, int]:
    """The caps of one stage for a round whose home is `project`, each of
    `settings.STAGE_CAPS` with its value, 0 for no cap."""
    return {cap: own.round_setting(settings, project, cap) for cap in own.STAGE_CAPS}


#: What each cap counts in a stage as an event declares it.
_COUNTED = {
    "stage_files": "files",
    "stage_packages": "packages",
}


def over_cap(declared: dict, caps: dict[str, int]) -> tuple[dict, ...]:
    """Each build stage of a block as an event declares it that declares more than a
    cap of `caps` allows, or declares no count for a cap that is set, in the block's
    order, as `{"stage", "over", "missing"}`: `over` maps each cap it is over to the
    count it declares, `missing` lists each cap set that it declares no count for. A
    cap of 0 is no cap, and a round in place of a build is counted by its own design."""
    found = []
    for stage in declared.get("stage") or ():
        # Only a build declares a repo; a round in place of one is not counted here.
        if not isinstance(stage, dict) or "repo" not in stage:
            continue
        over: dict[str, int] = {}
        missing: list[str] = []
        for cap, limit in caps.items():
            if not limit:
                continue
            value = stage.get(_COUNTED[cap])
            if value is None:
                missing.append(cap)
                continue
            counted = len(value) if isinstance(value, list) else value
            if isinstance(counted, int) and counted > limit:
                over[cap] = counted
        if over or missing:
            found.append({"stage": stage.get("id"), "over": over, "missing": missing})
    return tuple(found)


# -- what a block declares ---------------------------------------------------------------

def _declared(block: design_block.DesignBlock) -> dict:
    """The block as the event holds it: every entry, with what the block left out
    filled in (a question that does not say holds up every stage)."""
    asked = []
    for one in block.questions:
        entry: dict[str, object] = {"id": one.id, "text": one.text,
                                    "blocks": questions.stored(one.blocks)}
        if one.options is not None:
            entry["options"] = dict(one.options)
        if one.tags:
            entry["tags"] = list(one.tags)
        if one.rebuilds:
            entry[exists.REBUILDS] = {key: list(ids) for key, ids in one.rebuilds}
        asked.append(entry)
    planned = []
    for stage in block.stages:
        entry = {"id": stage.id, "after": list(stage.after)}
        if stage.needs:
            entry["needs"] = list(stage.needs)
        if stage.round is not None:
            entry["round"] = stage.round
        else:
            entry.update(repo=stage.repo, branch=stage.branch,
                         slices=[{"id": piece.id, "what": piece.what,
                                  "minutes": piece.minutes} for piece in stage.slices])
            if stage.why:
                entry["why"] = stage.why
            if stage.files is not None:
                entry["files"] = stage.files
            if stage.packages is not None:
                entry["packages"] = list(stage.packages)
            if stage.render_pages:
                entry["render_pages"] = list(stage.render_pages)
            if stage.systems:
                entry["systems"] = list(stage.systems)
            entry.update(done_when.declared(stage))
        planned.append(entry)
    traced = []
    for row in block.traces:
        entry = {"id": row.id, "as": row.how, "where": row.where, "record": row.record,
                 "stages": list(row.stages)}
        if row.question is not None:
            entry["question"] = row.question
        traced.append(entry)
    committed = [{"id": one.id, "text": one.text, "where": one.where}
                 for one in block.commitments]
    found = {"question": asked, "stage": planned, "trace": traced,
             "commitment": committed, checklist.KEY: list(block.checklist or ())}
    if block.done_when is not None:
        found[done_when.KEY] = block.done_when
    if block.finished_line is not None:
        found["finished_line"] = block.finished_line
    found.update(exists.declared(block))
    return found


def searched(block: design_block.DesignBlock, project: str,
             rounds_dir: Path) -> list[dict]:
    """Each ruling search of `block` run over the logs of `project`, whose rounds folder
    is `rounds_dir`, as they stand now, as the freezing's event holds it: its `words`
    (None when it gives none), `tags` and `passed`, the ids of its `hits` in log order,
    and `unreadable`, the logs it could not read, when there are any. Writes nothing."""
    if not block.searches:
        return []
    # The logs are read once, and every search is run over the same reading.
    logs, unreadable = searching.read_logs(project, rounds_dir)
    found = []
    for one in block.searches:
        wanted = searching.Query(words=words.cut(one.words or ""), tags=one.tags)
        entry: dict[str, object] = {
            "words": one.words, "tags": list(one.tags), "passed": list(one.passed),
            "hits": [hit.id for hit in searching.hits(logs, wanted)]}
        if unreadable:
            entry["unreadable"] = list(unreadable)
        found.append(entry)
    return found


def other_rounds_problems(block: design_block.DesignBlock, name: str,
                          rounds_dir: Path, others: tracing.Rounds) -> list[Problem]:
    """What is wrong with the trace rows of `block` that cite a ruling of another round,
    for the round `name` whose project's rounds folder is `rounds_dir`: a row of
    another project's round, of this round, or of a round `others` can't read, because
    the project has no such round or its log can't be read."""
    project = name.partition("/")[0]
    problems = []
    for row in block.traces:
        named = tracing.other(row.id)
        if named is None:
            continue
        cited, local = named
        line = row.line_of("id")
        owner, _slash, slug = cited.partition("/")
        if owner != project:
            problems.append(Problem(
                line, f"the row {row.id} cites a ruling of {owner}, and a row cites "
                      f"only rulings of {project}, the round's project",
                f"take the row out, or cite a ruling of {project}"))
        elif cited == name:
            problems.append(Problem(
                line, f"the row {row.id} cites a ruling of this round by its full id",
                f"cite it as {local}"))
        elif others(cited) is None:
            path = log.round_log(Path(rounds_dir) / slug)
            why = (f"whose log can't be read: {path}" if log.exists(path)
                   else f"which is no round of {project}")
            problems.append(Problem(
                line, f"the row {row.id} cites {cited}, {why}",
                f"cite a ruling as moxi rounds search {project} names it"))
    return problems


def mark_problems(block: design_block.DesignBlock, home: str, settings) -> list[Problem]:
    """What is wrong with the checklist marks of `block`, for a round whose home is
    `home`, against the checklists of the home project and of each repo its stages name:
    a mark of no item, of another project, or given twice, and a block that says nothing
    while one of those checklists is not empty."""
    projects = checklist.weighed(home, (stage.repo for stage in block.stages))
    if block.checklist is None:
        if any(checklist.items(settings, project) for project in projects):
            return [Problem(block.line, "the block has no `checklist` key, and the "
                            "checklist of " + " or ".join(
                                project for project in projects
                                if checklist.items(settings, project))
                            + " is not empty, so the design says which items apply",
                            "mark the items that apply: checklist = [...], or "
                            "checklist = [] when none apply")]
        return []
    return [Problem(block.checklist_line, f"`checklist` {problem}", fix)
            for problem, fix in checklist.problems(block.checklist, home, settings,
                                                   projects=projects)]


def system_problems(block: design_block.DesignBlock, settings) -> list[Problem]:
    """What keeps each stage of `block` that names `systems` from being read for them
    (`system_check.unreadable`): its repo declares no `ci`, its `ci.systems` names no
    job of a target system, or `gh` is not on PATH."""
    from . import system_check

    found = []
    for stage in block.stages:
        if not stage.systems or stage.repo is None:
            continue
        try:
            repo, _root = folders.root(stage.repo)
        except RoundsError:
            repo = stage.repo
        found += [Problem(stage.line_of("systems"), f"{stage.id}: {reason}", fix)
                  for reason, fix in system_check.unreadable(settings, repo,
                                                             stage.systems)]
    return found


def _same(one, other) -> bool:
    """Whether two values of `blocks` hold up the same stages."""
    if isinstance(one, str) or isinstance(other, str):
        return one == other
    return set(one) == set(other)


def _blocks_of(stored):
    """A hold as an event stores it, as a block's entry gives it."""
    return stored if isinstance(stored, str) else tuple(stored or ())


def _taken_off(have, asked, known) -> tuple[str, ...]:
    """The stages a block's entry takes off a hold: of the ones the hold `have` covers
    among the stages `known` now, those the entry `asked` does not name."""
    held = dict.fromkeys(known) if have == questions.ALL else (
        () if isinstance(have, str) else have)
    keeps = () if isinstance(asked, str) else asked
    return tuple(one for one in held if one not in keeps)


def _named(blocks, declared) -> tuple[str, ...]:
    """The stages a block's entry holds up, one by one: every stage `declared` by its
    own block for an entry that holds up all, none for one that holds up none."""
    if blocks == questions.ALL:
        return tuple(declared)
    return () if isinstance(blocks, str) or blocks is None else tuple(blocks)


def _by_id(entries) -> dict[str, dict]:
    return {one["id"]: one for one in entries or ()
            if isinstance(one, dict) and isinstance(one.get("id"), str)}


def _narrowed_by(state: states.State, question_id: str, stage_id: str) -> str | None:
    """The id of the ruling that stands and narrowed the question off the stage."""
    ruling = corrections.standing(state, corrections.NARROW + question_id)
    if ruling is None:
        return None
    left = (ruling.rules or "").partition("=")[2].split(",")
    return None if stage_id in left else ruling.id


def _unwaited_by(state: states.State, stage_id: str, waited: str) -> str | None:
    """The id of the ruling that stands and took the wait for `waited` off the stage."""
    ruling = corrections.standing(state, f"{corrections.UNAFTER}{stage_id}={waited}")
    return None if ruling is None else ruling.id


def _adds_need(event: dict, stage_id: str, need: str) -> bool:
    """Whether `event` made the stage `stage_id` need `need`, a build of another
    round: a mark, or a freezing that added it."""
    if event.get("type") == "stage.changed":
        return event.get("id") == stage_id and need in (event.get("needs") or ())
    if event.get("type") == "design.frozen":
        added = event.get("added")
        added = added if isinstance(added, dict) else {}
        return need in ((added.get(NEEDS) or {}).get(stage_id) or ())
    return False


def _ruled_off(state: states.State, stage_id: str, need: str) -> str | None:
    """The id of the ruling that took the need `need` off the stage `stage_id`, when
    it stands and nothing has made the stage need it again since; None otherwise."""
    ruling = _unwaited_by(state, stage_id, need)
    if ruling is None:
        return None
    since = None
    for event in state.history:
        if event.get("type") == "ruling.recorded" and event.get("id") == ruling:
            since = ruling
        elif since is not None and _adds_need(event, stage_id, need):
            since = None
    return since


def plan(state: states.State, block: design_block.DesignBlock) -> Plan:
    """What freezing `block` would do to the round whose log folded to `state`."""
    problems: list[Problem] = []
    added: dict[str, object] = {}
    pending: list[states.Pending] = []
    refused: list[tuple[str, str]] = []
    reworded: list[str] = []
    kept_off: list[KeptOff] = []
    # The waits this freezing would add, by stage.
    adds: dict[str, Sequence[str]] = {}
    recorded = {stage.id: stage for stage in state.stages}
    # What the version before declared: a list adds only what it gained since.
    before = versions.declarations(state)
    stages_before = _by_id(before.get(states.STAGE))
    questions_before = _by_id(before.get(states.QUESTION))
    known = set(recorded) | {stage.id for stage in block.stages}

    def add(kind: str, key: str | None, value) -> None:
        if key is None:
            added.setdefault(kind, []).append(value)
        else:
            added.setdefault(kind, {})[key] = value

    def unknown(entry, key: str, named, what: str) -> None:
        for stage_id in named:
            if stage_id not in known:
                problems.append(Problem(
                    entry.line_of(key),
                    f"{what} names {stage_id}, which is no stage of the round and "
                    "none this block declares",
                    f"declare {stage_id} as a [[stage]], or take it out of {key}"))

    for stage in block.stages:
        unknown(stage, "after", stage.after, f"the stage {stage.id}")
        have = recorded.get(stage.id)
        if have is None:
            add("stages", None, stage.id)
            adds[stage.id] = stage.after
            continue
        listed = (stages_before.get(stage.id) or {}).get("after") or ()
        missing = [one for one in stage.after if one not in have.after]
        more = [one for one in missing if one not in listed]
        kept_off += [KeptOff(states.AFTER, stage.id, one,
                             _unwaited_by(state, stage.id, one))
                     for one in missing if one in listed]
        gone = tuple(one for one in have.after if one not in stage.after)
        if more:
            add("after", stage.id, more)
            adds[stage.id] = more
        # A block only adds needs: one it leaves out is taken off by the operator's
        # ruling alone, and one the version before listed that the record no longer
        # has stays off, as a wait does. One the operator's ruling took off stays off
        # whatever the version before listed, until a mark makes the stage need it
        # again.
        had = (stages_before.get(stage.id) or {}).get("needs") or ()
        lacking = [one for one in stage.needs if one not in have.needs]
        off = {one: _ruled_off(state, stage.id, one) for one in lacking}
        needed = [one for one in lacking if one not in had and off[one] is None]
        kept_off += [KeptOff(NEEDS, stage.id, one,
                             off[one] or _unwaited_by(state, stage.id, one))
                     for one in lacking if one not in needed]
        if needed:
            add("needs", stage.id, needed)
        if gone:
            pending.append(states.Pending(states.AFTER, stage.id, gone=gone))
        if done_when.gained(have, stage):
            add(done_when.KEY, None, stage.id)
    if changed := done_when.changed(state, block):
        added[done_when.CHANGED] = changed
    if round_changed := done_when.round_changed(state, block):
        added[done_when.ROUND_CHANGED] = round_changed
    declared_now = tuple(stage.id for stage in block.stages)
    done = questions.finished_stages(state) | questions.left_stages(state)
    pending += [states.Pending(states.STAGE, stage_id) for stage_id in recorded
                if stage_id not in declared_now and stage_id not in done]

    for asked in block.questions:
        if not isinstance(asked.blocks, str):
            unknown(asked, "blocks", asked.blocks, f"the question {asked.id}")
        have = questions.find(state, asked.id)
        if have is None:
            add("questions", None, asked.id)
            _prepared(asked, None, add, problems)
            continue
        if have.state not in _ASKED:
            by = f", by {have.ruling}" if have.ruling else ""
            problems.append(Problem(
                asked.line_of("id"),
                f"the round already used {asked.id}: it is {have.state}{by}, and what "
                "was said of it must not answer another question",
                f"take {asked.id} out of the block, or give a new question an id "
                "the round has not used"))
            continue
        if have.text != asked.text:
            reworded.append(asked.id)
        if not _same(asked.blocks, have.blocks):
            was = questions_before.get(asked.id)
            listed = () if was is None else _named(
                was.get("blocks", questions.ALL), stages_before)
            held = _named(have.blocks, ())
            missing = [] if have.blocks == questions.ALL else [
                one for one in _named(asked.blocks, declared_now)
                if one not in held]
            more = [one for one in missing if one not in listed]
            kept = [one for one in missing if one in listed]
            kept_off += [KeptOff(states.BLOCKS, asked.id, one,
                                 _narrowed_by(state, asked.id, one)) for one in kept]
            edited = was is None or not _same(
                asked.blocks, _blocks_of(was.get("blocks", questions.ALL)))
            if questions.holds_every(asked.blocks, have.blocks):
                if not kept and (more or edited):
                    add("blocks", asked.id, questions.stored(asked.blocks))
                elif more:
                    add("blocks", asked.id, [*held, *more])
            else:
                # The block's entry holds up fewer stages, which waits. Any stage it
                # gained that the record does not hold is added all the same.
                if more:
                    add("blocks", asked.id, [*held, *more])
                pending.append(states.Pending(
                    states.BLOCKS, asked.id, blocks=asked.blocks,
                    gone=_taken_off(have.blocks, asked.blocks,
                                    (*recorded, *(stage.id for stage in block.stages)))))
        if asked.options is not None:
            _options(asked, have, add, problems, refused)
        _prepared(asked, have, add, problems)
    carried = {one.get("id") for version in state.versions
               for one in version.declared.get(states.QUESTION) or ()}
    asked_now = {asked.id for asked in block.questions}
    pending += [states.Pending(states.QUESTION, one.id) for one in state.questions
                if one.id in carried and one.id not in asked_now
                and one.state in _ASKED]

    problems += stages.unmeetable(state, block, adds)
    for check in CHECKS:
        problems += check(state, block)
    return Plan(declared=_declared(block), added=added, pending=tuple(pending),
                problems=tuple(problems), refused=tuple(refused),
                reworded=tuple(reworded), kept_off=tuple(kept_off))


def _options(asked: design_block.Question, have: states.Question, add,
             problems: list[Problem], refused: list[tuple[str, str]]) -> None:
    """What the options the block gives `asked` change of the ones the question
    `have` offers: keys added, keys retired, and what stands in the way."""
    line = asked.line_of("options")
    new = {}
    for key, text in asked.options:
        if key in have.retired:
            refused.append((asked.id, key))
        elif options.text_of(have, key) is None:
            new[key] = text
        elif options.text_of(have, key) != text:
            problems.append(Problem(
                line, f"{asked.id} offers {options.text_of(have, key)!r} under {key}, "
                      "and a key keeps its text",
                f"leave {key} out to retire it and give the right line under a new "
                "key"))
    listed = {key for key, _text in asked.options}
    retired = [key for key, _text in have.options if key not in listed]
    left = len(have.options) + len(new) - len(retired)
    fix = (f"give {asked.id} {options.FEWEST} to {options.MOST} options, none of "
           "them under a retired key")
    wrong = options.how_many(left, fix)
    if wrong is not None:
        problems.append(Problem(line, f"{asked.id}: {wrong.reason}", fix))
    change: dict[str, object] = {}
    if new:
        change["options"] = new
    if retired:
        change["retired"] = retired
    if change:
        add("options", asked.id, change)


#: How a design's block writes the options of a prepared answer.
_PREPARED_OPTION = "[[question.prepared.option]]"


def _prepared(asked: design_block.Question, have: states.Question | None, add,
              problems: list[Problem]) -> None:
    """What the answer the block prepares for `asked` adds to the question `have` (None
    for a question the block adds): the answer, unless it is the one on record and
    current, and for a question left with no options the options it gives. What
    stands in the way is checked as `ask --prepared` checks it."""
    prepared = asked.prepared
    if prepared is None:
        return
    retired = () if have is None else have.retired
    if asked.options is not None:
        # The block gives the options the question offers after this freezing.
        offered = tuple((key, text) for key, text in asked.options if key not in retired)
    else:
        offered = () if have is None else have.options
    body = preparing.stored(prepared)
    newest = have.prepared[-1] if have is not None and have.prepared else None
    if (newest is not None and offered
            and _without_offered(newest.body(), offered) == _without_offered(body, offered)
            and {one.key for one in newest.options} == {key for key, _text in offered}):
        return
    wrong = preparing.problems(prepared, asked.id, offered=offered, retired=retired,
                               header=_PREPARED_OPTION)
    if wrong:
        problems += wrong
        return
    if not offered:
        add("options", asked.id, {"options": preparing.given_options(prepared)})
    add("prepared", asked.id, body)


def _without_offered(body: dict, offered: tuple[tuple[str, str], ...]) -> dict:
    """The stored answer `body` less each option's `text` where it is the line the
    question offers under that key, so an answer that gives the line and one that
    leaves it out read the same."""
    lines = dict(offered)
    return {**body, "option": [{key: value for key, value in one.items()
                                if not (key == "text" and value == lines.get(one["key"]))}
                               for one in body["option"]]}


def _pending(one: states.Pending) -> dict:
    entry: dict[str, object] = {"what": one.what, "id": one.id}
    if one.gone:
        entry["gone"] = list(one.gone)
    if one.blocks is not None:
        entry["blocks"] = questions.stored(one.blocks)
    return entry


# -- the verb ----------------------------------------------------------------------------

@dataclass
class _Read:
    """The design as the verb read it under the lock: its `block`, or the `error` that
    stopped the reading, or neither when the round has no design file."""

    block: design_block.DesignBlock | None = None
    error: BadBlock | None = None
    plans: dict = field(default_factory=dict)


def freeze(name: str, *, by: str, records_only: bool = False,
           record: str | None = None, settings=None, wait_s: float = write.WAIT_S,
           at: str | None = None) -> Frozen:
    """Freeze the design of the round `name`, `<project>/<slug>`, as its next version.

    - `by`: who freezes it, the event's actor, and who asked each question the
      block adds.
    - `records_only`: the lead says this version changes records only, so no pass is
      asked for over it; `record` is then the pointer to the record of the change,
      and is given with nothing else.
    - `settings`: rounds' settings as `settings.load()` gives them, read now when left
      out.
    - `wait_s`: how long to wait for the round's lock; `at`: the event's time.

    Raises `BadName` for a name that can't be used, `UnknownProject`, `NoFolder` or
    `NoRound` for a round that can't be found, `Refused` when the round has ended, its
    flow has no design step or its folder holds no design, and `BadBlock` when the
    design's block can't be read or can't be frozen onto the record: a question's id
    that the round already used for one since ruled or withdrawn, a stage named that
    is none, options that break a question's rules, a prepared answer that does not
    speak of exactly the options its question offers, a recorded stage given
    another repo, branch, child round, `render_pages` or `systems`, a stage that left
    the plan, a wait added for a stage that left it or that closes a circle of waits,
    a second stage in one repo where the flow does not verify the design, a stage
    naming `systems` whose repo can't be read for them (`system_problems`), or a trace
    row of another round's ruling that `other_rounds_problems` refuses, or a
    done-when line `done_when.CHECKS` refuses: a new build stage with none, the tests
    form on a stage that reaches outside, a round of two or more builds with no line of
    its own, a recorded stage's line, `touches` or `done_run` changed; or, by
    `exists.problems`, a build stage still to finish that no `[[exists]]` row names
    where the project's `exists_check` is on, or a path a row names that is not in the
    tree of its repo at `exists_at`, or a repo there that can't be read. A version
    frozen as a change of records only is also `Refused` when its pointer is missing
    or has no known shape, and when its block's questions, its stages, what a
    question holds up or what a stage waits for are not as the version before
    declared them. A refusal leaves the log and the versions as they were.
    """
    if record is not None and not records_only:
        raise BadArgument("a pointer is given only with a version that changes "
                          "records only", "leave --record out, or add --records-only")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    round_dir = home.round_dir(slug)
    design = round_dir / versions.DESIGN_FILE
    others = tracing.rounds_of(home.project, home.rounds_dir)
    again = f"moxi rounds fold {name}"
    as_records = f"{again} --records-only --record PTR"

    def read(where) -> _Read:
        if not design.is_file():
            return _Read()
        try:
            return _Read(block=design_block.read(design))
        except BadBlock as exc:
            return _Read(error=exc)

    def planned(view) -> Plan:
        # One plan for one reading of the log: the gates, the act and the event all
        # speak of the same one.
        made = view.facts.plans
        if id(view) not in made:
            made[id(view)] = plan(view.state, view.facts.block)
        return made[id(view)]

    def has_a_design_step(view):
        if stepping.has_step(view.state, DESIGN):
            return None
        flow = stepping.current(view.state).name
        return Unmet(f"the flow {flow} of {name} has no {DESIGN} step, so the round "
                     "has no design to freeze; a flow that has one is the lead's to "
                     "move it to",
                     f"moxi rounds mark {name} --flow NAME")

    def has_a_design(view):
        if view.facts.block is not None or view.facts.error is not None:
            return None
        return Unmet(f"{name} has no design: there is no {design}; write it, with "
                     "its data block, and freeze it then", again)

    def has_a_pointer(view):
        if not records_only:
            return None
        if record is None:
            return Unmet("a version that changes records only says where the record "
                         f"of the change is; PTR below is one token: {pointers.SHAPES}",
                         as_records)
        return pointers.unmet(record, as_records,
                              names="the lead's record of the change")

    def changes_records_only(view):
        if not records_only or view.facts.block is None:
            return None
        before = versions.declarations(view.state)
        return [Unmet(f"this is no change of records only: {one}; a change to what "
                      "the gates read is frozen as a plain version, which a "
                      "re-check then reads", again)
                for one in brake.differences(before, planned(view).declared,
                                             settled=brake.settled(view.state))]

    def freeze_file(view) -> tuple[int, Path]:
        if view.facts.error is not None:
            raise view.facts.error
        block = view.facts.block
        found = planned(view)
        wrong = [*found.problems, *mark_problems(block, home.project, settings),
                 *system_problems(block, settings),
                 *exists.problems(view.state, block, settings=settings, home=home.project),
                 *other_rounds_problems(block, name, home.rounds_dir, others)]
        if wrong:
            raise BadBlock(block.file, design_block.WHAT, wrong)
        number = len(view.state.versions) + 1
        target = versions.file(round_dir, number)
        try:
            data = design.read_bytes()
            if hashlib.sha256(data).hexdigest() != block.sha256:
                raise RoundsError(f"{design} changed while it was being frozen",
                                  f"run it again: {again}")
            # A file left by a freezing that was stopped is kept when it holds these
            # bytes. No event made it a version, so one that differs is written again.
            if not (target.is_file() and
                    hashlib.sha256(target.read_bytes()).hexdigest() == block.sha256):
                target.parent.mkdir(exist_ok=True)
                files.atomic_write(target, data, mode=0o644)
        except OSError as exc:
            raise RoundsError(f"the design can't be frozen as {target}: {exc}",
                              f"make the round's folder one that can be written to, "
                              f"then: {again}") from None
        return number, target

    def frozen(view, result):
        number, _target = result
        found = planned(view)
        searches = searched(view.facts.block, home.project, home.rounds_dir)
        # The check reads the record as this event leaves it: a question the block
        # adds is open from here on, so a row may name it.
        traced = (tracing.check(view.state, view.project_state, found.declared,
                                asked=found.added.get("questions", ()), others=others,
                                searches=searches if view.state.ruling_search else None,
                                name=name)
                  if own.round_setting(settings, home.project, "trace")
                  else tracing.NOT_ASKED)
        fields = {"version": number, "digest": view.facts.block.sha256,
                  "records_only": records_only, "trace": traced.stored(),
                  "declared": found.declared, "added": found.added,
                  "pending": [_pending(one) for one in found.pending],
                  "searches": searches}
        if records_only:
            fields["record"] = record
        return write.Entry("design.frozen", fields)

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a new version of its design"),
                   has_a_design_step, has_a_design, has_a_pointer,
                   changes_records_only],
            act=freeze_file, event=frozen, facts=read, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    number, target = written.result
    after = states.fold(written.round_events)
    limit = own.round_setting(settings, home.project, "slice_minutes")
    caps = stage_caps(settings, home.project)
    return Frozen(name=name, version=number, file=target,
                  digest=written.events[0]["digest"], plan=planned(written.view),
                  event=written.events[0],
                  standing=versions.standing(after),
                  trace=tracing.shown(after, written.view.project_state, others=others),
                  failed=written.failed,
                  oversized=oversized(written.events[0].get("declared") or {}, limit),
                  slice_minutes=limit,
                  over_cap=over_cap(written.events[0].get("declared") or {}, caps),
                  caps=caps)


__all__ = [
    # keep-sorted start
    "CHECKS",
    "DESIGN",
    "Frozen",
    "KeptOff",
    "NEEDS",
    "Plan",
    "freeze",
    "mark_problems",
    "other_rounds_problems",
    "over_cap",
    "oversized",
    "plan",
    "searched",
    "stage_caps",
    "system_problems",
    # keep-sorted end
]
