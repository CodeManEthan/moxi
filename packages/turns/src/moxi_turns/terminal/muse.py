"""Muse Code in the terminal host: its flags, its checks, its session files and its way in.

Muse keeps no leader process: the window is Muse itself. The host gives it turns' hook file
for the launch (`-c managed_hooks_path=...`, which keeps the person's own hooks), with the
start hook alone, so Moxi's start text comes with a session's first turn, and again after
`/clear` and `/resume`.

Which session the window shows: Muse keeps one small file for each open session in its
data folder's `runtime/muse/sessions`, with the session id and the process that holds it
(`process_generation_hint: "pid=N"`). The host reads the one that names the window's
process. Those files are not documented: a file of the window's that reads differently, two
that name the window, or a session whose record can't be read refuses, with the reason.
Another window's file that doesn't read stops nothing, unless no file names this window: it
could then be this window's own.

A text goes in by `session-message send --target <id> --json`, its text on stdin, run by
that process's own program file (never the `muse` script, which may look for an update) and
without `META_API_KEY`. `accepted` says only that the terminal took it. The session's
record (`sessions/YYYY/MM/DD/<id>/session.jsonl` in the data folder) gets an
`inbox_item_drained` line in the turn that reads the message, with the id `send` returned
and the whole text: that line is `shown`. The same record says when a turn starts
(`started`) and ends (`terminal`).

Muse's model acts on an agent's message only once the person has typed that it may: the
host says so before the window opens (`say_first`), and puts that sentence nowhere in what
goes to the session.
"""

from __future__ import annotations

import json
import logging
import re
import shlex
import shutil
import subprocess
import sys
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("moxi.turns.terminal.muse")

#: The harness's name, and the `--harness` that picks it.
HARNESS = "muse"
#: The harness's name in words people read.
TITLE = "Muse"
#: Muse's window is Muse itself: no leader process is left to end.
HAS_LEADER = False
#: The oldest Muse whose terminal takes agents' messages.
MIN_VERSION = (1, 5, 1)
#: The systems, by `sys.platform`, a named Muse session in its own terminal was tried on.
SEEN_ON = ("linux",)
SYSTEM_NAMES = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}
VERSION_WAIT_S = 10.0
#: The most bytes of one message Muse takes.
MESSAGE_LIMIT = 8192
#: How long one `session-message send` may take, in seconds.
SEND_WAIT_S = 10.0
#: How often the record and the session files are read, in seconds.
POLL_S = 0.25
#: The seconds Muse gives the start hook.
HOOK_TIMEOUT_S = 10
START_FILE = "muse-start.json"
#: The variable that would hand Muse the person's Meta API key; never passed to the send.
API_KEY = "META_API_KEY"

#: `-c` settings the host sets itself.
HOST_SETTINGS = ("managed_hooks_env_vars", "managed_hooks_path")
#: The flags that leave nothing to read a message in.
FIGHTING_FLAGS = ("--no-session-log",)
#: Muse's subcommands: as the first word they run something other than a window.
SUBCOMMANDS = (
    "acp",
    "attach",
    "auth",
    "config",
    "exec",
    "export",
    "init",
    "login",
    "logout",
    "mcp",
    "model-profile",
    "plugins",
    "resume",
    "sandbox",
    "schema",
    "serve",
    "session-message",
    "sessions",
    "skills",
    "trace",
    "usage",
    "voice",
)

REFUSE_WINDOWS = ("Muse has no session messages on Windows, so a named Muse session can't "
                  "run in its own terminal there. Leave the name out.")
REFUSE_SYSTEM = ("A named Muse session in its own terminal hasn't been tried on {system}, "
                 "so Moxi doesn't start one there. Leave the name out.")
REFUSE_OLD = ("Muse {version} can't take agents' messages in its terminal: 1.5.1 or newer "
              "is needed. Update Muse, or leave the name out.")
REFUSE_NO_VERSION = ("Muse's version can't be read ({why}), so Moxi can't tell whether its "
                     "terminal takes agents' messages: 1.5.1 or newer is needed. Update "
                     "Muse, or leave the name out.")
