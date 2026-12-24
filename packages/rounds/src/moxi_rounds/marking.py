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

The fourth says that work waits on purpose, and carries the pointer to the ruling that
says so:

- `set_hold(target, stage, held=..., record=..., by=...)` puts a stage of a round, or
  every stage of a project, on hold, or takes the hold off, with one `hold.marked` event
  in the round's log or the project's. `on_hold` says whose mark wins and reads it.

Beside them, a change of a build's urgency level, by a lead or the operator, with a reason:

- `set_level(round, stage, kind=..., level=..., rank=..., reason=..., by=...)` sets the
  kind of the stage's open build and the level it gives, or the level alone, or the rank,
  after the guards a commission runs (`kind_guards`), with one `build.level` line. A level
  that asks puts its question first (`level_asks`). A member waiting in the merge queue is
  moved in the same call, with a queue `level` event.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from . import (builds, corrections, ending, folders, kind_guards, level_asks, levels,
               pointers, questions, stages, state, tagging, write)
from . import settings as own
from .errors import BadArgument, NoLog, NoRound, Unmet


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
    """A hold after `set_hold`: the `name` of the round or project whose log holds it, the
    `stage` it marks (None for a project), the `mark` that stands now, and the `event`
    written, None when the mark stood already and nothing was written. `failed` pairs
    each after-append callback that raised with what it raised."""

    name: str
    stage: str | None
    mark: state.HoldMark
    event: dict | None
    failed: tuple[tuple[Callable, Exception], ...] = ()


def set_hold(target: str, stage_id: str | None = None, *, held: bool, record: str | None,
             by: str, settings=None, wait_s: float = write.WAIT_S,
             at: str | None = None) -> HoldSet:
    """Put the stage `stage_id` of the round `target` on hold, or with no stage every
    stage of the project `target`; with `held` false, take the hold off. `record` is the
    pointer to the ruling that says so.

    Raises `BadArgument` for a round with no stage or a project with one, and for an id
    that is not a stage's; `UnknownProject`, `NoFolder` or `NoRound` for a log that can't
    be found; and `Refused` when the round has ended, the stage is not of its plan, or
    the pointer is missing or has no known shape. A mark that stands already, with that
    pointer, is returned with no event, and nothing is written.
    """
    if not isinstance(target, str) or not target.strip():
        raise BadArgument("nothing says what is put on hold or released",
                          "name the round, as <project>/<slug>, and its stage, B<n>, or "
                          "the project, by its key, for every stage of it")
    project, slug = folders.split(target) if "/" in target else (target, None)
    flag = "--hold" if held else "--release"
    if slug is not None and not questions.STAGE.fullmatch(stage_id or ""):
        raise BadArgument(
            f"{stage_id!r} is not a stage's id" if stage_id
            else f"{target} is a round, and a hold is of one stage or of a project",
            f"moxi rounds mark {target} B<n> {flag} --record PTR, B<n> the stage")
    if slug is None and stage_id is not None:
        raise BadArgument(f"{target} is a project, and a hold of it is of every stage",
                          f"moxi rounds mark {target} {flag} --record PTR, or name the "
                          "stage's round, as <project>/<slug>")
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = home.project if slug is None else f"{home.project}/{slug}"
    wanted = state.HELD if held else state.RELEASED
    again = " ".join(["moxi rounds mark", name, *([stage_id] if stage_id else []), flag,
                      "--record PTR"])

    def in_the_plan(view):
        if slug is None or stages.state_of(view.state, stage_id) not in (
                None, stages.LEFT):
            return None
        return Unmet(f"{stage_id} is not a stage of the plan of {name}",
                     f"moxi rounds show {name}")

    def has_a_pointer(view):
        names = "the ruling that says so"
        if record is None:
            return Unmet(f"a hold is put on and taken off with a pointer to {names}; PTR "
                         f"below is one token: {pointers.SHAPES}", again)
        return pointers.unmet(record, again, names=names)

    def marked(view, result):
        stands = (view.project_state if slug is None
                  else view.state).hold_marks.get(stage_id)
        if (stands is not None and stands.state == wanted
                and pointers.same(stands.record, record)):
            return None
        return write.Entry(
            "hold.marked", {**({} if stage_id is None else {"stage": stage_id}),
                            "state": wanted, "record": record},
            log=write.PROJECT if slug is None else write.ROUND)

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark"), in_the_plan, has_a_pointer],
            event=marked, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = state.fold(written.project_events if slug is None else written.round_events)
    return HoldSet(name=name, stage=stage_id, mark=after.hold_marks[stage_id],
                   event=written.events[0] if written.events else None,
                   failed=written.failed)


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


