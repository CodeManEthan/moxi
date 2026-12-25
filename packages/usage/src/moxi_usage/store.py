"""The token index's store, `STATE/usage/index.db`: its schema, its writes and the claim.

**The store.** One SQLite file opened with `moxi.store.connect` (write-ahead logging,
`synchronous=NORMAL`, a busy timeout, created 0600). Its schema moves forward by
`moxi.store.migrate` steps (`STEPS`); each step also writes its number into `meta` as
`index_version`. One connection per process: a command opens it and closes it.

**Tables.** `files` holds one row per source the pass read (a transcript, a rollout, or one
OpenCode session under the database's path), with its lane, rank, header facts, reuse
keys and sessions' cursor. `requests` holds one row per request per file, keyed on
`(file_id, key)`, with its token counts, the window the harness reported and whether a
Claude or Pi fork carried it from its parent. An unknown count is NULL and its column is
named in `unknown`; 0 means the harness wrote 0. `marks`
holds the compaction markers the harness wrote, one row per `(file_id, seq, kind)`, and
`files.marks_read` is 1 when the index holds every marker of the reads that gave the
file's requests. `prompts` holds the prompt ids a Claude transcript wrote, one row per
`(file_id, turn_id)`, a prompt that drew no request included, and `files.prompts_read` is
1 when it holds every one the file's reads met. `files.carried_read` is 1 when its
requests were read with carried-parent detection. `loads` holds the skill loads a file's
reads gave (sessions' `skill_load` records), one row per load per file, keyed on
`(file_id, key)`; `files.loads_read` is the version of `skill_load` the file's loads were
read at (sessions' `SKILL_LOAD_VERSION`), 0 before any. `meta` holds `index_version`, the
last pass, when the last pass started and the lanes.

**The claim.** One request can sit in several files: an archive copy of a transcript, a
resumed session that repeats its parent's requests, a cloud session's stored copy beside
the transcript a person brought to this machine by hand. Each key is counted once, by the
copy the `claimed` view picks (`CLAIM_ORDER`): among the copies in files that are not
excluded, one in a file of any lane but `CLOUD_LANE` before one in a file of it, then the
one whose file has the earliest `first_ts`, then the largest `size`, then the lowest
`rank`, then the first `path` (OpenCode's session id and the row id after that, so a tie
still has one answer). So a stored cloud copy counts a request only where no file of
another lane holds it, whatever their sizes, starts and ranks. Reports read
`requests.won` instead of the view, because the view partitions
every request in the index on every read; `claimed_within` gives the view's rows under a
filter by numbering only the copies of the keys the filter meets. The rule that keeps the two the same: a key's
claim is worked out again in the same transaction as any change to a copy of it, or to the
order or exclusion of a file that holds one. So every write here takes a `touched` set and
adds the keys it changed; the caller runs `claim(conn, touched)` before its transaction
commits. `check(conn)` compares `won` with the view over the whole index.

**The loads' claim.** A load's key sits in several files the same way (a fork, a branch,
a resumed session, an archive copy), and the same rule counts it once through
`loads.won` and the `claimed_loads` view. Their order puts a row the harness marks a copy
(`copy`) after every row it does not, then a row whose outcome or folder may still come
(`final` 0) after every settled one, then follows `CLAIM_ORDER`
(`LOAD_CLAIM_ORDER`). One `touched` set holds
both kinds of key: `claim` works out both tables' claims for every key in it.

Every write must run inside the caller's `moxi.store.transaction(conn)`; a write outside
one raises `StoreError`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from moxi.store import StoreError

from .keys import digest, load_key, request_key, unsure_key

if TYPE_CHECKING:
    import sqlite3

    from moxi_sessions.api import Request

MODULE = "usage"
INDEX_FILE = "index.db"
LOCK_FILE = "index.lock"

# --- meta names -------------------------------------------------------------------------

#: The schema version, the same number as the store's `user_version`.
META_INDEX_VERSION = "index_version"
#: When the last pass ended, in epoch seconds.
META_LAST_PASS = "last_pass"
#: The lanes the last pass knew, as JSON.
META_LANES = "lanes"
#: When the last pass started, in epoch seconds, written as it starts: later than
#: `last_pass` while a pass runs, and after one that did not run to its end.
META_PASS_STARTED = "pass_started"


def cursor_meta_key(lane: str, path: str) -> str:
    """The `meta` name of a source's one cursor when no single `files` row holds it (the
    OpenCode database, whose requests sit under one row per session)."""
    return f"cursor:{lane}:{path}"


# --- the schema -------------------------------------------------------------------------

#: The lane of the stored copies of cloud Claude Code sessions (sessions' cloud store).
#: A copy's request yields to every copy of it in a file of another lane.
CLOUD_LANE = "cloud"

#: The claim's order, the same in the views, in `claim` and in the loads' order: a file
#: of every other lane before a file of `CLOUD_LANE`, then the earliest `first_ts`, the
#: largest `size`, the lowest `rank` and the first `path`, `part` and row id.
CLAIM_ORDER = (f"f.lane = '{CLOUD_LANE}', "
               "f.first_ts, f.size DESC, f.rank, f.path, f.part, f.id")
#: The loads' claim order: rows not marked a copy first, settled rows next, then the
#: files' order.
LOAD_CLAIM_ORDER = "l.copy, l.final DESC, " + CLAIM_ORDER

SCHEMA_1 = """
CREATE TABLE files (
  id INTEGER PRIMARY KEY,
  lane TEXT NOT NULL,
  harness TEXT NOT NULL,
  path TEXT NOT NULL,
  part TEXT NOT NULL DEFAULT '',
  rank INTEGER NOT NULL,
  kind TEXT NOT NULL,
  session_id TEXT, agent_id TEXT, parent_session TEXT,
  cwd TEXT, title TEXT,
  origin TEXT,
  originator TEXT,
  project TEXT,
  size INTEGER, mtime_ns INTEGER, dev INTEGER, ino INTEGER,
  cursor TEXT,
  first_ts REAL, last_ts REAL,
  excluded TEXT,
  held TEXT,
  read_at REAL NOT NULL,
  UNIQUE (lane, path, part));

CREATE TABLE requests (
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  key INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  ts REAL, model TEXT, response_model TEXT, provider TEXT,
  input INTEGER, cache_read INTEGER, cache_write INTEGER, cache_write_1h INTEGER,
  output INTEGER, reasoning INTEGER,
  service_tier TEXT, speed TEXT, harness_cost REAL,
  sidechain INTEGER NOT NULL, synthetic INTEGER NOT NULL,
  turn_id TEXT, agent_id TEXT,
  unknown TEXT,
  won INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (file_id, key)) WITHOUT ROWID;
