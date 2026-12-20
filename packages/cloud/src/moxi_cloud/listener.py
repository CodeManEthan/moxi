"""cloud's turns listener: at a session start, resume, clear or compaction,
and at each turn end, start the notes watcher in a cloud session.

Outside a cloud session it does nothing. It returns at once and never waits
on the watcher.
"""

from __future__ import annotations

import os


def ready(event) -> None:
    env = getattr(event, "env", None) or os.environ
    if env.get("CLAUDE_CODE_REMOTE") != "true":
        return None
    source = getattr(event, "source", "") or ""
    # Sources read startup, resume, clear or compact.
    try:
        from . import watch
        watch.record_hook(env, source)
        watch.start_background(env, starter="hook")
    except Exception:  # noqa: BLE001 -- a listener never breaks a session
        return None
    return None


__all__ = ["ready"]
