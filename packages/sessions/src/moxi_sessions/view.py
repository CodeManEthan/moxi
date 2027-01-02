"""One session's turns as sessions shows them: the view row of each record, which sessions'
page sends, and the lines `moxi sessions read` prints from the same rows.

**The view row** (`view_row`) is a record as a row whose keys are those its kind carries,
never the record's JSON: no `extra`, no `raw` and no tool call's input. A tool call is its
one-line summary (`ToolCall.summary`), a tool result its size and whether it failed, a
message its text cut at `TEXT_MAX` UTF-8 bytes with `truncated` set. A value the harness
did not say is left out of the row and named in its `unknown` list, and so is a value of a
type the row does not carry.

**Tool output.** Only given `outputs` (an `Outputs`, which `moxi sessions read --results`
passes) does a tool result's row carry its output: `output`, the text redacted and then
cut to its first and last `OUTPUT_KEEP_CHARS` characters (put end to end),
`output_cut_chars`, how many characters were cut from between them (0 for a whole output),
and `withheld_why`, null, or why the output is not shown: its call's input names a secret
path (`moxi_secrets.secret_path`), or its call is not among the records read, so the read
can't tell. Antigravity ties an output to its call by its place alone, and a call that left
no output moves the ones after it. So one of its outputs is shown only when the nearest
response before it made a call with its id, and no response before it that made a call with
that id made one that names a secret path. A line that can't be read counts as a response,
since it may have been one. A withheld output's `output` is null. Without `outputs` no row
carries output, which is how sessions' page and every other read have it.

**Redaction.** Given `redact`, a function from text to text, `view_row` passes each
message's whole text, each tool call's name and whole argument, and each title through it
before any cut, so a cut never leaves part of a secret that no longer matches its pattern.
A tool call's summary is then made again from its input (`shape.tool_summary`): put on
one line, then redacted, then cut at 160 characters (`shape.squeezed_first`), and the
row's `name` and `server` are redacted too. Without
`redact` the row is the record's own.

`redactor()` is the redaction `moxi sessions read` uses: secrets' `credentials` and `broad`
sets (`SETS`), fixed, through the secrets module when it loads, reached through
`moxi.modules.load` because secrets is an optional link of sessions. When it doesn't load,
`redactor()` says why and the read prints its text as written.

**The reads.** `turns_last` and `turns_around` give turns of records, which a reader
that needs more than the rows (who wrote each message) works from; `last` and `around`
make rows of them. `last` is sessions' `window`: the last turns. `around` reads the records
forward and keeps the turns around a time: the turn that holds it (the newest turn that
started at or before it, else the first), up to half the rest before it and the others
after, with more before when the session ends first. `whole` is every record. Each gives a
`Shown`, whose rows come from the source's one snapshot. `records_around` counts records
instead of turns: the record nearest a time, with the records before and after it, as a
`Moment`. A turn is a run of records of one
turn id, as `window` counts it; records whose turn the harness did not say join the run
they fall in. An Antigravity turn runs from a user message to just before the next
instead, its records' turn id being their step (`moxi_sessions.read.opens_turn`).

`lines(row)` is the text a row prints as, the way sessions' page draws it: a message as
its label and its text, a tool call as its summary line, a tool result as `Result:` with
its size (and, when the row carries it, its output below, or why it is withheld), a marker
as a labelled rule, a request as its model and token counts.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from moxi import times

from .shape import ANTIGRAVITY, CODEX, UNKNOWN, Record, squeezed_first, tool_summary

#: The most of one message's text a row carries, in UTF-8 bytes.
TEXT_MAX = 65536
#: The sets `moxi sessions read` redacts with. They are sessions' own and fixed.
SETS = ("credentials", "broad")
#: The secrets interface the read asks for.
SECRETS_INTERFACE = 1
#: The placeholder secrets gives a text it could not scan.
UNSCANNED = "[REDACTED:unscanned]"

#: A function from text to its redacted text.
Redact = Callable[[str], str]
#: secrets' test of a tool call's input: the secret path it names, or None.
SecretPath = Callable[[Any], "str | None"]

#: A long tool output keeps this many characters at each end.
OUTPUT_KEEP_CHARS = 4000
#: Why an output is withheld: its call's input names a secret path.
WITHHELD_SECRET = "output withheld: the call read a secret path"
#: Why an Antigravity output is withheld: another call of its response names a secret path.
WITHHELD_RESPONSE = ("output withheld: a call made beside this one read a secret path, and "
                     "the record can't say which output is whose")
#: Why an Antigravity output is withheld: the nearest response before it has no call for it.
WITHHELD_NOT_NEAREST = ("output withheld: the response just before it made no call with its "
                        "id, so it may be a secret path's")
#: Why an output is withheld: its call is not among the records read.
WITHHELD_UNSEEN = "output withheld: its call is not in this read, so it may read a secret path"

STRING = "string"
INT = "int"
FLOAT = "float"
BOOL = "bool"

#: Each kind's fields beyond the common ones, with the type the row carries each as.
FIELDS: Mapping[str, tuple[tuple[str, str], ...]] = {
    "message": (("role", STRING), ("reasoning", BOOL), ("model", STRING),
                ("synthetic", BOOL)),
    "tool_call": (("call_id", STRING), ("name", STRING), ("summary", STRING),
                  ("server", STRING)),
    "tool_result": (("call_id", STRING), ("is_error", BOOL), ("size_bytes", INT)),
    "request": (("request_id", STRING), ("model", STRING), ("response_model", STRING),
                ("provider", STRING), ("service_tier", STRING), ("input_tokens", INT),
                ("cache_read_input_tokens", INT), ("cache_creation_input_tokens", INT),
                ("output_tokens", INT), ("reasoning_output_tokens", INT),
                ("cost_usd", FLOAT), ("context_window", INT), ("sidechain", BOOL),
                ("synthetic", BOOL), ("final", BOOL)),
    "limits": (("limit_id", STRING), ("limit_name", STRING), ("plan_type", STRING)),
    "hook": (("event", STRING), ("label", STRING), ("outcome", STRING)),
    "malformed": (("why", STRING), ("unterminated", BOOL)),
    "other": (("recognised", BOOL),),
    "unmapped": (("linked", STRING),),
}

#: A marker's own fields the row carries, by the marker's name: (field, row key, type).
MARKER_FIELDS: Mapping[str, tuple[tuple[str, str, str], ...]] = {
    "compaction": (("trigger", "trigger", STRING), ("pre_tokens", "pre_tokens", INT)),
    "turn_end": (("duration_ms", "duration_ms", INT),
                 ("input_tokens", "input_tokens", INT),
                 ("cache_read_input_tokens", "cache_read_input_tokens", INT),
                 ("cache_creation_input_tokens", "cache_creation_input_tokens", INT),
                 ("output_tokens", "output_tokens", INT),
                 ("reasoning_output_tokens", "reasoning_output_tokens", INT),
                 ("cost_usd", "cost_usd", FLOAT), ("model_calls", "model_calls", INT),
                 ("stop_reason", "stop_reason", STRING)),
    "title": (("title", "title", STRING), ("source", "title_source", STRING)),
    "settings": (("model", "model", STRING), ("provider", "provider", STRING),
                 ("service_tier", "service_tier", STRING)),
    "fork": (("parent", "parent", STRING),),
}

#: The row keys a None cannot fill: those the row declares not nullable.
NOT_NULL = frozenset({"reasoning", "size_bytes", "request_id", "final", "why",
                      "unterminated", "recognised", "summary", "outcome"})


def fits(value: Any, kind: str) -> bool:
    if kind == STRING:
        return isinstance(value, str)
    if kind == BOOL:
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if kind == INT:
        return isinstance(value, int)
    return isinstance(value, (int, float)) and value == value and value not in (
        float("inf"), float("-inf"))


def put(row: dict[str, Any], unknown: list[str], key: str, value: Any, kind: str) -> None:
    """Set `row[key]`, or name `key` in `unknown` when the harness did not say or wrote a
    value the row cannot carry."""
    if value is None and key not in NOT_NULL:
        row[key] = None
    elif value is not UNKNOWN and value is not None and fits(value, kind):
        row[key] = value
    else:
        unknown.append(key)


def _at(at: Mapping[str, Any]) -> dict[str, Any]:
    out = {}
    for key, kind in (("line", INT), ("offset", INT), ("table", STRING), ("id", STRING)):
        value = at.get(key)
        if value is None and key == "line" and key in at:
            out[key] = None
        elif value is not None and fits(value, kind):
            out[key] = value
    return out


def cut_text(text: str) -> tuple[str, int, bool]:
    """The text cut to `TEXT_MAX` UTF-8 bytes on a character's edge, its whole size, and
    whether it was cut."""
    data = text.encode("utf-8", "surrogatepass")
    if len(data) <= TEXT_MAX:
        return text, len(data), False
    return data[:TEXT_MAX].decode("utf-8", "ignore"), len(data), True


def cut_message(said: dict[str, Any] | None, redact: Redact | None = None
                ) -> dict[str, Any] | None:
    """A list's prompt or reply as it is sent or printed: `{at, text, truncated}`, the
    text redacted when `redact` is given and then cut at `TEXT_MAX` bytes. `truncated` is
    true when the text was cut here or came cut already (a prompt, which the catalog
    keeps cut). None stays None."""
    if said is None:
        return None
    text, _, truncated = cut_text(redact(said["text"]) if redact else said["text"])
    return {"at": said["at"], "text": text,
            "truncated": truncated or said.get("truncated") is True}


def _windows(windows: Any) -> list[dict[str, Any]]:
    out = []
    for item in windows or ():
        row: dict[str, Any] = {"name": str(getattr(item, "name", ""))}
        unknown: list[str] = []
        put(row, unknown, "used_percent", getattr(item, "used_percent", UNKNOWN), FLOAT)
        put(row, unknown, "window_minutes", getattr(item, "window_minutes", UNKNOWN), INT)
        put(row, unknown, "resets_at", getattr(item, "resets_at", UNKNOWN), FLOAT)
        row["unknown"] = unknown
        out.append(row)
    return out


def summary(record: Record, redact: Redact | None = None) -> str:
    """A tool call's summary line: the record's own without `redact`; with it, made again
    from the call's input, `redact` making the name's and the whole argument's line
    before the cut (`shape.tool_summary` says what it must do)."""
    if redact is None:
        return record.summary
    tool_input = record.input
    if record.harness == CODEX:
        from .codex import summary_input

        tool_input = summary_input(tool_input)
    return tool_summary(record.name, tool_input, redact=redact)


def _redacted(value: Any, redact: Redact | None) -> Any:
    return redact(value) if redact is not None and isinstance(value, str) else value


def cut_output(text: str) -> tuple[str, int]:
    """A tool output cut to its first and last `OUTPUT_KEEP_CHARS` characters, put end to
    end, and how many characters were cut from between them."""
    if len(text) <= 2 * OUTPUT_KEEP_CHARS:
        return text, 0
    return (text[:OUTPUT_KEEP_CHARS] + text[-OUTPUT_KEEP_CHARS:],
            len(text) - 2 * OUTPUT_KEEP_CHARS)


@dataclass
class Outputs:
    """The tool output a read shows, for rows made in the session's order. `secret_path`
    is secrets' test of a call's input; `calls` holds, by call id, whether each tool call
    seen so far names a secret path. For Antigravity, `response` is the place of the newest
    response seen, `nearest` the ids of its calls and `names_secret` whether one of them
    names a secret path; `beside_secret` holds the ids of the calls of every response that
    made such a call."""

    secret_path: SecretPath
    calls: dict[str, bool] = field(default_factory=dict)
    response: tuple[Any, Any] | None = None
    nearest: set[str] = field(default_factory=set)
    names_secret: bool = False
    beside_secret: set[str] = field(default_factory=set)

    def note(self, record: Record) -> None:
        """Remember a tool call's id and whether its input names a secret path, and, for
        Antigravity, which response the record came from."""
        if record.harness == ANTIGRAVITY and _of_response(record):
            place = (record.at.get("line"), record.at.get("offset"))
            if place != self.response:
                self.response, self.nearest, self.names_secret = place, set(), False
        if record.kind != "tool_call":
            return
        secret = self.secret_path(record.input) is not None
        call_id = record.call_id
        named = isinstance(call_id, str) and bool(call_id)
        if named:
            self.calls[call_id] = self.calls.get(call_id, False) or secret
        if record.harness == ANTIGRAVITY:
            if named:
                self.nearest.add(call_id)
            self.names_secret = self.names_secret or secret
            if self.names_secret:
                self.beside_secret |= self.nearest

    def put(self, row: dict[str, Any], record: Record, redact: Redact | None) -> None:
        """Set a tool result row's `output`, `output_cut_chars` and `withheld_why`."""
        call_id = record.call_id
        secret = self.calls.get(call_id) if isinstance(call_id, str) else None
        if secret is None or secret:
            row["output"], row["output_cut_chars"] = None, 0
            row["withheld_why"] = WITHHELD_UNSEEN if secret is None else WITHHELD_SECRET
            return
        if record.harness == ANTIGRAVITY and (call_id in self.beside_secret
                                              or call_id not in self.nearest):
            row["output"], row["output_cut_chars"] = None, 0
            row["withheld_why"] = (WITHHELD_RESPONSE if call_id in self.beside_secret
                                   else WITHHELD_NOT_NEAREST)
            return
        text = record.output if isinstance(record.output, str) else ""
        row["output"], row["output_cut_chars"] = cut_output(_redacted(text, redact))
        row["withheld_why"] = None


