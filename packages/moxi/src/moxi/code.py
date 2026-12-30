"""Know whether this process holds Moxi code older than the installed copy.

``Held`` takes one snapshot near process start and installs an observing import finder.
The finder never finds a module.  Before another Moxi module is loaded, it notices an
install whose records moved and remembers every Moxi file already loaded.  ``look``
compares those files with the settled install and returns a JSON-ready mapping:

``state``
    ``current``, ``old`` or ``unknown``.
``packages``
    The short names of changed packages when the state is ``old``.
``since``
    The earliest relevant install time, as a Unix timestamp, when known.
``why``
    Why the answer is ``unknown``, otherwise ``None``.

``look`` never waits for a comparison.  While one is owed or running the answer is
``unknown``, and a later look gives what it found.

The optional ``files`` mapping names placed files a restart would load again, such as a
harness plugin copy, by their package's short name.  Importing this module alone changes
nothing; only constructing ``Held`` adds the finder.  Observation is fail-open: no fault
here may stop process startup or an import.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.abc
import importlib.metadata
import importlib.util
import json
import os
import re
import sys
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

SETTLE_S = 60.0
_COMPARING = "a Moxi update is being compared"

_RUNS = re.compile(r"[-_.]+")
_CURRENT = "current"
_OLD = "old"
_UNKNOWN = "unknown"

#: Each package's or placed file's stamp, or None for a file that could not be read.
_Stamps = dict[str, tuple[int, int, int, int] | None]


def _wall_time() -> float:
    return time.time()


def _monotonic() -> float:
    return time.monotonic()


_LINUX = sys.platform.startswith("linux")
_PROC_STAT = "/proc/self/stat"
_PROC_UPTIME = "/proc/uptime"


def _own_start() -> float | None:
    """When this process started, in seconds since the epoch, or None when unread.

    On Linux psutil's start is the boot time in whole seconds plus ticks, so it can read up
    to a second early, and an install written just before the start would count as made
    during this process.  There the start is read from /proc instead, never later than the
    true start.  Elsewhere, or when /proc can't be read, psutil's start stands.
    """
    if _LINUX:
        try:
            return _proc_start()
        except (OSError, ValueError, IndexError):
            pass
    from . import proc

    process = proc.identity(os.getpid())
    return None if process is None else process.started


def _proc_start() -> float:
    # The wall clock is read before the uptime, so the boot time it gives is never late
    # by the gap between the two reads.  A wall-clock step (NTP, a hand change) between
    # the two reads moves the result by that step either way; the reads are microseconds
    # apart, so that is left as a risk.
    now = _wall_time()
    with open(_PROC_UPTIME, encoding="ascii") as fh:
        uptime = fh.read()
    with open(_PROC_STAT, encoding="utf-8", errors="replace") as fh:
        stat = fh.read()
    return _linux_start(stat, uptime, now, os.sysconf("SC_CLK_TCK"))


def _linux_start(stat: str, uptime: str, now: float, ticks_per_s: int) -> float:
    """The start a /proc/<pid>/stat line gives, floored so it is never after the true one.

    Field 22 is the start in clock ticks since boot, cut down to the tick.  The boot time is
    `now` less /proc/uptime, which is cut down to its last printed digit, so it can be late
    by up to one step of that digit; one step is taken off.  The command name in field 2
    may hold spaces or parentheses, so fields are counted after its last ")".
    """
    if ticks_per_s <= 0:
        raise ValueError(f"clock ticks per second: {ticks_per_s}")
    ticks = int(stat[stat.rindex(")") + 1:].split()[19])
    up_text = uptime.split()[0]
    decimals = len(up_text.partition(".")[2])
    return now - float(up_text) + ticks / ticks_per_s - 10.0 ** -decimals


def _normalized(name: str) -> str:
    return _RUNS.sub("-", name).lower()


def _is_moxi_distribution(name: str) -> bool:
    name = _normalized(name)
    return name == "moxi" or name.startswith("moxi-")


def _short(name: str) -> str:
    name = _normalized(name)
    return name.removeprefix("moxi-")


def _moxi_import(fullname: str) -> bool:
    top = fullname.partition(".")[0]
    return top == "moxi" or top.startswith("moxi_")


def _path(path: os.PathLike[str] | str) -> str:
    return os.path.normcase(os.path.realpath(os.fspath(path)))


def _listed_path(path: os.PathLike[str] | str) -> str:
    """Normalize a RECORD or module path without resolving every listed file."""
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _file_hash(path: str) -> str:
    with open(path, "rb") as fh:
        return "sha256=" + hashlib.file_digest(fh, "sha256").hexdigest()


def _stamp(path: str) -> tuple[int, int, int, int]:
    found = os.stat(path)
    return (found.st_mtime_ns, found.st_size, found.st_dev, found.st_ino)


def _record_path(dist: importlib.metadata.Distribution) -> str:
    root = getattr(dist, "_path", None)
    if root is None:
        raise OSError(f"{dist.metadata.get('Name', 'a distribution')} has no RECORD path")
    return _path(Path(root) / "RECORD")


def _editable(dist: importlib.metadata.Distribution) -> bool:
    text = dist.read_text("direct_url.json")
    if not text:
        return False
    data = json.loads(text)
    return (isinstance(data, dict) and isinstance(data.get("dir_info"), dict)
            and data["dir_info"].get("editable") is True)


def _read_record(dist: importlib.metadata.Distribution) -> tuple[str, dict[str, str]]:
    record_path = _record_path(dist)
    text = dist.read_text("RECORD")
    if text is None:
        raise OSError(f"{dist.metadata.get('Name', 'a distribution')} has no RECORD")
    hashes: dict[str, str] = {}
    for fields in csv.reader(text.splitlines(), strict=True):
        if not fields or not fields[0]:
            continue
        found = _listed_path(dist.locate_file(fields[0]))
        digest = fields[1] if len(fields) > 1 and fields[1] else ""
        if not digest and os.path.isfile(found):
            digest = _file_hash(found)
        hashes[found] = digest
    return record_path, hashes


def _all_distributions():
    return importlib.metadata.distributions()


def _one_distribution(name: str):
    return importlib.metadata.distribution(name)


def _installed(name: str) -> bool:
    try:
        _one_distribution(name)
    except importlib.metadata.PackageNotFoundError:
        return False
    return True


def _file_loaded(package: str) -> bool:
    """Whether this process has loaded a file of the import package ``package``.

    A folder an uninstall left behind imports as a package with no file.
    """
    if package not in sys.modules:
        return False
    return any((name == package or name.startswith(package + "."))
               and isinstance(getattr(module, "__file__", None), str)
               for name, module in sys.modules.copy().items())


@dataclass(frozen=True)
class _Package:
    name: str
    label: str
    dist: importlib.metadata.Distribution
    record_path: str
    hashes: dict[str, str]
    stamp: tuple[int, int, int, int]
    record_mtime: float
    editable: bool


def _package(dist: importlib.metadata.Distribution) -> _Package | None:
    name = dist.metadata.get("Name")
    if not isinstance(name, str) or not _is_moxi_distribution(name):
        return None
    name = _normalized(name)
    record_path, hashes = _read_record(dist)
    stamp = _stamp(record_path)
    return _Package(name, _short(name), dist, record_path, hashes, stamp,
                    os.stat(record_path).st_mtime, _editable(dist))


def _module_files(*, moxi_only: bool = False, grouped: bool = False,
                  include_missing: bool = False):
    """The loaded modules' files, normalized without resolving them.

    With ``moxi_only``, only top-level packages named ``moxi`` or ``moxi_*`` count.
    With ``grouped``, return one tuple per top-level package instead of one flat list.
    ``include_missing`` gives such a package one ``None`` entry when a loaded module has
    no file. The store-upgrade gate uses the grouped form, so this stays the one walk of
    loaded Moxi files in the process.
    """
    try:
        modules = tuple(sys.modules.values())
    except RuntimeError:
        modules = tuple(sys.modules.copy().values())
    found: list[str | None] = []
    packages: dict[str, list[str | None]] = {}
    for module in modules:
        if not isinstance(module, ModuleType):
            continue
        name = getattr(module, "__name__", "")
        if not isinstance(name, str):
            continue
        package = name.partition(".")[0]
        if moxi_only and not _moxi_import(package):
            continue
        path = getattr(module, "__file__", None)
        if not isinstance(path, str):
            if include_missing:
                (packages.setdefault(package, []) if grouped else found).append(None)
            continue
        target = packages.setdefault(package, []) if grouped else found
        target.append(_listed_path(path))
        if path.endswith((".pyc", ".pyo")):
            try:
                target.append(_listed_path(importlib.util.source_from_cache(path)))
            except (NotImplementedError, ValueError):
                pass
    if grouped:
        return {name: tuple(paths) for name, paths in packages.items()}
    return found


class _Finder(importlib.abc.MetaPathFinder):
    """An observer that never supplies an import spec."""

    def __init__(self, held: Held):
        self.held = held

    def find_spec(self, fullname: str, path=None, target=None):
        if _moxi_import(fullname):
            try:
                self.held._before_load(fullname)
            except Exception as exc:  # noqa: BLE001 -- observing an import is fail-open
                self.held._failed("the import observer failed", exc)
        return None


class Held:
    """The Moxi files held by one long-lived process.

    ``files`` maps a package's short name to a placed file this process loaded and a
    restart would load again.  Constructing this object never raises because an answer
    of ``unknown`` is safer than preventing the process from starting.
    """

    def __init__(self, *, files: Mapping[str, os.PathLike[str] | str] | None = None):
        self._lock = threading.RLock()
        self._started: float | None = None
        self._packages: dict[str, _Package] = {}
        self._held: dict[str, set[str]] = {}
        self._placed = {_short(name): _path(path) for name, path in (files or {}).items()}
        self._placed_hashes: dict[str, str] = {}
        self._placed_stamps: dict[str, tuple[int, int, int, int] | None] = {}
        self._missing_at: dict[str, tuple[float, float]] = {}
        self._pending = False
        self._state = _CURRENT
        self._changed: tuple[str, ...] = ()
        self._since: float | None = None
        self._why: str | None = None
        self._unrecoverable = False
        self._comparison: threading.Thread | None = None
        #: The stamps the last unfinished comparison began from, and the monotonic time
        #: from which another may begin though none of them moved.
        self._compared_from: tuple[_Stamps, _Stamps] | None = None
        self._compare_again_at = 0.0
        self._comparison_held: dict[str, set[str]] = {}
        self._capture_loads = False
        #: Packages not in ``_packages`` that the next comparison looks for.
        self._discover: set[str] = set()
        #: Import packages asked for while not installed.  One is no sign of an update
        #: until a file of it is loaded, so it owes no comparison before that.
        self._absent: set[str] = set()
        self._finder = _Finder(self)

        try:
            self._started = _own_start()
            if self._started is None:
                raise OSError("this process's start time could not be read")
        except Exception as exc:  # noqa: BLE001 -- startup must continue
            self._failed("this process's start time could not be read", exc,
                         unrecoverable=True)
        try:
            self._take_initial()
        except Exception as exc:  # noqa: BLE001 -- startup must continue
            self._failed("the installed Moxi records could not be read", exc,
                         unrecoverable=True)
        try:
            sys.meta_path.insert(0, self._finder)
        except Exception as exc:  # noqa: BLE001 -- startup must continue
            self._failed("the import observer could not be installed", exc,
                         unrecoverable=True)

    def _take_initial(self) -> None:
        for dist in _all_distributions():
            found_name = dist.metadata.get("Name")
            name = _normalized(found_name) if isinstance(found_name, str) else ""
            if not _is_moxi_distribution(name) or name in self._packages:
                continue
            package = _package(dist)
            if package is not None:
                self._packages[package.name] = package
        for label, path in self._placed.items():
            try:
                self._placed_hashes[label] = _file_hash(path)
                self._placed_stamps[label] = _stamp(path)
            except OSError:
                self._placed_hashes[label] = ""
                self._placed_stamps[label] = None
        self._note_loaded()

        if self._started is None:
            self._unknown("this process's start time could not be read")
            return
        started_during = [package for package in self._packages.values()
                          if package.record_mtime > self._started]
        if started_during:
            self._old(started_during,
                      min(package.record_mtime for package in started_during))
            return
        editable = sorted(package.label for package in self._packages.values()
                          if package.editable)
        if editable:
            self._unknown("editable Moxi install: " + ", ".join(editable))
            return
        newest = max((package.record_mtime for package in self._packages.values()),
                     default=0.0)
        if newest and self._started - newest < SETTLE_S:
            self._pending = True
            # Nothing is noted yet, so each look and import until the first comparison
            # notes what is loaded, an update in between included.
            self._capture_loads = True
            self._unknown("a Moxi update may still be being written")

    def _answer(self) -> dict[str, Any]:
        return {"state": self._state, "packages": list(self._changed),
                "since": self._since, "why": self._why}

    def _unknown(self, why: str) -> None:
        if self._state == _OLD:
            return
        self._state = _UNKNOWN
        self._changed = ()
        self._since = None
        self._why = why

    def _current(self) -> None:
        if self._state == _OLD:
            return
        editable = sorted(package.label for package in self._packages.values()
                          if package.editable)
        if editable:
            self._unknown("editable Moxi install: " + ", ".join(editable))
            return
        self._state = _CURRENT
        self._changed = ()
        self._since = None
        self._why = None

    def _old(self, packages: list[_Package] | set[str], since: float | None) -> None:
        labels = ({package.label for package in packages}
                  if isinstance(packages, list) else packages)
        self._state = _OLD
        self._changed = tuple(sorted(labels))
        self._since = since
        self._why = None

    def _failed(self, what: str, exc: BaseException, *, unrecoverable: bool = True) -> None:
        with self._lock:
            self._unrecoverable = self._unrecoverable or unrecoverable
            self._unknown(f"{what}: {type(exc).__name__}: {exc}")

    def _note_loaded(self) -> None:
        paths = _module_files()
        for package in self._packages.values():
            held = self._held.setdefault(package.name, set())
            held.update(path for path in paths if path in package.hashes)

    def _before_load(self, fullname: str) -> None:
        with self._lock:
            top = fullname.partition(".")[0]
            if top.startswith("moxi_"):
                name = _normalized("moxi-" + top.removeprefix("moxi_"))
                if name not in self._packages:
                    if _installed(name):
                        self._absent.discard(top)
                        self._discover.add(name)
                    else:
                        self._absent.add(top)
            self._observe()

    def _observe(self) -> None:
        """Notice changed stamps and start comparison without reading a RECORD."""
        if self._state == _OLD or self._unrecoverable:
            return
        for top in tuple(self._absent):
            if _file_loaded(top):
                self._absent.discard(top)
                self._discover.add(_normalized(top))
        observed = self._observed()
        changed = self._changed_stamps(observed)
        if not self._pending and not self._discover and not changed:
            return
        if not self._pending:
            self._pending = True
            self._note_loaded()
            self._comparison_held = {name: set(paths)
                                     for name, paths in self._held.items()}
            records, _ = observed
            now = _wall_time()
            self._capture_loads = any(
                stamp is None or now - stamp[0] / 1_000_000_000 < SETTLE_S
                for name, stamp in records.items()
                if stamp != self._packages[name].stamp)
        elif self._capture_loads:
            self._note_loaded()
            self._comparison_held = {name: set(paths)
                                     for name, paths in self._held.items()}
        if self._state == _CURRENT:
            self._unknown(_COMPARING)
        self._start_comparison(observed)

    def _start_comparison(self, observed: tuple[_Stamps, _Stamps]) -> None:
        """Start the comparison that is owed, unless one runs or the last must wait."""
        if self._comparison is not None:
            return
        if observed == self._compared_from and _monotonic() < self._compare_again_at:
            return
        worker = threading.Thread(target=self._compare_in_background,
                                  name="moxi-held-code", daemon=True)
        self._comparison = worker
        worker.start()

    def _observed(self) -> tuple[_Stamps, _Stamps]:
        records: _Stamps = {}
        for name, package in self._packages.items():
            try:
                records[name] = _stamp(package.record_path)
            except OSError:
                records[name] = None
        placed: _Stamps = {}
        for label, path in self._placed.items():
            try:
                placed[label] = _stamp(path)
            except OSError:
                placed[label] = None
        return records, placed

    def _changed_stamps(self, observed) -> bool:
        records, placed = observed
        return (any(records.get(name) != package.stamp
                    for name, package in self._packages.items())
                or any(placed.get(label) != self._placed_stamps.get(label)
                       for label in self._placed))

    def _missing(self, key: str, wall: float, monotonic: float) -> tuple[float, float]:
        return self._missing_at.setdefault(key, (wall, monotonic))

    def _rediscover(self, names: tuple[str, ...], wall: float,
                    monotonic: float) -> tuple[dict[str, _Package], set[str]]:
        found: dict[str, _Package] = {}
        missing: set[str] = set()
        for name in names:
            try:
                package = _package(_one_distribution(name))
            except importlib.metadata.PackageNotFoundError:
                package = None
            if package is None:
                missing.add(name)
                self._missing(name, wall, monotonic)
            else:
                found[name] = package
                self._missing_at.pop(name, None)
        return found, missing

    def _settles_in(self, packages: dict[str, _Package], missing: set[str], wall: float,
                    monotonic: float) -> float:
        """Seconds until these records count as fully written; zero or less once they do."""
        waits = [SETTLE_S - (wall - package.record_mtime) for package in packages.values()]
        waits += [SETTLE_S - (monotonic - self._missing(name, wall, monotonic)[1])
                  for name in missing]
        # A RECORD dated in the future is looked at again each minute.
        return min(max(waits, default=0.0), SETTLE_S)

    def _compare(self, packages: dict[str, _Package], wall: float) -> None:
        changed: set[str] = set()
        since: list[float] = []
        for name, old in self._packages.items():
            held = self._comparison_held.get(name, set())
            new = packages.get(name)
            if new is None:
                if held:
                    changed.add(old.label)
                    since.append(self._missing_at[name][0])
                continue
            if any(old.hashes.get(path) != new.hashes.get(path) for path in held):
                changed.add(old.label)
                since.append(new.record_mtime)

        new_placed_hashes: dict[str, str] = {}
        new_placed_stamps: _Stamps = {}
        for label, path in self._placed.items():
            try:
                digest = _file_hash(path)
                stamp = _stamp(path)
                file_mtime = os.stat(path).st_mtime
            except OSError:
                digest = ""
                stamp = None
                file_mtime = wall
            new_placed_hashes[label] = digest
            new_placed_stamps[label] = stamp
            if digest != self._placed_hashes.get(label):
                changed.add(label)
                since.append(file_mtime)

        if changed:
            self._old(changed, min(since) if since else None)
            return

        # A noted package that is gone is forgotten.  One whose files are loaded with no
        # RECORD keeps its age, so a later import of it doesn't start its minute again.
        self._missing_at = {key: value for key, value in self._missing_at.items()
                            if key not in self._packages}
        self._packages = packages
        self._placed_hashes = new_placed_hashes
        self._placed_stamps = new_placed_stamps
        self._pending = False
        self._compared_from = None
        self._comparison_held = {}
        self._capture_loads = False
        self._current()

    @staticmethod
    def _package_stamps(packages: dict[str, _Package]) -> dict[str, tuple[str, tuple[int, int, int, int]]]:
        return {name: (package.record_path, package.stamp)
                for name, package in packages.items()}

    def _compare_in_background(self) -> None:
        """Compare records away from the import and answer threads."""
        try:
            while True:
                with self._lock:
                    if self._state == _OLD or self._unrecoverable:
                        return
                    names = tuple(dict.fromkeys((*self._packages, *sorted(self._discover))))
                    wall = _wall_time()
                    monotonic = _monotonic()
                    before = self._observed()
                    # What a comparison that fails leaves behind; one that finds the
                    # update still being written sets its own time below.
                    self._compared_from = before
                    self._compare_again_at = monotonic + SETTLE_S
                packages, missing = self._rediscover(names, wall, monotonic)
                wait = self._settles_in(packages, missing, wall, monotonic)
                if wait > 0:
                    with self._lock:
                        self._compare_again_at = monotonic + wait
                        self._unknown("a Moxi update may still be being written")
                    return
                again, again_missing = self._rediscover(names, wall, monotonic)
                if (self._package_stamps(packages) != self._package_stamps(again)
                        or missing != again_missing):
                    continue
                with self._lock:
                    placed_after = self._observed()[1]
                    try:
                        records_stable = all(_stamp(package.record_path) == package.stamp
                                             for package in again.values())
                    except OSError:
                        records_stable = False
                    if not records_stable or before[1] != placed_after:
                        continue
                    # A name with no package by now has files loaded and no RECORD.
                    self._discover.difference_update(names)
                    self._compare(again, wall)
                return
        except Exception as exc:  # noqa: BLE001 -- observation must not break its caller
            self._failed("the installed Moxi records could not be compared", exc,
                         unrecoverable=False)
        finally:
            with self._lock:
                self._comparison = None


def look(held: Held) -> dict[str, Any]:
    """Return what is known now of whether ``held`` matches this install.

    Starts the comparison a moved stamp calls for, but never waits for it.  Never raises.
    """
    try:
        with held._lock:
            held._observe()
            return held._answer()
    except Exception as exc:  # noqa: BLE001 -- callers must keep running on this fault
        held._failed("the held-code check failed", exc)
        return held._answer()


__all__ = ["Held", "look"]
