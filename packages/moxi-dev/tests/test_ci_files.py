"""The program behind files.yml, `tools/ci/files.py`: a request's rules, the rows it gives
the workflow.

Every test works in a repository it makes in its own temp folder, and none reaches the
network. The program is the repository's, not the package's; an sdist has no `tools/`.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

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
