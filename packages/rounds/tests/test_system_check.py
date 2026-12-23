"""The read of a stage's target systems: the `ci.systems` and `ci.systems_reference`
settings, the proof ref's push line, the choice of the proof run and the reference run,
each system's reading, the build's own failures and the excused ones, the record, the
check gate and join's gate 3 under every `check_by`, and the refusals at commission and
at the design's fold."""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path

import pytest
from moxi.config import ConfigError
from moxi_dev.testing import console_script
from test_check_in_cloud import lane_push, session_push
from test_ci import Stub, bare_remote
from test_queue_join import no_lander_process, repo, verify  # noqa: F401 -- fixtures

from moxi_rounds import (checking, ci, commission_block, commissioning, freezing, joining,
                         log, numbers, opening, settings, steps, system_check)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, BadBlock, Refused

ROUND = "proj-a/a-round"
PY = sys.executable
FLOW = ".github/workflows/ci.yml"
BUILD = ".github/workflows/check.yml"
WORKFLOW = 11
SYSTEMS = {"macos": ["test (macos-latest, *)", "mac-only"],
           "windows": ["test (windows-latest, *)"]}
TEST_X = "packages/a/tests/test_a.py::test_x"

JOBS = """
import json, sys
from pathlib import Path
path = Path(sys.argv[1]) / f"jobs-{sys.argv[2]}.json"
print(path.read_text() if path.exists() else "[]")
"""


class Fake:
    """gh's own commands the read runs (`gh run list`, `gh run view --log-failed`, a job's
    log by `gh api`, HTTP 404 for a job it has no log of), a stand-in first on PATH
    that records each argv it is given, and the setting's `ids` and `jobs` commands, each
    printing what the test sets."""

    def __init__(self, base: Path, monkeypatch):
        self.data = base / "gh-data"
        self.data.mkdir(parents=True)
        bin_dir = base / "gh-bin"
        bin_dir.mkdir()
        source = (
            "import json, sys\n"
            "from pathlib import Path\n"
            f"here = Path({str(self.data)!r})\n"
            "args = sys.argv[1:]\n"
            "with open(here / 'calls.jsonl', 'a', encoding='utf-8') as fh:\n"
            "    fh.write(json.dumps(args) + '\\n')\n"
            "if (here / 'fail').exists():\n"
            "    sys.stderr.write('gh: HTTP 502 Bad Gateway\\n')\n"
            "    raise SystemExit(1)\n"
            "if args[:2] == ['run', 'list']:\n"
            "    key = 'commit' if '--commit' in args else 'branch'\n"
            "    path = here / f'{key}.json'\n"
            "    print(path.read_text() if path.exists() else '[]')\n"
            "elif args[:2] == ['run', 'view']:\n"
            "    path = here / f'log-{args[2]}.txt'\n"
            "    sys.stdout.write(path.read_text() if path.exists() else '')\n"
            "elif args[0] == 'api' and args[-1].endswith('/logs'):\n"
            "    path = here / f'job-log-{args[-1].split(\"/\")[-2]}.txt'\n"
            "    if not path.exists():\n"
            "        sys.stderr.write('gh: Not Found (HTTP 404)\\n')\n"
            "        raise SystemExit(1)\n"
            "    sys.stdout.write(path.read_text())\n"
            "else:\n"
            "    raise SystemExit(2)\n")
        console_script(bin_dir, "gh", source)
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        self.jobs_script = base / "jobs.py"
        self.jobs_script.write_text(JOBS, encoding="utf-8")

    @property
    def ids(self) -> list[str]:
        data = json.dumps(json.dumps([{"id": WORKFLOW, "path": FLOW},
                                      {"id": 13, "path": BUILD}]))
        return [PY, "-c", f"print({data})"]

    @property
    def jobs(self) -> list[str]:
        return [PY, str(self.jobs_script), str(self.data), "{run}"]

    def runs(self, found: list, *, branch: bool = False) -> None:
        name = "branch.json" if branch else "commit.json"
        (self.data / name).write_text(json.dumps(found), encoding="utf-8")

    def run_jobs(self, run_id: int, found: list) -> None:
        (self.data / f"jobs-{run_id}.json").write_text(json.dumps(found), encoding="utf-8")

    def log(self, run_id: int, lines: list[tuple[str, str]]) -> None:
        (self.data / f"log-{run_id}.txt").write_text(
            "".join(f"{job}\tthe tests\t{line}\n" for job, line in lines), encoding="utf-8")

    def job_log(self, job_id: int, lines: list[str]) -> None:
        (self.data / f"job-log-{job_id}.txt").write_text(
            "".join(f"2026-12-11T10:00:00.1234567Z {line}\n" for line in lines),
            encoding="utf-8")

    def fail(self) -> None:
        (self.data / "fail").write_text("1")

    def calls(self) -> list[list[str]]:
        path = self.data / "calls.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def a_run(run_id: int, tip: str, branch: str, *, created: str = "2026-12-11T10:00:00Z",
          status: str = "completed", conclusion: str = "success",
          workflow: int = WORKFLOW) -> dict:
    return {"databaseId": run_id, "workflowDatabaseId": workflow, "headSha": tip,
            "headBranch": branch, "status": status, "conclusion": conclusion,
            "createdAt": created, "url": f"https://ci.example/runs/{run_id}"}


