"""Map Antigravity's transcript records into sessions' shared shape.

A record's `type` says how it maps:

* `USER_INPUT` is a user message whose text is what the person asked (`request_text`).
  The store doesn't say who typed it, so `injected` is unknown.
* `PLANNER_RESPONSE` is, in this order, its `thinking` as a thought, its `content` as an
  assistant message, each of its `tool_calls` as a tool call, and one request with its
  model and tokens. The request comes last, so a response's calls stand between the
  request before it and its own. A response whose model or token counts can't be read
  gives a malformed record in the request's place.
* `GENERIC` is a tool result whose output is its `content`. Whether the tool failed is
  unknown: the store's `status` isn't known to say so.

The store gives a tool output no call id, but the output of a response's i-th call (from
0) is the record i + 1 steps after the response. So the id of that call is
`step:<response's step + 1 + i>` (`step_id`), and the id of an output is `step:<its own
step>`: each is made from its own line alone. An entry of
`tool_calls` that isn't an object keeps its place, as a call with no known name. Without
a step number the ids are unknown.

A `USER_INPUT` or `GENERIC` whose `content` is neither text nor missing isn't recognised.
Such a one, and every record of another type, is kept as an `unmapped` record (`shape.Unmapped`) that
shows no content, tool input or tool output:

* `raw_kind` is the record's `type`.
* `keys` are its top-level key names, and an object's key names one level down as
  `key.name`, at most `TOP_KEYS_MAX` for the record and `KEYS_MAX` for an
  object in it. A key name that isn't a plain field
  name (a path) is left out, and an object holding a key that isn't a field name
  starting with a lowercase letter (a path, an environment variable's name) is taken for
  a map and gives no names below it.
* `meta` holds the value of each top-level metadata key: `status`, `step_index`, `id`, a
  key ending in `_at`, `_id` or `Id`, or one holding `conversation` (case-blind), when
  the value is a number, a boolean, null or one word of at most `WORD_MAX_CHARS`
  characters. Any other key gives its name alone, and no value below the top level
  shows: `names` lists a nested object's key names only, and `metadata` gives no
  nested value, so a nested link such as metadata.parentConversationId shows as
  that key name in `keys` and gives no entry in `meta`.

On a whole forward read (the mapper is handed the transcript's `path`), `finish` also
lists the conversation's subagent tracking files by `tracking_links`, the one rule the
turn end (`moxi_sessions.turnend`) also reads: the regular files directly in
`<conversation folder>/.system_generated/subagents/` whose name ends in `.json`
(case-blind), in name order. A file's presence is the link and its stem is the child's
conversation id, when the stem is 1 to 64 characters of ASCII letters, digits, `-` and
`_` only; no tracking file's content is read. Each link is one `unmapped` record, its
`linked` naming the file relative to the conversation's folder and its `meta` holding
the child's id as `childConversationId`. An entry that isn't a link (a symlink, a
folder or other non-file named `*.json`, a stem that isn't id-shaped, or a regular
`*.json.*` atomic-write temp) is one such record with its name and no id. Any other
entry is ignored. At most
`TRACKING_FILES_MAX` of these records are given, in order; a record of type
`TRACKING_SKIPPED` counts the rest (`meta` `files`), and that cap is only on what
this read gives, never on `tracking_links` itself. When the folder is missing or
holds no entry the read gives, a record of type `TRACKING_NONE` says so.
"""

from __future__ import annotations

import json
import math
import re
import stat
from pathlib import Path
from typing import Any

from .claude import parse_timestamp
from .shape import (BAD_STRUCTURE, NOT_OBJECT, UNDECODABLE, UNKNOWN, Malformed, Message,
                    Request, ToolCall, ToolResult, Unmapped, tool_summary)

#: The most key names a record gives, and an object in it.
TOP_KEYS_MAX = 64
KEYS_MAX = 20
#: The longest one-word value a metadata key shows.
WORD_MAX_CHARS = 64
#: The most subagent tracking records a whole forward read gives; the turn end's
#: listing through `tracking_links` has no cap.
TRACKING_FILES_MAX = 64
#: The record types `finish` gives for the tracking files it found none of, or left out.
TRACKING_NONE = "subagent_tracking_none"
TRACKING_SKIPPED = "subagent_tracking_skipped"

