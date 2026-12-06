"""The scope-leave guard (`launcher.scope-leave`): an agent's shell call that would start
work outside a Moxi scope on purpose is refused, as far as a reader of the call's text
can see it; what the reader can't see runs.

**What it covers.** Claude Code's `Bash` and `PowerShell` tools and Codex's `Bash`, on the
main loop and in subagents, as the wake guard does. turns' case-blind pre-filter
(`MATCH`) passes only a command holding `systemd-run`, `systemctl`, a word ending in `sh`
(`ssh`, `bash`, `x.sh`, `pwsh`), `source`, `ps1` or a dot and a blank, so other calls
never reach the judge.

**What it refuses**, each with its own sentence saying why and how to keep the work under
its cap:

- `systemd-run --user` (a scope, a service or a timer) whose slice, the last
  `--slice` or `--property Slice=` given, is not a `moxi-*.slice`, or that names none
  (`SYSTEMD_RUN`);
- `systemctl --user` `start`, `restart`, `try-restart`, `reload-or-restart` or
  `try-reload-or-restart`, or `enable` or `reenable` with `--now`, of a unit whose name
  doesn't start with `moxi-` (`SYSTEMCTL`);
- `ssh` to this machine (`SSH`): a loopback name or address (`localhost`, a name ending
  in `.localhost`, `127.*`, `::1`), this machine's host name, a name whose first label is
  its short host name, or one of its own addresses.

A `--host` or `--machine` naming another machine or a container sends the command there,
so it passes; so does `ssh` to another machine, whose command runs there.

**Which commands it reads** (`refusal`). turns' shell reader reads the command, as
PowerShell for Claude's `PowerShell` tool and Codex's `Bash` on Windows and as `sh`
otherwise. Every command `read_shell` gives is read from its command word
(`command_word_index`, past assignments and the wrappers turns names); so is the text of
each substitution in it and each script it hands a shell (`shell_scripts`: a `-c`
argument, a heredoc, literal text piped in), the command a starter the person guard reads
hands on (`uv run`, `xargs`, `flock`, `tmux new-window` and the rest of its `STARTERS`
but `ssh` and `machinectl`), and a script file it runs: a file given to `sh`, `bash` and
the other shells, to `source` or `.`, or to `pwsh -File`, and a command word that is a
path ending in `.sh` or `.ps1`, opened from the call's folder when its path is relative,
up to `SCRIPT_MAX_BYTES`. All of it is read three levels deep at most (`SCRIPT_DEPTH`).

**What it can't read, so lets run.** A script it doesn't open: past its depth, written
in the same call (it reads the file as it is before the call runs), not yet on disk,
larger than `SCRIPT_MAX_BYTES`, found on `PATH`, or run by a path with no `.sh` or `.ps1`
and no shell named. `python -c`, `node -e` and any program in another language that starts processes
itself. A command built at run time: `eval`, a value (`$SLICE`, `$(hostname)`), an
alias or a function. An option a table doesn't name, a host an ssh config maps to this
machine, a compiled program, and anything run outside a tool call (a git hook, a
Makefile rule). So it turns away the plain cases, not a determined agent.

**On** only where the launcher's setting `scope_guard.enabled` is true: turns reads it
through the guard's `switch` at the endpoint's start and at each session's start. A
judge that breaks or runs late lets the call through (`on_error = "allow"`).

Importing this module imports the standard library, `moxi_launcher.wake` and
`moxi_launcher.person_guard` (with the harness catalog it reads); turns and psutil load
at the first call that needs them.
"""

from __future__ import annotations

import ipaddress
import os
import shlex
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import person_guard
from .wake import CALLS, SCRIPT_DEPTH, WINDOWS, _command_words, _subs, _turns

#: The guard's name in the launcher's `GUARDS`, its id, and the setting that turns it on.
NAME = "scope-leave"
GUARD_ID = f"launcher.{NAME}"
SETTING = "scope_guard.enabled"
#: turns' pre-filter, read case-blind: a word the judge could refuse on or a script file
#: it could open.
MATCH = {"command": r"systemd-run|systemctl|sh\b|source|ps1|\.\s"}
#: The judge's bound, in milliseconds (clamped to turns' `guards.max_wait_ms`).
DEADLINE_MS = 2000
#: The largest script file the guard opens, in bytes; a larger one isn't read.
SCRIPT_MAX_BYTES = 256 * 1024

