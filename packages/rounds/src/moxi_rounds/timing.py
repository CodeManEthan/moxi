"""When each step of a round became due and when it was settled.

`of(state, every, seen)` gives each step `steps.of` read (`every`) its `Times`: `done_at`,
the moment the step last became settled, the `at` of the event that settled it or the
time of the git fact that did; and `from_at`, the moment it last became due. Where
rounds can name neither, the step has none. Times are written as the log writes `at`,
UTC to the second, and compare as text.

A step not due yet (or not built) has neither. A step that is ready or waits has its
`from_at` alone. A settled step has both, a skipped one only its `done_at`: the `at` of
the ruling that skips it. A step of the user's own has none.

- `design`: due from the go or opening; done at the first `design.frozen`.
- `verify-design`: due from the `design.frozen` of the version its verified standing's
  verdict read, else of the current version; done at what gave the current version its
  verified standing: the verdict, the lead's decision on a thread, or the freezing of a
  change of records only.
- the questions step, of the round or of a stage: while open, due from the oldest
  `asked_at` of the questions that hold it now. Settled, the questions that ever held
  it (of a stage, the ones whose `blocks` named it or `all` at some time) are read as
  spans from their asking to the change that closed them, overlapping spans joined;
  the last span gives its start and end.
- `commission` of a stage: due from the newest of `round.opened`, the done time of
  the round's `verify-design` (else `design`), the close of each question that held the
  stage, the `finish.done` of each stage it comes `after`, and the `build.dropped` of
  the stage's last dropped build; each no later than its done time. While it waits it
  is not due: what it waits for is what makes it due. Done at the open build's
  `build.commissioned`.
- `build`: due from the commission; done when the build's first commit past its base
  was committed: from git while the branch is read (`steps.Seen.first_commit_at`), else
  the newest `check.ran` or `finish.done` of the build that carries `first_commit_at`.
- `check`: due from the build's done time, or from the first commit after the newest
  run at another commit (`steps.Seen.check_from_at`). Done at the newest passing run
  at that head (the repo's
  check or CI's local part), or, where CI was read there, the later of that run and the
  newest `ci.read`.
- `verify-build`: due from the check's done time (the build's, where the stage has no
  check); done at the later of the newest publishable build verdict and the newest
  `finding.marked` of a finding that verdict left open.
- `finish`: due from `verify-build`'s done time (else the check's, else the build's);
  done at the build's `queue.landed` where there is one, else its `finish.done`.
- `ratify`: each decision that reached the target is a span from when it was
  declared or its stage finished, whichever is later, to its ruling or settlement.
  While ready, due from the oldest open one's start; settled, from the last joined
  span's start, done at the later of its end and the newest `finish.done`.
- `retro`: due from the newest `finish.done` or `build.dropped`; done at the retro's
  `verdict.recorded`.

Nothing here reads a file or git: the round's state and what the caller read of each
open build (`steps.Seen`) are the whole input.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from . import (builds, checking, ci, decisions, drift, findings, flows, questions,
               report_block, skips, stages, steps, versions, walks)
from . import state as states


@dataclass(frozen=True)
class Times:
    """When a step became due (`from_at`) and when it was settled (`done_at`), each
    None where rounds can't name it."""

    from_at: str | None = None
    done_at: str | None = None

    def data(self) -> dict:
        return {"from_at": self.from_at, "done_at": self.done_at}


NO_TIMES = Times()

_DONE = "finish.done"
_DROPPED = "build.dropped"
_LANDED = "queue.landed"
_MARKED = "finding.marked"


def _latest(*ats: str | None) -> str | None:
    found = [one for one in ats if one]
    return max(found) if found else None


def _earliest(*ats: str | None) -> str | None:
    found = [one for one in ats if one]
    return min(found) if found else None


def _last_span(spans: Iterable[tuple[str, str]]) -> tuple[str, str] | None:
    """The last of the spans once the overlapping ones are joined."""
    joined: list[list[str]] = []
    for start, end in sorted(spans):
        if joined and start <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], end)
        else:
            joined.append([start, end])
    return None if not joined else (joined[-1][0], joined[-1][1])


