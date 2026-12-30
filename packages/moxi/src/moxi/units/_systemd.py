"""The systemd backend: a module's units as systemd user units.

Files go in the user unit directory (`$XDG_CONFIG_HOME`, else `~/.config`, then
`/systemd/user`), 0644, each written in one step. A daemon is `moxi-<module>-<name>.service`;
a timer is a `.service` and `.timer` pair whose service runs the gate, `moxi run`. A home
given by `MOXI_HOME` puts its tag in every name, `moxi-<tag>-<module>-<name>`, so two homes'
files sit apart in the one unit directory (`moxi.units.home_tag`). Every file starts with
the mark `# moxi unit: <module>/<name>`, and a unit declared `enabled = false` carries a
second line `# moxi: enabled = false`. The text uses absolute paths resolved now, no
specifier, and copies no variable of this shell. A tagged home's services carry
`Environment="MOXI_HOME=<path>"`, the home's real path. Each service also carries
`Environment="PATH=..."`, the PATH taken from the person's terminal record
(`moxi.units.recorded_path`), unless the person's own environment.d sets PATH or cannot
be read (`path_source`): then it carries none, or, while the directory cannot be read,
the line it already had. Moxi reads `*.conf` files directly in `user_env_d_dir`, in name
order, and parses quoting, escapes, continuations, expansion, comments and overrides as
systemd's environment generator does. Hidden and non-regular files are skipped. A
`.timer`, `.socket` and wrap drop-in carries no PATH.

A daemon with a `socket` gets one socket unit per address, `<stem>.socket` for the first
address and `<stem>-<k>.socket` for the k-th after it, so one address that can't be bound
fails only its own unit. Its service names them all in `Sockets=`. Under `start =
"connection"` (the default) the service has no install section: the socket units are
what is enabled, they start with `sockets.target`, and they start the service at the
first connection, never a login. Such a service reads `static`, so it is never enabled or
disabled; it is started and stopped. Under `start = "login"` the service keeps its
install section, `WantedBy=default.target`, so a login starts it, and it is enabled and
disabled as any daemon's service is, after its socket units; `Sockets=` gives it a
`Wants=` and an `After=` on each unit it names, so a login that starts it starts its
sockets first. The socket units are the same text under both. Wherever this backend asks
whether a service is static, the answer is whether its text has an install section, never
whether the daemon declares `socket`.

`moxi install` starts a socket daemon's service all the same: a new or changed daemon's
service is started after its sockets, so the first `status` after an install shows it
`active` even before any connection, and a socket set that changes under a running
service stops it and starts it again. An `upgrade = "keep"` daemon whose socket set is
unchanged is left as it is (only enabled, under `start = "login"`, so its login link is
made or kept). So is a change that touches only the service's install section, its
`start` moving between `login` and `connection`, whatever `upgrade` says: the service is
enabled or disabled (without `--now`) and a running one goes on.

Every supervisor call goes through the systemd fence (`systemctl --user`, always), so the
verbs here are the fence's closed set. A wrap of a foreign timer is the one file this
backend writes for a unit it did not write: a marked drop-in on the service the timer
triggers, `<service>.d/50-moxi-<module>.conf` (`50-moxi-<tag>-<module>.conf` for a tagged
home), which puts the timer's runs behind one of the module's switches and records each
run, and copies nothing of the foreign unit. A tagged home's drop-in gives its gate the
home with `--home`, so the foreign service's own command is not given `MOXI_HOME`.
"""

from __future__ import annotations

import ipaddress
import os
import re
import stat
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from ..paths import HOME_ENV

from . import _path
from ._backend import (
    ApplyIO, ReadError, Rendered, RenderError, Spec, UnitRef, enabled_by_socket,
    listen_address, socket_name, socket_place, socket_state)
from ._fence import JOURNAL_MAX, Fence, Ran
from ._home import unit_env, home_tag
from ._logs import journal_lines
from ._types import (
    Acted, ArmedTimers, Definition, DiffFile, Difference, PathSource, Program, PutBack,
    SearchPath, UnitChange, UnitState, Wrapped, Written)

MARK = "# moxi unit: "
DISABLED = "# moxi: enabled = false"
WRAP_MARK = "# moxi wrap: "
HOLD_MARK = "# moxi hold: "
#: The line of a hold drop-in whose `.d` directory the hold made.
HOLD_MADE_DIR = "# moxi: made this directory"
_WRAP_LINE = re.compile(r"# moxi: timer = (?P<ref>\S+), if = (?P<switch>\S+)")
_DROPIN = re.compile(r"50-moxi-(?P<module>[^/]+)\.conf")
HOLD_DROPIN = "80-moxi-hold.conf"
_SUFFIXES = (".service", ".timer", ".socket")
_DAY_NAMES = {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri",
              "sat": "Sat", "sun": "Sun"}
#: The oldest systemd whose services take `ExecCondition=`, which a wrap and hold need.
WRAP_VERSION = 243
#: The service types a wrap takes: one main process, whose exit `$EXIT_STATUS` gives.
WRAP_TYPES = ("oneshot", "simple", "exec")
#: The properties `status` reads, in one `show`.
STATUS_PROPERTIES = ("Id,LoadState,ActiveState,SubState,MainPID,"
                     "ActiveEnterTimestamp,InactiveEnterTimestamp,Result,ExecMainCode,"
                     "ExecMainStatus,NRestarts,ControlGroup,UnitFileState,Triggers,"
                     "DropInPaths,InvocationID,NextElapseUSecRealtime,"
                     "NextElapseUSecMonotonic")
#: The exit statuses systemd uses for the manager's setup errors: a process it
#: forked failed to set up before the unit's command ran (203 EXEC, 200 CHDIR, ...).
SYSTEMD_EXIT_CODES = frozenset(
    (*range(200, 223), *range(224, 234), *range(235, 244), *range(245, 248)))
#: `ExecMainCode`'s values: the main process exited, was killed, or dumped core.
_EXITED, _KILLED, _DUMPED = "1", "2", "3"
#: The seconds of each unit a systemd length prints (`1w 4d 1h 23min 2.9s`).
_SPAN_UNITS = {"y": 31_557_600.0, "month": 2_629_800.0, "w": 604_800.0, "d": 86_400.0,
               "h": 3_600.0, "min": 60.0, "s": 1.0, "ms": 1e-3, "us": 1e-6}
_SPAN_PART = re.compile(r"([0-9]+(?:\.[0-9]+)?)([a-z]+)")
_WALL = re.compile(r"(?:[A-Za-z]{3} )?([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2})"
                   r"(\.[0-9]+)? UTC")
_CALENDAR = re.compile(r"\{ OnCalendar=(.*?) ; next_elapse=.*\}|\{ OnCalendar=(.*?) \}")
_MONOTONIC = re.compile(r"\{ (On[A-Za-z]+USec)=(.*?) ; next_elapse=.*\}|"
                        r"\{ (On[A-Za-z]+USec)=(.*?) \}")
_DAILY_SPEC = re.compile(r"(?:(?P<days>[A-Z][a-z]{2}(?:(?:,|\.\.)[A-Z][a-z]{2})*) )?\*-\*-\* "
                         r"(?P<h>[0-9]{2}):(?P<m>[0-9]{2}):00")
_MINUTES = re.compile(r"(?:(?P<h>[0-9]+)h ?)?(?:(?P<m>[0-9]+)min)?")

#: A timer's properties `definition` keeps: what it triggers and when.
TIMER_FIELDS = ("Triggers", "TimersCalendar", "TimersMonotonic", "OnClockChange",
                "OnTimezoneChange", "Persistent", "AccuracyUSec", "RandomizedDelayUSec",
                "FixedRandomDelay", "WakeSystem", "NeedDaemonReload")
#: Timing modifiers and their values for timers rendered from a declaration.
_TIMER_MODIFIERS = (
    ("AccuracyUSec", "1s"),
    ("DeferReactivation", "no"),
    ("FixedRandomDelay", "no"),
    ("Persistent", "no"),
    ("RandomizedDelayUSec", "0"),
    ("RandomizedOffsetUSec", "0"),
    ("WakeSystem", "no"),
)
#: Newer timer properties used only by the schedule read.
_SCHEDULE_FIELDS = (*TIMER_FIELDS, "DeferReactivation", "RandomizedOffsetUSec")
#: A service's command properties `definition` keeps, each read in its `Ex` form (with
#: the command's prefix flags) where the manager has one.
EXEC_FIELDS = ("ExecCondition", "ExecStartPre", "ExecStart", "ExecStartPost", "ExecStop",
               "ExecStopPost")
#: A service's properties `definition` keeps: its commands, directory and environment.
SERVICE_FIELDS = (*EXEC_FIELDS, "WorkingDirectory", "Environment", "EnvironmentFiles",
                  "PassEnvironment", "UnsetEnvironment", "NeedDaemonReload")

LINGER = (
    "The daemon now starts when you log in and stops when your last session ends. To keep "
    "it running while you are logged out (a headless box, work left running overnight), "
    "enable lingering for your user:",
    "    loginctl enable-linger {user}",
    "Lingering starts your user services at boot and keeps them after logout. It is a "
    "login policy for your account on the whole machine, so moxi does not turn it on for "
    "you.")

# A word systemd reads as it is, with no quotes: nothing that splits, quotes, escapes or
# separates commands. `%` and `$` are doubled whether quoted or not.
_PLAIN = re.compile(r"[A-Za-z0-9_@%$+=:,./-]+")


def unit_dir(env: Mapping[str, str] | None = None) -> Path:
    """The user unit directory: `$XDG_CONFIG_HOME/systemd/user`, else
    `~/.config/systemd/user`."""
    effective_env = os.environ if env is None else env
    base = effective_env.get("XDG_CONFIG_HOME") or os.path.join(
        effective_env.get("HOME") or os.path.expanduser("~"), ".config")
    return Path(base) / "systemd" / "user"


def user_control_dir(env: Mapping[str, str] | None = None) -> Path:
    """`systemd/user.control` beside the user unit directory, where
    `systemctl --user set-property` keeps its drop-ins."""
    return unit_dir(env).parent / "user.control"


def user_data_unit_dir(env: Mapping[str, str] | None = None) -> Path:
    """The user unit directory of the data folder: `$XDG_DATA_HOME/systemd/user`, else
    `~/.local/share/systemd/user`."""
    effective_env = os.environ if env is None else env
    base = effective_env.get("XDG_DATA_HOME") or os.path.join(
        effective_env.get("HOME") or os.path.expanduser("~"), ".local", "share")
    return Path(base) / "systemd" / "user"


def user_env_d_dir(env: Mapping[str, str] | None = None) -> Path:
    """The person's own environment.d, read from the same base as `unit_dir`, except
    that a relative `XDG_CONFIG_HOME` is ignored here as systemd ignores it."""
    effective_env = os.environ if env is None else env
    given = effective_env.get("XDG_CONFIG_HOME")
    base = given if given and os.path.isabs(given) else os.path.join(
        effective_env.get("HOME") or os.path.expanduser("~"), ".config")
    return Path(base) / "environment.d"


def _list_conf(env_d_dir: Path) -> list[str]:
    return os.listdir(env_d_dir)


def _read_conf(path: Path) -> bytes:
    return path.read_bytes()


def env_d_path_source(env_d_dir: Path) -> PathSource | None:
    """The first file in `env_d_dir` that sets PATH, or its first read problem."""
    try:
        names = sorted(_list_conf(env_d_dir))
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        return PathSource("the user manager", f"{env_d_dir} could not be read: {exc}",
                          env_d_dir)

    first_problem: tuple[str, Path] | None = None
    files: dict[Path, str] = {}
    for name in names:
        if name.startswith(".") or not name.endswith(".conf"):
            continue
        path = env_d_dir / name
        try:
            mode = os.stat(path).st_mode
        except FileNotFoundError:
            continue
        except OSError as exc:
            if first_problem is None:
                first_problem = (f"{path} could not be read: {exc}", path)
            continue
        if stat.S_ISCHR(mode) or not stat.S_ISREG(mode):
            continue
        try:
            data = _read_conf(path)
        except OSError as exc:
            if first_problem is None:
                first_problem = (f"{path} could not be read: {exc}", path)
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            if first_problem is None:
                first_problem = (f"{path} could not be read: it is not UTF-8", path)
            continue
        files[path] = text
    if "PATH" in _parse_env_d(files):
        path = _first_assignment_file(files, "PATH")
        assert path is not None
        return PathSource(f"your environment.d ({path.name})", None, path)
    if first_problem is not None:
        problem, path = first_problem
        return PathSource("the user manager", problem, path)
    return None


_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ENV_NAME_CHARACTERS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
_ENV_WHITESPACE = frozenset(" \t\n\r")
_ENV_NEWLINE = frozenset("\n\r")
_DOUBLE_QUOTE_ESCAPES = frozenset('"\\`$')


def _parse_env_d(files: Mapping[Path, str],
                 env: Mapping[str, str] | None = None) -> dict[str, str]:
    """For any set of environment.d files, return exactly the assignments systemd's
    user environment generator produces from them.

    Files are read in filename order. Values use the generator process's environment
    and assignments from earlier records for expansion; the returned mapping contains
    only assignments made by the files.
    """
    expanded: dict[str, str] = {}
    inherited = os.environ if env is None else env
    for _path, text in sorted(files.items(), key=lambda item: item[0].name):
        for name, value in _env_d_records(text):
            if value is None or _ENV_NAME.fullmatch(name) is None:
                continue
            expanded[name] = _expand_env_d(value, expanded, inherited)
    return expanded


