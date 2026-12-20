"""Compaction and clear on the Codex host, and stopping its background terminals with
them (`stop_shells`), against synthetic app-server answers and the host's own hook server."""

from __future__ import annotations

import socket
import sys
import threading
import time

import pytest

from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import codex as codex_module
from moxi_turns import codex_protocol as proto
from moxi_turns import protocol
from moxi_turns.client import Session, TurnsError
from moxi_turns.codex import CodexHarness
from moxi_turns.endpoint import Endpoint
from moxi_turns.results import Failed, LeftShell, Ran, Refused, Shells
from conftest import end_endpoint
from test_codex_host import FakeAppServer, FakeClient

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="no pipe server yet")

UNLISTED = LeftShell(None, "unlisted")


def missing(method):
    return proto.CodexError(proto.METHOD_NOT_FOUND, f"method not found: {method}")


def post_compact(harness):
    """Codex's PostCompact hook, as its ping sends it."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(str(harness.hook_server.socket_path))
    conn = protocol.LineConn(sock)
    try:
        conn.send({"event": "PostCompact", "session_id": harness.session_id,
                   "source": "compact"})
        return conn.recv(3.0)
    finally:
        conn.close()


class CompactClient(FakeClient):
    """Codex runs `thread/compact/start` as a turn of its own: `turn/started`, the
    PostCompact hook, `turn/completed`. Its background terminals answer the list and
    `terminate` calls."""

    def __init__(self, harness, **kwargs):
        super().__init__(harness, **kwargs)
        self.terminals: list[str] = []
        #: Raised by the next list calls, in order (None: answer).
        self.list_errors: list = []
        #: process id -> an exception to raise, or a `terminated` answer that leaves the
        #: terminal running (False), or a number of seconds to hang.
        self.terminate_answers: dict = {}
        self.compact_error = None
        self.hold_compact = False     # True: the compaction turn waits for `finish()`
        self.compactions = 0
        #: Terminals that start once the compaction has run, before its Ready.
        self.start_at_compact: list[str] = []

    def call(self, method, params=None, timeout=None):
        if method == "thread/backgroundTerminals/list":
            self.calls.append((method, params))
            error = self.list_errors.pop(0) if self.list_errors else None
            if isinstance(error, (int, float)):
                time.sleep(min(error, timeout or error))
                raise proto.NoReply("Codex app-server timed out on the list")
            if error is not None:
                raise error
            return {"data": [{"processId": p, "command": "sleep 99"}
                             for p in self.terminals]}
        if method == "thread/backgroundTerminals/terminate":
            self.calls.append((method, params))
            process_id = params["processId"]
            answer = self.terminate_answers.get(process_id, True)
            if isinstance(answer, BaseException):
                raise answer
            if isinstance(answer, (int, float)) and not isinstance(answer, bool):
                time.sleep(min(answer, timeout or answer))
                raise proto.NoReply("Codex app-server timed out on terminate")
            if answer is True and process_id in self.terminals:
                self.terminals.remove(process_id)
                return {"terminated": True}
            return {"terminated": False}
        if method == "thread/compact/start":
            self.calls.append((method, params))
            if self.compact_error is not None:
                raise self.compact_error
            self.compactions += 1
            turn_id = f"compact-{self.compactions}"
            self.live_turn = turn_id
            self.on_notification("turn/started", {"turn": {"id": turn_id}}, None)
            if not self.hold_compact:
                threading.Thread(target=self.finish, daemon=True).start()
            return {}
        return super().call(method, params, timeout)

    def finish(self):
        """The compaction runs: its Ready (PostCompact), then the turn completes."""
        self.terminals.extend(self.start_at_compact)
        post_compact(self.harness)
        self.complete()


@pytest.fixture
def codex(turns_env, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "compact")
    hosts = []

    def make():
        harness = None
        made = []

        def clients(**kwargs):
            client = CompactClient(harness, **kwargs)
            made.append(client)
            return client

        harness = CodexHarness(
            turns_env, window=False, ping=["/env/bin/moxi-turns-ping"],
            client_factory=clients, app_server_factory=FakeAppServer,
        )
        endpoint = Endpoint(harness, session_id=None).open()
        hosts.append(endpoint)
        harness.start()
        session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
        return session, endpoint, harness, made[0]

    yield make
    for endpoint in hosts:
        end_endpoint(endpoint)


def methods(app, *names):
    return [m for m, _ in app.calls if not names or m in names]


def watch(session):
    events = []
    threading.Thread(target=lambda: events.extend(session.watch()), daemon=True).start()
    time.sleep(0.2)
    return events


def test_the_codex_host_offers_clear_compact_and_stop_shells_but_not_exit(codex):
    s, ep, harness, app = codex()
    assert {"clear", "compact", "stop-shells"} <= s.capabilities
    assert "exit" not in s.capabilities
    with pytest.raises(TurnsError) as caught:
        s.command("exit")
    assert caught.value.code == 1002


def test_compact_runs_as_a_turn_and_settles_ran_at_its_ready(codex):
    s, ep, harness, app = codex()
    events = watch(s)
    app.hold_compact = True
    out = []
    t = threading.Thread(target=lambda: out.append(s.command("compact", timeout_s=5)),
                         daemon=True)
    t.start()
    assert until(lambda: app.compactions == 1)
    time.sleep(0.2)
    assert out == []              # the send's answer alone settles nothing
    facts = s.facts()
    assert facts.turn_open and facts.turn.command == "compact" and facts.turn.opening is None
    app.finish()
    t.join(5)
    assert out == [Ran(None)]
    assert until(lambda: any(type(e).__name__ == "TurnEnded" for e in events))
    started = next(e for e in events if type(e).__name__ == "TurnStarted")
    assert started.command == "compact" and started.deliveries == ()
    assert [e.source for e in events if type(e).__name__ == "Ready"][-1] == "compact"
    assert methods(app, "thread/compact/start") == ["thread/compact/start"]
    assert ep.ledger.session_id == "thread-1"


def test_a_terminal_alone_holds_a_plain_compact_but_not_one_that_stops_shells(codex):
    s, ep, harness, app = codex()
    app.terminals = ["p1"]
    assert s.command("compact") == Refused("busy-agents")
    assert methods(app, "thread/compact/start") == []
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result == Ran(None, Shells(("p1",), (), complete=True))
    assert app.terminals == []
    # The pair counted once toward the rate.
    assert s.command("compact", stop_shells=True) == Refused("rate")


def test_the_terminals_are_stopped_only_after_the_compaction_took_effect(codex):
    s, ep, harness, app = codex()
    app.terminals = ["p1", "p2"]
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result == Ran(None, Shells(("p1", "p2"), (), complete=True))
    order = methods(app, "thread/backgroundTerminals/list", "thread/compact/start",
                    "thread/backgroundTerminals/terminate")
    first_terminate = order.index("thread/backgroundTerminals/terminate")
    assert order.index("thread/compact/start") < first_terminate
    assert order[-1] == "thread/backgroundTerminals/list"     # the list again


def test_stop_shells_lists_and_stops_every_terminal_page(codex):
    s, ep, harness, app = codex()
    app.terminals = ["p1", "p2"]
    original = app.call

    def call(method, params=None, timeout=None):
        if method != "thread/backgroundTerminals/list":
            return original(method, params, timeout)
        app.calls.append((method, params))
        cursor = params.get("cursor")
        if cursor is None and len(app.terminals) > 1:
            return {"data": [{"processId": app.terminals[0]}],
                    "nextCursor": "page-2"}
        if cursor == "page-2":
            return {"data": [{"processId": p} for p in app.terminals[1:]],
                    "nextCursor": None}
        return {"data": [{"processId": p} for p in app.terminals],
                "nextCursor": None}

    app.call = call
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result == Ran(None, Shells(("p1", "p2"), (), complete=True))
    assert app.terminals == []
    pages = [params.get("cursor") for method, params in app.calls
             if method == "thread/backgroundTerminals/list"]
    assert "page-2" in pages


@pytest.mark.parametrize("broken", ["repeated", "bad", "failed"])
def test_an_unreadable_terminal_page_is_unknown_when_stopping(codex, broken):
    s, ep, harness, app = codex()
    app.terminals = ["p1", "p2"]
    original = app.call
    first_list = True

    def call(method, params=None, timeout=None):
        nonlocal first_list
        if method != "thread/backgroundTerminals/list":
            return original(method, params, timeout)
        if first_list:
            first_list = False
            return {"data": [{"processId": "p1"}, {"processId": "p2"}],
                    "nextCursor": None}
        cursor = params.get("cursor")
        if cursor is None:
            next_cursor = 7 if broken == "bad" else "page-2"
            return {"data": [{"processId": "p1"}], "nextCursor": next_cursor}
        if broken == "failed":
            raise proto.CodexError(-32603, "the second page failed")
        return {"data": [{"processId": "p2"}], "nextCursor": "page-2"}

    app.call = call
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result == Ran(None, Shells((), (UNLISTED,), complete=False))
    assert methods(app, "thread/backgroundTerminals/terminate") == []
    assert app.terminals == ["p1", "p2"]


def test_the_stop_lists_the_terminals_again_as_it_begins(codex):
    s, ep, harness, app = codex()
    app.terminals = ["p1"]
    app.start_at_compact = ["p2"]
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result == Ran(None, Shells(("p1", "p2"), (), complete=True))


def test_a_vouched_empty_list_stops_nothing_and_says_so(codex):
    s, ep, harness, app = codex()
    assert s.command("compact", stop_shells=True, timeout_s=10) == Ran(None, Shells((), (), complete=True))
    assert methods(app, "thread/backgroundTerminals/terminate") == []


def test_a_codex_without_the_list_call_refuses_unsupported_and_runs_nothing(codex):
    s, ep, harness, app = codex()
    # The endpoint's snapshot reads the live facts first; then the host's own list.
    app.list_errors = [None, missing("thread/backgroundTerminals/list")]
    assert s.command("compact", stop_shells=True) == Refused("unsupported")
    assert methods(app, "thread/compact/start") == []


@pytest.mark.parametrize("error", [proto.CodexError(-32603, "internal error"), 2.5],
                         ids=["error", "timeout"])
def test_a_list_that_fails_still_runs_the_compaction_and_is_not_vouched(codex, error):
    s, ep, harness, app = codex()
    app.terminals = ["p1"]
    app.list_errors = [None, error]
    result = s.command("compact", stop_shells=True, timeout_s=15)
    assert result == Ran(None, Shells((), (UNLISTED,), complete=False))
    assert methods(app, "thread/compact/start") == ["thread/compact/start"]
    assert methods(app, "thread/backgroundTerminals/terminate") == []
    assert app.terminals == ["p1"]


def test_a_list_that_fails_as_the_stop_begins_stops_the_earlier_list(codex):
    s, ep, harness, app = codex()
    app.terminals = ["p1"]
    # The lists in order: the endpoint's snapshot, the host's list before the send, the
    # re-check's live read, then the list as the stop begins, which fails.
    app.list_errors = [None, None, None, proto.CodexError(-32603, "busy")]
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result == Ran(None, Shells(("p1",), (UNLISTED,), complete=False))


def test_a_codex_without_terminate_leaves_each_terminal_unsupported(codex):
    s, ep, harness, app = codex()
    app.terminals = ["p1", "p2"]
    app.terminate_answers["p1"] = missing("thread/backgroundTerminals/terminate")
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result == Ran(None, Shells((), (LeftShell("p1", "unsupported"),
                                           LeftShell("p2", "unsupported")), complete=True))
    assert len(methods(app, "thread/backgroundTerminals/terminate")) == 1


def test_a_terminal_still_listed_or_refused_is_left_with_its_words(codex):
    s, ep, harness, app = codex()
    app.terminals = ["p1", "p2", "p3"]
    app.terminate_answers["p1"] = False
    app.terminate_answers["p2"] = proto.CodexError(-32603, "no such process")
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result.shells.stopped == ("p3",)
    assert result.shells.complete is True
    assert result.shells.left == (LeftShell("p1", "Codex did not terminate it"),
                                  LeftShell("p2", "no such process (code -32603)"))


def test_a_second_list_that_fails_trusts_codexs_terminate_answers(codex):
    s, ep, harness, app = codex()
    app.terminals = ["p1", "p2"]
    app.terminate_answers["p2"] = False
    app.list_errors = [None, None, None, None, proto.CodexError(-32603, "list broke")]
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result == Ran(None, Shells(
        ("p1",), (LeftShell("p2", "list broke (code -32603)"),), complete=True))


def test_a_stop_past_its_bound_leaves_the_rest_timeout(codex, monkeypatch):
    monkeypatch.setattr(codex_module, "SHELL_STOP_S", 0.5)
    s, ep, harness, app = codex()
    app.terminals = ["p1", "p2"]
    app.terminate_answers["p1"] = 5.0       # hangs past the bound
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert result.shells.stopped == ()
    assert {(e.id, e.why) for e in result.shells.left} == {("p1", "timeout"),
                                                          ("p2", "timeout")}
    assert result.shells.complete is True


@pytest.mark.parametrize("error,result", [
    (missing("thread/compact/start"), Refused("unsupported")),
    (proto.CodexError(-32603, "compaction refused"), None),
    (proto.AppServerOffline("not connected"), Refused("loading")),
], ids=["method-not-found", "error", "never-sent"])
def test_a_compaction_codex_does_not_run_stops_nothing(codex, error, result):
    s, ep, harness, app = codex()
    app.terminals = ["p1"]
    app.compact_error = error
    answer = s.command("compact", stop_shells=True, timeout_s=10)
    if result is None:
        assert isinstance(answer, Failed) and "compaction refused" in answer.reason
    else:
        assert answer == result
    assert methods(app, "thread/backgroundTerminals/terminate") == []
    assert app.terminals == ["p1"]


def test_an_open_turn_refuses_the_compaction_before_anything_is_sent(codex):
    s, ep, harness, app = codex()
    delivery = s.deliver("first", only_if_idle=True)
    assert delivery.wait_started(2).turn_id == "turn-1"
    assert s.command("compact", stop_shells=True) == Refused("busy-turn")
    assert methods(app, "thread/compact/start",
                   "thread/backgroundTerminals/terminate") == []
    app.complete()


def test_a_compaction_with_no_ready_expires_and_a_late_ready_stops_nothing(codex):
    s, ep, harness, app = codex()
    ep.pending_ttl_s = 0.5
    app.terminals = ["p1"]
    app.hold_compact = True
    result = s.command("compact", stop_shells=True, timeout_s=10)
    assert isinstance(result, Failed) and result.reason.startswith("expired")
    app.finish()
    time.sleep(0.3)
    assert methods(app, "thread/backgroundTerminals/terminate") == []
    assert app.terminals == ["p1"]


def until(cond, timeout=PROC_WAIT_S):
    deadline = time.monotonic() + timeout
    while not cond() and time.monotonic() < deadline:
        time.sleep(0.01)
    return cond()


# -- clear -------------------------------------------------------------------------------

class ClearClient(CompactClient):
    """An app-server whose `thread/start` opens `thread-1`, `thread-2` and so on, each with
    background terminals of its own."""

    def __init__(self, harness, **kwargs):
        super().__init__(harness, **kwargs)
        if not hasattr(harness, "_fake_threads"):
            harness._fake_threads = []
            harness._fake_shells = {}
        self.threads = harness._fake_threads
        self.shells = harness._fake_shells
        #: method -> an exception it raises, or a function called with its params.
        self.on_call: dict = {}

    def call(self, method, params=None, timeout=None):
        act = self.on_call.get(method)
        if isinstance(act, BaseException):
            self.calls.append((method, params))
            raise act
        if act is not None:
            answer = act(params)
            if answer is not None:
                self.calls.append((method, params))
                return answer
        if method == "thread/start":
            self.calls.append((method, params))
            self.threads.append(f"thread-{len(self.threads) + 1}")
            return {"thread": {"id": self.threads[-1], "path": f"/r/{self.threads[-1]}.jsonl"}}
        if method == "thread/resume":
            self.calls.append((method, params))
            return {"thread": {"id": params["threadId"], "status": {"type": "idle"}}}
        if method == "thread/unsubscribe":
            self.calls.append((method, params))
            return {"status": "unsubscribed"}
        if method.startswith("thread/backgroundTerminals/"):
            self.terminals = self.shells.setdefault(params["threadId"], [])
        return super().call(method, params, timeout)


class NoWindow:
    """A window that opens nothing."""

    def __init__(self, host, **kwargs):
        pass

    def start(self):
        return self

    def stop(self):
        pass


@pytest.fixture
def clearing(turns_env, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear,compact")
    hosts = []

    def make(registry=None, **kwargs):
        harness = None
        made = []

        def clients(**given):
            client = ClearClient(harness, **given)
            made.append(client)
            return client

        kwargs.setdefault("window", False)
        harness = CodexHarness(
            turns_env, ping=["/env/bin/moxi-turns-ping"], client_factory=clients,
            app_server_factory=FakeAppServer, window_factory=NoWindow, **kwargs,
        )
        endpoint = Endpoint(harness, session_id=None, registry=registry).open()
        hosts.append(endpoint)
        harness.start()
        session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
        return session, endpoint, harness, made

    yield make
    for endpoint in hosts:
        end_endpoint(endpoint)


def readies(events):
    return [(e.source, e.session_id) for e in events if type(e).__name__ == "Ready"]


def session_start(harness, source, session_id):
    """Codex's SessionStart hook, as its ping sends it: the context it is answered."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(str(harness.hook_server.socket_path))
    conn = protocol.LineConn(sock)
    try:
        conn.send({"event": "SessionStart", "session_id": session_id, "source": source})
        return conn.recv(3.0).get("context")
    finally:
        conn.close()


