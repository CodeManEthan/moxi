"""A launch on a memory snapshot: the `memory_snapshot` row, and the seat it makes.

A memory snapshot is memory's named, read-only copy of what recall reads (its index and
session table, the harness transcripts and the notes) as they stood just before a moment,
with a clone of each repo it froze cut to its last commit before then. A launch that names
one is a seat: its session finds only what existed before that moment. memory gives the
launcher two calls for it (interface 5), which the launcher reaches through
`moxi.modules.load` and never imports.

**Reading.** Composition asks `snapshot_plan` alone (`plan`), so a preview, a check of
presets and every other composition make nothing. The plan's variables reach the session
as the launch's stamps (`Seat.stamps`, which `compose.common.Context.options` adds to the
option rows' stamps), laid over the scrubbed environment, so a caller's own value of any of
them never reaches the seat. With notes in the launch's links, notes' directory stamp
(`MOXI_NOTES_DIR`, the `notes_dir` row's) is the snapshot's frozen copy of the launch's
notes folder: the row's own value, or, when that is empty, the folder notes resolves for
the launch's live working folder. A launch whose notes folder the snapshot holds no copy of
is refused, naming `--notes-dir`. A value already inside a frozen copy (a launch from inside
a seat) is kept.

**The working folder.** The seat works in the plan's `seat_dir`, the place in the run's
clone of the repo that the launch's live working folder has in the live work tree. The
row keeps the live folder and the snapshot's name, so a relaunch, a replay or a fork makes
a new run from the live folder. Every read composition makes of the folder (trust, skills,
posture files, the project key, the handoff folder) reads the live one, which the clone
mirrors and which exists before the run does; what the harness is told of its folder (its
argv, its identity block, its trust entry) and the folder the session starts in are the
seat's.

**Making the run.** `start_run`, called by `api.launch` once its row is written and its
files made, just before the target starts the session, makes the run folder with
`make_snapshot_run`, the launch's request id as the launch id, in the launching process's
own environment. A run that can't be made ends the row `failed` with memory's words and
fix, and starts nothing.

**The run's lock.** memory reads a run as going while its lock is held, and
`make_snapshot_run` holds it in the launching process. The launcher's process doesn't live
as long as the session on most targets, so the lock is handed to a small detached holder
(`hold_main`, run as `python -m moxi_launcher.memory_seat hold LOCK PID STARTED`). The
holder starts first: it does all its imports, opens the lock file that is there (it never
makes a folder or the file), and writes `WAIT_LINE` to the launch's run log. Only once the
launcher reads that line does it let its own hold go, and the holder, which tries for the
lock in a tight loop (`SPIN_S` between tries), takes it, checks that the file it locked is
still the one at the path, and writes `HELD_LINE`, which the launcher waits for. It then
holds the lock until the session's process (by pid and start time) ends. The holder takes
the same lock `moxi.files.lock` takes (`flock` on Linux and macOS, one byte at
`moxi.files.LOCK_OFFSET` on Windows) on the file opened read-only, and writes nothing in
it, so a `moxi.files.lock` that waits on the run names no holder's pid.

Between the launcher's release and the holder's take the lock reads free for the time the
spinning holder takes to see the release, well under a millisecond on an idle machine; a
`moxi memory snapshot remove` that lands in it removes the run. The holder then finds the
lock file gone, or no longer the one at the path, writes `GONE_LINE` and ends, and makes
nothing again. In this terminal on Linux and macOS the hand-off is made just before the
launcher execs the harness, watching its own pid, which the harness keeps
(`Run.before_exec`): a run gone there fails the launch before the exec, with nothing
started. On every other target it is made once the target says the session started,
watching the process the row records (the harness under its waiter, the ACP host, the
slot pane's harness), the launcher holding the lock until then: a run gone there ends the
session, whose folder is gone, and the row ends `failed`, the row and the run log saying
the memory snapshot was removed. On Windows this terminal waits for the harness, so the
launcher holds the lock itself and lets it go when the harness ends. A start that fails
lets the lock go, and ends a holder already started. A holder that doesn't say it holds
the lock in time ends the launch `failed` before a terminal exec; after another target's
start the launcher takes the lock back and holds it while its own process lives, and logs
that.

**A launch from inside a seat.** A launch whose caller runs in a seat (its environment
carries memory's `SNAPSHOT_ENV`) and that sets no `memory_snapshot` takes the caller's
snapshot: memory is asked with the caller's run folder, since inside a seat memory's
folders point into the snapshot, and the row records the snapshot's name. Another name is
refused there by memory. A live working folder the caller's run clone mirrors (a fork
child's, which its row records live) works in the caller's clone, which memory keeps as it
is; a folder already in the caller's clone is kept too. A harness whose links leave memory
out is refused inside a seat, as the row is outside one.

**A resume or a fork of a Claude Code seat** made from a new run can't find the session's
transcript, which Claude Code keeps under its working folder, the earlier run's clone: it
is refused, unless the launch works in the caller's own clone (one made from inside that
seat).

**What the guard reads.** memory's snapshot-read guard reads every call of Claude Code and
Pi, and only some of Codex's and OpenCode's (memory's README has the table). A seat on a
harness it doesn't read whole launches, and the launch and its preview say which calls it
doesn't read in one warning line (`guard_warning`). turns' ACP host is not asked for its
`--needs-guards`, which this launcher doesn't compose; a Codex seat over it says so.

**What stays live:** the model, the sign-in and the harness's own home, the launcher's
config, and turns' and comms' delivery: a seat changes none of them.

memory's snapshots and seats run on Linux, macOS and Windows, its locks going through
`moxi.files`; so does the holder.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Mapping
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from moxi import files, modules, names, proc

from . import catalog

#: The launcher row that names a memory snapshot.
ROW = "memory_snapshot"
#: memory's interface that publishes the seat calls (`snapshot_plan`, `make_snapshot_run`).
MEMORY_INTERFACE = 5
#: notes' interface whose `notes_dir` and `NOTES_DIR_ENV` a seat's notes stamp uses.
NOTES_INTERFACE = 1
#: The harnesses whose every call memory's snapshot-read guard reads.
GUARD_WHOLE = ("claude", "pi")
#: What the guard reads of a harness it reads in part.
GUARD_PART = {
    "codex": "Codex's shell and apply_patch, not its MCP or other tools",
    "opencode": "OpenCode's shell, write and edit, not its read, grep, glob or other tools",
}
#: The line the holder writes to the launch's run log once it is ready to take the lock.
WAIT_LINE = "memory snapshot: pid {holder} waits for the run lock {lock}"
#: The line the holder writes to the launch's run log once it holds the run's lock.
HELD_LINE = "memory snapshot: pid {holder} holds the run lock {lock} while pid {pid} runs"
#: The line the holder writes when the run's lock file is gone: its snapshot was removed.
GONE_LINE = ("memory snapshot: pid {holder} found the run lock {lock} gone: the memory "
             "snapshot's run was removed")
#: The holder's command word.
HOLD = "hold"
#: How long the holder waits for the lock, and the launcher for the holder's line.
HOLD_WAIT_S = 20.0
#: How often the holder looks whether the session still runs.
POLL_S = 0.5
#: The holder's pause between two tries for the lock while the launcher hands it over.
SPIN_S = 0.0002
#: What the holder's exit code says.
HELD, NOT_HAD, GONE = 0, 1, 3
WINDOWS = sys.platform == "win32"


class SeatRefused(catalog.Refused):
    """A launch on a memory snapshot that can't run as asked: memory's words and fix, or
    the launcher's own."""

    code = "memory-snapshot"


