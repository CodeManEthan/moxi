"""A build's usage: the guess saved at its commission and the close at its end, in usage.

rounds reaches usage only through `moxi.modules.load("usage", interface=24)`, asking
`moxi.modules.available("usage")` first, and imports nothing of it otherwise. Without
usage, or with an older one, nothing here writes or prints anything, and every rounds
write goes through as it does without it.

**The group** of a build is `<round>:<stage>` (`group`): the round's full name, which
holds its project, and the stage. A round's own steps, with no stage, have no group. A
stage commissioned again opens its group again: each commission is one opening, which
starts at the commission's time, so a dropped build's runs stay with its own opening.

**The part names** (`BUILDING`): the label names a build's building runs carry, the
round step's `builder/build` and a brief line's `build`. They are the part of every guess
saved here and of every range read here. A fix (`builder/fix`, `fix`) is not building.

**At a commission** (`after_write`, given the events a write appended and the whole log
after it): the ended builds of the stage are closed first where usage has no close of
them, then the repo's usual ranges as they stand are saved as the new opening's guess
(usage's `guess_group`).

The calls are made after the round's write, outside its lock, and never raise but the
test fence's refusal: a usage that is missing, older or failing leaves the round's own
write as it is, and at a commission no guess is saved.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from moxi import modules

from .errors import UnfencedTest

#: usage's interface that saves a guess and a result for each opening of a group.
INTERFACE = 24
#: The label names of a build's building part: a round step's and a brief line's.
BUILDING = ("builder/build", "build")
#: How a build ended, as its opening is closed.
FINISHED = "finished"
DROPPED = "dropped"

_COMMISSION = "build.commissioned"
_ENDS = {"finish.done": FINISHED, "build.dropped": DROPPED}
_ROUND_DROPPED = "round.dropped"


@dataclass(frozen=True)
class Span:
    """One build of a round's log: its `stage`, the `repo` it was made in, `n` the line
    of its commission and `opened_at` its time (seconds since the epoch), the `events`
    of its stage written while it was open, its end, `FINISHED` or `DROPPED` (None while
    it is open), and `closed_at`, the end's time."""

    stage: str
    repo: str
    n: int
    opened_at: float
    events: tuple[dict, ...] = field(default=(), repr=False)
    ended: str | None = None
    closed_at: float | None = None


def group(name: str, stage: str) -> str:
    """The usage group of the build of the round `name`'s `stage`."""
    return f"{name}:{stage}"


def usage_api():
    """usage's API at `INTERFACE`, or None where usage is not installed, is older or
    can't be loaded."""
    try:
        if not modules.available("usage"):
            return None
        found = modules.load("usage", interface=INTERFACE)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a usage that won't load saves nothing
        return None
    return found.api if getattr(found, "ok", False) else None


def epoch(text) -> float | None:
    """A log's `at` as seconds since the epoch; None where it is not a time with a zone."""
    if not isinstance(text, str) or not text:
        return None
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        return None
    return found.timestamp() if found.tzinfo is not None else None


def spans(history: Iterable[Mapping]) -> tuple[Span, ...]:
    """Every build of the events `history` with a commission time, in the order
    commissioned, each ended by its `finish.done`, its `build.dropped` or its round's
    `round.dropped`; after a new commission of a stage its records go to the new build,
    as `builds.builds` reads them."""
    found: list[dict] = []
    open_by_stage: dict[str, dict] = {}

    def end(one: dict, how: str, event: Mapping) -> None:
        one["ended"], one["closed_at"] = how, epoch(event.get("at"))

    for event in history:
        kind = event.get("type")
        if kind == _ROUND_DROPPED:
            for one in open_by_stage.values():
                end(one, DROPPED, event)
            open_by_stage.clear()
            continue
        stage = event.get("stage")
        if not isinstance(stage, str):
            continue
        if kind == _COMMISSION:
            at = epoch(event.get("at"))
            repo = event.get("repo")
            if at is None or not isinstance(repo, str) or not repo:
                open_by_stage.pop(stage, None)
                continue
            one = {"stage": stage, "repo": repo, "n": event.get("n"), "opened_at": at,
                   "events": [], "ended": None, "closed_at": None}
            found.append(one)
            open_by_stage[stage] = one
            continue
        one = open_by_stage.get(stage)
        if one is None:
            continue
        one["events"].append(dict(event))
        if kind in _ENDS:
            end(one, _ENDS[kind], event)
            del open_by_stage[stage]
    return tuple(Span(stage=one["stage"], repo=one["repo"], n=one["n"],
                      opened_at=one["opened_at"], events=tuple(one["events"]),
                      ended=one["ended"], closed_at=one["closed_at"])
                 for one in found)


def guess(name: str, span: Span, *, usage) -> bool:
    """Save the usual ranges of `span`'s repo as they stand as the guess of its opening,
    the building part made of `BUILDING`. Whether a guess is on record afterwards."""
    try:
        usage.guess_group(group(name, span.stage), span.repo, opened_at=span.opened_at,
                          parts=BUILDING)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a guess that can't be saved is not saved
        return False
    return True


def close_dropped(name: str, span: Span, *, usage) -> bool:
    """Close the opening of the dropped build `span` as dropped where usage has it open
    or has none (a whole opening from its commission to its drop). Whether it is closed
    afterwards."""
    if span.ended != DROPPED or span.closed_at is None:
        return False
    try:
        held = _record(usage, name, span)
        if held is not None and not held.opening.is_open:
            return True
        usage.close_group(group(name, span.stage), max(span.closed_at, span.opened_at),
                          opened_at=span.opened_at, outcome=usage.GROUP_DROPPED)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a close that failed is made again later
        return False
    return True


def _record(usage, name: str, span: Span):
    """usage's record of `span`'s opening, None where it has none."""
    return next((one for one in usage.group_records(group(name, span.stage))
                 if one.opening.opened_at == span.opened_at), None)


def after_write(name: str, appended: Iterable[Mapping], history: Iterable[Mapping], *,
                usage=None) -> None:
    """Tell usage what the events `appended` to the round `name`'s log did, `history`
    being the whole log after them: a commission's guess, after the stage's ended builds
    are closed. `usage` stands in for usage's API (None: loaded here). Never raises but
    the test fence's refusal."""
    try:
        commissioned = {(event.get("stage"), event.get("n")) for event in appended
                        if event.get("type") == _COMMISSION}
        if not commissioned:
            return
        usage = usage_api() if usage is None else usage
        if usage is None:
            return
        found = spans(history)
        for one in found:
            if (one.stage, one.n) in commissioned and one.ended is None:
                for earlier in found:
                    if (earlier.stage == one.stage and earlier.ended == DROPPED
                            and earlier.opened_at < one.opened_at):
                        close_dropped(name, earlier, usage=usage)
                guess(name, one, usage=usage)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- usage never stops a round's write
        return


__all__ = [
    # keep-sorted start
    "BUILDING",
    "DROPPED",
    "FINISHED",
    "INTERFACE",
    "Span",
    "after_write",
    "close_dropped",
    "epoch",
    "group",
    "guess",
    "spans",
    "usage_api",
    # keep-sorted end
]
