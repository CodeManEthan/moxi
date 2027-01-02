"""Put-off work: a project's list of what is put off, each with what it waits for.

An *item* is one thing put off. It holds its id `D<n>` (one count per project), what is
put off, its *waits*, the round it came from, an owner if named, its writer, time and
machine, and, where the user asked for the work, the pointer to where they said so
(`record`). An item is *waiting*, *due* (its wait came, never can, or can't be read)
or *ended*: done, removed, or started.

**The list** is kept in the project's own log, beside the small fixes', never in a
round's, so a round's close or drop takes no item with it and no item holds a close. It
is these events and nothing else:

    later.added    the item, as above, with `stage` for a build to start or
                   `landed_stage` for a landing reminder
    later.unread   a wait can't be read (`read` false), or can again (`read` true)
    later.due      the item is due: `why` (`come`, `never`, `unread`, `landed`) and the `reason`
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

**The writes.** `add` puts an item on the list of a project, or of a round's project
with that round as its own; one that names a stage in place of words is the leave to
start that stage once it is all planned (`starting.planned`), which only the queue's tick
does (`later_look`); `wait` sets what it waits for again, or with `here` moves an item that
names a stage to this machine; `done` and `remove` end
it. Each writes one event under the project's lock through `write.record`, after its
gates read the list as the lock found it. `add` and `wait` read each wait first and
refuse one that has come or can never come, since there is nothing to wait for then.
`read` gives a project's list as its log says now, and `hears` the first name the item's
message goes to by the order a message follows: its owner, its round's lead while the
round is open, the project's lead, comms' queue owner.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace

# keep-sorted start
from . import folders
from . import leads
from . import log
from . import needs
from . import places
from . import pointers
from . import reaching
from . import settings as own
from . import state as states
from . import write
from .errors import BadArgument
from .errors import NoLog
from .errors import NoRound
from .errors import Refused
from .errors import RoundsError
from .errors import UnfencedTest
from .errors import Unmet
# keep-sorted end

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
#: A done-when wait's key in its round's log, `B7.W1`: it is no item, but its due, its
#: tellings and how they ended stand there under it (`fold`'s `seeds`).
WAIT_KEY = re.compile(r"B[1-9][0-9]*\.W[1-9][0-9]*")

#: The states of an item.
WAITING = "waiting"
DUE_STATE = "due"
ENDED_STATE = "ended"

#: How an item ended.
DONE = "done"
REMOVED = "removed"
STARTED = "started"
ENDS = (DONE, REMOVED, STARTED)

DAY_S = 86400
DEFAULT_AGAIN_DAYS = 7

#: Why an item is due: its waits came, one can never come, or one could not be read for
#: a day. A round that was dropped makes its items due as `never`. The item a landed
#: build leaves is due as `landed` from the finish that writes it (`landed_entries`).
COME = "come"
NEVER = "never"
UNREAD_WHY = "unread"
LANDED = "landed"

#: What a message tells of an item: that it is due. A dropped build's line is told as
#: `dropped:<wait>:<n>`, the wait and the line of the build's commission. A reminder
#: says which recipient's turn it covers.
TOLD_DUE = "due"
DROPPED_PREFIX = "dropped:"
REMIND_LEAD = "reminder:lead"
REMIND_OWNER = "reminder:owner"
REMINDERS = (REMIND_LEAD, REMIND_OWNER)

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
    `waits_at` and `waits_n` the time and log line that set it, `machine` the machine it
    belongs to; `due_at`, `why` and `reason` say since when and why it is
    due; `unread` maps each wait that can't be read to when that was first written;
    `taken_by` is the machine that took it over and `taken_at` when; `stage` is the
    stage an item starts, `<project>/<slug>:B<n>`, None for words; `tellings` are
    its messages since `waits_at`, oldest first; `passed` the names it passed over
    since then, because they can't get mail; `told` what was delivered of it since then
    (`TOLD_DUE`, a dropped build's line). `landed_stage` identifies the stage whose
    landing left this item, even if its wait changes."""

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
    waits_n: int = 0
    stage: str | None = None
    landed_stage: str | None = None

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

    def delivered(self, *, reminder: bool) -> Telling | None:
        """The last delivery about this item's due work, in the requested telling."""
        return max((one for one in self.tellings if one.delivered
                    and any(item_id == self.id and not what.startswith(DROPPED_PREFIX)
                            and (what in REMINDERS) == reminder
                            for item_id, what in one.items)),
                   key=lambda one: one.ended_at or one.at, default=None)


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

    def of_round(self, name: str) -> list[Item]:
        """The round's open items, due before waiting and oldest first in each."""
        return sorted((one for one in self.open() if one.round == name),
                      key=lambda one: (one.state, one.due_at or one.waits_at or one.at))

    def next_id(self) -> str:
        """The id the next item takes: one past the highest ever given."""
        return f"D{max((one.number for one in self.items if is_id(one.id)), default=0) + 1}"


