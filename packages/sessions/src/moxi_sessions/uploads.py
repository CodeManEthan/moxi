"""Uploads: export files read into sessions' upload store, and the record of what it holds.

**The store** is `<sessions data dir>/uploads/`, one folder per harness, each laid out as
the harness lays out its own records, so sessions' readers read it as one more root
(`held_in` `uploaded`):

* `claude/sessions/<uuid>.jsonl`, with `<uuid>/subagents/...` beside it: a Claude Code
  projects root with one project folder, `sessions`;
* `codex/YYYY/MM/DD/rollout-<time>-<thread>.jsonl`, the name rebuilt from the rollout's
  `session_meta`;
* `opencode/opencode.db`, an SQLite database holding OpenCode's `session`, `message` and
  `part` tables with the columns sessions' reader reads (`opencode.COLUMNS`) and no other.

**The record** is `<sessions state dir>/uploads.json`: each stored session (harness, id,
app, the format that read it, when it was stored, its own time, its size and its files
under the store) and the last 20 uploads (time, state, formats, counts per file). It
holds no text of any session, no uploaded file's name and no member's path. An upload the
page sends is a run (`moxi_sessions.uploadruns`): its entry also carries the run's id and
state, keeps its counts per file sent, by position, and is never trimmed while the run is
open, queued or running. The store's
files are what an upload compares, so a record lost or behind costs a listing's detail,
never a wrong replace; each upload and each removal writes it again from the store.

**One upload at a time**: `<sessions state dir>/uploads.lock` is held for a whole upload
and a whole removal. A reader never takes it.

**An upload never deletes.** A newer copy of a stored session replaces each file it
brings and keeps each stored file it doesn't bring; OpenCode rows are written by id,
replacing those the export brings and keeping the rest. Only `remove_upload` removes a
stored session, and it removes files and rows, never a folder.

**What is checked before a write** (`_target`, `opencode_rows`): a session's id passes its
harness's id test; each stored path is built from ids that pass their reader's tests,
never from an upload's name; and the harness's reader reads the result whole before it is
put in place. **What is compared** (`_compare`): a session is keyed by its harness and id,
and its own time is the newest time its lines carry (OpenCode: the export's
`time.updated`). It is stored only when no root this machine reads holds it as new or
newer: a root before the store (live, Cowork, cloud) that holds it at all, or an archive
folder holding a copy as new or newer, makes it `here`.
"""

from __future__ import annotations

import contextlib
import filecmp
import json
import os
import re
import sqlite3
import time
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from moxi import files, modules
from moxi.paths import Layout

from . import chat, claude, codex
from .builtin_formats import BUILT_IN
from .claude_ai_export import APP as CLAUDE_AI_APP
from .claude_ai_export import CLAUDE_AI_EXPORT
from .formats import (MAIN, SUBAGENT, WORKFLOW, Budget, ChatSession, FileSession, Member, OpenCodeSession,
                      PastBudget, READ, READ_ERRORS, REFUSE, SKIP, STORED_GROUP,
                      entry_failure, first_line, installed, picked, route, unread)
from .shape import CHAT, CLAUDE, CODEX, OPENCODE
from .source import (ARCHIVE, CLOUD, COWORK, LIVE, UPLOADED, WORKFLOW_DIR, HarnessRoot,
                     Source, upload_root, uploads_dir)

MODULE = "sessions"
#: The record, the lock and the staging folder's names.
RECORD_NAME = "uploads.json"
LOCK_NAME = "uploads.lock"
STAGING_DIR = ".staging"
#: The record's shape version.
RECORD_VERSION = 1
#: How many uploads the record keeps, newest last.
KEPT_UPLOADS = 20
#: How many files an upload's record entry keeps counts for.
KEPT_FILE_COUNTS = 1000
#: The most members one upload takes, and the longest member name.
MAX_MEMBERS = 100_000
MAX_NAME_CHARS = 1024
#: How a zip is known: by its name, or by the bytes it starts with.
ZIP_MAGIC = b"PK\x03\x04"
_COPY_BYTES = 1 << 20

#: What became of one session.
ADDED = "added"
UPDATED = "updated"
UNCHANGED = "unchanged"
KEPT = "kept"
HERE = "here"
REFUSED = "refused"
OUTCOMES = (ADDED, UPDATED, UNCHANGED, KEPT, HERE, REFUSED)

#: The fixed reasons an upload refuses with.
WHY_NAME = "a name that is absolute, holds '..', or is longer than 1,024 characters"
WHY_NESTED = "a zip inside a zip, which an upload doesn't open"
WHY_BIG = "past uploads.max_file_mib"
WHY_BUDGET = "past uploads.max_read_mib"
WHY_MEMBERS = "past 100,000 members in one upload"
WHY_ORPHAN = "a subagent's file whose session this upload doesn't hold"
WHY_NO_TIME = "names no time"
WHY_KEPT = "the stored copy is as new or newer"
WHY_ID = "its id isn't one its harness's reader takes"
WHY_NOT_SESSION = "handed back something that isn't a session"
WHY_FORMAT_FAILED = "its format failed on it"
WHY_BAD_ZIP = "a zip that can't be read"
WHY_NOT_STORED = "couldn't be copied in or put in place"

#: An OpenCode session, message and part id the store takes.
_OPENCODE_SESSION = re.compile(r"^ses_[A-Za-z0-9_-]+$")
_OPENCODE_ROW = re.compile(r"^[A-Za-z0-9_-]+$")
#: A Claude Code session id the store takes (sessions lists only `<uuid>.jsonl`).
_CLAUDE_SESSION = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_AGENT_ID = re.compile(r"^[A-Za-z0-9_-]+$")
_ROLLOUT_TIME = re.compile(r"^rollout-(\d{4})-(\d{2})-(\d{2})T\d{2}-\d{2}-\d{2}-")


# --- where ------------------------------------------------------------------------------------

def state_dir(env: Mapping[str, str] | None = None) -> Path:
    return Layout(MODULE).state_dir(env)


def record_path(env: Mapping[str, str] | None = None) -> Path:
    """`<sessions state dir>/uploads.json`."""
    return state_dir(env) / RECORD_NAME


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    """`<sessions state dir>/uploads.lock`."""
    return state_dir(env) / LOCK_NAME


# --- results ----------------------------------------------------------------------------------

@dataclass
class MemberResult:
    """What became of one member: its position, its name in the upload (shown, never
    recorded), the format that read it, its sessions' outcomes, and whether it was skipped
    or refused (with why)."""

    position: int
    name: str
    format: str | None = None
    counts: dict[str, int] = field(default_factory=dict)
    skipped: bool = False
    refused: str | None = None
    reasons: list[str] = field(default_factory=list)
    #: The fixed text the record keeps for `refused` when that is a format's own words.
    kept: str | None = None
    #: The fixed text the record keeps for each of `reasons` that holds a format's words.
    kept_reasons: dict[str, str] = field(default_factory=dict)
    dropped_messages: int = 0

    def add(self, outcome: str, why: str | None = None, kept: str | None = None) -> None:
        self.counts[outcome] = self.counts.get(outcome, 0) + 1
        if why and why not in self.reasons:
            self.reasons.append(why)
        if why and kept:
            self.kept_reasons[why] = kept

    def as_dict(self) -> dict[str, Any]:
        return {"position": self.position, "name": self.name, "format": self.format,
                "counts": dict(self.counts), "skipped": self.skipped,
                "refused": self.refused, "reasons": list(self.reasons),
                **({"dropped_messages": self.dropped_messages} if self.dropped_messages else {})}


@dataclass
class SessionResult:
    """What became of one session: `outcome` is one of `OUTCOMES`; `why` says why for
    `kept`, `here` and `refused`."""

    harness: str
    id: str
    outcome: str
    why: str | None = None
    format: str | None = None
    app: str | None = None
    dropped_messages: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"harness": self.harness, "id": self.id, "app": self.app,
                "outcome": self.outcome, "why": self.why, "format": self.format,
                **({"dropped_messages": self.dropped_messages} if self.dropped_messages else {})}


