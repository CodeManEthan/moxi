"""memory's state store: the session table, the rebuild entry, the waiting request, and
time-bounded calls.

The store is `state.db` in memory's state directory, opened with `moxi.store.connect`.
It is not part of the index, so a rebuild keeps it and a session start never opens the
index. It holds these tables:

- `sessions`, one row per main session, with its working folder and whether it is a
  pulled cloud copy (`moxi_memory.table` writes and reads it);
- `rebuild`, at most one row: the start time and process id a rebuild child wrote when
  it took the rebuild lock. Whether a rebuild is running is never read from this row
  but from the lock (`moxi_memory.index.rebuild_running`); the row only says since when.
- `request`, at most one row: the work someone asked for that hasn't been taken yet, and
  the time it was first asked (`ask`, `take_request`, `read_request`);
- `unfinished`, at most one row: the start time of a rebuild that ended without
  finishing (killed), written by the tidy that clears its entry and cleared by the next
  rebuild that finishes;
- `waiting`, one row per source an ingest couldn't read because its folder raised (an
  archive folder offline, a permission or read error): every later walk reads it again
  from its start, whatever its time, until a read reaches its end or the source is gone
  (`read_waiting`, `write_waiting`, `waiting_sessions`). A compressed Codex rollout,
  which sessions never reads, is never one.
- `prompt_notes`, one row per prompt covered by the prompt-note switches: what the
  listener returned and why, its timing and counts, but no prompt or note text. A write
  removes rows older than 90 days.
- `first_setup`, one row: when memory was set up here (`moment`, empty until
  `moxi_memory.old_sessions.settle` writes it, once), and whether the store already held a
  session when it gained this table (`earlier`), which shows an older memory was in use.
- `removal`, at most one row: when someone asked for old sessions to be taken out of
  memory (`ask_removal`), when a child last began to (`begin_removal`), and whether it is
  to derive labels again too. It stands until a rebuild has built an index without them
  (`finish_removal`), or until they are turned on again (`clear_removal`), so a kill
  doesn't lose it. A rebuild asked for meanwhile is no request beside it: it joins this one
  (`join_removal`).

**Requests.** A walk, a full read, a rebuild or a relabel someone asked for is never lost
to a held writer lock. The child started for it records it here before it tries the
writer lock; the child that takes the lock to run it reads and clears it in one
transaction; every child that frees the writer lock reads it afterwards and starts a child
to run it when one waits. The store holds one request at most: a new one merges into the
one waiting, keeping the higher kind (`KINDS`, lowest first, each doing all the work of the
ones below it) and the earlier time, in one statement.

A call that must not wait long (a listener's write or query) opens the store with a short
`timeout`, which is SQLite's busy timeout, and runs inside `bounded(conn, seconds)`,
which also stops a statement that runs past the same deadline with a progress handler.
Either way the call raises `Late`, and the caller skips that step.

`read_quietly` reads the store for turns' start count without changing it: opened by
`moxi.store.connect_read_only`, in one transaction, never brought up to date.

`sqlite3` is imported inside the calls, so importing this module is cheap.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple, TypeVar

TYPE_CHECKING = False
if TYPE_CHECKING:
    import sqlite3

T = TypeVar("T")

#: The store's file name in memory's state directory.
STATE_DB = "state.db"
#: How many SQLite virtual machine steps run between two checks of a bounded call's
#: deadline. A step is well under a microsecond, so the check costs nothing and a long
#: statement is stopped within a millisecond or so of its deadline.
PROGRESS_STEPS = 1000
#: How long prompt-note trial records stay in the state store.
PROMPT_NOTE_KEEP_S = 90 * 86400

#: The store's schema, one migration step per entry (`moxi.store.migrate`).
#:
#: `sessions`: `newest` is the time, in seconds since the epoch, of the newest record a
#: child read of the session, or before any read the time a listener first wrote the
#: row. `written` is the time of the row's last write of any kind; a rebuild keeps a
#: row written after it started. `settled` is 1 once a child has read a model answer and
#: asked the launcher for the session's kind (or found no launcher to ask). The two
#: partial indexes hold only the rows the start lists may show, ordered by `newest`;
#: the fourth step remakes them to leave out the `fork` kind as well as `scratch`. The
#: fifth step adds `cwd`, the session's working folder as its transcript gives it, and
#: `main_cwd`, the same place in the main work tree when that folder is in a linked
#: worktree; a row written before the step has neither until a child reads the session
#: again. The sixth step adds `prompt_notes`. The seventh adds `sessions.is_cloud`, 1 for
#: a session read from sessions' store of pulled cloud copies; a row written before the
#: step holds 0 until a child reads the session again. The eighth adds `first_setup` with
#: its one row, whose `earlier` says whether the store held a session at that step. The
#: ninth adds `removal`.
SCHEMA = (
    """
    CREATE TABLE sessions (
        harness TEXT NOT NULL,
        session_id TEXT NOT NULL,
        identity TEXT,
        label TEXT,
        kind TEXT,
        settled INTEGER NOT NULL DEFAULT 0,
        newest REAL NOT NULL,
        written REAL NOT NULL,
        PRIMARY KEY (harness, session_id)
    ) WITHOUT ROWID;
    CREATE INDEX sessions_by_identity ON sessions (identity, newest)
        WHERE settled = 1 AND kind IS NOT 'scratch';
    CREATE INDEX sessions_by_label ON sessions (label, newest)
        WHERE settled = 1 AND kind IS NOT 'scratch';
    CREATE INDEX sessions_by_kind ON sessions (kind);
    CREATE TABLE rebuild (
        one INTEGER PRIMARY KEY CHECK (one = 1),
        started REAL NOT NULL,
        pid INTEGER NOT NULL
    );
    """,
    """
    CREATE TABLE request (
        one INTEGER PRIMARY KEY CHECK (one = 1),
        kind INTEGER NOT NULL,
        asked REAL NOT NULL
    );
    CREATE TABLE unfinished (
        one INTEGER PRIMARY KEY CHECK (one = 1),
        started REAL NOT NULL
    );
    """,
    """
    CREATE TABLE waiting (
        harness TEXT NOT NULL,
        source TEXT NOT NULL,
        session_id TEXT NOT NULL,
        lookup TEXT NOT NULL,
        root_dir TEXT NOT NULL,
        why TEXT NOT NULL,
        since REAL NOT NULL,
        PRIMARY KEY (harness, source)
    ) WITHOUT ROWID;
    """,
    """
    DROP INDEX sessions_by_identity;
    DROP INDEX sessions_by_label;
    CREATE INDEX sessions_by_identity ON sessions (identity, newest)
        WHERE settled = 1 AND kind IS NOT 'scratch' AND kind IS NOT 'fork';
    CREATE INDEX sessions_by_label ON sessions (label, newest)
        WHERE settled = 1 AND kind IS NOT 'scratch' AND kind IS NOT 'fork';
    """,
    """
    ALTER TABLE sessions ADD COLUMN cwd TEXT;
    ALTER TABLE sessions ADD COLUMN main_cwd TEXT;
    """,
    """
    CREATE TABLE prompt_notes (
        harness TEXT NOT NULL,
        session_id TEXT NOT NULL,
        at REAL NOT NULL,
        identity TEXT,
        own INTEGER NOT NULL,
        delivered INTEGER NOT NULL,
        shown TEXT NOT NULL CHECK (shown IN ('note', 'reminder', 'none')),
        why TEXT NOT NULL CHECK (why IN (
            'weighed', 'partial', 'nothing', 'late', 'no-index', 'unreadable',
            'unbound', 'error'
        )),
        elapsed_ms INTEGER NOT NULL,
        parts_count INTEGER NOT NULL,
        new_count INTEGER NOT NULL,
        common INTEGER NOT NULL,
        uncounted INTEGER NOT NULL,
        closest TEXT NOT NULL
    );
    CREATE INDEX prompt_notes_by_at ON prompt_notes (at);
    """,
    """
    ALTER TABLE sessions ADD COLUMN is_cloud INTEGER NOT NULL DEFAULT 0;
    """,
    """
    CREATE TABLE first_setup (
        one INTEGER PRIMARY KEY CHECK (one = 1),
        moment REAL,
        earlier INTEGER NOT NULL
    );
    INSERT INTO first_setup (one, moment, earlier)
        SELECT 1, NULL, EXISTS (SELECT 1 FROM sessions);
    """,
    """
    CREATE TABLE removal (
        one INTEGER PRIMARY KEY CHECK (one = 1),
        asked REAL NOT NULL,
        tried REAL,
        relabel INTEGER NOT NULL DEFAULT 0
    );
    """,
)

#: The kinds of request, lowest first. Each does all the work of the kinds below it: a
#: full read reads every source that grew, as a walk does, and more; a rebuild reads
#: every source from its start into a new generation; a relabel is a rebuild that also
#: derives labels again.
KINDS = ("walk", "all", "rebuild", "relabel")


class Late(Exception):
    """A bounded call didn't finish in its time: the store stayed locked, or a statement
    ran past its deadline. Nothing it would have written was kept."""


class PromptNote(NamedTuple):
    """One prompt-note record. `shown` is what memory's listener returned, not a claim
    that turns displayed it."""

    harness: str
    session_id: str
    at: float
    identity: str | None
    own: bool
    delivered: bool
    shown: str
    why: str
    elapsed_ms: int
    parts_count: int
    new_count: int
    common: int
    uncounted: int
    closest: str


def path(env: Mapping[str, str] | None = None) -> Path:
    """Where the state store lives."""
    from .settings import state_dir

    return state_dir(env) / STATE_DB


def connect(env: Mapping[str, str] | None = None, *, timeout: float = 5.0,
            create: bool = True, check_same_thread: bool = True) -> sqlite3.Connection:
    """Open the state store, creating it and bringing its schema up to date.

    `timeout` is SQLite's busy timeout for every statement on this connection, the first
    open's schema step included. With `create=False` a missing store raises
    `moxi.store.StoreError` and nothing is written. A lock held past `timeout` while the
    store is opened raises `Late`.
    """
    import sqlite3

    from moxi import store

    try:
        conn = store.connect(path(env), timeout_s=timeout, create=create,
                             check_same_thread=check_same_thread)
    except sqlite3.OperationalError as exc:
        if _is_late(exc):
            raise Late(str(exc)) from None
        raise
    try:
        store.migrate(conn, SCHEMA)
    except sqlite3.OperationalError as exc:
        conn.close()
        if _is_late(exc):
            raise Late(str(exc)) from None
        raise
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def bounded(conn: sqlite3.Connection, seconds: float) -> Iterator[sqlite3.Connection]:
    """Run the block's statements on `conn` within `seconds`, or raise `Late`.

    For the block, the busy timeout is `seconds` and a progress handler interrupts any
    statement still running once `seconds` have passed since the block began. A
    transaction the block left open is rolled back before `Late` is raised. The
    connection's own busy timeout and handler are put back when the block ends.
    """
    import sqlite3

    seconds = max(0.0, seconds)
    deadline = time.monotonic() + seconds
    before = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
    conn.execute(f"PRAGMA busy_timeout = {int(seconds * 1000)}")
    conn.set_progress_handler(lambda: 1 if time.monotonic() >= deadline else 0,
                              PROGRESS_STEPS)
    try:
        yield conn
    except sqlite3.OperationalError as exc:
        if not _is_late(exc):
            raise
        if conn.in_transaction:
            conn.set_progress_handler(None, 0)
            conn.execute("ROLLBACK")
        raise Late(str(exc)) from None
    finally:
        conn.set_progress_handler(None, 0)
        conn.execute(f"PRAGMA busy_timeout = {before}")


def _is_late(exc: Exception) -> bool:
    text = str(exc).lower()
    return "interrupted" in text or "locked" in text or "busy" in text


# -- prompt-note records ---------------------------------------------------------------

def write_prompt_note(conn: sqlite3.Connection, record: PromptNote, *,
                      now: float | None = None) -> None:
    """Write `record` and remove records older than 90 days, in one transaction."""
    from moxi import store

    cutoff = (time.time() if now is None else now) - PROMPT_NOTE_KEEP_S
    with store.transaction(conn):
        conn.execute("DELETE FROM prompt_notes WHERE at < ?", (cutoff,))
        conn.execute(
            "INSERT INTO prompt_notes (harness, session_id, at, identity, own, delivered, "
            "shown, why, elapsed_ms, parts_count, new_count, common, uncounted, closest) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (record.harness, record.session_id, record.at, record.identity,
             int(record.own), int(record.delivered), record.shown, record.why,
             record.elapsed_ms, record.parts_count, record.new_count, record.common,
             record.uncounted, record.closest))


# -- the first setup -------------------------------------------------------------------

class FirstSetup(NamedTuple):
    """When memory was set up here (`moment`, seconds since the epoch, None until it is
    settled), and whether the store held a session before it kept this (`earlier`)."""

    moment: float | None
    earlier: bool


def read_first_setup(conn: sqlite3.Connection) -> FirstSetup:
    """The store's one `first_setup` row. Reads only."""
    moment, earlier = conn.execute(
        "SELECT moment, earlier FROM first_setup WHERE one = 1").fetchone()
    return FirstSetup(None if moment is None else float(moment), bool(earlier))