def is_id(text: object) -> bool:
    """Whether `text` is an item's id, `D<n>`."""
    return isinstance(text, str) and ID.fullmatch(text) is not None


def _is_key(text: object) -> bool:
    return is_id(text) or (isinstance(text, str) and WAIT_KEY.fullmatch(text) is not None)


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
        if isinstance(one, Mapping) and _is_key(one.get("id")) \
                and isinstance(one.get("told"), str):
            found.append((one["id"], one["told"]))
    return tuple(found)


def fold(events: Iterable[Mapping], *, seeds: Iterable[Item] = ()) -> Listing:
    """The list a project's log `events` holds. `seeds` are items no `later.added`
    writes, a round's done-when waits, which the events then move as any other."""
    found: dict[str, Item] = {one.id: one for one in seeds}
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
                stage = event.get("stage")
                landed_stage = _said(event.get("landed_stage"))
                found[item_id] = Item(
                    id=item_id, text=str(event.get("text") or ""),
                    until=_strings(event.get("until")), round=_said(event.get("round")),
                    owner=_said(event.get("owner")), by=str(event.get("actor") or ""),
                    at=at, machine=str(event.get("machine") or ""),
                    record=_said(event.get("record")), waits_at=at,
                    waits_n=int(event.get("n") or 0),
                    stage=stage if landed_stage is None and needs.is_need(stage) else None,
                    landed_stage=landed_stage)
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
                item, until=_strings(event.get("until")), waits_at=at,
                waits_n=int(event.get("n") or 0), state=WAITING,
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
    if item.stage is not None:
        found["stage"] = item.stage
    if item.landed_stage is not None:
        found["landed_stage"] = item.landed_stage
    if item.due_at is not None:
        found.update(due_at=item.due_at, why=item.why, reason=item.reason)
    return found


def items(folded: states.State):
    """The index's rows of a project's log: `(id, body)` for each item not ended."""
    for item in listing_of(folded).open():
        yield item.id, body(item)


# -- reading a project's list ------------------------------------------------------------

def read(project: str, *, settings=None) -> tuple[folders.Home, Listing]:
    """The project `project` and its list, read now. Raises `Unreadable` for a project
    log that can't be read, and what `folders.home` raises."""
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    return home, _read_home(home)


def _read_home(home: folders.Home) -> Listing:
    try:
        events = log.read(log.project_log(home.rounds_dir))
    except NoLog:
        events = []
    return fold(events)


def age_s(since: str, now_s: float) -> int:
    """How long ago the stamp `since` was at `now_s`, in seconds; 0 for one that can't
    be read."""
    from moxi import times

    try:
        return max(0, int(now_s - times.read_local(since)))
    except (TypeError, ValueError):
        return 0


def age(seconds: int) -> str:
    """An age in words: days, else hours, else minutes."""
    days, rest = divmod(int(seconds), 86400)
    if days:
        return f"{days} day{'' if days == 1 else 's'}"
    hours = rest // 3600
    if hours:
        return f"{hours} hour{'' if hours == 1 else 's'}"
    return f"{rest // 60} min"


def waits_said(item: Item) -> str:
    """What the item waits for, in words."""
    return ", ".join(reaching.said(one) for one in item.until) or "nothing"


def line(item: Item, now_s: float) -> str:
    """The item in a line: its id, state and age, what it waits for, its words, and its
    round and owner."""
    if item.state == ENDED_STATE and item.ended is not None:
        head = f"{item.id}   {item.ended.how} {age(age_s(item.ended.at, now_s))} ago"
    elif item.state == DUE_STATE:
        head = (f"{item.id}   due {age(age_s(item.due_at or item.at, now_s))}: "
                f"{item.reason or item.why}")
    else:
        head = (f"{item.id}   waiting {age(age_s(item.waits_at or item.at, now_s))} for "
                f"{waits_said(item)}")
    tail = "".join(f"   {name}" for name in (
        item.round and f"round {item.round}", item.owner and f"owner {item.owner}") if name)
    return f"{head}   {item.text}{tail}"


def data(item: Item, project: str, now_s: float) -> dict:
    """The item as one object for `--json`."""
    found = {"project": project, "id": item.id, "state": item.state, "text": item.text,
             "until": list(item.until), "round": item.round, "owner": item.owner,
             "by": item.by, "at": item.at, "machine": item.acting_machine,
             "record": item.record, "waits_at": item.waits_at,
             "age_s": age_s(item.waits_at or item.at, now_s),
             "due_at": item.due_at, "why": item.why, "reason": item.reason,
             "told": list(item.told), "stage": item.stage, "landed_stage": item.landed_stage}
    if item.ended is not None:
        found["ended"] = {"how": item.ended.how, "record": item.ended.record,
                          "reason": item.ended.reason, "by": item.ended.by,
                          "at": item.ended.at}
    return found


