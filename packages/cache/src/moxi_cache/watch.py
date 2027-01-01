"""The watcher, `moxi-cache-watch`: it keeps a clock record for every live Claude session
and every OpenCode and Codex session turns' OpenCode and Codex hosts run.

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
   sessions, read as files are read. A session two accounts list is the first account's.
   With turns installed, a tick that asks for any account's list also asks turns for its
   live sessions (`turns.sessions()`, which probes every live turns endpoint and sweeps
   dead ones in turns' runtime folder) and adds each Claude one whose session id no
   account's list named, with its endpoint's pid (`hosted_sessions`): a headless session
   turns' Claude host runs is no interactive session, and between its turns no `claude`
   runs at all, so `claude agents` never lists it. A `turns.sessions()` that raises is
   logged once until it answers again, the tick keeps the accounts' lists, and the next
   tick asks turns again.
   turns' list also names the OpenCode sessions its OpenCode host runs, each with the
   host's pid and the host's report of its database (`cache_source`) and its default
   agent's model (`agent_model`), and the Codex sessions its Codex host runs, each with
   the host's pid and the sessions folder of the Codex home its app-server uses
   (`cache_source`). That list is turns' alone: a tick that reads it writes OpenCode's and
   Codex's records whether or not `claude agents` can be read, and a tick whose turns list
   raised writes or removes no OpenCode or Codex record.
2. For each live Claude session it finds the transcript through sessions, first under its
   account's projects root (under each watched account's, for a session of none) and then
   across every root sessions reads with no root named, and stats it. When its size or
   modification time changed, or the last read was `unknown`, it reads the clock
   (`api.read`) under the root that held the transcript. For each live OpenCode session it
   stats the database the host reported and its `-wal` file, and reads the clock with the
   host's report when either one's size or modification time or the report changed, when
   the last read was `unknown`, or when it has not read for `OPENCODE_EVERY - 1` ticks
   (Windows can stamp a write late while the server holds the file open). A session the
   host reported nothing for reads `unknown`, so its record has no clock and the timer
   asks nothing about it. For each live Codex session it finds the rollout through
   sessions under the folder the host reported, keeps the path found until the file goes,
   and reads the clock with that folder and a read-only drift store (`api.open_store`
   with `learn=False`, which writes nothing and follows its file) when the session is
   new, when the rollout's path, size or modification time or the reported folder
   changed, when the drift record's size or modification time changed, or when the last
   read was `unknown`. A store that won't open is logged once, the reads go on without
   one, so a model on a measured row reads `unknown`, and the next tick opens it again.
   A Codex session the host reported no folder for reads `unknown`, so its record has no
   clock. Each read takes the time when it is made, not the tick's, and that time is the
   record's `read_at`: a request made while a slow tick runs is not read as stamped in the
   future, and a stamp still past its read by the skew limit is.
3. It writes `RUNTIME/cache/clock/<session>.json` by atomic replace
   (`moxi.files.atomic_write`, in a private directory: `records`), with `seen_at` at this
   tick whether it read or not, `account`, the id of the session's account (below; null
   for a session no watched account holds), and `process_started`, the start time of the
   session's process by `moxi.proc.identity`, read when the session or its pid is first
   seen (null when it can't be read), and removes the record of a session that left its
   own harness's live list, never while that list can't be read: Claude's sessions leave
   by the accounts' lists, OpenCode's and Codex's by turns' list. A record whose harness
   the watcher doesn't know, or that can't be read, leaves with Claude's. Every record it
   writes carries `warn_before` (the effective `segment.warn_before_s`) and `stale_after`
   (three times the effective tick), both in
   seconds, from the config as read at this tick, so a config change reaches every record
   within one tick (`records`). The tick that sets `stale_after` is the one the watcher
   then waits, so a fresh record never shows dim. Every record also carries `asks`, the
   timer's subscriptions this watcher will ask about the session (`Timer.asking`), or
   null while the timer has loaded nothing; a session whose process has no start time
   gets an empty list, since the timer asks nothing about it.
4. After every tick, whatever it wrote, it replaces its reading, `RUNTIME/cache/watch.json`
   (`records`), through `moxi.files.atomic_write`: `tick_at` is this tick, `listed_at`
   moves to it only at a tick that held some account's live list, one with no live session
   included, `unread` names each account whose last list failed, with why, and `uncovered`
   names the live Claude sessions no watched account covers (below). A write that fails is
   logged once per change and the tick goes on. The reading is not under `clock/`, so no
   listing of the records sees it.
5. It runs the timer's work for the tick (`timer`) over the records it wrote, holding
   the timer's state for the sessions whose list could not be read (`held`).

Before the first tick, `run` loads the timer's subscriptions once (`Timer.reload`), so the
first tick's records carry `asks` too.

A session id is used in a path only after the reader's own check (`records.record_path`):
an id it refuses, such as one holding `/` or `..`, gets no record and one log line.

**One account's failed list never blinds the others.** A shape of `claude agents --json`
it does not know, or a list it cannot read at all (no `claude`, an exit, a timeout), stops
that account's writes, with one log line naming the shape or the reason, and the next
tick asks that account again. The records of the sessions that account's last good list
named are kept as they stand, neither rewritten nor removed, so they show dim, even when
turns lists them; the other accounts' sessions, OpenCode's and Codex's are read and
written as usual. When no account's list can be read, the tick writes no Claude record.
Either way the reading's `tick_at` moves, and its `listed_at` stands still when no account
was listed, so a reader can tell a watcher that runs and cannot list from one that stopped.
Each log line is written once per change of what it says. OpenCode and Codex sessions no
turns host runs get no records.

**A live Claude session turns lists that no watched account holds is named, never passed
over.** A session in an account's list, a failed account's last good one included, is that
account's. For any other, the folder the session itself uses decides: `process_claude_dir`,
from the environment of the process turns names, read once for a pid and its start time.

- The folder can be read: the session is the account's whose home is that folder, by the
  core's path rule (`moxi.accounts.path_key`, equal keys). Any other folder makes it
  uncovered, one inside an account's home included, since Claude Code keeps its sessions
  apart there. This still decides when the process start time can't be read; that entry
  remains only while turns' held list names the same session and pid, and a failed turns
  read drops it.
- It can't be: the session is the account's whose home holds its transcript. With no such
  transcript it is uncovered, with no folder, once its process is `health.OLD_S` old: a
  new session has no transcript yet. With no start time either, its age isn't known and it
  isn't named.

An uncovered session is named in the reading only when its record has no clock
(`health.has_clock`), since one with a clock is timed like any other. The list is worked
out at each tick that read turns' list and kept at the others, and an entry goes as soon
as its process is gone. It changes no record and nothing the timer does. A Claude session
with no turns endpoint in a folder no account names is one nothing tells the watcher of.

For an interactive session the process turns names started its endpoint: Claude Code, or a
shell Claude Code started, which has its environment. For a headless one it is turns'
host, which hands its own environment to each run. Linux and macOS show the environment
the process started with, Windows the one it has now. A wrong reading could leave a
session out of `uncovered` or name a wrong folder there, and could give its record a wrong
`account`; it changes no record's clock and no timer.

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

from . import api, health, records
from . import timer as _timer
from .clock import MISSING, UNKNOWN, Clock
from .drift import Store
from .settings import MODULE, default, schema

log = logging.getLogger("moxi.cache")

#: `claude agents --json` runs at least every this many ticks.
AGENTS_EVERY = 3
#: How long one `claude agents --json` may take.
AGENTS_TIMEOUT = 20
#: The kind of session the watcher keeps records for.
INTERACTIVE = "interactive"
#: The harnesses whose sessions the watcher keeps records for, by turns' name.
CLAUDE = "claude"
CODEX = "codex"
OPENCODE = "opencode"
#: The harnesses whose live sessions only turns' list names: each record of theirs
#: leaves by that list alone.
HOSTED = (OPENCODE, CODEX)
#: An OpenCode session's clock is read at least every this many ticks.
OPENCODE_EVERY = 3
#: How the log names a session of each harness turns lists.
HARNESS_WORDS = {CLAUDE: "a Claude", CODEX: "a Codex", OPENCODE: "an OpenCode"}
#: The shortest tick the watcher keeps, whatever the config says.
MIN_TICK = 1


class ShapeError(Exception):
    """`claude agents --json` printed a shape the watcher does not know."""


class AgentsUnreadable(Exception):
    """`claude agents --json` could not be run or printed no JSON."""


@dataclass(frozen=True)
class Live:
    """One live session: an interactive one as `claude agents --json` lists it, or one
    turns hosts. An OpenCode session carries its host's report: `cache_source`, the
    database (None when the host reported none), and `agent_model`, the default agent
    and its model (`MISSING` when the host reported none). A Codex session carries
    `cache_source`, the sessions folder of the Codex home its host's app-server uses
    (None when the host reported none)."""

    pid: int
    session: str
    harness: str = CLAUDE
    cache_source: str | None = None
    agent_model: object = field(default=MISSING, hash=False)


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
    facts = harness_table.built_in()[CLAUDE]
    given = effective_env.get(facts.own_dir_env) or core_accounts.DEFAULT_HOME
    try:
        home_dir = harness_table.own_dir(CLAUDE, env)
    except LookupError:
        home_dir = None
    return Account(CLAUDE, CLAUDE, facts.display_name, given, home_dir, default=True,
                   configured=False)


def listed_accounts() -> list[Account]:
    """Every Claude account the core lists (`moxi.accounts.listed`). Raises
    `moxi.config.ConfigError` when the `accounts` setting is refused."""
    return core_accounts.listed(CLAUDE)


def account_env(account: Account, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """`env` (`os.environ` without one) with `account`'s variable set or removed
    (`moxi.accounts.env_for`): the environment a child runs in as that account."""
    found = dict(os.environ if env is None else env)
    for name, value in core_accounts.env_for(account).items():
        if value is None:
            found.pop(name, None)
        else:
            found[name] = value
    return found


def run_agents(account: Account | None = None, timeout: float = AGENTS_TIMEOUT):
    """`claude agents --json` as `account` (in this process's own environment without
    one), parsed, through `moxi.proc.run`, which ends what it started at the timeout on
    every system. The program is the core's (`moxi.harnesses.binary`). Raises
    `AgentsUnreadable`."""
    env = None if account is None else account_env(account)
    exe = harness_table.binary(CLAUDE, env)
    if exe is None:
        raise AgentsUnreadable(f"no claude on PATH or at Claude Code's install place "
                               f"({harness_table.install_place(CLAUDE, env)})")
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


def _text(value) -> str | None:
    return value if isinstance(value, str) and value else None


def hosted_sessions() -> list[Live]:
    """turns' live Claude, OpenCode and Codex sessions, each with its endpoint's pid (the
    host's, for a session a turns host runs); an OpenCode one also with its host's report
    of `cache_source` and `agent_model`, and a Codex one with its host's `cache_source`,
    from the session's info (None when it reported none, an empty one or one that is no
    text). One with no id or no pid, or of another harness, is passed over. Each session
    is closed. [] without turns. Raises what `turns.sessions()` raises."""
    found = modules.load("turns")
    if not found.ok:
        return []
    live: list[Live] = []
    for session in found.api.sessions():
        try:
            pid, session_id, harness = session.pid, session.session_id, session.harness
            if (harness not in (CLAUDE, *HOSTED) or not isinstance(session_id, str)
                    or not session_id or not isinstance(pid, int) or isinstance(pid, bool)):
                continue
            if harness == CLAUDE:
                live.append(Live(pid, session_id))
                continue
            info = session.info
            source = _text(info.get("cache_source"))
            if harness == CODEX:
                live.append(Live(pid, session_id, CODEX, cache_source=source))
                continue
            live.append(Live(pid, session_id, OPENCODE, cache_source=source,
                             agent_model=info.get("agent_model", MISSING)))
        finally:
            session.close()
    return live


def read_only_store() -> Store:
    """The drift store the watcher's Codex reads take: read-only (`api.open_store` with
    `learn=False`), so it writes nothing, takes no lock and reads the record again when
    its file changes. comms' daemon is the one learner."""
    return api.open_store(learn=False)


