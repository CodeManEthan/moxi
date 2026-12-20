"""The slot calls: listing, create, remove, rename, hold, release, attach.

Every change runs under the module lock (`registry.locked()`): read the registry, read
tmux, act, write the registry. Reads take no lock.

The rule for `remove`: it kills only slots that are idle, unoccupied and unheld, unless
`force` names the slot, since a "free" slot can hold your own work. `force` still
refuses an occupied or held slot. `all_free` takes no `force`; it skips and lists every
slot it would not remove.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable
from dataclasses import replace

from moxi import proc, times

from . import backend, panes, places, registry, shell, tmux  # noqa: F401 -- tmux tests read slots.panes
from .errors import Refused, UsageError
from .model import (ENDED, FREE, HIGHEST, HOLD_MAX, HOME_MARK, LOWEST, MISSING, OCCUPIED,
                    Hold, Listing, Removed, Slot, check_holder, check_name, check_number,
                    session_name, session_target, window_target)
from .registry import Registry, Row


def _words_attach(number: int) -> str:
    return f"moxi slots attach {number}"


def resolve(slot: int | str, reg: Registry) -> int:
    """The number a slot argument means: a number (or its digits), or a registered name.
    Raises `UsageError` for a malformed one and `Refused("no-slot")` for an unknown
    name."""
    if isinstance(slot, str) and slot.isdigit():
        slot = int(slot)
    if isinstance(slot, int) and not isinstance(slot, bool):
        return check_number(slot)
    name = check_name(slot)
    number = reg.by_name(name)
    if number is None:
        raise Refused("no-slot", f"no slot is named {name}; `moxi slots list` shows the "
                                 "slots")
    return number


def list_slots() -> Listing:
    """Every slot, from one backend snapshot joined with the registry. Never raises: when
    the slots can't be read the listing says so (`ok` False, `why`)."""
    from .errors import SlotsError

    try:
        reg = registry.read()
        return backend.current().snapshot(reg)
    except SlotsError as exc:
        return Listing(ok=False, why=str(exc))


def show(slot: int | str) -> Slot | None:
    """One slot, or None when it is neither registered nor a live session. Raises
    `RegistryError`, `TryAgain` or `TmuxError` when the slots can't be read."""
    reg = registry.read()
    try:
        number = resolve(slot, reg)
    except Refused:
        return None
    return backend.current().snapshot(reg).find(number)


def _snapshot() -> tuple[Registry, Listing]:
    reg = registry.read()
    return reg, backend.current().snapshot(reg)


def _lowest_free(reg: Registry, listing: Listing, taken: Iterable[int] = ()) -> int | None:
    """The lowest number in neither the registry nor live tmux."""
    used = set(reg.rows) | {s.number for s in listing.unregistered} | set(taken)
    return next((n for n in range(LOWEST, HIGHEST + 1) if n not in used), None)


def _cap_words(count: int, cap: int, adding: int, *, launch: bool) -> str:
    """Why `adding` new slots are refused with `count` registered and `cap` the most
    `max_slots` allows, with the setting that would let them in."""
    if count == cap:
        head = f"there are {count} slots, the most max_slots allows"
    elif count > cap:
        head = f"there are {count} slots, more than max_slots ({cap}) allows"
    else:
        head = (f"there are {count} slots, and {adding} more would pass max_slots "
                f"({cap})")
    raise_to = min(count + adding, HIGHEST)
    fix = f"raise it with: moxi config set slots max_slots {raise_to}"
    if launch:
        return f"no slot is free and {head}; free a slot, or {fix}"
    return f"{head}; remove a slot with `moxi slots remove N`, or {fix}"


def refuse_past_cap(reg: Registry, adding: int, *, launch: bool) -> None:
    """Refuse `no-free-slot` when adding `adding` new slot numbers to the registry would
    put more slots in it than `max_slots` allows. Slots already registered, missing ones
    included, count; a slot made again keeps its number and adds nothing. `launch` words
    the refusal for a start that found no slot free. Call it under the lock."""
    from .settings import max_slots

    cap = max_slots()[0]
    count = len(reg.rows)
    if adding < 1 or count + adding <= cap or (cap == HIGHEST and count + adding > cap):
        # At 999 the numbers themselves run out first, and that refusal says so.
        return
    raise Refused("no-free-slot", _cap_words(count, cap, adding, launch=launch))


