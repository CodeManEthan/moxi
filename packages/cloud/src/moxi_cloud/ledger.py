"""The trigger ledger: what cloud learns of each cloud trigger from Claude Code's
`RemoteTrigger` results, for `moxi cloud triggers check`.

turns calls `on_tool` after each `RemoteTrigger` call (cloud's after-tool row,
`moxi_cloud.listeners`), with the call's input and the tool's whole result. On a `list`,
`get`, `create` or `update` (`ACTIONS`), each trigger the result holds is read (`entry`)
and written to `ledger.jsonl` in the gate's records folder (`gate.state_dir`) when it
differs from that trigger's last line. A `list` also writes one line saying whether its
page fed the ledger and the ids of a newest-first page. A pair turns dropped
(`tool_io_dropped`, past the 4 MiB a message carries), a call whose input and result
never reached the row, a call that failed and a result this can't read each write one
line saying so, and nothing else.

Every line holds `at` (when it was written), `kind`, `session` and `action` (None where
the input didn't arrive), and by its kind:

- `trigger`: `id`, `name`, `created_at`, `created_via`, `environment`, `repos` (each
  source as GitHub `owner/name`, or its URL), `declared` (each line of the brief that
  says what it is: a commission line, a line that reads as one, a `Not a build:` line)
  and `brief_hash` (`triggers.brief_hash` of the brief's text as `triggers.brief_text`
  reads it, the hash the gate's admissions hold; None when the trigger holds no brief
  that reads). No brief text is kept.
- `list`: `triggers`, how many it held; `fed`, whether the page fed the ledger; and
  `ids`, its trigger ids when every trigger had a readable `created_at` and they were
  newest first. A whole list feeds the ledger. Otherwise a newest-first page feeds it
  when its oldest id was on an earlier newest-first page.
- `unread`: `why` nothing else was written, and `dropped`, true for a pair turns dropped.

The result is the tool's record as the harness held it: an object whose `json` holds the
API's answer, as text or parsed, beside its `status`; or the answer itself, as text, a
list of text blocks or parsed. A status outside 200 to 299 doesn't read. A trigger is any
object in the answer with a non-empty text `id` and a `job_config` or a `name`, found up
to `DEPTH` levels down; an object inside a trigger is not read as another.

Nothing here reads rounds, cloud's settings or git: the row runs inside turns'
`after_tool.wait_ms`. A fault is logged and the call goes on; the row adds nothing to
what the model reads. The file rolls at `files.append_record`'s size to one older
generation, and `read` folds both; a trigger whose line rolled out is written again at
the next result that holds it.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from . import triggers
from .listeners import LEDGER_TOOL

log = logging.getLogger(__name__)

#: The ledger's file in the gate's records folder.
LEDGER = "ledger.jsonl"
#: The `RemoteTrigger` actions whose results the ledger reads.
ACTIONS = ("create", "get", "list", "update")
#: The action that reads every trigger.
LIST = "list"
#: The ledger's line kinds.
TRIGGER = "trigger"
UNREAD = "unread"
#: A trigger line's fields that, changed, make a new line.
FIELDS = ("id", "name", "created_at", "created_via", "environment", "repos", "declared",
          "brief_hash")
#: How deep in an answer a trigger is looked for.
DEPTH = 4


class Unreadable(Exception):
    """A result the ledger can't read, with why."""


# -- the row -------------------------------------------------------------------------

def on_tool(event) -> None:
    """turns' after-tool listener: write what a `RemoteTrigger` call's result says of
    the triggers (see the module's docs). Answers nothing."""
    if getattr(event, "tool", None) != LEDGER_TOOL:
        return None
    try:
        note(event)
    except Exception as exc:  # noqa: BLE001 - the row fails open: a fault costs the ledger's line
        log.warning("cloud's trigger ledger could not read a RemoteTrigger call: %s: %s",
                    type(exc).__name__, exc)
    return None


