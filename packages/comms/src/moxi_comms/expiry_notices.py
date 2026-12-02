"""Durable queue-owner notices for message copies that expired undelivered."""

from __future__ import annotations

import dataclasses
import sqlite3
import time

from moxi import times
from moxi.store import transaction

from . import config, teller
from .store import open_read, open_write, path
from .store.books import Books, ExpiryNotice, stamp

MODULE = "comms"
SENDER = "comms-notices"
KEY_PREFIX = "expiry"

_DELIVERED = frozenset({"live", "unchecked"})


def listed(*, env=None, include_resolved: bool = False) -> list[ExpiryNotice]:
    """Read expiry obligations newest first, without making a missing store."""
    target = path(env)
    try:
        conn = open_read(target, env=env, check_step=True)
    except sqlite3.OperationalError:
        if not target.exists():
            return []
        raise
    try:
        sql = ("SELECT message_id, expired_recipient, source_author, source_sent_at, "
               "expired_at, state, owner, attempted_at, delivery, reason, resolved_at, "
               "resolved_by FROM expiry_notices")
        if not include_resolved:
            sql += " WHERE resolved_at IS NULL"
        sql += " ORDER BY expired_at DESC, message_id DESC, expired_recipient"
        return [ExpiryNotice(str(row[0]), *row[1:]) for row in conn.execute(sql)]
    finally:
        conn.close()


def rows(*, env=None) -> list[dict]:
    """The unresolved list's serializable rows, shared by the CLI and page."""
    return [dataclasses.asdict(notice) for notice in listed(env=env)]


def resolve(message_id, expired_recipient: str, *, by: str, env=None) -> bool:
    """Mark one open obligation resolved, keeping it as durable history."""
    target = path(env)
    if not target.exists():
        return False
    conn = open_write(target, env=env)
    try:
        with transaction(conn):
            return conn.execute(
                "UPDATE expiry_notices SET resolved_at = ?, resolved_by = ? "
                "WHERE message_id = ? AND expired_recipient = ? AND resolved_at IS NULL",
                (stamp(time.time()), by, int(message_id), expired_recipient)).rowcount > 0
    finally:
        conn.close()


def key(notice: ExpiryNotice) -> tuple[str, str, str]:
    """The teller key for one expired-recipient obligation."""
    return KEY_PREFIX, notice.message_id, notice.expired_recipient


def text(notice: ExpiryNotice) -> str:
    """One expiry notice's complete human-readable detail."""
    source = f" from {notice.source_author}" if notice.source_author else ""
    sent = f", sent {times.moment(notice.source_sent_at)}" if notice.source_sent_at else ""
    return (f"Message {notice.message_id}{source}{sent} expired undelivered for "
            f"{notice.expired_recipient} at {times.moment(notice.expired_at)}. Inspect unresolved "
            "expiry notices with: moxi comms notices")


def dispatch(books: Books) -> int:
    """Reconcile and try every pending expiry obligation; return rows attempted."""
    books.reconcile_expiry_notices()
    try:
        owner = config.load(books.env).policy.queue_owner
    except config.ConfigError:
        return 0
    if not owner:
        return 0
    attempted = 0
    for notice in books.expiry_notices():
        if notice.state != "pending":
            continue
        notice_key = key(notice)
        told = teller.tell(MODULE, SENDER, notice_key, None, text(notice),
                           to_queue_owner=True, expires="never", interrupt=False,
                           fields={"message_id": notice.message_id,
                                   "expired_recipient": notice.expired_recipient})
        if told.already_told and told.state == "trying":
            retried = teller.retry_told(MODULE, prefix=notice_key)
            if retried:
                told = retried[0]
        state, delivery, reason = _attempt_state(told)
        books.note_expiry_attempt(notice.message_id, notice.expired_recipient,
                                  state=state, owner=owner, delivery=delivery,
                                  reason=reason)
        attempted += 1
    return attempted


def _attempt_state(told) -> tuple[str, str | None, str | None]:
    """The durable list's state, delivery word and reason from a teller result."""
    if not told.sends:
        return "pending", None, told.why or None
    send = told.sends[0]
    if send.state == "sent":
        delivery = next(iter(send.deliveries.values()), None)
        return ("delivered" if delivery in _DELIVERED else "queued",
                delivery, send.why or None)
    if send.state in ("trying", "sending", "error"):
        return "pending", None, send.why or send.code or None
    return "refused", None, send.why or send.code or send.state


__all__ = ["KEY_PREFIX", "MODULE", "SENDER", "dispatch", "key", "listed", "resolve", "rows",
           "text"]
