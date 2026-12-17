"""The session reference kind a report's check asks memory for.

A reference is written `[session <id>]`. More text may follow the id inside the
brackets, after a comma or a space, as in `[session <id>, 2026-11-12]`. The id is real
when memory's index holds it: a main session's row, a subagent's `agent_id`, a
tool-result tail, or a source the index has read. An index that cannot be read holds
nothing, so the reference is not real. The index is not relative to the child's
directory.
"""

from __future__ import annotations

import sqlite3


class _Session:
    """One session reference kind: `pattern` finds the id, `resolve` says it is real."""

    pattern = r"\[session ([A-Za-z0-9_-][A-Za-z0-9_.-]*)(?:[, ][^\]]*)?\]"

    @staticmethod
    def resolve(reference: str, cwd: str) -> bool:
        """Whether memory's index holds session id `reference`. `cwd` is the child's
        directory; the index does not depend on it."""
        return _held(reference)


SESSION = _Session()


def _held(session_id: str) -> bool:
    """Whether the index holds `session_id`, asked through its indexes in this order:
    a main session's rows and tails by harness and id, a source by its session id, then
    a subagent's rows by `agent_id`. The first hit ends the lookup. On a generation from
    before schema step 4 the last two have no index to use and scan their tables, so
    only an id the first two miss is slow there."""
    from . import index
    from .settings import HARNESSES

    harnesses = ", ".join("?" * len(HARNESSES))
    try:
        with index.open_read() as reader:
            row = reader.conn.execute(
                f"SELECT 1 FROM rows WHERE harness IN ({harnesses}) AND session_id = ? "
                f"UNION ALL SELECT 1 FROM tails WHERE harness IN ({harnesses}) "
                "AND session_id = ? "
                "UNION ALL SELECT 1 FROM sources WHERE session_id = ? "
                "UNION ALL SELECT 1 FROM rows WHERE agent_id = ? "
                "LIMIT 1",
                (*HARNESSES, session_id, *HARNESSES, session_id, session_id,
                 session_id)).fetchone()
    except (index.IndexMissing, index.IndexUnreadable, OSError, sqlite3.Error):
        return False
    return row is not None


__all__ = ["SESSION"]
