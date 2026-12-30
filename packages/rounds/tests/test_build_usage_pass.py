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
    by a queue run `run-<stage>` between, or the records `between` gives in its place
    (`(type, fields)`). Returns the round's log."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0

    def make(name, *made, between=None):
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
            records = between if between is not None else [("build.claimed", {
                "build": 1, "role": "builder", "act": "act-1", "launch": f"run-{stage}"})]
            for kind_of, fields in records:
                log.append(path, kind_of, {"stage": stage, **fields}, by="coder",
                           at=at(began))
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
        job("build", ["run-B1"], round="proj-a/a-round", stage="B1", step="build"),
        job("check", ["run-check"], round="proj-a/a-round", stage="B1", step="verify"),
        job("command", [], round="proj-a/a-round", stage="B1", step="check"),
        job("brief", ["run-brief"], brief_round="proj-a/a-round", brief_stage="B1")])

    run(usage, launcher)

    assert [one[:3:2] for one in calls(usage, "label_run")] == [
        ("run-B1", "builder/build"), ("run-check", "verify"),
        ("run-brief", "other")]
    assert calls(usage, "close_group")[0][-1] == 0


@pytest.mark.parametrize("by", ["the one pass", "the lander"])
@pytest.mark.parametrize("how", ["no builder run", "its build job removed",
                                 "a fix and a merge run claim as builder"])
def test_a_build_whose_builder_ran_outside_the_queue_is_saved_incomplete(rounds, how, by):
    between = [("build.claimed", {"build": 1, "role": "checker", "act": "act-1",
                                  "launch": "chk-1"})]
    if how != "no builder run":
        between.append(("drive.ended", {"step": "build", "job": "build-job", "run": 1,
                                        "state": "removed"}))
    if how == "a fix and a merge run claim as builder":
        between += [("build.claimed", {"build": 1, "role": "builder", "act": f"act-{run}",
                                       "launch": run}) for run in ("fix-1", "merge-1")]
    rounds("proj-a/a-round", ("B1", 20, 10, "finish.done"), between=between)
    usage = FakeUsage(known={"chk-1", "fix-1", "merge-1"})
    launcher = FakeLauncher([job("build-job", [], round="proj-a/a-round", stage="B1",
                                 step="build")])

    if by == "the lander":
        build_usage.after_landing("proj-a/a-round", "B1", settings=own.load(), usage=usage,
                                  launcher=launcher)
    else:
        run(usage, launcher)

    assert not {one[2] for one in calls(usage, "label_run")} & set(build_usage.BUILDING)
    assert calls(usage, "close_group")[0][-1] == 1


def test_a_build_older_than_the_queue_keeps_its_jobs_is_saved_incomplete(rounds):
    rounds("proj-a/a-round", ("B1", 120, 30, "finish.done"))
    usage = FakeUsage(known={"run-B1"})
    launcher = FakeLauncher([job("build", ["run-B1"], round="proj-a/a-round", stage="B1",
                                 step="build")])

    run(usage, launcher)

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
