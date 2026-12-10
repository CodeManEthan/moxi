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
from dataclasses import dataclass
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
    "own terminal, or to launch it from Home's box."
)

# Checked against Codex 0.153.0 and OpenCode 1.18.34.  A tool belongs here only when
# its own description says it runs no command; an omitted tool is judged by its
# `SHAPES` row or its `COMMAND_FIELDS`.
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

# A tool with no `SHAPES` row can run a command only from a field so named: an exact,
# case-sensitive key at any depth of its input.  Its other fields are text, which starts
# nothing (a cloud trigger's saved prompt, a message), so they are not judged.  Codex's
# code-mode exec tool and Pi's codemode tool carry a script that reaches a command only
# through tool calls of its own, and each of those is judged as it comes.
COMMAND_FIELDS = frozenset({
    # keep-sorted start
    "argv",
    "cmd",
    "command",
    "exec",
    "program",
    "script",
    # keep-sorted end
})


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

@dataclass(frozen=True)
class _OptionTable:
    """A command's option arity, as its own manual defines it."""

    no_value: frozenset[str] = frozenset()
    required_value: frozenset[str] = frozenset()
    optional_attached_value: frozenset[str] = frozenset()
    short_clusters: bool = False
    ends_options: bool = True


def _options(*, no_value: Iterable[str] = (), required_value: Iterable[str] = (),
             optional_attached_value: Iterable[str] = (), short_clusters: bool = False,
             ends_options: bool = True) -> _OptionTable:
    if isinstance(no_value, str):
        no_value = tuple(f"-{flag}" for flag in no_value.removeprefix("-"))
    return _OptionTable(frozenset(no_value), frozenset(required_value),
                        frozenset(optional_attached_value), short_clusters, ends_options)


_EMPTY_OPTIONS = _options()

# tmux's list-commands output is the option table for each command.  Aliases share the
# same table, just as tmux's own parser does.
_TMUX_OPTIONS: dict[str, _OptionTable] = {
    "new-session": _options(no_value="-AdDEPX", short_clusters=True,
                            required_value=("-c", "-e", "-F", "-f", "-n", "-s", "-t",
                                            "-x", "-y")),
    "new-window": _options(no_value="-abdEkPS", short_clusters=True,
                           required_value=("-c", "-e", "-F", "-n", "-t")),
    "split-window": _options(no_value="-bdfhIkPvWZ", short_clusters=True,
                             required_value=("-B", "-c", "-e", "-F", "-l", "-m", "-p",
                                             "-R", "-s", "-S", "-T", "-t")),
    "respawn-pane": _options(no_value="-Ek", short_clusters=True,
                             required_value=("-c", "-e", "-t")),
    "respawn-window": _options(no_value="-Ek", short_clusters=True,
                               required_value=("-c", "-e", "-t")),
    "send-keys": _options(no_value="-FHKlMRX", short_clusters=True,
                          required_value=("-c", "-N", "-t")),
    "run-shell": _options(no_value="-bCE", short_clusters=True,
                          required_value=("-c", "-d", "-t")),
    "display-popup": _options(no_value="-BCEkN", short_clusters=True,
                              required_value=("-b", "-c", "-d", "-e", "-h", "-s", "-S",
                                              "-t", "-T", "-w", "-x", "-y")),
}
for _alias, _command in {"new": "new-session", "neww": "new-window",
                         "splitw": "split-window", "respawnp": "respawn-pane",
                         "respawnw": "respawn-window", "send": "send-keys",
                         "run": "run-shell", "displayp": "display-popup"}.items():
    _TMUX_OPTIONS[_alias] = _TMUX_OPTIONS[_command]