#: The tags Antigravity puts around what the person asked, in a user record's content.
_REQUEST_OPEN = "<USER_REQUEST>"
_REQUEST_CLOSE = "</USER_REQUEST>"

_FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_INNER_NAME = re.compile(r"[a-z][A-Za-z0-9_]{0,63}")
_META_NAMES = frozenset({"status", "step_index", "id"})


class Mapper:
    """Map one Antigravity transcript record at a time. With `path`, the transcript's
    own, `finish` reads the conversation's subagent tracking files."""

    def __init__(self, *, session_id: str | None, agent_id: str | None = None,
                 keep_raw: bool = False, path: str | Path | None = None, **_: Any):
        self.session_id = session_id
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self.path = path
        self.closed: tuple[str, ...] = ()

    @property
    def held(self) -> bool:
        return False

    def feed(self, data: bytes, *, line: int, offset: int,
             unterminated: bool = False) -> list[Any]:
        return self.feed_line(data, line, offset, unterminated)

    def feed_line(self, data: bytes, line: int, offset: int,
                  unterminated: bool) -> list[Any]:  # noqa: FBT001 -- reader line state
        at = {"line": line, "offset": offset}
        try:
            entry = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=UNDECODABLE)]
        if not isinstance(entry, dict):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=NOT_OBJECT)]
        kind = entry.get("type")
        if not isinstance(kind, str):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at,
                              raw=entry if self.keep_raw else data,
                              unterminated=unterminated, why=BAD_STRUCTURE)]
        common = dict(harness="antigravity", session_id=self.session_id,
                      agent_id=self.agent_id, at=at,
                      time=parse_timestamp(entry.get("created_at")) or UNKNOWN,
                      turn_id=entry.get("step_index", UNKNOWN), raw_kind=kind,
                      raw=entry if self.keep_raw else None)
        content = _content(entry)
        if kind == "USER_INPUT" and content is not None:
            return [Message(**common, role="user", text=request_text(content),
                            injected=UNKNOWN)]
        if kind == "GENERIC" and content is not None:
            return [ToolResult(**common, call_id=step_id(entry.get("step_index")),
                               output=content,
                               size_bytes=len(content.encode("utf-8", "surrogatepass")))]
        if kind != "PLANNER_RESPONSE":
            return [Unmapped(**common, keys=names(entry), meta=metadata(entry))]
        return [*_said(entry, common), *_calls(entry, common),
                self._request(entry, common, data, unterminated=unterminated)]

    def _request(self, entry: dict[str, Any], common: dict[str, Any], data: bytes, *,
                 unterminated: bool) -> Request | Malformed:
        """The model request of a planner response, Malformed when its model or its token
        counts can't be read."""
        at = common["at"]
        line = at["line"]
        model = entry.get("model")
        fresh = entry.get("input_tokens")
        cache_read = (entry["cache_read_tokens"]
                      if "cache_read_tokens" in entry else UNKNOWN)
        if (not isinstance(model, str) or not _count(fresh)
                or (cache_read is not UNKNOWN and not _count(cache_read))):
            return Malformed(harness="antigravity", session_id=self.session_id,
                             agent_id=self.agent_id, at=at,
                             raw=entry if self.keep_raw else data,
                             unterminated=unterminated, why=BAD_STRUCTURE)
        output = entry.get("output_tokens", UNKNOWN)
        request_id = f"planner:{entry.get('step_index', line)}:{line}"
        return Request(**common, request_id=request_id, model=model, response_model=model,
                       provider="google", input_tokens=(fresh + cache_read
                                                        if cache_read is not UNKNOWN
                                                        else fresh),
                       cache_read_input_tokens=cache_read,
                       cache_creation_input_tokens=UNKNOWN, output_tokens=output,
                       reasoning_output_tokens=UNKNOWN)

    def finish(self) -> list[Any]:
        if self.path is None:
            return []
        session_dir = conversation_dir(Path(self.path))
        if session_dir is None:
            return []
        found = tracking_links(session_dir)
        out: list[Any] = []
        for entry in found.entries[:TRACKING_FILES_MAX]:
            meta = ({"childConversationId": entry.child_id}
                    if entry.child_id is not None else {})
            out.append(Unmapped(harness="antigravity", session_id=self.session_id,
                                agent_id=self.agent_id, linked=entry.linked, meta=meta))
        skipped = len(found.entries) - min(len(found.entries), TRACKING_FILES_MAX)
        if skipped:
            out.append(self._note(TRACKING_SKIPPED, {"files": skipped}))
        if not found.entries:
            out.append(self._note(TRACKING_NONE, {}))
        return out

    def _note(self, kind: str, meta: dict[str, Any]) -> Unmapped:
        return Unmapped(harness="antigravity", session_id=self.session_id,
                        agent_id=self.agent_id, raw_kind=kind, meta=meta)


