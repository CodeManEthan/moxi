"""Asking a question: one sentence put to the operator, recorded with where it came from.

`ask("<project>/<slug>", "one sentence", origin=..., by=...)` appends one
`question.asked` event through the write path and returns the question as recorded. A
round's question is `Q<n>` in the round's log; one asked of a project, with no round yet,
is `P<n>` in the project's log. Each log numbers its own from 1.

**The origin.** Every question says where it came from: `origin`, a pointer of a shape
`pointers` knows (a message, a moment in a session, a page, or a place in a file of the
round's folder, such as a section of its design). A question that is the operator's own
is given with `record`, the pointer to where the operator asked it, and that pointer is
its origin.
A question that came up in a build is given with `build`, the stage whose open build it
came up in: a builder tells its lead, and the lead asks it. Its origin is that stage
and the tip of the build's branch when it is asked (`pointers.build_origin`), and the
build's current builder record is kept with it as `builder`, so a listing says whom the
lead asked it for. A question with none of the three is refused: nothing else can stand
in for an origin. Once the build has ended the lead asks with `origin` and names the
build in the sentence.

**What it holds up.** A round's question holds up every stage unless it says otherwise:
the stages it names, which the round must have, or none. A project's question holds up
no stage.

**Options.** A question may be asked with the choices it offers, a line each under a
short key: two to four, or none. `options` says how they are given and kept.

**References.** A question may be asked with references, `see`: pointers to the files,
sections, messages and sessions that bear on it, of the shapes `--from` takes, up to
`questions.SEE_MOST`, each place once. `questions` says what they change: only what is
shown. More are added to a question on record with `options.fill`.

**Tags.** A question may be asked with tags (`tagging`), index words kept in its event;
an answer or a pick of it takes them (`ruling`).

**A decision is not a question.** A report's decision, `B<n>.M<k>`, offers `accept` and
`reject` and nothing else; `ask` given its id refuses, so its options are never changed
and its id is never read as a new question's sentence.

**Who and when.** The one who runs the verb asked it, at the time it is recorded. Both
are fields of the question, apart from the event's own, so they stay with it when it is
later carried to another log.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from . import (builds, decisions, ending, folders, log, pointers, questions, stages,
               step_workers, tagging, write)
from . import options as choices
from . import settings as own
from .errors import BadArgument, NoLog, NoRound, RoundsError, Unmet
from .gitreads import Git

_logger = logging.getLogger("rounds.asking")


@dataclass(frozen=True)
class Asked:
    """A question as recorded: its `id`, the `name` of the round or project whose log
    holds it, its `text`, what it `blocks` and its `origin`, read back from the `event`,
    and the `options` it offers, each `(key, line)`. `failed` pairs each after-append callback that raised with what it raised."""

    id: str
    name: str
    text: str
    blocks: questions.Blocks
    origin: str
    event: dict
    failed: tuple[tuple[Callable, Exception], ...] = ()
    options: tuple[tuple[str, str], ...] = ()
    #: The builder whose build the question came up in, None for any other.
    builder: str | None = None
    #: Who asked it.
    by: str | None = None
    #: Its references, in the order given.
    see: tuple[str, ...] = ()
    #: Its tags, in the order given.
    tags: tuple[str, ...] = ()


def ask(target: str, text: str, *, by: str, origin: str | None = None,
        record: str | None = None, build: str | None = None,
        blocks: str | None = None, options: Sequence[str] = (),
        see: Sequence[str] = (), tags: str | Sequence[str] | None = None, settings=None,
        wait_s: float = write.WAIT_S, at: str | None = None,
        to: Sequence[str] | None = None, once: bool = False) -> Asked:
    """Record one question on `target`, a round `<project>/<slug>` or a project's key,
    and return it as recorded.

    - `text`: the question, one sentence on one line.
    - `by`: who asks it; the event's actor and the question's asker.
    - `origin`: the pointer to where the question came from.
    - `record`: the pointer to where the operator asked it, for a question that is the
      operator's own, in place of `origin`.
    - `build`: the stage of the round whose open build the question came up in, in
      place of `origin`.
    - `blocks`: what a round's question holds up, `B2,B3`, `all` or `none`; every stage
      when left out. A project's question takes only `none`.
    - `options`: the choices the question offers, each `K=TEXT`, a key and its one
      line: two to four, or none.
    - `see`: the question's references, each a pointer; two that point at one place
      count once.
    - `tags`: the question's tags, `a,b` as `--tags` takes them or a list; none when
      left out or empty. An answer or a pick of it takes them.
    - `settings`: rounds' settings as `settings.load()` gives them, read now when left
      out.
    - `wait_s`: how long to wait for the lock; `at`: the event's time.
    - `to`: the names the message from `origin` was sent to; given, a `question.put`
      from `origin` naming them is written with the question, in the same act. One that
      can't be written leaves the question recorded.
    - `once`: when the log already holds this sentence asked from `origin`, record no
      second question and return that one, writing its put from `origin` only when it
      has none: read under the log's lock, so a record run again, or run twice at once,
      records one question and one put.

    Raises `BadName` or `BadArgument` for a value that can't be used, `UnknownProject` or
    `NoFolder` for a project with no rounds folder, `NoRound` for a round that was never
    opened, and `Refused` when the question has no origin, its pointer has no shape a
    pointer has, its `build` stage has no open build or a branch git can't read, it
    names a stage the round does not have, it has one option or more than four, a
    reference has no pointer's shape, or it has more than `questions.SEE_MOST`
    references. A refusal leaves the log as it was.
    """
    if not isinstance(target, str) or not target.strip():
        raise BadArgument("nothing says what the question is asked of",
                          "name a round as <project>/<slug>, or a project by its key")
    project, slug = folders.split(target) if "/" in target else (target, None)
    if not isinstance(text, str) or not text.strip():
        raise BadArgument("a question needs its sentence",
                          "give the question as one sentence, in quotes")
    not_a_decision(text, target)
    if "\n" in text or "\r" in text:
        raise BadArgument("a question is one sentence on one line, and this one has a "
                          "line break", "give it on one line; ask a second question "
                                        "with a second command")
    if origin is not None and record is not None:
        raise BadArgument("--from and --record each say where the question came from",
                          "give --record alone for a question that is the operator's "
                          "own, and --from alone for any other")
    if build is not None:
        if origin is not None or record is not None:
            raise BadArgument("--build says where the question came from, as --from "
                              "and --record do",
                              "give --build alone for a question that came up in a "
                              "build")
        if slug is None:
            raise BadArgument("--build names a stage of a round, and a project has none",
                              f"ask it of the round: moxi rounds ask <project>/<slug> "
                              f"TEXT --build {build}")
    held = None if blocks is None else questions.parse_blocks(blocks)
    if slug is None:
        if held not in (None, questions.NONE):
            raise BadArgument("a project's question holds up no stage: a project has "
                              "none", f"leave --blocks out, or say --blocks "
                                      f"{questions.NONE}")
        held = questions.NONE
    elif held is None:
        held = questions.ALL
    offered = choices.parse(options)
    given = [str(one) for one in see]
    carried = (() if tags is None else tagging.parse(tags) if isinstance(tags, str)
               else tagging.checked(tags))

    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = home.project if slug is None else f"{home.project}/{slug}"
    again = f"moxi rounds ask {name} TEXT --from PTR"
    # One time for the event and for the question, so the two never differ by a second.
    at = log.stamp() if at is None else at
    looked: dict[int, _InBuild] = {}

    def in_build(view) -> _InBuild:
        # One reading of git for one reading of the log: the gate and the event agree.
        if id(view) not in looked:
            looked[id(view)] = _in_build(view.state, build, name=name, again=again)
        return looked[id(view)]

    def has_an_origin(view):
        if build is not None:
            return in_build(view).unmet
        if record is not None:
            return pointers.unmet(record, f"moxi rounds ask {name} TEXT --record PTR")
        if origin is None:
            return Unmet(
                "a question says where it came from; PTR below is one token: "
                f"{pointers.SHAPES}. A section of the round's design is "
                "file:design.md#<anchor>. For a question that is the operator's own, "
                "give --record PTR in place of --from", again)
        if pointers.shape(origin) is None:
            return Unmet(f"{origin!r} is not a pointer to where the question came "
                         f"from; PTR below is one token: {pointers.SHAPES}", again)
        return None

    def names_stages_of_the_round(view):
        missing = questions.unrecorded(held, view.state)
        if not missing:
            return None
        return Unmet(f"{', '.join(missing)} is not a stage of {name}: "
                     f"{questions.stages_said(view.state)}",
                     f"{again} --blocks LIST|{questions.NONE}")

    def offers_two_to_four(view):
        if not offered:
            return None
        return choices.how_many(len(offered), f"{again} --option K=TEXT --option "
                                              "K=TEXT")

    def references_are_pointers(view):
        return questions.references_unmet(given, (), f"{again} --see PTR")

    found: dict[str, dict] = {}
    where_log = write.ROUND if slug is not None else write.PROJECT

    def make_put_entry(question_id: str) -> write.Entry:
        def unwritten(_entry, exc):
            _logger.warning("%s %s: who it was put to is not recorded: %s", name,
                            question_id, getattr(exc, "reason", exc))
        return write.Entry("question.put", {"id": question_id, "record": origin,
                                            "to": [str(one) for one in to]},
                           log=where_log, on_error=unwritten)

    def already(view) -> list[write.Entry] | None:
        events = view.events if slug is not None else view.project_events
        for event in events:
            if (event.get("type") == "question.asked" and event.get("from") == origin
                    and event.get("text") == text and "record" not in event):
                found["event"] = event
                put = any(one.get("type") == "question.put"
                          and one.get("id") == event.get("id")
                          and one.get("record") == origin for one in events)
                return [] if to is None or put else [make_put_entry(str(event["id"]))]
        return None

    def asked(view, result):
        if once and origin is not None:
            again = already(view)
            if again is not None:
                return again
        mine = view.state if slug is not None else view.project_state
        came = in_build(view) if build is not None else None
        fields = {"id": questions.next_id("Q" if slug is not None else "P", mine),
                  "text": text, "from": (came.origin if came is not None else
                                         record if record is not None else origin),
                  "blocks": questions.stored(held), "state": questions.OPEN,
                  "asked_by": by, "asked_at": at}
        if record is not None:
            fields["record"] = record
        if came is not None:
            fields["builder"] = came.builder
        if offered:
            fields["options"] = dict(offered)
        if given:
            fields["see"] = list(pointers.added(given))
        if carried:
            fields["tags"] = list(carried)
        entry = write.Entry("question.asked", fields, log=where_log)
        if to is None or origin is None or record is not None or build is not None:
            return entry
        return [entry, make_put_entry(fields["id"])]

    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=[ending.takes_new_work(name, "a new question"),
                                      has_an_origin, names_stages_of_the_round,
                                      offers_two_to_four, references_are_pointers],
                               event=asked, wait_s=wait_s, at=at)
    except NoLog:
        # Only a round's log can be missing here: a project's reads as empty.
        raise NoRound(name) from None
    event = found.get("event") or written.events[0]
    return Asked(id=event["id"], name=name, text=event["text"], blocks=held,
                 origin=event["from"], event=event, failed=written.failed,
                 options=tuple(event.get("options", {}).items()),
                 builder=event.get("builder"), by=event["asked_by"],
                 see=tuple(event.get("see") or ()), tags=tagging.of(event))


@dataclass(frozen=True)
class _InBuild:
    """What the build a question came up in gives it: the `origin` and the `builder`,
    or the `unmet` condition when it can give none."""

    unmet: Unmet | None = None
    origin: str | None = None
    builder: str | None = None


def not_a_decision(text: str, target: str) -> None:
    """Refuse `text` when it is a decision's id: a decision's options are `accept` and
    `reject`, and no question is asked or changed under its id."""
    if decisions.KEY.fullmatch(text.strip()):
        raise BadArgument(
            f"{text.strip()} is a decision of a report: its options are "
            f"{decisions.ACCEPT} and {decisions.REJECT}, and they are not changed",
            f"rule it: moxi rounds rule {target} {text.strip()}={decisions.ACCEPT}|"
            f"{decisions.REJECT} --record PTR")


def _in_build(state, stage: str, *, name: str, again: str) -> _InBuild:
    """The origin and builder of a question that came up in the open build of
    `stage`: the stage and its branch's tip read from git now, and its current builder
    record."""
    later = f"{again}, naming the build in the sentence"
    if stages.find(state, stage) is None:
        return _InBuild(Unmet(f"{stage} is not a stage of {name}: "
                              f"{questions.stages_said(state)}",
                              f"moxi rounds show {name}"))
    found = builds.current(state, stage)
    if found is None or stages.build_of(state, stage) != stages.BUILDING:
        return _InBuild(Unmet(f"{stage} of {name} has no open build for the question "
                              "to have come up in; one that came up in a build that "
                              "has ended is asked with --from", later))
    try:
        _repo, root = folders.root(found.repo)
        tip = Git(root).branch(found.branch)
    except RoundsError as exc:
        return _InBuild(Unmet(exc.reason, exc.fix or later))
    if tip is None:
        return _InBuild(Unmet(f"the branch {found.branch} of the build of {stage} is not "
                              f"in {found.repo}, so the tip the question came up at "
                              "can't be read", later))
    return _InBuild(origin=pointers.build_origin(stage, tip),
                    builder=step_workers.build_worker(state, found).builder)


__all__ = ["Asked", "ask", "not_a_decision"]
