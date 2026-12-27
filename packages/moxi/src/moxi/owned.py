"""The safety reads and the removal steps for a folder a program made and owns.

A program that removes a folder it made for some work, once that work has ended, reads
two things here before the removal and does the removal through two steps here:

- **In use**: `Processes.using` names each process of the user's with its working folder,
  an open file, a mapped file, an argument word or an environment value at or under the
  folder, read through psutil (`process_table`). A field that can't be read counts as
  nothing. On Windows the open files are read in a child process (`_OPEN_FILES_APART`),
  and a read that outlasts `OPEN_FILES_TIMEOUT_S` counts as nothing too; a handle whose
  name doesn't answer within half a second (a folder another process watches) counts as
  nothing, and the child reads the rest.
- **Quiet**: `changed_since` names the first entry under the folder that changed after a
  moment, by the latest of an entry's modified and change times (on Windows its modified
  and creation times; a program can set the modified time back, not the other).
- **The trash**: `move_to_trash` renames the folder into a trash folder the caller names
  and deletes it there; a rename that fails (in use, across devices, or an entry of that
  name already there) keeps the folder. `TrashLog` writes the two lines around it, the
  entry's name before the rename and whether it is gone after the delete, in a JSON lines
  log the caller names; `TrashLog.retry` deletes again each entry whose log has no delete
  line or has a delete line saying parts stayed, and lists anything else in the trash and
  leaves it.
- **The tree**: `tree_problem` reads a folder following no link and names the first nested
  mount, other-device entry, reparse point or unreadable entry. `delete` deletes that kind
  of tree and leaves an entry on another device than the folder's.

The caller proves the folder is its own and its work has ended; nothing here reads that.
"""

from __future__ import annotations

import os
import stat
import sys
import time
from bisect import bisect_left
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import files, proc

#: The acts of a trash log: the line before a rename, and the line after a delete.
RENAMED = "renamed"
DELETED = "deleted"
#: What became of a trash entry: `DELETED`, or one of these.
WOULD_DELETE = "would delete"
LEFT = "left"
#: A trash log moves aside to `<log>.1` once it would pass this size.
TRASH_LOG_MAX_BYTES = 1_000_000

_REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT


# -- the process-use read ------------------------------------------------------------------

class Processes:
    """The user's processes and the paths each uses, read through psutil once, at the
    first look: every one but this process and those in `skip`, each read for the
    fields `reads` names (every field of `READS` when left out)."""

    def __init__(self, *, skip: frozenset[int] = frozenset(), reads=None):
        self._table: list[tuple[int, str, tuple[str, ...]]] | None = None
        self._sorted: list[tuple[str, int, int]] | None = None
        self._skip = skip
        self._reads = reads

    def using(self, at: Iterable[Path]) -> list[str]:
        """Each process with a path at or under one of `at`, as `pid <n> (<name>):
        <path>`, the first such path it was read with. Cheap to ask again for many
        folders: each is looked up in the sorted paths."""
        table = self._read()
        first: dict[int, int] = {}
        for at_dir in {_folded(str(one)).rstrip(os.sep) for one in at}:
            for process_i, path_i in self._at_or_under(at_dir):
                first[process_i] = min(path_i, first.get(process_i, path_i))
        return [f"pid {table[process_i][0]} ({table[process_i][1]}): "
                f"{table[process_i][2][path_i]}"
                for process_i, path_i in sorted(first.items())]

    def _at_or_under(self, at_dir: str) -> Iterator[tuple[int, int]]:
        """Where in the table each path stands that is `at_dir` or starts with it and a
        separator: its process's index, and its own among that process's paths."""
        yield from self._path_indices(at_dir)
        if "\n" in at_dir and _MAPS_NEWLINE in at_dir:
            # A name can mix literal escapes and newlines. Match the maps spelling
            # of the query without listing every possible spelling of each mapping.
            table = self._read()
            encoded = at_dir.replace("\n", _MAPS_NEWLINE)
            for process_i, path_i in self._path_indices(encoded):
                if isinstance(table[process_i][2][path_i], _AmbiguousMapsPath):
                    yield process_i, path_i

    def _path_indices(self, at_dir: str) -> Iterator[tuple[int, int]]:
        if self._sorted is None:
            self._sorted = sorted(
                (_folded(path), process_i, path_i)
                for process_i, (_pid, _name, used) in enumerate(self._read())
                for path_i, path in enumerate(used))
        paths = self._sorted
        # Two runs: "/a-b" sorts between "/a" and "/a/b".
        for i in range(bisect_left(paths, (at_dir,)), len(paths)):
            if paths[i][0] != at_dir:
                break
            yield paths[i][1:]
        below = at_dir + os.sep
        for i in range(bisect_left(paths, (below,)), len(paths)):
            if not paths[i][0].startswith(below):
                break
            yield paths[i][1:]

    def _read(self) -> list[tuple[int, str, tuple[str, ...]]]:
        if self._table is None:
            self._table = process_table(skip=self._skip, reads=self._reads)
        return self._table


