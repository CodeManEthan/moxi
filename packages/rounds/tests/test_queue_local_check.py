"""A batch's local check (`ci.local`) beside the lander's passes: while it waits for its
place or runs, the other batches are read, built, pushed and landed, and only its own
batch waits for its result. One run of the lander is in the machine's check line at a
time: a newer batch's check gives way to an older batch's run, and every start gets an
end on its batch. The check at a red batch's base, each way a batch ends, a lander that
ended, an install update, a run rerun by hand, a job cancelled before its try and the
critical hold are here too."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_critical_hold import alone_batches, decisions, history, kept_places, raise_alone
from test_queue_batch import (  # noqa: F401 -- fixtures
    IN_SCOPED, LOCAL_FAILED, OTHER, ROUND, Killed, attempt, configure, events, fake,
    lander_pass, queue, ready, repo, untried_reruns)
from test_queue_retest import RETEST_SETTING, configure_retest, install_retest
from test_queue_stack import pass_obj

from moxi_rounds import (batching, check_line, checking, ci, critical_hold, joining, places,
                         queue_ci, queue_file, queue_view, quiet, rebuilding, settings)

THIRD = "proj-a/c-round"
LOCAL = 'ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }'
LOCAL_STACK = f"batches_at_once = 2\n{LOCAL}"
LOCAL_RETEST = "batches_at_once = 2\n" + RETEST_SETTING.replace(
    'local = "none"', 'local = { command = "ci-local" }')


def local_gated(fake) -> threading.Event:
    """Hold every local check `fake` starts, waiting for its place, until the returned
    event is set."""
    fake.local_gate = threading.Event()
    return fake.local_gate


def let_go(fake) -> None:
    """Open `fake`'s local gate and wait for every run it started to end."""
    fake.local_gate.set()
    for one in fake.started:
        assert one.wait(fake.GATE_S)


def local_place() -> Path:
    return places.worktree_dir(settings.load()) / "proj-a" / batching.LOCAL_PLACE


def held():
    """The local check the lander holds now, or None."""
    return batching._LOCAL_CHECKS.get(str(local_place()))


def runs_of(batch_id: str, kind: str) -> list[dict]:
    return [one for one in queue().batch(batch_id).runs if one.get("kind") == kind]


def kinds_of(batch_id: str) -> list[str]:
    return [str(one.get("kind")) for one in queue().batch(batch_id).runs]


def fail_starts(fake, refused: set[str]) -> None:
    """Make `fake` refuse to start a local check of a batch whose id is in `refused`, as
    a start that fails does."""
    real = fake.start_local

    def start_local(place, values, **more):
        if values["stage"] in refused:
            raise OSError("no room for the check's tag file")
        return real(place, values, **more)

    fake.start_local = start_local


def stack_with_newer_check(ready, fake, lander_pass, configure,
                           setting: str | None = LOCAL_STACK):
    """Two stacked batches with CI pending: the lower one's local check passed, and the
    upper one's check waits for its place in the line (with `setting` None, the project
    is configured already). Both batches, and the gate."""
    if setting is not None:
        configure(setting)
    fake.word = ci.PENDING
    ready()
    lander_pass()
    lander_pass()
    gate = local_gated(fake)
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    lower, upper = queue().running_batches()
    assert upper.on == lower.id
    assert [one["exit_code"] for one in runs_of(lower.id, batching.LOCAL)] == [0]
    waiting = held()
    assert waiting.batch == upper.id and not waiting.handle.ended()
    return lower, upper, gate


# -- the other batches go on --------------------------------------------------------------

def test_an_older_batch_green_on_ci_lands_in_the_pass_while_a_newer_check_waits(
        repo, ready, fake, lander_pass, configure):
    configure(LOCAL_STACK)
    fake.word = ci.PENDING
    ready()
    lander_pass()
    lander_pass()
    local_gated(fake)
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    lower, upper = queue().running_batches()
    waiting = held()
    assert waiting.batch == upper.id and not waiting.handle.ended()
    fake.words[str(lower.candidate)] = ci.GREEN

    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert held() is waiting and not waiting.handle.ended()
    assert fake.locals == [lower.candidate]
    assert kinds_of(upper.id).count(batching.LOCAL_STARTED) == 1
    assert batching.LOCAL_ENDED not in kinds_of(upper.id)


def test_while_a_check_waits_the_next_batches_are_built_and_pushed_up_to_the_cap(
        repo, ready, fake, lander_pass, configure):
    configure(LOCAL_STACK)
    fake.word = ci.PENDING
    local_gated(fake)
    ready()
    lander_pass()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    ready(THIRD, branch="third", file="third.txt")
    lander_pass()
    lander_pass()

    running = queue().running_batches()
    assert len(running) == 2 and running[1].on == running[0].id
    assert all(batching.PUSHED in kinds_of(one.id) for one in running)
    assert queue().member(THIRD, "B1").state == queue_file.QUEUED
    assert fake.local_starts == [running[0].candidate]
    assert len(fake.started) == 1 and fake.locals == []
    assert held().batch == running[0].id


def test_a_batch_green_on_ci_waits_for_its_check_and_lands_the_pass_after_it(
        repo, ready, fake, lander_pass, configure, tmp_path):
    configure(LOCAL)
    local_gated(fake)
    tip = ready().rev()
    for now in range(5):
        lander_pass(float(now))
    batch = queue().running()
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert batching.READ in kinds_of(batch.id) and fake.locals == []
    assert batching.LOCAL not in kinds_of(batch.id)

    let_go(fake)
    lander_pass(5.0)

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    ran = events(tmp_path, ROUND, checking.RAN)[-1]
    assert (ran["step"], ran["commit"], ran["candidate"], ran["exit_code"],
            ran["check_lock"], ran["argv"]) == (
                ci.LOCAL, tip, batch.candidate, 0, 1, ["ci-local", batch.candidate])
    assert fake.local_values[-1]["tip"] == batch.candidate


def test_a_check_whose_thread_cant_run_its_command_fails_the_pass_at_the_worktree(
        repo, ready, fake, configure):
    configure(LOCAL)

    def local(place, values, *, wait_s=None):
        raise OSError("no room for the check's log")

    fake.local = local
    ready()
    said: list[str] = []
    outcomes = []
    for now in range(3):
        outcomes.append(batching.step("proj-a", candidate_ci=fake, comms=None,
                                      say=said.append, clock=lambda now=now: float(now),
                                      lock_wait_s=0))
        if fake.started:
            assert fake.started[-1].wait(fake.GATE_S)
    batch = queue().running()
    ended = runs_of(batch.id, batching.LOCAL_ENDED)
    assert ended and ended[0]["why"] == "it could not run: no room for the check's log"
    failed = [one.failed for one in outcomes if one.failed is not None]
    assert failed and failed[0][0] == batching.WORKTREE_STEP
    assert "could not run: no room for the check's log" in failed[0][1]
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH


def test_a_red_ci_asks_its_rerun_at_once_and_waits_for_the_check_to_judge(
        repo, ready, fake, lander_pass, configure):
    configure(LOCAL)
    local_gated(fake)
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    lander_pass(0.0)
    parent = queue().running()
    assert fake.reruns == [] and not held().handle.ended()

    lander_pass(0.0)

    assert fake.reruns == [(("101",), True)]
    (rerun,) = runs_of(parent.id, batching.RERUN)
    assert rerun["runs"] == ["101"] and rerun["local"] is False
    lander_pass(batching.ABSENT_S)
    lander_pass(batching.ABSENT_S + 1)
    assert fake.reruns == [(("101",), True)] and fake.failure_reads == []
    assert batching.FAILURES not in kinds_of(parent.id)
    assert not queue().batch(parent.id).ended

    let_go(fake)
    lander_pass(batching.ABSENT_S + 2)

    assert fake.failure_reads == [parent.candidate]
    assert [one["failures"] for one in runs_of(parent.id, batching.FAILURES)] == [[IN_SCOPED]]
    assert queue().batch(parent.id).why == batching.HALVED_WHY


