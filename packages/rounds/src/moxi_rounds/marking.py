"""Marking: the changes to a round's records that anyone may make.

Four are here. Three are nobody's ruling, so they carry no pointer. Two of them change a
question of a round:

- `widen(round, id, blocks, by=...)` makes the question hold up more: every stage, or
  a longer list. The result must hold up every stage the old value did. Anything that
  would let a stage go is a narrowing, which only the operator rules.
- `reopen(holder, id, by=...)` makes a parked question open again, or takes back the
  mark that the operator answered an open one (`answering`), when the answer missed it:
  a round's question, or a project's when it is that mark that is taken back.

Each appends one `question.changed` event through the write path and returns the
question as the log then has it.

The third changes a ruling's index, not the ruling:

- `tag(holder, id, tags, by=...)` sets the tags of a ruling, `C<n>` of a round or
  `S<n>` of a project's register, from now on, with one `ruling.tagged` event in the
  log that holds it. Tags change nothing a ruling says, applies to or replaces, so it
  is taken on a round that closed or was dropped, and on a ruling replaced or taken
  back. Empty tags take the ruling's tags away.

The fourth parks work, which then waits on purpose, and carries the pointer to where that
was said or the reason in words:

- `set_hold(target, stage, held=..., record=..., reason=..., by=...)` parks a stage of a
  round, or every stage of a project, or releases it, with one `stage.parked` event in
  the round's log or the project's. A stage with an open build is parked by its level
  instead: the build is set at the level that never runs (`set_level`), and released to
  the level it had, or the level its kind gives as a commission gives it
  (`level_asks.kind_placed`: the round's kind, the operator's answers), with the
  stage's `released` mark in the same write. A project's mark walks the open builds
  it covers, and its release restores the levels that still carry its park.
  `parked` says whose mark wins and reads it.

Beside them, a change of a build's urgency level, by a lead or the operator, with a reason:

- `set_level(round, stage, kind=..., level=..., rank=..., reason=..., by=...)` sets the
  kind of the stage's open build and the level it gives, or the level alone, or the rank,
  after the guards a commission runs (`kind_guards`), with one `build.level` line. A level
  that asks puts its question first (`level_asks`). A member waiting in the merge queue is
  moved in the same call, with a queue `level` event. A build taken out of the level
  that never runs starts its repo's lander where none runs (`lander.ensure`). A kind or
  level that runs, set on a build whose stage a park mark covers, writes the stage's
  `released` mark in the same write; a rank alone leaves the mark as it is.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass

from moxi import files

from . import (builds, checking, corrections, ending, folders, kind_guards, level_asks,
               levels, parked, pointers, queue_file, queue_log, questions, stages, state,
               tagging, write)
from . import log
from . import settings as own
from .errors import BadArgument, NoLog, NoRound, RoundsError, Unmet


@dataclass(frozen=True)
class Marked:
    """A question after a mark: the `name` of its round, the `question` as the log now
    has it, and the `event` written. `failed` pairs each after-append callback that
    raised with what it raised."""

    name: str
    question: state.Question
    event: dict
    failed: tuple[tuple[Callable, Exception], ...] = ()


def widen(target: str, question_id: str, blocks: str, *, by: str, settings=None,
          wait_s: float = write.WAIT_S, at: str | None = None) -> Marked:
    """Make the question `question_id` of the round `target` hold up `blocks`: `all`, or
    stage ids as `B2,B3`.

    Raises `BadName` or `BadArgument` for a value that can't be used, `UnknownProject`,
    `NoFolder` or `NoRound` for a round that can't be found, and `Refused` when the round
    has no such question, the question is ruled or withdrawn, a stage named is not the
    round's, or the result would not hold up every stage the old value did.
    """
    wanted = questions.parse_blocks(blocks)

    def gates(name):
        show = f"moxi rounds show {name}"

        def still_asked(view):
            question = questions.find(view.state, question_id)
            if question is None or question.state not in (
                    questions.RULED, questions.WITHDRAWN, questions.MOVED):
                return None
            return Unmet(f"{question_id} is {question.state} and holds nothing up, so "
                         "there is nothing to widen", show)

        def names_stages_of_the_round(view):
            missing = questions.unrecorded(wanted, view.state)
            if not missing:
                return None
            return Unmet(f"{', '.join(missing)} is not a stage of {name}: "
                         f"{questions.stages_said(view.state)}", show)

        def holds_what_it_held(view):
            question = questions.find(view.state, question_id)
            if question is None or questions.holds_every(wanted, question.blocks):
                return None
            return Unmet(
                f"{question_id} holds up {questions.said(question.blocks)}, and "
                f"{questions.said(wanted)} would let some of that go; anyone may widen "
                "what a question holds up, and only the operator narrows it",
                f"moxi rounds rule {name} narrow:{question_id}="
                f"{questions.said(wanted)} --record PTR")

        return [still_asked, names_stages_of_the_round, holds_what_it_held]

    return _mark(target, question_id, {"blocks": questions.stored(wanted)}, gates,
                 by=by, settings=settings, wait_s=wait_s, at=at)


def reopen(target: str, question_id: str, *, by: str, settings=None,
           wait_s: float = write.WAIT_S, at: str | None = None) -> Marked:
    """Make the parked question `question_id` of `target` open again, or take back the
    mark that it was answered. `target` is a round, or a project's key for a question of
    its list marked answered.

    Raises as `widen` does for a round that can't be found, and `Refused` when the log
    has no such question or the question is neither parked nor marked answered: one
    that already reads as open, because what it waited for has come, is not.
    """
    def gates(name):
        def is_parked(view):
            question = questions.find(_held(view, name), question_id)
            if question is None:
                return None
            if question.answered is not None and question.state == questions.OPEN:
                return None
            if "/" not in name:
                return Unmet(f"{question_id} of {name} is not marked answered; on a "
                             "project's list only that mark is taken back",
                             f"moxi rounds list {name} --questions")
            if question.state != questions.PARKED:
                return Unmet(f"{question_id} is {question.state}, and only a parked "
                             "question, or one marked answered, is reopened",
                             f"moxi rounds show {name}")
            if questions.reached(question, _held(view, name)):
                return Unmet(f"{question_id} reads as open already: it was parked until "
                             f"{question.until}, and that has come",  # noqa: MX7 -- until is a stage
                             f"moxi rounds show {name}")
            return None

        return [is_parked]

    return _mark(target, question_id, {"state": questions.OPEN}, gates, by=by,
                 settings=settings, wait_s=wait_s, at=at, list_too=True)


def _held(view, name: str):
    """The state of the log that holds the question: the round's, or the project's for
    a question of its list."""
    return view.state if "/" in name else view.project_state


def _mark(target: str, question_id: str, change: dict, gates, *, by: str, settings,
          wait_s: float, at: str | None, list_too: bool = False) -> Marked:
    """Append one change to a question of a round, or with `list_too` of a project's
    list. `gates(name)` gives the form's own gates, which run after the one that the
    question exists."""
    if not isinstance(target, str) or not target.strip():
        raise BadArgument("nothing says where the question is",
                          "name the round the question is in, as <project>/<slug>")
    if "/" not in target and not (list_too and questions.PROJECT_ID.fullmatch(
            question_id or "")):
        raise BadArgument(f"{target!r} is not a round",
                          "name the round the question is in, as <project>/<slug>")
    project, slug = folders.split(target) if "/" in target else (target, None)
    if slug is not None and not questions.ROUND_ID.fullmatch(question_id or ""):
        raise BadArgument(f"{question_id!r} is not the id of a round's question",
                          "name the question as Q<n>")
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = home.project if slug is None else f"{home.project}/{slug}"
    show = (f"moxi rounds show {name}" if slug is not None
            else f"moxi rounds list {name} --questions")

    def exists(view):
        if questions.find(_held(view, name), question_id) is not None:
            return None
        return Unmet(f"{name} has no question {question_id}", show)

    def changed(view, result):
        return write.Entry("question.changed", {"id": question_id, **change},
                           log=write.ROUND if slug is not None else write.PROJECT)

    first = [] if slug is None else [ending.takes_new_work(name, "a mark")]
    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=[*first, exists, *gates(name)], event=changed,
                               wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = questions.find(state.fold(written.round_events if slug is not None
                                      else written.project_events), question_id)
    return Marked(name=name, question=after, event=written.events[0],
                  failed=written.failed)


@dataclass(frozen=True)
class Tagged:
    """A ruling after `tag`: the `name` of the round or project whose log holds it, the
    `ruling` as the log now has it, the tags it carried before (`was`), and the `event`
    written, None when it carried those tags already and nothing was written. `failed`
    pairs each after-append callback that raised with what it raised."""

    name: str
    ruling: state.Ruling
    was: tuple[str, ...]
    event: dict | None
    failed: tuple[tuple[Callable, Exception], ...] = ()


def tag(target: str, ruling_id: str, tags: str | list[str] | tuple[str, ...], *, by: str,
        settings=None, wait_s: float = write.WAIT_S, at: str | None = None) -> Tagged:
    """Set the tags of the ruling `ruling_id` from now on: `C<n>` of the round `target`,
    `<project>/<slug>`, or `S<n>` of the register of the project `target`. `tags` are
    `a,b` as `--tags` takes them, or a list; empty takes its tags away.

    Raises `BadArgument` for tags `tagging` refuses, an id that is not a ruling's or is
    of the other log, `UnknownProject`, `NoFolder` or `NoRound` for a log that can't be
    found, `Locked` for a lock held past `wait_s`, and `Refused` when the log holds no
    such ruling. A ruling that carries those tags already is returned with no event,
    and nothing is written.
    """
    if not isinstance(target, str) or not target.strip():
        raise BadArgument("nothing says where the ruling is",
                          "name the round, as <project>/<slug>, for C<n>, or the "
                          "project, by its key, for S<n>")
    carried = tagging.parse(tags) if isinstance(tags, str) else tagging.checked(tags)
    project, slug = folders.split(target) if "/" in target else (target, None)
    if not corrections.ID.fullmatch(ruling_id or ""):
        raise BadArgument(f"{ruling_id!r} is not a ruling's id",
                          "name the ruling as C<n> of a round, or S<n> of the "
                          "project's register")
    if ruling_id.startswith("S") and slug is not None:
        raise BadArgument(f"{ruling_id} is a ruling of the project's register, and "
                          f"{target} is a round",
                          f"moxi rounds mark {project} {ruling_id} --tags LIST")
    if ruling_id.startswith("C") and slug is None:
        raise BadArgument(f"{ruling_id} is a round's ruling, and {target} is a project",
                          f"moxi rounds mark {project}/<slug> {ruling_id} --tags LIST")
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = home.project if slug is None else f"{home.project}/{slug}"

    def held(view):
        return view.state if slug is not None else view.project_state

    def exists(view):
        if corrections.find(held(view), ruling_id) is not None:
            return None
        return Unmet(f"{name} has no ruling {ruling_id}",
                     f"moxi rounds show {name}" if slug is not None
                     else f"moxi rounds mark {name} S<n> --tags LIST, S<n> a ruling "
                          "of its register")

    before: list[tuple[str, ...]] = [()]

    def changed(view, result):
        before[0] = corrections.find(held(view), ruling_id).tags
        if before[0] == carried:
            return None
        return write.Entry("ruling.tagged", {"id": ruling_id, "tags": list(carried)},
                           log=write.ROUND if slug is not None else write.PROJECT)

    # No gate of an ended round: tags are an index, taken on any round's ruling.
    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=[exists], event=changed, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = corrections.find(state.fold(written.round_events if slug is not None
                                        else written.project_events), ruling_id)
    return Tagged(name=name, ruling=after, was=before[0],
                  event=written.events[0] if written.events else None,
                  failed=written.failed)


@dataclass(frozen=True)
class HoldSet:
    """A mark after `set_hold`: the `name` of the round or project whose log holds it, the
    `stage` it marks (None for a project), the `mark` that stands now (None for a stage
    with none, parked by its level), and the `event` written, None when the mark stood
    already and nothing was written. For a stage with an open build, `level` is what
    `set_level` did to it. `failed` pairs each after-append callback that raised with
    what it raised. `project_levels` gives the results of walking a project's builds."""

    name: str
    stage: str | None
    mark: state.HoldMark | None
    event: dict | None
    failed: tuple[tuple[Callable, Exception], ...] = ()
    level: LevelSet | None = None
    project_levels: ProjectLevels | None = None


