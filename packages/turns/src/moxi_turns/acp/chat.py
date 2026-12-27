"""The in-memory chat projection for one ACP host."""

from __future__ import annotations

import copy
import json
import threading
import time
from typing import Any, Callable

#: The most bytes of items one `chat` answer carries. `moxi.ipc` reads a line of at most
#: 4 MiB (its `MAX_LINE`); the rest is room for the answer's other fields and its JSON-RPC
#: envelope.
READ_BYTES = (4 << 20) - (64 << 10)

#: The statuses of a tool call that has run or is running.
RAN_STATUSES = frozenset({"completed", "failed", "in_progress"})

#: The fields a cut item always keeps.
_KEPT = frozenset({"at", "cursor", "cut", "id", "kind"})


class Chat:
    """The latest state of each chat item, with the cursor of its last change.

    Only each item's newest state is kept, so memory grows with the chat's text and not
    with the number of changes that made it.
    """

    def __init__(self, publish: Callable[[list[dict[str, Any]], int], None]):
        self._publish = publish
        self._lock = threading.RLock()
        # Every item, in the order it was made: `append` grows the newest one.
        self._items: dict[str, dict[str, Any]] = {}
        # Each item's id and the cursor of its last change, in cursor order.
        self._latest: dict[str, int] = {}
        self._cursor = 0
        self._next = 0

    @property
    def empty(self) -> bool:
        with self._lock:
            return not self._items

    def read(self, since: int = 0, *, most_bytes: int | None = None) -> dict[str, Any]:
        """The items that changed after cursor ``since``, each at its latest state, in
        cursor order, with the newest cursor and ``more`` false.

        With ``most_bytes``, the items carried are those that fit in that many bytes as
        the wire encodes them. When some are left, ``cursor`` is the cursor of the last
        one carried and ``more`` is true: a read from that cursor goes on. A first item
        that alone is over the bound is carried cut (`_cut`), so every read moves on.
        """
        with self._lock:
            newer: list[tuple[str, int]] = []
            for item_id, cursor in reversed(self._latest.items()):
                if cursor <= since:
                    break
                newer.append((item_id, cursor))
            items: list[dict[str, Any]] = []
            used = 0
            for item_id, cursor in reversed(newer):
                item = {**copy.deepcopy(self._items[item_id]), "cursor": cursor}
                if most_bytes is None:
                    items.append(item)
                    continue
                size = _size(item) + 1  # and the comma before the next one
                if used + size > most_bytes:
                    if items:
                        return {"items": items, "cursor": items[-1]["cursor"],
                                "more": True}
                    item = _cut(item, most_bytes)
                    size = _size(item) + 1
                items.append(item)
                used += size
            return {"items": items, "cursor": self._cursor, "more": False}

    def add(self, kind: str, *, item_id: str | None = None, **fields: Any) -> str:
        with self._lock:
            if item_id is None:
                self._next += 1
                item_id = f"chat-{self._next}"
            item = {"id": item_id, "kind": kind, "at": time.time(), **fields}
            self._items[item_id] = item
            changed, cursor = self._record(item)
        self._publish([changed], cursor)
        return item_id

    def change(self, item_id: str, **fields: Any) -> bool:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return False
            item.update(fields)
            changed, cursor = self._record(item)
        self._publish([changed], cursor)
        return True

    def value(self, item_id: str, name: str) -> Any:
        """Field ``name`` of an item as it stands, or None."""
        with self._lock:
            return copy.deepcopy(self._items.get(item_id, {}).get(name))

    def append(self, kind: str, text: str, *, group: str, **fields: Any) -> str:
        """Append a text chunk to the newest item in ``group``, or make that item."""
        with self._lock:
            item = next(reversed(self._items.values()), None)
            if item is not None and item.get("group") != group:
                item = None
            if item is None:
                self._next += 1
                item_id = f"chat-{self._next}"
                item = {"id": item_id, "kind": kind, "at": time.time(), "text": text,
                        "group": group, **fields}
                self._items[item_id] = item
            else:
                item["text"] = str(item.get("text") or "") + text
                item.update(fields)
            changed, cursor = self._record(item)
        self._publish([changed], cursor)
        return str(item["id"])

    def _record(self, item: dict[str, Any]) -> tuple[dict[str, Any], int]:
        """Under the lock, give ``item`` the next cursor without calling into the endpoint,
        and return the change to publish."""
        self._cursor += 1
        item_id = str(item["id"])
        # Out and in again, so the order of `_latest` stays the order of its cursors.
        self._latest.pop(item_id, None)
        self._latest[item_id] = self._cursor
        return {**copy.deepcopy(item), "cursor": self._cursor}, self._cursor


def has_run(status: object) -> bool:
    """Whether a tool call at ``status`` has run or is running, so that its content can be
    output. A call with no status yet is pending."""
    return isinstance(status, str) and status in RAN_STATUSES


def _size(value: Any) -> int:
    """The bytes ``value`` takes on the wire, which writes JSON as `moxi.ipc` does."""
    return len(json.dumps(value, separators=(",", ":"), allow_nan=False).encode())


def _cut(item: dict[str, Any], most_bytes: int) -> dict[str, Any]:
    """``item`` marked ``cut``, made to fit ``most_bytes``: its largest fields first, a
    text shortened from its end, any other field left out."""
    out = {**item, "cut": True}
    rest = sorted((key for key in out if key not in _KEPT), key=lambda key: -_size(out[key]))
    for key in rest:
        over = _size(out) + 1 - most_bytes
        if over <= 0:
            break
        value = out[key]
        if isinstance(value, str) and _size(value) - 2 > over:
            out[key] = _shorten(value, _size(value) - over)
        else:
            del out[key]
    return out


def _shorten(text: str, most_bytes: int) -> str:
    """The longest start of ``text`` whose JSON string takes at most ``most_bytes``."""
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if _size(text[:middle]) <= most_bytes:
            low = middle
        else:
            high = middle - 1
    return text[:low]


__all__ = ["Chat", "RAN_STATUSES", "READ_BYTES", "has_run"]
