"""Records to rows: which records sessions hands over become index rows, and how.

memory parses no harness format. Every record comes from `moxi_sessions.api`, and this
module only decides which of them count and what text each row holds.

**Tier 1** (`Row`, the `rows` table) holds what a person or an agent wrote in the session:

- each message whose role is `user` or `assistant`, that is not a thought (`reasoning`),
  and that sessions' `writer(record)` names as delivered (`DELIVERED_WRITERS`: a
  plugin's, a channel's, a peer's, a coordinator's or a background task's message),
  whatever its meta flag says;
- each other such message that sessions doesn't mark `injected`, that the harness
  doesn't flag as meta, and that is not a compaction summary. A message sessions marks
  `injected` as unknown is kept;
- each tool call, as its summary line and its input.

A message the harness composed (writer `harness`), a compaction summary and a thought
stay out, and so do the subconscious's task notices (below). Each tier 1 row records
its writer, from sessions' `writer(record)`:
`person`, `model` (a tool call's too), `unknown`, one of `DELIVERED_WRITERS`, or the
kind of a message sessions doesn't mark injected.

**Tier 2** (`Tail`, the `tails` table) holds the end of each main-session tool result,
`tail_chars` characters long, with whether the tool failed. A subagent's results give no
tail.

**Redaction, then the cut.** Every text is redacted with `moxi_secrets.redact` and the
configured sets before it is cut to its size, so a cut doesn't leave part of a secret
whose shape no longer matches. A long text is redacted a window at a time, and the window
grows until its redacted form runs at least `MARGIN` characters past the cut, so only a
secret longer than `MARGIN` that straddles the window's edge could leave a part in what is
kept. A text secrets reports it could not scan is stored as its placeholder alone. A
message keeps its first `MESSAGE_CHARS` characters and a tool call its first `TOOL_CHARS`;
a tail keeps its last `tail_chars`. Each cut text says how many characters went.

**A stored cut, trimmed.** A rebuild that redacts again the rows stored under an older
`redact` (`moxi_secrets.REDACT_VERSION`) copies the rows of a source it can't read again,
and a secret the older `redact` let through could straddle such a row's cut, leaving a
fragment no rule matches. `recut_head` and `recut_tail` with `edge_chars` take off, before
they redact again, the text from the stored cut to the first whitespace at least
`edge_chars` characters away, or everything to the text's other end when there is none.
They read past the characters secrets sees through (`moxi_secrets.seen_through`), as
the text still holds them: those count nothing toward `edge_chars`, and none ends the span,
so a control character Python reads as whitespace can't stop it inside a token it splits.

**The secret-path rule.** A tool call is a secret-path call when
`moxi_secrets.secret_path` finds a path in its input: any whitespace-separated word of
any string in it that `moxi_secrets.is_secret_path` names, strings inside lists and
nested objects counted, and a string that holds a JSON object or list read into. Such a
call keeps one line, the tool's name and the path, and loses its input; its
result gives no tail. The path shown is the matched word alone, never a run of text with
whitespace in it, so a heredoc or a patch into a secret file doesn't reach the index.

**Outputs paired by place.** The files of a harness in `PAIRED_BY_PLACE` name no call in a
tool output: sessions tells an output's call by where the two stand, so when a call has no
output, those after it may be taken for another call's. So for such a harness an output
gives a tail only when the nearest response before it made a call with its id, and no
response before it that made a call with that id made one that names a secret path. A line
that can't be read counts as a response, since it may have been one. `Placed` holds what
this asks, from the source's start on, so `convert` is given the same one for every batch
of a read, and the read asks for the kinds `kinds_read` names: every response is seen, one
that said and called nothing included.

**Recall answers.** On Claude Code a recall's fork answers each round as a background
task: Claude Code hands the answer to the main session as a `task` message holding a
`<task-notification>` notice whose `<task-id>`, the notice's first element, is the
fork's agent id. A notice whose task id `convert`'s `recall_fork` names as a recall's
fork is left out, so no search finds an earlier recall's answer, which restates other
sessions' text. A message of several notices keeps the others, and one left with none
gives no row. Every other notice, a subagent's or a background command's, stays.

**Old lines.** With `Policy.not_before` set, a line written before that time gives no row
and no tail. A line with no known time is as old as its session's start (`convert`'s
`started`), and old when that isn't known either. An OpenCode part, a tool call or its
result, is as old as the message it stands in when that is the older of the two, since a
fork writes the parts it copies at the time of the copy and keeps the messages' own; one
with no message before it in its batch is old. A reader who knows that a source's times
say nothing, a Codex thread that holds another's lines, calls every line of it old
(`all_old`). It is the last test before a text is redacted, so all else a line tells is
still noted: a secret-path call keeps its result out though the call is old.
`Converted.left_out` holds the keys left out by it, and `newest` then counts only the rows
and tails made.

**The key.** A row's key names one record: the harness, then the line's own id where the
harness writes one (Claude Code's `uuid`, OpenCode's row id) or else the source and the
line's place in it, then the record's place among the records sessions gives for that
line, counted from 0. A chat uses its app-qualified session id and the message id.
A line a resumed Claude Code session copied from its parent lands once.

Standard library at import; `moxi_secrets` is imported at the first redaction.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

#: The record kinds a read asks sessions for. A record's place among its line's records
#: is counted among these kinds alone, so every read must ask for the same ones.
KINDS = ("message", "tool_call", "tool_result")
#: The kinds that give no row and no key, read only to see every response of a harness in
#: `PAIRED_BY_PLACE`.
RESPONSE_KINDS = ("malformed", "request")

#: How many characters of a message tier 1 keeps.
MESSAGE_CHARS = 16384
#: How many characters of a tool call (its summary line and input) tier 1 keeps.
TOOL_CHARS = 2048
#: How far past the part it keeps a text is redacted, counted in the redacted text: the
#: window redacted grows until its redacted form is this much longer than the part kept,
#: or holds the whole text. Only a secret longer than this that straddles the window's
#: edge could leave a part of itself in the kept part.
MARGIN = 65536

#: How far a trim of a stored cut reaches, in characters other than those secrets sees
#: through: from the cut to the first whitespace at least this far away.
EDGE_CHARS = 64

#: The harnesses whose tool outputs are told apart by their place alone (the module's
#: "Outputs paired by place").
PAIRED_BY_PLACE = frozenset({"antigravity"})

#: A row's kind for a tool call; a message's row takes its role.
TOOL = "tool"
#: The age of a line whose time can't be told: older than any time.
NEVER = float("-inf")
#: The placeholder secrets writes for a text it could not scan.
UNSCANNED = "[REDACTED:unscanned]"


@dataclass(frozen=True)
class Policy:
    """How rows are made: the secrets sets every text is redacted with, how many
    characters of a tool result tier 2 keeps, and the time (seconds since the epoch) from
    which on a line gives a row or a tail, None when every line may (the module's "Old
    lines")."""

    sets: tuple[str, ...]
    tail_chars: int
    not_before: float | None


@dataclass(frozen=True)
class Row:
    """One tier 1 row. `session_id` is the main session's id; `agent_id` the subagent's
    own id, None on a main session's row. `kind` is the message's role or `tool`.
    `writer` is who the record's harness says wrote it (sessions' `writer`)."""

    key: str
    harness: str
    session_id: str
    agent_id: str | None
    label: str | None
    time: float | None
    turn_id: str | None
    kind: str
    text: str
    writer: str | None


@dataclass(frozen=True)
class Tail:
    """One tier 2 row: the end of one main-session tool result."""

    key: str
    harness: str
    session_id: str
    label: str | None
    time: float | None
    turn_id: str | None
    failed: bool
    text: str


@dataclass
class Placed:
    """Which outputs of one read of a source in `PAIRED_BY_PLACE` can be no secret file's
    (the module's "Outputs paired by place"). `response` is the place of the newest
    response seen, `nearest` the ids of its calls and `names_secret` whether one of them
    names a secret path; `beside_secret` holds the ids of the calls of every response that
    made such a call."""

    response: tuple[Any, Any] | None = None
    nearest: set[str] = field(default_factory=set)
    names_secret: bool = False
    beside_secret: set[str] = field(default_factory=set)

    def note(self, record: Any) -> None:
        """Start a new response when `record` is the first of one, or of a line that can't
        be read and so may have been one."""
        if not (record.kind in ("tool_call", "request", "malformed")
                or record.kind == "message" and record.role == "assistant"):
            return
        at = record.at if isinstance(record.at, Mapping) else {}
        place = (at.get("line"), at.get("offset"))
        if place != self.response:
            self.response, self.nearest, self.names_secret = place, set(), False

    def called(self, call_id: str | None, *, is_secret: bool) -> None:
        """Remember a call of the newest response."""
        if call_id is not None:
            self.nearest.add(call_id)
        self.names_secret = self.names_secret or is_secret
        if self.names_secret:
            self.beside_secret |= self.nearest

    def sure(self, call_id: str | None) -> bool:
        """Whether the output with this id, the next in the file, gives a tail."""
        return call_id in self.nearest and call_id not in self.beside_secret


@dataclass
class Converted:
    """What one batch of records gave: the rows, the tails, the call ids found to be
    secret-path calls, the newest record time (None when no record had one), and the keys
    of the rows and tails left out as old, with whose `not_before` set `newest` is the
    newest time of the rows and tails alone."""

    rows: list[Row] = field(default_factory=list)
    tails: list[Tail] = field(default_factory=list)
    secret_calls: set[str] = field(default_factory=set)
    newest: float | None = None
    left_out: set[str] = field(default_factory=set)


# -- redaction and the cut ------------------------------------------------------------

def redact_version() -> int:
    """Which `redact` the installed secrets is: its `REDACT_VERSION`, or 1 for a secrets
    without one."""
    import moxi_secrets

    version = getattr(moxi_secrets, "REDACT_VERSION", 1)
    return version if isinstance(version, int) and not isinstance(version, bool) else 1


def redact(text: str, sets: Iterable[str]) -> str:
    """`text` redacted with `sets`, or the unscanned placeholder alone when secrets
    could not scan it."""
    import moxi_secrets

    done = moxi_secrets.redact(text, tuple(sets))
    if UNSCANNED in done and UNSCANNED not in text:
        return UNSCANNED
    return done


def _redact_window(text: str, limit: int, sets: tuple[str, ...],
                   *, tail: bool) -> tuple[str, int]:
    """The redacted window of `text` that a cut to `limit` characters takes from, and how
    many characters of `text` lie outside it.

    The window starts `MARGIN` characters past `limit` and doubles while its redacted
    form is shorter than `limit + MARGIN` and text remains, so the cut edge stays at
    least `MARGIN` redacted characters inside the window's edge however much redaction
    shrank the window."""
    want = limit + MARGIN
    size = want
    while True:
        if size >= len(text):
            return redact(text, sets), 0
        part = text[-size:] if tail else text[:size]
        clean = redact(part, sets)
        if clean == UNSCANNED or len(clean) >= want:
            return clean, len(text) - size
        size *= 2


def keep_head(text: str, limit: int, sets: Iterable[str]) -> str:
    """`text` redacted, then cut to its first `limit` characters with a marker that says
    how many went: the redacted characters past the cut, and the characters past the
    redacted window."""
    clean, beyond = _redact_window(text, limit, tuple(sets), tail=False)
    if clean == UNSCANNED:
        return clean
    gone = len(clean) + beyond - limit
    if gone <= 0:
        return clean
    return f"{clean[:limit]} [... {gone} more characters cut]"


def keep_tail(text: str, limit: int, sets: Iterable[str]) -> str:
    """`text` redacted, then cut to its last `limit` characters with a marker before
    them that says how many went, counted as `keep_head` counts them."""
    clean, before = _redact_window(text, limit, tuple(sets), tail=True)
    if clean == UNSCANNED:
        return clean
    gone = len(clean) + before - limit
    if gone <= 0:
        return clean
    return f"[... {gone} earlier characters cut] {clean[-limit:]}"


_HEAD_CUT = re.compile(r"(.*) \[\.\.\. ([0-9]+) more characters cut\]", re.S)
_TAIL_CUT = re.compile(r"\[\.\.\. ([0-9]+) earlier characters cut\] (.*)", re.S)


def _edge_head(body: str, edge_chars: int) -> int:
    """Where a head-cut body's kept part ends once its cut edge is trimmed: at the first
    whitespace, back from the end, with at least `edge_chars` counted characters after
    it, or 0 with none."""
    from moxi_secrets import seen_through

    counted = 0
    for position in range(len(body) - 1, -1, -1):
        c = body[position]
        if seen_through(c):
            continue
        if counted >= edge_chars and c.isspace():
            return position
        counted += 1
    return 0


def _edge_tail(body: str, edge_chars: int) -> int:
    """Where a tail-cut body's kept part starts once its cut edge is trimmed: past the
    first whitespace with at least `edge_chars` counted characters before it, or the
    body's end with none."""
    from moxi_secrets import seen_through

    counted = 0
    for position, c in enumerate(body):
        if seen_through(c):
            continue
        if counted >= edge_chars and c.isspace():
            return position + 1
        counted += 1
    return len(body)


def recut_head(text: str, limit: int, sets: Iterable[str], *, edge_chars: int = 0) -> str:
    """A stored head-cut text redacted again with `sets` and cut to `limit`, its marker
    counting what an earlier cut took too. For a row a rebuild copies without its
    record. With `edge_chars`, a text with a stored cut first loses its cut edge (see
    the module's "A stored cut, trimmed"), and the marker counts that too."""
    match = _HEAD_CUT.fullmatch(text)
    body, gone = (match.group(1), int(match.group(2))) if match else (text, 0)
    if match and edge_chars:
        end = _edge_head(body, edge_chars)
        body, gone = body[:end], gone + len(body) - end
    clean = redact(body, tuple(sets))
    if clean == UNSCANNED:
        return clean
    gone += max(0, len(clean) - limit)
    return f"{clean[:limit]} [... {gone} more characters cut]" if gone else clean


def recut_tail(text: str, limit: int, sets: Iterable[str], *, edge_chars: int = 0) -> str:
    """A stored tail redacted again with `sets` and cut to its last `limit` characters,
    as `recut_head` does at the head, its cut edge trimmed first with `edge_chars`."""
    match = _TAIL_CUT.fullmatch(text)
    body, gone = (match.group(2), int(match.group(1))) if match else (text, 0)
    if match and edge_chars:
        start = _edge_tail(body, edge_chars)
        body, gone = body[start:], gone + start
    clean = redact(body, tuple(sets))
    if clean == UNSCANNED:
        return clean
    gone += max(0, len(clean) - limit)
    return f"[... {gone} earlier characters cut] {clean[-limit:]}" if gone else clean


def hide_cut_edges(text: str, mark: str, *, edge_chars: int = EDGE_CHARS) -> str:
    """A stored text with the text near each stored cut replaced by `mark`.

    A text is head-cut when its whole text ends with the marker `keep_head` writes, and
    tail-cut when it opens with the one `keep_tail` writes; a marker anywhere else is
    plain text. From a head marker back to the first whitespace with at least
    `edge_chars` counted characters after it, the marker included, is replaced; from a
    tail marker forward to the first whitespace with at least that many before it, the
    same. With no such whitespace the span runs to the text's other end. Characters
    secrets sees through count nothing, as in `recut_head`."""
    if match := _HEAD_CUT.fullmatch(text):
        body = match.group(1)
        end = _edge_head(body, edge_chars)
        text = f"{body[:end + 1]}{mark}" if end else mark
    if match := _TAIL_CUT.fullmatch(text):
        body = match.group(2)
        start = _edge_tail(body, edge_chars)
        text = f"{mark}{body[start - 1:]}" if start < len(body) else mark
    return text


# -- the key ---------------------------------------------------------------------------

def line_id(record: Any, source_key: str) -> str:
    """The id of the line or row a record came from: the harness's own id for it where
    the harness writes one, else the source and the line's place in it."""
    if record.harness == "claude":
        uuid = record.extra.get("uuid") if isinstance(record.extra, Mapping) else None
        if isinstance(uuid, str) and uuid:
            return f"uuid:{uuid}"
    if record.harness == "chat":
        message_id = record.extra.get("id") if isinstance(record.extra, Mapping) else None
        if isinstance(message_id, str) and message_id:
            return f"{record.session_id}|{message_id}"
    at = record.at if isinstance(record.at, Mapping) else {}
    table, rid = at.get("table"), at.get("id")
    if isinstance(table, str) and rid is not None:
        return f"{table}:{rid}"
    line = at.get("line")
    if isinstance(line, int) and not isinstance(line, bool):
        return f"{source_key}@line:{line}"
    return f"{source_key}@offset:{at.get('offset')}"


def keys(records: Iterable[Any], source_key: str) -> list[str]:
    """Each record's key, in order: the harness, its line's id, and its place among the
    records of that line in this list, counted from 0."""
    places: dict[str, int] = {}
    out = []
    for record in records:
        lid = line_id(record, source_key)
        place = places.get(lid, 0)
        places[lid] = place + 1
        out.append(f"{record.harness}|{lid}|{place}")
    return out


# -- records to rows -------------------------------------------------------------------

#: The writers of a message something delivered into the session, which tier 1 keeps:
#: a plugin's (`hook`, every comms message among them), a channel's, a peer's, a
#: coordinator's and a background task's.
DELIVERED_WRITERS = ("hook", "channel", "peer", "coordinator", "task")
#: The writer of a background task's notice.
TASK_WRITER = "task"
#: Where a notice opens: Claude Code's tag and its first element, the task's id.
_NOTICE = re.compile(r"<task-notification>\s*<task-id>([^<>\s]+)</task-id>")


def _known(value: Any) -> Any:
    """`value`, or None for the sessions' unknown sentinel and anything that is not a
    plain string or number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, str)):
        return value
    return None


def tier_one_message(record: Any, writer: str | None = None) -> bool:
    """Whether a message record belongs in tier 1. `writer` is the record's writer as
    sessions' `writer(record)` names it: a delivered one (`DELIVERED_WRITERS`) is let
    through before the injected and meta tests, which would drop it."""
    if record.role not in ("user", "assistant") or record.reasoning:
        return False
    if writer in DELIVERED_WRITERS:
        return bool(record.text and record.text.strip())
    if record.injected is True:
        return False
    flags = record.flags if isinstance(record.flags, Mapping) else {}
    if flags.get("isMeta") is True or flags.get("isCompactSummary") is True:
        return False
    if flags.get("summary") is True:     # a summary the harness wrote of the session
        return False
    return bool(record.text and record.text.strip())


def without_recall_answers(text: str, recall_fork: Callable[[str], bool]) -> str | None:
    """`text` less each notice whose task id `recall_fork` names a recall's fork, from its
    opening to the next notice's or the text's end; None when it held notices and every
    one was a recall's. A text with no recall's notice comes back as it was."""
    opens = list(_NOTICE.finditer(text))
    if not opens:
        return text
    ends = [m.start() for m in opens[1:]] + [len(text)]
    out, dropped = [text[:opens[0].start()]], False
    for match, end in zip(opens, ends):
        if recall_fork(match.group(1)):
            dropped = True
        else:
            out.append(text[match.start():end])
    if not dropped:
        return text
    return "".join(out) if len(out) > 1 else None


def model_answer(record: Any) -> bool:
    """Whether a record is the model's own answer: a tool call, or an assistant message
    that is not a thought and that the harness didn't make up."""
    if record.kind == "tool_call":
        return True
    return (record.kind == "message" and record.role == "assistant"
            and not record.reasoning and record.injected is not True)


def _input_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _tool_name(record: Any) -> str:
    return record.name if isinstance(record.name, str) and record.name else "?"


def kinds_read(harness: str) -> tuple[str, ...]:
    """The record kinds a read of `harness` that makes rows asks sessions for."""
    return (*KINDS, *RESPONSE_KINDS) if harness in PAIRED_BY_PLACE else KINDS


class _Ages:
    """When each record of one batch was written, for the module's "Old lines"."""

    def __init__(self, started: float | None):
        self.started = NEVER if started is None else started
        #: When the newest OpenCode message of the batch was written.
        self.message = NEVER

    def written(self, record: Any, when: float | None) -> float:
        """When `record`, of time `when`, counts as written; `NEVER` when that can't be
        told. Asked of each record in turn, since a part goes by the message before it."""
        if record.harness != "opencode":
            return self.started if when is None else when
        if isinstance(record.at, Mapping) and record.at.get("table") == "message":
            self.message = self.started if when is None else when
            return self.message
        return self.message if when is None else min(when, self.message)


def convert(records: Iterable[Any], *, source_key: str, main_id: str,
            agent_id: str | None, label: str | None, policy: Policy,
            writer: Callable[[Any], str | None],
            secret_calls: set[str] | frozenset[str] = frozenset(),
            recall_fork: Callable[[str, float | None], bool] | None = None,
            placed: Placed | None = None, started: float | None = None,
            all_old: bool = False) -> Converted:
    """The rows and tails one batch of records gives.

    `main_id` is the main session's id, which every row carries; `agent_id` is the
    subagent's own id for a subagent's records, else None. `writer` is sessions'
    `writer`, which names each row's writer. `secret_calls` holds the call
    ids already known to be secret-path calls of this source, whose results give no
    tail. `recall_fork(task_id, time)` says whether a task id is a recall's fork, for a
    notice of that time (the record's, None when unknown); a `task` message's recall
    notices are left out (the module's "Recall answers"). `placed` is the read's own
    `Placed`, the same one for each of its batches, None when this batch is the whole
    read. `started` is when the session these records belong to began, None when that
    isn't known, and `all_old` says that every one counts as old; both matter only with
    `policy.not_before` set (the module's "Old lines"). A subagent's records give tier 1
    rows only."""
    from moxi_secrets import secret_path

    records = list(records)
    out = Converted()
    known_secret = set(secret_calls)
    placed = Placed() if placed is None else placed
    in_rows = iter(keys([r for r in records if r.kind not in RESPONSE_KINDS], source_key))
    ages = _Ages(started)
    for record in records:
        by_place = record.harness in PAIRED_BY_PLACE
        if by_place:
            placed.note(record)
        if record.kind in RESPONSE_KINDS:
            continue
        key = next(in_rows)
        when = _known(record.time)
        if isinstance(when, (int, float)) and policy.not_before is None:
            out.newest = when if out.newest is None else max(out.newest, when)
        common = {"key": key, "harness": record.harness, "session_id": main_id,
                  "label": label, "time": float(when) if isinstance(when, (int, float))
                  else None, "turn_id": None if _known(record.turn_id) is None
                  else str(record.turn_id)}
        is_old = policy.not_before is not None and (
            all_old or ages.written(record, common["time"]) < policy.not_before)
        if record.kind == "message":
            wrote = writer(record)
            if not tier_one_message(record, wrote):
                continue
            body = record.text
            at = common["time"]
            if wrote == TASK_WRITER and recall_fork is not None:
                body = without_recall_answers(body, lambda tid, at=at: recall_fork(tid, at))
                if body is None or not body.strip():
                    continue
            if is_old:
                out.left_out.add(key)
                continue
            text = keep_head(body, MESSAGE_CHARS, policy.sets)
            out.rows.append(Row(**common, agent_id=agent_id, kind=record.role, text=text,
                                writer=wrote))
        elif record.kind == "tool_call":
            name = _tool_name(record)
            path = secret_path(record.input)
            call_id = _known(record.call_id)
            if by_place:
                placed.called(None if call_id is None else str(call_id),
                              is_secret=path is not None)
            if path is not None:
                if call_id is not None:
                    known_secret.add(str(call_id))
                    out.secret_calls.add(str(call_id))
            if is_old:
                out.left_out.add(key)
                continue
            if path is not None:
                text = keep_head(f"{name}({path})", TOOL_CHARS, policy.sets)
            else:
                summary = record.summary or f"{name}()"
                body = _input_text(record.input)
                text = keep_head(f"{summary}\n{body}" if body else summary, TOOL_CHARS,
                                 policy.sets)
            out.rows.append(Row(**common, agent_id=agent_id, kind=TOOL, text=text,
                                writer=writer(record)))
        elif record.kind == "tool_result":
            if agent_id is not None:
                continue
            call_id = _known(record.call_id)
            if call_id is not None and str(call_id) in known_secret:
                continue
            if by_place and not placed.sure(None if call_id is None else str(call_id)):
                continue
            output = record.output if isinstance(record.output, str) else ""
            if not output.strip():
                continue
            if is_old:
                out.left_out.add(key)
                continue
            text = keep_tail(output, policy.tail_chars, policy.sets)
            out.tails.append(Tail(**common, failed=record.is_error is True, text=text))
    if policy.not_before is not None:
        out.newest = max((made.time for made in (*out.rows, *out.tails)
                          if made.time is not None), default=None)
    return out


__all__ = ["KINDS", "MESSAGE_CHARS", "TOOL_CHARS", "MARGIN", "EDGE_CHARS",
           "PAIRED_BY_PLACE", "RESPONSE_KINDS", "TOOL", "UNSCANNED", "Policy", "Row", "Tail",
           "Placed", "Converted", "redact_version", "redact", "keep_head", "keep_tail", "recut_head",
           "recut_tail", "hide_cut_edges",
           "line_id", "keys", "DELIVERED_WRITERS", "TASK_WRITER", "tier_one_message",
           "without_recall_answers", "model_answer", "kinds_read", "convert"]
