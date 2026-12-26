"""A build's place in its repo's queue, as its round's log holds it.

Each queue event about a member is mirrored into its round's log (`queue.join`,
`queue.batch`, `queue.landed`, `queue.ejected`, `queue.left`), and a batch that ends
without ending a member in it (paused, absent, split, rebuilt on a moved target or
without another member) writes `queue.requeued` for it, so the gates, `next` and `show`
read a member's standing from the round alone. `standing(state, stage)` gives the
newest of them for the stage's current build, or None when it never joined.

A `queue.urgent` (`URGENT`) line marks the build urgent, once for the build: the build is
urgent (`urgent_by`) from then until it lands or is dropped, in the queue and out of it,
and every join of it is urgent. Such a mark stands only in a log from before levels: no
command writes one now, and nothing rewrites one that stands. Once a `build.level` (`LEVEL`) of the stage is on
record after the build's commission, the mark counts for nothing, whether it came before
the level or after it: `urgent_by` answers None and `standing` gives `urgent` False, also
where the join itself was urgent. A level or a mark of an earlier build of the stage
counts for nothing for the current one.

The queue file (`queue_file`) holds the queue as a whole: the order, the running batch
and a pause. `next` reads it too, for a member still in the queue, to give its position.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import builds
from . import state as states

JOINED = "queue.join"
LEFT = "queue.left"
BATCHED = "queue.batch"
LANDED = "queue.landed"
EJECTED = "queue.ejected"
#: A member back to waiting in its place, its batch ended without it.
REQUEUED = "queue.requeued"
HELD = "queue.held"
RELEASED = "queue.released"
#: Every mirrored event.
TYPES = (JOINED, LEFT, BATCHED, LANDED, EJECTED, REQUEUED, HELD, RELEASED)
#: The build was marked urgent; not a mirror of the queue file's events.
URGENT = "queue.urgent"
#: The build's kind, level or rank was set; once one is on record, no urgent mark counts.
LEVEL = "build.level"
#: What a notice and `next` say of a build marked urgent that is out of the queue.
STAYS_URGENT = ("it stays urgent: its next finish joins the queue urgent until it lands "
                "or is dropped; queue its fix job with moxi launcher queue add --urgent")


@dataclass(frozen=True)
class Standing:
    """A member's standing from its round's log: the `tip` it joined at, whether it is
    `urgent` (it joined urgent, or its build is marked urgent and has not landed), the
    newest mirrored event's type (`last`) and its fields (`fields`). It is never
    `urgent` once a level is on record for the build."""

    tip: str
    urgent: bool
    last: str
    fields: dict

    @property
    def queued(self) -> bool:
        """Whether it is still in the queue: joined, in a batch, or back from one, not
        ended there."""
        return self.last in (JOINED, BATCHED, REQUEUED, HELD, RELEASED)

    def line(self) -> str:
        """The standing in words, as `next` says it."""
        reason = self.fields.get("reason")
        if self.last in (JOINED, REQUEUED):
            back = (f", back from batch {self.fields.get('batch')}: "
                    f"{self.fields.get('why')}" if self.last == REQUEUED else "")
            return (f"queued at {self.tip[:12]}" + (", urgent" if self.urgent else "")
                    + back)
        if self.last == HELD:
            return (f"held aside: {reason or 'comparison did not prove the failure new'}; "
                    "other builds keep landing")
        if self.last == RELEASED:
            return f"released from hold: {self.fields.get('why')}"
        if self.last == BATCHED:
            return f"in batch {self.fields.get('batch')}, CI pending"
        if self.last == LANDED:
            return f"landed at {str(self.fields.get('landing'))[:12]}"
        stays = f"; {STAYS_URGENT}" if self.urgent else ""
        if self.last == EJECTED:
            return f"ejected: {reason}{stays}"
        return f"left: {reason}{stays}"


def standing(state: states.State, stage: str) -> Standing | None:
    """The stage's current build's standing in its queue, None when it never joined."""
    build = builds.current(state, stage)
    if build is None:
        return None
    found: Standing | None = None
    for event in state.history:
        if (event["n"] <= build.n or event.get("type") not in TYPES
                or event.get("stage") != stage):
            continue
        if event["type"] == JOINED:
            found = Standing(tip=str(event.get("tip")), urgent=bool(event.get("urgent")),
                             last=JOINED, fields=dict(event))
        elif found is not None:
            found = Standing(tip=found.tip, urgent=found.urgent, last=event["type"],
                             fields=dict(event))
    if found is None:
        return None
    urgent = (False if _leveled(state, stage, build)
              else found.urgent or urgent_by(state, stage) is not None)
    if urgent != found.urgent:
        found = Standing(tip=found.tip, urgent=urgent, last=found.last, fields=found.fields)
    return found


def urgent_by(state: states.State, stage: str) -> str | None:
    """Who marked the stage's current build urgent, None when it is not marked, or no
    longer is: it landed (`queue.landed`, or its finish on record), was dropped, or has a
    level on record (`LEVEL`), set before the mark or after it."""
    build = builds.current(state, stage)
    if build is None or build.ended is not None or _leveled(state, stage, build):
        return None
    by = None
    for event in state.history:
        if event["n"] <= build.n or event.get("stage") != stage:
            continue
        if event.get("type") == URGENT and by is None:
            by = str(event.get("by"))
        elif event.get("type") == LANDED:
            return None
    return by


def _leveled(state: states.State, stage: str, build: builds.Build) -> bool:
    """Whether a `build.level` of the stage is on record after the build's commission."""
    return any(event.get("type") == LEVEL and event.get("stage") == stage
               and event["n"] > build.n for event in state.history)


__all__ = ["JOINED", "LEFT", "BATCHED", "LANDED", "EJECTED", "REQUEUED", "HELD",
           "RELEASED", "TYPES", "URGENT", "LEVEL", "STAYS_URGENT", "Standing", "standing",
           "urgent_by"]
