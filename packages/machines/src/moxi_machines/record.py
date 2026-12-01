"""The record of the user's machines: each `[machines.<name>]` table, checked and read.

A machine's table holds these keys, each checked by `machines(file, value)`:

- `os`, its system: `linux`, `macos` or `windows`. Required.
- `reach`, how Moxi reaches it from here: `ssh` (the default), or `none` for a machine
  the user gives Moxi no way to. A machine with `reach = "none"` takes none of the ssh
  keys, `SSH_KEYS`.
- `host`, the ssh destination as the ssh client takes it; the machine's name by default.
- `ssh`, the words that run the ssh client here, a list used as given and never split;
  `["ssh"]` by default.
- `connect_timeout_s`, how long reaching it may take, in seconds, above 0 and at most
  `TIMEOUT_MAX_S`; 10 by default. Every finite value the record or `moxi machines set`
  accepts runs in `moxi machines check` and round-trips in TOML.
- `moxi`, the command line that runs Moxi there; `"moxi"` by default.
- `shell`, the shell an ssh session lands in there: `posix`, `powershell` or `cmd`; `cmd`
  on Windows (Windows OpenSSH's own default) and `posix` elsewhere by default.
- `path_form`, Windows only: `windows` or `posix`; `posix` when the shell is POSIX, else
  `windows`.
- `roles`, words for what the machine is for, each of lower-case letters, digits and
  `-`, none twice; none by default.

A name follows the core's portable-name rule (`moxi.names.portable_fault`) and is at most
`NAME_MAX_CHARS` long. Names are unique ignoring case, and looked up ignoring case.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass

from moxi import config, names

#: Every key a machine's table may hold.
MACHINE_KEYS = ("os", "reach", "host", "ssh", "connect_timeout_s", "moxi", "shell",
                "path_form", "roles")
#: The keys that say how ssh reaches a machine, which a machine with `reach = "none"`
#: doesn't take.
SSH_KEYS = ("host", "ssh", "connect_timeout_s", "moxi", "shell")
SSH = "ssh"
NONE = "none"
REACHES = (SSH, NONE)
LINUX, MACOS, WINDOWS = "linux", "macos", "windows"
SYSTEMS = (LINUX, MACOS, WINDOWS)
POSIX, POWERSHELL, CMD = "posix", "powershell", "cmd"
SHELLS = (POSIX, POWERSHELL, CMD)
PATH_FORMS = ("windows", "posix")
#: The role machines' start line reads: a machine where checks for its system run.
TEST = "test"
#: The longest machine name.
NAME_MAX_CHARS = 64
DEFAULT_SSH = ("ssh",)
DEFAULT_TIMEOUT_S = 10
#: The longest `connect_timeout_s`, in seconds (one day): every finite value accepted
#: here runs in `moxi machines check` (within subprocess's wait bound) and round-trips in
#: TOML.
TIMEOUT_MAX_S = 86400
DEFAULT_MOXI = "moxi"
_ROLE = re.compile(r"[a-z0-9-]+")


class RecordError(config.ConfigError):
    """The record can't be read: names the file, the key and the fix."""


@dataclass(frozen=True)
class Machine:
    """One machine of the record, each default filled in. `host`, `ssh`,
    `connect_timeout_s`, `moxi` and `shell` are None for a machine with `reach = "none"`;
    `path_form` is None unless `os` is `windows`. `defaults` names the keys its table left
    out."""

    name: str
    reach: str
    host: str | None
    ssh: tuple[str, ...] | None
    connect_timeout_s: float | None
    moxi: str | None
    os: str
    shell: str | None
    path_form: str | None
    roles: tuple[str, ...]
    defaults: frozenset[str] = frozenset()

    @property
    def is_test(self) -> bool:
        """Whether `roles` holds `test`."""
        return TEST in self.roles

    @property
    def by_ssh(self) -> bool:
        """Whether Moxi reaches the machine over ssh."""
        return self.reach == SSH

    def as_dict(self) -> dict:
        """The fields, as `--json` prints them, `defaults` as a sorted list."""
        return {"name": self.name, "reach": self.reach, "host": self.host,
                "ssh": None if self.ssh is None else list(self.ssh),
                "connect_timeout_s": self.connect_timeout_s, "moxi": self.moxi,
                "os": self.os, "shell": self.shell, "path_form": self.path_form,
                "roles": list(self.roles), "is_test": self.is_test,
                "by_ssh": self.by_ssh, "defaults": sorted(self.defaults)}


