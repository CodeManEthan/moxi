"""A red queue batch judged by focused runs of its failing pytest ids at main and the
candidate, including reuse, fallbacks, flake records and source groups."""

from __future__ import annotations

import dataclasses
import json
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_queue_batch import (IN_SCOPED, OTHER, ROUND, configure, events, fake,
                              lander_pass, queue, ready, repo)

from moxi_rounds import batching, check_line, ci, log, queue_ci, queue_file, queue_view
from moxi_rounds import retesting

RETEST_SETTING = (
    'ci = { workflows = ["ci.yml"], local = "none", '
    'retest = { command = "fake {tests} --xml={report} --job={job} --dir={dir} '
    '--root={root}", timeout_s = 30, memory_mib = 512, jobs = ["scoped"] } }')
RETEST_WITH_REF = RETEST_SETTING.replace(
    'local = "none", ', 'local = "none", remote = "origin", ref = "ci/{branch}", ')


def configure_retest(configure, repo, setting: str = RETEST_SETTING) -> str:
    """Turn on focused retests and add one test file to main; its head."""
    configure(setting)
    repo.commit("tests/test_a.py", "def test_one(): pass")
    return repo.rev("main")


def install_retest(fake, plans: list[dict | str],
                   clock: list[float] | None = None) -> list[dict]:
    """Give ``fake`` a retest method whose calls consume JUnit or end plans. A
    ``waited`` plan moves ``clock`` on by the wait it was given, then finds the line
    still busy."""
    calls: list[dict] = []

    def run(place: Path, values: dict, report: Path, *,
            wait_s: float | None = None) -> queue_ci.RetestRun:
        commit = subprocess.run(
            ["git", "-C", str(place), "rev-parse", "HEAD"], capture_output=True,
            text=True, check=True).stdout.strip()
        plan = plans.pop(0)
        calls.append({"commit": commit, "wait_s": wait_s, **values})
        argv = ("fake", *(str(one) for one in values["tests"]), f"--xml={report}")
        if isinstance(plan, str):
            if plan == "waited" and clock is not None and wait_s is not None:
                clock[0] += wait_s
            if plan in ("busy", "waited"):
                raise check_line.NotFree("the check line is held", timed_out=True)
            return queue_ci.RetestRun(argv, None if plan == "time" else -9, plan,
                                      0.1, "retest.log", {"check_lock": 1})
        report.parent.mkdir(parents=True, exist_ok=True)
        root = ET.Element("testsuite")
        for test in values["tests"]:
            result = plan.get(str(test))
            if result is None:
                continue
            classname, name = retesting.key_of(str(test))
            case = ET.SubElement(root, "testcase", classname=classname, name=name)
            if result == retesting.FAILED:
                ET.SubElement(case, "failure")
            elif result == retesting.SKIPPED:
                ET.SubElement(case, "skipped")
        ET.ElementTree(root).write(report, encoding="unicode")
        code = 1 if retesting.FAILED in plan.values() else 0
        return queue_ci.RetestRun(argv, code, "exit", 0.1, "retest.log",
                                  {"check_lock": 1})

    fake.retest = run
    return calls


def drive_red(lander_pass, *, now: float = 0.0) -> None:
    """Build a candidate, start its failed-job rerun, then finish the red path."""
    lander_pass(now)
    lander_pass(now)
    lander_pass(now + batching.ABSENT_S)


def test_the_second_red_cancels_ungated_work_before_the_focused_retest(
        repo, ready, fake, lander_pass, configure):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    fake.going = lambda: True
    calls = install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    for now in range(6):
        lander_pass(float(now))
    assert fake.cancels == [("101",), ("101",)]
    assert fake.reruns == [(("101",), True)]
    assert fake.failure_reads == [] and calls == []

    lander_pass(6.0)
    assert fake.failure_reads and calls


