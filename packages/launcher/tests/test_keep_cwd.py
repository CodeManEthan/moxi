"""A stand-in launch leaves the test worker's cwd where it was.

A terminal start chdirs into the launch's folder before it execs, and a
stand-in for the exec returns without changing back. The first two cases
observe the undo inside the test, through a narrower monkeypatch scope; the
third uses the test's own `monkeypatch`, so only the conftest's autouse
fixture can have saved the cwd. On Windows the start is a waited-for child
instead of an exec, so the bare-exec cases also stand in for that child.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

import launcher_starts as starts
from moxi_launcher import targets


def _launch(cwd: str) -> targets.Launch:
    composition = SimpleNamespace(first=None, argv=("claude",), values={})
    return targets.Launch(conn=None, request_id="r1", composition=composition,
                          argv=("claude",), command="claude", env={}, cwd=cwd)


def _start(patcher, launch_dir) -> None:
    patcher.setattr(targets, "_session_cap", lambda launch: (None, None))
    patcher.setattr(targets, "_on_started", lambda conn, rid, pid: None)
    targets.Terminal().start(_launch(str(launch_dir)))


def _stand_in_child(patcher) -> list:
    """Stand in for the Windows child start; on other systems, stand in for nothing.

    The child records its argv and cwd, is this process, and ends with 0 at
    once, as the child in `launcher_starts.stand_in` does. The bare-exec
    cases call this as well as replacing `_execve`, so whichever start this
    system runs is stood in for and the real harness is never started.
    """
    seen: list = []
    if not targets.WINDOWS:
        return seen

    class Child:
        def __init__(self, argv, *, env, cwd):
            seen.append((list(argv), str(cwd)))
            self.pid = os.getpid()

        def wait(self):
            return 0

    patcher.setattr(targets, "_popen", Child)
    return seen


def test_stand_in_restores_the_cwd_at_undo(tmp_path):
    recorded = os.getcwd()
    launch_dir = tmp_path / "launch"
    launch_dir.mkdir()
    seen = []
    with pytest.MonkeyPatch.context() as mp:
        starts.keep_cwd(mp)
        starts.stand_in(mp, lambda command, argv, env, cwd: seen.append(cwd))
        _start(mp, launch_dir)
    assert seen == [str(launch_dir)]
    assert os.getcwd() == recorded


def test_a_bare_execve_stand_in_restores_the_cwd_at_undo(tmp_path):
    recorded = os.getcwd()
    launch_dir = tmp_path / "launch"
    launch_dir.mkdir()
    with pytest.MonkeyPatch.context() as mp:
        starts.keep_cwd(mp)
        mp.setattr(targets, "_execve", lambda *a: None)
        seen = _stand_in_child(mp)
        _start(mp, launch_dir)
    assert os.getcwd() == recorded
    if targets.WINDOWS:
        assert seen == [(["claude"], str(launch_dir))]


def test_the_autouse_fixture_restores_the_cwd_at_undo(tmp_path, monkeypatch):
    recorded = os.getcwd()
    launch_dir = tmp_path / "launch"
    launch_dir.mkdir()
    monkeypatch.setattr(targets, "_execve", lambda *a: None)
    # On Windows the start is a child and changes no cwd, so this case passes
    # there trivially; the child is still stood in for, so no real harness
    # starts. On POSIX the exec stand-in leaves the worker in the launch
    # folder, and only the autouse fixture's save can put it back.
    seen = _stand_in_child(monkeypatch)
    _start(monkeypatch, launch_dir)
    monkeypatch.undo()
    assert os.getcwd() == recorded
    if targets.WINDOWS:
        assert seen == [(["claude"], str(launch_dir))]
