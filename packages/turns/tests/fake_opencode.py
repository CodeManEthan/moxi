"""A fake OpenCode server, in process or as a stub `opencode` executable.

It speaks the parts of OpenCode 1.18.34's server the OpenCode host uses, with the
semantics measured on the real one: HTTP basic auth with user `opencode`; `POST /session`
mints the id; `prompt_async` keeps the caller's `msg_` id and answers 204; an unknown
session is a 404; `GET /session/status` is `{}` when idle and names a running session as
busy; `GET /session/:id/children` lists child sessions; the event stream (`GET /event`)
carries `server.connected`, `server.heartbeat`, `message.updated` (the user message, then
the assistant message parented to it, its final update sent twice), `session.status`,
`session.idle`, `session.error`, `session.compacted`, `session.created`, and
`message.part.updated` for a tool part when a test sends one (`tool_part`).
`POST /session/:id/summarize` runs the loop busy, sends `session.compacted`, goes idle and answers `true`; with
`summarize_route = False` it is an unknown route. `GET /session/:id` reads a session and
`POST /session/:id/fork` copies one into a new session. A permission ask (`ask`) or a
question (`ask_question`) is sent as `permission.asked` or `question.asked`, waits in
`GET /permission` or `GET /question` until `POST /permission/:id/reply` or
`POST /question/:id/reject` answers it, and each answer is kept in `answers`; with
`ask_routes = False` those are unknown routes. A prompt with `noReply` is stored as its
user message and runs no loop. `POST /tui/select-session` keeps each session it is asked
to show in `selected` and answers `true`, or the next of `select_answers`; with
`select_route = False` it is an unknown route. An unknown route gets
`missing_route_answer`: by default 1.18.34's, a 200 `text/html` web page, never a 404.
Every id here is synthetic.

As an executable (`install`), it answers `opencode serve ...`, `opencode attach URL
--session ID` and `opencode --version`, driven by `FAKE_OPENCODE_DIR` (records:
`events.jsonl`, and `sessions.json`, kept across restarts), `FAKE_OPENCODE_AUTO` ("0"
leaves turns running until a control call ends them) and `FAKE_OPENCODE_VERSION` (what
`--version` prints in place of `VERSION`). With a 2.x there it also answers `opencode
--standalone debug agents`, in 2.4.5's shape (`debug_agents`). A control route on the server
itself, `POST /__fake/<op>`, drives it. `attach` records a `window` event and runs until
`quit-window` appears in the records folder (exit 0, the person closed it) or its server
stops answering (exit 1). `FAKE_OPENCODE_WINDOW` may name `console-mode=N`, which makes
the attached window leave a Windows console's input mode changed. `opencode --server URL
--session ID` is OpenCode 2's window: it records a `window` event too, with `wire` 2, and
when its server stops answering it stays, as 2.x's window does while it reconnects.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import random
import string
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "1.18.34 (fake)"
#: The model an assistant message names.
PROVIDER, MODEL = "fakeprovider", "fake-model"
#: A `post_answers` entry that admits the prompt and closes the connection unanswered.
DROP_ADMITTED = ("drop", True)
#: One that closes the connection unanswered and admits nothing.
DROP_UNADMITTED = ("drop", False)


def _rows(*rules) -> list[dict]:
    return [dict(zip(("action", "resource", "effect"), rule, strict=True)) for rule in rules]


_READS = (("*", "*", "allow"), ("read", "*.env", "ask"), ("read", "*.env.example", "allow"))
#: What 2.4.5 puts after the person's own rules.
_LAST = _rows(("browser", "*", "deny"), ("skill", "browser", "deny"))
#: OpenCode 2.4.5's own agents as `opencode --standalone debug agents` printed them with no
#: config of the person's, shortened: fewer agents and rules, no prompt texts, no home path.
#: Each agent's last rules are `_LAST`.
AGENTS_2 = [
    {"id": "build", "name": "Build",
     "request": {"settings": {}, "headers": {}, "body": {}},
     "description": "The default agent. Executes tools based on configured permissions.",
     "mode": "primary", "hidden": False,
     "permissions": _rows(*_READS, ("question", "*", "allow"))},
    {"id": "explore", "name": "Explore",
     "request": {"settings": {}, "headers": {}, "body": {}}, "system": "(cut)",
     "mode": "subagent", "hidden": False,
     "permissions": _rows(*_READS, ("*", "*", "deny"), ("shell", "*", "allow"),
                          ("webfetch", "*", "allow"), ("read", "*", "allow"),
                          ("subagent", "*", "deny"))},
    {"id": "general", "name": "General",
     "request": {"settings": {}, "headers": {}, "body": {}},
     "mode": "subagent", "hidden": False,
     "permissions": _rows(*_READS, ("question", "*", "deny"), ("subagent", "*", "deny"))},
    {"id": "plan", "name": "Plan",
     "request": {"settings": {}, "headers": {}, "body": {}},
     "mode": "primary", "hidden": False,
     "permissions": _rows(*_READS, ("question", "*", "allow"), ("edit", "*", "deny"),
                          ("edit", "/h/.opencode/plan/*", "allow"))},
    {"id": "title", "name": "Title",
     "request": {"settings": {}, "headers": {}, "body": {}}, "system": "(cut)",
     "mode": "primary", "hidden": True,
     "permissions": _rows(*_READS, ("*", "*", "deny"))},
]
#: The names 2.4.5 turns into its own in a config's `permission` table (its source).
PERMISSION_NAMES_2 = {"apply_patch": "edit", "bash": "shell", "patch": "edit",
                      "task": "subagent", "write": "edit"}


def permission_rows_2(table: dict) -> list[dict]:
    """An agent's `permission` table as 2.4.5 resolves it, in its order."""
    return _rows(*((PERMISSION_NAMES_2.get(key, key), pattern, effect)
                   for key, value in table.items()
                   for pattern, effect in ({"*": value} if isinstance(value, str)
                                           else value).items()))


