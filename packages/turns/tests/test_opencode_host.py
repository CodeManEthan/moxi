"""The OpenCode host (experimental) on a fake server: options laid on unread, posting
only into an idle session, the tie by the reply's parent, outcomes, and supervision."""

from __future__ import annotations

import itertools
import json
import logging
import os
import stat
import sys
import threading
import time

import pytest

import fake_opencode
from fake_opencode import DROP_ADMITTED, DROP_UNADMITTED, FakeOpenCode
from moxi_dev.testing import PROC_WAIT_S, console_script
from moxi_turns import opencode, opencode_plugin, opencode_server
from moxi_turns.client import TurnsError
from moxi_turns.results import (Agent, Ended, Failed, Lost, Ran, Refused, Started,
                                TurnEnded)
from conftest import bare, end_endpoint, opener


def until(pred, timeout=PROC_WAIT_S):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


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


class InProc:
    """A `Server` stand-in: one in-process fake per start, sharing the world's store."""

    def __init__(self, world, env, cwd):
        self.world, self.env, self.cwd = world, env, cwd
        self.fake: FakeOpenCode | None = None
        self.dead = False

    def start(self):
        self.fake = FakeOpenCode(password=self.env["OPENCODE_SERVER_PASSWORD"],
                                 store=self.world.store, auto=self.world.auto)
        self.fake.create_gate = self.world.create_gate
        self.fake.start()
        self.world.servers.append(self)
        self.world.configs.append(json.loads(self.env["OPENCODE_CONFIG_CONTENT"]))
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


class World:
    def __init__(self, tmp):
        self.store = tmp / "sessions.json"
        self.servers: list[InProc] = []
        self.configs: list[dict] = []
        self.auto = True
        self.made = 0
        #: Handed to each fake: set, its `POST /session` answers only once it is set.
        self.create_gate: threading.Event | None = None

    def factory(self, binary, *, env, cwd, on_line=None):
        self.made += 1
        return InProc(self, env, cwd)

    @property
    def fake(self) -> FakeOpenCode:
        return self.servers[-1].fake

    def posts(self):
        return [b for m, p, b in self.fake.requests if p.endswith("/prompt_async")]


@pytest.fixture
def host(turns_env, tmp_path):
    made = []
    world = World(tmp_path)

    def make(*, auto=True, **kw):
        world.auto = auto
        h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                     server_factory=world.factory,
                                     backoff_factory=lambda: itertools.repeat(0.05),
                                     version=lambda _binary: "1.19.6", **kw)
        s = opencode._run(h)
        made.append(h)
        return s, h, world

    yield make
    for h in made:
        end_endpoint(h.endpoint)


# -- options: laid on unread, a key turns owns refused -------------------------------------

@pytest.mark.parametrize("options,error", [
    ({"instructions": ["x.md"]}, ValueError),
    ({"model": object()}, ValueError),
    (["model"], TypeError),
])
def test_bad_options_are_refused_before_anything_starts(tmp_path, options, error):
    world = World(tmp_path)
    with pytest.raises(error):
        opencode.OpenCodeHarness(tmp_path, options=options, server_factory=world.factory)
    assert world.made == 0


@pytest.mark.parametrize("name", sorted(opencode.OWNED_ENV))
def test_env_may_not_name_the_variables_the_host_sets(tmp_path, name):
    with pytest.raises(ValueError, match=name):
        opencode.OpenCodeHarness(tmp_path, env={name: "x"})


def test_inherited_copies_of_the_hosts_variables_are_dropped(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"model": "stale/one"}')
    h = opencode.OpenCodeHarness(tmp_path, env={"EXTRA": "1"})
    assert "OPENCODE_CONFIG_CONTENT" not in h.env and h.env["EXTRA"] == "1"


def test_options_are_laid_unread_with_turns_instructions_at_every_server_start(
        host, tmp_path):
    options = {"model": "prov/free-one", "small_model": "prov/free-one",
               "permission": {"external_directory": "allow", "doom_loop": "deny"},
               "future_key": {"nested": [1, 2]}}
    extra = [str(tmp_path / "one.md"), str(tmp_path / "two.md")]
    s, h, world = host(instructions="Layer one text.", instruction_files=extra,
                       options=options)
    path = h.instructions_path
    assert path.parent == h.endpoint.dir
    assert path.read_text() == "Layer one text."
    if sys.platform != "win32":                  # mode bits mean nothing on Windows
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert world.configs == [{**options, "instructions": [str(path), *extra]}]
    world.servers[-1].kill()
    assert until(lambda: len(world.configs) == 2 and h._ready)
    assert world.configs[1] == world.configs[0]
    assert h.server.env["OPENCODE_SERVER_PASSWORD"] == h.password
    h.endpoint.stop("done")
    assert not path.exists() and not h.endpoint.dir.exists()


def test_no_instructions_lays_the_options_alone(host):
    s, h, world = host(options={"model": "prov/m"})
    assert world.configs == [{"model": "prov/m"}]
    assert h.instructions_path is None


# -- the session ---------------------------------------------------------------------------

def _slow_first_session(monkeypatch, world_of):
    """Every request but the session's counts unanswered after 0.3 s; the session's is
    answered once the test sets the gate it returns."""
    monkeypatch.setattr(opencode_server, "REQUEST_TIMEOUT", 0.3)
    monkeypatch.setattr(opencode_server, "FIRST_START_SAY_S", 0.2, raising=False)
    gate = threading.Event()
    world_of.create_gate = gate
    return gate


def test_the_first_session_is_waited_for_past_the_request_bound_and_said(
        turns_env, tmp_path, monkeypatch, capsys):
    world = World(tmp_path)
    gate = _slow_first_session(monkeypatch, world)
    threading.Timer(1.0, gate.set).start()
    h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                 server_factory=world.factory,
                                 backoff_factory=lambda: itertools.repeat(0.05),
                                 version=lambda _binary: "1.19.6")
    try:
        s = opencode._run(h)
        assert s.session_id == h.session_id and world.made == 1
        assert h.http.timeout == 0.3, "the other requests keep their bound"
    finally:
        end_endpoint(h.endpoint)
    said = capsys.readouterr().err
    assert said.count("Waiting for OpenCode to make its first session") == 1
    assert "up to 15 minutes" in said


def test_a_server_that_ends_while_its_first_session_is_awaited_fails_the_launch(
        turns_env, tmp_path, monkeypatch):
    world = World(tmp_path)
    gate = _slow_first_session(monkeypatch, world)
    h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                 server_factory=world.factory,
                                 backoff_factory=lambda: itertools.repeat(0.05),
                                 version=lambda _binary: "1.19.6")
    threading.Timer(1.0, lambda: world.servers[-1].kill()).start()
    try:
        with pytest.raises(opencode.OpenCodeOffline,
                           match="the opencode server ended before it answered"):
            opencode._run(h)
    finally:
        gate.set()
        h.close()


def test_the_session_answer_says_neither_window_nor_guards(host):
    s, h, world = host()
    answer = h.endpoint.session()
    assert "window" not in answer and "guards" not in answer
    s.refresh()
    assert (s.window, s.guards) == (None, None)


def test_the_host_is_an_endpoint_that_can_start_and_compact(host):
    s, h, world = host()
    assert s.harness == "opencode"
    assert s.capabilities == frozenset({
        "agents",
        "clear",
        "compact",
        "deliver",
        "environ",
        "keep",
        "only-if-idle",
        "stop-handler",
    })
    assert s.session_id == h.session_id and h.session_id.startswith("ses_")
    for call, lacking in ((lambda: s.steer("x"), "steer"),
                          (lambda: s.command("clear", stop_shells=True), "stop-shells"),
                          (lambda: s.command("compact", stop_shells=True), "stop-shells")):
        with pytest.raises(TurnsError) as caught:
            call()
        assert caught.value.code == 1002
        assert lacking in str(caught.value)


def test_a_start_posts_under_a_minted_id_and_the_reply_ties_it(host):
    s, h, world = host()
    d = s.deliver("hello", only_if_idle=True)
    started = d.wait_started(5)
    assert isinstance(started, Started)
    [post] = world.posts()
    assert post["parts"] == [{"type": "text", "text": "hello"}]
    assert post["messageID"].startswith("msg_")
    assert started.turn_id == post["messageID"]
    assert bare(d.wait_ended(5)) == Ended(post["messageID"], "answer")
    assert s.facts().turn_number == 1 and not s.facts().turn_open


def test_a_deliver_during_a_turn_goes_in_at_its_end_and_two_are_two_turns(host):
    s, h, world = host(auto=False)
    world.fake.type(h.session_id)
    assert until(lambda: s.facts().turn_open)
    a, b = s.deliver("one"), s.deliver("two")
    time.sleep(0.2)
    assert world.posts() == []
    world.fake.finish(h.session_id)
    assert isinstance(a.wait_started(5), Started)
    world.fake.finish(h.session_id)
    assert isinstance(b.wait_started(5), Started)
    world.fake.finish(h.session_id)
    assert b.wait_ended(5).outcome == "answer"
    assert [p["parts"][0]["text"] for p in world.posts()] == ["one", "two"]


def test_a_start_meets_a_busy_status_at_the_post_and_refuses(host):
    s, h, world = host()
    busy = (200, json.dumps({h.session_id: {"type": "busy"}}))
    world.fake.status_answers += [busy, busy]    # the start's live facts, then the post
    assert bare(s.deliver("x", only_if_idle=True).wait_started(5)) == Refused("busy-turn")
    assert world.posts() == []


def test_a_deliver_meets_a_busy_status_and_waits_for_the_idle(host):
    s, h, world = host()
    world.fake.status_answers.append((200, json.dumps({h.session_id: {"type": "busy"}})))
    d = s.deliver("x")
    assert isinstance(d.wait_started(5), Started)
    assert len(world.posts()) == 1


def test_the_persons_turn_is_reported_with_no_delivery(host):
    s, h, world = host(auto=False)
    events = watching(s)
    world.fake.type(h.session_id)
    started = events.get(timeout=5)
    assert opener(started) is None
    world.fake.finish(h.session_id)
    ended = events.get(timeout=5)
    assert (ended.turn_id, ended.outcome) == (started.turn_id, "answer")


