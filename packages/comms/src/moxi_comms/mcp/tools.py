"""comms' six tools, as a session's model calls them over MCP: `send`, `reply`, `agents`,
`whoami`, `history` and `remove`.

Each tool is the `moxi comms` verb of the same name, run inside the daemon:

  * **who calls.** The identity is the one the bearer check placed the call as (the
    token's row), read from the SDK's request context on the loop. No tool has a
    parameter naming the sender, so a session sends only as itself.
  * **where it runs.** The async part, on the loop, reads the identity and hands a
    synchronous body to the daemon's tool pool (`inprocess.Calls`); the body runs the
    verb's own code (`sending.run`, `sending.delete`, the daemon's reads) through the
    in-process client, on that one pool thread. Every check the verb makes runs.
  * **what comes back.** A `CallToolResult` with one text part, the lines the verb
    prints for the same outcome, and `structuredContent` with typed fields under each
    tool's declared `outputSchema`. A refusal is `isError` with the refusal's text and
    a `refusal` field naming its code; a tool never raises for one. A send whose answer
    never came is outcome `unknown`, and says to check history before sending again.
  * **cures.** A refusal or note names its cure in the tools' words (`sending.Context`
    with `cures="tool"`): `new_name: true`, `new: true`, the reply tool with a
    `message_id`, never a command-line flag the tools don't have.

The names, descriptions and input schemas are `mcp.definitions`', which imports neither
the MCP library nor the daemon, so comms' start preview reads them without loading
either; the output schemas are here. The schemas are written out, not derived from the
functions' signatures: the derived ones carry a title on every field, and the whole list
is kept small, since OpenCode, Pi and Claude Code with its tool search off load every
definition into a session at its start. Codex lists only the server's name at a thread's
start and loads the definitions on first use. The signatures still validate the
arguments.
"""

from __future__ import annotations

import logging
import sqlite3
from types import SimpleNamespace
from typing import Literal

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.types import CallToolResult, TextContent

from .. import asks, attribution, config, directory, history_page, machine_line, sending
from ..client import DaemonError, DaemonOffline
from ..provision import NAMES
from ..roster_view import SEND_ONLY, render_agents
from ..scoping import identity_of, is_auto_name, split_tag
from ..store import books
from . import inprocess
from .definitions import (_NULL_STR, _STR, _STRS, HISTORY_DEFAULT, HISTORY_LIMIT, INPUTS,
                          NAMES_OF_TOOLS, descriptions)

log = logging.getLogger("comms.mcp.tools")

#: Seconds every daemon call and record read of one tool call may take.
DEADLINE = 30.0

#: What a tool says when its session's binding isn't live: the daemon restarted and the
#: adapter hasn't bound again, or its connection dropped.
RECONNECTING = ("comms is reconnecting this session; try again in a few seconds. "
                "Nothing was sent.")
RECONNECTING_DELETE = ("comms is reconnecting this session; try again in a few seconds. "
                       "Nothing was withdrawn.")
#: A tool body that failed in a way comms didn't foresee. The exception's own text stays
#: in the daemon's log.
FAILED = "comms couldn't finish this call; it is in comms' log. Try again in a moment."

Posture = Literal["none", "optional", "once", "open"]


# --------------------------------------------------------------------------- the schemas

def _object(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties)}


#: One recipient of a send or a reply. `steers` is there only on a message that asked
#: to steer, where the send could say (`sending.Recipient.steers`).
_RECIPIENT = _object({
    "name": _STR, "delivery": {"type": "string", "enum": list(sending.DELIVERIES)},
    "reason": _NULL_STR})
_RECIPIENT["properties"]["steers"] = {"type": "boolean"}

_SENT = _object({
    "outcome": {"type": "string", "enum": [sending.OUTCOME_SENT, sending.OUTCOME_UNKNOWN]},
    "message_id": _NULL_STR,
    "recipients": {"type": "array", "items": _RECIPIENT},
    "expires_at": {"type": ["integer", "null"]},
    "interrupt": {"type": "boolean"},
    "notes": _STRS,
    "steer": {"type": "boolean"},
})
#: Every answer carries `interrupt` and `steer`, which say the same; the schema lists both
#: and requires neither, so the tool list stays within its size.
_SENT["required"] = [k for k in _SENT["required"] if k not in ("interrupt", "steer")]

