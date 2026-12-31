"""services' store: the user's rows, written and adopted, in one SQLite file.

The store is `services.db` in services' data directory. Module rows are never stored:
they come from the modules' declarations. Only a module daemon's stop by hand is, in
`module_stops`, by the row's id. Beside the rows it keeps the approvals (requests,
approvals, declines) and, from schema version 6, what the operator must be told: the
messages and what was done with each, the marks of a turn-off or hold still to finish,
the holds placed, what was told of once, the yeses typed at `moxi install` already taken,
agents' notes, the approval watch's name and the last ring; from version 8, the id of the
launcher's request added to a request of services' own; from version 10, an approval given
on the services page.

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

import moxi.files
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
    # What the operator is told, and the approval watch: see `_step_six`.
    lambda conn: _step_six(conn),
    # An approval may be given by a prompt typed to the asking agent's session: see
    # `_STEP_SEVEN`.
    lambda conn: _step_seven(conn),
    # A request may also be asked through the launcher: see `_STEP_EIGHT`.
    lambda conn: _step_eight(conn),
    # A message may be the launcher's ask itself: see `_STEP_NINE`.
    lambda conn: _step_nine(conn),
    # An approval may be given on the services page: see `_STEP_TEN`.
    lambda conn: _step_ten(conn),
)

#: The name the approval watch takes, or the first free of `<name>-2`, `<name>-3` and on
#: when a user row already holds it.
WATCH_NAME = "approvals"

_STEP_SIX = (
    # An approval may be given by a yes typed at `moxi install` (`install`), and keeps the
    # block it approved and, for a module row, the digest of each unit its switch covers.
    # SQLite can't alter a check, so the table is made again and every row copied.
    """
    CREATE TABLE approvals_next (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        row        TEXT NOT NULL,
        digest     TEXT NOT NULL,
        way        TEXT NOT NULL CHECK (way IN ('terminal', 'comms', 'install')),
        pointer    TEXT,
        given      TEXT NOT NULL,
        given_by   TEXT NOT NULL,
        used       TEXT,
        used_by    TEXT,
        paused     TEXT,
        paused_by  TEXT,
        ended      TEXT,
        end_reason TEXT,
        block      TEXT,
        units      TEXT,
        CHECK ((ended IS NULL) = (end_reason IS NULL)),
        CHECK ((way = 'comms') = (pointer IS NOT NULL))
    )""",
    """
    INSERT INTO approvals_next (id, row, digest, way, pointer, given, given_by, used,
                                used_by, paused, paused_by, ended, end_reason)
        SELECT id, row, digest, way, pointer, given, given_by, used, used_by, paused,
               paused_by, ended, end_reason
        FROM approvals""",
    "DROP TABLE approvals",
    "ALTER TABLE approvals_next RENAME TO approvals",
    "CREATE UNIQUE INDEX approvals_standing ON approvals (row) WHERE ended IS NULL",
    # Who asked, by kind: a comms name, a harness's name, no session, or services' own
    # request for a changed row's new version. NULL for a
    # request recorded before the kind was kept.
    """
    ALTER TABLE requests ADD COLUMN asker TEXT
        CHECK (asker IS NULL OR asker IN ('comms', 'harness', 'none', 'services'))""",
    # A message the operator must hear: `owed`, `mailed`, `heard`, or `joined` to another.
    # `try` is the number of its mail's last try, recorded before the teller is called;
    # `agent` the comms name of the agent that asked, which gets a copy of its own.
    """
    CREATE TABLE messages (
        id          TEXT PRIMARY KEY,
        subject     TEXT NOT NULL,
        text        TEXT NOT NULL,
        state       TEXT NOT NULL CHECK (state IN ('owed', 'mailed', 'heard', 'joined')),
        joined_to   TEXT,
        try         INTEGER,
        tried       TEXT,
        made        TEXT NOT NULL,
        mailed      TEXT,
        heard       TEXT,
        heard_by    TEXT,
        rows        TEXT NOT NULL DEFAULT '[]',
        agent       TEXT,
        agent_try   INTEGER,
        agent_tried TEXT,
        agent_done  TEXT,
        CHECK ((state = 'joined') = (joined_to IS NOT NULL)),
        CHECK ((try IS NULL) = (tried IS NULL)),
        CHECK ((agent_try IS NULL) = (agent_tried IS NULL))
    )""",
    # A row whose approval ended and whose turn-off or hold is still to be done.
    """
    CREATE TABLE marks (
        row     TEXT PRIMARY KEY,
        mark    TEXT NOT NULL CHECK (mark IN ('to turn off', 'to hold back')),
        message TEXT,
        made    TEXT NOT NULL
    )""",
    # An adopted daemon whose changed definition is held back, until it is approved.
    """
    CREATE TABLE holds (
        row  TEXT PRIMARY KEY,
        unit TEXT NOT NULL,
        held TEXT NOT NULL
    )""",
    # What the operator was told of once: a row by its id, a timer no row holds as
    # `unit:<ref>`.
    """
    CREATE TABLE told (
        key     TEXT PRIMARY KEY,
        message TEXT NOT NULL,
        told    TEXT NOT NULL
    )""",
    # A yes typed at `moxi install` taken as an approval, once for a row and a digest.
    """
    CREATE TABLE taken (
        row    TEXT NOT NULL,
        digest TEXT NOT NULL,
        taken  TEXT NOT NULL,
        PRIMARY KEY (row, digest)
    )""",
    # A pointer to a record of the operator's yes, put there by an agent. It approves
    # nothing.
    """
    CREATE TABLE notes (
        row      TEXT PRIMARY KEY,
        pointer  TEXT NOT NULL,
        noted_by TEXT NOT NULL,
        noted    TEXT NOT NULL
    )""",
    # The approval watch: its name, when services last read its unit there, and when a
    # pass last ran.
    """
    CREATE TABLE watch (
        id      INTEGER PRIMARY KEY CHECK (id = 1),
        name    TEXT NOT NULL,
        seen    TEXT,
        checked TEXT
    )""",
    # The ring of the operator's chat for mailed messages: its last answer, and the
    # earliest time the next is tried.
    """
    CREATE TABLE ring (
        id      INTEGER PRIMARY KEY CHECK (id = 1),
        state   TEXT NOT NULL,
        at      TEXT NOT NULL,
        why     TEXT,
        next_at TEXT
    )""",
)

_STEP_SEVEN = (
    # A fourth way, `prompt`, whose pointer is `<session id>@<UTC time>`. SQLite can't
    # alter a check, so the table is made again and every row copied, blocks and units
    # included.
    """
    CREATE TABLE approvals_next (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        row        TEXT NOT NULL,
        digest     TEXT NOT NULL,
        way        TEXT NOT NULL CHECK (way IN ('terminal', 'comms', 'install', 'prompt')),
        pointer    TEXT,
        given      TEXT NOT NULL,
        given_by   TEXT NOT NULL,
        used       TEXT,
        used_by    TEXT,
        paused     TEXT,
        paused_by  TEXT,
        ended      TEXT,
        end_reason TEXT,
        block      TEXT,
        units      TEXT,
        CHECK ((ended IS NULL) = (end_reason IS NULL)),
        CHECK ((way IN ('comms', 'prompt')) = (pointer IS NOT NULL))
    )""",
    """
    INSERT INTO approvals_next (id, row, digest, way, pointer, given, given_by, used,
                                used_by, paused, paused_by, ended, end_reason, block, units)
        SELECT id, row, digest, way, pointer, given, given_by, used, used_by, paused,
               paused_by, ended, end_reason, block, units
        FROM approvals""",
    "DROP TABLE approvals",
    "ALTER TABLE approvals_next RENAME TO approvals",
    "CREATE UNIQUE INDEX approvals_standing ON approvals (row) WHERE ended IS NULL",
)


_STEP_EIGHT = (
    # The id of the launcher's request added to services' own (`rid`), and when the
    # launcher let it go after services' request ended (`rid_gone`).
    "ALTER TABLE requests ADD COLUMN rid TEXT",
    "ALTER TABLE requests ADD COLUMN rid_gone TEXT",
    # A fifth way, `launcher`, whose pointer is `launcher:<request id>`. SQLite can't alter
    # a check, so the table is made again and every row copied, as in step 7.
    """
    CREATE TABLE approvals_next (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        row        TEXT NOT NULL,
        digest     TEXT NOT NULL,
        way        TEXT NOT NULL CHECK (way IN ('terminal', 'comms', 'install', 'prompt',
                                                'launcher')),
        pointer    TEXT,
        given      TEXT NOT NULL,
        given_by   TEXT NOT NULL,
        used       TEXT,
        used_by    TEXT,
        paused     TEXT,
        paused_by  TEXT,
        ended      TEXT,
        end_reason TEXT,
        block      TEXT,
        units      TEXT,
        CHECK ((ended IS NULL) = (end_reason IS NULL)),
        CHECK ((way IN ('comms', 'prompt', 'launcher')) = (pointer IS NOT NULL))
    )""",
    """
    INSERT INTO approvals_next (id, row, digest, way, pointer, given, given_by, used,
                                used_by, paused, paused_by, ended, end_reason, block, units)
        SELECT id, row, digest, way, pointer, given, given_by, used, used_by, paused,
               paused_by, ended, end_reason, block, units
        FROM approvals""",
    "DROP TABLE approvals",
    "ALTER TABLE approvals_next RENAME TO approvals",
    "CREATE UNIQUE INDEX approvals_standing ON approvals (row) WHERE ended IS NULL",
)


_STEP_NINE = (
    # The request a message was written with, what it asks of that version (`asks`: one
    # of `ASKS`, None for a message that asks nothing), the words the launcher asks with,
    # and what became of that ask: its request id (`rid`), its state (`ask_state`, one of
    # `ASK_STATES`) and when it was first tried.
    "ALTER TABLE messages ADD COLUMN request TEXT",
    "ALTER TABLE messages ADD COLUMN asks TEXT",
    "ALTER TABLE messages ADD COLUMN ask_text TEXT",
    "ALTER TABLE messages ADD COLUMN rid TEXT",
    "ALTER TABLE messages ADD COLUMN ask_state TEXT",
    "ALTER TABLE messages ADD COLUMN ask_first TEXT",
)


_STEP_TEN = (
    # A sixth way, `page`: a press on the services page that carries the person mark. Its
    # pointer is NULL, as the terminal's. SQLite can't alter a check, so the table is made
    # again and every row copied, as in step 7.
    """
    CREATE TABLE approvals_next (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        row        TEXT NOT NULL,
        digest     TEXT NOT NULL,
        way        TEXT NOT NULL CHECK (way IN ('terminal', 'comms', 'install', 'prompt',
                                                'launcher', 'page')),
        pointer    TEXT,
        given      TEXT NOT NULL,
        given_by   TEXT NOT NULL,
        used       TEXT,
        used_by    TEXT,
        paused     TEXT,
        paused_by  TEXT,
        ended      TEXT,
        end_reason TEXT,
        block      TEXT,
        units      TEXT,
        CHECK ((ended IS NULL) = (end_reason IS NULL)),
        CHECK ((way IN ('comms', 'prompt', 'launcher')) = (pointer IS NOT NULL))
    )""",
    """
    INSERT INTO approvals_next (id, row, digest, way, pointer, given, given_by, used,
                                used_by, paused, paused_by, ended, end_reason, block, units)
        SELECT id, row, digest, way, pointer, given, given_by, used, used_by, paused,
               paused_by, ended, end_reason, block, units
        FROM approvals""",
    "DROP TABLE approvals",
    "ALTER TABLE approvals_next RENAME TO approvals",
    "CREATE UNIQUE INDEX approvals_standing ON approvals (row) WHERE ended IS NULL",
)


def _step_ten(conn: sqlite3.Connection) -> None:
    """Schema step 10: the approvals table again with a sixth way, `page`."""
    for statement in _STEP_TEN:
        conn.execute(statement)


def _step_nine(conn: sqlite3.Connection) -> None:
    """Schema step 9: what a message asks of the version it was written from, and what
    became of the launcher's ask of it."""
    for statement in _STEP_NINE:
        conn.execute(statement)


