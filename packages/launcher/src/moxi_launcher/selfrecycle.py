"""Whether a launch's session can recycle itself, and whether it is told it may: the one
test the launcher's places read, so what a session is told and what its arm accepts can't
drift apart.

    missing(harness=..., target=..., ...)   # the first item that fails, or None
    missing(..., told=True)                 # the same, with the warn-at mark
    missing_of_row(row, told=...)           # either, read from a launch row

A launch is armed (its session can finish a self relaunch) when it is:

1. **set to relaunch**: `recycle_at_limit = relaunch`, set by a flag, the page, its
   preset or `[defaults]`. The row ships `off`, and `off` from any layer opts out, a
   launch's recorded `off` included, as does a row recorded with the retired `compact`.
2. **a Claude launch**: the relaunch exits the session through turns' `exit`, which only
   Claude's turns session offers.
3. **a slot launch**, with slots running here.
4. **not in a scratch folder** (`catalog.SCRATCH_RECYCLE`).
5. **one with a handoff folder** (`handoffs.handoff_dir`): with notes installed, notes
   must give the launch's folder a notes directory.

It is told, at its warn-at mark, that it may, when it is armed and also

6. **warned at a mark** (`is_mark`): its `warn_at` is `1x`, `1.5x` or `2x`, or a
   percent of the context window such as `30%` where the usage here takes one. The
   relaunch line rides on usage's notice at that mark.

A launch armed with no mark keeps the self relaunch and is never told: nothing tells it
when, and its agent may still run the verb. The composer stamps the relaunch crossing
only where the told test holds (`common.option_stamps`), the crossing handler answers only
where it holds (`recycle.crossing_line`), and the self arm accepts where the armed test
holds (`relaunch.may_recycle`). `presets.resolve` leaves a `[defaults]` relaunch out of a
launch that isn't armed, and warns of one typed, set on the page or by the preset.

An armed launch is also asked to restart once Moxi is updated under it: the composer
stamps `OLD_CODE_LINE` under turns' `OLD_CODE_LINE_ENV` where the armed test holds and
`relaunch.after_update` is on (`common.option_stamps`), and turns gives the session the
line once its own code is old. The doctor names an old session the launcher started that
isn't asked only because it isn't set to relaunch (`doctor.old_code_rows`), by the armed
test as if it were.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import catalog

#: The row that lets a launch recycle at its limit, and the value that recycles it itself.
RECYCLE_AT_LIMIT = "recycle_at_limit"
RELAUNCH = "relaunch"
#: The row holding the mark usage warns the session at, and the named marks it takes; a
#: percent of the context window is a mark too, by usage's word (`is_mark`).
WARN_AT = "warn_at"
MARKS = ("1x", "1.5x", "2x")
#: Where a value came from when the launcher left the value out (`presets.LEFT_OUT`).
LEFT_OUT = "left-out"

#: What turns gives an armed launch's session once it holds old Moxi code, word for word,
#: on one line. Its command is the one a session past its stop mark may still run.
OLD_CODE_LINE = (
    "Moxi was updated while this session ran, so part of it still runs the old version. "
    "Finish what you're doing. Then, at your next pause: let your subagents finish, start "
    "nothing new, and if the person is talking with you, finish that with them first. "
    "Write a handoff with the handoff skill, stop your background shells, run `moxi "
    "launcher relaunch --self --handoff FILE` as your last act and end your turn. If "
    "anything comes to you after that, the restart is called off: deal with it, bring the "
    "handoff up to date and run the command again. If you've just been given a long piece "
    "of work, and not by the person, put it in the handoff and restart before you start "
    "it. If your work is nearly done, finish it and stop as usual.")

#: The items, in the order they are tested.
OPTED_OUT, HARNESS, SLOT, SLOTS, SCRATCH, HANDOFFS, NO_MARK = (
    "opted-out", "harness", "slot", "slots", "scratch", "handoffs", "no-mark")


@dataclass(frozen=True)
class Missing:
    """The item a launch fails (`OPTED_OUT`, `HARNESS`, `SLOT`, `SLOTS`, `SCRATCH`,
    `HANDOFFS` or `NO_MARK`), and words for it: what is wrong and what to do."""

    item: str
    problem: str
    hint: str


def is_mark(value: object) -> bool:
    """Whether `value` is a warning mark: one of `MARKS`, else usage's `is_mark` (its
    interface `catalog.MARK_USAGE_INTERFACE`), true for a percent of the context window
    such as `30%`. `off`, an unset value and anything that is no text ask usage nothing
    and are no mark; a usage that is absent, broken or older says no. Never raises: the
    crossing handler reads it too."""
    if value in MARKS:
        return True
    if not isinstance(value, str) or value in ("", "off"):
        return False
    from moxi import modules

    try:
        found = modules.load("usage", interface=catalog.MARK_USAGE_INTERFACE)
        if not found.ok or found.api is None:
            return False
        return found.api.is_mark(value) is True
    except Exception:  # noqa: BLE001  (a usage that can't say knows no percent)
        return False


def source_of(values: Mapping[str, Any], name: str = RECYCLE_AT_LIMIT) -> str | None:
    """Where a launch row's value `name` came from, by the `sources` its values record;
    None when they record none for it."""
    sources = values.get("sources")
    found = sources.get(name) if isinstance(sources, Mapping) else None
    return str(found) if found else None


def missing(
    *,
    # keep-sorted start
    cwd: str | None,
    env: Mapping[str, str] | None = None,
    harness: str,
    in_slot: bool,
    slots_here: Callable[[], bool] | None = None,
    source: str | None,
    target: str | None,
    told: bool = False,
    unplaced: bool = False,
    values: Mapping[str, Any],
    # keep-sorted end
) -> Missing | None:
    """The first item a launch fails, or None when its session can recycle itself (with
    `told`, and is told it may at its warn-at mark: items 1 to 6, else 1 to 5).
    `in_slot` says the launch runs in a slot (a launch not yet placed: that its target is
    one). `values` are the launch's values; `source` is where `recycle_at_limit` came from
    (None when that was not recorded). `slots_here` stands in for `catalog.slots_here`.
    An `off` the launcher set itself (source `left-out`, where a `[defaults]` relaunch
    couldn't act) is named by the item that made it so, when one still fails. With
    `unplaced`, only the items that need no launch folder are tested (1 to 4), for a
    check made before any launch has one."""
    value = values.get(RECYCLE_AT_LIMIT)
    if value == RELAUNCH:
        return _cannot(
            # keep-sorted start
            cwd=cwd,
            env=env,
            harness=harness,
            in_slot=in_slot,
            slots_here=slots_here,
            target=target,
            told=told,
            unplaced=unplaced,
            values=values,
            # keep-sorted end
        )
    if value == "off" and source == LEFT_OUT:
        found = _cannot(
            # keep-sorted start
            cwd=cwd,
            env=env,
            harness=harness,
            in_slot=in_slot,
            slots_here=slots_here,
            target=target,
            told=told,
            unplaced=unplaced,
            values=values,
            # keep-sorted end
        )
        if found is not None:
            return found
        said = "holds recycle_at_limit off"
    elif value == "compact":
        said = "was launched with recycle_at_limit compact, which no longer acts"
    elif value == "off":
        said = "has recycle_at_limit off"
    else:
        said = "has no recycle_at_limit"
    return Missing(OPTED_OUT, f"{said}, so it can't relaunch itself",
                   "a launch with recycle_at_limit relaunch can recycle itself")


def _cannot(
    *,
    # keep-sorted start
    cwd: str | None,
    env: Mapping[str, str] | None,
    harness: str,
    in_slot: bool,
    slots_here: Callable[[], bool] | None,
    target: str | None,
    told: bool,
    unplaced: bool = False,
    values: Mapping[str, Any],
    # keep-sorted end
) -> Missing | None:
    """The first of items 2 to 5 the launch fails, and with `told` item 6, or None; with
    `unplaced`, of items 2 to 4 alone."""
    if harness != "claude":
        return Missing(HARNESS, f"is a {harness} launch, and only a Claude session can be "
                                "exited and relaunched", "launch the seat on Claude")
    if not in_slot:
        return Missing(SLOT, f"runs in its {target or 'terminal'}, and only a slot launch "
                             "is relaunched", "launch it in a slot (--target slot)")
    if not (slots_here or catalog.slots_here)():
        return Missing(SLOTS, "runs here, and slots does not run here",
                       "relaunch runs where slots run")
    if values.get("scratch"):
        problem, hint = catalog.SCRATCH_RECYCLE
        return Missing(SCRATCH, f"works in a scratch folder, and {problem}", hint)
    if unplaced:
        return None
    from . import handoffs

    try:
        handoffs.handoff_dir(str(cwd or "."), notes_dir=values.get("notes_dir") or None,
                             env=env, create=False, create_own=False)
    except handoffs.NoNotesDir as exc:
        return Missing(HANDOFFS, exc.problem.removeprefix("this launch "), exc.hint)
    mark = values.get(WARN_AT)
    if told and not is_mark(mark):
        return Missing(NO_MARK, f"warns at no mark (warn_at {mark or 'unset'}), so nothing "
                                "tells it when to recycle",
                       "set warn_at to 1x, 1.5x or 2x, or to a percent of the context "
                       "window such as 30%")
    return None


def missing_of_row(row: Any, *, slots_here: Callable[[], bool] | None = None,
                   env: Mapping[str, str] | None = None, told: bool = False) -> Missing | None:
    """`missing` for the launch row `row` (a `store.LaunchRow`)."""
    return missing(harness=row.harness, target=row.target,
                   in_slot=row.target == "slot" and bool(row.slot), cwd=row.cwd,
                   values=row.values, source=source_of(row.values), slots_here=slots_here,
                   env=env, told=told)


__all__ = [
    # keep-sorted start
    "HANDOFFS",
    "HARNESS",
    "LEFT_OUT",
    "MARKS",
    "Missing",
    "NO_MARK",
    "OLD_CODE_LINE",
    "OPTED_OUT",
    "RECYCLE_AT_LIMIT",
    "RELAUNCH",
    "SCRATCH",
    "SLOT",
    "SLOTS",
    "WARN_AT",
    "is_mark",
    "missing",
    "missing_of_row",
    "source_of",
    # keep-sorted end
]
