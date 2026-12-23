"""A queued run of a rounds step that records its own result: the tick reads rounds once,
ends a running job whose run has its result recorded, its tree a tick later when its
harness still lives, and settles it done; a job not running with a result is ended done
and never launched again; and a run that ends where it would read done without that
result ends no-result, failed, its waiters held."""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from moxi import modules, proc
from moxi_launcher import queue, queue_store, round_step, step_result, store, tick
from test_queued_check import all_events, events, find
from test_round_step import Rounds
from test_tick import (Launcher, Usage, end_at_wall_clock, end_row, write_later_result,
                       write_rotation)

AT = "2026-12-13T08:06:36Z"
SLEEPER = ("import subprocess, sys, time\n"
           "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3600)'])\n"
           "print(child.pid, flush=True)\n"
           "time.sleep(3600)\n")


class Results:
    """rounds' read API at interface 10: `launch_results` answers from `answers`."""

    def __init__(self) -> None:
        self.answers: dict[str, dict] = {}
        self.calls: list[tuple[list[str], object, object]] = []
        self.raise_with: Exception | None = None

    def claim(self, rid: str, *, verdict: str | None = "fold-first", claimed: bool = True,
              step: str = "verify-design", stage: str | None = None) -> None:
        self.answers[rid] = {
            "round": "p/r", "step": step, "stage": stage,
            "claimed": {"n": 5, "at": AT} if claimed else None,
            "result": {"kind": "design", "pass": "re-check", "verdict": verdict,
                       "report": "r.md", "n": 7, "at": AT} if verdict else None}

    def launch_results(self, launches, since=None, steps=None):
        self.calls.append((list(launches), since, steps))
        if self.raise_with is not None:
            raise self.raise_with
        asked = set(launches) | set(steps or {})
        return {rid: answer for rid, answer in self.answers.items() if rid in asked}


class NoResults:
    """rounds older than the stage: no `launch_results`."""


class Sleeper(Launcher):
    """The launcher's `launch`, whose run is a real process that starts a child sleeping
    an hour: a background command that never comes back."""

    def __init__(self) -> None:
        super().__init__()
        self.started: list[tuple[proc.ProcId, proc.ProcId]] = []

    def __call__(self, request, *, env=None):
        out = super().__call__(request, env=env)
        parent = subprocess.Popen([sys.executable, "-c", SLEEPER], stdout=subprocess.PIPE,
                                  text=True)
        child_pid = int(parent.stdout.readline())
        ids = []
        for pid in (parent.pid, child_pid):
            ident = proc.identity(pid)
            assert ident is not None
            ids.append(proc.ProcId(pid, ident.started))
        self.started.append((ids[0], ids[1]))
        conn = store.connect()
        try:
            conn.execute("UPDATE launches SET pid = ?, pid_started = ? WHERE request_id = ?",
                         (ids[0].pid, ids[0].started, request.request_id))
            conn.commit()
        finally:
            conn.close()
        return out

    def alive(self) -> list[bool]:
        return [proc.alive(one) for pair in self.started for one in pair]

    def stop(self) -> None:
        for pair in self.started:
            for one in pair:
                if proc.alive(one):
                    proc.end_tree(one, grace_s=1.0)


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    real_end_tree = queue.end_tree

    def end_tree(row):
        # The fake launcher's rows name the test process: never end it.
        return "refused: the test process" if row.pid == os.getpid() else real_end_tree(row)

    monkeypatch.setattr(queue, "end_tree", end_tree)
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture
def rounds(monkeypatch, tmp_path):
    found = Rounds(tmp_path)
    monkeypatch.setattr(round_step, "rounds_api", lambda: found)
    write_rotation(("c1", "claude", 2))
    return found


@pytest.fixture
def results() -> Results:
    return Results()


@pytest.mark.parametrize("offered, read", [
    (frozenset(range(1, 9)), False), (frozenset({*range(1, 9), 10}), True)],
    ids=["step-scratch-only", "launch-results"])
def test_the_result_is_read_only_at_the_interface_that_offers_it(
        monkeypatch, offered, read):
    """Interface 8 is another call of rounds (`make_step_scratch`), so a rounds offering
    that and no more is not asked for a result."""
    api = Results()
    monkeypatch.setattr(modules, "available", lambda name: name == "rounds")
    monkeypatch.setattr(modules, "load", lambda name, interface=None: SimpleNamespace(
        ok=interface in offered, api=api if interface in offered else None))
    assert step_result.rounds_api() is (api if read else None)


@pytest.fixture
def sleeper():
    found = Sleeper()
    yield found
    found.stop()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "b.md"
    path.write_text("Check it.\n")
    return path


