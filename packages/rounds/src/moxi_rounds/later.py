"""Put-off work: a project's list of what is put off, each with what it waits for.

An *item* is one thing put off. It holds its id `D<n>` (one count per project), what is
put off in words, its *waits*, the round it came from, an owner if one was named, its
writer, time and machine, and, where the user asked for the work, the pointer to where
they said so (`record`). An item is *waiting*, *due* (its wait came, never can, or
can't be read) or *ended*: done, removed, or started.

**The list** is kept in the project's own log, beside the small fixes', never in a
round's, so a round's close or drop takes no item with it and no item holds a close. It
is these events and nothing else:

    later.added    the item, as above
    later.unread   a wait can't be read (`read` false), or can again (`read` true)
    later.due      the item is due: `why` (`come`, `never`, `unread`) and the `reason`
    later.taken    another machine took the item over to send its message
    later.telling  a message is about to go: the `items` in it, each with what it is
                   told (`told`), the recipient `to`, comms' `key` and the `text`
    later.told     how the send of `key` ended, in comms' words (`outcome`), and
                   whether the item goes to the next name (`passes`)
    later.waits    the item waits again, for `until`, and belongs to the `machine`
                   where that was run
    later.ended    the item ended: `how` (`done`, `removed`, `started`), its `record`
                   and its `reason`

`fold(events)` makes the list of a project's log. It reads only the events it is given.
A `later.waits` sets the item back to waiting, and from it its messages count anew: the
tellings, the names passed over and what was told once are those since. An event that
names no item the list holds, or one the item's state does not take, changes nothing.

`items(folded)` gives the index's rows: one for each item that is not ended, so a look
over every project reads the index and opens no log while no item is open.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from . import state as states

# -- names -------------------------------------------------------------------------------

#: The events, all in the project's log.
ADDED = "later.added"
UNREAD = "later.unread"
DUE = "later.due"
TAKEN = "later.taken"
TELLING = "later.telling"
TOLD = "later.told"
WAITS = "later.waits"
ENDED = "later.ended"
#: Every type above, in the order an item meets them.
TYPES = (ADDED, UNREAD, DUE, TAKEN, TELLING, TOLD, WAITS, ENDED)

#: An item's id.
ID = re.compile(r"D([1-9][0-9]*)")

#: The states of an item.
WAITING = "waiting"
DUE_STATE = "due"
ENDED_STATE = "ended"

#: How an item ended.
DONE = "done"
REMOVED = "removed"
STARTED = "started"
ENDS = (DONE, REMOVED, STARTED)

#: Why an item is due: its waits came, one can never come, or one could not be read for
#: a day. A round that was dropped makes its items due as `never`.
COME = "come"
NEVER = "never"
UNREAD_WHY = "unread"

#: What a message tells of an item: that it is due. A dropped build's line is told as
#: `dropped:<wait>:<n>`, the wait and the line of the build's commission.
TOLD_DUE = "due"
DROPPED_PREFIX = "dropped:"

#: How a send ended, as `later.told` keeps it: comms' words, and `closed` for a telling
#: the look closed itself because what it holds changed before it went.
CLOSED = "closed"

#: The kind of the index's rows (`index.ITEMS`).
KIND = "later"


# -- the item ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Telling:
    """A message about to go, or gone: comms' `key`, the recipient `to`, the `items` it
    holds as `(id, told)` pairs, its `text`, whether it says it may be a repeat
    (`again`), the `machine` that wrote it, when (`at`) and its line `n`; and once
    its send ended, the `outcome` in comms' words, whether its items go to the next
    name (`passes`) and when (`ended_at`)."""

    key: str
    to: str
    items: tuple[tuple[str, str], ...]
    text: str
    machine: str
    at: str
    n: int
    again: bool = False
    outcome: str | None = None
    passes: bool = False
    ended_at: str | None = None

    @property
    def is_open(self) -> bool:
        """Whether no `later.told` ended it yet."""
        return self.outcome is None

    @property
    def delivered(self) -> bool:
        """Whether comms delivered it."""
        return self.outcome == "sent"


@dataclass(frozen=True)
class Ended:
    """How an item ended: `how` (one of `ENDS`), the pointer that shows it (`record`),
    the `reason`, who ended it (`by`) and when (`at`)."""

    how: str
    record: str | None
    reason: str | None
    by: str
    at: str


@dataclass(frozen=True)
class Item:
    """One item, as its project's log leaves it. `until` is what it waits for now,
    `waits_at` when that was set (its adding, or its newest `later.waits`), `machine`
    the machine it belongs to; `due_at`, `why` and `reason` say since when and why it is
    due; `unread` maps each wait that can't be read to when that was first written;
    `taken_by` is the machine that took it over and `taken_at` when; `tellings` are
    its messages since `waits_at`, oldest first; `passed` the names it passed over
    since then, because they can't get mail; `told` what was delivered of it since then
    (`TOLD_DUE`, a dropped build's line)."""

    id: str
    text: str
    until: tuple[str, ...]
    round: str | None
    owner: str | None
    by: str
    at: str
    machine: str
    record: str | None = None
    waits_at: str = ""
    state: str = WAITING
    due_at: str | None = None
    why: str | None = None
    reason: str | None = None
    unread: Mapping[str, str] = field(default_factory=dict)
    taken_by: str | None = None
    taken_at: str | None = None
    tellings: tuple[Telling, ...] = ()
    passed: tuple[str, ...] = ()
    told: tuple[str, ...] = ()
    ended: Ended | None = None

    @property
    def number(self) -> int:
        """The number of its id."""
        return int(self.id[1:])

    @property
    def acting_machine(self) -> str:
        """The machine that sends its messages: the one that took it over, else its
        own."""
        return self.taken_by or self.machine

    def open_telling(self) -> Telling | None:
        """Its newest message whose send has not ended, or None."""
        return next((one for one in reversed(self.tellings) if one.is_open), None)

    def was_told(self, what: str) -> bool:
        """Whether `what` was delivered of it since it last began to wait."""
        return what in self.told


@dataclass(frozen=True)
class Listing:
    """A project's items, in the order they were added."""

    items: tuple[Item, ...] = ()

    def find(self, item_id: str) -> Item | None:
        """The item `item_id`, or None."""
        return next((one for one in self.items if one.id == item_id), None)

    def open(self) -> tuple[Item, ...]:
        """The items not ended."""
        return tuple(one for one in self.items if one.state != ENDED_STATE)

    def next_id(self) -> str:
        """The id the next item takes: one past the highest ever given."""
        return f"D{max((one.number for one in self.items), default=0) + 1}"


def is_id(text: object) -> bool:
    """Whether `text` is an item's id, `D<n>`."""
    return isinstance(text, str) and ID.fullmatch(text) is not None


def _strings(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (list, tuple)):
        return tuple(one for one in value if isinstance(one, str))
    return ()


def _said(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _pairs(value: object) -> tuple[tuple[str, str], ...]:
    found = []
    for one in value if isinstance(value, list) else ():
        if isinstance(one, Mapping) and is_id(one.get("id")) \
                and isinstance(one.get("told"), str):
            found.append((one["id"], one["told"]))
    return tuple(found)


def fold(events: Iterable[Mapping]) -> Listing:
    """The list a project's log `events` holds."""
    found: dict[str, Item] = {}
    tellings: dict[str, Telling] = {}  # every telling, by key, for its `later.told`
    for event in events:
        kind = event.get("type")
        if kind not in TYPES:
            continue
        at = str(event.get("at") or "")
        item_id = event.get("id")
        item = found.get(item_id) if isinstance(item_id, str) else None
        if kind == ADDED:
            if is_id(item_id) and item is None:
                found[item_id] = Item(
                    id=item_id, text=str(event.get("text") or ""),
                    until=_strings(event.get("until")), round=_said(event.get("round")),
                    owner=_said(event.get("owner")), by=str(event.get("actor") or ""),
                    at=at, machine=str(event.get("machine") or ""),
                    record=_said(event.get("record")), waits_at=at)
            continue
        if kind == TELLING:
            _telling(found, tellings, event, at)
            continue
        if kind == TOLD:
            _told(found, tellings, event, at)
            continue
        if item is None or item.state == ENDED_STATE:
            continue
        if kind == UNREAD:
            wait = event.get("wait")
            if not isinstance(wait, str):
                continue
            unread = dict(item.unread)
            if event.get("read"):
                unread.pop(wait, None)
            else:
                unread.setdefault(wait, at)
            found[item_id] = replace(item, unread=unread)
        elif kind == DUE:
            if item.state == WAITING:
                found[item_id] = replace(item, state=DUE_STATE, due_at=at,
                                         why=_said(event.get("why")),
                                         reason=_said(event.get("reason")))
        elif kind == TAKEN:
            if item.state == DUE_STATE and item.taken_by is None:
                found[item_id] = replace(item, taken_by=str(event.get("machine") or ""),
                                         taken_at=at)
        elif kind == WAITS:
            found[item_id] = replace(
                item, until=_strings(event.get("until")), waits_at=at, state=WAITING,
                due_at=None, why=None, reason=None, unread={}, taken_by=None,
                taken_at=None, tellings=(), passed=(), told=(),
                machine=str(event.get("machine") or item.machine))
        elif kind == ENDED:
            how = event.get("how")
            if how in ENDS:
                found[item_id] = replace(item, state=ENDED_STATE, ended=Ended(
                    how=how, record=_said(event.get("record")),
                    reason=_said(event.get("reason")),
                    by=str(event.get("actor") or ""), at=at))
    return Listing(items=tuple(found.values()))


def _telling(found: dict[str, Item], tellings: dict[str, Telling], event: Mapping,
             at: str) -> None:
    key = event.get("key")
    if not isinstance(key, str) or not key or key in tellings:
        return
    one = Telling(key=key, to=str(event.get("to") or ""), items=_pairs(event.get("items")),
                  text=str(event.get("text") or ""), machine=str(event.get("machine") or ""),
                  at=at, n=int(event.get("n") or 0), again=bool(event.get("again")))
    tellings[key] = one
    for item_id, _told_what in one.items:
        item = found.get(item_id)
        if item is not None and item.state != ENDED_STATE:
            found[item_id] = replace(item, tellings=(*item.tellings, one))


def _told(found: dict[str, Item], tellings: dict[str, Telling], event: Mapping,
          at: str) -> None:
    key = event.get("key")
    one = tellings.get(key) if isinstance(key, str) else None
    outcome = event.get("outcome")
    if one is None or not one.is_open or not isinstance(outcome, str) or not outcome:
        return
    ended = replace(one, outcome=outcome, passes=bool(event.get("passes")), ended_at=at)
    tellings[key] = ended
    for item_id, told_what in one.items:
        item = found.get(item_id)
        if item is None or all(held.key != key for held in item.tellings):
            continue
        changed = replace(item, tellings=tuple(
            ended if held.key == key else held for held in item.tellings))
        if ended.delivered and told_what not in changed.told:
            changed = replace(changed, told=(*changed.told, told_what))
        if ended.passes and one.to not in changed.passed:
            changed = replace(changed, passed=(*changed.passed, one.to))
        found[item_id] = changed


def listing_of(folded: states.State) -> Listing:
    """The list a project's log, folded, holds."""
    return fold(folded.history)


def body(item: Item) -> dict:
    """What the index keeps of an open item: enough to list it and to know whose it
    is with no log read."""
    found = {"state": item.state, "text": item.text, "until": list(item.until),
             "round": item.round, "owner": item.owner, "machine": item.acting_machine,
             "at": item.at, "waits_at": item.waits_at}
    if item.due_at is not None:
        found.update(due_at=item.due_at, why=item.why, reason=item.reason)
    return found


def items(folded: states.State):
    """The index's rows of a project's log: `(id, body)` for each item not ended."""
    for item in listing_of(folded).open():
        yield item.id, body(item)


__all__ = ["ADDED", "UNREAD", "DUE", "TAKEN", "TELLING", "TOLD", "WAITS", "ENDED", "TYPES",
           "ID", "WAITING", "DUE_STATE", "ENDED_STATE", "DONE", "REMOVED", "STARTED", "ENDS",
           "COME", "NEVER", "UNREAD_WHY", "TOLD_DUE", "DROPPED_PREFIX", "CLOSED", "KIND",
           "Telling", "Ended", "Item", "Listing",
           "body", "fold", "is_id", "items", "listing_of"]
