"""The focused retest with real pytest under the core's real write guard: the lander's
own code runs the declared command at two commits and reads the report it wrote.

The lander runs in a child process whose `MOXI_HOME` is a folder of this test's and which
holds none of this run's pytest and Moxi variables, so the pytest it starts guards that
folder as it guards a real one."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

WINDOWS = sys.platform == "win32"
#: Windows has no short place for a command's own temp folder (`check_temp.SHORT_PLACE`),
#: so the system temp folder is its only one.
NO_SHORT_PLACE = WINDOWS

#: The variables the child never inherits: this run's own, and what places Moxi's
#: folders and the harness homes.
DROPPED_PREFIXES = ("MOXI_", "XDG_", "PYTEST_", "CLAUDE", "CODEX_", "OPENCODE",
                    "PI_CODING_AGENT_DIR", "WIN_PD_OVERRIDE_")

#: The declared command. The test kit stays out of the run, since its own fence would
#: stand in for the guard; the repo's conftest imports the core, which holds the guard.
COMMAND = shlex.join([sys.executable, "-m", "pytest", "-q", "-p", "no:moxi_dev.testing",
                      "-p", "no:moxi_ui", "-p", "no:cacheprovider", "-p", "no:xdist",
                      "--junitxml", "{report}", "{tests}"])

#: The files main holds. `shared.py` holds tests that other files have only by import or
#: by inheritance.
AT_MAIN = {
    ".gitignore": ".env/\n",
    "conftest.py": "import moxi.paths\n",
    "shared.py": ("def test_shared():\n    assert False\n\n\n"
                  "class Base:\n    def test_inherited(self):\n        assert False\n"),
    "tests/test_a.py": ("from pathlib import Path\n\nimport pytest\n\n\n"
                        "def test_passes():\n    pass\n\n\n"
                        "def test_fails():\n    assert False\n\n\n"
                        "def test_skipped():\n    pytest.skip('not here')\n\n\n"
                        "def test_breaks():\n    pass\n\n\n"
                        "def test_leftover():\n"
                        "    assert not Path('candidate-left').exists()\n"),
    "tests/test_imported.py": "from shared import test_shared  # noqa: F401\n",
    "tests/test_inherited.py": "from shared import Base\n\n\nclass TestChild(Base):\n    pass\n",
}
#: What the candidate changes: one test breaks, and one is new in a file main has.
AT_CANDIDATE = {
    "tests/test_a.py": AT_MAIN["tests/test_a.py"].replace(
        "def test_breaks():\n    pass\n",
        "def test_breaks():\n    assert False\n\n\ndef test_new():\n    assert False\n").replace(
            "def test_leftover():\n    assert not Path('candidate-left').exists()\n",
            "def test_leftover():\n    assert False\n"),
}

LANDER = """\
import json, os, pathlib, shutil, subprocess, sys, tempfile, time

given = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
root = pathlib.Path(given["repo"])

from moxi import cli
from moxi_rounds import batching, lander as lander_module, paths, queue_ci, queue_file, settings

def git(*words, cwd=root):
    return subprocess.run(["git", *words], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()

def commit(files, message):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git("add", "-A")
    git("-c", "user.name=coder", "-c", "user.email=coder@example.test", "commit", "-q",
        "-m", message)
    return git("rev-parse", "HEAD")

root.mkdir()
git("init", "-q", "-b", "main")
main = commit(given["main"], "main")
candidate = commit(given["candidate"], "candidate")
assert cli.main(["projects", "add", "proj-a", "--root", str(root)]) == 0
config = paths.config_dir() / "config.toml"
config.parent.mkdir(parents=True, exist_ok=True)
config.write_text(given["config"], encoding="utf-8")
found = settings.load()
place = batching.place_of(found, "proj-a")
place.parent.mkdir(parents=True, exist_ok=True)
git("worktree", "add", "-q", "--detach", str(place), main)
lander = batching._Pass("proj-a", settings=found, candidate_ci=None, env=None, comms=None,
                        say=lambda _line: None, clock=time.time)
(place / ".env").mkdir()
(place / ".env" / "kept").write_text("kept")

def batch(name):
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.BUILT, "id": name, "n": 1,
        "main": main, "branch": name, "candidate": candidate, "members": []})
    return queue_file.read("proj-a").batch(name)

