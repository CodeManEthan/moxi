"""The pytest plugin's run cap, before configure changes the run environment."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from pathlib import Path

import pytest
from moxi import _cap, _reap, config, proc
from test_scope import LineRig

from moxi_dev import scope, testing


real_spawn = proc.spawn


class Child:
    def __init__(self, code=0):
        self.code = code

    def wait(self, timeout=None):
        return self.code


def pytest_config(workers=None, *, worker=False):
    config = SimpleNamespace(option=SimpleNamespace(numprocesses=workers),
                             stash=pytest.Stash())
    if worker:
        config.workerinput = {}
    return config


@pytest.fixture
def capped(monkeypatch):
    calls = []
    monkeypatch.setattr(testing.temp, "top_level", lambda env: True)
    monkeypatch.setattr(testing.proc, "cap_policy", lambda env=None: proc.Policy(tests=True))
    monkeypatch.setattr(testing.proc, "capped_here", lambda: None)
    monkeypatch.setattr(sys, "orig_argv", [sys.executable, "-m", "pytest", "-q"])
    monkeypatch.setattr(testing.proc, "cap_plan",
                        lambda cap, env=None: proc.CapPlan(cap, "watch", "test"))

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
    cap = kwargs["cap"].cap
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
    assert capped[0][1]["cap"].cap.group == "tests"


def test_a_watch_header_names_the_job_scope_around_it():
    job = proc.HeldCap("scope", "job", "/job", 4608,
                       unit="moxi-job-a.scope", group="jobs")
    watch = proc.HeldCap("watch", "run", "watch 7", 7232, above=job)
    assert testing._memory_header(watch) == (
        "moxi-dev memory: watch watch 7 (max 7232 MiB), inside "
        "moxi-job-a.scope (4608 MiB); the job scope's smaller figure bounds this run, "
        "and its kernel kill may take the agent")


def test_a_job_scope_above_a_smaller_watch_does_not_bound_it():
    job = proc.HeldCap("scope", "job", "/job", 9000, unit="moxi-job-a.scope", group="jobs")
    watch = proc.HeldCap("watch", "run", "watch 7", 7232, above=job)
    assert testing._memory_header(watch) == (
        "moxi-dev memory: watch watch 7 (max 7232 MiB), inside "
        "moxi-job-a.scope (9000 MiB)")


def header_of(config) -> list[str]:
    run = SimpleNamespace(choice=SimpleNamespace(header=lambda: "on disk"), swept=None)
    return testing._TempRun.pytest_report_header(run, config)


def test_the_header_is_read_before_configure_clears_the_watch_marker(capped, monkeypatch):
    # The re-run's child: its cap is found at cmdline time, through the marker the
    # run-level clear later takes out of the environment.
    watch = proc.HeldCap("watch", "run", "watch 7", 7232)
    monkeypatch.setattr(testing.proc, "capped_here", lambda: watch)
    config = pytest_config()
    assert testing.pytest_cmdline_main(config) is None
    monkeypatch.setattr(testing.proc, "capped_here", lambda: None)
    assert header_of(config) == ["moxi-dev memory: watch watch 7 (max 7232 MiB)",
                                 "moxi-dev temp: on disk"]
    assert capped == []


def test_the_rerun_starts_this_interpreter_with_the_same_words(capped, monkeypatch):
    # A Windows venv's orig_argv[0] is the base interpreter, outside the venv.
    monkeypatch.setattr(sys, "orig_argv", ["C:/uv/python/cpython-3.12/python.exe",
                                           "-m", "pytest", "-q", "tests"])
    assert testing.pytest_cmdline_main(pytest_config()) == 7
    assert capped[0][0] == [sys.executable, "-m", "pytest", "-q", "tests"]


@pytest.mark.parametrize("orig_argv", [
    ["python", "run_tests.py"],
    ["python", "-c", "import pytest; pytest.main()"],
    ["python", "-m", "my_runner"],
])
def test_an_in_process_pytest_main_runs_in_place_and_says_so(capped, monkeypatch, orig_argv):
    monkeypatch.setattr(sys, "orig_argv", orig_argv)
    config = pytest_config()
    assert testing.pytest_cmdline_main(config) is None
    assert capped == []
    assert header_of(config)[0] == (
        "moxi-dev memory: not capped; pytest was called in-process by another program, "
        "so it was not re-run under its cap")


@pytest.mark.parametrize("orig_argv, is_pytest", [
    (["python", "-m", "pytest", "-q"], True),
    (["python", "-X", "dev", "-W", "error", "-m", "pytest"], True),
    (["python", "-Im", "pytest"], True),
    (["python", "-mpytest"], True),
    (["/v/bin/python", "/v/bin/pytest", "-n", "2"], True),
    (["/v/bin/python", "/v/bin/py.test"], True),
    (["C:\\uv\\python.exe", "C:\\v\\Scripts\\pytest.exe", "-q"], True),
    (["python", "-m", "pytest_xdist"], False),
    (["python", "-c", "import pytest; pytest.main()"], False),
    (["python", "tools/pytest_runner.py"], False),
    (["python", "-W", "pytest"], False),
    (["python"], False),
])
def test_started_as_pytest_reads_the_interpreters_command_line(orig_argv, is_pytest):
    assert testing.started_as_pytest(orig_argv) is is_pytest


def bad_core_config() -> None:
    from moxi.paths import _layout

    path = _layout("moxi").config_file(os.environ)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[memory_cap]\nstatic_max_mib = -1\n")


def test_an_unreadable_core_config_runs_pytest_in_place_with_the_caps_off(
        monkeypatch, capsys):
    monkeypatch.setattr(testing.temp, "top_level", lambda env: True)
    monkeypatch.setattr(testing.proc, "capped_here", lambda: None)
    monkeypatch.setattr(testing.proc, "spawn", no_spawn)
    bad_core_config()
    assert testing.pytest_cmdline_main(pytest_config()) is None
    assert "can't be read, so every one counts as off" in capsys.readouterr().err


def no_spawn(*args, **kwargs):
    raise AssertionError("nothing may be re-run here")


def test_required_in_the_moxi_home_refuses_none(monkeypatch, capsys):
    config.set_value("moxi", "memory_cap.required", value=True, by="test")
    config.set_value("moxi", "memory_cap.tests", value=True, by="test")
    monkeypatch.setattr(testing.temp, "top_level", lambda env: True)
    monkeypatch.setattr(testing.proc, "capped_here", lambda: None)
    monkeypatch.setattr(testing.proc, "spawn", no_spawn)
    monkeypatch.setenv(scope.MEMORY_MAX_ENV, "none")
    assert testing.pytest_cmdline_main(pytest_config()) == 2
    assert ("this machine requires a memory cap (memory_cap.required); "
            "MOXI_TEST_MEMORY_MAX_MIB=none is not allowed") in capsys.readouterr().err


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="the scope backend, and its binder, are Linux's")
def test_a_scope_whose_systemd_run_exits_1_returns_2_and_runs_no_pytest(
        capped, monkeypatch, tmp_path, capsys):
    # A real start through the core, with a systemd-run that fails as a refused one does.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "systemd-run"
    fake.write_text("#!/bin/sh\necho 'Failed to start transient scope unit' >&2\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setattr(sys, "orig_argv", [sys.executable, "-m", "pytest", "-q"])
    plan = proc.CapPlan(proc.Cap(6848, high_mib=5312, name="test"), "scope", "test",
                        unit="moxi-test-0123456789ab.scope", slice_name="moxi-tests.slice",
                        host=_cap.Host(client=258, manager=258, line_figures=True))
    monkeypatch.setattr(_cap, "cap_plan", lambda cap, env=None, system=None: plan)
    monkeypatch.setattr(testing.proc, "cap_plan", lambda cap, env=None: plan)
    monkeypatch.setattr(_reap, "reap", lambda *args, **kwargs: [])
    monkeypatch.setattr(_cap, "set_group_figure", lambda *args, **kwargs: None)
    monkeypatch.setattr(testing.proc, "spawn", real_spawn)
    assert testing.pytest_cmdline_main(pytest_config()) == 2
    assert "the memory cap could not be made (scope, exit 1)" in capsys.readouterr().err


def test_required_refuses_an_off_test_cap(capped, monkeypatch, capsys):
    monkeypatch.setattr(testing.proc, "cap_policy",
                        lambda env=None: proc.Policy(required=True, tests=False))
    assert testing.pytest_cmdline_main(pytest_config()) == 2
    assert "set memory_cap.tests = true" in capsys.readouterr().err
    assert capped == []


def test_a_cap_that_cannot_start_returns_2_and_runs_no_pytest(capped, monkeypatch, capsys):
    def refused(*args, **kwargs):
        raise proc.CapError("systemd-run exited 1")

    monkeypatch.setattr(testing.proc, "spawn", refused)
    assert testing.pytest_cmdline_main(pytest_config()) == 2
    assert "systemd-run exited 1" in capsys.readouterr().err


@pytest.mark.parametrize("held_s, rising, code", [(scope.LINE_HOLD_S, True, 1),
                                                  (scope.LINE_HOLD_S - 1, True, 7),
                                                  (scope.LINE_HOLD_S + 3, False, 7)])
def test_a_rerun_held_at_its_line_is_ended_there_as_the_outer_ends_one(
        capped, monkeypatch, tmp_path, capsys, held_s, rising, code):
    rig = LineRig(tmp_path)
    rig.child.code = 7
    rig.child.steps = rig.at_the_line(held_s, rising=rising)
    monkeypatch.setenv(scope.MEMORY_HIGH_ENV, "8000")
    monkeypatch.setenv(scope.MEMORY_MAX_ENV, "9536")
    monkeypatch.setattr(testing.proc, "cap_plan", lambda cap, env=None: rig.plan(cap))
    monkeypatch.setattr(testing.proc, "spawn", lambda argv, **kwargs: rig.child)
    monkeypatch.setattr(scope, "System", lambda env: rig.system)
    assert testing.pytest_cmdline_main(pytest_config(8)) == code
    ended = [line for line in capsys.readouterr().err.splitlines()
             if line.startswith("moxi-dev test: ended for memory: u.scope held 7.4G")]
    assert len(ended) == (code == 1)
    assert len(rig.killed()) == (code == 1)
