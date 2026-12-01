"""The PATH taken from the terminal record for units.

The take rule keeps, in order and once each, entries that are absolute existing
directories, are not a virtual environment's scripts directory, and contain no character
the unit formats cannot carry. It leaves out relative, unwritable, missing and virtual
environment entries. A taken PATH is at most `PATH_BOUND_BYTES` UTF-8 bytes.

There is no PATH to write when the terminal record is absent, unreadable or newer; when it
holds no PATH or an empty PATH; when no entry can be taken; or when the joined value is over
the bound. `recorded_path` reads the record and applies this rule.
"""

from __future__ import annotations

import os
import posixpath
import re

from .. import paths
from ._types import TakenPath, UnitChange

#: The most UTF-8 bytes of a taken PATH; a longer one is not written.
PATH_BOUND_BYTES = 65_536

#: The words for entries the take rule leaves out.
LEFT_OUT = ("relative", "unwritable", "missing", "a venv's")

#: A written unit's file is absent.
NOT_INSTALLED = "not installed"
#: No supervisor on this system can have a written unit.
NO_SUPERVISOR = "no supervisor on this system"

_UNTAKEABLE = re.compile("[\x00-\x1f\x7f\ufffe\uffff\ud800-\udfff]")


def _is_dir(entry: str) -> bool:
    return os.path.isdir(entry)


def _is_venv_scripts(entry: str) -> bool:
    scripts = os.path.normpath(entry)
    return os.path.isfile(os.path.join(os.path.dirname(scripts), "pyvenv.cfg"))


def take(value: str) -> TakenPath:
    """Take the entries of `value` that units can safely and durably use."""
    kept: list[str] = []
    left_out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for entry in value.split(":"):
        if entry in seen:
            continue
        seen.add(entry)
        word: str | None = None
        if not entry or not posixpath.isabs(entry):
            word = "relative"
        elif _UNTAKEABLE.search(entry):
            word = "unwritable"
        elif not _is_dir(entry):
            word = "missing"
        elif _is_venv_scripts(entry):
            word = "a venv's"
        if word is None:
            kept.append(entry)
        else:
            left_out.append((entry, word))

    omitted = tuple(left_out)
    if not kept:
        return TakenPath(None, omitted,
                         "no folder on the terminal record's PATH can be taken", "path")
    joined = ":".join(kept)
    size = len(joined.encode("utf-8"))
    if size > PATH_BOUND_BYTES:
        problem = (f"the PATH taken from the terminal record is {size} bytes, over the "
                   f"{PATH_BOUND_BYTES}-byte bound")
        return TakenPath(None, omitted, problem, "path")
    return TakenPath(joined, omitted)


def recorded_path() -> TakenPath:
    """The PATH units are written with, taken from the terminal record."""
    from .. import terminal

    try:
        record = terminal.read()
    except paths.NoAnchor as exc:
        return TakenPath(None, (), f"there is no terminal record: {exc.cause}", "record")
    if isinstance(record, terminal.NoRecord):
        return TakenPath(None, (), "there is no terminal record", "record")
    if isinstance(record, terminal.Unreadable):
        problem = f"the terminal record at {record.path} can't be read ({record.error})"
        return TakenPath(None, (), problem, "unreadable")
    if isinstance(record, terminal.NewerFormat):
        problem = (f"the terminal record at {record.path} was written by a newer moxi "
                   f"({record.moxi or 'unknown'})")
        return TakenPath(None, (), problem, "record")
    if "PATH" not in record.env:
        return TakenPath(None, (), "the terminal record holds no PATH", "path")
    if not record.env["PATH"]:
        return TakenPath(None, (), "the terminal record's PATH is empty", "path")
    return take(record.env["PATH"])


def path_change(change: UnitChange) -> tuple[str | None, str | None] | None:
    """The old and new PATH when that is all `change` changes, else None."""
    from . import _backend

    if not change.paths or len(change.paths) != len(change.texts):
        return None
    impl = _backend.implementation()
    if impl is None:
        return None
    old_path = new_path = None
    differs = False
    for path, new in zip(change.paths, change.texts):
        try:
            old = path.read_bytes().decode(impl.encoding, errors="replace")
            old_value, old_rest = impl.split_path(old)
            new_value, new_rest = impl.split_path(new)
        except (OSError, ValueError):
            return None
        if old_rest != new_rest:
            return None
        if old_value != new_value:
            differs = True
        if old_path is None and old_value is not None:
            old_path = old_value
        if new_path is None and new_value is not None:
            new_path = new_value
    return (old_path, new_path) if differs else None


__all__ = ["PATH_BOUND_BYTES", "LEFT_OUT", "NOT_INSTALLED", "NO_SUPERVISOR",
           "path_change", "recorded_path", "take"]
