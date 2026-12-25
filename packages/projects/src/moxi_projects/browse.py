"""Browse: the folders the Add form may list, read on the page server for `/api/browse`.

**The roots.** Browse lists folders under its roots alone: the home folder
`moxi.paths.home()` places, then each folder of projects' `browse.roots` setting, in its
order, a leading `~` taken as that home. Two spellings of one root (by `os.path.normcase`)
count once. A root is shown as written, made normal, never resolved.

**The path rules** (`has_up`, `parts_below`, `crumbs`) take the path flavour as an
argument (`posixpath` or `ntpath`), so both are tested on any system. A path is refused
when it holds a `..` part or isn't absolute. It is under a root when its drive and parts
start with the root's, each compared after the flavour's `normcase`: Windows' flavour
ignores case and takes `/` and `\\` both, a drive letter or a UNC share as its drive;
the POSIX flavour compares as written, so two names that differ by case alone are two
folders. A path is shown joined from its root by the flavour's own separator.

**Links.** A path that passes the rules as written is resolved (`os.path.realpath`) and
must still be under a root resolved the same way, so a link inside a root that leads out
of every root is refused like any path outside. A listed folder that is a link leading
out of every root is left out.

**The listing** holds folders alone, never a file's name, and leaves out hidden ones: a
name starting with `.`, and on Windows one marked hidden or system, on macOS one flagged
hidden. Names are sorted ignoring case, then as written. It only reads: nothing is made.

**Bounds.** Resolving and listing touch the filesystem, so each runs on a pool of this
server's own (`moxi_projects.pagestat.Pool`, `WORKERS` threads), and the read waits at
most `BOUND_S` for it: a folder on a mount that hangs answers `slow` rather than hold the
server's thread.

Standard library and projects' own modules only.
"""

from __future__ import annotations

import os
import stat as stat_mode
import sys
from dataclasses import dataclass
from types import ModuleType

from moxi_projects import pagestat

#: The most folders one answer lists.
LIST_MAX = 200
#: The most threads that resolve and list at once.
WORKERS = 2
#: How long a read waits for its folder to be resolved and listed, in seconds.
BOUND_S = 1.5
#: How long a listing that ended after its read gave up is kept, in seconds.
KEPT_S = 1.0

#: Windows' file attributes that hide a folder: hidden and system.
_WINDOWS_HIDDEN = 0x2 | 0x4

#: What a listing came to: listed, or the folder isn't there, can't be read, or resolves
#: outside every root.
LISTED = "listed"
GONE = "gone"
UNREADABLE = "unreadable"
OUTSIDE = "outside"


def _parts(rest: str, flavour: ModuleType) -> list[str]:
    seps = "/\\" if flavour.__name__ == "ntpath" else "/"
    out = [rest]
    for sep in seps:
        out = [piece for part in out for piece in part.split(sep)]
    return [part for part in out if part]


def has_up(path: str, flavour: ModuleType = os.path) -> bool:
    """Whether `path` holds a `..` part, by `flavour`'s separators."""
    return ".." in _parts(flavour.splitdrive(path)[1], flavour)


def parts_below(path: str, root: str, flavour: ModuleType = os.path) -> tuple[str, ...] | None:
    """The parts of `path` under `root` as `path` spells them, `()` for the root itself, or
    None when `path` isn't the root or under it (the module doc's rule)."""
    path_drive, path_rest = flavour.splitdrive(flavour.normpath(path))
    root_drive, root_rest = flavour.splitdrive(flavour.normpath(root))
    if flavour.normcase(path_drive) != flavour.normcase(root_drive):
        return None
    path_parts, root_parts = _parts(path_rest, flavour), _parts(root_rest, flavour)
    if len(path_parts) < len(root_parts):
        return None
    if any(flavour.normcase(a) != flavour.normcase(b) for a, b in zip(path_parts, root_parts)):
        return None
    return tuple(path_parts[len(root_parts):])