CREATE INDEX requests_ts ON requests(ts);
CREATE INDEX requests_key ON requests(key);
CREATE INDEX requests_won_ts ON requests(won, ts);
CREATE INDEX files_session ON files(session_id);

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);

CREATE VIEW claimed AS
SELECT * FROM (
  SELECT r.*, f.harness, f.lane, f.kind, f.session_id, f.cwd, f.origin, f.project,
         ROW_NUMBER() OVER (PARTITION BY r.key
                            ORDER BY f.first_ts, f.size DESC, f.rank, f.path, f.part, f.id)
           AS claim_n
  FROM requests r JOIN files f ON f.id = r.file_id
  WHERE f.excluded IS NULL)
WHERE claim_n = 1;
"""


#: Version 2: the window a harness reports per request, and its compaction markers. A
#: row's `marks_read` starts at 0, so the next read of that source is from no cursor and
#: brings in every marker; an excluded row holds no requests, so it is settled at once.
SCHEMA_2 = """
ALTER TABLE requests ADD COLUMN context_window INTEGER;
ALTER TABLE files ADD COLUMN marks_read INTEGER NOT NULL DEFAULT 0;
CREATE TABLE marks (
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  kind TEXT NOT NULL,
  ts REAL, trigger TEXT, pre_tokens INTEGER,
  PRIMARY KEY (file_id, seq, kind)) WITHOUT ROWID;
UPDATE files SET marks_read = 1 WHERE excluded IS NOT NULL;
"""

#: Version 3: the prompt ids each Claude transcript wrote. A Claude row's `prompts_read`
#: starts at 0, so the next read of that file is from no cursor and brings in every prompt
#: id; an excluded row, and a Codex or OpenCode row, whose reads give none, is settled at
#: once.
SCHEMA_3 = """
ALTER TABLE files ADD COLUMN prompts_read INTEGER NOT NULL DEFAULT 0;
CREATE TABLE prompts (
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  turn_id TEXT NOT NULL,
  PRIMARY KEY (file_id, turn_id)) WITHOUT ROWID;
UPDATE files SET prompts_read = 1 WHERE excluded IS NOT NULL OR harness != 'claude';
"""

#: Version 4: whether Claude marked a request as copied parent history in a fork. A
#: Claude file starts unsettled so its next pass rereads it from the beginning; files of
#: other harnesses cannot carry Claude's marker and are settled at migration.
SCHEMA_4 = """
ALTER TABLE requests ADD COLUMN carried INTEGER NOT NULL DEFAULT 0;
ALTER TABLE files ADD COLUMN carried_read INTEGER NOT NULL DEFAULT 0;
UPDATE files SET carried_read = 1 WHERE excluded IS NOT NULL OR harness != 'claude';
"""

#: Version 5: the skill loads each file's reads gave. Every row's `loads_read` starts at
#: 0, below every version sessions serves, so the next read of each source is from no
#: cursor and brings in every load. A row an import mark left out holds no loads and is
#: never read for them.
SCHEMA_5 = f"""
ALTER TABLE files ADD COLUMN loads_read INTEGER NOT NULL DEFAULT 0;
CREATE TABLE loads (
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  key INTEGER NOT NULL,
  id TEXT NOT NULL,
  harness TEXT NOT NULL,
  name TEXT, dir TEXT,
  via TEXT NOT NULL, why TEXT,
  copy INTEGER NOT NULL, final INTEGER NOT NULL,
  turn TEXT, agent TEXT,
  at REAL, ok INTEGER,
  won INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (file_id, key)) WITHOUT ROWID;
CREATE INDEX loads_key ON loads(key);
CREATE INDEX loads_at ON loads(at);
CREATE INDEX loads_turn ON loads(turn);

CREATE VIEW claimed_loads AS
SELECT * FROM (
  SELECT l.*, ROW_NUMBER() OVER (PARTITION BY l.key ORDER BY {LOAD_CLAIM_ORDER}) AS claim_n
  FROM loads l JOIN files f ON f.id = l.file_id
  WHERE f.excluded IS NULL)
WHERE claim_n = 1;
"""

#: Version 6's `claimed` view, which carries each file's source root and account.
CLAIMED_6 = """
CREATE VIEW claimed AS
SELECT * FROM (
  SELECT r.*, f.harness, f.lane, f.kind, f.session_id, f.cwd, f.origin, f.project,
         f.source_root, f.usage_account_id,
         ROW_NUMBER() OVER (PARTITION BY r.key
                            ORDER BY f.first_ts, f.size DESC, f.rank, f.path, f.part, f.id)
           AS claim_n
  FROM requests r JOIN files f ON f.id = r.file_id
  WHERE f.excluded IS NULL)