#: The words a refused call reads, one per kind of command.
SYSTEMD_RUN = (
    "This call runs systemd-run --user outside a Moxi slice, so it did not run: what it "
    "starts would leave the memory cap this session runs under. Run the command in the "
    "call itself, where it stays under the cap. If it needs a unit of its own, put it in "
    "a Moxi slice: systemd-run --user --scope --slice=moxi-tests.slice -- COMMAND.")
SYSTEMCTL = (
    "This call starts a user unit that isn't Moxi's (systemctl --user start), so it did "
    "not run: the unit's work would run outside the memory cap this session runs under. "
    "Run the work in the call itself, where it stays under the cap, or ask the operator "
    "to start the unit.")
SSH = (
    "This call runs ssh to this machine, so it did not run: what ssh starts here runs "
    "outside the memory cap this session runs under. Run the command in the call "
    "itself, where it stays under the cap. ssh to another machine is not refused.")

_POWERSHELL_TOOLS = frozenset({"PowerShell"})
#: The programs whose `--user` units the guard reads, and the one whose host it reads.
_SYSTEMD_RUN, _SYSTEMCTL, _SSH = "systemd-run", "systemctl", "ssh"
#: systemctl's verbs that start a unit, and those that start it with `--now`.
_START_VERBS = frozenset({"start", "restart", "try-restart", "reload-or-restart",
                          "try-reload-or-restart"})
_NOW_VERBS = frozenset({"enable", "reenable"})
#: systemctl's options that take a value, long and short, as its manual gives them.
_SYSTEMCTL_VALUED = frozenset({
    "--type", "--property", "--state", "--job-mode", "--kill-whom", "--kill-value",
    "--signal", "--what", "--host", "--machine", "--lines", "--output", "--root",
    "--image", "--image-policy", "--when", "--message", "--timestamp", "--drop-in",
    "--preset-mode", "--check-inhibitors", "--boot-loader-menu", "--boot-loader-entry",
    "--reboot-argument", "--legend"})
_SYSTEMCTL_SHORT_VALUED = frozenset("tpPsHMno")
#: The starters whose handed command runs on another machine or in a container.
_ELSEWHERE = frozenset({_SSH, "machinectl"})
#: The `sh`-family shells a script file is given to, and PowerShell's two names.
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "mksh", "ash"})
_POWERSHELLS = frozenset({"pwsh", "powershell"})
#: A shell's long options that take a value.
_SHELL_VALUED = frozenset({"--rcfile", "--init-file"})
#: Loopback names that aren't addresses.
_LOOPBACK_NAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost",
                             "ip6-loopback"})
#: Characters that make a word a value the guard can't read: a substitution's NUL, a
#: value, a backtick and a glob.
_UNREAD = frozenset("\0$`*?[")


@dataclass(frozen=True)
class Machine:
    """This machine as the guard reads ssh's host against it: its host names in lower
    case, their first labels, and its own addresses."""

    names: frozenset[str] = frozenset()
    short_names: frozenset[str] = frozenset()
    addresses: frozenset[str] = frozenset()


def this_machine() -> Machine:
    """This machine's host names and its interfaces' addresses, as far as they read."""
    import platform
    import socket

    names = {name.casefold().rstrip(".") for name in (socket.gethostname(), platform.node())
             if name}
    addresses: set[str] = set()
    try:
        import psutil

        for found in psutil.net_if_addrs().values():
            for address in found:
                if address.family in (socket.AF_INET, socket.AF_INET6):
                    addresses.add(address.address.split("%", 1)[0].casefold())
    except Exception:  # noqa: BLE001 - addresses that can't be read leave the names
        pass
    return Machine(frozenset(names), frozenset(name.split(".", 1)[0] for name in names),
                   frozenset(addresses))


def judge(call: Any) -> Any:
    """turns' judge for `launcher.scope-leave`: None, or turns' `Deny(reason)`."""
    reason = decide(call)
    if reason is None:
        return None
    from moxi import modules

    return modules.load("turns").api.Deny(reason)


