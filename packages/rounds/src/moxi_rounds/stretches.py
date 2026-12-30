"""The stretches of a build's time: what a build was doing at every moment from its
commission to its end, worked out from its round's log alone.

**One stretch at a time.** A build is in exactly one of `STEPS` at every moment, and only
a record of its own round's log moves it (`of_build`):

- its commission: `TO_BUILD`;
- its builder's claim: `FIXING` where something had sent it back and nothing answered
  that yet, or where it was being fixed already, else `BUILDING`;
- a hand-in that says done, while it is `TO_BUILD`, `BUILDING`, `TO_FIX` or `FIXING`:
  where it stands;
- a claim in any other role: `CHECKING`;
- a skip of a step or its take-back, outside the queue and while waiting or checking:
  where it stands;
- a report on the build or on its rendered pages: where it stands;
- a run of the project's check that begins while it is `TO_CHECK`, `TO_FIX` or
  `MERGING` out of the queue: `CHECKING`; one that ends, unless it is `TO_BUILD`,
  `BUILDING` or `FIXING`: where it stands. A run is recorded when it ends, so it began
  its `duration_s` earlier; one with no duration has no beginning;
- a join of the merge queue: `MERGING`, and until it leaves the queue only a leave, an
  ejection and its end move it;
- a leave of the queue: where it stands; an ejection: `TO_FIX`;
- a landing, a finish, a drop of it or of its round, and, as `build_count.builds_of` ends
  a build, its round's close and a new commission of its stage: its end.

**Where it stands** is the first that holds: `CHECKING`, while a claim in another role
has no report yet or a run is going; `TO_FIX`, while something that sent it back is not
answered; `MERGING`, while nothing is owed before its merge; `TO_CHECK`. A builder's claim
and a join end every such claim.

**What sends it back** is a report, the newest of its kind, that does so, the run that
counts when it failed, and an ejection. A skipped step's failure is ignored while the
skip stands. A builder's claim and a hand-in that says done answer all of them; a later
run that passes answers a failed run and an ejection.

**The run that counts** is the newest one at the commit that the newest hand-in or report
names, or later than both. A builder's claim, an ejection and a leave for any reason but
by hand end what the runs before them said. A run that was cut (`checking.is_cut`), a read
of CI that is neither green nor red and a run of a batch of the queue give no answer.

**What is owed before the merge** has three kinds (`KINDS`). For a completed wait, each
counts where the flow has the step (`Flow.needs`) and no skip of it stands:

- `CHECK`: owed unless the run that counts passed;
- `REPORT`: owed with no report, or one whose answer is on record; not owed after one
  that passed; left open by the log once the builder claimed the build after that;
- `PICTURES`: owed while the newest set of pictures lists a page, or one it couldn't
  take, and no judge has reported since; not owed after a judge's report that passed or
  an empty set with no open render finding, until the builder claims the build again;
  else left open.

A wait (`TO_CHECK` or `MERGING` out of the queue) is named by what is owed. What the log
leaves open was owed where the record that ended the wait is of that kind: a claim or a
report of the checker for `REPORT`; a set of pictures, a claim or a report of the judge
for `PICTURES`. For the wait going on now the board's steps say all that is owed
(`owed_now`).
A set and a report end the wait before them, so two parts of one wait can have different
names; neighbours with one name are one stretch.

**What an ended stretch is called** (`Stretch.part`) is its step while the log has both
its ends, else one of `UNSURE`, which count in no usual time: `NOT_RECORDED`, a
`TO_BUILD` ended by anything but a builder's claim; `BUILT_AND_CHECKED`, a `BUILDING`
ended by a report nobody claimed the work for; `FIXED_OR_WAITING`, a `TO_FIX` or `FIXING`
ended by anything but a builder's claim or a hand-in; `WAITED_AND_CHECKED`, a `TO_CHECK`
ended by a report nobody claimed the work for.

The log's order decides what came first: a record written with an earlier time than the
one before it counts at that one's time. Nothing here reads a file, git or a clock.
"""

from __future__ import annotations

import bisect
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from . import corrections, findings, flows, log, report_block, usual_time

#: The steps a build is in, one at a time.
TO_BUILD = "to-build"
BUILDING = "building"
TO_CHECK = "to-check"
CHECKING = "checking"
TO_FIX = "to-fix"
FIXING = "fixing"
MERGING = "merging"
STEPS = (TO_BUILD, BUILDING, TO_CHECK, CHECKING, TO_FIX, FIXING, MERGING)

