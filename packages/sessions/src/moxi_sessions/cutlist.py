"""The cut list: which transcript files a reader may read as they stood at a moment, and up
to which byte of each.

A cut list is a JSON-lines file. Its first line is the head, `{"cut_list": 1, "at": <epoch
seconds>, "harnesses": [...], "left_out": [...]}`: the moment it was cut for, the harnesses
it lists, and the harnesses sessions reads that it leaves out. Every later line is one
entry (`CutEntry`), one transcript file:

* `harness`, `session`, `role` (`main`, `subagent` or `tool_result`), `agent` (a
  subagent's id) and `workflow` (a Claude Code workflow agent's `wf_<id>` folder);
* `root`, the root the file was listed under, its kind (`held_in`) and the file's path
  under it (`rel_path`, `/` between parts); `path`, the file itself; `archive`, the same
  file in an archive folder when one holds it, to read when the live file is gone;
* `byte`, the byte the file is read to, and `tail_sha256`, the SHA-256 of the up to
  `TAIL_BYTES` bytes before it.

It holds paths, sizes and hashes, never a record's text.

**Making one (`make_cut_list`).** Every file `corpus` lists for Claude Code, Codex and Pi
(`CUT_HARNESSES`, the harnesses whose sessions are append-only line files with a time on
each record), across each harness's live roots, account roots, Cowork roots and archive
folders, plus each Claude Code session's `tool-results` files:

* A file last modified at least `MTIME_SLACK_S` before its moment is read whole: its
  byte is its size.
* Any other file is scanned from its start up to its first record dated at or after the
  moment, of whatever kind: its byte is the end of the last record dated before the
  moment ahead of that record. So nothing dated at or after the moment is inside the
  byte, and a record dated before the moment that sits after a later-dated one is left
  out (on Claude Code a bookkeeping line often carries a later time than the
  conversation lines written after it). A record with no time is kept only when a record
  dated before the moment follows it. A last line with no newline is not a whole record
  and is never kept.
* A `tool-results` file holds no dated record: it is listed whole when it was last
  modified at least `MTIME_SLACK_S` before the moment, and left out otherwise.
* A session's moment is the cut's, or the earlier moment `session_cuts` gives it (a
  session cut at a marker). A session whose main file holds no record before its moment,
  and a session `exclude_sessions` names, gets no entry for any of its files.
* OpenCode, Muse Code, Grok Build and Antigravity are left out and named in the head.

**The end check (`check_entry`).** An entry checks out while its live file, or else its
archive copy, is at least `byte` long and the `TAIL_BYTES` before `byte` hash to
`tail_sha256`. Otherwise it reads as `changed` (a file is there and differs) or `gone`
(neither is there). A change further than `TAIL_BYTES` before `byte` is not seen.

**The marker sweep (`find_markers`).** Reads every file a cut list for the moment would
hold, each up to its byte, for marker lines: a marker matches when its words, case folded,
stand in that order with nothing between them in one text of a record (any string a
decoded line holds) or in a `tool-results` file. For each session it gives its earliest
hit: the hit record's time; for a record with no time the time of the next dated record
in its file, or with none after it just after the last dated record before it, or with
none in the file the file's last-modified time; for a `tool-results` file the file's
last-modified time. Cut at that time, a session keeps no hit's line.

**A copy of a cut session (`copy_cut_session`).** A session's entries, each up to its byte
and checked against its hash, written under a new session id into the live home the harness
has in a given environment, where it looks for the sessions of a working folder, so the
harness started with that environment can resume the copy: its main file last, through a
staging folder, whole or not at all, never over a file that is there. `cut_list_holds` says
whether a list holds a session of a harness to copy.

Nothing else here writes anywhere but the cut list's own path; every transcript, account
and archive file is opened read only.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import secrets
import time
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from moxi.files import atomic_write

from . import claude, pi
from .claude import parse_line, parse_timestamp
from .shape import CLAUDE, CODEX, HARNESSES, PI
from .source import ARCHIVE, COWORK, LIVE, Source

#: The cut list's format version, written in its head.
VERSION = 1
#: The harnesses a cut list holds; every other harness sessions reads is left out.
CUT_HARNESSES = (CLAUDE, CODEX, PI)
#: How many bytes before an entry's byte its hash covers.
TAIL_BYTES = 4096
#: How long before its moment a file must have been last modified to be read whole, or
#: listed whole for saved tool output: the coarsest time a common filesystem keeps (FAT
#: keeps 2 s), so a write after the moment never reads as one before it.
MTIME_SLACK_S = 2

#: An entry's role.
MAIN = "main"
SUBAGENT = "subagent"
TOOL_RESULT = "tool_result"
ROLES = (MAIN, SUBAGENT, TOOL_RESULT)

#: How an entry that doesn't check out reads.
CHANGED = "changed"
GONE = "gone"

#: The folder beside a Claude Code session's file that holds its saved tool output.
TOOL_RESULTS_DIR = "tool-results"

_ENTRY_KEYS = ("harness", "session", "role", "agent", "workflow", "root", "held_in",
               "rel_path", "path", "archive", "byte", "tail_sha256")


class BadCutList(ValueError):
    """A cut list that cannot be read as one, with the reason."""


@dataclass(frozen=True, kw_only=True)
class CutEntry:
    """One transcript file of a cut list, read up to `byte`."""

    harness: str
    session: str
    role: str
    agent: str | None = None
    workflow: str | None = None
    root: str
    held_in: str
    rel_path: str
    path: str
    archive: str | None = None
    byte: int
    tail_sha256: str

    def as_dict(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in _ENTRY_KEYS}

    @classmethod
    def from_dict(cls, obj: Any) -> CutEntry:
        """The entry a decoded line holds. Raises `BadCutList` for anything else."""
        if not isinstance(obj, dict) or set(obj) != set(_ENTRY_KEYS):
            raise BadCutList("an entry does not hold exactly the keys of one")
        texts = ("harness", "session", "role", "root", "held_in", "rel_path", "path",
                 "tail_sha256")
        if not all(isinstance(obj[key], str) and obj[key] for key in texts):
            raise BadCutList("an entry holds a value that is not text where text belongs")
        if not all(obj[key] is None or isinstance(obj[key], str)
                   for key in ("agent", "workflow", "archive")):
            raise BadCutList("an entry holds an agent, workflow or archive that is not text")
        byte = obj["byte"]
        if not isinstance(byte, int) or isinstance(byte, bool) or byte < 0:
            raise BadCutList("an entry's byte is not a count of bytes")
        if obj["harness"] not in CUT_HARNESSES or obj["role"] not in ROLES:
            raise BadCutList(f"an entry names a harness or role a cut list does not hold "
                             f"({obj['harness']}, {obj['role']})")
        return cls(**obj)


@dataclass(frozen=True)
class CutList:
    """A cut list as read: the moment it was cut for, the harnesses it holds and leaves
    out, and its entries in file order."""

    at: float
    harnesses: tuple[str, ...]
    left_out: tuple[str, ...]
    entries: tuple[CutEntry, ...]


@dataclass(frozen=True)
class EntryCheck:
    """Whether an entry checks out: `ok` with the `path` it reads from (the live file or
    its archive copy), or `reason`, `changed` or `gone`."""

    ok: bool
    path: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class CutListMade:
    """What `make_cut_list` wrote.

    * `path`, `at`: the cut list and its moment.
    * `entries`: its entries (files); `whole` of them read whole, `cut` cut short of the
      file's size when listed.
    * `sessions`: the sessions it holds; `sessions_cut` of them at an earlier moment of
      their own.
    * `excluded`: the sessions left out because `exclude_sessions` named them; `later`:
      those left out because they hold no record before their moment.
    * `left_out`: the harnesses sessions reads that a cut list does not hold.
    * `problems`: `(path, reason)` for each root, folder or file that could not be
      listed or read; what it held is not in the list.
    """

    path: str
    at: float
    entries: int
    whole: int
    cut: int
    sessions: int
    sessions_cut: int
    excluded: int
    later: int
    left_out: tuple[str, ...]
    problems: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class MarkerHit:
    """A session's earliest marker hit.

    `time` is the moment to cut the session at (epoch seconds); `marker` the index of the
    marker line in the list handed in; `path`, `role` and `agent` the file it was found
    in. `kind` is the kind of the record holding it (`message`, `tool_call` or
    `tool_result`), None for a `tool-results` file or a line that maps to none of those;
    `writer` is who the harness says wrote that record (`moxi_sessions.writer`), so a
    hit in a message the person at the keyboard typed reads `person`."""

    harness: str
    session: str
    time: float
    marker: int
    path: str
    role: str
    agent: str | None = None
    kind: str | None = None
    writer: str | None = None


@dataclass(frozen=True)
class MarkerHits:
    """What `find_markers` found: each session's earliest hit by session id, how many
    files it read, the harnesses it left out and what it could not read."""

    at: float
    hits: Mapping[str, MarkerHit] = field(default_factory=dict)
    files: int = 0
    left_out: tuple[str, ...] = ()
    problems: tuple[tuple[str, str], ...] = ()


# --- times --------------------------------------------------------------------------------

def moment_of(at: Any) -> float:
    """A moment as epoch seconds: an aware `datetime`, or a number of epoch seconds.
    Raises ValueError for a naive datetime or anything else."""
    if isinstance(at, datetime):
        if at.tzinfo is None:
            raise ValueError("a moment needs its zone: a datetime with no tzinfo")
        return at.timestamp()
    if isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at):
        return float(at)
    raise ValueError(f"{at!r} is not a moment")


def _line_time(raw: bytes) -> float | None:
    """A whole line's own time: its top-level `timestamp`, else a Cowork audit line's
    `_audit_timestamp`; None for a line with neither, or one that won't decode."""
    entry = parse_line(raw)
    if entry is None:
        return None
    stamp = parse_timestamp(entry.get("timestamp"))
    if stamp is None:
        stamp = parse_timestamp(entry.get("_audit_timestamp"))
    return stamp


