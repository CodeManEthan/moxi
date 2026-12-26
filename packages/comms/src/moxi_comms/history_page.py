"""The messages `moxi comms history NAME` and a session's `history` tool show: the newest
`#names` messages from or to one identity.

Both read the one page this module picks, and each spells its rows in its own words (a
test holds the two lines equal). The record is read back from its newest message in
steps (`archive.read_back`: comms.db's, then an older comms' archive, which comes before
them) until the identity's messages are found or the record ends, so a name that wrote
an hour ago in a busy room is found, and no read takes the whole record at once.

A message that can be neither from nor to the identity is passed over before its line
zero is parsed or its author looked up (`may_concern`), and only the steps from the
page's newest row back are kept, so a name with few messages or none reads a long
record cheaply.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from . import archive, attribution, machine_line
from .record import Message
from .scoping import tag_matches

#: How many messages of the record one step reads back, when the page asks for fewer.
READ_STEP = 200


@dataclass(frozen=True)
class Page:
    """`rows`: `(message, machine line, author, "from" | "to")`, ascending. `effective`:
    each message id's audience, written or inherited, for the record from the page's
    oldest row to its newest; a referent older than the page is not in it. `from_archive`
    tells whether one of the rows' messages is the archive's, by the object, since an
    archive id can be one comms.db also used."""

    rows: list
    effective: dict
    from_archive: Callable[[Message], bool]


def read(db, record, room_id, identity: str, limit: int, *, skip: int = 0,
         window: tuple | None = None) -> Page:
    """The newest `limit` messages from or to `identity`, after its newest `skip`, over
    `db` (comms.db's connection, for each author) and `record`'s room `room_id`. With
    `window` (an agent-N binding's `(start, end)`, epoch seconds, `end` None while it is
    bound) only the messages sent inside it count."""
    want = limit + skip
    steps: list[list[Message]] = []
    older: set[int] = set()
    picked: list[tuple] = []
    for msgs, is_archive in archive.read_back(record, room_id, max(want, READ_STEP)):
        for m in reversed(msgs):
            row = _row(db, m, identity, window)
            if row is not None:
                picked.append(row)
                if len(picked) == want:
                    break
        if len(picked) > skip:
            # This step holds the page's newest row, or one older: `_effective` reads it.
            steps.append(msgs)
            if is_archive:
                older.update(id(m) for m in msgs)
        if len(picked) >= want:
            break
    rows = picked[skip:want][::-1]
    return Page(rows, _effective(steps, rows), lambda m: id(m) in older)


def _row(db, m: Message, identity: str, window) -> tuple | None:
    if not may_concern(m, identity):
        return None
    ml = machine_line.parse(m.content)
    if ml is None or (window is not None and not in_window(m, window)):
        return None
    author = attribution.from_record(db, m)
    if author.qualified == identity:
        return (m, ml, author, "from")
    if any(tag_matches(t, identity) for t in ml.recipients):
        return (m, ml, author, "to")
    return None


def may_concern(m: Message, identity: str) -> bool:
    """Can `m` be from or to `identity`, by what its row shows with no parse or lookup?
    It can be from it when its author's qualified name is `identity`, or is the
    directory's to tell (an operator's row). It can be to it only when the identity's
    name is in its line zero, case aside, since a tag that names the identity holds that
    name (`scoping.identity_of`). True lets a message through to the full reading;
    False is only ever said of one that reading would pass over too."""
    qualified = attribution.qualified_from_row(m)
    if qualified is None or qualified == identity:
        return True
    content = m.content or ""
    end = content.find("\n")
    line = content if end < 0 else content[:end]
    return identity.partition("@")[0].lower() in line.lower()


def _effective(steps: list[list[Message]], rows: list) -> dict:
    """Each message's audience, oldest first, for the record the rows span: the one line
    zero carries, or the one its referent had."""
    if not rows:
        return {}
    first, last = rows[0][0], rows[-1][0]
    effective: dict = {}
    started = False
    for msgs in reversed(steps):
        for m in msgs:
            started = started or m is first
            if not started:
                continue
            ml = machine_line.parse(m.content)
            if ml is not None:
                effective[m.id] = ml.audience or (effective.get(ml.reply_to)
                                                  if ml.reply_to else None)
            if m is last:
                return effective
    return effective


def in_window(msg: Message, window) -> bool:
    """Was `msg` sent inside `window`, an agent-N binding's `(start, end)`, give or take a
    second at each end?"""
    from .daemon import _epoch

    start, end = window
    ts = _epoch(msg.timestamp)
    return ts >= start - 1 and (end is None or ts <= end + 1)
