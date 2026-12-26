"""The builds of a repo not completed, started or not, and those new, landed and dropped
since a time: the count over made-up rounds' events, the lines `moxi rounds queue`
prints under each queue, `--since` and `--json`."""

from __future__ import annotations

import gc
import io
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from moxi_dev.testing import time_settings
from test_queue_join import FULL, SCOPED

from moxi_rounds import (build_count, ci_times, flows, folders, lander, log, queue_file,
                         queue_view, right_now, session_work, stretches, workers, write)
from moxi_rounds import settings as own
from moxi_rounds.cli import main
from moxi_rounds.errors import Unreadable

REPO = "proj-a"
OTHER = "proj-b"
ROUND = "proj-a/a-round"
#: The command's now: a fixed evening, so six hours back is the same UTC day.
NOW = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
SIX_HOURS_BACK = NOW - timedelta(hours=6)


def ago(hours: float = 0.0, *, seconds: float = 0.0, now: datetime = NOW) -> str:
    return ci_times.iso(now - timedelta(hours=hours, seconds=seconds))


class Events(list):
    """A round's events, each numbered as a log numbers it."""

    def add(self, event_type: str, hours: float = 0.0, *, by: str = "planner",
            seconds: float = 0.0, now: datetime = NOW, **fields) -> Events:
        self.append({"v": 1, "n": len(self) + 1, "at": ago(hours, seconds=seconds, now=now),
                     "actor": by, "type": event_type, **fields})
        return self

    def commission(self, stage: str, hours: float, *, repo: str = REPO,
                   by: str = "planner", seconds: float = 0.0) -> Events:
        return self.add("build.commissioned", hours, by=by, seconds=seconds, stage=stage,
                        repo=repo, branch=f"work-{stage.lower()}")

    def verdict(self, stage: str, word: str, hours: float) -> Events:
        return self.add("verdict.recorded", hours, by="critic", kind="build",
                        stage=stage, verdict=word)

    def landed(self, stage: str, hours: float, event_type: str = "finish.done") -> Events:
        return self.add(event_type, hours, stage=stage, batch="batch-1", tip="t" * 40)

    def frozen(self, version: int, hours: float, *stages: str | dict,
               repo: str = REPO) -> Events:
        """A frozen design whose block declares `stages`: ids, or whole entries."""
        return self.add("design.frozen", hours, version=version, declared={"stage": [
            one if isinstance(one, dict) else
            {"id": one, "repo": repo, "branch": f"work-{one.lower()}", "after": []}
            for one in stages]})

    def ruled_out(self, stage: str, hours: float) -> Events:
        return self.add("ruling.recorded", hours, id="C1", rules=f"unstage:{stage}")


def opened(flow: str = "small", *, lead: str | None = None, hours: float = 48.0,
           now: datetime = NOW) -> Events:
    fields = {"description": "a made-up round", "flow": flow,
              "steps": flows.BUILT_IN[flow]}
    if lead is not None:
        fields["lead"] = lead
    return Events().add("round.opened", hours, now=now, **fields)


def counted(*rounds: tuple[str, Events], members=(), since: datetime = SIX_HOURS_BACK,
            now: datetime = NOW, project_lead: str | None = None) -> build_count.Count:
    read = [build_count.builds_of(name, events, project_lead=project_lead)
            for name, events in rounds]
    logs = build_count.Logs(tuple(one for builds, _spans in read for one in builds),
                            tuple(one for _builds, spans in read for one in spans), ())
    return build_count.count(logs, REPO, members=members, since=since, now=now)


def step_of(found: build_count.Count, stage: str, name: str = ROUND) -> str:
    steps = [step for step, builds in found.steps.items()
             for one in builds if (one.round_name, one.stage) == (name, stage)]
    assert len(steps) == 1, steps
    return steps[0]


def stages(builds) -> list[str]:
    return [one.stage for one in builds]


# -- the files ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def started(monkeypatch):
    """Every lander `start` records the repo instead of starting a process."""
    calls: list[str] = []

    def start(repo, *, env=None, spawn=None):
        calls.append(repo)
        return lander.Started("session", lander.log_file(repo))

    monkeypatch.setattr(lander, "start", start)
    return calls


@pytest.fixture
def world(add_project, write_config, tmp_path, monkeypatch):
    """Two projects, `proj-a` landing through a queue, each with its own notes folder;
    the command's now pinned to `NOW`, shown in UTC on a 24-hour clock."""
    for key in (REPO, OTHER):
        add_project(key, tmp_path / f"notes-{key}")
    write_config(queue_config(REPO))
    monkeypatch.setattr(build_count, "utc_now", lambda: NOW)
    time_settings("UTC", "24-hour")
    return tmp_path


def queue_config(*keys: str) -> str:
    """Rounds' config with each of `keys` a queue project."""
    return "".join(f"[projects.{key}]\nland = \"queue\"\n"
                   f"check = {{ command = {json.dumps(FULL)}, scoped = {json.dumps(SCOPED)} }}\n"
                   for key in keys)