def start_listener():
    from moxi_turns import listeners

    asked = []

    def answer(event):
        asked.append((event.source, event.session_id, event.record_path))
        return f"context at {event.source}"

    listener = listeners.Listener("sample", frozenset({"start"}), "sample.module:answer",
                                  _fn=answer)
    return listeners.Registry((listener,), order=("sample",)), asked


def test_a_clear_opens_a_thread_and_the_session_follows_it(clearing):
    s, ep, harness, made = clearing(options={"model": "sample"}, instructions="rules")
    app = made[0]
    events = watch(s)
    assert {"clear", "compact"} <= s.capabilities and "exit" not in s.capabilities
    before = len(app.calls)
    assert s.command("clear", timeout_s=5) == Ran("thread-2")
    sent = [(m, p) for m, p in app.calls[before:]
            if m in ("thread/start", "thread/inject_items", "thread/unsubscribe")]
    assert [m for m, _ in sent] == ["thread/start", "thread/inject_items",
                                    "thread/unsubscribe"]
    assert sent[0][1] == {"model": "sample", "cwd": harness.cwd, "approvalPolicy": "never",
                          "developerInstructions": "rules", "sessionStartSource": "clear"}
    assert sent[1][1]["threadId"] == "thread-2"
    assert sent[2][1] == {"threadId": "thread-1"}
    assert until(lambda: readies(events) == [("clear", "thread-2")])
    s.refresh()
    assert s.session_id == "thread-2"
    assert ep.session()["earlier"] == ["thread-1"]
    assert harness.record_path == "/r/thread-2.jsonl"
    # The host's own tool hook judges the new thread's calls, and no more the old one's.
    harness.pre_matcher = "Bash"
    assert harness.answers_for("thread-2", "Bash")
    assert not harness.answers_for("thread-1", "Bash")
    delivery = s.deliver("after", only_if_idle=True)
    assert delivery.wait_started(2).turn_id == "turn-1"
    assert [p["threadId"] for m, p in app.calls if m == "turn/start"] == ["thread-2"]
    app.complete()


