"""Archive folders: places a module reads after its live folders, each tested by a bounded
"answers now" test before anything touches it.

A module names its own archive folders (sessions' `claude.archives`, a directory kind's
archive locations) and asks this module two things: whether each answers now
(`archive_answers`), and which of its folders, live ones first and then archive ones in
order, holds an item (`first_holding`). The core reads no module's keys: a caller passes
its own folders and its own wait. Standard library only; nothing in the core imports this
module at start.

**The archive-touch rule.** Every use of an archive folder obeys it.

1. An archive is identified by its configured path as written, after `~` expansion and
   text-only normalization. A path is archive-related when it is the archive, lies below
   it, or contains it. Comparing those spellings is not a touch. On Windows and macOS
   the comparison case-folds; on Linux it is exact. Neither side is resolved
   (`archive_below`, `archive_related`).
2. A touch is any filesystem call on an archive-related path, including `stat`, `lstat`,
   `isdir`, `scandir`, `listdir`, `open` and `realpath`; a caller that makes one of those
   calls; a marker, lock, create, write, move, rename, delete or mode change; or a local
   path used as a backup command's destination. No touch runs until the archive itself,
   not a place folder below it, has answered the bounded child-process test. Only that
   child may touch it first.
3. An answer may come from the current call or a kept answer. This process keeps an
   answer for `KEEP_S` (60) seconds; `fresh=True` discards it. A call starts every
   archive test it needs together and waits once, for its stated bound.
4. An archive that does not answer is offline, never absent. Nothing below it is probed,
   resolved or opened. If the archive answers, a missing place folder below it is an
   ordinary miss, not an offline archive.
5. Moxi reads archives and writes nothing in them. No Moxi marker, lock, folder, file or
   command destination may be at, below or above an archive.
6. An archive below the home folder is allowed, a cloud folder included. One that is the
   home folder or contains it is refused, and archives and the folders a module writes
   may not contain one another in either direction.
7. Every entry point owns this guard: a caller compares by text before any filesystem
   call on a path that may be archive-related.

The core owns rules 1 to 4 and the answer lifetime; a module that uses archives owns
rules 5 to 7 for its own settings, commands and API.

**The answer test.** A folder answers when it can be listed within the wait. A call tests
every folder it asks about that this process holds no kept answer for, at once: one child
process per folder (`sys.executable -I -S -c ...`), all started together, each listing the
folder's top level once and saying whether it held any entry. The call waits for them
together, at most `wait_s` seconds (`WAIT_S` by default), however many don't answer. A
folder that isn't absolute (`absolute`) is offline untested; one that is absent, isn't a
directory, raises an error, or gives no answer in time is offline, with the reason.

Past the wait, each child still running is killed and not waited for, since a process
blocked on a hung network mount can't die until the mount answers; a later call reaps it.
The test is a child process, not a thread, because a thread blocked in a hung `stat` holds
its process at exit.

What the wait doesn't bound: once a folder answered, its probe runs in the calling
process, and a mount that stops answering partway can hang that call.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

#: How long a call waits for its folders' answers by default, in seconds.
WAIT_S = 5.0
#: How long this process keeps a folder's answer, in seconds.
KEEP_S = 60.0
#: Why a folder is offline when its child gave no answer within the wait.
NO_ANSWER = "no answer within {wait_s:g} s"
#: Why a folder that isn't absolute is offline, untested.
NOT_ABSOLUTE = "is not an absolute path"
#: The program a folder that never answers runs under `held_tests(never_answer=True)`: it
#: sleeps past any wait.
NEVER_ANSWERS = "import time; time.sleep(60)"
#: The systems `absolute`, `archive_below` and `archive_related` know.
SYSTEMS = ("linux", "macos", "windows")

#: The child's program: list the folder's top level once; print `empty` or `entries` and
#: exit 0, or print the reason and exit 3.
_CHILD = """\
import os, sys
try:
    with os.scandir(sys.argv[1]) as it:
        first = next(it, None)
except FileNotFoundError:
    print("does not exist"); sys.exit(3)
except NotADirectoryError:
    print("is not a directory"); sys.exit(3)
except OSError as exc:
    print(exc.strerror or str(exc)); sys.exit(3)
