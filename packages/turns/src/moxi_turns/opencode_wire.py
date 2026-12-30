"""What turns' OpenCode host says to one major version of OpenCode's server.

A wire owns the server's argv, the window's argv, the routes the host calls, the bodies
it posts and how their answers read. The harness (`opencode.OpenCodeHarness`) keeps the
turn ledger, the hold and the asks once, and asks its wire wherever it writes a route.

`Wire1` speaks OpenCode 1 (measured on 1.18 and 1.19): its server under
`opencode serve`, its window under `opencode attach`, its routes under `/session`.
`Wire2` speaks OpenCode 2: its window is `opencode --server URL --session ID`, its
routes are under `/api`, and its heartbeat comes every 15 s. `wire_for` picks one by the
major version `opencode --version` gave.
"""

from __future__ import annotations

import random
import re
import string
import time
from dataclasses import dataclass
from urllib.parse import quote

#: The HTTP route a window looks at to learn whether its server still answers.
HEALTH_1 = "/global/health"
#: OpenCode 2's: its `/global/health` answers any caller with a web page.
HEALTH_2 = "/api/info"


def mint_message_id(n: int = 1) -> str:
    """A message id in OpenCode's own `msg_` format: 12 hex digits of
    `milliseconds * 4096 + n`, then 14 base62 characters. The server keeps it."""
    ms = int(time.time() * 1000)
    tail = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(14))
    return f"msg_{(ms * 0x1000 + n) & 0xFFFFFFFFFFFF:012x}{tail}"


#: The mark in the id of everything turns' host puts in an OpenCode 2 inbox, so a sweep
#: knows turns' own items, a killed host's included, from anybody else's.
MARK = "moxiturns"


def mint_marked_id() -> str:
    """A message id in OpenCode's `msg_` format that carries turns' mark: 12 hex digits
    of the time in milliseconds, the mark, then 8 base62 characters."""
    ms = int(time.time() * 1000)
    tail = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(8))
    return f"msg_{(ms * 0x1000 + 1) & 0xFFFFFFFFFFFF:012x}{MARK}{tail}"


def is_marked(item_id) -> bool:
    """Whether an inbox item's id carries turns' mark (`mint_marked_id`)."""
    return isinstance(item_id, str) and item_id.startswith("msg_") and \
        item_id[16:16 + len(MARK)] == MARK


@dataclass(frozen=True)
class Fact:
    """One raw event of OpenCode 2, as the host reads it.

    `kind` is `busy` (an execution started), `idle` (it ended: `detail` its outcome,
    `succeeded`, `failed` or `interrupted`, `reason` an interrupt's reason and `error`
    a failure's words), `enqueued` (`id` an inbox item, `detail` its type), `delivered`
    or `cancelled` (`id` an inbox item), `step` (`id` its reply, `detail` its finish,
    `error` a failed step's words, `tokens` its use), `child` (`id` a session made under
    `session`), `new session` (`id` a top-level session), `forked` (`id` a fork of
    `session`), `compacted`, `compact failed` (`error`), or `ask` (`id` the request,
    `reason` `permission` or `form`, `detail` what it asks). `session` is the session
    the event is about."""

    kind: str
    session: str | None
    id: str | None = None
    detail: str | None = None
    reason: str | None = None
    error: str | None = None
    tokens: dict | None = None


def _words(error) -> str | None:
    """The words of OpenCode 2's structured error, or None."""
    if isinstance(error, dict):
        said = error.get("message") or error.get("type")
        return str(said) if said else None
    return str(error) if error else None