def make_session(number: int) -> None:
    """Make session `slot-<number>` and its home window, in one tmux call: the session
    keeps living with no client (`destroy-unattached off`), and its home window is marked
    and keeps a dead shell (`remain-on-exit on`). Call it under the lock."""
    target = window_target(number)
    home = os.environ.get("HOME") or os.path.expanduser("~")
    tmux.call("new-session", "-d", "-E", "-s", session_name(number), "-c", home,
              ";", "set-option", "-t", target, "destroy-unattached", "off",
              ";", "set-option", "-w", "-t", target, HOME_MARK, "on",
              ";", "set-option", "-w", "-t", target, "remain-on-exit", "on")


#: Seconds `create` waits at most for a new slot's home pane to be past its start: the
#: pane runs a shell that execs `moxi-slots-shell` (and, under the pane cap, `systemd-run`
#: and the binder) before the slot's own shell.
SHELL_WAIT = 2.0
#: Looks in a row at which `create` still takes a pane for starting while the command line
#: of its process can't be read. An exec is over by then; a system that never shows it
#: must not cost every slot the whole wait.
UNREAD_LOOKS = 5


def _start_step(program: str) -> bool:
    """Whether a program's name is one only a start's steps have, in any case: on macOS a
    framework build's Python reads `Python`. tmux's own name is the pane's before its
    first exec, and `moxi-slots-shell` is what tmux calls a pane in the middle of one."""
    name = os.path.basename(program).lstrip("-").lower()
    return name in (shell.SCRIPT, "systemd-run") or name.startswith(("python", "tmux"))


def _starting(pane: panes.Pane) -> bool | None:
    """Whether a live home pane is still in one of its start's steps: tmux before its
    exec, the shell tmux runs `moxi-slots-shell` with, Python running that or the binder,
    `systemd-run`, or an exec from one to the next.

    The first shell has the finished shell's name, so the command line of the pane's
    process is read too. It is read after `pane` was, so it shows the same step or a later
    one. A live process with an empty command line is in an exec; one whose command line
    can't be read is past its start under another program's name, and under the shell's own
    can't be told (None)."""
    if pane.dead:
        return False
    if _start_step(pane.command):
        return True
    if pane.pid is None:
        return False
    words = proc.cmdline(pane.pid)
    if words is None:
        return None if panes.runs_shell(pane) else False
    return (not words or _start_step(words[0])
            or any(shell.SCRIPT in word for word in words))


def await_shells(numbers: Iterable[int], *, wait: float = SHELL_WAIT) -> None:
    """Return once the home pane of each slot in `numbers` is past its start (it runs its
    shell, another program, or has died), or after `wait` seconds."""
    names = {session_name(n) for n in numbers}
    unread = dict.fromkeys(names, 0)

    def starting(pane: panes.Pane) -> bool:
        found = _starting(pane)
        unread[pane.session] = unread[pane.session] + 1 if found is None else 0
        return unread[pane.session] < UNREAD_LOOKS if found is None else found

    deadline = time.monotonic() + wait
    while names:
        names &= {p.session for p in panes.read()
                  if p.home and p.session in names and starting(p)}
        if not names or time.monotonic() >= deadline:
            return
        time.sleep(0.02)


