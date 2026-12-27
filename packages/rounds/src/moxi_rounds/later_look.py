"""The look: the pass that reads what each put-off item waits for, marks it due once
that has come, never can, or could not be read for a day, and messages the name it is
with.

**Woken** by every rounds command that wrote something (`cli.main`, as its last step,
with its locks let go), by the queue's tick and the notices pass (`driving._drive_due`,
before any switch is read), and inside a finish by its mark alone (`mark`), since the
merge queue holds the repo's finish lock there; the landing process looks when it ends.
No switch turns it off. It asks what is true now, so a moment no look ran for is found
by the next.

**One look at a time.** A look first sets a "look again" mark, then tries its lock
without waiting. The holder clears the mark before it reads and goes round again while
the mark is set at the end, and looks at the mark once more after it let the lock go.

**What it reads.** With no open item, one query of the index. Otherwise the logs of the
projects that have one, and for each wait the reader of a wait (`reaching.read`). A
round's log is read again only when its size, time or file id changed since the look
that left the item waiting there; that memory (`later-look.json` in rounds' state
folder) holds nothing for an `installed:` wait, carries the reader's version, and is
dropped every 30 minutes, when the look also reads every project's log.

**Acted on once.** `later.unread` and `later.due` are written under the project's lock
while the item waits; `later.telling` (the items, the recipient, the key, the text)
before comms is asked to send; `later.told` with how it ended. A look that dies is taken
up by the next, which sends the same key and text again.

**Machines.** The machine that wrote an item acts for it. Another one, reading the logs
alone, writes `later.taken` once the item has been due for a day and no message about it
was delivered, then acts for it; the writer's machine then sends nothing more for it.

**Never fails its caller.** An error leaves the item to the next look; each item it
noticed is said in one line on stderr, so a command's output and its `--json` stay as
they are.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from moxi import files, store

# keep-sorted start
from . import folders
from . import later
from . import log
from . import needs
from . import paths
from . import places
from . import reaching
from . import settings as own
from . import state as states
from . import telling
from . import write
from .errors import RoundsError
from .errors import UnfencedTest
# keep-sorted end

#: The look's files: its memory and its "look again" mark in rounds' state folder, its
#: lock in the locks folder.
MEMORY_FILE = "later-look.json"
MARK_FILE = "later-look.again"
LOCK_FILE = "later-look.lock"
#: The reader's version: a memory of another is dropped whole.
VERSION = 3
#: How often what the memory holds of the logs is dropped, and every project read.
SWEEP_S = 1800.0
DAY_S = 86400.0
HOUR_S = 3600.0
#: The most items one message holds.
MOST = 10
#: Leave room for the routing line within Comms' 16,000-character cap.
BODY_MAX_CHARS = 15_000
PREVIEW_CHARS = 240
#: The actor of what the look writes, and the first segment of its keys.
ACTOR = "look"
KEY = "later"
#: How comms said a send ended where the next name is told: it can't get mail.
NO_MAIL = ("never-bound", "send-only")
REFUSED = "resolve-refused"
#: The states of a name, as comms gives them, under which a refused name is over.
GONE = ("free", "retired")


def _say(text: str) -> None:
    print(text, file=sys.stderr)


@dataclass
class _Look:
    settings: Any
    comms: Any
    env: Any
    say: Callable[[str], None]
    now_s: float
    machine: str
    attempted: set[tuple[str, str]]
    memory: dict = field(default_factory=dict)
    sweep: bool = False
    dropped: dict = field(default_factory=dict)  # (project, id) -> [(told, words)]
    _loaded: tuple[Any | None, int] | None = None

    def api(self) -> tuple[Any | None, int]:
        if self._loaded is None:
            if self.comms is telling.LOAD:
                self._loaded = telling.comms_at()
            elif self.comms is None:
                self._loaded = (None, 0)
            else:
                self._loaded = (self.comms, telling.HEADS_UP_INTERFACE)
        return self._loaded


@dataclass(frozen=True)
class _Place:
    """Where the items a look acts on stand: a project's own log, its put-off list; or
    an open round's log (`slug`), for its done-when waits, which are no items but
    whose due, tellings and how they ended are written there under their keys."""

    home: folders.Home
    slug: str | None = None

    @property
    def project(self) -> str:
        return self.home.project

    @property
    def name(self) -> str:
        """The project, or the round `<project>/<slug>`."""
        return self.project if self.slug is None else f"{self.project}/{self.slug}"

    @property
    def log(self) -> str:
        return write.PROJECT if self.slug is None else write.ROUND

    def where(self) -> write.Where:
        return write.Where(self.project, self.home.rounds_dir, self.slug)

    def fold(self, view) -> later.Listing:
        """The items as a write's `view` reads the log."""
        if self.slug is None:
            return later.fold(view.project_events)
        return _waits_listing(self.name, view.state)

    def read(self, ctx: _Look) -> later.Listing:
        """The items as the log says now."""
        if self.slug is None:
            return later.read(self.project, settings=ctx.settings)[1]
        return _waits_listing(self.name, needs.round_state(
            needs.log_of(self.name, settings=ctx.settings)))