def fact_of(event) -> Fact | None:
    """The fact one OpenCode 2 event says (`Fact`), or None for one the host doesn't
    read. Its fields sit under `data`."""
    if not isinstance(event, dict):
        return None
    kind, data = event.get("type"), event.get("data")
    if not isinstance(kind, str) or not isinstance(data, dict):
        return None
    sid = data.get("sessionID") if isinstance(data.get("sessionID"), str) else None
    if kind == "session.execution.started":
        return Fact("busy", sid)
    if kind.startswith("session.execution.") and kind != "session.execution.started":
        outcome = kind.rsplit(".", 1)[1]
        if outcome not in ("succeeded", "failed", "interrupted"):
            return None
        reason = data.get("reason") if isinstance(data.get("reason"), str) else None
        return Fact("idle", sid, detail=outcome, reason=reason,
                    error=_words(data.get("error")))
    if kind in ("session.inbox.enqueued", "session.inbox.delivered",
                "session.inbox.cancelled"):
        item_id = data.get("inboxID")
        if not isinstance(item_id, str):
            return None
        item = data.get("item") if isinstance(data.get("item"), dict) else {}
        typed = item.get("type") if isinstance(item.get("type"), str) else None
        return Fact(kind.rsplit(".", 1)[1], sid, id=item_id, detail=typed)
    if kind in ("session.step.ended", "session.step.failed"):
        finish = data.get("finish") if isinstance(data.get("finish"), str) else None
        if kind == "session.step.failed" and finish is None:
            finish = "error"
        tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else None
        return Fact("step", sid, id=data.get("assistantMessageID"), detail=finish,
                    error=_words(data.get("error")), tokens=tokens)
    if kind == "session.created":
        parent = data.get("parentID") if isinstance(data.get("parentID"), str) else None
        if sid is None:
            return None
        return Fact("child", parent, id=sid) if parent else Fact("new session", None,
                                                                 id=sid)
    if kind == "session.forked":
        parent = data.get("parentID")
        return Fact("forked", parent, id=sid) if sid and isinstance(parent, str) else None
    if kind == "session.compaction.ended":
        return Fact("compacted", sid)
    if kind == "session.compaction.failed":
        return Fact("compact failed", sid, error=_words(data.get("error")))
    if kind == "permission.asked":
        return ask_fact("permission", data)
    if kind == "form.created":
        return ask_fact("form", data.get("form"))
    return None


def ask_fact(reason: str, record) -> Fact | None:
    """The `ask` fact of one open ask's record, as `permission.asked` and the open
    permission list carry it (`Permission.Request`), or as `form.created` and the open
    form list carry a form (`Form.Info`); None for a record the host can't answer."""
    if not isinstance(record, dict):
        return None
    owner, ask_id = record.get("sessionID"), record.get("id")
    if not isinstance(ask_id, str) or not ask_id or not isinstance(owner, str):
        return None
    if reason == "form":
        return Fact("ask", owner, id=ask_id, reason="form",
                    detail=str(record.get("title") or "a form"))
    resources = record.get("resources")
    what = str(record.get("action"))
    if isinstance(resources, list) and resources:
        what += f" ({', '.join(str(r) for r in resources)})"
    return Fact("ask", owner, id=ask_id, reason="permission", detail=what)


def outcome_2(execution: str | None, reason: str | None, finish: str | None, *,
              stepped: bool) -> str:
    """A turn's outcome on OpenCode 2: a failed execution is `error`; an interrupted one
    `aborted` for the reason `user`, else `error`; a succeeded one follows its last
    step's `finish`: `content-filter` is `refusal`, `error` or no step is `error`,
    anything else `answer`. `execution` None reads a turn that ended at a delivery, by
    its last step."""
    if execution == "failed":
        return "error"
    if execution == "interrupted":
        return "aborted" if reason == "user" else "error"
    if not stepped or finish == "error":
        return "error"
    if finish == "content-filter":
        return "refusal"
    return "answer"


def idle_from_status(status: int, body, session_id: str) -> bool:
    """Whether a `GET /session/status` answer says the session is idle. Only a 200 whose
    body is a JSON object with no entry for the session, or an entry of type idle, does;
    an error, an empty or malformed body, or any other entry is not idle."""
    if status != 200 or not isinstance(body, dict):
        return False
    entry = body.get(session_id)
    if entry is None:
        return True
    return isinstance(entry, dict) and entry.get("type") == "idle"


def context_of(info: dict) -> int | None:
    """An assistant message's context in tokens: `tokens.input + cache.read +
    cache.write`, or None when it gives no positive count."""
    tokens = info.get("tokens")
    if not isinstance(tokens, dict):
        return None
    cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
    total = 0
    for value in (tokens.get("input"), cache.get("read"), cache.get("write")):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            value = 0
        total += int(value)
    return total if total > 0 else None


