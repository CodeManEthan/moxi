"""The one shape: the record kinds every harness's session records map into.

Claude Code transcripts, Codex rollouts and OpenCode's database each map, line by line or
row by row, into the same eleven record kinds with the same field names. A mapping owns
which lines exist and what their fields say; which records count for anything is the
caller's.

Every record is a frozen dataclass carrying the common fields (`Record`) and its kind's
own. `kind` is a class attribute, so `record.kind` reads like a field and is written into
the JSON form like one.

**Unknown.** `UNKNOWN` is one sentinel, neither None nor 0. None means the harness wrote
a null, or wrote nothing where the field has a meaning; 0 means it wrote zero; `UNKNOWN`
means the harness did not say. `bool(UNKNOWN)` raises TypeError, so `x or 0` fails loudly
instead of turning unknown into zero, and so does arithmetic on it. A field a harness
never carries is unknown on every record of that harness.

**The shape version.** `SHAPE` is an integer written at the top of every JSON document
sessions writes (`{"shape": 1, ...}`). Adding a field or a kind keeps the number;
renaming or removing one, or changing what a field means, raises it. A reader treats an
unknown `kind` as `other` and ignores fields it does not know (`from_json` does both). The
shape version is separate from the Python interface number.

**Names.** Python attributes and JSON keys are the same snake_case names. Where the
OpenTelemetry GenAI conventions have an attribute, the name is its tail with dots made
underscores: `session_id` is `gen_ai.conversation.id`, `model` and `response_model` are
`gen_ai.request.model` and `gen_ai.response.model`, `provider` is `gen_ai.provider.name`,
`request_id` is `gen_ai.response.id`, the token counts are the `gen_ai.usage.*` names
(`input_tokens`, `output_tokens`, `cache_read_input_tokens`,
`cache_creation_input_tokens`, `reasoning_output_tokens`), and a tool's `name` and
`call_id` are `gen_ai.tool.name` and `gen_ai.tool.call.id`. The names were checked
against `OTEL_CONVENTIONS`. The conventions are experimental: a name they later change is
a shape version bump here, never a silent rename.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, fields
from typing import Any, ClassVar

#: The shape version. See the module docstring for when it changes.
SHAPE = 1

#: The OpenTelemetry semantic conventions release the field names were checked against.
#: The GenAI attributes are kept in their own conventions repository from that release
#: on, under the same names.
OTEL_CONVENTIONS = "1.41.0"

#: The harnesses, as `Record.harness` names them.
CHAT = "chat"
CLAUDE = "claude"
CODEX = "codex"
OPENCODE = "opencode"
GROK = "grok"
MUSE = "muse"
ANTIGRAVITY = "antigravity"
PI = "pi"
COPILOT = "copilot"
HARNESSES = (CLAUDE, CODEX, OPENCODE, MUSE, GROK, ANTIGRAVITY, PI, COPILOT, CHAT)


# --- unknown ----------------------------------------------------------------------------

class _Unknown:
    """The type of `UNKNOWN`. There is one instance; copying or pickling it gives it back."""

    _instance: ClassVar[_Unknown | None] = None
    __slots__ = ()

    def __new__(cls) -> _Unknown:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __bool__(self) -> bool:
        raise TypeError("UNKNOWN has no truth value: test it with `is UNKNOWN`")

    def __repr__(self) -> str:
        return "UNKNOWN"

    def __reduce__(self) -> str:
        return "UNKNOWN"

    def __copy__(self) -> _Unknown:
        return self

    def __deepcopy__(self, memo: dict) -> _Unknown:
        return self


#: The value of a field the harness did not say. Test it with `is UNKNOWN`.
UNKNOWN: Any = _Unknown()


def known(value: Any) -> bool:
    """True when `value` is anything but `UNKNOWN`, None and 0 included."""
    return value is not UNKNOWN


# --- the records ------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True, slots=True)
class Record:
    """What every record carries.

    * `harness`: one of `HARNESSES`.
    * `session_id`: the harness's own id: the Claude session id, the Codex thread id or the
      OpenCode session id. A Claude subagent's records carry their parent session's id.
    * `agent_id`: the subagent's id when the record comes from a subagent's file or child
      session, or from a Copilot helper's lines in its session's own file, else None.
    * `at`: where the record came from, `{"line": n, "offset": b}` in a file (1-based line,
      byte offset of the line's start) or `{"table": t, "id": id}` in OpenCode's
      database. Records from one line or row share it.
    * `time`: epoch seconds, or `UNKNOWN`.
    * `turn_id`: the harness's turn key (Claude's `promptId`, Codex's `turn_id`, OpenCode's
      user message id the assistant message answers), or `UNKNOWN`.
    * `raw_kind`: the harness's own kind for the line or row (`assistant`,
      `system/compact_boundary`, `event_msg/token_count`, `part/step-finish`).
    * `extra`: the source object's top-level keys the mapping does not name, as decoded.
      Treat it as read-only.
    * `raw`: the whole decoded line or row, only when the read asked for it; else None.
    """

    kind: ClassVar[str] = ""

    harness: str
    session_id: Any = UNKNOWN
    agent_id: str | None = None
    at: Mapping[str, Any] = field(default_factory=dict)
    time: Any = UNKNOWN
    turn_id: Any = UNKNOWN
    raw_kind: str = ""
    extra: Mapping[str, Any] = field(default_factory=dict)
    raw: Any = None


@dataclass(frozen=True, kw_only=True, slots=True)
class Request(Record):
    """One model request.

    `request_id` is the dedupe key and never changes between reads of the same request.
    `input_tokens` is the whole prompt, cache reads and writes included; `output_tokens`
    includes reasoning. `cache_creation_5m_input_tokens` and
    `cache_creation_1h_input_tokens` split the cache write by its lifetime where the
    harness says. `cost_usd` is the harness's own figure. `context_window` is set only
    when the harness wrote one. `final` is false while more of the request can still
    arrive in a later read.
    """

    kind: ClassVar[str] = "request"

    request_id: str = ""
    model: Any = UNKNOWN
    response_model: Any = UNKNOWN
    provider: Any = UNKNOWN
    input_tokens: Any = UNKNOWN
    cache_read_input_tokens: Any = UNKNOWN
    cache_creation_input_tokens: Any = UNKNOWN
    cache_creation_5m_input_tokens: Any = UNKNOWN
    cache_creation_1h_input_tokens: Any = UNKNOWN
    output_tokens: Any = UNKNOWN
    reasoning_output_tokens: Any = UNKNOWN
    service_tier: Any = UNKNOWN
    speed: Any = UNKNOWN
    cost_usd: Any = UNKNOWN
    context_window: Any = UNKNOWN
    start_time: Any = UNKNOWN
    sidechain: Any = UNKNOWN
    synthetic: Any = UNKNOWN
    final: bool = True


@dataclass(frozen=True, kw_only=True, slots=True)
class Message(Record):
    """A message, or a thinking or reasoning item (`reasoning` true).

    `role` is `user`, `assistant`, `system` or `developer`. `text` joins the text it held.
    `content_kinds` names the block or part types it held. `model` is a user message's
    requested model where the harness writes one. `flags` holds the harness's own
    booleans on the line, verbatim (`isMeta`, `isCompactSummary`, `isApiErrorMessage`,
    OpenCode's `summary`). `origin` is where the harness says the message came from.
    `origin_kind` is the kind the line's own `origin` object names, None when the line
    holds no such object; unknown on a harness that writes none (Codex, OpenCode). Unlike
    `origin`, it never falls back to another field.

    `sent` is when the person sent a user message, in epoch seconds, beside `time`, when
    its line was written: a prompt that waited while the agent worked can be written
    when it joined the turn, with `sent` when it was typed. None where the record
    doesn't say; `UNKNOWN` on any other role and on a harness that writes no such time.

    `injected` says whether something other than the person at the session's prompt
    submitted the message: the harness, a plugin, a channel, a peer session or a
    background task. It is read from the field the harness writes about where the message
    came from, never from the message's text. True when that field names such a
    submitter, or when the harness marks the message as one it composed or summarised
    itself; false when it names the person, or the message is the model's own; `UNKNOWN`
    when the harness writes no such field for the message, or a value sessions does not
    know. Where no source field is written, a fixed wrapper the harness puts around text
    it composed can make the message true, and nothing makes it false. Each harness's
    mapping keeps its own list of the values and wrappers it reads.
    """

    kind: ClassVar[str] = "message"

    role: Any = UNKNOWN
    text: str = ""
    reasoning: bool = False
    content_kinds: tuple[str, ...] = ()
    model: Any = UNKNOWN
    flags: Mapping[str, Any] = field(default_factory=dict)
    origin: Any = UNKNOWN
    origin_kind: Any = UNKNOWN
    synthetic: Any = UNKNOWN
    injected: Any = UNKNOWN
    sent: Any = UNKNOWN


@dataclass(frozen=True, kw_only=True, slots=True)
class ToolCall(Record):
    """A tool call: `call_id`, `name`, `input` as written, `server` (the MCP server when
    the harness names one, else None), `summary`, the name and its identifying
    argument on one line (`tool_summary`), and `context_tokens`, the size of the model
    call that made it where the harness writes one on the call's own line, else
    `UNKNOWN`. Only Grok Build writes it: its `totalTokens`, the call's input, cached
    tokens included, plus that call's output. It is a size, never a request: no token
    count or cost reads it."""

    kind: ClassVar[str] = "tool_call"

    call_id: Any = UNKNOWN
    name: Any = UNKNOWN
    input: Any = None
    server: str | None = None
    summary: str = ""
    context_tokens: Any = UNKNOWN


@dataclass(frozen=True, kw_only=True, slots=True)
class ToolResult(Record):
    """A tool's result: `call_id`, `output` (its text as written), `is_error`, and
    `size_bytes`, the UTF-8 size of `output`."""

    kind: ClassVar[str] = "tool_result"

    call_id: Any = UNKNOWN
    output: str = ""
    is_error: Any = UNKNOWN
    size_bytes: int = 0


#: The names a marker is given, and the fields each carries.
MARKERS: Mapping[str, tuple[str, ...]] = {
    "compaction": ("trigger", "pre_tokens"),
    "turn_start": ("model_context_window",),
    "turn_end": ("duration_ms", "input_tokens", "cache_read_input_tokens",
                 "cache_creation_input_tokens", "output_tokens",
                 "reasoning_output_tokens", "cost_usd", "model_calls", "stop_reason"),
    "turn_aborted": (),
    "rollback": (),
    "fork": ("parent", "parent_session"),
    "settings": ("model", "provider", "service_tier"),
    "title": ("title", "source"),
    "session_meta": ("history_mode", "originator", "cli_version", "source",
                     "model_provider", "context_window", "forked_from_id",
                     "unlisted_keys"),
}


@dataclass(frozen=True, kw_only=True, slots=True)
class Marker(Record):
    """A point in a session: `marker` names it, and its own fields are read as attributes
    (`m.trigger`, `m.duration_ms`).

    Each marker's fields differ, so they are held in `fields` and reached through the
    attribute; `MARKERS` lists the fields each marker name carries. A field the harness
    did not say is `UNKNOWN`. A name `fields` does not hold raises AttributeError.
    """

    kind: ClassVar[str] = "marker"

    marker: str = ""
    fields: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        own = {name: UNKNOWN for name in MARKERS.get(self.marker, ())}
        own.update(self.fields)
        object.__setattr__(self, "fields", own)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        try:
            return object.__getattribute__(self, "fields")[name]
        except KeyError:
            raise AttributeError(
                f"marker {self.marker!r} has no field {name!r}") from None


@dataclass(frozen=True, kw_only=True, slots=True)
class LimitWindow:
    """One window of a limits reading: `name` (the harness's key for it, such as
    `primary`), `used_percent`, `window_minutes` and `resets_at` (epoch seconds)."""

    name: str
    used_percent: Any = UNKNOWN
    window_minutes: Any = UNKNOWN
    resets_at: Any = UNKNOWN


@dataclass(frozen=True, kw_only=True, slots=True)
class Limits(Record):
    """One rate-limit reading: `observed_at` (epoch seconds), `source` (`rollout` or
    `app-server`), `limit_id`, `limit_name`, `plan_type`, `windows` in the order the
    harness wrote them, and `reached_type`. Everything else, credits included, rides in
    `extra`."""

    kind: ClassVar[str] = "limits"

    observed_at: Any = UNKNOWN
    source: Any = UNKNOWN
    limit_id: Any = UNKNOWN
    limit_name: Any = UNKNOWN
    plan_type: Any = UNKNOWN
    windows: tuple[LimitWindow, ...] = ()
    reached_type: Any = UNKNOWN


#: The values of `Malformed.why`.
UNDECODABLE = "undecodable"
NOT_OBJECT = "not_object"
BAD_STRUCTURE = "bad_structure"


@dataclass(frozen=True, kw_only=True, slots=True)
class Malformed(Record):
    """A line or row the mapping cannot read, yielded rather than dropped.

    `raw` holds its bytes (always, whatever the read asked for). `unterminated` is true
    for a file's last line written without its newline: the harness may still be writing
    it. `why` is `undecodable` (not JSON), `not_object` (JSON but not an object) or
    `bad_structure` (a kind the mapping recognises whose required structure is wrong). A
    line of a recognised kind that cannot be read is never `other`, so no caller reads
    it as nothing there.
    """

    kind: ClassVar[str] = "malformed"

    unterminated: bool = False
    why: str = UNDECODABLE


#: `Hook.outcome` for text a hook added to what the agent read.
ADDED = "added"
#: `Hook.outcome` for a hook that refused: a stop it blocked, a permission it denied, a
#: tool call it refused before the call ran.
REFUSED = "refused"


@dataclass(frozen=True, kw_only=True, slots=True)
class Hook(Record):
    """What a hook gave the agent or refused it, as the harness recorded it.

    `event` is the hook event (`SessionStart`, `UserPromptSubmit`, `PreToolUse`,
    `PostToolUse`, `Stop`, `PermissionRequest`, ...). `label` is the harness's own name
    for the hook run: the event, the event with its matcher (`PostToolUse:Bash`), or a
    plugin's label; None where the harness wrote none. It does not say which hook wrote
    the text. `outcome` is `added` or `refused`. `text` is what the hook added, or the
    refusal's text; empty where the harness recorded none (a denied permission)."""

    kind: ClassVar[str] = "hook"

    event: Any = UNKNOWN
    label: Any = UNKNOWN
    outcome: str = ""
    text: str = ""


@dataclass(frozen=True, kw_only=True, slots=True)
class Other(Record):
    """A line or row no other kind maps, yielded rather than dropped. `recognised` says
    whether the harness's kind is on the mapping's list of kinds it knows."""

    kind: ClassVar[str] = "other"

    recognised: bool = False


@dataclass(frozen=True, kw_only=True, slots=True)
class Unmapped(Record):
    """A record no other kind maps, kept with what it may show: no content, tool input or
    tool output. Antigravity's reader gives it for a record of a type it doesn't
    recognise and for a subagent tracking file (`moxi_sessions.antigravity` holds the
    rule).

    * `raw_kind`: the record's own `type`, or empty where it has none.
    * `keys`: the record's key names, and an object's key names one level down as
      `key.name`, names only.
    * `meta`: the values of its top-level metadata keys (ids, statuses, times, step
      indexes, a conversation link), each a number, a boolean, null or one word.
      No nested value shows, so a nested link such as
      metadata.parentConversationId gives its key name in `keys` only.
    * `linked`: the file it came from, relative to the session's folder, when that is not
      the transcript; else None.
    """

    kind: ClassVar[str] = "unmapped"

    keys: tuple[str, ...] = ()
    meta: Mapping[str, Any] = field(default_factory=dict)
    linked: str | None = None


#: The values of `SkillLoad.via`: each harness skill mechanism, and `unsure`.
VIA_SKILL = "skill"
VIA_TYPED = "typed"
VIA_PRELOAD = "preload"
VIA_INJECTED = "injected"
VIA_LISTED_READ = "listed_read"
VIA_SKILLS_READ = "skills_read"
VIA_UNSURE = "unsure"
VIAS = (VIA_SKILL, VIA_TYPED, VIA_PRELOAD, VIA_INJECTED, VIA_LISTED_READ, VIA_SKILLS_READ,
        VIA_UNSURE)

#: The values of `SkillLoad.why`, for a record with `via` `unsure`.
UNSURE_UNPARSED = "unparsed"
UNSURE_NO_LIST = "no_list"
UNSURE_NO_ID = "no_id"

#: The version of what `skill_load` serves for a transcript already written. A build
#: that changes the records this kind gives for lines a harness has already written
#: raises it, so a caller that keeps loads reads every source again.
SKILL_LOAD_VERSION = 1


@dataclass(frozen=True, kw_only=True, slots=True)
class SkillLoad(Record):
    """One skill load: one skill mechanism of a harness firing for one skill.

    A read gives this kind only to a caller that names it in `kinds`; a read that asks
    for every kind gives none, so a caller that never asked for loads reads what it
    read before.

    * `name`: the skill's name as the mechanism gave it (a leading `/` dropped), or
      None where the record gave none.
    * `dir`: the folder the harness loaded the skill from, as the harness wrote it, or
      None where the record gave none (a skill with no files, or a skill not on the
      filesystem).
    * `via`: the mechanism (`VIAS`): `skill` (Claude Code's `Skill` call, OpenCode's
      `skill` tool), `typed` (a typed `/NAME`), `preload` (a subagent's preloaded skill),
      `injected` (Codex injecting a skill the user named), `listed_read` (Codex's model
      reading a skill file its skill list names), `skills_read` (Codex's `skills.read`),
      or `unsure`.
    * `id`: the harness's own id for the load, the one every copy of the record keeps:
      Claude Code's `tool_use` id, or for a typed load or preload its meta line's
      lineage id; Codex's message `id`, command item `id` or `call_id`; OpenCode's
      `callID` with its message's creation time. Two records with one `id` are writings
      of one load.
    * `copy`: true when the harness marks the line a copy of another session's history.
    * `ok`: false when the harness marked the load failed, None while its outcome is
      unknown, else true.
    * `final`: false while a later line may still give its outcome or its folder; the
      load is then handed again, whole, when they come, and replaces the earlier one.
    * `why`: for `via` `unsure` only (else None): `unparsed`, `no_list` or `no_id`.

    A record with `via` `unsure` is not a load. It names one the reader can't count,
    with its name where known and the folder of the file named.

    The load's turn is `turn_id`, its agent `agent_id` (None for the main agent) and its
    time `time`, as on every record.
    """

    kind: ClassVar[str] = "skill_load"

    name: Any = None
    dir: str | None = None
    via: str = ""
    id: str = ""
    copy: bool = False
    ok: bool | None = None
    final: bool = True
    why: str | None = None


#: Each kind's class, by its `kind`.
KINDS: Mapping[str, type[Record]] = {
    cls.kind: cls for cls in (Request, Message, ToolCall, ToolResult, Marker, Limits,
                              Hook, Malformed, Other, SkillLoad, Unmapped)}


# --- tool summaries ---------------------------------------------------------------------

#: The tool input key that best names what a call was about, most specific first. A tool
#: with none of them falls back to its whole input as compact JSON, so a new tool still
#: shows, badly at worst.
SUMMARY_KEYS = ("file_path", "path", "notebook_path", "command", "pattern", "url", "query",
                "prompt", "description", "skill", "old_string", "content")

#: Where a summary's argument is cut.
SUMMARY_CHARS = 160


def one_line(text: str) -> str:
    """`text` on one line: each run of whitespace one space, none at either end."""
    return " ".join(text.split())


def squeezed_first(redact: Callable[[str], str]) -> Callable[[str], str]:
    """A redaction that makes a summary's line (`tool_summary`) from one that keeps the
    text's shape: the text is put on one line (`one_line`) and then redacted, so nothing
    changes the text after its redaction but the cut."""
    return lambda text: redact(one_line(text))


def _flat(text: str, limit: int, redact: Callable[[str], str] | None = None) -> str:
    """One line, cut at `limit` characters, the cut admitted. With `redact`, the line is
    `redact`'s answer for the whole text, cut after it and changed no other way, so no
    secret is cut short of the shape that would match it, and nothing after the redaction
    can glue a value onto its key."""
    text = str(text)
    text = one_line(text) if redact is None else redact(text)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}... [+{len(text) - limit} chars]"


