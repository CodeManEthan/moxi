"""The watcher, `moxi-cache-watch`: it keeps a clock record for every live Claude session
and every OpenCode session turns' OpenCode host runs.

**The watcher writes what the clock read, for display and for the timer. No
verdict is made from its records; a caller that decides about a cache calls `api.read`.**
A record can lag the transcript by a tick, so it is not evidence.

At each tick (`watch.tick_s`, 10 s by default):

1. Every third tick, and whenever a file in Claude Code's sessions folder
   (`${CLAUDE_CONFIG_DIR:-~/.claude}/sessions`) is added, removed or rewritten, it runs
   `claude agents --json` for the live interactive sessions (pid and session id). Claude
   Code rewrites a session's file there at a `/clear`, a resume and each change of status,
   so a new id is seen within a tick. The list and the folder are Claude Code's own records
   of its sessions, read as files are read. With turns installed, the same tick also asks
   turns for its live sessions (`turns.sessions()`, which probes every live turns
   endpoint and sweeps dead ones in turns' runtime folder) and adds each Claude one whose
   session id the list did not name, with its endpoint's pid (`hosted_sessions`): a
   headless session turns' Claude host runs is no interactive session, and between its
   turns no `claude` runs at all, so `claude agents` never lists it. A
   `turns.sessions()` that raises is logged once until it answers again, and the tick
   keeps `claude agents`' list.
   turns' list also names the OpenCode sessions its OpenCode host runs, each with the
   host's pid and the host's report of its database (`cache_source`) and its default
   agent's model (`agent_model`). That list is turns' alone: a tick that reads it writes
   OpenCode's records whether or not `claude agents` can be read, and a tick whose turns
   list raised asks turns again at the next tick and writes or removes no OpenCode record.
2. For each live Claude session it finds the transcript through sessions and stats it.
   When its size or modification time changed, or the last read was `unknown`, it reads
   the clock (`api.read`). For each live OpenCode session it stats the database the host
   reported and its `-wal` file, and reads the clock with the host's report when either
   one's size or modification time or the report changed, when the last read was
   `unknown`, or when it has not read for `OPENCODE_EVERY - 1` ticks (Windows can stamp a
   write late while the server holds the file open). A session the host reported nothing
   for reads `unknown`, so its record has no clock and the timer asks nothing about it.
3. It writes `RUNTIME/cache/clock/<session>.json` by atomic replace
   (`moxi.files.atomic_write`, in a private directory: `records`), with `seen_at` at this
   tick whether it read or not, and `process_started`, the start time of the session's
   process by `moxi.proc.identity`, read when the session or its pid is first seen (null
   when it can't be read), and removes the record of a session that left its own
   harness's live list, at a tick that read that list. Every record it writes carries `warn_before` (the effective
   `segment.warn_before_s`) and `stale_after` (three times the effective tick), both in
   seconds, from the config as read at this tick, so a config change reaches every record
   within one tick (`records`). The tick that sets `stale_after` is the one the watcher
   then waits, so a fresh record never shows dim. Every record also carries `asks`, the
   timer's subscriptions this watcher will ask about the session (`Timer.asking`), or
   null while the timer has loaded nothing; a session whose process has no start time
   gets an empty list, since the timer asks nothing about it.
4. After every tick, whatever it wrote, it replaces its reading, `RUNTIME/cache/watch.json`
   (`records`), through `moxi.files.atomic_write`: `tick_at` is this tick, and `listed_at`
   moves to it only at a tick that held Claude's live list and was not halted, one with no
   live session included. A write that fails is logged once per change and the tick goes on.
   The reading is not under `clock/`, so no listing of the records sees it.
5. It runs the timer's work for the tick (`timer`) over the records it wrote, holding
   the timer's state for the sessions whose list this tick could not read (`held`).

Before the first tick, `run` loads the timer's subscriptions once (`Timer.reload`), so the
first tick's records carry `asks` too.

A session id is used in a path only after the reader's own check (`records.record_path`):
an id it refuses, such as one holding `/` or `..`, gets no record and one log line.

A shape of `claude agents --json` it does not know stops its writes, with one log line
naming the shape, until the shape is one it knows again; the records then stand still and
show dim. When the list cannot be read at all (no `claude`, an exit, a timeout), the tick
writes no Claude record and the next tick asks again. Either way the reading's `tick_at` moves
and its `listed_at` stands still, so a reader can tell a watcher that runs and cannot list
from one that stopped. Each log line is written once per change of
what it says. Codex sessions, and OpenCode sessions no turns host runs, get no records.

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
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from moxi import modules
from moxi import harnesses as harness_table
from moxi import proc as _proc
from moxi.config import Config, ConfigError
from moxi.files import atomic_write, private_dir
from moxi_sessions.api import find

from . import api, records
from . import timer as _timer
from .clock import MISSING, UNKNOWN, Clock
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
OPENCODE = "opencode"
#: An OpenCode session's clock is read at least every this many ticks.
OPENCODE_EVERY = 3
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
    and its model (`MISSING` when the host reported none)."""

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