@dataclass
class UploadResult:
    """One upload's members and sessions, and notes (an archive folder not compared, a
    `moxi.sessions.stored` entry point that failed)."""

    members: list[MemberResult] = field(default_factory=list)
    sessions: list[SessionResult] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        out = dict.fromkeys((ADDED, UPDATED, UNCHANGED, KEPT, HERE, "skipped", REFUSED), 0)
        for session in self.sessions:
            out[session.outcome] += 1
        for member in self.members:
            if member.skipped:
                out["skipped"] += 1
            elif member.refused:
                out[REFUSED] += 1
        return out

    @property
    def ok(self) -> bool:
        """Whether nothing was refused or failed."""
        return self.counts[REFUSED] == 0

    def written(self) -> dict[str, list[str]]:
        """The ids added or updated, by harness."""
        out: dict[str, list[str]] = {}
        for session in self.sessions:
            if session.outcome in (ADDED, UPDATED):
                key = f"{session.app}:{session.id}" if session.app else session.id
                out.setdefault(session.harness, []).append(key)
        return out

    def as_dict(self) -> dict[str, Any]:
        return {"counts": self.counts, "members": [m.as_dict() for m in self.members],
                "sessions": [s.as_dict() for s in self.sessions], "notes": list(self.notes)}


# --- members ----------------------------------------------------------------------------------

def bad_name(name: str) -> bool:
    """Whether a member's name is refused: absolute, holding `..`, or too long."""
    if not name or len(name) > MAX_NAME_CHARS:
        return True
    if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name):
        return True
    return ".." in re.split(r"[\\/]", name)


def _zip_bytes(path: Path) -> bool:
    """Whether a file starts as a zip does; opens it to read 4 bytes."""
    try:
        with _file_opener(path)() as fh:
            return fh.read(4) == ZIP_MAGIC
    except OSError:
        return False


def _file_opener(path: Path) -> Callable[[], BinaryIO]:
    return lambda: open(path, "rb")


@dataclass
class _Found:
    """One thing an upload's paths hold, before it is a member: refused with `why`; a
    member with its `opener`; or a file at `path` that may yet be a zip by its bytes,
    opened as one (its members named `<prefix><member>`) when no pick skips it."""

    name: str
    size: int = 0
    opener: Callable[[], BinaryIO] | None = None
    path: Path | None = None
    prefix: str = ""
    why: str | None = None
    #: The position, from 1, of the path handed to the upload that holds it.
    origin: int = 0
    archive: object = None


class _Gather:
    """Turns the paths of an upload into its members, in order. `add_path` lists what
    each path holds, opening only zips named `.zip`; `settle` makes the members, and looks
    into a file to see whether it is a zip only when no format's pick skips it, so a
    member a pick skips is never opened."""

    def __init__(self, stack: contextlib.ExitStack, budget: Budget, max_file_bytes: int):
        self.stack = stack
        self.budget = budget
        self.max_file_bytes = max_file_bytes
        self.found: list[_Found] = []
        self.members: list[Member] = []
        self.refused: list[MemberResult] = []
        self.position = 0
        #: Each member's (and refusal's) position to the position of the path that held it.
        self.origin: dict[int, int] = {}
        self.paths = 0

    def _next(self, origin: int) -> int:
        self.position += 1
        self.origin[self.position] = origin
        return self.position

    def _refuse(self, name: str, why: str, origin: int) -> None:
        self.refused.append(MemberResult(self._next(origin), name, refused=why))

    def _member(self, name: str, size: int, opener: Callable[[], BinaryIO],
                origin: int, *, archive: object = None) -> None:
        if bad_name(name):
            self._refuse(name, WHY_NAME, origin)
        elif len(self.members) >= MAX_MEMBERS:
            self._refuse(name, WHY_MEMBERS, origin)
        else:
            self.members.append(Member(name, size, opener, position=self._next(origin),
                                       budget=self.budget, archive=archive))

    def add_path(self, path: Path, name: str) -> None:
        start = len(self.found)
        try:
            self._add_path(path, name)
        finally:
            self.paths += 1
            for found in self.found[start:]:
                found.origin = self.paths

    def _add_path(self, path: Path, name: str) -> None:
        try:
            st = path.stat()
        except OSError as exc:
            self.found.append(_Found(name, why=unread(exc)))
            return
        if path.is_dir():
            self._walk_dir(path)
            return
        self._file(path, name, st.st_size, prefix="")

    def _walk_dir(self, top: Path) -> None:
        found: list[tuple[str, Path]] = []
        for here, dir_names, file_names in os.walk(top, followlinks=False):
            dir_names.sort()
            for file_name in file_names:
                path = Path(here) / file_name
                if path.is_symlink():
                    continue
                found.append((path.relative_to(top).as_posix(), path))
        for name, path in sorted(found):
            try:
                size = path.stat().st_size
            except OSError as exc:
                self.found.append(_Found(name, why=unread(exc)))
                continue
            self._file(path, name, size, prefix=f"{name}/")

    def _file(self, path: Path, name: str, size: int, *, prefix: str) -> None:
        if size > self.max_file_bytes:
            self.found.append(_Found(name, why=WHY_BIG))
        elif name.lower().endswith(".zip"):
            self.found.extend(self._zip(path, name, prefix=prefix))
        else:
            self.found.append(_Found(name, size, path=path, prefix=prefix))

    def _zip(self, path: Path, name: str, *, prefix: str) -> list[_Found]:
        try:
            archive = self.stack.enter_context(zipfile.ZipFile(path))
            infos = archive.infolist()
        except Exception as exc:  # noqa: BLE001 - whatever it raises refuses this zip alone
            return [_Found(name, why=unread(exc, WHY_BAD_ZIP))]
        out = []
        archive_key = object()
        for info in infos:
            if info.is_dir():
                continue
            member_name = f"{prefix}{info.filename}"
            if info.filename.lower().endswith(".zip"):
                out.append(_Found(member_name, why=WHY_NESTED))
                continue
            out.append(_Found(member_name, info.file_size,
                              opener=(lambda archive=archive, info=info: archive.open(info)),
                              archive=archive_key))
        return out

    def settle(self, fmts: Sequence[Any]) -> None:
        """Make the members and refusals of what `add_path` found, in order."""
        listed = [(f.name, f.size) for f in self.found if f.why is None]
        to_read, to_skip = picked(listed, [fmt for fmt in fmts if fmt is not CLAUDE_AI_EXPORT])
        skipped = set(to_skip) - set(to_read)
        for found in self.found:
            origin = found.origin
            if found.why is not None:
                self._refuse(found.name, found.why, origin)
            elif found.opener is not None:
                self._member(found.name, found.size, found.opener, origin, archive=found.archive)
            elif (found.path is not None and found.name not in skipped
                  and not bad_name(found.name) and _zip_bytes(found.path)):
                for inner in self._zip(found.path, found.name, prefix=found.prefix):
                    if inner.why is not None:
                        self._refuse(inner.name, inner.why, origin)
                    else:
                        self._member(inner.name, inner.size, inner.opener, origin,
                                     archive=inner.archive)
            else:
                self._member(found.name, found.size, _file_opener(found.path), origin)
        self.found = []


# --- the store's paths ------------------------------------------------------------------------

