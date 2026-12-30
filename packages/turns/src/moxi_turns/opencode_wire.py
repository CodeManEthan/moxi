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
    #: Clear and compact are not offered on OpenCode 2.
    can = Wire1.can - {"clear", "compact"}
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
    "HEALTH_1",
    "HEALTH_2",
    "NEEDED_EVENTS",
    "NEEDED_FIELDS",
    "NEEDED_ROUTES",
    "WIRES",
    "Wire1",
    "Wire2",
    "blank_params",
    "check_openapi",
    "context_of",
    "idle_from_status",
    "mint_message_id",
    "wire_for",
]
