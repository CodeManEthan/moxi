"""Copies page jobs kept, shown until dismissed or gone from disk.

The record belongs to loadout's state. A completed page job adds every copy in its
outcome. `read` leaves out a record whose copy no longer exists, without changing the
record. `dismiss` forgets one copy and never touches either path.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping

FIELDS = ("target", "copy", "how", "id", "back")


def _records(data: bytes | None) -> list[dict]:
    try:
        value = json.loads(data) if data is not None else []
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    out = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        if not all(isinstance(entry.get(key), str) for key in FIELDS if key != "id"):
            continue
        if entry.get("id") is not None and not isinstance(entry.get("id"), str):
            continue
        out.append({key: entry.get(key) for key in FIELDS})
    return out


def read() -> list[dict]:
    """The kept copies whose copy still exists, in the order they were added."""
    from moxi_loadout import stores

    try:
        held = _records(stores.kept_path().read_bytes())
    except OSError:
        return []
    return [entry for entry in held if os.path.lexists(entry["copy"])]


def add(entries: Iterable[Mapping]) -> None:
    """Add valid kept `entries`, one record per copy; a repeated copy replaces its row."""
    from moxi.files import update

    from moxi_loadout import stores

    given = _records(json.dumps(list(entries), default=str).encode())
    if not given:
        return
    unique = {entry["copy"]: entry for entry in given}
    given = list(unique.values())

    def changed(data: bytes | None) -> bytes:
        current = _records(data)
        copies = {entry["copy"] for entry in given}
        current = [entry for entry in current if entry["copy"] not in copies]
        return (json.dumps([*current, *given], separators=(",", ":")) + "\n").encode()

    update(stores.kept_path(), changed)


def dismiss(copy: str) -> bool:
    """Forget the record for `copy`, never the copy itself; say whether one was there."""
    from moxi.files import update

    from moxi_loadout import stores

    found = False

    def changed(data: bytes | None) -> bytes:
        nonlocal found
        current = _records(data)
        found = any(entry["copy"] == copy for entry in current)
        kept = [entry for entry in current if entry["copy"] != copy]
        return (json.dumps(kept, separators=(",", ":")) + "\n").encode()

    update(stores.kept_path(), changed)
    return found


__all__ = ["FIELDS", "read", "add", "dismiss"]