def add(brief, tmp_path, job_id: str, **flags) -> queue_store.Job:
    work = tmp_path / "work" / job_id
    work.mkdir(parents=True, exist_ok=True)
    flags.setdefault("work", "recheck")
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), cwd=str(work),
                          job_id=job_id, harness="claude", notify="lead", **flags))
    return find(job_id)


def run(rounds, results, launcher=None):
    return tick.tick(room_api=Usage(), teller=None, launch=launcher or Launcher(),
                     rounds_api=rounds, check_api=None, result_api=results)


def rid_of(job_id: str, n: int = -1) -> str:
    return find(job_id).runs[n]["request_id"]


def notices(job_id: str) -> list[str]:
    return [e.detail["text"] for e in events(job_id, "notice")]


def waiter_settles(job_id: str, results) -> queue_store.Job | None:
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        row = store.get(conn, job.request_id)
        return tick.settle(conn, job, row, tick.end_of(conn, row), room_api=None,
                           result_api=results)
    finally:
        conn.close()


def set_job(job_id: str, **changes) -> None:
    conn = store.connect()
    try:
        queue_store.update(conn, find(job_id).seq, **changes)
    finally:
        conn.close()


# -- a recorded result ends the run -----------------------------------------------------


def test_a_recorded_result_ends_the_run_and_the_job_is_done(brief, tmp_path, rounds,
                                                            results, sleeper):
    add(brief, tmp_path, "r")
    run(rounds, results, sleeper)
    run(rounds, results, sleeper)
    assert find("r").state == "running"
    assert sleeper.alive() == [True, True]
    results.claim(rid_of("r"))
    ticked = run(rounds, results, sleeper)
    assert len(events("r", step_result.RECORDED)) == 1
    assert find("r").last_run[step_result.RESULT]["result"]["verdict"] == "fold-first"
    assert sleeper.alive() == [False, False]
    assert any("its session: ended" in line for line in ticked.lines)
    run(rounds, results, sleeper)
    job = find("r")
    assert (job.state, job.reason) == ("done", step_result.RECORDED)
    assert job.last_run["end"]["outcome"] == step_result.RECORDED
    told = [t for t in notices("r") if "ended done" in t]
    assert len(told) == 1 and "recorded p/r's verify-design result (fold-first)" in told[0]
    assert "the queue ended its session" in told[0]
    assert len(sleeper.requests) == 1


def test_the_grace_ends_the_tree_a_tick_after_a_held_exit(brief, tmp_path, rounds, results,
                                                          sleeper, monkeypatch):
    add(brief, tmp_path, "r")
    run(rounds, results, sleeper)
    asked: list[str] = []
    monkeypatch.setattr(queue, "end_launch",
                        lambda row, env=None: asked.append(row.request_id) or "held")
    results.claim(rid_of("r"))
    run(rounds, results, sleeper)
    assert asked == [rid_of("r")] and sleeper.alive() == [True, True]
    run(rounds, results, sleeper)
    assert len(events("r", step_result.TREE_ENDED)) == 1
    assert sleeper.alive() == [False, False]
    run(rounds, results, sleeper)
    assert find("r").state == "done"
    assert len(events("r", step_result.TREE_ENDED)) == 1


def test_a_wall_clock_cut_after_a_recorded_result_starts_no_second_run(brief, tmp_path,
                                                                        rounds, results):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    run(rounds, results, launcher)
    end_at_wall_clock(rid_of("r"))
    waiter_settles("r", results)
    assert find("r").state == "continuing"
    results.claim(rid_of("r", 0))
    run(rounds, results, launcher)
    job = find("r")
    assert (job.state, job.reason) == ("done", step_result.RECORDED)
    assert [e.detail["cause"] for e in events("r", "ended")][-1] == step_result.RECORDED
    assert len(launcher.requests) == 1


@pytest.mark.parametrize("state", ["continuing", "held", "waiting"])
def test_a_job_not_running_with_a_result_is_ended_done(brief, tmp_path, rounds, results,
                                                       state):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    add(brief, tmp_path, "tail", after=["r"])
    run(rounds, results, launcher)
    end_row(rid_of("r"), lost=True)
    waiter_settles("r", results)
    assert find("r").state == "continuing"
    if state == "held":
        set_job("r", state="held", reason="held by hand")
    elif state == "waiting":
        set_job("r", state="waiting", reason="backoff c1 until 2026-01-01T00:00:00Z")
    results.claim(rid_of("r", 0))
    run(rounds, results, launcher)
    assert find("r").state == "done"
    assert len(launcher.requests) == 2 and find("tail").runs
    assert any(t.startswith("queue: r: r ended done: its run recorded") for t in notices("r"))