def _waits_listing(name: str, folded: states.State) -> later.Listing:
    """The done-when waits of the round `name` whose `until` code can read, as items
    its log moves (`later.fold`'s seeds): each belongs to the machine its build was
    made on. Empty once the round is not open."""
    from . import builds, waits

    if folded.status != states.OPEN:
        return later.Listing()
    seeds = []
    for one in waits.open_of(folded):
        until = waits.until_of(one, name)
        if until is None:
            continue
        build = builds.current(folded, one.stage)
        host = None if build is None else next(
            (event.get("host") for event in folded.history if event.get("n") == build.n),
            None)
        seeds.append(later.Item(
            id=one.key, text=one.text, until=(until,), round=name, owner=None,
            by=str(one.by or ""), at=one.at, machine=str(host or ""), waits_at=one.at,
            waits_n=one.raised))
    return later.fold(folded.history, seeds=seeds)


# -- the lock and the mark ---------------------------------------------------------------

def _mark_path(env=None):
    return paths.state_dir(env) / MARK_FILE


def mark(env=None) -> None:
    """Set the "look again" mark, for the next look to take up. Raises only
    `UnfencedTest`."""
    try:
        path = _mark_path(env)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    except UnfencedTest:
        raise
    except OSError as exc:
        _say(f"later: the look's mark can't be set ({exc})")


def _take_mark(env) -> bool:
    try:
        _mark_path(env).unlink()
    except FileNotFoundError:
        return False
    return True


def look(*, settings=None, comms=telling.LOAD, env=None,
         say: Callable[[str], None] | None = None, now_s: float | None = None,
         machine: str | None = None) -> None:
    """Run the look, or leave the mark to the look that runs now. `comms` is comms'
    teller (`telling.LOAD` to load it, None for none). Raises only `UnfencedTest`."""
    say = say or _say
    try:
        mark(env)
        attempted: set[tuple[str, str]] = set()
        while True:
            try:
                with files.lock(paths.locks_dir(env) / LOCK_FILE, timeout_s=0):
                    while _take_mark(env):
                        _pass(_Look(
                            settings=own.load() if settings is None else settings,
                            comms=comms, env=env, say=say,
                            now_s=time.time() if now_s is None else now_s,
                            machine=machine or places.host(), attempted=attempted))
            except files.LockTimeout:
                return
            if not _mark_path(env).exists():
                return
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the look never fails its caller
        say(f"later: the look stopped ({type(exc).__name__}: {exc}); the next look "
            "takes it up")


def after_command(written, *, say: Callable[[str], None] | None = None) -> None:
    """The look after a rounds command, when it wrote something. Raises only
    `UnfencedTest`."""
    if written:
        look(say=say)


# -- the memory --------------------------------------------------------------------------