def left():
    return sorted(os.listdir(tempfile.gettempdir()))

def retest(name, *tests):
    event = lander.retest_batch(batch(name), queue_ci.Read("red"),
                                [{"job": "scoped", "test": one} for one in tests])
    return {**event, "left": left()}

out = {"main": main, "candidate": candidate, "log": str(
    queue_file.queue_dir("proj-a") / "retest.log")}
run, results, problem, _busy = lander.retest_group(
    batch("group"), main, "main", 1, {"job": "scoped", "dir": ".", "tests": [
        "tests/test_a.py::test_passes", "tests/test_a.py::test_fails",
        "tests/test_a.py::test_skipped"]}, batching._RetestTime(time.time()))
out["group"] = {"run": run, "results": results, "problem": problem, "left": left()}
out["breaks"] = retest("breaks", "tests/test_a.py::test_breaks")
out["new"] = retest("new", "tests/test_a.py::test_new")
out["new beside"] = retest("new-beside", "tests/test_a.py::test_new",
                           "tests/test_a.py::test_fails")
out["shared"] = retest("shared", "tests/test_imported.py::test_shared",
                       "tests/test_inherited.py::TestChild::test_inherited")

for kind in ("file", "directory", "nested repo"):
    candidate_left = place / "candidate-left"
    if kind == "file":
        candidate_left.write_text("left by the candidate")
    else:
        candidate_left.mkdir()
        (candidate_left / "item").write_text("left by the candidate")
        if kind == "nested repo":
            git("init", "-q", cwd=candidate_left)
    out[f"leftover {kind}"] = retest(
        f"leftover-{kind.replace(' ', '-')}", "tests/test_a.py::test_leftover")
out["ignored path kept"] = (place / ".env" / "kept").read_text()

other = root.parent / "not-the-lander"
git("worktree", "add", "-q", "--detach", str(other), main)
(other / "do-not-remove").write_text("kept")
lander.place = other
run, _results, problem, _busy = lander.retest_group(
    batch("wrong-place"), main, "main", 1,
    {"job": "scoped", "dir": ".", "tests": ["tests/test_a.py::test_passes"]},
    batching._RetestTime(time.time()))
out["wrong place"] = {"run": run, "problem": problem,
                      "kept": (other / "do-not-remove").read_text()}
lander.place = place

gone = root / "gone-temp"
gone.mkdir()
for key in ("TMPDIR", "TEMP", "TMP"):
    os.environ[key] = str(gone)
tempfile.tempdir = None
assert pathlib.Path(tempfile.gettempdir()) == gone
shutil.rmtree(gone)
out["dropped temp"] = list(lander_module._drop_missing_temp())
out["gone temp"] = lander.retest_batch(
    batch("gone-temp"), queue_ci.Read("red"),
    [{"job": "scoped", "test": "tests/test_a.py::test_breaks"}])
