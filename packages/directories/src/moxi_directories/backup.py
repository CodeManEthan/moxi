"""The backup pass: `moxi-directories-backup [KIND] [--settle]`, and the walk it takes.

A *walk* of a kind's root (`walk`) reads one metadata record per entry, following no
links, in sorted name order, and leaves out the root's marker file (`state.MARKER`). A
link is a symlink, or on Windows any reparse point Windows calls a name surrogate (a
symlink, a directory junction, a volume mount folder); it counts as a file, as a symlink
does. It gives the number of files, their total bytes, the bytes under each folder, the
number of names that are not valid Unicode (`Walk.odd_names`: a name holding a surrogate,
from bytes that are not UTF-8 on Linux or an unpaired UTF-16 surrogate on Windows), and the
*fingerprint*: a SHA-256 over every entry's path below the root, size, `st_mtime_ns` and
file id (`st_ino`), plus on Linux and macOS `st_ctime_ns`, which no copying tool can set
back. Windows has no change time in `os.stat`, so there an unchanged fingerprint holds
for at most `STALE_S` (24 hours): after that a pass runs the command anyway.

A pass looks after one kind, K. It has two locks in directories' runtime directory,
`backup-<K>.wait` and `backup-<K>.run` (`moxi.files.lock`, freed when the process dies):

1. It takes the wait lock without waiting; when another process holds it, it exits: that
   holder has not walked yet and will see everything this pass would.
2. With `--settle` (a pass a session event started) it holds the wait lock `SETTLE_S`
   seconds first, so every turn that ends in that minute finds it held and starts nothing.
3. It takes the run lock, waiting as long as it takes, then lets go of the wait lock.
4. It reads K's settings again and walks the root, recording the size in K's state file
   (not when that file can't be read: a pass writes nothing over it).
5. It runs no command when K has none or is backed up elsewhere, when the root doesn't
   exist, when the walk matches the last taken state (same root, same command, under 24
   hours old), or when the last attempt failed less than `backup_retry_minutes` ago.
   It runs the command only on a root known to be the folder the last taken state was
   of (`unproven`): a backup command can be a sync that deletes at the destination, and
   run on an empty or new folder it would leave the destination as bare. So:
   - a root that is the root of the last taken state but no longer holds the marker that
     state recorded (an unmounted disk can leave an empty folder in its place) is
     refused: that records a failure, with `MARKER_PROBLEM` and the words
     `marker_words` gives, and no command;
   - with no taken state, a taken state of another root, or a state file that can't be
     read, it runs nothing and records that as `asked` in K's state (not over a file
     that can't be read). That is no failure: there is no retry and no doctor record,
     and doctor's backup row asks for one `moxi directories backup K` by hand.
6. Otherwise it empties K's log, `backup-<K>.log` in directories' state directory, and
   runs the command through `moxi.proc.run` with no shell, in that directory, with
   `backup_timeout_minutes` as its deadline. `{root}` and `{name}` are replaced in each
   item as literal text; nothing else is. A first item that is not an absolute path is
   found with `moxi.paths.which`.
7. It reads K's settings again. Exit 0 records the walk as the last taken state (with the
   run's start time, the root, the command as set and the marker) and clears K's doctor
   record, `backup.<K>`. A failure (a non-zero exit, the deadline, a program not found)
   records it in K's state and as that doctor record, whose command is a run by hand,
   unless K no longer runs a command,
   and then the pass waits `backup_retry_minutes` (read again) and goes again from step 4
   without the retry-wait skip, at most `RETRIES` more times.

With no KIND, `moxi-directories-backup` starts one detached pass per kind that wants one
(enabled, and a command it runs or a cap above 0) and returns. `fire` is the trigger for
turns' `turn` and `gone` events; `by_hand` is what `moxi directories backup KIND` runs.

A run by hand on a root `unproven` names, or with a state file that can't be read, first
gives a `NewRoot`: the folder, its files and bytes, the last backup's root and file count
when they are known, and that a command that deletes at the destination leaves only
these files there. It goes on only when its caller's `on_new_root` says yes; then it
writes a fresh state file over one that can't be read, writes a new marker into a root
that lacks the recorded one, and runs the command.
"""

from __future__ import annotations

import hashlib
import os
import stat as stat_mode
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import state