def test_a_once_failing_main_test_excuses_and_lands_without_the_full_run_wait(
        repo, ready, fake, lander_pass, configure, tmp_path):
    main = configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    calls = install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    drive_red(lander_pass)

    assert [one["commit"] for one in calls] == [main, main]
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    batch = queue().batches[0]
    retest = next(one for one in batch.runs if one.get("kind") == batching.RETEST)
    assert (retest["state"], retest["verdict"], retest["tests"][0]["class"]) == (
        "read", "excused", retesting.FLAKY_MAIN)
    comparison = next(one for one in batch.runs
                      if one.get("kind") == batching.COMPARISON
                      and one.get("state") == "read")
    assert (comparison["head"], comparison["by"], comparison["results"]) == (
        main, batching.RETEST,
        [{"failure": IN_SCOPED, "result": "target-own"}])
    assert {"head", "candidate", "command", "state", "verdict", "tests", "runs"} \
        <= retest.keys()
    recorded = retest["tests"][0]
    assert {"job", "test", "path", "dir", "main", "candidate", "class", "reused"} \
        <= recorded.keys()
    assert (recorded["job"], recorded["test"], recorded["path"], recorded["dir"],
            recorded["main"], recorded["candidate"], recorded["reused"]) == (
                "scoped", IN_SCOPED["test"], "tests/test_a.py", ".",
                [retesting.FAILED, retesting.PASSED], None, False)
    required_run = {"at", "try", "commit", "dir", "job", "argv", "exit_code",
                    "ended", "duration_s", "report", "check_lock"}
    assert len(retest["runs"]) == 2
    assert all(required_run <= run.keys() for run in retest["runs"])
    assert [(run["at"], run["try"], run["commit"], run["report"])
            for run in retest["runs"]] == [
                ("main", 1, main, "read"), ("main", 2, main, "read")]
    assert all(run["check_lock"] == 1 for run in retest["runs"])
    assert not any(one.get("reason", "").startswith("the full run of")
                   for one in queue().events)
    assert events(tmp_path, ROUND, "queue.landed")[-1]["excused"] == [IN_SCOPED]


def test_a_test_failing_twice_at_main_lands_excused_and_pushes_main_for_a_full_run(
        repo, ready, fake, lander_pass, configure):
    main = configure_retest(configure, repo, RETEST_WITH_REF)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.FAILED},
    ])

    drive_red(lander_pass)

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    pushed = [one for one in queue().head_runs if one.get("kind") == batching.PUSHED]
    assert [(one["head"], one["why"]) for one in pushed] == [
        (main, "retest found failures at main")]
    assert not any(one.get("event") == queue_file.FLAKY for one in queue().events)


def test_a_test_that_passes_at_main_and_fails_at_the_candidate_is_confirmed_then_ejected(
        repo, ready, fake, lander_pass, configure, tmp_path):
    main = configure_retest(configure, repo, RETEST_WITH_REF)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    plans = [
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.FAILED},
    ]
    calls = install_retest(fake, plans)

    drive_red(lander_pass)
    initial, confirmation = queue().batches
    assert initial.why == batching.CONFIRM_WHY
    assert confirmation.role == batching.CONFIRMATION
    assert (confirmation.main, "ci/main") not in fake.pushes

    lander_pass(2 * batching.ABSENT_S)
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(3 * batching.ABSENT_S)

    assert queue().member(ROUND, "B1").state == queue_file.EJECTED
    assert events(tmp_path, ROUND, "queue.ejected")[-1]["reason"].startswith(
        "CI red: confirmation failed")
    confirmation_retest = next(one for one in queue().batch(confirmation.id).runs
                               if one.get("kind") == batching.RETEST)
    assert confirmation_retest["tests"][0]["reused"] is True
    assert [one["commit"] for one in calls].count(main) == 2


def test_two_members_are_ranked_only_over_the_new_failure_and_source_groups_do_not_push(
        repo, ready, fake, lander_pass, configure):
    main = configure_retest(configure, repo)
    ready(file="tests/test_new.py", text="def test_new(): pass")
    ready(OTHER, branch="other", file="other.txt")
    new = {"job": "scoped", "test": "tests/test_new.py::test_new"}
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED, new], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    drive_red(lander_pass)

    parent = queue().batches[0]
    assert parent.why == batching.DIAGNOSING_WHY
    evidence = next(one for one in parent.runs if one.get("kind") == batching.EVIDENCE)
    assert [one["failure"]["test"] for one in evidence["evidence"]["failures"]] == [
        new["test"]]
    before = len(fake.full_reads)
    lander_pass(2 * batching.ABSENT_S)
    assert len(fake.full_reads) - before == 1
    assert {one.role for one in queue().running_batches()} == {
        batching.REST, batching.SUSPECT}
    assert all(one.comparison == main for one in queue().running_batches())
    assert not any(one.get("event") == queue_file.FLAKY for one in queue().events)