def _of_response(record: Record) -> bool:
    """Whether an Antigravity record came from a model's response, or from a line that
    can't be read and so may have been one."""
    return (record.kind in ("tool_call", "request", "malformed")
            or record.kind == "message" and record.role == "assistant")


def view_row(record: Record, *, redact: Redact | None = None,
             outputs: Outputs | None = None) -> dict[str, Any]:
    """One record as its view row, with its text redacted first when `redact` is given.
    With `outputs`, the record is noted there and a tool result's row carries its
    output, as the module docstring says; rows must then be made in the session's
    order."""
    if outputs is not None:
        outputs.note(record)
    kind = record.kind
    row: dict[str, Any] = {"kind": kind, "raw_kind": record.raw_kind or "",
                           "at": _at(record.at)}
    unknown: list[str] = []
    put(row, unknown, "time", record.time, FLOAT)
    put(row, unknown, "turn_id", record.turn_id, STRING)
    put(row, unknown, "agent_id", record.agent_id, STRING)
    for name, typed in FIELDS.get(kind, ()):
        value = getattr(record, name)
        if kind == "tool_call" and name == "summary":
            value = summary(record, squeezed_first(redact) if redact else None)
        elif kind == "tool_call" and name in ("name", "server"):
            value = _redacted(value, redact)
        put(row, unknown, name, value, typed)
    if kind == "message" or kind == "hook":
        text = record.text if isinstance(record.text, str) else ""
        row["text"], row["text_bytes"], row["truncated"] = cut_text(_redacted(text, redact))
    if kind == "message":
        row["flags"] = sorted(name for name, value in (record.flags or {}).items()
                              if value is True)
    elif kind == "marker":
        row["marker"] = record.marker
        for field, key, typed in MARKER_FIELDS.get(record.marker, ()):
            value = record.fields.get(field, UNKNOWN)
            if field == "title":
                value = _redacted(value, redact)
            put(row, unknown, key, value, typed)
    elif kind == "limits":
        row["windows"] = _windows(record.windows)
    elif kind == "unmapped":
        row["keys"] = list(record.keys)
        row["meta"] = dict(record.meta)
    elif outputs is not None and kind == "tool_result":
        outputs.put(row, record, redact)
    row["unknown"] = unknown
    return row