MODULE = "directories"
#: The console script a pass runs as; `TIMERS["backup"]` names it.
SCRIPT = "moxi-directories-backup"
#: How long a pass a session event started holds the wait lock first.
SETTLE_S = 60.0
#: How long an unchanged fingerprint stands for the root, in seconds.
STALE_S = 24 * 3600.0
#: How many more times a pass runs a failing command.
RETRIES = 2
#: The flag of `moxi directories backup KIND` that backs up a root `unproven` names as it
#: is, with no question.
NEW_ROOT_FLAG = "--new-root"
#: `unproven`'s reasons, and a state file that can't be read.
NO_RECORD = "no-record"
OTHER_ROOT = "other-root"
MARKER_GONE = "marker-gone"
UNREADABLE = "unreadable"
#: Whether a walk takes the change time into the fingerprint.
_CHANGE_TIME = os.name != "nt"
#: The bit of a Windows reparse tag that marks a name surrogate, a reparse point that
#: names another file or folder (IsReparseTagNameSurrogate).
_NAME_SURROGATE = 0x20000000

# The clock and the wait, read through the module so tests can stand in for them.
_now = time.time
_sleep = time.sleep


@dataclass(frozen=True)
class Walk:
    """One walk of a root: the fingerprint, the file count, the total bytes, the bytes
    under each folder below the root, keyed by its path parts, and how many names are not
    valid Unicode."""

    fingerprint: str
    files: int
    size_bytes: int
    dir_bytes: Mapping[tuple[str, ...], int] = field(default_factory=dict)
    odd_names: int = 0


def walk(root: os.PathLike | str) -> Walk | None:
    """Walk `root` (see the module docstring); None when it is not a folder."""
    root = os.fspath(root)
    try:
        if not stat_mode.S_ISDIR(os.stat(root).st_mode):
            return None
    except (OSError, ValueError):
        return None
    digest = hashlib.sha256()
    files = size = odd = 0
    dir_bytes: dict[tuple[str, ...], int] = {}
    stack: list[tuple[str, tuple[str, ...]]] = [(root, ())]
    while stack:
        here, parts = stack.pop()
        try:
            names = sorted(os.listdir(here))
        except OSError as exc:
            digest.update(_line(parts, f"unreadable {exc.errno}"))
            continue
        below: list[tuple[str, tuple[str, ...]]] = []
        for name in names:
            if not parts and name == state.MARKER:
                continue
            entry = os.path.join(here, name)
            entry_parts = (*parts, name)
            if _odd(name):
                odd += 1
            try:
                st = os.lstat(entry)
            except OSError:
                continue
            fields = f"{st.st_size} {st.st_mtime_ns} {st.st_ino}"
            if _CHANGE_TIME:
                fields += f" {st.st_ctime_ns}"
            digest.update(_line(entry_parts, fields))
            if stat_mode.S_ISDIR(st.st_mode) and not _is_link(st):
                below.append((entry, entry_parts))
                continue
            files += 1
            size += st.st_size
            for depth in range(1, len(parts) + 1):
                key = parts[:depth]
                dir_bytes[key] = dir_bytes.get(key, 0) + st.st_size
        stack.extend(reversed(below))
    return Walk(digest.hexdigest(), files, size, dir_bytes, odd)


def _is_link(st: os.stat_result) -> bool:
    """Whether `os.lstat`'s record is of a link: a Windows name surrogate reports itself
    a folder there."""
    return bool(getattr(st, "st_reparse_tag", 0) & _NAME_SURROGATE)


def _odd(name: str) -> bool:
    """Whether `name` holds a surrogate, so it is not valid Unicode."""
    return any("\ud800" <= char <= "\udfff" for char in name)


def _line(parts: tuple[str, ...], fields: str) -> bytes:
    """One entry's line of the fingerprint: a Linux name keeps its own bytes through
    surrogateescape, and a surrogate that has no byte to stand for (an unpaired one in a
    Windows name) is encoded as it is."""
    text = "/".join(parts) + "\0" + fields + "\n"
    try:
        return text.encode("utf-8", "surrogateescape")
    except UnicodeEncodeError:
        return text.encode("utf-8", "surrogatepass")


# -- locks ---------------------------------------------------------------------------

