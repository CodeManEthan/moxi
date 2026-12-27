"""The source record (`moxi.source`): reading it, writing it from a tree, `carries`,
`behind`, the doctor's install source row and `moxi version`'s source line, against
throwaway git repos under the test's own folder."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

import moxi.cli as cli
from moxi import proc, source, times
from moxi._settle import setup_path
from moxi.doctor import _run

#: A commit time the tests set, so the oldest commit's age is known.
COMMITTED_AT = 1_765_000_000


@pytest.fixture
def git(tmp_path, monkeypatch):
    """A function that runs git in a directory with no global or system config of the
    account's, and returns its output; skips without git."""
    if shutil.which("git") is None:
        pytest.skip("no git")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.com")

    def run(cwd, *args, at=None):
        env = dict(os.environ)
        if at is not None:
            env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = f"@{at} +0000"
        done = subprocess.run(["git", "-C", str(cwd), *map(str, args)], check=True,
                              capture_output=True, text=True, env=env)
        return done.stdout.strip()
    return run


WORKSPACE = """\
[tool.uv.workspace]
members = ["packages/*"]
exclude = ["packages/skip"]
"""


def write_tree(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")


@pytest.fixture
def repos(tmp_path, git):
    """An upstream repo holding a uv workspace (members `packages/a` and `packages/b`,
    `packages/skip` excluded) and a clone of it that follows its main."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    git(upstream, "init", "-q", "-b", "main")
    write_tree(upstream, {"pyproject.toml": WORKSPACE, "uv.lock": "version = 1\n",
                          "README.md": "a project\n",
                          "packages/a/pyproject.toml": "[project]\nname = 'a'\n",
                          "packages/b/pyproject.toml": "[project]\nname = 'b'\n",
                          "packages/skip/pyproject.toml": "[project]\nname = 's'\n",
                          "packages/notes/readme.txt": "no project here\n"})
    git(upstream, "add", ".")
    git(upstream, "commit", "-q", "-m", "start")
    tree = tmp_path / "tree"
    git(tmp_path, "clone", "-q", upstream, tree)
    return upstream, tree


@pytest.fixture
def env_dir(tmp_path, monkeypatch):
    """The environment root the record is read from and written to."""
    root = tmp_path / "env"
    root.mkdir()
    monkeypatch.setattr(source.sys, "prefix", str(root))
    return root


def commit(git, repo, name, text, *, at=COMMITTED_AT):
    write_tree(repo, {name: text})
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", f"change {name}", at=at)
    return git(repo, "rev-parse", "HEAD")


def put(env_dir, record):
    (env_dir / source.FILE_NAME).write_text(json.dumps(record), encoding="utf-8")


# -- read --------------------------------------------------------------------------------

def test_no_file_reads_none(env_dir):
    assert source.read() is None
    assert source.behind() == []


@pytest.mark.parametrize(("text", "fault"), [
    ("{not json", "is not JSON"),
    ("[]", "not a JSON object"),
    ('{"format": 2}', "unknown format 2"),
    ('{"format": 1, "state": "half"}', "unknown state 'half'"),
    ('{"format": 1, "state": "updating", "at": "x", "update": "u", "sources": []}',
     "no 'since'"),
    ('{"format": 1, "state": "done", "at": "x", "update": "u", "sources": [{}]}',
     "source 1 has no 'root'"),
])
def test_a_bad_record_raises_naming_the_file_and_the_fault(env_dir, text, fault):
    (env_dir / source.FILE_NAME).write_text(text, encoding="utf-8")
    with pytest.raises(source.SourceError) as caught:
        source.read()
    assert str(env_dir / source.FILE_NAME) in str(caught.value)
    assert fault in str(caught.value)


# -- write -------------------------------------------------------------------------------

def test_write_records_the_tree_its_origin_branch_commit_and_workspace(env_dir, repos, git):
    upstream, tree = repos
    assert source.main(["write", "--root", str(tree)]) == 0
    record = source.read()
    assert record["format"] == 1 and record["state"] == "done"
    assert record["update"] == f"update this environment from {tree.resolve()}"
    assert record["host"]
    assert times._epoch(record["at"]) == pytest.approx(time.time(), abs=60)
    assert record["sources"] == [{
        "root": str(tree.resolve()), "repo": str(upstream.resolve()), "branch": "main",
        "commit": git(tree, "rev-parse", "HEAD"), "dirty": False,
        "paths": ["packages/a", "packages/b", "pyproject.toml", "uv.lock"]}]
    assert [p.name for p in env_dir.iterdir()] == [source.FILE_NAME]


def test_dirty_counts_only_changes_under_the_paths(env_dir, repos):
    _, tree = repos
    (tree / "README.md").write_text("edited\n", encoding="utf-8")
    assert source.build([tree])["sources"][0]["dirty"] is False
    (tree / "packages" / "a" / "new.py").write_text("x = 1\n", encoding="utf-8")
    assert source.build([tree])["sources"][0]["dirty"] is True


def test_a_tree_whose_origin_is_a_url_follows_itself_at_the_remote_branch(repos, git):
    _, tree = repos
    git(tree, "remote", "set-url", "origin", "https://example.invalid/project.git")
    held = source.source_of(tree)
    assert held["repo"] == str(tree.resolve())
    assert held["branch"] == "origin/main"


def test_given_repo_branch_and_paths_are_kept(repos, tmp_path):
    upstream, tree = repos
    held = source.source_of(tree, repo=upstream, branch="side", paths=["packages/a"])
    assert (held["repo"], held["branch"], held["paths"]) == (
        str(upstream.resolve()), "side", ["packages/a"])


def test_a_tree_with_no_workspace_installs_itself(tmp_path, git):
    tree = tmp_path / "single"
    tree.mkdir()
    git(tree, "init", "-q", "-b", "main")
    write_tree(tree, {"pyproject.toml": "[project]\nname = 'single'\n"})
    git(tree, "add", ".")
    git(tree, "commit", "-q", "-m", "start")
    held = source.source_of(tree)
    assert held["paths"] == ["."]
    assert (held["repo"], held["branch"]) == (str(tree.resolve()), "main")


def test_a_root_below_the_top_of_its_checkout_is_refused(repos):
    _, tree = repos
    with pytest.raises(source.SourceError, match="not the top of its checkout"):
        source.source_of(tree / "packages")


def test_write_of_a_plain_tree_fails_and_writes_nothing(env_dir, tmp_path, git, capsys):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert source.main(["write", "--root", str(plain)]) == 1
    assert "can't read" in capsys.readouterr().err
    assert list(env_dir.iterdir()) == []


@pytest.fixture
def second(tmp_path, git):
    """A second upstream repo on branch `release` whose installed part is its `addon`
    folder, and a clone of it."""
    upstream = tmp_path / "second-upstream"
    upstream.mkdir()
    git(upstream, "init", "-q", "-b", "release")
    write_tree(upstream, {"addon/pyproject.toml": "[project]\nname = 'addon'\n",
                          "other/notes.txt": "not installed\n"})
    git(upstream, "add", ".")
    git(upstream, "commit", "-q", "-m", "start")
    tree = tmp_path / "second"
    git(tmp_path, "clone", "-q", upstream, tree)
    return upstream, tree


def test_each_root_takes_its_own_repo_branch_and_paths(env_dir, repos, second, git):
    upstream, tree = repos
    second_upstream, second_tree = second
    git(upstream, "branch", "side")
    assert source.main(["write",
                        "--root", str(tree), "--repo", str(upstream), "--branch", "side",
                        "--paths", "packages/a", "uv.lock",
                        "--root", str(second_tree), "--paths", "addon",
                        "--branch", "release", "--repo", str(second_upstream)]) == 0
    first, other = source.read()["sources"]
    assert first == {"root": str(tree.resolve()), "repo": str(upstream.resolve()),
                     "branch": "side", "commit": git(tree, "rev-parse", "HEAD"),
                     "dirty": False, "paths": ["packages/a", "uv.lock"]}
    assert other == {"root": str(second_tree.resolve()),
                     "repo": str(second_upstream.resolve()), "branch": "release",
                     "commit": git(second_tree, "rev-parse", "HEAD"), "dirty": False,
                     "paths": ["addon"]}


def test_a_root_given_no_options_takes_its_own_defaults(env_dir, repos, second):
    upstream, tree = repos
    second_upstream, second_tree = second
    assert source.main(["write", "--root", str(tree), "--paths", "packages/b",
                        "--root", str(second_tree)]) == 0
    first, other = source.read()["sources"]
    assert first["paths"] == ["packages/b"]
    assert (other["repo"], other["branch"], other["paths"]) == (
        str(second_upstream.resolve()), "release", ["."])


def test_one_root_takes_its_options_before_it_too(env_dir, repos):
    upstream, tree = repos
    assert source.main(["write", "--branch", "main", "--paths", "packages/a",
                        "--root", str(tree)]) == 0
    held, = source.read()["sources"]
    assert (held["branch"], held["paths"]) == ("main", ["packages/a"])


@pytest.mark.parametrize("argv", [
    ["--branch", "main", "--root", "one", "--root", "two"],
    ["--root", "one", "--branch", "main", "--branch", "side"],
    ["--paths", "a", "--root", "one", "--paths", "b"],
])
def test_an_option_with_no_root_of_its_own_or_given_twice_is_refused(env_dir, argv, capsys):
    with pytest.raises(SystemExit) as caught:
        source.main(["write", *argv])
    assert caught.value.code == 2
    assert list(env_dir.iterdir()) == []


def test_build_takes_a_mapping_per_root(repos, second):
    upstream, tree = repos
    _, second_tree = second
    record = source.build([{"root": tree, "paths": ["packages/a"]},
                           {"root": second_tree, "paths": ["addon"]}], branch="main")
    assert [(held["branch"], held["paths"]) for held in record["sources"]] == [
        ("main", ["packages/a"]), ("main", ["addon"])]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_the_record_takes_the_umask_s_mode_and_keeps_an_old_one(env_dir, repos):
    _, tree = repos
    old = os.umask(0o022)
    try:
        path = source.write(source.build([tree]))
        assert path.stat().st_mode & 0o777 == 0o644
        assert os.umask(0o022) == 0o022
        path.chmod(0o640)
        source.write(source.build([tree]))
        assert path.stat().st_mode & 0o777 == 0o640
        path.unlink()
        os.umask(0o027)
        source.write(source.build([tree]))
        assert path.stat().st_mode & 0o777 == 0o640
        assert os.umask(0o027) == 0o027
    finally:
        os.umask(old)


def test_updating_and_failed_keep_the_last_done_sources_and_the_start(env_dir, repos):
    _, tree = repos
    source.write(source.build([tree], update="run the update", now=1000.0))
    done = source.read()
    source.write(source.build([tree], state="updating", now=2000.0))
    updating = source.read()
    assert updating["sources"] == done["sources"] and updating["at"] == done["at"]
    assert updating["since"] == "1970-01-01T00:33:20Z"
    source.write(source.build([tree], state="failed", now=3000.0))
    failed = source.read()
    assert failed["sources"] == done["sources"] and failed["since"] == updating["since"]


def _updating(tree, now, run=None):
    """Write an updating record at `now`, by the run `run` when given; the record read
    back."""
    source.write(source.build([tree], state="updating", now=now, run=run))
    return source.read()


def test_the_same_run_keeps_the_start_of_its_update(env_dir, repos):
    _, tree = repos
    first = _updating(tree, 2000.0, run="run-a")
    again = _updating(tree, 3000.0, run="run-a")
    assert first["run"] == again["run"] == "run-a"
    assert again["since"] == first["since"] == "1970-01-01T00:33:20Z"


def test_another_run_starts_a_new_clock(env_dir, repos):
    _, tree = repos
    _updating(tree, 2000.0, run="run-a")
    after = _updating(tree, 3000.0, run="run-b")
    assert after["run"] == "run-b" and after["since"] == "1970-01-01T00:50:00Z"


def test_a_run_given_where_the_held_update_names_none_starts_a_new_clock(env_dir, repos):
    _, tree = repos
    held = _updating(tree, 2000.0)
    assert "run" not in held
    after = _updating(tree, 3000.0, run="run-a")
    assert after["run"] == "run-a" and after["since"] == "1970-01-01T00:50:00Z"


def test_no_run_given_keeps_the_held_start_and_names_no_run(env_dir, repos):
    _, tree = repos
    _updating(tree, 2000.0, run="run-a")
    after = _updating(tree, 3000.0)
    assert "run" not in after and after["since"] == "1970-01-01T00:33:20Z"


def test_a_failed_record_keeps_the_start_of_the_update_whatever_its_run(env_dir, repos):
    _, tree = repos
    _updating(tree, 2000.0, run="run-a")
    source.write(source.build([tree], state="failed", now=3000.0, run="run-b"))
    failed = source.read()
    assert failed["run"] == "run-b" and failed["since"] == "1970-01-01T00:33:20Z"
    source.write(source.build([tree], state="failed", now=4000.0, run="run-c"))
    assert source.read()["since"] == "1970-01-01T01:06:40Z"


def test_a_record_with_a_run_keeps_its_format_and_a_key_unknown_to_read_passes(env_dir,
                                                                              repos):
    """A record naming a run is format 1, and `read` passes a key it does not know, so a
    reader that knows no `run` reads it too."""
    _, tree = repos
    assert _updating(tree, 2000.0, run="run-a")["format"] == source.FORMAT == 1
    put(env_dir, {"format": 1, "state": "updating", "at": "x", "update": "u",
                  "since": "1970-01-01T00:33:20Z", "sources": [], "unknown": [1]})
    assert source.read()["unknown"] == [1]


def test_the_command_writes_the_run_and_a_new_one_starts_a_new_clock(env_dir, repos):
    _, tree = repos
    _updating(tree, 2000.0, run="run-a")
    assert source.main(["write", "--root", str(tree), "--state", "updating",
                        "--run", "run-a"]) == 0
    assert source.read()["since"] == "1970-01-01T00:33:20Z"
    assert source.main(["write", "--root", str(tree), "--state", "updating",
                        "--run", "run-b"]) == 0
    record = source.read()
    assert record["run"] == "run-b" and record["since"] != "1970-01-01T00:33:20Z"


def test_write_refuses_a_malformed_record_and_leaves_no_part(env_dir):
    with pytest.raises(source.SourceError, match="unknown state"):
        source.write({"format": 1, "state": "half"})
    assert list(env_dir.iterdir()) == []


def test_the_command_writes_into_the_venv_of_the_python_it_runs(tmp_path, repos):
    """`python -m moxi.source write`, run with a venv's Python, writes into that venv."""
    _, tree = repos
    venv = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True,
                   timeout=120)
    python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    env = {**os.environ, "PYTHONPATH": str(Path(source.__file__).parents[1])}
    done = subprocess.run([str(python), "-m", "moxi.source", "write", "--root", str(tree),
                           "--update", "run the update"], capture_output=True, text=True,
                          env=env, timeout=120)
    assert done.returncode == 0, done.stderr
    record = source.read(venv)
    assert record["update"] == "run the update"
    assert record["sources"][0]["root"] == str(tree.resolve())


