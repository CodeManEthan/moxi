"""A build's close in usage at its landing and at its drop: the runs of the round's log
and of the launcher's queue jobs tied to the build, each labelled where it has none, the
close and the result made again when either failed, what makes a build incomplete, and
the count of cloud checks sent."""

from __future__ import annotations

import pytest
from test_finish import configure, lock_ref, ready, repo  # noqa: F401 -- fixtures

from moxi_rounds import build_usage, dropping, finishing

ROUND = "proj-a/a-round"
GROUP = "proj-a/a-round:B1"
AT_OPEN = "2026-11-04T10:00:00Z"
AT_MID = "2026-11-04T11:00:00Z"
AT_END = "2026-11-04T12:00:00Z"
AT_LAST = "2026-11-04T13:00:00Z"
NOW = build_usage.epoch(AT_LAST)
STEPS = [{"step": "build", "by": "builder"}, {"step": "verify", "by": "checker"},
         {"step": "fix", "by": "builder"}]


def event(kind: str, n: int, at: str = AT_MID, **fields) -> dict:
    return {"type": kind, "n": n, "at": at, "actor": "a-lead", "stage": "B1", **fields}


def commissioned(n: int, at: str = AT_OPEN) -> dict:
    return event("build.commissioned", n, at, repo="proj-a", branch="work")


def landed(*between: dict, end_at: str = AT_END) -> build_usage.Span:
    history = [commissioned(1), *between, event("finish.done", 99, end_at)]
    (span,) = build_usage.spans(history)
    return span


class Opening:
    def __init__(self, group, opened_at, *, is_open=True):
        self.group, self.opened_at, self.is_open = group, opened_at, is_open


class Record:
    def __init__(self, group, opened_at, *, is_open=True, result=None):
        self.opening, self.result = Opening(group, opened_at, is_open=is_open), result


class FakeUsage:
    """usage's API as far as a close goes: `known` are the run ids it has records of,
    `labelled` the parts some of them were given at their start, `fails` the calls that
    raise once."""

    GROUP_DROPPED = "dropped"
    GROUP_FINISHED = "finished"

    def __init__(self, *, known=(), labelled=None, fails=()):
        self.calls: list[tuple] = []
        self.known = set(known) | set(labelled or {})
        self.labelled = dict(labelled or {})
        self.fails = list(fails)
        self.records: dict[tuple[str, float], Record] = {}

    def _call(self, name, *args):
        self.calls.append((name, *args))
        if name in self.fails:
            self.fails.remove(name)
            raise ValueError(f"{name} failed")

    def group_records(self, group):
        return tuple(one for (name, _at), one in self.records.items() if name == group)

    def label_run(self, run_id, group, part):
        self._call("label_run", run_id, group, part)
        if run_id not in self.known:
            return None
        return group, self.labelled.setdefault(run_id, part)

    def close_group(self, group, closed_at, *, opened_at, outcome, missing_runs=0):
        self._call("close_group", group, closed_at, opened_at, outcome, missing_runs)
        self.records[group, opened_at] = Record(group, opened_at, is_open=False)

    def save_result(self, group, *, opened_at, repo, cloud_checks):
        self._call("save_result", group, opened_at, repo, cloud_checks)
        self.records[group, opened_at].result = "saved"


class FakeLauncher:
    def __init__(self, rows=(), *, fails=False):
        self.rows, self.fails, self.asked = list(rows), fails, []

    def stage_jobs(self, ended_since):
        self.asked.append(ended_since)
        if self.fails:
            raise RuntimeError("the launch log is busy")
        return tuple(self.rows)


def job(job_id: str, run_ids=(), **fields) -> dict:
    return {"job_id": job_id, "state": "done", "round": None, "stage": None,
            "step": None, "brief_round": None, "brief_stage": None,
            "run_ids": list(run_ids), **fields}


def calls(usage: FakeUsage, name: str) -> list[tuple]:
    return [one[1:] for one in usage.calls if one[0] == name]


def built(run: str | None = "run-1", n: int = 3) -> dict:
    """The end of the build's queue job, run by the queue run `run`; with none, the job
    removed before any run of it."""
    if run is None:
        return event("drive.ended", n, step="build", job="build-job", run=1,
                     state="removed")
    return event("drive.ended", n, step="build", job="build-job", run=1, state="done",
                 launch=run)


