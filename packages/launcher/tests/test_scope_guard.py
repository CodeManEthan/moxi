"""The scope-leave guard: the calls it refuses and how it says so, what it lets through
because it can't read it, its declaration and its switch."""

from __future__ import annotations

import importlib
import re

import pytest
from moxi import modules
from moxi.paths import Layout

from moxi_launcher import scope_leave
from moxi_launcher.scope_leave import SSH, SYSTEMCTL, SYSTEMD_RUN, Machine

#: turns is optional: its names are read through the core's module loader.
ToolCall = modules.load("turns").api.ToolCall

LINUX, WINDOWS = "linux", "win32"
PS = "PowerShell"
#: This machine as the tests read it: no host name of the test machine's own is read.
HERE = Machine(names=frozenset({"box-a.lan"}), short_names=frozenset({"box-a"}),
               addresses=frozenset({"192.0.2.7", "2001:db8::7"}))


def call(command: str, *, tool: str = "Bash", harness: str = "claude",
         cwd: str | None = None) -> ToolCall:
    return ToolCall(harness, "mine-0001", None, tool, input={"command": command}, env={},
                    cwd=cwd)


def decided(command: str, *, system: str = LINUX, cwd: str | None = None, **kw) -> str | None:
    return scope_leave.decide(call(command, cwd=cwd, **kw), system=system, machine=HERE)


# -- what it refuses ---------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "systemd-run --user --scope -- pytest",
    "systemd-run --user --scope pytest -x",
    "systemd-run --user --slice=app.slice --scope -- pytest",
    "systemd-run --user --slice app.slice -- pytest",
    "systemd-run --user -p Slice=background.slice -- pytest",
    "systemd-run --user --property=Slice=app.slice --scope pytest",
    "systemd-run --user --slice=moxi-tests.slice -p Slice=app.slice -- pytest",
    "systemd-run --user --unit=moxi-test-1.scope --scope -- pytest",
    "systemd-run --user --on-active=5 pytest",
    "systemd-run --user -qG --scope -- sleep 1",
    "/usr/bin/systemd-run --user --scope -- sleep 1",
    "MEM=1 nice -n 5 systemd-run --user --scope -- pytest",
    "timeout 60 systemd-run --user --scope -- pytest",
    "systemd-run --user --machine=you@.host --scope -- pytest",
    "systemd-run --user -H localhost --scope -- pytest",
])
def test_systemd_run_outside_a_moxi_slice_is_refused(command):
    assert decided(command) == SYSTEMD_RUN


@pytest.mark.parametrize("command", [
    "systemctl --user start backup.service",
    "systemctl start --user worker@1.service",
    "systemctl --user --no-block start moxi-launcher-queue.service other.service",
    "systemctl --user -H localhost start worker",
])
def test_systemctl_start_of_a_unit_not_moxis_is_refused(command):
    assert decided(command) == SYSTEMCTL


@pytest.mark.parametrize("command", [
    "ssh localhost pytest",
    "ssh localhost",
    "ssh you@localhost 'cd repo && pytest'",
    "ssh -p 2222 127.0.0.1 pytest",
    "ssh -i ~/.ssh/key -o BatchMode=yes 127.0.0.2 pytest",
    "ssh ::1 pytest",
    "ssh ssh://you@[::1]:22 pytest",
    "ssh ssh://localhost:2222 pytest",
    "ssh box-a pytest",
    "ssh BOX-A.lan pytest",
    "ssh box-a.tailnet.example pytest",
    "ssh 192.0.2.7 pytest",
    "ssh -tt dev.localhost pytest",
    "ssh -- localhost pytest",
])
def test_ssh_to_this_machine_is_refused(command):
    assert decided(command) == SSH


@pytest.mark.parametrize("command, reason", [
    ("bash -c 'systemd-run --user --scope -- pytest'", SYSTEMD_RUN),
    ("sh -c \"ssh localhost pytest\"", SSH),
    ("bash -lc 'cd repo; systemctl --user start worker'", SYSTEMCTL),
    ("bash <<'EOF'\nsystemd-run --user --scope -- pytest\nEOF", SYSTEMD_RUN),
    ("echo 'ssh localhost pytest' | bash", SSH),
    ("echo $(ssh localhost hostname)", SSH),
    ("uv run systemd-run --user --scope -- pytest", SYSTEMD_RUN),
    ("ls | xargs ssh localhost", SSH),
    ("tmux new-window 'systemd-run --user --scope -- pytest'", SYSTEMD_RUN),
    ("systemd-run --user --slice=moxi-tests.slice -- ssh localhost pytest", SSH),
    ("bash -c \"bash -c 'ssh localhost pytest'\"", SSH),
])
def test_the_same_inside_a_shell_or_a_starter_is_refused(command, reason):
    assert decided(command) == reason


@pytest.mark.parametrize("command, reason", [
    ("ssh localhost pytest", SSH),
    ("& ssh.exe localhost pytest", SSH),
    ("pwsh -Command 'ssh localhost pytest'", SSH),
])
def test_a_powershell_command_is_read_and_refused(command, reason):
    assert decided(command, tool=PS) == reason
    assert decided(command, harness="codex", system=WINDOWS) == reason