def _target(harness: str, session_id: str, role: str) -> tuple[str, ...]:
    """The path under the store a file of a session goes to, built from ids that pass
    their reader's tests. Raises ValueError with why."""
    if harness == CLAUDE:
        if not _CLAUDE_SESSION.match(session_id):
            raise ValueError(WHY_ID)
        words = role.split(" ")
        if words == [MAIN]:
            return ("claude", "sessions", f"{session_id}.jsonl")
        if len(words) == 2 and words[0] == SUBAGENT and _AGENT_ID.match(words[1]):
            return ("claude", "sessions", session_id, "subagents", f"agent-{words[1]}.jsonl")
        if (len(words) == 3 and words[0] == WORKFLOW and WORKFLOW_DIR.match(words[1])
                and _AGENT_ID.match(words[2])):
            return ("claude", "sessions", session_id, "subagents", "workflows", words[1],
                    f"agent-{words[2]}.jsonl")
        raise ValueError("a file role sessions doesn't store")
    if harness == CODEX:
        named = codex.NAME_RE.match(role)
        when = _ROLLOUT_TIME.match(role)
        if (named is None or when is None or named.group("zst")
                or named.group("thread").lower() != session_id.lower()
                or session_id != session_id.lower()):
            raise ValueError("a rollout name that isn't its thread's")
        return ("codex", when.group(1), when.group(2), when.group(3), role)
    raise ValueError(f"{harness} sessions aren't stored as files")


def _store_path(parts: Sequence[str], env: Mapping[str, str] | None = None) -> Path:
    return uploads_dir(env).joinpath(*parts)


def _stored_files(harness: str, session_id: str) -> list[Path]:
    """The store's files of one Claude Code or Codex session."""
    if harness == CLAUDE:
        base = upload_root(CLAUDE) / "sessions"
        out = []
        main = base / f"{session_id}.jsonl"
        if main.is_file():
            out.append(main)
        session_dir = base / session_id
        if session_dir.is_dir():
            out.extend(sorted(p for p in session_dir.rglob("*") if p.is_file()
                              and not p.is_symlink()))
        return out
    if harness == CODEX:
        root = upload_root(CODEX)
        if not root.is_dir():
            return []
        try:
            return [p for p in codex.find_rollout(root, session_id)
                    if not p.name.endswith(".zst")]
        except (OSError, ValueError):
            return []
    return []


# --- lines and times --------------------------------------------------------------------------

@dataclass
class _Scan:
    newest: float | None = None
    session_id: str | None = None
    agent_id: str | None = None


def _scan(path: Path, harness: str) -> _Scan:
    """One pass over a file's lines: the newest time they carry, and the session (and
    agent) its first lines name."""
    out = _Scan()
    with open(path, "rb") as fh:
        if harness == CHAT:
            meta = chat.head(fh.readline())
            if meta is None:
                return out
            return _Scan(claude.parse_timestamp(meta["updated_at"]),
                         f"{meta['app']}:{meta['id']}")
        for number, line in enumerate(fh, start=1):
            entry = claude.parse_line(line)
            if entry is None:
                continue
            stamp = claude.parse_timestamp(entry.get("timestamp"))
            if stamp is not None and (out.newest is None or stamp > out.newest):
                out.newest = stamp
            if harness == CLAUDE:
                if out.session_id is None and isinstance(entry.get("sessionId"), str):
                    out.session_id = entry["sessionId"]
                if out.agent_id is None and isinstance(entry.get("agentId"), str):
                    out.agent_id = entry["agentId"]
            elif number == 1 and entry.get("type") == "session_meta":
                payload = entry.get("payload")
                if isinstance(payload, dict) and isinstance(payload.get("id"), str):
                    out.session_id = payload["id"].lower()
    return out


def _newest(paths: Iterable[Path], harness: str) -> float | None:
    newest = None
    for path in paths:
        try:
            found = _scan(path, harness).newest
        except OSError:
            continue
        if found is not None and (newest is None or found > newest):
            newest = found
    return newest


def _readable(source: Source) -> str | None:
    """Why the harness's reader can't read `source` whole, or None."""
    from .errors import Unreadable
    from .read import records

    try:
        with records(source) as got:
            for record in got:
                if source.harness == CHAT and record.kind == "malformed":
                    return "its reader found a malformed chat line"
            got.header  # noqa: B018 - the header is read too
    except Unreadable as exc:
        return f"its reader can't read it: {exc.reason}"
    except (OSError, ValueError) as exc:
        return f"its reader can't read it: {first_line(exc)}"
    return None


# --- staging ----------------------------------------------------------------------------------

def _staging(env: Mapping[str, str] | None = None) -> Path:
    path = uploads_dir(env) / STAGING_DIR
    files.private_dir(path)
    return path


@contextlib.contextmanager
def _stage(staging: Path) -> Iterator[tuple[Path, BinaryIO]]:
    """A new private staged file, flushed on success and removed on failure."""
    path = staging / f".{os.urandom(8).hex()}.part"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                 0o600)
    try:
        with os.fdopen(fd, "wb") as out_fh:
            yield path, out_fh
            out_fh.flush()
            os.fsync(out_fh.fileno())
    except BaseException:
        with contextlib.suppress(OSError):
            path.unlink()
        raise


def _copy_in(source: Any, staging: Path) -> Path:
    """Copy bytes or a source with `open()` to a private staged file."""
    with _stage(staging) as (path, out_fh):
        if isinstance(source, (bytes, bytearray)):
            out_fh.write(source)
        else:
            with source.open() as fh:
                while chunk := fh.read(_COPY_BYTES):
                    out_fh.write(chunk)
    return path


def _drop(paths: Iterable[Path]) -> None:
    for path in paths:
        with contextlib.suppress(OSError):
            path.unlink()


# --- OpenCode rows ----------------------------------------------------------------------------

#: The store database's tables: the columns sessions' reader reads, and no other.
OPENCODE_SCHEMA = """
CREATE TABLE IF NOT EXISTS session (
  id TEXT PRIMARY KEY, parent_id TEXT, title TEXT, directory TEXT, version TEXT,
  model TEXT, agent TEXT, revert TEXT, tokens_input INTEGER, tokens_output INTEGER,
  tokens_reasoning INTEGER, tokens_cache_read INTEGER, tokens_cache_write INTEGER,
  cost REAL, time_created INTEGER, time_updated INTEGER, time_compacting INTEGER);
CREATE TABLE IF NOT EXISTS message (
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL, time_created INTEGER,
  time_updated INTEGER, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS part (
  id TEXT PRIMARY KEY, message_id TEXT NOT NULL, session_id TEXT NOT NULL,
  time_created INTEGER, time_updated INTEGER, data TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS message_session_time_created_id_idx
  ON message (session_id, time_created, id);
CREATE INDEX IF NOT EXISTS part_message_id_id_idx ON part (message_id, id);
CREATE INDEX IF NOT EXISTS part_session_idx ON part (session_id);
CREATE INDEX IF NOT EXISTS session_parent_idx ON session (parent_id);
"""


