"""The session table: one row per main session, the only thing the start lists and
`moxi memory list` read.

A row holds the harness, the session id, the identity (comms' qualified name for a local
session, the identifier a chat's `startup` named for a cloud copy, or none),
the project label, the launch kind (or none), whether that kind is settled, the time of
the newest record memory read (before any read, the time a listener first wrote the
row), the time of the row's last write, and the session's working folder as its
transcript gives it, with the same place in the main work tree when the folder is in a
linked worktree (`labels.main_tree_cwd`; none until an ingest child reads it), and whether
the session was read from sessions' store of pulled cloud copies (`is_cloud`). Subagent
sessions get no row.

Who writes what:

- A start listener writes its own session's row: `write_start` (the harness and id, and
  the label when the row has none), then `write_identity` with the identity it read.
  When the identity arrives after the listener has answered, `write_late_identity`
  writes it under stricter rules.
- An ingest child writes each session it reads with `write_read`: the label and the
  launch kind only when the row has none, the newest record's time, whether the kind
  is settled (once settled, it stays settled), the working folder the transcript
  gives with its main work tree place, which replace the stored ones, and whether it
  read the session from the cloud store, which replaces the stored one. A cloud copy's
  folder is the one sessions placed it in (the checkout of its repository on this
  machine), and one with none has no label and no folder.
- A relabel writes a re-derived label with `relabel`, and nothing else; so does an
  ingest child for a cloud copy whose folder now gives another label.
- An ingest child writes a cloud copy's identity with `write_identity`: the name its entry
  in sessions' list of cloud sessions holds, only where it differs from the row's, so a
  walk over unchanged copies leaves `written` as it is. A local session's identity is
  its start listener's alone.
- A rebuild removes the rows of sessions it found no transcript for with `remove_unseen`,
  except a row written after the rebuild started.
- An ingest child's walk removes the row of a Grok helper the index held as a session of
  its own, once it files the helper under its parent or leaves it out, with `remove`.

The two lists are `agent_sessions` and `project_sessions`. Both read only this table,
through an index that holds only listable rows: a row whose kind is settled and is
neither `scratch` nor `fork`. Each returns its rows newest first, never the asking
session's own row, and at most `MAX_ROWS` of them unless the caller sets another cap.
`count_agent_sessions` and `count_project_sessions` count what a list could hold, up to a
cap, through the same indexes.

Every function takes an open state store connection (`moxi_memory.state.connect`) and
runs one statement or one transaction. A caller that must not wait wraps the call in
`moxi_memory.state.bounded`. Times are seconds since the epoch.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import NamedTuple

TYPE_CHECKING = False
if TYPE_CHECKING:
    import sqlite3

#: The most rows one list query returns when its caller sets no other cap.
MAX_ROWS = 10
#: The launch kinds that keep a session out of the lists and out of default search: a
#: scratch launch, and a fork launch, which copies another session's whole transcript.
SCRATCH = "scratch"
FORK = "fork"
#: The launch kind default search also leaves out, with forks: a child preset's launch
#: (the subconscious, a chat recall), which recalls from the other sessions.
CHILD = "child"


class Row(NamedTuple):
    """One session's row, as stored."""

    harness: str
    session_id: str
    identity: str | None
    label: str | None
    kind: str | None
    settled: bool
    newest: float
    written: float
    cwd: str | None = None
    main_cwd: str | None = None
    is_cloud: bool = False


class Listed(NamedTuple):
    """One line of a list: the session, the time of its newest record memory read,
    and the identity that ran it (None for none)."""

    harness: str
    session_id: str
    newest: float
    identity: str | None


_COLUMNS = ("harness, session_id, identity, label, kind, settled, newest, written, cwd, "
            "main_cwd, is_cloud")


def _now(now: float | None) -> float:
    return time.time() if now is None else now


def _text(value: str | None) -> str | None:
    """`value`, or None when it is None or blank."""
    return value if isinstance(value, str) and value.strip() else None


def row(conn: sqlite3.Connection, harness: str, session_id: str) -> Row | None:
    """The row of one session, or None."""
    found = conn.execute(f"SELECT {_COLUMNS} FROM sessions WHERE harness = ? "
                         "AND session_id = ?", (harness, session_id)).fetchone()
    return None if found is None else _row(found)