def test_a_plain_delivery_waiting_across_a_clear_opens_the_new_threads_first_turn(
        clearing):
    s, ep, harness, made = clearing()
    app = made[0]
    opening = threading.Event()
    release = threading.Event()

    def hold_open(params):
        opening.set()
        release.wait(5)

    app.on_call["thread/inject_items"] = hold_open
    answers = []
    command = threading.Thread(
        target=lambda: answers.append(s.command("clear", timeout_s=5)), daemon=True)
    command.start()
    assert opening.wait(2)
    delivery = s.deliver("after")
    release.set()
    command.join(5)

    assert answers == [Ran("thread-2")]
    assert delivery.wait_started(2).turn_id == "turn-1"
    assert [params["threadId"] for method, params in app.calls
            if method == "turn/start"] == ["thread-2"]
    app.complete()
    delivery.wait_ended(2)


def test_a_clear_leaves_nothing_of_the_old_thread_in_the_hosts_records(clearing):
    s, ep, harness, made = clearing()
    app = made[0]
    app.on_notification("thread/tokenUsage/updated", {
        "threadId": "thread-1", "tokenUsage": {"last": {"totalTokens": 9000}}}, None)
    app.on_notification("item/completed", {"threadId": "thread-1", "item": {
        "type": "collabAgentToolCall", "senderThreadId": "thread-1",
        "receiverThreadIds": ["sub"], "agentsStates": {"sub": {"status": "completed"}}}},
        None)
    harness.prompt_seen("turn-0", "old words")
    assert harness.context_tokens() == 9000 and len(s.agents().entries) == 1
    assert s.command("clear", timeout_s=5) == Ran("thread-2")
    assert harness.context_tokens() is None
    assert s.agents().entries == () and s.agents().complete
    assert harness._prompts == (None, ())
    # The old thread's late notices change nothing.
    app.on_notification("thread/tokenUsage/updated", {
        "threadId": "thread-1", "tokenUsage": {"last": {"totalTokens": 9000}}}, None)
    app.on_notification("turn/started", {"threadId": "thread-1", "turn": {"id": "late"}}, None)
    assert harness.context_tokens() is None and not s.facts().turn_open


