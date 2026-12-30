"""Waiting items: work a build's verification can't finish without the operator, such
as a check on the operator's phone.

A report of a build lists each as a `[[wait]]`. When its verdict is recorded, each is an
open waiting item of the round at once, keyed `B2.W1` outside the report: its stage, its
sentence, the report that declared it and who wrote that report. No later verb picks
it up. The verdict's event is the whole of it.

A waiting item does not hold a stage or the finish of a build, but for the fix a
rejected decision owes, `B<n>.M<k>`, which finish's gate 2 holds the build for while
the build is open (`finish_gates`). A `wait` answer to a stage's done-when line is one
more item, `B<n>.W<k>`, whether the checker gave it (`done_when.fields`) or the lead
did, where the step that would answer the line is skipped or absent
(`done_when.answer`). It holds the round's close, and it is listed among what waits on
the operator, until it is marked done with a pointer to the report, commit or message
that shows it done:

    moxi rounds mark ROUND B2.W1 --done --record PTR

`done(...)` appends that mark, one `wait.marked` event: the item's key, the state
`done` and the pointer. A mark run again for an item already done finds it and writes
nothing, so a mark stopped after its append is simply run again.

**Ids.** A report of a build restates its lists in full, so a later report of the same
build may list a waiting item an earlier one declared: the same id with the same
sentence names the same item, and adds no second one. A new item takes an id that no
earlier report of its stage used, a dropped build's included, as a new finding does.
An item keeps its key when its build is dropped: what waits on the operator still does.

**Misfiled.** A waiting item is work only the operator can do. An agent's own owed
work is a finding, fixed before the build finishes, so a report that files it as a
waiting item filed it wrongly. Once that report's build has ended, the lead repairs it:

    moxi rounds mark ROUND B2.W1 --misfiled --record PTR

`misfile(...)` appends one `wait.misfiled` event: the item's key and the pointer to where
the lead wrote why. The item stays open and still holds the round's close until it is
marked done, but it is agents' work from then on: every reader of what waits on the
operator lists it apart, never among the operator's jobs, and `show` and the round note
say `misfiled: agents' work` on it. A wait a report declared, of a build still open,
is refused: that build's own check fixes its report. One the lead's answer recorded,
which no report declared, may be marked while the build is open, since no report could
fix it. A mark run again for an item already misfiled finds it and writes nothing.

**The pointer** that shows an item done is one of the five shapes, or the id of a
commit (7 to 40 hex digits) that the repo of its stage's build holds; the mark records
that commit's whole id.

**A rejected decision** owes a fix, so it is a waiting item too, `B2.M1 rejected: fix
owed`, from the ruling that rejects it until a mark after that ruling names the fix. A
rejection that is taken back or replaced by an acceptance owes nothing.

Nothing here reads a file, the config or git, except `done`, which writes the round's
log and reads git for a commit given as the pointer.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass

from moxi import times

from . import builds, decisions, ending, findings, folders, pointers, write
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, NoRound, RoundsError, Unmet
from .gitreads import Git

#: The event of a mark of a waiting item.
MARKED = "wait.marked"
#: The event of the lead's repair of a waiting item that is agents' work.
MISFILED = "wait.misfiled"
#: The note a verdict prints under a report that lists a waiting item.
NOTE = "A wait is work only the user can do. An agent's own work is a finding."
#: What a misfiled item is said to be, wherever it is shown.
AGENTS_WORK = "misfiled: agents' work"
#: The states a waiting item is in.
OPEN = "open"
DONE = "done"

#: A commit given as the pointer that shows an item done.
COMMIT = re.compile(r"[0-9a-fA-F]{7,40}")

#: A waiting item's key: `B2.W1` for one a report declared, `B2.M1` for the fix a
#: rejected decision owes.
KEY = re.compile(r"(B[1-9][0-9]*)\.([WM][1-9][0-9]*)")


@dataclass(frozen=True)
class Wait:
    """One waiting item of a round: its `stage` and `id`, its sentence, the report
    that declared it (`report`, `by` its author, `raised` the line of its verdict and
    `at` when that was recorded), its `state`, and once done the mark's pointer
    (`record`), who marked it (`done_by`), when (`done_at`) and its line
    (`set_by`). Once the lead marked it agents' work, `misfiled` is that mark's
    pointer, with who marked it (`misfiled_by`) and when (`misfiled_at`). A done-when
    wait holds what it waits for in words, `until`; None for any other."""

    stage: str
    id: str
    text: str
    report: str | None
    by: str | None
    raised: int
    at: str
    state: str = OPEN
    record: str | None = None
    done_by: str | None = None
    done_at: str | None = None
    set_by: int | None = None
    misfiled: str | None = None
    misfiled_by: str | None = None
    misfiled_at: str | None = None
    until: str | None = None

    @property
    def key(self) -> str:
        """Its key outside the report: `B2.W1`."""
        return f"{self.stage}.{self.id}"

    @property
    def open(self) -> bool:
        return self.state == OPEN

    def data(self) -> dict:
        return {"id": self.key, "stage": self.stage, "text": self.text,
                "state": self.state, "report": self.report, "by": self.by,
                "at": self.at, "raised": self.raised, "record": self.record,
                "done_by": self.done_by, "done_at": self.done_at,
                "set_by": self.set_by, "misfiled": self.misfiled,
                "misfiled_by": self.misfiled_by, "misfiled_at": self.misfiled_at}


def of_round(state: states.State) -> tuple[Wait, ...]:
    """Every waiting item of the round `state` is of, in the order declared, as the
    marks left each."""
    found: dict[str, Wait] = {}
    for event in states.with_rereads(state):
        if event.get("type") == "verdict.recorded":
            stage = event.get("stage")
            listed = event.get("waits")
            said = event.get("done_when")
            said = said if isinstance(said, dict) else {}
            for one in listed if isinstance(listed, list) else ():
                if not (isinstance(stage, str) and isinstance(one, dict)
                        and isinstance(one.get("id"), str)):
                    continue
                key = f"{stage}.{one['id']}"
                until = said.get("until") if said.get("wait") == one["id"] else None
                found.setdefault(key, Wait(
                    stage=stage, id=one["id"], text=str(one.get("text")),
                    report=event.get("report"), by=event.get("by"),
                    raised=event["n"], at=event["at"],
                    until=until if isinstance(until, str) else None))
        elif event.get("type") == "done_when.answered":
            stage = event.get("stage")
            wait = event.get("wait")
            if isinstance(stage, str) and isinstance(wait, str):
                key = f"{stage}.{wait}"
                found.setdefault(key, Wait(
                    stage=stage, id=wait, text=str(event.get("until") or ""),
                    report=None, by=event.get("actor"), raised=event["n"],
                    at=event["at"], until=str(event.get("until") or "")))
        elif event.get("type") == MARKED and event.get("id") in found:
            was = found[event["id"]]
            if was.open and event.get("state") == DONE:
                found[event["id"]] = Wait(
                    **{**was.__dict__, "state": DONE, "record": event.get("record"),
                       "done_by": event.get("actor"), "done_at": event.get("at"),
                       "set_by": event.get("n")})
        elif event.get("type") == MISFILED and event.get("id") in found:
            was = found[event["id"]]
            if was.misfiled is None:
                found[event["id"]] = Wait(
                    **{**was.__dict__, "misfiled": event.get("record"),
                       "misfiled_by": event.get("actor"),
                       "misfiled_at": event.get("at")})
    for decision in decisions.of_round(state):
        if decision.chose != decisions.REJECT or decision.ruled is None:
            continue
        # The fix is owed from the ruling that stands: a mark made before it, of a
        # ruling since replaced, does not end it.
        mark = next((event for event in reversed(state.history)
                     if event.get("type") == MARKED and event.get("id") == decision.key
                     and event.get("state") == DONE
                     and event.get("n", 0) > decision.ruled), None)
        owed = Wait(stage=decision.stage, id=decision.id,
                    text=f"{decision.key} rejected: fix owed", report=None,
                    by=decision.ruled_by, raised=decision.ruled, at=decision.ruled_at)
        found[decision.key] = owed if mark is None else Wait(
            **{**owed.__dict__, "state": DONE, "record": mark.get("record"),
               "done_by": mark.get("actor"), "done_at": mark.get("at"),
               "set_by": mark.get("n")})
    return tuple(found.values())


def of_build(state: states.State, build: builds.Build) -> tuple[Wait, ...]:
    """The waiting items the reports of `build` declared, in the order declared."""
    reports = {one.n for one in findings.verdicts_of(state, build)}
    return tuple(one for one in of_round(state)
                 if one.report is not None and one.raised in reports)


def open_of(state: states.State) -> tuple[Wait, ...]:
    """The waiting items of the round that are still open, in the order declared."""
    return tuple(one for one in of_round(state) if one.open)


#: What `until_of` names a round with where none is given: the index keeps the wait's
#: `until` as read with no round, a stage named alone of `{round}`.
ANY_ROUND = "{round}"


def until_of(one: Wait, round_name: str | None = None) -> str | None:
    """What the done-when wait `one` waits for as a wait code can read
    (`reaching.parse`), a span counted from when it was recorded and a stage named
    alone of `round_name` (`ANY_ROUND` where None); None for a wait that is no
    done-when wait, or one whose `until` code can't read."""
    from . import reaching

    if not one.until:
        return None
    try:
        recorded_s = times.read_local(one.at)
    except (TypeError, ValueError):
        return None
    try:
        return reaching.parse(one.until, round_name=round_name or ANY_ROUND,
                              now_s=recorded_s)
    except BadArgument:
        return None


