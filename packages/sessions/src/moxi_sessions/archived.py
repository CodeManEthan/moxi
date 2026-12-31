"""The private, rebuildable index of sessions found in configured archive folders.

A reader uses only this machine's database. The walk owns all archive I/O. File records
keep enough to reuse a read, including the rollouts a walk excludes from the session list.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence, Set
from contextlib import closing, contextmanager
from dataclasses import astuple, dataclass, field, fields, replace
from pathlib import Path

from moxi import store
from moxi.paths import Layout

from . import source
from .shape import CLAUDE, CODEX
from .source import ARCHIVE

STORE_NAME = "archived.db"
SCHEMA = 2
STALE_S = 15 * 60
RETRY_S = 60
HUNG_S = 2 * 60
_WAIT_S = 0.1

MAIN = "main"
COMPRESSED = "compressed"
PULLED = "pulled"
SPAWNED = "spawned"

_SCHEMA = (
    """
    CREATE TABLE folders (
        harness TEXT NOT NULL,
        root TEXT NOT NULL,
        position INTEGER NOT NULL,
        finished_at REAL,
        progress_at REAL,
        failed_at REAL,
        reason TEXT,
        read_count INTEGER NOT NULL DEFAULT 0,
        walk_id TEXT,
        unreadable_count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (harness, root)
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE files (
        harness TEXT NOT NULL,
        root TEXT NOT NULL,
        path TEXT NOT NULL,
        session_id TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        kind TEXT NOT NULL,
        complete INTEGER NOT NULL,
        not_downloaded INTEGER NOT NULL,
        started REAL,
        last_at REAL,
        work_dir TEXT,
        work_dir_exists INTEGER,
        name TEXT,
        model TEXT,
        by_program INTEGER,
        subagents INTEGER,
        parent_id TEXT,
        PRIMARY KEY (harness, root, path),
        FOREIGN KEY (harness, root) REFERENCES folders (harness, root) ON DELETE CASCADE
    ) WITHOUT ROWID
    """,
    """
    CREATE INDEX files_by_session ON files (harness, root, kind, session_id, mtime_ns, path)
    """,
    """
    CREATE VIEW sessions AS
    SELECT * FROM files AS file
    WHERE kind = 'main' AND path = (
        SELECT path FROM files
        WHERE harness = file.harness AND root = file.root
            AND kind = 'main' AND session_id = file.session_id
        ORDER BY mtime_ns DESC, path DESC LIMIT 1
    )
    """,
)


@dataclass(frozen=True)
class ArchiveKey:
    harness: str
    root: str


@dataclass(frozen=True)
class ArchiveState:
    key: ArchiveKey
    finished_at: float | None = None
    progress_at: float | None = None
    failed_at: float | None = None
    reason: str | None = None
    read_count: int = 0
    walk_id: str | None = None
    unreadable_count: int = 0

    def due(self, now: float, *, changed: bool = False) -> bool:
        """Whether a walk is due, if no child is holding the folder's lock."""
        if self.in_progress(now):
            return False
        if changed:
            return True
        if self.failed_at is not None:
            return not 0 <= now - self.failed_at < RETRY_S
        return (self.walk_id is not None or self.finished_at is None
                or not 0 <= now - self.finished_at < STALE_S)

    def in_progress(self, now: float) -> bool:
        return (self.walk_id is not None and self.progress_at is not None
                and 0 <= now - self.progress_at < HUNG_S)

    def status(self, now: float) -> tuple[str, str | None]:
        """The folder's state and, where it is offline, the reason."""
        if self.walk_id is not None:
            if self.in_progress(now):
                return "reading", None
            return "offline", "the walk stopped making progress"
        if self.reason is not None:
            return "offline", self.reason
        return ("ready" if self.finished_at is not None else "reading"), None


@dataclass(frozen=True)
class FileRecord:
    path: str
    session_id: str
    size: int
    mtime_ns: int
    kind: str = MAIN
    complete: bool = False
    not_downloaded: bool = False
    started: float | None = None
    last_at: float | None = None
    work_dir: str | None = None
    work_dir_exists: bool | None = None
    name: str | None = None
    model: str | None = None
    by_program: bool | None = None
    subagents: int | None = None
    parent_id: str | None = None

    @property
    def at(self) -> float:
        """The time shown, from the session itself where possible."""
        if self.last_at is not None:
            return self.last_at
        if self.started is not None:
            return self.started
        return self.mtime_ns / 1_000_000_000


@dataclass(frozen=True)
class Session:
    key: ArchiveKey
    file: FileRecord


@dataclass(frozen=True)
class Snapshot:
    archives: tuple[ArchiveState, ...] = ()
    rows: tuple[Session, ...] = ()
    compressed: frozenset[tuple[str, str]] = frozenset()


@dataclass(frozen=True)
class Page:
    archives: tuple[ArchiveState, ...]
    rows: tuple[Session, ...] = ()
    count: int = 0
    oldest: float | None = None
    compressed: int = 0
    program: int = 0
    has_more: bool = False
    # The main sessions of both kinds under the filters, by the folder that gives them.
    held: Mapping[ArchiveKey, int] = field(default_factory=dict)


_ARCHIVE_COLUMNS = (
    "finished_at, progress_at, failed_at, reason, read_count, walk_id, unreadable_count"
)
_FILE_COLUMNS = ", ".join(field.name for field in fields(FileRecord))
_FILE_VALUES = ", ".join("?" for _ in fields(FileRecord))


def path() -> Path:
    return Layout("sessions").state_dir() / STORE_NAME


def configured_archives() -> tuple[ArchiveKey, ...]:
    """Archive folders in shadowing order, or none with a cut list. Reads no archive."""
    if source.configured_cut() is not None:
        return ()
    return tuple(ArchiveKey(harness, str(root.path))
                 for harness in (CLAUDE, CODEX)
                 for root in source.roots(harness) if root.held_in == ARCHIVE)


def _version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def connect() -> sqlite3.Connection:
    """Open for writing, making an empty index when the schema differs."""
    conn = store.connect(path(), timeout_s=_WAIT_S)
    try:
        if _version(conn) != SCHEMA:
            _rebuild(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _rebuild(conn: sqlite3.Connection) -> None:
    # This index is disposable. Replace its contents atomically so a concurrent
    # reader sees a whole schema and concurrent initializers agree on which rows stay.
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        with store.transaction(conn):
            if _version(conn) == SCHEMA:
                return
            objects = conn.execute(
                "SELECT type, name FROM sqlite_master "
                "WHERE type IN ('table', 'view') AND name NOT GLOB 'sqlite_*' "
                "ORDER BY type DESC"
            ).fetchall()
            for kind, name in objects:
                quoted = name.replace('"', '""')
                ddl = "DROP VIEW" if kind == "view" else "DROP TABLE"
                conn.execute(f'{ddl} IF EXISTS "{quoted}"')
            for sql in _SCHEMA:
                conn.execute(sql)
            conn.execute(f"PRAGMA user_version = {SCHEMA}")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


@contextmanager
def _reading(*, require_current: bool = False) -> Iterator[sqlite3.Connection | None]:
    try:
        conn = store.connect_read_only(path(), timeout_s=_WAIT_S)
    except store.StoreError:
        if require_current:
            raise
        yield None
        return
    with closing(conn):
        conn.execute("BEGIN")
        version = _version(conn)
        if require_current:
            if version > SCHEMA:
                raise store.StoreTooNew(str(path()), version, SCHEMA)
            if version < SCHEMA:
                raise store.StoreError("the next walk rebuilds the index for this version of Moxi")
        yield conn if version == SCHEMA else None


def archive_state(conn: sqlite3.Connection, key: ArchiveKey) -> ArchiveState:
    row = conn.execute(f"SELECT {_ARCHIVE_COLUMNS} FROM folders WHERE harness = ? AND root = ?",
                       (key.harness, key.root)).fetchone()
    return ArchiveState(key, *row) if row is not None else ArchiveState(key)


def read_archives(keys: Sequence[ArchiveKey], *,
                  require_current: bool = False) -> tuple[ArchiveState, ...]:
    """Read folder progress without opening transcripts or making a store.

    With `require_current`, report a missing or out-of-date store as a `StoreError`
    and a store from a newer version as a `StoreTooNew`.
    """
    if not keys:
        return ()
    with _reading(require_current=require_current) as conn:
        return tuple(archive_state(conn, key) if conn is not None else ArchiveState(key) for key in keys)


def file_records(conn: sqlite3.Connection, key: ArchiveKey) -> dict[str, FileRecord]:
    return {row[0]: FileRecord(*row) for row in conn.execute(
        f"SELECT {_FILE_COLUMNS} FROM files WHERE harness = ? AND root = ?",
        (key.harness, key.root))}


def read_locations(keys: Sequence[ArchiveKey], session: str
                   ) -> tuple[set[str], set[str]]:
    """Roots with any indexed file, and roots with this id. Opens only the index."""
    populated, known = set(), set()
    with _reading() as conn:
        if conn is not None:
            for key in keys:
                params = (key.harness, key.root)
                if conn.execute("SELECT 1 FROM files WHERE harness = ? AND root = ? LIMIT 1",
                                params).fetchone():
                    populated.add(key.root)
                if conn.execute("SELECT 1 FROM files WHERE harness = ? AND root = ? "
                                "AND session_id = ? LIMIT 1", (*params, session)).fetchone():
                    known.add(key.root)
    return populated, known


def read_snapshot(keys: Sequence[ArchiveKey], *,
                  live: Iterable[tuple[str, str]] = ()) -> Snapshot:
    """Rows and folder progress for the named folders only.

    A live key wins over any archive. Otherwise the first folder holding a session
    wins, including a folder whose last walk failed.
    """
    if not keys:
        return Snapshot()
    seen = set(live)
    rows: list[Session] = []
    compressed: set[tuple[str, str]] = set()
    with _reading() as conn:
        if conn is None:
            return Snapshot(tuple(ArchiveState(key) for key in keys))
        states = tuple(archive_state(conn, key) for key in keys)
        for key in keys:
            params = (key.harness, key.root)
            spawned: Counter[str] = Counter()
            if key.harness == CODEX:
                spawned = _spawned(conn, key)
            for row in conn.execute(
                    f"SELECT {_FILE_COLUMNS} FROM sessions WHERE harness = ? AND root = ?",
                    params):
                record = FileRecord(*row)
                identity = (key.harness, record.session_id)
                if identity not in seen:
                    if key.harness == CODEX:
                        record = replace(record, subagents=spawned[record.session_id])
                    rows.append(Session(key, record))
                    seen.add(identity)
            for (session_id,) in conn.execute(
                    "SELECT DISTINCT session_id FROM files WHERE harness = ? AND root = ? "
                    "AND kind = ?", (*params, COMPRESSED)):
                identity = (key.harness, session_id)
                if identity not in seen:
                    compressed.add(identity)
                    seen.add(identity)
    rows.sort(key=lambda row: (-row.file.at, row.key.harness, row.file.session_id))
    return Snapshot(states, tuple(rows), frozenset(compressed))


def _spawned(conn: sqlite3.Connection, key: ArchiveKey) -> Counter[str]:
    return Counter(dict(conn.execute(
        "SELECT parent_id, COUNT(*) FROM files WHERE harness = ? AND root = ? "
        "AND kind = ? AND parent_id IS NOT NULL GROUP BY parent_id",
        (key.harness, key.root, SPAWNED))))


def read_page(keys: Sequence[ArchiveKey], *, live: Set[tuple[str, str]],
              matches: Callable[..., bool], program: bool,
              after: tuple[int, str, str] | None, limit: int) -> Page:
    """Read the counts and one page together. Choose the winning copy before filtering."""
    if not keys:
        return Page(())
    with _reading() as conn:
        states = tuple(archive_state(conn, key) if conn is not None else ArchiveState(key)
                       for key in keys)
        if conn is None:
            return Page(states)
        conn.create_function("is_live", 2, lambda harness, session: (harness, session) in live)
        conn.create_function("matches", 6, matches)
        # Divide the integer as FileRecord.at does. SQLite casts to REAL first,
        # which can round a file time differently from the cursor we give back.
        conn.create_function("mtime_seconds", 1, lambda mtime_ns: mtime_ns / 1_000_000_000,
                             deterministic=True)
        cursor = ""
        if after is not None:
            conn.create_function("past_cursor", 3, lambda at, harness, session:
                                 (-round(at * 1_000_000_000), harness, session) > after)
            cursor = "AND past_cursor(at, harness, session_id)"
        values = ", ".join("(?, ?, ?)" for _ in keys)
        params = [value for position, key in enumerate(keys)
                  for value in (key.harness, key.root, position)]
        columns = ", ".join(f"shown.{field.name}" for field in fields(FileRecord))
        results = conn.execute(f"""
            WITH roots(harness, root, position) AS (VALUES {values}),
            ranked AS (
                SELECT files.harness, files.root, path,
                    ROW_NUMBER() OVER (
                        PARTITION BY files.harness, session_id
                        ORDER BY position, kind = 'main' DESC, mtime_ns DESC, path DESC
                    ) AS preference
                FROM roots JOIN files USING (harness, root)
                WHERE kind IN ('main', 'compressed') AND NOT is_live(files.harness, session_id)
            ), winners AS (
                SELECT files.*,
                    COALESCE(last_at, started, mtime_seconds(mtime_ns)) AS at,
                    COALESCE(by_program, 0) <> 0 AS program
                FROM ranked JOIN files USING (harness, root, path)
                WHERE preference = 1
            ), eligible AS (
                SELECT * FROM winners
                WHERE kind = 'compressed'
                    OR matches(harness, session_id, at, work_dir, work_dir_exists, name)
            ), stats AS (
                SELECT COUNT(*) FILTER (WHERE kind = 'main' AND program = ?) AS count,
                    MIN(at) FILTER (WHERE kind = 'main' AND program = ?) AS oldest,
                    COUNT(*) FILTER (WHERE kind = 'compressed') AS compressed,
                    COUNT(*) FILTER (WHERE kind = 'main' AND program) AS program,
                    (SELECT json_group_array(json_array(harness, root, held)) FROM (
                        SELECT harness, root, COUNT(*) AS held FROM eligible
                        WHERE kind = 'main' GROUP BY harness, root)) AS held
                FROM eligible
            ), shown AS (
                SELECT * FROM eligible
                WHERE kind = 'main' AND program = ? {cursor}
                ORDER BY at DESC, harness, session_id
                LIMIT ?
            )
            SELECT stats.*, shown.harness, shown.root, {columns}
            FROM stats LEFT JOIN shown ON TRUE
            ORDER BY shown.at DESC, shown.harness, shown.session_id
            """, (*params, program, program, program, limit + 1)).fetchall()
        count, oldest, compressed, program_count, held_json = results[0][:5]
        held = {ArchiveKey(harness, root): n for harness, root, n in json.loads(held_json or "[]")}
        rows = []
        spawned: dict[ArchiveKey, Counter[str]] = {}
        for _, _, _, _, _, harness, root, *file_values in results[:limit]:
            if harness is None:
                break
            key = ArchiveKey(harness, root)
            record = FileRecord(*file_values)
            if harness == CODEX:
                if key not in spawned:
                    spawned[key] = _spawned(conn, key)
                record = replace(record, subagents=spawned[key][record.session_id])
            rows.append(Session(key, record))
    return Page(states, tuple(rows), count, oldest, compressed, program_count,
                has_more=len(results) > limit, held=held)


def sync_archives(keys: Sequence[ArchiveKey]) -> bool:
    """Keep only configured folders in the index. Return whether the set changed."""
    if not keys and not path().exists():
        return False
    wanted = tuple(dict.fromkeys(keys))
    with closing(connect()) as conn, store.transaction(conn):
        held = tuple(ArchiveKey(*row) for row in conn.execute(
            "SELECT harness, root FROM folders ORDER BY position"))
        if held == wanted:
            return False
        conn.executemany("DELETE FROM folders WHERE harness = ? AND root = ?",
                         (astuple(key) for key in set(held).difference(wanted)))
        conn.executemany(
            "INSERT INTO folders (harness, root, position) VALUES (?, ?, ?) "
            "ON CONFLICT (harness, root) DO UPDATE SET position = excluded.position",
            ((key.harness, key.root, position) for position, key in enumerate(wanted)))
    return True


def reserve_walk(conn: sqlite3.Connection, key: ArchiveKey, walk_id: str, now: float) -> bool:
    return conn.execute(
        "UPDATE folders SET walk_id = ?, progress_at = ?, read_count = 0, reason = NULL, "
        "failed_at = NULL WHERE harness = ? AND root = ?",
        (walk_id, now, key.harness, key.root)).rowcount == 1


def write_batch(conn: sqlite3.Connection, key: ArchiveKey, walk_id: str,
                records: Sequence[FileRecord], read_count: int, now: float) -> bool:
    """Keep a batch only while this attempt still owns the folder's row."""
    with store.transaction(conn):
        updated = conn.execute(
            "UPDATE folders SET read_count = ?, progress_at = ? "
            "WHERE harness = ? AND root = ? AND walk_id = ?",
            (read_count, now, key.harness, key.root, walk_id))
        if not updated.rowcount:
            return False
        conn.executemany(
            f"REPLACE INTO files (harness, root, {_FILE_COLUMNS}) VALUES (?, ?, {_FILE_VALUES})",
            ((key.harness, key.root, *astuple(record)) for record in records))
    return True


def finish_walk(conn: sqlite3.Connection, key: ArchiveKey, walk_id: str, *,
                remove: Iterable[str] = (), reason: str | None = None,
                unreadable_count: int = 0) -> None:
    """Finish this attempt and remove only the paths its listing accounted for."""
    now = time.time()
    with store.transaction(conn):
        updated = conn.execute(
            "UPDATE folders SET walk_id = NULL, progress_at = ?, reason = ?, failed_at = ?, "
            "finished_at = COALESCE(?, finished_at), unreadable_count = ? "
            "WHERE harness = ? AND root = ? AND walk_id = ?",
            (now, reason, now if reason is not None else None, now if reason is None else None,
             unreadable_count, key.harness, key.root, walk_id))
        if updated.rowcount:
            conn.executemany("DELETE FROM files WHERE harness = ? AND root = ? AND path = ?",
                             ((key.harness, key.root, path) for path in remove))
