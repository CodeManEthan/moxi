"""A temp folder of its own for each command rounds runs that runs a project's tests.

pytest keeps every run's temp tree in one folder, `pytest-of-<user>`, under the root
`PYTEST_DEBUG_TEMPROOT` names, else under the system temp folder, and one run's end can
remove another's live tree there. So each such command (the repo's check in every form, a
lane's run on its machine, the lander's candidate runs, a pre-check part) gets
`PYTEST_DEBUG_TEMPROOT` at a folder made for it alone. Nothing else in its environment
changes: `TMPDIR` and `MOXI_TEST_TEMP` stay as the caller set them.

**Where it sits** (`place`). The candidates, in order: the folder the caller's
`PYTEST_DEBUG_TEMPROOT` names, the system temp folder, and, but on Windows, `SHORT_PLACE`.
One inside Moxi's own places (the roots of the core and of rounds) is never used, since a
test run that imports Moxi may not write there. The first that fits is taken (`_fits`): its
resolved path leaves room under the core's `SOCKET_MAX` for this folder's name and for
`TEST_TREE_MAX_BYTES`, so the deepest Unix socket a nested test run makes can still be
bound. When none fits, the last candidate left is taken: `SHORT_PLACE`, or on Windows,
where Python makes no Unix sockets, the system temp folder. When every candidate is inside
Moxi's places, the command is refused before anything is made.

**The folder** (`held`) is `mxc-` and 6 of `[a-z0-9]`, private to its owner. Its owner
record is the lock file `<folder>.lock` beside it, held while the command runs.

**Its end** (`TempDir.ended`):

- Exit 0: the folder goes.
- Any other end, the time limit included: a folder that holds anything is kept, with a
  record beside it, `<folder>.kept`: when it was kept, the command, its working folder and
  its output file, and, when the folder is not in the first place asked for because that
  path is too long, which place was passed over and why. The newest `KEPT_DIRS` kept in a
  place stay and older ones go. An empty folder goes.
- A command that went on detached: the folder stays with its lock free, and the sweep
  takes it once no process uses it.
- No end told, as when the command couldn't start or the caller interrupted it: the folder
  goes.

**The sweep** (`sweep`), run before each folder is made, reads the `mxc-` names of its
place that carry a lock file or a kept record and are this user's own. One whose lock is
held is live and is left. One whose lock is free and which has no kept record was left by
a killed command or a detached one: it goes once no process of the user's works in it or
names it in an argument or an environment value. A removal is made only while holding the
folder's lock. A folder with neither file beside it is never touched, and neither is
anything under another name. What can't be removed stays, with a free lock and no kept
record, for the next sweep.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import stat
import string
import sys
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from moxi import files, owned
from moxi import paths as core_paths

from . import check_line, paths
from .errors import RoundsError

_WINDOWS = sys.platform == "win32"

#: What a command's temp folder is named, before its random part.
DIR_PREFIX = "mxc-"
#: The short place: not `$TMPDIR`, which on macOS is long itself. Windows has none.
SHORT_PLACE = "/tmp"
#: How many failed commands' folders a place keeps, the newest.
KEPT_DIRS = 3

_NAME_CHARS = string.ascii_lowercase + string.digits
_RANDOM_CHARS = 6
_DIR_NAME = re.compile(re.escape(DIR_PREFIX) + rf"[a-z0-9]{{{_RANDOM_CHARS}}}")
_LOCK = ".lock"
_KEPT = ".kept"
#: How many names `held` tries before it gives up.
_NAME_TRIES = 100


# -- where the folder sits ------------------------------------------------------------------

@dataclass(frozen=True)
class Place:
    """Where a command's folder goes: `path`, resolved; and, when a place asked for
    earlier was passed over for its length, that place (`over`) and `why`."""

    path: Path
    over: str | None = None
    why: str | None = None


def _room_bytes() -> int:
    """The longest resolved path, in bytes, of a place that fits."""
    name_bytes = len(os.sep) + len(DIR_PREFIX) + _RANDOM_CHARS
    return core_paths.SOCKET_MAX - 1 - core_paths.TEST_TREE_MAX_BYTES - name_bytes


def _fits(place_dir: str | os.PathLike) -> bool:
    """Whether a folder made in `place_dir` leaves room for the deepest Unix socket of a
    test run nested in it, by the place's resolved path in bytes."""
    return _bytes(place_dir) <= _room_bytes()