def _step_eight(conn: sqlite3.Connection) -> None:
    """Schema step 8: a request's launcher id and when the launcher let it go, and the
    approvals table again with a fifth way, `launcher`."""
    for statement in _STEP_EIGHT:
        conn.execute(statement)


def _step_seven(conn: sqlite3.Connection) -> None:
    """Schema step 7: the approvals table again with a fourth way, `prompt`."""
    for statement in _STEP_SEVEN:
        conn.execute(statement)


def _step_six(conn: sqlite3.Connection) -> None:
    """Schema step 6: the approvals table again with a third way, the blocks and the
    units it approved; the asker's kind on a request; the messages, marks, holds, told
    records, taken yeses, notes, the watch and the ring. The watch takes the first free
    name of `WATCH_NAME`, `WATCH_NAME-2` and on, among the rows there now."""
    for statement in _STEP_SIX:
        conn.execute(statement)
    taken = {r[0] for r in conn.execute("SELECT name FROM services")}
    name, place = WATCH_NAME, 2
    while name in taken:
        name = f"{WATCH_NAME}-{place}"
        place += 1
    conn.execute("INSERT INTO watch (id, name) VALUES (1, ?)", (name,))

#: The schema version this code writes.
VERSION = len(STEPS)
#: The schema versions this code reads as they are. A version-1 store has no module
#: stops; a store before version 3 holds no adopted timer's schedule; a store before
#: version 4 holds no triggered kind; a store before version 5 holds no approvals; a store
#: before version 6 holds no message, mark, hold, note or watch; a store before version 7
#: holds no approval given by a prompt; a store before version 8 holds no launcher id on
#: a request and no approval given through the launcher; a store before version 9 holds
#: no message that is the launcher's ask; a store before version 10 holds no approval
#: given on the services page.
READS = frozenset({1, 2, 3, 4, 5, 6, 7, 8, 9, 10})
#: How long a read or a write waits for another writer's lock, in seconds, before `Busy`.
TIMEOUT = 5.0