def _lines(fh, end: int) -> Iterator[tuple[int, bytes]]:
    """Each whole line up to `end`, with its start: a last line with no newline is not
    whole and is not given."""
    offset = 0
    while offset < end:
        raw = fh.readline(end - offset)
        if not raw or not raw.endswith(b"\n"):
            return
        yield offset, raw
        offset += len(raw)


def cut_byte(path: str | os.PathLike, moment: float, *, size: int | None = None) -> int:
    """The end of the last record dated before `moment` that comes before the first record
    dated at or after it, reading at most `size` bytes; 0 when there is none."""
    byte = 0
    with open(path, "rb") as fh:
        end = os.fstat(fh.fileno()).st_size if size is None else size
        for start, raw in _lines(fh, end):
            stamp = _line_time(raw)
            if stamp is None:
                continue
            if stamp >= moment:
                break
            byte = start + len(raw)
    return byte


def _settled(mtime_ns: int, moment: float) -> bool:
    """Whether a file last modified at `mtime_ns` was last written before `moment`: at
    least `MTIME_SLACK_S` before it."""
    return mtime_ns <= (moment - MTIME_SLACK_S) * 1_000_000_000


def tail_sha256(path: str | os.PathLike, byte: int) -> str:
    """The SHA-256 of the up to `TAIL_BYTES` bytes before `byte` in the file at `path`.
    Raises OSError when the file can't be read, and ValueError when it is shorter than
    `byte`."""
    start = max(0, byte - TAIL_BYTES)
    with open(path, "rb") as fh:
        fh.seek(start)
        data = fh.read(byte - start)
    if len(data) != byte - start:
        raise ValueError(f"{path} is shorter than {byte} bytes")
    return hashlib.sha256(data).hexdigest()


