"""The Claude half of the endpoint, in process: the leg (lines out, HTTP in on `mod.sock`)
driven by a stand-in runner and gate, and the endpoint's socket driven through the public
API. The tie's window and its three ends, holding, the context asks, `/clear` and
`/exit`, the live facts and the report queue's order."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import moxi_turns as turns
import typed_command_fixture
from claude_runner import FakeRunner, pipe_pair, post
from conftest import bare, end_endpoint, opener, write_config
from moxi import proc
from moxi_turns import claude_leg as leg
from moxi_turns import claude_endpoint, claude_stale, client, listeners, module, protocol, relaunch_ask, results, typed_commands
from moxi_turns.claude_endpoint import ClaudeHarness
from moxi_turns import endpoint as endpoint_mod
from moxi_turns.endpoint import OLD_CODE_FLOOR_ROW, WAKE_FLOOR_ROW, Endpoint
from moxi_turns.listeners import Listener, Registry

@pytest.fixture
def claude(turns_env):
    made = []

    def make(*, registry=None, session="s-1", pid=None, watched=True):
        r, w = pipe_pair()
        harness = ClaudeHarness(w, pid=os.getpid() if pid is None else pid, watched=watched)
        ep = Endpoint(harness, registry=registry or Registry())
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        runner = FakeRunner(r)
        harness.first_line()
        runner.wait_first()
        if session:
            runner.session(session)
            ep.open()
        made.append((ep, w))
        return ep, runner

    yield make
    for ep, w in made:
        end_endpoint(ep)
        w.close()


def watcher(s):
    events: queue.Queue = queue.Queue()

    def run():
        for ev in s.watch():
            events.put(ev)

    threading.Thread(target=run, daemon=True).start()
    time.sleep(0.1)
    return events


def drain(events, timeout=0.3):
    out = []
    while True:
        try:
            out.append(events.get(timeout=timeout))
        except queue.Empty:
            return out


def ask_relaunch(runner, *, session_id="s-1", prompt_agent=False, asked_at=None):
    at = time.time() if asked_at is None else asked_at
    answer = runner.report(leg.R_RELAUNCH_ASKED, origin="composer", session_id=session_id,
                           asked_at=at, expires_at=time.time() + 5, prompt_agent=prompt_agent)
    return at, answer


@pytest.fixture
def typed_extensions(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    typed_command_fixture.calls.clear()
    typed_command_fixture.entered.clear()
    typed_command_fixture.release.clear()

    def install(name, entries):
        info_dir = tmp_path / f"{name}-1.0.dist-info"
        info_dir.mkdir()
        (info_dir / "METADATA").write_text(f"Name: {name}\nVersion: 1.0\n", encoding="utf-8")
        (info_dir / "entry_points.txt").write_text(
            f"[{typed_commands.GROUP}]\n{entries}\n", encoding="utf-8")

    yield install
    typed_command_fixture.release.set()


def command_body(name, **extras):
    return {"name": name, "origin": "composer", "session_id": "s-1", "args": "", **extras}


def test_typed_command_hello_skips_duplicates_and_bad_targets(claude, typed_extensions, caplog):
    typed_extensions("first", """echo = typed_command_fixture:echo
collision = typed_command_fixture:echo
missing = typed_command_fixture:missing""")
    typed_extensions("second", "Collision = typed_command_fixture:echo")
    _, runner = claude()
    assert runner.first["typed_commands"] == [
        {"name": "echo", "description": typed_command_fixture.DESCRIPTION, "argument_hint": "WORDS"},
    ]
    assert "omitting /collision: more than one entry declares it" in caplog.text
    assert "omitting /missing" in caplog.text


def test_typed_command_runs_once_with_session_facts_and_two_texts(claude, typed_extensions):
    typed_extensions("fixture", "echo = typed_command_fixture:echo")
    ep, runner = claude()
    path = leg.PATH_TYPED_COMMAND
    args = 'two "words together"'
    request = runner.post(path, command_body("echo", args=args, cwd=os.getcwd()))
    assert runner.post(path, request) == {
        "ok": True, "text": f"Typed {args}", "context": ["A separate model note."],
    }
    call, = typed_command_fixture.calls
    process = proc.identity(os.getpid())
    assert call == typed_commands.Call(args, "s-1", process.pid, process.started, os.getcwd(), ep.env)
    assert call.env is not ep.env
    assert ep.reading().turn_number == 0


def test_typed_command_refuses_other_origins_and_old_session_ids(claude, typed_extensions):
    typed_extensions("fixture", "echo = typed_command_fixture:echo")
    _, runner = claude()
    for field in [{"origin": "bridge"}, {"origin": "plugin"}, {"session_id": "old"}]:
        status, answer = post(runner.mod_sock, leg.PATH_TYPED_COMMAND, command_body("echo", **field))
        assert status == 400
        assert answer["error"].startswith("a typed command needs")
    assert typed_command_fixture.calls == []


def test_typed_command_polls_a_hung_handler_without_holding_other_calls(
        claude, typed_extensions, monkeypatch):
    typed_extensions("fixture", """echo = typed_command_fixture:echo
broken = typed_command_fixture:broken
held = typed_command_fixture:held""")
    monkeypatch.setattr(typed_commands, "POLL_WAIT_S", 0)
    now = time.monotonic()
    monkeypatch.setattr(typed_commands, "time", SimpleNamespace(monotonic=lambda: now))
    ep, runner = claude()
    path = leg.PATH_TYPED_COMMAND
    held = runner.post(path, command_body("held"))
    held_done = ep.harness._typed._tasks[held["request"]].done
    try:
        assert typed_command_fixture.entered.wait(2)
        assert runner.post(path, held) == {"ok": True, "pending": True}
        for name, answer in [
                ("broken", {"error": "command failed"}),
                ("echo", {"text": "Typed ", "context": ["A separate model note."]})]:
            request = runner.post(path, command_body(name))
            with ep.harness._typed._lock:
                done = ep.harness._typed._tasks[request["request"]].done
            assert done.wait(2)
            assert runner.post(path, request) == {"ok": True, **answer}
        now += typed_commands.WAIT_S
        assert runner.post(path, held) == {"ok": True, "error": "command expired"}
        assert runner.post(path, held) == {"ok": True, "error": "unknown or expired command"}
    finally:
        typed_command_fixture.release.set()
        assert held_done.wait(2)


def test_relaunch_ask_survives_reload_and_expires_at_one_hour(claude, monkeypatch):
    ep, runner = claude()
    with turns.find(session_id="s-1") as session_obj:
        assert session_obj.relaunch_ask("s-1") is None
        first_at, answer = ask_relaunch(runner, asked_at=time.time() - 1)
        assert answer["taken"]
        assert session_obj.relaunch_ask("s-1") == first_at
        assert session_obj.relaunch_ask("another") is None
        next_at, answer = ask_relaunch(runner)
        assert answer["taken"] and next_at > first_at
        assert session_obj.relaunch_ask("s-1") == next_at
        assert ep.reading().turn_number == 0
    end_endpoint(ep)

    claude()
    now = next_at + 3599.5
    monkeypatch.setattr(relaunch_ask, "time", SimpleNamespace(time=lambda: now))
    with turns.find(session_id="s-1") as session_obj:
        assert session_obj.relaunch_ask("s-1") == next_at
        now = next_at + 3600
        assert session_obj.relaunch_ask("s-1") is None


def test_relaunch_ask_store_removes_old_files_when_an_endpoint_opens(claude):
    ep, runner = claude()
    at, answer = ask_relaunch(runner)
    assert answer["taken"]
    state_dir = ep.layout.state_dir(ep.env)
    expired_at = at - 2 * 86400
    relaunch_ask.record(state_dir, "replaced-session", at=expired_at)
    old_path = relaunch_ask._path(state_dir, "replaced-session")
    os.utime(old_path, (expired_at, expired_at))
    end_endpoint(ep)

    claude()

    assert not old_path.exists()
    assert module.STORES[relaunch_ask.DIR]["retention"] == f"{relaunch_ask.KEEP_DAYS}d"
    with turns.find(session_id="s-1") as session_obj:
        assert session_obj.relaunch_ask("s-1") == at


@pytest.mark.parametrize("opens", [True, False])
def test_relaunch_ask_ends_on_own_prompt_and_rejects_a_late_ask(claude, opens):
    ep, runner = claude()
    if not opens:
        runner.turn_start("T")
    with turns.find(session_id="s-1") as session_obj:
        at, answer = ask_relaunch(runner, asked_at=time.time() - 1)
        assert answer["taken"]
        prompt = {"event": "prompt", "session_id": "s-1", "text": "Wait", "opens": opens}
        runner.post(leg.PATH_CONTEXT, {**prompt, "origin": "task-notification"})
        assert session_obj.relaunch_ask("s-1") == at
        runner.post(leg.PATH_CONTEXT, {**prompt, "origin": "composer", "submitted_at": at - 1})
        assert session_obj.relaunch_ask("s-1") == at
        runner.post(leg.PATH_CONTEXT, {**prompt, "session_id": "previous", "origin": "composer",
                                      "submitted_at": at + 0.5})
        assert session_obj.relaunch_ask("s-1") == at
        runner.post(leg.PATH_CONTEXT, {**prompt, "origin": "bridge", "submitted_at": at + 0.5})
        assert session_obj.relaunch_ask("s-1") is None
        _, late = ask_relaunch(runner, asked_at=at + 0.25)
        assert late["taken"] is False
        assert session_obj.relaunch_ask("s-1") is None
        assert ep.reading().turn_number == (0 if opens else 1)


def test_relaunch_ask_ends_on_session_id_change(claude):
    _, runner = claude()
    _, answer = ask_relaunch(runner)
    assert answer["taken"]
    with turns.find(session_id="s-1") as session_obj:
        runner.session("s-2")
        assert session_obj.relaunch_ask("s-1") is None
        assert session_obj.relaunch_ask("s-2") is None
        _, stale = ask_relaunch(runner)
        assert stale["taken"] is False
        runner.session("s-1")
        assert session_obj.relaunch_ask("s-1") is None


def test_relaunch_ask_steers_the_handoff_into_the_open_turn(claude):
    ep, runner = claude()
    runner.turn_start("T")
    at, answer = ask_relaunch(runner, prompt_agent=True)
    assert answer["taken"]
    line = runner.next_line()
    assert line["op"] == "append" and line["text"] == relaunch_ask.PROMPT
    runner.report(leg.R_APPEND_DONE, delivery=line["delivery"])
    assert ep.reading().turn_number == 1
    with turns.find(session_id="s-1") as session_obj:
        assert session_obj.relaunch_ask("s-1") == at


def test_relaunch_ask_delivers_once_while_the_handoff_is_in_flight(claude):
    ep, runner = claude()
    _, answer = ask_relaunch(runner, prompt_agent=True)
    assert answer["taken"]
    at, repeat = ask_relaunch(runner, prompt_agent=True)
    assert repeat["taken"]
    line = runner.next_line()
    assert line["op"] == "submit" and line["text"] == relaunch_ask.PROMPT
    assert ep.reading().turn_number == 0
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.post(leg.PATH_CONTEXT, {"event": "prompt", "session_id": "s-1",
                                  "text": line["text"], "origin": None})
    runner.turn_start("T")
    runner.close(line["delivery"], leg.END_RESOLVE)
    runner.turn_complete("T")
    assert runner.no_line(0.1)
    with turns.find(session_id="s-1") as session_obj:
        assert session_obj.relaunch_ask("s-1") == at


def test_the_first_line_and_no_hello_before_the_session_id(claude):
    ep, runner = claude(session=None)
    first = runner.first
    assert first["op"] == "hello" and first["leg"] == leg.LEG
    assert first["stop_wait_ms"] == 2000 and first["listen_wait_ms"] == 2000
    assert first["prompt_wait_ms"] == 2000
    assert first["first_ready_wait_ms"] == (6000 if sys.platform == "win32" else 2000)
    assert first["stop_after_clear"] is leg.STOP_AFTER_CLEAR
    assert first["mod_sock"] == str(ep.dir / protocol.MOD_SOCK)
    assert turns.sessions() == []                # no socket until the id comes
    runner.session("s-9", mod_version="0.1.0")
    ep.open()
    s = turns.find(session_id="s-9")
    assert s is not None and s.harness == "claude"
    assert s.capabilities == frozenset({"deliver", "only-if-idle", "steer", "stop-handler",
                                        "clear", "exit", "compact", "agents",
                                        "stop-shells", "guards", "after-tool", "usage",
                                        "reply-text", "interactions",
                                        "environ", "fork", "keep", "stale-agents"})
    assert s.info["mod_version"] == "0.1.0"


def test_an_idle_start_is_tied_at_the_resolve_and_its_events_wait(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("hello", only_if_idle=True, refuse_draft=True)
    line = runner.next_line()
    assert line == {"op": "submit", "delivery": d.id, "kind": "start", "text": "hello",
                    "nonce": line["nonce"]}
    assert runner.enter(line["nonce"], draft=False, agents=None)["verdict"] == "pass"
    runner.turn_start("T1")
    assert s.facts().turn_open                   # the ledger opened at the report
    assert drain(events) == []                   # its TurnStarted waits for the close
    with pytest.raises(TimeoutError):
        d.wait_started(0.1)
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_started(2)) == turns.Started("T1")
    runner.turn_complete("T1", answer="hi back")
    assert bare(d.wait_ended(2)) == turns.Ended("T1", "answer", answer="hi back")
    got = drain(events)
    assert [type(e).__name__ for e in got] == ["TurnStarted", "TurnEnded"]
    assert opener(got[0]) == d.id and opener(got[1]) == d.id


def test_a_prompt_with_no_origin_in_an_admitted_window_is_that_windows_delivery(claude):
    events = []

    def answer(event):
        events.append(event)

    ep, runner = claude(registry=Registry((Listener("sample", frozenset({"prompt"}),
                                                    "sample.module:answer", _fn=answer),)))
    s = turns.find(session_id="s-1")
    d = s.deliver("digest", by="comms", senders=["ann"])
    line = runner.next_line()
    assert line["delivery"] == d.id

    def ask(text, origin, *, opens=True):
        runner.post(leg.PATH_CONTEXT, {"event": "prompt", "session_id": "s-1",
                                       "text": text, "origin": origin, "opens": opens})

    ask("digest", None)                          # the window is not admitted yet
    assert runner.enter(line["nonce"], draft=False, agents=0)["verdict"] == "pass"
    ask("digest", None)
    ask("typed meanwhile", "composer")
    runner.turn_start("T1")
    ask("joined", "composer", opens=False)
    assert [(e.text, e.delivery_by, e.delivery_senders, e.opens) for e in events] == [
        ("digest", None, None, True), ("digest", "comms", ("ann",), True),
        ("typed meanwhile", None, None, True), ("joined", None, None, False)]


def test_a_turn_that_ends_before_the_close_raises_both_events_at_the_close(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("quick")
    runner.next_line()
    runner.turn_start("T1")
    runner.turn_complete("T1", reason="aborted", is_aborted=True)
    assert drain(events) == []
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_ended(2)) == turns.Ended("T1", "aborted")
    assert [(type(e).__name__, opener(e)) for e in drain(events)] == [
        ("TurnStarted", d.id), ("TurnEnded", d.id)]


def test_a_turn_with_no_final_text_ends_its_delivery_with_no_answer(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("quiet")
    runner.next_line()
    runner.turn_start("T1")
    runner.turn_complete("T1", answer="")
    runner.close(d.id, leg.END_RESOLVE)
    assert d.wait_ended(2).answer is None


def test_a_person_turn_in_the_window_is_released_by_the_later_turn_start(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("mail")
    runner.next_line()
    runner.turn_start("P")
    runner.turn_complete("P")
    runner.turn_start("D")
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_started(2)) == turns.Started("D")
    got = [(type(e).__name__, e.turn_id, opener(e)) for e in drain(events)]
    assert got == [("TurnStarted", "P", None), ("TurnEnded", "P", None),
                   ("TurnStarted", "D", d.id)]


def test_a_resolve_with_no_turn_held_reads_lost_untied(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("x")
    runner.next_line()
    runner.close(d.id, leg.END_RESOLVE)
    result = d.wait_started(2)
    assert isinstance(result, turns.Lost) and result.untied
    assert result.reason.startswith("untied")
    assert d.wait_ended(1) == result


def test_a_fail_releases_the_held_turn_and_reads_lost_untied(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("x")
    runner.next_line()
    runner.turn_start("T")
    runner.close(d.id, leg.END_FAIL, "unsettled after 5 s idle")
    result = d.wait_ended(2)
    assert isinstance(result, turns.Lost) and result.untied
    assert "unsettled after 5 s idle" in result.reason
    assert [(type(e).__name__, opener(e)) for e in drain(events)] == [
        ("TurnStarted", None)]


def test_another_plugin_drop_reads_dropped_and_releases_the_held_turn(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("x")
    runner.next_line()
    runner.turn_start("T")
    runner.close(d.id, leg.END_DROP, "some-plugin: no")
    assert bare(d.wait_started(2)) == turns.Refused("dropped")
    assert bare(d.wait_ended(1)) == turns.Refused("dropped")
    assert [(type(e).__name__, opener(e)) for e in drain(events)] == [
        ("TurnStarted", None)]


@pytest.mark.parametrize("code", ["gone", "unsupported"])
def test_a_drop_the_endpoint_did_not_record_reads_unsupported(claude, code):
    # The gate's 1 s timeout or a fault (`gone`), a missing gate (`unsupported`): the
    # runner reads the code from the drop's line. The text never ran, and `gone` is no
    # refusal a delivery reads, so either reads `unsupported`.
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("x", only_if_idle=True)
    runner.next_line()
    runner.close(d.id, leg.END_DROP, code)
    assert bare(d.wait_started(2)) == turns.Refused("unsupported")
    assert bare(d.wait_ended(1)) == turns.Refused("unsupported")


def test_the_gate_refusal_and_the_next_submit_waits_for_the_close(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("x", only_if_idle=True, refuse_draft=True)
    line = runner.next_line()
    answer = runner.enter(line["nonce"], draft=True, agents=None)
    assert answer["verdict"] == "drop" and answer["reason"] == "draft"
    assert "draft" in answer["text"]
    assert bare(d.wait_started(2)) == turns.Refused("draft")
    # The core's slot is free, but the window is not closed yet: no second submit.
    d2 = s.deliver("next")
    assert runner.no_line()
    runner.close(d.id, leg.END_DROP, answer["text"])
    line = runner.next_line()
    assert line["delivery"] == d2.id and line["kind"] == "deliver"
    assert bare(d.wait_ended(1)) == turns.Refused("draft")      # the gate's reason stands


def test_the_gate_refuses_a_start_when_a_turn_opened_since_the_read(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("x", only_if_idle=True, if_turn_number=0)
    line = runner.next_line()
    runner.turn_start("P")                       # a person's turn in the window
    answer = runner.enter(line["nonce"], draft=None, agents=None)
    assert answer == {"ok": True, "verdict": "drop", "reason": "busy-turn",
                      "text": answer["text"]}
    runner.close(d.id, leg.END_DROP, answer["text"])
    assert bare(d.wait_ended(2)) == turns.Refused("busy-turn")


def test_reports_apply_once_in_seq_order_and_a_gap_fails_the_window(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("x")
    runner.next_line()
    runner.report(leg.R_TURN_START, seq=2, turn_id="T")
    runner.report(leg.R_TURN_START, seq=2, turn_id="T")    # a resend: no second turn
    assert s.facts().turn_number == 1
    # Report 3 (say, the turn's end) never lands; 4 arrives: the window fails.
    runner.report(leg.R_SUBMIT_CLOSE, seq=4, delivery=d.id, end=leg.END_RESOLVE)
    result = d.wait_started(2)
    assert isinstance(result, turns.Lost) and result.untied


def test_a_close_after_the_window_failed_changes_nothing(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("x")
    runner.next_line()
    runner.close(d.id, leg.END_FAIL, "bound")
    runner.turn_start("late")
    runner.close(d.id, leg.END_RESOLVE)
    assert d.wait_started(1).untied
    events = watcher(s)
    runner.turn_complete("late")
    assert [(type(e).__name__, opener(e)) for e in drain(events)] == [
        ("TurnEnded", None)]


def test_reports_before_the_session_id_keep_the_turn_count(claude):
    ep, runner = claude(session=None)
    runner.turn_start("T0")                      # `claude "prompt"`: a turn before the id
    runner.session("s-5")
    ep.open()
    f = turns.find(session_id="s-5").facts()
    assert f.turn_number == 1 and f.turn_open and f.session_id == "s-5"


def test_live_facts_come_from_the_runner_and_an_unanswered_read_holds(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.agents, runner.draft = 2, True
    f = s.facts()
    assert (f.agents, f.draft) == (2, True)
    runner.agents = None                         # $.agent.list() could not be read
    assert s.facts().agents is None
    runner.agents = 0
    runner.answer_live = False
    t0 = time.monotonic()
    f = s.facts()
    assert f.draft is True and f.agents is None and time.monotonic() - t0 < 1.8
    # A start's own checks are the gate's, from what it reads at entry: an unreadable
    # subagent list counts as busy and an unreadable box holds.
    for checks, reason in (({"refuse_agents": True}, "busy-agents"),
                           ({"refuse_draft": True}, "draft")):
        d = s.deliver("x", only_if_idle=True, **checks)
        line = runner.next_line()
        answer = runner.enter(line["nonce"], draft=None, agents=None)
        assert answer["verdict"] == "drop" and answer["reason"] == reason
        assert bare(d.wait_started(1)) == turns.Refused(reason)
        runner.close(d.id, leg.END_DROP, answer["text"])


@pytest.mark.parametrize("answer", [
    {"error": "the box could not be read"},            # the runner answered with an error
    {"agents": 0, "draft": "yes"},                     # with something that can't be read
    {"agents": True, "draft": False}])
def test_a_live_answer_moxi_cannot_use_reads_failed(claude, answer):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.live_answer = answer
    f = s.facts()
    assert (f.agents, f.draft, f.box, f.live_error) == (None, True, None, "failed")
    runner.live_answer = None
    assert s.facts().live_error is None


def test_agents_maps_the_runners_list(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.agent_list = [
        {"id": "a1", "type": "Explore", "description": "find it", "status": "running"},
        {"id": "a2", "type": "general-purpose", "description": "d", "status": "pending",
         "parentId": "a1"},
        {"id": "a3", "type": "x", "description": "d", "status": "waiting"},
        {"id": "t1", "type": "teammate", "description": "d", "status": "idle",
         "teammateId": "ann@crew"},
        {"id": "a4", "type": "x", "description": "d", "status": "completed"},
        {"id": "a5", "type": "x", "description": "d", "status": "failed"},
        {"id": "a6", "type": "x", "description": "d", "status": "killed"},
        {"id": "a7", "type": "x", "description": "d", "status": "hibernating"},
    ]
    a = s.agents()
    assert a.complete
    assert [(e.id, e.kind, e.state, e.final) for e in a.entries] == [
        ("a1", "subagent", "running", False), ("a2", "subagent", "pending", False),
        ("a3", "subagent", "waiting", False), ("t1", "teammate", "idle", False),
        ("a4", "subagent", "done", True), ("a5", "subagent", "failed", True),
        ("a6", "subagent", "stopped", True), ("a7", "subagent", "unknown", None)]
    assert a.entries[0].description == "find it" and a.entries[1].parent_id == "a1"
    assert a.busy() == 3


def _transcripts(root, *agent_ids, session="s-1"):
    """The record `<root>/<session>.jsonl`, with a transcript two hours silent for each of
    `agent_ids`, its last record an `end_turn`. Returns (the record, the silent time)."""
    import json
    from datetime import datetime, timezone
    record = root / f"{session}.jsonl"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("")
    sub_dir = root / session / "subagents"
    sub_dir.mkdir(parents=True)
    old = time.time() - 2 * 3600
    for agent_id in agent_ids:
        path = sub_dir / f"agent-{agent_id}.jsonl"
        path.write_text(json.dumps({
            "type": "assistant",
            "timestamp": datetime.fromtimestamp(old, timezone.utc).isoformat(),
            "message": {"stop_reason": "end_turn", "content": []}}) + "\n")
        os.utime(path, (old, old))
    return record, old


def _stale_transcripts(runner, root, *agent_ids):
    """`_transcripts` under `root`, the record named at a ready."""
    record, old = _transcripts(root, *agent_ids)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                   "session_id": "s-1", "transcript_path": str(record)})
    return old


STALE = {"id": "old", "type": "general-purpose", "description": "d", "status": "waiting"}


class _Clock:
    """A monotonic clock the test moves."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _carrying(claude, monkeypatch, record_path=None):
    """A new endpoint whose runner, loaded again mid-turn, carries turn T1: the endpoint,
    its runner, the fake clock, every turn event emitted in order, and the ledger's open
    turn as `learn_session` found it."""
    ep, runner = claude(session=None)
    clock = _Clock()
    ep.harness.clock = clock
    ep.harness.carry_tick_s = 3600               # the test looks itself
    emitted, at_learn = [], []
    emit, learn = ep._emit, ep.learn_session
    monkeypatch.setattr(ep, "_emit", lambda ev: (emitted.append(ev), emit(ev)))
    monkeypatch.setattr(ep, "learn_session",
                        lambda sid: (at_learn.append(ep.ledger.open), learn(sid))[1])
    runner.session("s-1", transcript_path=record_path, turn_id="T1")
    ep.open()
    return ep, runner, clock, emitted, at_learn


