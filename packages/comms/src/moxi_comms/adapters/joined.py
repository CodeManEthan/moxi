"""A `claude` session nobody launched joins comms: its key and its locks.

A joined session's claim is keyed `joined-<pid>-<start>` (`claimfile.joined_key`), the
pid and start time of its `claude`, so one `claude` has one key and a second join meets
the first. Two locks keep one adapter to one join:

    the adapter's lock    `respawn-<key>.lock` (`respawn.lock_path`), held by the joined
                          adapter for its whole life, taken before it touches the claim
                          file, the claim socket or its session folder
    the handler's lock    `joined-<key>.lock` (`handler_lock_path`), held by the handler
                          from before it looks for a claim until it has answered

The core's file lock (`moxi.files.lock`) raises when another thread of the same process
holds the file, so threads of one process queue for a lock file first (`key_lock`).
"""

from __future__ import annotations

import contextlib
import os
import threading
from pathlib import Path

#: The handler's lock: this, then the claim key, then `.lock`.
HANDLER_LOCK_PREFIX = "joined-"

_queues_lock = threading.Lock()
#: One thread lock per lock file this process takes through `key_lock`.
_queues: dict[str, threading.Lock] = {}


def handler_lock_path(key: str, env=None) -> Path:
    """The lock the handler of a join or a leave of the session keyed `key` holds."""
    from ..claimfile import claim_dir

    return claim_dir(env) / f"{HANDLER_LOCK_PREFIX}{key}.lock"


@contextlib.contextmanager
def key_lock(path, *, timeout_s: float | None = None):
    """Hold the lock file `path` (`moxi.files.lock`), after this process's other threads
    that take it here: they queue on a thread lock of their own first. Raises
    `moxi.files.LockTimeout` when `timeout_s` runs out, the queue's wait counted in it."""
    import time

    from moxi import files

    key = str(Path(path).absolute())
    with _queues_lock:
        queue = _queues.setdefault(key, threading.Lock())
    started = time.monotonic()
    if not queue.acquire(timeout=-1 if timeout_s is None else max(0.0, timeout_s)):
        raise files.LockTimeout(Path(path), os.getpid())
    try:
        left = None if timeout_s is None else max(0.0, timeout_s - (time.monotonic()
                                                                    - started))
        with files.lock(path, timeout_s=left):
            yield
    finally:
        queue.release()


__all__ = ["HANDLER_LOCK_PREFIX", "handler_lock_path", "key_lock"]