def _folded(path: str) -> str:
    return os.path.normcase(path)


def process_table(*, skip: frozenset[int] = frozenset(), reads=None
                  ) -> list[tuple[int, str, tuple[str, ...]]]:
    """Each process of the user's but this one and those in `skip`: its pid, its name,
    and the absolute paths its working folder, open files, mapped files, argument words
    and environment values name, or those of the fields `reads` gives. A field that
    can't be read gives nothing, and a process whose user or name can't be read is left
    out. A read that fails as psutil's macOS reads do for a process that changes or ends
    while it is read (`SystemError`) counts as unreadable too, so it never ends the
    read."""
    import psutil

    me = os.getpid()
    reads = READS if reads is None else reads
    if _OPEN_FILES_APART and open_files in reads:
        opened = _open_files_apart(skip | {me})
        reads = tuple(_opened_in(opened) if read is open_files else read
                      for read in reads)
    try:
        user = psutil.Process(me).username()
    except (psutil.Error, OSError):
        user = None
    table = []
    for process in psutil.process_iter():
        if process.pid == me or process.pid in skip:
            continue
        try:
            if user is not None and process.username() != user:
                continue
            name = process.name()
        except (psutil.Error, OSError, SystemError):
            continue
        used: list[str] = []
        for read in reads:
            try:
                used += read(process)
            except (psutil.Error, OSError, AttributeError, NotImplementedError,
                    SystemError, ValueError):
                continue
        table.append((process.pid, name, tuple(one for one in used
                                                if one and os.path.isabs(one))))
    return table


def cwd(process) -> list[str]:
    """The field read of a process's working folder."""
    return [process.cwd()]


def open_files(process) -> list[str]:
    """The field read of a process's open files."""
    return [one.path for one in process.open_files()]


def mapped_files(process) -> list[str]:
    """The field read of a process's mapped files. On Linux they are read from the
    process's `maps`: it names the same files as the table psutil reads, which counts
    each mapping's memory too and takes many times as long."""
    if sys.platform.startswith("linux"):
        return _mapped_in(Path(f"/proc/{process.pid}/maps").read_bytes())
    return [one.path for one in process.memory_maps()]


#: What the system adds to the name of a mapped file that has been deleted.
_GONE = " (deleted)"
_MAPS_NEWLINE = r"\012"


class _AmbiguousMapsPath(str):
    """The maps spelling of a path with multiple possible newline escapes."""


def _mapped_in(maps: bytes) -> list[str]:
    """Paths in a process's `maps`, each once, with both readings of a newline escape.
    A deleted file is named as it was, unless a file is there under the longer name."""
    named: dict[str, None] = {}
    for line in maps.split(b"\n"):
        fields = line.split(None, 5)
        if len(fields) == 6:
            named[os.fsdecode(fields[5])] = None
    paths: dict[str, None] = {}
    for path in named:
        spelling = _without_deleted_suffix(path)
        escapes = path.count(_MAPS_NEWLINE)
        if escapes > 1:
            spelling = _AmbiguousMapsPath(spelling)
        paths[spelling] = None
        if escapes:
            paths[_without_deleted_suffix(path.replace(_MAPS_NEWLINE, "\n"))] = None
    return list(paths)


def _without_deleted_suffix(path: str) -> str:
    if path.endswith(_GONE) and not os.path.lexists(path):
        return path.removesuffix(_GONE)
    return path


