"""A memory snapshot's index: the live index copied, trimmed to what was known just before
the moment, its records set to that moment, purged of what the trims took out, and sealed.

Every step works on the snapshot's own copy in its part folder; the live index is only
read.

- **The catch-up (`check_caught_up`).** Before anything is copied, the live index must
  have finished its first full read, and every folder record (`moxi_memory.roots`) that
  sessions' config still names must have answered a run that started after the moment,
  with nothing left to read again (`retry`), and live state must hold no `waiting` row for
  a source under that folder. A live root that isn't there answers with no last walk; its
  run's start stands in for it. Otherwise the cut is refused, naming the folder and
  `moxi memory ingest`.
- **The copy (`copy_index`).** The current generation, held by its shared lock so no
  writer removes it, is read through a read-only connection, which never checkpoints or
  writes the live file or its `-wal`, and copied by SQLite's online backup to
  `cache/memory/index/index-1.db` in the snapshot, with its lock file and its pointer.
- **The trims (`trim`).** On the copy: every row and tail dated at or after the moment,
  or with no time, goes; a session cut at an earlier moment of its own loses what is
  dated at or after that. Then each source the copy holds is placed against the cut list:
  a session the cut list holds none of goes whole (its rows, tails, sources and
  secret-path calls); a source whose file the cut list reads only up to a byte, or not at
  all, is read again through sessions, and the rows and tails of every record that
  starts at or past that byte go, whatever their time. So a record dated before the
  moment that sits after a later-dated line, which the cut list leaves out of its
  transcript, leaves the index too. A source that can't be read again takes its session
  out whole. The copy is brought to the current schema first.
- **The records (`write_records`).** Each harness the cut list holds gets one folder
  record per root its entries name, answered with its last walk at the moment and listed
  whole; the records of every other harness go. Every last walk and rebuild time and
  every source's read time later than the moment is set to it. Each source's cursor and
  reuse keys, which say how far a writer read its file and how the file stood when it
  did, are cleared, since no writer reads on from a snapshot and they were taken after
  the moment; a compressed rollout keeps its reuse mark, which holds no time or size.
  Meta gains `snapshot_name`, `snapshot_at` (`index.SNAPSHOT_AT_KEY`, which every writer
  refuses) and `snapshot_schema`.
- **The purge (`purge`).** The full-text indexes are merged into one segment each
  (FTS5's `optimize`), which drops the entries of deleted rows, then `VACUUM INTO`
  writes the file anew beside it, the old file and its `-wal`, `-shm` and `-journal`
  files are removed, and the new one takes its name. No free page, old segment or old
  `-wal` keeps text a trim took out. The state template is purged the same way.
- **The seal (`seal`).** The file is put in WAL mode, checkpointed empty, closed, and
  given empty `-wal` and `-shm` files, so it opens and reads with no journal-mode warning
  once its folder is read-only.

Memory runs only on Linux and macOS (the index's locks are `fcntl` locks), so this does.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import index, roots, settings
from .snapshot import Refused

#: The generation the snapshot's copy of the index is.
GENERATION = 1
#: Meta keys a cut writes into its copy, beside `index.SNAPSHOT_AT_KEY`.
NAME_KEY = "snapshot_name"
SCHEMA_KEY = "snapshot_schema"
#: How long the copy waits for the live generation's shared lock, in seconds.
LOCK_WAIT_S = 10.0
#: The files SQLite may keep beside a database.
SIDE_FILES = ("-wal", "-shm", "-journal")
#: Why a session left the index copy whole, as `excluded.jsonl` and the manifest say it.
HARNESS = "harness"
NOT_LISTED = "not-in-cut-list"
UNPLACED = "unplaced"


@dataclass
class Trimmed:
    """What `trim` took out and kept. `kept` maps `(harness, session id)` to the time of
    the newest row or tail the copy keeps for it; `left_out` maps each session that left
    whole to why."""

    kept: dict[tuple[str, str], float] = field(default_factory=dict)
    left_out: dict[tuple[str, str], str] = field(default_factory=dict)
    rows_by_time: int = 0
    tails_by_time: int = 0
    rows_past_cut: int = 0
    tails_past_cut: int = 0
    rows: int = 0
    tails: int = 0

    def manifest(self) -> dict[str, Any]:
        why = sorted(set(self.left_out.values()))
        return {"sessions": len(self.kept), "rows": self.rows, "tails": self.tails,
                "rows_by_time": self.rows_by_time, "tails_by_time": self.tails_by_time,
                "rows_past_cut": self.rows_past_cut, "tails_past_cut": self.tails_past_cut,
                "sessions_left_out": len(self.left_out),
                "left_out_by_why": {w: sum(1 for v in self.left_out.values() if v == w)
                                    for w in why}}


# -- places ----------------------------------------------------------------------------

def copy_dir(snapshot_dir: Path) -> Path:
    """The index folder of the snapshot at `snapshot_dir`, as memory's cache directory
    lays it out."""
    from .snapshot import CACHE_DIR

    return snapshot_dir / CACHE_DIR / settings.MODULE / index.INDEX_DIR


def copy_path(snapshot_dir: Path) -> Path:
    """The snapshot's index file."""
    return copy_dir(snapshot_dir) / f"index-{GENERATION}.db"


