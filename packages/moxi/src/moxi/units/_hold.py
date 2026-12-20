"""Holding a foreign daemon's next start without stopping its running process.

`hold(ref)` keeps a changed foreign daemon from starting again while its current process
continues. `release(ref)` lets later starts use the changed definition. Both take the core
lock and make every supervisor call through its fence.
"""

from __future__ import annotations

from . import _backend
from ._apply import core_lock, fence as _fence
from ._fence import FenceError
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
    changes nothing.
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