def debug_agents(config: dict) -> str:
    """What `opencode --standalone debug agents` prints on 2.4.5 under `config`: its own
    `permissions` list for every agent, kept as written, then each agent's `permission`."""
    given = config.get("agent", {})
    return json.dumps([{**agent, "permissions": [
        *agent["permissions"], *config.get("permissions", []),
        *permission_rows_2(given.get(agent["id"], {}).get("permission", {})), *_LAST]}
        for agent in AGENTS_2], indent=2)


class _Server(ThreadingHTTPServer):
    """The fake's HTTP server, bound without a hostname lookup.

    `HTTPServer.server_bind` calls `socket.getfqdn` for its display name. A launch waits
    on this server from another process, so its listening time must not depend on the
    system resolver.
    """

    def server_bind(self):
        import socketserver

        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def mint(prefix: str) -> str:
    ms = int(time.time() * 1000)
    tail = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(14))
    return f"{prefix}_{(ms * 0x1000 + random.randint(1, 4000)) & 0xFFFFFFFFFFFF:012x}{tail}"


#: What OpenCode 1.18.34 answers for a route it does not have: its web app's page.
WEB_PAGE = (200, "text/html",
            "<!doctype html><html><head><title>OpenCode</title></head><body></body></html>")
#: What an older server answers for one: a plain-text 404.
PLAIN_404 = (404, "text/plain", "404 Not Found")


