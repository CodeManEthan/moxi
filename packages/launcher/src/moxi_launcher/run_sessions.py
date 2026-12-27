"""The desk's read of launches made by units' runs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from . import names, store

WINDOW_DAYS = 7


def read_run_sessions(call: Any) -> dict[str, Any]:
    """`GET /api/run-sessions`: each unit's launches in the last seven days, newest first."""
    from . import pagehandlers

    with call.busy("read"):
        try:
            now = datetime.now(timezone.utc)
            since = now - timedelta(days=WINDOW_DAYS)
            with store.reading() as conn:
                rows = () if conn is None else store.unit_launches(conn, since=since, until=now)
                sessions = [{"run_unit": row.values[store.RUN_UNIT],
                             "started_at": row.created_at,
                             "name": names.shown(row),
                             "harness": row.harness,
                             "session_id": row.session_id}
                            for row in rows]
            return pagehandlers._up(sessions=sessions)
        except Exception as exc:
            return pagehandlers._failed(exc, "reading launches made by units failed",
                                        sessions=[])