def write_moment(conn: sqlite3.Connection, moment: float) -> None:
    """Record when memory was set up here; a moment already there stays."""
    conn.execute("UPDATE first_setup SET moment = ? WHERE one = 1 AND moment IS NULL",
                 (moment,))


# -- taking old sessions out ------------------------------------------------------------

def ask_removal(conn: sqlite3.Connection, asked: float | None = None) -> None:
    """Record that someone asked, at `asked` (now by default), for old sessions to be taken
    out. One that stands already keeps its time, and counts as not tried yet."""
    conn.execute("INSERT INTO removal (one, asked) VALUES (1, ?) ON CONFLICT (one) DO "
                 "UPDATE SET tried = NULL", (time.time() if asked is None else asked,))


def read_removal(conn: sqlite3.Connection) -> float | None:
    """When someone asked for old sessions to be taken out, while that is still to be
    done; None when nobody has. Reads only."""
    row = conn.execute("SELECT asked FROM removal WHERE one = 1").fetchone()
    return None if row is None else float(row[0])


def join_removal(conn: sqlite3.Connection, *, relabel: bool) -> bool:
    """Where old sessions are still to be taken out, let that be the rebuild someone asks for
    now, which derives labels again with `relabel`; it counts as not tried yet. Returns
    whether it is. It is one statement, so a removal that ends meanwhile has either done
    this too or is gone, and then nothing is recorded."""
    return conn.execute("UPDATE removal SET tried = NULL, relabel = max(relabel, ?)",
                        (int(relabel),)).rowcount > 0