# Every declared starter has one table. An option absent from its table is unreadable and
# fails closed, rather than being guessed to have no value.
_STARTER_OPTIONS: Mapping[str, _OptionTable] = {
    program: _EMPTY_OPTIONS for program in STARTERS
} | {
    "screen": _options(no_value="-dm", short_clusters=True,
                       required_value=("-c", "-e", "-h", "-Logfile", "-S", "-t")),
    "zellij": _options(required_value=("--cwd", "--direction", "--height", "--name",
                                        "--width", "--x", "--y")),
    "systemd-run": _options(
        no_value=("-h", "--help", "--version", "--no-ask-password", "--user", "--scope",
                  "--slice-inherit", "--no-block", "-r", "--remain-after-exit", "--wait",
                  "--send-sighup", "-d", "--same-dir", "-R", "--same-root-dir", "-t",
                  "--pty", "-T", "--pty-late", "-P", "--pipe", "-q", "--quiet", "-v",
                  "--verbose", "-G", "--collect", "-S", "--shell", "--ignore-failure",
                  "--no-pager", "--on-timezone-change", "--on-clock-change"),
        required_value=("-H", "--host", "-M", "--machine", "-u", "--unit", "-p",
                        "--property", "--description", "--slice", "--expand-environment",
                        "--service-type", "--uid", "--gid", "--nice",
                        "--working-directory", "--root-directory", "-E", "--setenv",
                        "--json", "--job-mode", "--background", "--path-property",
                        "--socket-property", "--on-active", "--on-boot", "--on-startup",
                        "--on-unit-active", "--on-unit-inactive", "--on-calendar",
                        "--timer-property"),
        short_clusters=True),
    "ssh": _options(
        no_value=tuple(f"-{flag}" for flag in "46AaCfGgKkMNnqsTtVvXxYy"),
        required_value=tuple(f"-{flag}" for flag in "BbcDEeFIiJLLlmOoPpQRSWw"),
        short_clusters=True),
    "script": _options(required_value=("-c", "--command")),
    "watch": _options(
        no_value=("-b", "--beep", "-c", "--color", "-C", "--no-color", "-e",
                  "--errexit", "-f", "--follow", "-g", "--chgexit", "-p",
                  "--precise", "-r", "--no-rerun", "-t", "--no-title", "-w",
                  "--no-wrap", "-x", "--exec", "-h", "--help", "-v", "--version"),
        required_value=("-q", "--equexit", "-n", "--interval", "-s", "--shotsdir"),
        optional_attached_value=("-d", "--differences"), short_clusters=True),
    "xargs": _options(required_value=("-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s",
                                             "--arg-file", "--delimiter", "--max-args",
                                             "--max-chars", "--max-lines", "--max-procs",
                                             "--process-slot-var"),
                       optional_attached_value=("-e", "--eof", "-i", "--replace", "-l"),
                       short_clusters=True),
    "parallel": _options(required_value=("-a", "-j", "-S", "--arg-file", "--block",
                                                "--delay", "--jobs", "--sshlogin", "--workdir"),
                         short_clusters=True),
    "flock": _options(
        no_value=("-s", "--shared", "-x", "--exclusive", "-u", "--unlock", "-n",
                  "--nonblock", "-o", "--close", "-F", "--no-fork", "--fcntl",
                  "--verbose", "-h", "--help", "-V", "--version"),
        required_value=("-E", "-w", "-c", "--conflict-exit-code", "--timeout",
                        "--command"), short_clusters=True),
    "su": _options(
        no_value=("-m", "-p", "--preserve-environment", "-l", "--login", "-f",
                  "--fast", "-P", "--pty", "-T", "--no-pty", "-h", "--help", "-V",
                  "--version"),
        required_value=("-w", "--whitelist-environment", "-g", "--group", "-G",
                        "--supp-group", "-c", "--command", "--session-command", "-s",
                        "--shell")),
    "runuser": _options(required_value=("-c", "--command", "-g", "-G", "-u", "--group",
                                               "--session-command", "--supp-group", "--user"),
                        short_clusters=True),
    "machinectl": _options(required_value=("-H", "-M", "--host", "--machine", "--uid"),
                           short_clusters=True),
    "toolbox": _options(required_value=("-c", "--container")),
    "wsl": _options(required_value=("-d", "-u", "--cd", "--distribution", "--user")),
    "uv": _options(no_value=("-m", "--module", "-s", "--script", "--gui-script"),
                   required_value=("-p", "--directory", "--env-file", "--index",
                                         "--package", "--project", "--python",
                                         "--python-platform", "--with", "--with-editable")),
    "uvx": _options(required_value=("-f", "-p", "--from", "--index", "--python", "--with")),
    "npx": _options(required_value=("-c", "-p", "--call", "--package", "--script-shell",
                                          "--userconfig"), short_clusters=True),
    "pipx": _options(required_value=("--index-url", "--pip-args", "--python", "--spec",
                                            "--suffix")),
    "nix": _options(required_value=("--arg", "--argstr", "--file", "--inputs-from",
                                           "--override-flake", "--store")),
    "flatpak": _options(required_value=("--arch", "--branch", "--command", "--cwd", "--env",
                                               "--instance-id-fd")),
    "ionice": _options(required_value=("-c", "-n", "-p", "-P", "-u", "--class",
                                              "--classdata", "--pid", "--pgid", "--uid"),
                       short_clusters=True),
    "taskset": _options(required_value=("-c", "--cpu-list"), short_clusters=True),
    "chrt": _options(required_value=("-T", "-P", "-D", "--sched-deadline",
                                           "--sched-period", "--sched-runtime"),
                    short_clusters=True),
    "prlimit": _options(
        required_value=("-p", "--pid", "-o", "--output"),
        optional_attached_value=("-c", "--core", "-d", "--data", "-e", "--nice", "-f",
                                 "--fsize", "-i", "--sigpending", "-l", "--memlock", "-m",
                                 "--rss", "-n", "--nofile", "-q", "--msgqueue", "-r",
                                 "--rtprio", "-s", "--stack", "-t", "--cpu", "-u",
                                 "--nproc", "-v", "--as", "-x", "--locks", "-y",
                                 "--rttime"), short_clusters=True),
    "cpulimit": _options(required_value=("-e", "-l", "-p", "--exe", "--limit", "--pid"),
                        short_clusters=True),
    "unshare": _options(
        no_value=("-m", "-u", "-i", "-n", "-p", "-U", "-C", "-T", "-r",
                  "--map-root-user", "-c", "--map-current-user", "--map-auto", "-f",
                  "--fork", "--keep-caps", "-h", "--help", "-V", "--version"),
        required_value=("-l", "--load-interp", "--propagation", "-R", "--root", "-w", "--wd",
                        "-S", "--setuid", "-G", "--setgid", "--map-user", "--map-group",
                        "--map-users", "--map-groups", "--setgroups", "--monotonic",
                        "--boottime"),
        optional_attached_value=("--mount", "--uts", "--ipc", "--net", "--pid", "--user",
                                 "--cgroup", "--time", "--mount-proc", "--mount-binfmt",
                                 "--kill-child"),
        short_clusters=True),
    "firejail": _options(no_value=("--appimage",),
                         required_value=("--blacklist", "--chroot", "--env", "--name", "--net",
                                         "--profile", "--whitelist"),
                         optional_attached_value=("--private",)),
    "caffeinate": _options(no_value=("-d", "-i", "-m", "-s", "-u"),
                           required_value=("-t", "-w"), short_clusters=True),
    "x-terminal-emulator": _options(required_value=("-e",)),
    "konsole": _options(required_value=("-e",)),
    "xterm": _options(required_value=("-e",)),
    "kitty": _options(required_value=("--class", "--directory", "--listen-on", "--name",
                                             "--session", "--title")),
    "alacritty": _options(required_value=("-e",)),
    "wezterm": _options(required_value=("-e",)),
    "foot": _options(required_value=("-a", "-D", "-d", "-m", "-T", "-t", "-w"),
                     short_clusters=True),
    "tilix": _options(required_value=("-e",)),
    "terminator": _options(required_value=("-x",)),
    "xfce4-terminal": _options(required_value=("-x",)),
}