def _first_assignment_file(files: Mapping[Path, str], name: str) -> Path | None:
    """The first file with a syntactically accepted assignment to `name`."""
    for path, text in sorted(files.items(), key=lambda item: item[0].name):
        for found_name, value in _env_d_records(text):
            if found_name == name and value is not None:
                return path
    return None


def _env_d_records(text: str) -> Iterator[tuple[str, str | None]]:
    """The assignments parsed from one environment.d file, before expansion."""
    if "\0" in text:
        return

    pre_key, key_state, pre_value, value_state = range(4)
    value_escape, single_quote, double_quote, double_quote_escape = range(4, 8)
    comment, comment_escape = range(8, 10)
    value_states = {
        pre_value, value_state, value_escape, single_quote, double_quote,
        double_quote_escape,
    }
    state = pre_key
    key: list[str] = []
    value: list[str] | None = None
    last_key_whitespace: int | None = None
    last_value_whitespace: int | None = None

    def assignment() -> tuple[str, str | None]:
        key_end = len(key) if last_key_whitespace is None else last_key_whitespace
        value_end = 0 if value is None else len(value)
        if state == value_state and last_value_whitespace is not None:
            value_end = last_value_whitespace
        return "".join(key[:key_end]), None if value is None else "".join(value[:value_end])

    def reset() -> None:
        nonlocal key, value, last_key_whitespace, last_value_whitespace
        key = []
        value = None
        last_key_whitespace = None
        last_value_whitespace = None

    for character in text:
        if state == pre_key:
            if character in "#;":
                state = comment
            elif character not in _ENV_WHITESPACE:
                state = key_state
                key.append(character)
        elif state == key_state:
            if character in _ENV_NEWLINE:
                state = pre_key
                reset()
            elif character == "=":
                state = pre_value
                last_value_whitespace = None
            else:
                if character not in _ENV_WHITESPACE:
                    last_key_whitespace = None
                elif last_key_whitespace is None:
                    last_key_whitespace = len(key)
                key.append(character)
        elif state == pre_value:
            if character in _ENV_NEWLINE:
                yield assignment()
                state = pre_key
                reset()
            elif character == "'":
                state = single_quote
            elif character == '"':
                state = double_quote
            elif character == "\\":
                state = value_escape
            elif character not in _ENV_WHITESPACE:
                state = value_state
                if value is None:
                    value = []
                value.append(character)
        elif state == value_state:
            if character in _ENV_NEWLINE:
                yield assignment()
                state = pre_key
                reset()
            elif character == "\\":
                state = value_escape
                last_value_whitespace = None
            else:
                if value is None:
                    value = []
                if character not in _ENV_WHITESPACE:
                    last_value_whitespace = None
                elif last_value_whitespace is None:
                    last_value_whitespace = len(value)
                value.append(character)
        elif state == value_escape:
            state = value_state
            if character not in _ENV_NEWLINE:
                if value is None:
                    value = []
                value.append(character)
        elif state == single_quote:
            if character == "'":
                state = pre_value
            else:
                if value is None:
                    value = []
                value.append(character)
        elif state == double_quote:
            if character == '"':
                state = pre_value
            elif character == "\\":
                state = double_quote_escape
            else:
                if value is None:
                    value = []
                value.append(character)
        elif state == double_quote_escape:
            state = double_quote
            if character in _DOUBLE_QUOTE_ESCAPES:
                if value is None:
                    value = []
                value.append(character)
            elif character != "\n":
                if value is None:
                    value = []
                value.extend(("\\", character))
        elif state == comment:
            if character == "\\":
                state = comment_escape
            elif character in _ENV_NEWLINE:
                state = pre_key
        else:
            assert state == comment_escape
            state = pre_key if character in _ENV_NEWLINE else comment

    if state in value_states:
        yield assignment()


def _expand_env_d(value: str, assigned: Mapping[str, str],
                  env: Mapping[str, str]) -> str:
    """One environment.d value after the generator's variable substitutions."""
    word, curly, variable, raw_variable = range(4)
    test, default_value, alternate_value = range(4, 7)
    state = word
    start = 0
    test_start = 0
    variable_chars = 0
    nested = 0
    out: list[str] = []
    place = 0

    def lookup(name: str) -> str | None:
        if _ENV_NAME.fullmatch(name) is None:
            return None
        return assigned[name] if name in assigned else env.get(name)

    while place < len(value):
        character = value[place]
        if state == word:
            if character == "$":
                state = curly
        elif state == curly:
            if character == "{":
                out.append(value[start:place - 1])
                start = place - 1
                state = variable
                nested += 1
            elif character == "$":
                out.append(value[start:place])
                start = place + 1
                state = word
            elif character in _ENV_NAME_CHARACTERS:
                out.append(value[start:place - 1])
                start = place - 1
                state = raw_variable
            else:
                state = word
        elif state == variable:
            if character == "}":
                out.append(lookup(value[start + 2:place]) or "")
                start = place + 1
                state = word
                nested -= 1
            elif character == ":":
                variable_chars = place - start - 2
                state = test
        elif state == test:
            if character == "-":
                state = default_value
            elif character == "+":
                state = alternate_value
            else:
                state = word
            test_start = place + 1
        elif state in (default_value, alternate_value):
            if character == "{":
                nested += 1
            elif character == "}":
                nested -= 1
                if nested == 0:
                    found = lookup(value[start + 2:start + 2 + variable_chars])
                    if found is not None and state == alternate_value:
                        found = _expand_env_d(
                            value[test_start:place], assigned, env)
                    elif found is None and state == default_value:
                        found = _expand_env_d(
                            value[test_start:place], assigned, env)
                    out.append(found or "")
                    start = place + 1
                    state = word
        else:
            assert state == raw_variable
            if character not in _ENV_NAME_CHARACTERS:
                out.append(lookup(value[start + 1:place]) or "")
                start = place
                state = word
                continue
        place += 1

    if state == raw_variable:
        out.append(lookup(value[start + 1:place]) or "")
    else:
        out.append(value[start:place])
    return "".join(out)


def quote(arg: str) -> str:
    """One argument of an `Exec*=` line, by systemd's rules: `%` and `$` doubled, and a
    word that holds anything but plain characters put in double quotes, with `\\` and `"`
    escaped and a control character written as a C escape."""
    text = arg.replace("%", "%%").replace("$", "$$")
    if arg and _PLAIN.fullmatch(arg):
        return text
    out = []
    for ch in text:
        if ch in '\\"':
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def environment_line(name: str, value: str) -> str:  # noqa: MX3 -- systemd names this an Environment= line
    """One `Environment=` line setting `name` to `value`, by that setting's rules: the
    assignment in double quotes, `\\` and `"` escaped, a control character written as a
    C escape, `%` doubled (a specifier), and `$` left alone, since systemd expands no
    variable there. `quote`, which is the `Exec*=` quoting, would double the `$`."""
    out = []
    for ch in f"{name}={value}".replace("%", "%%"):
        if ch in '\\"':
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return 'Environment="' + "".join(out) + '"'


def unquote_env_line(line: str) -> tuple[str, str]:  # noqa: MX3 -- reads an Environment= line
    """Read back what `environment_line` writes for a unit's PATH readers."""
    prefix = 'Environment="'
    if not line.startswith(prefix) or not line.endswith('"'):
        raise ValueError("not a quoted Environment line")
    source = line[len(prefix):-1]
    out: list[str] = []
    place = 0
    escapes = {"\\": "\\", '"': '"', "n": "\n", "t": "\t"}
    while place < len(source):
        ch = source[place]
        if ch == '"':
            raise ValueError("a bare quote in an Environment line")
        if ch != "\\":
            out.append(ch)
            place += 1
            continue
        place += 1
        if place >= len(source):
            raise ValueError("a trailing backslash in an Environment line")
        escaped = source[place]
        if escaped in escapes:
            out.append(escapes[escaped])
            place += 1
            continue
        if escaped == "x" and place + 2 < len(source):
            digits = source[place + 1:place + 3]
            if re.fullmatch(r"[0-9A-Fa-f]{2}", digits):
                out.append(chr(int(digits, 16)))
                place += 3
                continue
        raise ValueError(f"unknown escape \\{escaped} in an Environment line")

    decoded: list[str] = []
    place = 0
    joined = "".join(out)
    while place < len(joined):
        if joined[place] != "%":
            decoded.append(joined[place])
            place += 1
            continue
        if place + 1 >= len(joined) or joined[place + 1] != "%":
            raise ValueError("a lone % in an Environment line")
        decoded.append("%")
        place += 2
    assignment = "".join(decoded)
    name, found, value = assignment.partition("=")
    if not found:
        raise ValueError("no assignment in an Environment line")
    return name, value


def shown_env_value(text: str, name: str) -> str | None:
    """The last value of `name` in systemd's `show-environment` output."""
    value = None
    prefix = name + "="
    for line in text.splitlines():
        if line.startswith(prefix):
            value = line[len(prefix):]
    if value is None or not value.startswith("$'"):
        return value
    if len(value) < 3 or not value.endswith("'"):
        raise ValueError("a dollar-single-quoted value has no closing quote")
    source = value[2:-1]
    out: list[str] = []
    place = 0
    simple = {"\\": "\\", "'": "'", '"': '"', "n": "\n", "t": "\t", "r": "\r",
              "a": "\a", "b": "\b", "f": "\f", "v": "\v", "e": "\x1b"}
    while place < len(source):
        ch = source[place]
        if ch == "'":
            raise ValueError("an unescaped quote in a dollar-single-quoted value")
        if ch != "\\":
            out.append(ch)
            place += 1
            continue
        place += 1
        if place >= len(source):
            raise ValueError("a trailing backslash in a dollar-single-quoted value")
        escaped = source[place]
        if escaped in simple:
            out.append(simple[escaped])
            place += 1
            continue
        if escaped == "x":
            found = re.match(r"[0-9A-Fa-f]{1,2}", source[place + 1:])
            if found:
                out.append(chr(int(found.group(), 16)))
                place += 1 + len(found.group())
                continue
        if escaped in "01234567":
            found = re.match(r"[0-7]{1,3}", source[place:])
            out.append(chr(int(found.group(), 8)))
            place += len(found.group())
            continue
        raise ValueError(f"unknown escape \\{escaped} in a dollar-single-quoted value")
    return "".join(out)


def command_line(argv: Sequence[str]) -> str:
    """An argv as the value of an `Exec*=` line."""
    return " ".join(quote(a) for a in argv)


def _unit_argv(value: str) -> tuple[str, ...] | None:
    """An ``ExecStart=`` value from a unit file, split as the writer quoted it."""
    import shlex

    try:
        return tuple(word.replace("$$", "$").replace("%%", "%")
                     for word in shlex.split(value))
    except ValueError:
        return None


def _exec_argv(value: str) -> tuple[str, ...] | None:
    """The ``argv[]=`` part of one ``systemctl show ExecStart`` value."""
    found = re.search(r"(?:^|[;{]\s*)argv\[\]=(.*?)(?:\s+;\s+[A-Za-z_]+\s*=|\s*})",
                      value)
    return _unit_argv(found.group(1)) if found else None


def _value(text: str) -> str:
    """A free-text value (a description): one line, `%` doubled, no trailing `\\` (which
    would join the next line to it)."""
    flat = "".join(" " if ord(ch) < 0x20 or ord(ch) == 0x7F else ch for ch in text)
    return flat.strip().rstrip("\\").replace("%", "%%")


def _path_value(path: str, what: str) -> str:
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in path) or path.endswith("\\"):
        raise RenderError("declaration", f"its {what} {path!r} cannot be written in a "
                                         "unit file")
    return path.replace("%", "%%")


def _listen(address: str, port: int) -> str:
    """A `ListenStream=` value: an IPv6 address in brackets, `%` (a scope's) doubled."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return f"{address}:{port}".replace("%", "%%")
    text = f"[{ip}]:{port}" if ip.version == 6 else f"{ip}:{port}"
    return text.replace("%", "%%")


def _v6(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).version == 6
    except ValueError:
        return False


def _installs(path: Path) -> bool:
    """True when the unit file at `path` has an install section (a link can name it)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return _text_installs(text)


def _text_installs(text: str | None) -> bool:
    """True when a unit's text has an install section. A service without one reads
    `static`: it has nothing to enable, so it is only started and stopped."""
    return any(line.strip() == "[Install]" for line in (text or "").splitlines())


def _user() -> str | None:
    """This account's name, for the lingering read."""
    try:
        import pwd

        return pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError):
        return os.environ.get("USER") or os.environ.get("LOGNAME")


