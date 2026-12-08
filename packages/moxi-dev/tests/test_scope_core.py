"""The outer's own wait and ends on the core's watch backend, with real processes, and
the line the outer's core cap declares.

The plan is the core's real watch plan, made here on every system with no scope backend
(a host with no systemd), so the outer follows work that has no unit, as it does under a
Job Object on Windows or a watch on macOS. `select` is made to refuse a pipe, as
Windows' does, wherever the outer's wait must poll instead.
"""

from __future__ import annotations

import os
import select
import signal
import sys
import threading
import time
from pathlib import Path

import pytest
from moxi import proc

from moxi_dev import scope

pytestmark = pytest.mark.skipif(os.name == "nt", reason="signals itself with SIGTERM")


def no_systemd(env) -> scope.System:
    def refused(argv):
        raise AssertionError(f"no systemd call on a watch plan: {argv}")

    return scope.System(env=env, platform="linux", output=refused,
                        which=lambda name: None)


def watch_outer(command, said) -> scope.Outer:
    found = scope.figures({}, 1)
    plan = proc.cap_plan(scope.core_cap(found, name="dev"), system=no_systemd({}))
    assert plan.backend == "watch", plan.why
    return scope.Outer(kind="cap", command=command, found=found,
                       host=scope.Host(client=999, manager=999, line_figures=False),
                       system=no_systemd({}), description="test", plan=plan,
                       say=said.append)


def test_the_outers_core_cap_declares_its_line_and_a_timed_run_declares_none():
    found = scope.figures({}, 1)
    assert scope.core_cap(found, name="run").line is False
    plan, _host = scope.choose(found, no_systemd({}), proc.Policy(required=True),
                               name="check")
    assert plan.cap.line is True
    assert (plan.cap.high_mib, plan.cap.max_mib) == (found.high_mib, found.max_mib)


@pytest.fixture
def windows_wait(monkeypatch):
    """The outer's wait as on Windows: `select` refuses any pipe."""
    def refused(*args, **kwargs):
        raise OSError(10038, "An operation was attempted on something that is not a "
                             "socket")

    monkeypatch.setattr(scope, "WINDOWS", True, raising=False)
    monkeypatch.setattr(select, "select", refused)


def test_a_watched_command_runs_to_its_end_with_a_polling_wait(windows_wait, tmp_path):
    said: list[str] = []
    outer = watch_outer([sys.executable, "-c",
                         "import time; time.sleep(1.5); raise SystemExit(3)"], said)
    outcome = outer.run(dict(os.environ))
    assert outcome.code == 3 and outcome.is_gone and outcome.signum is None


def test_a_polling_waiter_sees_a_signal_at_once(windows_wait):
    waiter = scope.Waiter()
    try:
        assert waiter.polls
        threading.Timer(0.2, os.kill, (os.getpid(), signal.SIGTERM)).start()
        started = time.monotonic()
        signum, ready = waiter.wait(10.0)
        assert (signum, ready) == (signal.SIGTERM, [])
        assert time.monotonic() - started < 5
    finally:
        waiter.close()


@pytest.mark.parametrize("polls", [False, True])
def test_sigterm_to_the_outer_ends_a_watched_command_at_once(monkeypatch, tmp_path, polls):
    monkeypatch.setattr(scope, "WINDOWS", polls, raising=False)
    started_file = tmp_path / "started"
    said: list[str] = []
    command = [sys.executable, "-c",
               f"import pathlib, time; pathlib.Path({str(started_file)!r}).touch(); "
               f"time.sleep(60)"]
    outer = watch_outer(command, said)

    def signal_once_started() -> None:
        deadline = time.monotonic() + 30
        while not started_file.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        if started_file.exists():
            os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=signal_once_started, daemon=True).start()
    began = time.monotonic()
    outcome = outer.run(dict(os.environ))
    assert outcome.signum == signal.SIGTERM and outcome.code == 128 + signal.SIGTERM
    assert time.monotonic() - began < 30
    assert any("stopped by SIGTERM" in line for line in said)