def a_job(name: str, conclusion: str = "success", status: str = "completed") -> dict:
    return {"name": name, "status": status, "conclusion": conclusion,
            "url": f"https://ci.example/jobs/{name}"}


MAC = "test (macos-latest, a)"
MAC_TWO = "test (macos-latest, b)"
WIN = "test (windows-latest, a)"
LINUX = "linux"


def ci_table(fake: Fake | None = None, stub: Stub | None = None, *,
             systems: dict | None = None, extra: str = "") -> str:
    """A `ci` table that names `systems` (`SYSTEMS` by default) and reads the fakes."""
    systems = SYSTEMS if systems is None else systems
    parts = [f'workflows = ["{FLOW}"]', f'build_workflows = ["{BUILD}"]', 'local = "none"',
             'remote = "origin"', 'ref = "ci/{branch}"', 'full_ref = "ci-full/{branch}"',
             'systems_reference = "main"',
             "systems = { " + ", ".join(f"{key} = {json.dumps(value)}"
                                        for key, value in systems.items()) + " }"]
    if stub is not None:
        parts.append("status = " + json.dumps(stub.argv("status", "{tip}", "--repo",
                                                        "owner/name")))
    if fake is not None:
        parts += [f"ids = {json.dumps(fake.ids)}", f"jobs = {json.dumps(fake.jobs)}"]
    return "ci = { " + ", ".join(parts) + extra + " }\n"


def declared(fake: Fake, systems: dict | None = None) -> ci.Declared:
    return ci.Declared(
        workflows=(ci.Workflow(FLOW),), local=None, local_timeout_s=None, remote="origin",
        status=("gh", "run", "list", "--repo", "owner/name"), ids=tuple(fake.ids),
        jobs=tuple(fake.jobs), status_timeout_s=30, ref="ci/{branch}",
        full_ref="ci-full/{branch}",
        systems=tuple((key, tuple(value)) for key, value in (systems or SYSTEMS).items()),
        systems_reference="main")


NO_CI = 'check = { command = "make check" }\n'
TIP = "a" * 40
OTHER_TIP = "b" * 40


@pytest.fixture
def fake(tmp_path, monkeypatch):
    return Fake(tmp_path, monkeypatch)


@pytest.fixture
def systems_readable(write_config, fake):
    """`systems_readable(key="proj-a")`: the project `key`'s `ci` names both target
    systems, and gh is on PATH, so a stage targeting them is commissioned and folded."""

    def write(key: str = "proj-a") -> None:
        write_config(f"[projects.{key}]\n{NO_CI}{ci_table(fake)}")

    write()
    return write


def read(fake: Fake, systems=("macos",), tip: str = TIP):
    return system_check.read_systems(declared(fake), systems, tip=tip, cwd=None,
                                     values={"tip": tip})


# -- the setting -------------------------------------------------------------------------

CHECK = 'check = { command = "make check" }\n'
BASE_CI = ('workflows = ["ci.yml"], local = "none", remote = "origin", '
           'ref = "ci/{branch}", full_ref = "ci-full/{branch}"')


def test_the_systems_and_their_reference_are_taken_and_read(write_config):
    write_config(f'[projects.proj-a]\n{CHECK}ci = {{ {BASE_CI}, systems_reference = "main", '
                 'systems = { macos = ["rounds-macos (*)", "web (macos-latest)"], '
                 'windows = ["secrets-windows"] } }\n')

    found = ci.declared(settings.load(), "proj-a")

    assert found.systems == (("macos", ("rounds-macos (*)", "web (macos-latest)")),
                             ("windows", ("secrets-windows",)))
    assert found.system_jobs("windows") == ("secrets-windows",)
    assert found.systems_reference == "main"
    assert ci.declared(settings.load(), "proj-a").system_jobs("linux") is None