def begin_removal(conn: sqlite3.Connection, *, relabel: bool) -> bool:
    """Record that a child starts to take old sessions out now, and derives labels again
    with `relabel`. Returns whether it is to, which someone may have asked for already."""
    conn.execute("UPDATE removal SET tried = ?, relabel = max(relabel, ?)",
                 (time.time(), int(relabel)))
    row = conn.execute("SELECT relabel FROM removal WHERE one = 1").fetchone()
    return relabel if row is None else bool(row[0])


def is_removal_tried(conn: sqlite3.Connection) -> bool:
    """Whether a child has started to take old sessions out since that was last asked for.
    Reads only."""
    return conn.execute("SELECT 1 FROM removal WHERE tried IS NOT NULL").fetchone() is not None


def finish_removal(conn: sqlite3.Connection, *, relabeled: bool) -> None:
    """Old sessions are taken out. Where someone asked meanwhile for labels to be derived
    again and this rebuild didn't (`relabeled`), the note stays and the next one does."""
    conn.execute("DELETE FROM removal WHERE relabel <= ?", (int(relabeled),))


def clear_removal(conn: sqlite3.Connection) -> None:
    """Forget that old sessions are to be taken out, since they were turned on again."""
    conn.execute("DELETE FROM removal")


# -- the rebuild entry ----------------------------------------------------------------