def tool_summary(name: Any, tool_input: Any, *,
                 redact: Callable[[str], str] | None = None) -> str:
    """`name(argument)` on one line: the tool's name and the first of `SUMMARY_KEYS` its
    input holds as non-blank text, else its input as compact JSON, the argument cut at
    `SUMMARY_CHARS` characters.

    `redact` makes the line: a function that takes the name, and the whole argument
    before the cut, as written, and answers it redacted and on one line. It puts the text
    on one line before its redaction or between two passes of it, never after
    (`squeezed_first` makes one from a redaction that keeps the text's shape). Only the
    cut changes its answer. A record's own `summary` is made without it."""
    label = name if isinstance(name, str) else "?"
    if redact is not None:
        label = redact(label)
    if isinstance(tool_input, dict):
        arg = next((_flat(tool_input[key], SUMMARY_CHARS, redact) for key in SUMMARY_KEYS
                    if isinstance(tool_input.get(key), str) and tool_input[key].strip()),
                   None)
        if arg is None:
            arg = (_flat(json.dumps(tool_input, default=str, sort_keys=True), SUMMARY_CHARS,
                         redact)
                   if tool_input else "")
    elif tool_input is None:
        arg = ""
    else:
        arg = _flat(json.dumps(tool_input, default=str), SUMMARY_CHARS, redact)
    return f"{label}({arg})"