@pytest.mark.parametrize("table, key, said, fix", [
    (f'{BASE_CI}, systems_reference = "main", systems = ["macos"]', "ci.systems",
     "not a table", "macos = "),
    (f'{BASE_CI}, systems_reference = "main", systems = {{ linux = ["a"] }}',
     "ci.systems.linux", "not a system", "macos or windows"),
    (f'{BASE_CI}, systems_reference = "main", systems = {{ macos = [] }}',
     "ci.systems.macos", "non-empty list of non-empty strings", "macos = "),
    (f'{BASE_CI}, systems_reference = "main", systems = {{ macos = "a" }}',
     "ci.systems.macos", "non-empty list of non-empty strings", "pattern"),
    (f'{BASE_CI}, systems_reference = "main", systems = {{ macos = [""] }}',
     "ci.systems.macos", "non-empty list of non-empty strings", "pattern"),
    (f'{BASE_CI}, systems_reference = "main", systems = {{ macos = ["a", "a"] }}',
     "ci.systems.macos", "'a' twice", "once"),
    ('workflows = ["ci.yml"], local = "none", remote = "origin", ref = "ci/{branch}", '
     'systems_reference = "main", systems = { macos = ["a"] }', "ci.systems",
     "no full_ref", "full_ref = "),
    (f'{BASE_CI}, systems = {{ macos = ["a"] }}', "ci.systems", "no systems_reference",
     "systems_reference = "),
    (f'{BASE_CI}, systems_reference = "main"', "ci.systems_reference", "no systems",
     "systems = "),
    (f'{BASE_CI}, systems_reference = "a..b", systems = {{ macos = ["a"] }}',
     "ci.systems_reference", "no branch name", "systems_reference = "),
    (f'{BASE_CI}, systems_reference = "", systems = {{ macos = ["a"] }}',
     "ci.systems_reference", "is empty", "branch"),
    (f'{BASE_CI}, system = {{ macos = ["a"] }}', "ci.system", "not a key of ci",
     "systems_reference"),
])
def test_the_config_check_refuses_systems_it_cant_read(table, key, said, fix):
    with pytest.raises(ConfigError) as caught:
        settings.check_text(f"[projects.proj-a]\n{CHECK}ci = {{ {table} }}\n")

    assert key in str(caught.value) and said in str(caught.value)
    assert fix in str(caught.value)


# -- the run chosen ------------------------------------------------------------------------

def test_a_newer_run_of_the_tip_under_another_ref_is_passed_over(fake):
    fake.runs([a_run(5, TIP, "ci-full/0123456789ab-work", created="2026-12-11T10:00:00Z"),
               a_run(6, TIP, "ci/work", created="2026-12-11T11:00:00Z"),
               a_run(7, TIP, "work", created="2026-12-11T12:00:00Z"),
               a_run(8, OTHER_TIP, "ci-full/0123456789ab-work",
                     created="2026-12-11T13:00:00Z"),
               a_run(9, TIP, "ci-full/x-work", created="2026-12-11T14:00:00Z",
                     workflow=99)])
    fake.run_jobs(5, [a_job(MAC), a_job(WIN, "failure")])

    found = read(fake)

    assert found.run["databaseId"] == 5
    assert found.readings == {"macos": {"reading": "green", "own": [], "excused": []}}
    assert fake.calls() == [["run", "list", "--commit", TIP, "--json",
                             system_check.RUN_FIELDS, "--limit", "100", "--repo",
                             "owner/name"]]


def test_no_ci_full_run_reads_absent(fake):
    fake.runs([a_run(6, TIP, "ci/work")])

    found = read(fake, ("macos", "windows"))

    assert found.run is None
    assert {key: one["reading"] for key, one in found.readings.items()} == {
        "macos": "absent", "windows": "absent"}


def test_the_reference_is_read_by_its_branch_and_never_by_commit(fake):
    fake.runs([a_run(5, TIP, "ci-full/0123456789ab-work", conclusion="failure")])
    fake.run_jobs(5, [a_job(MAC, "failure")])
    fake.log(5, [(MAC, f"FAILED {TEST_X} - assert 0")])
    fake.runs([a_run(30, "c" * 40, "main", created="2026-12-10T10:00:00Z"),
               a_run(31, "d" * 40, "main", created="2026-12-11T09:00:00Z",
                     status="in_progress", conclusion="")], branch=True)
    fake.run_jobs(30, [a_job(MAC)])

    found = read(fake)

    assert found.reference["databaseId"] == 30
    lists = [call for call in fake.calls() if call[:2] == ["run", "list"]]
    assert [call[2] for call in lists] == ["--commit", "--branch"]
    assert lists[1][:4] == ["run", "list", "--branch", "main"]
    assert "--commit" not in lists[1] and lists[1][-2:] == ["--repo", "owner/name"]
    assert ["run", "view", "5", "--log-failed", "--repo", "owner/name"] in fake.calls()


# -- own or excused ---------------------------------------------------------------------------

def red_at_tip(fake, jobs=None, lines=None) -> None:
    fake.runs([a_run(5, TIP, "ci-full/0123456789ab-work", conclusion="failure")])
    fake.run_jobs(5, jobs if jobs is not None else [a_job(MAC, "failure"), a_job(MAC_TWO)])
    fake.log(5, lines if lines is not None else [(MAC, f"FAILED {TEST_X} - assert 0")])