def _blocks(text: str) -> list[dict[str, list[str]]]:
    """`systemctl show` output: blank-line-separated blocks of `key=value` lines. A key may
    repeat (one `ExecStart=` line per command), so each value is a list."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        fields: dict[str, list[str]] = {}
        for line in block.splitlines():
            key, sep, value = line.partition("=")
            if sep:
                fields.setdefault(key, []).append(value)
        if fields:
            out.append(fields)
    return out


def _one(block: Mapping[str, list[str]], key: str, default: str = "") -> str:
    values = block.get(key)
    return values[0] if values else default


def _by_id(ran: Ran, ids: Sequence[str]) -> dict[str, dict[str, list[str]]]:
    """The blocks of a `show` keyed by unit id: by each block's `Id` when it has one, else
    by position (systemctl prints one block per unit, in the order asked)."""
    blocks = _blocks(ran.stdout) if ran.ok else []
    out = {}
    for i, block in enumerate(blocks):
        unit = _one(block, "Id") or (ids[i] if i < len(ids) else "")
        out[unit] = block
    return out


def _gate_argv(spec: Spec) -> list[str]:
    from .. import paths

    try:
        gate = str(paths.script("moxi"))
    except FileNotFoundError:
        raise RenderError("command", f"{spec.unit}: no moxi in this environment, and a "
                                     "timer runs through its gate, `moxi run`") from None
    argv = [gate, "run"]
    if spec.switch:
        argv += ["--if", f"{spec.module}.{spec.switch}"]
    return argv + ["--record", spec.unit, "--", *spec.command]


def _disabled(text: str) -> bool:
    return DISABLED in text.split("\n")[1:2]


class SystemdBackend:
    """The `Backend` protocol on a systemd user manager."""

    name = "systemd"
    supervisor = "systemd"
    encoding = "utf-8"
    sockets = "units"
    #: The fence's runner when a call passes none: the real supervisor.
    runner = None

    def __init__(self, root: Path | None = None, *, env_d_dir: Path | None = None,
                 control_dir: Path | None = None, data_dir: Path | None = None):
        self._root = None if root is None else Path(root)
        self._env_d_dir = None if env_d_dir is None else Path(env_d_dir)
        self._control_dir = None if control_dir is None else Path(control_dir)
        self._data_dir = None if data_dir is None else Path(data_dir)

    @property
    def root(self) -> Path:
        """The unit directory, read from the environment at each call unless fixed."""
        return self._root if self._root is not None else unit_dir()

    def person_dirs(self) -> tuple[Path, ...]:
        """The person's own folders whose `NAME.service.d` and `NAME.socket.d` drop-ins a
        whole put-back removes: the unit directory, `systemd/user.control` beside it
        (where `systemctl --user set-property` writes), and `systemd/user` in the data
        folder (`$XDG_DATA_HOME`, else `~/.local/share`). A backend with a fixed root
        has only the folders it was given."""
        if self._root is not None:
            dirs = [self._root, self._control_dir, self._data_dir]
        else:
            dirs = [unit_dir(), self._control_dir or user_control_dir(),
                    self._data_dir or user_data_unit_dir()]
        out: list[Path] = []
        for found in dirs:
            if found is not None and found not in out:
                out.append(found)
        return tuple(out)

    def path_source(self) -> PathSource | None:
        """The person's environment.d source for PATH, read at each call."""
        return env_d_path_source(
            self._env_d_dir if self._env_d_dir is not None else user_env_d_dir())

    def split_path(self, text: str) -> tuple[str | None, str]:
        """The last PATH carried by service text, and the text without any PATH line."""
        value: str | None = None
        rest: list[str] = []
        for line in text.splitlines(keepends=True):
            plain = line.rstrip("\r\n")
            if not plain.startswith('Environment="PATH='):
                rest.append(line)
                continue
            name, value = unquote_env_line(plain)
            if name != "PATH":
                raise ValueError(f"the line assigns {name}, not PATH")
        return value, "".join(rest)

    def search_path(self, module: str, name: str, kind: str, fence: Fence) -> SearchPath:
        """The PATH the written service starts with, from its file or user manager."""
        path = self.files(module, name, kind)[0]
        if not path.exists():
            return SearchPath(None, "", _path.NOT_INSTALLED)
        try:
            text = path.read_text(encoding=self.encoding, errors="replace")
        except OSError as exc:
            return SearchPath(None, "the unit file", f"it can't be read: {exc}")
        try:
            value = self.split_path(text)[0]
        except ValueError as exc:
            return SearchPath(None, "the unit file", f"its PATH line can't be read: {exc}")
        if value is not None:
            from . import write_fix
            return SearchPath(value, "the unit file, from your terminal record", None,
                              write_fix(module))
        fix = self._path_fix(module, kind)
        ran = fence.run("show-environment")
        if not ran.ok:
            return SearchPath(None, "the user manager", ran.failure())
        try:
            value = shown_env_value(ran.stdout, "PATH")
        except ValueError as exc:
            return SearchPath(None, "the user manager", f"its PATH can't be read: {exc}")
        if value is None:
            return SearchPath(None, "the user manager", "the user manager has no PATH")
        return SearchPath(value, "the user manager", None, fix)

    def _path_fix(self, module: str, kind: str) -> str:
        from ..terminal._lines import RECORD_COMMAND
        from . import write_fix
        source = self.path_source()
        if source is not None and source.problem is None:
            fix = (f"add the folder to {source.file} (PATH=<folder>:$PATH), then run "
                   "systemctl --user daemon-reload")
            if kind == "daemon":
                fix += "; a running daemon takes it at its next start"
            return fix
        if source is not None:
            return f"make {source.file} readable"
        if _path.recorded_path().value is not None:
            return write_fix(module)
        return f"type {RECORD_COMMAND} in your own terminal, then {write_fix(module)}"

    def _stem(self, module: str, name: str) -> str:
        """`moxi-<module>-<name>`, or `moxi-<tag>-<module>-<name>` for a tagged home."""
        tag = home_tag()
        return f"moxi-{module}-{name}" if tag is None else f"moxi-{tag}-{module}-{name}"

    # -- writing ---------------------------------------------------------------------------

    def render(self, spec: Spec) -> tuple[Rendered, ...]:
        root, stem = self.root, self._stem(spec.module, spec.name)
        head = [f"{MARK}{spec.unit}"] + ([DISABLED] if not spec.enabled else [])
        doc = f"Moxi {spec.module}: {spec.doc}"
        if spec.kind == "daemon":
            sockets = []
            if spec.socket is not None:
                for place, address in spec.socket.listens:
                    unit = f"{socket_name(stem, place)}.socket"
                    socket = head + ["[Unit]",
                                     f"Description={_value(f'{doc} (socket {address})')}",
                                     "", "[Socket]",
                                     f"ListenStream={_listen(address, spec.socket.port)}"]
                    if _v6(address):
                        # Never also the IPv4 port, which another unit of the set holds.
                        socket.append("BindIPv6Only=ipv6-only")
                    socket += [f"Service={stem}.service", "", "[Install]",
                               "WantedBy=sockets.target"]
                    sockets.append((root / unit, _text(socket)))
            service = head + ["[Unit]", f"Description={_value(doc)}", "", "[Service]",
                              "Type=simple", *_env(spec),
                              f"ExecStart={command_line(spec.command)}"]
            if sockets:
                # By default a service is handed only the socket unit of its own name.
                service.append("Sockets=" + " ".join(path.name for path, _ in sockets))
            if spec.cwd:
                service.append(f"WorkingDirectory={_path_value(spec.cwd, 'cwd')}")
            service += ["Restart=on-failure", "RestartSec=2"]
            if spec.stop == "process":
                service.append("KillMode=process")
            if spec.memory_high:
                service.append(f"MemoryHigh={spec.memory_high}")
            if spec.memory_swap_max:
                service.append(f"MemorySwapMax={spec.memory_swap_max}")
            if spec.slice_name:
                service.append(f"Slice={spec.slice_name}")
            if not sockets or spec.socket.start == "login":
                # Under "connection" a daemon with sockets has no install section: they
                # start it, a login doesn't.
                service += ["", "[Install]", "WantedBy=default.target"]
            out = [Rendered("daemon", ((root / f"{stem}.service", _text(service)),))]
            if sockets:
                out.append(Rendered("socket", tuple(sockets)))
            return tuple(out)
        service = head + ["[Unit]", f"Description={_value(doc)}", "", "[Service]",
                          "Type=oneshot", *_env(spec),
                          f"ExecStart={command_line(_gate_argv(spec))}"]
        if spec.cwd:
            service.append(f"WorkingDirectory={_path_value(spec.cwd, 'cwd')}")
        if spec.stop == "process":
            # What a run starts outlives it: the run's end kills only the gate's process.
            service.append("KillMode=process")
        timer = head + ["[Unit]", f"Description={_value(doc + ' (schedule)')}", "",
                        "[Timer]"]
        schedule = spec.schedule
        if schedule is None:
            raise RenderError("declaration", f"{spec.unit}: a timer with no schedule")
        if schedule.every:
            timer += [f"OnActiveSec={schedule.every}min",
                      f"OnUnitActiveSec={schedule.every}min"]
        else:
            days = "" if schedule.daily else ",".join(
                _DAY_NAMES[d] for d in schedule.days) + " "
            timer += [f"OnCalendar={days}*-*-* {h:02d}:{m:02d}:00" for h, m in schedule.at]
            timer.append("Persistent=false")
        timer += ["AccuracySec=1s", "", "[Install]", "WantedBy=timers.target"]
        return (Rendered("timer", ((root / f"{stem}.service", _text(service)),
                                   (root / f"{stem}.timer", _text(timer)))),)

    def mark(self, text: str) -> str | None:
        first = text.split("\n", 1)[0]
        return first[len(MARK):].strip() or None if first.startswith(MARK) else None

    def enabled(self, text: str) -> bool:
        return not _disabled(text)

    def marked(self, module: str) -> tuple[UnitRef, ...]:
        root = self.root
        prefix = self._stem(module, "")
        found: dict[tuple[str, str], Path] = {}
        sockets: dict[str, list[tuple[int, Path]]] = {}
        texts: dict[Path, str] = {}
        try:
            entries = sorted(root.iterdir())
        except OSError:
            return ()
        for path in entries:
            if (not path.name.startswith(prefix) or path.suffix not in _SUFFIXES
                    or not path.is_file()):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            mark = self.mark(text)
            if not mark or "/" not in mark:
                continue
            owner, _, name = mark.partition("/")
            if owner != module:
                continue
            stem = self._stem(module, name)
            # Only a file at a name `render` gives this mark is the writer's: a daemon's
            # socket units at the socket names of its stem.
            if path.suffix == ".socket":
                place = socket_place(stem, path.stem)
                if place is not None:
                    texts[path] = text
                    sockets.setdefault(name, []).append((place, path))
                continue
            if path.stem != stem:
                continue
            texts[path] = text
            found[(name, path.suffix)] = path
        out = []
        for name, placed in sockets.items():
            found[(name, ".socket")] = min(placed)[1]
        for (name, suffix), path in sorted(found.items()):
            if suffix == ".socket":
                files = tuple(p for _, p in sorted(sockets[name]))
                out.append(UnitRef(module, name, "socket", tuple(p.name for p in files),
                                   files, all(self.enabled(texts[p]) for p in files)))
            elif suffix == ".timer":
                service = path.with_suffix(".service")
                files = (service, path) if service in texts else (path,)
                out.append(UnitRef(module, name, "timer", (path.name, service.name), files,
                                   all(self.enabled(texts[p]) for p in files)))
            elif (name, ".timer") not in found:
                out.append(UnitRef(module, name, "daemon", (path.name,), (path,),
                                   self.enabled(texts[path])))
        return tuple(out)

    def socket_files(self) -> tuple[tuple[Path, str, tuple[tuple[str, int], ...]], ...]:
        try:
            entries = sorted(self.root.iterdir())
        except OSError:
            return ()
        out = []
        for path in entries:
            if path.suffix != ".socket" or not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            mark = self.mark(text)
            if not mark:
                continue
            listens = tuple(found for line in text.splitlines()
                            if line.startswith("ListenStream=")
                            and (found := listen_address(
                                line.partition("=")[2].replace("%%", "%"))) is not None)
            if listens:
                out.append((path, mark, listens))
        return tuple(out)

    def _id(self, change: UnitChange) -> str:
        """The unit `enable` and `disable` take for a change: a timer's `.timer`, a
        daemon's `.service`, a socket set's first unit."""
        stem = self._stem(change.module, change.name)
        return {"daemon": f"{stem}.service", "socket": f"{stem}.socket",
                "timer": f"{stem}.timer"}[change.kind]

    def apply(self, changes: Sequence[UnitChange], *, restart: bool, io: ApplyIO) -> None:
        """systemd's order: each remove disabled with `--now` (socket units before their
        service), and with them each unit a socket set drops; removed and dropped files
        deleted, foreign files moved aside, new and changed files written; one
        `daemon-reload`; then each written unit enabled and started; with `restart=True`,
        running unchanged daemons whose entry says `upgrade = "restart"` restarted. After
        the first new daemon, the lingering advice when lingering is off.

        A daemon with a socket: its socket units are started before its service, and none
        while it runs, which systemd refuses (`SocketStarts` holds the rule): a new or
        changed daemon's service is started after its sockets even when it was idle, and
        an `upgrade = "keep"` daemon whose socket set is unchanged is left as it is. A
        service with no install section (`start = "connection"`) is started, restarted
        and stopped, never enabled or disabled; one with an install section (`start =
        "login"`) is enabled in the step that starts it.

        The login link follows the new service text: a daemon whose old service text had
        an install section and whose new one has none is disabled (without `--now`) with
        the removes, so its old link goes; that is never so from `"login"` to
        `"login"`."""
        fence = io.fence
        removes = sorted((c for c in changes if c.action == "remove"),
                         key=lambda c: c.kind != "socket")
        writes = [c for c in changes if c.action in ("add", "change")]
        keeps = [c for c in changes if c.action == "keep"]
        gone = [change for change in removes if self._remove(io, change)]
        dropped = {id(change): self._drop(io, change) for change in writes
                   if change.dropped}
        for change in writes:
            self._unlink_login(io, change)
        # Read before the files are written: how each socket unit stands to its file, and
        # which socket daemons' services run.
        starts = SocketStarts(self, writes, keeps, restart=restart, socketed=_socketed,
                              installs=_text_installs, login_only=_login_only)
        starts.read(fence)
        for change in gone:
            io.delete(change)
        for change in writes:
            if id(change) in dropped:
                io.drop(replace(change, dropped=dropped[id(change)]))
            io.write(change)
        if gone or writes:
            ran = fence.run("daemon-reload")
            if not ran.ok:
                for change in writes:
                    io.fail(change, ran)
                for change in gone:
                    io.fail(change, ran, "the unit files are deleted; run `systemctl "
                                         "--user daemon-reload` once the cause is fixed")
                return
        lingered = False
        for change in writes:
            if starts.owns(change):
                started = starts.start(io, change)
            else:
                started = self._start(io, change)
            if started and change.kind == "daemon" and change.action == "add" \
                    and change.enabled and not lingered:
                lingered = True
                self._linger(io, change)
        starts.restart_kept(io)
        if restart:
            daemons = [c for c in keeps if c.kind == "daemon" and c.enabled
                       and not starts.owns(c)
                       and c.entry.get("upgrade", "restart") == "restart"]
            try:
                running = self.running([self._id(c) for c in daemons], fence)
            except ReadError as exc:
                for change in daemons:
                    io.fail(change, exc.ran, "the unit is written; restart it with "
                                             f"`systemctl --user restart {self._id(change)}`")
                return
            for change in daemons:
                if self._id(change) in running:
                    self._run(io, change, "restart", self._id(change))

    def _remove(self, io: ApplyIO, change: UnitChange) -> bool:
        """Disable and stop a removed unit (a timer's run in progress too; every unit of
        a socket set; a service with no install section only stopped); False, with the
        files left in place, when the supervisor refuses."""
        from . import write_fix
        remedy = (f"the unit is left in place; fix the cause and run "
                  f"`{write_fix(change.module)}`")
        if change.kind == "socket":
            units = [path.name for path in change.paths]
        else:
            units = [self._id(change)]
        static = change.kind == "daemon" and bool(change.paths) and not _installs(
            change.paths[0])
        for unit in units:
            ran = (io.fence.run("stop", unit) if static
                   else io.fence.run("disable", "--now", unit))
            if not ran.ok and not (static and _not_loaded(ran)):
                io.fail(change, ran, remedy)
                return False
        if change.kind == "timer":
            ran = io.fence.run("stop", f"{self._stem(change.module, change.name)}.service")
            if not ran.ok and not _not_loaded(ran):
                io.fail(change, ran, remedy)
                return False
        return True

    def _drop(self, io: ApplyIO, change: UnitChange) -> tuple[Path, ...]:
        """Disable and stop each socket unit a set drops; the ones the supervisor let go,
        whose files are then deleted. One it refuses keeps its file, so the next plan
        drops it again."""
        from . import write_fix
        out = []
        for path in change.dropped:
            ran = io.fence.run("disable", "--now", path.name)
            if ran.ok:
                out.append(path)
            else:
                io.fail(change, ran, f"{path.name} is left in place; fix the cause and run "
                                     f"`{write_fix(change.module)}`")
        return tuple(out)

    def _unlink_login(self, io: ApplyIO, change: UnitChange) -> None:
        """A changed daemon's service whose old text has an install section and whose new
        text has none (it gains a socket under `start = "connection"`, or switches to
        it): `disable` it without `--now`, so the login link the old text made goes and a
        login no longer starts it. Whether it stops is the start rule's to decide."""
        if (change.kind == "daemon" and change.action == "change" and change.paths
                and _installs(change.paths[0]) and not _text_installs(change.text)):
            self._run(io, change, "disable", self._id(change))

    def _start(self, io: ApplyIO, change: UnitChange) -> bool:
        """Enable and start a written daemon or timer as its change asks. True when every
        step it ran passed."""
        unit = self._id(change)
        if not change.enabled:
            if change.action == "change" and change.enabled_before:
                return self._run(io, change, "disable", "--now", unit)
            return True
        if change.action == "add" or change.enabled_before is False:
            return self._run(io, change, "enable", "--now", unit)
        if _keeps(change):
            if self._run(io, change, "enable", unit):
                io.say(change, f"{unit} rewritten; the new code runs from its next start")
                return True
            return False
        return self._run(io, change, "enable", unit) and self._run(io, change, "restart",
                                                                     unit)

    def _linger(self, io: ApplyIO, change: UnitChange) -> None:
        """The lingering advice, when `loginctl` says lingering is off for this user. The
        writer never turns it on: it is a login policy for the account on the whole
        machine."""
        user = _user()
        if not user or not re.fullmatch(r"[A-Za-z0-9._-]+", user):
            return
        ran = io.fence.run("linger", user)
        if not ran.ok:
            return
        if any(line.strip() == "Linger=no" for line in ran.stdout.splitlines()):
            for line in LINGER:
                io.say(change, line.format(user=user))

    def _run(self, io: ApplyIO, change: UnitChange, verb: str, *args: str) -> bool:
        ran = io.fence.run(verb, *args)
        if not ran.ok:
            io.fail(change, ran)
        return ran.ok

    # -- acting and reading ----------------------------------------------------------------

    def own(self, ref: str) -> bool:
        return ref.startswith("moxi-")

    def foreign(self, ref: str, fence: Fence | None, kind: str | None = None) -> UnitRef:
        """A foreign unit; a timer's ids are its `.timer` and the unit its `Triggers`
        names, or, with `fence` None (no supervisor call), its `.timer` alone. Its kind
        is its suffix's, whatever `kind` says."""
        if ref.endswith(".timer"):
            if fence is None:
                return UnitRef(None, ref, "timer", (ref,))
            ran = fence.run("show", "--property=Id,Triggers", ref)
            block = _by_id(ran, [ref]).get(ref, {})
            triggers = tuple(_one(block, "Triggers").split())
            return UnitRef(None, ref, "timer", (ref, *triggers))
        return UnitRef(None, ref, "daemon", (ref,))

    def ids(self, module: str, name: str, kind: str) -> tuple[str, ...]:
        """The ids the writer gives a unit: a daemon's `.socket` (file or not), each
        `<stem>-<k>.socket` whose file is there, in unit order, then its `.service`; a
        timer's `.timer` then its `.service`."""
        stem = self._stem(module, name)
        if kind == "timer":
            return (f"{stem}.timer", f"{stem}.service")
        return (f"{stem}.socket", *self._more_sockets(stem), f"{stem}.service")

    def files(self, module: str, name: str, kind: str) -> tuple[Path, ...]:
        """The unit files the writer gives a unit: a daemon's `.service` and `.socket`,
        file or not, then each `<stem>-<k>.socket` there; a timer's `.service` and
        `.timer`."""
        stem = self._stem(module, name)
        if kind == "timer":
            names = (f"{stem}.service", f"{stem}.timer")
        else:
            names = (f"{stem}.service", f"{stem}.socket", *self._more_sockets(stem))
        return tuple(self.root / unit for unit in names)

    def _more_sockets(self, stem: str) -> tuple[str, ...]:
        """The `<stem>-<k>.socket` files there, in unit order, marked or not."""
        placed = []
        try:
            entries = list(self.root.glob(f"{stem}-*.socket"))
        except OSError:
            return ()
        for path in entries:
            place = socket_place(stem, path.stem)
            if place:
                placed.append((place, path.name))
        return tuple(name for _, name in sorted(placed))

    def _socket_of(self, unit: UnitRef) -> tuple[str, ...]:
        """A marked daemon's socket units, in unit order: each file at a socket name of
        its stem that carries its mark."""
        if unit.kind != "daemon" or not unit.marked:
            return ()
        for ref in self.marked(unit.module):
            if ref.kind == "socket" and ref.name == unit.name:
                return ref.ids
        return ()

    def act(self, act: str, unit: UnitRef, fence: Fence) -> Acted:
        """A daemon with socket units has them acted on first, in unit order, for every
        act but `restart`, which restarts the service alone. A marked service with no
        install section (a socket daemon under `start = "connection"`) gets `start` and
        `stop` for `enable` and `disable`; one with an install section `enable --now` and
        `disable --now`."""
        lines: list[str] = []
        ok = True

        def run(verb: str, *args: str) -> bool:
            nonlocal ok
            ran = fence.run(verb, *args)
            if not ran.ok and not (verb == "stop" and _not_loaded(ran)):
                ok = False
                lines.append(ran.failure())
                return False
            return True

        if act not in ("start", "stop", "restart", "enable", "disable"):
            raise ValueError(f"no such act {act!r}")
        if unit.kind == "timer":
            service = unit.ids[1:2]
            if act in ("enable", "disable"):
                run(act, "--now", unit.ids[0])
            elif not service:
                ok, lines = False, [f"{unit.ids[0]} triggers no unit"]
            elif act == "restart":
                if run("stop", *service):
                    run("start", *service)
            else:
                run(act, *service)
        else:
            sockets, service = self._socket_of(unit), unit.ids[0]
            static = unit.marked and self._static(unit)
            if act == "restart":
                run("restart", service)
            else:
                for one in sockets:
                    run(*((act, "--now", one) if act in ("enable", "disable")
                          else (act, one)))
                if act in ("enable", "disable") and static:
                    run("start" if act == "enable" else "stop", service)
                elif act in ("enable", "disable"):
                    run(act, "--now", service)
                else:
                    run(act, service)
        return Acted(unit.module, unit.name, act, ok, tuple(lines))

    def running(self, ids: Sequence[str], fence: Fence) -> frozenset[str]:
        if not ids:
            return frozenset()
        ran = fence.run("show", "--property=Id,ActiveState", *ids)
        if not ran.ok:
            raise ReadError(ran)
        return frozenset(unit for unit, block in _by_id(ran, ids).items()
                         if _one(block, "ActiveState") in ("active", "activating",
                                                           "reloading"))

    def stop_id(self, unit: str, fence: Fence) -> Ran:
        return fence.run("stop", unit)

    def start_id(self, unit: str, fence: Fence) -> Ran:
        return fence.run("start", unit)

    def status(self, units: Sequence[UnitRef], fence: Fence) -> list[UnitState]:
        """One `show` over every id of `units`, and, when a foreign timer came without the
        unit its `Triggers` names, one more for those units.

        A timer's state is its `.timer`'s, so it reads `active` while armed whatever its
        runs did; its service's `Result` and `ExecMainStatus` go in `last`. When the first
        `show` fails, every unit is `unknown` with the failure in `detail`. A marked
        daemon whose service text has no install section reads `static`, so its `enabled`
        is its socket's from the same read; one with an install section keeps its
        service's own `UnitFileState`."""
        ids = list(dict.fromkeys(i for u in units for i in u.ids))
        if not ids:
            return []
        ran = fence.run("show", f"--property={STATUS_PROPERTIES}", *ids)
        shown = _by_id(ran, ids)
        units = list(units)
        later = []
        for i, unit in enumerate(units):
            if unit.kind == "timer" and not unit.marked and len(unit.ids) == 1:
                triggers = tuple(_one(shown.get(unit.ids[0], {}), "Triggers").split())
                if triggers:
                    units[i] = UnitRef(None, unit.name, "timer", (unit.ids[0], *triggers),
                                       unit.paths, unit.enabled)
                    later += [t for t in triggers if t not in shown]
        unread: Ran | None = None
        if ran.ok and later:
            later = list(dict.fromkeys(later))
            more = fence.run("show", f"--property={STATUS_PROPERTIES}", *later)
            shown.update(_by_id(more, later))
            unread = None if more.ok else more
        states = [self._state(unit, shown, ran) for unit in units]
        if unread is not None:
            # The timers read; the units they trigger did not, so no last result is
            # known for them. Their state is their `.timer`'s, read above.
            states = [replace(state, detail=f"{state.detail}; its triggered unit could not "
                                            f"be read: {unread.failure()}")
                      if unit.kind == "timer" and not unit.marked and len(unit.ids) > 1
                      and unit.ids[1] in later and state.state != "unknown" else state
                      for unit, state in zip(units, states)]
        return enabled_by_socket(units, states, self._static)

    def _static(self, unit: UnitRef) -> bool:
        """Whether a marked daemon's service has no install section."""
        return not _installs(unit.paths[0] if unit.paths else self.root / unit.ids[0])

    def _state(self, unit: UnitRef, shown: Mapping, ran: Ran) -> UnitState:
        if unit.kind == "socket" and ran.ok:
            return socket_state(unit, self.name,
                                [_socket_read(i, shown.get(i, {})) for i in unit.ids],
                                self.log(unit))
        head = shown.get(unit.ids[0], {})
        service = shown.get(unit.ids[1], {}) if unit.kind == "timer" and len(
            unit.ids) > 1 else head
        if not ran.ok:
            return UnitState(unit.module, unit.name, unit.kind, self.name, "unknown",
                             detail=ran.failure())
        if not head or _one(head, "LoadState") == "not-found":
            return UnitState(unit.module, unit.name, unit.kind, self.name, "missing",
                             detail="not-found")
        active, sub = _one(head, "ActiveState"), _one(head, "SubState")
        state = ("active" if active in ("active", "activating", "reloading")
                 else "failed" if active == "failed" else "inactive")
        raw = _one(head, "UnitFileState")
        enabled = {"enabled": True, "disabled": False}.get(raw)
        detail = f"{active} ({sub})" if sub else active
        if raw:
            detail += f", {raw}"
        restarts = _one(service, "NRestarts")
        if unit.kind == "daemon" and restarts not in ("", "0"):
            detail += f", restarted {restarts} times"
        pid = _int(_one(service, "MainPID")) if unit.kind != "socket" else None
        since = _since(head) if state == "active" else None
        ended = code = next_run = None
        if unit.kind == "daemon" and state != "active":
            ended, code = _ended(head)
        elif unit.kind == "timer" and state == "active":
            next_run = _next_run(head)
        last = None
        if unit.kind == "timer" and service and service is not head:
            last = {"result": _one(service, "Result"),
                    "status": _one(service, "ExecMainStatus")}
        wrapped = None
        held = None
        if unit.kind == "timer" and not unit.marked and service is not head:
            wrapped = self._wrapped(unit.ids[0], _one(service, "DropInPaths").split())
        elif unit.kind == "daemon" and not unit.marked:
            held = self._held(unit.name, _one(head, "DropInPaths").split())
        # The unit the `.timer` names, from its own block: a timer names one.
        named = _one(head, "Triggers").split() if unit.kind == "timer" else []
        return UnitState(unit.module, unit.name, unit.kind, self.name, state, pid=pid,
                         since=since, last=last, detail=detail, log=self.log(unit),
                         enabled=enabled, held=held, wrapped=wrapped,
                         triggers=named[0] if named else None, ended=ended, exit=code,
                         next_run=next_run)

    def log(self, unit: UnitRef) -> str | None:
        """`journalctl --user -u <unit>`: a timer's service, where its runs write; a
        socket set's every unit, one `-u` each."""
        if unit.kind == "socket":
            return "journalctl --user " + " ".join(f"-u {i}" for i in unit.ids)
        target = unit.ids[1] if unit.kind == "timer" and len(unit.ids) > 1 else unit.ids[0]
        return f"journalctl --user -u {target}"

    # -- a foreign timer's wrap ----------------------------------------------------------------

    def definition(self, ref: str, fence: Fence) -> Definition:
        """`ref`'s definition as the manager has it loaded, from `show`: for a `.timer`
        its `TIMER_FIELDS`, then the `SERVICE_FIELDS` of each service its `Triggers`
        names; for a `.service` its own. `NeedDaemonReload` is kept, so a unit file
        changed and not yet reloaded reads as a change. What a wrap of the timer adds to
        its service (the gate's `ExecCondition=` and `ExecStopPost=`) is left out."""
        def no(problem: str) -> Definition:
            return Definition(ref, self.name, problem=problem)

        if not ref.endswith((".timer", ".service")):
            return no(f"{ref} is not a .timer or a .service")
        fields: list[tuple[str, str, str]] = []
        services = [ref]
        if ref.endswith(".timer"):
            ran = fence.run("show", "--property=Id,LoadState," + ",".join(TIMER_FIELDS), ref)
            if not ran.ok:
                return no(ran.failure())
            timer = _by_id(ran, [ref]).get(ref, {})
            if _one(timer, "LoadState") != "loaded":
                return no(f"{ref} is not loaded ({_one(timer, 'LoadState') or 'not found'})")
            fields += [(ref, name, _unscheduled(value)) for name in TIMER_FIELDS
                       for value in timer.get(name, [])]
            services = [u for u in _one(timer, "Triggers").split() if u.endswith(".service")]
        if not services:
            return Definition(ref, self.name, tuple(fields))
        names = ["Id", "LoadState", "DropInPaths", *SERVICE_FIELDS,
                 *(f"{name}Ex" for name in EXEC_FIELDS)]
        ran = fence.run("show", "--property=" + ",".join(names), *services)
        if not ran.ok:
            return no(ran.failure())
        shown = _by_id(ran, services)
        for service in services:
            block = shown.get(service, {})
            if _one(block, "LoadState") != "loaded":
                return no(f"{service} is not loaded "
                          f"({_one(block, 'LoadState') or 'not found'})")
            paths = _one(block, "DropInPaths").split()
            wrapped = self._wrapped(ref, paths) if ref.endswith(".timer") else None
            held = self._held(ref, paths) if ref.endswith(".service") else False
            for name in SERVICE_FIELDS:
                if name not in EXEC_FIELDS:
                    fields += [(service, name, value) for value in block.get(name, [])]
                    continue
                skipped_hold = False
                for value in block.get(f"{name}Ex", block.get(name, [])):
                    value = _unrun(value)
                    if held and not skipped_hold and _hold_form(name, value):
                        skipped_hold = True
                    elif not (wrapped and _wrap_form(name, value, wrapped)):
                        fields.append((service, name, value))
        return Definition(ref, self.name, tuple(fields))

    def log_lines(self, unit: UnitRef, count: int, fence: Fence):
        """Whole lines from the end of the unit's journal, with earlier entries read
        up to the fence's limit to establish line boundaries for each stream."""
        target = self._journal_unit(unit)
        if target is None:
            return (), f"{unit.name}: its service could not be identified"
        ran = fence.run("journal", target, str(JOURNAL_MAX))
        if not ran.ok:
            return (), ran.failure()
        return journal_lines(ran.stdout, count), None

    @staticmethod
    def _journal_unit(unit: UnitRef) -> str | None:
        """A timer's service, when identified, or a daemon's own journal."""
        if unit.kind == "timer":
            services = [name for name in unit.ids[1:] if name.endswith(".service")]
            return services[0] if len(services) == 1 else None
        services = [i for i in unit.ids if i.endswith(".service")]
        return services[-1] if services else unit.ids[0]

    def schedule(self, ref: str, fence: Fence):
        """`ref`'s schedule as the manager has it loaded, from one `show` of its
        triggers and timing modifiers."""
        from ._types import TimerSchedule

        if not ref.endswith(".timer"):
            return TimerSchedule(ref, self.name, problem=f"{ref} is not a .timer")
        ran = fence.run("show", "--property=Id,LoadState," + ",".join(_SCHEDULE_FIELDS), ref)
        if not ran.ok:
            return TimerSchedule(ref, self.name, problem=ran.failure())
        timer = _by_id(ran, [ref]).get(ref, {})
        if _one(timer, "LoadState") != "loaded":
            return TimerSchedule(ref, self.name, problem=f"{ref} is not loaded "
                                 f"({_one(timer, 'LoadState') or 'not found'})")
        return _read_schedule(ref, timer, self.name)

    def armed_timers(self, fence: Fence) -> ArmedTimers:
        """Active timers whose file or enable link is in the user unit directory, plus
        transient timers made in the user manager."""
        listed = fence.run("timers")
        if not listed.ok:
            return ArmedTimers(self.name, problem=listed.failure())
        refs = sorted({line.split(None, 1)[0] for line in listed.stdout.splitlines()
                       if line.strip() and line.split(None, 1)[0].endswith(".timer")})
        if not refs:
            return ArmedTimers(self.name)
        shown = fence.run("show", "--property=Id,FragmentPath,Transient", *refs)
        if not shown.ok:
            return ArmedTimers(self.name, problem=shown.failure())
        blocks = _by_id(shown, refs)
        own = []
        for ref in refs:
            block = blocks.get(ref, {})
            fragment = _one(block, "FragmentPath")
            if (_one(block, "Transient") == "yes" or self._user_timer_path(ref)
                    or (fragment and Path(fragment).is_file()
                        and Path(fragment).is_relative_to(self.root))):
                own.append(ref)
        return ArmedTimers(self.name, tuple(own))

    def _user_timer_path(self, ref: str) -> bool:
        try:
            return any(path.name == ref for path in self.root.rglob(ref))
        except OSError:
            return False

    def program(self, ref: str, fence: Fence, written: Written | None) -> Program:
        """The loaded service's one ``ExecStart``, with Moxi's recorded gate removed."""
        from ._written import past_gate

        def no(problem: str) -> Program:
            return Program(ref, self.name, problem=problem)

        service = ref
        if ref.endswith(".timer"):
            ran = fence.run("show", "--property=Id,LoadState,Triggers", ref)
            if not ran.ok:
                return no(ran.failure())
            timer = _by_id(ran, [ref]).get(ref, {})
            if _one(timer, "LoadState") != "loaded":
                return no(f"{ref} is not loaded ({_one(timer, 'LoadState') or 'not found'})")
            services = [unit for unit in _one(timer, "Triggers").split()
                        if unit.endswith(".service")]
            if len(services) != 1:
                return no(f"{ref} triggers {len(services)} services, not one")
            service = services[0]
        elif not ref.endswith(".service"):
            return no(f"{ref} is not a .timer or a .service")
        ran = fence.run("show", "--property=Id,LoadState,ExecStart", service)
        if not ran.ok:
            return no(ran.failure())
        block = _by_id(ran, [service]).get(service, {})
        if _one(block, "LoadState") != "loaded":
            return no(f"{service} is not loaded ({_one(block, 'LoadState') or 'not found'})")
        starts = [value for value in block.get("ExecStart", ()) if value.strip()]
        if len(starts) != 1:
            return no(f"{service} has {len(starts)} ExecStart lines, not one")
        argv = _exec_argv(starts[0])
        if argv is None:
            return no(f"{service}'s ExecStart could not be read")
        recorded = None
        if written is not None:
            for path, text in written.files:
                if path.suffix == ".service":
                    line = re.search(r"(?m)^ExecStart=(.*)$", text)
                    recorded = _unit_argv(line.group(1)) if line else None
                    break
        return Program(ref, self.name, past_gate(argv, recorded))

    def differs(self, written: Written, fence: Fence) -> Difference:
        """What differs between the recorded unit and its files now; see `_differs`."""
        return self._differs(written, fence)

    def _differs(self, written: Written, fence: Fence) -> Difference:
        """Each recorded file (the service, a timer's `.timer`, a daemon's sockets) whose
        bytes are not the recorded text, and each `*.conf` drop-in in a folder named for
        one of them exactly (`NAME.service.d`, `NAME.socket.d`, `NAME.timer.d`) in one of
        `person_dirs`, unless it carries one of Moxi's marks. One `show` of the units
        gives `NeedDaemonReload` and the `DropInPaths` the manager has loaded: each one
        outside those folders that sets `ExecStart=` is `left`, and each other one
        `beside`. A file it can't read is the `problem`."""
        def no(problem: str, left=()) -> Difference:
            return Difference(written.module, written.name, self.name, left=tuple(left),
                              problem=problem)

        recorded = [(path, text) for path, text in written.files
                    if path.suffix in _SUFFIXES]
        if not any(path.suffix == ".service" for path, _ in recorded):
            return no("the write record has no systemd service file")
        names = [path.name for path, _ in recorded]
        ran = fence.run("show", "--property=Id,LoadState,DropInPaths,NeedDaemonReload",
                        *names)
        if not ran.ok:
            return no(ran.failure())
        shown = _by_id(ran, names)
        files: list[DiffFile] = []
        problems: list[str] = []
        for path, text in recorded:
            try:
                now = path.read_bytes()
            except FileNotFoundError:
                files.append(DiffFile(path, None, _lines(text)))
                continue
            except OSError as exc:
                problems.append(f"could not read {path}: {exc}")
                continue
            if now != text.encode("utf-8"):
                files.append(DiffFile(path, _lines(now.decode("utf-8", "replace")),
                                      _lines(text)))
        own = self.person_dirs()
        for place in own:
            for unit in names:
                dropin_dir = place / f"{unit}.d"
                try:
                    entries = sorted(os.listdir(dropin_dir))
                except (FileNotFoundError, NotADirectoryError):
                    continue
                except OSError as exc:
                    problems.append(f"could not list {dropin_dir}: {exc}")
                    continue
                for entry in entries:
                    if not entry.endswith(".conf"):
                        continue
                    dropin = dropin_dir / entry
                    try:
                        data = dropin.read_bytes()
                    except OSError as exc:
                        problems.append(f"could not read the drop-in {dropin}: {exc}")
                        continue
                    text = data.decode("utf-8", "replace")
                    if _moxi_marked(text):
                        continue
                    files.append(DiffFile(dropin, _lines(text), None))
        left: list[Path] = []
        beside: list[Path] = []
        for unit in names:
            for value in _one(shown.get(unit, {}), "DropInPaths").split():
                dropin = Path(value)
                if dropin.parent.name == f"{unit}.d" and dropin.parent.parent in own:
                    continue
                if dropin in left or dropin in beside:
                    continue
                try:
                    text = dropin.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    left.append(dropin)
                    problems.append(f"could not read the drop-in {dropin}, which may "
                                    f"still set the program: {exc}")
                    continue
                if any(line.lstrip().startswith("ExecStart=")
                       for line in text.splitlines()):
                    left.append(dropin)
                else:
                    beside.append(dropin)
        reload = any(_one(shown.get(unit, {}), "NeedDaemonReload") == "yes"
                     for unit in names)
        return Difference(written.module, written.name, self.name, tuple(files),
                          tuple(left), tuple(beside), reload=reload,
                          problem="; ".join(problems) or None)

    def put_back(self, written: Written, keep: Path, fence: Fence, *,
                 whole: bool = False) -> PutBack:
        """Restore the recorded service and sockets and remove effective ``ExecStart``
        overrides. A drop-in it can't read, or a service, socket or drop-in that is not
        UTF-8 text, is left, named, and the result is not ok.

        With ``whole``, what `differs` names is put back and nothing else: each file it
        names is copied first, then each recorded file is written as recorded and each
        drop-in it names is removed whole, then one `daemon-reload`, also when only
        `reload` was set. Nothing differing changes nothing; a reading with a problem
        changes nothing either.

        Either way, a drop-in folder that a deleted drop-in leaves empty is removed with it
        (`_remove_empty_dropin_dirs`)."""
        from ._fence import FenceError
        from ._written import copy_before, restore

        def back(copies=(), restored=(), left=(), problem=None, copied=()) -> PutBack:
            return PutBack(written.module, written.name, self.name, tuple(copies),
                           tuple(restored), tuple(left), problem, tuple(copied))

        if whole:
            return self._put_back_whole(written, keep, fence, back)

        saved = next(((path, text) for path, text in written.files
                      if path.suffix == ".service"), None)
        if saved is None:
            return back(problem="the write record has no systemd service file")
        service_path, saved_text = saved
        service = service_path.name
        ran = fence.run("show", "--property=Id,LoadState,DropInPaths", service)
        if not ran.ok:
            return back(problem=ran.failure())
        block = _by_id(ran, [service]).get(service, {})
        dropins = [Path(value) for value in _one(block, "DropInPaths").split()]
        restores: list[tuple[Path, str | None]] = []
        left: list[Path] = []
        problems: list[str] = []
        sockets = [(path, text) for path, text in written.files if path.suffix == ".socket"]
        for path, text in [saved, *sockets]:
            try:
                if path.read_text(encoding="utf-8") != text:
                    restores.append((path, text))
            except UnicodeDecodeError as exc:
                left.append(path)
                problems.append(f"{path} is not UTF-8 text, so it was not compared or "
                                f"restored: {exc}")
            except OSError as exc:
                return back(problem=f"could not read {path}: {exc}")
        for path in dropins:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                left.append(path)
                problems.append(f"could not read the drop-in {path}, which may still set "
                                f"the program: {exc}")
                continue
            if not any(line.lstrip().startswith("ExecStart=") for line in text.splitlines()):
                continue
            inside = path.parent.name == f"{service}.d" and path.parent.parent == self.root
            if not inside:
                left.append(path)
                continue
            lines = [line for line in text.splitlines()
                     if not line.lstrip().startswith("ExecStart=")]
            setting = any("=" in line and not line.lstrip().startswith(("#", ";"))
                          and not line.strip().startswith("[") for line in lines)
            restores.append((path, "\n".join(lines).rstrip() + "\n" if setting else None))
        copies, problem = copy_before(tuple((path, None) for path, _ in restores), keep)
        copied = tuple(zip((path for path, _ in restores), copies))
        if problem is not None:
            return back(copies, (), left, "; ".join([problem, *problems]), copied)
        changed, unreached, problem = restore(
            [(path, None if text is None else text.encode("utf-8"))
             for path, text in restores], mode=0o644)
        self._remove_empty_dropin_dirs(
            [path for path, text in restores if text is None and path in changed], [service])
        left += unreached
        if problem is not None:
            problems.insert(0, problem)
        if changed:
            try:
                ran = fence.run("daemon-reload")
            except FenceError as exc:
                problems.insert(0, f"daemon-reload: {exc}")
            else:
                if not ran.ok:
                    problems.insert(0, ran.failure())
        return back(copies, changed, left, "; ".join(problems) or None, copied)

    def _put_back_whole(self, written: Written, keep: Path, fence: Fence, back) -> PutBack:
        from ._fence import FenceError
        from ._written import copy_before, restore

        diff = self._differs(written, fence)
        if diff.problem is not None:
            return back(left=diff.left, problem=diff.problem)
        if not diff.changed:
            return back(left=diff.left)
        sources = [item.path for item in diff.files if item.now is not None]
        copies, problem = copy_before(tuple((path, None) for path in sources), keep)
        copied = tuple(zip(sources, copies))
        if problem is not None:
            return back(copies, (), diff.left, problem, copied)
        changed, unreached, problem = restore(
            [(item.path, None if item.recorded is None
              else _recorded_text(written, item.path).encode("utf-8"))
             for item in diff.files], mode=0o644)
        self._remove_empty_dropin_dirs(
            [item.path for item in diff.files if item.recorded is None
             and item.path in changed],
            [path.name for path, _ in written.files if path.suffix in _SUFFIXES])
        left = [*diff.left, *unreached]
        problems = [problem] if problem is not None else []
        if changed or diff.reload:
            try:
                ran = fence.run("daemon-reload")
            except FenceError as exc:
                problems.insert(0, f"daemon-reload: {exc}")
            else:
                if not ran.ok:
                    problems.insert(0, ran.failure())
        return back(copies, changed, left, "; ".join(problems) or None, copied)

    def _remove_empty_dropin_dirs(self, deleted: Sequence[Path],
                                  names: Sequence[str]) -> None:
        """After a put-back deleted the drop-ins `deleted`: remove each one's folder when
        it is empty and is the drop-in folder of one of the units `names`
        (`NAME.service.d`, `NAME.socket.d`, `NAME.timer.d`) in one of `person_dirs`. A
        folder that isn't empty, or can't be removed, is left, and is no failure."""
        own = self.person_dirs()
        dropin_dir_names = {f"{name}.d" for name in names}
        for dropin_dir in dict.fromkeys(path.parent for path in deleted):
            if dropin_dir.name not in dropin_dir_names or dropin_dir.parent not in own:
                continue
            try:
                os.rmdir(dropin_dir)
            except OSError:
                pass

    def _dropin(self, service: str, module: str) -> Path:
        return self.root / f"{service}.d" / dropin_name(module)

    def _wrapped(self, ref: str, paths: Sequence[str]) -> Wrapped | None:
        for path in paths:
            if not _DROPIN.fullmatch(os.path.basename(path)):
                continue
            mark = _read_wrap(Path(path))
            if mark and mark[1] == ref:
                module, _, key, name = mark
                return Wrapped(module, key, name)
        return None

    # -- holding a foreign daemon -----------------------------------------------------------

    def _hold_dropin(self, ref: str) -> Path:
        return self.root / f"{ref}.d" / hold_dropin_name()

    @staticmethod
    def _held(ref: str, paths: Sequence[str]) -> bool:
        return any(_read_hold(Path(path)) == ref for path in paths)

    def hold(self, ref: str, fence: Fence) -> Acted:
        """Write a failing `ExecCondition` in its own marked drop-in, then reload. The
        drop-in says whether its `.d` directory was made for it."""
        from .. import files

        def no(line: str) -> Acted:
            return Acted(None, ref, "hold", ok=False, lines=(line,))

        if self.own(ref) or not ref.endswith(".service"):
            return no(f"{ref} is not a foreign .service daemon; not held")
        ran = fence.run("show", "--property=Version")
        if not ran.ok:
            return no(ran.failure())
        version = _version(_one(next(iter(_blocks(ran.stdout)), {}), "Version"))
        if version is None:
            return no(f"the systemd version could not be read ({ran.stdout.strip()!r}); "
                      "not held")
        if version < WRAP_VERSION:
            return no(f"systemd {version} has no ExecCondition= (it needs {WRAP_VERSION}); "
                      "not held")
        ran = fence.run("show", "--property=Id,LoadState", ref)
        if not ran.ok:
            return no(ran.failure())
        shown = _by_id(ran, [ref]).get(ref, {})
        if _one(shown, "LoadState") != "loaded":
            return no(f"{ref} is not loaded ({_one(shown, 'LoadState') or 'not found'}); "
                      "not held")
        path = self._hold_dropin(ref)
        if path.exists() or path.is_symlink():
            marked = _read_hold(path)
            if marked != ref:
                return no(f"{path} exists and was not written as {ref}'s moxi hold; "
                          "not changed")
        made_dir = _hold_made_dir(path) or not path.parent.exists()
        path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        files.atomic_write(path, _text([
            f"{HOLD_MARK}{ref}", *([HOLD_MADE_DIR] if made_dir else []), "[Service]",
            "ExecCondition=false"]), mode=0o644)
        ran = fence.run("daemon-reload")
        if not ran.ok:
            return no(ran.failure() + f"; {path} is written, and applies at the next "
                      "daemon-reload")
        return Acted(None, ref, "hold", ok=True,
                     lines=(f"{ref}: its next start is held",))

    def release(self, ref: str, fence: Fence) -> Acted:
        """Remove this backend's hold drop-in, and its `.d` directory when the hold made it
        and nothing else is in it, then reload, without starting the unit."""
        path = self._hold_dropin(ref)
        if not (path.exists() or path.is_symlink()):
            return Acted(None, ref, "release", ok=True,
                         lines=(f"{ref} is not held",))
        if _read_hold(path) != ref:
            return Acted(None, ref, "release", ok=False, lines=(
                f"{path} was not written as {ref}'s moxi hold; not removed",))
        _delete(path, remove_dir=_hold_made_dir(path))
        ran = fence.run("daemon-reload")
        lines = () if ran.ok else (ran.failure() + f"; {path} is removed, and applies at "
                                   "the next daemon-reload",)
        return Acted(None, ref, "release", ran.ok, lines)

    def wrap(self, ref: str, *, module: str, key: str, name: str, fence: Fence) -> Acted:
        """Put the foreign timer `ref`'s runs behind `module`'s switch `key`, recorded as
        `<module>/<name>`: a marked drop-in on the service it triggers, with the gate's
        two wrap forms as `ExecCondition=` and `ExecStopPost=`, then one `daemon-reload`.
        The core has already checked `ref` as a foreign name, `key` as a switch, `name`,
        and that no other wrap of `module` conflicts (`wraps`). This refuses, with one line
        naming what it found: a manager older than 243 (or whose version it cannot read);
        a timer not loaded or not triggering exactly one service; a service not loaded,
        without exactly one `ExecStart`, or with a `Type` other than oneshot, simple or
        exec; a drop-in on that service marked for another module; an unmarked file at
        the drop-in's path; no `moxi` gate script. As a guard it also refuses a name in
        moxi's own namespace and a ref that is not a `.timer`. A drop-in there with
        `module`'s mark is rewritten."""
        from .. import files, paths

        def no(line: str) -> Acted:
            return Acted(None, ref, "wrap", ok=False, lines=(line,))

        if self.own(ref):
            return no(f"{ref} is in moxi's own unit names; only a foreign timer is wrapped")
        if not ref.endswith(".timer"):
            return no(f"{ref} is not a timer; only a timer's runs are wrapped")
        ran = fence.run("show", "--property=Version")
        if not ran.ok:
            return no(ran.failure())
        version = _version(_one(next(iter(_blocks(ran.stdout)), {}), "Version"))
        if version is None:
            return no(f"the systemd version could not be read ({ran.stdout.strip()!r}); "
                      "not wrapped")
        if version < WRAP_VERSION:
            return no(f"systemd {version} has no ExecCondition= (it needs {WRAP_VERSION}); "
                      "not wrapped")
        ran = fence.run("show", "--property=Id,LoadState,Triggers", ref)
        if not ran.ok:
            return no(ran.failure())
        timer = _by_id(ran, [ref]).get(ref, {})
        if _one(timer, "LoadState") != "loaded":
            return no(f"{ref} is not loaded ({_one(timer, 'LoadState') or 'not found'}); "
                      "not wrapped")
        triggers = _one(timer, "Triggers").split()
        if len(triggers) != 1:
            return no(f"{ref} triggers {len(triggers)} units, not one; not wrapped")
        service = triggers[0]
        if not service.endswith(".service"):
            return no(f"{ref} triggers {service}, not a service; not wrapped")
        ran = fence.run("show", "--property=Id,LoadState,Type,ExecStart,DropInPaths",
                        service)
        if not ran.ok:
            return no(ran.failure())
        shown = _by_id(ran, [service]).get(service, {})
        if _one(shown, "LoadState") != "loaded":
            return no(f"{service} is not loaded ({_one(shown, 'LoadState') or 'not found'})"
                      "; not wrapped")
        starts = [v for v in shown.get("ExecStart", []) if v.strip()]
        if len(starts) != 1:
            return no(f"{service} has {len(starts)} ExecStart lines, not one; its run's exit "
                      "would not be one process's; not wrapped")
        kind = _one(shown, "Type")
        if kind not in WRAP_TYPES:
            return no(f"{service} is Type={kind}, not oneshot, simple or exec; not wrapped")
        path = self._dropin(service, module)
        seen = set(_one(shown, "DropInPaths").split())
        seen |= {str(p) for p in (self.root / f"{service}.d").glob("50-moxi-*.conf")}
        for other in sorted(seen):
            match = _DROPIN.fullmatch(os.path.basename(other))
            if not match or Path(other) == path:
                continue
            mark = _read_wrap(Path(other))
            if mark and mark[0] != module:
                return no(f"{service} is wrapped by {mark[0]}")
            if mark:
                return no(f"{service} is wrapped by {module} of another Moxi home "
                          f"({os.path.basename(other)})")
        if path.exists() or path.is_symlink():
            mark = _read_wrap(path)
            if mark is None:
                return no(f"{path} exists and was not written by moxi; not wrapped")
            if mark[0] != module:
                return no(f"{service} is wrapped by {mark[0]}")
        try:
            gate = str(paths.script("moxi"))
        except FileNotFoundError:
            return no("no moxi in this environment, and a wrap runs its gate, `moxi run`")
        switch = f"{module}.{key}"
        record = f"{module}/{name}"
        # The gate is told the home rather than the service given `MOXI_HOME`, which
        # would reach the foreign unit's own command too.
        home = unit_env(module).get(HOME_ENV)
        run = [gate, "run"] + (["--home", home] if home else [])
        text = _text([
            f"{WRAP_MARK}{record}",
            f"# moxi: timer = {ref}, if = {switch}",
            "[Service]",
            "ExecCondition=" + command_line([*run, "--if", switch, "--record", record,
                                             "--condition"]),
            "ExecStopPost=" + command_line([*run, "--record", record, "--result"]),
        ])
        path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        files.atomic_write(path, text, mode=0o644)
        ran = fence.run("daemon-reload")
        if not ran.ok:
            return no(ran.failure() + f"; {path} is written, and applies at the next "
                                      "daemon-reload")
        return Acted(None, ref, "wrap", ok=True, lines=(
            f"{ref}: its runs are behind {switch} and recorded as {record}",
            f"turn them on with: moxi config set {module} {key} true"))

    def _drop_ins(self, module: str) -> list[tuple[Path, tuple[str, str, str, str]]]:
        out = []
        for path in sorted(self.root.glob(f"*.d/{dropin_name(module)}")):
            mark = _read_wrap(path)
            if mark and mark[0] == module:
                out.append((path, mark))
        return out

    def wraps(self, module: str) -> tuple[tuple[str, str, Wrapped], ...]:
        """Every drop-in with `module`'s wrap mark, as `(timer ref, service, Wrapped)`,
        read from the files."""
        return tuple((mark[1], path.parent.name.removesuffix(".d"),
                      Wrapped(module, mark[2], mark[3]))
                     for path, mark in self._drop_ins(module))

    def unwrap(self, ref: str, *, module: str, fence: Fence) -> Acted:
        found = [path for path, mark in self._drop_ins(module) if mark[1] == ref]
        if not found:
            return Acted(None, ref, "unwrap", ok=True,
                         lines=(f"{ref} is not wrapped by {module}",))
        for path in found:
            _delete(path)
        ran = fence.run("daemon-reload")
        return Acted(None, ref, "unwrap", ran.ok, () if ran.ok else (ran.failure(),))

    def unwrap_all(self, module: str, fence: Fence) -> list[Acted]:
        found = self._drop_ins(module)
        if not found:
            return []
        for path, _ in found:
            _delete(path)
        ran = fence.run("daemon-reload")
        lines = () if ran.ok else (ran.failure(),)
        return [Acted(None, mark[1], "unwrap", ran.ok, lines) for _, mark in found]


