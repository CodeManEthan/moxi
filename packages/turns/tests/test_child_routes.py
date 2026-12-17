"""Fresh and subagent children: timed and no holds with a report, delivery timing and
a late report, the recent turns on a prompt's event, and a subagent round's report
check before its answer is returned."""

from __future__ import annotations

import sys
import threading
import time

import pytest

from fake_harness import FakeHarness
from moxi_turns import report as rp
from moxi_turns.client import Session
from moxi_turns.invocations import ENDED
from moxi_turns.listeners import Listener, Registry
from moxi_turns.results import Fired

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="these endpoint tests require the Unix-domain fake harness transport",
)

FIRED = []
RECENT = []


def fire(event):
    RECENT.append(event.recent_turns)
    return ["row text", *FIRED]


def want_recent(env):
    return 2


@pytest.fixture
def parent(make_endpoint):
    FIRED.clear()
    RECENT.clear()
    listener = Listener("t", frozenset({"prompt"}), "test_child_routes:fire",
                        recent_turns="test_child_routes:want_recent")
    registry = Registry(listeners=(listener,))
    harness = FakeHarness(can=("deliver", "only-if-idle", "steer", "stop-handler",
                               "clear", "exit", "compact", "agents", "stop-shells",
                               "keep", "fork"))
    harness.recent = (("old q", "old a"), ("new q", "new a"), ("x", "y"))
    harness.recent_turns = lambda count: harness.recent[-count:]
    ep, _ = make_endpoint(harness, registry=registry)
    ep.prompt_wait_s = 30.0
    return ep


def _report(ep, invocation, text):
    ep.invocations.accepted(invocation)
    s = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
    s.steer(text, report=invocation)
    s.close()


def _wait_submitted(harness, count=1):
    deadline = time.monotonic() + 5
    while len(harness.submitted) < count and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(harness.submitted) >= count


def test_recent_turns_are_on_the_prompt_event(parent):
    assert parent.prompt("hi", "composer") == "row text"
    assert RECENT == [(("new q", "new a"), ("x", "y"))]


def test_a_timed_hold_that_runs_out_places_a_late_at_once_report(parent):
    FIRED.append(Fired("t1", "sub", "timed", wait_s=0.3, launch_s=30,
                       delivery="with-prompt", late_report="at-once"))
    started = time.monotonic()
    assert parent.prompt("hi", "composer") == "row text"
    assert time.monotonic() - started >= 0.3
    _report(parent, "t1", "found it")
    assert parent.invocations.state("t1") == {"state": ENDED, "end": "passed"}


def test_a_late_next_prompt_report_rides_the_next_prompt(parent):
    FIRED.append(Fired("t2", "sub", "timed", wait_s=0.2, launch_s=30,
                       delivery="with-prompt", late_report="next-prompt"))
    parent.prompt("hi", "composer")
    _report(parent, "t2", "kept findings")
    assert parent.prompt("again", "composer") == "row text\n\nReport from sub:\nkept findings"


def test_a_late_log_report_goes_nowhere(parent):
    FIRED.append(Fired("t3", "sub", "timed", wait_s=0.2, launch_s=30,
                       delivery="with-prompt", late_report="log"))
    parent.prompt("hi", "composer")
    _report(parent, "t3", "logged findings")
    assert parent.invocations.state("t3")["end"] == "passed"
    assert parent.prompt("again", "composer") == "row text"


def test_hold_none_with_a_while_running_report_is_handed_in(parent):
    FIRED.append(Fired("t4", "sub", "none", wait_s=0, launch_s=30,
                       delivery="while-running"))
    assert parent.prompt("hi", "composer") == "row text"
    _report(parent, "t4", "while running findings")
    assert parent.invocations.state("t4")["end"] == "passed"