def memory_api() -> Any | None:
    """memory's API when it publishes the seat calls (interface 5), else None."""
    found = modules.load("memory", interface=MEMORY_INTERFACE)
    api = getattr(found, "api", None) if getattr(found, "ok", False) else None
    if api is None or not callable(getattr(api, "snapshot_plan", None)):
        return None
    return api


def condition(harness: str | None) -> str | None:
    """Why the `memory_snapshot` row can't be offered here, or None when the installed
    memory publishes its seat calls."""
    del harness
    if memory_api() is not None:
        return None
    return "needs a newer memory that publishes its memory snapshot seat"


@dataclass(frozen=True)
class Seat:
    """One launch's seat, as composition planned it: `name`, the snapshot's name;
    `snapshot`, what memory is asked with (the name, or the caller's run folder);
    `work_dir`, the working folder memory is given; `seat_dir`, where the session works;
    `run_dir`, the run folder the launch makes; `stamps`, every variable of the plan and
    the frozen notes folder; `notes_dir`, the launch's live notes folder, None when it has
    none; `warning`, the guard's line, None for a harness it reads whole; `inherited`,
    whether the snapshot came from the caller's seat."""

    name: str
    snapshot: str
    work_dir: str
    seat_dir: str
    run_dir: str
    stamps: Mapping[str, str] = field(default_factory=dict)
    notes_dir: str | None = None
    warning: str | None = None
    inherited: bool = False


