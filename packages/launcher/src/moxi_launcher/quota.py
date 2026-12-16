"""Antigravity quota-card resets and the queue hold they record."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from . import queue_store, store

EVENT = "quota-card"
CLEARED_EVENT = "quota-card-cleared"
REASON = "quota-card"
FALLBACK_HOURS = 24

_RESET_ROW = re.compile(r"\bResets in\s+((?:\d+[dhms])+)\b")
_DURATION = re.compile(r"(\d+)([dhms])")
_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1}


@dataclass(frozen=True)
class Card:
    """One quota card's text, reset time and whether its duration parsed."""

    text: str
    room_at: float
    parsed: bool


@dataclass(frozen=True)
class Hold:
    """The latest active quota-card event for one harness and usage account."""

    event: queue_store.QueueEvent
    room_at: float
    card: str


def _duration_s(text: str) -> int | None:
    parts = list(_DURATION.finditer(text))
    if not parts or "".join(part.group(0) for part in parts) != text:
        return None
    return sum(int(part.group(1)) * _SECONDS[part.group(2)] for part in parts)


def _card_text(rows: Sequence[str]) -> str:
    parts = []
    started = False
    for row in rows:
        text = row.strip()
        if not started:
            if "Individual quota reached" not in text:
                continue
            started = True
        if not text or text.startswith("Error ID:"):
            break
        reset = re.search(r"\bResets in\b", text)
        before_reset = text[:reset.start()].rstrip() if reset is not None else text
        if before_reset:
            parts.append(before_reset)
        if reset is not None:
            break
    return " ".join(parts) or "Individual quota reached"


def card(rows: Sequence[str], *, seen_at: datetime | None = None) -> Card:
    """The quota card in pane `rows`; an unread duration holds for 24 hours."""
    moment = seen_at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    text = _card_text(rows)
    reset = None
    for row in rows:
        found = _RESET_ROW.search(row)
        if found is not None:
            reset = found.group(1)
    duration_s = _duration_s(reset) if reset is not None else None
    parsed = duration_s is not None
    duration_s = duration_s if duration_s is not None else FALLBACK_HOURS * 3600
    return Card(text, (moment + timedelta(seconds=duration_s)).timestamp(), parsed)


def _same(event: queue_store.QueueEvent, harness: str,
          usage_account: str | None) -> bool:
    return (event.detail.get("harness") == harness
            and event.detail.get("usage_account") == usage_account)


def hold(conn: sqlite3.Connection, harness: str, usage_account: str | None, *,
         at: datetime | None = None) -> Hold | None:
    """The latest unexpired, uncleared hold for `harness` and `usage_account`."""
    moment = at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    for event in queue_store.events_log(conn, kinds=(EVENT, CLEARED_EVENT)):
        if not _same(event, harness, usage_account):
            continue
        if event.kind == CLEARED_EVENT:
            return None
        try:
            room_at = float(event.detail["room_at"])
        except (KeyError, TypeError, ValueError):
            return None
        if room_at <= moment.timestamp():
            return None
        return Hold(event, room_at, str(event.detail.get("card") or
                                        "Individual quota reached"))
    return None


def for_request(conn: sqlite3.Connection, request_id: str) \
        -> queue_store.QueueEvent | None:
    """The quota-card event for one run, or None."""
    for event in queue_store.events_log(conn, kinds=(EVENT,)):
        if event.detail.get("request_id") == request_id:
            return event
    return None


def detail(*, harness: str, usage_account: str | None, entry: str, room_at: float,
           seen_at: str, slot: str | int, request_id: str,
           card_text: str) -> dict[str, Any]:
    """The stored detail of one quota-card event."""
    return {
        "card": card_text,
        "entry": entry,
        "harness": harness,
        "request_id": request_id,
        "room_at": room_at,
        "seen_at": seen_at,
        "slot": slot,
        "usage_account": usage_account,
    }


__all__ = ["CLEARED_EVENT", "EVENT", "FALLBACK_HOURS", "REASON", "Card", "Hold",
           "card", "detail", "for_request", "hold"]