def set_level(target: str, stage: str, *, by: str, kind: str | None = None,
              level: str | None = None, rank=None, unblocks: str | None = None,
              reason: str | None = None, record: str | None = None, settings=None,
              wait_s: float = write.WAIT_S, at: str | None = None,
              env=None) -> LevelSet:
    """Set the kind (and the level it gives), the level, or the rank of the open build of
    `stage` in the round `target`, with `reason`, and `record` where it was given.

    Raises `BadArgument` for flags that don't go together, and `Refused` for a round that
    ended, a stage with no open build, an unknown kind or level, a guard of the kind that
    doesn't hold, a missing reason, the build's own builder as `by`, or a bad rank or
    pointer. A level that asks, with no yes on record for the round and level, puts one
    question for the round and level, or names the open one."""
    if kind is not None and level is not None:
        raise BadArgument("--kind sets the level its kind gives, and --level sets one",
                          "give --kind, or --level")
    if unblocks is not None and kind is None:
        raise BadArgument("--unblocks names what a kind unblocks", "give it with --kind")
    if kind is None and level is None and rank is None:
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
    read: dict = {}

    def gate(view):
        build = levels.open_build(view.state, stage)
        if build is None:
            if builds.current(view.state, stage) is not None:
                return Unmet(f"{stage} ended; nothing carries its level any more",
                             f"moxi rounds show {name}")
            return Unmet(f"{stage} of {name} has no build to set a level on",
                         f"moxi rounds commission {name} {stage}")
        unmet = []
        found_kind = None
        if kind is not None:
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
        now = levels.recorded(view.state, stage)
        wanted = (level if level is not None
                  else found_kind.level if found_kind is not None
                  else now.get("level") if now is not None
                  else levels.plain(configured).name)
        target_level = next((one for one in configured if one.name == wanted), None)
        if target_level is None:
            listed = ", ".join(one.name + (f": {one.doc}" if one.doc else "")
                               for one in configured)
            unmet.append(Unmet(f"no level {wanted}; the levels are: {listed}",
                               "give one of them"))
        if unmet:
            return unmet
        kept_kind = kind if kind is not None else (now or {}).get("kind")
        if found_kind is None and kept_kind is not None:
            found_kind = kind_guards.configured(settings).get(kept_kind)
        new_rank = (int(str(rank).strip()) if rank is not None
                    else found_kind.rank if kind is not None and found_kind is not None
                    else (now or {}).get("rank", 0))
        commissioned = next((one for one in view.state.history
                             if one.get("n") == build.n), {})
        base = {"stage": stage, "by": by}
        for key, value in (("build", commissioned.get("build")), ("kind", kept_kind),
                           ("unblocks", unblocks if kind is not None
                            else (now or {}).get("unblocks")),
                           ("reason", reason), ("record", record)):
            if value is not None:
                base[key] = value
        read.update(build=build, kind=kept_kind, placed=level_asks.placed(
            view.state, stage, level=target_level, configured=configured,
            kind=found_kind, rank=new_rank, base=base, reason=reason,
            settings=settings, env=env, rank_only=kind is None and level is None))
        return None

    def act(view):
        placed, build = read["placed"], read["build"]
        question, put = None, None
        if placed.asked is not None:
            question = level_asks.open_question(view.state, placed.asked.name)
            if question is None:
                put = level_asks.question_entry(
                    view.state, name=name, stage=stage, level=placed.asked,
                    configured=configured, kind=read["kind"],
                    origin=record or level_asks.origin_of(build, stage), by=by, at=at)
        asked_id = (question.id if question is not None
                    else put.fields["id"] if put is not None else None)
        line = None if placed.fields is None else dict(placed.fields)
        if line is not None and asked_id is not None:
            line["asked"] = asked_id
        said = None if line is None else level_asks.move_waiting(
            name, line, repo=build.repo, by=by, settings=settings, configured=configured,
            env=env)
        return line, put, asked_id, said

    def event(_view, result):
        line, put, _asked, _said = result
        entries = [] if put is None else [put]
        if line is not None:
            entries.append(write.Entry(levels.LEVEL, line, log=write.ROUND))
        return entries or None

    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=[ending.takes_new_work(name, "a mark"), gate],
                               act=act, event=event, wait_s=wait_s, at=at, env=env)
    except NoLog:
        raise NoRound(name) from None
    line, put, asked_id, said = written.result
    return LevelSet(name=name, stage=stage, event=line,
                    level=None if line is None else line["level"], question=asked_id,
                    asked=put is not None, why=read["placed"].why, queue=said,
                    failed=written.failed)


__all__ = [
    # keep-sorted start
    "HoldSet",
    "LevelSet",
    "Marked",
    "Tagged",
    "reopen",
    "set_hold",
    "set_level",
    "tag",
    "widen",
    # keep-sorted end
]
