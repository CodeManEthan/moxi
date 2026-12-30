"""The account's terminal: the core's record of the environment the user's terminal runs
with, and whether a run was typed in a terminal of the person's own.

The record (`moxi.terminal._record`):

- `in_set(name)` says whether a variable is in the core set, the names the resolvers a
  page's check may use read; `of(env)` is the record's `env` for an environment.
- `anchor_set(env=None)` says whether an environment sets `MOXI_ANCHOR_HOME`, which only
  test kits set.
- `read(path=None)` gives a `Record` (`.env`, `.moxi`, `.format`), or `NoRecord`,
  `Unreadable` (`.error`) or `NewerFormat` (`.format`, `.moxi`, `.reader`).
- `write(env=None)` writes the record of an environment, mode 0600, under a test kit's
  anchor. It refuses the account's real record (`PermissionError`), which only the front
  door's record step writes.
- `keyboard(stdin=None)` is the positive half of the rule for who records: a terminal
  on the input.
- `person(stdin=None, stdout=None, view=None, run=None)` says whether terminals are on
  standard input and output, no agent harness is above the run, and the process walk can
  place it and finds nothing Moxi or an agent started above it.
- `desktop_keyring_locked(timeout_s=2.0)` reads the default Secret Service collection's
  lock state without a prompt. It returns None when the state cannot be read.
- `pasted_line(words, windows=None)` is the one line that runs `words` when the person
  pastes it into this system's shell, a POSIX shell's or PowerShell's
  (`moxi.terminal._pasted`); a refusal prints it for the person to run.

The walk (`moxi.terminal._walk`):

- `walk(view=None, run=None)` goes up a run's process tree and returns `Evidence` (Moxi or
  an agent started it), `Undecided` (it can't tell), or None (nothing of Moxi's or an
  agent's).
- `walk_moxi(view=None, run=None)` looks for Moxi's signs through harness processes and
  tool marks. It can also return `Blocked` when a harness hides part of the walk's view.
- `agent(view=None, run=None)` is the agent test: the harness (`claude`, `codex` or
  `opencode`) whose session the run was started in, by the walk's agent signs, or None.
  Modules ask it to keep an act for the person at the keyboard.
- `marked(env=None)` is a copy of an environment carrying the start mark, `STARTED_BY_ENV`
  (`MOXI_STARTED_BY`), for a program that builds a child's environment from scratch.
- `TEST_RUN_PID_ENV` (`MOXI_TEST_RUN_PID`) is where a test kit names its pytest run, by
  pid: the agent test stops at that run and nowhere else. A program that builds a test
  child's environment from scratch passes it on so the child answers as the run does.

The `moxi` command's record step (`step()`, run by the `moxi` console script before it
dispatches) leaves its `Outcome` in `last`: None when no step ran in this process.

`RECORD_COMMAND` (`moxi modules`) is the command a line names to make a record, and
`DOCTOR_COMMAND` (`moxi doctor`) the one that says what stops it: the doctor's terminal
record row names them, and so does the check a page makes before it writes, which is ui's
(`moxi_ui.api`).

The walk's names, the two commands and `pasted_line` are imported when first used, so the
`moxi` command's step, which walks only when a write is pending, doesn't pay for them on
an unchanged environment.
"""

from __future__ import annotations

from .._mark import STARTED_BY_ENV as STARTED_BY_ENV
from .._mark import TEST_RUN_PID_ENV as TEST_RUN_PID_ENV
from .._mark import marked
from ._person import person
from ._record import (FAILED, FORMAT, FOUND, NO_KEYBOARD, NO_PLACE, SAME, UNDECIDED,
                      WRITTEN, NewerFormat, NoRecord, Outcome, Read, Record, Unreadable,
                      anchor_set, in_set, keyboard, of, read, row, step, version, write)

#: The `Outcome` of this process's record step (the `moxi` command's); None when none ran.
last: Outcome | None = None

_WALK = (
    "Blocked",
    "Evidence",
    "Found",
    "Run",
    "Undecided",
    "agent",
    "walk",
    "walk_moxi",
)
_COMMANDS = ("RECORD_COMMAND", "DOCTOR_COMMAND")
_PASTED = ("pasted_line",)


def __getattr__(name: str):
    if name in _WALK:
        from . import _walk

        return getattr(_walk, name)
    if name in _COMMANDS:
        from . import _lines

        return getattr(_lines, name)
    if name in _PASTED:
        from . import _pasted

        return getattr(_pasted, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def desktop_keyring_locked(*, timeout_s: float = 2.0) -> bool | None:
    """Return the default Secret Service collection's lock state, or None when unknown."""
    import subprocess
    import sys

    if not sys.platform.startswith("linux"):
        return None
    try:
        result = subprocess.run(
            [sys.executable, "-P", "-c",
             "from moxi.terminal import _probe_desktop_keyring; "
             "raise SystemExit(_probe_desktop_keyring())"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=timeout_s, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return {10: True, 11: False}.get(result.returncode)


def secret_service_collection(storage, conn, *, path: str | None = None):
    """Open an existing SecretStorage collection without creating or unlocking it."""
    return storage.Collection(conn) if path is None else storage.Collection(conn, path)


def _probe_desktop_keyring() -> int:
    from contextlib import closing
    from importlib import import_module

    try:
        storage = import_module("secretstorage")
        with closing(storage.dbus_init()) as conn:
            locked = secret_service_collection(storage, conn).is_locked()
    except Exception:  # noqa: BLE001 -- optional library or status unavailable
        return 12
    return 10 if locked else 11


__all__ = [
    "DOCTOR_COMMAND",
    "FAILED",
    "FORMAT",
    "FOUND",
    "NO_KEYBOARD",
    "NO_PLACE",
    "RECORD_COMMAND",
    "SAME",
    "STARTED_BY_ENV",
    "TEST_RUN_PID_ENV",
    "UNDECIDED",
    "WRITTEN",
    "Blocked",
    "Evidence",
    "Found",
    "NewerFormat",
    "NoRecord",
    "Outcome",
    "Read",
    "Record",
    "Run",
    "Undecided",
    "Unreadable",
    "agent",
    "anchor_set",
    "desktop_keyring_locked",
    "in_set",
    "keyboard",
    "last",
    "marked",
    "of",
    "pasted_line",
    "person",
    "read",
    "row",
    "secret_service_collection",
    "step",
    "version",
    "walk",
    "walk_moxi",
    "write",
]
