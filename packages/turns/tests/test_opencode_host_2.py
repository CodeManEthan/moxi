"""turns' OpenCode host on OpenCode 2, on the stand-in server (`fake_opencode_2`)."""

from __future__ import annotations

import itertools
import time

import pytest

from fake_opencode_2 import FakeOpenCode2, openapi
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import opencode
from moxi_turns.opencode_server import Http
from moxi_turns.opencode_wire import check_openapi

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

    def stop(self, grace=0):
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
        self.argvs: list = []

    def factory(self, binary, *, env, cwd, on_line=None, argv=None):
        self.argvs.append(argv)
        return InProc2(self, env, argv)

    @property
    def fake(self) -> FakeOpenCode2:
        return self.servers[-1].fake


def harness2(tmp_path, world, *, version="opencode v2.7.0", **kw):
    return opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                    server_factory=world.factory,
                                    backoff_factory=lambda: itertools.repeat(0.05),
                                    version=lambda _binary: version, **kw)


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