_OPENER_OPTIONS: Mapping[str, _OptionTable] = {
    program: _EMPTY_OPTIONS for program in OPENERS
} | {
    "open": _options(required_value=("-a", "-b"), short_clusters=True),
    "gio": _options(required_value=("--content-type",)),
    "gtk-launch": _options(required_value=("--display",)),
    "dex": _options(required_value=("-a", "-d", "--autostart", "--environment")),
}


@dataclass(frozen=True)
class _StarterRule:
    options: _OptionTable
    skip_operands: int = 0
    command_options: frozenset[str] = frozenset()
    command_options_anywhere: bool = False
    command_markers: frozenset[str] = frozenset()
    no_argv_command: bool = False
    options_replace_operand: frozenset[str] = frozenset()


_STARTER_RULES: dict[str, _StarterRule] = {
    program: _StarterRule(options) for program, options in _STARTER_OPTIONS.items()
} | {
    "ssh": _StarterRule(_STARTER_OPTIONS["ssh"], skip_operands=1),
    "flock": _StarterRule(
        _STARTER_OPTIONS["flock"], skip_operands=1,
        command_options=frozenset({"-c", "--command"}), command_options_anywhere=True),
    "script": _StarterRule(_STARTER_OPTIONS["script"],
                           command_options=frozenset({"-c", "--command"}),
                           command_options_anywhere=True),
    "su": _StarterRule(_STARTER_OPTIONS["su"],
                       command_options=frozenset({"-c", "--command", "--session-command"}),
                       command_options_anywhere=True),
    "runuser": _StarterRule(
        _STARTER_OPTIONS["runuser"], skip_operands=1,
        command_options=frozenset({"-c", "--command", "--session-command"}),
        command_options_anywhere=True,
        options_replace_operand=frozenset({"-u", "--user"})),
    "find": _StarterRule(_STARTER_OPTIONS["find"],
                         command_markers=frozenset({"-exec", "-execdir"})),
    "machinectl": _StarterRule(_STARTER_OPTIONS["machinectl"], skip_operands=1),
    "distrobox": _StarterRule(_STARTER_OPTIONS["distrobox"],
                              command_markers=frozenset({"--"})),
    "taskset": _StarterRule(
        _STARTER_OPTIONS["taskset"], skip_operands=1,
        options_replace_operand=frozenset({"-c", "--cpu-list"})),
    "chrt": _StarterRule(_STARTER_OPTIONS["chrt"], skip_operands=1),
    "npx": _StarterRule(_STARTER_OPTIONS["npx"],
                        command_options=frozenset({"-c", "--call"}),
                        command_options_anywhere=True),
    "flatpak": _StarterRule(_STARTER_OPTIONS["flatpak"],
                            command_options=frozenset({"--command"}),
                            command_options_anywhere=True),
    "at": _StarterRule(_STARTER_OPTIONS["at"], no_argv_command=True),
    "batch": _StarterRule(_STARTER_OPTIONS["batch"], no_argv_command=True),
    "osascript": _StarterRule(_STARTER_OPTIONS["osascript"], no_argv_command=True),
}

