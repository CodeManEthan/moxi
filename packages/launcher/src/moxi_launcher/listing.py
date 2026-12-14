"""The launches of this machine as one list of every machine's reads them: each row's run
read where the run is, and the rows' lines.

**A run's state** (`run_state`) is the run queue's own reading of a run's end,
`tick.end_of`, put in the list's words: its `ended` event is `ended`, with its status; a
run that has not ended is `running` when its process or its waiter lives and `-` while a
row is still `spawning` with no pid within the run queue's grace; a run read as lost is
`gone`, the process gone with no end written, or `-` for a `failed` row, which has no
process. No session id is needed, so a launch that has none yet reads the same.

`rows(limit=, before=)` gives this machine's launches newest first as `log --machine` and
`log --all-machines` print them: one mapping per launch, with no environment or argv.
`merge` puts the rows of several machines into one list.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping

from moxi import store as core_store
from moxi import times

from . import live, store, tick

RUNNING, ENDED, GONE, NONE = "running", "ended", "gone", "-"
#: The fields of one row, as `--json` prints them.
FIELDS = ("machine", "created_at", "request_id", "session_id", "harness", "target",
          "state", "reason", "run", "run_status", "cwd")


def run_state(conn: sqlite3.Connection, row: store.LaunchRow) -> tuple[str, int | None]:
    """The run of launch `row` (see the module's text): `running`, `ended`, `gone` or
    `-`, and the exit status an `ended` run's event holds (None otherwise)."""
    end = tick.end_of(conn, row)
    if end is None:
        pending = row.state == "spawning" and not row.pid and not (
            live.alive(row) or tick.waiter_alive(row))
        return (NONE if pending else RUNNING), None
    if end.get("lost"):
        return (NONE if row.state == "failed" else GONE), None
    status = end.get("status")
    return ENDED, status if isinstance(status, int) and not isinstance(status, bool) \
        else None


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
    at = times.moment(item["created_at"], show_seconds=True) if item.get("created_at") else ""
    return (f"{item.get('machine') or 'here'}  {at}  "
            f"{item.get('request_id')}  {item.get('harness')}/{item.get('target')}  "
            f"{state}  {run}  {item.get('cwd')}")


__all__ = ["ENDED", "FIELDS", "GONE", "NONE", "RUNNING", "line", "merge", "rows",
           "run_state"]