# --- the JSON form ----------------------------------------------------------------------

def _plain(value: Any) -> Any:
    """A field's value as JSON-ready data."""
    if isinstance(value, LimitWindow):
        out: dict[str, Any] = {}
        unknown = []
        for f in fields(value):
            item = getattr(value, f.name)
            if item is UNKNOWN:
                unknown.append(f.name)
            else:
                out[f.name] = _plain(item)
        if unknown:
            out["unknown"] = unknown
        return out
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def to_json(record: Record) -> dict[str, Any]:
    """A record as a JSON object: `kind` first, then every field by its own name.

    A field that is `UNKNOWN` is left out and named in the object's `"unknown"` list.
    `raw` is left out when it is None; a malformed record's bytes are written as text when
    they are UTF-8, else as `"raw_base64"`. A marker's own fields sit beside the common
    ones, with its unknown fields in the same list.
    """
    out: dict[str, Any] = {"kind": record.kind}
    unknown: list[str] = []
    for f in fields(record):
        name = f.name
        value = getattr(record, name)
        if name == "fields" and isinstance(record, Marker):
            for key, item in value.items():
                if item is UNKNOWN:
                    unknown.append(key)
                else:
                    out[key] = _plain(item)
            continue
        if name == "raw":
            if value is None:
                continue
            if isinstance(value, (bytes, bytearray)):
                try:
                    out["raw"] = bytes(value).decode("utf-8")
                except UnicodeDecodeError:
                    out["raw_base64"] = base64.b64encode(bytes(value)).decode("ascii")
                continue
        if value is UNKNOWN:
            unknown.append(name)
        else:
            out[name] = _plain(value)
    if unknown:
        out["unknown"] = unknown
    return out