def reference(fake, jobs, lines=(), *, run_id=30) -> None:
    fake.runs([a_run(run_id, "c" * 40, "main")], branch=True)
    fake.run_jobs(run_id, jobs)
    fake.log(run_id, list(lines))


def test_a_test_the_reference_failed_only_on_another_system_is_the_builds_own(fake):
    red_at_tip(fake)
    reference(fake, [a_job(MAC), a_job(WIN, "failure")], [(WIN, f"FAILED {TEST_X}")])

    one = read(fake).readings["macos"]

    assert one["reading"] == "red"
    assert one["own"] == [{"job": MAC, "test": TEST_X}] and one["excused"] == []
    assert not system_check.is_met(one)


def test_a_test_the_reference_failed_on_the_same_system_is_excused(fake):
    red_at_tip(fake)
    reference(fake, [a_job(MAC_TWO, "failure")], [(MAC_TWO, f"FAILED {TEST_X}")])

    one = read(fake).readings["macos"]

    assert (one["reading"], one["own"]) == ("red", [])
    assert one["excused"] == [{"job": MAC, "test": TEST_X}]
    assert system_check.is_met(one)


@pytest.mark.parametrize("jobs", [
    [a_job(WIN, "failure"), a_job(LINUX, "failure")],
    [a_job(MAC, "cancelled"), a_job(MAC_TWO, "failure")],
    [a_job(MAC, "skipped")],
    None,
], ids=["no-jobs-of-the-system", "cancelled", "skipped", "no-reference-run"])
def test_a_reference_that_did_not_run_the_system_excuses_nothing(fake, jobs):
    red_at_tip(fake)
    if jobs is not None:
        reference(fake, jobs, [(job["name"], f"FAILED {TEST_X}") for job in jobs])

    found = read(fake)

    assert found.readings["macos"]["own"] == [{"job": MAC, "test": TEST_X}]
    assert found.readings["macos"]["excused"] == []
    assert (found.reference is None) == (jobs is None)


def test_a_failing_job_of_a_system_the_stage_does_not_target_is_not_read(fake):
    fake.runs([a_run(5, TIP, "ci-full/0123456789ab-work", conclusion="failure")])
    fake.run_jobs(5, [a_job(MAC), a_job(WIN, "failure")])
    fake.log(5, [(WIN, f"FAILED {TEST_X}")])

    found = read(fake, ("macos",))

    assert found.readings == {"macos": {"reading": "green", "own": [], "excused": []}}
    assert not any(call[:2] == ["run", "view"] for call in fake.calls())
    assert not any("--branch" in call for call in fake.calls())


def a_job_with_id(name: str, job_id: int, conclusion: str = "success") -> dict:
    return {**a_job(name, conclusion), "databaseId": job_id}


def test_only_the_red_system_s_failed_jobs_logs_are_read_by_their_ids(fake):
    fake.runs([a_run(5, TIP, "ci-full/0123456789ab-work", conclusion="failure")])
    fake.run_jobs(5, [a_job_with_id(MAC, 51, "failure"), a_job_with_id(MAC_TWO, 52),
                      a_job_with_id(WIN, 61, "failure")])
    fake.job_log(51, ["##[group]Run the tests", f"\x1b[31mFAILED\x1b[0m {TEST_X} - assert 0"])
    fake.job_log(61, [f"FAILED {TEST_X}"])
    fake.runs([a_run(30, "c" * 40, "main")], branch=True)
    fake.run_jobs(30, [a_job_with_id(MAC, 301), a_job_with_id(MAC_TWO, 302, "failure"),
                       a_job_with_id(WIN, 311, "failure")])
    fake.job_log(302, ["FAILED packages/a/tests/test_a.py::test_y"])

    one = read(fake, ("macos",)).readings["macos"]

    assert (one["reading"], one["own"]) == ("red", [{"job": MAC, "test": TEST_X}])
    logs = [call for call in fake.calls() if call[0] == "api" or "--log-failed" in call]
    assert logs == [["api", "--allow-escape-sequences",
                     f"repos/owner/name/actions/jobs/{job}/logs"] for job in (51, 302)]


def test_a_red_system_s_job_whose_log_the_host_lacks_is_a_failed_read(fake):
    fake.runs([a_run(5, TIP, "ci-full/0123456789ab-work", conclusion="failure")])
    fake.run_jobs(5, [a_job_with_id(MAC, 51, "failure")])

    with pytest.raises(ci.ReadFailed) as caught:
        read(fake, ("macos",))

    assert caught.value.command[-1] == "repos/owner/name/actions/jobs/51/logs"


@pytest.mark.parametrize("theirs, own", [
    ([(MAC, "the step failed")], []),
    ([(MAC, f"FAILED {TEST_X}")], [{"job": MAC, "test": None}]),
])
def test_a_failed_job_naming_no_test_is_excused_only_by_the_same_job_naming_none(
        fake, theirs, own):
    red_at_tip(fake, lines=[(MAC, "Error: the process ran out of time")])
    reference(fake, [a_job(MAC, "failure")], theirs)

    one = read(fake).readings["macos"]

    assert one["own"] == own
    assert one["excused"] == ([] if own else [{"job": MAC, "test": None}])


