"""What each started build and each unfinished design of the open rounds is doing, and
where it stands: the board's `doing`, one entry for each, in exactly one place.

**What it is about.** A started build has been commissioned and has not landed or been
dropped (`build_count.builds_of`). An unfinished design (`design_of`) is one of a round
whose `design` or `verify-design` step is not settled, or one that changed since its
version was frozen and still holds a build (`board.design_moved`, `board.design_holds`).

**What a round's row keeps** (`build_facts`, `design_of`), read while the row is made: the
step each is in and since when, what last sent it back, the asks that stop it and whether
it is in the merge queue. A build's step is the stretch it is in now (`stretches`). The
board's `check`, `verify-build` and `render` steps name an open wait outside the queue.

A design with verification owed takes its step from the newest record of its own steps:
`to-check` from a version frozen, `checking` from a claim of its check, `to-fix` from a
report that sent it back, else `building`. A design with verification settled or absent
is `building` while it still needs a freeze. Its last event (`last_at`) is the round's
newest one that names no stage: not as its `stage` or in its `stages`, not in its `id` or in what it
`rules`, and not through the act of a build it settles.

**An ask that stops a build** (`held_by`) is an open question of the operator's that the
build's first unsettled step waits for (`steps.held_by`), so only at a step of
`steps.HELD`. An ask that names the build and stops nothing is not in it.

**The place** (`doing`) is worked out at each gather, since time moves: the first that
fits of

- `RUNNING`: it is not quiet, parked or not. Quiet is a build or design nothing was
  recorded for in `build_count.QUIET_HOURS` hours and that is not in the merge queue; one
  the queue holds aside counts as out of it;
- `PARKED`: the build's stage is parked (`parked.listed`), or the design's project is;
- `ASK`: an ask stops the step it is at;
- `STUCK`: every other one.

The entries come oldest first: a build by its commission, a design by its round's opening.
Nothing here reads a file, git or a clock.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from . import (board, build_count, build_times, ci_times, finish_gates, questions, queue_log,
               report_block, skips, steps, stretches)
from . import state as states

if TYPE_CHECKING:
    from . import session_work

RUNNING = "running"
PARKED = "parked"
ASK = "ask"
STUCK = "stuck"
#: The places, in the order a build or a design takes the first that fits.
PLACES = (RUNNING, PARKED, ASK, STUCK)

#: A stage's id inside an event's `id` or in what it `rules`, such as a stage-scoped
#: decision.
_STAGE = re.compile(rf"\b{questions.STAGE.pattern}\b")


@dataclass(frozen=True)
class BuildFacts:
    """What a row keeps of an open build: the `step` it is in, one of `stretches.STEPS`,
    since when (`since_at`), what last sent it back while it is to be fixed or being
    fixed (`failed`), the ids of the asks that stop its step (`held_by`), and whether it
    is in the merge queue and not held aside there (`is_queued`)."""

    step: str
    since_at: str
    failed: str | None = None
    held_by: tuple[str, ...] = ()
    is_queued: bool = False


@dataclass(frozen=True)
class DesignFacts:
    """What a row keeps of an unfinished design: its `step`, since when (`since_at`),
    its newest event's time (`last_at`), and when its round opened (`opened_at`)."""

    step: str
    since_at: str
    last_at: str
    opened_at: str


def build_facts(part_: board.Part, build: build_count.Build, history: stretches.BuildHistory,
                items: board.Items) -> BuildFacts:
    """The facts of the open build `build` of the round `part_`, from its history as
    `stretches.by_build` gives them and the round's items of the operator's. Raises
    `ValueError` for an event whose time does not read."""
    state, stage = part_.state, build.stage
    newest = part_.newest_times.get(stage)
    if newest is not None and newest[0] == build.n:
        # The line's `times` say the same, as they are the same reading.
        found = newest[1]
    else:
        found = stretches.of_build(history, owed_now=build_times.owed_now(part_, stage))
    standing = queue_log.standing(state, stage)
    return BuildFacts(
        step=found.now.part, since_at=found.now.from_at, failed=found.failed,
        held_by=_held_by(part_, stage, items),
        is_queued=(standing is not None and standing.queued
                   and standing.last != queue_log.HELD))


def _held_by(part_: board.Part, stage: str, items: board.Items) -> tuple[str, ...]:
    first = board._first_unsettled(part_, stage)
    if first is None or first.step not in steps.HELD:
        return ()
    waits = list(first.waits)
    if finish_gates.QUESTIONS in first.gates:
        # A gate says what it waits for without its kind.
        waits += steps.held_by(part_.state, stage, name=part_.name,
                               on_closed=part_.found.on_closed)
    holding = {one.subject for one in waits if one.kind == steps.QUESTION}
    return tuple(one for one in items.questions if one in holding)