# --- the plan -----------------------------------------------------------------------------

@dataclass
class _Planned:
    entry: CutEntry
    mtime_ns: int
    whole: bool


@dataclass
class _Plan:
    at: float
    harnesses: tuple[str, ...]
    planned: list[_Planned] = field(default_factory=list)
    sessions: int = 0
    sessions_cut: int = 0
    excluded: int = 0
    later: int = 0
    problems: list[tuple[str, str]] = field(default_factory=list)


def _key(session: str) -> str:
    return session.lower()


def _harnesses(harnesses: Iterable[str] | None) -> tuple[str, ...]:
    if harnesses is None:
        return CUT_HARNESSES
    named = tuple(dict.fromkeys(harnesses))
    for harness in named:
        if harness not in CUT_HARNESSES:
            raise ValueError(f"{harness!r} is not a harness a cut list holds "
                             f"(it holds {', '.join(CUT_HARNESSES)})")
    return named


def _left_out(harnesses: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(h for h in HARNESSES if h not in harnesses)


def _archive_copy(archive_roots: Sequence[str], rel_path: str) -> str | None:
    for archive_root in archive_roots:
        candidate = Path(archive_root, *rel_path.split("/"))
        if candidate.is_file():
            return str(candidate)
    return None


def _entry(listed, *, role: str, root: str, held_in: str, moment: float,
           archive_roots: Sequence[str], plan: _Plan) -> _Planned | None:
    """The planned entry for one listed file, or None when it holds no record before
    `moment` or can't be read (noted)."""
    src: Source = listed.source
    whole = _settled(listed.mtime_ns, moment)
    try:
        byte = listed.size if whole else cut_byte(src.path, moment, size=listed.size)
        if byte <= 0:
            return None
        tail = tail_sha256(src.path, byte)
    except (OSError, ValueError) as exc:
        plan.problems.append((src.path, getattr(exc, "strerror", None) or str(exc)))
        return None
    archive = (_archive_copy(archive_roots, listed.rel_path)
               if held_in == LIVE else None)
    entry = CutEntry(harness=src.harness, session=src.session_id, role=role,
                     agent=src.agent_id, workflow=listed.workflow_id, root=root,
                     held_in=held_in, rel_path=listed.rel_path, path=src.path,
                     archive=archive, byte=byte, tail_sha256=tail)
    return _Planned(entry, listed.mtime_ns, whole=byte == listed.size)


def _tool_results(main: _Planned, *, moment: float, archive_roots: Sequence[str],
                  plan: _Plan) -> list[_Planned]:
    """A Claude Code session's `tool-results` files last modified at least
    `MTIME_SLACK_S` before `moment`, each whole, in path order."""
    entry = main.entry
    main_path = Path(entry.path)
    if main_path.name != f"{entry.session}.jsonl":
        return []
    results_dir = main_path.parent / entry.session / TOOL_RESULTS_DIR
    rel_base = entry.rel_path.rsplit("/", 1)[0] if "/" in entry.rel_path else ""
    out: list[_Planned] = []
    found: list[Path] = []
    try:
        for top, dirs, files in os.walk(results_dir):
            dirs.sort()
            found.extend(Path(top, name) for name in sorted(files))
    except OSError as exc:
        plan.problems.append((str(results_dir), exc.strerror or str(exc)))
        return []
    for path in found:
        try:
            st = os.stat(path)
        except OSError as exc:
            plan.problems.append((str(path), exc.strerror or str(exc)))
            continue
        if st.st_size <= 0 or not _settled(st.st_mtime_ns, moment):
            continue
        rel = path.relative_to(main_path.parent).as_posix()
        rel_path = f"{rel_base}/{rel}" if rel_base else rel
        try:
            tail = tail_sha256(path, st.st_size)
        except (OSError, ValueError) as exc:
            plan.problems.append((str(path), getattr(exc, "strerror", None) or str(exc)))
            continue
        out.append(_Planned(CutEntry(
            harness=CLAUDE, session=entry.session, role=TOOL_RESULT, root=entry.root,
            held_in=entry.held_in, rel_path=rel_path, path=str(path),
            archive=(_archive_copy(archive_roots, rel_path)
                     if entry.held_in == LIVE else None),
            byte=st.st_size, tail_sha256=tail), st.st_mtime_ns, whole=True))
    return out


def _plan(at: float, *, harnesses: tuple[str, ...], exclude: frozenset[str],
          session_cuts: Mapping[str, float]) -> _Plan:
    from .find import corpus

    plan = _Plan(at, harnesses)
    for harness in harnesses:
        listings = corpus(harness, heads=False)
        archive_roots = [listing.root for listing in listings
                         if listing.held_in == ARCHIVE and listing.ok]
        for listing in listings:
            if not listing.ok:
                if not listing.absent:
                    plan.problems.append((listing.root, listing.reason or "not listed"))
                continue
            plan.problems.extend(
                (str(Path(listing.root, *rel.split("/"))), why)
                for rel, why in listing.unreadable)
            groups: dict[str, list] = {}
            for listed in listing.entries:
                if listed.compressed:
                    plan.problems.append((listed.source.path, "a compressed rollout, "
                                          "which sessions does not read"))
                    continue
                groups.setdefault(_key(listed.source.session_id), []).append(listed)
            for key, members in groups.items():
                _plan_session(plan, key, members, listing=listing, exclude=exclude,
                              session_cuts=session_cuts, archive_roots=archive_roots)
    return plan


def _plan_session(plan: _Plan, key: str, members: list, *, listing, exclude: frozenset[str],
                  session_cuts: Mapping[str, float], archive_roots: Sequence[str]) -> None:
    if key in exclude:
        plan.excluded += 1
        return
    moment = min(plan.at, session_cuts.get(key, plan.at))
    mains = [m for m in members if m.kind in ("main", "rollout")]
    if not mains:
        return
    common = dict(root=listing.root, held_in=listing.held_in, moment=moment,
                  archive_roots=archive_roots, plan=plan)
    main = _entry(mains[0], role=MAIN, **common)
    if main is None:
        plan.later += 1
        return
    kept = [main]
    for listed in members:
        if listed is mains[0]:
            continue
        role = MAIN if listed.kind in ("main", "rollout") else SUBAGENT
        item = _entry(listed, role=role, **common)
        if item is not None:
            kept.append(item)
    if listing.harness == CLAUDE and listing.held_in != COWORK:
        kept.extend(_tool_results(main, moment=moment, archive_roots=archive_roots,
                                  plan=plan))
    plan.planned.extend(kept)
    plan.sessions += 1
    if moment < plan.at:
        plan.sessions_cut += 1


def _cuts(session_cuts: Mapping[str, Any] | None) -> dict[str, float]:
    return {_key(str(session)): moment_of(moment)
            for session, moment in (session_cuts or {}).items()}


# --- making and reading -------------------------------------------------------------------

def make_cut_list(at: Any, dest: str | os.PathLike, *,
                  exclude_sessions: Iterable[str] = (),
                  session_cuts: Mapping[str, Any] | None = None,
                  harnesses: Iterable[str] | None = None) -> CutListMade:
    """Write the cut list for the moment `at` (an aware datetime or epoch seconds) to
    `dest`, in one step; see the module's docstring for what it holds.

    A file is cut before its first record dated at or after its moment, whatever that
    record's kind, so no record dated at or after the moment is listed. Its cost: a
    record dated before the moment that sits after a later-dated one is left out too.

    `exclude_sessions` names sessions left out whole; `session_cuts` maps a session id
    to an earlier moment of its own, at which its files are cut instead (a later one
    changes nothing). `harnesses` narrows `CUT_HARNESSES`; naming any other harness
    raises ValueError. Raises `moxi.config.ConfigError` when sessions' config can't be
    read. Writes nothing but `dest` (and its folder, when missing)."""
    moment = moment_of(at)
    named = _harnesses(harnesses)
    plan = _plan(moment, harnesses=named,
                 exclude=frozenset(_key(s) for s in exclude_sessions),
                 session_cuts=_cuts(session_cuts))
    head = {"cut_list": VERSION, "at": moment, "harnesses": list(named),
            "left_out": list(_left_out(named))}
    lines = [json.dumps(head)]
    lines.extend(json.dumps(item.entry.as_dict()) for item in plan.planned)
    atomic_write(dest, "\n".join(lines) + "\n", mode=0o644)
    whole = sum(1 for item in plan.planned if item.whole)
    return CutListMade(path=str(dest), at=moment, entries=len(plan.planned), whole=whole,
                       cut=len(plan.planned) - whole, sessions=plan.sessions,
                       sessions_cut=plan.sessions_cut, excluded=plan.excluded,
                       later=plan.later, left_out=_left_out(named),
                       problems=tuple(plan.problems))


def load(path: str | os.PathLike) -> CutList:
    """The cut list at `path`. Raises OSError when it can't be read and `BadCutList` when
    it isn't one."""
    with open(path, "rb") as fh:
        lines = [raw for raw in fh.read().split(b"\n") if raw.strip()]
    if not lines:
        raise BadCutList(f"{path} is empty")
    head = parse_line(lines[0])
    if head is None or head.get("cut_list") != VERSION:
        raise BadCutList(f"{path} does not open with a version {VERSION} cut list's head")
    try:
        at = moment_of(head.get("at"))
    except ValueError:
        raise BadCutList(f"{path}'s head names no moment") from None
    names = [head.get("harnesses"), head.get("left_out")]
    if not all(isinstance(n, list) and all(isinstance(h, str) for h in n) for n in names):
        raise BadCutList(f"{path}'s head does not list its harnesses")
    entries = []
    for number, raw in enumerate(lines[1:], start=2):
        try:
            entries.append(CutEntry.from_dict(parse_line(raw)))
        except BadCutList as exc:
            raise BadCutList(f"{path} line {number}: {exc}") from None
    return CutList(at=at, harnesses=tuple(names[0]), left_out=tuple(names[1]),
                   entries=tuple(entries))


def check_entry(entry: CutEntry) -> EntryCheck:
    """Whether `entry` checks out: its live file, else its archive copy, holds at least
    `byte` bytes and the bytes before `byte` hash to its `tail_sha256`."""
    seen = False
    for path in (entry.path, entry.archive):
        if path is None:
            continue
        try:
            said = tail_sha256(path, entry.byte)
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            seen = True
            continue
        seen = True
        if said == entry.tail_sha256:
            return EntryCheck(ok=True, path=path)
    return EntryCheck(ok=False, reason=CHANGED if seen else GONE)


@dataclass(frozen=True)
class CutListCheck:
    """How the entries of a cut list check out now, as a read through the list checks
    them (`moxi_sessions.source.check_cut`).

    * `entries`: how many it holds; `changed`, `gone` and `offline`: how many of them no
      longer check out because a file is there and differs (or can't be read), because
      no file is there, or because their archive folder doesn't answer.
    * `sessions`: how many sessions it holds; `short_sessions`: each session with an
      entry changed or gone, in the list's order.
    """

    entries: int
    changed: int
    gone: int
    offline: int
    sessions: int
    short_sessions: tuple[str, ...] = ()


def check_cut_list(path: str | os.PathLike) -> CutListCheck:
    """How the entries of the cut list at `path` check out now. Reads, and writes
    nothing. Raises OSError when the list can't be read, `BadCutList` when it isn't one,
    and `moxi.config.ConfigError` when sessions' config can't be read."""
    from .source import OFFLINE, check_cut

    listed = load(path)
    said = check_cut(listed.entries)
    counts = {CHANGED: 0, GONE: 0, OFFLINE: 0}
    sessions: dict[str, None] = {}
    short: dict[str, None] = {}
    for entry in listed.entries:
        sessions[entry.session] = None
        kind = said[entry].kind
        if kind in counts:
            counts[kind] += 1
        if kind in (CHANGED, GONE):
            short[entry.session] = None
    return CutListCheck(entries=len(listed.entries), changed=counts[CHANGED],
                        gone=counts[GONE], offline=counts[OFFLINE], sessions=len(sessions),
                        short_sessions=tuple(short))


# --- copying a cut session ----------------------------------------------------------------

#: How long a Claude Code project folder's name may be before Claude Code shortens it.
CLAUDE_PROJECT_NAME_CHARS = 200
#: The folder a copy is staged in, under the harness's root, before it is put in place.
COPY_STAGE = ".moxi-copy-{id}"

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                   r"[0-9a-fA-F]{12}")
_CODEX_NAME = re.compile(r"^rollout-(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})T[\d-]+-"
                         r"(?P<thread>" + _UUID.pattern + r")(?P<rest>(?:_[^/]*)?\.jsonl)$")


