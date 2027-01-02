"""`moxi-dev check` picks the packages a change reaches and runs each one's suite.

These tests build tiny workspaces in git repositories under tmp and replace the step
runner, so no environment is synced and no suite runs; test_check_e2e.py runs the
real thing once.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest
from moxi import exit as codes
from moxi import git as moxi_git
from moxi import proc

from moxi_dev import (check, gitcalls, machine_text, naming, pronouns, readers, reads, refs,
                      release, stamp, tags, temp, testing)
from moxi_dev.testing import can_symlink, need_symlinks, wait_for
from test_release import METADATA, release_files

REPO = Path(__file__).resolve().parents[3]

# The real workspace's shape: a sessions change reaches cache (a dependency) and comms
# (its dev group installs cache), and a core change reaches everything.
LAYOUT = {
    "moxi": ("moxi", [], {}, {"dev": ["pytest"]}),
    "sessions": ("moxi-sessions", ["moxi>=0.1,<0.2"], {}, {"dev": ["pytest"]}),
    "turns": ("moxi-turns", ["moxi>=0.1,<0.2"], {"codex": ["websockets>=17"]}, {}),
    "cache": ("moxi-cache", ["moxi>=0.1,<0.2", "moxi-sessions>=0.1,<0.2"], {}, {}),
    "comms": ("moxi-comms", ["moxi>=0.1,<0.2", "moxi-turns>=0.1,<0.2"],
              {"codex": ["moxi-turns[codex]>=0.1,<0.2"]},
              {"dev": ["pytest", {"include-group": "lint"}, "moxi-cache>=0.1,<0.2"],
               "lint": []}),
    "moxi-dev": ("moxi-dev", ["moxi", "pytest", "pytest-xdist"], {}, {}),
}


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=root, check=True, capture_output=True, text=True).stdout


def toml_list(items) -> str:
    out = []
    for item in items:
        if isinstance(item, dict):
            out.append("{ " + ", ".join(f'{k} = "{v}"' for k, v in item.items()) + " }")
        else:
            out.append(f'"{item}"')
    return "[" + ", ".join(out) + "]"


def write_workspace(root: Path, layout: dict) -> None:
    """The layout's packages, each ready for the release step; the core's catalogue lists
    no module, as no package here declares one."""
    members = toml_list(f"packages/{d}" for d in layout)
    (root / "pyproject.toml").write_text(
        f"[tool.uv.workspace]\nmembers = {members}\n"
        '[tool.ruff.lint]\nselect = ["N", "A", "FBT"]\nignore = ["N818"]\n')
    (root / "README.md").write_text("root\n")
    for workspace_dir, (dist, deps, extras, groups) in layout.items():
        package = root / "packages" / workspace_dir
        (package / "tests").mkdir(parents=True)
        release_files(package)
        if dist == "moxi":
            (package / "src" / "moxi").mkdir(parents=True)
            (package / "src" / "moxi" / "catalogue.toml").write_text("version = 1\n")
        text = (f'[project]\nname = "{dist}"\nversion = "0.1.0"\n{METADATA}'
                f"dependencies = {toml_list(deps)}\n")
        if extras:
            text += "[project.optional-dependencies]\n"
            text += "".join(f"{k} = {toml_list(v)}\n" for k, v in extras.items())
        if groups:
            text += "[dependency-groups]\n"
            text += "".join(f"{k} = {toml_list(v)}\n" for k, v in groups.items())
        (package / "pyproject.toml").write_text(text)
        (package / "tests" / "test_it.py").write_text("def test_it():\n    pass\n")


@pytest.fixture
def repo(tmp_path):
    """A workspace of LAYOUT's shape, committed on main, with `work` checked out.

    The repo's own config turns git's auto-maintenance and auto-gc off, so no commit
    starts background git work that writes under `.git` while a test compares the tree.
    """
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "maintenance.auto", "false")
    git(root, "config", "gc.auto", "0")
    write_workspace(root, LAYOUT)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    git(root, "switch", "-q", "-c", "work")
    return root


def commit_file(root: Path, rel: str, text: str = "x\n") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    git(root, "add", rel)
    git(root, "commit", "-q", "-m", f"change {rel}")


def picked(root: Path, base: str = "main") -> list[str]:
    packages = check.load_workspace(root)
    return [p.dir for p in check.pick(packages, check.changed_paths(root, base),
                                      with_dependents=True)]


def program_path(bin_dir: Path, name: str) -> Path:
    """Where `program` writes `name`: as it is, or as `name.cmd` on Windows."""
    return bin_dir / (f"{name}.cmd" if os.name == "nt" else name)


def program(bin_dir: Path, name: str, *, code: int = 0, stderr: tuple[str, ...] = ()
            ) -> Path:
    """A stand-in program that prints `stderr`'s lines there and exits `code`: a shell
    script, or on Windows a batch file, which `shutil.which` finds by PATHEXT and a
    child process starts by its path."""
    path = program_path(bin_dir, name)
    if os.name == "nt":
        path.write_text("".join(["@echo off\n", *(f">&2 echo {line}\n" for line in stderr),
                                 f"exit /b {code}\n"]), newline="\r\n")
    else:
        path.write_text("".join(["#!/bin/sh\n", *(f"echo {shlex.quote(line)} >&2\n"
                                                   for line in stderr), f"exit {code}\n"]))
        path.chmod(0o755)
    return path


class Runs:
    """The step runner's stand-in: records each command and answers with a code."""

    def __init__(self, codes=None):
        self.calls = []
        self.codes = codes or {}
        self.bounds = []                # (cwd's name, timeout_s) of each call

    def __call__(self, cmd, cwd, env, /, *, timeout_s=None):
        self.calls.append((list(cmd), Path(cwd), dict(env)))
        self.bounds.append((Path(cwd).name, timeout_s))
        for key, code in self.codes.items():
            if key(list(cmd), Path(cwd)):
                return code
        return 0

    def suites(self):
        return [(cwd.name, cmd) for cmd, cwd, _ in self.calls if "pytest" in cmd]


# --- picking ---------------------------------------------------------------------------

def test_the_repo_fixture_turns_git_s_background_work_off(repo):
    assert git(repo, "config", "--local", "--get", "maintenance.auto") == "false\n"
    assert git(repo, "config", "--local", "--get", "gc.auto") == "0\n"


def test_a_sessions_change_picks_sessions_cache_and_comms(repo):
    commit_file(repo, "packages/sessions/src/moxi_sessions/x.py")
    assert picked(repo) == ["sessions", "cache", "comms"]


def test_a_core_change_picks_every_package(repo):
    commit_file(repo, "packages/moxi/src/moxi/x.py")
    assert picked(repo) == list(LAYOUT)


def test_a_turns_change_reaches_comms_but_not_cache(repo):
    commit_file(repo, "packages/turns/x.py")
    assert picked(repo) == ["turns", "comms"]


@pytest.mark.parametrize("path", ["uv.lock", "tools/x.py", "LICENSE", "packages/NOTES",
                                  "packages/gone/x.py"])
def test_a_path_outside_a_package_picks_every_package(repo, path):
    commit_file(repo, path)
    assert picked(repo) == list(LAYOUT)


def test_the_root_pyproject_picks_every_package(repo):
    commit_file(repo, "pyproject.toml", (repo / "pyproject.toml").read_text() + "# x\n")
    assert picked(repo) == list(LAYOUT)


@pytest.mark.parametrize("path", ["README.md", "CONTRIBUTING.md",
                                  ".github/workflows/lint.yml", "docs/queue.md"])
def test_the_workflows_and_the_root_docs_pick_nothing(repo, path):
    commit_file(repo, path)
    assert picked(repo) == []
    commit_file(repo, "packages/turns/x.py")
    assert picked(repo) == ["turns", "comms"]


def test_a_check_change_picks_every_package(repo):
    commit_file(repo, "packages/moxi-dev/src/moxi_dev/x.py")
    assert picked(repo) == list(LAYOUT)


def test_pick_prints_the_picked_packages_as_one_json_line_and_runs_nothing(
        repo, monkeypatch, capsys):
    commit_file(repo, "packages/sessions/src/moxi_sessions/x.py")
    base = git(repo, "rev-parse", "main").strip()
    git(repo, "branch", "-f", "main", "HEAD")   # --base, not main, gives the changes
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo / "packages" / "turns")
    assert check.main(["--pick", "--with-dependents", "--base", base]) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    assert json.loads(out) == {"packages": ["sessions", "cache", "comms"], "readers": []}
    assert runs.calls == []
    assert check.main(["--pick"]) == 0
    assert json.loads(capsys.readouterr().out) == {"packages": [], "readers": []}


def test_pick_without_the_dependents_prints_the_touched_packages(repo, monkeypatch,
                                                                 capsys):
    commit_file(repo, "packages/sessions/src/moxi_sessions/x.py")
    commit_file(repo, "uv.lock")
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo)
    assert check.main(["--pick"]) == 0
    assert json.loads(capsys.readouterr().out) == {"packages": ["sessions"], "readers": []}
    assert check.main(["--pick", "--with-dependents"]) == 0
    assert json.loads(capsys.readouterr().out) == {"packages": list(LAYOUT), "readers": []}
    assert runs.calls == []


def test_pick_with_no_merge_base_exits_2_printing_nothing(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    assert check.main(["--pick", "--base", "no-such-rev"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "no merge base of no-such-rev" in err


def _pick_line(capsys, *args) -> dict:
    assert check.main(["--pick", *args]) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1
    return json.loads(out)


@pytest.fixture
def reader_repo(repo):
    """Tests with explicit, indirect and absent reads of sessions."""
    repo = repo.rename(repo.with_name("workspace with space"))
    for name in ("sessions/src/moxi_sessions", "moxi/src/moxi"):
        module_dir = repo / "packages" / name
        module_dir.mkdir(parents=True, exist_ok=True)
        (module_dir / "__init__.py").touch()
    sources = {
        "cache/tests/test_import.py": "import moxi_sessions\n",
        "cache/tests/test_script.py": 'script = "from moxi_sessions import setup"\n',
        "cache/tests/test_install.py": 'requirement = "moxi-sessions[extra]>=1"\n',
        "cache/tests/test_mark.py":
            'import pytest\npytestmark = [pytest.mark.build, '
            'pytest.mark.touches(*more(), "packages/sessions/src/**/x.py")]\n',
        "cache/tests/test_other.py":
            '"""from moxi_sessions import setup, install moxi-sessions"""\n'
            '# import moxi_sessions, moxi-sessions\n'
            'name = "unrelated-moxi-sessions-tool"\n'
            'import pytest\n'
            'pytestmark = [pytest.mark.touches("packages/sessions/src/**/elsewhere.py"), '
            'pytest.mark.touches(*made_at_runtime())]\n',
        "cache/tests/test_browser.py":
            "import moxi_sessions\nimport pytest\npytestmark = pytest.mark.browser\n",
        "cache/tests/conftest.py": "import moxi_sessions\npytest_plugins = ['reader_helper']\n",
        "cache/tests/test_core.py": "import moxi\n",
        "cache/tests/test_local.py": "from helper import unused\n",
        "cache/tests/helper.py": "import reader_helper\n",
        "cache/tests/reader_helper.py": "import helper\nimport moxi_sessions\n",
        "turns/tests/test_unrelated.py": "import moxi_sessions\n",
        "comms/tests/test_dev_edge.py": "import moxi_sessions\n",
    }
    for path, source in sources.items():
        (repo / "packages" / path).write_text(source, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "Add test readers")
    git(repo, "branch", "-f", "main", "HEAD")
    return repo


def test_pick_names_only_the_dependent_files_that_read_the_change(reader_repo, monkeypatch,
                                                              capsys):
    commit_file(reader_repo, "packages/sessions/src/moxi_sessions/x.py")
    monkeypatch.chdir(reader_repo)
    shown = _pick_line(capsys)
    assert shown["packages"] == ["sessions"]
    assert shown["readers"] == [
        {"package": package, "file": f"tests/test_{name}.py",
         "reads": [{"package": "sessions", "via": via} for via in ways]}
        for package, name, ways in [
            ("cache", "import", ("import",)),
            ("cache", "install", ("distribution",)),
            ("cache", "local", ("import",)),
            ("cache", "mark", ("touches",)),
            ("cache", "script", ("distribution", "import")),
            ("comms", "dev_edge", ("import",)),
        ]
    ]
    assert _pick_line(capsys, "--with-dependents") == {
        "packages": ["sessions", "cache", "comms"], "readers": []}
    assert _pick_line(capsys, "--ignore", "packages/sessions/src/moxi_sessions/x.py") == {
        "packages": [], "readers": [], "ignored": ["packages/sessions/src/moxi_sessions/x.py"]}


def test_core_and_check_add_no_readers_even_beside_a_package(reader_repo, monkeypatch, capsys):
    monkeypatch.chdir(reader_repo)
    commit_file(reader_repo, "packages/moxi/src/moxi/x.py")
    commit_file(reader_repo, "packages/moxi-dev/x.py")
    assert _pick_line(capsys) == {"packages": ["moxi", "moxi-dev"], "readers": []}
    commit_file(reader_repo, "packages/sessions/src/moxi_sessions/x.py")
    commit_file(reader_repo, "packages/cache/x.py")
    shown = _pick_line(capsys)
    assert shown["packages"] == ["moxi", "sessions", "cache", "moxi-dev"]
    assert [one["file"] for one in shown["readers"]] == ["tests/test_dev_edge.py"]


def test_core_and_check_are_not_readers(repo, monkeypatch, capsys):
    for package in ("moxi", "moxi-dev"):
        project = repo / "packages" / package / "pyproject.toml"
        project.write_text(project.read_text().replace('"pytest"', '"moxi-sessions", "pytest"'))
        (project.parent / "tests/test_it.py").write_text(
            'import moxi_sessions\nrequirement = "moxi-sessions>=1"\n')
    module_dir = repo / "packages/sessions/src/moxi_sessions"
    module_dir.mkdir(parents=True)
    (module_dir / "__init__.py").touch()
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "Set up reader packages")
    git(repo, "branch", "-f", "main", "HEAD")
    commit_file(repo, "packages/sessions/src/moxi_sessions/x.py")
    monkeypatch.chdir(repo)
    assert _pick_line(capsys) == {"packages": ["sessions"], "readers": []}


@pytest.mark.parametrize(("source", "added"), [
    ("from test_helper import fake\n", False),
    ("from test_helper import unrelated as fake\n", True),
    ("import test_helper\n", True),
    ("from test_helper import *\n", True),
    ("pytest_plugins = ['test_helper']\n", True),
    ("from test_helper import chosen\n", True),
    ("from test_helper import caller\n", True),
    ("from test_helper import bridged\n", True),
    ("from test_helper import injected\n", True),
    ("from test_helper import marked\n", True),
    ("from test_helper import requested\n", True),
    ("from test_helper import indirect\n", True),
    ("from test_helper import unknown\n", True),
])
def test_a_reader_takes_only_the_names_it_uses(reader_repo, source, *, added):
    tests_dir = reader_repo / "packages/cache/tests"
    (tests_dir / "test_helper.py").write_text(
        'from third import selected as bridged\n'
        'import pytest\n'
        'def fake(): return 1\n'
        'def unrelated(): import moxi_sessions\n'
        'def chosen(): import moxi_sessions\n'
        'def caller(): return chosen()\n'
        'def injected(chosen): return chosen\n'
        '@pytest.mark.usefixtures("chosen")\n'
        'def marked(): pass\n'
        'def requested(request): return request.getfixturevalue("chosen")\n'
        'def indirect(name): return globals()[name]()\n')
    (tests_dir / "third.py").write_text("def selected(): import moxi_sessions\n")
    (tests_dir / "test_borrow.py").write_text(source)
    members = check.load_workspace(reader_repo)
    path = "packages/sessions/src/moxi_sessions/x.py"
    touched = check.pick(members, [path], with_dependents=False)
    expected = readers.File("cache", "tests/test_borrow.py", (readers.Reason("sessions", "import"),))
    assert (expected in readers.pick(reader_repo, members, touched, [path])) is added


@pytest.mark.parametrize("read", [
    "import moxi_sessions",
    "@load()\ndef other(): pass",
    "def other(value=load()): pass",
    "value = load()",
])
def test_a_reader_takes_the_statements_that_run_when_a_helper_is_imported(reader_repo, read):
    tests_dir = reader_repo / "packages/cache/tests"
    (tests_dir / "test_borrow.py").write_text("from helper import fake\n")
    (tests_dir / "helper.py").write_text(
        f"from third import load\ndef fake(): pass\n{read}\n")
    (tests_dir / "third.py").write_text("def load(): import moxi_sessions\n")
    members = check.load_workspace(reader_repo)
    path = "packages/sessions/src/moxi_sessions/x.py"
    touched = check.pick(members, [path], with_dependents=False)
    assert readers.File("cache", "tests/test_borrow.py", (readers.Reason("sessions", "import"),)
                        ) in readers.pick(reader_repo, members, touched, [path])


@pytest.mark.parametrize(("source", "ways"), [
    ('def test_it(): pytest.importorskip("moxi_sessions.x")\n', ("import",)),
    ('def test_it(): importlib.import_module("moxi_sessions.x")\n', ("import",)),
    ('def test_it(): importlib.util.find_spec("moxi_sessions.x")\n', ("import",)),
    ('requirement = ("moxi-"  # distribution prefix\n "sessions>=1")\n', ("distribution",)),
    ('requirement = "moxi-""sessions>=1"\n', ("distribution",)),
    (r'requirement = "moxi\x2dsessions>=1"' "\n", ("distribution",)),
    ('from moxi import modules as installed\ninstalled.load("sessions")\n', ("import",)),
    ('from moxi import modules\n(modules).load("sessions")\n', ("import",)),
    ('import pytest\npytestmark = pytest.mark.touches("**/x.py")\n', ("touches",)),
    ('prefix = "MOXI_SESSIONS_"  # moxi_sessions environment variables\n', ()),
])
def test_a_reader_names_the_package_or_distribution(reader_repo, source, ways):
    path = "packages/sessions/src/moxi_sessions/x.py"
    (reader_repo / "packages/cache/tests/test_names_it.py").write_text(source)
    members = check.load_workspace(reader_repo)
    touched = check.pick(members, [path], with_dependents=False)
    picked = readers.pick(reader_repo, members, touched, [path])
    assert [read.via for one in picked if one.file == "tests/test_names_it.py"
            for read in one.reads] == list(ways)


def test_reader_pick_parses_only_possible_reads_and_their_importers(reader_repo, monkeypatch):
    tests_dir = reader_repo / "packages/cache/tests"
    sources = {
        "test_words.py": 'example = "sessions are open"\n',
        "test_spare.py": 'import spare\n',
        "spare.py": 'example = "sessions are open"\n',
        "actual_helper.py": 'def read(): import moxi_sessions\n',
        "middle.py": 'from actual_helper import read\n',
        "test_through_helpers.py": 'from middle import read\n',
    }
    for name, source in sources.items():
        (tests_dir / name).write_text(source, encoding="utf-8")
    parsed = []
    parse = readers.ast.parse

    def record_parse(source, filename="<unknown>", *args, **kwargs):
        parsed.append(Path(filename).name)
        return parse(source, filename, *args, **kwargs)

    monkeypatch.setattr(readers.ast, "parse", record_parse)
    members = check.load_workspace(reader_repo)
    path = "packages/sessions/src/moxi_sessions/x.py"
    touched = check.pick(members, [path], with_dependents=False)
    picked = readers.pick(reader_repo, members, touched, [path])

    assert readers.File("cache", "tests/test_through_helpers.py",
                        (readers.Reason("sessions", "import"),)) in picked
    assert {"test_words.py", "test_spare.py", "spare.py"}.isdisjoint(parsed)
    assert all(parsed.count(name) == 1 for name in (
        "actual_helper.py", "middle.py", "test_through_helpers.py"))


def test_the_real_launcher_change_keeps_readers_of_launcher_only():
    members = check.load_workspace(REPO)
    path = "packages/launcher/src/moxi_launcher/api.py"
    touched = check.pick(members, [path], with_dependents=False)
    added = readers.pick(REPO, members, touched, [path])
    rounds_files = {one.file for one in added if one.package == "rounds"}
    assert "tests/test_self_start.py" in rounds_files
    assert "tests/test_precheck_owed.py" not in rounds_files


@pytest.mark.parametrize("separator", ["/", "\\"])
def test_the_real_notes_doctor_change_picks_the_turns_install_file(separator):
    members = check.load_workspace(REPO)
    path = "packages/notes/src/moxi_notes/doctor.py"
    touched = check.pick(members, [path], with_dependents=False)
    assert readers.File(
        "turns", "tests/test_install_without_claude.py",
        (readers.Reason("notes", "distribution"), readers.Reason("notes", "touches")),
    ) in readers.pick(REPO, members, touched, [path.replace("/", separator)])


@pytest.mark.parametrize("wide", [[], ["--with-dependents"]])
def test_ignored_paths_are_dropped_before_the_touch_and_dependents_rules(
        repo, monkeypatch, capsys, wide):
    commit_file(repo, "packages/turns/x.py")
    commit_file(repo, "uv.lock")
    commit_file(repo, ".residue-allow")
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo)
    before = _pick_line(capsys, *wide)
    assert before == {"packages": list(LAYOUT) if wide else ["turns", "moxi-dev"], "readers": []}
    after = _pick_line(capsys, *wide, "--ignore", "uv.lock", "--ignore", ".residue-allow")
    assert after == {"packages": ["turns", "comms"] if wide else ["turns"],
                     "readers": [], "ignored": [".residue-allow", "uv.lock"]}
    assert runs.calls == []


def test_ignore_takes_exact_paths_and_names_only_the_changed_ones(repo, monkeypatch,
                                                                  capsys):
    commit_file(repo, "packages/turns/x.py")
    commit_file(repo, "packages/cache/CHANGELOG.md")
    monkeypatch.chdir(repo)
    shown = _pick_line(capsys, "--with-dependents", "--ignore", "packages/turns",
                       "--ignore", "./packages/cache/CHANGELOG.md", "--ignore", "LICENSE")
    assert shown == {"packages": ["turns", "cache", "comms"], "readers": [], "ignored": []}
    shown = _pick_line(capsys, "--with-dependents",
                       "--ignore", "packages/cache/CHANGELOG.md")
    assert shown == {"packages": ["turns", "comms"], "readers": [],
                     "ignored": ["packages/cache/CHANGELOG.md"]}


def test_ignoring_every_changed_path_picks_nothing(repo, monkeypatch, capsys):
    commit_file(repo, "uv.lock")
    monkeypatch.chdir(repo)
    assert _pick_line(capsys, "--with-dependents", "--ignore", "uv.lock") == {
        "packages": [], "readers": [], "ignored": ["uv.lock"]}


@pytest.mark.parametrize("args", [[], ["--full"], ["--static"], ["--only", "refs"],
                                  ["--package", "turns"], ["--finding", "L1"]])
def test_ignore_without_pick_is_a_usage_error(repo, monkeypatch, capsys, args):
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(["--ignore", "uv.lock", *args])
    assert stop.value.code == 2
    assert "--ignore" in capsys.readouterr().err
    assert runs.calls == []


@pytest.mark.parametrize("args", [["--full"], ["--finding", "L1"], ["--static"],
                                  ["--only", "refs"]])
def test_pick_takes_no_other_mode(repo, monkeypatch, args):
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(["--pick", *args])
    assert stop.value.code == 2


@pytest.mark.parametrize("args", [["--full"], ["--static"], ["--only", "refs"]])
def test_with_dependents_takes_no_mode_that_picks_every_package_or_none(
        repo, monkeypatch, capsys, args):
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(["--with-dependents", *args])
    assert stop.value.code == 2
    assert "--with-dependents cannot be combined" in capsys.readouterr().err
    assert runs.calls == []


def test_the_check_without_the_dependents_runs_the_touched_packages_alone(ignoring):
    commit_file(ignoring, "packages/sessions/x.py")
    runs = Runs()
    result = run_check(ignoring, runs, with_dependents=False)
    assert result.packages == ["sessions"]
    assert [name for name, _ in runs.suites()] == ["sessions"]
    runs = Runs()
    result = run_check(ignoring, runs, with_dependents=True)
    assert result.packages == ["sessions", "cache", "comms"]
    assert [name for name, _ in runs.suites()] == ["sessions", "cache", "comms"]


def test_main_passes_with_dependents_to_the_check(repo, monkeypatch):
    seen = []
    monkeypatch.setattr(check, "check", lambda root, **kw: seen.append(kw) or check.Result())
    monkeypatch.chdir(repo)
    check.main(["--with-dependents", "--base", "main"])
    check.main([])
    assert [kw["with_dependents"] for kw in seen] == [True, False]


# The real workspace's dev groups: every package lists moxi-dev, which requires moxi and
# publishing; connector's dev group takes ui, whose pages its browser tests drive.
DEV_LAYOUT = {
    "moxi": ("moxi", [], {}, {"dev": ["pytest", "moxi-dev"]}),
    "publishing": ("moxi-publishing", ["moxi>=0.1,<0.2"], {}, {"dev": ["moxi-dev"]}),
    "turns": ("moxi-turns", ["moxi>=0.1,<0.2"], {}, {"dev": ["moxi-dev"]}),
    "comms": ("moxi-comms", ["moxi-turns>=0.1,<0.2"], {}, {"dev": ["moxi-dev"]}),
    "sessions": ("moxi-sessions", ["moxi>=0.1,<0.2"], {}, {"dev": ["moxi-dev"]}),
    "ui": ("moxi-ui", ["moxi>=0.1,<0.2"], {"testing": ["pytest"]}, {"dev": ["moxi-dev"]}),
    "connector": ("moxi-connector", ["moxi>=0.1,<0.2"], {},
                  {"dev": ["moxi-dev", "moxi-ui[testing]"]}),
    "moxi-dev": ("moxi-dev", ["moxi", "moxi-publishing", "pytest"], {}, {}),
}


@pytest.fixture
def dev_repo(tmp_path):
    root = tmp_path / "d"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    write_workspace(root, DEV_LAYOUT)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    git(root, "switch", "-q", "-c", "work")
    return root


def test_picking_ignores_the_edges_to_the_check(dev_repo):
    commit_file(dev_repo, "packages/turns/src/moxi_turns/x.py")
    assert picked(dev_repo) == ["turns", "comms"]


def test_a_change_the_check_requires_picks_the_check_not_everything(dev_repo):
    commit_file(dev_repo, "packages/publishing/x.py")
    assert picked(dev_repo) == ["publishing", "moxi-dev"]


def test_another_dev_group_edge_still_picks(dev_repo):
    commit_file(dev_repo, "packages/ui/x.py")
    assert picked(dev_repo) == ["ui", "connector"]


# Dependency groups at the end and in the middle of a chain: cache's group takes launcher,
# the core's takes cache, and comms names cache in an extra and in a group.
EDGE_LAYOUT = {
    "moxi": ("moxi", [], {}, {"dev": ["moxi-cache"]}),
    "launcher": ("moxi-launcher", ["moxi"], {}, {}),
    "rounds": ("moxi-rounds", ["moxi", "moxi-launcher"], {}, {}),
    "cloud": ("moxi-cloud", ["moxi"], {"rounds": ["moxi-rounds"]}, {}),
    "cache": ("moxi-cache", ["moxi"], {}, {"dev": ["moxi-launcher"]}),
    "comms": ("moxi-comms", ["moxi"], {"cache": ["moxi-cache"]}, {"dev": ["moxi-cache"]}),
    "notes": ("moxi-notes", ["moxi", "moxi-comms"], {}, {}),
    "slots": ("moxi-slots", ["moxi"], {}, {}),
}


@pytest.fixture
def edges(tmp_path):
    write_workspace(tmp_path, EDGE_LAYOUT)
    packages = check.load_workspace(tmp_path)

    def of(name: str) -> list[str]:
        return [p.dir for p in check.pick(packages, [f"packages/{name}/x.py"],
                                          with_dependents=True)]

    return of


def test_a_package_reached_by_its_dev_group_is_picked_and_its_dependents_are_not(edges):
    # cache by its dev group; not comms, which takes cache, nor the core, whose dev group
    # takes it and which every package depends on.
    assert "cache" in edges("launcher")
    assert not {"moxi", "comms", "notes", "slots"} & set(edges("launcher"))


def test_dependencies_and_extras_carry_a_change_on(edges):
    assert edges("launcher") == ["launcher", "rounds", "cloud", "cache"]


def test_a_package_named_by_an_extra_and_a_dev_group_carries_a_change_on(edges):
    assert edges("cache") == ["moxi", "cache", "comms", "notes"]


def test_a_dev_group_naming_a_package_reached_through_others_is_picked(edges):
    # A change to the core reaches launcher by a dependency, whatever else names it.
    assert edges("moxi") == list(EDGE_LAYOUT)
    assert edges("rounds") == ["rounds", "cloud"]


def test_the_two_kinds_of_edge_are_read_apart(tmp_path):
    write_workspace(tmp_path, EDGE_LAYOUT)
    read = {p.dir: (p.requires, p.dev_requires) for p in check.load_workspace(tmp_path)}
    assert read["moxi"] == (frozenset(), {"moxi-cache"})
    assert read["cache"] == ({"moxi"}, {"moxi-launcher"})
    assert read["cloud"] == ({"moxi", "moxi-rounds"}, frozenset())
    assert read["comms"] == ({"moxi", "moxi-cache"}, frozenset())


def test_with_every_dev_group_naming_the_check_its_change_picks_every_package(dev_repo):
    commit_file(dev_repo, "packages/moxi-dev/x.py")
    assert picked(dev_repo) == list(DEV_LAYOUT)
    git(dev_repo, "reset", "-q", "--hard", "main")
    commit_file(dev_repo, "packages/moxi/x.py")
    assert picked(dev_repo) == list(DEV_LAYOUT)


@pytest.mark.parametrize("path", [".github/workflows/publishing.yml",
                                  ".github/workflows/release.yml"])
def test_a_workflow_publishings_tests_read_picks_publishing(dev_repo, path):
    commit_file(dev_repo, path)
    assert picked(dev_repo) == ["publishing", "moxi-dev"]


@pytest.mark.parametrize("path", [".github/workflows/check.yml",
                                  ".github/workflows/ci.yml",
                                  ".github/workflows/files.yml",
                                  ".github/workflows/queue.yml"])
def test_a_workflow_the_checks_tests_read_picks_the_check_alone(dev_repo, path):
    commit_file(dev_repo, path)
    assert picked(dev_repo) == ["moxi-dev"]


def test_another_github_path_picks_nothing(dev_repo):
    commit_file(dev_repo, ".github/workflows/other.yml")
    commit_file(dev_repo, ".github/dependabot.yml")
    assert picked(dev_repo) == []


def test_no_change_picks_nothing(repo):
    assert picked(repo) == []


def test_working_tree_changes_count_staged_unstaged_and_untracked(repo):
    (repo / "packages/cache/a.py").write_text("staged\n")
    git(repo, "add", "packages/cache/a.py")
    assert picked(repo) == ["cache", "comms"]
    (repo / "packages/turns/tests/test_it.py").write_text("# edited\n")   # unstaged
    assert picked(repo) == ["turns", "cache", "comms"]
    (repo / "packages/sessions/new.py").write_text("untracked\n")        # untracked
    assert picked(repo) == ["sessions", "turns", "cache", "comms"]


def test_ignored_files_do_not_count(repo):
    (repo / ".gitignore").write_text(".moxi-dev/\n")
    git(repo, "add", ".gitignore")
    git(repo, "commit", "-q", "-m", "ignore")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "work")
    (repo / ".moxi-dev" / "env-3.12").mkdir(parents=True)
    (repo / ".moxi-dev" / "env-3.12" / "f").write_text("x\n")
    assert picked(repo) == []


