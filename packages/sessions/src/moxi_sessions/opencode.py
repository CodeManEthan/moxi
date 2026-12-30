"""OpenCode's database: how its rows map into the one shape, read from one snapshot.

OpenCode keeps its sessions in one SQLite database (`opencode.db`, in WAL mode), in one
of two stores. OpenCode 1 writes a `session` row per session, a `message` row per user or
assistant message, and a `part` row per piece of a message (its text, a thought, a tool
call, the start and finish of each model step). OpenCode 2 writes a `session_v2` row per
session, a `session_message` row per message of any type (each assistant message is one
model step), and a `session_part` row per piece of an assistant message, keyed by its
message and its `ordinal`. A database OpenCode 1 used before OpenCode 2 holds both stores,
each with its own sessions. This module owns how those rows are read and what records
they make. Which records count for anything is the caller's.

**The stores** (`STORES`). The reader looks for `session_v2` first, then `session`, and
reads every store it finds: a listing holds the sessions of both, each once (the 2.x row
where both hold one id), and a session is read from the store that holds it. A database
with neither table raises `UnknownSchema`.

**The connection.** `connect` opens the database read only (`mode=ro`), with a 200 ms
busy timeout and `isolation_level=None`, so the reader issues `BEGIN` and `COMMIT` itself.
It never opens with `immutable=1`, which would read a live WAL database wrong. Its
authorizer (`authorize`) allows exactly: `SELECT`; reads of the tables of both stores
(`TABLES`); `PRAGMA table_info` on those; `BEGIN`, `COMMIT` and `ROLLBACK`; and the
function `count`. It denies everything else, because the database also holds accounts and
credentials, which sessions has no reason to read. A later reader that needs another table
or function adds it to `TABLES` or `FUNCTIONS`, and the test kit runs every statement the
reader runs under the authorizer.

**One snapshot.** Every read runs inside one read transaction (`Snapshot`), so a session's
row and all its messages and parts come from the same state of the database, and checks
the columns it reads (`COLUMNS`) before it reads them.

**What a failed read raises.** Every failure is an `Unreadable`, and three kinds of it
are told apart, so a caller can say which went wrong: `MissingSession` when the database
holds no row for the session; `UnknownSchema` when a table or column the reader reads is
missing, the sign of an OpenCode that changed its database; and `QueryFailed` when the
database opened but a read of it failed (locked past the busy timeout, or not a database
at all). A database that is missing or cannot be opened raises plain `Unreadable`.

**Order.** Records of one session come with its messages by `(time_created, id)` and each
message's parts by `id` (on 2.x: messages by `seq`, parts by `ordinal`), the order
OpenCode's own indexes give. A record's `at` is `{"table": t, "id": id}`, the row's own
`id`, never its rowid: SQLite hands a rowid out again once the rows after it are deleted.
A 2.x part has no id of its own, so its `at` id is `<message id>:<ordinal>`.

**The mapping** (`message_records`):

* a user message is a **message** with `model` (the `providerID` and `modelID` it asked
  for, as written) and its text parts joined into `text`; it is `injected` when every
  text part is one OpenCode marked `synthetic`, which the join would otherwise lose;
* an assistant message is a **message**, and each model step in it is one **request**: a
  `step-start` part opens it (`start_time`), a `step-finish` part closes it (`time`, the
  tokens, `cost_usd`). Its `request_id` is the `step-start` part's id, so it stays the same
  once the step finishes; a step with no `step-start` takes its `step-finish` part's id. A
  step still open has `final` false and unknown tokens. The message's own creation time
  rides on each of its requests as `extra["message_time"]`;
* OpenCode counts five token classes apart (records of its totals add all five), so
  `input_tokens` is `input + cache.read + cache.write` and `output_tokens` is `output +
  reasoning`, with `reasoning_output_tokens` the reasoning alone;
* a `tool` part is a **tool_call**, and also a **tool_result** once its state holds an
  output or an error; a `reasoning` part is a message with `reasoning` true;
* an assistant message by the `compaction` agent, or with `summary` true, also gives a
  **marker** `compaction`;
* any other part is **other**, `recognised` when its type is in `KNOWN_PART_TYPES`; a row
  whose `data` is not a JSON object is **malformed**.

The `agent`, `mode`, `finish` and `error` an assistant message carries stay in the
message's `extra`, and its booleans (`summary`) in `flags`. Records of a child session (a
subagent's) carry the child's id as `agent_id` as well as `session_id`.

**The 2.x mapping** (`message_records_2`), by the message row's `type`:

* `user` is a **message** with the text it holds; `synthetic` (text OpenCode or the host
  put in, a subagent's result, a fork's notice) is a user **message** that is `injected`.
  Each opens a turn: its id is the `turn_id` of the rows after it, up to the next;
* `assistant` is a **message** whose `text` joins its text parts, and is itself one
  **request** (its `request_id` the message id): `start_time` its `time.created`, `time`
  its `time.completed`, the tokens and `cost` its own, `final` once it is completed or
  has a `finish`. Its tokens are counted as on 1.x. A `reasoning` part is a message with
  `reasoning` true, a `tool` part a **tool_call**, and a **tool_result** once its state is
  `completed` or `error` (the output its text content joined, or the error's message);
* `compaction` is an assistant **message** (`raw_kind` `message/compaction`, its text the
  summary) and a **request** once it carries tokens, and a **marker** `compaction` once
  its `status` is `completed`;
* any other type (`idle`, `system`, `skill`, `shell`, `agent-switched`, `model-switched`,
  `location-switched`, or one this reader doesn't know) is **other**, `recognised` when
  its type is in `KNOWN_MESSAGE_TYPES_2`, and so is a part of a type not in
  `KNOWN_PART_TYPES_2`. A row whose `data` is not a JSON object is **malformed**.

A 2.x message with no part rows holds its content itself, in `data.content` (OpenCode 2
copies a 1.x session so, under the same ids): its text, reasoning and tool items are read
as its parts would be, in order, each with `at` `{"table": "session_message.content",
"id": "<message id>:<index>"}`. Parts win where a message has any. A compaction's request,
which holds no `time.completed`, ends at its row's `time_updated`.

A 2.x subagent's session has its parent in `parent_id`, as on 1.x. A fork is a session of
its own with no parent (its source is in `fork_session_id`, which is not a parent), so it
lists and reads as a top-level session, as a 1.x fork does.

**The forward cursor** (`since`, `Cursor`). The rule: the cursor never depends on a value
SQLite may reuse, and a read returns, whole, every message whose row or any of whose parts
is new or changed since the cursor, and no other message. OpenCode stamps `time_updated`
on every insert and update, so the cursor keeps the highest `time_updated` read over
messages and parts, the ids of the rows stamped exactly that, and the highest message
`id` read (OpenCode's message ids grow with time). A row stamped from a clock stepped back
past the cursor is not seen until it changes again, unless it is a new message by `id`.
`gone` counts the message rows read earlier that are no longer there, and every row of a
store read earlier that the database no longer holds. A database with a 2.x store keeps
the same marks for that store apart (`Cursor.second`). In a read of the whole database a
2.x message whose id the 1.x store also holds (a session OpenCode 2 copied) comes once,
from the 1.x store, which holds its real steps; once the 1.x row is gone, `gone` says so
and a whole read takes the copy. A read of one session reads its 2.x rows.

On 2.x, `m` and its count look only at ordinary message ids (`msg_` and no other
underscore), which grow with time. A fork's rows don't: its notice is
`msg_fork_notice_<session id>` and its copies `msg_<id>_<seq>`, which sort above the
ordinary ids, or below them where a later fork's id is smaller. They are counted apart, by
group (`Mark.forks`: a copy's `msg_<id>`, a notice alone), and a group that is new or whose
count moved is read again whole, whatever stamps its rows carry; a group whose count fell
adds the rows it lost to `gone`. Finding the ordinary ids takes one scan of the store's
message ids per read that reads, in Python, since the authorizer allows no `GLOB` or
`LIKE`. What stays unseen: within one fork's group, rows deleted and as many
added between two reads; OpenCode writes a fork's copies once, so only a revert of one
copy and the same number of new copies under the same `msg_<id>` would.

sqlite3 is imported on first use, so importing this module costs nothing until a read.
"""

from __future__ import annotations

import bisect
import json
import os
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import Unreadable
from .shape import (BAD_STRUCTURE, NOT_OBJECT, OPENCODE, UNDECODABLE, UNKNOWN, VIA_SKILL,
                    Malformed, Marker, Message, Other, Record, Request, SkillLoad,
                    ToolCall, ToolResult, tool_summary)

#: The OpenCode versions whose rows the mapping was checked against.
CHECKED_VERSIONS = ("1.18.34", "2.7.0")

#: OpenCode 2's store.
STORE_2 = "opencode-2"

#: OpenCode 1's store.
STORE_1 = "opencode-1"

#: Each store's session, message and part tables, in the order the reader looks for the
#: stores: OpenCode 2's first.
STORES: Mapping[str, tuple[str, str, str]] = {
    STORE_2: ("session_v2", "session_message", "session_part"),
    STORE_1: ("session", "message", "part"),
}

#: The tables the reader reads, the only ones its authorizer lets it read.
TABLES = ("session", "message", "part", "session_v2", "session_message", "session_part")

