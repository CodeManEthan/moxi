"""The launches that are alive now, read from the launch log.

**A live launch** is one not `failed` whose process runs now: `moxi.proc.alive` on the pid
and start time its row recorded, or, with no pid, on the endpoint that claimed it. A read
(`looked`, and `live` over it) costs what runs, not what ever ran: one narrow read of the
launches that may run (`store.candidates`, a few columns each), one read of the system's
pids (`alive_now`), a look at a process only for a pid that list holds, and then the whole
rows of the launches it gives back, with their session ids, all in one read transaction
(`store.read_together`). It asks turns nothing. `end_words` says how a launch's recorded
process ended when it no longer runs.

This module imports `moxi.proc` and the launcher's `store` and nothing else of the
launcher, so a caller on an install without the UI shell can read what is alive.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import replace

from moxi import proc

from . import store

#: The launch log event a headless launch's waiter writes when its harness ends
#: (`waiter.ENDED`).
ENDED = "ended"

#: What `alive` reads of a launch: its whole row, or the columns `store.candidates` gives.
Looked = store.LaunchRow | store.Candidate


def alive(row: Looked) -> bool:
    """Whether the process of the launch `row` runs now: `moxi.proc.alive` on the pid and
    start time it recorded (with no start time, whether any process has that pid), or,
    for a row that recorded no pid, on the endpoint that claimed it. An endpoint that
    can't be read is not alive. `row` is a whole row or a `store.Candidate`: only its
    `pid`, `pid_started` and `endpoint` are read."""
    if row.pid:
        if row.pid_started is None:
            return proc.identity(row.pid) is not None
        return proc.alive(proc.ProcId(row.pid, row.pid_started))
    parsed = store.parse_endpoint(row.endpoint) if row.endpoint else None
    return parsed is not None and not store.endpoint_gone(row.endpoint or "")


def _system_pids() -> frozenset[int] | None:
    """The pids of the system's processes now, as psutil lists them, or None when they
    can't be read."""
    import psutil

    try:
        return frozenset(psutil.pids())
    except Exception:
        return None


def alive_now() -> Callable[[Looked], bool]:
    """`alive`, with the system's pids read once, now: a launch whose pid that list lacks
    is not alive and its process is not asked about; one whose pid it holds, and one that
    recorded no pid (by its endpoint), is asked as `alive` asks. When the pids can't be
    read, each launch is asked as `alive` asks.

    Call it after reading the launches it is to look at, so that a launch that started
    since its pids were read is not among them. It keeps nothing beyond its own call: a
    relaunch gives a row a new process."""
    pids = _system_pids()

    def is_alive(row: Looked) -> bool:
        if row.pid and pids is not None and row.pid not in pids:
            return False
        return alive(row)

    return is_alive


def end_words(conn: sqlite3.Connection, row: store.LaunchRow) -> str | None:
    """How the launch `row`'s process ended, or None while it runs or when no process
    was recorded. A failed launch says nothing; a waiter's end names its status or signal
    and its recorded cause, else a recorded process that is gone says
    `ended`."""
    if row.state == "failed":
        return None
    event = store.last_event(conn, row.request_id, ENDED)
    if event is not None:
        from . import jobcap

        detail = event.detail
        if memory := jobcap.end_words(row, detail):
            return memory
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


def looked(conn: sqlite3.Connection, *, live_only: bool = True,
           limit: int | None = None) -> list[tuple[store.LaunchRow, bool]]:
    """The launches that may run (`store.candidates`), newest first, each with whether its
    process runs now (`alive_now`), at most `limit` of them: with `live_only` (the
    default) only the live ones, the look stopping at the `limit`-th, else the newest
    `limit` whatever their look. Each row has `newest_session_id`, the id it was last
    known by, else the one it started with.

    Only the rows given back are read whole; the reads run in one read transaction, so a
    launch found is not pruned or failed before its row is read. A launch whose row is
    gone all the same is left out."""
    with store.read_together(conn):
        found = store.candidates(conn)
        is_alive = alive_now()
        picked: dict[str, bool] = {}
        for candidate in found:
            if limit is not None and len(picked) >= limit:
                break
            is_live = is_alive(candidate)
            if live_only and not is_live:
                continue
            picked[candidate.request_id] = is_live
        rows = store.rows_of(conn, picked)
        newest = store.newest_session_ids(conn, (row.request_id for row in rows))
    return [(replace(row, newest_session_id=newest.get(row.request_id, row.session_id)),
             picked[row.request_id]) for row in rows]


def live(conn: sqlite3.Connection) -> list[store.LaunchRow]:
    """The live launches, newest first: each not `failed` whose process runs now, with
    `newest_session_id` the id it was last known by (`looked`). Only the live launches'
    rows are read whole; turns is not asked."""
    return [row for row, _ in looked(conn)]


__all__ = ["ENDED", "Looked", "alive", "alive_now", "end_words", "live", "looked"]
