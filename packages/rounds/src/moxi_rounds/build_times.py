"""The times of a round's builds, kept and served: each build's stretches as
`stretches.of_build` gives them, the round's own spans, and how long each part of a
build usually takes.

**Kept** (`items`): each build of the round's log is an index item under the line of its
commission, `{stage, parts, landed_at, checked_at}`: its stretches from the log alone
(`owed_now` None), each `[part, from_at, to_at]`; when it landed, by the queue's landing
or a finish, else None; and the newest passing check of the landed tip at or before
the landing (`throughput.check_before`, from the round's own log), else None. A round
that has ended also has the item `round`, when it opened (`opened_at`). So a closed round's times are read
with no log folded. A build whose times do not read has no item.

**Served** on a line of the board (`newest`, `served`): the stage's newest build's
stretches, `[{part, from_at, to_at}]`, `to_at` null for the one going on. For the wait
going on, what is owed is what the board's own cells say (`owed_now`), the same cells
the build's `doing` entry is named by, so the two never disagree; the index keeps only
what the log gives.

**The round's spans** (`spans`): the design's, from the round's opening to its first
passed design check or its first commission, whichever came first, `to_at` null while
neither is on record; and each ask's, a question from when it was asked to when it was
closed (ruled, withdrawn or moved), again from each time it opened anew, and a
decision from when its report raised it to its ruling or settlement. Each is
`{part, id, from_at, to_at, blocks}`, `part` `design`, `question` or `decision`, `blocks`
the stages an ask holds up, `["all"]` for every one, empty for none and for the design.

**The usual times** (`usual`) take the newest `NEWEST` landed builds, by landing, of all
the projects given and of each. A build's time (`took_s`) runs from its builder's first
claim, or from its commission where no builder claimed it, to its landing. Each of
`PARTS` is the middle value of the builds that went through it: for the first four,
all the build's stretches of that step added up, `FIXING` being to-fix and fixing
together; a stretch named for what is known (`stretches.UNSURE`) counts in none. For
`MERGING`, from the landed tip's newest passing check to the landing, the one
definition `moxi rounds throughput` uses. A value needs `NEEDED` builds, else it is
None.
"""

from __future__ import annotations

import statistics
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import decisions, questions, report_block, stretches, usual_time
from . import state as states

if TYPE_CHECKING:
    from . import board

#: How many landed builds the usual times are made from, newest first.
NEWEST = 40
#: How many builds a usual value needs.
NEEDED = 5
#: The parts of a build's usual time, in the order of its steps.
PARTS = (stretches.BUILDING, stretches.TO_CHECK, stretches.CHECKING, stretches.FIXING,
         stretches.MERGING)
#: The index item that holds when the round opened.
ROUND_ITEM = "round"
#: What the round's spans are of.
DESIGN, QUESTION, DECISION = "design", "question", "decision"

#: The steps each of the first four parts adds up.
_OF_PART = {stretches.BUILDING: (stretches.BUILDING,),
            stretches.TO_CHECK: (stretches.TO_CHECK,),
            stretches.CHECKING: (stretches.CHECKING,),
            stretches.FIXING: (stretches.TO_FIX, stretches.FIXING)}
#: The records that land a build.
_LANDS = ("queue.landed", "finish.done")
#: A question's states while it is open.
_ASKING = (questions.OPEN, questions.PARKED)


@dataclass(frozen=True)
class Kept:
    """What the index keeps of one build: its `stage`, the line of its commission (`n`),
    its stretches (`parts`), when it landed (`landed_at`) and when the landed tip's
    newest passing check before that was (`checked_at`), each None where none is on
    record."""

    stage: str
    n: int
    parts: tuple[stretches.Stretch, ...]
    landed_at: str | None = None
    checked_at: str | None = None

    @property
    def started_at(self) -> str | None:
        """When its time starts: its builder's first claim, else its commission."""
        if not self.parts:
            return None
        first = self.parts[0]
        return first.to_at if first.part == stretches.TO_BUILD else first.from_at

    def took_s(self) -> int | None:
        """Its time from its start to its landing, in seconds; None for one that did
        not land."""
        return _between(self.started_at, self.landed_at)

    def part_s(self, part: str) -> int | None:
        """How long it spent in `part`, one of `PARTS`; None for one that never went
        through it with both ends on record."""
        if part == stretches.MERGING:
            return _between(self.checked_at, self.landed_at)
        found = [_between(one.from_at, one.to_at) for one in self.parts
                 if one.part in _OF_PART[part]]
        known = [one for one in found if one is not None]
        return sum(known) if known else None


