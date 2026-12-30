"""The link to repo: the two git hook pieces, their registration by install and SETUP, the
setting that switches them, and the doctor's row.

repo is a stand-in on the core's site fixture, so no test runs another module's code or
binary. The stand-in's `git` and `changes` run real git; the rows that build a real work
tree are `slow`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import loadout_kit as kit
import pytest
from moxi_dev.testing import timed_slack

from moxi import times

from moxi_loadout import doctor, gitpiece, install, repo_link, setup

GLOBS = ("packages/loadout/src/moxi_loadout/gitpiece.py",
         "packages/loadout/src/moxi_loadout/repo_link.py",
         "packages/loadout/tests/test_repo_piece.py")

API = '''
import json, os, subprocess, time


class Failure(Exception):
    code = 1

    def __init__(self, text, *, lines=None):
        super().__init__(text)
        self.text = text
        self.lines = list(lines or [])


class Report:
    def __init__(self):
        self.lines, self.problems, self.chain = [], [], []

    @property
    def ok(self):
        return not self.problems


class Outcome:
    def __init__(self, kind, lines=()):
        self.kind, self.lines = kind, tuple(lines)

    @classmethod
    def ok(cls):
        return cls("ok")

    @classmethod
    def notice(cls, line):
        return cls("notice", (line,))

    def __repr__(self):
        return f"Outcome.{self.kind}{self.lines!r}"


def _log(*words):
    with open(os.environ["FAKE_REPO_CALLS"], "a") as fh:
        fh.write(" ".join(str(w) for w in words) + "\\n")


def _state():
    path = os.environ["FAKE_REPO_STATE"]
    if not os.path.exists(path):
        return {}
    with open(path) as fh:
        return json.load(fh)


def _save(state):
    with open(os.environ["FAKE_REPO_STATE"], "w") as fh:
        json.dump(state, fh)


def _key(path):
    return os.path.realpath(path)


def _fail():
    why = os.environ.get("FAKE_REPO_FAIL")
    if why:
        raise Failure(why, lines=["git said no"])


def add(path, *ids):
    _log("add", path, *ids)
    _fail()
    state = _state()
    mine = state.setdefault(_key(path), {})
    report = Report()
    for pid in ids:
        mine[pid] = {"enabled": True}
        report.lines.append(f"added {pid} in {path}")
    _save(state)
    return report


def remove(path, *ids):
    _log("remove", path, *ids)
    _fail()
    state = _state()
    mine = state.setdefault(_key(path), {})
    report = Report()
    for pid in ids:
        mine.pop(pid, None)
        report.lines.append(f"removed {pid} from {path}")
    _save(state)
    return report


def status(path=None):
    _fail()
    if os.environ.get("FAKE_REPO_STATUS") == "timeout":
        raise subprocess.TimeoutExpired(["git", "rev-parse"], 30)
    if os.environ.get("FAKE_REPO_STATUS") == "slow":
        time.sleep(2)
        return []
    mine = _state().get(_key(path), {})
    return [{"root": path, "pieces": [{"id": pid, **row} for pid, row in mine.items()]}]


def _env():
    return {k: v for k, v in os.environ.items()
            if not k.startswith("GIT_") or k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}


def git(root, *args, timeout_s=30.0, stdin_data=None):
    done = subprocess.run(["git", "-C", os.fspath(root), *args], input=stdin_data,
                          capture_output=True, timeout=timeout_s, env=_env())
    return subprocess.CompletedProcess(done.args, done.returncode,
                                       done.stdout.decode(), done.stderr.decode())


def changes(root, *, staged=True, rev_range=None, paths=(), timeout_s=30.0):
    _log("changes", root, *rev_range, *paths)
    a, b = rev_range
    tail = ["--", *(":(literal)" + p for p in paths)]
    done = subprocess.run(["git", "-C", os.fspath(root), "diff-tree", "-r", "--name-only",
                           "-z", a, b, *tail], capture_output=True, check=True,
                          timeout=timeout_s, env=_env())
    return [p for p in done.stdout.decode().split("\\0") if p]
'''


class Repo:
    """The stand-in repo's state and calls."""

    def __init__(self, tmp_path):
        self.state_file = tmp_path / "fake-repo-state.json"
        self.calls_file = tmp_path / "fake-repo-calls"

    def pieces(self, path) -> dict:
        if not self.state_file.exists():
            return {}
        return json.loads(self.state_file.read_text()).get(os.path.realpath(path), {})

    def calls(self) -> list[str]:
        if not self.calls_file.exists():
            return []
        return self.calls_file.read_text().splitlines()

    def verbs(self) -> list[str]:
        return [c for c in self.calls() if c.split()[0] in ("add", "remove")]