_TERMINAL_COMMAND_OPTIONS: Mapping[str, frozenset[str]] = {
    "x-terminal-emulator": frozenset({"-e"}),
    "gnome-terminal": frozenset({"--"}),
    "ptyxis": frozenset({"--"}),
    "kgx": frozenset({"--"}),
    "konsole": frozenset({"-e"}),
    "xterm": frozenset({"-e"}),
    "alacritty": frozenset({"-e"}),
    "wezterm": frozenset({"-e"}),
    "tilix": frozenset({"-e"}),
    "terminator": frozenset({"-x"}),
    "xfce4-terminal": frozenset({"-x"}),
}
for _program, _command_options in _TERMINAL_COMMAND_OPTIONS.items():
    _STARTER_RULES[_program] = _StarterRule(
        _STARTER_OPTIONS[_program], command_options=_command_options)


@dataclass(frozen=True)
class _ParsedOptions:
    at: int
    used: frozenset[str]
    command: tuple[str, ...] | None = None
    valid: bool = True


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
    """The texts of a call the shell would run: a shell tool's command field, or, for any
    other tool, what sits under a `COMMAND_FIELDS` key at any depth of its input.  Every
    other string is text that starts nothing and is left alone."""
    if shape is not None:
        value = data.get(shape)
        return (value,) if isinstance(value, str) else ()
    out: list[str] = []

    def walk(value: object, *, is_command: bool) -> None:
        if isinstance(value, str):
            if is_command:
                out.append(value)
        elif isinstance(value, Mapping):
            for key, item in value.items():
                walk(item, is_command=is_command or key in COMMAND_FIELDS)
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
            strings = [item for item in value if isinstance(item, str)]
            if is_command and strings:
                out.append(" ".join(strings))
            for item in value:
                walk(item, is_command=is_command)

    walk(data, is_command=False)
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
    starter_words = _starter_words(program, rest)
    if starter_words is not None \
            and _has_person_token(starter_words[1], short_option_tails=True):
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
    starter_words = _starter_words(program, rest)
    if starter_words is None:
        return None
    verb, words = starter_words
    rule = (_StarterRule(_TMUX_OPTIONS.get(verb or "", _EMPTY_OPTIONS))
            if program == "tmux" else _STARTER_RULES[program])
    if rule.no_argv_command:
        return None
    marker = next((index for index, word in enumerate(words)
                   if word.casefold() in rule.command_markers), None)
    if marker is not None:
        return words[marker + 1:] or None
    if rule.command_options_anywhere:
        command = _command_option(words, rule.command_options)
        if command is not None:
            return command
    parsed = _parse_options(words, rule.options, stop_at=rule.command_options)
    if not parsed.valid:
        return None
    if parsed.command is not None:
        return list(parsed.command)
    skip = rule.skip_operands
    if parsed.used & rule.options_replace_operand:
        skip = 0
    at = parsed.at + skip
    return words[at:] if at < len(words) else None