#: The SQL functions the authorizer lets the reader call.
FUNCTIONS = frozenset({"count"})

#: The transaction statements the authorizer lets the reader issue.
TRANSACTIONS = frozenset({"BEGIN", "COMMIT", "ROLLBACK"})

#: The columns the reader reads from each table, checked before every read of it.
COLUMNS: Mapping[str, tuple[str, ...]] = {
    "session": ("id", "parent_id", "title", "directory", "version", "model", "agent",
                "revert", "tokens_input", "tokens_output", "tokens_reasoning",
                "tokens_cache_read", "tokens_cache_write", "cost", "time_created",
                "time_updated", "time_compacting"),
    "message": ("id", "session_id", "time_created", "time_updated", "data"),
    "part": ("id", "message_id", "session_id", "time_created", "time_updated", "data"),
    "session_v2": ("id", "parent_id", "title", "directory", "version", "model", "agent",
                   "revert", "tokens_input", "tokens_output", "tokens_reasoning",
                   "tokens_cache_read", "tokens_cache_write", "cost", "time_created",
                   "time_updated", "time_compacting"),
    "session_message": ("id", "session_id", "type", "seq", "time_created", "time_updated",
                        "data"),
    "session_part": ("message_id", "session_id", "ordinal", "type", "call_id",
                     "time_created", "time_updated", "data"),
}

#: The session row's token and cost totals, as OpenCode adds them up.
TOTALS = ("tokens_input", "tokens_output", "tokens_reasoning", "tokens_cache_read",
          "tokens_cache_write", "cost")

#: The busy timeout, so a read waits briefly on OpenCode's own writer instead of failing.
BUSY_MS = 200

#: The part types OpenCode 1.18.34 writes.
KNOWN_PART_TYPES = frozenset({"text", "reasoning", "tool", "step-start", "step-finish",
                              "file", "agent", "subtask", "snapshot", "patch", "retry",
                              "compaction"})

#: The message types OpenCode 2.7.0 writes.
KNOWN_MESSAGE_TYPES_2 = frozenset({"user", "synthetic", "system", "skill", "shell",
                                   "assistant", "compaction", "idle", "agent-switched",
                                   "model-switched", "location-switched"})

#: The part types OpenCode 2.7.0 writes in an assistant message.
KNOWN_PART_TYPES_2 = frozenset({"text", "reasoning", "tool"})

#: How a read back over a session ends: it always reaches the session's first record, as
#: a file read back to its first line ends `start`.
BACK_ENDED = "start"

#: Ids handed to one `IN (...)` list at most.
_CHUNK = 500


class MissingSession(Unreadable):
    """The database was read and holds no row for the session."""

    def __init__(self, session_id: str, path: str | Path):
        super().__init__(f"no session {session_id} in {path}")
        self.session_id = session_id


class UnknownSchema(Unreadable):
    """The database opened, but a table or column the reader reads is not in it: the
    database is not in a shape the reader knows, most likely from a newer OpenCode."""


class QueryFailed(Unreadable):
    """The database opened, but a read of it failed: it stayed locked past the busy
    timeout, or the file is not a database. `error` is SQLite's own words."""

    def __init__(self, path: str | Path, error: str):
        super().__init__(f"the OpenCode database {path} could not be read ({error})")
        self.error = error


def _sqlite():
    import sqlite3
    return sqlite3


# --- the connection ---------------------------------------------------------------------

def _windows_read_only_uri(path: str) -> str:
    r"""SQLite's read-only URI for an absolute Windows drive, UNC or long path.

    A long path keeps its `\\?\` prefix in the URI path, so a path over the ordinary
    path-length limit stays readable. SQLite still resolves the name itself: one ending
    in a dot opens the file of that name without the dot, prefix or not.
    """
    from urllib.parse import quote

    prefix = "file://" if path.startswith("\\\\") else "file:///"
    return prefix + quote(path.replace("\\", "/"), safe="/:") + "?mode=ro"


def _read_only_uri(path: Path) -> str:
    """SQLite's read-only URI for `path`, including Windows long and UNC forms."""
    path = path.absolute()
    if os.name != "nt":
        return path.as_uri() + "?mode=ro"
    # Keep a UNC name in the URI path. A `file://server/...` authority is not a UNC name
    # to SQLite when the server is `localhost`; SQLite discards that authority and opens
    # a local `/share/...` path instead.
    return _windows_read_only_uri(str(path))


def authorize(action: int, arg1: str | None, arg2: str | None, _db: str | None,
              _source: str | None) -> int:
    """The authorizer every connection runs under: the reads, pragmas, transaction
    statements and functions listed in the module docstring, and nothing else."""
    sqlite3 = _sqlite()
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and arg1 in TABLES:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and arg1 == "table_info" and arg2 in TABLES:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_TRANSACTION and arg1 in TRANSACTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and arg2 in FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect(path: str | Path):
    """The database at `path`, read only, with the busy timeout and the authorizer, in
    autocommit so the caller issues its own `BEGIN`. Raises Unreadable."""
    sqlite3 = _sqlite()
    path = Path(path)
    if not path.is_file():
        raise Unreadable(f"the OpenCode database {path} is missing")
    if not os.access(path, os.R_OK):
        raise Unreadable(f"the OpenCode database {path} cannot be read")
    try:
        conn = sqlite3.connect(_read_only_uri(path), uri=True,
                               timeout=BUSY_MS / 1000, isolation_level=None)
    except sqlite3.Error as exc:
        raise Unreadable(f"the OpenCode database {path} could not be opened ({exc})") from exc
    conn.set_authorizer(authorize)
    return conn


# --- rows into records ------------------------------------------------------------------

def _seconds(ms: Any) -> Any:
    """Epoch milliseconds as written, in epoch seconds; else `UNKNOWN`."""
    if isinstance(ms, (int, float)) and not isinstance(ms, bool):
        return ms / 1000
    return UNKNOWN


def _count(obj: Any, key: str) -> Any:
    """A token count written under `key`, else `UNKNOWN`."""
    value = obj.get(key) if isinstance(obj, dict) else None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return UNKNOWN


def _number(obj: Any, key: str) -> Any:
    value = obj.get(key) if isinstance(obj, dict) else None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return UNKNOWN


def _text(obj: dict, key: str) -> Any:
    """A string written under `key`; None for a null; else `UNKNOWN`."""
    value = obj.get(key, UNKNOWN)
    return value if value is None or isinstance(value, str) else UNKNOWN


def _sum(*values: Any) -> Any:
    return sum(values) if UNKNOWN not in values else UNKNOWN


def _decode(raw: Any) -> tuple[dict | None, str | None]:
    """A row's `data` as `(object, None)`, or `(None, why)`."""
    if not isinstance(raw, (str, bytes)):
        return None, UNDECODABLE
    try:
        obj = json.loads(raw)
    except ValueError:
        return None, UNDECODABLE
    if not isinstance(obj, dict):
        return None, NOT_OBJECT
    return obj, None


def _bytes(raw: Any) -> bytes:
    if isinstance(raw, bytes):
        return raw
    return str(raw).encode("utf-8", "replace") if raw is not None else b""


def _row(columns: tuple[str, ...], row: tuple, data: Any) -> dict:
    """A row as `raw`: its columns by name, `data` decoded where it decodes."""
    out = dict(zip(columns, row))
    out["data"] = data
    return out


#: The keys of a message's `data` the mapping names, by role; the rest go to `extra`.
_NAMED_MESSAGE = {
    "user": frozenset({"role", "time", "model"}),
    "assistant": frozenset({"role", "time", "parentID", "modelID", "providerID", "tokens",
                            "cost"}),
}
_NAMED_STEP = frozenset({"type", "tokens", "cost"})
_NAMED_PART = frozenset({"type", "text", "time", "tool", "callID", "state"})
_SKILL_DIR = re.compile(r"^Base directory for this skill:\s*(.+?)\s*$", re.M)


def _absolute_dir(value: Any) -> str | None:
    """An absolute skill folder as OpenCode wrote it, else None."""
    if not isinstance(value, str) or not value:
        return None
    if value.startswith(("/", "\\\\")) or re.match(r"^[A-Za-z]:[\\/]", value):
        return value
    return None


def _skill_part(message: tuple, message_data: Mapping[str, Any],
                context: Mapping[str, Any], prow: tuple, pdata: Mapping[str, Any],
                state: Mapping[str, Any]) -> SkillLoad | None:
    """A `skill` tool part as one load. A fork keeps its `callID` and the message's
    creation time, so both form the id while its new message and part ids do not."""
    if pdata.get("tool") != "skill":
        return None
    call_id = pdata.get("callID")
    tool_input = state.get("input")
    if not isinstance(call_id, str) or not call_id or not isinstance(tool_input, Mapping):
        return None
    name = tool_input.get("name")
    metadata = state.get("metadata")
    metadata = metadata if isinstance(metadata, Mapping) else {}
    if not isinstance(name, str) or not name:
        name = metadata.get("name")
    if not isinstance(name, str) or not name:
        name = None
    skill_dir = _absolute_dir(metadata.get("dir"))
    if skill_dir is None:
        skill_dir = _absolute_dir(metadata.get("directory"))
    if skill_dir is None:
        skill_dir = _absolute_dir(state.get("directory"))
    output = state.get("output")
    if skill_dir is None and isinstance(output, str):
        found = _SKILL_DIR.search(output)
        skill_dir = _absolute_dir(found.group(1)) if found is not None else None
    status = state.get("status")
    final = status in ("completed", "error")
    ok = status == "completed" if final else None
    message_time = message_data.get("time")
    created = message_time.get("created") if isinstance(message_time, Mapping) else None
    if not _is_int(created):
        created = message[2]
    return SkillLoad(
        harness=OPENCODE, session_id=context["session_id"],
        agent_id=context["agent_id"], at={"table": "part", "id": prow[0]},
        time=_seconds(prow[3]), turn_id=context["turn_id"], raw_kind="part/tool",
        name=name, dir=skill_dir, via=VIA_SKILL,
        id=f"{call_id}:{created}", copy=False, ok=ok, final=final)  # noqa: MX7 -- an id, not shown