# -- script files ------------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "bash run.sh",
    "bash -euo pipefail run.sh",
    "sh ./run.sh --fast",
    "./run.sh",
    "source run.sh",
    ". ./run.sh",
])
def test_a_script_file_the_call_runs_is_read(tmp_path, command):
    (tmp_path / "run.sh").write_text("#!/bin/sh\nset -e\nsystemd-run --user --scope -- pytest\n",
                                     encoding="utf-8")
    assert decided(command, cwd=str(tmp_path)) == SYSTEMD_RUN


def test_a_script_an_absolute_path_names_is_read_and_one_it_names_is_read_too(tmp_path):
    # Written with LF, as sh reads a CR as part of the file name.
    (tmp_path / "inner.sh").write_text("ssh localhost pytest\n", encoding="utf-8",
                                       newline="\n")
    outer = tmp_path / "outer.sh"
    # Paths are written with `/`, as sh reads a backslash as an escape.
    outer.write_text(f"echo start\nbash {(tmp_path / 'inner.sh').as_posix()}\n",
                     encoding="utf-8", newline="\n")
    assert decided(f"bash {outer.as_posix()}") == SSH


def test_a_powershell_script_file_is_read(tmp_path):
    (tmp_path / "run.ps1").write_text("ssh localhost pytest\n", encoding="utf-8")
    assert decided("pwsh -NoProfile -File run.ps1", tool=PS, cwd=str(tmp_path)) == SSH
    assert decided("./run.ps1", tool=PS, cwd=str(tmp_path)) == SSH


def test_a_script_past_the_depth_is_not_read(tmp_path):
    # Each script opened is one level below the call; the guard reads SCRIPT_DEPTH (3).
    (tmp_path / "s4.sh").write_text("ssh localhost pytest\n", encoding="utf-8",
                                    newline="\n")
    for level in (3, 2, 1):
        (tmp_path / f"s{level}.sh").write_text(f"bash s{level + 1}.sh\n", encoding="utf-8",
                                               newline="\n")
    assert decided("bash s2.sh", cwd=str(tmp_path)) == SSH
    assert decided("bash s1.sh", cwd=str(tmp_path)) is None


@pytest.mark.parametrize("command", [
    "bash missing.sh",
    "cat > new.sh <<'EOF'\nssh localhost pytest\nEOF\nbash new.sh",
    "run.sh",
    "bash $SCRIPT",
    "./tool",
])
def test_a_script_it_cant_open_runs(tmp_path, command):
    (tmp_path / "run.sh").write_text("ssh localhost pytest\n", encoding="utf-8")
    (tmp_path / "tool").write_text("#!/bin/sh\nssh localhost pytest\n", encoding="utf-8")
    assert decided(command, cwd=str(tmp_path)) is None


def test_a_relative_script_is_not_opened_without_the_calls_cwd(tmp_path, monkeypatch):
    (tmp_path / "run.sh").write_text("ssh localhost pytest\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert decided("bash run.sh") is None


def test_a_script_larger_than_the_bound_is_not_read(tmp_path):
    big = tmp_path / "big.sh"
    big.write_text("ssh localhost pytest\n" + "#" * scope_leave.SCRIPT_MAX_BYTES,
                   encoding="utf-8")
    assert decided(f"bash {big.as_posix()}") is None


# -- what it lets through ----------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "systemd-run --user --scope --slice=moxi-tests.slice -- pytest",
    "systemd-run --user --scope --slice=moxi-tests -- pytest",
    "systemd-run --user -p Slice=moxi-checks.slice -- pytest",
    "systemd-run --user --slice=app.slice --slice=moxi-tests.slice -- pytest",
    "systemd-run --user --help",
    "systemd-run --scope -- pytest",
    "systemd-run --user --slice=$SLICE --scope -- pytest",
    "systemd-run --user --frobnicate --scope -- pytest",
    "systemd-run --user -H mini-2 --scope -- pytest",
    "systemd-run --user --machine=box --scope -- pytest",
    "systemctl --user start moxi-launcher-queue.service",
    "systemctl --user status backup.service",
    "systemctl --user stop backup.service",
    "systemctl --user enable worker.timer",
    "systemctl --user restart syncthing.service",
    "systemctl --user try-restart syncthing.service",
    "systemctl --user reload-or-restart syncthing.service",
    "systemctl --user try-reload-or-restart syncthing.service",
    "systemctl --user enable --now syncthing.service",
    "systemctl --user reenable --now syncthing.service",
    "systemctl start backup.service",
    "systemctl --user start $UNIT",
    "systemctl --user -H mini-2 start worker",
    "ssh mini-2 pytest",
    "ssh you@mac-1 'systemd-run --user --scope -- pytest'",
    "ssh -p 2222 192.0.2.8 pytest",
    "ssh box-b pytest",
    "ssh $HOST pytest",
    "ssh $(hostname) pytest",
    "ssh -G localhost",
    "ssh -O check localhost",
    "ssh -V",
    "ssh-keygen -t ed25519 -f key",
    "ssh-add -l",
    "scp file localhost:/tmp/",
    "python -c 'import subprocess; subprocess.run([\"ssh\", \"localhost\", \"pytest\"])'",
    "node -e \"require('child_process').execSync('systemd-run --user --scope -- pytest')\"",
    "eval 'ssh localhost pytest'",
    "cmd='ssh localhost pytest'; $cmd",
    "grep -rn 'systemd-run --user' docs",
    "echo ssh localhost",
    "uv run pytest -x",
    "bash -c 'uv run pytest'",
])
def test_every_other_call_passes(command):
    assert decided(command) is None