def _unrun(value: str) -> str:
    """A command property's value without its last run (`start_time` to `status`)."""
    head, sep, _ = value.rpartition(" ; start_time=[")
    return f"{head} }}" if sep else value


def _unscheduled(value: str) -> str:
    """A timer's `TimersCalendar` or `TimersMonotonic` value without its `next_elapse`."""
    head, sep, _ = value.rpartition(" ; next_elapse=")
    return f"{head} }}" if sep else value


_COMMAND = re.compile(r"\{ path=(\S+) ; argv\[\]=(.*) ; (?:flags|ignore_errors)=[^;]* \}")


def _wrap_form(name: str, value: str, wrapped: Wrapped) -> bool:
    """Whether the command `value` of property `name` is one a wrap's drop-in adds:
    the `moxi` gate's `run`, with or without `--home`, in its condition form as
    `ExecCondition` or its result form as `ExecStopPost`, for `wrapped`'s switch and
    record."""
    record = f"{wrapped.module}/{wrapped.name}"
    tail = {"ExecCondition": ["--if", f"{wrapped.module}.{wrapped.key}", "--record", record,
                              "--condition"],
            "ExecStopPost": ["--record", record, "--result"]}.get(name)
    match = _COMMAND.fullmatch(value)
    if tail is None or match is None:
        return False
    words = match[2].split(" ")
    if words[0] != match[1] or os.path.basename(match[1]) != "moxi" or words[1:2] != ["run"]:
        return False
    rest = words[2:]
    if rest[:1] == ["--home"]:
        rest = rest[2:]
    return rest == tail