def test_halves_with_a_retest_table_record_their_base_without_pushing_it(
        repo, ready, fake, lander_pass, configure):
    main = configure_retest(configure, repo, RETEST_WITH_REF)
    names = [ROUND, OTHER, "proj-a/c-round", "proj-a/d-round"]
    for index, name in enumerate(names, start=1):
        ready(name, branch=f"work-{index}", file=f"work-{index}.txt")
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.FAILED},
    ])

    drive_red(lander_pass)

    halves = queue().running_batches()
    assert len(halves) == 2 and {one.role for one in halves} == {batching.HALF}
    assert all(one.comparison == main for one in halves)
    assert (main, "ci/main") not in fake.pushes


def test_passing_at_both_commits_records_the_fallback_and_uses_the_old_path_same_pass(
        repo, ready, fake, lander_pass, configure):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    drive_red(lander_pass)

    retest = next(one for one in queue().batches[0].runs
                  if one.get("kind") == batching.RETEST)
    assert (retest["state"], retest["why"]) == (
        "fell back", "not reproduced at the candidate")
    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested" for one in queue().batches[0].runs)
    assert queue().member(ROUND, "B1").state == queue_file.HELD


def only_the_tip(repo):
    """The public repo's push rule for the fake: a push to `ci/main` of any commit but
    main's tip is refused."""
    def refuse(commit: str, ref: str) -> str | None:
        tip = repo.rev("main")
        if ref != "ci/main" or commit == tip:
            return None
        return (f"a branch under ci/* goes out only at the tip of refs/heads/main, which "
                f"is at {tip[:12]}, not {commit[:12]}\nsee the push rule")
    return refuse


MOVE_TABLE = ('move = { jobs = ["mac *"], label = "hosted", slots = 5, after_s = 1200, '
              'to = "other", route = ["tool", "route"], unroute = ["tool", "unroute"] }')


def configure_with_move(configure, setting: str) -> None:
    """`setting` with a queued-job move added to its `ci` table."""
    configure(setting[:-2] + ", " + MOVE_TABLE + " }")


def a_confirmation_on(repo, ready, fake, lander_pass, configure,
                      retests: list[dict]) -> queue_file.Batch:
    """A lone member confirmed: its batch on main `M` is red, its focused retest passes
    at `M` and fails at the candidate, so a confirmation batch is built on `M` with `M`
    as its comparison. The confirmation's own retest runs by `retests`."""
    configure_retest(configure, repo, RETEST_WITH_REF)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.FAILED},
        *retests,
    ])
    drive_red(lander_pass)
    initial, confirmation = queue().batches
    assert initial.why == batching.CONFIRM_WHY
    assert confirmation.role == batching.CONFIRMATION
    assert confirmation.comparison == confirmation.main == repo.rev("main")
    return confirmation


def move_main(repo) -> str:
    repo.git("checkout", "--quiet", "main")
    return repo.commit("hand.txt", "a commit made by hand")


def head_pushes(fake, head: str) -> list[str]:
    return [ref for commit, ref in fake.pushes if commit == head and ref == "ci/main"]


def test_a_red_batch_whose_comparison_head_is_refused_after_the_target_moved_is_rebuilt_on_the_tip(
        repo, ready, fake, lander_pass, configure):
    confirmation = a_confirmation_on(repo, ready, fake, lander_pass, configure, [
        {IN_SCOPED["test"]: retesting.PASSED}] * 3)
    head = confirmation.main
    fake.refuse_push = only_the_tip(repo)
    tip = move_main(repo)
    lander_pass(2 * batching.ABSENT_S)
    assert head_pushes(fake, head) == []
    said = lander_pass(3 * batching.ABSENT_S)
    assert head_pushes(fake, head) == ["ci/main"]
    ended = queue().batch(confirmation.id)
    assert ended.why == batching.MOVED_WHY
    retest = next(one for one in ended.runs if one.get("kind") == batching.RETEST)
    assert retest["why"] == "not reproduced at the candidate"
    assert any("refused the push" in line and "rebuilt on the target's tip" in line
               for line in said)
    rebuilt = queue().running()
    assert (rebuilt.role, rebuilt.main) == (batching.CONFIRMATION, tip)
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert not any(one.get("kind") == batching.GAVE_UP for one in queue().head_runs)


