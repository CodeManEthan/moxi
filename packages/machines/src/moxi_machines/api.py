"""machines' library, interfaces 1 and 2: the record of the user's machines, read.

Other modules reach it through `moxi.modules.load("machines", interface=1).api` while
machines is optional for them. Interface 2 is interface 1 plus `SSH_END_GRACE_S`; a caller
that reads it loads machines with `interface=2`. Every function here reads; none writes.
The writes are `moxi_machines.acts`, which is part of neither interface.

- `Machine`: one machine, each default filled in, with `is_test` and `by_ssh`.
- `machines(env=None)`: every machine, in the record's order.
- `machine(name, env=None)`: one machine by name, ignoring case, or None.
- `ssh_argv(machine, command, options=())`: the words of one ssh session to a machine;
  `ValueError` for a machine with `reach = "none"`.
- `SSH_END_GRACE_S` (interface 2): how long, in seconds, Moxi lets an ssh it must stop
  end by itself before anything stronger.
- `unreached(machine, stderr=, error=)`: why a session failed, as an `Unreached` holding
  `reason` and `fix`.
- `client_found(machine)`: whether the machine's ssh client is here.
- `check(machine)`: ask one machine whether it answers, as a `Checked`; never raises for
  one that doesn't.
- `start_line(env=None)`: the line every session started here reads about the machines,
  or None with none recorded.
- `RecordError`: a `moxi.config.ConfigError`, raised by every read when the record can't
  be read, naming the file, the key and the fix.
"""

from __future__ import annotations

from collections.abc import Mapping

from .probe import (
    SSH_END_GRACE_S,
    Checked,
    Unreached,
    check,
    client_found,
    ssh_argv,
    unreached,
)
from .record import Machine, RecordError


def machines(env: Mapping[str, str] | None = None) -> list[Machine]:
    """Every machine of the record, in its order. Raises `RecordError`."""
    from . import settings

    return settings.read(env)


def machine(name: str, env: Mapping[str, str] | None = None) -> Machine | None:
    """The machine named `name`, ignoring case, or None. Raises `RecordError`."""
    wanted = name.casefold() if isinstance(name, str) else None
    return next((m for m in machines(env) if m.name.casefold() == wanted), None)


def start_line(env: Mapping[str, str] | None = None) -> str | None:
    """The start line for the record (its text is `moxi_machines.start`'s), or None with
    no machine recorded. A record that can't be read gives a line saying so."""
    from . import start

    return start.start_line(env)


__all__ = ["Machine", "RecordError", "Checked", "Unreached", "machines", "machine",
           "ssh_argv", "SSH_END_GRACE_S", "unreached", "client_found", "check",
           "start_line"]
