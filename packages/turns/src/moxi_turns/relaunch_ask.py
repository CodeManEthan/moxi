"""The endpoint's standing /relaunch request survives a reload of the same session."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

from moxi import files

log = logging.getLogger("moxi.turns.relaunch_ask")

MAX_AGE_S = 3600
DIR = "relaunch-asks"
PROMPT = ("The person typed /relaunch. Use the handoff skill to write your handoff and "
          "arm the relaunch as the skill says, as your last act. If you are already "
          "doing that, carry on without writing the handoff twice.")


def _path(state_dir: Path, session_id: str) -> Path:
    name = hashlib.sha256(session_id.encode()).hexdigest()
    return state_dir / DIR / f"{name}.json"


def record(state_dir: Path, session_id: str, *, at: float) -> None:
    """Write the request for this session, replacing any earlier request."""
    path = _path(state_dir, session_id)
    files.atomic_write(path, json.dumps({"session_id": session_id, "at": at}))


def standing(state_dir: Path, session_id: str) -> float | None:
    """The epoch time of a request that still stands, or None."""
    path = _path(state_dir, session_id)
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("the relaunch request for %s could not be read: %s", session_id, exc)
        return None
    if not isinstance(row, dict) or row.get("session_id") != session_id:
        return None
    at = row.get("at")
    now = time.time()
    if type(at) not in (int, float) or not now - MAX_AGE_S < at <= now:
        return None
    return float(at)


def end(state_dir: Path, session_id: str) -> None:
    """End the request when the person submits a line or leaves this session id."""
    try:
        _path(state_dir, session_id).unlink(missing_ok=True)
    except OSError as exc:
        log.warning("the relaunch request for %s could not be removed: %s", session_id, exc)
