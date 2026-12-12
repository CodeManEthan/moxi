"""The timer: one owner for "this session's cache reaches age T".

**The timer decides only when to ask. The subscriber decides whether to act, on
its own reads. A timer that asks early, late, twice or not at all can waste a run or miss
one, and cannot cause an act.**

A subscription is a table of these fields:

    name          the subscriber's name, in the timer log (letters, digits, `.`, `_`, `-`)
    at            seconds relative to the session's expiry on its clock; -900 is fifteen
                  minutes before, 0 is the expiry itself
    until         optional, also relative to the expiry: no ask at or after it
    every         optional, seconds between repeat asks while the age stays in [at, until)
    requires_env  optional table: variables the session's process must carry, each a value
                  it must equal or "*" for any value that is not empty
    run           the argv to start; `{session}` and `{pid}` in an argument are replaced by
                  the session's id and its process id. No shell, so nothing else expands

Subscriptions come from two places:

1. **Modules**, by an entry point in group `moxi.cache.timers` whose target is a
   stdlib-only module holding a `TIMERS` tuple of such tables. A module's `run[0]` is one of
   its own console scripts by bare name, resolved by `moxi.paths.script` in the
   environment the watcher runs in.
2. **The user's cache config**, `[[timer.subscriber]]` tables, for a tool outside Moxi's
   environment. Their `run[0]` is an absolute path, with no `~`.

Each subscription is checked by `load`. One whose fields do not hold, or whose resolved
`run[0]` is not an executable file, is refused, and the others are kept. Two refusals hold
on Windows only:

- A subscription with `requires_env`, since `requires_env` is checked against the
  environment a session's process started with, and Windows shows only its current one
  (`env_checkable`): "Windows shows only a process's current environment, not the one it
  started with".
- One whose resolved `run[0]` is a `.cmd` or `.bat` file (`windows_batch`), since Windows
  runs a batch file through cmd.exe, which reads `&`, `|`, `%`, `^` and other characters
  in its words, so a word of `run` would reach a shell the subscription did not name. The
  check judges the name Windows opens: trailing spaces and dots are removed from its last
  part, then its ending is compared without case. A subscriber that wants cmd.exe names
  its full path as `run[0]`, then `/c` and the batch file.

**RULE: the watcher and `moxi cache timers`/`doctor` judge a subscription by the same
check (`load`). The config tables and files `run[0]` names are read as they are now. The
CLI reads installed entry points when asked; the watcher sees an install at the next tick
and an in-place `entry_points.txt` edit within 300 seconds.** So the watcher runs `load`
on every tick, and the CLI runs it when asked. A refusal lasts only while its cause does:
a `run[0]` that becomes executable (a venv rebuilt mid-sync), a module installed or
removed, or a config table changed is taken up at the next tick, and what `timers` and
`doctor` list is what the watcher runs. Each refusal gets one log line when it first
appears, not one per tick.
One input is not re-read: a module's `TIMERS` target already imported in the watcher's
process keeps the tables it had when imported, as the rest of the watcher's code does, so
an upgrade that changes them is read when the watcher restarts. The entry points are read
through `moxi.modules.extensions`, which reads every installed distribution's metadata, so
a tick reads them again only when an install could have changed them: when `sys.path`, the
metadata directories on it or their modification times differ from the last read's, and
at least every five minutes.

**How it fires.** At each tick the watcher hands the timer the clock records it wrote. For
each live session whose record has a last request and a lifetime, the timer compares the
session's age with each subscription. On the first tick at or past `at`, then each
`every` after the last ask, until `until`, it first checks that the session's process is
still the one Claude listed: `moxi.proc.alive` of the record's `pid` and
`process_started`. A record with no `process_started` (null, or one an older watcher
wrote), a process that has ended, or a pid another process has since, starts no ask; the
watcher's log names it once, and `moxi cache timers` shows it. Then it checks
`requires_env` against the environment the session's process started with
(`moxi.proc.process_env`) and starts `run` through `moxi.proc.spawn(..., detached=True)`,
on every system: a session of its own on Linux and macOS, a process outside any job the
watcher runs in on Windows, stdin on the null device, and its stdout and stderr in a file
of its own (below). It does not wait. The started process outlives the watcher: a stop or
restart of the watcher's unit ends the watcher only (systemd's `KillMode=process`, the
launch agent's `AbandonProcessGroup`, and on Windows the ask runs outside the gate's job),
and the asks it started keep running.

**What it says it asks.** `Timer.asking(session, pid)` gives the sorted names of the loaded
subscriptions whose `requires_env` the session's process meets (one without `requires_env`
is met), or None before the timer's first `reload`. On Windows the subscriptions with
`requires_env` are refused, so it gives the unconditional ones. The watcher writes it into each clock
record as `asks` (`records`). The environment is read only while a loaded subscription has
a `requires_env`, so an install with none reads no process. A read is kept per `(session,
pid)` while the session stays in the live list, since it is the environment the process
started with, and the tick's `requires_env` check uses the same kept read. A read that
gives None is not kept and is made again at the next tick. So the cost is one environment
read per live session per watcher life, and one per tick for a session whose environment
can't be read (another user's process, or one that has ended).

It stops asking a session when its clock moves (a new request, which opens a new window), when the
session leaves the live list, or when `until` passes. It keeps no memory across a restart:
after one it asks on the next tick inside a window, and not for a crossing whose window has
closed. A tick on which the live list could not be read changes nothing.

**The timer log**, `STATE/cache/timer.jsonl`: one line per ask, written when the ask's
outcome is known, which is when the started process exits (reaped at a later tick,
without waiting), when it could not be started, or when the watcher stops while it still
runs (`exit` null). Each line holds `at` (when it was asked), `subscriber`, `source`,
`session`, `pid`, `age` (seconds since the last request, at the ask), `last_request`,
`child` (the started process's id), `exit` (its exit status; minus a signal's number when
a signal ended it), `ended`, `error` (why it could not be started, or why there is no
status), and `output` (the file holding the ask's output, or null). Every ask's line
carries its real exit status (`moxi.proc.status`). Past `LOG_LIMIT` bytes the log moves to
`timer.jsonl.1`, replacing the one before. The log is created 0600 in cache's state
directory, made private (`moxi.files.private_dir`) before the first write.

**How an ask ends**, and what each end writes:

- *not started* (its start failed): its line, with why, in the timer log and the watcher's
  log;
- *reaped* (the watcher saw it exit): its line with its exit status; then, when its file
  is not empty, the file's tail in the watcher's log (below);
- *pending at a clean stop* (`close`, from the watcher's cleanup, while it still runs):
  its line with `exit` null, naming its file;
- *left at a forced stop* (the watcher ended with no cleanup: the Windows unit's stop, or
  a crash): no line. Its own file, made at its start and named for its start time, its
  number and its subscriber, is its record and holds its output once it ends. The next
  watcher neither adopts nor logs it.

**An ask's output**, `STATE/cache/asks/<at in ms>-<n>-<subscriber>.log`: every ask writes
its stdout and stderr to a file of its own, made before the ask runs, `<n>` counting the
asks this watcher has started, so two asks never share one. Three bounds hold the
directory small:

- When the ask is reaped, an empty file is deleted and its line's `output` is null, so
  only asks that wrote something keep a file; a file past `ASK_OUTPUT_LIMIT` (256 KiB)
  keeps its last 256 KiB.
- Before each ask, the oldest files past the newest `ASK_FILES_KEPT - 1` are deleted, so
  with the new one `ASK_FILES_KEPT` (32) are kept. A file whose ask is still pending is
  never deleted, so while more than 31 asks run at once more files are kept. A file an
  earlier watcher's ask left counts like a finished one. A delete that fails (on Windows,
  a file an ask from before a watcher restart still holds open) is left and tried again
  at the next ask.
- A running ask's file is not capped while it runs.

An ask still running when the watcher stops keeps its file, and its line names it. An ask
that could not be started has its file deleted and `output` null.

**The tail copy.** When the watcher reaps an ask whose file is not empty, after the exit
is logged and the file cut, it copies the file's last `TAIL_BYTES` (4 KiB) into its own log,
cut forward to a whole line, each line prefixed with the subscriber's name and the session
id, then one line naming the file and how many bytes it left out. Bytes that are not UTF-8
are replaced. So the watcher's log is the one place to read an ask on every system: the
systemd journal, the launch agent's log file, the core gate's `watch.log`, or stderr in
the foreground. The timer copies what a subscriber wrote and does not judge it: a
subscriber writes for an act, the start of a block and a fault, and nothing when it has
nothing to do, so that log carries what a person should read.
"""