# -- reading ------------------------------------------------------------------------------

def plan(values: Mapping[str, object], *, request_id: str, env: Mapping[str, str],
         links: frozenset[str], harness: str, resume: bool = False,
         fork: bool = False) -> Seat | None:
    """The seat of a launch of `values`, or None when it names no snapshot and its caller
    (`env`) runs in no seat. Reads, and makes nothing. Raises `SeatRefused` (memory's
    words and fix, a notes folder the snapshot froze no copy of, a harness that doesn't
    take memory inside a seat, a resume or fork of a Claude Code seat from a new run), and
    `NotYet` when the installed memory doesn't publish the seat calls."""
    named = str(values.get(ROW) or "")
    api = memory_api()
    caller_run = str(env.get(api.SNAPSHOT_ENV) or "") if api is not None else ""
    if not named and not caller_run:
        return None
    if api is None:
        from .compose.common import NotYet

        raise NotYet(ROW, f"{ROW} needs a memory that publishes its memory snapshot seat "
                          f"(interface {MEMORY_INTERFACE})",
                     f"upgrade {names.distribution('memory')}, or leave {ROW} out")
    own = catalog.linked(harness)
    if own is not None and "memory" not in own:
        if named:
            raise SeatRefused(ROW, f"{ROW} is not taken by {harness} launches",
                              f"leave {ROW} out")
        raise SeatRefused(ROW, f"this launch is made from inside a memory snapshot seat, "
                               f"and {harness} launches don't take memory, so it would run "
                               "on live memory",
                          f"launch {harness} from outside the seat")
    live = _cwd(values)
    work = _in_caller_clone(api, caller_run, live, env) if caller_run else live
    try:
        found = api.snapshot_plan(named or caller_run, launch_id=request_id,
                                  work_dir=work, env=env)
    except api.SnapshotRefused as exc:
        raise SeatRefused(ROW, exc.what, exc.fix or f"leave {ROW} out") from None
    kept = found.caller_run_dir is not None and _same(str(found.seat_dir), work)
    if (resume or fork) and harness == "claude" and not kept:
        raise SeatRefused(ROW, "a Claude Code session keeps its transcript under its "
                               "working folder, and a launch on a memory snapshot works in "
                               "its own new run's clone, so this "
                               + ("resume" if resume else "fork")
                               + " can't find the session it continues",
                          "start a new session on the memory snapshot, or "
                          + ("resume" if resume else "fork")
                          + " it from inside its seat")
    stamps = {str(k): str(v) for k, v in dict(found.env).items()}
    notes_dir = None
    if "notes" in links:
        stamped, notes_dir = _notes(values, live, found)
        if stamped is not None:
            stamps[stamped[0]] = stamped[1]
    return Seat(name=str(found.name), snapshot=named or caller_run, work_dir=work,
                seat_dir=str(found.seat_dir), run_dir=str(found.run_dir), stamps=stamps,
                notes_dir=notes_dir, warning=guard_warning(harness, str(
                    values.get("target") or "")),
                inherited=not named)


def _cwd(values: Mapping[str, object]) -> str:
    cwd = str(values.get("cwd") or "")
    if not os.path.isabs(cwd):
        raise ValueError(f"a launch needs its directory as an absolute path, not {cwd!r}")
    return cwd


def _in_caller_clone(api: Any, caller_run: str, work: str, env: Mapping[str, str]) -> str:
    """The place in the caller's run clone that the live folder `work` has, when the
    caller's run made it; else `work` as it is (a folder already in the clone, or one the
    caller's run holds no clone of)."""
    try:
        mapped = api.snapshot_plan(caller_run, launch_id=Path(caller_run).name,
                                   work_dir=work, env=env).seat_dir
    except api.SnapshotRefused:
        return work
    return str(mapped) if os.path.isdir(mapped) else work