# -- who hears of it ---------------------------------------------------------------------

#: Where the name an item is with comes from, in the order a message follows.
OWNER = "owner"
ROUND_LEAD = "round"
PROJECT_LEAD = "project"
QUEUE_OWNER = "queue"
FROM_WORDS = {OWNER: "its owner", ROUND_LEAD: "its round's lead",
              PROJECT_LEAD: "the project's lead", QUEUE_OWNER: "comms' queue owner"}


def names(item: Item, project: str, *, settings=None,
          queue_owner: Callable[[], str | None] | None = None) -> list[tuple[str, str]]:
    """The names a message about `item` goes to, in order, each with where it came from
    (one of `FROM_WORDS`): its owner; its round's own lead while the round is open;
    the project's lead; comms' queue owner, which `queue_owner` reads (comms' own when
    left out). A name comes once, at its first place. Leads are read now, so a changed
    lead is followed. Raises only `UnfencedTest`."""
    found: list[tuple[str, str]] = []

    def put(name: object, where: str) -> None:
        if isinstance(name, str) and name and all(name != had for had, _ in found):
            found.append((name, where))

    put(item.owner, OWNER)
    project_lead = None
    try:
        project_lead = folders.home(project, settings).lead
    except UnfencedTest:
        raise
    except RoundsError:
        pass
    if item.round:
        try:
            folded = needs.round_state(needs.log_of(item.round, settings=settings))
            if folded.status == states.OPEN:
                chosen = leads.of(folded, None)
                put(chosen and chosen["name"], ROUND_LEAD)
        except UnfencedTest:
            raise
        except RoundsError:
            pass
    put(project_lead, PROJECT_LEAD)
    put(_queue_owner() if queue_owner is None else queue_owner(), QUEUE_OWNER)
    return found


def _queue_owner() -> str | None:
    """comms' queue owner, None with no comms or a read that raises."""
    from . import telling

    api = telling.comms_api()
    if api is None:
        return None
    try:
        return str(api.queue_owner() or "") or None
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- an unreadable policy reads as no owner
        return None


def reminder_names(item: Item, first: Telling, lead: str | None) -> list[tuple[str, str]]:
    """Each still-owed reminder as (what, recipient). An unowned item stays with the
    recipient who heard it. One delivery can cover both roles at the same address."""
    reminded = {one.to for one in item.tellings if one.delivered and any(
        item_id == item.id and what in REMINDERS for item_id, what in one.items)}
    owner = item.owner if item.owner and item.owner not in item.passed else first.to
    return [(what, name) for what, name in ((REMIND_OWNER, owner), (REMIND_LEAD, lead))
            if name and name not in item.passed and name not in reminded
            and not item.was_told(what)]


def waits_on_operator(item: Item, home: folders.Home, *, settings, now_s: float) -> bool:
    """Whether a due item has no way to send its first message or has waited out its
    last message."""
    if item.state != DUE_STATE or stage_is_waiting(item, settings=settings):
        return False
    first = item.delivered(reminder=False)
    if first is None:
        from . import telling

        if telling.comms_api() is None:
            return True
        return not any(name not in item.passed for name, _ in names(
            item, home.project, settings=settings))
    days = own.round_setting(settings, home.project, "later_again_days")
    last = item.delivered(reminder=True)
    if days and reminder_names(item, first, home.lead):
        return False
    if days and last is None:
        return True  # Every reminder recipient is out of reach.
    last = last or first
    return age_s(last.ended_at or last.at, now_s) >= (days or DEFAULT_AGAIN_DAYS) * DAY_S


def stage_is_waiting(item: Item, *, settings) -> bool:
    """Whether the build is already in hand, held, or waiting for the queue or a need."""
    if item.stage is None:
        return False
    from . import starting

    name, stage = needs.split(item.stage)
    plan = starting.planned(name, stage, settings=settings)
    if plan.how in (starting.PLAN_BUILT, starting.PLAN_PARKED, starting.PLAN_RESUME):
        return True
    return item.why == COME and plan.how in (starting.PLAN_WAITING, starting.ALL_PLANNED)


def hears(item: Item, project: str, *, settings=None,
          queue_owner: Callable[[], str | None] | None = None) -> str:
    """Who hears of `item` once it is due, in words: the first of `names` not passed
    over, else that nobody is there yet and where it reads due."""
    recipients = names(item, project, settings=settings, queue_owner=queue_owner)
    return _hears(item, project, recipients)