_SELECT = f"SELECT {', '.join(COLUMNS)} FROM services"
_INSTALL = "run `moxi install services`, which migrates the store"


def path() -> str:
    """The store's file."""
    return os.path.join(str(moxi.paths.Layout(MODULE).data_dir()), FILE)


#: The clock every stored stamp is read from; tests put their own in place.
clock = time.time


def now() -> str:
    """The time now, UTC, ISO 8601 with `Z`."""
    return stamp(clock())


def stamp(epoch: float) -> str:
    """`epoch` seconds as a stored stamp, UTC, ISO 8601 with `Z`."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))  # noqa: MX7 -- a stored UTC stamp


#: The file beside the store that keeps the last `created` stamp given, in microseconds
#: since the epoch, so a row added after another of its name was removed never gets that
#: row's stamp, even with a clock that stood still or went back.
CREATED_FILE = "services.created"


def created_stamp(conn: sqlite3.Connection) -> str:
    """A new row's `created`: the time now to the microsecond, UTC, ISO 8601 with `Z`
    (`YYYY-MM-DDTHH:MM:SS.ffffffZ`), and always later than every `created` given before
    in this store, whether its row is still there or not. Called inside the insert's
    transaction, under its lock."""
    us = int(clock() * 1_000_000)
    floor = _created_floor(conn)
    if floor is not None and us <= floor:
        us = floor + 1
    where = os.path.join(os.path.dirname(path()), CREATED_FILE)
    try:
        moxi.files.atomic_write(where, f"{us}\n")
    except OSError as exc:
        raise unreadable(where, exc) from exc
    seconds, micro = divmod(us, 1_000_000)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(seconds)) + f".{micro:06d}Z"  # noqa: MX7 -- a stored UTC stamp


def _created_floor(conn: sqlite3.Connection) -> int | None:
    """The latest `created` given in this store, in microseconds: the larger of the file
    `CREATED_FILE` keeps and the rows' own stamps; None when there is neither."""
    found: list[int] = []
    try:
        with open(os.path.join(os.path.dirname(path()), CREATED_FILE),
                  encoding="utf-8") as fh:
            found.append(int(fh.read().strip()))
    except (OSError, ValueError):
        pass
    for (text,) in conn.execute("SELECT created FROM services"):
        us = _stamp_us(text)
        if us is not None:
            found.append(us)
    return max(found) if found else None


