"""Reaching a machine over ssh: the words of a session, why one failed, and the check.

Every ssh session Moxi opens to a machine of the record is built by `ssh_argv`, and every
failure to reach one is read by `unreached`, so the reason and the fix read the same
wherever a session is opened. `check(machine)` asks one machine in up to three sessions,
one after another:

1. the shell, far command `echo %OS% $PSVersionTable.PSVersion.Major`: cmd prints
   `Windows_NT`, PowerShell prints `%OS%` then a line of digits, and a POSIX shell prints
   neither (fish prints `%OS%` alone, and reads as POSIX);
2. the system, far command `uname -s`, on a POSIX shell only: PowerShell and cmd mean
   Windows;
3. Moxi there, far command `<moxi> --version`.

A session that ends with ssh's own failure (exit 255) or gives no answer within
`connect_timeout_s` plus `END_AFTER_S` means the machine doesn't answer, and the steps
after it don't run. `check_many` asks several machines at once, at most `PARALLEL`.

A far session stays open until the far sshd hears that ssh has ended. ssh says so in its
last bytes, which a ProxyCommand jump (an ssh of its own) still has to carry when ssh
exits, so `ssh_argv` gives the jump a bounded grace to finish those bytes. An ssh that
must be stopped is signalled alone first, so the jump still gets that grace.

Nothing here reads or sets the environment ssh runs in: the ssh agent and the user's ssh
config are the user's own.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from moxi import proc

from .record import CMD, LINUX, MACOS, POSIX, POWERSHELL, WINDOWS, Machine

#: ssh's exit status when ssh itself failed, not the far command.
SSH_FAILED = 255
#: How long past `connect_timeout_s` a session may run before it is ended, in seconds.
END_AFTER_S = 15
#: How long, in seconds, Moxi lets an ssh it must stop end by itself, with the jump it goes
#: through, before anything stronger.
SSH_END_GRACE_S = 3
#: The most machines `check_many` asks at once.
PARALLEL = 8
#: The far command whose answer tells the three shells apart.
SHELL_PROBE = "echo %OS% $PSVersionTable.PSVersion.Major"
#: The far command that names a POSIX shell's system.
SYSTEM_PROBE = "uname -s"
#: How each shell is named in a line a person reads.
SHELL_NAMES = {POSIX: "posix shell", POWERSHELL: "PowerShell", CMD: "cmd"}
#: How each system is named in a line a person reads.
SYSTEM_NAMES = {LINUX: "Linux", MACOS: "macOS", WINDOWS: "Windows"}
_DIGITS = re.compile(r"\d+")
_VERSION = re.compile(r"moxi (\S+)")


@dataclass(frozen=True)
class Unreached:
    """Why a session to a machine failed (`reason`) and what fixes it (`fix`)."""

    reason: str
    fix: str


@dataclass(frozen=True)
class Checked:
    """What `check` found on one machine.

    `asked` is False for a machine with `reach = "none"`, which is never asked and passes.
    `answered` says whether its ssh sessions reached it; when it didn't, `reason` and `fix`
    say why (both None otherwise). `seen_os` and `seen_shell` are what it answered,
    `moxi_version` the version of Moxi there (None with no Moxi there, `moxi_reason`
    then saying why). `differs` holds `(key, seen, recorded)` for each of `os` and `shell`
    the machine answered differently from the record. `ok` is whether the check passed:
    not asked, or answered with the recorded system and shell. `duration_s` is how long
    the first session took, None when none ran."""

    name: str
    asked: bool
    answered: bool
    reason: str | None = None
    fix: str | None = None
    seen_os: str | None = None
    seen_shell: str | None = None
    moxi_version: str | None = None
    moxi_reason: str | None = None
    differs: tuple[tuple[str, str, str], ...] = ()
    ok: bool = True
    duration_s: float | None = None

    def as_dict(self) -> dict:
        """The fields, as `--json` prints them."""
        return {"name": self.name, "asked": self.asked, "answered": self.answered,
                "reason": self.reason, "fix": self.fix, "seen_os": self.seen_os,
                "seen_shell": self.seen_shell, "moxi_version": self.moxi_version,
                "moxi_reason": self.moxi_reason,
                "differs": [{"key": key, "seen": seen, "recorded": recorded}
                            for key, seen, recorded in self.differs],
                "ok": self.ok, "duration_s": self.duration_s}


def _no_ssh(machine: Machine) -> ValueError:
    return ValueError(f"machine {machine.name} has reach none: Moxi doesn't reach it from "
                      "here")


def ssh_argv(machine: Machine, command: str, *, options: Sequence[str] = ()) -> list[str]:
    """The words of one ssh session to `machine` running `command` there: its `ssh` words
    as given, `-T`, `BatchMode=yes`, `ConnectTimeout` (`connect_timeout_s` rounded up, at
    least 1), `ControlMaster=no` and `ControlPath=none`, then each of `options` (a
    `Key=value` string) as one more `-o`, then its `host` and `command`. Raises
    `ValueError` for a machine with `reach = "none"`.

    On Linux and macOS those words come after a small Python supervisor. It starts ssh
    with SIGHUP ignored in a process group of its own, which the ProxyCommand inherits.
    Once ssh exits, the supervisor gives that group `SSH_END_GRACE_S` to carry ssh's
    goodbye, then ends any survivor. An interrupt reaches ssh alone first, so the jump
    can still carry the goodbye. A supervisor killed outright, alone or with its process
    group, has ssh and its jump ended the same way, in the same time. A client that can't be run here gets no supervisor, so
    starting it raises `OSError`, which `unreached` reads."""
    if not machine.by_ssh:
        raise _no_ssh(machine)
    connect_s = max(1, math.ceil(float(machine.connect_timeout_s)))
    argv = [*machine.ssh, "-T", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={connect_s}",
            "-o", "ControlMaster=no", "-o", "ControlPath=none"]
    for option in options:
        argv += ["-o", option]
    argv += [machine.host, command]
    if sys.platform == "win32" or shutil.which(machine.ssh[0]) is None:
        return argv
    return [sys.executable, "-P", "-m", "moxi_machines._ssh_session",
            str(SSH_END_GRACE_S), *argv]


def client_found(machine: Machine) -> bool:
    """Whether `machine`'s ssh client, its first `ssh` word, is on `PATH` or an existing
    file here. False for a machine with `reach = "none"`."""
    if not machine.by_ssh:
        return False
    client = machine.ssh[0]
    return shutil.which(client) is not None or os.path.isfile(client)


def client_fix(machine: Machine) -> str:
    """The fix for a machine whose ssh client isn't here."""
    install = ("install the OpenSSH Client optional feature (Settings, Optional features)"
               if sys.platform == "win32" else "install OpenSSH's client")
    return f"{install}, or moxi machines set {machine.name} --ssh <the client's path>"


