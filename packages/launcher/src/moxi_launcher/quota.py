"""Antigravity quota-card resets and the queue hold they record."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Sequence

from . import queue_store, store

EVENT = "quota-card"
CLEARED_EVENT = "quota-card-cleared"
REASON = "quota-card"
FALLBACK_HOURS = 24

_RESET_ROW = re.compile(r"\bResets in\s+((?:\d+[dhms])+)\b")
_CLOCK_ROW = re.compile(r"\bResets\s+(.+)\.\s*$")
_CLOCK_12 = re.compile(r"(\d{1,2}):(\d{2})\s*([AaPp][Mm])")
_CLOCK_24 = re.compile(r"(\d{1,2}):(\d{2})")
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


def _first_row(rows: Sequence[str]) -> str:
    for row in rows:
        text = row.strip()
        if text.startswith("⚠") or "Individual quota reached" in text \
                or "You've reached your" in text:
            return text
    return ""


def _card_text(rows: Sequence[str]) -> str:
    first = _first_row(rows)
    if not first:
        return ""
    if first.startswith("⚠"):
        first = first[1:].lstrip()
    for index, char in enumerate(first):
        if char == "." and (index == len(first) - 1 or first[index + 1] == " "):
            return first[:index + 1]
    return first


def _clock_time(text: str) -> tuple[int, int] | None:
    found = _CLOCK_12.fullmatch(text.strip())
    if found is not None:
        hour, minute = int(found.group(1)), int(found.group(2))
        if not 1 <= hour <= 12 or minute > 59:
            return None
        if found.group(3).lower() == "am":
            return hour % 12, minute
        return hour % 12 + 12, minute
    found = _CLOCK_24.fullmatch(text.strip())
    if found is None:
        return None
    hour, minute = int(found.group(1)), int(found.group(2))
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def _next_clock(moment: datetime, hour: int, minute: int,
                zone: tzinfo | None) -> datetime:
    if zone is None:
        local = datetime.fromtimestamp(moment.timestamp()).astimezone()  # noqa: MX7 -- agy prints the machine's local time, not Moxi's shown zone
    else:
        local = moment.astimezone(zone)  # noqa: MX7 -- agy prints the machine's local time, not Moxi's shown zone
    for offset in (0, 1):
        date = local.date() + timedelta(days=offset)
        if zone is None:
            naive = datetime(date.year, date.month, date.day, hour, minute)
            target = naive.astimezone(timezone.utc)  # noqa: MX7 -- the naive local time goes through the C library's zone, not Moxi's shown zone
        else:
            aware = datetime(date.year, date.month, date.day, hour, minute,
                             tzinfo=zone)
            target = aware.astimezone(timezone.utc)  # noqa: MX7 -- the target's own zone offset, not Moxi's shown zone
        if target.timestamp() > moment.timestamp():
            return target
    return target


def card(rows: Sequence[str], *, seen_at: datetime | None = None,
         zone: tzinfo | None = None) -> Card:
    """The quota card in pane `rows`; an unread reset holds for 24 hours.

    A duration (`Resets in <D>`) holds from the read for that long. A clock
    time (`Resets <T>`) holds to its next occurrence in the machine's local
    zone (or `zone`), stored in UTC. Any other reset holds for 24 hours."""
    moment = seen_at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    text = _card_text(rows)
    is_clock_form = "You've reached your" in _first_row(rows)
    if not is_clock_form:
        reset = None
        for row in rows:
            found = _RESET_ROW.search(row)
            if found is not None:
                reset = found.group(1)
        duration_s = _duration_s(reset) if reset is not None else None
        if duration_s is not None:
            return Card(text, (moment + timedelta(seconds=duration_s)).timestamp(),
                        parsed=True)
    else:
        candidate = None
        for row in rows:
            found = _CLOCK_ROW.search(row.strip())
            if found is not None and not found.group(1).strip().lower().startswith("in "):
                candidate = found.group(1)
        clock = _clock_time(candidate) if candidate is not None else None
        if clock is not None:
            return Card(text, _next_clock(moment, clock[0], clock[1], zone).timestamp(),
                        parsed=True)
    fallback = moment + timedelta(hours=FALLBACK_HOURS)
    return Card(text, fallback.timestamp(), parsed=False)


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
        return Hold(event, room_at, str(event.detail.get("card") or ""))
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
