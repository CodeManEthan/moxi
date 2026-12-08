"""Which lines of a pull's copy the store keeps, and how a pull merges into a stored copy.

**The cloud's lines** (`cloud_lines`). A pull's copy holds the cloud session's lines, then
lines its own local session wrote: a resumed line, a continued line, the pull's prompt and
its answer, and bookkeeping. The store keeps only the cloud's: the lines with a `uuid`
and `remoteSourced` true, in file order, plus a `stop_hook_summary` line whose
`parentUuid` names a line already taken as the cloud's. Every other line is dropped, never
marked and kept, and so is a line that doesn't parse (a killed pull's cut last line). Each
kept line's `sessionId` becomes the store id and its `cwd` is removed (`as_stored`);
every other field is as Claude Code wrote it.

**The merge** (`merge`). With S the stored lines and P the pull's: when P starts with a
`compact_boundary` whose `logicalParentUuid` L is stored, the result is S up to and
including L, then P; when L isn't stored, S then P, and a gap is recorded (`before the
first pull` when S is empty); otherwise P starts at the session's start and the result is
P. A uuid already in the result is never added twice. A killed pull's copy may be cut
short, so it can't show what the cloud no longer holds: with `is_whole` false the result
is S, then P's lines S doesn't hold, and nothing stored is replaced or dropped.

**Writing** (`write`). When the result begins with every stored line, the new lines are
appended, unless the file ends in a cut line; any other result is written whole with the core's `atomic_write`, and a failed
replace leaves the stored file as it was.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import files

STOP_HOOK_SUMMARY = "stop_hook_summary"
COMPACT_BOUNDARY = "compact_boundary"
GAP_COMPACTED = "the turns between the last stored line and a compaction survive only as its summary"
GAP_FIRST = "before the first pull"


def parse_lines(raw: Iterable[bytes | str]) -> list[dict]:
    """Every line of `raw` that parses as a JSON object, in order; the rest are skipped."""
    out: list[dict] = []
    for each in raw:
        if not each.strip():
            continue
        try:
            line = json.loads(each)
        except ValueError:
            continue
        if isinstance(line, dict):
            out.append(line)
    return out


def cloud_lines(lines: Sequence[dict]) -> list[dict]:
    """The lines of a pull's copy that the cloud session wrote, in file order."""
    kept: list[dict] = []
    taken: set[str] = set()
    for line in lines:
        uid = line.get("uuid")
        if not isinstance(uid, str) or not uid:
            continue
        if line.get("remoteSourced") is True:
            kept.append(line)
            taken.add(uid)
        elif (line.get("subtype") == STOP_HOOK_SUMMARY
              and line.get("parentUuid") in taken):
            kept.append(line)
            taken.add(uid)
    return kept


def as_stored(line: dict, sid: str) -> dict:
    """`line` as the store keeps it: `sessionId` set to the store id, `cwd` removed."""
    out = dict(line)
    if "sessionId" in out:
        out["sessionId"] = sid
    out.pop("cwd", None)
    return out


def dumps(line: dict) -> str:
    """One stored line's text, compact as Claude Code writes its own."""
    return json.dumps(line, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class Merged:
    """A merge's result: its `lines`, how many of them are new (`new_lines`), and the
    gap's note when one was recorded (`gap`)."""

    lines: list[dict]
    new_lines: int
    gap: str | None


def _is_boundary(line: dict) -> bool:
    return line.get("type") == "system" and line.get("subtype") == COMPACT_BOUNDARY


def _dedupe(lines: Iterable[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for line in lines:
        uid = line.get("uuid")
        if uid in seen:
            continue
        seen.add(uid)
        out.append(line)
    return out


def merge(stored: Sequence[dict], pulled: Sequence[dict], *, is_whole: bool = True) -> Merged:
    """Merge the pull's stored-form lines `pulled` into `stored`."""
    stored = list(stored)
    held = {line.get("uuid") for line in stored}
    gap = None
    first = pulled[0] if pulled else None
    lead: list[dict]
    if first is not None and _is_boundary(first):
        parent = first.get("logicalParentUuid")
        if parent is not None and parent in held:
            cut = next(i for i, line in enumerate(stored) if line.get("uuid") == parent)
            lead = stored[:cut + 1]
        elif stored:
            lead = stored
            gap = GAP_COMPACTED
        else:
            lead = []
            gap = GAP_FIRST
    else:
        lead = []
    if is_whole:
        result = _dedupe([*lead, *pulled])
    else:
        result = _dedupe([*stored, *(line for line in pulled if line.get("uuid") not in held)])
    new_lines = sum(1 for line in result if line.get("uuid") not in held)
    return Merged(result, new_lines, gap)


def read_stored(path: str | os.PathLike) -> list[dict]:
    """The stored copy's lines, or none when there is no copy."""
    try:
        with open(path, "rb") as fh:
            return parse_lines(fh)
    except FileNotFoundError:
        return []


def write(path: str | os.PathLike, stored: Sequence[dict], result: Sequence[dict]) -> str:
    """Write `result` over the stored copy `stored` at `path`: append when it begins with
    every stored line and the file ends with a whole line, else replace the file whole. Returns `append`, `rewrite` or
    `same`. Raises `OSError` when the write fails; the stored file is then as it was."""
    path = Path(path)
    stored_text = [dumps(line) for line in stored]
    result_text = [dumps(line) for line in result]
    if result_text == stored_text and path.exists():
        return "same"
    if result_text[:len(stored_text)] == stored_text and _ends_whole(path):
        for line in result[len(stored_text):]:
            files.append_record(path, line, max_bytes=None)
        return "append"
    files.atomic_write(path, "".join(text + "\n" for text in result_text), mode=0o600)
    return "rewrite"


def _ends_whole(path: Path) -> bool:
    """True when the file at `path` is there and empty or ends with a whole line, so an
    append starts a line of its own."""
    try:
        with open(path, "rb") as fh:
            if fh.seek(0, os.SEEK_END) == 0:
                return True
            fh.seek(-1, os.SEEK_END)
            return fh.read(1) == b"\n"
    except OSError:
        return False


def newest_time(lines: Sequence[dict]) -> str | None:
    """The newest `timestamp` among `lines`, as written, or None."""
    stamps = [line["timestamp"] for line in lines if isinstance(line.get("timestamp"), str)]
    return max(stamps) if stamps else None


__all__ = ["COMPACT_BOUNDARY", "GAP_COMPACTED", "GAP_FIRST", "Merged", "STOP_HOOK_SUMMARY",
           "as_stored", "cloud_lines", "dumps", "merge", "newest_time", "parse_lines",
           "read_stored", "write"]
