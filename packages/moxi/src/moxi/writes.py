"""Which audit events write, and where: the one reading of them a write guard shares.

CPython raises an audit event (`sys.addaudithook`) for each call that can change the
filesystem. A guard that judges writes reads those events here and keeps its own policy:
this module only says what an event would write.

- `EVENTS` is the name of every audit event that can write a path, so a hook returns at
  once on any other.
- `from_event(event, args)` gives a `Write`, the call's name and the path or paths it
  would write, each resolved the way the call follows it, or None for an event that
  writes nothing: an `open` without a write flag, a `mode=ro`, `mode=memory` or
  `:memory:` SQLite connect, an abstract or unnamed socket, an argument that names no
  path (a descriptor, an empty name).

The paths each event writes:

- `open` with any of `O_WRONLY`, `O_RDWR`, `O_CREAT`, `O_APPEND` or `O_TRUNC`, or a mode
  with `w`, `a`, `x` or `+`: the file, after symlinks;
- `os.rename` (`os.replace` raises it too): both ends; `os.symlink` and `os.link`: the
  new name; `os.remove` (and `os.unlink`), `os.rmdir`, `os.mkdir`, `shutil.rmtree`: the
  name itself, its last part not followed;
- `os.truncate`, `os.chmod`, `os.chown`, `os.utime`, `os.setxattr`, `os.removexattr`: the
  path, after symlinks;
- `shutil.copyfile` and `shutil.copytree`: the destination, after symlinks;
  `shutil.move`: the destination, its last part not followed;
- `sqlite3.connect`: the database file, a `file:` URI read for its path;
- `tempfile.mkstemp` and `tempfile.mkdtemp`: the name made;
- `socket.bind` of an `AF_UNIX` socket to a filesystem path: the socket's name, its
  last part not followed.

A name relative to a `dir_fd` is resolved from the descriptor on Linux, macOS and
Windows when the event carries one, and a name relative to the working directory
against it; a `dir_fd` that can't be read names no path. `open`'s event carries no
descriptor, so a relative open is judged against the working directory. On Windows a
long-form path (`\\\\?\\C:\\...`) is given as the plain path it names (`plain`).

On Windows a path resolves through the handle the system opens on it, and NTFS names an
item deleted while that handle is open by a name under the volume's `\\$Extend\\$Deleted`
folder, which no write can reach. Two removers of one directory at once can hand a
resolution that name. A resolution under it (matched in any case) is read back from the
name the call passed: the names after the deleted item's id are the passed path's last
names, so their count gives the deleted part's place; that part's parent is resolved by
the same rule (a parent also being deleted walks up again), and the deleted part's name
and the names after it are joined on it, the deleted part itself not followed. The rule
holds only where no passed part from the deleted part on is a link: where one is a
symlink, a junction or any other reparse point (a dangling link's target text can spell
the names after the id), or can't be read, or the names after the id are not the
passed path's, the deleted name stands, and a guard judges it as it is. What remains is
the race every write guard has: the place a name resolves to can change between the
judging and the write.

Standard library only, and nothing heavy imported at module level, since a hook reads
every event through it.
"""

from __future__ import annotations

import ntpath
import os
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass

#: Whether this is Windows, where a long-form path is read as the plain path it names;
#: tests replace it.
WINDOWS = os.name == "nt"

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


@dataclass(frozen=True)
class Write:
    """What one audit event would write: the call's name (the event's, as `open` or
    `os.rename`) and each path it writes, resolved."""

    call: str
    paths: tuple[str, ...]


def plain(path: str) -> str:
    """On Windows, a long-form path (`\\\\?\\C:\\...`, `\\\\?\\UNC\\server\\share\\...`)
    as the plain path it names; any other path as it is.

    Past the prefix Windows takes each name literally, so a long form whose plain path
    normalizes to something else (a `..`, a `.`, a `/`, a trailing separator) names no
    plain path and is kept long."""
    if not WINDOWS or not path.startswith("\\\\?\\"):
        return path
    rest = path[4:]
    if rest[:4].upper() == "UNC\\":
        named = "\\\\" + rest[4:]
    elif rest[:1].isalpha() and rest[1:3] == ":\\":
        named = rest
    else:
        return path
    return named if ntpath.normpath(named) == named else path


def from_event(event: str, args: tuple) -> Write | None:
    """What audit event `event`, raised with `args`, would write, or None when it writes
    no path (module doc)."""
    reader = _READERS.get(event)
    if reader is None:
        return None
    found = reader(tuple(args))
    return Write(event, found) if found else None


