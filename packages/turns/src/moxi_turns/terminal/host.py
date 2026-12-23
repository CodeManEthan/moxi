"""`moxi-turns-terminal-host`: an agent tool in the person's own terminal, with a way for
another agent's message into the conversation it shows.

    moxi-turns-terminal-host --harness H --cwd DIR [--instructions-file F] -- COMMAND...

`COMMAND...` is the tool's own command line, its program first. The host opens the tool in
the terminal it was started in, under `moxi.proc.spawn(lifeline="watch")`, as the Codex
window is opened, and serves a turns endpoint for it like every other harness's, so a
caller finds the session by the host's pid and hears its turns. Its exit code is the
window's. The tool's own module (`TOOLS`) holds everything that is the tool's: its flags,
its checks, its client and its evidence. This module holds the launch, the endpoint, the
record of refs, the two calls and the end.

The host answers two questions and decides nothing:

- `put_in(text, ref, sender)`: the text goes into the session the terminal shows, by the
  tool's own way in, never by typing: `taken`, or `refused` with a code and a reason.
  With no text nothing goes in, and the answer is `can` or `refused`.
- `shown(ref)`: `shown` once the tool shows the very text back in that session,
  `refused`, `not-yet`, or `never-had-it`, after which the host refuses that ref for good.

Each ref is written down before the tool is written to, and kept for the host's whole
life: a ref that went in answers `taken` again and is never sent twice. Nothing is held
and nothing runs out: a text may wait in the tool's queue for hours.

`put_in` with no text also says how many sessions the terminal holds open (`sessions`,
one of `results.PUT_IN_SESSIONS`), from what the tool's way in has just read.

The end, in this order: the tool's client, then the window (its watchdog closed), then,
for a tool with a leader (`HAS_LEADER`), the leader the launch's socket names in its lock file, ended only when its command line
is a leader's, it started before the lock was last written, and it is still that process.
The host keeps a record of itself (its own pid and start time, and the socket's name) in
turns' runtime folder, outside every endpoint's directory, from before the window opens
until no leader is left on its socket; a host started later ends what a killed one left,
and turns' doctor lists it until then.

Exit status: the window's; 2 for a bad flag or one the tool's command line may not carry;
1 when the tool can't be started here (the reason on stderr). With a terminal, the host's
log goes to `terminal-host.log` in turns' state folder, since the terminal is the
window's; without one, to stderr.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import logging
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ..harness import Harness, Live
from ..results import PUT_IN_SESSIONS, Agents, PutIn, Shown

log = logging.getLogger("moxi.turns.terminal")

PROG = "moxi-turns-terminal-host"
#: The tools the host knows, each by its `--harness` name and the module that is its own.
TOOLS = {
    "grok": "moxi_turns.terminal.grok",
    "muse": "moxi_turns.terminal.muse",
}
#: How long `put_in` may take in all, the list and the wait for an early refusal
#: together, in seconds: well within the library's read bound (`client.READ_S`).
PUT_IN_WAIT_S = 1.5
#: Of it, the most the list may take, in seconds.
LIST_WAIT_S = 1.0
#: How long `shown` waits for a `put_in` of the same ref still at work, in seconds.
SHOWN_WAIT_S = 1.5
#: How long the client's start waits for the window's leader on the socket, in seconds,
#: before it starts anyway.
LEADER_WAIT_S = 10.0
#: How long the client's `initialize` may take, in seconds.
CLIENT_START_S = 15.0
#: The first wait before a client that died is started again, and the longest, in
#: seconds; each wait doubles the one before, back to the first once a client has lived
#: `CLIENT_STEADY_S`.
RESTART_FIRST_S = 0.25
RESTART_MOST_S = 30.0
CLIENT_STEADY_S = 60.0
#: How many times the end reads the lock again after ending a leader.
LEADER_READS = 5
#: How far a leader's start may read after its lock's last write and still be the one
#: that wrote it, in seconds: `moxi.proc`'s own tolerance for one process's start time.
START_TOLERANCE_S = 1.0
#: The folder under turns' runtime folder that holds each host's record.
RECORDS = "terminal"
LOG_FILE = "terminal-host.log"
POLL_S = 0.1


class UsageError(Exception):
    """A bad flag: the host exits 2."""


# -- places --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Start:
    """What the host gives a tool's `window_argv`: the launch's socket (a tool with a
    leader runs it there), the session id it opens with, Moxi's start text, a folder of
    the launch's own for files the tool reads (its hooks), and the window's environment
    and folder."""

    socket: str
    session_id: str
    text: str
    hooks_dir: str
    env: Mapping[str, str]
    cwd: str


def has_leader(tool) -> bool:
    """Whether the tool keeps a leader process on the launch's socket, which the host
    ends after the window and a later host ends when a killed one left it."""
    return bool(getattr(tool, "HAS_LEADER", False))


def tool_module(name: str):
    target = TOOLS.get(name)
    if target is None:
        raise UsageError(f"--harness {name!r} is not a tool the terminal host knows; "
                         f"it knows {', '.join(sorted(TOOLS))}")
    return importlib.import_module(target)


def runtime_dir(env: Mapping[str, str] | None = None) -> Path:
    from moxi.paths import Layout

    from ..doctor import MODULE

    return Layout(MODULE).runtime_dir(env)


def records_dir(env: Mapping[str, str] | None = None) -> Path:
    return runtime_dir(env) / RECORDS


def socket_for(name: str, env: Mapping[str, str] | None = None) -> str:
    """The leader's socket for the launch `name`, worked out from the name alone: the
    core's socket path (which may be a short hashed one), or a file name in turns'
    runtime folder where the core has no Unix socket paths."""
    from moxi import paths

    try:
        return paths.socket_path("turns", name, env)
    except NotImplementedError:
        return str(runtime_dir(env) / f"{name}.sock")


@dataclass(frozen=True)
class Record:
    """A host's record of itself: its own pid and start time, its tool and its launch's
    name, from which its socket is worked out again."""

    path: Path
    pid: int
    started: float
    harness: str
    name: str


def write_record(path: Path, *, harness: str, name: str) -> None:
    from moxi import files, proc

    me = proc.identity(os.getpid())
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    files.atomic_write(path, json.dumps({
        "pid": os.getpid(), "started": me.started if me else time.time(),
        "harness": harness, "name": name}) + "\n")


def read_records(env: Mapping[str, str] | None = None) -> list[Record]:
    found = []
    try:
        entries = sorted(records_dir(env).glob("*.json"))
    except OSError:
        return []
    for path in entries:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        pid, started = data.get("pid"), data.get("started")
        harness, name = data.get("harness"), data.get("name")
        if isinstance(pid, bool) or not isinstance(pid, int) \
                or isinstance(started, bool) or not isinstance(started, (int, float)) \
                or harness not in TOOLS or not isinstance(name, str) or not name:
            continue
        found.append(Record(path, pid, float(started), harness, name))
    return found


def host_alive(record: Record) -> bool:
    from moxi import proc

    return proc.alive(proc.ProcId(record.pid, record.started))


# -- the leader ----------------------------------------------------------------------------

def leader_of(tool, socket: str):
    """The leader the socket's lock file names, as a `ProcId`, when it is one: its
    command line is a leader's and it started before the lock was last written. None
    when the lock names no such process."""
    from moxi import proc

    lock = tool.lock_path(socket)
    pid = tool.read_lock(lock)
    if pid is None:
        return None
    try:
        written = os.stat(lock).st_mtime
    except OSError:
        return None
    found = proc.identity(pid)
    if found is None or not proc.alive(found):
        return None
    if not tool.is_leader(proc.cmdline(pid)):
        return None
    if found.started > written + START_TOLERANCE_S:
        return None
    return found


def end_leaders(tool, socket: str) -> int | None:
    """End the leader on `socket`, then read the lock again, at most `LEADER_READS`
    times, in case another came up. Returns the pid of a leader still left, else None.
    Never the person's other leaders: only the one this socket's lock names."""
    from moxi import proc

    for _ in range(LEADER_READS):
        found = leader_of(tool, socket)
        if found is None:
            return None
        log.info("ending the leader %s on %s", found.pid, socket)
        proc.end_tree(found)
    found = leader_of(tool, socket)
    return None if found is None else found.pid


def remove_place(tool, socket: str, record: Path | None) -> None:
    """Remove the socket, its lock and the record: only once no leader is left on it."""
    for path in (socket, tool.lock_path(socket), record):
        if path is not None:
            with contextlib.suppress(OSError):
                os.unlink(path)


@dataclass(frozen=True)
class Left:
    """A leader a gone host left on its socket."""

    record: Record
    socket: str
    leader_pid: int


def left_behind(env: Mapping[str, str] | None = None) -> list[Left]:
    """Each leader left on its socket by a host that is gone. Reads only."""
    found = []
    for record in read_records(env):
        if host_alive(record):
            continue
        tool = tool_module(record.harness)
        if not has_leader(tool):
            continue
        socket = socket_for(record.name, env)
        leader = leader_of(tool, socket)
        if leader is not None:
            found.append(Left(record, socket, leader.pid))
    return found


def end_left_behind(env: Mapping[str, str] | None = None) -> None:
    """End what each gone host left: its leader, then its socket, lock and record. A
    live host's record, and a leader that isn't the one its lock names, stay."""
    for record in read_records(env):
        if host_alive(record):
            continue
        tool = tool_module(record.harness)
        socket = socket_for(record.name, env)
        if not has_leader(tool):
            with contextlib.suppress(OSError):
                record.path.unlink()
            continue
        left = end_leaders(tool, socket)
        if left is None:
            remove_place(tool, socket, record.path)
        else:
            log.warning("the leader %s a gone host left on %s still runs", left, socket)


# -- the record of refs ----------------------------------------------------------------------

@dataclass
class Entry:
    """One ref: `working` while its `put_in` is at work, then `taken`, `refused` (with
    its code and reason) or `never` (asked by `shown` before any `put_in`)."""

    ref: str
    text: str
    sender: str | None
    state: str = "working"
    code: str | None = None
    reason: str | None = None
    session_id: str | None = None
    written: bool = False
    shown: bool = False
    at: float = field(default_factory=time.time)
    done: threading.Event = field(default_factory=threading.Event)


# -- the harness half --------------------------------------------------------------------------

class TerminalHost(Harness):
    """The endpoint's harness half for a tool in the person's terminal. It offers
    `put-in` and the environment read, and answers `put_in` and `shown`; it reads no agents and no
    input box, so the session is idle once its turn ends."""

    can = frozenset({"environ", "put-in"})
    #: What the `session` answer names as the way the host reaches the tool.
    transport = "terminal"

    def __init__(self, tool, *, cwd: str, env: Mapping[str, str], session_id: str):
        self.tool = tool
        self.name = tool.HARNESS
        self.title = tool.TITLE
        self.pid = os.getpid()
        self.cwd = cwd
        self.env = dict(env)
        self.session_id = session_id
        self.window_pid = 0
        self.way = None
        self.ending: str | None = None
        #: Why the tool's client isn't running, while a new one waits to start.
        self.client_down: str | None = None
        self._refs: dict[str, Entry] = {}
        self._lock = threading.Lock()
        self._putting = threading.Lock()
        #: The open turn the endpoint holds: its session and its id.
        self._turn: tuple[str, str | None] | None = None
        self._identified = False
        self._restart_s = RESTART_FIRST_S
        #: Called with a wait in seconds once a client is gone: the launch starts the
        #: next after it, on its one client thread.
        self.on_restart = None

    # -- the live facts -------------------------------------------------------------------

    def live(self) -> Live:
        """No agents and no input box are read: idle once the turn ends."""
        return Live(0, draft=True)

    def agents(self) -> Agents:
        return Agents((), complete=True, at=time.time())

    # -- the two calls --------------------------------------------------------------------

    def put_in(self, text: str | None, ref: str | None, sender: str | None) -> PutIn:
        deadline = time.monotonic() + PUT_IN_WAIT_S
        if text is None:
            found, sessions = self._check(deadline=time.monotonic() + LIST_WAIT_S)
            if isinstance(found, str):
                return PutIn("can", sessions=sessions)
            return PutIn("refused", found.code, found.reason, sessions=sessions)
        with self._lock:
            entry = self._refs.get(ref)
            mine = entry is None
            if mine:
                entry = Entry(ref, text, sender)
                self._refs[ref] = entry
        if not mine:
            return self._again(entry, deadline)
        log.info("put_in ref %s from %s", ref, sender or "no sender named")
        try:
            return self._put(entry, deadline)
        finally:
            entry.done.set()

    def shown(self, ref: str) -> Shown:
        with self._lock:
            entry = self._refs.get(ref)
            if entry is None:
                self._refs[ref] = Entry(ref, "", None, state="never")
                log.info("shown ref %s: never had it; the ref is refused from now on", ref)
                return Shown("never-had-it")
        if entry.state == "working":
            entry.done.wait(SHOWN_WAIT_S)
        with self._lock:
            if entry.state == "never":
                return Shown("never-had-it")
            if entry.state == "refused":
                return Shown("refused", entry.code, entry.reason)
            if entry.state == "taken" and entry.shown:
                return Shown("shown")
            return Shown("not-yet")

    def _again(self, entry: Entry, deadline: float) -> PutIn:
        """A ref already written down: `taken` once it went in, never a second write."""
        if entry.state == "working":
            entry.done.wait(max(0.0, deadline - time.monotonic()))
        with self._lock:
            if entry.state in ("refused", "never"):
                return PutIn("refused", "ref-ended",
                             "this ref was refused, or never had, before; a text sent "
                             "again needs a new ref")
            if entry.state == "taken" or entry.written:
                return PutIn("taken")
        return PutIn("refused", "turn-runs", "a text under this ref is going in now")

    def _refuse(self, entry: Entry, code: str, reason: str) -> PutIn:
        with self._lock:
            entry.state, entry.code, entry.reason = "refused", code, reason
        log.info("put_in ref %s refused (%s): %s", entry.ref, code, reason)
        return PutIn("refused", code, reason)

    def _put(self, entry: Entry, deadline: float) -> PutIn:
        if not self._putting.acquire(timeout=max(0.0, min(0.5, deadline - time.monotonic()))):
            return self._refuse(entry, "turn-runs", "another text from Moxi is going in now")
        try:
            found, _sessions = self._check(
                deadline=min(deadline, time.monotonic() + LIST_WAIT_S))
            if not isinstance(found, str):
                return self._refuse(entry, found.code, found.reason)
            with self._lock:
                entry.state, entry.session_id, entry.written = "taken", found, True
            sent = self.way.write(found, entry.ref, entry.text)
            sent.word.wait(max(0.0, deadline - time.monotonic()))
            with self._lock:
                if entry.state == "refused":
                    return PutIn("refused", entry.code, entry.reason)
            return PutIn("taken")
        finally:
            self._putting.release()

    def _check(self, *, deadline: float):
        """The session a text goes to now, or why none (the tool's `NotNow`), with how
        many sessions the terminal holds open (`PUT_IN_SESSIONS`): `unknown` unless the
        tool's way in has just read it."""
        not_now = self.tool.NotNow
        if self.ending is not None:
            return (not_now("no-answer", f"the terminal host is ending: {self.ending}"),
                    "unknown")
        way = self.way
        if way is None or not way.alive:
            return (not_now("no-answer", self.client_down
                            or f"{self.title}'s client for Moxi isn't running now"),
                    "unknown")
        found, sessions = way.check(deadline=deadline)
        if sessions not in PUT_IN_SESSIONS:
            sessions = "unknown"
        if isinstance(found, str):
            with self._lock:
                if self._turn is not None and self._turn[0] == found:
                    return (not_now("turn-runs", f"a turn runs in {self.title}'s terminal"),
                            sessions)
        return found, sessions

    # -- what the tool's way in tells ---------------------------------------------------------

    def on_shown(self, ref: str) -> None:
        with self._lock:
            entry = self._refs.get(ref)
            if entry is not None and entry.state == "taken":
                entry.shown = True
        log.info("ref %s showed in the conversation", ref)

    def on_tool_refused(self, ref: str, reason: str) -> None:
        with self._lock:
            entry = self._refs.get(ref)
            if entry is None or entry.state != "taken" or entry.shown:
                return
            entry.state, entry.code, entry.reason = "refused", "tool-refused", reason
        log.info("the tool refused ref %s: %s", ref, reason)

    def on_session(self, session_id: str, source: str) -> None:
        """The terminal shows `session_id`: the endpoint follows it."""
        if not self._identified and session_id == self.session_id:
            source = "startup"
        self._identified = True
        self.endpoint.identify(session_id, ready=source)

    def on_turn_started(self, session_id: str, turn_id: str | None) -> None:
        way = self.way
        with self._lock:
            if way is None or session_id != way.current or self._turn is not None:
                return
            self._turn = (session_id, turn_id)
        self.endpoint.turn_started(turn_id)

    def on_turn_ended(self, session_id: str, turn_id: str | None,
                      stop_reason: str | None) -> None:
        with self._lock:
            if self._turn is None or self._turn[0] != session_id:
                return
            turn_id = self._turn[1] or turn_id
            self._turn = None
        self.endpoint.turn_ended(turn_id, self.tool.outcome(stop_reason),
                                 stop_reason=stop_reason)

    def on_client_gone(self, reason: str) -> None:
        """The client died: another starts after a wait that doubles each time, so one
        that dies at once isn't started in a tight loop. None while the host ends."""
        with self._lock:
            if self.ending is not None or self.on_restart is None:
                return
            wait = self._restart_s
            self._restart_s = min(RESTART_MOST_S, self._restart_s * 2)
            self.client_down = (f"{self.title}'s client for Moxi stopped; Moxi starts "
                                f"another in {wait:g} s")
            restart = self.on_restart
        log.info("%s (%s)", self.client_down, reason)
        restart(wait)

    def client_started(self) -> None:
        with self._lock:
            self.client_down = None

    def client_lived(self) -> None:
        with self._lock:
            self._restart_s = RESTART_FIRST_S

    def close(self) -> None:
        with self._lock:
            if self.ending is None:
                self.ending = "the endpoint stopped"
        if self.way is not None:
            self.way.close()


# -- the launch ------------------------------------------------------------------------------

def one_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The one environment the window and the client both get, word for word: this
    process's, with the start mark (`MOXI_STARTED_BY`) added where it lacks one and
    `MOXI_LIFELINE_FD` taken out, made by the core's own step for a `watch` child, so
    `spawn(lifeline="watch")` changes nothing in it and `tie` passes the same."""
    from moxi import proc

    return proc._lifeline_env(env, None)  # noqa: SLF001 -- the very step spawn takes


def command_line_room(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, int]:
    """The size of `argv` as a start would pass it, and the most this system takes,
    in bytes (Windows: characters of one command line)."""
    if sys.platform == "win32":
        return len(subprocess.list2cmdline(list(argv))), 32767
    try:
        most = int(os.sysconf("SC_ARG_MAX"))
    except (ValueError, OSError, AttributeError):
        most = 131072
    if sys.platform.startswith("linux"):
        # Linux takes no one word longer than 32 pages, whatever the whole may hold.
        longest = max((len(os.fsencode(word)) + 1 for word in argv), default=0)
        if longest > 32 * 4096:
            return longest, 32 * 4096
    pointer = 8
    size = sum(len(os.fsencode(word)) + 1 + pointer for word in argv)
    size += sum(len(os.fsencode(f"{k}={v}")) + 1 + pointer for k, v in env.items())
    return size, most


class Launch:
    """One terminal launch: refused before anything starts, or started, run and
    ended."""

    def __init__(self, harness: str, words: Sequence[str], *, cwd: str,
                 instructions: str | None = None, env: Mapping[str, str] | None = None,
                 fd: int | None = None, say=None):
        self.tool = tool_module(harness)
        if not words:
            raise UsageError("name the tool's command line after --")
        self.words = list(words)
        self.cwd = os.path.abspath(cwd)
        self.instructions = instructions
        self.env = one_env(env)
        self.fd = fd
        self.say = say or (lambda line: print(line, file=sys.stderr, flush=True))
        self.name = f"{self.tool.HARNESS}-leader-{secrets.token_hex(6)}"
        self.socket = socket_for(self.name, self.env)
        self.record = records_dir(self.env) / f"{self.name}.json"
        self.session_id = str(uuid.uuid4())
        self.host: TerminalHost | None = None
        self.endpoint = None
        self.window: subprocess.Popen | None = None
        self.window_status: int | None = None
        self._terminal = None
        self._ended = threading.Event()
        self._client_lock = threading.Lock()
        self._client_born = 0.0
        #: When the next client is due, by `time.monotonic()`; None while none is.
        self._client_due: float | None = None
        self._client_wake = threading.Condition()

    def refusal(self):
        """Why the tool doesn't start: the tool's own checks, before any process but its
        version's."""
        return self.tool.refusal(self.words, self.env, self.cwd)

    def start(self) -> None:
        """Open the endpoint, write the record, open the window, start the client. A
        start text too long for this system's command line refuses (`ValueError`) before
        the window opens."""
        from ..endpoint import Endpoint

        end_left_behind(self.env)
        host = TerminalHost(self.tool, cwd=self.cwd, env=self.env,
                            session_id=self.session_id)
        self.host = host
        endpoint = Endpoint(host, env=self.env, session_id=self.session_id)
        self.endpoint = endpoint
        endpoint.prepare()
        try:
            context = endpoint.ready("startup", self.session_id, announce=False)
            start_text = "\n\n".join(part for part in (self.instructions, context)
                                     if part)
            argv = self.tool.window_argv(self.words, Start(
                socket=self.socket, session_id=self.session_id, text=start_text,
                hooks_dir=str(endpoint.dir), env=self.env, cwd=self.cwd))
            size, most = command_line_room(argv, self.env)
            if size > most:
                raise ValueError(
                    f"Moxi's start text for {self.tool.TITLE} is {len(start_text.encode())} "
                    f"bytes, and with it the command line is {size}, more than this "
                    f"system takes ({most}): shorten the instructions, or what the "
                    "session-start listeners add")
            if has_leader(self.tool):
                write_record(self.record, harness=self.tool.HARNESS, name=self.name)
            else:
                say_first = getattr(self.tool, "say_first", None)
                if say_first is not None:
                    self.say(say_first())
            host.way = self.tool.Way(host, program=self.words[0], socket=self.socket,
                                     env=self.env, cwd=self.cwd,
                                     session_id=self.session_id)
            host.on_restart = self._restart_after
            self.window = self._spawn(argv)
            host.window_pid = self.window.pid
            endpoint.open()
        except BaseException:
            self.end("the launch failed")
            raise
        threading.Thread(target=self._clients, daemon=True,
                         name="turns-terminal-client").start()

    def _spawn(self, argv: list[str]) -> subprocess.Popen:
        from moxi import proc as moxi_proc

        from ..codex_window import Terminal
        from ..procs import with_stdin

        fd = self.fd
        line = subprocess.list2cmdline(argv) if sys.platform == "win32" else None
        if fd is not None:
            self._terminal = Terminal(fd)
            self._terminal.save()
            if fd != 0:
                # The window inherits the host's stdin, which is not this terminal.
                argv = with_stdin(os.ttyname(fd), argv, self.env)
                line = None
        window = moxi_proc.spawn(argv, lifeline="watch", cwd=self.cwd, env=self.env,
                                 stdout=fd, stderr=fd, windows_command=line)
        log.info("window pid %s opened on session %s", window.pid, self.session_id)
        return window

    def _clients(self) -> None:
        """Start every client of the launch, the first and each one after a client went,
        on this one thread, which lives until the launch ends: Grok ends its client when
        the thread that started it ends, not only when the process does."""
        deadline = time.monotonic() + LEADER_WAIT_S
        while has_leader(self.tool) and time.monotonic() < deadline \
                and not self._ended.is_set() and not self.tool.leader_up(self.socket) \
                and not self.window_exited():
            time.sleep(POLL_S)
        self._start_client()
        while True:
            with self._client_wake:
                while not self._ended.is_set() and (
                        self._client_due is None or time.monotonic() < self._client_due):
                    self._client_wake.wait(None if self._client_due is None
                                           else self._client_due - time.monotonic())
                if self._ended.is_set():
                    return
                self._client_due = None
            self._start_client()

    def _restart_after(self, wait_s: float) -> None:
        """Have the client thread start the next client after `wait_s` seconds."""
        with self._client_wake:
            self._client_due = time.monotonic() + wait_s
            self._client_wake.notify_all()

    def _start_client(self) -> None:
        host = self.host
        with self._client_lock:
            if self._ended.is_set() or host.ending is not None or self.window_exited():
                return
            if host.way.alive:
                return
            if self._client_born and time.monotonic() - self._client_born > CLIENT_STEADY_S:
                host.client_lived()
            try:
                host.way.start(timeout_s=CLIENT_START_S)
            except Exception as exc:  # noqa: BLE001 -- told, and started again later
                log.info("the client did not start: %s", exc)
                host.on_client_gone(f"it did not start: {exc}")
                return
            self._client_born = time.monotonic()
            host.client_started()

    # -- the window -----------------------------------------------------------------------

    def window_exited(self) -> bool:
        window = self.window
        if window is None:
            return True
        if self.window_status is not None:
            return True
        if os.name == "nt":
            code = window.poll()
            if code is None:
                return False
            self.window_status = code
            return True
        try:
            pid, status = os.waitpid(window.pid, os.WNOHANG | os.WUNTRACED)
        except ChildProcessError:
            self.window_status = window.returncode if window.returncode is not None else 0
            return True
        if pid == 0:
            return False
        if os.WIFSTOPPED(status):
            with contextlib.suppress(OSError):
                os.kill(window.pid, signal.SIGCONT)
            return False
        self.window_status = os.waitstatus_to_exitcode(status)
        window.returncode = self.window_status
        return True

    def wait(self, timeout_s: float | None = None) -> bool:
        """Wait for the window to end; True once it has."""
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        while not self.window_exited():
            if deadline is not None and time.monotonic() >= deadline:
                return False
            time.sleep(POLL_S)
        return True

    def exit_code(self) -> int:
        code = self.window_status
        if code is None:
            return 1
        return code if code >= 0 else 128 - code

    def _end_window(self) -> None:
        from moxi import proc as moxi_proc

        from ..procs import TERM_GRACE

        window = self.window
        if window is None:
            return
        if not self.window_exited():
            sigs = (signal.SIGTERM,) if os.name == "nt" else (signal.SIGTERM, signal.SIGCONT)
            for sig in sigs:
                with contextlib.suppress(OSError):
                    os.kill(window.pid, sig)
            deadline = time.monotonic() + TERM_GRACE
            while not self.window_exited() and time.monotonic() < deadline:
                time.sleep(0.02)
        lifeline = getattr(window, "lifeline", None)
        if lifeline is not None:
            with contextlib.suppress(OSError):
                lifeline.close()
        deadline = time.monotonic() + TERM_GRACE + moxi_proc.KILL_GRACE
        while not self.window_exited() and time.monotonic() < deadline:
            time.sleep(0.02)
        if self._terminal is not None:
            self._terminal.take_back()

    # -- the end --------------------------------------------------------------------------

    def end(self, reason: str) -> None:
        """End the client, then the window and its watchdog, then this socket's leader;
        then the record, socket and lock once no leader is left; then the endpoint."""
        if self._ended.is_set():
            return
        self._ended.set()
        host = self.host
        if host is not None:
            with host._lock:  # noqa: SLF001 -- the launch owns its host
                host.ending = reason
            with self._client_wake:
                self._client_wake.notify_all()
            with self._client_lock:
                if host.way is not None:
                    host.way.close()
        self._end_window()
        if not has_leader(self.tool):
            with contextlib.suppress(OSError):
                self.record.unlink()
        elif self.window is not None or self.record.exists():
            left = end_leaders(self.tool, self.socket)
            if left is None:
                remove_place(self.tool, self.socket, self.record)
            else:
                log.warning("the leader %s on %s could not be ended; turns' doctor lists it",
                            left, self.socket)
        if self.endpoint is not None:
            self.endpoint.stop(reason)


def launch(harness: str, words: Sequence[str], *, cwd: str, instructions: str | None = None,
           env: Mapping[str, str] | None = None, fd: int | None = None) -> Launch:
    """Check, then start one terminal launch and return it running. Raises `Refused`
    with the tool's reason when it doesn't start."""
    started = Launch(harness, words, cwd=cwd, instructions=instructions, env=env, fd=fd)
    found = started.refusal()
    if found is not None:
        raise Refused(found.message, flags=found.flags)
    started.start()
    return started


class Refused(Exception):
    """The tool doesn't start here; `flags` says it rests on the command line alone."""

    def __init__(self, message: str, *, flags: bool = False):
        super().__init__(message)
        self.flags = flags


# -- the process ---------------------------------------------------------------------------

def parse(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=PROG)
    parser.add_argument("--harness", required=True)
    parser.add_argument("--cwd", required=True)
    parser.add_argument("--instructions-file")
    parser.add_argument("words", nargs=argparse.REMAINDER)
    args = parser.parse_args(list(argv))
    words = list(args.words)
    if words[:1] == ["--"]:
        words = words[1:]
    if not words:
        parser.error("name the tool's command line after --")
    args.words = words
    return args


def _log_to(*, terminal: bool) -> None:
    fmt = f"{PROG}[%(process)d] %(asctime)s %(levelname)s %(name)s %(message)s"
    if not terminal:
        logging.basicConfig(stream=sys.stderr, level=logging.INFO, format=fmt)
        return
    from moxi.paths import Layout

    from ..doctor import MODULE

    try:
        state_dir = Layout(MODULE).state_dir()
        state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        logging.basicConfig(filename=str(state_dir / LOG_FILE), level=logging.INFO,
                            format=fmt)
    except OSError:
        # No log is better than one written over the window.
        logging.basicConfig(handlers=[logging.NullHandler()], level=logging.INFO)


def main(argv: list[str] | None = None) -> int:
    """`moxi-turns-terminal-host`. See the module's docstring."""
    from moxi import exit as moxi_exit
    from moxi import proc as moxi_proc

    from ..codex_window import JOB_CONTROL_SIGNALS, terminal_fd
    from ..host_life import _Life, _Stopped

    try:
        args = parse(sys.argv[1:] if argv is None else argv)
        instructions = None
        if args.instructions_file:
            instructions = Path(args.instructions_file).read_text(encoding="utf-8")
        started = Launch(args.harness, args.words, cwd=args.cwd, instructions=instructions)
    except UsageError as exc:
        print(f"{PROG}: {exc}", file=sys.stderr, flush=True)
        return moxi_exit.USAGE
    except OSError as exc:
        print(f"{PROG}: {exc}", file=sys.stderr, flush=True)
        return moxi_exit.ERROR
    found = started.refusal()
    if found is not None:
        print(f"{PROG}: {found.message}", file=sys.stderr, flush=True)
        return moxi_exit.USAGE if found.flags else moxi_exit.ERROR
    fd = terminal_fd()
    started.fd = fd
    _log_to(terminal=fd is not None)
    life = _Life()
    try:
        life.install()
        for sig in JOB_CONTROL_SIGNALS:
            # The window inherits what the host ignores: give it the defaults.
            signal.signal(sig, signal.SIG_DFL)
        if moxi_proc.lifeline_kind() is not None:
            moxi_proc.lifeline(on_close=life.on_lifeline)
        started.start()
        started.wait()
    except _Stopped:
        life.disarm()
        started.end(f"the terminal host was stopped ({life.reason})")
        return started.exit_code()
    except Exception as exc:  # noqa: BLE001 -- the launch failed; say why and exit 1
        life.disarm()
        started.end(f"the terminal host failed: {exc}")
        print(f"{PROG}: {exc}", file=sys.stderr, flush=True)
        return moxi_exit.ERROR
    life.disarm()
    started.end("the window closed")
    return started.exit_code()


__all__ = [
    "Entry", "LEADER_READS", "Launch", "Left", "PROG", "PUT_IN_WAIT_S", "Record",
    "Refused", "Start", "TOOLS", "TerminalHost", "UsageError", "end_leaders",
    "end_left_behind", "has_leader", "launch", "leader_of", "left_behind", "main",
    "one_env", "read_records", "records_dir", "socket_for",
]


if __name__ == "__main__":
    sys.exit(main())