@pytest.mark.parametrize("end,outcome", [("abort", "aborted"), ("error", "error")])
def test_esc_and_an_error_are_outcomes(host, end, outcome):
    s, h, world = host(auto=False)
    d = s.deliver("x", only_if_idle=True)
    assert isinstance(d.wait_started(5), Started)
    getattr(world.fake, end)(h.session_id)
    assert d.wait_ended(5).outcome == outcome


@pytest.mark.parametrize("finish,outcome", [
    ("content-filter", "refusal"), ("error", "error"), ("length", "answer"),
    ("other", "answer"), ("stop", "answer")])
def test_a_reply_with_no_error_reads_its_finish(host, finish, outcome):
    s, h, world = host(auto=False)
    d = s.deliver("x", only_if_idle=True)
    assert isinstance(d.wait_started(5), Started)
    world.fake.finish(h.session_id, finish=finish)
    assert d.wait_ended(5).outcome == outcome


def test_a_finished_replys_late_update_opens_no_turn(host):
    s, h, world = host()
    assert s.deliver("x", only_if_idle=True).wait_ended(5).outcome == "answer"
    msgs = world.fake.control("sessions", {})["sessions"][h.session_id]["messages"]
    reply = next(m for m in msgs if m["role"] == "assistant")
    h.on_event({"type": "message.updated",
                "properties": {"sessionID": h.session_id, "info": reply}})
    assert not s.facts().turn_open
    assert s.deliver("y", only_if_idle=True).wait_ended(5).outcome == "answer"


def test_a_user_message_sent_again_in_its_turn_gives_no_later_turn_its_id(host):
    # The live server sends a turn's user message again mid-turn (a `summary` update).
    s, h, world = host(auto=False)
    events = watching(s)
    d = s.deliver("x", only_if_idle=True)
    first = d.wait_started(5)
    assert isinstance(first, Started)
    msgs = world.fake.control("sessions", {})["sessions"][h.session_id]["messages"]
    user = next(m for m in msgs if m["role"] == "user")
    h.on_event({"type": "message.updated",
                "properties": {"sessionID": h.session_id, "info": dict(user, summary={})}})
    world.fake.finish(h.session_id)
    assert bare(d.wait_ended(5)) == Ended(first.turn_id, "answer")
    while not isinstance(events.get(timeout=5), TurnEnded):
        pass
    # A loop that opens with no new user message seen (a cut stream, say).
    h.on_event({"type": "session.status",
                "properties": {"sessionID": h.session_id, "status": {"type": "busy"}}})
    started = events.get(timeout=5)
    assert opener(started) is None and started.turn_id != first.turn_id


def test_a_user_message_the_reconcile_found_sent_again_gives_no_later_turn_its_id(host):
    # The stream is cut after the post, so the reconcile finds the post's user message in
    # the session's messages and opens the busy turn under a minted id.
    s, h, world = host(auto=False)
    events = watching(s)
    with world.fake.lock:
        world.fake.stalled = True
    d = s.deliver("x", only_if_idle=True)
    assert until(lambda: len(world.posts()) == 1)
    mid = world.posts()[0]["messageID"]
    with world.fake.lock:
        world.fake.stalled = False
    world.fake.close_streams()
    first = d.wait_started(5)
    assert isinstance(first, Started) and first.turn_id != mid
    msgs = world.fake.control("sessions", {})["sessions"][h.session_id]["messages"]
    user = next(m for m in msgs if m["role"] == "user")
    h.on_event({"type": "message.updated",
                "properties": {"sessionID": h.session_id, "info": dict(user, summary={})}})
    world.fake.finish(h.session_id)
    assert bare(d.wait_ended(5)) == Ended(first.turn_id, "answer")
    while not isinstance(events.get(timeout=5), TurnEnded):
        pass
    h.on_event({"type": "session.status",
                "properties": {"sessionID": h.session_id, "status": {"type": "busy"}}})
    started = events.get(timeout=5)
    assert opener(started) is None and started.turn_id != mid


def test_a_compaction_is_ready_compact(host):
    s, h, world = host()
    events = watching(s)
    world.fake.compacted(h.session_id)
    ev = events.get(timeout=5)
    assert (ev.source, ev.session_id) == ("compact", h.session_id)


def _compacting(host, **kw):
    s, h, world = host(env={"MOXI_TURNS_COMMANDS": "compact"}, **kw)
    return s, h, world


def summaries(world):
    return [b for m, p, b in world.fake.requests if p.endswith("/summarize")]


@pytest.mark.parametrize("windowed", [False, True])
def test_compact_posts_summarize_with_the_last_replys_model_and_settles_at_ready(
        host, monkeypatch, windowed):
    s, h, world = _compacting(host)
    window = object() if windowed else None
    monkeypatch.setattr(h, "window", window)
    sid = h.session_id
    d = s.deliver("hello", only_if_idle=True)
    d.wait_ended(5)
    events = watching(s)
    assert s.command("compact", timeout_s=10) == Ran(None)
    assert summaries(world) == [{"providerID": fake_opencode.PROVIDER,
                                 "modelID": fake_opencode.MODEL}]
    seen = []
    until(lambda: seen.extend(_drain(events)) or any(
        getattr(e, "source", None) == "compact" for e in seen))
    assert [e.source for e in seen if type(e).__name__ == "Ready"] == ["compact"]
    assert s.facts().session_id == sid and h.window is window
    assert s.deliver("after compact", only_if_idle=True).wait_ended(5).outcome == "answer"


def _drain(q):
    import queue

    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def test_compact_with_no_reply_yet_uses_the_launchs_model_option(host):
    s, h, world = _compacting(host, options={"model": "prov/some-model"})
    assert s.command("compact", timeout_s=10) == Ran(None)
    assert summaries(world) == [{"providerID": "prov", "modelID": "some-model"}]


def test_compact_with_no_model_known_fails_and_posts_nothing(host):
    s, h, world = _compacting(host)
    assert s.command("compact", timeout_s=10) == Failed("no model known yet")
    assert summaries(world) == []


def test_compact_on_a_server_without_the_route_refuses_unsupported(host):
    s, h, world = _compacting(host, options={"model": "prov/m"})
    world.fake.summarize_route = False         # its answer: the web page, a 200
    assert s.command("compact", timeout_s=10) == Refused("unsupported")
    # The slot is free again; the rate still counts the accepted command.
    assert s.command("compact", timeout_s=10) == Refused("rate")
    assert not h.endpoint.is_gone


def test_compact_on_an_older_server_without_the_route_refuses_unsupported(host):
    from fake_opencode import PLAIN_404

    s, h, world = _compacting(host, options={"model": "prov/m"})
    world.fake.summarize_route = False
    world.fake.missing_route_answer = PLAIN_404
    assert s.command("compact", timeout_s=10) == Refused("unsupported")
    assert not h.endpoint.is_gone


def test_compact_on_a_session_gone_from_the_server_fails_and_ends_the_endpoint(host):
    s, h, world = _compacting(host, options={"model": "prov/m"})
    # The session went between the checks and the post (OpenCode's own answer for it).
    world.fake.summarize_answers.append((404, {"name": "NotFoundError", "data": {
        "message": f"Session not found: {h.session_id}"}}))
    result = s.command("compact", timeout_s=10)
    assert isinstance(result, Failed)
    assert "404" in result.reason and "session is gone" in result.reason
    assert "NotFoundError" in result.reason
    assert until(lambda: h.endpoint.is_gone)


def test_compact_the_server_turns_down_fails_with_its_answer(host):
    s, h, world = _compacting(host, options={"model": "prov/m"})
    world.fake.summarize_answers.append((400, {"name": "BadRequest"}))
    result = s.command("compact", timeout_s=10)
    assert isinstance(result, Failed) and "400" in result.reason
    assert "BadRequest" in result.reason


def test_compact_meets_a_busy_status_at_the_post_and_refuses(host):
    from moxi_turns.harness import Live

    s, h, world = _compacting(host, options={"model": "prov/m"})
    h.live = lambda: Live(0, draft=False)      # so the one status answer meets the re-check
    world.fake.status_answers.append((200, json.dumps({h.session_id: {"type": "busy"}})))
    assert s.command("compact", timeout_s=10) == Refused("busy-turn")
    assert summaries(world) == []


def test_compact_needs_consent_and_an_idle_session(host):
    s, h, world = host(auto=False, options={"model": "prov/m"})
    assert s.command("compact") == Refused("not-allowed")
    s, h, world = _compacting(host, auto=False, options={"model": "prov/m"})
    world.fake.type(h.session_id)
    assert until(lambda: s.facts().turn_open)
    assert s.command("compact") == Refused("busy-turn")
    assert summaries(world) == []


def test_the_start_context_goes_before_the_first_post_once_and_a_compacts_with_no_reply(
        host, monkeypatch):
    from moxi_turns.endpoint import Endpoint
    ready = Endpoint.ready
    monkeypatch.setattr(Endpoint, "ready",
                        lambda self, source, *a, **kw: ready(self, source, *a, **kw)
                        or f"ctx-{source}")
    s, h, world = host()
    assert isinstance(s.deliver("hello").wait_ended(5), Ended)
    assert isinstance(s.deliver("two").wait_ended(5), Ended)
    assert until(lambda: len(world.posts()) == 2)
    assert [p["parts"][0]["text"] for p in world.posts()] == ["ctx-startup\n\nhello", "two"]
    events = watching(s)
    world.fake.compacted(h.session_id)
    assert events.get(timeout=5).source == "compact"
    assert until(lambda: len(world.posts()) == 3)
    note = world.posts()[2]
    assert note["noReply"] is True
    assert note["parts"] == [{"type": "text", "text": "ctx-compact", "synthetic": True}]
    assert isinstance(s.deliver("three").wait_ended(5), Ended)
    assert world.posts()[3]["parts"][0]["text"] == "three"
    turns_seen = [e for e in _drain(events) if isinstance(e, TurnEnded)]
    assert note["messageID"] not in [e.turn_id for e in turns_seen]