def _injected(role: str, data: dict, synthetic: list[bool]) -> Any:
    """Whether something other than the person at the prompt submitted a message.

    OpenCode writes no submitter on a message. What it does write is `synthetic` on a
    text part it added itself, and `summary` on an assistant message it wrote to sum up
    the session. A user message whose text parts are all synthetic is true; any other user
    message is unknown, one with no text part included. The model's own message is
    false unless it is a summary. `synthetic` holds, for each of the message's text parts
    in order, whether OpenCode marked it."""
    if role == "assistant":
        return data.get("summary") is True
    if role == "user" and synthetic and all(synthetic):
        return True
    return UNKNOWN


def _step(message: dict, start: tuple | None, finish: tuple | None,
          *, keep_raw: bool) -> Request:
    """One model step's request. `start` and `finish` are `(row, data)` of its
    `step-start` and `step-finish` parts; one of them is set."""
    own_row, own = finish if finish is not None else start
    tokens = own.get("tokens") if finish is not None else None
    cache = tokens.get("cache") if isinstance(tokens, dict) else None
    fresh, output = _count(tokens, "input"), _count(tokens, "output")
    reasoning = _count(tokens, "reasoning")
    read, written = _count(cache, "read"), _count(cache, "write")
    extra = {key: value for key, value in own.items() if key not in _NAMED_STEP}
    extra["message_time"] = message["time"]
    return Request(
        harness=OPENCODE, session_id=message["session_id"], agent_id=message["agent_id"],
        at={"table": "part", "id": own_row[0]},
        time=_seconds(finish[0][3]) if finish is not None else UNKNOWN,
        turn_id=message["turn_id"],
        raw_kind=f"part/{own.get('type')}",
        extra=extra,
        raw=_row(COLUMNS["part"], own_row, own) if keep_raw else None,
        request_id=(start or finish)[0][0],
        model=message["model"],
        provider=message["provider"],
        input_tokens=_sum(fresh, read, written),
        cache_read_input_tokens=read,
        cache_creation_input_tokens=written,
        output_tokens=_sum(output, reasoning),
        reasoning_output_tokens=reasoning,
        cost_usd=_number(own, "cost") if finish is not None else UNKNOWN,
        start_time=_seconds(start[0][3]) if start is not None else UNKNOWN,
        sidechain=False,
        synthetic=False,
        final=finish is not None,
    )


def message_records(message: tuple, parts: Iterable[tuple], *, agent_id: str | None = None,
                    keep_raw: bool = False, skill_loads: bool = False) -> list[Record]:
    """One message row and its part rows as records, in order: the message, then its
    parts' records by part `id`, a step's request where the step finishes (an open step's
    at the end), and a compaction marker last.

    `message` is a row of `COLUMNS["message"]`, `parts` rows of `COLUMNS["part"]` in `id`
    order. `agent_id` is the subagent's id for a child session's rows. A message whose
    `data` is not an object is one malformed record standing for the message and its text;
    its other parts still map.
    """
    mid, session_id, created, _updated, raw = message
    parts = list(parts)
    data, why = _decode(raw)
    at = {"table": "message", "id": mid}
    common = {"harness": OPENCODE, "session_id": session_id, "agent_id": agent_id,
              "at": at, "time": _seconds(created)}
    out: list[Record] = []
    role = data.get("role") if data is not None else None
    if data is None:
        out.append(Malformed(**common, raw_kind="message", raw=_bytes(raw), why=why))
        data = {}
    elif not isinstance(role, str):
        out.append(Malformed(**common, raw_kind="message", raw=_bytes(raw),
                             why=BAD_STRUCTURE))
    turn_id = mid if role == "user" else _text(data, "parentID")
    if turn_id is None:
        turn_id = UNKNOWN
    context = {"session_id": session_id, "agent_id": agent_id, "turn_id": turn_id,
               "time": common["time"],
               "model": _text(data, "modelID"), "provider": _text(data, "providerID")}

    texts: list[str] = []
    marked: list[bool] = []
    kinds: list[str] = []
    after: list[Record] = []
    open_step: tuple | None = None
    for prow in parts:
        pdata, pwhy = _decode(prow[5])
        pcommon = {"harness": OPENCODE, "session_id": session_id, "agent_id": agent_id,
                   "at": {"table": "part", "id": prow[0]}, "time": _seconds(prow[3]),
                   "turn_id": turn_id}
        if pdata is None:
            after.append(Malformed(**pcommon, raw_kind="part", raw=_bytes(prow[5]),
                                   why=pwhy))
            continue
        ptype = pdata.get("type")
        if not isinstance(ptype, str):
            after.append(Malformed(**pcommon, raw_kind="part", raw=_bytes(prow[5]),
                                   why=BAD_STRUCTURE))
            continue
        kinds.append(ptype)
        pcommon["raw_kind"] = f"part/{ptype}"
        pcommon["extra"] = {key: value for key, value in pdata.items()
                            if key not in _NAMED_PART}
        pcommon["raw"] = _row(COLUMNS["part"], prow, pdata) if keep_raw else None
        if ptype == "text":
            if isinstance(pdata.get("text"), str):
                texts.append(pdata["text"])
            marked.append(pdata.get("synthetic") is True)
        elif ptype == "reasoning":
            thought = pdata.get("text")
            after.append(Message(**pcommon, role=role if isinstance(role, str) else UNKNOWN,
                                 reasoning=True,
                                 text=thought if isinstance(thought, str) else "",
                                 content_kinds=(ptype,), synthetic=False,
                                 injected=False if role == "assistant" else UNKNOWN))
        elif ptype == "tool":
            state = pdata.get("state")
            if not isinstance(state, dict):
                after.append(Malformed(**{**pcommon, "raw": _bytes(prow[5])},
                                       why=BAD_STRUCTURE))
                continue
            name, tool_input = _text(pdata, "tool"), state.get("input")
            call_id = _text(pdata, "callID")
            after.append(ToolCall(**pcommon, call_id=call_id, name=name, input=tool_input,
                                  summary=tool_summary(name, tool_input)))
            if skill_loads:
                load = _skill_part(message, data, context, prow, pdata, state)
                if load is not None:
                    after.append(load)
            output = state.get("output")
            if not isinstance(output, str) and state.get("status") == "error":
                output = state.get("error")
            if isinstance(output, str):
                ended = state.get("time")
                after.append(ToolResult(
                    **{**pcommon, "time": _seconds(ended.get("end"))
                       if isinstance(ended, dict) else UNKNOWN},
                    call_id=call_id, output=output,
                    is_error=state.get("status") == "error",
                    size_bytes=len(output.encode("utf-8", "replace"))))
        elif ptype == "step-start":
            if open_step is not None:
                after.append(_step(context, open_step, None, keep_raw=keep_raw))
            open_step = (prow, pdata)
        elif ptype == "step-finish":
            after.append(_step(context, open_step, (prow, pdata), keep_raw=keep_raw))
            open_step = None
        else:
            after.append(Other(**pcommon, recognised=ptype in KNOWN_PART_TYPES))
    if open_step is not None:
        after.append(_step(context, open_step, None, keep_raw=keep_raw))

    if isinstance(role, str):
        named = _NAMED_MESSAGE.get(role, frozenset({"role"}))
        flags = {key: value for key, value in data.items() if isinstance(value, bool)}
        mcommon = {**common, "turn_id": turn_id, "raw_kind": f"message/{role}",
                   "extra": {key: value for key, value in data.items()
                             if key not in named and key not in flags},
                   "raw": _row(COLUMNS["message"], message, data) if keep_raw else None}
        if role in ("user", "assistant"):
            out.append(Message(**mcommon, role=role, text="\n".join(texts),
                               content_kinds=tuple(kinds),
                               model=data["model"] if role == "user" and "model" in data
                               else UNKNOWN,
                               flags=flags, synthetic=False,
                               injected=_injected(role, data, marked)))
        else:
            out.append(Other(**mcommon, recognised=False))
    out.extend(after)
    if role == "assistant" and (data.get("agent") == "compaction"
                                or data.get("summary") is True):
        out.append(Marker(**common, turn_id=turn_id, raw_kind="message/assistant",
                          marker="compaction",
                          fields={"trigger": UNKNOWN, "pre_tokens": UNKNOWN}))
    return out


# --- 2.x rows into records --------------------------------------------------------------

