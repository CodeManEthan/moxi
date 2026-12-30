"""`apply` and `remove`: carrying a plan out under the core lock.

The core's half is the same on every backend: the core lock; what a `refuse`, a `skip`
and a `keep` mean; the hold on a changed switched timer; moving a foreign file aside with
`replace=True`; and one `Applied` per change. The backend's `apply` does the rest in its
own order (see `moxi.units._backend.Backend.apply`).

The hold: a timer `add` or `change` whose timer has a `switch` is written only when
`units.json` already holds that change's declaration digest. Only the settle step writes
that entry, after it has set the switch, so no other caller makes a changed timer fire
behind a switch that was on for its old declaration. Any other caller gets
`Applied(ok=True)` with a line naming `moxi install <module> --units-only`
(`moxi.units.write_fix`), and the unit is left as it is. A switchless timer has no entry
and is written by any caller.

A switch another unit of the module also uses (a daemon's, or another timer's) is never
written by the settle step, so such a timer is installed, off, only while that key reads
off. Its held line says so and names the key, with the commands that turn it off, write
the units and turn it on again, rather than sending the user to an install that would
hold it again.

The cleared set: `moxi install <module> --units-only` decides each timer itself and
passes `cleared`, the names (`<module>/<name>`) of the timers it cleared. Given one,
`apply` writes a timer `add` or `change` (after its `replace` handling) only when its name
is in the set, and leaves every other one as it is, silently: no held line, since the step
printed one for each timer it held. Daemons, sockets, keeps and removes go as without it.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Collection, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import replace as _replaced
from pathlib import Path

from . import _backend, _state, _written
from ._backend import ApplyIO
from ._fence import Fence
from ._types import Applied, UnitChange


@contextmanager
def core_lock():
    """The core lock, held for `apply`, `remove`, the acts, `resume`, `hold`, `release`,
    `wrap` and `unwrap`.

    Every unit call that writes or acts takes it here, and only here. It is taken with
    `nested=True`: under an install (its own process, or a settle child that adopted
    the install's claim) it yields at once, and so does a call made inside another
    `core_lock()` block, or inside `lock(core_lock(), nested=True)`, on the same
    thread; every other caller takes the lock and waits for it.
    """
    from .. import files, paths

    with files.lock(paths.core_lock(), nested=True):
        yield


def apply(changes: Iterable[UnitChange], *, replace: bool = False, restart: bool = False,
          runner=None, say: Callable[[str], object] = print,
          cleared: Collection[str] | None = None) -> list[Applied]:
    """Carry out a plan; one `Applied` per change, in order. Takes the core lock.

    `replace=True` writes a unit planned `refuse` for a foreign file, moving that file to
    `DATA/moxi/displaced/<UTC stamp>/<file>` first. `restart=True` (after a module
    upgrade) restarts running daemons whose entry says `upgrade = "restart"` even when
    their text is unchanged. `runner` replaces the supervisor runner (tests); `say`
    prints each line.

    A `keep` is ok with no line, and goes to the backend only with `restart=True`, or when
    the backend loads a current unit its supervisor has not loaded (`loads_kept`:
    launchd), which says so in a line; a `skip` is ok with its reason; a `refuse` prints its
    reason and is `ok=False`, except for cause `editable`, which is how a development
    install reads and is ok. A failed step prints the command and the supervisor's text
    and one remedy line, makes that change `ok=False`, and the rest go on.

    `cleared`, given by `moxi install <module> --units-only` alone, names the timers it
    cleared: a timer `add` or `change` not named there is left as it is, ok, with no line.
    """
    changes = list(changes)
    with core_lock():
        return apply_held(changes, replace=replace, restart=restart, runner=runner,
                          say=say, cleared=cleared)


def apply_held(changes: Sequence[UnitChange], *, replace: bool = False,
               restart: bool = False, runner=None,
               say: Callable[[str], object] = print,
               cleared: Collection[str] | None = None) -> list[Applied]:
    """`apply` without taking the core lock, for a caller that holds it. Since the lock
    is taken with `nested=True`, `apply` itself yields inside such a caller's block, so
    callers use `apply`; `apply` is built on this."""
    done: dict[int, Applied] = {}
    order: list[UnitChange] = []
    act: list[UnitChange] = []
    kept: list[UnitChange] = []
    recorded = _state.read()
    for change in changes:
        displaced = False
        if change.action == "refuse" and change.cause == "foreign" and replace \
                and change.texts:
            change = _replaced(change, action="change", cause=None)
            displaced = True
        order.append(change)
        timer = change.kind == "timer" and change.action in ("add", "change")
        if change.action == "refuse":
            say(change.reason)
            done[id(change)] = Applied(change, change.cause == "editable", (change.reason,))
        elif change.action == "skip":
            say(change.reason)
            done[id(change)] = Applied(change, ok=True, lines=(change.reason,))
        elif change.action == "keep" and not restart:
            kept.append(change)
        elif timer and cleared is not None:
            if change.unit in cleared:
                act.append(change)
            else:
                done[id(change)] = Applied(change, ok=True)
        elif change.action in ("add", "change") and _held(change, recorded):
            line = _held_line(change, sharers(change, changes), replace=displaced)
            say(line)
            done[id(change)] = Applied(change, ok=True, lines=(line,))
        elif change.action in ("add", "change", "remove", "keep"):
            act.append(change)
        else:
            raise ValueError(f"{change.unit}: no such action {change.action!r}")
    if kept:
        impl = _loader()
        if impl is not None:
            act.extend(kept)
        for change in kept if impl is None else ():
            done[id(change)] = Applied(change, ok=True)
    if act:
        impl = _backend.implementation()
        if impl is None:
            for change in act:
                line = f"{change.unit}: no supervisor on this system; nothing was written"
                say(line)
                done[id(change)] = Applied(change, ok=False, lines=(line,))
        else:
            io = _io(impl, runner, say, replace=replace)
            impl.apply(act, restart=restart, io=io)
            for change in act:
                done[id(change)] = io.result(change)
    return [done[id(change)] for change in order]


def _loader():
    """The backend when it loads a current unit its supervisor has not loaded
    (`loads_kept`), else None; None too where there is no writer."""
    try:
        impl = _backend.implementation()
    except NotImplementedError:
        return None
    return impl if getattr(impl, "loads_kept", False) else None


def remove(module: str, *, runner=None, say: Callable[[str], object] = print
           ) -> list[Applied]:
    """Remove every unit carrying `module`'s mark, unwrap every foreign timer it wrapped,
    and drop its `units.json` entries (uninstall). Reads no declaration, so it works for a
    module whose package is broken. Takes the core lock."""
    with core_lock():
        impl = _backend.implementation()
        if impl is None:
            _state.forget(module)
            _forget_written(module, say)
            return []
        changes = [UnitChange(module, ref.name, ref.kind, "remove", None, ref.paths, None,
                              "uninstalled", enabled_before=ref.enabled)
                   for ref in impl.marked(module)]
        out: list[Applied] = []
        if changes:
            io = _io(impl, runner, say, replace=False)
            impl.apply(changes, restart=False, io=io)
            out = [io.result(change) for change in changes]
        for acted in impl.unwrap_all(module, fence(impl, runner)):
            change = UnitChange(module, acted.name, "wrap", "remove", None, (), None,
                                "unwrapped")
            out.append(Applied(change, acted.ok, acted.lines))
        _state.forget(module)
        _forget_written(module, say)
        return out


def _forget_written(module: str, say: Callable[[str], object]) -> None:
    try:
        _written.forget(module)
    except _written.WriteRecordError as exc:
        say(f"{module}: its unit write records are not forgotten: {exc}")


def fence(impl, runner=None) -> Fence:
    """The fence for backend `impl`: through `runner` when given, else the backend's own
    `runner` attribute when it has one (a test backend), else the real supervisor."""
    return Fence(impl.supervisor, runner or getattr(impl, "runner", None))


def _io(impl, runner, say, *, replace: bool) -> ApplyIO:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())  # noqa: MX7 -- a backup file name

    def recorded(write: Callable[[UnitChange], None]) -> Callable[[UnitChange], None]:
        # The unit's files are already changed; a record Moxi can't read is left alone
        # and the change is not ok, its line naming the file.
        def run(change: UnitChange) -> None:
            try:
                write(change)
            except _written.WriteRecordError as exc:
                io.failed.add(id(change))
                io.say(change, f"{change.unit}: its write is not recorded: {exc}")
        return run

    io = ApplyIO(fence(impl, runner), say=say, replace=replace,
                 on_displaced=lambda path: _displaced(stamp, path),
                 on_written=recorded(_written.record),
                 on_deleted=recorded(_written.unrecord))
    io.encoding = impl.encoding
    return io


def _displaced(stamp: str, path: Path) -> Path:
    from .. import paths

    return paths.core().data_dir() / "displaced" / stamp / path.name


def _held(change: UnitChange, recorded: dict) -> bool:
    """True when a switched timer's change waits for the settle step."""
    if change.kind != "timer" or change.switch is None:
        return False
    entry = recorded.get(change.unit)
    return not (isinstance(entry, dict) and entry.get("digest") == change.digest)


def _held_line(change: UnitChange, others: Sequence[str] = (), *,
               replace: bool = False) -> str:
    from . import write_fix

    if others:
        return shared_line(change, others, held=True)
    what = "is new" if change.action == "add" else "changed"
    return (f"{change.unit} {what}; `{write_fix(change.module, replace=replace)}` writes "
            "it, and asks first when its switch is on")


def sharers(change: UnitChange, changes: Iterable[UnitChange]) -> list[str]:
    """The other daemons and timers among `changes` whose switch is `change`'s, as
    `<module>/<name>`, in plan order. Empty for a unit with no switch."""
    switch = change.switch
    if switch is None:
        return []
    out = []
    for other in changes:
        if other.kind not in ("daemon", "timer") or other.switch != switch:
            continue
        if (other.kind, other.name) == (change.kind, change.name):
            continue
        if other.unit not in out:
            out.append(other.unit)
    return out


def shared_line(change: UnitChange, others: Sequence[str], *, held: bool) -> str:
    """The line for a switched timer whose switch key other units also use: the settle
    step leaves that key as it is. With `held`, the timer waits for the key to read off,
    and the line names the commands that write it (`write_fix`'s shared form)."""
    from . import write_fix

    switch, module = change.switch, change.module
    whose = (f"{others[0]}'s switch" if len(others) == 1
             else f"the switch of {', '.join(others)}")
    line = (f"{change.unit}: {switch} is also {whose}; set it with moxi config set "
            f"{module} {switch}")
    if held:
        line += (f"; it is written while {switch} is false: "
                 f"{write_fix(module, shared=switch)}")
    return line
