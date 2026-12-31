"""A new Claude adapter for a session whose adapter is gone while `claude` runs.

The adapter `moxi comms claude` forked (`session.launch`) lives as long as `claude`; one
that dies first (a crash, a kill, the OOM killer) leaves its claim file under a live
`claude`, with a socket that answers no one (`claimfile.adapter_gone`). An MCP shim that
Claude Code spawned again bound its session again from its claim file. This does the same
for the adapter: everything a new one needs outlives the old one.

    claude          the claim file's `tree` root: its pid and start time. A handle taken
                    on that pid is the adapter's watch once the start time still matches,
                    so a reused pid cannot stand in for it
    the identity    the claim file, which the new shim reads (`ClaudeShim._make_holder`),
                    and the session's stamps
    the tool token  the session's environment, which turns hands comms' listener
    the endpoint    `turns.find(harness_pid=<claude>)`, as any adapter finds it

Two callers start one, through `respawn_adapter`:

    the daemon      at once. A binding whose bind named a claim ends (its connection
                    dropped), and the daemon's `Respawner` reads the claim file: for a
                    `claude-shim` file it reads the claim socket until nothing answers
                    (about `GONE_WAIT_S`), and gives up when it keeps answering (a live
                    adapter that lost its connection binds again by itself), when the
                    file is gone or when `claude` has ended. Once the daemon serves after
                    a start, it sweeps the files whose adapter is gone the same way. The
                    session's environment is `claude`'s own (`session_env`). At most
                    `RESPAWN_CAP` of these per claim key in `RESPAWN_WINDOW_S`, counted
                    in the daemon's memory; past that it logs once and leaves the key.
    the listener    comms' listener, at the session's start and prompt
                    (`listener.respawn_gone_adapter`): the fallback, which finds the
                    adapter alive once the daemon has replaced it.

`respawn_adapter` starts `python -I -m moxi_comms.adapters.respawn` in a session of its
own, in the session's runtime directory: isolated, so neither the caller's working
directory nor a PYTHONPATH or PYTHONHOME in the session's environment can load code into
it. That process forks the adapter and leaves at once, so the adapter is nobody's child.
The caller waits at most `wait_s` for that process to leave and the adapter's word
(`adapters.word`) together. The new adapter holds a lock beside the claim file,
`respawn-<key>.lock`, for its whole life (`moxi.files.lock`): a second one, started by a
second caller while the first binds, finds it held, says `word.STARTING` and ends before
it touches the claim file or its socket.

**The daemon's cgroup.** A daemon that runs in a systemd service would start the adapter
inside the service's cgroup, where a restart of the daemon kills it with the rest of the
unit. So when this process's own cgroup is a `.service` (`in_service`, read from
`/proc/self/cgroup` rather than `INVOCATION_ID`: that variable is inherited by every
process a service starts, wherever it runs now, and the cgroup is what a stop kills) and
`systemd-run` is found, the starter runs under `systemd-run --user --scope --quiet
--collect` in a scope of its own named for the claim key (`unit_name`). A scope's command
is run by `systemd-run` itself, so it keeps the session's environment, the working
directory and the word's pipe; `with_user_manager` fills in the variables that reach the
user manager when the session's environment lacks them. When `systemd-run` fails before
the starter runs (no user manager reached, say), its stderr, cut to
`SYSTEMD_RUN_STDERR_CHARS`, is logged as the reason, and the starter is forked as on a
box without systemd. That adapter is in the daemon's cgroup, so a restart of the daemon's
service ends it, and the sweep at the daemon's next start replaces it; the log line says
so. The listener's starter is already in the session's cgroup and runs as it is.

**Each system.** Linux as above. macOS takes the same path without systemd: `in_service`
reads False off Linux, so the starter is forked in a session of its own, which launchd's
stop of the daemon's process group doesn't reach, and `session_env` reads `claude`'s
environment with `moxi.proc.process_env` there as on Linux. On Windows the session's
wrapper is its root and outlives the adapter, so it replaces a lost one itself
(`session.Keeper`), within the same cap counted in its own memory. A refused bind starts
nothing; the next start or prompt leaves `ASK` for the wrapper to take and try once,
outside that cap. The daemon's `Respawner` starts none there for a launched session. No
respawn path reads another process's environment on Windows.

**A joined session** (`joined`) has no wrapper and no stamps in `claude`'s environment.
On all three systems the daemon starts its new adapter from the claim file and its own
environment, scrubbed of comms' variables as a launch does it (`joined.respawn_joined`),
and never reads `claude`'s.

**Not a headless session.** A headless session's host holds a lifeline whose other end
only its adapter held, so it ends when its adapter dies, and a name is free once its
session has exited: a new adapter would bind the name to a host that is ending. Both
starters leave a claim whose record says `headless` (`HeadlessEnded`), and the listener
says that the session ended with its adapter (`listener.headless_ended_line`).

**The session is told.** Every respawned adapter gets a note writer. A refusal leaves a
one-shot refusal note (`REFUSED_NOTE`) in the session's runtime directory; an adapter
the daemon started leaves its other word in `NOTE`, with the time the old one stopped.
The listener prints each note once, at the session's next start or prompt, and removes
it (`listener.take_note`). A refusal is printed before either the event's own line or an
ordinary note, and neither can replace it before it is printed. A session that goes without
comms' start text is told at its next prompt instead: at its start the listener takes no
note, and leaves `NOTE` itself for an adapter it started whose word is `OFFLINE`.

**Wake.** Nothing more is needed for held mail: the new adapter's bind releases the
name's waiting rows on a passing read (`Daemon._on_register`), and its first look at an
idle session is a release point (`ClaudeAdapter.look` sends a `look`, which
`Daemon._on_look` releases on), so the queued mail reaches the adapter, which hands it to
the idle session with `deliver`, and that starts a turn with no prompt.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

log = logging.getLogger("comms.claude.respawn")

#: A start or prompt's one-shot request for the Windows wrapper to try one adapter.
ASK = "respawn-ask"
#: The claim file kind of the adapter `moxi comms claude` forks.
CLAUDE_KIND = "claude-shim"
#: The lock a respawned adapter holds while it lives.
LOCK_PREFIX = "respawn-"
#: The one-shot note an adapter the daemon started leaves in the session's runtime dir, or
#: the listener at a start whose text the session goes without.
NOTE = "respawn-note.txt"
#: A refused respawn's one-shot note, kept until the session is told.
REFUSED_NOTE = "respawn-refused.txt"
#: How long the daemon reads a dropped adapter's claim socket for it to stop answering,
#: and how often.
GONE_WAIT_S = 10.0
GONE_POLL_S = 0.25
#: How long the daemon waits for a new adapter's word, on its own thread.
WORD_WAIT_S = 15.0
#: The most daemon respawns of one claim key in `RESPAWN_WINDOW_S`.
RESPAWN_CAP = 3
RESPAWN_WINDOW_S = 600.0
#: The scope unit a daemon in a systemd service starts a new adapter in: this, then the
#: claim key made unit-safe (`unit_name`).
UNIT_PREFIX = "moxi-comms-adapter-"
#: The variables `systemd-run --user` reaches the user manager with.
RUNTIME_DIR_ENV = "XDG_RUNTIME_DIR"
BUS_ENV = "DBUS_SESSION_BUS_ADDRESS"
USER_MANAGER_ENV = (RUNTIME_DIR_ENV, BUS_ENV)
#: The most of `systemd-run`'s stderr a failed scope's log line carries.
SYSTEMD_RUN_STDERR_CHARS = 300
#: `Respawner`'s default: find `systemd-run` when this process runs in a service.
FIND = object()
#: Whether the session's wrapper, its root, replaces a lost adapter itself (Windows), so
#: the daemon and the listener start none. It holds only for claims that aren't joined:
#: a joined session has no wrapper, and the daemon replaces its adapter itself.
WRAPPER_REPLACES = sys.platform == "win32"
#: What the daemon and the listener log for a gone adapter where `WRAPPER_REPLACES`.
WRAPPER_REPLACES_LINE = ("the comms adapter of claim %s is gone; on this system the "
                         "session's wrapper replaces its adapter itself")


class CannotRespawn(Exception):
    """No new adapter can take this session: its text says why."""


class HeadlessEnded(CannotRespawn):
    """The session is headless: it ends with its adapter, and none is put back."""


#: Why no new adapter is started for a headless session.
HEADLESS_ENDS = ("it is a headless session, which ends with its adapter: its host held a "
                 "lifeline only that adapter held")


def lock_path(key: str, env=None) -> Path:
    """The lock a respawned adapter for the session keyed `key` holds, beside its claim
    file."""
    from ..claimfile import claim_dir

    return claim_dir(env) / f"{LOCK_PREFIX}{key}.lock"


def sweep_pending(env=None) -> list:
    """Remove every pending joined claim whose adapter's lock (`lock_path`) nobody holds:
    the adapter that wrote it died before a handler took its word, so it holds no name.
    Its claim socket goes with it. A claim whose lock is held is an adapter still at
    work, and is left. Answers the keys removed."""
    from moxi import files

    from .. import claimfile
    from ..claimhold import remove_socket
    from .joined import key_lock

    gone = []
    for key, record in claimfile.pending_records(env):
        path = lock_path(key, env)
        if files.lock_held(path):
            continue
        try:
            with key_lock(path, timeout_s=0):
                if not claimfile.is_pending(claimfile.read(key)):
                    continue
                claimfile.remove(key)
                if record.get("socket"):
                    remove_socket(record["socket"])
        except files.LockTimeout:
            continue
        log.info("removed the pending claim %s: its adapter ended before its word was "
                 "taken", key)
        gone.append(key)
    return gone


def claude_root(record: dict):
    """The record's live `tree` root (the `claude` process), or None."""
    from .. import claimfile
    from ..membership import DEFAULT_PROC, TREE

    for root in claimfile.roots_of(record):
        if root.reach == TREE and DEFAULT_PROC.alive(root.pid, root.start):
            return root
    return None


