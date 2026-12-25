"""A project's GitHub repo: `origin.github_of`, `moxi projects show`'s `github` row and
the page's `/api/github`, bounded by `pagestat.github`."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time

import pytest

from moxi_projects import cli, origin, pagestat, store

TOKEN = "ghp_madeUpToken0123456789abcdefABCDEF"


def with_token(user: str, rest: str) -> str:
    """An HTTPS address that carries `user` and `TOKEN` before the host `rest` starts
    with, put together here so that no such address is written out whole."""
    return "@".join([f"https://{user}{TOKEN}", rest])

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git on PATH")


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


def repo(path, url: str | None = None):
    path.mkdir(parents=True, exist_ok=True)
    git("init", "-q", str(path))
    if url is not None:
        git("-C", str(path), "remote", "add", "origin", url)
    return path


@needs_git
@pytest.mark.parametrize(("url", "named"), [
    ("https://github.com/acme/widget.git", "acme/widget"),
    ("https://github.com/acme/widget", "acme/widget"),
    (with_token("someone:", "github.com/acme/widget.git"), "acme/widget"),
    (with_token("", "github.com/acme/widget"), "acme/widget"),
    ("ssh://git@github.com/acme/widget.git", "acme/widget"),
    ("ssh://git@ssh.github.com:443/acme/widget.git", "acme/widget"),
    ("git@github.com:acme/widget.git", "acme/widget"),
    ("git@ssh.github.com:acme/widget", "acme/widget"),
    ("http://proxy@127.0.0.1:4321/git/acme/widget", "acme/widget"),
    ("https://gitlab.com/acme/widget.git", None),
    (with_token("someone:", "gitlab.com/acme/widget.git"), None),
    ("git@gitlab.invalid:acme/widget.git", None),
    ("https://github.com/acme", None),
    ("/srv/git/widget.git", None),
])
def test_each_remote_form_names_its_repo_or_none(tmp_path, url, named):
    assert origin.github_of(str(repo(tmp_path / "r", url))) == named


@needs_git
def test_the_alias_is_resolved_where_the_core_reads_it(tmp_path, monkeypatch):
    from moxi import github

    asked: list[tuple[str, bool]] = []

    def repo_of_remote(url, *, resolve_alias=False):
        asked.append((url, resolve_alias))
        return "acme/widget"

    monkeypatch.setattr(github, "repo_of_remote", repo_of_remote)
    root = repo(tmp_path / "r", "gh-alias:acme/widget.git")
    assert origin.github_of(str(root)) == "acme/widget"
    assert asked == [("gh-alias:acme/widget.git", True)]


@needs_git
def test_insteadof_is_applied_to_the_address(tmp_path):
    root = repo(tmp_path / "r", "gh:acme/widget")
    git("-C", str(root), "config", "url.https://github.com/.insteadOf", "gh:")
    assert origin.github_of(str(root)) == "acme/widget"


@needs_git
def test_no_repo_no_origin_and_a_gone_root_name_none(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert origin.github_of(str(plain)) is None
    assert origin.github_of(str(repo(tmp_path / "bare-origin"))) is None
    assert origin.github_of(str(tmp_path / "gone")) is None
    a_file = tmp_path / "a-file"
    a_file.write_text("")
    assert origin.github_of(str(a_file)) is None


@needs_git
def test_a_root_inside_another_repo_names_none_but_a_worktree_names_its_own(tmp_path):
    outer = repo(tmp_path / "outer", "https://github.com/someone/dotfiles.git")
    (outer / "f").write_text("x")
    git("-C", str(outer), "add", "f")
    git("-C", str(outer), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
        "commit", "-q", "-m", "x")
    inner = outer / "code" / "app"
    inner.mkdir(parents=True)
    assert origin.github_of(str(inner)) is None
    assert origin.github_of(str(outer / ".git")) is None
    nested = repo(outer / "nested", "git@github.com:acme/nested.git")
    assert origin.github_of(str(nested)) == "acme/nested"
    linked = tmp_path / "linked"
    git("-C", str(outer), "worktree", "add", "-q", str(linked))
    assert origin.github_of(str(linked)) == "someone/dotfiles"


def test_no_git_on_path_names_none(tmp_path, monkeypatch):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert origin.github_of(str(tmp_path)) is None


def test_a_core_without_moxi_github_names_none(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "moxi.github", None)
    assert origin.github_of(str(tmp_path)) is None


def _hanging_git(bin_dir) -> str:
    """A `git` that never answers. Returns PATH with its directory first."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "git"
    script.write_text("#!/bin/sh\nexec sleep 60\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return os.pathsep.join([str(bin_dir), os.environ.get("PATH", "")])


@pytest.mark.skipif(os.name == "nt", reason="the hanging git is a shell script")
def test_a_git_that_hangs_names_none_within_the_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", _hanging_git(tmp_path / "bin"))
    start = time.monotonic()
    assert origin.github_of(str(tmp_path), timeout_s=0.5) is None
    assert time.monotonic() - start < 10


# -- show ------------------------------------------------------------------------------------

def run(capsys, *argv: str) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def _rows(out: str) -> dict[str, str]:
    rows = {}
    for line in out.splitlines()[1:]:
        label, _, value = line.strip().partition(" ")
        rows[label] = value.strip()
    return rows


@needs_git
def test_show_prints_the_repo_and_json_carries_it_and_never_the_token(capsys, tmp_path):
    root = repo(tmp_path / "web", with_token("someone:", "github.com/acme/widget.git"))
    assert run(capsys, "add", "web", "--root", str(root))[0] == 0
    code, out, err = run(capsys, "show", "web")
    assert code == 0
    assert out.splitlines()[1:3] == [f"  root        {root}", "  kind        project"]
    assert _rows(out)["github"] == "acme/widget"
    code, json_out, json_err = run(capsys, "show", "web", "--json")
    assert code == 0 and json.loads(json_out)["github"] == "acme/widget"
    for text in (out, err, json_out, json_err):
        assert TOKEN not in text and "someone" not in text


def test_show_says_none_without_a_repo_and_nothing_else_changes(capsys, tmp_path):
    root = tmp_path / "plain"
    root.mkdir()
    assert run(capsys, "add", "plain", "--root", str(root))[0] == 0
    code, out, _err = run(capsys, "show", "plain")
    assert code == 0 and _rows(out)["github"] == "none"
    shown = json.loads(run(capsys, "show", "plain", "--json")[1])
    listed = json.loads(run(capsys, "list", "--json")[1])
    assert shown.pop("github") is None
    assert [shown] == listed
    assert "github" not in json.loads(run(capsys, "find", str(root), "--json")[1])


def test_list_and_find_run_no_git(capsys, tmp_path, monkeypatch):
    root = tmp_path / "plain"
    root.mkdir()
    run(capsys, "add", "plain", "--root", str(root))
    asked: list[str] = []
    monkeypatch.setattr(origin, "github_of", lambda path, **_kw: asked.append(path))
    run(capsys, "list")
    run(capsys, "find", str(root))
    assert asked == []
    run(capsys, "show", "plain")
    assert asked == [str(root)]


# -- the page --------------------------------------------------------------------------------

def test_the_github_pool_answers_none_past_its_bound_and_holds_no_read(monkeypatch):
    let_go = threading.Event()

    def slow(path):
        let_go.wait(30)
        return "acme/widget"

    pool = pagestat.Pool(workers=pagestat.GITHUB_WORKERS, ask=slow, name="test-github")
    monkeypatch.setattr(pagestat, "_GITHUB_POOL", pool)
    monkeypatch.setattr(pagestat, "GITHUB_BOUND_S", 0.2)
    try:
        start = time.monotonic()
        assert pagestat.github("/r") is None
        assert pagestat.github("/r") is None
        assert time.monotonic() - start < 5
    finally:
        let_go.set()
    pool._out["/r"].ended.wait(30)
    assert pagestat.github("/r") == "acme/widget"


def test_a_raising_ask_answers_none_and_the_pool_goes_on(monkeypatch):
    calls: list[str] = []

    def ask(path):
        calls.append(path)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return "acme/widget"

    monkeypatch.setattr(pagestat, "_GITHUB_POOL", pagestat.Pool(workers=1, ask=ask))
    assert pagestat.github("/r") is None
    assert pagestat.github("/r") == "acme/widget"