def crumbs(root: str, parts: tuple[str, ...],
           flavour: ModuleType = os.path) -> list[tuple[str, str]]:
    """`(name, path)` from `root` down through each of `parts`: the root's name is the root
    as written, each path joined with `flavour`'s separator."""
    out = [(root, root)]
    here = root
    for part in parts:
        here = flavour.join(here, part)
        out.append((part, here))
    return out


def inside_any(path: str, roots: list[str], flavour: ModuleType = os.path) -> str | None:
    """The first of `roots` with the fewest parts that `path` is under, or None."""
    found = [root for root in roots if parts_below(path, root, flavour) is not None]
    return min(found, key=lambda root: len(_parts(flavour.splitdrive(root)[1], flavour)),
               default=None)


@dataclass(frozen=True)
class Read:
    """What resolving and listing a folder came to: `state`, one of `LISTED`, `GONE`,
    `UNREADABLE` and `OUTSIDE`; `names`, every folder listed, sorted."""

    state: str
    names: tuple[str, ...] = ()


def _hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith("."):
        return True
    if os.name != "nt" and sys.platform != "darwin":
        return False
    found = entry.stat(follow_symlinks=False)
    if os.name == "nt":
        return bool(getattr(found, "st_file_attributes", 0) & _WINDOWS_HIDDEN)
    return bool(getattr(found, "st_flags", 0) & getattr(stat_mode, "UF_HIDDEN", 0))


def _real(path: str) -> str:
    return os.path.realpath(path)


def read_folder(path: str, roots: list[str]) -> Read:
    """Resolve `path`, check it is still under one of `roots` resolved, and list its
    folders (the module doc). Touches the filesystem, unbounded: run it on the pool."""
    real_roots = [_real(root) for root in roots]
    if inside_any(_real(path), real_roots) is None:
        return Read(OUTSIDE)
    names: list[str] = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if _hidden(entry) or not entry.is_dir():
                        continue
                    if entry.is_symlink() and inside_any(_real(entry.path), real_roots) is None:
                        continue
                except OSError:
                    continue
                names.append(entry.name)
    except (FileNotFoundError, NotADirectoryError):
        return Read(GONE)
    except OSError:
        return Read(UNREADABLE)
    return Read(LISTED, tuple(sorted(names, key=lambda name: (name.casefold(), name))))


def _asked(key: tuple[str, tuple[str, ...]]) -> Read:
    """The pool's `ask`: a folder keyed with the roots it is read under."""
    path, roots = key
    return read_folder(path, list(roots))


_POOL = pagestat.Pool(workers=WORKERS, kept_s=KEPT_S, ask=_asked, name="moxi-projects-browse")


def look(path: str, roots: list[str]) -> Read | None:
    """`read_folder(path, roots)` on this server's browse pool, within `BOUND_S`; None when
    it has not answered by then."""
    key = (path, tuple(roots))
    return _POOL.look([key], timeout_s=BOUND_S)[key]


def roots(home: str | None) -> tuple[list[str], str | None]:
    """Browse's roots (the module doc), with `home` the home folder or None when nothing
    places one, and the line to show when projects' config can't be read, else None. With
    the config unreadable the roots are the home alone."""
    from moxi.config import ConfigError

    from moxi_projects import settings

    found = [] if home is None else [os.path.normpath(home)]
    note = None
    try:
        extra = settings.read_browse_roots()
    except ConfigError as exc:
        extra = ()
        note = f"projects' config can't be read, so Browse lists your home folder alone: {exc}"
    for entry in extra:
        if entry == "~" or entry.startswith(("~/", "~" + os.sep)):
            if home is None:
                continue
            entry = os.path.join(home, entry[2:]) if len(entry) > 1 else home
        entry = os.path.normpath(entry)
        if not any(os.path.normcase(entry) == os.path.normcase(r) for r in found):
            found.append(entry)
    return found, note


__all__ = ["BOUND_S", "GONE", "KEPT_S", "LISTED", "LIST_MAX", "OUTSIDE", "Read", "UNREADABLE",
           "WORKERS", "crumbs", "has_up", "inside_any", "look", "parts_below", "read_folder",
           "roots"]