@pytest.mark.parametrize("step, owes", [("verify-build", True), ("land", False)])
def test_a_job_ended_done_between_runs_owes_the_check_its_step_is_read_for(
        brief, tmp_path, rounds, results, step, owes):
    """No settle ends this job, and the stage's check still follows its verification."""
    launcher = Launcher()
    add(brief, tmp_path, "r")
    run(rounds, results, launcher)
    end_row(rid_of("r"), lost=True)
    waiter_settles("r", results)
    job = find("r")
    assert job.state == "continuing"
    set_job("r", settings={**job.settings, queue_store.CHECK_OWED_TRIES: 3,
                           round_step.ROUND_STEP: {"round": "p/r", "stage": "B2",
                                                   "step": step, "role": None}})
    results.claim(rid_of("r", 0), verdict="publishable", step=step, stage="B2")
    run(rounds, results, launcher)
    job = find("r")
    assert (job.state, job.reason) == ("done", step_result.RECORDED)
    assert (job.settings.get(queue_store.CHECK_OWED) is True) is owes
    assert (queue_store.CHECK_OWED_TRIES in job.settings) is not owes


def test_a_run_without_a_result_waits_as_now(brief, tmp_path, rounds, results):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    run(rounds, results, launcher)
    for _ in range(2):
        run(rounds, results, launcher)
    assert find("r").state == "running"
    end_at_wall_clock(rid_of("r"))
    run(rounds, results, launcher)
    run(rounds, results, launcher)
    job = find("r")
    assert job.state == "running" and len(job.runs) == 2
    assert job.runs[0]["end"]["outcome"] == "cut-off"
    assert len(launcher.requests) == 2


@pytest.mark.parametrize("api", ["raises", "none", "old"])
def test_without_a_reading_the_tick_is_as_today(brief, tmp_path, rounds, results, api):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    run(rounds, results, launcher)
    results.claim(rid_of("r"))
    results.raise_with = RuntimeError("rounds broke")
    given = {"raises": results, "none": None, "old": NoResults()}[api]
    ticked = run(rounds, given, launcher)
    assert find("r").state == "running" and not events("r", step_result.RECORDED)
    said = [line for line in ticked.lines if "rounds could not say" in line]
    assert len(said) == (1 if api == "raises" else 0)


def test_a_keep_open_job_is_marked_not_ended_and_settles_done_at_its_end(
        brief, tmp_path, rounds, results, monkeypatch):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    run(rounds, results, launcher)
    job = find("r")
    set_job("r", settings={**job.settings, "keep_open": True})
    monkeypatch.setattr(queue, "end_launch", lambda row, env=None: pytest.fail("ended"))
    monkeypatch.setattr(queue, "end_tree", lambda row: pytest.fail("ended"))
    results.claim(rid_of("r"))
    run(rounds, results, launcher)
    run(rounds, results, launcher)
    assert find("r").state == "running" and len(events("r", step_result.RECORDED)) == 1
    end_row(rid_of("r"), None)
    run(rounds, results, launcher)
    job = find("r")
    assert (job.state, job.reason) == ("done", step_result.RECORDED)
    told = [t for t in notices("r") if "ended done" in t]
    assert told and "ended its session" not in told[0]


def test_one_call_a_tick_with_every_runs_id_and_none_without_a_run(brief, tmp_path,
                                                                    rounds, results):
    launcher = Launcher()
    add(brief, tmp_path, "a")
    add(brief, tmp_path, "b")
    add(brief, tmp_path, "c")
    run(rounds, results, launcher)
    assert results.calls == []
    set_job("c", state="continuing", runs=[{"request_id": "req-c1"}])
    run(rounds, results, launcher)
    assert len(results.calls) == 1
    assert set(results.calls[0][0]) == {rid_of("a"), rid_of("b"), "req-c1"}


def test_a_command_job_is_never_read(brief, tmp_path, rounds, results, monkeypatch):
    monkeypatch.setattr(tick._Tick, "_start_command", lambda self, job, request_id=None: None)
    queue.add(queue.Asked(command=True, argv=["true"], caller_cwd=str(tmp_path),
                          cwd=str(tmp_path), job_id="cmd"))
    run(rounds, results)
    set_job("cmd", state="held", runs=[{"request_id": "req-cmd"}])
    results.claim("req-cmd")
    run(rounds, results)
    assert results.calls == [] and find("cmd").state == "held"


# -- no result at an end ----------------------------------------------------------------


