"""Read Pi's session files: the listing, the head, the branch along the leaf, the records.

**Files.** Pi writes one JSONL file per session, named `<time>_<session id>.jsonl`; a file
whose name does not have that shape is not Pi's, and `session_id_of` reads the id from a
name that does. Pi keeps them in one of two layouts. With no session folder set, in its
agent dir's `sessions` folder, under a folder named for the session's working directory:
`<agent dir>/sessions/--<cwd>--/<time>_<session id>.jsonl`. That folder name is the
directory with its leading separator removed and every `/`, `\\` and `:` made `-`
(`cwd_dir_name`), so a Windows directory `C:\\work` is `--C--work--`. With a session folder
set (Pi's session-dir flag, else `PI_CODING_AGENT_SESSION_DIR`, else the `sessionDir` key
of Pi's settings), flat in that folder, with no working directory's folder. Listing them is
sessions' walker's, in both layouts, as it is for every harness; this module reads a file
it is handed, wherever it lies.

**The head.** Line 1 is the session header: `{"type": "session", "version": 3, "id",
"timestamp", "cwd"}`, with `parentSession`, the absolute path of the file it was forked or
cloned from, when it has one. `head` reads it. Version 3 is the format Pi writes; Pi reads
versions 1 and 2 by migrating them as it loads (version 1 has no `id` and `parentId`, so
each entry's parent is the one before it; version 2 calls a custom message's role
`hookMessage`), and so does this reader. A file whose line 1 is no header, or whose
version is newer than 3, is unreadable, and `Head.unreadable` says why.

**The tree.** Every entry after the header has an `id` and a `parentId`, so a file holds a
tree. The leaf is the file's last entry; the conversation is the leaf's branch, the
entries from the root to it (`branch`). `conversation` reads a file's branch as records.
`Mapper` maps every line of a file, in file order, whether on the branch or not.

**Records.** Each `message` entry maps by its role: a user message to a `user` message, an
assistant message to its reasoning, text and tool calls and then one `Request`, a tool
result to a `ToolResult`, a system message (the prompt and its tools) to a `system`
message. A custom message (the `custom` role, and a `custom_message` entry), which an
extension adds to the model's context, is a `user` message with `injected` true and the
extension's `customType` as its `origin`. A `usage` entry (Pi's cache warming among them)
is a `Request` of its own, as is a compaction or branch summary that names its usage. A
`compaction` entry is a `compaction` marker and its summary, `model_change` a `settings`
marker, `session_info` a `title` marker. Any other entry is `other`.

A request's `request_id` is the provider's response id, else `<entry id>@<entry time>`;
neither changes when Pi copies the entry into a fork. `model` and `provider` are the
assistant message's; `response_model` is the model the provider named, where it named one.
`input_tokens` is the whole prompt (Pi's `input`, `cacheRead` and `cacheWrite`), and
`cost_usd` Pi's own `cost.total`. The request's API (`anthropic-messages`,
`openai-responses`, ...) is in its `extra` under `api`, read by `request_api`.

**Forks and carried entries.** A fork's file starts with a copy of its parent's entries,
verbatim (their ids, times and response ids kept), under a new header whose time is the
fork's. In a file whose header names `parentSession`, every record mapped from an entry
written before the header's time is carried from the parent: its `extra` holds `carried`,
`{"parentSession": <the parent's file>}`, read by `is_carried`. A caller that counts what a
session spent leaves carried requests out, as it does Claude's `forkedFrom` lines. A `fork`
marker, naming the parent, stands before the first entry of the fork's own that follows a
carried entry in the same read: a whole read shows it where the copy ends, and a read
resumed past the copy shows none. A `Mapper` whose read starts past line 1 reads the head
from the file's `path` when it is not handed one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any, BinaryIO

from .shape import (BAD_STRUCTURE, NOT_OBJECT, UNDECODABLE, UNKNOWN, Malformed, Marker,
                    Message, Other, Record, Request, ToolCall, ToolResult, tool_summary)

PI = "pi"
#: The Pi versions this reader was checked against.
CHECKED_VERSIONS = ("1.9.0",)
#: The session format version Pi writes; older ones are migrated as Pi migrates them.
SESSION_VERSION = 3
#: A session file's name: Pi's file time (`:` and `.` made `-`) and the session id.
FILE_RE = re.compile(r"^(?P<time>\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-\d{3}Z)_"
                     r"(?P<id>[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\.jsonl$")
#: The most bytes `head` reads for line 1.
HEAD_BYTES = 65536
#: Why a file is unreadable (`Head.unreadable`).
NO_HEADER = "no-header"
NEWER_VERSION = "newer-version"

_KNOWN_OTHER = frozenset({"thinking_level_change", "context_edit", "custom", "label",
                          "branch_summary"})


# --- names and the listing ----------------------------------------------------------------

def cwd_dir_name(cwd: str) -> str:
    """The folder Pi keeps a working directory's sessions in, under its sessions root."""
    trimmed = cwd[1:] if cwd[:1] in ("/", "\\") else cwd
    return "--" + re.sub(r"[/\\:]", "-", trimmed) + "--"


