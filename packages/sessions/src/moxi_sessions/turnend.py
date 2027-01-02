"""Whether an Antigravity session's last turn has ended, from its own transcript.

`turn_end` reads only Antigravity; for any other harness it returns None, since no
turn-end rule is shown for one. It returns no text of any record.

A session's turn has ended only when its own last record is a final answer,
its background commands have ended, and every subagent it spawned has ended too.
A named background command stays open until a system message reports that task's
end. Timer messages leave commands open. Older records without task names use
the legacy completion message.

The subagents are the ones
`moxi_sessions.antigravity.tracking_links` names from the conversation's
`.system_generated/subagents/` folder, listed fresh on this read with no cap; the
folder is the matched conversation's own, and each child is looked for under the
same `brain` folder. A child already read in this read, a tracking entry that
isn't a link, a tracking folder that cannot be listed, a child whose record can't
be read, and a last record with no
`created_at` on either side all hold the turn, each with its own line. A child
that ends after the parent's last record holds it too, counted with the children
still to come back, since the parent's wakeup hasn't been written yet. A tracking
folder that isn't there holds nothing.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import antigravity
from .claude import parse_timestamp
from .source import HarnessRoot, roots

ANTIGRAVITY = "antigravity"

_BACKGROUND_TASK = re.compile(
    r"(?:Created At: [^\r\n]+\r?\n)?Tool is running as a background task with task id: (\S+)"
)
_TASK_END = re.compile(
    r'^\[Message\] (?:timestamp=\S+ )?sender=(\S+) (?:priority=\S+ )?content=Task id "\1" '
)


@dataclass(frozen=True)
class TurnEnd:
    """One turn-end read: the session it found, whether its last turn has ended, the
    last record as `(line, created_at)` in epoch seconds (None for either when the
    record has none), why, and the set of `(parent, child)` tracking links read in an
    ended conversation tree."""

    session: str | None
    ended: bool
    last: tuple[int, float | None] | None
    why: str
    links: frozenset[tuple[str, str]] = frozenset()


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


def _finished_task(content: str) -> str | None:
    if content.startswith("The following is a <SYSTEM_MESSAGE>"):
        content = content.partition("\n<SYSTEM_MESSAGE>\n")[2]
    match = _TASK_END.match(content)
    return match[1] if match else None


def _assess(session: str, path: Path, seen: set[str]) -> TurnEnd:
    lines = _read_lines(path)
    if lines is None:
        return TurnEnd(session, ended=False, last=None, why="its record can't be read")
    running_tasks: set[str] = set()
    unnamed_commands = 0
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
        kind = entry.get("type")
        status = entry.get("status")
        content = entry.get("content")
        if kind == "GENERIC" and status == "RUNNING":
            match = _BACKGROUND_TASK.match(content) if isinstance(content, str) else None
            if match:
                running_tasks.add(match[1])
            else:
                unnamed_commands += 1
        elif kind == "SYSTEM_MESSAGE" and status == "DONE":
            finished = _finished_task(content) if isinstance(content, str) else None
            if finished is not None:
                running_tasks.discard(finished)
            elif (unnamed_commands and entry.get("source") == "SYSTEM"
                  and (content == "it ended" or "content" not in entry)):
                unnamed_commands -= 1
    if last_entry is None:
        return TurnEnd(session, ended=False, last=None, why="no record yet")
    waiting = len(running_tasks) + unnamed_commands
    if waiting:
        return TurnEnd(session, ended=False, last=last,
                       why=f"{waiting} background command still to come back")
    if not (last_entry.get("type") == "PLANNER_RESPONSE"
            and last_entry.get("source") == "MODEL"
            and last_entry.get("status") == "DONE"
            and not last_entry.get("tool_calls")):
        return TurnEnd(session, ended=False, last=last,
                       why="its last record is not a final answer")
    if last is None or last[1] is None:
        return TurnEnd(session, ended=False, last=last,
                       why="its last record has no time")
    session_dir = antigravity.conversation_dir(path)
    if session_dir is None:
        return TurnEnd(session, ended=True, last=last, why="turn ended")
    found = antigravity.tracking_links(session_dir)
    if found.unreadable is not None:
        return TurnEnd(session, ended=False, last=last,
                       why=(f"the subagents folder cannot be listed: "
                            f"{found.unreadable}"))
    if found.holds:
        return TurnEnd(session, ended=False, last=last,
                       why=(f"a subagent tracking entry can't be read as a link: "
                            f"{found.holds[0].name}"))
    still = 0
    links = frozenset((session, link.child_id) for link in found.links
                      if link.child_id is not None)
    brain_dir = session_dir.parent
    for link in found.links:
        child_id = link.child_id
        if child_id is None:
            continue
        if child_id in seen:
            return TurnEnd(session, ended=False, last=last,
                           why="a subagent link names a record already read")
        child_path = (brain_dir / child_id / ".system_generated" / "logs"
                      / "transcript.jsonl")
        if not child_path.is_file():
            return TurnEnd(session, ended=False, last=last,
                           why="a subagent's record can't be read")
        child = _assess(child_id, child_path, seen | {child_id})
        if child.ended:
            links |= child.links
            if child.last is None or child.last[1] is None or child.last[1] > last[1]:
                still += 1
            continue
        if child.why == "its last record has no time":
            return TurnEnd(session, ended=False, last=last,
                           why="a subagent's last record has no time")
        if (child.why == "its record can't be read" or child.why == "no record yet"
                or "doesn't parse" in child.why):
            return TurnEnd(session, ended=False, last=last,
                           why="a subagent's record can't be read")
        if (child.why.startswith("a subagent tracking entry")
                or child.why.startswith("a subagent link")
                or child.why.startswith("the subagents folder cannot be listed")
                or child.why.startswith("a subagent's")):
            return TurnEnd(session, ended=False, last=last, why=child.why)
        still += 1
    if still:
        return TurnEnd(session, ended=False, last=last,
                       why=f"{still} subagents still to come back")
    return TurnEnd(session, ended=True, last=last, why="turn ended", links=links)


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
    return _assess(session, path, {session})


__all__ = ["TurnEnd", "turn_end"]