def command_line(machine: Machine) -> str | None:
    """The ssh command that reaches `machine`, as a person types it: its `ssh` words then
    its `host`, joined with spaces, a word holding a space or a quote put in double
    quotes. None for a machine with `reach = "none"`."""
    if not machine.by_ssh:
        return None
    return words_line((*machine.ssh, machine.host))


def words_line(words) -> str:
    """`words` joined with spaces, a word holding a space or a quote put in double
    quotes."""
    return " ".join(_quoted(word) for word in words)


def _quoted(word: str) -> str:
    if any(c in word for c in " \t\"'"):
        return '"' + word.replace('"', '\\"') + '"'
    return word


def default_shell(os_name: str) -> str:
    """The shell an ssh session lands in on a system by default."""
    return CMD if os_name == WINDOWS else POSIX


def default_path_form(shell: str | None) -> str:
    """A Windows machine's path form when its table gives none."""
    return "posix" if shell == POSIX else "windows"


def _refuse(file, key, problem, fix) -> RecordError:
    return RecordError(file, key, problem, fix)


def check_name(file, name: object) -> str:
    """`name` when it is a machine name; else `RecordError` saying which rule it breaks."""
    fault = names.portable_fault(name)
    if fault is None and len(str(name)) > NAME_MAX_CHARS:
        fault = f"it is {len(str(name))} characters long, past {NAME_MAX_CHARS}"
    if fault is not None:
        raise _refuse(file, f"machines.{name}", f"is not a machine name: {fault}",
                      f"name the machine with {names.PORTABLE_RULE}, at most "
                      f"{NAME_MAX_CHARS} characters, and not a Windows device name")
    return name  # type: ignore[return-value]


def _text(file, where, table, key, what) -> str | None:
    if key not in table:
        return None
    value = table[key]
    if not isinstance(value, str) or not value.strip():
        raise _refuse(file, f"{where}.{key}", f"is not {what}",
                      f"give {what}, or leave it out")
    return value