# -- the readings -------------------------------------------------------------------------------

@pytest.mark.parametrize("run, jobs, word", [
    ({"status": "in_progress", "conclusion": ""}, [a_job(MAC)], "pending"),
    ({}, [a_job(MAC), a_job(MAC_TWO, "", "in_progress")], "pending"),
    ({"conclusion": "cancelled"}, [a_job(MAC), a_job(MAC_TWO, "cancelled")], "cancelled"),
    ({}, [a_job(MAC, "skipped"), a_job(MAC_TWO, "skipped"), a_job(WIN)], "skipped"),
    ({}, [a_job(WIN), a_job(LINUX)], "skipped"),
    ({}, [a_job(MAC, "skipped"), a_job(MAC_TWO)], "green"),
    ({}, [a_job("mac-only"), a_job(WIN, "failure")], "green"),
], ids=["run-going", "job-going", "cancelled", "every-job-skipped", "no-job-matches",
        "a-skip-beside-a-pass", "named-job"])
def test_each_system_reads_from_its_own_jobs(fake, run, jobs, word):
    fake.runs([{**a_run(5, TIP, "ci-full/0123456789ab-work"), **run}])
    fake.run_jobs(5, jobs)

    assert read(fake).readings["macos"]["reading"] == word


# -- the build ----------------------------------------------------------------------------

def scoped_check(*, passes: bool = True) -> str:
    code = "print('scoped')" if passes else "raise SystemExit(1)"
    return shlex.join([PY, "-c", code, "--base", "{base}"])


@pytest.fixture
def stub(tmp_path):
    found = Stub(tmp_path / "stub")
    found.ids({FLOW: WORKFLOW, BUILD: 13})
    return found


@pytest.fixture
def configure(write_config, fake, stub):
    """`configure(check_by="local", scoped_ok=True, systems=None)`: a queue project whose
    `ci` names the target systems and reads the fakes."""

    def write(check_by: str = "local", *, scoped_ok: bool = True,
              systems: dict | None = None, table: str | None = None) -> None:
        full = shlex.join([PY, "-c", "print('full ran')"])
        write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "{check_by}"\n'
                     f"check = {{ command = {json.dumps(full)}, "
                     f"scoped = {json.dumps(scoped_check(passes=scoped_ok))} }}\n"
                     + (table if table is not None
                        else ci_table(fake, stub, systems=systems)))

    write()
    return write


@pytest.fixture
def made(repo, configure, tmp_path, capsys):  # noqa: F811 -- repo is a fixture
    """`made(systems=("macos",))`: the round opened with B1, targeting `systems`, on the
    branch `work`, commissioned with one commit of work, a bare `origin` beside the repo.
    Returns `(round log, worktree repo, the bare remote)`."""

    def make(systems=("macos",)):
        bare = bare_remote(repo, tmp_path)
        opening.open_round(ROUND, description="a placeholder round", by="planner",
                           flow="fix")
        path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
        declared_stage = {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}
        if systems:
            declared_stage["systems"] = list(systems)
        log.append(path, "stage.declared", declared_stage, by="planner")
        done = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
        tree = type(repo)(done.worktree)
        tree.commit("work.txt", "the work")
        capsys.readouterr()
        return path, tree, bare

    return make


def events(path: Path, kind: str) -> list[dict]:
    return [one for one in log.read_round(path) if one["type"] == kind]


def proof(repo, tree) -> str:  # noqa: F811 -- repo is a fixture
    return f"ci-full/{repo.rev('main')[:12]}-work"


def check_out(capsys, *argv: str) -> tuple[int, str]:
    code = main(["check", ROUND, "B1", *argv])
    return code, capsys.readouterr().out


def cloud_green(repo, tree, tmp_path, bare, capsys) -> tuple[int, str]:  # noqa: F811
    branch = checking.check(ROUND, "B1", by="coder").branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, {
        "tip": tree.rev(), "base": repo.rev("main"), "command": "check", "exit": 0,
        "packages": {"rounds": "passed"}, "failed_ids": [], "flaky": [],
        "environment_failures": []})
    return check_out(capsys)


@pytest.mark.parametrize("check_by", ["local", "cloud"])
def test_a_check_that_finds_the_tip_checked_prints_the_proof_refs_commands(
        made, configure, repo, tmp_path, capsys, check_by):  # noqa: F811 -- fixtures
    configure(check_by)
    path, tree, bare = made()

    code, out = (check_out(capsys) if check_by == "local"
                 else cloud_green(repo, tree, tmp_path, bare, capsys))

    ref = proof(repo, tree)
    assert code == 0
    assert f"  push: git push origin {tree.rev()}:refs/heads/{ref}" in out.splitlines()
    assert (f"  remove it once read: git push origin --delete refs/heads/{ref}"
            in out.splitlines())
    assert "push word" in out and "MOXI_PUBLISHING_PUSH_WORD, set to the pointer" in out
    assert "ci-full" not in repo.git("ls-remote", str(bare))