WHERE claim_n = 1
"""


def schema_6(conn: sqlite3.Connection) -> None:
    """Version 6: source-root ownership. Existing rows stay NULL because a lane or store
    is not proof of account ownership; a later read records the root it actually listed.

    It adds `files.source_root` and `files.usage_account_id`, and their two indexes, only
    where the store lacks them: a store an earlier build numbered differently can hold
    them already. The `claimed` view is made again either way."""
    have = _columns(conn, "files")
    for name in ("source_root", "usage_account_id"):
        if name not in have:
            conn.execute(f"ALTER TABLE files ADD COLUMN {name} TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS files_source_root "
                 "ON files(harness, source_root)")
    conn.execute("CREATE INDEX IF NOT EXISTS files_usage_account "
                 "ON files(usage_account_id, harness, session_id)")
    conn.execute("DROP VIEW IF EXISTS claimed")
    conn.execute(CLAIMED_6)


def _antigravity_request_id(row: sqlite3.Row) -> str:
    """The request id `schema_7` rekeys one stored Antigravity row from.

    The step is the row's `turn_id`, or its `seq` when `turn_id` is null. A null or
    boolean step index is stored as no `turn_id`, and the id spells that step `None`,
    `False` or `True`. The row's key is the digest of the harness, a colon and the id,
    so the spelling whose digest is the key is kept. Any other null step stays the line.
    """
    seq = row["seq"]
    step = row["turn_id"] if row["turn_id"] is not None else seq
    request_id = f"planner:{step}:{seq}"
    if digest(f"antigravity:{request_id}") == row["key"]:
        return request_id
    for spelling in ("False", "None", "True"):
        candidate = f"planner:{spelling}:{seq}"
        if digest(f"antigravity:{candidate}") == row["key"]:
            return candidate
    return request_id


def schema_7(conn: sqlite3.Connection) -> None:
    """Version 7: an Antigravity request's key takes its conversation.

    Each stored Antigravity row is rekeyed from ``planner:<step>:<seq>`` and its file's
    ``session_id``, or from its lane and path when the file names no conversation. The
    step is the row's ``turn_id``, or its ``seq`` when that is null. A stored key that
    is the digest of ``antigravity:planner:False:<seq>``, ``antigravity:planner:None:<seq>``
    or ``antigravity:planner:True:<seq>`` keeps that spelling: a null or boolean step
    index is not held in ``turn_id``. The claim is settled, in this step's transaction,
    over the keys it replaces and the keys it writes. No transcript is read. Every row
    stays: a held row, a row from another root and a row in a lane no pass lists are
    rekeyed with the rest. Every other harness's key stays.
    """
    found = conn.execute(
        "SELECT r.file_id, r.key, r.seq, r.turn_id, f.lane, f.path, f.session_id "
        "FROM requests r JOIN files f ON f.id = r.file_id WHERE f.harness = ?",
        ("antigravity",)).fetchall()
    moves: list[tuple[int, int, int]] = []
    touched: set[int] = set()
    for row in found:
        request_id = _antigravity_request_id(row)
        session = row["session_id"] if row["session_id"] else None
        new_key = request_key("antigravity", request_id, lane=row["lane"], path=row["path"],
                              session=session)
        if new_key == row["key"]:
            continue
        moves.append((row["file_id"], row["key"], new_key))
        touched.add(row["key"])
        touched.add(new_key)
    if not moves:
        return
    conn.execute("CREATE TEMP TABLE agy_rekey ("
                 "file_id INTEGER NOT NULL, old_key INTEGER NOT NULL, "
                 "new_key INTEGER NOT NULL)")
    conn.executemany("INSERT INTO agy_rekey (file_id, old_key, new_key) VALUES (?, ?, ?)",
                     moves)
    clashes = conn.execute(
        "SELECT file_id, new_key FROM agy_rekey "
        "GROUP BY file_id, new_key HAVING count(*) > 1").fetchall()
    if clashes:
        raise StoreError("two Antigravity requests in one file would share a key")
    columns = [info[1] for info in conn.execute("PRAGMA table_info(requests)")]
    named = ", ".join("k.new_key AS key" if name == "key" else f"r.{name}"
                      for name in columns)
    conn.execute(f"CREATE TEMP TABLE agy_held AS SELECT {named} "
                 "FROM requests r JOIN agy_rekey k "
                 "ON k.file_id = r.file_id AND k.old_key = r.key")
    conn.execute("DELETE FROM requests WHERE (file_id, key) IN "
                 "(SELECT file_id, old_key FROM agy_rekey)")
    inserted = ", ".join(columns)
    conn.execute(f"INSERT INTO requests ({inserted}) SELECT {inserted} FROM agy_held")
    conn.execute("DROP TABLE agy_held")
    conn.execute("DROP TABLE agy_rekey")
    claim(conn, touched)


def _claimed_view() -> str:
    """The `claimed` view in `CLAIM_ORDER`, with each file's source root and account."""
    return f"""
CREATE VIEW claimed AS
SELECT * FROM (
  SELECT r.*, f.harness, f.lane, f.kind, f.session_id, f.cwd, f.origin, f.project,
         f.source_root, f.usage_account_id,
         ROW_NUMBER() OVER (PARTITION BY r.key ORDER BY {CLAIM_ORDER}) AS claim_n
  FROM requests r JOIN files f ON f.id = r.file_id
  WHERE f.excluded IS NULL)
WHERE claim_n = 1
"""


def _claimed_loads_view() -> str:
    """The `claimed_loads` view in `LOAD_CLAIM_ORDER`."""
    return f"""
CREATE VIEW claimed_loads AS
SELECT * FROM (
  SELECT l.*, ROW_NUMBER() OVER (PARTITION BY l.key ORDER BY {LOAD_CLAIM_ORDER}) AS claim_n
  FROM loads l JOIN files f ON f.id = l.file_id
  WHERE f.excluded IS NULL)
WHERE claim_n = 1
"""


def schema_8(conn: sqlite3.Connection) -> None:
    """Version 8: a stored cloud copy yields. The `claimed` and `claimed_loads` views are
    made again in `CLAIM_ORDER` and `LOAD_CLAIM_ORDER`, which put a file of `CLOUD_LANE`
    after every file of another lane, and every key's claim, requests' and loads', is
    worked out again in this step's transaction. No row is added or dropped."""
    conn.execute("DROP VIEW IF EXISTS claimed")
    conn.execute(_claimed_view())
    conn.execute("DROP VIEW IF EXISTS claimed_loads")
    conn.execute(_claimed_loads_view())
    claim_all(conn)


@dataclass(frozen=True)
class Step:
    """One schema step: SQL text, or a callable given the connection inside the step's
    transaction. `drops` is true for a step that removes indexed rows, which refuses
    while an archive lane holding rows is offline (its rows could not be read again)."""

    sql: str | Callable[[sqlite3.Connection], None]
    drops: bool = False


#: The schema steps, in order; the store's version is how many have run.
STEPS: tuple[Step, ...] = (
    Step(SCHEMA_1),
    Step(SCHEMA_2),
    Step(SCHEMA_3),
    Step(SCHEMA_4),
    Step(SCHEMA_5),
    Step(schema_6),
    Step(schema_7),
    Step(schema_8),
)
#: The step whose number gives `requests.carried` and `files.carried_read`.
CARRIED_STEP = 4
INDEX_VERSION = len(STEPS)


class MigrationRefused(StoreError):
    """A schema step would drop rows that only an offline archive lane holds.

    `lanes` names them. A command that stops on this exits `exit_code` (refused);
    `force=True` runs the step anyway and drops them.
    """

    exit_code = 3

    def __init__(self, lanes: Sequence[str], version: int, target: int):
        self.lanes = tuple(lanes)
        super().__init__(
            f"moving the index from version {version} to {target} drops rows that only the "
            f"offline archive lane(s) {', '.join(self.lanes)} hold; bring them online, or "
            "rebuild with --force to drop them")


@dataclass(frozen=True)
class Migration:
    """What `migrate` did: the version before and after, and the offline lanes a forced
    step dropped."""

    before: int
    after: int
    dropped: tuple[str, ...] = ()


# --- opening ----------------------------------------------------------------------------