# -- the catch-up ------------------------------------------------------------------------

def check_caught_up(at: float, *, env: Mapping[str, str] | None = None) -> None:
    """Raise `Refused` unless the live index has read everything dated before `at`."""
    fix = "run `moxi memory ingest`, wait for it to finish, and cut again"
    try:
        reader = index.open_read(env, read_only=True)
    except index.IndexMissing:
        raise Refused("there is no memory index to copy", fix) from None
    except index.IndexUnreadable as exc:
        raise Refused(f"the memory index can't be read: {exc}") from None
    with reader:
        if index.meta_get(reader.conn, "first_read") != "1":
            raise Refused("the memory index hasn't finished its first full read", fix)
        records = roots.read_all(reader.conn)
    named = [(harness, r) for harness, recs in sorted(records.items()) for r in recs
             if r.in_config]
    for harness, r in named:
        walked = r.last_walk_at if r.last_walk_at is not None else r.run_at
        if not r.answered:
            raise Refused(f"{harness} folder {r.path} has not answered: {r.describe()}", fix)
        if r.retry:
            raise Refused(f"{harness} folder {r.path} has {len(r.retry)} files to read "
                          "again", fix)
        if walked is None or walked <= at:
            raise Refused(f"{harness} folder {r.path} was last read before the moment", fix)
    for harness, root, source in _waiting(env):
        for name, r in named:
            if name == harness and (root == r.path or _under(source, r.path)):
                raise Refused(f"{harness} folder {r.path} has sources waiting to be read",
                              fix)


def _waiting(env) -> list[tuple[str, str, str]]:
    import sqlite3

    from moxi import store

    from . import state

    if not state.path(env).is_file():
        return []
    conn = store.connect_read_only(state.path(env))
    try:
        return conn.execute("SELECT harness, root_dir, source FROM waiting").fetchall()
    except sqlite3.OperationalError:     # a store from before the table
        return []
    finally:
        conn.close()


def _under(path: str, root_dir: str) -> bool:
    top = root_dir.rstrip("/\\")
    return path.startswith(top + os.sep) or path.startswith(top + "/")


# -- the copy ------------------------------------------------------------------------------

def copy_index(snapshot_dir: Path, *, env: Mapping[str, str] | None = None) -> Path:
    """Copy the live current generation into the snapshot at `snapshot_dir`, with its
    lock file and pointer. Returns the copy's path."""
    from moxi import files, store

    n = index.current(env)
    if n is None:
        raise Refused("there is no memory index to copy", "run `moxi memory ingest`")
    dest = copy_path(snapshot_dir)
    files.private_dir(dest.parent)
    with index.hold_shared(n, env, wait_s=LOCK_WAIT_S) as held:
        if not held:
            raise Refused("the memory index generation went away while the cut began",
                          "cut again")
        live_conn = store.connect_read_only(index.db_path(n, env))
        try:
            dest_conn = store.connect(dest, create=True)
            try:
                live_conn.backup(dest_conn)
            finally:
                dest_conn.close()
        finally:
            live_conn.close()
    with files.lock(dest.parent / f"index-{GENERATION}.lock", timeout_s=0):
        pass
    files.atomic_write(dest.parent / index.POINTER, f"index-{GENERATION}.db\n", mode=0o600)
    return dest