def _memory_path(env=None):
    return paths.state_dir(env) / MEMORY_FILE


def _load(ctx: _Look) -> None:
    try:
        found = json.loads(_memory_path(ctx.env).read_bytes())
    except (OSError, ValueError):
        found = {}
    if not isinstance(found, dict) or found.get("version") != VERSION:
        found = {}
    for name in ("kept", "seen_due", "faults"):
        if not isinstance(found.get(name), dict):
            found[name] = {}
    swept = found.get("swept_at")
    if not isinstance(swept, (int, float)) or ctx.now_s - swept >= SWEEP_S:
        found["kept"], found["swept_at"], ctx.sweep = {}, ctx.now_s, True
    found["version"] = VERSION
    found["seen_due"] = {key: at for key, at in found["seen_due"].items()
                         if isinstance(at, (int, float)) and ctx.now_s - at < 30 * DAY_S}
    ctx.memory = found


def _save(ctx: _Look) -> None:
    try:
        files.atomic_write(_memory_path(ctx.env), json.dumps(ctx.memory, sort_keys=True))
    except OSError as exc:
        ctx.say(f"later: the look's memory can't be written ({exc})")


# -- the pass ----------------------------------------------------------------------------

def _pass(ctx: _Look) -> None:
    from . import index

    _load(ctx)
    held = index.holder_rows(later.KIND, env=ctx.env)
    projects = list(dict.fromkeys([*(held or ()), *ctx.memory["faults"]]))
    if held is None or ctx.sweep:
        homes, _faults = folders.homes(ctx.settings)
        projects = list(dict.fromkeys([*projects, *(one.project for one in homes)]))
    with needs.reading():
        for project in projects:
            try:
                _project(ctx, project, refresh=bool(held and held.get(project)))
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 -- one project never stops the rest
                ctx.say(f"later: {project} can't be looked at now ({exc}); the next look "
                        "takes it up")
        for project, slug in index.wait_rounds(env=ctx.env) or ():
            try:
                _round(ctx, project, slug)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 -- one round never stops the rest
                ctx.say(f"later: {project}/{slug} can't be looked at now ({exc}); the "
                        "next look takes it up")
    _save(ctx)


def _project(ctx: _Look, project: str, *, refresh: bool) -> None:
    from . import index

    try:
        home = needs.home(project, ctx.settings)
    except UnfencedTest:
        raise
    except RoundsError:  # a project rounds can't place: its own commands say so
        return
    if refresh:
        try:
            index.refresh(home.project, home.rounds_dir, env=ctx.env)
        except (sqlite3.Error, OSError, store.StoreError):
            pass  # The project's log can still answer.
    try:
        home, listing = later.read(project, settings=ctx.settings)
    except UnfencedTest:
        raise
    except RoundsError as exc:
        _unreadable(ctx, project, exc.reason)
        return
    ctx.memory["faults"].pop(project, None)
    _items(ctx, _Place(home), listing)


def _round(ctx: _Look, project: str, slug: str) -> None:
    """Look at the done-when waits of the open round `project/slug`."""
    from . import index

    try:
        home = needs.home(project, ctx.settings)
    except UnfencedTest:
        raise
    except RoundsError:
        return
    try:
        index.refresh(home.project, home.rounds_dir, slug, env=ctx.env)
    except (sqlite3.Error, OSError, store.StoreError):
        pass  # The round's log can still answer.
    place = _Place(home, slug)
    _items(ctx, place, place.read(ctx))


def _items(ctx: _Look, place: _Place, listing: later.Listing) -> None:
    if not listing.open():
        return
    for item in listing.open():
        try:
            _item(ctx, place, item)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- the item is left to the next look
            ctx.say(f"later: {place.name} {item.id} can't be looked at now ({exc}); the "
                    "next look takes it up")
    # A name that can't get mail passes the item on. Each name has one turn to hear
    # from this project in a look.
    for _name in range(len(later.FROM_WORDS)):
        if not _send(ctx, place, place.read(ctx)):
            break