def _window(obj: Mapping[str, Any]) -> LimitWindow:
    unknown = set(obj.get("unknown") or ())

    def value(name: str) -> Any:
        return obj[name] if name in obj and name not in unknown else UNKNOWN

    return LimitWindow(name=str(obj.get("name", "")), used_percent=value("used_percent"),
                       window_minutes=value("window_minutes"),
                       resets_at=value("resets_at"))


#: The keys of a record's JSON object that are not a marker's own fields.
_COMMON = frozenset(f.name for f in fields(Record)) | {"kind", "unknown", "marker",
                                                       "raw_base64"}


def from_json(obj: Mapping[str, Any]) -> Record:
    """A record back from its JSON object, by the reader's rule: an unknown `kind` reads
    as `other` (not recognised), a key no field has is ignored, and a field named in
    `"unknown"` or missing from the object is `UNKNOWN`. A marker keeps every key that is
    not a common field as one of its own, so a marker or a marker field this reader does
    not know still comes through. Raises ValueError for an object with no `harness`."""
    if not isinstance(obj, Mapping) or not isinstance(obj.get("harness"), str):
        raise ValueError("a record's JSON object names its harness")
    known_kind = obj.get("kind") in KINDS
    cls = KINDS[obj["kind"]] if known_kind else Other
    names = {f.name for f in fields(cls)}
    unknown = set(obj.get("unknown") or ())
    values: dict[str, Any] = {name: obj[name] for name in names if name in obj}
    for name in unknown & names:
        values[name] = UNKNOWN
    if cls is Malformed:
        if "raw_base64" in obj:
            values["raw"] = base64.b64decode(obj["raw_base64"])
        elif isinstance(values.get("raw"), str):
            values["raw"] = values["raw"].encode("utf-8")
    elif cls is Marker:
        own = {name: UNKNOWN for name in MARKERS.get(obj.get("marker", ""), ())}
        own.update((key, value) for key, value in obj.items() if key not in _COMMON)
        own.update((name, UNKNOWN) for name in unknown - _COMMON)
        values["fields"] = own
    elif cls is Limits and isinstance(values.get("windows"), list):
        values["windows"] = tuple(_window(w) for w in values["windows"]
                                  if isinstance(w, Mapping))
    elif cls is Message and isinstance(values.get("content_kinds"), list):
        values["content_kinds"] = tuple(values["content_kinds"])
    elif cls is Unmapped and isinstance(values.get("keys"), list):
        values["keys"] = tuple(values["keys"])
    if not known_kind:
        values["recognised"] = False
    for f in fields(cls):
        if f.name not in values and f.default is UNKNOWN:
            values[f.name] = UNKNOWN
    return cls(**values)


