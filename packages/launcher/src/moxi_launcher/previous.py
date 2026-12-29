"""The session a launched session replaced: `moxi launcher previous`.

    of_caller() -> Result                          # for the session this process runs in
    replaced(conn, row, session_id) -> Replaced    # the same answer, from the launch log

The answer is the newest session id that stood where the caller's stands now. It is read
from the launch log alone and writes nothing:

1. The launch has an earlier session id (a `/clear` gave it a new one): the id first seen
   just before the current one (`store.session_ids`). This comes first, so a launch that
   came from a relaunch and was cleared since answers what was cleared.
2. Else the launch replaced another (`relaunch_of` on its row): the last session id of
   the launch that row names. The row holds it from the launch's start, so the answer
   is the same while the run that made the launch is still open and after that run was
   removed from the log.
3. Else none.

**What the log can tell.** `session_ids` keeps each id of a launch once, with the time it
was first seen; it does not keep which id was current when another took over. So step 1
answers only when the current id is the launch's newest: the id first seen just before
it. A session whose current id is an older id of its launch (the person resumed it
inside the session), or an id the launch never recorded, replaced an id the log can't
name: the answer is none, `reason` `resumed`, and step 2 is not asked, since the launch
before this one is not what that session replaced. A launch made by `moxi launcher
resume` has the resumed id alone and no `relaunch_of`, so it answers none until it is
cleared.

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
#: Why there is no answer when the launch has other ids: the current id is not its newest.
RESUMED = "resumed"


@dataclass(frozen=True)
class Replaced:
    """The session a session replaced. `session_id` is None when it replaced none the
    log can name; `how` is `EARLIER_ID` or `RELAUNCH` when it is set; `request_id` is the
    launch that held the replaced id; `reason` is `RESUMED` when the log can't tell,
    else None."""

    session_id: str | None
    how: str | None = None
    request_id: str | None = None
    reason: str | None = None


def replaced(conn: sqlite3.Connection, row: store.LaunchRow, session_id: str) -> Replaced:
    """The session that `session_id`, the current id of the launch `row`, replaced (the
    module's three steps)."""
    known = [sid for sid, _ in store.session_ids(conn, row.request_id)]
    if known and known[-1] == session_id:
        if len(known) > 1:
            return Replaced(known[-2], EARLIER_ID, row.request_id)
    elif known or session_id != row.session_id:
        return Replaced(None, reason=RESUMED)
    if row.relaunch_of is None:
        return Replaced(None)
    before = [sid for sid, _ in store.session_ids(conn, row.relaunch_of)]
    if before:
        return Replaced(before[-1], RELAUNCH, row.relaunch_of)
    old = store.get(conn, row.relaunch_of)
    if old is None or not old.session_id:
        return Replaced(None)
    return Replaced(old.session_id, RELAUNCH, row.relaunch_of)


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
    if answer.reason == RESUMED:
        return (f"no previous session: session {current} is not the newest id of launch "
                f"{row.request_id}, so it was resumed there, and the launch log does not "
                "keep which session it took over from")
    return (f"no previous session: session {current} replaced none, its launch "
            f"{row.request_id} was not made by a relaunch and has had no other id")


__all__ = ["EARLIER_ID", "RELAUNCH", "RESUMED", "Replaced", "of_caller", "replaced"]