class Entry:
    """The rebuild entry as written: the start time (seconds since the epoch) and the
    process id of the child that wrote it."""

    __slots__ = ("started", "pid")

    def __init__(self, started: float, pid: int):
        self.started = started
        self.pid = pid

    def __repr__(self) -> str:
        return f"Entry(started={self.started!r}, pid={self.pid!r})"

    def __eq__(self, other: object) -> bool:
        return (isinstance(other, Entry)
                and (self.started, self.pid) == (other.started, other.pid))


def write_entry(conn: sqlite3.Connection, started: float, pid: int | None = None) -> None:
    """Record a rebuild that started at `started`, run by `pid` (this process's by
    default)."""
    conn.execute("INSERT INTO rebuild (one, started, pid) VALUES (1, ?, ?) "
                 "ON CONFLICT (one) DO UPDATE SET started = excluded.started, "
                 "pid = excluded.pid", (started, os.getpid() if pid is None else pid))


def clear_entry(conn: sqlite3.Connection) -> None:
    """Remove the rebuild entry, if there is one."""
    conn.execute("DELETE FROM rebuild")


def read_entry(conn: sqlite3.Connection) -> Entry | None:
    """The rebuild entry as written, or None. It says nothing about whether a rebuild is
    running; only the rebuild lock does."""
    row = conn.execute("SELECT started, pid FROM rebuild WHERE one = 1").fetchone()
    return None if row is None else Entry(float(row[0]), int(row[1]))


