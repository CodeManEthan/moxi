"""A fake OpenCode 2 server, in process, as turns' host meets OpenCode 2.7.0.

Its routes, bodies, answers and events hold the shapes of 2.7.0's own description; a
cut of it lies beside this file (`opencode_2_openapi.json`), which `/openapi.json`
serves, less whatever `missing` names, and `test_opencode_2_shapes.py` holds every
answer and event of this fake against it.

It speaks the parts of 2.x's server the host uses, under `/api`, with HTTP basic auth
(user `opencode`). Every answer with a body is `{"data": ...}`, as 2.7.0's are; a list
of sessions or messages carries a `cursor` beside it, a list of shells or plugins a
`location`. `POST /api/session` mints a session (`session.created`); `GET
/api/session/:id` reads one (404 for an unknown id); `POST /api/session/:id/fork` copies
one (`session.forked`, whose `parentID` names the source, and a fork's inbox that starts
with a `steer` notice; the fork's own record names its source under `fork`, not
`parentID`); `GET /api/session?parentID=ID` lists child sessions; `GET
/api/session/active` maps each session an execution runs in to `{"type": "running"}`;
`GET /api/session/:id/message` lists its messages (`user`, `synthetic`, `assistant`,
`shell` and one `idle` message at each execution's end, carrying its `outcome`), oldest
first or with `order=desc` newest first, `limit` at a time, the next page by `cursor`;
`GET /api/shell`, `GET /api/plugin`, `GET /api/agent` (`agents`), `GET /api/config`
(`configs`) and `GET /api/info` answer.
`ask` and `form` open a permission ask (`permission.asked`) and a form (`form.created`)
in a session; `GET /api/session/:id/permission` and `/form` list the open ones, a reply
(`POST .../permission/:requestID/reply`) and a delete (`DELETE .../form/:formID`, its
`message` in the query) settle one and answer 204, and `settled` keeps each answer. The event stream (`GET
/api/event`) carries `server.connected`, `server.heartbeat` every `heartbeat` seconds,
and the session events below, each `{id, created, type, durable, location, data}`.

**The inbox.** `POST /api/session/:id/prompt {id, text, delivery}` puts an item in the
session's inbox (`session.inbox.enqueued`, `inboxID` and the `item`) and answers 200
with it. What 2.7.0 did, each a rule here:

  * An item starts by itself only when it is posted into an idle session, or while an
    execution runs: then it is delivered (`session.inbox.delivered`) at the running
    step's end, inside the same execution.
  * An id already delivered runs nothing.
  * An undelivered item stays in the inbox after an interrupt and after a failed
    execution, and runs with the next prompt anybody posts.
  * A post under the id of an item still in the inbox, left by an ended execution, does
    not start it. `DELETE /api/session/:id/inbox/:inboxID` and then a post under the same
    id does.
  * `DELETE` answers 204 also for an item already delivered (`session.inbox.cancelled`
    only for one still there).

An execution: `session.execution.started`, then for each delivered item a step
(`session.step.started`, one `assistant` message, `session.step.ended` with `finish`,
`cost` and `tokens`), then `session.execution.succeeded`, `.failed` (with `error`) or
`.interrupted` (with `reason`). With `auto` False an execution waits at its first step
for `release`. A control call on the server itself drives the rest: `interrupt`,
`fail_next`, `type_prompt` (the person's prompt, `steer` by default as 2.x's own),
`child`, `shell`. `POST /api/session/:id/compact` puts a `compaction` item in the inbox,
which runs as no step of its own and ends with `session.compaction.ended`, or
`.failed` after `fail_compact`; it writes no message. A stopped server, a killed one too, writes nothing more to the
sessions it shares with the next.

Where 2.7.0's description says more than a run showed, the fake follows it: a page
after the first is asked for by its `cursor` alone, which holds the order, and one that
also names `order` answers 400 (`InvalidCursorError`); a post under an id that another
session or another kind of item holds answers 409 (`ConflictError`); `GET /api/shell`
lists the running shells of `location[directory]`, the server's own folder when none is
named. `fault` makes a route's next requests fail one by one: answered 500, 409 or 429
with nothing done, done and answered 500, done and never answered, or held until
`let_go`.

Every id here is synthetic.
"""

from __future__ import annotations

import base64
import copy
import json
import os
import queue
import random
import string
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