# -- resolving a path ------------------------------------------------------------------

def _fd_path(dir_fd: object) -> str | None:
    if dir_fd is None or dir_fd == -1:
        return os.getcwd()
    try:
        fd = int(dir_fd)  # type: ignore[call-overload]
    except (ValueError, TypeError, OverflowError):
        return None
    if sys.platform == "darwin":
        try:
            import fcntl

            value = fcntl.fcntl(fd, 50, b"\0" * 1024)  # F_GETPATH
            path = os.fsdecode(value).split("\0", 1)[0]
            return path or None
        except (OSError, TypeError, ValueError):
            return None
    if os.name == "nt":
        try:
            import ctypes
            import msvcrt
            from ctypes import wintypes

            get_path = ctypes.WinDLL("kernel32", use_last_error=True) \
                .GetFinalPathNameByHandleW
            get_path.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD,
                                 wintypes.DWORD)
            get_path.restype = wintypes.DWORD
            buffer = ctypes.create_unicode_buffer(32768)
            size = get_path(msvcrt.get_osfhandle(fd), buffer, len(buffer), 0)
            return plain(buffer.value) if 0 < size < len(buffer) else None
        except (OSError, ValueError, TypeError):
            return None
    for name in (f"/proc/self/fd/{fd}", f"/dev/fd/{fd}"):
        try:
            path = os.readlink(name)
        except OSError:
            continue
        if os.path.isabs(path):
            return path
    return None


def _resolve(path: object, dir_fd: object = None, *, follow: bool = True) -> str | None:
    """The real path a write to `path` lands on, or None when it names none."""
    if path is None or isinstance(path, int):
        return None
    try:
        text = os.fsdecode(path)  # type: ignore[arg-type]
    except TypeError:
        return None
    if not text:
        return None
    names = ntpath if WINDOWS else os.path
    if not names.isabs(text):
        base = _fd_path(dir_fd)
        if base is None:
            return None
        text = names.join(base, text)
    if follow:
        return _real(text)
    # Split before resolving: `link/../name` follows link and then walks back from its
    # target. Lexically collapsing the `..` first would judge a different destination.
    head, tail = names.split(text)
    return plain(names.join(_real(head), tail))


#: NTFS's folder of items deleted while a handle is open on them, after a volume's root,
#: in lower case.
_DELETED_DIR = "\\$extend\\$deleted\\"


def _real(text: str) -> str:
    """`text` after symlinks, as a plain path; on Windows a resolution under NTFS's
    deleted-items folder is read back from `text` (module doc)."""
    found = plain(os.path.realpath(text))
    return _undeleted(text, found) if WINDOWS else found


def _undeleted(text: str, found: str) -> str:
    """`found`, the resolution of `text`; where it names an item NTFS has deleted, the
    place `text` names: the deleted part's parent resolved, with the part's name and the
    names after it joined on."""
    drive, rest = ntpath.splitdrive(found)
    if not drive or not rest.lower().startswith(_DELETED_DIR):
        return found
    # `rest` is `\$Extend\$Deleted\<id>` and then the names realpath could not resolve
    # and joined as passed: their count places the deleted part among the passed names.
    after = [name for name in rest[len(_DELETED_DIR):].split("\\") if name][1:]
    passed_drive, passed_rest = ntpath.splitdrive(ntpath.normpath(text))
    passed = [name for name in passed_rest.split("\\") if name]
    kept = len(passed) - len(after)
    if not passed_drive or kept < 1 or [ntpath.normcase(name) for name in after] \
            != [ntpath.normcase(name) for name in passed[kept:]]:
        return found
    # Every passed part from the deleted part on must be no link: a dangling link's
    # target text, joined on by realpath, can spell the names after the id itself.
    if not all(_is_plain_name(passed_drive + "\\" + "\\".join(passed[:end]))
               for end in range(kept, len(passed) + 1)):
        return found
    parent = _real(passed_drive + "\\" + "\\".join(passed[:kept - 1]))
    return ntpath.join(parent, *passed[kept - 1:])


def _is_plain_name(path: str) -> bool:
    """Whether `path` is gone or names neither a symlink nor any other reparse point (a
    junction, say); False when it can't be read."""
    try:
        found = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        return False
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return not (stat.S_ISLNK(found.st_mode)
                or getattr(found, "st_file_attributes", 0) & reparse)


# -- the readers -----------------------------------------------------------------------

_Reader = Callable[[tuple], tuple[str, ...]]