#: What an ended stretch is called where the log lacks one of its ends.
NOT_RECORDED = "not recorded"
BUILT_AND_CHECKED = "being built and checked"
FIXED_OR_WAITING = "being fixed or waiting for its check"
WAITED_AND_CHECKED = "waiting and being checked"
UNSURE = (NOT_RECORDED, BUILT_AND_CHECKED, FIXED_OR_WAITING, WAITED_AND_CHECKED)

#: What may be owed before a build's merge.
CHECK = "check"
REPORT = "report"
PICTURES = "pictures"
KINDS = (CHECK, REPORT, PICTURES)
#: The flow's step that asks for each kind.
STEP_OF = {CHECK: "check", REPORT: "verify-build", PICTURES: "render"}
_KIND_OF = {step: kind for kind, step in STEP_OF.items()}

#: What last sent a build back: its check (a run or a report), or the merge queue.
BY_CHECK = "check"
BY_MERGE = "merge"

#: The records that end a build of their stage, and those that end every open one.
_ENDS = frozenset({"queue.landed", "finish.done", "build.dropped"})
_ROUND_ENDS = frozenset({"round.closed", "round.dropped"})

#: A wait out of the queue, before what is owed names it.
_WAIT = "wait"
#: What ended a stretch, where its name depends on it.
_CLAIMED, _HANDED_IN, _REPORTED, _SKIPPED, _OTHER = (
    "claimed", "handed in", "reported", "skipped", "other")


@dataclass(frozen=True)
class Flow:
    """What of a round's flow a build's stretches depend on: the kinds of `KINDS` that
    may be owed (`needs`), and the roles of its builder, its checker and the judge of its
    pictures."""

    needs: frozenset[str] = frozenset(KINDS)
    builder: str = usual_time.BUILDER
    checker: str = "checker"
    judge: str = "judge"


@dataclass(frozen=True)
class BuildHistory:
    """A build's records and the flow and skips in effect at its commission."""

    events: tuple[Mapping, ...]
    flow: Flow = Flow()
    skipped: Mapping[str, str] | None = None


@dataclass(frozen=True)
class Stretch:
    """One stretch: its `part`, one of `STEPS` or of `UNSURE`, and its two ends as the
    log writes a time, `to_at` None for the one going on."""

    part: str
    from_at: str
    to_at: str | None


@dataclass(frozen=True)
class Stretches:
    """A build's stretches, oldest first, with no gap and no overlap, and what last sent
    it back (`failed`, `BY_CHECK` or `BY_MERGE`) while it is to be fixed or being fixed,
    else None. `first_claim_at` is the first claim in the builder role, if recorded."""

    parts: tuple[Stretch, ...]
    failed: str | None = None
    first_claim_at: str | None = None

    @property
    def now(self) -> Stretch | None:
        """The stretch going on; None for a build that ended."""
        last = self.parts[-1] if self.parts else None
        return last if last is not None and last.to_at is None else None


def _flow_of(entries: Sequence[Mapping]) -> Flow:
    def by(step: str, default: str) -> str:
        found = (flows.entry_of(entries, step) or {}).get("by")
        return found if isinstance(found, str) and found else default

    return Flow(needs=frozenset(kind for kind, step in STEP_OF.items()
                                if flows.has(entries, step)),
                builder=usual_time.builder_role(entries),
                checker=by(STEP_OF[REPORT], Flow.checker),
                judge=by(STEP_OF[PICTURES], Flow.judge))


def _flow_change(event: Mapping) -> Flow | None:
    kind = event.get("type")
    moved = kind in ("round.opened", "flow.changed") or (
        kind == "ruling.recorded" and (event.get("rules") or "").startswith(corrections.FLOW))
    entries = event.get("steps")
    if moved and isinstance(event.get("flow"), str) and isinstance(entries, list):
        return _flow_of(entries)
    return None


def _skip_of(event: Mapping) -> tuple[str, str] | None:
    """The stage and kind a ruling skips, where it skips something owed before a merge."""
    rules = event.get("rules") or ""
    if not rules.startswith(corrections.SKIP):
        return None
    step, _, stage = rules[len(corrections.SKIP):].partition(":")
    kind = _KIND_OF.get(step)
    return (stage, kind) if stage and kind is not None else None


def _record_skip(skipped: dict[str, str], event: Mapping, kind: str | None) -> None:
    if kind is not None:
        skipped[kind] = event["id"]
    elif (revoked := event.get("revokes")) is not None:
        for step, ruling in tuple(skipped.items()):
            if ruling == revoked:
                del skipped[step]