@pytest.fixture
def repo(site, tmp_path, monkeypatch):
    """A stand-in repo module offering interface 1."""
    site.module("repo", API="'moxi_repo.api'", files={"api.py": API})
    stand = Repo(tmp_path)
    monkeypatch.setenv("FAKE_REPO_STATE", str(stand.state_file))
    monkeypatch.setenv("FAKE_REPO_CALLS", str(stand.calls_file))
    return stand


@pytest.fixture
def no_repo(site):
    """No repo installed: the site shows only moxi and loadout."""
    return site


def git(cwd, *args, check: bool = True) -> str:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") or k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                          check=check, env=env).stdout.strip()


def commit(root, path: str, text: str = "x\n", message: str = "change") -> str:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    git(root, "add", "--", path)
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


class Ctx:
    """The parts of repo's `HookContext` the piece reads."""

    def __init__(self, event: str, root):
        self.event = event
        self.root = None if root is None else str(root)


class Installs:
    """`moxi.proc.run` for the child install: each call recorded, an answer given."""

    def __init__(self, monkeypatch):
        from moxi import proc

        self.calls: list[dict] = []
        self.answer = subprocess.CompletedProcess([], 0, b"", b"")
        real = proc.run

        def run(argv, **kwargs):
            if "moxi_loadout" in argv[1:4]:
                self.calls.append({"argv": list(argv), **kwargs})
                if isinstance(self.answer, BaseException):
                    raise self.answer
                return self.answer
            return real(argv, **kwargs)

        monkeypatch.setattr(proc, "run", run)


@pytest.fixture
def installs(monkeypatch):
    return Installs(monkeypatch)


def records() -> dict:
    from moxi import doctor as core_doctor
    from moxi import paths

    path = paths.Layout("loadout").state_dir() / core_doctor.RECORDS_FILE
    return json.loads(path.read_text()) if path.exists() else {}


# -- the declarations ----------------------------------------------------------------------

def test_each_declaration_names_its_event_the_one_target_and_fails_open():
    for decl, event in ((gitpiece.REINSTALL_COMMIT, "post-commit"),
                        (gitpiece.REINSTALL_MERGE, "post-merge")):
        assert decl["event"] == event
        assert decl["target"] == "moxi_loadout.gitpiece:run"
        assert decl["fail"] == "open" and decl["order"] == 50
        assert decl["doc"] and "\n" not in decl["doc"] and "settings" not in decl


def test_the_package_declares_both_pieces_in_repos_group():
    from importlib.metadata import entry_points

    found = {e.name: e.value for e in entry_points(group="moxi.repo.git_hooks")}
    assert found["loadout.reinstall-commit"] == "moxi_loadout.gitpiece:REINSTALL_COMMIT"
    assert found["loadout.reinstall-merge"] == "moxi_loadout.gitpiece:REINSTALL_MERGE"
    assert repo_link.PIECES == ("loadout/reinstall-commit", "loadout/reinstall-merge")


def test_repo_is_optional_with_its_extra():
    import tomllib
    from pathlib import Path

    from moxi_loadout import module

    assert "repo" in module.OPTIONAL
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    # Floor first, then the ceiling. A release raises the floor, so only the name and
    # the ceiling are pinned.
    import re

    [requirement] = project["optional-dependencies"]["repo"]
    assert re.fullmatch(r"moxi-repo>=[0-9.]+,<0\.2", requirement), requirement


def test_the_setting_defaults_on_and_needs_repo(loadout_dir):
    from moxi_loadout import settings

    kit.configure(loadout_dir)
    assert settings.read().reinstall_on_commit is True
    key = settings.schema().keys["reinstall_on_commit"]
    assert key.needs == "repo" and key.type == "bool"