def _of_type(state: states.State) -> dict[object, list[dict]]:
    """The events of the history by type, each type's oldest first, in one pass."""
    found: dict[object, list[dict]] = {}
    for event in state.history:
        kind = event.get("type")
        try:
            found.setdefault(kind, []).append(event)
        except TypeError:  # equal to no type a reader asks after
            continue
    return found


class _Reading:
    """One round read for its steps' times, each step's worked out once."""

    def __init__(self, state: states.State, every: Iterable[steps.Step],
                 seen: Mapping | None, on_closed: Callable[[str], bool] | None):
        self.state = state
        self.seen = seen or {}
        self.on_closed = on_closed
        self.history = state.history
        self.ats = {event.get("n"): event.get("at") for event in self.history}
        self.by_key = {(one.step, one.stage): one for one in every}
        self.found: dict[tuple[str, str | None], Times] = {}

    # -- reading the log -----------------------------------------------------------------

    def _events(self, kind: str, stage: str | None = None, *,
                after: int = 0) -> list[dict]:
        """The events of the type `kind` after the line `after`, of `stage` where one
        is given, oldest first, from the events of each type, found in one pass over
        the history and kept beside the state while it holds that history."""
        return [event for event in self._of_type(kind) if event.get("n", 0) > after
                and (stage is None or event.get("stage") == stage)]

    def _first(self, kind: str) -> str | None:
        return next((event.get("at") for event in self._of_type(kind)), None)

    def _of_type(self, kind: str) -> list[dict]:
        try:
            return walks.kept(self.state, "of_type", _of_type).get(kind, [])
        except TypeError:  # a kind no event's type can equal as a key
            return [event for event in self.history if event.get("type") == kind]

    def _of_build(self, build: builds.Build, kind: str) -> list[dict]:
        return [event for event in self._events(kind, build.stage)
                if findings.within(self.state, build, event.get("n"))]

    def _finished_at(self, stage: str) -> str | None:
        """When the stage's newest finish was done."""
        found = self._events(_DONE, stage)
        return found[-1].get("at") if found else None

    # -- the steps -----------------------------------------------------------------------

    def times(self, step: str, stage: str | None) -> Times:
        key = (step, stage)
        if key not in self.found:
            one = self.by_key.get(key)
            self.found[key] = NO_TIMES if one is None else self._times(one)
        return self.found[key]

    def done(self, step: str, stage: str | None) -> str | None:
        return self.times(step, stage).done_at

    def _times(self, one: steps.Step) -> Times:
        if one.state == steps.SKIPPED:
            return Times(done_at=self._skipped_at(one))
        if one.state not in (steps.READY, steps.WAITING, steps.DONE):
            return NO_TIMES
        if one.entry is not None and flows.is_user_step(one.entry):
            return NO_TIMES
        row = _ROWS.get(one.step)
        if row is None:
            return NO_TIMES
        from_at, done_at = row(self, one)
        if one.state != steps.DONE:
            done_at = None
        elif from_at is not None and done_at is not None and from_at > done_at:
            from_at = None
        return Times(from_at, done_at)

    def _skipped_at(self, one: steps.Step) -> str | None:
        return next((skip.at for skip in reversed(skips.live(self.state))
                     if skip.step == one.step and skip.stage == one.stage), None)

    def design(self, _one: steps.Step):
        start = self._first("round.started") or self._first("round.opened")
        return start, self._first("design.frozen")

    def verify_design(self, _one: steps.Step):
        standing = versions.standing(self.state)
        current = versions.current(self.state)
        verified = standing.word in versions.VERIFIED
        read = (versions.find(self.state, standing.verdict.design)
                if verified and standing.verdict is not None
                and standing.verdict.design is not None else current)
        from_at = None if read is None else read.at
        if not verified:
            return from_at, None
        if standing.decision is not None:
            return from_at, standing.decision.at
        if standing.fold is not None:
            folded = versions.find(self.state, standing.fold)
            return from_at, None if folded is None else folded.at
        verdict = standing.verdict
        return from_at, None if verdict is None else self.ats.get(verdict.n)

    def _blocks_said(self) -> dict[str, list]:
        """What each question was asked holding up, by id."""
        return {str(event.get("id")): [event.get("blocks")]
                for event in self.history if event.get("type") == "question.asked"}

    def _held(self, question: states.Question, stage: str, asked: Mapping) -> bool:
        said = [*asked.get(question.id or "", []), question.blocks,
                *(change.blocks for change in question.changes)]
        return any(one == questions.ALL
                   or (isinstance(one, (list, tuple)) and stage in one) for one in said)

    def _closed_at(self, question: states.Question) -> str | None:
        """When the question stopped being open: the change that last moved it, None
        while it reads open or where no change says."""
        if questions.current(question, self.state, on_closed=self.on_closed) == \
                questions.OPEN:
            return None
        return question.changes[-1].at if question.changes else None

    def _ever_held(self, stage: str | None) -> list[states.Question]:
        if stage is None:
            return list(self.state.questions)
        asked = self._blocks_said()
        return [one for one in self.state.questions if self._held(one, stage, asked)]

    def questions_step(self, one: steps.Step):
        if one.state != steps.DONE:
            open_now = set(one.questions)
            return _earliest(*(q.at for q in self.state.questions
                               if q.id in open_now)), None
        spans = [(q.at, closed) for q in self._ever_held(one.stage)
                 for closed in (self._closed_at(q),) if closed and q.at]
        last = _last_span(spans)
        return (None, None) if last is None else last

    def commission(self, one: steps.Step):
        if one.state == steps.WAITING:
            # What it waits for is what makes it due.
            return None, None
        stage = one.stage
        build = None if stage is None else builds.current(self.state, stage)
        done_at = (None if one.state != steps.DONE or build is None
                   else self.ats.get(build.n))
        made = [self._first("round.opened")]
        if self.by_key.get((steps.VERIFIES, None)) is not None:
            made.append(self.done(steps.VERIFIES, None))
        else:
            made.append(self.done(steps.DESIGN, None))
        if stage is not None:
            made += [self._closed_at(q) for q in self._ever_held(stage)]
            planned = stages.find(self.state, stage)
            made += [self._finished_at(other) for other in (planned.after if planned else ())]
            made += [event.get("at") for event in self._events(_DROPPED, stage)]
        if done_at is not None:
            made = [at for at in made if at and at <= done_at]
        return _latest(*made), done_at

    def _build(self, one: steps.Step) -> builds.Build | None:
        return None if one.stage is None else builds.current(self.state, one.stage)

    def _seen(self, stage: str | None):
        found = self.seen.get(stage)
        return None if found is None or found.problem is not None else found

    def build(self, one: steps.Step):
        build = self._build(one)
        if build is None:
            return None, None
        from_at = self.done(steps.COMMISSION, one.stage) or self.ats.get(build.n)
        seen = self._seen(one.stage)
        done_at = None if seen is None else seen.first_commit_at
        if done_at is None:
            carried = [event for kind in (checking.RAN, _DONE)
                       for event in self._of_build(build, kind)
                       if event.get("first_commit_at")]
            carried.sort(key=lambda event: event.get("n", 0))
            done_at = carried[-1]["first_commit_at"] if carried else None
        return from_at, done_at

    def _head(self, build: builds.Build) -> str | None:
        seen = self._seen(build.stage)
        if seen is not None:
            return seen.head
        found = self._of_build(build, _DONE)
        return found[-1].get("tip") if found else None

    def check(self, one: steps.Step):
        build = self._build(one)
        if build is None:
            return None, None
        head = self._head(build)
        runs = [event for event in self._of_build(build, checking.RAN)
                if event.get("step") in (checking.CHECK, ci.LOCAL)
                and event.get("exit_code") == 0]
        seen = self._seen(one.stage)
        from_at = self.done(steps.BUILD, one.stage)
        if seen is not None and seen.check_from_at is not None:
            from_at = seen.check_from_at
        at_head = [event.get("at") for event in runs if event.get("commit") == head]
        read = [event.get("at") for event in self._of_build(build, ci.READ)
                if event.get("commit") == head]
        done_at = _latest(at_head[-1] if at_head else None, read[-1] if read else None)
        return from_at, done_at

    def verify_build(self, one: steps.Step):
        build = self._build(one)
        if build is None:
            return None, None
        before = (steps.CHECK if (steps.CHECK, one.stage) in self.by_key else steps.BUILD)
        from_at = self.done(before, one.stage)
        if from_at is None and before == steps.CHECK:
            check = self.by_key.get((steps.CHECK, one.stage))
            if check is not None:
                # A finding can make the check wait again after its passing run. The
                # verification that followed that run still began there.
                _check_from_at, from_at = self.check(check)
        verdict = drift.newest_verdict(self.state, build)
        if verdict is None or verdict.verdict != report_block.PUBLISHABLE:
            return from_at, None
        left_open = {str(finding.get("id")) for finding in verdict.findings
                     if finding.get("state") == report_block.OPEN}
        marked = [event.get("at") for event in findings.marks_of(self.state, build)
                  if event.get("n", 0) > (verdict.n or 0)
                  and str(event.get("id")).split(".", 1)[-1] in left_open]
        return from_at, _latest(self.ats.get(verdict.n), *marked)

    def finish(self, one: steps.Step):
        build = self._build(one)
        if build is None:
            return None, None
        from_at = None
        for before in (steps.VERIFY_BUILD, steps.CHECK, steps.BUILD):
            if (before, one.stage) in self.by_key:
                from_at = self.done(before, one.stage)
                break
        landed = self._of_build(build, _LANDED)
        done = self._of_build(build, _DONE)
        last = landed[-1] if landed else done[-1] if done else None
        return from_at, None if last is None else last.get("at")

    def ratify(self, one: steps.Step):
        spans = []
        for decision in decisions.reached(self.state):
            start = _latest(decision.at, self._finished_at(decision.stage))
            if start:
                spans.append((decision, start))
        if one.state != steps.DONE:
            return _earliest(*(start for decision, start in spans
                               if decision.state == decisions.OPEN)), None
        finished = _latest(*(self._finished_at(stage.id)
                             for stage in stages.in_plan(self.state)))
        last = _last_span((start, decision.ruled_at) for decision, start in spans
                          if decision.ruled_at)
        if last is None:
            return None, finished
        return last[0], _latest(last[1], finished)

    def retro(self, one: steps.Step):
        ended = [event.get("at") for event in self.history
                 if event.get("type") in (_DONE, _DROPPED)]
        verdicts = [self.ats.get(verdict.n) for verdict in self.state.verdicts
                    if verdict.kind == steps.RETRO]
        done_at = verdicts[-1] if verdicts else None
        if done_at is not None:
            ended = [at for at in ended if at and at <= done_at]
        return _latest(*ended), done_at


_ROWS = {
    steps.DESIGN: _Reading.design,
    steps.VERIFIES: _Reading.verify_design,
    steps.QUESTIONS: _Reading.questions_step,
    steps.COMMISSION: _Reading.commission,
    steps.BUILD: _Reading.build,
    steps.CHECK: _Reading.check,
    steps.VERIFY_BUILD: _Reading.verify_build,
    steps.FINISH: _Reading.finish,
    steps.RATIFY: _Reading.ratify,
    steps.RETRO: _Reading.retro,
}


def of(state: states.State, every: Iterable[steps.Step], seen: Mapping | None = None, *,
       on_closed: Callable[[str], bool] | None = None
       ) -> dict[tuple[str, str | None], Times]:
    """The times of each step of `every`, by `(step, stage)`: `every` as `steps.of`
    read the round `state`, with `seen` as it was read with (`checking.seen_of`) and
    `on_closed` as it was asked with."""
    every = tuple(every)
    reading = _Reading(state, every, seen, on_closed)
    return {(one.step, one.stage): reading.times(one.step, one.stage) for one in every}


__all__ = ["Times", "NO_TIMES", "of"]