def by_build(history: Iterable[Mapping]) -> dict[int, BuildHistory]:
    """The events of each build of a round's log, by the line of its commission: from its
    commission to the record that ends it, or to the log's end."""
    found: dict[int, tuple[list[Mapping], Flow, dict[str, str]]] = {}
    open_by_stage: dict[str, list[Mapping]] = {}
    flow = Flow()
    skipped: dict[str, dict[str, str]] = {}
    skip_stages: dict[str, str] = {}
    for event in history:
        kind, stage = event.get("type"), event.get("stage")
        if kind in _ROUND_ENDS:
            for one in open_by_stage.values():
                one.append(event)
            break
        if (changed := _flow_change(event)) is not None:
            flow = changed
            for one in open_by_stage.values():
                one.append(event)
            continue
        if kind == "ruling.recorded":
            skip_kind = None
            if (skip := _skip_of(event)) is not None and isinstance(event.get("id"), str):
                stage, skip_kind = skip
                skip_stages[event["id"]] = stage
            elif (revokes := event.get("revokes")) in skip_stages:
                stage = skip_stages[revokes]
            if isinstance(stage, str):
                _record_skip(skipped.setdefault(stage, {}), event, skip_kind)
        elif kind == findings.MARKED and isinstance(event.get("id"), str):
            stage = event["id"].partition(".")[0]
        if not isinstance(stage, str):
            continue
        one = open_by_stage.get(stage)
        if one is not None:
            one.append(event)
        if kind == "build.commissioned":
            open_by_stage[stage] = [event]
            found[event["n"]] = (open_by_stage[stage], flow, dict(skipped.get(stage, {})))
        elif kind in _ENDS:
            open_by_stage.pop(stage, None)
    return {n: BuildHistory(tuple(events), initial_flow, initial_skips)
            for n, (events, initial_flow, initial_skips) in found.items()}


def of_build(history: BuildHistory, *, owed_now: Collection[str] | None = None) -> Stretches:
    """The stretches of a build as `by_build` gives it. `owed_now` names all the kinds
    that the board's steps say are owed now. With None, only the log is read. Raises
    `ValueError` for an event whose time does not read, except that a passing check
    with an unreadable time is left out."""
    walk = _Walk(history)
    return walk.stretches(owed_now)


