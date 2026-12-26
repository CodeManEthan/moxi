"""The index: its schema, its generation files, and the locks that keep readers safe.

The index is derived: it can be deleted and rebuilt from the transcripts, and holds
nothing they can't give back. It lives in the `index` folder of memory's cache directory
(a store the announcement declares rebuildable, so an uninstall's purge removes it) as a
series of generation files, `index-<n>.db`, each with a lock file `index-<n>.lock`
beside it. A small pointer file, `index.current`, names the current generation and is replaced in one
step (`moxi.files.atomic_write`). No file is ever renamed over, or removed from under, a
database a process may hold open.

Readers (search, status) call `open_read()`. It reads the pointer, holds the generation's
lock file shared (`moxi.files.shared_lock`), and opens the generation without creating
it, read-only. It holds the lock until it closes. When the generation is gone, removed
between the pointer read and the open, it reads the pointer once more. A reader never
takes the writer lock, even for a moment.

A pointer can be lost while the index is still there: the file is missing, holds other
text, or names a generation whose file is gone. `current` then answers the one generation
whose file is there, so readers go on and the next writer points at it again. Where more
than one is there, nobody can tell which was in use, and `current` raises `PointerLost`:
nothing is read, written or removed until the pointer names one of them.

Writers (the ingest child, the rebuild) work inside `writer()`, which holds the writer
lock (`moxi.files.lock` on `writer.lock` in memory's state directory) for the length of
the block. A child that finds it held gets `WriterBusy` and exits (what it was asked to
do waits in the state store when someone asked for it; see `moxi_memory.ingest`). On
entry the writer tidies:

- it clears a rebuild entry whose rebuild lock is free (a crashed rebuild's), and records
  that rebuild's start as unfinished, for the doctor; it leaves a waiting request alone;
- it points at the generation in use again when the pointer was lost, and makes its lock
  file again when that is missing;
- it removes the file of a generation past the pointer, which a crashed rebuild left
  half built;
- it removes each generation older than the current one whose lock file it can take
  exclusively without waiting; one a reader still holds is left for the next child. The
  lock file goes last, once its lock is let go, since Windows refuses to remove an open
  file; one that a reader has open there is left for the next child too;
- on a machine with no generation's file it makes `index-1.db` and points at it before
  anything is read, so a search during the first full read finds a filling index, not a
  missing one.

A memory snapshot's copy of the index (`moxi_memory.snapshot_index`) is a generation
whose `meta` holds `SNAPSHOT_AT_KEY`, the moment it was cut at. No writer writes one:
`Writer.connect` and `Writer.new_generation` raise `SnapshotIndex` before the schema step,
so an ingest or a rebuild pointed at a snapshot changes nothing in it.

A rebuild holds the writer lock for its whole run, and inside it `Writer.rebuilding()`,
which takes `rebuild.lock` in the state directory (exclusive, waiting out any reader's
moment on it) and writes the rebuild entry. A rebuild is running exactly while that
lock is held, so `rebuild_running()` asks `moxi.files.lock_held`, which holds the file
for an instant only: held means a rebuild is running, and the entry says since when; free
means none is, whatever the entry says. The entry's process id is shown
for information only. The rebuild builds its file with `Writer.new_generation()` and
ends with `Writer.switch()`.

Every generation stems the same way: the tokenizer `TOKENIZER`, shared by the text and
the query, with no extra token characters. Changing it means a rebuild.
"""

from __future__ import annotations

import errno
import math
import os
import re
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

TYPE_CHECKING = False
if TYPE_CHECKING:
    import sqlite3

#: The folder in memory's cache directory that holds the generations, their locks and the
#: pointer.
INDEX_DIR = "index"
#: The pointer file's name in the index folder.
POINTER = "index.current"
#: The writer lock's file name in memory's state directory.
WRITER_LOCK = "writer.lock"
#: The rebuild lock's file name in memory's state directory.
REBUILD_LOCK = "rebuild.lock"
#: The tokenizer every generation's text tables use, and so every query.
TOKENIZER = "porter unicode61 remove_diacritics 2"
#: The `meta` key that says which secrets `redact` stored a generation's rows.
REDACT_VERSION_KEY = "redact_version"
#: The `meta` key a memory snapshot's index holds: the moment it was cut at, in seconds
#: since the epoch. A writer refuses a generation that holds it.
SNAPSHOT_AT_KEY = "snapshot_at"
#: The `meta` key, `1`, that says a generation's rows were made under the rule that keeps
#: delivered messages (`rows.DELIVERED_WRITERS`). A generation without it holds none for
#: the sessions it read before memory kept them.
DELIVERED_KEY = "keeps_delivered"
#: How long a reader waits for a generation's shared lock. Only a child removing that
#: generation holds it exclusively, for the moment the removal takes.
READ_LOCK_WAIT = 2.0
#: How long a rebuild waits for the rebuild lock, which a reader holds only for the
#: moment its test takes.
REBUILD_LOCK_WAIT = 10.0