def session_id_of(path: str | PurePath) -> str | None:
    """The session id a Pi session file's name carries, or None for a name not Pi's."""
    found = FILE_RE.match(PurePath(path).name)
    return found.group("id") if found else None


@dataclass(frozen=True)
class SessionFile:
    """One listed session file: its path, its session id and its working directory's
    folder name."""

    path: Path
    session_id: str
    cwd_dir: str


def files(root: str | Path) -> Iterator[SessionFile]:
    """Every session file under a sessions root, by folder and then by name (so oldest
    first in each folder). A folder that is not a working directory's (`--...--`), or a
    file whose name is not Pi's, is passed by. Raises OSError when the root, or a folder
    in it, cannot be listed."""
    root = Path(root)
    for cwd_dir in sorted(root.iterdir(), key=lambda p: p.name):
        name = cwd_dir.name
        if not (len(name) >= 4 and name.startswith("--") and name.endswith("--")
                and cwd_dir.is_dir()):
            continue
        for path in sorted(cwd_dir.iterdir(), key=lambda p: p.name):
            session_id = session_id_of(path)
            if session_id is not None and path.is_file():
                yield SessionFile(path, session_id, name)


# --- the head -----------------------------------------------------------------------------

def parse_time(value: Any) -> float | None:
    """An entry's ISO 8601 time as epoch seconds, None for anything else."""
    from .claude import parse_timestamp

    return parse_timestamp(value)


@dataclass(frozen=True)
class Head:
    """A session file's header facts.

    `version` is the header's format version (1 when it writes none, as version 1 did not),
    `session_id`, `cwd` and `started` (epoch seconds) its own, `parent_session` the path
    of the file this one was forked from (None when it names none) and `parent` that file's
    session id. A fact the header does not hold is `UNKNOWN`. `unreadable` is None, or why
    the file can't be read (`NO_HEADER`, `NEWER_VERSION`)."""

    version: Any = UNKNOWN
    session_id: Any = UNKNOWN
    cwd: Any = UNKNOWN
    started: Any = UNKNOWN
    parent_session: str | None = None
    parent: str | None = None
    unreadable: str | None = None

    @property
    def is_fork(self) -> bool:
        return self.parent_session is not None


def head_of(entry: Any) -> Head:
    """The head a decoded line 1 gives."""
    if not isinstance(entry, dict) or entry.get("type") != "session":
        return Head(unreadable=NO_HEADER)
    version = entry.get("version", 1)
    if not isinstance(version, int) or isinstance(version, bool):
        return Head(unreadable=NO_HEADER)
    started = parse_time(entry.get("timestamp"))
    parent_session = entry.get("parentSession")
    if not isinstance(parent_session, str) or not parent_session:
        parent_session = None
    return Head(version=version,
                session_id=entry["id"] if isinstance(entry.get("id"), str) else UNKNOWN,
                cwd=entry["cwd"] if isinstance(entry.get("cwd"), str) else UNKNOWN,
                started=UNKNOWN if started is None else started,
                parent_session=parent_session,
                parent=(session_id_of(parent_session.replace("\\", "/"))
                        if parent_session else None),
                unreadable=NEWER_VERSION if version > SESSION_VERSION else None)


def parse_line(data: bytes) -> Any:
    """A line decoded, or None when it isn't JSON."""
    try:
        return json.loads(data)
    except (UnicodeDecodeError, ValueError):
        return None


