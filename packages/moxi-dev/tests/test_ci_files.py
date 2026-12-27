"""The program behind files.yml, `tools/ci/files.py`: a request's rules, the rows it gives
the workflow, and a job's run over stand-in commands.

Every test works in a repository it makes in its own temp folder, and none reaches the
network. The program is the repository's, not the package's; an sdist has no `tools/`.
"""

from __future__ import annotations

import copy
import importlib.util
import json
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
        {"package": "two", "files": ["tests/test_two.py"], "engine": "firefox"}])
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
                   engine="firefox", workers=FILES.DEFAULT_WORKERS))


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
    ("limit-bool", put("jobs.0.limit_minutes", True), "jobs[0].limit_minutes: True"),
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
    ("workers", put(f"{FIRST}.workers", 0), "jobs[0].steps[0].workers: 0"),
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
    pytest.param(pytest_step("test_none.py"), "collected no test (exit 5)", id="no-test"),
    pytest.param(pytest_step("test_green.py", only="nothing_like_it"),
                 "collected no test (exit 5)", id="none-left"),
    pytest.param(pytest_step("test_skipped.py"), "skipped every test it collected (1)",
                 id="all-skipped"),
])
def test_a_step_that_proves_nothing_is_red(run, step, why):
    ran = run([step])
    assert (ran.status, ran.lines[-1]) == (1, "ended r=1")
    assert f"red: step 1 (one): {why}" in ran.lines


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
                 "0 passed, 0 failed, 1 skipped", "skipped every test it collected (1)",
                 id="node-todo"),
    pytest.param(True, 0, f'<testcase name="{NODE_FILE}"/>',
                 "0 passed, 0 failed, 0 skipped", "collected no test (exit 0)",
                 id="node-file-with-no-test"),
    pytest.param(True, 0, f'<testcase name="{BACKSLASHED}"/>',
                 "0 passed, 0 failed, 0 skipped", "collected no test (exit 0)",
                 id="node-file-with-no-test-on-windows"),
    pytest.param(True, 1, f'<testcase name="{NODE_FILE}"><failure/></testcase>',
                 "0 passed, 1 failed, 0 skipped", "1 failed", id="node-file-that-broke"),
])
def test_a_junit_file_is_counted(tmp_path, node, status, cases, counts, why):
    step = FILES.Step(files=(NODE_FILE,) if node else ("tests/test_a.py",),
                      package=None if node else "one")
    report = tmp_path / "step-1.xml"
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


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
@pytest.mark.parametrize(("source", "counts", "why"), [
    ('import {test} from "node:test"; test("a", () => {});',
     "1 passed, 0 failed, 0 skipped", None),
    ("", "0 passed, 0 failed, 0 skipped", "collected no test (exit 0)"),
    ('import {test} from "node:test"; test("a", () => { throw new Error("no"); });',
     "0 passed, 1 failed, 0 skipped", "1 failed"),
])
def test_a_node_step_s_own_report_is_read(tmp_path, source, counts, why):
    name = "web/test/one.test.mjs"
    (tmp_path / "web/test").mkdir(parents=True)
    (tmp_path / name).write_text(source, encoding="utf-8")
    report = tmp_path / "step-1.xml"
    step = FILES.Step(files=(name,))
    log = FILES.Log(tmp_path / "log.txt")
    try:
        status = FILES.run_command(log, FILES.step_command(step, report, tmp_path),
                                   tmp_path, time.monotonic() + 90)
    finally:
        log.close()
    assert FILES.judge(step, status, report) == (counts, why)