def refuse_every_main_push(commit: str, ref: str) -> str | None:
    return "the push word is missing" if ref == "ci/main" else None


def compared_with(fake, lander_pass, confirmation: queue_file.Batch, now: float) -> None:
    """`M`'s full run then reads green: the waiting confirmation compares its failure
    with it, finds it new and ejects the member."""
    fake.full_word = ci.GREEN
    lander_pass(now)
    comparison = next(one for one in queue().batch(confirmation.id).runs
                      if one.get("kind") == batching.COMPARISON
                      and one.get("state") == "read")
    assert comparison["head"] == confirmation.main
    assert queue().main_at(confirmation.main)["event"] == queue_file.GREEN
    assert queue().member(ROUND, "B1").state == queue_file.EJECTED


def still_waits_on(confirmation: queue_file.Batch) -> None:
    assert queue().batch(confirmation.id).why is None
    assert queue().running().id == confirmation.id
    assert queue().waiting_on["reason"].startswith(
        f"the full run of main at {confirmation.main[:12]}")


def test_a_comparison_head_that_once_went_out_stays_wanted_after_a_later_push_is_refused(
        repo, ready, fake, lander_pass, configure):
    confirmation = a_confirmation_on(repo, ready, fake, lander_pass, configure, [
        {IN_SCOPED["test"]: retesting.PASSED}] * 3)
    head = confirmation.main
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(3 * batching.ABSENT_S)
    assert head_pushes(fake, head) == ["ci/main"]
    fake.refuse_push = only_the_tip(repo)
    move_main(repo)
    lander_pass(4 * batching.ABSENT_S)
    assert head_pushes(fake, head) == ["ci/main", "ci/main"]
    assert [one["code"] for one in queue().head_runs
            if one.get("head") == head and one.get("kind") == batching.PUSHED] == [0, 1]
    still_waits_on(confirmation)
    compared_with(fake, lander_pass, confirmation, 4 * batching.ABSENT_S + 1)


def test_a_refused_comparison_head_whose_run_reads_pending_after_the_target_moved_is_waited_for(
        repo, ready, fake, lander_pass, configure):
    confirmation = a_confirmation_on(repo, ready, fake, lander_pass, configure, [
        {IN_SCOPED["test"]: retesting.PASSED}] * 3)
    head = confirmation.main
    fake.refuse_push = refuse_every_main_push
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(3 * batching.ABSENT_S)
    assert head_pushes(fake, head) == ["ci/main"]
    move_main(repo)
    fake.full_word = ci.PENDING
    lander_pass(3 * batching.ABSENT_S + 1)
    still_waits_on(confirmation)
    compared_with(fake, lander_pass, confirmation, 3 * batching.ABSENT_S + 2)


def test_a_refused_comparison_head_whose_run_a_queued_job_move_reads_first_is_waited_for(
        repo, ready, fake, lander_pass, configure):
    """The pass that starts moving a job of `M`'s run records no read of it, so its
    newest recorded reading is still absent: the batch is not rebuilt all the same."""
    confirmation = a_confirmation_on(
        repo, ready, fake, lander_pass, partial(configure_with_move, configure), [
            {IN_SCOPED["test"]: retesting.PASSED}] * 3)
    head = confirmation.main
    fake.refuse_push = refuse_every_main_push
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(3 * batching.ABSENT_S)
    assert head_pushes(fake, head) == ["ci/main"]
    move_main(repo)
    fake.full_word = ci.PENDING
    fake.move_checks[head] = queue_ci.MoveCheck(
        (queue_ci.MoveJob("303", "mac tests", 1260.0),), 5, to_free=True)
    lander_pass(3 * batching.ABSENT_S + 1)
    assert fake.cancels == [("303",)]
    newest = [one for one in queue().head_runs
              if one.get("head") == head and one.get("kind") == batching.READ][-1]
    assert newest["reading"] == ci.ABSENT
    assert queue().batch(confirmation.id).why is None
    assert queue().running().id == confirmation.id
    assert not any(one.get("kind") == batching.GAVE_UP for one in queue().head_runs)