def check_record(record: dict) -> None:
    """Raise why the claim record cannot have a new Claude adapter."""
    if record.get("kind") != CLAUDE_KIND:
        raise CannotRespawn("its adapter was not one `moxi comms claude` started")
    if (record.get("claim") or {}).get("headless"):
        raise HeadlessEnded(HEADLESS_ENDS)


def ask_wrapper(key: str, env: dict) -> bool:
    """Leave one whole, private `ASK` for the session's Windows wrapper.

    False means its runtime directory could not be made or the ask could not be
    replaced; the next start or prompt may try again.
    """
    from moxi import files
    from .session import sessions_dir

    target_dir = sessions_dir(env) / key
    if not target_dir.is_dir():
        return False
    try:
        files.atomic_write(target_dir / ASK, "\n", mode=0o600)
    except OSError:
        return False
    return True


def respawn_adapter(env: dict, key: str, record: dict, *, wait_s: float,
                    stopped_at: str | None = None, systemd_run: str | None = None):
    """Start a new adapter for the session keyed `key`, whose claim file was read as
    the record given, with the session's environment `env`, and wait at most `wait_s`
    seconds, for the starting process to leave and the adapter's word together.

    `stopped_at` (the daemon's) gives an ordinary note (`NOTE`) the old adapter's stop
    as epoch seconds, or `-` when it isn't known. A refusal always leaves
    `REFUSED_NOTE`, including when the listener started the adapter without a
    `stopped_at`. `systemd_run`, the path of `systemd-run`, starts it in a scope of its
    own (`starter_argv`); when `systemd-run` fails before the starter runs, the reason
    is logged and the starter is forked instead, in what is left of `wait_s`.

    Answers the word, `(code, reason)`, `word.STARTING` among them when a new adapter
    already serves the session; None when it didn't come in time (the adapter goes on
    binding, or the starting process goes on to start it). Raises `CannotRespawn` when
    none can be started, `HeadlessEnded` for a headless session's claim."""
    check_record(record)
    root = claude_root(record)
    if root is None:
        raise CannotRespawn("its claude process could not be found")
    if WRAPPER_REPLACES:
        raise CannotRespawn("on this system the session's wrapper replaces its adapter")
    if key in ("", ".", "..") or "/" in key:
        raise CannotRespawn(f"its claim file's key {key!r} names no session directory")
    deadline = time.monotonic() + wait_s
    if systemd_run is not None:
        word, failed = _start(with_user_manager(env), key, root, deadline,
                              stopped_at=stopped_at, systemd_run=systemd_run)
        if failed is None:
            return word
        log.warning("systemd-run could not start the new comms adapter of claim %s in a "
                    "scope of its own (%s); forking it in this daemon's cgroup instead, "
                    "where a restart of this daemon's service ends it and the sweep at "
                    "the daemon's next start replaces it", key, failed)
    word, _failed = _start(env, key, root, deadline, stopped_at=stopped_at)
    return word