def header_row(found: Any, rows: list[dict[str, Any]], *,
               redact: Redact | None = None) -> dict[str, Any]:
    """The session facts beside the rows: `cwd`, `title`, `version`, `parent` and
    `entrypoint`, each left out and named in `unknown` when the harness did not say it.
    `title` is the header's, else the newest title among the rows."""
    header: dict[str, Any] = {}
    unknown: list[str] = []
    for name in ("cwd", "title", "version", "parent", "entrypoint"):
        value = getattr(found, name, UNKNOWN)
        if name == "title":
            value = _redacted(value, redact)
        put(header, unknown, name, value, STRING)
    if "title" in unknown or header.get("title") is None:
        titles = [r["title"] for r in rows if r.get("marker") == "title"
                  and isinstance(r.get("title"), str)]
        if titles:
            header["title"] = titles[-1]
            if "title" in unknown:
                unknown.remove("title")
    header["unknown"] = unknown
    return header


# --- redaction ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Redactor:
    """The read's redaction: `redact`, or None with `reason`, why the text goes as
    written. `secret_path` is secrets' test of a tool call's input, None when secrets
    offers none (or there is no redaction). `installed` is false only when there is no
    secrets module here, and true when it is here and can't redact."""

    redact: Redact | None
    reason: str | None = None
    secret_path: SecretPath | None = None
    installed: bool = True