def _starter_words(program: str, rest: Sequence[str]) \
        -> tuple[str | None, list[str]] | None:
    if program not in STARTERS:
        return None
    words = list(rest)
    verbs = STARTERS[program]
    if not verbs:
        return None, words
    found = next((index for index, word in enumerate(words)
                  if word.casefold() in verbs), None)
    if found is None:
        return None
    return words[found].casefold(), words[found + 1:]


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
    target_options = frozenset({"-a", "-b"}) if program == "open" else frozenset()
    parsed = _parse_options(words, _OPENER_OPTIONS[program], stop_at=target_options)
    if not parsed.valid:
        unsafe = _unsafe_starter_words(words)
        return unsafe[0] if unsafe else None
    if parsed.command is not None:
        return parsed.command[0]
    return words[parsed.at] if parsed.at < len(words) else None


def _command_option(words: Sequence[str], options: frozenset[str]) -> list[str] | None:
    for index, word in enumerate(words):
        lowered = word.casefold()
        if lowered in options and index + 1 < len(words):
            return [words[index + 1]]
        for option in options:
            if lowered.startswith(option + "="):
                return [word.partition("=")[2]]
            if len(option) == 2 and option.startswith("-") \
                    and lowered.startswith(option) and len(word) > len(option):
                return [word[len(option):]]
    return None