def _second_verify_refuses():
    answers = iter([None, "sandbox is 'x', not 'y'"])
    return lambda answer: next(answers)


@pytest.mark.parametrize("method,act,words", [
    ("thread/start", proto.CodexError(-32603, "no room"), "no room"),
    ("thread/start", proto.NoReply("timed out"), "timed out"),
    ("thread/start", lambda params: {"thread": {}}, "no thread id"),
    ("thread/inject_items", proto.CodexError(-32603, "item refused"), "item refused"),
    ("thread/inject_items", proto.AppServerOffline("send failed"), "send failed"),
    (None, None, "sandbox is"),
], ids=["start-error", "start-unanswered", "no-id", "item-refused", "item-unsent", "verify"])
def test_a_clear_that_fails_stays_on_the_old_thread(clearing, method, act, words):
    s, ep, harness, made = clearing(
        verify=_second_verify_refuses() if method is None else None)
    app = made[0]
    events = watch(s)
    if method is not None:
        app.on_call[method] = act
    result = s.command("clear", timeout_s=5)
    assert isinstance(result, Failed) and words in result.reason
    assert app.calls[-1][0] in ("thread/start", "thread/inject_items")   # nothing after it
    assert harness.session_id == harness.generation.thread_id == "thread-1"
    assert harness._start_notices is None
    app.on_call.clear()
    delivery = s.deliver("still here", only_if_idle=True)
    delivery.wait_started(2)
    assert [p["threadId"] for m, p in app.calls if m == "turn/start"] == ["thread-1"]
    app.complete()
    delivery.wait_ended(2)
    assert readies(events) == []