def test_a_start_context_whose_delivery_is_refused_waits_for_the_next(host, monkeypatch):
    from moxi_turns.endpoint import Endpoint
    ready = Endpoint.ready
    monkeypatch.setattr(Endpoint, "ready",
                        lambda self, source, *a, **kw: ready(self, source, *a, **kw)
                        or f"ctx-{source}")
    s, h, world = host(auto=False)
    world.fake.type(h.session_id)
    assert until(lambda: s.facts().turn_open)
    assert bare(s.deliver("x", only_if_idle=True).wait_started(5)) == Refused("busy-turn")
    assert world.posts() == []
    world.fake.finish(h.session_id)
    assert until(lambda: not s.facts().turn_open)
    assert isinstance(s.deliver("y").wait_started(5), Started)
    assert [p["parts"][0]["text"] for p in world.posts()] == ["ctx-startup\n\ny"]


def test_a_delivery_handed_during_startup_ready_waits_for_its_context(
        turns_env, tmp_path, monkeypatch):
    import queue
    import threading

    from moxi_turns.endpoint import Endpoint

    ready = Endpoint.ready
    in_ready, release = queue.Queue(), queue.Queue()

    def held_ready(self, source, *args, **kwargs):
        context = ready(self, source, *args, **kwargs)
        if source == "startup":
            in_ready.put(None)
            release.get(timeout=PROC_WAIT_S)
            return "ctx-startup"
        return context

    monkeypatch.setattr(Endpoint, "ready", held_ready)
    world = World(tmp_path)
    h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                 server_factory=world.factory,
                                 backoff_factory=lambda: itertools.repeat(0.05),
                                 version=lambda _binary: "1.19.6")
    endpoint = Endpoint(h, env=h.env).open()
    starter = threading.Thread(target=h.start, daemon=True)
    try:
        starter.start()
        in_ready.get(timeout=PROC_WAIT_S)
        session = opencode.turns_client.find(session_id=h.session_id)
        assert session is not None
        delivery = session.deliver("hello")
        with pytest.raises(TimeoutError):
            delivery.wait_started(0.2)
        assert world.posts() == []
        release.put(None)
        starter.join(PROC_WAIT_S)
        assert not starter.is_alive()
        assert isinstance(delivery.wait_ended(PROC_WAIT_S), Ended)
        assert [p["parts"][0]["text"] for p in world.posts()] == [
            "ctx-startup\n\nhello"]
    finally:
        release.put(None)
        starter.join(PROC_WAIT_S)
        end_endpoint(endpoint)


def test_running_child_sessions_are_subagents(host):
    s, h, world = host()
    child = world.fake.create_session(parent=h.session_id)["id"]
    assert s.facts().agents == 0 and s.facts().draft is False
    world.fake.set_status(child, "busy")
    assert s.facts().agents == 1
    d = s.deliver("x", only_if_idle=True, refuse_agents=True)
    assert bare(d.wait_started(5)) == Refused("busy-agents")


def test_a_delivery_left_unposted_puts_the_old_code_line_back(host, monkeypatch):
    """The OpenCode host knows whether the delivery its prompt answer rode was posted: one
    refused puts the old-code line back, and the next one posted carries it."""
    from moxi_turns import code as turns_code
    from moxi_turns import old_code as turns_old_code

    class Old:
        def __init__(self, harness, env, *, plugin_file=None):
            pass

        def look(self):
            return {"state": "old", "packages": ["turns"], "since": 1.0, "why": None}

        def close(self):
            pass

    monkeypatch.setattr(turns_code, "Held", Old)
    monkeypatch.setattr(turns_old_code, "harness_above", lambda pid, env, view=None: None)
    monkeypatch.setenv(turns_old_code.OLD_CODE_LINE_ENV, "restart now")
    s, h, world = host()
    child = world.fake.create_session(parent=h.session_id)["id"]
    world.fake.set_status(child, "busy")
    refused = s.deliver("x", only_if_idle=True, refuse_agents=True)
    assert bare(refused.wait_started(5)) == Refused("busy-agents")
    assert until(lambda: h.endpoint._old_code.owed())
    assert h.endpoint.session()["code"]["asked"] == []
    world.fake.set_status(child, "idle")
    posted = s.deliver("hello")
    assert isinstance(posted.wait_started(PROC_WAIT_S), Started)
    assert until(lambda: world.posts())
    assert world.posts()[-1]["parts"][0]["text"].endswith("restart now\n\nhello")
    assert until(lambda: len(h.endpoint.session()["code"]["asked"]) == 1)


def test_child_sessions_are_listed_as_agents_with_no_final_notice(host):
    s, h, world = host()
    first = s.agents()
    assert first.complete and first.entries == ()
    one = world.fake.create_session("look around", parent=h.session_id)["id"]
    two = world.fake.create_session("retry me", parent=h.session_id)["id"]
    world.fake.create_session("someone else's")              # not a child: not listed
    world.fake.set_status(one, "busy")
    world.fake.set_status(two, "retry")
    a = s.agents()
    assert a.complete
    assert sorted(a.entries, key=lambda e: e.description) == [
        Agent(one, "subagent", "running", None, "look around"),
        Agent(two, "subagent", "running", None, "retry me")]
    world.fake.set_status(two, "idle")
    a = s.agents()
    assert {e.id: e.state for e in a.entries} == {one: "running", two: "idle"}
    assert a.busy() == 1 and s.facts().agents == 1
    # OpenCode gives no final notice: an idle child reads idle, never done.
    world.fake.set_status(one, "idle")
    assert all(e.final is None and e.state == "idle" for e in s.agents().entries)
    assert s.facts().agents == 0


def test_a_child_list_that_cannot_be_read_is_not_complete(host):
    s, h, world = host()
    child = world.fake.create_session("c", parent=h.session_id)["id"]
    world.fake.set_status(child, "busy")
    h.http.json = lambda *a, **k: (500, {"name": "Broken"})
    a = s.agents()
    assert a.complete is False and a.busy() is None
    assert s.facts().agents is None


# -- resume and fork -----------------------------------------------------------------------

def _routes(world):
    return [(m, p) for m, p, _ in world.fake.requests]


def test_resume_loads_the_named_session_and_creates_none(host):
    s, h, world = host()
    sid = h.session_id
    assert s.deliver("hello", only_if_idle=True).wait_ended(5).outcome == "answer"
    end_endpoint(h.endpoint)
    again, h2, _ = host(resume=sid)
    assert h2.session_id == again.session_id == sid
    assert ("GET", f"/session/{sid}") in _routes(world)
    assert ("POST", "/session") not in _routes(world)
    assert [m["info"]["role"] for m in world.fake.sessions[sid]["messages"]] == [
        "user", "assistant"]


def test_fork_hosts_a_new_copy_and_a_restart_reloads_the_copy(host):
    s, h, world = host()
    source = h.session_id
    assert s.deliver("hello", only_if_idle=True).wait_ended(5).outcome == "answer"
    end_endpoint(h.endpoint)
    forked, h2, _ = host(fork=source)
    copy = h2.session_id
    assert copy != source and forked.session_id == copy
    assert world.fake.sessions[copy]["forked_from"] == source
    assert len(world.fake.sessions[copy]["messages"]) == 2
    world.servers[-1].kill()
    assert until(lambda: len(world.servers) == 3 and h2.is_ready)
    assert h2.session_id == copy
    assert ("POST", f"/session/{copy}/fork") not in _routes(world)
    assert forked.deliver("again", only_if_idle=True).wait_ended(5).outcome == "answer"


@pytest.mark.parametrize("flag", ["resume", "fork"])
def test_a_session_the_server_does_not_have_fails_the_launch(host, flag):
    with pytest.raises(opencode.OpenCodeOffline, match="no such session"):
        host(**{flag: "ses_missing"})


@pytest.mark.parametrize("kwargs,words", [
    ({"resume": "ses_a", "fork": "ses_b"}, "not both"),
    ({"resume": " "}, "resume names a session id"),
    ({"fork": ""}, "fork names a session id"),
    ({"asks": "always"}, "asks is one of once, reject"),
])
def test_a_bad_session_or_ask_choice_is_refused_before_anything_starts(tmp_path, kwargs,
                                                                       words):
    world = World(tmp_path)
    with pytest.raises(ValueError, match=words):
        opencode.OpenCodeHarness(tmp_path, server_factory=world.factory, **kwargs)
    assert world.made == 0


# -- permission asks -----------------------------------------------------------------------

def _settled(world, count):
    return until(lambda: len(world.fake.answers) >= count)


def _logged(caplog, lines):
    """Whether every line is in the log by the bound. The host logs an answer after the
    server has taken it, so a line can land after `_settled` returns: wait for it inside
    the `caplog.at_level` block, which drops what is logged after it ends."""
    return until(lambda: all(line in caplog.text for line in lines))


@pytest.mark.parametrize("asks", opencode.ASK_ANSWERS)
def test_every_permission_ask_of_a_host_that_answers_is_answered_at_once_and_logged(
        host, caplog, asks):
    s, h, world = host(asks=asks)
    sid = h.session_id
    with caplog.at_level(logging.INFO, logger="moxi.turns.opencode"):
        asked = {world.fake.ask(sid, key, [f"{key}-pattern"]): key
                 for key in opencode.PERMISSION_KEYS}
        assert _settled(world, len(asked))
        assert _logged(caplog, [
            f"answered the ask {rid} of session {sid}, {key} ({key}-pattern): {asks}"
            for rid, key in asked.items()])
    assert sorted(world.fake.answers) == sorted((rid, asks) for rid in asked)
    assert world.fake.asks == {}


def test_a_child_sessions_ask_is_answered_and_another_sessions_is_not(host):
    s, h, world = host(asks="reject")
    stranger = world.fake.create_session()["id"]
    child = world.fake.create_session(parent=h.session_id)["id"]
    theirs = world.fake.ask(stranger, "bash")
    ours = world.fake.ask(child, "edit")
    assert _settled(world, 1)
    assert world.fake.answers == [(ours, "reject")]
    assert f"permission.asked/{theirs}" not in h._asks_done
    assert theirs in world.fake.asks


def test_a_question_of_a_host_that_answers_is_rejected(host, caplog):
    s, h, world = host(asks="once")
    with caplog.at_level(logging.INFO, logger="moxi.turns.opencode"):
        rid = world.fake.ask_question(h.session_id)
        assert _settled(world, 1)
        assert _logged(caplog, [
            f"answered the ask {rid} of session {h.session_id}, a question: reject"])
    assert world.fake.answers == [(rid, "reject")]


