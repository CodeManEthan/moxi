"""Hook results turns keeps because the harness's own session record does not mark them.

OpenCode's plugin writes one JSON line for each refusal it throws, under
``STATE/turns/hook-results/opencode``. Each session has one current file and one older
generation. The plugin owns writing and sweeping; this module owns the path, bounds and
file-name rule it copies, and reads both generations for turns' page server. Pi's
directory, ``STATE/turns/hook-results/pi``, is named in the settings beside Pi's placed
extension (`pi_setup`); nothing writes records there, so a read of it is empty.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Mapping
from pathlib import Path

#: The store's name in `STORES`, and its directory under turns' state directory.
STORE = "hook-results"
#: Harnesses whose unmarked results turns keeps today.
HARNESSES = ("opencode", "pi")
#: The longest result text kept, in Unicode code points.
TEXT_MAX_CHARS = 8_000
#: The most bytes in one session-file generation.
FILE_MAX_BYTES = 128 * 1024
#: The most bytes kept for one harness before its least recently written sessions go.
HARNESS_MAX_BYTES = 64 * 1024 * 1024
#: The shortest time between sweeps of one harness directory.
SWEEP_INTERVAL_S = 24 * 60 * 60
#: The sweep's shared stamp file in a harness directory.
SWEEP_FILE = ".sweep"
#: A session id that can be its own file name on Windows, macOS and Linux.
SAFE_SESSION_PATTERN = r"^[A-Za-z0-9._-]{1,100}$"
_SAFE_SESSION = re.compile(SAFE_SESSION_PATTERN)


def file_name(session_id: str) -> str:
    """The portable file-name part for `session_id`: itself when safe, else its SHA-256."""
    if _SAFE_SESSION.fullmatch(session_id):
        return session_id
    return hashlib.sha256(session_id.encode()).hexdigest()


def harness_dir(harness: str, env: Mapping[str, str] | None = None) -> Path:
    """``STATE/turns/hook-results/<harness>`` for `env`."""
    if harness not in HARNESSES:
        raise ValueError(f"turns keeps no hook results for {harness}")
    from moxi.paths import Layout

    from .config import MODULE

    return Layout(MODULE).state_dir(env) / STORE / harness


def record_path(harness: str, session_id: str,
                env: Mapping[str, str] | None = None) -> Path:
    """The current JSON-lines file for `session_id` under `harness`."""
    return harness_dir(harness, env) / f"{file_name(session_id)}.jsonl"


def read(harness: str, session_id: str, *, since: float | None = None,
         env: Mapping[str, str] | None = None) -> list[dict]:
    """Kept records for one session, oldest first and after `since` when it is given.

    Unknown harnesses, an empty session id and a malformed bound read empty. A record for
    another session in the same file is ignored.
    """
    if harness not in HARNESSES or not isinstance(session_id, str) or not session_id:
        return []
    if since is not None and (isinstance(since, bool) or not isinstance(since, (int, float))
                              or not math.isfinite(since)):
        return []
    from moxi import files

    records = files.read_records(record_path(harness, session_id, env))
    return [record for record in records
            if _is_record(record, harness, session_id)
            and (since is None or record["at"] > since)]


def _is_record(record: object, harness: str, session_id: str) -> bool:
    """Whether `record` has the plugin's complete stored form for this session."""
    if not isinstance(record, dict) or set(record) != {
            "at", "harness", "session_id", "agent_id", "event", "tool", "tool_use_id",
            "outcome", "text", "text_bytes"}:
        return False
    at, text_bytes = record.get("at"), record.get("text_bytes")
    return (
        isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at)
        and record.get("harness") == harness
        and record.get("session_id") == session_id
        and (record.get("agent_id") is None or isinstance(record.get("agent_id"), str))
        and record.get("event") == "tool.execute.before"
        and isinstance(record.get("tool"), str)
        and isinstance(record.get("tool_use_id"), str)
        and record.get("outcome") == "refused"
        and isinstance(record.get("text"), str)
        and isinstance(text_bytes, int) and not isinstance(text_bytes, bool) and text_bytes >= 0
    )


__all__ = ["FILE_MAX_BYTES", "HARNESS_MAX_BYTES", "HARNESSES", "SAFE_SESSION_PATTERN",
           "STORE", "SWEEP_FILE", "SWEEP_INTERVAL_S", "TEXT_MAX_CHARS", "file_name",
           "harness_dir", "read", "record_path"]
