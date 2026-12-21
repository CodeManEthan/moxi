"""The recall folder in memory's state directory: the chat recall's state and locks, and
the log earlier recalls wrote, which memory now only reads.

Everything lives under `subconscious/` in memory's state directory, the name earlier
versions gave the folder:

- `log/<session>.jsonl`, one JSON object per line, oldest first: the log a recall of an
  earlier memory wrote, one line per recall. Nothing writes it now. Memory's index reads
  it so the transcripts of those recalls' forks and agents stay out of search
  (`fork_ids`, `headless_sessions`).
- `locks/<key>.lock`, a key's lock (`session_lock`). A chat recall's state is written
  under its conversation's key (`moxi_memory.recall_chat`).
- `chat/`, the chat recall's folder (`moxi_memory.recall_chat`).

Standard library at import; the core is imported at the first lock.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

#: The name of the recall folder under memory's state directory.
DIR_NAME = "subconscious"
#: The names of the log's directory in it, and the locks'.
LOG = "log"
LOCKS = "locks"

#: A key the folder may name a file after.
_SAFE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}")

_thread_locks: dict[str, threading.Lock] = {}
_thread_locks_guard = threading.Lock()


def is_safe(key: object) -> bool:
    """Whether `key` is a session id or key the folder can name a file after."""
    return isinstance(key, str) and bool(_SAFE.fullmatch(key))


def _checked(key: str) -> str:
    if not is_safe(key):
        raise ValueError(f"{key!r} is not a key memory keeps a file for")
    return key


def recall_dir(env: Mapping[str, str] | None = None) -> Path:
    """The recall folder in memory's state directory."""
    from .settings import state_dir

    return state_dir(env) / DIR_NAME


def log_path(session_id: str, env: Mapping[str, str] | None = None) -> Path:
    """The earlier recalls' log file of a session."""
    return recall_dir(env) / LOG / f"{_checked(session_id)}.jsonl"


@contextmanager
def session_lock(key: str, *, timeout_s: float | None = None) -> Iterator[None]:
    """Hold `key`'s lock for the block. Threads of this process queue for it first, so
    two threads of one process take turns. `timeout_s` bounds the whole wait, for this
    process's threads and for another process together (`moxi.files.LockTimeout`)."""
    from moxi import files

    path = recall_dir() / LOCKS / f"{_checked(key)}.lock"
    files.private_dir(path.parent)
    with _thread_locks_guard:
        gate = _thread_locks.setdefault(str(path), threading.Lock())
    deadline = None if timeout_s is None else time.monotonic() + max(timeout_s, 0.0)
    if deadline is None:
        gate.acquire()
    else:
        # a timed acquire can return a little before its timeout on Windows
        while not gate.acquire(timeout=max(0.0, deadline - time.monotonic())):
            if time.monotonic() >= deadline:
                raise files.LockTimeout(path, os.getpid())  # another thread of this process
    try:
        left = None if deadline is None else max(deadline - time.monotonic(), 0.0)
        with files.lock(path, timeout_s=left):
            yield
    finally:
        gate.release()


def read_lines(session_id: str) -> list[dict]:
    """A session's lines of the earlier recalls' log, oldest first. A line that does not
    read as a JSON object is skipped."""
    try:
        text = log_path(session_id).read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return []
    out = []
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict):
            out.append(line)
    return out


def logged_sessions() -> list[str]:
    """Every session the earlier recalls' log has a file for."""
    try:
        names = sorted(p.stem for p in (recall_dir() / LOG).glob("*.jsonl"))
    except OSError:
        return []
    return [n for n in names if is_safe(n)]


def all_lines() -> list[dict]:
    """Every line of the earlier recalls' log."""
    return [line for s in logged_sessions() for line in read_lines(s)]


def fork_ids() -> frozenset[tuple[str, str]]:
    """The `(harness, fork id)` of every recall fork the log names: the agent ids of
    the subagent forks, whose transcripts memory's index leaves out."""
    return frozenset((str(line.get("harness") or ""), str(line["fork"]))
                     for line in all_lines() if line.get("fork"))


def headless_sessions() -> frozenset[tuple[str, str]]:
    """The `(harness, headless_session)` of every chat recall the log names: the main
    sessions of those recalls' agents, whose transcripts memory's index leaves out (a
    chat recall now is a launcher child, left out of search by its launch kind)."""
    return frozenset((str(line.get("harness") or ""), str(line["headless_session"]))
                     for line in all_lines() if line.get("headless_session"))


__all__ = ["DIR_NAME", "LOG", "LOCKS", "is_safe", "recall_dir", "log_path",
           "session_lock", "read_lines", "logged_sessions", "all_lines", "fork_ids",
           "headless_sessions"]