class TrackingLink:
    """One entry of a conversation's subagents folder that the tracking rule looks at:
    its name, its `linked` form relative to the conversation's folder, and its child's
    conversation id, or None when the entry isn't a link."""

    def __init__(self, name: str, linked: str, child_id: str | None):
        self.name = name
        self.linked = linked
        self.child_id = child_id


class Tracking:
    """A conversation's tracking links, in name order: every `entries` entry the rule
    looks at, the `links` among them that name a child, and the `holds` among them that
    aren't links. `files` is the links' `linked` forms. `unreadable` says why the folder
    could not be listed, None when it was listed or isn't there."""

    def __init__(self, entries: list[TrackingLink], unreadable: str | None = None):
        self.entries = entries
        self.unreadable = unreadable
        self.links = [entry for entry in entries if entry.child_id is not None]
        self.holds = [entry for entry in entries if entry.child_id is None]
        self.files = [entry.linked for entry in self.links]


def conversation_dir(transcript: Path) -> Path | None:
    """The conversation's own folder (`brain/<id>`) from its transcript's path
    (`brain/<id>/.system_generated/logs/transcript.jsonl`), None for a path not laid out
    so."""
    parts = transcript.parts
    if len(parts) < 5 or parts[-3:-1] != (".system_generated", "logs"):
        return None
    return transcript.parents[2]


_ID_SHAPED = re.compile(r"[A-Za-z0-9_-]{1,64}")


def _is_regular(path: Path) -> bool:
    """Whether `path` itself, no link followed, is a regular file; one that has gone is
    none. Raises the OSError of a path that can't be looked at, which `Path.is_file` and
    `Path.is_symlink` answer False for from Python 3.13."""
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def tracking_links(session_dir: Path) -> Tracking:
    """A conversation's tracking links, by the rule the module docstring gives; a
    folder that is missing or can't be listed has none, and one that can't be listed
    says why in `unreadable`. An entry that can't be looked at makes the folder
    unreadable the same way. No entry's content is read, and there is no cap: every
    entry is looked at."""
    subagents_dir = session_dir / ".system_generated" / "subagents"
    try:
        items = sorted(subagents_dir.iterdir(), key=lambda item: item.name)
    except (FileNotFoundError, NotADirectoryError):
        return Tracking([])
    except OSError as exc:
        return Tracking([], exc.strerror or str(exc))
    entries: list[TrackingLink] = []
    try:
        for item in items:
            name = item.name
            linked = f".system_generated/subagents/{name}"
            low = name.lower()
            if low.endswith(".json"):
                if not _is_regular(item):
                    entries.append(TrackingLink(name, linked, None))
                    continue
                stem = name[:-len(".json")]
                child_id = stem if _ID_SHAPED.fullmatch(stem) else None
                entries.append(TrackingLink(name, linked, child_id))
            elif ".json." in low:
                if _is_regular(item):
                    entries.append(TrackingLink(name, linked, None))
    except OSError as exc:
        return Tracking([], exc.strerror or str(exc))
    return Tracking(entries)


def tracking_files(session_dir: Path) -> Tracking:
    """A conversation's tracking links; the name the reader's first rule gave this
    listing, kept for its callers."""
    return tracking_links(session_dir)