def _jump_clock(monkeypatch, jump_s: float):
    """Move `endpoint.time.monotonic` forward once, on the first call of `jump`."""
    import moxi_turns.endpoint as endpoint_mod

    real = time.monotonic
    state = {"extra": 0.0, "used": False}

    def mono():
        return real() + state["extra"]

    def jump() -> None:
        if not state["used"]:
            state["used"] = True
            state["extra"] += jump_s

    monkeypatch.setattr(endpoint_mod.time, "monotonic", mono)
    return jump


def test_a_late_after_tool_answer_leaves_the_wake_items(parent, monkeypatch):
    """An after-tool answer past the harness's wait does not take the hidden items."""
    parent.register_child("w1", "sub", delivery="with-prompt", late_report="wake")
    parent.turn_started("turn-1")
    parent.place_report("w1", "kept", kind="deliver", report_kind="finding")
    parent._after_tool.rows = {
        "late:after": Listener("late", frozenset({"after-tool"}), "listener_targets:after")}
    jump = _jump_clock(monkeypatch, parent.after_tool_wait_s + 1.0 + 0.05)

    def late(event, rows, reply_text_rows=None):
        jump()
        return "heard"

    monkeypatch.setattr(parent._after_tool, "ask", late)
    assert parent.after_tool("Read") == "heard"
    assert parent.after_tool("Read") == "Finding from sub:\nkept\n\nheard"


def test_a_late_wake_prompt_leaves_the_items_for_the_next_tool(parent, monkeypatch):
    """A wake prompt answered past the harness's wait does not take the hidden items."""
    import moxi_turns.endpoint as endpoint_mod

    parent.harness.auto = False
    parent.register_child("w2", "sub", delivery="with-prompt", late_report="wake")
    parent.place_report("w2", "kept", kind="deliver", report_kind="finding")
    _wait_submitted(parent.harness)
    wake = parent.harness.submitted[0]
    jump = _jump_clock(monkeypatch, parent.prompt_wait_s + 1.0 + 0.05)
    real = endpoint_mod.turns_listeners.ask_prompt

    def late_ask(*args, **kwargs):
        jump()
        return real(*args, **kwargs)

    monkeypatch.setattr(endpoint_mod.turns_listeners, "ask_prompt", late_ask)
    assert parent.prompt(wake.text, None, delivery_id=wake.id) == "row text"
    parent.turn_started("turn-1")
    assert parent.after_tool("Read") == "Finding from sub:\nkept"


def test_a_wake_finding_rides_one_main_loop_tool_result_and_changes_no_state(parent):
    parent.register_child("w1", "sub", delivery="with-prompt", late_report="wake")
    parent.turn_started("turn-1")
    parent.place_report("w1", "the hidden finding", kind="deliver",
                        report_kind="finding")
    assert parent.invocations.state("w1") == {"state": "open", "end": None}
    assert parent.after_tool("Read", agent_id="agent-1") is None
    assert parent.after_tool("Read") == "Finding from sub:\nthe hidden finding"
    assert parent.after_tool("Read") is None
    parent.turn_ended("turn-1", "answer")
    assert not parent.harness.submitted


def test_idle_wake_shows_one_line_and_builds_hidden_context_at_its_prompt(parent):
    parent.harness.auto = False
    parent.register_child("w2", "sub", delivery="with-prompt", late_report="wake")
    parent.place_report("w2", "first", kind="deliver", report_kind="finding")
    parent.place_report("w2", "second", kind="deliver", report_kind="finding")
    _wait_submitted(parent.harness)
    wake = parent.harness.submitted[0]
    assert wake.text == "Message from sub"
    assert "first" not in wake.text and "second" not in wake.text
    context = parent.prompt(wake.text, None, delivery_id=wake.id)
    assert context == ("row text\n\nFinding from sub:\nfirst\n\n"
                       "Finding from sub:\nsecond")
    assert parent.invocations.state("w2") == {"state": "open", "end": None}


