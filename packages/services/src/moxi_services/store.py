"""services' store: the user's rows, written and adopted, in one SQLite file.

The store is `services.db` in services' data directory. Module rows are never stored:
they come from the modules' declarations. Only a module daemon's stop by hand is, in
`module_stops`, by the row's id.

Reads never write: they never create the store, never migrate it and never change a byte
of it. A missing store is an empty list. A store this code can't read raises
`Unreadable`; one written by a newer services raises `TooNew` (exit 3); a migration the
core refuses raises `UpgradeRefused` (exit 3) carrying that refusal's own text; one
locked past the wait raises `Busy` (exit 75).

Every write goes through `writing()`, one sequence in this order:

1. `moxi.store.connect(path)`, which creates the file private to its owner and in WAL
   mode on the first write;
2. `moxi.store.migrate(conn, STEPS)`, each step with its version bump in its own
   transaction, before and outside the write's transaction;
3. one `moxi.store.transaction(conn)` holding the write, which reads the schema version
   again under its lock and writes nothing when another release migrated the store past
   this code in between;
4. close.

The row writes below run inside that transaction, given its connection. A caller that
also acts on the supervisor takes the core lock before the write and holds no
transaction across a supervisor call: each write here is one short transaction.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TypeVar

import moxi.paths
import moxi.store

from . import rows as _rows
from .errors import Busy, Refused, TooNew, Unreadable, UpgradeRefused
from .rows import COLUMNS, MODULE, UserRow

T = TypeVar("T")

#: The store's file name in services' data directory.
FILE = "services.db"

#: The schema, one step per version: step n takes the store from version n-1 to n.
STEPS: tuple[str, ...] = (
    """
    CREATE TABLE services (
        name      TEXT PRIMARY KEY,
        form      TEXT NOT NULL CHECK (form IN ('written', 'adopted')),
        kind      TEXT NOT NULL CHECK (kind IN ('daemon', 'timer')),
        argv      TEXT,
        cwd       TEXT,
        unit      TEXT,
        every     TEXT,
        at        TEXT,
        days      TEXT,
        enabled   INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
        removing  INTEGER NOT NULL DEFAULT 0 CHECK (removing IN (0, 1)),
        stopped   TEXT,
        health    TEXT,
        project   TEXT,
        launches_session INTEGER NOT NULL DEFAULT 0 CHECK (launches_session IN (0, 1)),
        platform  TEXT NOT NULL CHECK (platform IN ('linux', 'darwin', 'win32')),
        doc       TEXT NOT NULL DEFAULT '',
        created   TEXT NOT NULL,
        changed   TEXT NOT NULL,
        changed_by TEXT NOT NULL,
        CHECK ((form = 'written') = (argv IS NOT NULL)),
        CHECK ((form = 'adopted') = (unit IS NOT NULL)),
        CHECK ((form = 'written' AND kind = 'timer') = (every IS NOT NULL OR at IS NOT NULL)),
        CHECK (every IS NULL OR at IS NULL),
        CHECK (days IS NULL OR at IS NOT NULL)
    );
    """,
    """
    CREATE TABLE module_stops (
        id         TEXT PRIMARY KEY,
        stopped    TEXT NOT NULL,
        changed    TEXT NOT NULL,
        changed_by TEXT NOT NULL
    );
    """,
    # A written timer has a schedule, a daemon has none, and an adopted timer may have
    # one: the schedule its unit runs on, recorded and never written into the unit.
    # SQLite can't alter a check, so the table is made again and every row copied.
    """
    CREATE TABLE services_next (
        name      TEXT PRIMARY KEY,
        form      TEXT NOT NULL CHECK (form IN ('written', 'adopted')),
        kind      TEXT NOT NULL CHECK (kind IN ('daemon', 'timer')),
        argv      TEXT,
        cwd       TEXT,
        unit      TEXT,
        every     TEXT,
        at        TEXT,
        days      TEXT,
        enabled   INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
        removing  INTEGER NOT NULL DEFAULT 0 CHECK (removing IN (0, 1)),
        stopped   TEXT,
        health    TEXT,
        project   TEXT,
        launches_session INTEGER NOT NULL DEFAULT 0 CHECK (launches_session IN (0, 1)),
        platform  TEXT NOT NULL CHECK (platform IN ('linux', 'darwin', 'win32')),
        doc       TEXT NOT NULL DEFAULT '',
        created   TEXT NOT NULL,
        changed   TEXT NOT NULL,
        changed_by TEXT NOT NULL,
        CHECK ((form = 'written') = (argv IS NOT NULL)),
        CHECK ((form = 'adopted') = (unit IS NOT NULL)),
        CHECK (form = 'adopted' OR kind = 'daemon' OR every IS NOT NULL OR at IS NOT NULL),
        CHECK (kind = 'timer' OR (every IS NULL AND at IS NULL)),
        CHECK (every IS NULL OR at IS NULL),
        CHECK (days IS NULL OR at IS NOT NULL)
    );
    INSERT INTO services_next (name, form, kind, argv, cwd, unit, every, at, days, enabled,
                               removing, stopped, health, project, launches_session,
                               platform, doc, created, changed, changed_by)
        SELECT name, form, kind, argv, cwd, unit, every, at, days, enabled, removing,
               stopped, health, project, launches_session, platform, doc, created,
               changed, changed_by
        FROM services;
    DROP TABLE services;
    ALTER TABLE services_next RENAME TO services;
    """,
    # A triggered row is a service another unit's run starts. It is adopted, stored on,
    # and has no schedule. SQLite can't alter a check, so the table is made again and
    # every row copied.
    """
    CREATE TABLE services_next (
        name      TEXT PRIMARY KEY,
        form      TEXT NOT NULL CHECK (form IN ('written', 'adopted')),
        kind      TEXT NOT NULL CHECK (kind IN ('daemon', 'timer', 'triggered')),
        argv      TEXT,
        cwd       TEXT,
        unit      TEXT,
        every     TEXT,
        at        TEXT,
        days      TEXT,
        enabled   INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
        removing  INTEGER NOT NULL DEFAULT 0 CHECK (removing IN (0, 1)),
        stopped   TEXT,
        health    TEXT,
        project   TEXT,
        launches_session INTEGER NOT NULL DEFAULT 0 CHECK (launches_session IN (0, 1)),
        platform  TEXT NOT NULL CHECK (platform IN ('linux', 'darwin', 'win32')),
        doc       TEXT NOT NULL DEFAULT '',
        created   TEXT NOT NULL,
        changed   TEXT NOT NULL,
        changed_by TEXT NOT NULL,
        CHECK ((form = 'written') = (argv IS NOT NULL)),
        CHECK ((form = 'adopted') = (unit IS NOT NULL)),
        CHECK (form = 'adopted' OR kind = 'daemon' OR every IS NOT NULL OR at IS NOT NULL),
        CHECK (kind = 'timer' OR (every IS NULL AND at IS NULL)),
        CHECK (every IS NULL OR at IS NULL),
        CHECK (days IS NULL OR at IS NOT NULL),
        CHECK (kind != 'triggered' OR enabled = 1)
    );
    INSERT INTO services_next (name, form, kind, argv, cwd, unit, every, at, days, enabled,
                               removing, stopped, health, project, launches_session,
                               platform, doc, created, changed, changed_by)
        SELECT name, form, kind, argv, cwd, unit, every, at, days, enabled, removing,
               stopped, health, project, launches_session, platform, doc, created,
               changed, changed_by
        FROM services;
    DROP TABLE services;
    ALTER TABLE services_next RENAME TO services;
    """,
    # Approvals: a request to turn a row on (at most one waiting per row, and no two
    # waiting with one code), an approval of a row's digest (at most one standing per
    # row) with its use, pause and end, and a decline kept by the row's id.
    """
    CREATE TABLE requests (
        id         TEXT PRIMARY KEY,
        row        TEXT NOT NULL,
        digest     TEXT NOT NULL,
        code       TEXT NOT NULL,
        block      TEXT NOT NULL,
        asked_by   TEXT NOT NULL,
        asked      TEXT NOT NULL,
        ended      TEXT,
        end_reason TEXT,
        CHECK ((ended IS NULL) = (end_reason IS NULL))
    );
    CREATE UNIQUE INDEX requests_waiting ON requests (row) WHERE ended IS NULL;
    CREATE UNIQUE INDEX requests_code ON requests (code) WHERE ended IS NULL;
    CREATE TABLE approvals (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        row        TEXT NOT NULL,
        digest     TEXT NOT NULL,
        way        TEXT NOT NULL CHECK (way IN ('terminal', 'comms')),
        pointer    TEXT,
        given      TEXT NOT NULL,
        given_by   TEXT NOT NULL,
        used       TEXT,
        used_by    TEXT,
        paused     TEXT,
        paused_by  TEXT,
        ended      TEXT,
        end_reason TEXT,
        CHECK ((ended IS NULL) = (end_reason IS NULL)),
        CHECK ((way = 'comms') = (pointer IS NOT NULL))
    );
    CREATE UNIQUE INDEX approvals_standing ON approvals (row) WHERE ended IS NULL;
    CREATE TABLE declines (
        row         TEXT PRIMARY KEY,
        digest      TEXT NOT NULL,
        declined    TEXT NOT NULL,
        declined_by TEXT NOT NULL,
        live        INTEGER NOT NULL DEFAULT 1 CHECK (live IN (0, 1))
    );
    """,
)

#: The schema version this code writes.
VERSION = len(STEPS)
#: The schema versions this code reads as they are. A version-1 store has no module
#: stops; a store before version 3 holds no adopted timer's schedule; a store before
#: version 4 holds no triggered kind; a store before version 5 holds no approvals.
READS = frozenset({1, 2, 3, 4, 5})
#: How long a read or a write waits for another writer's lock, in seconds, before `Busy`.
TIMEOUT = 5.0

_SELECT = f"SELECT {', '.join(COLUMNS)} FROM services"
_INSTALL = "run `moxi install services`, which migrates the store"


def path() -> str:
    """The store's file."""
    return os.path.join(str(moxi.paths.Layout(MODULE).data_dir()), FILE)