def every_row(conn: sqlite3.Connection, schema: str = "main") -> list[Row]:
    """Every row of the table in the store `schema` names (one attached to an index
    reader, say), in no order. The store must have the working folder's columns; one
    from before `is_cloud` reads it as false."""
    if not schema.isidentifier():
        raise ValueError(f"{schema!r} is not a plain name")
    columns = _COLUMNS
    if not any(column[1] == "is_cloud" for column in
               conn.execute(f"PRAGMA {schema}.table_info(sessions)")):
        columns = columns.replace("is_cloud", "0")
    return [_row(values) for values in
            conn.execute(f"SELECT {columns} FROM {schema}.sessions")]


def _row(values) -> Row:
    h, s, identity, label, kind, settled, newest, written, cwd, main_cwd, is_cloud = values
    return Row(h, s, identity, label, kind, bool(settled), float(newest), float(written),
               cwd, main_cwd, bool(is_cloud))


# -- the listener's writes ------------------------------------------------------------

def write_start(conn: sqlite3.Connection, harness: str, session_id: str,
                label: str | None, *, now: float | None = None) -> None:
    """A start listener's row write for its own session.

    A new row gets the harness, the id and `label`, with `now` as its newest time; the
    kind is not settled. An existing row keeps its label, its kind, whether that is
    settled and its newest time, and only takes `label` when it has none.
    """
    now = _now(now)
    conn.execute(
        "INSERT INTO sessions (harness, session_id, label, settled, newest, written) "
        "VALUES (?, ?, ?, 0, ?, ?) "
        "ON CONFLICT (harness, session_id) DO UPDATE SET "
        "label = COALESCE(sessions.label, excluded.label), written = excluded.written",
        (harness, session_id, _text(label), now, now))


def write_identity(conn: sqlite3.Connection, harness: str, session_id: str,
                   identity: str | None, *, now: float | None = None) -> bool:
    """A start listener's identity write, made after `write_start` for the same start.

    The identity read at this start replaces the stored one. An empty or missing
    identity writes nothing, and nor does a session with no row. Returns whether a row
    changed.
    """
    identity = _text(identity)
    if identity is None:
        return False
    cur = conn.execute("UPDATE sessions SET identity = ?, written = ? "
                       "WHERE harness = ? AND session_id = ?",
                       (identity, _now(now), harness, session_id))
    return cur.rowcount > 0


def write_late_identity(conn: sqlite3.Connection, harness: str, session_id: str,
                        identity: str | None, *, now: float | None = None) -> bool:
    """The identity that arrived after the listener answered its start.

    It is written only to the row of this session id, only when that row exists and
    still holds no identity, and never as an empty or missing value. So an answer late
    from an earlier start never replaces what a later start wrote, and a row a rebuild
    removed meanwhile is not made again. Returns whether a row changed.
    """
    identity = _text(identity)
    if identity is None:
        return False
    cur = conn.execute("UPDATE sessions SET identity = ?, written = ? "
                       "WHERE harness = ? AND session_id = ? AND identity IS NULL",
                       (identity, _now(now), harness, session_id))
    return cur.rowcount > 0


# -- the ingest child's writes --------------------------------------------------------