def test_only_the_commits_since_the_fork_count(repo):
    commit_file(repo, "packages/turns/x.py")
    git(repo, "switch", "-q", "main")
    commit_file(repo, "packages/moxi/later.py")     # main moved on after the fork
    git(repo, "switch", "-q", "work")
    assert picked(repo) == ["turns", "comms"]


def test_base_replaces_main(repo):
    commit_file(repo, "packages/turns/x.py")
    git(repo, "branch", "mark")
    commit_file(repo, "packages/sessions/y.py")
    assert picked(repo, base="mark") == ["sessions", "cache", "comms"]
    assert picked(repo) == ["sessions", "turns", "cache", "comms"]


def test_a_move_between_packages_picks_both(repo):
    commit_file(repo, "packages/turns/mod.py")
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "work")
    git(repo, "switch", "-q", "-c", "move")
    git(repo, "mv", "packages/turns/mod.py", "packages/sessions/mod.py")
    git(repo, "commit", "-q", "-m", "move")
    assert picked(repo) == ["sessions", "turns", "cache", "comms"]


def test_odd_file_names_are_read_whole(repo):
    # Windows refuses a tab in a file name; there the name keeps its spaces only.
    odd = "a name with spaces.py" if os.name == "nt" else "a name\twith tab.py"
    commit_file(repo, f"packages/sessions/{odd}")
    commit_file(repo, "packages/sessions/été.py")
    assert check.changed_paths(repo) == [f"packages/sessions/{odd}",
                                         "packages/sessions/été.py"]


def test_no_merge_base_is_a_clear_error(repo):
    with pytest.raises(check.CheckError, match="--base REV or --full"):
        check.changed_paths(repo, "no-such-branch")


def test_requirement_names_are_normalized():
    assert check.requirement_name("Moxi_Sessions[x]>=0.1; python_version>'3'") == "moxi-sessions"
    assert check.requirement_name("moxi.turns") == "moxi-turns"
    assert check.requirement_name("  ") is None


def declared_edges(root: Path) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """The edges each member's pyproject.toml declares to another member, read here apart
    from the check, as folders: those of its dependencies and extras, and those only its
    dependency groups name. An edge to the check counts for nothing."""
    members = tomllib.loads((root / "pyproject.toml").read_text())[
        "tool"]["uv"]["workspace"]["members"]

    def name(requirement: str) -> str:
        return re.sub(r"[-_.]+", "-", re.split(r"[\s\[;<>=!~(@,]", requirement.strip(),
                                               maxsplit=1)[0]).lower()

    read = {Path(member).name: tomllib.loads((root / member / "pyproject.toml").read_text())
            for member in members}
    dirs = {name(data["project"]["name"]): package_dir
            for package_dir, data in read.items()}
    run, dev = {}, {}
    for package_dir, data in read.items():
        project = data["project"]
        strings = list(project.get("dependencies", []))
        for extra in project.get("optional-dependencies", {}).values():
            strings += extra
        grouped = [entry for group in data.get("dependency-groups", {}).values()
                   for entry in group if isinstance(entry, str)]
        own = {"moxi-dev", name(project["name"])}
        run[package_dir] = {dirs[n] for n in set(map(name, strings)) - own if n in dirs}
        dev[package_dir] = {dirs[n] for n in set(map(name, grouped)) - own
                            if n in dirs} - run[package_dir]
    return run, dev


def reached_by(edges: dict[str, set[str]], start: set[str]) -> set[str]:
    """`start` and every folder with an edge to one of them, directly or through another."""
    reached = set(start)
    while more := {one for one, needs in edges.items() if needs & reached} - reached:
        reached |= more
    return reached


def declared_dependents(root: Path, package_dir: str) -> set[str]:
    """The folder, every one that reaches it by dependencies and extras, and each whose
    dependency groups name one of those."""
    run, dev = declared_edges(root)
    reached = reached_by(run, {package_dir})
    return reached | {one for one, needs in dev.items() if needs & reached}


def test_the_real_workspace_picks_by_the_same_rule():
    """The rule read against this repository's own pyproject files."""
    if not (REPO / "packages" / "sessions" / "pyproject.toml").is_file():
        pytest.skip("not run from the repository (an sdist has no workspace)")
    packages = check.load_workspace(REPO)
    dirs = [p.dir for p in packages]

    def of(path):
        return [p.dir for p in check.pick(packages, [path], with_dependents=True)]

    assert {"moxi", "sessions", "turns", "cache", "comms", "moxi-dev"} <= set(dirs)
    # A root path a package's tests read picks that package and its dependents, not every
    # package; the rest of .github none.
    memory_dependents = declared_dependents(REPO, "memory")
    assert "memory" in memory_dependents
    assert set(of("README.md")) == memory_dependents
    assert "publishing" in of(".github/workflows/release.yml")
    assert of(".github/workflows/ci.yml") == of(".github/workflows/queue.yml") == [
        "moxi-dev"]
    assert of(".github/workflows/check.yml") == ["moxi-dev"]
    assert of(".github/workflows/other.yml") == []
    # A sessions change picks sessions and every package that declares an edge to a
    # picked one, read here from the pyproject files themselves, so a dev group that
    # gains a member moves the expected set with it.
    sessions_dependents = declared_dependents(REPO, "sessions")
    assert {"sessions", "cache", "usage", "memory"} <= sessions_dependents
    assert set(of("packages/sessions/src/moxi_sessions/__init__.py")) == (
        sessions_dependents)
    assert of("packages/moxi/src/moxi/__init__.py") == dirs
    assert of("packages/moxi-dev/src/moxi_dev/check.py") == dirs
    assert of("uv.lock") == dirs
    # Every package lists moxi-dev in its dev group, so only the edges to it would have
    # carried publishing to every package.
    assert set(of("packages/turns/src/moxi_turns/__init__.py")) == declared_dependents(
        REPO, "turns")
    assert len(of("packages/publishing/src/moxi_publishing/__init__.py")) < len(dirs)
    assert "connector" in of("packages/ui/src/moxi_ui/__init__.py")


def test_only_what_lies_past_a_dependency_group_is_left_out_of_the_real_pick():
    """For a change in each package of this repository, the pick against the one that
    follows every edge, dependency groups too, from package to package. Each package left
    out has no dependency or extra that leads to the change, and is reached only past a
    package whose dependency group names one the pick followed."""
    packages = _real_workspace()
    run, dev = declared_edges(REPO)
    every_edge = {one: run[one] | dev[one] for one in run}
    for package in packages:
        if package.dist == check.CHECK_DIST:
            continue    # a change there picks every package
        changed = package.dir
        chosen = {p.dir for p in check.pick(packages, [f"packages/{changed}/src/x.py"],
                                            with_dependents=True)}
        carried = reached_by(run, {changed})
        assert carried <= chosen, changed
        # The dependency-group edges the pick stops at, `package -> what its group names`.
        stops = {f"{one} -> {needed}" for one in chosen - carried
                 for needed in dev[one] & carried}
        past = reached_by(every_edge, {changed}) - chosen
        assert not past or stops, changed
        # With those edges taken away nothing past them is reached, so each package left
        # out was reached through one of them.
        cut = {one: {needed for needed in needs if f"{one} -> {needed}" not in stops}
               for one, needs in every_edge.items()}
        assert reached_by(cut, {changed}) == carried, (changed, sorted(past), sorted(stops))


EVERY = "every package"


def closure_of(dirs: list[str]) -> str:
    """A table cell: the dependents' pick of a change inside these packages."""
    return "closure of " + ",".join(dirs)


# Each row: the changed paths, the touched pick, the dependents' pick.
PICK_TABLE = [
    (["uv.lock"], [], EVERY),
    (["pyproject.toml"], ["moxi", "moxi-dev"], EVERY),
    (["LICENSE"], ["moxi-dev"], EVERY),
    ([".gitignore"], ["moxi-dev"], EVERY),
    ([".gitattributes"], ["moxi-dev"], EVERY),
    ([".public-paths"], ["moxi-dev"], EVERY),
    ([".refs-allow"], ["moxi-dev"], EVERY),
    ([".residue-allow"], ["moxi-dev"], EVERY),
    (["SECURITY.md"], [], EVERY),
    (["package.json"], EVERY, EVERY),
    (["tools/web/client.d.ts"], ["ui", "moxi-dev"], EVERY),
    (["tools/web/build.mjs"], EVERY, EVERY),
    (["a-root-file-no-table-lists.txt"], EVERY, EVERY),
    (["packages/moxi/src/moxi/x.py"], ["moxi"], closure_of(["moxi"])),
    (["packages/moxi-dev/src/moxi_dev/x.py"], ["moxi-dev"], EVERY),
    (["packages/ui/src/moxi_ui/web/build-stamp.txt"], [], closure_of(["ui"])),
    (["packages/rounds/src/moxi_rounds/module.py"], ["rounds", "services"],
     closure_of(["rounds", "services"])),
    (["packages/rounds/src/moxi_rounds/x.py"], ["rounds"], closure_of(["rounds"])),
    (["README.md"], ["memory"], closure_of(["memory"])),
    ([".github/workflows/queue.yml"], ["moxi-dev"], ["moxi-dev"]),
    (["packages/memory/src/moxi_memory/x.py", "packages/launcher/src/moxi_launcher/x.py",
      "uv.lock"], ["launcher", "memory"], EVERY),
]


def _real_workspace() -> list[check.Package]:
    if not (REPO / "packages" / "sessions" / "pyproject.toml").is_file():
        pytest.skip("not run from the repository (an sdist has no workspace)")
    return check.load_workspace(REPO)


def _cell(packages, want) -> list[str]:
    dirs = [package.dir for package in packages]
    if want == EVERY:
        return dirs
    if isinstance(want, str):
        members = want.removeprefix("closure of ").split(",")
        paths = [f"packages/{member}/src/x.py" for member in members]
        return [p.dir for p in check.pick(packages, paths, with_dependents=True)]
    return [one for one in dirs if one in want]


@pytest.mark.parametrize(("paths", "touched", "wide"), PICK_TABLE,
                         ids=[" ".join(row[0]) for row in PICK_TABLE])
def test_the_real_workspace_picks_by_both_rules(paths, touched, wide):
    packages = _real_workspace()
    assert [p.dir for p in check.pick(packages, paths, with_dependents=False)] == _cell(
        packages, touched)
    assert [p.dir for p in check.pick(packages, paths, with_dependents=True)] == _cell(
        packages, wide)


def test_every_module_announcement_picks_the_declaration_readers_by_both_rules():
    packages = _real_workspace()
    announced = sorted(path.relative_to(REPO).as_posix()
                       for path in REPO.glob("packages/*/src/*/module.py"))
    assert "packages/rounds/src/moxi_rounds/module.py" in announced
    for path in announced:
        for with_dependents in (False, True):
            picked = [p.dir for p in check.pick(packages, [path],
                                                with_dependents=with_dependents)]
            assert {path.split("/")[1], *check.DECLARATION_READERS} <= set(picked), path


def test_the_table_has_a_row_for_every_root_reader():
    rows = {paths[0] for paths, _, _ in PICK_TABLE if len(paths) == 1}
    assert set(check.ROOT_READERS) <= rows


@pytest.mark.skipif(not (REPO / ".git").exists(),
                    reason="it lists the repository's files with git ls-files, and this copy "
                           "of them has no .git")
def test_a_ui_change_with_generated_declarations_and_stamps_picks_ui_and_the_check():
    packages = _real_workspace()
    stamps = sorted(
        path.relative_to(REPO).as_posix()
        for path in REPO.glob("packages/*/src/*/web/build-stamp.txt")
    )
    pages = stamp.web_packages(stamp._WorkTree(REPO).paths)
    assert stamps == sorted(stamp.stamp_path(name) for name in pages)
    paths = [f"packages/ui/web/src/changed-{number}.ts" for number in range(10)]
    paths += ["tools/web/client.d.ts", *stamps]
    assert [package.dir for package in check.pick(
        packages, paths, with_dependents=False
    )] == ["moxi-dev", "ui"]


# --- the steps -------------------------------------------------------------------------

def run_check(repo, runs, **kw):
    """The check over `repo` with `runs` as its step runner. The steps' tests pick as CI
    does, with the dependents, so a change in one package runs several suites; the
    touched pick has tests of its own."""
    kw.setdefault("env", {"PATH": "/usr/bin", "VIRTUAL_ENV": str(repo / ".venv")})
    kw.setdefault("plan", lambda package, work, members: [])
    kw.setdefault("with_dependents", True)
    return check.check(repo, run=runs, **kw)


STATIC_STOP = ("moxi-dev check: a static step failed, so the check stops before the "
               "packages' steps\n")
LINT_STOP = "moxi-dev check: a package's import rules failed, so the check runs no tests\n"
NOT_REACHED = ("| stamps not run | web not run | sync not run | starts pass | lint not run | "
               "no suites run | timed not run |")


def test_code_check_failures_are_recorded_and_stop_the_check(repo, monkeypatch, capsys):
    commit_file(repo, "packages/sessions/x.py")
    monkeypatch.setattr(check.refs, "scan", lambda root: [
        check.refs.Hit("packages/sessions/x.py", 1, "Gone")])
    monkeypatch.setattr(check.naming, "scan", lambda root: [
        check.naming.Hit("packages/sessions/x.py", 1, "MX1", "unit", "bad", "fix")])
    monkeypatch.setattr(check.ruff_check, "scan", lambda root: [
        check.ruff_check.Hit("packages/sessions/x.py", 1, 1, "N802", "bad name")])
    runs = Runs()
    result = run_check(repo, runs)
    assert (result.code == 1 and result.refs == "fail" and result.names == "fail"
            and result.ruff == "fail")
    # Every static step ran, then the check stopped: no stamps, sync, lint or suite.
    assert result.release == "pass" and result.machine == "pass"
    assert [cmd for cmd, _, _ in runs.calls] == [["uv", "lock", "--check"]]
    assert NOT_REACHED in result.line() and LINE.match(result.line())
    assert capsys.readouterr().out.endswith(STATIC_STOP)


def test_under_full_a_static_failure_still_runs_every_suite(repo, monkeypatch, capsys):
    monkeypatch.setattr(check.refs, "scan", lambda root: [
        check.refs.Hit("packages/sessions/x.py", 1, "Gone")])
    runs = Runs()
    result = run_check(repo, runs, full=True)
    assert result.code == 1 and result.refs == "fail" and result.sync == "pass"
    assert [name for name, _ in runs.suites()] == list(LAYOUT)
    assert STATIC_STOP not in capsys.readouterr().out


def test_with_nothing_picked_a_static_failure_reads_as_before(repo, monkeypatch, capsys):
    monkeypatch.setattr(check.refs, "scan", lambda root: [
        check.refs.Hit("README.md", 1, "Gone")])
    runs = Runs()
    result = run_check(repo, runs, with_dependents=False)
    assert result.code == 1 and result.refs == "fail"
    assert ("packages: none | lock pass | tags pass | refs fail" in result.line()
            and "| stamps skipped | web skipped | sync skipped | starts pass | lint not run | "
                "no suites run |" in result.line())
    assert STATIC_STOP not in capsys.readouterr().out


def test_only_runs_one_scanner_reads_the_whole_tree_and_filters_printing(tmp_path,
                                                                         monkeypatch,
                                                                         capsys):
    root = tmp_path / "root"
    root.mkdir()
    seen = []
    monkeypatch.setattr(check.refs, "scan", lambda given: seen.append(given) or [
        check.refs.Hit("packages/a/x.py", 1, "A"),
        check.refs.Hit("packages/b/y.py", 2, "B")])
    monkeypatch.setattr(check.naming, "scan", lambda root: pytest.fail("names ran"))
    assert check.only(root, "refs", ["packages/a"]) == 1
    out = capsys.readouterr().out
    assert "packages/a/x.py" in out and "packages/b/y.py" not in out
    assert seen == [root]


def test_only_ruff_runs_the_real_binary_and_filters_printing(tmp_path, monkeypatch, capsys):
    root = tmp_path / "ruff"
    root.mkdir()
    git(root, "init", "-q")
    (root / "pyproject.toml").write_text('''
[tool.ruff.lint]
select = ["N", "A", "FBT", "F821"]
ignore = ["N818"]
external = ["MX"]
''')
    for package in ("a", "b"):
        path = root / "packages" / package
        path.mkdir(parents=True)
        (path / "one.py").write_text("def choose(flag: bool):\n    return flag\n"
                                     "def gone():\n    return sys.argv\n")
    git(root, "add", "-A")
    monkeypatch.chdir(root)
    assert check.main(["--only", "ruff", "packages/a"]) == 1
    out = capsys.readouterr().out
    assert "packages/a/one.py:1: FBT001: ruff:" in out
    assert "packages/a/one.py:4: F821: ruff: Undefined name `sys`" in out
    assert "packages/b/one.py" not in out


def test_steps_run_in_order_from_the_right_places(repo):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs()
    result = run_check(repo, runs)
    assert result.code == 0
    lock, sync, *suites = runs.calls
    assert lock[0] == ["uv", "lock", "--check"] and lock[1] == repo
    env_dir = repo / ".moxi-dev" / "env-3.12"
    assert sync[0] == ["uv", "sync", "--locked", "--all-packages", "--all-extras",
                       "--all-groups", "--python", "3.12"]
    assert sync[1] == repo
    assert sync[2]["UV_PROJECT_ENVIRONMENT"] == str(env_dir)
    assert "VIRTUAL_ENV" not in lock[2] and "VIRTUAL_ENV" not in sync[2]
    assert [cwd for _, cwd, _ in suites] == [repo / "packages" / d
                                             for d in ("sessions", "cache", "comms")]
    for cmd, _, env in suites:
        assert cmd[:3] == [str(check.venv_program(env_dir, "python")), "-m", "pytest"]
        assert env["VIRTUAL_ENV"] == str(env_dir)
        assert env["PATH"].split(os.pathsep)[0] == str(check.venv_bin(env_dir))


def test_no_step_sets_a_pytest_tmp_root_or_basetemp(repo):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs()
    run_check(repo, runs, env={"PATH": "/usr/bin", "PYTEST_DEBUG_TEMPROOT": "/var/tmp"})
    for cmd, _, env in runs.calls:
        assert not any(arg.startswith("--basetemp") for arg in cmd)
        assert env.get("PYTEST_DEBUG_TEMPROOT") == "/var/tmp"


def test_every_suite_runs_under_an_explicit_worker_count(repo, monkeypatch):
    monkeypatch.setattr(check, "cpu_count", lambda: 6)
    runs = Runs()
    run_check(repo, runs, full=True)
    suites = runs.suites()
    assert len(suites) == len(LAYOUT)
    for _, cmd in suites:
        assert cmd[3:] == ["-n", "6", "--dist", "worksteal"]


def test_the_worker_count_is_capped_by_the_variable(repo, monkeypatch):
    monkeypatch.setattr(check, "cpu_count", lambda: 6)
    runs = Runs()
    run_check(repo, runs, full=True, env={"PATH": "/usr/bin", "MOXI_TEST_WORKERS": "3"})
    for _, cmd in runs.suites():
        assert cmd[3:] == ["-n", "3", "--dist", "worksteal"]


