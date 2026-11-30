"""Refuse an agent tool call that would start a person-only harness.

The guard reads call records only.  It uses turns' shell reader and a small table of
programs that hand commands elsewhere; it never runs the command it judges.
"""

from __future__ import annotations

import base64
import binascii
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from . import catalog
from .wake import SCRIPT_DEPTH, WINDOWS, _command_words, _subs, _turns

NAME = "person"
GUARD_ID = f"launcher.{NAME}"
CALLS = {"claude": ("*",), "codex": ("*",), "opencode": ("*",)}
DEADLINE_MS = 2000

REFUSAL = (
    "This call would start Antigravity (agy), so it did not run. Google's consumer "
    "terms forbid an agent starting or driving agy, and Moxi lets only the person "
    "start it. Ask the person to run moxi launcher run --harness antigravity in their "
    "own terminal, or to launch it from the launcher page."
)

# Checked against Codex 0.153.0 and OpenCode 1.18.34.  A tool belongs here only when
# its own description says it runs no command; an omitted tool is judged.
QUIET = {
    "claude": frozenset({
        "Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Grep", "Glob", "LS",
        "WebFetch", "WebSearch", "TodoWrite", "AskUserQuestion", "Skill", "ToolSearch",
        "ExitPlanMode", "Agent", "Task", "BashOutput", "TaskOutput", "KillShell",
        "TaskStop",
    }),
    "codex": frozenset({
        "apply_patch", "spawn_agent", "send_input", "wait", "close_agent", "resume_agent",
    }),
    "opencode": frozenset({
        "read", "write", "edit", "grep", "glob", "list", "webfetch", "todowrite",
        "todoread", "task",
    }),
}

SHAPES = {
    ("claude", "Bash"): "command",
    ("claude", "PowerShell"): "command",
    ("claude", "Monitor"): "command",
    ("codex", "Bash"): "command",
    ("codex", "write_stdin"): "chars",
    ("opencode", "bash"): "command",
}


def _person_only() -> tuple[tuple[str, str], ...]:
    return tuple((row.harness, row.command) for name in catalog.HARNESSES
                 if (row := catalog.load(name)).launched_by == "person" and row.command)


PERSON_ONLY = _person_only()
PERSON_NAMES = frozenset(value.casefold() for row in PERSON_ONLY for value in row)
_FILTER_NAMES = sorted(PERSON_NAMES | {"powershell", "pwsh"}, key=lambda value: (-len(value), value))
NAMES = "(?:" + "|".join(re.escape(value) for value in _FILTER_NAMES) + ")"
MATCH = {"*": NAMES}

_HELP = frozenset({"--help", "-help", "-h", "help", "--version", "-version"})
_SUFFIXES = (".desktop", ".app", ".exe", ".cmd", ".bat", ".ps1", ".lnk")
_TOKEN = re.compile(r"[A-Za-z0-9_.-]+")
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "mksh", "ash", "pwsh",
                     "powershell", "cmd"})
_LANGUAGES = frozenset({"python", "python3", "node", "bun", "deno", "perl", "ruby",
                        "osascript"})
_CONTAINERS = frozenset({"docker", "podman", "nerdctl", "kubectl"})
_PS_BLOCKS = frozenset({"invoke-command", "icm", "start-job", "start-threadjob"})
_PS_EVAL = frozenset({"invoke-expression", "iex"})
_PS_START = frozenset({"start-process"})

# Public data: every program family whose command argument is read again.  Values name
# a required subcommand where there is one; an empty tuple means the program itself.
STARTERS: Mapping[str, tuple[str, ...]] = {
    "tmux": ("new-session", "new", "new-window", "neww", "split-window", "splitw",
             "respawn-pane", "respawnp", "respawn-window", "respawnw", "send-keys", "send",
             "run-shell", "run", "display-popup", "displayp"),
    "screen": (), "zellij": ("run",), "systemd-run": (), "ssh": (), "script": (),
    "at": (), "batch": (), "watch": (), "xargs": (), "parallel": (), "flock": (),
    "su": (), "runuser": (), "machinectl": ("shell",), "distrobox": ("enter",),
    "toolbox": ("run",), "wsl": (), "find": (), "uv": ("run",), "uvx": (),
    "npx": (), "pipx": ("run",), "nix": ("run",), "flatpak": ("run",),
    "ionice": (), "taskset": (), "chrt": (), "prlimit": (), "cpulimit": (),
    "unshare": (), "firejail": (), "caffeinate": (),
    "x-terminal-emulator": (), "gnome-terminal": (), "ptyxis": (), "kgx": (),
    "konsole": (), "xterm": (), "kitty": (), "alacritty": (), "wezterm": (), "foot": (),
    "tilix": (), "terminator": (), "xfce4-terminal": (), "osascript": (),
    "start": (), "wt": (), "start-process": (),
}