def _bytes(place_dir: str | os.PathLike) -> int:
    return len(os.fsencode(os.path.realpath(place_dir)))


def place(env: Mapping[str, str]) -> Place:
    """Where the folder of a command run with `env` goes (module doc). Raises
    `RoundsError` when no candidate is a folder outside Moxi's own places."""
    inside: list[str] = []
    outside: list[str] = []
    taken = _moxi_roots()
    for one in _candidates(env):
        (inside if _is_inside(one, taken) else outside).append(one)
    if not outside:
        why, where = "no temp folder was found", "that you can write to"
        if inside:
            why = f"{' and '.join(inside)} {'is' if len(inside) == 1 else 'are'} inside " \
                  "Moxi's own folders"
            where = f"outside {' and '.join(inside)}"
        raise RoundsError(
            f"the command has no place for a temp folder of its own: {why}",
            f"set TMPDIR or {core_paths.PYTEST_DEBUG_TEMPROOT_ENV} to a folder {where}")
    chosen = next((one for one in outside if _fits(one)), outside[-1])
    over = outside[0]
    if chosen == over:
        return Place(Path(os.path.realpath(chosen)))
    return Place(Path(os.path.realpath(chosen)), over,
                 f"its resolved path is {_bytes(over)} bytes, and a test's Unix socket "
                 f"fits only under one of at most {_room_bytes()}")


def _candidates(env: Mapping[str, str]) -> list[str]:
    """Each folder that is there, of the caller's, the system's and the short place."""
    asked = [env.get(core_paths.PYTEST_DEBUG_TEMPROOT_ENV)]
    try:
        asked.append(tempfile.gettempdir())
    except OSError:
        pass  # no system temp folder can be written to
    if not _WINDOWS:
        asked.append(SHORT_PLACE)
    return list(dict.fromkeys(os.path.abspath(one) for one in asked
                              if one and os.path.isdir(one)))


def _moxi_roots() -> list[str]:
    """The core's five roots and rounds' own five directories, resolved, as this process
    places them."""
    core = core_paths.core()
    found = (core.data_root(), core.state_root(), core.cache_root(), core.config_root(),
             core.runtime_root(), paths.data_dir(), paths.state_dir(), paths.cache_dir(),
             paths.config_dir(), paths.runtime_dir())
    return [os.path.normcase(os.path.realpath(one)) for one in found]


def _is_inside(place_dir: str, roots: list[str]) -> bool:
    real = Path(os.path.normcase(os.path.realpath(place_dir)))
    return any(real.is_relative_to(root) for root in roots)


# -- the folder -----------------------------------------------------------------------------

@dataclass
class TempDir:
    """A running command's temp folder: its `path`, the `env` to run the command with,
    and `ended`, to call once the command has ended."""

    path: Path
    env: dict[str, str]
    _about: dict
    _lock: ExitStack = field(repr=False)
    _is_ended: bool = False

    def ended(self, code: int | None, *, detached: bool = False) -> None:
        """The command ended with `code` (None at its time limit), or went on `detached`:
        remove, keep or leave the folder (module doc). It never raises for a folder that
        can't be removed or recorded: the next sweep takes that one."""
        if self._is_ended:
            return
        self._is_ended = True
        if detached:
            self._lock.close()
            return
        if code != 0 and _holds_anything(self.path) and self._keep():
            self._lock.close()
            check_line.remove(_lock_file(self.path))
            _trim_kept(self.path.parent)
            return
        _remove_dir(self.path, self._lock)

    def _keep(self) -> bool:
        """Write the kept record; whether it was written."""
        now = datetime.now(timezone.utc).isoformat(timespec="microseconds")  # noqa: MX7 -- a stored UTC stamp
        try:
            files.atomic_write(_kept_file(self.path),
                               json.dumps({"kept": now, **self._about}) + "\n")
        except OSError:
            return False
        return True