#: The 2.x message types that open a turn.
_TURN_TYPES_2 = frozenset({"user", "synthetic"})
#: The keys of a 2.x message's `data` the mapping names, by type; the rest go to `extra`.
_NAMED_2 = {
    "user": frozenset({"time", "text"}),
    "synthetic": frozenset({"time", "text"}),
    "assistant": frozenset({"time", "model", "content", "tokens", "cost"}),
    "compaction": frozenset({"time", "model", "summary", "tokens", "cost"}),
}
_NAMED_PART_2 = frozenset({"type", "text", "id", "name", "state", "time"})


#: An ordinary 2.x message id, one that grows with time.
_PLAIN_ID_2 = re.compile(r"msg_[0-9A-Za-z]+")

#: Where a 2.x message keeps the content it holds itself (`at`'s table for its items).
_CONTENT_2 = "session_message.content"


def _part_id(prow: tuple) -> str:
    """A 2.x part's id: its message's id and its ordinal."""
    return f"{prow[0]}:{prow[2]}"


def _tool_output(state: Mapping[str, Any]) -> Any:
    """A 2.x tool's output: the text of its `content` joined; an error's message when it
    failed with none; else None."""
    content = state.get("content")
    texts = [item["text"] for item in content
             if isinstance(item, dict) and isinstance(item.get("text"), str)] \
        if isinstance(content, list) else []
    if texts or isinstance(content, list) and state.get("status") == "completed":
        return "".join(texts)
    error = state.get("error")
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"]
    if isinstance(error, str):
        return error
    return None


def _request_2(message: tuple, data: Mapping[str, Any], context: Mapping[str, Any],
               *, keep_raw: bool) -> Request:
    """A 2.x assistant or compaction message as its one request. A compaction that ended
    holds no `time.completed`, so its row's own `time_updated` is taken as its end."""
    mid, created = message[0], message[4]
    when = data.get("time") if isinstance(data.get("time"), dict) else {}
    tokens = data.get("tokens")
    cache = tokens.get("cache") if isinstance(tokens, dict) else None
    fresh, output = _count(tokens, "input"), _count(tokens, "output")
    reasoning = _count(tokens, "reasoning")
    read, written = _count(cache, "read"), _count(cache, "write")
    final = _is_int(when.get("completed")) or isinstance(data.get("finish"), str) \
        or data.get("status") in ("completed", "failed")
    start = when.get("created") if _is_int(when.get("created")) else created
    ended = when.get("completed")
    if not _is_int(ended) and message[2] == "compaction" and final:
        ended = message[5]
    extra = {key: value for key, value in data.items()
             if key not in ("time", "content", "tokens", "cost", "model", "summary")}
    extra["message_time"] = _seconds(start)
    return Request(
        harness=OPENCODE, session_id=context["session_id"], agent_id=context["agent_id"],
        at={"table": "session_message", "id": mid},
        time=_seconds(ended) if _is_int(ended) else UNKNOWN,
        turn_id=context["turn_id"], raw_kind=f"message/{message[2]}", extra=extra,
        raw=_row(COLUMNS["session_message"], message, data) if keep_raw else None,
        request_id=mid, model=context["model"], provider=context["provider"],
        input_tokens=_sum(fresh, read, written) if final else UNKNOWN,
        cache_read_input_tokens=read if final else UNKNOWN,
        cache_creation_input_tokens=written if final else UNKNOWN,
        output_tokens=_sum(output, reasoning) if final else UNKNOWN,
        reasoning_output_tokens=reasoning if final else UNKNOWN,
        cost_usd=_number(data, "cost") if final else UNKNOWN,
        start_time=_seconds(start), sidechain=False, synthetic=False, final=final)


def _pieces_2(message: tuple, data: Mapping[str, Any], parts: Iterable[tuple], *,
              keep_raw: bool) -> Iterator[tuple]:
    """The pieces of a 2.x assistant or compaction message, each as `(at, time, data,
    why, raw bytes, raw row)`: its `session_part` rows when it has any, else the items of
    its own `data.content`, where OpenCode 2 keeps the content of a message it copied
    from OpenCode 1's store. An item's `at` is `{"table": "session_message.content",
    "id": "<message id>:<index>"}`, its time its own `time.created`, else the message's."""
    parts = list(parts)
    for prow in parts:
        pdata, pwhy = _decode(prow[7])
        yield ({"table": "session_part", "id": _part_id(prow)}, _seconds(prow[5]), pdata,
               pwhy, _bytes(prow[7]),
               _row(COLUMNS["session_part"], prow, pdata) if keep_raw and pdata is not None
               else None)
    content = data.get("content")
    if parts or not isinstance(content, list):
        return
    for index, item in enumerate(content):
        where = {"table": _CONTENT_2, "id": f"{message[0]}:{index}"}
        raw = json.dumps(item, separators=(",", ":")).encode("utf-8")
        if not isinstance(item, dict):
            yield where, _seconds(message[4]), None, NOT_OBJECT, raw, None
            continue
        when = item.get("time")
        created = when.get("created") if isinstance(when, dict) else None
        yield (where, _seconds(created if _is_int(created) else message[4]), item, None,
               raw, {"table": _CONTENT_2, "message_id": message[0], "index": index,
                     "data": item} if keep_raw else None)


def message_records_2(message: tuple, parts: Iterable[tuple], *, turn_id: Any,
                      agent_id: str | None = None,
                      keep_raw: bool = False) -> list[Record]:
    """One 2.x message row and its part rows as records, in order: the message, its
    parts' records by `ordinal`, its request, and a compaction marker last.

    `message` is a row of `COLUMNS["session_message"]`, `parts` rows of
    `COLUMNS["session_part"]` in `ordinal` order. `turn_id` is the id of the user or
    synthetic message the row's turn opened with (`UNKNOWN` when none came before it); a
    user or synthetic message is its own turn's. `agent_id` is the subagent's id for a child
    session's rows.
    """
    mid, session_id, mtype, _seq, created, _updated, raw = message
    data, why = _decode(raw)
    at = {"table": "session_message", "id": mid}
    if mtype in _TURN_TYPES_2:
        turn_id = mid
    common = {"harness": OPENCODE, "session_id": session_id, "agent_id": agent_id,
              "at": at, "time": _seconds(created), "turn_id": turn_id}
    if data is None:
        return [Malformed(**common, raw_kind=f"message/{mtype}", raw=_bytes(raw), why=why)]
    model = data.get("model") if isinstance(data.get("model"), dict) else {}
    context = {"session_id": session_id, "agent_id": agent_id, "turn_id": turn_id,
               "model": _text(model, "id") if model else UNKNOWN,
               "provider": _text(model, "providerID") if model else UNKNOWN}
    named = _NAMED_2.get(mtype, frozenset({"time"}))
    flags = {key: value for key, value in data.items() if isinstance(value, bool)}
    mcommon = {**common, "raw_kind": f"message/{mtype}",
               "extra": {key: value for key, value in data.items()
                         if key not in named and key not in flags},
               "raw": _row(COLUMNS["session_message"], message, data) if keep_raw else None}
    if mtype in ("user", "synthetic"):
        text = data.get("text")
        return [Message(**mcommon, role="user", text=text if isinstance(text, str) else "",
                        content_kinds=("text",) if isinstance(text, str) else (),
                        flags=flags, synthetic=False,
                        injected=True if mtype == "synthetic" else UNKNOWN)]
    if mtype not in ("assistant", "compaction"):
        return [Other(**mcommon, recognised=mtype in KNOWN_MESSAGE_TYPES_2)]

    texts: list[str] = []
    kinds: list[str] = []
    after: list[Record] = []
    for where, when, pdata, pwhy, praw, prow_raw in _pieces_2(message, data, parts,
                                                              keep_raw=keep_raw):
        pcommon = {"harness": OPENCODE, "session_id": session_id, "agent_id": agent_id,
                   "at": where, "time": when, "turn_id": turn_id}
        if pdata is None:
            after.append(Malformed(**pcommon, raw_kind="part", raw=praw, why=pwhy))
            continue
        ptype = pdata.get("type")
        if not isinstance(ptype, str):
            after.append(Malformed(**pcommon, raw_kind="part", raw=praw,
                                   why=BAD_STRUCTURE))
            continue
        kinds.append(ptype)
        pcommon["raw_kind"] = f"part/{ptype}"
        pcommon["extra"] = {key: value for key, value in pdata.items()
                            if key not in _NAMED_PART_2}
        pcommon["raw"] = prow_raw
        if ptype == "text":
            if isinstance(pdata.get("text"), str):
                texts.append(pdata["text"])
        elif ptype == "reasoning":
            thought = pdata.get("text")
            after.append(Message(**pcommon, role="assistant", reasoning=True,
                                 text=thought if isinstance(thought, str) else "",
                                 content_kinds=(ptype,), synthetic=False, injected=False))
        elif ptype == "tool":
            state = pdata.get("state")
            if not isinstance(state, dict):
                after.append(Malformed(**{**pcommon, "raw": praw}, why=BAD_STRUCTURE))
                continue
            name, tool_input = _text(pdata, "name"), state.get("input")
            call_id = _text(pdata, "id")
            after.append(ToolCall(**pcommon, call_id=call_id, name=name, input=tool_input,
                                  summary=tool_summary(name, tool_input)))
            output = _tool_output(state) if state.get("status") in ("completed",
                                                                     "error") else None
            if isinstance(output, str):
                ended = pdata.get("time")
                after.append(ToolResult(
                    **{**pcommon, "time": _seconds(ended.get("completed"))
                       if isinstance(ended, dict) else UNKNOWN},
                    call_id=call_id, output=output,
                    is_error=state.get("status") == "error",
                    size_bytes=len(output.encode("utf-8", "replace"))))
        else:
            after.append(Other(**pcommon, recognised=ptype in KNOWN_PART_TYPES_2))

    out: list[Record] = []
    if mtype == "compaction":
        summary = data.get("summary")
        out.append(Message(**mcommon, role="assistant",
                           text=summary if isinstance(summary, str) else "",
                           content_kinds=tuple(kinds), flags=flags, synthetic=False,
                           injected=True))
    else:
        out.append(Message(**mcommon, role="assistant", text="\n".join(texts),
                           content_kinds=tuple(kinds), flags=flags, synthetic=False,
                           injected=False))
    out.extend(after)
    if mtype == "assistant" or isinstance(data.get("tokens"), dict):
        out.append(_request_2(message, data, context, keep_raw=keep_raw))
    if mtype == "compaction" and data.get("status") == "completed":
        out.append(Marker(**common, raw_kind="message/compaction", marker="compaction",
                          fields={"trigger": data.get("reason", UNKNOWN),
                                  "pre_tokens": UNKNOWN}))
    return out