OPENERS: Mapping[str, tuple[str, ...]] = {
    "open": (), "xdg-open": (), "gio": ("open", "launch"), "gtk-launch": (),
    "kioclient": ("exec",), "kde-open": (), "exo-open": (), "dex": (),
    "explorer": (), "invoke-item": (), "ii": (),
}

_TMUX_OPTION_VALUES: Mapping[str, frozenset[str]] = {
    "new-session": frozenset({"-c", "-e", "-F", "-f", "-n", "-s", "-t", "-x", "-y"}),
    "new": frozenset({"-c", "-e", "-F", "-f", "-n", "-s", "-t", "-x", "-y"}),
    "new-window": frozenset({"-c", "-e", "-F", "-n", "-t"}),
    "neww": frozenset({"-c", "-e", "-F", "-n", "-t"}),
    "split-window": frozenset({"-c", "-e", "-F", "-l", "-t"}),
    "splitw": frozenset({"-c", "-e", "-F", "-l", "-t"}),
    "respawn-pane": frozenset({"-c", "-e", "-t"}),
    "respawnp": frozenset({"-c", "-e", "-t"}),
    "respawn-window": frozenset({"-c", "-e", "-t"}),
    "respawnw": frozenset({"-c", "-e", "-t"}),
    "send-keys": frozenset({"-N", "-t"}),
    "send": frozenset({"-N", "-t"}),
    "run-shell": frozenset({"-d", "-t"}),
    "run": frozenset({"-d", "-t"}),
    "display-popup": frozenset({"-b", "-c", "-d", "-e", "-h", "-S", "-s", "-T",
                                  "-t", "-w", "-x", "-y"}),
    "displayp": frozenset({"-b", "-c", "-d", "-e", "-h", "-S", "-s", "-T",
                            "-t", "-w", "-x", "-y"}),
}