# -- the trims -------------------------------------------------------------------------------

@dataclass(frozen=True)
class _Entry:
    harness: str
    session: str
    agent: str | None
    root: str
    held_in: str
    path: str
    archive: str | None
    byte: int


def read_cut_list(path: Path) -> tuple[dict[str, Any], list[_Entry]]:
    """The cut list's head and its entries."""
    head: dict[str, Any] = {}
    entries: list[_Entry] = []
    with open(path, encoding="utf-8") as fh:
        for n, raw in enumerate(fh):
            obj = json.loads(raw)
            if n == 0:
                head = obj
                continue
            entries.append(_Entry(obj["harness"], obj["session"], obj.get("agent"),
                                  obj["root"], obj["held_in"], obj["path"],
                                  obj.get("archive"), int(obj["byte"])))
    return head, entries


def trim(db: Path, *, at: float, cut_list: Path,
         session_cuts: Mapping[str, float] | None = None,
         exclude_sessions: Iterable[str] = (), runs: Iterable[str] = ()) -> Trimmed:
    """Trim the index copy `db` to what the cut list leaves readable. `session_cuts` maps
    a session to its own earlier moment; `exclude_sessions` and `runs` only say why a
    session the cut list leaves out went."""
    from moxi import store

    head, entries = read_cut_list(cut_list)
    harnesses = set(head.get("harnesses") or ())
    listed = {(e.harness, e.session) for e in entries}
    by_path: dict[tuple[str, str], _Entry] = {}
    for e in entries:
        by_path[(e.harness, e.path)] = e
        if e.archive:
            by_path[(e.harness, e.archive)] = e
    asked, ran = set(exclude_sessions), set(runs)
    out = Trimmed()
    conn = store.connect(db, create=False)
    try:
        store.migrate(conn, index.SCHEMA)
        with store.transaction(conn):
            out.rows_by_time = conn.execute(
                "DELETE FROM rows WHERE time IS NULL OR time >= ?", (at,)).rowcount
            out.tails_by_time = conn.execute(
                "DELETE FROM tails WHERE time IS NULL OR time >= ?", (at,)).rowcount
            for session, moment in sorted((session_cuts or {}).items()):
                out.rows_by_time += conn.execute(
                    "DELETE FROM rows WHERE session_id = ? AND time >= ?",
                    (session, moment)).rowcount
                out.tails_by_time += conn.execute(
                    "DELETE FROM tails WHERE session_id = ? AND time >= ?",
                    (session, moment)).rowcount
        held = _sessions_held(conn)
        for harness, session in sorted(held - listed):
            out.left_out[(harness, session)] = (
                HARNESS if harness not in harnesses
                else "excluded" if session in asked
                else "run" if session in ran
                else NOT_LISTED)
        for key in sorted(held & listed):
            if not _place(conn, key, by_path, out):
                out.left_out[key] = UNPLACED
        with store.transaction(conn):
            for harness, session in sorted(out.left_out):
                _drop_session(conn, harness, session)
        for harness, session, newest in conn.execute(
                "SELECT harness, session_id, max(time) FROM (SELECT harness, session_id, "
                "time FROM rows UNION ALL SELECT harness, session_id, time FROM tails) "
                "GROUP BY harness, session_id"):
            if newest is not None:
                out.kept[(harness, session)] = float(newest)
        out.rows = conn.execute("SELECT count(*) FROM rows").fetchone()[0]
        out.tails = conn.execute("SELECT count(*) FROM tails").fetchone()[0]
    finally:
        conn.close()
    return out


def _sessions_held(conn) -> set[tuple[str, str]]:
    return {(h, s) for h, s in conn.execute(
        "SELECT harness, session_id FROM rows UNION SELECT harness, session_id FROM tails "
        "UNION SELECT harness, session_id FROM sources WHERE session_id IS NOT NULL")}


