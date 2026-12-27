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
must still be under a root, so a link inside a root that leads out of every root is
refused like any path outside. A listed folder that is a link or a junction
(`DirEntry.is_symlink()` or `is_junction()`, the one test on every system) is resolved
the same way, and left out when it leads out of every root, so the list never offers a
folder the read then refuses. A resolved path is first compared with the roots as
written; a root is resolved only when that compare doesn't place the path, and only
until one places it.

**The listing** holds folders alone, never a file's name, and leaves out hidden ones: a
name starting with `.`, and one whose `stat` carries Windows' hidden or system attribute
or macOS' hidden flag. Names are sorted ignoring case, then as written. It only reads:
nothing is made.

**Bounds.** Each root has threads of its own, from `moxi_projects.pagestat.Pool`: one
that takes its state and resolves it, which a read waits on at most `ROOT_BOUND_S` for
each root, and `WORKERS` that resolve and list the folders under it, which a read waits
on at most `BOUND_S` together. A root on a mount that hangs answers `unknown`, and a read
under it `slow`, rather than hold the server's thread; it holds only its own threads, so
every other root still reads, and once a call of it is out the next read doesn't wait
for it again.

Standard library and projects' own modules only.
"""

from __future__ import annotations

import os
import stat as stat_mode
import threading
import time
from dataclasses import dataclass
from types import ModuleType

from moxi_projects import pagestat

#: The most folders one answer lists.
LIST_MAX = 200
#: The most threads that resolve and list folders under one root at once.
WORKERS = 2
#: How long a read waits for its folder to be resolved and listed, in seconds.
BOUND_S = 1.5
#: How long a read waits for one root's state, and for one root to be resolved, in seconds.
ROOT_BOUND_S = 0.25
#: How long an answer that came after its read gave up is kept, in seconds.
KEPT_S = 1.0

#: Windows' file attributes that hide a folder: hidden and system.
_WINDOWS_HIDDEN = 0x2 | 0x4
#: Whether this system's `stat` can carry a hidden attribute or flag, so a listing asks it.
_FLAGGED = os.name == "nt" or hasattr(os, "chflags")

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


def flagged_hidden(found: object) -> bool:
    """Whether a `stat` result carries Windows' hidden or system attribute or macOS' hidden
    flag; one without either field (Linux's) carries none."""
    return bool(getattr(found, "st_file_attributes", 0) & _WINDOWS_HIDDEN
                or getattr(found, "st_flags", 0) & stat_mode.UF_HIDDEN)


def _hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith("."):
        return True
    return _FLAGGED and flagged_hidden(entry.stat(follow_symlinks=False))


def _real(path: str) -> str:
    return os.path.realpath(path)


def _stat(path: str) -> os.stat_result:
    return os.stat(path)


def _scandir(path: str):
    return os.scandir(path)


@dataclass(frozen=True)
class _Listing:
    """What a folder's listing found: `state`, `LISTED`, `GONE` or `UNREADABLE`; `names`,
    each folder's name with its resolved path when it is a link or junction, else None."""

    state: str
    names: tuple[tuple[str, str | None], ...] = ()


def _list_dir(path: str) -> _Listing:
    names: list[tuple[str, str | None]] = []
    try:
        with _scandir(path) as entries:
            for entry in entries:
                try:
                    if _hidden(entry) or not entry.is_dir():
                        continue
                    linked = entry.is_symlink() or entry.is_junction()
                    names.append((entry.name, _real(entry.path) if linked else None))
                except OSError:
                    continue
    except (FileNotFoundError, NotADirectoryError):
        return _Listing(GONE)
    except OSError:
        return _Listing(UNREADABLE)
    return _Listing(LISTED, tuple(names))


def _root_state(root: str) -> str | None:
    try:
        found = _stat(root)
    except (FileNotFoundError, NotADirectoryError):
        return pagestat.MISSING
    except (OSError, ValueError):
        return None
    return pagestat.DIR if stat_mode.S_ISDIR(found.st_mode) else pagestat.OTHER


def _ask_root(key: tuple[str, str]) -> str | None:
    """A root's pool's `ask`: `("state", root)`, its `pagestat` state; `("real", root)`, the
    root resolved."""
    what, root = key
    return _root_state(root) if what == "state" else _real(root)


def _ask_dir(key: tuple[str, str]) -> object:
    """A root's listing pool's `ask`: `("real", path)`, the path resolved; `("list", path)`,
    its `_Listing`."""
    what, path = key
    return _real(path) if what == "real" else _list_dir(path)


#: Each root's pools, by `(kind, root)`: `"root"` for its state and resolving, `"list"` for
#: the folders under it. Made on first use.
_POOLS: dict[tuple[str, str], pagestat.Pool] = {}
_POOLS_LOCK = threading.Lock()


def _pool(kind: str, root: str) -> pagestat.Pool:
    with _POOLS_LOCK:
        found = _POOLS.get((kind, root))
        if found is None:
            found = (pagestat.Pool(workers=1, kept_s=KEPT_S, ask=_ask_root,
                                   name="moxi-projects-browse-root") if kind == "root" else
                     pagestat.Pool(workers=WORKERS, kept_s=KEPT_S, ask=_ask_dir,
                                   name="moxi-projects-browse"))
            _POOLS[(kind, root)] = found
        return found


def _ask(pool: pagestat.Pool, key: tuple[str, str], timeout_s: float) -> object:
    return pool.look([key], timeout_s=max(0.0, timeout_s))[key]


def states(roots: list[str]) -> dict[str, str | None]:
    """Each of `roots`' state (`pagestat.DIR`, `OTHER` or `MISSING`), or None when it can't
    say or hasn't answered within `ROOT_BOUND_S`, asked of each root's own thread."""
    return {root: _ask(_pool("root", root), ("state", root), ROOT_BOUND_S)
            for root in roots}


class _Placer:
    """Whether a resolved path is under one of `roots` (the module doc's link rule),
    resolving a root, on its own thread within `ROOT_BOUND_S`, only when a path needs it."""

    def __init__(self, roots: list[str]):
        self._roots = roots
        self._real: dict[str, str | None] = {}

    def __call__(self, real: str) -> bool | None:
        """True when under a root, False when under none, None when it is under none of the
        roots that answered and a root it needed hasn't."""
        if inside_any(real, self._roots) is not None:
            return True
        unanswered = False
        for root in self._roots:
            if root not in self._real:
                self._real[root] = _ask(_pool("root", root), ("real", root), ROOT_BOUND_S)
            real_root = self._real[root]
            if real_root is None:
                unanswered = True
            elif parts_below(real, real_root) is not None:
                return True
        return None if unanswered else False


def look(path: str, roots: list[str]) -> Read | None:
    """Resolve `path`, check it is still under one of `roots`, and list its folders (the
    module doc), on the threads of the root it is under as written; None when that hasn't
    answered within `BOUND_S`, or a root it needed to be placed hasn't."""
    root = inside_any(path, roots)
    if root is None:
        return Read(OUTSIDE)
    pool = _pool("list", root)
    deadline = time.monotonic() + BOUND_S
    real = _ask(pool, ("real", path), BOUND_S)
    if real is None:
        return None
    placed = _Placer(roots)
    inside = placed(real)
    if inside is not True:
        return None if inside is None else Read(OUTSIDE)
    listing = _ask(pool, ("list", path), deadline - time.monotonic())
    if listing is None:
        return None
    if listing.state != LISTED:
        return Read(listing.state)
    kept = [name for name, linked in listing.names
            if linked is None or placed(linked) is True]
    return Read(LISTED, tuple(sorted(kept, key=lambda name: (name.casefold(), name))))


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


__all__ = ["BOUND_S", "GONE", "KEPT_S", "LISTED", "LIST_MAX", "OUTSIDE", "ROOT_BOUND_S", "Read",
           "UNREADABLE", "WORKERS", "crumbs", "flagged_hidden", "has_up", "inside_any", "look",
           "parts_below", "roots", "states"]