def _turn_events(emitted):
    return [(type(e).__name__, e.turn_id, getattr(e, "outcome", None), e.deliveries)
            for e in emitted if type(e).__name__ in ("TurnStarted", "TurnEnded")]


def _assistant_end(path, stop_reason="end_turn"):
    path.write_text(json.dumps({"type": "user", "timestamp": "2026-12-01T00:00:00Z",
                                "message": {"role": "user", "content": "go"}}) + "\n"
                    + json.dumps({"type": "assistant", "timestamp": "2026-12-01T00:00:01Z",
                                  "message": {"role": "assistant",
                                              "stop_reason": stop_reason}}) + "\n")


def test_a_carried_turn_opens_before_the_session_is_known_and_ends_at_its_complete(
        claude, monkeypatch):
    ep, runner, _, emitted, at_learn = _carrying(claude, monkeypatch)
    assert at_learn[0] is not None and at_learn[0].turn_id == "T1" and at_learn[0].carried
    f = turns.find(session_id="s-1").facts()
    assert f.turn_open and f.turn.turn_id == "T1"
    runner.turn_complete("T1")
    assert _turn_events(emitted) == [("TurnStarted", "T1", None, ()),
                                     ("TurnEnded", "T1", "answer", ())]
    assert not turns.find(session_id="s-1").facts().turn_open


def test_a_turn_already_open_is_not_carried(claude):
    ep, runner = claude(session=None)
    runner.turn_start("T2")
    runner.session("s-1", turn_id="T1")
    ep.open()
    f = turns.find(session_id="s-1").facts()
    assert (f.turn_number, f.turn.turn_id, ep.ledger.open.carried) == (1, "T2", False)


def test_uncarried_ends_the_carried_turn_and_changes_no_other(claude, monkeypatch):
    ep, runner, _, emitted, _ = _carrying(claude, monkeypatch)
    runner.report(leg.R_TURN_UNCARRIED, turn_id="T0")      # not the carried one
    assert ep.ledger.open is not None
    runner.report(leg.R_TURN_UNCARRIED, turn_id="T1")
    assert ep.ledger.open is None
    assert _turn_events(emitted)[-1] == ("TurnEnded", "T1", "error", ())
    runner.turn_start("T2")
    runner.report(leg.R_TURN_UNCARRIED, turn_id="T2")      # a turn that started here
    assert ep.ledger.open.turn_id == "T2"


def test_a_newer_turn_start_ends_the_carried_turn(claude, monkeypatch):
    ep, runner, _, emitted, _ = _carrying(claude, monkeypatch)
    runner.turn_start("T2")
    assert _turn_events(emitted)[1:] == [("TurnEnded", "T1", "error", ()),
                                         ("TurnStarted", "T2", None, ())]


def test_the_carry_bound_ends_a_quiet_carried_turn_and_its_late_end_still_goes_out(
        claude, monkeypatch, tmp_path):
    record = tmp_path / "s-1.jsonl"
    _assistant_end(record, stop_reason="tool_use")       # the turn's last record runs on
    ep, runner, clock, emitted, _ = _carrying(claude, monkeypatch, str(record))
    d = turns.find(session_id="s-1").deliver("digest")
    clock.now += claude_endpoint.CARRY_QUIET_S - 1
    ep.harness.carry_tick()
    assert ep.ledger.open is not None and runner.no_line()
    clock.now += 1
    ep.harness.carry_tick()
    assert ep.ledger.open is None
    assert runner.next_line()["delivery"] == d.id        # the waiting delivery goes
    runner.turn_complete("T1")                           # its real end, after the bound's
    assert _turn_events(emitted)[1:] == [("TurnEnded", "T1", "error", ()),
                                         ("TurnEnded", "T1", "answer", ())]


def test_runner_traffic_or_a_transcript_write_keeps_a_carried_turn(
        claude, monkeypatch, tmp_path):
    record = tmp_path / "s-1.jsonl"
    _assistant_end(record, stop_reason="tool_use")
    ep, runner, clock, _, _ = _carrying(claude, monkeypatch, str(record))
    clock.now += claude_endpoint.CARRY_QUIET_S - 10
    runner.post(leg.PATH_CONTEXT, {"event": "prompt"})    # a runner ask moves it
    clock.now += 20
    ep.harness.carry_tick()
    assert ep.ledger.open is not None
    clock.now += claude_endpoint.CARRY_QUIET_S - 10
    os.utime(record, (1, 1))                              # a changed mtime, any value
    ep.harness.carry_tick()
    clock.now += 20
    ep.harness.carry_tick()
    assert ep.ledger.open is not None


@pytest.mark.parametrize("path", [leg.PATH_LIVE, leg.PATH_AGENTS, leg.PATH_RECENT])
def test_an_endpoint_answer_does_not_keep_a_carried_turn_open(
        claude, monkeypatch, path):
    ep, runner, clock, _, _ = _carrying(claude, monkeypatch)
    clock.now += claude_endpoint.CARRY_QUIET_S - 1
    runner.post(path, {"ask": 999})
    clock.now += 1
    ep.harness.carry_tick()
    assert ep.ledger.open is None


def test_a_transcript_whose_last_record_ends_the_turn_ends_the_carried_turn_once_still(
        claude, monkeypatch, tmp_path):
    record = tmp_path / "s-1.jsonl"
    _assistant_end(record)
    ep, runner, clock, emitted, _ = _carrying(claude, monkeypatch, str(record))
    clock.now += claude_endpoint.CARRY_SETTLE_S - 1
    ep.harness.carry_tick()
    assert ep.ledger.open is not None
    clock.now += 1
    ep.harness.carry_tick()
    assert ep.ledger.open is None
    assert _turn_events(emitted)[-1] == ("TurnEnded", "T1", "error", ())


def _projects_dir():
    """The `projects` folder of the Claude Code folder the test's environment places."""
    from moxi import paths
    return paths.claude_home() / "projects"