def argument_words(process) -> list[str]:
    """The field read of a process's argument words, each in its parts (`_parts`)."""
    return [part for word in process.cmdline() for part in _parts(word)]


def env_values(process) -> list[str]:
    """The field read of a process's environment values, each in its parts (`_parts`)."""
    return [part for value in process.environ().values() for part in _parts(value)]


#: Every field `process_table` reads of a process when it is given none.
READS = (cwd, open_files, mapped_files, argument_words, env_values)


def _parts(word: str) -> list[str]:
    """A word, what follows its first `=`, and each part of a list of paths, so
    `--out=<path>` and a `PATH` naming a folder under the place both count."""
    found = [word]
    if "=" in word:
        found.append(word.partition("=")[2])
    for one in list(found):
        if os.pathsep in one:
            found += one.split(os.pathsep)
    return found


#: Whether the open files are read in a child process rather than this one. On Windows
#: psutil reads a process's open files on a thread it kills when a handle doesn't
#: answer, and a thread killed so can leave a lock held, after which this process hangs
#: for good, in that read or at its next thread start. A child that hangs is ended at
#: `OPEN_FILES_TIMEOUT_S` and its read counts as nothing.
_OPEN_FILES_APART = sys.platform == "win32"
OPEN_FILES_TIMEOUT_S = 30.0

# The child's read: each process of its user's but itself and the pids it is given, as
# `[pid, create time, [path, ...]]`, one JSON list on stdout. On Windows it reads the
# system's handle table once and names each handle to a disk file through a copy of the
# handle; psutil walks the whole table again for each process, about 25 s for the lot on
# a loaded machine, and asks each handle's name, the call that doesn't answer for some
# pipes. A pipe is no disk file, so it is never named here. A handle's name doesn't
# answer either while a synchronous call waits on that handle, as on a folder a watcher
# watches, so each name (each process's files elsewhere) is asked on a thread of its own
# for at most NAME_LIMIT_S: one that doesn't answer is left to its thread and the read
# goes on, and the child ends with os._exit once it has printed, so a thread still
# asking doesn't keep it.
_OPEN_FILES_READ = r"""import json, os, queue, sys, threading
import psutil
NAME_LIMIT_S = 0.5
asking = None


def serve(asked, answered):
    while True:
        ask, arg = asked.get()
        try:
            answered.put((True, ask(arg)))
        except Exception:
            answered.put((False, None))


def bounded(ask, arg):
    # ask(arg) on the asking thread; TimeoutError when it doesn't answer in
    # NAME_LIMIT_S, and that thread is left to its call and a new one asks next.
    global asking
    if asking is None:
        asking = (queue.SimpleQueue(), queue.SimpleQueue())
        threading.Thread(target=serve, args=asking, daemon=True).start()
    asking[0].put((ask, arg))
    try:
        answered, value = asking[1].get(timeout=NAME_LIMIT_S)
    except queue.Empty:
        asking = None
        raise TimeoutError from None
    return value if answered else None


me = os.getpid()
skip = {int(one) for one in sys.argv[1:]}
try:
    user = psutil.Process(me).username()
except (psutil.Error, OSError):
    user = None
made = {}
for process in psutil.process_iter():
    if process.pid == me or process.pid in skip:
        continue
    try:
        if user is None or process.username() == user:
            made[process.pid] = process.create_time()
    except (psutil.Error, OSError):
        continue
opened = {}
if sys.platform != "win32":
    def files_of(pid):
        return [one.path for one in psutil.Process(pid).open_files()]

    for pid in made:
        try:
            got = bounded(files_of, pid)
        except TimeoutError:
            continue
        if got is not None:
            opened[pid] = got
else:
    import ctypes, msvcrt
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("object", ctypes.c_void_p), ("pid", ctypes.c_size_t),
                    ("handle", ctypes.c_size_t), ("access", w.ULONG),
                    ("trace", w.USHORT), ("kind", w.USHORT), ("attributes", w.ULONG),
                    ("reserved", w.ULONG)]

    ntdll = ctypes.WinDLL("ntdll")
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = w.HANDLE
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.DuplicateHandle.argtypes = [w.HANDLE, w.HANDLE, w.HANDLE,
                                       ctypes.POINTER(w.HANDLE), w.DWORD, w.BOOL, w.DWORD]
    kernel.GetFileType.argtypes = [w.HANDLE]
    kernel.GetFinalPathNameByHandleW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD]
    kernel.CloseHandle.argtypes = [w.HANDLE]

    def named(copy):
        if kernel.GetFileType(copy) != 1:
            return None
        name = ctypes.create_unicode_buffer(32768)
        got = kernel.GetFinalPathNameByHandleW(copy, name, len(name), 0)
        return name.value if 0 < got < len(name) else None

    # Held open before the table is read, so the table's entry for it gives the type
    # number a file's handles carry.
    probe = open(sys.executable, "rb")
    mine = msvcrt.get_osfhandle(probe.fileno())
    size = 1 << 22
    while True:
        table = ctypes.create_string_buffer(size)
        status = ntdll.NtQuerySystemInformation(64, table, size, None) & 0xFFFFFFFF
        if status != 0xC0000004:
            break
        size *= 2
    if status != 0:
        raise SystemExit(f"the handle table: NTSTATUS {status:#x}")
    count = ctypes.c_size_t.from_buffer(table).value
    entries = (Entry * count).from_buffer(table, 2 * ctypes.sizeof(ctypes.c_size_t))
    file_kind = next(one.kind for one in entries if one.pid == me and one.handle == mine)
    here = kernel.GetCurrentProcess()
    sources = {}
    for one in entries:
        if one.kind != file_kind or one.pid not in made:
            continue
        if one.pid not in sources:
            sources[one.pid] = kernel.OpenProcess(0x40, False, one.pid) or 0
        copy = w.HANDLE()
        if not sources[one.pid] or not kernel.DuplicateHandle(
                sources[one.pid], one.handle, here, ctypes.byref(copy), 0, False, 2):
            continue
        try:
            path = bounded(named, copy.value)
        except TimeoutError:
            # The thread left asking still holds the copy, so it stays open.
            continue
        kernel.CloseHandle(copy)
        if path is not None:
            if path.startswith("\\\\?\\UNC\\"):
                path = "\\\\" + path[8:]
            elif path.startswith("\\\\?\\"):
                path = path[4:]
            opened.setdefault(one.pid, []).append(path)
    for source in sources.values():
        if source:
            kernel.CloseHandle(source)
print(json.dumps([[pid, made[pid], opened.get(pid, [])] for pid in made]), flush=True)
os._exit(0)
"""