def _drop_session(conn, harness: str, session: str) -> None:
    conn.execute("DELETE FROM rows WHERE harness = ? AND session_id = ?", (harness, session))
    conn.execute("DELETE FROM tails WHERE harness = ? AND session_id = ?", (harness, session))
    conn.execute("DELETE FROM secret_calls WHERE harness = ? AND source IN (SELECT source "
                 "FROM sources WHERE harness = ? AND session_id = ?)",
                 (harness, harness, session))
    conn.execute("DELETE FROM sources WHERE harness = ? AND session_id = ?",
                 (harness, session))


def _source_file(harness: str, source: str) -> tuple[str, str | None]:
    """The file a source key names, and the subagent its key names (a Claude Code
    subagent read from a Cowork `audit.jsonl`)."""
    if harness == "claude" and "#" in source:
        path, _, agent = source.rpartition("#")
        if os.path.basename(path) == "audit.jsonl":
            return path, agent
    return source, None


def _place(conn, key: tuple[str, str], by_path: Mapping[tuple[str, str], _Entry],
           out: Trimmed) -> bool:
    """Delete the rows and tails of session `key` whose records start at or past the byte
    the cut list reads their file to. False when a source that needs reading can't be
    read."""
    from moxi import store

    harness, session = key
    gone: set[str] = set()
    for (source,) in conn.execute("SELECT source FROM sources WHERE harness = ? AND "
                                  "session_id = ?", key).fetchall():
        path, agent = _source_file(harness, source)
        entry = by_path.get((harness, path))
        byte = entry.byte if entry is not None else 0
        found = _existing(path, entry)
        if found is None:
            return False
        try:
            size = os.stat(found).st_size
        except OSError:
            return False
        if entry is not None and size <= byte:
            continue
        if entry is not None and entry.agent:
            agent = entry.agent
        lines = _lines_past(harness, found, session, agent, byte, source)
        if lines is None:
            return False
        gone |= lines
    if not gone:
        return True
    with store.transaction(conn):
        for table, counter in (("rows", "rows_past_cut"), ("tails", "tails_past_cut")):
            ids = [rid for rid, rkey in conn.execute(
                f"SELECT id, key FROM {table} WHERE harness = ? AND session_id = ?", key)
                if _line_of(rkey, harness) in gone]
            conn.executemany(f"DELETE FROM {table} WHERE id = ?", [(i,) for i in ids])
            setattr(out, counter, getattr(out, counter) + len(ids))
    return True


def _existing(path: str, entry: _Entry | None) -> str | None:
    """The file to read for a source: its own path, else the cut list's archive copy."""
    for candidate in (path, entry.path if entry else None, entry.archive if entry else None):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _line_of(key: str, harness: str) -> str:
    """A row key's line id: the key without its harness in front and its place behind
    (`rows.keys`)."""
    return key[len(harness) + 1:key.rindex("|")]


def _lines_past(harness: str, path: str, session: str, agent: str | None, byte: int,
                source_key: str) -> set[str] | None:
    """The line ids (`rows.line_id`) of the records of the file at `path` that start at
    or past `byte`, or None when it can't be read."""
    from . import rows
    from .snapshot import sessions_api

    api = sessions_api()
    out: set[str] = set()
    try:
        with api.records(api.Source(harness, path, session, agent), kinds=rows.KINDS) as read:
            for record in read:
                position = record.at if isinstance(record.at, Mapping) else {}
                offset = position.get("offset")
                if not isinstance(offset, int) or isinstance(offset, bool) or offset >= byte:
                    out.add(rows.line_id(record, source_key))
    except (OSError, ValueError):
        return None
    return out


# -- the records -----------------------------------------------------------------------------