def _notes(values: Mapping[str, object], work: str, found: Any
           ) -> tuple[tuple[str, str] | None, str | None]:
    """`((NOTES_DIR_ENV, frozen copy), live folder)` for the launch's notes folder, the
    stamp None when notes resolves none, the live folder None inside a frozen copy."""
    notes = modules.load("notes", interface=NOTES_INTERFACE)
    if not notes.ok or notes.api is None:
        return None, None
    given = str(values.get("notes_dir") or "")
    try:
        resolved = notes.api.notes_dir(work, override=given or None)
    except Exception as exc:  # noqa: BLE001 -- notes' refusal or config error, named here
        raise SeatRefused("notes_dir", f"notes can't say the notes folder for {work} "
                                       f"({exc})",
                          "name the launch's notes folder with --notes-dir") from None
    if resolved.dir is None:
        return None, None
    notes_dir = os.path.normpath(os.path.abspath(os.path.expanduser(os.fspath(resolved.dir))))
    name = str(notes.api.NOTES_DIR_ENV)
    copies = dict(found.notes)
    for copy in copies.values():
        if _within(notes_dir, str(copy)):
            return (name, notes_dir), None
    real = os.path.realpath(notes_dir)
    for live, copy in copies.items():
        for here, top in ((notes_dir, os.path.normpath(live)), (real, os.path.realpath(live))):
            if _within(here, top):
                rel = os.path.relpath(here, top)
                return (name, os.path.normpath(os.path.join(str(copy), rel))), notes_dir
    raise SeatRefused("notes_dir", f"the memory snapshot {found.name} holds no copy of the "
                                   f"notes folder {notes_dir}",
                      "name a notes folder the memory snapshot froze with --notes-dir")


def _norm(path: str) -> str:
    """`path` as this system compares paths: normalised, and on Windows in one case."""
    return os.path.normcase(os.path.normpath(path))


def _same(one: str, other: str) -> bool:
    """True when the two paths, as written, name one place on this system."""
    return _norm(one) == _norm(other)


def _within(path: str, top: str) -> bool:
    """True when `path` is `top` or lies under it, as written; False on another drive."""
    try:
        rel = os.path.relpath(_norm(path), _norm(top))
    except ValueError:  # on Windows, two drives have no relative path
        return False
    return rel != os.pardir and not rel.startswith(os.pardir + os.path.sep) \
        and not os.path.isabs(rel)


def guard_warning(harness: str, target: str = "") -> str | None:
    """The line a seat on `harness` shows for the calls memory's snapshot-read guard
    doesn't read there, or None for a harness it reads whole."""
    if harness in GUARD_WHOLE:
        return None
    part = GUARD_PART.get(harness)
    line = (f"memory snapshot: its read guard reads only {part}, so the seat's other "
            "calls can reach live places" if part is not None else
            f"memory snapshot: its read guard reads none of {harness}'s calls, so the "
            "seat's calls can reach live places")
    if target == "acp" and harness == "codex":
        line += ("; turns' ACP host is not asked to refuse a session whose guards can't "
                 "run before each call (--needs-guards)")
    return line


# -- the run ------------------------------------------------------------------------------

