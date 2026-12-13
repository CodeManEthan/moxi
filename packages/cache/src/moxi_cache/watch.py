"""The watcher, `moxi-cache-watch`: it keeps a clock record for every live Claude session.

**The watcher writes what the clock read, for display and for the timer. No
verdict is made from its records; a caller that decides about a cache calls `api.read`.**
A record can lag the transcript by a tick, so it is not evidence.

It watches every Claude account the core lists (`moxi.accounts.listed`, read again at each
tick): with no `accounts` rows that is the one folder this process's own
`CLAUDE_CONFIG_DIR` (or `~/.claude`) names. A refused `accounts` setting is logged once and
read as no rows.

At each tick (`watch.tick_s`, 10 s by default):

1. For each account, every third tick, and whenever a file in that account's Claude Code
   sessions folder (`<home>/sessions`) is added, removed or rewritten, it runs
   `claude agents --json` with that account's environment (`moxi.accounts.env_for`) for
   the account's live interactive sessions (pid and session id). Claude Code rewrites a
   session's file there at a `/clear`, a resume and each change of status, so a new id is
   seen within a tick. The list and the folder are Claude Code's own records of its
   sessions, read as files are read. With turns installed, a tick that read some
   account's list also asks turns for its live sessions (`turns.sessions()`, which
   probes every live turns endpoint and sweeps dead ones in turns' runtime folder) and
   adds each Claude one whose session id no list named, with its endpoint's pid
   (`hosted_sessions`): a headless session turns' Claude host runs is no interactive
   session, and between its turns no `claude` runs at all, so `claude agents` never lists
   it. A `turns.sessions()` that raises is logged once until it answers again, and the
   tick keeps the accounts' lists. A session two accounts list is the first account's.
2. For each live session it finds the transcript through sessions, first under its
   account's projects root (under each watched account's, for a session only turns
   lists) and then across every root sessions reads with no root named, and stats it. When its size or modification time changed, or the last read was
   `unknown`, it reads the clock (`api.read`) under the root that held the transcript.
3. It writes `RUNTIME/cache/clock/<session>.json` by atomic replace
   (`moxi.files.atomic_write`, in a private directory: `records`), with `seen_at` at this
   tick whether it read or not, `account`, the id of the account whose list named the
   session (for a session only turns lists, the account whose home holds its transcript,
   or null), and `process_started`, the start time of the session's process by
   `moxi.proc.identity`, read when the session or its pid is first seen (null when it
   can't be read), and removes the record of a session that left the live list. Every
   record it writes carries `warn_before` (the effective `segment.warn_before_s`) and
   `stale_after` (three times the effective tick), both in seconds, from the config as
   read at this tick, so a config change reaches every record within one tick
   (`records`). The tick that sets `stale_after` is the one the watcher then waits, so a
   fresh record never shows dim. Every record also carries `asks`, the timer's
   subscriptions this watcher will ask about the session (`Timer.asking`), or null while
   the timer has loaded nothing; a session whose process has no start time gets an empty
   list, since the timer asks nothing about it.
4. After every tick, whatever it wrote, it replaces its reading, `RUNTIME/cache/watch.json`
   (`records`), through `moxi.files.atomic_write`: `tick_at` is this tick, `listed_at`
   moves to it only at a tick that held some account's live list, one with no live
   session included, and `unread` names each account whose last list failed, with why. A
   write that fails is logged once per change and the tick goes on. The reading is not
   under `clock/`, so no listing of the records sees it.
5. It runs the timer's work for the tick (`timer`) over the records it wrote, holding
   what the timer keeps of the sessions of an account whose list failed (`held`).

Before the first tick, `run` loads the timer's subscriptions once (`Timer.reload`), so the
first tick's records carry `asks` too.

A session id is used in a path only after the reader's own check (`records.record_path`):
an id it refuses, such as one holding `/` or `..`, gets no record and one log line.

**One account's failed list never blinds the others.** A shape of `claude agents --json`
it does not know, or a list it cannot read at all (no `claude`, an exit, a timeout), stops
that account's writes, with one log line naming the shape or the reason, and the next
tick asks that account again. The records of the sessions that account's last good list
named are kept as they stand, neither rewritten nor removed, so they show dim; the other
accounts' sessions are read and written as usual. When no account's list can be read,
the tick writes no record. Either way the reading's `tick_at` moves, and its `listed_at`
stands still when no account was listed, so a reader can tell a watcher that runs and
cannot list from one that stopped. Each log line is written once per change of what it
says. Codex and OpenCode sessions get no records.

The watcher runs in the foreground (`moxi cache watch`, or this script), or as a unit of
the system's supervisor, which `moxi install cache` writes: a systemd user service, a
launch agent, or a Task Scheduler task under the core's gate. In the foreground SIGTERM
and SIGINT (Ctrl-C) stop it with its cleanup (`Timer.close`), and so does the systemd or
launchd unit's stop, which sends SIGTERM. The Windows task's stop ends the gate's job and
the watcher with it, so no cleanup runs there; the asks it started run outside that job
and go on.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from moxi import accounts as core_accounts
from moxi import harnesses as harness_table
from moxi import modules
from moxi import proc as _proc
from moxi.accounts import Account
from moxi.config import Config, ConfigError
from moxi.files import atomic_write, private_dir
from moxi_sessions.api import find

from . import api, records
from . import timer as _timer
from .clock import UNKNOWN, Clock
from .settings import MODULE, default, schema

log = logging.getLogger("moxi.cache")

#: The harness whose sessions the watcher keeps records for.
HARNESS = "claude"
#: `claude agents --json` runs at least every this many ticks.
AGENTS_EVERY = 3
#: How long one `claude agents --json` may take.
AGENTS_TIMEOUT = 20
#: The kind of session the watcher keeps records for.
INTERACTIVE = "interactive"
#: The shortest tick the watcher keeps, whatever the config says.
MIN_TICK = 1


class ShapeError(Exception):
    """`claude agents --json` printed a shape the watcher does not know."""


class AgentsUnreadable(Exception):
    """`claude agents --json` could not be run or printed no JSON."""


@dataclass(frozen=True)
class Live:
    """One live interactive session, as `claude agents --json` lists it."""

    pid: int
    session: str


def _keys(obj: dict) -> str:
    return "[" + ", ".join(sorted(map(str, obj))) + "]"


def parse_agents(doc) -> list[Live]:
    """The live interactive sessions in `claude agents --json`'s output.

    The list is of objects, each with an integer `pid` and a string `sessionId`; one whose
    `kind` is present and not `interactive` is skipped, and so is one whose `sessionId` is
    null or empty. Anything else raises `ShapeError` naming the shape."""
    if not isinstance(doc, list):
        raise ShapeError(f"a {type(doc).__name__}, not a list")
    live: list[Live] = []
    for item in doc:
        if not isinstance(item, dict):
            raise ShapeError(f"a list holding a {type(item).__name__}, not objects")
        pid, session, kind = item.get("pid"), item.get("sessionId"), item.get("kind")
        if not isinstance(pid, int) or isinstance(pid, bool):
            raise ShapeError(f"an entry with keys {_keys(item)} and no integer pid")
        if kind is not None and not isinstance(kind, str):
            raise ShapeError(f"an entry whose kind is a {type(kind).__name__}")
        if session is not None and not isinstance(session, str):
            raise ShapeError(f"an entry whose sessionId is a {type(session).__name__}")
        if kind not in (None, INTERACTIVE) or not session:
            continue
        live.append(Live(pid, session))
    return live


#: The words `run_agents` passes Claude, fixed: no session data reaches its command line,
#: so a `claude.cmd` that Windows runs through cmd.exe reads nothing a shell would change.
AGENTS_ARGS = ("agents", "--json")


# --- the accounts ---------------------------------------------------------------------------

def own_account(env: Mapping[str, str] | None = None) -> Account:
    """The one Claude account this process has with no `accounts` rows: its own folder,
    `${CLAUDE_CONFIG_DIR:-~/.claude}`, as `moxi.accounts` gives a harness with no row."""
    effective_env = os.environ if env is None else env
    facts = harness_table.built_in()[HARNESS]
    given = effective_env.get(facts.own_dir_env) or core_accounts.DEFAULT_HOME
    try:
        home_dir = harness_table.own_dir(HARNESS, env)
    except LookupError:
        home_dir = None
    return Account(HARNESS, HARNESS, facts.display_name, given, home_dir, default=True,
                   configured=False)


def listed_accounts() -> list[Account]:
    """Every Claude account the core lists (`moxi.accounts.listed`). Raises
    `moxi.config.ConfigError` when the `accounts` setting is refused."""
    return core_accounts.listed(HARNESS)


def account_env(account: Account | None,
                env: Mapping[str, str] | None = None) -> dict[str, str]:
    """`env` (`os.environ` without one) with `account`'s variable set or removed
    (`moxi.accounts.env_for`): the environment a child runs in as that account. With no
    account, `env` as it is."""
    found = dict(os.environ if env is None else env)
    if account is None:
        return found
    for name, value in core_accounts.env_for(account).items():
        if value is None:
            found.pop(name, None)
        else:
            found[name] = value
    return found


def run_agents(account: Account | None = None, timeout: float = AGENTS_TIMEOUT):
    """`claude agents --json` as `account` (this process's own environment without one),
    parsed, through `moxi.proc.run`, which ends what it started at the timeout on every
    system. The program is the core's (`moxi.harnesses.binary`). Raises
    `AgentsUnreadable`."""
    env = None if account is None else account_env(account)
    exe = harness_table.binary(HARNESS, env)
    if exe is None:
        raise AgentsUnreadable(f"no claude on PATH or at Claude Code's install place "
                               f"({harness_table.install_place(HARNESS, env)})")
    try:
        proc = _proc.run([exe, *AGENTS_ARGS], timeout_s=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise AgentsUnreadable(f"`claude agents --json` took over {timeout:g}s") from None
    except OSError as exc:
        raise AgentsUnreadable(f"`claude agents --json` could not run ({exc})") from None
    if proc.returncode != 0:
        detail = (proc.stderr or b"").decode("utf-8", errors="replace").strip().splitlines()
        raise AgentsUnreadable(f"`claude agents --json` exited {proc.returncode}"
                               + (f": {detail[-1]}" if detail else ""))
    try:
        return json.loads(proc.stdout.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise AgentsUnreadable(f"`claude agents --json` printed no JSON ({exc})") from None


def hosted_sessions() -> list[Live]:
    """turns' live Claude sessions, each with its endpoint's pid (the host's, for a session
    turns' Claude host runs); [] without turns. Raises what `turns.sessions()` raises."""
    found = modules.load("turns")
    if not found.ok:
        return []
    live: list[Live] = []
    for session in found.api.sessions():
        try:
            pid, session_id = session.pid, session.session_id
            if (session.harness == HARNESS and isinstance(session_id, str) and session_id
                    and isinstance(pid, int) and not isinstance(pid, bool)):
                live.append(Live(pid, session_id))
        finally:
            session.close()
    return live


def sessions_dir(env=None) -> Path:
    """Claude Code's sessions folder, `${CLAUDE_CONFIG_DIR:-~/.claude}/sessions`."""
    home = harness_table.own_dir(HARNESS, env)
    assert home is not None
    return home / "sessions"


def sessions_stamp(sessions_dir: Path | None):
    """What the sessions folder holds now: each `.json` file's name, size and
    modification time. None when the folder cannot be read, or there is none."""
    if sessions_dir is None:
        return None
    try:
        with os.scandir(sessions_dir) as entries:
            found = []
            for entry in entries:
                if not entry.name.endswith(".json"):
                    continue
                try:
                    st = entry.stat()
                except OSError:
                    continue
                found.append((entry.name, st.st_size, st.st_mtime_ns))
    except OSError:
        return None
    return frozenset(found)


@dataclass
class Listing:
    """What the watcher holds of one account's live list between ticks: the folder whose
    changes ask for it again and what that folder held at the last ask (`stamp`), whether
    the next tick asks (`ask`), why its last ask failed (`failure`, None when it was
    read), and the sessions its last good list named (`live`, None before one)."""

    account: Account
    stamp: frozenset | None = None
    ask: bool = True
    failure: str | None = None
    live: list[Live] | None = None

    @property
    def sessions_dir(self) -> Path | None:
        home = self.account.home_dir
        return None if home is None else home / "sessions"


@dataclass
class Seen:
    """What the watcher holds of one live session between ticks."""

    pid: int
    path: Path | None = None
    #: The root that held the transcript at `path`, as sessions' `find` names it.
    root: str | None = None
    stat: tuple | None = None
    clock: Clock | None = None
    read_at: float | None = None
    last_request: float | None = None
    #: The process's start time by `moxi.proc.identity`, read once for `pid`; None when
    #: it can't be read.
    started: float | None = None
    #: The id of the session's account; None when no account is known for it.
    account: str | None = field(default=None, kw_only=True)


def process_started(pid: int) -> float | None:
    """The start time of process `pid` (`moxi.proc.identity`), or None when it can't be
    read: gone, or not readable by this account."""
    found = _proc.identity(pid)
    return None if found is None else found.started


def make_record(session: str, seen: Seen, now: float, *, warn_before: float,
                stale_after: float, asks: Sequence[str] | None) -> dict:
    clock = seen.clock
    return {"v": records.VERSION, "session": session, "harness": HARNESS, "pid": seen.pid,
            "kind": clock.kind, "last_request": seen.last_request,
            "ttl": clock.ttl_s, "read_at": seen.read_at, "seen_at": now,
            "code": clock.code, "warn_before": warn_before, "stale_after": stale_after,
            "asks": None if asks is None else list(asks),
            "process_started": seen.started, "account": seen.account}


def write_record(records_dir: Path, record: dict) -> Path:
    """Replace one record whole (`moxi.files.atomic_write`): a reader sees the old file or
    the new, never part. Raises `ValueError` for a session id the reader would refuse
    (`records.record_path`), so no id names a path outside `records_dir`."""
    path = records.record_path(record["session"], records_dir)
    if path is None:
        raise ValueError(f"session id {record['session']!r} cannot name a record file")
    atomic_write(path, json.dumps(record) + "\n")
    return path


class Watcher:
    """The watcher's state and its tick. Every outside effect can be replaced for tests:
    `accounts` (the Claude accounts it watches, read at each tick; `listed_accounts`),
    `agents` (one account's live list, `run_agents`), `read` (the clock), `now`,
    `records_dir` (where records go), `reading` (the reading's file; by default
    `watch.json` beside `records_dir`, which is `records.reading_path()` for the default
    directory), `asking` (what the timer asks about a session and its pid, written as
    the record's `asks`; `run` sets it to its timer's `Timer.asking`, and by default it
    gives None), `started` (a pid's start time, `process_started`) and `hosted` (turns'
    live Claude sessions, `hosted_sessions`).

    `warn_before` and `stale_after` are what the next tick writes into every record;
    `run` sets them from the config before each tick. They start at the keys' defaults."""

    def __init__(self, *, agents: Callable[[Account], object] = run_agents,
                 read: Callable[..., Clock] = api.read,
                 now: Callable[[], float] = time.time,
                 accounts: Callable[[], Sequence[Account]] = listed_accounts,
                 records_dir: Path | None = None,
                 reading: Path | None = None,
                 asking: Callable[[str, int], Sequence[str] | None] | None = None,
                 started: Callable[[int], float | None] = process_started,
                 hosted: Callable[[], Sequence[Live]] = hosted_sessions):
        self.agents = agents
        self.accounts = accounts
        self.started = started
        self.hosted = hosted
        self.asking = asking or (lambda session, pid: None)
        self.read = read
        self.now = now
        self.records_dir = records.record_dir() if records_dir is None else Path(records_dir)
        self.reading = (self.records_dir.parent / records.READING_NAME if reading is None
                        else Path(reading))
        self.warn_before = default("segment.warn_before_s")
        self.stale_after = records.STALE_TICKS * max(MIN_TICK, default("watch.tick_s"))
        self.ticks = 0
        #: The records this tick wrote, by session id, for the timer; None when the tick
        #: wrote nothing because no account's live list could be read.
        self.current: dict[str, dict] | None = None
        #: The sessions of the accounts whose list failed, kept from their last good
        #: list: the timer holds what it keeps of them.
        self.held: set[str] = set()
        self.tick_at: float | None = None
        #: The newest tick that held some account's live list; None until one.
        self.listed_at: float | None = None
        self.live: list[Live] | None = None
        self.seen: dict[str, Seen] = {}
        #: Each watched account's listing, by account id, in the accounts' order.
        self.listings: dict[str, Listing] = {}
        self._hosted: list[Live] = []
        self._said: dict[str, str] = {}

    # -- logging, once per change --------------------------------------------------------

    def say(self, topic: str, message: str | None) -> None:
        """Log `message` under `topic` once, until it changes; None clears the topic."""
        if message is None:
            self._said.pop(topic, None)
            return
        if self._said.get(topic) != message:
            self._said[topic] = message
            log.warning(message)

    # -- the tick ------------------------------------------------------------------------

    def tick(self) -> list[Live]:
        """One tick, then the reading. Returns the live sessions it wrote records for."""
        try:
            return self._tick()
        finally:
            self._write_reading()

    def _tick(self) -> list[Live]:
        now = self.tick_at = self.now()
        self.current = None
        self.held = set()
        listings = self._listings()
        every = self.ticks % AGENTS_EVERY == 0
        self.ticks += 1
        refreshed = False
        for listing in listings:
            stamp = sessions_stamp(listing.sessions_dir)
            if listing.ask or every or stamp != listing.stamp:
                listing.stamp = stamp
                refreshed = self._refresh(listing, several=len(listings) > 1) or refreshed
        if refreshed:
            self._hosted = self._hosted_list()
        good = [listing for listing in listings
                if listing.failure is None and listing.live is not None]
        if not good:
            self.held = {live.session for listing in listings for live in listing.live or ()}
            return []
        unique: dict[str, tuple[Live, Account | None]] = {}
        unsafe: list[str] = []
        for listing in good:
            for live in listing.live:
                if records.record_path(live.session, self.records_dir) is None:
                    unsafe.append(live.session)
                    continue
                unique.setdefault(live.session, (live, listing.account))
        self.held = {live.session for listing in listings if listing.failure is not None
                     for live in listing.live or ()} - set(unique)
        for live in self._hosted:
            if live.session not in unique and live.session not in self.held:
                if records.record_path(live.session, self.records_dir) is None:
                    unsafe.append(live.session)
                    continue
                unique[live.session] = (live, None)
        self.say("unsafe", None if not unsafe else
                 "`claude agents --json` listed session ids that cannot name a record file "
                 f"({', '.join(map(repr, sorted(set(unsafe))))}); they get no clock record")
        for gone in set(self.seen) - set(unique) - self.held:
            del self.seen[gone]
        self._remove_others(set(unique) | self.held)
        private_dir(self.records_dir.parent)
        private_dir(self.records_dir)
        current: dict[str, dict] = {}
        for live, account in unique.values():
            seen = self._observe(live, account, listings, now)
            asks = self.asking(live.session, live.pid) if seen.started is not None else ()
            record = current[live.session] = make_record(
                live.session, seen, now, warn_before=self.warn_before,
                stale_after=self.stale_after, asks=asks)
            try:
                write_record(self.records_dir, record)
                self.say("write", None)
            except OSError as exc:
                self.say("write", f"cannot write the clock record of {live.session}: {exc}")
        self.current = current
        self.live = [live for live, _account in unique.values()]
        self.listed_at = now
        return list(self.live)

    def _listings(self) -> list[Listing]:
        """This tick's accounts, each with its listing: one kept from the last tick for
        an account whose id and home are the same, a new one otherwise. A refused
        `accounts` setting is logged once and read as no rows (`own_account`)."""
        try:
            found = list(self.accounts())
            self.say("accounts", None)
        except ConfigError as exc:
            self.say("accounts", f"the core's accounts setting is refused ({exc}); the "
                                 "watcher reads this process's own Claude folder alone")
            found = [own_account()]
        kept: dict[str, Listing] = {}
        for account in found:
            if account.id in kept:
                continue
            listing = self.listings.get(account.id)
            if listing is None or listing.account.home_dir != account.home_dir:
                listing = Listing(account)
            listing.account = account
            kept[account.id] = listing
        for gone in set(self.listings) - set(kept):
            self.say(f"agents:{gone}", None)
        self.listings = kept
        return list(kept.values())

    def _write_reading(self) -> None:
        """Replace the reading whole with this tick's. Nothing to write before a first
        tick time."""
        if self.tick_at is None:
            return
        unread = [{"account": listing.account.id, "name": listing.account.name,
                   "reason": listing.failure}
                  for listing in self.listings.values() if listing.failure is not None]
        doc = {"v": records.READING_VERSION, "pid": os.getpid(), "tick_at": self.tick_at,
               "listed_at": self.listed_at, "stale_after": self.stale_after,
               records.UNREAD: unread}
        try:
            atomic_write(self.reading, json.dumps(doc) + "\n")
            self.say("reading", None)
        except OSError as exc:
            self.say("reading", f"cannot write the watcher's reading {self.reading}: {exc}")

    def _refresh(self, listing: Listing, *, several: bool) -> bool:
        """Ask for one account's live list. False when it could not be read; its last
        good list is then kept in `listing.live`."""
        topic = f"agents:{listing.account.id}"
        whose = f"account {listing.account.id}: " if several else ""
        try:
            listed = parse_agents(self.agents(listing.account))
        except AgentsUnreadable as exc:
            listing.ask, listing.failure = True, str(exc)
            self.say(topic, f"{whose}{exc}; no clock record is written from its list "
                            "until it can be read")
            return False
        except ShapeError as exc:
            listing.ask = True
            listing.failure = f"`claude agents --json` printed {exc}, a shape the watcher " \
                              "does not know"
            self.say(topic, f"{whose}{listing.failure}; it writes no clock record from "
                            "its list until it does")
            return False
        listing.ask, listing.failure, listing.live = False, None, listed
        self.say(topic, None)
        return True

    def _hosted_list(self) -> list[Live]:
        """turns' live Claude sessions; none when turns' list raised, which is logged once
        until it answers again."""
        try:
            hosted = list(self.hosted())
        except Exception as exc:                              # noqa: BLE001
            if "turns" not in self._said:
                self.say("turns", f"turns' live sessions could not be listed ({exc}); "
                                  "the tick keeps claude agents' list")
            return []
        self.say("turns", None)
        return hosted

    def _remove_others(self, keep: set[str]) -> None:
        """Remove the record of every session not in `keep`, and stray temporary files."""
        try:
            entries = list(self.records_dir.iterdir())
        except FileNotFoundError:
            return
        except OSError as exc:
            self.say("remove", f"cannot list {self.records_dir}: {exc}")
            return
        for path in entries:
            stray = path.name.startswith(".") and path.name.endswith(".tmp")
            if not stray and (path.suffix != ".json" or path.stem in keep):
                continue
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                self.say("remove", f"cannot remove {path}: {exc}")

    def _find(self, session: str, account: Account | None, listings: Sequence[Listing]):
        """The session's transcript: first under its account's projects root (each
        watched account's, in order, for a session with none), then across every root
        sessions reads with no root named."""
        owners = [account] if account is not None else [
            listing.account for listing in listings if listing.account.home_dir is not None]
        if owners:
            found = find(HARNESS, session, root=[api.projects_root(account_env(owner))
                                                 for owner in owners])
            if found.found:
                return found
        return find(HARNESS, session)

    def _observe(self, live: Live, account: Account | None, listings: Sequence[Listing],
                 now: float) -> Seen:
        """Find and stat one session's transcript; read its clock when it changed."""
        seen = self.seen.get(live.session)
        if seen is None or seen.pid != live.pid:
            started = self.started(live.pid)
            if seen is None:
                seen = self.seen[live.session] = Seen(live.pid)
            seen.pid, seen.started = live.pid, started
        if account is not None:
            seen.account = account.id
        if seen.path is None or not seen.path.is_file():
            try:
                found = self._find(live.session, account, listings)
                hit = next((probe for probe in found.probes if probe.hit), None)
                seen.path = Path(found.hits[0].source.path) if hit is not None else None
                seen.root = hit.root if hit is not None else None
            except (ConfigError, OSError) as exc:
                self.say("root", f"cannot find transcripts: {exc}")
                seen.path = seen.root = None
            if account is None and seen.path is not None:
                seen.account = _holder(seen.path, listings)
        stat = None
        if seen.path is not None:
            try:
                st = seen.path.stat()
                stat = (str(seen.path), st.st_size, st.st_mtime_ns)
            except OSError:
                stat = None
        if seen.clock is None or stat != seen.stat or seen.clock.kind == UNKNOWN:
            clock = self.read(HARNESS, live.session, now=now, projects_root=seen.root)
            seen.clock, seen.stat, seen.read_at = clock, stat, now
            seen.last_request = (now - clock.age_s
                                 if clock.age_s is not None else None)
        return seen


def _holder(path: Path, listings: Sequence[Listing]) -> str | None:
    """The id of the watched account whose home holds `path` (the deepest), by the core's
    path rule (`moxi.accounts.path_key`); None when none does."""
    key = core_accounts.path_key(path)
    best: tuple[int, str] | None = None
    for listing in listings:
        home = listing.account.home_dir
        if home is None:
            continue
        home_key = core_accounts.path_key(home)
        inside = key == home_key or key.startswith(home_key.rstrip("/\\") + os.sep)
        if inside and (best is None or len(home_key) > best[0]):
            best = (len(home_key), listing.account.id)
    return None if best is None else best[1]


# --- running it ---------------------------------------------------------------------------

def _interval(config: Config, watcher: Watcher) -> int:
    """The effective tick: `watch.tick_s`, at least `MIN_TICK`."""
    tick = config.use("watch.tick_s")
    if tick < MIN_TICK:
        watcher.say("tick", f"watch.tick_s is {tick}; the watcher ticks every {MIN_TICK}s")
        return MIN_TICK
    watcher.say("tick", None)
    return tick


def _set_thresholds(config: Config, watcher: Watcher) -> int:
    """Read the config once for this tick: set what the tick writes into every record
    and return the tick it then waits, the same read that set `stale_after`."""
    interval = _interval(config, watcher)
    watcher.warn_before = config.use("segment.warn_before_s")
    watcher.stale_after = records.STALE_TICKS * interval
    return interval


def run(*, watcher: Watcher | None = None, stop: threading.Event | None = None,
        config: Config | None = None, timer: _timer.Timer | None = None) -> int:
    """Tick until `stop` is set (SIGTERM or SIGINT in the foreground), with the timer's
    work after each tick. The timer loads its subscriptions once before the first tick and
    the watcher writes `Timer.asking` into its records. Returns the exit code: 0 on a stop,
    2 when the config refuses the start."""
    config = config or Config(MODULE, schema(),
                              report=lambda config_exc: log.warning("cache's config: %s", config_exc))
    try:
        config.start()
    except ConfigError as exc:
        print(f"moxi-cache-watch: cache's config refuses the start: {exc}", file=sys.stderr)
        return 2
    watcher = watcher or Watcher()
    timer = timer or _timer.Timer(config_entries=lambda: config.use(_timer.CONFIG_KEY))
    stop = stop or threading.Event()
    log.info("watching live Claude sessions; records under %s", watcher.records_dir)
    watcher.asking = timer.asking
    try:
        try:
            timer.reload()
        except Exception as exc:                                    # noqa: BLE001
            watcher.say("timer-error", f"the timer's first load failed "
                                       f"({type(exc).__name__}: {exc})")
        while not stop.is_set():
            interval = _set_thresholds(config, watcher)
            try:
                watcher.tick()
                watcher.say("tick-error", None)
            except Exception as exc:  # noqa: BLE001 -- one failed tick must not stop the watcher
                watcher.current = None
                watcher.say("tick-error", f"a tick failed ({type(exc).__name__}: {exc})")
            try:
                timer.tick(watcher.current, watcher.tick_at, held=watcher.held)
                watcher.say("timer-error", None)
            except Exception as exc:  # noqa: BLE001 -- one timer failure must not stop the watcher
                watcher.say("timer-error", f"the timer's tick failed "
                                           f"({type(exc).__name__}: {exc})")
            stop.wait(interval)
    finally:
        timer.close()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-cache-watch`: the watcher in the foreground, until SIGTERM or Ctrl-C."""
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__.strip().splitlines()[0])
        print("usage: moxi-cache-watch   (no arguments; stop it with SIGTERM or Ctrl-C)")
        return 0
    if argv:
        print(f"moxi-cache-watch: takes no arguments (got {' '.join(argv)})", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="moxi-cache-watch: %(message)s")
    stop = threading.Event()
    for name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, name, None)
        if sig is not None:
            signal.signal(sig, lambda *_: stop.set())
    return run(stop=stop)


__all__ = ["Watcher", "Live", "Listing", "Seen", "ShapeError", "AgentsUnreadable",
           "parse_agents", "run_agents", "own_account", "listed_accounts", "account_env",
           "process_started", "AGENTS_ARGS", "HARNESS", "sessions_dir", "sessions_stamp",
           "make_record", "write_record", "run", "main", "AGENTS_EVERY", "AGENTS_TIMEOUT"]