VERSION = "2.7.0"
#: The event route of the fake's stream.
EVENTS = "/api/event"
#: The cut of 2.7.0's own description the fake serves and is held against.
DESCRIPTION = Path(__file__).with_name("opencode_2_openapi.json")
#: What a reply's step reads as context: input 100, cache read 20, cache write 3.
TOKENS = {"input": 100, "output": 7, "reasoning": 0, "cache": {"read": 20, "write": 3}}
#: The model and agent each step names.
MODEL = {"id": "big-pickle", "providerID": "opencode"}
AGENT = "build"
#: The folder each session and list names; no machine's.
WORK_DIR = "/work/project"
PROJECT = "prj_fake"
#: Events that are not a session's durable record: no `durable` on them.
PASSING = frozenset({"form.created", "permission.asked", "server.connected",
                     "server.heartbeat"})


def mint(prefix: str) -> str:
    ms = int(time.time() * 1000)
    tail = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(12))
    return f"{prefix}_{(ms * 0x1000 + random.randint(1, 4000)) & 0xFFFFFFFFFFFF:012x}{tail}"


def now_ms() -> int:
    return int(time.time() * 1000)


def agent(name: str, mode: str, *, model=None, hidden: bool = False) -> dict:
    """One agent as `GET /api/agent` lists it (`Agent.Info`)."""
    made = {"id": name, "name": name, "mode": mode, "hidden": hidden, "permissions": [],
            "request": {"settings": {}, "headers": {}, "body": {}}}
    if model is not None:
        made["model"] = dict(model)
    return made


def config_document(info: dict, path: str = f"{WORK_DIR}/opencode.json") -> dict:
    """One config document as `GET /api/config` lists it."""
    return {"type": "document", "path": path, "info": dict(info)}


def description() -> dict:
    """2.7.0's description as the fake keeps it, a fresh copy."""
    return json.loads(DESCRIPTION.read_text(encoding="utf-8"))


#: The routes the description names, `(method, path)`.
ROUTES = tuple(sorted((method, path) for path, ops in description()["paths"].items()
                      for method in ops))
#: The events the description names.
EVENT_NAMES = tuple(sorted(
    name for name, schema in description()["components"]["schemas"].items()
    if isinstance(schema.get("properties", {}).get("type"), dict)
    and "data" in schema["properties"]
    and name in schema["properties"]["type"].get("enum", ())))


def openapi(missing=()) -> dict:
    """2.x's `/openapi.json`, cut to what the host reads, less each entry of `missing`:
    a route as `"METHOD /path"`, an event name, `prompt.id`, `prompt.text`,
    `prompt.delivery` or `delivery.queue`."""
    missing = set(missing)
    doc = description()
    for path in list(doc["paths"]):
        for method in list(doc["paths"][path]):
            if f"{method.upper()} {path}" in missing:
                del doc["paths"][path][method]
        if not doc["paths"][path]:
            del doc["paths"][path]
    schemas = doc["components"]["schemas"]
    for name in missing & set(schemas):
        del schemas[name]
    prompt = doc["paths"].get("/api/session/{sessionID}/prompt", {}).get("post")
    if prompt is not None:
        props = prompt["requestBody"]["content"]["application/json"]["schema"]["properties"]
        for field in ("id", "text", "delivery"):
            if f"prompt.{field}" in missing:
                props.pop(field, None)
    if "delivery.queue" in missing:
        enum = schemas["Session.Inbox.Delivery"]["enum"]
        enum[:] = [value for value in enum if value != "queue"]
    return doc


