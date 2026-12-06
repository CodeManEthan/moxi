"""The pytest plugin's run cap, before configure changes the run environment."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from pathlib import Path

import pytest
from moxi import proc

from moxi_dev import scope, testing


class Child:
    def __init__(self, code=0):
        self.code = code

    def wait(self):
        return self.code


def pytest_config(workers=None, *, worker=False):
    config = SimpleNamespace(option=SimpleNamespace(numprocesses=workers))
    if worker:
        config.workerinput = {}
    return config


@pytest.fixture
def capped(monkeypatch):
    calls = []
    monkeypatch.setattr(testing.temp, "top_level", lambda env: True)
    monkeypatch.setattr(testing.proc, "cap_policy", lambda: proc.Policy(tests=True))
    monkeypatch.setattr(testing.proc, "capped_here", lambda: None)
    monkeypatch.setattr(sys, "orig_argv", [sys.executable, "-m", "pytest", "-q"])

    def spawn(argv, **kwargs):
        calls.append((list(argv), kwargs))
        return Child(7)

    monkeypatch.setattr(testing.proc, "spawn", spawn)
    return calls


@pytest.mark.parametrize("workers, expected", [(2, 2), ("auto", os.cpu_count() or 1),
                                                 (None, 1)])
def test_a_top_level_run_restarts_exactly_once_at_its_worker_figures(
        capped, monkeypatch, workers, expected):
    monkeypatch.setenv(testing.TEMP_ENV, "ram")
    assert testing.pytest_cmdline_main(pytest_config(workers)) == 7
    argv, kwargs = capped[0]
    assert argv == sys.orig_argv
    assert kwargs["cwd"] == Path.cwd()
    assert kwargs["env"][testing.TEMP_ENV] == "ram"
    cap = kwargs["cap"]
    assert (cap.high_mib, cap.max_mib, cap.group, cap.kind, cap.name) == (
        scope.default_high_mib(expected), scope.default_max_mib(expected),
        "tests", "run", "test")


def test_a_run_cap_nested_run_and_worker_never_restart(capped, monkeypatch):
    held = proc.HeldCap("scope", "run", "/run", 7232, group="tests")
    monkeypatch.setattr(testing.proc, "capped_here", lambda: held)
    assert testing.pytest_cmdline_main(pytest_config()) is None
    monkeypatch.setattr(testing.proc, "capped_here", lambda: None)
    monkeypatch.setattr(testing.temp, "top_level", lambda env: False)
    assert testing.pytest_cmdline_main(pytest_config()) is None
    monkeypatch.setattr(testing.temp, "top_level", lambda env: True)
    assert testing.pytest_cmdline_main(pytest_config(worker=True)) is None
    assert capped == []


def test_a_job_cap_gets_a_nearer_run_cap(capped, monkeypatch):
    held = proc.HeldCap("scope", "job", "/job", 4608, group="jobs")
    monkeypatch.setattr(testing.proc, "capped_here", lambda: held)
    assert testing.pytest_cmdline_main(pytest_config(2)) == 7
    assert capped[0][1]["cap"].group == "tests"


def test_a_watch_header_names_the_job_scope_around_it():
    job = proc.HeldCap("scope", "job", "/job", 4608,
                       unit="moxi-job-a.scope", group="jobs")
    watch = proc.HeldCap("watch", "run", "watch 7", 7232, above=job)
    assert testing._memory_header(watch) == (
        "moxi-dev memory: watch watch 7 (max 7232 MiB), inside "
        "moxi-job-a.scope (4608 MiB)")


def test_required_refuses_an_off_test_cap(capped, monkeypatch, capsys):
    monkeypatch.setattr(testing.proc, "cap_policy",
                        lambda: proc.Policy(required=True, tests=False))
    assert testing.pytest_cmdline_main(pytest_config()) == 2
    assert "set memory_cap.tests = true" in capsys.readouterr().err
    assert capped == []


def test_a_cap_that_cannot_start_returns_2_and_runs_no_pytest(capped, monkeypatch, capsys):
    def refused(*args, **kwargs):
        raise proc.CapError("systemd-run exited 1")

    monkeypatch.setattr(testing.proc, "spawn", refused)
    assert testing.pytest_cmdline_main(pytest_config()) == 2
    assert "systemd-run exited 1" in capsys.readouterr().err