def test_a_host_that_answers_no_asks_leaves_them_open(host):
    s, h, world = host()
    rid = world.fake.ask(h.session_id, "bash")
    question = world.fake.ask_question(h.session_id)
    # A turn after the asks: the stream has carried them by the time it ends.
    assert s.deliver("hello", only_if_idle=True).wait_ended(5).outcome == "answer"
    assert world.fake.answers == [] and set(world.fake.asks) == {rid, question}
    assert h._asks_done == {}


def test_asks_the_stream_missed_are_answered_at_the_reconcile(host):
    s, h, world = host(asks="reject")
    rid = world.fake.ask(h.session_id, "bash", emit=False)
    question = world.fake.ask_question(h.session_id, emit=False)
    world.fake.close_streams()
    assert _settled(world, 2)
    assert sorted(world.fake.answers) == sorted([(rid, "reject"), (question, "reject")])


def test_an_ask_answered_by_the_stream_is_not_answered_again_at_the_reconcile(host):
    s, h, world = host(asks="reject")
    rid = world.fake.ask(h.session_id, "bash")
    assert _settled(world, 1)
    with world.fake.lock:
        # Listed again, as a server that kept it open would.
        world.fake.asks[rid] = ("permission.asked", {"id": rid,
                                                     "sessionID": h.session_id})
    world.fake.close_streams()
    assert until(lambda: len([r for m, r in _routes(world) if r == "/permission"]) >= 2)
    assert world.fake.answers == [(rid, "reject")]


def test_a_server_without_the_ask_routes_leaves_the_ask_and_says_so(host, caplog):
    s, h, world = host(asks="reject")
    world.fake.ask_routes = False
    with caplog.at_level(logging.WARNING, logger="moxi.turns.opencode"):
        rid = world.fake.ask(h.session_id, "bash")
        assert until(lambda: "is left waiting" in caplog.text)
    assert rid in caplog.text and world.fake.answers == []


# -- posts that fail -----------------------------------------------------------------------

def test_a_5xx_post_is_tried_again(host, monkeypatch):
    monkeypatch.setattr(opencode, "FLUSH_RETRY", 0.05)
    s, h, world = host()
    world.fake.post_answers.append((503, {"name": "Busy"}))
    d = s.deliver("x")
    assert d.wait_ended(5).outcome == "answer"
    assert len(world.posts()) == 2


def test_a_4xx_post_refuses_and_ends_the_endpoint(host):
    s, h, world = host()
    world.fake.post_answers.append((400, {"name": "BadRequest"}))
    # The server turned the text down, so it never ran: `unsupported`, settled before the
    # endpoint ends. The end runs on a thread of its own, so the wait can land after it:
    # while the ending endpoint still listens it answers every method with the `gone`
    # error, which a wait reads as `lost` (the socket protocol, "Refused"), and once it
    # has closed a wait finds nothing serving.
    got = bare(s.deliver("x", only_if_idle=True).wait_started(5))
    ending = (isinstance(got, Lost) and got.reason.startswith("gone: the endpoint is ending")
              and "400" in got.reason)
    assert got in (Refused("unsupported"), Lost("unanswered")) or ending, got
    assert until(lambda: h.endpoint.is_gone)
    assert "400" in h.endpoint._gone


def test_an_unanswered_post_that_was_admitted_settles_once(host):
    s, h, world = host()
    world.fake.post_answers.append(DROP_ADMITTED)
    d = s.deliver("x", only_if_idle=True)
    assert d.wait_ended(5).outcome == "answer"
    assert len(world.posts()) == 1


def test_an_unanswered_post_that_was_not_admitted_goes_in_again(host):
    s, h, world = host()
    world.fake.post_answers.append(DROP_UNADMITTED)
    d = s.deliver("x")
    assert d.wait_ended(5).outcome == "answer"
    msgs = world.fake.control("sessions", {})["sessions"][h.session_id]["messages"]
    assert sum(1 for m in msgs if m["role"] == "user") == 1


def test_an_idle_with_no_reply_to_the_post_releases_the_turn_and_reads_lost(host):
    s, h, world = host(auto=False)
    world.fake.reply_to_prompts = False
    events = watching(s)
    d = s.deliver("x")
    assert until(lambda: s.facts().turn_open)
    world.fake.go_idle(h.session_id)
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and lost.reason.startswith("untied")
    started, ended = events.get(timeout=5), events.get(timeout=5)
    assert opener(started) is None and ended.outcome == "error"
    assert not s.facts().turn_open


# -- supervision ---------------------------------------------------------------------------

def test_a_dead_server_ends_its_turn_error_and_comes_back_on_the_same_session(host):
    s, h, world = host(auto=False)
    d = s.deliver("x", only_if_idle=True)
    assert isinstance(d.wait_started(5), Started)
    sid = h.session_id
    world.servers[-1].kill()
    assert bare(d.wait_ended(5)) == Ended(d.wait_started(1).turn_id, "error")
    assert until(lambda: len(world.servers) == 2 and h._ready)
    assert h.session_id == sid
    world.auto = True
    world.fake.auto = True
    assert s.deliver("again", only_if_idle=True).wait_ended(5).outcome == "answer"


def test_a_restart_whose_version_read_fails_once_tries_again(turns_env, tmp_path):
    world = World(tmp_path)
    reads = []

    def version(_binary):
        reads.append(len(world.servers))
        return None if len(reads) == 2 else "1.19.6"

    h = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode",
                                 server_factory=world.factory,
                                 backoff_factory=lambda: itertools.repeat(0.05),
                                 version=version)
    s = opencode._run(h)
    try:
        world.servers[-1].kill()
        assert until(lambda: len(world.servers) == 2 and h._ready)
        assert len(reads) >= 3 and reads[1] == 1      # no server started on the unread one
        assert not h.endpoint.is_gone
        assert s.deliver("again", only_if_idle=True).wait_ended(5).outcome == "answer"
    finally:
        end_endpoint(h.endpoint)


def test_a_post_a_dead_server_took_unseen_goes_in_again_on_the_new_server(host):
    s, h, world = host()
    world.fake.post_answers.append((204, None))     # taken, its user message never written
    d = s.deliver("x")
    assert until(lambda: len(world.posts()) == 1)
    world.servers[-1].kill()
    assert until(lambda: len(world.servers) == 2)
    assert d.wait_ended(5).outcome == "answer"
    assert len(world.posts()) == 1                  # the new server's one post
    msgs = world.fake.control("sessions", {})["sessions"][h.session_id]["messages"]
    assert sum(1 for m in msgs if m["role"] == "user") == 1


def test_a_cut_stream_is_reopened_and_a_turn_that_ended_meanwhile_is_reported(host):
    s, h, world = host(auto=False)
    d = s.deliver("x", only_if_idle=True)
    assert isinstance(d.wait_started(5), Started)
    with world.fake.lock:
        world.fake.stalled = True
    world.fake.finish(h.session_id)
    with world.fake.lock:
        world.fake.stalled = False
    world.fake.close_streams()
    assert d.wait_ended(5).outcome == "answer"
    assert until(lambda: h._ready)


def test_a_session_gone_from_the_server_ends_the_endpoint(host):
    s, h, world = host()
    with world.fake.lock:
        world.fake.sessions.clear()
    world.fake.close_streams()
    assert until(lambda: h.endpoint.is_gone)


def test_a_dead_hosts_dir_is_swept_with_its_instructions(turns_env):
    import moxi_turns
    from moxi_turns import client, protocol
    root = protocol.v2_root(client.runtime_dir())
    root.mkdir(parents=True, exist_ok=True)
    dead = root / "opencode-dead"
    dead.mkdir()
    (dead / "hello.json").write_text(json.dumps({
        "address": protocol.address("opencode-dead"), "protocol": 2, "harness": "opencode",
        "pid": os.getpid(), "session_id": "s-1", "started": 9e12}))
    (dead / opencode.INSTRUCTIONS_FILE).write_text("layer one")
    assert moxi_turns.sessions() == []
    assert not dead.exists()


# -- the stop handler, the prompt context and following /new -------------------------------

def test_a_stop_listener_holds_opencode_once_inside_the_same_turn(
        host, monkeypatch):
    import types

    import listener_targets
    from moxi_turns import listeners

    class Row:
        name = "sample"

        def load(self):
            return types.SimpleNamespace(
                LISTENERS=[("stop", "listener_targets:comms")])

    registry = listeners.load([Row()], order=(), limit=0)
    monkeypatch.setattr(listeners, "load", lambda *a, **kw: registry)
    listener_targets.CALLS.clear()

    s, h, world = host()
    d = s.deliver("hello", only_if_idle=True)
    assert d.wait_ended(5).outcome == "answer"
    turn_id = d.wait_started(1).turn_id

    assert [p["parts"][0]["text"] for p in world.posts()] == [
        "hello",
        "comms at stop",
    ]
    assert listener_targets.CALLS == [
        ("comms", "stop", h.session_id, None),
        ("comms", "stop", h.session_id, None),
    ]
    assert s.facts().turn_number == 1 and not s.facts().turn_open
    assert turn_id == d.wait_ended(1).turn_id


def test_a_stop_answer_holds_the_turn_once_and_the_next_idle_is_asked_again(host):
    s, h, world = host()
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
    assert all(f.turn_id == d.wait_started(1).turn_id for f in seen)
    assert all(f.task_types == () and f.crons == 0 for f in seen)
    assert [p["parts"][0]["text"] for p in world.posts()] == ["hello", "hold text"]
    assert s.facts().turn_number == 1 and not s.facts().turn_open


def test_two_answers_for_one_idle_are_one_post(host, monkeypatch):
    # A stand-in for a second answer beside the stop handler's (a later build's
    # stop event) joins the handler's answer in one post, in list order.
    s, h, world = host(auto=False)
    handler = s.handle_stops(lambda facts: "second")
    try:
        answers = iter([["first", "second"], []])
        monkeypatch.setattr(
            h, "_hold_answers",
            lambda turn_id, sid, *, held_before: next(answers))
        world.fake.type(h.session_id)
        assert until(lambda: s.facts().turn_open)
        world.fake.finish(h.session_id)
        assert until(lambda: len(world.posts()) == 1)
        assert [p["parts"][0]["text"] for p in world.posts()] == ["first\n\nsecond"]
        world.fake.finish(h.session_id)
        assert until(lambda: not s.facts().turn_open)
    finally:
        handler.close()