def _compact(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _number(value: Any) -> Any:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


@dataclass
class _Rows:
    session: tuple
    messages: list[tuple]
    parts: list[tuple]
    updated_ms: Any


def opencode_rows(export: Mapping[str, Any]) -> _Rows:
    """An `opencode export` object as rows of the store's database. Raises ValueError with
    why when it can't be stored."""
    info = export.get("info") if isinstance(export, Mapping) else None
    if not isinstance(info, Mapping):
        raise ValueError("it has no info object")
    sid = info.get("id")
    if not isinstance(sid, str) or not _OPENCODE_SESSION.match(sid):
        raise ValueError(WHY_ID)
    when = info.get("time") if isinstance(info.get("time"), Mapping) else {}
    tokens = info.get("tokens") if isinstance(info.get("tokens"), Mapping) else {}
    cache = tokens.get("cache") if isinstance(tokens.get("cache"), Mapping) else {}
    parent = info.get("parentID")
    if parent is not None and (not isinstance(parent, str)
                               or not _OPENCODE_SESSION.match(parent)):
        raise ValueError("its parentID isn't an OpenCode session id")
    model = info.get("model")
    revert = info.get("revert")
    session = (sid, parent, info.get("title"), info.get("directory"), info.get("version"),
               None if model is None else _compact(model), info.get("agent"),
               None if revert is None else _compact(revert),
               _number(tokens.get("input")), _number(tokens.get("output")),
               _number(tokens.get("reasoning")), _number(cache.get("read")),
               _number(cache.get("write")), _number(info.get("cost")),
               _number(when.get("created")), _number(when.get("updated")),
               _number(when.get("compacting")))
    messages, parts = [], []
    raw_messages = export.get("messages")
    if not isinstance(raw_messages, list):
        raise ValueError("it has no messages list")
    for item in raw_messages:
        if not isinstance(item, Mapping) or not isinstance(item.get("info"), Mapping):
            raise ValueError("a message with no info")
        minfo = item["info"]
        mid = minfo.get("id")
        if not isinstance(mid, str) or not _OPENCODE_ROW.match(mid):
            raise ValueError("a message whose id isn't one OpenCode writes")
        mtime = minfo.get("time") if isinstance(minfo.get("time"), Mapping) else {}
        created = _number(mtime.get("created"))
        completed = _number(mtime.get("completed"))
        data = {k: v for k, v in minfo.items() if k not in ("id", "sessionID")}
        messages.append((mid, sid, created, completed if completed is not None else created,
                         _compact(data)))
        raw_parts = item.get("parts") or []
        if not isinstance(raw_parts, list):
            raise ValueError("a message whose parts aren't a list")
        for part in raw_parts:
            pid = part.get("id") if isinstance(part, Mapping) else None
            if not isinstance(pid, str) or not _OPENCODE_ROW.match(pid):
                raise ValueError("a part whose id isn't one OpenCode writes")
            pdata = {k: v for k, v in part.items() if k not in ("id", "messageID", "sessionID")}
            parts.append((pid, mid, sid, created, created, _compact(pdata)))
    return _Rows(session, messages, parts, _number(when.get("updated")))


_SESSION_COLUMNS = ("id", "parent_id", "title", "directory", "version", "model", "agent",
                    "revert", "tokens_input", "tokens_output", "tokens_reasoning",
                    "tokens_cache_read", "tokens_cache_write", "cost", "time_created",
                    "time_updated", "time_compacting")
_MESSAGE_COLUMNS = ("id", "session_id", "time_created", "time_updated", "data")
_PART_COLUMNS = ("id", "message_id", "session_id", "time_created", "time_updated", "data")


def _open_db(path: Path) -> sqlite3.Connection:
    """The store's database (or a staging one), private, made with its schema when
    new."""
    from moxi import store

    files.private_dir(path.parent)
    conn = store.connect(path)
    with store.transaction(conn):
        for statement in OPENCODE_SCHEMA.split(";"):
            if statement.strip():
                conn.execute(statement)
    return conn


def _read_db(path: Path) -> sqlite3.Connection:
    """The store's database, read only, as sessions' OpenCode reader opens a database."""
    from .opencode import connect

    return connect(path)


def _upsert(conn: sqlite3.Connection, table: str, columns: tuple[str, ...],
            rows: Iterable[tuple]) -> None:
    sets = ", ".join(f"{c} = excluded.{c}" for c in columns if c != "id")
    conn.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES "
                     f"({', '.join('?' * len(columns))}) ON CONFLICT(id) DO UPDATE SET {sets}",
                     rows)


def _write_rows(conn: sqlite3.Connection, rows: _Rows) -> None:
    """One session's rows, in one transaction: those the export brings replace theirs,
    and the rest stay."""
    from moxi import store

    with store.transaction(conn):
        _upsert(conn, "session", _SESSION_COLUMNS, [rows.session])
        _upsert(conn, "message", _MESSAGE_COLUMNS, rows.messages)
        _upsert(conn, "part", _PART_COLUMNS, rows.parts)


def _rows_stored(conn: sqlite3.Connection, rows: _Rows) -> bool:
    """Whether the store already holds every row the export brings, as it brings it."""
    def same(table: str, columns: tuple[str, ...], items: list[tuple]) -> bool:
        for item in items:
            got = conn.execute(f"SELECT {', '.join(columns)} FROM {table} WHERE id = ?",
                               (item[0],)).fetchone()
            if got is None or tuple(got) != tuple(item):
                return False
        return True

    return (same("session", _SESSION_COLUMNS, [rows.session])
            and same("message", _MESSAGE_COLUMNS, rows.messages)
            and same("part", _PART_COLUMNS, rows.parts))


def _stored_opencode_ms(session_id: str) -> tuple[bool, Any]:
    """Whether the store's database holds the session, and its `time_updated`."""
    from .errors import Unreadable

    path = upload_root(OPENCODE)
    if not path.is_file():
        return False, None
    try:
        conn = _read_db(path)
    except Unreadable:
        return False, None
    try:
        got = conn.execute("SELECT time_updated FROM session WHERE id = ?",
                           (session_id,)).fetchone()
    except sqlite3.Error:
        return False, None
    finally:
        conn.close()
    return (got is not None), (got[0] if got is not None else None)


# --- comparing --------------------------------------------------------------------------------

class _Elsewhere:
    """The roots an upload compares a session with: every root this machine reads but
    the upload store, the archive folders tested together once per harness."""

    def __init__(self, result: UploadResult):
        self.result = result
        self._answers: dict[str, dict[str, Any]] = {}
        self._noted: set[str] = set()

    def before(self, harness: str, session_id: str) -> str | None:
        """The root before the store that holds the session, or None."""
        from .find import find
        from .source import roots

        targets = [hr for hr in roots(harness) if hr.held_in in (LIVE, COWORK, CLOUD)]
        found = find(harness, session_id, root=targets)
        if found.found:
            return next(p.root for p in found.probes if p.hit)
        return None

    def archive(self, harness: str, session_id: str, own: float | None) -> str | None:
        """The archive folder that holds the session as new as `own` or newer, or None;
        a folder that doesn't answer is noted once and not compared."""
        from .archives import archive_answers, archive_dirs
        from .find import find, subagents

        if harness == OPENCODE:
            return None
        if harness not in self._answers:
            dirs = archive_dirs(harness)
            self._answers[harness] = archive_answers(dirs) if dirs else {}
        for archive_dir, answer in self._answers[harness].items():
            if not answer.ok:
                if archive_dir not in self._noted:
                    self._noted.add(archive_dir)
                    self.result.notes.append(
                        f"not compared with {archive_dir}, which didn't answer")
                continue
            found = find(harness, session_id, root=HarnessRoot(Path(archive_dir), ARCHIVE))
            if not found.found:
                continue
            paths = [Path(hit.source.path) for hit in found.hits if not hit.compressed]
            if harness == CLAUDE:
                for hit in found.hits:
                    listing = subagents(hit.source)
                    paths.extend(Path(e.source.path) for e in listing)
            newest = _newest(paths, harness)
            if newest is not None and own is not None and newest >= own:
                return archive_dir
        return None


# --- one upload -------------------------------------------------------------------------------

@dataclass
class _Group:
    """One session an upload holds, gathered from every member that brought part of it."""

    harness: str
    id: str
    format: str
    files: dict[str, Any] = field(default_factory=dict)
    positions: list[int] = field(default_factory=list)
    read_by: set[str] = field(default_factory=set)
    updated: float | None = None
    export: Mapping[str, Any] | None = None
    size_bytes: int | None = None
    app: str | None = None
    dropped_messages: int = 0

    @property
    def key(self) -> tuple[str, str]:
        return self.harness, f"{self.app}:{self.id}" if self.app else self.id


def _settings() -> tuple[int, int]:
    from .settings import current

    settings = current()
    return (int(settings["uploads.max_file_mib"]) * 1024 * 1024,
            int(settings["uploads.max_read_mib"]) * 1024 * 1024)


@contextlib.contextmanager
def held(say: Callable[[str], None] | None = None) -> Iterator[None]:
    """The uploads lock, held for the block. When another upload holds it, says so
    (with its pid) and waits."""
    path = lock_path()
    files.private_dir(path.parent)
    taken = files.lock(path, timeout_s=0)
    try:
        taken.__enter__()
    except files.LockTimeout as exc:
        if say is not None:
            holder = f" (pid {exc.holder})" if getattr(exc, "holder", None) else ""
            say(f"waiting for another upload{holder}")
        taken = files.lock(path)
        taken.__enter__()
    try:
        yield
    finally:
        taken.__exit__(None, None, None)


