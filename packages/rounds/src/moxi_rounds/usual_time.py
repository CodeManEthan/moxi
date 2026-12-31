"""How long building usually takes in a project, worked out from the logs alone.

**Building** runs from the first claim by the build's builder to the first record that
shows the build left its builder (`spans`). A start no record shows is never guessed.

- The builder's role is the `by` of the round's flow's `build` entry, `builder` where it
  names none (`builder_role`), read from the flow the round follows now.
- The start is the `at` of the build's first `build.claimed` in that role.
- The hand-over is the `at` of the first of these after the build's commission: a
  `build.claimed` in any other role, a `verdict.recorded` of kind `build`, a
  `queue.join` or a `finish.done`.
- An event counts for the build open for its stage at that line, a claim only when it
  names that build's id, and nothing after the build's end does (`finish.done` itself
  does; a drop is no hand-over). "First" is by the log's order.
- A builder's claim after the hand-over is no start. A hand-over at or before the start
  by the clock, or a time that can't be read, leaves the build with no start.

A build is one commission of a stage, as `builds.builds` gives it. Each has its span,
with None where it has no start or no hand-over yet; the index keeps each one as an item
(`items`, `from_item`), so a closed round's spans are read without folding its log.

**The usual range** of a project (`usual`) is made from its own builds alone, by the
repo each was built in (its commission's `repo`, whichever round commissioned it): every
build with a start and a hand-over, landed or not, of any round, the newest `NEWEST` by
hand-over time. From `NEEDED` builds on it runs from the first to the last cut of
`statistics.quantiles(times, n=CUTS)`, rounded outward (`round_down`, `round_up`): to a
minute below 5 minutes, 5 minutes below an hour, 15 minutes below 10 hours, else an
hour, each end by its own value, and the low end never under a minute. Every entry
has `guess` false.

**The guess** (`guessed`) stands in while a project has fewer than `NEEDED` build
times: a project that tracks fewer than `SMALL_FILES` files gets the fixed range
`GUESS_LOW_S` to `GUESS_HIGH_S` with `guess` true; a larger one, or one whose files
weren't counted, keeps both ends None. From `NEEDED` builds on only its own times show.

It reads nothing: no file, no git, no clock. Times are the logs' own, in UTC.
"""

from __future__ import annotations

import calendar
import math
import statistics
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from . import builds, flows
from . import state as states

#: The role that builds where the flow's `build` entry names none.
BUILDER = "builder"
# usage's usual ranges use the same three (`moxi_usage.usual`); the two are kept the same.
#: How many of a project's newest build times its range is made from.
NEWEST = 40
#: How many build times a range needs before it is given.
NEEDED = 20
#: The cuts the times are split into; the range runs from the first to the last.
CUTS = 10
#: A project that tracks fewer files than this gets the guess while it has too few
#: build times. The line is chosen between 715 files, the largest of the small projects
#: the guess was made from, and 2,952, the one large project with a history; the data
#: didn't pick it.
SMALL_FILES = 1000
#: The guess's ends: what 93 build times of 12 projects of 15 to 715 tracked files give
#: together. They come from one person's projects, so the page calls it a guess.
GUESS_LOW_S = 5 * 60
GUESS_HIGH_S = 45 * 60

#: The step whose `by` is the builder's role.
_BUILD_STEP = "build"
#: A verdict of this kind hands a build over.
_BUILD_VERDICT = "build"
#: The records that hand a build over whatever they hold, the last two for a flow
#: that verifies no build.
_HANDED_OVER = ("queue.join", "finish.done")
#: The records that end a build of their stage.
_ENDS = ("build.dropped", "finish.done")

#: The rounding steps, in seconds: each applies to an end below its bound.
_STEPS_S = ((5 * 60, 60), (60 * 60, 5 * 60), (10 * 60 * 60, 15 * 60))
_LAST_STEP_S = 60 * 60
#: The lowest a range's low end goes.
_LOWEST_S = 60


@dataclass(frozen=True)
class Span:
    """One build's span: the `repo` it is built in ("" where its commission names
    none), its `stage`, the line of its commission (`n`), when its builder started
    (`started_at`) and when it was handed over (`handed_over_at`), each None where no
    record shows it."""

    repo: str
    stage: str
    n: int
    started_at: str | None = None
    handed_over_at: str | None = None

    def took(self) -> tuple[int, int] | None:
        """`(hand-over, build time)` in seconds, or None for a build with no start or
        no hand-over."""
        start, handed = seconds(self.started_at), seconds(self.handed_over_at)
        if start is None or handed is None or handed <= start:
            return None
        return handed, handed - start

    def building(self) -> dict:
        """The span as a line of the board carries it."""
        return {"started_at": self.started_at, "handed_over_at": self.handed_over_at}


def seconds(at: object) -> int | None:
    """An event's `at` as seconds since the epoch; None for one that doesn't read."""
    if not isinstance(at, str):
        return None
    try:
        return calendar.timegm(time.strptime(at, "%Y-%m-%dT%H:%M:%SZ"))
    except (ValueError, OverflowError):
        return None


def builder_role(entries: Sequence[Mapping]) -> str:
    """The role that builds in a flow whose step entries are `entries`: the `by` of its
    `build` entry, else `BUILDER`."""
    entry = flows.entry_of(entries, _BUILD_STEP)
    by = None if entry is None else entry.get("by")
    return by if isinstance(by, str) and by else BUILDER