def write_round(where: Path, name: str, events: Events) -> Path:
    """The round's log, written whole, as bytes so every system writes the same."""
    project, slug = name.split("/")
    path = log.round_log(where / f"notes-{project}" / "rounds" / slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("".join(json.dumps(one) + "\n" for one in events).encode("utf-8"))
    return path


def set_lead(project: str, name: str) -> None:
    from moxi import cli

    assert cli.main(["projects", "set", project, "--lead", name]) == 0


def join(name: str, stage: str, repo: str = REPO) -> None:
    queue_file.append(repo, {"event": queue_file.JOIN, write.ROUND: name, "stage": stage,
                             "tip": "a" * 40})


def queue_out(capsys, *argv: str) -> tuple[int, list[str]]:
    code = main(["queue", "--repo", REPO, *argv])
    return code, capsys.readouterr().out.splitlines()


def queue_json(capsys, *argv: str) -> tuple[int, dict]:
    code = main(["queue", *argv, "--json"])
    return code, json.loads(capsys.readouterr().out)


# -- the steps ---------------------------------------------------------------------------

def test_each_step_holds_one_build_and_the_started_line_names_all_five(world, capsys):
    write_round(world, ROUND, opened()
                .commission("B1", 1)
                .commission("B2", 2).verdict("B2", "fold-first", 1)
                .commission("B3", 2).verdict("B3", "publishable", 1)
                .commission("B4", 2)
                .commission("B5", 13))
    join(ROUND, "B4")
    code, out = queue_out(capsys)
    assert code == 0
    assert "not completed: 5 builds in 1 round: 5 started, 0 not started" in out
    assert ("started: 1 building, 1 being fixed, 1 in checks, 1 waiting to land, "
            "1 quiet") in out
    logs = build_count.read(own.load())
    found = build_count.count(logs, REPO, members=[(ROUND, "B4")], since=SIX_HOURS_BACK,
                              now=NOW)
    assert {step: stages(builds) for step, builds in found.steps.items()} == {
        build_count.BUILDING: ["B1"], build_count.BEING_FIXED: ["B2"],
        build_count.IN_CHECKS: ["B3"], build_count.WAITING: ["B4"],
        build_count.QUIET: ["B5"]}
    every = [one.stage for builds in found.steps.values() for one in builds]
    assert sorted(every) == sorted(set(every)) and len(every) == found.started == 5


def test_step_of_gives_the_step_count_files_each_build_under_and_a_claim_s_fact_says_it(world):
    events = opened()
    for stage, hours in (("B1", 1), ("B2", 2), ("B3", 2), ("B4", 2), ("B5", 13)):
        events.add("build.commissioned", hours, stage=stage, repo=REPO,
                   branch=f"work-{stage.lower()}", build=f"build-{stage}")
        events.add("build.claimed", hours - 0.5, stage=stage, build=f"build-{stage}",
                   role="builder", harness="claude", session=f"session-{stage}",
                   act=f"act-{stage}")
    events.verdict("B2", "fold-first", 1).verdict("B3", "publishable", 1)
    write_round(world, ROUND, events)
    join(ROUND, "B4")
    members = [one.key for one in queue_file.read(REPO).queued()]
    found = build_count.count(build_count.read(own.load()), REPO, members=members,
                              since=SIX_HOURS_BACK, now=NOW)
    filed = {one.stage: step for step, held in found.steps.items() for one in held}
    assert filed == {"B1": build_count.BUILDING, "B2": build_count.BEING_FIXED,
                     "B3": build_count.IN_CHECKS, "B4": build_count.WAITING,
                     "B5": build_count.QUIET}
    quiet_after = timedelta(hours=build_count.QUIET_HOURS)
    for step, held in found.steps.items():
        assert [build_count.step_of(one, set(members), NOW, quiet_after)
                for one in held] == [step]
    # The fact of the session that claimed each build says the same word.
    made, _spans = build_count.builds_of(ROUND, events)
    facts = right_now.BuildFacts(stretches.BUILDING, log.stamp(0))
    held = session_work.RoundWork(ROUND, REPO, "a-round", None, tuple(
        session_work.OpenBuild(one, f"build-{one.stage}", None, facts) for one in made), None)
    work = session_work.work([held], workers.read({ROUND: events}), {REPO: members}, NOW)
    assert {one["stage"]: one["text"] for one in work} == {
        stage: f"a-round {stage} · {step}" for stage, step in filed.items()}


def test_one_build_in_one_round_is_said_in_the_singular(world, capsys):
    write_round(world, ROUND, opened().commission("B1", 1))
    assert "not completed: 1 build in 1 round: 1 started, 0 not started" in (
        queue_out(capsys)[1])


def test_a_member_waits_to_land_whatever_its_verdict_and_however_quiet():
    found = counted((ROUND, opened().commission("B1", 2).verdict("B1", "fold-first", 1)
                     .commission("B2", 20)),
                    members=[(ROUND, "B1"), (ROUND, "B2")])
    assert step_of(found, "B1") == step_of(found, "B2") == build_count.WAITING


def test_a_quiet_build_is_quiet_whatever_its_verdict():
    found = counted((ROUND, opened().commission("B1", 20).verdict("B1", "fold-first", 13)
                     .commission("B2", 20).verdict("B2", "publishable", 13)))
    assert step_of(found, "B1") == step_of(found, "B2") == build_count.QUIET


def test_the_newest_verdict_says_whether_a_build_is_being_fixed_or_in_checks():
    found = counted((ROUND, opened()
                     .commission("B1", 3).verdict("B1", "fold-first", 2)
                     .verdict("B1", "publishable", 1)
                     .commission("B2", 3).verdict("B2", "publishable", 2)
                     .verdict("B2", "fold-first", 1)))
    assert step_of(found, "B1") == build_count.IN_CHECKS
    assert step_of(found, "B2") == build_count.BEING_FIXED


def test_quiet_starts_at_twelve_hours_to_the_second():
    found = counted((ROUND, opened()
                     .commission("B1", 12, seconds=-1)
                     .commission("B2", 12)))
    assert step_of(found, "B1") == build_count.BUILDING
    assert step_of(found, "B2") == build_count.QUIET


def test_an_event_of_another_stage_or_of_the_round_keeps_no_build_from_quiet():
    found = counted((ROUND, opened()
                     .commission("B1", 20)
                     .commission("B2", 2)
                     .add("check.ran", 1, stage="B2", step="check", exit_code=0)
                     .add("lead.changed", 1, lead="a-lead")
                     .add("ruling.recorded", 1, id="C1", text="a ruling")))
    assert step_of(found, "B1") == build_count.QUIET
    assert step_of(found, "B2") == build_count.BUILDING


def test_any_event_of_the_builds_stage_after_its_commission_keeps_it_from_quiet():
    found = counted((ROUND, opened()
                     .commission("B1", 20)
                     .add("check.ran", 1, stage="B1", step="check", exit_code=1)))
    assert step_of(found, "B1") == build_count.BUILDING


def test_a_build_held_aside_goes_by_its_verdict():
    queue = queue_file.fold(REPO, [
        {"event": queue_file.JOIN, write.ROUND: ROUND, "stage": "B1", "tip": "a" * 40},
        {"event": queue_file.HOLD, write.ROUND: ROUND, "stage": "B1", "batch": "batch-1",
         "reason": "a presence hold"}])
    members = [one.key for one in queue.queued()]
    assert members == [] and [one.key for one in queue.held()] == [(ROUND, "B1")]
    found = counted((ROUND, opened().commission("B1", 2).verdict("B1", "publishable", 1)),
                    members=members)
    assert step_of(found, "B1") == build_count.IN_CHECKS


# -- builds and their ends ---------------------------------------------------------------

def test_a_stage_commissioned_again_after_a_drop_is_two_builds():
    found = counted((ROUND, opened().commission("B1", 5).add("build.dropped", 4, stage="B1")
                     .commission("B1", 3)))
    assert stages(found.started_since) == stages(found.new) == ["B1", "B1"]
    assert [one.ended_at for one in found.dropped] == [NOW - timedelta(hours=4)]
    assert found.not_completed == 1 and found.adds_up
    assert found.steps[build_count.BUILDING][0].commissioned_at == (
        NOW - timedelta(hours=3))


def test_a_stage_commissioned_again_while_open_is_two_builds_and_stays_not_completed():
    events = opened().commission("B1", 5).commission("B1", 3)
    builds, _spans = build_count.builds_of(ROUND, events)
    assert [(one.ended, one.ended_at) for one in builds] == [
        (build_count.DROPPED, NOW - timedelta(hours=3)), (None, None)]
    found = counted((ROUND, events))
    assert stages(found.started_since) == ["B1", "B1"]
    assert (stages(found.new), found.dropped) == (["B1"], ())
    assert found.not_completed == 1 and found.adds_up


@pytest.mark.parametrize("end", ["round.closed", "round.dropped"])
def test_an_open_build_of_a_round_that_ends_is_dropped_then_and_a_later_landing_is_nothing(
        end):
    found = counted((ROUND, opened().commission("B1", 5).add(end, 2)
                     .landed("B1", 1, "queue.landed")))
    assert found.not_completed == 0 and found.landed == ()
    assert [one.ended_at for one in found.dropped] == [NOW - timedelta(hours=2)]
    assert found.adds_up


@pytest.mark.parametrize("first, second", [("finish.done", "queue.landed"),
                                           ("queue.landed", "finish.done")])
def test_a_build_lands_once_at_its_first_landing(first, second):
    found = counted((ROUND, opened().commission("B1", 5).landed("B1", 2, first)
                     .landed("B1", 1, second)))
    assert [(one.ended, one.ended_at) for one in found.landed] == [
        (build_count.LANDED, NOW - timedelta(hours=2))]
    assert found.not_completed == 0 and found.dropped == () and found.adds_up


def test_a_stage_with_no_design_and_no_build_and_a_verdict_on_a_design_are_in_no_figure():
    found = counted((ROUND, opened()
                     .add("stage.declared", 2, id="B9", repo=REPO, branch="later", after=[])
                     .add("verdict.recorded", 1, by="critic", kind="design", design=1,
                          verdict="fold-first")))
    assert (found.not_completed, found.not_completed_at_since, found.new, found.landed,
            found.dropped, found.started_since) == (0, 0, (), (), (), ())


def test_a_build_in_another_repo_is_not_this_repos():
    found = counted((ROUND, opened().frozen(1, 3, "B1", "B2", repo=OTHER)
                     .commission("B1", 2, repo=OTHER)))
    assert (found.not_completed, found.new, found.started_since) == (0, (), ())


# -- stages not started ------------------------------------------------------------------

def test_a_planned_stage_is_not_started_until_its_commission_and_never_new_twice():
    found = counted((ROUND, opened().frozen(1, 8, "B1", "B2").commission("B1", 2)))
    assert (found.started, stages(found.not_started), found.not_completed) == (1, ["B2"], 2)
    assert (found.not_completed_at_since, found.new) == (2, ())
    assert stages(found.started_since) == ["B1"] and found.adds_up


def test_only_the_newest_design_plans_a_stage_and_a_build_of_one_it_left_out_still_counts():
    found = counted((ROUND, opened().frozen(1, 9, "B1", "B2", "B3")
                     .commission("B1", 8).frozen(2, 2, "B3", "B4")))
    assert stages(found.not_started) == ["B3", "B4"] and found.started == 1
    assert stages(found.new) == ["B4"]
    assert [(one.stage, one.ended_at) for one in found.dropped] == [
        ("B2", NOW - timedelta(hours=2))]
    assert (found.not_completed_at_since, found.not_completed) == (3, 3) and found.adds_up


def test_a_landed_stage_and_one_ruled_out_are_not_planned_again_by_a_later_design():
    found = counted((ROUND, opened().frozen(1, 9, "B1", "B2", "B3")
                     .commission("B1", 8).landed("B1", 4).ruled_out("B2", 3)
                     .frozen(2, 1, "B1", "B2", "B3")))
    assert stages(found.not_started) == ["B3"] and found.new == ()
    assert stages(found.landed) == ["B1"] and stages(found.dropped) == ["B2"]
    assert found.adds_up


def test_a_planned_stage_whose_build_is_dropped_is_not_started_again():
    events = opened().frozen(1, 9, "B1").commission("B1", 8).add(
        "build.dropped", 3, stage="B1")
    found = counted((ROUND, events))
    assert stages(found.not_started) == ["B1"] and found.started == 0
    assert found.not_started[0].commissioned_at is None
    assert (found.new, found.dropped) == ((), ()) and found.adds_up
    found = counted((ROUND, events.commission("B1", 1)))
    assert (found.not_started, found.started, found.new) == ((), 1, ())
    assert stages(found.started_since) == ["B1"] and found.adds_up


@pytest.mark.parametrize("end", ["round.closed", "round.dropped"])
def test_a_round_that_ends_leaves_no_stage_not_started(end):
    found = counted((ROUND, opened().frozen(1, 9, "B1", "B2").add(end, 2)))
    assert found.not_completed == found.rounds == 0
    assert stages(found.dropped) == ["B1", "B2"] and found.adds_up


def test_a_stage_that_is_a_round_of_its_own_is_counted_in_that_round():
    found = counted(
        (ROUND, opened("full").frozen(1, 3, "B1", {"id": "B2", "after": [],
                                                   write.ROUND: "proj-a/child"})),
        ("proj-a/child", opened().frozen(1, 2, "B1")))
    assert [(one.round_name, one.stage) for one in found.not_started] == [
        (ROUND, "B1"), ("proj-a/child", "B1")]


def test_the_rounds_are_those_with_a_build_not_completed_and_some_have_one_started(
        world, capsys):
    write_round(world, ROUND, opened().frozen(1, 9, "B1", "B2").commission("B1", 2))
    write_round(world, "proj-a/planned", opened().frozen(1, 9, "B1", "B2"))
    write_round(world, "proj-a/done", opened().commission("B1", 9).landed("B1", 8))
    code, out = queue_out(capsys)
    assert code == 0
    assert "not completed: 4 builds in 2 rounds: 1 started, 3 not started" in out
    (repo,) = queue_json(capsys, "--repo", REPO)[1]["repos"]
    assert (repo["rounds"], repo["rounds_started"]) == (2, 1)


# -- rounds that only fix, and by whom ---------------------------------------------------

def test_rounds_that_only_fix_are_those_whose_flow_has_no_design_step_now():
    found = counted(
        ("proj-a/fixes", opened("fix").commission("B1", 2)),
        ("proj-a/designs", opened("small").commission("B1", 2)),
        ("proj-a/moved-to-fix", opened("small").add(
            "flow.changed", 3, was="small", flow="fix", steps=flows.BUILT_IN["fix"])
            .commission("B1", 2)),
        ("proj-a/moved-to-full", opened("fix").commission("B1", 2).add(
            "flow.changed", 1, was="fix", flow="full", steps=flows.BUILT_IN["full"])))
    assert {one.round_name: one.in_fix_round for one in found.started_since} == {
        "proj-a/fixes": True, "proj-a/designs": False, "proj-a/moved-to-fix": True,
        "proj-a/moved-to-full": False}
    assert {one.round_name: one.flow for one in found.new} == {
        "proj-a/fixes": "fix", "proj-a/designs": "small", "proj-a/moved-to-fix": "fix",
        "proj-a/moved-to-full": "full"}
    assert found.started_in_fix_rounds == 2


def test_a_build_is_added_by_its_rounds_lead_now_else_the_projects_else_its_commissioner():
    found = counted(
        ("proj-a/own-lead", opened(lead="lead-a").commission("B1", 2, by="anyone")),
        ("proj-a/lead-later", opened(lead="lead-a").commission("B1", 2, by="anyone")
         .add("lead.changed", 1, lead="lead-b", was="lead-a")
         .add("lead.changed", 1, was="lead-b")),
        project_lead="the-project-lead")
    assert {one.round_name: one.added_by for one in found.started_since} == {
        "proj-a/own-lead": "lead-a", "proj-a/lead-later": "lead-b"}
    assert [one.added_by for one in counted(
        (ROUND, opened().commission("B1", 2, by="anyone")),
        project_lead="the-project-lead").started_since] == ["the-project-lead"]
    assert [one.added_by for one in counted(
        (ROUND, opened().commission("B1", 2, by="anyone"))).started_since] == ["anyone"]


def test_a_build_in_the_queues_repo_from_another_projects_round_is_added_by_that_projects_lead(
        world, capsys):
    set_lead(REPO, "lead-of-a")
    set_lead(OTHER, "lead-of-b")
    write_round(world, "proj-b/b-round", opened("fix").commission("B1", 2, repo=REPO,
                                                                  by="anyone"))
    write_round(world, ROUND, opened().commission("B1", 2).commission("B2", 1))
    code, out = queue_out(capsys)
    assert code == 0
    assert ("  started since: 3, by lead-of-a 2, lead-of-b 1; 1 of them in rounds that only "
            "fix") in out
    code, found = queue_json(capsys, "--repo", REPO)
    assert [(one[write.ROUND], one["added_by"])
            for one in found["repos"][0]["started_since"]] == [
        (ROUND, "lead-of-a"), ("proj-b/b-round", "lead-of-b"), (ROUND, "lead-of-a")]


# -- the bridge --------------------------------------------------------------------------

def bridged() -> Events:
    """Builds on each side of six hours back: three not completed then, three new since,
    two landed and one dropped since, three not completed now; and one begun and ended
    before."""
    return (opened()
            .commission("B1", 10)
            .commission("B2", 8).landed("B2", 3)
            .commission("B3", 6)
            .commission("B4", 4).landed("B4", 2)
            .commission("B5", 4).add("build.dropped", 1, stage="B5")
            .commission("B6", 9).landed("B6", 7)
            .commission("B7", 2))


def test_the_bridge_adds_the_builds_not_completed_then_to_the_new_less_landed_and_dropped(
        world, capsys):
    write_round(world, ROUND, bridged())
    code, out = queue_out(capsys)
    assert code == 0
    assert "since today 12:00: 3 new, 2 landed, 1 dropped (3 + 3 - 2 - 1 = 3)" in out
    found = counted((ROUND, bridged()))
    assert stages(found.new) == stages(found.started_since) == ["B4", "B5", "B7"]
    assert stages(found.landed) == ["B2", "B4"] and stages(found.dropped) == ["B5"]
    assert found.not_completed_at_since == found.not_completed == 3 and found.adds_up


def unbridged() -> Events:
    """A build commissioned after six hours back whose landing is stamped before it, by
    a clock set back."""
    return opened().commission("B1", 2).landed("B1", 8).commission("B2", 1)


def test_a_bridge_that_does_not_add_up_says_so_prints_every_line_and_exits_1(
        world, capsys):
    write_round(world, ROUND, unbridged())
    code, out = queue_out(capsys)
    assert code == 1
    at = out.index("since today 12:00: 2 new, 0 landed, 0 dropped (these don't add up)")
    assert out[at - 2:at] == [
        "not completed: 1 build in 1 round: 1 started, 0 not started",
        "started: 1 building, 0 being fixed, 0 in checks, 0 waiting to land, 0 quiet"]
    assert out[at + 1] == "  started since: 2, by planner 2"
    assert out[0] == f"queue of {REPO}"
    code, found = queue_json(capsys, "--repo", REPO)
    assert code == 1
    assert (found["repos"][0]["adds_up"], found["repos"][0]["not_completed"],
            found["repos"][0]["not_completed_at_since"]) == (False, 1, 0)


def test_a_project_with_no_builds_says_zeros_and_sums_them(world, capsys):
    code, out = queue_out(capsys)
    assert code == 0
    assert out[-3:] == ["not completed: 0 builds in 0 rounds: 0 started, 0 not started",
                        "started: 0 building, 0 being fixed, 0 in checks, 0 waiting to "
                        "land, 0 quiet",
                        "since today 12:00: 0 new, 0 landed, 0 dropped "
                        "(0 + 0 - 0 - 0 = 0)"]


# -- logs that can't be read -------------------------------------------------------------

def test_logs_that_cant_be_read_are_named_and_left_out_and_the_rest_counted(
        world, capsys, monkeypatch):
    write_round(world, "proj-a/good", opened().commission("B1", 1))
    bad = write_round(world, "proj-a/bad-line", opened().commission("B1", 1))
    with bad.open("ab") as fh:
        fh.write(b"not an event\n")
    write_round(world, "proj-a/empty", Events())
    shut = write_round(world, "proj-a/shut", opened().commission("B1", 1))
    reading = log.read_round

    def read_round(path):
        if Path(path) == shut:
            raise Unreadable(path, 1, "can't be opened: Permission denied")
        return reading(path)

    monkeypatch.setattr(log, "read_round", read_round)
    code, out = queue_out(capsys)
    assert code == 0
    assert "not completed: 1 build in 1 round: 1 started, 0 not started" in out
    assert out[-3:] == [
        "not counted: proj-a/bad-line, its log can't be read: line 3 does not parse as "
        "JSON",
        "not counted: proj-a/empty, its log can't be read: line 1 is not there: the file "
        "is empty, and a round's log starts with the event that opened the round "
        "(round.opened)",
        "not counted: proj-a/shut, its log can't be read: line 1 can't be opened: "
        "Permission denied"]


def test_five_logs_that_cant_be_read_give_three_lines_and_the_count_of_the_rest(
        world, capsys):
    for index in range(5):
        write_round(world, f"proj-a/bad-{index}", Events())
    write_round(world, ROUND, opened().commission("B1", 1))
    code, out = queue_out(capsys)
    assert code == 0
    named = [line for line in out if line.startswith("not counted:")]
    assert [line.split(",")[0] for line in named] == [
        "not counted: proj-a/bad-0", "not counted: proj-a/bad-1",
        "not counted: proj-a/bad-2", "not counted: 2 more logs that can't be read"]
    code, found = queue_json(capsys, "--repo", REPO)
    assert code == 0
    assert [one["name"] for one in found["repos"][0]["unread"]] == [
        f"proj-a/bad-{index}" for index in range(5)]
    assert found["repos"][0]["not_completed"] == 1


def test_a_project_with_no_rounds_dir_to_use_is_named(
        world, capsys, monkeypatch):
    from moxi_rounds.errors import NoFolder

    found = folders.homes

    def homes(settings=None):
        placed, failed = found(settings)
        return placed, [*failed, NoFolder("proj-c", "it has no notes folder")]

    monkeypatch.setattr(folders, "homes", homes)
    code, out = queue_out(capsys)
    assert code == 0
    assert out[-1] == ("not counted: proj-c, its rounds folder can't be worked out: it "
                       "has no notes folder")


def test_a_projects_list_that_cant_be_read_is_an_error_after_the_queues_lines(
        world, capsys, monkeypatch):
    from moxi_rounds.errors import RoundsError

    def homes(settings=None):
        raise RoundsError("the projects list can't be read: a made-up reason")

    monkeypatch.setattr(folders, "homes", homes)
    code = main(["queue", "--repo", REPO])
    out, err = capsys.readouterr()
    assert code == 1
    assert out.splitlines()[0] == f"queue of {REPO}"
    assert "not completed:" not in out
    assert "the projects list can't be read: a made-up reason" in err


# -- --since -----------------------------------------------------------------------------

@pytest.mark.parametrize("given, since", [
    ("2026-12-21T09:30:00Z", datetime(2026, 12, 21, 9, 30, tzinfo=timezone.utc)),
    ("2026-12-21T09:30:00+05:30", datetime(2026, 12, 21, 4, 0, tzinfo=timezone.utc)),
    ("2026-12-21T09:30:00", datetime(2026, 12, 21, 9, 30, tzinfo=timezone.utc)),
    ("90m", NOW - timedelta(minutes=90)),
    ("6h", NOW - timedelta(hours=6)),
    ("6H", NOW - timedelta(hours=6)),
    ("2d", NOW - timedelta(days=2)),
    (None, NOW - timedelta(hours=6)),
])
def test_since_takes_an_iso_time_utc_with_no_zone_or_a_length_back_from_now(
        world, capsys, given, since):
    code, found = queue_json(capsys, "--repo", REPO,
                             *(() if given is None else ("--since", given)))
    assert code == 0
    assert found["repos"][0]["since"] == ci_times.iso(since)


@pytest.mark.parametrize("given", [
    "S" + "5", "0h", "6", "6 weeks", "", ci_times.iso(NOW + timedelta(hours=1)),
    "999999999d", "99999999999d"])
def test_since_refuses_anything_else_before_anything_is_changed_or_started(
        world, capsys, started, given):
    write_round(world, ROUND, opened().commission("B1", 1))
    join(ROUND, "B1")
    queue_file.append(REPO, {"event": queue_file.PAUSED, "reason": "a made-up pause"})
    before = queue_file.queue_file(REPO).read_bytes()
    assert main(["queue", "--repo", REPO, "--since", given, "--resume"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "--since" in err
    assert queue_file.queue_file(REPO).read_bytes() == before
    assert started == []


@pytest.mark.parametrize("now, shown", [
    (datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc), "today 1:00 AM"),
    (datetime(2026, 3, 8, 12, 0, tzinfo=timezone.utc), "today 12:00 AM"),
])
def test_a_length_is_counted_back_in_elapsed_time_across_a_clock_change(
        world, capsys, monkeypatch, now, shown):
    time_settings("America/Chicago", "12-hour")
    monkeypatch.setattr(build_count, "utc_now", lambda: now)
    code, out = queue_out(capsys, "--since", "6h")
    assert code == 0
    assert f"since {shown}: 0 new, 0 landed, 0 dropped (0 + 0 - 0 - 0 = 0)" in out
    code, found = queue_json(capsys, "--repo", REPO, "--since", "6h")
    assert found["repos"][0]["since"] == ci_times.iso(now - timedelta(hours=6))
    assert found["repos"][0]["since"].startswith(f"{now:%Y-%m-%d}T06:00")


@pytest.mark.parametrize("clock, shown", [("12-hour", "Dec 21 6:08 PM"),
                                          ("24-hour", "Dec 21 18:08")])
def test_the_since_line_follows_the_clock_setting(world, capsys, clock, shown):
    time_settings("UTC", clock)
    code, out = queue_out(capsys, "--since", "2026-12-21T18:08:00Z")
    assert code == 0
    assert f"since {shown}: 0 new, 0 landed, 0 dropped (0 + 0 - 0 - 0 = 0)" in out


# -- --json ------------------------------------------------------------------------------

KEYS = {"repo", "since", "not_completed", "rounds", "rounds_started", "started",
        "not_completed_at_since", "adds_up", "steps", "not_started", "new", "landed",
        "dropped", "started_since", "started_by", "started_in_fix_rounds", "unread",
        "hold", "members", "out"}
STEP_KEYS = {"building", "being_fixed", "in_checks", "waiting_to_land", "quiet"}
BUILD_KEYS = {write.ROUND, "stage", "flow", "commissioned_at", "ended_at", "added_by"}


def test_json_is_one_object_of_the_figures_and_starts_no_lander(world, capsys, started):
    write_round(world, ROUND, bridged())
    write_round(world, "proj-a/fixes", opened("fix").commission("B1", 13)
                .commission("B2", 1).verdict("B2", "fold-first", 0.5))
    write_round(world, "proj-a/planned", opened("full", lead="lead-a").frozen(1, 1, "B1"))
    join(ROUND, "B7")
    code, found = queue_json(capsys, "--repo", REPO)
    assert code == 0 and started == []
    assert set(found) == {"computed", "repos"} and found["computed"] == ci_times.iso(NOW)
    (repo,) = found["repos"]
    assert set(repo) == KEYS and set(repo["steps"]) == STEP_KEYS
    every = [*repo["not_started"], *repo["new"], *repo["landed"], *repo["dropped"],
             *repo["started_since"],
             *(one for builds in repo["steps"].values() for one in builds)]
    assert all(set(one) == BUILD_KEYS for one in every)
    assert {step: [(one[write.ROUND], one["stage"]) for one in builds]
            for step, builds in repo["steps"].items()} == {
        "building": [(ROUND, "B1"), (ROUND, "B3")],
        "being_fixed": [("proj-a/fixes", "B2")],
        "in_checks": [],
        "waiting_to_land": [(ROUND, "B7")],
        "quiet": [("proj-a/fixes", "B1")]}
    assert repo["steps"]["building"][0]["ended_at"] is None
    assert repo["landed"][0] == {write.ROUND: ROUND, "stage": "B2",
                                 "flow": "small", "commissioned_at": ago(8),
                                 "ended_at": ago(3), "added_by": "planner"}
    assert repo["not_started"] == [{write.ROUND: "proj-a/planned", "stage": "B1",
                                    "flow": "full", "commissioned_at": None,
                                    "ended_at": None, "added_by": "lead-a"}]
    assert repo["steps"]["quiet"][0]["flow"] == "fix"
    assert [one["stage"] for one in repo["new"]] == ["B4", "B5", "B7", "B2", "B1"]
    assert [one["commissioned_at"] for one in repo["started_since"]] == sorted(
        one["commissioned_at"] for one in repo["started_since"])
    figures = (repo["not_completed"], repo["rounds"], repo["rounds_started"],
               repo["started"], repo["not_completed_at_since"], len(repo["new"]),
               len(repo["landed"]), len(repo["dropped"]), len(repo["started_since"]),
               repo["started_by"], repo["started_in_fix_rounds"])
    assert figures == (6, 3, 2, 5, 4, 5, 2, 1, 4, {"planner": 4}, 1)
    code, out = queue_out(capsys)
    assert out[-4:] == [
        "not completed: 6 builds in 3 rounds: 5 started, 1 not started",
        "started: 2 building, 1 being fixed, 0 in checks, 1 waiting to land, 1 quiet",
        "since today 12:00: 5 new, 2 landed, 1 dropped (4 + 5 - 2 - 1 = 6)",
        "  started since: 4, by planner 4; 1 of them in rounds that only fix"]


@pytest.mark.parametrize("change", ["--resume", "--drop-undelivered"])
def test_json_is_refused_with_a_change_to_the_queue(world, capsys, started, change):
    join(ROUND, "B1")
    queue_file.append(REPO, {"event": queue_file.PAUSED, "reason": "a made-up pause"})
    before = queue_file.queue_file(REPO).read_bytes()
    assert main(["queue", "--repo", REPO, change, "--json"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "--json" in err
    assert queue_file.queue_file(REPO).read_bytes() == before and started == []


def test_json_with_no_queue_project_lists_no_repo(world, capsys, write_config):
    write_config("")
    code, found = queue_json(capsys)
    assert code == 0 and found == {"computed": ci_times.iso(NOW), "repos": []}


def test_repo_names_a_project_that_is_not_a_queue_project(world, capsys):
    write_round(world, "proj-b/b-round", opened().commission("B1", 1, repo=OTHER))
    code, found = queue_json(capsys, "--repo", OTHER)
    assert code == 0
    assert [(one["repo"], one["not_completed"]) for one in found["repos"]] == [(OTHER, 1)]


# -- two queue projects, once each -------------------------------------------------------

def test_two_queue_projects_each_get_their_figures_from_one_read_of_every_log(
        world, capsys, monkeypatch, write_config):
    write_config(queue_config(REPO, OTHER))
    write_round(world, ROUND, opened().commission("B1", 1).commission("B2", 2, repo=OTHER))
    write_round(world, "proj-b/b-round", opened().commission("B1", 1, repo=OTHER))
    write_round(world, "proj-b/c-round", opened().commission("B1", 20, repo=OTHER))
    reads: dict[Path, int] = {}
    resolved = {"homes": 0, "home": 0}
    reading, all_homes, one_home = log.read_round, folders.homes, folders.home

    def read_round(path):
        reads[Path(path)] = reads.get(Path(path), 0) + 1
        return reading(path)

    def homes(settings=None):
        resolved["homes"] += 1
        return all_homes(settings)

    def home(project, settings=None):
        resolved["home"] += 1
        return one_home(project, settings)

    monkeypatch.setattr(log, "read_round", read_round)
    monkeypatch.setattr(folders, "homes", homes)
    monkeypatch.setattr(folders, "home", home)
    assert main(["queue"]) == 0
    out = capsys.readouterr().out
    assert len(reads) == 3 and set(reads.values()) == {1}
    assert resolved == {"homes": 1, "home": 0}
    a, b = out.split(f"queue of {OTHER}")
    assert "not completed: 1 build in 1 round: 1 started, 0 not started" in a
    assert "not completed: 3 builds in 3 rounds: 3 started, 0 not started" in b
    assert ("started: 2 building, 0 being fixed, 0 in checks, 0 waiting to land, "
            "1 quiet") in b
    reads.clear()
    resolved.update(homes=0, home=0)
    code, found = queue_json(capsys)
    assert code == 0 and len(reads) == 3 and set(reads.values()) == {1}
    assert resolved == {"homes": 1, "home": 0}
    assert [(one["repo"], one["not_completed"]) for one in found["repos"]] == [
        (REPO, 1), (OTHER, 3)]


def test_the_figures_start_no_process_and_read_no_git(world, capsys, monkeypatch):
    from moxi_rounds import gitreads

    write_round(world, ROUND, bridged())
    join(ROUND, "B1")

    def refused(*args, **kwargs):
        raise AssertionError("the figures started a process")

    monkeypatch.setattr(subprocess, "Popen", refused)
    monkeypatch.setattr(gitreads, "Git", refused)
    code, found = queue_json(capsys, "--repo", REPO)
    assert code == 0 and found["repos"][0]["not_completed"] == 3


# -- the lines before --------------------------------------------------------------------

def test_the_queues_own_lines_stand_unchanged_above_the_figures(world, capsys):
    write_round(world, ROUND, opened().commission("B1", 1))
    queue_file.append(REPO, {"event": queue_file.PAUSED, "reason": "a made-up pause"})
    code, out = queue_out(capsys)
    assert code == 0
    before = queue_view.lines(queue_file.read(REPO), lander_runs=False,
                              batches_at_once=own.build_setting(own.load(), REPO,
                                                                "batches_at_once"))
    assert out[:len(before)] == before
    assert out[len(before)].startswith("not completed: 1 build in 1 round")
    assert out[len(before) + 1].startswith("started: 1 building")
    assert out[len(before) + 2].startswith("since today 12:00: 1 new")
    assert len(out) == len(before) + 4


# -- the work it takes -------------------------------------------------------------------

def many_rounds(where: Path, rounds: int) -> list[Path]:
    """The logs of `rounds` rounds of about 130 events each, written straight to their
    files."""
    text = "x" * 300
    paths = []
    for index in range(rounds):
        events = opened(lead="a-lead", hours=200)
        for number in range(1, 9):
            stage = f"B{number}"
            events.commission(stage, 100 - number)
            for step in range(12):
                events.add("check.ran", 90 - number - step / 10, stage=stage,
                           step="check", exit_code=step % 2, commit="c" * 40,
                           output=text)
            events.verdict(stage, "publishable", 80 - number)
            if number < 7:
                events.landed(stage, 70 - number)
                events.landed(stage, 70 - number, "queue.landed")
        paths.append(write_round(where, f"proj-a/round-{index:03d}", events))
    return paths


def figures(settings) -> build_count.Count:
    return build_count.count(build_count.read(settings), REPO, members=(),
                             since=SIX_HOURS_BACK, now=NOW)


def calls_of(work) -> int:
    """How many calls, of Python and of C functions, `work()` makes in this thread: the
    same number however fast or busy the machine is."""
    calls = 0

    def counting(_frame, event, _arg):
        nonlocal calls
        if event in ("call", "c_call"):
            calls += 1

    before = sys.getprofile()
    # A collection may run other code's callbacks inside the count.
    gc.disable()
    sys.setprofile(counting)
    try:
        work()
    finally:
        sys.setprofile(before)
        gc.enable()
    return calls


def test_the_figures_open_each_log_once_and_work_the_projects_out_once(world, monkeypatch):
    paths = many_rounds(world, 20)
    settings = own.load()
    opens: Counter[str] = Counter()
    asked: list[str] = []
    real_open = io.open

    def counted_open(file, *args, **kwargs):
        opens[str(file)] += 1
        return real_open(file, *args, **kwargs)

    def counted_ask(name):
        real = getattr(folders, name)

        def ask(*args, **kwargs):
            asked.append(name)
            return real(*args, **kwargs)
        return ask

    for name in ("home", "homes"):
        monkeypatch.setattr(folders, name, counted_ask(name))
    with monkeypatch.context() as patched:
        patched.setattr(io, "open", counted_open)
        patched.setattr("builtins.open", counted_open)
        found = figures(settings)
    assert found.not_completed == 40 and not found.unread
    assert {str(path): opens[str(path)] for path in paths} == {str(path): 1 for path in paths}
    assert asked == ["homes"]


def test_the_figures_work_grows_no_faster_than_the_rounds_and_stays_near_a_plain_read(world):
    """The figures are to take under 2 seconds over 400 rounds of this size. That was
    measured on a Linux workstation under load (a load average of 25), where they took
    0.5 s. Seconds say as much about the machine as about the code, so this counts calls:
    four times the rounds make at most four times the calls, and the figures make fewer
    than twice the calls that only reading the same logs makes."""
    settings = own.load()
    many_rounds(world, 20)
    figures(settings)  # what the first read alone does, an import say, is not counted
    few = calls_of(lambda: figures(settings))
    paths = many_rounds(world, 80)
    many = calls_of(lambda: figures(settings))
    plain = calls_of(lambda: [log.read_round(path) for path in paths])
    print(f"calls: {few} over 20 rounds, {many} over 80, {plain} to read those 80")
    assert many <= 4 * few
    assert many < 2 * plain