def test_a_reload_in_an_open_session_judges_on_the_new_endpoint_from_the_kept_path(
        claude, tmp_path):
    # The first endpoint learns the path at the ready, and judges.
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.agent_list = [STALE]
    _stale_transcripts(runner, tmp_path, "old")
    first = s.agents()
    assert (first.judged, first.entries[0].state) == (True, "idle")
    # The plugin is loaded again: a new endpoint, no SessionStart, so no ready. The runner
    # sends the path it kept on its session report.
    end_endpoint(ep)
    ep2, runner2 = claude(session=None)
    runner2.session("s-1", transcript_path=str(tmp_path / "s-1.jsonl"))
    ep2.open()
    assert ep2.harness.record_path == str(tmp_path / "s-1.jsonl")
    runner2.agent_list = [STALE]
    a = turns.find(session_id="s-1").agents()
    assert (a.judged, a.entries[0].state, a.busy()) == (True, "idle", 0)
    assert a.entries[0].last_write_at is not None


def test_a_new_endpoint_with_no_path_takes_the_one_record_its_session_id_names(claude):
    # The first reload after the install: the runner that was loaded never kept the path.
    record, _ = _transcripts(_projects_dir() / "-work-p", "old")
    ep, runner = claude()
    assert ep.harness.record_path is None
    runner.agent_list = [STALE]
    a = turns.find(session_id="s-1").agents()
    assert (a.judged, a.entries[0].state, a.busy()) == (True, "idle", 0)
    assert ep.harness.record_path == str(record)


@pytest.mark.parametrize("records", [0, 2])
def test_with_no_path_and_no_single_record_the_list_is_unjudged_and_never_read(
        claude, records, monkeypatch):
    for project in ("-work-a", "-work-b")[:records]:
        _transcripts(_projects_dir() / project, "old")
    read = []
    real = claude_stale._silent
    monkeypatch.setattr(claude_stale, "_silent",
                        lambda *args, **kw: read.append(args) or real(*args, **kw))
    looked = []
    real_find = claude_endpoint.find_record
    monkeypatch.setattr(claude_endpoint, "find_record",
                        lambda *args, **kw: looked.append(args) or real_find(*args, **kw))
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.agent_list = [STALE, {"id": "r", "type": "x", "description": "d",
                                 "status": "running"}]
    runner.agents = runner.agent_list            # the live facts read the same list
    for _ in range(2):
        a = s.agents()
        assert a.judged is False and a.complete
        assert [(e.state, e.last_write_at) for e in a.entries] == [("waiting", None),
                                                                   ("running", None)]
        assert a.busy() == 2 and s.facts().agents == 2
    assert ep.harness.record_path is None and read == []
    assert len(looked) == 1                      # once per session id


def test_a_list_with_no_waiting_subagent_reads_judged_with_no_path(claude):
    ep, runner = claude()
    runner.agent_list = [{"id": "r", "type": "x", "description": "d", "status": "running"}]
    a = turns.find(session_id="s-1").agents()
    assert a.judged is True and ep.harness.record_path is None


def test_the_lookup_takes_only_a_plain_file_name_under_projects_dir(tmp_path):
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path)}
    (tmp_path / "projects" / "p").mkdir(parents=True)
    (tmp_path / "projects" / "p" / "s-1.jsonl").write_text("")
    (tmp_path / "projects" / "q").mkdir()
    (tmp_path / "projects" / "q" / "s-1.jsonl").mkdir()        # a folder is no record
    assert claude_endpoint.find_record("s-1", env) == [tmp_path / "projects" / "p" / "s-1.jsonl"]
    assert claude_endpoint.find_record("../p/s-1", env) == []
    assert claude_endpoint.find_record("s-2", env) == []
    assert claude_endpoint.find_record("s-1", {"CLAUDE_CONFIG_DIR": str(tmp_path / "none")}) == []


def test_agents_judges_the_waiting_subagents_beside_the_ready_transcript(claude, tmp_path):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.agent_list = [
        {"id": "old", "type": "general-purpose", "description": "d", "status": "waiting"},
        {"id": "fork", "type": "fork", "description": "recall", "status": "waiting"},
        {"id": "new", "type": "general-purpose", "description": "d", "status": "running"}]
    a = s.agents()                               # no transcript path yet: none judged
    assert [e.state for e in a.entries] == ["waiting", "waiting", "running"]
    old = _stale_transcripts(runner, tmp_path, "old", "fork")
    a = s.agents()
    assert [(e.id, e.state, e.is_fork) for e in a.entries] == [
        ("old", "idle", False), ("fork", "waiting", True), ("new", "running", False)]
    assert abs(a.entries[0].last_write_at - old) < 1 and a.entries[1].last_write_at is None
    assert a.busy() == 2


def test_live_and_the_gate_count_the_judged_entries_and_an_integer_unjudged(
        claude, tmp_path, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    _stale_transcripts(runner, tmp_path, "old")
    stale = {"id": "old", "type": "general-purpose", "status": "waiting"}
    unseen = {"id": "unseen", "type": "general-purpose", "status": "waiting"}
    runner.agents = [stale, {"id": "done", "type": "x", "status": "completed"}]
    assert s.facts().agents == 0
    runner.agents = [stale, unseen]              # no transcript: Claude's status holds
    assert s.facts().agents == 1
    runner.agents = 1                            # an older runner's own count
    assert s.facts().agents == 1
    for agents, verdict in (([stale], "pass"), ([unseen], "drop"), (0, "pass"), (2, "drop")):
        d = s.deliver("x", only_if_idle=True, refuse_agents=True)
        line = runner.next_line()
        answer = runner.enter(line["nonce"], agents=agents)
        assert answer["verdict"] == verdict, agents
        if verdict == "pass":
            runner.close(d.id, leg.END_RESOLVE)
            runner.turn_start(f"T-{d.id}")
            runner.turn_complete(f"T-{d.id}")
        else:
            assert answer["reason"] == "busy-agents"
            runner.close(d.id, leg.END_DROP, answer["text"])
        d.wait_started(2)
    runner.agents = [stale]                      # the command's own check, before the gate
    monkeypatch.setattr(endpoint_mod, "COMMAND_RATE_S", 0.0)
    for agents, verdict in ((1, "drop"), ([stale], "pass")):
        out: queue.Queue = queue.Queue()
        threading.Thread(target=_command, args=(s, "clear", out), daemon=True).start()
        line = runner.next_line()
        answer = runner.post(leg.PATH_GATE_COMMAND, {"request": line["request"],
                                                     "agents": agents, "draft": False})
        assert answer["verdict"] == verdict, agents
        if verdict == "pass":
            runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear",
                                           "session_id": "s-1"})
            assert out.get(timeout=3) == turns.Ran("s-1")
        else:
            assert out.get(timeout=3) == turns.Refused("busy-agents")


def test_an_unread_or_late_agent_list_is_not_complete(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.agent_list = None                     # $.agent.list() could not be read
    assert s.agents().complete is False
    runner.agent_list = [{"id": "a1", "status": "running"}, {"status": "running"}]
    a = s.agents()                               # an entry with no id: not whole
    assert a.complete is False and [e.id for e in a.entries] == ["a1"]
    runner.agent_list = []
    assert s.agents().complete is True
    runner.answer_live = False
    t0 = time.monotonic()
    assert s.agents().complete is False and time.monotonic() - t0 < 1.8


def test_a_final_notice_in_an_open_turn_reads_final_at_the_next_read(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.turn_start("T1")
    runner.agent_list = [{"id": "bg", "type": "x", "description": "d", "status": "running"}]
    assert s.agents().entries[0].final is False
    # The task's notification: the engine records it completed; the turn stays open.
    runner.agent_list = [{"id": "bg", "type": "x", "description": "d",
                          "status": "completed"}]
    a = s.agents()
    assert a.entries[0].final is True and a.entries[0].state == "done"
    assert s.facts().turn_open


def test_holding_answers_the_stop_ask_within_hold_wait(claude, turns_env):
    write_config(turns_env, "[stop_handler]\nwait_ms = 300\n")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    answers = iter(["reply first", None])
    h = s.handle_stops(lambda facts: next(answers))
    time.sleep(0.1)
    stop = {"turn_id": "T", "session_id": "s-1", "stop_hook_active": False,
            "task_types": ["bash"], "crons": 0}
    assert runner.post(leg.PATH_STOP, stop)["reason"] == "reply first"
    assert runner.post(leg.PATH_STOP, {**stop, "stop_hook_active": True})["reason"] is None
    h.close()
    slow = s.handle_stops(lambda facts: time.sleep(2) or "too late")
    time.sleep(0.1)
    t0 = time.monotonic()
    assert runner.post(leg.PATH_STOP, stop)["reason"] is None
    assert time.monotonic() - t0 < 1.0               # the endpoint kept stop_handler.wait_ms
    slow.close()


def test_a_stop_listener_holds_claude_once_and_the_handler_answers_the_second_try(claude):
    listener_calls = []
    handler_calls = []

    def answer(event):
        listener_calls.append((event.event, event.turn_id))
        return "write the hand-off"

    registry = Registry((Listener(
        "sample", frozenset({"stop"}), "sample:answer", _fn=answer,
    ),))
    ep, runner = claude(registry=registry)
    session = turns.find(session_id="s-1")
    hold = session.handle_stops(lambda facts: handler_calls.append(facts) or "handler")
    time.sleep(0.1)
    stop = {"turn_id": "T", "session_id": "s-1", "stop_hook_active": False,
            "task_types": [], "crons": 0}
    try:
        assert runner.post(leg.PATH_STOP, stop)["reason"] == "write the hand-off"
        assert handler_calls == []
        # The second try ignores the listener's hold, and the handler still answers it.
        assert runner.post(leg.PATH_STOP, {**stop, "stop_hook_active": True})["reason"] \
            == "handler"
        assert listener_calls == [("stop", "T"), ("stop", "T")]
        assert [facts.stop_hook_active for facts in handler_calls] == [True]
    finally:
        hold.close()


def _ctx(event):
    return f"{event.event}:{event.source}:{event.session_id}"


SLOW_CONTEXT_STARTED = threading.Event()
SLOW_CONTEXT_RELEASE = threading.Event()
SLOW_CONTEXT_CALLS = []


def _slow_ctx(event):
    SLOW_CONTEXT_CALLS.append(event.event)
    SLOW_CONTEXT_STARTED.set()
    SLOW_CONTEXT_RELEASE.wait(2)
    return "slow context"


def test_context_asks_reach_the_listeners_and_a_clear_follows_the_id(claude):
    registry = Registry((Listener("comms", frozenset({"start", "prompt"}),
                                  f"{__name__}:_ctx"),))
    ep, runner = claude(registry=registry)
    s = turns.find(session_id="s-1")
    events = watcher(s)
    assert runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                          "session_id": "s-1"})["context"] \
        == "start:startup:s-1"
    assert runner.post(leg.PATH_CONTEXT, {"event": "prompt"})["context"] \
        == "prompt:None:s-1"
    assert runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear",
                                          "session_id": "s-2"})["context"] \
        == "start:clear:s-2"
    assert turns.find(session_id="s-2").dir == ep.dir
    assert [(type(e).__name__, e.source) for e in drain(events)] == [
        ("Ready", "startup"), ("Ready", "clear")]


def _ready(runner, source="startup", session_id="s-1", **fields):
    return runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": source,
                                          "session_id": session_id, **fields})


@pytest.mark.parametrize("said", [True, False])
def test_the_window_is_what_the_ready_said_when_it_says_true_or_false(claude, said):
    ep, runner = claude()
    _ready(runner, is_interactive=said)
    assert ep.session()["window"] is said
    assert turns.find(session_id="s-1").window is said


@pytest.mark.parametrize("said", [1, 0, "true", "yes", None, [True], {"is": True}],
                         ids=repr)
def test_a_ready_whose_word_is_no_boolean_leaves_the_window_unknown(claude, said):
    ep, runner = claude()
    _ready(runner, is_interactive=said)
    assert "window" not in ep.session()
    assert turns.find(session_id="s-1").window is None
    # The guards run as in a session with a window.
    assert ep.harness.watched is True and ep.harness.guards.watched is True


def test_a_ready_that_says_nothing_leaves_the_window_unknown(claude):
    ep, runner = claude()
    _ready(runner)
    assert "window" not in ep.session()
    assert turns.find(session_id="s-1").window is None
    assert ep.harness.watched is True and ep.harness.guards.watched is True


def test_the_window_is_unknown_before_the_first_ready(claude):
    ep, _ = claude()
    assert "window" not in ep.session()
    assert turns.find(session_id="s-1").window is None


def test_each_ready_sets_the_window_again_from_what_it_said(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    _ready(runner, is_interactive=True)
    assert s.refresh()["window"] is True and s.window is True
    _ready(runner, "clear", "s-2", is_interactive=False)
    assert s.refresh()["window"] is False and s.window is False
    _ready(runner, "compact", "s-2")
    assert "window" not in s.refresh() and s.window is None
    _ready(runner, "resume", "s-2", is_interactive="no")
    assert s.refresh().get("window") is None and s.window is None


def test_a_headless_endpoint_takes_no_window_from_its_flag(claude):
    ep, runner = claude(watched=False)
    _ready(runner)
    assert "window" not in ep.session()
    assert turns.find(session_id="s-1").window is None
    assert ep.harness.guards.watched is False
    _ready(runner, "clear", "s-2", is_interactive=False)
    assert ep.session()["window"] is False


def test_hello_json_leaves_out_the_window_and_the_guards(claude):
    ep, runner = claude()
    # A clear names a new id, so the file is written with both known.
    _ready(runner, "clear", "s-2", is_interactive=True)
    assert {"window", "guards"} <= set(ep.session())
    hello = protocol.read_hello(ep.dir)
    assert hello["session_id"] == "s-2"
    assert "window" not in hello and "guards" not in hello


def test_find_by_session_id_gives_a_session_with_the_window_and_the_guards(claude):
    ep, runner = claude()
    _ready(runner, is_interactive=True)
    s = turns.find(session_id="s-1")
    assert s.window is True
    assert s.guards == frozenset(entry["id"] for entry in runner.tables.get(timeout=2))


def test_a_late_ready_sends_a_childs_duty_line_with_the_first_prompt(claude, monkeypatch):
    from moxi_turns import report as turns_report

    duty = turns_report.Duty(child="recall", parent=None, invocation="i7", target="caller")
    monkeypatch.setenv(turns_report.REPORT_ENV, duty.stamp())
    _, runner = claude()
    late = runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                          "session_id": "s-1", "late": True})
    assert "moxi turns report" not in (late.get("context") or "")
    prompt = runner.post(leg.PATH_CONTEXT, {"event": "prompt", "text": "find it"})
    assert "moxi turns report" in prompt["context"]


def test_a_fork_start_answers_one_note_with_guard_notes_after_it(claude, monkeypatch):
    from moxi_turns import tool_list
    from moxi_turns.fork_context import FORK_OF_ENV
    from moxi_turns.guards.run import load_line

    monkeypatch.setenv(FORK_OF_ENV, "p-1")
    monkeypatch.setenv(tool_list.TOOLS_ENV, tool_list.stamp(["read"], None))
    registry = Registry((Listener("comms", frozenset({"start", "prompt"}),
                                  f"{__name__}:_ctx"),), order=("comms",))
    ep, runner = claude(registry=registry, session="f-1")
    ep.harness.guards._note("sample.guard", "it is missing")
    context = runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "fork",
                                             "session_id": "f-1"})["context"]
    assert context == listeners.JOIN.join([
        endpoint_mod.fork_note("f-1", ep.env, None),
        load_line("sample.guard", "it is missing")])
    assert context.startswith("[turns: fork of session p-1. This fork is session f-1;")


