"""A red run's failures: the tests a failed job's log names, the target's own among a
candidate's, and `QueueCi.failures` reading them with gh."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from moxi_dev.testing import console_script
from moxi_rounds import ci, failures, queue_ci

SCOPED_ONE = {"job": "scoped", "test": "tests/test_a.py::test_one"}


def test_a_log_names_each_jobs_failed_tests_once_without_colour():
    text = "\n".join([
        "linux\tRun tests\t2026-11-22T10:00:00Z FAILED tests/test_a.py::test_one - boom",
        "linux\tRun tests\t2026-11-22T10:00:01Z [gw0] \x1b[31mFAILED\x1b[0m "
        "tests/test_a.py::test_one",
        "linux\tRun tests\t2026-11-22T10:00:02Z FAILED tests/test_b.py::test_two[x]",
        "firefox\tRun\t2026-11-22T10:00:03Z Error: the browser closed",
        "a line with no tabs FAILED tests/test_c.py::test_three",
    ])
    assert failures.tests_of_log(text) == {
        "linux": ["tests/test_a.py::test_one", "tests/test_b.py::test_two[x]"]}


def test_a_runs_failures_are_its_tests_or_the_job_alone():
    jobs = [{"name": "linux", "status": "completed", "conclusion": "failure"},
            {"name": "firefox", "status": "completed", "conclusion": "timed_out"},
            {"name": "macos", "status": "completed", "conclusion": "cancelled"},
            {"name": "lint", "status": "completed", "conclusion": "success"}]
    failed = failures.failed_jobs(jobs)
    assert failed == ["linux", "firefox"]
    assert failures.failed_jobs(jobs, ["firefox"]) == ["firefox"]
    assert failures.of_run(failed, {"linux": ["t::a", "t::b"]}) == [
        {"job": "linux", "test": "t::a"}, {"job": "linux", "test": "t::b"},
        {"job": "firefox", "test": None}]


def test_the_targets_own_are_compared_by_test_across_jobs_and_by_job_alone():
    target = [{"job": "linux", "test": "tests/test_a.py::test_one"},
              {"job": "firefox", "test": None}]
    candidate = [SCOPED_ONE, {"job": "scoped", "test": "tests/test_a.py::test_new"},
                 {"job": "firefox", "test": None},
                 {"job": "firefox", "test": "tests/test_page.py::test_x"},
                 {"job": "local", "test": None}]
    # A job of the target's that failed with no test named excuses no test of the
    # candidate's, in that job or any other.
    assert failures.new(candidate, target) == [
        {"job": "scoped", "test": "tests/test_a.py::test_new"},
        {"job": "firefox", "test": "tests/test_page.py::test_x"},
        {"job": "local", "test": None}]


#: A whole-tree failure in the candidate's scoped job, which stands for main's linux.
SCOPED_WHOLE = {"job": "scoped", "test": None, "stands_for": "linux"}


def test_a_runs_failures_hold_the_job_their_job_stands_for():
    assert failures.of_run(["scoped", "web"], {"scoped": ["t::a"]},
                           {"scoped": "linux"}) == [
        {"job": "scoped", "test": "t::a", "stands_for": "linux"},
        {"job": "web", "test": None}]


def test_a_package_job_stands_for_the_job_its_pattern_names():
    table = {"scoped-tree": "linux", "scoped (*)": "linux"}
    found = failures.of_run(["scoped (rounds)", "scoped-tree", "web"], {}, table)
    assert found == [{"job": "scoped (rounds)", "test": None, "stands_for": "linux"},
                     {"job": "scoped-tree", "test": None, "stands_for": "linux"},
                     {"job": "web", "test": None}]
    # So a package job that fails whole is main's own where main's linux failed whole.
    assert failures.new(found[:1], [{"job": "linux", "test": None}]) == []


def test_an_exact_stands_for_key_wins_over_a_pattern():
    table = {"scoped (*)": "linux", "scoped (rounds)": "rounds-linux"}
    assert failures.of_run(["scoped (rounds)", "scoped (comms)"], {"scoped (rounds)":
                                                                    ["t::a"]}, table) == [
        {"job": "scoped (rounds)", "test": "t::a", "stands_for": "rounds-linux"},
        {"job": "scoped (comms)", "test": None, "stands_for": "linux"}]


def test_a_whole_tree_failure_is_mains_own_only_where_the_stood_for_job_names_no_test():
    assert failures.new([SCOPED_WHOLE], [{"job": "linux", "test": None}]) == []
    # main's linux red on a test, or green, or red under the candidate's own job name:
    # the candidate's whole-tree failure is its own.
    for target in ([{"job": "linux", "test": "t::a"}], [],
                   [{"job": "scoped", "test": None}]):
        assert failures.new([SCOPED_WHOLE], target) == [SCOPED_WHOLE]


def test_a_failed_test_is_the_targets_own_only_where_the_target_fails_that_test():
    failed = {"job": "scoped", "test": "t::x", "stands_for": "linux"}
    assert failures.new([failed], [{"job": "linux", "test": "t::x"}]) == []
    assert failures.new([failed], [{"job": "web", "test": "t::x"}]) == []
    assert failures.new([failed], [{"job": "linux", "test": "t::y"},
                                   {"job": "scoped", "test": None}]) == [failed]


def test_main_red_on_a_whole_tree_step_in_linux_blames_a_new_test_in_scoped():
    failed = {"job": "scoped", "test": "t::new", "stands_for": "linux"}
    assert failures.new([failed, SCOPED_WHOLE], [{"job": "linux", "test": None}]) == [
        failed]


def test_with_no_stands_for_a_job_is_compared_by_its_own_name():
    scoped = {"job": "scoped", "test": None}
    assert failures.new([scoped], [{"job": "linux", "test": None}]) == [scoped]
    assert failures.new([scoped], [{"job": "scoped", "test": None}]) == []


def test_said_names_each_failure_by_job_and_test():
    assert failures.said([SCOPED_ONE, {"job": "local", "test": None}]) == (
        "scoped: tests/test_a.py::test_one, local")


def test_test_paths_resolve_directly_by_suffix_and_by_a_recorded_matrix_unit():
    tracked = ["one/tests/test_same.py", "two/tests/test_same.py",
               "src/tests/test_unique.py"]
    unique = {"job": "tests", "test": "tests/test_unique.py::test_it"}
    matrix = {"job": "tests (two)", "test": "tests/test_same.py::test_it"}
    workflows = [{"picked": ["two"], "jobs": [
        {"name": "tests (two)", "matrix": "tests (*)", "reading": ci.RED}]}]
    assert failures.resolved_path(unique, tracked, [])[0] == "src/tests/test_unique.py"
    assert failures.resolved_path(matrix, tracked, workflows)[0] == (
        "two/tests/test_same.py")


def test_ambiguous_missing_and_testless_failures_resolve_to_no_path():
    tracked = ["one/tests/test_same.py", "two/tests/test_same.py"]
    for failure in ({"job": "words say two", "test": "tests/test_same.py::test_it"},
                    {"job": "tests", "test": "tests/missing.py::test_it"},
                    {"job": "tests", "test": None}):
        assert failures.resolved_path(failure, tracked, [])[0] is None


def test_exact_path_evidence_wins_over_reach_and_no_layout_is_assumed():
    failed = {"job": "odd", "test": "checks/spec.py::test_it"}
    members = [
        {"key": ["p/one", "B1"], "paths": ["unit-z/checks/spec.py"],
         "reach": ["unit-y"]},
        {"key": ["p/two", "B1"], "paths": [], "reach": ["unit-z"]},
    ]
    found = failures.evidence([failed], ["unit-z/checks/spec.py"],
                              [{"picked": ["unit-z"]}], members)
    assert (found["rank"], found["suspect"]) == ("unique", ["p/one", "B1"])


def test_reach_can_name_several_and_a_project_without_a_pick_job_names_none():
    failed = {"job": "scoped", "test": "unit-z/checks/spec.py::test_it"}
    members = [
        {"key": ["p/one", "B1"], "paths": [], "reach": ["unit-z"]},
        {"key": ["p/two", "B1"], "paths": [], "reach": ["unit-z"]},
    ]
    tracked = ["unit-z/checks/spec.py"]
    several = failures.evidence([failed], tracked, [{"picked": ["unit-z"]}], members)
    none = failures.evidence([failed], tracked, [], members)
    assert several["rank"] == "several"
    assert none["rank"] == "none"


def test_comparison_distinguishes_new_target_own_and_a_job_not_reached():
    own = {"job": "scoped", "test": "tests/own.py::test_it", "stands_for": "linux"}
    new = {"job": "scoped", "test": "tests/new.py::test_it", "stands_for": "linux"}
    missed = {"job": "web", "test": "tests/web.py::test_it"}
    target = {"event": "red", "workflows": [{"jobs": [
        {"name": "linux", "reading": "red"},
        {"name": "web", "reading": "cancelled"}]}]}
    compared = failures.comparison([own, new, missed], target,
                                   [{"job": "linux", "test": own["test"]}])
    assert [one["result"] for one in compared] == [
        "target-own", "new", "not compared"]


def test_queue_ci_reads_failures_from_the_jobs_and_the_failed_log(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    page = {"jobs": [
        {"name": "scoped", "status": "completed", "conclusion": "failure"},
        {"name": "lint", "status": "completed", "conclusion": "success"},
    ]}
    log = "scoped\tTest\t2026-11-22T10:00:00Z FAILED tests/test_a.py::test_one - boom\n"
    console_script(bin_dir, "gh", "import sys\n"
                   f"if '--log-failed' in sys.argv: print({log!r})\n"
                   f"else: print({json.dumps(json.dumps(page))})\n")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{Path(sys.executable).parent}")
    found = ci.Declared(workflows=(ci.Workflow("ci.yml"),), local=None,
                        local_timeout_s=None, remote="origin", status=ci.STATUS,
                        ids=ci.IDS, status_timeout_s=10)
    read = queue_ci.Read(ci.RED, ("7",), ({"path": "ci.yml", "reading": ci.RED},))
    got = queue_ci.QueueCi(found, local_log=tmp_path / "local.log").failures(
        tmp_path, "a" * 40, read)
    assert got == [SCOPED_ONE]


def test_queue_ci_gives_cancel_rerun_and_failed_log_the_settings_repo(tmp_path,
                                                                      monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.jsonl"
    page = {"jobs": [
        {"name": "linux", "status": "completed", "conclusion": "failure"},
    ]}
    console_script(bin_dir, "gh", "import json, sys\n"
                   f"open({str(calls)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
                   f"if '--log-failed' in sys.argv: print('')\n"
                   f"elif 'rerun' not in sys.argv: print({json.dumps(json.dumps(page))})\n")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{Path(sys.executable).parent}")
    found = ci.Declared(workflows=(ci.Workflow("ci.yml"),), local=None,
                        local_timeout_s=None, remote="origin",
                        status=(*ci.STATUS, "--repo", "owner/name"), ids=ci.IDS,
                        status_timeout_s=10)
    queue = queue_ci.QueueCi(found, local_log=tmp_path / "local.log")
    assert queue.cancel(tmp_path, ["8"]).code == 0
    assert queue.rerun(tmp_path, ["7"], failed=True).code == 0
    assert queue.rerun_job(tmp_path, "7", "70").code == 0
    queue.failures(tmp_path, "a" * 40,
                   queue_ci.Read(ci.RED, ("7",), ({"path": "ci.yml", "reading": ci.RED},)))
    ran = [json.loads(line) for line in calls.read_text().splitlines()]
    cancel = next(one for one in ran if "cancel" in one)
    rerun = next(one for one in ran if "rerun" in one and "--failed" in one)
    rerun_job = next(one for one in ran if "rerun" in one and "--job" in one)
    failed_log = next(one for one in ran if "--log-failed" in one)
    assert cancel[:3] == ["run", "cancel", "8"]
    assert rerun_job[:6] == ["run", "rerun", "7", "--job", "70", "--repo"]
    for argv in (cancel, rerun, rerun_job, failed_log):
        assert argv[-2:] == ["--repo", "owner/name"], argv
    assert queue_ci.gh_repo(found) == ("--repo", "owner/name")


def test_queue_ci_gives_each_failure_the_job_it_stands_for(tmp_path, monkeypatch):
    jobs = [{"name": "scoped", "status": "completed", "conclusion": "failure"},
            {"name": "web (ubuntu-latest)", "status": "completed", "conclusion": "failure"}]
    log = "scoped\tTest\t2026-11-22T10:00:00Z FAILED tests/test_a.py::test_one - boom\n"
    monkeypatch.setattr(ci, "run_jobs", lambda *args, **kwargs: ((), jobs))
    monkeypatch.setattr(queue_ci, "_said", lambda *args, **kwargs: queue_ci.Said(0, log))
    found = ci.Declared(workflows=(ci.Workflow("queue.yml"),), local=None,
                        local_timeout_s=None, remote="origin", status=ci.STATUS,
                        ids=ci.IDS, status_timeout_s=10)
    read = queue_ci.Read(ci.RED, ("7",), ({"path": "queue.yml", "reading": ci.RED,
                                           "stands_for": {"scoped": "linux"}},))
    got = queue_ci.QueueCi(found, local_log=tmp_path / "local.log").failures(
        tmp_path, "a" * 40, read)
    assert got == [{**SCOPED_ONE, "stands_for": "linux"},
                   {"job": "web (ubuntu-latest)", "test": None}]


def test_queue_ci_reads_latest_jobs_with_their_run_and_database_ids(
        tmp_path, monkeypatch):
    jobs = [{"name": "linux", "status": "completed", "conclusion": "failure",
             "databaseId": 70, "startedAt": "2026-12-11T01:00:00Z",
             "url": "https://ci.example/jobs/70"}]
    monkeypatch.setattr(ci, "run_jobs", lambda *args, **kwargs: (("jobs",), jobs))
    found = ci.Declared(workflows=(), local=None, local_timeout_s=None,
                        remote="origin", status=ci.STATUS, ids=ci.IDS,
                        status_timeout_s=10)

    got = queue_ci.QueueCi(found, local_log=tmp_path / "local.log").latest_jobs(
        tmp_path, "a" * 40, ["7"])

    assert got == [{"conclusion": "failure", "job": "70", "name": "linux",
                    "run": "7", "started_at": "2026-12-11T01:00:00Z",
                    "status": "completed"}]


# -- halving ------------------------------------------------------------------------------

def test_halves_keep_order_with_the_first_half_the_larger():
    assert failures.halves(["a", "b"]) == (["a"], ["b"])
    assert failures.halves(["a", "b", "c"]) == (["a", "b"], ["c"])
    members = [f"m{index}" for index in range(18)]
    assert failures.halves(members) == (members[:9], members[9:])


def test_a_split_with_no_member_implicated_or_every_member_is_the_halves():
    for size in (2, 3, 18):
        members = [[f"r{index}", "B1"] for index in range(size)]
        assert failures.split(members, []) == failures.halves(members)
        assert failures.split(members, members) == failures.halves(members)


def test_a_split_deals_twelve_suspects_of_eighteen_six_to_each_half_of_nine():
    members = [[f"r{index}", "B1"] for index in range(18)]
    implicated = [one for index, one in enumerate(members) if index % 3 != 2]
    first, second = failures.split(members, implicated)
    assert (len(first), len(second)) == (9, 9)
    assert [sum(one in implicated for one in half) for half in (first, second)] == [6, 6]
    for half in (first, second):
        assert half == [one for one in members if one in half]
    assert sorted(first + second) == sorted(members)


def test_every_split_keeps_order_and_sizes_within_one_and_no_half_empty():
    for size in range(2, 12):
        members = [[f"r{index}", "B1"] for index in range(size)]
        for named in range(size + 1):
            for implicated in (members[:named], members[size - named:]):
                first, second = failures.split(members, implicated)
                assert first and second and abs(len(first) - len(second)) <= 1
                assert sorted(first + second) == sorted(members)
                for half in (first, second):
                    assert half == [one for one in members if one in half]


def test_the_implicated_members_are_every_failures_candidates_in_first_named_order():
    record = {"rank": "several", "failures": [
        {"candidates": [["b", "B1"], ["a", "B1"]]}, {"candidates": []},
        {"candidates": [["a", "B1"], ["c", "B2"]]}]}
    assert failures.implicated(record) == [["b", "B1"], ["a", "B1"], ["c", "B2"]]
    assert failures.implicated({"rank": "none", "failures": []}) == []