def test_a_clear_never_sent_is_refused_loading(clearing):
    s, ep, harness, made = clearing()
    made[0].on_call["thread/start"] = proto.AppServerOffline("not connected")
    assert s.command("clear", timeout_s=5) == Refused("loading")
    assert harness.session_id == "thread-1"


def test_a_connection_that_ends_during_a_clear_keeps_the_old_thread(clearing):
    s, ep, harness, made = clearing()
    app = made[0]

    def drop(params):
        app.on_call.clear()
        app.connected = False
        app.on_close()

    app.on_call["thread/inject_items"] = drop
    result = s.command("clear", timeout_s=5)
    assert isinstance(result, Failed) and "ended during the clear" in result.reason
    assert until(lambda: len(made) > 1 and harness.generation.ready.is_set())
    assert [p["threadId"] for m, p in made[1].calls if m == "thread/resume"] == ["thread-1"]
    assert harness.session_id == "thread-1"


def test_a_turn_begun_on_the_old_thread_during_a_clear_refuses_it(clearing):
    s, ep, harness, made = clearing()
    app = made[0]
    app.on_call["thread/inject_items"] = lambda params: app.on_notification(
        "turn/started", {"threadId": "thread-1", "turn": {"id": "own"}}, None)
    assert s.command("clear", timeout_s=5) == Refused("busy-turn")
    assert harness.session_id == "thread-1" and s.facts().turn_open