def _unreadable(ctx: _Look, project: str, reason: str) -> None:
    """A project's log that can't be read hides its items: its lead is told once."""
    api, _ = ctx.api()
    if api is None:
        return
    faults = ctx.memory["faults"]
    fault = faults.get(project)
    if not isinstance(fault, dict) or fault.get("reason") != reason:
        fault = {}
    if fault.get("sent") or ctx.now_s < fault.get("retry_at", 0):
        return
    if "key" not in fault or "retry_at" in fault:
        lead = folders.home(project, ctx.settings).lead
        fault = faults[project] = {"reason": reason, "key": uuid.uuid4().hex, "to": lead}
        _save(ctx)
    text = (f"The log of {project} can't be read, so its put-off items are hidden and no "
            f"look reads them: {reason}. Mend the log, and they come back as they were.")
    key = (KEY, "unreadable", project, fault["key"])
    lead = fault["to"]
    told = _tell(api, key, [lead] if lead else [], text, to_queue_owner=not lead)
    if told.state == "sent":
        fault["sent"] = True
    elif told.state != "trying":
        fault["retry_at"] = ctx.now_s + HOUR_S


# -- an item -----------------------------------------------------------------------------

def _record(ctx: _Look, place: _Place, entries: Callable[[later.Listing], list]):
    return write.record(place.where(), by=ACTOR,
                        event=lambda view, _result: entries(place.fold(view)) or None,
                        env=ctx.env)


def _same(item: later.Item) -> Callable[[later.Listing], later.Item | None]:
    """The item as the lock finds it, while it is the one this look read."""
    def found(listing: later.Listing) -> later.Item | None:
        now = listing.find(item.id)
        if now is None or now.state != item.state or now.waits_n != item.waits_n:
            return None
        return now
    return found


def _reads(ctx: _Look, place: _Place, item: later.Item) -> list[reaching.Reach]:
    found = []
    for wait in item.until:
        mine = f"{place.name}/{item.id}/{item.waits_n}/{wait}"
        try:
            path = reaching.log_of(wait, settings=ctx.settings)
        except UnfencedTest:
            raise
        except RoundsError:
            path = None
        before = needs.stamp(path) if path is not None else None
        kept = ctx.memory["kept"].pop(mine, None)
        if before is not None and _unchanged(kept, path, before):
            ctx.memory["kept"][mine] = kept
            found.append(reaching.Reach(wait, reaching.WAITING, "unchanged", kept=True))
            continue
        reach = reaching.read(wait, settings=ctx.settings, now_s=ctx.now_s)
        if reach.answer == reaching.WAITING and reach.kept and before is not None \
                and not reach.dropped:
            snapshots = ((path, before), *reach.other_logs)
            if all(stamp is not None for _, stamp in snapshots):
                ctx.memory["kept"][mine] = [[str(one), list(stamp)]
                                            for one, stamp in snapshots]
        found.append(reach)
    return found


def _unchanged(kept, path: Path, before: needs.Stamp) -> bool:
    if not isinstance(kept, list) or not kept or kept[0] != [str(path), list(before)]:
        return False
    for entry in kept[1:]:
        if not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[0], str):
            return False
        stamp = needs.stamp(Path(entry[0]))
        if stamp is None or list(stamp) != entry[1]:
            return False
    return True