def now() -> str:
    """The time now, UTC, ISO 8601 with `Z`."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: MX7 -- a stored UTC stamp


# --- errors -----------------------------------------------------------------------------

def _is_busy(exc: sqlite3.Error) -> bool:
    code = getattr(exc, "sqlite_errorcode", None)
    if code is not None:
        return code & 0xFF in (5, 6)  # SQLITE_BUSY, SQLITE_LOCKED
    text = str(exc).lower()
    return "locked" in text or "busy" in text


def unreadable(where: str, exc: BaseException) -> Unreadable:
    """The error for a store at `where` that failed with `exc`."""
    if isinstance(exc, sqlite3.Error) and _is_busy(exc):
        return Busy(path=where)
    if isinstance(exc, PermissionError) or "permission" in str(exc).lower():
        return Unreadable(f"the services store {where} can't be read ({exc})",
                          "give your user read and write access to it", where)
    return Unreadable(f"the services store {where} can't be read ({exc})",
                      "move the file aside and add the services again, or restore it "
                      "from a backup", where)


# --- reading ----------------------------------------------------------------------------

def _read(where: str | None, fn: Callable[[sqlite3.Connection, int], T], empty: T, *,
          strict: bool = False) -> T:
    """`fn(conn, version)` on the store at `where`, or `empty` when there is no store yet.
    Never writes.

    A missing store is `empty`. So is one a first write has created and not yet set up
    (an empty file, or schema version 0), unless `strict`: then that store raises
    `Unreadable`. Raises `Unreadable`, `TooNew` or `Busy` when the store can't be read."""
    where = where or path()
    try:
        is_empty = os.path.getsize(where) == 0
    except FileNotFoundError:
        return empty
    except OSError as exc:
        raise unreadable(where, exc) from exc
    if is_empty:
        # Created a moment ago by a write that hasn't set it up yet. `connect` would
        # switch an empty file to WAL, which is a write.
        _not_set_up(where, strict=strict)
        return empty
    try:
        conn = moxi.store.connect(where, create=False, timeout_s=TIMEOUT)
    except moxi.store.StoreError as exc:
        if not os.path.exists(where):
            return empty
        raise unreadable(where, exc) from exc
    except (sqlite3.Error, OSError) as exc:
        raise unreadable(where, exc) from exc
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version == 0:
            _not_set_up(where, strict=strict)
            return empty
        if version > VERSION:
            raise TooNew(where, version, VERSION)
        if version not in READS:
            raise Unreadable(f"the services store {where} is at schema version {version}, "
                             "older than this version of moxi-services reads", _INSTALL,
                             where)
        return fn(conn, version)
    except Unreadable:
        raise
    except (sqlite3.Error, OSError, ValueError) as exc:
        raise unreadable(where, exc) from exc
    finally:
        conn.close()


