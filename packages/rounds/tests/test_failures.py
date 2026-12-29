"""A red run's failures: the tests a failed job's log names, the target's own among a
candidate's, and `QueueCi.failures` reading them with gh."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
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


# -- each failed job's own log -------------------------------------------------------------

GH_LOGS = """
import json, sys
from pathlib import Path
here = Path(DATA)
args = sys.argv[1:]
with open(here / "calls.jsonl", "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\\n")
answers = json.loads((here / "answers.json").read_text(encoding="utf-8"))
if "--log-failed" in args:
    key = "run"
elif args[-1].endswith("/logs"):
    key = args[-1].split("/")[-2]
else:
    key = "page"
answer = answers.get(key, {"err": "gh: Not Found (HTTP 404)", "code": 1})
sys.stdout.write(answer.get("out", ""))
sys.stderr.write(answer.get("err", ""))
raise SystemExit(answer.get("code", 0))
"""


def a_failed(name: str, job_id: int | None, conclusion: str = "failure") -> dict:
    found = {"name": name, "status": "completed", "conclusion": conclusion}
    return found if job_id is None else {**found, "id": job_id}


class GhLogs:
    """A stand-in gh first on PATH: the built-in read of a run's jobs prints `jobs` as one
    page, the read of a job's log by id prints `logs[<id>]` (a 404 for an id it lacks),
    and `gh run view --log-failed` prints `run_log`; each argv is recorded."""

    def __init__(self, tmp_path: Path, monkeypatch, jobs, logs=None, run_log=""):
        self.data = tmp_path / "gh-data"
        self.data.mkdir()
        answers = {"page": {"out": json.dumps({"jobs": jobs})}, "run": {"out": run_log}}
        for key, log in (logs or {}).items():
            answers[str(key)] = log if isinstance(log, dict) else {"out": log}
        (self.data / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
        bin_dir = tmp_path / "gh-bin"
        bin_dir.mkdir()
        console_script(bin_dir, "gh", GH_LOGS.replace("DATA", repr(str(self.data))))
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{Path(sys.executable).parent}")

    def calls(self) -> list[list[str]]:
        path = self.data / "calls.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def log_calls(self) -> list[list[str]]:
        return [call for call in self.calls()
                if call[-1].endswith("/logs") or "--log-failed" in call]


def a_queue(tmp_path: Path, repo: str = "owner/name") -> queue_ci.QueueCi:
    found = ci.Declared(workflows=(ci.Workflow("ci.yml"),), local=None,
                        local_timeout_s=None, remote="origin",
                        status=(*ci.STATUS, "--repo", repo), ids=ci.IDS,
                        status_timeout_s=10)
    return queue_ci.QueueCi(found, local_log=tmp_path / "local.log")


def failures_of(queue: queue_ci.QueueCi, tmp_path: Path) -> list[dict]:
    read = queue_ci.Read(ci.RED, ("7",), ({"path": "ci.yml", "reading": ci.RED},))
    return queue.failures(tmp_path, "a" * 40, read)


def job_log(*lines: str) -> str:
    """A job's raw log: each line after a time stamp, every step's lines in one."""
    return "".join(f"2026-12-22T10:00:{index:02d}.1234567Z {line}\n"
                   for index, line in enumerate(lines))


def test_the_red_jobs_of_a_run_carry_their_link_their_tests_and_their_error_lines(
        tmp_path, monkeypatch):
    linux = {**a_failed("linux", 11), "html_url": "https://ci.example/job/11"}
    gh = GhLogs(tmp_path, monkeypatch,
                [linux, a_failed("lint", 13, "success"), a_failed("web", 12, "timed_out"),
                 a_failed("docs", None), a_failed("mac", 14)],
                {11: job_log("[gw1] FAILED tests/test_a.py::test_one",
                             "\x1b[31mFAILED\x1b[0m tests/test_a.py::test_one - "
                             "AssertionError: boom",
                             "FAILED tests/test_a.py::test_one - a later line",
                             "FAILED tests/test_a.py::test_two[x]"),
                 12: job_log("no test named"),
                 14: {"err": "gh: Server Error (HTTP 502)", "code": 1}})
    read = queue_ci.Read(ci.RED, ("7",), ({"path": "ci.yml", "reading": ci.RED},))

    got = a_queue(tmp_path).red_jobs(tmp_path, "a" * 40, read)

    assert got == [
        {"job": "linux", "run": "7", "url": "https://ci.example/job/11",
         "conclusion": "failure",
         "tests": [{"test": "tests/test_a.py::test_one", "error": "AssertionError: boom"},
                   {"test": "tests/test_a.py::test_two[x]", "error": ""}]},
        {"job": "web", "run": "7", "url": None, "conclusion": "timed_out", "tests": []},
        {"job": "docs", "run": "7", "url": None, "conclusion": "failure", "tests": [],
         "unread": "the job has no id to read its log by"},
        {"job": "mac", "run": "7", "url": None, "conclusion": "failure", "tests": [],
         "unread": "the read of its log exited 1: gh: Server Error (HTTP 502)"}]
    assert [call[-1].rsplit("/", 2)[-2] for call in gh.log_calls()] == ["11", "12", "14"]


def test_two_failed_jobs_and_a_green_one_read_exactly_the_two_logs_by_id(
        tmp_path, monkeypatch):
    gh = GhLogs(tmp_path, monkeypatch,
                [a_failed("linux", 11), a_failed("lint", 13, "success"), a_failed("web", 12)],
                {11: job_log("##[group]Run uv sync", "Resolved 80 packages",
                             "\x1b[31mFAILED\x1b[0m tests/test_a.py::test_one - boom",
                             "FAILED tests/test_a.py::test_one - boom"),
                 12: job_log("[gw1] FAILED tests/test_b.py::test_two[x]")})

    got = failures_of(a_queue(tmp_path), tmp_path)

    assert got == [{"job": "linux", "test": "tests/test_a.py::test_one"},
                   {"job": "web", "test": "tests/test_b.py::test_two[x]"}]
    assert gh.log_calls() == [
        ["api", "--allow-escape-sequences", f"repos/owner/name/actions/jobs/{job}/logs"]
        for job in (11, 12)]


def test_the_logs_are_read_from_the_settings_host(tmp_path, monkeypatch):
    gh = GhLogs(tmp_path, monkeypatch, [a_failed("linux", 11)],
                {11: job_log("FAILED tests/test_a.py::test_one")})

    got = failures_of(a_queue(tmp_path, "git.example/owner/name"), tmp_path)

    assert got == [{"job": "linux", "test": "tests/test_a.py::test_one"}]
    assert gh.log_calls() == [["api", "--hostname", "git.example", "--allow-escape-sequences",
                               "repos/owner/name/actions/jobs/11/logs"]]


def test_a_run_with_a_failed_job_without_an_id_reads_the_run_s_failed_log(
        tmp_path, monkeypatch):
    gh = GhLogs(tmp_path, monkeypatch, [a_failed("linux", 11), a_failed("web", None)],
                {11: job_log("FAILED tests/test_a.py::test_one")},
                run_log="web\tTest\t2026-12-22T10:00:00Z FAILED tests/test_b.py::test_two\n")

    got = failures_of(a_queue(tmp_path), tmp_path)

    assert got == [{"job": "linux", "test": None},
                   {"job": "web", "test": "tests/test_b.py::test_two"}]
    assert gh.log_calls() == [["run", "view", "7", "--log-failed", "--repo", "owner/name"]]


def test_two_failed_jobs_of_one_name_read_as_the_run_s_failed_log_reads_them(
        tmp_path, monkeypatch):
    lines = {11: "FAILED tests/test_a.py::test_one", 12: "FAILED tests/test_b.py::test_two"}
    GhLogs(tmp_path, monkeypatch, [a_failed("linux", 11), a_failed("linux", 12)],
           {job: job_log(line) for job, line in lines.items()})
    run_log = "".join(f"linux\tTest\t{job_log(line)}" for line in lines.values())

    got = failures_of(a_queue(tmp_path), tmp_path)

    assert got == failures.of_run(["linux", "linux"], failures.tests_of_log(run_log))
    assert {one["test"] for one in got} == {"tests/test_a.py::test_one",
                                            "tests/test_b.py::test_two"}


def test_a_log_that_names_no_test_gives_the_job_alone(tmp_path, monkeypatch):
    GhLogs(tmp_path, monkeypatch, [a_failed("linux", 11)],
           {11: job_log("error: the lock file is out of date", "##[error]exit code 2")})

    assert failures_of(a_queue(tmp_path), tmp_path) == [{"job": "linux", "test": None}]


def test_a_server_error_on_one_log_is_a_failed_read_that_names_it(tmp_path, monkeypatch):
    GhLogs(tmp_path, monkeypatch, [a_failed("linux", 11), a_failed("web", 12)],
           {11: job_log("FAILED tests/test_a.py::test_one"),
            12: {"err": "gh: HTTP 502: Bad Gateway (https://api.github.com/...)", "code": 1}})

    with pytest.raises(ci.ReadFailed) as caught:
        failures_of(a_queue(tmp_path), tmp_path)

    assert not isinstance(caught.value, queue_ci.RanOut)
    assert caught.value.is_server_error
    assert caught.value.command[-1] == "repos/owner/name/actions/jobs/12/logs"


@pytest.mark.parametrize(("conclusion", "read"), [("startup_failure", True),
                                                  ("failure", False)])
def test_a_log_the_host_lacks_is_no_test_named_only_for_a_startup_failure(
        tmp_path, monkeypatch, conclusion, read):
    GhLogs(tmp_path, monkeypatch, [a_failed("linux", 11, conclusion)])

    if read:
        assert failures_of(a_queue(tmp_path), tmp_path) == [{"job": "linux", "test": None}]
        return
    with pytest.raises(ci.ReadFailed) as caught:
        failures_of(a_queue(tmp_path), tmp_path)
    assert caught.value.why == "exited 1: gh: Not Found (HTTP 404)"
    assert not caught.value.is_server_error
    assert caught.value.command[-1] == "repos/owner/name/actions/jobs/11/logs"


def test_a_log_that_gives_no_answer_runs_out(tmp_path, monkeypatch):
    monkeypatch.setattr(queue_ci, "_said", lambda argv, **_kwargs: queue_ci.Said(
        1, "gave no answer", ran_out=True))

    with pytest.raises(queue_ci.RanOut) as caught:
        queue_ci.failed_tests(a_queue(tmp_path).found, "7", [a_failed("linux", None) | {
            "databaseId": 11}], cwd=tmp_path, timeout_s=60)

    assert isinstance(caught.value, ci.ReadFailed)
    assert caught.value.command[-1] == "repos/owner/name/actions/jobs/11/logs"


def test_a_run_s_logs_share_one_bound(tmp_path, monkeypatch):
    now = [1000.0]
    bounds: list[float] = []

    def said(argv, *, cwd, timeout_s):
        bounds.append(timeout_s)
        now[0] += 40
        return queue_ci.Said(0, job_log("FAILED tests/test_a.py::test_one"))

    monkeypatch.setattr(queue_ci, "_said", said)
    jobs = [{**a_failed(f"job {job}", None), "databaseId": job} for job in range(4)]

    with pytest.raises(queue_ci.RanOut) as caught:
        queue_ci.failed_tests(a_queue(tmp_path).found, "7", jobs, cwd=tmp_path,
                              timeout_s=100, clock=lambda: now[0])

    assert bounds == [100, 60, 20]
    assert caught.value.command[-1] == "repos/owner/name/actions/jobs/3/logs"