# -- carries and behind ------------------------------------------------------------------

def test_carries_a_commit_in_the_installed_history_and_not_a_later_one(env_dir, repos, git):
    upstream, tree = repos
    first = git(tree, "rev-parse", "HEAD")
    source.write(source.build([tree]))
    later = commit(git, upstream, "packages/a/more.py", "y = 2\n")
    assert source.carries(upstream, first)
    assert not source.carries(upstream, later)
    assert not source.carries(tree, first)  # not the repo the record names
    source.write(source.build([tree], state="updating"))
    assert not source.carries(upstream, first)


def test_carries_with_no_record_is_false_and_an_unknown_commit_raises(env_dir, repos):
    upstream, tree = repos
    assert not source.carries(upstream, "HEAD")
    source.write(source.build([tree]))
    with pytest.raises(source.GitError):
        source.carries(upstream, "0" * 40)


def test_behind_counts_only_commits_that_touch_the_paths(env_dir, repos, git):
    upstream, tree = repos
    source.write(source.build([tree]))
    assert [far.count for far in source.behind()] == [0]
    commit(git, upstream, "docs/guide.md", "words\n", at=COMMITTED_AT + 50)
    commit(git, upstream, "packages/a/more.py", "y = 2\n", at=COMMITTED_AT)
    commit(git, upstream, "uv.lock", "version = 2\n", at=COMMITTED_AT + 100)
    far, = source.behind()
    assert far.count == 2 and far.oldest_at == COMMITTED_AT