def _open_files_apart(skip: frozenset[int]) -> dict[tuple[int, float], list[str]]:
    """The open files of each process of the user's but those in `skip`, read in a
    child process, by pid and create time; empty where the child failed or outlasted
    `OPEN_FILES_TIMEOUT_S`."""
    import json
    import subprocess

    argv = [sys.executable, "-I", "-c", _OPEN_FILES_READ, *map(str, sorted(skip))]
    try:
        done = proc.run(argv, timeout_s=OPEN_FILES_TIMEOUT_S)
        rows = json.loads(done.stdout) if done.returncode == 0 else []
        return {(int(pid), float(made)): [str(one) for one in used]
                for pid, made, used in rows}
    except (subprocess.TimeoutExpired, OSError, ValueError, TypeError):
        return {}


def _opened_in(opened: Mapping[tuple[int, float], list[str]]):
    """A read of a process's open files from the child's table (`_open_files_apart`)."""
    def read(process) -> list[str]:
        return opened.get((process.pid, process.create_time()), [])
    return read


# -- the quiet read ------------------------------------------------------------------------

def changed_since(place: Path, since_s: float) -> str | None:
    """The first entry at or under `place`, read without following a link, that changed
    after `since_s` (seconds since the epoch), or one that can't be read; None when
    nothing did."""
    # Paths as text: a tree of thousands of entries takes three times as long with `Path`.
    left = [str(place)]
    while left:
        at = left.pop()
        try:
            found = os.lstat(at)
        except OSError:
            return at
        if _latest(found) > since_s:
            return at
        if stat.S_ISDIR(found.st_mode) and not stat.S_ISLNK(found.st_mode):
            try:
                with os.scandir(at) as entries:
                    left += [entry.path for entry in entries]
            except OSError:
                return at
    return None