#: Each tool's `outputSchema`: the `structuredContent` of a result that isn't an error.
OUTPUTS: dict[str, dict] = {
    "send": _SENT,
    "reply": _SENT,
    "agents": _object({"agents": {"type": "array", "items": _object({
        "name": _STR, "running": {"type": "boolean"}, "harness": _NULL_STR,
        "send_only": {"type": "boolean"}})}}),
    "whoami": _object({"identity": _STR, "name": _STR, "scope": _STR,
                       "harness": _NULL_STR, "session_id": _NULL_STR}),
    "history": _object({"messages": {"type": "array", "items": _object({
        "id": _STR, "from": _STR, "to": _STRS, "text": _STR, "at": _STR,
        "attribution": _STR,
        "state": {"type": "string",
                  "enum": ["delivered", "waiting", "expired", "withdrawn",
                           "archived"]}})}}),
    "remove": _object({"message_id": _STR, "withdrawn": _STRS, "delivered": _STRS,
                       "expired": _STRS}),
}


# --------------------------------------------------------------------------- results

def _result(text: str, structured: dict, *, error: bool = False) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)],
                          structured_content=structured, is_error=error)


def refused(code: str, text: str, **fields) -> CallToolResult:
    """An error result: the refusal's text, and in its structured part its code word as
    `refusal` and the same text, the cure included, as `message`, for a client that hands
    its model only the structured part (Codex)."""
    return _result(text, {"refusal": code, **fields, "message": text}, error=True)


def _send_result(daemon, result: sending.SendResult, *, interrupt: bool) -> CallToolResult:
    """A send's or a reply's `SendResult` as the tool answers it. `steer` says whether
    the posted message asks to steer, and `interrupt` says the same, for a client that
    checks the answer against an output schema it read before `steer` was in it."""
    text = "\n".join(result.lines())
    if result.outcome not in (sending.OUTCOME_SENT, sending.OUTCOME_UNKNOWN):
        refusal = result.refusal or sending.Refusal(result.outcome, text)
        return refused(refusal.code, refusal.text or text, outcome=result.outcome)
    expires_at, marked = None, interrupt
    if result.message_id is not None:
        expires_at, marked = _marks(daemon, result.message_id, interrupt=interrupt)
    return _result(text, {
        "outcome": result.outcome,
        "message_id": result.message_id,
        "recipients": [recipient_value(r) for r in result.recipients],
        "expires_at": expires_at,
        "interrupt": marked,
        "notes": list(result.notes),
        "steer": marked,
    })


def recipient_value(r: sending.Recipient) -> dict:
    """One recipient as a send's answer gives it: `steers` only where it isn't None."""
    value = {"name": r.qualified, "delivery": r.delivery, "reason": r.reason}
    if r.steers is not None:
        value["steers"] = r.steers
    return value


def _marks(daemon, message_id: str, *, interrupt: bool) -> tuple:
    """(expires_at, interrupt) as the posted message's routing line carries them."""
    try:
        msg = daemon.record.get_message(str(message_id))
    except Exception:  # noqa: BLE001 - the result says what it can
        return None, interrupt
    ml = machine_line.parse(msg.content) if msg is not None else None
    if ml is None:
        return None, interrupt
    return ml.expires_at, ml.interrupt


# --------------------------------------------------------------------------- the bodies