def _stamp_us(text) -> int | None:
    """A stored stamp, whole seconds or with microseconds, in microseconds since the
    epoch; None for one that doesn't read."""
    from datetime import datetime, timezone

    if not isinstance(text, str) or not text.endswith("Z"):
        return None
    try:
        moment = datetime.fromisoformat(text[:-1]).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return int(moment.timestamp()) * 1_000_000 + moment.microsecond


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


def get(name: str, where: str | None = None, *, strict: bool = False) -> UserRow | None:
    """The user row named `name`, or None. With `strict`, a store a first write has
    made and not yet set up raises `Unreadable`, as `read_rows` says, so that only a
    missing store or a missing row is None."""
    for row in read_rows(where, strict=strict):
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
    created = created_stamp(conn)
    conn.execute(
        f"INSERT INTO services ({', '.join(COLUMNS)}) VALUES "
        f"({', '.join('?' for _ in COLUMNS)})",
        (name, form, kind, _json(argv), cwd, unit, every, _json(at), _json(days),
         int(bool(enabled)), 0, None, _json(health), project, int(bool(launches_session)),
         platform, doc, created, stamp, by))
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
    """Mark a row as being removed, or clear the mark. Its written unit stays declared
    until the removal's last step (`moxi_services.units`). Raises `Refused` when there is
    no such row."""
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
    #: What `asked_by` is: `comms` (a comms name), `harness` (a harness's name) or
    #: `none` (no session); None for a request recorded before the kind was kept.
    asker: str | None = None
    #: The id of the launcher's request added to this one (None where the launcher wasn't
    #: asked), and when the launcher let it go once this request ended (None until then).
    rid: str | None = None
    rid_gone: str | None = None


@dataclass(frozen=True)
class Approval:
    """An approval of row `row` at `digest`: how it was given (`terminal`, `comms`,
    `install` for a yes typed at `moxi install`, or `prompt` for one typed to the asking
    agent's Claude session), its pointer (`comms:<id>` for a message,
    `<session id>@<UTC time>` for a prompt), when and by whom, its last use and pause, and when and why it ended (None
    while it stands). `block` is the block it approved, and `units` a module row's digest
    of each unit its switch covers, by row id (JSON); both None where not kept."""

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
    block: str | None = None
    units: str | None = None

    def unit_digests(self) -> dict[str, str] | None:
        """`units` read back, or None when it isn't kept or doesn't read."""
        if self.units is None:
            return None
        try:
            found = json.loads(self.units)
        except ValueError:
            return None
        return found if isinstance(found, dict) else None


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
    #: The marks still to finish, the holds placed, and each yes typed at `moxi install`
    #: already taken, as `(row, digest)`.
    marks: tuple[Mark, ...] = ()
    holds: tuple[Hold, ...] = ()
    taken: frozenset[tuple[str, str]] = frozenset()
    notes: tuple[Note, ...] = ()

    def mark(self, row: str) -> Mark | None:
        """Row `row`'s mark, or None."""
        return next((m for m in self.marks if m.row == row), None)

    def hold(self, row: str) -> Hold | None:
        """Row `row`'s hold, or None."""
        return next((h for h in self.holds if h.row == row), None)

    def note(self, row: str) -> Note | None:
        """Row `row`'s note, or None."""
        return next((n for n in self.notes if n.row == row), None)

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

    def to_let_go(self) -> tuple[Request, ...]:
        """The ended requests whose launcher request the launcher hasn't let go yet."""
        return tuple(r for r in self.requests
                     if r.ended is not None and r.rid and r.rid_gone is None)