def faults(value, schema, doc: dict, where: str = "") -> list[str]:
    """Where `value` departs from a JSON schema of the description `doc`: each fault as
    `where: what`. It reads what 2.7.0's description uses: `$ref`, `type`, `enum`,
    `const`, `pattern`, `properties`, `required`, `additionalProperties`,
    `patternProperties`, `items`, `anyOf`, `oneOf` and `allOf`."""
    import re

    while isinstance(schema, dict) and "$ref" in schema:
        schema = doc["components"]["schemas"].get(schema["$ref"].split("/")[-1], {})
    if not isinstance(schema, dict) or not schema:
        return []
    for key in ("anyOf", "oneOf"):
        if key in schema:
            tried = [faults(value, option, doc, where) for option in schema[key]]
            if any(not found for found in tried):
                return []
            return min(tried, key=len) if tried else []
    out: list[str] = []
    for option in schema.get("allOf", ()):
        out += faults(value, option, doc, where)
    kinds = {"string": str, "number": (int, float), "integer": int, "boolean": bool,
             "object": dict, "array": list, "null": type(None)}
    want = schema.get("type")
    if isinstance(want, str) and want in kinds:
        ok = isinstance(value, kinds[want])
        if want in ("number", "integer") and isinstance(value, bool):
            ok = False
        if not ok:
            return [*out, f"{where or '.'}: {value!r} is not {want}"]
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{where or '.'}: {value!r} not one of {schema['enum']}")
    if "const" in schema and value != schema["const"]:
        out.append(f"{where or '.'}: {value!r} is not {schema['const']!r}")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"],
                                                                         value):
        out.append(f"{where or '.'}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        patterns = schema.get("patternProperties") or {}
        for name in schema.get("required") or ():
            if name not in value:
                out.append(f"{where}.{name}: missing")
        for name, item in value.items():
            if name in props:
                out += faults(item, props[name], doc, f"{where}.{name}")
                continue
            matched = [sub for pattern, sub in patterns.items() if re.search(pattern, name)]
            for sub in matched:
                out += faults(item, sub, doc, f"{where}.{name}")
            extra = schema.get("additionalProperties")
            if not matched and extra is False:
                out.append(f"{where}.{name}: not in the description")
            elif not matched and isinstance(extra, dict):
                out += faults(item, extra, doc, f"{where}.{name}")
    if isinstance(value, list) and "items" in schema:
        for n, item in enumerate(value):
            out += faults(item, schema["items"], doc, f"{where}[{n}]")
    return out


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
        self.answers: list = []            # (method, route, status, body) of each answer
        self.plugins = [{"id": "moxi.turns.guards",
                         "source": {"type": "local",
                                    "path": f"{WORK_DIR}/.opencode/plugins/"
                                            "moxi-turns-guards.js"},
                         "features": {"server": True},
                         "state": {"status": "active"}}]
        #: The server's agents (`GET /api/agent`), each `Agent.Info`; `agent` makes one.
        self.agents = [agent("build", "primary", model=MODEL), agent("plan", "primary"),
                       agent("general", "subagent")]
        #: The config documents (`GET /api/config`), each `{type, path, info}`.
        self.configs: list = []
        self.shells: dict = {}             # id -> Shell.Info
        self.settled: list = []            # (reason, ask id, answer) of each ask answered
        self.openapi_answer = None         # (status, raw) in place of the description;
        #                                    a None status answers nothing
        self.hide_active = False           # the active list names no session
        self.mute = False                  # events are kept, not sent
        self.broken: set = set()           # "METHOD /route" that answer 500
        #: "METHOD /route" -> the faults its next requests meet, one each, in order:
        #: "500" answers 500 and does nothing, "409" and "429" answer so in 2.7.0's
        #: shape and do nothing, "take-500" does what was asked and answers 500, "lose"
        #: does it and closes the connection with no answer, "hold" waits for `let_go`
        #: before it is handled, and "pass" is no fault.
        self.faults: dict = {}
        #: The page of `GET /api/session` when no `limit` is named; 2.7.0's is 50.
        self.sessions_limit = 50
        self.holding = threading.Event()   # a held request waits
        self._go = threading.Event()
        self._fail_next: dict = {}         # session -> how many executions fail
        self._finish_next: dict = {}       # session -> the next step's finish
        self._fail_compact: dict = {}      # session -> the next compaction's failure
        self._interrupt: dict = {}         # session -> the interrupt's reason
        self._release = threading.Event()
        self._stop = threading.Event()
        self._seq = 0
        self.httpd = None
        self.url = None
        for session in self.store.values():
            session["running"] = False

    def off_description(self) -> list[str]:
        """Every place where what this fake answered, sent on its stream, or was sent in
        a request body departs from 2.7.0's description."""
        doc = description()
        schemas = doc["components"]["schemas"]
        out: list[str] = []
        with self.lock:
            answers, events = list(self.answers), list(self.events)
            requests = list(self.requests)
        for method, route, status, body in answers:
            op = doc["paths"].get(route, {}).get(method)
            if op is None:
                out.append(f"{method.upper()} {route}: not in the description")
                continue
            answer = op["responses"].get(str(status))
            if answer is None:
                out.append(f"{method.upper()} {route}: answers no {status}")
                continue
            schema = (answer.get("content") or {}).get("application/json", {}).get("schema")
            out += faults(body, schema, doc, f"{method.upper()} {route}")
        for event in events:
            name = event["type"]
            schema = schemas.get(name) or schemas.get(f"V2Event.{name}")
            if schema is None:
                out.append(f"event {name}: not in the description")
                continue
            out += faults(event, schema, doc, f"event {name}")
        for method, path, body in requests:
            route = self.route_of([s for s in urlsplit(path).path.split("/") if s])
            op = doc["paths"].get(route, {}).get(method.lower())
            if op is None or body is None:
                continue
            schema = ((op.get("requestBody") or {}).get("content") or {}).get(
                "application/json", {}).get("schema")
            out += faults(body, schema, doc, f"{method} {route} body")
        return out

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
    def event(self, kind: str, data: dict) -> dict:
        """One event in 2.7.0's frame."""
        if kind in ("server.connected", "server.heartbeat"):
            return {"id": mint("evt"), "type": kind, "data": data}
        event = {"id": mint("evt"), "created": now_ms(), "type": kind,
                 "location": {"directory": WORK_DIR}, "data": data}
        if kind not in PASSING:
            with self.lock:
                self._seq += 1
                seq = self._seq
            event["durable"] = {"aggregateID": data.get("sessionID", ""), "seq": seq,
                                "version": 2 if kind == "session.forked" else 1}
        return event

    def emit(self, kind: str, data: dict) -> None:
        event = self.event(kind, data)
        with self.lock:
            if kind != "server.heartbeat":
                self.events.append(event)
            if not self.mute:
                for q in self.clients:
                    q.put(event)
            self.changed.notify_all()

    def drop_clients(self) -> None:
        """Cut every open event stream."""
        with self.lock:
            clients, self.clients = self.clients, []
        for q in clients:
            q.put(None)

    def kinds(self, sid: str | None = None) -> list:
        with self.lock:
            return [e["type"] for e in self.events
                    if sid is None or e["data"].get("sessionID") == sid]

    # ------------------------------------------------------------- sessions
    def info(self, session: dict) -> dict:
        """A session's record, `Session.Info`."""
        out = {"id": session["id"], "projectID": PROJECT, "cost": 0,
               "tokens": {"input": 0, "output": 0, "reasoning": 0,
                          "cache": {"read": 0, "write": 0}},
               "time": {"created": session["created"], "updated": session["created"]},
               "title": session["title"], "location": {"directory": WORK_DIR}}
        if session.get("parentID"):
            out["parentID"] = session["parentID"]
        if session.get("fork"):
            out["fork"] = copy.deepcopy(session["fork"])
        return out

    def make_session(self, *, parent=None, forked_from=None) -> dict:
        sid = mint("ses")
        session = {"id": sid, "parentID": parent, "fork": None, "inbox": [],
                   "messages": [], "delivered": set(), "running": False,
                   "created": now_ms(), "title": "child" if parent else "session"}
        if forked_from is not None:
            source = self.store[forked_from]
            last = source["messages"][-1]["id"] if source["messages"] else mint("msg")
            boundary = {"type": "through", "messageID": last}
            session["fork"] = {"sessionID": forked_from, "boundary": boundary}
            session["messages"] = copy.deepcopy(source["messages"])
            session["inbox"].append(self._item(sid, mint("msg"), "synthetic", "steer",
                                               "(the fork's notice)"))
        with self.lock:
            self.store[sid] = session
        if forked_from is not None:
            self.emit("session.forked", {"sessionID": sid, "parentID": forked_from,
                                         "boundary": boundary})
        else:
            data = {"sessionID": sid, "projectID": PROJECT,
                    "location": {"directory": WORK_DIR}, "slug": sid[-8:].lower(),
                    "title": session["title"], "version": VERSION}
            if parent:
                data["parentID"] = parent
            self.emit("session.created", data)
        return session

    def session(self, sid: str) -> dict | None:
        with self.lock:
            return self.store.get(sid)

    def inbox(self, sid: str) -> list:
        with self.lock:
            return copy.deepcopy(self.store[sid]["inbox"])

    def messages(self, sid: str) -> list:
        with self.lock:
            return copy.deepcopy(self.store[sid]["messages"])

    def child(self, sid: str) -> str:
        return self.make_session(parent=sid)["id"]

    def shell(self, sid: str, command: str = "sleep 600", *, status="running",
              work_dir: str = WORK_DIR) -> str:
        """A background shell the session's model started in `work_dir`: a `shell`
        message in the session, and the shell in `GET /api/shell` of that folder."""
        shell_id = mint("sh")
        started = now_ms()
        with self.lock:
            self.shells[shell_id] = {
                "id": shell_id, "status": status, "command": command, "cwd": work_dir,
                "shell": "/bin/sh", "file": f"/tmp/{shell_id}.log", "metadata": {},
                "time": {"started": started}}
            self.store[sid]["messages"].append(
                {"id": mint("msg"), "time": {"created": started}, "type": "shell",
                 "shellID": shell_id, "command": command, "status": status})
        return shell_id

    # ------------------------------------------------------------- asks
    def ask(self, sid: str, action: str = "bash", resources=("rm -rf build",)) -> str:
        """A permission ask of the session's model (`Permission.Request`)."""
        request = {"id": mint("per"), "sessionID": sid, "action": action,
                   "resources": list(resources)}
        with self.lock:
            self.store[sid].setdefault("permissions", []).append(request)
        self.emit("permission.asked", copy.deepcopy(request))
        return request["id"]

    def form(self, sid: str, title: str = "Which one?") -> str:
        """A form the session's model opened, 2.x's question (`Form.Info`)."""
        form = {"id": mint("frm"), "sessionID": sid, "title": title, "fields": []}
        with self.lock:
            self.store[sid].setdefault("forms", []).append(form)
        self.emit("form.created", {"form": copy.deepcopy(form)})
        return form["id"]

    def _settle(self, sid: str, kind: str, ask_id: str, answer) -> bool:
        """Settle an open ask: False when none of that id is open."""
        with self.lock:
            open_ = self.store[sid].setdefault(kind, [])
            found = [a for a in open_ if a["id"] == ask_id]
            if not found:
                return False
            open_.remove(found[0])
            self.settled.append((kind, ask_id, answer))
        return True

    # ------------------------------------------------------------- the inbox
    @staticmethod
    def _item(sid: str, item_id: str, kind: str, delivery: str, text: str) -> dict:
        """An inbox item, `Session.Inbox.User` or `.Synthetic`."""
        return {"id": item_id, "sessionID": sid, "time": {"created": now_ms()},
                "type": kind, "payload": {"text": text}, "delivery": delivery}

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
        self.emit("session.inbox.enqueued", {
            "sessionID": sid, "inboxID": item["id"],
            "item": {"type": item["type"], "payload": dict(item["payload"]),
                     "delivery": item["delivery"]}})
        if not running:
            threading.Thread(target=self._execute, args=(sid,), daemon=True).start()

    def delete(self, sid: str, item_id: str) -> None:
        with self.lock:
            session = self.store[sid]
            found = [i for i in session["inbox"] if i["id"] == item_id]
            session["inbox"] = [i for i in session["inbox"] if i["id"] != item_id]
        if found:
            self.emit("session.inbox.cancelled", {"sessionID": sid, "inboxID": item_id})

    def type_prompt(self, sid: str, text: str = "typed", *, delivery="steer") -> str:
        """The person's prompt in the window."""
        item = self._item(sid, mint("msg"), "user", delivery, text)
        self.post(sid, item)
        return item["id"]

    def interrupt(self, sid: str, reason: str = "user") -> None:
        """Esc in the window (`user`), or another interrupt's reason."""
        with self.lock:
            self._interrupt[sid] = reason
        self._release.set()

    def fail_next(self, sid: str, times: int = 1) -> None:
        """The next `times` executions fail before they deliver anything."""
        with self.lock:
            self._fail_next[sid] = times

    def finish_next(self, sid: str, finish: str) -> None:
        """The next step ends with `finish`."""
        with self.lock:
            self._finish_next[sid] = finish

    def release(self) -> None:
        self._release.set()

    def fault(self, route: str, *kinds: str) -> None:
        """The next requests of `route` ("METHOD /route") meet `kinds`, one each."""
        with self.lock:
            self.faults.setdefault(route, []).extend(kinds)

    def let_go(self) -> None:
        """The held request is handled."""
        self.holding.clear()
        self._go.set()

    def _take(self, sid: str) -> dict | None:
        """The next item to deliver: `steer` items before `queue` ones, in order."""
        with self.lock:
            if self._stop.is_set():
                return None
            session = self.store[sid]
            for want in ("steer", "queue"):
                for item in session["inbox"]:
                    if item["delivery"] == want:
                        session["inbox"].remove(item)
                        session["delivered"].add(item["id"])
                        return item
        return None

    def _execute(self, sid: str) -> None:
        self.emit("session.execution.started", {"sessionID": sid})
        outcome, reason, error = "succeeded", None, None
        with self.lock:
            failing = self._fail_next.get(sid, 0) > 0
            if failing:
                self._fail_next[sid] -= 1
        if failing:
            outcome = "failed"
            error = {"type": "AgentNotFound", "message": "Agent not found"}
        while not failing:
            with self.lock:
                if sid in self._interrupt:
                    outcome, reason = "interrupted", self._interrupt.pop(sid)
                    break
            item = self._take(sid)
            if item is None:
                break
            self.emit("session.inbox.delivered", {"sessionID": sid, "inboxID": item["id"]})
            if item["type"] == "compaction":
                self._compaction(sid)
                continue
            with self.lock:
                self.store[sid]["messages"].append(
                    {"id": item["id"], "time": {"created": now_ms()},
                     "type": item["type"], "text": item["payload"]["text"]})
            reply = mint("msg")
            self.emit("session.step.started", {
                "sessionID": sid, "assistantMessageID": reply, "agent": AGENT,
                "model": dict(MODEL), "started": now_ms()})
            if not self.auto:
                self._release.wait()
                self._release.clear()
            else:
                time.sleep(self.step_s)
            if self._stop.is_set():
                return                      # a killed server takes no turn up again
            with self.lock:
                finish = self._finish_next.pop(sid, "stop")
                if sid in self._interrupt:
                    outcome, reason = "interrupted", self._interrupt.pop(sid)
                    finish = "unknown"
            with self.lock:
                self.store[sid]["messages"].append(
                    {"id": reply, "time": {"created": now_ms(), "completed": now_ms()},
                     "type": "assistant", "agent": AGENT, "model": dict(MODEL),
                     "content": [], "finish": finish, "cost": 0,
                     "tokens": copy.deepcopy(TOKENS)})
            self.emit("session.step.ended", {
                "sessionID": sid, "assistantMessageID": reply, "finish": finish,
                "cost": 0, "tokens": copy.deepcopy(TOKENS)})
            if outcome == "interrupted":
                break
        idle = {"id": mint("msg"), "time": {"created": now_ms()}, "type": "idle",
                "outcome": outcome}
        if error is not None:
            idle["error"] = dict(error)
        with self.lock:
            self.store[sid]["messages"].append(idle)
            self.store[sid]["running"] = False
        data = {"sessionID": sid}
        if reason is not None:
            data["reason"] = reason
        if error is not None:
            data["error"] = dict(error)
        self.emit(f"session.execution.{outcome}", data)

    def _compaction(self, sid: str) -> None:
        """A compaction item delivered: it runs as no step of its own, waits for
        `release` with `auto` False, and ends (`session.compaction.ended`) or fails
        (`.failed`, after `fail_compact`)."""
        if not self.auto:
            self._release.wait()
            self._release.clear()
        else:
            time.sleep(self.step_s)
        if self._stop.is_set():
            return
        with self.lock:
            failing = self._fail_compact.pop(sid, None)
        if failing is not None:
            self.emit("session.compaction.failed", {
                "sessionID": sid, "reason": "manual",
                "error": {"type": "CompactionError", "message": failing}})
        else:
            self.emit("session.compaction.ended", {"sessionID": sid, "reason": "manual",
                                                   "text": "(the summary)"})

    def fail_compact(self, sid: str, message: str = "the context could not be summarized"
                     ) -> None:
        """The next compaction of `sid` fails with `message`."""
        with self.lock:
            self._fail_compact[sid] = message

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
            return self.reply_raw(h, 401, json.dumps({"name": "Unauthorized"}),
                                  "application/json")
        if method == "GET" and path == EVENTS:
            return self.stream(h)
        if method == "GET" and path == "/openapi.json":
            if self.openapi_answer is not None:
                status, text = self.openapi_answer
                if status is None:
                    h.close_connection = True       # no answer
                    return None
                return self.reply_raw(h, status, text)
            return self.reply_raw(h, 200, json.dumps(openapi(self.missing)),
                                  "application/json")
        segs = [s for s in path.split("/") if s]
        route = self.route_of(segs)
        if f"{method} {route}" in self.missing:
            return self.reply_raw(h, 404, "not found")
        if f"{method} {route}" in self.broken:
            return self.reply_raw(h, 500, "broken")
        with self.lock:
            kinds = self.faults.get(f"{method} {route}")
            fault = kinds.pop(0) if kinds else None
        if fault == "500":
            return self.reply_raw(h, 500, "broken")
        h.moxi_route = (method.lower(), route)
        if fault == "409":
            return self.reply(h, 409, {"_tag": "ConflictError",
                                       "message": "the id is used by another item"})
        if fault == "429":
            return self.reply_raw(h, 429, "too many requests")
        if fault == "hold":
            self._go.clear()
            self.holding.set()
            self._go.wait()
        h.moxi_fault = fault
        h.moxi_route = (method.lower(), route)
        return self.answer(h, method, segs, query, body)

    @staticmethod
    def route_of(segs: list) -> str:
        """The description's path for a request's segments."""
        if segs[:2] == ["api", "session"] and len(segs) >= 3 and segs[2] != "active":
            out = ["api", "session", "{sessionID}", *segs[3:]]
            names = {"inbox": "{inboxID}", "permission": "{requestID}", "form": "{formID}"}
            if len(segs) >= 5 and segs[3] in names:
                out[4] = names[segs[3]]
            return "/" + "/".join(out)
        if segs[:2] == ["api", "shell"] and len(segs) >= 3:
            return "/" + "/".join(["api", "shell", "{id}", *segs[3:]])
        return "/" + "/".join(segs)

    @staticmethod
    def _cursor(order: str, start: int) -> str:
        """An opaque cursor, as 2.7.0's are: it holds the order, and asks for quoting."""
        return base64.b64encode(json.dumps({"o": order, "s": start, "p": "~?"}).encode()
                                ).decode()

    def _page(self, items: list, query: dict) -> tuple[list, dict] | None:
        """`items` paged as 2.7.0 pages: `order` and `limit` for the first page, then
        the `cursor` alone, which holds the order; None for a cursor with `order`, which
        2.7.0 refuses with a 400. Like 2.7.0, a page that isn't empty gives a `next`."""
        cursor = (query.get("cursor") or [None])[0]
        if cursor and "order" in query:
            return None
        if cursor:
            try:
                held = json.loads(base64.b64decode(cursor, validate=True))
                order, start = held["o"], int(held["s"])
            except (ValueError, KeyError, TypeError):
                return None
        else:
            order, start = (query.get("order") or ["asc"])[0], 0
        if order == "desc":
            items = list(reversed(items))
        limit = int((query.get("limit") or ["0"])[0] or 0) or len(items)
        page = items[start:start + limit]
        return page, {"previous": self._cursor(order, start) if start else None,
                      "next": self._cursor(order, start + limit) if page else None}

    def _paged(self, h, items: list, query: dict) -> None:
        paged = self._page(items, query)
        if paged is None:
            return self.reply(h, 400, {"_tag": "InvalidCursorError",
                                       "message": "Do not combine cursor with order"})
        page, cursor = paged
        return self.reply(h, 200, {"data": page, "cursor": cursor})

    def used_elsewhere(self, sid: str, item_id: str, kind: str) -> bool:
        """Whether `item_id` names an item or message of another session, or another
        kind of item: 2.7.0 answers a post under it 409."""
        with self.lock:
            for other in self.store.values():
                known = [*other["inbox"], *other["messages"]]
                for item in known:
                    if item["id"] == item_id and (other["id"] != sid
                                                  or item["type"] != kind):
                        return True
        return False

    def answer(self, h, method, segs, query, body):
        if segs == ["api", "info"]:
            return self.reply(h, 200, {"version": VERSION, "pid": os.getpid(),
                                       "urls": [self.url], "paths": {"tmp": "/tmp"}})
        location = {"directory": WORK_DIR}
        if segs == ["api", "agent"]:
            return self.reply(h, 200, {"location": location,
                                       "data": copy.deepcopy(self.agents)})
        if segs == ["api", "config"]:
            return self.reply(h, 200, copy.deepcopy(self.configs))
        if segs == ["api", "plugin"]:
            return self.reply(h, 200, {"location": location,
                                       "data": copy.deepcopy(self.plugins)})
        if segs == ["api", "shell"]:
            # A location's running shells; the server's default with none named.
            work_dir = (query.get("location[directory]") or [WORK_DIR])[0]
            with self.lock:
                shells = [copy.deepcopy(s) for s in self.shells.values()
                          if s["cwd"] == work_dir and s["status"] == "running"]
            return self.reply(h, 200, {"location": {"directory": work_dir},
                                       "data": shells})
        if segs == ["api", "session", "active"]:
            with self.lock:
                return self.reply(h, 200, {"data": {
                    s["id"]: {"type": "running"} for s in self.store.values()
                    if s["running"] and not self.hide_active}})
        if segs == ["api", "session"] and method == "POST":
            session = self.make_session(parent=(body or {}).get("parentID"))
            return self.reply(h, 200, {"data": self.info(session)})
        if segs == ["api", "session"] and method == "GET":
            if "limit" not in query and self.sessions_limit:
                query = dict(query, limit=[str(self.sessions_limit)])
            parent = (query.get("parentID") or [None])[0]
            with self.lock:
                found = [self.info(s) for s in self.store.values()
                         if s["parentID"] == parent]
            return self._paged(h, found, query)
        if len(segs) < 3 or segs[:2] != ["api", "session"]:
            return self.reply_raw(h, 404, "not found")
        sid, rest = segs[2], segs[3:]
        session = self.session(sid)
        if session is None:
            return self.reply_raw(h, 404, json.dumps({"name": "NotFoundError"}),
                                  "application/json")
        if not rest and method == "GET":
            return self.reply(h, 200, {"data": self.info(session)})
        if rest == ["fork"] and method == "POST":
            made = self.make_session(forked_from=sid)
            return self.reply(h, 200, {"data": self.info(made)})
        if rest == ["message"] and method == "GET":
            return self._paged(h, self.messages(sid), query)
        if rest == ["inbox"] and method == "GET":
            return self.reply(h, 200, {"data": self.inbox(sid)})
        if len(rest) == 2 and rest[0] == "inbox" and method == "DELETE":
            self.delete(sid, rest[1])
            return self.reply_raw(h, 204, "")
        if rest == ["prompt"] and method == "POST":
            body = body or {}
            if body.get("id") and self.used_elsewhere(sid, body["id"], "user"):
                return self.reply(h, 409, {"_tag": "ConflictError", "message":
                                           "the id is used by another item",
                                           "resource": body["id"]})
            item = self._item(sid, body.get("id") or mint("msg"), "user",
                              body.get("delivery") or "steer", body.get("text") or "")
            self.post(sid, item)
            return self.reply(h, 200, {"data": item})
        if rest == ["compact"] and method == "POST":
            body = body or {}
            item = {"id": body.get("id") or mint("msg"), "sessionID": sid,
                    "time": {"created": now_ms()}, "type": "compaction", "payload": {},
                    "delivery": body.get("delivery") or "steer"}
            self.post(sid, item)
            return self.reply(h, 200, {"data": item})
        if rest == ["synthetic"] and method == "POST":
            body = body or {}
            item = self._item(sid, body.get("id") or mint("msg"), "synthetic",
                              body.get("delivery") or "steer", body.get("text") or "")
            with self.lock:
                session["inbox"].append(item)
            return self.reply(h, 200, {"data": item})
        if rest in (["permission"], ["form"]) and method == "GET":
            kind = "permissions" if rest == ["permission"] else "forms"
            with self.lock:
                found = copy.deepcopy(session.get(kind, []))
            return self.reply(h, 200, {"data": found})
        if len(rest) == 3 and rest[0] == "permission" and rest[2] == "reply":
            if not self._settle(sid, "permissions", rest[1], dict(body or {})):
                return self.reply_raw(h, 404, json.dumps({
                    "_tag": "PermissionNotFoundError", "requestID": rest[1],
                    "message": "no such permission request"}), "application/json")
            return self.reply_raw(h, 204, "")
        if len(rest) == 2 and rest[0] == "form" and method == "DELETE":
            message = (query.get("message") or [None])[0]
            if not self._settle(sid, "forms", rest[1], {"message": message}):
                return self.reply_raw(h, 404, json.dumps({
                    "_tag": "FormNotFoundError", "id": rest[1],
                    "message": "no such form"}), "application/json")
            return self.reply_raw(h, 204, "")
        return self.reply_raw(h, 404, "not found")

    def reply(self, h, status: int, body) -> None:
        if getattr(h, "moxi_fault", None) in ("take-500", "lose"):
            return self.reply_raw(h, status, json.dumps(body), "application/json")
        with self.lock:
            self.answers.append((*getattr(h, "moxi_route", ("", "")), status,
                                 copy.deepcopy(body)))
        self.reply_raw(h, status, json.dumps(body), "application/json")

    def reply_raw(self, h, status: int, text: str, ctype="text/plain") -> None:
        fault = getattr(h, "moxi_fault", None)
        if fault == "lose":
            h.close_connection = True       # done, and no answer
            return
        if fault == "take-500":
            status, text, ctype = 500, "broken", "text/plain"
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
        q.put(self.event("server.connected", {}))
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


__all__ = ["DESCRIPTION", "EVENTS", "EVENT_NAMES", "FakeOpenCode2", "ROUTES", "VERSION",
           "description", "faults", "openapi"]
