"""The sweep at a session's start: turns' `ready` starts it, detached, unless either
sweep setting was switched off or the last removing run began less than ten minutes ago,
and returns before it ends. A pass it starts with nothing set works in the test's own
home. The module turns reads at its start loads only the standard
library."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
from importlib.metadata import entry_points
from pathlib import Path

import psutil
import pytest
from moxi_dev.testing import PROC_WAIT_S, console_script

from moxi_rounds import listener, listeners, sweeping

AGO_S = {"never": None, "an hour": 3600, "five minutes": 300, "a garbled time": "garbled"}


def started(age):
    where = sweeping.started_file()
    where.parent.mkdir(parents=True, exist_ok=True)
    if age is None:
        return
    text = age if isinstance(age, str) else time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age))
    where.write_text(text + "\n", encoding="utf-8")


@pytest.fixture
def spawned(monkeypatch):
    calls = []
    monkeypatch.setattr(listener, "_spawn", lambda: calls.append(True) or 0)
    return calls


@pytest.mark.parametrize("at_start", [True, False])
@pytest.mark.parametrize("armed", [True, False])
@pytest.mark.parametrize("ago", list(AGO_S))
def test_ready_starts_the_sweep_only_when_both_settings_are_on_and_it_is_due(
        write_config, spawned, at_start, armed, ago):
    write_config(f"[sweep]\nat_start = {str(at_start).lower()}\n"
                 f"armed = {str(armed).lower()}\n")
    started(AGO_S[ago])

    assert listener.ready(object()) is None

    assert spawned == ([True] if at_start and armed and ago != "five minutes" else [])


@pytest.mark.parametrize("text", ["", "[sweep]\ngrace_hours = 3\n"])
def test_with_neither_setting_in_the_file_ready_starts_the_sweep(write_config, spawned,
                                                                 text):
    write_config(text)

    assert listener.ready(object()) is None

    assert spawned == [True]


@pytest.mark.parametrize("key", ["armed", "at_start"])
def test_either_setting_false_in_the_file_starts_nothing(write_config, spawned, key):
    write_config(f"[sweep]\n{key} = false\n")

    assert listener.ready(object()) is None

    assert spawned == []


def test_a_pass_started_with_nothing_set_stays_inside_the_test_s_own_home(
        write_config, fenced, tmp_path, monkeypatch):
    # The real command, detached as a session's start runs it: it finds no round, takes
    # its lock and writes its start time, all under the homes the fence gave this test.
    import moxi.proc

    write_config("")
    started, real = [], moxi.proc.spawn

    def spawn(argv, **given):
        started.append((argv, given, real(argv, **given)))
        return started[-1][2]

    monkeypatch.setattr(moxi.proc, "spawn", spawn)

    listener.ready(object())

    [(argv, given, pid)] = started
    with contextlib.suppress(psutil.NoSuchProcess):
        psutil.Process(pid).wait(timeout=PROC_WAIT_S)
    assert argv[1:] == list(listener.ARGV)
    roots = [os.path.realpath(tmp_path), os.path.realpath(fenced.short)]
    for written in (sweeping.started_file(), sweeping.lock_file()):
        assert written.is_file()
        assert any(Path(os.path.realpath(written)).is_relative_to(root) for root in roots)
    for name in ("MOXI_ROUNDS_HOME", "MOXI_PROJECTS_HOME"):
        assert any(Path(os.path.realpath(given["env"][name])).is_relative_to(root)
                   for root in roots)
    assert not sweeping.log_file().exists()


def test_a_config_that_cant_be_read_starts_nothing(write_config, spawned):
    write_config("[sweep]\ngrace_hours = 0\n")
    listener.ready(object())
    assert spawned == []


def test_ready_returns_before_the_sweep_ends_and_passes_no_git_variable(
        write_config, monkeypatch, tmp_path):
    write_config("[sweep]\nat_start = true\narmed = true\n")
    out = tmp_path / "stand-in.out"
    stand_in = console_script(
        tmp_path, "moxi",
        "import os, sys, time\n"
        f"open({str(out)!r}, 'w').write(' '.join(sys.argv[1:]) + '\\n' + "
        "' '.join(sorted(name for name in os.environ if name.startswith('GIT_'))) + "
        "'\\n' + str(os.getpid()) + '\\n')\ntime.sleep(60)\n")
    import moxi.paths

    monkeypatch.setattr(moxi.paths, "script", lambda name: stand_in)
    monkeypatch.setenv("GIT_DIR", str(tmp_path))
    began = time.monotonic()

    listener.ready(object())
    took_s = time.monotonic() - began

    for _ in range(100):
        if out.is_file() and out.read_text(encoding="utf-8").count("\n") == 3:
            break
        time.sleep(0.05)
    argv, git_names, pid = out.read_text(encoding="utf-8").split("\n")[:3]
    os.kill(int(pid), 9)
    assert took_s < 5
    assert argv == " ".join(listener.ARGV) and git_names == ""


def test_the_entry_point_names_a_module_of_the_standard_library_only():
    [entry] = [one for one in entry_points(group="moxi.turns.listeners")
               if one.name == "rounds"]
    assert entry.value == "moxi_rounds.listeners"
    code = ("import sys; before = set(sys.modules); import moxi_rounds.listeners; "
            "print('\\n'.join(sorted(set(sys.modules) - before)))")
    loaded = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                            text=True, check=True).stdout.split()
    outside = [name for name in loaded
               if name.partition(".")[0] not in sys.stdlib_module_names
               and name not in ("moxi_rounds", "moxi_rounds.listeners")]
    assert outside == []
    assert listeners.LISTENERS == (
        (("prompt",), "moxi_rounds.listener:finished_prompt"),
        (("ready",), "moxi_rounds.listener:ready"),
        (("start",), "moxi_rounds.listener:start"),
        (("turn",), "moxi_rounds.listener:finished_turn",
         {"reply_text": "moxi_rounds.listener:wants_reply_text"}))