class _Walk:
    """One pass over a build's records: the facts the log holds so far, the step the
    build is in, and the stretches that ended (`ended`, each `[step, from, to, what ended
    it]`, in seconds). A fact is kept with its place in the log, so the later of two is
    known."""

    def __init__(self, history: BuildHistory) -> None:
        self.flow = history.flow
        self.skipped = dict(history.skipped or {})
        self.ended: list[list] = []
        self.step, self.since = TO_BUILD, 0
        self.is_over = self.in_queue = False
        #: The newest builder's claim, and the newest record that answered what sent the
        #: build back.
        self.claimed = self.answered = -1
        self.first_claim_s: int | None = None
        self.readers: set[frozenset[str]] = set()
        self.going: set[int] = set()
        #: The newest report of each kind, `(place, whether it passed)`.
        self.reports: dict[str, tuple[int, bool]] = {}
        #: The newest set of pictures, `(place, whether it lists a page)`.
        self.pictures: tuple[int, bool] | None = None
        self.render_findings: dict[str, bool] = {}
        #: The runs that ended with an answer, `(place, commit, whether it passed)`.
        self.runs: list[tuple[int, object, bool]] = []
        #: The commit the newest hand-in or report names, with its place.
        self.named: tuple[int, object] = (-1, None)
        self.ejected: int | None = None
        self.fix_causes: list[tuple[int, str]] = []
        self._read(history.events)

    # -- the records, in order -----------------------------------------------------------

    def _read(self, events: Sequence[Mapping]) -> None:
        from . import ci_times, throughput  # they import the index

        at_s = 0
        records: list[tuple[int, int, Mapping]] = []
        begun: list[tuple[int, int]] = []
        for event in events:
            try:
                read = int(ci_times.when(event.get("at")).timestamp())
            except ValueError:
                if throughput.is_passing_check(event):
                    continue
                raise
            place = len(records)
            at_s = read if place == 0 else max(at_s, read)
            records.append((at_s, place, event))
            took_s = event.get("duration_s")
            if isinstance(took_s, (int, float)) and took_s > 0 and _run(event):
                began_s = max(records[0][0], int(at_s - took_s))
                # A run that began in the second of a record began after it.
                begun.append((began_s, place))
        # Each beginning goes before the first record of a later second, and before the
        # record of its own run.
        moments: list[tuple[int, float, int, Mapping | None]] = [
            (at, place, place, event) for at, place, event in records]
        times = [at for at, _place, _event in records]
        for began_s, place in begun:
            before = min(place, bisect.bisect_right(times, began_s))
            moments.append((began_s, before - 0.5, place, None))
        moments.sort(key=lambda one: one[:3])
        self.since = times[0] if times else 0
        for at, _order, place, event in moments:
            if self.is_over:
                break
            if event is None:
                self._run_began(at, place)
            elif place:
                self._record(at, place, event)

    def _record(self, at: int, place: int, event: Mapping) -> None:
        kind = event.get("type")
        if kind in _ENDS or kind in _ROUND_ENDS or kind == "build.commissioned":
            self._move(None, at, name=self._waited())
            self.is_over = True
        elif (flow := _flow_change(event)) is not None:
            self.flow = flow
        elif kind == "ruling.recorded":
            self._skip_changed(at, event)
        elif kind == "build.claimed":
            if event.get("role") == self.flow.builder:
                self._builder_claimed(at, place)
            else:
                self._reader_claimed(at, str(event.get("role")))
        elif kind == "build.handed_in":
            self._handed_in(at, place, event)
        elif kind == "verdict.recorded":
            self._reported(at, place, event)
        elif kind == findings.MARKED:
            id_ = event["id"].partition(".")[2]
            if id_ in self.render_findings:
                self.render_findings[id_] = event.get("state") == report_block.OPEN
        elif kind == "render.ran":
            self._pictured(at, place, event)
        elif kind == "queue.join":
            name = self._waited()
            self.readers.clear()
            self._move(MERGING, at, name=name)
            self.in_queue = True
        elif kind == "queue.left":
            self._left(at, event)
        elif kind == "queue.ejected":
            name = self._waited()
            self.in_queue = False
            self.runs.clear()
            self.ejected = place
            self._move(TO_FIX, at, name=name)
        elif _run(event):
            self._run_ended(at, place, event)

    def _skip_changed(self, at: int, event: Mapping) -> None:
        skip = _skip_of(event)
        kind = skip[1] if skip is not None else None
        name = self._waited()
        if self.step == _WAIT and kind in self.flow.needs and kind not in self.skipped:
            name = TO_CHECK
        before = set(self.skipped)
        _record_skip(self.skipped, event, kind)
        if (before != self.skipped.keys() and not self.in_queue
                and self.step not in (TO_BUILD, BUILDING, FIXING)):
            self._move(self._stands(), at, _SKIPPED, name=name)

    def _builder_claimed(self, at: int, place: int) -> None:
        if self.first_claim_s is None:
            self.first_claim_s = at
        name = self._waited()
        failures = self._failures()
        sent = self._sent_back(failures)
        self.claimed = self.answered = place
        self.readers.clear()
        self.runs.clear()
        if self.in_queue:
            return
        if sent is not None:
            self.fix_causes = failures
        fixes = sent is not None or self.step == FIXING
        self._move(FIXING if fixes else BUILDING, at, _CLAIMED, name=name)

    def _reader_claimed(self, at: int, role: str) -> None:
        kinds = frozenset(kind for kind, by in ((REPORT, self.flow.checker),
                                                (PICTURES, self.flow.judge))
                          if by == role and kind in self.flow.needs)
        name = self._waited(kinds)
        self.readers.add(kinds)
        if not self.in_queue:
            self._move(CHECKING, at, name=name)

    def _handed_in(self, at: int, place: int, event: Mapping) -> None:
        name, owed = self._waited(), self._owes_check()
        if event.get("tip"):
            self.named = (place, event["tip"])
        is_done = event.get("state") == "done"
        if is_done:
            self.answered = place
        if self.in_queue:
            return
        if is_done and self.step in (TO_BUILD, BUILDING, TO_FIX, FIXING):
            self._move(self._stands(), at, _HANDED_IN, name=name)
        elif self.step == _WAIT and self._owes_check() != owed:
            # It moves nothing, but a run at another commit counts no more, so what the
            # build waits for changes here.
            self._move(_WAIT, at, name=name)

    def _reported(self, at: int, place: int, event: Mapping) -> None:
        if event.get("kind") == "build":
            kind = REPORT
        elif event.get("kind") == "step" and event.get("step") == STEP_OF[PICTURES]:
            kind = PICTURES
        else:
            return
        if event.get("verdict") not in report_block.VERDICTS:
            return
        name = self._waited({kind})
        self.readers = {kinds for kinds in self.readers if kind not in kinds}
        self.reports[kind] = (place, event["verdict"] == report_block.PUBLISHABLE)
        if kind == PICTURES:
            for finding in event.get("findings") or ():
                if isinstance(id_ := finding.get("id"), str):
                    self.render_findings[id_] = finding.get("state") == report_block.OPEN
        if event.get("head"):
            self.named = (place, event["head"])
        if not self.in_queue:
            self._move(self._stands(), at, _REPORTED, name=name)

    def _pictured(self, at: int, place: int, event: Mapping) -> None:
        from . import render_step  # it imports the index

        if event.get(render_step.SHOT_AT) != render_step.AT_TIP:
            return
        lists = bool(event.get("pages") or event.get("missing"))
        if not (render_step.is_empty_set(event)
                or (lists and event.get("exit_code") == 0 and not event.get("problems"))):
            return
        name = self._waited({PICTURES})
        if lists or not any(self.render_findings.values()):
            self.pictures = (place, lists)
        if self.step == _WAIT:
            self._move(_WAIT, at, name=name)

    def _run_began(self, at: int, place: int) -> None:
        name = self._waited()
        self.going.add(place)
        if not self.in_queue and self.step in (_WAIT, TO_FIX):
            self._move(CHECKING, at, name=name)

    def _run_ended(self, at: int, place: int, event: Mapping) -> None:
        name = self._waited()
        self.going.discard(place)
        passed = _passed(event)
        if passed is not None:
            self.runs.append((place, event.get("commit"), passed))
            if passed:
                self.ejected = None
        if not self.in_queue and self.step not in (TO_BUILD, BUILDING, FIXING):
            self._move(self._stands(), at, name=name)

    def _left(self, at: int, event: Mapping) -> None:
        from . import queue_file  # it imports the index

        name = self._waited()
        self.in_queue = False
        if event.get("reason") != queue_file.BY_HAND:
            self.runs.clear()
        self._move(self._stands(), at, name=name)

    # -- what the facts say --------------------------------------------------------------

    def _run_that_counts(self) -> tuple[int, object, bool] | None:
        place, commit = self.named
        return next((one for one in reversed(self.runs)
                     if one[0] > place or one[1] == commit), None)

    def _owes_check(self) -> bool:
        run = self._run_that_counts()
        return run is None or not run[2]

    def _failures(self) -> list[tuple[int, str]]:
        """Each failure that neither a claim nor a hand-in has answered."""
        found = [(place, kind) for kind, (place, passed) in self.reports.items() if not passed]
        run = self._run_that_counts()
        if run is not None and not run[2]:
            found.append((run[0], CHECK))
        if self.ejected is not None:
            found.append((self.ejected, BY_MERGE))
        return [one for one in found if one[0] > self.answered]

    def _sent_back(self, failures: Iterable[tuple[int, str]]) -> str | None:
        """The latest of these failures whose step has no skip."""
        latest = max((one for one in failures if one[1] not in self.skipped), default=None)
        if latest is None:
            return None
        return BY_MERGE if latest[1] == BY_MERGE else BY_CHECK

    def _stands(self) -> str:
        if self.readers or self.going:
            return CHECKING
        return _WAIT if self._sent_back(self._failures()) is None else TO_FIX

    def _owes(self, kind: str) -> bool | None:
        """Whether `kind` is owed by the log; None where the log leaves it open."""
        if kind not in self.flow.needs or kind in self.skipped:
            return False
        if kind == CHECK:
            return self._owes_check()
        place, passed = self.reports.get(kind, (-1, False))
        if kind == REPORT:
            return True if not passed else None if place < self.claimed else False
        shot, lists = (-1, False) if self.pictures is None else self.pictures
        if (lists and shot > place) or any(self.render_findings.values()):
            return True
        is_judged = passed and place > self.claimed
        is_empty = self.pictures is not None and not lists and shot > self.claimed
        return False if is_judged or is_empty else None

    def _waited(self, asked: Collection[str] = ()) -> str | None:
        """The name of the wait the build is in, as the facts so far give it, where the
        record that ends it asks for the kinds `asked`; None while it is in none."""
        if self.step != _WAIT:
            return None
        for kind in KINDS:
            owed = self._owes(kind)
            if owed or (owed is None and kind in asked):
                return TO_CHECK
        return MERGING

    # -- the stretches -------------------------------------------------------------------

    def _move(self, step: str | None, at: int, by: str = _OTHER, *,
              name: str | None = None) -> None:
        """End the stretch the build is in at `at`, by a record of the sort `by`, and put
        the build in `step`, None at its end. `name` is the wait's (`_waited`), read
        before the record changed any fact."""
        if step == self.step and step != _WAIT:
            return
        self._cut(self.step if name is None else name, at, by, was_wait=name is not None)
        self.step, self.since = step, at

    def _cut(self, step: str, at: int, by: str, *, was_wait: bool) -> None:
        last = self.ended[-1] if self.ended else None
        if last is not None and _is_one(last, step):
            last[2:] = [at, by]
        elif at > self.since or not was_wait:
            self.ended.append([step, self.since, at, by])

    def stretches(self, owed_now: Collection[str] | None) -> Stretches:
        parts: list[Stretch] = []
        ended, since, step = self.ended, self.since, None
        if not self.is_over:
            step = self.step
            if step == _WAIT:
                if owed_now is None:
                    step = self._waited()
                else:
                    step = TO_CHECK if owed_now else MERGING
            if ended and _is_one(ended[-1], step):
                since, ended = ended[-1][1], ended[:-1]
        for found, from_s, to_s, by in ended:
            part = _called(found, by)
            if parts and parts[-1].part == part:
                parts[-1] = Stretch(part, parts[-1].from_at, log.stamp(to_s))
            else:
                parts.append(Stretch(part, log.stamp(from_s), log.stamp(to_s)))
        if step is not None:
            parts.append(Stretch(step, log.stamp(since), None))
        failed = None
        if step == TO_FIX:
            failed = self._sent_back(self._failures())
        elif step == FIXING:
            failed = self._sent_back(self.fix_causes)
        first_claim_at = None if self.first_claim_s is None else log.stamp(self.first_claim_s)
        return Stretches(tuple(parts), failed, first_claim_at)