def set_hold(target: str, stage_id: str | None = None, *, held: bool,
             record: str | None = None, reason: str | None = None, by: str,
             settings=None, wait_s: float = write.WAIT_S, at: str | None = None,
             env=None) -> HoldSet:
    """Park the stage `stage_id` of the round `target`, or with no stage every stage of
    the project `target`; with `held` false, release it. `record` is the pointer to
    where that was said and `reason` why in words; one of them is needed. A stage with
    an open build is parked by its level, `set_level` to the configured level that never
    runs, and released from it to the level it had before (where it has a kind, the
    level its kind gives as a commission gives it), the stage's `released` mark written
    with it.

    Raises `BadArgument` for a round with no stage or a project with one, and for an id
    that is not a stage's; `UnknownProject`, `NoFolder` or `NoRound` for a log that can't
    be found; and `Refused` when the round has ended, the stage is not of its plan, both
    the pointer and the reason are missing, the pointer has no known shape, or what
    `set_level` refuses. A mark that stands already, with that pointer and reason, is
    returned with no event of its own. A project's mark still walks the builds on
    every call, so an interrupted park or release can finish.
    """
    if not isinstance(target, str) or not target.strip():
        raise BadArgument("nothing says what is parked or released",
                          "name the round, as <project>/<slug>, and its stage, B<n>, or "
                          "the project, by its key, for every stage of it")
    project, slug = folders.split(target) if "/" in target else (target, None)
    flag = "--park" if held else "--release"
    if slug is not None and not questions.STAGE.fullmatch(stage_id or ""):
        raise BadArgument(
            f"{stage_id!r} is not a stage's id" if stage_id
            else f"{target} is a round, and a park is of one stage or of a project",
            f"moxi rounds mark {target} B<n> {flag} --record PTR, B<n> the stage")
    if slug is None and stage_id is not None:
        raise BadArgument(f"{target} is a project, and a park of it is of every stage",
                          f"moxi rounds mark {target} {flag} --record PTR, or name the "
                          "stage's round, as <project>/<slug>")
    reason = reason if reason is not None and str(reason).strip() else None
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = home.project if slug is None else f"{home.project}/{slug}"
    wanted = state.HELD if held else state.RELEASED
    again = " ".join(["moxi rounds mark", name, *([stage_id] if stage_id else []), flag,
                      "--record PTR"])
    by_level: list[bool] = [False]

    def in_the_plan(view):
        if slug is None or stages.state_of(view.state, stage_id) not in (
                None, stages.LEFT):
            return None
        return Unmet(f"{stage_id} is not a stage of the plan of {name}",
                     f"moxi rounds show {name}")

    def has_a_pointer(view):
        return _pointer_or_reason(record, reason, again)

    def marked(view, result):
        if slug is not None and levels.open_build(view.state, stage_id) is not None and (
                held or parked.by_level(view.state, stage_id) is not None):
            by_level[0] = True
            return None
        stands = (view.project_state if slug is None
                  else view.state).hold_marks.get(stage_id)
        return _park_entry(stands, stage_id, wanted, record, reason,
                           log=write.PROJECT if slug is None else write.ROUND)

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark"), in_the_plan, has_a_pointer],
            event=marked, wait_s=wait_s, at=at, env=env)
    except NoLog:
        raise NoRound(name) from None
    if by_level[0]:
        done = set_level(name, stage_id, by=by, parking=PARK if held else RELEASE,
                         reason=reason, record=record, settings=settings, wait_s=wait_s,
                         at=at, env=env)
        after = state.fold(log.read_round(written.where.round_log))
        return HoldSet(name=name, stage=stage_id, mark=after.hold_marks.get(stage_id),
                       event=done.event, failed=done.failed, level=done)
    after = state.fold(written.project_events if slug is None else written.round_events)
    mark = after.hold_marks[stage_id]
    project_levels = (_mark_project_levels(written.where, mark, by=by, settings=settings,
                                           wait_s=wait_s, at=at, env=env)
                      if slug is None else None)
    return HoldSet(name=name, stage=stage_id, mark=mark,
                   event=written.events[0] if written.events else None,
                   failed=written.failed, project_levels=project_levels)


