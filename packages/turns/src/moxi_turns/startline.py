"""turns' start line: a session's own id, at every start, resume, clear and compaction.

A launcher can stamp a session's id at launch, but a clear starts a new session with a new
id, so that stamp goes stale. turns reaches every session, launched or started by hand, and
says the id it has now. The row is in turns' `LISTENERS` and speaks only while `turns` is on
`start.order`; the shipped default list leaves it off.

`preview` is turns' entry in the start count's group (`moxi_turns.startcost`): the same
line, with an id of the usual length in place of the session's, which does not exist yet.
Like the row, it counts only while `turns` is on the start list.

Imports nothing beyond the standard library at load; `preview` imports the start count's
part type when it is called.
"""

from __future__ import annotations


def line(session_id: str, source: str | None) -> str:
    """The start line for `session_id` at a start of `source`."""
    return (f"This session's id is {session_id} (as of this {source or 'start'}). It "
            "replaces any session id given at launch, which a clear makes stale.")


#: A session id of the usual length (a UUID's), for the preview of a session not started yet.
PREVIEW_ID = "00000000-0000-0000-0000-000000000000"
#: The source the preview's line names: a launch's start.
PREVIEW_SOURCE = "startup"


def preview(request) -> list:
    """turns' start preview: the line a launch's start would give, with `PREVIEW_ID` for
    the session's id. No side effect."""
    from .startcost import StartPart

    return [StartPart(kind="text", text=line(PREVIEW_ID, PREVIEW_SOURCE),
                      note="the session's own id",
                      if_off="its own session id after a clear")]


def answer(event) -> str | None:
    """The `start` row: the line, or None for a start with no session id."""
    session_id = getattr(event, "session_id", None)
    if not session_id:
        return None
    return line(session_id, getattr(event, "source", None))


__all__ = ["PREVIEW_ID", "PREVIEW_SOURCE", "answer", "line", "preview"]