def _latest(found: os.stat_result) -> float:
    """The latest of the times a program can't all set back: on Windows the modified and
    creation times, elsewhere the modified and change times."""
    if sys.platform == "win32":
        born = getattr(found, "st_birthtime", found.st_ctime)
        return max(found.st_mtime, born)
    return max(found.st_mtime, found.st_ctime)


# -- the tree delete -----------------------------------------------------------------------

def delete(target_dir: Path) -> None:
    """Delete the folder at `target_dir`, following no link and leaving an entry on another
    device than the folder's, with the folders above it. What can't be deleted stays, and
    so does a `target_dir` that is a link."""
    try:
        found = os.lstat(target_dir)
    except OSError:
        return
    if not stat.S_ISDIR(found.st_mode) or is_reparse_point(found):
        return
    _delete(Path(target_dir), found.st_dev)


def _delete(target_dir: Path, device: int) -> None:
    """Delete the folder at `target_dir`, following no link and leaving an entry on another
    device than `device`, with the folders above it. What can't be deleted stays."""
    try:
        with os.scandir(target_dir) as entries:
            listed = list(entries)
    except OSError:
        return
    for entry in listed:
        try:
            found = entry_stat(entry)
            if found.st_dev != device:
                continue
            if stat.S_ISDIR(found.st_mode) and not is_reparse_point(found):
                _delete(Path(entry.path), device)
            else:
                _remove(os.unlink, Path(entry.path))
        except OSError:
            continue
    _remove(os.rmdir, target_dir)


def _remove(remove: Callable[[Path], None], path: Path) -> None:
    """Remove `path`; on Windows clear its read-only attribute and try once more."""
    try:
        remove(path)
        return
    except OSError:
        if sys.platform != "win32":
            return
    try:
        os.chmod(path, stat.S_IWRITE)
        remove(path)
    except OSError:
        pass


def entry_stat(entry: os.DirEntry) -> os.stat_result:
    """A folder entry's own stat, not following a link. On Windows a listing's stat holds
    no device (0), so the entry is read again whole there."""
    if sys.platform == "win32":
        return os.lstat(entry.path)
    return entry.stat(follow_symlinks=False)


def is_reparse_point(found: os.stat_result) -> bool:
    """Whether the stat `found` is of a reparse point (a junction, a mount point or a
    link) on Windows; False elsewhere."""
    attributes = getattr(found, "st_file_attributes", 0)
    return sys.platform == "win32" and bool((attributes or 0) & _REPARSE_POINT)


def tree_problem(place: Path, device: int, *,
                 mounts: Iterable[str] | None = None) -> str | None:
    """The first reason the tree at `place` is unsafe to remove: a nested mount, an
    unreadable entry, an entry on another device than `device`, or a directory reparse
    point. None means the full tree passed. `mounts` is the mount table where the caller
    has read it (`mount_table`), as one that only lists many folders does; a caller about
    to remove the folder leaves it out, so the table is read then."""
    mounted = mount_points(place, mounts=mounts)
    if mounted:
        return f"another filesystem is mounted inside it ({mounted[0]})"
    dirs_left = [Path(place)]
    while dirs_left:
        walked_dir = dirs_left.pop()
        try:
            with os.scandir(walked_dir) as entries:
                listed = list(entries)
        except OSError as exc:
            return f"{walked_dir} can't be read: {exc.strerror or exc}"
        for entry in listed:
            try:
                found = entry_stat(entry)
            except OSError as exc:
                return f"{entry.path} can't be read: {exc.strerror or exc}"
            if found.st_dev != device:
                return f"{entry.path} is on another device"
            if stat.S_ISDIR(found.st_mode) and is_reparse_point(found):
                return f"{entry.path} is a junction or mount point"
            if stat.S_ISDIR(found.st_mode):
                dirs_left.append(Path(entry.path))
    return None


def mount_points(place: Path, *, mounts: Iterable[str] | None = None) -> list[str]:
    """Mount points listed by the system strictly inside `place`, from the mount table
    `mounts` where the caller has read it."""
    inside = str(place).rstrip(os.sep) + os.sep
    return sorted(one for one in (mount_table() if mounts is None else mounts)
                  if one.startswith(inside))