def redactor() -> Redactor:
    """secrets' `redact` over `SETS` and its `secret_path`, or why there is no redaction:
    secrets is not installed, does not load, or cannot load the sets."""
    from moxi import modules

    found = modules.load("secrets", interface=SECRETS_INTERFACE)
    if not found.ok:
        return Redactor(None, f"the secrets module is {found.state}"
                              + (f" ({found.reason})" if found.reason else ""),
                        installed=found.state != modules.ABSENT)
    scan_redact = getattr(found.api, "redact", None)
    if not callable(scan_redact):
        return Redactor(None, "the secrets module offers no redact")
    try:
        scan_redact("", SETS)
    except Exception as exc:  # noqa: BLE001 - any failure means no redaction to offer
        return Redactor(None, f"secrets cannot load the sets {', '.join(SETS)}: {exc}")

    def redact(text: str) -> str:
        return scan_redact(text, SETS)

    secret_path = getattr(found.api, "secret_path", None)
    return Redactor(redact, secret_path=secret_path if callable(secret_path) else None)


# --- the reads ------------------------------------------------------------------------------

@dataclass
class Shown:
    """What a read shows: the session's `header` (a `Header`, read when first asked for
    through `header_of`), its `rows` in order, and where they sit in the session.

    * `mode`: `last`, `around` or `all`.
    * `turns`: the turns asked for (None for `all`).
    * `earlier`: the session has records before these; `later`: and after them (false
      for `all`, and for `last` unless it read back from a position).
    * `ended`: for `last`, how the backward read ended (`start`, `limit` or None).
    * `before`: for `last`, the position the read was asked to end before (a
      `position` an earlier read gave), None for the session's last turns.
    * `position`: for `last`, where these rows start: the position to hand back as
      `last(before=...)` for the turns before them (a byte offset in a file, a message
      id in OpenCode); None when the session has none before them.
    """

    mode: str
    rows: Iterator[dict[str, Any]] | list[dict[str, Any]]
    header_of: Callable[[], Any]
    turns: int | None = None
    around: float | None = None
    earlier: bool = False
    later: bool = False
    ended: str | None = None
    before: Any = None
    position: Any = None