def _hears(item: Item, project: str, recipients: list[tuple[str, str]]) -> str:
    for name, where in recipients:
        if name not in item.passed:
            return f"{name} ({FROM_WORDS[where]})"
    return ("nobody yet: no owner, lead or queue owner is named, so it reads due in "
            f"moxi rounds next and moxi rounds later list {project}")


def hears_at_add(item: Item, project: str, *, settings=None) -> str:
    """Who hears first while the item's round is open and if it ends first."""
    recipients = names(item, project, settings=settings)
    said = _hears(item, project, recipients)
    if recipients and recipients[0][1] == ROUND_LEAD:
        return (f"{said} while the round is open, otherwise the project's lead "
                "or comms' queue owner")
    return said


def for_next(name: str, register: states.State | None, *, settings=None,
             now_s: float | None = None) -> tuple[list[dict], int]:
    """The round's waiting item count and the due rows `next` ends with: those of
    the round, and those of its project with no round or with nobody to tell."""
    import time

    now_s = time.time() if now_s is None else now_s
    if register is None:
        return [], 0
    project = name.partition("/")[0]
    listing = listing_of(register)
    found = []
    waiting = 0
    for item in listing.open():
        if item.state != DUE_STATE:
            waiting += item.round == name
            continue
        told = names(item, project, settings=settings)
        nobody = all(one in item.passed for one, _ in told)
        if item.round != name and not (item.round is None or nobody):
            continue
        said = _hears(item, project, told)
        found.append({"project": project, "id": item.id, "text": item.text,
                      "round": item.round, "why": item.why, "reason": item.reason,
                      "hears": said,
                      "line": f"later: {project} {item.id} due "
                              f"{age(age_s(item.due_at or item.at, now_s))}: "
                              f"{item.reason or item.why}; {item.text}; tells {said}"})
    return found, waiting


def gather(target: str | None, *, ended: bool = False, settings=None
           ) -> tuple[list[tuple[str, Item]], list[str]]:
    """The items `later list` shows: of the project, or of one round of it, or of every
    project; due ones first, then waiting ones, oldest first in each; with `ended` the
    ended ones after them. The project logs include items written on other machines,
    even when the local index has yet to see them. Also gives a line for each project
    that can't be read."""
    settings = own.load() if settings is None else settings
    round_name = None
    if target is None:
        homes, faults = folders.homes(settings)
        unread = [fault.reason for fault in faults]
    else:
        project, _, slug = target.partition("/")
        homes, unread = [folders.home(project, settings)], []
        round_name = target if slug else None
    rows: list[tuple[str, Item]] = []
    for home in homes:
        try:
            listing = _read_home(home)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            if target is not None:
                raise
            unread.append(f"{home.project}: {exc.reason}")
            continue
        for item in listing.items:
            if round_name is not None and item.round != round_name:
                continue
            if item.state == ENDED_STATE and not ended:
                continue
            rows.append((home.project, item))
    order = {DUE_STATE: 0, WAITING: 1, ENDED_STATE: 2}
    rows.sort(key=lambda row: (order[row[1].state],
                               row[1].due_at or row[1].waits_at or row[1].at))
    return rows, unread


# -- the writes --------------------------------------------------------------------------

#: The command that lists a project's items.
LIST_COMMAND = "moxi rounds later list {project}"
_COMMIT = re.compile(r"[0-9a-f]{7,40}")
_STAGE = re.compile(r"B[1-9][0-9]*")


@dataclass(frozen=True)
class Changed:
    """What a write of the list wrote: the item as it reads after it, the `event`
    written, the project, and each after-append callback that raised."""

    item: Item
    event: dict
    project: str
    failed: tuple = ()


def _target(target: str, settings) -> tuple[folders.Home, str | None]:
    """The project's home and the round of `target`, a project or `<project>/<slug>`.
    A round must have a log that can be read. Raises `RoundsError` otherwise."""
    if not isinstance(target, str) or not target.strip():
        raise BadArgument("name the project or round the item is put off in",
                          "give PROJECT, or ROUND as <project>/<slug>")
    if "/" not in target:
        return folders.home(target, settings), None
    project, slug = folders.split(target)
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    try:
        needs.round_state(needs.log_of(name, settings=settings))
    except NoLog:
        raise NoRound(name) from None
    return home, name