def _hold_form(name: str, value: str) -> bool:
    """Whether `value` is the failing condition the hold drop-in adds."""
    match = _COMMAND.fullmatch(value)
    if name != "ExecCondition" or match is None:
        return False
    words = match[2].split(" ")
    return len(words) == 1 and os.path.basename(match[1]) == "false" \
        and os.path.basename(words[0]) == "false"


def dropin_name(module: str) -> str:
    """The file name of `module`'s wrap drop-in: `50-moxi-<module>.conf`, or
    `50-moxi-<tag>-<module>.conf` for a tagged home."""
    tag = home_tag()
    return f"50-moxi-{module}.conf" if tag is None else f"50-moxi-{tag}-{module}.conf"


def hold_dropin_name() -> str:
    """This home's hold drop-in name, distinct from every wrap's name."""
    tag = home_tag()
    return HOLD_DROPIN if tag is None else f"80-moxi-{tag}-hold.conf"


def _env(spec: Spec) -> list[str]:
    """A service's `Environment=` lines: one per variable the unit runs with."""
    return [environment_line(name, value) for name, value in spec.env]


def _read_wrap(path: Path) -> tuple[str, str, str, str] | None:
    """A drop-in's two mark lines as `(module, timer, key, name)`, or None for a file
    without them."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            first, second = fh.readline().rstrip("\n"), fh.readline().rstrip("\n")
    except OSError:
        return None
    if not first.startswith(WRAP_MARK):
        return None
    module, sep, name = first[len(WRAP_MARK):].strip().partition("/")
    match = _WRAP_LINE.fullmatch(second.strip())
    if not sep or not match or not match["switch"].startswith(module + "."):
        return None
    return module, match["ref"], match["switch"][len(module) + 1:], name


def _read_hold(path: Path) -> str | None:
    """The daemon ref in this backend's hold mark, or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            first = fh.readline().rstrip("\n")
    except OSError:
        return None
    ref = first.removeprefix(HOLD_MARK)
    return ref if first.startswith(HOLD_MARK) and ref.endswith(".service") else None


