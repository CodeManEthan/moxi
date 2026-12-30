"""A stand-in for Grok's `grok` in leader mode, in its three roles, for the terminal host.

    grok --version                                       prints the version the test chose
    grok [words] --leader --leader-socket SOCK -s SID --rules TEXT [words]
                                                         the window
    grok agent leader --no-exit-on-disconnect --leader-socket SOCK
                                                         the leader, with its lock file
    grok agent --leader --leader-socket SOCK stdio       the ACP client

`install(bin_dir, state_dir)` puts it on PATH as `grok`. Every role reads the case the
test chose from `<state>/case.json` at each step and writes only inside the state folder:
each start's words (`argv.jsonl`), each process's environment as it saw it
(`env/<role>-<pid>.json`), every byte a client wrote (`client-<pid>.in`), each prompt
and load the leader took (`events.jsonl`), and each leader it started (`leaders.jsonl`).

The leader speaks Grok's wire as its client sees it: `_x.ai/sessions/list` nested in a
`result` of its own, `session/load` replaying the conversation first, and for each text
`_x.ai/sessions/changed` (`upserted` rows as the list gives them, and `removed`),
`_x.ai/queue/changed` (listed, then running), the
`user_message_chunk` with its `promptIndex`, the turn's end and only then the answer to
`session/prompt`. As Grok 1.0.116 does, it tells nothing when `/clear` opens a session:
the session is listed, and its first notice comes when its first turn starts. A test
drives the person's side through `Control`: a turn typed in the window, `/clear`,
`/resume`, an approval opened and answered, a request Grok sends, a list or a load held
back.

On Linux the client ends with SIGTERM when the thread that started it ends, as Grok's
does. When its leader goes, the client stays: it joins the next leader and says
`x.ai/leader_reconnected`, as Grok's does. Where there are no Unix sockets it listens on a loopback port and writes the port in a
file of the socket's name.
"""

import contextlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
import uuid

STATE_ENV = "FAKE_GROK_DIR"
UNIX = hasattr(socket, "AF_UNIX") and os.name != "nt"
HERE = os.path.abspath(__file__)

#: The case a test starts from; `Control.case(...)` changes it while the fake runs.
DEFAULT_CASE = {
    "version": "1.0.116",
    "version_exit": 0,
    # The session the window opens comes only once the person signs in.
    "signin": False,
    # How the list answers: ok, no-resident, broken or silent.
    "list": "ok",
    # How a prompt goes: ok, refuse (invalid params before it runs), refuse-held (invalid
    # params once released, with no sign before), refuse-late (a sign, then invalid params,
    # and the turn ends without the text), error (another error), silent (no answer, no
    # run), hold (listed, run once released), drop (listed, then taken out unrun).
    "prompt": "ok",
    "refuse_words": "unknown session id: session ID is not loaded in this process",
    # How the text comes back: whole, split (two chunks of one index), altered, no-index
    # (one chunk without promptIndex, live and in a replay), none (no chunk), or
    # elsewhere (under another session's id).
    "chunk": "whole",
    # A turn opens an approval and waits for it: every turn (true), or the person's own.
    "approval": False,
    # A turn of the person's, typed just before, runs ahead of the client's text.
    "person_first": False,
    # The client dies once around a prompt: before (it never forwards it), during
    # (right after forwarding it) or after (once the text came back).
    "client_dies": None,
    # Who starts a leader when one goes: client, window, both or none.
    "restart_leader_by": "both",
    # A leader keeps a window that joins it waiting until `let_window_in`, so it holds
    # no session of the window's until then.
    "window_waits": False,
    # A leader holds each client's `session/load` until `let_load_in`: the session is
    # neither replayed nor told to that client until then.
    "load_waits": False,
    # The leader leaves its starter's tree (POSIX: a second fork).
    "leader_detach": False,
    # Sessions of another Grok window: listed, never resident here.
    "foreign": [],
}


def state_dir():
    return os.environ[STATE_ENV]


def case():
    try:
        with open(os.path.join(state_dir(), "case.json"), encoding="utf-8") as fh:
            return {**DEFAULT_CASE, **json.load(fh)}
    except (OSError, ValueError):
        return dict(DEFAULT_CASE)


def note(name, record):
    line = json.dumps(record) + "\n"
    with open(os.path.join(state_dir(), name), "a", encoding="utf-8") as fh:
        fh.write(line)


