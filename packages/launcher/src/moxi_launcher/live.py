"""The launches that are alive now, read from the launch log.

**A live launch** is one not `failed` whose process runs now: `moxi.proc.alive` on the pid
and start time its row recorded, or, with no pid, on the endpoint that claimed it. That
costs one store read and one look at a process per row, and asks turns nothing.
`end_words` says how a launch's recorded process ended when it no longer runs.

This module imports `moxi.proc` and the launcher's `store` and nothing else of the
launcher, so a caller on an install without the UI shell can read what is alive.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace

from moxi import proc

from . import store

#: The launch log event a headless launch's waiter writes when its harness ends
#: (`waiter.ENDED`).
ENDED = "ended"


def alive(row: store.LaunchRow) -> bool:
    """Whether the process of the launch `row` runs now: `moxi.proc.alive` on the pid and
    start time it recorded (with no start time, whether any process has that pid), or,
    for a row that recorded no pid, on the endpoint that claimed it. An endpoint that
    can't be read is not alive."""
    if row.pid:
        if row.pid_started is None:
            return proc.identity(row.pid) is not None
        return proc.alive(proc.ProcId(row.pid, row.pid_started))
    parsed = store.parse_endpoint(row.endpoint) if row.endpoint else None
    return parsed is not None and not store.endpoint_gone(row.endpoint or "")


def end_words(conn: sqlite3.Connection, row: store.LaunchRow) -> str | None:
    """How the launch `row`'s process ended, or None while it runs or when no process
    was recorded. A failed launch says nothing; a waiter's end names its status or signal
    and its wall-clock or stop-idle cause, else a recorded process that is gone says
    `ended`."""
    if row.state == "failed":
        return None
    event = store.last_event(conn, row.request_id, ENDED)
    if event is not None:
        detail = event.detail
        status = detail.get("status")
        signal = detail.get("signal")
        if isinstance(status, int) and not isinstance(status, bool):
            words = f"ended, status {status}"
        elif isinstance(signal, int) and not isinstance(signal, bool):
            words = f"ended, signal {signal}"
        else:
            words = "ended"
        if detail.get("cause") == "wall-clock":
            words += " at its wall-clock bound"
        elif detail.get("cause") == "stop-idle":
            words += " past its stop, with no hand-in progress"
        return words
    if not row.pid and not row.endpoint:
        return None
    if alive(row):
        return None
    return "ended"


def live(conn: sqlite3.Connection) -> list[store.LaunchRow]:
    """The live launches, newest first: each not `failed` whose process runs now, with
    `newest_session_id` the id it was last known by. One store read and one look at a
    process per row; turns is not asked."""
    found = []
    for row in store.running(conn):
        if alive(row):
            known = store.session_ids(conn, row.request_id)
            found.append(replace(row, newest_session_id=known[-1][0] if known
                                 else row.session_id))
    return found


__all__ = ["ENDED", "alive", "end_words", "live"]