def decide(call: Any, *, system: str | None = None,
           machine: Machine | None = None) -> str | None:
    """The refusal for `call`, or None to let it run. `system` is the platform as
    `sys.platform` names it, this one's when None; `machine` is this machine, read when
    an ssh host needs it when None."""
    tool, harness = getattr(call, "tool", None), getattr(call, "harness", None)
    if tool not in CALLS.get(harness, ()):
        return None
    tool_input = getattr(call, "input", None) or {}
    command = tool_input.get("command") if isinstance(tool_input, Mapping) else None
    if not isinstance(command, str):
        return None
    system = system or sys.platform
    powershell = tool in _POWERSHELL_TOOLS or (harness == "codex" and system == WINDOWS)
    cwd = getattr(call, "cwd", None)
    return refusal(command, powershell=powershell, cwd=cwd if isinstance(cwd, str) else None,
                   machine=machine)


def refusal(command: str, *, powershell: bool = False, cwd: str | None = None,
            machine: Machine | None = None) -> str | None:
    """The refusal for `command`, read as PowerShell with `powershell` and as `sh`
    otherwise, or None when nothing in it leaves a Moxi scope as far as it reads. `cwd`
    is the folder a relative script path is opened from; with none, such a script isn't
    opened."""
    return _Reader(cwd, machine).read(command, "powershell" if powershell else "sh",
                                      SCRIPT_DEPTH)


