"""Grok in the terminal host: its flags, its checks, its leader and its client.

The host opens `grok` in leader mode on a socket of this launch's own: the window is a
client of a leader process, which holds the sessions, and a second client,
`grok agent --leader --leader-socket SOCK stdio`, speaks the Agent Client Protocol over its
stdin and stdout to the same leader. Through that client the host puts a text into the
session the window shows, with `session/prompt`, and reads the evidence that it showed:
the text coming back as a `user_message_chunk` in that session, live or in the replay a
`session/load` gives.

The client loads only a session the leader holds (`resident` in `_x.ai/sessions/list`):
a session of another Grok window of the person's is never loaded, prompted or resumed.
It answers no request of Grok's, of any kind: an approval question stays the person's.
"""

from __future__ import annotations

import contextlib
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field

from ..acp.grok import (_config, _merge, _sandbox_active, _table, managed_files, own_config,
                        requirements_files)
from ..acp.wire import AcpError, Connection, ProtocolError, Reply

log = logging.getLogger("moxi.turns.terminal.grok")

#: The harness's name, and the `--harness` that picks it.
HARNESS = "grok"
#: The harness's name in words people read.
TITLE = "Grok"
#: Grok's window is a client of a leader process on the launch's socket, which the host
#: ends after the window.
HAS_LEADER = True
#: The oldest Grok whose terminal takes agents' messages.
MIN_VERSION = (1, 0, 92)
#: The systems, by `sys.platform`, a named Grok session in its own terminal was tried on.
SEEN_ON = ("linux",)
#: What a system is called in a refusal.
SYSTEM_NAMES = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}
#: How long `grok --version` may take, in seconds.
VERSION_WAIT_S = 10.0

#: The flags the host sets itself, each with the flag that takes a value.
HOST_FLAGS = ("--leader", "--leader-socket", "-s", "--session-id", "--rules")
#: The flags that fight the host's, or open no conversation in a window.
FIGHTING_FLAGS = ("--no-leader", "-r", "--resume", "-c", "--continue", "--fork",
                  "--fork-session", "-p", "--single", "--prompt-file", "--prompt-json")
#: Grok's subcommands: as the first word they run something other than a window.
SUBCOMMANDS = (
    "agent",
    "clone",
    "completions",
    "dashboard",
    "doctor",
    "du",
    "export",
    "help",
    "inspect",
    "leader",
    "login",
    "logout",
    "mcp",
    "memory",
    "models",
    "plugin",
    "sessions",
    "setup",
    "trace",
    "update",
    "usage",
    "version",
    "worker",
    "worktree",
    "wrap",
)

#: ACP's error code for invalid params: Grok's word for a prompt it refused before it ran.
INVALID_PARAMS = -32602
#: The session states in which a turn runs or waits on the person.
BUSY_ACTIVITY = ("working", "needs_input")

REFUSE_OLD = ("Grok {version} can't take agents' messages in its terminal: 1.0.92 or newer "
              "is needed. Update Grok. "
              "To use Grok without agents' messages, run `grok` by itself.")
REFUSE_NO_VERSION = ("Grok's version can't be read ({why}), so Moxi can't tell whether its "
                     "terminal takes agents' messages: 1.0.92 or newer is needed. Update "
                     "Grok. To use Grok without agents' messages, run `grok` by itself.")
REFUSE_SANDBOX = ("Grok takes no messages in its terminal with a sandbox profile on. Leave "
                  "sandbox_profile out. To use Grok without agents' messages, run `grok` by itself.")
REFUSE_SYSTEM = ("A named Grok session in its own terminal hasn't been tried on {system}, "
                 "so Moxi doesn't start one there. "
                 "To use Grok without agents' messages, run `grok` by itself.")
REFUSE_HOST_FLAG = "{flag} is set by Moxi's terminal host itself; leave it out."
REFUSE_FIGHTING_FLAG = ("{flag} doesn't go with a Grok terminal that takes agents' "
                        "messages; leave it out.")
REFUSE_SUBCOMMAND = ("`grok {word}` opens no conversation in a window; name Grok's window "
                     "command alone.")


@dataclass(frozen=True)
class Refusal:
    """Why the host doesn't start. `flags` says it rests on the command line alone."""

    message: str
    flags: bool = False


@dataclass(frozen=True)
class NotNow:
    """Why a text can't go in now: one of `results.PUT_IN_CODES`, and the reason in plain
    words."""

    code: str
    reason: str


# -- before anything starts --------------------------------------------------------------