def test_a_wake_is_withdrawn_when_a_tool_result_drained_its_context(parent):
    parent.harness.auto = False
    parent.register_child("w3", "sub", delivery="with-prompt", late_report="wake")
    parent.place_report("w3", "drained", kind="deliver", report_kind="finding")
    _wait_submitted(parent.harness)
    wake = parent.harness.submitted[0]
    parent.turn_started("person-turn")
    assert parent.after_tool("Read") == "Finding from sub:\ndrained"
    parent.turn_ended("person-turn", "answer")
    assert parent.entering(wake.id) == "dropped"


@pytest.mark.parametrize("settled", ["lost", "refused"])
def test_a_lost_or_refused_wake_releases_its_slot_without_spinning(parent, settled):
    parent.harness.auto = False
    parent.register_child("w6", "sub", delivery="with-prompt", late_report="wake")
    parent.place_report("w6", "first", kind="deliver", report_kind="finding")
    _wait_submitted(parent.harness)
    first_wake = parent.harness.submitted[0]
    if settled == "lost":
        parent.lost(first_wake.id, "untied: no turn")
    else:
        parent.on_refused(first_wake.id, "unsupported")
    assert len(parent.harness.submitted) == 1

    parent.place_report("w6", "second", kind="deliver", report_kind="finding")
    _wait_submitted(parent.harness, 2)
    second_wake = parent.harness.submitted[1]
    assert parent.prompt(second_wake.text, None, delivery_id=second_wake.id) == (
        "row text\n\nFinding from sub:\nfirst\n\nFinding from sub:\nsecond")


def test_a_final_report_uses_the_same_wake_without_leaving_it_in_flight(parent):
    parent.harness.auto = False
    parent.register_child("w4", "sub", delivery="with-prompt", late_report="wake")
    parent.invocations.accepted("w4")
    parent.place_report("w4", "the final report", kind="deliver")
    _wait_submitted(parent.harness)
    wake = parent.harness.submitted[0]
    assert parent.invocations.state("w4") == {"state": ENDED, "end": "passed"}
    assert parent.prompt(wake.text, None, delivery_id=wake.id) == \
        "row text\n\nReport from sub:\nthe final report"


def test_a_finding_and_final_report_share_one_wake_in_arrival_order(parent):
    parent.harness.auto = False
    parent.register_child("w5", "sub", delivery="with-prompt", late_report="wake")
    parent.place_report("w5", "the finding", kind="deliver", report_kind="finding")
    parent.invocations.accepted("w5")
    parent.place_report("w5", "the report", kind="deliver")
    _wait_submitted(parent.harness)
    assert len(parent.harness.submitted) == 1
    wake = parent.harness.submitted[0]
    assert parent.prompt(wake.text, None, delivery_id=wake.id) == (
        "row text\n\nFinding from sub:\nthe finding\n\nReport from sub:\nthe report")
    assert parent.invocations.state("w5") == {"state": ENDED, "end": "passed"}


def test_register_invocation_registers_without_a_prompt(parent):
    answer = parent.register_child("t5", "sub", delivery="while-running")
    assert answer["state"] == "open"
    assert parent.invocations.state("t5")["state"] == "open"


SPEC = {"invocation": "s1", "child": "sub", "fields": ["found"], "references": [],
        "tries": 2, "nothing_found": "NOTHING", "deliver_nothing_found": False,
        "cwd": "/tmp"}


def _wait_forked(harness, count=1):
    deadline = time.monotonic() + 5
    while len(harness.forked) < count and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(harness.forked) >= count


def _rows(invocation="s1"):
    """The outcome rows of `invocation`: one per end, whoever wrote it."""
    return [(r["outcome"], r.get("by")) for r in rp.outcomes()
            if r.get("invocation") == invocation]


def _fork(ep, harness, spec=SPEC, *, delivery="while-running", late_report="at-once"):
    ep.register_child(str(spec["invocation"]), "sub", delivery=delivery,
                      late_report=late_report, launch_s=30)
    d = ep.fork("do it", by="launcher", name="sub", report=dict(spec))
    ep.invocations.launched(str(spec["invocation"]), d.id)
    _wait_forked(harness)
    return d