def _lock_path(name: str, which: str, env: Mapping[str, str] | None = None) -> Path:
    import moxi.paths

    return moxi.paths.Layout(MODULE).runtime_dir(env, create=True) / f"backup-{name}.{which}"


def wait_lock(name: str, env: Mapping[str, str] | None = None) -> Path:
    """Kind `name`'s wait lock."""
    return _lock_path(name, "wait", env)


def run_lock(name: str, env: Mapping[str, str] | None = None) -> Path:
    """Kind `name`'s run lock."""
    return _lock_path(name, "run", env)


def wait_lock_held(name: str) -> bool:
    """Whether a process (this one included) holds kind `name`'s wait lock: tried
    without waiting, and let go at once when free."""
    from moxi import files

    try:
        with files.lock(wait_lock(name), timeout_s=0):
            return False
    except (files.LockTimeout, RuntimeError):
        return True


# -- one go-round ----------------------------------------------------------------------

@dataclass(frozen=True)
class Outcome:
    """What one go-round did: `state` is `taken`, `failed`, `refused` (the root lacks the
    marker of the folder last taken), `asked` (the root is not known to be the folder
    last taken, and no word was given to back it up as it is), `blocked` (the kind is
    held, or its command names an archive) or `skipped`, with a sentence."""

    state: str
    detail: str


def current(name: str):
    """Kind `name`'s settings as they stand now, or None when it is gone, turned off or
    its file can't be read."""
    from moxi.config import ConfigError

    from . import kinds

    try:
        kind = kinds.get(name)
    except ConfigError:
        return None
    return kind if kind is not None and kind.enabled else None


def command(kind) -> list[str]:
    """Kind `kind`'s backup command with `{root}` and `{name}` replaced as literal text."""
    from .guard import expanded_argv

    return expanded_argv(kind)


def pass_block(kind):
    """Why a pass must not run for `kind`, or None.

    A held kind, and a command whose local absolute argument overlaps an archive, are
    refused before a lock, a walk, a marker or the command. The state is `blocked`, which
    is not the run lock's `held`."""
    if kind.is_held:
        return Outcome("blocked", "; ".join(kind.hold))
    from . import kinds
    from .guard import argv_problem

    archives = [os.fspath(archive) for item in kinds.read() for archive in item.archives]
    problem = argv_problem(kind, archives)
    if problem is not None:
        return Outcome("blocked", problem)
    return None


def unchanged(held: Mapping, kind, found: Walk, now: float) -> bool:
    """Whether `found` matches kind `kind`'s last taken state: the same fingerprint, root
    and command, taken under `STALE_S` ago."""
    taken = held.get("taken")
    if not isinstance(taken, dict):
        return False
    at = taken.get("at")
    return (taken.get("fingerprint") == found.fingerprint
            and taken.get("root") == str(kind.root)
            and taken.get("command") == list(kind.backup)
            and isinstance(at, (int, float)) and 0 <= now - at < STALE_S)


def marker_gone(held: Mapping, kind) -> bool:
    """Whether the root is the one last taken but lacks the marker that state recorded."""
    taken = held.get("taken")
    if not isinstance(taken, dict) or taken.get("root") != str(kind.root):
        return False
    marker = taken.get("marker")
    return bool(marker) and state.read_marker(kind.root) != marker


def marker_refusal(kind) -> str:
    """The sentence for a root missing its marker."""
    return (f"the root {kind.root} is not the folder last backed up: it lacks the marker "
            f"file {state.MARKER} that folder held (a disk not mounted?), so the command "
            "is not run")


def new_root_fix(kind) -> str:
    """The words for backing up kind `kind`'s root as it is: what the flag does, then the
    command."""
    from moxi.terminal import pasted_line

    command = pasted_line(["moxi", "directories", "backup", kind.name, NEW_ROOT_FLAG])
    return ("back it up as it is now, so that a command that deletes at the destination "
            f"(such as rclone sync) leaves only its files there: {command}")


def marker_fix(kind) -> str:
    """The fix for a root missing its marker, as the refusal of a run by hand prints it."""
    return f"mount the disk that holds the root; if this folder is the root now, " \
           f"{new_root_fix(kind)}"


