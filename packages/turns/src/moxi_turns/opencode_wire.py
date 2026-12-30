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


#: The wires by the major version each speaks.
WIRES = {1: Wire1, 2: Wire2}


def wire_for(major: int | None) -> Wire1 | None:
    """The wire for OpenCode's major version, or None for one turns doesn't run."""
    found = WIRES.get(major) if major is not None else None
    return found() if found is not None else None


__all__ = [
    "HEALTH_1",
    "HEALTH_2",
    "WIRES",
    "Wire1",
    "Wire2",
    "context_of",
    "idle_from_status",
    "mint_message_id",
    "wire_for",
]