from __future__ import annotations

import json
import logging
import math
import ntpath
import os
import re
import sys
import time
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

from moxi import modules as _modules
from moxi import proc as _proc
from moxi.files import atomic_write, private_dir
from moxi.paths import Layout, script

from .settings import MODULE

log = logging.getLogger("moxi.cache")

#: The entry point group a module's subscriptions are declared in.
GROUP = "moxi.cache.timers"
#: The attribute of the entry point's module that holds its subscriptions.
ATTRIBUTE = "TIMERS"
#: The config key of the user's own subscriptions, `[[timer.subscriber]]`.
CONFIG_KEY = "timer.subscriber"
#: Where a subscription comes from: the user's config, or a module (`module <name>`).
CONFIG = "config"

#: The fields a subscription may hold, and the ones it must.
FIELDS = ("name", "at", "until", "every", "requires_env", "run")
REQUIRED = ("name", "at", "run")
#: The slots `run` may hold.
SESSION_SLOT, PID_SLOT = "{session}", "{pid}"
#: `requires_env`'s value for "carries the variable, with any value that is not empty".
ANY = "*"

NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ENV_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

#: The timer log's name under cache's state directory, and the size at which it moves.
LOG_NAME = "timer.jsonl"
LOG_LIMIT = 4 * 1024 * 1024
#: The log's format version.
LOG_VERSION = 1

#: Where asks' output files go, under cache's state directory beside the log; how much of
#: an ended ask's file is kept; how many files are kept (with the new one); and how much
#: of a reaped ask's file is copied into the watcher's log.
ASKS_DIR = "asks"
ASK_OUTPUT_LIMIT = 256 * 1024
ASK_FILES_KEPT = 32
TAIL_BYTES = 4 * 1024

#: Why a subscription with `requires_env` is refused where `env_checkable` is false.
ENV_REFUSAL = ("Windows shows only a process's current environment, not the one it "
               "started with")
#: Why a Windows subscription whose `run[0]` is a batch file is refused.
BATCH_REFUSAL = ("cmd.exe would read this batch file's arguments: name an .exe, or name "
                 "cmd.exe itself as run[0]")
#: The endings Windows runs through cmd.exe.
BATCH_ENDINGS = (".cmd", ".bat")
_ASK_FILE_RE = re.compile(r"(\d+)-(\d+)-[A-Za-z0-9._-]+\.log")