def create(numbers: Iterable[int] | None = None, *, count: int = 1,
           name: str | None = None) -> list[int]:
    """Make slots: the given `numbers` (a missing one is made again), or the `count`
    lowest free numbers. `name` names the one slot made. Returns the numbers made, once
    their home panes run their shells (`await_shells`, on tmux).

    Refuses `in-use` for a number whose session is live, `name-taken` for a name another
    slot has, and `no-free-slot` when no number from 1 to 999 is free or the new numbers
    would put more slots in the registry than `max_slots` allows (a missing slot made
    again adds none)."""
    wanted = None if numbers is None else sorted({check_number(n) for n in numbers})
    if wanted == []:
        wanted = None
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise UsageError(f"count is a whole number of at least 1, not {count!r}")
    if wanted is not None and count != 1:
        raise UsageError("give slot numbers or a count, not both")
    if name is not None:
        check_name(name)
        if (len(wanted) if wanted else count) != 1:
            raise UsageError("a name names one slot; create one slot to name it")
    active = backend.current()
    active.ensure()
    made: list[int] = []
    with registry.locked():
        reg, listing = _snapshot()
        if name is not None:
            other = reg.by_name(name)
            if other is not None and (wanted is None or other not in wanted):
                raise Refused("name-taken", f"slot {other} is named {name}; pick another "
                                            "name, or `moxi slots rename "
                                            f"{other} --clear` first")
        if wanted is None:
            refuse_past_cap(reg, count, launch=False)
            wanted = []
            for _ in range(count):
                number = _lowest_free(reg, listing, wanted)
                if number is None:
                    raise Refused("no-free-slot",
                                  f"every number from {LOWEST} to {HIGHEST} is a slot; "
                                  "remove one with `moxi slots remove N`")
                wanted.append(number)
        for number in wanted:
            found = listing.find(number)
            if found is not None and found.state != MISSING:
                raise Refused("in-use", f"slot {number} already exists; attach with "
                                        f"`{_words_attach(number)}`")
        refuse_past_cap(reg, sum(1 for number in wanted if number not in reg.rows),
                        launch=False)
        try:
            for number in wanted:
                row = reg.rows.get(number)
                if row is None:
                    reg.rows[number] = Row(time.time())
                try:
                    active.create_slot(number, reg)
                except BaseException:
                    if row is None:
                        reg.rows.pop(number, None)
                    raise
                made.append(number)
                reg.rows[number].created = time.time()
            if name is not None:
                reg.rows[made[0]].name = name
        finally:
            if made:
                registry.write(reg)
    if active.name == "tmux":
        await_shells(made)
    return made


def _remove_why(found: Slot | None, number: int, *, force: bool,
                holder: str | None) -> tuple[str, str] | None:
    """Why `number` is not removed, as (reason, words), or None when it may be."""
    if found is None:
        return "no-slot", f"there is no slot {number}"
    if found.state == OCCUPIED:
        label = f" ({found.label})" if found.label else ""
        return "occupied", (f"slot {number} runs a launch{label}; end it through its "
                            "session first")
    if found.hold is not None and found.hold.holder != holder:
        return "held", (f"slot {number} is held by {found.hold.holder} "
                        f"{until_words(found.hold)}; `moxi slots release {number} "
                        f"--holder {found.hold.holder}` ends the hold")
    if found.state == MISSING or found.idle or force:
        return None
    return "in-use", (f"slot {number} is not idle (a client attached, a window of yours, "
                      f"or a program in its shell); `moxi slots remove {number} --force` "
                      "removes it anyway")


def until_words(reservation: Hold) -> str:
    """How long a hold lasts, for a sentence: `until <time>`, or `until released by hand`
    for one with no `until`."""
    if reservation.until is None:
        return "until released by hand"
    return f"until {times.moment(reservation.until, show_seconds=True)}"


def remove(numbers: Iterable[int | str] | None = None, *, all_free: bool = False,
           force: bool = False, holder: str | None = None) -> Removed:
    """Kill slots' sessions and drop their rows.

    With `numbers`, every one must be removable or nothing is removed: the first refusal
    is raised (`no-slot`, `occupied`, `held`, `in-use`). A missing slot only loses its
    row. With `all_free`, every registered slot that is free or ended, idle and unheld is
    removed and the rest are listed in `skipped`. `holder` names a hold the caller has."""
    if all_free and (numbers or force):
        raise UsageError("all_free takes no slot numbers and no force")
    if not all_free and not numbers:
        raise UsageError("name the slots to remove, or all_free")
    if holder is not None:
        check_holder(holder)
    removed: list[int] = []
    skipped: list[tuple[int, str]] = []
    with registry.locked():
        reg, listing = _snapshot()
        if all_free:
            targets = []
            for found in listing.slots:
                if found.state not in (FREE, ENDED):
                    skipped.append((found.number, found.state))
                    continue
                why = _remove_why(found, found.number, force=False, holder=holder)
                if why is not None:
                    skipped.append((found.number, why[0]))
                    continue
                targets.append(found)
        else:
            targets = []
            for slot in numbers:
                number = resolve(slot, reg)
                found = listing.find(number)
                why = _remove_why(found, number, force=force, holder=holder)
                if why is not None:
                    raise Refused(why[0], why[1], holder=_holder_of(found, why[0]))
                if found not in targets:
                    targets.append(found)
        active = backend.current()
        try:
            for found in targets:
                if found.state != MISSING:
                    active.kill_slot(found.number, reg)
                reg.rows.pop(found.number, None)
                removed.append(found.number)
        finally:
            if removed:
                registry.write(reg)
    return Removed(tuple(removed), tuple(skipped))