def test_a_check_by_ci_read_green_prints_the_proof_refs_commands(
        made, configure, repo, stub, capsys):  # noqa: F811 -- fixtures
    configure("ci")
    _path, tree, _bare = made()
    stub.runs([{**ci_run(tree.rev()), "workflowDatabaseId": 13}])

    code, out = check_out(capsys)

    assert code == 0
    assert f"git push origin {tree.rev()}:refs/heads/{proof(repo, tree)}" in out


def ci_run(tip: str) -> dict:
    return {"databaseId": 77, "workflowDatabaseId": 13, "headSha": tip,
            "status": "completed", "conclusion": "success",
            "createdAt": "2026-12-11T10:00:00Z", "url": "https://ci.example/77"}


def test_a_red_check_and_a_stage_with_no_systems_print_no_push_line(
        made, configure, repo, capsys):  # noqa: F811 -- fixtures
    configure(scoped_ok=False)
    made()

    code, out = check_out(capsys)

    assert code == 1 and "proof run" not in out and "git push" not in out


def test_a_stage_with_no_systems_prints_nothing_new(
        made, configure, capsys):
    made(systems=())

    code, out = check_out(capsys)

    assert code == 0 and "proof run" not in out and "git push" not in out


def test_the_commission_block_names_the_proof_ref_by_its_merge_base(made):
    path, tree, _bare = made()
    state = states.fold(log.read_round(path))
    [stage] = state.stages

    [line] = commission_block._systems_line(stage, settings.load(), "proj-a", "work")

    assert ("before finish your lead pushes your checked tip to ci-full/<B12>-work, <B12> "
            "its merge-base's first 12 hex digits; moxi rounds check prints the commands"
            ) in line


# -- the read and its record ----------------------------------------------------------------

def test_the_read_records_every_field_and_says_each_system(
        made, fake, repo, capsys):  # noqa: F811 -- fixtures
    path, tree, _bare = made(("macos", "windows"))
    ref = proof(repo, tree)
    fake.runs([a_run(5, tree.rev(), ref, conclusion="failure")])
    fake.run_jobs(5, [a_job(MAC, "failure"), a_job(WIN, "failure")])
    fake.log(5, [(MAC, f"FAILED {TEST_X}"), (WIN, "FAILED a/test_b.py::test_y")])
    reference(fake, [a_job(WIN, "failure")], [(WIN, "FAILED a/test_b.py::test_y")])

    code, out = check_out(capsys, "--systems")

    [read_event] = events(path, system_check.READ)
    assert {key: read_event[key] for key in (
        "stage", "commit", "merge_base", "systems", "run", "ref", "reference",
        "reference_run")} == {
        "stage": "B1", "commit": tree.rev(), "merge_base": repo.rev("main"),
        "systems": ["macos", "windows"], "run": 5, "ref": ref, "reference": "main",
        "reference_run": 30}
    assert read_event["readings"] == {
        "macos": {"reading": "red", "own": [{"job": MAC, "test": TEST_X}], "excused": []},
        "windows": {"reading": "red", "own": [],
                    "excused": [{"job": WIN, "test": "a/test_b.py::test_y"}]}}
    assert code == 1
    assert f"  macos: red, not met; own: {TEST_X}; excused: none" in out.splitlines()
    assert ("  windows: red, met; own: none; excused: a/test_b.py::test_y"
            in out.splitlines())
    assert not events(path, checking.RAN)


def test_an_absent_read_prints_the_push_command(made, fake, repo, capsys):  # noqa: F811
    path, tree, _bare = made()
    fake.runs([a_run(6, tree.rev(), "ci/work")])

    code, out = check_out(capsys, "--systems")

    assert code == 1
    assert "  macos: absent, not met" in out
    assert f"git push origin {tree.rev()}:refs/heads/{proof(repo, tree)}" in out
    assert events(path, system_check.READ)[-1]["run"] is None


def test_a_failed_gh_read_records_nothing_and_names_the_command(made, fake):
    path, _tree, _bare = made()
    fake.fail()

    with pytest.raises(Refused) as caught:
        system_check.read(ROUND, "B1", by="coder")

    assert "gh run list --commit" in caught.value.unmet[0].reason
    assert "HTTP 502" in caught.value.unmet[0].reason
    assert events(path, system_check.READ) == []