_GENERATION = re.compile(r"index-([1-9][0-9]{0,17})\.(db|lock)")
_POINTER_TEXT = re.compile(r"index-([1-9][0-9]{0,17})\.db")
#: The files SQLite may keep beside a database.
_DB_SUFFIXES = ("", "-wal", "-shm", "-journal")

#: Each generation's schema, one migration step per entry (`moxi.store.migrate`).
#:
#: `rows` holds tier 1 and subagent rows. `session_id` is always the main session's id,
#: so a subagent's rows take their main session's label and launch kind; `agent_id` is
#: the subagent's own session id, and is NULL on a main session's row. `kind` is the
#: row's kind (a message's role, or a tool call). `key` names the one record the row
#: came from. `time` is seconds since the epoch.
#:
#: Step 2 adds `writer`: who the record's harness says wrote it, as sessions' `writer`
#: names it (`person`, `model`, `unknown`, or the kind of a message sessions doesn't
#: mark injected). A row stored before the step has none (NULL) until a rebuild reads
#: it again; `rows_no_writer` finds those rows without a scan.
#:
#: Step 3 adds `held_in` to `rows` and `tails`: the kind of root (`live`, `cowork`,
#: `cloud`, `uploaded`, `archive`) the row's session was read from (NULL on rows stored
#: before the step, read as `live`).
#:
#: Step 4 adds `sources_by_session` and `rows_by_agent`, so a lookup of one session id
#: (`references`) finds a source's or a subagent's id without scanning a table.
#:
#: Step 5 adds `typed`: the prompts a person typed, each a `rows` row of kind `user` and
#: writer `person` in a main session (no `agent_id`), under that row's id, with its
#: harness, session, time and text. The step fills it from the stored rows, reading
#: `rows` once; triggers on `rows` keep it in step with every insert, change and delete,
#: a change that makes a row start or stop being a typed one included, so ingest, a
#: rebuild, an import and a snapshot's cut write nothing of their own to it. It has no
#: full-text index: `moxi_memory.typed` reads it.
#:
#: `tails` holds tier 2: the end of each main-session tool result, one row per record
#: under that record's key, with whether the tool failed.
#:
#: `sources` holds each source's read cursor and reuse keys, so a cursor goes when the
#: index goes. `secret_calls` holds the call ids of each source's secret-path calls, whose
#: results give no tail. `meta` holds the schema version, the tokenizer, whether the first full
#: read has finished (`first_read`, "0" or "1"), which secrets `redact` stored the rows
#: (`redact_version`, written when the generation is made; one without it counts as 1),
#: and whatever else a writer records.
SCHEMA = (
    f"""
    CREATE TABLE rows (
        id INTEGER PRIMARY KEY,
        key TEXT NOT NULL UNIQUE,
        harness TEXT NOT NULL,
        session_id TEXT NOT NULL,
        agent_id TEXT,
        label TEXT,
        time REAL,
        turn_id TEXT,
        kind TEXT NOT NULL,
        text TEXT NOT NULL
    );
    CREATE INDEX rows_by_session ON rows (harness, session_id);
    CREATE INDEX rows_by_time ON rows (time);
    CREATE VIRTUAL TABLE rows_fts USING fts5(
        text, content = 'rows', content_rowid = 'id', tokenize = '{TOKENIZER}');
    CREATE TRIGGER rows_ai AFTER INSERT ON rows BEGIN
        INSERT INTO rows_fts (rowid, text) VALUES (new.id, new.text);
    END;
    CREATE TRIGGER rows_ad AFTER DELETE ON rows BEGIN
        INSERT INTO rows_fts (rows_fts, rowid, text) VALUES ('delete', old.id, old.text);
    END;
    CREATE TRIGGER rows_au AFTER UPDATE ON rows BEGIN
        INSERT INTO rows_fts (rows_fts, rowid, text) VALUES ('delete', old.id, old.text);
        INSERT INTO rows_fts (rowid, text) VALUES (new.id, new.text);
    END;
    CREATE TABLE tails (
        id INTEGER PRIMARY KEY,
        key TEXT NOT NULL UNIQUE,
        harness TEXT NOT NULL,
        session_id TEXT NOT NULL,
        label TEXT,
        time REAL,
        turn_id TEXT,
        failed INTEGER NOT NULL DEFAULT 0,
        text TEXT NOT NULL
    );
    CREATE INDEX tails_by_session ON tails (harness, session_id);
    CREATE INDEX tails_by_time ON tails (time);
    CREATE VIRTUAL TABLE tails_fts USING fts5(
        text, content = 'tails', content_rowid = 'id', tokenize = '{TOKENIZER}');
    CREATE TRIGGER tails_ai AFTER INSERT ON tails BEGIN
        INSERT INTO tails_fts (rowid, text) VALUES (new.id, new.text);
    END;
    CREATE TRIGGER tails_ad AFTER DELETE ON tails BEGIN
        INSERT INTO tails_fts (tails_fts, rowid, text) VALUES ('delete', old.id, old.text);
    END;
    CREATE TRIGGER tails_au AFTER UPDATE ON tails BEGIN
        INSERT INTO tails_fts (tails_fts, rowid, text) VALUES ('delete', old.id, old.text);
        INSERT INTO tails_fts (rowid, text) VALUES (new.id, new.text);
    END;
    CREATE TABLE sources (
        harness TEXT NOT NULL,
        source TEXT NOT NULL,
        session_id TEXT,
        cursor TEXT,
        reuse TEXT,
        read REAL,
        PRIMARY KEY (harness, source)
    );
    CREATE TABLE secret_calls (
        harness TEXT NOT NULL,
        source TEXT NOT NULL,
        call_id TEXT NOT NULL,
        PRIMARY KEY (harness, source, call_id)
    ) WITHOUT ROWID;
    CREATE TABLE meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    INSERT INTO meta (key, value) VALUES ('schema', '1'), ('tokenizer', '{TOKENIZER}'),
        ('first_read', '0');
    """,
    """
    ALTER TABLE rows ADD COLUMN writer TEXT;
    CREATE INDEX rows_no_writer ON rows (id) WHERE writer IS NULL;
    UPDATE meta SET value = '2' WHERE key = 'schema';
    """,
    """
    ALTER TABLE rows ADD COLUMN held_in TEXT;
    ALTER TABLE tails ADD COLUMN held_in TEXT;
    UPDATE meta SET value = '3' WHERE key = 'schema';
    """,
    """
    CREATE INDEX sources_by_session ON sources (session_id);
    CREATE INDEX rows_by_agent ON rows (agent_id) WHERE agent_id IS NOT NULL;
    UPDATE meta SET value = '4' WHERE key = 'schema';
    """,
    """
    CREATE TABLE typed (
        id INTEGER PRIMARY KEY,
        harness TEXT NOT NULL,
        session_id TEXT NOT NULL,
        time REAL,
        text TEXT NOT NULL
    );
    INSERT INTO typed (id, harness, session_id, time, text)
        SELECT id, harness, session_id, time, text FROM rows
        WHERE kind = 'user' AND writer = 'person' AND agent_id IS NULL;
    CREATE TRIGGER typed_ai AFTER INSERT ON rows
        WHEN new.kind = 'user' AND new.writer = 'person' AND new.agent_id IS NULL BEGIN
        INSERT INTO typed (id, harness, session_id, time, text)
            VALUES (new.id, new.harness, new.session_id, new.time, new.text);
    END;
    CREATE TRIGGER typed_ad AFTER DELETE ON rows BEGIN
        DELETE FROM typed WHERE id = old.id;
    END;
    CREATE TRIGGER typed_au AFTER UPDATE ON rows BEGIN
        DELETE FROM typed WHERE id = old.id;
        INSERT INTO typed (id, harness, session_id, time, text)
            SELECT new.id, new.harness, new.session_id, new.time, new.text
            WHERE new.kind = 'user' AND new.writer = 'person' AND new.agent_id IS NULL;
    END;
    UPDATE meta SET value = '5' WHERE key = 'schema';
    """,
)