def test_a_subagent_answer_is_checked_and_placed(parent):
    ep, harness = parent, parent.harness
    d = _fork(ep, harness)
    assert harness.forked[0].name == "sub"
    ep.fork_started(d.id, "a1")
    assert ep.fork_ended(d.id, "found: the thing") == "accepted"
    assert ep.wait(d.id, "ended", 5).answer == "found: the thing"
    assert ep.invocations.state("s1")["end"] == "passed"
    assert _rows() == [("passed", "endpoint")]


def test_a_subagent_final_report_uses_the_hidden_wake(parent):
    ep, harness = parent, parent.harness
    harness.auto = False
    d = _fork(ep, harness, delivery="with-prompt", late_report="wake")
    ep.fork_started(d.id, "a1")
    assert ep.fork_ended(d.id, "found: the thing") == "accepted"
    _wait_submitted(harness)
    wake = harness.submitted[0]
    assert wake.text == "Message from sub"
    assert ep.prompt(wake.text, None, delivery_id=wake.id) == (
        "row text\n\nReport from sub:\nfound: the thing")
    assert ep.invocations.state("s1") == {"state": ENDED, "end": "passed"}


def test_a_refused_subagent_answer_goes_back_as_the_next_round(parent):
    ep, harness = parent, parent.harness
    d = _fork(ep, harness)
    ep.fork_started(d.id, "a1")
    assert ep.fork_ended(d.id, "no field here") == "retry"
    assert ep.wait(d.id, "ended", 0) is None
    _wait_forked(harness, 2)
    assert "missing field" in harness.forked[1].text
    ep.fork_started(harness.forked[1].id, "a1")
    assert ep.fork_ended(harness.forked[1].id, "found: fixed") == "accepted"
    assert ep.wait(d.id, "ended", 5).answer == "found: fixed"
    assert ep.invocations.state("s1")["end"] == "passed"


def test_a_superseded_subagent_answer_goes_nowhere(parent):
    ep, harness = parent, parent.harness
    d = _fork(ep, harness)
    ep.register_child("newer", "sub", delivery="while-running", launch_s=30)
    assert ep.invocations.state("s1")["end"] == "superseded"
    ep.fork_started(d.id, "a1")
    deadline = time.monotonic() + 5
    while not harness.cancelled_forks and time.monotonic() < deadline:
        time.sleep(0.01)
    assert harness.cancelled_forks[0].agent_id == "a1"
    assert ep.fork_ended(d.id, "found: stale") == "retired"
    assert ep.wait(d.id, "ended", 5).answer is None
    assert not harness.submitted and not harness.appended


def test_a_capped_subagent_is_cancelled(parent):
    ep, harness = parent, parent.harness
    d = _fork(ep, harness)
    ep.fork_started(d.id, "a1")
    ep.invocations.ended("s1", "capped", "the hold ended", by="hold")
    deadline = time.monotonic() + 5
    while not harness.cancelled_forks and time.monotonic() < deadline:
        time.sleep(0.01)
    assert harness.cancelled_forks[0].id == d.id


def test_an_unknown_subagent_answer_goes_nowhere(parent):
    ep, harness = parent, parent.harness
    spec = {**SPEC, "invocation": "never-registered"}
    d = ep.fork("do it", by="launcher", name="sub", report=spec)
    _wait_forked(harness)
    ep.fork_started(d.id, "a1")
    assert ep.fork_ended(d.id, "found: unasked") == "retired"
    assert ep.wait(d.id, "ended", 5).answer is None
    assert not harness.submitted and not harness.appended


@pytest.mark.parametrize("terminal", ["lost", "refused"])
def test_a_terminal_report_retry_settles_the_original_and_invocation(parent, terminal):
    ep, harness = parent, parent.harness
    d = _fork(ep, harness)
    ep.fork_started(d.id, "a1")
    ep.fork_ended(d.id, "no field here")
    _wait_forked(harness, 2)
    retry = harness.forked[1]
    if terminal == "lost":
        ep.lost(retry.id, "gone: retry disappeared")
    else:
        ep.on_refused(retry.id, "unsupported")
    ended = ep.wait(d.id, "ended", 5)
    assert type(ended).__name__ in {"Lost", "Refused"}
    assert ep.invocations.state("s1")["end"] == "failed"
    assert _rows() == [("failed", "endpoint")]