# --- the session row --------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True, slots=True)
class SessionRow:
    """A `session` row: the session's facts as OpenCode wrote them.

    Times are epoch seconds (OpenCode writes milliseconds), None where the column is
    null. `model` is the column decoded from JSON (OpenCode writes `{"id", "providerID",
    "variant"}`), None for a null and `UNKNOWN` for text that is not JSON.
    `revert_pending` is true while a revert is waiting to be applied. The totals are
    OpenCode's own sums over the session.
    """

    id: str
    parent_id: str | None
    title: Any
    work_dir: Any
    version: Any
    model: Any
    agent: Any
    revert_pending: bool
    tokens_input: Any
    tokens_output: Any
    tokens_reasoning: Any
    tokens_cache_read: Any
    tokens_cache_write: Any
    cost: Any
    time_created: Any
    time_updated: Any
    time_compacting: Any


def _session_row(row: tuple) -> SessionRow:
    values = dict(zip(COLUMNS["session"], row))
    model = values["model"]
    if isinstance(model, str):
        try:
            model = json.loads(model)
        except ValueError:
            model = UNKNOWN

    def when(key: str) -> Any:
        return None if values[key] is None else _seconds(values[key])

    return SessionRow(
        id=values["id"], parent_id=values["parent_id"], title=values["title"],
        work_dir=values["directory"], version=values["version"], model=model,
        agent=values["agent"], revert_pending=values["revert"] is not None,
        **{key: values[key] for key in TOTALS},
        time_created=when("time_created"), time_updated=when("time_updated"),
        time_compacting=when("time_compacting"))


@dataclass(frozen=True, kw_only=True, slots=True)
class Child:
    """A child session, a subagent's, as its parent's listing names it.

    `agent_id` and `session_id` are both the child's session id. `agent_type` is the
    child's `agent` and `description` its title. `tool_use_id` is the call id of the
    parent's `task` tool part whose metadata names the child, else None. `spawn_depth` is
    1 for a child of a top-level session; `parent_agent_id` is the parent's id when the
    parent is itself a child, else None.
    """

    agent_id: str
    session_id: str
    agent_type: Any
    description: Any
    tool_use_id: str | None
    spawn_depth: int
    parent_agent_id: str | None
    row: SessionRow


# --- one snapshot -----------------------------------------------------------------------

def _chunks(items: list, size: int = _CHUNK) -> Iterator[list]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _marks(count: int) -> str:
    return ", ".join("?" * count)