def note(event) -> list[dict]:
    """Write the lines one `RemoteTrigger` call's event makes, and give them."""
    env = dict(event.env) if getattr(event, "env", None) else None
    session = getattr(event, "session_id", None)
    if getattr(event, "tool_io_dropped", None):
        return _write([_unread(session, None, "turns dropped the call's input and result: "
                               "together they passed the 4 MiB a message carries",
                               dropped=True)], env)
    tool_input = getattr(event, "tool_input", None)
    if not isinstance(tool_input, Mapping):
        return _write([_unread(session, None, "the call's input and result didn't reach "
                               "the row: a turns without the row's tools option, or a "
                               "harness that forwards neither")], env)
    action = tool_input.get("action")
    if action not in ACTIONS:
        return []
    if getattr(event, "is_error", None):
        return _write([_unread(session, action, "the call failed")], env)
    return record(action, getattr(event, "tool_response", None), session=session, env=env)


def record(action: str, response: object, *, session: str | None = None,
           env: Mapping[str, str] | None = None) -> list[dict]:
    """Write the lines `response`, the result of a `RemoteTrigger` call of `action`,
    makes, and give them."""
    try:
        answered = answer(response)
        found = found_triggers(answered)
    except Unreadable as exc:
        return _write([_unread(session, action, f"its result doesn't read: {exc}")], env)
    at = _stamp()
    known = read(env)
    entries = [entry(one) for one in found]
    lines = []
    for line in entries:
        before = known.triggers.get(line["id"])
        if before is None or any(before.get(name) != line[name] for name in FIELDS):
            lines.append({"at": at, "kind": TRIGGER, "session": session, "action": action,
                          **line})
            known.triggers[line["id"]] = line
    if action == LIST:
        ids = _page_ids(entries)
        whole = _object(answered).get("has_more") is not True
        fed = whole or bool(ids and ids[-1] in known.page_ids)
        lines.append({"at": at, "kind": LIST, "session": session, "action": action,
                      "triggers": len(found), "fed": fed, "ids": ids})
    return _write(lines, env)


def _unread(session: str | None, action: str | None, why: str, *,
            dropped: bool = False) -> dict:
    return {"at": _stamp(), "kind": UNREAD, "session": session, "action": action,
            "why": why, "dropped": dropped}


# -- reading a result ----------------------------------------------------------------

def answer(response: object) -> object:
    """The API's answer a `RemoteTrigger` result holds (see the module's docs); raises
    `Unreadable`."""
    if isinstance(response, Mapping) and "json" in response:
        status = response.get("status")
        if isinstance(status, int) and not isinstance(status, bool) \
                and not 200 <= status < 300:
            raise Unreadable(f"the API answered status {status}")
        response = response["json"]
    if isinstance(response, list) and response and all(
            isinstance(block, Mapping) and block.get("type") == "text"
            and isinstance(block.get("text"), str) for block in response):
        response = "".join(block["text"] for block in response)
    if isinstance(response, (bytes, str)):
        try:
            return json.loads(response)
        except ValueError as exc:
            raise Unreadable(f"its answer is not JSON ({exc})") from exc
    if response is None:
        raise Unreadable("it holds no answer")
    return response


def is_trigger(value: object) -> bool:
    """True when `value` reads as a trigger: an object with a non-empty text `id` and a
    `job_config` or a `name`."""
    return (isinstance(value, Mapping) and isinstance(value.get("id"), str)
            and bool(value["id"]) and ("job_config" in value or "name" in value))


def found_triggers(value: object, *, depth: int = 0) -> list[Mapping]:
    """Each trigger in an answer, in order (see the module's docs)."""
    if is_trigger(value):
        return [value]
    if depth >= DEPTH:
        return []
    if isinstance(value, Mapping):
        items = list(value.values())
    elif isinstance(value, list):
        items = value
    else:
        return []
    out: list[Mapping] = []
    for item in items:
        out += found_triggers(item, depth=depth + 1)
    return out


def entry(trigger: Mapping) -> dict:
    """What the ledger keeps of one trigger: `FIELDS`, and no brief text."""
    ccr = _object(_object(trigger.get("job_config")).get("ccr"))
    events = ccr.get("events")
    brief = triggers.brief_text(events) if events is not None else None
    urls = triggers.source_urls(_object(ccr.get("session_context")).get("sources")) or ()
    said = triggers.declaration(brief)
    declared = ([one.line for one in said.commissions] + list(said.unparsed)
                + [f"{triggers.NOT_A_BUILD} {what}".rstrip() for what in said.not_builds])
    return {"id": trigger["id"], "name": _text(trigger.get("name")),
            "created_at": _text(trigger.get("created_at")),
            "created_via": _text(trigger.get("created_via")),
            "environment": _text(ccr.get("environment_id")),
            "repos": list(dict.fromkeys(triggers.repo_of(url) for url in urls)),
            "declared": declared,
            "brief_hash": None if brief is None else triggers.brief_hash(brief)}


