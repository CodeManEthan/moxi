"""The shell's pins: the things a person pinned from any page, kept in one file.

The file is `pins/pins.json` in the shell's state directory, `{"version": 1, "pins":
[{"kind", "key", "label", "at"}, ...]}` in the order they were pinned or moved. A pin is
told by its `kind` and `key` together. `kind` is lower-case words joined by hyphens, at
most `KIND_MAX` characters; `key` and `label` are nonblank lines of UTF-8 text, at most
`KEY_MAX` and `LABEL_MAX` characters respectively; `at` is when it was pinned, UTC,
`YYYY-MM-DDTHH:MM:SSZ`. Any kind word is kept, whether or not a module announces it.

Reading: a missing file is an empty list. A file that is not JSON, not this form, or of
another `version` is unreadable. One bad entry among good ones, or a second entry with the
kind and key of an earlier one, is left out alone.

Every change goes through `moxi.files.update`, which locks the file (its lock file,
`pins.json.lock`, lies beside it), reads it, and replaces it in one step. When the bytes
it reads are unreadable, the change first writes them as they are beside the file, as
`pins.unreadable.json` (`pins.unreadable-2.json` and on when that name holds other bytes;
a copy of the same bytes is used again), while the lock is held, and then starts from an
empty list. When that copy can't be written the change fails and the file stays as it
was. A change that changes nothing writes nothing. An `OSError` on reading or writing is
no unreadable file: nothing is overwritten and the change is refused (the `OSError` goes
on to the caller).

The shell holds one `Pins`. It reads the file once when it is built, and again at each
`read()` and each change; a change made to the file by hand shows at the next of those,
not by itself. `value()` is what the route `/m/ui/api/pins` and the topic `ui.pins` carry:
`{pins, state, aside}`, `state` being

- `ok`;
- `unreadable`: the file on disk is unreadable, and no change was made since;
- `aside`: an unreadable file was set aside since this shell started, and `aside` is the
  copy's file name (never a path); `aside` is null in every other state;
- `unavailable`: the last read or change failed with an `OSError`.

`on_changed(value)` is called after each read and each change, failed ones included.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from moxi import files

__all__ = [
    "KEY_MAX",
    "KIND_MAX",
    "LABEL_MAX",
    "PINS_DIR",
    "PINS_FILE",
    "VERSION",
    "Pins",
    "change_file",
    "is_key",
    "is_kind",
    "is_label",
    "read_file",
]

#: The pins' folder in the shell's state directory, and the file in it.
PINS_DIR = "pins"
PINS_FILE = "pins.json"
#: The form of the file this shell reads and writes.
VERSION = 1
#: The most characters of a pin's kind, key and label.
KIND_MAX = 32
KEY_MAX = 300
LABEL_MAX = 200
#: The name an unreadable file is set aside under, before its number and `.json`.
_ASIDE = "pins.unreadable"
_AT = "%Y-%m-%dT%H:%M:%SZ"
_KIND = re.compile(r"\A[a-z0-9]+(-[a-z0-9]+)*\Z")
_FIELDS = ("kind", "key", "label", "at")
_log = logging.getLogger("moxi.ui.pins")

Pin = dict[str, str]


def is_kind(value: object) -> bool:
    """Whether `value` is a pin's kind: lower-case words joined by hyphens, at most
    `KIND_MAX` characters."""
    return isinstance(value, str) and len(value) <= KIND_MAX and bool(_KIND.match(value))


def _one_line(value: object, cap: int) -> bool:
    if (not isinstance(value, str) or len(value) > cap or not value.strip()
            or len(value.splitlines()) != 1):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def is_key(value: object) -> bool:
    """Whether `value` is a pin's key: one nonblank UTF-8 line, at most `KEY_MAX`."""
    return _one_line(value, KEY_MAX)


def is_label(value: object) -> bool:
    """Whether `value` is a pin's label: one nonblank UTF-8 line, at most `LABEL_MAX`."""
    return _one_line(value, LABEL_MAX)