def mount_table() -> tuple[str, ...]:
    """Every mount point the system lists now, for a caller that asks about many
    folders at one moment."""
    return tuple(_mount_table())


def _mount_table() -> list[str]:
    table = Path("/proc/self/mountinfo")
    if table.is_file():
        found = []
        for line in table.read_text(encoding="utf-8", errors="replace").splitlines():
            fields = line.split(" ")
            if len(fields) > 4:
                found.append(_unescape_mount(fields[4]))
        return found
    try:
        import psutil
    except ImportError:
        return []
    try:
        return [one.mountpoint for one in psutil.disk_partitions(all=True)]
    except Exception:  # noqa: BLE001 -- an unreadable mount table leaves the device check standing
        return []


def _unescape_mount(field: str) -> str:
    """A mount point with the mount table's octal escapes read back."""
    if "\\" not in field:
        return field
    out, at = [], 0
    while at < len(field):
        if field[at] == "\\" and field[at + 1:at + 4].isdigit():
            out.append(chr(int(field[at + 1:at + 4], 8)))
            at += 4
        else:
            out.append(field[at])
            at += 1
    return "".join(out)


# -- the trash -----------------------------------------------------------------------------

@dataclass(frozen=True)
class NotMoved:
    """A folder `move_to_trash` kept: `why` the rename into the trash failed."""

    why: str


def move_to_trash(place: Path, trash_dir: Path, name: str, *,
                  on_rename: Callable[[Path], None] | None = None,
                  on_delete: Callable[[Path, bool], None] | None = None
                  ) -> Path | NotMoved:
    """Rename the folder at `place` into `trash_dir` as `name` and delete it there: the
    trash entry, or `NotMoved` when the rename fails (in use, across devices, an entry
    of that name already there, or `on_rename` raised `OSError`), which keeps the folder.
    The entry is given to `on_rename` before the rename, and to `on_delete` after its
    delete with whether it is gone, so a log of them can tell a later run which entries
    are its own; what `on_delete` raises reaches the caller."""
    entry = Path(trash_dir) / name
    try:
        Path(trash_dir).mkdir(parents=True, exist_ok=True)
        if os.path.lexists(entry):
            raise FileExistsError(entry)
        if on_rename is not None:
            on_rename(entry)
        os.rename(place, entry)
    except OSError as exc:
        return NotMoved(str(exc.strerror or exc))
    delete(entry)
    if on_delete is not None:
        on_delete(entry, not os.path.lexists(entry))
    return entry


@dataclass(frozen=True)
class TrashEntry:
    """One entry of the trash: its `name`, its `path`, its `fate` (`WOULD_DELETE`,
    `DELETED` or `LEFT`) and `why`."""

    name: str
    path: Path
    fate: str
    why: str = ""

    def line(self) -> str:
        return f"trash {self.fate} {self.path}{': ' + self.why if self.why else ''}"

    def as_json(self) -> dict:
        return {"name": self.name, "path": str(self.path), "fate": self.fate,
                "why": self.why}