def _flag_name(word: str) -> str:
    """The flag a word names, in each spelling of a value: `--flag=value`, and a short
    flag's `-f=value` and `-fvalue`. A word with a space is a text, not a flag."""
    if word.startswith("--"):
        return word.split("=", 1)[0]
    if len(word) > 2 and word[0] == "-" and word[1].isalpha() and not any(
            char.isspace() for char in word):
        return word[:2]
    return word


def flag_refusal(words: Sequence[str]) -> Refusal | None:
    """A refusal for the first flag of `words` (Grok's own command line, its program
    first) that the host sets itself or that fights it, in either spelling of a value, or
    for a subcommand as the first word."""
    args = list(words[1:])
    if args and args[0] in SUBCOMMANDS:
        return Refusal(REFUSE_SUBCOMMAND.format(word=args[0]), flags=True)
    for word in args:
        if word == "--":
            break
        name = _flag_name(word)
        if name in HOST_FLAGS:
            return Refusal(REFUSE_HOST_FLAG.format(flag=name), flags=True)
        if name in FIGHTING_FLAGS:
            return Refusal(REFUSE_FIGHTING_FLAG.format(flag=name), flags=True)
    return None


def _config_layers(env: Mapping[str, str]) -> list[tuple[object, Mapping]]:
    """The config files Grok reads, lowest precedence first, each that reads as a table."""
    layers = []
    for path in (*managed_files(env), own_config(env), *requirements_files(env)):
        data = _config(path)
        if data:
            layers.append((path, data))
    return layers


def _resolved(env: Mapping[str, str]) -> dict:
    resolved: dict = {}
    for _path, data in _config_layers(env):
        resolved = _merge(resolved, data)
    return resolved


def sandbox_on(words: Sequence[str], env: Mapping[str, str]) -> bool:
    """Whether a sandbox profile is on: `--sandbox` in the words, `GROK_SANDBOX` set to
    one, or a config file Grok reads naming one."""
    for word in words[1:]:
        if word == "--":
            break
        if _flag_name(word) == "--sandbox":
            return True
    return _sandbox_active(_resolved(env), env)


def shared_service(env: Mapping[str, str]) -> str | None:
    """Why Grok's shared background service may run beside the leader: the config file
    that turns `features.shared_daemon` on. None where none does."""
    found = None
    for path, data in _config_layers(env):
        if "shared_daemon" in _table(data, "features"):
            value = _table(data, "features")["shared_daemon"]
            on = value is True or (isinstance(value, str)
                                   and value.strip().casefold() in ("1", "true", "on", "yes"))
            found = path if on else None
    if found is None:
        return None
    return (f"{found} turns Grok's shared background service on (features.shared_daemon), "
            "so Moxi can't be certain which session a text would go to")


def version_of(text: str) -> tuple[int, int, int] | None:
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return None if match is None else tuple(int(part) for part in match.groups())


def version_refusal(program: str, env: Mapping[str, str], cwd: str) -> Refusal | None:
    """Run `grok --version`: a refusal when it can't be read or is older than
    `MIN_VERSION`."""
    from moxi import proc

    try:
        done = proc.run([program, "--version"], timeout_s=VERSION_WAIT_S, env=env, cwd=cwd)
    except (OSError, subprocess.SubprocessError) as exc:
        return Refusal(REFUSE_NO_VERSION.format(why=f"`grok --version` didn't run: {exc}"))
    out = (done.stdout or "") if isinstance(done.stdout, str) else \
        (done.stdout or b"").decode("utf-8", "replace")
    version = version_of(out) if done.returncode == 0 else None
    if version is None:
        said = " ".join(out.split())[:200] or "nothing"
        return Refusal(REFUSE_NO_VERSION.format(
            why=f"`grok --version` ended {done.returncode} and said {said}"))
    if version < MIN_VERSION:
        return Refusal(REFUSE_OLD.format(version=".".join(map(str, version))))
    return None


def refusal(words: Sequence[str], env: Mapping[str, str], cwd: str) -> Refusal | None:
    """Why the host doesn't start Grok for `words` (its program first): an untried
    system, a flag the host sets or that fights it, a sandbox profile, or a Grok too old
    or whose version can't be read. Only the last starts a process, `grok --version`."""
    if sys.platform not in SEEN_ON:
        return Refusal(REFUSE_SYSTEM.format(system=SYSTEM_NAMES.get(sys.platform,
                                                                    sys.platform)))
    found = flag_refusal(words)
    if found is not None:
        return found
    if sandbox_on(words, env):
        return Refusal(REFUSE_SANDBOX)
    return version_refusal(words[0], env, cwd)


# -- the launch and the leader -------------------------------------------------------------