def test_every_suite_hands_out_its_tests_by_work_stealing(ignoring, browser_repo,
                                                         monkeypatch):
    monkeypatch.setattr(check, "cpu_count", lambda: 4)
    commit_file(ignoring, "packages/sessions/x.py")
    commands = []
    for root, kw in [(ignoring, {}), (ignoring, {"full": True}),
                     (ignoring, {"finding": ["L50"]}),
                     (browser_repo, {"full": True, "probe": Probe()})]:
        runs = Runs()
        run_check(root, runs, **kw)
        assert runs.suites(), kw
        commands += [cmd for _, cmd in runs.suites()]
    # a browser package's plan puts its own -m after the workers
    assert any("-m" in cmd[3:] for cmd in commands)
    for cmd in commands:
        assert cmd.count("--dist") == 1 and cmd.count("worksteal") == 1, cmd
        assert cmd[3:7] == ["-n", "4", "--dist", "worksteal"], cmd


def test_the_installed_xdist_runs_every_test_once_under_the_checks_scheduler(pytester):
    for name in ("a", "b", "c"):
        pytester.makepyfile(**{f"test_{name}": "\n".join(
            f"def test_{name}{i}():\n    pass\n" for i in range(4))})
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-p", "no:randomly",
                                           "-n", "2", *check.DIST_ARGS, timeout=180)
    assert result.ret == 0, result.outlines[-20:]
    result.assert_outcomes(passed=12)


@pytest.mark.parametrize("cpus, cap, want", [(0, "", "1"), (1, "", "1"), (2, "9", "2"),
                                             (8, "1", "1")])
def test_the_worker_count_is_never_zero(cpus, cap, want):
    env = {"MOXI_TEST_WORKERS": cap} if cap else {}
    assert check.worker_args(env, cpus=cpus) == ["-n", want]


def test_the_cpu_count_is_a_whole_number_of_one_or_more():
    assert check.cpu_count() >= 1


def test_the_suites_drop_what_could_make_them_serial(repo):
    runs = Runs()
    given_env = {"PATH": "/usr/bin", "PYTEST_XDIST_AUTO_NUM_WORKERS": "0",
               "PYTEST_ADDOPTS": "--pdb", "PYTEST_DEBUG_TEMPROOT": "/var/tmp"}
    run_check(repo, runs, full=True, env=given_env)
    lock, sync, *suites = runs.calls
    assert suites
    for _, _, env in suites:
        assert "PYTEST_XDIST_AUTO_NUM_WORKERS" not in env and "PYTEST_ADDOPTS" not in env
        assert env["PYTEST_DEBUG_TEMPROOT"] == "/var/tmp"


def test_the_suites_drop_every_selection_variable_the_kit_reads(repo):
    runs = Runs()
    given_env = {"PATH": "/usr/bin", **{name: "stray" for name in testing.SELECTION_ENV}}
    run_check(repo, runs, full=True, env=given_env)
    suites = [env for cmd, _, env in runs.calls if "pytest" in cmd]
    assert suites
    for env in suites:
        assert testing.SHARD_ENV not in env and testing.PART_ENV not in env
        assert env[testing.TIERS_ENV] == "all" and env[testing.TIMED_ENV] == "hold"
        assert all(env.get(name) != "stray" for name in testing.SELECTION_ENV)
    assert set(testing.SELECTION_ENV) <= set(check.SUITE_DROPPED_ENV)


def test_each_suite_and_nothing_else_runs_under_the_default_bound(repo):
    runs = Runs()
    run_check(repo, runs, full=True)
    assert [(name, bound) for name, bound in runs.bounds if bound is not None] == [
        (name, check.SUITE_BOUND_S) for name in LAYOUT]
    assert [cmd for (cmd, _, _), (_, bound) in zip(runs.calls, runs.bounds)
            if bound is None] == [cmd for cmd, _, _ in runs.calls if "pytest" not in cmd]
    assert check.SUITE_BOUND_S <= 900


def test_the_variable_sets_the_bound(repo):
    runs = Runs()
    run_check(repo, runs, full=True, env={"PATH": "/usr/bin",
                                          "MOXI_TEST_SUITE_BOUND_S": "1200"})
    assert {bound for _, bound in runs.bounds if bound is not None} == {1200.0}


@pytest.mark.parametrize("value", ["0", "-5", "ten", "nan", "inf"])
def test_a_bad_bound_stops_the_check(repo, value, capsys):
    runs = Runs()
    result = run_check(repo, runs, full=True, env={"MOXI_TEST_SUITE_BOUND_S": value})
    assert result.code == 2 and runs.calls == []
    assert "MOXI_TEST_SUITE_BOUND_S" in capsys.readouterr().err


def test_each_suite_is_told_where_and_when_to_write_its_stacks_and_an_in_time_run_keeps_none(
        repo):
    stale = repo / check.RUN_DIR / "cache.stacks"
    stale.mkdir(parents=True)
    (stale / "main-1.txt").write_text("old\n")
    runs = Runs()
    before = time.time()
    run_check(repo, runs, full=True, env={"PATH": "/usr/bin",
                                          "MOXI_TEST_SUITE_BOUND_S": "100"})
    for cmd, cwd, env in runs.calls:
        if "pytest" in cmd:
            assert env[testing.STACKS_ENV] == str(repo / check.RUN_DIR / f"{cwd.name}.stacks")
            assert env[testing.PARENT_PID_ENV] == str(os.getpid())
            at = float(env[testing.STACKS_AT_ENV])
            assert before + 90 - 1 <= at <= time.time() + 90 + 1
    assert not stale.exists()


def test_a_short_bound_writes_the_stacks_at_half_of_it(repo):
    runs = Runs()
    before = time.time()
    run_check(repo, runs, full=True, env={"PATH": "/usr/bin",
                                          "MOXI_TEST_SUITE_BOUND_S": "6"})
    ats = [float(env[testing.STACKS_AT_ENV]) for cmd, _, env in runs.calls if "pytest" in cmd]
    assert ats and all(before + 3 - 1 <= at <= time.time() + 3 + 1 for at in ats)


#: A package run that never ends: it starts a child that sleeps, notes the child's pid in
#: the file its argument names, writes one process's stacks and one empty file where the
#: kit would, and sleeps.
HANG = """\
import os, subprocess, sys, time
from pathlib import Path
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
Path(sys.argv[1]).write_text(str(child.pid))
stacks = Path(os.environ["MOXI_TEST_STACKS"])
stacks.mkdir(parents=True, exist_ok=True)
(stacks / "main-1.txt").write_text("Thread 0x1 (most recent call first):\\n")
(stacks / "gw0-2.txt").write_text("")
time.sleep(120)
"""


def _running(pid: int) -> bool:
    found = proc.identity(pid)
    return found is not None and proc.alive(found)


def test_a_package_run_past_its_bound_is_ended_with_its_tree_and_fails_alone(
        repo, tmp_path, capsys):
    pid_file = tmp_path / "child.pid"
    runs = Runs()

    def run(cmd, cwd, env, /, *, timeout_s=None):
        runs(cmd, cwd, env, timeout_s=timeout_s)
        if "pytest" in cmd and Path(cwd).name == "cache":
            return check._run([sys.executable, "-c", HANG, str(pid_file)], cwd, env,
                              timeout_s=timeout_s)
        return 0

    began = time.monotonic()
    result = run_check(repo, run, full=True,
                       env={**os.environ, "MOXI_TEST_SUITE_BOUND_S": "4"})
    took = time.monotonic() - began
    assert result.code == codes.TEMPFAIL == 75
    assert [(n, ok) for n, ok, _ in result.suites] == [
        (name, name != "cache") for name in LAYOUT]
    assert result.cut == ["cache"]
    assert re.search(r"\| moxi pass [\d.]+s, sessions pass [\d.]+s, turns pass [\d.]+s, "
                     r"cache fail [\d.]+s ended at its bound, comms pass", result.line())
    assert 4 <= took < 4 + 30
    stacks = repo / check.RUN_DIR / "cache.stacks"
    out = capsys.readouterr().out
    assert (f"moxi-dev check: cache: its tests ran past their 4 s bound, so the check "
            f"ended the run and every process under it and fails the package; the one "
            f"process still running then wrote its stacks to {stacks}") in out
    assert [path.name for path in stacks.iterdir()] == ["main-1.txt"]
    child = int(pid_file.read_text())
    wait_for(lambda: not _running(child), testing.PROC_WAIT_S,
             what="the run's child to be ended")


PARTIAL_REPORT = """\
import time

def test_a_failure_is_retained():
    assert "retained failure" == "different"

def test_z_never_finishes():
    time.sleep(120)
"""


#: The inner pytest run of the cut-run test, on its one file.
PARTIAL_RUN = [sys.executable, "-m", "pytest", "-p", "moxi_dev.testing", "-p", "no:cacheprovider",
               "-n", "0", "-q"]


def bound_after_start(start_s: float) -> float:
    """The shortest suite bound, 4 s at least, that gives a run twice the `start_s` an
    empty run of the same file took and a second more: the cut run's first test fails at
    once, and its second sleeps until the bound ends the run."""
    return max(4.0, math.ceil(2 * start_s) + 1.0)


def test_a_cut_pytest_run_keeps_and_prints_its_partial_failure_and_timings(
        repo, capfd):
    package = repo / "packages" / "cache"
    (package / "tests" / "test_partial_report.py").write_text(PARTIAL_REPORT)
    # A run of the same file that selects no test starts and collects the same: the time
    # it takes here sets the bound.
    began = time.monotonic()
    nothing = check._run([*PARTIAL_RUN, "-k", "no_test_has_this_name",
                          "tests/test_partial_report.py"], package,
                         check._base_env(os.environ), timeout_s=60)
    bound_s = bound_after_start(time.monotonic() - began)
    assert nothing == pytest.ExitCode.NO_TESTS_COLLECTED
    capfd.readouterr()
    runs = Runs()

    def run(cmd, cwd, env, /, *, timeout_s=None):
        runs(cmd, cwd, env, timeout_s=timeout_s)
        if "pytest" in cmd and Path(cwd).name == "cache":
            return check._run([*PARTIAL_RUN, "tests/test_partial_report.py"], cwd, env,
                              timeout_s=timeout_s)
        return 0

    result = run_check(repo, run, full=True,
                       env={**os.environ, "MOXI_TEST_SUITE_BOUND_S": f"{bound_s:g}"})
    assert result.code == 75 and result.cut == ["cache"]
    [journal] = testing.durations_journals(
        repo / check.RUN_DIR / "cache.durations.json")
    records = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
    failed = [record for record in records if record["outcome"] == "failed"]
    assert [record["nodeid"] for record in failed] == [
        "tests/test_partial_report.py::test_a_failure_is_retained"]
    assert failed[0]["phase"] == "call" and "retained failure" in failed[0]["failure"]
    assert all(isinstance(record["elapsed_s"], float) for record in records)
    out = capfd.readouterr().out
    assert f"failed phases recorded before the cut in {journal}" in out
    assert "test_a_failure_is_retained [call]" in out and "retained failure" in out
    assert "longest completed phases before the cut:" in out


#: A check whose cache package's run is a process that starts a sleeping child, notes
#: both pids in the file its second argument names, and sleeps. A third and fourth
#: argument, a signal's name and a disposition's (SIG_DFL, SIG_IGN), set that signal's
#: handling before the check starts, as a parent that ignores it would leave it.
SIGNALLED = """\
import os, sys
from pathlib import Path
from moxi_dev import check

TREE = (
    "import subprocess, sys, time, os\\n"
    "from pathlib import Path\\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\\n"
    "Path(sys.argv[1]).write_text(f'{os.getpid()} {child.pid}')\\n"
    "time.sleep(120)\\n")


def run(cmd, cwd, env, /, *, timeout_s=None):
    if "pytest" in cmd and Path(cwd).name == "cache":
        return check._run([sys.executable, "-c", TREE, sys.argv[2]], cwd, env,
                          timeout_s=timeout_s)
    return 0


if len(sys.argv) > 3:
    import signal
    signal.signal(getattr(signal, sys.argv[3]), getattr(signal, sys.argv[4]))
result = check.check(Path(sys.argv[1]), run=run, full=True, env=dict(os.environ),
                     plan=lambda package, work, members: [])
sys.exit(result.code)
"""


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows has no SIGHUP, and no SIGTERM to send: os.kill there "
                           "ends the process outright, which the test kit's parent watch "
                           "covers")
@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
def test_a_check_ended_by_a_signal_ends_the_package_run_under_way(repo, tmp_path, name):
    import signal

    pids_file = tmp_path / "pids"
    signum = getattr(signal, name)
    before = signal.signal(signum, signal.SIG_IGN)
    try:
        checker = subprocess.Popen(
            [sys.executable, "-c", SIGNALLED, str(repo), str(pids_file), name, "SIG_DFL"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        signal.signal(signum, before)
    try:
        wait_for(lambda: pids_file.exists() and " " in pids_file.read_text(),
                 testing.PROC_WAIT_S, what="the package run to start")
        run_pid, child = (int(one) for one in pids_file.read_text().split())
        checker.send_signal(signum)
        assert checker.wait(timeout=testing.PROC_WAIT_S) == 128 + signum
        wait_for(lambda: not _running(run_pid) and not _running(child), testing.PROC_WAIT_S,
                 what="the package run and its child to be ended")
    finally:
        checker.kill()
        checker.wait()
        for pid in (pids_file.read_text().split() if pids_file.exists() else ()):
            with contextlib.suppress(OSError):
                os.kill(int(pid), signal.SIGKILL)


def test_the_check_puts_back_the_signal_handlers_it_found(repo):
    import signal

    before = {one: signal.getsignal(one) for one in check.END_SIGNALS}
    run_check(repo, Runs(), full=True)
    assert {one: signal.getsignal(one) for one in check.END_SIGNALS} == before


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGHUP")
def test_a_check_started_ignoring_sighup_survives_it_and_its_run_goes_on(repo, tmp_path):
    import signal

    pids_file = tmp_path / "pids"
    checker = subprocess.Popen(
        [sys.executable, "-c", SIGNALLED, str(repo), str(pids_file), "SIGHUP", "SIG_IGN"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for(lambda: pids_file.exists() and " " in pids_file.read_text(),
                 testing.PROC_WAIT_S, what="the package run to start")
        run_pid, child = (int(one) for one in pids_file.read_text().split())
        checker.send_signal(signal.SIGHUP)
        with pytest.raises(subprocess.TimeoutExpired):
            checker.wait(timeout=1)
        assert _running(run_pid) and _running(child)
        checker.send_signal(signal.SIGTERM)
        assert checker.wait(timeout=testing.PROC_WAIT_S) == 128 + signal.SIGTERM
        wait_for(lambda: not _running(run_pid) and not _running(child), testing.PROC_WAIT_S,
                 what="the package run and its child to be ended")
    finally:
        checker.kill()
        checker.wait()
        for pid in (pids_file.read_text().split() if pids_file.exists() else ()):
            with contextlib.suppress(OSError):
                os.kill(int(pid), signal.SIGKILL)


def test_the_check_leaves_a_handler_python_did_not_install_in_place(repo, monkeypatch):
    import signal

    foreign = check.END_SIGNALS[0]
    getsignal, install = signal.getsignal, signal.signal
    installed = []

    def recording(signum, handler):                       # as Python's own does for one
        installed.append(signum)                          # it did not install: None back
        was = install(signum, handler)
        return None if signum == foreign else was

    monkeypatch.setattr(signal, "getsignal",
                        lambda signum: None if signum == foreign else getsignal(signum))
    monkeypatch.setattr(signal, "signal", recording)
    before = {one: getsignal(one) for one in check.END_SIGNALS}
    run_check(repo, Runs(), full=True)
    assert foreign not in installed
    assert {one: getsignal(one) for one in check.END_SIGNALS} == before


@pytest.mark.parametrize(("written", "said"), [
    (0, "none of its processes wrote its stacks"),
    (1, "the one process still running then wrote its stacks to {where}"),
    (3, "the 3 processes still running then wrote their stacks to {where}"),
])
def test_the_cut_line_says_how_many_processes_wrote_their_stacks(tmp_path, written, said):
    where = tmp_path / "cache.stacks"
    assert check.stacks_said(written, where) == said.format(where=where)


def test_a_run_ended_at_its_bound_with_no_stacks_says_so(repo, capsys):
    def run(cmd, cwd, env, /, *, timeout_s=None):
        if "pytest" in cmd and Path(cwd).name == "turns":
            raise subprocess.TimeoutExpired(cmd, timeout_s)
        return 0

    result = run_check(repo, run, full=True)
    assert result.code == 75 and result.cut == ["turns"]
    assert result.line().endswith("| exit 75")
    assert ("moxi-dev check: turns: its tests ran past their 900 s bound, so the check "
            "ended the run and every process under it and fails the package; none of its "
            "processes wrote its stacks") in capsys.readouterr().out


def _cut_at(*names):
    """A step runner whose suites in the `names` packages run past their bound."""
    def run(cmd, cwd, env, /, *, timeout_s=None):
        if "pytest" in cmd and Path(cwd).name in names:
            raise subprocess.TimeoutExpired(cmd, timeout_s)
        return 0
    return run


def test_a_check_whose_only_failures_are_runs_ended_at_their_bound_exits_75(repo):
    commit_file(repo, "packages/sessions/x.py")
    result = run_check(repo, _cut_at("sessions", "comms"))
    assert result.code == 75 and result.cut == ["sessions", "comms"]
    assert [(n, ok) for n, ok, _ in result.suites] == [
        ("sessions", False), ("cache", True), ("comms", False)]
    result = run_check(repo, _cut_at("cache"), packages=["cache"])
    assert result.code == 75 and result.cut == ["cache"]


def test_a_check_ended_only_at_its_bound_exits_moxis_try_again_later_code(repo, monkeypatch):
    monkeypatch.setattr(codes, "TEMPFAIL", 76)
    commit_file(repo, "packages/sessions/x.py")
    result = run_check(repo, _cut_at("cache"), packages=["cache"])
    assert result.code == 76 and result.line().endswith("| exit 76")


def test_a_test_failure_beside_a_run_ended_at_its_bound_exits_1(repo):
    commit_file(repo, "packages/sessions/x.py")
    cut = _cut_at("cache")

    def run(cmd, cwd, env, /, *, timeout_s=None):
        if "pytest" in cmd and Path(cwd).name == "comms":
            return 1
        return cut(cmd, cwd, env, timeout_s=timeout_s)

    result = run_check(repo, run)
    assert result.code == 1 and result.cut == ["cache"]
    assert result.line().endswith("| exit 1")


def test_a_failed_static_step_beside_a_run_ended_at_its_bound_exits_1(repo, monkeypatch):
    monkeypatch.setattr(check.refs, "scan", lambda root: [
        check.refs.Hit("packages/sessions/x.py", 1, "Gone")])
    result = run_check(repo, _cut_at("turns"), full=True)
    assert result.refs == "fail" and result.cut == ["turns"]
    assert result.code == 1


def test_a_failed_lint_beside_a_run_ended_at_its_bound_exits_1(repo):
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "lint-imports" and cwd.name == "moxi": 1})
    cut = _cut_at("turns")

    def run(cmd, cwd, env, /, *, timeout_s=None):
        cut(cmd, cwd, env, timeout_s=timeout_s)
        return runs(cmd, cwd, env, timeout_s=timeout_s)

    result = run_check(repo, run, full=True, plan=_one_rule)
    assert "lint fail (moxi)" in result.line() and result.cut == ["turns"]
    assert result.code == 1


@pytest.mark.parametrize("value", ["0", "-2", "two", "1.5"])
def test_a_bad_worker_cap_stops_the_check(repo, value, capsys):
    runs = Runs()
    result = run_check(repo, runs, full=True, env={"MOXI_TEST_WORKERS": value})
    assert result.code == 2 and runs.calls == []
    assert "MOXI_TEST_WORKERS" in capsys.readouterr().err


def test_full_picks_every_package_without_reading_changes(repo):
    runs = Runs()
    result = run_check(repo, runs, full=True, base="no-such-branch")
    assert result.code == 0
    assert [name for name, _ in runs.suites()] == list(LAYOUT)


def test_a_failing_package_fails_the_check_and_the_rest_still_run(repo):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs({lambda cmd, cwd: "pytest" in cmd and cwd.name == "cache": 1})
    result = run_check(repo, runs)
    assert result.code == 1
    assert [name for name, _ in runs.suites()] == ["sessions", "cache", "comms"]
    assert [(n, ok) for n, ok, _ in result.suites] == [
        ("sessions", True), ("cache", False), ("comms", True)]


def test_no_tests_collected_is_not_a_pass(repo):
    runs = Runs({lambda cmd, cwd: "pytest" in cmd: 5})
    assert run_check(repo, runs, full=True).code == 1


def test_a_stale_lock_stops_before_the_sync(repo):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs({lambda cmd, cwd: cmd[:2] == ["uv", "lock"]: 1})
    result = run_check(repo, runs)
    assert result.code == 1 and len(runs.calls) == 1
    assert ("lock fail | tags not run | refs not run | names not run | ruff not run | "
            "release not run | pronouns not run | machine not run | "
            "times not run | reads not run | stamps not run | web not run | sync not run | "
            "starts not run | lint not run") in result.line()


def _no_whole_tree_step(monkeypatch):
    """Make every whole-tree step fail loudly if it runs."""
    def ran(*args, **kw):
        raise AssertionError("a whole-tree step ran")
    for module in (tags, check.refs, check.naming, check.ruff_check,
                   check.pronouns, check.machine_text, check.reads):
        monkeypatch.setattr(module, "scan", ran)
    monkeypatch.setattr(check, "_stamps", ran)
    monkeypatch.setattr(check, "_web", ran)


def _one_rule(package, work, members):
    return [check.lint.Command("rules", ["lint-imports", "--config", "c"])]


PACKAGE_SKIPS = ("lock not run | tags not run | refs not run | names not run | "
                 "ruff not run | release not run | pronouns not run | "
                 "machine not run | times not run | reads not run | stamps not run | "
                 "web not run | sync pass | starts not run | lint pass")


def test_package_keeps_only_the_named_picked_packages_and_runs_their_steps(
        repo, monkeypatch):
    commit_file(repo, "packages/sessions/x.py")
    _no_whole_tree_step(monkeypatch)
    runs = Runs()
    result = run_check(repo, runs, packages=["comms", "sessions"], plan=_one_rule)
    assert result.code == 0
    assert result.packages == ["sessions", "comms"]
    sync, *rest = runs.calls
    assert sync[0][:3] == ["uv", "sync", "--locked"]
    assert [(Path(cmd[0]).stem, cwd.name) for cmd, cwd, _ in rest] == [
        ("lint-imports", "sessions"), ("lint-imports", "comms"),
        ("python", "sessions"), ("python", "comms")]
    assert result.lint == [("sessions", True), ("comms", True)]
    assert PACKAGE_SKIPS in result.line() and LINE.match(result.line())


def test_a_package_the_change_does_not_pick_exits_2(repo, monkeypatch, capsys):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs()
    result = run_check(repo, runs, packages=["sessions", "turns"])
    assert result.code == 2 and runs.calls == []
    assert ("moxi-dev check: --package turns: the change does not pick it\n"
            in capsys.readouterr().err)


def test_package_with_full_keeps_the_named_package(repo, monkeypatch):
    _no_whole_tree_step(monkeypatch)
    runs = Runs()
    result = run_check(repo, runs, full=True, with_dependents=False, packages=["turns"])
    assert result.code == 0 and result.packages == ["turns"]
    assert [name for name, _ in runs.suites()] == ["turns"]
    assert runs.calls[-1][2][testing.TIERS_ENV] == "all"


def test_package_with_or_without_the_dependents_keeps_the_named_package(
        repo, monkeypatch, capsys):
    commit_file(repo, "packages/sessions/x.py")
    _no_whole_tree_step(monkeypatch)
    # Without the dependents cache is not picked. (This runs first: a check leaves its
    # run folder in the tree, which then picks every package.)
    result = run_check(repo, Runs(), with_dependents=False, packages=["cache"])
    assert result.code == 2
    assert "--package cache: the change does not pick it" in capsys.readouterr().err
    runs = Runs()
    result = run_check(repo, runs, packages=["cache"])
    assert result.code == 0 and result.packages == ["cache"]
    assert [name for name, _ in runs.suites()] == ["cache"]


def test_a_failed_lint_under_package_still_stops_before_the_suites(repo, monkeypatch):
    commit_file(repo, "packages/sessions/x.py")
    _no_whole_tree_step(monkeypatch)
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "lint-imports": 1})
    result = run_check(repo, runs, packages=["sessions"], plan=_one_rule)
    assert result.code == 1 and runs.suites() == []
    assert "| lint fail (sessions) |" in result.line()


@pytest.mark.parametrize("args", [["--static"], ["--only", "refs"], ["--pick"]])
def test_package_takes_no_mode_that_runs_no_package_step(repo, monkeypatch, capsys, args):
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(["--package", "turns", *args])
    assert stop.value.code == 2
    assert ("--package cannot be combined with --static, --only or --pick"
            in capsys.readouterr().err)
    assert runs.calls == []


def test_main_passes_every_package_to_the_check(repo, monkeypatch):
    seen = []
    monkeypatch.setattr(check, "check", lambda root, **kw: seen.append(kw) or check.Result())
    monkeypatch.chdir(repo)
    check.main(["--with-dependents", "--base", "main", "--package", "turns",
                "--package", "comms", "--finding", "L1"])
    check.main(["--full", "--package", "turns"])
    check.main([])
    assert seen[0]["packages"] == ["turns", "comms"] and seen[0]["named"] == []
    assert seen[1]["packages"] == [] and seen[1]["named"] == ["turns"]
    assert seen[2]["packages"] == [] and seen[2]["named"] == []