# -- the waiting request ---------------------------------------------------------------

class Request:
    """A request waiting in the store: its kind (one of `KINDS`) and when it was first
    asked (seconds since the epoch)."""

    __slots__ = ("kind", "asked")

    def __init__(self, kind: str, asked: float):
        self.kind = kind
        self.asked = asked

    def __repr__(self) -> str:
        return f"Request(kind={self.kind!r}, asked={self.asked!r})"

    def __eq__(self, other: object) -> bool:
        return (isinstance(other, Request)
                and (self.kind, self.asked) == (other.kind, other.asked))


def _request(row) -> Request | None:
    if row is None or not 0 <= int(row[0]) < len(KINDS):
        return None
    return Request(KINDS[int(row[0])], float(row[1]))


def ask(conn: sqlite3.Connection, kind: str, asked: float | None = None) -> None:
    """Record a request of `kind`, asked at `asked` (now by default). One waiting already
    takes it in: the higher kind is kept, and the earlier time. It is one statement, so
    two children asking at once can't leave the lower kind."""
    if kind not in KINDS:
        raise ValueError(f"{kind!r} is not a kind of request")
    conn.execute("INSERT INTO request (one, kind, asked) VALUES (1, ?, ?) "
                 "ON CONFLICT (one) DO UPDATE SET kind = max(kind, excluded.kind), "
                 "asked = min(asked, excluded.asked)",
                 (KINDS.index(kind), time.time() if asked is None else asked))


def read_request(conn: sqlite3.Connection, schema: str = "main") -> Request | None:
    """The request waiting, or None. Reads only."""
    return _request(conn.execute(
        f"SELECT kind, asked FROM {schema}.request WHERE one = 1").fetchone())


def take_request(conn: sqlite3.Connection) -> Request | None:
    """Read the waiting request and clear it, in one transaction; None when none waits.
    Only the child holding the writer lock to run it calls this."""
    from moxi import store

    with store.transaction(conn):
        row = conn.execute("SELECT kind, asked FROM request WHERE one = 1").fetchone()
        conn.execute("DELETE FROM request")
    return _request(row)