# -- what a landing gathers ---------------------------------------------------------------

def test_a_landing_labels_the_logs_launches_and_the_queue_jobs_runs_and_saves_its_result():
    span = landed(
        event("build.claimed", 2, role="builder", launch="run-build"),
        event("verdict.recorded", 3, step="verify", launch="run-verify"),
        event("drive.ended", 4, step="fix", launch="run-fix"),
        event("check.sent", 5, outcome="started"), event("check.sent", 6, outcome="refused"),
        event("check.sent", 7, outcome="unclear"), built("run-build", 8))
    usage = FakeUsage(known={"run-build", "run-verify", "run-fix", "run-step", "run-brief"})
    launcher = FakeLauncher([
        job("j1", ["run-step"], round=ROUND, stage="B1", step="verify"),
        job("j2", ["run-brief"], brief_round=ROUND, brief_stage="B1"),
        job("j3", ["run-elsewhere"], round=ROUND, stage="B2", step="build"),
        job("j4", ["run-other-round"], brief_round="proj-a/b-round", brief_stage="B1")])

    assert build_usage.close(ROUND, span, STEPS, usage=usage, launcher=launcher, now=NOW)

    assert launcher.asked == [AT_OPEN]
    assert calls(usage, "label_run") == [
        ("run-build", GROUP, "builder/build"), ("run-verify", GROUP, "checker/verify"),
        ("run-fix", GROUP, "builder/fix"), ("run-step", GROUP, "checker/verify"),
        ("run-brief", GROUP, "other")]
    assert calls(usage, "close_group") == [
        (GROUP, build_usage.epoch(AT_END), build_usage.epoch(AT_OPEN), "finished", 0)]
    assert calls(usage, "save_result") == [(GROUP, build_usage.epoch(AT_OPEN), "proj-a", 2)]


def test_a_run_the_log_and_a_job_both_name_is_labelled_once_by_its_step():
    span = landed(event("build.claimed", 2, role="builder", launch="run-1"))
    usage = FakeUsage(known={"run-1"})
    launcher = FakeLauncher([job("j1", ["run-1"], round=ROUND, stage="B1", step="build")])

    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=launcher, now=NOW)

    assert calls(usage, "label_run") == [("run-1", GROUP, "builder/build")]
    assert calls(usage, "close_group")[0][-1] == 0


@pytest.mark.parametrize("held", ["builder/build", "build"])
def test_a_builder_from_a_step_and_one_from_a_brief_line_both_count_as_building(held):
    # The launcher labels a round step's run `<role>/<step>` and a run of rounds' brief
    # line by the line's role, at the run's start.
    span = landed(event("build.claimed", 2, role="builder", launch="run-1"))
    usage = FakeUsage(labelled={"run-1": held})

    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(), now=NOW)

    assert held in build_usage.BUILDING
    assert not {"builder/fix", "fix"} & set(build_usage.BUILDING)
    assert calls(usage, "close_group")[0][-1] == 0


# -- the builder's run --------------------------------------------------------------------

def test_a_build_whose_builder_ran_outside_the_queue_closes_incomplete():
    # Built elsewhere: its build job ended removed with no run, one check claimed it, and
    # its fix run and its merge run claimed in the builder's role.
    span = landed(
        built(None, 2), event("build.claimed", 3, role="checker", launch="chk-1"),
        event("build.claimed", 4, role="builder", launch="fix-1"),
        event("build.claimed", 5, role="builder", launch="merge-1"))
    usage = FakeUsage(known={"chk-1", "fix-1", "merge-1"})

    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(), now=NOW)

    assert calls(usage, "label_run") == [
        ("chk-1", GROUP, "checker/verify"), ("fix-1", GROUP, "builder"),
        ("merge-1", GROUP, "builder")]
    assert calls(usage, "close_group")[0][-1] == 1


@pytest.mark.parametrize("how", ["no run at all", "only a check", "its build job removed"])
def test_a_build_with_no_builders_run_closes_incomplete(how):
    between = {"no run at all": [],
               "only a check": [event("build.claimed", 2, role="checker", launch="chk-1")],
               "its build job removed": [built(None)]}[how]
    usage = FakeUsage(known={"chk-1"})
    launcher = FakeLauncher([job("build-job", [], round=ROUND, stage="B1", step="build")])

    build_usage.close(ROUND, landed(*between), STEPS, usage=usage, launcher=launcher,
                      now=NOW)

    assert calls(usage, "close_group")[0][-1] == 1