def _hold_made_dir(path: Path) -> bool:
    """Whether the hold drop-in at `path` says its `.d` directory was made for it."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return HOLD_MADE_DIR in text.splitlines()


class SocketStarts:
    """The start rule for the daemons with a socket in one `apply`, on systemd and on the
    fake backend that stands in for it.

    systemd refuses to start a socket unit while its service runs, and a `start` of a
    unit that is already active does nothing. So no step here starts a socket unit while
    its service runs, and every start of a service comes after each unit of its set.

    The service of a daemon with a socket is started or restarted only for a new daemon,
    a changed daemon with `upgrade = "restart"`, a changed socket set (whatever `upgrade`
    says), a flip of `enabled` to true, and, with `restart=True`, an unchanged daemon with
    `upgrade = "restart"` that runs. Every other one is left as it is: an `upgrade =
    "keep"` daemon whose set is unchanged keeps its old code if it runs, and stays down
    if it is down until its next connection, or until `resume` starts it after its
    sockets once a home move is done.

    `read` asks, in one `show` before the files are written, whether those services run
    (a new daemon has none yet and is not read). A read that fails counts every service
    it covers running. Then `start`, for each one:

    - found down: the set's own steps (a new unit `enable --now`, a changed one `enable`
      then `restart`), a `start` of each unit of the set it has not just started, so a
      set the home move stopped listens again, then `start` of the service;
    - found running, its set unchanged: `restart` of the service alone, as its units
      listen;
    - found running with its set changed, or counted running: `stop` of the service
      first, then the same as found down. Under a failed read every start and restart is
      therefore `stop`, the units' starts, then `start`; a `stop` of a service that is
      down does nothing.

    A `stop` that fails starts nothing more of that daemon: its new and changed units
    are only enabled, so no socket start meets a service that may still run. Its remedy
    line names the `systemctl --user` steps left undone, since a second `moxi install`
    finds the files up to date. A unit
    start that fails is a failed step, and the service is still started after the other
    units: it serves on the addresses that bound.

    A unit the set drops was disabled and stopped with the removes, so it is never
    started here. A flip of `enabled` to false disables each unit now and stops the
    service.

    A service whose text has an install section (`start = "login"`) is also enabled, so
    its login link follows its text whatever the rule decides about running it: where
    the rule says `start` of the service it gets `enable --now`, where it says `restart`
    alone `enable` then `restart`, and a changed daemon the rule leaves as it is gets
    `enable` alone with the "rewritten" line. A flip of `enabled` to false is `disable
    --now` of it, after its units. That holds for `restart=True`'s unchanged daemon too:
    its `enable` does nothing to an enabled unit, and makes the link again if someone
    took it away.

    A login-only change, a changed daemon whose old and new service texts differ only in
    that one has the install section and the other none (its `start` moved between
    `login` and `connection`, its socket set unchanged), is never stopped or restarted,
    whatever `upgrade` says: it is enabled when the new text has the section and
    disabled without `--now` (the unlink before the rule) when it doesn't, and the
    running service goes on. With `restart=True` it is treated as an unchanged daemon,
    so an upgrade's restart still reaches it. A change with anything else in it follows
    the rule above.

    `installs(text)` says whether a service's text has an install section, in the
    backend's own text; `login_only(change)` whether a change is login-only, read from
    the file on disk, so before the files are written."""

    def __init__(self, backend, writes: Sequence[UnitChange], keeps: Sequence[UnitChange],
                 *, restart: bool, socketed, installs, login_only):
        self._backend = backend
        self._restart = restart
        self._installs = installs
        #: The daemons whose change is login-only, read before the files are written.
        self._login_only = {(c.module, c.name) for c in writes
                            if c.kind == "daemon" and c.action == "change" and login_only(c)}
        #: (module, name) -> [daemon change or None, socket change or None]
        self._daemons: dict[tuple[str, str], list] = {}
        for change in writes:
            if change.kind == "socket":
                self._of(change)[1] = change
            elif socketed(change):
                self._of(change)[0] = change
        if restart:
            for change in keeps:
                key = (change.module, change.name)
                if change.kind == "daemon" and socketed(change) and (
                        key not in self._daemons or self._daemons[key][0] is None):
                    self._of(change)[0] = change
        #: How each written socket unit stands to its file, read before it is written.
        self._news: dict[Path, str] = {}
        for change in writes:
            if change.kind == "socket":
                for path, text in zip(change.paths, change.texts):
                    self._news[path] = ("new" if change.enabled_before is False
                                        else _differs(path, text))
        self._running: frozenset[str] = frozenset()
        self._counted = False
        self._done: set[tuple[str, str]] = set()
        self._ok = True

    def _of(self, change: UnitChange) -> list:
        return self._daemons.setdefault((change.module, change.name), [None, None])

    def owns(self, change: UnitChange) -> bool:
        """Whether `change` is a daemon with a socket, or its set, that `start` takes."""
        return (change.module, change.name) in self._daemons and change.kind in (
            "daemon", "socket")

    def _service(self, key: tuple[str, str]) -> str:
        return f"{self._backend._stem(*key)}.service"

    def _login(self, key) -> bool:
        """Whether the daemon's service text has an install section, so a login starts
        it and the rule enables it: its new text when it is written, else the file's."""
        daemon, _ = self._daemons[key]
        if daemon is not None:
            return self._installs(daemon.text)
        try:
            text = (self._backend.root / self._service(key)).read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            return False
        return self._installs(text)

    def _enabled(self, key) -> bool:
        daemon, sockets = self._daemons[key]
        return (daemon or sockets).enabled

    def _new(self, key) -> bool:
        daemon, _ = self._daemons[key]
        return daemon is not None and daemon.action == "add"

    def _acted(self, key) -> bool:
        """Whether `apply` starts or restarts this daemon's service (given it runs, for
        `restart=True`'s unchanged daemon)."""
        daemon, sockets = self._daemons[key]
        if not self._enabled(key):
            return False
        if sockets is not None or daemon is None:
            return sockets is not None
        if daemon.action == "add":
            return True
        if daemon.action == "change" and key not in self._login_only:
            return not _keeps(daemon) or daemon.enabled_before is False
        return self._restart and daemon.entry.get("upgrade", "restart") == "restart"

    def read(self, fence: Fence) -> None:
        """Read whether the services `apply` would start or restart run, in one `show`; a
        read that fails counts each of them running."""
        ids = [self._service(key) for key in self._daemons
               if self._acted(key) and not self._new(key)]
        if not ids:
            return
        try:
            self._running = self._backend.running(ids, fence)
        except ReadError:
            self._running = frozenset(ids)
            self._counted = True

    def start(self, io: ApplyIO, change: UnitChange) -> bool:
        """Carry out the rule for the daemon `change` belongs to, once per daemon. True
        when every step it ran passed."""
        key = (change.module, change.name)
        if key in self._done:
            return True
        self._done.add(key)
        self._ok = True
        self._start(io, key)
        return self._ok

    def restart_kept(self, io: ApplyIO) -> None:
        """`restart=True`'s unchanged daemons with a socket, once the written ones are
        done."""
        for key in self._daemons:
            if key not in self._done:
                self._done.add(key)
                self._start(io, key)

    def _start(self, io: ApplyIO, key: tuple[str, str]) -> None:
        daemon, sockets = self._daemons[key]
        owner = daemon or sockets
        service = self._service(key)
        login = self._login(key)
        if not self._enabled(key):
            if sockets is not None and sockets.action == "change" and sockets.enabled_before:
                for path in sockets.paths:
                    self._run(io, sockets, "disable", "--now", path.name)
            if daemon is not None and daemon.action == "change" and daemon.enabled_before:
                self._run(io, daemon, *(("disable", "--now") if login else ("stop",)),
                          service)
            return
        login_only = key in self._login_only
        if not self._acted(key):
            if daemon is not None and daemon.action == "change":
                # Its login link is made or kept even though nothing starts it now.
                if login and not self._run(io, daemon, "enable", service):
                    return
                io.say(daemon, _login_line(service, login=login) if login_only else
                       f"{service} rewritten; the new code runs from its next start")
            return
        found = "down" if self._new(key) else (
            "counted" if self._counted
            else "running" if service in self._running else "down")
        if daemon is not None and (daemon.action == "keep" or login_only) \
                and sockets is None and found == "down":
            # `restart=True` restarts only a service that runs; a login-only change still
            # gets its login link.
            if login_only and login:
                self._run(io, daemon, "enable", service)
            return
        if found == "running" and sockets is None:
            if not login or self._run(io, owner, "enable", service):
                self._run(io, owner, "restart", service)
            return
        if found != "down":
            ran = io.fence.run("stop", service)
            if not ran.ok and not _not_loaded(ran):
                self._ok = False
                io.fail(owner, ran, self._after_failed_stop(key))
                if sockets is not None:
                    for path in sockets.paths:
                        if self._news.get(path) in ("new", "changed"):
                            self._run(io, sockets, "enable", path.name)
                return
        if sockets is not None:
            for path in sockets.paths:
                if self._news.get(path) == "new":
                    self._run(io, sockets, "enable", "--now", path.name)
                elif self._news.get(path) == "changed" and self._run(
                        io, sockets, "enable", path.name):
                    self._run(io, sockets, "restart", path.name)
        for path in self._units(key):
            if self._news.get(path, "same") == "same":
                self._run(io, owner, "start", path.name)
        last = ("enable", "--now") if login else ("start",)
        if self._run(io, owner, *last, service) and daemon is not None \
                and _keeps(daemon) and sockets is not None and found != "down":
            io.say(daemon, f"{service} rewritten and restarted, since its socket changed")

    def _after_failed_stop(self, key) -> str:
        """The remedy for a failed `stop` of the service. The files are written, so a
        second `moxi install` finds them up to date and runs none of the steps; the
        remedy names them, in the order the rule runs them."""
        service = self._service(key)
        paths = self._units(key)
        fresh = [p.name for p in paths if self._news.get(p, "same") != "same"]
        same = [p.name for p in paths if self._news.get(p, "same") == "same"]
        steps = [f"`systemctl --user stop {service}`"]
        if fresh:
            steps.append(f"`systemctl --user restart {' '.join(fresh)}`")
        if same:
            steps.append(f"`systemctl --user start {' '.join(same)}`")
        login = self._login(key)
        steps.append(f"`systemctl --user {'enable --now' if login else 'start'} {service}`")
        line = (f"the unit files are written, and `moxi install {key[0]}` again finds "
                f"them up to date; fix the cause, then run {', '.join(steps[:-1])} and "
                f"{steps[-1]}")
        if login:
            line += (f"; {service} was not enabled, so the login link its text asks for "
                     "is not made until that `enable` runs")
        return line

    def _units(self, key) -> tuple[Path, ...]:
        """The daemon's socket units: its written set's, or, when the set is unchanged
        (and so not in the apply), the marked ones on disk."""
        _, sockets = self._daemons[key]
        if sockets is not None:
            return sockets.paths
        for ref in self._backend.marked(key[0]):
            if ref.kind == "socket" and ref.name == key[1]:
                return ref.paths
        return ()

    def _run(self, io: ApplyIO, change: UnitChange, verb: str, *args: str) -> bool:
        ran = io.fence.run(verb, *args)
        if not ran.ok:
            self._ok = False
            io.fail(change, ran)
        return ran.ok