def test_a_failed_sync_runs_no_suite(repo):
    runs = Runs({lambda cmd, cwd: cmd[:2] == ["uv", "sync"]: 1})
    result = run_check(repo, runs, full=True)
    assert result.code == 1 and runs.suites() == []


def test_nothing_picked_checks_the_lock_and_passes(repo):
    runs = Runs()
    result = run_check(repo, runs)
    assert result.code == 0
    assert [cmd for cmd, _, _ in runs.calls] == [["uv", "lock", "--check"]]
    assert ("packages: none | lock pass | tags pass | refs pass | names pass | ruff pass | "
            "release pass | pronouns pass | machine pass | times pass "
            "| reads pass | stamps none | web skipped | sync skipped | starts pass | lint not run | "
            "no suites run") \
        in result.line()


# --- the tag check and the lint -------------------------------------------------------

def test_a_tag_fails_the_check_and_stops_it_before_the_packages(repo, capsys):
    tag = "[B5]"
    commit_file(repo, "packages/sessions/x.py", f"# see {tag}\n")
    runs = Runs()
    result = run_check(repo, runs)
    assert result.code == 1 and result.tags == "fail" and result.refs == "pass"
    assert runs.suites() == [] and NOT_REACHED in result.line()
    out = capsys.readouterr().out
    assert f"moxi-dev check: packages/sessions/x.py:1: tag {tag!r}" in out
    assert out.endswith(STATIC_STOP)



def test_the_release_step_runs_whatever_the_change_picks(repo, capsys):
    # A CHANGELOG with no Unreleased, committed: no change since `--base HEAD` picks turns.
    commit_file(repo, "packages/turns/CHANGELOG.md", "# Changelog\n\n## 0.1.0 (2026-01-01)\n")
    runs = Runs()
    result = run_check(repo, runs, base="HEAD")
    assert result.code == 1 and result.release == "fail"
    assert ("| packages: none | lock pass | tags pass | refs pass | names pass | ruff pass | "
            "release fail |") in result.line()
    assert ("moxi-dev check: packages/turns: CHANGELOG.md: has no ## Unreleased heading; "
            "add ## Unreleased") in capsys.readouterr().out


def bump_sessions(repo: Path) -> None:
    """Commit sessions' version raised to 0.1.1, as a build that bumps would."""
    manifest = repo / "packages/sessions/pyproject.toml"
    commit_file(repo, "packages/sessions/pyproject.toml",
                manifest.read_text().replace('version = "0.1.0"', 'version = "0.1.1"'))


def test_a_scoped_check_refuses_a_version_changed_since_the_fork(repo, capsys):
    bump_sessions(repo)
    result = run_check(repo, Runs())
    assert result.code == 1 and result.release == "fail"
    assert ("moxi-dev check: packages/sessions: project.version: 0.1.0 at the fork, 0.1.1 "
            "here; a build leaves the version alone") in capsys.readouterr().out


def test_a_scoped_check_lets_a_release_commit_change_the_version(repo):
    bump_sessions(repo)
    commit_file(repo, "packages/sessions/CHANGELOG.md",
                "# Changelog\n\n## Unreleased\n\n## 0.1.1 (2026-02-01)\n\n- next\n\n"
                "## 0.1.0 (2026-01-01)\n\n- The first release.\n")
    result = run_check(repo, Runs())
    assert result.code == 0 and result.release == "pass"


LOG = "packages/sessions/CHANGELOG.md"


@pytest.fixture
def released_since(repo):
    """`repo` with a CHANGELOG line on `work` and, on `main`, a release cut since `work`
    left it; the commit `work` left it at and main's tip."""
    commit_file(repo, ".gitattributes", "packages/*/CHANGELOG.md merge=union\n")
    commit_file(repo, LOG, (repo / LOG).read_text().replace(
        "## Unreleased\n", "## Unreleased\n\n- built\n"))
    fork = git(repo, "merge-base", "main", "HEAD").strip()
    git(repo, "switch", "-q", "main")
    commit_file(repo, LOG, (repo / LOG).read_text().replace(
        "## Unreleased\n", "## Unreleased\n\n## 0.1.1 (2026-02-01)\n\n- landed\n"))
    target = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "switch", "-q", "work")
    return fork, target


def lands(target: str) -> str:
    return ("moxi-dev check: packages/sessions: CHANGELOG.md: the line '- built' lands under "
            f"## 0.1.1 (2026-02-01) once merged with the target {target[:12]}, which released "
            "that version; the line belongs under ## Unreleased of the target")


def test_a_scoped_check_refuses_a_changelog_line_a_release_on_the_base_would_take(
        repo, released_since, capsys):
    result = run_check(repo, Runs())
    assert result.code == 1 and result.release == "fail"
    assert lands(released_since[1]) in capsys.readouterr().out


def test_a_wrong_line_the_target_holds_is_not_held_against_a_merge_onto_it(
        repo, released_since, capsys):
    """As a merge queue checks a batch it carries onto a target that moved: `--base` the
    commit the batch was built on, `--target` the one it lands on."""
    _, base = released_since
    git(repo, "switch", "-q", "main")
    commit_file(repo, LOG, (repo / LOG).read_text().replace("- landed\n",
                                                            "- landed\n- misplaced\n"))
    git(repo, "switch", "-q", "-c", "carry")
    commit_file(repo, "packages/sessions/new.txt", "the batch's change\n")
    run_check(repo, Runs(), base=base)
    assert "the line '- misplaced' lands under" in capsys.readouterr().out
    run_check(repo, Runs(), base=base, target="main")
    out = capsys.readouterr().out
    assert " lands under " not in out and "--target main" not in out


def test_a_check_based_on_the_merge_base_reads_the_release_on_its_target(
        repo, released_since, capsys):
    fork, target = released_since
    assert run_check(repo, Runs(), base=fork).release == "pass"
    capsys.readouterr()
    result = run_check(repo, Runs(), base=fork, target="main")
    assert result.code == 1 and result.release == "fail"
    assert lands(target) in capsys.readouterr().out


@pytest.mark.parametrize("target", ["no-such-branch", "apart"])
def test_a_target_that_cant_be_read_is_said_and_the_base_is_used(
        repo, released_since, capsys, target):
    # `apart` shares no history with HEAD, as a shallow clone's branches may not.
    made = git(repo, "commit-tree", "-m", "apart", "HEAD^{tree}").strip()
    git(repo, "branch", "apart", made)
    fork, _ = released_since
    assert run_check(repo, Runs(), base=fork, target=target).release == "pass"
    why = {"no-such-branch": "names no commit here",
           "apart": "shares no history with HEAD here"}[target]
    assert (f"moxi-dev check: --target {target} {why}, so CHANGELOG lines are compared with "
            f"--base {fork} instead") in capsys.readouterr().out


def test_a_target_git_fails_to_compare_is_said_with_gits_words_and_the_base_is_used(
        repo, released_since, monkeypatch, capsys):
    # As where a commit between the two is missing from the repository.
    fork, target = released_since
    ask = gitcalls.ask

    def failing(root, *args, **options):
        if args == ("merge-base", target, "HEAD"):
            return moxi_git.Answer(("git", *args), moxi_git.FAILED, 128, b"",
                                   b"error: Could not read it\nfatal: no such commit\n", 600.0)
        return ask(root, *args, **options)

    monkeypatch.setattr(gitcalls, "ask", failing)
    assert run_check(repo, Runs(), base=fork, target="main").release == "pass"
    out = capsys.readouterr().out
    assert ("moxi-dev check: --target main can't be compared with HEAD here (error: Could not "
            "read it fatal: no such commit), so CHANGELOG lines are compared with "
            f"--base {fork} instead") in out
    assert "shares no history" not in out


def test_a_copy_of_the_target_older_than_the_base_is_said_and_not_used(
        repo, released_since, capsys):
    fork, _ = released_since
    git(repo, "branch", "behind", fork)
    # A line another change put under a version `behind` dates: the base has it.
    git(repo, "switch", "-q", "main")
    commit_file(repo, LOG, (repo / LOG).read_text().replace(
        "## 0.1.0 (2026-01-01)\n", "## 0.1.0 (2026-01-01)\n\n- theirs\n"))
    git(repo, "switch", "-q", "work")
    git(repo, "merge", "-q", "--no-edit", "main")
    run_check(repo, Runs(), base="main", target="behind")
    out = capsys.readouterr().out
    assert "moxi-dev check: --target behind is older here than --base, so" in out
    assert " lands under " not in out


@pytest.mark.parametrize("mode", [{"full": True}, {"static": True}])
def test_full_and_static_compare_nothing_with_a_fork(repo, mode):
    bump_sessions(repo)
    result = run_check(repo, Runs(), **mode)
    assert result.release == "pass"


def test_a_release_problem_fails_the_check_and_stops_it_before_the_packages(repo, capsys):
    commit_file(repo, "packages/sessions/README.md", "See [the guide](docs/guide.md).\n")
    runs = Runs()
    result = run_check(repo, runs)
    assert result.code == 1 and result.release == "fail" and result.tags == "pass"
    assert result.pronouns == "pass" and result.machine == "pass"
    assert runs.suites() == [] and NOT_REACHED in result.line()
    assert "packages/sessions: README.md:1: links to docs/guide.md" in capsys.readouterr().out


def test_the_release_step_lists_operating_system_classifier_exceptions(repo, capsys):
    manifest = repo / "packages/sessions/pyproject.toml"
    text = manifest.read_text().replace(
        '    "Operating System :: MacOS",\n'
        '    "Operating System :: Microsoft :: Windows",\n', "")
    text += ("\n[tool.moxi-dev.operating-system-classifier-exception]\n"
             'reason = "Linux is the only supported system."\n'
             'pointer = "issue-123"\n')
    manifest.write_text(text)
    result = run_check(repo, Runs())
    assert result.code == 0 and result.release == "pass"
    assert ("moxi-dev check: packages/sessions: operating-system classifier exception: "
            "Linux is the only supported system.; pointer: issue-123\n") \
        in capsys.readouterr().out


def test_each_lint_command_runs_in_the_check_s_env(repo):
    commit_file(repo, "packages/sessions/x.py")
    seen = []

    def plan(package, work, members):
        seen.append((package, work, list(members)))
        return [check.lint.Command("one", ["lint-imports", "--config", "c"], ["here"]),
                check.lint.Command("two", ["deptry", "."])]

    runs = Runs()
    result = run_check(repo, runs, plan=plan,
                       env={"PATH": "/usr/bin", "PYTHONPATH": "/stray"})
    assert result.code == 0 and "| lint pass |" in result.line()
    env_dir = repo / ".moxi-dev" / "env-3.12"
    members = [repo / "packages" / d for d in LAYOUT]
    assert seen == [(repo / "packages" / d, repo / ".moxi-dev" / "lint" / d, members)
                    for d in ("sessions", "cache", "comms")]
    linted = [(cmd, cwd, env) for cmd, cwd, env in runs.calls if "pytest" not in cmd
              and cmd[0] != "uv"]
    assert [(cmd[0], cwd.name) for cmd, cwd, _ in linted] == [
        (str(check.venv_program(env_dir, tool)), d) for d in ("sessions", "cache", "comms")
        for tool in ("lint-imports", "deptry")]
    assert linted[0][2]["PYTHONPATH"] == "here" and "PYTHONPATH" not in linted[1][2]
    assert linted[0][2]["VIRTUAL_ENV"] == str(env_dir)
    last_lint = max(i for i, call in enumerate(runs.calls) if call in linted)
    first_suite = min(i for i, (cmd, _, _) in enumerate(runs.calls) if "pytest" in cmd)
    assert last_lint < first_suite


def _failing_lint(package, work, members):
    if package.name == "cache":
        raise check.lint.LintError("no announcement")
    return [check.lint.Command("one", ["deptry", "."])]


def test_a_lint_failure_fails_the_check_after_every_lint_and_runs_no_suite(repo, capsys):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "deptry" and cwd.name == "comms": 1})
    result = run_check(repo, runs, plan=_failing_lint)
    assert result.code == 1
    assert "| lint fail (cache, comms) | no suites run | timed not run |" in result.line()
    assert runs.suites() == []
    assert capsys.readouterr().out.endswith(LINT_STOP)


def test_under_full_a_lint_failure_still_runs_every_suite(repo, capsys):
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "deptry" and cwd.name == "comms": 1})
    result = run_check(repo, runs, plan=_failing_lint, full=True)
    assert result.code == 1 and "| lint fail (cache, comms) |" in result.line()
    assert [name for name, _ in runs.suites()] == list(LAYOUT)
    assert LINT_STOP not in capsys.readouterr().out


def test_a_package_with_no_lint_commands_is_left_out(repo):
    commit_file(repo, "packages/sessions/x.py")
    result = run_check(repo, Runs())
    assert result.code == 0 and "| lint none |" in result.line()


def test_a_failed_sync_runs_no_lint(repo):
    runs = Runs({lambda cmd, cwd: cmd[:2] == ["uv", "sync"]: 1})
    calls = []
    result = run_check(repo, runs, full=True, plan=lambda *a: calls.append(a) or [])
    assert calls == [] and "| sync fail | starts pass | lint not run |" in result.line()


def test_the_real_plan_runs_over_the_real_layout(repo):
    """Without a stand-in plan, each package whose required module has no announcement
    fails its lint with a reason, and the rest still lint."""
    commit_file(repo, "packages/sessions/x.py")
    result = check.check(repo, run=Runs(), env={"PATH": "/usr/bin"}, with_dependents=True)
    assert "| lint fail (cache, comms) |" in result.line()
    assert (repo / ".moxi-dev" / "lint" / "sessions" / "importlinter.toml").is_file()


# --- browser tests ---------------------------------------------------------------------

# A page-shell package whose testing extra brings Playwright, a module whose dev group
# asks for that extra, and a package with neither.
BROWSER_LAYOUT = {
    "ui": ("moxi-ui", [], {"testing": ["pytest>=8", "playwright>=1.50,<2"]},
           {"dev": ["pytest", "moxi-ui[testing]"]}),
    "mod": ("moxi-mod", [], {}, {"dev": ["pytest", "Moxi_UI[ Testing ]>=0.1"]}),
    "plain": ("moxi-plain", [], {}, {"dev": ["pytest", "moxi-ui>=0.1"]}),
}


@pytest.fixture
def browser_repo(tmp_path):
    root = tmp_path / "b"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    write_workspace(root, BROWSER_LAYOUT)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    return root


class Probe:
    """The Chromium probe's stand-in: answers `why` (None: it starts), counting calls."""

    def __init__(self, why=None):
        self.why = why
        self.calls = []

    def __call__(self, python, env):
        self.calls.append((Path(python), dict(env)))
        return self.why


def test_a_package_drives_a_browser_when_it_asks_for_playwright_or_ui_testing(browser_repo):
    browser = {p.dir: p.browser for p in check.load_workspace(browser_repo)}
    assert browser == {"ui": True, "mod": True, "plain": False}
    assert check.requirement_extras("moxi-ui[testing, Other_X]>=1") == {"testing", "other-x"}
    assert check.requirement_extras("moxi-ui>=1") == frozenset()


def test_the_browser_tiers_are_the_plain_runs_less_the_browser():
    from moxi_dev.testing import TIERS

    assert check.WITH_BROWSER == " and ".join(f"not {t}" for t in TIERS if t != "browser")


def test_with_chromium_a_browser_package_runs_its_browser_tests_in_its_suite(browser_repo,
                                                                            monkeypatch):
    monkeypatch.setattr(check, "cpu_count", lambda: 4)
    runs, probe = Runs(), Probe()
    result = run_check(browser_repo, runs, full=True, probe=probe)
    assert result.code == 0
    suites = dict(runs.suites())
    browser = ["-n", "4", "--dist", "worksteal", "-m", check.WITH_BROWSER]
    assert suites["ui"][3:] == browser
    assert suites["mod"][3:] == browser
    assert suites["plain"][3:] == ["-n", "4", "--dist", "worksteal"]
    # One probe, with the check's own python and the suites' environment.
    env_dir = browser_repo / ".moxi-dev" / "env-3.12"
    assert [python for python, _ in probe.calls] == [check.venv_program(env_dir, "python")]
    assert probe.calls[0][1]["VIRTUAL_ENV"] == str(env_dir)
    assert "without its browser tests" not in result.line()


def test_a_suite_that_runs_browser_tests_takes_at_most_the_browser_workers(browser_repo,
                                                                          monkeypatch):
    assert check.BROWSER_WORKERS == 6
    monkeypatch.setattr(check, "cpu_count", lambda: 16)
    for workers, probe, want in [("8", Probe(), {"ui": "6", "mod": "6", "plain": "8"}),
                                 ("8", Probe("no chromium"),
                                  {"ui": "8", "mod": "8", "plain": "8"}),
                                 ("4", Probe(), {"ui": "4", "mod": "4", "plain": "4"})]:
        runs = Runs()
        result = run_check(browser_repo, runs, full=True, probe=probe,
                           env={"PATH": "/usr/bin", "MOXI_TEST_WORKERS": workers})
        assert result.code == 0
        got = {name: cmd[3:7] for name, cmd in runs.suites()}
        assert got == {name: ["-n", n, *check.DIST_ARGS] for name, n in want.items()}, \
            (workers, probe.why)


def test_without_chromium_the_browser_tests_are_left_out_with_a_line_saying_why(
        browser_repo, capsys):
    runs, probe = Runs(), Probe("Executable doesn't exist at /x/chrome")
    result = run_check(browser_repo, runs, full=True, probe=probe)
    assert result.code == 0
    for cmd, cwd, env in runs.calls:
        if "pytest" in cmd:
            assert "-m" not in cmd[3:]
            # Not even --full puts them back.
            want = None if cwd.name == "plain" else "browser"
            assert env.get(testing.LEAVE_OUT_ENV) == want, cwd.name
    err = capsys.readouterr().err
    for name in ("ui", "mod"):
        assert (f"moxi-dev check: {name}'s browser tests are left out: Playwright's "
                f"Chromium can't start here (Executable doesn't exist at /x/chrome)") in err
    assert "plain's browser" not in err
    match = LINE.match(result.line())
    assert match, result.line()
    assert re.fullmatch(r"ui pass \d+\.\d+s without its browser tests, "
                        r"mod pass \d+\.\d+s without its browser tests, "
                        r"plain pass \d+\.\d+s", match["suites"])


def test_without_chromium_a_marked_test_outside_a_browser_named_file_is_left_out(
        browser_repo, capsys):
    marked = browser_repo / "packages" / "plain" / "tests" / "test_it.py"
    marked.write_text("""\
import pytest

@pytest.mark.browser
def test_it():
    pass
""")
    runs = Runs()

    result = run_check(browser_repo, runs, full=True,
                       probe=Probe("Executable doesn't exist at /x/chrome"))

    assert result.code == 0
    plain_env = next(env for cmd, cwd, env in runs.calls
                     if "pytest" in cmd and cwd.name == "plain")
    assert plain_env[testing.LEAVE_OUT_ENV] == "browser"
    assert "plain" in result.no_browser
    assert "plain's browser tests are left out" in capsys.readouterr().err


def test_with_chromium_a_package_found_by_its_marker_alone_keeps_every_worker(
        browser_repo, monkeypatch):
    (browser_repo / "packages" / "plain" / "tests" / "test_it.py").write_text("""\
import pytest

@pytest.mark.browser
def test_it():
    pass
""")
    monkeypatch.setattr(check, "cpu_count", lambda: 16)
    loaded = {p.dir: (p.browser, p.declares_browser)
              for p in check.load_workspace(browser_repo)}
    assert loaded == {"ui": (True, True), "mod": (True, True), "plain": (True, False)}
    runs = Runs()

    result = run_check(browser_repo, runs, full=True, probe=Probe(),
                       env={"PATH": "/usr/bin", "MOXI_TEST_WORKERS": "8"})

    assert result.code == 0
    suites = dict(runs.suites())
    assert suites["plain"][3:] == ["-n", "8", *check.DIST_ARGS, "-m", check.WITH_BROWSER]
    assert suites["ui"][3:] == ["-n", "6", *check.DIST_ARGS, "-m", check.WITH_BROWSER]


def test_no_browser_package_picked_means_no_probe(browser_repo):
    git(browser_repo, "switch", "-q", "-c", "work")
    commit_file(browser_repo, "packages/plain/x.py")
    runs, probe = Runs(), Probe("not reached")
    result = run_check(browser_repo, runs, probe=probe)
    assert result.code == 0 and probe.calls == []
    assert [name for name, _ in runs.suites()] == ["plain"]


def test_a_failed_sync_runs_no_probe(browser_repo):
    runs, probe = Runs({lambda cmd, cwd: cmd[:2] == ["uv", "sync"]: 1}), Probe()
    run_check(browser_repo, runs, full=True, probe=probe)
    assert probe.calls == []


def test_the_probe_says_why_chromium_cant_start(tmp_path):
    fake = program(tmp_path, "python", code=1, stderr=(
        "Traceback (most recent call last):", "No module named 'playwright'"))
    assert check.chromium_probe(fake, {"PATH": "/usr/bin:/bin"}) == "No module named 'playwright'"
    good = program(tmp_path, "good")
    assert check.chromium_probe(good, {"PATH": "/usr/bin:/bin"}) is None
    assert "could not run" in check.chromium_probe(tmp_path / "missing", {})


def test_the_real_workspace_finds_declared_and_marked_browser_packages():
    if not (REPO / "packages" / "ui" / "pyproject.toml").is_file():
        pytest.skip("not run from the repository (an sdist has no workspace)")
    found = [p for p in check.load_workspace(REPO) if p.browser]
    # The page packages known here, not all of them: the next one joins without a change.
    declared = set()
    for package in found:
        data = tomllib.loads((package.path / "pyproject.toml").read_text())
        if any(check.requirement_name(r) == "moxi-ui"
               and "testing" in check.requirement_extras(r)
               for r in check._requirement_strings(data)):
            declared.add(package.dir)
    assert {"cache", "comms", "ui"} <= declared
    assert "moxi-dev" in {package.dir for package in found}
    assert "pytest.mark.browser" in (
        REPO / "packages" / "moxi-dev" / "tests" / "test_temp_kit.py").read_text()


# --- the built web files ---------------------------------------------------------------

def _with_page(repo, monkeypatch, stamps="pass"):
    """Make the stamps step report `stamps` for the picked packages."""
    def fake(root, chosen, result):
        result.stamps = stamps
        return stamps != "fail"
    monkeypatch.setattr(check, "_stamps", fake)


def _tools(tmp_path, *names):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name in names:
        program(bin_dir, name)
    return str(bin_dir)


