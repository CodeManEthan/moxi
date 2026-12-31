"""turns' OpenCode host on OpenCode 2, on the stand-in server (`fake_opencode_2`)."""

from __future__ import annotations

import itertools
import logging
import os
import sys
import threading
import time
from urllib.parse import quote

import pytest

import fake_opencode
import fake_opencode_2
from conftest import end_endpoint, opener
from fake_opencode_2 import FakeOpenCode2, mint, openapi
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import opencode, opencode_plugin
from moxi_turns.opencode_server import Http
from moxi_turns.opencode_host import OpenCodeWindow
from moxi_turns.opencode_wire import Wire2, check_openapi, is_marked, mint_marked_id
from moxi_turns.results import Agent, Failed, Lost, Ran, Refused, Started

TRIED = "The newest version turns was tried on is 2.7.0: npm install -g @opencode/cli@2.7.0"


class InProc2:
    """A `Server` stand-in: one in-process 2.x fake per start, sharing the world's
    sessions."""

    def __init__(self, world, env, argv):
        self.world, self.env, self.argv = world, env, argv
        self.fake: FakeOpenCode2 | None = None
        self.dead = False

    def start(self):
        self.fake = FakeOpenCode2(password=self.env["OPENCODE_SERVER_PASSWORD"],
                                  store=self.world.store, missing=self.world.missing,
                                  auto=self.world.auto).start()
        self.fake.openapi_answer = self.world.openapi_answer
        if self.world.agents is not None:
            self.fake.agents = self.world.agents
        self.fake.configs = list(self.world.configs)
        self.fake.broken |= set(self.world.broken)
        self.world.servers.append(self)
        return self

    def wait_listening(self, timeout=60.0):
        return self.fake.url

    @property
    def alive(self):
        return not self.dead

    @property
    def returncode(self):
        return None if not self.dead else -9

    def kill(self):
        self.dead = True
        self.fake.stop()

    def stop(self, grace=0, *, wait=False):
        if self.fake is not None and not self.dead:
            self.fake.stop()
        self.dead = True


class World2:
    def __init__(self):
        self.store: dict = {}
        self.servers: list[InProc2] = []
        self.missing: tuple = ()
        self.auto = True
        self.openapi_answer = None
        self.broken: set = set()
        #: Each start's agents and config documents; None keeps the fake's own agents.
        self.agents: list | None = None
        self.configs: list = []
        self.argvs: list = []
        self.envs: list = []

    def factory(self, binary, *, env, cwd, on_line=None, argv=None):
        self.argvs.append(argv)
        self.envs.append(env)
        return InProc2(self, env, argv)

    @property
    def fake(self) -> FakeOpenCode2:
        return self.servers[-1].fake


def harness2(tmp_path, world, *, version="opencode v2.7.0", binary="/x/opencode", **kw):
    return opencode.OpenCodeHarness(tmp_path, binary=binary,
                                    server_factory=world.factory,
                                    backoff_factory=lambda: itertools.repeat(0.05),
                                    version=lambda _binary: version, **kw)


def watching(session):
    """The session's events, collected on a thread into a queue; subscribed on return."""
    import queue
    import threading

    q = queue.Queue()

    def run():
        for ev in session.watch():
            q.put(ev)

    threading.Thread(target=run, daemon=True).start()
    time.sleep(0.3)
    return q


def until(fn, timeout=PROC_WAIT_S):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = fn()
        if found:
            return found
        time.sleep(0.02)
    return fn()


# -- the server's description ----------------------------------------------------------

def test_2_7_0s_description_lacks_nothing():
    assert check_openapi(openapi()) == ([], [])


def test_paths_compare_with_their_parameters_names_blanked():
    doc = openapi()
    doc["paths"] = {path.replace("{sessionID}", "{id}"): ops
                    for path, ops in doc["paths"].items()}
    assert check_openapi(doc) == ([], [])


@pytest.mark.parametrize(("missing", "named"), [
    ("POST /api/session/{sessionID}/prompt", "POST /api/session/{sessionID}/prompt"),
    ("POST /api/session", "POST /api/session"),
    ("GET /api/session/{sessionID}", "GET /api/session/{sessionID}"),
    ("GET /api/session/{sessionID}/inbox", "GET /api/session/{sessionID}/inbox"),
    ("DELETE /api/session/{sessionID}/inbox/{inboxID}",
     "DELETE /api/session/{sessionID}/inbox/{inboxID}"),
    ("GET /api/session/active", "GET /api/session/active"),
    ("GET /api/session/{sessionID}/message", "GET /api/session/{sessionID}/message"),
    ("session.inbox.delivered", "the event session.inbox.delivered"),
    ("session.step.ended", "the event session.step.ended"),
    ("session.execution.interrupted", "the event session.execution.interrupted"),
    ("prompt.id", "the prompt's id"),
    ("prompt.text", "the prompt's text"),
    ("prompt.delivery", "the prompt's delivery"),
    ("delivery.queue", "the prompt's delivery queue"),
])
def test_what_a_start_a_session_a_delivery_and_a_turn_need_is_named_when_missing(
        missing, named):
    assert check_openapi(openapi([missing])) == ([named], [])


@pytest.mark.parametrize(("missing", "feature"), [
    ("POST /api/session/{sessionID}/compact", "compact"),
    ("POST /api/session/{sessionID}/fork", "fork"),
    ("DELETE /api/session/{sessionID}/form/{formID}", "forms"),
    ("POST /api/session/{sessionID}/permission/{requestID}/reply", "permissions"),
    ("GET /api/shell", "shells"),
])
def test_a_missing_feature_route_turns_that_feature_off(missing, feature):
    assert check_openapi(openapi([missing])) == ([], [feature])


def test_a_description_that_isnt_one_misses_everything():
    missing, off = check_openapi([])
    assert "POST /api/session/{sessionID}/prompt" in missing and off


def test_a_server_missing_a_needed_piece_is_refused_before_any_session(turns_env,
                                                                       tmp_path):
    world = World2()
    world.missing = ("POST /api/session/{sessionID}/prompt",)
    h = harness2(tmp_path, world, version="opencode v2.9.0")
    with pytest.raises(opencode.OpenCodeRefused) as refused:
        opencode._run(h)
    assert str(refused.value) == (
        "OpenCode 2.9.0 no longer has POST /api/session/{sessionID}/prompt, which turns "
        f"needs. {TRIED}")
    assert world.argvs == [["/x/opencode", "serve", "--hostname", "127.0.0.1", "--port",
                            "0", "--print-logs", "--log-level", "info"]]
    assert [r for r in world.fake.requests if r[1].startswith("/api/session")] == []
    assert world.servers[-1].dead


@pytest.mark.parametrize("answer", [(500, "boom"), (200, "<html></html>")])
def test_a_description_that_cant_be_read_is_refused(turns_env, tmp_path, answer):
    world = World2()
    world.openapi_answer = answer
    h = harness2(tmp_path, world)
    with pytest.raises(opencode.OpenCodeRefused) as refused:
        opencode._run(h)
    assert str(refused.value) == (
        f"OpenCode 2.7.0's /openapi.json could not be read (it answered {answer[0]}). "
        f"{TRIED}")


def test_the_description_is_read_with_the_password_and_turns_features_off(tmp_path,
                                                                          caplog):
    fake = FakeOpenCode2(password="pw-2", missing=("GET /api/shell",)).start()
    try:
        h = harness2(tmp_path, World2())
        h._pick_wire("/x/opencode")
        h.http = Http(fake.url, "pw-2")
        with caplog.at_level("WARNING", logger="moxi.turns.opencode"):
            h._check_server()
        assert h.off == frozenset({"shells"})
        assert "OpenCode 2.7.0 has no route for shells: turned off" in caplog.text
        h.fork = "ses_x"
        h.http = Http(fake.url, "pw-2")
        fake.missing = ("POST /api/session/{sessionID}/fork",)
        with pytest.raises(opencode.OpenCodeOffline, match="has no fork route"):
            h._check_server()
        h.http = Http(fake.url, "wrong")
        with pytest.raises(opencode.OpenCodeRefused, match="it answered 401"):
            h._check_server()
    finally:
        fake.stop()


# -- the stand-in does what 2.7.0 did ------------------------------------------------------

@pytest.fixture
def fake():
    made = FakeOpenCode2(auto=False).start()
    yield made
    made.stop()


def _post(fake, sid, item_id, text="mail"):
    http = Http(fake.url, fake.password)
    return http.request("POST", f"/api/session/{sid}/prompt",
                        {"id": item_id, "text": text, "delivery": "queue"})[0]


def _ended(fake, sid, n=1):
    return until(lambda: len([k for k in fake.kinds(sid)
                              if k.startswith("session.execution.")
                              and k != "session.execution.started"]) >= n)


def test_an_undelivered_item_stays_after_an_interrupt(fake):
    sid = fake.make_session()["id"]
    fake.type_prompt(sid, "long answer")
    until(lambda: "session.step.started" in fake.kinds(sid))
    assert _post(fake, sid, "msg_mail1") == 200
    fake.interrupt(sid)
    assert _ended(fake, sid)
    assert fake.kinds(sid)[-1] == "session.execution.interrupted"
    assert [i["id"] for i in fake.inbox(sid)] == ["msg_mail1"]


def test_a_delete_answers_204_for_a_delivered_item(fake):
    fake.auto = True
    sid = fake.make_session()["id"]
    assert _post(fake, sid, "msg_mail2") == 200
    assert _ended(fake, sid)
    http = Http(fake.url, fake.password)
    assert http.request("DELETE", f"/api/session/{sid}/inbox/msg_mail2")[0] == 204
    assert "session.inbox.cancelled" not in fake.kinds(sid)


def test_a_known_id_runs_nothing(fake):
    fake.auto = True
    sid = fake.make_session()["id"]
    _post(fake, sid, "msg_mail3")
    assert _ended(fake, sid)
    before = len(fake.events)
    assert _post(fake, sid, "msg_mail3") == 200
    time.sleep(0.2)
    assert len(fake.events) == before


def test_a_post_alone_doesnt_start_an_item_an_ended_execution_left(fake):
    fake.auto = True
    sid = fake.make_session()["id"]
    fake.fail_next(sid)
    _post(fake, sid, "msg_mail4")
    assert _ended(fake, sid)
    assert fake.kinds(sid)[-1] == "session.execution.failed"
    assert _post(fake, sid, "msg_mail4") == 200
    time.sleep(0.2)
    assert fake.kinds(sid).count("session.execution.started") == 1
    Http(fake.url, fake.password).request("DELETE", f"/api/session/{sid}/inbox/msg_mail4")
    assert _post(fake, sid, "msg_mail4") == 200
    assert _ended(fake, sid, 2)
    assert fake.kinds(sid)[-1] == "session.execution.succeeded"
    assert fake.inbox(sid) == []


def test_a_prompt_queued_during_a_turn_goes_in_at_its_last_step(fake):
    sid = fake.make_session()["id"]
    fake.type_prompt(sid, "long answer")
    until(lambda: "session.step.started" in fake.kinds(sid))
    _post(fake, sid, "msg_mail5")
    fake.release()
    until(lambda: fake.kinds(sid).count("session.step.started") == 2)
    fake.release()
    assert _ended(fake, sid)
    kinds = fake.kinds(sid)
    assert kinds.count("session.execution.started") == 1
    assert kinds.count("session.inbox.delivered") == 2


