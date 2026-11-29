"""Granted senders: a name comms forms for one launch, which sends to one recipient.

`grant_sender` records the grant in comms.db. The name is the recipient's name, a dash
and the word, in the recipient's scope, the way a scoped sender's name is formed
(`builder@acme` and `subconscious` give `builder-subconscious@acme`). While the grant is
unrevoked, no session binds the name, no program registers it and nobody mails it. A
revoked grant's name is free. The grant id is not a credential.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
import time

from moxi.store import transaction

from . import scoped
from .bindings import stamp
from .store import open_write

log = logging.getLogger("comms.grants")

#: Why `grant_sender` wrote nothing: something already holds the name or the word.
GRANT_CONFLICT = "grant-conflict"


class GrantError(Exception):
    """A granted-sender call wrote nothing. `code` is the refusal, `str()` its words."""

    code = ""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class GrantConflict(GrantError):
    """`grant-conflict`: a binding, a send-only name, a scoped word or an unrevoked
    grant holds what this call asked for. `holders` names which, in that order."""

    code = GRANT_CONFLICT

    def __init__(self, reason: str, *, holders: tuple[str, ...] = ()):
        super().__init__(reason)
        self.holders = holders


# --------------------------------------------------------------------------- reads

def _rows(conn, sql: str, params=()) -> list:
    """`sql`'s rows as `sqlite3.Row`s, leaving the connection's own row factory as it
    is. A store that has no `grants` table yet holds no grant."""
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    try:
        return cur.execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table: grants" in str(exc):
            return []
        raise


def lookup(conn, qualified: str):
    """The unrevoked grant of `qualified`, or None."""
    if not isinstance(qualified, str) or not qualified:
        return None
    found = _rows(conn, "SELECT * FROM grants WHERE name = ? AND revoked = 0",
                  (qualified,))
    return found[0] if found else None


def unmailable(conn, qualified: str) -> bool:
    """Does an unrevoked grant hold `qualified`? No session can bind it, so nobody
    mails it."""
    return lookup(conn, qualified) is not None


def bind_refusal(row) -> str:
    """The daemon's words refusing a bind of the granted name in `row`."""
    return (f"{row['name']} is a granted sender for {row['recipient']}: "
            "no session binds it")


def register_refusal(row) -> str:
    """The words refusing a program's registration of the granted name in `row`."""
    return (f"{row['name']} is a granted sender for {row['recipient']}: "
            "no program registers it")


def _conflicts(conn, name: str, word: str) -> list[tuple[str, str]]:
    """(holder, sentence) for each thing that holds `name` or `word`, in the order a
    refusal names them."""
    found = []
    row = scoped.word_row(conn, word)
    if row is not None:
        who = " and ".join(scoped.declarers(row)) or "a module"
        found.append(("scoped-word",
                      f"the word {word} is a scoped word {who} declares"))
    why = scoped.held(conn, name)
    if why == "a live session holds it":
        found.append(("binding", f"a live session holds {name}"))
    elif why:
        found.append(("send-only", f"{name} is a send-only name"))
    if lookup(conn, name) is not None:
        found.append(("grant", f"an unrevoked grant holds {name}"))
    return found


def _raise_conflict(name: str, found: list[tuple[str, str]]) -> None:
    detail = "; ".join(sentence for _, sentence in found)
    raise GrantConflict(f"{name} can't be granted: {detail}",
                        holders=tuple(token for token, _ in found))


# --------------------------------------------------------------------------- the grant

def _duration(unclaimed_s) -> float:
    """`unclaimed_s` as a duration of zero or more seconds. Raises `ValueError`."""
    if isinstance(unclaimed_s, bool) or not isinstance(unclaimed_s, (int, float)):
        raise ValueError("unclaimed_s is a duration in seconds, zero or more")
    if unclaimed_s < 0 or unclaimed_s != unclaimed_s or unclaimed_s == float("inf"):
        raise ValueError("unclaimed_s is a duration in seconds, zero or more")
    return float(unclaimed_s)


def _launch(launch) -> str:
    """The launch id, checked. Raises `ValueError` when it names nothing."""
    if not isinstance(launch, str) or not launch.strip():
        raise ValueError("launch names the launch the grant belongs to")
    return launch


def grant_sender(recipient: str, word: str, launch: str, *, unclaimed_s: float,
                 target=None, env=None, clock=time.time) -> str:
    """Grant `recipient` a sender of `word` for `launch`, and return the grant's id.

    The name is `scoped.form`'s. `unclaimed_s` is how long, in seconds, the grant may
    stay unclaimed. Raises `ValueError` for a recipient that is not a comms name, a
    word that is not one, a launch that names nothing, or a bound that is not a
    duration of zero or more. Raises `GrantConflict` when something already holds the
    name or the word, with nothing written.
    """
    name = scoped.form(recipient, word)
    recipient_q = scoped.parent_of(recipient)
    launch = _launch(launch)
    bound = _duration(unclaimed_s)
    conn = open_write(target, env=env)
    conn.row_factory = sqlite3.Row
    try:
        try:
            with transaction(conn):
                found = _conflicts(conn, name, word)
                if found:
                    _raise_conflict(name, found)
                grant_id = secrets.token_hex(16)
                conn.execute(
                    "INSERT INTO grants(id, name, recipient, word, launch, claimed, "
                    "revoked, granted_at, unclaimed_s) VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?)",
                    (grant_id, name, recipient_q, word, launch, stamp(clock()), bound))
        except sqlite3.IntegrityError:
            found = _conflicts(conn, name, word)
            if found:
                _raise_conflict(name, found)
            raise
    finally:
        conn.close()
    log.info("granted %s to %s for launch %s", name, recipient_q, launch)
    return grant_id
