"""Where the queue keeps its state, and the stamp a tick that took its lock writes, read
apart from the tick: it imports only the launch log's path, so the watch reads the stamp
when the tick's own module won't import.

    state_dir(env)     the folder beside the launch log the queue's files live in
    stamp_path(env)    `queue-tick.json` there
    read_stamp(env)    the newest stamp, or None
    lock_holder(env)   the pid written in the queue's lock file, or None
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import store

#: The stamp a tick that took the lock writes as it leaves, beside the launch log.
STAMP_NAME = "queue-tick.json"
#: The queue's lock file, beside the launch log: a tick (or a waiter settling its run)
#: holds it, and `moxi.files.lock` writes the holder's pid at its start.
LOCK_NAME = "queue.lock"


def state_dir(env: Mapping[str, str] | None = None) -> Path:
    """The folder that holds the launch log, and the queue's files beside it."""
    return store.path(env).parent


def stamp_path(env: Mapping[str, str] | None = None) -> Path:
    """`queue-tick.json` beside the launch log."""
    return state_dir(env) / STAMP_NAME


def read_stamp(env: Mapping[str, str] | None = None) -> dict[str, Any] | None:
    """The newest tick stamp, or None when there is none or it doesn't read as one."""
    try:
        value = json.loads(stamp_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(value, dict) or not isinstance(value.get("at"), str):
        return None
    return value


def lock_holder(env: Mapping[str, str] | None = None) -> int | None:
    """The pid written at the start of the queue's lock file, without taking the lock:
    the holder's while one holds it, nothing once a holder released it, and a pid that
    is gone when its holder died holding it (the system freed the lock with it). On
    Windows the lock is on one byte far past the pid, so the pid reads while held."""
    try:
        with open(state_dir(env) / LOCK_NAME, "rb") as fh:
            first = fh.readline(32).strip()
    except OSError:
        return None
    return int(first) if first.isdigit() and int(first) > 0 else None


__all__ = ["LOCK_NAME", "STAMP_NAME", "lock_holder", "read_stamp", "stamp_path",
           "state_dir"]