def _socketed(change: UnitChange) -> bool:
    """Whether a written daemon's new text is a service with sockets (`Sockets=`), which
    the start rule takes, whatever its `start`."""
    return change.kind == "daemon" and any(
        line.startswith("Sockets=") for line in (change.text or "").splitlines())


def _login_only(change: UnitChange) -> bool:
    """Whether a changed daemon's service file on disk and its new text differ only in
    that one of them has the install section and the other none. False when the file
    can't be read."""
    if change.kind != "daemon" or change.action != "change" or not change.paths:
        return False
    try:
        old = change.paths[0].read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    new = change.text or ""
    return (_text_installs(old) != _text_installs(new)
            and _outside_install(old) == _outside_install(new))


def _outside_install(text: str) -> list[str]:
    """A unit text's lines less its `[Install]` section, with trailing blank lines
    dropped."""
    out: list[str] = []
    skip = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            skip = stripped == "[Install]"
        if not skip:
            out.append(line)
    while out and not out[-1].strip():
        out.pop()
    return out


def _login_line(unit: str, *, login: bool) -> str:
    """The line for a login-only change, which runs no stop or restart."""
    now = "starts it from now on" if login else "no longer starts it"
    return f"{unit} rewritten: a login {now}; a running daemon is left as it is"


def _keeps(change: UnitChange) -> bool:
    """Whether a changed daemon is written without a restart (`upgrade = "keep"`)."""
    return change.kind == "daemon" and change.entry.get("upgrade") == "keep"