def last(source: Any, turns: int, redact: Redact | None = None, *,
         outputs: Outputs | None = None, before: Any = None) -> Shown:
    """The last `turns` turns, through sessions' `window`, or with `before` (a
    `Shown.position`) the `turns` turns before that position. Raises ValueError for a
    `before` that is not one of the source's positions."""
    from .read import window

    read = window(source, turns=turns, before=before)
    rows = [view_row(record, redact=redact, outputs=outputs) for record in read.records]
    return Shown("last", rows, lambda: read.header, turns=turns,
                 earlier=read.has_earlier, later=before is not None, ended=read.ended,
                 before=before, position=read.before)


def _turn(record: Record) -> Any:
    turn = record.turn_id
    return None if turn is UNKNOWN else turn


@dataclass
class _Group:
    records: list[Record]
    turn: Any = None
    start: float | None = None


def _groups(records: Iterator[Record]) -> Iterator[_Group]:
    """The records as turns, oldest first. A record of a turn already passed (a Claude
    request comes where it ended, after the next turn's first line) joins the run it falls
    in, as `window` counts it. In a chat or Antigravity session a turn starts at each user
    message instead, and the records before the first are a turn of their own, as
    `window` counts them too (`moxi_sessions.read.opens_turn`). A group's `start` is the
    first time its records say, the time its rows would carry."""
    from .read import opens_turn

    group = _Group([])
    seen: set[Any] = set()
    for record in records:
        opens = opens_turn(record)
        if opens is not None:
            if opens and group.records:
                yield group
                group = _Group([])
        elif (turn := _turn(record)) is not None and turn not in seen:
            seen.add(turn)
            if group.turn is None:
                group.turn = turn
            else:
                yield group
                group = _Group([], turn)
        if group.start is None and fits(record.time, FLOAT):
            group.start = record.time
        group.records.append(record)
    if group.records:
        yield group


@dataclass
class Turns:
    """Turns of records, oldest first, each a list of records: what `turns_last` and
    `turns_around` read. `header_of`, `earlier`, `later` and `ended` are as `Shown`
    says."""

    groups: list[list[Record]]
    header_of: Callable[[], Any]
    earlier: bool = False
    later: bool = False
    ended: str | None = None


