"""Antigravity quota-card resets and the queue hold they record."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Iterable, Sequence

from . import queue_store, store

EVENT = "quota-card"
CLEARED_EVENT = "quota-card-cleared"
#: The event written before a run's one read of usage for its card.
USAGE_ASKED_EVENT = "quota-usage-asked"
REASON = "quota-card"
FALLBACK_HOURS = 24
#: How far a spent window's reset may lie from a card's own and still be the card's.
AGREE_S = 300.0
#: What a quota-card event's `reset_from` says its `room_at` came from.
FROM_USAGE = "agy-usage"
FROM_CARD = "card"
FROM_FALLBACK = "fallback"

_RESET_ROW = re.compile(r"\bResets in\s+((?:\d+[dhms])+)\b")
_CLOCK_ROW = re.compile(r"\bResets\s+(.+)\.\s*$")
_CLOCK_12 = re.compile(r"(\d{1,2}):(\d{2})\s*([AaPp][Mm])")
_CLOCK_24 = re.compile(r"(\d{1,2}):(\d{2})")
_DAY_WORD = re.compile(r"(today|tomorrow)\s+at\s+", re.IGNORECASE)
_DURATION = re.compile(r"(\d+)([dhms])")
_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1}


@dataclass(frozen=True)
class Card:
    """One quota card's text, reset time and whether its duration parsed."""

    text: str
    room_at: float
    parsed: bool


@dataclass(frozen=True)
class UsageReset:
    """The reset of one spent window in usage's reading, and which window it is."""

    room_at: float
    limit_id: str
    window_minutes: int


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


def _clock_reset(text: str) -> tuple[int, int, bool] | None:
    """A clock reset's hour and minute, and whether `tomorrow at` came before the time.
    `today at` reads as no day word."""
    words = text.strip()
    day = _DAY_WORD.match(words)
    if day is not None:
        words = words[day.end():]
    clock = _clock_time(words)
    if clock is None:
        return None
    return clock[0], clock[1], day is not None and day.group(1).lower() == "tomorrow"


def _next_clock(moment: datetime, hour: int, minute: int,
                zone: tzinfo | None, *, tomorrow: bool = False) -> datetime:
    """`hour`:`minute` in the local zone (or `zone`) at its next occurrence after
    `moment`, or with `tomorrow` on the calendar day after `moment`'s, in UTC."""
    if zone is None:
        local = datetime.fromtimestamp(moment.timestamp()).astimezone()  # noqa: MX7 -- agy prints the machine's local time, not Moxi's shown zone
    else:
        local = moment.astimezone(zone)  # noqa: MX7 -- agy prints the machine's local time, not Moxi's shown zone
    for offset in (1,) if tomorrow else (0, 1):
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
    time (`Resets <T>`, or `Resets today at <T>`) holds to its next occurrence in
    the machine's local zone (or `zone`), stored in UTC; `Resets tomorrow at <T>`
    holds to that time on the next calendar day there, even when it is still to come
    today. `<T>` is a 12-hour or a 24-hour time. Any other reset holds for 24 hours."""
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
        clock = _clock_reset(candidate) if candidate is not None else None
        if clock is not None:
            hour, minute, tomorrow = clock
            return Card(text, _next_clock(moment, hour, minute, zone,
                                          tomorrow=tomorrow).timestamp(), parsed=True)
    fallback = moment + timedelta(hours=FALLBACK_HOURS)
    return Card(text, fallback.timestamp(), parsed=False)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def usage_reset(rows: Iterable[Any], read: Card, *,
                seen_at: datetime) -> UsageReset | None:
    """The reset usage's limit `rows` give for the card `read` at `seen_at`, or None.

    A row is spent when it is `fresh`, at or over 100 percent, and resets after
    `seen_at`. A card whose reset parsed takes the spent row nearest to it, within
    `AGREE_S`: a row further off is another window's, even at the same time of day.
    A card whose reset did not parse takes the earliest spent row."""
    spent = [UsageReset(float(row.resets_at), str(row.limit_id), int(row.window_minutes))
             for row in rows
             if row.state == "fresh" and _is_number(row.used_percent)
             and row.used_percent >= 100 and _is_number(row.resets_at)
             and row.resets_at > seen_at.timestamp() and _is_number(row.window_minutes)]
    if not read.parsed:
        return min(spent, key=lambda found: found.room_at, default=None)
    near = min(spent, key=lambda found: abs(found.room_at - read.room_at), default=None)
    if near is None or abs(near.room_at - read.room_at) > AGREE_S:
        return None
    return near


def _window_words(minutes: int) -> str:
    for unit_minutes, unit in ((1440, "day"), (60, "hour")):
        if minutes % unit_minutes == 0:
            return f"{minutes // unit_minutes}-{unit}"
    return f"{minutes}-minute"


def reset_words(read: Card, found: UsageReset | None) -> str:
    """Where the hold's reset came from, as a notice says it."""
    if found is not None:
        return (f"agy usage's reset for its {_window_words(found.window_minutes)} "
                f"{found.limit_id} window")
    return "the card's reset" if read.parsed else "the 24 h fallback"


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


def usage_asked(conn: sqlite3.Connection, request_id: str) \
        -> queue_store.QueueEvent | None:
    """The event written before one run's read of usage, or None."""
    for event in queue_store.events_log(conn, kinds=(USAGE_ASKED_EVENT,)):
        if event.detail.get("request_id") == request_id:
            return event
    return None


def detail(*, harness: str, usage_account: str | None, entry: str, room_at: float,
           seen_at: str, slot: str | int, request_id: str, card_text: str,
           reset_from: str = FROM_CARD,
           window: UsageReset | None = None) -> dict[str, Any]:
    """The stored detail of one quota-card event. `reset_from` says what `room_at` came
    from, and `window` is usage's spent window when it came from there."""
    named = ({} if window is None else
             {"limit_id": window.limit_id, "window_minutes": window.window_minutes})
    return {
        "card": card_text,
        "entry": entry,
        "harness": harness,
        "request_id": request_id,
        "reset_from": reset_from,
        "room_at": room_at,
        "seen_at": seen_at,
        "slot": slot,
        "usage_account": usage_account,
        **named,
    }


__all__ = ["AGREE_S", "CLEARED_EVENT", "EVENT", "FALLBACK_HOURS", "FROM_CARD",
           "FROM_FALLBACK", "FROM_USAGE", "REASON", "USAGE_ASKED_EVENT", "Card", "Hold",
           "UsageReset", "card", "detail", "for_request", "hold", "reset_words",
           "usage_asked", "usage_reset"]