def _delete(path: Path, *, remove_dir: bool = True) -> None:
    """Delete a drop-in, and, with `remove_dir`, its `.d` folder when that leaves it
    empty."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    if not remove_dir:
        return
    try:
        path.parent.rmdir()
    except OSError:
        pass


def _not_loaded(ran: Ran) -> bool:
    """True for a `stop` of a unit systemd has not loaded: it is not running."""
    return "not loaded" in ran.stderr


def _version(text: str) -> int | None:
    match = re.match(r"\s*(\d+)", text)
    return int(match[1]) if match else None


def _since(block: Mapping[str, list[str]]) -> float | None:
    """A unit's `ActiveEnterTimestamp`, the wall time systemd kept, or None."""
    return _wall(_one(block, "ActiveEnterTimestamp"))


def _wall(text: str) -> float | None:
    """A time `systemctl show` printed under `TZ=UTC` (`Sat 2026-12-26 08:16:36 UTC`) as
    seconds since 1970; None for an empty one, or one in another form or zone."""
    from datetime import datetime, timezone

    found = _WALL.fullmatch(text.strip())
    if found is None:
        return None
    try:
        at = datetime.strptime(found[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return at.timestamp() + (float(found[2]) if found[2] else 0.0)


def _timespan(text: str) -> float | None:
    """A length `systemctl show` printed (`1w 4d 1h 23min 2.959879s`) in seconds; None for
    an empty one, `0`, `infinity`, or one with a unit this doesn't know."""
    parts = text.split()
    if not parts:
        return None
    total = 0.0
    for part in parts:
        found = _SPAN_PART.fullmatch(part)
        if found is None or found[2] not in _SPAN_UNITS:
            return None
        total += float(found[1]) * _SPAN_UNITS[found[2]]
    return total or None


def _ended(block: Mapping[str, list[str]]) -> tuple[float | None, int | None]:
    """When a service that is not active stopped, and its main process's exit: from
    `InactiveEnterTimestamp`, `ExecMainCode` and `ExecMainStatus`. Both None when
    `ExecMainCode` is 0 or missing: no process ran. The exit is 128 + the signal for one
    killed or dumped, and None for one of systemd's own codes (`SYSTEMD_EXIT_CODES`)."""
    how = _one(block, "ExecMainCode")
    if how not in (_EXITED, _KILLED, _DUMPED):
        return None, None
    status = _one(block, "ExecMainStatus")
    code = int(status) if status.isdigit() else None
    if code is not None and how != _EXITED:
        code += 128
    elif code in SYSTEMD_EXIT_CODES:
        code = None
    return _wall(_one(block, "InactiveEnterTimestamp")), code


def _next_run(block: Mapping[str, list[str]]) -> float | None:
    """When an armed timer fires next: the earlier of `NextElapseUSecRealtime` and
    `NextElapseUSecMonotonic`, the second, a length since the machine's start, as now plus
    what is left of it by `time.monotonic()`. None when neither is set."""
    found = []
    real = _wall(_one(block, "NextElapseUSecRealtime"))
    if real is not None:
        found.append(real)
    mono = _timespan(_one(block, "NextElapseUSecMonotonic"))
    if mono is not None:
        found.append(time.time() + (mono - time.monotonic()))
    return min(found) if found else None


def _read_schedule(ref: str, block: Mapping[str, list[str]], backend: str):
    """A loaded `.timer`'s schedule in declaration form when its triggers and timing
    modifiers match a rendered declaration, else in systemd's own words."""
    from ._types import TimerSchedule

    calendar = [(m[1] or m[2]) if (m := _CALENDAR.fullmatch(v))
                else f"TimersCalendar={_unscheduled(v)}"
                for v in block.get("TimersCalendar", []) if v]
    monotonic = [(m[1] or m[3], m[2] if m[1] else m[4]) if (m := _MONOTONIC.fullmatch(v))
                 else ("TimersMonotonic", _unscheduled(v))
                 for v in block.get("TimersMonotonic", []) if v]
    events = [f"{name}=yes" for name in ("OnClockChange", "OnTimezoneChange")
              if _one(block, name) == "yes"]
    if not (calendar or monotonic or events):
        return TimerSchedule(ref, backend)
    modifiers = [f"{name}={value}" for name, plain in _TIMER_MODIFIERS
                 if (value := _one(block, name)) not in ("", plain)]
    text = ", ".join([*calendar, *(f"{name}={value}" for name, value in monotonic),
                      *events, *modifiers])
    if events or modifiers:
        return TimerSchedule(ref, backend, text=text)
    if calendar and not monotonic:
        times, day_sets = set(), set()
        for spec in calendar:
            found = _DAILY_SPEC.fullmatch(spec)
            if found is None:
                return TimerSchedule(ref, backend, text=text)
            times.add(f"{found['h']}:{found['m']}")
            day_sets.add(found["days"] or "")
        if len(day_sets) == 1:
            days = _days_of(day_sets.pop())
            if days is not None:
                return TimerSchedule(ref, backend, at=tuple(sorted(times)), days=days)
    elif monotonic and not calendar:
        lengths = {value for _, value in monotonic}
        names = {name for name, _ in monotonic}
        if len(lengths) == 1 and names == {"OnActiveUSec", "OnUnitActiveUSec"}:
            every = _every(lengths.pop())
            if every is not None:
                return TimerSchedule(ref, backend, every=every)
    return TimerSchedule(ref, backend, text=text)


def _days_of(text: str) -> tuple[str, ...] | None:
    """Weekday names as systemd prints them (`Mon..Wed,Fri`) as a declaration's `days`, in
    week order; empty for every day (no names, or all seven). None for a name repeated or
    out of week order, which a declaration doesn't write."""
    if not text:
        return ()
    by_name = {v: k for k, v in _DAY_NAMES.items()}
    order = list(_DAY_NAMES)
    days: list[str] = []
    for part in text.split(","):
        first, _, last = part.partition("..")
        start, end = by_name.get(first), by_name.get(last or first)
        if start is None or end is None or order.index(end) < order.index(start):
            return None
        days += order[order.index(start):order.index(end) + 1]
    if days != sorted(set(days), key=order.index):
        return None
    return () if len(days) == 7 else tuple(days)


def _every(text: str) -> str | None:
    """A length systemd prints (`15min`, `2h`, `1h 30min`) as a declaration's `every`
    (`15m`, `2h`, `90m`), or None when it is not whole minutes from 1 to 1440."""
    found = _MINUTES.fullmatch(text.strip())
    if found is None or not (found["h"] or found["m"]):
        return None
    minutes = int(found["h"] or 0) * 60 + int(found["m"] or 0)
    if not 1 <= minutes <= 1440:
        return None
    return f"{minutes // 60}h" if minutes % 60 == 0 else f"{minutes}m"


def _socket_read(unit: str, block: Mapping[str, list[str]]
                 ) -> tuple[str, str, bool | None, float | None, str]:
    """One socket unit's read from its `show` block, as `socket_state` takes it."""
    active = _one(block, "ActiveState")
    if not block or _one(block, "LoadState") == "not-found":
        state = "missing"
    else:
        state = ("active" if active in ("active", "activating", "reloading")
                 else "failed" if active == "failed" else "inactive")
    enabled = {"enabled": True, "disabled": False}.get(_one(block, "UnitFileState"))
    since = _since(block) if state == "active" else None
    return (unit, state, enabled, since, _one(block, "InvocationID"))


def _int(text: str) -> int | None:
    try:
        return int(text) or None
    except ValueError:
        return None


def _differs(path: Path, text: str) -> str:
    """`new`, `changed` or `same`: how `text` stands to the file at `path` now."""
    try:
        old = path.read_bytes()
    except FileNotFoundError:
        return "new"
    return "same" if old == text.encode("utf-8") else "changed"


def _lines(text: str) -> tuple[str, ...]:
    return tuple(text.splitlines())


def _recorded_text(written: Written, path: Path) -> str:
    return next(text for saved, text in written.files if saved == path)


def _moxi_marked(text: str) -> bool:
    """Whether a drop-in carries one of Moxi's marks: a unit's, a wrap's or a hold's."""
    return any(line.startswith((MARK, WRAP_MARK, HOLD_MARK)) for line in text.splitlines())


def _text(lines: list[str]) -> str:
    return "\n".join(lines) + "\n"


BACKEND = SystemdBackend()