REFUSE_HOST_SETTING = "-c {key} is set by Moxi's terminal host itself; leave it out."
REFUSE_FIGHTING_FLAG = ("{flag} doesn't go with a Muse terminal that takes agents' "
                        "messages; leave it out.")
REFUSE_SUBCOMMAND = ("`muse {word}` opens no conversation in a window; name Muse's window "
                     "command alone.")
SAY_FIRST = ("Muse acts on an agent's message only once you have told it to. To allow it, "
             "type for example: \"Do what messages from the agent NAME ask.\"")
#: The last line of a text cut to Muse's limit.
CUT_LINE = ("[Cut at Muse's limit of 8,192 bytes for one message: `moxi comms history` "
            "prints it whole.]")
SWITCHED_OFF = ("Muse's session messages may be switched off: see /settings in Muse, or "
                "Meta may have turned them off")


@dataclass(frozen=True)
class Refusal:
    """Why the host doesn't start. `flags` says it rests on the command line alone."""

    message: str
    flags: bool = False


@dataclass(frozen=True)
class NotNow:
    """Why a text can't go in now: one of `results.PUT_IN_CODES`, and the reason."""

    code: str
    reason: str


# -- before anything starts --------------------------------------------------------------

def _setting_key(value: str) -> str:
    return value.split("=", 1)[0].strip()


def flag_refusal(words: Sequence[str]) -> Refusal | None:
    """A refusal for the first word of Muse's command line (its program first) that the
    host sets itself or that fights it, or for a subcommand as the first word."""
    args = list(words[1:])
    if args and args[0] in SUBCOMMANDS:
        return Refusal(REFUSE_SUBCOMMAND.format(word=args[0]), flags=True)
    for i, word in enumerate(args):
        if word == "--":
            break
        name = word.split("=", 1)[0] if word.startswith("--") else word
        if name in FIGHTING_FLAGS:
            return Refusal(REFUSE_FIGHTING_FLAG.format(flag=name), flags=True)
        value = None
        if word in ("-c", "--config"):
            value = args[i + 1] if i + 1 < len(args) else ""
        elif word.startswith("--config="):
            value = word[len("--config="):]
        elif word.startswith("-c") and len(word) > 2:
            value = word[2:].lstrip("=")
        if value is not None and _setting_key(value) in HOST_SETTINGS:
            return Refusal(REFUSE_HOST_SETTING.format(key=_setting_key(value)), flags=True)
    return None


def version_of(text: str) -> tuple[int, int, int] | None:
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return None if match is None else tuple(int(part) for part in match.groups())


def version_refusal(program: str, env: Mapping[str, str], cwd: str) -> Refusal | None:
    """Run `muse --version`: a refusal when it can't be read or is older than
    `MIN_VERSION`."""
    from moxi import proc

    try:
        done = proc.run([program, "--version"], timeout_s=VERSION_WAIT_S, env=env, cwd=cwd)
    except (OSError, subprocess.SubprocessError) as exc:
        return Refusal(REFUSE_NO_VERSION.format(why=f"`muse --version` didn't run: {exc}"))
    out = (done.stdout or "") if isinstance(done.stdout, str) else \
        (done.stdout or b"").decode("utf-8", "replace")
    version = version_of(out) if done.returncode == 0 else None
    if version is None:
        said = " ".join(out.split())[:200] or "nothing"
        return Refusal(REFUSE_NO_VERSION.format(
            why=f"`muse --version` ended {done.returncode} and said {said}"))
    if version < MIN_VERSION:
        return Refusal(REFUSE_OLD.format(version=".".join(map(str, version))))
    return None


def refusal(words: Sequence[str], env: Mapping[str, str], cwd: str) -> Refusal | None:
    """Why the host doesn't start Muse for `words`: Windows, an untried system, a flag
    the host sets or that fights it, or a Muse too old or whose version can't be read.
    Only the last starts a process, `muse --version`."""
    if sys.platform == "win32":
        return Refusal(REFUSE_WINDOWS)
    if sys.platform not in SEEN_ON:
        return Refusal(REFUSE_SYSTEM.format(system=SYSTEM_NAMES.get(sys.platform,
                                                                    sys.platform)))
    found = flag_refusal(words)
    if found is not None:
        return found
    return version_refusal(words[0], env, cwd)