def _waits(until: Sequence[str], round_name: str | None, *, settings, now_s,
           again: str) -> tuple[str, ...]:
    """The waits given, as an item keeps them, each read now. Raises `BadArgument` for
    none, or one that can't be read, and `Refused` for one that isn't there, has come
    or can never come."""
    if not until:
        raise BadArgument("an item says what it waits for",
                          f"give it with --until: {reaching.FORMS}")
    kept = tuple(dict.fromkeys(reaching.parse(one, round_name=round_name, now_s=now_s)
                               for one in until))
    unmet = [found for found in (_wait_unmet(one, settings=settings, now_s=now_s,
                                             again=again) for one in kept) if found]
    if unmet:
        raise Refused(unmet)
    return kept


def _wait_unmet(wait: str, *, settings, now_s, again: str) -> Unmet | None:
    reach = reaching.read(wait, settings=settings, now_s=now_s)
    name = reaching.round_of(wait)
    if reach.answer == reaching.WAITING:
        return None
    if reach.answer == reaching.UNREAD:
        project = reaching.project_of(wait)
        return Unmet(f"{reaching.said(wait)} can't be read: {reach.reason}",
                     f"moxi rounds show {name}" if name else
                     f"moxi rounds list {project} --questions" if project else again)
    if reach.missing:
        return Unmet(reach.reason, f"moxi rounds show {name}" if name else
                     f"moxi rounds list {reaching.project_of(wait)} --questions")
    if reaching.kind_of(wait) in (reaching.STAGE, reaching.INSTALLED) \
            and reach.answer == reaching.NEVER:
        stage = needs.split(wait.removeprefix(reaching.INSTALLED_PREFIX))[1]
        try:
            in_plan, said = reaching.stage_in_plan(name, stage, settings=settings)
        except UnfencedTest:
            raise
        except RoundsError:
            in_plan, said = True, ""
        if not in_plan:
            return Unmet(said, f"moxi rounds show {name}")
    what = "has come" if reach.answer == reaching.COME else "can never come"
    return Unmet(f"{reaching.said(wait)} {what}: {reach.reason}",
                 f"do it now, or name another wait: {again}")


def add(target: str, text: str, *, until: Sequence[str], by: str, owner: str | None = None,
        record: str | None = None, settings=None, at: str | None = None,
        now_s: float | None = None, machine: str | None = None,
        wait_s: float = write.WAIT_S) -> Changed:
    """Put an item on the list of the project of `target`: a project, or a round
    `<project>/<slug>`, which becomes the item's round. `text` says in words what is put
    off, `until` what it waits for (each as `reaching.parse` reads it), `owner` who hears
    of it first, `record` where the user asked for the work. The item belongs to
    `machine`, this one when left out.

    A `text` that is a stage (`B<n>` of the round `target`, `<slug>:B<n>` in
    the target's project, or `<project>/<slug>:B<n>`)
    names a build to start in place of words: the item is the leave to start it once
    its waits came and it is all planned, and it may wait for nothing more (`until`
    empty).

    Raises `BadArgument` for no words, no wait for words, a wait code can't read, a
    stage named alone outside a round, an owner's name or a record of no right shape;
    `Refused` for a wait that isn't there, has come or can never come, a stage to start
    that isn't in its round's plan, stands for a child round or has a build, a second
    open item for one stage across project lists, and for the same words open in the
    list from the same round (the refusal names that item)."""
    import time

    if not isinstance(text, str) or not text.strip():
        raise BadArgument("an item says in words what is put off",
                          "give the words: moxi rounds later add PROJECT|ROUND TEXT "
                          "--until WAIT")
    if owner is not None:
        leads.check(owner, f"moxi rounds later add {target} TEXT --until WAIT --owner NAME")
    if record is not None:
        found = pointers.unmet(record, f"moxi rounds later add {target} TEXT --until WAIT "
                                       "--record PTR",
                               names="where the user asked for the work")
        if found is not None:
            raise BadArgument(found.reason, found.fix)
    settings = own.load() if settings is None else settings
    now_s = time.time() if now_s is None else now_s
    home, round_name = _target(target, settings)
    stage = _stage_named(text.strip(), home.project, round_name, target, settings)
    again = f"moxi rounds later add {target} \"{text.strip()}\" --until WAIT"
    kept = (() if stage is not None and not until
            else _waits(until, round_name, settings=settings, now_s=now_s, again=again))
    words = text.strip() if stage is None else f"start {stage}"
    made: list[str] = []

    def not_twice(view):
        for one in fold(view.project_events).open():
            if one.text == words and one.round == round_name:
                return Unmet(f"{one.id} of {home.project} puts off the same already, from "
                             f"{round_name or 'no round'}: {line(one, now_s)}",
                             f"set what it waits for again: moxi rounds later wait "
                             f"{home.project} {one.id} --until WAIT")
        return None

    def entry(view, result):
        made.append(fold(view.project_events).next_id())
        fields = {"id": made[-1], "text": words, "until": list(kept),
                  "machine": machine or places.host()}
        if round_name is not None:
            fields["round"] = round_name
        if owner is not None:
            fields["owner"] = owner
        if record is not None:
            fields["record"] = record
        if stage is not None:
            fields["stage"] = stage
        return write.Entry(ADDED, fields, log=write.PROJECT)

    gates = [not_twice]
    held = nullcontext()
    if stage is not None:
        gates = [lambda view: _startable(stage, settings=settings),
                 lambda view: _stage_duplicate(stage, settings=settings, now_s=now_s)]
        # Take the named round's lock first, even when the item goes in another log.
        # Adds for the same stage share this lock, as does a commission of the stage.
        name, _ = needs.split(stage)
        project, slug = folders.split(name)
        held = write._lock(write.round_lock(project, slug), wait_s)
    with held:
        written = write.record(write.Where(home.project, home.rounds_dir), by=by,
                               gates=gates, event=entry, wait_s=wait_s, at=at)
    return _changed(home, made[-1], written)