def window_argv(words: Sequence[str], start) -> list[str]:
    """The window's command line: Grok's own words with the host's flags right after the
    program, so a first prompt keeps its place. `start` is the host's `Start`."""
    return [words[0], "--leader", "--leader-socket", start.socket, "-s", start.session_id,
            "--rules", start.text, *words[1:]]


def client_argv(program: str, socket: str) -> list[str]:
    """The ACP client of the leader on `socket`."""
    return [program, "agent", "--leader", "--leader-socket", socket, "stdio"]


def lock_path(socket: str) -> str:
    """The leader's lock file: the socket's path without `.sock`, plus `.lock`. It holds
    the leader's pid as text, and `0` or nothing after a clean end."""
    stem = socket[:-len(".sock")] if socket.endswith(".sock") else socket
    return stem + ".lock"


def is_leader(cmdline: Sequence[str] | None) -> bool:
    """Whether a command line is a Grok leader's: it holds the words `agent leader`."""
    words = list(cmdline or ())
    return any(words[i:i + 2] == ["agent", "leader"] for i in range(len(words)))


def is_leader_client(cmdline: Sequence[str] | None) -> bool:
    """Whether a command line is a Grok window's or client's of some leader."""
    words = list(cmdline or ())
    return not is_leader(words) and any(
        _flag_name(word) in ("--leader", "--leader-socket") for word in words)


def leader_up(socket: str) -> bool:
    """Whether a leader is up on `socket`: its socket is there."""
    return os.path.exists(socket)


# -- the client ----------------------------------------------------------------------------

@dataclass
class Sent:
    """A text the client wrote, with what it needs to tell its copy from an older one."""

    ref: str
    text: str
    session_id: str
    order: int
    #: The highest `promptIndex` of the session before the write (-1: none), or None
    #: when the session gave none.
    index_before: int | None
    #: The copies of the very text in the session before the write.
    copies_before: int
    #: Grok showed a sign that it took the text: listed in its queue, or running.
    sign: bool = False
    shown: bool = False
    refused: bool = False
    future: Future | None = None
    #: Set once the prompt's answer (or error) has been read in order, or a sign came.
    word: threading.Event = field(default_factory=threading.Event)


@dataclass
class _Client:
    process: subprocess.Popen
    conn: Connection
    generation: int
    started_at: float