@pytest.mark.parametrize("second", ["green", "red"])
def test_a_red_check_runs_again_before_ci_ends_and_never_a_third_time(
        repo, ready, fake, lander_pass, configure, tmp_path, second):
    configure(LOCAL)
    main_head = repo.rev("main")
    fake.word, fake.local_code = ci.PENDING, 1
    ready()
    lander_pass()
    batch = queue().running()
    gate = local_gated(fake)
    fake.local_code = 0 if second == "green" else 1
    fake.local_codes[main_head] = 1

    lander_pass()

    assert fake.local_starts == [batch.candidate, batch.candidate]
    assert runs_of(batch.id, batching.READ)[-1]["reading"] == ci.PENDING
    fake.word = ci.GREEN
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    for now in range(6):
        lander_pass(float(now))

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert fake.local_starts.count(batch.candidate) == 2
    results = [one["exit_code"] for one in runs_of(batch.id, batching.LOCAL)]
    if second == "green":
        assert results == [1, 0] and batching.FAILURES not in kinds_of(batch.id)
        return
    assert results == [1, 1]
    assert [one["failures"] for one in runs_of(batch.id, batching.FAILURES)] == [
        [LOCAL_FAILED]]
    assert fake.local_starts.count(main_head) == 1
    assert events(tmp_path, ROUND, ci.READ)[-1]["excused"] == [LOCAL_FAILED]


