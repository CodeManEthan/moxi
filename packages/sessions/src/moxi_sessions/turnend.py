"""Whether an Antigravity session's last turn has ended, from its own transcript.

`turn_end` reads only Antigravity; for any other harness it returns None, since no
turn-end rule is shown for one. It returns no text of any record.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .claude import parse_timestamp
from .source import HarnessRoot, roots

ANTIGRAVITY = "antigravity"


@dataclass(frozen=True)
class TurnEnd:
    """One turn-end read: the session it found, whether its last turn has ended, the
    last record as `(line, created_at)` in epoch seconds (None for either when the
    record has none), and why."""

    session: str | None
    ended: bool
    last: tuple[int, float | None] | None
    why: str


def _root_paths(root: Any) -> list[Path]:
    if root is None:
        return [item.path for item in roots(ANTIGRAVITY)]
    if isinstance(root, HarnessRoot):
        return [root.path]
    if isinstance(root, (str, Path)):
        return [Path(root)]
    return [item.path if isinstance(item, HarnessRoot) else Path(item) for item in root]


def _parse_line(data: str) -> dict[str, Any] | None:
    try:
        entry = json.loads(data)
    except ValueError:
        return None
    return entry if isinstance(entry, dict) else None


def _read_lines(path: Path) -> list[str] | None:
    try:
        return path.read_text(encoding="utf-8", errors="strict").splitlines()
    except (OSError, UnicodeDecodeError):
        return None


def _first_record(path: Path) -> dict[str, Any] | None:
    lines = _read_lines(path)
    if not lines:
        return None
    return _parse_line(lines[0])


def _candidates(*, opening: str, since: float, root: Any) -> list[tuple[str, Path]]:
    threshold = math.floor(since)
    found: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for root_path in _root_paths(root):
        brain = root_path / "brain"
        try:
            session_dirs = sorted(brain.iterdir(), key=lambda item: item.name)
        except OSError:
            continue
        for session_dir in session_dirs:
            if session_dir.name in seen or not session_dir.is_dir():
                continue
            path = (session_dir / ".system_generated" / "logs" / "transcript.jsonl")
            try:
                changed = path.stat().st_mtime
            except OSError:
                continue
            if changed < threshold:
                continue
            first = _first_record(path)
            if first is None or first.get("type") != "USER_INPUT":
                continue
            created = parse_timestamp(first.get("created_at"))
            if created is None or created < threshold:
                continue
            content = first.get("content")
            if not isinstance(content, str) or opening not in content:
                continue
            seen.add(session_dir.name)
            found.append((session_dir.name, path))
    return found


def _assess(session: str, path: Path) -> TurnEnd:
    lines = _read_lines(path)
    if lines is None:
        return TurnEnd(session, ended=False, last=None, why="its record can't be read")
    waiting = 0
    last: tuple[int, float | None] | None = None
    last_entry: dict[str, Any] | None = None
    for number, data in enumerate(lines, start=1):
        if not data.strip():
            continue
        entry = _parse_line(data)
        if entry is None:
            return TurnEnd(session, ended=False, last=last,
                           why=f"line {number} doesn't parse")
        created = parse_timestamp(entry.get("created_at"))
        last = (number, created)
        last_entry = entry
        if entry.get("type") == "GENERIC" and entry.get("status") == "RUNNING":
            waiting += 1
        elif entry.get("type") == "SYSTEM_MESSAGE":
            waiting = max(0, waiting - 1)
    if last_entry is None:
        return TurnEnd(session, ended=False, last=None, why="no record yet")
    if waiting:
        return TurnEnd(session, ended=False, last=last,
                       why=f"{waiting} background command still to come back")
    if (last_entry.get("type") == "PLANNER_RESPONSE"
            and last_entry.get("source") == "MODEL"
            and last_entry.get("status") == "DONE"
            and not last_entry.get("tool_calls")):
        return TurnEnd(session, ended=True, last=last, why="turn ended")
    return TurnEnd(session, ended=False, last=last,
                   why="its last record is not a final answer")


def turn_end(harness: str, *, opening: str, since: float | None,
             root: Any = None) -> TurnEnd | None:
    """Whether the Antigravity session that opened with `opening` at or after `since`
    has ended its last turn.

    Of the sessions under Antigravity's roots whose transcript changed at or after
    `since`, the ones whose first record is a `USER_INPUT` with `created_at` at or
    after `since` (taken down to the whole second, as Antigravity writes it) and whose
    `content` holds `opening`. Exactly one is read; none gives `ended` False with
    "no record yet", and two or more give `ended` False naming them. `root` is one
    root handed in, as `find` takes it. Returns None for any other harness.
    """
    if harness != ANTIGRAVITY:
        return None
    if since is None:
        return TurnEnd(None, ended=False, last=None, why="no start time")
    found = _candidates(opening=opening, since=float(since), root=root)
    if not found:
        return TurnEnd(None, ended=False, last=None, why="no record yet")
    if len(found) > 1:
        names = ", ".join(name for name, _path in found)
        return TurnEnd(None, ended=False, last=None,
                       why=f"more than one record matches: {names}")
    session, path = found[0]
    return _assess(session, path)


__all__ = ["TurnEnd", "turn_end"]