@dataclass(frozen=True)
class Mark:
    """A row whose approval ended and whose turn-off (`to turn off`) or hold
    (`to hold back`) is still to be done, with the message that tells of it."""

    row: str
    mark: str
    message: str | None
    made: str


@dataclass(frozen=True)
class Hold:
    """An adopted daemon row whose changed definition is held back at `unit`."""

    row: str
    unit: str
    held: str


@dataclass(frozen=True)
class Note:
    """An agent's pointer to a record of the operator's yes for row `row`, and who put it
    there. It approves nothing."""

    row: str
    pointer: str
    noted_by: str
    noted: str


@dataclass(frozen=True)
class Message:
    """A message the operator must hear, with what was done with it: `state` is `owed`,
    `mailed`, `heard` or `joined` (to `joined_to`). `try_n` is its mail's last try and
    `tried` when it started; `rows` the row ids and units it tells of (JSON); `agent` the
    comms name of the agent that gets a copy, with that copy's try and when it was done."""

    id: str
    subject: str
    text: str
    state: str
    joined_to: str | None
    try_n: int | None
    tried: str | None
    made: str
    mailed: str | None = None
    heard: str | None = None
    heard_by: str | None = None
    rows: str = "[]"
    agent: str | None = None
    agent_try: int | None = None
    agent_tried: str | None = None
    agent_done: str | None = None
    #: The request it was written with, what it asks of that version (`ASKS`), the words
    #: the launcher asks with, and the launcher's ask of it: its id, its state
    #: (`ASK_STATES`) and when it was first tried. None before version 9.
    request: str | None = None
    asks: str | None = None
    ask_text: str | None = None
    rid: str | None = None
    ask_state: str | None = None
    ask_first: str | None = None

    def about(self) -> list[str]:
        """The row ids and units it tells of."""
        try:
            found = json.loads(self.rows)
        except ValueError:
            return []
        return [str(x) for x in found] if isinstance(found, list) else []


@dataclass(frozen=True)
class Watch:
    """The approval watch as the store holds it: its name, when services last read its
    unit there, and when a pass last ran."""

    name: str
    seen: str | None = None
    checked: str | None = None


@dataclass(frozen=True)
class Ring:
    """The last ring for mailed messages: its answer, when, why, and the earliest time
    the next one is tried (None: at the next pass)."""

    state: str
    at: str
    why: str | None = None
    next_at: str | None = None


_REQUESTS = ("id", "row", "digest", "code", "block", "asked_by", "asked", "ended",
             "end_reason")
_APPROVALS = ("id", "row", "digest", "way", "pointer", "given", "given_by", "used",
              "used_by", "paused", "paused_by", "ended", "end_reason")
_DECLINES = ("row", "digest", "declined", "declined_by", "live")
_MESSAGES = ("id", "subject", "text", "state", "joined_to", "try", "tried", "made",
             "mailed", "heard", "heard_by", "rows", "agent", "agent_try", "agent_tried",
             "agent_done")
#: The first schema version that holds messages, marks, holds, notes and the watch.
TOLD_VERSION = 6
#: The first schema version that holds a request's launcher id.
RID_VERSION = 8
#: The first schema version whose messages may be the launcher's ask.
ASK_VERSION = 9
_MESSAGE_ASKS = ("request", "asks", "ask_text", "rid", "ask_state", "ask_first")
#: What a message asks of the version it was written from: turn this version on, start
#: it in place of the old one, approve it as it is.
ASK_ON, ASK_REPLACE, ASK_APPROVE = "on", "replace", "approve"
ASKS = (ASK_ON, ASK_REPLACE, ASK_APPROVE)
#: What became of a message's ask: tried and to be tried again (`later`), sent and taking
#: replies (`asked`), sent as main's mail instead (`mail`), its words dropped because the
#: row or its request changed (`replaced`), and over (`done`).
ASK_LATER, ASK_ASKED, ASK_MAIL, ASK_REPLACED, ASK_DONE = (
    "later", "asked", "mail", "replaced", "done")
ASK_STATES = (ASK_LATER, ASK_ASKED, ASK_MAIL, ASK_REPLACED, ASK_DONE)


