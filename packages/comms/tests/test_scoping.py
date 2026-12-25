"""The project key: the git root's name, read by a `git` that never shares the caller's
stdin, and not known when git gives no answer."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from moxi import git as core_git
from moxi import proc

from moxi_comms import scoping
from moxi_comms.adapters.session import Session
from moxi_comms.constants import PROJECT_ENV


def repo(path):
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True, capture_output=True)
    return path


def ends(monkeypatch, state, code=None):
    """Every git of the core's call ends this way, with nothing said."""
    monkeypatch.setattr(core_git, "run", lambda root, *args, **options: core_git.Answer(
        ("git", *args), state, code, b"", b"", options["timeout_s"]))


def test_the_project_keys_git_gets_a_closed_stdin(monkeypatch, tmp_path):
    """The page server's stdin is its lifeline pipe, read by one of its threads; a child
    that shares it never comes back on Windows, so the send box's check got no answer."""
    calls = []

    def popen(argv, **kw):
        calls.append(kw)
        raise OSError("not started")

    monkeypatch.setattr(proc.subprocess, "Popen", popen)
    assert scoping.project_key(cwd=tmp_path, env={}) is None
    assert len(calls) == 1
    assert calls[0].get("stdin") is subprocess.DEVNULL


def test_the_key_is_the_name_of_the_work_trees_top(tmp_path):
    root = repo(tmp_path / "prøve")
    (root / "src").mkdir()
    assert scoping.project_key(cwd=root / "src", env={}) == "prøve"
    assert scoping.project_key(cwd=root, env={PROJECT_ENV: "named"}) == "named"
    (tmp_path / "plain").mkdir()
    assert scoping.project_key(cwd=tmp_path / "plain", env={}) == scoping.GLOBAL


def test_the_key_comes_from_where_it_is_asked_not_from_git_dir(monkeypatch, tmp_path):
    root = repo(tmp_path / "proj")
    monkeypatch.setenv("GIT_DIR", str(repo(tmp_path / "other") / ".git"))
    assert scoping.project_key(cwd=root, env={}) == "proj"


@pytest.mark.skipif(sys.platform != "linux",
                    reason="only Linux takes any byte in a file name")
def test_a_key_can_be_stored_and_sent(tmp_path):
    root = repo(tmp_path / os.fsdecode(b"odd\xff"))
    assert scoping.project_key(cwd=root, env={}) == "odd\ufffd"


@pytest.mark.parametrize(("state", "code"), [
    (core_git.TIMED_OUT, None),
    (core_git.NOT_RUN, None),
    (core_git.FAILED, 0xC000013A if sys.platform == "win32" else -9),
])
def test_a_git_that_gives_no_answer_decides_no_project(monkeypatch, tmp_path, state, code):
    ends(monkeypatch, state, code)
    assert scoping.project_key(cwd=tmp_path, env={}) is None
    session = Session("one", name="planner")
    assert session.project is None
    assert PROJECT_ENV not in session.env(base={})


def test_git_gets_five_seconds(monkeypatch, tmp_path):
    seen = {}

    def run(argv, **options):
        seen.update(options)
        raise subprocess.TimeoutExpired(argv, options["timeout_s"])

    monkeypatch.setattr(proc, "run", run)
    assert scoping.project_key(cwd=tmp_path, env={}) is None
    assert seen["timeout_s"] == 5 and seen["grace_s"] == 0