def request_text(content: str) -> str:
    """What the person asked, from a user record's content: what its `USER_REQUEST` block
    holds, without the line breaks at its two ends. A block with no closing tag runs to
    the end of the content, several blocks are joined with an empty line between, and
    content with no such block is given whole."""
    at = content.find(_REQUEST_OPEN)
    if at < 0:
        return content
    blocks: list[str] = []
    while at >= 0:
        start = at + len(_REQUEST_OPEN)
        end = content.find(_REQUEST_CLOSE, start)
        if end < 0:
            blocks.append(content[start:])
            break
        blocks.append(content[start:end])
        at = content.find(_REQUEST_OPEN, end + len(_REQUEST_CLOSE))
    asked = (block.strip("\r\n") for block in blocks)
    return "\n\n".join(block for block in asked if block)


def step_id(step: Any, after: int = 0) -> Any:
    """The call id of the tool output `after` steps past `step`, unknown when `step` isn't
    a step number."""
    return f"step:{step + after}" if _count(step) else UNKNOWN


def _said(entry: dict[str, Any], common: dict[str, Any]) -> list[Message]:
    """A planner response's thought and its answer, each only when it has text."""
    thinking = entry.get("thinking")
    content = _content(entry)
    out: list[Message] = []
    if isinstance(thinking, str) and thinking:
        out.append(Message(**common, role="assistant", text=thinking, reasoning=True,
                           injected=False))
    if content:
        out.append(Message(**common, role="assistant", text=content, injected=False))
    return out


def _calls(entry: dict[str, Any], common: dict[str, Any]) -> list[ToolCall]:
    """A planner response's tool calls, each with the id its output has."""
    calls = entry.get("tool_calls")
    out: list[ToolCall] = []
    for place, call in enumerate(calls if isinstance(calls, list) else []):
        name: Any = UNKNOWN
        tool_input: Any = call
        if isinstance(call, dict):
            name = call.get("name", UNKNOWN)
            tool_input = call.get("args")
        out.append(ToolCall(**common, call_id=step_id(entry.get("step_index"), place + 1),
                            name=name, input=tool_input,
                            summary=tool_summary(name, tool_input)))
    return out


def _content(entry: dict[str, Any]) -> str | None:
    """A record's `content`: empty when it is missing or null, None when it isn't text."""
    content = entry.get("content")
    if content is None:
        return ""
    return content if isinstance(content, str) else None


def names(entry: dict[str, Any]) -> tuple[str, ...]:
    """A record's key names and its objects' key names one level down, names only, by
    the rule the module docstring gives."""
    out: list[str] = []
    for key, value in list(entry.items())[:TOP_KEYS_MAX]:
        if not _field_name(key):
            continue
        out.append(key)
        if isinstance(value, dict) and value and all(_inner_name(k) for k in value):
            out.extend(f"{key}.{name}" for name in list(value)[:KEYS_MAX])
    return tuple(out)


def metadata(entry: dict[str, Any]) -> dict[str, Any]:
    """The values of a record's top-level metadata keys that are one word or less;
    no nested value shows."""
    out: dict[str, Any] = {}
    for key, value in entry.items():
        if _field_name(key) and _meta_key(key) and _shown(value):
            out[key] = value
    return out


def _field_name(key: Any) -> bool:
    return isinstance(key, str) and _FIELD_NAME.fullmatch(key) is not None


def _inner_name(key: Any) -> bool:
    return isinstance(key, str) and _INNER_NAME.fullmatch(key) is not None


def _meta_key(key: str) -> bool:
    low = key.lower()
    return (low in _META_NAMES or low.endswith(("_at", "_id")) or key.endswith("Id")
            or "conversation" in low)


def _shown(value: Any) -> bool:
    if value is None or isinstance(value, (bool, int)):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return (isinstance(value, str) and 0 < len(value) <= WORD_MAX_CHARS
            and not any(char.isspace() for char in value))


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


__all__ = ["KEYS_MAX", "TOP_KEYS_MAX", "TRACKING_FILES_MAX",
           "TRACKING_NONE", "TRACKING_SKIPPED", "WORD_MAX_CHARS", "Mapper", "Tracking", "TrackingLink", "conversation_dir",
           "metadata", "names", "request_text", "step_id", "tracking_files", "tracking_links"]