class Tools:
    """The six tools of one daemon. `add(server)` adds them to the SDK's server; each
    body runs on the daemon's tool pool, as the identity the bearer check placed the
    call as."""

    def __init__(self, daemon):
        self.daemon = daemon
        self.description_inputs: dict = {}

    # ---- on the loop
    async def call(self, body, params: dict) -> CallToolResult:
        """Read who calls from the request's context, here on the loop where it is, and
        run `body(identity, claim, params)` on the tool pool."""
        access = get_access_token()
        if access is None or not access.client_id:
            return refused("credential", "comms couldn't tell which session this call "
                           "is from. Nothing was done.")
        claim = (access.claims or {}).get("claim")
        return await self.daemon.tool_calls.run(self._guarded, body, access.client_id,
                                                claim, params)

    @staticmethod
    def _guarded(body, identity, claim, params) -> CallToolResult:
        try:
            return body(identity, claim, params)
        except Exception as exc:  # noqa: BLE001 - a tool answers; it never raises
            log.exception("comms' %s tool failed (%s)", getattr(body, "__name__", "?"),
                          type(exc).__name__)
            return refused("failed", FAILED)

    # ---- on the pool
    def _context(self) -> sending.Context:
        ctx = inprocess.context(self.daemon, deadline=DEADLINE)
        ctx.cures = sending.CURES_TOOL
        return ctx

    def send(self, identity, claim, params) -> CallToolResult:
        sender = inprocess.bound_sender(self.daemon, claim, identity)
        if sender is None:
            return refused("reconnecting", RECONNECTING)
        to = params["to"]
        names = to.split(",") if isinstance(to, str) else [str(t) for t in to]
        tags = [t.strip() for t in names if t.strip()]
        reply_to = params.get("reply_to")
        args = _args(params, reply_to=None if reply_to is None else str(reply_to),
                     work_dir=self.daemon.binding_work_dir(sender.identity))
        result = sending.run(self._context(), args, tags=tags, sender=sender)
        return _send_result(self.daemon, result, interrupt=_steers(params))

    def reply(self, identity, claim, params) -> CallToolResult:
        sender = inprocess.bound_sender(self.daemon, claim, identity)
        if sender is None:
            return refused("reconnecting", RECONNECTING)
        args = _args(params, message_id=str(params["message_id"]),
                     work_dir=self.daemon.binding_work_dir(sender.identity))
        result = sending.run(self._context(), args, sender=sender)
        return _send_result(self.daemon, result, interrupt=_steers(params))

    def delete(self, identity, claim, params) -> CallToolResult:
        sender = inprocess.bound_sender(self.daemon, claim, identity)
        if sender is None:
            return refused("reconnecting", RECONNECTING_DELETE)
        result = sending.delete(self._context(), params["message_id"], sender=sender)
        fields = {"message_id": result.message_id, "withdrawn": list(result.withdrawn),
                  "delivered": list(result.delivered), "expired": list(result.expired)}
        if result.outcome != sending.DELETE_DELETED:
            refusal = result.refusal or sending.Refusal(result.outcome, "")
            text = "\n".join(result.lines()) or refusal.text
            return refused(refusal.code, text, **fields)
        return _result("\n".join(result.lines()), fields)

    def agents(self, identity, claim, params) -> CallToolResult:
        try:
            info = self._read("agents", {})
        except DaemonError as exc:
            return _read_refused(exc)
        rows, seen = [], set()
        for b in info.get("bindings") or ():
            seen.add(b["qualified"])
            rows.append({"name": b["qualified"], "running": True,
                         "harness": b.get("adapter"), "send_only": False})
        for s in info.get("standing") or ():
            if s.get("qualified") in seen:
                continue
            seen.add(s["qualified"])
            rows.append({"name": s["qualified"], "running": False, "harness": None,
                         "send_only": s.get("kind") == SEND_ONLY})
        text = render_agents(info, now=self.daemon.clock())
        return _result(text, {"agents": rows})

    def whoami(self, identity, claim, params) -> CallToolResult:
        name, scope = split_tag(identity)
        try:
            held = self._read("session", {"identity": identity})
        except DaemonError as exc:
            return _read_refused(exc)
        bound = bool(held.get("bound"))
        sid = held.get("session_id") if bound else None
        lines = [f"{identity} ({'bound' if bound else 'reconnecting'})"]
        if sid:
            lines.append(f"session {sid}")
        return _result("\n".join(lines), {
            "identity": identity, "name": name, "scope": scope or "global",
            "harness": held.get("adapter") if bound else None,
            "session_id": sid if isinstance(sid, str) and sid else None})

    def history(self, identity, claim, params) -> CallToolResult:
        limit = params.get("limit", HISTORY_DEFAULT)
        if not HISTORY_LIMIT[0] <= limit <= HISTORY_LIMIT[1]:
            return refused("limit-shape", f"limit {limit} is outside "
                           f"{HISTORY_LIMIT[0]}-{HISTORY_LIMIT[1]}. Nothing was read.")
        skip = params.get("skip") or 0
        if not isinstance(skip, int) or isinstance(skip, bool) or skip < 0:
            return refused("skip-shape", f"skip {skip} is not a count of messages. "
                           "Nothing was read.")
        who = identity_of(params.get("identity") or identity)
        try:
            return _history(self.daemon, self._context(), who, limit,
                            self._read, skip=skip)
        except DaemonError as exc:
            return _read_refused(exc)

    def _read(self, method: str, params: dict) -> dict:
        client = inprocess.InProcessClient(self.daemon)
        return client.call(method, params)

    # ---- the server
    def add(self, server) -> None:
        """Add the six tools to `server`, the SDK's `MCPServer`, with this module's
        schemas and descriptions; `send` and `reply` teach `ask` and `asks` when a
        module answers `moxi.comms.asks` as they are added."""
        expiry = "24h"
        try:
            expiry = config.load().delivery.expiry
        except Exception:  # noqa: BLE001 - the description keeps the default
            log.warning("comms' [delivery] expiry couldn't be read for the send tool's "
                        "description; it says 24 hours")
        teaches_questions = asks.taught()
        texts = descriptions(expiry, taught=teaches_questions)
        for name, fn in self._functions().items():
            server.add_tool(fn, name=name, description=texts[name],
                            structured_output=False)
            tool = server._tool_manager.get_tool(name)
            tool.parameters = INPUTS[name]
            tool.fn_metadata.output_schema = OUTPUTS[name]
        self.description_inputs = {"expiry": expiry, "teaches_questions": teaches_questions}

    def _functions(self) -> dict:
        """The async parts, one per tool. Their signatures validate the arguments; the
        published schemas are `INPUTS`. `send` and `reply` also take `interrupt`, which
        the schemas leave out: a session that read the definitions when they named it
        goes on sending it, and it means what `steer` means."""
        call = self.call

        async def send(to: list[str] | str, text: str, posture: Posture,
                       expires: str | int | None = None, *, steer: bool = False,
                       interrupt: bool = False,
                       reply_to: str | int | None = None, new: bool = False,
                       new_name: bool = False, ask: list[str] | None = None,
                       asks: list[str] | None = None, see: list[str] | None = None,
                       on: str | None = None, words: list[str] | None = None,
                       asked: str | None = None) -> CallToolResult:
            return await call(self.send, {
                "to": to, "text": text, "posture": posture, "expires": expires,
                "steer": steer, "interrupt": interrupt, "reply_to": reply_to, "new": new,
                "new_name": new_name, "ask": ask, "asks": asks, "see": see, "on": on,
                "words": words, "asked": asked})

        async def reply(message_id: str | int, text: str, posture: Posture | None = None,
                        expires: str | int | None = None,
                        *, steer: bool = False, interrupt: bool = False,
                        ask: list[str] | None = None,
                        asks: list[str] | None = None, see: list[str] | None = None,
                        on: str | None = None, words: list[str] | None = None,
                        asked: str | None = None) -> CallToolResult:
            return await call(self.reply, {
                "message_id": message_id, "text": text, "posture": posture,
                "expires": expires, "steer": steer, "interrupt": interrupt, "ask": ask,
                "asks": asks, "see": see, "on": on, "words": words, "asked": asked})

        async def agents() -> CallToolResult:
            return await call(self.agents, {})

        async def whoami() -> CallToolResult:
            return await call(self.whoami, {})

        async def history(identity: str | None = None, limit: int = HISTORY_DEFAULT,
                          skip: int = 0) -> CallToolResult:
            return await call(self.history, {"identity": identity, "limit": limit,
                                             "skip": skip})

        async def delete(message_id: str | int) -> CallToolResult:
            return await call(self.delete, {"message_id": message_id})

        return {"send": send, "reply": reply, "agents": agents, "whoami": whoami,
                "history": history, "remove": delete}