def ledger_of(conn: sqlite3.Connection, version: int | None = None) -> Ledger:
    """The ledger as connection `conn` sees it; empty in a store before version 5, with
    no asker kind, block, unit digests, mark, hold, taken yes or note before version 6,
    and no launcher id on a request before version 8."""
    version = _version(conn) if version is None else version
    if version < 5:
        return Ledger()
    told = version >= TOLD_VERSION
    request_cols = (_REQUESTS + (("asker",) if told else ())
                    + (("rid", "rid_gone") if version >= RID_VERSION else ()))
    approval_cols = _APPROVALS + (("block", "units") if told else ())
    requests = tuple(Request(*r) for r in conn.execute(
        f"SELECT {', '.join(request_cols)} FROM requests ORDER BY asked, rowid").fetchall())
    approvals = tuple(Approval(*r) for r in conn.execute(
        f"SELECT {', '.join(approval_cols)} FROM approvals ORDER BY id").fetchall())
    declines = tuple(Decline(*r[:4], live=bool(r[4])) for r in conn.execute(
        f"SELECT {', '.join(_DECLINES)} FROM declines ORDER BY row").fetchall())
    if not told:
        return Ledger(requests, approvals, declines)
    marks = tuple(Mark(*r) for r in conn.execute(
        "SELECT row, mark, message, made FROM marks ORDER BY made, row").fetchall())
    holds = tuple(Hold(*r) for r in conn.execute(
        "SELECT row, unit, held FROM holds ORDER BY row").fetchall())
    taken = frozenset((r[0], r[1]) for r in conn.execute("SELECT row, digest FROM taken"))
    notes = tuple(Note(*r) for r in conn.execute(
        "SELECT row, pointer, noted_by, noted FROM notes ORDER BY row").fetchall())
    return Ledger(requests, approvals, declines, marks, holds, taken, notes)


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
    """Record `request`, waiting, with its asker's kind where the store keeps it."""
    values = (request.id, request.row, request.digest, request.code, request.block,
              request.asked_by, request.asked, None, None)
    cols = _REQUESTS
    if _version(conn) >= TOLD_VERSION:
        cols, values = cols + ("asker",), values + (request.asker,)
    conn.execute(f"INSERT INTO requests ({', '.join(cols)}) VALUES "
                 f"({', '.join('?' for _ in cols)})", values)


def end_request(conn: sqlite3.Connection, row: str, reason: str) -> bool:
    """End row `row`'s waiting request for `reason`; True when there was one."""
    return conn.execute("UPDATE requests SET ended = ?, end_reason = ? "
                        "WHERE row = ? AND ended IS NULL", (now(), reason, row)).rowcount > 0


def set_rid(conn: sqlite3.Connection, request_id: str, rid: str) -> bool:
    """Add the launcher's request `rid` to services' request `request_id`, only while that
    request is still open; True when it was."""
    return conn.execute("UPDATE requests SET rid = ?, rid_gone = NULL "
                        "WHERE id = ? AND ended IS NULL", (rid, request_id)).rowcount > 0


def set_rid_gone(conn: sqlite3.Connection, rid: str) -> None:
    """Record that the launcher let its request `rid` go."""
    conn.execute("UPDATE requests SET rid_gone = ? WHERE rid = ? AND rid_gone IS NULL",
                 (now(), rid))


def insert_approval(conn: sqlite3.Connection, *, row: str, digest: str, way: str,
                    pointer: str | None, by: str, block: str | None = None,
                    units: dict[str, str] | None = None) -> None:
    """Record an approval of row `row` at `digest`, ending the one that stood before.
    `block` is what it approved, and `units` a module row's digest of each unit its
    switch covers; a store before version 6 keeps neither. What the operator was told of
    the row running without approval is dropped, so a later such run is told again."""
    end_approval(conn, row, "replaced by a new approval")
    if _version(conn) < TOLD_VERSION:
        conn.execute("INSERT INTO approvals (row, digest, way, pointer, given, given_by) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (row, digest, way, pointer, now(), by))
        return
    conn.execute("DELETE FROM told WHERE key = ?", (row,))
    conn.execute("INSERT INTO approvals (row, digest, way, pointer, given, given_by, block, "
                 "units) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (row, digest, way, pointer, now(), by, block,
                  None if units is None else json.dumps(units, sort_keys=True)))


def end_approval(conn: sqlite3.Connection, row: str, reason: str) -> bool:
    """End row `row`'s standing approval for `reason`; True when there was one."""
    return conn.execute("UPDATE approvals SET ended = ?, end_reason = ? "
                        "WHERE row = ? AND ended IS NULL", (now(), reason, row)).rowcount > 0


def keep_approval(conn: sqlite3.Connection, row: str, *, digest: str,
                  block: str | None, units: dict[str, str] | None) -> bool:
    """Move row `row`'s standing approval to `digest`, with the block and the digest of
    each unit its switch covers that go with it, keeping when, how and by whom it was
    given; True when there was one. For a change `moxi install` wrote that the approval
    goes on covering."""
    return conn.execute("UPDATE approvals SET digest = ?, block = ?, units = ? "
                        "WHERE row = ? AND ended IS NULL",
                        (digest, block, None if units is None
                         else json.dumps(units, sort_keys=True), row)).rowcount > 0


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


def set_decline(conn: sqlite3.Connection, row: str, digest: str, *, by: str,
                at: str | None = None) -> None:
    """Record the operator's decline of row `row` at `digest`, in place of one before,
    as made at `at` (UTC; now when None)."""
    conn.execute("INSERT INTO declines (row, digest, declined, declined_by, live) "
                 "VALUES (?, ?, ?, ?, 1) ON CONFLICT (row) DO UPDATE SET "
                 "digest = excluded.digest, declined = excluded.declined, "
                 "declined_by = excluded.declined_by, live = 1",
                 (row, digest, at or now(), by))