@pytest.mark.parametrize("step", ["fix", "merge"])
def test_a_run_that_claims_as_builder_keeps_the_part_of_the_step_it_ran(step):
    span = landed(built("run-1", 2), event("build.claimed", 3, role="builder", launch="run-2"))
    usage = FakeUsage(known={"run-1", "run-2"})
    launcher = FakeLauncher([job("j2", ["run-2"], round=ROUND, stage="B1", step=step)])

    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=launcher, now=NOW)

    parts = dict(one[::2] for one in calls(usage, "label_run"))
    assert parts == {"run-1": "builder/build",
                     "run-2": "builder/fix" if step == "fix" else "merge"}
    assert calls(usage, "close_group")[0][-1] == 0


def test_a_fix_run_alone_is_no_builders_run():
    span = landed(event("drive.ended", 2, step="fix", job="fix-job", run=1, state="done",
                        launch="run-fix"),
                  event("build.claimed", 3, role="builder", launch="run-fix"))
    usage = FakeUsage(known={"run-fix"})

    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(), now=NOW)

    assert calls(usage, "label_run") == [("run-fix", GROUP, "builder/fix")]
    assert calls(usage, "close_group")[0][-1] == 1


def test_a_run_the_launcher_labelled_at_its_start_keeps_that_label():
    span = landed(event("build.claimed", 2, role="builder", launch="run-fix"))
    usage = FakeUsage(labelled={"run-fix": "builder/fix"})

    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(), now=NOW)

    assert usage.labelled == {"run-fix": "builder/fix"}
    assert calls(usage, "close_group")[0][-1] == 1


def test_a_command_job_has_no_run_and_makes_nothing_incomplete():
    span = landed(event("build.claimed", 2, role="builder", launch="run-1"), built())
    usage = FakeUsage(known={"run-1"})
    launcher = FakeLauncher([job("check", [], round=ROUND, stage="B1", step="check")])

    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=launcher, now=NOW)

    assert calls(usage, "close_group")[0][-1] == 0


@pytest.mark.parametrize("why", ["a claim with no launch", "a run usage has no record of",
                                 "no launcher", "older than the queue keeps its jobs"])
def test_what_the_close_cannot_count_makes_the_build_incomplete(why, monkeypatch):
    span = landed(event("build.claimed", 2, role="builder", launch="run-1"), built())
    usage, launcher, now = FakeUsage(known={"run-1"}), FakeLauncher(), NOW
    if why == "a claim with no launch":
        span = landed(event("build.claimed", 2, role="builder", launch="run-1"), built(),
                      event("build.claimed", 4, role="checker"))
    elif why == "a run usage has no record of":
        usage.known.clear()
    elif why == "no launcher":
        launcher = None
    else:
        monkeypatch.setattr(build_usage, "keep_days", lambda: 30)
        now = build_usage.epoch(AT_OPEN) + 31 * 24 * 60 * 60

    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=launcher, now=now)

    assert calls(usage, "close_group")[0][-1] == 1
    assert len(calls(usage, "save_result")) == 1


def test_a_build_open_more_than_ninety_days_reads_incomplete_with_the_shipped_keep():
    span = landed(event("build.claimed", 2, role="builder", launch="run-1"), built())
    usage = FakeUsage(known={"run-1"})
    now = build_usage.epoch(AT_OPEN) + 91 * 24 * 60 * 60

    assert build_usage.keep_days() == build_usage.KEEP_DAYS == 90
    build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(), now=now)

    assert calls(usage, "close_group")[0][-1] == 1


# -- made again when either call failed -----------------------------------------------------

def test_a_close_that_failed_is_made_again_with_its_result():
    span = landed(event("build.claimed", 2, role="builder", launch="run-1"))
    usage = FakeUsage(known={"run-1"}, fails=["close_group"])

    assert not build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(),
                                 now=NOW)
    assert calls(usage, "save_result") == []
    assert build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(),
                             now=NOW)

    assert len(calls(usage, "close_group")) == 2
    assert len(calls(usage, "save_result")) == 1


