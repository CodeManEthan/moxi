"""The project key: the git root's name, read by a `git` that never shares the caller's
stdin."""

from __future__ import annotations

import subprocess

from moxi_comms import scoping


def test_the_project_keys_git_gets_a_closed_stdin(monkeypatch, tmp_path):
    """The page server's stdin is its lifeline pipe, read by one of its threads; a child
    that shares it never comes back on Windows, so the send box's check got no answer."""
    calls = []

    def run(argv, **kw):
        calls.append(kw)
        return subprocess.CompletedProcess(argv, 0, stdout=str(tmp_path / "proj") + "\n",
                                           stderr="")

    monkeypatch.setattr(scoping.subprocess, "run", run)
    assert scoping.project_key(cwd=tmp_path, env={}) == "proj"
    assert len(calls) == 1
    assert calls[0].get("stdin") is subprocess.DEVNULL