def _start(env: dict, key: str, root, deadline: float, *, stopped_at: str | None,
           systemd_run: str | None = None):
    """Run the starter once and wait until `deadline` for it to leave and for the word:
    `(word, None)`, or, under `systemd_run`, `(None, why)` when `systemd-run` failed
    before the starter ran (it could not be run, or it ended nonzero with no word),
    `why` being its exit and the start of its stderr."""
    from .word import FAILED, await_word

    r, w = os.pipe()
    err = tempfile.TemporaryFile() if systemd_run is not None else None
    try:
        argv = starter_argv(key, root, w, stopped_at=stopped_at, systemd_run=systemd_run)
        try:
            starter = subprocess.Popen(
                argv, env=env, cwd=session_dir(key, env), pass_fds=(w,),
                start_new_session=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL if err is None else err)
        except OSError as exc:
            if systemd_run is not None:
                return None, f"it could not be run: {exc.strerror or exc}"
            raise CannotRespawn(f"a new adapter could not be started: {exc}") from exc
        os.close(w)
        w = None
        try:
            starter.wait(max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            return None, None
        word = await_word(r, max(0.0, deadline - time.monotonic()))
        if err is not None and starter.returncode != 0 and word == (FAILED, ""):
            return None, _stderr_of(err, starter.returncode)
        return word, None
    finally:
        if w is not None:
            os.close(w)
        os.close(r)
        if err is not None:
            err.close()


def _stderr_of(err, code: int) -> str:
    """`exit <code>: <stderr>` from the file `err`, on one line, cut to
    `SYSTEMD_RUN_STDERR_CHARS`."""
    err.seek(0)
    text = " ".join(err.read(4 * SYSTEMD_RUN_STDERR_CHARS).decode(
        "utf-8", "replace").split())
    if len(text) > SYSTEMD_RUN_STDERR_CHARS:
        text = text[:SYSTEMD_RUN_STDERR_CHARS - 3] + "..."
    return f"exit {code}: {text or 'nothing on stderr'}"


def starter_argv(key: str, root, ready_fd: int, *, stopped_at: str | None = None,
                 systemd_run: str | None = None) -> list[str]:
    """The starter's command line: `python -I -m moxi_comms.adapters.respawn <key>
    <claude pid> <start> <ready fd> [<stopped at>]`, run under `systemd_run --user
    --scope --quiet --collect --unit=<unit_name(key)>` when `systemd_run` is given."""
    argv = [sys.executable, "-I", "-m", __name__, key, str(root.pid), root.start,
            str(ready_fd)]
    if stopped_at is not None:
        argv.append(stopped_at)
    if systemd_run is None:
        return argv
    return [systemd_run, "--user", "--scope", "--quiet", "--collect",
            f"--unit={unit_name(key)}", *argv]


def unit_name(key: str) -> str:
    """The scope unit for a new adapter of the session keyed `key`: `UNIT_PREFIX` and
    the key, each byte outside a unit name's letters, digits, `_`, `.` and `-` written
    `\\xNN` as `systemd-escape` writes it, and a leading `.` too."""
    out = []
    for i, byte in enumerate(key.encode("utf-8")):
        char = chr(byte)
        if re.fullmatch(r"[A-Za-z0-9_\-]", char) or (char == "." and i > 0):
            out.append(char)
        else:
            out.append(f"\\x{byte:02x}")
    return f"{UNIT_PREFIX}{''.join(out)}.scope"


def with_user_manager(env: dict) -> dict:
    """`env` with the variables `systemd-run --user` reaches the user manager with
    (`USER_MANAGER_ENV`) taken from this process where `env` has none."""
    out = dict(env)
    if not out.get(RUNTIME_DIR_ENV) and os.environ.get(RUNTIME_DIR_ENV):
        out[RUNTIME_DIR_ENV] = os.environ[RUNTIME_DIR_ENV]
    if not out.get(BUS_ENV) and os.environ.get(BUS_ENV):
        out[BUS_ENV] = os.environ[BUS_ENV]
    return out


def in_service(cgroup_file: str = "/proc/self/cgroup") -> bool:
    """Whether this process runs in a systemd service: its unified cgroup's last part is
    a `.service`. Always False off Linux, which has no cgroups."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        lines = Path(cgroup_file).read_text().splitlines()
    except OSError:
        return False
    for line in lines:
        if line.startswith("0::"):
            return line[3:].rstrip("/").rsplit("/", 1)[-1].endswith(".service")
    return False


def session_env(record: dict) -> dict:
    """The session's environment: the one its `claude` (the claim file's `tree` root,
    its start time checked before and after the read) started with, read by
    `moxi.proc.process_env` (Linux's `/proc/<pid>/environ`, macOS' `sysctl`). Raises `CannotRespawn` unless it carries the identity stamp
    and a claim socket stamp that is the claim file's socket. Its values are never
    logged: it holds the session's tool token."""
    from moxi import proc as moxi_proc

    from ..claimhold import CLAIM_SOCKET_ENV
    from ..constants import NAME_ENV
    from ..membership import DEFAULT_PROC

    root = claude_root(record)
    if root is None:
        raise CannotRespawn("its claude process has ended")
    env = moxi_proc.process_env(root.pid)
    if not DEFAULT_PROC.alive(root.pid, root.start):
        raise CannotRespawn("its claude process has ended")
    if env is None:
        raise CannotRespawn("claude's environment could not be read")
    if not env.get(NAME_ENV):
        raise CannotRespawn("claude's environment carries no comms identity stamp")
    if not record.get("socket") or env.get(CLAIM_SOCKET_ENV) != record["socket"]:
        raise CannotRespawn("claude's environment names another claim socket")
    return env