@contextmanager
def held(env: Mapping[str, str], *, about: Mapping | None = None) -> Iterator[TempDir]:
    """A temp folder for one command, held for the length of the block: the place swept,
    the folder made, and `TempDir.env`, a copy of `env` with `PYTEST_DEBUG_TEMPROOT` at
    the folder. `about` (the command, its working folder, its output file) goes into the
    record of a folder that is kept. A block that ends with `TempDir.ended` not called
    removes the folder. Raises `RoundsError` as `place` does, and `OSError` when the
    folder can't be made."""
    where = place(env)
    sweep(where.path)
    path, lock = _make(where.path)
    record = {**(about or {}), "place": str(where.path)}
    if where.over is not None:
        record.update(over=where.over, why=where.why)
    made = TempDir(path, {**env, core_paths.PYTEST_DEBUG_TEMPROOT_ENV: str(path)},
                   record, lock)
    try:
        yield made
    finally:
        made.ended(0)


def _make(place_dir: Path) -> tuple[Path, ExitStack]:
    """A new folder in `place_dir`, its lock taken first, and the hold of that lock."""
    for _ in range(_NAME_TRIES):
        name = DIR_PREFIX + "".join(secrets.choice(_NAME_CHARS)
                                    for _ in range(_RANDOM_CHARS))
        path = place_dir / name
        if any(os.path.lexists(one) for one in (path, _lock_file(path), _kept_file(path))):
            continue
        lock = _take(path)
        if lock is None:
            continue
        # A sweep that met the new lock file before it was locked may have removed it.
        if not os.path.lexists(_lock_file(path)):
            lock.close()
            continue
        try:
            os.mkdir(path, 0o700)
        except BaseException as exc:
            _drop_lock(path, lock)
            if isinstance(exc, FileExistsError):
                continue
            raise
        return path, lock
    raise FileExistsError(f"no free name for a temp folder in {place_dir}")


# -- the sweep ------------------------------------------------------------------------------

def sweep(place_dir: Path) -> None:
    """Remove what ended commands left in `place_dir` (module doc)."""
    for path in _named(place_dir, _LOCK):
        if not _is_own(_lock_file(path), stat.S_ISREG):
            continue
        lock = _hold(path)
        if lock is None:
            continue
        with lock:
            # A kept folder here is one whose rounds was killed before this file went.
            if os.path.lexists(_kept_file(path)) or not os.path.lexists(path):
                _drop_lock(path, lock)
            elif _is_own(path, stat.S_ISDIR) and not _in_use(path):
                _remove_dir(path, lock)
    _trim_kept(place_dir)


def _in_use(path: Path) -> bool:
    """Whether a process of the user's works in `path` or names it, read now: with its
    lock held, a command that went on detached had started all it left before the read."""
    return bool(owned.Processes(reads=(owned.cwd, owned.argument_words,
                                       owned.env_values)).using([path]))


def _trim_kept(place_dir: Path) -> None:
    """Remove all but the newest `KEPT_DIRS` kept folders of `place_dir`, and each kept
    record with no folder."""
    found = []
    for path in _named(place_dir, _KEPT):
        if not _is_own(_kept_file(path), stat.S_ISREG):
            continue
        if not os.path.lexists(path):
            check_line.remove(_kept_file(path))
        elif _is_own(path, stat.S_ISDIR):
            found.append((_kept_at(path), path))
    for _at, path in sorted(found, reverse=True)[KEPT_DIRS:]:
        lock = _hold(path)
        if lock is not None:
            with lock:
                _remove_dir(path, lock)