def head(handle: BinaryIO, end: int | None = None) -> Head:
    """The head of the file open on `handle`, from its line 1 (up to `end` bytes, and at
    most `HEAD_BYTES`)."""
    handle.seek(0)
    limit = HEAD_BYTES if end is None else min(end, HEAD_BYTES)
    data = handle.readline(limit)
    return head_of(parse_line(data)) if data.strip() else Head(unreadable=NO_HEADER)


# --- the tree -----------------------------------------------------------------------------

def migrated(entries: list[Any], version: int) -> list[Any]:
    """A file's entries after line 1, as Pi migrates them to version 3: a version 1 file's
    entries each get an id and the one before as their parent; a version 2 file's
    `hookMessage` role is `custom`. Entries that are no objects are kept as they are."""
    out: list[Any] = []
    previous: str | None = None
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            out.append(entry)
            continue
        entry = dict(entry)
        if version < 2:
            entry["id"] = f"v1-{number}"
            entry["parentId"] = previous
            previous = entry["id"]
        message = entry.get("message")
        if (version < 3 and isinstance(message, dict)
                and message.get("role") == "hookMessage"):
            entry["message"] = {**message, "role": "custom"}
        out.append(entry)
    return out


def branch(entries: list[Any]) -> list[Any]:
    """The leaf's branch of a file's entries after line 1: from the root to the leaf, the
    file's last entry, by each entry's `parentId`. A parent the file doesn't hold, or a
    loop, ends the walk there."""
    by_id = {entry["id"]: entry for entry in entries
             if isinstance(entry, dict) and isinstance(entry.get("id"), str)}
    leaf = next((entry for entry in reversed(entries)
                 if isinstance(entry, dict) and isinstance(entry.get("id"), str)), None)
    path: list[Any] = []
    seen: set[str] = set()
    while leaf is not None and leaf["id"] not in seen:
        seen.add(leaf["id"])
        path.append(leaf)
        parent = leaf.get("parentId")
        leaf = by_id.get(parent) if isinstance(parent, str) else None
    path.reverse()
    return path


def conversation(path: str | Path, *, session_id: str | None = None,
                 keep_raw: bool = False) -> tuple[Head, list[Record]]:
    """A session file's head and the records of its leaf's branch, in order. Each record's
    `at` is its entry's own line. Raises OSError when the file can't be read."""
    data = Path(path).read_bytes()
    lines: list[tuple[int, int, bytes]] = []
    offset = 0
    for number, raw in enumerate(data.split(b"\n"), start=1):
        if raw.strip():
            lines.append((number, offset, raw))
        offset += len(raw) + 1
    if not lines or lines[0][0] != 1:
        return Head(unreadable=NO_HEADER), []
    found = head_of(parse_line(lines[0][2]))
    if found.unreadable is not None:
        return found, []
    decoded = [parse_line(raw) for _, _, raw in lines[1:]]
    entries = migrated(decoded, found.version)
    where = {id(entry): (number, start) for entry, (number, start, _)
             in zip(entries, lines[1:], strict=True)}
    mapper = Mapper(session_id=session_id if session_id is not None
                    else session_id_of(path), keep_raw=keep_raw, head=found)
    out: list[Record] = []
    for entry in branch(entries):
        number, start = where[id(entry)]
        out.extend(mapper.map_entry(entry, line=number, offset=start))
    return found, out


# --- the records --------------------------------------------------------------------------

def request_api(record: Record) -> Any:
    """The API a Pi request was sent through, `UNKNOWN` when the record doesn't say."""
    api = record.extra.get("api") if isinstance(record.extra, Mapping) else None
    return api if isinstance(api, str) else UNKNOWN


def is_carried(record: Record) -> bool:
    """Whether a Pi record was mapped from an entry a fork copied from its parent."""
    return (record.harness == PI and isinstance(record.extra, Mapping)
            and isinstance(record.extra.get("carried"), Mapping))


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(block.get("text", "")) for block in content
                         if isinstance(block, dict) and block.get("type") == "text")
    return ""


def _kinds(content: Any) -> tuple[str, ...]:
    if isinstance(content, str):
        return ("text",)
    if isinstance(content, list):
        return tuple(str(block.get("type")) for block in content if isinstance(block, dict))
    return ()


