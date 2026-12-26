"""The quiet gate: keep gated rounds work and install updates from running together.

A gated rounds process (`check` and `precheck` from the moment they hold a place, here or
on a lane, `finish`, `verdict`, each lander pass, and a carry's background check) works only
on the install it started on, and an update run through `moxi rounds quiet` runs only while
no gated process is at work.

Both sides coordinate through ticket files under `STATE/rounds/quiet/` (`quiet_dir`):

- `holders/<pid>-<start>.json` (`holders_dir`): one file per gated process at work,
  recording its `pid`, process start time (`started`), `verb`, `round_name`, `stage` (and
  `repo` when applicable), and `since`.
- `pending.json` (`pending_file`): written by `moxi rounds quiet` once its patience
  expires or it sees no live holder ticket, recording its `pid`, `started`, `since` and
  `command`.
- `quiet.lock` (`lock_file`): an exclusive lock (`moxi.files.lock`) held by
  `moxi rounds quiet` for its whole run, so a second `quiet` waits behind the first.

Each side writes before it reads, so a gated process and an update can't both miss each
other:

- A gated process writes its ticket atomically, then reads `pending.json` and the
  install's source record (`moxi.source.read`). It works on only when no live pending
  stands, the record's `state` is not `updating`, and the record (`state`, `at`, each
  source's `commit`) matches what it read at start. Otherwise it removes its ticket,
  gives back what it holds, waits until no live pending stands and the record is not
  `updating` (`wait_clear`), and starts again fresh.
- Only an update that is running holds a gated process. With no live pending, a record
  left `updating` by an update that is gone is read as `failed` (`stalled_update`): once
  its `since` is `moxi.source.UPDATE_STALE_S` old, or when its `since` doesn't read or is
  more than that far ahead of now. Neither `announce` nor `wait_clear` waits for such a
  record; a process that works on with one says so once, in one line on stderr naming
  the record's file, its `since` and its age.
- A gated process that only waits, as a check does in a line or for a cloud session, holds
  no ticket meanwhile, so no update waits for it. It looks at the gate before it asks for
  a place and at each poll of the wait (`look`), and once an update is pending or was made
  it lets go of all it holds and starts again fresh as above (`Gate`, `restarts`).
- `moxi rounds quiet` takes `quiet.lock`, waits up to `--patience-minutes` (default 30)
  while any live ticket stands without writing `pending.json` (holding nobody back),
  checking every `POLL_S` (5 seconds). Once patience passes or no live ticket stands, it
  writes `pending.json` and reads the tickets again. It runs its command only when a read
  made after `pending.json` was written finds no live ticket; otherwise it keeps
  `pending.json` and reads every 5 seconds until none is live or `--give-up-minutes`
  (default 180) passes, when it removes `pending.json` and exits 75 naming the live
  tickets.

Liveness is checked by pid and process start time (`moxi.proc.alive`), so a crashed
process or a pid reused by another process is never treated as live.
"""

from __future__ import annotations

import calendar
import functools
import json
import math
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from moxi import exit as exits
from moxi import files, proc, source, times

from . import log, paths
from .errors import BadArgument, RoundsError

_WINDOWS = sys.platform == "win32"

#: The gate's folder under `STATE/rounds/`.
QUIET_DIR = "quiet"
#: The folder of live holder tickets under `quiet_dir`.
HOLDERS_DIR = "holders"
#: The pending update announcement under `quiet_dir`.
PENDING_FILE = "pending.json"
#: The exclusive lock `moxi rounds quiet` holds for its whole run, under `quiet_dir`.
LOCK_FILE = "quiet.lock"
#: Seconds between reads on both sides of the gate.
POLL_S = 5.0
#: Default minutes `moxi rounds quiet` waits before writing `pending.json`.
DEFAULT_PATIENCE_MINUTES = 30.0
#: Default minutes `moxi rounds quiet` waits before giving up with exit 75.
DEFAULT_GIVE_UP_MINUTES = 180.0
#: Exit code when `moxi rounds quiet` gives up before running its command.
GIVE_UP_EXIT = exits.TEMPFAIL
#: The environment variable a gated process passes to the commands it runs, naming
#: its live ticket file; a gated verb started with it writes no ticket of its own.
TICKET_ENV = "MOXI_ROUNDS_QUIET_TICKET"
#: Seconds a refused unlink on Windows is tried again before giving up.
REMOVE_RETRY_S = 1.0
#: Seconds a refused read on Windows (during atomic replace) is tried again.
READ_RETRY_S = 0.2
#: Pause between refused read retries on Windows, in seconds.
READ_STEP_S = 0.005