class FakeOpenCode:
    """One fake server. Thread-safe; every state change is one event or more."""

    def __init__(self, *, password="pw", heartbeat=10.0, auto=True, store=None,
                 finish_after=0.05):
        self.password = password
        self.heartbeat = heartbeat
        self.auto = auto
        self.finish_after = finish_after
        self.store = Path(store) if store else None
        self.lock = threading.RLock()
        self.sessions: dict = {}
        self.clients: list = []
        self.requests: list = []           # (method, path, body) of every request
        self.stalled = False
        self.post_answers: list = []       # (status, body) to answer the next posts with
        self.status_answers: list = []     # (status, raw body) for the next status reads
        self._stop = threading.Event()
        self.httpd = None
        self.url = None
        #: False: a prompt is admitted and runs, but no reply is ever written.
        self.reply_to_prompts = True
        #: False: the server has no summarize route.
        self.summarize_route = True
        #: (status, content type, raw body) for a route the server does not have.
        self.missing_route_answer = WEB_PAGE
        #: (status, body) to answer the next summarize posts with, in place of running.
        self.summarize_answers: list = []
        #: False: the server has no `/tui/select-session` route.
        self.select_route = True
        #: (status, body) to answer the next select-session asks with.
        self.select_answers: list = []
        #: Every session a select-session ask named, in order.
        self.selected: list = []
        #: Set: `POST /session` answers only once it is set, as OpenCode answers its first
        #: session only once it has installed its plugins' packages.
        self.create_gate: threading.Event | None = None
        #: False: the server has no ask routes.
        self.ask_routes = True
        #: The open asks by request id, each `(kind, properties)`.
        self.asks: dict = {}
        #: Every answer, in order: `(request id, reply)`, a question's reply `reject`.
        self.answers: list = []
        if self.store and self.store.exists():
            # A session's status lives in the server's memory: a new server finds every
            # stored session idle.
            self.sessions = json.loads(self.store.read_text())
            for session in self.sessions.values():
                session.update(status="idle", running=None)

    # ------------------------------------------------------------- lifecycle
    def start(self) -> "FakeOpenCode":
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                fake.handle(self, "GET")

            def do_POST(self):
                fake.handle(self, "POST")

        self.httpd = _Server(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        threading.Thread(target=self._heartbeats, daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self.close_streams()
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()

    def _heartbeats(self):
        while not self._stop.wait(self.heartbeat):
            self.emit("server.heartbeat", {})

    def _save(self):
        if self.store:
            self.store.write_text(json.dumps(self.sessions))

    # ------------------------------------------------------------- events
    def emit(self, kind: str, props: dict) -> None:
        data = json.dumps({"id": mint("evt"), "type": kind, "properties": props})
        with self.lock:
            if self.stalled:
                return
            clients = list(self.clients)
        for c in clients:
            c.put(data)

    def close_streams(self) -> None:
        with self.lock:
            clients, self.clients = list(self.clients), []
        for c in clients:
            c.put(None)

    # ------------------------------------------------------------- the http side
    def authorized(self, handler) -> bool:
        if not self.password:
            return True
        want = base64.b64encode(f"opencode:{self.password}".encode()).decode()
        return handler.headers.get("authorization") == f"Basic {want}"

    def reply(self, handler, status: int, body=None, raw: str | None = None,
              content_type: str = "application/json"):
        data = (raw if raw is not None else
                ("" if body is None else json.dumps(body))).encode()
        handler.send_response(status)
        handler.send_header("content-type", content_type)
        handler.send_header("content-length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    def handle(self, handler, method: str):
        path = handler.path.split("?", 1)[0]
        length = int(handler.headers.get("content-length") or 0)
        raw = handler.rfile.read(length) if length else b""
        body = json.loads(raw) if raw else None
        with self.lock:
            self.requests.append((method, path, body))
        if path.startswith("/__fake/"):
            return self.reply(handler, 200, self.control(path[len("/__fake/"):], body or {}))
        if not self.authorized(handler):
            return self.reply(handler, 401)
        if method == "GET" and path == "/event":
            return self.serve_events(handler)
        if method == "GET" and path == "/global/health":
            return self.reply(handler, 200, {"healthy": True, "version": VERSION})
        if method == "GET" and path == "/session/status":
            with self.lock:
                if self.status_answers:
                    status, text = self.status_answers.pop(0)
                    return self.reply(handler, status, raw=text)
                busy = {sid: {"type": s["status"]} for sid, s in self.sessions.items()
                        if s["status"] != "idle"}
            return self.reply(handler, 200, busy)
        if method == "POST" and path == "/tui/select-session" and self.select_route:
            with self.lock:
                answer = self.select_answers.pop(0) if self.select_answers else None
                if answer is None:
                    self.selected.append((body or {}).get("sessionID"))
            if answer is not None:
                return self.reply(handler, answer[0], answer[1])
            return self.reply(handler, 200, body=True)
        if method == "POST" and path == "/session":
            if self.create_gate is not None:
                self.create_gate.wait(60)
            return self.reply(handler, 200, self.create_session((body or {}).get("title")))
        parts = path.strip("/").split("/")
        if self.ask_routes and parts[0] in ("permission", "question"):
            answered = self.handle_ask(handler, method, parts, body)
            if answered:
                return None
        if len(parts) >= 2 and parts[0] == "session":
            sid = parts[1]
            with self.lock:
                session = self.sessions.get(sid)
            if session is None:
                return self.reply(handler, 404, {"name": "NotFoundError", "data": {
                    "message": f"Session not found: {sid}"}})
            if method == "GET" and parts[2:] == []:
                return self.reply(handler, 200, {"id": sid, "title": session["title"]})
            if method == "POST" and parts[2:] == ["fork"]:
                return self.reply(handler, 200, self.fork(sid))
            if method == "GET" and parts[2:] == ["message"]:
                with self.lock:
                    return self.reply(handler, 200, list(session["messages"]))
            if method == "GET" and parts[2:] == ["children"]:
                with self.lock:
                    kids = [{"id": k, "parentID": sid, "title": s["title"]}
                            for k, s in self.sessions.items() if s.get("parent") == sid]
                return self.reply(handler, 200, kids)
            if method == "POST" and parts[2:] == ["prompt_async"]:
                with self.lock:
                    answer = self.post_answers.pop(0) if self.post_answers else None
                mid = (body or {}).get("messageID")
                if answer is not None and answer[0] == "drop":
                    if answer[1]:
                        self.prompt(sid, mid, body)
                    handler.close_connection = True
                    handler.connection.close()
                    return None
                if answer is not None:
                    return self.reply(handler, answer[0], answer[1])
                if not mid or not str(mid).startswith("msg"):
                    return self.reply(handler, 400, {"name": "BadRequest", "data": {
                        "message": "Expected a string starting with \"msg\""}})
                if (body or {}).get("noReply") is True:
                    self.note(sid, mid, body)
                else:
                    self.prompt(sid, mid, body)
                return self.reply(handler, 204)
            if method == "POST" and parts[2:] == ["summarize"] and self.summarize_route:
                with self.lock:
                    answer = (self.summarize_answers.pop(0) if self.summarize_answers
                              else None)
                if answer is not None:
                    return self.reply(handler, answer[0], answer[1])
                self.summarize(sid)
                return self.reply(handler, 200, body=True)
        status, content_type, text = self.missing_route_answer
        return self.reply(handler, status, raw=text, content_type=content_type)

    def handle_ask(self, handler, method: str, parts: list, body) -> bool:
        """The ask routes; False for a path that is none of them."""
        kind = "permission.asked" if parts[0] == "permission" else "question.asked"
        if method == "GET" and len(parts) == 1:
            with self.lock:
                listed = [props for k, props in self.asks.values() if k == kind]
            self.reply(handler, 200, listed)
            return True
        verb = "reply" if kind == "permission.asked" else "reject"
        if method != "POST" or len(parts) != 3 or parts[2] != verb:
            return False
        with self.lock:
            found = self.asks.get(parts[1])
            if found is None or found[0] != kind:
                found = None
            else:
                del self.asks[parts[1]]
                answer = (body or {}).get("reply") if verb == "reply" else "reject"
                self.answers.append((parts[1], answer))
        if found is None:
            self.reply(handler, 404, {"name": "NotFoundError", "data": {
                "message": f"no open ask {parts[1]}"}})
            return True
        replied = "permission.replied" if verb == "reply" else "question.rejected"
        self.emit(replied, {"sessionID": found[1]["sessionID"], "requestID": parts[1],
                            **({"reply": answer} if verb == "reply" else {})})
        self.reply(handler, 200, body=True)
        return True

    def ask(self, sid, permission, patterns=("*",), *, emit=True) -> str:
        """A permission ask of session `sid`, open until it is answered; returns its id.
        With `emit` false it is only listed, as one the stream missed."""
        rid = mint("per")
        props = {"id": rid, "sessionID": sid, "permission": permission,
                 "patterns": list(patterns), "metadata": {}, "always": []}
        with self.lock:
            self.asks[rid] = ("permission.asked", props)
        if emit:
            self.emit("permission.asked", props)
        return rid

    def ask_question(self, sid, *, emit=True) -> str:
        """A question of session `sid`, open until it is answered; returns its id."""
        rid = mint("que")
        props = {"id": rid, "sessionID": sid, "questions": [
            {"question": "Which one?", "header": "Pick", "options": []}]}
        with self.lock:
            self.asks[rid] = ("question.asked", props)
        if emit:
            self.emit("question.asked", props)
        return rid

    def serve_events(self, handler):
        q = queue.Queue()
        with self.lock:
            self.clients.append(q)
        handler.send_response(200)
        handler.send_header("content-type", "text/event-stream")
        handler.send_header("cache-control", "no-cache")
        handler.end_headers()
        try:
            handler.wfile.write(("data: " + json.dumps(
                {"id": mint("evt"), "type": "server.connected", "properties": {}})
                + "\n\n").encode())
            handler.wfile.flush()
            while True:
                item = q.get()
                if item is None:
                    break
                handler.wfile.write(f"data: {item}\n\n".encode())
                handler.wfile.flush()
        except OSError:
            pass
        finally:
            with self.lock:
                if q in self.clients:
                    self.clients.remove(q)
            handler.close_connection = True

    # ------------------------------------------------------------- the session side
    def tool_part(self, sid, call_id, tool, status, *, part_id=None, output="ok") -> str:
        """One `message.part.updated` for a tool part, in 1.18.34's shape: `pending`
        (empty input), `running`, then `completed` or `error`; the part's id holds across
        its updates and `callID` ties them. Returns the part's id."""
        part_id = part_id or mint("prt")
        now = int(time.time() * 1000)
        state = {"status": status, "input": {} if status == "pending" else {"text": "x"}}
        if status == "pending":
            state["raw"] = ""
        if status in ("running", "completed", "error"):
            state["time"] = {"start": now}
        if status == "completed":
            state.update(output=output, metadata={"truncated": False}, title="")
            state["time"]["end"] = now
        if status == "error":
            state["error"] = "the tool failed"
            state["time"]["end"] = now
        self.emit("message.part.updated", {"sessionID": sid, "time": now, "part": {
            "id": part_id, "messageID": mint("msg"), "sessionID": sid, "type": "tool",
            "tool": tool, "callID": call_id, "state": state}})
        return part_id

    def create_session(self, title=None, parent=None) -> dict:
        sid = mint("ses")
        with self.lock:
            self.sessions[sid] = {"title": title or "New session", "messages": [],
                                  "status": "idle", "running": None, "parent": parent}
            self._save()
        info = {"id": sid, **({"parentID": parent} if parent else {})}
        self.emit("session.created", {"sessionID": sid, "info": info})
        return {"id": sid, "title": self.sessions[sid]["title"]}

    def fork(self, sid) -> dict:
        """A new session holding a copy of `sid`'s messages."""
        new = mint("ses")
        with self.lock:
            source = self.sessions[sid]
            self.sessions[new] = {"title": f"{source['title']} (fork #1)",
                                  "messages": json.loads(json.dumps(source["messages"])),
                                  "status": "idle", "running": None, "parent": None,
                                  "forked_from": sid}
            self._save()
        self.emit("session.created", {"sessionID": new, "info": {"id": new}})
        return {"id": new, "title": self.sessions[new]["title"]}

    def _message(self, sid, info, text=""):
        with self.lock:
            msgs = self.sessions[sid]["messages"]
            for m in msgs:
                if m["info"]["id"] == info["id"]:
                    m["info"] = dict(info)
                    break
            else:
                msgs.append({"info": dict(info),
                             "parts": [{"type": "text", "text": text}] if text else []})
            self._save()
        self.emit("message.updated", {"sessionID": sid, "info": dict(info)})

    def set_status(self, sid, status):
        with self.lock:
            self.sessions[sid]["status"] = status
            self._save()
        self.emit("session.status", {"sessionID": sid, "status": {"type": status}})

    def note(self, sid, mid, body):
        """A prompt with `noReply`: its user message, with its parts as posted; no loop
        runs."""
        now = int(time.time() * 1000)
        info = {"id": mid, "role": "user", "sessionID": sid, "time": {"created": now}}
        with self.lock:
            self.sessions[sid]["messages"].append(
                {"info": dict(info), "parts": list((body or {}).get("parts") or [])})
            self._save()
        self.emit("message.updated", {"sessionID": sid, "info": info})

    def prompt(self, sid, mid, body=None, *, text=None):
        """Admit a prompt: its user message, busy, and an assistant message parented to
        it. A running turn is steered: its reply ends at `finish=tool-calls`."""
        text = text if text is not None else " ".join(
            p.get("text", "") for p in (body or {}).get("parts") or [])
        now = int(time.time() * 1000)
        with self.lock:
            running = self.sessions[sid]["running"]
        self._message(sid, {"id": mid, "role": "user", "sessionID": sid,
                            "time": {"created": now}}, text)
        if running is not None:
            self._message(sid, dict(running, finish="tool-calls",
                                    time={"created": running["time"]["created"],
                                          "completed": now}))
        else:
            self.set_status(sid, "busy")
        if not self.reply_to_prompts:
            return
        assistant = {"id": mint("msg"), "role": "assistant", "sessionID": sid,
                     "parentID": mid, "providerID": PROVIDER, "modelID": MODEL,
                     "time": {"created": int(time.time() * 1000)}}
        with self.lock:
            self.sessions[sid]["running"] = assistant
        self._message(sid, assistant)
        if self.auto:
            threading.Timer(self.finish_after, self.finish, args=(sid,)).start()

    def finish(self, sid, finish="stop", error=None, *, idle=True):
        """End the running turn: its assistant message completes (sent twice, as the
        real server does), then idle."""
        with self.lock:
            session = self.sessions[sid]
            running, session["running"] = session["running"], None
        if running is not None:
            done = dict(running, finish=finish,
                        time={"created": running["time"]["created"],
                              "completed": int(time.time() * 1000)})
            if error:
                done["error"] = error
            self._message(sid, done)
            self.emit("message.updated", {"sessionID": sid, "info": done})
        if idle:
            self.go_idle(sid)

    def go_idle(self, sid):
        self.set_status(sid, "idle")
        self.emit("session.idle", {"sessionID": sid})

    def abort(self, sid):
        """Esc: the running turn's assistant message ends with `MessageAbortedError`."""
        self.finish(sid, finish=None, error={"name": "MessageAbortedError"})

    def error(self, sid, message="boom"):
        self.emit("session.error", {"sessionID": sid, "error": {
            "name": "UnknownError", "data": {"message": message}}})
        self.finish(sid, finish=None, error={"name": "UnknownError"})

    def compacted(self, sid):
        self.emit("session.compacted", {"sessionID": sid})

    def summarize(self, sid):
        """A compaction: the loop runs, the session is compacted, then idle."""
        self.set_status(sid, "busy")
        self.compacted(sid)
        self.go_idle(sid)

    def type(self, sid, text="typed"):
        """A prompt of the person's own (a window's)."""
        self.prompt(sid, mint("msg"), text=text)

    def window_new(self, title=None) -> dict:
        """A top-level session a window's `/new` starts: no parent, on the stream."""
        return self.create_session(title)

    # ------------------------------------------------------------- control
    def control(self, op: str, body: dict) -> dict:
        sid = body.get("session")
        if op == "finish":
            self.finish(sid, finish=body.get("finish", "stop"))
        elif op == "new":
            return self.window_new(body.get("title"))
        elif op == "type":
            self.type(sid, body.get("text", "typed"))
        elif op == "ask":
            return {"id": self.ask(sid, body.get("permission", "bash"))}
        elif op == "question":
            return {"id": self.ask_question(sid)}
        elif op == "answers":
            with self.lock:
                return {"answers": [list(a) for a in self.answers],
                        "open": sorted(self.asks)}
        elif op == "sessions":
            with self.lock:
                return {"sessions": {k: {"status": v["status"],
                                         "forked_from": v.get("forked_from"),
                                         "messages": [m["info"] for m in v["messages"]]}
                                     for k, v in self.sessions.items()}}
        return {"ok": True}


# --------------------------------------------------------------------------- as a binary

def event(kind: str, **fields) -> None:
    value = os.environ.get("FAKE_OPENCODE_DIR")
    if not value:
        return
    records_dir = Path(value)
    records_dir.mkdir(parents=True, exist_ok=True)
    with (records_dir / "events.jsonl").open("a") as fh:
        fh.write(json.dumps({"event": kind, "pid": os.getpid(), "t": time.time(),
                            **fields}) + "\n")


def serve(argv) -> int:
    config = json.loads(os.environ.get("OPENCODE_CONFIG_CONTENT") or "{}")
    value = os.environ.get("FAKE_OPENCODE_DIR")
    fake = FakeOpenCode(password=os.environ.get("OPENCODE_SERVER_PASSWORD"),
                        auto=os.environ.get("FAKE_OPENCODE_AUTO", "1") != "0",
                        store=(Path(value) / "sessions.json") if value else None)
    fake.start()
    event("serve", argv=argv, url=fake.url, config=config, cwd=os.getcwd(),
          password=bool(os.environ.get("OPENCODE_SERVER_PASSWORD")))
    sys.stdout.write(f"timestamp=0 level=INFO message=\"opencode server listening on "
                     f"{fake.url}\"\n")
    sys.stdout.flush()
    try:
        while True:
            if value and (Path(value) / "stop-server").exists():
                (Path(value) / "stop-server").unlink()
                return 0
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    return 0


def attach(argv) -> int:
    """`opencode attach URL --session ID`: a window that records where it runs and stays
    until `quit-window` appears in the records folder or its server stops answering.
    `opencode --server URL --session ID`, OpenCode 2's, stays when its server stops
    answering: it says it reconnects."""
    import urllib.error
    import urllib.request

    wire = 2 if argv[:1] == ["--server"] else 1
    url, session = argv[1], argv[argv.index("--session") + 1]
    value = os.environ.get("FAKE_OPENCODE_DIR")
    records_dir = Path(value) if value else None
    foreground = None
    if hasattr(os, "tcgetpgrp"):
        try:
            foreground = os.tcgetpgrp(0) == os.getpgrp()
        except OSError:
            foreground = False
    modes = dict(part.partition("=")[::2] for part in
                 os.environ.get("FAKE_OPENCODE_WINDOW", "").split(",") if part)
    console = _console_mode(0)
    event("window", url=url, session=session, wire=wire, ppid=os.getppid(),
          pgid=os.getpgrp() if hasattr(os, "getpgrp") else None,
          sid=os.getsid(0) if hasattr(os, "getsid") else None,
          stdin_tty=os.isatty(0), foreground=foreground,
          password=bool(os.environ.get("OPENCODE_SERVER_PASSWORD")), console=console)
    if "console-mode" in modes:
        _set_console_mode(0, int(modes["console-mode"], 0))
    password = os.environ.get("OPENCODE_SERVER_PASSWORD") or ""
    token = base64.b64encode(f"opencode:{password}".encode()).decode()
    misses = 0
    while True:
        if records_dir is not None and (records_dir / "quit-window").exists():
            (records_dir / "quit-window").unlink()
            event("window-exit", url=url, status=0)
            return 0
        health = "/global/health" if wire == 1 else "/api/info"
        request = urllib.request.Request(f"{url}{health}",
                                         headers={"authorization": f"Basic {token}"})
        try:
            urllib.request.urlopen(request, timeout=1).read()
            misses = 0
        except (OSError, urllib.error.URLError):
            misses += 1
            if misses >= 3 and wire == 1:
                event("window-exit", url=url, status=1)
                return 1
        time.sleep(0.1)


def _console_mode(fd: int):
    """The Windows console mode of `fd`, or None off Windows or for another device."""
    if sys.platform != "win32":
        return None
    import ctypes
    import msvcrt
    from ctypes import wintypes

    mode = wintypes.DWORD()
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
    if not ctypes.WinDLL("kernel32").GetConsoleMode(handle, ctypes.byref(mode)):
        return None
    return mode.value


def _set_console_mode(fd: int, mode: int) -> None:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    ctypes.WinDLL("kernel32").SetConsoleMode(
        wintypes.HANDLE(msvcrt.get_osfhandle(fd)), wintypes.DWORD(mode))


def main(argv) -> int:
    if "--version" in argv:
        print(os.environ.get("FAKE_OPENCODE_VERSION", VERSION))
        return 0
    if argv == ["--standalone", "debug", "agents"] \
            and "2." in os.environ.get("FAKE_OPENCODE_VERSION", "")[:12]:
        print(debug_agents(json.loads(os.environ.get("OPENCODE_CONFIG_CONTENT") or "{}")))
        return 0
    if argv[:1] == ["serve"]:
        return serve(argv)
    if argv[:1] in (["attach"], ["--server"]):
        return attach(argv)
    print(f"fake opencode: unknown arguments {argv}", file=sys.stderr)
    return 2


def install(bin_dir: Path, name: str = "opencode") -> Path:
    """Write a stand-in `name` into `bin_dir` that runs this stub, and return its path."""
    from moxi_dev.testing import console_script

    bin_dir.mkdir(parents=True, exist_ok=True)
    return console_script(bin_dir, name, (
        "import runpy, sys\n"
        f"sys.argv[0] = {str(Path(__file__).resolve())!r}\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n"))


def control(url: str, op: str, **body) -> dict:
    import urllib.request

    req = urllib.request.Request(f"{url}/__fake/{op}", data=json.dumps(body).encode(),
                                 method="POST", headers={"content-type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=5).read() or b"{}")


def events(records_dir: Path) -> list:
    path = records_dir / "events.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