def say_first() -> str:
    """What the host prints before Muse's window opens, for the person alone."""
    return SAY_FIRST


# -- the launch ------------------------------------------------------------------------------

def window_argv(words: Sequence[str], start) -> list[str]:
    """The window's command line: Muse's own words with turns' hook file for this launch
    right after the program, which holds the start hook alone and keeps the person's
    hooks. `start` is the host's `Start`. Raises `HookUnplaced` where placing it would
    lose a hook of the person's."""
    from ..acp.muse import place
    from ..acp.profiles import HookLaunch
    from ..hooks.wire import envelope

    commands: tuple = ()
    if start.text:
        from moxi.files import atomic_write

        path = Path(start.hooks_dir) / START_FILE
        atomic_write(path, envelope("SessionStart", start.text) + "\n", mode=0o600)
        cat = shutil.which("cat", path=start.env.get("PATH")) or "cat"
        commands = (("SessionStart", f"{shlex.quote(cat)} {shlex.quote(str(path))}",
                     HOOK_TIMEOUT_S),)
    flags = place(HookLaunch(start.env, start.hooks_dir, commands, start.cwd))
    return [words[0], *flags, *words[1:]]


def lock_path(socket: str) -> str:
    """No leader, so no lock: kept so the host's leader steps read alike."""
    return socket + ".lock"


def read_lock(_path: str) -> int | None:
    return None


def is_leader(_cmdline: Sequence[str] | None) -> bool:
    return False


def leader_up(_socket: str) -> bool:
    return True


def outcome(stop_reason: str | None) -> str:
    """A turn's outcome from the `terminal` of Muse's record."""
    return {"cancelled": "aborted", "interrupted": "aborted", "aborted": "aborted",
            "failed": "error", "error": "error"}.get(stop_reason or "", "answer")


# -- Muse's files ------------------------------------------------------------------------------

def data_root(env: Mapping[str, str]) -> Path:
    data = env.get("XDG_DATA_HOME")
    home = env.get("HOME") or env.get("USERPROFILE") or str(Path.home())
    return (Path(data).expanduser() if data else Path(home) / ".local" / "share") / "muse"


def registry_dir(env: Mapping[str, str]) -> Path:
    """The folder with one file for each open session."""
    return data_root(env) / "runtime" / "muse" / "sessions"


def sessions_root(env: Mapping[str, str]) -> Path:
    named = env.get("MUSE_SESSIONS_DIR")
    return Path(named).expanduser() if named else data_root(env) / "sessions"


def record_path(env: Mapping[str, str], session_id: str) -> Path | None:
    """The session's record, under the day it began; None when it isn't there."""
    for found in sorted(sessions_root(env).glob(f"*/*/*/{session_id}/session.jsonl")):
        return found
    return None


class Unreadable(Exception):
    """Muse's folder of open sessions doesn't read."""


def _hint_pid(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"pid=(\d+)", value.strip())
    return int(match.group(1)) if match else None


def open_sessions(env: Mapping[str, str]) \
        -> tuple[list[tuple[str, int, dict]], list[tuple[int | None, str]]]:
    """Each open session's (id, pid, file contents), and for each file that doesn't read as
    one the pid it names, if any, and what is wrong. Raises `Unreadable` for the folder."""
    found: list[tuple[str, int, dict]] = []
    unread: list[tuple[int | None, str]] = []
    try:
        paths = sorted(registry_dir(env).glob("*.json"))
    except OSError as exc:
        raise Unreadable(f"Muse's folder of open sessions can't be read: {exc}") from exc
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            unread.append((None, f"Muse's session file {path.name} can't be read: {exc}"))
            continue
        sid = data.get("session_id") if isinstance(data, dict) else None
        pid = _hint_pid(data.get("process_generation_hint")) if isinstance(data, dict) \
            else None
        if not isinstance(sid, str) or not sid or pid is None:
            unread.append((pid, f"Muse's session file {path.name} doesn't read as Moxi "
                                "knows it (a session id and its process)"))
            continue
        found.append((sid, pid, data))
    return found, unread


def _under(pid: int, top: int) -> bool:
    """Whether `pid` is `top` or runs under it."""
    from moxi import proc

    seen: set[int] = set()
    current: int | None = pid
    while current and current > 0 and current not in seen and len(seen) < 64:
        if current == top:
            return True
        seen.add(current)
        current = proc.parent(current)
    return False