def test_the_read_is_refused_for_a_stage_with_no_systems_and_with_other_flags(
        made, capsys):
    path, _tree, _bare = made(systems=())

    with pytest.raises(Refused) as caught:
        system_check.read(ROUND, "B1", by="coder")
    assert "names no target systems" in caught.value.unmet[0].reason
    for flag in (["--full"], ["--step", "x"], ["--again"], ["--wait"], ["--local"],
                 ["--lane", "x"], ["--urgent"]):
        assert main(["check", ROUND, "B1", "--systems", *flag]) == 2
        assert flag[0] in capsys.readouterr().err
    with pytest.raises(BadArgument):
        system_check.refuse_with(**{"--full": True})
    assert events(path, system_check.READ) == []


@pytest.mark.parametrize("flag", ["--here", "--urgent"])
def test_here_and_urgent_are_each_refused_beside_systems_by_both_names(made, capsys, flag):
    path, _tree, _bare = made(systems=())
    assert main(["check", ROUND, "B1", "--systems", flag]) == 2
    err = capsys.readouterr().err
    assert "--systems reads the proof run of a build's tip, and --here (or --urgent) ask " \
           "for a check of another kind" in err
    assert events(path, system_check.READ) == []


# -- the gate ------------------------------------------------------------------------------

def checked(check_by, repo, tree, tmp_path, bare, stub, capsys) -> None:  # noqa: F811
    """The build's check met at its tip under `check_by`."""
    if check_by == "local":
        assert checking.check(ROUND, "B1", by="coder").passed
    elif check_by == "ci":
        stub.runs([ci_run(tree.rev())])
        assert checking.check(ROUND, "B1", by="coder").passed
    else:
        assert cloud_green(repo, tree, tmp_path, bare, capsys)[0] == 0
    capsys.readouterr()


def join_refused(said: str) -> Refused:
    with pytest.raises(Refused) as caught:
        joining.join(ROUND, "B1", by="coder")
    [gate] = [one for one in caught.value.unmet if "the check of B1" in one.reason]
    assert said in gate.reason, gate.reason
    assert "moxi rounds check proj-a/a-round B1 --systems" in gate.fix
    return caught.value


def systems_read(fake, tree, ref, *, run=None, jobs=(), lines=()):
    fake.runs([] if ref is None else [{**a_run(5, tree.rev(), ref), **(run or {})}])
    fake.run_jobs(5, list(jobs))
    fake.log(5, list(lines))
    return system_check.read(ROUND, "B1", by="coder")


@pytest.mark.parametrize("check_by", ["local", "ci", "cloud"])
def test_join_holds_at_gate_3_until_the_systems_read_is_met_at_the_tip(
        made, configure, repo, fake, stub, tmp_path, capsys, check_by):  # noqa: F811
    configure(check_by)
    path, tree, bare = made()
    checked(check_by, repo, tree, tmp_path, bare, stub, capsys)
    verify(path, "B1", tree.rev())
    ref = proof(repo, tree)

    join_refused("macos has no read at the tip")
    systems_read(fake, tree, None)
    join_refused(f"git push origin {tree.rev()}:refs/heads/{ref}")
    systems_read(fake, tree, ref, run={"status": "in_progress", "conclusion": ""},
                 jobs=[a_job(MAC, "", "in_progress")])
    join_refused("macos reads pending")
    systems_read(fake, tree, ref, jobs=[a_job(MAC, "skipped"), a_job(WIN)])
    join_refused("the run didn't test macos, the system the stage fixes; push the tip to "
                 "ci-full/work, which runs every job")
    systems_read(fake, tree, ref, run={"conclusion": "failure"},
                 jobs=[a_job(MAC, "failure")], lines=[(MAC, f"FAILED {TEST_X}")])
    join_refused(f"failures of the build's own: {TEST_X}")
    assert not events(path, joining.JOINED)

    assert systems_read(fake, tree, ref, jobs=[a_job(MAC)]).met
    assert joining.join(ROUND, "B1", by="coder").tip == tree.rev()


def test_a_met_read_at_an_older_tip_does_not_count(
        made, repo, fake, stub, tmp_path, capsys):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    checked("local", repo, tree, tmp_path, bare, stub, capsys)
    assert systems_read(fake, tree, proof(repo, tree), jobs=[a_job(MAC)]).met
    tree.commit("more.txt", "more work")
    checked("local", repo, tree, tmp_path, bare, stub, capsys)
    verify(path, "B1", tree.rev())

    join_refused(f"macos has no read at the tip {tree.rev()[:12]}")


def test_a_stage_with_no_systems_joins_as_before(made, repo, stub, tmp_path,
                                                 capsys):  # noqa: F811 -- fixtures
    path, tree, bare = made(systems=())
    checked("local", repo, tree, tmp_path, bare, stub, capsys)
    verify(path, "B1", tree.rev())

    assert joining.join(ROUND, "B1", by="coder").tip == tree.rev()