class Way:
    """Grok's way in: one client process at a time, its sessions, and the evidence.

    `side` is the host's side, which owns the record of refs; this object calls it:
    `on_shown(ref)`, `on_tool_refused(ref, reason)`, `on_session(session_id, source)`,
    `on_turn_started(session_id, turn_id)`, `on_turn_ended(session_id, turn_id,
    stop_reason)` and `on_client_gone(reason)`; and it reads `side.window_pid`."""

    def __init__(self, side, *, program: str, socket: str, env: Mapping[str, str],
                 cwd: str, session_id: str):
        self.side = side
        self.program = program
        self.socket = socket
        self.env = dict(env)
        self.cwd = cwd
        self.own = session_id
        self._lock = threading.RLock()
        self._client: _Client | None = None
        self._generations = 0
        self._events: queue.SimpleQueue = queue.SimpleQueue()
        self._closed = False
        #: The session the terminal shows, where a text goes; None before the first.
        self.current: str | None = None
        #: Why it isn't certain which session the terminal shows; None when it is.
        self.ambiguous: str | None = None
        self._resident: set[str] | None = None
        self._activity: dict[str, str] = {}
        #: Sessions a `_x.ai/sessions/changed` named busy since the last list.
        self._busy_seen: set[str] = set()
        #: Sessions whose turn start or end this client heard since the last list.
        self._heard: set[str] = set()
        #: A count of the turn starts seen, and for each session with a turn whose end
        #: wasn't heard yet, the count at its start: a list asked after that start which
        #: shows the session idle, or no more, ends the turn. Kept when a client goes.
        self._starts = 0
        self._open_turns: dict[str, int] = {}
        self._cwds: dict[str, str] = {}
        self._open_sessions: set[str] = set()
        self._loading: set[str] = set()
        self._queued: dict[str, list[str]] = {}
        self._running: dict[str, tuple[str, str | None]] = {}
        self._max_index: dict[str, int] = {}
        self._copies: dict[tuple[str, str], int] = {}
        self._parts: dict[tuple[str, int], str] = {}
        self._claimed: set[tuple[str, int]] = set()
        self._sent: dict[str, Sent] = {}
        self._order = 0
        self._worker = threading.Thread(target=self._work, daemon=True,
                                        name="turns-terminal-grok")
        self._worker.start()

    # -- the client's life ----------------------------------------------------------------

    @property
    def alive(self) -> bool:
        client = self._client
        return client is not None and client.conn.reason is None

    def pids(self) -> set[int]:
        client = self._client
        return set() if client is None else {client.process.pid}

    def start(self, *, timeout_s: float) -> None:
        """Start a client with the window's environment word for word, `initialize` it,
        then list the sessions and load the shown one and each with a text still open,
        while the leader holds them. Raises `ProtocolError` or `OSError`."""
        from moxi import proc

        process = proc.tie(client_argv(self.program, self.socket), stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           cwd=self.cwd, env=self.env)
        with self._lock:
            self._generations += 1
            generation = self._generations
            conn = Connection(process.stdout, process.stdin,
                              handler=self._handler(generation))
            client = _Client(process, conn, generation, time.monotonic())
            self._client = client
            self._open_sessions = set()
            self._loading = set()
            self._running = {}
            self._queued = {}
        threading.Thread(target=self._watch, args=(client,), daemon=True,
                         name="turns-terminal-grok-client").start()
        try:
            # No client abilities and no hooks: Grok asks this client nothing it answers.
            conn.call("initialize", {"protocolVersion": 1, "clientCapabilities": {}},
                      timeout_s=timeout_s)
        except Exception:
            with self._lock:
                if self._client is client:
                    self._client = None
            self._end_client(client)
            raise
        self._events.put(("refresh", generation, None))

    def close(self) -> None:
        """End the client: its process, then its connection."""
        with self._lock:
            self._closed = True
            client, self._client = self._client, None
        if client is not None:
            self._end_client(client)
        self._events.put(("stop", 0, None))

    def _end_client(self, client: _Client) -> None:
        from moxi.proc import KILL_GRACE

        # The process first, so the connection's reader meets the end of its output
        # rather than a stream closed under it; then the connection.
        with contextlib.suppress(OSError, ValueError):
            client.process.stdin.close()
        with contextlib.suppress(OSError):
            client.process.terminate()
        try:
            client.process.wait(timeout=KILL_GRACE)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                client.process.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                client.process.wait(timeout=KILL_GRACE)
        client.conn.join(KILL_GRACE)
        client.conn.close()
        lifeline = getattr(client.process, "lifeline", None)
        if lifeline is not None:
            with contextlib.suppress(OSError):
                lifeline.close()

    def _watch(self, client: _Client) -> None:
        client.conn.join()
        reason = client.conn.reason
        with self._lock:
            current = self._client is client and not self._closed
            if current:
                self._client = None
        if current:
            self._end_client(client)
            self._events.put(("gone", client.generation, str(reason or "it ended")))

    def _handler(self, generation: int) -> Callable[[str, object], object]:
        """Every frame of Grok's goes to the host's own thread, in order. A request gets
        an unsent `Reply`, so the connection answers nothing, whatever it is, also when
        this code fails."""
        def incoming(method: str, params: object) -> object:
            try:
                self._events.put(("note", generation, (method, params)))
            except BaseException:  # noqa: BLE001 -- never an answer, whatever happens
                pass
            return Reply()

        return incoming

    # -- asked by the host -----------------------------------------------------------------

    def check(self, *, deadline: float) -> tuple[str | NotNow, str]:
        """The session a text goes to now, or why none, with how many sessions the
        leader holds open (`results.PUT_IN_SESSIONS`): the list is asked first. The count
        is `unknown` unless a list was read and the leader on the socket is this
        launch's own; with one, a refusal of the session counts as a `can` does.

        A text can go in only once the host's own thread has read every frame of Grok's
        that came before the list's answer, so that `write` counts the copies already in
        the session: a mark goes into the thread's queue after the list, and a check
        whose mark isn't read by `deadline` is refused `no-answer`."""
        why = shared_service(self.env)
        if why is not None:
            return NotNow("which-session", why), "unknown"
        if not self.alive:
            return NotNow("no-answer", "Grok's client for Moxi isn't running now"), "unknown"
        listed = self._list(deadline=deadline)
        if isinstance(listed, NotNow):
            return listed, "unknown"
        read = threading.Event()
        self._events.put(("mark", 0, read))
        caught_up = read.wait(max(0.0, deadline - time.monotonic()))
        with self._lock:
            found = self._target_locked() if caught_up else NotNow(
                "no-answer", "Moxi is still reading what Grok sent")
            resident = len(self._resident or ())
        foreign = self._foreign_leader()
        if foreign is not None:
            return NotNow("which-session", foreign), "unknown"
        sessions = "unknown" if resident == 0 else "one" if resident == 1 else "several"
        return found, sessions

    def _target_locked(self) -> str | NotNow:
        if self.ambiguous is not None:
            return NotNow("which-session", self.ambiguous)
        target = self.current
        if target is None or self._resident is None or target not in self._resident:
            return NotNow("no-session", "Grok's terminal shows no session Moxi can put "
                          "a text into yet: its sign-in, trust or start screen may be up")
        if target not in self._open_sessions:
            return NotNow("no-session", "Moxi is still opening the session Grok's "
                          "terminal shows")
        if self._activity.get(target) in BUSY_ACTIVITY:
            return NotNow("turn-runs", "a turn runs in Grok's terminal")
        if target in self._running:
            return NotNow("turn-runs", "a turn runs in Grok's terminal")
        for sent in self._sent.values():
            if sent.session_id != target or sent.shown or sent.refused:
                continue
            if sent.text in self._queued.get(target, ()) or (
                    sent.future is not None and not sent.future.done()):
                return NotNow("turn-runs", "an earlier text from Moxi still waits in "
                              "Grok's queue")
        return target

    def write(self, target: str, ref: str, text: str) -> Sent:
        """Write `text` to `target` with `session/prompt`. The ref was written down
        before; a write that fails leaves it taken, its answer `not yet`."""
        with self._lock:
            self._order += 1
            index = self._max_index.get(target)
            sent = Sent(ref, text, target, self._order,
                        index if index is not None else (-1 if self._indexed(target)
                                                         else None),
                        self._copies.get((target, text), 0))
            self._sent[ref] = sent
            client = self._client
        if client is None:
            sent.word.set()
            return sent
        try:
            future = client.conn.request("session/prompt", {
                "sessionId": target, "prompt": [{"type": "text", "text": text}]})
        except (ProtocolError, OSError) as exc:
            log.info("the prompt for ref %s was not written whole: %s", ref, exc)
            sent.word.set()
            return sent
        sent.future = future
        future.add_done_callback(
            lambda done, ref=ref: self._events.put(("answer", client.generation,
                                                    (ref, done))))
        return sent

    def _indexed(self, session_id: str) -> bool:
        """Whether the session's conversation was read whole (its load answered)."""
        return session_id in self._open_sessions

    def sent(self, ref: str) -> Sent | None:
        with self._lock:
            return self._sent.get(ref)

    # -- the list and the sessions -----------------------------------------------------------

    def _list(self, *, deadline: float) -> NotNow | None:
        client = self._client
        if client is None:
            return NotNow("no-answer", "Grok's client for Moxi isn't running now")
        with self._lock:
            asked = self._starts
        try:
            answer = client.conn.request("_x.ai/sessions/list", {}).result(
                timeout=max(0.0, deadline - time.monotonic()))
        except AcpError as exc:
            return NotNow("no-answer", f"Grok's session list can't be read: {exc.message}")
        except Exception as exc:  # noqa: BLE001 -- a timeout, a closed client: no answer
            return NotNow("no-answer", "Grok's session list didn't come in time"
                          if not str(exc) else f"Grok's session list can't be read: {exc}")
        return self._take_list(answer, asked)

    def _take_list(self, answer: object, asked: int) -> NotNow | None:
        """Take a list asked once `asked` turn starts had been seen: a turn that started
        after it was asked is never ended by it."""
        inner = answer.get("result") if isinstance(answer, Mapping) else None
        sessions = inner.get("sessions") if isinstance(inner, Mapping) else None
        if not isinstance(sessions, list):
            return NotNow("no-answer", "Grok's session list can't be read")
        resident, activity, cwds = set(), {}, {}
        for item in sessions:
            sid = item.get("sessionId") if isinstance(item, Mapping) else None
            if not isinstance(sid, str) or not sid:
                return NotNow("no-answer", "Grok's session list can't be read")
            if not isinstance(item.get("resident"), bool):
                return NotNow("which-session", "Grok's session list doesn't say which "
                              "sessions its terminal holds")
            if item["resident"]:
                resident.add(sid)
            if isinstance(item.get("activity"), str):
                activity[sid] = item["activity"]
            if isinstance(item.get("cwd"), str):
                cwds[sid] = item["cwd"]
        follow: list[tuple[str, str]] = []
        with self._lock:
            before = self._resident if self._resident is not None else set()
            before_activity = self._activity
            busy_seen, self._busy_seen = self._busy_seen, set()
            heard, self._heard = self._heard, set()
            self._resident, self._activity = resident, activity
            self._cwds.update(cwds)
            new = resident - before - self._open_sessions - self._loading
            others = new - {self.own}
            if len(others) > 1:
                self.ambiguous = ("two new sessions opened in Grok's terminal at once ("
                                  + ", ".join(sorted(others)) + "), so it isn't certain "
                                  "which one it shows")
            elif len(others) == 1:
                follow.append((others.pop(), "clear"))
            elif self.own in new and self.current is None:
                follow.append((self.own, "startup"))
            if not follow:
                # A turn that began in another resident session: the list says it
                # works now and didn't before, or a `_x.ai/sessions/changed` said so, since a
                # short turn may be over by the time the list answers.
                started = [sid for sid in sorted(resident)
                           if sid != self.current and not self._ours_in(sid)
                           and (sid in busy_seen
                                or (activity.get(sid) in BUSY_ACTIVITY
                                    and before_activity.get(sid) not in BUSY_ACTIVITY))]
                if len(started) == 1:
                    follow.append((started[0], "resume"))
            for sid, source in follow:
                self._follow_locked(sid, source)
            # A turn in a session followed now, the first one typed after /clear among
            # them: it began before this client loaded the session, so its start was
            # never heard. So did one in the shown session while this client's load of it
            # is still unanswered (a list asked before /clear and answered after it
            # showed the session idle, and it was followed then): Grok tells a client
            # nothing of a session it hasn't loaded. One the list already shows over ends
            # below, at once.
            unheard = [sid for sid, _source in follow]
            current = self.current
            if (current is not None and current not in unheard
                    and current not in self._open_sessions
                    and current not in self._open_turns and current not in heard):
                unheard.append(current)
            told = []
            for sid in unheard:
                if activity.get(sid) not in BUSY_ACTIVITY and sid not in busy_seen:
                    continue
                if sid not in self._open_turns:
                    if activity.get(sid) in BUSY_ACTIVITY:
                        self._turn_seen_locked(sid)
                    else:
                        self._open_turns[sid] = asked
                told.append((sid, self._running.get(sid, (None,))[0]))
            # A turn whose end wasn't heard (its client or its leader went in it): the
            # list shows the session idle, or no more.
            ended = [(sid, self._running.get(sid, (None,))[0])
                     for sid, start in sorted(self._open_turns.items())
                     if start <= asked and activity.get(sid) not in BUSY_ACTIVITY]
            for sid, _turn_id in ended:
                del self._open_turns[sid]
                self._running.pop(sid, None)
                self._queued.pop(sid, None)
            loads = self._to_load_locked()
        for sid, source in follow:
            self.side.on_session(sid, source)
        for sid, turn_id in told:
            self.side.on_turn_started(sid, turn_id)
        for sid, turn_id in ended:
            log.info("the turn in session %s ended unheard: the list shows it %s", sid,
                     activity.get(sid) or "gone")
            self.side.on_turn_ended(sid, turn_id, None)
        for sid in loads:
            self._load(sid)
        return None

    def _turn_seen_locked(self, session_id: str) -> None:
        self._starts += 1
        self._open_turns[session_id] = self._starts

    def _ours_in(self, session_id: str) -> bool:
        return any(sent.session_id == session_id and not sent.shown and not sent.refused
                   and (sent.future is None or not sent.future.done())
                   for sent in self._sent.values())

    def _follow_locked(self, session_id: str, source: str) -> None:
        if session_id != self.current:
            log.info("the terminal shows session %s (%s)", session_id, source)
        self.current = session_id
        self.ambiguous = None

    def _to_load_locked(self) -> list[str]:
        """The shown session and each with a text still open, while the leader holds
        them, that this client hasn't loaded."""
        want = []
        if self.current is not None:
            want.append(self.current)
        for sent in sorted(self._sent.values(), key=lambda s: s.order):
            if not sent.shown and not sent.refused and sent.session_id not in want:
                want.append(sent.session_id)
        resident = self._resident or set()
        return [sid for sid in want if sid in resident
                and sid not in self._open_sessions and sid not in self._loading]

    def _load(self, session_id: str) -> None:
        with self._lock:
            client = self._client
            if (client is None or session_id in self._open_sessions
                    or session_id in self._loading
                    or session_id not in (self._resident or set())):
                return
            self._loading.add(session_id)
            for key in [key for key in self._copies if key[0] == session_id]:
                del self._copies[key]
            for key in [key for key in self._parts if key[0] == session_id]:
                del self._parts[key]
            cwd = self._cwds.get(session_id, self.cwd)
        try:
            future = client.conn.request("session/load", {
                "sessionId": session_id, "cwd": cwd, "mcpServers": []})
        except (ProtocolError, OSError):
            with self._lock:
                self._loading.discard(session_id)
            return
        future.add_done_callback(lambda done: self._events.put(
            ("loaded", client.generation, (session_id, done))))

    def _foreign_leader(self) -> str | None:
        """Why the leader on the socket isn't this launch's own: its parents lead to a
        Grok window or client that isn't this host's. None when they lead to this host's,
        to none, or the lock names no leader."""
        from moxi import proc

        pid = read_lock(lock_path(self.socket))
        if not pid:
            return None
        ours = self.pids() | {self.side.window_pid}
        foreign = None
        seen: set[int] = set()
        current: int | None = proc.parent(pid)
        while current and current > 0 and current not in seen and len(seen) < 256:
            seen.add(current)
            if current in ours:
                return None
            if foreign is None and is_leader_client(proc.cmdline(current)):
                foreign = current
            current = proc.parent(current)
        if foreign is None:
            return None
        return (f"the Grok leader on this launch's socket (pid {pid}) belongs to another "
                f"Grok window or client (pid {foreign})")

    # -- the host's own thread ---------------------------------------------------------------

    def _work(self) -> None:
        while True:
            kind, generation, item = self._events.get()
            if kind == "stop":
                return
            try:
                self._step(kind, generation, item)
            except Exception:  # noqa: BLE001 -- one bad frame stops nothing
                log.exception("Grok's %s could not be read", kind)

    def _step(self, kind: str, generation: int, item) -> None:
        if kind == "note":
            method, params = item
            self._note(method, params if isinstance(params, Mapping) else {})
        elif kind == "answer":
            self._answered(*item)
        elif kind == "loaded":
            session_id, done = item
            with self._lock:
                self._loading.discard(session_id)
                if self._client is not None and self._client.generation == generation \
                        and done.exception() is None:
                    self._open_sessions.add(session_id)
            if done.exception() is not None:
                log.info("loading session %s failed: %s", session_id, done.exception())
        elif kind == "refresh":
            self._list(deadline=time.monotonic() + 5.0)
        elif kind == "gone":
            self.side.on_client_gone(item)
        elif kind == "mark":
            # `check`'s mark: every frame queued before it has been read.
            item.set()

    def _note(self, method: str, params: Mapping) -> None:
        sid = params.get("sessionId")
        if method == "_x.ai/sessions/changed":
            # `{upserted: [row, ...], removed: [...]}`, each row as the list gives it.
            upserted = params.get("upserted")
            busy = {row.get("sessionId") for row in upserted
                    if isinstance(row, Mapping) and isinstance(row.get("sessionId"), str)
                    and row.get("activity") in BUSY_ACTIVITY} \
                if isinstance(upserted, list) else set()
            with self._lock:
                self._busy_seen |= busy
            self._list(deadline=time.monotonic() + 5.0)
        elif method == "x.ai/leader_reconnected":
            # The client joined the leader the window started after the last one went,
            # which tells nothing else: a turn that ran there ended with it.
            self._list(deadline=time.monotonic() + 5.0)
        elif method == "_x.ai/queue/changed" and isinstance(sid, str):
            self._queue_changed(sid, params)
        elif method == "session/update" and isinstance(sid, str):
            update = params.get("update")
            if isinstance(update, Mapping) and \
                    update.get("sessionUpdate") == "user_message_chunk":
                self._chunk(sid, update, params)
        elif method == "_x.ai/session_notification" and isinstance(sid, str):
            update = params.get("update")
            if isinstance(update, Mapping) and \
                    update.get("sessionUpdate") == "turn_completed":
                self._turn_completed(sid, update)

    def _queue_changed(self, sid: str, params: Mapping) -> None:
        entries = params.get("entries")
        texts = [entry.get("text") for entry in entries if isinstance(entry, Mapping)
                 and isinstance(entry.get("text"), str)] if isinstance(entries, list) else []
        running = params.get("runningPromptId")
        running_text = params.get("runningText")
        started = None
        with self._lock:
            self._queued[sid] = texts
            for text in [*texts, running_text]:
                sent = self._first_unsigned(sid, text)
                if sent is not None:
                    sent.sign = True
                    sent.word.set()
            if isinstance(running, str) and running:
                if self._running.get(sid, (None,))[0] != running:
                    started = running
                    self._turn_seen_locked(sid)
                    self._heard.add(sid)
                self._running[sid] = (running, running_text
                                      if isinstance(running_text, str) else None)
        if started is not None:
            self.side.on_turn_started(sid, started)

    def _first_unsigned(self, sid: str, text: object) -> Sent | None:
        if not isinstance(text, str):
            return None
        for sent in sorted(self._sent.values(), key=lambda s: s.order):
            if sent.session_id == sid and sent.text == text and not sent.sign \
                    and not sent.refused:
                return sent
        return None

    def _turn_completed(self, sid: str, update: Mapping) -> None:
        with self._lock:
            running = self._running.pop(sid, None)
            self._queued.pop(sid, None)
            self._open_turns.pop(sid, None)
            self._heard.add(sid)
        prompt_id = update.get("prompt_id")
        stop_reason = update.get("stop_reason")
        self.side.on_turn_ended(sid, prompt_id if isinstance(prompt_id, str)
                                else (running[0] if running else None),
                                stop_reason if isinstance(stop_reason, str) else None)

    def _chunk(self, sid: str, update: Mapping, params: Mapping) -> None:
        content = update.get("content")
        text = content.get("text") if isinstance(content, Mapping) else None
        if not isinstance(text, str):
            return
        meta = {**_table(params, "_meta"), **_table(update, "_meta")}
        index = meta.get("promptIndex")
        if isinstance(index, bool) or not isinstance(index, int):
            index = None
        shown = None
        with self._lock:
            if index is not None:
                self._max_index[sid] = max(self._max_index.get(sid, -1), index)
                key = (sid, index)
                whole = self._parts.get(key, "") + text
                self._parts[key] = whole
                if key not in self._claimed:
                    shown = self._match(sid, whole, lambda s: s.index_before is not None
                                        and s.index_before < index)
                    if shown is not None:
                        self._claimed.add(key)
            else:
                count = self._copies.get((sid, text), 0) + 1
                self._copies[(sid, text)] = count
                shown = self._match(sid, text, lambda s: s.copies_before < count)
            if index is not None:
                count = self._copies.get((sid, text), 0) + 1
                self._copies[(sid, text)] = count
            if shown is not None:
                shown.shown = True
                shown.sign = True
                shown.word.set()
        if shown is not None:
            self.side.on_shown(shown.ref)

    def _match(self, sid: str, text: str, newer: Callable[[Sent], bool]) -> Sent | None:
        """The earliest text still unshown in `sid` that is `text` exactly and whose copy
        this one can be."""
        for sent in sorted(self._sent.values(), key=lambda s: s.order):
            if sent.session_id == sid and not sent.shown and sent.text == text \
                    and newer(sent):
                return sent
        return None

    def _answered(self, ref: str, done: Future) -> None:
        """A prompt's answer or error, read after every frame before it. Grok's refusal
        before the text ran (invalid params, with no sign before it) is the tool's no."""
        with self._lock:
            sent = self._sent.get(ref)
        if sent is None:
            return
        exc = done.exception()
        refused = None
        if isinstance(exc, AcpError) and exc.code == INVALID_PARAMS:
            with self._lock:
                if not sent.sign and not sent.shown:
                    sent.refused = True
                    refused = tool_words(exc)
        sent.word.set()
        if refused is not None:
            self.side.on_tool_refused(ref, refused)