@pytest.mark.parametrize("answer", [None, "hold text"])
@pytest.mark.parametrize("idle_kind", ["session.idle", "session.status"])
def test_the_stop_walk_by_answer_and_idle_kind(host, answer, idle_kind):
    s, h, world = host(auto=False)
    seen = []

    def on_stop(facts):
        seen.append(facts)
        return answer if len(seen) == 1 else None

    handler = s.handle_stops(on_stop)
    try:
        world.fake.type(h.session_id)
        assert until(lambda: s.facts().turn_open)

        def idle(owner):
            if idle_kind == "session.idle":
                h.on_event({"type": "session.idle", "properties": {"sessionID": owner}})
            else:
                h.on_event({"type": "session.status", "properties": {
                    "sessionID": owner, "status": {"type": "idle"}}})

        idle(h.session_id)
        if answer is None:
            assert until(lambda: not s.facts().turn_open)
            assert world.posts() == []
        else:
            assert until(lambda: len(world.posts()) == 1)
            assert s.facts().turn_open and s.facts().turn_number == 1
            world.fake.finish(h.session_id)
            idle(h.session_id)
            assert until(lambda: not s.facts().turn_open)
        assert [f.stop_hook_active for f in seen] == (
            [False] if answer is None else [False, True])
        assert [(f.task_types, f.crons) for f in seen] == (
            [((), 0)] if answer is None else [((), 0), ((), 0)])
    finally:
        handler.close()


def test_a_held_post_left_idle_by_a_204_is_not_ended_by_a_reconcile(host):
    s, h, world = host(auto=False)
    seen = []

    def on_stop(facts):
        seen.append(facts)
        return "hold text" if len(seen) == 1 else None

    handler = s.handle_stops(on_stop)
    try:
        world.fake.type(h.session_id)
        assert until(lambda: s.facts().turn_open)
        # A 204 the server answers before its loop resumes: no user message yet,
        # and its status still reads idle.
        world.fake.post_answers.append((204, {}))
        world.fake.finish(h.session_id)
        assert until(lambda: len(world.posts()) == 1 and len(seen) == 1)
        h.reconcile()
        assert s.facts().turn_open and s.facts().turn_number == 1
        assert len(seen) == 1
        held_mid = world.posts()[0]["messageID"]
        world.fake.prompt(h.session_id, held_mid, text="hold text")
        world.fake.finish(h.session_id)
        assert until(lambda: not s.facts().turn_open)
    finally:
        handler.close()
    assert [f.stop_hook_active for f in seen] == [False, True]
    assert s.facts().turn_number == 1


def test_a_held_post_with_no_answer_that_the_server_took_stays_one_turn(host):
    from fake_opencode import DROP_ADMITTED

    s, h, world = host(auto=False)
    seen = []

    def on_stop(facts):
        seen.append(facts)
        return "hold text" if len(seen) == 1 else None

    handler = s.handle_stops(on_stop)
    try:
        d = s.deliver("hello", only_if_idle=True)
        assert isinstance(d.wait_started(5), Started)
        world.fake.post_answers.append(DROP_ADMITTED)
        world.fake.finish(h.session_id)
        assert until(lambda: len(world.posts()) == 2 and len(seen) == 1)
        time.sleep(0.3)
        assert s.facts().turn_open and s.facts().turn_number == 1
        world.fake.finish(h.session_id)
        assert until(lambda: not s.facts().turn_open)
    finally:
        handler.close()
    assert [f.stop_hook_active for f in seen] == [False, True]
    assert [p["parts"][0]["text"] for p in world.posts()] == ["hello", "hold text"]
    assert s.facts().turn_number == 1


def test_a_held_post_with_no_answer_the_server_never_took_ends_at_a_reconcile(
        host, monkeypatch):
    s, h, world = host(auto=False)
    reconcile = h.reconcile
    monkeypatch.setattr(h, "reconcile", lambda: None)   # the supervisor's own waits
    seen = []
    handler = s.handle_stops(
        lambda facts: seen.append(facts) or "hold text")
    try:
        d = s.deliver("hello", only_if_idle=True)
        assert isinstance(d.wait_started(5), Started)
        world.fake.post_answers.append(DROP_UNADMITTED)
        world.fake.finish(h.session_id)
        assert until(lambda: len(world.posts()) == 2 and h._hold_uncertain)
        assert s.facts().turn_open
        reconcile()
        assert not s.facts().turn_open and s.facts().turn_number == 1
        assert len(seen) == 1
    finally:
        handler.close()


def _stalling_hold(world, seen):
    """A stop handler that holds once, and cuts the stream's events from the
    held post on, as a stream that drops after the post does."""
    def on_stop(facts):
        seen.append(facts)
        if len(seen) > 1:
            return None
        with world.fake.lock:
            world.fake.stalled = True
        return "hold text"
    return on_stop


@pytest.mark.parametrize("finished", [False, True],
                         ids=["busy-at-the-reconnect", "idle-at-the-reconnect"])
def test_a_204_held_post_the_cut_stream_missed_is_asked_again_at_its_idle(
        host, finished):
    s, h, world = host(auto=False)
    seen = []
    handler = s.handle_stops(_stalling_hold(world, seen))
    try:
        world.fake.type(h.session_id)
        assert until(lambda: s.facts().turn_open)
        world.fake.finish(h.session_id)
        # The held post is answered 204 and its loop runs unseen. The fake lists a request
        # before it runs it, so wait for the turn the post starts.
        assert until(lambda: len(world.posts()) == 1 and len(seen) == 1
                     and world.fake.sessions[h.session_id]["running"] is not None)
        if finished:
            world.fake.finish(h.session_id)
        old = h.stream
        with world.fake.lock:
            world.fake.stalled = False
        world.fake.close_streams()
        assert until(lambda: h.stream is not old and h._ready)
        if not finished:
            assert s.facts().turn_open
            world.fake.finish(h.session_id)
        assert until(lambda: not s.facts().turn_open)
    finally:
        handler.close()
    assert [f.stop_hook_active for f in seen] == [False, True]
    assert s.facts().turn_number == 1


@pytest.mark.parametrize("road", ["stream", "reconcile"])
def test_a_prompt_typed_after_a_held_post_the_server_never_took_is_asked_at_its_idle(
        host, monkeypatch, road):
    s, h, world = host(auto=False)
    reconcile = h.reconcile
    monkeypatch.setattr(h, "reconcile", lambda: None)   # the supervisor's own waits
    seen = []

    def on_stop(facts):
        seen.append(facts)
        return "hold text" if len(seen) == 1 else None

    handler = s.handle_stops(on_stop)
    try:
        world.fake.type(h.session_id)
        assert until(lambda: s.facts().turn_open)
        world.fake.post_answers.append(DROP_UNADMITTED)
        world.fake.finish(h.session_id)
        assert until(lambda: len(world.posts()) == 1 and h._hold_uncertain)
        if road == "reconcile":
            # The stream misses the typed prompt; a reconcile reads it busy.
            with world.fake.lock:
                world.fake.stalled = True
            world.fake.type(h.session_id)
            reconcile()
            with world.fake.lock:
                world.fake.stalled = False
        else:
            world.fake.type(h.session_id)
            assert until(lambda: h._hold_mid is None)
        assert s.facts().turn_open
        world.fake.finish(h.session_id)
        assert until(lambda: not s.facts().turn_open)
    finally:
        handler.close()
    assert [f.stop_hook_active for f in seen] == [False, True]
    assert s.facts().turn_number == 1


def test_one_idle_is_asked_once_when_an_idle_and_a_reconcile_meet(host):
    import threading

    s, h, world = host(auto=False)
    seen = []
    release = threading.Event()

    def on_stop(facts):
        seen.append(facts)
        release.wait(5)
        return None

    handler = s.handle_stops(on_stop)
    try:
        world.fake.type(h.session_id)
        assert until(lambda: s.facts().turn_open)
        world.fake.finish(h.session_id)
        assert until(lambda: len(seen) == 1)
        reconciling = threading.Thread(target=h.reconcile, daemon=True)
        reconciling.start()
        time.sleep(0.3)
        release.set()
        reconciling.join(timeout=5)
        assert until(lambda: not s.facts().turn_open)
        time.sleep(0.3)
        assert len(seen) == 1
    finally:
        release.set()
        handler.close()


def test_a_held_post_that_fails_ends_the_turn(host, caplog):
    s, h, world = host(auto=False)
    handler = s.handle_stops(lambda facts: "hold text")
    try:
        world.fake.type(h.session_id)
        assert until(lambda: s.facts().turn_open)
        world.fake.post_answers.append((400, {"name": "BadRequest"}))
        with caplog.at_level(logging.WARNING, logger="moxi.turns.opencode"):
            world.fake.finish(h.session_id)
            assert until(lambda: not s.facts().turn_open)
        assert "the held post" in caplog.text and "400" in caplog.text
    finally:
        handler.close()


def test_a_child_sessions_idle_asks_no_stop_handler(host):
    s, h, world = host()
    seen = []
    handler = s.handle_stops(lambda facts: seen.append(facts) or "hold text")
    try:
        child = world.fake.create_session(parent=h.session_id)["id"]
        h.on_event({"type": "session.idle", "properties": {"sessionID": child}})
        h.on_event({"type": "session.status",
                    "properties": {"sessionID": child, "status": {"type": "idle"}}})
        time.sleep(0.2)
        assert seen == []
    finally:
        handler.close()


def test_every_delivery_carries_the_prompt_context_first(host, monkeypatch):
    from moxi_turns.endpoint import Endpoint
    monkeypatch.setattr(Endpoint, "prompt", lambda self, *a, **k: "ctx")
    s, h, world = host()
    assert s.deliver("hello", only_if_idle=True).wait_ended(5).outcome == "answer"
    assert [p["parts"][0]["text"] for p in world.posts()] == ["ctx\n\nhello"]


def test_a_deliverys_prompt_has_no_origin_and_keeps_its_by_for_the_listeners(
        host, monkeypatch):
    from moxi_turns.endpoint import Endpoint
    calls = []
    prompt = Endpoint.prompt

    def recording(self, text=None, origin=None, **kw):
        calls.append((text, origin, kw.get("delivery_id")))
        return prompt(self, text, origin, **kw)

    monkeypatch.setattr(Endpoint, "prompt", recording)
    s, h, world = host()
    d = s.deliver("hello", only_if_idle=True, by="comms")
    assert d.wait_ended(5).outcome == "answer"
    assert calls == [("hello", None, d.id)]