#: How `set_level` is asked to park a build, or release it.
PARK = "park"
RELEASE = "release"


def _pointer_or_reason(record: str | None, reason: str | None, again: str) -> Unmet | None:
    """Refuses a park or a release with neither a pointer nor a reason, or with a pointer
    of no known shape."""
    names = "where it was said"
    if record is None:
        if reason is not None:
            return None
        return Unmet(f"a park and a release need a pointer to {names}, or --reason TEXT; "
                     f"PTR below is one token: {pointers.SHAPES}", again)
    return pointers.unmet(record, again, names=names)


def _park_entry(stands: state.HoldMark | None, stage_id: str | None, wanted: str,
                record: str | None, reason: str | None, *, log: str) -> write.Entry | None:
    """The `stage.parked` line that gives the stage, or a project with no stage, the
    mark `wanted`; None when that mark stands already with this pointer and reason."""
    if (stands is not None and stands.state == wanted
            and pointers.same(stands.record, record) and stands.reason == reason):
        return None
    fields = {**({} if stage_id is None else {"stage": stage_id}),
              "state": state.PARKED if wanted == state.HELD else state.RELEASED}
    for key, value in (("record", record), ("reason", reason)):
        if value is not None:
            fields[key] = value
    return write.Entry("stage.parked", fields, log=log)


