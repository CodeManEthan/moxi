"""The in-memory chat projection for one ACP host."""

from __future__ import annotations

import copy
import threading
import time
from typing import Any, Callable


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
        self._changed: dict[str, int] = {}
        self._cursor = 0
        self._next = 0

    @property
    def empty(self) -> bool:
        with self._lock:
            return not self._items

    def read(self, since: int = 0) -> dict[str, Any]:
        """The items that changed after cursor ``since``, each at its latest state, in
        cursor order, and the newest cursor."""
        with self._lock:
            newer: list[tuple[str, int]] = []
            for item_id, cursor in reversed(self._changed.items()):
                if cursor <= since:
                    break
                newer.append((item_id, cursor))
            return {
                "items": [{**copy.deepcopy(self._items[item_id]), "cursor": cursor}
                          for item_id, cursor in reversed(newer)],
                "cursor": self._cursor,
            }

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
        # Out and in again, so the order of `_changed` stays the order of its cursors.
        self._changed.pop(item_id, None)
        self._changed[item_id] = self._cursor
        return {**copy.deepcopy(item), "cursor": self._cursor}, self._cursor


__all__ = ["Chat"]