def _between(from_at: str | None, to_at: str | None) -> int | None:
    start, end = usual_time.seconds(from_at), usual_time.seconds(to_at)
    if start is None or end is None or end < start:
        return None
    return end - start


# -- kept --------------------------------------------------------------------------------

def items(round_state: states.State):
    """Each build's times as an index item, `(line of its commission, body)`, after
    when the round opened under `ROUND_ITEM` where it has ended."""
    from . import ci_times, throughput  # they import the index

    history = round_state.history
    opened = next((one.get("at") for one in history if one.get("type") == "round.opened"),
                  None)
    if opened is not None and round_state.status != states.OPEN:
        yield ROUND_ITEM, {"opened_at": opened}
    checks = None
    for n, build in stretches.by_build(history).items():
        try:
            parts = stretches.of_build(build).parts
        except ValueError:
            continue
        last = build.events[-1]
        landed_at = checked_at = None
        if last.get("type") in _LANDS and usual_time.seconds(last.get("at")) is not None:
            landed_at = last["at"]
            if checks is None:
                checks = throughput.passing_checks(history)
            checked = throughput.check_before(checks, last.get("tip"),
                                              ci_times.when(landed_at))
            checked_at = None if checked is None else ci_times.iso(checked)
        yield str(n), {"stage": build.events[0].get("stage"),
                       "parts": [[one.part, one.from_at, one.to_at] for one in parts],
                       "landed_at": landed_at, "checked_at": checked_at}


def from_item(item_id: str, body: Mapping) -> Kept | None:
    """The build an index item holds, as `items` wrote it; None for the `ROUND_ITEM`."""
    if item_id == ROUND_ITEM:
        return None
    parts = tuple(stretches.Stretch(*one) for one in body.get("parts") or ())
    return Kept(str(body.get("stage")), int(item_id), parts, body.get("landed_at"),
                body.get("checked_at"))


def ends(found: Iterable[tuple[str, Mapping]], ended_at: str | None) -> dict:
    """An ended round's `{from_at, to_at}` from its index items `(id, body)`: when it
    opened, and its last landing, or `ended_at` where nothing landed."""
    opened, landed = None, []
    for item_id, body in found:
        if item_id == ROUND_ITEM:
            opened = body.get("opened_at")
        elif isinstance(at := body.get("landed_at"), str):
            landed.append(at)
    return {"from_at": opened, "to_at": max(landed) if landed else ended_at}


# -- served ------------------------------------------------------------------------------

def owed_now(part_: board.Part, stage: str) -> frozenset[str]:
    """The kinds of `stretches.KINDS` the board's cells say the stage's build owes now:
    each whose step is on the board and not settled."""
    return frozenset(kind for kind, column in stretches.STEP_OF.items()
                     if (step := part_.step(column, stage)) is not None
                     and not step.settled)


def newest(part_: board.Part,
           histories: Mapping[int, stretches.BuildHistory]) -> dict[str, tuple[int, stretches.Stretches]]:
    """Each stage's newest build, by stage, `(line of its commission, its stretches)`,
    with the wait going on named by the board's cells (`owed_now`). A build whose times
    do not read is left out."""
    last: dict[str, int] = {}
    for n, build in histories.items():
        stage = build.events[0].get("stage")
        if isinstance(stage, str) and n > last.get(stage, -1):
            last[stage] = n
    made = {}
    for stage, n in last.items():
        try:
            made[stage] = (n, stretches.of_build(histories[n],
                                                 owed_now=owed_now(part_, stage)))
        except ValueError:
            continue
    return made