def check_row(path: Path) -> steps.Step:
    state = states.fold(log.read_round(path))
    seen = checking.seen_of(state, ROUND, settings=settings.load())
    return steps.one(state, "check", "B1", name=ROUND, seen=seen)


def test_the_check_row_and_next_owe_the_systems_read(
        made, configure, repo, fake, stub, tmp_path, capsys):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    checked("local", repo, tree, tmp_path, bare, stub, capsys)

    row = check_row(path)

    assert row.state == steps.READY
    [owed] = row.owes
    assert owed.startswith(system_check.OWED) and "macos has no read at the tip" in owed
    assert "moxi rounds check proj-a/a-round B1 --systems" in owed
    main(["next", ROUND])
    assert "macos has no read at the tip" in capsys.readouterr().out

    configure(table=ci_table(fake, stub, systems={"windows": SYSTEMS["windows"]}))
    [owed] = check_row(path).owes
    assert "ci.systems names no job of macos" in owed and "[projects.proj-a.ci]" in owed


def logged_row(path: Path) -> steps.Step:
    state = states.fold(log.read_round(path))
    return steps.one(state, "check", "B1", name=ROUND, seen=numbers.logged(state))


def test_the_log_alone_reads_the_check_done_once_the_systems_read_is_met(
        made, repo, fake, stub, tmp_path, capsys):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    checked("local", repo, tree, tmp_path, bare, stub, capsys)

    [owed] = logged_row(path).owes
    assert "macos has no read at the tip" in owed and "ci.systems" not in owed

    assert systems_read(fake, tree, proof(repo, tree), jobs=[a_job(MAC)]).met
    assert logged_row(path).state == steps.DONE


# -- refused up front -----------------------------------------------------------------------


def unreadable_configs(fake):
    return [
        ("no-ci", NO_CI, "declares no ci table", "[projects.proj-a.ci]"),
        ("no-entry", NO_CI + ci_table(fake, systems={"windows": ["w"]}),
         "names no job of macos", "add macos to [projects.proj-a.ci] systems"),
        ("no-gh", NO_CI + ci_table(fake), "gh is not on PATH", "install gh and log in"),
    ]


@pytest.mark.parametrize("case", ["no-ci", "no-entry", "no-gh"])
@pytest.mark.parametrize("form", ["design-stage", "system-flag"])
def test_commission_refuses_a_stage_whose_systems_cant_be_read(
        repo, write_config, fake, tmp_path, monkeypatch, case, form):  # noqa: F811
    [(_case, table, said, fix)] = [one for one in unreadable_configs(fake)
                                   if one[0] == case]
    write_config(f"[projects.proj-a]\n{table}")
    if case == "no-gh":
        empty = tmp_path / "empty"
        empty.mkdir()
        monkeypatch.setenv("PATH", str(empty))
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    if form == "design-stage":
        log.append(path, "stage.declared", {"id": "B1", "repo": "proj-a",
                                            "branch": "work", "after": [],
                                            "systems": ["macos"]}, by="planner")
        given = {"stage_id": "B1"}
    else:
        given = {"repo": "proj-a", "branch": "work", "systems": ["macos"]}

    with pytest.raises(Refused) as caught:
        commissioning.commission(ROUND, builder="coder", by="planner", **given)

    [unmet] = [one for one in caught.value.unmet if said in one.reason]
    assert fix in unmet.fix
    assert not events(path, "build.commissioned")


def test_commission_goes_through_with_everything_set(repo, configure, tmp_path):  # noqa: F811
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")

    done = commissioning.commission(ROUND, builder="coder", by="planner", repo="proj-a",
                                    branch="work", systems=["macos", "windows"])

    assert done.stage == "B1"


@pytest.mark.parametrize("case", ["no-ci", "no-entry", "no-gh"])
def test_the_fold_refuses_a_stage_whose_systems_cant_be_read(
        repo, write_config, fake, tmp_path, monkeypatch, case):  # noqa: F811 -- fixtures
    [(_case, table, said, fix)] = [one for one in unreadable_configs(fake)
                                   if one[0] == case]
    write_config(f"[projects.proj-a]\n{table}")
    if case == "no-gh":
        empty = tmp_path / "empty"
        empty.mkdir()
        monkeypatch.setenv("PATH", str(empty))
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="small")
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    text = ("# A design\n\n```toml rounds\n[[stage]]\nid = \"B1\"\nrepo = \"proj-a\"\n"
            "branch = \"work\"\ndone_when = \"the fix runs on a mac\"\nafter = []\n"
            "systems = [\"macos\"]\n```\n")
    (round_dir / "design.md").write_text(text, encoding="utf-8")

    with pytest.raises(BadBlock) as caught:
        freezing.freeze(ROUND, by="scout")

    [problem] = [one for one in caught.value.problems if said in one.what]
    assert fix in problem.fix and problem.line == 10
    assert not states.fold(log.read_round(log.round_log(round_dir))).versions
