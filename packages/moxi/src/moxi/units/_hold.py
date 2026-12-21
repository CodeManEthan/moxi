"""Holding a foreign daemon's next start without stopping its running process.

`hold(ref)` keeps a changed foreign daemon from starting again while its current process
continues. `release(ref)` lets later starts use the changed definition. Both take the core
lock and make every supervisor call through its fence.

A hold is Moxi's own and is told apart from a disable a person made. systemd's is a marked
drop-in. launchd and Task Scheduler have one on/off setting whoever changes it, so there
the core records each hold it places, and whether the unit was already disabled before it,
in `units.json` (`moxi.units._state`): `place`, `take_off` and `settle_hold` keep that
record for both backends. A daemon reads held while its record says the hold was placed
and the unit is disabled. An entry whose hold was never placed is not a hold: the next
status or release drops it and changes nothing on the unit. A hold keeps the core lock
from that entry's write through the disable, so a status beside the hold leaves it.

A disable a person makes while Moxi's hold is on looks the same as the hold there, so
`release` undoes it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from . import _backend, _state
from ._apply import core_lock, fence as _fence
from ._fence import FenceError, Ran
from ._types import Acted


def hold(ref: str, *, runner=None) -> Acted:
    """Keep foreign daemon `ref` from starting again, without stopping it now.

    One `Acted` (act `hold`). A refusal is `ok=False` with one line. The hold is a
    systemd drop-in, a launchd disabled override, or Task Scheduler's disabled setting.
    """
    return _change("hold", ref, runner)


def release(ref: str, *, runner=None) -> Acted:
    """Remove `hold(ref)`, without starting the daemon now.

    One `Acted` (act `release`). Releasing a daemon that is not held is successful and
    changes nothing, and one that was disabled before its hold stays disabled.
    """
    return _change("release", ref, runner)


def _change(act: str, ref: str, runner) -> Acted:
    if not isinstance(ref, str) or not ref.strip() or ref != ref.strip():
        return Acted(None, ref, act, ok=False, lines=(
            f"a daemon's ref is a name with no blank space around it, not {ref!r}",))
    with core_lock():
        try:
            impl = _backend.implementation()
        except NotImplementedError as exc:
            return Acted(None, ref, act, ok=False, lines=(str(exc),))
        if impl is None:
            return Acted(None, ref, act, ok=False,
                         lines=("no supervisor on this system; nothing changed",))
        if impl.own(ref):
            return Acted(None, ref, act, ok=False, lines=(
                f"{ref} is in moxi's own unit namespace; {act} takes a foreign daemon",))
        fence = _fence(impl, runner)
        try:
            unit = impl.foreign(ref, fence, kind="daemon")
            if unit.kind != "daemon":
                return Acted(None, ref, act, ok=False,
                             lines=(f"{ref} is a timer; {act} takes a daemon",))
            change = impl.hold if act == "hold" else impl.release
            return change(ref, fence)
        except FenceError as exc:
            return Acted(None, ref, act, ok=False, lines=(f"{ref}: {exc}; not changed",))


# -- the record of a hold, for a supervisor with one on/off setting ---------------------------

def place(ref: str, key: str, *, enabled: bool, disable: Callable[[], Ran]) -> Acted:
    """Hold `ref`, recorded as `key`. `enabled` is the supervisor's setting read just now;
    `disable` turns it off.

    The record is written before `disable`, not yet placed, and marked placed only after
    `disable` returns. A stop between the two leaves that unplaced entry. It is not a
    hold: the next status or release drops it and leaves the unit as it is. A unit that
    is already disabled needs no call.
    """
    entry = _state.holds().get(key)
    if not enabled:
        # With an entry the hold is already on, and the entry says what was there before it.
        was_disabled = entry is None or entry.get("disabled") is True
        _state.record_hold(key, disabled=was_disabled, placed=True)
        return Acted(None, ref, "hold", ok=True)
    _state.record_hold(key, disabled=False, placed=False)
    ran = disable()
    if not ran.ok:
        # A call with no exit code (the time limit) may still have disabled the unit.
        # The entry stays unplaced. It is not a hold, and the next status or release
        # drops it without changing the unit.
        if ran.returncode is not None:
            _state.forget_hold(key)
        return Acted(None, ref, "hold", ok=False, lines=(ran.failure(),))
    _state.record_hold(key, disabled=False, placed=True)
    return Acted(None, ref, "hold", ok=True)


def take_off(ref: str, key: str, *, enable: Callable[[], Ran]) -> Acted:
    """Take the recorded hold `key` off `ref`; `enable` turns the supervisor's setting on.

    With no record, or one whose hold was never placed, nothing is called and that entry
    goes. A unit disabled before its hold stays so. This runs under the core lock, which
    a hold in flight holds too, so an entry still unplaced here was left behind."""
    entry = _state.holds().get(key)
    if entry is None or entry.get("placed") is not True:
        if entry is not None:
            _state.forget_hold(key, seen=entry)
        return Acted(None, ref, "release", ok=True, lines=(f"{ref} is not held",))
    lines: tuple[str, ...] = ()
    if entry.get("disabled") is True:
        lines = (f"{ref} was disabled before its hold, and is left as it is",)
    else:
        ran = enable()
        if not ran.ok:
            return Acted(None, ref, "release", ok=False, lines=(ran.failure(),))
    _state.forget_hold(key)
    return Acted(None, ref, "release", ok=True, lines=lines)


def settle_hold(entries: Mapping[str, dict], key: str, *, enabled: bool) -> bool:
    """Whether the daemon recorded as `key` is held, given the supervisor's `enabled`.

    `entries` is `_state.holds()` read before the supervisor was. An entry whose hold was
    never placed is not a hold: it is dropped when the core lock is free, and the unit is
    left as it is. A hold keeps that lock from the unplaced write through the disable, so
    a status beside it leaves the entry. A unit a person has enabled since a placed hold
    is not held, and that entry is dropped, unless a `hold` wrote a new one meanwhile.
    """
    entry = entries.get(key)
    if entry is None:
        return False
    if entry.get("placed") is not True:
        _drop_abandoned(key, entry)
        return False
    if enabled:
        try:
            _state.forget_hold(key, seen=entry)
        except OSError:
            pass  # a status that can't write still reads; the next one drops the entry
    return not enabled


def _drop_abandoned(key: str, seen: dict) -> None:
    """Drop `key` while its entry is still `seen` and no hold can be placing it.

    Takes the core lock only when it is free, so a status never waits on a hold or an
    install. A hold holds that lock across the unplaced write and the disable; while it
    does, or while this thread already holds the lock, the entry stays.
    """
    from .. import files, paths

    try:
        with files.lock(paths.core_lock(), timeout_s=0):
            current = _state.holds().get(key)
            if (current is not None and current.get("placed") is not True
                    and current == seen):
                _state.forget_hold(key, seen=seen)
    except (RuntimeError, files.LockTimeout, OSError):
        # RuntimeError: this thread already holds the core lock. LockTimeout: another
        # call holds it. Either way the entry may be one a hold is placing.
        return