def test_a_subagent_nothing_found_with_delivery_off_is_only_logged(parent):
    ep, harness = parent, parent.harness
    d = _fork(ep, harness)
    ep.fork_started(d.id, "a1")
    assert ep.fork_ended(d.id, "NOTHING") == "nothing-found"
    assert ep.invocations.state("s1")["end"] == "nothing-found"
    assert _rows() == [("nothing-found", "endpoint")]


def test_a_subagent_nothing_found_with_delivery_on_travels(parent):
    ep, harness = parent, parent.harness
    spec = {**SPEC, "invocation": "s2", "deliver_nothing_found": True}
    d = _fork(ep, harness, spec)
    ep.fork_started(d.id, "a1")
    assert ep.fork_ended(d.id, "NOTHING") == "nothing-found"
    assert ep.invocations.state("s2")["end"] == "passed"


def _end_before_the_answer(ep, end):
    """End invocation s1 by `end` before its subagent's answer is checked; return the
    parent's row it should leave."""
    if end == "superseded":
        ep.register_child("newer", "sub", delivery="while-running", launch_s=30)
        return ("superseded", "endpoint")
    if end == "capped":
        ep.invocations.ended("s1", "capped", "the hold ended", by="hold")
        return ("capped", "hold")
    ep.invocations.ended("s1", "no-word", "no word", by="endpoint")
    return ("no-word", "endpoint")


@pytest.mark.parametrize("end", ["superseded", "capped", "no-word"])
@pytest.mark.parametrize("answer", ["failed", "nothing-found"])
def test_a_subagent_end_the_table_did_not_take_writes_no_row(parent, end, answer):
    ep, harness = parent, parent.harness
    d = _fork(ep, harness, {**SPEC, "tries": 1})
    ep.fork_started(d.id, "a1")
    if answer == "failed":
        assert ep.fork_ended(d.id, "no field here") == "retry"
        _wait_forked(harness, 2)
        d = harness.forked[1]
        ep.fork_started(d.id, "a1")
    parent_row = _end_before_the_answer(ep, end)
    assert ep.invocations.state("s1")["end"] == end
    assert ep.fork_ended(d.id, "no field here" if answer == "failed"
                         else "NOTHING") == answer
    assert ep.invocations.state("s1")["end"] == end
    assert _rows() == [parent_row]


@pytest.mark.parametrize("end", ["superseded", "capped", "no-word"])
def test_a_subagent_answer_after_its_end_writes_a_late_row_with_its_sender(parent, end):
    ep, harness = parent, parent.harness
    d = _fork(ep, harness)
    ep.fork_started(d.id, "a1")
    parent_row = _end_before_the_answer(ep, end)
    assert ep.fork_ended(d.id, "found: stale") == "retired"
    assert _rows() == [parent_row, ("late", "endpoint")]


def test_a_capped_subagent_before_it_starts_is_cancelled_when_it_starts(parent):
    ep, harness = parent, parent.harness
    ep.register_child("s1", "sub", delivery="while-running", launch_s=30)
    d = ep.fork("do it", by="launcher", name="sub", report=dict(SPEC))
    _wait_forked(harness)
    ep.invocations.ended("s1", "capped", "the hold ended", by="hold")
    assert ep.invocations.launched("s1", d.id)["taken"] is False
    ep.fork_started(d.id, "a1")
    deadline = time.monotonic() + 5
    while not harness.cancelled_forks and time.monotonic() < deadline:
        time.sleep(0.01)
    assert harness.cancelled_forks[0].agent_id == "a1"