def landed_text(stage: str, owed: str, left: Sequence[str]) -> str:
    """The words of the item the landed build of `stage` leaves: what its hand-in says is
    still `owed`, in its own words, and the findings its checker `left` for later, by
    key."""
    said = [f"{stage} landed."]
    if owed:
        said.append(f"Its builder says this is still owed: {owed.rstrip('.')}.")
    if left:
        keys = list(left)
        named = keys[0] if len(keys) == 1 else f"{', '.join(keys[:-1])} and {keys[-1]}"
        said.append(f"Its checker left {named} for later.")
    return " ".join(said)


def is_landed(item: Item) -> bool:
    """Whether `item` is one a landed build left."""
    return item.landed_stage is not None or item.why == LANDED


def landed_entries(listing: Listing, name: str, stage: str, *, owed: str,
                   left: Sequence[str], machine: str) -> list[write.Entry]:
    """The entries that put on a project's list, due at once, the item the landed build
    of `stage` of the round `name` leaves. A retry makes the existing item due if its
    original wait still holds. A build that leaves nothing needs no new item."""
    until = (f"{name}:{stage}",)
    entries: list[write.Entry] = []
    item = next((one for one in listing.items if one.round == name and
                 (one.landed_stage == stage or (one.why == LANDED and one.until == until))),
                None)
    if item is not None:
        if item.state != WAITING or item.until != until:
            return []
        item_id = item.id
    else:
        if not owed and not left:
            return []
        item_id = listing.next_id()
        entries.append(write.Entry(ADDED, {"id": item_id, "text": landed_text(stage, owed, left),
                                          "until": list(until), "round": name,
                                          "machine": machine, "landed_stage": stage},
                                   log=write.PROJECT))
    entries.append(write.Entry(DUE, {"id": item_id, "why": LANDED, "reason": f"{stage} landed"},
                               log=write.PROJECT))
    return entries


def _stage_named(named: str, project: str, round_name: str | None, target: str,
                 settings) -> str | None:
    """The stage an item starts, named in full, or None for words. Raises
    `BadArgument` for a stage named alone outside a round."""
    if _STAGE.fullmatch(named):
        if round_name is None:
            raise BadArgument(f"{named} names a stage of no round",
                              f"name the round: moxi rounds later add {target}/<slug> "
                              f"{named}, or give it as <project>/<slug>:{named}")
        return f"{round_name}:{named}"
    local = f"{project}/{named}"
    if needs.is_need(local):
        return local
    if not needs.is_need(named):
        return None
    name, stage = needs.split(named)
    project, slug = folders.split(name)
    return f"{folders.home(project, settings).project}/{slug}:{stage}"


def _stage_duplicate(stage: str, *, settings, now_s: float) -> Unmet | None:
    """An open item for this stage in any readable project list."""
    rows, _unread = gather(None, settings=settings)
    for project, one in rows:
        if one.stage == stage:
            return Unmet(f"{one.id} of {project} starts {stage} already: "
                         f"{line(one, now_s)}",
                         f"set what it waits for again: moxi rounds later wait "
                         f"{project} {one.id} --until WAIT")
    return None


