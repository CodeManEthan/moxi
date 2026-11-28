"""notes' section of the connector's `startup` tool, `last-wrap-up`, titled `Last
checkpoint`: when the newest checkpoint was filed, what the conversation was about, the
path `read_note` takes to read it whole, and the first four things it left open or to do.

**Which file.** The section shows a file only when it checks out as `wrap_up`'s own
(`chats.check`): it lies directly in the chats folder, its header carries `filed_at` and
`digest`, and the digest of its body matches. Of those, it shows a file only when its path
line can be shown whole and as it is (`chats.path_line`: the path at most 180 characters,
and a line the chat redaction leaves unchanged), the same check `wrap_up` runs when it
names a file. A file that fails either is skipped, and the next older one that passes is
shown. Of the names in the chats folder that have a checkpoint's form and a time in the
last 7 days (`LAST_WRAP_UP_DAYS`), at most 20 are opened, newest first by name. With none,
the read returns None and the section shows nothing.

**Its lines**, at most 6:

1. `Filed Nov 25, 21:40 UTC: <title>.`, the title cut to 120 characters, and when the
   lists hold more than are shown, `Also 3 more open and 2 more follow-ups.` on the same
   line: at most 188 characters, so the connector's cut never takes it.
2. `read_note path: <path>.`, the path alone, at most 197 characters, never cut or
   changed.
3. Up to 4 items, the Open list first, then the Follow-ups: `Open: <item>`, `Follow-up:
   <what> (<who>)`, each cut to 200 characters with `…`.

The title and the items come from the body, which the digest covers. Counts: `open` and
`follow_ups`, each list's full length. Every line goes through the chat redaction again on
the way out; a line that comes back unscanned is dropped and counted.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from . import chats, pathrules
from .pathrules import RedactionOff, Refused

KIND = "last-wrap-up"
TITLE = "Last checkpoint"
#: Days back a checkpoint is shown for.
LAST_WRAP_UP_DAYS = 7
#: The most files the read opens, newest first by name.
OPENED_MAX = 20
#: The longest title the first line shows, the most items shown, and the longest item line.
TITLE_CHARS = 120
ITEMS_SHOWN = 4
LINE_CHARS = 200
#: The title shown when a checkpoint's body has none.
NO_TITLE = "untitled"
#: An off reading's reasons: fixed text, no data.
WHY_REDACTION = "secrets can't be checked"
WHY_ROOT = "the notes folder can't be read"
WHY_PLACE = "the chats folder is outside the notes folder or kept out of the chat"

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov",
           "Dec")


def when(at: datetime) -> str:
    """`at` as `Nov 25, 21:40 UTC`, in English whatever the locale."""
    return f"{_MONTHS[at.month - 1]} {at.day}, {at:%H:%M} UTC"


def cut(text: str, limit: int) -> str:
    """`text`, or its first `limit` - 1 characters and `…` when it is longer than
    `limit`."""
    return text if len(text) <= limit else text[:limit - 1] + "…"


def more(open_left: int, follow_ups_left: int) -> str:
    """The clause counting the items not shown, or empty when every item is shown."""
    said = []
    if open_left:
        said.append(f"{open_left} more open")
    if follow_ups_left:
        said.append(f"{follow_ups_left} more follow-up{'' if follow_ups_left == 1 else 's'}")
    return f" Also {' and '.join(said)}." if said else ""


def lines(found: chats.WrapUp, path_line: str) -> tuple[list[str], dict[str, int]]:
    """The section's lines for the checkpoint `found`, whose path line is `path_line`,
    before the redaction on the way out, and its counts."""
    lists = chats.heading_lists(found.body)
    open_items, follow_ups = lists.get("Open", []), lists.get("Follow-ups", [])
    shown = ([f"Open: {item}" for item in open_items]
             + [f"Follow-up: {item}" for item in follow_ups])[:ITEMS_SHOWN]
    open_shown = min(len(open_items), ITEMS_SHOWN)
    follow_ups_shown = len(shown) - open_shown
    title = cut(chats.title(found.body) or NO_TITLE, TITLE_CHARS)
    first = (f"Filed {when(found.filed)}: {title}."
             + more(len(open_items) - open_shown, len(follow_ups) - follow_ups_shown))
    out = [first, path_line] + [cut(item, LINE_CHARS) for item in shown]
    return out, {"open": len(open_items), "follow_ups": len(follow_ups)}


def newest(where: chats.Place, now: datetime) -> tuple[chats.WrapUp, str] | None:
    """The newest checkpoint of the last `LAST_WRAP_UP_DAYS` days that checks out and
    whose path line shows whole and as it is, of at most `OPENED_MAX` opened, with that
    line. Raises `RedactionOff`."""
    got = chats.recent(where, now, back=timedelta(days=LAST_WRAP_UP_DAYS),
                       at_most=OPENED_MAX)
    while got:
        found = chats.newest(got)
        line = chats.path_line(found.rel)
        if line is not None:
            return found, line
        got = [w for w in got if w is not found]
    return None


def read(reading: Any, check_redaction, *, now: datetime | None = None):
    """The section's reading, built with the connector's `Reading` (`reading`):
    `check_redaction()` answers None when every chat set runs. None when no checkpoint
    checks out."""
    if check_redaction() is not None:
        return reading(state="off", why=WHY_REDACTION)
    try:
        root_dir = pathrules.notes_root()
        where = chats.place(root_dir)
        picked = newest(where, now or datetime.now(UTC))
        if picked is None:
            return None
        text, counts = lines(*picked)
        shown = [pathrules.chat_redact(line) for line in text]
    except RedactionOff:
        check_redaction()
        return reading(state="off", why=WHY_REDACTION)
    except Refused as exc:
        return reading(state="off", why=WHY_ROOT if exc.code == "no-root" else WHY_PLACE)
    kept = tuple(line for line in shown if line != pathrules.UNSCANNED)
    return reading(lines=kept, counts=counts, unscanned=len(shown) - len(kept))


__all__ = ["ITEMS_SHOWN", "KIND", "LAST_WRAP_UP_DAYS", "LINE_CHARS", "OPENED_MAX",
           "TITLE", "TITLE_CHARS", "cut", "lines", "more", "newest", "read", "when"]