def items(state: states.State) -> Iterator[tuple[str, Mapping]]:
    """The open waiting items of `state`, each as `(key, body)` for the index: the
    stage, the sentence, the report that declared it, its author and when it was
    recorded, for one marked agents' work the pointer of that mark, `misfiled`, and
    for a done-when wait whose `until` code can read, that wait, `until`
    (`until_of`), so the look finds the rounds such waits stand in with one query."""
    for one in open_of(state):
        body = {"stage": one.stage, "text": one.text, "report": one.report,
                "by": one.by, "at": one.at}
        if one.misfiled is not None:
            body["misfiled"] = one.misfiled
        until = until_of(one)
        if until is not None:
            body["until"] = until
        yield one.key, body


def is_job(item_id: str) -> bool:
    """Whether a waiting item's id is a job for the operator (`B1.W1`), not the fix a
    rejected decision owes (`B1.M1`), which is the lead's."""
    found = KEY.fullmatch(str(item_id))
    return found is not None and found.group(2).startswith("W")


def is_misfiled(one: Mapping) -> bool:
    """Whether a waiting item, as its data or index body gives it, is marked agents'
    work."""
    return one.get("misfiled") is not None


def origin_line(one: Mapping, *, format_times: bool = False) -> str:
    """Where a waiting item, as its data gives it, came from: `from: report.md   by:
    critic   at: TIME`. A fix owed on a rejected decision came from a ruling, not a
    report, so its line has no `from:`."""
    said = [] if one.get("report") is None else [f"from: {one['report']}"]
    at = times.moment(one.get("at")) if format_times else one.get("at")
    return "   ".join([*said, f"by: {one.get('by')}", f"at: {at}"])  # noqa: MX7 -- generated notes keep UTC ISO


