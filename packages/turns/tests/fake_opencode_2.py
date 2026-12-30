"""A fake OpenCode 2 server, in process, as turns' host meets OpenCode 2.7.0.

It speaks the parts of 2.x's server the host uses, under `/api`, with HTTP basic auth
(user `opencode`): `POST /api/session` mints a session, `GET /api/session/:id` reads one
(404 for an unknown id), `POST /api/session/:id/fork` copies one (a `session.forked`
whose `parentID` names the source, and a fork's inbox that starts with a `steer` notice),
`GET /api/session?parentID=ID` lists child sessions, `GET /api/session/active` lists the
sessions an execution runs in, `GET /api/session/:id/message` lists its messages (`user`,
`assistant`, and one `idle` message at each execution's end, carrying its outcome), and
`GET /api/shell`, `GET /api/plugin` and `GET /api/info` answer. `/openapi.json` describes
it, less whatever `missing` names. The event stream (`GET /api/event`) carries
`server.connected`, `server.heartbeat` every `heartbeat` seconds, and the session events
below.

**The inbox.** `POST /api/session/:id/prompt {id, text, delivery}` puts an item in the
session's inbox (`session.inbox.enqueued`). What 2.7.0 did, each a rule here:

  * An item starts by itself only when it is posted into an idle session, or while an
    execution runs: then it is delivered (`session.inbox.delivered`) at the running
    step's end, inside the same execution.
  * An id already delivered runs nothing: the post answers 204 and nothing happens.
  * An undelivered item stays in the inbox after an interrupt and after a failed
    execution, and runs with the next prompt anybody posts.
  * A post under the id of an item still in the inbox, left by an ended execution, does
    not start it. `DELETE /api/session/:id/inbox/:item` and then a post under the same
    id does.
  * `DELETE` answers 204 also for an item already delivered (`session.inbox.cancelled`
    only for one still there).

An execution: `session.execution.started`, then for each delivered item a step
(`session.step.started`, one `assistant` message, `session.step.ended` with `finish`,
`error` and `tokens`), then `session.execution.succeeded`, `.failed` or
`.interrupted`. With `auto` False an execution waits at its first step for `release`.
A control call on the server itself drives the rest: `interrupt`, `fail_next`,
`type_prompt` (the person's prompt, `steer` by default as 2.x's own), `child`.

Every id here is synthetic.
"""

from __future__ import annotations

import base64
import json
import queue
import random
import string
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

VERSION = "2.7.0"
#: The event route of the fake's stream.
EVENTS = "/api/event"
#: The routes `/openapi.json` names, `(method, path)`, the parameters named as 2.7.0 does.
ROUTES = (
    ("delete", "/api/session/{sessionID}/form/{formID}"),
    ("delete", "/api/session/{sessionID}/inbox/{itemID}"),
    ("get", "/api/info"),
    ("get", "/api/plugin"),
    ("get", "/api/session"),
    ("get", "/api/session/active"),
    ("get", "/api/session/{sessionID}"),
    ("get", "/api/session/{sessionID}/inbox"),
    ("get", "/api/session/{sessionID}/message"),
    ("get", "/api/shell"),
    ("post", "/api/session"),
    ("post", "/api/session/{sessionID}/compact"),
    ("post", "/api/session/{sessionID}/fork"),
    ("post", "/api/session/{sessionID}/permission/{requestID}/reply"),
    ("post", "/api/session/{sessionID}/prompt"),
    ("post", "/api/session/{sessionID}/synthetic"),
)
#: The events `/openapi.json` names.
EVENT_NAMES = (
    "server.connected",
    "session.agent.selected",
    "session.compaction.ended",
    "session.compaction.failed",
    "session.created",
    "session.execution.failed",
    "session.execution.interrupted",
    "session.execution.started",
    "session.execution.succeeded",
    "session.forked",
    "session.inbox.cancelled",
    "session.inbox.delivered",
    "session.inbox.enqueued",
    "session.model.selected",
    "session.step.ended",
    "session.step.started",
)
#: A prompt's `delivery` values.
DELIVERIES = ("queue", "steer")
#: What a reply's step reads as context: input 100, cache read 20, cache write 3.
TOKENS = {"input": 100, "output": 7, "cache": {"read": 20, "write": 3}}


def mint(prefix: str) -> str:
    ms = int(time.time() * 1000)
    tail = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(12))
    return f"{prefix}_{(ms * 0x1000 + random.randint(1, 4000)) & 0xFFFFFFFFFFFF:012x}{tail}"