def test_behind_of_a_second_source_counts_only_commits_that_touch_its_paths(
        env_dir, repos, second, git):
    upstream, tree = repos
    second_upstream, second_tree = second
    source.write(source.build([tree, {"root": second_tree, "branch": "release",
                                      "paths": ["addon"]}]))
    commit(git, second_upstream, "other/more.txt", "words\n", at=COMMITTED_AT + 50)
    commit(git, second_upstream, "addon/more.py", "z = 3\n", at=COMMITTED_AT)
    commit(git, upstream, "packages/a/more.py", "y = 2\n", at=COMMITTED_AT + 100)
    first, other = source.behind()
    assert first.count == 1
    assert other.source["root"] == str(second_tree.resolve())
    assert other.count == 1 and other.oldest_at == COMMITTED_AT


def test_behind_of_a_repo_that_is_gone_raises(env_dir, repos, tmp_path):
    _, tree = repos
    held = {**source.source_of(tree), "repo": str(tmp_path / "gone")}
    with pytest.raises(source.GitError):
        source.behind_of(held)


# -- the doctor row and moxi version ------------------------------------------------------

def test_no_record_no_row(env_dir):
    assert _run.source_row() is None
    assert cli._source_lines() == []


def test_a_level_install_is_ok_with_its_commit_and_time(env_dir, repos, git, capsys):
    _, tree = repos
    source.write(source.build([tree], now=COMMITTED_AT))
    sha = git(tree, "rev-parse", "HEAD")
    row = _run.source_row()
    assert (row.module, row.name, row.state) == ("moxi", "install source", "ok")
    assert row.detail == (f"level with main at {sha[:9]} "
                          f"(updated {times.moment(COMMITTED_AT)})")
    assert cli.main(["version"]) == 0
    assert f"source main {sha[:9]} (level)\n" in capsys.readouterr().out