#: The sentence for a root missing its marker, doctor's row and the failure record alike.
MARKER_PROBLEM = ("The root folder is not the folder last backed up, perhaps a disk not "
                  "mounted, so passes run nothing")


def marker_words(kind) -> str:
    """What to do about a root missing its marker, in words that hold the command whole:
    the command alone backs up whatever the folder holds now, so it is no fix's command."""
    return ("Mount the disk that holds the root, or, if this folder is the root now, "
            f"{new_root_fix(kind)}")


def root_gone_words(kind) -> str:
    """What to do about a root that was backed up and is gone, in words that hold the
    command whole, as `marker_words` does."""
    return ("Mount the disk that holds the root, or, if you removed it on purpose, make "
            f"the folder and {new_root_fix(kind)}")


def unproven(held: Mapping, kind) -> str | None:
    """Why kind `kind`'s root is not known to be the folder its last taken state in
    `held` was of, or None when it is: `NO_RECORD` (no taken state), `OTHER_ROOT` (the
    state was of another root) or `MARKER_GONE` (`marker_gone`). A taken state of this
    root that recorded no marker (one Moxi could not write there) counts as known."""
    taken = held.get("taken")
    if not isinstance(taken, dict):
        return NO_RECORD
    if taken.get("root") != str(kind.root):
        return OTHER_ROOT
    if marker_gone(held, kind):
        return MARKER_GONE
    return None


def _asked_detail(kind, held: Mapping, reason: str,
                  unreadable: state.Unreadable | None = None) -> str:
    """The sentence of an automatic pass that ran nothing for `reason`."""
    if unreadable is not None:
        why = f"the state file {unreadable.path} can't be read ({unreadable.why})"
    elif reason == OTHER_ROOT:
        why = (f"the root is now {kind.root}, and the last backup that worked was of "
               f"{held['taken'].get('root')}")
    else:
        why = f"no backup of {kind.root} that worked is recorded on this machine"
    return (f"{why}, so passes run nothing until one moxi directories backup {kind.name} "
            "by hand")


@dataclass(frozen=True)
class NewRoot:
    """What a run by hand says before it backs up a root not known to be the folder last
    taken: `reason` (one of `unproven`'s, or `UNREADABLE`), `root` (the folder), `lines`
    (the words, said before the run goes on or stops) and `stop` (the sentence when no
    word is given)."""

    reason: str
    root: str
    lines: tuple[str, ...]
    stop: str


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def new_root_notice(kind, found: Walk, held: Mapping,
                    unreadable: state.Unreadable | None = None) -> NewRoot | None:
    """The `NewRoot` for a run by hand of kind `kind`, whose root walked as `found`, with
    state `held` or a state file that can't be read; None when the root is known."""
    reason = UNREADABLE if unreadable is not None else unproven(held, kind)
    if reason is None:
        return None
    taken = held.get("taken") if isinstance(held.get("taken"), dict) else None
    if reason == UNREADABLE:
        head = (f"the state file {unreadable.path} can't be read ({unreadable.why}), so "
                "the last backup is not known; going on writes a fresh state file")
    elif reason == MARKER_GONE:
        head = (f"the root lacks the marker file {state.MARKER} the folder last backed up "
                "held (a disk not mounted?)")
    elif reason == OTHER_ROOT:
        head = "the root has changed since the last backup that worked"
    else:
        head = "no backup that worked is recorded on this machine"
    lines = [f"{kind.name}: {head}", f"  the folder: {kind.root}"]
    if found.files == 0:
        lines.append("  it is empty: it holds no files")
    else:
        lines.append(f"  it holds {_count(found.files, 'file')}, "
                     f"{_count(found.size_bytes, 'byte')}")
    if taken is not None and isinstance(taken.get("root"), str):
        last = f"  the last backup that worked was of {taken['root']}"
        files = taken.get("files")
        if isinstance(files, int) and not isinstance(files, bool):
            last += f", {_count(files, 'file')}"
        lines.append(last)
    elif reason == UNREADABLE:
        lines.append("  the last backup that worked is not known")
    else:
        lines.append("  the last backup that worked: none recorded here")
    warning = ("  a command that deletes at the destination, such as rclone sync, leaves "
               "only these files there")
    if found.files == 0:
        warning += ": it leaves the destination empty"
    lines.append(warning)
    if reason == MARKER_GONE:
        stop = f"{marker_refusal(kind)}; {marker_fix(kind)}"
    else:
        stop = (f"the command is not run: {head}; to back up {kind.root} as it is, give "
                f"{NEW_ROOT_FLAG}: moxi directories backup {kind.name} {NEW_ROOT_FLAG}")
    return NewRoot(reason, str(kind.root), tuple(lines), stop)