print("empty" if first is None else "entries")
"""


# --- the text rule ----------------------------------------------------------------------------

def _system(system: str | None) -> str:
    if system is None:
        if os.name == "nt":
            return "windows"
        return "macos" if sys.platform == "darwin" else "linux"
    if system not in SYSTEMS:
        raise ValueError(f"system must be one of {', '.join(SYSTEMS)}, not {system!r}")
    return system


def _unc_ok(text: str) -> bool:
    """`text` (backslashes only) is `\\\\server\\share`, then nothing or `\\` and more."""
    if not text.startswith("\\\\"):
        return False
    parts = text[2:].split("\\")
    if len(parts) < 2:
        return False
    server, share = parts[0], parts[1]
    return bool(server) and bool(share) and server not in ("?", ".")


def absolute(path: str, *, system: str | None = None) -> bool:
    """Whether `path` is absolute, by its text alone, touching no file.

    On Linux and macOS: it starts with `/`. On Windows, with `/` read as `\\`, exactly two
    forms: a drive path, a letter, `:` and then `\\` (`E:\\media`, `E:/media`); and a UNC
    path, `\\\\server\\share` followed by nothing or by `\\` and more, server and share
    each non-empty and the server neither `?` nor `.` (`\\\\nas\\media`). Not a
    drive-relative `E:media`, not a rooted path with no drive (`\\media`, `/media`), not a
    bare `\\\\server`, not the device forms `\\\\?\\` and `\\\\.\\`. The answer is the same
    on every supported Python. `system` (`"linux"`, `"macos"` or `"windows"`) reads the
    path as that system does; None is the running one."""
    path = str(path)
    if _system(system) != "windows":
        return path.startswith("/")
    text = path.replace("/", "\\")
    if len(text) >= 3 and text[1] == ":" and text[2] == "\\":
        letter = text[0]
        return letter.isascii() and letter.isalpha()
    return _unc_ok(text)


def _parts(path: str, system: str) -> tuple[str, list[str]]:
    """`path`'s anchor (`/`, `C:\\`, `\\\\server\\share\\`, or empty) and its names, after
    text-only normalization. On Linux and macOS any run of leading `/`, `//` included, is
    the one root `/`; on Windows `//server/share` stays a UNC anchor."""
    if system == "windows":
        normal = ntpath.normpath(path.replace("/", "\\")) if path else path
        drive, rest = ntpath.splitdrive(normal)
        rooted = rest.startswith("\\") or drive.startswith("\\")
        anchor = drive + ("\\" if rooted else "")
        return anchor, [name for name in rest.split("\\") if name]
    normal = posixpath.normpath(path) if path else path
    rest = normal.lstrip("/")
    return ("/" if rest != normal else ""), [name for name in rest.split("/") if name]


def archive_below(path: str, archive_dir: str, *,
                  system: str | None = None) -> tuple[str, ...] | None:
    """The names of `path` below `archive_dir`, `()` for the folder itself, or None when it
    isn't at or below it, by text alone (rule 1). Both are normalized by their text
    (`x/./y`, `x//y`, a trailing separator and `x/..` folded, and on Linux and macOS a
    leading `//` read as `/`), never resolved; on Windows and macOS the comparison folds
    case, on Linux it is exact. A caller passes each path as configured, `~` already
    expanded. The names keep `path`'s own spelling."""
    system = _system(system)
    path_anchor, path_names = _parts(str(path), system)
    dir_anchor, dir_names = _parts(str(archive_dir), system)
    if len(path_names) < len(dir_names):
        return None
    fold = (lambda text: text) if system == "linux" else str.lower
    head = path_names[:len(dir_names)]
    if fold(path_anchor) != fold(dir_anchor) or [fold(name) for name in head] != [
            fold(name) for name in dir_names]:
        return None
    return tuple(path_names[len(dir_names):])


def archive_related(path: str, archive_dir: str, *, system: str | None = None) -> bool:
    """Whether `path` is the archive, lies below it, or contains it, by the same text rule
    as `archive_below`. Pure string work: it touches no file."""
    return (archive_below(path, archive_dir, system=system) is not None
            or archive_below(archive_dir, path, system=system) is not None)


# --- the answer test --------------------------------------------------------------------------

@dataclass(frozen=True)
class ArchiveAnswer:
    """One archive folder's answer test.

    * `archive_dir`: the folder as asked for, by its text.
    * `ok`: it was listed within the wait.
    * `reason`: why it is offline, else None.
    * `empty`: it answered and its top level holds no entry at all. A disk that isn't
      mounted can leave its mount point an empty directory, so a caller that has read from
      the folder before treats this as not answering.
    """

    archive_dir: str
    ok: bool
    reason: str | None = None
    empty: bool = False

    def as_dict(self) -> dict:
        return {"archive_dir": self.archive_dir, "ok": self.ok, "reason": self.reason,
                "empty": self.empty}


_lock = threading.Lock()
_kept: dict[str, tuple[float, ArchiveAnswer]] = {}
_unreaped: list[subprocess.Popen] = []