def _count(usage: Mapping[str, Any], key: str) -> Any:
    value = usage.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else UNKNOWN


def _usage_fields(usage: Any) -> dict[str, Any]:
    """A request's token and cost fields from Pi's `usage` object."""
    if not isinstance(usage, dict):
        return {}
    fresh, read, written = (_count(usage, "input"), _count(usage, "cacheRead"),
                            _count(usage, "cacheWrite"))
    one_hour = _count(usage, "cacheWrite1h")
    cost = usage.get("cost")
    total = cost.get("total") if isinstance(cost, dict) else None
    return {
        "input_tokens": (fresh + read + written
                         if UNKNOWN not in (fresh, read, written) else UNKNOWN),
        "cache_read_input_tokens": read,
        "cache_creation_input_tokens": written,
        "cache_creation_1h_input_tokens": (min(one_hour, written)
                                           if UNKNOWN not in (one_hour, written)
                                           else UNKNOWN),
        "cache_creation_5m_input_tokens": (written - min(one_hour, written)
                                           if UNKNOWN not in (one_hour, written)
                                           else UNKNOWN),
        "output_tokens": _count(usage, "output"),
        "reasoning_output_tokens": _count(usage, "reasoning"),
        "cost_usd": (total if isinstance(total, (int, float))
                     and not isinstance(total, bool) else UNKNOWN),
    }


def _key(entry: dict, response_id: Any = None) -> str:
    if isinstance(response_id, str) and response_id:
        return response_id
    # The key holds the entry's time as Pi wrote it; it is never shown.
    return f"{entry.get('id')}@{entry.get('timestamp')}"  # noqa: MX7 -- a stored key