def _item(ctx: _Look, place: _Place, item: later.Item) -> None:
    mine = f"{place.name}/{item.id}/{item.waits_n}"
    here = item.acting_machine == ctx.machine
    if item.state == later.DUE_STATE:
        ctx.memory["seen_due"].pop(mine, None)
        if not here and item.taken_by is None and not item.told \
                and later.age_s(item.due_at or item.at, ctx.now_s) >= DAY_S:
            _take(ctx, place, item, due=None)
        return
    reads = _reads(ctx, place, item)
    if item.round:
        whole = reaching.read(f"{reaching.ROUND_PREFIX}{item.round}",
                              settings=ctx.settings, now_s=ctx.now_s)
        if whole.answer == reaching.NEVER:
            reads.append(reaching.Reach(whole.wait, reaching.NEVER,
                                        f"its round {item.round} was dropped: is it still "
                                        "wanted?"))
    if not here:
        due = _due(ctx, item, reads, logs_only=True)
        if due is None:
            ctx.memory["seen_due"].pop(mine, None)
            return
        seen = ctx.memory["seen_due"].setdefault(mine, ctx.now_s)
        if ctx.now_s - seen >= DAY_S:
            _take(ctx, place, item, due=due, seen_s=seen)
        return
    for one in reads:
        for n in one.dropped:
            told = f"{later.DROPPED_PREFIX}{one.wait}:{n}"
            if not item.was_told(told):
                ctx.dropped.setdefault((place.name, item.id), []).append((
                    told, f"a build of {reaching.said(one.wait)} was dropped (line {n}); "
                          "the stage is still in its plan, so the item goes on waiting"))
    unread = [(one.wait, one.reason, False) for one in reads
              if one.answer == reaching.UNREAD and one.wait not in item.unread]
    unread += [(one.wait, one.reason, True) for one in reads
               if one.answer != reaching.UNREAD and one.wait in item.unread]
    due = _due(ctx, item, reads, logs_only=False)
    if not unread and due is None:
        return

    def entries(listing: later.Listing) -> list:
        now = _same(item)(listing)
        if now is None:
            return []
        made = [write.Entry(later.UNREAD, {"id": item.id, "wait": wait, "read": read,
                                           "reason": reason}, log=place.log)
                for wait, reason, read in unread]
        if due is not None:
            made.append(write.Entry(later.DUE, {"id": item.id, "why": due[0],
                                                "reason": due[1]}, log=place.log))
        return made

    _record(ctx, place, entries)
    if due is not None:
        ctx.say(f"later: {place.name} {item.id} is due: {due[1]}; {item.text}")


def _due(ctx: _Look, item: later.Item, reads: list[reaching.Reach], *,
         logs_only: bool) -> tuple[str, str] | None:
    """Why the item is due by `reads`, or None while it waits. On another machine
    (`logs_only`) an install this one carries counts for nothing."""
    never = [one.reason for one in reads if one.answer == reaching.NEVER]
    if never:
        return later.NEVER, "; ".join(never)
    if not logs_only:
        for one in reads:
            if one.answer != reaching.UNREAD:
                continue
            since = item.unread.get(one.wait)
            if since is not None and later.age_s(since, ctx.now_s) >= DAY_S:
                return later.UNREAD_WHY, (f"{reaching.said(one.wait)} could not be read "
                                          f"for a day: {one.reason}")
    if reads and all(one.answer == reaching.COME and not (logs_only and one.carried)
                     for one in reads):
        if item.landed_stage is not None and item.until == (f"{item.round}:{item.landed_stage}",):
            return later.LANDED, f"{item.landed_stage} landed"
        return later.COME, "; ".join(one.reason for one in reads)
    return None


def _take(ctx: _Look, place: _Place, item: later.Item, *,
          due: tuple[str, str] | None, seen_s: float | None = None) -> None:
    """Take the item over from its machine, due for a day with no message delivered."""
    def entries(listing: later.Listing) -> list:
        now = _same(item)(listing)
        if now is None or now.taken_by is not None or now.told:
            return []
        made = []
        if due is not None:
            made.append(write.Entry(later.DUE, {"id": item.id, "why": due[0],
                                                "reason": due[1]}, log=place.log))
        fields = {"id": item.id, "machine": ctx.machine}
        if seen_s is not None:
            fields["seen_at"] = log.stamp(seen_s)
        made.append(write.Entry(later.TAKEN, fields, log=place.log))
        return made

    _record(ctx, place, entries)
    ctx.say(f"later: {place.name} {item.id} is taken over from {item.machine}, which "
            "sent no message about it for a day")


# -- sending -----------------------------------------------------------------------------