def test_a_fork_is_announced_as_forked_with_a_notice_in_its_inbox(fake):
    sid = fake.make_session()["id"]
    http = Http(fake.url, fake.password)
    status, made = http.json("POST", f"/api/session/{sid}/fork", {})
    assert status == 200
    made = made["data"]
    forked = [e for e in fake.events if e["type"] == "session.forked"]
    assert forked[-1]["data"]["sessionID"] == made["id"]
    assert forked[-1]["data"]["parentID"] == sid
    assert made["fork"]["sessionID"] == sid and "parentID" not in made
    assert [(i["type"], i["delivery"]) for i in fake.inbox(made["id"])] == [
        ("synthetic", "steer")]


# -- the second wire: start, delivery, the sweep, turns, outcome ---------------------------

@pytest.fixture
def host2(turns_env, tmp_path):
    made = []
    world = World2()

    def make(*, auto=True, **kw):
        world.auto = auto
        h = harness2(tmp_path, world, **kw)
        s = opencode._run(h)
        made.append(h)
        return s, h, world

    make.world = world
    yield make
    for h in made:
        end_endpoint(h.endpoint)
    for server in world.servers:
        assert server.fake.off_description() == [], "the host spoke off 2.7.0's shapes"


def prompts(fake):
    return [body for method, path, body in fake.requests
            if method == "POST" and path.endswith("/prompt")]


def deletes(fake):
    return [path.rsplit("/", 1)[1] for method, path, _ in fake.requests
            if method == "DELETE" and "/inbox/" in path]


def test_a_delivery_is_posted_once_under_a_marked_id_with_queue_and_its_id_ties_it(host2):
    s, h, world = host2()
    d = s.deliver("hello", only_if_idle=True)
    started = d.wait_started(5)
    assert isinstance(started, Started)
    [post] = prompts(world.fake)
    assert post["text"] == "hello" and post["delivery"] == "queue"
    assert is_marked(post["id"]) and started.turn_id == post["id"]
    assert d.wait_ended(5).outcome == "answer"
    assert s.facts().turn_number == 1 and not s.facts().turn_open