def test_a_long_context_ask_runs_once_while_the_runner_polls(claude):
    SLOW_CONTEXT_STARTED.clear()
    SLOW_CONTEXT_RELEASE.clear()
    SLOW_CONTEXT_CALLS.clear()
    registry = Registry((Listener("slow", frozenset({"prompt"}),
                                  f"{__name__}:_slow_ctx"),))
    ep, runner = claude(registry=registry)
    try:
        first = runner.post(leg.PATH_CONTEXT, {"event": "prompt", "wait_ms": 1})
        assert SLOW_CONTEXT_STARTED.wait(1)
        assert first["pending"] is True and isinstance(first["ask"], int)
        again = runner.post(leg.PATH_CONTEXT, {"ask": first["ask"], "wait_ms": 1})
        assert again == first
        SLOW_CONTEXT_RELEASE.set()
        assert runner.post(leg.PATH_CONTEXT,
                           {"ask": first["ask"], "wait_ms": 1000})["context"] \
            == "slow context"
        assert SLOW_CONTEXT_CALLS == ["prompt"]
    finally:
        SLOW_CONTEXT_RELEASE.set()


def test_an_abandoned_wake_prompt_puts_the_finding_back(claude):
    """A wake prompt the runner abandons before taking the answer puts its items back."""
    started = threading.Event()
    release = threading.Event()
    done = threading.Event()

    def block(event):
        started.set()
        release.wait(2)
        done.set()
        return "row text"

    registry = Registry((Listener("slow", frozenset({"prompt"}),
                                  f"{__name__}:block", _fn=block),))
    ep, runner = claude(registry=registry)
    try:
        ep.register_child("w1", "sub", delivery="with-prompt", late_report="wake")
        ep.place_report("w1", "kept", kind="deliver", report_kind="finding")
        line = None
        for _ in range(4):
            got = runner.next_line(timeout=2)
            if got.get("op") == "submit":
                line = got
                break
        assert line is not None and line["text"] == "Message from sub"
        assert runner.enter(line["nonce"], draft=False, agents=0)["verdict"] == "pass"
        first = runner.post(leg.PATH_CONTEXT, {
            "event": "prompt", "session_id": "s-1", "text": "Message from sub",
            "wait_ms": 50, "abandon_ms": 80})
        assert first["pending"] is True and started.wait(1)
        deadline = time.monotonic() + 1
        while ep.harness._context_tasks and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ep.harness._context_tasks == {}
        release.set()
        assert done.wait(2)
        deadline = time.monotonic() + 2
        while not ep._wake_items and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ep.after_tool("Read") == "Finding from sub:\nkept"
    finally:
        release.set()


def test_an_abandoned_context_ask_is_forgotten_at_its_bound(claude):
    SLOW_CONTEXT_STARTED.clear()
    SLOW_CONTEXT_RELEASE.clear()
    registry = Registry((Listener("slow", frozenset({"prompt"}),
                                  f"{__name__}:_slow_ctx"),))
    ep, runner = claude(registry=registry)
    try:
        first = runner.post(leg.PATH_CONTEXT,
                            {"event": "prompt", "wait_ms": 1, "abandon_ms": 20})
        assert first["pending"] is True
        deadline = time.monotonic() + 1
        while ep.harness._context_tasks and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ep.harness._context_tasks == {}
    finally:
        SLOW_CONTEXT_RELEASE.set()


#: The `load` and `ready` rows' calls: (event, session id, harness, env, cwd).
SEEN: queue.Queue = queue.Queue()


def _seen(event):
    SEEN.put((event.event, event.session_id, event.harness, event.env, event.cwd))


def _seen_calls(count, timeout=2.0):
    """The first `count` calls, then any more that come within a short wait."""
    out = [SEEN.get(timeout=timeout) for _ in range(count)]
    return out + drain(SEEN, timeout=0.3)


@pytest.fixture
def seen():
    drain(SEEN, timeout=0)
    yield SEEN
    drain(SEEN, timeout=0)


def test_load_is_raised_once_at_the_first_session_line_with_the_id(claude, seen):
    registry = Registry((Listener("launcher", frozenset({"load"}), f"{__name__}:_seen"),))
    ep, runner = claude(registry=registry)
    [(event, session_id, harness, env, cwd)] = _seen_calls(1)
    assert (event, session_id, harness, cwd) == ("load", "s-1", "claude", ep.harness.cwd)
    assert env == ep.env
    # The runner sends its line again on a reload; a later id comes with a ready.
    runner.session("s-1")
    runner.session("s-2")
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear",
                                   "session_id": "s-3"})
    assert drain(seen) == []


def test_a_session_line_with_no_id_raises_no_load_and_the_ready_raises_it_first(
        claude, seen, monkeypatch):
    registry = Registry((Listener("launcher", frozenset({"load", "ready"}),
                                  f"{__name__}:_seen"),))
    raised = []
    launch = listeners._launch

    def record(chosen, event, after=None):
        raised.append(event.event)
        return launch(chosen, event, after)

    monkeypatch.setattr(listeners, "_launch", record)
    ep, runner = claude(registry=registry, session=None)
    runner.report(leg.R_SESSION, session_id=None, mod_version="0.1.0")
    assert drain(seen) == [] and raised == []
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                   "session_id": "s-1"})
    assert raised == ["load", "ready"]
    calls = _seen_calls(2)
    assert sorted((c[0], c[1]) for c in calls) == [("load", "s-1"), ("ready", "s-1")]
    runner.session("s-1")
    assert drain(seen) == [] and raised == ["load", "ready"]


def _command(s, name, out):
    out.put(s.command(name, timeout_s=5))


def test_clear_runs_through_the_gate_and_reads_ran_with_the_new_id(claude, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "clear", out), daemon=True).start()
    line = runner.next_line()
    assert line["op"] == "command" and line["name"] == "clear"
    assert runner.post(leg.PATH_GATE_COMMAND, {"request": line["request"], "agents": 0,
                                               "draft": False})["verdict"] == "pass"
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear",
                                   "session_id": "s-2"})
    assert out.get(timeout=3) == turns.Ran("s-2")


def test_the_gate_refuses_a_command_on_a_draft(claude, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "clear", out), daemon=True).start()
    line = runner.next_line()
    answer = runner.post(leg.PATH_GATE_COMMAND, {"request": line["request"], "agents": 0,
                                                 "draft": True})
    assert answer["verdict"] == "drop" and answer["reason"] == "draft"
    assert out.get(timeout=3) == turns.Refused("draft")


@pytest.mark.parametrize("exits", [True, False])
def test_exit_reads_ran_only_once_the_harness_process_is_gone(claude, monkeypatch, exits):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit")
    monkeypatch.setattr(client, "EXIT_BOUND_S", 0.5)
    harness_proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        ep, runner = claude(pid=harness_proc.pid)
        s = turns.find(session_id="s-1")
        out: queue.Queue = queue.Queue()
        threading.Thread(target=_command, args=(s, "exit", out), daemon=True).start()
        line = runner.next_line()
        assert runner.post(leg.PATH_GATE_COMMAND, {"request": line["request"],
                                                   "agents": 0,
                                                   "draft": False})["verdict"] == "pass"
        if exits:
            harness_proc.kill()
            harness_proc.wait()
            assert out.get(timeout=3) == turns.Ran(None)
        else:
            # A reload's SIGTERM, or an exit held: the process lives on.
            assert out.get(timeout=3) == turns.Failed("not-exited")
    finally:
        harness_proc.kill()
        harness_proc.wait()