def _owed(ctx: _Look, place: str, item: later.Item) -> list[tuple[str, str]]:
    """What a message still owes of `item`, of the place named `place`: `(told, words)`
    pairs."""
    if item.state == later.DUE_STATE:
        return [] if item.was_told(later.TOLD_DUE) else [
            (later.TOLD_DUE, item.reason or item.why or "it is due")]
    if item.state == later.WAITING:
        return [one for one in ctx.dropped.get((place, item.id), ())
                if not item.was_told(one[0])]
    return []


def _holds(item: later.Item, key: str) -> bool:
    return any(one.key == key and one.is_open for one in item.tellings)


def _current(ctx: _Look, place: str, listing: later.Listing,
             one: later.Telling) -> bool:
    """Every member still owes this telling under the wait and machine that wrote it."""
    for item_id, told in one.items:
        item = listing.find(item_id)
        state = later.DUE_STATE if told == later.TOLD_DUE else later.WAITING
        if item is None or item.acting_machine != one.machine or item.state != state \
                or not _holds(item, one.key) or item.was_told(told):
            return False
        if one.machine == ctx.machine and told not in dict(_owed(ctx, place, item)):
            return False
    return bool(one.items)


def _send(ctx: _Look, place: _Place, listing: later.Listing) -> bool:
    """Send what the project's items owe from this machine. Whether a name was passed
    over, so the next is told."""
    project = place.project
    passed = False
    mine = [one for one in listing.open() if one.acting_machine == ctx.machine]
    owed = {one.id: _owed(ctx, place.name, one) for one in mine}
    busy: set[str] = set()
    opened: dict[str, later.Telling] = {}
    for item in listing.open():
        open_ = item.open_telling()
        if open_ is not None and ctx.machine in (open_.machine, item.acting_machine):
            opened.setdefault(open_.key, open_)
    for open_ in opened.values():
        if not _current(ctx, place.name, listing, open_):
            _close(ctx, place, open_)
        elif open_.machine == ctx.machine:
            busy.update(item_id for item_id, _ in open_.items)
            passed = _try(ctx, place, open_) or passed
    groups: dict[str, list[tuple[later.Item, list[tuple[str, str]]]]] = {}
    for item in mine:
        if item.id in busy or not owed[item.id] or _waits_for_key(ctx, item):
            continue
        to = next((name for name, _ in later.names(item, project, settings=ctx.settings)
                   if name not in item.passed), None)
        if to is None:
            ctx.say(f"later: {project} {item.id} is due with nobody to tell: no owner, "
                    "lead or queue owner is named; it reads due in moxi rounds next and "
                    f"{_listed(place)}")
            continue
        groups.setdefault(to, []).append((item, owed[item.id]))
    if not groups:
        return passed
    if ctx.api()[0] is None:
        for to, held in groups.items():
            ctx.say(f"later: {place.name} {', '.join(one.id for one, _ in held)} for {to}: "
                    "comms is not installed, so no message goes")
        return passed
    for to, held in groups.items():
        if (place.name, to) not in ctx.attempted:
            passed = _new(ctx, place, to, held[:MOST]) or passed
    return passed


def _waits_for_key(ctx: _Look, item: later.Item) -> bool:
    """Whether a new key for `item` waits: taken at most once an hour on its first day of
    sends that went nowhere, and once a day after it."""
    failed = [one for one in item.tellings if not one.is_open and not one.delivered
              and not one.passes and one.outcome != later.CLOSED
              and not (one.outcome == "too-long" and len(one.text) > BODY_MAX_CHARS)]
    if not failed:
        return False
    first_s = ctx.now_s - later.age_s(failed[0].at, ctx.now_s)
    last_s = ctx.now_s - later.age_s(failed[-1].ended_at or failed[-1].at, ctx.now_s)
    every = HOUR_S if last_s - first_s < DAY_S else DAY_S
    return ctx.now_s - last_s < every