def install_place(env=None) -> Path:
    """Where Claude Code's own installer puts its program, under the user's home:
    `~/.local/bin/claude`, and `claude.exe` on Windows. The home is `HOME` (`USERPROFILE`
    on Windows) in `env`, else `Path.home()`."""
    env = os.environ if env is None else env
    windows = sys.platform == "win32"
    home = env.get("USERPROFILE" if windows else "HOME") or str(Path.home())
    return Path(home) / ".local" / "bin" / ("claude.exe" if windows else "claude")


def claude_binary(env=None) -> str | None:
    """`claude` on PATH, else at Claude Code's install place under the home
    (`install_place`). A user service's PATH often lacks the second."""
    env = os.environ if env is None else env
    found = shutil.which("claude", path=env.get("PATH"))
    if found:
        return found
    fallback = install_place(env)
    return str(fallback) if fallback.is_file() and os.access(fallback, os.X_OK) else None


def run_agents(timeout: float = AGENTS_TIMEOUT):
    """`claude agents --json`, parsed, through `moxi.proc.run`, which ends what it started
    at the timeout on every system. Raises `AgentsUnreadable`."""
    exe = claude_binary()
    if exe is None:
        raise AgentsUnreadable(f"no claude on PATH or at Claude Code's install place "
                               f"({install_place()})")
    try:
        proc = _proc.run([exe, *AGENTS_ARGS], timeout_s=timeout)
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
    """turns' live Claude and OpenCode sessions, each with its endpoint's pid (the host's,
    for a session a turns host runs); an OpenCode one also with its host's report of
    `cache_source` and `agent_model`, from the session's info. [] without turns. Raises
    what `turns.sessions()` raises."""
    found = modules.load("turns")
    if not found.ok:
        return []
    live: list[Live] = []
    for session in found.api.sessions():
        try:
            pid, session_id, harness = session.pid, session.session_id, session.harness
            if (harness not in (CLAUDE, OPENCODE) or not isinstance(session_id, str)
                    or not session_id or not isinstance(pid, int) or isinstance(pid, bool)):
                continue
            if harness == CLAUDE:
                live.append(Live(pid, session_id))
                continue
            info = session.info
            source = info.get("cache_source")
            live.append(Live(pid, session_id, OPENCODE,
                             cache_source=source if isinstance(source, str) and source else None,
                             agent_model=info.get("agent_model", MISSING)))
        finally:
            session.close()
    return live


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
    home = harness_table.own_dir("claude", env)
    assert home is not None
    return home / "sessions"