_STARTER_OPTION_VALUES: Mapping[str, frozenset[str]] = {
    "screen": frozenset({"-c", "-e", "-h", "-Logfile", "-S", "-t"}),
    "zellij": frozenset({"--cwd", "--direction", "--height", "--name", "--width", "--x",
                          "--y"}),
    "systemd-run": frozenset({"-p", "--description", "--expand-environment", "--gid",
                               "--nice", "--property", "--service-type", "--slice",
                               "--unit", "--uid", "--working-directory"}),
    "ssh": frozenset({"-B", "-b", "-c", "-D", "-E", "-e", "-F", "-I", "-i", "-J",
                       "-L", "-l", "-m", "-O", "-o", "-P", "-p", "-Q", "-R", "-S",
                       "-W", "-w"}),
    "watch": frozenset({"-n", "--interval"}),
    "xargs": frozenset({"-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s",
                         "--arg-file", "--delimiter", "--eof", "--max-args", "--max-chars",
                         "--max-lines", "--max-procs", "--replace"}),
    "parallel": frozenset({"-a", "-j", "-S", "--arg-file", "--block", "--delay",
                            "--jobs", "--sshlogin", "--workdir"}),
    "flock": frozenset({"-E", "-w", "--conflict-exit-code", "--timeout"}),
    "runuser": frozenset({"-g", "-G", "-u", "--group", "--supp-group", "--user"}),
    "machinectl": frozenset({"-H", "-M", "--host", "--machine", "--uid"}),
    "toolbox": frozenset({"-c", "--container"}),
    "wsl": frozenset({"-d", "-u", "--cd", "--distribution", "--user"}),
    "uv": frozenset({"-m", "-p", "--directory", "--env-file", "--index",
                      "--module", "--package", "--project", "--python",
                      "--python-platform", "--with", "--with-editable"}),
    "uvx": frozenset({"-f", "-p", "--from", "--index", "--python", "--with"}),
    "npx": frozenset({"-c", "-p", "--call", "--package", "--script-shell",
                       "--userconfig"}),
    "pipx": frozenset({"--index-url", "--pip-args", "--python", "--spec", "--suffix"}),
    "nix": frozenset({"--arg", "--argstr", "--file", "--inputs-from", "--override-flake",
                       "--store"}),
    "flatpak": frozenset({"--arch", "--branch", "--command", "--cwd", "--env",
                           "--instance-id-fd"}),
    "ionice": frozenset({"-c", "-n", "-p", "-P", "-u", "--class", "--classdata",
                          "--pid", "--pgid", "--uid"}),
    "taskset": frozenset({"-c", "--cpu-list"}),
    "chrt": frozenset({"-T", "-P", "-D", "--sched-deadline", "--sched-period",
                        "--sched-runtime"}),
    "prlimit": frozenset({"-p", "--as", "--core", "--cpu", "--data", "--fsize",
                           "--locks", "--memlock", "--msgqueue", "--nice", "--nofile",
                           "--nproc", "--pid", "--rss", "--rtprio", "--rttime", "--sigpending",
                           "--stack"}),
    "cpulimit": frozenset({"-e", "-l", "-p", "--exe", "--limit", "--pid"}),
    "unshare": frozenset({"-G", "-R", "-S", "--gid", "--kill-child", "--map-group",
                           "--map-user", "--mount-proc", "--propagation", "--root", "--setgroups",
                           "--setuid", "--time", "--user", "--wd"}),
    "firejail": frozenset({"--appimage", "--blacklist", "--chroot", "--env", "--name",
                            "--net", "--private", "--profile", "--whitelist"}),
    "caffeinate": frozenset({"-t", "-w"}),
    "kitty": frozenset({"--class", "--directory", "--listen-on", "--name", "--session",
                         "--title"}),
    "foot": frozenset({"-a", "-D", "-d", "-m", "-T", "-t", "-w"}),
}

_OPENER_OPTION_VALUES: Mapping[str, frozenset[str]] = {
    "open": frozenset({"-a", "-b"}),
    "gio": frozenset({"--content-type"}),
    "gtk-launch": frozenset({"--display"}),
    "dex": frozenset({"-a", "-d", "--autostart", "--environment"}),
}


def on_for(env: Mapping[str, str]) -> bool:
    """True wherever a shipped catalog is person-only."""
    del env
    return bool(PERSON_ONLY)


def judge(call: Any) -> Any:
    """turns' judge: None, or its ``Deny`` with the fixed refusal."""
    reason = decide(call)
    if reason is None:
        return None
    from moxi import modules

    return modules.load("turns").api.Deny(reason)


def decide(call: Any, *, system: str | None = None) -> str | None:
    """Return the refusal when ``call`` would start a person-only harness."""
    harness, tool = getattr(call, "harness", None), getattr(call, "tool", None)
    if harness not in CALLS or tool in QUIET.get(harness, ()):
        return None
    data = getattr(call, "input", None)
    if not isinstance(data, Mapping):
        return None
    texts = _call_texts(data, SHAPES.get((harness, tool)))
    platform = system or sys.platform
    dialect = "powershell" if tool == "PowerShell" or (harness == "codex" and platform == WINDOWS) \
        else "sh"
    return REFUSAL if any(_read(text, dialect, SCRIPT_DEPTH) for text in texts) else None


def _call_texts(data: Mapping[str, object], shape: str | None) -> tuple[str, ...]:
    if shape is not None:
        value = data.get(shape)
        return (value,) if isinstance(value, str) else ()
    out: list[str] = []

    def walk(value: object) -> None:
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, Mapping):
            for item in value.values():
                walk(item)
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
            strings = [item for item in value if isinstance(item, str)]
            if strings:
                out.append(" ".join(strings))
            for item in value:
                walk(item)

    walk(data)
    return tuple(dict.fromkeys(out))