def forget() -> None:
    """Forget every kept answer (tests, and a caller that changed its folders)."""
    with _lock:
        _kept.clear()


def _argv(archive_dir: str) -> list[str]:
    """The child that tests one folder."""
    return [sys.executable, "-I", "-S", "-c", _CHILD, archive_dir]


def _spawn(archive_dir: str) -> subprocess.Popen:
    options: dict[str, Any] = {}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.Popen(_argv(archive_dir), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            close_fds=True, **options)


def _reap() -> None:
    """Collect the children an earlier call killed and left, once each has exited."""
    with _lock:
        _unreaped[:] = [proc for proc in _unreaped if proc.poll() is None]


def _said(proc: subprocess.Popen) -> str:
    try:
        return proc.stdout.read().decode("utf-8", "replace").strip() if proc.stdout else ""
    except OSError:
        return ""
    finally:
        if proc.stdout is not None:
            proc.stdout.close()


def archive_answers(paths: Iterable[str], *, fresh: bool = False,
                    wait_s: float = WAIT_S) -> dict[str, ArchiveAnswer]:
    """Each folder's answer, keyed by the folder as given, testing at once every folder
    this process holds no answer for (every folder with `fresh`), waiting at most `wait_s`
    seconds for all of them together. A folder that isn't `absolute` is offline without a
    test. Never raises for what a folder does."""
    wanted = list(dict.fromkeys(str(p) for p in paths))
    out: dict[str, ArchiveAnswer] = {}
    now = time.monotonic()
    to_test: list[str] = []
    with _lock:
        for archive_dir in wanted:
            kept = None if fresh else _kept.get(archive_dir)
            if kept is not None and now - kept[0] < KEEP_S:
                out[archive_dir] = kept[1]
            elif not absolute(archive_dir):
                out[archive_dir] = ArchiveAnswer(archive_dir, ok=False, reason=NOT_ABSOLUTE)
            else:
                to_test.append(archive_dir)
    if not to_test:
        return {archive_dir: out[archive_dir] for archive_dir in wanted}
    _reap()
    wait = float(wait_s)
    started: dict[str, subprocess.Popen | None] = {}
    tested: dict[str, ArchiveAnswer] = {}
    for archive_dir in to_test:
        try:
            started[archive_dir] = _spawn(archive_dir)
        except OSError as exc:
            started[archive_dir] = None
            tested[archive_dir] = ArchiveAnswer(
                archive_dir, ok=False, reason=f"its test could not start: {exc.strerror or exc}")
    deadline = time.monotonic() + wait
    for archive_dir, proc in started.items():
        if proc is None:
            continue
        try:
            code = proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            code = None
        if code is None:
            try:
                proc.kill()
            except OSError:
                pass
            if proc.stdout is not None:
                proc.stdout.close()
            with _lock:
                _unreaped.append(proc)
            tested[archive_dir] = ArchiveAnswer(archive_dir, ok=False,
                                                reason=NO_ANSWER.format(wait_s=wait))
            continue
        said = _said(proc)
        if code == 0 and said in ("empty", "entries"):
            tested[archive_dir] = ArchiveAnswer(archive_dir, ok=True, empty=said == "empty")
        else:
            tested[archive_dir] = ArchiveAnswer(archive_dir, ok=False,
                                                reason=said or f"its test exited {code}")
    stamp = time.monotonic()
    with _lock:
        for archive_dir, answer in tested.items():
            _kept[archive_dir] = (stamp, answer)
    out.update(tested)
    return {archive_dir: out[archive_dir] for archive_dir in wanted}


# --- the ordered walk -------------------------------------------------------------------------

@dataclass(frozen=True)
class Look:
    """One folder `first_holding` reached: the folder, its answer (None for a live folder,
    which is not tested), whether the probe found the item there, and the probe's own
    value, kept uninspected. An offline archive is not probed: `held` is false and `value`
    None."""

    location_dir: str
    answer: ArchiveAnswer | None
    held: bool
    value: Any = None


@dataclass(frozen=True)
class Holding:
    """What `first_holding` found: every folder it reached, in order."""

    looks: tuple[Look, ...]

    @property
    def held(self) -> Look | None:
        """The look that holds the item, or None."""
        for look in self.looks:
            if look.held:
                return look
        return None

    @property
    def offline(self) -> tuple[tuple[str, str], ...]:
        """`(folder, reason)` for each archive that didn't answer."""
        return tuple((look.location_dir, look.answer.reason or "")
                     for look in self.looks
                     if look.answer is not None and not look.answer.ok)

    @property
    def unknown(self) -> bool:
        """Nothing held the item and an archive asked was offline: it may be there."""
        return self.held is None and bool(self.offline)