#: Two reads of a session's last request this close are the same clock. The watcher
#: computes a last request as `read_at - age`, which can differ from one read to the next
#: by a rounding error.
SAME_CLOCK = 1.0


def log_path(env=None) -> Path:
    """`STATE/cache/timer.jsonl`."""
    return Layout(MODULE).state_dir(env) / LOG_NAME


# --- subscriptions --------------------------------------------------------------------------

@dataclass(frozen=True)
class Subscription:
    """One checked subscription. `run` is as written; `argv0` is `run[0]` resolved."""

    name: str
    source: str
    at: float
    run: tuple[str, ...]
    argv0: str
    until: float | None = None
    every: float | None = None
    requires_env: tuple[tuple[str, str], ...] = ()

    def argv(self, session: str, pid: int) -> list[str]:
        """The argv to start for one session: `run` with its slots filled."""
        return [self.argv0] + [arg.replace(SESSION_SLOT, session).replace(PID_SLOT, str(pid))
                               for arg in self.run[1:]]

    def opens(self, last_request: float, ttl: float) -> float:
        """When the window opens on a clock."""
        return last_request + ttl + self.at

    def closes(self, last_request: float, ttl: float) -> float | None:
        """When the window closes on a clock, or None when it never does."""
        return None if self.until is None else last_request + ttl + self.until

    def as_dict(self) -> dict:
        return {"name": self.name, "source": self.source, "at": self.at,
                "until": self.until, "every": self.every,
                "requires_env": dict(self.requires_env), "run": list(self.run),
                "argv0": self.argv0}


@dataclass(frozen=True)
class Refusal:
    """A subscription the timer will not run, and why."""

    name: str | None
    source: str
    reason: str

    def label(self) -> str:
        return f"{self.name or '(unnamed)'} ({self.source})"

    def as_dict(self) -> dict:
        return {"name": self.name, "source": self.source, "reason": self.reason}


class _Refused(Exception):
    pass


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise _Refused(f"{what} is {value!r}, not a number of seconds")
    return float(value)


def _executable(path: str) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


def resolve_config_argv0(argv0: str) -> str:
    """A config subscription's `run[0]`: an absolute path to an executable file."""
    if argv0.startswith("~"):
        raise _Refused(f"run[0] {argv0!r} starts with ~, which nothing expands: write the "
                       "absolute path")
    if not os.path.isabs(argv0):
        raise _Refused(f"run[0] {argv0!r} is not an absolute path")
    if not _executable(argv0):
        raise _Refused(f"run[0] {argv0} is not an executable file")
    return argv0


def module_argv0_resolver(scripts: Iterable[str],
                          find: Callable[[str], Path] | None = None) -> Callable[[str], str]:
    """A module subscription's `run[0]` rule: a bare name, one of the module's own console
    scripts (`scripts`), resolved by `moxi.paths.script` to an executable file."""
    own = frozenset(scripts)
    find = find or script

    def resolve(argv0: str) -> str:
        if not argv0 or "/" in argv0 or argv0 in (".", ".."):
            raise _Refused(f"run[0] {argv0!r} is not a console script's bare name")
        if argv0 not in own:
            raise _Refused(f"run[0] {argv0!r} is not one of the module's own console "
                           f"scripts ({', '.join(sorted(own)) or 'it declares none'})")
        try:
            path = str(find(argv0))
        except FileNotFoundError as exc:
            raise _Refused(str(exc)) from None
        if not _executable(path):
            raise _Refused(f"run[0] {argv0} resolves to {path}, which is not an "
                           "executable file")
        return path

    return resolve


def windows_batch(path: str) -> bool:
    """Whether Windows runs the file `path` names as a batch file, through cmd.exe: its last
    part, with the trailing spaces and dots Windows removes when it opens a file removed,
    ends `.cmd` or `.bat` in any case. Judged by Windows' rules on every system."""
    return ntpath.basename(path).rstrip(" .").lower().endswith(BATCH_ENDINGS)


def check(raw, *, source: str, resolve: Callable[[str], str]) -> Subscription | Refusal:
    """One subscription as written, checked. `resolve` turns `run[0]` into the path to
    start, or refuses it (the rule differs between a module's and the config's). On
    Windows a subscription with `requires_env`, or whose resolved `run[0]` is a batch
    file, is refused (the module doc)."""
    name = raw.get("name") if isinstance(raw, Mapping) else None
    name = name if isinstance(name, str) else None
    try:
        if not isinstance(raw, Mapping):
            raise _Refused(f"is a {type(raw).__name__}, not a table")
        unknown = sorted(set(map(str, raw)) - set(FIELDS))
        if unknown:
            raise _Refused(f"has fields a subscription does not take ({', '.join(unknown)}); "
                           f"it takes {', '.join(FIELDS)}")
        missing = [f for f in REQUIRED if f not in raw]
        if missing:
            raise _Refused(f"lacks {', '.join(missing)}")
        if name is None or not NAME_RE.fullmatch(name):
            raise _Refused(f"name {raw.get('name')!r} is not 1 to 64 letters, digits, "
                           "'.', '_' or '-'")
        at = _number(raw["at"], "at")
        until = _number(raw["until"], "until") if "until" in raw else None
        if until is not None and until <= at:
            raise _Refused(f"until ({until:g}) is not after at ({at:g}), so it never asks")
        every = _number(raw["every"], "every") if "every" in raw else None
        if every is not None and every <= 0:
            raise _Refused(f"every ({every:g}) is not a positive number of seconds")
        env = raw.get("requires_env", {})
        if not isinstance(env, Mapping):
            raise _Refused("requires_env is not a table of variable names")
        pairs = []
        for var, value in env.items():
            if not isinstance(var, str) or not ENV_NAME_RE.fullmatch(var):
                raise _Refused(f"requires_env names {var!r}, which is not a variable name")
            if not isinstance(value, str) or "\0" in value:
                raise _Refused(f"requires_env's {var} is {value!r}, not a string "
                               f"(a value, or {ANY!r} for any)")
            pairs.append((var, value))
        if pairs and not env_checkable():
            raise _Refused(ENV_REFUSAL)
        run = raw["run"]
        if not isinstance(run, (list, tuple)) or not run \
                or not all(isinstance(a, str) and "\0" not in a for a in run):
            raise _Refused("run is not a list of strings with run[0] the program")
        argv0 = resolve(run[0])
        if sys.platform == "win32" and windows_batch(argv0):
            raise _Refused(BATCH_REFUSAL)
    except _Refused as exc:
        return Refusal(name, source, str(exc))
    return Subscription(name=name, source=source, at=at, run=tuple(run), argv0=argv0,
                        until=until, every=every, requires_env=tuple(sorted(pairs)))