def _args(params: dict, *, reply_to=None, message_id=None,
          work_dir=None) -> SimpleNamespace:
    """The verb's fields for a tool's send or reply, as `api.send` builds them: the
    tools pass none of the command line's other flags. `work_dir` is the sender's own
    working folder, the one its binding registered from; never the daemon's."""
    return SimpleNamespace(
        text=str(params["text"]), posture=params.get("posture"), cap=None, no_cap=False,
        audience=None, new=bool(params.get("new")), held=False, standing=False,
        new_name=bool(params.get("new_name")), interrupt=_steers(params),
        expires=params.get("expires"), check=False, reply_to=reply_to,
        message_id=message_id, ask=list(params.get("ask") or ()),
        asks=list(params.get("asks") or ()), see=list(params.get("see") or ()),
        on=params.get("on") or None,
        words=params.get("words"), asked=params.get("asked"),
        work_dir=work_dir)


def _steers(params: dict) -> bool:
    """Whether a send or a reply asks to steer: its `steer`, or `interrupt`, the older
    spelling of the same; either one true is true."""
    return bool(params.get("steer")) or bool(params.get("interrupt"))


def _read_refused(e: DaemonError) -> CallToolResult:
    from .. import wire

    if isinstance(e, DaemonOffline):
        return refused("offline", f"{e} Try again in a moment.")
    reason = (e.data or {}).get("reason") or str(e)
    return refused(wire.CODE_NAMES.get(e.code, "refused"), reason)