def served(found: stretches.Stretches | Sequence[stretches.Stretch]) -> list[dict]:
    """Stretches as a line of the board carries them."""
    parts = found.parts if isinstance(found, stretches.Stretches) else found
    return [{"part": one.part, "from_at": one.from_at, "to_at": one.to_at}
            for one in parts]


# -- the round's spans -------------------------------------------------------------------

def spans(round_state: states.State) -> list[dict]:
    """The round's spans: its design's, then its asks', each by when it began."""
    history = round_state.history
    opened = next((one.get("at") for one in history if one.get("type") == "round.opened"),
                  None)
    made = []
    if opened is not None:
        ended = next((one.get("at") for one in history
                      if one.get("type") == "build.commissioned"
                      or (one.get("type") == "verdict.recorded" and one.get("kind") == "design"
                          and one.get("verdict") == report_block.PUBLISHABLE)), None)
        made.append(_span(DESIGN, None, opened, ended, []))
    asked = {one.get("id"): one.get("state") for one in history
             if one.get("type") == "question.asked"}
    asks = []
    for question in round_state.questions:
        if question.id is None:
            continue
        is_open = asked.get(question.id) in _ASKING
        since = question.at if is_open else None
        for change in question.changes:
            if change.state is None:
                continue
            if is_open and change.state not in _ASKING:
                asks.append(_span(QUESTION, question.id, since, change.at,
                                  _blocks(question.blocks)))
                is_open = False
            elif not is_open and change.state in _ASKING:
                is_open, since = True, change.at
        if is_open:
            asks.append(_span(QUESTION, question.id, since, None, _blocks(question.blocks)))
    for decision in decisions.of_round(round_state):
        asks.append(_span(DECISION, decision.key, decision.at,
                          None if decision.state == decisions.OPEN else decision.ruled_at, []))
    asks.sort(key=lambda one: one["from_at"] or "")
    return made + asks


def _span(part: str, id_: str | None, from_at: str | None, to_at: str | None,
          blocks: list[str]) -> dict:
    return {"part": part, "id": id_, "from_at": from_at, "to_at": to_at, "blocks": blocks}


def _blocks(blocks: object) -> list[str]:
    if isinstance(blocks, (list, tuple)):
        return list(blocks)
    return [questions.ALL] if blocks == questions.ALL else []


# -- the usual times ---------------------------------------------------------------------

def usual(given: Iterable[tuple[str, Kept]]) -> dict:
    """How long a build usually takes and each of its `PARTS`, from the builds `given`,
    each with its project: `{all, by_project}`, each entry `{builds, needed, took_s,
    parts}`, `parts` a list of `{part, s, builds}` in the order of `PARTS`."""
    landed = sorted(((one.landed_at, project, one.n, one) for project, one in given
                     if one.landed_at is not None and one.took_s() is not None),
                    key=lambda entry: entry[:3], reverse=True)
    by_project: dict[str, list[Kept]] = {}
    for _at, project, _n, one in landed:
        by_project.setdefault(project, []).append(one)
    return {"all": _entry([one for *_rest, one in landed]),
            "by_project": {project: _entry(found)
                           for project, found in sorted(by_project.items())}}


def _entry(found: Sequence[Kept]) -> dict:
    chosen = found[:NEWEST]
    parts = []
    for part in PARTS:
        values = [value for one in chosen if (value := one.part_s(part)) is not None]
        parts.append({"part": part, "s": _middle(values), "builds": len(values)})
    return {"builds": len(chosen), "needed": NEEDED,
            "took_s": _middle([one.took_s() for one in chosen]), "parts": parts}


def _middle(values: Collection[int | None]) -> int | None:
    known = [one for one in values if one is not None]
    return round(statistics.median(known)) if len(known) >= NEEDED else None


__all__ = [
    # keep-sorted start
    "DECISION",
    "DESIGN",
    "Kept",
    "NEEDED",
    "NEWEST",
    "PARTS",
    "QUESTION",
    "ROUND_ITEM",
    "ends",
    "from_item",
    "items",
    "newest",
    "owed_now",
    "served",
    "spans",
    "usual",
    # keep-sorted end
]