def upload_files(paths: Sequence[str | os.PathLike], *, names: Sequence[str] | None = None,
                 format: str | None = None,  # noqa: A002 -- the interface's name, as --format
                 say: Callable[[str], None] | None = None) -> UploadResult:
    """Read one set of files into the upload store, and record it.

    Each path is a file (one member, named by its file name, or by `names[i]` when
    `names` is given), a zip (each file member is one member, named by its path in the
    zip) or a folder (walked for files, links not followed, each named by its path under
    it). `format` names the one format asked; None asks every format. Holds the uploads
    lock throughout (`say` hears that it waits). Calls each `moxi.sessions.stored` entry
    point with every session added or updated once the lock is free.

    Raises ValueError for a `format` no format is named, or `names` of another length
    than `paths`. Raises `moxi.config.ConfigError` when sessions' config can't be read.
    """
    return _upload(paths, names=names, format=format, say=say)


def _upload(paths: Sequence[str | os.PathLike], *, names: Sequence[str] | None = None,
            format: str | None = None,  # noqa: A002 -- upload_files' name
            say: Callable[[str], None] | None = None,
            run: str | None = None) -> UploadResult:
    """`upload_files`, and with `run` the page's run of that id (`moxi_sessions.uploadruns`):
    its record entry is written over, by the position of each path, in place of a new
    entry."""
    if names is not None and len(names) != len(paths):
        raise ValueError("names must name each path")
    have = installed()
    fmts = have.formats
    if format is not None:
        fmts = tuple(f for f in fmts if f.name == format)
        if not fmts:
            raise ValueError(f"{format!r} is not a format: "
                             + ", ".join(f.name for f in have.formats))
    max_file_bytes, max_read_bytes = _settings()
    result = UploadResult()
    with held(say), contextlib.ExitStack() as stack:
        budget = Budget(max_read_bytes)
        gather = _Gather(stack, budget, max_file_bytes)
        for index, path in enumerate(paths):
            given = Path(path)
            gather.add_path(given, names[index] if names is not None else given.name)
        gather.settle(fmts)
        stored = _run(gather, fmts, result)
        _record_upload(result, stored, run=run, origin=gather.origin, sent=len(paths))
    _tell_stored(result)
    return result


def _run(gather: _Gather, fmts: Sequence[Any],
         result: UploadResult) -> list[tuple[_Group, float, float | None]]:
    """Route, read, check, compare and write every member's sessions. Returns each
    session stored: its group, when, and its own time."""
    stored: list[tuple[_Group, float, float | None]] = []
    by_position: dict[int, MemberResult] = {m.position: m for m in gather.refused}
    members = gather.members
    for member in members:
        by_position[member.position] = MemberResult(member.position, member.name)
    groups: dict[tuple[str, str], _Group] = {}
    elsewhere = _Elsewhere(result)
    past = False
    try:
        routes = route(members, fmts)
    except PastBudget:
        routes, past = {}, True
    for member in members:
        mine = by_position[member.position]
        if past:
            mine.refused = WHY_BUDGET
            continue
        chosen = routes[member.position]
        if chosen.action == SKIP:
            mine.skipped = True
            mine.format = chosen.fmt.name
            continue
        if chosen.action == REFUSE:
            mine.refused = chosen.why
            continue
        assert chosen.action == READ
        fmt = chosen.fmt
        mine.format = fmt.name
        if member.size > gather.max_file_bytes:
            mine.refused = WHY_BIG
            continue
        if fmt is CLAUDE_AI_EXPORT:
            def refuse(why: str, position: int = member.position) -> None:
                group = _Group(CHAT, "", fmt.name, positions=[position], app=CLAUDE_AI_APP)
                _count(result, by_position, group, REFUSED, why)

            try:
                with contextlib.closing(fmt.read(member, on_refused=refuse)) as chats:
                    for session in chats:
                        _accept_chat(session, mine, result, by_position, stored, elsewhere)
                        del session
            except PastBudget:
                mine.refused = WHY_BUDGET
                past = True
            except Exception as exc:  # noqa: BLE001 - the export's remaining member failed
                mine.refused, mine.kept = _read_failed(fmt, exc)
            continue
        # Whatever goes wrong with one member, from this code or a format's, refuses that
        # member alone, with words that are never an exception's own (but a built-in's).
        try:
            got = list(fmt.read(member))
        except PastBudget:
            mine.refused = WHY_BUDGET
            past = True
            continue
        except Exception as exc:  # noqa: BLE001 - a format that raises fails its member only
            mine.refused, mine.kept = _read_failed(fmt, exc)
            continue
        try:
            entries = [_entry(session) for session in got if not isinstance(session, ChatSession)]
            for entry in entries:
                _gather_session(groups, entry, member.position, fmt.name)
            for session in got:
                if isinstance(session, ChatSession):
                    _accept_chat(session, mine, result, by_position, stored, elsewhere)
        except PastBudget:
            mine.refused = WHY_BUDGET
            past = True
        except Exception:  # noqa: BLE001 - a session that isn't one fails its member only
            mine.refused = WHY_NOT_SESSION
    result.members = [by_position[p] for p in sorted(by_position)]
    for group in groups.values():
        own = kept = None
        if past:
            outcome, why = REFUSED, WHY_BUDGET
        else:
            # Whatever goes wrong with one session refuses it alone; the others go on.
            try:
                outcome, why, own = _store_one(group, elsewhere)
            except PastBudget:
                past = True
                outcome, why = REFUSED, WHY_BUDGET
            except Exception as exc:  # noqa: BLE001 - one session's failure is its own
                outcome, (why, kept) = REFUSED, _not_stored(group, exc)
        _count(result, by_position, group, outcome, why, kept)
        if outcome in (ADDED, UPDATED):
            stored.append((group, time.time(), own))
    return stored


def _accept_chat(session_obj: ChatSession, member: MemberResult, result: UploadResult,
                 by_position: dict[int, MemberResult],
                 stored: list[tuple[_Group, float, float | None]], elsewhere: _Elsewhere) -> None:
    """Write one chat and keep its outcome, without retaining the message data."""
    app = session_obj.app
    sid = session_obj.id
    valid_app = isinstance(app, str) and chat.NAME_RE.fullmatch(app)
    valid_id = isinstance(sid, str) and claude.SAFE_ID_RE.fullmatch(sid)
    dropped = session_obj.dropped_messages
    group = _Group(CHAT, sid if valid_id else "", member.format or "",
                   positions=[member.position], read_by={member.format or ""},
                   app=app if valid_app else None,
                   dropped_messages=dropped if type(dropped) is int and dropped > 0 else 0)
    own = kept = None
    if not valid_id:
        outcome, why = REFUSED, WHY_ID
    elif not valid_app:
        outcome, why = REFUSED, "an invalid chat app"
    else:
        try:
            outcome, why, own = _store_chat(session_obj, group, elsewhere)
        except PastBudget:
            raise
        except Exception as exc:  # noqa: BLE001 - one chat's failure is its own
            outcome, (why, kept) = REFUSED, _not_stored(group, exc)
    _count(result, by_position, group, outcome, why, kept)
    if outcome in (ADDED, UPDATED):
        stored.append((group, time.time(), own))


def _read_failed(fmt: Any, exc: Exception) -> tuple[str, str | None]:
    """Why a member whose format's `read` raised is refused, and the fixed words the
    record keeps instead when those are an installed format's own."""
    installed_format = not any(fmt is ours for ours in BUILT_IN)
    if isinstance(exc, READ_ERRORS):
        # An installed format's OSError reason is its own words: shown, never recorded.
        return unread(exc), _fixed(exc, "can't be read") if installed_format else None
    if installed_format:
        # An installed format's own words are shown, never recorded.
        return first_line(exc), WHY_FORMAT_FAILED
    # A built-in's ValueError holds its own fixed words; anything else it raises doesn't.
    return (first_line(exc) if isinstance(exc, ValueError) else unread(exc)), None


