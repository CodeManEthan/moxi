"""A red queue batch judged by focused runs of its failing pytest ids at main and the
candidate, including reuse, fallbacks, flake records and source groups."""

from __future__ import annotations

import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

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


def install_retest(fake, plans: list[dict | str]) -> list[dict]:
    """Give ``fake`` a retest method whose calls consume JUnit or end plans."""
    calls: list[dict] = []

    def run(place: Path, values: dict, report: Path) -> queue_ci.RetestRun:
        commit = subprocess.run(
            ["git", "-C", str(place), "rev-parse", "HEAD"], capture_output=True,
            text=True, check=True).stdout.strip()
        plan = plans.pop(0)
        calls.append({"commit": commit, **values})
        argv = ("fake", *(str(one) for one in values["tests"]), f"--xml={report}")
        if isinstance(plan, str):
            if plan == "busy":
                raise check_line.NotFree("the check line is held")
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
    main = configure_retest(configure, repo)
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


def test_a_skipped_or_missing_result_falls_back(
        repo, ready, fake, lander_pass, configure):
    configure_retest(configure, repo)
    ready()
    fake.word, fake.failed, fake.full_word = ci.RED, [IN_SCOPED], ci.ABSENT
    install_retest(fake, [{IN_SCOPED["test"]: retesting.SKIPPED}])
    drive_red(lander_pass)
    assert next(one for one in queue().batches[0].runs
                if one.get("kind") == batching.RETEST)["why"] == "a test was skipped"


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