@pytest.mark.parametrize("by", ["waiter", "tick"])
def test_a_recheck_that_ends_its_turn_without_a_verdict_ends_no_result(
        brief, tmp_path, rounds, results, by):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    add(brief, tmp_path, "tail", after=["r"])
    run(rounds, results, launcher)
    results.claim(rid_of("r"), verdict=None)
    run(rounds, results, launcher)
    assert find("r").state == "running" and not events("r", step_result.RECORDED)
    end_row(rid_of("r"), 0)
    if by == "waiter":
        waiter_settles("r", results)
    run(rounds, results, launcher)
    job = find("r")
    assert (job.state, job.reason) == ("failed", step_result.NO_RESULT)
    assert events("r", "ended")[-1].detail["cause"] == step_result.NO_RESULT
    assert len(events("r", step_result.NO_RESULT)) == 1
    said = notices("r")
    assert not any("ended done" in t for t in said)
    told = [t for t in said if "ended no-result" in t]
    assert len(told) == 1
    assert "ended no-result: its run claimed p/r's verify-design" in told[0]
    assert "Held behind it: 1 job(s), first tail" in told[0]
    assert find("tail").reason == "after-failed r"
    assert any("which ended failed (no-result)" in t for t in notices("tail"))
    assert len(launcher.requests) == 1
    for _ in range(2):
        run(rounds, results, launcher)
    assert len(launcher.requests) == 1
    queue.add(queue.Asked(again="r", caller_cwd=str(tmp_path), job_id="r2"))
    run(rounds, results, launcher)
    assert len(launcher.requests) == 2 and find("r2").runs


def test_a_verdict_read_only_at_the_end_settles_done(brief, tmp_path, rounds, results):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    add(brief, tmp_path, "tail", after=["r"])
    run(rounds, results, launcher)
    end_row(rid_of("r"), 0)
    results.claim(rid_of("r"))
    waiter_settles("r", results)
    job = find("r")
    assert (job.state, job.reason) == ("done", step_result.RECORDED)
    assert len([t for t in notices("r") if "ended done: its run recorded" in t]) == 1
    run(rounds, results, launcher)
    assert len(launcher.requests) == 2 and find("tail").runs


def test_a_never_claimed_run_of_a_result_step_ends_no_result(brief, tmp_path, rounds,
                                                             results):
    launcher = Launcher()
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id="v",
                          round="p/r", step="verify-design", harness="claude"))
    run(rounds, results, launcher)
    rid = rid_of("v")
    results.claim(rid, verdict=None, claimed=False)
    results.answers[rid]["claimed"] = None
    end_row(rid, 0)
    run(rounds, results, launcher)
    job = find("v")
    assert (job.state, job.reason) == ("failed", step_result.NO_RESULT)
    assert results.calls[-1][2] == {rid: {"round": "p/r", "stage": None,
                                          "step": "verify-design"}}
    assert any("its run never claimed p/r's verify-design" in t for t in notices("v"))


def test_a_build_step_job_whose_builder_claim_has_no_answer_ends_done(brief, tmp_path,
                                                                       rounds, results):
    launcher = Launcher()
    queue.add(queue.Asked(brief_file=str(brief), caller_cwd=str(tmp_path), job_id="b",
                          round="p/r", stage="B2", step="build", harness="claude"))
    add(brief, tmp_path, "tail", after=["b"])
    run(rounds, results, launcher)
    rid = rid_of("b")
    end_row(rid, 0)
    waiter_settles("b", results)
    assert (find("b").state, find("b").reason) == ("done", None)
    assert results.calls[-1][2] == {rid: {"round": "p/r", "stage": "B2", "step": "build"}}
    run(rounds, results, launcher)
    assert len(launcher.requests) == 2 and find("tail").runs


def test_out_of_scope_ends_done_and_its_tail_launches(brief, tmp_path, rounds, results):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    add(brief, tmp_path, "tail", after=["r"])
    run(rounds, results, launcher)
    end_row(rid_of("r"), 0)
    run(rounds, results, launcher)
    assert (find("r").state, find("r").reason) == ("done", None)
    assert len(launcher.requests) == 2 and find("tail").runs


def test_an_end_that_is_not_done_keeps_its_outcome(brief, tmp_path, rounds, results):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    run(rounds, results, launcher)
    results.claim(rid_of("r"), verdict=None)
    end_at_wall_clock(rid_of("r"))
    run(rounds, results, launcher)
    job = find("r")
    assert job.runs[0]["end"]["outcome"] == "cut-off"
    assert (job.state, len(job.runs), len(launcher.requests)) == ("running", 2, 2)
    results.claim(rid_of("r"), verdict=None)
    queue.remove("r", end=True)
    end_row(rid_of("r"), lost=True)
    run(rounds, results, launcher)
    assert find("r").state == "removed"
    assert not all_events(step_result.NO_RESULT)