def test_the_newest_unread_head_a_retest_failed_at_is_pushed_after_one_look_at_each_batch(
        monkeypatch):
    looks: list[str] = []

    class Batch:
        def __init__(self, main: str, *runs: dict):
            self.main, self._runs = main, list(runs)

        @property
        def runs(self) -> list[dict]:
            looks.append(self.main)
            return self._runs

    def retest(head: str, verdict: str, state: str = "read") -> dict:
        return {"kind": batching.RETEST, "state": state, "head": head,
                "tests": [{"class": verdict}]}

    fails = retesting.FAILS_MAIN
    batches = [Batch("older", retest("older", fails)),
               *(Batch(f"plain-{n}") for n in range(50)),
               # The retest that failed at this head was recorded by another batch.
               Batch("wanted"), Batch("other", retest("wanted", fails)),
               Batch("passed", retest("passed", "passed")),
               Batch("running", retest("running", fails, state="started")),
               Batch("judged", retest("judged", fails))]
    record = SimpleNamespace(batches=batches,
                             main_at=lambda head: {} if head == "judged" else None)
    monkeypatch.setattr(queue_file, "read", lambda *_: record)
    monkeypatch.setattr(batching, "owed_heads", lambda _queue: [])
    monkeypatch.setattr(batching, "QueueGit",
                        lambda _root: SimpleNamespace(branch=lambda _target: None))
    said: list[tuple[str, bool]] = []
    lander = SimpleNamespace(
        ci=object(), repo="proj-a", env=None, root=None, target_name=lambda: "main",
        read_said=lambda _target, head, *, push=False: said.append((head, push)))
    lander.retest_failed_head = partial(batching._Pass.retest_failed_head, lander)

    batching._Pass.main_afterwards(lander)

    assert said == [("wanted", True)]
    assert sorted(looks) == sorted(one.main for one in batches)


def test_no_kept_event_changes_from_an_empty_queue_to_a_red_batch_that_waits_for_main(
        repo, ready, fake, lander_pass, configure):
    configure_retest(configure, repo)
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [{IN_SCOPED["test"]: retesting.PASSED}] * 3)

    def same() -> None:
        text = queue_file.queue_file("proj-a").read_text(encoding="utf-8")
        assert queue().events == [json.loads(line) for line in text.splitlines()]

    with queue_file.kept("proj-a"):
        lander_pass(0.0)
        ready()
        for now in (0.0, 0.0, batching.ABSENT_S, batching.ABSENT_S + 60):
            lander_pass(now)
            same()
        fake.full_word = ci.RED
        for now in (60, 120, 180, 240):
            lander_pass(batching.ABSENT_S + now)
            same()

    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested" for one in queue().batches[0].runs)
    assert [one["event"] for one in queue().mains] == [queue_file.RED]


@pytest.mark.parametrize("end, why", [
    ("time", "a run ran past its limit"),
    ("memory", "a run ended for memory"),
    ("signal", "a run ended by a signal"),
    ("could not start", "a run could not start"),
])
def test_a_run_end_falls_back_with_its_stable_reason(
        repo, ready, fake, lander_pass, configure, end, why):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [end])

    drive_red(lander_pass)

    retest = next(one for one in queue().batches[0].runs
                  if one.get("kind") == batching.RETEST)
    assert (retest["state"], retest["why"], retest["runs"][0]["ended"]) == (
        "fell back", why, end)


@pytest.mark.parametrize("plan", [
    {IN_SCOPED["test"]: retesting.PASSED},
    {IN_SCOPED["test"]: retesting.FAILED},
    "time",
    "could not start",
    "busy",
], ids=["passed", "failed", "time", "could-not-start", "busy"])
def test_each_report_place_is_fresh_for_a_run_and_gone_however_it_ends(
        repo, ready, fake, lander_pass, configure, tmp_path, monkeypatch, plan):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    temp = tmp_path / "system-temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    install_retest(fake, [plan] * 3)
    planned, seen = fake.retest, []

    def run(place, values, report, **kwargs):
        seen.append((report.parent.parent, list(report.parent.iterdir())))
        return planned(place, values, report, **kwargs)

    fake.retest = run

    drive_red(lander_pass)

    assert seen and all(one == (temp, []) for one in seen)
    assert list(temp.iterdir()) == []