def test_behind_warns_with_the_update_line_as_its_fix(env_dir, repos, git):
    upstream, tree = repos
    source.write(source.build([tree], update="run the update"))
    commit(git, upstream, "packages/b/more.py", "y = 2\n", at=COMMITTED_AT)
    commit(git, upstream, "packages/a/more.py", "y = 2\n", at=COMMITTED_AT + 7200)
    row = _run.source_row(now=COMMITTED_AT + 3 * 3600)
    assert row.state == "warn" and row.fix == "run the update"
    assert row.problem == "The source branch has updates for this Moxi installation"
    assert row.fix_command is None
    assert row.detail == ("behind main by 2 commits that change its packages, "
                          "the oldest 3h old")
    assert cli._source_lines()[0].endswith("(behind by 2)")


def test_a_dirty_build_warns(env_dir, repos):
    _, tree = repos
    (tree / "packages" / "b" / "new.py").write_text("x = 1\n", encoding="utf-8")
    source.write(source.build([tree]))
    row = _run.source_row()
    assert row.state == "warn"
    assert row.detail == f"built from uncommitted changes in {tree.resolve()}"
    assert row.problem == "This Moxi installation includes uncommitted changes"
    assert row.fix_command is None


def test_an_update_warns_while_it_runs_and_fails_once_stale_or_failed(env_dir, repos):
    _, tree = repos
    source.write(source.build([tree], update="run the update", now=1000.0))
    source.write(source.build([tree], update="run the update", state="updating",
                              now=2000.0))
    row = _run.source_row(now=2000.0 + source.UPDATE_STALE_S - 1)
    assert row.state == "warn"
    assert row.detail == f"an update has run since {times.moment(2000.0)}"
    assert row.problem == "A Moxi update is still in progress"
    assert row.fix_command is None
    stale = _run.source_row(now=2000.0 + source.UPDATE_STALE_S)
    assert stale.state == "fail" and stale.fix == "run the update"
    assert stale.problem == "The Moxi update did not finish and may have left mixed versions"
    assert stale.fix_command is None
    assert stale.detail == (f"an update started at {times.moment(2000.0)} and didn't "
                            "finish; it may hold mixed code")
    assert cli._source_lines()[0].endswith("(an update is running)")
    source.write(source.build([tree], state="failed", now=2100.0))
    failed = _run.source_row(now=2101.0)
    assert (failed.state, failed.problem, failed.fix_command) == ("fail", stale.problem, None)