class Run:
    """A seat's run, made, and its lock: held by this process until `hand_off` gives it to
    the holder, or `release` lets it go. `gone` is set once the holder found the run
    removed in the hand-off."""

    def __init__(self, made: Any, request_id: str, env: Mapping[str, str] | None, *,
                 conn: Any = None, name: str = ""):
        self.made = made
        self.request_id = request_id
        self.env = env
        self.conn = conn
        self.name = name
        self.lock_path = Path(made.lock_path)
        self.holder: proc.ProcId | None = None
        self.gone = False
        self._back = ExitStack()

    def before_exec(self, pid: int) -> str | None:
        """Hand the lock to the holder just before this terminal execs the harness, which
        keeps `pid`; the reason the launch can't start, or None."""
        return self.hand_off(pid)

    def hand_off(self, pid: int) -> str | None:
        """Start the holder watching `pid`, wait until it says it waits for the lock, let
        this process's hold go, and wait for the holder to say it holds it. None once it
        does, or when the session has ended already (the lock is let go); the reason
        otherwise: the run removed in the hand-off (`gone` set), or the lock taken back
        here."""
        target = proc.identity(pid)
        if target is None:
            self.release()
            return None
        log_path = _run_log(self.request_id, self.env)
        argv = [sys.executable, "-m", __name__, HOLD, str(self.lock_path), str(target.pid),
                repr(target.started)]
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            holder_pid = int(_spawn(argv, detached=True, output=str(log_path),
                                    env=None if self.env is None else dict(self.env)))
        except OSError as exc:
            return f"the memory snapshot run's lock holder could not be started ({exc})"
        holder = proc.identity(holder_pid)
        lines = {key: line.format(holder=holder_pid, lock=self.lock_path, pid=target.pid)
                 for key, line in (("wait", WAIT_LINE), ("held", HELD_LINE),
                                   ("gone", GONE_LINE))}
        said = _await(log_path, holder, (lines["wait"], lines["gone"]))
        if said == lines["wait"]:
            self.made.release()
            said = _await(log_path, holder, (lines["held"], lines["gone"]))
        if said == lines["held"]:
            self.holder = holder
            return None
        if said == lines["gone"]:
            self.made.release()
            self.gone = True
            return self.gone_words()
        if holder is not None and proc.alive(holder):
            proc.end_tree(holder)
        self.made.release()
        try:
            if self.lock_path.is_file():
                self._back.enter_context(files.lock(self.lock_path, timeout_s=1))
        except (OSError, RuntimeError):
            pass
        return (f"the memory snapshot run's lock holder (pid {holder_pid}) did not say it "
                f"holds {self.lock_path}")

    def gone_words(self) -> str:
        """Why a launch whose run was removed in the hand-off can't go on."""
        named = f"the memory snapshot {self.name}" if self.name else "the memory snapshot"
        return (f"{named} was removed while the launch started, and its run "
                f"{self.lock_path.parent} with it")

    def settle(self, started: Any, *, ended: bool = False) -> Any:
        """After the target's start, the `Started` the launch reports. A failed start lets
        the lock go; so does a session the target waited for (`ended`: this terminal on
        Windows). A started session not yet handed off hands it to the holder, watching the
        process the start recorded: a run removed in the hand-off ends that session, whose
        folder is gone, and the row `failed`, the run log saying why; a hand-off that fails
        otherwise keeps the lock here while this process lives."""
        if getattr(started, "state", None) == "failed" or getattr(started, "pid", None) is None:
            self.release()
            return started
        if self.holder is not None:
            return started
        if ended:
            self.release()
            return started
        session = proc.identity(int(started.pid))
        why = self.hand_off(int(started.pid))
        if why is None:
            return started
        if self.gone:
            return self._end_gone(session, why)
        import logging

        logging.getLogger("moxi.launcher.memory_seat").warning(
            "launch %s: %s; the run reads as going only while the launcher's process "
            "lives", self.request_id, why)
        return started

    def _end_gone(self, session: proc.ProcId | None, why: str) -> Any:
        """End the started session of a run removed in the hand-off, and its row. The run
        log already holds the holder's `GONE_LINE`."""
        from . import targets

        if session is not None and proc.alive(session):
            proc.end_tree(session)
        if self.conn is None:
            return None
        return targets.fail(self.conn, self.request_id, targets.SPAWN_FAILED,
                            f"the session was ended: {why}")

    def release(self) -> None:
        """Let the lock go, here and in a holder started for it."""
        self.made.release()
        self._back.close()
        if self.holder is not None:
            holder, self.holder = self.holder, None
            if proc.alive(holder):
                proc.end_tree(holder)


def _await(log_path: Path, holder: proc.ProcId | None, marks: tuple[str, ...]) -> str | None:
    """The first of `marks` the holder writes to the run log, or None when it ends or
    `HOLD_WAIT_S` runs out first."""
    deadline = time.monotonic() + HOLD_WAIT_S
    while True:
        text = _read(log_path)
        for mark in marks:
            if mark in text:
                return mark
        if holder is None or not proc.alive(holder):
            # It may have written its last line just before it ended.
            text = _read(log_path)
            return next((mark for mark in marks if mark in text), None)
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.002)


