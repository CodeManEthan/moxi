"""The launches of this machine as one list of every machine's reads them: each row's run
read where the run is, and the rows' lines.

**A run's state** (`run_state`) is read from its launch row in the order the run queue's
`tick.end_of` reads a run's end: its `ended` event (`ended`, with its status); the row's
pid alive with its recorded start time (`live.alive`), or the waiter it records still
alive and left to write the end (`running`); a row still `spawning` with no pid within
`SPAWN_GRACE_S` of its last write, or a `failed` row, which has no process (`-`); else
`gone`, the process gone with no end written. No session id is needed, so a launch that
has none yet reads the same.

`rows(limit=, before=)` gives this machine's launches newest first as `log --machine` and
`log --all-machines` print them: one mapping per launch, with no environment or argv.
`merge` puts the rows of several machines into one list.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone

from moxi import proc
from moxi import store as core_store

from . import live, store, waiter

#: How long a row may stay `spawning` with no pid before its run reads `gone`, in
#: seconds: the run queue's grace for the same row.
SPAWN_GRACE_S = 120.0
RUNNING, ENDED, GONE, NONE = "running", "ended", "gone", "-"
#: The fields of one row, as `--json` prints them.
FIELDS = ("machine", "created_at", "request_id", "session_id", "harness", "target",
          "state", "reason", "run", "run_status", "cwd")


def run_state(conn: sqlite3.Connection, row: store.LaunchRow) -> tuple[str, int | None]:
    """The run of launch `row` (see the module's text): `running`, `ended`, `gone` or
    `-`, and the exit status an `ended` run's event holds (None otherwise)."""
    event = waiter.ended_event(conn, row.request_id)
    if event is not None:
        status = event.detail.get("status")
        return ENDED, status if isinstance(status, int) and not isinstance(status, bool) \
            else None
    if row.state == "failed":
        return NONE, None
    if live.alive(row) or _waiter_alive(row):
        return RUNNING, None
    if row.state == "spawning" and not row.pid and _younger_than(row, SPAWN_GRACE_S):
        return NONE, None
    if waiter.ended_event(conn, row.request_id) is not None:
        return run_state(conn, row)
    return GONE, None


def _waiter_alive(row: store.LaunchRow) -> bool:
    mine = waiter.waiter_of(row)
    if not mine or not mine.get("pid"):
        return False
    started = mine.get("started")
    return (proc.alive(proc.ProcId(int(mine["pid"]), float(started))) if started
            else proc.identity(int(mine["pid"])) is not None)


def _younger_than(row: store.LaunchRow, seconds: float) -> bool:
    try:
        written = store.parse_time(row.updated_at)
    except (TypeError, ValueError):
        return False
    return (datetime.now(timezone.utc) - written).total_seconds() < seconds


def rows(*, limit: int | None = None, before: str | None = None,
         machine: str | None = None) -> list[dict]:
    """This machine's launches, newest first, each a mapping of `FIELDS` with `machine`
    set to `machine`. No launch log yet reads as none."""
    try:
        conn = store.connect(create=False)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        return []
    try:
        out = []
        for row in store.log(conn, limit=limit, before=before):
            run, status = run_state(conn, row)
            known = store.session_ids(conn, row.request_id)
            out.append({"machine": machine, "created_at": row.created_at,
                        "request_id": row.request_id,
                        "session_id": known[-1][0] if known else row.session_id,
                        "harness": row.harness, "target": row.target, "state": row.state,
                        "reason": row.reason, "run": run, "run_status": status,
                        "cwd": row.cwd})
        return out
    finally:
        conn.close()


def merge(lists: Iterable[Iterable[Mapping]], *, limit: int | None = None) -> list[dict]:
    """The rows of several machines as one list, newest first, cut to `limit`. A request
    id under both this machine (`machine` None) and a recorded machine is kept once,
    under the recorded name."""
    every = [dict(item) for items in lists for item in items]
    named = {item["request_id"] for item in every if item.get("machine") is not None}
    kept = [item for item in every
            if item.get("machine") is not None or item["request_id"] not in named]
    kept.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
    return kept if limit is None else kept[:limit]


def line(item: Mapping) -> str:
    """One row as `log --machine` and `log --all-machines` print it."""
    state = str(item.get("state") or "")
    if item.get("reason"):
        state += f" ({item['reason']})"
    run = str(item.get("run") or NONE)
    if run == ENDED and item.get("run_status") is not None:
        run += f", status {item['run_status']}"
    return (f"{item.get('machine') or 'here'}  {str(item.get('created_at') or '')[:19]}Z  "
            f"{item.get('request_id')}  {item.get('harness')}/{item.get('target')}  "
            f"{state}  {run}  {item.get('cwd')}")


__all__ = ["ENDED", "FIELDS", "GONE", "NONE", "RUNNING", "SPAWN_GRACE_S", "line", "merge",
           "rows", "run_state"]