def first_holding(live_dirs: Iterable[str], archive_dirs: Iterable[str],
                  probe: Callable[[str], tuple[bool, Any]], *, wait_s: float = WAIT_S,
                  fresh: bool = False) -> Holding:
    """Which folder holds an item: each live folder in order, asked with `probe(folder)`
    and no test; when none holds it, the archive folders tested together (one wait of at
    most `wait_s`, `fresh` as in `archive_answers`), then each in order, an offline one
    skipped with its answer and an answering one asked with `probe`. The first that holds
    the item ends the walk, and no test starts when a live folder holds it.

    `archive_dirs` are the archives themselves, not place folders below them: a caller's
    probe joins its place only after the archive answered. `probe` returns `(held,
    value)`. An `OSError` it raises is the caller's: it is not caught here."""
    looks: list[Look] = []
    for live_dir in live_dirs:
        held, value = probe(str(live_dir))
        looks.append(Look(str(live_dir), None, held=bool(held), value=value))
        if held:
            return Holding(tuple(looks))
    asked = [str(archive_dir) for archive_dir in archive_dirs]
    if not asked:
        return Holding(tuple(looks))
    said = archive_answers(asked, fresh=fresh, wait_s=wait_s)
    for archive_dir in asked:
        answer = said[archive_dir]
        if not answer.ok:
            looks.append(Look(archive_dir, answer, held=False))
            continue
        held, value = probe(archive_dir)
        looks.append(Look(archive_dir, answer, held=bool(held), value=value))
        if held:
            break
    return Holding(tuple(looks))


# --- the test hold ----------------------------------------------------------------------------

@contextmanager
def held_tests(*, never_answer: bool = False, keep_s: float | None = None,
               on_test: Callable[[str], Any] | None = None,
               stand_in: Callable[..., Any] | None = None) -> Iterator[None]:
    """Hold how this process tests archive folders until the block ends.

    * `never_answer`: each folder's test sleeps past any wait, so every folder tested is
      offline with "no answer within ...".
    * `keep_s`: how long this process keeps a folder's answer (0 keeps none).
    * `on_test(archive_dir)`: called for each folder as its test starts.
    * `stand_in(archive_dir, fresh=...)`: asked first for each folder a call wants an
      answer for, with the call's `fresh`; an `ArchiveAnswer` it returns is that folder's
      answer, untested and not kept, and None lets the folder be tested. It may change the
      folder before returning None, as an unmount would. It reaches `archive_answers` and
      `first_holding`.

    Kept answers are forgotten when the block starts and when it ends, and everything
    swapped is put back."""
    this = sys.modules[__name__]
    saved = {name: getattr(this, name)
             for name in ("_argv", "_spawn", "KEEP_S", "archive_answers")}
    try:
        if never_answer:
            this._argv = lambda archive_dir: [
                sys.executable, "-I", "-S", "-c", NEVER_ANSWERS, archive_dir]
        if keep_s is not None:
            this.KEEP_S = float(keep_s)
        if on_test is not None:
            spawn = saved["_spawn"]

            def spawn_told(archive_dir: str) -> subprocess.Popen:
                on_test(archive_dir)
                return spawn(archive_dir)

            this._spawn = spawn_told
        if stand_in is not None:
            tested = saved["archive_answers"]

            def answers(paths: Iterable[str], *, fresh: bool = False,
                        wait_s: float = WAIT_S) -> dict[str, ArchiveAnswer]:
                wanted = list(dict.fromkeys(str(p) for p in paths))
                given = {}
                for archive_dir in wanted:
                    answer = stand_in(archive_dir, fresh=fresh)
                    if answer is not None:
                        given[archive_dir] = answer
                rest = [archive_dir for archive_dir in wanted if archive_dir not in given]
                got = tested(rest, fresh=fresh, wait_s=wait_s) if rest else {}
                return {archive_dir: given.get(archive_dir) or got[archive_dir]
                        for archive_dir in wanted}

            this.archive_answers = answers
        forget()
        yield
    finally:
        for name, value in saved.items():
            setattr(this, name, value)
        forget()


__all__ = ["WAIT_S", "KEEP_S", "NO_ANSWER", "NOT_ABSOLUTE", "NEVER_ANSWERS", "SYSTEMS",
           "ArchiveAnswer", "Look", "Holding", "absolute", "archive_below", "archive_related",
           "archive_answers", "first_holding", "forget", "held_tests"]
