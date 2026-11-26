"""notes' section of the connector's `startup` tool, `last-wrap-up`: whether a chat filed
a wrap-up lately, how much it left open, and the path `read_note` takes to read it.

The section shows a file only when it checks out as `wrap_up`'s own (`chats.check`): it
lies directly in the chats folder, its header carries `filed_at` and `digest`, and the
digest of its body matches. Of the names in the chats folder that have a wrap-up's form
and a time in the last 7 days (`LAST_WRAP_UP_DAYS`), at most 20 are opened, newest first
by name, and the newest by `filed_at` that checks out is shown. With none, the read
returns None and the section shows nothing.

It shows counts and the path only: when the wrap-up was filed, how many open items and
follow-ups it lists, and its path relative to the notes root. No title and no item
reaches a chat's start unasked; the file name still carries a slug of the title.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from . import chats, pathrules
from .pathrules import RedactionOff, Refused

KIND = "last-wrap-up"
TITLE = "Last wrap-up"
#: Days back a wrap-up is shown for.
LAST_WRAP_UP_DAYS = 7
#: The most files the read opens, newest first by name.
OPENED_MAX = 20
#: An off reading's reasons: fixed text, no data.
WHY_REDACTION = "secrets can't be checked"
WHY_ROOT = "the notes folder can't be read"
WHY_PLACE = "the chats folder is outside the notes folder or kept out of the chat"

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
           "Dec")


def when(at: datetime) -> str:
    """`at` as `Nov 25, 21:40 UTC`, in English whatever the locale."""
    return f"{_MONTHS[at.month - 1]} {at.day}, {at:%H:%M} UTC"


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def line(found: chats.WrapUp) -> tuple[str, dict[str, int]]:
    """The section's line for the wrap-up `found`, and its counts."""
    lists = chats.heading_items(found.body)
    open_items, follow_ups = lists.get("Open", 0), lists.get("Follow-ups", 0)
    counted = (f"{_plural(open_items, 'open item', 'open items')} and "
               f"{_plural(follow_ups, 'follow-up', 'follow-ups')}")
    text = f"Filed {when(found.filed)}, with {counted}. read_note path: {found.rel}."
    return text, {"open": open_items, "follow_ups": follow_ups}


def newest(where: chats.Place, now: datetime) -> chats.WrapUp | None:
    """The newest wrap-up of the last `LAST_WRAP_UP_DAYS` days that checks out, of at
    most `OPENED_MAX` opened. Raises `RedactionOff`."""
    got = chats.recent(where, now, back=timedelta(days=LAST_WRAP_UP_DAYS),
                       at_most=OPENED_MAX)
    return max(got, key=lambda w: (w.filed, w.rel), default=None)


def read(reading: Any, check_redaction, *, now: datetime | None = None):
    """The section's reading, built with the connector's `Reading` (`reading`):
    `check_redaction()` answers None when every chat set runs. None when no wrap-up
    checks out."""
    if check_redaction() is not None:
        return reading(state="off", why=WHY_REDACTION)
    try:
        root_dir = pathrules.notes_root()
        where = chats.place(root_dir)
        found = newest(where, now or datetime.now(UTC))
        if found is None:
            return None
        text, counts = line(found)
        shown = pathrules.chat_redact(text)
    except RedactionOff:
        check_redaction()
        return reading(state="off", why=WHY_REDACTION)
    except Refused as exc:
        return reading(state="off", why=WHY_ROOT if exc.code == "no-root" else WHY_PLACE)
    if shown == pathrules.UNSCANNED:
        return reading(counts=counts, unscanned=1)
    return reading(lines=(shown,), counts=counts)


__all__ = ["KIND", "LAST_WRAP_UP_DAYS", "OPENED_MAX", "TITLE", "line", "newest", "read",
           "when"]