#: Clock and sleep hooks; tests patch these rather than `time`.
_monotonic = time.monotonic
_sleep = time.sleep
#: The wall clock a record's `since` is read against; tests patch it too.
_now = time.time


class Blocked(Exception):
    """A gated process found a live pending or a changed record and must start again.

    Its ticket is already removed; the caller gives back what it holds (a check gives
    back its slot), calls `wait_clear`, then `restart`. A verb under `restarts` lets this
    pass through everything it holds, and the two follow there. `done` names the options
    of the command that are carried out already and must not be again: the fresh start
    leaves them out. `env` holds the variables the fresh start is given on top of this
    process's own; whoever the exception passes through may add to it."""

    def __init__(self, *, done: Iterable[str] = (),
                 env: Mapping[str, str] | None = None) -> None:
        super().__init__()
        self.done = tuple(done)
        self.env = dict(env or {})


class Restarted(Exception):
    """A fresh copy of this process ran as a child on Windows and ended with `code`.

    Raised by gated verbs so the command line exits with the child's code. On POSIX
    `restart` replaces the process and never returns, so this is raised there only
    when the exec hook is replaced, as tests replace it."""

    def __init__(self, code: int):
        super().__init__(f"the restarted process exited {code}")
        self.code = code


def _exec(argv: list[str], env: dict[str, str]) -> None:
    """Replace this process with `argv` (POSIX `exec`); never returns on success."""
    os.execvpe(argv[0], argv, env)


def _run_child(argv: list[str], env: dict[str, str]) -> int:
    """Run `argv` as a child with `env` and return its exit code (the Windows
    restart). A child ended by a signal reads as 128 plus the signal."""
    done = subprocess.run(argv, check=False, env=env)
    if not _WINDOWS and done.returncode < 0:
        return 128 - done.returncode
    return done.returncode


def ticket_name() -> str | None:
    """The ticket file this process was passed (`TICKET_ENV`), or None."""
    return os.environ.get(TICKET_ENV) or None


def nested_ticket(*, env: Mapping[str, str] | None = None) -> Ticket | None:
    """The live ticket `TICKET_ENV` names in `env` (this process's environment when
    none is given), or None when it names none, a missing file or a dead process."""
    source = os.environ if env is None else env
    named = source.get(TICKET_ENV)
    if not named:
        return None
    ticket = read_ticket(Path(named))
    if ticket is None or not ticket.alive:
        return None
    return ticket


def enter(verb: str, start_stamp: RecordStamp | None, *,
          round_name: str | None = None, stage: str | None = None,
          repo: str | None = None, env: Mapping[str, str] | None = None,
          prefix: str | os.PathLike | None = None) -> Ticket | None:
    """Take this gated process's ticket, or None when nested under a live ticket.

    Raises `Blocked` when `announce` finds a live pending or a changed record; the
    ticket is already removed then."""
    if nested_ticket() is not None:
        return None
    ticket = announce(verb, start_stamp, round_name=round_name, stage=stage,
                      repo=repo, env=env, prefix=prefix)
    if ticket is None:
        raise Blocked
    return ticket


@contextmanager
def passing(ticket: Ticket | None) -> Iterator[None]:
    """Pass `ticket` to the commands this process runs, through `TICKET_ENV`.

    With no ticket (a nested process) the environment is left as it is, so the
    outer ticket keeps naming the commands run."""
    if ticket is None:
        yield
        return
    was = os.environ.get(TICKET_ENV)
    os.environ[TICKET_ENV] = str(ticket.path)
    try:
        yield
    finally:
        if was is None:
            os.environ.pop(TICKET_ENV, None)
        else:
            os.environ[TICKET_ENV] = was