def test_a_fork_goes_on_a_line_and_its_reports_start_and_end_it(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.fork("recall what we said", by="memory", ref="r-1")
    assert runner.next_line() == {"op": "fork", "delivery": d.id,
                                  "text": "recall what we said"}
    runner.report(leg.R_FORK_STARTED, delivery=d.id, agent_id="agent-7")
    started = d.wait_started(2)
    assert isinstance(started, turns.Started) and started.agent_id == "agent-7"
    assert started.turn_id is None
    runner.report(leg.R_FORK_DONE, delivery=d.id, answer="two points", reason="answer",
                  is_aborted=False)
    ended = d.wait_ended(2)
    assert isinstance(ended, turns.Ended)
    assert (ended.turn_id, ended.outcome, ended.answer) == (None, "answer", "two points")


def test_a_further_round_goes_on_a_fork_continue_line_naming_the_agent(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.fork("recall", by="memory")
    runner.next_line()
    runner.report(leg.R_FORK_STARTED, delivery=d.id, agent_id="agent-7")
    runner.report(leg.R_FORK_DONE, delivery=d.id, answer="one", reason="answer",
                  is_aborted=False)
    d.wait_ended(2)
    r = s.fork_continue(d.id, "go on")
    assert runner.next_line() == {"op": "fork.continue", "delivery": r.id,
                                  "agent_id": "agent-7", "text": "go on"}
    runner.report(leg.R_FORK_STARTED, delivery=r.id, agent_id="agent-7")
    runner.report(leg.R_FORK_DONE, delivery=r.id, answer="two", reason="answer",
                  is_aborted=False)
    assert r.wait_ended(2).answer == "two"


def test_the_askers_round_bound_rides_on_the_fork_and_fork_continue_lines(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.fork("recall", by="memory", round_timeout_s=1800)
    assert runner.next_line() == {"op": "fork", "delivery": d.id, "text": "recall",
                                  "round_timeout_ms": 1_800_000}
    runner.report(leg.R_FORK_STARTED, delivery=d.id, agent_id="agent-7")
    runner.report(leg.R_FORK_DONE, delivery=d.id, answer="one", reason="answer",
                  is_aborted=False)
    d.wait_ended(2)
    r = s.fork_continue(d.id, "go on", round_timeout_s=2.5)
    assert runner.next_line() == {"op": "fork.continue", "delivery": r.id,
                                  "agent_id": "agent-7", "text": "go on",
                                  "round_timeout_ms": 2500}


def test_a_fork_round_that_ended_in_an_error_or_with_no_text_reads_so(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.fork("recall", by="memory")
    runner.next_line()
    runner.report(leg.R_FORK_STARTED, delivery=d.id, agent_id="agent-7")
    runner.report(leg.R_FORK_DONE, delivery=d.id, answer="", reason="error",
                  is_aborted=False)
    ended = d.wait_ended(2)
    assert (ended.outcome, ended.answer) == ("error", None)


@pytest.mark.parametrize("reason, read", [
    ("denied: too many agents", "denied: too many agents"),
    ("gone: the warm-up did not complete within 30 s",
     "gone: the warm-up did not complete within 30 s"),
    ("something else", "gone: something else"),
])
def test_a_lost_fork_reads_lost_denied_or_gone(claude, reason, read):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.fork("recall", by="memory")
    runner.next_line()
    runner.report(leg.R_FORK_LOST, delivery=d.id, reason=reason)
    assert bare(d.wait_started(2)) == turns.Lost(read)
    assert bare(d.wait_ended(2)) == turns.Lost(read)


def test_a_fork_report_for_no_open_fork_changes_nothing(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    other = s.deliver("hello")
    runner.next_line()
    # A fork report naming a delivery that is no fork is logged and changes nothing.
    runner.report(leg.R_FORK_LOST, delivery=other.id, reason="gone: no")
    runner.report(leg.R_FORK_DONE, delivery="nobody", answer="x", reason="answer")
    with pytest.raises(TimeoutError):
        other.wait_started(0.2)
    d = s.fork("recall", by="memory")
    runner.next_line()
    runner.report(leg.R_FORK_DONE, delivery=d.id, answer="first", reason="answer",
                  is_aborted=False)
    assert d.wait_ended(2).answer == "first"
    # A second end for a settled fork changes nothing.
    runner.report(leg.R_FORK_LOST, delivery=d.id, reason="gone: late")
    assert d.wait_ended(2).answer == "first"


def test_a_checked_fork_decision_replays_and_retry_waits_for_hook_release(
        claude, tmp_path):
    ep, runner = claude()
    spec = {"invocation": "checked-1", "child": "reviewer", "fields": ["found"],
            "references": [], "tries": 1, "nothing_found": "NOTHING",
            "deliver_nothing_found": False, "cwd": str(tmp_path)}
    ep.register_child("checked-1", "reviewer", delivery="while-running", launch_s=30)
    d = ep.fork("check it", by="launcher", name="reviewer", fresh=True, report=spec)
    ep.invocations.launched("checked-1", d.id)
    assert runner.next_line()["delivery"] == d.id
    runner.report(leg.R_FORK_STARTED, delivery=d.id, agent_id="agent-1")
    body = {"seq": 20, "kind": leg.R_FORK_DONE, "delivery": d.id,
            "answer": "missing", "reason": "answer", "is_aborted": False}
    first = runner.post(leg.PATH_REPORT, body)
    assert first["fork"] == {"delivery": d.id, "decision": "retry"}
    assert runner.no_line()
    assert runner.post(leg.PATH_REPORT, body) == first
    assert runner.no_line()
    runner.report(leg.R_FORK_RELEASED, seq=21, delivery=d.id)
    retry = runner.next_line()
    assert retry["op"] == leg.LINE_FORK_CONTINUE
    assert retry["agent_id"] == "agent-1" and "missing field" in retry["text"]
    runner.report(leg.R_FORK_STARTED, seq=22, delivery=retry["delivery"],
                  agent_id="agent-1")
    accepted = runner.report(leg.R_FORK_DONE, seq=23, delivery=retry["delivery"],
                             answer="found: yes", reason="answer", is_aborted=False)
    assert accepted["fork"] == {"delivery": retry["delivery"],
                                 "decision": "accepted"}
    runner.report(leg.R_FORK_RELEASED, seq=24, delivery=retry["delivery"])
    assert ep.wait(d.id, "ended", 2).answer == "found: yes"


def test_a_fork_started_with_no_agent_id_is_a_bad_report(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.fork("recall", by="memory")
    runner.next_line()
    status, body = post(runner.mod_sock, leg.PATH_REPORT,
                        {"seq": 99, "kind": leg.R_FORK_STARTED, "delivery": d.id})
    assert status == 400 and "agent_id" in body["error"]


def test_steer_appends_and_a_failed_append_refuses_idle(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.turn_start("T")
    d = s.steer("also this")
    assert runner.next_line() == {"op": "append", "delivery": d.id, "text": "also this"}
    with pytest.raises(TimeoutError):
        d.wait_started(0.2)                      # started only at the runner's word
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    assert bare(d.wait_started(1)) == turns.Started("T")
    d = s.steer("and this")
    assert runner.next_line()["delivery"] == d.id
    runner.report(leg.R_APPEND_FAILED, delivery=d.id, reason="no turn running")
    assert bare(d.wait_ended(1)) == turns.Refused("idle")


def _ids(event):
    return [(r.id, r.how) for r in event.deliveries]


def test_a_steer_held_at_its_turns_end_opens_a_turn_of_its_own(claude):
    from moxi_turns.claude_endpoint import HELD_PROMPT

    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    runner.turn_start("T1")
    d = s.steer("the word is KIWI", ref="r-1", by="comms", senders=["ann"])
    runner.next_line()
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    assert bare(d.wait_started(1)) == turns.Started("T1")
    # The runner reads the note unsent: held, ahead of the turn's end.
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.turn_complete("T1", answer="the essay")
    line = runner.next_line()
    # The held note comes with the next request, so the prompt does not repeat it.
    assert line == {"op": "submit", "delivery": d.id, "kind": "deliver",
                    "text": HELD_PROMPT, "nonce": line["nonce"], "note": "the word is KIWI"}
    with pytest.raises(TimeoutError):
        d.wait_ended(0.1)                        # the first turn's end does not settle it
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.turn_start("T2")
    runner.close(d.id, leg.END_RESOLVE)
    runner.turn_complete("T2", answer="KIWI")
    assert bare(d.wait_ended(2)) == turns.Ended("T2", "answer", answer="KIWI")
    assert d.wait_ended(0).ref == "r-1"
    got = [e for e in drain(events) if type(e).__name__ != "Ready"]
    assert [type(e).__name__ for e in got] == ["TurnStarted", "TurnSteered", "TurnEnded",
                                               "TurnStarted", "TurnEnded"]
    assert _ids(got[2]) == []                    # T1 ends without naming the held steer
    assert _ids(got[3]) == [(d.id, "opened")] and got[3].turn_id == "T2"
    assert _ids(got[4]) == [(d.id, "opened")]


def _held_turn(runner, d, text, turn_id):
    """`d`, the held steer of `text`, opens `turn_id`."""
    line = runner.next_line()
    assert line["delivery"] == d.id and line["note"] == text
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.turn_start(turn_id)
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_started(2)) == turns.Started(turn_id)


def test_a_held_steer_its_own_turn_missed_opens_one_more_turn_once(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    runner.turn_start("T1")
    d = s.steer("the word is PLUM")
    runner.next_line()
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.turn_complete("T1", answer="the essay")
    _held_turn(runner, d, "the word is PLUM", "T2")
    # A compaction inside T2's first request dropped the note: held again, ahead of T2's end.
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.turn_complete("T2", answer="which note?")
    with pytest.raises(TimeoutError):
        d.wait_ended(0.1)                        # T2's end does not settle it
    _held_turn(runner, d, "the word is PLUM", "T3")
    # Missed again: nothing more opens, and the steer ends with T3.
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.turn_complete("T3", answer="PLUM")
    assert bare(d.wait_ended(2)) == turns.Ended("T3", "answer", answer="PLUM")
    assert runner.no_line()
    got = [e for e in drain(events) if type(e).__name__ != "Ready"]
    assert [(type(e).__name__, e.turn_id) for e in got] == [
        ("TurnStarted", "T1"), ("TurnSteered", "T1"), ("TurnEnded", "T1"),
        ("TurnStarted", "T2"), ("TurnEnded", "T2"), ("TurnStarted", "T3"),
        ("TurnEnded", "T3")]
    assert _ids(got[3]) == [(d.id, "opened")] and got[3].turn_id == "T2"
    assert _ids(got[4]) == []                    # T2 ends without naming the steer
    assert _ids(got[5]) == _ids(got[6]) == _ids(got[3])     # T3 opens and ends with it


def test_a_held_steer_its_own_turn_carried_ends_with_that_turn(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.turn_start("T1")
    d = s.steer("the word is KIWI")
    runner.next_line()
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.turn_complete("T1", answer="the essay")
    _held_turn(runner, d, "the word is KIWI", "T2")
    runner.turn_complete("T2", answer="KIWI")    # no word from the runner: carried
    assert bare(d.wait_ended(2)) == turns.Ended("T2", "answer", answer="KIWI")
    assert runner.no_line()


def test_the_prompt_listeners_read_a_held_steers_text_as_its_turns_prompt(claude):
    from moxi_turns.claude_endpoint import HELD_PROMPT

    events = []
    ep, runner = claude(registry=Registry((Listener("sample", frozenset({"prompt"}),
                                                    "sample.module:answer",
                                                    _fn=events.append),)))
    s = turns.find(session_id="s-1")
    runner.turn_start("T1")
    d = s.steer("the word is KIWI", by="comms", senders=["ann"])
    runner.next_line()
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.turn_complete("T1", answer="the essay")
    line = runner.next_line()
    assert line["text"] == HELD_PROMPT           # the model reads the held note once
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.post(leg.PATH_CONTEXT, {"event": "prompt", "session_id": "s-1",
                                   "text": HELD_PROMPT, "origin": None, "opens": True})
    assert [(e.text, e.delivery_by, e.delivery_senders, e.opens) for e in events] == [
        ("the word is KIWI", "comms", ("ann",), True)]


def test_a_steer_a_request_carried_starts_no_turn(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.turn_start("T1")
    d = s.steer("the word is FIG")
    runner.next_line()
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    runner.turn_complete("T1", answer="FIG")
    assert bare(d.wait_ended(2)) == turns.Ended("T1", "answer", answer="FIG")
    assert runner.no_line()
    assert not s.facts().turn_open


def test_a_steer_held_in_place_of_done_opens_a_turn_once_the_turn_ended(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.turn_start("T1")
    d = s.steer("late note")
    runner.next_line()
    runner.turn_complete("T1", answer="done")
    # The append resolved after the turn's end: held, with no append.done before it.
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    line = runner.next_line()
    assert line["op"] == "submit" and line["delivery"] == d.id
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.turn_start("T2")
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_started(2)) == turns.Started("T2")


def test_a_held_steer_goes_ahead_of_a_delivery_queued_behind_its_turn(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.turn_start("T1")
    queued = s.deliver("plain mail")
    d = s.steer("held note")
    runner.next_line()
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.turn_complete("T1", answer="x")
    assert runner.next_line()["delivery"] == d.id
    assert runner.no_line()                      # one window at a time
    with pytest.raises(TimeoutError):
        queued.wait_started(0.1)


def test_a_late_held_steer_that_a_queued_delivery_carried_ends_with_that_turn(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    runner.turn_start("T1")
    queued = s.deliver("plain mail")
    d = s.steer("late note", ref="r-1")
    runner.next_line()
    runner.turn_complete("T1", answer="x")
    mail = runner.next_line()                    # the queued delivery goes first
    assert mail["delivery"] == queued.id and "note" not in mail
    # The append resolved after T1's end, once the delivery was already on its way.
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    assert runner.no_line()                      # one window at a time
    assert runner.enter(mail["nonce"])["verdict"] == "pass"
    runner.turn_start("T2")
    runner.close(queued.id, leg.END_RESOLVE)
    runner.turn_complete("T2", answer="mail and note answered")
    line = runner.next_line()
    assert line["delivery"] == d.id and line["note"] == "late note"
    # The delivery's request carried the note: the runner submits nothing.
    runner.close(d.id, leg.END_CARRIED)
    assert bare(d.wait_ended(2)) == turns.Ended("T2", "answer",
                                                answer="mail and note answered")
    assert runner.no_line()
    assert not s.facts().turn_open
    got = [e for e in drain(events) if type(e).__name__ != "Ready"]
    assert [type(e).__name__ for e in got] == ["TurnStarted", "TurnEnded", "TurnStarted",
                                               "TurnEnded"]


def test_a_held_steer_that_the_open_turn_carries_joins_it_as_a_steer(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    runner.turn_start("T1")
    d = s.steer("held note")
    runner.next_line()
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.turn_complete("T1", answer="x")
    line = runner.next_line()
    assert line["delivery"] == d.id
    # The person's prompt started a turn before the runner read the line.
    runner.turn_start("T2")
    runner.close(d.id, leg.END_CARRIED)
    assert bare(d.wait_started(2)) == turns.Started("T2")
    with pytest.raises(TimeoutError):
        d.wait_ended(0.1)
    runner.turn_complete("T2", answer="noted")
    assert bare(d.wait_ended(2)) == turns.Ended("T2", "answer", answer="noted")
    got = [e for e in drain(events) if type(e).__name__ != "Ready"]
    assert [type(e).__name__ for e in got] == ["TurnStarted", "TurnSteered", "TurnEnded",
                                               "TurnStarted", "TurnSteered", "TurnEnded"]
    assert got[3].turn_id == "T2" and _ids(got[3]) == []   # the person's turn
    assert _ids(got[5]) == [(d.id, "steered")]


def test_a_carried_close_for_a_delivery_that_is_no_held_steer_reads_lost(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("plain")
    runner.next_line()
    runner.close(d.id, leg.END_CARRIED)
    got = bare(d.wait_ended(2))
    assert isinstance(got, turns.Lost) and got.reason.startswith("untied")


def test_a_held_report_for_a_settled_steer_or_a_delivery_changes_nothing(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    runner.turn_start("T1")
    d = s.steer("carried")
    runner.next_line()
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    runner.turn_complete("T1", answer="x")
    assert bare(d.wait_ended(2)) == turns.Ended("T1", "answer", answer="x")
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.report(leg.R_APPEND_HELD, delivery="nobody")
    assert runner.no_line()
    assert bare(d.wait_ended(0)) == turns.Ended("T1", "answer", answer="x")


def test_the_endpoint_end_releases_a_held_turn_then_answers_lost(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("x")
    runner.next_line()
    runner.turn_start("T")
    ep.stop("SIGTERM: Claude Code ended the endpoint")
    got = [(type(e).__name__, opener(e)) for e in drain(events)]
    assert got[:2] == [("TurnStarted", None), ("Gone", None)]
    lost = ep.wait(d.id, "ended", 0)
    assert isinstance(lost, turns.Lost) and not lost.untied


def test_a_bad_request_is_answered_400_and_the_leg_lives(claude):
    ep, runner = claude()
    status, answer = post(runner.mod_sock, leg.PATH_REPORT, {"seq": 1, "kind": "nonsense"})
    assert status == 400 and answer["ok"] is False
    status, _ = post(runner.mod_sock, "/nowhere", {})
    assert status == 404
    assert turns.find(session_id="s-1").facts().session_id == "s-1"


def test_a_window_the_runner_never_closes_expires_and_frees_the_next(claude):
    ep, runner = claude()
    ep.pending_ttl_s = 0.3
    s = turns.find(session_id="s-1")
    d1 = s.deliver("one")
    runner.next_line()
    result = d1.wait_started(3)
    assert isinstance(result, turns.Lost) and result.reason.startswith("expired")
    d2 = s.deliver("two")
    assert runner.next_line()["delivery"] == d2.id


# -- entry (a runner prompt enters only as the open window's, admitted once) -----------


def test_each_window_has_a_random_nonce(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    nonces = []
    for _ in range(3):
        d = s.deliver("x")
        line = runner.next_line()
        nonces.append(line["nonce"])
        runner.close(d.id, leg.END_FAIL, "test")
    assert len(set(nonces)) == 3
    assert all(len(n) == 32 and int(n, 16) >= 0 for n in nonces)      # 128 bits, hex


def test_a_deliver_is_admitted_once_with_the_open_windows_nonce(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("mail")
    line = runner.next_line()
    assert runner.enter(line["nonce"]) == {"ok": True, "verdict": "pass"}
    again = runner.enter(line["nonce"])          # the same window cannot admit twice
    assert again["verdict"] == "drop" and again["reason"] == leg.LATE
    runner.turn_start("T")
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_started(2)) == turns.Started("T")


def test_a_nonce_no_window_of_this_endpoint_names_is_dropped_late(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("mail")
    runner.next_line()
    answer = runner.enter("0" * 32)              # an earlier endpoint's window, say
    assert answer["verdict"] == "drop" and answer["reason"] == leg.LATE
    assert answer["text"] == "moxi-turns-gate: a late prompt was dropped (late)"
    with pytest.raises(TimeoutError):
        d.wait_started(0.1)                      # the open window is untouched


def test_a_prompt_entering_after_the_bound_failed_its_window_is_dropped(claude):
    # A /config dialog holds the submit; the bound reports at 5 s, the window
    # fails and reads Lost; when the dialog closes the prompt enters with the closed
    # window's nonce and is dropped, so its text never runs.
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("mail")
    line = runner.next_line()
    runner.bound(d.id)
    result = d.wait_started(2)
    assert isinstance(result, turns.Lost) and result.untied
    assert "unsettled after 5000 ms" in result.reason
    answer = runner.enter(line["nonce"])
    assert answer["verdict"] == "drop" and answer["reason"] == leg.LATE
    runner.close(d.id, leg.END_DROP, leg.LATE)   # its settle, after the window closed
    assert d.wait_ended(1) == result             # the answer given stands
    assert drain(events) == []                   # no turn ran


def test_a_start_entering_after_its_window_failed_never_runs_unchecked(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("go", only_if_idle=True, if_turn_number=0)
    line = runner.next_line()
    runner.bound(d.id)
    assert d.wait_started(2).untied
    answer = runner.enter(line["nonce"])
    assert answer["verdict"] == "drop" and answer["reason"] == leg.LATE


def test_the_rehanded_text_runs_once(claude):
    # Window A fails behind the dialog; the caller hands the text again as B. When the
    # dialog closes A's prompt names a closed window and is dropped, B's is admitted.
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    a = s.deliver("same text")
    line_a = runner.next_line()
    runner.bound(a.id)
    assert a.wait_started(2).untied
    b = s.deliver("same text")
    line_b = runner.next_line()
    assert line_b["text"] == line_a["text"] and line_b["nonce"] != line_a["nonce"]
    assert runner.enter(line_a["nonce"])["reason"] == leg.LATE
    runner.close(a.id, leg.END_DROP, leg.LATE)   # A's settle while B is open: keyed to A
    assert runner.enter(line_b["nonce"])["verdict"] == "pass"
    runner.turn_start("TB")
    runner.close(b.id, leg.END_RESOLVE)
    assert bare(b.wait_started(2)) == turns.Started("TB")


def test_the_bound_after_admission_changes_nothing(claude):
    # Admission and the bound are decided in arrival order: ask first, the bound's report
    # is ignored and the window waits for the settle (settings hooks after the gate).
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("mail")
    line = runner.next_line()
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.bound(d.id)
    with pytest.raises(TimeoutError):
        d.wait_started(0.2)
    d2 = s.deliver("next")
    assert runner.no_line()                      # the window is still open
    runner.turn_start("T")
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_started(2)) == turns.Started("T")
    runner.turn_complete("T")
    assert runner.next_line()["delivery"] == d2.id


def test_the_gate_dropping_an_admitted_prompt_reads_unsupported(claude):
    # The endpoint admitted it, but the answer missed the gate's 1 s: the gate drops it
    # `gone`, and the admitted window closes by that drop. The text never ran.
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("mail")
    line = runner.next_line()
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.close(d.id, leg.END_DROP, "gone")
    assert bare(d.wait_ended(2)) == turns.Refused("unsupported")


def test_a_lost_report_fails_even_an_admitted_window(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    d = s.deliver("mail")
    line = runner.next_line()
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.report(leg.R_TURN_START, seq=9, turn_id="T")   # reports 2-8 never landed
    assert d.wait_started(2).untied


def test_an_admitted_window_closes_at_the_core_expiry_and_frees_the_slot(claude):
    # The liveness bound of an admitted window is the core's
    # PENDING_TTL_S. At it the window closes, its held turn goes out as the person's,
    # and the next submit is handed over.
    ep, runner = claude()
    ep.pending_ttl_s = 0.4
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d1 = s.deliver("one")
    line = runner.next_line()
    assert runner.enter(line["nonce"])["verdict"] == "pass"
    runner.turn_start("P")                       # a turn held in the window
    runner.turn_complete("P")
    result = d1.wait_started(3)
    assert isinstance(result, turns.Lost) and result.reason.startswith("expired")
    got = [(type(e).__name__, e.turn_id, opener(e)) for e in drain(events)]
    assert got == [("TurnStarted", "P", None), ("TurnEnded", "P", None)]
    d2 = s.deliver("two")
    assert runner.next_line()["delivery"] == d2.id
    assert runner.enter(line["nonce"])["reason"] == leg.LATE


def _gate_pass(runner, line):
    assert runner.post(leg.PATH_GATE_COMMAND, {"request": line["request"], "agents": 0,
                                               "draft": False})["verdict"] == "pass"


def _done(runner, line, **fields):
    runner.report(leg.R_COMMAND_DONE, **{"request": line["request"], "state": "ran",
                                         "reason": None, "new_session_id": None, **fields})


def test_compact_runs_through_the_gate_and_settles_at_its_session_start(claude,
                                                                        monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "compact")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "compact", out), daemon=True).start()
    line = runner.next_line()
    assert line == {"op": "command", "request": line["request"], "name": "compact",
                    "stop_shells": False}
    _gate_pass(runner, line)
    _done(runner, line, new_session_id="s-1")
    assert out.empty() and not _settles(out)   # the call's return alone settles nothing
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "compact",
                                   "session_id": "s-1"})
    assert out.get(timeout=3) == turns.Ran(None)


def _record(session_id):
    from moxi_turns import commandlog

    path = commandlog.store_dir() / commandlog.file_name(session_id)
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_the_command_record_has_a_taken_and_a_settled_line_per_command(claude, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "clear", out), daemon=True).start()
    line = runner.next_line()
    taken = _record("s-1")
    assert [(x["line"], x["request"], x["command"]) for x in taken] == [
        ("taken", line["request"], "clear")]
    _gate_pass(runner, line)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear",
                                   "session_id": "s-2"})
    assert out.get(timeout=3) == turns.Ran("s-2")
    got = _record("s-1")
    assert [x["line"] for x in got] == ["taken", "settled"]
    assert got[1]["result"] == {"kind": "ran", "new_session_id": "s-2", "shells": None,
                                "warning": None}


def test_a_command_the_runner_never_runs_leaves_only_its_taken_line(claude, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "compact")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "compact", out), daemon=True).start()
    line = runner.next_line()
    _gate_pass(runner, line)
    assert not _settles(out)
    got = _record("s-1")
    assert [(x["line"], x["request"]) for x in got] == [("taken", line["request"])]


def test_a_command_refused_at_the_gate_settles_refused_in_the_record(claude, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "clear", out), daemon=True).start()
    line = runner.next_line()
    runner.post(leg.PATH_GATE_COMMAND, {"request": line["request"], "agents": 0,
                                        "draft": True})
    assert out.get(timeout=3) == turns.Refused("draft")
    got = _record("s-1")
    assert [x["line"] for x in got] == ["taken", "settled"]
    assert got[1]["result"] == {"kind": "refused", "reason": "draft"}


def test_a_command_open_when_the_endpoint_ends_settles_failed_in_the_record(claude,
                                                                         monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "compact")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "compact", out), daemon=True).start()
    line = runner.next_line()
    _gate_pass(runner, line)
    ep.stop("SIGTERM: Claude Code ended the endpoint")
    assert out.get(timeout=3) == turns.Failed("SIGTERM: Claude Code ended the endpoint")
    got = _record("s-1")
    assert [(x["line"], x["request"]) for x in got] == [("taken", line["request"]),
                                                       ("settled", line["request"])]
    assert got[1]["result"] == {"kind": "failed",
                                "reason": "SIGTERM: Claude Code ended the endpoint"}


def test_a_command_that_expires_before_its_hand_off_has_a_settled_line_alone(claude,
                                                                            monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "compact")
    ep, runner = claude()
    ep.pending_ttl_s = 0.3
    s = turns.find(session_id="s-1")
    held = threading.Event()
    ep._worker.put(lambda: held.wait(5))        # hold the worker before the hand-off
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "compact", out), daemon=True).start()
    try:
        result = out.get(timeout=4)
    finally:
        held.set()
    assert isinstance(result, turns.Failed)
    assert result.reason.startswith(endpoint_mod.EXPIRED)
    got = _record("s-1")
    assert [(x["line"], x["taken"], x["command"]) for x in got] == [
        ("settled", False, "compact")]
    assert got[0]["session"] == "s-1" and got[0]["result"] == {"kind": "failed",
                                                               "reason": result.reason}


def _settles(out, timeout=0.3):
    try:
        out.put(out.get(timeout=timeout))
        return True
    except queue.Empty:
        return False


def test_a_clear_with_stop_shells_settles_at_the_stop_report_not_its_session_start(
        claude, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: out.put(s.command("clear", stop_shells=True,
                                                      timeout_s=5)), daemon=True).start()
    line = runner.next_line()
    assert line["name"] == "clear" and line["stop_shells"] is True
    _gate_pass(runner, line)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear",
                                   "session_id": "s-2"})
    assert not _settles(out)
    _done(runner, line, new_session_id="s-2", shells={
        "stopped": ["b1"], "left": [{"id": "m1", "why": "timeout"}], "complete": False})
    assert out.get(timeout=3) == turns.Ran("s-2", turns.Shells(
        ("b1",), (turns.LeftShell("m1", "timeout"), turns.LeftShell(None, "unlisted")),
        complete=False))


@pytest.mark.parametrize("shells,expected", [
    ({"stopped": [], "left": [], "complete": True}, turns.Shells((), (), complete=True)),
    ("garbage", turns.Shells((), (turns.LeftShell(None, "unlisted"),), complete=False)),
    (None, turns.Shells((), (turns.LeftShell(None, "unlisted"),), complete=False)),
])
def test_a_compact_with_stop_shells_settles_at_the_later_of_ready_and_report(
        claude, monkeypatch, shells, expected):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "compact")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: out.put(s.command("compact", stop_shells=True,
                                                      timeout_s=5)), daemon=True).start()
    line = runner.next_line()
    _gate_pass(runner, line)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "compact",
                                   "session_id": "s-1"})
    assert not _settles(out)
    _done(runner, line, **({} if shells is None else {"shells": shells}))
    assert out.get(timeout=3) == turns.Ran(None, expected)