def _holder_of(found: Slot | None, reason: str):
    """Who has a taken slot, for a refusal with `reason`: the hold's holder and until for
    `held`, the last launch's label and meta for `occupied` (or `live-pane`)."""
    if found is None:
        return None
    if reason == "held" and found.hold is not None:
        return {"holder": found.hold.holder, "until": found.hold.until}
    if reason in ("occupied", "live-pane") and found.last is not None:
        return {"label": found.last.label, "meta": found.last.meta}
    return None


def rename(slot: int | str, name: str | None) -> None:
    """Give a registered slot a name, or clear it with None. Refuses `no-slot` for an
    unregistered slot and `name-taken` for a name another slot has."""
    if name is not None:
        check_name(name)
    with registry.locked():
        reg = registry.read()
        number = resolve(slot, reg)
        row = reg.rows.get(number)
        if row is None:
            raise Refused("no-slot", f"there is no slot {number}; `moxi slots create "
                                     f"{number}` makes it")
        if name is not None:
            other = reg.by_name(name)
            if other is not None and other != number:
                raise Refused("name-taken", f"slot {other} is named {name}")
        row.name = name
        registry.write(reg)


def hold(slot: int | str, holder: str, seconds: float | None = None, *,
         expect: str | None = None) -> Hold:
    """Reserve a registered slot for `holder`: for `seconds` (at most 24 h), or, with
    `seconds` None, until the holder releases it. The slot may be in any state, missing
    included: a hold reserves the number. A slot another live holder holds is refused
    (`held`, naming them), and a number with no registry row `no-slot`. The same holder
    holding again replaces its hold.

    `expect`, a request id, makes the hold conditional: it is refused `changed` unless the
    slot's last launch carries that `request_id` in its meta, checked under the same lock
    as the hold."""
    check_holder(holder)
    if seconds is not None and (isinstance(seconds, bool)
                                or not isinstance(seconds, (int, float))
                                or not 0 < seconds <= HOLD_MAX):
        raise UsageError(f"a hold lasts more than 0 and at most {HOLD_MAX} seconds, or "
                         f"until released (None), not {seconds!r}")
    if expect is not None and not (isinstance(expect, str) and expect):
        raise UsageError(f"expect is a request id, not {expect!r}")
    with registry.locked():
        reg = registry.read()
        number = resolve(slot, reg)
        row = reg.rows.get(number)
        if row is None:
            raise Refused("no-slot", f"there is no slot {number}; `moxi slots create "
                                     f"{number}` makes it")
        now = time.time()
        current = row.live_hold(now)
        if current is not None and current.holder != holder:
            raise Refused("held", f"slot {number} is held by {current.holder} "
                                  f"{until_words(current)}",
                          holder={"holder": current.holder, "until": current.until})
        if expect is not None:
            meta = row.last.meta if row.last is not None else None
            found = meta.get("request_id") if isinstance(meta, dict) else None
            if found != expect:
                raise Refused("changed", f"slot {number}'s last launch is "
                                         f"{found or 'none recorded'}, not {expect}",
                              holder=_holder_of_row(row))
        row.hold = Hold(holder, None if seconds is None else now + float(seconds))
        registry.write(reg)
        return row.hold


def _holder_of_row(row: Row) -> dict | None:
    """The last launch's label and meta from a registry row, for a `changed` refusal."""
    if row.last is None:
        return None
    return {"label": row.last.label, "meta": row.last.meta}