def restart(argv: Sequence[str] | None = None, *,
            env: Mapping[str, str] | None = None) -> int:
    """Start this process again fresh with the same arguments.

    On POSIX this replaces the process (`exec`) and never returns. On Windows it
    runs itself as a child with the same arguments and returns the child's exit
    code, which the caller turns into its own exit (`Restarted`). `argv` defaults
    to the interpreter and its original invocation (`sys.orig_argv`), preserving
    interpreter flags and `-m`; `env` defaults to its environment."""
    own = [sys.executable, *sys.orig_argv[1:]]
    words = [str(word) for word in (own if argv is None else argv)]
    if not words:
        raise RuntimeError("no arguments to restart with")
    whole = dict(os.environ if env is None else env)
    whole.pop(TICKET_ENV, None)
    if _WINDOWS:
        return _run_child(words, whole)
    _exec(words, whole)
    raise Restarted(0)


def _without(options: Sequence[str]) -> list[str]:
    """This process's own command with none of `options` in it, however short the command
    line gave them: an option may be cut as far as it stays the only one."""
    return [sys.executable, *(word for word in sys.orig_argv[1:] if not (
        len(word) > 2 and any(one.startswith(word) for one in options)))]


def restarts(verb: Callable) -> Callable:
    """Decorate `verb`: where `Blocked` comes out of it, wait until the update is through
    (`wait_clear`, with the `env` the verb was given by name) and start this process again
    fresh (`restart`), without the options `Blocked.done` names and with the variables of
    `Blocked.env`, raising `Restarted` where a child ran in its place.

    Every block of the verb has ended by then, so each lock, ticket and session it held is
    let go before the wait. That must hold: on Windows the fresh start is a child of this
    process, which would wait for a lock this one still held, and this one for it."""
    @functools.wraps(verb)
    def gated(*args, **options):
        try:
            return verb(*args, **options)
        except Blocked as exc:
            done, more = exc.done, exc.env
        wait_clear(env=options.get("env"))
        raise Restarted(restart(_without(done) if done else None,
                                env={**os.environ, **more} if more else None))

    return gated

#: Sentinel `RecordStamp.state` when `moxi.source.read` raised `SourceError`.
_UNREADABLE_STATE = "unreadable"


class QuietTimeout(RoundsError):
    """Live gated processes remained past `--give-up-minutes`, so nothing ran."""

    exit_code = GIVE_UP_EXIT

    def __init__(self, tickets: Iterable[Ticket], waited_minutes: float):
        self.tickets = tuple(tickets)
        self.waited_minutes = waited_minutes
        names = "; ".join(one.describe() for one in self.tickets)
        super().__init__(
            f"gave up after {waited_minutes:g} minutes; live tickets: {names}",
            "run again once those processes finish")


@dataclass(frozen=True)
class Ticket:
    """One gated process's ticket under `STATE/rounds/quiet/holders/`."""

    path: Path
    pid: int
    started: float
    verb: str
    round_name: str | None = None
    stage: str | None = None
    repo: str | None = None
    since: str | None = None

    @property
    def alive(self) -> bool:
        """Whether the process that wrote this ticket is still running."""
        return is_live(self.pid, self.started)

    def describe(self) -> str:
        """One short description of this ticket for messages."""
        parts = [self.verb]
        if self.round_name:
            parts.append(self.round_name)
        if self.stage:
            parts.append(self.stage)
        elif self.repo and not self.round_name:
            parts.append(self.repo)
        return f"{' '.join(parts)} (pid {self.pid})"


@dataclass(frozen=True)
class Pending:
    """The pending update announcement at `STATE/rounds/quiet/pending.json`."""

    path: Path
    pid: int
    started: float
    since: str
    command: tuple[str, ...]

    @property
    def alive(self) -> bool:
        """Whether the `moxi rounds quiet` process that wrote this pending still runs."""
        return is_live(self.pid, self.started)


@dataclass(frozen=True)
class RecordStamp:
    """The fields of `moxi-source.json` compared from a gated process's start, and the
    `since` of a record that isn't `done`, kept to judge a stalled update but never
    compared."""

    state: str
    at: str
    commits: tuple[str, ...]
    since: str | None = field(default=None, compare=False)