def test_a_stop_the_runner_turned_down_reads_unsupported(claude, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear")
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: out.put(s.command("clear", stop_shells=True,
                                                      timeout_s=5)), daemon=True).start()
    line = runner.next_line()
    runner.report(leg.R_COMMAND_DONE, request=line["request"], state="refused",
                  reason="unsupported", new_session_id=None)
    assert out.get(timeout=3) == turns.Refused("unsupported")


# -- mod.sock's path ------------------------------------------------------------------

def test_mod_sock_sits_in_the_endpoint_dir_when_its_path_is_short(turns_env):
    from moxi_turns.claude_endpoint import mod_sock_path

    ep = Endpoint(ClaudeHarness(open(os.devnull, "wb"), pid=os.getpid()), registry=Registry())
    assert mod_sock_path(ep) == str(ep.dir / protocol.MOD_SOCK)


@pytest.mark.skipif(sys.platform == "win32", reason="no Unix socket paths on Windows")
def test_a_long_runtime_root_puts_mod_sock_on_the_short_path_and_the_endpoint_starts(
        turns_env, monkeypatch):
    from moxi import paths

    from moxi_turns.claude_endpoint import mod_sock_path

    long_root = turns_env / ("r" * 60) / ("u" * 60)
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(long_root))
    short_root = turns_env / "s"           # short, and the test's own, never /tmp itself
    short_root.mkdir()
    monkeypatch.setattr(paths, "_SHORT_ROOT", str(short_root))
    r, w = pipe_pair()
    harness = ClaudeHarness(w, pid=os.getpid())
    ep = Endpoint(harness, registry=Registry())
    assert len(os.fsencode(str(ep.dir / protocol.MOD_SOCK))) >= paths.SOCKET_MAX
    ep.prepare()
    sock = mod_sock_path(ep)
    assert sock.startswith(str(short_root / f"moxi-{os.getuid()}") + os.sep)
    assert len(os.fsencode(sock)) < paths.SOCKET_MAX
    harness.serve(sock)
    try:
        runner = FakeRunner(r)
        harness.first_line()
        assert runner.wait_first()["mod_sock"] == sock
        runner.session("s-long")
        ep.open()
        assert [s.session_id for s in turns.sessions()] == ["s-long"]
    finally:
        ep.stop("the test ended")
        w.close()
    assert not os.path.lexists(sock)
    assert not ep.dir.exists()


def test_after_tool_floors_usage_and_the_prompt_through_the_leg(claude):
    import listener_targets

    listener_targets.CALLS.clear()
    listener_targets.FLOOR["value"] = 30_000
    registry = Registry((
        Listener("usage", frozenset({"after-tool"}), "listener_targets:after",
                 "listener_targets:floor"),
        Listener("usage", frozenset({"prompt", "usage"}), "listener_targets:seen")))
    ep, runner = claude(registry=registry)
    first = runner.first
    assert first["floors"] == {"listener_targets:after": 0}
    assert first["after_tool_wait_ms"] == 300
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                   "session_id": "s-1", "transcript_path": "/p/s-1.jsonl"})
    # The floors line went out before the ready's answer.
    assert runner.next_line(timeout=0.1) == {"op": "floors",
                                             "rows": {"listener_targets:after": 30_000}}
    assert ep.harness.record_path == "/p/s-1.jsonl"
    answer = runner.post(leg.PATH_AFTER_TOOL, {
        "call": {"tool": "Bash", "tool_use_id": "u1", "agentId": None, "is_error": False},
        "rows": ["listener_targets:after"]})
    assert answer == {"ok": True, "context": "after Bash"}
    assert ("after", "Bash", None, False, "after", "/p/s-1.jsonl", ep.harness.cwd) \
        in listener_targets.CALLS
    assert runner.post(leg.PATH_AFTER_TOOL, {"call": {"tool": "Bash"}, "rows": []}) \
        == {"ok": True, "context": None}
    # An agent's call: the floor read after it drops to 0, and the runner is told.
    listener_targets.FLOOR["value"] = 0
    runner.post(leg.PATH_AFTER_TOOL, {"call": {"tool": "Read", "agentId": "a1"}})
    assert runner.next_line() == {"op": "floors", "rows": {"listener_targets:after": 0}}
    for bad in ({"rows": []}, {"call": {"tool": "Bash"}, "rows": "x"},
                {"call": {"tool": ""}}):
        status, _ = post(runner.mod_sock, leg.PATH_AFTER_TOOL, bad)
        assert status == 400
    assert post(runner.mod_sock, leg.PATH_USAGE, {"usage": [1]})[0] == 400
    reading = {"startedAt": 1, "context": {"tokens": 5, "window": 9}, "rateLimits": []}
    assert runner.post(leg.PATH_USAGE, {"usage": reading}) == {"ok": True}
    runner.post(leg.PATH_CONTEXT, {"event": "prompt", "session_id": "s-1",
                                   "text": "hi there", "origin": "composer"})
    time.sleep(0.2)
    seen = [c for c in listener_targets.CALLS if c[0] in ("usage", "prompt")]
    assert [(c[0], c[2], c[3], c[4]) for c in seen] == [
        ("usage", None, None, reading), ("prompt", "hi there", "composer", None)]
    assert all(c[1] == ep.harness.cwd for c in seen)


def test_a_waiting_finding_publishes_a_floor_and_rides_the_tool_result(claude):
    """While hidden items wait, the floor map names `WAKE_FLOOR_ROW` at 0, so a runner
    whose other rows are below the context still asks; the ask names only that row
    and the finding comes back as context. Once the items are taken the row leaves."""
    import listener_targets

    listener_targets.CALLS.clear()
    listener_targets.FLOOR["value"] = 50_000
    registry = Registry((
        Listener("usage", frozenset({"after-tool"}), "listener_targets:after",
                 "listener_targets:floor"),))
    ep, runner = claude(registry=registry)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                   "session_id": "s-1"})
    floors = runner.next_line(timeout=2)
    assert floors == {"op": "floors", "rows": {"listener_targets:after": 50_000}}
    ep.turn_started("turn-1")
    ep.register_child("w1", "sub", delivery="with-prompt", late_report="wake")
    ep.place_report("w1", "the hidden finding", kind="deliver", report_kind="finding")
    published = runner.next_line(timeout=2)
    assert published == {"op": "floors", "rows": {
        "listener_targets:after": 50_000, WAKE_FLOOR_ROW: 0}}
    answer = runner.post(leg.PATH_AFTER_TOOL, {
        "call": {"tool": "Read", "tool_use_id": "u1", "agentId": None, "is_error": False},
        "rows": [WAKE_FLOOR_ROW]})
    assert answer == {"ok": True, "context": "Finding from sub:\nthe hidden finding"}
    assert [c for c in listener_targets.CALLS if c[0] == "after"] == []
    assert ep.invocations.state("w1") == {"state": "open", "end": None}
    cleared = runner.next_line(timeout=2)
    assert cleared == {"op": "floors", "rows": {"listener_targets:after": 50_000}}
    assert WAKE_FLOOR_ROW not in ep.gate_floors()
    assert runner.post(leg.PATH_AFTER_TOOL, {
        "call": {"tool": "Read", "tool_use_id": "u2", "agentId": None},
        "rows": []}) == {"ok": True, "context": None}


#: The old-code line a test's launch stamps.
OLD_LINE = "Finish what you are doing, write your handoff, then restart."


@pytest.fixture
def old_code(monkeypatch):
    """A launch stamped with `OLD_LINE` and no agent harness above it, whose held-code
    reading the test turns old by setting `state["value"]`."""
    from moxi_turns import code as turns_code
    from moxi_turns import old_code as turns_old_code

    state = {"value": "current"}

    class Reading:
        def __init__(self, harness, env, *, plugin_file=None):
            pass

        def look(self):
            old = state["value"] == "old"
            return {"state": state["value"], "packages": ["turns"] if old else [],
                    "since": 100.0 if old else None, "why": None}

        def close(self):
            pass

    monkeypatch.setattr(turns_code, "Held", Reading)
    monkeypatch.setattr(turns_old_code, "harness_above", lambda pid, env, view=None: None)
    monkeypatch.setenv(turns_old_code.OLD_CODE_LINE_ENV, OLD_LINE)
    return state


def _floors(runner, timeout=2):
    """The next floors line, past any other."""
    deadline = time.monotonic() + timeout
    while True:
        line = runner.next_line(timeout=max(0.01, deadline - time.monotonic()))
        if line.get("op") == "floors":
            return line["rows"]


def _until(pred, timeout=2.0):
    deadline = time.monotonic() + timeout
    while not pred() and time.monotonic() < deadline:
        time.sleep(0.01)
    return pred()


def _restored(ep, monkeypatch):
    """An event set once a prompt answer's loan was put back."""
    put_back = threading.Event()
    restore = ep.restore_wake_loan

    def restoring(loan):
        restore(loan)
        if loan is not None:
            put_back.set()

    monkeypatch.setattr(ep, "restore_wake_loan", restoring)
    return put_back


def _turned_old(ep, runner, state):
    state["value"] = "old"
    ep.refresh_code()
    assert _floors(runner) == {OLD_CODE_FLOOR_ROW: 0}


def test_the_old_code_line_rides_a_main_agent_tool_result_and_never_an_agents(
        claude, old_code):
    """Once the code is old the floor map names `OLD_CODE_FLOOR_ROW` at 0, so a runner
    whose listener rows are all below the context still asks; an agent's call leaves the
    line owed, the main agent's call takes it and asks no listener for the row, and the
    row goes once the line is given."""
    import listener_targets

    listener_targets.CALLS.clear()
    listener_targets.FLOOR["value"] = 50_000
    registry = Registry((
        Listener("usage", frozenset({"after-tool"}), "listener_targets:after",
                 "listener_targets:floor"),))
    ep, runner = claude(registry=registry)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                   "session_id": "s-1"})
    assert _floors(runner) == {"listener_targets:after": 50_000}
    assert ep.session()["code"]["asks"] is True
    old_code["value"] = "old"
    ep.refresh_code()
    assert _floors(runner) == {"listener_targets:after": 50_000, OLD_CODE_FLOOR_ROW: 0}
    agents = runner.post(leg.PATH_AFTER_TOOL, {
        "call": {"tool": "Read", "tool_use_id": "a1", "agentId": "agent-1"},
        "rows": ["listener_targets:after"]})
    assert OLD_LINE not in (agents.get("context") or "")
    assert ep.gate_floors()[OLD_CODE_FLOOR_ROW] == 0 and ep.session()["code"]["asked"] == []
    answer = runner.post(leg.PATH_AFTER_TOOL, {
        "call": {"tool": "Read", "tool_use_id": "u1", "agentId": None, "is_error": False},
        "rows": [OLD_CODE_FLOOR_ROW]})
    assert answer == {"ok": True, "context": OLD_LINE}
    assert [c[1:3] for c in listener_targets.CALLS if c[0] == "after"] == [
        ("Read", "agent-1")]
    assert _floors(runner) == {"listener_targets:after": 50_000}
    code = ep.session()["code"]
    assert code["asks"] is True and len(code["asked"]) == 1
    assert runner.post(leg.PATH_AFTER_TOOL, {
        "call": {"tool": "Read", "tool_use_id": "u2", "agentId": None},
        "rows": []}) == {"ok": True, "context": None}