def test_a_clear_stops_only_the_old_threads_terminals(clearing):
    s, ep, harness, made = clearing()
    app = made[0]
    app.shells["thread-1"] = ["p1"]
    assert s.command("clear") == Refused("busy-agents")
    assert methods(app, "thread/start") == ["thread/start"]      # the launch's own

    def begins(params):
        app.shells["thread-2"] = ["p1", "n1"]
        app.on_notification("item/started", {"threadId": "thread-2", "item": {
            "type": "commandExecution", "id": "i1", "processId": "n1"}}, None)

    seen = harness._leave_thread
    harness._leave_thread = lambda *args: (begins(None), seen(*args))
    assert s.command("clear", stop_shells=True, timeout_s=10) == Ran(
        "thread-2", Shells(("p1",), (), complete=True))
    assert app.shells == {"thread-1": [], "thread-2": ["p1", "n1"]}
    assert [p["threadId"] for m, p in app.calls
            if m == "thread/backgroundTerminals/terminate"] == ["thread-1"]
    assert [e["id"] for e in s.shells()["entries"]] == ["n1"]
    assert ("thread/unsubscribe", {"threadId": "thread-1"}) in app.calls


def test_a_clear_past_its_bound_moves_but_stops_no_terminal(clearing):
    s, ep, harness, made = clearing()
    app = made[0]
    ep.pending_ttl_s = 0.3
    app.shells["thread-1"] = ["p1"]
    release = threading.Event()
    app.on_call["thread/inject_items"] = lambda params: release.wait(5) and None
    result = s.command("clear", stop_shells=True, timeout_s=10)
    assert isinstance(result, Failed) and result.reason.startswith("expired")
    release.set()
    assert until(lambda: "thread/unsubscribe" in methods(app))
    assert harness.session_id == "thread-2"
    assert app.shells["thread-1"] == ["p1"]


