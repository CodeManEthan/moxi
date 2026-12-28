"""`moxi-dev check` run for real on a two-package workspace: the lock, the sync, the suites.

One real `uv lock` and `uv sync`, and real pytest sessions under xdist workers. uv runs
only in child processes, with the kit's `uv_env`: the fenced environment, which holds the
run's own uv cache and folders and the suite's Python.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from moxi_dev import check
from test_release import METADATA, release_files

pytestmark = pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")

#: The suite's own Python, the one the check's version request must reach (below).
SUITE_PYTHON = Path(sys._base_executable).resolve()
SUITE_VERSION = f"{sys.version_info.major}.{sys.version_info.minor}"

TOOLS = '["pytest==9.1.1", "pytest-xdist==3.8.0"]'

# Each test proves it ran in an xdist worker, not in a serial session.
UNDER_WORKERS = """\
def test_runs_in_a_worker(request):
    assert hasattr(request.config, "workerinput")
"""


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", *args],
                   cwd=root, check=True, capture_output=True, text=True)


def package(root: Path, name: str, deps: str) -> None:
    path = root / "packages" / name
    (path / "tests").mkdir(parents=True)
    release_files(path)
    (path / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0.1.0"\n'
        f"{METADATA}dependencies = {deps}\n[dependency-groups]\ndev = {TOOLS}\n"
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n')
    (path / "tests" / "test_it.py").write_text(UNDER_WORKERS)


@pytest.fixture
def workspace(tmp_path, monkeypatch, uv_env):
    """`low` and `high` (which depends on `low`), locked and committed on main."""
    for var in ("PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT",
                "PYTEST_XDIST_TESTRUNUID", "PYTEST_ADDOPTS"):
        monkeypatch.delenv(var, raising=False)
        uv_env.pop(var, None)
    # check.main hands its own environment to the uv and pytest it starts, so uv's
    # settings go there; HOME and the XDG homes stay the fenced ones.
    for var in ("UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR", "UV_PYTHON_DOWNLOADS"):
        monkeypatch.setenv(var, uv_env[var])
    # The check asks uv for its Python by number (`--python 3.12`), which passes over the
    # run's UV_PYTHON. uv answers a number from its install folder, the run's own and
    # empty, or from a base interpreter on PATH, never a virtual environment's. So the
    # suite's base interpreter goes first on PATH: the sync runs the suite's Python, not
    # whatever 3.12 the account has, and finds one where the account has none on PATH.
    monkeypatch.setenv("PATH", os.pathsep.join([str(SUITE_PYTHON.parent),
                                                os.environ.get("PATH", "")]))
    monkeypatch.setenv("MOXI_TEST_WORKERS", "2")
    root = tmp_path / "w"
    root.mkdir()
    (root / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/low", "packages/high"]\n'
        '[tool.uv.sources]\nlow = { workspace = true }\n'
        '[tool.ruff.lint]\nselect = ["N", "A", "FBT"]\nignore = ["N818"]\n')
    (root / ".gitignore").write_text(".moxi-dev/\n.venv/\n__pycache__/\n.pytest_cache/\n")
    package(root, "low", "[]")
    package(root, "high", '["low"]')
    subprocess.run(["uv", "lock", "--quiet"], cwd=root, env=uv_env, check=True,
                   timeout=120)
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    git(root, "switch", "-q", "-c", "work")
    monkeypatch.chdir(root)
    return root


def last_line(capsys) -> str:
    return capsys.readouterr().out.strip().splitlines()[-1]


@pytest.mark.skipif(SUITE_VERSION != check.PYTHON,
                    reason=f"the check syncs Python {check.PYTHON}; this suite runs "
                           f"{SUITE_VERSION}, and the run installs no Python")
def test_the_check_syncs_its_own_env_and_runs_the_picked_suites(workspace, capsys,
                                                                monkeypatch):
    # Inherited, this would make `-n auto` serial; the suites still run under workers.
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "0")
    (workspace / "packages/low/tests/test_more.py").write_text(UNDER_WORKERS)
    assert check.main(["--with-dependents"]) == 0
    line = last_line(capsys)
    assert ("packages: low, high | lock pass | tags pass | refs pass | names pass | ruff pass | "
            "release pass | pronouns pass | machine pass | times pass | reads pass | stamps none | web none | "
            "sync pass | starts pass | lint none | low pass") \
        in line, line
    assert ", high pass " in line and line.endswith("exit 0")
    assert check.venv_program(workspace / ".moxi-dev/env-3.12", "python").exists()
    assert not (workspace / ".venv").exists()
    assert not (Path(os.environ["HOME"]) / ".cache" / "uv").exists()  # the run's cache served

    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", "more")
    git(workspace, "branch", "mark")
    (workspace / "packages/high/tests/test_it.py").write_text(
        'def test_no():\n    assert not "low"\n')
    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", "break high")
    assert check.main(["--base", "mark"]) == 1
    line = last_line(capsys)
    assert ("packages: high | lock pass | tags pass | refs pass | names pass | ruff pass | "
            "release pass | pronouns pass | machine pass | times pass | reads pass | stamps none | web none | "
            "sync pass | starts pass | lint none | high fail ") \
        in line, line
    assert line.endswith("exit 1")

    git(workspace, "branch", "reader-base")
    (workspace / "packages/low/tests/test_added.py").write_text(UNDER_WORKERS)
    assert check.main(["--base", "reader-base", "--target", "reader-base"]) == 1
    out = capsys.readouterr().out
    assert "reader high/tests/test_it.py reads low via distribution" in out
    line = out.strip().splitlines()[-1]
    assert "packages: low |" in line and "| readers: high fail " in line, line
    assert line.endswith("exit 1")


def test_a_stale_lock_fails_the_check(workspace, capsys):
    (workspace / "packages/low/pyproject.toml").write_text(
        (workspace / "packages/low/pyproject.toml").read_text()
        .replace("dependencies = []", 'dependencies = ["iniconfig"]'))
    assert check.main(["--full"]) == 1
    assert ("lock fail | tags not run | refs not run | names not run | ruff not run | "
            "release not run | pronouns not run | machine not run | times not run | reads not run | "
            "stamps not run | web not run | sync not run | starts not run") in (
        last_line(capsys))


@pytest.mark.parametrize("planted, code, ruff, machine", [
    (None, 0, "pass", "pass"),
    ("ruff", 1, "fail", "pass"),
    ("machine", 1, "pass", "fail"),
])
def test_static_names_the_step_a_planted_finding_fails(workspace, capsys, planted, code,
                                                       ruff, machine):
    if planted == "ruff":
        (workspace / "packages/low/bad.py").write_text("def BadName():\n    pass\n")
    elif planted == "machine":
        (workspace / "packages/low/notes.md").write_text("See /home/bob/notes.\n")
    assert check.main(["--static"]) == code
    out = capsys.readouterr().out
    line = out.strip().splitlines()[-1]
    assert (f"| names pass | ruff {ruff} | release pass | pronouns pass | "
            f"machine {machine} | times pass | reads pass |") in line, line
    assert line.endswith(f"exit {code}") and "renames" not in out
    if planted == "ruff":
        assert "moxi-dev check: packages/low/bad.py:1: N802: ruff:" in out, out
    if planted == "machine":
        assert "moxi-dev check: packages/low/notes.md:1: machine text: home folder" in out, out
