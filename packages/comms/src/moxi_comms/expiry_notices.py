"""Durable queue-owner notices for message copies that expired undelivered."""

from __future__ import annotations

from . import config, teller
from .store.books import Books, ExpiryNotice

MODULE = "comms"
SENDER = "comms-notices"
KEY_PREFIX = "expiry"

_DELIVERED = frozenset({"live", "unchecked"})


def key(notice: ExpiryNotice) -> tuple[str, str, str]:
    """The teller key for one expired-recipient obligation."""
    return KEY_PREFIX, notice.message_id, notice.expired_recipient


def text(notice: ExpiryNotice) -> str:
    """One expiry notice's complete human-readable detail."""
    source = f" from {notice.source_author}" if notice.source_author else ""
    sent = f", sent {notice.source_sent_at}" if notice.source_sent_at else ""
    return (f"Message {notice.message_id}{source}{sent} expired undelivered for "
            f"{notice.expired_recipient} at {notice.expired_at}. Inspect unresolved "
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


__all__ = ["KEY_PREFIX", "MODULE", "SENDER", "dispatch", "key", "text"]