class Wire1:
    """OpenCode 1's server: `opencode serve`, `opencode attach`, `/session` routes."""

    major = 1
    #: What a session on this wire can do (`Harness.can`).
    can = frozenset({
        "agents",
        "clear",
        "compact",
        "deliver",
        "environ",
        "keep",
        "only-if-idle",
        "stop-handler",
    })
    #: The longest the event stream may stay silent: three of 1.x's 10 s heartbeats.
    silence = 30.0
    health = HEALTH_1
    events = "/event"
    status = "/session/status"
    sessions = "/session"
    select_session = "/tui/select-session"
    #: The open asks' lists, by the event kind that brings each.
    ask_lists = (("permission.asked", "/permission"), ("question.asked", "/question"))

    @staticmethod
    def serve_argv(binary: str) -> list:
        return [binary, "serve", "--hostname", "127.0.0.1", "--port", "0", "--print-logs",
                "--log-level", "INFO"]

    @staticmethod
    def window_argv(binary: str, url: str, session_id: str) -> list[str]:
        """`opencode attach` on one session of a running server."""
        return [binary, "attach", url, "--session", str(session_id)]

    @staticmethod
    def session_request(*, resume: str | None, fork: str | None) -> tuple:
        """The launch's one session request, `(doing, method, path, body)`: create a
        session, load the one `resume` names, or fork the one `fork` names."""
        if resume is not None:
            return f"loading session {resume}", "GET", f"/session/{resume}", None
        if fork is not None:
            return f"forking session {fork}", "POST", f"/session/{fork}/fork", {}
        return "creating the session", "POST", "/session", {}

    @staticmethod
    def session_of(body) -> dict | None:
        """The session record in a session request's answer, or None."""
        return body if isinstance(body, dict) else None

    @staticmethod
    def messages(sid: str) -> str:
        return f"/session/{sid}/message"

    @staticmethod
    def children(sid: str) -> str:
        return f"/session/{sid}/children"

    @staticmethod
    def prompt(sid: str) -> str:
        return f"/session/{sid}/prompt_async"

    @staticmethod
    def prompt_body(mid: str, text: str) -> dict:
        return {"messageID": mid, "parts": [{"type": "text", "text": text}]}

    @staticmethod
    def no_reply_body(mid: str, text: str) -> dict:
        """A prompt no loop runs for: one synthetic text part."""
        return {"messageID": mid, "noReply": True,
                "parts": [{"type": "text", "text": text, "synthetic": True}]}

    @staticmethod
    def summarize(sid: str) -> str:
        return f"/session/{sid}/summarize"

    @staticmethod
    def summarize_body(provider: str, model: str) -> dict:
        return {"providerID": provider, "modelID": model}

    @staticmethod
    def select_body(sid: str) -> dict:
        return {"sessionID": sid}

    @staticmethod
    def permission_reply(request_id: str, answer: str) -> tuple:
        """`(path, body)` of a permission ask's answer."""
        return f"/permission/{request_id}/reply", {"reply": answer}

    @staticmethod
    def question_reject(request_id: str) -> tuple:
        """`(path, body)` of a question's rejection."""
        return f"/question/{request_id}/reject", None

    @staticmethod
    def idle(status: int, body, session_id: str) -> bool:
        return idle_from_status(status, body, session_id)

    @staticmethod
    def mint_id() -> str:
        return mint_message_id()