def mark_line(name: str, key: str) -> str:
    """The command that marks a waiting item done."""
    return f"moxi rounds mark {name} {key} --done --record PTR"


@dataclass(frozen=True)
class Done:
    """A waiting item after its mark: the round's `name`, the item as the log now gives
    it, and the `event` written, None when the item was done already and nothing was
    written (`found`). `failed` pairs each after-append callback that raised with what
    it raised."""

    name: str
    wait: Wait
    event: dict | None
    found: bool = False
    failed: tuple[tuple[Callable, Exception], ...] = ()


def done(target: str, key: str, *, record: str | None, by: str, settings=None,
         wait_s: float = write.WAIT_S, at: str | None = None) -> Done:
    """Mark the waiting item `key`, `B<n>.W<k>`, of the round `target` done, with
    `record` the pointer to what shows it done.

    Raises `BadArgument` for a key that can't be one; `UnknownProject`, `NoFolder` or
    `NoRound` for a round that can't be found; and `Refused` when the round has ended,
    it holds no such waiting item, or the pointer is missing or has no known shape. A
    refusal leaves the log as it was. An item done already is returned with `found`
    set, and nothing is written."""
    if KEY.fullmatch(key or "") is None:
        raise BadArgument(f"{key!r} is not the key of a waiting item",
                          "name the waiting item as show lists it: B<n>.W<k>, or "
                          "B<n>.M<k> for a rejected decision's fix")
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    again = mark_line(name, key)

    def find(view) -> Wait | None:
        return next((one for one in of_round(view.state) if one.key == key), None)

    def held(view):
        if find(view) is None:
            return Unmet(f"{name} holds no waiting item {key}",
                         f"moxi rounds show {name}")
        return None

    def has_a_pointer(view):
        if record is None:
            return Unmet("a waiting item is marked done with a pointer to the report, "
                         f"commit or message that shows it done; PTR below is one "
                         f"token: {pointers.SHAPES}, or a commit's id", again)
        if COMMIT.fullmatch(record):
            whole = _commit(view.state, key, record)
            return whole if isinstance(whole, Unmet) else None
        return pointers.unmet(record, again, names="what shows it done")

    def marked(view, result):
        if not find(view).open:
            return None
        pointer = record
        if COMMIT.fullmatch(record):
            pointer = _commit(view.state, key, record)
        return write.Entry(MARKED, {"id": key, "state": DONE, "record": pointer})

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark"), held, has_a_pointer],
            event=marked, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = next(one for one in of_round(states.fold(written.round_events))
                 if one.key == key)
    if not written.events:
        return Done(name=name, wait=after, event=None, found=True, failed=written.failed)
    return Done(name=name, wait=after, event=written.events[0], failed=written.failed)