def _never(configured: tuple[levels.Level, ...]) -> levels.Level:
    """The configured level that never runs; the config's check holds exactly one."""
    return next(one for one in configured if one.runs == parked.NEVER)


def _before_park(state_now: state.State, stage: str, build: builds.Build,
                 configured: tuple[levels.Level, ...], rank: int) -> dict:
    """The level line's `level`, `as_set` and `agreed` or `asked` the stage's open build
    had before it was parked, at `rank`: its newest level line at a level that runs,
    with the operator's answer given since to a question it waited for; with none, the
    plain level, keeping an urgent mark's place in the merge queue."""
    earlier = None
    for event in state_now.history:
        if (event.get("type") == levels.LEVEL and event.get("stage") == stage
                and event["n"] > build.n
                and (event.get("as_set") or {}).get("runs") != parked.NEVER):
            earlier = event
    if earlier is None:
        middle = levels.plain(configured)
        fields = {"level": middle.name, "as_set": level_asks.as_set(configured, middle),
                  "rank": rank}
        if any(event.get("type") == queue_log.URGENT and event.get("stage") == stage
               and event["n"] > build.n for event in state_now.history):
            fields["as_set"]["keeps_urgent_place"] = True
        return fields
    fields = {"level": earlier.get("level"), "as_set": dict(earlier.get("as_set") or {}),
              "rank": rank}
    for key in ("agreed", "asked", "unblocks"):
        if earlier.get(key) is not None:
            fields[key] = earlier[key]
    return _answered_since(state_now, fields, configured)