def _one(path: str | None) -> tuple[str, ...]:
    return () if path is None else (path,)


def _on_open(args: tuple) -> tuple[str, ...]:
    """`open` carries no directory descriptor, so a relative path is the working
    directory's."""
    path, mode, flags = (args + (None, None, None))[:3]
    writes = ((isinstance(mode, str) and any(c in mode for c in "wax+"))
              or (isinstance(flags, int) and bool(flags & _WRITE_FLAGS)))
    return _one(_resolve(path)) if writes else ()


def _sqlite_uri_path(database: str) -> str | None:
    """The native path SQLite opens for a `file:` URI, after URI decoding."""
    from urllib.parse import unquote_to_bytes, urlsplit

    parts = urlsplit(database)
    try:
        path = os.fsdecode(unquote_to_bytes(parts.path))
    except (TypeError, UnicodeError):
        return None
    if not path:
        return None
    if WINDOWS:
        if parts.netloc and parts.netloc.lower() != "localhost":
            return "\\\\" + parts.netloc + path.replace("/", "\\")
        if len(path) >= 3 and path[0] == "/" and path[1].isalpha() \
                and path[2] == ":":
            path = path[1:]
        return path.replace("/", "\\")
    if parts.netloc and parts.netloc.lower() != "localhost":
        return f"//{parts.netloc}{path}"
    return path


def _on_sqlite(args: tuple) -> tuple[str, ...]:
    database = args[0] if args else None
    if isinstance(database, bytes):
        database = os.fsdecode(database)
    if isinstance(database, os.PathLike):
        database = os.fspath(database)
    if not isinstance(database, str) or database in ("", ":memory:"):
        return ()
    if database.startswith("file:"):
        from urllib.parse import parse_qs, urlsplit

        parts = urlsplit(database)
        if parse_qs(parts.query).get("mode", [""])[-1] in ("ro", "memory"):
            return ()
        database = _sqlite_uri_path(database)
        if database is None:
            return ()
    return _one(_resolve(database))


def _unix_path(address: object) -> object:
    """A filesystem AF_UNIX address, or None (abstract or unnamed)."""
    if isinstance(address, (str, bytes)) and address and address[:1] not in ("\0", b"\0"):
        return address
    return None


def _on_bind(args: tuple) -> tuple[str, ...]:
    sock, address = (args + (None, None))[:2]
    socket = sys.modules.get("socket")
    unix = getattr(socket, "AF_UNIX", None) if socket is not None else None
    if unix is None or getattr(sock, "family", None) != unix:
        return ()
    path = _unix_path(address)
    return () if path is None else _one(_resolve(path, follow=False))


def _arg(index: int, *, dir_fd: int | None = None, follow: bool = True) -> _Reader:
    def read(args: tuple) -> tuple[str, ...]:
        if len(args) <= index:
            return ()
        fd = args[dir_fd] if dir_fd is not None and len(args) > dir_fd else None
        return _one(_resolve(args[index], fd, follow=follow))
    return read


def _both() -> _Reader:
    first = _arg(0, dir_fd=2, follow=False)
    second = _arg(1, dir_fd=3, follow=False)
    return lambda args: first(args) + second(args)


_READERS: dict[str, _Reader] = {
    "open": _on_open,
    "os.mkdir": _arg(0, dir_fd=2, follow=False),
    "os.rename": _both(),
    "os.remove": _arg(0, dir_fd=1, follow=False),
    "os.rmdir": _arg(0, dir_fd=1, follow=False),
    "os.symlink": _arg(1, dir_fd=2, follow=False),
    "os.link": _arg(1, dir_fd=3, follow=False),
    "os.truncate": _arg(0),
    "os.chmod": _arg(0, dir_fd=2),
    "os.chown": _arg(0, dir_fd=3),
    "os.utime": _arg(0, dir_fd=3),
    "os.setxattr": _arg(0),
    "os.removexattr": _arg(0),
    "shutil.rmtree": _arg(0, dir_fd=1, follow=False),
    "shutil.copyfile": _arg(1),
    "shutil.copytree": _arg(1),
    "shutil.move": _arg(1, follow=False),
    "sqlite3.connect": _on_sqlite,
    "tempfile.mkstemp": _arg(0),
    "tempfile.mkdtemp": _arg(0),
    "socket.bind": _on_bind,
}

#: The name of every audit event that can write a path.
EVENTS: frozenset[str] = frozenset(_READERS)


__all__ = ["EVENTS", "Write", "from_event", "plain"]
