"""The in-memory chat projection for one ACP host."""

from __future__ import annotations

import copy
import threading
import time
from typing import Any, Callable


class Chat:
    """Latest chat items plus a cursor-ordered change log."""

    def __init__(self, changed: Callable[[list[dict[str, Any]], int], None]):
        self._changed = changed
        self._lock = threading.RLock()
        self._items: dict[str, dict[str, Any]] = {}
        self._changes: list[dict[str, Any]] = []
        self._cursor = 0
        self._next = 0

    @property
    def empty(self) -> bool:
        with self._lock:
            return not self._items

    def read(self, since: int = 0) -> dict[str, Any]:
        with self._lock:
            return {
                "items": [copy.deepcopy(item) for item in self._changes
                          if item["cursor"] > since],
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
        self._changed([changed], cursor)
        return item_id

    def change(self, item_id: str, **fields: Any) -> bool:
        with self._lock:
            item = self._items.get(item_id)
            if item is None:
                return False
            item.update(fields)
            changed, cursor = self._record(item)
        self._changed([changed], cursor)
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
        self._changed([changed], cursor)
        return str(item["id"])

    def _record(self, item: dict[str, Any]) -> tuple[dict[str, Any], int]:
        """Under the lock, keep one change without calling into the endpoint."""
        self._cursor += 1
        changed = copy.deepcopy(item)
        changed["cursor"] = self._cursor
        self._changes.append(changed)
        return copy.deepcopy(changed), self._cursor


__all__ = ["Chat"]