def index_path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/usage/index.db`."""
    from moxi.paths import Layout

    return Layout(MODULE).state_dir(env) / INDEX_FILE


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/usage/index.lock`, the lock one pass holds."""
    from moxi.paths import Layout

    return Layout(MODULE).state_dir(env) / LOCK_FILE


def connect(*, env: Mapping[str, str] | None = None, path: str | Path | None = None,
            create: bool = True) -> sqlite3.Connection:
    """Open the index (at `path`, else `index_path(env)`) without moving its schema.

    Rows come back as `sqlite3.Row`, read by name or by place.
    """
    import sqlite3

    import moxi.store

    conn = moxi.store.connect(index_path(env) if path is None else path, create=create)
    conn.row_factory = sqlite3.Row
    return conn


def migrate(conn: sqlite3.Connection, *, offline: Iterable[str] = (), force: bool = False,
            steps: Sequence[Step] = STEPS) -> Migration:
    """Bring the index's schema up to `len(steps)`.

    `offline` names the archive lanes whose roots can't be read now. When a pending step
    drops rows and any of those lanes holds rows, it raises `MigrationRefused`, unless
    `force`, which runs it and names those lanes in `Migration.dropped`. A store newer than
    `steps` raises `moxi.store.StoreTooNew`.

    Before the steps, `repair_carried` gives a store numbered past `CARRIED_STEP` the
    carried columns it lacks, behind the same gate as the steps.
    """
    import moxi.store

    before = _version(conn)
    pending = steps[before:]
    dropped: tuple[str, ...] = ()
    if any(step.drops for step in pending):
        dropped = tuple(lanes_with_rows(conn, offline))
        if dropped and not force:
            raise MigrationRefused(dropped, before, len(steps))
    repair_carried(conn, known=len(steps))
    texts = [_with_version(step.sql, number) for number, step in enumerate(steps, 1)]
    after = moxi.store.migrate(conn, texts)
    return Migration(before, after, dropped if after != before else ())


def repair_carried(conn: sqlite3.Connection, *, known: int = INDEX_VERSION) -> bool:
    """Give a store whose version counts `CARRIED_STEP` as run, and whose `files` lacks
    `carried_read`, the columns that step adds (`requests.carried`, `files.carried_read`,
    each only where missing) and settle its rows as that step does. True when it changed
    the store.

    A store a build numbered differently can sit at version 4 or 5 without them, and no
    step past its version adds them. A store below
    `CARRIED_STEP`, or past `known` (a newer usage's), is left alone.

    The repair asks the core's gate first (`moxi.store.may_change`), as a schema step
    does: loose code that may not change this store raises
    `moxi.store.StoreUpgradeRefused` and touches nothing. A core older than the gate
    has none, and the repair runs in a plain transaction there."""
    import moxi.store

    if not _needs_carried(conn, known):
        return False
    may_change = getattr(moxi.store, "may_change", None)
    with (moxi.store.transaction(conn) if may_change is None
          else may_change(conn, known=known)):
        if not _needs_carried(conn, known):         # another process repaired it first
            return False
        if "carried" not in _columns(conn, "requests"):
            conn.execute("ALTER TABLE requests ADD COLUMN carried INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE files ADD COLUMN carried_read INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE files SET carried_read = 1 "
                     "WHERE excluded IS NOT NULL OR harness != 'claude'")
    return True


def _needs_carried(conn: sqlite3.Connection, known: int) -> bool:
    version = _version(conn)
    return (CARRIED_STEP <= version <= known and _has_table(conn, "files")
            and "carried_read" not in _columns(conn, "files"))


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def open_index(*, env: Mapping[str, str] | None = None, path: str | Path | None = None,
               offline: Iterable[str] = (), force: bool = False) -> sqlite3.Connection:
    """`connect` and `migrate`; the connection is closed again when the migration raises."""
    conn = connect(env=env, path=path)
    try:
        migrate(conn, offline=offline, force=force)
    except BaseException:
        conn.close()
        raise
    return conn


def _version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _with_version(sql: str | Callable[[sqlite3.Connection], None],
                  number: int) -> str | Callable[[sqlite3.Connection], None]:
    """The step that runs `sql` and writes `number` into `meta` as `index_version`."""
    record = (f"INSERT INTO meta (key, value) VALUES ('{META_INDEX_VERSION}', '{number}') "
              "ON CONFLICT (key) DO UPDATE SET value = excluded.value")
    if not callable(sql):
        return f"{sql.rstrip().rstrip(';')};\n{record};"

    def step(conn: sqlite3.Connection) -> None:
        sql(conn)
        conn.execute(record)
    return step


def lanes_with_rows(conn: sqlite3.Connection, lanes: Iterable[str]) -> list[str]:
    """The lanes of `lanes` the index holds `files` rows for, sorted. Empty before the
    schema exists."""
    wanted = sorted(set(lanes))
    if not wanted or not _has_table(conn, "files"):
        return []
    marks = ",".join("?" * len(wanted))
    return [row[0] for row in conn.execute(
        f"SELECT DISTINCT lane FROM files WHERE lane IN ({marks}) ORDER BY lane", wanted)]


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (name,)).fetchone() is not None


# --- meta -------------------------------------------------------------------------------

def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return default if row is None else row[0]


def set_meta(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    """Set one `meta` value; None removes it."""
    if value is None:
        conn.execute("DELETE FROM meta WHERE key = ?", (key,))
    else:
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) "
                     "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


def all_meta(conn: sqlite3.Connection) -> dict[str, str]:
    return {row[0]: row[1] for row in conn.execute("SELECT key, value FROM meta")}


# --- files ------------------------------------------------------------------------------

#: Every `files` column but `id`.
FILE_COLUMNS = ("lane", "harness", "path", "part", "rank", "kind", "session_id", "agent_id",
                "parent_session", "cwd", "title", "origin", "originator", "project", "size",
                "mtime_ns", "dev", "ino", "cursor", "first_ts", "last_ts", "excluded",
                "held", "read_at", "marks_read", "prompts_read", "carried_read",
                "loads_read", "source_root", "usage_account_id")
#: The columns that place a file in the claim's order or take it out of the claim.
ORDER_COLUMNS = frozenset({"first_ts", "size", "rank", "path", "part", "excluded"})


def get_file(conn: sqlite3.Connection, *, lane: str, path: str,
             part: str = "") -> dict[str, Any] | None:
    """The `files` row for one source, as a dict with `id`, or None."""
    row = conn.execute("SELECT * FROM files WHERE lane = ? AND path = ? AND part = ?",
                       (lane, path, part)).fetchone()
    return None if row is None else dict(row)


def files(conn: sqlite3.Connection, *, lane: str | None = None,
          path: str | None = None) -> list[dict[str, Any]]:
    """`files` rows as dicts, every lane or one, every path or one (an OpenCode database's
    session rows share its path), ordered by id."""
    where, args = [], []
    if lane is not None:
        where.append("lane = ?")
        args.append(lane)
    if path is not None:
        where.append("path = ?")
        args.append(path)
    sql = "SELECT * FROM files" + (" WHERE " + " AND ".join(where) if where else "")
    return [dict(row) for row in conn.execute(sql + " ORDER BY id", args)]


def upsert_file(conn: sqlite3.Connection, *, lane: str, path: str, part: str = "",
                touched: set[int], **fields: Any) -> int:
    """Insert or update the row for `(lane, path, part)` and return its id.

    A new row needs `harness`, `rank`, `kind` and `read_at`; the rest default to NULL.
    On an existing row only the given columns change, and when one of them moves the file
    in the claim's order or in or out of the claim (`first_ts`, `size`, `rank`,
    `excluded`), every key the file holds goes into `touched`.
    """
    _require_transaction(conn)
    _check_columns(fields)
    row = conn.execute("SELECT id FROM files WHERE lane = ? AND path = ? AND part = ?",
                       (lane, path, part)).fetchone()
    if row is not None:
        update_file(conn, row[0], touched=touched, **fields)
        return int(row[0])
    values = {"lane": lane, "path": path, "part": part, **fields}
    names = list(values)
    cursor = conn.execute(
        f"INSERT INTO files ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
        [values[name] for name in names])
    return int(cursor.lastrowid)


def update_file(conn: sqlite3.Connection, file_id: int, *, touched: set[int],
                **fields: Any) -> None:
    """Change the given columns of one `files` row.

    When `first_ts`, `size`, `rank`, `path`, `part` or `excluded` changes, the file's keys
    go into `touched`, so the claim is worked out again for a reused file whose import mark
    or rank changed as for one that was read. A missing row raises `KeyError`.
    """
    _require_transaction(conn)
    _check_columns(fields)
    if not fields:
        return
    names = list(fields)
    old = conn.execute(f"SELECT {', '.join(names)} FROM files WHERE id = ?",
                       (file_id,)).fetchone()
    if old is None:
        raise KeyError(f"no files row {file_id}")
    changed = [name for index, name in enumerate(names) if old[index] != fields[name]]
    if not changed:
        return
    if ORDER_COLUMNS.intersection(changed):
        touched.update(file_keys(conn, file_id))
    conn.execute(f"UPDATE files SET {', '.join(f'{name} = ?' for name in changed)} "
                 "WHERE id = ?", [*(fields[name] for name in changed), file_id])


def delete_files(conn: sqlite3.Connection, file_ids: Iterable[int], *,
                 touched: set[int]) -> int:
    """Delete `files` rows with their requests, marks, prompts and loads; their keys go
    into `touched` first. Returns how many rows went."""
    _require_transaction(conn)
    count = 0
    for file_id in set(file_ids):
        touched.update(file_keys(conn, file_id))
        count += conn.execute("DELETE FROM files WHERE id = ?", (file_id,)).rowcount
    return count


def file_keys(conn: sqlite3.Connection, file_id: int) -> list[int]:
    """Every key one file holds: its requests' and its loads'."""
    return [row[0] for row in conn.execute(
        "SELECT key FROM requests WHERE file_id = ? UNION ALL "
        "SELECT key FROM loads WHERE file_id = ?", (file_id, file_id))]


def _check_columns(fields: Mapping[str, Any]) -> None:
    unknown = sorted(set(fields) - set(FILE_COLUMNS))
    if unknown:
        raise ValueError(f"not a files column: {', '.join(unknown)}")


# --- requests ---------------------------------------------------------------------------

class RequestRow(NamedTuple):
    """One `requests` row, less its file and its claim."""

    key: int
    seq: int
    ts: float | None
    model: str | None
    response_model: str | None
    provider: str | None
    input: int | None
    cache_read: int | None
    cache_write: int | None
    cache_write_1h: int | None
    output: int | None
    reasoning: int | None
    service_tier: str | None
    speed: str | None
    harness_cost: float | None
    sidechain: int
    synthetic: int
    turn_id: str | None
    agent_id: str | None
    unknown: str | None
    context_window: int | None = None
    carried: int = 0


#: The token columns and the sessions `Request` field each is read from.
TOKEN_COLUMNS: dict[str, str] = {
    "input": "input_tokens",
    "cache_read": "cache_read_input_tokens",
    "cache_write": "cache_creation_input_tokens",
    "cache_write_1h": "cache_creation_1h_input_tokens",
    "output": "output_tokens",
    "reasoning": "reasoning_output_tokens",
}


def unknown_columns(value: str | None) -> list[str]:
    """The token columns a row's `unknown` names (it is comma-separated, in
    `TOKEN_COLUMNS` order)."""
    return value.split(",") if value else []


def request_row(request: Request, *, lane: str, path: str) -> RequestRow:
    """The row one sessions `Request` read from `path` in `lane` becomes.

    The key is `keys.request_key`. A file-local id is qualified by `lane` and `path`. An
    Antigravity id (`planner:`) is qualified by the request's `session_id`, and by
    `lane` and `path` when it has none.
    `seq` orders the source's requests as sessions' `at` does: a file's request takes its
    line number; an OpenCode request (no line) takes its `start_time` in milliseconds,
    else its `time`, else 0. A token count sessions reports unknown, or as null, is NULL
    and named in `unknown`; 0 stays 0. `context_window` is the window the harness
    reported, when it gave a whole number. Every other unknown fact is NULL, and an
    unknown `sidechain` or `synthetic` is 0. `carried` is 1 only when sessions marked the
    request as copied from a fork's parent: a Claude transcript's `forkedFrom` object in
    the request's `extra`, or the carried fact sessions' Pi reader sets
    (`moxi_sessions.api.pi.is_carried`), read on every read, never from a fork marker.
    """
    unknown = [column for column, name in TOKEN_COLUMNS.items()
               if not _is_count(getattr(request, name))]
    return RequestRow(
        key=request_key(request.harness, request.request_id, lane=lane, path=path,
                        session=_session_id(request.session_id)),
        seq=_seq(request),
        ts=_number(request.time),
        model=_text(request.model),
        response_model=_text(request.response_model),
        provider=_text(request.provider),
        **{column: _count(getattr(request, name)) for column, name in TOKEN_COLUMNS.items()},
        service_tier=_text(request.service_tier),
        speed=_text(request.speed),
        harness_cost=_number(request.cost_usd),
        sidechain=1 if request.sidechain is True else 0,
        synthetic=1 if request.synthetic is True else 0,
        turn_id=_text(request.turn_id),
        agent_id=_text(request.agent_id),
        unknown=",".join(unknown) or None,
        context_window=_count(request.context_window),
        carried=1 if _carried(request) else 0,
    )


def _carried(request: Request) -> bool:
    if request.harness == "claude":
        return (isinstance(request.extra, Mapping)
                and isinstance(request.extra.get("forkedFrom"), Mapping))
    if request.harness == "pi":
        from moxi_sessions.api import pi

        return pi.is_carried(request)
    return False


def _seq(request: Request) -> int:
    line = request.at.get("line") if request.at else None
    if isinstance(line, int) and not isinstance(line, bool):
        return line
    for value in (request.start_time, request.time):
        number = _number(value)
        if number is not None:
            return int(round(number * 1000))
    return 0


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _count(value: Any) -> int | None:
    return value if _is_count(value) else None


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _session_id(value: Any) -> str | None:
    """A conversation id a request key can qualify with, or None when `value` is none."""
    if isinstance(value, str) and value:
        return value
    return None


def _text(value: Any) -> str | None:
    if value is None or not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return None
    return str(value)


_REQUEST_COLUMNS = ("file_id", *RequestRow._fields)
_UPSERT = (f"INSERT INTO requests ({', '.join(_REQUEST_COLUMNS)}) "
           f"VALUES ({', '.join('?' * len(_REQUEST_COLUMNS))}) "
           "ON CONFLICT (file_id, key) DO UPDATE SET "
           + ", ".join(f"{name} = excluded.{name}" for name in RequestRow._fields
                       if name != "key"))


def upsert_requests(conn: sqlite3.Connection, file_id: int, rows: Iterable[RequestRow], *,
                    touched: set[int]) -> int:
    """Write each row under `file_id`, replacing the copy already there with its key, so a
    request that comes again leaves one row. Every key goes into `touched`. Returns how
    many rows were written."""
    _require_transaction(conn)
    count = 0

    def params():
        nonlocal count
        for row in rows:
            touched.add(row.key)
            count += 1
            yield (file_id, *row)

    conn.executemany(_UPSERT, params())
    return count


def delete_requests(conn: sqlite3.Connection, file_ids: Iterable[int], *,
                    touched: set[int]) -> int:
    """Delete every request of the given files (a `reset` from sessions); their keys go
    into `touched` first. The `files` rows stay. Returns how many requests went."""
    _require_transaction(conn)
    count = 0
    for file_id in set(file_ids):
        touched.update(file_keys(conn, file_id))
        count += conn.execute("DELETE FROM requests WHERE file_id = ?", (file_id,)).rowcount
    return count


# --- marks ----------------------------------------------------------------------------

#: The one marker kind the index keeps.
COMPACTION = "compaction"


class MarkRow(NamedTuple):
    """One `marks` row, less its file: where it sits among the file's requests (`seq`, on
    the same scale as theirs), its kind, its time and, for a compaction, its trigger and
    the context it began with, each None when the harness did not say."""

    seq: int
    kind: str
    ts: float | None
    trigger: str | None
    pre_tokens: int | None


def mark_row(marker: Any, *, seq: int) -> MarkRow:
    """The row a sessions compaction `Marker` becomes, at `seq`."""
    fields = getattr(marker, "fields", None) or {}
    return MarkRow(seq=seq, kind=COMPACTION, ts=_number(marker.time),
                   trigger=_text(fields.get("trigger")),
                   pre_tokens=_count(fields.get("pre_tokens")))


def marker_line(marker: Any) -> int | None:
    """A file's marker's line, the `seq` its row takes; None outside a file."""
    line = marker.at.get("line") if marker.at else None
    return line if isinstance(line, int) and not isinstance(line, bool) else None


_UPSERT_MARK = ("INSERT INTO marks (file_id, seq, kind, ts, trigger, pre_tokens) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (file_id, seq, kind) DO UPDATE SET "
                "ts = excluded.ts, trigger = excluded.trigger, "
                "pre_tokens = excluded.pre_tokens")


def upsert_marks(conn: sqlite3.Connection, file_id: int, marks: Iterable[MarkRow]) -> int:
    """Write each mark under `file_id`, replacing one already at its `(seq, kind)`, so a
    marker read twice leaves one row. Returns how many were written."""
    _require_transaction(conn)
    rows = [(file_id, *mark) for mark in marks]
    conn.executemany(_UPSERT_MARK, rows)
    return len(rows)


def delete_marks(conn: sqlite3.Connection, file_ids: Iterable[int]) -> int:
    """Delete every mark of the given files; the rows stay. Returns how many went."""
    _require_transaction(conn)
    count = 0
    for file_id in set(file_ids):
        count += conn.execute("DELETE FROM marks WHERE file_id = ?", (file_id,)).rowcount
    return count


def settle_marks(conn: sqlite3.Connection, *, lane: str, path: str | None = None) -> None:
    """Every row of `lane` (of `path` only, when given) holds its markers: `marks_read =
    1`, for a read of the lane's one source from no cursor."""
    _require_transaction(conn)
    where, args = _lane_path(lane, path)
    conn.execute(f"UPDATE files SET marks_read = 1 WHERE {where} AND marks_read != 1", args)