def _not_stored(group: _Group, exc: Exception) -> tuple[str, str | None]:
    """Why a session whose storing raised is refused: the OS's reason or damaged bytes,
    or that its installed format failed on it, never the exception's own words; and the
    fixed words the record keeps instead when an installed format's OSError gave the
    reason. A session any installed format brought part of counts as that format's."""
    if group.read_by <= {ours.name for ours in BUILT_IN}:
        return unread(exc, WHY_NOT_STORED), None
    if not isinstance(exc, (*READ_ERRORS, sqlite3.Error)):
        return WHY_FORMAT_FAILED, None
    return unread(exc, WHY_NOT_STORED), _fixed(exc, WHY_NOT_STORED)


def _fixed(exc: BaseException, what: str) -> str:
    """`unread`'s words for `exc` without an OSError's reason, which an installed format
    may have written: `what` alone for an OSError."""
    return what if isinstance(exc, OSError) else unread(exc, what)


@dataclass(frozen=True)
class _Entry:
    """One session a member brought, checked: its key, its files as `(role, source)`,
    its own time (a number or None), and an OpenCode export."""

    harness: str
    id: str
    files: tuple[tuple[str, Any], ...] = ()
    updated: float | None = None
    export: Any = None


def _entry(session: Any) -> _Entry:
    """What a format handed back, as an `_Entry`. Raises for anything that isn't a
    session: another type, a harness not stored as files, or files that aren't
    `(role, source)` pairs. An `updated` that isn't a number is taken as none."""
    if isinstance(session, OpenCodeSession):
        info = session.export.get("info") if isinstance(session.export, Mapping) else None
        sid = info.get("id") if isinstance(info, Mapping) else None
        return _Entry(OPENCODE, sid if isinstance(sid, str) else "", export=session.export)
    if not isinstance(session, FileSession) or session.harness not in (CLAUDE, CODEX):
        raise TypeError(WHY_NOT_SESSION)
    pairs = tuple((str(role), source) for role, source in session.files)
    updated = session.updated if isinstance(session.updated, (int, float)) else None
    return _Entry(session.harness, str(session.id), pairs, updated)


def _gather_session(groups: dict[tuple[str, str], _Group], entry: _Entry, position: int,
                    format_name: str) -> None:
    """Add a checked session to its group; nothing here raises."""
    key = (entry.harness, entry.id)
    group = groups.setdefault(key, _Group(entry.harness, entry.id, format_name))
    group.read_by.add(format_name)
    if entry.harness == OPENCODE:
        group.export = entry.export
        group.positions.append(position)
        return
    for role, source in entry.files:
        group.files.setdefault(role, source)
    if entry.updated is not None:
        group.updated = max(group.updated or entry.updated, entry.updated)
    if position not in group.positions:
        group.positions.append(position)


def _count(result: UploadResult, by_position: dict[int, MemberResult], group: _Group,
           outcome: str, why: str | None, kept: str | None = None) -> None:
    result.sessions.append(SessionResult(group.harness, group.id, outcome, why,
                                         format=group.format, app=group.app,
                                         dropped_messages=group.dropped_messages))
    for position in group.positions:
        member = by_position[position]
        member.add(outcome, why if outcome in (REFUSED, KEPT, HERE) else None, kept)
        member.dropped_messages += group.dropped_messages


_Outcome = tuple[str, str | None, float | None]


def _store_chat(session_obj: ChatSession, group: _Group, elsewhere: _Elsewhere) -> _Outcome:
    own = claude.parse_timestamp(session_obj.updated_at)
    if own is None:
        return REFUSED, WHY_NO_TIME, None
    _, key = group.key
    before = elsewhere.before(CHAT, key)
    if before is not None:
        return HERE, f"this machine already holds it in {before}", None
    target = _store_path(("chat", session_obj.app, f"{session_obj.id}.jsonl"))
    meta = {"app": session_obj.app, "id": session_obj.id, "title": session_obj.title,
            "created_at": session_obj.created_at, "updated_at": session_obj.updated_at,
            "read_by": group.format}
    try:
        with _stage(_staging()) as (path, fh):
            for line in chat.lines(meta, session_obj.messages):
                fh.write(line)
    except chat.InvalidChat as exc:
        return REFUSED, str(exc), None
    try:
        why = _readable(Source(CHAT, str(path), key))
        if why is not None:
            return REFUSED, why, None
        archive = elsewhere.archive(CHAT, key, own)
        if archive is not None:
            return HERE, f"this machine already holds it in {archive}", own
        outcome = ADDED
        if target.is_file():
            theirs = _newest((target,), CHAT)
            if theirs is not None and own < theirs:
                return KEPT, WHY_KEPT, own
            if own == theirs:
                if filecmp.cmp(path, target, shallow=False):
                    return UNCHANGED, None, own
                return KEPT, WHY_KEPT, own
            outcome = UPDATED
        _private_parents(target)
        files.replace(path, target)
        return outcome, None, own
    finally:
        _drop((path,))


def _store_one(group: _Group, elsewhere: _Elsewhere) -> _Outcome:
    """Check, compare and write one session: its outcome, why, and its own time."""
    if group.harness == OPENCODE:
        return _store_opencode(group, elsewhere)
    try:
        targets = {role: _target(group.harness, group.id, role) for role in group.files}
    except ValueError as exc:
        return REFUSED, str(exc), None
    if group.harness == CLAUDE and MAIN not in group.files and not _stored_files(
            CLAUDE, group.id):
        return REFUSED, WHY_ORPHAN, None
    root = elsewhere.before(group.harness, group.id)
    if root is not None:
        return HERE, f"this machine already holds it in {root}", None
    staging = _staging()
    staged: dict[str, Path] = {}
    try:
        for role, source in group.files.items():
            staged[role] = _copy_in(source, staging)
        own = None
        for role, path in staged.items():
            why = _check_file(group, role, path)
            if why is not None:
                return REFUSED, why, None
            newest = _scan(path, group.harness).newest
            if newest is not None and (own is None or newest > own):
                own = newest
        if own is None:
            own = group.updated
        if own is None:
            return REFUSED, WHY_NO_TIME, None
        archive = elsewhere.archive(group.harness, group.id, own)
        if archive is not None:
            return HERE, f"this machine already holds it in {archive}", own
        stored = _stored_files(group.harness, group.id)
        outcome = ADDED
        if stored:
            theirs = _newest(stored, group.harness)
            if theirs is not None and own < theirs:
                return KEPT, WHY_KEPT, own
            if theirs is not None and own == theirs:
                same = all(_store_path(targets[role]).is_file()
                           and filecmp.cmp(path, _store_path(targets[role]), shallow=False)
                           for role, path in staged.items())
                return (UNCHANGED, None, own) if same else (KEPT, WHY_KEPT, own)
            outcome = UPDATED
        for role, path in staged.items():
            final = _store_path(targets[role])
            _private_parents(final)
            files.replace(path, final)
        staged = {}
        return outcome, None, own
    finally:
        _drop(staged.values())


def _private_parents(path: Path) -> None:
    """Make each folder from the store down to `path`'s parent private."""
    base = uploads_dir()
    files.private_dir(base)
    current = base
    for part in path.parent.relative_to(base).parts:
        current = current / part
        files.private_dir(current)