def turns_last(source: Any, turns: int) -> Turns:
    """The last `turns` turns as records, through sessions' `window`."""
    from .read import window

    read = window(source, turns=turns)
    groups = [group.records for group in _groups(iter(read.records))]
    return Turns(groups, lambda: read.header, earlier=read.has_earlier, ended=read.ended)


def turns_around(source: Any, at: float, turns: int) -> Turns:
    """`turns` turns around the time `at` (epoch seconds) as records, read forward."""
    from .read import records

    before = (turns - 1) // 2
    after_max = turns - 1
    kept: deque[_Group] = deque(maxlen=turns)
    after: list[_Group] = []
    dropped = later = placed = False
    with records(source) as read:
        header = read.header
        for group in _groups(iter(read)):
            if not placed:
                if kept and group.start is not None and group.start > at:
                    placed = True
                    # Fewer turns before the one that holds the time leave more after it.
                    after_max = turns - 1 - min(before, len(kept) - 1)
                else:
                    dropped = dropped or len(kept) == kept.maxlen
                    kept.append(group)
                    continue
            if len(after) == after_max:
                later = True
                break
            after.append(group)
    take = min(len(kept) - 1, turns - 1 - len(after))
    first = len(kept) - 1 - take
    chosen = list(kept)[first:] + after
    return Turns([group.records for group in chosen], lambda: header,
                 earlier=dropped or first > 0, later=later)


def around(source: Any, at: float, turns: int, redact: Redact | None = None, *,
           outputs: Outputs | None = None) -> Shown:
    """`turns` turns around the time `at` (epoch seconds), read forward. Only the turns
    chosen are made rows, so the turns passed over on the way cost no redaction."""
    read = turns_around(source, at, turns)
    rows = [view_row(record, redact=redact, outputs=outputs)
            for group in read.groups for record in group]
    return Shown("around", rows, read.header_of, turns=turns, around=at,
                 earlier=read.earlier, later=read.later)


#: The most records `records_around` returns on either side of the moment.
AROUND_MAX = 480
#: How many records it returns on either side unless asked.
AROUND_DEFAULT = 30
#: The kinds of a moment: a message of a role that isn't thinking, a tool call, a result.
MOMENT_KINDS = ("user", "assistant", "tool", "result")


def _of_kind(record: Record, kind: str | None) -> bool:
    if kind in ("user", "assistant"):
        return (record.kind == "message" and record.role == kind
                and record.reasoning is not True)
    if kind == "tool":
        return record.kind == "tool_call"
    if kind == "result":
        return record.kind == "tool_result"
    return False


@dataclass
class Moment:
    """The records around a moment, oldest first, as `records_around` reads them:
    `records[here]` is the record nearest the moment, `has_earlier` and `has_later` say
    whether the session has more records on that side than these, and `header_of` is as
    `Shown` says."""

    records: list[Record]
    here: int
    header_of: Callable[[], Any]
    has_earlier: bool = False
    has_later: bool = False


def records_around(source: Any, at: float, kind: str | None = None,
                   earlier: int = AROUND_DEFAULT, later: int = AROUND_DEFAULT
                   ) -> Moment | None:
    """The records around the time `at` (epoch seconds), read forward and counted as
    records, not turns; None when no record of the session has a time.

    The record nearest `at` is the one whose time is closest to it; of several equally
    close, the first of `kind` (one of `MOMENT_KINDS`), else the first. Up to `earlier`
    records before it and `later` after it come with it, each at most `AROUND_MAX`. The
    read goes on until `AROUND_MAX` + 1 records after the nearest so far, whatever was
    asked, so the same record is the nearest for every `earlier` and `later`."""
    from .read import records

    earlier = max(0, min(earlier, AROUND_MAX))
    later = max(0, min(later, AROUND_MAX))
    before: deque[Record] = deque(maxlen=AROUND_MAX)
    after: list[Record] = []
    nearest: Record | None = None
    gap = matched = False
    distance = 0.0
    passed = 0
    with records(source) as read:
        header = read.header
        for record in read:
            closer = False
            if fits(record.time, FLOAT):
                off = abs(record.time - at)
                closer = (nearest is None or off < distance
                          or off == distance and not matched and _of_kind(record, kind))
            if not closer:
                if nearest is None:
                    passed += 1
                    before.append(record)
                    continue
                after.append(record)
                if len(after) > AROUND_MAX:
                    break
                continue
            if nearest is not None:
                for kept in (nearest, *after):
                    passed += 1
                    before.append(kept)
            nearest, after = record, []
            distance, matched = abs(record.time - at), _of_kind(record, kind)
            gap = passed > len(before)
    if nearest is None:
        return None
    first = len(before) - min(earlier, len(before))
    kept_before = list(before)[first:]
    return Moment(kept_before + [nearest] + after[:later], len(kept_before), lambda: header,
                  has_earlier=gap or first > 0, has_later=len(after) > later)