def _words(stderr: str) -> str:
    return " ".join(line.strip() for line in (stderr or "").splitlines() if line.strip())


def unreached(machine: Machine, *, stderr: str = "", error: OSError | None = None
              ) -> Unreached:
    """Why a session to `machine` failed, from what ssh wrote to stderr, or from `error`,
    the `OSError` that kept the client from starting. ssh's own words are given whole; a
    client that won't start, a refused key and a host key never accepted each get a fix of
    their own, and any other failure's fix names `moxi machines set`."""
    if not machine.by_ssh:
        raise _no_ssh(machine)
    host = machine.host
    if error is not None:
        return Unreached(f"no ssh client here: {machine.ssh[0]!r} could not start ({error})",
                         client_fix(machine))
    said = _words(stderr)
    if "Permission denied" in said:
        return Unreached(f"ssh refused the key: {said}",
                         "with BatchMode ssh can't ask for a passphrase: load the key into "
                         "your ssh agent and run this where the agent is reachable "
                         "(SSH_AUTH_SOCK on Linux and macOS, the ssh-agent service on "
                         "Windows), or give the machine a key that needs none")
    if "Host key verification failed" in said:
        return Unreached(f"ssh refused the host: {said}",
                         f"this machine has never accepted its host key: run ssh {host} "
                         "once by hand and accept it")
    return Unreached(f"ssh could not reach {host}: {said or 'it said nothing'}",
                     f"check that ssh {host} works here with no prompt, or moxi machines "
                     f"set {machine.name} --host <host>")


class _Gone(Exception):
    """A session that reached nothing: the reason and fix in `.unreached`."""

    def __init__(self, found: Unreached):
        super().__init__(found.reason)
        self.unreached = found


def bound_s(machine: Machine) -> float:
    """How long one session to `machine` may run before it is ended, in seconds."""
    return float(machine.connect_timeout_s) + END_AFTER_S


def _session(machine: Machine, command: str) -> tuple[subprocess.CompletedProcess, float]:
    """One session to `machine`, its result and how long it took. Raises `_Gone` when
    it reached nothing. One that outruns its bound has its ssh signalled alone first, so
    the far session closes too."""
    bound = bound_s(machine)
    started = time.monotonic()
    try:
        done = proc.run(ssh_argv(machine, command), timeout_s=bound,
                        leader_grace_s=SSH_END_GRACE_S)
    except OSError as exc:
        raise _Gone(unreached(machine, error=exc)) from None
    except subprocess.TimeoutExpired:
        raise _Gone(Unreached(f"no answer in {bound:g} s",
                              unreached(machine).fix)) from None
    took = time.monotonic() - started
    out = _text(done.stdout)
    err = _text(done.stderr)
    done = subprocess.CompletedProcess(done.args, done.returncode, out, err)
    if done.returncode == SSH_FAILED:
        raise _Gone(unreached(machine, stderr=err))
    return done, took