def write_unfinished(conn: sqlite3.Connection, started: float) -> None:
    """Record that the rebuild that started at `started` ended without finishing."""
    conn.execute("INSERT INTO unfinished (one, started) VALUES (1, ?) ON CONFLICT (one) "
                 "DO UPDATE SET started = excluded.started", (started,))


def clear_unfinished(conn: sqlite3.Connection) -> None:
    """Forget an unfinished rebuild: a rebuild has finished since."""
    conn.execute("DELETE FROM unfinished")


def read_unfinished(conn: sqlite3.Connection) -> float | None:
    """The start time of the last rebuild that ended without finishing, or None."""
    row = conn.execute("SELECT started FROM unfinished WHERE one = 1").fetchone()
    return None if row is None else float(row[0])


# -- the sources waiting on a folder ---------------------------------------------------

class Waiting(NamedTuple):
    """A source an ingest couldn't read because its folder raised: its harness, its name
    in the index's `sources` (`source`), the main session its rows go under, the id
    sessions' `find` takes for it (`lookup`), the folder that holds it (`root_dir`), why
    it wasn't read, and since when it has waited (seconds since the epoch)."""

    harness: str
    source: str
    session_id: str
    lookup: str
    root_dir: str
    why: str
    since: float


def read_waiting(conn: sqlite3.Connection) -> list[Waiting]:
    """Every source waiting on a folder. Reads only."""
    return [Waiting(*row) for row in conn.execute(
        "SELECT harness, source, session_id, lookup, root_dir, why, since FROM waiting "
        "ORDER BY harness, root_dir, lookup, source")]


def write_waiting(conn: sqlite3.Connection, add: Iterable[Waiting],
                  cleared: Iterable[tuple[str, str]], *, replace: bool = False) -> None:
    """In one transaction: with `replace`, forget every source waiting first; record each
    of `add` (one already waiting keeps its `since`); and forget each `(harness, source)`
    of `cleared`."""
    from moxi import store

    with store.transaction(conn):
        if replace:
            conn.execute("DELETE FROM waiting")
        conn.executemany(
            "INSERT INTO waiting (harness, source, session_id, lookup, root_dir, why, since) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (harness, source) DO UPDATE SET "
            "session_id = excluded.session_id, lookup = excluded.lookup, "
            "root_dir = excluded.root_dir, why = excluded.why", list(add))
        conn.executemany("DELETE FROM waiting WHERE harness = ? AND source = ?",
                         list(cleared))


def has_waiting(conn: sqlite3.Connection, schema: str = "main") -> bool:
    """Whether the store `schema` names (one attached to an index reader, say) holds the
    `waiting` table: a store from before it doesn't until memory next opens it to write."""
    return conn.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type = 'table' "
                        "AND name = 'waiting'").fetchone() is not None


def waiting_sessions(conn: sqlite3.Connection, schema: str = "main") -> int:
    """How many main sessions have a source waiting on a folder; 0 for a store from
    before the table."""
    if not has_waiting(conn, schema):
        return 0
    return conn.execute(f"SELECT count(*) FROM (SELECT DISTINCT harness, session_id "
                        f"FROM {schema}.waiting)").fetchone()[0]


def peek(env: Mapping[str, str] | None = None) -> tuple[Request | None, float | None]:
    """The waiting request and the start of the last unfinished rebuild, read without
    creating the store, migrating it or taking a lock; None for each it can't read."""
    import sqlite3

    from moxi import store

    try:
        conn = store.connect(path(env), create=False, timeout_s=0.25)
    except (store.StoreError, sqlite3.Error):
        return None, None
    try:
        conn.execute("PRAGMA query_only = 1")
        out = []
        for read in (read_request, read_unfinished):
            try:
                out.append(read(conn))
            except sqlite3.Error:
                out.append(None)
        return out[0], out[1]
    finally:
        conn.close()


