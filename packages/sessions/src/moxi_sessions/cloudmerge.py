"""Which lines of a pull's copy the store keeps, and how a pull merges into a stored copy.

**The rule.** The stored copy holds every line any pull brought of the session, each once,
and no merge drops a stored line or puts a shorter version in its place.

**The cloud's lines** (`cloud_lines`). A pull's copy holds the cloud session's lines, then
lines its own local session wrote: a resumed line, a continued line, the pull's command
and its output, and bookkeeping. The store keeps only the cloud's: the lines with a `uuid`
and `remoteSourced` true, in file order, plus a `stop_hook_summary` line whose
`parentUuid` names a line already taken as the cloud's. Every other line is dropped, never
marked and kept, and so is a line that doesn't parse (a killed pull's cut last line). Each
kept line's `sessionId` becomes the store id, and its `cwd` and `entrypoint` are removed
(`as_stored`): the `cwd` names the pull folder, and the `entrypoint` a pull's own run,
which writes `sdk-cli` and would read as a program's session. Every other field is as
Claude Code wrote it.

**The folder** (`placed`). Every stored line carries `cwd`, the folder the session's
repository is checked out in on this machine (`moxi_sessions.cloudcheckout`), as its last
key, and no `entrypoint`; a copy with no such folder has no `cwd`. Neither key ever
decides a merge: `bare` takes both off the stored lines before `merge` compares them.

When a call is running at the pull, Claude Code ends the copy with two lines it makes up: a
result saying the call's result isn't in the copy, and a reply from no model. Both carry
`remoteSourced`, and new uuids at every pull. They also carry a `version`, which the
cloud's lines don't, and a time at or after the pull began, so a line with both is dropped.

**The merge** (`merge`). With S the stored lines and P the pull's: when P holds every line
of S the result is P, else S and then P's lines that S doesn't hold, in P's order. A line
both hold is taken in P's version, unless that one is shorter (`_is_shorter`). It isn't
told from P's first line whether the session was compacted: a compacted session's copy
begins with the few messages compaction kept, and its `compact_boundary` comes after them.

**A gap.** P's first line names the line before it (`parentUuid`, or a boundary's
`logicalParentUuid`). When it names one and S holds neither that line nor P's first line,
turns are missing between S's last line and P's first.

**Writing** (`write`). The result is compared with the stored lines as they are on disk:
when it is the same nothing is written; when it begins with every stored line the new
lines are appended, unless the file ends in a cut line; any other result is written whole
with the core's `atomic_write`, and a failed replace leaves the stored file as it was.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from .cloud import stamp_seconds

STOP_HOOK_SUMMARY = "stop_hook_summary"
COMPACT_BOUNDARY = "compact_boundary"
#: The parts of a line that hold what was said or done.
_TEXT_PARTS = ("message", "attachment", "content", "toolUseResult")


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


def _is_made_up(line: dict, since: float) -> bool:
    """Whether the copy made `line` up while the pull ran (module docstring)."""
    stamp = line.get("timestamp")
    at = stamp_seconds(stamp) if isinstance(stamp, str) else None
    return bool(line.get("version")) and at is not None and at >= since


def cloud_lines(lines: Sequence[dict], since: float) -> list[dict]:
    """The lines of a pull's copy that the cloud session wrote, in file order. `since` is
    when the pull began, in epoch seconds on this machine's clock."""
    kept: list[dict] = []
    taken: set[str] = set()
    for line in lines:
        uid = line.get("uuid")
        if not isinstance(uid, str) or not uid:
            continue
        if line.get("remoteSourced") is True:
            if _is_made_up(line, since):
                continue
            kept.append(line)
            taken.add(uid)
        elif (line.get("subtype") == STOP_HOOK_SUMMARY
              and line.get("parentUuid") in taken):
            kept.append(line)
            taken.add(uid)
    return kept


#: The keys of a pulled line that are the pull's own, never the cloud session's.
PULL_KEYS = ("cwd", "entrypoint")