def _lane_path(lane: str, path: str | None) -> tuple[str, tuple[str, ...]]:
    if path is None:
        return "lane = ?", (lane,)
    return "lane = ? AND path = ?", (lane, path)


# --- prompts ----------------------------------------------------------------------------

def add_prompts(conn: sqlite3.Connection, file_id: int, turn_ids: Iterable[str]) -> int:
    """Store each prompt id under `file_id`; one already there is left as it is, so a
    prompt that two reads both meet is one row. Returns how many were new."""
    _require_transaction(conn)
    before = conn.total_changes
    conn.executemany("INSERT OR IGNORE INTO prompts (file_id, turn_id) VALUES (?, ?)",
                     [(file_id, turn_id) for turn_id in turn_ids])
    return conn.total_changes - before


def delete_prompts(conn: sqlite3.Connection, file_ids: Iterable[int]) -> int:
    """Delete every prompt id of the given files; the rows stay. Returns how many went."""
    _require_transaction(conn)
    count = 0
    for file_id in set(file_ids):
        count += conn.execute("DELETE FROM prompts WHERE file_id = ?", (file_id,)).rowcount
    return count


# --- loads ------------------------------------------------------------------------------

#: The `via` of a record sessions hands for a load it can't count.
UNSURE = "unsure"


class LoadRow(NamedTuple):
    """One `loads` row, less its file and its claim: sessions' `SkillLoad` as the index
    keeps it. `load_id` is the harness's id for the load (the `id` column); `copy`,
    `final` and `ok` are 0 or 1, `ok` NULL while the outcome is unknown; `turn`, `agent`
    and `at` are the record's `turn_id`, `agent_id` and `time`, NULL when unknown."""

    key: int
    load_id: str
    harness: str
    name: str | None
    skill_dir: str | None
    via: str
    why: str | None
    copy: int
    final: int
    turn: str | None
    agent: str | None
    at: float | None
    ok: int | None