def read_rows(where: str | None = None, *, strict: bool = False) -> list[UserRow]:
    """Every user row, by name. Never writes.

    A missing store has no rows. So does one a first write has created and not yet set
    up, unless `strict`: then that store raises `Unreadable`, so that only a missing file
    reads as no rows at all. Raises `Unreadable`, `TooNew` or `Busy` when the store can't
    be read."""
    return _read(where, lambda conn, _: [
        _rows.from_sql(row) for row in conn.execute(f"{_SELECT} ORDER BY name").fetchall()],
        [], strict=strict)


def read_module_stops(where: str | None = None) -> dict[str, str]:
    """Each module daemon's recorded stop by hand, UTC, by row id. Never writes. A
    missing store, and one at schema version 1, has none. Raises as `read_rows` does."""
    return _read(where, lambda conn, version: {} if version < 2 else dict(
        conn.execute("SELECT id, stopped FROM module_stops ORDER BY id").fetchall()), {})


def _not_set_up(where: str, *, strict: bool) -> None:
    if strict:
        raise Unreadable(f"the services store {where} is not set up yet: a write made it "
                         "and has not finished", "try again in a moment; if it stays, "
                         f"{_INSTALL}", where)


def get(name: str, where: str | None = None) -> UserRow | None:
    """The user row named `name`, or None."""
    for row in read_rows(where):
        if row.name == name:
            return row
    return None