def _answered_since(state_now: state.State, fields: dict,
                    configured: tuple[levels.Level, ...]) -> dict:
    """`fields` of a level line that waited for the operator's answer (`asked`) with
    the answer given since, as `level_asks.answered` would have set it, with the ruling
    as `agreed`. Unchanged while the answer is out."""
    asked = fields.get("asked")
    question = None if asked is None else questions.find(state_now, asked)
    if question is None:
        return fields
    for ruling in reversed(state_now.rulings):
        if ruling.rules != asked or not corrections.stands(ruling):
            continue
        given = level_asks.answer_level(question, ruling.chose, configured)
        if given is not None:
            kept = {key: value for key, value in fields.items() if key != "asked"}
            return {**kept, "level": given.name, "as_set": level_asks.as_set(configured, given),
                    "agreed": ruling.id}
    return fields


@dataclass(frozen=True)
class LevelSet:
    """A level set on a build: the `name` of its round, the `stage`, the `event` written
    (None under an `unanswered` of `wait`), the `level` it is at now, the level `question`
    put or named for it (`asked` is true when this call put it), `why` the level was
    reached, in words, `queue` what the merge queue does with it, in words (None for a
    build waiting in no queue), and `failed` each after-append callback that raised."""

    name: str
    stage: str
    event: dict | None
    level: str | None = None
    question: str | None = None
    asked: bool = False
    why: str | None = None
    queue: str | None = None
    failed: tuple[tuple[Callable, Exception], ...] = ()
    #: For a build parked inside a running batch, the command that takes it out now.
    leave: str | None = None
    #: The repo whose lander this call started, taking the build out of the level that
    #: never runs; None when it started none.
    lander: str | None = None