def _round_of(place: _Place) -> str | None:
    return None if place.slug is None else place.name


def _listed(place: _Place) -> str:
    """The command that lists the place's items."""
    if place.slug is None:
        return later.LIST_COMMAND.format(project=place.project)
    return f"moxi rounds show {place.name}"


def text_of(project: str, to: str, held, *, again: bool, first: str | None,
            preview: bool = False, round_name: str | None = None) -> str:
    """The message of the items `held`, each with what it is told, for `to`: of the
    project's put-off list, or with `round_name` of that round's done-when waits."""
    lines = [f"Put-off work of {project} for {to}:" if round_name is None
             else f"Done-when waits of {round_name} for {to}:"]
    for item, said in held:
        words = "; ".join(one for _, one in said)
        text = item.text
        if preview:
            text, words = (_preview(value) for value in (text, words))
        lines.append(f"- {item.id} ({text}): {words}.")
    if preview:
        lines.append("Full item and reason: " + (
            later.LIST_COMMAND.format(project=project) if round_name is None
            else f"moxi rounds show {round_name}"))
    if first and first != to:
        lines.append(f"These were {first}'s, who can't get mail.")
    if again:
        lines.append("This may repeat an earlier message, which may have arrived.")
    if any(later.is_landed(item) for item, _said in held):
        lines.append(f"A small fault among what a landed build leaves goes on the "
                     f"small-fix list, never on the put-off list: moxi rounds fix add "
                     f"{project} NAME ...; so too where {project} keeps its small faults "
                     "elsewhere or keeps no such list.")
    if round_name is not None:
        lines.append(f"Each holds the round's close until it is done: moxi rounds mark "
                     f"{round_name} B<n>.W<k> --done --record PTR.")
        return "\n".join(lines)
    lines.append(f"For each: end it with moxi rounds later done {project} D<n> --record "
                 f"PTR, wait again with moxi rounds later wait {project} D<n> --until "
                 f"WAIT, or take it off with moxi rounds later remove {project} D<n> "
                 "--reason TEXT.")
    return "\n".join(lines)


def _preview(text: str) -> str:
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS].rstrip() + "..."


def _batch(project: str, to: str, held, *, round_name: str | None = None
           ) -> tuple[list, str, bool]:
    """The largest leading batch that fits, or one item's preview with a list pointer."""
    batch, body, repeats = [], "", False
    for size in range(1, len(held) + 1):
        candidate = held[:size]
        again = any(one.tellings and one.tellings[-1].outcome == "unknown"
                    for one, _ in candidate)
        first = next((one.passed[0] for one, _ in candidate if one.passed), None)
        text = text_of(project, to, candidate, again=again, first=first,
                       round_name=round_name)
        if len(text) > BODY_MAX_CHARS:
            if batch:
                break
            return candidate, text_of(project, to, candidate, again=again, first=first,
                                      preview=True, round_name=round_name), again
        batch, body, repeats = candidate, text, again
    return batch, body, repeats


def _new(ctx: _Look, place: _Place, to: str, held) -> bool:
    project = place.project
    key = "/".join((KEY, project, uuid.uuid4().hex))
    written: list[later.Telling] = []

    def entries(listing: later.Listing) -> list:
        kept = []
        for item, said in held:
            now = _same(item)(listing)
            if now is None or now.acting_machine != ctx.machine \
                    or now.open_telling() is not None:
                continue
            kept.append((now, [one for one in said if not now.was_told(one[0])]))
        kept = [one for one in kept if one[1]]
        if not kept:
            return []
        batch, text, again = _batch(project, to, kept, round_name=_round_of(place))
        pairs = tuple((item.id, told) for item, said in batch for told, _ in said)
        written.append(later.Telling(key=key, to=to, items=pairs, text=text,
                                     machine=ctx.machine, at="", n=0, again=again))
        return [write.Entry(later.TELLING, {
            "key": key, "to": to, "text": text, "again": again,
            "machine": ctx.machine,
            "items": [{"id": item_id, "told": told} for item_id, told in pairs],
        }, log=place.log)]

    _record(ctx, place, entries)
    return bool(written) and _try(ctx, place, written[0])