def test_the_old_code_line_is_given_twice_at_most_the_second_two_hours_on(
        claude, old_code):
    from moxi_turns import old_code as turns_old_code

    ep, runner = claude()
    clock = [1_000.0]
    ep._old_code._clock = lambda: clock[0]
    _turned_old(ep, runner, old_code)
    assert ep.after_tool("Read") == OLD_LINE
    assert _floors(runner) == {}
    assert OLD_CODE_FLOOR_ROW not in ep.gate_floors()
    clock[0] += turns_old_code.SECOND_AFTER_S - 1
    ep.refresh_code()
    assert OLD_CODE_FLOOR_ROW not in ep.gate_floors()
    assert ep.after_tool("Read") is None
    clock[0] += 1
    ep.refresh_code()
    assert _floors(runner) == {OLD_CODE_FLOOR_ROW: 0}
    assert ep.after_tool("Read") == OLD_LINE
    assert _floors(runner) == {}
    assert ep.session()["code"]["asked"] == [1_000.0, 1_000.0 + turns_old_code.SECOND_AFTER_S]
    clock[0] += 10 * turns_old_code.SECOND_AFTER_S
    ep.refresh_code()
    assert OLD_CODE_FLOOR_ROW not in ep.gate_floors()
    assert ep.after_tool("Read") is None
    assert runner.post(leg.PATH_CONTEXT, {"event": "prompt", "text": "go on",
                                          "origin": "composer", "wait_ms": 2000}
                       )["context"] is None
    assert len(ep.session()["code"]["asked"]) == 2


@pytest.mark.parametrize("given", ["typed", "delivered"])
def test_the_old_code_line_comes_last_with_the_next_prompt(claude, old_code, given):
    """A person's prompt and one turns delivered each carry the line once the runner
    fetched the answer; it counts as given then, and the row goes."""
    registry = Registry((Listener("sample", frozenset({"prompt"}), "sample.module:answer",
                                  _fn=lambda event: "row text"),))
    ep, runner = claude(registry=registry)
    _turned_old(ep, runner, old_code)
    if given == "typed":
        body = {"event": "prompt", "text": "hello", "origin": "composer"}
    else:
        turns.find(session_id="s-1").deliver("digest")
        line = runner.next_line()
        assert line["op"] == "submit"
        assert runner.enter(line["nonce"], draft=False, agents=0)["verdict"] == "pass"
        body = {"event": "prompt", "text": "digest"}
    answer = runner.post(leg.PATH_CONTEXT, {**body, "session_id": "s-1", "wait_ms": 2000})
    assert answer["context"] == listeners.JOIN.join(["row text", OLD_LINE])
    assert len(ep.session()["code"]["asked"]) == 1
    assert _floors(runner) == {}
    again = runner.post(leg.PATH_CONTEXT, {"event": "prompt", "text": "more",
                                           "origin": "composer", "wait_ms": 2000})
    assert again["context"] == "row text"


def _lose(how, ep, runner, monkeypatch, gate, started, body):
    """Send a prompt ask and lose its answer `how`; return once its line is back."""
    if how == "late":
        margin = endpoint_mod.RUNNER_ASK_MARGIN_S
        monkeypatch.setattr(endpoint_mod, "RUNNER_ASK_MARGIN_S", -ep.prompt_wait_s - 1.0)
        gate.set()
        answer = runner.post(leg.PATH_CONTEXT, {**body, "wait_ms": 2000})
        monkeypatch.setattr(endpoint_mod, "RUNNER_ASK_MARGIN_S", margin)
        assert OLD_LINE not in (answer["context"] or "")
        return
    if how == "failed":
        gate.set()
        prompt = ep.prompt

        def failing(*args, **kwargs):
            prompt(*args, **kwargs)
            raise RuntimeError("the answer broke")

        monkeypatch.setattr(ep, "prompt", failing)
        status, _ = post(runner.mod_sock, leg.PATH_CONTEXT, {**body, "wait_ms": 2000})
        assert status == 500
        monkeypatch.setattr(ep, "prompt", prompt)
        return
    put_back = _restored(ep, monkeypatch)
    extra = {"abandon_ms": 80} if how == "abandoned" else {}
    first = runner.post(leg.PATH_CONTEXT, {**body, "wait_ms": 10, **extra})
    assert first["pending"] is True and started.wait(2)
    if how == "cancelled":
        assert runner.post(leg.PATH_CONTEXT, {"ask": first["ask"], "cancel": True}) == {
            "ok": True, "cancelled": True}
    assert _until(lambda: not ep.harness._context_tasks)
    gate.set()
    assert put_back.wait(2)


@pytest.mark.parametrize("how", ["late", "abandoned", "cancelled", "failed"])
def test_a_lost_prompt_answer_puts_the_old_code_line_back(claude, old_code, monkeypatch,
                                                         how):
    started, gate = threading.Event(), threading.Event()

    def held(event):
        started.set()
        gate.wait(2)
        return None

    registry = Registry((Listener("slow", frozenset({"prompt"}), "sample.module:held",
                                  _fn=held),))
    ep, runner = claude(registry=registry)
    _turned_old(ep, runner, old_code)
    _lose(how, ep, runner, monkeypatch, gate, started,
          {"event": "prompt", "text": "hi", "origin": "composer", "session_id": "s-1"})
    assert ep._old_code.owed()
    assert ep.session()["code"]["asked"] == []
    assert OLD_CODE_FLOOR_ROW in ep.gate_floors()
    answer = runner.post(leg.PATH_CONTEXT, {"event": "prompt", "text": "again",
                                            "origin": "composer", "wait_ms": 2000})
    assert answer["context"] == OLD_LINE
    assert len(ep.session()["code"]["asked"]) == 1
    assert ep.after_tool("Read") is None


def test_a_tool_result_past_the_runners_wait_leaves_the_line_owed(claude, old_code,
                                                                  monkeypatch):
    ep, runner = claude()
    _turned_old(ep, runner, old_code)
    margin = endpoint_mod.RUNNER_ASK_MARGIN_S
    monkeypatch.setattr(endpoint_mod, "RUNNER_ASK_MARGIN_S", -ep.after_tool_wait_s - 1.0)
    assert ep.after_tool("Read") is None
    assert ep._old_code.owed() and ep.session()["code"]["asked"] == []
    monkeypatch.setattr(endpoint_mod, "RUNNER_ASK_MARGIN_S", margin)
    assert ep.after_tool("Read") == OLD_LINE


@pytest.mark.parametrize("lost", [False, True])
def test_wake_items_and_the_old_code_line_go_together_each_counted(claude, old_code,
                                                                   monkeypatch, lost):
    started, gate = threading.Event(), threading.Event()

    def held(event):
        started.set()
        gate.wait(2)
        return None

    registry = Registry((Listener("slow", frozenset({"prompt"}), "sample.module:held",
                                  _fn=held),))
    ep, runner = claude(registry=registry)
    try:
        _turned_old(ep, runner, old_code)
        ep.register_child("w1", "sub", delivery="with-prompt", late_report="wake")
        ep.place_report("w1", "kept", kind="deliver", report_kind="finding")
        line = None
        for _ in range(4):
            got = runner.next_line(timeout=2)
            if got.get("op") == "submit":
                line = got
                break
        assert line is not None and line["text"] == "Message from sub"
        assert runner.enter(line["nonce"], draft=False, agents=0)["verdict"] == "pass"
        body = {"event": "prompt", "session_id": "s-1", "text": "Message from sub"}
        both = listeners.JOIN.join(["Finding from sub:\nkept", OLD_LINE])
        if not lost:
            gate.set()
            answer = runner.post(leg.PATH_CONTEXT, {**body, "wait_ms": 2000})
            assert answer["context"] == both
            assert not ep._wake_items and len(ep.session()["code"]["asked"]) == 1
            assert ep.after_tool("Read") is None
            return
        put_back = _restored(ep, monkeypatch)
        first = runner.post(leg.PATH_CONTEXT, {**body, "wait_ms": 10, "abandon_ms": 80})
        assert first["pending"] is True and started.wait(2)
        assert _until(lambda: not ep.harness._context_tasks)
        gate.set()
        assert put_back.wait(2)
        assert ep._wake_items and ep._old_code.owed()
        assert ep.session()["code"]["asked"] == []
        assert ep.after_tool("Read") == both
        assert not ep._wake_items and len(ep.session()["code"]["asked"]) == 1
        assert ep.after_tool("Read") is None
    finally:
        gate.set()


def test_an_idle_old_session_opens_no_turn_for_the_line_and_doctor_takes_none(
        claude, old_code, monkeypatch):
    from moxi_turns import doctor

    monkeypatch.setattr(doctor.times, "moment", lambda at: "2:57 PM")
    ep, runner = claude()
    _turned_old(ep, runner, old_code)
    rows = [row for row in doctor._endpoint_rows() if row.name.startswith("endpoint claude")]
    assert [row.state for row in rows] == ["warn"]
    assert rows[0].detail.endswith("; it will be asked when it next runs")
    time.sleep(0.3)
    ep.session()
    while not runner.no_line(timeout=0.2):
        assert runner.next_line()["op"] == "floors"
    assert ep.ledger.open is None and not ep._deliveries
    assert ep._old_code.owed() and ep.session()["code"]["asked"] == []


def test_an_after_tool_events_cwd_is_the_launch_dir_not_the_calls(claude):
    import listener_targets

    listener_targets.CALLS.clear()
    registry = Registry((Listener("usage", frozenset({"after-tool"}),
                                  "listener_targets:after"),))
    ep, runner = claude(registry=registry)
    assert os.path.isabs(ep.harness.cwd) and ep.harness.cwd != "/elsewhere"
    # The guard's ask names the directory a shell cd moved to; the after-tool ask that
    # follows, even one that names it too, still reaches its listener with the launch
    # directory, which a cd does not move.
    runner.post(leg.PATH_GUARD, {"call": {"tool": "Bash", "tool_use_id": "u1",
                                          "input": {}, "cwd": "/elsewhere"},
                                 "guards": []})
    runner.post(leg.PATH_AFTER_TOOL, {
        "call": {"tool": "Bash", "tool_use_id": "u1", "cwd": "/elsewhere"},
        "rows": ["listener_targets:after"]})
    (after,) = [c for c in listener_targets.CALLS if c[0] == "after"]
    assert after[6] == ep.harness.cwd


def test_a_named_tools_input_and_response_come_whole_through_the_leg(claude):
    import listener_targets

    listener_targets.CALLS.clear()
    registry = Registry((
        Listener("cloud", frozenset({"after-tool"}), "listener_targets:io",
                 tools=frozenset({"RemoteTrigger"})),
        Listener("usage", frozenset({"after-tool"}), "listener_targets:io")))
    ep, runner = claude(registry=registry)
    assert runner.first["after_tool_io"] == ["RemoteTrigger"]
    response = {"status": 200, "json": "t" * 150_000, "summary": "12 triggers"}
    runner.post(leg.PATH_AFTER_TOOL, {"call": {
        "tool": "RemoteTrigger", "tool_use_id": "u1", "tool_input": {"action": "list"},
        "tool_response": response}})
    runner.post(leg.PATH_AFTER_TOOL, {"call": {
        "tool": "RemoteTrigger", "tool_use_id": "u2", "tool_io_dropped": True}})
    runner.post(leg.PATH_AFTER_TOOL, {"call": {
        "tool": "Bash", "tool_use_id": "u3", "tool_input": {"command": "ls"},
        "tool_response": {"stdout": ""}}})
    calls = [c for c in listener_targets.CALLS if c[0] == "io"]
    assert sorted(calls, key=repr) == sorted([
        ("io", "RemoteTrigger", {"action": "list"}, response, None),
        ("io", "RemoteTrigger", None, None, None),
        ("io", "RemoteTrigger", None, None, True),
        ("io", "RemoteTrigger", None, None, None),
        ("io", "Bash", None, None, None),
        ("io", "Bash", None, None, None)], key=repr)
    assert ep.session()["after_tool_dropped"] == {"listener_targets:io": 1}


def test_a_hello_with_no_named_tool_names_none(claude):
    registry = Registry((Listener("usage", frozenset({"after-tool"}),
                                  "listener_targets:io"),))
    _, runner = claude(registry=registry)
    assert runner.first["after_tool_io"] == []


