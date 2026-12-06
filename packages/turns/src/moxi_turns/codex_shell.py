"""Codex hook shells and the command forms turns writes for them.

Codex 0.170 runs hooks through PowerShell, or cmd as its last fallback, on
Windows. On Linux and macOS it uses the account's login shell when that is sh,
bash, zsh or PowerShell, with a POSIX fallback. :func:`hook_shell` mirrors that
rule. POSIX commands use shell quoting, PowerShell commands use its call form,
and cmd commands use the Microsoft C runtime form. Each form refuses a word its
shell cannot carry intact: the POSIX form refuses only an empty word; the
PowerShell form refuses an empty word, a word holding a double quote, and a
word holding a space or tab that ends in a backslash; the cmd form refuses an
empty word, a word holding `%`, a double quote, `&`, `|`, `<`, `>` or `^`, and
a word holding a space or tab that ends in a backslash.

This is Codex's rule, and a later Codex may change it. The hook run check catches
such a change for the shell this mirror names.
"""

from __future__ import annotations

import os
import ntpath
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

POSIX = "posix"
POWERSHELL = "powershell"
CMD = "cmd"
ARGS = {POSIX: ("-c",), POWERSHELL: ("-NoProfile", "-Command"), CMD: ("/c",)}
PS_QUOTES = "'‘’‚‛"
WINDOWS_FALLBACKS = {
    "pwsh": (r"C:\Program Files\PowerShell\7\pwsh.exe",),
    "powershell": (r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",),
}
POSIX_FALLBACKS = {
    "zsh": ("/bin/zsh",),
    "bash": ("/bin/bash", "/usr/bin/bash"),
    "sh": ("/bin/sh",),
    "pwsh": ("/usr/local/bin/pwsh",),
}
RUN_CHECK_S = 10.0
LOOKUP_S = 5.0
MODEL_ARGS = {POSIX: ("-lc",), POWERSHELL: ("-Command",), CMD: ("/c",)}


@dataclass(frozen=True)
class HookShell:
    """The shell Codex runs hooks through and its fixed arguments."""

    kind: str
    program: str
    args: tuple[str, ...]


class CommandFormError(ValueError):
    """A command word cannot be carried intact by a shell."""


@dataclass(frozen=True)
class Ran:
    """The result of starting a hook command through its shell."""

    returncode: int | None
    stdout: str
    stderr: str
    error: str | None


@dataclass(frozen=True)
class CommandLookup:
    """An agent command shell and its conservative lookup of bare ``moxi``."""

    shell: HookShell
    path: str | None
    ran: Ran


def _shell_name(path: str) -> str | None:
    name = PurePosixPath(path).name
    known = {"zsh", "bash", "sh", "pwsh", "powershell"}
    if name in known:
        return name
    stem = PurePosixPath(name).stem
    return stem if stem in known else None


def _login_shell() -> str:
    """The account's login shell, or ``/bin/sh`` without a usable user entry."""
    import pwd

    try:
        shell = pwd.getpwuid(os.getuid()).pw_shell
    except KeyError:
        return "/bin/sh"
    return shell or "/bin/sh"


def hook_shell(
    env: Mapping[str, str] | None = None,
    *,
    system: str | None = None,
    login_shell: str | None = None,
    which=shutil.which,
    isfile=os.path.isfile,
) -> HookShell:
    """Mirror the shell-selection rule Codex 0.170 uses for hooks."""
    effective = os.environ if env is None else env
    if system is None:
        system = "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" \
            else "linux"
    if system == "windows":
        path = next((value for key, value in effective.items() if key.lower() == "path"),
                    None)
        fallbacks = WINDOWS_FALLBACKS
    else:
        path = effective.get("PATH")
        fallbacks = POSIX_FALLBACKS

    def find(name: str, login: str | None) -> str | None:
        if login and _shell_name(login) == name and isfile(login):
            return login
        found = which(name, path=path)
        if found:
            return found
        return next((candidate for candidate in fallbacks.get(name, ())
                     if isfile(candidate)), None)

    if system == "windows":
        for name in ("pwsh", "powershell"):
            found = find(name, None)
            if found:
                return HookShell(POWERSHELL, found, ARGS[POWERSHELL])
        return HookShell(CMD, which("cmd", path=path) or "cmd.exe", ARGS[CMD])

    login = login_shell if login_shell is not None else _login_shell()
    name = _shell_name(login)
    if name in {"zsh", "bash", "sh"}:
        found = find(name, login)
        if found:
            return HookShell(POSIX, found, ARGS[POSIX])
    elif name in {"pwsh", "powershell"}:
        for candidate in ("pwsh", "powershell"):
            found = find(candidate, login)
            if found:
                return HookShell(POWERSHELL, found, ARGS[POWERSHELL])

    order = ("zsh", "bash") if system == "macos" else ("bash", "zsh")
    for candidate in order:
        found = find(candidate, None)
        if found:
            return HookShell(POSIX, found, ARGS[POSIX])
    return HookShell(POSIX, "/bin/sh", ARGS[POSIX])


def model_command_shell(
    env: Mapping[str, str] | None = None,
    **selection,
) -> HookShell:
    """The Codex model-command shell mirror, with its command-call arguments.

    Program selection and fallbacks are exactly `hook_shell`'s. The model command uses
    a login POSIX shell, profile-enabled PowerShell, or cmd.
    """
    shell = hook_shell(env, **selection)
    return HookShell(shell.kind, shell.program, MODEL_ARGS[shell.kind])


def _lookup_command(kind: str) -> str:
    if kind == POSIX:
        return "command -v moxi"
    if kind == POWERSHELL:
        return ("$c = Get-Command moxi -ErrorAction SilentlyContinue; "
                "if ($null -eq $c -or $c.CommandType -ne 'Application') { exit 1 }; "
                "[Console]::Out.WriteLine($c.Source)")
    if kind == CMD:
        return "where moxi"
    raise ValueError(f"unknown agent shell dialect: {kind!r}")


def _one_application_path(ran: Ran, kind: str) -> str | None:
    if ran.error is not None or ran.returncode != 0:
        return None
    lines = [line.strip() for line in ran.stdout.splitlines() if line.strip()]
    if len(lines) != 1:
        return None
    path = lines[0]
    absolute = ntpath.isabs(path) if kind in {POWERSHELL, CMD} else os.path.isabs(path)
    return path if absolute else None


def lookup_moxi(
    shell: HookShell,
    env: Mapping[str, str],
    *,
    run=None,
    timeout_s: float = LOOKUP_S,
) -> CommandLookup:
    """Run the shell's own bare-``moxi`` lookup and accept one application path only."""
    runner = run or run_command
    try:
        ran = runner(_lookup_command(shell.kind), shell, stdin="", timeout_s=timeout_s,
                     env=env)
    except Exception as exc:  # noqa: BLE001 -- a lookup failure is an unavailable result
        ran = Ran(None, "", "", f"lookup failed: {exc}")
    return CommandLookup(shell, _one_application_path(ran, shell.kind), ran)


def model_command_lookup(
    env: Mapping[str, str] | None = None,
    *,
    run=None,
    timeout_s: float = LOOKUP_S,
    **selection,
) -> CommandLookup:
    """Resolve bare ``moxi`` in the shell Codex's model command is expected to use."""
    effective = dict(os.environ if env is None else env)
    shell = model_command_shell(effective, **selection)
    return lookup_moxi(shell, effective, run=run, timeout_s=timeout_s)


codex_command_lookup = model_command_lookup


def _form(argv: list[str], kind: str) -> str:
    if kind == POSIX:
        return shlex.join(argv)
    if kind == POWERSHELL:
        return "& " + " ".join(
            "'" + "".join(char * 2 if char in PS_QUOTES else char for char in word) + "'"
            for word in argv
        )
    if kind == CMD:
        return subprocess.list2cmdline(argv)
    raise ValueError(f"unknown Codex hook shell kind: {kind!r}")


def command_line(argv: list[str], shell: HookShell | str) -> str:
    """Write ``argv`` in ``shell``'s command form, refusing lossy words."""
    kind = shell.kind if isinstance(shell, HookShell) else shell
    where = shell.program if isinstance(shell, HookShell) else {
        POSIX: "a POSIX shell", POWERSHELL: "PowerShell", CMD: "cmd",
    }.get(kind, repr(kind))
    for word in argv:
        reason = None
        if not word:
            reason = "a shell drops an empty word on the way to the program"
        elif kind == POWERSHELL and '"' in word:
            reason = "Windows PowerShell and pwsh before 7.3 drop or split a double quote " \
                     "on the way to the program"
        elif kind == CMD and "%" in word:
            reason = "cmd expands %NAME% even inside quotes"
        elif kind == CMD and '"' in word:
            reason = "cmd can't take a double quote inside a quoted word"
        elif kind == CMD and any(char in word for char in "&|<>^"):
            reason = "cmd treats &, |, <, > and ^ as command syntax"
        elif kind in {POWERSHELL, CMD} and (" " in word or "\t" in word) \
                and word.endswith("\\"):
            reason = "a quoted word that ends in a backslash loses its closing quote on " \
                     "the way to the program"
        if reason is not None:
            raise CommandFormError(
                f"turns can't write {word!r} into a Codex hook command for {where}: {reason}"
            )
    return _form(argv, kind)


def _split_powershell(command: str) -> list[str]:
    if not command.startswith("& "):
        return []
    words = []
    position = 2
    while position < len(command):
        if command[position] != "'":
            return []
        position += 1
        word = []
        while position < len(command):
            char = command[position]
            if char in PS_QUOTES:
                if position + 1 < len(command) and command[position + 1] == char:
                    word.append(char)
                    position += 2
                    continue
                if char != "'":
                    return []
                position += 1
                break
            word.append(char)
            position += 1
        else:
            return []
        words.append("".join(word))
        if position == len(command):
            return words
        if command[position] != " " or position + 1 == len(command) \
                or command[position + 1] == " ":
            return []
        position += 1
    return []


def _split_cmd(command: str) -> list[str]:
    words = []
    position = 0
    while position < len(command):
        while position < len(command) and command[position].isspace():
            position += 1
        if position == len(command):
            break
        word = []
        quoted = False
        while position < len(command):
            if command[position].isspace() and not quoted:
                break
            slashes = 0
            while position < len(command) and command[position] == "\\":
                slashes += 1
                position += 1
            if position < len(command) and command[position] == '"':
                word.extend("\\" * (slashes // 2))
                if slashes % 2:
                    word.append('"')
                else:
                    quoted = not quoted
                position += 1
            else:
                word.extend("\\" * slashes)
                if position < len(command) and not (
                    command[position].isspace() and not quoted
                ):
                    word.append(command[position])
                    position += 1
        if quoted:
            return []
        words.append("".join(word))
    return words


def split_command(command: str, *, windows: bool | None = None) -> list[str]:
    """Read exactly one command form turns writes, or return no words."""
    windows = os.name == "nt" if windows is None else windows
    if command.startswith("& "):
        kind = POWERSHELL
        words = _split_powershell(command)
    elif windows:
        kind = CMD
        words = _split_cmd(command)
    else:
        kind = POSIX
        try:
            words = shlex.split(command)
        except ValueError:
            return []
    if not words or _form(words, kind) != command:
        return []
    return words


def run_command(command: str, shell: HookShell, *, stdin: str, timeout_s: float,
                env: Mapping[str, str]) -> Ran:
    """Run ``command`` through ``shell`` as Codex starts one hook."""
    args: list[str] | str = [shell.program, *shell.args, command]
    if os.name == "nt" and any(arg.lower() == "/c" for arg in shell.args):
        args = subprocess.list2cmdline([shell.program, *shell.args]) + f' "{command}"'
    try:
        proc = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=dict(env), creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except OSError as exc:
        return Ran(None, "", "", f"{shell.program} did not start: {exc}")
    try:
        out, err = proc.communicate(stdin.encode("utf-8"), timeout=timeout_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        return Ran(None, "", "", f"no answer within {timeout_s:g} s")
    return Ran(proc.returncode, out.decode("utf-8", "replace"),
               err.decode("utf-8", "replace"), None)


__all__ = [
    "ARGS", "CMD", "LOOKUP_S", "MODEL_ARGS", "POSIX", "POSIX_FALLBACKS", "POWERSHELL",
    "PS_QUOTES", "RUN_CHECK_S", "WINDOWS_FALLBACKS", "CommandFormError", "CommandLookup",
    "HookShell", "Ran", "codex_command_lookup", "command_line", "hook_shell", "lookup_moxi",
    "model_command_lookup", "model_command_shell", "run_command", "split_command",
]