class Respawner:
    """The daemon's side: a new adapter at once for a Claude session whose adapter died
    while `claude` runs (the module's docstring). `stopping` is the daemon's stop event;
    nothing starts once it is set. `systemd_run` is the path the starter runs under, or
    None to fork it; by default `systemd-run` when `in_service`. Where
    `wrapper_replaces` (Windows) it starts none for a launched session and logs at info
    that the session's wrapper replaces its adapter. A joined session's claim
    (`joined`) has no wrapper: on every system its new adapter is started from the claim
    file and this daemon's own scrubbed environment (`start_joined`,
    `joined.respawn_joined`), and `claude`'s environment is never read."""

    def __init__(self, stopping: threading.Event, *, systemd_run=FIND,
                 gone_wait_s: float = GONE_WAIT_S, poll_s: float = GONE_POLL_S,
                 word_wait_s: float = WORD_WAIT_S, clock=time.monotonic,
                 start=None, wrapper_replaces: bool = WRAPPER_REPLACES,
                 start_joined=None):
        if systemd_run is FIND:
            systemd_run = shutil.which("systemd-run") if in_service() else None
        self.systemd_run = systemd_run
        self.wrapper_replaces = wrapper_replaces
        self.stopping = stopping
        self.gone_wait_s, self.poll_s, self.word_wait_s = gone_wait_s, poll_s, word_wait_s
        self.clock = clock
        self._start = start or respawn_adapter
        if start_joined is None:
            from .joined import respawn_joined as start_joined
        self._start_joined = start_joined
        self._lock = threading.Lock()
        #: claim key -> the clock at each respawn this daemon started inside the window.
        self._recent: dict[str, list[float]] = {}
        #: The keys past the cap whose line was logged.
        self._capped: set[str] = set()
        #: The keys a thread handles now.
        self._busy: set[str] = set()

    def on_drop(self, keys) -> list[threading.Thread]:
        """On the drop of the daemon's bindings whose bind named these claim keys: start
        one thread each that replaces a gone Claude adapter (`after_drop`). Answers the
        threads."""
        stopped_at = f"{time.time():.0f}"
        return [self._thread(self.after_drop, key, stopped_at) for key in sorted(keys)]

    def sweep(self) -> threading.Thread:
        """Once the daemon serves after its start, on one thread: the pending joined
        claims whose adapter is gone are removed (`sweep_pending`), then every
        `claude-shim` file whose adapter is gone (`claimfile.gone_records`) is
        replaced."""
        def run() -> None:
            from .. import claimfile

            sweep_pending()
            for key, record in claimfile.gone_records():
                if self.stopping.is_set():
                    return
                if record.get("kind") != CLAUDE_KIND:
                    continue
                if self.wrapper_replaces and not claimfile.is_joined(record):
                    log.info(WRAPPER_REPLACES_LINE, key)
                elif self._take(key):
                    try:
                        self.replace(key, record, "-")
                    finally:
                        self._give(key)
        return self._thread(run)

    def _thread(self, target, *args) -> threading.Thread:
        t = threading.Thread(target=target, args=args, daemon=True,
                             name="comms-respawn")
        t.start()
        return t

    def _take(self, key: str) -> bool:
        with self._lock:
            if key in self._busy:
                return False
            self._busy.add(key)
            return True

    def _give(self, key: str) -> None:
        with self._lock:
            self._busy.discard(key)

    def after_drop(self, key: str, stopped_at: str) -> object:
        """The binding of the claim keyed `key` dropped: when its file is a
        `claude-shim`'s, wait for its socket to stop answering, then replace it. Answers
        the new adapter's word, or None when none was started."""
        if self.stopping.is_set():
            return None
        if self.wrapper_replaces:
            from .. import claimfile

            record = claimfile.read(key) or {}
            if record.get("kind") == CLAUDE_KIND and not claimfile.is_joined(record):
                log.info(WRAPPER_REPLACES_LINE, key)
                return None
            if not claimfile.is_joined(record):
                return None
        if not self._take(key):
            return None
        try:
            record = self.wait_gone(key)
            if record is None:
                return None
            return self.replace(key, record, stopped_at)
        finally:
            self._give(key)

    def wait_gone(self, key: str) -> dict | None:
        """The claim file keyed `key` once its adapter is gone: a `claude-shim` file whose
        socket answers no one while `claude` runs, read every `poll_s` for at most
        `gone_wait_s`. None when the file is not there or not a `claude-shim`'s, when it
        is a pending joined claim, when `claude` has ended, when the socket still answers at the end, or when the daemon
        stops."""
        from .. import claimfile

        deadline = self.clock() + self.gone_wait_s
        while True:
            record = claimfile.read(key)
            if record is None or record.get("kind") != CLAUDE_KIND:
                return None
            if claimfile.is_pending(record):
                return None
            if not claimfile.tree_root_alive(record):
                return None
            if not claimfile.socket_answers(record):
                return record
            if self.clock() >= deadline:
                log.info("the adapter of claim %s lost its daemon connection and still "
                         "answers its claim socket; it binds again by itself", key)
                return None
            if self.stopping.wait(self.poll_s):
                return None

    def replace(self, key: str, record: dict, stopped_at: str) -> object:
        """Start a new adapter for the gone one keyed `key`, inside the cap. Answers its
        word, or None when none was started or it gave none in time."""
        if self.stopping.is_set() or not self.admit(key):
            return None
        from .. import claimfile

        who = (record.get("claim") or {}).get("qualified") or key
        try:
            if claimfile.is_joined(record):
                word = self._start_joined(key, record, wait_s=self.word_wait_s,
                                          stopped_at=stopped_at)
            else:
                env = session_env(record)
                word = self._start(env, key, record, wait_s=self.word_wait_s,
                                   stopped_at=stopped_at, systemd_run=self.systemd_run)
        except CannotRespawn as exc:
            log.warning("the comms adapter of %s (claim %s) is gone and no new one was "
                        "started: %s", who, key, exc)
            return None
        log.info("the comms adapter of %s (claim %s) was gone; a new one %s", who, key,
                 "gave no word in time" if word is None else f"says {word[0]!r} "
                 f"{word[1]}".rstrip())
        return word

    def admit(self, key: str) -> bool:
        """Count a respawn of `key` starting now into the cap: True when the cap had room,
        and it is counted; False past the cap, where the key is logged once
        until the window lets it in again."""
        now = self.clock()
        with self._lock:
            for k in [k for k, times in self._recent.items()
                      if not any(now - t < RESPAWN_WINDOW_S for t in times)]:
                del self._recent[k]
            recent = [t for t in self._recent.get(key, ()) if now - t < RESPAWN_WINDOW_S]
            if len(recent) >= RESPAWN_CAP:
                self._recent[key] = recent
                if key not in self._capped:
                    self._capped.add(key)
                    log.warning("the comms adapter of claim %s was replaced %d times in "
                                "%.0f minutes; this daemon replaces it no more for now. "
                                "The session's next start or prompt starts a new one "
                                "itself, and says mail has stopped only if that one "
                                "fails too", key, RESPAWN_CAP, RESPAWN_WINDOW_S / 60)
                return False
            self._capped.discard(key)
            recent.append(now)
            self._recent[key] = recent
            return True


