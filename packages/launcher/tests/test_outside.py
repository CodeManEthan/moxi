"""The stuck-session relaunch that closes a launch from outside its session."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import proc

from moxi_launcher import job, outside, relaunch, store, stuck


SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
NOW = 2_000_000_000.0
SETTINGS = {
    "records.keep_days": 90,
    "relaunch.name_wait_s": 0,
    "relaunch.pass_env": [],
    "relaunch.person_s": 120,
}


def facts(*, number: int = 4, turn_open: bool = False):
    return SimpleNamespace(turn_number=number, turn_open=turn_open)


def agent(state: str, *, agent_id: str = "a1"):
    return SimpleNamespace(id=agent_id, kind="subagent", state=state, final=False,
                           description="worker", last_write_at=None, is_fork=False)


class Session:
    def __init__(self, *, fact=None, entries=(), complete=True, judged=True,
                 capabilities=("stale-agents",), pid=None, facts_error=None,
                 agents_error=None):
        self.pid = os.getpid() if pid is None else pid
        self.capabilities = frozenset(capabilities)
        self._facts = fact or facts()
        self._agents = SimpleNamespace(entries=tuple(entries), complete=complete,
                                       judged=judged)
        self.facts_error, self.agents_error = facts_error, agents_error
        self.closed = 0

    def facts(self):
        if self.facts_error is not None:
            raise self.facts_error
        return self._facts

    def agents(self):
        if self.agents_error is not None:
            raise self.agents_error
        return self._agents

    def close(self):
        self.closed += 1


class Turns:
    def __init__(self, session=None, error=None):
        self.session, self.error = session, error

    def find(self, *, session_id):
        if self.error is not None:
            raise self.error
        assert session_id == SID
        return self.session


class Slots:
    def __init__(self, *, pane=None, hold_error=None, ended=True,
                 wait_error=None, pane_error=None):
        self.pane = pane or SimpleNamespace(
            pane_id="%9", pane_in_mode=False, client_activity=None,
            pane_activity=None)
        self.hold_error, self.ended = hold_error, ended
        self.wait_error, self.pane_error = wait_error, pane_error
        self.calls = []

    def hold(self, slot, *, holder, seconds):
        self.calls.append(("hold", str(slot)))
        if self.hold_error is not None:
            raise self.hold_error

    def release(self, slot, *, holder):
        self.calls.append(("release", str(slot)))
        return True

    def pane_use(self, slot):
        self.calls.append(("pane_use", str(slot)))
        if self.pane_error is not None:
            raise self.pane_error
        return self.pane

    def wait_ended(self, slot, *, pane_id, timeout_s):
        self.calls.append(("wait_ended", str(slot)))
        if self.wait_error is not None:
            raise self.wait_error
        return SimpleNamespace(ended=self.ended, gone=False, dead_status=None)


class Cache:
    def __init__(self, *, kind="read", newest_at=None, reason=None):
        self.answer = SimpleNamespace(kind=kind, newest_at=newest_at, reason=reason)
        self.calls = []

    def last_requests(self, harness, session_id, **options):
        self.calls.append((harness, session_id, options))
        return self.answer


class Handle:
    def __init__(self):
        self.closed = 0

    def close(self):
        self.closed += 1


class Refusal:
    code = "refused"
    problem = "the replay is refused"


@pytest.fixture
def conn(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    ident = proc.identity(os.getpid())
    assert ident is not None
    store.insert(
        conn, request_id="r1", by="ann", harness="claude", target="slot",
        cwd="/work", values={"model": "opus", "director": []}, argv=["claude"],
        env={}, posture="operator", session_id=SID, slot="3", identity=None,
        base_env={})
    store.set_facts(conn, "r1", pid=ident.pid, pid_started=ident.started, pane_id="%9",
                    slot="3")
    yield conn
    conn.close()


def arm(conn, *, handoff="/work/h.md", at=None):
    return store.insert_run(
        conn, kind="relaunch", mode="outside", request_id="r1", session_id=SID,
        by="launcher", handoff_path=handoff, slot="3", pane_id="%9", turn_number=4,
        job="slots:relaunch-outside", at=at)


def run_outside(conn, run, monkeypatch, *, session=None, turns=None, slots_api=None,
                cache=None, comms=None, settings=None, check=None, launch=None,
                process_env=None, launch_parent=True, close=None, platform="linux"):
    session = Session() if session is None else session
    slots_api = Slots() if slots_api is None else slots_api
    cache = Cache(newest_at=NOW - 601) if cache is None else cache
    handle = Handle()
    order = []
    closed_before = []
    checked = []
    launched = []

    monkeypatch.setattr(outside.store, "is_launch_parent",
                        lambda row, root: launch_parent)
    monkeypatch.setattr(outside.proc.Handle, "open",
                        lambda pid, started: handle)
    monkeypatch.setattr(outside.proc, "process_env",
                        process_env or (lambda pid: {}))
    monkeypatch.setattr(outside, "descendants", lambda root: ())

    def fake_close(root, fixed, *, before=(), **kwargs):
        order.append("close")
        closed_before.append(tuple(before))
        if isinstance(close, BaseException):
            raise close
        if close is not None:
            return close
        return outside.CloseResult(root=root, ended=True, descendants=())

    monkeypatch.setattr(outside, "close_process", fake_close)

    def fake_check(request, env=None):
        checked.append((request, dict(env or {})))
        return check

    def fake_launch(request, env=None):
        launched.append((request, dict(env or {})))
        if callable(launch):
            return launch(request, env=env)
        return SimpleNamespace(
            base="row", outcome=SimpleNamespace(outcome="sent"), state="started",
            reason=None, line="launch r2 started", request_id="r2", finding=None,
            session_id="new-session")

    runner = outside.OutsideJob(
        conn, run.run_id, turns=turns or Turns(session), slots_api=slots_api,
        cache=cache, sessions=None, comms=comms, check=fake_check, launch=fake_launch,
        settings={**SETTINGS, **(settings or {})}, wall=lambda: NOW,
        platform=platform)
    outcome = runner.go()
    return SimpleNamespace(
        outcome=outcome, run=store.get_run(conn, run.run_id),
        events=store.run_events(conn, run.run_id), slots=slots_api, cache=cache,
        checked=checked, launched=launched, handle=handle, order=order,
        closed_before=closed_before,
        session=session, runner=runner)


def test_an_answered_turn_holds_the_close(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch,
                      session=Session(fact=facts(turn_open=True)))
    assert (got.outcome, got.run.word) == ("held", "answered")
    assert got.order == [] and got.session.closed == 1


def test_a_newer_turn_holds_the_close(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch,
                      session=Session(fact=facts(number=5)))
    assert (got.outcome, got.run.word) == ("held", "answered")


def test_a_person_is_read_immediately_before_the_close(conn, monkeypatch):
    slots_api = Slots(pane=SimpleNamespace(
        pane_id="%9", pane_in_mode=True, client_activity=None, pane_activity=None))
    got = run_outside(conn, arm(conn), monkeypatch, slots_api=slots_api)
    assert (got.outcome, got.run.word) == ("held", "person")
    assert [call[0] for call in slots_api.calls] == ["hold", "pane_use", "release"]
    assert got.order == []


def test_an_unreadable_person_check_holds_the_close(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch,
                      slots_api=Slots(pane_error=RuntimeError("slots unreadable")))
    assert (got.outcome, got.run.word) == ("held", "person")
    assert got.order == []


def test_a_person_check_that_does_not_answer_is_bounded(conn, monkeypatch):
    gate = threading.Event()

    class SlowSlots(Slots):
        def pane_use(self, slot):
            gate.wait(2)
            return self.pane

    monkeypatch.setattr(outside, "PANE_READ_S", 0.01)
    try:
        got = run_outside(conn, arm(conn), monkeypatch, slots_api=SlowSlots())
    finally:
        gate.set()
    assert (got.outcome, got.run.word) == ("held", "person")
    assert "within 0.01 s" in (got.run.detail or "") and got.order == []


@pytest.mark.parametrize("step", ["hold", "_last_reads", "_person"])
def test_a_stop_before_the_close_ends_the_outside_run_without_acting(
        conn, monkeypatch, step):
    original = getattr(outside.OutsideJob, step)

    def ask_stop(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        self.ask_stop(signal.SIGTERM)
        return result

    monkeypatch.setattr(outside.OutsideJob, step, ask_stop)
    got = run_outside(conn, arm(conn), monkeypatch)
    assert (got.outcome, got.run.word) == ("stopped", "stopped")
    assert got.order == [] and got.launched == []


@pytest.mark.parametrize("judged, capability", [
    (True, True),
    (False, False),
])
def test_a_running_agent_holds_with_or_without_a_whole_judgment(
        conn, monkeypatch, judged, capability):
    session = Session(entries=(agent("running"),), judged=judged,
                      capabilities=("stale-agents",) if capability else ())
    got = run_outside(conn, arm(conn), monkeypatch, session=session)
    assert (got.outcome, got.run.word) == ("held", "subagents")
    assert got.cache.calls == []


def test_a_judged_waiting_agent_holds_the_close(conn, monkeypatch):
    session = Session(entries=(agent("waiting"),), judged=True,
                      capabilities=("stale-agents",))
    got = run_outside(conn, arm(conn), monkeypatch, session=session)
    assert (got.outcome, got.run.word) == ("held", "subagents")
    assert got.cache.calls == [] and got.order == []


@pytest.mark.parametrize("age, outcome, word", [
    (300, "held", "subagents"),
    (601, "relaunched", None),
])
def test_an_unjudged_waiting_agent_uses_the_request_clock(
        conn, monkeypatch, age, outcome, word):
    cache = Cache(newest_at=NOW - age)
    session = Session(entries=(agent("waiting"),), judged=False, capabilities=())
    got = run_outside(conn, arm(conn), monkeypatch, session=session, cache=cache)
    assert (got.outcome, got.run.word) == (outcome, word)
    assert len(cache.calls) == 1


def test_no_answer_from_turns_uses_the_request_clock(conn, monkeypatch):
    cache = Cache(newest_at=NOW - 601)
    got = run_outside(conn, arm(conn), monkeypatch,
                      turns=Turns(error=RuntimeError("no turns")), cache=cache)
    assert got.outcome == "relaunched" and len(cache.calls) == 1


def test_the_default_cache_seam_loads_the_cache_api(conn, monkeypatch):
    cache = Cache(newest_at=NOW - 601)
    monkeypatch.setattr(outside, "_cache_api", lambda: cache)
    got = run_outside(conn, arm(conn), monkeypatch,
                      turns=Turns(error=RuntimeError("no turns")), cache=job.LOOK)
    assert got.outcome == "relaunched" and len(cache.calls) == 1


def test_an_unknown_request_read_holds_the_close(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch,
                      cache=Cache(kind="unknown", reason="subagents unreadable"),
                      session=Session(agents_error=RuntimeError("no agents")))
    assert (got.outcome, got.run.word) == ("held", "subagents-unread")


@pytest.mark.parametrize("case, setup, word", [
    ("not-slot", lambda conn, run: conn.execute(
        "UPDATE launches SET target = 'terminal' WHERE request_id = 'r1'"), "not-slot"),
    ("no-handoff", lambda conn, run: conn.execute(
        "UPDATE runs SET handoff_path = NULL WHERE run_id = ?", (run.run_id,)),
     "no-handoff-folder"),
])
def test_a_launch_shape_refusal_acts_on_nothing(conn, monkeypatch, case, setup, word):
    run = arm(conn)
    setup(conn, run)
    got = run_outside(conn, run, monkeypatch)
    assert (got.outcome, got.run.word) == ("held", word)
    assert got.order == [] and got.handle.closed == 0


def test_windows_is_refused_before_a_process_is_opened(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch, platform="win32")
    assert (got.outcome, got.run.word) == ("held", "platform")
    assert got.handle.closed == 0 and got.slots.calls == []


def test_the_platform_hold_reads_only_the_handed_platform(conn, monkeypatch):
    monkeypatch.setattr(outside, "os", SimpleNamespace(name="nt", environ=os.environ))
    got = run_outside(conn, arm(conn), monkeypatch, platform="linux")
    assert (got.outcome, got.run.word) == ("relaunched", None)


def test_a_refused_launch_check_leaves_the_process_running(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch, check=Refusal())
    assert (got.outcome, got.run.word) == ("held", "launch-check")
    assert got.order == []


def test_a_busy_slot_holds_the_close(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch,
                      slots_api=Slots(hold_error=RuntimeError("held elsewhere")))
    assert (got.outcome, got.run.word) == ("held", "busy")
    assert got.order == []


def test_a_process_that_is_not_the_launchs_is_untouched(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch, launch_parent=False)
    assert (got.outcome, got.run.word) == ("held", "not-ours")
    assert got.handle.closed == 0 and got.order == []


def test_turns_naming_another_process_holds_the_close(conn, monkeypatch):
    got = run_outside(conn, arm(conn), monkeypatch, session=Session(pid=os.getpid() + 1))
    assert (got.outcome, got.run.word) == ("held", "not-ours")
    assert got.order == []


def test_an_unreadable_process_tree_holds_the_close(conn, monkeypatch):
    original = outside.OutsideJob._descendants

    def unreadable(self, root):
        monkeypatch.setattr(outside, "descendants", lambda fixed: (_ for _ in ()).throw(
            outside.ProcessTreeUnreadable("children unreadable")))
        return original(self, root)

    monkeypatch.setattr(outside.OutsideJob, "_descendants", unreadable)
    got = run_outside(conn, arm(conn), monkeypatch)
    assert (got.outcome, got.run.word) == ("held", "not-ours")
    assert got.order == []


def test_descendants_are_read_again_after_the_person_check(conn, monkeypatch):
    late = proc.ProcId(999_999, NOW)
    reads = iter(((), (late,)))
    monkeypatch.setattr(outside.OutsideJob, "_descendants",
                        lambda self, root: next(reads))
    got = run_outside(conn, arm(conn), monkeypatch)
    assert got.outcome == "relaunched"
    assert got.closed_before == [(late,)]


@pytest.mark.parametrize("ended, wait_error", [
    (False, None),
    (True, RuntimeError("slots unreadable")),
])
def test_a_process_down_but_pane_unconfirmed_is_relaunch_failed(
        conn, monkeypatch, ended, wait_error):
    got = run_outside(conn, arm(conn), monkeypatch,
                      slots_api=Slots(ended=ended, wait_error=wait_error))
    assert (got.outcome, got.run.word) == ("relaunch-failed", "pane-kept")
    assert got.order == ["close"]


@pytest.mark.parametrize("close, detail", [
    (RuntimeError("cannot signal"), "cannot signal"),
    ("not-ended", "still runs"),
])
def test_a_process_close_failure_is_not_exited(conn, monkeypatch, close, detail):
    result = (outside.CloseResult(root=proc.ProcId(os.getpid(), 1.0), ended=False,
                                  descendants=())
              if close == "not-ended" else close)
    got = run_outside(conn, arm(conn), monkeypatch, close=result)
    assert (got.outcome, got.run.word) == ("not-exited", "close-failed")
    assert detail in (got.run.detail or "")
    assert any(event.kind == "close" for event in got.events)


def test_process_env_names_reach_the_check_and_launch(conn, monkeypatch):
    monkeypatch.setenv("PASSED", "callers-value")
    monkeypatch.setenv("ONLY_CALLER", "kept")
    got = run_outside(
        conn, arm(conn), monkeypatch, settings={"relaunch.pass_env": ["PASSED"]},
        process_env=lambda pid: {"PASSED": "old-value"})
    assert got.outcome == "relaunched"
    assert got.checked[0][1]["PASSED"] == "old-value"
    assert got.launched[0][1]["PASSED"] == "old-value"
    assert got.launched[0][1]["ONLY_CALLER"] == "kept"


def test_a_name_absent_from_a_readable_old_env_is_not_carried(
        conn, monkeypatch):
    monkeypatch.setenv("PASSED", "callers-value")
    got = run_outside(
        conn, arm(conn), monkeypatch, settings={"relaunch.pass_env": ["PASSED"]},
        process_env=lambda pid: {})
    assert got.outcome == "relaunched"
    assert "PASSED" not in got.checked[0][1] and "PASSED" not in got.launched[0][1]


def test_a_failed_env_read_uses_the_recorded_base(conn, monkeypatch):
    conn.execute("UPDATE launches SET base_env_json = ? WHERE request_id = 'r1'",
                 ('{"PASSED":"recorded-value"}',))
    got = run_outside(
        conn, arm(conn), monkeypatch, settings={"relaunch.pass_env": ["PASSED"]},
        process_env=lambda pid: None)
    assert got.outcome == "relaunched"
    assert got.launched[0][1]["PASSED"] == "recorded-value"


def test_a_credential_is_refused_after_a_failed_env_read(conn, monkeypatch):
    conn.execute("UPDATE launches SET base_env_json = ? WHERE request_id = 'r1'",
                 ('{"CLAUDE_CODE_OAUTH_TOKEN":null}',))
    got = run_outside(
        conn, arm(conn), monkeypatch,
        settings={"relaunch.pass_env": ["CLAUDE_CODE_OAUTH_TOKEN"]},
        process_env=lambda pid: None)
    assert (got.outcome, got.run.word) == ("held", "env")
    assert "CLAUDE_CODE_OAUTH_TOKEN" in (got.run.detail or "") and got.order == []


def test_job_run_dispatches_an_outside_relaunch(monkeypatch):
    closed = []
    opened = SimpleNamespace(close=lambda: closed.append(True))
    run = SimpleNamespace(mode="outside")
    made = []

    class Ordinary:
        pass

    class Outside:
        def __init__(self, conn, run_id, **seams):
            made.append((conn, run_id, seams))

        def go(self):
            return "outside-ran"

    monkeypatch.setitem(job.JOBS, "relaunch", Ordinary)
    monkeypatch.setattr(job.store, "connect", lambda create=False: opened)
    monkeypatch.setattr(job.store, "get_run", lambda conn, run_id: run)
    monkeypatch.setattr(outside, "OutsideJob", Outside)
    assert job.run("relaunch", "run-1", example=True) == "outside-ran"
    assert made == [(opened, "run-1", {"example": True})] and closed == [True]


def stuck_reading(*, newest_at=None):
    return stuck.Reading(
        "read", newest_request_at=newest_at,
        inputs=(stuck.Input("clear", "input-1", "2033-05-18T03:28:20.000000Z",
                            "timeout"),
                stuck.Input("clear", "input-2", "2033-05-18T03:31:40.000000Z",
                            "timeout")))


def restart_outside(conn, monkeypatch, *, now=NOW, reading=None, row=None,
                    session_id=SID):
    started = []
    monkeypatch.setattr(relaunch, "prepare_outside_handoff",
                        lambda *args, **kwargs: Path("/work/h.md"))
    monkeypatch.setattr(relaunch, "start_job",
                        lambda opened, run, kind, api, env: started.append(run.run_id))
    run = outside.restart(
        conn, row or store.get(conn, "r1"), session_id,
        reading=reading or stuck_reading(),
        cache=Cache(newest_at=None), slots_api=Slots(), sessions=None,
        current={"relaunch.stuck": "restart", "relaunch.fallback": ""}, now=now)
    return run, started


def test_the_stuck_trigger_starts_an_outside_run_with_its_job_and_handoff(
        conn, monkeypatch):
    run, started = restart_outside(conn, monkeypatch)
    assert run is not None and started == [run.run_id]
    assert (run.kind, run.mode, run.actor, run.handoff_path) == (
        "relaunch", "outside", store.LAUNCHER, str(Path("/work/h.md")))
    assert run.job == f"slots:{job.job_name('relaunch', run.run_id)}"


def test_a_held_outside_run_retries_after_five_minutes_but_not_twice(
        conn, monkeypatch):
    first = arm(conn)
    store.end_run(conn, first.run_id, "held", word="person",
                  at="2033-05-18T03:28:20.000000Z")
    run, started = restart_outside(conn, monkeypatch, now=NOW)
    assert run is not None and started == [run.run_id]
    again, started_again = restart_outside(conn, monkeypatch, now=NOW + 299)
    assert again is None and started_again == []


def test_an_answered_hold_is_not_retried(conn, monkeypatch):
    first = arm(conn)
    store.end_run(conn, first.run_id, "held", word="answered",
                  at="2033-05-18T03:28:20.000000Z")
    run, started = restart_outside(conn, monkeypatch)
    assert run is None and started == []


def answered_hold(conn):
    first = arm(conn, at="2033-05-18T03:23:20.000000Z")
    store.end_run(conn, first.run_id, "held", word="answered",
                  at="2033-05-18T03:28:20.000000Z")
    return first


def test_an_answered_hold_blocks_a_request_before_it_began(conn, monkeypatch):
    answered_hold(conn)
    run, started = restart_outside(
        conn, monkeypatch, reading=stuck_reading(newest_at=NOW - 700))
    assert run is None and started == []


def test_an_answered_hold_does_not_block_a_request_during_the_close(
        conn, monkeypatch):
    answered_hold(conn)
    run, started = restart_outside(
        conn, monkeypatch, reading=stuck_reading(newest_at=NOW - 400))
    assert run is not None and started == [run.run_id]


def test_an_answered_hold_does_not_block_a_request_at_its_end(conn, monkeypatch):
    answered_hold(conn)
    run, started = restart_outside(
        conn, monkeypatch, reading=stuck_reading(newest_at=NOW - 300))
    assert run is not None and started == [run.run_id]


def test_an_answered_hold_does_not_block_a_new_stuck_stretch(conn, monkeypatch):
    answered_hold(conn)
    run, started = restart_outside(
        conn, monkeypatch, reading=stuck_reading(newest_at=NOW - 100))
    assert run is not None and started == [run.run_id]


def test_an_answered_hold_does_not_block_a_request_just_before_its_end_sticking_again(
        conn, monkeypatch):
    answered_hold(conn)
    run, started = restart_outside(
        conn, monkeypatch, reading=stuck_reading(newest_at=NOW - 330))
    assert run is not None and started == [run.run_id]


def test_a_busy_launch_is_held_told_once_and_retried_by_the_watch(conn, monkeypatch):
    comms = Tells()
    settings = {"relaunch.stuck": "restart", "relaunch.fallback": ""}
    open_run = store.insert_run(
        conn, kind="clear", mode="expiry", request_id="r1", session_id=SID,
        by=store.LAUNCHER, job="slots:clear")
    started = []
    monkeypatch.setattr(relaunch, "prepare_outside_handoff",
                        lambda *args, **kwargs: Path("/work/h.md"))
    monkeypatch.setattr(relaunch, "start_job",
                        lambda opened, run, kind, api, env: started.append(run.run_id))
    monkeypatch.setattr(stuck, "read",
                        lambda *args, **kwargs: stuck_reading(newest_at=None))
    row = store.get(conn, "r1")
    run = outside.restart(
        conn, row, SID, reading=stuck_reading(), cache=Cache(newest_at=None),
        slots_api=Slots(), sessions=None, comms=comms, current=settings, now=NOW)
    assert run is None and started == []
    held = [item for item in store.runs(conn, request_id="r1")
            if item.kind == "relaunch" and item.mode == "outside"]
    assert len(held) == 1
    assert (held[0].outcome, held[0].word) == ("held", "busy")
    assert comms.operator_keys == [("held", "busy", SID)]
    assert comms.agent_keys == [("held", "busy", SID, "agents")]
    store.end_run(conn, open_run.run_id, "error", word="done")
    changed = outside.watch_runs(
        conn, cache=Cache(newest_at=None), comms=comms, slots_api=Slots(),
        sessions=None, current=settings, env={}, now=NOW + 301)
    assert len(started) == 1 and changed == tuple(started)


def test_a_not_up_run_blocks_the_chain_until_a_later_request(conn, monkeypatch):
    failed = arm(conn)
    store.add_run_event(conn, failed.run_id, "close", {},
                        at="2033-05-18T03:28:20.000000Z")
    store.end_run(conn, failed.run_id, "error", word="broken",
                  at="2033-05-18T03:28:20.000000Z")
    blocked, blocked_starts = restart_outside(conn, monkeypatch, now=NOW)
    assert blocked is None and blocked_starts == []

    reopened, starts = restart_outside(
        conn, monkeypatch, now=NOW,
        reading=stuck_reading(newest_at=NOW - 10))
    assert reopened is not None and starts == [reopened.run_id]


def test_a_not_up_run_on_a_predecessor_blocks_the_replacement_chain(
        conn, monkeypatch):
    failed = arm(conn)
    store.add_run_event(conn, failed.run_id, "close", {},
                        at="2033-05-18T03:28:20.000000Z")
    store.end_run(conn, failed.run_id, "error", word="broken",
                  at="2033-05-18T03:28:20.000000Z")
    replacement = "8a7b6c5d-4e3f-4210-9876-5a4b3c2d1e0f"
    store.insert(
        conn, request_id="r2", by="launcher", harness="claude", target="slot",
        cwd="/work", values={"model": "opus", "director": []}, argv=["claude"],
        env={}, posture="relaunched", session_id=replacement, slot="3",
        identity=None, base_env={}, relaunch_of="r1")

    run, started = restart_outside(
        conn, monkeypatch, reading=stuck_reading(),
        row=store.get(conn, "r2"), session_id=replacement)

    assert run is None and started == []

    reopened, reopened_starts = restart_outside(
        conn, monkeypatch, reading=stuck_reading(newest_at=NOW - 10),
        row=store.get(conn, "r2"), session_id=replacement)

    assert reopened is not None and reopened_starts == [reopened.run_id]


class Tells:
    GLOBAL = "global"

    def __init__(self):
        self.agent_keys, self.operator_keys, self.bodies = [], [], []
        self._seen = set()

    def policy_directors(self):
        return ()

    def split_tag(self, name):
        return name, None

    def qualify(self, name, scope):
        return name

    def tell(self, module, name, key, to, text, **options):
        key = tuple(key)
        already = key in self._seen
        self._seen.add(key)
        if not already:
            self.agent_keys.append(key)
            self.bodies.append(text)
        return SimpleNamespace(state="already-told" if already else "sent")

    def tell_operator(self, module, name, key, text, ring_line, *, ring=True):
        key = tuple(key)
        already = key in self._seen
        self._seen.add(key)
        if not already:
            self.operator_keys.append(key)
            self.bodies.append(text)
        return SimpleNamespace(copy_state="already-told" if already else "sent",
                               ring_state="not-rung" if already else "rung")


def test_a_held_run_tells_agents_and_the_operator_once_under_the_held_key(
        conn, monkeypatch):
    comms = Tells()
    settings = {"relaunch.stuck": "restart", "relaunch.fallback": "",
                "relaunch.pass_env": []}
    got = run_outside(conn, arm(conn), monkeypatch,
                      slots_api=Slots(hold_error=RuntimeError("held elsewhere")),
                      comms=comms, settings=settings)
    assert comms.operator_keys == [("held", "busy", SID)]
    assert comms.agent_keys == [("held", "busy", SID, "agents")]
    assert "did not close it: slot 3 could not be held" in comms.bodies[0]
    outside._tell_run(conn, got.run, store.get(conn, "r1"), comms=comms,
                      current=settings)
    assert len(comms.operator_keys) == 1 and len(comms.agent_keys) == 1


def test_a_close_failure_tells_once_under_the_not_up_key(conn, monkeypatch):
    comms = Tells()
    settings = {"relaunch.stuck": "restart", "relaunch.fallback": "",
                "relaunch.pass_env": []}
    got = run_outside(conn, arm(conn), monkeypatch,
                      close=RuntimeError("cannot signal"), comms=comms,
                      settings=settings)
    assert comms.operator_keys == [("not-exited", got.run.run_id)]
    assert comms.agent_keys == [("not-exited", got.run.run_id, "agents")]
    assert "process would not end" in comms.bodies[0]


def test_a_relaunched_run_with_a_finding_tells_once_as_not_up(conn, monkeypatch):
    comms = Tells()
    settings = {"relaunch.stuck": "restart", "relaunch.fallback": "",
                "relaunch.pass_env": []}
    run = arm(conn)
    store.add_run_event(conn, run.run_id, "close", {})
    store.end_run(conn, run.run_id, "relaunched", word="screen-held",
                  detail="the new session is held on a screen",
                  new_request_id="r2")
    outside._tell_run(conn, store.get_run(conn, run.run_id), store.get(conn, "r1"),
                      comms=comms, current=settings)
    assert comms.operator_keys == [("relaunched", run.run_id)]
    assert comms.agent_keys == [("relaunched", run.run_id, "agents")]
    assert "did not come up: relaunched" in comms.bodies[0]
    outside._tell_run(conn, store.get_run(conn, run.run_id), store.get(conn, "r1"),
                      comms=comms, current=settings)
    assert len(comms.operator_keys) == 1 and len(comms.agent_keys) == 1


def test_an_unconfirmed_first_turn_tells_once_as_not_up(conn, monkeypatch):
    comms = Tells()
    settings = {"relaunch.stuck": "restart", "relaunch.fallback": "",
                "relaunch.pass_env": []}

    def launch(request, *, env):
        store.insert(
            conn, request_id="r2", by="launcher", harness="claude", target="slot",
            cwd="/work", values={"model": "opus", "director": []}, argv=["claude"],
            env={}, posture="relaunched", session_id="new-session", slot="3",
            identity=None, base_env={}, relaunch_of="r1")
        store.set_state(conn, "r2", "started")
        store.set_state(conn, "r2", "ready")
        store.set_state(conn, "r2", "sending")
        store.set_state(conn, "r2", "first-sent", reason="unconfirmed")
        return SimpleNamespace(
            base="row", outcome=SimpleNamespace(outcome="unconfirmed"),
            state="started", reason=None, line="launch r2 unconfirmed",
            request_id="r2", finding=None, session_id="new-session")

    got = run_outside(conn, arm(conn), monkeypatch, comms=comms, settings=settings,
                      launch=launch)
    assert got.outcome == "relaunched"
    assert comms.operator_keys == [("relaunched", got.run.run_id)]
    assert comms.agent_keys == [("relaunched", got.run.run_id, "agents")]
    assert "did not come up: relaunched" in comms.bodies[0]


def test_a_first_turn_not_sent_tells_once_as_not_up(conn, monkeypatch):
    comms = Tells()
    settings = {"relaunch.stuck": "restart", "relaunch.fallback": "",
                "relaunch.pass_env": []}

    def launch(request, *, env):
        return SimpleNamespace(
            base="row", outcome=SimpleNamespace(outcome="refused"),
            state="started", reason=None, line="launch r2 first turn refused",
            request_id="r2", finding=None, session_id="new-session")

    got = run_outside(conn, arm(conn), monkeypatch, comms=comms, settings=settings,
                      launch=launch)
    assert got.outcome == "first-turn-not-sent"
    assert comms.operator_keys == [("first-turn-not-sent", got.run.run_id)]
    assert comms.agent_keys == [("first-turn-not-sent", got.run.run_id, "agents")]
    assert "did not come up: first-turn-not-sent" in comms.bodies[0]


def test_a_failed_relaunch_tells_once_as_not_up(conn, monkeypatch):
    comms = Tells()
    settings = {"relaunch.stuck": "restart", "relaunch.fallback": "",
                "relaunch.pass_env": []}

    def launch(request, *, env):
        return SimpleNamespace(
            base="row", outcome=SimpleNamespace(outcome="sent"),
            state="failed", reason="slots-busy", line="launch r2 failed",
            request_id="r2", finding=None, session_id="new-session")

    got = run_outside(conn, arm(conn), monkeypatch, comms=comms, settings=settings,
                      launch=launch)
    assert got.outcome == "relaunch-failed"
    assert comms.operator_keys == [("relaunch-failed", got.run.run_id)]
    assert comms.agent_keys == [("relaunch-failed", got.run.run_id, "agents")]
    assert "did not come up: relaunch-failed" in comms.bodies[0]


def test_a_successful_outside_relaunch_tells_nobody(conn, monkeypatch):
    comms = Tells()
    settings = {"relaunch.stuck": "restart", "relaunch.fallback": "",
                "relaunch.pass_env": []}

    def launch(request, *, env):
        store.insert(
            conn, request_id="r2", by="launcher", harness="claude", target="slot",
            cwd="/work", values={"model": "opus", "director": []}, argv=["claude"],
            env={}, posture="relaunched", session_id="new-session", slot="3",
            identity=None, base_env={}, relaunch_of="r1")
        store.set_state(conn, "r2", "started")
        store.set_state(conn, "r2", "ready")
        store.set_state(conn, "r2", "sending")
        store.set_state(conn, "r2", "first-sent")
        return SimpleNamespace(
            base="row", outcome=SimpleNamespace(outcome="sent"), state="started",
            reason=None, line="launch r2 started", request_id="r2", finding=None,
            session_id="new-session")

    got = run_outside(conn, arm(conn), monkeypatch, comms=comms, settings=settings,
                      launch=launch)
    assert got.outcome == "relaunched"
    assert comms.agent_keys == [] and comms.operator_keys == []


def test_an_error_after_the_outside_close_is_repairable(conn):
    run = arm(conn)
    store.add_run_event(conn, run.run_id, "close", {})
    store.end_run(conn, run.run_id, "error", word="broken")
    assert job.repairable(store.get_run(conn, run.run_id),
                          store.run_events(conn, run.run_id))


TREE_PROGRAM = r"""
import os
import signal
import subprocess
import sys
import time