@dataclass(frozen=True)
class Stalled:
    """A record left `updating` by an update that is gone: its file, its `since` as
    written, and its age in seconds (None when `since` doesn't read; 0 when it is ahead
    of now by less than the limit, negative when by more)."""

    path: Path
    since: str | None
    age_s: float | None

    def describe(self) -> str:
        """The one line a gated process says when it works on past this record."""
        if self.age_s is None:
            age = f"with a since that doesn't read ({self.since!r})"  # noqa: MX7 -- shows text that is no time, as written
        elif self.age_s < 0:
            age = (f"since {times.moment(self.since)}, {times.duration(-self.age_s)} "
                   "ahead of this machine's clock")
        else:
            age = f"since {times.moment(self.since)}, {times.duration(self.age_s)} ago"
        return (f"moxi rounds: {self.path} has said updating {age}, and no update "
                "runs: reading it as failed and going on")


# -- locations ---------------------------------------------------------------------------

def quiet_dir(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/rounds/quiet`."""
    return paths.state_dir(env) / QUIET_DIR


def holders_dir(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/rounds/quiet/holders`."""
    return quiet_dir(env) / HOLDERS_DIR


def pending_file(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/rounds/quiet/pending.json`."""
    return quiet_dir(env) / PENDING_FILE


def lock_file(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/rounds/quiet/quiet.lock`."""
    return quiet_dir(env) / LOCK_FILE


# -- process identity and liveness -------------------------------------------------------

def own_process() -> proc.ProcId:
    """This process's `pid` and start time (`moxi.proc.identity`)."""
    found = proc.identity(os.getpid())
    if found is None:
        raise RuntimeError(f"could not read this process's start time (pid {os.getpid()})")
    return found


def is_live(pid: int, started: float) -> bool:
    """Whether `pid` is still running with start time `started`, on Linux, macOS and
    Windows (`moxi.proc.alive`)."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    if (isinstance(started, bool) or not isinstance(started, (int, float))
            or not math.isfinite(started)):
        return False
    return proc.alive(proc.ProcId(pid, float(started)))


def ticket_path(who: proc.ProcId, *, kind: str | None = None,
                env: Mapping[str, str] | None = None) -> Path:
    """The ticket file path for `who`: `holders/<pid>-<start>.json`, or with
    `kind`, `holders/<pid>-<start>-<kind>.json` for concurrent work in one process."""
    stamp = int(round(who.started * 1_000_000))
    suffix = "" if kind is None else f"-{kind}"
    return holders_dir(env) / f"{who.pid}-{stamp}{suffix}.json"  # noqa: MX7 -- machine identity stamp


# -- file helpers ------------------------------------------------------------------------

def _read_json(path: Path) -> dict | None:
    """Read one JSON object from `path`, retrying transient Windows sharing refusals;
    None when missing, unreadable or not a JSON object."""
    deadline = _monotonic() + READ_RETRY_S if _WINDOWS else 0.0
    while True:
        try:
            raw = path.read_text(encoding="utf-8")
            break
        except FileNotFoundError:
            return None
        except PermissionError:
            if not _WINDOWS or _monotonic() >= deadline:
                return None
            _sleep(READ_STEP_S)
        except OSError:
            return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _valid_pid(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _valid_started(value) -> float | None:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        return None
    return float(value)


def _opt_str(value) -> str | None:
    return value if isinstance(value, str) and value else None


def remove(path: Path) -> bool:
    """Remove a ticket or pending file; whether it is gone. Never raises.

    On Windows another process reading the file can refuse unlink for a moment, so
    `PermissionError` is tried again for `REMOVE_RETRY_S`."""
    deadline = _monotonic() + REMOVE_RETRY_S
    while True:
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            if not _WINDOWS or _monotonic() >= deadline:
                return False
            _sleep(files.POLL)
        except OSError:
            return False


# -- tickets and pending -----------------------------------------------------------------

def write_ticket(verb: str, *, round_name: str | None = None, stage: str | None = None,
                 repo: str | None = None, kind: str | None = None,
                 env: Mapping[str, str] | None = None) -> Ticket:
    """Write this process's holder ticket atomically under `holders_dir` and return it."""
    if not verb:
        raise ValueError("a quiet ticket names its verb")
    who = own_process()
    path = ticket_path(who, kind=kind, env=env)
    since = log.stamp()
    record: dict[str, object] = {
        "pid": who.pid,
        "started": who.started,
        "verb": verb,
        "round_name": round_name,
        "stage": stage,
        "since": since,
    }
    if repo is not None:
        record["repo"] = repo
    files.atomic_write(path, json.dumps(record))
    return Ticket(path=path, pid=who.pid, started=who.started, verb=verb,
                  round_name=round_name, stage=stage, repo=repo, since=since)


def read_ticket(path: Path) -> Ticket | None:
    """Read one holder ticket from `path`, or None when missing or malformed."""
    data = _read_json(path)
    if data is None:
        return None
    pid = _valid_pid(data.get("pid"))
    started = _valid_started(data.get("started"))
    verb = _opt_str(data.get("verb"))
    if pid is None or started is None or verb is None:
        return None
    return Ticket(path=path, pid=pid, started=started, verb=verb,
                  round_name=_opt_str(data.get("round_name")),
                  stage=_opt_str(data.get("stage")),
                  repo=_opt_str(data.get("repo")),
                  since=_opt_str(data.get("since")))


def live_tickets(*, env: Mapping[str, str] | None = None,
                 prune_dead: bool = True) -> list[Ticket]:
    """Every live holder ticket under `holders_dir`, removing dead ones when
    `prune_dead` is true."""
    target_dir = holders_dir(env)
    try:
        entries = list(target_dir.iterdir())
    except FileNotFoundError:
        return []
    found: list[Ticket] = []
    for path in entries:
        if path.name.startswith(".") or path.suffix != ".json":
            continue
        ticket = read_ticket(path)
        if ticket is None:
            continue
        if ticket.alive:
            found.append(ticket)
        elif prune_dead:
            remove(path)
    return sorted(found, key=lambda one: (one.since or "", one.pid, one.path.name))


def write_pending(command: Sequence[str], *,
                  env: Mapping[str, str] | None = None) -> Pending:
    """Write `pending.json` atomically for `command` and return it. The caller holds
    `lock_file`."""
    who = own_process()
    path = pending_file(env)
    since = log.stamp()
    words = tuple(str(word) for word in command)
    record = {
        "pid": who.pid,
        "started": who.started,
        "since": since,
        "command": list(words),
    }
    files.atomic_write(path, json.dumps(record))
    return Pending(path=path, pid=who.pid, started=who.started, since=since, command=words)


def read_pending(*, env: Mapping[str, str] | None = None) -> Pending | None:
    """Read `pending.json`, or None when missing or malformed."""
    path = pending_file(env)
    data = _read_json(path)
    if data is None:
        return None
    pid = _valid_pid(data.get("pid"))
    started = _valid_started(data.get("started"))
    since = _opt_str(data.get("since"))
    command = data.get("command")
    if (pid is None or started is None or since is None
            or not isinstance(command, list)
            or not all(isinstance(word, str) for word in command)):
        return None
    return Pending(path=path, pid=pid, started=started, since=since,
                   command=tuple(command))


def live_pending(*, env: Mapping[str, str] | None = None) -> Pending | None:
    """The current `pending.json` when its writer is still alive, else None."""
    found = read_pending(env=env)
    if found is None or not found.alive:
        return None
    return found


# -- source record and gated-process checks ----------------------------------------------

def record_stamp(*, prefix: str | os.PathLike | None = None) -> RecordStamp | None:
    """The install's `moxi-source.json` fields (`state`, `at`, each source's `commit`)
    that a gated process compares from start to announcement, or None when there is no
    record."""
    try:
        record = source.read(prefix)
    except source.SourceError:
        return RecordStamp(state=_UNREADABLE_STATE, at="", commits=())
    if record is None:
        return None
    commits = tuple(one["commit"] for one in record["sources"])
    return RecordStamp(state=record["state"], at=record["at"], commits=commits,
                       since=record.get("since"))


def _epoch(text) -> float | None:
    """A record's `since` (`2026-12-12T10:05:00Z`) as seconds since the epoch, or None."""
    if not isinstance(text, str):
        return None
    try:
        return float(calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ")))
    except ValueError:
        return None


def stalled_update(stamp: RecordStamp | None, *,
                   prefix: str | os.PathLike | None = None,
                   now: float | None = None) -> Stalled | None:
    """`stamp` as a stalled update, or None when it is no `updating` record or one an
    update may still be writing.

    An `updating` record is stalled once its `since` is `moxi.source.UPDATE_STALE_S` old,
    or when its `since` doesn't read or is more than that far ahead of `now`; one ahead by
    less counts as age 0. The caller has seen no live pending: a running update holds by
    its pending, whatever its record's age."""
    if not _updating(stamp):
        return None
    path = source.record_path(prefix)
    started = _epoch(stamp.since)
    if started is None:
        return Stalled(path=path, since=stamp.since, age_s=None)
    age = (_now() if now is None else now) - started
    if age < 0:
        if -age > source.UPDATE_STALE_S:
            return Stalled(path=path, since=stamp.since, age_s=age)
        return None
    if age >= source.UPDATE_STALE_S:
        return Stalled(path=path, since=stamp.since, age_s=age)
    return None


def _updating(stamp: RecordStamp | None) -> bool:
    return stamp is not None and stamp.state == source.UPDATING


#: The stalled records this process has already said it works on past, by file and
#: `since`, so it says each once however many passes it makes.
_told: set[tuple[str, str | None]] = set()


def _tell_stalled(stalled: Stalled) -> None:
    key = (str(stalled.path), stalled.since)
    if key in _told:
        return
    _told.add(key)
    print(stalled.describe(), file=sys.stderr, flush=True)


def _record_updating(*, prefix: str | os.PathLike | None = None) -> bool:
    """Whether the record says `updating` and an update may still be writing it."""
    stamp = record_stamp(prefix=prefix)
    return _updating(stamp) and stalled_update(stamp, prefix=prefix) is None


def announce(verb: str, start_stamp: RecordStamp | None, *,
             round_name: str | None = None, stage: str | None = None,
             repo: str | None = None, env: Mapping[str, str] | None = None,
             prefix: str | os.PathLike | None = None) -> Ticket | None:
    """Gated side of the write-then-read protocol.

    Writes this process's ticket first, then reads `pending.json` and the install's
    source record. Returns the live `Ticket` when no live pending stands, the record is
    not `updating` (or is a stalled update, `stalled_update`, which it says once), and
    the record matches `start_stamp`. Otherwise removes the ticket and returns None so
    the caller gives back what it holds, waits, and starts fresh."""
    ticket = write_ticket(verb, round_name=round_name, stage=stage, repo=repo, env=env)
    kept = False
    try:
        kept = _clear(start_stamp, env=env, prefix=prefix)
        return ticket if kept else None
    finally:
        if not kept:
            remove(ticket.path)


def _clear(start_stamp: RecordStamp | None, *, env: Mapping[str, str] | None,
           prefix: str | os.PathLike | None) -> bool:
    """Whether a process that started on the install `start_stamp` records may work on
    now, as `announce` says; a stalled update it works on past is said once."""
    if live_pending(env=env) is not None:
        return False
    current = record_stamp(prefix=prefix)
    stalled = stalled_update(current, prefix=prefix)
    if (_updating(current) and stalled is None) or current != start_stamp:
        return False
    if stalled is not None:
        _tell_stalled(stalled)
    return True


def look(start_stamp: RecordStamp | None, *, env: Mapping[str, str] | None = None,
         prefix: str | os.PathLike | None = None) -> None:
    """Raise `Blocked` where `announce` would give no ticket now, with no ticket written:
    what a process that only waits, and so holds no update up, asks between its reads.
    Inside a live ticket (`nested_ticket`), its own included, it looks at nothing, since
    the update waits for that ticket."""
    if nested_ticket() is None and not _clear(start_stamp, env=env, prefix=prefix):
        raise Blocked


def wait_clear(*, env: Mapping[str, str] | None = None,
               prefix: str | os.PathLike | None = None,
               poll_s: float = POLL_S) -> None:
    """Wait until no live `pending.json` stands and the source record is not `updating`,
    or is a stalled update (`stalled_update`) with no live pending."""
    while live_pending(env=env) is not None or _record_updating(prefix=prefix):
        _sleep(poll_s)


class Gate:
    """The gate as one process that takes and gives back its place meets it, more than once
    where it has more than one run or is sent back to waiting: `verb`, `round_name` and
    `stage` name its ticket, and the install's record it compares is read as this is made,
    so make it at the process's start.

    While it waits it holds no ticket and calls `look` before it asks for a place and at
    each poll of the wait. It calls `enter` once it is given a place and `leave` once the
    place is let go, after what ran there is on record. `look` and `enter` raise
    `Blocked` where an update is pending or was made."""

    def __init__(self, verb: str, *, round_name: str | None = None,
                 stage: str | None = None, env: Mapping[str, str] | None = None) -> None:
        self.verb, self.round_name, self.stage, self.env = verb, round_name, stage, env
        self.stamp = record_stamp()
        self.ticket: Ticket | None = None
        self._passed = ExitStack()

    def look(self) -> None:
        """Raise `Blocked` where `enter` would now, with no ticket written."""
        look(self.stamp, env=self.env)

    def enter(self) -> None:
        """Take the ticket and pass it to the commands this process runs. Does nothing
        while this gate's ticket stands, or inside another's live one."""
        if self.ticket is not None:
            return
        self.ticket = enter(self.verb, self.stamp, round_name=self.round_name,
                            stage=self.stage, env=self.env)
        if self.ticket is not None:
            self._passed.enter_context(passing(self.ticket))

    def leave(self) -> None:
        """Give the ticket back, where one stands."""
        if self.ticket is None:
            return
        self._passed.close()
        ticket, self.ticket = self.ticket, None
        remove(ticket.path)

    @contextmanager
    def at_work(self) -> Iterator[None]:
        """Hold the ticket for the block."""
        self.enter()
        try:
            yield
        finally:
            self.leave()


# -- `moxi rounds quiet` -----------------------------------------------------------------

def _check_minutes(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise BadArgument(f"{name} must be a finite number of minutes",
                          f"pass a non-negative number to {name}")
    if value < 0:
        raise BadArgument(f"{name} cannot be negative ({value:g})",
                          f"pass 0 or more to {name}")
    return float(value)


def _run_command(command: Sequence[str]) -> int:
    try:
        done = subprocess.run(list(command), check=False, env=dict(os.environ))
    except OSError as exc:
        raise RoundsError(f"could not run {command[0]!r}: {exc.strerror or exc}") from None
    code = done.returncode
    if not _WINDOWS and code < 0:
        return 128 - code
    return code


def run(command: Sequence[str], *,
        patience_minutes: float = DEFAULT_PATIENCE_MINUTES,
        give_up_minutes: float = DEFAULT_GIVE_UP_MINUTES,
        poll_s: float = POLL_S,
        env: Mapping[str, str] | None = None) -> int:
    """Run `command` only when no live gated ticket stands, under `quiet.lock`.

    Waits up to `patience_minutes` without writing `pending.json` while live tickets
    stand, checking every `poll_s` seconds. Once patience passes or no live ticket stands,
    writes `pending.json`, then reads tickets again; runs `command` only when a read made
    after `pending.json` was written finds no live ticket. Removes `pending.json` on exit
    and returns `command`'s exit code. Raises `QuietTimeout` (exit 75) at
    `give_up_minutes` without running `command`, naming the live tickets."""
    words = [str(word) for word in command]
    if not words:
        raise BadArgument("no command given",
                          "pass a command after --, as `moxi rounds quiet -- COMMAND ...`")
    patience = _check_minutes("--patience-minutes", patience_minutes)
    give_up = _check_minutes("--give-up-minutes", give_up_minutes)
    if poll_s <= 0 or not math.isfinite(poll_s):
        raise ValueError("poll_s must be positive and finite")

    with files.lock(lock_file(env)):
        # Under quiet.lock no other quiet runs, so any pending.json on disk is left over
        # from a crashed earlier run; clear it before the patience phase holds nobody back.
        remove(pending_file(env))
        begun = _monotonic()
        patience_deadline = begun + patience * 60.0
        give_up_deadline = begun + give_up * 60.0

        # Phase 1: wait politely without pending.json while live tickets stand.
        while True:
            live = live_tickets(env=env)
            if not live:
                break
            now = _monotonic()
            if now >= give_up_deadline:
                raise QuietTimeout(live, give_up)
            if now >= patience_deadline:
                break
            wait_s = min(poll_s, patience_deadline - now, give_up_deadline - now)
            if wait_s > 0:
                _sleep(wait_s)

        # Phase 2: write pending.json FIRST, then read tickets (write-then-read).
        pending = write_pending(words, env=env)
        try:
            while True:
                live = live_tickets(env=env)
                if not live:
                    break
                now = _monotonic()
                if now >= give_up_deadline:
                    raise QuietTimeout(live, give_up)
                wait_s = min(poll_s, give_up_deadline - now)
                if wait_s > 0:
                    _sleep(wait_s)
            return _run_command(words)
        finally:
            remove(pending.path)