def machine(file, name: str, table: object) -> Machine:
    """One machine from its table, checked, each default filled in. Raises
    `RecordError`."""
    where = f"machines.{name}"
    if not isinstance(table, Mapping):
        raise _refuse(file, where, "is not a table",
                      f"write the machine as a [{where}] table")
    unknown = [key for key in table if key not in MACHINE_KEYS]
    if unknown:
        raise _refuse(file, f"{where}.{unknown[0]}", "is not a key of a machine",
                      f"remove it; a machine's keys are {', '.join(MACHINE_KEYS)}")
    reach = table.get("reach", SSH)
    if reach not in REACHES:
        raise _refuse(file, f"{where}.reach", f"is {reach!r}, not ssh or none",
                      f"moxi machines set {name} --reach ssh, or --reach none for a "
                      "machine Moxi doesn't reach from here")
    if reach == NONE:
        given = [key for key in SSH_KEYS if key in table]
        if given:
            raise _refuse(file, f"{where}.{given[0]}",
                          "says how ssh reaches a machine with reach none",
                          f"remove {', '.join(given)}, or moxi machines set {name} "
                          "--reach ssh to reach it over ssh")
    os_name = table.get("os")
    if os_name not in SYSTEMS:
        problem = "is missing" if "os" not in table else f"is {os_name!r}, not a system"
        raise _refuse(file, f"{where}.os", problem,
                      f"moxi machines set {name} --os linux, macos or windows")
    host = _text(file, where, table, "host", "an ssh destination")
    moxi = _text(file, where, table, "moxi", "the command line that runs Moxi there")
    ssh = table.get("ssh", list(DEFAULT_SSH))
    if (not isinstance(ssh, list) or not ssh
            or not all(isinstance(word, str) and word for word in ssh)):
        raise _refuse(file, f"{where}.ssh", "is not a non-empty list of non-empty strings",
                      'give the words that run the ssh client here, such as ["ssh"], or '
                      "leave it out")
    timeout_s = table.get("connect_timeout_s", DEFAULT_TIMEOUT_S)
    if (isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float))
            or (isinstance(timeout_s, float) and not math.isfinite(timeout_s))
            or timeout_s <= 0 or timeout_s > TIMEOUT_MAX_S):
        raise _refuse(file, f"{where}.connect_timeout_s",
                      f"is {timeout_s!r}, not a number of seconds above 0 and at most "
                      f"{TIMEOUT_MAX_S}",
                      f"moxi machines set {name} --connect-timeout-s 10, or leave it out")
    shell = table.get("shell")
    if "shell" in table and shell not in SHELLS:
        raise _refuse(file, f"{where}.shell", f"is {shell!r}, not a shell this knows",
                      f"moxi machines set {name} --shell posix, powershell or cmd")
    path_form = table.get("path_form")
    if "path_form" in table:
        if os_name != WINDOWS:
            raise _refuse(file, f"{where}.path_form", "is given for a machine that isn't "
                          "Windows", "remove it: only a Windows machine has a path form")
        if path_form not in PATH_FORMS:
            raise _refuse(file, f"{where}.path_form", f"is {path_form!r}, not windows or "
                          "posix", f"moxi machines set {name} --path-form windows or posix")
    roles = table.get("roles", [])
    if (not isinstance(roles, list)
            or not all(isinstance(role, str) and _ROLE.fullmatch(role) for role in roles)):
        raise _refuse(file, f"{where}.roles", "is not a list of role words",
                      "give each role as a word of lower-case letters, digits and '-', "
                      'such as roles = ["test"]')
    twice = sorted({role for role in roles if roles.count(role) > 1})
    if twice:
        raise _refuse(file, f"{where}.roles", f"names {', '.join(twice)} more than once",
                      "name each role once")
    defaults = frozenset(key for key in MACHINE_KEYS if key not in table)
    if os_name != WINDOWS:
        defaults -= {"path_form"}
    if reach == NONE:
        return Machine(name, reach, None, None, None, None, os_name, None,
                       (path_form or "windows") if os_name == WINDOWS else None,
                       tuple(roles), defaults - set(SSH_KEYS))
    shell = shell or default_shell(os_name)
    if os_name == WINDOWS:
        path_form = path_form or default_path_form(shell)
    return Machine(name, reach, host or name, tuple(ssh), timeout_s, moxi or DEFAULT_MOXI,
                   os_name, shell, path_form, tuple(roles), defaults)


def machines(file, value: object) -> list[Machine]:
    """Every machine of the record's table `value`, in its order, checked. Raises
    `RecordError`."""
    if not isinstance(value, Mapping):
        raise _refuse(file, "machines", "is not a table",
                      "write each machine as a [machines.<name>] table")
    seen: dict[str, str] = {}
    found = []
    for name, table in value.items():
        check_name(file, name)
        first = seen.setdefault(name.casefold(), name)
        if first != name:
            raise _refuse(file, f"machines.{name}",
                          f"names the machine [machines.{first}] names: names are matched "
                          "ignoring case", f"keep one of the two, or rename one with "
                          f"moxi machines remove {name} and moxi machines add")
        found.append(machine(file, name, table))
    return found


__all__ = ["MACHINE_KEYS", "SSH_KEYS", "SSH", "NONE", "REACHES", "LINUX", "MACOS",
           "WINDOWS", "SYSTEMS", "POSIX", "POWERSHELL", "CMD", "SHELLS", "PATH_FORMS",
           "TEST", "NAME_MAX_CHARS", "DEFAULT_SSH", "DEFAULT_TIMEOUT_S", "TIMEOUT_MAX_S",
           "DEFAULT_MOXI",
           "RecordError", "Machine", "command_line", "words_line", "default_shell", "default_path_form", "check_name",
           "machine", "machines"]