def release(slot: int | str, holder: str) -> bool:
    """End `holder`'s hold on a slot. True when a live hold of theirs ended; False when
    they had none (another holder's hold is left alone)."""
    check_holder(holder)
    with registry.locked():
        reg = registry.read()
        number = resolve(slot, reg)
        row = reg.rows.get(number)
        if row is None or row.hold is None or row.hold.holder != holder:
            return False
        live = row.hold.live(time.time())
        row.hold = None
        registry.write(reg)
        return live


#: The longest reason `settle` takes.
SETTLED_MAX = 200


def settle(slot: int | str, why: str) -> bool:
    """End a slot's crashed reading without a run: record `why` as its last run's end
    (`last.ended` with `settled`, no status and no signal). True when written; False
    when the slot has no last launch to settle. Refuses `no-slot` for a number with no
    registry row and `occupied` for a slot whose run pane is live. A new placement
    replaces `last`, and so ends a settled record too."""
    from .model import RunEnd

    if not isinstance(why, str) or not why or len(why) > SETTLED_MAX \
            or not why.isprintable():
        raise UsageError(f"why is 1-{SETTLED_MAX} printable characters, not {why!r}")
    with registry.locked():
        reg, listing = _snapshot()
        number = resolve(slot, reg)
        row = reg.rows.get(number)
        found = listing.find(number)
        if row is None or found is None:
            raise Refused("no-slot", f"there is no slot {number}")
        if found.state == OCCUPIED:
            raise Refused("occupied", f"slot {number} runs a launch; a live run is not "
                                      "settled", holder=_holder_of(found, "occupied"))
        if row.last is None:
            return False
        row.last = replace(row.last, ended=RunEnd(time.time(), None, None, settled=why))
        registry.write(reg)
        return True


def inside_this_server(env=None) -> bool:
    """Whether this process runs in a pane of this module's server (its `TMUX` names
    the same socket)."""
    env = os.environ if env is None else env
    value = env.get("TMUX", "")
    if not value or not env.get("TMUX_PANE"):
        return False
    socket = value.split(",", 1)[0]
    try:
        return os.path.samefile(socket, places.socket())
    except OSError:
        return False


def attach_argv(slot: int | str) -> list[str]:
    """The command that attaches a terminal to a slot. A slot with no session (missing,
    or a number not yet a slot) is made first, through `create`, so a new number is
    refused at `max_slots` (`no-free-slot`); an unknown name is refused (`no-slot`)."""
    active = backend.current()
    reg = registry.read()
    number = resolve(slot, reg)
    found = active.snapshot(reg).find(number)
    if found is None or found.state == MISSING:
        try:
            create([number])
        except Refused as exc:
            if exc.reason != "in-use":
                raise
        reg = registry.read()
    return active.attach_argv(number, reg)


def attach_env(argv: list[str], env=None) -> dict[str, str]:
    """The environment to run the attach command in."""
    return backend.current().attach_env(argv, env)


def busy() -> list[str]:
    """Why the server can't be stopped now: one line per slot that is occupied or not
    idle, and per job running. [] when none is, or no server answers. Raises when the
    slots can't be read."""
    from .jobs import jobs

    reg = registry.read()
    listing = backend.current().snapshot(reg)
    lines = []
    for found in (*listing.slots, *listing.unregistered):
        if found.state == MISSING:
            continue
        if found.state == OCCUPIED:
            label = f" ({found.label})" if found.label else ""
            lines.append(f"slot {found.number} is occupied{label}")
        elif not found.idle:
            lines.append(f"slot {found.number} is not idle")
    lines += [f"job {j.name} is running" for j in jobs() if j.running]
    return lines


def quoted(argv: list[str]) -> str:
    return backend.current().quote_argv(argv)


__all__ = ["resolve", "list_slots", "show", "refuse_past_cap", "make_session", "SHELL_WAIT",
           "await_shells", "create", "remove", "rename",
           "hold", "release", "until_words", "SETTLED_MAX", "settle", "inside_this_server",
           "attach_argv", "attach_env", "busy", "quoted"]