# --------------------------------------------------------------------------- history

#: What one message in `history` came to. `archived` is a message from an older comms'
#: record, whose delivery comms.db's books do not hold.
DELIVERED, WAITING, EXPIRED, WITHDRAWN = "delivered", "waiting", "expired", "withdrawn"
ARCHIVED = "archived"


def _history(daemon, ctx: sending.Context, identity: str, limit: int, read, *,
             skip: int = 0):
    """`moxi comms history <identity> --limit <limit>`'s rows, in its words, with each
    message's state: withdrawn by its author, waiting for a recipient, expired before
    reaching one, delivered, or archived (from an older comms' record). The rows are
    `history_page`'s: the newest `limit` messages from or to the identity, after its
    newest `skip`, so a page reaches further back than `HISTORY_LIMIT` allows in one.

    The verb's rendering lives in the CLI, which nothing in the daemon may import (it
    reads cards); its row is spelled again here, and a test holds the two lines equal."""
    window = None
    if is_auto_name(identity):
        window = read("binding_window", {"name": identity}).get("window")
        if window is None:
            text = (f"{identity}: no binding this daemon has seen. agent-N names are "
                    "never reused, so there is no history to show.")
            return _result(text, {"messages": []})
    with ctx.db() as db:
        room = directory.room_by_name(db, NAMES)
        page = history_page.read(db, ctx.record, room["room_id"] if room else None,
                                 identity, limit, skip=skip, window=window)
        rows, effective, from_archive = page.rows, page.effective, page.from_archive
        # comms.db's books hold no row for an older message, and a row under its id is
        # another message's.
        ids = [m.id for m, *_ in rows if not from_archive(m)]
        dropped = _dropped(db, ids)
        # A send returns before its message is routed, and until then no queue has a row
        # for it. How far routing has come is read before the queue: a message routed
        # between the two reads then counts as waiting for this one answer, where the
        # other order would call it delivered while it waits.
        routed_to = daemon.routed_to()
        waiting = {i for i in map(str, ids) if i.isdigit() and int(i) > routed_to}
        waiting |= _waiting(db, ids)
    lines = [] if rows else [f"no {NAMES} history for {identity}."]
    messages = []
    for m, ml, author, direction in rows:
        older = from_archive(m)
        gone = {} if older else dropped.get(str(m.id), {})
        lines.append(f"{m.id}  {m.timestamp}  {direction:<4} {author.qualified} "  # noqa: MX7 -- MCP history rows stay ISO UTC, ruled
                     f"({author.tier}, {attribution.rendered(author.attribution)})"
                     f"  -> {', '.join(ml.recipients)}"
                     + (f" re:{ml.reply_to}" if ml.reply_to else "")
                     + _audience(ml, effective) + _marks_text(ml) + _gone(m, gone))
        lines += [f"      {line}" for line in ml.text.splitlines()]
        messages.append({
            "id": str(m.id), "from": author.qualified, "to": list(ml.recipients),
            "text": ml.text, "at": str(m.timestamp),
            "attribution": attribution.rendered(author.attribution),
            "state": ARCHIVED if older else _state(m, gone, waiting=str(m.id) in waiting)})
    if window is not None:
        lines.append(f"(time-scoped to the {identity} binding: {window[0]} .. "
                     f"{window[1] if window[1] is not None else 'now'})")
    return _result("\n".join(lines), {"messages": messages})