@dataclass(frozen=True)
class TrashLog:
    """A trash folder (`trash_dir`) and the JSON lines log (`log_file`) that names the
    entries a program moved into it, moved aside to `<log_file>.1` once it would pass
    `max_bytes`."""

    trash_dir: Path
    log_file: Path
    max_bytes: int = TRASH_LOG_MAX_BYTES

    def write(self, act: str, place: Path, fields: Mapping) -> None:
        """Append one line: the time, the `act` (`RENAMED` or `DELETED`), the `place`,
        and `fields`, which name the trash entry as `entry` and, after a delete, whether
        it is `gone`."""
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: MX7 -- a stored UTC stamp
        files.append_record(self.log_file, {"at": at, "act": act, "place": str(place),
                                            **fields},
                            max_bytes=self.max_bytes, durable=True)

    def callbacks(self, place: Path, fields: Mapping) -> dict:
        """The `on_rename` and `on_delete` of `move_to_trash` for the folder at `place`,
        writing its two lines with `fields`: a rename line that can't be written keeps
        the folder; a delete line that can't be written is let go, since the folder is
        already out of its place, and with no delete line a later `retry` deletes what
        is left of the entry."""
        def on_rename(entry: Path) -> None:
            self.write(RENAMED, place, {**fields, "entry": entry.name})

        def on_delete(entry: Path, gone: bool) -> None:  # noqa: FBT001 -- move_to_trash's callback protocol passes gone positionally
            try:
                self.write(DELETED, entry, {**fields, "entry": entry.name, "gone": gone})
            except OSError:
                pass

        return {"on_rename": on_rename, "on_delete": on_delete}

    def retry(self, *, removing: bool, out_of_time: Callable[[], bool], limit_s: float,
              deleted_fields: Callable[[Mapping, bool], Mapping] | None = None
              ) -> tuple[list[TrashEntry], bool]:
        """Each entry of the trash and what became of it, and whether the run ran out of
        time: one the log names as renamed with no delete line after is deleted when
        `removing` and `out_of_time()` is false, and its delete line is written with
        `deleted_fields(renamed line, gone)` (by default the renamed line's fields, with
        `gone`); anything else is left and reported. `limit_s` is the run's limit, as the
        words of an entry left for time name it."""
        try:
            names = sorted(os.listdir(self.trash_dir))
        except (FileNotFoundError, NotADirectoryError):
            return [], False
        except OSError as exc:
            return [TrashEntry(self.trash_dir.name, self.trash_dir, LEFT,
                               f"it can't be read: {exc}")], False
        lines = files.read_records(self.log_file)
        renamed = {line.get("entry"): line for line in lines if line.get("act") == RENAMED}
        deleted = {line.get("entry"): line for line in lines if line.get("act") == DELETED}
        fields_of = _deleted_fields if deleted_fields is None else deleted_fields
        found, timed_out = [], False
        for name in names:
            path = self.trash_dir / name
            line = renamed.get(name)
            if line is None:
                found.append(TrashEntry(name, path, LEFT, "no line of the sweep's log names "
                                        "it, so it is not the sweep's to delete; look at it "
                                        "and delete it by hand"))
            elif name in deleted and deleted[name].get("gone") is not False:
                found.append(TrashEntry(name, path, LEFT, "the sweep deleted it once and this "
                                        "stayed: an entry on another device, or one it could "
                                        "not delete; look at it and delete it by hand"))
            elif not _real_dir(path):
                found.append(TrashEntry(name, path, LEFT, "it is not the folder the sweep "
                                        "moved there"))
            elif not removing:
                why = ("a sweep left parts of it after a delete"
                       if name in deleted else
                       "a sweep moved it there and stopped before its delete")
                found.append(TrashEntry(name, path, WOULD_DELETE, why))
            elif out_of_time():
                timed_out = True
                found.append(TrashEntry(name, path, LEFT, f"the run passed {limit_s:g} "
                                        "seconds, so the next run deletes it"))
            else:
                delete(path)
                gone = not os.path.lexists(path)
                self.write(DELETED, path, fields_of(line, gone))
                found.append(TrashEntry(name, path, DELETED) if gone else TrashEntry(
                    name, path, LEFT, "parts of it could not be deleted"))
        return found, timed_out


def _deleted_fields(line: Mapping, gone: bool) -> dict:  # noqa: FBT001 -- TrashLog.retry's callback protocol passes gone positionally
    """A retried entry's delete line: the fields of its renamed line, with `gone`."""
    return {**{key: value for key, value in line.items()
               if key not in ("at", "act", "place", "gone")}, "gone": gone}


def _real_dir(path: Path) -> bool:
    try:
        found = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(found.st_mode) and not stat.S_ISLNK(found.st_mode)


__all__ = [
    # keep-sorted start
    "DELETED",
    "LEFT",
    "NotMoved",
    "OPEN_FILES_TIMEOUT_S",
    "Processes",
    "READS",
    "RENAMED",
    "TRASH_LOG_MAX_BYTES",
    "TrashEntry",
    "TrashLog",
    "WOULD_DELETE",
    "argument_words",
    "changed_since",
    "cwd",
    "delete",
    "entry_stat",
    "env_values",
    "is_reparse_point",
    "mapped_files",
    "mount_points",
    "move_to_trash",
    "open_files",
    "process_table",
    "tree_problem",
    # keep-sorted end
]
