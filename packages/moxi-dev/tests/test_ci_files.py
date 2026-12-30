"""The program behind files.yml, `tools/ci/files.py`: a request's rules, the rows it gives
the workflow, a job's run over stand-in commands, and the start, the removal and the
result of a run over a bare repository and made-up answers of GitHub's.

Every test works in repositories it makes in its own temp folder, and none reaches the
network. The program is the repository's, not the package's; an sdist has no `tools/`.
"""

from __future__ import annotations

import copy
import ctypes
import dataclasses
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

REPO = Path(__file__).resolve().parents[3]
PROGRAM = REPO / "tools" / "ci" / "files.py"

pytestmark = pytest.mark.skipif(not PROGRAM.is_file(),
                                reason="not run from the repository (an sdist has no tools/)")


def load():
    spec = importlib.util.spec_from_file_location("moxi_ci_files", PROGRAM)
    found = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("moxi_ci_files", found)
    spec.loader.exec_module(found)
    return found


FILES = load() if PROGRAM.is_file() else None

#: The files of the test repository's one commit: a workspace of two packages.
TREE = {
    "pyproject.toml": '[tool.uv.workspace]\nmembers = ["packages/one", "packages/two"]\n',
    "packages/one/pyproject.toml": "[tool.pytest.ini_options]\n",
    "packages/one/tests/test_green.py": "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n",
    "packages/one/tests/test_red.py": "def test_bad():\n    assert not 'bad'\n",
    "packages/one/tests/test_none.py": "X = 1\n",
    "packages/one/tests/test_skipped.py": (
        "import pytest\n\npytestmark = pytest.mark.skip(reason='not here')\n\n\n"
        "def test_a():\n    pass\n"),
    # Its name starts as test_none.py's does, and its only tests are a class's.
    "packages/one/tests/test_none_but_a_class.py": (
        "import pytest\n\n\nclass TestIn:\n"
        "    @pytest.mark.parametrize('one', ['x', 'y.z/tests/test_none.py::v'])\n"
        "    def test_c(self, one):\n        pass\n"),
    "packages/one/tests/inner/test_deep.py": "def test_d():\n    pass\n",
    "packages/one/tests/test_left_out.py": (
        "import pytest\n\npytest.skip('not here', allow_module_level=True)\n"),
    "packages/one/web/test/clock.test.mjs": "\n",
    "packages/two/tests/test_two.py": "def test_two():\n    pass\n",
    "outside/tests/test_out.py": "def test_out():\n    pass\n",
}


def run_git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    return done.stdout.decode("utf-8").strip()