def test_with_node_and_node_modules_the_built_files_are_compared(repo, monkeypatch, tmp_path):
    _with_page(repo, monkeypatch)
    (repo / "node_modules").mkdir()
    runs = Runs()
    result = run_check(repo, runs, full=True, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 0 and "| web pass |" in result.line()
    lock, web, node_tests, sync, *_ = runs.calls
    # The npm `which` found, so Windows's npm.cmd starts too; --full runs every
    # workspace's Node tests after the compare.
    npm = program_path(tmp_path / "bin", "npm")
    assert [os.path.normcase(web[0][0]), *web[0][1:]] == [
        os.path.normcase(npm), "run", "check"] and web[1] == repo
    assert [os.path.normcase(node_tests[0][0]), *node_tests[0][1:]] == [
        os.path.normcase(npm), *check.NODE_TESTS] and node_tests[1] == repo


def test_a_built_file_that_differs_fails_before_the_sync(repo, monkeypatch, tmp_path):
    _with_page(repo, monkeypatch)
    (repo / "node_modules").mkdir()
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "npm" and cmd[1] == "run": 1})
    result = run_check(repo, runs, full=True, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 1 and runs.suites() == []
    assert "| web fail | sync not run |" in result.line()


@pytest.mark.parametrize("tools, modules, why", [
    (("npm",), True, "no node on PATH"),
    (("node", "npm"), False, "no node_modules at the root (run `npm ci`)")])
def test_without_node_the_compare_is_left_out_with_a_line(repo, monkeypatch, tmp_path, capsys,
                                                        tools, modules, why):
    _with_page(repo, monkeypatch)
    if modules:
        (repo / "node_modules").mkdir()
    runs = Runs()
    result = run_check(repo, runs, full=True, env={"PATH": _tools(tmp_path, *tools)})
    assert result.code == 0 and "| web skipped |" in result.line()
    assert not any(Path(cmd[0]).stem == "npm" for cmd, _, _ in runs.calls)
    assert ("moxi-dev check: the built web files were not compared with their sources: "
            + why) in capsys.readouterr().err


WEB_TOUCHED = "; the change touched web inputs or built files, so the check fails"


def test_a_scoped_check_that_changed_a_web_input_and_cant_compare_fails(
        repo, monkeypatch, tmp_path, capsys):
    commit_file(repo, "packages/sessions/web/src/page.ts")
    _with_page(repo, monkeypatch)
    runs = Runs()
    result = run_check(repo, runs, env={"PATH": _tools(tmp_path, "npm")})
    assert result.code == 1 and runs.suites() == []
    assert "| web fail | sync not run |" in result.line()
    assert not any(Path(cmd[0]).stem == "npm" for cmd, _, _ in runs.calls)
    assert ("moxi-dev check: the built web files were not compared with their sources: "
            "no node on PATH" + WEB_TOUCHED + "\n") in capsys.readouterr().err


def test_a_failed_npm_install_stops_the_check_before_the_compare(repo, monkeypatch, tmp_path,
                                                                capsys):
    commit_file(repo, "packages/sessions/web/src/page.ts")
    _with_page(repo, monkeypatch)
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "npm" and cmd[1:] == ["ci"]: 1})
    result = run_check(repo, runs, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 1 and runs.suites() == []
    assert "| web fail | sync not run |" in result.line()
    assert _npm_calls(runs, tmp_path) == [["ci"]]
    assert "npm ci failed" in capsys.readouterr().err


def test_a_package_check_leaves_the_compare_out_whatever_the_branch_changed(
        repo, monkeypatch, tmp_path, capsys):
    commit_file(repo, "packages/sessions/web/src/page.ts")
    _with_page(repo, monkeypatch)
    runs = Runs()
    result = run_check(repo, runs, with_dependents=False, named=["sessions"],
                       env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 0 and "| web skipped |" in result.line()
    err = capsys.readouterr().err
    assert ("moxi-dev check: the built web files were not compared with their sources: "
            "no node_modules at the root (run `npm ci`)\n") in err and WEB_TOUCHED not in err


def test_a_scoped_check_with_no_web_input_changed_leaves_the_compare_out(
        repo, monkeypatch, tmp_path, capsys):
    commit_file(repo, "packages/sessions/x.py")
    _with_page(repo, monkeypatch)
    runs = Runs()
    result = run_check(repo, runs, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 0 and "| web skipped |" in result.line()
    assert ("moxi-dev check: the built web files were not compared with their sources: "
            "no node_modules at the root (run `npm ci`)\n") in capsys.readouterr().err


def test_full_without_node_leaves_the_compare_out_whatever_changed(
        repo, monkeypatch, tmp_path, capsys):
    commit_file(repo, "packages/sessions/web/src/page.ts")
    _with_page(repo, monkeypatch)
    runs = Runs()
    result = run_check(repo, runs, full=True, env={"PATH": _tools(tmp_path, "npm")})
    assert result.code == 0 and "| web skipped |" in result.line()
    err = capsys.readouterr().err
    assert ("moxi-dev check: the built web files were not compared with their sources: "
            "no node on PATH\n") in err and WEB_TOUCHED not in err


def _npm_calls(runs, tmp_path):
    """The arguments of each npm command the check ran, each started by the npm `which`
    found."""
    npm = os.path.normcase(program_path(tmp_path / "bin", "npm"))
    found = [cmd for cmd, _, _ in runs.calls if Path(cmd[0]).stem == "npm"]
    assert all(os.path.normcase(cmd[0]) == npm for cmd in found)
    return [cmd[1:] for cmd in found]


NODE_TESTS = ["test", "--workspaces", "--if-present"]


def test_the_node_tests_are_the_batch_s_web_line():
    assert check.NODE_TESTS == tuple(NODE_TESTS)


def test_a_scoped_check_that_changed_a_web_input_compares_then_runs_every_node_test(
        repo, monkeypatch, tmp_path, capsys):
    commit_file(repo, "packages/sessions/web/src/page.ts")
    _with_page(repo, monkeypatch)
    (repo / "node_modules").mkdir()
    runs = Runs()
    result = run_check(repo, runs, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 0 and "| web pass |" in result.line()
    assert _npm_calls(runs, tmp_path) == [["run", "check"], NODE_TESTS]
    assert "were not compared" not in capsys.readouterr().err


@pytest.mark.parametrize(("rel", "node_tests"), [
    ("packages/sessions/web/src/page.ts", [NODE_TESTS]),
    ("packages/sessions/src/moxi_sessions/web/page.js", []),
])
def test_a_changed_web_tree_installs_missing_dependencies_before_comparing(
        repo, monkeypatch, tmp_path, rel, node_tests):
    commit_file(repo, rel)
    _with_page(repo, monkeypatch)
    runs = Runs()
    result = run_check(repo, runs, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 0 and "| web pass |" in result.line()
    assert _npm_calls(runs, tmp_path) == [["ci"], ["run", "check"], *node_tests]


@pytest.mark.parametrize("rel", ["tools/web/build.mjs", "package-lock.json"])
def test_a_root_web_input_runs_the_node_tests_too(repo, monkeypatch, tmp_path, rel):
    commit_file(repo, rel)
    _with_page(repo, monkeypatch)
    (repo / "node_modules").mkdir()
    runs = Runs()
    run_check(repo, runs, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert _npm_calls(runs, tmp_path) == [["run", "check"], NODE_TESTS]


def test_a_failing_node_test_fails_the_web_step_before_the_sync(repo, monkeypatch, tmp_path):
    commit_file(repo, "packages/sessions/web/src/page.ts")
    _with_page(repo, monkeypatch)
    (repo / "node_modules").mkdir()
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "npm" and cmd[1] == "test": 1})
    result = run_check(repo, runs, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 1 and runs.suites() == []
    assert "| web fail | sync not run |" in result.line()
    assert not any(cmd[:2] == ["uv", "sync"] for cmd, _, _ in runs.calls)


def test_a_failed_compare_runs_no_node_test(repo, monkeypatch, tmp_path):
    commit_file(repo, "packages/sessions/web/src/page.ts")
    _with_page(repo, monkeypatch)
    (repo / "node_modules").mkdir()
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "npm" and cmd[1] == "run": 1})
    result = run_check(repo, runs, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 1 and "| web fail | sync not run |" in result.line()
    assert _npm_calls(runs, tmp_path) == [["run", "check"]]


@pytest.mark.parametrize("rel", ["packages/sessions/x.py",
                                 "packages/sessions/src/moxi_sessions/web/page.js"])
def test_a_change_with_no_web_input_compares_but_runs_no_node_test(
        repo, monkeypatch, tmp_path, rel):
    commit_file(repo, rel)
    _with_page(repo, monkeypatch)
    (repo / "node_modules").mkdir()
    runs = Runs()
    result = run_check(repo, runs, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 0 and "| web pass |" in result.line()
    assert _npm_calls(runs, tmp_path) == [["run", "check"]]


def test_a_package_check_compares_but_runs_no_node_test(repo, monkeypatch, tmp_path):
    commit_file(repo, "packages/sessions/web/src/page.ts")
    _with_page(repo, monkeypatch)
    (repo / "node_modules").mkdir()
    runs = Runs()
    result = run_check(repo, runs, with_dependents=False, named=["sessions"],
                       env={"PATH": _tools(tmp_path, "node", "npm")})
    assert result.code == 0 and "| web pass |" in result.line()
    assert _npm_calls(runs, tmp_path) == [["run", "check"]]


def test_no_page_picked_runs_no_compare(repo, monkeypatch, tmp_path):
    _with_page(repo, monkeypatch, stamps="none")
    (repo / "node_modules").mkdir()
    runs = Runs()
    result = run_check(repo, runs, full=True, env={"PATH": _tools(tmp_path, "node", "npm")})
    assert "| web none |" in result.line()
    assert not any(Path(cmd[0]).stem == "npm" for cmd, _, _ in runs.calls)


# --- the environment's programs ---------------------------------------------------------

@pytest.mark.parametrize("windows, programs, python, script", [
    (False, "bin", "python", "lint-imports"),
    (True, "Scripts", "python.exe", "lint-imports.exe")])
def test_the_environments_programs_are_where_the_platform_keeps_them(
        monkeypatch, tmp_path, windows, programs, python, script):
    monkeypatch.setattr(check, "WINDOWS", windows)
    assert check.venv_bin(tmp_path) == tmp_path / programs
    assert check.venv_program(tmp_path, "python") == tmp_path / programs / python
    assert check.venv_program(tmp_path, "lint-imports") == tmp_path / programs / script


def test_on_windows_every_step_runs_the_environments_programs_from_scripts(
        repo, monkeypatch):
    monkeypatch.setattr(check, "WINDOWS", True)
    commit_file(repo, "packages/sessions/x.py")
    lint_plan = lambda package, work, members: [
        check.lint.Command("rules", ["lint-imports", "--config", "x"])]
    runs = Runs()
    result = run_check(repo, runs, plan=lint_plan)
    assert result.code == 0
    scripts = repo / ".moxi-dev" / "env-3.12" / "Scripts"
    ran = [cmd[0] for cmd, _, _ in runs.calls if cmd[0] != "uv"]
    assert ran and set(ran) == {str(scripts / "lint-imports.exe"), str(scripts / "python.exe")}
    for _, _, env in runs.calls[2:]:
        assert env["PATH"].split(os.pathsep)[0] == str(scripts)


# --- --only names no renames step ---------------------------------------------------------

def test_only_takes_no_renames_step(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(["--only", "renames"])
    assert stop.value.code == 2
    assert "invalid choice: 'renames'" in capsys.readouterr().err


# --- --only lint: the packages' import rules alone ----------------------------------------

def _deptry_plan(package, work, members):
    return [check.lint.Command("undeclared dependencies", ["deptry", "."])]


def _lint_calls(runs):
    return [(Path(cmd[0]).stem, cwd.name) for cmd, cwd, _ in runs.calls if cmd[0] != "uv"]


def test_only_lint_with_no_path_syncs_then_lints_every_package(repo, capsys):
    runs = Runs()
    code = check.lint_only(repo, env={"PATH": "/usr/bin"}, run=runs, plan=_deptry_plan)
    assert code == 0
    assert runs.calls[0][0][:2] == ["uv", "sync"]
    assert runs.calls[0][2]["UV_PROJECT_ENVIRONMENT"] == str(repo / ".moxi-dev" / "env-3.12")
    assert _lint_calls(runs) == [("deptry", d) for d in LAYOUT]
    assert runs.suites() == []
    last = capsys.readouterr().out.splitlines()[-1]
    assert last == (f"moxi-dev check: packages: {', '.join(LAYOUT)} | sync pass | "
                    "lint pass | exit 0")


def test_only_lint_with_paths_lints_the_packages_they_are_in(repo, monkeypatch, capsys):
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.setattr(check.lint, "plan", _deptry_plan)
    monkeypatch.chdir(repo)
    assert check.main(["--only", "lint", "packages/turns/src/x.py", "./packages/cache/",
                       str(repo / "packages" / "turns")]) == 0
    assert _lint_calls(runs) == [("deptry", "turns"), ("deptry", "cache")]
    out = capsys.readouterr().out
    assert out.splitlines()[-1].endswith("packages: turns, cache | sync pass | "
                                         "lint pass | exit 0")


def test_only_lint_exits_1_on_a_finding_after_linting_every_package(repo, capsys):
    runs = Runs({lambda cmd, cwd: Path(cmd[0]).stem == "deptry" and cwd.name == "comms": 1})
    code = check.lint_only(repo, ["packages/cache", "packages/comms", "packages/turns"],
                           env={"PATH": "/usr/bin"}, run=runs, plan=_failing_lint)
    assert code == 1
    assert _lint_calls(runs) == [("deptry", "turns"), ("deptry", "comms")]
    out = capsys.readouterr().out
    assert "moxi-dev check: lint cache: no announcement" in out
    assert out.splitlines()[-1].endswith("| sync pass | lint fail (cache, comms) | exit 1")


def test_only_lint_of_a_package_with_no_commands_is_none_and_exits_0(repo, capsys):
    assert check.lint_only(repo, ["packages/sessions"], env={"PATH": "/usr/bin"},
                           run=Runs(), plan=lambda *a: []) == 0
    assert capsys.readouterr().out.splitlines()[-1].endswith("| lint none | exit 0")


def test_only_lint_runs_no_lint_when_the_sync_fails(repo, capsys):
    runs = Runs({lambda cmd, cwd: cmd[:2] == ["uv", "sync"]: 1})
    calls = []
    assert check.lint_only(repo, env={"PATH": "/usr/bin"}, run=runs,
                           plan=lambda *a: calls.append(a) or []) == 1
    assert calls == []
    assert capsys.readouterr().out.splitlines()[-1].endswith(
        "| sync fail | lint not run | exit 1")


@pytest.mark.parametrize("path", ["README.md", "packages/gone/x.py"])
def test_only_lint_of_a_path_in_no_package_exits_2_and_syncs_nothing(repo, capsys, path):
    runs = Runs()
    assert check.lint_only(repo, [path], env={"PATH": "/usr/bin"}, run=runs,
                           plan=_deptry_plan) == 2
    assert runs.calls == []
    out, err = capsys.readouterr()
    assert f"{path} is in no package" in err
    assert out.splitlines()[-1].endswith("| sync not run | lint not run | exit 2")


# --- --static: the whole-tree static steps alone ------------------------------------------

STATIC_NOT_RUN = ("| stamps not run | web not run | sync not run | starts pass | lint not run | "
                  "no suites run | timed not run | durations none | temp not run |")


def test_static_runs_the_static_steps_and_nothing_else(repo, monkeypatch):
    commit_file(repo, "packages/sessions/x.py")
    monkeypatch.setattr(check, "changed_paths", lambda *a: pytest.fail("read changes"))
    monkeypatch.setattr(check, "worker_args", lambda *a: pytest.fail("read workers"))
    monkeypatch.setattr(check.stamp, "check_stamps", lambda *a, **kw: pytest.fail("stamps"))
    scanned = []
    for module, function in ((tags, "scan"), (check.refs, "scan"),
                             (check.naming, "scan"), (check.ruff_check, "scan"),
                             (release, "audit"), (check.pronouns, "scan"),
                             (check.machine_text, "scan"), (check.times, "scan"),
                             (check.starts, "scan"), (check.reads, "scan")):
        real = getattr(module, function)
        monkeypatch.setattr(module, function,
                            lambda root, real=real, name=module.__name__, **kw:
                            scanned.append((name, kw)) or real(root, **kw))
    runs = Runs()
    result = run_check(repo, runs, static=True)
    assert result.code == 0 and runs.calls == [], "no command runs: no lock, sync or suite"
    assert [name for name, _ in scanned] == [
        "moxi_dev.tags", "moxi_dev.refs", "moxi_dev.naming", "moxi_dev.ruff_check",
        "moxi_dev.release", "moxi_dev.pronouns", "moxi_dev.machine_text", "moxi_dev.times",
        "moxi_dev.starts", "moxi_dev.reads"]
    assert ("moxi_dev.release", {"fork": None, "target": None,
                                  "target_fork": None}) in scanned, \
        "no fork or target is compared"
    assert check.STATIC_STEPS == ("tags", "refs", "names", "ruff",
                                  "release", "pronouns", "machine", "times", "starts",
                                  "reads")
    line = result.line()
    assert LINE.match(line), line
    assert ("| packages: none | lock not run | tags pass | refs pass | names pass | "
            "ruff pass | release pass | pronouns pass | machine pass | times pass "
            "| reads pass " + STATIC_NOT_RUN) in line


def test_static_steps_all_run_after_one_fails(repo, monkeypatch, capsys):
    tag = "[B5]"
    commit_file(repo, "packages/sessions/x.py", f"# see {tag}\n")
    monkeypatch.setattr(check.ruff_check, "scan", lambda root: [
        check.ruff_check.Hit("packages/sessions/x.py", 1, 1, "N802", "bad name")])
    result = run_check(repo, Runs(), static=True)
    assert result.code == 1 and result.tags == "fail" and result.ruff == "fail"
    assert (result.refs == result.names == result.release == result.pronouns
            == result.machine == "pass")
    out = capsys.readouterr().out
    assert f"moxi-dev check: packages/sessions/x.py:1: tag {tag!r}" in out
    assert "moxi-dev check: packages/sessions/x.py:1: N802: ruff: bad name" in out


def test_main_static_prints_the_line_last_and_returns_its_code(repo, monkeypatch, capsys):
    tag = "[B5]"
    commit_file(repo, "packages/turns/x.py", f"# see {tag}\n")
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo / "packages" / "turns")
    assert check.main(["--static"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert LINE.match(out[-1]) and out[-1].endswith("exit 1") and "tags fail" in out[-1]
    assert runs.calls == []


@pytest.mark.parametrize("argv", [["--static"], ["--only", "refs"]])
def test_a_static_entry_starts_in_its_configured_run_scope(monkeypatch, argv):
    calls = []
    held = proc.HeldCap("scope", "job", "/job", 4608, group="jobs")
    monkeypatch.setattr(check.proc, "cap_policy", lambda env=None:
                        proc.Policy(static_max_mib=3584))
    monkeypatch.setattr(check.proc, "capped_here", lambda: held)

    class Child:
        def wait(self):
            return 6

    monkeypatch.setattr(check.proc, "spawn",
                        lambda command, **kwargs: calls.append((command, kwargs)) or Child())
    assert check.main(argv) == 6
    command, kwargs = calls[0]
    assert command == [sys.executable, "-P", "-m", "moxi_dev", "check", *argv]
    assert (kwargs["cap"].max_mib, kwargs["cap"].group, kwargs["cap"].name) == (
        3584, "tests", "static")


def test_a_failed_static_scope_returns_2_and_runs_nothing(monkeypatch, capsys):
    monkeypatch.setattr(check.proc, "cap_policy", lambda env=None:
                        proc.Policy(static_max_mib=3584))
    monkeypatch.setattr(check.proc, "capped_here", lambda: None)

    def refused(*args, **kwargs):
        raise proc.CapError("systemd-run exited 1")

    monkeypatch.setattr(check.proc, "spawn", refused)
    assert check.main(["--static"]) == 2
    assert "systemd-run exited 1" in capsys.readouterr().err


def test_a_bad_member_stops_static_with_exit_2(repo, monkeypatch, capsys):
    (repo / "packages" / "turns" / "pyproject.toml").write_text("[tool.x]\n")
    monkeypatch.chdir(repo)
    assert check.main(["--static"]) == 2
    out, err = capsys.readouterr()
    assert out.splitlines()[-1].endswith("exit 2") and "names no project" in err


@pytest.mark.parametrize("args", [["--full"], ["--base", "main"], ["--finding", "L1"],
                                  ["--only", "refs"], ["packages/a"]])
def test_static_takes_no_other_mode(repo, monkeypatch, args):
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(["--static", *args])
    assert stop.value.code == 2


# --- --package and --leave-out: a selection by hand ---------------------------------------

def suite_dirs(runs):
    return [name for name, _ in runs.suites()]


def test_package_checks_exactly_the_named_packages_by_either_name_in_workspace_order(repo):
    commit_file(repo, "packages/sessions/x.py")      # picks sessions, cache and comms
    runs = Runs()
    result = run_check(repo, runs, named=["moxi-comms", "turns"])
    assert result.code == 0
    assert suite_dirs(runs) == ["turns", "comms"], "no dependent, no picked package added"
    assert result.packages == ["turns", "comms"]
    assert "| packages: turns, comms |" in result.line()


def test_package_without_full_runs_the_changed_paths_touches_tests(repo):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs()
    run_check(repo, runs, named=["moxi"])
    (env,) = [env for cmd, _, env in runs.calls if "pytest" in cmd]
    assert testing.TIERS_ENV not in env
    assert Path(env[testing.CHANGED_ENV]).read_text() == "packages/sessions/x.py\0"


def test_package_under_full_runs_every_tier_in_the_named_packages_alone(repo):
    runs = Runs()
    result = run_check(repo, runs, full=True, named=["cache"])
    assert suite_dirs(runs) == ["cache"] and result.packages == ["cache"]
    (env,) = [env for cmd, _, env in runs.calls if "pytest" in cmd]
    assert env[testing.TIERS_ENV] == "all" and testing.CHANGED_ENV not in env


def test_leave_out_under_full_checks_every_package_but_the_named(repo):
    runs = Runs()
    result = run_check(repo, runs, full=True, left_out=["moxi-comms", "moxi-dev"])
    assert suite_dirs(runs) == ["moxi", "sessions", "turns", "cache"]
    assert "| packages: moxi, sessions, turns, cache |" in result.line()
    for cmd, _, env in runs.calls:
        if "pytest" in cmd:
            assert env[testing.TIERS_ENV] == "all"


def test_leave_out_without_full_takes_the_named_out_of_the_pick(repo):
    commit_file(repo, "packages/sessions/x.py")      # picks sessions, cache and comms
    runs = Runs()
    result = run_check(repo, runs, left_out=["cache", "turns"])
    assert suite_dirs(runs) == ["sessions", "comms"] and result.code == 0
    for cmd, _, env in runs.calls:
        if "pytest" in cmd:
            assert Path(env[testing.CHANGED_ENV]).read_text() == "packages/sessions/x.py\0"


def test_a_leave_out_that_leaves_nothing_checks_as_an_empty_pick(repo):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs()
    result = run_check(repo, runs, left_out=["sessions", "cache", "comms"])
    assert result.code == 0 and runs.suites() == []
    assert [cmd for cmd, _, _ in runs.calls] == [["uv", "lock", "--check"]]
    assert (result.stamps, result.web, result.sync) == ("none", "skipped", "skipped")
    assert "| packages: none |" in result.line()


@pytest.mark.parametrize("given", [{"named": ["cache"]}, {"left_out": ["cache"]}])
def test_the_static_steps_run_whatever_the_selection(repo, monkeypatch, given):
    scanned = []
    for module, step in ((tags, "scan"), (check.refs, "scan"),
                         (check.naming, "scan"), (check.ruff_check, "scan"),
                         (release, "audit"), (check.pronouns, "scan"),
                         (check.machine_text, "scan")):
        real = getattr(module, step)
        monkeypatch.setattr(
            module, step,
            lambda root, real=real, name=module.__name__, **kwargs:
            scanned.append(name) or real(root, **kwargs),
        )
    runs = Runs()
    result = run_check(repo, runs, full=True, **given)
    assert result.code == 0 and runs.calls[0][0] == ["uv", "lock", "--check"]
    assert len(scanned) == 7
    assert ("| lock pass | tags pass | refs pass | names pass | ruff pass "
            "| release pass | pronouns pass | machine pass |") in result.line()


@pytest.mark.parametrize("option, args", [("--package", ["--package", "nope"]),
                                          ("--package", ["--package", "cache",
                                                         "--package", "nope",
                                                         "--package", "moxi-gone"]),
                                          ("--leave-out", ["--leave-out", "nope"])])
def test_a_name_naming_no_package_stops_the_check_before_any_step(repo, monkeypatch,
                                                                  capsys, option, args):
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.setattr(tags, "scan", lambda root: pytest.fail("a step ran"))
    monkeypatch.chdir(repo)
    assert check.main(["--full", *args]) == 2
    out, err = capsys.readouterr()
    names = [one for one in args[1::2] if one != "cache"]
    assert err.strip() == f"moxi-dev check: {option} names no workspace package: " \
                          f"{', '.join(names)}"
    line = out.splitlines()[-1]
    assert LINE.match(line), line
    assert ("| packages: unknown | lock not run | tags not run | refs not run | names not "
            "run | ruff not run | release not run | pronouns not run | "
            "machine not run | times not run | reads not run | stamps not run | "
            "web not run | sync not run | starts not run | lint not run "
            "| no suites run |") in line
    assert line.endswith("exit 2") and runs.calls == []


@pytest.mark.parametrize("args", [["--package", "cache", "--leave-out", "turns"],
                                  ["--package", "cache", "--static"],
                                  ["--package", "cache", "--only", "refs"],
                                  ["--package", "cache", "--pick"],
                                  ["--leave-out", "cache", "--static"],
                                  ["--leave-out", "cache", "--only", "refs"],
                                  ["--leave-out", "cache", "--pick"],
                                  *(["--target", "main", mode] for mode in
                                    ("--full", "--static", "--pick", "--only=refs"))])
def test_a_selection_takes_no_other_selection_or_mode(repo, monkeypatch, capsys, args):
    monkeypatch.setattr(check, "check", lambda *a, **kw: pytest.fail("the check ran"))
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(args)
    assert stop.value.code == 2
    assert "cannot be combined with" in capsys.readouterr().err


def test_package_with_dependents_uses_the_wider_picked_package_mode(repo, monkeypatch):
    seen = []
    monkeypatch.setattr(check, "check", lambda root, **kw: seen.append(kw) or check.Result())
    monkeypatch.chdir(repo)
    assert check.main(["--package", "cache", "--with-dependents"]) == 0
    assert seen[0]["packages"] == ["cache"] and seen[0]["named"] == []


def test_main_reads_each_selection_with_full_base_and_finding(repo, monkeypatch):
    seen = []
    monkeypatch.setattr(check, "check", lambda root, **kw: seen.append(kw) or check.Result())
    monkeypatch.chdir(repo)
    check.main(["--full", "--base", "HEAD", "--finding", "L1",
                "--package", "cache", "--package", "moxi-turns"])
    check.main(["--leave-out", "rounds", "--leave-out", "cache", "--target", "main"])
    assert [one["target"] for one in seen] == [None, "main"]
    assert (seen[0]["named"], seen[0]["left_out"]) == (["cache", "moxi-turns"], [])
    assert seen[0]["full"] and seen[0]["base"] == "HEAD" and seen[0]["finding"] == ["L1"]
    assert (seen[1]["named"], seen[1]["left_out"]) == ([], ["rounds", "cache"])


# --- --test-file and --leave-out-test-file: one package's suite split by file -----------

def suite_args(runs):
    """The arguments after the worker count of the one suite `runs` ran."""
    [(_, cmd)] = runs.suites()
    args = cmd[cmd.index("-n") + 2:]
    return args[2:] if args[:2] == ["--dist", "worksteal"] else args


def more_test_files(repo, package: str, *names: str) -> None:
    for name in names:
        (repo / "packages" / package / "tests" / name).write_text(
            "def test_it():\n    pass\n")


def test_test_file_runs_only_the_named_files_of_the_one_package(repo):
    more_test_files(repo, "cache", "test_two.py", "test_three.py")
    runs = Runs()
    result = run_check(repo, runs, full=True, named=["cache"],
                       test_files=["test_three.py", "test_it.py"])
    assert result.code == 0 and suite_dirs(runs) == ["cache"]
    assert suite_args(runs) == [os.path.join("tests", "test_three.py"),
                                os.path.join("tests", "test_it.py")]


def test_leave_out_test_file_runs_every_file_but_the_named(repo):
    more_test_files(repo, "cache", "test_two.py")
    runs = Runs()
    result = run_check(repo, runs, full=True, named=["cache"],
                       left_out_files=["test_two.py"])
    assert result.code == 0 and suite_dirs(runs) == ["cache"]
    assert suite_args(runs) == [f"--ignore={os.path.join('tests', 'test_two.py')}"]


def test_the_two_halves_run_the_whole_suite_between_them(repo):
    """pytest itself: one list's files with --test-file, every other with the leave-out."""
    more_test_files(repo, "cache", "test_two.py", "test_three.py")
    package = repo / "packages" / "cache"
    [cache] = check.chosen_packages(check.load_workspace(repo), ["cache"])
    first = check.test_file_args(cache, ["test_two.py"])
    rest = check.test_file_args(cache, [], ["test_two.py"])

    def collected(args):
        done = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q",
                               "-p", "no:cacheprovider", *args], cwd=package,
                              capture_output=True, text=True, check=False)
        return sorted(line.split("::")[0] for line in done.stdout.splitlines()
                      if "::" in line)

    assert collected(first) == ["tests/test_two.py"]
    assert collected(rest) == ["tests/test_it.py", "tests/test_three.py"]


@pytest.mark.parametrize("option, given", [
    ("--test-file", ["test_nope.py"]),
    ("--test-file", ["test_it.py", "tests/test_it.py", "it.py"]),
    ("--leave-out-test-file", ["conftest.py"])])
def test_a_file_naming_no_test_file_stops_the_check_before_any_step(repo, monkeypatch,
                                                                    capsys, option, given):
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.setattr(tags, "scan", lambda root: pytest.fail("a step ran"))
    monkeypatch.chdir(repo)
    args = [one for name in given for one in (option, name)]
    assert check.main(["--full", "--package", "cache", *args]) == 2
    out, err = capsys.readouterr()
    names = [name for name in given if name != "test_it.py"]
    assert err.strip() == (f"moxi-dev check: {option} names no test file of cache: "
                           f"{', '.join(names)}")
    assert out.splitlines()[-1].endswith("exit 2") and runs.calls == []


@pytest.mark.parametrize("args, said", [
    (["--package", "cache", "--test-file", "test_it.py", "--leave-out-test-file",
      "test_it.py"], "--test-file cannot be combined with --leave-out-test-file"),
    (["--test-file", "test_it.py"], "--test-file needs exactly one --package"),
    (["--package", "cache", "--package", "turns", "--leave-out-test-file", "test_it.py"],
     "--leave-out-test-file needs exactly one --package"),
    (["--leave-out", "cache", "--test-file", "test_it.py"],
     "--test-file needs exactly one --package")])
def test_a_split_by_file_needs_exactly_one_package_and_one_list(repo, monkeypatch, capsys,
                                                                args, said):
    monkeypatch.setattr(check, "check", lambda *a, **kw: pytest.fail("the check ran"))
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(["--full", *args])
    assert stop.value.code == 2
    assert said in capsys.readouterr().err


def test_main_passes_each_file_list_to_the_check(repo, monkeypatch):
    seen = []
    monkeypatch.setattr(check, "check", lambda root, **kw: seen.append(kw) or check.Result())
    monkeypatch.chdir(repo)
    check.main(["--full", "--package", "cache", "--test-file", "test_a.py",
                "--test-file", "test_b.py"])
    check.main(["--full", "--package", "cache", "--leave-out-test-file", "test_a.py"])
    assert (seen[0]["test_files"], seen[0]["left_out_files"]) == (
        ["test_a.py", "test_b.py"], [])
    assert (seen[1]["test_files"], seen[1]["left_out_files"]) == ([], ["test_a.py"])


# --- the summary line -------------------------------------------------------------------

LINE = re.compile(
    r"moxi-dev check: commit (?P<commit>[0-9a-f]{12}(\+dirty)?) \| "
    r"packages: (?P<packages>[^|]+) \| (skipped (?P<skipped>[^|]+) \| )?"
    r"lock (pass|fail|not run) \| "
    r"tags (pass|fail|not run) \| "
    r"refs (pass|fail|not run) \| "
    r"names (pass|fail|not run) \| "
    r"ruff (pass|fail|not run) \| "
    r"release (pass|fail|not run) \| "
    r"pronouns (pass|fail|not run) \| "
    r"machine (pass|fail|not run) \| "
    r"times (pass|fail|not run) \| "
    r"reads (pass|fail|not run) \| "
    r"stamps (pass|fail|none|skipped|not run) \| "
    r"web (pass|fail|none|skipped|not run) \| "
    r"sync (pass|fail|skipped|not run) \| "
    r"starts (pass|fail|not run) \| "
    r"lint (?P<lint>pass|none|not run|fail \([^)]+\)) \| (?P<suites>[^|]+) \| "
    r"timed (?P<timed>held \d+|none|not run) \| "
    r"(?P<durations>durations none|durations \d+\.\d+s, slowest 5% \d+%, delta "
    r"(none|[+-]\d+\.\d+s vs [0-9a-f]{12}( \([^)]+\))?)) \| "
    r"(?P<temp>temp (disk|PYTEST_DEBUG_TEMPROOT|not run)( \([^|]+\))?) \| "
    r"memory (?P<memory>[^|]+) \| "
    r"total \d+\.\d+s \| exit (?P<code>\d)$")


def test_the_summary_line_names_commit_packages_results_total_and_exit(repo):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs({lambda cmd, cwd: "pytest" in cmd and cwd.name == "comms": 1})
    line = run_check(repo, runs).line()
    match = LINE.match(line)
    assert match, line
    assert match["commit"] == git(repo, "rev-parse", "--short=12", "HEAD").strip()
    assert match["packages"] == "sessions, cache, comms"
    assert re.fullmatch(r"sessions pass \d+\.\d+s, cache pass \d+\.\d+s, "
                        r"comms fail \d+\.\d+s", match["suites"])
    assert match["code"] == "1"


def test_a_dirty_tree_is_marked_on_the_commit(repo):
    (repo / "packages/turns/x.py").write_text("x\n")
    assert "+dirty |" in run_check(repo, Runs()).line()


def test_main_prints_the_line_last_and_returns_its_code(repo, monkeypatch, capsys):
    commit_file(repo, "packages/turns/x.py")
    runs = Runs({lambda cmd, cwd: "pytest" in cmd: 1})
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo / "packages" / "turns")
    assert check.main([]) == 1
    out = capsys.readouterr().out.splitlines()
    assert LINE.match(out[-1]) and out[-1].endswith("exit 1")


@pytest.mark.parametrize("text, why", [(None, "no readable pyproject.toml"),
                                       ("[tool.x]\n", "names no project"),
                                       ("[project\n", "no readable pyproject.toml")])
def test_a_bad_member_stops_the_check_with_a_line(repo, monkeypatch, capsys, text, why):
    pyproject = repo / "packages" / "turns" / "pyproject.toml"
    if text is None:
        pyproject.unlink()
    else:
        pyproject.write_text(text)
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo)
    assert check.main(["--full"]) == 2
    out, err = capsys.readouterr()
    assert out.splitlines()[-1].endswith("exit 2") and runs.calls == []
    assert "workspace member packages/turns:" in err and why in err, err


def test_uv_missing_stops_the_check_with_a_line(repo, monkeypatch, capsys):
    bin_dir = repo.parent / "bin"            # git, and no uv
    bin_dir.mkdir()
    real_git = Path(shutil.which("git"))
    if can_symlink():
        (bin_dir / real_git.name).symlink_to(real_git)
    else:
        # No right to make a symlink (Windows without Developer Mode): git's own
        # directory serves, where uv isn't in it.
        if shutil.which("uv", path=str(real_git.parent)):
            need_symlinks()
        bin_dir = real_git.parent
    monkeypatch.setenv("PATH", str(bin_dir))
    result = check.check(repo, full=True)
    assert result.code == 2 and result.lock == "not run"
    assert "could not run uv" in capsys.readouterr().err
    assert result.line().endswith("exit 2")


def test_main_outside_a_checkout_still_prints_a_line(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert check.main([]) == 2
    assert capsys.readouterr().out.strip().endswith("exit 2")


# --- a git that gives no answer, and the caller's own index ---------------------------------

SCANS = {"tags": tags.scan, "refs": refs.scan, "names": naming.scan,
         "pronouns": pronouns.scan, "machine": machine_text.scan, "reads": reads.scan}


@pytest.fixture
def silent(monkeypatch):
    """Make each git whose arguments start with the ones given run out of time; gives the
    list each such call is added to."""
    ask = gitcalls.ask

    def silence(*start):
        calls = []

        def asked(root, *args, **options):
            if args[:len(start)] == start:
                calls.append(args)
                return moxi_git.Answer(("git", *args), moxi_git.TIMED_OUT, None, b"", b"",
                                       600.0)
            return ask(root, *args, **options)

        monkeypatch.setattr(gitcalls, "ask", asked)
        return calls

    return silence


@pytest.mark.parametrize("step", SCANS)
def test_each_step_that_lists_files_reads_the_callers_index(repo, tmp_path, monkeypatch, step):
    """A pre-commit hook's index holds a file the repository's own doesn't."""
    bad = {
        "tags": ("x.py", "# see " + "D" + "07\n"),
        "refs": ("x.py", "# `no_such_name`\n"),
        "names": ("src/moxi_cache/x.py", "def wait(environ):\n    pass\n"),
        "pronouns": ("src/moxi_cache/x.py", '"""Tell ' + 'him."""\n'),
        "machine": ("src/moxi_cache/x.py", 'HOME = "/home/' + 'sam/x"\n'),
        "reads": ("tests/x.py", 'import importlib\nimportlib.import_module("moxi_comms")\n'),
    }[step]
    comms = repo / "packages/comms/src/moxi_comms/__init__.py"
    comms.parent.mkdir(parents=True, exist_ok=True)
    comms.write_text("")
    path = repo / "packages/cache" / bad[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(bad[1])
    (repo / ".git/info/exclude").write_text(path.name + "\n")

    def found() -> list[str]:
        hits = SCANS[step](repo)
        return [str(hit) for hit in getattr(hits, "reads", hits)
                if path.name in str(hit)]

    assert found() == []
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "hook-index"))
    git(repo, "add", "-f", ".")
    assert found() != []


@pytest.mark.parametrize("step", SCANS)
def test_a_step_whose_listing_git_never_answers_cannot_run(repo, monkeypatch, capsys, silent,
                                                           step):
    silent("ls-files")
    with pytest.raises(subprocess.TimeoutExpired):
        SCANS[step](repo)
    steps = check._Steps(repo, check.load_workspace(repo), (), os.environ, Runs(),
                         lambda *_args: [], check.Result())
    method = {"refs": "references"}.get(step, step)
    with pytest.raises(check.CheckError, match="timed out after 600"):
        getattr(steps, method)()


def test_a_base_git_gives_no_answer_for_is_not_a_missing_one(repo, silent):
    assert check.target_commit(repo, "no-such-rev") is None
    with pytest.raises(check.CheckError, match="no merge base of no-such-rev"):
        check.fork_point(repo, "no-such-rev")
    silent("rev-parse", "--verify")
    with pytest.raises(check.GitError, match="git gave no answer in 600 seconds"):
        check.target_commit(repo)
    silent("merge-base")
    with pytest.raises(check.GitError, match="^git merge-base main HEAD: git gave no answer"):
        check.fork_point(repo)


def test_a_target_git_gives_no_answer_for_is_not_said_to_share_no_history(repo, silent):
    commit_file(repo, "packages/cache/x.py")
    steps = check._Steps(repo, check.load_workspace(repo), (), os.environ, Runs(),
                         lambda *_args: [], check.Result(), target="main")
    fork = check.fork_point(repo)
    assert steps._landing(fork) == (fork, fork)
    silent("merge-base")
    with pytest.raises(check.GitError):
        steps._landing(fork)


def test_main_says_not_in_a_checkout_only_where_git_said_so(repo, tmp_path, monkeypatch,
                                                            capsys):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    assert check.main(["--pick"]) == 2
    assert "not in a git checkout" in capsys.readouterr().err
    monkeypatch.chdir(repo)
    monkeypatch.setattr(gitcalls, "TIMEOUT_S", 0)
    assert check.main(["--pick"]) == 2
    err = capsys.readouterr().err
    assert "git gave no answer in 0 seconds" in err and "not in a git checkout" not in err
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert check.main(["--pick"]) == 2
    err = capsys.readouterr().err
    assert "no git is on PATH" in err and "not in a git checkout" not in err


# --- what the suites run: the kit's selection ----------------------------------------------

def suite_envs(runs):
    return {cwd.name: env for cmd, cwd, env in runs.calls if "pytest" in cmd}


def test_a_picked_run_hands_the_suites_the_changed_paths(repo):
    commit_file(repo, "packages/sessions/x.py")
    (repo / "packages/cache/new file.py").write_text("x\n")
    runs = Runs()
    given_env = {"PATH": "/usr/bin", testing.TIERS_ENV: "all", testing.FINDING_ENV: "L1",
               testing.CHANGED_ENV: "/elsewhere", testing.DURATIONS_ENV: "/elsewhere"}
    run_check(repo, runs, env=given_env)
    envs = suite_envs(runs)
    assert list(envs) == ["sessions", "cache", "comms"]
    for name, env in envs.items():
        assert testing.TIERS_ENV not in env and testing.FINDING_ENV not in env
        listed = Path(env[testing.CHANGED_ENV]).read_text()
        assert listed == "packages/cache/new file.py\0packages/sessions/x.py\0"
        assert env[testing.DURATIONS_ENV] == str(
            repo / ".moxi-dev" / "run" / f"{name}.durations.json")


def test_full_hands_the_suites_every_tier(repo):
    runs = Runs()
    run_check(repo, runs, full=True)
    envs = suite_envs(runs)
    assert list(envs) == list(LAYOUT)
    for env in envs.values():
        assert env[testing.TIERS_ENV] == "all" and testing.CHANGED_ENV not in env


# --- durations -----------------------------------------------------------------------------

class Timed(Runs):
    """A step runner whose suites write the kit's durations file: `seconds` maps a
    package to its tests' call seconds, each a number or (seconds, the tiers of a test
    the kit put back). `held` maps a package to its `timed` tests' seconds, in the same
    shape: a pass under `MOXI_TEST_TIMED=hold` names them held and runs none of them."""

    def __init__(self, seconds, codes=None, *, write=True, held=None):
        super().__init__(codes)
        self.seconds = seconds
        self.write = write
        self.held = held or {}

    @staticmethod
    def tests(name, seconds):
        tests = {}
        for i, secs in enumerate(seconds):
            secs, lifted = secs if isinstance(secs, tuple) else (secs, None)
            tests[f"tests/test_{name}.py::test_{i}"] = {
                "setup": 0.0, "call": secs, "teardown": 0.0, "outcome": "passed",
                **({"lifted": lifted} if lifted else {})}
        return tests

    def __call__(self, cmd, cwd, env, /, *, timeout_s=None):
        code = super().__call__(cmd, cwd, env, timeout_s=timeout_s)
        name = Path(cwd).name
        if "pytest" not in cmd or not self.write:
            return code
        mode = env.get(testing.TIMED_ENV)
        timed = self.tests("timed", self.held.get(name, []))
        if name in self.seconds or name in self.held:
            body = {"tests": self.tests("it", self.seconds.get(name, []))}
            if mode == "hold":
                body["held"] = sorted(timed)
        else:
            return code
        Path(env[testing.DURATIONS_ENV]).write_text(json.dumps(body))
        return code


@pytest.fixture
def ignoring(repo):
    """The repo, with the check's own directory ignored, as the real one has it."""
    (repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    return repo


def records(repo):
    return repo / ".git" / "moxi-dev" / "durations"


def head(repo):
    return git(repo, "rev-parse", "HEAD").strip()


@pytest.mark.parametrize("reader_code", [0, 1, check.NO_TESTS])
def test_reader_sessions_follow_the_suites_and_keep_only_whole_package_records(
        reader_repo, capsys, reader_code):
    (reader_repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    changed = "packages/sessions/src/moxi_sessions/x.py"
    commit_file(reader_repo, changed)
    runs = Timed({"sessions": [1.0], "cache": [2.0], "comms": [3.0]}, {
        lambda cmd, cwd: "pytest" in cmd and cwd.name == "cache": reader_code,
    })
    result = run_check(reader_repo, runs, base="main", target="main",
                       with_dependents=False)
    assert result.code == (1 if reader_code == 1 else 0)
    assert result.packages == ["sessions"]
    assert [name for name, _, _ in result.suites] == ["sessions"]
    assert [name for name, _, _ in result.reader_suites] == ["cache", "comms"]
    assert [name for name, _ in runs.suites()] == ["sessions", "cache", "comms"]
    _, cache_cmd = runs.suites()[1]
    assert cache_cmd[-7:-5] == ["-m", "not browser and not slow and not build and not live"]
    assert cache_cmd[-5:] == [str(Path("tests", f"test_{name}.py")) for name in
                             ("import", "install", "local", "mark", "script")]
    for cmd, cwd, env in runs.calls:
        if "pytest" in cmd and cwd.name in ("cache", "comms"):
            selected = testing.selection(env)
            assert selected.changed == (changed,)
            assert selected.left_out == frozenset({"browser"})
            assert selected.timed == "hold"
    out = capsys.readouterr().out
    assert "reader cache/tests/test_mark.py reads sessions via touches" in out
    assert "reader cache/tests/test_script.py reads sessions via distribution, sessions via import" in out
    assert "reader comms/tests/test_dev_edge.py reads sessions via import" in out
    word = {0: "pass", 1: "fail", check.NO_TESTS: "none"}[reader_code]
    assert f"| readers: cache {word} " in result.line()
    assert list(json.loads(result.kept.read_text())["packages"]) == ["sessions"]
    assert result.durations.total == 1.0


@pytest.mark.parametrize("options", [
    {"full": True}, {"with_dependents": True}, {"named": ["sessions"]},
    {"left_out": ["turns"]}, {"named": ["sessions"], "test_files": ["test_it.py"]},
    {"named": ["sessions"], "left_out_files": ["test_it.py"]},
    {"with_dependents": True, "packages": ["sessions"]},
    {"finding": ["L1"]}, {"static": True},
])
def test_other_selections_do_not_add_reader_sessions(reader_repo, monkeypatch, options):
    commit_file(reader_repo, "packages/sessions/src/moxi_sessions/x.py")

    def unexpected(*args, **kw):
        pytest.fail("this selection must not scan for readers")

    monkeypatch.setattr(readers, "pick", unexpected)
    result = run_check(reader_repo, Runs(), **({"with_dependents": False} | options))
    assert result.reader_suites == [] and "| readers:" not in result.line()


def test_the_line_gives_the_tests_seconds_and_the_slowest_share(ignoring):
    commit_file(ignoring, "packages/cache/x.py")
    # 20 tests: one of 10 s, nineteen of 0.5 s. The slowest 5 % is the one.
    runs = Timed({"cache": [10.0] + [0.5] * 9, "comms": [0.5] * 10})
    result = run_check(ignoring, runs)
    assert "| durations 19.5s, slowest 5% 51%, delta none |" in result.line()
    assert LINE.match(result.line()), result.line()


def test_the_slowest_share_counts_one_test_in_twenty_rounded_up(ignoring):
    commit_file(ignoring, "packages/cache/x.py")
    # 41 tests: 5 % is 2.05, so the slowest three count: two of 10 s and one of 4 s.
    runs = Timed({"cache": [10.0, 4.0] + [0.5] * 19, "comms": [10.0] + [0.5] * 19})
    result = run_check(ignoring, runs)
    assert result.durations.tests == 41
    assert "| durations 43.0s, slowest 5% 56%, delta none |" in result.line()
    # 40 tests: exactly two count
    runs = Timed({"cache": [10.0] + [0.5] * 19, "comms": [10.0] + [0.5] * 19})
    assert "| durations 39.0s, slowest 5% 51%, delta none |" in run_check(
        ignoring, runs).line()


def test_a_clean_run_keeps_the_commit_s_record_of_the_suites_that_passed(ignoring):
    commit_file(ignoring, "packages/cache/x.py")
    runs = Timed({"cache": [1.0], "comms": [2.0]},
                 {lambda cmd, cwd: "pytest" in cmd and cwd.name == "comms": 1})
    result = run_check(ignoring, runs)
    path = records(ignoring) / f"{head(ignoring)}.json"
    assert result.kept == path
    data = json.loads(path.read_text())
    assert data["commit"] == head(ignoring)
    assert list(data["packages"]) == ["cache"]
    assert data["packages"]["cache"]["tiers"] == "plain"
    assert data["packages"]["cache"]["tests"]["tests/test_it.py::test_0"]["call"] == 1.0


def test_a_later_run_at_the_commit_replaces_only_its_packages(ignoring):
    commit_file(ignoring, "packages/cache/x.py")
    run_check(ignoring, Timed({"cache": [1.0], "comms": [2.0]}))
    run_check(ignoring, Timed({"moxi": [3.0], "cache": [4.0]}), full=True)
    data = json.loads((records(ignoring) / f"{head(ignoring)}.json").read_text())
    assert {name: entry["tiers"] for name, entry in data["packages"].items()} == {
        "cache": "all", "comms": "plain", "moxi": "all"}


def test_a_dirty_tree_or_a_finding_keeps_no_record(ignoring):
    commit_file(ignoring, "packages/cache/x.py")
    (ignoring / "packages/cache/y.py").write_text("y\n")
    assert run_check(ignoring, Timed({"cache": [1.0]})).kept is None
    git(ignoring, "add", "-A")
    git(ignoring, "commit", "-q", "-m", "y")
    result = run_check(ignoring, Timed({"cache": [1.0]}), finding=["L3"])
    assert result.kept is None and not records(ignoring).exists()


@pytest.mark.parametrize("split", [{}, {"test_files": ["test_it.py"]},
                                   {"left_out_files": ["test_it.py"]}],
                         ids=["whole", "test-file", "leave-out-test-file"])
def test_part_of_a_suite_keeps_no_record_and_reads_no_delta(ignoring, split):
    on_main(ignoring, "packages/cache/x.py", {"cache": [1.0]})
    commit_file(ignoring, "packages/cache/y.py")
    result = run_check(ignoring, Timed({"cache": [5.0]}), full=True, named=["cache"],
                       **split)
    kept = (records(ignoring) / f"{head(ignoring)}.json").exists()
    if not split:
        assert kept and result.kept is not None and result.delta is not None
        return
    assert result.kept is None and result.delta is None and not kept


def on_main(repo, rel, seconds, *, full=True):
    """Commit `rel` on main and keep a record for it there (a plain run, picked by that
    commit, when not `full`)."""
    git(repo, "switch", "-q", "main")
    commit_file(repo, rel)
    result = run_check(repo, Timed(seconds), full=full,
                       **({} if full else {"base": "HEAD~1"}))
    assert result.kept is not None
    git(repo, "switch", "-q", "work")
    git(repo, "rebase", "-q", "main")
    return git(repo, "rev-parse", "main").strip()


def test_the_delta_is_against_the_newest_ancestor_record_on_main(ignoring):
    first = on_main(ignoring, "packages/moxi/a.py", {"cache": [5.0], "comms": [5.0]})
    second = on_main(ignoring, "packages/moxi/b.py", {"cache": [3.0], "comms": [4.0]})
    # a record on a branch HEAD does not descend from is no ancestor
    git(ignoring, "switch", "-q", "-c", "side", "main")
    commit_file(ignoring, "packages/moxi/side.py")
    run_check(ignoring, Timed({"cache": [100.0], "comms": [100.0]}), full=True)
    git(ignoring, "switch", "-q", "work")
    commit_file(ignoring, "packages/cache/x.py")
    result = run_check(ignoring, Timed({"cache": [4.5], "comms": [4.0]}), full=True)
    assert first != second
    assert result.delta.commit == second and result.delta.whole
    assert result.delta.seconds == pytest.approx(1.5)
    assert f", delta +1.5s vs {second[:12]} |" in result.line()


def test_the_delta_compares_only_packages_run_the_same_way(ignoring):
    first = on_main(ignoring, "packages/moxi/a.py", {"cache": [5.0], "comms": [5.0]})
    commit_file(ignoring, "packages/cache/x.py")
    # a picked run (not --full) has no package to compare with a --full record
    assert run_check(ignoring, Timed({"cache": [1.0], "comms": [1.0]})).delta is None
    result = run_check(ignoring, Timed({"cache": [4.0], "comms": [1.0], "moxi": [1.0]}),
                       full=True)
    assert result.delta.commit == first and not result.delta.whole
    assert result.delta.packages == ("cache", "comms")
    assert f", delta -5.0s vs {first[:12]} (cache, comms) |" in result.line()


def test_a_plain_run_that_put_tier_tests_back_is_kept_and_compared_apart(ignoring):
    first = on_main(ignoring, "packages/moxi/a.py", {"cache": [5.0], "comms": [5.0]},
                    full=False)
    commit_file(ignoring, "packages/cache/x.py")
    result = run_check(ignoring, Timed({"cache": [5.0, (40.0, ["slow"])],
                                        "comms": [6.0, (1.0, ["build", "slow"])]}))
    record = json.loads((records(ignoring) / f"{head(ignoring)}.json").read_text())
    assert {name: entry["tiers"] for name, entry in record["packages"].items()} == {
        "cache": "plain+slow", "comms": "plain+build+slow"}
    # neither is compared with main's plain record, so no slowdown is reported
    assert result.delta is None
    result = run_check(ignoring, Timed({"cache": [5.5],
                                        "comms": [6.0, (1.0, ["build", "slow"])]}))
    assert result.delta.commit == first and result.delta.packages == ("cache",)
    assert result.delta.seconds == pytest.approx(0.5)


def test_head_s_own_record_is_not_its_ancestor(ignoring):
    git(ignoring, "switch", "-q", "main")
    commit_file(ignoring, "packages/moxi/a.py")
    run_check(ignoring, Timed({"moxi": [1.0]}), full=True)
    result = run_check(ignoring, Timed({"moxi": [1.0]}), full=True)
    assert result.kept is not None and result.delta is None


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="POSIX directory modes; root writes into a read-only directory")
def test_a_record_the_disk_refuses_is_said_and_the_line_still_prints(
        ignoring, monkeypatch, capsys):
    commit_file(ignoring, "packages/cache/x.py")
    where = records(ignoring)
    where.mkdir(parents=True)
    where.chmod(0o500)
    monkeypatch.setattr(check, "_run", Timed({"cache": [1.0], "comms": [2.0]}))
    monkeypatch.setattr(check.lint, "plan", lambda package, work, members: [])
    monkeypatch.chdir(ignoring)
    try:
        assert check.main(["--with-dependents"]) == 0
    finally:
        where.chmod(0o700)
    out, err = capsys.readouterr()
    assert f"durations: keeping no record for {head(ignoring)[:12]}" in err
    assert "Permission denied" in err
    assert LINE.match(out.splitlines()[-1]), out
    assert "| durations 3.0s, slowest 5% 67%, delta none |" in out
    assert list(where.iterdir()) == []


def test_the_records_are_in_git_s_own_dir_whatever_its_name(tmp_path):
    from moxi_dev import durations
    root = tmp_path / "dépôt"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    assert durations.records_dir(root) == root / ".git" / "moxi-dev" / "durations"


def test_outside_git_there_are_no_records_and_a_silent_git_is_not_outside(
        repo, tmp_path, monkeypatch, silent):
    from moxi_dev import durations
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert durations.records_dir(tmp_path) is None
    silent("rev-parse", "--path-format=absolute")
    with pytest.raises(durations.DurationsError, match="git gave no answer in 600 seconds"):
        durations.records_dir(repo)


def test_a_repository_git_refuses_to_read_is_not_outside_git(tmp_path):
    from moxi_dev import durations
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "core.repositoryformatversion", "99")
    with pytest.raises(durations.DurationsError, match="^git rev-parse --path-format=absolute "):
        durations.records_dir(tmp_path)


def test_a_silent_git_costs_the_record_or_the_delta_and_says_so(ignoring, silent, capsys,
                                                                 monkeypatch):
    on_main(ignoring, "packages/moxi/a.py", {"cache": [5.0]})
    commit_file(ignoring, "packages/cache/x.py")
    # Under `--full` no step but the delta asks for a merge base.
    silent("merge-base")
    result = run_check(ignoring, Timed({"cache": [4.0]}), full=True)
    assert result.code == 0 and result.kept is not None and result.delta is None
    assert ("durations: no delta (git merge-base main HEAD: git gave no answer in 600 "
            "seconds)") in capsys.readouterr().err
    result.kept.unlink()
    silent("rev-parse", "--path-format=absolute")
    result = run_check(ignoring, Timed({"cache": [4.0]}), full=True)
    assert result.code == 0 and result.kept is None and result.delta is None
    assert ("durations: keeping no record, and no delta (git rev-parse "
            "--path-format=absolute --git-common-dir: git gave no answer in 600 seconds)"
            ) in capsys.readouterr().err


def test_another_writer_s_part_file_is_left_alone(tmp_path):
    from moxi_dev import durations
    tmp_path = tmp_path / "records"
    tmp_path.mkdir()
    run = durations.PackageRun(tiers="plain", tests={"t::a": {"call": 1.0}})
    theirs = tmp_path / "abc.json.part"
    theirs.write_text("another check's half-written record\n")
    kept = durations.keep(tmp_path, "abc", {"cache": run})
    assert theirs.read_text() == "another check's half-written record\n"
    assert list(durations.read_record(kept)) == ["cache"]
    assert sorted(p.name for p in tmp_path.iterdir()) == [".lock", "abc.json",
                                                           "abc.json.part"]


def test_two_checks_keeping_one_commit_at_once_drop_neither_s_packages(tmp_path):
    from moxi_dev import durations
    tmp_path = tmp_path / "records"
    names = [f"p{i}" for i in range(16)]
    start = threading.Barrier(len(names))
    errors = []

    def keep(name):
        start.wait()
        try:
            for round_ in range(5):
                durations.keep(tmp_path, "abc", {name: durations.PackageRun(
                    tiers="plain", tests={f"t::{round_}": {"call": 1.0}})})
        except Exception as exc:  # noqa: BLE001 -- reported below
            errors.append(exc)

    threads = [threading.Thread(target=keep, args=(name,)) for name in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(durations.read_record(tmp_path / "abc.json")) == sorted(names)
    assert not list(tmp_path.glob("*.part"))


# --- --finding ------------------------------------------------------------------------------

def test_a_finding_runs_only_its_tests_and_a_package_without_one_is_none(ignoring):
    commit_file(ignoring, "packages/sessions/x.py")
    runs = Timed({"sessions": [1.0], "cache": [], "comms": []},
                 {lambda cmd, cwd: "pytest" in cmd and cwd.name != "sessions": 5})
    result = run_check(ignoring, runs, finding=["L50", "L51", "L50"])
    assert result.code == 0
    for env in suite_envs(runs).values():
        assert env[testing.FINDING_ENV] == "L50,L51"
    assert re.search(r"sessions pass \S+, cache none \S+, comms none \S+ \|",
                     result.line()), result.line()


def test_a_finding_no_test_carries_fails_the_check(ignoring, capsys):
    commit_file(ignoring, "packages/sessions/x.py")
    runs = Timed({"sessions": [], "cache": [], "comms": []},
                 {lambda cmd, cwd: "pytest" in cmd: 5})
    result = run_check(ignoring, runs, finding=["L50"], with_dependents=False)
    assert result.code == 1
    assert ("no test in sessions carries L50; a test in a package that depends on them "
            "needs --with-dependents\n") in capsys.readouterr().out
    result = run_check(ignoring, runs, finding=["L50"], with_dependents=True)
    assert result.code == 1
    assert "no test in sessions, cache, comms carries L50\n" in capsys.readouterr().out


def test_a_finding_in_a_package_without_the_kit_fails_it(ignoring, capsys):
    commit_file(ignoring, "packages/sessions/x.py")
    result = run_check(ignoring, Timed({}, write=False), finding=["L50"])
    assert result.code == 1
    assert all(ok is False for _, ok, _ in result.suites)
    assert "sessions: its tests don't load moxi_dev.testing" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["50", "l50", "L-50", "L5x", ""])
def test_a_bad_finding_stops_the_check(repo, capsys, name):
    runs = Runs()
    result = run_check(repo, runs, full=True, finding=[name])
    assert result.code == 2 and runs.calls == []
    assert "--finding takes a finding as L<n>" in capsys.readouterr().err


def test_main_reads_the_finding(repo, monkeypatch):
    seen = {}
    monkeypatch.setattr(check, "check", lambda root, **kw: seen.update(kw) or check.Result())
    monkeypatch.chdir(repo)
    check.main(["--finding", "L4", "--finding", "L9"])
    assert seen["finding"] == ["L4", "L9"]


# --- the timed tests held back ----------------------------------------------------------------

def pytest_calls(runs):
    """Each pytest run: (package, its xdist arguments, its MOXI_TEST_TIMED, its env)."""
    return [(cwd.name, cmd[3:], env.get(testing.TIMED_ENV), env)
            for cmd, cwd, env in runs.calls if "pytest" in cmd]


def test_full_holds_every_timed_test_and_runs_none(ignoring, monkeypatch):
    monkeypatch.setattr(check, "cpu_count", lambda: 6)
    runs = Timed({name: [1.0] for name in LAYOUT},
                 held={"turns": [0.5], "moxi": [0.25, 0.25]})
    result = run_check(ignoring, runs, full=True)
    assert result.code == 0
    # one session per package, under workers, holding the timed tests; no other session
    assert [(name, args, mode) for name, args, mode, _ in pytest_calls(runs)] == [
        (name, ["-n", "6", "--dist", "worksteal"], "hold") for name in LAYOUT]
    assert result.timed == 3
    assert "| timed held 3 |" in result.line()
    assert LINE.match(result.line()), result.line()


def test_a_picked_run_holds_the_timed_tests_and_counts_them(ignoring):
    commit_file(ignoring, "packages/sessions/x.py")
    runs = Timed({"sessions": [1.0], "cache": [1.0], "comms": [1.0]},
                 held={"sessions": [0.5], "comms": [0.5]})
    result = run_check(ignoring, runs)
    assert result.code == 0
    assert [(name, mode) for name, _, mode, _ in pytest_calls(runs)] == [
        ("sessions", "hold"), ("cache", "hold"), ("comms", "hold")]
    assert "| timed held 2 |" in result.line()


def test_held_timed_tests_have_no_times_in_the_durations_or_record(ignoring):
    commit_file(ignoring, "packages/cache/x.py")
    runs = Timed({"cache": [1.0], "comms": [2.0]},
                 held={"cache": [0.5, (4.0, ["slow"])]})
    result = run_check(ignoring, runs)
    assert "| durations 3.0s, " in result.line()
    cache = json.loads(result.kept.read_text())["packages"]["cache"]
    assert sorted(cache["tests"]) == ["tests/test_it.py::test_0"]
    assert cache["tiers"] == "plain"


def test_no_held_test_says_timed_none(ignoring):
    commit_file(ignoring, "packages/cache/x.py")
    runs = Timed({"cache": [1.0], "comms": [2.0]})
    result = run_check(ignoring, runs)
    assert [mode for _, _, mode, _ in pytest_calls(runs)] == ["hold", "hold"]
    assert "| timed none |" in result.line()


def test_a_check_that_stops_before_the_suites_says_timed_not_run(repo):
    runs = Runs({lambda cmd, cwd: cmd[:2] == ["uv", "lock"]: 1})
    assert "| no suites run | timed not run |" in run_check(repo, runs, full=True).line()


def test_a_package_whose_chosen_tests_are_all_timed_is_none(ignoring):
    commit_file(ignoring, "packages/cache/x.py")
    cache = lambda cmd, cwd: "pytest" in cmd and cwd.name == "cache"
    runs = Timed({"comms": [2.0]}, {cache: 5}, held={"cache": [0.5]})
    result = run_check(ignoring, runs)
    assert result.code == 0
    assert re.search(r"\| cache none \S+, comms pass \S+ \| timed held 1 \|",
                     result.line()), result.line()
    assert sorted(json.loads(result.kept.read_text())["packages"]) == ["comms"]


@pytest.mark.parametrize("findings, said", [
    (["L50"], "L50: its tests are timed; moxi-dev timed --finding L50 runs them"),
    (["L50", "L51"], ("L50, L51: their tests are timed; "
                      "moxi-dev timed --finding L50 --finding L51 runs them"))])
def test_a_finding_whose_tests_are_all_timed_points_at_the_timed_mode_and_passes(
        ignoring, capsys, findings, said):
    commit_file(ignoring, "packages/sessions/x.py")
    every = lambda cmd, cwd: "pytest" in cmd
    runs = Timed({"cache": [], "comms": []}, {every: 5}, held={"sessions": [0.5]})
    result = run_check(ignoring, runs, finding=findings)
    assert result.code == 0
    assert {mode for _, _, mode, _ in pytest_calls(runs)} == {"hold"}
    out = capsys.readouterr().out
    assert f"moxi-dev check: {said}\n" in out and "carries" not in out
    assert re.search(r"\| sessions none \S+, cache none \S+, comms none \S+ \| "
                     r"timed held 1 \|", result.line()), result.line()


def test_a_finding_whose_tests_ran_says_nothing_of_its_held_ones(ignoring, capsys):
    commit_file(ignoring, "packages/sessions/x.py")
    others = lambda cmd, cwd: "pytest" in cmd and cwd.name != "sessions"
    runs = Timed({"sessions": [1.0], "cache": [], "comms": []}, {others: 5},
                 held={"sessions": [0.5]})
    result = run_check(ignoring, runs, finding=["L50"])
    assert result.code == 0 and "are timed" not in capsys.readouterr().out


def test_the_suites_drop_a_caller_s_timed_setting(repo):
    runs = Runs()
    run_check(repo, runs, full=True,
              env={"PATH": "/usr/bin", testing.TIMED_ENV: "only"})
    assert {env[testing.TIMED_ENV] for _, _, _, env in pytest_calls(runs)} == {"hold"}


def test_the_suites_drop_a_caller_s_left_out_tiers(repo):
    runs = Runs()
    run_check(repo, runs, full=True,
              env={"PATH": "/usr/bin", testing.LEAVE_OUT_ENV: "slow"})
    assert all(testing.LEAVE_OUT_ENV not in env for _, _, _, env in pytest_calls(runs))


# --- where the suites keep their temp --------------------------------------------------

@pytest.fixture
def fake_temp(tmp_path, monkeypatch):
    """A Linux machine for moxi_dev.temp: a disk root on ext4 and a RAM root on tmpfs."""
    disk, ram = tmp_path / "disk", tmp_path / "shm"
    disk.mkdir()
    ram.mkdir()
    mounts = tmp_path / "mountinfo"
    mounts.write_text(f"1 0 0:1 / / rw - ext4 ext4 rw\n"
                      f"2 1 0:2 / {os.path.realpath(disk)} rw - ext4 ext4 rw\n"
                      f"3 1 0:3 / {os.path.realpath(ram)} rw - tmpfs tmpfs rw\n")
    where = temp.Places(platform="linux", disk_root=str(disk), ram_root=str(ram),
                        system_temp=str(disk), mountinfo=str(mounts))
    monkeypatch.setattr(temp, "_PLACES", where)
    return where


def _suite_envs(runs):
    return [env for cmd, _, env in runs.calls if "pytest" in cmd]


def test_a_check_moves_ram_to_disk_for_its_suites(repo, fake_temp):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs()
    result = run_check(repo, runs, env={"PATH": "/usr/bin", "MOXI_TEST_TEMP": "ram"})
    envs = _suite_envs(runs)
    assert envs and all(env["MOXI_TEST_TEMP"] == "disk" for env in envs)
    assert "| temp disk (ram asked; a check keeps its temp on disk) |" in result.line()
    assert LINE.match(result.line()), result.line()


def test_a_check_leaves_ram_to_the_suites_off_linux(repo, fake_temp, monkeypatch):
    monkeypatch.setattr(temp, "_PLACES", dataclasses.replace(fake_temp, platform="darwin"))
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs()
    result = run_check(repo, runs, env={"PATH": "/usr/bin", "MOXI_TEST_TEMP": "ram"})
    assert all(env["MOXI_TEST_TEMP"] == "ram" for env in _suite_envs(runs))
    assert "| temp disk (ram asked; no RAM filesystem on this system) |" in result.line()


def test_a_check_moves_a_temproot_in_memory_to_disk(repo, fake_temp):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs()
    given = {"PATH": "/usr/bin", "PYTEST_DEBUG_TEMPROOT": fake_temp.ram_root}
    result = run_check(repo, runs, env=given)
    for env in _suite_envs(runs):
        assert env["MOXI_TEST_TEMP"] == "disk"
        assert env["PYTEST_DEBUG_TEMPROOT"] == fake_temp.ram_root
    assert (f"| temp disk (PYTEST_DEBUG_TEMPROOT={fake_temp.ram_root} is in memory; a "
            "check keeps its temp on disk) |") in result.line()


def test_a_check_passes_a_disk_choice_through(repo, fake_temp, tmp_path):
    commit_file(repo, "packages/sessions/x.py")
    scratch = fake_temp.disk_root + "/scratch"
    os.mkdir(scratch)
    for given, field in (({}, "temp disk"),
                         ({"PYTEST_DEBUG_TEMPROOT": fake_temp.disk_root}, "temp disk"),
                         ({"PYTEST_DEBUG_TEMPROOT": scratch}, "temp PYTEST_DEBUG_TEMPROOT"),
                         ({"MOXI_TEST_TEMP": "disk"}, "temp disk")):
        runs = Runs()
        result = run_check(repo, runs, env={"PATH": "/usr/bin", **given})
        for env in _suite_envs(runs):
            assert env.get("MOXI_TEST_TEMP") == given.get("MOXI_TEST_TEMP")
            assert env.get("PYTEST_DEBUG_TEMPROOT") == given.get("PYTEST_DEBUG_TEMPROOT")
            assert not any(arg.startswith("--basetemp") for arg in runs.calls[0][0])
        assert f"| {field} |" in result.line()


def test_a_bad_setting_stops_the_check_and_still_sweeps(repo, fake_temp, capsys):
    swept = []
    result = run_check(repo, Runs(), env={"PATH": "/usr/bin", "MOXI_TEST_TEMP": "RAM"},
                       sweep=lambda: swept.append(1) or temp.Swept())
    assert result.code == 2 and result.lock == "not run"
    assert "MOXI_TEST_TEMP must be disk or ram; it is 'RAM'" in capsys.readouterr().err
    assert swept == [1]                                 # the end's sweep, by any path


def test_static_reads_no_temp_setting_and_sweeps_nothing(repo, fake_temp):
    def sweep():
        pytest.fail("a run that starts no test swept")

    result = run_check(repo, Runs(), static=True, sweep=sweep,
                       env={"PATH": "/usr/bin", "MOXI_TEST_TEMP": "RAM"})
    assert result.code == 0, "a bad MOXI_TEST_TEMP doesn't stop a run that makes no temp"
    assert "| temp not run |" in result.line()


def test_the_check_sweeps_at_its_start_after_each_suite_and_at_its_end(repo, capsys):
    commit_file(repo, "packages/sessions/x.py")
    runs = Runs({lambda cmd, cwd: "pytest" in cmd and cwd.name == "cache": -9})

    def sweep():
        runs.calls.append((["sweep"], Path("."), {}))
        first = len([c for c in runs.calls if c[0] == ["sweep"]]) == 1
        return temp.Swept(count=2, size=3 * 1024 ** 3) if first else temp.Swept()

    result = run_check(repo, runs, sweep=sweep)
    order = ["sweep" if cmd == ["sweep"] else cwd.name
             for cmd, cwd, _ in runs.calls if cmd == ["sweep"] or "pytest" in cmd]
    assert order == ["sweep", "sessions", "sweep", "cache", "sweep", "comms", "sweep",
                     "sweep"]
    assert result.code == 1                              # cache's suite died by a signal
    assert ("moxi-dev check: removed 2 test temp dirs (3.0 GiB) left by runs that ended "
            "without cleaning up") in capsys.readouterr().out


def test_a_suite_in_memory_after_all_is_named_in_the_summary(repo):
    commit_file(repo, "packages/sessions/x.py")

    class Writing(Runs):
        def __call__(self, cmd, cwd, env, /, *, timeout_s=None):
            if "pytest" in cmd and cwd.name in ("sessions", "cache"):
                chosen = {"mode": "disk", "root": "/tmp", "is_in_memory": True,
                          "why": "/var/tmp is not writable"}
                Path(env[testing.DURATIONS_ENV]).write_text(
                    json.dumps({"format": 1, "tests": {}, "temp": chosen}))
            return super().__call__(cmd, cwd, env, timeout_s=timeout_s)

    result = run_check(repo, Writing())
    assert ("| temp disk (2 suites in memory at /tmp: /var/tmp is not writable) |"
            in result.line())


def test_a_console_event_is_recorded_and_passed_on():
    """The console handler records the event and returns False, so the process
    keeps its usual handling: a real Ctrl-C still interrupts the check."""
    events = []
    assert check._record_console_event(events, 1) is False
    assert check._record_console_event(events, 0) is False
    assert [name for name, _at in events] == ["ctrl-break", "ctrl-c"]


def test_an_interrupted_run_says_what_was_running_and_raises_on(monkeypatch, tmp_path,
                                                                capsys):
    """An interrupt during a suite run names the command and the child, says
    what console events arrived, and raises on."""

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(check.proc, "run", interrupted)
    monkeypatch.setattr(check.proc, "last_interrupt",
                        lambda: {"argv": ["pytest"], "pid": 4321, "at": 0.0})
    with pytest.raises(KeyboardInterrupt):
        check._run(["pytest", "-q"], tmp_path, {}, timeout_s=30)
    said = capsys.readouterr().err
    assert "interrupted while running pytest (child 4321)" in said


# --- the skip on rounds' line passes ----------------------------------------------------

LISTS = "from moxi import modules\n\n\ndef test_it():\n    modules.scan()\n"


@pytest.fixture
def listed(repo, monkeypatch):
    """`repo` with a commit that touches sessions (one of whose test files lists the
    installed modules), turns (whose src lists them) and comms: the commit a line pass
    was recorded at."""
    monkeypatch.delenv(check.PASSED_ENV, raising=False)
    (repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(repo, "packages/sessions/tests/test_scan.py", LISTS)
    commit_file(repo, "packages/turns/src/moxi_turns/scan.py",
                "from moxi import modules\n\nmodules.scan()\n")
    commit_file(repo, "packages/comms/src/moxi_comms/one.py")
    return repo


def line_pass(root: Path) -> str:
    """The list naming a clean line pass at HEAD under its merge-base with main."""
    tip = git(root, "rev-parse", "HEAD").strip()
    return f"{tip}:{git(root, 'merge-base', 'main', 'HEAD').strip()}:clean"


def skip_check(root, given: str, **kw):
    runs, linted = Runs(), []

    def plan(package, work, members):
        linted.append(package.name)
        return []

    kw.setdefault("with_dependents", False)
    env = {"PATH": "/usr/bin", **kw.pop("env", {}), check.PASSED_ENV: given}
    result = check.check(root, run=runs, env=env, plan=plan, **kw)
    return result, runs, linted


def test_a_package_standing_at_an_earlier_commit_runs_only_its_listing_files(listed,
                                                                             capsys):
    earlier = line_pass(listed)
    commit_file(listed, "packages/comms/src/moxi_comms/two.py")
    capsys.readouterr()
    result, runs, linted = skip_check(listed, earlier)
    assert result.code == 0, result.line()
    suites = dict(runs.suites())
    # sessions runs only its listing file, with the suite's own command before it.
    assert suites["sessions"][-1] == "tests/test_scan.py"
    assert suites["sessions"][:-1] == suites["comms"]
    # turns lists in src: its whole suite runs; comms changed: so does its.
    assert "tests/test_scan.py" not in suites["turns"] + suites["comms"]
    assert linted == ["turns", "comms"]
    commit = earlier[:12]
    out = capsys.readouterr().out
    assert (f"moxi-dev check: sessions stands: the check rounds recorded at {commit} covered "
            f"it, and neither sessions, its declared moxi dependencies (2 packages) nor any "
            f"root file changed since; its suite is skipped but for 1 test file that lists "
            f"installed modules\n") in out
    match = LINE.match(result.line())
    assert match, result.line()
    assert match["skipped"] == f"sessions@{commit}"
    assert "sessions pass" in match["suites"] and "listing files only" in match["suites"]
    # The whole-tree steps still ran.
    assert result.lock == result.sync == result.tags == "pass"
    assert result.stamps == "none"
    assert result.kept is None or "sessions" not in json.loads(result.kept.read_text())


def test_at_the_tip_every_package_the_pass_covered_is_skipped_whole(listed, capsys):
    here = line_pass(listed)
    capsys.readouterr()
    result, runs, linted = skip_check(listed, here)
    assert result.code == 0 and runs.suites() == [] and linted == []
    out = capsys.readouterr().out
    for name in ("sessions", "turns", "comms"):
        assert (f"moxi-dev check: {name} stands: the check rounds recorded at this tip, "
                f"{here[:12]}, under the same settings passed it; skipped whole\n") in out
    assert LINE.match(result.line())["skipped"] == ", ".join(
        f"{name}@{here[:12]}" for name in ("sessions", "turns", "comms"))
    assert result.sync == "pass" and result.lint == []
    # With the dependents, cache wasn't covered by the pass: it runs whole.
    result, runs, linted = skip_check(listed, here, with_dependents=True)
    assert [name for name, _ in runs.suites()] == ["cache"] and linted == ["cache"]


def test_a_line_pass_skips_touched_suites_and_reader_files_still_run(reader_repo):
    (reader_repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(reader_repo, "packages/sessions/src/moxi_sessions/x.py")
    result, runs, linted = skip_check(reader_repo, line_pass(reader_repo))
    assert result.code == 0 and linted == []
    assert result.packages == ["sessions"] and result.suites == []
    assert [name for name, _ in runs.suites()] == ["cache", "comms"]
    assert result.kept is None and not records(reader_repo).exists()


def test_a_pass_git_gives_no_answer_about_skips_nothing_and_is_said(listed, silent, capsys):
    earlier = line_pass(listed)
    commit_file(listed, "packages/comms/src/moxi_comms/two.py")
    silent("merge-base", "--is-ancestor")
    capsys.readouterr()
    result, runs, _ = skip_check(listed, earlier)
    assert result.code == 0 and LINE.match(result.line())["skipped"] == "none"
    assert [name for name, _ in runs.suites()] == ["sessions", "turns", "comms"]
    assert (f"moxi-dev check: sessions: git did not say whether it stands on the check "
            f"rounds recorded at {earlier[:12]} (git merge-base --is-ancestor "
            ) in capsys.readouterr().out


def test_an_empty_list_skips_nothing_and_says_so(listed):
    result, runs, _ = skip_check(listed, "")
    assert [name for name, _ in runs.suites()] == ["sessions", "turns", "comms"]
    assert LINE.match(result.line())["skipped"] == "none"


def test_on_a_changed_tree_nothing_is_skipped(listed, capsys):
    here = line_pass(listed)
    (listed / "packages" / "sessions" / "loose.txt").write_text("x\n")
    capsys.readouterr()
    result, runs, _ = skip_check(listed, here)
    assert [name for name, _ in runs.suites()] == ["sessions", "turns", "comms"]
    assert ("moxi-dev check: the worktree has changes, so nothing is skipped\n"
            in capsys.readouterr().out)
    assert LINE.match(result.line())["skipped"] == "none"


@pytest.mark.parametrize("kw", [{"full": True}, {"finding": ["L1"]},
                                {"packages": ["sessions"]}, {"named": ["sessions"]}])
def test_the_list_is_ignored_where_the_check_runs_what_it_names(listed, kw):
    result, runs, _ = skip_check(listed, line_pass(listed), **kw)
    assert result.skipped is None and "skipped" not in result.line()
    assert "sessions" in [name for name, _ in runs.suites()]
    assert all("tests/test_scan.py" not in cmd for _, cmd in runs.suites())


def test_the_static_steps_pick_and_only_read_no_list(listed, monkeypatch, capsys):
    monkeypatch.setenv(check.PASSED_ENV, "nonsense")
    monkeypatch.chdir(listed)
    result = check.check(listed, static=True, env={check.PASSED_ENV: "nonsense"})
    assert result.skipped is None
    assert check.main(["--pick"]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["packages"]


def test_a_list_that_cant_be_read_stops_the_check(listed, capsys):
    result, runs, _ = skip_check(listed, "nonsense")
    assert result.code == 2 and runs.suites() == []
    assert "MOXI_ROUNDS_PASSED: entry 1 of the list" in capsys.readouterr().err


def test_the_check_takes_no_passed_flag_and_no_suite_inherits_the_list(listed):
    with pytest.raises(SystemExit):
        check._parser().parse_args(["--passed", line_pass(listed)])
    commit_file(listed, "packages/comms/src/moxi_comms/two.py")
    earlier = git(listed, "rev-parse", "HEAD~1").strip()
    _, runs, _ = skip_check(listed, line_pass(listed).replace(
        git(listed, "rev-parse", "HEAD").strip(), earlier))
    assert runs.suites()
    for cmd, _, env in runs.calls:
        if "pytest" in cmd:
            assert check.PASSED_ENV not in env
    assert check.PASSED_ENV in check.SUITE_DROPPED_ENV


def test_git_starts_with_a_copy_of_this_process_s_env(monkeypatch, tmp_path):
    calls = []

    def run(command, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")

    monkeypatch.setattr(proc, "run", run)
    monkeypatch.setenv("MADE_UP_SETTING", "one")
    check._git(tmp_path, "status", "--porcelain", "-z")
    env = calls[0]["env"]
    assert env == dict(os.environ) and env is not os.environ
    assert env["MADE_UP_SETTING"] == "one"


# --- parts: one of two halves of the check, and its receipt ------------------------------

def _digest(ids) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(ids, ensure_ascii=False, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()


class Parted(Runs):
    """A step runner whose suites write the kit's durations file as a part does: `tests`
    maps a package to its collected ids before the cut; each session keeps its part's
    stride of them and runs it, ending with exit 5 when the stride gives it none. `seen`
    holds the receipt as it read when each suite started."""

    def __init__(self, tests, codes=None, *, receipt=None, omitted=None):
        super().__init__(codes)
        self.tests = tests
        self.receipt = receipt
        self.omitted = omitted or {}
        self.seen = []

    def __call__(self, cmd, cwd, env, /, *, timeout_s=None):
        if "pytest" in cmd and self.receipt is not None:
            self.seen.append(json.loads(self.receipt.read_text()))
        code = super().__call__(cmd, cwd, env, timeout_s=timeout_s)
        name = Path(cwd).name
        if "pytest" not in cmd or name not in self.tests:
            return code
        k, n = map(int, env[testing.PART_ENV].split("/"))
        every = self.tests[name]
        kept = every[k - 1::n]
        body = {"tests": {nodeid: {"call": 0.1, "outcome": "passed"} for nodeid in kept},
                "part": {"part": f"{k}/{n}", "collected": len(every),
                         "digest": _digest(every), "selected": len(kept),
                         "ran": len(kept), "omitted": self.omitted.get(name, {}),
                         "agree": True}}
        Path(env[testing.DURATIONS_ENV]).write_text(json.dumps(body))
        return check.NO_TESTS if not kept and code == 0 else code


def _ids(name, count):
    return [f"tests/test_{name}.py::test_{number}" for number in range(count)]


def part_check(root, runs, receipt, part=(1, 2), **kw):
    return run_check(root, runs, part=part, receipt=receipt, **kw)


@pytest.mark.parametrize("args, said", [
    (["--part", "1/2"], "--part needs --receipt"),
    (["--receipt", "r.json"], "--receipt goes only with --part"),
    (["--part", "3/2", "--receipt", "r.json"], "--part takes K/2"),
    (["--part", "0/2", "--receipt", "r.json"], "--part takes K/2"),
    (["--part", "1/3", "--receipt", "r.json"], "--part takes K/2"),
    (["--part", "2", "--receipt", "r.json"], "--part takes K/2"),
    (["--part", "a/b", "--receipt", "r.json"], "--part takes K/2"),
    (["--part", "1/2", "--receipt", "r.json", "--static"], "--part cannot be combined"),
    (["--part", "1/2", "--receipt", "r.json", "--only", "refs"], "--part cannot be combined"),
    (["--part", "1/2", "--receipt", "r.json", "--pick"], "--part cannot be combined"),
])
def test_a_part_takes_k_of_2_with_a_receipt_and_refuses_every_other_form(
        repo, monkeypatch, capsys, args, said):
    runs = Runs()
    monkeypatch.setattr(check, "_run", runs)
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit) as stop:
        check.main(args)
    assert stop.value.code == 2
    assert said in capsys.readouterr().err
    assert runs.calls == [] and not (repo / "r.json").exists()


def test_part_of_reads_both_parts_and_nothing_else():
    assert check.part_of("1/2") == (1, 2) and check.part_of(" 2/2 ") == (2, 2)
    for bad in ("1/1", "2/4", "-1/2", "1/2/2", ""):
        with pytest.raises(check.CheckError, match="K from 1 to 2"):
            check.part_of(bad)


def test_main_hands_the_part_and_an_absolute_receipt_to_the_check(repo, monkeypatch):
    seen = {}

    def fake(root, **kw):
        seen.update(kw)
        return check.Result(code=0)

    monkeypatch.setattr(check, "check", fake)
    monkeypatch.setattr(check.scope, "skip_reason", lambda found, host: "test")
    monkeypatch.chdir(repo)
    monkeypatch.setenv(check.WORKERS_ENV, "2")
    monkeypatch.setenv("MOXI_TEST_MEMORY_MAX_MIB", "none")
    assert check.main(["--part", "2/2", "--receipt", "out/r.json"]) == 0
    assert seen["part"] == (2, 2) and seen["receipt"] == repo / "out" / "r.json"


def test_each_part_runs_the_same_plan_and_gives_every_session_its_part(reader_repo,
                                                                      tmp_path, capsys):
    """The dependent reader: both parts run the touched suite and the dependent files,
    each session under its part, and between them cover every test once."""
    (reader_repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(reader_repo, "packages/sessions/src/moxi_sessions/x.py")
    tests = {"sessions": _ids("sessions", 5), "cache": _ids("cache", 3),
             "comms": _ids("comms", 1)}
    receipts, plans = [], []
    for k in (1, 2):
        runs = Parted(tests)
        receipt = tmp_path / f"part-{k}.json"
        result = part_check(reader_repo, runs, receipt, part=(k, 2), base="main",
                            target="main", with_dependents=False)
        assert result.code == 0, result.line()
        assert f"| packages: sessions | part {k}/2 | lock pass" in result.line()
        plans.append(runs.suites())
        for cmd, cwd, env in runs.calls:
            if "pytest" in cmd:
                assert env[testing.PART_ENV] == f"{k}/2"
        receipts.append(json.loads(receipt.read_text()))
    # The same plan, word for word, in both parts.
    assert plans[0] == plans[1]
    first, second = receipts
    assert first["format"] == second["format"] == 1
    assert (first["part"], second["part"]) == ("1/2", "2/2")
    assert first["tip"] == second["tip"] == head(reader_repo)
    assert first["base"] == second["base"] == git(reader_repo, "rev-parse", "main").strip()
    assert first["packages"] == second["packages"] == ["sessions"]
    assert first["complete"] and second["complete"]
    assert set(first["steps"]) == {*check.RECEIPT_STEPS, "lint"}
    assert first["steps"]["lock"] == "pass" and first["steps"]["lint"] == "none"
    roles = [(one["package"], one["role"]) for one in first["sessions"]]
    assert roles == [("sessions", "suite"), ("cache", "readers"), ("comms", "readers")]
    for one, other in zip(first["sessions"], second["sessions"]):
        assert {key: value for key, value in one.items()
                if key not in ("selected", "ran", "selector", "empty", "exit")} == \
               {key: value for key, value in other.items()
                if key not in ("selected", "ran", "selector", "empty", "exit")}
        assert one["selected"] + other["selected"] == one["collected"]
        assert one["ran"] + other["ran"] == one["collected"]
    reader = first["sessions"][1]
    assert reader["files"] == sorted(reader["files"]) and all(
        path.startswith("tests/") for path in reader["files"])
    assert reader["selector"]["marks"] == check._READER_MARKS
    assert reader["selector"]["leave_out"] == ["browser"]
    # comms has one test: the second part of it is a proven empty half.
    comms = second["sessions"][2]
    assert (comms["selected"], comms["exit"], comms["empty"]) == (0, check.NO_TESTS, True)


def test_an_odd_count_s_halves_are_the_whole_collection_and_share_no_test(ignoring,
                                                                         tmp_path):
    repo = ignoring
    commit_file(repo, "packages/turns/src/moxi_turns/x.py")
    every = _ids("turns", 7)
    halves = []
    for k in (1, 2):
        runs = Parted({"turns": every, "comms": _ids("comms", 2)})
        receipt = tmp_path / f"{k}.json"
        assert part_check(repo, runs, receipt, part=(k, 2)).code == 0
        found = json.loads(receipt.read_text())["sessions"][0]
        assert found["package"] == "turns" and found["collected"] == 7
        halves.append(sorted(check.durations.load_run(
            repo / check.RUN_DIR / "turns.durations.json")))
    assert [len(half) for half in halves] == [4, 3]
    assert not set(halves[0]) & set(halves[1])
    assert sorted(halves[0] + halves[1]) == sorted(every)


def test_the_receipt_lists_every_session_before_the_first_runs(reader_repo, tmp_path):
    (reader_repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(reader_repo, "packages/sessions/src/moxi_sessions/x.py")
    receipt = tmp_path / "r.json"
    runs = Parted({"sessions": _ids("sessions", 2), "cache": _ids("cache", 2),
                   "comms": _ids("comms", 2)}, receipt=receipt)
    part_check(reader_repo, runs, receipt, with_dependents=False)
    first = runs.seen[0]
    assert not first["complete"]
    assert [one["package"] for one in first["sessions"]] == ["sessions", "cache", "comms"]
    assert all(one["exit"] is None and one["digest"] is None for one in first["sessions"])
    # Each session's end is written before the next starts.
    assert [one["exit"] for one in runs.seen[2]["sessions"]] == [0, 0, None]


def test_a_run_cut_at_its_bound_leaves_a_receipt_that_reads_incomplete(repo, tmp_path):
    commit_file(repo, "packages/turns/src/moxi_turns/x.py")

    class Cut(Parted):
        def __call__(self, cmd, cwd, env, /, *, timeout_s=None):
            code = super().__call__(cmd, cwd, env, timeout_s=timeout_s)
            if "pytest" in cmd and Path(cwd).name == "comms":
                # The kit wrote its collection at once; the run never ended.
                where = Path(env[testing.DURATIONS_ENV])
                body = json.loads(where.read_text())
                body["part"]["ran"] = None
                del body["tests"]
                where.write_text(json.dumps(body))
                raise subprocess.TimeoutExpired(cmd, timeout_s)
            return code

    receipt = tmp_path / "r.json"
    runs = Cut({"turns": _ids("turns", 3), "comms": _ids("comms", 3)})
    result = part_check(repo, runs, receipt, env={"PATH": "/usr/bin",
                                                  check.SUITE_BOUND_ENV: "5"})
    assert result.code == codes.TEMPFAIL
    found = json.loads(receipt.read_text())
    assert not found["complete"]
    comms = [one for one in found["sessions"] if one["package"] == "comms"][0]
    assert comms["cut"] and comms["exit"] is None and comms["ran"] is None
    assert comms["collected"] == 3 and comms["digest"] == _digest(_ids("comms", 3))


def test_a_check_stopped_before_its_sessions_leaves_no_session_list(repo, tmp_path):
    commit_file(repo, "packages/turns/src/moxi_turns/x.py")
    receipt = tmp_path / "r.json"
    runs = Parted({}, {lambda cmd, cwd: cmd[:2] == ["uv", "lock"]: 1})
    assert part_check(repo, runs, receipt).code == 1
    found = json.loads(receipt.read_text())
    assert found["sessions"] is None and not found["complete"]
    assert found["steps"]["lock"] == "fail" and found["steps"]["sync"] == "not run"


EARLIER = {"format": 1, "complete": True, "tip": "earlier", "sessions": []}


@pytest.mark.parametrize("kw, said", [
    ({"base": "no-such-revision-xyz"}, "no merge base of no-such-revision-xyz"),
    ({"named": ["no-such-package"]}, "names no workspace package: no-such-package"),
])
def test_a_check_that_fails_before_its_pick_leaves_no_earlier_receipt(repo, tmp_path,
                                                                       capsys, kw, said):
    """A receipt an earlier run left never reads complete for a run that stopped before
    its sessions: a bad base, and another error before the pick."""
    commit_file(repo, "packages/turns/src/moxi_turns/x.py")
    receipt = tmp_path / "r.json"
    receipt.write_text(json.dumps(EARLIER))
    runs = Parted({"turns": _ids("turns", 2)})
    assert part_check(repo, runs, receipt, **kw).code == 2
    assert said in capsys.readouterr().err
    assert not receipt.exists()
    assert not [cmd for cmd, cwd, env in runs.calls if "pytest" in cmd]


def test_an_earlier_receipt_that_cannot_be_removed_stops_the_check_before_anything_runs(
        repo, tmp_path, monkeypatch, capsys):
    commit_file(repo, "packages/turns/src/moxi_turns/x.py")
    receipt = tmp_path / "r.json"
    receipt.write_text(json.dumps(EARLIER))
    real = Path.unlink

    def unlink(self, *args, **kw):
        if self == receipt:
            raise PermissionError(13, "in use", str(self))
        real(self, *args, **kw)

    monkeypatch.setattr(Path, "unlink", unlink)
    runs = Parted({"turns": _ids("turns", 2)})
    result = part_check(repo, runs, receipt)
    assert result.code == 2 and result.packages is None
    assert "could not remove the earlier receipt" in capsys.readouterr().err
    assert runs.calls == []
    # The file stands as it was, and nothing wrote it again.
    assert json.loads(receipt.read_text()) == EARLIER


def test_a_session_that_says_nothing_of_its_collection_leaves_the_receipt_incomplete(
        repo, tmp_path):
    commit_file(repo, "packages/turns/src/moxi_turns/x.py")
    receipt = tmp_path / "r.json"
    assert part_check(repo, Runs(), receipt).code == 0
    found = json.loads(receipt.read_text())
    assert not found["complete"]
    assert all(one["exit"] == 0 and one["digest"] is None for one in found["sessions"])


HELD = ["tests/test_comms.py::test_timed"]


@pytest.mark.parametrize("collected, part, held, passes", [
    (1, (2, 2), [], True),      # the one test is the first part's
    (0, (1, 2), [], False),     # nothing collected, nothing held, proves no half
    (0, (2, 2), [], False),
    (3, (2, 2), [], False),     # the stride gives part 2 a test: none selected is no proof
    (0, (1, 2), HELD, True),    # the hold took every test: each part holds none
    (0, (2, 2), HELD, True),
])
def test_exit_5_passes_only_with_a_receipt_that_proves_an_empty_half(
        repo, tmp_path, collected, part, held, passes):
    """The empty half, and the session whose tests the timed hold took all."""
    commit_file(repo, "packages/comms/src/moxi_comms/x.py")

    class Empty(Parted):
        def __call__(self, cmd, cwd, env, /, *, timeout_s=None):
            code = super().__call__(cmd, cwd, env, timeout_s=timeout_s)
            if "pytest" in cmd and Path(cwd).name == "comms":
                where = Path(env[testing.DURATIONS_ENV])
                body = json.loads(where.read_text())
                body["part"].update(selected=0, ran=0)
                body["tests"] = {}
                body["held"] = held
                where.write_text(json.dumps(body))
                return check.NO_TESTS
            return code

    receipt = tmp_path / "r.json"
    runs = Empty({"comms": _ids("comms", collected)})
    result = part_check(repo, runs, receipt, part=part)
    assert result.suites == [("comms", None if passes else False, pytest.approx(
        result.suites[0][2]))]
    assert result.code == (0 if passes else 1)
    found = json.loads(receipt.read_text())["sessions"][0]
    assert found["empty"] is passes and found["exit"] == check.NO_TESTS
    # The run ended and said what it collected: complete, whatever its exit says.
    assert json.loads(receipt.read_text())["complete"]


def test_exit_5_without_a_part_stays_a_failure(repo):
    commit_file(repo, "packages/comms/src/moxi_comms/x.py")
    runs = Runs({lambda cmd, cwd: "pytest" in cmd: check.NO_TESTS})
    result = run_check(repo, runs)
    assert result.code == 1 and result.suites[0][1] is False


@pytest.mark.parametrize("found, part, proves", [
    ({"collected": 1, "selected": 0, "part": "2/2", "digest": "d", "agree": True},
     (2, 2), True),
    ({"collected": 1, "selected": 0, "part": "2/2", "digest": "d", "agree": False},
     (2, 2), False),
    ({"collected": 1, "selected": 0, "part": "1/2", "digest": "d", "agree": True},
     (2, 2), False),
    ({"collected": 1, "selected": 0, "part": "2/2", "digest": None, "agree": True},
     (2, 2), False),
    ({"collected": 2, "selected": 0, "part": "2/2", "digest": "d", "agree": True},
     (2, 2), False),
    (None, (2, 2), False),
    ({"collected": 1, "selected": 0, "part": "2/2", "digest": "d", "agree": True},
     None, False),
])
def test_an_empty_half_is_proven_only_by_its_own_part_s_agreed_collection(found, part,
                                                                         proves):
    assert check.empty_half(found, part) is proves
    # A hold proves nothing where the collection held a test.
    assert check.empty_half(found, part, HELD) is proves


@pytest.mark.parametrize("found, part, held, proves", [
    ({"collected": 0, "selected": 0, "part": "1/2", "digest": "d", "agree": True},
     (1, 2), HELD, True),
    ({"collected": 0, "selected": 0, "part": "2/2", "digest": "d", "agree": True},
     (2, 2), HELD, True),
    ({"collected": 0, "selected": 0, "part": "1/2", "digest": "d", "agree": True},
     (1, 2), [], False),
    ({"collected": 0, "selected": 0, "part": "1/2", "digest": "d", "agree": False},
     (1, 2), HELD, False),
    ({"collected": 0, "selected": 0, "part": "2/2", "digest": "d", "agree": True},
     (1, 2), HELD, False),
    ({"collected": 0, "selected": 0, "part": "1/2", "digest": None, "agree": True},
     (1, 2), HELD, False),
    ({"collected": 0, "selected": 1, "part": "1/2", "digest": "d", "agree": True},
     (1, 2), HELD, False),
    ({"collected": False, "selected": 0, "part": "1/2", "digest": "d", "agree": True},
     (1, 2), HELD, False),
])
def test_an_empty_collection_proves_an_empty_half_only_when_the_hold_took_every_test(
        found, part, held, proves):
    assert check.empty_half(found, part, held) is proves


def test_a_part_reads_no_line_pass_and_keeps_no_durations_record(listed, tmp_path, capsys):
    capsys.readouterr()
    receipt = tmp_path / "r.json"
    runs = Parted({name: _ids(name, 2) for name in ("sessions", "turns", "comms")})
    env = {"PATH": "/usr/bin", check.PASSED_ENV: line_pass(listed)}
    result = check.check(listed, run=runs, env=env, plan=lambda package, work, members: [],
                         part=(1, 2), receipt=receipt)
    assert result.code == 0, result.line()
    assert result.skipped is None and "stands" not in capsys.readouterr().out
    assert sorted(name for name, _ in runs.suites()) == ["comms", "sessions", "turns"]
    assert result.kept is None and result.delta is None
    assert not records(listed).exists()
    # The same check without the part stands on the pass and keeps its record.
    whole = check.check(listed, run=Timed({"comms": [1.0]}), env=env,
                        plan=lambda package, work, members: [])
    assert whole.skipped


def test_a_browser_omission_is_in_the_receipt_of_each_part(browser_repo, tmp_path):
    found = []
    for k in (1, 2):
        runs = Parted({"ui": _ids("ui", 4)}, omitted={"ui": {"browser": 3}})
        receipt = tmp_path / f"{k}.json"
        part_check(browser_repo, runs, receipt, part=(k, 2), probe=Probe("no Chromium"),
                   with_dependents=False, named=["ui"])
        found.append(json.loads(receipt.read_text())["sessions"][0])
        ui = [env for cmd, cwd, env in runs.calls if "pytest" in cmd][0]
        assert ui[testing.LEAVE_OUT_ENV] == "browser"
    for one in found:
        assert one["browser"] == "left out" and one["omitted"] == {"browser": 3}
        assert one["selector"]["leave_out"] == ["browser"]
    started = tmp_path / "started.json"
    part_check(browser_repo, Parted({"ui": _ids("ui", 4)}), started, probe=Probe(),
               with_dependents=False, named=["ui"])
    shown = json.loads(started.read_text())["sessions"][0]
    assert shown["browser"] == "run" and shown["selector"]["marks"] == check.WITH_BROWSER


def test_a_failed_receipt_write_leaves_the_last_receipt_whole(repo, tmp_path, monkeypatch,
                                                              capsys):
    commit_file(repo, "packages/turns/src/moxi_turns/x.py")
    receipt = tmp_path / "out" / "r.json"
    real = os.replace
    writes = []

    def replace(src, dst):
        writes.append(Path(src).read_text())
        if len(writes) == 2:
            raise OSError("disk full")
        real(src, dst)

    monkeypatch.setattr(check.os, "replace", replace)
    result = part_check(repo, Parted({"turns": _ids("turns", 2)}), receipt)
    assert result.code == 2
    assert "could not write the receipt" in capsys.readouterr().err
    # Each write went to a part file first; the one that failed left the receipt as the
    # last whole write made it, and no part file.
    assert json.loads(receipt.read_text()) == json.loads(writes[-1]) or \
        json.loads(receipt.read_text()) == json.loads(writes[0])
    assert [path.name for path in receipt.parent.iterdir()] == ["r.json"]


def test_a_part_with_no_receipt_or_a_receipt_with_no_part_is_refused(repo):
    with pytest.raises(ValueError):
        check.check(repo, part=(1, 2))
    with pytest.raises(ValueError):
        check.check(repo, receipt=repo / "r.json")


@pytest.mark.parametrize("code, ran", [(2, 1), (0, 1)])
def test_an_interrupted_session_or_one_that_ran_less_than_it_selected_is_incomplete(
        repo, tmp_path, code, ran):
    """The cut, from inside: pytest interrupted, or a run short of its selection."""
    commit_file(repo, "packages/turns/src/moxi_turns/x.py")

    class Short(Parted):
        def __call__(self, cmd, cwd, env, /, *, timeout_s=None):
            done = super().__call__(cmd, cwd, env, timeout_s=timeout_s)
            if "pytest" in cmd and Path(cwd).name == "turns":
                where = Path(env[testing.DURATIONS_ENV])
                body = json.loads(where.read_text())
                body["part"]["ran"] = ran
                where.write_text(json.dumps(body))
                return code
            return done

    receipt = tmp_path / "r.json"
    part_check(repo, Short({"turns": _ids("turns", 4), "comms": _ids("comms", 2)}), receipt)
    found = json.loads(receipt.read_text())
    turns = [one for one in found["sessions"] if one["package"] == "turns"][0]
    assert (turns["exit"], turns["selected"], turns["ran"]) == (code, 2, ran)
    assert not found["complete"]
