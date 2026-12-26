"""A message under a send-only name that takes replies: its mark, and the one rule for
whether a reply to it is kept.

A send-only name receives no mail, so a reply to one of its messages is refused, by the
send verb's resolve and by the daemon's `send`. Its holder may mark ONE message as taking
replies until a time (`api.send_as`'s `replies_until`), and take the mark off sooner
(`api.end_replies`). The mark is on that message, never on the name. While it is on, a
reply to exactly that message is kept with it and delivered to nobody, from:

- the operator's own lane, whether or not the message was sent there; and
- a name the message was sent to, other than the operator's name.

Every other sender is refused, the send-only name itself among them, as is every reply
once the mark has run out or was taken off, or once the name it was sent under was freed:
in the same words as any other reply to a send-only name. `takes` is the rule; the verb's
resolve and the daemon's `send` both read it through the daemon, and `replies_to` keeps to
it at each reply's own time.

Each mark is a `reply_marks` row (`store/schema.py`), written by the daemon.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from .bindings import stamp
from .reserved import ACTIVE, BINDING_KIND
from .scoping import OPERATOR_NAME


@dataclass(frozen=True)
class Mark:
    """One message's mark: the send-only `name` it was sent under, the reserved interval
    (`bindings` row) that held the name then, the qualified names it was sent to, and
    `until_at` and `ended_at` in the record's stamp spelling (`ended_at` None while its
    sender didn't take it off)."""

    message_id: str
    name: str
    interval_id: int
    recipients: tuple
    until_at: str
    ended_at: str | None


def lookup(conn, message_id) -> Mark | None:
    """The mark of `message_id`, or None when it has none (a store from before marks
    holds none)."""
    try:
        row = conn.execute("SELECT message_id, name, interval_id, recipients, until_at, "
                           "ended_at FROM reply_marks WHERE message_id = ?",
                           (int(message_id),)).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return None
        raise
    except (TypeError, ValueError):
        return None
    if row is None:
        return None
    try:
        recipients = tuple(str(each) for each in json.loads(row[3]))
    except (TypeError, ValueError):
        recipients = ()
    return Mark(str(row[0]), row[1], int(row[2]), recipients, row[4], row[5])


def interval_of(conn, name: str) -> int | None:
    """The open `reserved` interval of `name` while its row is active: the one a mark is
    made under. None when nothing holds the name."""
    row = conn.execute("SELECT b.id FROM bindings b JOIN reserved r ON r.name = b.qualified "
                       "WHERE b.qualified = ? AND b.kind = ? AND b.released_at IS NULL "
                       "AND r.freed_at IS NULL AND r.state = ? ORDER BY b.id DESC LIMIT 1",
                       (name, BINDING_KIND, ACTIVE)).fetchone()
    return None if row is None else int(row[0])


def held(conn, mark: Mark, at: str) -> bool:
    """Did the interval `mark` was made under hold its name at `at`? An interval still
    open counts only while the name's row is active."""
    row = conn.execute("SELECT bound_at, released_at FROM bindings WHERE id = ? AND "
                       "qualified = ? AND kind = ?",
                       (mark.interval_id, mark.name, BINDING_KIND)).fetchone()
    if row is None or row[0] > at:
        return False
    if row[1] is not None:
        return at < row[1]
    return interval_of(conn, mark.name) == mark.interval_id


def takes(mark: Mark | None, *, to: str, sender: str, operator: bool, at: str,
          name_held: bool) -> bool:
    """THE rule: is a reply sent at `at` (a record stamp) by `sender` to `to`, the
    send-only name it answers, kept? `operator` says the reply comes from the operator's
    own lane (a binding that holds the name `operator` is not that lane). `name_held` is
    `held` for the mark at `at`. A message with no mark takes no reply."""
    if mark is None or mark.name != to or not name_held:
        return False
    if not at < mark.until_at:
        return False
    if mark.ended_at is not None and not at < mark.ended_at:
        return False
    if operator:
        return True
    return sender != to and sender in mark.recipients and sender != OPERATOR_NAME


def record(conn, *, message_id, name: str, interval_id: int, recipients, until: float,
           at: float) -> None:
    """In the open transaction `conn`: `message_id`'s mark, sent under `name` while
    `interval_id` held it, to `recipients`, running out at `until` (Unix seconds)."""
    conn.execute("INSERT INTO reply_marks(message_id, name, interval_id, recipients, "
                 "until_at, ended_at, marked_at) VALUES (?, ?, ?, ?, ?, NULL, ?)",
                 (int(message_id), name, int(interval_id),
                  json.dumps(sorted(set(recipients))), stamp(until), stamp(at)))


def end(conn, message_id, *, name: str, at: float) -> bool:
    """In the open transaction `conn`: take `message_id`'s mark off at `at`, when it was
    made under `name` and is still on. True when it was on and is now off."""
    now = stamp(at)
    return conn.execute("UPDATE reply_marks SET ended_at = ? WHERE message_id = ? AND "
                        "name = ? AND ended_at IS NULL AND until_at > ?",
                        (now, int(message_id), name, now)).rowcount > 0