class _Reader:
    """One call's read: its folder, and this machine once an ssh host asks for it."""

    def __init__(self, cwd: str | None, machine: Machine | None) -> None:
        self.cwd = cwd
        self._machine = machine

    def machine(self) -> Machine:
        if self._machine is None:
            self._machine = this_machine()
        return self._machine

    def read(self, text: str, dialect: str, depth: int) -> str | None:
        turns = _turns()
        if turns is None:
            return None
        shell = turns.read_shell(text, dialect=dialect)
        scripts = turns.shell_scripts(shell, dialect=dialect) if depth > 0 else ()
        for index, command in enumerate(shell.commands):
            reason = self.command(_command_words(command, dialect), dialect, depth)
            if reason is not None:
                return reason
            if depth <= 0:
                continue
            for sub in _subs(command):
                if (reason := self.read(sub, dialect, depth - 1)) is not None:
                    return reason
            for script in scripts:
                if script.command_index == index and \
                        (reason := self.read(script.text, script.dialect, depth - 1)):
                    return reason
        return None

    def command(self, words: Sequence[Any], dialect: str, depth: int) -> str | None:
        """The refusal for one command's words from its command word on."""
        if not words or words[0].is_sub:
            return None
        texts = [word.text for word in words]
        program, rest = person_guard._program(texts[0]), texts[1:]
        if program == _SYSTEMD_RUN and self.systemd_run(rest):
            return SYSTEMD_RUN
        if program == _SYSTEMCTL and self.systemctl(rest):
            return SYSTEMCTL
        if program == _SSH:
            return SSH if self.ssh(rest) else None
        if depth <= 0:
            return None
        script = _script_file(program, texts, dialect)
        if script is not None:
            reason = self.open(*script, depth)
            if reason is not None:
                return reason
        if program in person_guard.STARTERS and program not in _ELSEWHERE:
            handed = person_guard._starter_command(program, rest)
            if handed:
                # One word is a command line the starter gives a shell; more are an argv.
                text = handed[0] if len(handed) == 1 else shlex.join(handed)
                return self.read(text, "sh", depth - 1)
        return None

    def systemd_run(self, rest: Sequence[str]) -> bool:
        """Whether `systemd-run`'s words `rest` start a user unit here outside a Moxi
        slice."""
        parsed = _read_options(rest, person_guard._STARTER_OPTIONS[_SYSTEMD_RUN])
        if parsed is None:
            return False
        flags = parsed[0]
        used = {flag for flag, _ in flags}
        if "--user" not in used or used & {"-h", "--help", "--version"}:
            return False
        if not self.here(_last(flags, {"-H", "--host"}), _last(flags, {"-M", "--machine"})):
            return False
        unit_slice: str | None = None
        for flag, value in flags:
            if flag == "--slice":
                unit_slice = value
            elif flag in ("-p", "--property") and value is not None:
                key, equals, named = value.partition("=")
                if equals and key.strip() == "Slice":
                    unit_slice = named
        if unit_slice is not None and _unread(unit_slice):
            return False
        return not _moxi_slice(unit_slice)

    def systemctl(self, rest: Sequence[str]) -> bool:
        """Whether `systemctl`'s words `rest` start a user unit here that isn't Moxi's."""
        flags: list[tuple[str, str | None]] = []
        operands: list[str] = []
        index = 0
        while index < len(rest):
            word = rest[index]
            if word == "--":
                operands.extend(rest[index + 1:])
                break
            if word.startswith("--"):
                flag, equals, value = word.partition("=")
                if flag in _SYSTEMCTL_VALUED and not equals:
                    index += 1
                    value = rest[index] if index < len(rest) else ""
                flags.append((flag, value if flag in _SYSTEMCTL_VALUED or equals else None))
            elif word.startswith("-") and len(word) > 1:
                for at, letter in enumerate(word[1:], start=2):
                    if letter in _SYSTEMCTL_SHORT_VALUED:
                        value = word[at:]
                        if not value:
                            index += 1
                            value = rest[index] if index < len(rest) else ""
                        flags.append((f"-{letter}", value))
                        break
                    flags.append((f"-{letter}", None))
            else:
                operands.append(word)
            index += 1
        used = {flag for flag, _ in flags}
        if "--user" not in used or not operands:
            return False
        if not self.here(_last(flags, {"-H", "--host"}), _last(flags, {"-M", "--machine"})):
            return False
        verb, units = operands[0], operands[1:]
        if verb not in _START_VERBS and not (verb in _NOW_VERBS and "--now" in used):
            return False
        return any(not _unread(unit) and not unit.startswith("moxi-") for unit in units)

    def ssh(self, rest: Sequence[str]) -> bool:
        """Whether `ssh`'s words `rest` connect to this machine to run something."""
        parsed = _read_options(rest, person_guard._STARTER_OPTIONS[_SSH])
        if parsed is None:
            return False
        flags, at = parsed
        if {flag for flag, _ in flags} & {"-G", "-O", "-V"} or at >= len(rest):
            return False
        host = _ssh_host(rest[at])
        return host is not None and self.local(host)

    def here(self, host: str | None, machine: str | None) -> bool:
        """Whether a systemd tool given `--host` `host` and `--machine` `machine` acts on
        this machine's own user manager."""
        if host is not None and (_unread(host) or not self.local(host.rpartition("@")[2])):
            return False
        if machine is None:
            return True
        return not _unread(machine) and machine.rpartition("@")[2] in ("", ".host")

    def local(self, host: str) -> bool:
        """Whether `host`, a name or an address, is this machine."""
        name = host.strip().strip("[]").casefold().rstrip(".")
        if not name or _unread(name):
            return False
        if name in _LOOPBACK_NAMES or name.endswith(".localhost"):
            return True
        try:
            address = ipaddress.ip_address(name.split("%", 1)[0])
        except ValueError:
            machine = self.machine()
            return name in machine.names or name.split(".", 1)[0] in machine.short_names
        mapped = getattr(address, "ipv4_mapped", None)
        if address.is_loopback or address.is_unspecified or (mapped and mapped.is_loopback):
            return True
        return str(address).casefold() in self.machine().addresses

    def open(self, path_text: str, dialect: str, depth: int) -> str | None:
        """The refusal in the script file `path_text` names, read in `dialect`; None when
        it can't be opened."""
        if _unread(path_text):
            return None
        path = Path(os.path.expanduser(path_text) if path_text.startswith("~") else path_text)
        if not path.is_absolute():
            if not self.cwd:
                return None
            path = Path(self.cwd) / path
        try:
            if not path.is_file():
                return None
            with path.open("rb") as fh:
                data = fh.read(SCRIPT_MAX_BYTES + 1)
        except OSError:
            return None
        if len(data) > SCRIPT_MAX_BYTES:
            return None
        return self.read(data.decode("utf-8", errors="replace"), dialect, depth - 1)