def test_a_clear_refuses_a_turn_and_a_subagent_list_it_cannot_read(clearing):
    s, ep, harness, made = clearing()
    app = made[0]
    delivery = s.deliver("work", only_if_idle=True)
    delivery.wait_started(2)
    assert s.command("clear") == Refused("busy-turn")
    app.complete()
    delivery.wait_ended(2)
    app.on_notification("item/completed", {"threadId": "thread-1", "item": {
        "type": "subAgentActivity", "kind": "started", "agentThreadId": "sub"}}, None)
    assert s.command("clear") == Refused("busy-agents")
    assert len(methods(app, "thread/start")) == 1


def test_a_clear_settles_the_new_threads_mcp_servers(clearing, monkeypatch):
    s, ep, harness, made = clearing(options={"config": {"mcp_servers": {"comms": {}}}})
    app = made[0]
    listed, told = [], []

    def mcp(method, params, timeout):
        listed.append((method, (params or {}).get("threadId")))
        return {"data": [{"name": "comms", "runtimeStatus": "connected"}]}

    harness.fake_mcp = mcp
    on_notified = harness.mcp.on_notified
    monkeypatch.setattr(harness.mcp, "on_notified",
                        lambda params: (told.append(params["threadId"]), on_notified(params)))

    def notices(params):
        # The new thread's notice comes before the answer that names it.
        for thread in ("thread-2", "elsewhere"):
            app.on_notification(codex_module.STARTUP_STATUS, {
                "threadId": thread, "name": "comms", "status": "ready"}, None)
        assert told == []

    app.on_call["thread/start"] = notices
    assert s.command("clear", timeout_s=5) == Ran("thread-2")
    assert told == ["thread-2"]
    assert until(lambda: ("mcpServerStatus/list", "thread-2") in listed)
    app.on_notification(codex_module.STARTUP_STATUS, {
        "threadId": "elsewhere", "name": "comms", "status": "ready"}, None)
    assert told == ["thread-2"] and harness._start_notices is None