def _read(text: str, dialect: str, depth: int) -> bool:
    turns = _turns()
    if turns is None:
        raise RuntimeError("the person guard needs turns' shell reader")
    shell = turns.read_shell(text, dialect=dialect)
    scripts = turns.shell_scripts(shell, dialect=dialect) if depth > 0 else ()
    for index, command in enumerate(shell.commands):
        words = _command_words(command, dialect)
        if words and _command_refused(words, command, dialect, depth):
            return True
        if depth > 0 and any(_read(sub, dialect, depth - 1) for sub in _subs(command)):
            return True
        if depth > 0 and any(_read(script.text, script.dialect, depth - 1)
                             for script in scripts if script.command_index == index):
            return True
    return False


def _command_refused(words: Sequence[Any], command: Any, dialect: str, depth: int) -> bool:
    texts = ["" if word.is_sub else word.text for word in words]
    if not texts:
        return False
    program = _program(texts[0])
    rest = texts[1:]
    if _person_program(program, rest):
        return True
    if _person_launch(program, rest):
        return True
    if (dialect == "powershell" or program in {"powershell", "pwsh"}) \
            and _powershell(program, rest, depth):
        return True
    if _unreadable(program, rest, command):
        return True
    opener = _opener_argument(program, rest)
    if opener is not None and _person_program(_program(opener), []):
        return True
    handed = _starter_command(program, rest)
    return handed is not None and depth > 0 and _read(" ".join(handed), "sh", depth - 1)


def _person_program(program: str, rest: Sequence[str]) -> bool:
    return program in PERSON_NAMES and not (len(rest) == 1 and rest[0].casefold() in _HELP)


def _person_launch(program: str, rest: Sequence[str]) -> bool:
    if program == "moxi" and [word.casefold() for word in rest[:2]] == ["launcher", "run"]:
        args = rest[2:]
    elif program == "launcher" and rest[:1] and rest[0].casefold() == "run":
        args = rest[1:]
    else:
        return False
    for index, word in enumerate(args):
        if word == "--":
            break
        lowered = word.casefold()
        if lowered == "--harness" and index + 1 < len(args):
            return args[index + 1].casefold() in PERSON_NAMES
        if lowered.startswith("--harness="):
            return lowered.partition("=")[2] in PERSON_NAMES
    return False


def _powershell(program: str, rest: Sequence[str], depth: int) -> bool:
    if program in _PS_EVAL:
        return depth <= 0 or _read(" ".join(rest), "powershell", depth - 1)
    if program in _PS_START:
        return _has_person_token(rest)
    if program in _PS_BLOCKS:
        text = " ".join(rest)
        blocks = re.findall(r"\{(.*?)\}", text, re.DOTALL)
        return any(depth <= 0 or _read(block, "powershell", depth - 1) for block in blocks) \
            or (not blocks and _has_person_token(rest))
    if program not in {"powershell", "pwsh"}:
        return False
    for index, word in enumerate(rest):
        option = word.lstrip("-/").casefold()
        encoded = option in {"e", "ec", "en", "enc"} or \
            (len(option) > 3 and "encodedcommand".startswith(option))
        if not encoded:
            continue
        if index + 1 >= len(rest):
            return True
        try:
            decoded = base64.b64decode(rest[index + 1], validate=True).decode("utf-16-le")
        except (binascii.Error, UnicodeError, ValueError):
            return True
        return depth <= 0 or _read(decoded, "powershell", depth - 1)
    return False


def _unreadable(program: str, rest: Sequence[str], command: Any) -> bool:
    if program in _LANGUAGES:
        if program == "osascript" or any(word in {"-c", "-e"} for word in rest):
            if _has_person_token(rest):
                return True
    if program in _CONTAINERS:
        verbs = {"run", "create", "exec"} if program != "kubectl" else {"exec"}
        if any(word.casefold() in verbs for word in rest) and _has_person_token(rest):
            return True
    if program in _LANGUAGES | _SHELLS | {"at", "batch"}:
        for redirect in command.redirects:
            if redirect.body is not None and _has_person_token((redirect.body,)):
                return True
    return False