def clear_decline(conn: sqlite3.Connection, row: str) -> None:
    """Take row `row`'s decline off the record."""
    conn.execute("DELETE FROM declines WHERE row = ?", (row,))


def forget_approvals(conn: sqlite3.Connection, row: str) -> None:
    """For a row removed: end its approval and its waiting request, keep its decline to
    show, no longer holding a retry back, and drop its mark, hold and note."""
    if _version(conn) < 5:
        return
    end_approval(conn, row, "the row was removed")
    end_request(conn, row, "the row was removed")
    conn.execute("UPDATE declines SET live = 0 WHERE row = ?", (row,))
    if _version(conn) >= TOLD_VERSION:
        for table in ("marks", "holds", "notes"):
            conn.execute(f"DELETE FROM {table} WHERE row = ?", (row,))


# --- what the operator is told ----------------------------------------------------------

#: A request's asker kind: a comms name, a harness's name, no session, or services' own
#: request for a changed row's new version.
ASKER_COMMS, ASKER_HARNESS, ASKER_NONE, ASKER_SERVICES = "comms", "harness", "none", "services"


def is_told_store_at(where: str | None = None) -> bool:
    """Whether the store at `where` is there and holds messages (version 6 on). Never
    writes. Raises as `read_rows` does."""
    return _read(where, lambda conn, _: is_told_store(conn), empty=False)


def read_ring(where: str | None = None) -> Ring | None:
    """`ring_of`, read. Never writes."""
    return _read(where, lambda conn, _: ring_of(conn), None)


def is_told_store(conn: sqlite3.Connection) -> bool:
    """Whether the store holds messages, marks and the watch (version 6 on)."""
    return _version(conn) >= TOLD_VERSION


def messages_of(conn: sqlite3.Connection) -> tuple[Message, ...]:
    """Every message, oldest first; none before version 6."""
    if not is_told_store(conn):
        return ()
    cols = _MESSAGES + (_MESSAGE_ASKS if _version(conn) >= ASK_VERSION else ())
    return tuple(Message(*r) for r in conn.execute(
        f"SELECT {', '.join(cols)} FROM messages ORDER BY made, rowid").fetchall())


def read_messages(where: str | None = None) -> tuple[Message, ...]:
    """Every message, oldest first. Never writes. A missing store, and one before schema
    version 6, has none. Raises as `read_rows` does."""
    return _read(where, lambda conn, _: messages_of(conn), ())


def insert_message(conn: sqlite3.Connection, *, ident: str, subject: str, text: str,
                   about: list[str], agent: str | None = None,
                   asks: tuple[str, str, str] | None = None) -> None:
    """Record message `ident`, owed. `asks` is what it asks, the id of the request it was
    written with and the launcher's words, kept from version 9 on."""
    conn.execute("INSERT INTO messages (id, subject, text, state, made, rows, agent) "
                 "VALUES (?, ?, ?, 'owed', ?, ?, ?)",
                 (ident, subject, text, now(), json.dumps(about), agent))
    if asks is not None and _version(conn) >= ASK_VERSION:
        conn.execute("UPDATE messages SET asks = ?, request = ?, ask_text = ? WHERE id = ?",
                     (*asks, ident))


def set_message(conn: sqlite3.Connection, ident: str, **fields) -> bool:
    """Set `fields` of message `ident` (`try_n` is the `try` column); True when it was
    there."""
    if not fields:
        return False
    cols = {("try" if key == "try_n" else key): value for key, value in fields.items()}
    sets = ", ".join(f'"{col}" = ?' for col in cols)
    return conn.execute(f"UPDATE messages SET {sets} WHERE id = ?",
                        (*cols.values(), ident)).rowcount > 0


def set_mark(conn: sqlite3.Connection, row: str, mark: str, message: str | None) -> None:
    """Mark row `row` `to turn off` or `to hold back`, in place of a mark before."""
    conn.execute("INSERT INTO marks (row, mark, message, made) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT (row) DO UPDATE SET mark = excluded.mark, "
                 "message = excluded.message, made = excluded.made",
                 (row, mark, message, now()))


def clear_mark(conn: sqlite3.Connection, row: str) -> None:
    """Clear row `row`'s mark."""
    conn.execute("DELETE FROM marks WHERE row = ?", (row,))


def set_hold(conn: sqlite3.Connection, row: str, unit: str) -> None:
    """Record that adopted daemon row `row`'s changed definition is held at `unit`."""
    conn.execute("INSERT INTO holds (row, unit, held) VALUES (?, ?, ?) ON CONFLICT (row) "
                 "DO UPDATE SET unit = excluded.unit, held = excluded.held",
                 (row, unit, now()))


def clear_hold(conn: sqlite3.Connection, row: str) -> None:
    """Forget row `row`'s hold."""
    conn.execute("DELETE FROM holds WHERE row = ?", (row,))


def told_of(conn: sqlite3.Connection) -> dict[str, str]:
    """What the operator was told of once, by key: a row id (until the row is approved),
    or `unit:<ref>`."""
    if not is_told_store(conn):
        return {}
    return dict(conn.execute("SELECT key, message FROM told").fetchall())


