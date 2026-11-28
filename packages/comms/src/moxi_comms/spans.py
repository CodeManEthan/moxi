"""Session spans: which session id each binding served, and from when to when.

A span opens when a binding's session id is first known (at the bind, when the adapter
names its session there) and whenever the bound session id changes, as on a `/clear`; it
ends at the next change or at the release. The boot fence ends every span a daemon that
did not stop cleanly left open, at the fence's time.

The spans live in comms.db's `spans` table, apart from the binding history: the
never-bound check reads `bindings`, and nothing here deletes a row there. The table keeps
its own fixed bounds, not the record's configurable `retain_days`: a span ended more than
`KEEP_DAYS` ago is dropped, and past `SPANS_MAX` spans the oldest ended ones go first. An
open span is never dropped. Past the bounds a session reads as never bound, which shows
less, never something wrong.

The daemon writes the table, through `bindings.BindingHistory`; the page server reads it
(`of_session`) on a connection that can't write. Times are the record's own spelling,
which sorts as it reads.
"""

from __future__ import annotations

import sqlite3
import time

#: How long an ended span is kept, in days.
KEEP_DAYS = 90
#: The most spans kept; past it the oldest ended spans go first.
SPANS_MAX = 10_000

#: The record's time spelling, UTC (`bindings.TIMESTAMP_FMT`).
_STAMP = "%Y-%m-%dT%H:%M:%SZ"


def stamp(at: float) -> str:
    """Epoch seconds in the record's time spelling."""
    return time.strftime(_STAMP, time.gmtime(at))


def start(conn: sqlite3.Connection, *, session_id: str, qualified: str,
          binding_id: int | None, at: float) -> int:
    """Open a span of `session_id` under the binding of `qualified` (its history row
    `binding_id`, None when that went unrecorded) at `at`, epoch seconds, and drop what
    the bounds no longer keep. Returns the span's id. Run inside the writer's
    transaction."""
    cur = conn.execute("INSERT INTO spans(session_id, qualified, binding_id, from_at) "
                       "VALUES (?, ?, ?, ?)", (session_id, qualified, binding_id, stamp(at)))
    prune(conn, now=at)
    return int(cur.lastrowid)


def end(conn: sqlite3.Connection, span_id: int, *, at: float) -> None:
    """End the span `span_id` at `at`, epoch seconds, unless it has ended already."""
    conn.execute("UPDATE spans SET until_at = ? WHERE id = ? AND until_at IS NULL",
                 (stamp(at), int(span_id)))


def end_open(conn: sqlite3.Connection, *, at: float) -> int:
    """End every open span at `at`, epoch seconds: the boot fence's part. Returns how
    many it ended."""
    cur = conn.execute("UPDATE spans SET until_at = ? WHERE until_at IS NULL", (stamp(at),))
    return cur.rowcount or 0


def prune(conn: sqlite3.Connection, *, now: float) -> int:
    """Drop the spans ended more than `KEEP_DAYS` before `now`, then, while more than
    `SPANS_MAX` are kept, the oldest ended ones. Returns how many it dropped."""
    cur = conn.execute("DELETE FROM spans WHERE until_at IS NOT NULL AND until_at < ?",
                       (stamp(now - KEEP_DAYS * 86400),))
    dropped = cur.rowcount or 0
    (count,) = conn.execute("SELECT COUNT(*) FROM spans").fetchone()
    if count > SPANS_MAX:
        cur = conn.execute(
            "DELETE FROM spans WHERE id IN (SELECT id FROM spans WHERE until_at IS NOT NULL "
            "ORDER BY until_at, id LIMIT ?)", (count - SPANS_MAX,))
        dropped += cur.rowcount or 0
    return dropped


def of_session(conn: sqlite3.Connection, session_id: str) -> list[tuple[str, str, str | None]]:
    """The spans kept for `session_id`, newest first: (qualified name, from, until), the
    times in the record's spelling, `until` None while the span is open."""
    return [(str(q), str(f), None if u is None else str(u)) for q, f, u in conn.execute(
        "SELECT qualified, from_at, until_at FROM spans WHERE session_id = ? "
        "ORDER BY from_at DESC, id DESC", (session_id,))]


__all__ = ["KEEP_DAYS", "SPANS_MAX", "end", "end_open", "of_session", "prune", "stamp", "start"]