def document(**parts: Any) -> dict[str, Any]:
    """A JSON document sessions writes: `{"shape": SHAPE, ...}` with `parts` after it,
    each record in them (alone, or in a list or tuple) in its JSON form."""
    out: dict[str, Any] = {"shape": SHAPE}
    for key, value in parts.items():
        out[key] = _document_value(value)
    return out


def _document_value(value: Any) -> Any:
    if isinstance(value, Record):
        return to_json(value)
    if isinstance(value, (list, tuple)):
        return [_document_value(item) for item in value]
    if isinstance(value, Mapping):
        return {str(k): _document_value(v) for k, v in value.items()}
    return _plain(value)


__all__ = [
    "SHAPE", "OTEL_CONVENTIONS", "CHAT", "CLAUDE", "CODEX", "OPENCODE", "MUSE", "GROK",
    "ANTIGRAVITY", "PI", "COPILOT", "HARNESSES",
    "UNKNOWN", "known",
    "Record", "Request", "Message", "ToolCall", "ToolResult", "Marker", "MARKERS",
    "LimitWindow", "Limits", "Hook", "ADDED", "REFUSED", "Malformed", "Other", "SkillLoad",
    "Unmapped",
    "KINDS", "VIA_SKILL", "VIA_TYPED", "VIA_PRELOAD", "VIA_INJECTED", "VIA_LISTED_READ",
    "VIA_SKILLS_READ", "VIA_UNSURE", "VIAS", "UNSURE_UNPARSED", "UNSURE_NO_LIST",
    "UNSURE_NO_ID", "SKILL_LOAD_VERSION",
    "UNDECODABLE", "NOT_OBJECT", "BAD_STRUCTURE",
    "SUMMARY_KEYS", "SUMMARY_CHARS", "one_line", "squeezed_first", "tool_summary",
    "to_json", "from_json", "document",
]