def design_of(part_: board.Part) -> DesignFacts | None:
    """The facts of the round's design; None for one that is finished, and for a flow
    that has none."""
    own = part_.step(steps.DESIGN, None)
    verify = part_.step(steps.VERIFIES, None)
    owes_verify = verify is not None and not verify.settled
    if (own is None or own.settled) and not owes_verify and not (
            board.design_moved(part_) is not None and board.design_holds(part_)):
        return None
    state = part_.state
    opened_at = board.opened_at(state)
    if opened_at is None or not _reads(opened_at):
        return None
    step, since_at = stretches.BUILDING, opened_at
    skip_ids = {skip.id for skip in skips.live(state) if skip.step == steps.VERIFIES}
    for event in state.history:
        found = _design_step(event)
        if not owes_verify and (found is not None or event.get("type") == "thread.decided"
                                or (event.get("type") == "ruling.recorded"
                                    and event.get("id") in skip_ids)):
            found = stretches.BUILDING
        if found is not None and (not owes_verify or found != step) and _reads(event.get("at")):
            step, since_at = found, event["at"]
    return DesignFacts(step, since_at, _last_at(state) or opened_at, opened_at)


def _design_step(event: Mapping) -> str | None:
    """The step the design is in from `event` on; None where it says nothing of it."""
    kind = event.get("type")
    if kind == "design.frozen" and event.get("version") is not None:
        return stretches.TO_CHECK
    if kind == "step.claimed" and event.get("step") in (steps.DESIGN, steps.VERIFIES):
        return (stretches.CHECKING if event["step"] == steps.VERIFIES
                else stretches.BUILDING)
    if kind == "verdict.recorded" and event.get("kind") == "design":
        return (stretches.TO_FIX if event.get("verdict") == report_block.FOLD_FIRST
                else stretches.BUILDING)
    return None


def _last_at(state: states.State) -> str | None:
    """When the newest event that names no stage was written."""
    acts = {event.get("act") for event in state.history
            if isinstance(event.get("stage"), str)}
    acts |= {(event.get("started_in") or {}).get("act") for event in state.history
             if event.get("type") == "build.commissioned"}
    for event in reversed(state.history):
        if not (_names_a_stage(event) or (event.get("type") == "act.agent"
                                          and event.get("act") in acts)) and _reads(
                                              event.get("at")):
            return event["at"]
    return None


def _names_a_stage(event: Mapping) -> bool:
    return bool(event.get("stage") or event.get("stages")) or any(
        isinstance(event.get(key), str) and _STAGE.search(event[key]) is not None
        for key in ("id", "rules"))


def _reads(at: object) -> bool:
    try:
        ci_times.when(at)
    except (TypeError, ValueError):
        return False
    return True


def doing(rounds: Iterable[session_work.RoundWork], *,
          on_hold: Mapping[str, Sequence[Mapping]], parked_projects: Collection[str],
          now: datetime) -> list[dict]:
    """The board's `doing` at `now`: an entry for each open build and each unfinished
    design of the open rounds' work `rounds`, `{round, stage, place, step, since_at,
    last_at, failed, held_by}`, `stage` None for a design. `on_hold` holds each round's
    parked stages as the listing gives them, by the round's name, and `parked_projects`
    the projects that are parked."""
    quiet_after = timedelta(hours=build_count.QUIET_HOURS)
    made: list[tuple[tuple, dict]] = []

    def add(order: datetime, name: str, stage: str | None, facts, *, last: datetime,
            is_parked: bool, failed: str | None, held_by: tuple[str, ...] = (),
            is_queued: bool = False) -> None:
        if is_queued or now - last < quiet_after:
            place = RUNNING
        elif is_parked:
            place = PARKED
        else:
            place = ASK if held_by else STUCK
        made.append(((order, name, stage or ""), {
            "round": name, "stage": stage, "place": place, "step": facts.step,
            "since_at": facts.since_at, "last_at": ci_times.iso(last), "failed": failed,
            "held_by": list(held_by)}))

    for one in rounds:
        parked_stages = {row["stage"] for row in on_hold.get(one.name, ())}
        if one.design is not None:
            design = one.design
            add(ci_times.when(design.opened_at), one.name, None, design,
                last=ci_times.when(design.last_at),
                is_parked=one.project in parked_projects,
                failed=(stretches.BY_CHECK if design.step == stretches.TO_FIX else None))
        for held in one.builds:
            build, facts = held.build, held.facts
            add(build.commissioned_at, one.name, build.stage, facts, last=build.last_at,
                is_parked=build.stage in parked_stages, failed=facts.failed,
                held_by=facts.held_by, is_queued=facts.is_queued)
    return [entry for _order, entry in sorted(made, key=lambda pair: pair[0])]


__all__ = [
    # keep-sorted start
    "ASK",
    "BuildFacts",
    "DesignFacts",
    "PARKED",
    "PLACES",
    "RUNNING",
    "STUCK",
    "build_facts",
    "design_of",
    "doing",
    # keep-sorted end
]
