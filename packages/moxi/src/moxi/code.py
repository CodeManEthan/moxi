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

_RUNS = re.compile(r"[-_.]+")
_CURRENT = "current"
_OLD = "old"
_UNKNOWN = "unknown"


def _wall_time() -> float:
    return time.time()


def _monotonic() -> float:
    return time.monotonic()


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
        found = _path(dist.locate_file(fields[0]))
        digest = fields[1] if len(fields) > 1 and fields[1] else ""
        if not digest and os.path.isfile(found):
            digest = _file_hash(found)
        hashes[found] = digest
    return record_path, hashes


def _all_distributions():
    return importlib.metadata.distributions()


def _one_distribution(name: str):
    return importlib.metadata.distribution(name)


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


def _module_files() -> list[str]:
    try:
        modules = tuple(sys.modules.values())
    except RuntimeError:
        modules = tuple(sys.modules.copy().values())
    found: list[str] = []
    for module in modules:
        if not isinstance(module, ModuleType):
            continue
        path = getattr(module, "__file__", None)
        if not isinstance(path, str):
            continue
        found.append(_path(path))
        if path.endswith((".pyc", ".pyo")):
            try:
                found.append(_path(importlib.util.source_from_cache(path)))
            except (NotImplementedError, ValueError):
                pass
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
        self._started = _wall_time()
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
        self._finder = _Finder(self)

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
            package = _package(dist)
            if package is not None and package.name not in self._packages:
                self._packages[package.name] = package
        for label, path in self._placed.items():
            try:
                self._placed_hashes[label] = _file_hash(path)
                self._placed_stamps[label] = _stamp(path)
            except OSError:
                self._placed_hashes[label] = ""
                self._placed_stamps[label] = None
        self._note_loaded()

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
            self._check()
            top = fullname.partition(".")[0]
            if top.startswith("moxi_"):
                self._ensure_package("moxi-" + top.removeprefix("moxi_"))

    def _ensure_package(self, name: str) -> None:
        name = _normalized(name)
        if name in self._packages:
            return
        try:
            package = _package(_one_distribution(name))
        except importlib.metadata.PackageNotFoundError:
            return
        except Exception as exc:  # noqa: BLE001 -- import remains fail-open
            self._failed(f"{name}'s installed record could not be read", exc,
                         unrecoverable=False)
            return
        if package is not None:
            self._packages[name] = package
            self._held.setdefault(name, set())

    def _observed(self) -> tuple[dict[str, tuple[int, int, int, int] | None],
                                 dict[str, tuple[int, int, int, int] | None]]:
        records: dict[str, tuple[int, int, int, int] | None] = {}
        for name, package in self._packages.items():
            try:
                records[name] = _stamp(package.record_path)
            except OSError:
                records[name] = None
        placed: dict[str, tuple[int, int, int, int] | None] = {}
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

    def _rediscover(self, wall: float, monotonic: float) -> tuple[dict[str, _Package],
                                                                  set[str]]:
        found: dict[str, _Package] = {}
        missing: set[str] = set()
        for name in self._packages:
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

    def _settled(self, packages: dict[str, _Package], missing: set[str], wall: float,
                 monotonic: float) -> bool:
        if packages and wall - max(p.record_mtime for p in packages.values()) < SETTLE_S:
            return False
        for name in missing:
            _, first = self._missing(name, wall, monotonic)
            if monotonic - first < SETTLE_S:
                return False
        return True

    def _compare(self, packages: dict[str, _Package], missing: set[str], wall: float) -> None:
        changed: set[str] = set()
        since: list[float] = []
        for name, old in self._packages.items():
            held = self._held.get(name, set())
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
        new_placed_stamps: dict[str, tuple[int, int, int, int] | None] = {}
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

        self._packages = packages
        self._placed_hashes = new_placed_hashes
        self._placed_stamps = new_placed_stamps
        self._missing_at = {key: value for key, value in self._missing_at.items()
                            if key in missing}
        self._pending = False
        self._current()

    def _check(self) -> None:
        if self._state == _OLD or self._unrecoverable:
            return
        observed = self._observed()
        if not self._pending and not self._changed_stamps(observed):
            return
        self._pending = True
        self._note_loaded()
        wall = _wall_time()
        monotonic = _monotonic()
        try:
            packages, missing = self._rediscover(wall, monotonic)
            if not self._settled(packages, missing, wall, monotonic):
                self._unknown("a Moxi update may still be being written")
                return
            before = ({name: package.stamp for name, package in packages.items()},
                      {label: (_stamp(path) if os.path.exists(path) else None)
                       for label, path in self._placed.items()})
            packages, missing = self._rediscover(wall, monotonic)
            after = ({name: package.stamp for name, package in packages.items()},
                     {label: (_stamp(path) if os.path.exists(path) else None)
                      for label, path in self._placed.items()})
            if before != after:
                self._unknown("a Moxi update changed while it was being read")
                return
            self._compare(packages, missing, wall)
        except Exception as exc:  # noqa: BLE001 -- observation must not break its caller
            self._failed("the installed Moxi records could not be compared", exc,
                         unrecoverable=False)


def look(held: Held) -> dict[str, Any]:
    """Return whether ``held`` still matches this install; never raise."""
    try:
        with held._lock:
            held._check()
            return held._answer()
    except Exception as exc:  # noqa: BLE001 -- callers must keep running on this fault
        held._failed("the held-code check failed", exc)
        return held._answer()


__all__ = ["Held", "look"]