def tool_words(exc: AcpError) -> str:
    """The tool's own words for its refusal: the error's data when it is text, else its
    message."""
    if isinstance(exc.data, str) and exc.data.strip():
        return exc.data
    if isinstance(exc.data, Mapping) and isinstance(exc.data.get("message"), str):
        return exc.data["message"]
    return exc.message


def read_lock(path: str) -> int | None:
    """The leader's pid in its lock file; None when there is none (no file, `0`, nothing,
    or not a number)."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read(64).strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not text.isdigit():
        return None
    pid = int(text)
    return pid if pid > 0 else None


def outcome(stop_reason: str | None) -> str:
    """A turn's outcome from Grok's stop reason, as the ACP host reads a `turn_completed`:
    its outcomes table, and `answer` for a reason it doesn't name."""
    from ..acp.host import OUTCOMES

    return OUTCOMES.get(stop_reason, "answer")


__all__ = [
    "BUSY_ACTIVITY", "FIGHTING_FLAGS", "HARNESS", "HAS_LEADER", "HOST_FLAGS", "MIN_VERSION", "NotNow",
    "Refusal", "SEEN_ON", "SUBCOMMANDS", "Sent", "TITLE", "Way", "client_argv", "flag_refusal",
    "is_leader", "is_leader_client", "leader_up", "lock_path", "outcome", "read_lock",
    "refusal", "sandbox_on", "shared_service", "tool_words", "version_of",
    "version_refusal", "window_argv",
]