def of_project(key: str, where: str | None = None) -> list[UserRow]:
    """The user rows whose project is `key`, ignoring case, by name."""
    wanted = key.casefold()
    return [row for row in read_rows(where)
            if row.project is not None and row.project.casefold() == wanted]


# --- writing ----------------------------------------------------------------------------

def _version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


@contextmanager
def writing(where: str | None = None) -> Iterator[sqlite3.Connection]:
    """The write sequence around a block: connect, migrate, one transaction, close.

    The block gets the connection inside the transaction; what it raises rolls the
    transaction back and is raised again (a SQLite error as `Busy` or `Unreadable`, except
    an `sqlite3.IntegrityError`, a store check the write broke, which is raised as it is)."""
    where = where or path()
    try:
        conn = moxi.store.connect(where, timeout_s=TIMEOUT)
    except (moxi.store.StoreError, sqlite3.Error, OSError) as exc:
        raise unreadable(where, exc) from exc
    try:
        try:
            moxi.store.migrate(conn, STEPS)
        except moxi.store.StoreUpgradeRefused as exc:
            raise UpgradeRefused(exc) from None
        except moxi.store.StoreTooNew as exc:
            raise TooNew(where, exc.version, exc.known) from None
        with moxi.store.transaction(conn):
            version = _version(conn)
            if version != VERSION:
                # Another release migrated it between this code's migration and its lock.
                raise TooNew(where, version, VERSION)
            yield conn
    except (Unreadable, sqlite3.IntegrityError):
        # A broken store check is a bug in the write, not a store that can't be read.
        raise
    except (sqlite3.Error, OSError) as exc:
        raise unreadable(where, exc) from exc
    finally:
        conn.close()


def write(fn: Callable[[sqlite3.Connection], T], where: str | None = None) -> T:
    """Run `fn(conn)` as one write (see `writing`) and return what it returned."""
    with writing(where) as conn:
        return fn(conn)


def migrate_existing(where: str | None = None) -> bool:
    """Migrate an existing store to this code's schema; make none. True when there was
    a store to migrate. `SETUP` calls it: the first write makes a missing store.
    Raises `Unreadable`, `UpgradeRefused`, `TooNew` or `Busy`."""
    where = where or path()
    try:
        if os.path.getsize(where) == 0:
            return False  # made a moment ago by a write that will migrate it
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise unreadable(where, exc) from exc
    try:
        conn = moxi.store.connect(where, create=False, timeout_s=TIMEOUT)
    except (moxi.store.StoreError, sqlite3.Error, OSError) as exc:
        raise unreadable(where, exc) from exc
    try:
        moxi.store.migrate(conn, STEPS)
    except moxi.store.StoreUpgradeRefused as exc:
        raise UpgradeRefused(exc) from None
    except moxi.store.StoreTooNew as exc:
        raise TooNew(where, exc.version, exc.known) from None
    except (sqlite3.Error, OSError) as exc:
        raise unreadable(where, exc) from exc
    finally:
        conn.close()
    return True