def _close(ctx: _Look, place: _Place, one: later.Telling) -> None:
    """End an open message whose items changed before it went: the rest go anew."""
    def entries(listing: later.Listing) -> list:
        if _current(ctx, place.name, listing, one) or not any(
                _holds(item, one.key) for item in listing.open()):
            return []
        return [write.Entry(later.TOLD, {"key": one.key, "outcome": later.CLOSED},
                            log=place.log)]

    _record(ctx, place, entries)


def _tell(api, key: tuple[str, ...], to: list[str], text: str, **options):
    """Use one Comms key until its send reaches a terminal state."""
    told = api.tell(telling.MODULE, telling.SENDER, key, to, text,
                    expires="never", bound_s=DAY_S, retry_reserved=True, **options)
    if getattr(told, "already_told", False) and told.state == "trying":
        for again in api.retry_told(telling.MODULE, prefix=key):
            if tuple(again.key) == key:
                return again
    return told


def _try(ctx: _Look, place: _Place, one: later.Telling) -> bool:
    """Ask comms to send `one`, by its key, and write how that ended. Whether its
    recipient was passed over."""
    api, interface = ctx.api()
    recipient = (place.name, one.to)
    if api is None or recipient in ctx.attempted:
        return False
    listing = place.read(ctx)
    if not _current(ctx, place.name, listing, one):
        _close(ctx, place, one)
        return False
    ctx.attempted.add(recipient)
    key = tuple(one.key.split("/"))
    options = {}
    if interface >= telling.HEADS_UP_INTERFACE:
        options["heads_up"] = (f"put-off work of {place.project} is due"
                               if place.slug is None
                               else f"a done-when wait of {place.name} is due")
    try:
        told = _tell(api, key, [one.to], one.text, **options)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a send that raised is tried again
        ctx.say(f"later: {place.name} {_ids(one)}: the message to {one.to} is still to "
                f"go ({type(exc).__name__}: {exc})")
        return False
    ended = _ended(api, told, one.to)
    if ended is None:
        ctx.say(f"later: {place.name} {_ids(one)}: the message to {one.to} is still to "
                f"go: {told.why or 'comms tries again'}")
        return False
    outcome, passes = ended
    _record(ctx, place, lambda listing: [write.Entry(
        later.TOLD, {"key": one.key, "outcome": outcome, "passes": passes,
                     "detail": str(told.why or "")[:500]}, log=place.log)])
    return passes


def _ids(one: later.Telling) -> str:
    return ", ".join(dict.fromkeys(item_id for item_id, _ in one.items))


def _ended(api, told, to: str) -> tuple[str, bool] | None:
    """How a send ended, as `later.told` keeps it, and whether the next name is told;
    None while comms still tries it."""
    if told.state == "sent":
        return "sent", False
    if told.state == "trying":
        return None
    send = told.sends[0] if told.sends else None
    code = getattr(send, "code", None)
    if code in NO_MAIL:
        return code, True
    if code == REFUSED:
        return code, _gone(api, to)
    if send is not None and send.state == "unknown":
        return "unknown", False
    return str(code or getattr(send, "state", None) or told.state), False


def _gone(api, name: str) -> bool:
    """Whether a name comms refused to resolve is over: retired or never known, or a
    session's own name, which comms holds no state for. A daemon that didn't answer
    leaves it."""
    try:
        found = api.identity_state(name)
    except ValueError:
        return True
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- no answer leaves the name
        return False
    return getattr(found, "state", None) in GONE


__all__ = ["ACTOR", "DAY_S", "GONE", "HOUR_S", "KEY", "LOCK_FILE", "MARK_FILE",
           "MEMORY_FILE", "MOST", "NO_MAIL", "REFUSED", "SWEEP_S", "VERSION",
           "after_command", "look", "mark", "text_of"]