def _startable(stage: str, *, settings) -> Unmet | None:
    """Why the stage `stage` can't be one an item starts: its round can't be read or has
    ended, or the stage isn't in its plan, stands for a child round or has a build."""
    from . import stages as plan

    name, stage_id = needs.split(stage)
    show = f"moxi rounds show {name}"
    try:
        folded = needs.round_state(needs.log_of(name, settings=settings))
    except UnfencedTest:
        raise
    except RoundsError as exc:
        return Unmet(f"{name} can't be read: {exc.reason}", show)
    if folded.status == states.IDEA:
        return Unmet(f"{name} is an idea; say go first",
                     f"moxi rounds go {name} --said TEXT")
    if states.ended(folded.status):
        return Unmet(f"{name} has ended ({folded.status}), so {stage_id} won't start", show)
    in_plan, said = reaching.stage_in_plan(name, stage_id, settings=settings)
    if not in_plan:
        return Unmet(said, show)
    found = plan.find(folded, stage_id)
    if found is not None and found.round is not None:
        return Unmet(f"{stage_id} stands for the round {found.round}, which has no build",
                     f"moxi rounds next {found.round}")
    if plan.build_of(folded, stage_id) is not None:
        return Unmet(f"{stage_id} of {name} has a build that is open or finished, so "
                     "there is nothing left to start", show)
    return None


def _changed(home: folders.Home, item_id: str, written) -> Changed:
    listing = fold(written.project_events)
    return Changed(item=listing.find(item_id), event=written.events[-1],
                   project=home.project, failed=written.failed)


def _open_item(home: folders.Home, item_id: str, view) -> tuple[Item | None, Unmet | None]:
    """The item `item_id` as the lock found it, or why a write on it is refused: it is
    not on the list, or it ended."""
    found = fold(view.project_events).find(item_id)
    listed = LIST_COMMAND.format(project=home.project)
    if found is None:
        return None, Unmet(f"the list of {home.project} holds no item {item_id}", listed)
    if found.state == ENDED_STATE and found.ended is not None:
        from moxi import times

        return found, Unmet(f"{item_id} of {home.project} ended: {found.ended.how} by "
                            f"{found.ended.by} at {times.moment(found.ended.at)}"
                            + (f" ({found.ended.record or found.ended.reason})"
                               if found.ended.record or found.ended.reason else ""),
                            f"{listed} --ended")
    return found, None


def _project_and_id(target: str, item_id: str, settings) -> folders.Home:
    if not is_id(item_id):
        raise BadArgument(f"{item_id!r} is not an item's id", "give it as D<n>, as "
                          "moxi rounds later list shows it")
    if not isinstance(target, str) or not target.strip():
        raise BadArgument("name the item's project", "give PROJECT")
    return folders.home(target.partition("/")[0], settings)


def _one(home: folders.Home, item_id: str, *, by: str, at: str | None, wait_s: float,
         gate: Callable, entry: Callable) -> Changed:
    held: list[Item] = []

    def found(view):
        item, unmet = _open_item(home, item_id, view)
        if unmet is not None:
            return unmet
        held.append(item)
        return gate(item)

    written = write.record(write.Where(home.project, home.rounds_dir), by=by,
                           gates=[found], event=lambda view, result: entry(held[-1]),
                           wait_s=wait_s, at=at)
    return _changed(home, item_id, written)


def wait(target: str, item_id: str, *, until: Sequence[str], by: str, here: bool = False,
         settings=None, at: str | None = None, now_s: float | None = None,
         machine: str | None = None, wait_s: float = write.WAIT_S) -> Changed:
    """Set what the item `item_id` of the project `target` waits for again: it waits
    anew, its messages count from here, and it belongs to `machine`, this one when left
    out. A stage named alone is of the item's round. With `here` and no `until`, an item
    that names a stage keeps its waits, unread, and only moves to this machine, which
    then starts it. Raises as `add` does for the waits, `BadArgument` for `here` on an
    item of words, and `Refused` for an item not on the list or ended."""
    import time

    settings = own.load() if settings is None else settings
    now_s = time.time() if now_s is None else now_s
    home = _project_and_id(target, item_id, settings)
    _, listing = read(home.project, settings=settings)
    known = listing.find(item_id)
    again = f"moxi rounds later wait {home.project} {item_id} --until WAIT"
    if here and known is not None and known.stage is None:
        raise BadArgument(f"--here moves an item that starts a build, and {item_id} of "
                          f"{home.project} names none", f"set what it waits for: {again}")
    kept = (known.until if here and not until and known is not None
            else _waits(until, known.round if known else None, settings=settings,
                        now_s=now_s, again=again))
    return _one(home, item_id, by=by, at=at, wait_s=wait_s, gate=lambda item: None,
                entry=lambda item: write.Entry(WAITS, {
                    "id": item_id, "until": list(kept),
                    "machine": machine or places.host()}, log=write.PROJECT))