def _object(value: object) -> Mapping:
    return value if isinstance(value, Mapping) else {}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _page_ids(entries: list[dict]) -> list[str]:
    """The ids of a newest-first list page, or none when a creation time is missing,
    unreadable or newer than the entry before it."""
    made = [_epoch(one.get("created_at")) for one in entries]
    if any(at is None for at in made):
        return []
    ordered = [at for at in made if at is not None]
    if any(before < after for before, after in zip(ordered, ordered[1:], strict=False)):
        return []
    return [one["id"] for one in entries]


def _epoch(at: object) -> float | None:
    if not isinstance(at, str) or not at:
        return None
    try:
        found = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return None
    return found.timestamp() if found.tzinfo is not None else None


# -- the file ------------------------------------------------------------------------

@dataclass(frozen=True)
class Ledger:
    """The ledger folded: each trigger's last line by its id; when a list page last fed
    it; ids held by earlier newest-first pages; times of pages that did not feed it; the
    pairs turns dropped, with the last one's time; and why the newest recorded result
    was unread (None when the newest result read)."""

    triggers: dict[str, dict] = field(default_factory=dict)
    last_list: str | None = None
    page_ids: frozenset[str] = frozenset()
    not_fed_lists: tuple[str, ...] = ()
    dropped: int = 0
    last_dropped: str | None = None
    latest_unread: str | None = None


def path(env: Mapping[str, str] | None = None):
    """The ledger's file."""
    from . import gate

    return gate.state_dir(env) / LEDGER


def read(env: Mapping[str, str] | None = None) -> Ledger:
    """The ledger now, both generations of the file folded (see the module's docs)."""
    from moxi import files

    found: dict[str, dict] = {}
    page_ids: set[str] = set()
    not_fed_lists: list[str] = []
    last_list = last_dropped = latest_unread = None
    dropped = 0
    for line in files.read_records(path(env)):
        kind = line.get("kind")
        if kind == TRIGGER and isinstance(line.get("id"), str):
            found[line["id"]] = line
            latest_unread = None
        elif kind == LIST and isinstance(line.get("at"), str):
            ids = line.get("ids")
            if isinstance(ids, list) and all(isinstance(one, str) for one in ids):
                page_ids.update(ids)
            if line.get("fed") is False:
                not_fed_lists.append(line["at"])
            else:
                # A list line from before pages recorded `fed` was a whole list.
                last_list = line["at"]
            latest_unread = None
        elif kind == UNREAD:
            why = line.get("why")
            latest_unread = why if isinstance(why, str) else "the result was unreadable"
            if line.get("dropped") is True:
                dropped += 1
                last_dropped = line.get("at") if isinstance(line.get("at"), str) else None
    return Ledger(triggers=found, last_list=last_list, page_ids=frozenset(page_ids),
                  not_fed_lists=tuple(not_fed_lists), dropped=dropped,
                  last_dropped=last_dropped, latest_unread=latest_unread)


def _write(lines: list[dict], env: Mapping[str, str] | None) -> list[dict]:
    from moxi import files

    if not lines:
        return lines
    try:
        target = path(env)
        files.private_dir(target.parent)
        for line in lines:
            files.append_record(target, line)
    except (OSError, ValueError) as exc:
        log.warning("cloud's trigger ledger could not write %s: %s", LEDGER, exc)
    return lines


def _stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())  # noqa: MX7 -- a stored machine stamp


__all__ = ["ACTIONS", "DEPTH", "FIELDS", "LEDGER", "LIST", "Ledger", "TRIGGER", "UNREAD",
           "Unreadable", "answer", "entry", "found_triggers", "is_trigger", "note",
           "on_tool", "path", "read", "record"]