def fetch(conn: sqlite3.Connection, name: str) -> UserRow | None:
    """The row named `name` as this transaction sees it, or None."""
    row = conn.execute(f"{_SELECT} WHERE name = ?", (name,)).fetchone()
    return None if row is None else _rows.from_sql(row)


def _json(value) -> str | None:
    return None if value is None else json.dumps(list(value), ensure_ascii=False)


def _suggest(name: str, project: str | None) -> str:
    if project:
        stem = re.sub(r"[^a-z0-9]+", "-", project.lower()).strip("-")
        candidate = f"{stem}-{name}"
        if stem and _rows.is_name(candidate) and not name.startswith(stem + "-"):
            return f"try {candidate}"
    return "pick another name"


def insert(conn: sqlite3.Connection, *, name: str, form: str, kind: str, by: str,
           argv=None, cwd: str | None = None, unit: str | None = None,
           every: str | None = None, at=None, days=None, enabled: bool = False,
           health=None, project: str | None = None, launches_session: bool = False,
           platform: str | None = None, doc: str = "") -> UserRow:
    """Insert a user row and return it. `by` is who wrote it (`moxi services`, the page).

    Raises `Usage` (exit 2) for fields out of shape (see `moxi_services.rows`) and
    `Refused` (exit 3) when the name is taken: names are unique across projects."""
    platform = platform or sys.platform
    fields: dict[str, object] = dict(
        name=name, form=form, kind=kind, argv=argv, cwd=cwd, unit=unit, every=every,
        at=at, days=days, health=health, project=project, platform=platform, doc=doc)
    _rows.check_fields(fields)
    taken = fetch(conn, name)
    if taken is not None:
        where = f" (project {taken.project})" if taken.project else ""
        raise Refused(f"{name} is taken{where}; names are unique across projects",
                      _suggest(name, project))
    stamp = now()
    conn.execute(
        f"INSERT INTO services ({', '.join(COLUMNS)}) VALUES "
        f"({', '.join('?' for _ in COLUMNS)})",
        (name, form, kind, _json(argv), cwd, unit, every, _json(at), _json(days),
         int(bool(enabled)), 0, None, _json(health), project, int(bool(launches_session)),
         platform, doc, stamp, stamp, by))
    return fetch(conn, name)


def _set(conn: sqlite3.Connection, name: str, by: str, column: str, value) -> UserRow:
    cursor = conn.execute(
        f"UPDATE services SET {column} = ?, changed = ?, changed_by = ? WHERE name = ?",
        (value, now(), by, name))
    if cursor.rowcount == 0:
        raise Refused(f"no service is named {name!r}",
                      "`moxi services list` shows every row's id")
    return fetch(conn, name)


def set_enabled(conn: sqlite3.Connection, name: str, *, enabled: bool, by: str) -> UserRow:
    """Set a row's flag. Raises `Refused` when there is no such row."""
    return _set(conn, name, by, "enabled", int(bool(enabled)))


def set_removing(conn: sqlite3.Connection, name: str, *, removing: bool = True, by: str) -> UserRow:
    """Mark a row as being removed (its written unit is then no longer declared), or
    clear the mark. Raises `Refused` when there is no such row."""
    return _set(conn, name, by, "removing", int(bool(removing)))


def set_stopped(conn: sqlite3.Connection, name: str, when: str | None, *,
                by: str) -> UserRow:
    """Record a stop by hand at `when` (UTC, as `now()` gives it), or clear it with
    None. Raises `Refused` when there is no such row."""
    return _set(conn, name, by, "stopped", when)


def set_module_stop(conn: sqlite3.Connection, ident: str, when: str | None, *,
                    by: str) -> None:
    """Record a module daemon's stop by hand at `when` (UTC, as `now()` gives it), by its
    row id, or clear it with None."""
    if when is None:
        conn.execute("DELETE FROM module_stops WHERE id = ?", (ident,))
        return
    conn.execute(
        "INSERT INTO module_stops (id, stopped, changed, changed_by) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (id) DO UPDATE SET stopped = excluded.stopped, "
        "changed = excluded.changed, changed_by = excluded.changed_by",
        (ident, when, now(), by))


