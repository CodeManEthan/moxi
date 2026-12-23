"""cloud's config: its schema, the check that holds a config file to it, and the read.

`check(text)` is the announcement's `CONFIG_CHECK`: the schema's reader over the text,
then `problem`, so `moxi config set` never writes a value cloud would refuse. `read(env)`
reads the module keys at their use and raises `moxi.config.ConfigError` for a value the
check refuses, so a file edited by hand past the check is refused where it is read, with
the key and the form it wants.

The checks:

- `modules`: each a module name; `extras`: each key a module name, each value a list of
  extra names;
- `install_from`: empty, or a git URL, `git+<scheme>://...` (`git_url_problem`);
- `loadout_repo`: empty, or `owner/name`;
- `env`: each name an environment variable name (letters, digits and `_`, not starting
  with a digit);
- `cli_wait_s`: a positive whole number;
- `tasks`: each key a task name (letters, digits, `.`, `_` and `-`, starting with a letter
  or digit), each value an `https://` URL whose path ends in `/fire`, with no blank, query
  or fragment;
- `triggers_check.tell`: each a comms name (no blank, no comma);
- `triggers_check.fresh_s`: a positive whole number.

`session_guards.enabled` takes any bool: whether `moxi cloud script` carries your guards
into the session (`moxi_cloud.script`).
"""

from __future__ import annotations

import os
import re
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from moxi import config, names

from . import github

MODULE = "cloud"
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "settings.toml")
#: The module loadout, which every session installs.
LOADOUT = "loadout"
#: The trigger gate's two switches: its round half and its setup half.
ROUND_SWITCH = "triggers_guard.round"
SETUP_SWITCH = "triggers_guard.setup"
#: The switch that carries the user's guards into cloud sessions through the script.
SESSION_GUARDS_SWITCH = "session_guards.enabled"
#: The trigger check's keys: who it tells, and how long the ledger stays fresh.
CHECK_TELL = "triggers_check.tell"
CHECK_FRESH = "triggers_check.fresh_s"

_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_EXTRA = re.compile(r"[a-z0-9][a-z0-9_-]*")
_TASK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_GIT_SCHEMES = ("https", "http", "ssh", "file")

_schema: list = []


def schema() -> config.Schema:
    """The module's schema, read once per process from the file beside this module."""
    if not _schema:
        _schema.append(config.Schema.from_path(SCHEMA_FILE))
    return _schema[0]


@dataclass(frozen=True)
class Cloud:
    """cloud's module keys at one reading, checked. `triggers_round` and `triggers_setup`
    are the trigger gate's switches, `triggers_guard.round` and `triggers_guard.setup`;
    `check_tell` and `check_fresh_s` are `triggers_check.tell` and
    `triggers_check.fresh_s`; `session_guards` is `session_guards.enabled`; `tasks` the
    scheduled tasks `moxi_cloud.fire` may start, name to Fire URL."""

    modules: tuple[str, ...]
    extras: Mapping[str, tuple[str, ...]]
    install_from: str
    environment: str  # noqa: MX3 -- the cloud environment's name, not an env mapping
    loadout_repo: str
    env: Mapping[str, str]
    cli_wait_s: int
    triggers_round: bool = False
    triggers_setup: bool = False
    check_tell: tuple[str, ...] = ()
    check_fresh_s: int = 3600
    session_guards: bool = False
    tasks: Mapping[str, str] = field(default_factory=dict)
    file: str | None = None
    sources: Mapping[str, str] = field(default_factory=dict)

    def session_modules(self) -> tuple[str, ...]:
        """The modules a session installs besides the core and cloud: loadout first, then
        `modules` in order, each once."""
        out = [LOADOUT]
        for name in self.modules:
            if name not in out and name != MODULE:
                out.append(name)
        return tuple(out)


def git_url_problem(value: str) -> str | None:
    """Why `value` is no git URL that uv installs from, or None."""
    if not value.startswith("git+"):
        return "does not start with git+"
    scheme, sep, rest = value[4:].partition("://")
    if not sep or scheme not in _GIT_SCHEMES or not rest.strip("/"):
        return "is not git+https://, git+ssh://, git+http:// or git+file:// with a path"
    if any(ch.isspace() for ch in value):
        return "holds a space"
    return None


def fire_url_problem(value: object) -> str | None:
    """Why `value` is no Fire URL of a task's API trigger, or None, in words that repeat
    none of it."""
    if not isinstance(value, str):
        return "is no text"
    if any(ch.isspace() for ch in value):
        return "holds a space"
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        return "is no https:// URL"
    if parts.scheme != "https" or not parts.netloc:
        return "is no https:// URL"
    if parts.query or parts.fragment or not parts.path.endswith("/fire"):
        return "does not end in /fire"
    return None