tempfile.tempdir = str(paths.state_dir() / "temp")
os.makedirs(tempfile.tempdir)
out["guarded"] = retest("guarded", "tests/test_a.py::test_fails")
print(json.dumps(out))
"""


def lander_env(root: Path) -> dict[str, str]:
    """The child's environment: an account, a `MOXI_HOME` and a temporary folder under
    `root`, the last outside the other two."""
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(DROPPED_PREFIXES)}
    home, temp = root / "acct", root / "temp"
    for made in (home, temp):
        made.mkdir()
    env.update(MOXI_HOME=str(root / "moxi"), HOME=str(home), TMPDIR=str(temp),
               TEMP=str(temp), TMP=str(temp), GIT_CONFIG_NOSYSTEM="1",
               PYTHONDONTWRITEBYTECODE="1")
    if WINDOWS:
        env.update(USERPROFILE=str(home), APPDATA=str(home / "AppData" / "Roaming"),
                   LOCALAPPDATA=str(home / "AppData" / "Local"))
    return env


@pytest.fixture(scope="module")
def found(tmp_path_factory) -> dict:
    """What the child lander's retests recorded, by name."""
    root = tmp_path_factory.mktemp("retest")
    given = root / "given.json"
    given.write_text(json.dumps({
        "repo": str(root / "repo"), "main": AT_MAIN, "candidate": AT_CANDIDATE,
        "config": ('[projects.proj-a]\nland = "queue"\n'
                   'check = { command = "make", scoped = "make --base {base}" }\n'
                   'ci = { workflows = ["ci.yml"], local = "none", retest = { '
                   f"command = {json.dumps(COMMAND)}, timeout_s = 120 }} }}\n")}),
        encoding="utf-8")
    script = root / "lander.py"
    script.write_text(LANDER, encoding="utf-8")
    done = subprocess.run([sys.executable, str(script), str(given)], cwd=root,
                          env=lander_env(root), capture_output=True, text=True,
                          timeout=600, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_real_pytest_under_the_guard_writes_the_report_the_lander_reads(found):
    group = found["group"]
    assert group["run"]["report"] == "read", Path(found["log"]).read_text(encoding="utf-8")
    assert group["results"] == {"tests/test_a.py::test_passes": "passed",
                                "tests/test_a.py::test_fails": "failed",
                                "tests/test_a.py::test_skipped": "skipped"}
    assert group["problem"] == "a test was skipped"
    assert group["left"] == []


def test_a_test_the_candidate_breaks_is_run_at_both_commits_and_blamed(found):
    breaks = found["breaks"]
    assert (breaks["state"], breaks["verdict"]) == ("read", "new")
    assert [(one["main"], one["candidate"]) for one in breaks["tests"]] == [
        (["passed", "passed"], "failed")]
    assert [one["commit"] for one in breaks["runs"]] == [
        found["main"], found["main"], found["candidate"]]
    assert breaks["left"] == []


@pytest.mark.parametrize("name", ["new", "new beside"])
def test_a_new_test_in_a_file_main_has_gives_no_result_and_is_not_called_new(found, name):
    event = found[name]
    assert (event["state"], event["why"]) == ("fell back", "no result for a test")
    assert "verdict" not in event
    assert all(one["class"] is None for one in event["tests"])
    assert event["left"] == []


def test_a_test_main_has_by_import_or_inheritance_is_run_there(found):
    shared = found["shared"]
    assert (shared["state"], shared["verdict"]) == ("read", "excused")
    assert [(one["main"], one["class"]) for one in shared["tests"]] == [
        (["failed", "failed"], "fails at main")] * 2


@pytest.mark.parametrize("kind", ["file", "directory", "nested repo"])
def test_candidate_untracked_leftovers_cannot_make_the_test_fail_at_main(found, kind):
    event = found[f"leftover {kind}"]
    assert (event["state"], event["verdict"]) == ("read", "new")
    assert event["tests"][0]["main"] == ["passed", "passed"]
    assert event["tests"][0]["candidate"] == "failed"
    assert found["ignored path kept"] == "kept"


def test_a_retest_only_clears_the_landers_own_worktree(found):
    refused = found["wrong place"]
    assert refused["run"] is None
    assert refused["problem"].startswith("refused to clear ")
    assert "it is not the lander's own worktree" in refused["problem"]
    assert refused["kept"] == "kept"


def test_a_deleted_inherited_temp_path_does_not_stop_a_retest(found):
    event = found["gone temp"]
    assert found["dropped temp"] == ["TMPDIR", "TEMP", "TMP"]
    assert (event["state"], event["verdict"]) == ("read", "new")


def test_a_temp_path_inside_moxi_home_is_refused_and_the_reason_names_the_log(
        found):
    guarded = found["guarded"]
    log = Path(found["log"]).read_text(encoding="utf-8")
    assert guarded["runs"][0]["report"] == "missing"
    assert guarded["left"] == []
    if NO_SHORT_PLACE:
        # The system temp folder, inside Moxi's home, is the only place the command's own
        # temp folder could go, so the command is refused before it starts.
        assert (guarded["state"], guarded["why"]) == ("fell back", "a run could not start")
        assert guarded["runs"][0]["ended"] == "could not start"
        assert "the command has no place for a temp folder of its own" in log
        return
    # The command's temp folder goes to the short place, and its test fence refuses the
    # system temp folder inside Moxi's home.
    assert (guarded["state"], guarded["why"]) == (
        "fell back", f"the run wrote no report; read {found['log']}")
    assert "UnfencedTest" in log