def _record_unmet(record: str, *, settings, again: str) -> Unmet | None:
    """Why `record` can't show that an item is done: it is no pointer, commit or stage
    of a round, or the stage is in no plan."""
    if pointers.shape(record) is not None or _COMMIT.fullmatch(record):
        return None
    if needs.is_need(record):
        name, stage = needs.split(record)
        try:
            in_plan, said = reaching.stage_in_plan(name, stage, settings=settings)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            return Unmet(f"{record}: {exc.reason}", f"moxi rounds show {name}")
        return None if in_plan else Unmet(said, f"moxi rounds show {name}")
    return Unmet(f"{record!r} shows nothing: give a pointer ({pointers.SHAPES}), a commit, "
                 "or the stage the work became, <project>/<slug>:B<n>", again)


def done(target: str, item_id: str, *, record: str, by: str, settings=None,
         at: str | None = None, wait_s: float = write.WAIT_S) -> Changed:
    """End the item `item_id` of the project `target` as done, with `record`: a pointer,
    a commit, or the stage the work became, which must be in its round's plan. Raises
    `BadArgument` for no record, and `Refused` for one that shows nothing, and for an
    item not on the list or ended."""
    settings = own.load() if settings is None else settings
    home = _project_and_id(target, item_id, settings)
    again = f"moxi rounds later done {home.project} {item_id} --record PTR"
    if not isinstance(record, str) or not record.strip():
        raise BadArgument("an item is done with what shows it", again)
    return _one(home, item_id, by=by, at=at, wait_s=wait_s,
                gate=lambda item: _record_unmet(record, settings=settings, again=again),
                entry=lambda item: write.Entry(ENDED, {"id": item_id, "how": DONE,
                                                       "record": record},
                                               log=write.PROJECT))


def remove(target: str, item_id: str, *, reason: str, by: str, record: str | None = None,
           settings=None, at: str | None = None, wait_s: float = write.WAIT_S) -> Changed:
    """Take the item `item_id` of the project `target` off the list, with the reason.
    One the user asked for is removed only with `record`, a pointer to where they said
    so. Raises `BadArgument` for no reason or a record of no right shape, and `Refused`
    for an item the user asked for with no record, and one not on the list or ended."""
    settings = own.load() if settings is None else settings
    home = _project_and_id(target, item_id, settings)
    again = f"moxi rounds later remove {home.project} {item_id} --reason TEXT"
    if not isinstance(reason, str) or not reason.strip():
        raise BadArgument("an item is removed with the reason", again)
    if record is not None:
        found = pointers.unmet(record, f"{again} --record PTR")
        if found is not None:
            raise BadArgument(found.reason, found.fix)

    def asked(item: Item) -> Unmet | None:
        if item.record is None or record is not None:
            return None
        return Unmet(f"{item_id} was asked for by the user ({item.record}), and is removed "
                     "only with a pointer to where they said it can go",
                     f"{again} --record PTR")

    fields = {"id": item_id, "how": REMOVED, "reason": reason}
    if record is not None:
        fields["record"] = record
    return _one(home, item_id, by=by, at=at, wait_s=wait_s, gate=asked,
                entry=lambda item: write.Entry(ENDED, fields, log=write.PROJECT))


def installs_seen(project: str, *, prefix: str | None = None) -> bool:
    """Whether a landing of `project` can leave an install step here: this environment
    (`prefix`, this process's when left out) has a source record naming the project's
    checkout. When not, `installed:` means no more than finished. Raises only
    `UnfencedTest`."""
    from pathlib import Path

    from moxi import source

    try:
        _key, root = folders.root(project)
        found = source.read(prefix)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- what can't be read shows no install step
        return False
    if not isinstance(found, Mapping):
        return False
    for one in found.get("sources") or ():
        if not isinstance(one, Mapping):
            continue
        for path in (one.get("repo"), one.get("root")):
            try:
                if path and Path(path).resolve() == Path(root).resolve():
                    return True
            except (OSError, TypeError, ValueError):
                continue
    return False


__all__ = ["ADDED", "UNREAD", "DUE", "TAKEN", "TELLING", "TOLD", "WAITS", "ENDED", "TYPES",
           "ID", "WAITING", "DUE_STATE", "ENDED_STATE", "DONE", "REMOVED", "STARTED", "ENDS",
           "COME", "NEVER", "UNREAD_WHY", "LANDED", "WAIT_KEY", "TOLD_DUE", "DROPPED_PREFIX", "CLOSED", "KIND",
           "OWNER", "ROUND_LEAD", "PROJECT_LEAD", "QUEUE_OWNER", "FROM_WORDS", "LIST_COMMAND",
           "Telling", "Ended", "Item", "Listing", "Changed",
           "add", "age", "age_s", "body", "data", "done", "fold", "for_next", "gather", "hears",
           "hears_at_add", "installs_seen",
           "is_id", "is_landed", "items", "landed_entries", "landed_text", "line",
           "listing_of", "names", "read", "remove", "wait",
           "waits_said"]
