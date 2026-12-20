"""The writes to the record: `add`, `set_fields` and `remove`.

`moxi machines` calls these, and a later page can. Each reads the record's table as the
config file gives it (`settings.table`, the keys each machine's table sets and no
defaults), changes one machine's table, and writes the whole table back through
`moxi.config.set_value`: the core's one write path, under the config file's lock, with
the schema and machines' own check run over the new text before anything is written,
and one history line after. The writes rewrite the `[machines.<name>]` tables from their
values, so a comment inside one of them is not kept.

They are not part of the read API's interface. A refusal raises `MachinesError` with the
exit code it means; a write the core refuses raises its `moxi.config.ConfigError`, whose
`exit_code` is 75 when the config file stayed locked.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from moxi import config
from moxi import exit as codes

from . import probe, record, settings
from .record import Machine

#: Who a write from the command names in the config history.
BY = "moxi machines"
#: What a write the core refuses raises.
ConfigError = config.ConfigError
_UNSET = object()


class MachinesError(Exception):
    """A refusal: `reason`, the command that fixes it (`fix`, or None) and the exit code
    a command stops with (`exit_code`)."""

    def __init__(self, reason: str, fix: str | None = None, *,
                 exit_code: int = codes.REFUSED):
        super().__init__(reason)
        self.reason = reason
        self.fix = fix
        self.exit_code = exit_code


@dataclass(frozen=True)
class Added:
    """What `add` did: the machine as written, the warnings (a flag kept that differs from
    what the machine said), the notes (it didn't answer, and why) and the check it ran
    (None with no check)."""

    machine: Machine
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    checked: probe.Checked | None = None


def _usage(reason: str, fix: str | None = None) -> MachinesError:
    return MachinesError(reason, fix, exit_code=codes.USAGE)


def _current() -> dict:
    """The record's table now. A record that can't be read stops the write as an error."""
    try:
        return settings.table()
    except record.RecordError as exc:
        raise MachinesError(f"the record can't be read: {exc}",
                            "moxi config machines check names the fix",
                            exit_code=codes.ERROR) from None


def _find(table: dict, name: str) -> str | None:
    """The name `table` records `name` under, ignoring case, or None."""
    wanted = name.casefold()
    return next((key for key in table if key.casefold() == wanted), None)


def _write(table: dict, by: str) -> None:
    config.set_value(settings.MODULE, settings.KEY, table, by=by)


def _fields(*, host, ssh, connect_timeout_s, moxi, os_name, shell, path_form,
            roles) -> dict:
    """The keys the caller gives, each left out when it is `_UNSET`."""
    given = {"host": host, "ssh": None if ssh is _UNSET else list(ssh),
             "connect_timeout_s": connect_timeout_s, "moxi": moxi, "os": os_name,
             "shell": shell, "path_form": path_form,
             "roles": None if roles is _UNSET else list(roles)}
    unset = {"ssh": ssh, "roles": roles}
    return {key: value for key, value in given.items()
            if (unset[key] if key in unset else value) is not _UNSET}


def _ssh_flags(given: dict) -> list[str]:
    return [f"--{key.replace('_', '-')}" for key in record.SSH_KEYS if key in given]


def _machine_of(name: str, table: dict) -> Machine:
    """The machine `table` describes, checked as the record checks it."""
    return record.machine(None, name, table)


def add(name: str, *, reach: str | None = None, host=_UNSET, ssh=_UNSET,
        connect_timeout_s=_UNSET, moxi=_UNSET, os_name=_UNSET, shell=_UNSET,
        path_form=_UNSET, roles=_UNSET, ask: bool = True, by: str = BY,
        checker: Callable[[Machine], probe.Checked] = probe.check) -> Added:
    """Add machine `name` with the fields given.

    A machine reached by ssh is first asked as `check` asks it (`checker`), unless `ask` is
    False: what it answers fills `os` and `shell` where they aren't given; a given one that
    differs is kept, with a warning. One that doesn't answer is added when `os_name` is
    given, with a note saying why, and refused (exit 3) when it isn't. Without the ask,
    and for a machine with `reach = "none"`, `os_name` is needed. Raises `MachinesError`
    or the core's `ConfigError`."""
    record.check_name(None, name)
    given = _fields(host=host, ssh=ssh, connect_timeout_s=connect_timeout_s, moxi=moxi,
                    os_name=os_name, shell=shell, path_form=path_form, roles=roles)
    if reach is not None:
        given["reach"] = reach
    by_ssh = reach in (None, record.SSH)
    if not by_ssh:
        flags = _ssh_flags(given) + ([] if ask else ["--no-check"])
        if reach == record.NONE and flags:
            raise _usage(f"{' and '.join(flags)} say how ssh reaches a machine, and "
                         f"{name} has reach none", f"leave out {', '.join(flags)}, or "
                         "add it with --reach ssh")
    if "os" not in given and not (by_ssh and ask):
        why = "--reach none" if not by_ssh else "--no-check"
        raise _usage(f"{why} needs --os: nothing asks the machine for its system",
                     "give --os linux, macos or windows")
    table = _current()
    taken = _find(table, name)
    if taken is not None:
        raise MachinesError(f"the record already holds machine {taken}",
                            f"moxi machines set {taken} to change it, or add another name")
    warnings: list[str] = []
    notes: list[str] = []
    checked = None
    if by_ssh and ask:
        # The path form and roles don't change how the machine is asked; the record's
        # check holds them once the system is known.
        asking = {key: value for key, value in given.items()
                  if key not in ("path_form", "roles")}
        asked_as = _machine_of(name, {**asking, "os": given.get("os", record.LINUX)})
        checked = checker(asked_as)
        if not checked.answered:
            if "os" not in given:
                raise MachinesError(
                    f"{name} doesn't answer: {checked.reason}",
                    f"give --os, or fix the reach and add again ({checked.fix})")
            notes.append(f"{name} didn't answer, so nothing was read from it: "
                         f"{checked.reason}; fix: {checked.fix}")
        else:
            seen = {"os": checked.seen_os, "shell": checked.seen_shell}
            for key, value in seen.items():
                if value is None:
                    continue
                if key not in given:
                    given[key] = value
                elif given[key] != value:
                    flag = f"--{key}"
                    warnings.append(f"{flag} {given[key]} is kept, but {name} answered "
                                    f"{value}")
            if "os" not in given:
                raise MachinesError(f"{name} answered with a system this doesn't know",
                                    "give --os linux, macos or windows")
    table[name] = _ordered(given)
    machine = _machine_of(name, table[name])
    _write(table, by)
    return Added(machine, warnings, notes, checked)


def _ordered(fields: dict) -> dict:
    """`fields` in the order a machine's keys are documented."""
    return {key: fields[key] for key in record.MACHINE_KEYS if key in fields}


def set_fields(name: str, *, reach: str | None = None, host=_UNSET, ssh=_UNSET,
               connect_timeout_s=_UNSET, moxi=_UNSET, os_name=_UNSET, shell=_UNSET,
               path_form=_UNSET, roles=_UNSET, by: str = BY) -> Machine:
    """Change machine `name`'s fields: each given replaces the field, the rest are kept.
    `reach` none drops the ssh keys; `reach` ssh from none gives them their defaults
    unless given. An `os_name` other than Windows drops a `path_form` the table holds.
    Raises `MachinesError` or the core's `ConfigError`."""
    given = _fields(host=host, ssh=ssh, connect_timeout_s=connect_timeout_s, moxi=moxi,
                    os_name=os_name, shell=shell, path_form=path_form, roles=roles)
    if reach is None and not given:
        raise _usage("nothing to change: no field was given",
                     "give a field flag, such as --os or --role")
    table = _current()
    found = _find(table, name)
    if found is None:
        raise MachinesError(f"the record has no machine {name}",
                            f"moxi machines add {name}, or moxi machines list to see "
                            "the names")
    old = dict(table[found])
    now_reach = reach or old.get("reach", record.SSH)
    flags = _ssh_flags(given)
    if now_reach == record.NONE and flags:
        raise _usage(f"{' and '.join(flags)} say how ssh reaches a machine, and {found} "
                     "has reach none", f"leave out {', '.join(flags)}, or give --reach ssh")
    new = {**old, **given}
    if reach is not None:
        new["reach"] = reach
        if reach == record.NONE:
            for key in record.SSH_KEYS:
                new.pop(key, None)
    if "os" in given and given["os"] != record.WINDOWS and "path_form" not in given:
        new.pop("path_form", None)
    table[found] = _ordered(new)
    machine = _machine_of(found, table[found])
    _write(table, by)
    return machine


def remove(name: str, *, by: str = BY) -> Machine:
    """Take machine `name` out of the record. Returns it as it was. Raises
    `MachinesError` or the core's `ConfigError`."""
    table = _current()
    found = _find(table, name)
    if found is None:
        raise MachinesError(f"the record has no machine {name}",
                            "moxi machines list names the machines")
    machine = _machine_of(found, table.pop(found))
    _write(table, by)
    return machine


def named(names: Sequence[str]) -> list[Machine]:
    """The machines `names` name, ignoring case, in the order given; every machine when
    `names` is empty. Raises `MachinesError` naming the first the record lacks."""
    try:
        every = settings.read()
    except record.RecordError as exc:
        raise MachinesError(f"the record can't be read: {exc}",
                            "moxi config machines check names the fix",
                            exit_code=codes.ERROR) from None
    if not names:
        return every
    by_name = {m.name.casefold(): m for m in every}
    picked = []
    for name in names:
        machine = by_name.get(name.casefold())
        if machine is None:
            raise MachinesError(f"the record has no machine {name}",
                                "moxi machines list names the machines")
        picked.append(machine)
    return picked


__all__ = ["BY", "ConfigError", "MachinesError", "Added", "add", "set_fields", "remove", "named"]