def make_repo(root: Path) -> str:
    """A repository at `root` holding `TREE` in one commit; the commit."""
    root.mkdir(parents=True)
    run_git(root, "init", "-q", "-b", "main")
    for key, value in (("user.name", "Test"), ("user.email", "test@example.com"),
                       ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
        run_git(root, "config", key, value)
    for path, text in TREE.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8", newline="\n")
    run_git(root, "add", ".")
    run_git(root, "commit", "-qm", "start")
    return run_git(root, "rev-parse", "HEAD")


@pytest.fixture(scope="module")
def shared(tmp_path_factory) -> tuple[Path, str]:
    """A repository no test changes, and its commit."""
    root = tmp_path_factory.mktemp("shared") / "repo"
    return root, make_repo(root)


def request_for(commit: str, steps=None, **changes) -> dict:
    """A request of one job with `steps`, by default one step of two passing tests."""
    return {"name": "words", "commit": commit, "system": "windows",
            "jobs": [{"name": "units", "limit_minutes": 10,
                      "steps": steps or [{"package": "one",
                                          "files": ["tests/test_green.py"]}]}],
            **changes}


# --- the request's rules -----------------------------------------------------------------

def test_a_whole_request_is_read(shared):
    root, commit = shared
    data = request_for(commit, [
        {"node": ["packages/one/web/test/clock.test.mjs"]},
        {"package": "one", "files": ["tests/test_green.py", "tests/test_red.py"],
         "workers": 4, "only": "a or b"},
        {"package": "two", "files": ["tests/test_two.py"], "engine": "firefox"},
        {"package": "two", "files": ["tests/test_two.py"], "workers": 0}])
    read = FILES.read_request(json.dumps(data), root)
    assert (read.name, read.commit, read.system, read.data) == ("words", commit, "windows",
                                                                data)
    [job] = read.jobs
    assert (job.name, job.limit_minutes) == ("units", 10)
    assert job.steps == (
        FILES.Step(files=("packages/one/web/test/clock.test.mjs",)),
        FILES.Step(files=("tests/test_green.py", "tests/test_red.py"), package="one",
                   package_dir="packages/one", only="a or b", workers=4),
        FILES.Step(files=("tests/test_two.py",), package="two", package_dir="packages/two",
                   engine="firefox", workers=FILES.DEFAULT_WORKERS),
        FILES.Step(files=("tests/test_two.py",), package="two", package_dir="packages/two",
                   workers=0))


def put(path: str, value):
    """A change to a request: `value` at the dotted `path`, or the key there taken out
    when `value` is `GONE`."""
    def change(data: dict) -> None:
        *way, last = [int(one) if one.isdigit() else one for one in path.split(".")]
        at = data
        for one in way:
            at = at[one]
        if value is GONE:
            del at[last]
        else:
            at[last] = value
    return change


GONE = object()
FIRST = "jobs.0.steps.0"
JOB = {"name": "units", "limit_minutes": 5,
       "steps": [{"package": "one", "files": ["tests/test_green.py"]}]}

#: Each refusal: its id, the change that breaks a good request, and the words the refusal
#: starts with, the field first.
REFUSALS = [
    ("no-name", put("name", GONE), "name: missing"),
    ("name-upper", put("name", "Words"), "name: 'Words'"),
    ("name-long", put("name", "a" * 41), "name: "),
    ("name-empty", put("name", ""), "name: ''"),
    ("name-line-end", put("name", "words\n"), "name: 'words\\n'"),
    ("name-dash-first", put("name", "-words"), "name: '-words'"),
    ("unknown-key", put("branch", "x"), "branch: unknown key"),
    ("system", put("system", "linux"), "system: 'linux' is none of windows, macos"),
    ("system-list", put("system", ["windows"]), "system: "),
    ("commit-short", put("commit", "abc123"), "commit: 'abc123' isn't 40"),
    ("commit-name", put("commit", "HEAD"), "commit: 'HEAD' isn't 40"),
    ("commit-not-here", put("commit", "0" * 39 + "1"), "commit: 0"),
    ("no-jobs", put("jobs", []), "jobs: not a list with something in it"),
    ("jobs-object", put("jobs", {}), "jobs: not a list"),
    ("three-jobs", put("jobs", [dict(JOB, name=one) for one in "abc"]), "jobs: 3 jobs"),
    ("one-name-twice", put("jobs", [JOB, JOB]), "jobs[1].name: two jobs are named"),
    ("job-key", put("jobs.0.os", "x"), "jobs[0].os: unknown key"),
    ("job-name", put("jobs.0.name", "a b"), "jobs[0].name: 'a b'"),
    ("job-text", put("jobs.0", "units"), "jobs[0]: not an object"),
    ("no-limit", put("jobs.0.limit_minutes", GONE), "jobs[0].limit_minutes: missing"),
    ("limit-low", put("jobs.0.limit_minutes", 4), "jobs[0].limit_minutes: 4"),
    ("limit-high", put("jobs.0.limit_minutes", 121), "jobs[0].limit_minutes: 121"),
    ("limit-text", put("jobs.0.limit_minutes", "10"), "jobs[0].limit_minutes: '10'"),
    ("limit-bool", put("jobs.0.limit_minutes", value=True), "jobs[0].limit_minutes: True"),
    ("no-step", put("jobs.0.steps", []), "jobs[0].steps: not a list"),
    ("step-key", put(f"{FIRST}.fiels", []), "jobs[0].steps[0].fiels: unknown key"),
    ("node-and-package", put(f"{FIRST}.node", []),
     "jobs[0].steps[0].package: unknown key"),
    ("no-files", put(f"{FIRST}.files", []), "jobs[0].steps[0].files: not a list"),
    ("package", put(f"{FIRST}.package", "three"), "jobs[0].steps[0].package: 'three'"),
    ("package-not-a-member", put(f"{FIRST}.package", "outside"),
     "jobs[0].steps[0].package: 'outside'"),
    ("package-list", put(f"{FIRST}.package", ["one"]), "jobs[0].steps[0].package: "),
    ("engine", put(f"{FIRST}.engine", "chrome"), "jobs[0].steps[0].engine: 'chrome'"),
    ("workers-low", put(f"{FIRST}.workers", -1), "jobs[0].steps[0].workers: -1"),
    ("workers-high", put(f"{FIRST}.workers", 17), "jobs[0].steps[0].workers: 17"),
    ("workers-auto", put(f"{FIRST}.workers", "auto"), "jobs[0].steps[0].workers: 'auto'"),
    ("only-empty", put(f"{FIRST}.only", " "), "jobs[0].steps[0].only: ' '"),
    ("only-lines", put(f"{FIRST}.only", "a\nb"), "jobs[0].steps[0].only: 'a\\nb'"),
    ("only-long", put(f"{FIRST}.only", "a" * 201), "jobs[0].steps[0].only: "),
    *[(f"file-{name}", put(f"{FIRST}.files", ["tests/test_green.py", path]),
       f"jobs[0].steps[0].files[1]: {path!r} {why}") for name, path, why in (
        ("not-there", "tests/test_gone.py", "isn't a file of the commit under"),
        ("folder", "tests", "isn't a file of the commit under"),
        ("of-the-root", "packages/one/tests/test_green.py", "isn't a file of the commit"),
        ("test-in-a-file", "tests/test_green.py::test_a", "isn't a file of the commit"),
        ("absolute", "/tests/test_green.py", "is absolute"),
        ("drive", "C:/tests/test_green.py", "is absolute"),
        ("up", "../two/tests/test_two.py", "holds '..'"),
        ("backslash", "tests\\test_green.py", "holds a backslash"),
        ("dash", "-x.py", "starts with '-'"))],
    ("file-number", put(f"{FIRST}.files", [1]),
     "jobs[0].steps[0].files[0]: 1 isn't a path"),
    ("node-not-there", put(FIRST, {"node": ["web/test/clock.test.mjs"]}),
     "jobs[0].steps[0].node[0]: 'web/test/clock.test.mjs' isn't a file of the commit"),
    ("node-key", put(FIRST, {"node": ["packages/one/web/test/clock.test.mjs"],
                             "workers": 2}), "jobs[0].steps[0].workers: unknown key"),
]


@pytest.mark.parametrize(("change", "words"), [
    pytest.param(change, words, id=name) for name, change, words in REFUSALS])
def test_a_request_that_breaks_a_rule_is_refused_with_its_field_named(shared, change, words):
    root, commit = shared
    data = copy.deepcopy(request_for(commit))
    change(data)
    with pytest.raises(FILES.Refused) as refused:
        FILES.read_request(json.dumps(data), root)
    assert str(refused.value).startswith(words)


@pytest.mark.parametrize(("text", "words"), [
    ("{", "the request isn't JSON"),
    ("[]", "the request: not an object"),
    ('{"name": "a", "name": "b"}', "name: given twice"),
])
def test_text_that_is_no_request_is_refused(shared, text, words):
    with pytest.raises(FILES.Refused, match=words):
        FILES.read_request(text, shared[0])


def test_a_file_a_later_commit_adds_is_not_the_named_commit_s(tmp_path):
    root = tmp_path / "repo"
    commit = make_repo(root)
    (root / "packages/one/tests/test_new.py").write_text("X = 1\n", encoding="utf-8")
    run_git(root, "add", ".")
    run_git(root, "commit", "-qm", "later")
    data = request_for(commit, [{"package": "one", "files": ["tests/test_new.py"]}])
    with pytest.raises(FILES.Refused, match="isn't a file of the commit"):
        FILES.read_request(json.dumps(data), root)
    data["commit"] = run_git(root, "rev-parse", "HEAD")
    assert FILES.read_request(json.dumps(data), root).commit == data["commit"]


def test_a_commit_that_is_no_uv_workspace_is_refused(tmp_path):
    root = tmp_path / "repo"
    make_repo(root)
    (root / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    run_git(root, "commit", "-qam", "no workspace")
    data = request_for(run_git(root, "rev-parse", "HEAD"))
    with pytest.raises(FILES.Refused, match="holds no uv workspace"):
        FILES.read_request(json.dumps(data), root)


# --- the first job's rows ----------------------------------------------------------------

def commit_request(root: Path, data: dict) -> str:
    """A commit on the checked-out branch that holds `data` as the request."""
    (root / "request.json").write_text(json.dumps(data), encoding="utf-8")
    run_git(root, "add", "request.json")
    run_git(root, "commit", "-qm", "the request")
    return run_git(root, "rev-parse", "HEAD")


@pytest.mark.parametrize(("system", "runner"), [("windows", "windows-latest"),
                                                ("macos", "macos-latest")])
def test_rows_gives_each_job_its_name_runner_and_limit(tmp_path, monkeypatch, system,
                                                       runner):
    root = tmp_path / "repo"
    data = request_for(make_repo(root), system=system)
    data["jobs"].append({**data["jobs"][0], "name": "more", "limit_minutes": 40})
    commit_request(root, data)
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.chdir(root)
    assert FILES.main(["rows"]) == 0
    name, _, value = output.read_text(encoding="utf-8").rstrip("\n").partition("=")
    assert name == "jobs"
    assert json.loads(value) == [{"name": "units", "os": runner, "limit": 25},
                                 {"name": "more", "os": runner, "limit": 55}]


def test_rows_refuses_a_broken_request_and_one_for_another_commit(tmp_path, monkeypatch,
                                                                  capsys):
    root = tmp_path / "repo"
    commit = make_repo(root)
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.chdir(root)
    commit_request(root, request_for(commit, system="linux"))
    assert FILES.main(["rows"]) == 1
    assert "files rows: system: 'linux'" in capsys.readouterr().err
    # The request's commit is its grandparent now, not its parent.
    commit_request(root, request_for(commit))
    assert FILES.main(["rows"]) == 1
    assert "isn't the one parent" in capsys.readouterr().err
    assert not output.exists()


# --- a job's run -------------------------------------------------------------------------

class Ran:
    """A `run` that ended: its exit status, its log's text and lines, and its folder."""

    def __init__(self, status: int, kept_dir: Path) -> None:
        self.status, self.kept_dir = status, kept_dir
        self.text = (kept_dir / "log.txt").read_bytes().decode("utf-8")
        self.lines = self.text.splitlines()


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Runs a request's job `units` as the workflow does, in a repository of its own, with
    this Python's pytest in the place of the one uv runs and nothing put in first.
    `needs` gives commands to put in instead, `limit_s` the job's limit."""
    root = tmp_path / "repo"
    commit = make_repo(root)
    monkeypatch.setattr(FILES, "uv_run", lambda program, *args: [
        sys.executable, "-m", program, *args])
    whole_run = FILES.run_job

    def start(steps, *, needs=(), limit_s=None, job="units", **changes) -> Ran:
        monkeypatch.setattr(FILES, "needs", lambda job: list(needs))
        monkeypatch.setattr(FILES, "run_job", lambda *args: whole_run(*args,
                                                                      limit_s=limit_s))
        request = tmp_path / "request.json"
        request.write_text(json.dumps(request_for(commit, steps, **changes)),
                           encoding="utf-8")
        monkeypatch.chdir(root)
        kept_dir = tmp_path / "kept"
        status = FILES.main(["run", "--job", job, "--request", str(request), "--to",
                             str(kept_dir)])
        return Ran(status, kept_dir)
    return start


def pytest_step(*files: str, **more) -> dict:
    return {"package": "one", "files": [f"tests/{name}" for name in files], "workers": 1,
            **more}


def test_a_green_run_ends_with_the_green_line_and_keeps_its_files(run, capfd):
    ran = run([pytest_step("test_green.py"), pytest_step("test_green.py", only="test_b")])
    assert ran.status == 0, ran.text
    assert ran.lines[-1] == "ended r=0"
    assert not [line for line in ran.lines if line.startswith(("red:", "cut:"))]
    assert any(line.startswith("step 1 (one): 2 passed, 0 failed, 0 skipped in ")
               for line in ran.lines)
    assert any(line.startswith("step 2 (one): 1 passed, ") for line in ran.lines)
    assert sorted(one.name for one in ran.kept_dir.iterdir()) == ["log.txt", "step-1.xml",
                                                                  "step-2.xml"]
    # What the console got is what the log holds.
    assert capfd.readouterr().out.splitlines() == ran.lines


def test_a_red_step_does_not_stop_the_next(run):
    ran = run([pytest_step("test_red.py"), pytest_step("test_green.py")])
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")
    red = ran.lines.index("red: step 1 (one): 1 failed")
    assert any(line.startswith("step 2 (one): 2 passed") for line in ran.lines[red:])


@pytest.mark.parametrize(("step", "why"), [
    pytest.param(pytest_step("test_none.py"),
                 "collected no test (exit 5); no test ran in tests/test_none.py",
                 id="no-test"),
    pytest.param(pytest_step("test_green.py", only="nothing_like_it"),
                 "collected no test (exit 5); no test ran in tests/test_green.py",
                 id="none-left"),
    pytest.param(pytest_step("test_skipped.py"),
                 "skipped every test it collected (1); no test ran in tests/test_skipped.py",
                 id="all-skipped"),
])
def test_a_step_that_proves_nothing_is_red(run, step, why):
    ran = run([step])
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")
    assert f"red: step 1 (one): {why}" in ran.lines


@pytest.mark.parametrize("workers", [0, 2])
def test_a_file_that_ran_no_test_makes_its_step_red_and_is_named(run, workers):
    ran_files = ("test_none_but_a_class.py", "inner/test_deep.py", "test_green.py")
    ran = run([
        pytest_step(*ran_files, workers=workers),
        pytest_step("test_none.py", *ran_files, "test_skipped.py", "test_left_out.py",
                    workers=workers),
        pytest_step(*ran_files, only="test_b or test_d", workers=workers),
        pytest_step("test_red.py", "test_none.py", workers=workers)])
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")
    assert any(line.startswith("step 1 (one): 5 passed, 0 failed, 0 skipped in ")
               for line in ran.lines), ran.text
    assert any(line.startswith("step 2 (one): 5 passed, 0 failed, ") for line in ran.lines)
    assert [line for line in ran.lines if line.startswith("red:")] == [
        "red: step 2 (one): no test ran in tests/test_none.py, tests/test_skipped.py, "
        "tests/test_left_out.py",
        "red: step 3 (one): no test ran in tests/test_none_but_a_class.py",
        "red: step 4 (one): 1 failed; no test ran in tests/test_none.py"]


#: A process that starts another, names both in the file it is given, and stays.
PARENT = """
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
with open(sys.argv[1] + ".new", "w") as fh:
    fh.write(f"{os.getpid()} {child.pid}")
os.replace(sys.argv[1] + ".new", sys.argv[1])
print("both started", flush=True)
time.sleep(300)
"""


def is_running(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def test_a_step_past_the_limit_is_ended_with_its_child_and_none_follows(run, tmp_path,
                                                                        monkeypatch):
    pids_file = tmp_path / "pids"
    monkeypatch.setattr(FILES, "step_command", lambda step, report, traces_dir: [
        sys.executable, "-c", PARENT, str(pids_file)])
    ran = run([pytest_step("test_green.py"), pytest_step("test_green.py")], limit_s=8)
    pids = [int(one) for one in pids_file.read_text(encoding="utf-8").split()]
    try:
        assert ran.status == 1
        assert ran.lines[-2:] == ["cut: step 1 (one) after 0 minutes", "ended r=1"]
        assert "both started" in ran.lines
        assert not any("step 2" in line for line in ran.lines)
        until = time.monotonic() + 30
        while any(map(is_running, pids)) and time.monotonic() < until:
            time.sleep(0.1)
        assert not any(map(is_running, pids))
    finally:
        for pid in pids:
            if is_running(pid):
                psutil.Process(pid).kill()


#: A process that starts another out of its job object, names it in the file it is given,
#: and stays.
LEAVING = """
import os, subprocess, sys, time
quiet = subprocess.DEVNULL
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"],
                         stdin=quiet, stdout=quiet, stderr=quiet,
                         creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB)
with open(sys.argv[1] + ".new", "w") as fh:
    fh.write(str(child.pid))
os.replace(sys.argv[1] + ".new", sys.argv[1])
time.sleep(300)
"""


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Windows' own")
def test_on_windows_a_step_s_process_can_start_one_outside_its_job(run, tmp_path,
                                                                   monkeypatch):
    pid_file = tmp_path / "pid"
    # The venv's python.exe puts the Python it starts in a job of its own; this one is
    # in the step's job alone.
    monkeypatch.setattr(FILES, "step_command", lambda step, report, traces_dir: [
        sys._base_executable, "-c", LEAVING, str(pid_file)])
    ran = run([pytest_step("test_green.py")], limit_s=8)
    assert pid_file.is_file(), ran.text
    pid = int(pid_file.read_text(encoding="utf-8"))
    try:
        assert ran.lines[-2:] == ["cut: step 1 (one) after 0 minutes", "ended r=1"]
        assert is_running(pid)
    finally:
        if is_running(pid):
            psutil.Process(pid).kill()


@pytest.fixture
def in_a_job(monkeypatch):
    """The program as on Windows, with stand-ins for Windows' calls, on every system.
    Gives the commands started suspended, the closed handles, and what fails: the name of
    a call by its reason."""
    suspended: list[subprocess.Popen] = []
    closed: list[int] = []
    fails: dict[str, str] = {}
    popen = subprocess.Popen

    def start(*args, creationflags=0, **more):
        if creationflags != 0x4:
            return popen(*args, creationflags=creationflags, **more)
        # Only Windows can start a process suspended.
        proc = popen(*args, creationflags=0x4 if sys.platform == "win32" else 0, **more)
        suspended.append(proc)
        return proc

    def call(name):
        def called(*_args):
            if name in fails:
                raise OSError(fails[name])
        return called

    monkeypatch.setattr(FILES, "ON_WINDOWS", True)
    monkeypatch.setattr(subprocess, "Popen", start)
    monkeypatch.setattr(FILES, "_make_job", lambda: 7)
    monkeypatch.setattr(FILES, "_close_handle", closed.append)
    for name in ("_put_in_job", "_resume", "_end_job"):
        monkeypatch.setattr(FILES, name, call(name))
    yield suspended, closed, fails
    for proc in suspended:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


STAYS = [sys.executable, "-c", "import time; time.sleep(300)"]


@pytest.mark.parametrize("name", ["_put_in_job", "_resume"])
def test_a_command_that_can_t_be_put_in_its_job_is_ended_and_red(run, monkeypatch, in_a_job,
                                                                 name):
    suspended, closed, fails = in_a_job
    fails[name] = "no room"
    monkeypatch.setattr(FILES, "step_command", lambda step, report, traces_dir: STAYS)
    ran = run([pytest_step("test_green.py")])
    [proc] = suspended
    assert proc.returncode is not None and closed == [7]
    assert f"{sys.executable} can't be started (no room)" in ran.lines
    assert any(line.startswith("red: step 1 (one): exit 127, and no JUnit file")
               for line in ran.lines)
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")


def test_a_job_that_can_t_be_ended_is_said_and_its_command_is_ended(tmp_path, in_a_job):
    suspended, closed, fails = in_a_job
    fails["_end_job"] = "not allowed"
    log = FILES.Log(tmp_path / "log.txt")
    try:
        assert FILES.run_command(log, STAYS, tmp_path, time.monotonic() + 1) is None
    finally:
        log.close()
    [proc] = suspended
    assert proc.returncode is not None and closed == [7]
    assert (f"what process {proc.pid} started may go on (not allowed)"
            in (tmp_path / "log.txt").read_text(encoding="utf-8").splitlines())


@pytest.mark.skipif(sys.maxsize <= 2**32, reason="the sizes of a 64-bit system")
def test_windows_structures_have_windows_sizes():
    assert ctypes.sizeof(FILES._BasicLimits) == 64
    assert ctypes.sizeof(FILES._ExtendedLimits) == 144
    assert ctypes.sizeof(FILES._ThreadEntry) == 28
    assert (FILES._BasicLimits.flags.offset, FILES._ThreadEntry.process_id.offset) == (16, 12)


def exits(status: int, *said: str) -> list[str]:
    return [sys.executable, "-c",
            f"import sys; print({' '.join(said)!r}); sys.exit({status})"]


def test_what_fails_to_go_in_is_red_and_only_the_steps_that_need_it_don_t_run(run):
    ran = run([pytest_step("test_green.py", engine="firefox"), pytest_step("test_green.py")],
              needs=[FILES.Need(FILES.WORKSPACE, exits(0, "in")),
                     FILES.Need(FILES.BROWSERS, exits(3, "no", "browser"))])
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")
    assert "no browser" in ran.lines and "red: the browsers: exit 3" in ran.lines
    assert "red: step 1 (one, firefox): not run, without the browsers" in ran.lines
    assert any(line.startswith("step 2 (one): 2 passed") for line in ran.lines)


def test_an_install_past_its_own_limit_is_red_and_the_job_goes_on(run):
    stays = [sys.executable, "-c", "import time; time.sleep(300)"]
    ran = run([pytest_step("test_green.py", engine="firefox"), pytest_step("test_green.py")],
              needs=[FILES.Need(FILES.BROWSERS, stays, limit_s=1)])
    assert "red: the browsers: not in after 0 minutes" in ran.lines
    assert any(line.startswith("step 2 (one): 2 passed") for line in ran.lines)
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")


def test_the_job_s_limit_cuts_what_is_put_in_too(run):
    stays = [sys.executable, "-c", "import time; time.sleep(300)"]
    ran = run([pytest_step("test_green.py")], limit_s=1,
              needs=[FILES.Need(FILES.WORKSPACE, stays)])
    assert ran.status == 1
    assert ran.lines[-2:] == ["cut: the workspace after 0 minutes", "ended r=1"]


def test_a_command_that_can_t_be_started_is_red(run, monkeypatch, tmp_path):
    monkeypatch.setattr(FILES, "step_command", lambda step, report, traces_dir: [
        str(tmp_path / "no-such-program")])
    ran = run([pytest_step("test_green.py")])
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")
    assert any(line.startswith("red: step 1 (one): exit 127, and no JUnit file")
               for line in ran.lines)


def test_output_that_is_not_utf_8_is_kept_as_utf_8(run, monkeypatch):
    said = "n\u00e4me \u2714 ".encode() + b"\xff no line end"
    monkeypatch.setattr(FILES, "step_command", lambda step, report, traces_dir: [
        sys.executable, "-c",
        f"import sys; sys.stdout.buffer.write(bytes.fromhex({said.hex()!r}))"])
    ran = run([pytest_step("test_green.py")])
    assert "n\u00e4me \u2714 \ufffd no line end" in ran.lines


def test_output_shows_while_the_step_still_runs(tmp_path, monkeypatch):
    # The step waits for the file its own first line's arrival in the log makes.
    seen = tmp_path / "seen"
    waits = ("import os, sys, time; print('first', flush=True)\n"
             "until = time.monotonic() + 60\n"
             "while not os.path.exists(sys.argv[1]):\n"
             "    assert time.monotonic() < until\n"
             "    time.sleep(0.05)\n")
    log = FILES.Log(tmp_path / "log.txt")
    write = log.write

    def watched(text, unless=None):
        write(text, unless=unless)
        if "first" in (tmp_path / "log.txt").read_text(encoding="utf-8").splitlines():
            seen.touch()

    monkeypatch.setattr(log, "write", watched)
    try:
        assert FILES.run_command(log, [sys.executable, "-c", waits, str(seen)], tmp_path,
                                 time.monotonic() + 90) == 0
    finally:
        log.close()


def test_run_refuses_what_rows_refuses_and_another_checkout_with_a_red_log(run, tmp_path):
    ran = run([pytest_step("test_gone.py")])
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")
    assert ran.lines[0].startswith("red: refused: jobs[0].steps[0].files[0]: ")
    # The folder holds that log now, and no run writes over another's.
    assert FILES.main(["run", "--job", "units", "--to", str(tmp_path / "kept")]) == 1
    assert (tmp_path / "kept" / "log.txt").read_text(encoding="utf-8") == ran.text


@pytest.mark.parametrize("change", REFUSALS[:3] + REFUSALS[-3:], ids=lambda one: one[0])
def test_run_holds_the_same_rules(tmp_path, monkeypatch, change):
    root = tmp_path / "repo"
    data = request_for(make_repo(root))
    change[1](data)
    (tmp_path / "request.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.chdir(root)
    assert FILES.main(["run", "--job", "units", "--request", str(tmp_path / "request.json"),
                       "--to", str(tmp_path / "kept")]) == 1
    lines = (tmp_path / "kept" / "log.txt").read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith(f"red: refused: {change[2]}") and lines[-1] == "ended r=1"


def test_run_refuses_a_job_the_request_lacks_and_a_checkout_of_another_commit(
        run, tmp_path):
    ran = run([pytest_step("test_green.py")], job="other")
    assert ran.lines == ["red: refused: --job other: the request has no such job",
                         "ended r=1"]
    root = tmp_path / "repo"
    (root / "new.txt").write_text("new\n", encoding="utf-8")
    run_git(root, "add", ".")
    run_git(root, "commit", "-qm", "later")
    kept_dir = tmp_path / "kept-2"
    assert FILES.main(["run", "--job", "units", "--request", str(tmp_path / "request.json"),
                       "--to", str(kept_dir)]) == 1
    assert "isn't checked out here" in (kept_dir / "log.txt").read_text(encoding="utf-8")


# --- the commands and the counts ----------------------------------------------------------

def after_program(argv: list[str]) -> list[str]:
    """A command with its program's folder and ending taken off."""
    return [Path(argv[0]).stem.lower(), *argv[1:]]


def test_the_commands_are_the_ones_the_browser_and_node_jobs_run(tmp_path):
    report, traces_dir = tmp_path / "step-1.xml", tmp_path / "traces"
    whole = ["uv", "run", "--locked", "--all-packages", "--all-extras"]
    step = FILES.Step(files=("tests/test_a.py", "tests/test_b.py"), package="one",
                      package_dir="packages/one", engine="webkit", only="-x or y",
                      workers=3)
    assert after_program(FILES.step_command(step, report, traces_dir)) == [
        *whole, "pytest", "-m", "browser", "--ui-browser", "webkit", "--ui-traces",
        str(traces_dir), "-v", "-rfEs", "-p", "no:cacheprovider", "--tb=short", "-n", "3",
        f"--junitxml={report}", "-k-x or y", "tests/test_a.py", "tests/test_b.py"]
    plain = FILES.Step(files=("tests/test_a.py",), package="one", package_dir="packages/one")
    assert after_program(FILES.step_command(plain, report, traces_dir)) == [
        *whole, "pytest", "-v", "-rfEs", "-p", "no:cacheprovider", "--tb=short", "-n",
        str(FILES.DEFAULT_WORKERS), f"--junitxml={report}", "tests/test_a.py"]
    alone = after_program(FILES.step_command(
        dataclasses.replace(plain, workers=0), report, traces_dir))
    assert alone[alone.index("-n") + 1] == "0"
    node = FILES.Step(files=("packages/one/web/test/clock.test.mjs",))
    found = after_program(FILES.step_command(node, report, traces_dir))
    assert found[:2] == ["node", "--test"]
    assert found[-1] == "packages/one/web/test/clock.test.mjs"
    assert f"--test-reporter-destination={report}" in found

    def put_in(*steps) -> dict[str, list[str]]:
        job = FILES.Job(name="units", limit_minutes=5, steps=steps)
        return {need.label: after_program(need.argv) for need in FILES.needs(job)}

    sync = ["uv", "sync", "--locked", "--all-packages", "--all-extras"]
    assert put_in(plain) == {FILES.WORKSPACE: sync}
    assert put_in(node, step, plain) == {
        FILES.WORKSPACE: sync,
        FILES.NODE_PACKAGES: ["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
        FILES.BROWSERS: [*whole, "playwright", "install", "--with-deps", "webkit"]}
    browsers = FILES.needs(FILES.Job(name="units", limit_minutes=5, steps=(step,)))[-1]
    assert browsers.limit_s == 600


NODE_FILE = "packages/one/web/test/clock.test.mjs"
BACKSLASHED = NODE_FILE.replace("/", "\\")


@pytest.mark.parametrize(("node", "status", "cases", "counts", "why"), [
    pytest.param(False, 0, '<testcase name="a"/>', "1 passed, 0 failed, 0 skipped", None,
                 id="green"),
    pytest.param(False, 0, '<testcase name="a"/><testcase name="b"><skipped/></testcase>',
                 "1 passed, 0 failed, 1 skipped", None, id="some-skipped"),
    pytest.param(False, 1, '<testcase name="a"/><testcase name="b"><error/></testcase>',
                 "1 passed, 1 failed, 0 skipped", "1 failed", id="an-error"),
    pytest.param(False, 0, '<testcase name="a"><failure/></testcase>',
                 "0 passed, 1 failed, 0 skipped", "1 failed", id="failed-yet-exit-0"),
    pytest.param(False, 3, '<testcase name="a"/>', "1 passed, 0 failed, 0 skipped",
                 "exit 3", id="passed-yet-exit-3"),
    pytest.param(False, 0, '<testcase name="a"><skipped type="pytest.xfail"/></testcase>',
                 "1 passed, 0 failed, 0 skipped", None, id="an-expected-failure-ran"),
    pytest.param(True, 0, '<testcase name="a"><skipped type="todo"/></testcase>',
                 "0 passed, 0 failed, 1 skipped",
                 f"skipped every test it collected (1); no test ran in {NODE_FILE}",
                 id="node-todo"),
    pytest.param(True, 0, f'<testcase name="{NODE_FILE}"/>',
                 "0 passed, 0 failed, 0 skipped",
                 f"collected no test (exit 0); no test ran in {NODE_FILE}",
                 id="node-file-with-no-test"),
    pytest.param(True, 0, f'<testcase name="{BACKSLASHED}"/>',
                 "0 passed, 0 failed, 0 skipped",
                 f"collected no test (exit 0); no test ran in {NODE_FILE}",
                 id="node-file-with-no-test-on-windows"),
    pytest.param(True, 1, f'<testcase name="{NODE_FILE}"><failure/></testcase>',
                 "0 passed, 1 failed, 0 skipped", "1 failed", id="node-file-that-broke"),
])
def test_a_junit_file_is_counted(tmp_path, node, status, cases, counts, why):
    step = FILES.Step(files=(NODE_FILE,) if node else ("tests/test_a.py",),
                      package=None if node else "one")
    report = tmp_path / "step-1.xml"
    if node:
        FILES.node_counts_file(report).write_text("", encoding="utf-8")
    else:
        cases = cases.replace("<testcase ", '<testcase classname="tests.test_a" ')
    report.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>",
                      encoding="utf-8")
    assert FILES.judge(step, status, report) == (counts, why)


@pytest.mark.parametrize("text", [None, "", "<testsuites><testcase", "\x00"])
def test_a_junit_file_that_is_missing_or_broken_is_red(tmp_path, text):
    report = tmp_path / "step-1.xml"
    if text is not None:
        report.write_text(text, encoding="utf-8")
    counts, why = FILES.judge(FILES.Step(files=("a.py",), package="one"), 0, report)
    assert counts == "no counts"
    assert why.startswith("exit 0, and no JUnit file that can be read")


@pytest.mark.parametrize(("place", "idle"), [
    pytest.param('classname="tests.test_a"', "tests/test_ab.py, tests/test_a/test_b.py",
                 id="a-function"),
    pytest.param('classname="tests.test_a.TestIn.TestMore"',
                 "tests/test_ab.py, tests/test_a/test_b.py", id="a-class-in-a-class"),
    pytest.param('classname="tests.test_ab"', "tests/test_a.py, tests/test_a/test_b.py",
                 id="names-that-start-alike"),
    pytest.param('classname="tests.test_a.test_b"', "tests/test_a.py, tests/test_ab.py",
                 id="a-folder-named-as-a-file"),
    pytest.param('classname="tests.test_other"',
                 "tests/test_a.py, tests/test_ab.py, tests/test_a/test_b.py",
                 id="no-file-of-the-step"),
])
def test_a_test_counts_for_the_one_file_it_is_in(tmp_path, place, idle):
    step = FILES.Step(files=("tests/test_a.py", "tests/test_ab.py", "tests/test_a/test_b.py"),
                      package="one")
    report = tmp_path / "step-1.xml"
    report.write_text(f'<testsuites><testcase {place} name="test_x"/></testsuites>',
                      encoding="utf-8")
    assert FILES.judge(step, 0, report) == ("1 passed, 0 failed, 0 skipped",
                                            f"no test ran in {idle}")


@pytest.mark.parametrize("text", [None, "{", "[1]"])
def test_a_node_step_without_its_counts_of_each_file_is_red(tmp_path, text):
    report = tmp_path / "step-1.xml"
    report.write_text('<testsuites><testcase name="a"/></testsuites>', encoding="utf-8")
    if text is not None:
        FILES.node_counts_file(report).write_text(text, encoding="utf-8")
    counts, why = FILES.judge(FILES.Step(files=(NODE_FILE,)), 0, report)
    assert counts == "no counts"
    assert why.startswith("exit 0, and no counts of each file (")


def judge_node(root: Path, sources: dict[str, str], *files: str) -> tuple[str, str | None]:
    """`judge` of a real Node step of `files`, run at `root` with `sources` written there."""
    for name, source in sources.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(source, encoding="utf-8")
    report = root / "step-1.xml"
    step = FILES.Step(files=files)
    log = FILES.Log(root / "log.txt")
    try:
        status = FILES.run_command(log, FILES.step_command(step, report, root), root,
                                   time.monotonic() + 90)
    finally:
        log.close()
    return FILES.judge(step, status, report)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
@pytest.mark.parametrize(("source", "counts", "why"), [
    ('import {test} from "node:test"; test("a", () => {});',
     "1 passed, 0 failed, 0 skipped", None),
    ("", "0 passed, 0 failed, 0 skipped",
     "collected no test (exit 0); no test ran in web/test/one.test.mjs"),
    ('import {test} from "node:test"; test("a", () => { throw new Error("no"); });',
     "0 passed, 1 failed, 0 skipped", "1 failed"),
])
def test_a_node_step_s_own_report_is_read(tmp_path, source, counts, why):
    name = "web/test/one.test.mjs"
    assert judge_node(tmp_path, {name: source}, name) == (counts, why)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_each_node_file_that_ran_no_test_is_named(tmp_path):
    uses = 'import {describe, it, test} from "node:test"; '
    ran = {
        "web/test/one.test.mjs": uses + 'test("a", () => {}); test.skip("b", () => {});',
        "web/test/inner/group.test.mjs": uses + (
            'describe("more", () => { it("c", () => {}); });'),
        # The test is made in another file, and is still this one's.
        "web/test/shared.test.mjs": (
            'import {made} from "../made.mjs"; made("f");')}
    idle = {
        "web/test/one.test.more.mjs": "",
        "web/test/skipped.test.mjs": uses + 'test.skip("d", () => {}); test.todo("e");',
        "web/test/group.test.mjs": uses + 'describe("empty", () => {});'}
    made = {"web/made.mjs": uses + "export const made = (name) => test(name, () => {});"}
    assert judge_node(tmp_path, {**made, **ran, **idle}, *ran)[1] is None
    counts, why = judge_node(tmp_path, {}, *ran, *idle)
    assert why == f"no test ran in {', '.join(idle)}"
    assert counts.endswith(" 0 failed, 3 skipped")


# --- start and remove --------------------------------------------------------------------

class GitHub:
    """GitHub as `gh` answers: its runs, each run's jobs and artifacts, and each job's
    log, for the repository `owner/moxi`. `asked` holds every call's arguments."""

    def __init__(self) -> None:
        self.runs: list[dict] = []
        self.jobs: dict[int, list[dict]] = {}
        self.artifacts: dict[int, dict[str, dict[str, str]]] = {}
        self.expired: set[str] = set()
        self.logs: dict[int, str] = {}
        self.contents: str | None = None
        self.down = False
        self.failing: tuple[str, ...] = ()
        self.asked: list[tuple[str, ...]] = []

    def run(self, branch: str, status: str, *, commit: str = "", conclusion: str = "",
            path: str = ".github/workflows/files.yml") -> int:
        number = len(self.runs) + 1
        self.runs.append({"id": number, "head_branch": branch, "status": status,
                          "head_sha": commit, "conclusion": conclusion, "path": path,
                          "html_url": f"https://example.com/runs/{number}"})
        return number

    def gh(self, root: Path, *args: str) -> subprocess.CompletedProcess:
        self.asked.append(args)
        if self.down or any(word in " ".join(args) for word in self.failing):
            return subprocess.CompletedProcess(args, 1, b"", b"no route to the host")
        if args[:2] == ("run", "download"):
            number, name = int(args[2]), args[args.index("-n") + 1]
            into = Path(args[args.index("-D") + 1])
            for file, text in self.artifacts[number][name].items():
                (into / file).write_text(text, encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, b"", b"")
        assert args[0] == "api", args
        found = self.answer(args[-1])
        if found is None:
            return subprocess.CompletedProcess(args, 1, b"", b"HTTP 404")
        text = found if isinstance(found, str) else json.dumps(found)
        return subprocess.CompletedProcess(args, 0, text.encode(), b"")

    def answer(self, asked: str) -> dict | str | None:
        path, _, query = asked.partition("?")
        wanted = dict(one.split("=", 1) for one in query.split("&")) if query else {}
        if path == "repos/{owner}/{repo}":
            return {"full_name": "owner/moxi", "html_url": "https://example.com/moxi"}
        path = path.removeprefix("repos/owner/moxi/")

        def paged(key: str, items: list[dict]) -> dict:
            size, number = int(wanted["per_page"]), int(wanted["page"])
            return {"total_count": len(items), key: items[(number - 1) * size:number * size]}

        if path == "actions/runs":
            keys = {"status": "status", "branch": "head_branch", "head_sha": "head_sha"}
            return paged("workflow_runs", [
                one for one in self.runs
                if all(one[keys[key]] == value for key, value in wanted.items()
                       if key in keys)])
        if path == "contents/request.json":
            return self.contents
        if log := re.fullmatch(r"actions/jobs/(\d+)/logs", path):
            return self.logs.get(int(log.group(1)))
        number, key = re.fullmatch(r"actions/runs/(\d+)/(jobs|artifacts)", path).groups()
        if key == "jobs":
            return paged(key, self.jobs.get(int(number), []))
        return paged(key, [{"name": name, "expired": name in self.expired}
                           for name in self.artifacts.get(int(number), {})])


@pytest.fixture
def github(monkeypatch) -> GitHub:
    found = GitHub()
    monkeypatch.setattr(FILES, "gh", found.gh)
    monkeypatch.setattr(FILES, "pause", lambda wait_s: None)
    return found


class Desk:
    """The caller's repository, `root`, whose one remote is the bare repository
    `remote_dir`."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.commit = make_repo(self.root)
        self.remote_dir = tmp_path / "owner" / "moxi.git"
        self.remote_dir.mkdir(parents=True)
        run_git(self.remote_dir, "init", "-q", "--bare")
        run_git(self.root, "remote", "add", "origin", self.remote_dir.as_posix())
        # What the caller has at hand: a staged change, an unstaged one and a new file.
        (self.root / "packages/one/tests/test_none.py").write_text("X = 2\n",
                                                                   encoding="utf-8")
        run_git(self.root, "add", ".")
        (self.root / "packages/one/tests/test_red.py").write_text("X = 3\n",
                                                                  encoding="utf-8")
        (self.root / "new.txt").write_text("new\n", encoding="utf-8")
        self.request = tmp_path / "request.json"
        self.ask_for()

    def ask_for(self, **changes) -> None:
        self.request.write_text(json.dumps(request_for(self.commit, **changes)),
                                encoding="utf-8")

    def start(self) -> int:
        return FILES.main(["start", "--request", str(self.request)])

    def state(self) -> tuple[str, ...]:
        """What a start must leave as it was: the branches and other refs, HEAD, the index
        and the files."""
        return (run_git(self.root, "for-each-ref"), run_git(self.root, "symbolic-ref", "HEAD"),
                run_git(self.root, "ls-files", "-s"),
                run_git(self.root, "status", "--porcelain"),
                run_git(self.root, "diff"))

    def branches(self) -> dict[str, str]:
        """The remote's branches, each with its commit."""
        lines = run_git(self.remote_dir, "for-each-ref",
                        "--format=%(refname:short) %(objectname)").splitlines()
        return dict(line.split(" ") for line in lines)

    def refuse_pushes(self, words: str) -> None:
        hook = self.root / ".git" / "hooks" / "pre-push"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\necho '{words}' >&2\nexit 1\n", encoding="utf-8",
                        newline="\n")
        hook.chmod(0o755)


@pytest.fixture
def desk(tmp_path, monkeypatch, github) -> Desk:
    # The two files a request commit takes from the program's own repository.
    program_root = tmp_path / "program"
    for path in (FILES.PROGRAM_PATH, FILES.WORKFLOW_PATH):
        (program_root / path).parent.mkdir(parents=True)
        (program_root / path).write_text(f"# {path}\n", encoding="utf-8", newline="\n")
    monkeypatch.setattr(FILES, "program_root", lambda: program_root)
    found = Desk(tmp_path)
    monkeypatch.chdir(found.root)
    return found


def test_start_pushes_one_commit_of_four_files_on_the_tested_commit(desk, github, capfd,
                                                                    monkeypatch):
    # The run is listed only when GitHub is asked for it a second time.
    monkeypatch.setattr(FILES, "pause", lambda wait_s: github.run(
        "x", "queued", commit=next(iter(desk.branches().values()))))
    before = desk.state()
    assert desk.start() == 0
    [(branch, commit)] = desk.branches().items()
    assert branch == f"ci-full/files-words-{commit[:8]}"
    assert capfd.readouterr().out.splitlines() == [
        f"commit: {commit}", f"branch: {branch}", "run: https://example.com/runs/1"]
    assert run_git(desk.remote_dir, "rev-parse", f"{commit}^@") == desk.commit
    held = run_git(desk.remote_dir, "ls-tree", "-r", commit).splitlines()
    assert [line.split("\t")[1] for line in held] == [
        ".github/workflows/files.yml", ".public-paths", "request.json", "tools/ci/files.py"]
    assert all(line.startswith("100644 blob ") for line in held)

    def blob(path: str) -> str:
        return run_git(desk.remote_dir, "show", f"{commit}:{path}")

    assert blob("tools/ci/files.py") == "# tools/ci/files.py"
    assert blob(".github/workflows/files.yml") == "# .github/workflows/files.yml"
    assert json.loads(blob("request.json")) == request_for(desk.commit)
    named = [line.split(" ", 1) for line in blob(".public-paths").splitlines()
             if not line.startswith("#")]
    assert sorted(path for _, path in named) == [line.split("\t")[1] for line in held]
    assert {kind for kind, path in named if path != ".public-paths"} == {"public"}
    # The checkout is as it was but for the remote's branch as git tracks it.
    after = desk.state()
    assert after[1:] == before[1:]
    assert [line for line in after[0].splitlines() if "refs/remotes/" not in line] \
        == before[0].splitlines()


def test_a_run_github_does_not_list_in_time_leaves_the_branch_s_address(desk, capfd):
    assert desk.start() == 0
    [branch] = desk.branches()
    assert capfd.readouterr().out.splitlines()[-1] == (
        f"run: not listed yet; see https://example.com/moxi/actions?query=branch%3A{branch}")


def test_a_hook_that_refuses_stops_the_start_with_its_words_shown(desk, capfd):
    desk.refuse_pushes("the guard says no")
    before = desk.state()
    assert desk.start() == 1
    said = capfd.readouterr()
    assert "the guard says no" in said.err and "nothing started" in said.err
    assert said.out == ""
    assert desk.branches() == {} and desk.state() == before


def objects(root: Path) -> str:
    return run_git(root, "count-objects", "-v")


def refused_before_anything(desk: Desk, status: int) -> None:
    before, held = desk.state(), objects(desk.root)
    assert desk.start() == status
    assert desk.branches() == {} and desk.state() == before
    assert objects(desk.root) == held


@pytest.mark.parametrize("status", ["requested", "waiting", "pending", "queued",
                                    "in_progress"])
def test_a_start_waits_for_another_run_of_test_files(desk, github, capfd, status):
    github.run("ci-full/files-other-01234567", status)
    refused_before_anything(desk, 75)
    assert "the run of ci-full/files-other-01234567 hasn't ended" in capfd.readouterr().err


@pytest.mark.parametrize("jobs", [
    pytest.param([], id="no-job-listed"),
    # The job that waits is on the list's second page.
    pytest.param([*[{"status": "in_progress"}] * 50, {"status": "queued"}], id="one-waits"),
])
def test_a_start_waits_for_a_merge_candidate_that_waits_for_a_machine(desk, github, capfd,
                                                                      jobs):
    number = github.run("ci/queue-0123456789ab-7", "in_progress",
                        path=".github/workflows/queue.yml")
    github.jobs[number] = jobs
    refused_before_anything(desk, 75)
    assert "ci/queue-0123456789ab-7 waits for a machine" in capfd.readouterr().err


def test_runs_that_take_no_machine_from_it_let_a_start_through(desk, github):
    going = github.run("ci/queue-0123456789ab-7", "in_progress",
                       path=".github/workflows/queue.yml")
    github.jobs[going] = [{"status": "in_progress"}, {"status": "completed"}]
    github.run("main", "queued", path=".github/workflows/ci.yml")
    github.run("ci-full/files-other-01234567", "completed")
    assert desk.start() == 0


def test_a_start_with_no_answer_from_github_starts_nothing(desk, github, capfd):
    github.down = True
    refused_before_anything(desk, 75)
    assert "no route to the host" in capfd.readouterr().err
    github.down, github.failing = False, ("status=in_progress",)
    refused_before_anything(desk, 75)


def test_a_start_without_gh_or_a_remote_of_that_repository_is_refused(desk, monkeypatch,
                                                                      capfd):
    run_git(desk.root, "remote", "set-url", "origin",
            (desk.remote_dir.parent / "not-moxi.git").as_posix())
    refused_before_anything(desk, 1)
    assert "no git remote here pushes to owner/moxi" in capfd.readouterr().err
    monkeypatch.undo()
    monkeypatch.chdir(desk.root)
    monkeypatch.setattr(FILES, "tool", lambda name: "no-such-program")
    refused_before_anything(desk, 1)
    assert "gh can't be run" in capfd.readouterr().err


def test_a_start_of_a_broken_request_asks_github_nothing(desk, github, capfd):
    desk.ask_for(system="linux")
    refused_before_anything(desk, 1)
    assert "files start: system: 'linux'" in capfd.readouterr().err
    assert github.asked == []


@pytest.mark.parametrize(("url", "ours"), [
    ("git@github.com:owner/moxi.git", True), ("https://github.com/Owner/Moxi", True),
    ("ssh://git@github.com/owner/moxi.git/", True), ("C:\\work\\owner/moxi", True),
    ("git@github.com:other/moxi.git", False), ("git@github.com:owner/moxi-dev.git", False),
    ("git@github.com:another-owner/moxi.git", False),
])
def test_the_remote_is_the_one_that_pushes_to_the_repository_gh_names(tmp_path, url, ours):
    root = tmp_path / "repo"
    make_repo(root)
    repository = FILES.Repository(name="owner/moxi", url="https://example.com/moxi")
    run_git(root, "remote", "add", "a-fork", url)
    if ours:
        assert FILES.remote_of(root, repository) == "a-fork"
        run_git(root, "remote", "add", "origin", url)
        assert FILES.remote_of(root, repository) == "origin"
    else:
        with pytest.raises(FILES.Refused, match="no git remote here"):
            FILES.remote_of(root, repository)


def started(desk: Desk, github: GitHub, status: str = "completed",
            **more) -> tuple[str, str, int]:
    """A started run in `status`: its branch, its commit and its number on GitHub."""
    assert desk.start() == 0
    [(branch, commit)] = desk.branches().items()
    return branch, commit, github.run(branch, status, commit=commit, **more)


def test_remove_deletes_the_branch_of_an_ended_run(desk, github, capfd):
    branch, _commit, _number = started(desk, github)
    assert FILES.main(["remove", branch]) == 0
    assert desk.branches() == {}
    assert capfd.readouterr().out.splitlines()[-1] == f"removed {branch}"


@pytest.mark.parametrize("branch", ["main", "ci-full/mine", "ci-full/files-", "ci/files-a",
                                    "ci-full/files-words-0123456", "--all",
                                    "refs/heads/ci-full/files-words-01234567",
                                    "ci-full/files-words-01234567:main"])
def test_remove_refuses_any_other_branch(desk, github, capfd, branch):
    assert FILES.main(["remove", "--", branch]) == 1
    assert "isn't a ci-full/files-" in capfd.readouterr().err
    assert github.asked == []


def test_remove_leaves_a_branch_whose_run_has_not_ended_or_is_not_listed(desk, github,
                                                                         capfd):
    branch, _commit, _number = started(desk, github, "in_progress")
    assert FILES.main(["remove", branch]) == 75
    assert "its run hasn't ended" in capfd.readouterr().err
    github.runs.clear()
    assert FILES.main(["remove", branch]) == 75
    assert "GitHub lists no run of it" in capfd.readouterr().err
    github.down = True
    assert FILES.main(["remove", branch]) == 75
    assert list(desk.branches()) == [branch]


def test_remove_says_what_a_hook_that_refuses_said_and_names_the_branch(desk, github,
                                                                        capfd):
    branch, _commit, _number = started(desk, github)
    desk.refuse_pushes("not merged into main")
    assert FILES.main(["remove", branch]) == 1
    said = capfd.readouterr().err
    assert "not merged into main" in said and f"{branch} stays" in said
    assert list(desk.branches()) == [branch]


# --- result ------------------------------------------------------------------------------

GREEN_LOG = "step 1 (one): 2 passed, 0 failed, 0 skipped in 3 s\nended r=0\n"


@pytest.fixture
def ended(desk, github, tmp_path):
    """Makes an ended run of the jobs `units` and `more`, each with its conclusion and
    what it kept (None: nothing), and gives what `result` says of it."""
    def end(units, more=("success", {"log.txt": GREEN_LOG}), conclusion="success"):
        desk.ask_for(jobs=[dict(JOB), dict(JOB, name="more")])
        _branch, commit, number = started(desk, github, conclusion=conclusion)
        github.jobs[number] = [{"id": 1, "name": "rows", "conclusion": "success"}]
        github.artifacts[number] = {}
        for name, job in (("units", units), ("more", more)):
            if job is None:
                continue
            listed = {"id": len(github.jobs[number]) + 1, "name": f"files ({name})",
                      "conclusion": job[0]}
            github.jobs[number].append(listed)
            if job[1] is not None:
                github.artifacts[number][f"files-{name}"] = job[1]
        return commit
    end.to = tmp_path / "found"
    return end


def look(commit: str, to: Path) -> int:
    return FILES.main(["result", commit, "--to", str(to)])


def test_a_green_run_s_logs_and_junit_files_are_fetched_and_shown(ended, capfd):
    many = "".join(f"line {number}\n" for number in range(40)) + "ended r=0\n"
    commit = ended(("success", {"log.txt": many, "step-1.xml": "<testsuites/>"}))
    capfd.readouterr()
    assert look(commit, ended.to) == 0
    lines = capfd.readouterr().out.splitlines()
    assert lines[0] == "run: success: https://example.com/runs/1"
    assert lines[1] == "job units: green"
    assert lines[2] == "    line 21" and lines[21] == "    ended r=0"
    assert lines[22:] == ["job more: green", *[f"    {one}" for one in
                                               GREEN_LOG.splitlines()], "green"]
    assert sorted(one.relative_to(ended.to).as_posix() for one in ended.to.rglob("*")) == [
        "files-more", "files-more/log.txt", "files-units", "files-units/log.txt",
        "files-units/step-1.xml"]


@pytest.mark.parametrize(("units", "conclusion", "why"), [
    pytest.param(("failure", {"log.txt": "red: step 1 (one): 1 failed\nended r=1\n"}),
                 "failure", "failure, and its log doesn't end with 'ended r=0'", id="red"),
    pytest.param(("cancelled", {"log.txt": "half a li"}), "cancelled",
                 "cancelled, and its log doesn't end with 'ended r=0'", id="cancelled"),
    pytest.param(("cancelled", None), "cancelled", "cancelled, and it kept no log",
                 id="cancelled-with-no-log"),
    pytest.param(("success", None), "success", "success, and it kept no log",
                 id="green-with-no-log"),
    pytest.param(("success", {"step-1.xml": ""}), "success",
                 "success, and it kept no log", id="kept-but-no-log"),
    pytest.param(("success", {"log.txt": "ended r=0\nmore\n"}), "success",
                 "success, and its log doesn't end with 'ended r=0'", id="more-after-it"),
    pytest.param(("success", {"log.txt": ""}), "success",
                 "success, and its log doesn't end with 'ended r=0'", id="an-empty-log"),
    pytest.param(("failure", {"log.txt": GREEN_LOG}), "failure", "failure",
                 id="failed-after-the-steps"),
    pytest.param(None, "success", "the run has no such job", id="a-job-is-missing"),
])
def test_a_job_that_is_not_wholly_green_makes_the_result_red(ended, capfd, units,
                                                             conclusion, why):
    commit = ended(units, conclusion=conclusion)
    assert look(commit, ended.to) == 1
    lines = capfd.readouterr().out.splitlines()
    assert f"job units: red: {why}" in lines and "job more: green" in lines
    assert lines[-1] == "red"


def test_a_run_that_is_not_a_success_is_red_with_every_job_green(ended, capfd):
    commit = ended(("success", {"log.txt": GREEN_LOG}), conclusion="cancelled")
    assert look(commit, ended.to) == 1
    assert capfd.readouterr().out.splitlines()[-1] == "red"


def test_a_job_that_kept_nothing_shows_its_log_on_github(ended, github, capfd):
    commit = ended(("failure", None), conclusion="failure")
    github.logs[2] = "the set-up broke\n"
    assert look(commit, ended.to) == 1
    assert "    the set-up broke" in capfd.readouterr().out.splitlines()
    assert (ended.to / "files-units" / "github.log").is_file()


def test_an_artifact_github_no_longer_has_is_no_log(ended, github, capfd):
    commit = ended(("success", {"log.txt": GREEN_LOG}))
    github.expired.add("files-units")
    assert look(commit, ended.to) == 1
    assert "job units: red: success, and it kept no log" in capfd.readouterr().out


def test_a_run_still_going_or_not_listed_is_asked_for_later(ended, github, capfd):
    commit = ended(("success", {"log.txt": GREEN_LOG}))
    github.runs[-1]["status"] = "in_progress"
    assert look(commit, ended.to) == 75
    assert "hasn't ended" in capfd.readouterr().err
    github.runs.clear()
    assert look(commit, ended.to) == 75
    assert not ended.to.exists()


def test_a_fetch_that_fails_halfway_leaves_nothing_and_a_later_one_succeeds(ended, github):
    commit = ended(("success", {"log.txt": GREEN_LOG}))
    github.failing = ("download 1 -R owner/moxi -n files-more",)
    assert look(commit, ended.to) == 75
    assert list(ended.to.iterdir()) == []
    github.failing = ()
    assert look(commit, ended.to) == 0
    # And a folder that holds an earlier answer isn't written over.
    assert look(commit, ended.to) == 1


def test_a_request_commit_that_is_not_here_is_read_from_github(ended, github, tmp_path,
                                                               monkeypatch):
    commit = ended(("success", {"log.txt": GREEN_LOG}))
    elsewhere = tmp_path / "elsewhere"
    make_repo(elsewhere)
    monkeypatch.chdir(elsewhere)
    github.contents = (tmp_path / "request.json").read_text(encoding="utf-8")
    assert look(commit, ended.to) == 0
    assert any(f"contents/request.json?ref={commit}" in args[-1] for args in github.asked)


def test_result_takes_a_whole_commit_alone(desk, github, tmp_path):
    assert look("0123abcd", tmp_path / "found") == 1
    assert github.asked == []