def from_config(entries) -> list[Subscription | Refusal]:
    """The user's `[[timer.subscriber]]` tables, each checked."""
    if not isinstance(entries, list):
        return [Refusal(None, CONFIG, f"{CONFIG_KEY} is not a list of tables")]
    return [check(raw, source=CONFIG, resolve=resolve_config_argv0) for raw in entries]


def _console_scripts(distribution: str) -> list[str]:
    """The console scripts of distribution `distribution`, as `importlib.metadata` reads
    them: the first distribution of that name on `sys.path`, which is the one
    `moxi.modules.extensions` reads. An empty list when it can't be read."""
    try:
        dist = metadata.distribution(distribution)
        return [s.name for s in dist.entry_points if s.group == "console_scripts"]
    except Exception:  # noqa: BLE001 -- a distribution that can't be read declares none
        return []


#: How long after a change the install state is not trusted to show the next one: a file
#: system's clock may give two changes this close the same modification time.
_SETTLE_S = 5.0
#: How long a read of `GROUP` is kept at most, whatever the install state.
_KEEP_S = 300.0
#: The last read of `GROUP`: the install state it was read at, when, and the entries.
_read: tuple[tuple, int, list[_modules.Extension]] | None = None


def _install_state() -> tuple[tuple, int]:
    """What installing, upgrading or removing a distribution changes: `sys.path`, the
    metadata directories (`*.dist-info`, `*.egg-info`) in each directory on it and their
    modification times, and the modification time of an entry that is not a directory.
    Returns that state and the newest modification time in it."""
    state: list[tuple] = []
    newest = 0
    for entry in sys.path:
        where = entry or "."
        try:
            with os.scandir(where) as listing:
                found = [(child.name, child.path) for child in listing
                         if child.name.endswith((".dist-info", ".egg-info"))]
            stamps = tuple(sorted((name, os.stat(path).st_mtime_ns) for name, path in found))
            newest = max([newest, *(stamp for _, stamp in stamps)])
        except OSError:
            try:
                stamps = os.stat(where).st_mtime_ns
                newest = max(newest, stamps)
            except OSError:
                stamps = None
        state.append((entry, stamps))
    return tuple(state), newest


def _group() -> list[_modules.Extension]:
    """`moxi.modules.extensions(GROUP)`, read again when the install state has changed
    since the last read, when the last read was within `_SETTLE_S` of a change, or when
    it is `_KEEP_S` old. Reading the group reads every distribution's metadata, which
    costs far more than a watcher's tick should; the install state is a directory
    listing and a stat per distribution."""
    global _read
    state, newest = _install_state()
    now = time.time_ns()
    if _read is not None and _read[0] == state and now - _read[1] < _KEEP_S * 1e9:
        return _read[2]
    entries = _modules.extensions(GROUP)
    _read = (state, now, entries) if now - newest >= _SETTLE_S * 1e9 else None
    return entries


def from_modules(entries: Iterable | None = None,
                 find: Callable[[str], Path] | None = None, *,
                 scripts: Callable[[str], Iterable[str]] | None = None
                 ) -> list[Subscription | Refusal]:
    """Every subscription the installed modules declare, each checked. `entries` are the
    group's `moxi.modules.Extension`s, read by default; `scripts` gives a distribution's
    console scripts, read from its metadata by default. An entry that does not load, or
    holds no `TIMERS` tuple, is one refusal named by the entry."""
    if entries is None:
        entries = _group()
    scripts = scripts or _console_scripts
    out: list[Subscription | Refusal] = []
    for entry in sorted(entries, key=lambda e: (e.name, e.target)):
        source = f"module {entry.name}"
        try:
            target = entry.load()
        except Exception as exc:  # noqa: BLE001 -- any plugin load failure becomes a refusal
            cause = exc.__cause__ if isinstance(exc, _modules.ExtensionError) else exc
            out.append(Refusal(None, source, f"entry point {entry.target} does not load "
                                             f"({type(cause).__name__}: {cause})"))
            continue
        timers = getattr(target, ATTRIBUTE, None)
        if not isinstance(timers, (tuple, list)):
            out.append(Refusal(None, source, f"entry point {entry.target} holds no "
                                             f"{ATTRIBUTE} tuple"))
            continue
        resolve = module_argv0_resolver(scripts(entry.distribution), find)
        out.extend(check(raw, source=source, resolve=resolve) for raw in timers)
    return out