def read_told(where: str | None = None) -> dict[str, str]:
    """`told_of`, read. Never writes; none before version 6."""
    return _read(where, lambda conn, _: told_of(conn), {})


def set_told(conn: sqlite3.Connection, key: str, message: str) -> None:
    """Record that the operator is told of `key` by `message`."""
    conn.execute("INSERT INTO told (key, message, told) VALUES (?, ?, ?) "
                 "ON CONFLICT (key) DO NOTHING", (key, message, now()))


def forget_told(conn: sqlite3.Connection, head: str) -> None:
    """Forget what the operator was told of under every key that starts with `head`."""
    conn.execute("DELETE FROM told WHERE substr(key, 1, ?) = ?", (len(head), head))


def set_taken(conn: sqlite3.Connection, row: str, digest: str) -> None:
    """Record that the yes typed at `moxi install` for row `row` at `digest` is taken."""
    conn.execute("INSERT INTO taken (row, digest, taken) VALUES (?, ?, ?) "
                 "ON CONFLICT (row, digest) DO NOTHING", (row, digest, now()))


def set_note(conn: sqlite3.Connection, row: str, pointer: str, *, by: str) -> None:
    """Record an agent's pointer to the operator's yes for row `row`."""
    conn.execute("INSERT INTO notes (row, pointer, noted_by, noted) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT (row) DO UPDATE SET pointer = excluded.pointer, "
                 "noted_by = excluded.noted_by, noted = excluded.noted",
                 (row, pointer, by, now()))


def watch_of(conn: sqlite3.Connection) -> Watch | None:
    """The approval watch's record; None before version 6."""
    if not is_told_store(conn):
        return None
    found = conn.execute("SELECT name, seen, checked FROM watch WHERE id = 1").fetchone()
    return None if found is None else Watch(*found)


def read_watch(where: str | None = None) -> Watch | None:
    """`watch_of`, read. Never writes. None for a missing store and one before version
    6. Raises as `read_rows` does."""
    return _read(where, lambda conn, _: watch_of(conn), None)


def set_watch(conn: sqlite3.Connection, **fields) -> None:
    """Set `seen` or `checked` of the watch's record."""
    sets = ", ".join(f"{col} = ?" for col in fields)
    conn.execute(f"UPDATE watch SET {sets} WHERE id = 1", tuple(fields.values()))


def ring_of(conn: sqlite3.Connection) -> Ring | None:
    """The last ring's record; None when there is none or before version 6."""
    if not is_told_store(conn):
        return None
    found = conn.execute("SELECT state, at, why, next_at FROM ring WHERE id = 1").fetchone()
    return None if found is None else Ring(*found)


def set_ring(conn: sqlite3.Connection, ring: Ring) -> None:
    """Record the last ring's answer."""
    conn.execute("INSERT INTO ring (id, state, at, why, next_at) VALUES (1, ?, ?, ?, ?) "
                 "ON CONFLICT (id) DO UPDATE SET state = excluded.state, at = excluded.at, "
                 "why = excluded.why, next_at = excluded.next_at",
                 (ring.state, ring.at, ring.why, ring.next_at))


__all__ = [
    "FILE", "STEPS", "VERSION", "READS", "TIMEOUT", "path", "now", "unreadable",
    "read_rows", "read_module_stops", "get", "of_project", "writing", "write",
    "migrate_existing", "fetch", "insert", "set_enabled", "set_removing", "set_stopped",
    "set_module_stop", "delete", "Request", "Approval", "Decline", "Ledger", "ledger_of",
    "read_ledger", "read_waiting_codes", "waiting_codes", "insert_request", "end_request", "insert_approval",
    "end_approval", "keep_approval", "mark_used", "mark_paused", "set_decline", "clear_decline",
    "forget_approvals",
    # keep-sorted start
    "ASKER_COMMS",
    "ASKER_HARNESS",
    "ASKER_NONE",
    "ASKER_SERVICES",
    "ASKS",
    "ASK_APPROVE",
    "ASK_ASKED",
    "ASK_DONE",
    "ASK_LATER",
    "ASK_MAIL",
    "ASK_ON",
    "ASK_REPLACE",
    "ASK_REPLACED",
    "ASK_STATES",
    "ASK_VERSION",
    "Hold",
    "Mark",
    "Message",
    "Note",
    "RID_VERSION",
    "Ring",
    "TOLD_VERSION",
    "WATCH_NAME",
    "Watch",
    "clear_hold",
    "clear_mark",
    "clock",
    "forget_told",
    "insert_message",
    "is_told_store",
    "is_told_store_at",
    "messages_of",
    "read_messages",
    "read_ring",
    "read_told",
    "read_watch",
    "ring_of",
    "set_hold",
    "set_mark",
    "set_message",
    "set_note",
    "set_rid",
    "set_rid_gone",
    "set_ring",
    "set_taken",
    "set_told",
    "set_watch",
    "stamp",
    "told_of",
    "watch_of",
    # keep-sorted end
]
