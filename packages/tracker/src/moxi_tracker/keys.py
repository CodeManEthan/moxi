"""The door's keys: one per sender, kept as a hash, each giving its own facts."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

from . import removal
from .reports import FACTS

#: The refusal count's name for calls that came with no valid key.
NO_KEY = ""
_COMMAND_SENDER = "by hand"
# A reservation is unique by name and cannot be a hex digest.
_PENDING_PREFIX = "pending:"


@dataclass(frozen=True)
class Key:
    name: str
    gives: tuple[str, ...]
    made: float
    last_report: float | None


def digest(key: str) -> str:
    """The SHA-256 of a key in hex, the only form the store keeps."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def key_name(value: str) -> str:
    name = value.strip()
    if not name or not name.isprintable() or name.startswith("-") or name == _COMMAND_SENDER:
        raise ValueError("give the key a name on one line that does not start with - "
                         f"and is not {_COMMAND_SENDER!r}")
    return name


def facts(value: str | None) -> tuple[str, ...]:
    """Read `--gives`, a comma-separated list of facts. Left out, a key gives every fact."""
    if value is None:
        return FACTS
    asked = {part.strip() for part in value.split(",")}
    if not asked or not asked <= set(FACTS):
        raise ValueError("--gives takes one or more of " + ", ".join(FACTS))
    return tuple(fact for fact in FACTS if fact in asked)


def read_keys(conn: sqlite3.Connection | None) -> list[Key]:
    if conn is None:
        return []
    return [Key(name, tuple(json.loads(gives)), made, last_report)
            for name, gives, made, last_report in conn.execute(
                "SELECT name, gives, made, last_report FROM door_keys ORDER BY name")]


def read_hashes(conn: sqlite3.Connection | None) -> dict[str, str]:
    """Each key's hash and name, for the door's check."""
    if conn is None:
        return {}
    return dict(conn.execute("SELECT key_hash, name FROM door_keys WHERE key_hash NOT LIKE ?",
                             (_PENDING_PREFIX + "%",)))


def claim(conn: sqlite3.Connection, name: str) -> str:
    """Replace a reservation with a key hash in the caller's write transaction."""
    row = conn.execute("SELECT key_hash FROM door_keys WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise ValueError(f"no key named {name!r}")
    if row[0] != _PENDING_PREFIX + name:
        raise ValueError(f"the key for {name!r} was already shown")
    key = secrets.token_urlsafe(32)
    conn.execute("UPDATE door_keys SET key_hash = ? WHERE name = ?", (digest(key), name))
    return key


def read_refusals(conn: sqlite3.Connection | None) -> dict[str, int]:
    if conn is None:
        return {}
    return dict(conn.execute("SELECT sender, refused FROM door_refusals ORDER BY sender"))


def add_refusals(conn: sqlite3.Connection, counts: Mapping[str, int]) -> None:
    """Add the door's refusals since its last write. A removed key's are dropped."""
    for sender, refused in counts.items():
        if sender != NO_KEY and conn.execute(
                "SELECT 1 FROM door_keys WHERE name = ?", (sender,)).fetchone() is None:
            continue
        conn.execute("INSERT INTO door_refusals (sender, refused) VALUES (?, ?) "
                     "ON CONFLICT (sender) DO UPDATE SET refused = refused + excluded.refused",
                     (sender, refused))


def _stored(conn: sqlite3.Connection | None) -> list[list]:
    return [[key.name, list(key.gives)] for key in read_keys(conn)]


@dataclass
class KeyAdd:
    """Add a key. `--take` moves each fact another key gives over to the new one."""

    name: str
    gives: tuple[str, ...]
    take: bool = False
    defer_claim: bool = field(default=False, kw_only=True)
    creates_store = True
    #: The key itself for an add at the person's terminal.
    key: str = field(default="", repr=False)
    took: dict[str, str] = field(default_factory=dict)

    @property
    def words(self) -> tuple[str, ...]:
        return ("key", "add", self.name, "--gives", ",".join(self.gives),
                *(("--take",) if self.take else ()))

    def _holders(self, stored: list[list]) -> dict[str, str]:
        return {fact: name for name, gives in stored for fact in gives if fact in self.gives}

    def rows(self, conn: sqlite3.Connection | None) -> list:
        stored = _stored(conn)
        if any(name == self.name for name, _ in stored):
            raise ValueError(f"a key named {self.name!r} already exists. Remove it first")
        holders = self._holders(stored)
        if holders and not self.take:
            held = "; ".join(f"{fact} comes from the key {name!r}"
                             for fact, name in holders.items())
            raise ValueError(f"{held}. Add --take to move it to {self.name!r}, "
                             "or use --gives to leave it out")
        return [["add", self.name, list(self.gives)], *stored]

    def act(self, rows: list) -> str:
        moved = self._holders(rows[1:])
        taking = "".join(f", taking {fact} from {name!r}" for fact, name in moved.items())
        return f"add the Tracker door key {self.name!r} for {', '.join(self.gives)}{taking}"

    def apply(self, conn: sqlite3.Connection) -> int:
        self.took = self._holders(self.rows(conn)[1:])
        for name, gives in _stored(conn):
            left = [fact for fact in gives if fact not in self.gives]
            if left != gives:
                conn.execute("UPDATE door_keys SET gives = ? WHERE name = ?",
                             (json.dumps(left), name))
        if self.defer_claim:
            key_hash = _PENDING_PREFIX + self.name
        else:
            self.key = secrets.token_urlsafe(32)
            key_hash = digest(self.key)
        conn.execute("INSERT INTO door_keys (name, key_hash, gives, made) VALUES (?, ?, ?, ?)",
                     (self.name, key_hash, json.dumps(list(self.gives)), time.time()))
        return 1

    def digest(self, rows: list) -> str:
        return removal.change_digest(self.words, rows)


@dataclass(frozen=True)
class KeyRemove:
    name: str
    creates_store = False

    @property
    def words(self) -> tuple[str, ...]:
        return ("key", "remove", self.name)

    def rows(self, conn: sqlite3.Connection | None) -> list:
        return [row for row in _stored(conn) if row[0] == self.name]

    def act(self, rows: list) -> str:
        return f"remove the Tracker door key {self.name!r}"

    def apply(self, conn: sqlite3.Connection) -> int:
        conn.execute("DELETE FROM door_refusals WHERE sender = ?", (self.name,))
        return conn.execute("DELETE FROM door_keys WHERE name = ?", (self.name,)).rowcount

    def digest(self, rows: list) -> str:
        return removal.change_digest(self.words, rows)