def whole(source: Any, redact: Redact | None = None, *,
          outputs: Outputs | None = None) -> Shown:
    """Every record of the session, as rows read one at a time. The source stays open
    until the rows run out."""
    from .read import records

    read = records(source)

    def rows() -> Iterator[dict[str, Any]]:
        with read:
            for record in read:
                yield view_row(record, redact=redact, outputs=outputs)

    return Shown("all", rows(), lambda: read.header)


# --- the text -------------------------------------------------------------------------------

ROLE_LABELS = {"user": "User", "assistant": "Assistant", "system": "System",
               "developer": "Developer"}


def harness_label(name: str) -> str:
    """The label sessions shows for a harness."""
    from moxi.harnesses import display_name

    return "Chat" if name == "chat" else display_name(name)
#: A synthetic message's first line is shown up to this many characters.
SYNTHETIC_CUT = 200


def _count(n: int | float) -> str:
    return f"{round(n):,}"


def _bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _duration(ms: int) -> str:
    if ms < 1000:
        return f"{ms} ms"
    if ms < 60_000:
        return f"{ms / 1000:.1f} s"
    s = round(ms / 1000)
    return f"{s // 60} min {s % 60} s"


def request_line(row: Mapping[str, Any]) -> str:
    parts = [row.get("model") or row.get("response_model") or "an unnamed model"]
    for key, label in (("input_tokens", "in"), ("cache_read_input_tokens", "cache read"),
                       ("cache_creation_input_tokens", "cache write"),
                       ("output_tokens", "out"), ("reasoning_output_tokens", "reasoning")):
        if isinstance(row.get(key), int):
            parts.append(f"{_count(row[key])} {label}")
    if isinstance(row.get("cost_usd"), (int, float)):
        parts.append(f"${row['cost_usd']:.4f}")
    if row.get("synthetic") is True:
        parts.append("synthetic")
    return " · ".join(parts)


def marker_line(row: Mapping[str, Any]) -> str:
    marker = row.get("marker")
    if marker == "compaction":
        how = [part for part in (row.get("trigger"),
                                 f"{_count(row['pre_tokens'])} tokens before"
                                 if isinstance(row.get("pre_tokens"), int) else None)
               if isinstance(part, str)]
        return f"Compacted ({', '.join(how)})" if how else "Compacted"
    if marker == "turn_start":
        return "Turn started"
    if marker == "turn_end":
        ms = row.get("duration_ms")
        return f"Turn ended after {_duration(ms)}" if isinstance(ms, int) else "Turn ended"
    if marker == "turn_aborted":
        return "Turn aborted"
    if marker == "rollback":
        return "Rolled back"
    if marker == "settings":
        what = [f"{label} {row[key]}" for key, label in (
            ("model", "model"), ("provider", "provider"), ("service_tier", "tier"))
            if row.get(key)]
        return f"Settings: {', '.join(what)}" if what else "Settings"
    if marker == "title":
        title = row.get("title") if isinstance(row.get("title"), str) else "(not said)"
        source = row.get("title_source")
        return f"Title ({source}): {title}" if source else f"Title: {title}"
    if marker == "session_meta":
        return "Session started"
    if marker == "fork":
        parent = row.get("parent")
        return f"Forked from {parent}" if isinstance(parent, str) else "Forked"
    return f"Marker {marker or row.get('raw_kind')}"


def hook_lines(row: Mapping[str, Any], when: str = "") -> list[str]:
    """A hook row's lines: what the hook did and its label, then its text below. `when`
    is the row's time as `lines` words it."""
    did = "Hook refused" if row.get("outcome") == "refused" else "Hook added"
    label = row.get("label") or row.get("event")
    out = [f"{when}  {did}" + (f" ({label})" if isinstance(label, str) else "")]  # noqa: MX7 -- when is lines' moxi.times text
    text = row.get("text") or ""
    out += [f"  {line}" for line in text.split("\n")] if text else []
    if row.get("truncated"):
        out.append(f"  [cut: the text holds {_count(row.get('text_bytes', 0))} bytes; "
                   f"the first {TEXT_MAX // 1024} KiB are shown]")
    return out


