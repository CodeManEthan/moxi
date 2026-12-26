"""The check and the ssh session: the words of a session, why one failed, each shell's
answer read, the bound, and machines asked in parallel. A stand-in ssh answers."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import proc

from machines_kit import FakeSsh, cmd, linux, macos, powershell, write_record
from moxi_machines import api, probe, record


def machine(name="box-a", **table) -> record.Machine:
    return record.machine(None, name, {"os": "linux", **table})


# --- ssh_argv, unreached, client_found ----------------------------------------------------

def near(monkeypatch, platform: str, *, client: bool = True) -> None:
    """Make `probe` read this machine as `platform`, its ssh client one it can run or
    not."""
    monkeypatch.setattr(probe, "sys",
                        SimpleNamespace(platform=platform, executable=sys.executable))
    monkeypatch.setattr(probe, "shutil",
                        SimpleNamespace(which=lambda word: word if client else None))


#: The words of a session running `uname -s` on `box_a()`, from its `ssh` words on.
WORDS = ["ssh", "-p", "2222", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3",
         "-o", "ControlMaster=no", "-o", "ControlPath=none", "tester@box-a.example",
         "uname -s"]


def box_a() -> record.Machine:
    return machine(host="tester@box-a.example", ssh=["ssh", "-p", "2222"],
                   connect_timeout_s=2.5)


def script(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def wait_for_pid(path: Path) -> int:
    deadline = time.monotonic() + 5
    while not path.exists():
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return int(path.read_text())


def end_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_ssh_argv_supervises_ssh_on_linux_and_macos(monkeypatch, platform):
    near(monkeypatch, platform)
    argv = api.ssh_argv(box_a(), "uname -s")
    assert argv == [sys.executable, "-P", "-m", "moxi_machines._ssh_session", "3", *WORDS]


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_a_client_that_cannot_be_run_is_the_first_word_itself(monkeypatch, platform):
    near(monkeypatch, platform, client=False)
    assert api.ssh_argv(box_a(), "uname -s") == WORDS


def test_on_windows_ssh_argv_starts_ssh_itself(monkeypatch):
    near(monkeypatch, "win32")
    assert api.ssh_argv(box_a(), "uname -s") == WORDS


def test_ssh_argv_puts_the_options_before_the_host():
    box = machine(host="tester@box-a.example", ssh=["ssh", "-p", "2222"],
                  connect_timeout_s=2.5)
    with_options = api.ssh_argv(box, "x", options=("ServerAliveInterval=15",
                                                    "ServerAliveCountMax=4"))
    assert with_options[-6:] == ["-o", "ServerAliveInterval=15", "-o",
                                 "ServerAliveCountMax=4", "tester@box-a.example", "x"]


def test_ssh_argv_takes_a_connect_timeout_below_a_second_as_one():
    assert "ConnectTimeout=1" in api.ssh_argv(machine(connect_timeout_s=0.2), "x")


def test_a_windows_client_path_is_kept_whole(monkeypatch):
    near(monkeypatch, "win32")
    client = "C:\\Program Files\\OpenSSH\\ssh.exe"
    assert api.ssh_argv(machine(ssh=[client]), "x")[0] == client


def test_a_machine_not_reached_from_here_has_no_session():
    lab = machine("lab-pc", reach="none")
    with pytest.raises(ValueError, match="reach none"):
        api.ssh_argv(lab, "x")
    with pytest.raises(ValueError):
        api.unreached(lab, stderr="x")
    assert api.client_found(lab) is False


def test_client_found_looks_on_path_and_at_a_file(tmp_path):
    assert api.client_found(machine(ssh=[sys.executable]))
    assert not api.client_found(machine(ssh=[str(tmp_path / "no-such-ssh")]))
    assert not api.client_found(machine(ssh=["no-such-ssh-client-here"]))


def test_unreached_reads_each_failure():
    box = machine(host="tester@box-a.example")
    started = api.unreached(box, error=FileNotFoundError(2, "No such file"))
    assert started.reason.startswith("no ssh client here: 'ssh' could not start")
    assert "moxi machines set box-a --ssh <the client's path>" in started.fix
    key = api.unreached(box, stderr="tester@box-a.example: Permission denied (publickey).\n")
    assert key.reason.startswith("ssh refused the key: tester@box-a.example: Permission")
    assert "ssh agent" in key.fix and "SSH_AUTH_SOCK" in key.fix
    hostkey = api.unreached(box, stderr="Host key verification failed.\r\n")
    assert hostkey.fix == ("this machine has never accepted its host key: run ssh "
                           "tester@box-a.example once by hand and accept it")
    other = api.unreached(box, stderr="Warning: something\nssh: connect to host box-a "
                                      "port 22: Connection refused\n")
    assert other.reason == ("ssh could not reach tester@box-a.example: Warning: something "
                            "ssh: connect to host box-a port 22: Connection refused")
    assert other.fix == ("check that ssh tester@box-a.example works here with no prompt, "
                         "or moxi machines set box-a --host <host>")


@pytest.mark.skipif(sys.platform == "win32", reason="SIGHUP is POSIX's")
def test_ssh_and_the_jump_it_starts_ignore_sighup(tmp_path):
    seen = tmp_path / "hup.log"
    fake = FakeSsh(tmp_path, {"box-a": {**linux(), "hup": str(seen)}})
    box = machine(ssh=fake.words)
    done = subprocess.run(api.ssh_argv(box, "uname -s"), capture_output=True, text=True,
                          timeout=60)
    assert (done.returncode, done.stdout) == (0, "Linux\n")
    assert json.loads(seen.read_text()) == {"ssh": True, "proxy": True}


#: A stand-in ssh that writes the command lines of the supervisor that started it and of
#: the supervisor's other children, the guard among them.
SSH_READS_ITS_SUPERVISOR = """
import json, os, subprocess, sys
parent = os.getppid()
rows = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,args="], capture_output=True,
                      text=True, check=True).stdout.splitlines()
