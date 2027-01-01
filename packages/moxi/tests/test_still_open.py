"""On Windows `moxi install` and `moxi uninstall` change nothing while a program of Moxi's
is still open: `moxi._still_open` over a made-up list of processes, the two commands with
that look replaced, and on Windows both with the real uv and a real open command.
"""

from __future__ import annotations

import dataclasses
import subprocess
import sys
from pathlib import Path

import psutil
import pytest

from moxi import _still_open, cli, install, paths, proc
from moxi._still_open import Process
from test_floors import Tool
from test_uninstall import Removing, moxi_uninstall
from test_uninstall import fake as fake  # noqa: PLC0414 -- a fixture this file uses

TOOL_DIR = r"C:\Tools\moxi"
SCRIPTS = TOOL_DIR + r"\Scripts"
SHIM = r"C:\bin\moxi.exe"
BASE = r"C:\Python\python.exe"
ME = 40

#: This command as a shell starts it, and the shell.
OWN = {10: Process(1, 1.0, r"C:\Windows\powershell.exe"),
       20: Process(10, 50.0, SHIM, (SHIM, "uninstall", "comms")),
       30: Process(20, 50.1, SCRIPTS + r"\python.exe",
                   (SCRIPTS + r"\python.exe", SHIM, "uninstall", "comms")),
       ME: Process(30, 50.2, BASE)}
#: A session and what it started, one of them by way of a program that isn't Moxi's.
SESSION = {110: Process(1, 2.0, SHIM, (SHIM, "comms", "claude", "--name", "planner")),
           120: Process(110, 2.1, SCRIPTS + r"\python.exe",
                        (SCRIPTS + r"\python.exe", SHIM, "comms", "claude")),
           130: Process(120, 2.2, BASE),
           140: Process(130, 3.0, r"C:\claude\claude.exe"),
           150: Process(140, 4.0, SCRIPTS + r"\moxi-turns-endpoint.exe",
                        (SCRIPTS + r"\moxi-turns-endpoint.exe", "--claude-pid", "140"))}
GATE = (SCRIPTS + r"\pythonw.exe", "-P", "-m", "moxi", "run", "--home", r"C:\m",
        "--record", "comms/daemon", "--", "moxi-comms-daemon")
DAEMON = {210: Process(1, 1.0, SCRIPTS + r"\pythonw.exe", GATE),
          220: Process(210, 1.1, r"C:\Python\pythonw.exe"),
          230: Process(220, 1.2, SCRIPTS + r"\moxi-comms-daemon.exe",
                       (SCRIPTS + r"\moxi-comms-daemon.exe",))}
PLANNER = "`moxi comms claude --name planner` (process 110)"


@pytest.fixture
def look(monkeypatch):
    """What `programs` finds among the processes given."""
    monkeypatch.setattr(_still_open, "_WINDOWS", True)
    monkeypatch.setattr(_still_open.os, "getpid", lambda: ME)

    def programs(*groups):
        found = {pid: process for group in groups for pid, process in group.items()}
        monkeypatch.setattr(_still_open, "_processes", lambda ours: found)
        # Windows paths compare without case.
        return _still_open.programs(TOOL_DIR.lower(), [SHIM.upper()])
    return programs


def test_an_open_session_is_named_once_and_this_command_and_the_daemon_are_not(look):
    assert look(OWN, DAEMON) == []
    assert look(OWN, DAEMON, SESSION) == [PLANNER]


def test_a_session_this_command_was_started_in_counts(look):
    inside = {**OWN, 10: Process(140, 40.0, r"C:\Windows\powershell.exe")}
    assert look(inside, SESSION) == [PLANNER]


def test_a_moxi_command_counts_even_where_a_daemon_started_it(look):
    under = {**SESSION, 110: Process(230, 2.0, SHIM, (SHIM, "comms", "claude", "x" * 90))}
    found = look(OWN, DAEMON, under)
    assert len(found) == 1
    assert found[0].startswith("`moxi comms claude xxx")
    assert found[0].endswith("x...` (process 110)")


def test_a_program_the_person_didnt_type_is_named_with_what_started_it(look):
    left = {pid: SESSION[pid] for pid in (140, 150)}
    assert look(OWN, left) == ["`moxi-turns-endpoint --claude-pid 140` (process 150, "
                               "started by claude.exe, process 140)"]
    # Python code on a command line is not shown.
    bare = {160: Process(1, 5.0, SCRIPTS + r"\python.exe", ("python.exe", "-c", "import x"))}
    assert look(OWN, bare) == ["`python` (process 160)"]


def test_a_parents_pid_given_away_since_is_no_parent(look):
    reused = {**DAEMON, 150: dataclasses.replace(SESSION[150], parent=210, started=0.5)}
    assert look(OWN, reused) == ["`moxi-turns-endpoint --claude-pid 140` (process 150)"]