#: The schema version whose rows record their writer.
WRITER_SCHEMA = 2
#: The schema version whose rows and tails record their root's `held_in` kind.
HELD_IN_SCHEMA = 3
#: The schema version with the `typed` table of the prompts a person typed.
TYPED_SCHEMA = 5


class IndexMissing(Exception):
    """There is no index to read: no pointer, or a pointer to a generation that isn't
    there."""


class IndexUnreadable(Exception):
    """The index is there but can't be read: a damaged file, one written by a newer
    version of memory, a generation lock that stayed held, or a pointer that can't be
    read now."""


class PointerUnreadable(IndexUnreadable):
    """The pointer is there but can't be read now, so nobody can tell which generation is in
    use: none is read, written or removed, and no rebuild starts until it can be read."""

    def __init__(self, path: Path, why: object):
        super().__init__(f"{path}: {why}. This file names the index in use, so memory "
                         "reads and builds nothing until it can be read")


class PointerLost(PointerUnreadable):
    """The pointer is missing, holds other text or names a generation whose file is gone,
    and more than one generation's file is there: none is read, written or removed until
    the pointer names one of them."""

    def __init__(self, path: Path, why: str, left: list[int]):
        names = ", ".join(f"index-{n}.db" for n in left)
        IndexUnreadable.__init__(
            self, f"{path} {why}, and its folder holds {names}. memory can't tell which one "
                  "was in use, so it reads, builds and removes nothing. Write the name of "
                  "the one to keep into that file; the next ingest removes the others. The "
                  "newest may be a rebuild that stopped halfway")