def write_records(db: Path, *, at: float, name: str, cut_list: Path) -> None:
    """Set the copy's folder records, times and snapshot keys to the moment `at`."""
    from moxi import store

    from .ingest import COMPRESSED

    head, entries = read_cut_list(cut_list)
    found: dict[str, dict[str, str]] = {h: {} for h in head.get("harnesses") or ()}
    for e in entries:
        found.setdefault(e.harness, {}).setdefault(e.root, e.held_in)
    conn = store.connect(db, create=False)
    try:
        with store.transaction(conn):
            for (meta_key,) in conn.execute("SELECT key FROM meta WHERE key LIKE ?",
                                            (roots.PREFIX + "%",)).fetchall():
                harness = meta_key[len(roots.PREFIX):]
                if harness not in found:
                    conn.execute("DELETE FROM meta WHERE key IN (?, ?, ?)",
                                 (meta_key, f"last_walk.{harness}", f"listed.{harness}"))
            for harness, held in sorted(found.items()):
                roots.write(conn, harness, [
                    roots.Root(path=path, held_in=held_in, run_at=at, answered=True,
                               last_walk_at=at, listed_whole=True)
                    for path, held_in in held.items()])
                index.meta_set(conn, f"last_walk.{harness}", at)
            for (meta_key, value) in conn.execute(
                    "SELECT key, value FROM meta WHERE key LIKE 'last_walk.%' "
                    "OR key = 'rebuilt'").fetchall():
                if _later(value, at):
                    index.meta_set(conn, meta_key, at)
            conn.execute("UPDATE sources SET read = ? WHERE read > ?", (at, at))
            conn.execute("UPDATE sources SET cursor = NULL, reuse = CASE WHEN reuse = ? "
                         "THEN reuse END", (json.dumps(COMPRESSED),))
            index.meta_set(conn, "first_read", 1)
            index.meta_set(conn, NAME_KEY, name)
            index.meta_set(conn, index.SNAPSHOT_AT_KEY, repr(float(at)))
            index.meta_set(conn, SCHEMA_KEY, len(index.SCHEMA))
    finally:
        conn.close()


def _later(value: str, at: float) -> bool:
    try:
        return float(value) > at
    except ValueError:
        return False


# -- the purge and the seal ---------------------------------------------------------------------

#: The full-text tables of the index, each merged into one segment by the purge.
FTS_TABLES = ("rows_fts", "tails_fts")


def purge(db: Path, *, fts: Iterable[str] = ()) -> None:
    """Rewrite the database `db` so its file holds nothing deleted from it: merge each
    full-text table in `fts`, write a new file with `VACUUM INTO`, remove the old one with
    its side files, and give the new one its name."""
    from moxi import files, store

    new = db.with_name(f".{db.name}.new")
    _remove(new)
    conn = store.connect(db, create=False)
    try:
        for table in fts:
            conn.execute(f"INSERT INTO {table} ({table}) VALUES ('optimize')")
        conn.execute("VACUUM INTO ?", (os.fspath(new),))
    finally:
        conn.close()
    _remove(db)
    files.replace(new, db)


def seal(db: Path) -> None:
    """Put `db` in WAL mode with its write-ahead log empty, and leave it empty `-wal` and
    `-shm` files, so it opens read-only in a read-only folder."""
    from moxi import files, store

    with _quiet_journal_mode():  # `VACUUM INTO` writes a file in rollback mode
        conn = store.connect(db, create=False)
    try:
        conn.execute("PRAGMA journal_mode = WAL").fetchone()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    finally:
        conn.close()
    for suffix in ("-wal", "-shm"):
        files.atomic_write(db.with_name(db.name + suffix), b"", mode=0o600)


@contextmanager
def _quiet_journal_mode() -> Iterator[None]:
    """Drop `moxi.store`'s warning that a store it opens is not in WAL mode, for the
    block."""
    import logging

    def keep(record: logging.LogRecord) -> bool:
        return "uses journal mode" not in str(record.msg)

    logger = logging.getLogger("moxi.store")
    logger.addFilter(keep)
    try:
        yield
    finally:
        logger.removeFilter(keep)


def _remove(db: Path) -> None:
    for suffix in ("", *SIDE_FILES):
        db.with_name(db.name + suffix).unlink(missing_ok=True)


__all__ = [
    # keep-sorted start
    "FTS_TABLES",
    "GENERATION",
    "HARNESS",
    "LOCK_WAIT_S",
    "NAME_KEY",
    "NOT_LISTED",
    "SCHEMA_KEY",
    "SIDE_FILES",
    "Trimmed",
    "UNPLACED",
    "check_caught_up",
    "copy_dir",
    "copy_index",
    "copy_path",
    "purge",
    "read_cut_list",
    "seal",
    "trim",
    "write_records",
    # keep-sorted end
]