def _text(data) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data


def read_shell(stdout: str) -> str:
    """The shell that answered `SHELL_PROBE` with `stdout`."""
    if "Windows_NT" in stdout:
        return CMD
    lines = [line.strip() for line in stdout.splitlines()]
    if "%OS%" in lines and any(_DIGITS.fullmatch(line) for line in lines):
        return POWERSHELL
    return POSIX


def read_system(stdout: str) -> str | None:
    """The system `uname -s` named with `stdout`, or None for one this doesn't know."""
    word = stdout.strip().split()[0] if stdout.strip() else ""
    if word == "Linux":
        return LINUX
    if word == "Darwin":
        return MACOS
    if word.upper().startswith(("MINGW", "MSYS", "CYGWIN")):
        return WINDOWS
    return None


def check(machine: Machine) -> Checked:
    """Ask `machine` whether it answers, and with what system, shell and Moxi. Never
    raises for a machine that doesn't answer; a machine with `reach = "none"` is not
    asked and passes."""
    if not machine.by_ssh:
        return Checked(machine.name, asked=False, answered=False)
    took = None
    try:
        done, took = _session(machine, SHELL_PROBE)
        shell = read_shell(done.stdout)
        seen_os = WINDOWS
        if shell == POSIX:
            done, _ = _session(machine, SYSTEM_PROBE)
            seen_os = read_system(done.stdout)
        done, _ = _session(machine, f"{machine.moxi} --version")
    except _Gone as exc:
        return Checked(machine.name, asked=True, answered=False,
                       reason=exc.unreached.reason, fix=exc.unreached.fix, ok=False,
                       duration_s=took)
    version = None
    moxi_reason = None
    first = done.stdout.strip().splitlines()[0] if done.stdout.strip() else ""
    found = _VERSION.match(first)
    if done.returncode == 0 and found:
        version = found.group(1)
    else:
        last = [line.strip() for line in done.stderr.splitlines() if line.strip()]
        moxi_reason = f"no Moxi at {machine.moxi!r}" + (f": {last[-1]}" if last else "")
    differs = tuple((key, seen, recorded) for key, seen, recorded in
                    (("os", seen_os or "unknown", machine.os),
                     ("shell", shell, machine.shell)) if seen != recorded)
    return Checked(machine.name, asked=True, answered=True, seen_os=seen_os,
                   seen_shell=shell, moxi_version=version, moxi_reason=moxi_reason,
                   differs=differs, ok=not differs, duration_s=took)


def check_many(machines: Sequence[Machine], *,
               on_checked: Callable[[Checked], None] | None = None) -> list[Checked]:
    """`check` of each machine, at most `PARALLEL` at once, in the order given.
    `on_checked` is called with each result as it comes."""
    if not machines:
        return []
    with ThreadPoolExecutor(max_workers=min(PARALLEL, len(machines))) as pool:
        futures = [pool.submit(check, machine) for machine in machines]
        results = []
        for future in futures:
            result = future.result()
            if on_checked is not None:
                on_checked(result)
            results.append(result)
    return results


def differs_fix(machine: Machine, checked: Checked) -> str:
    """The command that makes the record say what `machine` answered."""
    flags = " ".join(f"--{key} {seen}" for key, seen, _ in checked.differs
                     if seen != "unknown")
    return f"moxi machines set {machine.name} {flags}".rstrip()


def line(machine: Machine, checked: Checked) -> str:
    """`check`'s one line for `machine`."""
    name = machine.name
    if not checked.asked:
        return f"{name}: not reached from here (reach none); not asked"
    if not checked.answered:
        return f"{name}: doesn't answer: {checked.reason}; fix: {checked.fix}"
    seen = (f"{SYSTEM_NAMES.get(checked.seen_os, 'an unknown system')}, "
            f"{SHELL_NAMES[checked.seen_shell]}, "
            + (f"moxi {checked.moxi_version}" if checked.moxi_version
               else checked.moxi_reason))
    took = f"answers in {checked.duration_s:.1f} s"
    if not checked.differs:
        return f"{name}: {took}: {seen}"
    said = ", ".join(f"its {'system' if key == 'os' else key} is {seen_value}, the "
                     f"record says {recorded}" for key, seen_value, recorded in
                     checked.differs)
    return (f"{name}: {took}, but differs from the record: {said}; fix: "
            f"{differs_fix(machine, checked)}")


__all__ = ["SSH_FAILED", "END_AFTER_S", "SSH_END_GRACE_S", "PARALLEL", "SHELL_PROBE",
           "SYSTEM_PROBE", "SHELL_NAMES", "SYSTEM_NAMES", "Unreached", "Checked", "ssh_argv",
           "client_found", "client_fix", "unreached", "bound_s", "read_shell",
           "read_system", "check", "check_many", "differs_fix", "line"]