#: Each `LoadRow` field's column.
LOAD_COLUMNS = ("key", "id", "harness", "name", "dir", "via", "why", "copy", "final",
                "turn", "agent", "at", "ok")


def load_row(load: Any, *, lane: str, path: str) -> LoadRow:
    """The row one sessions `SkillLoad` read from `path` in `lane` becomes.

    The key is `keys.load_key` over the load's id; an `unsure` record's is
    `keys.unsure_key`, over its id and where it sits, since it is no load and nothing
    else may claim it. A name that is not text is NULL."""
    load_id = str(load.id or "")
    if load.via == UNSURE:
        place = ",".join(f"{name}={load.at[name]}" for name in sorted(load.at or {}))  # noqa: MX7 -- at maps source positions
        key = unsure_key(load.harness, load_id, place, lane=lane, path=path)
    else:
        key = load_key(load.harness, load_id, lane=lane, path=path)
    ok = load.ok
    return LoadRow(
        key=key, load_id=load_id, harness=load.harness,
        name=load.name if isinstance(load.name, str) else None,
        skill_dir=load.dir if isinstance(load.dir, str) and load.dir else None,
        via=str(load.via), why=_text(load.why),
        copy=1 if load.copy is True else 0, final=0 if load.final is False else 1,
        turn=_text(load.turn_id), agent=_text(load.agent_id), at=_number(load.time),
        ok=None if ok is None else (1 if ok is True else 0))