def test_a_synthetic_turn_complete_reaches_the_watcher_and_the_delivery(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("held mail")
    runner.next_line()
    runner.turn_start("T1")
    runner.report(leg.R_TURN_COMPLETE, turn_id="T1", reason="error", is_aborted=False,
                  answer="You've hit your weekly limit", synthetic=True,
                  error_kind="rate_limit", error="You've hit your weekly limit",
                  resets_at="2030-01-01T00:00:00Z")
    runner.close(d.id, leg.END_RESOLVE)
    ended = bare(d.wait_ended(2))
    assert ended.outcome == "error" and ended.synthetic is True
    assert ended.error_kind == "rate_limit" and ended.error == "You've hit your weekly limit"
    assert ended.resets_at == pytest.approx(1893456000.0)
    got = [e for e in drain(events) if type(e).__name__ == "TurnEnded"]
    assert len(got) == 1 and got[0].synthetic is True and got[0].error_kind == "rate_limit"
    assert got[0].resets_at == pytest.approx(1893456000.0)


def test_a_turn_complete_without_the_three_fields_reads_not_synthetic(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    events = watcher(s)
    d = s.deliver("plain mail")
    runner.next_line()
    runner.turn_start("T1")
    runner.turn_complete("T1", reason="error", answer="boom")
    runner.close(d.id, leg.END_RESOLVE)
    ended = bare(d.wait_ended(2))
    assert ended.synthetic is False and ended.error_kind is None and ended.resets_at is None
    got = [e for e in drain(events) if type(e).__name__ == "TurnEnded"]
    assert got and got[0].synthetic is False


def _ready_waits(claude, monkeypatch, bodies):
    """The bound each `ready` in `bodies` asked its listeners with, with the endpoint's
    first start text bound at 6 s."""
    ep, runner = claude()
    ep.first_ready_wait_s = 6.0
    waits = []
    real = listeners.ask

    def ask(registry, event, wait_s, **kw):
        if event.event == "ready":
            waits.append(wait_s)
        return real(registry, event, wait_s, **kw)

    monkeypatch.setattr(listeners, "ask", ask)
    for body in bodies:
        runner.post(leg.PATH_CONTEXT, {"event": "ready", "session_id": "s-1", **body})
    return ep, waits


def test_only_the_first_ready_waits_the_first_start_text_bound(claude, monkeypatch):
    ep, waits = _ready_waits(claude, monkeypatch, [{"source": "startup"},
                                                   {"source": "compact"}])
    assert waits == [6.0, ep.listen_wait_s]


def test_a_polled_first_ready_waits_the_first_start_text_bound(claude, monkeypatch):
    ep, waits = _ready_waits(claude, monkeypatch, [
        {"source": "startup", "wait_ms": 2000, "abandon_ms": 7000},
        {"source": "compact", "wait_ms": 2000, "abandon_ms": 3000}])
    assert waits == [6.0, ep.listen_wait_s]


def test_a_late_ready_keeps_listen_wait_ms_and_leaves_the_first_bound_to_the_next(
        claude, monkeypatch):
    ep, waits = _ready_waits(claude, monkeypatch, [{"source": "startup", "late": True},
                                                   {"source": "startup"},
                                                   {"source": "compact"}])
    assert waits == [ep.listen_wait_s, 6.0, ep.listen_wait_s]


# -- the asks -------------------------------------------------------------------------------

def _ask(ask_id, title="git push", *, kind="permission", agent_id=None, opened_at=100.0):
    return {"ask": ask_id, "kind": kind, "title": title,
            "detail": {"kind": "Bash", "rawInput": {"command": title}},
            "agent_id": agent_id, "opened_at": opened_at}


def _open_ids(ep):
    return [row["interaction"] for row in ep.interactions()]


def test_an_asks_report_opens_what_is_new_and_closes_what_is_gone_telling_no_listener(claude):
    told = []
    ep, runner = claude(registry=Registry((Listener("sample", frozenset({"interaction"}),
                                                    "sample.module:answer",
                                                    _fn=told.append),)))
    s = turns.find(session_id="s-1")
    events = watcher(s)
    runner.report(leg.R_ASKS, asks=[_ask("L-1"), _ask("L-2", "Read a.txt", agent_id="a7")])
    assert _open_ids(ep) == ["claude:L-1", "claude:L-2"]
    first = ep.interactions()[0]
    assert first == {"interaction": "claude:L-1", "session_id": "s-1", "agent_id": None,
                     "kind": "permission", "title": "git push",
                     "detail": {"kind": "Bash", "rawInput": {"command": "git push"}},
                     "options": [], "schema": None, "turn_id": None, "opened_at": 100.0,
                     "closed_at": None, "how": None, "by": None}
    assert ep.interactions()[1]["agent_id"] == "a7"
    # One ask in the other's place: the gone one closes, the new one opens.
    runner.report(leg.R_ASKS, asks=[_ask("L-2", "Read a.txt", agent_id="a7"),
                                    _ask("L-3", "which one?", kind="question")])
    assert _open_ids(ep) == ["claude:L-2", "claude:L-3"]
    runner.report(leg.R_ASKS, asks=[])
    assert ep.interactions() == []
    seen = drain(events)
    opened = [e.interaction["interaction"] for e in seen if type(e).__name__ == "InteractionOpened"]
    closed = [e.interaction for e in seen if type(e).__name__ == "InteractionClosed"]
    assert opened == ["claude:L-1", "claude:L-2", "claude:L-3"]
    assert [c["interaction"] for c in closed] == ["claude:L-1", "claude:L-2", "claude:L-3"]
    assert all(c["how"] == "closed" and c["by"] is None and c["closed_at"] for c in closed)
    time.sleep(0.2)
    assert told == []
    # Nobody can answer one through Moxi.
    runner.report(leg.R_ASKS, asks=[_ask("L-4")])
    assert s.answer_interaction("claude:L-4", {"option": "allow"}) is False
    assert _open_ids(ep) == ["claude:L-4"]


def test_the_count_of_answerable_asks_stays_null_for_claude_code(claude):
    ep, runner = claude()
    runner.report(leg.R_ASKS, asks=[_ask("L-1")])
    assert ep.facts().interactions is None
    assert ep.interaction_count() == 0


def test_a_gap_in_seq_closes_every_ask_and_the_whole_set_sent_again_brings_it_back(claude):
    ep, runner = claude()
    runner.report(leg.R_ASKS, seq=2, asks=[_ask("L-1")])
    assert _open_ids(ep) == ["claude:L-1"]
    # Report 3 was dropped after its tries; report 4, of another kind, shows the gap.
    runner.report(leg.R_TURN_START, seq=4, turn_id="T1")
    assert ep.interactions() == []
    runner.report(leg.R_ASKS, seq=5, asks=[_ask("L-1")])
    assert _open_ids(ep) == ["claude:L-1"]


def test_a_closing_asks_dropped_at_a_full_queue_closes_at_the_whole_set_sent_again(claude):
    ep, runner = claude()
    runner.report(leg.R_ASKS, seq=2, asks=[_ask("L-1")])
    # The closing report never got a seq, so no gap shows: the set sent again closes it.
    runner.report(leg.R_TURN_START, seq=3, turn_id="T1")
    assert _open_ids(ep) == ["claude:L-1"]
    runner.report(leg.R_ASKS, seq=4, asks=[])
    assert ep.interactions() == []


def test_a_new_session_id_closes_every_ask_of_the_old_one(claude):
    ep, runner = claude()
    runner.report(leg.R_ASKS, asks=[_ask("L-1")])
    runner.session("s-2")
    assert ep.interactions() == []


def test_an_ask_record_is_cut_and_an_ask_that_is_none_is_left_out(claude):
    ep, runner = claude()
    long = "x" * 9000
    runner.report(leg.R_ASKS, asks=[
        {"ask": "L-1", "kind": "permission", "title": long,
         "detail": {"kind": "Write", "rawInput": {"content": long}}, "opened_at": 5},
        {"ask": "L-2", "kind": "nonsense", "title": "t"},
        {"kind": "permission", "title": "no id"},
        "not an ask",
    ])
    [row] = ep.interactions()
    assert len(row["title"]) == claude_endpoint.ASK_TEXT_MAX_CHARS
    assert isinstance(row["detail"]["rawInput"], str)
    assert len(row["detail"]["rawInput"]) == claude_endpoint.ASK_TEXT_MAX_CHARS
    status, answer = post(runner.mod_sock, leg.PATH_REPORT,
                          {"seq": 99, "kind": leg.R_ASKS, "asks": "none"})
    assert status == 400


# -- the reply stream ---------------------------------------------------------------------


def _streaming(claude, *, can=("reply-stream",)):
    """An endpoint whose runner's session report names `can`, and its session."""
    ep, runner = claude(session=None)
    runner.report(leg.R_SESSION, session_id="s-1", mod_version="0.3.25", can=list(can))
    ep.open()
    return ep, runner, turns.find(session_id="s-1")


def _stream_watch(s):
    w = s.watch(stream=True)
    events: queue.Queue = queue.Queue()

    def run():
        for ev in w:
            events.put(ev)

    threading.Thread(target=run, daemon=True).start()
    return w, events


def test_an_older_runner_offers_no_stream_and_a_watch_that_asks_goes_on_as_before(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    assert "reply-stream" not in s.capabilities
    w, events = _stream_watch(s)
    assert w.streams is False and w.reply is None
    assert runner.no_line()                       # the runner is told nothing
    runner.turn_start("T1")
    runner.turn_complete("T1", answer="hi back")
    got = drain(events)
    assert [type(e).__name__ for e in got] == ["TurnStarted", "TurnEnded"]
    assert got[1].outcome == "answer"
    w.close()


def test_a_runner_that_names_it_offers_the_stream_and_hears_when_a_watch_wants_it(claude):
    ep, runner, s = _streaming(claude)
    assert "reply-stream" in s.capabilities
    plain = s.watch()
    assert plain.streams is False
    assert runner.no_line()                       # a plain watch wants no stream
    w, _ = _stream_watch(s)
    assert w.streams is True
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": True}
    w.close()
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": False}
    plain.close()


def test_a_streaming_watch_gets_the_text_and_tools_in_order_and_the_end_once(claude):
    ep, runner, s = _streaming(claude)
    w, events = _stream_watch(s)
    plain = watcher(s)
    assert runner.next_line()["op"] == leg.LINE_STREAM
    runner.turn_start("T1")
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "Hello, "})
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "tool": "Read"})
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "there."})
    runner.post(leg.PATH_STEP, {"turn_id": "T0", "text": "another turn's"})
    runner.turn_complete("T1", answer="Hello, there.")
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "after its end"})
    got = drain(events)
    assert [type(e).__name__ for e in got] == ["TurnStarted", "ReplyText", "ReplyTool",
                                               "ReplyText", "TurnEnded"]
    assert [got[1].text, got[2].tool, got[3].text] == ["Hello, ", "Read", "there."]
    assert {got[1].turn_id, got[2].turn_id, got[3].turn_id} == {"T1"}
    assert got[4].outcome == "answer"
    # A watch that didn't ask gets the turn as it always has.
    assert [type(e).__name__ for e in drain(plain)] == ["TurnStarted", "TurnEnded"]
    w.close()


def test_a_late_watch_gets_the_text_so_far_and_then_the_rest(claude):
    ep, runner, s = _streaming(claude)
    first, first_events = _stream_watch(s)
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": True}
    runner.turn_start("T1")
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "Hello, "})
    w, events = _stream_watch(s)
    assert w.reply is not None and (w.reply.turn_id, w.reply.text) == ("T1", "Hello, ")
    assert runner.no_line()                       # the stream is on already
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "there."})
    got = drain(events)
    assert [(type(e).__name__, getattr(e, "text", None)) for e in got] == [
        ("ReplyText", "there.")]
    assert [getattr(e, "text", None) for e in drain(first_events)] == [
        None, "Hello, ", "there."]
    w.close()
    first.close()


def test_a_first_watch_mid_turn_gets_the_stream_from_then_and_no_reply(claude):
    ep, runner, s = _streaming(claude)
    runner.turn_start("T1")                       # the runner posts nothing: off
    w, events = _stream_watch(s)
    assert w.streams is True and w.reply is None
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": True}
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "the rest"})
    assert [(type(e).__name__, e.text) for e in drain(events)] == [("ReplyText", "the rest")]
    # Once nobody streams, the runner posts no more, and what was streamed is no longer
    # the text so far: the next watch to ask gets no reply.
    w.close()
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": False}
    again, _ = _stream_watch(s)
    assert again.reply is None
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": True}
    again.close()


def test_a_runner_loaded_again_is_told_the_stream_is_on_and_the_watch_goes_on(claude):
    ep, runner, s = _streaming(claude)
    w, events = _stream_watch(s)
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": True}
    # The runner is loaded again: its stream starts off, and its session report says so.
    runner.report(leg.R_SESSION, session_id="s-1", mod_version="0.3.25",
                  can=["reply-stream"])
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": True}
    runner.turn_start("T1")
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "still here"})
    runner.turn_complete("T1", answer="still here")
    got = drain(events)
    assert [type(e).__name__ for e in got] == ["TurnStarted", "ReplyText", "TurnEnded"]
    assert got[1].text == "still here"
    w.close()


def _delivered_and_held(runner, s):
    """A delivery whose turn has started and waits for its tie."""
    d = s.deliver("work")
    line = runner.next_line()
    assert line["op"] == leg.LINE_SUBMIT
    runner.enter(line["nonce"], draft=False, agents=None)
    runner.turn_start("T1")
    return d


def _held_steps(runner):
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "Hello, "})
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "tool": "Read"})
    runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": "there."})


def _streamed(got):
    return [(type(e).__name__, getattr(e, "text", None) or getattr(e, "tool", None))
            for e in got]


STREAMED_HELD = [("TurnStarted", None), ("ReplyText", "Hello, "), ("ReplyTool", "Read"),
                 ("ReplyText", "there."), ("TurnEnded", None)]


def test_a_delivered_turn_whose_tie_comes_after_its_last_step_streams_it_all(claude):
    ep, runner, s = _streaming(claude)
    w, events = _stream_watch(s)
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": True}
    d = _delivered_and_held(runner, s)
    _held_steps(runner)
    assert drain(events) == []                    # held for the tie, in order
    late, late_events = _stream_watch(s)          # a late watch during the hold
    assert late.reply is None
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_started(2)) == turns.Started("T1")
    runner.turn_complete("T1", answer="Hello, there.")
    assert _streamed(drain(events)) == STREAMED_HELD
    assert _streamed(drain(late_events)) == STREAMED_HELD
    w.close()
    late.close()


def test_a_delivered_turn_whose_tie_comes_with_its_end_streams_it_all(claude):
    ep, runner, s = _streaming(claude)
    w, events = _stream_watch(s)
    assert runner.next_line() == {"op": leg.LINE_STREAM, "on": True}
    d = _delivered_and_held(runner, s)
    _held_steps(runner)
    runner.turn_complete("T1", answer="Hello, there.")
    assert drain(events) == []                    # the end waits with the start
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_ended(2)) == turns.Ended("T1", "answer", answer="Hello, there.")
    assert _streamed(drain(events)) == STREAMED_HELD
    w.close()


def test_a_watch_that_goes_away_holds_up_neither_the_session_nor_another(claude):
    ep, runner, s = _streaming(claude)
    gone, _ = _stream_watch(s)
    w, events = _stream_watch(s)
    gone.close()
    runner.turn_start("T1")
    for n in range(50):
        runner.post(leg.PATH_STEP, {"turn_id": "T1", "text": f"{n} "})
    runner.turn_complete("T1", answer="done")
    got = drain(events)
    texts = "".join(e.text for e in got if isinstance(e, turns.ReplyText))
    assert texts == "".join(f"{n} " for n in range(50))
    assert isinstance(got[-1], turns.TurnEnded)
    w.close()


def test_a_step_needs_text_or_a_tool(claude):
    ep, runner, s = _streaming(claude)
    status, _ = post(runner.mod_sock, leg.PATH_STEP, {"turn_id": "T1"})
    assert status == 400


# -- cancel -------------------------------------------------------------------------------


def _cancel_in_thread(s):
    """`s.cancel()` on a thread of its own; the future of its answer."""
    import concurrent.futures

    pool = concurrent.futures.ThreadPoolExecutor(1)
    future = pool.submit(s.cancel)
    pool.shutdown(wait=False)
    return future


def test_an_older_runner_offers_no_cancel(claude):
    ep, runner = claude()
    s = turns.find(session_id="s-1")
    assert "cancel" not in s.capabilities
    with pytest.raises(turns.TurnsError) as caught:
        s.cancel()
    assert caught.value.code == results.ERROR_CAPABILITY


def test_a_cancel_with_no_turn_running_is_refused_and_hands_the_runner_nothing(claude):
    ep, runner, s = _streaming(claude, can=("cancel",))
    assert "cancel" in s.capabilities and "reply-stream" not in s.capabilities
    assert s.cancel() == "refused"
    assert runner.no_line()


def test_a_cancel_ends_the_running_turn_as_aborted_and_the_next_goes_on(claude):
    ep, runner, s = _streaming(claude, can=("cancel",))
    d = s.deliver("work")
    line = runner.next_line()
    runner.enter(line["nonce"], draft=False, agents=None)
    runner.turn_start("T1")
    runner.close(d.id, leg.END_RESOLVE)
    assert bare(d.wait_started(2)) == turns.Started("T1")
    answer = _cancel_in_thread(s)
    cancel = runner.next_line()
    assert cancel == {"op": leg.LINE_CANCEL, "request": cancel["request"], "turn_id": "T1"}
    runner.report(leg.R_CANCEL_DONE, request=cancel["request"], state="cancelled",
                  reason=None)
    assert answer.result(5) == "sent"
    runner.turn_complete("T1", reason="aborted", is_aborted=True, answer="")
    ended = bare(d.wait_ended(2))
    assert ended == turns.Ended("T1", "aborted", answer=None)
    # The next turn is the person's own, as usual: the cancel ended T1 alone.
    runner.turn_start("T2")
    runner.turn_complete("T2", answer="fine")
    assert s.facts().turn_number == 2 and not s.facts().turn_open


def test_a_cancel_the_runner_refuses_reads_refused(claude):
    ep, runner, s = _streaming(claude, can=("cancel",))
    runner.turn_start("T1")
    answer = _cancel_in_thread(s)
    cancel = runner.next_line()
    runner.report(leg.R_CANCEL_DONE, request=cancel["request"], state="refused",
                  reason="no turn is running")
    assert answer.result(5) == "refused"


def test_a_cancel_the_runner_never_answers_reads_sent(claude, monkeypatch):
    monkeypatch.setattr(claude_endpoint, "CANCEL_WAIT_S", 0.2)
    ep, runner, s = _streaming(claude, can=("cancel",))
    runner.turn_start("T1")
    assert s.cancel() == "sent"
    assert runner.next_line()["op"] == leg.LINE_CANCEL