def test_a_new_update_after_a_killed_one_runs_and_is_not_stalled(env_dir, repos):
    _, tree = repos
    source.write(source.build([tree], update="run the update", now=1000.0))
    source.write(source.build([tree], update="run the update", state="updating",
                              now=2000.0, run="killed"))
    started = 2000.0 + 2 * source.UPDATE_STALE_S
    source.write(source.build([tree], update="run the update", state="updating",
                              now=started, run="live"))
    row = _run.source_row(now=started + 1)
    assert row.state == "warn"
    assert row.detail == f"an update has run since {times.moment(started)}"
    assert row.problem == "A Moxi update is still in progress"
    assert row.fix_command is None


def test_an_unreadable_record_fails_with_the_fault(env_dir):
    put(env_dir, {"format": 9})
    row = _run.source_row()
    assert row.state == "fail" and "unknown format 9" in row.detail
    assert row.problem == "Moxi could not read the record of where it was installed from"
    assert row.fix_command is None
    assert "unknown format 9" in cli._source_lines()[0]


def test_a_repo_git_can_t_read_warns_and_is_worst(env_dir, repos, tmp_path):
    _, tree = repos
    good = source.source_of(tree)
    gone = {**good, "repo": str(tmp_path / "gone")}
    put(env_dir, {"format": 1, "state": "done", "at": "2026-12-09T03:09:12Z",
                  "host": "h", "update": "u", "sources": [good, gone]})
    row = _run.source_row()
    assert row.state == "warn"
    assert row.detail.startswith(f"can't read {tmp_path / 'gone'}: ")
    assert row.problem == "Moxi could not check for updates in the source repository"
    assert row.fix_command is None