# -- the piece's import --------------------------------------------------------------------

def test_the_piece_imports_nothing_but_the_standard_library():
    code = ("import sys; before = set(sys.modules); import moxi_loadout.gitpiece; "
            "print(' '.join(sorted(set(sys.modules) - before)))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, check=True)
    added = set(done.stdout.split())
    assert {m for m in added if m.split(".")[0] not in sys.stdlib_module_names} == {
        "moxi_loadout", "moxi_loadout.gitpiece"}


@pytest.mark.timed
def test_the_piece_imports_in_under_10_ms(timed_reading):
    """Repo's runner pays this import on every commit; the median of five runs, measured
    again twice if the machine was busy."""
    import statistics

    def once() -> int:
        done = subprocess.run([sys.executable, "-I", "-X", "importtime", "-c",
                               "import moxi_loadout.gitpiece"], capture_output=True,
                              text=True, timeout=60)
        total = 0
        for line in done.stderr.splitlines():
            parts = line.split("|")
            if len(parts) == 3 and parts[2].strip() == "moxi_loadout.gitpiece":
                total = int(parts[1])
        return total

    for _ in range(3):
        times = [once() for _ in range(5)]
        if statistics.median(times) < 10_000:
            break
        time.sleep(1)
    timed_reading(statistics.median(times), 10_000, "us", clock="child")
    assert statistics.median(times) < 10_000 * timed_slack(), times


# -- the piece's skips, without git ----------------------------------------------------------

def test_no_root_is_skipped(repo, loadout_dir, installs):
    kit.configure(loadout_dir)
    assert gitpiece.run(Ctx("post-commit", None)).kind == "ok"
    assert installs.calls == []


def test_the_setting_off_skips_before_any_git(repo, loadout_dir, installs):
    from moxi import config

    kit.configure(loadout_dir)
    config.set_value("loadout", "reinstall_on_commit", "false", by="test")
    assert gitpiece.run(Ctx("post-commit", loadout_dir)).kind == "ok"
    assert installs.calls == [] and repo.calls() == []


def test_a_commit_in_another_repository_is_skipped(repo, loadout_dir, tmp_path, installs):
    kit.configure(loadout_dir)
    other = tmp_path / "other"
    other.mkdir()
    assert gitpiece.run(Ctx("post-commit", other)).kind == "ok"
    assert installs.calls == [] and repo.calls() == []


def test_the_clean_env_drops_gits_local_and_pathspec_variables(monkeypatch):
    leaked = {"GIT_DIR": "/elsewhere/.git", "GIT_INDEX_FILE": "/elsewhere/index",
              "GIT_WORK_TREE": "/elsewhere", "GIT_PREFIX": "sub/",
              "GIT_LITERAL_PATHSPECS": "1", "GIT_GLOB_PATHSPECS": "1",
              "GIT_NOGLOB_PATHSPECS": "1", "GIT_ICASE_PATHSPECS": "1"}
    for k, v in leaked.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("SAMPLE_KEPT", "yes")
    env = gitpiece.clean_env()
    assert not set(leaked) & set(env)
    assert env["SAMPLE_KEPT"] == "yes" and env["HOME"] == os.environ["HOME"]


def test_the_clean_env_drops_the_variables_that_carry_git_settings(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'core.excludesFile'='/elsewhere'")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    assert not {"GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"} & set(gitpiece.clean_env())


# -- the piece against real git ------------------------------------------------------------

@pytest.fixture
def tree(repo, loadout_dir, tmp_path):
    """A work tree whose `loadout/` folder is the configured loadout folder, with one
    commit outside it."""
    root = tmp_path / "dotfiles"
    root.mkdir()
    git(root, "init", "-q")
    commit(root, "README", "readme\n", "start")
    kit.configure(root / "loadout")
    return root


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_commit_that_changes_the_loadout_dir_runs_the_install_with_a_clean_env(
        tree, installs, monkeypatch):
    commit(tree, "loadout/loadout.toml", "[user]\n")
    for k, v in {"GIT_DIR": str(tree / ".git"), "GIT_INDEX_FILE": str(tree / ".git/index"),
                 "GIT_LITERAL_PATHSPECS": "1"}.items():
        monkeypatch.setenv(k, v)
    outcome = gitpiece.run(Ctx("post-commit", tree))
    assert outcome.kind == "ok"
    [call] = installs.calls
    from moxi import paths

    assert call["argv"] == [os.fspath(paths.python()), "-P", "-m", "moxi_loadout", "install"]
    assert call["timeout_s"] == gitpiece.INSTALL_SECONDS == 180
    assert not {"GIT_DIR", "GIT_INDEX_FILE", "GIT_LITERAL_PATHSPECS"} & set(call["env"])
    assert records() == {}


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_commit_elsewhere_in_the_work_tree_is_skipped(tree, installs, repo):
    commit(tree, "loadout/loadout.toml", "[user]\n")
    commit(tree, "notes.txt", "elsewhere\n")
    assert gitpiece.run(Ctx("post-commit", tree)).kind == "ok"
    assert installs.calls == []
    parent = git(tree, "rev-parse", "HEAD^")
    assert f"changes {tree} {parent} HEAD loadout" in repo.calls()


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_capitalised_loadout_dir_keeps_its_case_where_the_os_folds_case(
        repo, loadout_dir, tmp_path, installs, monkeypatch):
    """Windows' normcase lowercases; git's pathspec still matches case exactly, so the
    path the piece gives git is the folder's own spelling."""
    root = tmp_path / "Dots"
    root.mkdir()
    git(root, "init", "-q")
    commit(root, "README", "readme\n", "start")
    kit.configure(root / "Loadout")
    commit(root, "Loadout/loadout.toml", "[user]\n")
    monkeypatch.setattr(os.path, "normcase", str.lower)
    assert gitpiece.run(Ctx("post-commit", root)).kind == "ok"
    assert len(installs.calls) == 1
    assert [c for c in repo.calls() if c.startswith("changes ")][0].endswith(" Loadout")


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_the_root_commit_is_read_against_the_empty_tree(repo, loadout_dir, tmp_path, installs):
    root = tmp_path / "fresh"
    root.mkdir()
    git(root, "init", "-q")
    kit.configure(root)
    commit(root, "loadout.toml", "[user]\n", "first")
    assert gitpiece.run(Ctx("post-commit", root)).kind == "ok"
    assert len(installs.calls) == 1
    empty = subprocess.run(["git", "-C", str(root), "hash-object", "-t", "tree", "--stdin"],
                           input=b"", capture_output=True, check=True).stdout.decode().strip()
    assert any(c.startswith("changes ") and f" {empty} HEAD" in c for c in repo.calls())


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_merge_that_changes_the_loadout_dir_runs_the_install(tree, installs):
    git(tree, "checkout", "-q", "-b", "side")
    commit(tree, "loadout/skills/review/SKILL.md", "---\nname: review\n---\n")
    git(tree, "checkout", "-q", "main")
    git(tree, "merge", "-q", "--ff-only", "side")
    assert gitpiece.run(Ctx("post-merge", tree)).kind == "ok"
    assert len(installs.calls) == 1


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_commit_on_another_branch_prints_the_line_and_installs_nothing(tree, installs):
    main = gitpiece.main_branch(repo_link.api()[0], str(tree))
    git(tree, "checkout", "-q", "-b", "side")
    commit(tree, "loadout/loadout.toml", "[user]\n")
    outcome = gitpiece.run(Ctx("post-commit", tree))
    assert outcome.kind == "notice"
    assert outcome.lines == (f"loadout: not reinstalled: side is not {main}; "
                             f"it reinstalls when the change reaches {main}",)
    assert installs.calls == [] and records() == {}


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_detached_head_is_skipped_with_the_line(tree, installs):
    commit(tree, "loadout/loadout.toml", "[user]\n")
    git(tree, "checkout", "-q", "--detach")
    commit(tree, "loadout/loadout.toml", "[user]\n# more\n")
    outcome = gitpiece.run(Ctx("post-commit", tree))
    assert outcome.kind == "notice"
    assert outcome.lines[0].startswith("loadout: not reinstalled: a detached HEAD is not ")
    assert installs.calls == []


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_origin_head_names_the_main_branch(tree, installs):
    """A repo whose `origin/HEAD` names `trunk` reinstalls on `trunk`, and not on the
    branch git's default would name."""
    first = git(tree, "branch", "--show-current")
    git(tree, "checkout", "-q", "-b", "trunk")
    git(tree, "update-ref", "refs/remotes/origin/trunk", "HEAD")
    git(tree, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    commit(tree, "loadout/loadout.toml", "[user]\n")
    assert gitpiece.run(Ctx("post-commit", tree)).kind == "ok"
    assert len(installs.calls) == 1
    git(tree, "checkout", "-q", first)
    commit(tree, "loadout/loadout.toml", "[user]\n# on the old one\n")
    outcome = gitpiece.run(Ctx("post-commit", tree))
    assert outcome.kind == "notice" and f"{first} is not trunk" in outcome.lines[0]
    assert len(installs.calls) == 1


def test_the_main_branch_falls_back_to_init_default_branch_then_main_or_master():
    class Link:
        def __init__(self, answers, branches=()):
            self.answers = answers
            self.branches = {f"refs/heads/{name}" for name in branches}

        def git(self, root, *args, timeout_s=30.0):
            if args[:3] == ("rev-parse", "-q", "--verify"):
                there = args[-1] in self.branches
                return subprocess.CompletedProcess(args, 0 if there else 1,
                                                   "abc\n" if there else "", "")
            code, out = self.answers.get(args[-1], (1, ""))
            return subprocess.CompletedProcess(args, code, out, "")

    trunk = {"init.defaultBranch": (0, "trunk\n")}
    assert gitpiece.main_branch(Link({"refs/remotes/origin/HEAD": (0, "origin/dev\n"),
                                      **trunk}), "r") == "dev"
    assert gitpiece.main_branch(Link(trunk, ["trunk", "main"]), "r") == "trunk"
    # A default branch the repo doesn't have names nothing.
    assert gitpiece.main_branch(Link(trunk, ["master"]), "r") == "master"
    assert gitpiece.main_branch(Link({}, ["master", "main"]), "r") == "main"
    assert gitpiece.main_branch(Link({}, ["master"]), "r") == "master"
    assert gitpiece.main_branch(Link({}), "r") == "main"


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_repo_on_master_with_no_default_branch_set_reinstalls(repo, loadout_dir,
                                                                 tmp_path, installs,
                                                                 monkeypatch):
    """`git init` with no `init.defaultBranch` makes `master`; a commit there reinstalls.
    The fence's git config names `main`, so this test's own names none."""
    bare = tmp_path / "bare-gitconfig"
    bare.write_text("[user]\n\tname = sample-user\n\temail = user@example.invalid\n",
                    encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(bare))
    root = tmp_path / "dotfiles"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "symbolic-ref", "HEAD", "refs/heads/master")
    commit(root, "README", "readme\n", "start")
    kit.configure(root / "loadout")
    assert git(root, "config", "--get-all", "init.defaultBranch", check=False) == ""
    assert git(root, "branch", "--show-current") == "master"
    commit(root, "loadout/loadout.toml", "[user]\n")
    assert gitpiece.run(Ctx("post-commit", root)).kind == "ok"
    assert len(installs.calls) == 1


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_merge_with_no_orig_head_is_skipped(tree, installs):
    commit(tree, "loadout/loadout.toml", "[user]\n")
    orig = tree / ".git" / "ORIG_HEAD"
    if orig.exists():
        orig.unlink()
    assert gitpiece.run(Ctx("post-merge", tree)).kind == "ok"
    assert installs.calls == []


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_linked_worktree_has_its_own_root_and_is_skipped(tree, tmp_path, installs):
    linked = tmp_path / "linked"
    git(tree, "worktree", "add", "-q", "-b", "elsewhere", str(linked))
    commit(linked, "loadout/loadout.toml", "[user]\n")
    assert gitpiece.run(Ctx("post-commit", linked)).kind == "ok"
    assert installs.calls == []


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_nested_repository_inside_the_root_is_not_the_loadout_dirs_work_tree(
        repo, loadout_dir, tmp_path, installs):
    outer = tmp_path / "outer"
    outer.mkdir()
    git(outer, "init", "-q")
    commit(outer, "README", "outer\n", "start")
    inner = outer / "inner"
    inner.mkdir()
    git(inner, "init", "-q")
    kit.configure(inner / "loadout")
    commit(inner, "loadout/loadout.toml", "[user]\n")
    assert gitpiece.run(Ctx("post-commit", outer)).kind == "ok"
    assert installs.calls == []


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_failed_install_prints_the_command_and_leaves_a_record_a_clean_install_clears(
        tree, installs):
    commit(tree, "loadout/loadout.toml", "[user]\n")
    installs.answer = subprocess.CompletedProcess([], 3, b"loadout: 1 blocked\n", b"")
    outcome = gitpiece.run(Ctx("post-commit", tree))
    assert outcome.kind == "notice"
    [line] = outcome.lines
    assert "git hook" in line and "exited 3 (loadout: 1 blocked)" in line
    assert line.endswith("run: moxi loadout install")
    record = records()["reinstall"]
    assert record["problem"] == ("The install that follows a change to the loadout folder "
                                 "did not succeed")
    assert record["fix_words"] == "Run the install by hand"
    assert record["fix_command"] == ["moxi", "loadout", "install"]
    assert record["fix"] == "Run the install by hand. Run: moxi loadout install"
    assert record["text"].startswith("post-commit git hook: moxi loadout install after a "
                                     "commit (")
    assert "exited 3" in record["text"]
    assert install.install().code == 0
    assert "reinstall" not in records()


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_status_says_first_when_the_last_reinstall_failed_until_a_clean_install(
        tree, installs):
    commit(tree, "loadout/loadout.toml", "[user]\n")
    assert install.status().reinstall_failed is None
    installs.answer = subprocess.CompletedProcess([], 3, b"", b"")
    gitpiece.run(Ctx("post-commit", tree))
    at = records()["reinstall"]["at"]
    shown = install.status()
    assert shown.text()[0] == (f"The last automatic reinstall failed ({times.moment(at)}): "
                               "run moxi doctor loadout")
    failed = shown.as_json()["reinstall_failed"]
    assert failed["at"] == at and "exited 3" in failed["text"]
    assert install.install().code == 0
    shown = install.status()
    assert shown.as_json()["reinstall_failed"] is None
    assert not any(line.startswith("The last automatic reinstall") for line in shown.text())


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_an_install_that_runs_out_of_time_is_a_failure(tree, installs):
    commit(tree, "loadout/loadout.toml", "[user]\n")
    installs.answer = subprocess.TimeoutExpired(["python"], 180)
    outcome = gitpiece.run(Ctx("post-commit", tree))
    assert outcome.kind == "notice" and "took longer than 180 s" in outcome.lines[0]
    assert "took longer than 180 s" in records()["reinstall"]["text"]


@pytest.mark.slow
@pytest.mark.touches(*GLOBS)
def test_a_scoped_install_leaves_the_record(tree, installs):
    from moxi_loadout.planner import Scope

    commit(tree, "loadout/loadout.toml", "[user]\n")
    installs.answer = subprocess.CompletedProcess([], 1, b"", b"boom\n")
    gitpiece.run(Ctx("post-commit", tree))
    assert install.install(Scope(user=True)).code == 0
    assert "reinstall" in records()


# -- registration --------------------------------------------------------------------------

def in_git(loadout_dir):
    loadout_dir.mkdir(parents=True, exist_ok=True)
    (loadout_dir / ".git").mkdir()
    return loadout_dir


def test_install_registers_both_pieces_one_per_call(repo, loadout_dir):
    kit.configure(in_git(loadout_dir))
    out = install.install()
    assert out.code == 0
    assert repo.verbs() == [f"add {loadout_dir} loadout/reinstall-commit",
                            f"add {loadout_dir} loadout/reinstall-merge"]
    assert set(repo.pieces(loadout_dir)) == set(repo_link.PIECES)
    assert f"added loadout/reinstall-commit in {loadout_dir}" in out.lines
    # A second install finds them there and writes nothing.
    install.install()
    assert len(repo.verbs()) == 2


def test_setup_registers_them_too(repo, loadout_dir, capsys):
    kit.configure(in_git(loadout_dir))
    assert setup.setup() == 0
    assert set(repo.pieces(loadout_dir)) == set(repo_link.PIECES)
    assert f"loadout: added loadout/reinstall-merge in {loadout_dir}" in capsys.readouterr().out


def test_the_setting_off_removes_each_registered_piece(repo, loadout_dir):
    from moxi import config

    kit.configure(in_git(loadout_dir))
    install.install()
    config.set_value("loadout", "reinstall_on_commit", "false", by="test")
    install.install()
    assert repo.pieces(loadout_dir) == {}
    assert repo.verbs()[2:] == [f"remove {loadout_dir} loadout/reinstall-commit",
                                f"remove {loadout_dir} loadout/reinstall-merge"]


def test_a_loadout_dir_in_no_work_tree_asks_nothing_of_repo(repo, loadout_dir):
    kit.configure(loadout_dir)
    assert install.install().code == 0
    assert repo.calls() == []


def test_without_repo_nothing_is_registered_and_install_goes_on(no_repo, loadout_dir):
    kit.configure(in_git(loadout_dir))
    out = install.install()
    assert out.code == 0
    assert not [line for line in out.lines if "git hook" in line]


def test_a_repo_failure_is_a_line_not_an_exit_code(repo, loadout_dir, monkeypatch):
    kit.configure(in_git(loadout_dir))
    monkeypatch.setenv("FAKE_REPO_FAIL", "git is too old")
    out = install.install()
    assert out.code == 0
    assert "the git hook pieces weren't registered: git is too old" in out.lines
    assert "  git said no" in out.lines
    assert setup.setup() == 0


def test_a_git_call_of_repos_that_runs_out_of_time_is_a_line_too(repo, loadout_dir, monkeypatch,
                                                                  capsys):
    kit.configure(in_git(loadout_dir))
    monkeypatch.setenv("FAKE_REPO_STATUS", "timeout")
    out = install.install()
    assert out.code == 0
    assert "the git hook pieces weren't registered: git did not answer in 30 s" in out.lines
    assert setup.setup() == 0
    assert ("loadout: the git hook pieces weren't registered: git did not answer in 30 s"
            in capsys.readouterr().out)


# -- the doctor's row ----------------------------------------------------------------------

def row(rows):
    [found] = [r for r in rows if r.name == "git hook"]
    return found


def test_the_row_is_off_for_a_loadout_dir_in_no_work_tree(repo, loadout_dir):
    kit.configure(loadout_dir)
    found = row(doctor.rows())
    assert found.state == "off" and found.needs is None


def test_the_row_is_off_with_repo_absent_saying_what_repo_would_do(no_repo, loadout_dir):
    kit.configure(in_git(loadout_dir))
    found = row(doctor.rows())
    assert found.state == "off" and "with repo, a commit reinstalls" in found.detail
    assert found.fix == "moxi install loadout --with repo"
    assert found.needs == "repo"


def test_the_row_warns_while_the_setting_is_on_and_a_piece_is_unregistered(repo, loadout_dir):
    kit.configure(in_git(loadout_dir))
    found = row(doctor.rows())
    assert found.state == "warn" and "loadout/reinstall-commit" in found.detail
    assert found.problem == ("A commit or a merge that changes the loadout folder does "
                             "not reinstall it")
    assert found.fix_words == "Register the git hook pieces"
    assert found.fix_command == "moxi loadout install"
    install.install()
    assert row(doctor.rows()).state == "ok"


def test_the_row_is_off_while_the_setting_is_off(repo, loadout_dir):
    from moxi import config

    kit.configure(in_git(loadout_dir))
    config.set_value("loadout", "reinstall_on_commit", "false", by="test")
    found = row(doctor.rows())
    assert found.state == "off" and "reinstall_on_commit" in found.detail
    assert found.needs is None


def test_the_row_warns_on_a_piece_disabled_in_repo(repo, loadout_dir):
    kit.configure(in_git(loadout_dir))
    install.install()
    state = json.loads(repo.state_file.read_text())
    state[os.path.realpath(loadout_dir)]["loadout/reinstall-merge"]["enabled"] = False
    repo.state_file.write_text(json.dumps(state))
    found = row(doctor.rows())
    assert found.state == "warn" and "disabled" in found.detail
    assert found.problem == ("A git hook piece that reinstalls the loadout folder is "
                             "switched off")
    assert found.fix_words.startswith("Turn that piece back on")
    assert "moxi repo git-hooks enable" in found.fix
    assert os.fspath(loadout_dir) in found.fix_command
    assert found.fix_command.endswith("loadout/reinstall-merge")


def test_the_row_warns_when_repos_git_does_not_answer_in_its_time(repo, loadout_dir,
                                                                  monkeypatch):
    kit.configure(in_git(loadout_dir))
    monkeypatch.setattr(doctor, "STATUS_SECONDS", 0.1, raising=False)
    monkeypatch.setenv("FAKE_REPO_STATUS", "slow")
    found = row(doctor.rows())
    assert found.state == "warn"
    assert "git did not answer in 0.1 s" in found.detail
    assert found.problem == ("Loadout cannot read the git work tree, so it cannot tell "
                             "whether a change reinstalls")
    assert found.fix_words == "List the git hook pieces to see why"
    assert found.fix_command == "moxi repo git-hooks list"


def test_the_doctors_git_budgets_leave_room_inside_its_ten_seconds():
    assert doctor.STATUS_SECONDS + doctor.GIT_BUDGET + doctor.PLACE_GIT_SECONDS < 10


def test_the_row_warns_when_repo_is_installed_but_will_not_load(loadout_dir, monkeypatch):
    kit.configure(in_git(loadout_dir))
    monkeypatch.setattr(repo_link, "api", lambda: (None, "repo can't be loaded (boom)"))
    found = repo_link.state(loadout_dir, enabled=True)
    assert found.state == "warn"
    assert found.problem == ("The repo module is installed but loadout cannot use it, "
                             "so a change to the folder will not reinstall")
    assert found.fix_words == "See why repo will not load"
    assert found.fix_command == "moxi doctor"
    assert "boom" in found.detail


def test_the_row_warns_when_repo_cannot_read_the_work_tree(loadout_dir, monkeypatch):
    class Link:
        class Failure(Exception):
            def __init__(self, text):
                super().__init__(text)
                self.text = text

        def status(self, loadout_dir):
            raise self.Failure("cannot read")

    kit.configure(in_git(loadout_dir))
    monkeypatch.setattr(repo_link, "api", lambda: (Link(), None))
    found = repo_link.state(loadout_dir, enabled=True)
    assert found.state == "warn"
    assert found.problem == ("Loadout cannot read the git work tree, so it cannot tell "
                             "whether a change reinstalls")
    assert found.fix_command == "moxi repo git-hooks list"
    assert "cannot read" in found.detail


def test_an_enable_command_keeps_a_path_with_a_space_and_one_with_backslashes(monkeypatch):
    from moxi.terminal import pasted_line

    class Link:
        def status(self, loadout_dir):
            return [{"pieces": [
                {"id": "loadout/reinstall-commit", "enabled": False},
                {"id": "loadout/reinstall-merge", "enabled": True},
            ]}]

    monkeypatch.setattr(repo_link, "in_work_tree", lambda loadout_dir: True)
    monkeypatch.setattr(repo_link, "api", lambda: (Link(), None))
    for path in (r"C:\Users\Ann Smith\loadout", "/home/ann smith/loadout"):
        found = repo_link.state(path, enabled=True)
        words = ["moxi", "repo", "git-hooks", "enable", path,
                 "loadout/reinstall-commit"]
        assert found.fix_command == pasted_line(words)
        assert found.problem == ("A git hook piece that reinstalls the loadout folder "
                                 "is switched off")
        for windows in (False, True):
            line = pasted_line(words, windows=windows)
            assert path in line
            assert "usersann" not in line.casefold()