def dump_env(role):
    os.makedirs(os.path.join(state_dir(), "env"), exist_ok=True)
    path = os.path.join(state_dir(), "env", f"{role}-{os.getpid()}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(dict(os.environ), fh)


def flag(words, name):
    for i, word in enumerate(words):
        if word == name and i + 1 < len(words):
            return words[i + 1]
        if word.startswith(name + "="):
            return word.split("=", 1)[1]
    return None


# -- the transport ---------------------------------------------------------------------

def listen(path):
    if UNIX:
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            os.unlink(path)
        except OSError:
            pass
        server.bind(path)
    else:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(server.getsockname()[1]))
    server.listen(16)
    return server


def connect(path, timeout_s=0.0):
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            if UNIX:
                conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                conn.connect(path)
            else:
                with open(path, encoding="utf-8") as fh:
                    port = int(fh.read().strip())
                conn = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                conn.connect(("127.0.0.1", port))
            return conn
        except (OSError, ValueError):
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.02)


def lock_of(sock):
    stem = sock[:-len(".sock")] if sock.endswith(".sock") else sock
    return stem + ".lock"


def start_leader(sock, by):
    """Start a leader on `sock` unless one is up or another starter is at it, and wait
    until it answers there."""
    marker = sock + ".starting"
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    except FileExistsError:
        return connect(sock, 10.0)
    try:
        conn = connect(sock)
        if conn is not None:
            return conn
        argv = [sys.executable, HERE, "agent", "leader", "--no-exit-on-disconnect",
                "--leader-socket", sock]
        if case()["leader_detach"] and os.name != "nt":
            argv = [sys.executable, HERE, "--fork-away", *argv[2:]]
        options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                   "stderr": open(os.path.join(state_dir(), "leader.err"), "ab")}
        if os.name == "nt":
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            try:
                subprocess.Popen(argv, creationflags=flags | 0x01000000, **options)
            except OSError:
                subprocess.Popen(argv, creationflags=flags, **options)
        else:
            subprocess.Popen(argv, start_new_session=True, **options)
        note("starts.jsonl", {"by": by, "pid": os.getpid()})
        return connect(sock, 10.0)
    finally:
        try:
            os.unlink(marker)
        except OSError:
            pass


def lines(conn):
    buffer = b""
    while True:
        try:
            data = conn.recv(65536)
        except OSError:
            data = b""
        if not data:
            return
        buffer += data
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            if line.strip():
                yield line


def send(conn, frame, lock):
    data = (json.dumps(frame) + "\n").encode()
    with lock:
        try:
            conn.sendall(data)
        except OSError:
            pass


# -- the leader ------------------------------------------------------------------------

class Session:
    def __init__(self, sid, cwd, *, resident=True):
        self.sid = sid
        self.cwd = cwd
        self.resident = resident
        self.activity = "idle"
        self.conversation = []
        self.queue = []
        self.running = None
        self.changed = time.time()
        self.wake = threading.Condition()
        self.rules = None


class Peer:
    def __init__(self, conn, role, pid):
        self.conn = conn
        self.role = role
        self.pid = pid
        self.lock = threading.Lock()
        self.loaded = set()