def write_read(conn: sqlite3.Connection, harness: str, session_id: str, *,
               newest: float, label: str | None = None, kind: str | None = None,
               settled: bool = False, cwd: str | None = None,
               main_cwd: str | None = None, is_cloud: bool = False,
               now: float | None = None) -> None:
    """An ingest child's write for a main session it read.

    The row is made when there is none. `label` and `kind` are written only where the row
    holds none, so a stored label or kind is kept. The newest time becomes `newest` when
    that is later than the stored one. `settled=True` settles the kind; a row once
    settled stays settled, so `settled=False` never unsettles it. `cwd`, the working
    folder the transcript gives, replaces the stored one, and `main_cwd` (its place in
    the main work tree, or None) is written with it; a blank or missing `cwd` keeps
    both. A None `main_cwd` with the stored `cwd` keeps the stored `main_cwd`, so a
    session whose worktree is gone keeps its place when read again. `is_cloud` (the
    session was read from sessions' store of pulled cloud copies) replaces the stored
    flag.
    """
    now = _now(now)
    conn.execute(
        "INSERT INTO sessions (harness, session_id, label, kind, settled, newest, written, "
        "cwd, main_cwd, is_cloud) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (harness, session_id) DO UPDATE SET "
        "label = COALESCE(sessions.label, excluded.label), "
        "kind = COALESCE(sessions.kind, excluded.kind), "
        "settled = MAX(sessions.settled, excluded.settled), "
        "newest = MAX(sessions.newest, excluded.newest), "
        "written = excluded.written, "
        "main_cwd = CASE WHEN excluded.cwd IS NULL THEN sessions.main_cwd "
        "WHEN excluded.main_cwd IS NULL AND excluded.cwd = sessions.cwd "
        "THEN sessions.main_cwd ELSE excluded.main_cwd END, "
        "cwd = COALESCE(excluded.cwd, sessions.cwd), "
        "is_cloud = excluded.is_cloud",
        (harness, session_id, _text(label), _text(kind), 1 if settled else 0,
         float(newest), now, _text(cwd), _text(main_cwd) if _text(cwd) else None,
         1 if is_cloud else 0))


def relabel(conn: sqlite3.Connection, harness: str, session_id: str, label: str, *,
            now: float | None = None) -> bool:
    """Replace one session's label, changing nothing else in its row. A blank label
    writes nothing. Returns whether a row changed."""
    label = _text(label)
    if label is None:
        return False
    cur = conn.execute("UPDATE sessions SET label = ?, written = ? "
                       "WHERE harness = ? AND session_id = ?",
                       (label, _now(now), harness, session_id))
    return cur.rowcount > 0


def older(conn: sqlite3.Connection, moment: float) -> set[tuple[str, str]]:
    """The `(harness, session id)` of each session whose newest time is before `moment`.
    Reads only."""
    return set(conn.execute("SELECT harness, session_id FROM sessions WHERE newest < ?",
                            (moment,)))


def remove(conn: sqlite3.Connection, harness: str, session_id: str) -> bool:
    """Remove one session's row: an ingest child's, for a Grok helper the index once held
    as a session of its own and now files under its parent. Returns whether a row went."""
    cur = conn.execute("DELETE FROM sessions WHERE harness = ? AND session_id = ?",
                       (harness, session_id))
    return cur.rowcount > 0


def remove_unseen(conn: sqlite3.Connection, seen: Iterable[tuple[str, str]],
                  started: float) -> int:
    """A rebuild's last step on the table: remove every row whose (harness, session id)
    is not in `seen`, the sessions the rebuild found a transcript for, except a row
    written at or after `started`, the rebuild's start time. Returns how many rows went.
    """
    from moxi import store

    with store.transaction(conn):
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS seen_sessions "
                     "(harness TEXT NOT NULL, session_id TEXT NOT NULL, "
                     "PRIMARY KEY (harness, session_id)) WITHOUT ROWID")
        conn.execute("DELETE FROM temp.seen_sessions")
        conn.executemany("INSERT OR IGNORE INTO temp.seen_sessions VALUES (?, ?)", seen)
        cur = conn.execute(
            "DELETE FROM sessions WHERE written < ? AND NOT EXISTS ("
            "SELECT 1 FROM temp.seen_sessions AS s "
            "WHERE s.harness = sessions.harness AND s.session_id = sessions.session_id)",
            (started,))
        removed = cur.rowcount
        conn.execute("DELETE FROM temp.seen_sessions")
    return removed


# -- the lists ------------------------------------------------------------------------

_LISTABLE = "settled = 1 AND kind IS NOT 'scratch' AND kind IS NOT 'fork'"
#: Stands in for a session to leave out where there is none: no row has an empty harness
#: and id, so it matches none.
_NOBODY = ("", "")


def _from_identity(identity: str, me: tuple[str, str] | None,
                   leave_out: Iterable[tuple[str, str]]):
    return _from("sessions_by_identity", "identity", identity, me, leave_out)