def spans(round_state: states.State) -> tuple[Span, ...]:
    """Each build of the round's log with its span, in the order commissioned."""
    role = builder_role(round_state.steps)
    found: dict[int, dict] = {}
    open_by_stage: dict[str, dict] = {}
    for event in round_state.history:
        kind = event.get("type")
        if kind == "round.dropped":
            open_by_stage.clear()
            continue
        stage = event.get("stage")
        if not isinstance(stage, str):
            continue
        if kind == "build.commissioned":
            build_id = event.get("build")
            one = {"id": build_id if isinstance(build_id, str) else None,
                   "started": None, "handed": None}
            found[event.get("n")] = open_by_stage[stage] = one
            continue
        one = open_by_stage.get(stage)
        if one is None:
            continue
        if one["handed"] is None:
            _take(one, event, kind, role)
        if kind in _ENDS:
            del open_by_stage[stage]
    made = []
    for build in builds.builds(round_state):
        one = found.get(build.n, {"started": None, "handed": None})
        started, handed = one["started"], one["handed"]
        start_s, handed_s = seconds(started), seconds(handed)
        if start_s is None or (handed is not None
                               and (handed_s is None or handed_s <= start_s)):
            started = None
        made.append(Span(build.repo, build.stage, build.n, started, handed))
    return tuple(made)


def _take(one: dict, event: Mapping, kind, role: str) -> None:
    """Note what `event` says of the build `one` before its hand-over."""
    at = event.get("at")
    if kind == "build.claimed":
        if one["id"] is None or event.get("build") != one["id"]:
            return
        if event.get("role") != role:
            one["handed"] = at
        elif one["started"] is None:
            one["started"] = at
    elif kind == "verdict.recorded" and event.get("kind") == _BUILD_VERDICT:
        one["handed"] = at
    elif kind in _HANDED_OVER:
        one["handed"] = at


def building(round_state: states.State) -> dict[str, dict]:
    """The span of each stage's open build, as a line carries it, by stage. A stage
    whose current build ended has none."""
    last: dict[str, tuple[Span, builds.Build]] = {}
    for span, build in zip(spans(round_state), builds.builds(round_state), strict=True):
        last[build.stage] = (span, build)
    return {stage: span.building() for stage, (span, build) in last.items()
            if build.ended is None}


def items(round_state: states.State):
    """Each build's span as an index item, `(line of its commission, body)`."""
    for one in spans(round_state):
        yield str(one.n), {"repo": one.repo, "stage": one.stage,
                           "started_at": one.started_at,
                           "handed_over_at": one.handed_over_at}


def from_item(item_id: str, body: Mapping) -> Span:
    """The span an index item holds, as `items` wrote it."""
    repo = body.get("repo")
    return Span(repo if isinstance(repo, str) else "", str(body.get("stage")),
                int(item_id), body.get("started_at"), body.get("handed_over_at"))


def round_down(value_s: float) -> int:
    """A range's low end rounded down to its step, never under a minute."""
    step = _step_s(value_s)
    return max(_LOWEST_S, math.floor(value_s / step) * step)


def round_up(value_s: float) -> int:
    """A range's high end rounded up to its step."""
    step = _step_s(value_s)
    return math.ceil(value_s / step) * step


def _step_s(value_s: float) -> int:
    for bound_s, step_s in _STEPS_S:
        if value_s < bound_s:
            return step_s
    return _LAST_STEP_S


def usual(given: Iterable[Span]) -> dict[str, dict]:
    """Each repo's usual range, by repo key, `{low_s, high_s, builds, needed, guess}`,
    from the spans `given`, read once, in the order of their projects, rounds and lines.
    `builds` is how many times the range is made from; with fewer than `needed` both
    ends are None, and `guess` is false (`guessed` gives one). Every repo a build names
    has an entry."""
    times: dict[str, list[tuple[int, int]]] = {}
    for one in given:
        if not one.repo:
            continue
        listed = times.setdefault(one.repo, [])
        took = one.took()
        if took is not None:
            listed.append(took)
    made = {}
    for repo, listed in times.items():
        # A stable sort: two hand-overs of one second keep the order given.
        newest = [took for _handed, took in
                  sorted(listed, key=lambda pair: pair[0])[-NEWEST:]]
        low = high = None
        if len(newest) >= NEEDED:
            cuts = statistics.quantiles(newest, n=CUTS)
            low, high = round_down(cuts[0]), round_up(cuts[-1])
        made[repo] = {"low_s": low, "high_s": high, "builds": len(newest),
                      "needed": NEEDED, "guess": False}
    return made


def guessed(entry: Mapping, files: int | None) -> dict:
    """A repo's entry as `usual` gives it, with the guess where it has one: with
    fewer than `needed` builds and fewer than `SMALL_FILES` tracked files (`files`), the
    guess's ends and `guess` true. A count of None, a larger project and one with
    enough builds keep the entry as it is."""
    made = dict(entry)
    if made["builds"] < made["needed"] and files is not None and files < SMALL_FILES:
        made.update(low_s=GUESS_LOW_S, high_s=GUESS_HIGH_S, guess=True)
    return made


__all__ = [
    "BUILDER",
    "CUTS",
    "GUESS_HIGH_S",
    "GUESS_LOW_S",
    "NEEDED",
    "NEWEST",
    "SMALL_FILES",
    "Span",
    "builder_role",
    "building",
    "from_item",
    "guessed",
    "items",
    "round_down",
    "round_up",
    "seconds",
    "spans",
    "usual",
]