def delete(conn: sqlite3.Connection, name: str) -> bool:
    """Delete the row named `name`; True when there was one."""
    return conn.execute("DELETE FROM services WHERE name = ?", (name,)).rowcount > 0


# --- approvals --------------------------------------------------------------------------

@dataclass(frozen=True)
class Request:
    """A request to turn row `row` (its id) on: the digest it asks for, its code, the
    block shown, who asked and when (UTC), and when and why it ended (None while it
    waits)."""

    id: str
    row: str
    digest: str
    code: str
    block: str
    asked_by: str
    asked: str
    ended: str | None = None
    end_reason: str | None = None


@dataclass(frozen=True)
class Approval:
    """An approval of row `row` at `digest`: how it was given (`terminal` or `comms`),
    its pointer (`comms:<id>` for a message), when and by whom, its last use and pause,
    and when and why it ended (None while it stands)."""

    id: int
    row: str
    digest: str
    way: str
    pointer: str | None
    given: str
    given_by: str
    used: str | None = None
    used_by: str | None = None
    paused: str | None = None
    paused_by: str | None = None
    ended: str | None = None
    end_reason: str | None = None


@dataclass(frozen=True)
class Decline:
    """The operator's decline of row `row` at `digest`, when and by whom. `live` while it
    holds the retry back; a decline of a row since removed is only shown."""

    row: str
    digest: str
    declined: str
    declined_by: str
    live: bool = True


@dataclass(frozen=True)
class Ledger:
    """Every request, approval and decline, oldest first."""

    requests: tuple[Request, ...] = ()
    approvals: tuple[Approval, ...] = ()
    declines: tuple[Decline, ...] = ()

    def waiting(self, row: str) -> Request | None:
        """Row `row`'s waiting request, or None."""
        return next((r for r in self.requests if r.row == row and r.ended is None), None)

    def standing(self, row: str) -> Approval | None:
        """Row `row`'s standing approval, or None."""
        return next((a for a in self.approvals if a.row == row and a.ended is None), None)

    def last_ended(self, row: str) -> Approval | None:
        """Row `row`'s approval that ended last, or None."""
        ended = [a for a in self.approvals if a.row == row and a.ended is not None]
        return ended[-1] if ended else None

    def decline(self, row: str) -> Decline | None:
        """Row `row`'s decline on record, or None."""
        return next((d for d in self.declines if d.row == row), None)

    def request(self, request_id: str) -> Request | None:
        return next((r for r in self.requests if r.id == request_id), None)


_REQUESTS = ("id", "row", "digest", "code", "block", "asked_by", "asked", "ended",
             "end_reason")
_APPROVALS = ("id", "row", "digest", "way", "pointer", "given", "given_by", "used",
              "used_by", "paused", "paused_by", "ended", "end_reason")
_DECLINES = ("row", "digest", "declined", "declined_by", "live")


def ledger_of(conn: sqlite3.Connection, version: int | None = None) -> Ledger:
    """The ledger as connection `conn` sees it; empty in a store before version 5."""
    version = _version(conn) if version is None else version
    if version < 5:
        return Ledger()
    requests = tuple(Request(*r) for r in conn.execute(
        f"SELECT {', '.join(_REQUESTS)} FROM requests ORDER BY asked, rowid").fetchall())
    approvals = tuple(Approval(*r) for r in conn.execute(
        f"SELECT {', '.join(_APPROVALS)} FROM approvals ORDER BY id").fetchall())
    declines = tuple(Decline(*r[:4], live=bool(r[4])) for r in conn.execute(
        f"SELECT {', '.join(_DECLINES)} FROM declines ORDER BY row").fetchall())
    return Ledger(requests, approvals, declines)


def read_ledger(where: str | None = None) -> Ledger:
    """Every request, approval and decline. Never writes. A missing store, and one before
    schema version 5, has none. Raises as `read_rows` does."""
    return _read(where, ledger_of, Ledger())


def waiting_codes(conn: sqlite3.Connection) -> set[str]:
    """The codes of every waiting request."""
    return {r[0] for r in conn.execute("SELECT code FROM requests WHERE ended IS NULL")}


