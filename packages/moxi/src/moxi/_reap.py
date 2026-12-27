"""The reaper: ends every Moxi scope whose waiter is gone.

A scope `moxi.proc` starts is described `moxi cap; ` and its fields, joined by `; `. A
scope with a waiter has the field `waiter <pid>:<ticks>` last, the waiter's pid and
kernel start time (`moxi._bind.start_ticks`): `moxi cap; waiter <pid>:<ticks>`, or
`moxi cap; line; waiter <pid>:<ticks>` for a scope whose starter declares a line
(`moxi._cap.Cap`). The reaper reads a Description through `moxi._cap.described`, the
parser the memory gate uses too. Its binder ends a scope when the waiter ends; the
reaper is behind the binder, for a scope whose binder was killed too. `orphans()` lists
the user manager's live `moxi-*.scope` units whose waiter field names a waiter that is
gone, has another start time, or is malformed, and `reap()` ends each: `systemctl
--user kill --signal=SIGKILL`, then `stop`, logging the unit and its use. A scope with
no waiter field (`moxi cap; no waiter`, or a Description that doesn't start with
`moxi cap; `) is not one Moxi bound, and is left alone. `reap()` also clears
(`reset-failed`) each failed `moxi-*.scope` whose waiter is gone, such as a run its cap
ended, which no one reads after its waiter. Off Linux, or with no user manager, there is
nothing to list.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from . import _bind, _cap

_log = logging.getLogger("moxi.cap")
#: The `ActiveState`s of a scope that still holds, or may still hold, a process.
_LIVE = ("active", "activating", "deactivating", "reloading", "refreshing")
# The units the reaper lists; tests narrow it to their own.
_PATTERN = "moxi-*.scope"


@dataclass(frozen=True)
class Reaped:
    """A Moxi scope whose waiter is gone: its unit, the waiter it named, and its use in
    MiB (U plus swap) when it could be read."""

    unit: str
    waiter: str
    use_mib: int | None


def orphans(system: _cap.System | None = None) -> list[Reaped]:
    """Every live `moxi-*.scope` of the user manager whose recorded waiter is gone.
    Reads only."""
    return _orphans(system or _cap._system(None), _LIVE)


def _orphans(system: _cap.System, states: tuple[str, ...]) -> list[Reaped]:
    """Each `moxi-*.scope` in one of `states` whose recorded waiter is gone."""
    if not system.platform.startswith("linux"):
        return []
    code, said = system.systemctl("list-units", "--type=scope", "--all", "--plain",
                                  "--no-legend", "--no-pager", _PATTERN)
    if code != 0:
        return []
    units = [line.split()[0] for line in said.splitlines() if line.strip()]
    if not units:
        return []
    code, said = system.systemctl("show", "--property=Id,Description,ControlGroup,ActiveState",
                                  *units)
    if code != 0:
        return []
    found = []
    for block in said.split("\n\n"):
        shown = dict(line.partition("=")[::2] for line in block.splitlines() if line)
        unit = shown.get("Id", "")
        read = _cap.described(shown.get("Description", ""))
        if (not unit.startswith("moxi-") or read is None or read.waiter is None
                or shown.get("ActiveState") not in states):
            continue
        waiter = read.waiter
        pid, _, ticks = waiter.partition(":")
        if pid.isdigit() and ticks.isdigit() and _bind.start_ticks(int(pid)) == ticks:
            continue
        found.append(Reaped(unit, waiter, _use_mib(system, shown.get("ControlGroup", ""))))
    return found


def _use_mib(system: _cap.System, group: str) -> int | None:
    if not group.strip():
        return None
    place = system.cgroup_dir(group)
    try:
        held = _cap.unreclaimable(_cap.read_stat(place / "memory.stat"))
    except OSError:
        return None
    if held is None:
        return None
    return (held + (_cap._figure(place / "memory.swap.current") or 0)) // _cap.MIB


def reap(system: _cap.System | None = None) -> list[Reaped]:
    """End every scope `orphans()` lists, and return them."""
    system = system or _cap._system(None)
    for one in _orphans(system, ("failed",)):
        system.systemctl("reset-failed", one.unit)
    ended = orphans(system)
    for one in ended:
        system.systemctl("kill", "--signal=SIGKILL", one.unit)
        system.systemctl("stop", one.unit)
        use = "unknown" if one.use_mib is None else f"{one.use_mib} MiB"
        _log.warning("ended %s: its waiter %s is gone (use %s)", one.unit, one.waiter, use)
    return ended


def doctor_row(system: _cap.System, *, fix: bool):
    """The doctor's row for scopes whose waiter is gone: listed, or ended with `fix`."""
    from .doctor import Row

    found = reap(system) if fix else orphans(system)
    if not found:
        return Row("moxi", "memory cap scopes", "ok", "no Moxi scope outlives its waiter")
    named = ", ".join(f"{one.unit} (waiter {one.waiter})" for one in found)
    if fix:
        return Row("moxi", "memory cap scopes", "ok", f"ended {len(found)}: {named}")
    return Row("moxi", "memory cap scopes", "warn",
               f"{len(found)} outlived {'its' if len(found) == 1 else 'their'} waiter: "
               f"{named}",
               problem="Moxi found leftover process groups whose starting process has ended",
               fix_words="Stop the leftover processes",
               fix_command=["moxi", "doctor", "--fix"])


__all__ = ["Reaped", "doctor_row", "orphans", "reap"]