def session_dir(key: str, env: dict) -> Path:
    """The runtime directory of the session keyed `key` (0700), made when it is gone:
    the new adapter's working directory, which `Session.write` keeps."""
    from moxi import files

    from .session import sessions_dir

    path = sessions_dir(env) / key
    files.private_dir(path.parent)
    files.private_dir(path)
    return path


def main(argv=None) -> int:                               # pragma: no cover - forked
    """`python -m moxi_comms.adapters.respawn <key> <claude pid> <start> <ready fd>
    [<stopped at>]`: fork the adapter and leave. The adapter takes the session's respawn
    lock, a handle on `claude` (`moxi.proc.Handle`) whose start time it checks, and serves
    the session as the launch's adapter did. At its first word it leaves any note the
    session must hear (`note_writer`)."""
    args = argv if argv is not None else sys.argv[1:]
    key, pid, start, ready = args[:4]
    stopped_at = args[4] if len(args) > 4 else None
    ready_fd, harness_pid = int(ready), int(pid)
    if os.fork() != 0:
        return 0
    from moxi import files
    from moxi import proc as moxi_proc

    from ..membership import DEFAULT_PROC
    from .session import _adapter_process
    from .word import FAILED, STARTING, teller

    with contextlib.ExitStack() as held:
        try:
            held.enter_context(files.lock(lock_path(key), timeout_s=0))
        except files.LockTimeout:
            teller(ready_fd)(STARTING)
            return 0
        # The handle first, then the start time the claim recorded: a pid reused since
        # never stands in for `claude`.
        found = moxi_proc.identity(harness_pid)
        if found is None:
            teller(ready_fd)(FAILED, "its claude process has ended")
            return 1
        try:
            handle = held.enter_context(moxi_proc.Handle.open(harness_pid, found))
        except ProcessLookupError:
            teller(ready_fd)(FAILED, "its claude process has ended")
            return 1
        except OSError as exc:
            teller(ready_fd)(FAILED, f"claude could not be watched: {exc}")
            return 1
        if DEFAULT_PROC.start_time(harness_pid) != start:
            teller(ready_fd)(FAILED, "its claude process has ended")
            return 1
        env = dict(os.environ)
        session = session_of(key, env)
        session.write()
        on_word = note_writer(key, session.dir, stopped_at)
        return _adapter_process(session, env, harness_pid, handle, ready_fd,
                                respawned=True, on_word=on_word)


