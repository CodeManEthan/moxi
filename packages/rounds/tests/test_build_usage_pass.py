"""The one pass over the builds landed before it: each landed in the last 90 days closed
from the same sources with a result and no guess, the rest left alone, a build older
than the queue keeps its jobs saved incomplete, its mark ending it for good, and a pass
that failed part way taken up again without closing anything twice."""

from __future__ import annotations

import pytest
from test_build_usage_close import FakeLauncher, FakeUsage, calls, job

from moxi_rounds import build_usage, log, notice_timer, opening
from moxi_rounds import settings as own

DAY_S = 24 * 60 * 60
NOW = build_usage.epoch("2026-12-30T00:00:00Z")


def at(days_ago: float) -> str:
    return log.stamp(NOW - days_ago * DAY_S)


@pytest.fixture
def rounds(git_repo, tmp_path, capsys):
    """`rounds(name, *builds)`: open the round `name` of `proj-a` and write each build,
    `(stage, commissioned days ago, ended days ago or None, end type)`, with a claim
    by a queue run `run-<stage>` between. Returns the round's log."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0

    def make(name, *made):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix")
        path = log.round_log(tmp_path / "notes" / "rounds" / name.split("/")[1])
        for stage, began, ended, kind in made:
            log.append(path, "stage.declared", {"id": stage, "repo": "proj-a",
                                                "branch": stage.lower(), "after": []},
                       by="planner", at=at(began))
            log.append(path, "build.commissioned", {
                "stage": stage, "repo": "proj-a", "branch": stage.lower(),
                "base": "0" * 40, "target": "main", "builder": "coder"},
                by="planner", at=at(began))
            log.append(path, "build.claimed", {
                "stage": stage, "build": 1, "role": "builder", "act": "act-1",
                "launch": f"run-{stage}"}, by="coder", at=at(began))
            if ended is not None:
                log.append(path, kind, {"stage": stage, "by": "lead"}
                           if kind == "build.dropped" else {"stage": stage, "tip": "1" * 40},
                           by="planner", at=at(ended))
        capsys.readouterr()
        return path

    return make


def run(usage, launcher=None):
    return build_usage.first_pass(settings=own.load(), usage=usage,
                                  launcher=FakeLauncher() if launcher is None else launcher,
                                  now=NOW)


def test_the_pass_closes_each_build_landed_in_the_last_ninety_days_with_no_guess(rounds):
    rounds("proj-a/a-round", ("B1", 20, 10, "finish.done"), ("B2", 200, 100, "finish.done"),
           ("B3", 20, 10, "build.dropped"), ("B4", 5, None, None))
    rounds("proj-a/b-round", ("B1", 30, 2, "finish.done"))
    usage = FakeUsage(known={"run-B1"})

    done = run(usage)

    assert (done.ran, done.closed, done.failed, done.marked) == (True, 2, 0, True)
    assert sorted(one[0] for one in calls(usage, "save_result")) == [
        "proj-a/a-round:B1", "proj-a/b-round:B1"]
    assert [one[0] for one in usage.calls].count("guess_group") == 0
    assert build_usage.pass_mark().exists()


def test_once_its_mark_is_written_the_pass_reads_nothing(rounds):
    rounds("proj-a/a-round", ("B1", 20, 10, "finish.done"))
    run(FakeUsage(known={"run-B1"}))
    usage = FakeUsage(known={"run-B1"})

    done = run(usage)

    assert not done.ran and usage.calls == []


def test_a_pass_that_failed_part_way_is_taken_up_again_and_closes_nothing_twice(rounds):
    rounds("proj-a/a-round", ("B1", 20, 10, "finish.done"), ("B2", 20, 9, "finish.done"))
    usage = FakeUsage(known={"run-B1", "run-B2"}, fails=["save_result"])

    first = run(usage)
    second = run(usage)

    assert (first.closed, first.failed, first.marked) == (1, 1, False)
    assert (second.closed, second.failed, second.marked) == (2, 0, True)
    assert len(calls(usage, "close_group")) == 2
    assert sorted(one[0] for one in calls(usage, "save_result")) == [
        "proj-a/a-round:B1", "proj-a/a-round:B1", "proj-a/a-round:B2"]


def test_a_build_landed_before_runs_were_labelled_is_closed_with_its_queue_jobs_runs(
        rounds):
    rounds("proj-a/a-round", ("B1", 20, 10, "finish.done"))
    usage = FakeUsage(known={"run-B1", "run-check", "run-brief"})
    launcher = FakeLauncher([
        job("check", ["run-check"], round="proj-a/a-round", stage="B1", step="verify"),
        job("command", [], round="proj-a/a-round", stage="B1", step="check"),
        job("brief", ["run-brief"], brief_round="proj-a/a-round", brief_stage="B1")])

    run(usage, launcher)

    assert [one[0] for one in calls(usage, "label_run")] == [
        "run-B1", "run-check", "run-brief"]
    assert calls(usage, "close_group")[0][-1] == 0


def test_a_build_older_than_the_queue_keeps_its_jobs_is_saved_incomplete(rounds):
    rounds("proj-a/a-round", ("B1", 120, 30, "finish.done"))
    usage = FakeUsage(known={"run-B1"})

    run(usage)

    assert calls(usage, "close_group")[0][-1] == 1
    assert len(calls(usage, "save_result")) == 1


def test_the_pass_does_nothing_without_usage(rounds, monkeypatch):
    rounds("proj-a/a-round", ("B1", 20, 10, "finish.done"))
    monkeypatch.setattr(build_usage.modules, "available", lambda name: name != "usage")

    done = build_usage.first_pass(settings=own.load(), now=NOW)

    assert not done.ran and not build_usage.pass_mark().exists()


def test_the_notice_timers_pass_runs_the_one_pass_while_it_reads_rounds(monkeypatch):
    ran = []
    monkeypatch.setattr(build_usage, "first_pass",
                        lambda **given: ran.append(sorted(given)))

    notice_timer.scan(settings=own.load(), comms=None)

    assert ran == [["settings"]]
