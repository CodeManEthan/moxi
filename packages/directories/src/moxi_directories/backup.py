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
4. It reads K's settings again and walks the root, recording the size in K's state file.
5. It runs no command when K has none or is backed up elsewhere, when the root doesn't
   exist, when the walk matches the last taken state (same root, same command, under 24
   hours old), or when the last attempt failed less than `backup_retry_minutes` ago.
   It refuses to run when the root is the root of the last taken state but no longer
   holds the marker that state recorded: an unmounted disk can leave an empty folder in
   its place, and a sync command run there would empty the destination. That records a
   failure, and `moxi directories backup K` (which writes a new marker) is the way past.
6. Otherwise it empties K's log, `backup-<K>.log` in directories' state directory, and
   runs the command through `moxi.proc.run` with no shell, in that directory, with
   `backup_timeout_minutes` as its deadline. `{root}` and `{name}` are replaced in each
   item as literal text; nothing else is. A first item that is not an absolute path is
   found with `moxi.paths.which`.
7. It reads K's settings again. Exit 0 records the walk as the last taken state (with the
   run's start time, the root, the command as set and the marker) and clears K's doctor
   record, `backup.<K>`. A failure (a non-zero exit, the deadline, a program not found)
   records it in K's state and as that doctor record, unless K no longer runs a command,
   and then the pass waits `backup_retry_minutes` (read again) and goes again from step 4
   without the retry-wait skip, at most `RETRIES` more times.

With no KIND, `moxi-directories-backup` starts one detached pass per kind that wants one
(enabled, and a command it runs or a cap above 0) and returns. `fire` is the trigger for
turns' `turn` and `gone` events; `by_hand` is what `moxi directories backup KIND` runs.
"""

from __future__ import annotations

import hashlib
import os
import stat as stat_mode
import subprocess
import time
from collections.abc import Mapping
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
    """What one go-round did: `state` is `taken`, `failed`, `refused` (the root is not the
    folder last taken), `blocked` (the kind is held, or its command names an archive) or
    `skipped`, with a sentence."""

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


def _retry_waiting(held: Mapping, kind, now: float) -> bool:
    failed = held.get("failed")
    if not isinstance(failed, dict):
        return False
    at = failed.get("at")
    return isinstance(at, (int, float)) and 0 <= now - at < kind.backup_retry_minutes * 60


def go_round(kind, *, automatic: bool, retry_wait: bool = True) -> Outcome:
    """Steps 4 to 7 once for kind `kind`. `automatic` is a pass's go-round; without it (by
    hand) the walk, the retry wait and the marker don't stop the run. `retry_wait` is
    false on a pass's own retries.

    A held kind or a command that names an archive returns before the walk. An automatic
    pass records that as skipped; a pass by hand records it as blocked."""
    blocked = pass_block(kind)
    if blocked is not None:
        if automatic:
            return Outcome("skipped", blocked.detail)
        return blocked
    now = _now()
    found = walk(kind.root)
    if found is not None:
        _measured(kind, found, now)
    if kind.backed_up_elsewhere:
        return Outcome("skipped", "backed up elsewhere")
    if not kind.backup:
        return Outcome("skipped", "no backup command")
    if found is None:
        return Outcome("skipped", f"the root {kind.root} doesn't exist yet: nothing to "
                                  "back up")
    held = state.read(kind.name)
    if automatic:
        if unchanged(held, kind, found, now):
            return Outcome("skipped", "nothing changed since the last backup")
        if retry_wait and _retry_waiting(held, kind, now):
            return Outcome("skipped", "the last attempt failed under "
                                      f"{kind.backup_retry_minutes} minutes ago")
        if marker_gone(held, kind):
            reason = marker_refusal(kind)
            _failed(kind.name, reason, now)
            return Outcome("refused", reason)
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
    _failed(kind.name, reason, _now())
    return Outcome("failed", reason)


def _measured(kind, found: Walk, now: float) -> None:
    def put(held: dict) -> dict:
        held["measured"] = {"at": now, "root": str(kind.root), "files": found.files,
                            "bytes": found.size_bytes}
        return held

    state.change(kind.name, put)
    if found.files > 0 and not state.was_seen(kind.name, kind.root):
        state.note_seen(kind.name, kind.root)


def _failed(name: str, reason: str, now: float) -> None:
    import moxi.doctor

    state.change(name, lambda held: {**held, "failed": {"at": now, "reason": reason}})
    moxi.doctor.record(MODULE, f"directory kind {name}: the backup failed: {reason}",
                       key=f"backup.{name}", fix=f"moxi directories backup {name}")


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

def by_hand(name: str) -> Outcome:
    """`moxi directories backup KIND`: steps 4, 6 and 7 once, with the run lock tried
    without waiting. Raises `ValueError` for a kind there is none of or turned off, and
    `moxi.files.LockTimeout` when a pass holds the run lock."""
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


__all__ = ["SCRIPT", "SETTLE_S", "STALE_S", "RETRIES", "Walk", "Outcome", "walk",
           "wait_lock", "run_lock", "wait_lock_held", "current", "command", "pass_block",
           "unchanged", "marker_gone", "marker_refusal", "go_round", "run_pass",
           "start_all", "fire", "by_hand", "main"]