lines = {}
for row in rows:
    pid, ppid, args = row.split(None, 2)
    if int(pid) == parent or (int(ppid) == parent and int(pid) != os.getpid()):
        lines[pid] = args
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    json.dump({"parent": str(parent), "lines": lines}, fh)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the supervisor is POSIX's")
def test_the_supervisor_and_its_guard_start_with_dash_p(tmp_path):
    seen = tmp_path / "seen.json"
    ssh = script(tmp_path, "reading_ssh.py", SSH_READS_ITS_SUPERVISOR)
    done = subprocess.run(api.ssh_argv(machine(ssh=[sys.executable, ssh, str(seen)]), "x"),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    read = json.loads(seen.read_text())
    helper = "-P -m moxi_machines._ssh_session "
    supervisor = read["lines"].pop(read["parent"])
    assert helper in supervisor and "--guard" not in supervisor
    assert [helper in line for line in read["lines"].values()
            if "--guard" in line] == [True]


STUCK_JUMP = """
import os, signal, sys, time
signal.signal(signal.SIGHUP, signal.SIG_IGN)
signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
while True:
    time.sleep(1)
"""
SSH_WITH_STUCK_JUMP = """
import os, subprocess, sys, time
jump, ssh_pid_file, jump_pid_file = sys.argv[1:4]
with open(ssh_pid_file, "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
subprocess.Popen([sys.executable, jump, jump_pid_file])
while not os.path.exists(jump_pid_file):
    time.sleep(0.02)
sys.stderr.write("ssh: silent end timed out\\n")
sys.stderr.flush()
sys.exit(255)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups and signals")
def test_a_jump_that_never_ends_is_bounded_after_ssh_exits(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "SSH_END_GRACE_S", 0.2)
    ssh_pid_file = tmp_path / "ssh.pid"
    jump_pid_file = tmp_path / "jump.pid"
    jump = script(tmp_path, "stuck_jump.py", STUCK_JUMP)
    ssh = script(tmp_path, "stuck_ssh.py", SSH_WITH_STUCK_JUMP)
    box = machine(ssh=[sys.executable, ssh, jump, str(ssh_pid_file), str(jump_pid_file)])
    started = time.monotonic()
    child = subprocess.Popen(api.ssh_argv(box, "x"), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, process_group=0)
    try:
        _out, err = child.communicate(timeout=5)
    finally:
        end_group(child.pid)
        if ssh_pid_file.exists():
            end_group(int(ssh_pid_file.read_text()))
    assert child.returncode == 255
    assert err.strip() == "ssh: silent end timed out"
    assert time.monotonic() - started < 2


INTERRUPT_JUMP = """
import os, signal, sys, time
pid_file, goodbye, carried, interrupted = map(str, sys.argv[1:5])
signal.signal(signal.SIGHUP, signal.SIG_IGN)
signal.signal(signal.SIGINT, lambda *_: open(interrupted, "w").close())
with open(pid_file, "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
deadline = time.monotonic() + 30
while not os.path.exists(goodbye) and time.monotonic() < deadline:
    time.sleep(0.02)
if os.path.exists(goodbye):
    open(carried, "w").close()
"""
SSH_WITH_INTERRUPT_JUMP = """
import os, signal, subprocess, sys, time
jump, ssh_pid_file, jump_pid_file, goodbye, carried, interrupted = sys.argv[1:7]
def stop(*_):
    open(goodbye, "w").close()
    os._exit(130)
signal.signal(signal.SIGINT, stop)
with open(ssh_pid_file, "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
subprocess.Popen([sys.executable, jump, jump_pid_file, goodbye, carried, interrupted])
while not os.path.exists(jump_pid_file):
    time.sleep(0.02)
while True:
    time.sleep(1)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups and signals")
def test_a_terminal_interrupt_reaches_ssh_before_its_jump(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "SSH_END_GRACE_S", 1)
    ssh_pid_file = tmp_path / "ssh.pid"
    jump_pid_file = tmp_path / "jump.pid"
    goodbye = tmp_path / "goodbye"
    carried = tmp_path / "carried"
    interrupted = tmp_path / "jump-interrupted"
    jump = script(tmp_path, "interrupt_jump.py", INTERRUPT_JUMP)
    ssh = script(tmp_path, "interrupt_ssh.py", SSH_WITH_INTERRUPT_JUMP)
    box = machine(ssh=[sys.executable, ssh, jump, str(ssh_pid_file), str(jump_pid_file),
                       str(goodbye), str(carried), str(interrupted)])
    child = subprocess.Popen(api.ssh_argv(box, "x"), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, process_group=0)
    try:
        wait_for_pid(ssh_pid_file)
        wait_for_pid(jump_pid_file)
        os.killpg(child.pid, signal.SIGINT)
        child.communicate(timeout=5)
    finally:
        end_group(child.pid)
        if ssh_pid_file.exists():
            end_group(int(ssh_pid_file.read_text()))
    assert child.returncode == 130
    assert carried.exists()
    assert not interrupted.exists()


KILLED_JUMP = """
import os, signal, sys, time
pid_file, goodbye, carried, signalled, stuck = sys.argv[1:6]
signal.signal(signal.SIGHUP, signal.SIG_IGN)
signal.signal(signal.SIGTERM, lambda *_: open(signalled, "w").close())
with open(pid_file + ".new", "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
os.rename(pid_file + ".new", pid_file)
while stuck == "stuck" or not os.path.exists(goodbye):
    time.sleep(0.02)
open(carried, "w").close()
"""
KILLED_SSH = """
import os, signal, subprocess, sys, time
jump, leaves, ssh_pid_file, jump_pid_file, goodbye = sys.argv[1:6]
def stop(*_):
    open(goodbye, "w").close()
    os._exit(255)
signal.signal(signal.SIGTERM, stop)
subprocess.Popen([sys.executable, jump, *sys.argv[4:9]])
while not os.path.exists(jump_pid_file):
    time.sleep(0.02)
with open(ssh_pid_file + ".new", "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
os.rename(ssh_pid_file + ".new", ssh_pid_file)
if leaves == "leaves":
    sys.exit(0)
while True:
    time.sleep(1)
"""


def kill_supervisor(tmp_path: Path, *, group: bool, stuck: bool = False,
                    leaves: bool = False) -> float:
    """SIGKILL the supervisor of a running session, alone or with its process group, and
    return how long ssh and its jump took to go. `stuck`: the jump never ends by itself;
    `leaves`: ssh has exited by then, so only its jump is left."""
    names = ("ssh.pid", "jump.pid", "goodbye", "carried", "signalled")
    files = [str(tmp_path / name) for name in names]
    box = machine(ssh=[sys.executable, script(tmp_path, "killed_ssh.py", KILLED_SSH),
                       script(tmp_path, "killed_jump.py", KILLED_JUMP),
                       "leaves" if leaves else "stays", *files,
                       "stuck" if stuck else "ends"])
    child = subprocess.Popen(api.ssh_argv(box, "x"), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             process_group=0)
    ssh_pid = None
    try:
        ssh_pid = wait_for_pid(tmp_path / "ssh.pid")
        ssh = proc.identity(ssh_pid)
        jump = proc.identity(wait_for_pid(tmp_path / "jump.pid"))
        assert jump is not None
        if leaves:
            while ssh is not None and proc.alive(ssh):
                time.sleep(0.02)
        else:
            assert ssh is not None
        assert child.poll() is None
        started = time.monotonic()
        if group:
            os.killpg(child.pid, signal.SIGKILL)
        else:
            os.kill(child.pid, signal.SIGKILL)
        child.wait(timeout=5)
        left = [one for one in (ssh, jump) if one is not None]
        while any(proc.alive(one) for one in left):
            assert time.monotonic() - started < 10, "ssh or its jump is still running"
            time.sleep(0.02)
        return time.monotonic() - started
    finally:
        end_group(child.pid)
        if ssh_pid is not None:
            end_group(ssh_pid)
        child.wait(timeout=5)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups and signals")
@pytest.mark.parametrize("group", [False, True], ids=["alone", "group"])
def test_a_killed_supervisor_has_ssh_say_goodbye_through_its_jump(tmp_path, group):
    took = kill_supervisor(tmp_path, group=group)
    assert (tmp_path / "carried").exists()
    assert not (tmp_path / "signalled").exists()
    assert took < api.SSH_END_GRACE_S


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups and signals")
@pytest.mark.parametrize("leaves", [False, True], ids=["ssh-running", "ssh-exited"])
@pytest.mark.parametrize("group", [False, True], ids=["alone", "group"])
def test_a_killed_supervisor_leaves_no_stuck_jump(tmp_path, monkeypatch, group, leaves):
    # Long enough that the supervisor is still in its own grace when it is killed.
    monkeypatch.setattr(probe, "SSH_END_GRACE_S", 1.5)
    took = kill_supervisor(tmp_path, group=group, stuck=True, leaves=leaves)
    assert (tmp_path / "signalled").exists()
    # The grace, then at most a second from SIGTERM to SIGKILL, and room for a busy host.
    assert took < 1.5 + 1 + 2


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX execute permission")
def test_a_client_file_that_cannot_be_run_does_not_answer(tmp_path):
    client = tmp_path / "ssh"
    client.write_text("#!/bin/sh\nexit 0\n")
    found = api.check(machine(ssh=[str(client)]))
    assert not found.answered and found.reason.startswith("no ssh client here")


# --- check -----------------------------------------------------------------------------

def checked(tmp_path, answer, **table):
    fake = FakeSsh(tmp_path, {"box-a": answer})
    box = machine(ssh=fake.words, **table)
    return box, api.check(box), fake


def test_a_linux_machine_answers_with_its_system_shell_and_moxi(tmp_path):
    box, found, fake = checked(tmp_path, linux("0.1.12"))
    assert (found.asked, found.answered, found.ok) == (True, True, True)
    assert (found.seen_os, found.seen_shell, found.moxi_version) == ("linux", "posix",
                                                                    "0.1.12")
    assert found.differs == () and found.reason is None and found.duration_s >= 0
    commands = [call[-1] for call in fake.calls()]
    assert commands == [probe.SHELL_PROBE, "uname -s", "moxi --version"]
    assert fake.calls()[0][:8] == ["-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                                   "-o", "ControlMaster=no", "-o"]
    assert probe.line(box, found).startswith("box-a: answers in ")
    assert probe.line(box, found).endswith(": Linux, posix shell, moxi 0.1.12")


def test_powershell_is_read_and_asks_no_uname(tmp_path):
    box, found, fake = checked(tmp_path, powershell(), os="windows", shell="powershell")
    assert (found.seen_os, found.seen_shell, found.ok) == ("windows", "powershell", True)
    assert found.moxi_version is None
    assert found.moxi_reason.startswith("no Moxi at 'moxi': moxi : The term 'moxi' is not")
    assert [call[-1] for call in fake.calls()] == [probe.SHELL_PROBE, "moxi --version"]
    assert "Windows, PowerShell, no Moxi at 'moxi'" in probe.line(box, found)


def test_cmd_is_read(tmp_path):
    _, found, _ = checked(tmp_path, cmd("0.2.0"), os="windows")
    assert (found.seen_os, found.seen_shell, found.moxi_version, found.ok) == (
        "windows", "cmd", "0.2.0", True)


def test_fish_reads_as_posix(tmp_path):
    _, found, _ = checked(tmp_path, {"shell": "fish", "system": "Darwin", "moxi": None},
                          os="macos")
    assert (found.seen_os, found.seen_shell, found.ok) == ("macos", "posix", True)
    assert found.moxi_reason == "no Moxi at 'moxi': fish: Unknown command: moxi"


def test_a_posix_shell_on_windows_reads_as_windows(tmp_path):
    answer = {"shell": "posix", "system": "MINGW64_NT-10.0-19045", "moxi": None}
    _, found, _ = checked(tmp_path, answer, os="windows", shell="posix")
    assert (found.seen_os, found.seen_shell, found.ok) == ("windows", "posix", True)


def test_a_different_system_or_shell_fails_and_no_moxi_does_not(tmp_path):
    box, found, _ = checked(tmp_path, linux(None), os="macos")
    assert found.answered and not found.ok
    assert found.differs == (("os", "linux", "macos"),)
    assert probe.line(box, found).endswith(
        "but differs from the record: its system is linux, the record says macos; fix: "
        "moxi machines set box-a --os linux")
    win, found, _ = checked(tmp_path, powershell(), os="windows")
    assert found.differs == (("shell", "powershell", "cmd"),)
    assert probe.line(win, found).endswith("fix: moxi machines set box-a --shell powershell")


@pytest.mark.parametrize("fail, start, fix", [
    ("key", "ssh refused the key: tester@box-a: Permission denied", "ssh agent"),
    ("hostkey", "ssh refused the host: Host key verification failed.",
     "run ssh box-a once by hand"),
    ("connect", "ssh could not reach box-a: ssh: connect to host box-a port 22",
     "moxi machines set box-a --host <host>"),
])
def test_each_ssh_failure_is_a_machine_that_does_not_answer(tmp_path, fail, start, fix):
    box, found, fake = checked(tmp_path, {"fail": fail})
    assert (found.asked, found.answered, found.ok) == (True, False, False)
    assert found.reason.startswith(start) and fix in found.fix
    assert len(fake.calls()) == 1
    assert probe.line(box, found).startswith(f"box-a: doesn't answer: {start}")


def test_a_client_that_will_not_start_does_not_answer(tmp_path):
    box = machine(ssh=[str(tmp_path / "no-such-ssh")])
    found = api.check(box)
    assert not found.answered and found.reason.startswith("no ssh client here")
    assert "moxi machines set box-a --ssh" in found.fix


def test_the_bound_ends_a_hung_session(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "END_AFTER_S", 0.5)
    started = time.monotonic()
    _, found, _ = checked(tmp_path, {"hang": True}, connect_timeout_s=0.2)
    assert time.monotonic() - started < 20
    assert not found.answered and found.reason == "no answer in 0.7 s"
    assert "moxi machines set box-a --host" in found.fix


def test_a_session_past_its_bound_has_its_ssh_asked_to_end_alone_first(tmp_path,
                                                                        monkeypatch):
    asked = []

    def run(argv, **options):
        asked.append(options)
        raise subprocess.TimeoutExpired(argv, options["timeout_s"])

    monkeypatch.setattr(probe.proc, "run", run)
    _, found, _ = checked(tmp_path, linux(), connect_timeout_s=2)
    assert found.reason == "no answer in 17 s"
    assert asked == [{"timeout_s": 17.0, "leader_grace_s": api.SSH_END_GRACE_S}]
    assert api.SSH_END_GRACE_S == 3


def test_a_machine_not_reached_from_here_is_not_asked_and_passes():
    lab = machine("lab-pc", reach="none", os="windows")
    found = api.check(lab)
    assert (found.asked, found.answered, found.ok) == (False, False, True)
    assert probe.line(lab, found) == "lab-pc: not reached from here (reach none); not asked"


def test_machines_are_asked_in_parallel_in_the_order_given(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "END_AFTER_S", 1)
    fake = FakeSsh(tmp_path, {"box-a": {"hang": True}, "box-b": {"hang": True},
                              "box-c": linux()})
    boxes = [machine(name, ssh=fake.words, connect_timeout_s=0.5)
             for name in ("box-a", "box-b", "box-c")]
    started = time.monotonic()
    found = probe.check_many(boxes)
    took = time.monotonic() - started
    assert [f.name for f in found] == ["box-a", "box-b", "box-c"]
    assert [f.answered for f in found] == [False, False, True]
    # Two hung sessions of 1.5 s each, asked one after the other, would take 3 s or more.
    assert took < 2.9


def test_check_writes_nothing(tmp_path):
    fake = FakeSsh(tmp_path, {"box-a": macos()})
    path = write_record(f'[machines.box-a]\nos = "linux"\n{fake.toml()}')
    before = path.read_bytes()
    found = api.check(api.machine("box-a"))
    assert not found.ok and path.read_bytes() == before