def test_the_processes_are_read_with_their_parents_and_moxis_own_words(monkeypatch):
    me = psutil.Process()
    monkeypatch.setattr(_still_open, "_WINDOWS", True)
    monkeypatch.setattr(proc, "_windows_parents", lambda: {me.pid: 7})
    ours = _still_open._Ours(Path(me.exe()).parent, [])
    found = _still_open._processes(ours)
    assert found == {me.pid: Process(7, me.create_time(), me.exe(), tuple(me.cmdline()))}
    # With no list of parents, this command's own launchers would look like another's.
    monkeypatch.setattr(proc, "_windows_parents", lambda: None)
    assert _still_open.programs(Path(me.exe()).parent, [me.exe()]) == []


def test_a_look_that_fails_finds_nothing_and_no_other_system_looks(monkeypatch):
    def failing(ours):
        raise OSError("no list")
    monkeypatch.setattr(_still_open, "_processes", failing)
    monkeypatch.setattr(_still_open, "_WINDOWS", True)
    assert _still_open.programs(TOOL_DIR, []) == []
    looked = []
    monkeypatch.setattr(_still_open, "_processes", lambda ours: looked.append(ours) or {})
    monkeypatch.setattr(_still_open, "_WINDOWS", False)
    assert _still_open.programs(TOOL_DIR, []) == []
    assert looked == []


# -- the two commands ------------------------------------------------------------------------

STOPPED = (f"{{}}: {PLANNER} is still open, and Windows can't change Moxi while a program "
           f"of it runs. Close it, then run the same command again.\n")


def moxi_install(capsys, *argv):
    code = cli.main(["install", *argv])
    return code, *capsys.readouterr()


@pytest.fixture
def opened(fake: Removing, monkeypatch) -> list[str]:
    """What the look finds, for a test to fill."""
    found: list[str] = []
    monkeypatch.setattr(_still_open, "programs", lambda prefix, executables: list(found))
    return found


def test_an_install_that_changes_a_package_stops_before_any_step(fake, opened, capsys):
    opened.append(PLANNER)
    said = STOPPED.format("moxi install: Nothing was installed or changed")
    code, _, err = moxi_install(capsys, "comms", "--skills-form", "copy")
    assert (code, err) == (3, said)
    assert not paths.core().config_file().exists()
    opened.clear()
    assert moxi_install(capsys, "comms")[0] == 0
    before = list(fake.runs), list(fake.setups)
    opened.append(PLANNER)
    code, _, err = moxi_install(capsys, "comms", "--with", "codex")
    assert (code, err) == (3, said)
    assert (fake.runs, fake.setups) == before


def test_an_install_that_changes_no_package_goes_on(fake, opened, capsys):
    assert moxi_install(capsys, "comms", "--with", "codex")[0] == 0
    opened.append(PLANNER)
    for argv in (("comms",), ("comms", "--with", "codex")):
        fake.setups.clear()
        assert moxi_install(capsys, *argv)[0] == 0
        assert "comms" in fake.setups


def test_an_uninstall_stops_before_the_teardown(fake, opened, capsys):
    assert moxi_install(capsys, "comms")[0] == 0
    before = list(fake.runs)
    opened.append(PLANNER)
    code, _, err = moxi_uninstall(capsys, "comms")
    assert (code, err) == (3, STOPPED.format(
        "moxi uninstall: comms was not uninstalled, and nothing was changed"))
    assert (fake.runs, fake.teardowns) == (before, [])
    opened.clear()
    assert moxi_uninstall(capsys, "comms")[0] == 0


def test_a_refusal_names_four_programs_at_most(monkeypatch):
    env = install.InstallEnv(install.PLAIN, paths.python().parent, "python")
    found = [f"`p{n}` (process {n})" for n in range(6)]
    monkeypatch.setattr(_still_open, "programs", lambda prefix, executables: found)
    with pytest.raises(install.InstallError, match=r"p3` \(process 3\) and 2 more are still "
                                                   r"open, .* Close them, then"):
        install.refuse_if_open(env, "No")


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows holds an open program")
def test_an_open_command_stops_both_and_moxi_still_works(tmp_path, offline_uv_env, wheels):
    wheels.module(tmp_path / "index", "nap", requires=("moxi>=0.1",), cli="moxi_nap.cli:main",
                  files={"moxi_nap/cli.py": "def main(argv=None, prog=None):\n"
                                            "    print('up', flush=True)\n"
                                            "    input()\n    return 0\n"})
    tool = Tool(tmp_path, offline_uv_env, wheels)
    tool.moxi("install", "nap", "--third-party")
    before = tool.state()
    with subprocess.Popen([f"{tool.command}.exe", "nap", "--name", "planner"],
                          env=tool.vars, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as napping:
        assert napping.stdout.readline() == "up\n"
        for argv in (("uninstall", "comms"), ("install", "comms", "--with", "codex")):
            _, err = tool.moxi(*argv, code=3)
            assert f"`moxi nap --name planner` (process {napping.pid}) is still open" in err
            assert tool.state() == before
        tool.moxi("install", "comms")
        napping.communicate("\n", timeout=60)
    tool.moxi("install", "comms", "--with", "codex")
    tool.moxi("uninstall", "comms")
    assert set(tool.modules()) == {"nap", "turns"}