def as_stored(line: dict, sid: str) -> dict:
    """`line` as the store compares it: `sessionId` set to the store id, `cwd` and
    `entrypoint` removed."""
    out = bare(line)
    if "sessionId" in out:
        out["sessionId"] = sid
    return out


def bare(line: dict) -> dict:
    """`line` without `cwd` and `entrypoint`, as a merge compares it."""
    out = dict(line)
    for name in PULL_KEYS:
        out.pop(name, None)
    return out


def placed(lines: Iterable[dict], work_dir: str | None) -> list[dict]:
    """`lines` as the store writes them: no `entrypoint`, and `cwd` the copy's `work_dir`
    as the last key, or no `cwd` when it has none."""
    out = []
    for line in lines:
        line = bare(line)
        if work_dir:
            line["cwd"] = work_dir
        out.append(line)
    return out


def dumps(line: dict) -> str:
    """One stored line's text, compact as Claude Code writes its own."""
    return json.dumps(line, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class Gap:
    """Turns no pull brought: the times of the stored line before them (`since`, None when
    nothing was stored) and of the line after them (`until`), as written."""

    since: str | None
    until: str | None


@dataclass(frozen=True)
class Merged:
    """A merge's result: its `lines`, how many of them are new (`new_lines`), and the
    `gap` it found, or None."""

    lines: list[dict]
    new_lines: int
    gap: Gap | None


def _is_shorter(new: dict, old: dict) -> bool:
    """Whether `new` holds less than `old`, the stored version of the same line: less in
    all, or less in any part that holds what was said."""
    if len(dumps(new)) < len(dumps(old)):
        return True
    return any(len(json.dumps(new.get(part), ensure_ascii=False))
               < len(json.dumps(old[part], ensure_ascii=False))
               for part in _TEXT_PARTS if part in old)


def _named_before(line: dict) -> str | None:
    """The uuid of the line `line` says came before it, or None."""
    if line.get("type") == "system" and line.get("subtype") == COMPACT_BOUNDARY:
        return line.get("logicalParentUuid") or line.get("parentUuid")
    return line.get("parentUuid")


def _time_of(lines: Iterable[dict]) -> str | None:
    return next((line["timestamp"] for line in lines
                 if isinstance(line.get("timestamp"), str)), None)


def merge(stored: Sequence[dict], pulled: Sequence[dict]) -> Merged:
    """Merge the pull's stored-form lines `pulled` into `stored` (module docstring)."""
    held: dict[str, dict] = {}
    for line in stored:
        held.setdefault(line.get("uuid"), line)
    brought: dict[str, dict] = {}
    for line in pulled:
        uid = line.get("uuid")
        if uid not in brought:
            old = held.get(uid)
            brought[uid] = old if old is not None and _is_shorter(line, old) else line
    gap = None
    if pulled:
        named = _named_before(pulled[0])
        if named and named not in held and pulled[0].get("uuid") not in held:
            gap = Gap(_time_of(reversed(stored)), _time_of(pulled))
    if held.keys() <= brought.keys():
        result = list(brought.values())
    else:
        result = [brought.get(uid, line) for uid, line in held.items()]
        result += [line for uid, line in brought.items() if uid not in held]
    return Merged(result, sum(1 for uid in brought if uid not in held), gap)


def read_stored(path: str | os.PathLike) -> list[dict]:
    """The stored copy's lines, or none when there is no copy."""
    try:
        with open(path, "rb") as fh:
            return parse_lines(fh)
    except FileNotFoundError:
        return []


def write(path: str | os.PathLike, stored: Sequence[dict], result: Sequence[dict]) -> str:
    """Write `result` over the stored copy `stored` at `path`, the lines as they are on
    disk: nothing when they are the same, an append when it begins with every stored line
    and the file ends with a whole line, else the file whole. Returns `append`, `rewrite`
    or `same`. Raises `OSError` when the write fails; the stored file is then as it
    was."""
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


__all__ = ["COMPACT_BOUNDARY", "Gap", "Merged", "PULL_KEYS", "STOP_HOOK_SUMMARY",
           "as_stored", "bare", "cloud_lines", "dumps", "merge", "newest_time", "parse_lines",
           "placed", "read_stored", "write"]