def test_the_server_runs_with_the_password_its_own_and_an_inherited_one_dropped(
        turns_env, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENCODE_PASSWORD", "inherited")
    world = World2()
    h = harness2(tmp_path, world)
    opencode._run(h)
    try:
        [env] = world.envs
        assert "OPENCODE_PASSWORD" not in env
        assert env["OPENCODE_SERVER_PASSWORD"] == h.password
        assert h.cache_store == "opencode-2"
        assert h.tool_points() == opencode.OpenCodeHarness.tool_points()
    finally:
        end_endpoint(h.endpoint)


@pytest.mark.parametrize("read", [{"pre": True, "after": True, "reason": ""},
                                  {"pre": False, "after": False, "reason": "not placed"}])
def test_on_2_the_tool_points_are_the_placed_plugins_after_included(
        host2, monkeypatch, read):
    monkeypatch.setattr(opencode_plugin, "points", lambda env=None: dict(read))
    s, h, world = host2()
    assert h.tool_points() == {"pre": read["pre"], "after": read["after"]}


# -- the report: the database and the default agent's model ------------------------------

class Reader2:
    """A stand-in for `run_opencode`: answers `debug paths` with `paths`, every other
    command with a failure, and keeps every call."""

    def __init__(self, paths=(0, "")):
        self.paths = paths
        self.calls = []

    def __call__(self, binary, args, *, env, cwd):
        self.calls.append((list(args), env, cwd))
        if list(args) == ["debug", "paths"]:
            return self.paths() if callable(self.paths) else self.paths
        return 1, ""


PATHS = "home    /h\ndata    /h/.local/share/opencode\ndb      /h/.local/share/opencode/opencode.db\n"


def test_on_2_the_report_reads_debug_paths_and_the_servers_own_agents(host2):
    reader = Reader2((0, PATHS))
    s, h, world = host2(reader=reader)
    assert [c[0] for c in reader.calls] == [["debug", "paths"]]
    _, env, cwd = reader.calls[0]
    assert env["OPENCODE_SERVER_PASSWORD"] == h.password and cwd == h.cwd
    answer = s.refresh()
    assert answer["cache_source"] == "/h/.local/share/opencode/opencode.db"
    assert answer["agent_model"] == {"agent": "build", "model": "opencode/big-pickle"}
    assert answer["cache_store"] == "opencode-2"
    asked = [path for method, path, _ in world.fake.requests if method == "GET"]
    assert "/api/agent" in asked and "/api/config" in asked


def test_on_2_the_report_is_read_again_after_each_server_start(host2):
    paths = iter(["/data/one.db", "/data/two.db"])
    reader = Reader2(lambda: (0, f"db {next(paths)}\n"))
    s, h, world = host2(reader=reader)
    assert s.refresh()["cache_source"] == "/data/one.db"
    world.servers[-1].kill()
    assert until(lambda: h.cache_source == "/data/two.db" and h._ready)
    assert s.refresh()["cache_source"] == "/data/two.db"
    assert [c[0] for c in reader.calls] == [["debug", "paths"]] * 2


def test_on_2_the_last_config_document_that_names_one_names_the_default_agent(host2):
    host2.world.agents = [fake_opencode_2.agent("build", "primary"),
                          fake_opencode_2.agent("plan", "primary"),
                          fake_opencode_2.agent("review", "all",
                                                model={"id": "m2", "providerID": "prov"})]
    host2.world.configs = [fake_opencode_2.config_document({"default_agent": "plan"},
                                                           path="/h/global.json"),
                           fake_opencode_2.config_document({"default_agent": "review"})]
    s, h, world = host2(reader=Reader2((0, "db /d.db\n")))
    assert s.refresh()["agent_model"] == {"agent": "review", "model": "prov/m2"}


@pytest.mark.parametrize(("agents", "configs"), [
    ([fake_opencode_2.agent("build", "subagent")], []),
    ([fake_opencode_2.agent("build", "primary", hidden=True)], []),
    ([fake_opencode_2.agent("plan", "primary")], []),
    ([fake_opencode_2.agent("build", "primary")],
     [fake_opencode_2.config_document({"default_agent": "gone"})]),
])
def test_on_2_an_agent_that_cant_be_named_leaves_the_agent_model_out(
        host2, agents, configs):
    host2.world.agents = agents
    host2.world.configs = configs
    s, h, world = host2(reader=Reader2((0, "db /d.db\n")))
    answer = s.refresh()
    assert "agent_model" not in answer and answer["cache_source"] == "/d.db"


def test_on_2_an_agent_with_no_model_of_its_own_names_none(host2):
    host2.world.agents = [fake_opencode_2.agent("build", "primary")]
    s, h, world = host2(reader=Reader2((0, "db /d.db\n")))
    assert s.refresh()["agent_model"] == {"agent": "build", "model": None}


@pytest.mark.parametrize("paths", [(1, ""), (0, "home /h\ndata /h/d\n"),
                                   (opencode.TIMED_OUT, "")])
def test_on_2_a_database_that_cant_be_read_is_none_in_one_log_line_and_the_start_goes_on(
        host2, caplog, paths):
    with caplog.at_level(logging.INFO, logger="moxi.turns.opencode"):
        s, h, world = host2(reader=Reader2(paths))
    answer = s.refresh()
    assert "cache_source" not in answer and answer["cache_store"] == "opencode-2"
    assert answer["agent_model"] == {"agent": "build", "model": "opencode/big-pickle"}
    said = [r.getMessage() for r in caplog.records if "report read" in r.getMessage()]
    assert said == ["the OpenCode 2.7.0 report read no cache source"]
    d = s.deliver("mail", only_if_idle=True)
    assert d.wait_ended(5).outcome == "answer"


def test_on_2_agents_that_cant_be_read_leave_the_agent_model_out(host2):
    host2.world.broken = {"GET /api/agent"}
    s, h, world = host2(reader=Reader2((0, "db /d.db\n")))
    answer = s.refresh()
    assert "agent_model" not in answer and answer["cache_source"] == "/d.db"


def test_on_2_the_report_runs_no_command_that_starts_the_background_service(host2):
    reader = Reader2((0, "db /d.db\n"))
    s, h, world = host2(reader=reader)
    world.servers[-1].kill()
    assert until(lambda: len(reader.calls) == 2 and h._ready)
    for args, _, _ in reader.calls:
        assert args == ["debug", "paths"]


def test_mail_sent_during_the_persons_turn_goes_in_after_it_as_its_own_turn(host2):
    s, h, world = host2(auto=False)
    events = watching(s)
    world.fake.type_prompt(h.session_id, "long answer")
    person = events.get(timeout=5)
    assert opener(person) is None
    d = s.deliver("mail")
    time.sleep(0.3)
    assert prompts(world.fake) == []            # the host's own idle check waits
    world.fake.release()
    ended = events.get(timeout=5)
    assert (ended.turn_id, ended.outcome) == (person.turn_id, "answer")
    assert isinstance(d.wait_started(5), Started)
    world.fake.release()
    assert d.wait_ended(5).outcome == "answer"


def mail_in_turn(s, h, world, monkeypatch, text="mail"):
    """A delivery the host posts in the instant the person's prompt goes in first: it
    waits in OpenCode's inbox while the person's turn runs. Returns it once posted."""
    real = h.http.request

    def request(method, path, body=None, timeout=None):
        if method == "POST" and path.endswith("/prompt") and not prompts(world.fake):
            # The person's prompt goes in between the host's idle check and its post.
            world.fake.type_prompt(h.session_id, "long answer")
            assert until(lambda: s.facts().turn_open)
        return real(method, path, body, timeout)

    monkeypatch.setattr(h.http, "request", request)
    d = s.deliver(text)
    assert until(lambda: prompts(world.fake))
    return d


def test_a_post_delivered_after_a_step_ends_the_open_turn_and_opens_its_own(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    events = watching(s)
    d = mail_in_turn(s, h, world, monkeypatch)
    world.fake.release()                        # the step ends; the mail goes in
    person = events.get(timeout=5)              # held while the post was out
    assert opener(person) is None
    ended = events.get(timeout=5)
    assert (ended.turn_id, ended.outcome) == (person.turn_id, "answer")
    started = d.wait_started(5)
    assert isinstance(started, Started)
    assert started.turn_id == prompts(world.fake)[0]["id"]
    world.fake.release()
    assert d.wait_ended(5).outcome == "answer"
    assert world.fake.kinds(h.session_id).count("session.execution.started") == 1


def test_an_execution_alone_and_a_compaction_alone_open_no_turn(host2):
    s, h, world = host2()
    sid = h.session_id
    world.fake.emit("session.execution.started", {"sessionID": sid})
    world.fake.emit("session.execution.succeeded", {"sessionID": sid})
    item = mint("msg")
    world.fake.emit("session.execution.started", {"sessionID": sid})
    world.fake.emit("session.inbox.enqueued", {
        "sessionID": sid, "inboxID": item,
        "item": {"type": "compaction", "payload": {"auto": True}, "delivery": "steer"}})
    world.fake.emit("session.inbox.delivered", {"sessionID": sid, "inboxID": item})
    world.fake.emit("session.execution.succeeded", {"sessionID": sid})
    time.sleep(0.3)
    assert s.facts().turn_number == 0 and not s.facts().turn_open
    world.fake.events.clear()                   # made by hand, not the fake's shapes


def test_a_subagents_result_while_idle_opens_a_turn_nobody_prompted(host2):
    s, h, world = host2()
    events = watching(s)
    sid = h.session_id
    world.fake.post(sid, world.fake._item(sid, mint("msg"), "synthetic", "queue",
                                          "the subagent's result"))
    started = events.get(timeout=5)
    assert opener(started) is None
    assert events.get(timeout=5).outcome == "answer"


@pytest.mark.parametrize(("act", "outcome"), [
    (lambda fake, sid: fake.interrupt(sid), "aborted"),
    (lambda fake, sid: fake.interrupt(sid, "shutdown"), "error"),
    (lambda fake, sid: fake.finish_next(sid, "content-filter"), "refusal"),
    (lambda fake, sid: fake.finish_next(sid, "error"), "error"),
    (lambda fake, sid: fake.finish_next(sid, "length"), "answer"),
])
def test_the_outcome_follows_the_execution_and_its_last_step(host2, act, outcome):
    s, h, world = host2(auto=False)
    d = s.deliver("x", only_if_idle=True)
    assert isinstance(d.wait_started(5), Started)
    act(world.fake, h.session_id)
    world.fake.release()
    assert d.wait_ended(5).outcome == outcome


def test_a_failed_execution_is_an_error_with_opencodes_words_kept(host2):
    s, h, world = host2(auto=False)
    sid = h.session_id
    d = s.deliver("x", only_if_idle=True)
    assert isinstance(d.wait_started(5), Started)
    world.fake.emit("session.execution.failed", {
        "sessionID": sid, "error": {"type": "ProviderError", "message": "rate limited"}})
    assert d.wait_ended(5).outcome == "error"
    assert h._last_error == "rate limited"
    world.fake.release()


def test_an_item_left_by_an_ended_execution_is_posted_again_once_under_its_id(host2, monkeypatch):
    s, h, world = host2(auto=False)
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.interrupt(h.session_id)          # Esc: the mail stays in the inbox
    started = d.wait_started(5)
    assert isinstance(started, Started) and started.turn_id == mid
    world.fake.release()
    assert d.wait_ended(5).outcome == "answer"
    assert [p["id"] for p in prompts(world.fake)] == [mid, mid]
    assert deletes(world.fake) == [mid]


def test_an_item_that_waits_at_two_sweeps_is_deleted_and_lost_with_opencodes_error(
        host2):
    s, h, world = host2()
    world.fake.fail_next(h.session_id, times=2)
    d = s.deliver("mail")
    lost = d.wait_started(5)
    assert isinstance(lost, Lost)
    assert "Agent not found" in lost.reason
    mid = prompts(world.fake)[0]["id"]
    assert deletes(world.fake) == [mid, mid]
    assert world.fake.inbox(h.session_id) == []
    assert not s.facts().turn_open


def test_a_given_up_delivery_is_taken_out_of_the_inbox_before_its_id_is_let_go(host2, monkeypatch):
    s, h, world = host2(auto=False)
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    h.on_expired(d.id)
    assert until(lambda: deletes(world.fake) == [mid])
    assert world.fake.inbox(h.session_id) == []
    world.fake.release()
    assert until(lambda: not s.facts().turn_open)
    assert mid not in [m["id"] for m in world.fake.messages(h.session_id)]


def test_a_cancel_the_host_didnt_ask_for_loses_the_delivery(host2, monkeypatch):
    s, h, world = host2(auto=False)
    d = mail_in_turn(s, h, world, monkeypatch)
    world.fake.delete(h.session_id, prompts(world.fake)[0]["id"])   # in the window
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and "taken out" in lost.reason
    world.fake.release()


def test_a_loaded_session_is_swept_before_ready_and_a_killed_hosts_mail_never_runs(
        turns_env, tmp_path):
    world = World2()
    seed = FakeOpenCode2(store=world.store)
    sid = seed.make_session()["id"]
    left, theirs = mint_marked_id(), mint("msg")
    world.store[sid]["inbox"] += [seed._item(sid, left, "user", "queue", "old mail"),
                                  seed._item(sid, theirs, "user", "queue", "typed")]
    h = harness2(tmp_path, world, resume=sid)
    s = opencode._run(h)
    try:
        assert deletes(world.fake) == [left]
        assert [i["id"] for i in world.fake.inbox(sid)] == [theirs]
        world.fake.type_prompt(sid, "first")
        assert until(lambda: s.facts().turn_number == 1 and not s.facts().turn_open)
        assert left not in [m["id"] for m in world.fake.messages(sid)]
    finally:
        end_endpoint(h.endpoint)


def test_the_host_stopping_deletes_its_own_items(host2, monkeypatch):
    s, h, world = host2(auto=False)
    mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    fake = world.fake
    h.close()
    assert mid in deletes(fake)
    assert fake.inbox(h.session_id) == []


def test_the_reconcile_ties_and_ends_a_turn_the_stream_missed(host2):
    s, h, world = host2()
    world.fake.mute = True
    d = s.deliver("mail", only_if_idle=True)
    assert until(lambda: "session.execution.succeeded" in world.fake.kinds(h.session_id))
    world.fake.mute = False
    world.fake.drop_clients()
    assert d.wait_ended(5).outcome == "answer"
    assert d.wait_started(1).turn_id == prompts(world.fake)[0]["id"]
    assert not s.facts().turn_open


def test_a_stop_answer_is_a_held_post_of_the_same_turn(host2):
    s, h, world = host2()
    seen = []

    def on_stop(facts):
        seen.append(facts)
        return "hold text" if len(seen) == 1 else None

    handler = s.handle_stops(on_stop)
    try:
        d = s.deliver("hello", only_if_idle=True)
        assert d.wait_ended(5).outcome == "answer"
    finally:
        handler.close()
    assert [f.stop_hook_active for f in seen] == [False, True]
    assert all(f.task_types == () for f in seen)
    texts = [(p["text"], is_marked(p["id"])) for p in prompts(world.fake)]
    assert texts == [("hello", True), ("hold text", True)]
    assert s.facts().turn_number == 1 and not s.facts().turn_open


def test_a_running_shell_is_reported_at_the_stop_and_among_the_agents(host2):
    s, h, world = host2()
    shell = world.fake.shell(h.session_id)
    seen = []
    handler = s.handle_stops(lambda facts: seen.append(facts))
    try:
        assert s.deliver("x", only_if_idle=True).wait_ended(5).outcome == "answer"
    finally:
        handler.close()
    assert seen[0].task_types == ("shell",)
    agents = h.agents()
    assert agents.complete
    assert [(a.id, a.kind, a.state) for a in agents.entries] == [
        (shell, "shell", "running")]


def test_a_shell_list_that_cant_be_read_is_not_complete(host2):
    s, h, world = host2()
    world.fake.broken.add("GET /api/shell")
    assert not h.agents().complete


def test_child_sessions_are_subagents_running_while_active(host2):
    s, h, world = host2()
    child = world.fake.child(h.session_id)
    assert until(lambda: h.owns_session(child))
    assert [(a.id, a.kind, a.state) for a in h.agents().entries] == [
        (child, "subagent", "idle")]
    world.store[child]["running"] = True
    entry = h.agents().entries[0]
    assert entry == Agent(child, "subagent", "running", None, "child")


# -- clear and compact ----------------------------------------------------------------

COMMANDS = {"MOXI_TURNS_COMMANDS": "clear,compact"}


def _drain(q):
    import queue

    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def _readies(events, source, *, count=1):
    seen = []
    until(lambda: seen.extend(_drain(events)) or len(
        [e for e in seen if type(e).__name__ == "Ready" and e.source == source]) >= count)
    time.sleep(0.2)
    seen.extend(_drain(events))
    return [e for e in seen if type(e).__name__ == "Ready" and e.source == source]


def _command(h, monkeypatch, name):
    """Run the harness's own `name` command as the core hands it; its results."""
    from moxi_turns.harness import CommandRequest

    settled = []
    real = h.endpoint.command_settled
    monkeypatch.setattr(h.endpoint, "command_settled",
                        lambda request_id, result: (settled.append(result),
                                                    real(request_id, result)))
    return CommandRequest(f"t-{name}", name), settled


def test_clear_and_compact_are_offered_on_2(host2):
    s, h, world = host2(env=COMMANDS)
    assert {"clear", "compact"} <= h.can


def test_a_server_with_no_compact_route_offers_no_compact(host2):
    host2.world.missing = ("POST /api/session/{sessionID}/compact",)
    s, h, world = host2(env=COMMANDS)
    assert "compact" not in h.can and "clear" in h.can


def test_clear_on_2_with_no_window_moves_to_a_new_session_and_mail_goes_there(host2):
    s, h, world = host2(env=COMMANDS)
    assert s.deliver("hello", only_if_idle=True).wait_ended(5).outcome == "answer"
    old = h.session_id
    events = watching(s)
    ran = s.command("clear", timeout_s=10)
    new = h.session_id
    assert new != old and ran == Ran(new)
    assert [e.session_id for e in _readies(events, "clear")] == [new]
    assert s.refresh()["session_id"] == new
    assert s.deliver("after clear", only_if_idle=True).wait_ended(5).outcome == "answer"
    assert prompts(world.fake)[-1]["text"] == "after clear"
    assert [m["text"] for m in world.fake.messages(new) if m["type"] == "user"] == [
        "after clear"]
    assert [m["text"] for m in world.fake.messages(old) if m["type"] == "user"] == [
        "hello"]
    assert not h.endpoint.is_gone


class MovingWindow:
    """A window stand-in that keeps each `move`."""

    def __init__(self):
        self.moves = []

    def move(self, session_id):
        self.moves.append(session_id)

    def stop(self):
        pass


def test_clear_on_2_with_a_window_creates_the_session_then_moves_the_window(
        host2, monkeypatch):
    s, h, world = host2(env=COMMANDS)
    window = MovingWindow()
    h.window = window
    old = h.session_id
    events = watching(s)
    request, settled = _command(h, monkeypatch, "clear")
    h._clear(request)
    new = h.session_id
    assert new != old and settled == [Ran(new)]
    assert window.moves == [new]
    assert new in world.store
    # The host's own session is followed once, not again as the window's `/new`.
    assert [e.session_id for e in _readies(events, "clear")] == [new]
    assert not any(path.endswith("/tui/select-session") for _, path, _ in
                   world.fake.requests)


def test_mail_handed_in_during_a_clear_goes_to_the_new_session_once(host2):
    s, h, world = host2(env=COMMANDS)
    old = h.session_id
    world.fake.fault("POST /api/session", "hold")
    done = []
    thread = threading.Thread(target=lambda: done.append(s.command("clear", timeout_s=10)))
    thread.start()
    assert world.fake.holding.wait(5)
    d = s.deliver("during clear")
    time.sleep(0.3)
    world.fake.let_go()
    thread.join(10)
    new = h.session_id
    assert done == [Ran(new)] and new != old
    assert d.wait_ended(5).outcome == "answer"
    texts = [(sid, m["text"]) for sid in (old, new) for m in world.fake.messages(sid)
             if m["type"] == "user"]
    assert texts == [(new, "during clear")]
    assert len(prompts(world.fake)) == 1


def test_a_clear_on_2_meets_a_busy_session_and_refuses(host2, monkeypatch):
    s, h, world = host2(env=COMMANDS, auto=False)
    world.fake.type_prompt(h.session_id, "long answer")
    assert until(lambda: h._turn_id is not None)
    request, settled = _command(h, monkeypatch, "clear")
    h._clear(request)
    assert settled == [Refused("busy-turn")]
    world.fake.release()


def compacts(fake):
    return [body for method, path, body in fake.requests
            if method == "POST" and path.endswith("/compact")]


def test_compact_on_2_posts_with_no_model_and_ends_with_ready(host2):
    s, h, world = host2(env=COMMANDS)
    events = watching(s)
    assert s.command("compact", timeout_s=10) == Ran(None)
    assert compacts(world.fake) == [{}]
    assert [e.session_id for e in _readies(events, "compact")] == [h.session_id]
    assert s.facts().turn_number == 0 and not s.facts().turn_open
    assert s.deliver("after compact", only_if_idle=True).wait_ended(5).outcome == "answer"


def test_a_failed_compaction_on_2_settles_failed_with_opencodes_words(host2):
    s, h, world = host2(env=COMMANDS)
    world.fake.fail_compact(h.session_id, "the context could not be summarized")
    result = s.command("compact", timeout_s=10)
    assert isinstance(result, Failed)
    assert "the context could not be summarized" in result.reason
    assert s.deliver("after", only_if_idle=True).wait_ended(5).outcome == "answer"


def test_compaction_on_2_fails_when_the_server_exits_after_accepting_it(
        host2, monkeypatch):
    s, h, world = host2(env=COMMANDS, auto=False)
    request, settled = _command(h, monkeypatch, "compact")
    h._compact(request)
    assert compacts(world.fake) == [{}]
    assert settled == []

    world.auto = True
    world.servers[-1].kill()
    assert until(lambda: len(world.servers) == 2 and h.is_ready)
    assert settled == [Failed("the OpenCode server exited during compaction")]
    assert h._compacting is None
    assert s.command("compact", timeout_s=10) == Ran(None)


def test_compact_on_2_meets_a_busy_session_and_refuses(host2, monkeypatch):
    s, h, world = host2(env=COMMANDS, auto=False)
    world.fake.type_prompt(h.session_id, "long answer")
    assert until(lambda: h._turn_id is not None)
    request, settled = _command(h, monkeypatch, "compact")
    h._compact(request)
    assert settled == [Refused("busy-turn")] and compacts(world.fake) == []
    world.fake.release()


def test_compact_on_2_the_server_turns_down_fails_with_its_answer(host2):
    s, h, world = host2(env=COMMANDS)
    world.fake.fault("POST /api/session/{sessionID}/compact", "500")
    result = s.command("compact", timeout_s=10)
    assert isinstance(result, Failed) and "500" in result.reason
    assert h._compacting is None


def test_mail_posted_during_a_compaction_on_2_is_delivered_after_it_once(host2):
    s, h, world = host2(env=COMMANDS, auto=False)
    sid = h.session_id
    events = watching(s)
    done = []
    thread = threading.Thread(target=lambda: done.append(s.command("compact",
                                                                    timeout_s=10)))
    thread.start()
    assert until(lambda: "session.inbox.delivered" in world.fake.kinds(sid))
    d = s.deliver("during compaction")
    time.sleep(0.3)
    world.fake.release()                        # the compaction ends
    thread.join(10)
    assert done == [Ran(None)]
    assert until(lambda: prompts(world.fake))
    world.fake.release()
    assert d.wait_ended(5).outcome == "answer"
    assert [m["text"] for m in world.fake.messages(sid) if m["type"] == "user"] == [
        "during compaction"]
    assert len(prompts(world.fake)) == 1
    assert len(_readies(events, "compact")) == 1


# -- text at a clear or a compaction ------------------------------------------------------

def _with_context(monkeypatch):
    """Every listener answers `ctx-SOURCE` at a Ready but the start's."""
    from moxi_turns.endpoint import Endpoint

    ready = Endpoint.ready
    monkeypatch.setattr(Endpoint, "ready", lambda self, source, *a, **kw: (
        ready(self, source, *a, **kw) or (None if source == "startup" else
                                          f"ctx-{source}")))


def synthetics(fake):
    return [body for method, path, body in fake.requests
            if method == "POST" and path.endswith("/synthetic")]


def _cleared(host2, monkeypatch, **kw):
    """A host on 2.x whose clear has run: its text waits in the new session's inbox."""
    _with_context(monkeypatch)
    s, h, world = host2(env=COMMANDS, **kw)
    old = h.session_id
    assert s.command("clear", timeout_s=10) == Ran(h.session_id)
    assert until(lambda: world.fake.inbox(h.session_id))
    return s, h, world, old


def test_text_at_a_clear_waits_in_the_inbox_as_a_marked_synthetic_item_and_starts_nothing(
        host2, monkeypatch):
    s, h, world, old = _cleared(host2, monkeypatch)
    [body] = synthetics(world.fake)
    assert body["text"] == "ctx-clear"
    assert (body["delivery"], body["resume"]) == ("steer", False)
    assert is_marked(body["id"])
    [item] = world.fake.inbox(h.session_id)
    assert (item["id"], item["type"]) == (body["id"], "synthetic")
    time.sleep(0.3)
    assert "session.execution.started" not in world.fake.kinds(h.session_id)
    assert not s.facts().turn_open and s.facts().turn_number == 0
    assert prompts(world.fake) == []


def test_text_at_a_clear_goes_in_with_the_persons_next_prompt_and_opens_no_turn(
        host2, monkeypatch):
    s, h, world, old = _cleared(host2, monkeypatch)
    events = watching(s)
    [body] = synthetics(world.fake)
    typed = world.fake.type_prompt(h.session_id, "typed")
    person = events.get(timeout=5)
    assert opener(person) is None and person.turn_id == typed
    ended = events.get(timeout=5)
    assert (ended.turn_id, ended.outcome) == (typed, "answer")
    texts = [m.get("text") for m in world.fake.messages(h.session_id)
             if m["type"] in ("user", "synthetic")]
    assert texts == ["ctx-clear", "typed"]
    assert world.fake.inbox(h.session_id) == []
    assert s.facts().turn_number == 1 and h._text is None
    assert body["id"] not in deletes(world.fake)


def test_the_sweep_keeps_the_text_this_host_put_there(host2, monkeypatch):
    s, h, world, old = _cleared(host2, monkeypatch)
    [body] = synthetics(world.fake)
    h._sweep()
    assert [i["id"] for i in world.fake.inbox(h.session_id)] == [body["id"]]
    assert deletes(world.fake) == []


def test_a_delivery_that_comes_first_takes_the_text_out_and_puts_it_in_front(
        host2, monkeypatch):
    s, h, world, old = _cleared(host2, monkeypatch)
    [body] = synthetics(world.fake)
    d = s.deliver("mail", only_if_idle=True)
    assert d.wait_ended(5).outcome == "answer"
    [post] = prompts(world.fake)
    assert post["text"] == "ctx-clear\n\nmail"
    assert deletes(world.fake) == [body["id"]]
    texts = [m.get("text") for m in world.fake.messages(h.session_id)
             if m["type"] in ("user", "synthetic")]
    assert texts == ["ctx-clear\n\nmail"]
    assert world.fake.inbox(h.session_id) == [] and h._text is None
    assert s.facts().turn_number == 1


def test_a_second_clear_takes_the_first_ones_text_out_of_the_old_session(
        host2, monkeypatch):
    s, h, world, first = _cleared(host2, monkeypatch)
    [body] = synthetics(world.fake)
    middle = h.session_id
    request, settled = _command(h, monkeypatch, "clear")
    h._clear(request)                           # the core's rate bound isn't asked
    assert settled == [Ran(h.session_id)] and h.session_id != middle
    assert until(lambda: world.fake.inbox(h.session_id))
    assert body["id"] in deletes(world.fake)
    assert world.fake.inbox(middle) == []
    assert [i["payload"]["text"] for i in world.fake.inbox(h.session_id)] == ["ctx-clear"]


def test_a_marked_synthetic_item_another_host_left_is_deleted_at_the_start(
        turns_env, tmp_path):
    world = World2()
    fake = FakeOpenCode2(store=world.store).start()
    try:
        sid = fake.make_session()["id"]
        left = mint_marked_id()
        with fake.lock:
            world.store[sid]["inbox"].append(fake._item(sid, left, "synthetic", "steer",
                                                        "a killed host's text"))
    finally:
        fake.stop()
    h = harness2(tmp_path, world, resume=sid)
    opencode._run(h)
    try:
        assert world.fake.inbox(sid) == []
        assert deletes(world.fake) == [left]
    finally:
        end_endpoint(h.endpoint)


def test_text_at_a_compaction_waits_for_its_execution_to_end_then_waits_in_the_inbox(
        host2, monkeypatch):
    _with_context(monkeypatch)
    s, h, world = host2(env=COMMANDS)
    sid = h.session_id
    assert s.command("compact", timeout_s=10) == Ran(None)
    assert until(lambda: world.fake.inbox(sid))
    [body] = synthetics(world.fake)
    assert body["text"] == "ctx-compact"
    assert world.fake.kinds(sid).count("session.execution.started") == 1
    # Placed once the active list named the session no more: after its execution.
    answers = list(world.fake.answers)
    at = next(n for n, a in enumerate(answers)
              if a[:2] == ("post", "/api/session/{sessionID}/synthetic"))
    looked = [a for a in answers[:at] if a[:2] == ("get", "/api/session/active")]
    assert looked and sid not in looked[-1][3]["data"]
    time.sleep(0.3)
    assert world.fake.kinds(sid).count("session.execution.started") == 1


def test_mail_posted_during_a_compaction_carries_its_text_in_front_once(
        host2, monkeypatch):
    _with_context(monkeypatch)
    s, h, world = host2(env=COMMANDS, auto=False)
    sid = h.session_id
    done = []
    thread = threading.Thread(target=lambda: done.append(s.command("compact",
                                                                    timeout_s=10)))
    thread.start()
    assert until(lambda: "session.inbox.delivered" in world.fake.kinds(sid))
    d = s.deliver("during compaction")
    time.sleep(0.3)
    world.fake.release()                        # the compaction ends
    thread.join(10)
    assert done == [Ran(None)]
    assert until(lambda: prompts(world.fake))
    world.fake.release()
    assert d.wait_ended(5).outcome == "answer"
    [post] = prompts(world.fake)
    assert post["text"] == "ctx-compact\n\nduring compaction"
    texts = [m.get("text") for m in world.fake.messages(sid)
             if m["type"] in ("user", "synthetic")]
    assert texts == ["ctx-compact\n\nduring compaction"]
    assert world.fake.inbox(sid) == []


def test_a_window_new_sessions_text_waits_for_the_persons_prompt_there(
        host2, monkeypatch):
    _with_context(monkeypatch)
    s, h, world = host2()
    h.window = Window()
    new = world.fake.make_session()["id"]       # `/new`, then its first prompt
    assert until(lambda: h.session_id == new and world.fake.inbox(new))
    [item] = world.fake.inbox(new)
    assert (item["type"], item["payload"]["text"]) == ("synthetic", "ctx-clear")


def test_a_resume_opencode_2_doesnt_know_says_so(turns_env, tmp_path):
    h = harness2(tmp_path, World2(), resume="ses_unknown")
    with pytest.raises(opencode.OpenCodeOffline,
                       match="OpenCode 2 may not know a session started on OpenCode 1"):
        opencode._run(h)


@pytest.mark.parametrize(("state", "line"), [
    ({"status": "active"}, "turns' guards are active in OpenCode 2.7.0"),
    ({"status": "failed", "error": "bad export"},
     "turns' guards failed in OpenCode 2.7.0 (bad export)"),
    (None, "turns' guards were not active in OpenCode 2.7.0 after 0.3s"),
])
def test_the_start_waits_for_the_guards_and_goes_on_when_they_fail(
        turns_env, tmp_path, monkeypatch, caplog, state, line):
    monkeypatch.setattr(opencode_plugin, "points",
                        lambda env=None: {"pre": True, "after": True})
    world = World2()
    real = World2.factory

    def factory(self, binary, **kw):
        made = real(self, binary, **kw)
        start = made.start

        def started():
            out = start()
            if state is None:
                out.fake.plugins = []
            else:
                out.fake.plugins[0]["state"] = state
            return out
        made.start = started
        return made

    monkeypatch.setattr(World2, "factory", factory)
    h = harness2(tmp_path, world, guards_wait=0.3)
    with caplog.at_level(logging.INFO, logger="moxi.turns.opencode"):
        opencode._run(h)
    try:
        assert line in caplog.text
        assert h.session_id
    finally:
        end_endpoint(h.endpoint)


# -- the window, /new and a fork made in it ----------------------------------------------

class Window:
    """A window stand-in: the host follows the person's new session only while one is
    open."""

    def stop(self):
        pass


def test_after_new_mail_goes_to_the_new_session_and_the_old_inbox_is_swept_first(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    h.window = Window()
    old = h.session_id
    events = watching(s)
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    new = world.fake.make_session()["id"]       # `/new`, then its first prompt
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and "taken out of the old session's inbox" in lost.reason
    assert deletes(world.fake) == [mid]
    assert world.fake.inbox(old) == []
    seen = [events.get(timeout=5) for _ in range(3)]
    person, ended, ready = seen
    assert opener(person) is None
    assert (ended.turn_id, ended.outcome) == (person.turn_id, "aborted")
    assert (ready.source, ready.session_id) == ("clear", new)
    assert h.session_id == new
    world.fake.auto = True
    world.fake.release()
    d2 = s.deliver("after new")
    assert d2.wait_ended(5).outcome == "answer"
    assert prompts(world.fake)[-1]["text"] == "after new"
    assert [m["text"] for m in world.fake.messages(new) if m["type"] == "user"] == [
        "after new"]
    assert mid not in [m["id"] for m in world.fake.messages(old)]


def test_a_new_session_with_no_window_is_not_followed(host2):
    s, h, world = host2()
    old = h.session_id
    world.fake.make_session()
    time.sleep(0.3)
    assert h.session_id == old


def test_a_fork_made_in_the_window_is_followed_and_takes_mail(host2):
    s, h, world = host2()
    h.window = Window()
    source = h.session_id
    fork = world.fake.make_session(forked_from=source)["id"]
    assert until(lambda: h.session_id == fork)
    d = s.deliver("to the fork", only_if_idle=True)
    started = d.wait_started(5)
    assert isinstance(started, Started)
    assert started.turn_id == prompts(world.fake)[-1]["id"]
    assert d.wait_ended(5).outcome == "answer"
    texts = [m.get("text") for m in world.fake.messages(fork) if m["type"] != "assistant"
             and m["type"] != "idle"]
    assert texts == ["(the fork's notice)", "to the fork"]


def test_a_fork_of_another_session_is_not_followed(host2):
    s, h, world = host2()
    h.window = Window()
    old = h.session_id
    other = world.fake.make_session()["id"]
    assert until(lambda: h.session_id == other)
    world.fake.make_session(forked_from=old)
    time.sleep(0.3)
    assert h.session_id == other


def test_a_fork_at_the_start_takes_mail_after_its_notice_and_is_not_followed_twice(
        turns_env, tmp_path):
    world = World2()
    seed = FakeOpenCode2(store=world.store)
    source = seed.make_session()["id"]
    h = harness2(tmp_path, world, fork=source)
    s = opencode._run(h)
    try:
        fork = h.session_id
        assert fork != source and world.store[fork]["fork"]["sessionID"] == source
        assert deletes(world.fake) == []        # the notice is OpenCode's: it stays
        h.window = Window()
        boundary = world.store[fork]["fork"]["boundary"]
        world.fake.emit("session.forked", {"sessionID": fork, "parentID": source,
                                           "boundary": boundary})
        d = s.deliver("first mail", only_if_idle=True)
        started = d.wait_started(5)
        assert isinstance(started, Started)
        assert started.turn_id == prompts(world.fake)[0]["id"]
        assert d.wait_ended(5).outcome == "answer"
        assert h.session_id == fork
    finally:
        h.window = None
        end_endpoint(h.endpoint)


def test_a_resumed_session_takes_mail(turns_env, tmp_path):
    world = World2()
    seed = FakeOpenCode2(store=world.store)
    sid = seed.make_session()["id"]
    h = harness2(tmp_path, world, resume=sid)
    s = opencode._run(h)
    try:
        assert h.session_id == sid
        assert s.deliver("mail", only_if_idle=True).wait_ended(5).outcome == "answer"
    finally:
        end_endpoint(h.endpoint)


LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"),
                           reason="the window's tests use a pty")


@pytest.fixture
def windowed2(turns_env, tmp_path, monkeypatch):
    """A host on in-process 2.x stand-ins, its window on a pty, run by the stub
    `opencode` as OpenCode 2's window."""
    records = tmp_path / "records"
    records.mkdir()
    monkeypatch.setenv("FAKE_OPENCODE_DIR", str(records))
    binary = fake_opencode.install(tmp_path / "bin")
    master, slave = os.openpty()

    def drain():
        while True:
            try:
                if not os.read(master, 4096):
                    return
            except OSError:
                return

    threading.Thread(target=drain, daemon=True).start()
    world = World2()
    made = []

    def make(**kw):
        h = harness2(tmp_path, world, binary=str(binary), **kw)
        opencode._run(h, window=OpenCodeWindow(h, fd=slave, binary=str(binary)))
        made.append(h)
        return h, world, records

    yield make
    for h in made:
        end_endpoint(h.endpoint)
    os.close(slave)
    os.close(master)


def _windows(records):
    return [e for e in fake_opencode.events(records) if e["event"] == "window"]


@LINUX
def test_the_window_on_2_opens_on_the_session_and_again_when_its_server_is_lost(
        windowed2):
    h, world, records = windowed2()
    assert until(lambda: _windows(records))
    [window] = _windows(records)
    assert (window["wire"], window["session"], window["url"]) == (
        2, h.session_id, world.fake.url)
    assert window["password"] is True
    first = world.fake.url
    world.servers[-1].kill()                    # 2.x's window stays, reconnecting
    assert until(lambda: len(_windows(records)) == 2)
    second = _windows(records)[1]
    assert second["url"] == world.fake.url != first
    assert second["session"] == h.session_id
    assert not h.endpoint.is_gone
    (records / "quit-window").touch()
    assert h.endpoint.wait_closed(PROC_WAIT_S)
    assert h.endpoint.gone_reason == "the OpenCode window closed with status 0"


@LINUX
def test_clear_on_2_closes_the_window_and_opens_it_on_the_new_session(
        windowed2, monkeypatch):
    h, world, records = windowed2(env=COMMANDS)
    assert until(lambda: _windows(records))
    old = h.session_id
    request, settled = _command(h, monkeypatch, "clear")
    h._clear(request)
    new = h.session_id
    assert new != old and settled == [Ran(new)]
    assert until(lambda: len(_windows(records)) == 2)
    first, second = _windows(records)
    assert (first["session"], second["session"]) == (old, new)
    assert second["url"] == first["url"] == world.fake.url
    time.sleep(0.3)
    assert not h.endpoint.is_gone           # the host's own close ends nothing
    assert len(world.servers) == 1
    (records / "quit-window").touch()
    assert h.endpoint.wait_closed(PROC_WAIT_S)
    assert h.endpoint.gone_reason == "the OpenCode window closed with status 0"


@LINUX
def test_clear_on_2_reopens_on_the_new_session_if_the_server_exits_before_the_move(
        windowed2, monkeypatch):
    h, world, records = windowed2(env=COMMANDS)
    assert until(lambda: _windows(records))
    old = h.session_id
    server = world.servers[-1]
    move = h.window.move

    def move_after_exit(session_id):
        assert session_id in world.store
        server.kill()
        move(session_id)

    monkeypatch.setattr(h.window, "move", move_after_exit)
    request, settled = _command(h, monkeypatch, "clear")
    h._clear(request)
    new = h.session_id
    assert new != old and settled == [Ran(new)]
    assert until(lambda: len(_windows(records)) >= 2)
    first, second = _windows(records)
    assert (first["session"], second["session"]) == (old, new)
    assert second["url"] == world.fake.url != first["url"]
    assert not h.endpoint.is_gone


@LINUX
def test_a_window_the_person_closes_as_the_clear_moves_it_still_ends_the_session(
        windowed2, monkeypatch):
    h, world, records = windowed2(env=COMMANDS)
    assert until(lambda: _windows(records))
    window = h.window
    # The window's loop waits at a gate between its looks: the person's close and the
    # clear's move then meet at one look.
    gate, stop = threading.Event(), window._stop

    class Gated:
        def is_set(self):
            return stop.is_set()

        def set(self):
            stop.set()
            gate.set()

        def wait(self, timeout=None):
            gate.wait(PROC_WAIT_S)
            gate.clear()
            return stop.is_set()

    window._stop = Gated()
    time.sleep(0.5)                             # the loop now waits at the gate
    (records / "quit-window").touch()
    assert until(lambda: window.proc.poll() is not None)
    request, settled = _command(h, monkeypatch, "clear")
    h._clear(request)
    assert window._move_to == h.session_id
    gate.set()
    assert h.endpoint.wait_closed(PROC_WAIT_S)
    assert h.endpoint.gone_reason == "the OpenCode window closed with status 0"
    assert len(_windows(records)) == 1


def test_the_window_on_2_names_the_server_and_the_session():
    assert Wire2.window_argv("/b/opencode", "http://h:1", "ses_1") == [
        "/b/opencode", "--server", "http://h:1", "--session", "ses_1"]


# -- asks with no window -----------------------------------------------------------------

def test_a_refused_permission_carries_a_message_so_the_model_goes_on(host2):
    s, h, world = host2(asks="reject")
    request = world.fake.ask(h.session_id)
    assert until(lambda: world.fake.settled) == [
        ("permissions", request, {"decision": "reject", "message": opencode.NOBODY})]


def test_a_permission_answered_once_carries_no_message(host2):
    s, h, world = host2(asks="once")
    request = world.fake.ask(h.session_id)
    assert until(lambda: world.fake.settled) == [
        ("permissions", request, {"decision": "once"})]


def test_a_form_is_deleted_with_the_message(host2):
    s, h, world = host2(asks="once")
    form = world.fake.form(h.session_id)
    assert until(lambda: world.fake.settled) == [
        ("forms", form, {"message": opencode.NOBODY})]


def test_a_childs_ask_is_answered_and_another_sessions_is_not(host2):
    s, h, world = host2(asks="reject")
    child = world.fake.child(h.session_id)
    assert until(lambda: h.owns_session(child))
    other = world.fake.make_session(parent="ses_other")["id"]
    world.fake.ask(other)
    request = world.fake.ask(child)
    assert [a[1] for a in until(lambda: world.fake.settled)] == [request]
    time.sleep(0.3)
    assert len(world.fake.settled) == 1


def test_asks_are_left_to_a_client_when_the_host_answers_none(host2):
    s, h, world = host2()
    world.fake.ask(h.session_id)
    world.fake.form(h.session_id)
    time.sleep(0.3)
    assert world.fake.settled == []


def test_an_open_ask_the_stream_missed_is_answered_at_the_reconcile(host2):
    s, h, world = host2(asks="reject")
    world.fake.mute = True
    request = world.fake.ask(h.session_id)
    form = world.fake.form(h.session_id)
    time.sleep(0.2)
    assert world.fake.settled == []
    world.fake.mute = False
    world.fake.drop_clients()
    assert sorted(a[1] for a in until(lambda: len(world.fake.settled) == 2
                                      and world.fake.settled)) == sorted([request, form])


def test_an_ask_whose_answer_has_no_route_is_left_waiting(turns_env, tmp_path, caplog):
    world = World2()
    world.missing = ("POST /api/session/{sessionID}/permission/{requestID}/reply",)
    h = harness2(tmp_path, world, asks="reject")
    opencode._run(h)
    try:
        with caplog.at_level(logging.WARNING, logger="moxi.turns.opencode"):
            request = world.fake.ask(h.session_id)
            assert until(lambda: request in caplog.text)
        assert "has no route to answer it" in caplog.text
        assert world.fake.settled == []
    finally:
        end_endpoint(h.endpoint)


# -- a lost server -----------------------------------------------------------------------

def test_a_post_the_lost_server_never_delivered_is_posted_again_and_answered_once(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    events = watching(s)
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    first = world.fake
    world.servers[-1].kill()
    person, ended = events.get(timeout=5), events.get(timeout=5)
    assert opener(person) is None
    assert (ended.turn_id, ended.outcome) == (person.turn_id, "error")
    assert until(lambda: len(world.servers) == 2 and prompts(world.fake))
    assert [p["id"] for p in prompts(first)] == [mid]
    assert [p["id"] for p in prompts(world.fake)] == [mid]
    assert deletes(world.fake) == [mid]         # it waited in the inbox
    world.fake.auto = True
    world.fake.release()
    started = d.wait_started(5)
    assert isinstance(started, Started) and started.turn_id == mid
    assert d.wait_ended(5).outcome == "answer"
    assert [m["id"] for m in world.fake.messages(h.session_id)].count(mid) == 1


def test_a_post_the_lost_server_had_delivered_unseen_reads_lost(host2):
    s, h, world = host2(auto=False)
    world.fake.mute = True
    d = s.deliver("mail", only_if_idle=True)
    assert until(lambda: prompts(world.fake))
    mid = prompts(world.fake)[0]["id"]
    assert until(lambda: mid in [m["id"] for m in world.fake.messages(h.session_id)])
    world.servers[-1].kill()
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and "the opencode server exited" in lost.reason
    assert until(lambda: len(world.servers) == 2)
    assert prompts(world.fake) == []           # it went in once: never posted again


@pytest.mark.parametrize("fault", ["version", "openapi-500", "openapi-lost"])
def test_a_restart_that_cant_read_the_version_or_the_description_once_comes_back(
        turns_env, tmp_path, fault):
    world = World2()
    reads = []

    def version(_binary):
        reads.append(len(world.servers))
        return None if fault == "version" and len(reads) == 2 else "opencode v2.7.0"

    h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                 server_factory=world.factory,
                                 backoff_factory=lambda: itertools.repeat(0.05),
                                 version=version)
    s = opencode._run(h)
    try:
        sid = h.session_id
        if fault == "openapi-500":
            world.openapi_answer = (500, "busy")
        elif fault == "openapi-lost":
            world.openapi_answer = (None, None)
        world.servers[-1].kill()
        wanted = 2 if fault == "version" else 3
        if fault != "version":
            assert until(lambda: len(world.servers) == 2)
            world.openapi_answer = None
            assert until(lambda: world.servers[1].dead)   # it went, never used
        assert until(lambda: len(world.servers) == wanted and h._ready)
        if fault == "version":
            assert reads[1] == 1                          # no server on the unread one
        assert not h.endpoint.is_gone and h.session_id == sid
        assert s.deliver("again", only_if_idle=True).wait_ended(5).outcome == "answer"
    finally:
        end_endpoint(h.endpoint)


# -- every step reads its answer, and "don't know" is never "no" -----------------------

PROMPT = "POST /api/session/{sessionID}/prompt"
DELETE = "DELETE /api/session/{sessionID}/inbox/{inboxID}"
MESSAGES = "GET /api/session/{sessionID}/message"
INBOX = "GET /api/session/{sessionID}/inbox"
ACTIVE = "GET /api/session/active"


def ran(fake, sid, mid):
    """How often `mid` went into the session's transcript."""
    return [m["id"] for m in fake.messages(sid)].count(mid)


def answered_once(d, world, sid, mid):
    """`d` starts as `mid`'s turn and ends with an answer, and its text ran once."""
    started = d.wait_started(5)
    assert isinstance(started, Started) and started.turn_id == mid
    world.fake.auto = True
    world.fake.release()
    assert d.wait_ended(5).outcome == "answer"
    assert ran(world.fake, sid, mid) == 1
    assert {p["id"] for p in prompts(world.fake)} == {mid}


@pytest.mark.parametrize("kind", ["409", "500", "lose"])
def test_a_repost_that_fails_is_tried_again_under_its_id_and_runs_once(
        host2, monkeypatch, kind):
    s, h, world = host2(auto=False)
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.fault(PROMPT, kind)              # the sweep's repost
    world.fake.interrupt(h.session_id)          # Esc: the mail stays in the inbox
    answered_once(d, world, h.session_id, mid)


def test_a_server_lost_between_the_delete_and_the_repost_runs_the_mail_once(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    sid = h.session_id
    real = h.http.request

    def request(method, path, body=None, timeout=None):
        answer = real(method, path, body, timeout)
        if method == "DELETE" and path.endswith(mid) and len(world.servers) == 1:
            world.servers[-1].kill()
        return answer

    monkeypatch.setattr(h.http, "request", request)
    world.fake.interrupt(sid)
    assert until(lambda: len(world.servers) == 2)
    answered_once(d, world, sid, mid)


def test_a_delete_that_fails_once_leaves_the_item_and_the_next_reconcile_posts_it(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.fault(DELETE, "500")
    world.fake.interrupt(h.session_id)
    answered_once(d, world, h.session_id, mid)
    assert deletes(world.fake) == [mid, mid]


@pytest.mark.parametrize("fault", ["take-500", "lose"])
def test_a_delete_that_took_the_mail_without_a_success_answer_reposts_it_once(
        host2, monkeypatch, fault):
    s, h, world = host2(auto=False)
    sid = h.session_id
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.fault(DELETE, fault)
    world.fake.interrupt(sid)
    answered_once(d, world, sid, mid)
    assert deletes(world.fake) == [mid]


def test_a_delete_that_took_already_reposted_mail_settles_it_without_a_third_post(host2):
    s, h, world = host2()
    sid = h.session_id
    world.fake.fail_next(sid, times=2)
    world.fake.fault(DELETE, "pass", "take-500")
    d = s.deliver("mail")
    outcome = d.wait_started(5)
    assert isinstance(outcome, Lost)
    assert d.wait_ended(5) == outcome
    assert s.deliver("next").wait_ended(5).outcome == "answer"
    mid, repost = [p["id"] for p in prompts(world.fake) if p["text"] == "mail"]
    assert deletes(world.fake) == [mid, mid] and repost == mid
    assert ran(world.fake, sid, mid) == 0


def test_the_person_cancelling_mail_after_a_failed_delete_loses_it_once(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    sid = h.session_id
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.fault(DELETE, "500")
    settle = h._settle_waiting
    losses = []
    lost = h.endpoint.lost

    def record_loss(delivery_id, reason):
        losses.append((delivery_id, reason))
        lost(delivery_id, reason)

    def settle_then_cancel(*args, **kwargs):
        dropped = settle(*args, **kwargs)
        if world.fake.inbox(sid):
            world.fake.delete(sid, mid)        # the person's delete, before a retry
        return dropped

    monkeypatch.setattr(h.endpoint, "lost", record_loss)
    monkeypatch.setattr(h, "_settle_waiting", settle_then_cancel)
    world.fake.interrupt(sid)
    outcome = d.wait_started(5)
    assert isinstance(outcome, Lost) and "in the window" in outcome.reason
    assert d.wait_ended(5) == outcome
    world.fake.auto = True
    assert s.deliver("next").wait_ended(5).outcome == "answer"
    assert losses == [(d.id, outcome.reason)]
    assert deletes(world.fake) == [mid] and ran(world.fake, sid, mid) == 0


def test_a_delete_that_always_fails_tells_nothing_and_the_mail_runs_with_the_next_prompt(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    sid = h.session_id
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.broken.add(DELETE)
    world.fake.interrupt(sid)
    assert until(lambda: len(deletes(world.fake)) >= 2)
    with pytest.raises(TimeoutError):
        d.wait_started(0.5)                     # still in the inbox: nothing is told
    assert len(prompts(world.fake)) == 1        # and nothing posted again
    world.fake.broken.clear()
    world.fake.auto = True
    world.fake.type_prompt(sid, "next")         # it runs with the next prompt, once
    started = d.wait_started(5)
    assert isinstance(started, Started) and started.turn_id == mid
    assert d.wait_ended(5).outcome == "answer"
    assert ran(world.fake, sid, mid) == 1


def test_messages_unreadable_after_the_last_delete_wait_and_then_read_lost_once(host2):
    s, h, world = host2()
    sid = h.session_id
    world.fake.fail_next(sid, times=2)
    world.fake.fault(MESSAGES, "500", "500")
    d = s.deliver("mail")
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and "Agent not found" in lost.reason
    mid = prompts(world.fake)[0]["id"]
    assert world.fake.faults[MESSAGES] == []    # both unreadable reads came first
    assert world.fake.inbox(sid) == [] and ran(world.fake, sid, mid) == 0
    assert not s.facts().turn_open


def test_an_expiry_whose_delete_fails_holds_new_posts_until_the_item_is_out(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    sid = h.session_id
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.broken.add(DELETE)
    h.on_expired(d.id)
    assert until(lambda: len(deletes(world.fake)) >= 2)
    assert [i["id"] for i in world.fake.inbox(sid)] == [mid]
    with h._lock:
        assert h._blocked_locked(sid)           # a post now would start it
    world.fake.broken.clear()
    assert until(lambda: world.fake.inbox(sid) == [])
    assert until(lambda: not h._blocked_locked(sid))
    world.fake.auto = True
    world.fake.release()
    assert until(lambda: not s.facts().turn_open)
    assert ran(world.fake, sid, mid) == 0


def test_new_with_a_failing_sweep_tells_lost_once_the_item_is_out(host2, monkeypatch):
    s, h, world = host2(auto=False)
    h.window = Window()
    old = h.session_id
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.fault(DELETE, "500", "500")
    world.fake.make_session()                   # `/new`, then its first prompt
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and "taken out of the old session's inbox" in lost.reason
    assert deletes(world.fake) == [mid, mid, mid]
    assert world.fake.inbox(old) == []
    world.fake.auto = True
    world.fake.release()
    assert until(lambda: not s.facts().turn_open)
    assert ran(world.fake, old, mid) == 0


def test_new_with_the_bound_of_deletes_spent_says_the_mail_may_still_run(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    h.window = Window()
    d = mail_in_turn(s, h, world, monkeypatch)
    world.fake.broken.add(DELETE)
    world.fake.make_session()
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and "may still run there" in lost.reason
    world.fake.broken.clear()
    world.fake.auto = True
    world.fake.release()


def test_mail_delivered_unseen_is_not_told_lost_while_the_messages_cant_be_read(
        host2):
    s, h, world = host2(auto=False)
    h.window = Window()
    old = h.session_id
    world.fake.mute = True
    d = s.deliver("mail")
    assert until(lambda: prompts(world.fake))
    mid = prompts(world.fake)[0]["id"]
    assert until(lambda: ran(world.fake, old, mid) == 1)    # it went in, unseen
    world.fake.mute = False
    world.fake.fault(MESSAGES, "500")
    world.fake.make_session()
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and lost.reason == "moved: it went into the old session"
    world.fake.release()


def test_a_second_page_of_messages_is_asked_for_by_its_cursor_alone(host2):
    s, h, world = host2()
    sid = h.session_id
    first = mint("msg")
    world.store[sid]["messages"] = [{"id": first, "time": {"created": 1}, "type": "user",
                                     "text": "first"}] + [
        {"id": mint("msg"), "time": {"created": 2 + n}, "type": "user", "text": "x"}
        for n in range(150)]
    assert h._found_2(h.http, sid, first, 0) is True
    assert h._found_2(h.http, sid, mint("msg"), 0) is False
    pages = [p for m, p, _ in world.fake.requests if "/message?" in p]
    assert "order=desc" in pages[-3] and "cursor" not in pages[-3]
    assert "cursor=" in pages[-2] and "order" not in pages[-2]


def test_a_long_session_whose_server_is_lost_with_mail_in_the_inbox_answers_it_once(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    sid = h.session_id
    world.store[sid]["messages"] = [
        {"id": mint("msg"), "time": {"created": time.time() * 1000 + 60_000},
         "type": "user", "text": "x"} for _ in range(120)]
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.servers[-1].kill()
    assert until(lambda: len(world.servers) == 2 and prompts(world.fake))
    answered_once(d, world, sid, mid)
    assert not h.trouble or "no longer on the server" not in h.trouble


def test_one_failed_read_of_the_messages_at_a_reconcile_doesnt_end_the_session(host2):
    s, h, world = host2()
    world.fake.fault(MESSAGES, "500")
    world.fake.drop_clients()
    assert until(lambda: world.fake.faults[MESSAGES] == [])
    d = s.deliver("after", only_if_idle=True)
    assert d.wait_ended(10).outcome == "answer"


def test_a_reading_overtaken_by_an_executions_end_leaves_the_session_idle(host2):
    s, h, world = host2(auto=False)
    first = s.deliver("first", only_if_idle=True)
    assert isinstance(first.wait_started(5), Started)
    world.fake.fault(MESSAGES, "hold")
    with h._lock:
        h._reconcile_wanted = True
    assert world.fake.holding.wait(5)           # the active list said running
    world.fake.release()
    assert first.wait_ended(5).outcome == "answer"
    world.fake.let_go()
    world.fake.auto = True
    d = s.deliver("only if idle", only_if_idle=True)
    assert d.wait_ended(5).outcome == "answer"


def test_a_reading_overtaken_by_a_turns_start_leaves_that_turn_open(host2):
    s, h, world = host2(auto=False)
    events = watching(s)
    world.fake.fault(MESSAGES, "hold")
    with h._lock:
        h._reconcile_wanted = True
    assert world.fake.holding.wait(5)           # the active list said idle
    world.fake.type_prompt(h.session_id, "typed")
    person = events.get(timeout=5)
    world.fake.let_go()
    time.sleep(0.5)
    assert s.facts().turn_open
    world.fake.release()
    ended = events.get(timeout=5)
    assert (ended.turn_id, ended.outcome) == (person.turn_id, "answer")


@pytest.mark.parametrize("queued", [True, False])
def test_overtaken_reads_of_idle_leave_waiting_mail_alone_while_the_stream_says_busy(
        host2, monkeypatch, queued):
    s, h, world = host2(auto=False)
    sid = h.session_id
    mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    if not queued:
        world.fake.mute = True
        world.fake.delete(sid, mid)
        world.fake.mute = False
        with h._lock:
            h._post.uncertain = True          # the inbox and messages decide next
    messages = h._messages_2
    reads = []

    def overtaken_messages(*args, **kwargs):
        answer = messages(*args, **kwargs)
        reads.append(answer)
        h.on_event(world.fake.event("session.execution.started", {"sessionID": sid}))
        return answer

    with monkeypatch.context() as patch:
        patch.setattr(world.fake, "hide_active", True)
        patch.setattr(h, "_messages_2", overtaken_messages)
        if queued:
            h.reconcile()
        else:
            # The uncertain delivery still needs another read once it can go in.
            with pytest.raises(opencode.OpenCodeOffline, match="not settled yet"):
                h.reconcile()
        assert len(reads) == opencode.RECONCILE_READS
        assert [p["id"] for p in prompts(world.fake)] == [mid]
        assert deletes(world.fake) == [] and s.facts().turn_open


def held_once(s):
    seen = []

    def on_stop(facts):
        seen.append(facts)
        return "hold text" if len(seen) == 1 else None

    return s.handle_stops(on_stop), seen


def test_a_held_post_with_no_answer_that_never_went_in_drops_its_hold(
        host2, monkeypatch):
    s, h, world = host2()
    real = h.http.request

    def request(method, path, body=None, timeout=None):
        if method == "POST" and (body or {}).get("text") == "hold text":
            raise opencode.NoAnswer("sent, and no answer came")
        return real(method, path, body, timeout)

    monkeypatch.setattr(h.http, "request", request)
    handler, _seen = held_once(s)
    try:
        d = s.deliver("hello", only_if_idle=True)
        assert d.wait_ended(5).outcome == "answer"
        assert until(lambda: not s.facts().turn_open)
        d2 = s.deliver("next", only_if_idle=True)
        assert d2.wait_ended(5).outcome == "answer"
    finally:
        handler.close()


def test_a_held_post_taken_out_in_the_window_ends_its_turn(host2):
    s, h, world = host2(auto=False)
    sid = h.session_id
    seen = []

    def on_stop(facts):
        seen.append(facts)
        if len(seen) == 1:
            world.fake.type_prompt(sid, "typed while the handler thinks")
            assert until(lambda: "session.step.started" in world.fake.kinds(sid)[-3:])
            return "hold text"
        return None

    handler = s.handle_stops(on_stop)
    try:
        d = s.deliver("hello", only_if_idle=True)
        assert isinstance(d.wait_started(5), Started)
        world.fake.release()
        assert until(lambda: [i for i in world.fake.inbox(sid)
                              if i["payload"]["text"] == "hold text"])
        [held] = [i["id"] for i in world.fake.inbox(sid)]
        world.fake.delete(sid, held)            # taken out in the window
        world.fake.auto = True
        world.fake.release()
        assert d.wait_ended(5).outcome == "answer"
        assert until(lambda: not s.facts().turn_open)
        d2 = s.deliver("next", only_if_idle=True)
        assert d2.wait_ended(5).outcome == "answer"
    finally:
        handler.close()


def test_a_held_post_whose_repost_fails_drops_its_hold_and_the_turn_ends(host2):
    s, h, world = host2()
    sid = h.session_id
    seen = []

    def on_stop(facts):
        seen.append(facts)
        if len(seen) == 1:
            world.fake.fail_next(sid)           # the held post waits in the inbox
            world.fake.fault(PROMPT, "pass", "500")     # its repost fails
            return "hold text"
        return None

    handler = s.handle_stops(on_stop)
    try:
        d = s.deliver("hello", only_if_idle=True)
        # The turn's last execution, the one its held post was for, failed.
        assert d.wait_ended(5).outcome == "error"
        assert until(lambda: not s.facts().turn_open)
        d2 = s.deliver("next", only_if_idle=True)
        assert d2.wait_ended(5).outcome == "answer"
    finally:
        handler.close()
    held = [p["id"] for p in prompts(world.fake) if p["text"] == "hold text"]
    assert len(set(held)) == 1 and ran(world.fake, sid, held[0]) == 0


@pytest.mark.parametrize("fault", ["take-500", "lose"])
def test_a_delete_that_took_a_held_post_without_a_success_answer_ends_its_turn(
        host2, fault):
    s, h, world = host2()
    sid = h.session_id
    world.fake.fault(DELETE, fault)
    seen = []

    def on_stop(facts):
        seen.append(facts.turn_id)
        if len(seen) == 1:
            world.fake.fail_next(sid)          # the held post waits in the inbox
            return "hold text"
        return None

    handler = s.handle_stops(on_stop)
    try:
        d = s.deliver("hello")
        assert d.wait_ended(5).outcome == "error"
        [held] = [p["id"] for p in prompts(world.fake) if p["text"] == "hold text"]
        assert deletes(world.fake) == [held]
        assert ran(world.fake, sid, held) == 0 and not s.facts().turn_open
        assert s.deliver("next").wait_ended(5).outcome == "answer"
        assert seen.count(d.wait_started(5).turn_id) == 1
    finally:
        handler.close()


def test_the_person_cancelling_a_reposted_item_loses_it_once(host2, monkeypatch):
    s, h, world = host2(auto=False)
    sid = h.session_id
    d = mail_in_turn(s, h, world, monkeypatch)
    mid = prompts(world.fake)[0]["id"]
    world.fake.fail_next(sid)                   # the repost waits in the inbox
    world.fake.fault(INBOX, "pass", "hold")     # and the next sweep waits
    world.fake.interrupt(sid)
    assert world.fake.holding.wait(5)
    assert [i["id"] for i in world.fake.inbox(sid)] == [mid]
    world.fake.delete(sid, mid)                 # in the window
    world.fake.let_go()
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and "in the window" in lost.reason
    assert ran(world.fake, sid, mid) == 0


def test_a_reconcile_that_fails_after_the_stream_opened_is_run_again(host2):
    s, h, world = host2()
    world.fake.fault(ACTIVE, "500")             # the reconcile's read, after the stream
    world.fake.drop_clients()
    assert until(lambda: world.fake.faults[ACTIVE] == [] and h._ready)
    d = s.deliver("after", only_if_idle=True)
    assert d.wait_ended(5).outcome == "answer"


def test_a_post_answered_500_after_it_went_in_runs_once_under_one_id(host2):
    s, h, world = host2()
    sid = h.session_id
    world.fake.fault(PROMPT, "take-500")
    d = s.deliver("mail")
    assert d.wait_ended(10).outcome == "answer"
    [mid] = {p["id"] for p in prompts(world.fake)}
    assert ran(world.fake, sid, mid) == 1


def test_a_post_answered_429_is_tried_again_under_the_same_id(host2):
    s, h, world = host2()
    world.fake.fault(PROMPT, "429")
    d = s.deliver("mail")
    assert d.wait_ended(10).outcome == "answer"
    ids = [p["id"] for p in prompts(world.fake)]
    assert len(ids) == 2 and len(set(ids)) == 1


def test_mail_moved_while_its_post_is_on_the_way_is_told_where_it_went(host2):
    s, h, world = host2(auto=False)
    h.window = Window()
    old = h.session_id
    world.fake.fault(PROMPT, "hold")
    d = s.deliver("mail")
    assert world.fake.holding.wait(5)
    world.fake.make_session()                   # `/new` while the post is on its way
    time.sleep(0.3)
    world.fake.let_go()
    lost = d.wait_started(5)
    assert isinstance(lost, Lost)
    mid = prompts(world.fake)[0]["id"]
    world.fake.release()
    assert until(lambda: "session.execution.started" not in world.fake.kinds(old)
                 or len([k for k in world.fake.kinds(old)
                         if k.startswith("session.execution.")]) >= 2)
    if ran(world.fake, old, mid):
        assert lost.reason == "moved: it went into the old session"
    else:
        assert lost.reason == "moved: taken out of the old session's inbox"


def test_a_turn_the_reading_shows_ended_takes_no_mail(host2, monkeypatch):
    s, h, world = host2(auto=False)
    events = watching(s)

    def on_stop(facts):
        time.sleep(0.3)                         # a slow stop handler
        return None

    handler = s.handle_stops(on_stop)
    try:
        d = mail_in_turn(s, h, world, monkeypatch)
        mid = prompts(world.fake)[0]["id"]
        world.fake.mute = True
        world.fake.interrupt(h.session_id)
        assert until(lambda: "session.execution.interrupted"
                     in world.fake.kinds(h.session_id))
        world.fake.mute = False
        world.fake.drop_clients()
        person = events.get(timeout=5)          # held while the post was out
        assert opener(person) is None
        ended = events.get(timeout=5)
        # Ended from the reading, whose idle message doesn't say whose interrupt it was.
        assert (ended.turn_id, ended.outcome) == (person.turn_id, "error")
        started = d.wait_started(5)
        assert isinstance(started, Started) and started.turn_id == mid
        world.fake.auto = True
        world.fake.release()
        assert d.wait_ended(5).outcome == "answer"
    finally:
        handler.close()


# -- a turn whose execution ended is ended first, and only then is mail posted ----------

REMINDER = "reminder: answer your mail"


def _walk(s, mail: list):
    """A stop handler that, like comms, answers with a reminder once at the end of any
    turn but the mail's own (its id first in `mail`, once known), since the mail is
    owed from the moment it was handed in; the turns it was asked for are recorded."""
    asked = []

    def on_stop(facts):
        asked.append(facts.turn_id)
        if mail and facts.turn_id != mail[0] and asked.count(facts.turn_id) == 1:
            return REMINDER
        return None

    return s.handle_stops(on_stop), asked


def _ends(events, count: int) -> list:
    from moxi_turns.results import TurnEnded

    found = []
    deadline = time.monotonic() + PROC_WAIT_S
    while len(found) < count and time.monotonic() < deadline:
        event = events.get(timeout=max(0.01, deadline - time.monotonic()))
        if isinstance(event, TurnEnded):
            found.append((event.turn_id, event.outcome))
    return found


@pytest.mark.parametrize("by", ["stream", "reconcile"])
def test_an_esc_with_mail_on_its_way_ends_the_typed_turn_aborted_with_no_reminder(
        host2, monkeypatch, by):
    s, h, world = host2(auto=False)
    sid = h.session_id
    events = watching(s)
    mail: list = []
    handler, asked = _walk(s, mail)
    try:
        d = mail_in_turn(s, h, world, monkeypatch)
        mid = prompts(world.fake)[0]["id"]
        mail.append(mid)
        if by == "reconcile":
            world.fake.mute = True
        world.fake.interrupt(sid)                   # Esc: the mail stays in the inbox
        if by == "reconcile":
            assert until(lambda: "session.execution.interrupted"
                         in world.fake.kinds(sid))
            world.fake.mute = False
            world.fake.drop_clients()
        started = d.wait_started(5)
        assert isinstance(started, Started) and started.turn_id == mid
        world.fake.release()
        assert d.wait_ended(5).outcome == "answer"
        [(person, first), (own, last)] = _ends(events, 2)
        # The reading's idle message carries `interrupted` and no reason: `error`.
        ended = "aborted" if by == "stream" else "error"
        assert (first, own, last) == (ended, mid, "answer") and person != mid
    finally:
        handler.close()
    assert asked == [mid]                           # never for the typed turn
    assert [p["text"] for p in prompts(world.fake)] == ["mail", "mail"]
    assert ran(world.fake, sid, mid) == 1
    assert not s.facts().turn_open


def test_an_ordinary_end_with_mail_on_its_way_ends_the_typed_turn_with_no_reminder(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    sid = h.session_id
    events = watching(s)
    mail: list = []
    handler, asked = _walk(s, mail)
    try:
        world.fake.fault(PROMPT, "hold")
        real = h.http.request
        typed = []

        def request(method, path, body=None, timeout=None):
            if method == "POST" and path.endswith("/prompt") and not typed:
                typed.append(world.fake.type_prompt(sid, "long answer"))
                assert until(lambda: s.facts().turn_open)
            return real(method, path, body, timeout)

        monkeypatch.setattr(h.http, "request", request)
        d = s.deliver("mail")
        assert world.fake.holding.wait(5)           # the mail is on its way
        with h._lock:
            mail.append(h._post.mid)
        world.fake.release()                        # the typed turn ends by itself
        [(person, outcome)] = _ends(events, 1)
        assert outcome == "answer" and person != mail[0]
        world.fake.let_go()
        started = d.wait_started(5)
        assert isinstance(started, Started) and started.turn_id == mail[0]
        world.fake.release()
        assert d.wait_ended(5).outcome == "answer"
    finally:
        handler.close()
    assert asked == [mail[0]]                       # never for the typed turn
    # The sweep after the end may find the mail waiting and post it again once.
    assert {p["text"] for p in prompts(world.fake)} == {"mail"}
    assert ran(world.fake, sid, mail[0]) == 1


def test_a_turn_ended_with_no_mail_on_its_way_gets_the_reminder_once_there(host2):
    s, h, world = host2(auto=False)
    events = watching(s)
    mail = ["msg_none"]
    handler, asked = _walk(s, mail)
    try:
        world.fake.type_prompt(h.session_id, "typed")
        assert until(lambda: s.facts().turn_open)
        world.fake.auto = True
        world.fake.release()
        [(person, outcome)] = _ends(events, 1)
    finally:
        handler.close()
    assert asked == [person, person]                # the reminder held it once
    assert [p["text"] for p in prompts(world.fake)] == [REMINDER]
    assert outcome == "answer"


# -- a subagent the stream missed, the shells of the session, the host's stop -------------

def test_a_subagent_started_while_the_stream_was_cut_has_its_ask_answered(host2):
    s, h, world = host2(asks="reject")
    world.fake.sessions_limit = 1               # every page of children is read
    world.fake.mute = True
    first = world.fake.child(h.session_id)
    second = world.fake.child(h.session_id)
    grandchild = world.fake.child(second)
    asked = [world.fake.ask(first), world.fake.ask(grandchild)]
    time.sleep(0.2)
    assert world.fake.settled == []
    world.fake.mute = False
    world.fake.drop_clients()
    assert sorted(a[1] for a in until(lambda: len(world.fake.settled) == 2
                                      and world.fake.settled)) == sorted(asked)
    assert h.owns_session(grandchild)


def test_the_shells_are_the_sessions_own_and_not_those_left_by_new(host2, monkeypatch):
    s, h, world = host2()
    h.window = Window()
    old = h.session_id
    left = world.fake.shell(old)                # still running when the person moves
    new = world.fake.make_session()["id"]       # `/new`
    assert until(lambda: h.session_id == new)
    assert until(lambda: left in h._old_shells)
    own = world.fake.shell(new)
    read = []
    real = h.http.json

    def json_(method, path, body=None, timeout=None):
        read.append(path)
        return real(method, path, body, timeout)

    monkeypatch.setattr(h.http, "json", json_)
    agents = h.agents()
    assert agents.complete
    assert [a.id for a in agents.entries if a.kind == "shell"] == [own]
    [shells] = [p for p in read if p.startswith("/api/shell")]
    assert shells == "/api/shell?location%5Bdirectory%5D=" + quote(
        fake_opencode_2.WORK_DIR, safe="")


def test_the_host_stopping_waits_at_most_its_two_seconds_for_a_sweep_under_way(
        host2, monkeypatch):
    s, h, world = host2(auto=False)
    mail_in_turn(s, h, world, monkeypatch)
    world.fake.fault(INBOX, "hold")             # the sweep after Esc waits
    world.fake.interrupt(h.session_id)
    assert world.fake.holding.wait(5)
    began = time.monotonic()
    try:
        h.close()
        took = time.monotonic() - began
    finally:
        world.fake.let_go()
    assert took < opencode.CLOSE_WAIT + 1.5, took


@pytest.mark.parametrize("fault", [INBOX, DELETE])
def test_a_start_whose_inbox_cant_be_read_or_cleaned_opens_no_session(turns_env, tmp_path,
                                                                    fault):
    world = World2()
    world.broken.add(fault)
    seed = FakeOpenCode2(store=world.store)
    sid = seed.make_session()["id"]
    left = mint_marked_id()
    world.store[sid]["inbox"].append(seed._item(sid, left, "user", "queue", "old mail"))
    h = harness2(tmp_path, world, resume=sid)
    with pytest.raises(opencode.OpenCodeOffline):
        opencode._run(h)
    assert not h.started.is_set() and h.window is None
    assert left not in [m["id"] for m in world.store[sid]["messages"]]


def test_an_empty_page_of_messages_is_the_sessions_beginning(tmp_path):
    # 2.7.0 gives a `next` on a short session's first page; the page behind it is
    # empty, and an id not found by then is shown to be absent, whatever cursor it gives.
    pages = [{"data": [{"id": "msg_b", "type": "user", "time": {"created": 2}}],
              "cursor": {"next": "c1"}},
             {"data": [], "cursor": {"next": "c2"}}]
    asked = []

    class Pages:
        def json(self, method, path, body=None, timeout=None):
            asked.append(path)
            return 200, pages[len(asked) - 1]

    h = harness2(tmp_path, World2())
    h._pick_wire("/x/opencode")
    messages, shown = h._messages_2(Pages(), "ses_1", want=("msg_a",), since=1)
    assert shown and [m["id"] for m in messages] == ["msg_b"] and len(asked) == 2