_UPSERT_LOAD = (f"INSERT INTO loads (file_id, {', '.join(LOAD_COLUMNS)}) "
                f"VALUES ({', '.join('?' * (len(LOAD_COLUMNS) + 1))}) "
                "ON CONFLICT (file_id, key) DO UPDATE SET "
                + ", ".join(f"{name} = excluded.{name}" for name in LOAD_COLUMNS
                            if name != "key"))


def upsert_loads(conn: sqlite3.Connection, file_id: int, rows: Iterable[LoadRow], *,
                 touched: set[int]) -> int:
    """Write each load under `file_id`, replacing the row already there with its key, so
    a load handed again (its outcome or folder come later) or written twice in one file
    leaves one row, the later. Every key goes into `touched`. Returns how many were
    written."""
    _require_transaction(conn)
    count = 0

    def params():
        nonlocal count
        for row in rows:
            touched.add(row.key)
            count += 1
            yield (file_id, *row)

    conn.executemany(_UPSERT_LOAD, params())
    return count


def delete_loads(conn: sqlite3.Connection, file_ids: Iterable[int], *,
                 touched: set[int]) -> int:
    """Delete every load of the given files; their keys go into `touched` first. The
    `files` rows stay. Returns how many loads went."""
    _require_transaction(conn)
    count = 0
    for file_id in set(file_ids):
        touched.update(row[0] for row in conn.execute(
            "SELECT key FROM loads WHERE file_id = ?", (file_id,)))
        count += conn.execute("DELETE FROM loads WHERE file_id = ?", (file_id,)).rowcount
    return count


def settle_loads(conn: sqlite3.Connection, *, lane: str, version: int,
                 path: str | None = None) -> None:
    """Every row of `lane` (of `path` only, when given) holds its loads as `version` reads
    them, for a read of the lane's one source from no cursor."""
    _require_transaction(conn)
    where, args = _lane_path(lane, path)
    conn.execute(f"UPDATE files SET loads_read = ? WHERE {where} AND loads_read != ?",
                 (version, *args, version))


# --- the claim --------------------------------------------------------------------------

def claim(conn: sqlite3.Connection, keys: Iterable[int]) -> int:
    """Work out the claim again for `keys`, in `requests` and in `loads`: every copy of
    each key, wherever its file and time fall, takes `won = 0`, and the copy the claim's
    order puts first takes `won = 1`. Run it, inside the transaction that made the
    changes, with the `touched` set every write here filled. Returns how many rows' `won`
    changed."""
    _require_transaction(conn)
    keys = set(keys)
    if not keys:
        return 0
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS claim_keys (key INTEGER PRIMARY KEY)")
    conn.execute("DELETE FROM temp.claim_keys")
    conn.executemany("INSERT INTO temp.claim_keys (key) VALUES (?)", ((k,) for k in keys))
    try:
        return _settle(conn, scoped=True)
    finally:
        conn.execute("DELETE FROM temp.claim_keys")


def claimed_within(where: str, args: Sequence[Any]) -> tuple[str, list[Any]]:
    """A `SELECT` whose rows are the `(file_id, key)` of the `claimed` view's rows that
    meet `where`, and its arguments. `where` is a condition over a request `r` and its
    file `f`, with `args` for its `?`s.

    The view numbers every request in the index before any filter applies, so reading it
    for one session takes seconds on a large index. This numbers only the copies of the
    keys that have a copy meeting `where` (every copy of such a key, so each key's claim
    is the view's), then keeps the first copy where it meets `where` too: the view's rows
    under the same filter, at a cost that follows the filter's rows."""
    sql = (
        "SELECT file_id, key FROM ("
        " SELECT r.file_id, r.key,"
        f" ROW_NUMBER() OVER (PARTITION BY r.key ORDER BY {CLAIM_ORDER}) AS claim_n,"
        f" ({where}) AS hit"
        " FROM requests r JOIN files f ON f.id = r.file_id"
        " WHERE f.excluded IS NULL AND r.key IN ("
        "  SELECT r.key FROM requests r JOIN files f ON f.id = r.file_id"
        f"  WHERE f.excluded IS NULL AND ({where})))"
        " WHERE claim_n = 1 AND hit")
    return sql, [*args, *args]


def claim_all(conn: sqlite3.Connection) -> int:
    """Work out every key's claim, requests' and loads', as a rebuild ends. Returns how
    many rows changed."""
    _require_transaction(conn)
    return _settle(conn, scoped=False)


def _settle(conn: sqlite3.Connection, *, scoped: bool) -> int:
    return (_settle_table(conn, "requests", "r", CLAIM_ORDER, scoped=scoped)
            + _settle_table(conn, "loads", "l", LOAD_CLAIM_ORDER, scoped=scoped))