@dataclass(frozen=True)
class Loaded:
    """The subscriptions that run, and the ones refused."""

    subscriptions: tuple[Subscription, ...] = ()
    refused: tuple[Refusal, ...] = ()


def combine(checked: Iterable[Subscription | Refusal]) -> Loaded:
    """Split checked subscriptions into those that run and those refused. A name already
    taken by an earlier subscription is refused, so each name in the log is one
    subscriber."""
    subs: list[Subscription] = []
    refused: list[Refusal] = []
    taken: dict[str, str] = {}
    for item in checked:
        if isinstance(item, Refusal):
            refused.append(item)
        elif item.name in taken:
            refused.append(Refusal(item.name, item.source,
                                   f"the name is already taken by a subscription from "
                                   f"{taken[item.name]}"))
        else:
            taken[item.name] = item.source
            subs.append(item)
    return Loaded(tuple(subs), tuple(refused))


def load(config_entries, *, modules: Iterable[Subscription | Refusal] | None = None
         ) -> Loaded:
    """Every subscription, checked: the modules' first, then the config's. The one check
    the watcher's timer runs at each tick and `moxi cache timers` and `doctor` run when
    asked (the module doc's RULE)."""
    if modules is None:
        modules = from_modules()
    return combine([*modules, *from_config(config_entries)])


# --- the process's environment -----------------------------------------------------------

def read_process_env(pid: int) -> dict[str, str] | None:
    """A process's environment, or None when it cannot be read: for a process that is
    gone or another user's (`moxi.proc.process_env`). Linux and macOS read the one it
    started with; Windows reads its current one, so a subscription with `requires_env`
    is refused there at load (`env_checkable`) and this is not asked."""
    return _proc.process_env(pid)


def env_checkable() -> bool:
    """Whether a process's environment as it started can be read on this system, so a
    subscription's `requires_env` can be checked: True on Linux and macOS, False on
    Windows, which shows only a process's current environment.

    It asks the platform, not a process, so it costs no read. Where it is False, a
    subscription with `requires_env` is refused at load (`check`).
    """
    return sys.platform.startswith("linux") or sys.platform == "darwin"


def env_met(sub: Subscription, env: Mapping[str, str] | None) -> bool:
    """Whether a process's environment carries what `requires_env` asks."""
    if not sub.requires_env:
        return True
    if env is None:
        return False
    for var, want in sub.requires_env:
        have = env.get(var)
        if have is None or (want == ANY and have == "") or (want != ANY and have != want):
            return False
    return True


#: `missing_env`'s one entry where the process's environment can't be read.
ENV_UNREAD = "the process's environment cannot be read"


def missing_env(sub: Subscription, env: Mapping[str, str] | None) -> list[str]:
    """The `requires_env` entries a process's environment does not meet, in words; only
    `ENV_UNREAD` where the environment can't be read."""
    if env is None:
        return [ENV_UNREAD]
    out = []
    for var, want in sub.requires_env:
        have = env.get(var)
        if have is None or (want == ANY and have == "") or (want != ANY and have != want):
            out.append(f"{var}={want}" if want != ANY else f"{var} set")
    return out


# --- the log -------------------------------------------------------------------------------

def append_log(path: Path, entry: dict, limit: int = LOG_LIMIT) -> None:
    """Append one line, to a file created 0600 in a private directory. Past `limit` bytes
    the log first moves to `<name>.1`."""
    private_dir(path.parent)
    try:
        if path.stat().st_size >= limit:
            os.replace(path, path.with_name(path.name + ".1"))
    except FileNotFoundError:
        pass
    data = (json.dumps(entry) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0),
                 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def read_log(path: Path, tail: int = 256 * 1024) -> list[dict]:
    """The log's last lines that parse, oldest first (at most `tail` bytes of it)."""
    try:
        with open(path, "rb") as fh:
            size = fh.seek(0, os.SEEK_END)
            fh.seek(max(0, size - tail))
            data = fh.read()
    except OSError:
        return []
    lines = data.split(b"\n")
    if len(data) == tail and lines:
        lines = lines[1:]                 # the first line may be cut
    out = []
    for raw in lines:
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if isinstance(entry, dict):
            out.append(entry)
    return out


# --- firing ----------------------------------------------------------------------------------

@dataclass
class Track:
    """What the timer holds of one subscription for one session: the clock it is asking
    on, and when it last asked on it."""

    last_request: float
    asked_at: float | None = None


@dataclass
class Pending:
    """A started process not yet reaped, and its log line so far."""

    proc: Detached
    entry: dict = field(default_factory=dict)


class Detached:
    """An ask started by `moxi.proc.spawn(..., detached=True)`, which gives back a pid:
    `poll` reads how it ended through `moxi.proc.status`."""

    def __init__(self, pid: int):
        self.pid = pid

    def poll(self) -> int | None:
        """None while the process runs, else its exit status. Raises `LookupError` when
        `moxi.proc` holds no code for it: `status` already returned it, or the code was
        dropped past `moxi.proc`'s bound, which a reap at every tick never reaches."""
        return _proc.status(self.pid)


def spawn(argv: list[str], output: Path | None = None) -> Detached:
    """Start `argv` detached, so it outlives the watcher: `moxi.proc.spawn(...,
    detached=True)`, a session of its own on Linux and macOS and a process outside any job
    the watcher runs in on Windows. Its stdin is the null device and its stdout and stderr
    are appended to `output` (created 0600 before it runs; the null device when None). Its
    exit status is read by pid through `moxi.proc.status`."""
    return Detached(_proc.spawn(argv, detached=True, output=output))