def test_the_doctor_run_holds_the_row_on_module_moxi(env_dir, repos):
    _, tree = repos
    source.write(source.build([tree]))
    setup_path().parent.mkdir(parents=True, exist_ok=True)
    setup_path().write_text("[]", encoding="utf-8")  # a setup versions row to follow
    rows = list(_run.run(["moxi"]))
    found = [row for row in rows if row.name == "install source"]
    assert [(row.module, row.state) for row in found] == [("moxi", "ok")]
    before = rows[rows.index(found[0]) - 1]
    assert (before.module, before.name) == ("moxi", "setup versions")
    assert before.problem == "The setup record has the wrong format"
    assert before.fix_command is None


# -- how git is asked ----------------------------------------------------------------------

def test_the_repo_asked_is_the_one_named_whatever_the_env_says(repos, tmp_path, git,
                                                               monkeypatch):
    _, tree = repos
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")
    head = git(tree, "rev-parse", "HEAD")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    assert source.source_of(tree)["commit"] == head


def test_a_git_without_an_answer_is_a_git_error_that_says_which(repos, tmp_path,
                                                                monkeypatch):
    _, tree = repos
    held = {"repo": str(tree), "paths": [], "commit": "HEAD", "branch": "main"}
    monkeypatch.setattr(source, "GIT_TIMEOUT_S", 0.0)
    with pytest.raises(source.GitError, match=r"^git log ran past 0 s$"):
        source.behind_of(held)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    with pytest.raises(source.GitError, match=r"^git can't start: \w"):
        source.behind_of(held)


def test_a_git_ended_from_outside_is_a_git_error_with_its_code(repos, monkeypatch):
    _, tree = repos
    code = 0xC000013A if sys.platform == "win32" else -15
    monkeypatch.setattr(proc, "run", lambda argv, **options: subprocess.CompletedProcess(
        argv, code, b"", b""))
    held = {"repo": str(tree), "paths": [], "commit": "HEAD", "branch": "main"}
    with pytest.raises(source.GitError, match=rf"^git log exited {code}$"):
        source.behind_of(held)