def _held(name: str) -> tuple[dict, state.Unreadable | None]:
    """Kind `name`'s state, and the `Unreadable` of a state file that can't be read (then
    the state is `{}`)."""
    try:
        return state.read(name, strict=True), None
    except state.Unreadable as exc:
        return {}, exc


def _retry_waiting(held: Mapping, kind, now: float) -> bool:
    failed = held.get("failed")
    if not isinstance(failed, dict):
        return False
    at = failed.get("at")
    return isinstance(at, (int, float)) and 0 <= now - at < kind.backup_retry_minutes * 60


def go_round(kind, *, automatic: bool, retry_wait: bool = True) -> Outcome:
    """Steps 4 to 7 once for kind `kind`. `automatic` is a pass's go-round; without it (by
    hand) the walk, the retry wait and the root's check don't stop the run, and a state
    file that can't be read is replaced by a fresh one: `by_hand` asks first.
    `retry_wait` is false on a pass's own retries.

    A held kind or a command that names an archive returns before the walk. An automatic
    pass records that as skipped; a pass by hand records it as blocked."""
    blocked = pass_block(kind)
    if blocked is not None:
        if automatic:
            return Outcome("skipped", blocked.detail)
        return blocked
    now = _now()
    found = walk(kind.root)
    held, unreadable = _held(kind.name)
    if found is not None and unreadable is None:
        _measured(kind, found, now)
    if kind.backed_up_elsewhere:
        return Outcome("skipped", "backed up elsewhere")
    if not kind.backup:
        return Outcome("skipped", "no backup command")
    if found is None:
        return Outcome("skipped", f"the root {kind.root} doesn't exist yet: nothing to "
                                  "back up")
    if automatic:
        if unreadable is not None:
            return Outcome("asked", _asked_detail(kind, held, UNREADABLE, unreadable))
        if unchanged(held, kind, found, now):
            return Outcome("skipped", "nothing changed since the last backup")
        if retry_wait and _retry_waiting(held, kind, now):
            return Outcome("skipped", "the last attempt failed under "
                                      f"{kind.backup_retry_minutes} minutes ago")
        why = unproven(held, kind)
        if why == MARKER_GONE:
            reason = marker_refusal(kind)
            _failed(kind.name, reason, now, problem=MARKER_PROBLEM,
                    fix_words=marker_words(kind))
            return Outcome("refused", reason)
        if why is not None:
            detail = _asked_detail(kind, held, why)
            _asked(kind, detail, now)
            return Outcome("asked", detail)
    elif unreadable is not None:
        state.write_fresh(kind.name)
        _measured(kind, found, now)
    marker = state.read_marker(kind.root)
    if marker is None or (not automatic and marker_gone(held, kind)):
        try:
            marker = state.write_marker(kind.root)
        except OSError:
            marker = None
    ok, reason = _run(kind)
    after = current(kind.name)
    if ok:
        def take(held: dict) -> dict:
            held.pop("failed", None)
            held.pop("asked", None)
            held["taken"] = {"at": now, "root": str(kind.root),
                             "fingerprint": found.fingerprint, "files": found.files,
                             "bytes": found.size_bytes, "command": list(kind.backup),
                             "marker": marker}
            return held

        state.change(kind.name, take)
        import moxi.doctor

        moxi.doctor.clear(MODULE, f"backup.{kind.name}")
        return Outcome("taken", f"backed up {kind.root}")
    if after is None or not after.runs_command:
        return Outcome("skipped", f"the backup failed ({reason}), and the kind no longer "
                                  "runs a command, so nothing is recorded")
    _failed(kind.name, reason, _now(),
            problem="The last backup run of this directory kind failed",
            fix_words="Mend what the reason names, then back it up again by hand",
            fix_command=["moxi", "directories", "backup", kind.name])
    return Outcome("failed", reason)