def test_no_temp_place_for_the_report_falls_back_and_says_why(
        repo, ready, fake, lander_pass, configure, tmp_path, monkeypatch):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    calls = install_retest(fake, [])
    lander_pass(0.0)
    lander_pass(0.0)
    with monkeypatch.context() as gone:
        gone.setattr(tempfile, "tempdir", str(tmp_path / "gone"))
        lander_pass(batching.ABSENT_S)

    retest = next(one for one in queue().batches[0].runs
                  if one.get("kind") == batching.RETEST)
    assert retest["state"] == "fell back" and calls == []
    assert retest["why"].startswith("no temporary folder for the report: ")


def test_an_excuse_s_record_names_every_test_its_results_and_both_commits(
        repo, ready, fake, lander_pass, configure):
    """What a wrong excuse is found by later."""
    configure_retest(configure, repo)
    repo.commit("tests/test_b.py", "def test_two(): pass")
    main = repo.rev("main")
    ready()
    other = {"job": "scoped", "test": "tests/test_b.py::test_two"}
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED, other], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED, other["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.FAILED, other["test"]: retesting.FAILED},
    ])

    drive_red(lander_pass)

    batch = queue().batches[0]
    retest = next(one for one in batch.runs if one.get("kind") == batching.RETEST)
    assert (retest["head"], retest["candidate"], retest["verdict"]) == (
        main, batch.candidate, "excused")
    assert [(one["test"], one["main"], one["class"]) for one in retest["tests"]] == [
        (IN_SCOPED["test"], [retesting.FAILED, retesting.FAILED], retesting.FAILS_MAIN),
        (other["test"], [retesting.PASSED, retesting.FAILED], retesting.FLAKY_MAIN)]
    flaky = [one for one in queue().events if one.get("event") == queue_file.FLAKY]
    assert [(one["test"], one["batch"], one["head"], one["candidate"])
            for one in flaky] == [(other["test"], batch.id, retest["head"],
                                   batch.candidate)]


@pytest.mark.parametrize(("plan", "why"), [
    ({IN_SCOPED["test"]: retesting.SKIPPED}, "a test was skipped"),
    ({}, "no result for a test"),
])
def test_a_skipped_or_missing_result_falls_back(
        repo, ready, fake, lander_pass, configure, plan, why):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [plan])
    drive_red(lander_pass)
    retest = next(one for one in queue().batches[0].runs
                  if one.get("kind") == batching.RETEST)
    assert retest["why"] == why
    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested" for one in queue().batches[0].runs)


def test_an_unresolved_id_falls_back_to_the_full_run_path(
        repo, ready, fake, lander_pass, configure):
    configure_retest(configure, repo)
    ready()
    missing = {"job": "scoped", "test": "tests/test_missing.py::test_one"}
    fake.word, fake.failed, fake.full_word = ci.RED, [missing], ci.ABSENT

    drive_red(lander_pass)

    retest = next(one for one in queue().batches[0].runs
                  if one.get("kind") == batching.RETEST)
    assert retest["why"] == "an id resolves to no one path"
    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested" for one in queue().batches[0].runs)


def test_an_overlong_retest_argv_falls_back_to_the_full_run_path(
        repo, ready, fake, lander_pass, configure):
    long_word = "x" * retesting.ARGV_CHARS
    setting = RETEST_SETTING.replace("fake {tests}", f"fake {long_word} {{tests}}")
    configure_retest(configure, repo, setting)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT

    drive_red(lander_pass)

    retest = next(one for one in queue().batches[0].runs
                  if one.get("kind") == batching.RETEST)
    assert retest["why"] == "the ids are too long for one command line"
    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested" for one in queue().batches[0].runs)