class CopyRefused(ValueError):
    """A cut session that can't be copied as asked, with the reason; nothing was
    written."""


def claude_project_name(work_dir: str) -> str:
    """The folder Claude Code keeps the sessions of `work_dir` in, under its projects
    root: every UTF-16 unit that is not an ASCII letter or digit made `-`, and past
    `CLAUDE_PROJECT_NAME_CHARS` characters cut there with `-` and a hash of the folder
    after it, as Claude Code names it."""
    name = "".join(ch if ch.isascii() and ch.isalnum() else "-" * (2 if ord(ch) > 0xFFFF
                                                                     else 1)
                   for ch in work_dir)
    if len(name) <= CLAUDE_PROJECT_NAME_CHARS:
        return name
    units = work_dir.encode("utf-16-le")
    value = 0
    for index in range(0, len(units), 2):
        value = ((value << 5) - value + int.from_bytes(units[index:index + 2], "little"))
        value = (value + 2**31) % 2**32 - 2**31
    return f"{name[:CLAUDE_PROJECT_NAME_CHARS]}-{_base36(abs(value))}"


def _base36(number: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while True:
        number, rest = divmod(number, 36)
        out = digits[rest] + out
        if number == 0:
            return out


def _new_id(like: str) -> str:
    """A fresh session id of the shape of `like`: a time-ordered UUID (version 7) for a
    version 7 id, a random one (version 4) for any other."""
    if _UUID.fullmatch(like) and like[14] == "7":
        stamp = (time.time_ns() // 1_000_000).to_bytes(6, "big")
        raw = bytearray(stamp + secrets.token_bytes(10))
        raw[6] = 0x70 | (raw[6] & 0x0F)
        raw[8] = 0x80 | (raw[8] & 0x3F)
        return str(uuid.UUID(bytes=bytes(raw)))
    return str(uuid.uuid4())


def _read_cut(entry: CutEntry) -> bytes:
    """The bytes of `entry`'s file up to its byte, from its live file or else its archive
    copy, checked against the entry's hash as read. Raises `CopyRefused` naming the file
    when it changed since the cut or is gone."""
    said = check_entry(entry)
    if said.ok and said.path is not None:
        try:
            with open(said.path, "rb") as fh:
                data = fh.read(entry.byte)
        except OSError as exc:
            raise CopyRefused(f"{said.path} can't be read ({exc.strerror or exc})") from None
        tail = hashlib.sha256(data[-TAIL_BYTES:]).hexdigest()
        if len(data) == entry.byte and tail == entry.tail_sha256:
            return data
    if said.reason == GONE:
        where = entry.path if entry.archive is None else f"{entry.path} and {entry.archive}"
        raise CopyRefused(f"{where}: gone since it was listed")
    raise CopyRefused(f"{entry.path}: changed since it was listed")


def _cwd_of(data: bytes) -> str | None:
    """The first working folder a session file's records name (a Claude Code line's or Pi
    header's `cwd`, a Codex line's `payload.cwd`)."""
    for raw in data.splitlines():
        obj = parse_line(raw)
        if not isinstance(obj, dict):
            continue
        for holder in (obj, obj.get("payload")):
            if isinstance(holder, dict) and isinstance(holder.get("cwd"), str):
                return holder["cwd"]
    return None


def _moved(value: str, base: str, work_dir: str) -> str:
    """`value`, a working folder, moved from under `base` to under `work_dir`; as it was
    when it lies under neither."""
    if value == base:
        return work_dir
    for sep in ("/", "\\"):
        if base and value.startswith(base.rstrip(sep) + sep):
            return work_dir.rstrip("/\\") + value[len(base.rstrip(sep)):]
    return value


def _swap_ids(value: Any, ids: Mapping[str, str]) -> tuple[Any, bool]:
    """`value` with every string that is one of `ids`' keys (case folded) made its new
    id, and whether anything changed."""
    if isinstance(value, str):
        new = ids.get(value.lower())
        return (value, False) if new is None else (new, True)
    if isinstance(value, dict):
        changed = False
        out = {}
        for key, item in value.items():
            out[key], one = _swap_ids(item, ids)
            changed = changed or one
        return out, changed
    if isinstance(value, list):
        changed = False
        items = []
        for item in value:
            new_item, one = _swap_ids(item, ids)
            items.append(new_item)
            changed = changed or one
        return items, changed
    return value, False


def _rewritten(data: bytes, ids: Mapping[str, str], base: str | None,
               work_dir: str) -> bytes:
    """A session file's lines with each session or thread id `ids` names made its new id
    and each working folder (`cwd`, a Codex line's `payload.cwd`) under `base` moved under
    `work_dir`. A line that changes is written again as compact JSON; every other line,
    and one that doesn't decode, keeps its bytes."""
    out = []
    for raw in data.splitlines(keepends=True):
        body = raw.rstrip(b"\r\n")
        obj = parse_line(body) if body.lstrip()[:1] == b"{" else None
        if not isinstance(obj, dict):
            out.append(raw)
            continue
        new, changed = _swap_ids(obj, ids)
        if base is not None:
            for holder in (new, new.get("payload")):
                if isinstance(holder, dict) and isinstance(holder.get("cwd"), str):
                    moved = _moved(holder["cwd"], base, work_dir)
                    if moved != holder["cwd"]:
                        holder["cwd"] = moved
                        changed = True
        if not changed:
            out.append(raw)
            continue
        text = json.dumps(new, ensure_ascii=False, separators=(",", ":"))
        out.append(text.encode("utf-8") + raw[len(body):])
    return b"".join(out)


def _claude_dest(entry: CutEntry, new: str, project_dir: Path) -> Path:
    """Where a Claude Code entry's copy goes: the main file as `<new>.jsonl` in the
    project folder, a subagent's or saved tool output under `<new>/`, at the place it has
    under the session's own folder."""
    parts = entry.rel_path.split("/")
    old = entry.session.lower()
    if entry.role == MAIN and parts[-1].lower() == f"{old}.jsonl":
        return project_dir / f"{new}.jsonl"
    for index, part in enumerate(parts[:-1]):
        if part.lower() == old:
            return project_dir.joinpath(new, *parts[index + 1:])
    raise CopyRefused(f"{entry.path} lies in no folder of session {entry.session}, so its "
                      "copy can't be placed")


def _codex_dest(entry: CutEntry, ids: Mapping[str, str], root: Path) -> Path:
    """Where a Codex rollout's copy goes: under `<root>/YYYY/MM/DD` of its name's date,
    named for its thread's new id."""
    name = entry.rel_path.rsplit("/", 1)[-1]
    found = _CODEX_NAME.match(name)
    if found is None:
        raise CopyRefused(f"{entry.path} is not named as a Codex rollout, so its copy "
                          "can't be placed")
    thread = found.group("thread")
    renamed = name[:found.start("thread")] + ids[thread.lower()] + found.group("rest")
    return root / found.group("y") / found.group("m") / found.group("d") / renamed


def _pi_dest(entry: CutEntry, new: str, session_dir: Path) -> Path:
    name = entry.rel_path.rsplit("/", 1)[-1]
    found = pi.FILE_RE.match(name)
    if found is None:
        raise CopyRefused(f"{entry.path} is not named as a Pi session file, so its copy "
                          "can't be placed")
    return session_dir / f"{found.group('time')}_{new}.jsonl"


def _thread_of(entry: CutEntry) -> str | None:
    found = _CODEX_NAME.match(entry.rel_path.rsplit("/", 1)[-1])
    return found.group("thread") if found else None


def cut_list_holds(cut_list: str | os.PathLike, session: str, *, harness: str) -> bool:
    """Whether the cut list at `cut_list` holds an entry for `session` (its id in any case)
    of `harness`. Reads the list alone, not the files it names. Raises OSError when the list
    can't be read and `BadCutList` when it isn't one."""
    wanted = _key(session)
    return any(entry.harness == harness and _key(entry.session) == wanted
               for entry in load(cut_list).entries)


def copy_cut_session(cut_list: str | os.PathLike, session: str, *, work_dir: str,
                     env: Mapping[str, str] | None = None) -> str:
    """Copy the cut list's entries for `session`, each up to its byte, under a new session
    id into the live home the harness has in `env`, where it looks for the sessions of
    `work_dir`, and return the new id. `env` is the environment the harness that resumes
    the copy starts with, this process's with None.

    * Claude Code: `<projects root>/<project>/<new>.jsonl` (`claude_project_name`), its
      subagents and saved tool output under `<new>/` at the places they have under the
      session's folder.
    * Codex: `<sessions root>/YYYY/MM/DD/rollout-<time>-<new>.jsonl`, the date and time
      the source rollout's name gives. Only the session's own entries are copied: a thread
      Codex spawned is a session of its own in the list, copied by its own id.
    * Pi: `<time>_<new>.jsonl` in the folder Pi looks in for `work_dir`
      (`moxi_sessions.source.pi_session_dir`).

    The roots are the harness's own rule over `env`. The source is read where its entry
    says it lies, whatever home that is in. A new id has the shape of the old one
    (time-ordered for a version 7 UUID). In each record the old session id, and the thread
    id a copied rollout's name gives, become the new ones wherever a value is exactly one,
    and a working folder (`cwd`, a Codex line's `payload.cwd`) at or under the one the
    session's first record names moves to `work_dir`; a line that changes is written again
    as compact JSON, and every other line keeps its bytes. Saved tool output is copied as
    it is.

    Every entry is read from its live file or else its archive copy and checked against
    its hash before anything is written. The files are written in a staging folder under
    the harness's root (`COPY_STAGE`) and moved into place, the session's main file last;
    a copy that fails takes back what it placed, so the copy is there whole or not at all,
    and no file that is there is ever written over. On Windows a place past 260 characters
    is written as any other. The source files are only read.

    Raises `CopyRefused` (a ValueError) for a session the list holds no entry for, an
    entry changed or gone since the cut (naming the file), or a file whose copy can't be
    placed; `BadCutList` and OSError when the list can't be read; OSError when the copy
    can't be written."""
    from .source import codex_root, pi_session_dir

    if not isinstance(work_dir, str) or not work_dir:
        raise CopyRefused("a copy needs the working folder it is for")
    env = os.environ if env is None else env
    listed = load(cut_list)
    wanted = _key(str(session))
    entries = [e for e in listed.entries if _key(e.session) == wanted]
    if not entries:
        raise CopyRefused(f"the cut list {cut_list} holds no entry for session {session}")
    harnesses = {e.harness for e in entries}
    if len(harnesses) != 1:
        raise CopyRefused(f"the cut list {cut_list} holds session {session} for more than "
                          f"one harness ({', '.join(sorted(harnesses))})")
    harness = entries[0].harness
    datas = [_read_cut(entry) for entry in entries]
    new = _new_id(entries[0].session)
    ids = {wanted: new}
    if harness == CODEX:
        for entry in entries:
            thread = _thread_of(entry)
            if thread is not None and thread.lower() not in ids:
                ids[thread.lower()] = _new_id(thread)
    main_index = next((i for i, e in enumerate(entries)
                       if e.role == MAIN and (harness != CODEX
                                              or (_thread_of(e) or "").lower() == wanted)),
                      None)
    if main_index is None:
        raise CopyRefused(f"the cut list {cut_list} holds no main file of session {session}")
    base = _cwd_of(datas[main_index])
    if harness == CLAUDE:
        root = claude.projects_root(env)
        project_dir = root / claude_project_name(work_dir)
        dests = [_claude_dest(entry, new, project_dir) for entry in entries]
    elif harness == CODEX:
        root = codex_root(env)
        dests = [_codex_dest(entry, ids, root) for entry in entries]
    else:
        root = session_dir = pi_session_dir(work_dir, env)
        dests = [_pi_dest(entry, new, session_dir) for entry in entries]
    if len(set(dests)) != len(dests):
        raise CopyRefused(f"two files of session {session} would be copied to one place")
    bodies = [data if entry.role == TOOL_RESULT else _rewritten(data, ids, base, work_dir)
              for entry, data in zip(entries, datas, strict=True)]
    order = [i for i in range(len(entries)) if i != main_index] + [main_index]
    _place(root, new, [(dests[i], bodies[i]) for i in order])
    return new


def _long_form(path: Path) -> Path:
    """`path` as a call takes it at any length: on Windows its absolute long form
    (`\\\\?\\C:\\...`, `\\\\?\\UNC\\server\\share\\...` for a share), since there a plain
    path stops at 260 characters unless the system has long paths turned on; elsewhere
    `path` as it is."""
    if os.name != "nt":
        return path
    text = os.path.abspath(path)
    if text.startswith(("\\\\?\\", "\\\\.\\")):
        return Path(text)
    if text.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + text[2:])
    return Path("\\\\?\\" + text)


def _place(root: Path, new: str, files: Sequence[tuple[Path, bytes]]) -> None:
    """Write `files` whole or not at all: each into a staging folder under `root`, then
    each moved to its place in order, refusing a place that is taken. A failure takes back
    every file placed and every folder made, and removes the staging folder. Each path is
    used in its long form: a harness's folder name holds the whole working folder, so on
    Windows a place can pass 260 characters, where the harnesses read and write too."""
    import shutil

    root = _long_form(root)
    for dest, _body in files:
        if os.path.lexists(_long_form(dest)):
            raise CopyRefused(f"{dest} is there already, and a copy never writes over a "
                              "session")
    made: list[Path] = []
    placed: list[Path] = []

    def make_dirs(path: Path) -> None:
        missing = []
        while not path.exists():
            missing.append(path)
            if path.parent == path:
                break
            path = path.parent
        for new_dir in reversed(missing):
            new_dir.mkdir()
            made.append(new_dir)

    staging_dir = root / COPY_STAGE.format(id=new)
    try:
        make_dirs(root)
        staging_dir.mkdir()
        made.append(staging_dir)
        staged = []
        for number, (dest, body) in enumerate(files):
            part = staging_dir / f"{number}.part"
            atomic_write(part, body, mode=0o600)
            staged.append((part, dest))
        for part, dest in staged:
            place = _long_form(dest)
            make_dirs(place.parent)
            if os.path.lexists(place):
                raise CopyRefused(f"{dest} is there already, and a copy never writes over "
                                  "a session")
            os.rename(part, place)
            placed.append(place)
    except BaseException:
        for place in reversed(placed):
            with contextlib.suppress(OSError):
                os.unlink(place)
        if staging_dir in made:
            shutil.rmtree(staging_dir, ignore_errors=True)
        for made_dir in reversed(made):
            with contextlib.suppress(OSError):
                made_dir.rmdir()
        raise
    shutil.rmtree(staging_dir, ignore_errors=True)


# --- the marker sweep ---------------------------------------------------------------------

_WORD = re.compile(r"\w+")


def _phrase(text: str) -> str:
    return " " + " ".join(_WORD.findall(text.casefold())) + " "


class _Markers:
    """The marker lines as phrases of words, each with the longest of its ASCII words as
    bytes, which a line must hold (in any case) before it is decoded."""

    def __init__(self, markers: Sequence[str]):
        self.phrases: list[str] = []
        self.keys: list[bytes | None] = []
        for number, marker in enumerate(markers, start=1):
            if not isinstance(marker, str):
                raise ValueError(f"marker {number} is not text")
            words = _WORD.findall(marker.casefold())
            if not words:
                raise ValueError(f"marker {number} holds no word")
            self.phrases.append(" " + " ".join(words) + " ")
            ascii_words = [word for word in words if word.isascii()]
            self.keys.append(max(ascii_words, key=len).encode("ascii")
                             if ascii_words else None)

    def may_hold(self, raw: bytes) -> bool:
        lowered = raw.lower()
        return any(key is None or key in lowered for key in self.keys)

    def first_in(self, texts: Iterable[str]) -> int | None:
        for text in texts:
            words = _phrase(text)
            for index, phrase in enumerate(self.phrases):
                if phrase in words:
                    return index
        return None


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


@dataclass
class _Hit:
    time: float
    marker: int
    offset: int | None = None
    end: int | None = None


def _sweep_text(item: _Planned, markers: _Markers) -> _Hit | None:
    entry = item.entry
    with open(entry.path, "rb") as fh:
        data = fh.read(entry.byte)
    if not markers.may_hold(data):
        return None
    text = data.decode("utf-8", errors="replace")
    found = markers.first_in([text])
    if found is None and text.lstrip()[:1] in ("{", "["):
        try:
            found = markers.first_in(_strings(json.loads(text)))
        except ValueError:
            found = None
    return None if found is None else _Hit(item.mtime_ns / 1_000_000_000, found)


def _sweep_lines(item: _Planned, markers: _Markers) -> _Hit | None:
    entry = item.entry
    pending: _Hit | None = None
    with open(entry.path, "rb") as fh:
        for start, raw in _lines(fh, entry.byte):
            if pending is not None:
                stamp = _line_time(raw)
                if stamp is not None:
                    pending.time = stamp
                    return pending
                continue
            if not markers.may_hold(raw):
                continue
            decoded = parse_line(raw)
            if decoded is None:
                continue
            found = markers.first_in(_strings(decoded))
            if found is None:
                continue
            hit = _Hit(math.nan, found, start, start + len(raw))
            stamp = _line_time(raw)
            if stamp is not None:
                hit.time = stamp
                return hit
            pending = hit
    if pending is None:
        return None
    # An undated hit with no dated record after it: just after the last dated record
    # before it, so that record stays and the hit goes. With none before it either, the
    # file's last-modified time: the file was read whole, so that is at least
    # `MTIME_SLACK_S` before the moment, and cut there it holds no dated record and keeps
    # no byte.
    before = None
    with open(entry.path, "rb") as fh:
        for _start, raw in _lines(fh, pending.offset):
            stamp = _line_time(raw)
            if stamp is not None:
                before = stamp
    pending.time = item.mtime_ns / 1_000_000_000 if before is None else before + 1e-6
    return pending


def _detail(item: _Planned, hit: _Hit, markers: _Markers) -> tuple[str | None, str | None]:
    """The kind and writer of the record at the hit's line whose text holds the marker."""
    if hit.offset is None:
        return None, None
    from .find import Listed
    from .read import records
    from .writer import writer

    entry = item.entry
    listed = Listed(source=Source(entry.harness, entry.path, entry.session, entry.agent),
                    kind=entry.role, size=hit.end)
    try:
        with records(listed) as read:
            for record in read:
                if record.at.get("offset") != hit.offset:
                    continue
                if record.kind == "message":
                    texts: Iterable[str] = [record.text]
                elif record.kind == "tool_call":
                    texts = _strings(record.input)
                elif record.kind == "tool_result":
                    texts = [record.output]
                else:
                    continue
                if markers.first_in(texts) is not None:
                    return record.kind, writer(record)
    except (OSError, ValueError):
        return None, None
    return None, None


def find_markers(at: Any, markers: Sequence[str], *,
                 harnesses: Iterable[str] | None = None) -> MarkerHits:
    """For each session, its earliest record before the moment `at` whose text holds a
    marker line, read from every file a cut list for `at` would hold, each up to its
    byte; see the module's docstring for how a marker matches and which time a hit
    gives. Raises ValueError for a marker that holds no word, and as `make_cut_list`
    does. Writes nothing."""
    moment = moment_of(at)
    named = _harnesses(harnesses)
    wanted = _Markers(markers)
    plan = _plan(moment, harnesses=named, exclude=frozenset(), session_cuts={})
    best: dict[str, tuple[_Planned, _Hit]] = {}
    for item in plan.planned:
        try:
            hit = (_sweep_text(item, wanted) if item.entry.role == TOOL_RESULT
                   else _sweep_lines(item, wanted))
        except OSError as exc:
            plan.problems.append((item.entry.path, exc.strerror or str(exc)))
            continue
        if hit is None:
            continue
        held = best.get(item.entry.session)
        if held is None or hit.time < held[1].time:
            best[item.entry.session] = (item, hit)
    hits = {}
    for session, (item, hit) in best.items():
        kind, by = _detail(item, hit, wanted)
        entry = item.entry
        hits[session] = MarkerHit(harness=entry.harness, session=session, time=hit.time,
                                  marker=hit.marker, path=entry.path, role=entry.role,
                                  agent=entry.agent, kind=kind, writer=by)
    return MarkerHits(at=moment, hits=hits, files=len(plan.planned),
                      left_out=_left_out(named), problems=tuple(plan.problems))


__all__ = ["BadCutList", "CHANGED", "CLAUDE_PROJECT_NAME_CHARS", "COPY_STAGE", "CUT_HARNESSES",
           "CopyRefused", "CutEntry", "CutList", "CutListCheck",
           "CutListMade", "EntryCheck", "GONE", "MAIN", "MTIME_SLACK_S", "MarkerHit", "MarkerHits", "ROLES",
           "SUBAGENT", "TAIL_BYTES", "TOOL_RESULT", "TOOL_RESULTS_DIR", "VERSION",
           "check_cut_list", "check_entry", "claude_project_name", "copy_cut_session", "cut_byte",
           "cut_list_holds",
           "find_markers", "load", "make_cut_list", "moment_of",
           "tail_sha256"]