def _check_file(group: _Group, role: str, path: Path) -> str | None:
    """Why a staged file can't be stored as `role` of the group's session, or None."""
    try:
        scan = _scan(path, group.harness)
    except OSError as exc:
        return unread(exc)
    if group.harness == CLAUDE:
        if scan.session_id is None or scan.session_id.lower() != group.id.lower():
            return "its lines name another session than it is stored as"
        words = role.split(" ")
        agent = words[-1] if words[0] in (SUBAGENT, WORKFLOW) else None
        if agent is not None and scan.agent_id != agent:
            return "its lines name another agent than it is stored as"
        source = Source(CLAUDE, str(path), group.id, agent)
    else:
        if scan.session_id != group.id:
            return "its first line names another thread than it is stored as"
        source = Source(CODEX, str(path), group.id)
    return _readable(source)


def _store_opencode(group: _Group, elsewhere: _Elsewhere) -> _Outcome:
    try:
        rows = opencode_rows(group.export or {})
    except ValueError as exc:
        return REFUSED, str(exc), None
    if rows.updated_ms is None:
        return REFUSED, WHY_NO_TIME, None
    own = rows.updated_ms / 1000
    root = elsewhere.before(OPENCODE, group.id)
    if root is not None:
        return HERE, f"this machine already holds it in {root}", own
    staging = _staging()
    check_path = staging / f".{os.urandom(8).hex()}.db"
    try:
        conn = _open_db(check_path)
        try:
            _write_rows(conn, rows)
        finally:
            conn.close()
        why = _readable(Source(OPENCODE, str(check_path), group.id))
        if why is not None:
            return REFUSED, why, None
    finally:
        _drop([check_path, *(check_path.with_name(check_path.name + tail)
                             for tail in ("-wal", "-shm", "-journal"))])
    held_it, theirs = _stored_opencode_ms(group.id)
    outcome = ADDED
    store = upload_root(OPENCODE)
    if held_it:
        if theirs is not None and rows.updated_ms < theirs:
            return KEPT, WHY_KEPT, own
        if theirs is not None and rows.updated_ms == theirs:
            conn = _read_db(store)
            try:
                same = _rows_stored(conn, rows)
            finally:
                conn.close()
            return (UNCHANGED, None, own) if same else (KEPT, WHY_KEPT, own)
        outcome = UPDATED
    _private_parents(store)
    conn = _open_db(store)
    try:
        _write_rows(conn, rows)
    finally:
        conn.close()
    group.size_bytes = (sum(len(m[4]) for m in rows.messages)
                        + sum(len(p[5]) for p in rows.parts))
    return outcome, None, own


# --- the record -------------------------------------------------------------------------------

@dataclass(frozen=True)
class StoredSession:
    """One session the upload store holds, as the record says: its harness and id, its
    app (a chat's; None otherwise), the format that read it, when it was stored and its
    own time (epoch seconds; None when the record doesn't know), its size in bytes, and
    its files under the store."""

    harness: str
    id: str
    app: str | None
    format: str | None
    stored_at: float | None
    own_time: float | None
    size_bytes: int
    files: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"harness": self.harness, "id": self.id, "app": self.app,
                "format": self.format, "stored_at": self.stored_at,
                "own_time": self.own_time, "size_bytes": self.size_bytes,
                "files": list(self.files)}


def _rel(path: Path) -> str:
    return path.relative_to(uploads_dir()).as_posix()