def test_a_busy_check_line_falls_back_after_absent_s_and_never_retests_that_batch(
        repo, ready, fake, lander_pass, configure):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, ["busy", "busy"])
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    batch = queue().running()
    assert next(one for one in reversed(queue().events)
                if one.get("event") == queue_file.WAITING)["reason"].startswith(
                    "the check line, for the retest")

    lander_pass(2 * batching.ABSENT_S)

    retest = next(one for one in queue().batch(batch.id).runs
                  if one.get("kind") == batching.RETEST)
    assert retest["why"] == "the check line stayed busy"
    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested"
               for one in queue().batch(batch.id).runs)


def test_a_retest_waits_for_the_check_line_only_what_is_left_of_absent_s(
        repo, ready, fake, configure):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    clock = [0.0]
    calls = install_retest(fake, ["busy", "waited"], clock)

    def lander_pass(now: float) -> None:
        clock[0] = now
        batching.step("proj-a", candidate_ci=fake, comms=None, say=lambda _line: None,
                      clock=lambda: clock[0])

    drive_red(lander_pass)
    batch = queue().running()
    waiting = next(one for one in reversed(queue().events)
                   if one.get("event") == queue_file.WAITING)
    assert waiting["at_s"] == batching.ABSENT_S

    lander_pass(batching.ABSENT_S + 100)

    assert [one["wait_s"] for one in calls] == [batching.ABSENT_S, batching.ABSENT_S - 100]
    retest = next(one for one in queue().batch(batch.id).runs
                  if one.get("kind") == batching.RETEST)
    assert retest["why"] == "the check line stayed busy"
    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested"
               for one in queue().batch(batch.id).runs)


def test_a_first_wait_that_runs_out_falls_back_in_that_pass_dated_from_its_start(
        repo, ready, fake, configure):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    clock = [0.0]
    calls = install_retest(fake, ["waited"], clock)

    def lander_pass(now: float) -> None:
        clock[0] = now
        batching.step("proj-a", candidate_ci=fake, comms=None, say=lambda _line: None,
                      clock=lambda: clock[0])

    drive_red(lander_pass)

    assert [one["wait_s"] for one in calls] == [batching.ABSENT_S]
    batch = queue().batches[0]
    retest = next(one for one in batch.runs if one.get("kind") == batching.RETEST)
    assert retest["why"] == "the check line stayed busy"
    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested" for one in batch.runs)


@pytest.mark.parametrize("steps, wait_s, why", [
    ([(250, 5), (250, 5), (250, 5)], [600, 350, 100], "the check line stayed busy"),
    ([(0, 650), (0, 650)], [600, 550], "the retest held the pass for 20 minutes"),
    ([(0, 1100), (200, 5)], [600, 100], "the retest held the pass for 20 minutes"),
    ([(600, 650)], [600], "the retest held the pass for 20 minutes"),
    ([(600, 5), (0, 5), (1, 5)], [600, 0, 0], "the check line stayed busy"),
], ids=["waits-add-up", "no-run-after-20", "a-wait-ends-at-20", "both", "waits-used-up"])
def test_a_retest_has_one_limit_for_all_its_waits_and_one_for_the_pass(
        repo, ready, fake, configure, steps, wait_s, why):
    """Each step is how long one run waits for its place, then how long it runs."""
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    clock = [0.0]
    calls = install_retest(fake, [{IN_SCOPED["test"]: retesting.PASSED}] * len(steps))
    planned, left = fake.retest, list(steps)

    def run(place, values, report, *, wait_s):
        waits, runs = left.pop(0)
        if waits > wait_s:
            clock[0] += wait_s
            calls.append({"wait_s": wait_s})
            raise check_line.NotFree("the check line is held", timed_out=True)
        done = planned(place, values, report, wait_s=wait_s)
        clock[0] += waits + runs
        return dataclasses.replace(done, duration_s=float(runs))

    fake.retest = run

    def lander_pass(now: float) -> None:
        clock[0] = now
        batching.step("proj-a", candidate_ci=fake, comms=None, say=lambda _line: None,
                      clock=lambda: clock[0])

    drive_red(lander_pass)

    assert [one["wait_s"] for one in calls] == wait_s and left == []
    retest = next(one for one in queue().batches[0].runs
                  if one.get("kind") == batching.RETEST)
    assert (retest["state"], retest["why"]) == ("fell back", why)
    assert any(one.get("kind") == batching.COMPARISON
               and one.get("state") == "requested" for one in queue().batches[0].runs)