def misfile(target: str, key: str, *, record: str | None, by: str, settings=None,
            wait_s: float = write.WAIT_S, at: str | None = None) -> Done:
    """Mark the waiting item `key`, `B<n>.W<k>`, of the round `target` agents' work,
    with `record` the pointer to where the lead wrote why.

    Raises `BadArgument` for a key that is not a report's waiting item (a rejected
    decision's fix, `B<n>.M<k>`, is agents' work already); `UnknownProject`, `NoFolder`
    or `NoRound` for a round that can't be found; and `Refused` when the round has
    ended, it holds no such item, the item is done, the build whose report declared it
    is still open, or the pointer is missing or has no known shape. A refusal leaves
    the log as it was. An item misfiled already is returned with `found` set, and
    nothing is written."""
    found_key = KEY.fullmatch(key or "")
    if found_key is None or not found_key.group(2).startswith("W"):
        raise BadArgument(f"{key!r} is not the key of a report's waiting item",
                          "name the waiting item as show lists it, B<n>.W<k>; a "
                          "rejected decision's fix, B<n>.M<k>, is agents' work already")
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    again = f"moxi rounds mark {name} {key} --misfiled --record PTR"

    def find(view) -> Wait | None:
        return next((one for one in of_round(view.state) if one.key == key), None)

    def held(view):
        if find(view) is None:
            return Unmet(f"{name} holds no waiting item {key}",
                         f"moxi rounds show {name}")
        return None

    def is_open(view):
        one = find(view)
        if one is None or one.open:
            return None
        return Unmet(f"{key} is done already, so it waits on no one and there is "
                     "nothing to repair", f"moxi rounds show {name}")

    def build_ended(view):
        one = find(view)
        if one is None:
            return None
        build = _declared_by(view.state, one)
        if build is None or build.ended is not None:
            return None
        return Unmet(f"{key} is a waiting item of {one.stage}'s open build, whose own "
                     "check fixes its report: there, an agent's own work is a finding; "
                     "a waiting item is marked misfiled only once its build has ended",
                     f"moxi rounds show {name}")

    def has_a_pointer(view):
        if record is None:
            return Unmet("a waiting item is marked misfiled with a pointer to where "
                         f"the lead wrote why; PTR below is one token: "
                         f"{pointers.SHAPES}", again)
        return pointers.unmet(record, again, names="where the lead wrote why")

    def marked(view, result):
        if find(view).misfiled is not None:
            return None
        return write.Entry(MISFILED, {"id": key, "record": record})

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a mark"), held, is_open, build_ended,
                   has_a_pointer],
            event=marked, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = next(one for one in of_round(states.fold(written.round_events))
                 if one.key == key)
    if not written.events:
        return Done(name=name, wait=after, event=None, found=True, failed=written.failed)
    return Done(name=name, wait=after, event=written.events[0], failed=written.failed)


def _declared_by(state: states.State, one: Wait) -> builds.Build | None:
    """The build whose report declared the waiting item `one`, None for one no report
    declared."""
    if one.report is None:
        return None
    return next((build for build in builds.builds(state) if build.stage == one.stage
                 and any(verdict.n == one.raised
                         for verdict in findings.verdicts_of(state, build))), None)


def _commit(state: states.State, key: str, given: str) -> str | Unmet:
    """The whole id of the commit `given` names in the repo of the build of the stage
    of the item `key`, or what is unmet when that repo holds no such one commit."""
    stage = key.split(".", 1)[0]
    build = builds.current(state, stage)
    if build is None:
        return Unmet(f"{stage} has no build, so there is no repo to find the commit "
                     f"{given} in", "give a pointer to what shows the item done")
    try:
        _key, root = folders.root(build.repo)
        whole = Git(root).commit_of(given)
    except RoundsError as exc:
        return Unmet(exc.reason, exc.fix or "give a pointer to what shows it done")
    if whole is None:
        return Unmet(f"{given} names no one commit that {build.repo} holds",
                     "give the id of the commit that shows the item done, as git log "
                     "prints it")
    return whole


__all__ = ["MARKED", "MISFILED", "NOTE", "AGENTS_WORK", "OPEN", "DONE", "COMMIT", "KEY",
           "ANY_ROUND", "Wait", "of_round", "of_build", "open_of", "items", "is_misfiled",
           "is_job", "origin_line", "mark_line", "Done", "done", "misfile", "until_of"]