def test_following_a_windows_new_session_moves_the_host(host):
    s, h, world = host()
    h.window = object()
    events = watching(s)
    new_id = world.fake.window_new()["id"]
    assert until(lambda: h.session_id == new_id)
    ready = events.get(timeout=5)
    assert (ready.source, ready.session_id) == ("clear", new_id)
    assert s.facts().session_id == new_id
    assert s.deliver("hello", only_if_idle=True).wait_ended(5).outcome == "answer"
    msgs = world.fake.control("sessions", {})["sessions"][new_id]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_a_new_session_without_a_window_is_not_followed(host):
    s, h, world = host()
    old = h.session_id
    world.fake.window_new()
    time.sleep(0.3)
    assert h.session_id == old


def test_following_new_ends_the_open_turn_aborted_and_loses_an_untied_delivery(host):
    s, h, world = host(auto=False)
    h.window = object()
    world.fake.reply_to_prompts = False
    events = watching(s)
    d = s.deliver("x")
    assert until(lambda: s.facts().turn_open)
    new_id = world.fake.window_new()["id"]
    lost = d.wait_started(5)
    assert isinstance(lost, Lost) and lost.reason == "moved"
    assert until(lambda: h.session_id == new_id)
    while not isinstance(events.get(timeout=5), TurnEnded):
        pass


def test_following_new_clears_the_old_sessions_context(host):
    s, h, world = host()
    h.window = object()
    _assistant(world, h.session_id, {"input": 300, "output": 50, "reasoning": 0,
                                     "cache": {"read": 200, "write": 0}})
    assert until(lambda: h.context_tokens() == 500)
    new_id = world.fake.window_new()["id"]
    assert until(lambda: h.session_id == new_id)
    assert h.context_tokens() is None


def test_the_session_tree_is_rooted_at_the_new_session_after_a_follow(host):
    s, h, world = host()
    h.window = object()
    h.endpoint.floors.rows["row"] = object()
    old = h.session_id
    old_child = world.fake.create_session(parent=old)["id"]
    new_id = world.fake.window_new()["id"]
    assert until(lambda: h.session_id == new_id)
    new_child = world.fake.create_session(parent=new_id)["id"]
    time.sleep(0.2)

    assert h.owns_session(new_id) and h.owns_session(new_child)
    assert not h.owns_session(old) and not h.owns_session(old_child)
    assert _hook(h, "PostToolUse", old, "oc_old")["foreign"] is True


# -- a real child --------------------------------------------------------------------------

def test_launch_spawns_opencode_serve_from_path_and_stops_it(turns_env, tmp_path,
                                                             monkeypatch):
    bin_dir = tmp_path / "bin"
    fake_opencode.install(bin_dir)
    record = tmp_path / "rec"
    monkeypatch.setenv("FAKE_OPENCODE_DIR", str(record))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    s = opencode.launch(tmp_path, instructions="be brief", options={"model": "p/m"})
    try:
        [serve] = [e for e in fake_opencode.events(record) if e["event"] == "serve"]
        assert serve["argv"] == ["serve", "--hostname", "127.0.0.1", "--port", "0",
                                 "--print-logs", "--log-level", "INFO"]
        assert serve["password"] and serve["cwd"] == str(tmp_path.resolve())
        assert serve["config"]["model"] == "p/m"
        assert open(serve["config"]["instructions"][0]).read() == "be brief"
        assert s.deliver("hi", only_if_idle=True).wait_ended(10).outcome == "answer"
    finally:
        with opencode._HOSTS_LOCK:
            endpoint, harness = opencode._HOSTS.pop()
        endpoint.stop("the test ended")
    pid = serve["pid"]
    assert until(lambda: not os.path.exists(f"/proc/{pid}") or
                 open(f"/proc/{pid}/stat").read().split()[2] == "Z", PROC_WAIT_S)


def test_a_launch_whose_server_never_listens_fails_with_the_reason(turns_env, tmp_path,
                                                                   monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    console_script(bin_dir, "opencode", "import sys\n"
                   "if '--version' in sys.argv:\n    print('1.19.6')\n    sys.exit(0)\n"
                   "sys.exit(3)\n")
    monkeypatch.setenv("PATH", str(bin_dir))
    with pytest.raises(opencode.OpenCodeOffline, match="exit 3"):
        opencode.launch(tmp_path)
    assert not list(turns_env.rglob("hello.json"))


def test_the_doctor_names_the_opencode_binary(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(opencode, "INSTALL_DIR", tmp_path / "none")
    row, plugin = opencode.rows()
    assert row.state == "off" and "experimental" in row.name
    assert (plugin.name, plugin.state) == ("OpenCode plugin", "off")


def test_the_major_version_is_read_from_either_form():
    assert opencode.major_version("1.18.34") == 1
    assert opencode.major_version("opencode v2.4.3") == 2
    assert opencode.major_version("opencode dev") is None
    assert opencode.major_version(None) is None


@pytest.mark.parametrize(("text", "state", "detail"), [
    ("1.19.6", "ok", "/x/opencode, OpenCode 1.19.6"),
    ("opencode v2.4.3", "ok", "/x/opencode, OpenCode opencode v2.4.3"),
    ("opencode v2.9.0", "ok", "newer than 2.7.0, the newest OpenCode 2 turns was tried on"),
    ("0.9.1", "fail", "turns can't run OpenCode 0.9.1; it runs 1.x and 2.x"),
    ("opencode v3.0.0", "fail", "turns can't run OpenCode 3.0.0; it runs 1.x and 2.x"),
    (None, "fail", "/x/opencode didn't say its version; it printed nothing"),
    ("opencode dev", "fail", "/x/opencode didn't say its version; it printed 'opencode dev'"),
])
def test_the_doctors_opencode_row_reads_the_installed_version(monkeypatch, text, state,
                                                              detail):
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: "/x/opencode")
    monkeypatch.setattr(opencode, "version_text", lambda binary: text)
    row = opencode.rows()[0]
    assert row.state == state
    assert detail in row.detail
    if text == "opencode v2.4.3":
        assert "newer" not in row.detail
    if state == "ok":
        assert row.problem is None and row.fix is None
        return
    from moxi.terminal import pasted_line

    words = "Install OpenCode 2, a version turns can run sessions with"
    command = pasted_line(["npm", "install", "-g", "@opencode/cli@2"])
    assert "Install a 2.x: npm install -g @opencode/cli@2" in row.detail
    if text in ("0.9.1", "opencode v3.0.0"):
        problem = "Turns runs sessions on OpenCode 1.x and 2.x only"
    else:
        problem = ("OpenCode did not report a version turns can read, so turns does not "
                   "run sessions with it")
    assert (row.problem, row.fix_words, row.fix_command) == (problem, words, command)
    assert row.fix == f"{words}. Run: {command}"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="a shell-script stand-in for opencode is not portable on Windows")
def test_the_plugin_row_is_ok_on_opencode_2(turns_env, monkeypatch, tmp_path):
    binary = tmp_path / "opencode"
    binary.write_text("#!/bin/sh\necho 2.4.3\n")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(opencode, "INSTALL_DIR", tmp_path / "none")
    monkeypatch.setattr(opencode_plugin, "_opencode_activation",
                        lambda binary, target, env: ("active", ""))
    opencode_plugin.place()
    plugin = opencode.rows()[1]
    assert plugin.state == "ok", plugin
    assert plugin == opencode_plugin.row()