def _is_at(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        datetime.strptime(value, _AT)
    except ValueError:
        return False
    return True


def _entry(item: object) -> Pin | None:
    """`item` as a pin, its four fields in their order, or None when it is not one."""
    if not isinstance(item, dict):
        return None
    if not (is_kind(item.get("kind")) and is_key(item.get("key"))
            and is_label(item.get("label")) and _is_at(item.get("at"))):
        return None
    return {name: item[name] for name in _FIELDS}


def parse(data: bytes) -> list[Pin] | None:
    """The pins `data` holds, or None when it is unreadable (see the module docstring)."""
    try:
        doc = json.loads(data)
    except ValueError:
        return None
    if not isinstance(doc, dict) or type(doc.get("version")) is not int:
        return None
    listed = doc.get("pins")
    if doc["version"] != VERSION or not isinstance(listed, list):
        return None
    pins: list[Pin] = []
    seen: set[tuple[str, str]] = set()
    for item in listed:
        pin = _entry(item)
        if pin is None or (pin["kind"], pin["key"]) in seen:
            continue
        seen.add((pin["kind"], pin["key"]))
        pins.append(pin)
    return pins


def _dump(pins: list[Pin]) -> bytes:
    doc = {"version": VERSION, "pins": [{name: pin[name] for name in _FIELDS} for pin in pins]}
    return (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def read_file(path: str | os.PathLike) -> list[Pin] | None:
    """The pins in the file at `path`: empty when it is missing, None when it is
    unreadable. Raises `OSError` when it can't be read."""
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        return []
    return parse(data)


def _set_aside(path: Path, data: bytes) -> str:
    """Write `data` beside `path` as the first free `pins.unreadable[-n].json`, or find a
    copy of the same bytes there; give the copy's name. Raises `OSError`."""
    number = 1
    while True:
        name = f"{_ASIDE}.json" if number == 1 else f"{_ASIDE}-{number}.json"
        copy = path.with_name(name)
        try:
            held = copy.read_bytes()
        except FileNotFoundError:
            files.atomic_write(copy, data)
            return name
        if held == data:
            return name
        number += 1


class _Unchanged(Exception):
    """Raised inside `files.update` by a change that changes nothing, so nothing is
    written."""


def change_file(path: str | os.PathLike,
                edit: Callable[[list[Pin]], list[Pin]]) -> tuple[list[Pin], str | None]:
    """Change the pins file at `path` by `edit`, which gets the pins it holds and gives
    the new list, through `files.update`. Gives the list the file holds after, and the name
    of the copy an unreadable file was set aside as (None when it was readable or
    missing). A list equal to the one read writes nothing. Raises `OSError` when the file,
    its lock or the copy can't be read or written; nothing is written then."""
    path = Path(path)
    seen: dict[str, Any] = {}

    def change(old: bytes | None) -> bytes:
        pins = [] if old is None else parse(old)
        aside = None
        if pins is None:
            assert old is not None
            aside = _set_aside(path, old)
            pins = []
        new = edit([dict(pin) for pin in pins])
        seen["pins"], seen["aside"] = new, aside
        if aside is None and new == pins:
            raise _Unchanged
        return _dump(new)

    try:
        files.update(path, change)
    except _Unchanged:
        pass
    return seen["pins"], seen["aside"]


def _at_of(pins: list[Pin], kind: str, key: str) -> int | None:
    for position, pin in enumerate(pins):
        if pin["kind"] == kind and pin["key"] == key:
            return position
    return None


def _added(kind: str, key: str, label: str, at: str) -> Callable[[list[Pin]], list[Pin]]:
    def edit(pins: list[Pin]) -> list[Pin]:
        position = _at_of(pins, kind, key)
        if position is None:
            return [*pins, {"kind": kind, "key": key, "label": label, "at": at}]
        pins[position] = {**pins[position], "label": label}
        return pins
    return edit


def _removed(kind: str, key: str) -> Callable[[list[Pin]], list[Pin]]:
    def edit(pins: list[Pin]) -> list[Pin]:
        return [pin for pin in pins if (pin["kind"], pin["key"]) != (kind, key)]
    return edit


def _moved(kind: str, key: str, before: tuple[str, str] | None) -> Callable[[list[Pin]], list[Pin]]:
    def edit(pins: list[Pin]) -> list[Pin]:
        position = _at_of(pins, kind, key)
        if position is None or before == (kind, key):
            return pins
        if before is not None and _at_of(pins, *before) is None:
            return pins
        pin = pins.pop(position)
        if before is None:
            return [*pins, pin]
        target = _at_of(pins, *before)
        assert target is not None
        return [*pins[:target], pin, *pins[target:]]
    return edit


def _checked(kind: object, key: object) -> None:
    if not is_kind(kind):
        raise ValueError("a pin's kind is lower-case words joined by hyphens")
    if not is_key(key):
        raise ValueError("a pin's key is one line, not blank")


class Pins:
    """The shell's pins. See the module docstring.

    `path` is the pins file. `on_changed` hears the value after each read and change.
    `clock` gives the time in seconds since the epoch, for a new pin's `at`. The file work
    runs on a worker thread; one lock holds each read and change from its file work to
    `on_changed`, so the last value told is never older than the file.
    """

    def __init__(self, path: str | os.PathLike, *,
                 on_changed: Callable[[dict[str, Any]], Any] | None = None,
                 clock: Callable[[], float] = time.time):
        self.path = Path(path)
        self.on_changed = on_changed
        self.clock = clock
        self._lock = asyncio.Lock()
        self._pins: list[Pin] = []
        self._state = "ok"
        self._aside: str | None = None
        try:
            self._took(read_file(self.path))
        except OSError:
            _log.exception("the pins file can't be read")
            self._state = "unavailable"

    def value(self) -> dict[str, Any]:
        """`{pins, state, aside}`, as the module docstring says."""
        return {"pins": [dict(pin) for pin in self._pins], "state": self._state,
                "aside": self._aside if self._state == "aside" else None}

    def _took(self, pins: list[Pin] | None) -> None:
        if pins is None:
            self._pins, self._state = [], "unreadable"
        else:
            self._pins, self._state = pins, "aside" if self._aside else "ok"

    async def read(self) -> dict[str, Any]:
        """Read the file again and give the value; an `OSError` gives `unavailable`."""
        from moxi import aio

        async with self._lock:
            try:
                self._took(await aio.offload(read_file, self.path))
            except OSError:
                _log.exception("the pins file can't be read")
                self._state = "unavailable"
            self._tell()
            return self.value()

    async def add(self, kind: str, key: str, label: str) -> dict[str, Any]:
        """Pin `kind` and `key` at the end of the list; a pin already there keeps its
        place and `at` and takes `label`. Raises `OSError`, and `ValueError` for a bad
        kind, key or label."""
        _checked(kind, key)
        if not is_label(label):
            raise ValueError("a pin's label is one line, not blank")
        at = datetime.fromtimestamp(self.clock(), UTC).strftime(_AT)
        return await self._change(_added(kind, key, label, at))

    async def remove(self, kind: str, key: str) -> dict[str, Any]:
        """Take the pin of `kind` and `key` away; one that isn't there changes nothing.
        Raises `OSError`, and `ValueError` for a bad kind or key."""
        _checked(kind, key)
        return await self._change(_removed(kind, key))

    async def move(self, kind: str, key: str,
                   before: tuple[str, str] | None = None) -> dict[str, Any]:
        """Put the pin of `kind` and `key` before the pin `before` names, `(kind, key)`, or
        at the end for None. When either is not there, nothing changes; the caller reads
        the answer's list. Raises `OSError`, and `ValueError` for a bad kind or key."""
        _checked(kind, key)
        if before is not None:
            _checked(*before)
        return await self._change(_moved(kind, key, before))

    async def _change(self, edit: Callable[[list[Pin]], list[Pin]]) -> dict[str, Any]:
        from moxi import aio

        async with self._lock:
            try:
                pins, aside = await aio.offload(change_file, self.path, edit)
            except OSError:
                self._state = "unavailable"
                self._tell()
                raise
            if aside is not None:
                self._aside = aside
            self._took(pins)
            self._tell()
            return self.value()

    def _tell(self) -> None:
        if self.on_changed is None:
            return
        try:
            self.on_changed(self.value())
        except Exception:  # noqa: BLE001 - a failed publish leaves the pins as they are
            _log.exception("publishing the pins failed")