role, info, events = sys.argv[1:]

def write(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (text + "\n").encode())
    finally:
        os.close(fd)

def spawn(kind):
    return subprocess.Popen(
        [sys.executable, "-u", sys.argv[0], kind, info, events],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

if role == "root":
    child = spawn("child")
    write(info, f"child={child.pid}")
    def stop(signum, frame):
        write(events, "root-term")
        late = spawn("late")
        write(info, f"late={late.pid}")
        time.sleep(0.35)
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
elif role == "child":
    grand = spawn("grand")
    write(info, f"grand={grand.pid}")
    def stop(signum, frame):
        write(events, "child-term")
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
else:
    def stop(signum, frame):
        write(events, role + "-term")
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)

while True:
    time.sleep(0.05)
"""


def wait_lines(path: Path, names: set[str], timeout_s: float = 5.0) -> dict[str, int]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            rows = path.read_text().splitlines()
        except FileNotFoundError:
            rows = []
        values = {key: int(value) for row in rows if "=" in row
                  for key, value in [row.split("=", 1)]}
        if names <= values.keys():
            return values
        time.sleep(0.02)
    raise AssertionError(f"did not read {sorted(names)} from {path}")


@pytest.mark.skipif(sys.platform not in ("linux", "darwin"),
                    reason="the outside close runs on Linux and macOS")
def test_close_process_ends_the_real_tree_root_first_and_finds_a_late_child(tmp_path):
    info, events = tmp_path / "tree.info", tmp_path / "tree.events"
    program = tmp_path / "tree.py"
    program.write_text(TREE_PROGRAM)
    parent = subprocess.Popen(
        [sys.executable, "-u", str(program), "root", str(info), str(events)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    root = proc.identity(parent.pid)
    assert root is not None
    handle = None
    try:
        pids = wait_lines(info, {"child", "grand"})
        before = outside.descendants(root)
        assert {item.pid for item in before} == {pids["child"], pids["grand"]}
        handle = proc.Handle.open(root.pid, root.started)
        result = outside.close_process(root, handle, before=before,
                                       grace_s=2.0, poll_s=0.02)
        parent.wait(timeout=5)
        pids = wait_lines(info, {"late"})
        ended = {item.pid: item for item in result.descendants}
        assert result.ended and set(ended) == {pids["child"], pids["grand"], pids["late"]}
        assert all(not proc.alive(proc.ProcId(pid, ended[pid].started)) for pid in ended)
        lines = events.read_text().splitlines()
        assert lines[0] == "root-term"
        assert {"child-term", "grand-term", "late-term"} <= set(lines[1:])
    finally:
        if handle is not None:
            handle.close()
        current = proc.identity(parent.pid)
        if current is not None:
            proc.end_tree(current, grace_s=0)
        try:
            parent.wait(timeout=2)
        except subprocess.TimeoutExpired:
            parent.kill()
            parent.wait(timeout=2)


@pytest.mark.skipif(sys.platform not in ("linux", "darwin"),
                    reason="process identities are checked on POSIX")
def test_close_process_never_signals_a_pid_with_a_different_start_time():
    survivor = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    identity = proc.identity(survivor.pid)
    assert identity is not None

    class EndedHandle:
        def end(self, grace_s):
            return None

    wrong = proc.ProcId(identity.pid, identity.started - 10)
    try:
        result = outside.close_process(proc.ProcId(2_000_000_000, 1.0), EndedHandle(),
                                       before=(wrong,), grace_s=0, poll_s=0.01)
        assert result.descendants[0].ended_by == "with-parent"
        assert survivor.poll() is None
    finally:
        current = proc.identity(survivor.pid)
        if current is not None:
            proc.end_tree(current, grace_s=0)
        survivor.wait(timeout=2)


def test_close_process_fails_after_an_unresolved_descendant_read(monkeypatch):
    root = proc.ProcId(1001, 10.0)
    child = proc.ProcId(1002, 11.0)
    live = {root: True, child: True}
    read_started = threading.Event()

    class EndingHandle:
        def end(self, grace_s):
            assert read_started.wait(1)
            live[root] = False

    def unreadable(fixed):
        assert fixed == root
        read_started.set()
        raise outside.ProcessTreeUnreadable("children unreadable")

    def end_tree(fixed):
        assert fixed == child
        live[child] = False

    monkeypatch.setattr(outside, "descendants", unreadable)
    monkeypatch.setattr(outside.proc, "alive", lambda fixed: live[fixed])
    monkeypatch.setattr(outside.proc, "end_tree", end_tree)

    with pytest.raises(outside.ProcessTreeUnreadable) as caught:
        outside.close_process(root, EndingHandle(), before=(child,),
                              grace_s=1, poll_s=0.001)

    result = caught.value.result
    assert result is not None and result.ended
    assert result.descendants == (
        outside.EndedProcess(child.pid, child.started, "end-tree"),)
    assert not live[child]