@pytest.mark.skipif(sys.platform == "win32", reason="a shell-script stand-in for opencode")
def test_the_version_comes_from_opencode_itself(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    binary = bin_dir / "opencode"
    binary.write_text('#!/bin/sh\necho "opencode v2.4.3"\n')
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setattr(opencode, "INSTALL_DIR", tmp_path / "none")
    assert opencode.version_text(opencode.resolve_binary()) == "opencode v2.4.3"
    assert opencode.rows()[0].state == "ok"
    binary.write_text("#!/bin/sh\necho 1.18.34\n")
    assert opencode.rows()[0].state == "ok"
    binary.write_text("#!/bin/sh\nexit 3\n")
    assert opencode.rows()[0].state == "fail"


# -- at a tool call: the plugin's pings ----------------------------------------------------

def _hook(h, event, session, tool, call="call_1", tool_input=None):
    """What the host's hook server answers the ping for one call."""
    given = {"session_id": session, "tool_name": tool, "tool_use_id": call}
    if session != h.session_id:
        given["agent_id"] = session
    if tool_input is not None:
        given["tool_input"] = tool_input
    return h.hook_server.answer({"event": event, "input": given})


@pytest.fixture
def after_rows(monkeypatch):
    """An installed `after-tool` row (`listener_targets:after`), as the endpoint loads."""
    import listener_targets
    from moxi_turns import listeners

    class Row:
        name = "usage"

        def load(self):
            import types
            return types.SimpleNamespace(LISTENERS=[("after-tool", "listener_targets:after")])

    registry = listeners.load([Row()], order=(), limit=0)
    monkeypatch.setattr(listeners, "load", lambda *a, **kw: registry)
    listener_targets.CALLS.clear()
    return listener_targets.CALLS


def _after_calls(calls, tool):
    return [c for c in calls if c[0] == "after" and c[1] == tool]


@pytest.fixture
def floored_rows(monkeypatch):
    """An installed `after-tool` row with a floor of 1000 tokens."""
    import listener_targets
    from moxi_turns import listeners

    class Row:
        name = "usage"

        def load(self):
            import types
            return types.SimpleNamespace(LISTENERS=[
                ("after-tool", "listener_targets:after",
                 {"floor": "listener_targets:floor"})])

    registry = listeners.load([Row()], order=(), limit=0)
    monkeypatch.setattr(listeners, "load", lambda *a, **kw: registry)
    monkeypatch.setitem(listener_targets.FLOOR, "value", 1000)
    listener_targets.CALLS.clear()
    return listener_targets.CALLS


def _assistant(world, sid, tokens):
    """A finished assistant message's update carrying `tokens`, opening no turn."""
    now = int(time.time() * 1000)
    world.fake.emit("message.updated", {"sessionID": sid, "info": {
        "id": fake_opencode.mint("msg"), "role": "assistant", "sessionID": sid,
        "tokens": tokens, "time": {"created": now, "completed": now}}})


def test_the_floor_gates_only_the_sessions_own_calls_by_its_last_reading(
        host, floored_rows):
    s, h, world = host()
    sid = h.session_id
    assert until(lambda: list(h.endpoint.floors.values().values()) == [1000])
    child = world.fake.create_session("look", parent=sid)["id"]
    time.sleep(0.2)

    def asked(tool):
        _hook(h, "PostToolUse", owner[tool], tool)
        return bool(_after_calls(floored_rows, tool))

    owner = {}
    for tool in ("oc_a", "oc_b", "oc_c", "oc_d", "oc_e"):
        owner[tool] = sid
    owner["oc_child"] = child
    # No reading yet: an unknown context never skips.
    assert h.context_tokens() is None
    assert asked("oc_a")
    _assistant(world, sid, {"input": 300, "output": 50, "reasoning": 0,
                            "cache": {"read": 200, "write": 0}})
    assert until(lambda: h.context_tokens() == 500)
    assert not asked("oc_b")
    # A subagent's call always reaches the row.
    assert asked("oc_child")
    _assistant(world, sid, {"input": 600, "output": 1, "reasoning": 0,
                            "cache": {"read": 300, "write": 100}})
    assert until(lambda: h.context_tokens() == 1000)
    assert asked("oc_c")
    # A message being written reports zeros, which is no reading.
    _assistant(world, sid, {"input": 0, "output": 0, "reasoning": 0,
                            "cache": {"read": 0, "write": 0}})
    time.sleep(0.2)
    assert h.context_tokens() == 1000
    assert asked("oc_d")
    # A child session's message is not the session's context.
    _assistant(world, child, {"input": 10, "cache": {"read": 0, "write": 0}})
    time.sleep(0.2)
    assert h.context_tokens() == 1000
    assert asked("oc_e")


def test_the_hosts_tool_points_are_the_placed_plugins(monkeypatch):
    from moxi_turns import opencode_plugin

    h = opencode.OpenCodeHarness
    # No plugin is placed in the tests' own config folder.
    assert h.tool_points() == {"pre": False, "after": False}
    assert opencode.OpenCodeHarness("/").after_tool_point() is None
    monkeypatch.setattr(opencode_plugin, "points",
                        lambda env=None: {"pre": True, "after": True, "reason": ""})
    assert h.tool_points() == {"pre": True, "after": True}
    assert opencode.OpenCodeHarness("/").after_tool_point() == "after"


def test_the_server_is_started_naming_the_hosts_hook_server(host, monkeypatch):
    from moxi_turns import codex_hooks
    from moxi_turns.opencode_plugin import HOST_ENV

    monkeypatch.setenv(HOST_ENV, "an-outer-host")
    s, h, world = host()
    assert h.hooks == codex_hooks.hooks_name(h.endpoint.name)
    assert h.server_env()[HOST_ENV] == h.hooks


def test_a_call_after_it_ran_asks_the_rows_and_answers_their_text(host, after_rows):
    s, h, world = host()
    sid = h.session_id
    answer = _hook(h, "PostToolUse", sid, "oc_echo")
    assert answer["ok"] and "foreign" not in answer
    assert json.loads(answer["line"]) == {"context": "after oc_echo"}
    # (tool, agent_id, is_error, point, record_path, cwd): the session's own call.
    assert _after_calls(after_rows, "oc_echo") == [
        ("after", "oc_echo", None, None, "after", None, h.cwd)]


def test_a_finished_tool_part_in_the_stream_asks_no_row(host, after_rows):
    s, h, world = host()
    world.fake.tool_part(h.session_id, "call_1", "oc_echo", "completed")
    world.fake.tool_part(h.session_id, "call_2", "oc_fail", "error")
    time.sleep(0.3)
    assert _after_calls(after_rows, "oc_echo") == []
    assert _after_calls(after_rows, "oc_fail") == []


def test_a_subagents_call_carries_its_session_and_a_strangers_is_left_to_the_ping(
        host, after_rows):
    s, h, world = host()
    child = world.fake.create_session("look", parent=h.session_id)["id"]
    grandchild = world.fake.create_session("deeper", parent=child)["id"]
    stranger = world.fake.create_session("someone else's")["id"]
    assert until(lambda: h.owns_session(grandchild))
    assert _hook(h, "PostToolUse", stranger, "oc_stranger") == {
        "ok": True, "line": None, "block": False, "foreign": True}
    assert _hook(h, "PreToolUse", stranger, "bash", tool_input={"command": "ls"})[
        "foreign"] is True
    _hook(h, "PostToolUse", child, "oc_child")
    _hook(h, "PostToolUse", grandchild, "oc_grand")
    assert _after_calls(after_rows, "oc_child")[0][2] == child
    assert _after_calls(after_rows, "oc_grand")[0][2] == grandchild
    assert _after_calls(after_rows, "oc_stranger") == []


def test_with_no_after_tool_row_a_call_asks_nothing(host, monkeypatch):
    from moxi_turns import listeners
    from moxi_turns.endpoint import Endpoint

    asked = []
    monkeypatch.setattr(Endpoint, "after_tool", lambda self, *a, **kw: asked.append(a))
    empty = listeners.load([], order=(), limit=0)   # whatever the workspace installs
    monkeypatch.setattr(listeners, "load", lambda *a, **kw: empty)
    s, h, world = host()
    assert json.loads(_hook(h, "PostToolUse", h.session_id, "oc_echo")["line"]) == {}
    assert asked == []


def test_a_call_before_it_runs_is_judged_by_the_hosts_table(host, monkeypatch):
    from moxi_turns.guards import run as guards_run
    from moxi_turns.guards.run import Decision

    s, h, world = host()
    monkeypatch.setattr(guards_run, "decide",
                        lambda entries, tool, agent_id, given:
                        Decision(deny=f"no {tool}") if tool == "bash" else Decision())
    assert json.loads(_hook(h, "PreToolUse", h.session_id, "bash",
                            tool_input={"command": "x"})["line"]) == {"deny": "no bash"}
    assert json.loads(_hook(h, "PreToolUse", h.session_id, "read")["line"]) == {}


def test_a_ping_from_a_session_outside_the_tree_gets_the_guards_only_answer(host):
    """The plugin's ping, run in a hosted session's shell by another OpenCode run: the
    host leaves the call to the ping, which judges it as the guards-only ping does."""
    import io

    from moxi_turns import guards_ping
    from moxi_turns.opencode_plugin import HOST_ENV

    s, h, world = host()
    stranger = world.fake.create_session("someone else's")["id"]

    class Guards:
        entries = ()
        config_ok = False
        judged = []

        def reload(self, call=None):
            Guards.judged.append("reload")
            return []

        def close(self):
            pass

    def ping(session, point):
        out = io.StringIO()
        call = {"tool_name": "bash", "tool_input": {"command": "ls"}, "session_id": session,
                "tool_use_id": "c1"}
        guards_ping.run("opencode", stream=io.StringIO(json.dumps(call)), out=out,
                        env={**os.environ, HOST_ENV: h.hooks}, guards=Guards(),
                        point=point, host=True)
        return out.getvalue().strip()

    assert ping(stranger, "pre") == "{}" and Guards.judged == ["reload"]
    assert ping(stranger, "after") == "{}" and Guards.judged == ["reload"]
    # The host's own session: the host answers, and the ping judges nothing.
    assert ping(h.session_id, "pre") == "{}" and Guards.judged == ["reload"]


# -- the tests' own isolation ----------------------------------------------------------------

def test_no_installed_modules_listener_runs_in_a_test():
    # An endpoint a test builds without a registry reads the listener group; the
    # workspace installs modules whose listeners keep stores, so the group reads empty.
    from moxi_turns import listeners

    assert listeners.load().listeners == ()


def test_a_host_that_ended_on_its_own_is_done_with_its_listeners_when_cleaned_up(
        host, monkeypatch):
    # The endpoint ends on the host's own thread when the server forgets its session; the
    # test's cleanup must not return while that thread is still telling `gone`.
    import listener_targets
    from moxi_turns import listeners

    class Row:
        name = "usage"

        def load(self):
            import types
            return types.SimpleNamespace(LISTENERS=[("gone", "listener_targets:gone_late")])

    registry = listeners.load([Row()], order=(), limit=0)
    monkeypatch.setattr(listeners, "load", lambda *a, **kw: registry)
    listener_targets.CALLS.clear()
    s, h, world = host()
    with world.fake.lock:
        world.fake.sessions.clear()
    world.fake.close_streams()
    assert until(lambda: h.endpoint.is_gone)
    end_endpoint(h.endpoint)
    assert ("gone_late", h.session_id) in listener_targets.CALLS


# -- the report, the prompt box, start text at every Ready, clear ---------------------------

class Reader:
    """A stand-in for `run_opencode`: answers each read from `answers`, by its first
    argument, and keeps every call."""

    def __init__(self, **answers):
        self.answers = answers
        self.calls = []

    def __call__(self, binary, args, *, env, cwd):
        self.calls.append((list(args), env.get("OPENCODE_CONFIG_CONTENT"), cwd))
        answer = self.answers.get(args[0], (1, ""))
        return answer() if callable(answer) else answer


CONFIG = json.dumps({"agent": {"build": {"model": "prov/m1"}}})


def test_the_report_is_read_under_the_servers_config_after_each_start(host):
    paths = iter(["/data/one.db", "/data/two.db"])
    reader = Reader(db=lambda: (0, f"note\n{next(paths)}\n"), debug=(0, CONFIG))
    s, h, world = host(options={"model": "prov/m"}, reader=reader)
    assert (s.cache_source, s.agent_model) == ("/data/one.db",
                                               {"agent": "build", "model": "prov/m1"})
    assert [c[0] for c in reader.calls] == [["db", "path"], ["debug", "config"]]
    assert json.loads(reader.calls[0][1]) == {"model": "prov/m"}
    assert reader.calls[0][2] == h.cwd
    world.servers[-1].kill()
    assert until(lambda: h.cache_source == "/data/two.db" and h._ready)
    s.refresh()
    assert s.cache_source == "/data/two.db" and len(reader.calls) == 4


@pytest.mark.parametrize("answers,keys", [
    ({"db": (1, ""), "debug": (0, CONFIG)}, {"agent_model"}),
    ({"db": (0, "/data/x.db\n"), "debug": (0, "not json")}, {"cache_source"}),
    ({"db": (0, "  \n"), "debug": (0, json.dumps({"default_agent": "gone"}))}, set()),
])
def test_a_report_read_that_failed_leaves_its_key_out(host, answers, keys):
    s, h, world = host(reader=Reader(**answers))
    assert {"cache_source", "agent_model"} & set(s.refresh()) == keys


def test_default_agent_model_names_the_agent_and_its_model():
    assert opencode.default_agent_model({}) == {"agent": "build", "model": None}
    assert opencode.default_agent_model(
        {"default_agent": "mine", "agent": {"mine": {"model": "p/m", "mode": "all"}}}
    ) == {"agent": "mine", "model": "p/m"}
    assert opencode.default_agent_model({"agent": {"build": {"disable": True}}}) is None
    assert opencode.default_agent_model({"agent": {"build": {"model": "bare"}}}) is None
    assert opencode.default_agent_model("x") is None


def test_facts_distinguish_an_unread_window_from_a_draft(host, monkeypatch):
    s, h, world = host()
    facts = s.facts()
    assert (facts.draft, facts.box, facts.unread_box) == (False, None, None)
    monkeypatch.setattr(h, "window", object())
    facts = s.facts()
    assert (facts.draft, facts.box) == (False, None)
    assert "what is typed" in facts.unread_box


def test_a_windowed_host_holds_clear_exit_and_a_draft_refusing_delivery(host, monkeypatch):
    s, h, world = host(env={"MOXI_TURNS_COMMANDS": "clear,compact"})
    monkeypatch.setattr(h, "window", object())
    old = h.session_id
    requests = len(world.fake.requests)
    with pytest.raises(TurnsError, match="exit"):
        s.command("exit", timeout_s=10)
    assert bare(s.deliver("x", only_if_idle=True, refuse_draft=True).wait_started(5)) \
        == Refused("draft")
    result = s.command("clear", timeout_s=10)
    assert isinstance(result, Refused) and result.reason == "draft"
    assert "what is typed" in result.detail
    assert "/new" in result.detail and "--no-window" in result.detail
    assert not any(method == "POST" and path == "/session"
                   for method, path, _ in world.fake.requests[requests:])
    assert world.posts() == [] and summaries(world) == []
    assert h.session_id == old and not h.endpoint.is_gone


def _with_context(monkeypatch):
    from moxi_turns.endpoint import Endpoint
    ready = Endpoint.ready
    monkeypatch.setattr(Endpoint, "ready",
                        lambda self, source, *a, **kw: ready(self, source, *a, **kw)
                        or f"ctx-{source}")


def test_a_compacts_start_text_waits_for_the_next_delivery_when_the_session_is_busy(
        host, monkeypatch):
    _with_context(monkeypatch)
    s, h, world = host()
    assert isinstance(s.deliver("hello").wait_ended(5), Ended)
    sid = h.session_id
    world.fake.set_status(sid, "busy")
    assert until(lambda: h._turn_id is not None)
    world.fake.compacted(h.session_id)
    assert until(lambda: h._start_context == "ctx-compact")
    world.fake.go_idle(sid)
    assert until(lambda: h._turn_id is None)
    assert isinstance(s.deliver("two").wait_ended(5), Ended)
    assert [p["parts"][0]["text"] for p in world.posts()] == ["ctx-startup\n\nhello",
                                                              "ctx-compact\n\ntwo"]


def test_a_start_text_post_that_fails_waits_for_the_next_delivery(host, monkeypatch):
    _with_context(monkeypatch)
    s, h, world = host()
    assert isinstance(s.deliver("hello").wait_ended(5), Ended)
    world.fake.post_answers.append((500, {"name": "UnknownError"}))
    world.fake.compacted(h.session_id)
    assert until(lambda: h._start_context == "ctx-compact")
    assert isinstance(s.deliver("two").wait_ended(5), Ended)
    assert world.posts()[-1]["parts"][0]["text"] == "ctx-compact\n\ntwo"


def _clearing(host, monkeypatch, **kw):
    _with_context(monkeypatch)
    return host(env={"MOXI_TURNS_COMMANDS": "clear"}, **kw)


def _readies(events, source="clear"):
    seen = []
    until(lambda: seen.extend(_drain(events)) or False, timeout=0.5)
    return [e for e in seen if type(e).__name__ == "Ready" and e.source == source]


def test_clear_without_a_window_moves_to_a_new_session_with_its_start_text(
        host, monkeypatch):
    s, h, world = _clearing(host, monkeypatch)
    assert isinstance(s.deliver("hello").wait_ended(5), Ended)
    old = h.session_id
    events = watching(s)
    ran = s.command("clear", timeout_s=10)
    new = h.session_id
    assert new != old and ran == Ran(new)
    assert [e.session_id for e in _readies(events)] == [new]
    assert world.fake.selected == []
    assert until(lambda: len(world.posts()) == 2)
    note = world.posts()[1]
    assert note["noReply"] is True and note["parts"][0]["text"] == "ctx-clear"
    assert [p for m, p, b in world.fake.requests
            if p.endswith("/prompt_async")][-1] == f"/session/{new}/prompt_async"
    assert s.refresh()["session_id"] == new
    assert s.deliver("two", only_if_idle=True).wait_ended(5).outcome == "answer"


@pytest.mark.parametrize("post_answer", [None, (500, {"name": "UnknownError"})])
def test_clear_settles_after_its_start_text_is_posted_or_kept(
        host, monkeypatch, post_answer):
    s, h, world = _clearing(host, monkeypatch)
    assert isinstance(s.deliver("hello").wait_ended(5), Ended)
    if post_answer is not None:
        world.fake.post_answers.append(post_answer)
    settled = []

    def settle(request_id, result):
        posted = post_answer is None and any(
            p["parts"][0]["text"] == "ctx-clear" for p in world.posts())
        kept = h._start_context == "ctx-clear"
        settled.append((request_id, result, posted or kept))

    from moxi_turns.harness import CommandRequest
    monkeypatch.setattr(h.endpoint, "command_settled", settle)
    h._clear(CommandRequest("t-c1", "clear"))
    result = settled[0]
    assert result[:2] == ("t-c1", Ran(h.session_id))
    assert result[2] is True
    assert h._start_context == (None if post_answer is None else "ctx-clear")


def _clear_request(h, monkeypatch):
    from moxi_turns.harness import CommandRequest

    settled = []
    monkeypatch.setattr(h.endpoint, "command_settled",
                        lambda request_id, result: settled.append(result))
    return CommandRequest("t-c1", "clear"), settled


def test_clear_with_a_window_selects_the_new_session_and_follows_it_once(
        host, monkeypatch):
    s, h, world = _clearing(host, monkeypatch)
    h.window = object()
    old = h.session_id
    events = watching(s)
    request, settled = _clear_request(h, monkeypatch)
    h._clear(request)
    new = h.session_id
    assert new != old and settled == [Ran(new)]
    assert world.fake.selected == [new]
    time.sleep(0.3)
    assert [e.session_id for e in _readies(events)] == [new]
    assert h.session_id == new


def test_a_windows_new_session_made_during_the_clears_create_is_followed_after(
        host, monkeypatch):
    s, h, world = _clearing(host, monkeypatch)
    h.window = object()
    request, settled = _clear_request(h, monkeypatch)
    made = []
    create = world.fake.create_session

    def create_twice(title=None, parent=None):
        if not made:
            made.append(create()["id"])
            assert until(lambda: made[0] in (h._created_noted or []))
        return create(title, parent)

    monkeypatch.setattr(world.fake, "create_session", create_twice)
    events = watching(s)
    h._clear(request)
    assert settled and isinstance(settled[0], Ran)
    assert h.session_id == made[0]
    assert [e.session_id for e in _readies(events)] == [settled[0].new_session_id, made[0]]


@pytest.mark.parametrize("answer", [(500, {"name": "UnknownError"}), "no-route"])
def test_a_select_the_server_refused_fails_naming_the_window_and_sends_nothing(
        host, monkeypatch, answer):
    s, h, world = _clearing(host, monkeypatch)
    h.window = object()
    old = h.session_id
    if answer == "no-route":
        world.fake.select_route = False
        world.fake.missing_route_answer = (502, "text/plain", "bad gateway")
    else:
        world.fake.select_answers.append(answer)
    events = watching(s)
    request, settled = _clear_request(h, monkeypatch)
    posts_before = len(world.posts())
    h._clear(request)
    assert len(settled) == 1 and isinstance(settled[0], Failed)
    assert "window" in settled[0].reason and "stays on the old one" in settled[0].reason
    assert h.session_id == old
    time.sleep(0.3)
    assert _readies(events) == []
    assert len(world.posts()) == posts_before
    sessions = world.fake.control("sessions", {})["sessions"]
    assert len(sessions) == 2
    new = next(k for k in sessions if k != old)
    world.fake.emit("session.created", {"sessionID": new, "info": {"id": new}})
    time.sleep(0.3)
    assert h.session_id == old


def test_a_clear_whose_create_fails_settles_failed_and_stays(host, monkeypatch):
    s, h, world = _clearing(host, monkeypatch)
    old = h.session_id
    request, settled = _clear_request(h, monkeypatch)
    monkeypatch.setattr(world.fake, "create_session",
                        lambda *a, **kw: (_ for _ in ()).throw(OSError("full")))
    h._clear(request)
    assert len(settled) == 1 and isinstance(settled[0], Failed)
    assert h.session_id == old and h._created_noted is None


def test_clear_meets_a_busy_session_and_refuses(host, monkeypatch):
    s, h, world = _clearing(host, monkeypatch)
    world.fake.set_status(h.session_id, "busy")
    assert until(lambda: h._turn_id is not None)
    request, settled = _clear_request(h, monkeypatch)
    h._clear(request)
    assert settled == [Refused("busy-turn")]


def test_a_reconcile_that_fails_stays_wanted(host, monkeypatch):
    s, h, world = host()

    def json(method, path, body=None, timeout=None):
        raise opencode.NoAnswer("sent, and no answer came")

    monkeypatch.setattr(h.http, "json", json)
    with pytest.raises(opencode.OpenCodeOffline):
        h.reconcile()
    assert h._reconcile_wanted