def test_two_jobs_for_one_test_write_one_flaky_excuse(
        repo, ready, fake, lander_pass, configure):
    setting = RETEST_SETTING.replace('jobs = ["scoped"]', 'jobs = ["*"]')
    configure_retest(configure, repo, setting)
    ready()
    linux = {**IN_SCOPED, "job": "linux"}
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED, linux], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.PASSED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    drive_red(lander_pass)

    flaky = [one for one in queue().events if one.get("event") == queue_file.FLAKY]
    assert len(flaky) == 1
    assert flaky[0]["key"] == "tests/test_a.py::test_one"
    assert flaky[0]["jobs"] == ["scoped", "linux"]


def test_a_resumed_lander_does_not_write_the_flaky_excuse_again(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    def stop_lander(*_args, **_kwargs):
        raise RuntimeError("lander stopped")

    with monkeypatch.context() as stopped:
        stopped.setattr(batching._Pass, "land", stop_lander)  # noqa: SLF001
        with pytest.raises(RuntimeError, match="lander stopped"):
            drive_red(lander_pass)

    lander_pass(2 * batching.ABSENT_S)

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    flaky = [one for one in queue().events if one.get("event") == queue_file.FLAKY]
    assert len(flaky) == 1


def test_without_a_retest_table_the_red_path_writes_and_prints_no_flake(
        repo, ready, fake, lander_pass):
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT

    drive_red(lander_pass)

    assert not any(one.get("event") == queue_file.FLAKY for one in queue().events)
    assert not any(line.startswith("flaky at main:") for line in
                   queue_view.lines(queue(), lander_runs=False,
                                    now_s=2 * batching.ABSENT_S))


def test_the_second_flaky_excuse_lists_the_test_and_prints_and_tells_it_at_landing(
        repo, ready, fake, lander_pass, configure):
    main = configure_retest(configure, repo)
    ready()
    key = "tests/test_a.py::test_one"
    queue_file.append("proj-a", {"event": queue_file.FLAKY, "at": log.stamp(0),
                                  "key": key, "test": IN_SCOPED["test"],
                                  "path": "tests/test_a.py", "jobs": ["scoped"],
                                  "batch": "older", "head": main,
                                  "candidate": "c" * 40, "count": 1})
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    drive_red(lander_pass, now=24 * 60 * 60)

    flaky = [one for one in queue().events if one.get("event") == queue_file.FLAKY]
    assert [(one["count"], bool(one.get("listed"))) for one in flaky] == [
        (1, False), (2, True)]
    assert any(key in str(one.get("text")) and "next flake-fix round" in
               str(one.get("text")) for one in queue().told)
    assert any(line.startswith(f"flaky at main: {key}, excused 2 times")
               for line in queue_view.lines(queue(), lander_runs=False,
                                            now_s=24 * 60 * 60 + batching.ABSENT_S))
    lander_pass(24 * 60 * 60 + 2 * batching.ABSENT_S)
    assert len([one for one in queue().told if one.get("about") == "flake"]) == 1


def test_a_third_flaky_excuse_does_not_list_or_tell_the_test_again(
        repo, ready, fake, lander_pass, configure):
    main = configure_retest(configure, repo)
    ready()
    key = "tests/test_a.py::test_one"
    for day, batch, count, listed in ((0, "older-1", 1, False),
                                       (1, "older-2", 2, True)):
        queue_file.append("proj-a", {
            "event": queue_file.FLAKY, "at": log.stamp(day * 24 * 60 * 60),
            "key": key, "test": IN_SCOPED["test"], "path": "tests/test_a.py",
            "jobs": ["scoped"], "batch": batch, "head": main,
            "candidate": "c" * 40, "count": count,
            **({"listed": True} if listed else {})})
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [
        {IN_SCOPED["test"]: retesting.FAILED},
        {IN_SCOPED["test"]: retesting.PASSED},
    ])

    drive_red(lander_pass, now=2 * 24 * 60 * 60)

    flaky = [one for one in queue().events if one.get("event") == queue_file.FLAKY]
    assert flaky[-1]["count"] == 3 and "listed" not in flaky[-1]
    assert sum(bool(one.get("listed")) for one in flaky) == 1
    assert not any(one.get("about") == "flake" for one in queue().told)