class Snapshot:
    """One read transaction on the database: every query through it sees one state.

        with Snapshot(path) as snap:
            row = snap.session(session_id)
            records = list(snap.records(session_id))

    Each read checks the columns it reads first (`require`). Raises Unreadable from any
    read that fails, the connection included, as the kinds the module docstring names.
    Closing ends the transaction.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.conn = connect(self.path)
        self._checked: set[str] = set()
        self._parents: dict[str, str | None] = {}
        self._held: dict[str, str] = {}
        self._present: tuple[str, ...] | None = None
        try:
            self.query("BEGIN")
        except Unreadable:
            self.conn.close()
            raise

    def __enter__(self) -> Snapshot:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        """End the read transaction and close the connection."""
        if self.conn is None:
            return
        sqlite3 = _sqlite()
        try:
            if self.conn.in_transaction:
                self.conn.execute("COMMIT")
        except sqlite3.Error:
            pass
        finally:
            self.conn.close()
            self.conn = None

    def query(self, sql: str, args: Iterable[Any] = ()) -> list[tuple]:
        sqlite3 = _sqlite()
        try:
            return self.conn.execute(sql, tuple(args)).fetchall()
        except sqlite3.Error as exc:
            raise QueryFailed(self.path, str(exc)) from exc

    def rows(self, sql: str, args: Iterable[Any] = ()) -> Iterator[tuple]:
        """The query's rows one at a time, so a long result is never held whole."""
        sqlite3 = _sqlite()
        try:
            cursor = self.conn.execute(sql, tuple(args))
            while (row := cursor.fetchone()) is not None:
                yield row
        except sqlite3.Error as exc:
            raise QueryFailed(self.path, str(exc)) from exc

    def require(self, *tables: str) -> None:
        """Each column the reader reads from `tables` exists. Raises UnknownSchema
        naming the first table or column that does not."""
        for table in tables:
            if table in self._checked:
                continue
            have = {row[1] for row in self.query(f"PRAGMA table_info({table})")}
            if not have:
                raise UnknownSchema(f"the OpenCode database has no `{table}` table")
            missing = [column for column in COLUMNS[table] if column not in have]
            if missing:
                raise UnknownSchema(f"the OpenCode database's `{table}` table has no "
                                    f"`{missing[0]}` column")
            self._checked.add(table)

    # -- the stores ------------------------------------------------------------------

    def stores(self) -> tuple[str, ...]:
        """The stores the database holds (`STORES`' names, OpenCode 2's first): each one
        whose session table is there. Raises UnknownSchema when neither is."""
        if self._present is None:
            present = tuple(store for store, (sessions, _m, _p) in STORES.items()
                            if self.query(f"PRAGMA table_info({sessions})"))
            if not present:
                raise UnknownSchema("the OpenCode database has no `session` table")
            self._present = present
        return self._present

    def require_stores(self) -> tuple[str, ...]:
        """Every column the reader reads from each store the database holds exists, and
        the stores. Raises UnknownSchema as `require` does, and when it holds neither."""
        present = self.stores()
        for store in present:
            self.require(*STORES[store])
        return present

    def _sessions_of(self, store: str) -> str:
        table = STORES[store][0]
        self.require(table)
        return table

    def store_of(self, session_id: str) -> str | None:
        """The store that holds the session's row, OpenCode 2's looked in first; None
        when neither does."""
        if session_id in self._held:
            return self._held[session_id]
        for store in self.stores():
            table = self._sessions_of(store)
            rows = self.query(f"SELECT parent_id FROM {table} WHERE id = ?", (session_id,))
            if rows:
                self._held[session_id] = store
                self._parents[session_id] = rows[0][0]
                return store
        return None

    def _reading(self, session_id: str) -> str:
        """The store to read the session's rows from: the only one the database holds;
        of two, the one holding its row, else the older one, which holds no rows for it
        either."""
        present = self.stores()
        if len(present) == 1:
            return present[0]
        store = self.store_of(session_id)
        return store if store is not None else present[-1]

    # -- sessions --------------------------------------------------------------------

    def has_session(self, session_id: str) -> bool:
        return self.store_of(session_id) is not None

    def session(self, session_id: str) -> SessionRow:
        """The session's row. Raises MissingSession when there is none."""
        for store in self.stores():
            table = self._sessions_of(store)
            rows = self.query(f"SELECT {', '.join(COLUMNS[table])} FROM {table} "
                              "WHERE id = ?", (session_id,))
            if rows:
                row = _session_row(rows[0])
                self._parents[row.id] = row.parent_id
                self._held[row.id] = store
                return row
        raise MissingSession(session_id, self.path)

    def sessions(self, *, updated_since: float | None = None) -> list[SessionRow]:
        """Every session row of every store, each id once (OpenCode 2's row where both
        hold it), oldest change first; with `updated_since` (epoch seconds) only those
        changed after it."""
        found: dict[str, SessionRow] = {}
        for store in self.stores():
            table = self._sessions_of(store)
            sql = f"SELECT {', '.join(COLUMNS[table])} FROM {table}"
            args: tuple = ()
            if updated_since is not None:
                sql += " WHERE time_updated > ?"
                args = (updated_since * 1000,)
            for raw in self.query(sql + " ORDER BY time_updated, id", args):
                row = _session_row(raw)
                if row.id not in found:
                    found[row.id] = row
                    self._held.setdefault(row.id, store)
        rows = sorted(found.values(), key=_by_change)
        self._parents.update((row.id, row.parent_id) for row in rows)
        return rows

    def _agent_id(self, session_id: str) -> str | None:
        """The session's id when it is a child session, else None."""
        if session_id not in self._parents:
            if self.store_of(session_id) is None:
                self._parents[session_id] = None
        return session_id if self._parents[session_id] is not None else None

    def _load_parents(self, session_ids: Iterable[str]) -> None:
        wanted = sorted(set(session_ids) - set(self._parents))
        if not wanted:
            return
        for store in self.stores():
            table = self._sessions_of(store)
            for chunk in _chunks([sid for sid in wanted if sid not in self._parents]):
                for sid, parent in self.query(
                        f"SELECT id, parent_id FROM {table} WHERE id IN "
                        f"({_marks(len(chunk))})", chunk):
                    self._parents[sid] = parent
                    self._held.setdefault(sid, store)
        for sid in wanted:
            self._parents.setdefault(sid, None)

    def children(self, session_id: str) -> list[Child]:
        """The session's child sessions, oldest first. An empty list means the database
        was read and holds none."""
        store = self._reading(session_id)
        table, _messages, parts = STORES[store]
        self.require(table, parts)
        cols = ", ".join(COLUMNS[table])
        rows = [_session_row(row) for row in self.query(
            f"SELECT {cols} FROM {table} WHERE parent_id = ? ORDER BY time_created, id",
            (session_id,))]
        if not rows:
            return []
        depth, parent = self._depth(session_id, table)
        calls = (self._task_calls_2(session_id) if store == STORE_2
                 else self._task_calls(session_id))
        return [Child(agent_id=row.id, session_id=row.id, agent_type=row.agent,
                      description=row.title, tool_use_id=calls.get(row.id),
                      spawn_depth=depth + 1,
                      parent_agent_id=session_id if parent is not None else None,
                      row=row)
                for row in rows]

    def _depth(self, session_id: str, table: str = "session") -> tuple[int, str | None]:
        """How many parents above the session, and its own parent."""
        depth, seen, current, first = 0, {session_id}, session_id, UNKNOWN
        while True:
            rows = self.query(f"SELECT parent_id FROM {table} WHERE id = ?", (current,))
            parent = rows[0][0] if rows else None
            if first is UNKNOWN:
                first = parent
            if parent is None or parent in seen:
                return depth, first
            depth += 1
            seen.add(parent)
            current = parent

    def _task_calls(self, session_id: str) -> dict[str, str]:
        """Child session id to the call id of the parent's tool part that names it in
        `state.metadata.sessionId`."""
        out: dict[str, str] = {}
        for (raw,) in self.query("SELECT data FROM part WHERE session_id = ? ORDER BY id",
                                 (session_id,)):
            data, _why = _decode(raw)
            if data is None or data.get("type") != "tool":
                continue
            state = data.get("state")
            meta = state.get("metadata") if isinstance(state, dict) else None
            child = meta.get("sessionId") if isinstance(meta, dict) else None
            if isinstance(child, str) and isinstance(data.get("callID"), str):
                out.setdefault(child, data["callID"])
        return out

    def _task_calls_2(self, session_id: str) -> dict[str, str]:
        """On 2.x: child session id to the `id` of the parent's tool part whose
        `state.metadata.sessionID` names it."""
        out: dict[str, str] = {}
        for (raw,) in self.query("SELECT data FROM session_part WHERE session_id = ? AND "
                                 "type = 'tool' ORDER BY message_id, ordinal",
                                 (session_id,)):
            data, _why = _decode(raw)
            if data is None:
                continue
            state = data.get("state")
            meta = state.get("metadata") if isinstance(state, dict) else None
            child = meta.get("sessionID") if isinstance(meta, dict) else None
            if isinstance(child, str) and isinstance(data.get("id"), str):
                out.setdefault(child, data["id"])
        return out

    # -- records ---------------------------------------------------------------------

    def _parts(self, message_id: str) -> list[tuple]:
        return self.query(f"SELECT {', '.join(COLUMNS['part'])} FROM part "
                          "WHERE message_id = ? ORDER BY id", (message_id,))

    def _parts_2(self, message_id: str) -> list[tuple]:
        return self.query(f"SELECT {', '.join(COLUMNS['session_part'])} FROM session_part "
                          "WHERE message_id = ? ORDER BY ordinal", (message_id,))

    def _messages(self, session_id: str, *, newest_first: bool = False) -> Iterator[tuple]:
        order = "DESC" if newest_first else ""
        return self.rows(f"SELECT {', '.join(COLUMNS['message'])} FROM message "
                          f"WHERE session_id = ? ORDER BY time_created {order}, id {order}",
                          (session_id,))

    def _messages_2(self, session_id: str, *, newest_first: bool = False) -> Iterator[tuple]:
        order = "DESC" if newest_first else ""
        return self.rows(f"SELECT {', '.join(COLUMNS['session_message'])} FROM "
                         f"session_message WHERE session_id = ? ORDER BY seq {order}",
                         (session_id,))

    def _turn_2(self, session_id: str, seq: Any) -> Any:
        """The id of the user or synthetic message the 2.x turn holding `seq` opened
        with, else `UNKNOWN`."""
        if not _is_int(seq):
            return UNKNOWN
        rows = self.query("SELECT id FROM session_message WHERE session_id = ? AND seq < ? "
                          "AND type IN ('user', 'synthetic') ORDER BY seq DESC LIMIT 1",
                          (session_id, seq))
        return rows[0][0] if rows else UNKNOWN

    def require_messages(self, session_id: str) -> str:
        """The store the session's rows are read from (`_reading`), its message and part
        columns checked. Raises UnknownSchema as `require` does."""
        store = self._reading(session_id)
        self.require(*STORES[store][1:])
        return store

    def groups(self, session_id: str, *, newest_first: bool = False,
               keep_raw: bool = False,
               skill_loads: bool = False) -> Iterator[tuple[str, list[Record]]]:
        """Each message of the session as `(its id, its records)`, oldest first or newest
        first, one message and its parts held at a time, from whichever store holds it.
        `skill_loads` maps 1.x skill loads (`message_records`)."""
        store = self.require_messages(session_id)
        agent_id = self._agent_id(session_id)
        if store == STORE_2:
            turn: Any = UNKNOWN
            for message in self._messages_2(session_id, newest_first=newest_first):
                if message[2] in _TURN_TYPES_2:
                    turn = message[0]
                elif newest_first:
                    turn = self._turn_2(session_id, message[3])
                yield message[0], message_records_2(message, self._parts_2(message[0]),
                                                    turn_id=turn, agent_id=agent_id,
                                                    keep_raw=keep_raw)
            return
        for message in self._messages(session_id, newest_first=newest_first):
            yield message[0], message_records(message, self._parts(message[0]),
                                              agent_id=agent_id, keep_raw=keep_raw,
                                              skill_loads=skill_loads)

    def records(self, session_id: str, *, kinds: Iterable[str] | None = None,
                keep_raw: bool = False) -> Iterator[Record]:
        """Every record of the session, forward, one message and its parts held at a
        time. With `kinds`, only records of those kinds."""
        wanted = frozenset(kinds) if kinds is not None else None
        skill_loads = wanted is not None and "skill_load" in wanted
        for _mid, mapped in self.groups(session_id, keep_raw=keep_raw,
                                        skill_loads=skill_loads):
            for record in mapped:
                if wanted is None or record.kind in wanted:
                    yield record

    def records_back(self, session_id: str, *, kinds: Iterable[str] | None = None,
                     keep_raw: bool = False) -> list[Record]:
        """Every record of the session, newest first: the exact reverse of `records`.
        The read always reaches the session's first record (`BACK_ENDED`)."""
        out = list(self.records(session_id, kinds=kinds, keep_raw=keep_raw))
        out.reverse()
        return out

    def last_request(self, session_id: str, *, keep_raw: bool = False) -> Request | None:
        """The session's newest request whose step has finished, else None. A step still
        open has no tokens yet, so it is passed over. Reads messages newest first and
        stops at the first that has one."""
        store = self._reading(session_id)
        self.require(*STORES[store][1:])
        agent_id = self._agent_id(session_id)
        if store == STORE_2:
            for message in self._messages_2(session_id, newest_first=True):
                if message[2] not in ("assistant", "compaction"):
                    continue
                found = [record for record in message_records_2(
                    message, (), turn_id=self._turn_2(session_id, message[3]),
                    agent_id=agent_id, keep_raw=keep_raw)
                    if record.kind == "request" and record.final]
                if found:
                    return found[-1]
            return None
        for message in self._messages(session_id, newest_first=True):
            data, _why = _decode(message[4])
            if data is None or data.get("role") != "assistant":
                continue
            found = [record for record in message_records(
                message, self._parts(message[0]), agent_id=agent_id, keep_raw=keep_raw)
                if record.kind == "request" and record.final]
            if found:
                return found[-1]
        return None


def _by_change(row: SessionRow) -> tuple:
    """A session row's place in a listing, oldest change first."""
    updated = row.time_updated
    return (updated if isinstance(updated, (int, float)) else float("-inf"), row.id)


# --- the forward cursor -----------------------------------------------------------------

