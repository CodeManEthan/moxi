"""Module skills held by loadout: taking a module's placements over, and placing one the
manifest lists as its module.

Three rules decide every case:

- **One owner.** Every placement loadout holds of a module's skill is one that module
  handed over (`moxi.place.adopt`), so the module's own skills step finds the target in
  its `handed` map and skips it.
- **A hand-over is one skill's choice.** A skill placed because the manifest lists it is
  handed over *seeded*: it never stands in for a yes to the module's skills question.
- **Disabled stays off.** A skill the manifest disables is not left placed.

`take(modules)` lists each module's own placements (made after a yes at its question) in
the manifest's `[user] skills` with the harnesses they were placed for, then hands them to
loadout, unseeded. It writes the manifest first and places nothing. Only a placement at
its harness row's folder is taken (`at_harness_dir`), which is where a module's skills
step puts one. A placement a module made at a path of its own choosing (with `dest`, as
turns' setup places its Claude Code folder) stays with that module: its teardown and its
uninstall remove it, and loadout never holds it.

`place_seeded(module, item)` places a skill nobody has placed (a second machine, the
cloud): planned and applied as the module, its `add` step alone, then handed over seeded.
With `replace` (an occupant `--replace` names), the module's refusal for that path is
applied the same way, moving the path aside, and the skill is handed over seeded too.
If the hand-over fails, the one placement is undone in the same run. The span from the
placement to the hand-over defers `SIGINT` and `SIGTERM` until it ends.

Both run under the core lock the caller holds.
"""

from __future__ import annotations

import signal
import threading
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

OWNER = "loadout"


@dataclass(frozen=True)
class Taken:
    """One placement handed to loadout: its module and the `Placed` loadout now holds."""

    module: str
    placed: object


def take(modules: Iterable[str] | None = None, *, loadout_dir=None,
         say: Callable[[str], object] = print) -> list[Taken]:
    """Hand every placement of each module in `modules` (every installed module but
    loadout when None) at its harness row's folder (`at_harness_dir`) to loadout,
    unseeded, and list each in the manifest with the harnesses taken. A placement made
    with `dest` is left to the module. Returns what was taken.

    The manifest is written first, listing what is about to be handed over: one that
    doesn't read raises its `ManifestError`, and a write that fails raises (the lock held
    past its wait, say), both before anything is handed over, so loadout never holds a
    placement its manifest doesn't list (the next plan would remove it). A skill listed
    and then not handed over reads `ok`, its module's, and the next `take` hands it
    over. While the manifest isn't there and loadout holds what it placed
    (`moxi_loadout.ledger.missing_manifest`), it takes nothing and says so in one line: the
    placements stay their modules'."""
    from moxi import place

    from moxi_loadout import ledger, manifest, stores, writes

    gone = ledger.missing_manifest(stores.manifest_path(loadout_dir))
    if gone:
        say(f"loadout: no module skill was taken over: {gone[0]}")
        return []
    manifest.load(loadout_dir)

    if modules is None:
        from moxi.modules import installed

        modules = sorted({e.name for e in installed()} - {OWNER})
    table, _ = place.harnesses()
    theirs = {module: [p for p in place.status(module) if at_harness_dir(p, table)]
              for module in modules if module != OWNER}
    skills: dict[str, list[str]] = {}
    for module, mine in theirs.items():
        for p in mine:
            skills.setdefault(f"{module}/{p.name}", []).append(p.harness)
    if skills:
        writes.adopt(skills, loadout_dir=loadout_dir)
    taken: list[Taken] = []
    for module, mine in theirs.items():
        if mine:
            taken += [Taken(module, p) for p in place.adopt(module, OWNER, mine, say=say)]
    return taken


def at_harness_dir(placed, table=None) -> bool:
    """Whether `placed` (a `moxi.place.Placed`) sits at its harness row's folder for its
    kind, `<folder>/<name>`, which is where a module's skills step places an item.

    A placement anywhere else was made with `dest`, by a module's own code, and is left to
    whoever made it: loadout never takes it over. A placement whose harness has no row
    now, or whose row has no folder for its kind, reads False too. `table` is
    `moxi.place.harnesses()`'s first value, read when None."""
    from moxi import place

    if table is None:
        table, _ = place.harnesses()
    row = table.get(placed.harness)
    harness_dir = None if row is None else row.harness_dir(placed.kind)
    if harness_dir is None:
        return False
    return place.target_key(harness_dir / placed.name) == place.target_key(placed.path)


