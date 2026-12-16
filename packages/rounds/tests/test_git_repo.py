"""The git repo of this folder's conftest.py: where git's trace is on, as on Windows, a git
command that fails fails the test with the end of git's trace, the repo's objects folder
entry by entry, and the processes with a file open there, and leaves no trace file."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile

import psutil
import pytest


def test_a_failed_git_command_says_what_git_traced_and_what_its_objects_hold(
        git_repo, monkeypatch):
    monkeypatch.setattr(sys.modules[type(git_repo).__module__], "TRACE_GIT", True)
    made = []
    plain_mkstemp = tempfile.mkstemp

    def mkstemp(*args, **kwargs):
        made.append(plain_mkstemp(*args, **kwargs))
        return made[-1]

    monkeypatch.setattr(tempfile, "mkstemp", mkstemp)

    with pytest.raises(pytest.fail.Exception) as failed:
        git_repo.git("cat-file", "-p", "no-such-object")

    said = str(failed.value)
    assert said.startswith("git cat-file -p no-such-object: fatal")
    assert re.search(r"^-- GIT_TRACE \(\d+ lines, the last 400 shown\):$", said, re.M)
    assert "git cat-file -p no-such-object" in said.split("-- GIT_TRACE", 1)[1]
    objects_dir = (git_repo.root / ".git" / "objects").resolve()
    assert f"-- {objects_dir}: mode, read-only, attributes, entry" in said
    assert re.search(r"^  \S+ read-only=(True|False) attributes=\S+ info$", said, re.M)
    assert f"-- processes with a file open under {objects_dir}, and git processes:" in said
    assert "open files not read" not in said
    [(_handle, trace)] = made
    assert not os.path.exists(trace)


@pytest.mark.parametrize("read_name", ["cmdline", "name"])
def test_a_process_gone_during_the_git_process_read_does_not_end_the_walk(
        git_repo, monkeypatch, read_name):
    conftest = sys.modules[type(git_repo).__module__]
    argv = ["git", "-C", str(git_repo.root), "cat-file", "--batch"]

    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as first, \
            subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True) as second:
        dying, live = sorted((first, second), key=lambda process: process.pid)
        plain_read = getattr(psutil.Process, read_name)

        def read(self):
            if self.pid == dying.pid:
                raise SystemError("the process ended during the read")
            return plain_read(self)

        monkeypatch.setattr(psutil.Process, read_name, read)

        said = conftest._holders(git_repo.root / ".git" / "objects")

    assert any(f"git still running: {live.pid} " in line for line in said)
    assert not any(f"git still running: {dying.pid} " in line for line in said)