def _is_one(last: Sequence, step: str) -> bool:
    """Whether the ended stretch `last` and a stretch of `step` right after it are one: a
    wait that a report ended is over, so what follows it is a stretch of its own."""
    return last[0] == step and not (step == TO_CHECK and last[3] == _REPORTED)


def _called(step: str, by: str) -> str:
    """What an ended stretch of `step` is called, by what ended it."""
    if step == TO_BUILD and by != _CLAIMED:
        return NOT_RECORDED
    if step == BUILDING and by == _REPORTED:
        return BUILT_AND_CHECKED
    if step in (TO_FIX, FIXING) and by not in (_CLAIMED, _HANDED_IN, _SKIPPED):
        return FIXED_OR_WAITING
    if step == TO_CHECK and by == _REPORTED:
        return WAITED_AND_CHECKED
    return step


def _run(event: Mapping) -> bool:
    """Whether `event` records that a run of the project's check ended, outside any batch
    of the merge queue."""
    from . import checking, ci  # they import the index

    if event.get("batch"):
        return False
    kind = event.get("type")
    return ((kind == checking.RAN and event.get("step") == checking.CHECK)
            or (kind == ci.READ and event.get("reading") in (ci.GREEN, ci.RED)))


def _passed(event: Mapping) -> bool | None:
    """Whether the run `event` records passed; None where it gives no answer."""
    from . import checking, ci  # they import the index

    if event.get("type") == checking.RAN:
        return None if checking.is_cut(event) else event.get("exit_code") == 0
    return event.get("reading") == ci.GREEN


__all__ = [
    # keep-sorted start
    "BUILDING",
    "BUILT_AND_CHECKED",
    "BY_CHECK",
    "BY_MERGE",
    "BuildHistory",
    "CHECK",
    "CHECKING",
    "FIXED_OR_WAITING",
    "FIXING",
    "Flow",
    "KINDS",
    "MERGING",
    "NOT_RECORDED",
    "PICTURES",
    "REPORT",
    "STEPS",
    "STEP_OF",
    "Stretch",
    "Stretches",
    "TO_BUILD",
    "TO_CHECK",
    "TO_FIX",
    "UNSURE",
    "WAITED_AND_CHECKED",
    "by_build",
    "of_build",
    # keep-sorted end
]