def _dropped(db, ids) -> dict:
    """{message id: {name: why}} for the page's messages that left a queue undelivered."""
    try:
        return books.dropped_by_message(db, ids)
    except sqlite3.Error:
        return {}


def _waiting(db, ids) -> set:
    """The page's messages a recipient's queue still holds, waiting to be handed over,
    and those sent into a terminal that hasn't shown them (an open hand)."""
    mids = [int(i) for i in ids if str(i).isdigit()]
    if not mids:
        return set()
    marks = ", ".join("?" * len(mids))
    try:
        waiting = {str(row[0]) for row in db.execute(
            f"SELECT DISTINCT message_id FROM queue WHERE state = ? "
            f"AND message_id IN ({marks})", [books.WAITING, *mids])}
    except sqlite3.Error:
        return set()
    try:
        return waiting | {str(row[0]) for row in db.execute(
            f"SELECT DISTINCT message_id FROM hands WHERE ended_at IS NULL "
            f"AND message_id IN ({marks})", mids)}
    except sqlite3.Error:
        return waiting


def _audience(ml, effective: dict) -> str:
    if ml.audience:
        return f" audience: {ml.audience}"
    inherited = effective.get(ml.reply_to) if ml.reply_to else None
    return f" audience: {inherited} (inherited)" if inherited else ""


def _marks_text(ml) -> str:
    if ml.open_mark:
        return f" {machine_line.OPEN_TOKEN}"
    if ml.posture != machine_line.POSTURE_OPEN:
        return f" {machine_line.POSTURE_TOKENS[ml.posture]}"
    return ""


def _gone(m, dropped: dict) -> str:
    bits = []
    if getattr(m, "withdrawn_at", None) or books.WITHDRAWN in dropped.values():
        bits.append("[withdrawn]")
    expired = [name for name, why in dropped.items() if why == books.EXPIRED]
    if expired:
        bits.append(f"[expired for {', '.join(expired)}]")
    reserved = [name for name, why in dropped.items() if why == books.RESERVED]
    if reserved:
        bits.append(f"[dropped for {', '.join(reserved)}: reserved]")
    return "".join(f" {bit}" for bit in bits)


def _state(m, gone: dict, *, waiting: bool) -> str:
    if getattr(m, "withdrawn_at", None) or books.WITHDRAWN in gone.values():
        return WITHDRAWN
    if waiting:
        return WAITING
    if books.EXPIRED in gone.values():
        return EXPIRED
    return DELIVERED


__all__ = ["DEADLINE", "INPUTS", "NAMES_OF_TOOLS", "OUTPUTS", "RECONNECTING", "Tools",
           "descriptions", "refused"]