def problem(settings: config.Settings) -> config.ConfigError | None:
    """The error for the first value cloud refuses, or None."""
    file = settings.file

    def refused(key, what, fix):
        return config.ConfigError(file, key, what, fix)

    for name in settings["modules"]:
        if not names.is_module_name(name):
            return refused("modules", f"holds {name!r}, which is no module name",
                           "list module names such as memory")
    for name, extras in settings["extras"].items():
        if not names.is_module_name(name):
            return refused("extras", f"holds {name!r}, which is no module name",
                           "key each list by a module name: { memory = [] }")
        if not isinstance(extras, list) or not all(
                isinstance(e, str) and _EXTRA.fullmatch(e) for e in extras):
            return refused("extras", f"holds {name} = {extras!r}, which is no list of "
                           "extra names", "give each module a list: { memory = [] }")
    install_from = settings["install_from"]
    if install_from:
        why = git_url_problem(install_from)
        if why:
            return refused("install_from", f"{why}",
                           "set it to git+https://github.com/<owner>/<repo>@<ref>, or "
                           "empty for the package index")
    if settings["loadout_repo"] and not github.is_repo(settings["loadout_repo"]):
        return refused("loadout_repo", f"is {settings['loadout_repo']!r}, not "
                       f"{github.FORM}", f"set it to the GitHub repo as {github.FORM}")
    for name in settings["env"]:
        if not _ENV_NAME.fullmatch(name):
            return refused("env", f"names {name!r}, which is no environment variable "
                           "name", "use letters, digits and _, not starting with a digit")
    if settings["cli_wait_s"] <= 0:
        return refused("cli_wait_s", f"is {settings['cli_wait_s']}",
                       "set it to a positive number of seconds, such as 120")
    for name, url in settings["tasks"].items():
        if not _TASK.fullmatch(name):
            return refused("tasks", f"names {name!r}, which is no task name",
                           "name each task with letters, digits, ., _ and -, starting "
                           "with a letter or digit")
        why = fire_url_problem(url)
        if why:
            return refused("tasks", f"gives the task {name!r} a Fire URL that {why}",
                           "copy the Fire URL of the task's API trigger on "
                           "claude.ai/code/routines: https://.../fire")
    for name in settings[CHECK_TELL]:
        if not name or any(ch.isspace() or ch == "," for ch in name):
            return refused(CHECK_TELL, f"holds {name!r}, which is no comms name",
                           "list comms names: [\"claude-app\"]")
    if settings[CHECK_FRESH] <= 0:
        return refused(CHECK_FRESH, f"is {settings[CHECK_FRESH]}",
                       "set it to a positive number of seconds, such as 3600")
    return None


def check(text: str) -> None:
    """The whole check of a config file's text. Raises `moxi.config.ConfigError`."""
    found = problem(config.check_text(MODULE, schema(), text))
    if found is not None:
        raise found


def read(env: Mapping[str, str] | None = None) -> Cloud:
    """cloud's module keys now. Raises `moxi.config.ConfigError` when the file doesn't
    read or holds a value the check refuses."""
    settings = config.load(MODULE, schema(), env=env)
    found = problem(settings)
    if found is not None:
        raise found
    return Cloud(
        modules=tuple(settings["modules"]),
        extras=MappingProxyType({k: tuple(v) for k, v in settings["extras"].items()}),
        install_from=settings["install_from"],
        environment=settings["environment"],
        loadout_repo=settings["loadout_repo"],
        env=MappingProxyType(dict(settings["env"])),
        cli_wait_s=int(settings["cli_wait_s"]),
        triggers_round=bool(settings[ROUND_SWITCH]),
        triggers_setup=bool(settings[SETUP_SWITCH]),
        check_tell=tuple(settings[CHECK_TELL]),
        check_fresh_s=int(settings[CHECK_FRESH]),
        session_guards=bool(settings[SESSION_GUARDS_SWITCH]),
        tasks=MappingProxyType(dict(settings["tasks"])),
        file=settings.file,
        sources=MappingProxyType({key: settings.source(key) for key in settings}),
    )


__all__ = ["CHECK_FRESH", "CHECK_TELL", "LOADOUT", "MODULE", "ROUND_SWITCH",
           "SESSION_GUARDS_SWITCH", "SETUP_SWITCH", "Cloud", "check", "fire_url_problem", "git_url_problem", "problem", "read", "schema"]