def _limits_line(row: Mapping[str, Any]) -> str:
    name = row.get("limit_name") or row.get("limit_id") or "limits"
    windows = [f"{w['name']} {w['used_percent']}%"
               if isinstance(w.get("used_percent"), (int, float)) else f"{w['name']} unknown"
               for w in row.get("windows") or ()]
    return f"Limits ({name}): {', '.join(windows)}" if windows else f"Limits ({name})"


def _first_line_cut(text: str, n: int) -> str:
    first = text.split("\n")[0]
    return first if len(first) <= n else first[:n]


def _output_lines(row: Mapping[str, Any]) -> list[str]:
    """A tool result's output below its `Result:` line, each line indented two spaces,
    with the cut named where it falls; nothing when the row carries no output."""
    if "output" not in row:
        return []
    if row.get("withheld_why"):
        return [f"  {row['withheld_why']}"]
    text = row.get("output") or ""
    if not text:
        return ["  (no output)"]
    cut = row.get("output_cut_chars") or 0
    if not cut:
        return [f"  {line}" for line in text.split("\n")]
    head, tail = text[:OUTPUT_KEEP_CHARS], text[OUTPUT_KEEP_CHARS:]
    return ([f"  {line}" for line in head.split("\n")]
            + [f"  [cut: {_count(cut)} characters between the first and last "
               f"{_count(OUTPUT_KEEP_CHARS)}]"]
            + [f"  {line}" for line in tail.split("\n")])


def lines(row: Mapping[str, Any]) -> list[str]:
    """The lines one row prints as: its time, then what it is, and for a message its text
    below, each line indented two spaces."""
    when = (times.moment(row["time"], show_seconds=True)
            if isinstance(row.get("time"), (int, float)) else "(no time)")
    kind = row.get("kind")
    if kind == "message":
        text = row.get("text") or ""
        if row.get("synthetic") is True:
            return [f"{when}  -- Synthetic: {_first_line_cut(text, SYNTHETIC_CUT)} --"]
        role = row.get("role")
        label = ("Thinking" if row.get("reasoning") is True
                 else ROLE_LABELS.get(role, role if isinstance(role, str) and role
                                      else "Message"))
        tags = list(row.get("flags") or ())
        if isinstance(row.get("model"), str):
            tags.append(row["model"])
        out = [f"{when}  {label}" + (f" ({', '.join(tags)})" if tags else "")]
        out += [f"  {line}" for line in text.split("\n")] if text else ["  (no text)"]
        if row.get("truncated"):
            out.append(f"  [cut: the message holds {_count(row.get('text_bytes', 0))} "
                       f"bytes; the first {TEXT_MAX // 1024} KiB are shown]")
        return out
    if kind == "tool_call":
        return [f"{when}  {row.get('summary', '')}"]
    if kind == "tool_result":
        size = (_bytes(row["size_bytes"]) if isinstance(row.get("size_bytes"), int)
                else "size unknown")
        return [f"{when}  Result: error, {size}" if row.get("is_error") is True
                else f"{when}  Result: {size}"] + _output_lines(row)
    if kind == "marker":
        return [f"{when}  -- {marker_line(row)} --"]
    if kind == "request":
        return [f"{when}  {request_line(row)}"]
    if kind == "hook":
        return hook_lines(row, when)
    if kind == "limits":
        return [f"{when}  {_limits_line(row)}"]
    if kind == "malformed":
        how = row.get("why") or "malformed"
        if row.get("unterminated"):
            how += ", unterminated"
        return [f"{when}  A line that can't be read ({how})"]
    said = "Unrecognised record" if row.get("recognised") is False else "Record"
    return [f"{when}  {said} {row.get('raw_kind', '')}"]


__all__ = ["TEXT_MAX", "SETS", "OUTPUT_KEEP_CHARS", "WITHHELD_SECRET", "WITHHELD_UNSEEN",
           "AROUND_DEFAULT", "AROUND_MAX", "MOMENT_KINDS", "Moment", "Outputs", "Redact",
           "Redactor", "SecretPath", "Shown", "Turns", "around",
           "cut_message", "cut_output",
           "cut_text",
           "header_row", "last", "lines", "records_around", "redactor", "summary",
           "turns_around",
           "turns_last", "view_row", "whole"]