def _script_file(program: str, texts: Sequence[str], dialect: str) -> tuple[str, str] | None:
    """The script file a command runs, and the dialect to read it in, or None."""
    rest = texts[1:]
    if program in _SHELLS:
        index = 0
        while index < len(rest):
            word = rest[index]
            if word == "--":
                index += 1
                break
            if word in _SHELL_VALUED:
                index += 2
                continue
            if word.startswith("--"):
                index += 1
                continue
            if word[:1] in ("-", "+") and len(word) > 1:
                letters = word[1:]
                if "c" in letters or "s" in letters:
                    return None  # a script argument or the shell's input: not a file
                index += 2 if letters[-1] in ("o", "O") else 1
                continue
            break
        return (rest[index], "sh") if index < len(rest) else None
    if program in ("source", ".") and dialect == "sh":
        return (rest[0], "sh") if rest else None
    if program in _POWERSHELLS:
        for index, word in enumerate(rest[:-1]):
            option = word.lstrip("-/").casefold()
            if word[:1] in ("-", "/") and option and "file".startswith(option):
                return rest[index + 1], "powershell"
        return None
    first = texts[0].casefold()
    if "/" not in first and "\\" not in first:
        return None  # a bare name is found on PATH, not in the call's folder
    if first.endswith(".sh"):
        return texts[0], "sh"
    if first.endswith(".ps1"):
        return texts[0], "powershell"
    return None


def _read_options(words: Sequence[str], table: Any) \
        -> tuple[list[tuple[str, str | None]], int] | None:
    """The options before a command's first operand, each with its value or None, and the
    operand's index; None when an option isn't in `table` (person guard's option table)
    or wants a value that isn't there."""
    kind_of = person_guard._option_kind
    flags: list[tuple[str, str | None]] = []
    index = 0
    while index < len(words):
        word = words[index]
        if word == "--" and table.ends_options:
            return flags, index + 1
        if not word.startswith("-") or word == "-":
            return flags, index
        if word.startswith("--") or kind_of(word, table) is not None:
            flag, equals, value = word.partition("=") if word.startswith("--") \
                else (word, "", "")
            kind = kind_of(flag, table)
            if kind is None:
                return None
            if kind == "required-value" and not equals:
                if index + 1 >= len(words):
                    return None
                flags.append((flag, words[index + 1]))
                index += 2
                continue
            flags.append((flag, value if equals else None))
            index += 1
            continue
        if kind_of(word[:2], table) in ("required-value", "optional-attached-value"):
            flags.append((word[:2], word[2:]))
            index += 1
            continue
        if not table.short_clusters:
            return None
        for at, letter in enumerate(word[1:], start=2):
            flag = f"-{letter}"
            kind = kind_of(flag, table)
            if kind is None:
                return None
            if kind == "no-value":
                flags.append((flag, None))
                continue
            if word[at:] or kind == "optional-attached-value":
                flags.append((flag, word[at:] or None))
                break
            if index + 1 >= len(words):
                return None
            index += 1
            flags.append((flag, words[index]))
            break
        index += 1
    return flags, index


def _last(flags: Sequence[tuple[str, str | None]], names: set[str]) -> str | None:
    found = [value for flag, value in flags if flag in names and value is not None]
    return found[-1] if found else None


def _ssh_host(destination: str) -> str | None:
    """The host an ssh destination names (`[user@]host`, `ssh://[user@]host[:port]`),
    or None when it is a value the guard can't read."""
    if _unread(destination.replace("[", "").replace("]", "")):
        return None  # brackets hold an IPv6 address, not a glob
    text = destination
    url = text.casefold().startswith("ssh://")
    if url:
        text = text[len("ssh://"):].split("/", 1)[0]
    text = text.rpartition("@")[2]
    if text.startswith("["):
        return text[1:].split("]", 1)[0]
    if url and text.count(":") == 1:
        text = text.split(":", 1)[0]
    return text


def _moxi_slice(name: str | None) -> bool:
    """Whether `name`, as `--slice` takes it (`.slice` may be left off), is a Moxi slice."""
    if not name:
        return False
    name = name.strip()
    if not name.endswith(".slice"):
        name += ".slice"
    return name.startswith("moxi-") and len(name) > len("moxi-.slice")


def _unread(text: str) -> bool:
    return any(char in _UNREAD for char in text)


__all__ = ["CALLS", "DEADLINE_MS", "GUARD_ID", "MATCH", "Machine",
           "SCRIPT_MAX_BYTES", "SETTING", "SSH", "SYSTEMCTL", "SYSTEMD_RUN", "decide",
           "judge", "refusal", "this_machine"]