def openapi(missing=()) -> dict:
    """2.x's `/openapi.json`, cut to what the host reads, less each entry of `missing`:
    a route as `"METHOD /path"`, an event name, `prompt.id`, `prompt.text`,
    `prompt.delivery` or `delivery.queue`."""
    missing = set(missing)
    paths: dict = {}
    for method, path in ROUTES:
        if f"{method.upper()} {path}" in missing:
            continue
        op: dict = {"responses": {"200": {"description": "ok"}}}
        if (method, path) == ("post", "/api/session/{sessionID}/prompt"):
            op["requestBody"] = {"content": {"application/json": {"schema": {
                "$ref": "#/components/schemas/PromptInput"}}}}
        paths.setdefault(path, {})[method] = op
    props: dict = {}
    if "prompt.id" not in missing:
        props["id"] = {"type": "string"}
    if "prompt.text" not in missing:
        props["text"] = {"type": "string"}
    if "prompt.delivery" not in missing:
        props["delivery"] = {"$ref": "#/components/schemas/Delivery"}
    events = [{"type": "object", "properties": {"type": {"const": name}}}
              for name in EVENT_NAMES if name not in missing]
    deliveries = [d for d in DELIVERIES if f"delivery.{d}" not in missing]
    return {"openapi": "3.1.0", "info": {"title": "opencode", "version": VERSION},
            "paths": paths,
            "components": {"schemas": {
                "PromptInput": {"type": "object", "properties": props},
                "Delivery": {"type": "string", "enum": deliveries},
                "Event": {"anyOf": events}}}}


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        import socketserver

        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class FakeOpenCode2:
    """One fake 2.x server. Thread-safe; every state change is one event or more."""

    def __init__(self, *, password="pw", heartbeat=15.0, auto=True, missing=(),
                 step_s=0.05, store=None):
        self.password = password
        self.heartbeat = heartbeat
        self.auto = auto
        self.missing = tuple(missing)
        self.step_s = step_s
        self.store = store if store is not None else {}
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.clients: list = []
        self.requests: list = []           # (method, path, body) of every request
        self.events: list = []             # every event sent, in order
        self.plugins = [{"id": "moxi-turns-guards", "active": True}]
        self.shells: list = []             # {"id", "sessionID", "status"}
        self.openapi_answer = None         # (status, raw) in place of the description
        self._fail_next: set = set()
        self._interrupt: set = set()
        self._release = threading.Event()
        self._stop = threading.Event()
        self.httpd = None
        self.url = None
        for session in self.store.values():
            session["running"] = False

    # ------------------------------------------------------------- lifecycle
    def start(self) -> "FakeOpenCode2":
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):  # noqa: N802 -- http.server's name
                fake.handle(self, "GET")

            def do_POST(self):  # noqa: N802 -- http.server's name
                fake.handle(self, "POST")

            def do_DELETE(self):  # noqa: N802 -- http.server's name
                fake.handle(self, "DELETE")

        self.httpd = _Server(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        threading.Thread(target=self._beat, daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._release.set()
        with self.lock:
            clients, self.clients = self.clients, []
        for q in clients:
            q.put(None)
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()

    def _beat(self) -> None:
        while not self._stop.wait(self.heartbeat):
            self.emit("server.heartbeat", {})

    # ------------------------------------------------------------- events
    def emit(self, kind: str, props: dict) -> None:
        event = {"type": kind, "properties": props}
        with self.lock:
            if kind != "server.heartbeat":
                self.events.append(event)
            for q in self.clients:
                q.put(event)
            self.changed.notify_all()

    def kinds(self, sid: str | None = None) -> list:
        with self.lock:
            return [e["type"] for e in self.events
                    if sid is None or e["properties"].get("sessionID") == sid]

    # ------------------------------------------------------------- sessions
    def make_session(self, *, parent=None, forked_from=None) -> dict:
        sid = mint("ses")
        session = {"id": sid, "parentID": parent or forked_from, "inbox": [],
                   "messages": [], "delivered": set(), "running": False,
                   "title": "child" if parent else "session"}
        with self.lock:
            self.store[sid] = session
        info = {"id": sid, "parentID": session["parentID"]}
        if forked_from is not None:
            notice = {"id": mint("inb"), "kind": "synthetic", "delivery": "steer",
                      "text": "(the fork's notice)"}
            session["inbox"].append(notice)
            self.emit("session.forked", {"info": info})
        else:
            self.emit("session.created", {"info": info})
        return session

    def session(self, sid: str) -> dict | None:
        with self.lock:
            return self.store.get(sid)

    def inbox(self, sid: str) -> list:
        with self.lock:
            return [dict(i) for i in self.store[sid]["inbox"]]

    def messages(self, sid: str) -> list:
        with self.lock:
            return [dict(m) for m in self.store[sid]["messages"]]

    def child(self, sid: str) -> str:
        return self.make_session(parent=sid)["id"]

    # ------------------------------------------------------------- the inbox
    def post(self, sid: str, item: dict) -> None:
        """An item posted: enqueued, and started when the session is idle and the item
        is new."""
        with self.lock:
            session = self.store[sid]
            if item["id"] in session["delivered"]:
                return                      # a known id runs nothing
            waiting = next((i for i in session["inbox"] if i["id"] == item["id"]), None)
            if waiting is not None:
                return                      # left by an ended execution: not started
            session["inbox"].append(item)
            running = session["running"]
            if not running:
                session["running"] = True
        self.emit("session.inbox.enqueued", {"sessionID": sid, "item": {
            "id": item["id"], "kind": item["kind"], "delivery": item["delivery"]}})
        if not running:
            threading.Thread(target=self._execute, args=(sid,), daemon=True).start()

    def delete(self, sid: str, item_id: str) -> None:
        with self.lock:
            session = self.store[sid]
            found = [i for i in session["inbox"] if i["id"] == item_id]
            session["inbox"] = [i for i in session["inbox"] if i["id"] != item_id]
        if found:
            self.emit("session.inbox.cancelled", {"sessionID": sid, "id": item_id})

    def type_prompt(self, sid: str, text: str = "typed", *, delivery="steer") -> str:
        """The person's prompt in the window."""
        item = {"id": mint("msg"), "kind": "user", "delivery": delivery, "text": text}
        self.post(sid, item)
        return item["id"]

    def interrupt(self, sid: str) -> None:
        with self.lock:
            self._interrupt.add(sid)
        self._release.set()

    def fail_next(self, sid: str) -> None:
        with self.lock:
            self._fail_next.add(sid)

    def release(self) -> None:
        self._release.set()

    def _take(self, sid: str) -> dict | None:
        """The next item to deliver: `steer` items before `queue` ones, in order."""
        with self.lock:
            session = self.store[sid]
            for want in ("steer", "queue"):
                for item in session["inbox"]:
                    if item["delivery"] == want:
                        session["inbox"].remove(item)
                        session["delivered"].add(item["id"])
                        return item
        return None

    def _execute(self, sid: str) -> None:
        execution = mint("exe")
        self.emit("session.execution.started", {"sessionID": sid,
                                                 "executionID": execution})
        outcome, reason, error, finish = "succeeded", None, None, None
        with self.lock:
            failing = sid in self._fail_next
            self._fail_next.discard(sid)
        if failing:
            outcome, error = "failed", "Agent not found"
        while not failing:
            with self.lock:
                if sid in self._interrupt:
                    self._interrupt.discard(sid)
                    outcome, reason = "interrupted", "user"
                    break
            item = self._take(sid)
            if item is None:
                break
            self.emit("session.inbox.delivered", {"sessionID": sid, "id": item["id"],
                                                   "kind": item["kind"]})
            with self.lock:
                self.store[sid]["messages"].append(
                    {"id": item["id"], "role": item["kind"], "text": item["text"]})
            step = mint("stp")
            self.emit("session.step.started", {"sessionID": sid, "executionID": execution,
                                                "stepID": step})
            if not self.auto:
                self._release.wait()
                self._release.clear()
            else:
                time.sleep(self.step_s)
            with self.lock:
                if sid in self._interrupt:
                    self._interrupt.discard(sid)
                    outcome, reason = "interrupted", "user"
                    finish = "aborted"
            finish = finish or "stop"
            reply = mint("msg")
            with self.lock:
                self.store[sid]["messages"].append(
                    {"id": reply, "role": "assistant", "parentID": item["id"],
                     "finish": finish})
            self.emit("session.step.ended", {"sessionID": sid, "stepID": step,
                                              "finish": finish, "error": None,
                                              "tokens": TOKENS})
            if outcome == "interrupted":
                break
        with self.lock:
            self.store[sid]["messages"].append(
                {"id": mint("msg"), "role": "idle", "outcome": outcome, "reason": reason,
                 "error": error, "finish": finish})
            self.store[sid]["running"] = False
        props = {"sessionID": sid, "executionID": execution}
        if reason is not None:
            props["reason"] = reason
        if error is not None:
            props["error"] = {"message": error}
        self.emit(f"session.execution.{outcome}", props)

    # ------------------------------------------------------------- HTTP
    def handle(self, h: BaseHTTPRequestHandler, method: str) -> None:
        length = int(h.headers.get("content-length") or 0)
        raw = h.rfile.read(length) if length else b""
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            body = None
        parts = urlsplit(h.path)
        path, query = parts.path, parse_qs(parts.query)
        with self.lock:
            self.requests.append((method, h.path, body))
        token = base64.b64encode(f"opencode:{self.password}".encode()).decode()
        if h.headers.get("authorization") != f"Basic {token}":
            return self.reply(h, 401, {"name": "Unauthorized"})
        if method == "GET" and path == EVENTS:
            return self.stream(h)
        if method == "GET" and path == "/openapi.json":
            if self.openapi_answer is not None:
                status, text = self.openapi_answer
                return self.reply_raw(h, status, text)
            return self.reply(h, 200, openapi(self.missing))
        segs = [s for s in path.split("/") if s]
        if f"{method} {self._route(segs)}" in self.missing:
            return self.reply_raw(h, 404, "not found")
        return self.route(h, method, segs, query, body)

    @staticmethod
    def _route(segs: list) -> str:
        names = {2: "{sessionID}", 4: "{itemID}"}
        if segs[:2] == ["api", "session"] and len(segs) >= 3 and segs[2] != "active":
            out = ["api", "session", names[2], *segs[3:]]
            if len(segs) >= 5 and segs[3] == "inbox":
                out[4] = names[4]
            if len(segs) >= 5 and segs[3] == "permission":
                out[4] = "{requestID}"
            if len(segs) >= 5 and segs[3] == "form":
                out[4] = "{formID}"
            return "/" + "/".join(out)
        return "/" + "/".join(segs)

    def route(self, h, method, segs, query, body):
        if segs == ["api", "info"]:
            return self.reply(h, 200, {"version": VERSION})
        if segs == ["api", "plugin"]:
            return self.reply(h, 200, self.plugins)
        if segs == ["api", "shell"]:
            return self.reply(h, 200, list(self.shells))
        if segs == ["api", "session", "active"]:
            with self.lock:
                return self.reply(h, 200, [s["id"] for s in self.store.values()
                                           if s["running"]])
        if segs == ["api", "session"] and method == "POST":
            session = self.make_session()
            return self.reply(h, 200, {"id": session["id"]})
        if segs == ["api", "session"] and method == "GET":
            parent = (query.get("parentID") or [None])[0]
            with self.lock:
                return self.reply(h, 200, [
                    {"id": s["id"], "parentID": s["parentID"], "title": s["title"]}
                    for s in self.store.values() if s["parentID"] == parent])
        if len(segs) < 3 or segs[:2] != ["api", "session"]:
            return self.reply_raw(h, 404, "not found")
        sid, rest = segs[2], segs[3:]
        session = self.session(sid)
        if session is None:
            return self.reply(h, 404, {"name": "NotFoundError"})
        if not rest and method == "GET":
            return self.reply(h, 200, {"id": sid, "parentID": session["parentID"]})
        if rest == ["fork"] and method == "POST":
            made = self.make_session(forked_from=sid)
            return self.reply(h, 200, {"id": made["id"]})
        if rest == ["message"] and method == "GET":
            return self.reply(h, 200, self.messages(sid))
        if rest == ["inbox"] and method == "GET":
            return self.reply(h, 200, self.inbox(sid))
        if len(rest) == 2 and rest[0] == "inbox" and method == "DELETE":
            self.delete(sid, rest[1])
            return self.reply_raw(h, 204, "")
        if rest == ["prompt"] and method == "POST":
            body = body or {}
            item = {"id": body.get("id") or mint("msg"), "kind": "user",
                    "delivery": body.get("delivery") or "steer",
                    "text": body.get("text") or ""}
            self.post(sid, item)
            return self.reply_raw(h, 204, "")
        if rest == ["synthetic"] and method == "POST":
            body = body or {}
            item = {"id": body.get("id") or mint("msg"), "kind": "synthetic",
                    "delivery": body.get("delivery") or "steer",
                    "text": body.get("text") or ""}
            with self.lock:
                session["inbox"].append(item)
            return self.reply_raw(h, 204, "")
        if len(rest) == 4 and rest[0] == "permission" and rest[3] == "reply":
            return self.reply_raw(h, 200, "true", "application/json")
        if len(rest) == 2 and rest[0] == "form" and method == "DELETE":
            return self.reply_raw(h, 204, "")
        return self.reply_raw(h, 404, "not found")

    def reply(self, h, status: int, body) -> None:
        self.reply_raw(h, status, json.dumps(body), "application/json")

    def reply_raw(self, h, status: int, text: str, ctype="text/plain") -> None:
        data = text.encode()
        h.send_response(status)
        h.send_header("content-type", ctype)
        h.send_header("content-length", str(len(data)))
        h.end_headers()
        if data:
            h.wfile.write(data)

    def stream(self, h) -> None:
        q: queue.Queue = queue.Queue()
        with self.lock:
            self.clients.append(q)
        h.send_response(200)
        h.send_header("content-type", "text/event-stream")
        h.end_headers()
        q.put({"type": "server.connected", "properties": {}})
        try:
            while not self._stop.is_set():
                event = q.get()
                if event is None:
                    break
                h.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                h.wfile.flush()
        except OSError:
            pass
        finally:
            with self.lock:
                if q in self.clients:
                    self.clients.remove(q)
            h.close_connection = True


__all__ = ["EVENTS", "EVENT_NAMES", "FakeOpenCode2", "ROUTES", "VERSION", "openapi"]
