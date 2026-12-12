"""Read the command a starter hands on: a program that runs another command it is given.

`STARTERS` names each program family whose command argument runs again (`tmux
new-window`, `uv run`, `xargs`, `flock`, `ssh` and the rest), with an option table for
each (`_STARTER_OPTIONS`, and `_TMUX_OPTIONS` for tmux's verbs) taken from its own manual.
`_starter_command` gives the words a starter hands on, or None when it hands none on or
an option it meets isn't in its table. `_program` gives a command word's program name: its
last path part, case-blind, with a launcher suffix (`.exe`, `.cmd`, `.app` and the rest)
taken off. The scope-leave guard (`moxi_launcher.scope_leave`) reads with them.

It reads words only and runs nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

_SUFFIXES = (".desktop", ".app", ".exe", ".cmd", ".bat", ".ps1", ".lnk")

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
for _terminal, _command_options in _TERMINAL_COMMAND_OPTIONS.items():
    _STARTER_RULES[_terminal] = _StarterRule(
        _STARTER_OPTIONS[_terminal], command_options=_command_options)


@dataclass(frozen=True)
class _ParsedOptions:
    at: int
    used: frozenset[str]
    command: tuple[str, ...] | None = None
    valid: bool = True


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


def _program(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    for suffix in _SUFFIXES:
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name


__all__ = ["STARTERS"]
