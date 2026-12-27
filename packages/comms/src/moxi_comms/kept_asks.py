"""Which asks the module that keeps questions holds: the one mark that keeps comms from
counting an ask that is counted there.

comms counts an ask to the operator, a `[reply-once]` message to the operator's name that
nothing answers yet (`replies.is_ask`), on Home's count line unless the module that keeps
questions is known to hold it. That module holds it once its `record` (`asks.py`) answered
at least one question as recorded or marked as put for the message: it counts the ask
then, as its questions. So the process that posted the send, right after `record`
answers, writes one `kept_asks` row for the message (`keep`), and `/api/mail-state` says
`kept_by` on that ask (`kept`).

A gap in what is known counts an ask twice for a while, and never loses one:

- no module keeps questions, none was found for the send, nothing was recorded, or the
  send was cut off after the post: no row, so comms counts the ask;
- some questions were recorded and some failed: a row, so the questions recorded are
  counted where they are kept; the sender was told which failed and how to record them;
- the row can't be written (no store, a store a newer comms wrote, one that can't be
  opened): no row, logged, and the send's outcome is unchanged. A mark never makes the
  store;
- a message posted before this mark existed, or by an older comms: no row, so it may be
  counted twice until it stops waiting, at most `constants.ASK_TTL`.

Rows past twice `ASK_TTL` are of asks no read counts any more, and each write takes them
out.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Iterable
from pathlib import Path

from moxi.store import transaction

from . import constants
from .paths import comms_db
from .store import open_write
from .store.books import stamp

log = logging.getLogger("comms.kept_asks")

#: How long a row is kept: twice the longest an ask waits.
KEEP_S = 2 * constants.ASK_TTL


def keep(message_id, by: str, *, target=None, env=None, now: float | None = None) -> bool:
    """Mark `message_id` as an ask whose questions `by` holds. True once the row is
    written; False, logged, when it can't be, which leaves the ask counted by comms."""
    at = time.time() if now is None else now
    found = Path(target) if target is not None else comms_db(env)
    if not found.exists():
        log.warning("couldn't mark message %s as kept by %s: there is no %s", message_id,
                    by, found)
        return False
    try:
        mid = int(message_id)
        conn = open_write(found, env=env)
    except Exception as exc:  # noqa: BLE001 - a mark that can't be written is a count twice
        log.warning("couldn't mark message %s as kept by %s: %s: %s", message_id, by,
                    type(exc).__name__, exc)
        return False
    try:
        with transaction(conn):
            conn.execute("INSERT OR REPLACE INTO kept_asks(message_id, kept_by, kept_at) "
                         "VALUES (?, ?, ?)", (mid, str(by), stamp(at)))
            conn.execute("DELETE FROM kept_asks WHERE kept_at < ?", (stamp(at - KEEP_S),))
        return True
    except sqlite3.Error as exc:
        log.warning("couldn't mark message %s as kept by %s: %s: %s", message_id, by,
                    type(exc).__name__, exc)
        return False
    finally:
        conn.close()


def kept(conn: sqlite3.Connection, message_ids: Iterable) -> dict[str, str]:
    """Of `message_ids`, those marked, each with who keeps its questions. A store from
    before the mark holds none."""
    ids = sorted({int(mid) for mid in message_ids})
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    try:
        rows = conn.execute("SELECT message_id, kept_by FROM kept_asks "
                            f"WHERE message_id IN ({marks})", ids).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return {}
        raise
    return {str(row[0]): str(row[1]) for row in rows}


__all__ = ["KEEP_S", "keep", "kept"]