def _stat(path: Path) -> tuple[int, int, int]:
    """(ino, size, mtime_ns) of the database. Raises Unreadable."""
    try:
        st = os.stat(path)
    except OSError as exc:
        raise Unreadable(f"the OpenCode database {path} cannot be read ({exc.strerror})") \
            from exc
    return st.st_ino, st.st_size, st.st_mtime_ns


def _stat_wal(path: Path) -> tuple[int, int] | None:
    try:
        st = os.stat(f"{path}-wal")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise Unreadable(f"the OpenCode database's write-ahead log beside {path} cannot "
                         f"be read ({exc.strerror})") from exc
    return st.st_size, st.st_mtime_ns


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True, kw_only=True, slots=True)
class Mark:
    """Where a forward read of one store got to: `t`, `t_messages`, `t_parts`, `m` and
    `count` as `Cursor` names them. A 2.x part's id is `<message id>:<ordinal>`.

    On 2.x, `m` and `count` look only at ordinary message ids (`msg_` and no other
    underscore), and `forks` counts the other rows apart, by group: a fork's notice
    (`msg_fork_notice_<session id>`) alone, a fork's copies (`msg_<id>_<seq>`) by their
    `msg_<id>`. None, as on 1.x and in a mark written before, has no count of them."""

    t: int | None
    t_messages: tuple[str, ...]
    t_parts: tuple[str, ...]
    m: str | None
    count: int
    forks: tuple[tuple[str, int], ...] | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"t": self.t, "t_messages": list(self.t_messages),
                               "t_parts": list(self.t_parts), "m": self.m,
                               "count": self.count}
        if self.forks is not None:
            out["forks"] = [list(pair) for pair in self.forks]
        return out

    @classmethod
    def from_dict(cls, obj: Any) -> Mark | None:
        """A mark back from `to_dict`'s data, or None when a field is missing or not of
        its type."""
        if not isinstance(obj, dict):
            return None
        ok = (_is_int(obj.get("count"))
              and "t" in obj and (obj["t"] is None or _is_int(obj["t"]))
              and all(isinstance(obj.get(key), list)
                      and all(isinstance(v, str) for v in obj[key])
                      for key in ("t_messages", "t_parts"))
              and "m" in obj and (obj["m"] is None or isinstance(obj["m"], str)))
        forks = obj.get("forks")
        if forks is not None:
            ok = ok and isinstance(forks, list) and all(
                isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str)
                and _is_int(pair[1]) for pair in forks)
        if not ok:
            return None
        return cls(t=obj["t"], t_messages=tuple(obj["t_messages"]),
                   t_parts=tuple(obj["t_parts"]), m=obj["m"], count=obj["count"],
                   forks=tuple((pair[0], pair[1]) for pair in forks)
                   if forks is not None else None)


#: A store read to no row yet.
_NO_MARK = Mark(t=None, t_messages=(), t_parts=(), m=None, count=0)


@dataclass(frozen=True, kw_only=True, slots=True)
class Cursor:
    """Where a forward read of the database (or of one session in it) got to.

    * `ino`, `size`, `mtime_ns`: the database file's, and `wal` the size and `mtime_ns`
      of its `-wal` file (None when it had none), all taken before the read; when none of
      them has changed, nothing has, and the next read reads nothing.
    * `t`: the highest `time_updated` read over messages and parts, None before any row;
      `t_messages` and `t_parts` the ids of the rows read that are stamped exactly `t`.
    * `m`: the highest message `id` read, and `count` the number of message rows with
      `id <= m` at that read (on 2.x, ordinary ids alone: see `Mark`).
    * `session`: the session the cursor was read for, or None for the whole database.
    * `second`: the same marks for the 2.x store (`Mark`), None when no read found one;
      `t` to `count` above are the 1.x store's.
    """

    ino: int
    size: int
    mtime_ns: int
    wal: tuple[int, int] | None
    t: int | None
    t_messages: tuple[str, ...]
    t_parts: tuple[str, ...]
    m: str | None
    count: int
    session: str | None
    second: Mark | None = None

    def first(self) -> Mark:
        """The 1.x store's marks."""
        return Mark(t=self.t, t_messages=self.t_messages, t_parts=self.t_parts, m=self.m,
                    count=self.count)

    def to_dict(self) -> dict[str, Any]:
        """The cursor as JSON-ready data."""
        out = {"ino": self.ino, "size": self.size, "mtime_ns": self.mtime_ns,
               "wal": list(self.wal) if self.wal is not None else None, "t": self.t,
               "t_messages": list(self.t_messages), "t_parts": list(self.t_parts),
               "m": self.m, "count": self.count, "session": self.session}
        if self.second is not None:
            out["second"] = self.second.to_dict()
        return out

    @classmethod
    def from_dict(cls, obj: Any) -> Cursor | None:
        """A cursor back from `to_dict`'s data, or None when a field is missing or not
        of its type, so a cursor the reader cannot trust restarts the read. Data with no
        `second` (a cursor of a reader that read 1.x alone) has none."""
        if not isinstance(obj, dict):
            return None
        wal = obj.get("wal")
        ok = (all(_is_int(obj.get(key)) for key in ("ino", "size", "mtime_ns", "count"))
              and (wal is None or (isinstance(wal, list) and len(wal) == 2
                                   and all(_is_int(v) for v in wal)))
              and (obj.get("t") is None or _is_int(obj.get("t")))
              and all(isinstance(obj.get(key), list)
                      and all(isinstance(v, str) for v in obj[key])
                      for key in ("t_messages", "t_parts"))
              and (obj.get("m") is None or isinstance(obj.get("m"), str))
              and (obj.get("session") is None or isinstance(obj.get("session"), str))
              and "t" in obj and "m" in obj and "session" in obj and "wal" in obj)
        if not ok:
            return None
        second = None
        if obj.get("second") is not None:
            second = Mark.from_dict(obj["second"])
            if second is None:
                return None
        return cls(ino=obj["ino"], size=obj["size"], mtime_ns=obj["mtime_ns"],
                   wal=tuple(wal) if wal is not None else None, t=obj["t"],
                   t_messages=tuple(obj["t_messages"]), t_parts=tuple(obj["t_parts"]),
                   m=obj["m"], count=obj["count"], session=obj["session"], second=second)


@dataclass(frozen=True, kw_only=True, slots=True)
class Since:
    """One forward read: the `records` of every message new or changed since the cursor,
    whole, in order; the new `cursor`; `reset` (true when the cursor handed in was for
    another database file or another session, so the read started over and the caller
    drops what it holds); `gone`, at least how many message rows read earlier are no
    longer there; `read`, false when the files showed no change and nothing was read; and
    `session`, the session's row when the read was for one session and read it (None when
    nothing was read or the row is gone)."""

    records: tuple[Record, ...]
    cursor: Cursor
    reset: bool
    gone: int
    read: bool
    session: SessionRow | None


def since(path: str | Path, cursor: Cursor | None = None, *, session_id: str | None = None,
          kinds: Iterable[str] | None = None, keep_raw: bool = False) -> Since:
    """The records new or changed since `cursor`, for the whole database or one session.

    With no cursor, every message is read. A cursor for another database file (its
    `ino`) or another session is dropped and the read starts over with `reset` true. When
    the database and its `-wal` file have the same sizes and modification times as the
    cursor saw, nothing is read. Otherwise one read transaction selects, in each store the
    database holds, every message whose row is stamped after the cursor's `t` (or at `t`
    and not read then), every message with an `id` above its `m`, and every message owning
    a part that meets the same time test (on 2.x also every row of a fork group that is
    new or whose count moved), and reads each whole: the 1.x store's records first, then
    the 2.x store's, without the messages the 1.x store also holds. A read for one session
    reads only the store that holds it. Raises Unreadable.
    """
    path = Path(path)
    ino, size, mtime_ns = _stat(path)
    wal = _stat_wal(path)
    reset = False
    if cursor is not None and (cursor.ino != ino or cursor.session != session_id):
        cursor, reset = None, True
    if (cursor is not None and (cursor.size, cursor.mtime_ns, cursor.wal)
            == (size, mtime_ns, wal)):
        return Since(records=(), cursor=cursor, reset=False, gone=0, read=False,
                     session=None)
    wanted = frozenset(kinds) if kinds is not None else None
    with Snapshot(path) as snap:
        present = snap.stores()
        row = None
        if session_id is not None:
            try:
                row = snap.session(session_id)
            except MissingSession:
                row = None
            present = (snap._reading(session_id),)
        records: list[Record] = []
        gone = 0
        first = cursor.first() if cursor is not None else None
        second = cursor.second if cursor is not None else None
        new_first, new_second = first, second
        for store in reversed(STORES):
            mark = first if store == STORE_1 else second
            if store not in present:
                if mark is not None:
                    gone += mark.count + sum(count for _group, count in mark.forks or ())
                if store == STORE_1:
                    new_first = None
                else:
                    new_second = None
                continue
            if cursor is not None and mark is None:
                mark = _NO_MARK
            copies = (STORES[STORE_1][1] if store == STORE_2 and session_id is None
                      and STORE_1 in present else None)
            got, new, lost = _read_store(snap, store, mark, session_id, wanted=wanted,
                                         keep_raw=keep_raw, copies=copies)
            records.extend(got)
            gone += lost
            if store == STORE_1:
                new_first = new
            else:
                new_second = new
    new_first = new_first or _NO_MARK
    new = Cursor(ino=ino, size=size, mtime_ns=mtime_ns, wal=wal, t=new_first.t,
                 t_messages=new_first.t_messages, t_parts=new_first.t_parts,
                 m=new_first.m, count=new_first.count, session=session_id,
                 second=new_second)
    return Since(records=tuple(records), cursor=new, reset=reset, gone=gone, read=True,
                 session=row)