class Wire2(Wire1):
    """OpenCode 2's server: `opencode serve`, `opencode --server`, `/api` routes. The
    routes it does not name here are `Wire1`'s."""

    major = 2
    #: Three of 2.x's 15 s heartbeats.
    silence = 45.0
    health = HEALTH_2
    sessions = "/api/session"
    #: The route of the server's own description, read once each start.
    description = "/openapi.json"

    @staticmethod
    def serve_argv(binary: str) -> list:
        return [binary, "serve", "--hostname", "127.0.0.1", "--port", "0", "--print-logs",
                "--log-level", "info"]

    @staticmethod
    def window_argv(binary: str, url: str, session_id: str) -> list[str]:
        """OpenCode 2's window on one session of a running server; it takes the
        password from the environment."""
        return [binary, "--server", url, "--session", str(session_id)]

    @staticmethod
    def session_request(*, resume: str | None, fork: str | None) -> tuple:
        if resume is not None:
            return f"loading session {resume}", "GET", f"/api/session/{resume}", None
        if fork is not None:
            return f"forking session {fork}", "POST", f"/api/session/{fork}/fork", {}
        return "creating the session", "POST", "/api/session", {}

    @staticmethod
    def session_of(body) -> dict | None:
        """OpenCode 2 answers `{"data": record}`."""
        data = body.get("data") if isinstance(body, dict) else None
        return data if isinstance(data, dict) else None

    events = "/api/event"
    #: The sessions an execution runs in, `{"data": {id: {"type": "running"}}}`: the
    #: host's idle check reads it where OpenCode 1's read the status.
    status = "/api/session/active"
    plugins = "/api/plugin"
    shells = "/api/shell"

    @staticmethod
    def data(body):
        """What an OpenCode 2 answer carries under `data`, or None."""
        return body.get("data") if isinstance(body, dict) else None

    @staticmethod
    def idle(status: int, body, session_id: str) -> bool:
        """Whether the active list says the session runs no execution: a 200 whose
        `data` is an object with no entry for it."""
        data = body.get("data") if status == 200 and isinstance(body, dict) else None
        return isinstance(data, dict) and session_id not in data

    @staticmethod
    def running(status: int, body) -> set | None:
        """The sessions the active list names, or None when it can't be read."""
        data = body.get("data") if status == 200 and isinstance(body, dict) else None
        return set(data) if isinstance(data, dict) else None

    @staticmethod
    def messages(sid: str, *, limit: int = 100, cursor: str | None = None) -> str:
        """A session's messages, newest first, `limit` at a time. A page after the first
        is asked for by its cursor alone, which holds the order: 2.7.0 refuses a cursor
        with `order`."""
        if cursor:
            return f"/api/session/{sid}/message?limit={limit}&cursor={quote(cursor, safe='')}"
        return f"/api/session/{sid}/message?order=desc&limit={limit}"

    @staticmethod
    def children(sid: str, *, cursor: str | None = None) -> str:
        """A session's child sessions, a page at a time; a later page by its cursor,
        which carries the filter (the filter beside it is ignored by 2.7.0)."""
        if cursor:
            return f"/api/session?parentID={sid}&cursor={quote(cursor, safe='')}"
        return f"/api/session?parentID={sid}"

    @staticmethod
    def shells_of(work_dir: str | None) -> str:
        """The running shells of a folder, the server's default one for None."""
        if not work_dir:
            return "/api/shell"
        return f"/api/shell?{quote('location[directory]')}={quote(work_dir, safe='')}"

    @staticmethod
    def inbox(sid: str) -> str:
        return f"/api/session/{sid}/inbox"

    @staticmethod
    def inbox_item(sid: str, item_id: str) -> str:
        return f"/api/session/{sid}/inbox/{item_id}"

    @staticmethod
    def prompt(sid: str) -> str:
        return f"/api/session/{sid}/prompt"

    @staticmethod
    def prompt_body(mid: str, text: str) -> dict:
        """Always `queue`: a prompt the person typed in the same instant finishes
        first and gets its own answer (OpenCode's own default is `steer`)."""
        return {"id": mid, "text": text, "delivery": "queue"}

    @staticmethod
    def synthetic(sid: str) -> str:
        return f"/api/session/{sid}/synthetic"

    @staticmethod
    def synthetic_body(mid: str, text: str) -> dict:
        """Text that waits in the inbox, starts nothing and goes in with the next prompt:
        `steer`, so it goes in front of a queued one, and `resume: false`."""
        return {"id": mid, "text": text, "delivery": "steer", "resume": False}

    @staticmethod
    def compact(sid: str) -> str:
        return f"/api/session/{sid}/compact"

    #: A compaction needs no model on OpenCode 2.
    compact_body: dict = {}

    @staticmethod
    def permission_reply_2(sid: str, request_id: str, decision: str,
                           message: str | None) -> tuple:
        """`(path, body)` of a permission ask's answer on OpenCode 2."""
        body = {"decision": decision}
        if message:
            body["message"] = message
        return f"/api/session/{sid}/permission/{request_id}/reply", body

    @staticmethod
    def open_asks(sid: str) -> tuple:
        """The session's open asks' lists, each `(reason, feature, path)`: the stream
        may have missed one."""
        return (("permission", "permissions", f"/api/session/{sid}/permission"),
                ("form", "forms", f"/api/session/{sid}/form"))

    @staticmethod
    def form_cancel(sid: str, form_id: str, message: str) -> str:
        """The path that deletes a form with `message`, which lets the model go on."""
        from urllib.parse import quote

        return f"/api/session/{sid}/form/{form_id}?message={quote(message)}"

    @staticmethod
    def mint_id() -> str:
        return mint_marked_id()

    #: The command that prints where OpenCode keeps its files: it starts no background
    #: service. Its `db` line names the database.
    paths_args = ("debug", "paths")
    #: The server's agents and config documents, which name the default agent's model.
    agents = "/api/agent"
    config = "/api/config"

    is_ours = staticmethod(is_marked)
    fact = staticmethod(fact_of)
    outcome = staticmethod(outcome_2)