def _measured(kind, found: Walk, now: float) -> None:
    def put(held: dict) -> dict:
        held["measured"] = {"at": now, "root": str(kind.root), "files": found.files,
                            "bytes": found.size_bytes}
        return held

    state.change(kind.name, put)
    if found.files > 0 and not state.was_seen(kind.name, kind.root):
        state.note_seen(kind.name, kind.root)


def _failed(name: str, reason: str, now: float, *, problem: str, fix_words: str,
            fix_command: list[str] | None = None) -> None:
    """Record a failed attempt in kind `name`'s state (not over a file that can't be
    read) and as its doctor record, with the caller's `problem`, `fix_words` and
    `fix_command`."""
    import moxi.doctor

    try:
        state.change(name, lambda held: {**held, "failed": {"at": now, "reason": reason}})
    except state.Unreadable:
        pass
    moxi.doctor.record(MODULE, f"directory kind {name}: the backup failed: {reason}",
                       key=f"backup.{name}", problem=problem, fix_words=fix_words,
                       fix_command=fix_command)


def _asked(kind, detail: str, now: float) -> None:
    """Record in kind `kind`'s state that a pass ran nothing until a run by hand."""
    entry = {"at": now, "root": str(kind.root), "reason": detail}
    try:
        state.change(kind.name, lambda held: {**held, "asked": entry})
    except state.Unreadable:
        pass


def _run(kind) -> tuple[bool, str]:
    """Run kind `kind`'s command into its emptied log: `(ok, reason)`."""
    import moxi.paths
    import moxi.proc
    from moxi import files

    argv = command(kind)
    program = argv[0]
    if not os.path.isabs(program):
        found = moxi.paths.which(program)
        if found is None:
            return False, (f"the backup program {program} is not found on this PATH; give "
                           "its absolute path")
        argv[0] = found
    log = state.log_file(kind.name)
    work_dir = state.state_dir()
    work_dir.mkdir(parents=True, exist_ok=True)
    files.atomic_write(log, b"")
    try:
        done = moxi.proc.run(argv, timeout_s=kind.backup_timeout_minutes * 60.0,
                             cwd=str(work_dir), output=log)
    except subprocess.TimeoutExpired:
        return False, (f"stopped after {kind.backup_timeout_minutes} minutes, its "
                       "timeout")
    except OSError as exc:
        return False, f"could not start {program}: {exc}"
    if done.returncode == 0:
        return True, ""
    reason = f"exited {done.returncode}"
    last = _last_line(log)
    return False, reason + (f": {last}" if last else "")


def _last_line(log: Path) -> str:
    try:
        text = log.read_bytes()[-4096:].decode("utf-8", "replace")
    except OSError:
        return ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:200] if lines else ""


# -- a pass ----------------------------------------------------------------------------

def run_pass(name: str, *, settle: bool) -> int:
    """One pass for kind `name` (steps 1 to 7): 0, or 1 when its last go-round failed.

    A held kind, or a command that names an archive, is skipped before the lock."""
    from moxi import files

    kind = current(name)
    if kind is not None and pass_block(kind) is not None:
        return 0
    waiting = files.lock(wait_lock(name), timeout_s=0)
    try:
        waiting.__enter__()
    except files.LockTimeout:
        return 0
    try:
        if settle:
            _sleep(SETTLE_S)
        running = files.lock(run_lock(name))
        running.__enter__()
    finally:
        waiting.__exit__(None, None, None)
    try:
        return _go_rounds(name)
    finally:
        running.__exit__(None, None, None)


def _go_rounds(name: str) -> int:
    for attempt in range(RETRIES + 1):
        kind = current(name)
        if kind is None or not kind.wants_pass:
            return 0
        outcome = go_round(kind, automatic=True, retry_wait=attempt == 0)
        if outcome.state == "refused":
            return 1
        if outcome.state != "failed":
            return 0
        if attempt == RETRIES:
            return 1
        kind = current(name)
        if kind is None or not kind.runs_command:
            return 0
        _sleep(kind.backup_retry_minutes * 60.0)
    return 1