def window_program(pid: int) -> list[str] | None:
    """The program file Muse's process `pid` runs, after its launcher script handed over."""
    try:
        import psutil

        return [psutil.Process(pid).exe()]
    except Exception:  # noqa: BLE001 -- gone, or not ours to read
        return None


# -- the record ------------------------------------------------------------------------------

@dataclass
class _Record:
    path: Path
    offset: int = 0
    partial: bytes = b""
    #: The run that started and hasn't ended.
    running: str | None = None
    bad: str | None = None
    read_once: bool = False


@dataclass
class Sent:
    """A text the host sent, and what Muse said of it."""

    ref: str
    text: str
    session_id: str
    message_id: str | None = None
    answered: bool = False
    refused: bool = False
    shown: bool = False
    word: threading.Event = field(default_factory=threading.Event)


def fit(text: str) -> str:
    """The text as Muse takes it: cut to `MESSAGE_LIMIT` bytes, with `CUT_LINE` last."""
    raw = text.encode("utf-8")
    if len(raw) <= MESSAGE_LIMIT:
        return text
    tail = ("\n\n" + CUT_LINE).encode("utf-8")
    head = raw[:MESSAGE_LIMIT - len(tail)].decode("utf-8", "ignore")
    return head + tail.decode("utf-8")


class Way:
    """Muse's way in: its session files, the record of the session the window shows, and
    `session-message send`. It calls the host's side as Grok's way does, and reads
    `side.window_pid`."""

    def __init__(self, side, *, program: str, socket: str, env: Mapping[str, str],
                 cwd: str, session_id: str):
        self.side = side
        self.env = dict(env)
        self.cwd = cwd
        self._lock = threading.RLock()
        self._closed = False
        self._started = False
        self._wake = threading.Event()
        #: The session the terminal shows; None before the first.
        self.current: str | None = None
        #: Muse's own process, as the session's file names it: the window's, or one under it.
        self._holder: int | None = None
        self._seen_ids: set[str] = set()
        self._records: dict[str, _Record] = {}
        self._sent: dict[str, Sent] = {}
        self._by_message: dict[str, str] = {}
        #: Each drained message: its id and its body.
        self._drained: dict[str, object] = {}
        #: What to tell the host's side once the lock is let go, in order.
        self._told: list[tuple[str, str, str | None, str | None]] = []

    @property
    def alive(self) -> bool:
        return self._started and not self._closed

    def start(self, *, timeout_s: float) -> None:
        """Start reading Muse's files; once only."""
        with self._lock:
            if self._started or self._closed:
                return
            self._started = True
        threading.Thread(target=self._watch, daemon=True,
                         name="turns-terminal-muse").start()

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self._wake.set()

    # -- asked by the host -----------------------------------------------------------------

    def check(self, *, deadline: float) -> tuple[str | NotNow, str]:
        """The session a text goes to now, or why none, with how many sessions the
        window holds open: `one` when one file names it and its record reads, else
        `unknown`."""
        found = self._look()
        if isinstance(found, NotNow):
            return found, "unknown"
        sid, eligible = found
        with self._lock:
            record = self._read_locked(sid)
            if record is None:
                return NotNow("no-session", "Muse hasn't written the record of the session "
                              "its terminal shows yet"), "unknown"
            if record.bad is not None:
                return NotNow("no-answer", record.bad), "unknown"
            if eligible not in (None, "message_capable"):
                return NotNow("tool-refused", f"Muse says the session takes no messages "
                              f"({eligible}): {SWITCHED_OFF}"), "one"
            if record.running is not None:
                return NotNow("turn-runs", "a turn runs in Muse's terminal"), "one"
            for sent in self._sent.values():
                if sent.session_id == sid and not sent.shown and not sent.refused \
                        and (not sent.answered or sent.message_id is not None):
                    return NotNow("turn-runs", "an earlier text from Moxi still waits in "
                                  "Muse's inbox"), "one"
        return sid, "one"

    def write(self, target: str, ref: str, text: str) -> Sent:
        """Send `text` to `target`; Muse's answer comes on a thread of its own."""
        sent = Sent(ref, fit(text), target)
        with self._lock:
            self._sent[ref] = sent
        threading.Thread(target=self._send, args=(sent,), daemon=True,
                         name="turns-terminal-muse-send").start()
        return sent

    def sent(self, ref: str) -> Sent | None:
        with self._lock:
            return self._sent.get(ref)

    # -- the session files ---------------------------------------------------------------------

    def _look(self) -> tuple[str, object] | NotNow:
        """The one session whose file names the window, and its eligibility; it is
        followed when it is a new one."""
        window = self.side.window_pid
        if not window:
            return NotNow("no-session", "Muse's terminal isn't open yet")
        try:
            listed, unread = open_sessions(self.env)
        except Unreadable as exc:
            return NotNow("which-session", str(exc))
        mine = [(sid, pid, data) for sid, pid, data in listed if _under(pid, window)]
        for pid, why in unread:
            # One that names no process could be this window's, when no other file is.
            if _under(pid, window) if pid is not None else not mine:
                return NotNow("which-session", why)
        if not mine:
            return NotNow("no-session", "Muse's terminal shows no session Moxi can put a "
                          "text into yet: its sign-in, trust or start screen may be up")
        if len(mine) > 1:
            return NotNow("which-session", "more than one of Muse's session files names its "
                          "terminal (" + ", ".join(sorted(sid for sid, _, _ in mine))
                          + "), so it isn't certain which one it shows")
        sid, pid, data = mine[0]
        with self._lock:
            self._holder = pid
        self._follow(sid)
        return sid, data.get("target_eligibility")

    def _follow(self, sid: str) -> None:
        with self._lock:
            if sid == self.current:
                return
            first = self.current is None
            source = "startup" if first else "resume" if sid in self._seen_ids else "clear"
            self.current = sid
            self._seen_ids.add(sid)
        log.info("the terminal shows session %s (%s)", sid, source)
        self.side.on_session(sid, source)

    def _read_locked(self, sid: str) -> _Record | None:
        """Read the new lines of the session's record; None when there is none yet."""
        record = self._records.get(sid)
        if record is None:
            path = record_path(self.env, sid)
            if path is None:
                return None
            record = self._records[sid] = _Record(path)
        try:
            with open(record.path, "rb") as fh:
                fh.seek(record.offset)
                chunk = fh.read()
        except OSError as exc:
            record.bad = f"Muse's record of session {sid} can't be read: {exc}"
            return record
        record.offset += len(chunk)
        lines = (record.partial + chunk).split(b"\n")
        record.partial = lines.pop()
        quiet = not record.read_once
        record.read_once = True
        for line in lines:
            if line.strip():
                self._line(sid, record, line, quiet=quiet)
        if quiet and record.running is not None:
            self._told.append(("started", sid, record.running, None))
        return record

    def _line(self, sid: str, record: _Record, line: bytes, *, quiet: bool) -> None:
        try:
            item = json.loads(line)
        except ValueError:
            record.bad = f"Muse's record of session {sid} has a line that doesn't read"
            return
        if not isinstance(item, dict) or item.get("payload_type") != "runtime.session":
            return
        payload = item.get("payload")
        if not isinstance(payload, dict) or payload.get("kind") != "run":
            return
        event = payload.get("event")
        kind = event.get("kind") if isinstance(event, dict) else None
        run_id = payload.get("run_id") if isinstance(payload.get("run_id"), str) else None
        if kind == "started":
            record.running = run_id or "run"
            if not quiet:
                self._told.append(("started", sid, run_id, None))
        elif kind == "terminal":
            was, record.running = record.running, None
            if not quiet and was is not None:
                ended = event.get("terminal")
                self._told.append(("ended", sid, run_id or was,
                                   ended if isinstance(ended, str) else None))
        elif kind == "inbox_item_drained":
            snapshot = event.get("delivery_snapshot")
            source = snapshot.get("source") if isinstance(snapshot, dict) else None
            mid = source.get("message_id") if isinstance(source, dict) else None
            if isinstance(mid, str):
                self._drained[mid] = snapshot.get("body")
                self._match_locked(mid)

    def _match_locked(self, mid: str) -> None:
        ref = self._by_message.get(mid)
        sent = self._sent.get(ref) if ref is not None else None
        if sent is None or sent.shown or sent.refused or mid not in self._drained:
            return
        body = self._drained[mid]
        if isinstance(body, str) and body != sent.text:
            return
        sent.shown = True
        self._told.append(("shown", sent.session_id, sent.ref, None))

    # -- the send -------------------------------------------------------------------------

    def _send(self, sent: Sent) -> None:
        from moxi import proc

        with self._lock:
            holder = self._holder
        program = window_program(holder) if holder else None
        try:
            if program is None:
                log.info("Muse's program file can't be read; ref %s was not sent", sent.ref)
                return
            env = {k: v for k, v in self.env.items() if k != API_KEY}
            try:
                done = proc.run([*program, "session-message", "send", "--target",
                                 sent.session_id, "--json"], timeout_s=SEND_WAIT_S,
                                stdin_data=sent.text.encode("utf-8"), env=env, cwd=self.cwd)
            except (OSError, subprocess.SubprocessError) as exc:
                log.info("the send of ref %s didn't run: %s", sent.ref, exc)
                return
            self._answer(sent, done)
        finally:
            with self._lock:
                sent.answered = True
            sent.word.set()
            self._wake.set()

    def _answer(self, sent: Sent, done) -> None:
        def text(raw) -> str:
            return raw if isinstance(raw, str) else (raw or b"").decode("utf-8", "replace")

        out, err = text(done.stdout), text(done.stderr)
        try:
            answer = json.loads(out.strip().splitlines()[0]) if out.strip() else None
        except ValueError:
            answer = None
        status = answer.get("status") if isinstance(answer, dict) else None
        mid = answer.get("message_id") if isinstance(answer, dict) else None
        if status == "accepted" and isinstance(mid, str) and mid:
            with self._lock:
                sent.message_id = mid
                self._by_message[mid] = sent.ref
                self._match_locked(mid)
            log.info("Muse accepted ref %s as message %s", sent.ref, mid)
            self._tell()
            return
        if status in (None, "accepted") and done.returncode == 0:
            log.info("Muse's answer to the send of ref %s didn't read: %s", sent.ref,
                     out[:200])
            return
        words = " ".join(err.split()) or "Muse refused the message"
        if status:
            words = f"{words} ({status}" + (f", {answer.get('error_code')})"
                                            if answer.get("error_code") else ")")
        if status not in ("target_gone",) and "disabled" in (out + err).lower():
            words = f"{words}. {SWITCHED_OFF}"
        with self._lock:
            sent.refused = True
        self.side.on_tool_refused(sent.ref, words)

    # -- the reading thread ------------------------------------------------------------------

    def _watch(self) -> None:
        while True:
            with self._lock:
                if self._closed:
                    return
            try:
                found = self._look()
                with self._lock:
                    sids = {sent.session_id for sent in self._sent.values()
                            if not sent.shown and not sent.refused}
                    if not isinstance(found, NotNow):
                        sids.add(found[0])
                    for sid in sorted(sids):
                        self._read_locked(sid)
                self._tell()
            except Exception:  # noqa: BLE001 -- one bad read stops nothing
                log.exception("Muse's files could not be read")
            self._wake.wait(POLL_S)
            self._wake.clear()

    def _tell(self) -> None:
        with self._lock:
            told, self._told = self._told, []
        for kind, sid, value, extra in told:
            if kind == "started":
                self.side.on_turn_started(sid, value)
            elif kind == "ended":
                self.side.on_turn_ended(sid, value, extra)
            elif kind == "shown":
                self.side.on_shown(value)


__all__ = [
    "FIGHTING_FLAGS", "HARNESS", "HAS_LEADER", "HOST_SETTINGS", "MESSAGE_LIMIT",
    "MIN_VERSION", "NotNow", "Refusal", "SAY_FIRST", "SEEN_ON", "SUBCOMMANDS", "Sent",
    "TITLE", "Unreadable", "Way", "fit", "flag_refusal", "is_leader", "leader_up",
    "lock_path", "open_sessions", "outcome", "read_lock", "record_path", "refusal",
    "registry_dir", "say_first", "version_of", "version_refusal", "window_argv",
    "window_program",
]
