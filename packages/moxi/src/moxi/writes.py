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

A name relative to a `dir_fd` is resolved through `/proc/self/fd`, and a name relative
to the working directory against it; a `dir_fd` that can't be read names no path. On
Windows a long-form path (`\\\\?\\C:\\...`) is given as the plain path it names
(`plain`).

Standard library only, and nothing heavy imported at module level, since a hook reads
every event through it.
"""

from __future__ import annotations

import ntpath
import os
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
        return os.readlink(f"/proc/self/fd/{int(dir_fd)}")  # type: ignore[call-overload]
    except (OSError, ValueError, TypeError):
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
    if not os.path.isabs(text):
        base = _fd_path(dir_fd)
        if base is None:
            return None
        text = os.path.join(base, text)
    if follow:
        return plain(os.path.realpath(text))
    head, tail = os.path.split(os.path.normpath(text))
    return plain(os.path.join(os.path.realpath(head), tail))


# -- the readers -----------------------------------------------------------------------

_Reader = Callable[[tuple], tuple[str, ...]]


def _one(path: str | None) -> tuple[str, ...]:
    return () if path is None else (path,)


def _on_open(args: tuple) -> tuple[str, ...]:
    path, mode, flags = (args + (None, None, None))[:3]
    writes = ((isinstance(mode, str) and any(c in mode for c in "wax+"))
              or (isinstance(flags, int) and bool(flags & _WRITE_FLAGS)))
    return _one(_resolve(path)) if writes else ()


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
        database = parts.path
        if not database:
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