def process_alive(pid: int, started: float) -> bool:
    """Whether the process `pid` that started at `started` (epoch seconds) still runs:
    `moxi.proc.alive`, so a pid another process has since never matches."""
    return _proc.alive(_proc.ProcId(pid, started))


def due(sub: Subscription, track: Track | None, rel: float, now: float) -> bool:
    """Whether a subscription asks now: inside its window and not asked since it should."""
    if rel < sub.at or (sub.until is not None and rel >= sub.until):
        return False
    if track is None or track.asked_at is None:
        return True
    return sub.every is not None and now - track.asked_at >= sub.every


def _clock(record: Mapping) -> tuple[float, float] | None:
    lr, ttl = record.get("last_request"), record.get("ttl")
    ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lr, ttl))
    return (float(lr), float(ttl)) if ok else None


class Timer:
    """The timer's state and its tick. The outside effects can be replaced for tests:
    `config_entries` (the user's tables now), `modules` (the modules' checked
    subscriptions now: a callable, run at each tick, or a fixed list), `process_env` (a
    process's environment), `alive` (whether a pid that started at a time still runs),
    `spawn` and `log_file`. `spawn` is called with the argv and the ask's output file as
    `output=`, and gives back an object with `pid` and `poll()`."""

    def __init__(self, *, config_entries: Callable[[], object] | None = None,
                 modules: Callable[[], Iterable[Subscription | Refusal]]
                 | Iterable[Subscription | Refusal] | None = None,
                 process_env: Callable[[int], Mapping[str, str] | None] = read_process_env,
                 alive: Callable[[int, float], bool] = process_alive,
                 spawn: Callable[..., Detached] = spawn,
                 log_file: Path | None = None, now: Callable[[], float] = time.time):
        self.config_entries = config_entries or (lambda: [])
        if modules is None:
            modules = from_modules
        if not callable(modules):
            fixed = list(modules)
            modules = lambda: fixed                               # noqa: E731
        self.modules = modules
        self.process_env = process_env
        self.alive = alive
        self.spawn = spawn
        self.log_file = log_path() if log_file is None else Path(log_file)
        self.asks_dir = self.log_file.parent / ASKS_DIR
        self.now = now
        self.loaded = Loaded()
        self._loaded_once = False
        self.tracks: dict[tuple[str, str], Track] = {}
        #: The environments read, kept by `(session, pid)` while the session is live.
        self.environs: dict[tuple[str, int], Mapping[str, str]] = {}
        #: The `(session, pid)` whose read gave None since the last tick ended.
        self._unread: set[tuple[str, int]] = set()
        self.pending: list[Pending] = []
        self.asked = 0
        #: Why each live session whose process can't be confirmed starts no ask, as last
        #: logged, by session id.
        self.unverified: dict[str, str] = {}

    # -- loading ----------------------------------------------------------------------------

    def reload(self) -> Loaded:
        """Check every subscription again, at each tick, by the check `moxi cache timers`
        and `doctor` run (`load`, at the inputs as they are now: the module doc's RULE).
        When the outcome differs from the last tick's, each refusal not refused before is
        logged once."""
        loaded = load(self.config_entries(), modules=self.modules())
        if self._loaded_once and loaded == self.loaded:
            return self.loaded
        before = set(self.loaded.refused)
        self._loaded_once = True
        self.loaded = loaded
        for refusal in loaded.refused:
            if refusal not in before:
                log.warning("timer: refused subscription %s: %s", refusal.label(),
                            refusal.reason)
        names = {s.name for s in self.loaded.subscriptions}
        self.tracks = {k: v for k, v in self.tracks.items() if k[0] in names}
        log.info("timer: %d subscription(s)%s", len(self.loaded.subscriptions),
                 f", {len(self.loaded.refused)} refused" if self.loaded.refused else "")
        return self.loaded

    # -- what it asks ------------------------------------------------------------------------

    def asking(self, session: str, pid: int) -> tuple[str, ...] | None:
        """The sorted names of the loaded subscriptions this session's process meets
        `requires_env` for, a subscription without one included; None before the first
        `reload`. The environment is read only when a loaded subscription has a
        `requires_env` (the module doc's "What it says it asks")."""
        if not self._loaded_once:
            return None
        subs = self.loaded.subscriptions
        env = (self._process_env(session, pid) if any(s.requires_env for s in subs)
                   else None)
        return tuple(sorted(s.name for s in subs if env_met(s, env)))

    def _process_env(self, session: str, pid: int) -> Mapping[str, str] | None:
        """The process's environment, kept by `(session, pid)`. A None read is not kept,
        and is not made twice before the tick ends."""
        key = (session, pid)
        if key in self.environs:
            return self.environs[key]
        if key in self._unread:
            return None
        env = self.process_env(pid)
        if env is None:
            self._unread.add(key)
        else:
            self.environs[key] = env
        return env

    # -- the tick ---------------------------------------------------------------------------

    def tick(self, live: Mapping[str, Mapping] | None, now: float | None = None, *,
             held: Collection[str] = ()) -> list[dict]:
        """One tick over the watcher's records of the live sessions (`live`, keyed by
        session id), or None when the watcher could not read any live list. `held` names
        the sessions of an account whose list could not be read: nothing is asked about
        them, and what the timer keeps of them stays, as for every session when `live` is
        None. Returns the asks it started."""
        try:
            return self._tick(live, now, held)
        finally:
            self._unread.clear()

    def _tick(self, live: Mapping[str, Mapping] | None, now: float | None,
              held: Collection[str]) -> list[dict]:
        now = self.now() if now is None else now
        self.reap(now)
        loaded = self.reload()
        if live is None:
            return []
        held = set(held) - set(live)
        self.tracks = {k: v for k, v in self.tracks.items() if k[1] in live or k[1] in held}
        self.environs = {k: v for k, v in self.environs.items()
                         if k[0] in held or (k[0] in live and live[k[0]].get("pid") == k[1])}
        self.unverified = {k: v for k, v in self.unverified.items()
                           if k in live or k in held}
        started = []
        for session, record in live.items():
            clock = _clock(record)
            if clock is None:
                for sub in loaded.subscriptions:
                    self.tracks.pop((sub.name, session), None)
                continue
            last_request, ttl = clock
            rel = now - last_request - ttl
            for sub in loaded.subscriptions:
                key = (sub.name, session)
                track = self.tracks.get(key)
                if track is not None and abs(track.last_request - last_request) > SAME_CLOCK:
                    track = None              # the clock moved: a new window
                    del self.tracks[key]
                if not due(sub, track, rel, now):
                    continue
                pid = record.get("pid")
                if not isinstance(pid, int) or isinstance(pid, bool):
                    continue
                if not self._verified(session, record):
                    continue
                if sub.requires_env and not env_met(sub, self._process_env(session, pid)):
                    continue
                if track is None:
                    track = self.tracks[key] = Track(last_request)
                track.asked_at = now
                started.append(self.ask(sub, session, pid, now, last_request))
        return started

    def _verified(self, session: str, record: Mapping) -> bool:
        """Whether the session's process is still the one Claude listed, by the record's
        `pid` and `process_started` (`alive`). One that can't be confirmed is named in the
        watcher's log once, until the reason changes."""
        pid, started = record.get("pid"), record.get("process_started")
        if not isinstance(started, (int, float)) or isinstance(started, bool):
            why = (f"session {session}: its process {pid} has no start time in its clock "
                   "record, so it can't be confirmed and no subscription asks about it")
        elif not self.alive(pid, float(started)):
            why = (f"session {session}: its process {pid} has ended or its pid now names "
                   "another process, so no subscription asks about it")
        else:
            self.unverified.pop(session, None)
            return True
        if self.unverified.get(session) != why:
            self.unverified[session] = why
            log.warning("timer: %s", why)
        return False

    def ask(self, sub: Subscription, session: str, pid: int, now: float,
            last_request: float) -> dict:
        """Start one subscription's run for one session, with its output in a file of its
        own, and do not wait."""
        entry = {"v": LOG_VERSION, "at": now, "subscriber": sub.name, "source": sub.source,
                 "session": session, "pid": pid, "age": round(now - last_request, 3),
                 "last_request": last_request, "child": None, "exit": None, "ended": None,
                 "error": None, "output": None}
        self.asked += 1
        argv = sub.argv(session, pid)
        output = self.asks_dir / f"{int(now * 1000)}-{self.asked}-{sub.name}.log"
        try:
            private_dir(self.asks_dir)
            self.trim_outputs()
            proc = self.spawn(argv, output=output)
        except OSError as exc:
            entry["error"] = f"could not start {sub.argv0}: {exc.strerror or exc}"
            _remove(output)  # the start may have made it before it failed
            log.warning("timer: %s for session %s: %s", sub.name, session, entry["error"])
            self._write(entry)
            return entry
        entry["child"] = proc.pid
        entry["output"] = str(output)
        self.pending.append(Pending(proc, entry))
        return entry

    def reap(self, now: float | None = None) -> None:
        """Log each started process that has exited, without waiting for the others."""
        now = self.now() if now is None else now
        still = []
        for p in self.pending:  # oldest first, as `moxi.proc.status` needs for a reused pid
            try:
                code = p.proc.poll()
            except LookupError:
                code = None
                p.entry["error"] = "its exit status is not known: it was no longer held"
            else:
                if code is None:
                    still.append(p)
                    continue
            self._end_output(p.entry)
            p.entry["exit"], p.entry["ended"] = code, now
            self._write(p.entry)
            self._copy_tail(p.entry)
        self.pending = still

    def _copy_tail(self, entry: dict) -> None:
        """A reaped ask's output into the watcher's log: the file's last `TAIL_BYTES`, cut
        forward to a whole line, each line prefixed with the subscriber and the session,
        then one line naming the file and how many bytes it left out. Nothing for an ask
        with no file (empty, or gone)."""
        if entry.get("output") is None:
            return
        path = Path(entry["output"])
        try:
            with open(path, "rb") as fh:
                size = fh.seek(0, os.SEEK_END)
                fh.seek(max(0, size - TAIL_BYTES))
                data = fh.read()
        except OSError as exc:
            log.warning("timer: cannot read %s: %s", path, exc)
            return
        if not data:
            return
        start = size - len(data)
        if start > 0:
            cut = data.find(b"\n")
            data = data[cut + 1:] if cut >= 0 else b""
            start = size - len(data)
        prefix = f"{entry['subscriber']} {entry['session']}"
        for line in data.decode("utf-8", errors="replace").splitlines():
            log.info("%s: %s", prefix, line)
        log.info("%s: output in %s (%d bytes left out)", prefix, path, start)

    def _end_output(self, entry: dict) -> None:
        """An ended ask's file: deleted when empty (its `output` then null), cut to its
        last `ASK_OUTPUT_LIMIT` bytes when longer."""
        if entry.get("output") is None:
            return
        path = Path(entry["output"])
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            entry["output"] = None
            return
        except OSError as exc:
            log.warning("timer: cannot read %s: %s", path, exc)
            return
        if size == 0:
            if _remove(path):
                entry["output"] = None
            return
        if size > ASK_OUTPUT_LIMIT:
            try:
                with open(path, "rb") as fh:
                    fh.seek(-ASK_OUTPUT_LIMIT, os.SEEK_END)
                    tail = fh.read()
                atomic_write(path, tail)
            except OSError as exc:
                log.warning("timer: cannot cut %s to its last %d bytes: %s", path,
                            ASK_OUTPUT_LIMIT, exc)

    def trim_outputs(self) -> None:
        """Delete the oldest ask files past the newest `ASK_FILES_KEPT - 1`, so with the ask
        about to start `ASK_FILES_KEPT` are kept. A pending ask's file is never
        deleted; one whose delete fails is left for the next ask to try."""
        try:
            names = os.listdir(self.asks_dir)
        except OSError:
            return
        held = {Path(p.entry["output"]).name for p in self.pending if p.entry.get("output")}
        files = sorted((int(m[1]), int(m[2]), name) for name in names
                       if (m := _ASK_FILE_RE.fullmatch(name)))
        for _, _, name in files[:max(len(files) - (ASK_FILES_KEPT - 1), 0)]:
            if name not in held:
                _remove(self.asks_dir / name)

    def close(self, now: float | None = None) -> None:
        """At the watcher's clean stop: log the asks whose processes still run, with no
        status. They are detached and keep running; each one's file is kept and its line
        names it. Its output is never copied into the watcher's log."""
        now = self.now() if now is None else now
        self.reap(now)
        for p in self.pending:
            p.entry["error"] = "still running when the watcher stopped"
            self._write(p.entry)
        self.pending = []

    def _write(self, entry: dict) -> None:
        try:
            append_log(self.log_file, entry)
        except OSError as exc:
            log.warning("timer: cannot write %s: %s", self.log_file, exc)