def test_a_python_c_that_starts_processes_passes_as_documented():
    # The guard can't read a program in another language: what it can't read runs.
    command = "python3 -c 'import subprocess; subprocess.run([\"systemd-run\", \"--user\", " \
        "\"--scope\", \"--\", \"pytest\"])'"
    assert decided(command) is None
    assert "python -c" in scope_leave.__doc__


@pytest.mark.parametrize("tool, harness", [("Read", "claude"), ("Bash", "opencode"),
                                           ("apply_patch", "codex")])
def test_other_tools_are_not_judged(tool, harness):
    assert decided("ssh localhost pytest", tool=tool, harness=harness) is None


def test_this_machine_reads_its_own_name_and_loopback():
    import socket

    machine = scope_leave.this_machine()
    name = socket.gethostname().casefold()
    assert name in machine.names
    assert name.split(".")[0] in machine.short_names
    assert scope_leave.refusal(f"ssh {name} pytest") == SSH
    assert scope_leave.refusal("ssh localhost pytest") == SSH


@pytest.mark.parametrize("command", [
    "systemd-run --user --scope -- pytest", "SYSTEMCTL --user start x", "ssh localhost",
    "bash run.sh", "./run.sh", "source run.sh", ". run.sh", "& ./run.ps1",
    "pwsh -File run.ps1",
])
def test_the_pre_filter_passes_every_call_it_could_refuse(command):
    assert re.search(scope_leave.MATCH["command"], command, re.IGNORECASE | re.ASCII)


# -- the declaration and the switch ------------------------------------------------------

def test_the_guard_is_declared_as_turns_reads_it():
    from moxi_launcher.guards import GUARDS

    (g,) = [g for g in GUARDS if g.name == "scope-leave"]
    assert (g.who, g.judge, g.sessions, g.on_error, g.switch) == (
        "any", "moxi_launcher.scope_leave:judge", None, "allow", "scope_guard.enabled")
    assert g.calls == {"claude": ("Bash", "PowerShell"), "codex": ("Bash",)}
    assert (g.match_flags, g.deadline_ms) == ("i", 2000)
    assert g.problems() == []
    assert scope_leave.GUARD_ID == "launcher.scope-leave"


def load_guards():
    guards = importlib.import_module("moxi_turns.guards")
    return guards.load(on=[], sessions=lambda target: (False, None))


def test_it_ships_off():
    got = load_guards()
    assert got.get(scope_leave.GUARD_ID) is None
    assert scope_leave.GUARD_ID in {f.id for f in got.off}
    assert not [p for p in got.problems if p.id.startswith("launcher")]


def test_the_setting_turns_it_on_through_its_switch():
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[scope_guard]\nenabled = true\n", encoding="utf-8")
    got = load_guards()
    on = got.get(scope_leave.GUARD_ID)
    assert on is not None and on.by == ("switch",)
    assert not [p for p in got.problems if p.id.startswith("launcher")]


def runner_for(on: list[str]):
    guards = importlib.import_module("moxi_turns.guards")
    loaded = guards.load(on=on, sessions=lambda target: (False, None))
    run = importlib.import_module("moxi_turns.guards.run")
    return run.GuardRunner("claude", settings=lambda: ([], 3000), load=lambda on: loaded,
                           record=lambda *a: None, clear=lambda key: None)


def test_turns_refuses_the_call_through_the_judge():
    runner = runner_for([scope_leave.GUARD_ID])
    try:
        runner.reload()
        answer = runner.ask(call("systemd-run --user --scope -- sleep 1"),
                            [scope_leave.GUARD_ID])
        assert answer.deny is not None and "outside a Moxi slice" in str(answer.deny)
        assert runner.ask(call("systemd-run --user --scope --slice=moxi-tests.slice -- "
                               "sleep 1"), [scope_leave.GUARD_ID]).deny is None
    finally:
        runner.close()


def test_with_the_setting_off_every_call_runs():
    runner = runner_for([])
    try:
        runner.reload()
        for command in ("systemd-run --user --scope -- sleep 1", "ssh localhost pytest",
                        "systemctl --user start backup.service"):
            assert runner.ask(call(command), [scope_leave.GUARD_ID]).deny is None
    finally:
        runner.close()


def test_each_refusal_says_why_and_how_to_keep_the_cap():
    for reason in (SYSTEMD_RUN, SYSTEMCTL, SSH):
        assert reason.startswith("This call ")
        assert "so it did not run" in reason
        assert "memory cap" in reason
        assert "in the call itself" in reason
    assert "--slice=moxi-tests.slice" in SYSTEMD_RUN