class Mapper:
    """Maps a Pi session file's lines into sessions' shared shape, line by line.

    Line 1, the header, gives the head the rest is read against (which entries a fork
    carried). A read that starts past line 1 hands the head in as `head`, or the file's
    `path`, from which the mapper reads it when its first line is past line 1. The fork
    marker stands before the first entry of the fork's own that follows a carried one in
    the same read, so a read that starts past the copy shows none; an entry without a
    readable time is neither carried nor the fork's own for the marker. A turn is keyed by
    the id of the user or custom message that began it, so `turn_id` is that id on every
    record after it and `UNKNOWN` before the first one this mapper meets."""

    def __init__(self, *, session_id: str | None, agent_id: str | None = None,
                 keep_raw: bool = False, head: Head | None = None,
                 path: str | Path | None = None, **_: Any):
        self.session_id = session_id
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self.head = head
        self.path = path
        self.turn_id: Any = UNKNOWN
        self.closed: tuple[str, ...] = ()
        self._after_carried = False
        self._fork_marked = False

    @property
    def held(self) -> bool:
        return False

    def feed(self, data: bytes, *, line: int, offset: int,
             unterminated: bool = False) -> list[Record]:
        at = {"line": line, "offset": offset}
        entry = parse_line(data)
        if entry is None:
            return [self._malformed(at, data, unterminated=unterminated, why=UNDECODABLE)]
        if not isinstance(entry, dict):
            return [self._malformed(at, data, unterminated=unterminated, why=NOT_OBJECT)]
        if self.head is None and line > 1 and self.path is not None:
            self.head = self._read_head()
        if entry.get("type") == "session":
            found = head_of(entry)
            if line == 1 or self.head is None:
                self.head = found
            if found.unreadable is not None:
                return [self._malformed(at, data, unterminated=unterminated, why=BAD_STRUCTURE)]
            return [Other(**self._common(entry, at, "session"), recognised=True)]
        version = self.head.version if self.head is not None else SESSION_VERSION
        if isinstance(version, int) and version < 3:
            entry = migrated([entry], 2)[0]
            if version < 2 and "id" not in entry:
                entry["id"] = f"v1-{line - 1}"
        return self.map_entry(entry, line=line, offset=offset, unterminated=unterminated)

    def finish(self) -> list[Record]:
        return []

    def _read_head(self) -> Head:
        try:
            with open(self.path, "rb") as fh:
                return head(fh)
        except OSError:
            return Head(unreadable=NO_HEADER)

    # -- one entry -------------------------------------------------------------------------

    def map_entry(self, entry: dict, *, line: int, offset: int,
                  unterminated: bool = False) -> list[Record]:
        """One decoded entry after line 1 as records, the fork marker first when it is the
        fork's own and this mapper has mapped a carried entry and no marker yet. An entry
        without a readable time neither sets nor takes the marker."""
        at = {"line": line, "offset": offset}
        if not isinstance(entry, dict):
            return [self._malformed(at, entry, unterminated=unterminated, why=NOT_OBJECT)]
        kind = entry.get("type")
        if not isinstance(kind, str):
            return [self._malformed(at, entry, unterminated=unterminated, why=BAD_STRUCTURE)]
        records = self._map(entry, kind, at, unterminated=unterminated)
        if parse_time(entry.get("timestamp")) is None:
            return records
        if self._carried(entry):
            self._after_carried = True
            return records
        if self._after_carried and not self._fork_marked:
            self._fork_marked = True
            common = self._common(entry, at, "fork")
            records = [Marker(**common, marker="fork",
                              fields={"parent": self.head.parent,
                                      "parent_session": self.head.parent_session}),
                       *records]
        return records

    def _carried(self, entry: dict) -> bool:
        head = self.head
        if head is None or not head.is_fork or head.started is UNKNOWN:
            return False
        stamp = parse_time(entry.get("timestamp"))
        return stamp is not None and stamp < head.started

    def _common(self, entry: dict, at: dict, raw_kind: str) -> dict[str, Any]:
        stamp = parse_time(entry.get("timestamp"))
        extra = ({"carried": {"parentSession": self.head.parent_session}}
                 if self._carried(entry) else {})
        return dict(harness=PI, session_id=self.session_id, agent_id=self.agent_id,
                    at=at, time=UNKNOWN if stamp is None else stamp,
                    turn_id=self.turn_id, raw_kind=raw_kind, extra=extra,
                    raw=entry if self.keep_raw else None)

    def _malformed(self, at: dict, raw: Any, *, unterminated: bool, why: str) -> Malformed:
        return Malformed(harness=PI, session_id=self.session_id, agent_id=self.agent_id,
                         at=at, raw=raw, unterminated=unterminated, why=why)

    def _map(self, entry: dict, kind: str, at: dict, *, unterminated: bool) -> list[Record]:
        if kind == "message":
            message = entry.get("message")
            if not isinstance(message, dict) or not isinstance(message.get("role"), str):
                return [self._malformed(at, entry, unterminated=unterminated, why=BAD_STRUCTURE)]
            return self._message(entry, message, at)
        if kind == "custom_message":
            self.turn_id = entry.get("id", UNKNOWN)
            return [self._custom(entry, entry, at, "custom_message")]
        common = self._common(entry, at, kind)
        if kind == "usage":
            return [self._request(entry, common, model=entry.get("model"),
                                  provider=entry.get("provider"), usage=entry.get("usage"),
                                  extra={"kind": entry.get("kind")})]
        if kind == "compaction":
            records: list[Record] = [
                Marker(**common, marker="compaction",
                       fields={"pre_tokens": entry.get("tokensBefore", UNKNOWN)}),
                Message(**common, role="user", text=_text(entry.get("summary")),
                        content_kinds=("text",), injected=True, synthetic=True)]
            return records + self._summary_request(entry, common)
        if kind == "model_change":
            return [Marker(**common, marker="settings",
                           fields={"model": entry.get("modelId", UNKNOWN),
                                   "provider": entry.get("provider", UNKNOWN)})]
        if kind == "session_info":
            return [Marker(**common, marker="title",
                           fields={"title": entry.get("name", UNKNOWN),
                                   "source": "session_info"})]
        others: list[Record] = [Other(**common, recognised=kind in _KNOWN_OTHER)]
        return others + (self._summary_request(entry, common)
                         if kind == "branch_summary" else [])

    def _message(self, entry: dict, message: dict, at: dict) -> list[Record]:
        role = message["role"]
        content = message.get("content")
        if role in ("user", "custom", "hookMessage"):
            self.turn_id = entry.get("id", UNKNOWN)
        common = self._common(entry, at, f"message/{role}")
        if role == "user":
            return [Message(**common, role="user", text=_text(content),
                            content_kinds=_kinds(content), injected=False)]
        if role in ("custom", "hookMessage"):
            return [self._custom(entry, message, at, f"message/{role}")]
        if role == "system":
            sections = message.get("sections")
            pieces = [_text(content)]
            if isinstance(sections, dict):
                pieces += [value for value in sections.values() if isinstance(value, str)]
            return [Message(**common, role="system",
                            text="\n".join(piece for piece in pieces if piece),
                            content_kinds=_kinds(content), injected=True)]
        if role == "toolResult":
            output = _text(content)
            return [ToolResult(**common, call_id=message.get("toolCallId", UNKNOWN),
                               output=output, size_bytes=len(output.encode("utf-8")),
                               is_error=message.get("isError", UNKNOWN))]
        if role == "assistant":
            return self._assistant(entry, message, common)
        if role == "bashExecution":
            command = message.get("command")
            output = message.get("output")
            text = "\n".join(part for part in (
                f"$ {command}" if isinstance(command, str) else "",
                output if isinstance(output, str) else "") if part)
            return [Message(**common, role="user", text=text,
                            content_kinds=("bashExecution",), injected=UNKNOWN)]
        return [Other(**common, recognised=False)]

    def _custom(self, entry: dict, source: dict, at: dict, raw_kind: str) -> Message:
        common = self._common(entry, at, raw_kind)
        content = source.get("content")
        flags = {"display": source["display"]} if "display" in source else {}
        return Message(**common, role="user", text=_text(content),
                       content_kinds=_kinds(content), flags=flags,
                       origin=source.get("customType", UNKNOWN), injected=True)

    def _assistant(self, entry: dict, message: dict, common: dict) -> list[Record]:
        content = message.get("content") if isinstance(message.get("content"), list) else []
        out: list[Record] = []
        thinking = "\n".join(str(block.get("thinking", "")) for block in content
                             if isinstance(block, dict) and block.get("type") == "thinking")
        if thinking:
            out.append(Message(**common, role="assistant", text=thinking, reasoning=True,
                               content_kinds=("thinking",), injected=False))
        text = _text(content)
        if text:
            out.append(Message(**common, role="assistant", text=text,
                               content_kinds=_kinds(content), injected=False))
        for block in content:
            if isinstance(block, dict) and block.get("type") == "toolCall":
                name = block.get("name", UNKNOWN)
                arguments = block.get("arguments")
                out.append(ToolCall(**common, call_id=block.get("id", UNKNOWN), name=name,
                                    input=arguments, summary=tool_summary(name, arguments)))
        response_model = message.get("responseModel")
        out.append(self._request(
            entry, common, model=message.get("model"), provider=message.get("provider"),
            usage=message.get("usage"), response_id=message.get("responseId"),
            response_model=response_model if isinstance(response_model, str) else UNKNOWN,
            start=message.get("timestamp"),
            extra={"api": message.get("api"), "stopReason": message.get("stopReason")}))
        return out

    def _summary_request(self, entry: dict, common: dict) -> list[Record]:
        usage = entry.get("usage")
        if not isinstance(usage, dict):
            return []
        return [self._request(entry, common, model=UNKNOWN, provider=UNKNOWN, usage=usage)]

    def _request(self, entry: dict, common: dict, *, model: Any, provider: Any, usage: Any,
                 response_id: Any = None, response_model: Any = UNKNOWN,
                 start: Any = None, extra: Mapping[str, Any] | None = None) -> Request:
        own = {key: value for key, value in (extra or {}).items() if value is not None}
        return Request(
            **{**common, "extra": {**own, **common["extra"]}},
            request_id=_key(entry, response_id),
            model=model if isinstance(model, str) else UNKNOWN,
            response_model=response_model,
            provider=provider if isinstance(provider, str) else UNKNOWN,
            start_time=(start / 1000 if isinstance(start, (int, float))
                        and not isinstance(start, bool) else UNKNOWN),
            **_usage_fields(usage))


__all__ = ["PI", "CHECKED_VERSIONS", "SESSION_VERSION", "FILE_RE", "HEAD_BYTES",
           "NO_HEADER", "NEWER_VERSION", "cwd_dir_name", "session_id_of", "SessionFile",
           "files", "parse_time", "Head", "head_of", "parse_line", "head", "migrated",
           "branch", "conversation", "request_api", "is_carried", "Mapper"]
