"""The session a launched session replaced: `moxi launcher previous`.

    of_caller() -> Result                          # for the session this process runs in
    replaced(conn, row, session_id) -> Replaced    # the same answer, from the launch log

The launch log's `session-took-over` events name the predecessor of the current id.
A session still on the id it started with after a relaunch gets the last id recorded
for the replaced launch. A recorded start with no relaunch gives an empty answer,
including launches made through `moxi launcher resume` or `moxi launcher fork`.
If the log cannot establish the answer, the result is none with reason `order-unknown`.

None is an answer: exit 0, a line that says so, and with `--json` a null `session_id`.
A caller the launcher can't find is refused as `relaunch --self` refuses it
(`target.caller`), but slots is not asked: the answer needs no slot.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from moxi import exit as exits

from . import relaunch, store, target

#: How the answer was found: an earlier id of the same launch, or the launch it replaced.
EARLIER_ID = "earlier-id"
RELAUNCH = "relaunch"
#: The log cannot identify the session that was replaced.
ORDER_UNKNOWN = "order-unknown"


@dataclass(frozen=True)
class Replaced:
    """The session a session replaced. `session_id` is None when it replaced none the
    log can name; `how` is `EARLIER_ID` or `RELAUNCH` when it is set; `request_id` is the
    launch that held the replaced id; `reason` is `ORDER_UNKNOWN` when the log can't tell,
    else None."""

    session_id: str | None
    how: str | None = None
    request_id: str | None = None
    reason: str | None = None


def replaced(conn: sqlite3.Connection, row: store.LaunchRow, session_id: str) -> Replaced:
    """The predecessor of `session_id` on launch `row`, as its takeover events record."""
    with store.read_together(conn):
        recent = store.session_takeovers(conn, row.request_id)
        if not recent or recent[0].session_id != session_id:
            return Replaced(None, reason=ORDER_UNKNOWN)
        last = recent[0]
        left = last.detail.get("left")
        if left is not None:
            return Replaced(left, EARLIER_ID, row.request_id)
        if len(recent) == 1 and last.detail.get("start") is True:
            if row.relaunch_of is None:
                return Replaced(None)
            before = store.session_takeovers(conn, row.relaunch_of)
            if before and before[0].session_id is not None:
                return Replaced(before[0].session_id, RELAUNCH, row.relaunch_of)
        return Replaced(None, reason=ORDER_UNKNOWN)


def of_caller(*, pid: int | None = None, turns: Any | None = None,
              conn: sqlite3.Connection | None = None) -> relaunch.Result:
    """The session the caller's session replaced, as the verb's result: exit 0 with the
    id, or with none. Raises `target.caller`'s refusals for a caller that is no launched
    session. `pid`, `turns` and `conn` stand in as they do for `target.caller`."""
    with relaunch._store(conn) as c:
        found = target.caller(pid=pid, conn=c, turns=turns, slot=False)
        try:
            row = found.row
            current = getattr(found.session, "session_id", None) or found.session_id
            answer = replaced(c, row, current)
        finally:
            found.close()
    data = {"outcome": "none" if answer.session_id is None else "found",
            "session_id": answer.session_id, "how": answer.how,
            "request_id": answer.request_id, "reason": answer.reason,
            "current_session_id": current}
    return relaunch.Result(exits.OK, (_line(answer, current, row),), data=data)


def _line(answer: Replaced, current: str, row: store.LaunchRow) -> str:
    if answer.how == EARLIER_ID:
        return (f"previous session {answer.session_id}: the id this launch had just "
                f"before its current one, {current}")
    if answer.how == RELAUNCH:
        return (f"previous session {answer.session_id}: the last session of launch "
                f"{answer.request_id}, which this session's launch replaced")
    if answer.reason == ORDER_UNKNOWN:
        return (f"no previous session: the launch log for session {current} does not "
                "identify the session it replaced")
    return (f"no previous session: session {current} replaced none when launch "
            f"{row.request_id} started")


__all__ = ["EARLIER_ID", "ORDER_UNKNOWN", "RELAUNCH", "Replaced", "of_caller", "replaced"]