def set_level(target: str, stage: str, *, by: str, kind: str | None = None,
              level: str | None = None, rank=None, unblocks: str | None = None,
              reason: str | None = None, record: str | None = None, settings=None,
              wait_s: float = write.WAIT_S, at: str | None = None,
              env=None, parking: str | None = None,
              _project_mark: state.HoldMark | None = None) -> LevelSet:
    """Set the kind (and the level it gives), the level, or the rank of the open build of
    `stage` in the round `target`, with `reason`, and `record` where it was given.
    `parking` `PARK` sets the configured level that never runs, and `RELEASE` takes the
    build from it to its kind's level, or with no kind configured the level it had
    before, writing the stage's `released` mark too. A build parked by its project
    returns to its prior level regardless of its kind. Either mark takes a pointer or
    a reason. The project walk passes its mark to limit each write to the builds it
    covers or parked.

    Raises `BadArgument` for flags that don't go together, and `Refused` for a round that
    ended, a stage with no open build, an unknown kind or level, a guard of the kind that
    doesn't hold, a missing reason, the build's own builder as `by`, a bad rank or
    pointer, or a release of a build whose kind gives the level that never runs. A level
    that asks, with no yes on record for the round and level, puts one question for the
    round and level, or names the open one."""
    if parking is not None and (kind is not None or level is not None or rank is not None):
        raise BadArgument("--park and --release are a mark of their own",
                          "give --park or --release, with --record PTR or --reason TEXT")
    if kind is not None and level is not None:
        raise BadArgument("--kind sets the level its kind gives, and --level sets one",
                          "give --kind, or --level")
    if unblocks is not None and kind is None:
        raise BadArgument("--unblocks names what a kind unblocks", "give it with --kind")
    if kind is None and level is None and rank is None and parking is None:
        raise BadArgument("nothing says what to change",
                          f"moxi rounds mark {target} {stage} --kind KIND | --level LEVEL "
                          "| --rank N --reason TEXT")
    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round", "name it as <project>/<slug>")
    if not questions.STAGE.fullmatch(stage or ""):
        raise BadArgument(f"{stage!r} is not a stage's id", "name the stage as B<n>")
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    configured = levels.configured(settings)
    flags = (f" --kind {kind}" if kind else "") + (f" --level {level}" if level else "")
    again = f"moxi rounds mark {name} {stage}{flags} --reason TEXT"
    if parking is not None:
        again = f"moxi rounds mark {name} {stage} --{parking} --record PTR"
    never = _never(configured)
    read: dict = {}

    def gate(view):
        build = levels.open_build(view.state, stage)
        now = levels.recorded(view.state, stage) or {}
        project_owned = now.get("parked_by") == parked.PROJECT
        was_never = (now.get("as_set") or {}).get("runs") == parked.NEVER
        if _project_mark is not None:
            skip, reconcile = _project_skip(view, stage, _project_mark, build=build,
                                            project_owned=project_owned, was_never=was_never)
            if skip is not None:
                read["skip"] = skip
                if reconcile:
                    read["build"] = build
                    read["queue_level"] = {
                        "stage": stage, "level": now.get("level"),
                        "as_set": now.get("as_set", {}), "rank": now.get("rank", 0),
                    }
                return None
        if build is None:
            if builds.current(view.state, stage) is not None:
                return Unmet(f"{stage} ended; nothing carries its level any more",
                             f"moxi rounds show {name}")
            from . import commissioning

            return Unmet(f"{stage} of {name} has no build to set a level on",
                         commissioning.with_kind(
                             f"moxi rounds commission {name} {stage}",
                             view.state, settings=settings, stage=stage, env=env))
        unmet = []
        found_kind = None
        restore = None
        if parking is not None:
            if _project_mark is None:
                missing = _pointer_or_reason(record, reason, again)
                if missing is not None and record is None:
                    unmet.append(missing)
                else:
                    unmet += kind_guards.change(stage, state=view.state,
                                                reason=reason or record, by=by)
            known = kind_guards.configured(settings).get(now.get("kind") or "")
            if parking == RELEASE and (project_owned or known is None):
                restore = _before_park(view.state, stage, build, configured, now.get("rank", 0))
            elif parking == RELEASE:
                given = next((one for one in configured if one.name == known.level), None)
                if given is not None and given.runs == parked.NEVER:
                    unmet.append(Unmet(
                        f"kind {known.name} gives {given.name}; release it with --kind "
                        "KIND or --level LEVEL",
                        f"moxi rounds mark {name} {stage} --kind KIND | --level LEVEL "
                        "--reason TEXT"))
        elif kind is not None:
            unmet += kind_guards.refusals(
                kind, name=name, state=view.state, stage=stage, unblocks=unblocks,
                rank_value=rank, is_change=True, reason=reason, by=by,
                settings=settings, env=env)
            found_kind = kind_guards.configured(settings).get(kind)
        else:
            unmet += kind_guards.change(stage, state=view.state, reason=reason, by=by)
            bad_rank = None if rank is None else kind_guards.rank(rank)
            if bad_rank is not None:
                unmet.append(bad_rank)
        if record is not None:
            bad = pointers.unmet(record, f"{again} --record PTR")
            if bad is not None:
                unmet.append(bad)
        rank_only = kind is None and level is None and parking is None
        if rank_only and project_owned:
            restore = {key: now[key] for key in ("level", "as_set", "parked_by")}
        wanted = (never.name if parking == PARK
                  else restore["level"] if restore is not None
                  else level if level is not None
                  else found_kind.level if found_kind is not None
                  else now.get("level") if now
                  else levels.plain(configured).name)
        target_level = next((one for one in configured if one.name == wanted), None)
        if target_level is None and restore is None:
            listed = ", ".join(one.name + (f": {one.doc}" if one.doc else "")
                               for one in configured)
            unmet.append(Unmet(f"no level {wanted}; the levels are: {listed}",
                               "give one of them"))
        if unmet:
            return unmet
        kept_kind = kind if kind is not None else now.get("kind")
        if found_kind is None and kept_kind is not None:
            found_kind = kind_guards.configured(settings).get(kept_kind)
        if parking == RELEASE and restore is None:
            target_level = next(one for one in configured
                                if one.name == found_kind.level)
        new_rank = (int(str(rank).strip()) if rank is not None
                    else found_kind.rank if kind is not None and found_kind is not None
                    else now.get("rank", 0))
        commissioned = next((one for one in view.state.history
                             if one.get("n") == build.n), {})
        base = {"stage": stage, "by": by}
        for key, value in (("build", commissioned.get("build")), ("kind", kept_kind),
                           ("unblocks", unblocks if kind is not None
                            else now.get("unblocks")),
                           ("reason", reason), ("record", record)):
            if value is not None:
                base[key] = value
        if restore is not None:
            placed = level_asks.Placed({**base, "rank": new_rank, **restore})
        elif parking == PARK and was_never and not project_owned:
            placed = level_asks.Placed(None, why="it is parked already")
        elif parking == PARK and _project_mark is not None:
            placed = level_asks.Placed({
                **base, "rank": new_rank, "level": never.name,
                "as_set": level_asks.as_set(configured, never), "parked_by": parked.PROJECT})
        elif parking == RELEASE:
            placed = level_asks.kind_placed(
                view.state, stage, kind=found_kind, configured=configured,
                kinds=kind_guards.configured(settings), rank=new_rank, base=base,
                reason=reason, settings=settings, env=env)
        else:
            placed = level_asks.placed(
                view.state, stage, level=target_level, configured=configured,
                kind=found_kind, rank=new_rank, base=base, reason=reason,
                settings=settings, env=env,
                rank_only=rank_only)
        read.update(build=build, kind=kept_kind, placed=placed, was_never=was_never,
                    covered=_covered(view, stage), own=view.state.hold_marks.get(stage))
        return None

    def move(line, *, reconcile_park=False):
        if line is None:
            return None, None
        repo = read["build"].repo
        said = level_asks.move_waiting(
            name, line, repo=repo, by=by, settings=settings, configured=configured,
            env=env, reconcile_park=reconcile_park)
        leave = None
        if line["as_set"].get("runs") == parked.NEVER and checking.queued(settings, repo):
            member = queue_file.read(repo, env).member(name, stage)
            if member is not None and member.state == queue_file.IN_BATCH:
                leave = f"moxi rounds finish {name} {stage} --leave"
        return said, leave

    def act(view):
        if "skip" in read:
            read["queue"], read["leave"] = move(read.get("queue_level"), reconcile_park=True)
            return None
        placed, build = read["placed"], read["build"]
        question, put = None, None
        if placed.asked is not None:
            question = level_asks.open_question(view.state, placed.asked.name)
            if question is None:
                put = level_asks.question_entry(
                    view.state, name=name, stage=stage, level=placed.asked,
                    configured=configured, kind=read["kind"],
                    origin=record or level_asks.origin_of(build, stage), by=by, at=at)
        line = None if placed.fields is None else dict(placed.fields)
        asked_id = (question.id if question is not None
                    else put.fields["id"] if put is not None
                    else None if line is None else line.get("asked"))
        if line is not None and asked_id is not None:
            line["asked"] = asked_id
        said, leave = move(line)
        return line, put, asked_id, said, leave

    def event(_view, result):
        if result is None:
            return None
        line, put = result[0], result[1]
        entries = [] if put is None else [put]
        if line is not None:
            entries.append(write.Entry(levels.LEVEL, line, log=write.ROUND))
        runs = None if line is None else line["as_set"].get("runs")
        moved = kind is not None or level is not None
        if _project_mark is None and (parking == RELEASE or (
                moved and runs not in (None, parked.NEVER) and read["covered"])):
            mark = _park_entry(read["own"], stage, state.RELEASED, record, reason,
                               log=write.ROUND)
            if mark is not None:
                entries.append(mark)
        return entries or None

    try:
        gates = [gate] if _project_mark is not None else [ending.takes_new_work(name, "a mark"), gate]
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=gates,
                               act=act, event=event, wait_s=wait_s, at=at, env=env)
    except NoLog:
        raise NoRound(name) from None
    if written.result is None:
        return LevelSet(name=name, stage=stage, event=None, why=read["skip"],
                        queue=read["queue"], failed=written.failed, leave=read["leave"])
    line, put, asked_id, said, leave = written.result
    failed, started = written.failed, None
    repo = read["build"].repo
    if (_project_mark is None and read["was_never"] and line is not None
            and line["as_set"].get("runs") != parked.NEVER
            and checking.queued(settings, repo)):
        from . import lander

        try:
            started = repo if lander.ensure(repo, env=env) is not None else None
        except (OSError, RoundsError) as exc:
            failed = (*failed, (lander.ensure, exc))
    return LevelSet(name=name, stage=stage, event=line,
                    level=None if line is None else line["level"], question=asked_id,
                    asked=put is not None, why=read["placed"].why, queue=said,
                    failed=failed, leave=leave, lander=started)