def _spawn(name: str, *, settle: bool) -> int:
    import moxi.paths
    import moxi.proc

    work_dir = state.state_dir()
    work_dir.mkdir(parents=True, exist_ok=True)
    argv = [str(moxi.paths.script(SCRIPT)), *(["--settle"] if settle else []), name]
    return moxi.proc.spawn(argv, detached=True, output=os.devnull, cwd=str(work_dir))


def start_all(*, settle: bool) -> list[str]:
    """Start one detached pass per kind that wants one; the kinds started."""
    from moxi.config import ConfigError

    from . import kinds

    try:
        found = kinds.read()
    except ConfigError:
        return []
    started = []
    for kind in found:
        if kind.wants_pass and pass_block(kind) is None:
            _spawn(kind.name, settle=settle)
            started.append(kind.name)
    return started


def fire(event) -> None:
    """turns' `turn` and `gone` row: for each kind that wants a pass whose wait lock is
    free, start a settling pass, detached. Nothing while `backup.session_end` is off."""
    from moxi.config import ConfigError

    from . import kinds, settings

    try:
        if not settings.read()["backup.session_end"]:
            return None
        found = kinds.read()
    except ConfigError:
        return None
    for kind in found:
        if kind.wants_pass and pass_block(kind) is None and not wait_lock_held(kind.name):
            _spawn(kind.name, settle=True)
    return None


# -- by hand -----------------------------------------------------------------------------

def by_hand(name: str, *, on_new_root: Callable[[NewRoot], bool] | None = None
            ) -> Outcome:
    """`moxi directories backup KIND`: steps 4, 6 and 7 once, with the run lock tried
    without waiting. Raises `ValueError` for a kind there is none of or turned off, and
    `moxi.files.LockTimeout` when a pass holds the run lock.

    On a root that is not known to be the folder last taken (`new_root_notice`), the
    `NewRoot` goes to `on_new_root` first, under the run lock; the run goes on only when
    it answers yes. With no `on_new_root`, or a no, nothing runs and the outcome is
    `asked`, with the notice's `stop`."""
    from moxi import files

    from . import kinds

    kind = kinds.get(name)
    if kind is None:
        raise ValueError(f"there is no directory kind {name!r}")
    if not kind.enabled:
        raise ValueError(f"directory kind {name} is turned off (kinds.{name}.enabled)")
    blocked = pass_block(kind)
    if blocked is not None:
        return blocked
    if kind.backed_up_elsewhere:
        import moxi.doctor

        moxi.doctor.clear(MODULE, f"backup.{name}")
        return Outcome("skipped", f"{name} is backed up outside Moxi, by "
                                  f"kinds.{name}.backed_up_elsewhere: nothing run")
    if not kind.backup:
        return Outcome("skipped", f"{name} has no backup command (kinds.{name}.backup)")
    with files.lock(run_lock(name), timeout_s=0):
        found = walk(kind.root)
        if found is not None:
            held, unreadable = _held(name)
            notice = new_root_notice(kind, found, held, unreadable)
            if notice is not None and (on_new_root is None or not on_new_root(notice)):
                return Outcome("asked", notice.stop)
        return go_round(kind, automatic=False)


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog=SCRIPT, description="One backup pass of a directory kind, as the timer and "
        "a session's turn run it. Run moxi directories backup to back up by hand.")
    parser.add_argument("kind", nargs="?", metavar="KIND",
                        help="the kind; none starts a pass for each kind that wants one")
    parser.add_argument("--settle", action="store_true",
                        help="hold the wait lock a minute first, as a session event's pass "
                             "does")
    args = parser.parse_args(argv)
    if args.kind is None:
        start_all(settle=args.settle)
        return 0
    return run_pass(args.kind, settle=args.settle)


__all__ = ["SCRIPT", "SETTLE_S", "STALE_S", "RETRIES", "NEW_ROOT_FLAG", "NO_RECORD",
           "OTHER_ROOT", "MARKER_GONE", "UNREADABLE", "Walk", "Outcome", "NewRoot", "walk",
           "wait_lock", "run_lock", "wait_lock_held", "current", "command", "pass_block",
           "unchanged", "marker_gone", "marker_refusal", "new_root_fix", "marker_fix",
           "MARKER_PROBLEM", "marker_words", "root_gone_words",
           "unproven", "new_root_notice", "go_round", "run_pass", "start_all", "fire",
           "by_hand", "main"]