def sessions_stamp(sessions_dir: Path):
    """What the sessions folder holds now: each `.json` file's name, size and
    modification time. None when the folder cannot be read."""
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
class Seen:
    """What the watcher holds of one live session between ticks."""

    pid: int
    path: Path | None = None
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
            "process_started": seen.started}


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
    `agents` (the live list), `read` (the clock), `now`, `projects_root` (where
    transcripts are found), `records_dir` (where records go), `session_files_dir` (the folder whose
    changes ask for the list again), `reading` (the reading's file; by default
    `watch.json` beside `records_dir`, which is `records.reading_path()` for the default
    directory), `asking` (what the timer asks about a session and its pid, written as
    the record's `asks`; `run` sets it to its timer's `Timer.asking`, and by default it
    gives None), `started` (a pid's start time, `process_started`) and `hosted` (turns'
    live Claude and OpenCode sessions, `hosted_sessions`).

    `warn_before` and `stale_after` are what the next tick writes into every record;
    `run` sets them from the config before each tick. They start at the keys' defaults."""

    def __init__(self, *, agents: Callable[[], object] = run_agents,
                 read: Callable[..., Clock] = api.read,
                 now: Callable[[], float] = time.time,
                 projects_root: Callable[[], str] | None = None,
                 records_dir: Path | None = None, session_files_dir: Path | None = None,
                 reading: Path | None = None,
                 asking: Callable[[str, int], Sequence[str] | None] | None = None,
                 started: Callable[[int], float | None] = process_started,
                 hosted: Callable[[], Sequence[Live]] = hosted_sessions):
        self.agents = agents
        self.started = started
        self.hosted = hosted
        self.asking = asking or (lambda session, pid: None)
        self.read = read
        self.now = now
        self.projects_root = projects_root or (lambda: api.projects_root(None))
        self.records_dir = records.record_dir() if records_dir is None else Path(records_dir)
        self.session_files_dir = sessions_dir() if session_files_dir is None else Path(session_files_dir)
        self.reading = (self.records_dir.parent / records.READING_NAME if reading is None
                        else Path(reading))
        self.warn_before = default("segment.warn_before_s")
        self.stale_after = records.STALE_TICKS * max(MIN_TICK, default("watch.tick_s"))
        self.ticks = 0
        #: The records this tick wrote, by session id, for the timer; None when the tick
        #: wrote nothing because the live list could not be read or has a shape it does
        #: not know.
        self.current: dict[str, dict] | None = None
        self.tick_at: float | None = None
        #: The newest tick that held Claude's live list and was not halted; None until one.
        self.listed_at: float | None = None
        #: The session ids whose records this tick neither wrote nor removed, because
        #: their harness's list could not be read: the timer keeps its state for them.
        self.held: set[str] = set()
        self.live: list[Live] | None = None
        #: turns' live OpenCode sessions, as last read; None while turns' list is unread.
        self.opencode: list[Live] | None = None
        self._ask_turns = True            # ask turns at the next tick
        self.seen: dict[str, Seen] = {}
        self._stamp = None
        self._ask = True                  # ask for the list at the next tick
        self._halted = False              # the list's shape is not one the watcher knows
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
        stamp = sessions_stamp(self.session_files_dir)
        claude_read = True
        if self._ask or self.ticks % AGENTS_EVERY == 0 or stamp != self._stamp:
            self._stamp = stamp
            hosted = self._list_hosted()
            claude_read = self._refresh(hosted)
            opencode_read = self._refresh_opencode(hosted)
            self._remove_others(claude=claude_read and not self._halted, opencode=opencode_read)
        elif self._ask_turns:
            if self._refresh_opencode(self._list_hosted()):
                self._remove_others(claude=False, opencode=True)
        self.ticks += 1
        claude = self.live if claude_read and not self._halted else None
        if claude is None and not self.opencode:
            self.held = set(self.seen)
            return []
        listed = [*(claude or ()), *(self.opencode or ())]
        private_dir(self.records_dir.parent)
        private_dir(self.records_dir)
        current: dict[str, dict] = {}
        for live in listed:
            if live.session in current:
                continue
            seen = self._observe(live, now)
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
        self.held = set(self.seen) - set(current)
        if claude is not None:
            self.listed_at = now
        return [live for live in listed if live.session in current]

    def _write_reading(self) -> None:
        """Replace the reading whole with this tick's. Nothing to write before a first
        tick time."""
        if self.tick_at is None:
            return
        doc = {"v": records.READING_VERSION, "pid": os.getpid(), "tick_at": self.tick_at,
               "listed_at": self.listed_at, "stale_after": self.stale_after}
        try:
            atomic_write(self.reading, json.dumps(doc) + "\n")
            self.say("reading", None)
        except OSError as exc:
            self.say("reading", f"cannot write the watcher's reading {self.reading}: {exc}")

    def _list_hosted(self) -> list[Live] | None:
        """turns' live sessions; None when its list raised, which is logged once until it
        answers again and asks again at the next tick."""
        try:
            hosted = list(self.hosted())
        except Exception as exc:                              # noqa: BLE001
            self._ask_turns = True
            if "turns" not in self._said:
                self.say("turns", f"turns' live sessions could not be listed ({exc}); "
                                  "the tick keeps claude agents' list and writes no "
                                  "OpenCode record")
            return None
        self._ask_turns = False
        self.say("turns", None)
        return hosted

    def _refresh_opencode(self, hosted: list[Live] | None) -> bool:
        """Take turns' OpenCode sessions from `hosted`. False when turns' list was not
        read, and the tick writes no OpenCode record."""
        if hosted is None:
            self.opencode = None
            return False
        found: dict[str, Live] = {}
        for live in hosted:
            if live.harness == OPENCODE:
                if records.record_path(live.session, self.records_dir) is None:
                    self.say("unsafe-opencode", "turns listed an OpenCode session id that "
                             f"cannot name a record file ({live.session!r}); it gets no "
                             "clock record")
                    continue
                found.setdefault(live.session, live)
        self.opencode = list(found.values())
        for gone in [s for s, seen in self.seen.items()
                     if seen.harness == OPENCODE and s not in found]:
            del self.seen[gone]
        return True

    def _refresh(self, hosted: list[Live] | None) -> bool:
        """Ask for Claude's live list. False when this tick writes no Claude record."""
        try:
            listed = parse_agents(self.agents())
        except AgentsUnreadable as exc:
            self._ask = True
            self.say("agents", f"{exc}; no clock record is written until it can be read")
            return False
        except ShapeError as exc:
            self._ask = True
            self._halted = True
            self.say("agents", f"`claude agents --json` printed {exc}, a shape the watcher "
                               "does not know; it writes no clock record until it does")
            return False
        self._ask = False
        self._halted = False
        self.say("agents", None)
        listed = listed + [live for live in hosted or () if live.harness == CLAUDE
                           and live.session not in {each.session for each in listed}]
        unique: dict[str, Live] = {}
        unsafe: list[str] = []
        for live in listed:
            if records.record_path(live.session, self.records_dir) is None:
                unsafe.append(live.session)
                continue
            unique.setdefault(live.session, live)
        self.say("unsafe", None if not unsafe else
                 "`claude agents --json` listed session ids that cannot name a record file "
                 f"({', '.join(map(repr, sorted(set(unsafe))))}); they get no clock record")
        self.live = list(unique.values())
        for gone in [s for s, seen in self.seen.items()
                     if seen.harness != OPENCODE and s not in unique]:
            del self.seen[gone]
        return True

    def _remove_others(self, *, claude: bool, opencode: bool) -> None:
        """Remove the record of every session that left the live list of its own harness,
        for each harness whose list this tick read, and stray temporary files. A record
        whose harness can't be read is Claude's, as every record an older watcher wrote
        is."""
        if not claude and not opencode:
            return
        keep = {live.session for live in [*(self.live or ()), *(self.opencode or ())]}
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
                if not (opencode if harness == OPENCODE else claude):
                    continue
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                self.say("remove", f"cannot remove {path}: {exc}")

    def _observe(self, live: Live, now: float) -> Seen:
        """Find and stat one session's transcript or database; read its clock when it
        changed."""
        seen = self.seen.get(live.session)
        if seen is not None and seen.harness != live.harness:
            seen = None
        if seen is None or seen.pid != live.pid:
            started = self.started(live.pid)
            if seen is None:
                seen = self.seen[live.session] = Seen(live.pid, harness=live.harness)
            seen.pid, seen.started = live.pid, started
        if live.harness == OPENCODE:
            return self._observe_opencode(live, seen, now)
        if seen.path is None or not seen.path.is_file():
            try:
                found = find("claude", live.session, root=self.projects_root())
                seen.path = Path(found.hits[0].source.path) if found.found else None
            except (ConfigError, OSError) as exc:
                self.say("root", f"cannot find transcripts: {exc}")
                seen.path = None
        stat = None
        if seen.path is not None:
            try:
                st = seen.path.stat()
                stat = (str(seen.path), st.st_size, st.st_mtime_ns)
            except OSError:
                stat = None
        if seen.clock is None or stat != seen.stat or seen.clock.kind == UNKNOWN:
            clock = self.read(CLAUDE, live.session, now=now)
            self._took(seen, clock, stat, now)
        return seen

    @staticmethod
    def _took(seen: Seen, clock: Clock, stat, now: float) -> None:
        seen.clock, seen.stat, seen.read_at, seen.unread_ticks = clock, stat, now, 0
        seen.last_request = now - clock.age_s if clock.age_s is not None else None

    def _observe_opencode(self, live: Live, seen: Seen, now: float) -> Seen:
        """Stat one OpenCode session's database; read its clock with the host's report
        when the database or the report changed, the last read was `unknown`, or it has
        not read for `OPENCODE_EVERY - 1` ticks."""
        stat = (live.cache_source, live.agent_model, database_stat(live.cache_source))
        if (seen.clock is None or stat != seen.stat or seen.clock.kind == UNKNOWN
                or seen.unread_ticks >= OPENCODE_EVERY - 1):
            clock = self.read(OPENCODE, live.session, now=now,
                              cache_source=live.cache_source, agent_model=live.agent_model)
            self._took(seen, clock, stat, now)
        else:
            seen.unread_ticks += 1
        return seen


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
    log.info("watching live Claude and hosted OpenCode sessions; records under %s",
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


__all__ = ["Watcher", "Live", "Seen", "ShapeError", "AgentsUnreadable", "parse_agents",
           "run_agents", "claude_binary", "install_place", "process_started", "AGENTS_ARGS",
           "sessions_dir", "sessions_stamp", "make_record", "database_stat",
           "write_record", "run", "main", "AGENTS_EVERY", "AGENTS_TIMEOUT", "OPENCODE_EVERY"]