def note_writer(key: str, session_dir: Path, stopped_at: str | None):
    """`on_word(code, reason)` for a respawned adapter: at its first word, a refusal
    leaves `REFUSED_NOTE` (0600, replaced whole). When `stopped_at` is the old adapter's
    stop in epoch seconds, or `-`, `BOUND` and `OFFLINE` instead leave `NOTE` with the
    line that word makes (`listener.respawn_line`). With no `stopped_at`, those words
    leave no note. `STARTING` always leaves none: the adapter that serves the session
    says its own."""
    from .. import claimfile
    from .word import BOUND, OFFLINE, STARTING

    said = []

    def on_word(code: str, reason: str = "") -> None:
        if said:
            return
        said.append(code)
        if code == STARTING:
            return
        from ..listener import respawn_line

        record = claimfile.read(key) or {}
        who = (record.get("claim") or {}).get("qualified") or "this session"
        if code in (BOUND, OFFLINE):
            if stopped_at is None:
                return
            name = NOTE
        else:
            name = REFUSED_NOTE
        at = None if stopped_at in (None, "-") else float(stopped_at)
        write_note(session_dir, respawn_line(who, (code, reason), stopped_at=at),
                   name=name)

    return on_word


def write_note(session_dir: Path, line: str, *, name: str = NOTE) -> Path:
    """Write the session's note `name`, 0600, whole: a temporary file renamed over it."""
    from moxi import files

    target = Path(session_dir) / name
    files.atomic_write(target, line + "\n", mode=0o600)
    return target