class Leader:
    def __init__(self, sock):
        self.sock = sock
        self.lock = threading.RLock()
        self.sessions = {}
        self.peers = []
        self.window_session = None
        self.pending_window = (None, None, None)
        self.ids = 0
        self.held = threading.Event()
        self.approved = threading.Event()
        #: Armed by `hold_list`: the next list is read at once and answered at
        #: `release_list`.
        self.hold_next_list = False
        self.list_released = threading.Event()
        #: Set by `let_window_in`, which a window waits for with `window_waits`.
        self.window_let_in = threading.Event()
        #: Set by `let_load_in`, which a load waits for with `load_waits`.
        self.load_let_in = threading.Event()
        self.server = listen(sock)
        with open(lock_of(sock), "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
        note("leaders.jsonl", {"pid": os.getpid(), "socket": sock})

    def next_id(self, prefix):
        with self.lock:
            self.ids += 1
            return f"{prefix}-{self.ids}"

    def serve(self):
        while True:
            conn, _ = self.server.accept()
            threading.Thread(target=self.peer, args=(conn,), daemon=True).start()

    def peer(self, conn):
        stream = lines(conn)
        try:
            hello = json.loads(next(stream))
        except (StopIteration, ValueError):
            return
        peer = Peer(conn, hello.get("role"), hello.get("pid"))
        peer.loaded.update(hello.get("loaded") or ())
        with self.lock:
            self.peers.append(peer)
        if peer.role == "window":
            self.window_hello(peer, hello)
        for line in stream:
            try:
                frame = json.loads(line)
            except ValueError:
                continue
            if peer.role == "control":
                send(conn, {"ok": self.control(frame)}, peer.lock)
            elif peer.role == "client":
                self.client_frame(peer, frame)
        with self.lock:
            if peer in self.peers:
                self.peers.remove(peer)

    # the window and the person

    def window_hello(self, peer, hello):
        sid = hello.get("session")
        if case()["window_waits"]:
            self.window_let_in.wait()
        with self.lock:
            if sid and not (case()["signin"] and sid not in self.sessions):
                self.open_session(sid, hello.get("cwd") or os.getcwd(), hello.get("rules"))
            self.window_session = sid if sid in self.sessions else None
            self.pending_window = (sid, hello.get("cwd"), hello.get("rules"))
        self.changed(sid)

    def open_session(self, sid, cwd, rules=None):
        session = self.sessions.get(sid)
        if session is None:
            session = self.sessions[sid] = Session(sid, cwd)
            threading.Thread(target=self.runner, args=(session,), daemon=True).start()
        session.resident = True
        session.rules = rules
        session.changed = time.time()
        return session

    def tell_window(self, frame):
        for peer in list(self.peers):
            if peer.role == "window":
                send(peer.conn, frame, peer.lock)

    def control(self, frame):
        what = frame.get("control")
        if what == "type":
            sid = frame.get("session") or self.window_session
            self.enqueue(sid, frame["text"], None)
            return sid
        if what == "sign_in":
            sid, cwd, rules = self.pending_window
            with self.lock:
                self.open_session(sid, cwd or os.getcwd(), rules)
                self.window_session = sid
            self.changed(sid)
            return sid
        if what in ("clear", "open_two"):
            made = []
            with self.lock:
                for _ in range(1 if what == "clear" else 2):
                    sid = str(uuid.uuid4())
                    self.open_session(sid, os.getcwd())
                    made.append(sid)
                self.window_session = made[-1]
            return made
        if what == "resume":
            with self.lock:
                self.window_session = frame["session"]
            return frame["session"]
        if what == "release":
            self.held.set()
            for session in list(self.sessions.values()):
                with session.wake:
                    session.wake.notify_all()
            return True
        if what == "approve":
            self.approved.set()
            return True
        if what == "hold_list":
            self.list_released.clear()
            self.hold_next_list = True
            return True
        if what == "let_window_in":
            self.window_let_in.set()
            return True
        if what == "let_load_in":
            self.load_let_in.set()
            return True
        if what == "release_list":
            self.list_released.set()
            return True
        if what == "request":
            rid = self.next_id("ask")
            self.to_clients(None, {"jsonrpc": "2.0", "id": rid, "method": frame["method"],
                                   "params": frame.get("params") or {}})
            return rid
        if what == "close_window":
            self.tell_window({"exit": frame.get("code", 0)})
            return True
        if what == "state":
            with self.lock:
                return {"window": self.window_session,
                        "sessions": {sid: {"conversation": list(s.conversation),
                                           "resident": s.resident, "rules": s.rules,
                                           "activity": s.activity,
                                           "queue": [t for _i, t, _a in s.queue]}
                                     for sid, s in self.sessions.items()},
                        "clients": [p.pid for p in self.peers if p.role == "client"]}
        if what == "crash":
            os._exit(3)
        return None

    # the ACP side

    def to_clients(self, sid, frame):
        for peer in list(self.peers):
            if peer.role == "client" and (sid is None or sid in peer.loaded):
                send(peer.conn, frame, peer.lock)

    def notify(self, sid, method, params, *, everyone=False):
        frame = {"jsonrpc": "2.0", "method": method, "params": params}
        self.to_clients(None if everyone else sid, frame)

    def answer(self, peer, rid, result=None, error=None):
        frame = {"jsonrpc": "2.0", "id": rid}
        if error is not None:
            frame["error"] = error
        else:
            frame["result"] = result
        send(peer.conn, frame, peer.lock)

    def changed(self, sid):
        with self.lock:
            session = self.sessions.get(sid)
            rows = [] if session is None else [self.row(session)]
        self.notify(sid, "_x.ai/sessions/changed",
                    {"upserted": rows, "removed": [] if rows else [sid]}, everyone=True)

    def row(self, session):
        return {"sessionId": session.sid, "title": "", "cwd": session.cwd,
                "isWorktree": False, "modelId": "grok-fake", "yolo": False,
                "activity": session.activity, "resident": session.resident,
                "lastChangeUnixMs": int(session.changed * 1000),
                "origin": {"kind": "local"}}

    def client_frame(self, peer, frame):
        method = frame.get("method")
        rid = frame.get("id")
        params = frame.get("params") or {}
        if method is None:
            note("replies.jsonl", {"client": peer.pid, "frame": frame})
            return
        if method == "initialize":
            self.answer(peer, rid, {"protocolVersion": 1, "authMethods": [],
                                    "agentCapabilities": {"_meta": {"x.ai/queue": True}}})
        elif method == "_x.ai/sessions/list":
            self.list(peer, rid)
        elif method == "session/load":
            self.load(peer, rid, params)
        elif method == "session/prompt":
            self.prompt(peer, rid, params)
        elif rid is not None:
            self.answer(peer, rid, error={"code": -32601, "message": "Method not found"})

    def list(self, peer, rid):
        how = case()["list"]
        if how == "silent":
            return
        if how == "broken":
            self.answer(peer, rid, {"result": "no sessions here"})
            return
        rows = []
        with self.lock:
            for session in self.sessions.values():
                rows.append(self.row(session))
        for sid in case()["foreign"]:
            rows.append({"sessionId": sid, "title": "", "cwd": "/elsewhere",
                         "isWorktree": False, "modelId": "grok-fake", "yolo": False,
                         "activity": "idle", "resident": False,
                         "lastChangeUnixMs": int(time.time() * 1000),
                         "origin": {"kind": "local"}})
        rows.sort(key=lambda row: -row["lastChangeUnixMs"])
        if how == "no-resident":
            for row in rows:
                del row["resident"]
        with self.lock:
            hold, self.hold_next_list = self.hold_next_list, False
        if hold:
            note("events.jsonl", {"event": "list-held", "client": peer.pid})
            threading.Thread(target=lambda: (self.list_released.wait(), self.answer(
                peer, rid, {"result": {"sessions": rows}})), daemon=True).start()
            return
        self.answer(peer, rid, {"result": {"sessions": rows}})

    def load(self, peer, rid, params):
        if case()["load_waits"] and not self.load_let_in.is_set():
            threading.Thread(target=lambda: (self.load_let_in.wait(),
                                             self.load_now(peer, rid, params)),
                             daemon=True).start()
            return
        self.load_now(peer, rid, params)

    def load_now(self, peer, rid, params):
        sid = params.get("sessionId")
        with self.lock:
            session = self.sessions.get(sid)
            resident = session is not None and session.resident
        note("events.jsonl", {"event": "load", "session": sid, "resident": resident,
                              "client": peer.pid, "params": params})
        if session is None:
            self.answer(peer, rid, error={"code": -32602, "message": "Invalid params",
                                          "data": f"unknown session id: {sid}"})
            return
        indexed = case()["chunk"] != "no-index"
        for index, text in enumerate(list(session.conversation)):
            meta = {"isReplay": True, **({"promptIndex": index} if indexed else {})}
            send(peer.conn, {"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": sid, "update": {
                    "sessionUpdate": "user_message_chunk",
                    "content": {"type": "text", "text": text}, "_meta": meta}}}, peer.lock)
            send(peer.conn, {"jsonrpc": "2.0", "method": "_x.ai/session/update", "params": {
                "sessionId": sid, "update": {"sessionUpdate": "turn_completed",
                                             "isReplay": True}}}, peer.lock)
        with self.lock:
            peer.loaded.add(sid)
        self.answer(peer, rid, {})

    def prompt(self, peer, rid, params):
        sid = params.get("sessionId")
        blocks = params.get("prompt") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        note("events.jsonl", {"event": "prompt", "session": sid, "text": text,
                              "client": peer.pid})
        how = case()["prompt"]
        with self.lock:
            session = self.sessions.get(sid)
            resident = session is not None and session.resident
        if not resident:
            self.answer(peer, rid, error={
                "code": -32602, "message": "Invalid params",
                "data": f"unknown session id: session ID is not loaded in this process: {sid}"})
            return
        if how == "refuse":
            self.answer(peer, rid, error={"code": -32602, "message": "Invalid params",
                                          "data": case()["refuse_words"]})
            return
        if how == "silent":
            return
        if how == "refuse-held":
            while not self.held.wait(0.05):
                pass
            self.answer(peer, rid, error={"code": -32602, "message": "Invalid params",
                                          "data": case()["refuse_words"]})
            return
        if how == "error":
            self.answer(peer, rid, error={"code": -32603, "message": "Internal error"})
            return
        if case()["person_first"]:
            self.enqueue(sid, "a turn the person typed", None)
        self.enqueue(sid, text, (peer, rid))

    def enqueue(self, sid, text, asker):
        with self.lock:
            session = self.sessions[sid]
            pid = self.next_id("prompt")
            session.queue.append((pid, text, asker))
            session.activity = "working"
            session.changed = time.time()
        self.changed(sid)
        self.notify(sid, "_x.ai/queue/changed", {
            "sessionId": sid, "entries": [
                {"id": i, "version": 1, "kind": "user", "text": t, "position": n}
                for n, (i, t, _a) in enumerate(session.queue)]})
        with session.wake:
            session.wake.notify_all()

    def runner(self, session):
        while True:
            with session.wake:
                while not session.queue:
                    session.wake.wait()
            how = case()["prompt"]
            if how == "hold" and not self.held.is_set():
                with session.wake:
                    session.wake.wait(0.05)
                continue
            pid, text, asker = session.queue.pop(0)
            if how == "drop":
                self.notify(session.sid, "_x.ai/queue/changed",
                            {"sessionId": session.sid, "entries": []})
                if asker is not None:
                    self.answer(asker[0], asker[1], {"stopReason": "cancelled",
                                                     "_meta": {"promptId": pid}})
                self.idle(session)
                continue
            self.run(session, pid, text, asker)

    def run(self, session, pid, text, asker):
        sid = session.sid
        session.running = (pid, text)
        self.notify(sid, "_x.ai/queue/changed", {
            "sessionId": sid, "entries": [], "runningPromptId": pid, "runningText": text,
            "runningKind": "user"})
        if case()["prompt"] == "refuse-late" and asker is not None:
            self.answer(asker[0], asker[1], error={"code": -32602, "message": "Invalid params",
                                                   "data": case()["refuse_words"]})
            self.notify(sid, "_x.ai/queue/changed", {"sessionId": sid, "entries": []})
            self.notify(sid, "_x.ai/session_notification", {"sessionId": sid, "update": {
                "sessionUpdate": "turn_completed", "prompt_id": pid,
                "stop_reason": "refusal"}})
            session.running = None
            self.idle(session)
            return
        with self.lock:
            index = len(session.conversation)
            session.conversation.append(text)
        how = case()["chunk"]
        pieces = {"whole": [text], "split": [text[:len(text) // 2], text[len(text) // 2:]],
                  "altered": [text.replace("\n", "\r\n") + " "],
                  "no-index": [text], "none": [], "elsewhere": [text]}[how]
        for piece in pieces:
            meta = {} if how == "no-index" else {"promptIndex": index}
            where = "another-session" if how == "elsewhere" else sid
            self.notify(sid, "session/update", {"sessionId": where, "update": {
                "sessionUpdate": "user_message_chunk",
                "content": {"type": "text", "text": piece}, "_meta": meta}})
        approval = case()["approval"]
        if approval is True or (approval == "person" and asker is None):
            rid = self.next_id("perm")
            frame = {"jsonrpc": "2.0", "id": rid, "method": "session/request_permission",
                     "params": {"sessionId": sid, "toolCall": {"toolCallId": "t1"},
                                "options": [{"optionId": "yes", "name": "Yes, proceed",
                                             "kind": "allow_once"}]}}
            self.to_clients(None, frame)
            self.tell_window({"request": frame})
            self.approved.wait()
            self.approved.clear()
        self.notify(sid, "session/update", {"sessionId": sid, "update": {
            "sessionUpdate": "agent_message_chunk",
            "content": {"type": "text", "text": "done"}}})
        self.notify(sid, "_x.ai/queue/changed", {"sessionId": sid, "entries": []})
        self.notify(sid, "_x.ai/session_notification", {"sessionId": sid, "update": {
            "sessionUpdate": "turn_completed", "prompt_id": pid, "stop_reason": "end_turn"}})
        self.notify(sid, "_x.ai/session/prompt_complete", {"sessionId": sid, "promptId": pid})
        session.running = None
        self.idle(session)
        if asker is not None:
            self.answer(asker[0], asker[1], {"stopReason": "end_turn",
                                             "_meta": {"promptId": pid}})
        if session.queue:
            self.notify(sid, "_x.ai/queue/changed", {"sessionId": sid, "entries": [
                {"id": i, "version": 1, "kind": "user", "text": t, "position": n}
                for n, (i, t, _a) in enumerate(session.queue)]})

    def idle(self, session):
        with self.lock:
            if not session.queue:
                session.activity = "idle"
            session.changed = time.time()
        self.changed(session.sid)


def leader_main(words):
    import signal

    sock = flag(words, "--leader-socket")
    leader = Leader(sock)

    def clean_end(*_args):
        with open(lock_of(sock), "w", encoding="utf-8") as fh:
            fh.write("0")
        try:
            os.unlink(sock)
        except OSError:
            pass
        os._exit(0)

    signal.signal(signal.SIGTERM, clean_end)
    leader.serve()


# -- the window and the client ------------------------------------------------------------

def window_main(words):
    sock = flag(words, "--leader-socket")
    sid = flag(words, "-s") or flag(words, "--session-id")
    rules = flag(words, "--rules")
    hello = {"role": "window", "pid": os.getpid(), "session": sid, "rules": rules,
             "cwd": os.getcwd()}
    first = True
    while True:
        conn = connect(sock)
        if conn is None:
            if first or case()["restart_leader_by"] in ("window", "both"):
                conn = start_leader(sock, "window")
            else:
                conn = connect(sock, 10.0)
        first = False
        if conn is None:
            return 4
        send(conn, hello, threading.Lock())
        for line in lines(conn):
            frame = json.loads(line)
            if "exit" in frame:
                return int(frame["exit"])
        # The leader went: start another, as Grok's window does.


def end_with_starting_thread():
    """End this process with SIGTERM once the thread that started it ends, as Grok's
    client does on Linux (the parent-death signal follows the starting thread, not its
    process). Elsewhere there is no such signal, and the client lives on."""
    if not sys.platform.startswith("linux"):
        return
    import ctypes
    import signal

    pr_set_pdeathsig = 1
    ctypes.CDLL(None, use_errno=True).prctl(pr_set_pdeathsig, int(signal.SIGTERM), 0, 0, 0)


def client_main(words):
    end_with_starting_thread()
    sock = flag(words, "--leader-socket")
    pid = os.getpid()
    raw = open(os.path.join(state_dir(), f"client-{pid}.in"), "ab")
    conn = connect(sock)
    if conn is None:
        conn = start_leader(sock, "client")
    if conn is None:
        return 4
    lock = threading.Lock()
    link = {"conn": conn}
    loaded = set()
    send(conn, {"role": "client", "pid": pid}, lock)
    marker = os.path.join(state_dir(), "client-died")
    out = sys.stdout.buffer

    def dies(when):
        """Whether this client dies now: once, at the point the case names."""
        return case()["client_dies"] == when and not os.path.exists(marker)

    def die():
        open(marker, "a").close()
        os._exit(9)

    def from_leader():
        while True:
            for line in lines(link["conn"]):
                out.write(line + b"\n")
                out.flush()
                if b"user_message_chunk" in line and b"isReplay" not in line \
                        and dies("after"):
                    die()
            # The leader went: join the next, started by this client or the window.
            nxt = start_leader(sock, "client") \
                if case()["restart_leader_by"] in ("client", "both") else connect(sock, 10.0)
            if nxt is None:
                os._exit(0)
            with lock:
                link["conn"] = nxt
            send(nxt, {"role": "client", "pid": pid, "loaded": sorted(loaded)}, lock)
            out.write(b'{"jsonrpc": "2.0", "method": "x.ai/leader_reconnected", '
                      b'"params": {}}\n')
            out.flush()

    threading.Thread(target=from_leader, daemon=True).start()
    for line in sys.stdin.buffer:
        raw.write(line)
        raw.flush()
        if b"session/prompt" in line and dies("before"):
            die()
        if b'"session/load"' in line:
            with contextlib.suppress(ValueError, LookupError, TypeError):
                loaded.add(json.loads(line)["params"]["sessionId"])
        with lock, contextlib.suppress(OSError):
            link["conn"].sendall(line if line.endswith(b"\n") else line + b"\n")
        if b"session/prompt" in line and dies("during"):
            die()
    return 0


def main(argv=None):
    words = list(sys.argv[1:] if argv is None else argv)
    if words[:1] == ["--fork-away"]:
        # A leader that leaves its starter's tree: fork, and let the first child end.
        if os.fork() > 0:
            os._exit(0)
        os.setsid()
        words = words[1:]
    note("argv.jsonl", {"pid": os.getpid(), "argv": words})
    if "--version" in words:
        version = case()
        if version["version_exit"]:
            print("grok: something went wrong", file=sys.stderr)
            return version["version_exit"]
        print(f"grok {version['version']}")
        return 0
    if words[:2] == ["agent", "leader"]:
        dump_env("leader")
        return leader_main(words)
    if words[:1] == ["agent"] and "stdio" in words:
        dump_env("client")
        return client_main(words)
    dump_env("window")
    return window_main(words)


# -- the test's side ------------------------------------------------------------------------

STAND_IN = """\
import sys
sys.path.insert(0, {tests!r})
import fake_grok_leader
raise SystemExit(fake_grok_leader.main(sys.argv[1:]))
"""


def install(bin_dir, state, case_values=None):
    """Put the stand-in on PATH's first folder `bin_dir` as `grok`, its state in
    `state`, with the case `case_values` chooses. Returns its path."""
    from moxi_dev.testing import console_script

    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(case_values or {}, fh)
    return console_script(bin_dir, "grok", STAND_IN.format(
        tests=os.path.dirname(HERE)))


class Control:
    """The test's hand on the fake: the case, the person's side, and what was written."""

    def __init__(self, state):
        self.state = state

    def case(self, **values):
        path = os.path.join(self.state, "case.json")
        with open(path, encoding="utf-8") as fh:
            current = json.load(fh)
        current.update(values)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(current, fh)
        os.replace(tmp, path)

    def records(self, name):
        try:
            with open(os.path.join(self.state, name), encoding="utf-8") as fh:
                return [json.loads(line) for line in fh if line.strip()]
        except OSError:
            return []

    def leader_socket(self):
        leaders = self.records("leaders.jsonl")
        return leaders[-1]["socket"] if leaders else None

    def ask(self, **frame):
        sock = self.leader_socket()
        conn = connect(sock, 10.0)
        if conn is None:
            raise RuntimeError("no fake leader answers")
        try:
            conn.sendall((json.dumps({"role": "control"}) + "\n").encode())
            conn.sendall((json.dumps(frame) + "\n").encode())
            for line in lines(conn):
                return json.loads(line)["ok"]
        finally:
            conn.close()
        return None

    def type(self, text, session=None):
        return self.ask(control="type", text=text, session=session)

    def state_of(self):
        return self.ask(control="state")

    def conversation(self, sid):
        return self.state_of()["sessions"][sid]["conversation"]

    def prompts(self):
        return [r for r in self.records("events.jsonl") if r["event"] == "prompt"]

    def loads(self):
        return [r for r in self.records("events.jsonl") if r["event"] == "load"]

    def client_bytes(self):
        found = {}
        for name in os.listdir(self.state):
            if name.startswith("client-") and name.endswith(".in"):
                with open(os.path.join(self.state, name), "rb") as fh:
                    found[name] = fh.read()
        return found

    def envs(self, role):
        found = {}
        env_dir = os.path.join(self.state, "env")
        for name in sorted(os.listdir(env_dir)) if os.path.isdir(env_dir) else ():
            if name.startswith(role + "-"):
                with open(os.path.join(env_dir, name), encoding="utf-8") as fh:
                    found[int(name[len(role) + 1:-len(".json")])] = json.load(fh)
        return found


if __name__ == "__main__":
    sys.exit(main())