def database_of(text) -> str | None:
    """The database path in what `opencode debug paths` prints: the rest of its `db`
    line, or None when it has no such line."""
    if not isinstance(text, str):
        return None
    for line in text.splitlines():
        name, _, rest = line.strip().partition(" ")
        if name == "db" and rest.strip():
            return rest.strip()
    return None


def default_agent_2(documents) -> str | None:
    """The agent OpenCode 2 runs a prompt that names none on, from its config documents
    (`GET /api/config`, or what `opencode --standalone debug config` prints): the
    `default_agent` of the last document that sets one, else `build`. None when the
    documents don't read as a list, or a `default_agent` isn't a name."""
    if not isinstance(documents, list):
        return None
    name = "build"
    for entry in documents:
        info = entry.get("info") if isinstance(entry, dict) else None
        if isinstance(info, dict) and "default_agent" in info:
            name = info["default_agent"]
    return name if isinstance(name, str) and name else None


def agent_model_2(agents, documents) -> dict | None:
    """`{"agent": name, "model": "provider/model" or None}` for OpenCode 2's default
    agent (`default_agent_2`), from its agents (`Agent.Info`, as `GET /api/agent` and
    `opencode --standalone debug agents` list them) and its config documents. The agent
    must be listed, run as a primary agent (`primary` or `all`) and not be hidden; its
    model is the one it names, None when it names none. None when it can't be named."""
    name = default_agent_2(documents)
    if name is None or not isinstance(agents, list):
        return None
    found = [a for a in agents if isinstance(a, dict) and a.get("id") == name]
    if len(found) != 1:
        return None
    agent = found[0]
    if agent.get("mode") not in ("primary", "all") or agent.get("hidden") is True:
        return None
    model = agent.get("model")
    if model is None:
        return {"agent": name, "model": None}
    if not isinstance(model, dict):
        return None
    provider, model_id = model.get("providerID"), model.get("id")
    if not isinstance(provider, str) or not provider or not isinstance(model_id, str) \
            or not model_id:
        return None
    return {"agent": name, "model": f"{provider}/{model_id}"}


#: What a start, a session, a delivery and a turn need of an OpenCode 2 server, each
#: `(name, method, path)`; `/openapi.json` must list every one, or the host refuses it.
NEEDED_ROUTES = (
    ("create", "POST", "/api/session"),
    ("load", "GET", "/api/session/{sessionID}"),
    ("prompt", "POST", "/api/session/{sessionID}/prompt"),
    ("inbox", "GET", "/api/session/{sessionID}/inbox"),
    ("inbox item", "DELETE", "/api/session/{sessionID}/inbox/{inboxID}"),
    ("active", "GET", "/api/session/active"),
    ("messages", "GET", "/api/session/{sessionID}/message"),
)
#: The events of a delivery, a step and an execution.
NEEDED_EVENTS = (
    "session.execution.failed",
    "session.execution.interrupted",
    "session.execution.started",
    "session.execution.succeeded",
    "session.inbox.delivered",
    "session.step.ended",
    "session.step.started",
)
#: The prompt body's fields the host sends.
NEEDED_FIELDS = ("id", "text", "delivery")
#: The features one missing route turns off, each `(feature, method, path)`.
FEATURE_ROUTES = (
    ("compact", "POST", "/api/session/{sessionID}/compact"),
    ("fork", "POST", "/api/session/{sessionID}/fork"),
    ("forms", "DELETE", "/api/session/{sessionID}/form/{formID}"),
    ("permissions", "POST", "/api/session/{sessionID}/permission/{requestID}/reply"),
    ("shells", "GET", "/api/shell"),
)


