"""remote's config: guarded work directories, the stale-run age and the roles a bare
sweep reaches."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from moxi import config

MODULE = "remote"
SCHEMA_RESOURCE = "settings.toml"
MACHINES = "machines"
AGE_HOURS = "sweep.age_hours"
AGE_MIN_HOURS = 1
AGE_MAX_HOURS = 8760
ROLES = "sweep.roles"
ENABLED = "sweep.enabled"
DEFAULT_WORK_DIR = "~/moxi-work"
_SEPARATORS = re.compile(r"[\\/]+")
_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
# machines' role word: lower-case letters, digits and -.
_ROLE = re.compile(r"[a-z0-9-]+")
_schema: config.Schema | None = None


@dataclass(frozen=True)
class MachineSettings:
    """remote's settings for one recorded machine."""

    work_dir: str
    age_hours: int


def schema() -> config.Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = config.Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def _refuse(file, key: str, problem: str, fix: str) -> config.ConfigError:
    return config.ConfigError(file, key, problem, fix)


def _work_dir(value: object, file, key: str) -> str:
    fix = "use ~/moxi-work, or an absolute path whose last segment is moxi-work"
    if not isinstance(value, str) or not value.strip():
        raise _refuse(file, key, "is not a non-empty path", fix)
    parts = _SEPARATORS.split(value)
    if any(part in (".", "..") for part in parts):
        raise _refuse(file, key, f"{value!r} contains . or ..", fix)
    clean = [part for part in parts if part]
    if not clean or clean[-1].casefold() != "moxi-work":
        raise _refuse(file, key, f"{value!r} does not end in moxi-work", fix)
    home_relative = value.startswith(("~/", "~\\"))
    absolute = value.startswith("/") or bool(_DRIVE.match(value))
    if not home_relative and not absolute:
        raise _refuse(file, key, f"{value!r} is relative", fix)
    return value


def _tables(value: object, file) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise _refuse(file, MACHINES, "is not a table",
                      "write each override as a [machines.<name>] table")
    seen: dict[str, str] = {}
    found: dict[str, str] = {}
    for name, row in value.items():
        where = f"machines.{name}"
        if not isinstance(name, str) or not name:
            raise _refuse(file, MACHINES, f"names {name!r}",
                          "name a recorded machine")
        first = seen.setdefault(name.casefold(), name)
        if first != name:
            raise _refuse(file, where, f"also names machines.{first}",
                          "keep one spelling of the machine name")
        if not isinstance(row, Mapping):
            raise _refuse(file, where, "is not a table",
                          f"write [{where}] with work_dir = \"~/moxi-work\"")
        unknown = [key for key in row if key != "work_dir"]
        if unknown:
            raise _refuse(file, f"{where}.{unknown[0]}",
                          "is not a remote machine setting", "remove it; use work_dir")
        value = row.get("work_dir", DEFAULT_WORK_DIR)
        found[name.casefold()] = _work_dir(value, file, f"{where}.work_dir")
    return found


def _age(value: object, file) -> int:
    if (isinstance(value, bool) or not isinstance(value, int)
            or not AGE_MIN_HOURS <= value <= AGE_MAX_HOURS):
        raise _refuse(file, AGE_HOURS,
                      f"is {value!r}, not an integer from {AGE_MIN_HOURS} to "
                      f"{AGE_MAX_HOURS}",
                      f"set it from {AGE_MIN_HOURS} to {AGE_MAX_HOURS}")
    return value


def _roles(value: object, file) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(
            isinstance(role, str) and _ROLE.fullmatch(role) for role in value):
        raise _refuse(file, ROLES, f"is {value!r}, not a list of role words",
                      'name roles from moxi machines list, such as roles = ["test"]')
    return tuple(dict.fromkeys(value))


def check_text(text: str) -> None:
    """Check a complete remote config file. Raises `ConfigError` on a refusal."""
    settings = config.check_text(MODULE, schema(), text)
    _tables(settings[MACHINES], settings.file)
    _age(settings[AGE_HOURS], settings.file)
    _roles(settings[ROLES], settings.file)


def sweep_roles(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """The roles whose machines a sweep with no machine name reaches."""
    settings = config.load(MODULE, schema(), env=env)
    return _roles(settings[ROLES], settings.file)


def sweep_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Whether the hourly sweep timer is on."""
    settings = config.load(MODULE, schema(), env=env)
    return bool(settings[ENABLED])


def read(machine, env: Mapping[str, str] | None = None) -> MachineSettings:
    """Settings for a machine already resolved through machines' record."""
    settings = config.load(MODULE, schema(), env=env)
    tables = _tables(settings[MACHINES], settings.file)
    work_dir = tables.get(machine.name.casefold(), DEFAULT_WORK_DIR)
    work_dir = _work_dir(work_dir, settings.file, f"machines.{machine.name}.work_dir")
    return MachineSettings(work_dir=work_dir,
                           age_hours=_age(settings[AGE_HOURS], settings.file))


__all__ = ["AGE_HOURS", "AGE_MAX_HOURS", "AGE_MIN_HOURS", "DEFAULT_WORK_DIR", "ENABLED",
           "MACHINES", "MODULE", "MachineSettings", "ROLES", "check_text", "read", "schema",
           "sweep_enabled", "sweep_roles"]