def _remove(path: Path) -> bool:
    """Delete one file; True when it is gone. A delete that fails is left as it is."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        return True
    except OSError as exc:
        log.info("timer: cannot delete %s yet: %s", path, exc)
        return False
    return True


# --- what `moxi cache timers` shows -----------------------------------------------------------

def process_state(record: Mapping, alive: Callable[[int, float], bool] = process_alive
                  ) -> str | None:
    """Why the timer starts no ask about a record's session whatever its windows say, or
    None when its process is confirmed: `no-start-time` for a record with no
    `process_started`, `process-gone` for a process that has ended or whose pid names
    another process now."""
    pid, started = record.get("pid"), record.get("process_started")
    if not isinstance(started, (int, float)) or isinstance(started, bool) \
            or not isinstance(pid, int) or isinstance(pid, bool):
        return "no-start-time"
    return None if alive(pid, float(started)) else "process-gone"


def plan(sub: Subscription, record: Mapping, now: float, env, asks: list[dict], *,
         process: str | None = None) -> dict:
    """When a subscription next asks about one session, from the record, the process's
    environment and the logged asks. A display, as the records are: the watcher's own
    memory decides. `asks` are the log's lines for this subscriber and session; `process`
    is `process_state`'s word for the record, which holds every ask."""
    out = {"subscriber": sub.name, "state": None, "next_at": None, "opens_at": None,
           "closes_at": None, "last_ask": None, "missing_env": []}
    clock = _clock(record)
    if clock is None:
        out["state"] = "no-clock"
        return out
    last_request, ttl = clock
    opens, closes = sub.opens(last_request, ttl), sub.closes(last_request, ttl)
    out["opens_at"], out["closes_at"] = opens, closes
    on_clock = [a for a in asks if isinstance(a.get("last_request"), (int, float))
                and abs(a["last_request"] - last_request) <= SAME_CLOCK
                and isinstance(a.get("at"), (int, float))]
    last = max((a["at"] for a in on_clock), default=None)
    out["last_ask"] = last
    if process is not None:
        out["state"] = process
        return out
    if sub.requires_env and not env_met(sub, env):
        out["state"] = "env-not-met"
        out["missing_env"] = missing_env(sub, env)
        return out
    if closes is not None and now >= closes:
        out["state"] = "closed"
    elif now < opens:
        out["state"], out["next_at"] = "waiting", opens
    elif last is None:
        out["state"], out["next_at"] = "due", now
    elif sub.every is None:
        out["state"] = "asked"
    else:
        nxt = max(last + sub.every, now)
        if closes is not None and nxt >= closes:
            out["state"] = "asked"
        else:
            out["state"], out["next_at"] = "repeating", nxt
    return out


__all__ = ["GROUP", "ATTRIBUTE", "CONFIG_KEY", "CONFIG", "FIELDS", "LOG_NAME", "LOG_LIMIT",
           "Subscription", "Refusal", "Loaded", "Timer", "Track", "check", "from_config",
           "from_modules", "combine", "load", "read_process_env", "env_checkable", "env_met",
           "missing_env", "ENV_UNREAD", "Detached", "ASKS_DIR", "ASK_OUTPUT_LIMIT", "ASK_FILES_KEPT",
           "append_log", "read_log", "log_path", "spawn", "due", "plan",
           "resolve_config_argv0", "module_argv0_resolver", "TAIL_BYTES", "ENV_REFUSAL",
           "BATCH_REFUSAL", "BATCH_ENDINGS", "windows_batch", "process_alive",
           "process_state"]
