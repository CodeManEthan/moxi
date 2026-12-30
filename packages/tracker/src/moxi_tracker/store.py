"""The private SQLite store for Tracker."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path

from moxi import files, paths, store

from .module import STORES
from .reports import Place, Position, Report, StoredReport

_DAY_S = 86400
_SCHEMA = (
    "",
    """
    CREATE TABLE reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at REAL NOT NULL,
        arrived REAL NOT NULL,
        sender TEXT NOT NULL,
        fields TEXT NOT NULL
    );
    CREATE INDEX reports_at ON reports (at);
    CREATE INDEX reports_sender_arrived ON reports (sender, arrived);
    CREATE TABLE places (
        name TEXT PRIMARY KEY,
        lat REAL,
        lon REAL,
        radius_m REAL
    );
    CREATE TABLE retention (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        checked REAL NOT NULL
    );
    """,
    """
    ALTER TABLE reports ADD COLUMN counts TEXT;
    CREATE TABLE door_keys (
        name TEXT PRIMARY KEY,
        key_hash TEXT NOT NULL UNIQUE,
        gives TEXT NOT NULL,
        made REAL NOT NULL,
        last_report REAL
    );
    CREATE TABLE door_refusals (
        sender TEXT PRIMARY KEY,
        refused INTEGER NOT NULL
    );
    """,
    """
    CREATE TABLE lookup_key (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        provider TEXT NOT NULL,
        server TEXT NOT NULL,
        secret TEXT,
        given REAL NOT NULL
    );
    CREATE TABLE lookup_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lat REAL NOT NULL,
        lon REAL NOT NULL,
        accuracy_m REAL NOT NULL,
        looked_up REAL NOT NULL,
        provider TEXT NOT NULL,
        address TEXT,
        name TEXT,
        relation TEXT,
        kind TEXT,
        distance_m REAL,
        credit TEXT NOT NULL
    );
    CREATE TABLE lookup_calls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at REAL NOT NULL,
        failed INTEGER NOT NULL DEFAULT 0
    );
    """,
    """
    CREATE TABLE asks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        place TEXT,
        agent TEXT NOT NULL,
        made REAL NOT NULL,
        until REAL NOT NULL,
        ended REAL,
        ended_by TEXT,
        change_at REAL,
        change_arrived REAL,
        told REAL
    );
    CREATE INDEX asks_ended ON asks (ended);
    """,
)


def store_path() -> Path:
    return paths.Layout("tracker").data_dir() / STORES["reports"]["path"]


def privacy_issue(path: Path) -> Path | None:
    """Find the first store path that exists and fails the owner-only check."""
    sidecars = (path.with_name(path.name + suffix) for suffix in ("-wal", "-shm"))
    for candidate in (path.parent, path, *sidecars):
        try:
            candidate.stat()
        except FileNotFoundError:
            continue
        except OSError:
            return candidate
        if not files.is_private(candidate):
            return candidate
    return None


def open_store() -> sqlite3.Connection:
    """Create or open the store and bring its schema up to date. The caller closes it."""
    path = store_path()
    files.private_dir(path.parent)
    if problem := privacy_issue(path):
        raise store.StoreError(f"{problem} is not private. Run moxi doctor tracker.")
    conn = store.connect(path)
    try:
        store.migrate(conn, _SCHEMA)
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def reading():
    """Read one SQLite snapshot, keeping an unused store absent."""
    if not store_path().exists():
        yield None
        return
    with closing(open_store()) as conn:
        conn.execute("BEGIN")
        yield conn


@contextmanager
def changing():
    with closing(open_store()) as conn, store.transaction(conn):
        yield conn


def add_reports(reports: Iterable[Report], *, sender: str, arrived: float,
                keep_days: int, key_hash: str | None = None) -> list[int] | None:
    """Store reports from the command, or from the door under the key with `key_hash`.

    A door report keeps the facts its key gives at this moment. The answer is None, and
    nothing is stored, when no key has that hash any more.
    """
    added = []
    with changing() as conn:
        counts = None
        if key_hash is not None:
            key = conn.execute("SELECT name, gives FROM door_keys WHERE key_hash = ?",
                               (key_hash,)).fetchone()
            if key is None:
                return None
            sender, counts = key
            conn.execute("UPDATE door_keys SET last_report = ? WHERE name = ?", (arrived, sender))
        for report in reports:
            fields = {key: value for key, value in asdict(report).items()
                      if key != "at" and value is not None}
            row = conn.execute(
                "INSERT INTO reports (at, arrived, sender, fields, counts) VALUES (?, ?, ?, ?, ?)",
                (report.at, arrived, sender, json.dumps(fields), counts))
            added.append(row.lastrowid)
        if added and keep_days > 0:
            _prune(conn, now=arrived, keep_days=keep_days)
    return added


def _prune(conn: sqlite3.Connection, *, now: float, keep_days: int) -> None:
    checked = conn.execute("SELECT checked FROM retention WHERE id = 1").fetchone()
    if checked is not None and now - checked[0] < _DAY_S:
        return
    conn.execute("DELETE FROM reports WHERE at < ?", (now - keep_days * _DAY_S,))
    conn.execute("REPLACE INTO retention (id, checked) VALUES (1, ?)", (now,))


def read_reports(conn: sqlite3.Connection | None) -> list[StoredReport]:
    if conn is None:
        return []
    return [StoredReport(report_id, sender, arrived, Report(at=at, **json.loads(fields)),
                         None if counts is None else frozenset(json.loads(counts)))
            for report_id, at, sender, arrived, fields, counts in conn.execute(
                "SELECT id, at, sender, arrived, fields, counts FROM reports ORDER BY at, id")]


def read_places(conn: sqlite3.Connection | None) -> dict[str, Place]:
    if conn is None:
        return {}
    return {name: Place(name, None if lat is None else Position(lat, lon), radius_m)
            for name, lat, lon, radius_m in conn.execute(
                "SELECT name, lat, lon, radius_m FROM places ORDER BY name")}


def add_place(conn: sqlite3.Connection, place: Place) -> None:
    lat, lon = place.position or (None, None)
    try:
        conn.execute("INSERT INTO places (name, lat, lon, radius_m) VALUES (?, ?, ?, ?)",
                     (place.name, lat, lon, place.radius_m))
    except sqlite3.IntegrityError:
        raise ValueError(f"a place named {place.name!r} already exists") from None


def remove_place(conn: sqlite3.Connection, name: str) -> int:
    return conn.execute("DELETE FROM places WHERE name = ?", (name,)).rowcount