def _from_label(label: str, me: tuple[str, str] | None,
                leave_out: Iterable[tuple[str, str]]):
    return _from("sessions_by_label", "label", label, me, leave_out)


def _from(index: str, column: str, value: str, me: tuple[str, str] | None,
          leave_out: Iterable[tuple[str, str]]) -> tuple[str, list]:
    """The `FROM` and `WHERE` of one list, read through `index`, and their parameters."""
    keys = [_NOBODY if me is None else tuple(me), *(tuple(k) for k in leave_out)]
    values = ", ".join("(?, ?)" for _ in keys)
    return (f"FROM sessions INDEXED BY {index} WHERE {column} = ? AND {_LISTABLE} "
            f"AND (harness, session_id) NOT IN (VALUES {values})",
            [value, *(part for key in keys for part in key)])


def _rows(conn: sqlite3.Connection, source: tuple[str, list], limit: int) -> list[Listed]:
    sql, params = source
    rows = conn.execute(f"SELECT harness, session_id, newest, identity {sql} "
                        "ORDER BY newest DESC LIMIT ?", (*params, limit)).fetchall()
    return [Listed(h, s, float(n), i) for h, s, n, i in rows]


def _count(conn: sqlite3.Connection, source: tuple[str, list], cap: int) -> int:
    sql, params = source
    return int(conn.execute(f"SELECT COUNT(*) FROM (SELECT 1 {sql} LIMIT ?)",
                            (*params, max(0, int(cap)))).fetchone()[0])


def agent_sessions(conn: sqlite3.Connection, identity: str, me: tuple[str, str] | None, *,
                   leave_out: Iterable[tuple[str, str]] = (),
                   limit: int = MAX_ROWS, cap: int = MAX_ROWS) -> list[Listed]:
    """One agent's list: the sessions whose identity is `identity`, from any project,
    newest first, at most `limit` (never more than `cap`).

    `me` is the asking session's (harness, session id), or None for none; it and every
    key of `leave_out` are left out, as is every session whose kind is unsettled,
    `scratch` or `fork`. An empty identity gives no rows.
    """
    identity = _text(identity)
    if identity is None:
        return []
    return _rows(conn, _from_identity(identity, me, leave_out), _cap(limit, cap))


def project_sessions(conn: sqlite3.Connection, label: str, me: tuple[str, str] | None, *,
                     leave_out: Iterable[tuple[str, str]] = (),
                     limit: int = MAX_ROWS, cap: int = MAX_ROWS) -> list[Listed]:
    """One project's list: the sessions whose label is `label`, newest first, at most
    `limit` (never more than `cap`), each with its identity (None for a session that had
    none, which the start list names by its harness).

    `me` and `leave_out` are as in `agent_sessions`; the start list leaves out the
    sessions its first list shows. An empty label gives no rows.
    """
    label = _text(label)
    if label is None:
        return []
    return _rows(conn, _from_label(label, me, leave_out), _cap(limit, cap))


def count_agent_sessions(conn: sqlite3.Connection, identity: str, *,
                         leave_out: Iterable[tuple[str, str]] = (), cap: int) -> int:
    """How many sessions `agent_sessions` could list, counting no further than `cap`."""
    identity = _text(identity)
    if identity is None:
        return 0
    return _count(conn, _from_identity(identity, None, leave_out), cap)


def count_project_sessions(conn: sqlite3.Connection, label: str, *,
                           leave_out: Iterable[tuple[str, str]] = (), cap: int) -> int:
    """How many sessions `project_sessions` could list, counting no further than `cap`."""
    label = _text(label)
    if label is None:
        return 0
    return _count(conn, _from_label(label, None, leave_out), cap)


def _cap(limit: int, cap: int) -> int:
    return max(0, min(int(limit), int(cap)))


__all__ = [
    # keep-sorted start
    "CHILD",
    "FORK",
    "Listed",
    "MAX_ROWS",
    "Row",
    "SCRATCH",
    "agent_sessions",
    "count_agent_sessions",
    "count_project_sessions",
    "every_row",
    "older",
    "project_sessions",
    "relabel",
    "remove",
    "remove_unseen",
    "row",
    "write_identity",
    "write_late_identity",
    "write_read",
    "write_start",
    # keep-sorted end
]