def test_the_third_cut_in_a_row_with_a_claim_and_no_result_is_a_wall_clock_loop(
        brief, tmp_path, rounds, results):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    run(rounds, results, launcher)
    for _ in range(tick.wall_clock_cutoffs()):
        results.claim(rid_of("r"), verdict=None)
        end_at_wall_clock(rid_of("r"))
        run(rounds, results, launcher)
    job = find("r")
    assert (job.state, job.reason, len(job.runs)) == ("failed", "wall-clock-loop", 3)
    assert not all_events(step_result.NO_RESULT)


@pytest.mark.parametrize("how", ["turn-failed", "lost"])
def test_a_turn_failure_or_a_first_lost_run_with_a_claim_and_no_result_keeps_its_outcome(
        brief, tmp_path, rounds, results, how):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    run(rounds, results, launcher)
    results.claim(rid_of("r"), verdict=None)
    results.calls.clear()
    if how == "turn-failed":
        write_later_result(rid_of("r"), "error", "the tool server crashed")
        end_row(rid_of("r"), 0)
    else:
        end_row(rid_of("r"), lost=True)
    waiter_settles("r", results)
    job = find("r")
    want = (("failed", "turn-failed") if how == "turn-failed"
            else ("continuing", "lost"))
    assert (job.state, job.runs[0]["end"]["outcome"]) == want
    assert not all_events(step_result.NO_RESULT) and results.calls == []


def test_an_unread_result_ends_no_result_and_an_old_rounds_done(brief, tmp_path, rounds,
                                                                results):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    add(brief, tmp_path, "s")
    add(brief, tmp_path, "tail", after=["r"])
    run(rounds, NoResults(), launcher)
    results.raise_with = RuntimeError("the log is torn")
    end_row(rid_of("r"), 0)
    waiter_settles("r", results)
    job = find("r")
    assert (job.state, job.reason) == ("failed", step_result.NO_RESULT)
    assert job.last_run["end"][step_result.UNREAD] == "the log is torn"
    assert any("rounds could not say whether its run recorded a step result (the log is "
               "torn)" in t for t in notices("r"))
    end_row(rid_of("s"), 0)
    waiter_settles("s", NoResults())
    assert find("s").state == "done"
    run(rounds, NoResults(), launcher)
    assert find("tail").reason == "after-failed r"


def test_one_read_at_an_end_and_none_at_an_end_that_is_not_done(brief, tmp_path, rounds,
                                                                results):
    launcher = Launcher()
    add(brief, tmp_path, "r")
    add(brief, tmp_path, "f")
    run(rounds, NoResults(), launcher)
    end_row(rid_of("r"), 0)
    waiter_settles("r", results)
    assert [call[0] for call in results.calls] == [[rid_of("r")]]
    results.calls.clear()
    end_row(rid_of("f"), 3)
    waiter_settles("f", results)
    assert find("f").state == "failed" and results.calls == []


@pytest.mark.parametrize("kind", ["command", "base", "marked"])
def test_no_read_at_a_done_end_of_a_command_job_a_fork_base_or_a_marked_run(
        brief, tmp_path, rounds, results, monkeypatch, kind):
    launcher = Launcher()
    if kind == "command":
        monkeypatch.setattr(tick._Tick, "_start_command",
                            lambda self, job, request_id=None: None)
        queue.add(queue.Asked(command=True, argv=["true"], caller_cwd=str(tmp_path),
                              cwd=str(tmp_path), job_id="r"))
        add(brief, tmp_path, "other")
        run(rounds, NoResults(), launcher)
        set_job("r", state="running", runs=[{"request_id": rid_of("other")}],
                request_id=rid_of("other"))
    else:
        add(brief, tmp_path, "r")
        run(rounds, NoResults(), launcher)
        job = find("r")
        if kind == "base":
            set_job("r", settings={**job.settings, "base": True})
        else:
            runs = [dict(one) for one in job.runs]
            runs[-1][step_result.RESULT] = step_result.mark(
                rid_of("r"), {"round": "p/r", "step": "verify-design", "stage": None,
                              "result": {"verdict": "publishable", "at": AT}},
                end_asked=False)
            set_job("r", runs=runs)
    results.claim(rid_of("r"), verdict=None)
    end_row(rid_of("r"), 0)
    waiter_settles("r", results)
    job = find("r")
    assert results.calls == []
    assert job.state == "done"
    assert job.reason == (step_result.RECORDED if kind == "marked" else None)