def peek_removal(env: Mapping[str, str] | None = None) -> float | None:
    """When someone asked for old sessions to be taken out, while that is still to be done
    (`read_removal`), read as `peek` reads; None also where it can't be read."""
    removal = peek_removal_times(env)
    return removal[0] if removal is not None else None


def peek_removal_times(env: Mapping[str, str] | None = None) -> tuple[float, float | None] | None:
    """When a pending removal was asked for and when a child last tried it."""
    import sqlite3

    from moxi import store

    try:
        conn = store.connect(path(env), create=False, timeout_s=0.25)
    except (store.StoreError, sqlite3.Error):
        return None
    try:
        conn.execute("PRAGMA query_only = 1")
        row = conn.execute("SELECT asked, tried FROM removal WHERE one = 1").fetchone()
        return None if row is None else (float(row[0]), row[1])
    except sqlite3.Error:
        return None
    finally:
        conn.close()


# -- a read that leaves the store as it is --------------------------------------------

def read_quietly(read: Callable[[sqlite3.Connection], T],
                 env: Mapping[str, str] | None = None, *, timeout_s: float) -> T | None:
    """`read(conn)` on the store, opened read-only (`moxi.store.connect_read_only`); None,
    with `read` not called, when there is no store, no session table yet, or a store of
    a newer memory. An older store is read as it is and never brought up to date.

    The store and a `-wal` file with changes not folded into it yet keep their bytes.
    SQLite may make a `-shm` file and an empty `-wal` file beside a store in
    write-ahead-log mode, or change the `-shm`, and leave them there. Everything is read
    in one transaction, so a writer that commits meanwhile changes nothing in the answer.

    A lock is waited for `timeout_s`. A store that is locked past it, or is there and
    can't be read, raises (`sqlite3.Error`, `OSError`, `moxi.store.StoreError`, or `Late`
    from a `bounded` block in `read`)."""
    from moxi import store

    where = path(env)
    try:
        os.stat(where)
    except FileNotFoundError:
        return None
    conn = store.connect_read_only(where, timeout_s=timeout_s)
    try:
        conn.execute("BEGIN")
        return _read_current(conn, read)
    finally:
        conn.close()


def _read_current(conn: sqlite3.Connection,
                  read: Callable[[sqlite3.Connection], T]) -> T | None:
    """`read(conn)`, or None for a store with no session table or of a newer memory."""
    if int(conn.execute("PRAGMA user_version").fetchone()[0]) > len(SCHEMA):
        return None
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                    "AND name = 'sessions'").fetchone() is None:
        return None
    return read(conn)


def attach(conn: sqlite3.Connection, alias: str = "state",
           env: Mapping[str, str] | None = None) -> bool:
    """Attach the state store to `conn` (an index reader) as `alias`, so a query can read
    the session table beside the rows. Returns False, attaching nothing, when there is no
    state store yet. Set `PRAGMA query_only` on `conn` to keep the attached store
    read-only; the index reader does."""
    where = path(env)
    if not where.is_file():
        return False
    if not alias.isidentifier():
        raise ValueError(f"{alias!r} is not a plain name")
    conn.execute(f"ATTACH DATABASE ? AS {alias}", (os.fspath(where),))
    return True


__all__ = ["STATE_DB", "SCHEMA", "KINDS", "PROMPT_NOTE_KEEP_S", "Late", "PromptNote",
           "Entry", "Request", "path", "connect", "bounded", "write_prompt_note",
           "write_entry", "clear_entry", "read_entry", "ask", "read_request",
           "take_request", "peek", "write_unfinished", "clear_unfinished",
           "read_unfinished", "read_quietly", "attach", "Waiting", "read_waiting",
           "write_waiting", "has_waiting", "waiting_sessions", "FirstSetup",
           "read_first_setup", "write_moment", "ask_removal", "join_removal",
           "begin_removal", "finish_removal", "read_removal", "clear_removal",
           "is_removal_tried", "peek_removal"]