def process_claude_dir(pid: int) -> Path | None:
    """The Claude folder process `pid` uses, by the core's rule (`moxi.harnesses.own_dir`)
    over the process's environment (`moxi.proc.process_env`); None when its environment
    can't be read or is empty, nothing places its home, or the folder it names is
    relative, since that is under a working directory this process doesn't know."""
    env = _proc.process_env(pid)
    if not env:
        return None
    try:
        found = harness_table.own_dir(CLAUDE, env)
    except LookupError:
        return None
    return found if found is not None and found.is_absolute() else None


def _file_stat(path: str) -> tuple | None:
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return None
    return st.st_size, st.st_mtime_ns


def database_stat(cache_source: str | None) -> tuple | None:
    """What an OpenCode database holds now, by its file's and its `-wal` file's size and
    modification time (each None when it can't be read); None with no database."""
    if not cache_source:
        return None
    return _file_stat(cache_source), _file_stat(cache_source + "-wal")


def sessions_dir(env=None) -> Path:
    """Claude Code's sessions folder, `${CLAUDE_CONFIG_DIR:-~/.claude}/sessions`."""
    home = harness_table.own_dir(CLAUDE, env)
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
    """What the watcher holds of one account's live list between ticks: what its sessions
    folder held at the last ask (`stamp`), whether the next tick asks (`ask`), why its
    last ask failed (`failure`, None when it was read), and the sessions its last good
    list named (`live`, None before one)."""

    account: Account
    stamp: frozenset | None = None
    ask: bool = True
    failure: str | None = None
    live: list[Live] | None = None

    @property
    def sessions_dir(self) -> Path | None:
        """The folder whose changes ask for the list again."""
        home = self.account.home_dir
        return None if home is None else home / "sessions"