def _covered(view, stage: str) -> bool:
    """Whether a park mark covers the stage: its own, or its project's while it has none
    of its own."""
    own = view.state.hold_marks.get(stage)
    mark = own if own is not None else view.project_state.hold_marks.get(None)
    return mark is not None and mark.state == state.HELD


@dataclass(frozen=True)
class ProjectLevels:
    """The build level changes and skips, the errors by round or repo, and the repos
    whose landers started after a project mark."""

    builds: tuple[LevelSet, ...]
    errors: tuple[tuple[str, Exception], ...]
    landers: tuple[str, ...]


def _project_skip(view: write.View, stage: str, mark: state.HoldMark, *,
                  build: builds.Build | None, project_owned: bool,
                  was_never: bool) -> tuple[str | None, bool]:
    """Why the project leaves the round's level alone, and whether to reconcile the
    queue with it in case a prior command wrote only to the queue."""
    if view.project_state.hold_marks.get(None) != mark:
        return "the project's mark changed", False
    if build is None:
        return "the build ended", False
    if mark.state == state.RELEASED:
        if project_owned:
            return None, False
        return "the project's park does not own its level", not was_never
    hold = parked.of(view.state, view.project_state, stage)
    if hold is None or hold.whose != parked.PROJECT:
        return "the stage has a mark of its own", False
    if was_never:
        return ("already parked by the project" if project_owned else "already parked independently",
                project_owned)
    return None, False