def make_run(seat: Seat, *, request_id: str, env: Mapping[str, str] | None,
             conn: Any = None) -> Run:
    """Make the seat's run folder (`make_snapshot_run`) in the launching process's
    environment `env`. Raises `SeatRefused` with memory's words and fix, or the error."""
    api = memory_api()
    if api is None:
        from .compose.common import NotYet

        raise NotYet(ROW, f"{ROW} needs a memory that publishes its memory snapshot seat",
                     f"upgrade {names.distribution('memory')}, or leave {ROW} out")
    try:
        made = api.make_snapshot_run(seat.snapshot, launch_id=request_id,
                                     work_dir=seat.work_dir, notes_dir=seat.notes_dir,
                                     env=None if env is None else dict(env))
    except api.SnapshotRefused as exc:
        raise SeatRefused(ROW, exc.what, exc.fix or f"leave {ROW} out") from None
    return Run(made, request_id, env, conn=conn, name=seat.name)


def start_run(composition: Any, conn: Any, request_id: str, *,
              env: Mapping[str, str] | None) -> tuple[Run | None, Any]:
    """Make the run of a launch on a memory snapshot, its row written: `(run, None)`, or
    `(None, failed)` with the target's `Started` for the row ended `failed`; `(None,
    None)` for a launch on no snapshot."""
    seat = getattr(composition, "seat", None)
    if seat is None:
        return None, None
    from . import targets

    try:
        return make_run(seat, request_id=request_id, env=env, conn=conn), None
    except catalog.Refused as exc:
        why = f"the memory snapshot run could not be made: {exc.problem}; {exc.hint}"
    except OSError as exc:
        why = f"the memory snapshot run could not be made: {exc}"
    return None, targets.fail(conn, request_id, targets.SPAWN_FAILED, why)


def cwd_of(composition: Any, cwd: str) -> str:
    """Where the session starts: the seat's folder for a launch on a memory snapshot,
    else `cwd`."""
    seat = getattr(composition, "seat", None)
    return cwd if seat is None else seat.seat_dir


def _run_log(request_id: str, env: Mapping[str, str] | None) -> Path:
    from . import first

    return first.run_log(request_id, env)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


_spawn: Callable[..., Any] = proc.spawn


# -- the holder ---------------------------------------------------------------------------

def hold_main(argv: list[str]) -> int:
    """`hold LOCK PID STARTED`: open the lock file `LOCK` that is there, read-only, say
    it waits (`WAIT_LINE`), take the lock as soon as the launcher lets it go, check that
    the file it locked is still the one at `LOCK`, say so (`HELD_LINE`), and hold it until
    the process PID, started at STARTED, ends. Makes no folder and no file: a lock file
    gone, or no longer the one at its path, is a run removed (`GONE_LINE`, exit `GONE`).
    `NOT_HAD` when the lock wasn't had in `HOLD_WAIT_S`."""
    if len(argv) != 4 or argv[0] != HOLD:
        print("usage: python -m moxi_launcher.memory_seat hold LOCK PID STARTED",
              file=sys.stderr)
        return 2
    lock_path, target = argv[1], proc.ProcId(int(argv[2]), float(argv[3]))
    me = os.getpid()
    gone = GONE_LINE.format(holder=me, lock=lock_path)
    try:
        fd = os.open(lock_path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except (FileNotFoundError, NotADirectoryError):
        print(gone, flush=True)
        return GONE
    try:
        print(WAIT_LINE.format(holder=me, lock=lock_path), flush=True)
        deadline = time.monotonic() + HOLD_WAIT_S
        while not _try_lock(fd):
            if time.monotonic() >= deadline:
                print(f"memory snapshot: the run lock {lock_path} was not had in "
                      f"{HOLD_WAIT_S:g} s", flush=True)
                return NOT_HAD
            time.sleep(SPIN_S)
        if not _still_there(fd, lock_path):
            print(gone, flush=True)
            return GONE
        print(HELD_LINE.format(holder=me, lock=lock_path, pid=target.pid), flush=True)
        while proc.alive(target):
            time.sleep(POLL_S)
        return HELD
    finally:
        os.close(fd)  # the lock goes with the descriptor's last close


def _try_lock(fd: int) -> bool:
    """One try at the lock `moxi.files.lock` takes on `fd`'s file."""
    if WINDOWS:
        import msvcrt

        os.lseek(fd, files.LOCK_OFFSET, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _still_there(fd: int, path: str) -> bool:
    """Whether the file `fd` is open on is still the one at `path`."""
    try:
        held, there = os.fstat(fd), os.stat(path)
    except OSError:
        return False
    return held.st_nlink > 0 and (held.st_dev, held.st_ino) == (there.st_dev, there.st_ino)


if __name__ == "__main__":
    sys.exit(hold_main(sys.argv[1:]))