@dataclass(frozen=True)
class Seeded:
    """What placing a module skill from the manifest came to: `placed` (loadout's now),
    else the module's `step` that was refused, or `line` saying what failed."""

    placed: object = None
    step: object = None
    line: str = ""


def place_seeded(module: str, item, *, replace: bool = False, accept_diff: bool = False,
                 ask: Callable[[str], bool] | None = None,
                 say: Callable[[str], object] = print,
                 on_moved: Callable[[object, Path], object] | None = None) -> Seeded:
    """Place `item` (a skill of `module`) as `module`, then hand it to loadout seeded.

    The module's plan for the item is applied for its own step only, never the `remove`
    steps the plan yields for the module's other placements. With `replace`, a step
    refused for an untracked path in the way (cause `occupant`) is applied with
    `replace=True`, which moves the path aside once it is equal to the module's, or
    `accept_diff` is True, or `ask` answers yes. A path git tracks (cause `tracked`) is
    never replaced. Any other refused step is returned and nothing is adopted. When the
    placement is made but the hand-over fails, the placement is undone: the `remove` step
    for that target out of `plan(module, [])`, applied alone. If that fails too, the line
    names the target. `on_moved` is told of a path moved aside, as `moxi.place.apply` tells
    it; the undo tells it nothing, since it removes what was placed a moment ago."""
    from moxi import place

    step = place.plan(module, [item])[0]
    forced = replace and step.action == "refuse" and step.cause == "occupant"
    if step.action != "add" and not forced:
        return Seeded(step=step)
    target = str(step.target)
    with deferred_signals():
        done = place.apply([step], replace=forced, accept_diff=accept_diff, ask=ask,
                           say=say, on_moved=on_moved)
        if not any(str(p.path) == target for p in done):
            return Seeded(line=f"could not place {item.name} at {target}")
        try:
            handed = place.adopt(module, OWNER, done, seeded=True, say=say)
        except Exception as exc:  # noqa: BLE001 - any failure leaves the module's placement
            handed, why = [], f"{type(exc).__name__}: {exc}"
        else:
            why = "the hand-over was refused"
        mine = next((p for p in handed if str(p.path) == target), None)
        if mine is not None:
            return Seeded(placed=mine)
        return Seeded(line=_undo(module, target, why, say))


def _undo(module: str, target: str, why: str, say) -> str:
    from moxi import place

    try:
        steps = [s for s in place.plan(module, [])
                 if s.action == "remove" and str(s.target) == target]
        if steps:
            place.apply(steps, say=say)
        left = any(str(p.path) == target for p in place.status(module))
    except Exception as exc:  # noqa: BLE001
        left, why = True, f"{why}; the undo failed: {exc}"
    if left:
        return (f"placed {target} as {module} but could not hand it to loadout ({why}), "
                f"and it is still placed there; remove it, or run install again")
    return f"could not hand {target} to loadout ({why}); the placement was undone"


@contextmanager
def deferred_signals():
    """Hold `SIGINT` and `SIGTERM` for the span: one that comes in is delivered when the
    span ends. Off the main thread, where handlers can't be set, the span holds nothing."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    wanted = [signal.SIGINT] + ([signal.SIGTERM] if hasattr(signal, "SIGTERM") else [])
    old = {}
    got: list[int] = []
    for signum in wanted:
        handler = signal.getsignal(signum)
        if handler in (signal.SIG_IGN, None):
            continue
        old[signum] = handler
        signal.signal(signum, lambda n, _frame: got.append(n))
    try:
        yield
    finally:
        for signum, handler in old.items():
            signal.signal(signum, handler)
        if got:
            signal.raise_signal(got[0])


__all__ = ["OWNER", "Taken", "Seeded", "take", "at_harness_dir", "place_seeded",
           "deferred_signals"]