def _starter_command(program: str, rest: Sequence[str]) -> list[str] | None:
    if program not in STARTERS:
        return None
    words = list(rest)
    verbs = STARTERS[program]
    verb = None
    if verbs:
        found = next((index for index, word in enumerate(words)
                      if word.casefold() in verbs), None)
        if found is None:
            return None
        verb = words[found].casefold()
        words = words[found + 1:]
    if program == "tmux":
        at = _past_options(words, _TMUX_OPTION_VALUES.get(verb or "", frozenset()))
        return words[at:] if at < len(words) else None
    if program == "ssh":
        at = _past_options(words, _STARTER_OPTION_VALUES[program])
        return words[at + 1:] if at < len(words) else None
    if program == "flock":
        at = _past_options(words, _STARTER_OPTION_VALUES[program])
        return words[at + 1:] if at < len(words) else None
    if program in {"script", "su", "runuser"}:
        for index, word in enumerate(words):
            if word.casefold() in {"-c", "--command"} and index + 1 < len(words):
                return [words[index + 1]]
        if program == "runuser":
            at = _past_options(words, _STARTER_OPTION_VALUES[program])
            return words[at:] if at < len(words) else None
        return None
    if program == "find":
        for index, word in enumerate(words):
            if word.casefold() in {"-exec", "-execdir"}:
                return words[index + 1:]
        return None
    if program == "machinectl":
        at = _past_options(words, _STARTER_OPTION_VALUES[program])
        return words[at + 1:] if at < len(words) else None
    if program == "distrobox":
        return words[words.index("--") + 1:] if "--" in words else None
    if program == "taskset":
        at = _past_options(words, _STARTER_OPTION_VALUES[program])
        has_list = any((word.startswith("-c") and not word.startswith("--"))
                       or word.startswith("--cpu-list") for word in words[:at])
        command_at = at if has_list else at + 1
        return words[command_at:] if command_at < len(words) else None
    if program == "chrt":
        at = _past_options(words, _STARTER_OPTION_VALUES[program])
        return words[at + 1:] if at < len(words) else None
    if program in {"x-terminal-emulator", "gnome-terminal", "ptyxis", "kgx", "konsole",
                   "xterm", "kitty", "alacritty", "wezterm", "foot", "tilix", "terminator",
                   "xfce4-terminal"}:
        for index, word in enumerate(words):
            if word in {"-e", "-c", "-x", "--"} and index + 1 < len(words):
                return words[index + 1:]
    if program == "osascript":
        return None  # another language: handled by _unreadable
    if program in {"at", "batch"}:
        return None  # commands arrive on stdin and are handled when present as a redirect
    at = _past_options(words, _STARTER_OPTION_VALUES.get(program, frozenset()))
    return words[at:] if at < len(words) else None


def _opener_argument(program: str, rest: Sequence[str]) -> str | None:
    if program not in OPENERS:
        return None
    words = list(rest)
    verbs = OPENERS[program]
    if verbs:
        found = next((index for index, word in enumerate(words)
                      if word.casefold() in verbs), None)
        if found is None:
            return None
        words = words[found + 1:]
    if program == "open":
        for index, word in enumerate(words):
            if word in {"-a", "-b"} and index + 1 < len(words):
                return words[index + 1]
    at = _past_options(words, _OPENER_OPTION_VALUES.get(program, frozenset()))
    return words[at] if at < len(words) else None


def _past_options(words: Sequence[str], valued: frozenset[str]) -> int:
    index = 0
    while index < len(words):
        word = words[index]
        if word == "--":
            return index + 1
        if not word.startswith("-") or word == "-":
            return index
        if "=" in word:
            index += 1
        elif word in valued:
            index += 2
        elif any(len(option) == 2 and word.startswith(option) for option in valued):
            index += 1
        else:
            index += 1
    return index


def _has_person_token(values: Iterable[str]) -> bool:
    return any(token.casefold() in PERSON_NAMES for value in values for token in _TOKEN.findall(value))


def _program(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    for suffix in _SUFFIXES:
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name


__all__ = [
    "CALLS", "DEADLINE_MS", "GUARD_ID", "MATCH", "NAMES", "OPENERS",
    "PERSON_NAMES", "QUIET", "REFUSAL", "SHAPES", "STARTERS", "decide", "judge",
    "on_for",
]