def _settle_table(conn: sqlite3.Connection, table: str, alias: str, order: str, *,
                  scoped: bool) -> int:
    within = f" AND {alias}.key IN (SELECT key FROM temp.claim_keys)" if scoped else ""
    own = " AND key IN (SELECT key FROM temp.claim_keys)" if scoped else ""
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS claim_won "
                 "(key INTEGER PRIMARY KEY, file_id INTEGER NOT NULL)")
    conn.execute("DELETE FROM temp.claim_won")
    try:
        conn.execute(
            "INSERT INTO temp.claim_won (key, file_id) "
            "SELECT key, file_id FROM ("
            f"  SELECT {alias}.key, {alias}.file_id, ROW_NUMBER() OVER ("
            f"   PARTITION BY {alias}.key ORDER BY {order}) AS claim_n"
            f"  FROM {table} {alias} JOIN files f ON f.id = {alias}.file_id"
            f"  WHERE f.excluded IS NULL{within}) "
            "WHERE claim_n = 1")
        # `+won` keeps SQLite on the key index: the won index would walk every claim
        lost = conn.execute(
            f"UPDATE {table} SET won = 0 WHERE +won = 1" + own + " AND NOT EXISTS ("
            "SELECT 1 FROM temp.claim_won w "
            f"WHERE w.key = {table}.key AND w.file_id = {table}.file_id)").rowcount
        gained = conn.execute(
            f"UPDATE {table} SET won = 1 WHERE +won = 0" + own + " AND (file_id, key) IN ("
            "SELECT file_id, key FROM temp.claim_won)").rowcount
    finally:
        conn.execute("DELETE FROM temp.claim_won")
    return lost + gained


def duplicates(conn: sqlite3.Connection, *, lanes: Iterable[str] | None = None,
               limit: int | None = None) -> list[dict[str, Any]]:
    """The files whose every request another file claims, each named as a duplicate of
    the file that claims its first request (lowest `seq`, then key), in lane and path
    order. A file left out as imported is not one. `lanes` keeps the duplicates in those
    lanes; `limit` keeps the first so many. Each is a dict of `lane`, `path`, `part`,
    `session_id`, `requests` (its count) and `of_lane`, `of_path`, `of_part`."""
    where, args = "", []
    if lanes is not None:
        lanes = list(lanes)
        if not lanes:
            return []
        where = f" AND f.lane IN ({','.join('?' * len(lanes))})"
        args.extend(lanes)
    # `+won` keeps SQLite on each file's primary key and on the key index. With no stats,
    # it takes the won index for `won = 1`, which nearly every row matches, so each file
    # would walk every claimed row: minutes on a large index, where this way reads each
    # file's own rows once.
    sql = (
        "SELECT f.lane, f.path, f.part, f.session_id,"
        " (SELECT count(*) FROM requests c WHERE c.file_id = f.id) AS requests,"
        " w.lane AS of_lane, w.path AS of_path, w.part AS of_part"
        " FROM files f"
        " JOIN requests rw ON rw.key = (SELECT r.key FROM requests r WHERE r.file_id = f.id"
        "                               ORDER BY r.seq, r.key LIMIT 1) AND +rw.won = 1"
        " JOIN files w ON w.id = rw.file_id"
        " WHERE f.excluded IS NULL AND w.id != f.id"
        " AND NOT EXISTS (SELECT 1 FROM requests x WHERE x.file_id = f.id AND +x.won = 1)"
        + where + " ORDER BY f.lane, f.path, f.part")
    if limit is not None:
        sql += " LIMIT ?"
        args.append(limit)
    return [dict(zip(("lane", "path", "part", "session_id", "requests", "of_lane",
                      "of_path", "of_part"), row))
            for row in conn.execute(sql, args)]


@contextmanager
def bulk_load(conn: sqlite3.Connection) -> Iterator[None]:
    """Drop the `requests` table's secondary indexes for a load inside the caller's
    transaction, and make them again, from the same SQL, when it ends without an error.
    A rebuild writes every row, and loading them with the indexes off and building each
    index once is faster than keeping them up to date row by row. On an error the
    caller's rollback brings the indexes back with everything else."""
    _require_transaction(conn)
    found = conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'index' "
                         "AND tbl_name = 'requests' AND sql IS NOT NULL").fetchall()
    for name, _sql in found:
        conn.execute(f'DROP INDEX "{name}"')
    yield
    for _name, sql in found:
        conn.execute(sql)


def check(conn: sqlite3.Connection) -> list[int]:
    """The keys whose stored claim differs from the `claimed` view, or a load's from the
    `claimed_loads` view, over the whole index, sorted; empty when they agree. An index
    before version 5 has no loads to compare."""
    loads = ("UNION "
             "SELECT key FROM (SELECT file_id, key FROM loads WHERE won = 1 "
             "                 EXCEPT SELECT file_id, key FROM claimed_loads) "
             "UNION "
             "SELECT key FROM (SELECT file_id, key FROM claimed_loads "
             "                 EXCEPT SELECT file_id, key FROM loads WHERE won = 1) "
             ) if _has_table(conn, "loads") else ""
    return [row[0] for row in conn.execute(
        "SELECT key FROM (SELECT file_id, key FROM requests WHERE won = 1 "
        "                 EXCEPT SELECT file_id, key FROM claimed) "
        "UNION "
        "SELECT key FROM (SELECT file_id, key FROM claimed "
        "                 EXCEPT SELECT file_id, key FROM requests WHERE won = 1) "
        + loads + "ORDER BY key")]


def _require_transaction(conn: sqlite3.Connection) -> None:
    if not conn.in_transaction:
        raise StoreError("the index is written only inside moxi.store.transaction(conn)")


__all__ = [
    "INDEX_FILE", "LOCK_FILE", "META_INDEX_VERSION", "META_LAST_PASS", "META_LANES",
    "META_PASS_STARTED",
    "CLAIM_ORDER", "CLOUD_LANE", "STEPS", "INDEX_VERSION", "Step", "Migration", "MigrationRefused",
    "CARRIED_STEP", "repair_carried",
    "FILE_COLUMNS", "ORDER_COLUMNS", "TOKEN_COLUMNS", "RequestRow",
    "index_path", "lock_path", "connect", "migrate", "open_index", "lanes_with_rows",
    "cursor_meta_key", "get_meta", "set_meta", "all_meta",
    "get_file", "files", "upsert_file", "update_file", "delete_files", "file_keys",
    "request_row", "unknown_columns", "upsert_requests", "delete_requests",
    "COMPACTION", "MarkRow", "mark_row", "marker_line", "upsert_marks", "delete_marks",
    "settle_marks", "add_prompts", "delete_prompts", "claim", "claim_all", "check",
    "claimed_within",
    "LOAD_CLAIM_ORDER", "UNSURE", "LoadRow", "LOAD_COLUMNS", "load_row", "upsert_loads",
    "delete_loads", "settle_loads",
]