class StateUnreadable(IndexUnreadable):
    """The index can be read but memory's state store, which holds the session table a
    search reads beside it, can't. A rebuild doesn't repair it: the rebuild opens the
    same store."""


class WriterBusy(Exception):
    """Another child holds the writer lock."""


class SnapshotIndex(Exception):
    """The generation is a memory snapshot's index, cut at a moment: no writer writes
    it."""


class Rebuilding:
    """A rebuild that is running: when it started (seconds since the epoch) and the
    process id it wrote, each None when the entry isn't written yet or can't be read.
    The process id is for information only."""

    __slots__ = ("started", "pid")

    def __init__(self, started: float | None, pid: int | None):
        self.started = started
        self.pid = pid

    def __repr__(self) -> str:
        return f"Rebuilding(started={self.started!r}, pid={self.pid!r})"


# -- places ---------------------------------------------------------------------------

def index_dir(env: Mapping[str, str] | None = None) -> Path:
    """Where the generations, their locks and the pointer live: the `index` folder of
    memory's cache directory."""
    from .settings import cache_dir

    return cache_dir(env) / INDEX_DIR


def db_path(n: int, env: Mapping[str, str] | None = None) -> Path:
    """Generation `n`'s database file."""
    return index_dir(env) / f"index-{n}.db"


def lock_path(n: int, env: Mapping[str, str] | None = None) -> Path:
    """Generation `n`'s lock file."""
    return index_dir(env) / f"index-{n}.lock"


def pointer_path(env: Mapping[str, str] | None = None) -> Path:
    return index_dir(env) / POINTER


def writer_lock_path(env: Mapping[str, str] | None = None) -> Path:
    from .settings import state_dir

    return state_dir(env) / WRITER_LOCK


def rebuild_lock_path(env: Mapping[str, str] | None = None) -> Path:
    from .settings import state_dir

    return state_dir(env) / REBUILD_LOCK


def current(env: Mapping[str, str] | None = None) -> int | None:
    """The generation in use: the one the pointer names, or, when the pointer was lost, the
    only one whose file is there. With no generation's file there, the number the pointer
    names, or None when it names none. Raises `PointerUnreadable` for a pointer or a folder
    that can't be read now, and `PointerLost` when more than one could be the one in use:
    taken for none, either would have a writer remove every generation."""
    for _ in range(2):      # a switch between the two looks leaves the first one stale
        named, why = _named(env)
        if named is not None and db_path(named, env).is_file():
            return named
        left = _with_file(env)
        if len(left) < 2:
            return left[0] if left else named
    raise PointerLost(pointer_path(env), why, left)


def _named(env) -> tuple[int | None, str]:
    """The generation the pointer names, or None, and what is wrong with a pointer that
    names no file: words that follow its path."""
    path = pointer_path(env)
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except (FileNotFoundError, NotADirectoryError):
        return None, "is missing"
    except OSError as exc:
        raise PointerUnreadable(path, exc.strerror or exc) from None
    match = _POINTER_TEXT.fullmatch(text)
    if match is None:
        return None, "names no index"
    return int(match.group(1)), f"names {text}, which is gone"


def _with_file(env) -> list[int]:
    """Each generation whose database file is there, in order. Raises `PointerUnreadable`
    when the folder can't be listed now."""
    try:
        os.listdir(index_dir(env))
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError as exc:
        raise PointerUnreadable(pointer_path(env), "its folder can't be listed "
                                f"({exc.strerror or exc})") from None
    return [n for n in generations(env) if db_path(n, env).is_file()]


def pointer_fault(env: Mapping[str, str] | None = None) -> str | None:
    """Why no read or rebuild can start, when the pointer can't be read now or was lost with
    more than one generation there; None when one can."""
    try:
        current(env)
    except PointerUnreadable as exc:
        return str(exc)
    return None


def generations(env: Mapping[str, str] | None = None) -> list[int]:
    """Every generation number with a database or lock file on disk, in order."""
    try:
        names = os.listdir(index_dir(env))
    except OSError:
        return []
    found = set()
    for name in names:
        base = name
        for suffix in _DB_SUFFIXES[1:]:
            base = base.removesuffix(suffix)
        if match := _GENERATION.fullmatch(base):
            found.add(int(match.group(1)))
    return sorted(found)