def test_a_result_that_failed_is_saved_again_without_a_second_close():
    span = landed(event("build.claimed", 2, role="builder", launch="run-1"))
    usage = FakeUsage(known={"run-1"}, fails=["save_result"])

    assert not build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(),
                                 now=NOW)
    assert build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(),
                             now=NOW)
    assert build_usage.close(ROUND, span, STEPS, usage=usage, launcher=FakeLauncher(),
                             now=NOW)

    assert len(calls(usage, "close_group")) == 1
    assert len(calls(usage, "save_result")) == 2


def test_a_queue_that_cant_be_read_makes_no_close():
    span = landed(event("build.claimed", 2, role="builder", launch="run-1"))
    usage = FakeUsage(known={"run-1"})

    assert not build_usage.close(ROUND, span, STEPS, usage=usage,
                                 launcher=FakeLauncher(fails=True), now=NOW)
    assert calls(usage, "close_group") == [] and calls(usage, "save_result") == []


# -- a drop ---------------------------------------------------------------------------------

def test_a_drop_closes_the_group_as_dropped_and_gathers_nothing():
    history = [commissioned(1), event("build.claimed", 2, role="builder", launch="run-1"),
               event("build.dropped", 3, AT_END)]
    usage, launcher = FakeUsage(known={"run-1"}), FakeLauncher()

    build_usage.after_write(ROUND, history[2:], history, usage=usage, launcher=launcher)

    assert calls(usage, "close_group") == [
        (GROUP, build_usage.epoch(AT_END), build_usage.epoch(AT_OPEN), "dropped", 0)]
    assert calls(usage, "label_run") == [] and calls(usage, "save_result") == []
    assert launcher.asked == []


def test_a_rounds_drop_closes_each_build_it_ended_as_dropped():
    history = [commissioned(1), {**commissioned(2), "stage": "B2"},
               {"type": "round.dropped", "n": 3, "at": AT_END, "actor": "a-lead"}]
    usage = FakeUsage()

    build_usage.after_write(ROUND, history[2:], history, usage=usage,
                            launcher=FakeLauncher())

    assert sorted(one[0] for one in calls(usage, "close_group")) == [
        GROUP, "proj-a/a-round:B2"]


def test_the_new_builds_close_reads_the_queue_from_its_own_commission():
    history = [commissioned(1), event("build.dropped", 2, AT_MID), commissioned(3, AT_END),
               event("build.claimed", 4, AT_END, role="builder", launch="run-2"),
               {**built("run-2", 5), "at": AT_END}, event("finish.done", 6, AT_LAST)]
    usage, launcher = FakeUsage(known={"run-2"}), FakeLauncher()

    build_usage.after_write(ROUND, history[4:], history, usage=usage, launcher=launcher)

    assert launcher.asked == [AT_END]
    assert calls(usage, "close_group") == [
        (GROUP, build_usage.epoch(AT_LAST), build_usage.epoch(AT_END), "finished", 0)]


def test_a_drop_with_usage_failing_goes_through(monkeypatch):
    history = [commissioned(1), event("build.dropped", 2, AT_END)]
    usage = FakeUsage(fails=["close_group"])

    build_usage.after_write(ROUND, history[1:], history, usage=usage)

    assert len(calls(usage, "close_group")) == 1


# -- a finish, in usage's own store ----------------------------------------------------------

def test_a_finish_closes_its_group_once_the_finish_lock_is_let_go(ready, repo,  # noqa: F811
                                                                   monkeypatch):
    path, _tree = ready
    usage = build_usage.usage_api()
    held = []
    real_after = build_usage.after_write

    def after(name, appended, history, **given):
        held.append(lock_ref(repo))
        return real_after(name, appended, history, launcher=FakeLauncher(), **given)

    monkeypatch.setattr(build_usage, "after_write", after)

    finishing.finish(ROUND, "B1", by="coder")

    (record,) = usage.group_records(GROUP)
    assert held == [None]
    assert not record.opening.is_open
    assert record.opening.outcome == usage.GROUP_FINISHED
    assert record.result is not None and record.repo == "proj-a"
    assert record.guess is not None
    assert not record.result.is_complete


def test_a_drop_closes_its_group_as_dropped_in_usage(ready):  # noqa: F811
    usage = build_usage.usage_api()

    dropping.drop_build(ROUND, "B1", by="operator", record="comms:7654321",
                        run_by="planner")

    (record,) = usage.group_records(GROUP)
    assert record.opening.outcome == usage.GROUP_DROPPED
    assert record.result is None