def blank_params(path: str) -> str:
    """A route's path with the names of its parameters blanked: `/a/{x}` is `/a/{}`."""
    return re.sub(r"\{[^}]*\}", "{}", path)


def _resolve(doc: dict, node, depth: int = 0):
    """`node` with a `$ref` into `doc` followed, a few deep."""
    while isinstance(node, dict) and isinstance(node.get("$ref"), str) and depth < 16:
        target = doc
        for part in node["$ref"].lstrip("#/").split("/"):
            target = target.get(part) if isinstance(target, dict) else None
        node, depth = target, depth + 1
    return node


def _constants(doc: dict, node, seen: set, depth: int = 0) -> set:
    """Every string a `const` or an `enum` under `node` names, `$ref`s followed."""
    found: set = set()
    if depth > 64:
        return found
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str):
            if ref in seen:
                return found
            seen.add(ref)
            return _constants(doc, _resolve(doc, node), seen, depth + 1)
        if isinstance(node.get("const"), str):
            found.add(node["const"])
        if isinstance(node.get("enum"), list):
            found.update(v for v in node["enum"] if isinstance(v, str))
        for value in node.values():
            found |= _constants(doc, value, seen, depth + 1)
    elif isinstance(node, list):
        for value in node:
            found |= _constants(doc, value, seen, depth + 1)
    return found


def check_openapi(doc) -> tuple[list[str], list[str]]:
    """What an OpenCode 2 server's `/openapi.json` lacks: `(missing, off)`. `missing`
    names each piece a start, a session, a delivery or a turn needs, as the refusal says
    it; `off` names each feature whose route is missing. Paths compare with their
    parameters' names blanked. A document that isn't an object misses everything."""
    doc = doc if isinstance(doc, dict) else {}
    paths = doc.get("paths") if isinstance(doc.get("paths"), dict) else {}
    have = {(method.upper(), blank_params(path))
            for path, ops in paths.items() if isinstance(ops, dict)
            for method in ops}
    missing = [f"{method} {path}" for _, method, path in NEEDED_ROUTES
               if (method, blank_params(path)) not in have]
    named = _constants(doc, doc.get("components") or {}, set())
    missing += [f"the event {name}" for name in NEEDED_EVENTS if name not in named]
    prompt = next((ops for path, ops in paths.items()
                   if blank_params(path) == "/api/session/{}/prompt"
                   and isinstance(ops, dict)), {})
    body = (((prompt.get("post") or {}).get("requestBody") or {}).get("content") or {})
    schema = _resolve(doc, ((body.get("application/json") or {}).get("schema")))
    fields = (schema or {}).get("properties") if isinstance(schema, dict) else None
    fields = fields if isinstance(fields, dict) else {}
    if prompt:
        # With no prompt route, the route is what is missing, not its fields.
        missing += [f"the prompt's {name}" for name in NEEDED_FIELDS if name not in fields]
    if "delivery" in fields and "queue" not in _constants(doc, fields["delivery"], set()):
        missing.append("the prompt's delivery queue")
    off = [feature for feature, method, path in FEATURE_ROUTES
           if (method, blank_params(path)) not in have]
    return missing, off


#: The wires by the major version each speaks.
WIRES = {1: Wire1, 2: Wire2}


def wire_for(major: int | None) -> Wire1 | None:
    """The wire for OpenCode's major version, or None for one turns doesn't run."""
    found = WIRES.get(major) if major is not None else None
    return found() if found is not None else None


__all__ = [
    "Fact",
    "HEALTH_1",
    "HEALTH_2",
    "MARK",
    "NEEDED_EVENTS",
    "NEEDED_FIELDS",
    "NEEDED_ROUTES",
    "WIRES",
    "Wire1",
    "Wire2",
    "agent_model_2",
    "ask_fact",
    "blank_params",
    "check_openapi",
    "context_of",
    "database_of",
    "default_agent_2",
    "fact_of",
    "idle_from_status",
    "is_marked",
    "mint_marked_id",
    "mint_message_id",
    "outcome_2",
    "wire_for",
]