def read_waiting_codes(where: str | None = None) -> set[str]:
    """The codes of every waiting request. Never writes. A missing store, and one before
    schema version 5, has none. Raises as `read_rows` does."""
    return _read(where, lambda conn, version: waiting_codes(conn) if version >= 5 else set(),
                 set())


def insert_request(conn: sqlite3.Connection, request: Request) -> None:
    """Record `request`, waiting."""
    conn.execute(f"INSERT INTO requests ({', '.join(_REQUESTS)}) VALUES "
                 f"({', '.join('?' for _ in _REQUESTS)})",
                 (request.id, request.row, request.digest, request.code, request.block,
                  request.asked_by, request.asked, None, None))


def end_request(conn: sqlite3.Connection, row: str, reason: str) -> bool:
    """End row `row`'s waiting request for `reason`; True when there was one."""
    return conn.execute("UPDATE requests SET ended = ?, end_reason = ? "
                        "WHERE row = ? AND ended IS NULL", (now(), reason, row)).rowcount > 0


def insert_approval(conn: sqlite3.Connection, *, row: str, digest: str, way: str,
                    pointer: str | None, by: str) -> None:
    """Record an approval of row `row` at `digest`, ending the one that stood before."""
    end_approval(conn, row, "replaced by a new approval")
    conn.execute("INSERT INTO approvals (row, digest, way, pointer, given, given_by) "
                 "VALUES (?, ?, ?, ?, ?, ?)", (row, digest, way, pointer, now(), by))


def end_approval(conn: sqlite3.Connection, row: str, reason: str) -> bool:
    """End row `row`'s standing approval for `reason`; True when there was one."""
    return conn.execute("UPDATE approvals SET ended = ?, end_reason = ? "
                        "WHERE row = ? AND ended IS NULL", (now(), reason, row)).rowcount > 0


def mark_used(conn: sqlite3.Connection, row: str, *, by: str) -> bool:
    """Record a use of row `row`'s standing approval now, by `by`, and clear its pause;
    True when there was one."""
    return conn.execute("UPDATE approvals SET used = ?, used_by = ?, paused = NULL, "
                        "paused_by = NULL WHERE row = ? AND ended IS NULL",
                        (now(), by, row)).rowcount > 0


def mark_paused(conn: sqlite3.Connection, row: str, *, by: str) -> bool:
    """Record a pause of row `row`'s standing approval now, by `by`; True when there was
    one."""
    return conn.execute("UPDATE approvals SET paused = ?, paused_by = ? "
                        "WHERE row = ? AND ended IS NULL", (now(), by, row)).rowcount > 0


def set_decline(conn: sqlite3.Connection, row: str, digest: str, *, by: str) -> None:
    """Record the operator's decline of row `row` at `digest`, in place of one before."""
    conn.execute("INSERT INTO declines (row, digest, declined, declined_by, live) "
                 "VALUES (?, ?, ?, ?, 1) ON CONFLICT (row) DO UPDATE SET "
                 "digest = excluded.digest, declined = excluded.declined, "
                 "declined_by = excluded.declined_by, live = 1", (row, digest, now(), by))


def clear_decline(conn: sqlite3.Connection, row: str) -> None:
    """Take row `row`'s decline off the record."""
    conn.execute("DELETE FROM declines WHERE row = ?", (row,))


def forget_approvals(conn: sqlite3.Connection, row: str) -> None:
    """For a row removed: end its approval and its waiting request, and keep its decline
    to show, no longer holding a retry back."""
    if _version(conn) < 5:
        return
    end_approval(conn, row, "the row was removed")
    end_request(conn, row, "the row was removed")
    conn.execute("UPDATE declines SET live = 0 WHERE row = ?", (row,))


__all__ = [
    "FILE", "STEPS", "VERSION", "READS", "TIMEOUT", "path", "now", "unreadable",
    "read_rows", "read_module_stops", "get", "of_project", "writing", "write",
    "migrate_existing", "fetch", "insert", "set_enabled", "set_removing", "set_stopped",
    "set_module_stop", "delete", "Request", "Approval", "Decline", "Ledger", "ledger_of",
    "read_ledger", "read_waiting_codes", "waiting_codes", "insert_request", "end_request", "insert_approval",
    "end_approval", "mark_used", "mark_paused", "set_decline", "clear_decline",
    "forget_approvals"]