def store_sessions() -> dict[tuple[str, str], dict[str, Any]]:
    """What the store itself holds, by `(harness, id)`: each session's files and size.
    Reads names, sizes and the OpenCode database's session ids; opens no transcript."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for path in sorted(upload_root(CHAT).glob("*/*.jsonl")):
        key = chat.key_of(path.parent.name, path.name)
        if key is None or path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            continue
        out[(CHAT, key)] = {"app": path.parent.name, "id": path.stem,
                            "files": [_rel(path)], "size_bytes": _size(path)}
    base = upload_root(CLAUDE) / "sessions"
    if base.is_dir():
        for path in sorted(base.glob("*.jsonl")):
            sid = path.stem
            paths = _stored_files(CLAUDE, sid)
            out[(CLAUDE, sid)] = {"files": [_rel(p) for p in paths],
                                  "size_bytes": sum(_size(p) for p in paths)}
    root = upload_root(CODEX)
    if root.is_dir():
        for path in sorted(root.glob("*/*/*/rollout-*.jsonl")):
            named = codex.NAME_RE.match(path.name)
            if named is None:
                continue
            entry = out.setdefault((CODEX, named.group("thread").lower()),
                                   {"files": [], "size_bytes": 0})
            entry["files"].append(_rel(path))
            entry["size_bytes"] += _size(path)
    database = upload_root(OPENCODE)
    if database.is_file():
        from .errors import Unreadable

        try:
            conn = _read_db(database)
            try:
                ids = [row[0] for row in conn.execute("SELECT id FROM session")]
            finally:
                conn.close()
        except (Unreadable, sqlite3.Error):
            ids = []
        for sid in ids:
            # A session's rows share one database: its size is what the upload wrote,
            # which the record keeps.
            out[(OPENCODE, sid)] = {"files": [_rel(database)], "size_bytes": None}
    return out


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def read_record() -> dict[str, Any]:
    """The record as written, or an empty one when it is missing or can't be read."""
    try:
        data = json.loads(record_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {}
    sessions = data.get("sessions")
    uploads_list = data.get("uploads")
    return {"shape": RECORD_VERSION,
            "sessions": [s for s in sessions if isinstance(s, dict)]
            if isinstance(sessions, list) else [],
            "uploads": [u for u in uploads_list if isinstance(u, dict)]
            if isinstance(uploads_list, list) else []}


def _record_key(entry: Mapping[str, Any]) -> tuple[str, str]:
    session_id = entry.get("id", "")
    app = entry.get("app")
    return entry.get("harness", ""), f"{app}:{session_id}" if app else session_id


def _merged(record: Mapping[str, Any], store: Mapping[tuple[str, str], Mapping[str, Any]],
            fresh: Mapping[tuple[str, str], Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The record's sessions written again from the store: what the store holds, with
    the record's detail where it has some and this run's where it stored a session."""
    known = {_record_key(entry): entry for entry in record.get("sessions", [])}
    out = []
    for key, held_entry in store.items():
        entry = dict(known.get(key) or {"harness": key[0], "id": held_entry.get("id", key[1]),
                                       "app": held_entry.get("app"),
                                       "format": None, "stored_at": None,
                                       "own_time": None})
        entry.update(fresh.get(key, {}))
        entry["files"] = list(held_entry["files"])
        if held_entry["size_bytes"] is not None:
            entry["size_bytes"] = held_entry["size_bytes"]
        entry.setdefault("size_bytes", 0)
        out.append(entry)
    return out


def _upload_entry(result: UploadResult, at: float) -> dict[str, Any]:
    formats_used = sorted({m.format for m in result.members if m.format})
    entry: dict[str, Any] = {"at": at, "state": "done", "formats": formats_used,
                             "counts": result.counts}
    dropped = sum(member.dropped_messages for member in result.members)
    if dropped:
        entry["dropped_messages"] = dropped
    if len(result.members) <= KEPT_FILE_COUNTS:
        entry["files"] = [{"n": m.position, "format": m.format, "counts": dict(m.counts),
                           "skipped": m.skipped, "refused": 1 if m.refused else 0,
                           **({"dropped_messages": m.dropped_messages} if m.dropped_messages else {}),
                           "reasons": sorted({m.kept_reasons.get(why, why)
                                              for why in m.reasons}
                                             | ({m.kept or m.refused}
                                                if m.refused else set()))}
                          for m in result.members]
    return entry


def _sent_files(result: UploadResult, origin: Mapping[int, int],
                sent: int) -> list[dict[str, Any]]:
    """A run's files by the position `n` each was sent at: its members' formats, their
    sessions' counts, how many members it held, skipped and refused, and the distinct
    reasons, as fixed text."""
    by_n: dict[int, dict[str, Any]] = {
        n: {"n": n, "formats": set(), "counts": {}, "members": 0, "skipped": 0,
            "refused": 0, "reasons": set()} for n in range(1, sent + 1)}
    for member in result.members:
        line = by_n.get(origin.get(member.position, 0))
        if line is None:
            continue
        line["members"] += 1
        if member.format:
            line["formats"].add(member.format)
        for outcome, count in member.counts.items():
            line["counts"][outcome] = line["counts"].get(outcome, 0) + count
        line["skipped"] += 1 if member.skipped else 0
        line["refused"] += 1 if member.refused else 0
        if member.dropped_messages:
            line["dropped_messages"] = line.get("dropped_messages", 0) + member.dropped_messages
        line["reasons"] |= {member.kept_reasons.get(why, why) for why in member.reasons}
        if member.refused:
            line["reasons"].add(member.kept or member.refused)
    return [{**line, "formats": sorted(line["formats"]), "reasons": sorted(line["reasons"])}
            for _n, line in sorted(by_n.items())][:KEPT_FILE_COUNTS]


#: The states of an upload entry that a run may still change: open, queued and running
#: (`moxi_sessions.uploadruns`). An entry in one is never trimmed from the record.
UNFINISHED = ("open", "queued", "running")


def trimmed(entries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The record's upload entries kept: the last `KEPT_UPLOADS` finished ones and
    every unfinished run, in their order."""
    finished = [i for i, e in enumerate(entries) if e.get("state") not in UNFINISHED]
    kept = set(finished[-KEPT_UPLOADS:])
    return [e for i, e in enumerate(entries)
            if i in kept or e.get("state") in UNFINISHED]


def write_record(update: Callable[[dict[str, Any]], None]) -> None:
    """Change the record under its file's lock: `update` gets it as read (`shape`,
    `sessions`, `uploads`) and changes it in place. Nothing is written when it raises."""
    def change(old: bytes | None) -> bytes:
        try:
            data = json.loads(old) if old else {}
        except ValueError:
            data = {}
        record = read_record() if not isinstance(data, dict) else {
            "shape": RECORD_VERSION,
            "sessions": [s for s in data.get("sessions") or [] if isinstance(s, dict)],
            "uploads": [u for u in data.get("uploads") or [] if isinstance(u, dict)]}
        update(record)
        return (json.dumps(record, indent=1, sort_keys=True) + "\n").encode("utf-8")

    files.private_dir(record_path().parent)
    files.update(record_path(), change)


def _record_upload(result: UploadResult,
                   stored: Sequence[tuple[_Group, float, float | None]], *,
                   run: str | None = None, origin: Mapping[int, int] | None = None,
                   sent: int = 0) -> None:
    fresh = {group.key: {"format": group.format, "stored_at": at,
                         "own_time": own, "app": group.app,
                         **({"size_bytes": group.size_bytes} if group.size_bytes is not None else {})}
             for group, at, own in stored}
    now = time.time()

    def update(record: dict[str, Any]) -> None:
        record["sessions"] = _merged(record, store_sessions(), fresh)
        entry = _upload_entry(result, now)
        entries = list(record.get("uploads", []))
        if run is None:
            entries.append(entry)
        else:
            entry["files"] = _sent_files(result, origin or {}, sent)
            mine = next((e for e in entries if e.get("run") == run), None)
            if mine is None:
                mine = {"run": run}
                entries.append(mine)
            mine.update(entry)
        record["uploads"] = trimmed(entries)

    write_record(update)


def _tell_stored(result: UploadResult, entries: Sequence[Any] | None = None) -> None:
    """Call each `moxi.sessions.stored` entry point with each harness and the ids added or
    updated. One that fails is noted in the result."""
    written = result.written()
    if not written:
        return
    if entries is None:
        entries = modules.extensions(STORED_GROUP)
    for ep in sorted(entries, key=lambda e: e.name):
        try:
            told = ep.load()
            for harness, ids in written.items():
                told(harness, tuple(ids))
        except Exception as exc:  # noqa: BLE001 - one that fails is named, the rest go on
            result.notes.append(f"{ep.name} wasn't told of the sessions stored: "
                                f"{entry_failure(exc)}")


# --- listing and removing ---------------------------------------------------------------------

def uploads(harness: str | None = None) -> tuple[StoredSession, ...]:
    """Every session the upload store holds, newest stored first, with what the record
    says of each (`StoredSession`). Reads the record and the store's names; writes
    nothing. `harness` keeps one harness's."""
    record = read_record()
    out = []
    for entry in _merged(record, store_sessions(), {}):
        if harness is not None and entry["harness"] != harness:
            continue
        out.append(StoredSession(
            harness=entry["harness"], id=entry["id"], app=entry.get("app"),
            format=entry.get("format"), stored_at=_float(entry.get("stored_at")),
            own_time=_float(entry.get("own_time")),
            size_bytes=int(entry.get("size_bytes") or 0),
            files=tuple(entry.get("files") or ())))
    out.sort(key=lambda s: (s.stored_at is not None, s.stored_at or 0.0), reverse=True)
    return tuple(out)


def _float(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) \
        else None


def remove_upload(harness: str, session: str, *, app: str | None = None) -> StoredSession:
    """Remove one stored session's files (or its OpenCode rows) and its record entry,
    under the uploads lock. Removes no folder. Its rows stay in memory's index until
    `moxi memory reindex`. Raises LookupError when the store holds no such session, and
    OSError, once the record says what is left, when a file can't be removed (another
    process holds it open on Windows)."""
    failed: OSError | None = None
    with held():
        matches = [s for s in uploads(harness) if s.id == session and (app is None or s.app == app)]
        if not matches:
            raise LookupError(f"the upload store holds no {harness} session {session}")
        if len(matches) > 1:
            raise LookupError(f"more than one app holds {session}; name one with --app")
        found, = matches
        if harness == OPENCODE:
            from moxi import store

            conn = _open_db(upload_root(OPENCODE))
            try:
                with store.transaction(conn):
                    conn.execute("DELETE FROM part WHERE session_id = ?", (session,))
                    conn.execute("DELETE FROM message WHERE session_id = ?", (session,))
                    conn.execute("DELETE FROM session WHERE id = ?", (session,))
            finally:
                conn.close()
        else:
            paths = (_store_path(("chat", found.app, f"{found.id}.jsonl")),) if harness == CHAT \
                else _stored_files(harness, session)
            for path in paths:
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    failed = failed or exc

        def update(record: dict[str, Any]) -> None:
            record["sessions"] = _merged(record, store_sessions(), {})

        write_record(update)
    if failed is not None:
        raise OSError(unread(failed, "a stored file of it couldn't be removed"))
    return found


# --- the doctor's facts -----------------------------------------------------------------------

def disagreements() -> list[str]:
    """How the record and the store disagree: each session one holds and the other
    doesn't, in words. Empty when they agree."""
    record_keys = {_record_key(entry) for entry in read_record()["sessions"]}
    store_keys = set(store_sessions())
    out = [f"the record names {h} {i}, which the store doesn't hold"
           for h, i in sorted(record_keys - store_keys)]
    out += [f"the store holds {h} {i}, which the record doesn't name"
            for h, i in sorted(store_keys - record_keys)]
    return out


def unreadable_files() -> list[str]:
    """Each stored file (or the database) that can't be opened, as a path under the
    store."""
    out = []
    for entry in store_sessions().values():
        for rel in entry["files"]:
            path = uploads_dir() / rel
            try:
                with open(path, "rb"):
                    pass
            except OSError:
                out.append(rel)
    return sorted(set(out))


__all__ = ["upload_files", "uploads", "remove_upload", "UploadResult", "MemberResult",
           "SessionResult", "StoredSession", "OUTCOMES", "ADDED", "UPDATED", "UNCHANGED",
           "KEPT", "HERE", "REFUSED", "record_path", "lock_path", "read_record",
           "store_sessions", "disagreements", "unreadable_files", "opencode_rows",
           "bad_name", "held", "MAX_MEMBERS", "MAX_NAME_CHARS", "KEPT_UPLOADS",
           "UPLOADED", "UNFINISHED", "trimmed", "write_record", "state_dir"]