def _mark_project_levels(where: write.Where, mark: state.HoldMark, *, by: str, settings,
                         wait_s: float, at: str | None, env) -> ProjectLevels:
    """Apply the project's recorded park or release across its rounds. Recheck the
    mark and each build under the round's lock in `set_level`."""
    changed: list[LevelSet] = []
    errors: list[tuple[str, Exception]] = []
    members: dict[str, set[tuple[str, str]]] = {}
    restored: set[str] = set()
    parking = PARK if mark.state == state.HELD else RELEASE
    started = []

    def unreadable(slug: str, exc: OSError) -> None:
        errors.append((f"{where.project}/{slug}", exc))

    try:
        slugs = folders.slugs(where.rounds_dir, on_unreadable=unreadable)
    except OSError as exc:
        return ProjectLevels((), ((where.project, exc),), ())
    with ExitStack() as queues:
        for slug in slugs:
            name = f"{where.project}/{slug}"
            try:
                view = write.look(write.Where(where.project, where.rounds_dir, slug),
                                  wait_s=wait_s, env=env)
                for stage, _ in builds.opened(view.state):
                    build = levels.open_build(view.state, stage)
                    if build is None:
                        continue
                    repo = build.repo
                    if repo not in members and checking.queued(settings, repo):
                        queues.enter_context(queue_file.kept(repo, env))
                        members[repo] = set()
                    if repo in members:
                        members[repo].add((name, stage))
                    done = set_level(
                        name, stage, by=by, parking=parking, record=mark.record, reason=mark.reason,
                        settings=settings, wait_s=wait_s, at=at, env=env, _project_mark=mark)
                    changed.append(done)
                    if (parking == RELEASE and done.event is not None
                            and done.event["as_set"].get("runs") != parked.NEVER):
                        restored.add(repo)
            except (OSError, RoundsError, files.LockTimeout) as exc:
                errors.append((name, exc))
        if parking == RELEASE:
            started = _start_project_landers(members, restored, errors=errors, env=env)
    return ProjectLevels(tuple(changed), tuple(errors), tuple(started))


def _start_project_landers(members: dict[str, set[tuple[str, str]]], restored: set[str],
                           *, errors: list[tuple[str, Exception]], env) -> list[str]:
    """Start landers on release, including for members already restored by a prior
    run that stopped before starting the landers."""
    from . import lander

    started = []
    for repo, keys in members.items():
        try:
            if repo not in restored and not any(
                    member.key in keys for member in queue_file.read(repo, env).live()):
                continue
            if lander.ensure(repo, env=env) is not None:
                started.append(repo)
        except (OSError, RoundsError) as exc:
            errors.append((repo, exc))
    return started


__all__ = [
    # keep-sorted start
    "HoldSet",
    "LevelSet",
    "Marked",
    "PARK",
    "RELEASE",
    "Tagged",
    "reopen",
    "set_hold",
    "set_level",
    "tag",
    "widen",
    # keep-sorted end
]