def _plain_2(message_id: str) -> bool:
    """Whether a 2.x message id is an ordinary one, which grows with time: `msg_` and no
    other underscore."""
    return _PLAIN_ID_2.fullmatch(message_id) is not None


def _fork_group(message_id: str) -> str:
    """The group a 2.x message id that is not an ordinary one is counted in: a fork's
    copy (`msg_<id>_<seq>`) its `msg_<id>`, any other (a fork's notice) its own id."""
    head, _sep, tail = message_id.rpartition("_")
    if tail.isdigit() and _PLAIN_ID_2.fullmatch(head):
        return head
    return message_id


def _ids_2(snap: Snapshot, messages_table: str, scope: str, scoped: tuple
           ) -> tuple[list[str], dict[str, list[str]]]:
    """Every message id of the 2.x store (or of one session in it): the ordinary ones
    sorted, and the others by their group."""
    plain: list[str] = []
    groups: dict[str, list[str]] = {}
    for (mid,) in snap.query(f"SELECT id FROM {messages_table} WHERE 1{scope}", scoped):
        if _plain_2(mid):
            plain.append(mid)
        else:
            groups.setdefault(_fork_group(mid), []).append(mid)
    plain.sort()
    return plain, groups


def _read_store(snap: Snapshot, store: str, mark: Mark | None, session_id: str | None, *,
                wanted: frozenset[str] | None, keep_raw: bool, copies: str | None = None
                ) -> tuple[list[Record], Mark, int]:
    """One store's part of a forward read: its records, its new mark, and how many of its
    message rows read earlier are gone. `copies` names the 1.x message table when a 2.x
    message whose id it also holds is read from there, and gives no records here."""
    _sessions, messages_table, parts_table = STORES[store]
    snap.require(messages_table, parts_table)
    second = store == STORE_2
    scope = " AND session_id = ?" if session_id is not None else ""
    scoped: tuple = (session_id,) if session_id is not None else ()
    cols = ", ".join(COLUMNS[messages_table])
    plain: list[str] = []
    groups: dict[str, list[str]] = {}
    if second:
        plain, groups = _ids_2(snap, messages_table, scope, scoped)
    if mark is None or (mark.t is None and mark.m is None):
        messages = snap.query(f"SELECT {cols} FROM {messages_table} WHERE 1{scope}", scoped)
    elif second:
        messages = _changed(snap, mark, cols, scope, scoped, store=store)
        have = {message[0] for message in messages}
        counted = dict(mark.forks) if mark.forks is not None else None
        wanted_ids = [mid for mid in plain[bisect.bisect_right(plain, mark.m)
                                           if mark.m is not None and _plain_2(mark.m)
                                           else 0:]]
        for group, ids in groups.items():
            if counted is None or counted.get(group) != len(ids):
                wanted_ids.extend(ids)
        missing = [mid for mid in wanted_ids if mid not in have]
        for chunk in _chunks(missing):
            messages.extend(snap.query(f"SELECT {cols} FROM {messages_table} WHERE id IN "
                                       f"({_marks(len(chunk))})", chunk))
    else:
        messages = _changed(snap, mark, cols, scope, scoped, store=store)
    copied: set[str] = set()
    if copies is not None:
        for chunk in _chunks([message[0] for message in messages]):
            copied.update(mid for (mid,) in snap.query(
                f"SELECT id FROM {copies} WHERE id IN ({_marks(len(chunk))})", chunk))
    if second:
        messages.sort(key=lambda message: (message[4], message[3], message[0]))
    else:
        messages.sort(key=lambda message: (message[2], message[0]))
    snap._load_parents(message[1] for message in messages)

    records: list[Record] = []
    t = mark.t if mark is not None else None
    stamped: dict[str, set[str]] = {"message": set(), "part": set()}
    if mark is not None:
        stamped["message"].update(mark.t_messages)
        stamped["part"].update(mark.t_parts)
    m = mark.m if mark is not None else None
    if second and m is not None and not _plain_2(m):
        m = None                    # a mark written before forks were counted apart

    def stamp(table: str, rid: str, updated: Any) -> None:
        nonlocal t
        if not _is_int(updated):
            return
        if t is None or updated > t:
            t = updated
            stamped["message"].clear()
            stamped["part"].clear()
        if updated == t:
            stamped[table].add(rid)

    skill_loads = wanted is not None and "skill_load" in wanted
    for message in messages:
        agent_id = message[1] if snap._parents.get(message[1]) is not None else None
        if second:
            parts = snap._parts_2(message[0])
            stamp("message", message[0], message[5])
            for part in parts:
                stamp("part", _part_id(part), part[6])
            if _plain_2(message[0]) and (m is None or message[0] > m):
                m = message[0]
            if message[0] in copied:
                continue
            turn = (message[0] if message[2] in _TURN_TYPES_2
                    else snap._turn_2(message[1], message[3]))
            mapped = message_records_2(message, parts, turn_id=turn, agent_id=agent_id,
                                       keep_raw=keep_raw)
        else:
            parts = snap._parts(message[0])
            stamp("message", message[0], message[3])
            for part in parts:
                stamp("part", part[0], part[4])
            mapped = message_records(message, parts, agent_id=agent_id, keep_raw=keep_raw,
                                     skill_loads=skill_loads)
            if m is None or message[0] > m:
                m = message[0]
        records.extend(record for record in mapped
                       if wanted is None or record.kind in wanted)

    if second:
        gone = 0
        if mark is not None and mark.m is not None:
            gone = max(0, mark.count - bisect.bisect_right(plain, mark.m))
        if mark is not None and mark.forks is not None:
            gone += sum(max(0, count - len(groups.get(group, ())))
                        for group, count in mark.forks)
        new = Mark(t=t, t_messages=tuple(sorted(stamped["message"])),
                   t_parts=tuple(sorted(stamped["part"])), m=m,
                   count=bisect.bisect_right(plain, m) if m is not None else 0,
                   forks=tuple(sorted((group, len(ids)) for group, ids in groups.items())))
        return records, new, gone
    gone = 0
    if mark is not None and mark.m is not None:
        left = snap.query(f"SELECT count(*) FROM {messages_table} WHERE id <= ?{scope}",
                          (mark.m, *scoped))[0][0]
        gone = max(0, mark.count - left)
    count = 0
    if m is not None:
        count = snap.query(f"SELECT count(*) FROM {messages_table} WHERE id <= ?{scope}",
                           (m, *scoped))[0][0]
    new = Mark(t=t, t_messages=tuple(sorted(stamped["message"])),
               t_parts=tuple(sorted(stamped["part"])), m=m, count=count)
    return records, new, gone


def _changed(snap: Snapshot, mark: Mark, cols: str, scope: str, scoped: tuple, *,
             store: str = STORE_1) -> list[tuple]:
    """The message rows the mark has not seen in their current state: their own row
    changed or new, or one of their parts changed or new. On 1.x a message with an id
    above `m` is new too; on 2.x `_read_store` finds new ids itself."""
    _sessions, messages_table, parts_table = STORES[store]
    part_id = "(message_id || ':' || ordinal)" if store == STORE_2 else "id"
    t = mark.t if mark.t is not None else -1
    time_test = (f"(time_updated > ? OR (time_updated = ? AND id NOT IN "
                 f"({_marks(len(mark.t_messages))})))")
    clauses = [time_test]
    args: list[Any] = [t, t, *mark.t_messages]
    if mark.m is not None and store == STORE_1:
        clauses.append("id > ?")
        args.append(mark.m)
    rows = snap.query(f"SELECT {cols} FROM {messages_table} WHERE "
                      f"({' OR '.join(clauses)}){scope}", (*args, *scoped))
    have = {row[0] for row in rows}
    owners = [mid for (mid,) in snap.query(
        f"SELECT DISTINCT message_id FROM {parts_table} WHERE (time_updated > ? OR "
        f"(time_updated = ? AND {part_id} NOT IN ({_marks(len(mark.t_parts))}))){scope}",
        (t, t, *mark.t_parts, *scoped)) if mid not in have]
    for chunk in _chunks(owners):
        rows.extend(snap.query(f"SELECT {cols} FROM {messages_table} WHERE id IN "
                               f"({_marks(len(chunk))})", chunk))
    return rows


__all__ = [
    "CHECKED_VERSIONS", "STORE_1", "STORE_2", "STORES", "TABLES", "FUNCTIONS",
    "TRANSACTIONS", "COLUMNS", "TOTALS", "BUSY_MS", "KNOWN_PART_TYPES",
    "KNOWN_MESSAGE_TYPES_2", "KNOWN_PART_TYPES_2", "BACK_ENDED",
    "Unreadable", "MissingSession", "UnknownSchema", "QueryFailed",
    "authorize", "connect",
    "message_records", "message_records_2", "SessionRow", "Child", "Snapshot",
    "Cursor", "Mark", "Since", "since",
]