def test_the_check_at_the_base_waits_beside_the_pass_while_an_older_batch_lands(
        repo, ready, fake, lander_pass, configure):
    configure(LOCAL)
    main_head = repo.rev("main")
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    fake.word = ci.PENDING
    first, second = queue().running_batches()
    assert (first.role, second.role) == (batching.HALF, batching.HALF)
    assert first.main == second.main == main_head
    fake.local_codes[str(second.candidate)] = 1
    fake.words[str(second.candidate)] = ci.GREEN
    for _ in range(3):
        lander_pass(batching.ABSENT_S)
    assert [one["exit_code"] for one in runs_of(second.id, batching.LOCAL)] == [1, 1]
    gate = local_gated(fake)

    lander_pass(batching.ABSENT_S)

    at_base = held()
    assert (at_base.batch, at_base.head, at_base.commit) == (second.id, True, main_head)
    (started,) = [one for one in runs_of(second.id, batching.LOCAL_STARTED)
                  if one.get("head")]
    assert started["head"] == started["commit"] == main_head
    fake.words[str(first.candidate)] = ci.GREEN
    lander_pass(batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert held() is at_base and not at_base.handle.ended()

    gate.set()
    assert at_base.handle.wait(fake.GATE_S)
    lander_pass(batching.ABSENT_S)
    (at_head,) = [one for one in queue().head_runs
                  if one.get("head") == main_head and one.get("kind") == batching.LOCAL]
    assert at_head["exit_code"] == 0
    (ended,) = runs_of(second.id, batching.LOCAL_ENDED)
    assert (ended["why"], ended["head"], ended["tag"]) == (
        batching.AT_HEAD_WHY, main_head, started["tag"])
    assert held() is not at_base
    assert len([one for one in queue().head_runs if one.get("head") == main_head
                and one.get("kind") == batching.LOCAL]) == 1


# -- each way a batch ends -----------------------------------------------------------------

def _leave(ready, fake, lander_pass):
    joining.leave(ROUND, "B1", by="coder")
    lander_pass()


def _pause(ready, fake, lander_pass):
    pass_obj(fake).pause("a pause for the test", queue().running())
    queue_file.append("proj-a", {"event": queue_file.RESUMED})
    lander_pass()


def _below(ready, fake, lander_pass):
    joining.leave(ROUND, "B1", by="coder")
    lander_pass()


def _halve(ready, fake, lander_pass):
    batch = queue().running()
    members = [queue().member(name, "B1") for name, _stage, _tip in batch.members]
    pass_obj(fake).halve(batch, members, {"rank": "none"}, [])
    lander_pass()


ENDS = {"left": (_leave, "a member left"), "paused": (_pause, batching.PAUSED_WHY),
        "below ended": (_below, "the batch below"), "halved": (_halve, batching.HALVED_WHY)}


@pytest.mark.parametrize("how", list(ENDS))
def test_each_way_a_batch_ends_ends_its_check_once_and_the_next_check_starts(
        repo, ready, fake, lander_pass, configure, how):
    end, why = ENDS[how]
    if how == "below ended":
        _lower, ending, _gate = stack_with_newer_check(ready, fake, lander_pass, configure)
    else:
        configure(LOCAL)
        fake.word = ci.PENDING
        local_gated(fake)
        ready()
        ready(OTHER, branch="other", file="other.txt", joins=how == "halved")
        lander_pass()
        if how != "halved":
            joining.join(OTHER, "B1", by="coder")
        ending = queue().running()
        if how != "halved":
            assert [name for name, _stage, _tip in ending.members] == [ROUND]
    handle = held().handle
    assert held().batch == ending.id

    end(ready, fake, lander_pass)

    assert handle.ended()
    assert queue().batch(ending.id).ended and why in queue().batch(ending.id).why
    (ended,) = runs_of(ending.id, batching.LOCAL_ENDED)
    assert ended["tag"] == handle.tag and ended["why"].startswith("its batch ended: ")
    assert why in ended["why"]
    assert batching.LOCAL not in kinds_of(ending.id)
    lander_pass()
    now = held()
    assert now is not None and now.batch != ending.id and not now.handle.ended()
    assert runs_of(ending.id, batching.LOCAL_ENDED) == [ended]


# -- giving way ------------------------------------------------------------------------------

def _to_local(repo, ready, fake, lander_pass, configure, begun):
    """An older batch whose first start failed starts its check: the newer one's, which
    started meanwhile, gives way."""
    configure(LOCAL_STACK)
    fake.word = ci.PENDING
    refused = {f"{repo.rev('main')[:12]}-1"}
    fail_starts(fake, refused)
    ready()
    lander_pass()
    gate = local_gated(fake)
    fake.local_begun = begun
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    lower, upper = queue().running_batches()
    assert held().batch == upper.id
    assert batching.LOCAL_STARTED not in kinds_of(lower.id)
    refused.clear()
    fake.local_begun = False
    return lower, upper, gate, "local check", lambda: lander_pass()


def _to_base(repo, ready, fake, lander_pass, configure, begun):
    """An older batch red on its check twice starts its check at its base."""
    configure(LOCAL_STACK)
    main_head = repo.rev("main")
    fake.word = ci.GREEN
    gate = local_gated(fake)
    ready()
    lander_pass()
    lower = queue().running()
    fake.local_codes[str(lower.candidate)] = fake.local_codes[main_head] = 1
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    lower, upper = queue().running_batches()
    fake.words[str(upper.candidate)] = ci.PENDING
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass()
    assert fake.started[-1].wait(fake.GATE_S)
    gate.clear()
    fake.local_begun = begun
    lander_pass()
    assert held().batch == upper.id
    assert [one["exit_code"] for one in runs_of(lower.id, batching.LOCAL)] == [1, 1]
    fake.local_begun = False
    return lower, upper, gate, "local check", lambda: lander_pass()


def _to_carry(repo, ready, fake, lander_pass, configure, begun):
    """An older batch green on CI is carried onto a target moved by hand."""
    fake.local_begun = begun
    lower, upper, gate = stack_with_newer_check(ready, fake, lander_pass, configure)
    fake.local_begun = False
    repo.commit("hand.txt", "a hand commit on main")
    fake.words[str(lower.candidate)] = ci.GREEN
    return lower, upper, gate, "carry's check", lambda: lander_pass()


def _to_retest(repo, ready, fake, lander_pass, configure, begun):
    """An older batch red on CI twice runs its focused retest."""
    configure_retest(configure, repo, LOCAL_RETEST)
    fake.full_word = ci.ABSENT
    install_retest(fake, [{IN_SCOPED["test"]: "failed"}, {IN_SCOPED["test"]: "passed"}])
    fake.local_begun = begun
    lower, upper, gate = stack_with_newer_check(ready, fake, lander_pass, configure,
                                                setting=None)
    fake.local_begun = False
    fake.words[str(lower.candidate)] = ci.RED
    fake.failed = [IN_SCOPED]
    lander_pass(0.0)
    assert fake.reruns == [(("101",), True)]
    return lower, upper, gate, "retest", lambda: lander_pass(batching.ABSENT_S)


TO = {"local check": _to_local, "check at the base": _to_base, "carry": _to_carry,
      "retest": _to_retest}


@pytest.mark.parametrize("begun", [False, True], ids=["waiting", "begun"])
@pytest.mark.parametrize("to", list(TO))
def test_a_newer_check_gives_way_to_an_older_batchs_run_once(
        repo, ready, fake, lander_pass, configure, to, begun):
    lower, upper, gate, what, step = TO[to](repo, ready, fake, lander_pass, configure,
                                            begun)
    newer = held()
    assert newer.batch == upper.id and not newer.handle.ended()

    step()

    assert newer.handle.ended()
    (ended,) = runs_of(upper.id, batching.LOCAL_ENDED)
    assert (ended["tag"], ended["why"]) == (
        newer.handle.tag, f"it made way for batch {lower.id}'s {what}")
    assert "left" not in ended
    assert batching.LOCAL not in kinds_of(upper.id)
    assert newer.handle.tag not in batching._IN_LINE
    assert batching.owes_local(queue().batch(upper.id), has_local=True)
    if to == "carry":
        assert any(one.get("kind") == batching.CARRY_CHECK
                   for one in queue().batch(lower.id).runs)
    elif to == "retest":
        assert batching.RETEST in kinds_of(lower.id)
    else:
        assert held().batch == lower.id

    fake.local_codes[str(upper.candidate)] = 1
    fake.words[str(upper.candidate)] = ci.PENDING
    gate.set()
    for now in range(8):
        for one in fake.started:
            assert one.wait(fake.GATE_S)
        lander_pass(batching.ABSENT_S + now)
    assert [one["exit_code"] for one in runs_of(upper.id, batching.LOCAL)] == [1, 1]
    assert runs_of(upper.id, batching.LOCAL_ENDED) == [ended]


def test_a_newer_batchs_retest_and_check_wait_beside_an_older_check_and_end_nothing(
        repo, ready, fake, lander_pass, configure):
    main_head = configure_retest(configure, repo, LOCAL_RETEST)
    fake.full_word = ci.ABSENT
    calls = install_retest(fake, [{IN_SCOPED["test"]: "failed"}])
    refused: set[str] = set()
    fail_starts(fake, refused)
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word, fake.failed = ci.RED, [{"job": "linux", "test": None}]
    lander_pass(0.0)
    lander_pass(0.0)
    refused.add(f"{main_head[:12]}-2")
    lander_pass(batching.ABSENT_S)
    fake.word = ci.PENDING
    first, second = queue().running_batches()
    assert (first.role, second.role, first.id) == (batching.HALF, batching.HALF,
                                                   f"{main_head[:12]}-2")
    lander_pass(batching.ABSENT_S)
    assert [one["exit_code"] for one in runs_of(second.id, batching.LOCAL)] == [0]
    refused.clear()
    local_gated(fake)
    fake.words[str(second.candidate)], fake.failed = ci.RED, [IN_SCOPED]
    lander_pass(batching.ABSENT_S)
    older = held()
    assert older.batch == first.id and not older.handle.ended()
    assert batching.RERUN in kinds_of(second.id)
    waits = len([one for one in queue().events if one.get("event") == queue_file.WAITING])
    started = len(fake.started)

    lander_pass(2 * batching.ABSENT_S)

    assert held() is older and not older.handle.ended()
    assert batching.LOCAL_ENDED not in kinds_of(first.id)
    assert calls == [] and batching.RETEST not in kinds_of(second.id)
    assert batching.FAILURES in kinds_of(second.id)
    assert len([one for one in queue().events
                if one.get("event") == queue_file.WAITING]) == waits
    assert len(fake.started) == started


def test_a_check_that_ended_just_before_it_is_told_counts(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    lower, upper, _gate, _what, _step = _to_local(repo, ready, fake, lander_pass,
                                                  configure, begun=False)
    newer = held()
    real = batching._Pass.clear_line

    def clear_line(self, batch, what):
        if batch.id == lower.id and not newer.handle.ended():
            fake.local_gate.set()
            assert newer.handle.wait(fake.GATE_S)
        return real(self, batch, what)

    monkeypatch.setattr(batching._Pass, "clear_line", clear_line)

    lander_pass()

    assert [one["exit_code"] for one in runs_of(upper.id, batching.LOCAL)] == [0]
    assert batching.LOCAL_ENDED not in kinds_of(upper.id)
    assert held().batch == lower.id
    assert not batching.owes_local(queue().batch(upper.id), has_local=True)


def test_a_check_told_to_end_that_gives_exit_0_counts_nothing(
        repo, ready, fake, lander_pass, configure):
    fake.local_stopped_code = 0
    lower, upper, _gate, _what, step = _to_local(repo, ready, fake, lander_pass,
                                                 configure, begun=True)
    newer = held()

    step()

    assert newer.handle.ended() and newer.handle.result().exit_code == 0
    assert batching.LOCAL not in kinds_of(upper.id)
    assert len(runs_of(upper.id, batching.LOCAL_ENDED)) == 1
    lander_pass()
    assert batching.LOCAL not in kinds_of(upper.id)
    assert batching.owes_local(queue().batch(upper.id), has_local=True)


@pytest.mark.parametrize("before", ["the next batch's start", "its own batch's step"])
def test_a_check_that_ends_inside_a_pass_starts_nothing_and_is_read_at_the_next(
        repo, ready, fake, lander_pass, configure, monkeypatch, before):
    configure(LOCAL_STACK)
    fake.word = ci.PENDING
    gate = local_gated(fake)
    ready()
    lander_pass()
    lower = queue().running()
    ready(OTHER, branch="other", file="other.txt")
    first = held()
    if before == "the next batch's start":
        real = batching._Pass.clear_line

        def clear_line(self, batch, what):
            if batch.id != lower.id and not gate.is_set():
                gate.set()
                assert first.handle.wait(fake.GATE_S)
            return real(self, batch, what)

        monkeypatch.setattr(batching._Pass, "clear_line", clear_line)
    else:
        real = batching._Pass.resolve_carry

        def resolve_carry(self, **more):
            if not gate.is_set():
                gate.set()
                assert first.handle.wait(fake.GATE_S)
            return real(self, **more)

        monkeypatch.setattr(batching._Pass, "resolve_carry", resolve_carry)

    lander_pass()

    assert first.handle.ended() and held() is first
    assert fake.local_starts == [lower.candidate]
    assert batching.LOCAL not in kinds_of(lower.id)
    monkeypatch.undo()
    lander_pass()
    assert [one["exit_code"] for one in runs_of(lower.id, batching.LOCAL)] == [0]
    assert fake.local_starts.count(lower.candidate) == 1


def test_a_check_that_cant_be_ended_holds_the_line_and_an_older_batch_still_lands(
        repo, ready, fake, lander_pass, configure):
    configure(f"batches_at_once = 3\n{LOCAL}")
    fake.word = ci.PENDING
    refused: set[str] = set()
    fail_starts(fake, refused)
    ready()
    lander_pass()
    lander_pass()
    oldest = queue().running()
    gate = local_gated(fake)
    ready(OTHER, branch="other", file="other.txt")
    refused.add(f"{str(oldest.candidate)[:12]}-2")
    lander_pass()
    middle = queue().running_batches()[-1]
    assert batching.LOCAL_STARTED not in kinds_of(middle.id)
    fake.local_begun = True
    ready(THIRD, branch="third", file="third.txt")
    lander_pass()
    newest = queue().running_batches()[-1]
    stuck = held()
    assert stuck.batch == newest.id
    ended: list[float] = []

    def cant_end(*, timeout_s=queue_ci.END_S):
        ended.append(timeout_s)
        return [4321]

    stuck.handle.end = cant_end
    refused.clear()

    said = lander_pass() + lander_pass()

    assert ended == [queue_ci.END_S]
    assert sum("4321 could not be ended" in line for line in said) == 1
    (recorded,) = runs_of(newest.id, batching.LOCAL_ENDED)
    assert recorded["left"] == [4321]
    assert fake.local_starts.count(str(middle.candidate)) == 0
    assert batching.LOCAL_STARTED not in kinds_of(middle.id)
    fake.words[str(oldest.candidate)] = ci.GREEN
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert ended == [queue_ci.END_S] and held() is stuck
    assert batching.LOCAL_STARTED not in kinds_of(middle.id)
    gate.set()
    assert stuck.handle.wait(fake.GATE_S)
    said = lander_pass()
    assert sum("told to end has ended" in line for line in said) == 1
    assert stuck.handle.tag not in batching._IN_LINE
    assert held().batch == middle.id and batching.LOCAL_STARTED in kinds_of(middle.id)
    assert runs_of(newest.id, batching.LOCAL_ENDED) == [recorded]
    assert batching.LOCAL not in kinds_of(newest.id)


@pytest.mark.parametrize("stops", [True, False], ids=["gone", "still stops"])
def test_a_carrys_check_whose_end_could_not_be_written_keeps_the_line_until_it_is(
        repo, ready, fake, lander_pass, configure, monkeypatch, stops):
    configure(LOCAL)
    fake.word = ci.PENDING
    ready()
    lander_pass()
    lander_pass()
    batch = queue().running()
    fake.word = ci.GREEN
    repo.commit("hand.txt", "a hand commit on main")
    gate = fake.check_gate = threading.Event()
    lander_pass()
    (started,) = runs_of(batch.id, batching.CARRY_CHECK)
    first = fake.started[-1]
    if not stops:
        first.end = lambda **_more: [4321]
    repo.commit("again.txt", "main moved again")
    real = batching._Pass.run_event

    def run_event(self, batch, kind, **fields):
        if kind == batching.CARRY_CHECK_ENDED:
            raise OSError("no room for the event")
        real(self, batch, kind, **fields)

    with monkeypatch.context() as patch:
        patch.setattr(batching._Pass, "run_event", run_event)
        with pytest.raises(OSError, match="no room for the event"):
            lander_pass()
    assert first.ended() is stops and started["tag"] in batching._IN_LINE
    assert batching.CARRY_CHECK_ENDED not in kinds_of(batch.id)

    lander_pass()

    if not stops:
        lander_pass()
        assert runs_of(batch.id, batching.CARRY_CHECK) == [started]
        gate.set()
        assert first.wait(fake.GATE_S)
        fake.check_gate = threading.Event()
        lander_pass()
    (ended,) = runs_of(batch.id, batching.CARRY_CHECK_ENDED)
    assert {key: ended[key] for key in ("onto", "commit", "tag")} == {
        key: started[key] for key in ("onto", "commit", "tag")}
    assert "the target moved off" in ended["why"]
    assert started["tag"] not in batching._IN_LINE
    kinds = [one for one in kinds_of(batch.id)
             if one in (batching.CARRY_CHECK, batching.CARRY_CHECK_ENDED)]
    assert kinds == [batching.CARRY_CHECK, batching.CARRY_CHECK_ENDED, batching.CARRY_CHECK]


# -- on the real check line ------------------------------------------------------------------

#: `ci.local` for the real line: it notes its start (`starts`: tip and pid), and while
#: `hold` is there it waits until `go-<tip>` is; then it exits 0.
REAL_LOCAL = """\
import os, pathlib, sys, time
control, tip = pathlib.Path(sys.argv[1]), sys.argv[2]
with (control / "starts").open("a", encoding="utf-8") as starts:
    starts.write(f"{tip} {os.getpid()}\\n")
if (control / "hold").exists():
    deadline = time.monotonic() + 120
    while not (control / f"go-{tip}").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
"""

#: A focused retest for the real line: it writes a JUnit report giving each test the
#: outcome `outcomes` holds for its call, the first call first.
REAL_RETEST = """\
import json, pathlib, sys
from xml.etree import ElementTree as ET
control, report, tests = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
calls = control / "retest-calls"
n = int(calls.read_text()) if calls.exists() else 0
calls.write_text(str(n + 1))
outcome = json.loads((control / "outcomes").read_text())[n]
root = ET.Element("testsuite")
for test in tests:
    address = test.split("::")
    case = ET.SubElement(root, "testcase", classname=address[0][:-3].replace("/", "."),
                         name=address[-1])
    if outcome == "failed":
        ET.SubElement(case, "failure", message="failed")
pathlib.Path(report).parent.mkdir(parents=True, exist_ok=True)
ET.ElementTree(root).write(report)
"""


def real_line(fake, tmp_path: Path) -> tuple[Path, list, list[bool]]:
    """Hand `fake`'s `start_local`, `start_check` and `retest` to a real `QueueCi` with
    one place in the machine's check line: `ci.local` is `REAL_LOCAL`, the retest
    `REAL_RETEST`. Its control folder, each background handle it started, and whether
    a local check's process still ran as each carry's check started."""
    control = tmp_path / "control"
    control.mkdir()
    local = tmp_path / "real_local.py"
    local.write_text(REAL_LOCAL, encoding="utf-8")
    retest = tmp_path / "real_retest.py"
    retest.write_text(REAL_RETEST, encoding="utf-8")
    found = ci.Declared(
        workflows=(), local=(sys.executable, str(local), str(control), "{tip}"),
        local_timeout_s=60, remote=None, status=(), ids=(), status_timeout_s=1,
        retest=ci.Retest(command=(sys.executable, str(retest), str(control), "{report}",
                                  "{tests}"), timeout_s=60, jobs=("scoped",)))
    real = queue_ci.QueueCi(found, local_log=tmp_path / "real" / "local.log", at_once=1)
    handles: list = []
    alive: list[bool] = []

    def start_local(place, values, **more):
        handles.append(real.start_local(place, values, **more))
        return handles[-1]

    def start_check(place, argv, values, **more):
        alive.append(any(one is not None and proc.alive(one)
                         for one in began(control).values()))
        handles.append(real.start_check(place, argv, values, **more))
        return handles[-1]

    fake.start_local, fake.start_check, fake.retest = start_local, start_check, real.retest
    return control, handles, alive


def began(control: Path) -> dict[int, object]:
    """Each local check `REAL_LOCAL` started, by pid: its process's identity, or None
    once it is gone."""
    try:
        lines = (control / "starts").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    return {int(pid): proc.identity(int(pid)) for _tip, pid in
            (line.split() for line in lines)}


def starts_at(control: Path, tip: str) -> int:
    try:
        lines = (control / "starts").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return 0
    return sum(line.split()[0] == tip for line in lines)


def settle(handles) -> None:
    for one in handles:
        assert one.wait(60)


def newer_check_begun(ready, fake, step, control, handles, **other):
    """A batch built on a running one, whose real local check has begun (it noted its
    start) and holds its place; the two batches and the newer check's pid."""
    (control / "hold").unlink(missing_ok=True)
    fake.word = ci.PENDING
    ready(**other.pop("lower", {}))
    step()
    settle(handles)
    step()
    (control / "hold").write_text("", encoding="utf-8")
    ready(**other)
    step()
    lower, upper = queue().running_batches()[-2:]
    assert upper.on == lower.id
    assert [one["exit_code"] for one in runs_of(lower.id, batching.LOCAL)] == [0]
    wait_for(lambda: starts_at(control, str(upper.candidate)) == 1, PROC_WAIT_S,
             what="the newer batch's local check to begin")
    (pid,) = [pid for pid, me in began(control).items()
              if me is not None and proc.alive(me)]
    return lower, upper, pid


def lands_after_its_new_start(fake, step, control, handles, upper, name) -> None:
    """The newer batch's check starts again from the beginning; let go, its green lands
    the batch."""
    for _ in range(3):
        if held() is not None:
            break
        settle(handles)
        step(batching.ABSENT_S)
    assert held().batch == upper.id
    wait_for(lambda: starts_at(control, str(upper.candidate)) == 2, PROC_WAIT_S,
             what="the newer batch's local check to begin again")
    (control / "hold").unlink()
    (control / f"go-{upper.candidate}").write_text("", encoding="utf-8")
    fake.words[str(upper.candidate)] = ci.GREEN
    for _ in range(8):
        if queue().member(name, "B1").state == queue_file.LANDED:
            break
        settle(handles)
        step(batching.ABSENT_S)
    assert queue().member(name, "B1").state == queue_file.LANDED
    assert [one["exit_code"] for one in runs_of(upper.id, batching.LOCAL)] == [0]


def test_on_the_real_line_a_newer_check_is_gone_before_a_carry_or_retest_runs(
        repo, ready, fake, lander_pass, configure, tmp_path):
    configure_retest(configure, repo, LOCAL_RETEST)
    fake.full_word = ci.ABSENT
    control, handles, alive = real_line(fake, tmp_path)
    clock = [0.0]

    def step(after_s: float = 1.0) -> list[str]:
        clock[0] += after_s
        return lander_pass(clock[0])

    lower, upper, pid = newer_check_begun(ready, fake, step, control, handles,
                                          name=OTHER, branch="other", file="other.txt")
    me = proc.identity(pid)
    repo.commit("hand.txt", "a hand commit on main")
    fake.words[str(lower.candidate)] = ci.GREEN

    step()

    wait_for(lambda: not proc.alive(me), PROC_WAIT_S, what="the newer check's process")
    assert alive == [False]
    (ended,) = runs_of(upper.id, batching.LOCAL_ENDED)
    assert ended["why"] == f"it made way for batch {lower.id}'s carry's check"
    settle(handles)
    step()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    lands_after_its_new_start(fake, step, control, handles, upper, OTHER)

    (control / "outcomes").write_text('["failed", "passed"]', encoding="utf-8")
    fourth = "proj-a/d-round"
    third, newest, pid = newer_check_begun(
        ready, fake, step, control, handles, name=fourth, branch="fourth",
        file="fourth.txt", lower={"name": THIRD, "branch": "third", "file": "third.txt"})
    me = proc.identity(pid)
    fake.words[str(third.candidate)] = ci.RED
    fake.failed = [IN_SCOPED]
    step()
    assert proc.alive(me)

    step(batching.ABSENT_S)

    assert not proc.alive(me)
    assert batching.RETEST in kinds_of(third.id)
    assert (control / "retest-calls").read_text(encoding="utf-8") != "0"
    (ended,) = runs_of(newest.id, batching.LOCAL_ENDED)
    assert ended["why"] == f"it made way for batch {third.id}'s retest"
    fake.failed = []
    lands_after_its_new_start(fake, step, control, handles, newest, fourth)
    settle(handles)
    assert check_line.tickets(checking.lock_file()) == []


# -- a lander that ended ----------------------------------------------------------------------

def forget() -> None:
    """What a new lander process starts with: no check, no run in the line, no tag."""
    batching._CARRYING.clear()
    batching._KNOWN_TAGS.clear()
    batching._LOCAL_CHECKS.clear()
    batching._IN_LINE.clear()


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows ends a run's processes with its job, not by its tag")
@pytest.mark.parametrize("recorded", [True, False], ids=["start recorded", "no record"])
def test_a_check_a_killed_lander_left_is_ended_and_started_anew(
        repo, ready, fake, lander_pass, configure, monkeypatch, recorded):
    configure(LOCAL)
    gate = local_gated(fake)
    ready()
    if not recorded:
        real = batching._Pass.run_event

        def run_event(self, batch, kind, **fields):
            if kind == batching.LOCAL_STARTED:
                raise Killed
            return real(self, batch, kind, **fields)

        monkeypatch.setattr(batching._Pass, "run_event", run_event)
        with pytest.raises(Killed):
            lander_pass()
        monkeypatch.undo()
    else:
        lander_pass()
    batch = queue().running()
    (first,) = fake.started
    gate.set()
    assert first.wait(fake.GATE_S)
    gate.clear()
    forget()
    tag = first.tag
    tag_file = rebuilding.git_dir(local_place()) / rebuilding.TAG_FILE
    tag_file.write_text(tag + "\n", encoding="utf-8")
    left = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                            env={**os.environ, proc.RUN_TAG_ENV: tag})
    try:
        wait_for(lambda: (proc.process_env(left.pid) or {}).get(proc.RUN_TAG_ENV) == tag,
                 PROC_WAIT_S, what="the left check's environment")

        said = lander_pass()

        assert left.wait(timeout=PROC_WAIT_S) is not None
    finally:
        if left.poll() is None:
            left.kill()
            left.wait()
    assert not tag_file.exists() or tag_file.read_text(encoding="utf-8").strip() != tag
    starts = runs_of(batch.id, batching.LOCAL_STARTED)
    assert starts[-1]["tag"] == fake.started[-1].tag != tag
    if recorded:
        (swept,) = runs_of(batch.id, batching.LOCAL_ENDED)
        assert (swept["tag"], swept["why"]) == (tag, batching.LANDER_ENDED_WHY)
        assert sum("has no end recorded" in line for line in said) == 1
        assert len(starts) == 2
    else:
        assert len(starts) == 1
    assert batching.LOCAL not in kinds_of(batch.id)
    (line,) = [one for one in queue_view.lines(queue(), lander_runs=True)
               if one.startswith(f"batch {batch.id} ")]
    assert line.count("local check") == 1 and "waiting or running for" in line
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_check_a_killed_lander_left_that_cant_be_ended_starts_none_and_others_land(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    lower, upper, gate = stack_with_newer_check(ready, fake, lander_pass, configure)
    (_first, second) = fake.started
    tag = second.tag
    gate.set()
    assert second.wait(fake.GATE_S)
    gate.clear()
    forget()
    left = [4321]
    monkeypatch.setattr(rebuilding, "end_tagged",
                        lambda one: list(left) if one == tag else [])
    fake.words[str(lower.candidate)] = ci.GREEN

    said = lander_pass() + lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert sum("could not be ended (pid 4321)" in line for line in said) == 1
    assert [one.get("left") for one in runs_of(upper.id, batching.LOCAL_ENDED)] == [[4321]]
    assert len(fake.started) == 2 and held() is None
    left.clear()
    said = lander_pass()
    assert sum("has ended" in line for line in said) == 1
    assert [one.get("left") for one in runs_of(upper.id, batching.LOCAL_ENDED)] == [
        [4321], None]
    assert held().batch == upper.id and len(fake.started) == 3


# -- failed reads ------------------------------------------------------------------------------

def test_a_check_that_ends_between_failed_reads_leaves_their_count_as_it_was(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    configure(LOCAL)
    local_gated(fake)
    ready()

    def read(place, commit):
        raise ci.ReadFailed(["gh", "run", "list"], "exited 1: no network")

    monkeypatch.setattr(fake, "read", read)
    for now in range(3):
        lander_pass(float(now))
    batch = queue().running()
    assert len(runs_of(batch.id, batching.READ_FAILED)) == 2
    let_go(fake)
    for now in range(3, batching.READ_FAILS_MAX):
        lander_pass(float(now))
    assert len(runs_of(batch.id, batching.READ_FAILED)) == batching.READ_FAILS_MAX - 1
    assert batching.LOCAL in kinds_of(batch.id)
    assert batching._failed_reads(queue().batch(batch.id).runs) == runs_of(
        batch.id, batching.READ_FAILED)
    assert queue().paused is None

    lander_pass(float(batching.READ_FAILS_MAX))

    assert queue().paused is not None and "could not be read" in queue().paused


# -- a run rerun by hand -------------------------------------------------------------------------

def test_a_run_rerun_by_hand_while_the_check_waits_is_read_as_itself_and_lands_after_it(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    configure(LOCAL)
    local_gated(fake)
    ready()
    lander_pass(0.0)
    batch = queue().running()
    now_read = {"word": ci.RED, "going": ("101",), "attempt": 1}
    monkeypatch.setattr(fake, "read", lambda _place, _commit: queue_ci.Read(
        now_read["word"], ("101",), going=now_read["going"],
        attempts=(("101", now_read["attempt"]),)))
    lander_pass(1.0)
    assert fake.cancels == [("101",)] and fake.reruns == []

    now_read.update(word=ci.PENDING, attempt=2)
    asked = [one for one in queue().events if one.get("event") == queue_file.CANCEL][-1]
    past = float(asked["asked_s"]) + float(asked["bound_s"]) + 1.0
    lander_pass(past)
    assert fake.cancels == [("101",)] and not held().handle.ended()
    read = runs_of(batch.id, batching.READ)[-1]
    assert (read["reading"], read.get("cancelling")) == (ci.PENDING, None)
    now_read.update(word=ci.GREEN, going=())
    lander_pass(past + 1.0)
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH

    let_go(fake)
    lander_pass(past + 2.0)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert fake.cancels == [("101",)] and fake.reruns == []


# -- a job cancelled before its try ----------------------------------------------------------------

IN_MACOS = {"job": "macos", "test": "tests/test_a.py::test_one"}


def red_after_a_cancel(fake, lander_pass, at_s: float, commit: str | None = None) -> None:
    """The candidate's CI (`commit`'s alone, when given) reads red with `macos` cancelled
    before it ran, its one rerun is asked at `at_s` and read going a second later, and
    then it reads red again, `linux` green and `macos` failed: `macos` is owed its try.
    The next pass reads that."""
    def reads(word: str) -> None:
        if commit is None:
            fake.word = word
        else:
            fake.words[commit] = word

    asked = len(fake.reruns)
    fake.failed = [IN_MACOS]
    fake.jobs = [attempt("linux", "failure", 1), attempt("macos", "cancelled", 2)]
    reads(ci.RED)
    lander_pass(at_s)
    assert fake.reruns[asked:] == [(("101",), True)]
    fake.jobs = [attempt("linux", "", 3), attempt("macos", "", 4)]
    reads(ci.PENDING)
    lander_pass(at_s + 1.0)
    fake.jobs = [attempt("linux", "success", 3), attempt("macos", "failure", 4)]
    reads(ci.RED)


@pytest.mark.parametrize("codes", [[0], [1, 0], [1, 1]],
                         ids=["green", "red then green", "red twice"])
def test_a_cancelled_jobs_try_is_asked_once_the_check_is_known_and_only_when_it_passed(
        repo, ready, fake, lander_pass, configure, codes):
    configure(LOCAL)
    local_gated(fake)
    ready()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass(0.0)
    batch = queue().running()
    red_after_a_cancel(fake, lander_pass, 1.0)
    now = batching.ABSENT_S + 3.0
    for code in codes:
        lander_pass(now)
        lander_pass(now + 1.0)
        assert fake.job_reruns == [] and batching.FAILURES not in kinds_of(batch.id)
        assert not queue().batch(batch.id).ended and not held().handle.ended()
        fake.local_code = code
        let_go(fake)
        local_gated(fake)
        now += 2.0

    lander_pass(now)

    assert [one["exit_code"] for one in runs_of(batch.id, batching.LOCAL)] == codes
    if codes[-1] != 0:
        assert fake.job_reruns == [] and untried_reruns(batch.id) == []
        assert [one["failures"] for one in runs_of(batch.id, batching.FAILURES)] == [
            [IN_MACOS, LOCAL_FAILED]]
        assert (held().batch, held().head) == (batch.id, True)
        return
    assert fake.job_reruns == [("101", "4")]
    assert batching.FAILURES not in kinds_of(batch.id)
    fake.word = ci.GREEN
    fake.jobs[1] = attempt("macos", "success", 5)
    lander_pass(now + 1.0)
    assert queue().batch(batch.id).why == batching.LANDED_WHY
    assert fake.local_starts == [batch.candidate] * len(codes)
    assert fake.reruns == [(("101",), True)] and fake.job_reruns == [("101", "4")]


def test_a_cancelled_jobs_try_and_a_newer_batchs_check_go_on_beside_each_other(
        repo, ready, fake, lander_pass, configure):
    lower, upper, _gate = stack_with_newer_check(ready, fake, lander_pass, configure)
    waiting = held()
    red_after_a_cancel(fake, lander_pass, 1.0, str(lower.candidate))
    lander_pass(3.0)
    lander_pass(4.0)
    assert fake.job_reruns == [("101", "4")] and len(untried_reruns(lower.id)) == 1
    assert held() is waiting and not waiting.handle.ended()

    fake.words[str(lower.candidate)] = ci.GREEN
    lander_pass(5.0)

    assert queue().batch(lower.id).why == batching.LANDED_WHY
    assert held() is waiting and not waiting.handle.ended()
    assert batching.LOCAL_ENDED not in kinds_of(upper.id)


def test_a_short_pass_asks_a_cancelled_jobs_try_within_the_short_bound(
        repo, ready, fake, lander_pass, configure):
    configure(LOCAL_STACK)
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    ready(OTHER, branch="other", file="other.txt")
    lander_pass(0.0)
    lander_pass(0.0)
    lower, upper = queue().running_batches()
    assert [one["exit_code"] for one in runs_of(upper.id, batching.LOCAL)] == [0]
    red_after_a_cancel(fake, lander_pass, 1.0, str(upper.candidate))
    repo.commit("hand.txt", "a hand commit on main")
    fake.check_gate = threading.Event()
    fake.words[str(lower.candidate)] = ci.GREEN

    lander_pass(3.0)

    assert batching.CARRY_CHECK in kinds_of(lower.id) and not fake.started[-1].ended()
    assert fake.job_reruns == [("101", "4")] and len(untried_reruns(upper.id)) == 1
    bound = ci.declared(settings.load(), "proj-a").status_timeout_s
    assert [at for kind, at in fake.bounds if kind == "rerun job"] == [bound]


def test_the_base_runs_cancelled_job_has_its_try_before_the_check_at_the_base_starts(
        repo, ready, fake, lander_pass, configure):
    configure(LOCAL)
    main_head = repo.rev("main")
    fake.local_code = 1
    fake.full_word = ci.PENDING
    ready()
    for now in range(4):
        lander_pass(float(now))
    batch = queue().running()
    assert [one["exit_code"] for one in runs_of(batch.id, batching.LOCAL)] == [1, 1]
    fake.full_word = ci.RED
    fake.jobs = [attempt("linux", "failure", 1, run="303"),
                 attempt("macos", "cancelled", 2, run="303")]
    lander_pass(4.0)
    assert fake.reruns == [(("303",), True)]
    fake.full_word = ci.PENDING
    fake.jobs = [attempt("linux", "", 3, run="303"), attempt("macos", "", 4, run="303")]
    lander_pass(5.0)
    fake.full_word = ci.RED
    fake.jobs = [attempt("linux", "success", 3, run="303"),
                 attempt("macos", "failure", 4, run="303")]
    lander_pass(6.0)
    lander_pass(7.0)
    assert fake.job_reruns == [("303", "4")] and main_head not in fake.local_starts

    fake.full_word = ci.GREEN
    fake.jobs[1] = attempt("macos", "success", 5, run="303")
    for now in range(8, 11):
        lander_pass(float(now))

    assert fake.local_starts.count(main_head) == 1
    assert queue().main_at(main_head)["event"] == queue_file.GREEN
    assert queue().batch(batch.id).why == batching.LANDED_WHY
    assert fake.job_reruns == [("303", "4")] and untried_reruns(batch.id) == []


# -- the critical hold ---------------------------------------------------------------------------

def alone_joins(ready, name: str = OTHER) -> None:
    """A build at the level that runs alone joins the queue."""
    ready(name, branch="alone", file="alone.txt")
    raise_alone(name)


def check_running(ready, fake, lander_pass, configure, *, begun: bool = False,
                  setting: str = LOCAL) -> queue_file.Batch:
    """ROUND's batch, pushed at 0 with CI pending, its local check waiting for its place
    or, with `begun`, running; the repo's batches take five minutes of CI, so a batch
    with a passed check would be let finish."""
    configure(setting)
    history(300, 300, 300, 300, 300)
    fake.word = ci.PENDING
    local_gated(fake)
    fake.local_begun = begun
    ready()
    lander_pass(0.0)
    assert held().batch == queue().running().id
    return queue().running()


@pytest.mark.parametrize("reading", [ci.PENDING, ci.GREEN])
@pytest.mark.parametrize("begun", [False, True], ids=["waiting", "begun"])
def test_the_hold_ends_a_batch_whose_check_is_in_the_line_and_the_alone_batchs_starts(
        repo, ready, fake, lander_pass, configure, tmp_path, begun, reading):
    batch = check_running(ready, fake, lander_pass, configure, begun=begun)
    check = held().handle
    fake.word = reading
    alone_joins(ready)

    lander_pass(60.0)

    assert decisions(batch.id)[0]["decision"] == critical_hold.END
    kept_places(tmp_path, batch.id, [ROUND])
    assert check.ended() and held() is None and batching._IN_LINE == {}
    assert quiet.live_tickets() == []
    (ended,) = runs_of(batch.id, batching.LOCAL_ENDED)
    assert (ended["tag"], ended["why"]) == (
        check.tag, f"its batch ended: {batching.CRITICAL_WHY}")
    assert batching.LOCAL not in kinds_of(batch.id)

    lander_pass(120.0)
    (alone,) = alone_batches()
    assert held().batch == alone.id and fake.local_starts[-1] == alone.candidate
    fake.word = ci.GREEN
    let_go(fake)
    lander_pass(180.0)
    assert queue().batch(alone.id).why == batching.LANDED_WHY


def test_the_hold_ends_a_batchs_check_at_its_base(
        repo, ready, fake, lander_pass, configure, tmp_path):
    configure(LOCAL)
    history(300, 300, 300, 300, 300)
    fake.local_code = 1
    ready()
    for now in range(4):
        lander_pass(float(now))
        if len(fake.local_starts) == 2:
            local_gated(fake)
            break
    batch = queue().running()
    for now in range(4, 9):
        lander_pass(float(now))
    check = held()
    assert (check.batch, check.head) == (batch.id, True)
    alone_joins(ready)

    lander_pass(60.0)

    assert decisions(batch.id)[0]["decision"] == critical_hold.END
    kept_places(tmp_path, batch.id, [ROUND])
    (ended,) = runs_of(batch.id, batching.LOCAL_ENDED)
    assert ended["head"] == batch.main and check.handle.ended() and held() is None
    assert not any(one.get("kind") == batching.LOCAL for one in queue().head_runs)


@pytest.mark.parametrize("reading", [ci.PENDING, ci.GREEN])
def test_a_check_that_passes_in_the_pass_the_hold_starts_counts_in_its_decision(
        repo, ready, fake, lander_pass, configure, monkeypatch, reading):
    batch = check_running(ready, fake, lander_pass, configure)
    check = held().handle
    fake.word = reading
    alone_joins(ready)
    real = batching._Pass.mark_hold

    def mark_hold(self):
        let_go(fake)
        real(self)

    monkeypatch.setattr(batching._Pass, "mark_hold", mark_hold)

    lander_pass(60.0)

    assert [one["exit_code"] for one in runs_of(batch.id, batching.LOCAL)] == [0]
    assert batching.LOCAL_ENDED not in kinds_of(batch.id)
    assert held() is None and check.tag not in batching._IN_LINE
    (record,) = decisions(batch.id)
    assert fake.local_starts == [batch.candidate]
    assert len([one for one in runs_of(batch.id, batching.READ)
                if one["reading"] == reading]) == 1
    if reading == ci.PENDING:
        assert record["decision"] == critical_hold.FINISH
        fake.word = ci.GREEN
        lander_pass(120.0)
    else:
        assert record["decision"] == critical_hold.LAND
    assert queue().batch(batch.id).why == batching.LANDED_WHY


@pytest.mark.parametrize("state", ["check waits", "rerun runs", "try runs"])
def test_the_hold_ends_a_batch_with_a_job_owed_its_try_and_asks_nothing_more(
        repo, ready, fake, lander_pass, configure, tmp_path, state):
    batch = check_running(ready, fake, lander_pass, configure)
    if state != "check waits":
        let_go(fake)
    red_after_a_cancel(fake, lander_pass, 1.0)
    tries = []
    if state == "try runs":
        lander_pass(3.0)
        tries = [("101", "4")]
        fake.word = ci.PENDING
        fake.jobs[1] = attempt("macos", "", 5)
        lander_pass(4.0)
    elif state == "rerun runs":
        fake.word = ci.PENDING
    assert fake.job_reruns == tries
    alone_joins(ready)

    lander_pass(60.0)

    if state == "rerun runs":
        assert decisions(batch.id)[0]["decision"] == critical_hold.FINISH
        assert not queue().batch(batch.id).ended
        fake.word = ci.RED
        lander_pass(61.0)
    else:
        assert decisions(batch.id)[0]["decision"] == critical_hold.END
    kept_places(tmp_path, batch.id, [ROUND])
    assert len(runs_of(batch.id, batching.LOCAL_ENDED)) == (state == "check waits")
    assert batching._IN_LINE == {} or held().batch != batch.id
    assert fake.job_reruns == tries and fake.reruns == [(("101",), True)]
    assert batching.FAILURES not in kinds_of(batch.id)


def test_under_the_hold_the_alone_batchs_cancelled_job_has_its_try_once_its_check_passed(
        repo, ready, fake, lander_pass, configure):
    configure(LOCAL)
    fake.word = ci.PENDING
    local_gated(fake)
    alone_joins(ready)
    lander_pass(0.0)
    (alone,) = alone_batches()
    assert held().batch == alone.id
    red_after_a_cancel(fake, lander_pass, 1.0)
    lander_pass(3.0)
    assert fake.job_reruns == [] and not queue().batch(alone.id).ended

    let_go(fake)
    lander_pass(4.0)

    assert fake.job_reruns == [("101", "4")] and len(untried_reruns(alone.id)) == 1
    fake.word = ci.GREEN
    lander_pass(5.0)
    assert queue().batch(alone.id).why == batching.LANDED_WHY


def test_an_ended_batchs_check_that_still_stops_keeps_only_the_alone_batchs_check_waiting(
        repo, ready, fake, lander_pass, configure, tmp_path):
    batch = check_running(ready, fake, lander_pass, configure, begun=True)
    stuck = held()
    stuck.handle.end = lambda **_more: [4321]
    alone_joins(ready)
    lander_pass(60.0)
    kept_places(tmp_path, batch.id, [ROUND])
    (ended,) = runs_of(batch.id, batching.LOCAL_ENDED)
    assert ended["left"] == [4321] and held() is stuck

    lander_pass(120.0)
    lander_pass(180.0)

    (alone,) = alone_batches()
    assert batching.PUSHED in kinds_of(alone.id) and batching.READ in kinds_of(alone.id)
    assert batching.LOCAL_STARTED not in kinds_of(alone.id)
    fake.word = ci.GREEN
    let_go(fake)
    lander_pass(240.0)
    assert held() is None or held().batch == alone.id
    lander_pass(300.0)
    assert queue().batch(alone.id).why == batching.LANDED_WHY
    assert runs_of(batch.id, batching.LOCAL_ENDED) == [ended]
    assert batching.LOCAL not in kinds_of(batch.id)


def test_under_the_hold_a_short_pass_ends_the_batch_that_owes_its_check_and_starts_none(
        repo, ready, fake, lander_pass, configure, tmp_path):
    lower, upper, _gate = stack_with_newer_check(ready, fake, lander_pass, configure)
    repo.commit("hand.txt", "a hand commit on main")
    fake.check_gate = threading.Event()
    fake.words[str(lower.candidate)] = ci.GREEN
    lander_pass(1.0)
    carrying = fake.started[-1]
    assert batching.CARRY_CHECK in kinds_of(lower.id) and not carrying.ended()
    assert "made way" in runs_of(upper.id, batching.LOCAL_ENDED)[0]["why"]
    starts = list(fake.local_starts)
    alone_joins(ready, THIRD)

    lander_pass(2.0)

    assert decisions(lower.id)[0]["decision"] == critical_hold.LAND
    assert decisions(upper.id)[0]["decision"] == critical_hold.END
    kept_places(tmp_path, upper.id, [OTHER])
    assert len(runs_of(upper.id, batching.LOCAL_ENDED)) == 1
    assert fake.local_starts == starts and not queue().batch(lower.id).ended
    until = decisions(lower.id)[0]["until"]
    lander_pass(until)
    kept_places(tmp_path, lower.id, [ROUND])

    lander_pass(until + 1.0)

    assert carrying.ended()
    (alone,) = alone_batches()
    assert held().batch == alone.id and set(batching._IN_LINE) == {held().handle.tag}


@pytest.mark.parametrize("whose", ["the held batch's", "the alone batch's"])
def test_a_lander_killed_under_the_hold_leaves_no_check_and_the_next_goes_on(
        repo, ready, fake, lander_pass, configure, monkeypatch, tmp_path, whose):
    batch = check_running(ready, fake, lander_pass, configure)
    alone_joins(ready)
    if whose == "the held batch's":
        monkeypatch.setattr(batching._Pass, "end_for_hold", _killed)
        with pytest.raises(Killed):
            lander_pass(60.0)
        monkeypatch.undo()
    else:
        lander_pass(60.0)
        lander_pass(120.0)
        (batch,) = alone_batches()
    tag = held().handle.tag
    let_go(fake)
    forget()
    fake.local_gate.clear()

    lander_pass(180.0)

    (swept,) = runs_of(batch.id, batching.LOCAL_ENDED)
    assert (swept["tag"], swept["why"]) == (tag, batching.LANDER_ENDED_WHY)
    if whose == "the held batch's":
        assert len(decisions(batch.id)) == 1 and held() is None
        kept_places(tmp_path, batch.id, [ROUND])
        lander_pass(240.0)
        (batch,) = alone_batches()
    assert held().batch == batch.id
    fake.word = ci.GREEN
    let_go(fake)
    lander_pass(300.0)
    assert queue().batch(batch.id).why == batching.LANDED_WHY


def _killed(*_args, **_more):
    raise Killed


def test_an_update_under_the_hold_ends_the_alone_batchs_check_and_the_next_lander_starts_it(
        repo, ready, fake, lander_pass, configure):
    check_running(ready, fake, lander_pass, configure)
    alone_joins(ready)
    lander_pass(60.0)
    lander_pass(120.0)
    (alone,) = alone_batches()
    check = held().handle

    batching.release_local("proj-a", say=lambda _line: None)

    assert check.ended() and held() is None and quiet.live_tickets() == []
    (ended,) = runs_of(alone.id, batching.LOCAL_ENDED)
    assert ended["why"] == batching.UPDATE_WHY
    forget()
    fake.word = ci.GREEN
    lander_pass(180.0)
    assert held().batch == alone.id
    let_go(fake)
    lander_pass(240.0)
    assert queue().batch(alone.id).why == batching.LANDED_WHY