# -- meta -----------------------------------------------------------------------------

def meta_get(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    """A generation's meta value, or `default`."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return default if row is None else row[0]


def meta_set(conn: sqlite3.Connection, key: str, value: object) -> None:
    """Set a generation's meta value (stored as text)."""
    conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) "
                 "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, str(value)))


def stored_redact_version(conn: sqlite3.Connection) -> int:
    """Which secrets `redact` stored a generation's rows: its `redact_version`, or 1 for
    a generation without one (made before memory recorded it)."""
    value = meta_get(conn, REDACT_VERSION_KEY)
    try:
        return int(value) if value is not None else 1
    except ValueError:
        return 1


def keeps_delivered(conn: sqlite3.Connection) -> bool:
    """Whether a generation's rows were made under the rule that keeps delivered
    messages: its `meta` holds `DELIVERED_KEY`."""
    return meta_get(conn, DELIVERED_KEY) == "1"


def schema_version(conn: sqlite3.Connection) -> int:
    """A generation's schema version: how many steps of `SCHEMA` it has run."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def has_writer(conn: sqlite3.Connection) -> bool:
    """Whether a generation's `rows` table has the `writer` column: its schema is at
    `WRITER_SCHEMA` or past it."""
    return any(column[1] == "writer" for column in
               conn.execute("PRAGMA table_info(rows)"))


def has_held_in(conn: sqlite3.Connection) -> bool:
    """Whether a generation's `rows` and `tails` tables have the `held_in` column: its
    schema is at `HELD_IN_SCHEMA` or past it."""
    return any(column[1] == "held_in" for column in
               conn.execute("PRAGMA table_info(rows)"))


def rows_without_writer(conn: sqlite3.Connection) -> int | None:
    """How many rows of a generation record no writer, or None for a generation at a
    schema before the column (none of its rows does)."""
    if not has_writer(conn):
        return None
    return int(conn.execute("SELECT count(*) FROM rows INDEXED BY rows_no_writer "
                            "WHERE writer IS NULL").fetchone()[0])


# -- readers --------------------------------------------------------------------------

class Reader:
    """An open generation, read-only, with its shared lock held until `close`."""

    __slots__ = ("conn", "generation", "path", "_held", "_env")

    def __init__(self, conn, generation: int, path: Path, held, env):
        self.conn = conn
        self.generation = generation
        self.path = path
        self._held = held
        self._env = env

    def attach_state(self, alias: str = "state") -> bool:
        """Attach memory's state store (the session table) to this reader's connection
        as `alias`, read-only. False when there is no state store yet."""
        from . import state

        return state.attach(self.conn, alias, self._env)

    def close(self) -> None:
        conn, held = self.conn, self._held
        self.conn, self._held = None, None
        try:
            if conn is not None:
                conn.close()
        finally:
            if held is not None:
                _let_go(held)

    def __enter__(self) -> Reader:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def open_read(env: Mapping[str, str] | None = None, *,
              lock_wait: float = READ_LOCK_WAIT, read_only: bool = False,
              deadline: float | None = None) -> Reader:
    """Open the current generation to read. Use it as a context manager, or `close` it.

    The connection refuses writes either way. With `read_only` it is opened with SQLite's
    `mode=ro` as well, so its close never checkpoints a pending write-ahead log into the
    file or removes the log, and the generation's files are left byte for byte as found.

    Each wait, for the generation's lock and for SQLite's busy handler, lasts `lock_wait`
    seconds. With `deadline`, a `time.monotonic()` value, the waits share it instead:
    each lasts what is left of it, worked out anew before the wait (the lock, the second
    try's lock, and SQLite at the open), and the connection's busy handler is left set
    to what was left when the open ended.

    Raises `IndexMissing` when there is no generation, or when the one in use is gone at
    the second reading too, and `IndexUnreadable` when nobody can tell which one is in use
    (`current`), the file can't be read as an index or its lock stayed held past the wait.
    """
    import sqlite3

    from moxi import store

    from . import settings

    def wait_s() -> float:
        if deadline is None:
            return lock_wait
        return max(0.0, deadline - time.monotonic())

    seen = None
    for _ in range(2):
        n = current(env)
        if n is None:
            raise IndexMissing(f"no index in {index_dir(env)}")
        seen = n
        held = _hold(n, env, wait_s())
        if held is None:
            continue
        path = db_path(n, env)
        try:
            conn = (store.connect_read_only(path, timeout_s=wait_s()) if read_only
                    else store.connect(path, create=False, timeout_s=wait_s()))
        except store.StoreError:
            _let_go(held)
            continue
        except sqlite3.Error as exc:
            _let_go(held)
            raise IndexUnreadable(f"{path}: {exc}") from None
        try:
            if deadline is not None:
                set_busy_wait(conn, wait_s())
            conn.execute("PRAGMA query_only = 1")
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > len(SCHEMA):
                raise IndexUnreadable(f"{path} was written by a newer version of "
                                      f"{settings.MODULE} (schema {version})")
            if _named(env)[0] is None and _is_unfinished_first(conn):
                # a writer is making the first one now, or was killed at it
                raise IndexMissing(f"no index in {index_dir(env)}")
            if version < 1:
                raise IndexUnreadable(f"{path} holds no index")
            conn.execute("SELECT 1 FROM meta LIMIT 1").fetchall()
        except sqlite3.Error as exc:
            conn.close()
            _let_go(held)
            raise IndexUnreadable(f"{path}: {exc}") from None
        except BaseException:
            conn.close()
            _let_go(held)
            raise
        return Reader(conn, n, path, held, env)
    raise IndexMissing(f"generation {seen} named by {pointer_path(env)} is gone")


def set_busy_wait(conn: sqlite3.Connection, wait_s: float) -> None:
    """Have SQLite's busy handler on `conn` wait `wait_s` seconds, rounded up to the
    next millisecond, so a busy error comes no earlier than the wait's end."""
    conn.execute(f"PRAGMA busy_timeout = {math.ceil(max(0.0, wait_s) * 1000)}")


@contextmanager
def hold_shared(n: int, env: Mapping[str, str] | None = None, *,
                wait_s: float = READ_LOCK_WAIT) -> Iterator[bool]:
    """Hold generation `n`'s shared lock for the block, as a reader does, so no writer
    removes it. Yields False, holding nothing, when the generation is gone. Raises
    `IndexUnreadable` when the lock stays held exclusively past `wait_s` seconds."""
    held = _hold(n, env, wait_s)
    if held is not None and not db_path(n, env).is_file():  # its lock file goes last
        _let_go(held)
        held = None
    try:
        yield held is not None
    finally:
        if held is not None:
            _let_go(held)


def _hold(n: int, env, wait: float):
    """A held `moxi.files.shared_lock` on generation `n`'s lock file, for the caller to
    leave, or None when the file is gone (it was removed with its generation). Raises
    `IndexUnreadable` when the lock stays held exclusively past `wait` seconds."""
    from moxi import files

    path = lock_path(n, env)
    held = files.shared_lock(path, timeout_s=wait)
    try:
        held.__enter__()
    except FileNotFoundError:
        return None
    except files.LockTimeout:
        raise IndexUnreadable(f"{path} stayed locked for {wait:g} s") from None
    return held


def _let_go(held) -> None:
    held.__exit__(None, None, None)


def rebuild_running(env: Mapping[str, str] | None = None) -> Rebuilding | None:
    """The rebuild that is running, or None.

    It asks `moxi.files.lock_held` about the rebuild lock: held means a rebuild runs, and
    the entry gives its start time; free means none does, whatever the entry says. It
    never takes the writer lock.
    """
    from moxi import files

    if not files.lock_held(rebuild_lock_path(env)):
        return None
    entry = _read_entry(env)
    return Rebuilding(entry.started if entry else None, entry.pid if entry else None)


def _read_entry(env):
    """The rebuild entry, or None when the store or the row isn't there or the store is
    busy. Opens the store without creating it."""
    import sqlite3

    from moxi import store

    from . import state

    try:
        conn = store.connect(state.path(env), create=False, timeout_s=0.25)
    except (store.StoreError, sqlite3.Error):
        return None
    try:
        conn.execute("PRAGMA query_only = 1")
        return state.read_entry(conn)
    except sqlite3.Error:
        return None
    finally:
        conn.close()


# -- writers --------------------------------------------------------------------------

class Writer:
    """The writer lock's holder. `generation` is the current generation after the tidy
    on entry; `connect()` opens it to write."""

    def __init__(self, env: Mapping[str, str] | None):
        self.env = env
        self.generation: int = 0
        self.made_first = False

    # The writes.

    def connect(self, *, timeout: float = 5.0) -> sqlite3.Connection:
        """Open the current generation to write, its schema brought up to date."""
        return self._open(self.generation, create=False, timeout=timeout)

    def new_generation(self, *, timeout: float = 5.0) -> tuple[int, sqlite3.Connection]:
        """Make the next generation's file, empty but for its schema, and open it to
        write. The pointer still names the current one until `switch`."""
        if self.generation:
            self._refuse_snapshot(self.generation, timeout=timeout)
        n = max([self.generation, *generations(self.env)]) + 1
        self._make_lock(n)
        return n, self._open(n, create=True, timeout=timeout)

    def switch(self, n: int) -> list[int]:
        """Point `index.current` at generation `n` in one step, then remove each older
        generation no reader holds. Returns the generations removed."""
        if not db_path(n, self.env).is_file():
            raise FileNotFoundError(errno.ENOENT, "no such generation", str(db_path(n, self.env)))
        self._point_at(n)
        self.generation = n
        return self.remove_old()

    def _point_at(self, n: int) -> None:
        from moxi import files

        files.atomic_write(pointer_path(self.env), f"index-{n}.db\n", mode=0o600)

    def remove_old(self) -> list[int]:
        """Remove each generation other than the current one whose lock this child takes
        exclusively without waiting. Returns the ones removed; one a reader holds is left
        for the next child."""
        return [n for n in generations(self.env)
                if n != self.generation and _remove(n, self.env)]

    @contextmanager
    def rebuilding(self, *, wait: float = REBUILD_LOCK_WAIT) -> Iterator[float]:
        """Hold the rebuild lock for the block, with the rebuild entry written, and yield
        the rebuild's start time. The entry is cleared when the block ends; a crash
        leaves it, and the lock is freed with the process."""
        from moxi import files

        from . import state

        with files.lock(rebuild_lock_path(self.env), timeout_s=wait):
            started = time.time()
            conn = state.connect(self.env)
            try:
                state.write_entry(conn, started)
                try:
                    yield started
                finally:
                    state.clear_entry(conn)
            finally:
                conn.close()

    # The tidy on entry.

    def _tidy(self) -> None:
        self._clear_stale_entry()
        n = current(self.env)
        if n is None or not db_path(n, self.env).is_file():
            # No generation's file: whatever is on disk is left over. The new one takes a
            # number past every one seen, so no reader can mistake one for the other.
            seen = generations(self.env)
            for old in seen:
                _remove(old, self.env)
            first = max([n or 0, *seen, *generations(self.env)]) + 1
            self._make_lock(first)
            conn = self._open(first, create=True, timeout=5.0)
            conn.close()
            self.switch(first)
            self.made_first = True
            return
        if not lock_path(n, self.env).is_file():
            self._make_lock(n)
        if _named(self.env)[0] != n:
            if self._was_cut_off(n):
                self._open(n, create=True, timeout=5.0).close()
                self.made_first = True
            self._point_at(n)
        self.generation = n
        for half_built in (m for m in generations(self.env) if m > n):
            _remove(half_built, self.env)
        self.remove_old()

    def _was_cut_off(self, n: int) -> bool:
        """Whether generation `n`, which no pointer names, is a first one whose making was
        cut off. False for a file that can't be read as a database."""
        import sqlite3

        from moxi import store

        try:
            conn = store.connect_read_only(db_path(n, self.env))
        except (store.StoreError, sqlite3.Error):
            return False
        try:
            return _is_unfinished_first(conn)
        except sqlite3.Error:
            return False
        finally:
            conn.close()

    def _clear_stale_entry(self) -> None:
        import sqlite3

        from moxi import store

        from . import state

        if not state.path(self.env).is_file() or rebuild_running(self.env) is not None:
            return
        try:
            conn = store.connect(state.path(self.env), create=False)
        except (store.StoreError, sqlite3.Error):
            return
        try:
            entry = state.read_entry(conn) if _has_table(conn, "rebuild") else None
            if entry is not None:
                # The rebuild was killed: say so for the doctor. Its request was cleared
                # when it took it, so nothing runs it again. A request written while it
                # ran is left waiting, for this child to start when it frees the lock.
                with store.transaction(conn):
                    if _has_table(conn, "unfinished"):
                        state.write_unfinished(conn, entry.started)
                    state.clear_entry(conn)
        finally:
            conn.close()

    def _make_lock(self, n: int) -> None:
        """Create generation `n`'s lock file before its database, so a reader that finds
        the database always finds its lock."""
        from moxi import files

        with files.lock(lock_path(n, self.env), timeout_s=0):
            pass

    def _refuse_snapshot(self, n: int, *, timeout: float) -> None:
        """Raise `SnapshotIndex` when generation `n` is a memory snapshot's index. It is
        read through a read-only connection, with no schema step, so a generation that
        isn't there, can't be read or was written by a newer memory raises nothing and
        is left as it is."""
        import sqlite3

        from moxi import store

        try:
            conn = store.connect_read_only(db_path(n, self.env), timeout_s=timeout)
        except (store.StoreError, sqlite3.Error):
            return
        try:
            at = meta_get(conn, SNAPSHOT_AT_KEY) if _has_table(conn, "meta") else None
        except sqlite3.Error:
            return
        finally:
            conn.close()
        if at is not None:
            raise SnapshotIndex(_snapshot_said(db_path(n, self.env), at))

    def _open(self, n: int, *, create: bool, timeout: float) -> sqlite3.Connection:
        from moxi import store

        conn = store.connect(db_path(n, self.env), create=create, timeout_s=timeout)
        try:
            if not create and _has_table(conn, "meta") and (
                    at := meta_get(conn, SNAPSHOT_AT_KEY)) is not None:
                raise SnapshotIndex(_snapshot_said(db_path(n, self.env), at))
            store.migrate(conn, SCHEMA)
            if create and meta_get(conn, REDACT_VERSION_KEY) is None:
                from .rows import redact_version

                meta_set(conn, DELIVERED_KEY, 1)
                meta_set(conn, REDACT_VERSION_KEY, redact_version())     # last: made whole
        except BaseException:
            conn.close()
            raise
        return conn


@contextmanager
def writer(env: Mapping[str, str] | None = None, *, wait: float = 0) -> Iterator[Writer]:
    """Hold the writer lock for the block and yield a `Writer`, after the tidy.

    `wait=0` tries once: a held lock raises `WriterBusy` at once, and the child exits.
    Raises `PointerUnreadable`, with nothing removed, when nobody can tell now which
    generation is in use (`current`).
    """
    from moxi import files

    held = files.lock(writer_lock_path(env), timeout_s=wait)
    try:
        held.__enter__()
    except files.LockTimeout as exc:
        raise WriterBusy(str(exc)) from None
    try:
        w = Writer(env)
        w._tidy()
        yield w
    finally:
        held.__exit__(None, None, None)


def _remove(n: int, env) -> bool:
    """Remove generation `n`'s files if its lock can be taken exclusively at once, the
    lock file last, after its lock is let go: Windows removes no file a process has open.
    One a reader has open there at that moment is left, and `generations` lists the
    number by it until a later child's removal takes it. So is a generation whose files a
    program that takes no lock of memory's has open there."""
    from moxi import files

    lock = lock_path(n, env)
    try:
        with files.lock(lock, timeout_s=0):
            db = db_path(n, env)
            for suffix in _DB_SUFFIXES:
                Path(f"{db}{suffix}").unlink(missing_ok=True)
    except files.LockTimeout:
        return False
    except PermissionError:
        if os.name != "nt":
            raise
        return False
    try:
        lock.unlink(missing_ok=True)
    except PermissionError:
        if os.name != "nt":
            raise
    return True


def _snapshot_said(path: Path, at: str) -> str:
    return f"{path} is a memory snapshot's index, cut at {_shown(at)}: nothing writes it"


def _shown(at: str) -> str:
    from .clock import show

    try:
        return show(float(at))
    except ValueError:
        return at


def _is_unfinished_first(conn) -> bool:
    """Whether a generation reads as one still being made: it has no schema step yet, or it
    is empty and doesn't say which secrets `redact` it is made under. One that an older
    memory made and nothing was read into reads the same, so ask this only of one that no
    pointer names."""
    if schema_version(conn) < 1:
        return True
    return (_has_table(conn, "meta") and _has_table(conn, "sources")
            and meta_get(conn, REDACT_VERSION_KEY) is None
            and conn.execute("SELECT 1 FROM rows LIMIT 1").fetchone() is None
            and conn.execute("SELECT 1 FROM sources LIMIT 1").fetchone() is None)


def _has_table(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (name,)).fetchone() is not None


__all__ = ["INDEX_DIR", "POINTER", "WRITER_LOCK", "REBUILD_LOCK", "TOKENIZER", "SCHEMA",
           "IndexMissing",
           "IndexUnreadable", "PointerUnreadable", "PointerLost", "StateUnreadable", "WriterBusy",
           "SnapshotIndex", "pointer_fault",
           "SNAPSHOT_AT_KEY", "Rebuilding", "Reader", "hold_shared",
           "Writer", "index_dir",
           "db_path", "lock_path", "pointer_path", "writer_lock_path", "rebuild_lock_path",
           "current", "generations", "meta_get", "meta_set", "stored_redact_version",
           "DELIVERED_KEY", "keeps_delivered",
           "WRITER_SCHEMA", "HELD_IN_SCHEMA", "TYPED_SCHEMA", "schema_version", "has_writer",
           "has_held_in",
           "rows_without_writer",
           "REDACT_VERSION_KEY", "open_read",
           "set_busy_wait",
           "rebuild_running", "writer"]