def _parse_options(words: Sequence[str], table: _OptionTable, *,
                   stop_at: frozenset[str] = frozenset()) -> _ParsedOptions:
    index = 0
    used: set[str] = set()
    while index < len(words):
        word = words[index]
        if word == "--" and table.ends_options:
            if "--" in stop_at:
                return _ParsedOptions(index + 1, frozenset(used), tuple(words[index + 1:]))
            return _ParsedOptions(index + 1, frozenset(used))
        if not word.startswith("-") or word == "-":
            return _ParsedOptions(index, frozenset(used))
        parsed = _parse_option_word(words, index, table, stop_at)
        if parsed is None:
            return _ParsedOptions(index, frozenset(used), valid=False)
        next_index, flags, command = parsed
        used.update(flags)
        if command is not None:
            return _ParsedOptions(next_index, frozenset(used), command)
        index = next_index
    return _ParsedOptions(index, frozenset(used))


def _parse_option_word(words: Sequence[str], index: int, table: _OptionTable,
                       stop_at: frozenset[str]) \
        -> tuple[int, tuple[str, ...], tuple[str, ...] | None] | None:
    word = words[index]
    if word.startswith("--"):
        flag, separator, attached = word.partition("=")
        kind = _option_kind(flag, table)
        if kind is None or (separator and kind == "no-value"):
            return None
        if kind == "required-value" and not separator:
            return _valued_option(words, index, flag, stop_at)
        if kind == "optional-attached-value" and not separator:
            return index + 1, (flag,), None
        if flag in stop_at:
            return index + 1, (flag,), (attached, *words[index + 1:])
        return index + 1, (flag,), None

    exact = _option_kind(word, table)
    if exact is not None:
        if exact == "required-value":
            return _valued_option(words, index, word, stop_at)
        return index + 1, (word,), None

    flag = word[:2]
    kind = _option_kind(flag, table) if len(word) > 2 else None
    if kind in {"required-value", "optional-attached-value"}:
        command = (word[2:], *words[index + 1:]) if flag in stop_at else None
        return index + 1, (flag,), command
    if not table.short_clusters:
        return None

    flags: list[str] = []
    for offset, letter in enumerate(word[1:], start=2):
        flag = f"-{letter}"
        kind = _option_kind(flag, table)
        if kind is None:
            return None
        flags.append(flag)
        if kind == "no-value":
            continue
        attached = word[offset:]
        if attached:
            command = (attached, *words[index + 1:]) if flag in stop_at else None
            return index + 1, tuple(flags), command
        if kind == "optional-attached-value":
            return index + 1, tuple(flags), None
        valued = _valued_option(words, index, flag, stop_at)
        if valued is None:
            return None
        next_index, _ignored, command = valued
        return next_index, tuple(flags), command
    return index + 1, tuple(flags), None


def _valued_option(words: Sequence[str], index: int, flag: str,
                   stop_at: frozenset[str]) \
        -> tuple[int, tuple[str, ...], tuple[str, ...] | None] | None:
    if index + 1 >= len(words):
        return None
    command = tuple(words[index + 1:]) if flag in stop_at else None
    return index + 2, (flag,), command


def _option_kind(flag: str, table: _OptionTable) -> str | None:
    if flag in table.no_value:
        return "no-value"
    if flag in table.required_value:
        return "required-value"
    if flag in table.optional_attached_value:
        return "optional-attached-value"
    return None


def _unsafe_starter_words(words: Sequence[str]) -> list[str] | None:
    return [next(iter(PERSON_NAMES))] if _has_person_token(words) else None


def _has_person_token(values: Iterable[str], *, short_option_tails: bool = False) -> bool:
    for value in values:
        for token in _TOKEN.findall(value):
            candidates = [token]
            if short_option_tails and token.startswith("-") and not token.startswith("--"):
                candidates.extend(token[offset:] for offset in range(2, len(token)))
            if any(_program(candidate) in PERSON_NAMES for candidate in candidates):
                return True
    return False


def _program(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    for suffix in _SUFFIXES:
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name


__all__ = [
    "CALLS", "COMMAND_FIELDS", "DEADLINE_MS", "GUARD_ID", "MATCH", "NAMES", "OPENERS",
    "PERSON_NAMES", "QUIET", "REFUSAL", "SHAPES", "STARTERS", "decide", "judge",
    "on_for",
]