@dataclass(frozen=True)
class Uncovered:
    """A live Claude session no watched account covers: the process turns names for it
    and that process's start time when it can be read, and the folder it uses, None when
    it can't be read."""

    session: str
    pid: int
    started: float | None
    claude_dir: str | None


@dataclass
class Seen:
    """What the watcher holds of one live session between ticks."""

    pid: int
    path: Path | None = None
    #: The root that held the transcript at `path`, as sessions' `find` names it; for a
    #: Codex session, the folder its host reported, which `path` was found under.
    root: str | None = None
    stat: tuple | None = None
    clock: Clock | None = None
    read_at: float | None = None
    last_request: float | None = None
    #: The process's start time by `moxi.proc.identity`, read once for `pid`; None when
    #: it can't be read.
    started: float | None = None
    harness: str = CLAUDE
    #: Ticks since the clock was last read.
    unread_ticks: int = 0
    #: The id of the session's account; None when no watched account holds it.
    account: str | None = None


def process_started(pid: int) -> float | None:
    """The start time of process `pid` (`moxi.proc.identity`), or None when it can't be
    read: gone, or not readable by this account."""
    found = _proc.identity(pid)
    return None if found is None else found.started


def make_record(session: str, seen: Seen, now: float, *, warn_before: float,
                stale_after: float, asks: Sequence[str] | None) -> dict:
    clock = seen.clock
    return {"v": records.VERSION, "session": session, "harness": seen.harness, "pid": seen.pid,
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
    gives None), `started` (a pid's start time, `process_started`), `hosted` (turns'
    live Claude, OpenCode and Codex sessions, `hosted_sessions`), `claude_dir` (the Claude
    folder a pid uses, `process_claude_dir`), `alive` (whether a pid that started at a time
    still runs, `timer.process_alive`) and `open_store` (the read-only drift store the
    Codex reads take, `read_only_store`; it may raise).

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
                 hosted: Callable[[], Sequence[Live]] = hosted_sessions,
                 claude_dir: Callable[[int], Path | None] = process_claude_dir,
                 alive: Callable[[int, float], bool] = _timer.process_alive,
                 open_store: Callable[[], Store] | None = None):
        self.agents = agents
        self.accounts = accounts
        self.started = started
        self.hosted = hosted
        self.claude_dir = claude_dir
        self.alive = alive
        self.open_store = read_only_store if open_store is None else open_store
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
        #: wrote nothing because no live list could be read.
        self.current: dict[str, dict] | None = None
        self.tick_at: float | None = None
        #: The newest tick that held some account's live list; None until one.
        self.listed_at: float | None = None
        #: The session ids whose records this tick neither wrote nor removed, because
        #: their own list could not be read: the timer keeps its state for them.
        self.held: set[str] = set()
        #: Each watched account's listing, by account id, in the accounts' order.
        self.listings: dict[str, Listing] = {}
        #: turns' live sessions of each harness in `HOSTED`, as last read; None while
        #: turns' list is unread.
        self.turns_hosted: dict[str, list[Live]] | None = None
        #: The drift store the Codex reads take, None until one opens; and the tick that
        #: last tried to open one.
        self.store: Store | None = None
        self._store_tried: int | None = None
        #: The live Claude sessions with no clock that no watched account covers.
        self.uncovered: list[Uncovered] = []
        self.seen: dict[str, Seen] = {}
        self._hosted: list[Live] = []     # turns' live Claude sessions, as last read
        self._ask_turns = True            # ask turns at the next tick
        #: The folder each process in turns' list uses, by pid and start time, as its
        #: text and its path key; None when it can't be read.
        self._claude_dirs: dict[tuple[int, float | str], tuple[str, str] | None] = {}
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
        due = self._due(listings)
        turns_read = bool(due or self._ask_turns) and self._refresh_hosted()
        for listing in due:
            self._refresh(listing, several=len(listings) > 1)
        self.ticks += 1
        named, kept = self._named(listings)
        alone = [live for live in self._hosted
                 if live.session not in named and live.session not in kept]
        readable = any(listing.failure is None for listing in listings)
        self._drop_gone({*named, *kept, *(live.session for live in alone)},
                        readable=readable)
        written: list[Live] = []
        hosted_live = [live for harness in HOSTED
                       for live in (self.turns_hosted or {}).get(harness, ())]
        if readable or hosted_live:
            claude = [*(live for live, _account in named.values()), *alone] if readable else []
            written = self._write_records([*claude, *hosted_live], named, now)
        self.held = set(self.seen) - set(self.current or ())
        if readable:
            self.listed_at = now
        if turns_read:
            self.uncovered = self._find_uncovered(alone, now)
        hosted = {(live.session, live.pid) for live in self._hosted}
        self.uncovered = [each for each in self.uncovered
                          if ((each.session, each.pid) in hosted
                              if each.started is None
                              else self.alive(each.pid, each.started))]
        return written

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

    def _due(self, listings: Sequence[Listing]) -> list[Listing]:
        """The listings this tick asks for: every one each `AGENTS_EVERY` ticks, else one
        whose last ask failed, that was never asked for, or whose sessions folder
        changed."""
        due = []
        for listing in listings:
            stamp = sessions_stamp(listing.sessions_dir)
            if listing.ask or self.ticks % AGENTS_EVERY == 0 or stamp != listing.stamp:
                listing.stamp = stamp
                due.append(listing)
        return due

    def _named(self, listings: Sequence[Listing]
               ) -> tuple[dict[str, tuple[Live, Account]], set[str]]:
        """The sessions the accounts' good lists name, each with its account, the first
        one that lists it; and the sessions only a failed account's last good list names,
        whose records stand as they are."""
        named: dict[str, tuple[Live, Account]] = {}
        unsafe: set[str] = set()
        for listing in listings:
            if listing.failure is not None:
                continue
            for live in listing.live or ():
                if records.record_path(live.session, self.records_dir) is None:
                    unsafe.add(live.session)
                    continue
                named.setdefault(live.session, (live, listing.account))
        self.say("unsafe", None if not unsafe else
                 "`claude agents --json` listed session ids that cannot name a record file "
                 f"({', '.join(map(repr, sorted(unsafe)))}); they get no clock record")
        kept = {live.session for listing in listings if listing.failure is not None
                for live in listing.live or ()}
        return named, kept - set(named)

    def _drop_gone(self, live: set[str], *, readable: bool) -> None:
        """Forget every session that left its own harness's live list, and remove its
        record. `live` are Claude's sessions, a failed account's last good list included,
        and `readable` whether some account's list could be read. Nothing of an account
        whose list failed goes, nor any Claude session while no list can be read, nor a
        session of a harness in `HOSTED` while turns' list can't be."""
        hosted = None if self.turns_hosted is None else {
            each.session for lives in self.turns_hosted.values() for each in lives}
        failed = {listing.account.id for listing in self.listings.values()
                  if listing.failure is not None}
        for session, seen in list(self.seen.items()):
            if seen.harness in HOSTED:
                gone = hosted is not None and session not in hosted
            else:
                # One with no clock read has no record and no timer state to keep.
                gone = session not in live and (
                    seen.clock is None or (readable and seen.account not in failed))
            if gone:
                del self.seen[session]
        read = {*((CLAUDE,) if readable else ()), *(HOSTED if hosted is not None else ())}
        if read:
            self._remove_others(live | (hosted or set()), failed=failed, read=read)

    def _write_records(self, listed: Sequence[Live],
                       named: Mapping[str, tuple[Live, Account]], now: float) -> list[Live]:
        """Read and write the record of each session in `listed`, the first of each id,
        and set `current`. `named` gives the account of a session an account's list
        named."""
        private_dir(self.records_dir.parent)
        private_dir(self.records_dir)
        current: dict[str, dict] = {}
        written: list[Live] = []
        for live in listed:
            if live.session in current:
                continue
            seen = self._see(live)
            if live.session in named:
                seen.account = named[live.session][1].id
            elif live.harness == CLAUDE:
                self._place(live, seen)
            self._observe(live, seen)
            asks = self.asking(live.session, live.pid) if seen.started is not None else ()
            record = current[live.session] = make_record(
                live.session, seen, now, warn_before=self.warn_before,
                stale_after=self.stale_after, asks=asks)
            written.append(live)
            try:
                write_record(self.records_dir, record)
                self.say("write", None)
            except OSError as exc:
                self.say("write", f"cannot write the clock record of {live.session}: {exc}")
        self.current = current
        return written

    def _find_uncovered(self, alone: Sequence[Live], now: float) -> list[Uncovered]:
        """The sessions of `alone`, turns' Claude sessions no account's list names, that
        no watched account covers and whose record has no clock (module doc)."""
        found: list[Uncovered] = []
        for live in alone:
            seen = self._see(live)
            record = (self.current or {}).get(live.session)
            if record is None:            # no account's list was read: nothing was written
                self._place(live, seen)
                path = records.record_path(live.session, self.records_dir)
                record = None if path is None else records.load(path)
            claude_dir = self._claude_dir(live, seen)
            if seen.account is not None:
                continue
            if claude_dir is None and (seen.started is None
                                       or now - seen.started < health.OLD_S):
                continue
            if record is not None and health.has_clock(record):
                continue
            found.append(Uncovered(live.session, live.pid, seen.started,
                                   None if claude_dir is None else claude_dir[0]))
        return found

    def _write_reading(self) -> None:
        """Replace the reading whole with this tick's. Nothing to write before a first
        tick time."""
        if self.tick_at is None:
            return
        doc = {"v": records.READING_VERSION, "pid": os.getpid(), "tick_at": self.tick_at,
               "listed_at": self.listed_at, "stale_after": self.stale_after,
               records.UNREAD: [
                   {"account": listing.account.id, "name": listing.account.name,
                    "reason": listing.failure}
                   for listing in self.listings.values() if listing.failure is not None],
               records.UNCOVERED: [
                   {"session": each.session, "pid": each.pid, "folder": each.claude_dir}
                   for each in self.uncovered]}
        try:
            atomic_write(self.reading, json.dumps(doc) + "\n")
            self.say("reading", None)
        except OSError as exc:
            self.say("reading", f"cannot write the watcher's reading {self.reading}: {exc}")

    def _refresh_hosted(self) -> bool:
        """Ask turns for its live Claude, OpenCode and Codex sessions. False when its list
        raised, which is logged once until it answers again and asks again at the next
        tick; the tick then has none of them, and leaves OpenCode's and Codex's records as
        they are."""
        try:
            hosted = list(self.hosted())
        except Exception as exc:                              # noqa: BLE001
            self._ask_turns = True
            if "turns" not in self._said:
                self.say("turns", f"turns' live sessions could not be listed ({exc}); "
                                  "the tick keeps claude agents' list and writes no "
                                  "OpenCode or Codex record")
            self.turns_hosted, self._hosted = None, []
            return False
        self._ask_turns = False
        self.say("turns", None)
        found: dict[str, dict[str, Live]] = {harness: {} for harness in (CLAUDE, *HOSTED)}
        unsafe: dict[str, set[str]] = {harness: set() for harness in found}
        for live in hosted:
            if records.record_path(live.session, self.records_dir) is None:
                unsafe[live.harness].add(live.session)
                continue
            found[live.harness].setdefault(live.session, live)
        for harness in found:
            ids = ", ".join(map(repr, sorted(unsafe[harness])))
            self.say(f"unsafe-{harness}", None if not ids else
                     f"turns listed {HARNESS_WORDS[harness]} session id that cannot name a "
                     f"record file ({ids}); it gets no clock record")
        self._hosted = list(found[CLAUDE].values())
        self.turns_hosted = {harness: list(found[harness].values()) for harness in HOSTED}
        pids = {live.pid for live in self._hosted}
        self._claude_dirs = {key: found_dir for key, found_dir in self._claude_dirs.items()
                         if key[0] in pids}
        return True

    def _refresh(self, listing: Listing, *, several: bool) -> None:
        """Ask for one account's live list. One that can't be read leaves its last good
        list in `listing.live` and why in `listing.failure`; the log names the account
        when there are several."""
        topic = f"agents:{listing.account.id}"
        whose = f"account {listing.account.id}: " if several else ""
        try:
            listed = parse_agents(self.agents(listing.account))
        except AgentsUnreadable as exc:
            listing.ask, listing.failure = True, str(exc)
            self.say(topic, f"{whose}{exc}; no clock record is written from its list "
                            "until it can be read")
            return
        except ShapeError as exc:
            listing.ask = True
            listing.failure = (f"`claude agents --json` printed {exc}, a shape the "
                               "watcher does not know")
            self.say(topic, f"{whose}{listing.failure}; it writes no clock record from "
                            "its list until it does")
            return
        listing.ask, listing.failure, listing.live = False, None, listed
        self.say(topic, None)

    def _remove_others(self, keep: set[str], *, failed: set[str], read: set[str]) -> None:
        """Remove the record of every session not in `keep` whose own harness's live list
        could be read (its harness is in `read`), and stray temporary files; a Claude one
        not while its account is one of `failed`. While some account is, a record that
        names no account because an older watcher wrote it stays too. One whose harness
        can't be read, or is none of the watcher's, is Claude's."""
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
            if not stray:
                record = records.load(path)
                harness = record["harness"] if record is not None else CLAUDE
                if harness not in HOSTED:
                    harness = CLAUDE
                if harness not in read:
                    continue
                if harness == CLAUDE and failed and (
                        record is None or records.ACCOUNT not in record
                        or record[records.ACCOUNT] in failed):
                    continue
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                self.say("remove", f"cannot remove {path}: {exc}")

    def _see(self, live: Live) -> Seen:
        """What the watcher holds of one live session, its process's start time read when
        the session or its pid is new."""
        seen = self.seen.get(live.session)
        if seen is not None and seen.harness != live.harness:
            seen = None
        if seen is None or seen.pid != live.pid:
            started = self.started(live.pid)
            if seen is None:
                seen = self.seen[live.session] = Seen(live.pid, harness=live.harness)
            seen.pid, seen.started = live.pid, started
        return seen

    def _claude_dir(self, live: Live, seen: Seen) -> tuple[str, str] | None:
        """The folder the process of a session turns lists uses, as its text and its path
        key, read once for a pid and its start time, or for a pid and its session when the
        start time can't be read, since the pid may then have passed to another process;
        None when it can't be read."""
        key = (live.pid, live.session if seen.started is None else seen.started)
        if key not in self._claude_dirs:
            try:
                claude_dir = self.claude_dir(live.pid)
                self._claude_dirs[key] = None if claude_dir is None else (
                    str(claude_dir), core_accounts.path_key(claude_dir))
            except Exception as exc:      # noqa: BLE001 -- one session's failed look must not stop the tick
                self.say("folder", "cannot read the Claude folder of the process of session "
                                   f"{live.session} ({type(exc).__name__}: {exc})")
                self._claude_dirs[key] = None
        return self._claude_dirs[key]

    def _place(self, live: Live, seen: Seen) -> None:
        """Set the account of a session no account's list names: the one whose home is the
        folder the session uses, and when that can't be read, the one whose home holds its
        transcript; None when neither gives one."""
        claude_dir = self._claude_dir(live, seen)
        if claude_dir is None:
            self._locate(live, seen)
            seen.account = None if seen.path is None else self._holder(seen.path)
            return
        seen.account = next((listing.account.id for listing in self.listings.values()
                             if listing.account.home_dir is not None
                             and core_accounts.path_key(listing.account.home_dir) == claude_dir[1]),
                            None)

    def _holder(self, path: Path) -> str | None:
        """The id of the watched account whose home holds `path` (the deepest), by the
        core's path rule (`moxi.accounts.path_key`); None when none does."""
        key = core_accounts.path_key(path)
        best: tuple[int, str] | None = None
        for listing in self.listings.values():
            home = listing.account.home_dir
            if home is None:
                continue
            home_key = core_accounts.path_key(home)
            inside = key == home_key or key.startswith(home_key.rstrip("/\\") + os.sep)
            if inside and (best is None or len(home_key) > best[0]):
                best = (len(home_key), listing.account.id)
        return None if best is None else best[1]

    def _locate(self, live: Live, seen: Seen) -> None:
        """Find a Claude session's transcript when none is known or it has gone: first
        under its account's projects root (each watched account's, in order, for a session
        of none), then across every root sessions reads with no root named."""
        if seen.path is not None and seen.path.is_file():
            return
        own = self.listings.get(seen.account) if seen.account is not None else None
        owners = [listing.account for listing in
                  ([own] if own is not None else self.listings.values())
                  if listing.account.home_dir is not None]
        seen.path = seen.root = None
        try:
            found = find(CLAUDE, live.session, root=[
                api.projects_root(account_env(owner)) for owner in owners]) if owners else None
            if found is None or not found.found:
                found = find(CLAUDE, live.session)
        except (ConfigError, OSError) as exc:
            self.say("root", f"cannot find transcripts: {exc}")
            return
        hit = next((probe for probe in found.probes if probe.hit), None)
        if hit is not None:
            seen.path, seen.root = Path(found.hits[0].source.path), hit.root

    def _observe(self, live: Live, seen: Seen) -> None:
        """Find and stat one session's transcript or database; read its clock when it
        changed, at the time of that read."""
        if live.harness == OPENCODE:
            self._observe_opencode(live, seen)
            return
        if live.harness == CODEX:
            self._observe_codex(live, seen)
            return
        self._locate(live, seen)
        stat = None
        if seen.path is not None:
            try:
                st = seen.path.stat()
                stat = (str(seen.path), st.st_size, st.st_mtime_ns)
            except OSError:
                stat = None
        if seen.clock is None or stat != seen.stat or seen.clock.kind == UNKNOWN:
            at = self.now()
            clock = self.read(CLAUDE, live.session, now=at, projects_root=seen.root)
            self._took(seen, clock, stat, at)

    @staticmethod
    def _took(seen: Seen, clock: Clock, stat, now: float) -> None:
        seen.clock, seen.stat, seen.read_at, seen.unread_ticks = clock, stat, now, 0
        seen.last_request = now - clock.age_s if clock.age_s is not None else None

    def _observe_opencode(self, live: Live, seen: Seen) -> None:
        """Stat one OpenCode session's database; read its clock with the host's report
        when the database or the report changed, the last read was `unknown`, or it has
        not read for `OPENCODE_EVERY - 1` ticks."""
        stat = (live.cache_source, live.agent_model, database_stat(live.cache_source))
        if (seen.clock is None or stat != seen.stat or seen.clock.kind == UNKNOWN
                or seen.unread_ticks >= OPENCODE_EVERY - 1):
            at = self.now()
            clock = self.read(OPENCODE, live.session, now=at,
                              cache_source=live.cache_source, agent_model=live.agent_model)
            self._took(seen, clock, stat, at)
        else:
            seen.unread_ticks += 1

    def _drift_store(self) -> Store | None:
        """The read-only drift store, opened at the first Codex read and, while it won't
        open, tried again at each tick, the failure logged once; None while it won't."""
        if self.store is None and self._store_tried != self.ticks:
            self._store_tried = self.ticks
            try:
                self.store = self.open_store()
                self.say("store", None)
            except Exception as exc:      # noqa: BLE001 -- a store that won't open must not stop the tick
                self.say("store", "cannot open the cache drift record "
                                  f"({type(exc).__name__}: {exc}); Codex sessions on a "
                                  "measured model read unknown until it opens")
        return self.store

    def _locate_rollout(self, live: Live, seen: Seen) -> None:
        """Find a Codex session's rollout under the folder its host reported, when none
        is known for that folder or the file has gone."""
        if (seen.path is not None and seen.root == live.cache_source
                and seen.path.is_file()):
            return
        seen.path, seen.root = None, live.cache_source
        if not live.cache_source:
            return
        try:
            found = find(CODEX, live.session, root=Path(live.cache_source))
        except (ConfigError, OSError, ValueError) as exc:
            self.say("codex-root", f"cannot find Codex rollouts under "
                                   f"{live.cache_source}: {exc}")
            return
        self.say("codex-root", None)
        if found.found:
            seen.path = Path(found.hits[0].source.path)

    def _observe_codex(self, live: Live, seen: Seen) -> None:
        """Find and stat one Codex session's rollout; read its clock with the reported
        folder and the read-only drift store when the session is new, the rollout, the
        folder or the drift record changed, or the last read was `unknown`."""
        self._locate_rollout(live, seen)
        store = self._drift_store()
        rollout = None if seen.path is None else _file_stat(str(seen.path))
        drift = None if store is None else _file_stat(str(store.path))
        stat = (live.cache_source, None if seen.path is None else str(seen.path), rollout,
                drift)
        if seen.clock is None or stat != seen.stat or seen.clock.kind == UNKNOWN:
            at = self.now()
            clock = self.read(CODEX, live.session, now=at, cache_source=live.cache_source,
                              store=store)
            self._took(seen, clock, stat, at)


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
    log.info("watching live Claude and hosted OpenCode and Codex sessions; records under %s",
             watcher.records_dir)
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


__all__ = ["Watcher", "Live", "Listing", "Seen", "Uncovered", "ShapeError",
           "AgentsUnreadable", "parse_agents", "run_agents", "listed_accounts", "own_account",
           "account_env", "process_claude_dir", "process_started", "AGENTS_ARGS", "sessions_dir",
           "sessions_stamp", "make_record", "database_stat", "write_record", "run", "main",
           "AGENTS_EVERY", "AGENTS_TIMEOUT", "OPENCODE_EVERY", "HOSTED", "read_only_store"]