@pytest.mark.parametrize("said,reconnect", [("clear", False), ("startup", False),
                                            ("resume", True)])
def test_a_cleared_threads_first_turn_gets_the_start_text_of_a_clear(
        clearing, said, reconnect):
    registry, asked = start_listener()
    s, ep, harness, made = clearing(registry)
    events = watch(s)
    assert s.command("clear", timeout_s=5) == Ran("thread-2")
    # The move asks no listener: the text belongs to the first turn's hook.
    assert asked == []
    if reconnect:
        made[0].connected = False
        made[0].on_close()
        assert until(lambda: len(made) > 1 and harness.generation.ready.is_set())
    delivery = s.deliver("first", only_if_idle=True)
    delivery.wait_started(2)
    assert session_start(harness, said, "thread-2") == "context at clear"
    assert asked == [("clear", "thread-2", "/r/thread-2.jsonl")]
    assert until(lambda: not harness._unturned)
    made[-1].complete()
    delivery.wait_ended(2)
    assert [r for r in readies(events) if r[0] == "clear"] == [("clear", "thread-2")]
    # A later SessionStart of the thread is what Codex says it is.
    assert session_start(harness, "resume", "thread-2") == "context at resume"


def test_a_window_refuses_what_could_land_on_a_draft_and_nothing_else(clearing):
    s, ep, harness, made = clearing(window=True)
    app = made[0]
    # What the window holds is not read, and the facts say so.
    facts = s.facts()
    assert facts.draft is False and facts.box is None
    assert s.deliver("nudge", only_if_idle=True,
                     refuse_draft=True).wait_started(2).reason == "draft"
    assert s.command("clear") == Refused("draft")
    assert len(methods(app, "thread/start")) == 1 and harness.session_id == "thread-1"
    delivery = s.deliver("mail", only_if_idle=True)
    assert delivery.wait_started(2).turn_id == "turn-1"
    app.complete()
    delivery.wait_ended(2)


def test_a_window_still_takes_a_compact(clearing):
    s, ep, harness, made = clearing(window=True)
    assert s.command("compact", timeout_s=5) == Ran(None)


def test_with_no_window_a_delivery_that_refuses_drafts_goes_in(clearing):
    s, ep, harness, made = clearing()
    delivery = s.deliver("nudge", only_if_idle=True, refuse_draft=True)
    assert delivery.wait_started(2).turn_id == "turn-1"
    made[0].complete()