def test_a_fork_tool_list_is_enforced_by_agent_id(parent):
    from moxi_turns.guards import ToolCall
    from moxi_turns.guards.run import GuardRunner

    ep, harness = parent, parent.harness
    harness.guards = GuardRunner("claude", env={})
    try:
        ep.register_child("s1", "sub", delivery="while-running", launch_s=30)
        d = ep.fork("do it", by="launcher", name="sub", report=dict(SPEC),
                    tools=("read", "search"))
        ep.invocations.launched("s1", d.id)
        _wait_forked(harness)
        assert harness.forked[0].tools == ("read", "search")
        ep.fork_started(d.id, "a1")
        read = ToolCall("claude", "s-1", "a1", "Read", input={"file_path": "/tmp/x"},
                        cwd="/tmp", env={})
        assert harness.guards.ask(read, [], step="call").deny is None
        write = ToolCall("claude", "s-1", "a1", "Write", input={"file_path": "/tmp/x"},
                         cwd="/tmp", env={})
        denied = harness.guards.ask(write, [], step="call")
        assert denied.deny is not None and "Write" in denied.deny
        main_write = ToolCall("claude", "s-1", None, "Write",
                              input={"file_path": "/tmp/x"}, cwd="/tmp", env={})
        assert harness.guards.ask(main_write, [], step="call").deny is None
    finally:
        harness.guards.close()


def test_a_fork_without_a_tool_list_is_registered_as_a_child(parent):
    from moxi_turns.guards.run import GuardRunner

    ep, harness = parent, parent.harness
    harness.guards = GuardRunner("claude", env={})
    try:
        ep.register_child("s1", "sub", delivery="while-running", launch_s=30)
        d = ep.fork("do it", by="launcher", name="sub", report=dict(SPEC))
        ep.invocations.launched("s1", d.id)
        _wait_forked(harness)
        ep.fork_started(d.id, "a1")
        assert harness.guards.fork_list("a1") == ""
        assert ep.fork_ended(d.id, "found: done") == "accepted"
        assert harness.guards.fork_list("a1") is None
    finally:
        harness.guards.close()


def test_a_lapsed_fork_keeps_its_tool_list_until_its_agent_ends(parent):
    from moxi_turns.guards import ToolCall
    from moxi_turns.guards.run import GuardRunner

    ep, harness = parent, parent.harness
    harness.guards = GuardRunner("claude", env={})
    try:
        ep.register_child("s1", "sub", delivery="while-running", launch_s=30)
        d = ep.fork("do it", by="launcher", name="sub", report=dict(SPEC),
                    tools=("read", "search"))
        ep.invocations.launched("s1", d.id)
        _wait_forked(harness)
        ep.fork_started(d.id, "a1")

        def ask(tool, agent="a1"):
            call = ToolCall("claude", "s-1", agent, tool,
                            input={"file_path": "/tmp/x"}, cwd="/tmp", env={})
            return harness.guards.ask(call, [], step="call").deny

        assert ask("Write") is not None
        ep.lost(d.id, "gone: the fork did not answer within 120 s")
        assert ask("Read") is None
        assert ask("Write") is not None
        ep.fork_agent_ended("a1")
        assert ask("Write") is None
    finally:
        harness.guards.close()


def test_a_fresh_fork_carries_its_model_and_a_fork_does_not(parent):
    ep, harness = parent, parent.harness
    fresh = ep.fork("task", by="launcher", name="freshy", fresh=True, model="haiku")
    _wait_forked(harness)
    assert harness.forked[-1].model == "haiku"
    plain = ep.fork("task", by="launcher", name="plain", model="haiku")
    _wait_forked(harness, 2)
    assert harness.forked[-1].model is None
    assert fresh.id != plain.id


def test_a_fresh_subagent_is_named_and_fresh(parent):
    ep, harness = parent, parent.harness
    d = ep.fork("task", by="launcher", name="freshy", fresh=True)
    _wait_forked(harness)
    assert harness.forked[0].name == "freshy"
    assert harness.forked[0].fresh is True