def session_of(key: str, env: dict):
    """The launch's `Session` for the session keyed `key`, from the stamps in its
    environment. The claim itself comes from the claim file, which the new shim reads,
    both director lists with it; the stamps here are never merged again. Who may steer
    the session and its lead stand in the stamps alone."""
    from .. import directors as directors_mod
    from ..constants import COMMAND_ENV, GLOBAL_ENV, NAME_ENV, PROJECT_ENV, SCOPE_ENV
    from .session import Session, _is_uuid

    session = Session(key, name=env.get(NAME_ENV), scope=env.get(SCOPE_ENV),
                      global_=bool(env.get(GLOBAL_ENV)), project=env.get(PROJECT_ENV),
                      directors=directors_mod.from_env(env),
                      policy_directors=directors_mod.policy_from_env(env),
                      steered_by=directors_mod.steered_by_from_env(env),
                      lead=directors_mod.lead_from_env(env),
                      comms=env.get(COMMAND_ENV))
    session.stated_id = key if _is_uuid(key) else None
    return session


__all__ = [
    "ASK",
    "BUS_ENV",
    "CLAUDE_KIND",
    "CannotRespawn",
    "FIND",
    "GONE_POLL_S",
    "GONE_WAIT_S",
    "HEADLESS_ENDS",
    "HeadlessEnded",
    "LOCK_PREFIX",
    "NOTE",
    "REFUSED_NOTE",
    "RESPAWN_CAP",
    "RESPAWN_WINDOW_S",
    "RUNTIME_DIR_ENV",
    "Respawner",
    "SYSTEMD_RUN_STDERR_CHARS",
    "UNIT_PREFIX",
    "USER_MANAGER_ENV",
    "WORD_WAIT_S",
    "WRAPPER_REPLACES",
    "WRAPPER_REPLACES_LINE",
    "ask_wrapper",
    "check_record",
    "claude_root",
    "in_service",
    "lock_path",
    "main",
    "note_writer",
    "respawn_adapter",
    "session_dir",
    "session_env",
    "session_of",
    "starter_argv",
    "sweep_pending",
    "unit_name",
    "with_user_manager",
    "write_note",
]


if __name__ == "__main__":                                 # pragma: no cover
    raise SystemExit(main())