def _kept_at(path: Path) -> str:
    """When the folder was kept, as its record says; "", the oldest, when that can't be
    read."""
    try:
        found = json.loads(_kept_file(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    at = found.get("kept") if isinstance(found, dict) else None
    return at if isinstance(at, str) else ""


def _named(place_dir: Path, suffix: str) -> list[Path]:
    """The folder each `mxc-` file of `place_dir` ending in `suffix` goes with, whether or
    not the folder is there."""
    try:
        names = os.listdir(place_dir)
    except OSError:
        return []
    return [place_dir / name.removesuffix(suffix) for name in sorted(names)
            if name.endswith(suffix) and _DIR_NAME.fullmatch(name.removesuffix(suffix))]


def _is_own(path: Path, is_kind) -> bool:
    """Whether `path` itself, no link followed, is of the kind `is_kind` reads from its
    mode and is this user's: the place may be one every user writes to."""
    try:
        found = os.lstat(path)
    except OSError:
        return False
    if owned.is_reparse_point(found) or not is_kind(found.st_mode):
        return False
    return _WINDOWS or found.st_uid == os.getuid()


# -- the lock, and the removal ----------------------------------------------------------------

def _lock_file(path: Path) -> Path:
    return path.with_name(path.name + _LOCK)


def _kept_file(path: Path) -> Path:
    return path.with_name(path.name + _KEPT)


def _take(path: Path) -> ExitStack | None:
    """The lock of the folder `path`, taken now, let go by the stack's `close`; None when
    another process, or another thread of this one, holds it. Raises `OSError` when its
    file can't be opened."""
    stack = ExitStack()
    try:
        stack.enter_context(files.lock(_lock_file(path), timeout_s=0))
    except (files.LockTimeout, RuntimeError):
        return None
    return stack


def _hold(path: Path) -> ExitStack | None:
    """`_take`, with None too when the lock file can't be opened."""
    try:
        return _take(path)
    except OSError:
        return None


def _drop_lock(path: Path, lock: ExitStack) -> None:
    """Remove the lock file of `path`, held by `lock`, and let the lock go. Off Windows
    the file goes while it is held, so no other process is left holding a removed one;
    Windows refuses that, and refuses the removal after it too while another has the file
    open."""
    try:
        os.unlink(_lock_file(path))
    except OSError:
        pass
    lock.close()
    if _WINDOWS:
        check_line.remove(_lock_file(path))


def _remove_dir(path: Path, lock: ExitStack) -> None:
    """Remove the folder `path`, its kept record and its lock file, whose lock `lock`
    holds, and let the lock go. A folder that stays keeps its lock file, free, and no kept
    record."""
    check_line.remove(_kept_file(path))
    _remove(path)
    if os.path.lexists(path):
        lock.close()
    else:
        _drop_lock(path, lock)


def _holds_anything(path: Path) -> bool:
    try:
        with os.scandir(path) as found:
            return next(found, None) is not None
    except OSError:
        return False


def _remove(path: Path) -> None:
    """Remove the folder `path` and everything in it, following no link. A removal
    refused for want of permission (Windows' read-only flag, or a folder with no write
    elsewhere) is tried once more with owner read and write added to the entry and to its
    parents up to `path`. What still can't be removed stays; nothing is raised."""

    def retry(function, name: str, exc: BaseException) -> None:
        if not isinstance(exc, PermissionError):
            return
        current = Path(name)
        for one in (*reversed(_up_to(current, path)), current):
            _add_owner_access(one)
        try:
            if function in (os.rmdir, os.remove, os.unlink):
                function(name)
            elif _is_own(current, stat.S_ISDIR):
                # The folder itself couldn't be opened or listed.
                shutil.rmtree(name, ignore_errors=True)
        except OSError:
            pass

    shutil.rmtree(path, onexc=retry)


def _up_to(current: Path, top: Path) -> list[Path]:
    """The parents of `current` from its own up to `top`, nearest first."""
    if current == top:
        return []
    found = []
    for parent in current.parents:
        found.append(parent)
        if parent == top:
            break
    return found


def _add_owner_access(path: Path) -> None:
    """Add owner read and write to `path`, and search to a folder; a link is left."""
    try:
        mode = os.lstat(path).st_mode
        if stat.S_ISLNK(mode):
            return
        more = stat.S_IRWXU if stat.S_ISDIR(mode) else stat.S_IRUSR | stat.S_IWUSR
        os.chmod(path, stat.S_IMODE(mode) | more)
    except OSError:
        pass


__all__ = ["DIR_PREFIX", "KEPT_DIRS", "SHORT_PLACE", "Place", "TempDir", "held", "place",
           "sweep"]
