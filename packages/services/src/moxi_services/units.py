"""Written rows as run-time declarations: the one way a user's unit follows from the store.

services' announcement names `UNITS_FROM = "moxi_services.units:declared"`. The core
imports and calls `declared()` whenever it reads services' declarations (`plan`, the home
move, the settle step after an install or upgrade), and nothing else writes a user's
unit. So a written row's unit changes only by changing the row and planning again.

`declared()` returns one entry per written row, under `daemons` or `timers` by the row's
kind. A row marked as being removed keeps its entry, so an install while its removal
listeners run never takes its unit away; it loses it once its listeners have all said
yes, when `leaving()` records, under the core lock, that the removal's last step takes
its unit away. That record outlives the process: a removal stopped after it, before the
row went, leaves the row out of every later plan, so no install or upgrade writes its
unit again or starts it; `moxi services remove NAME` again finishes. An entry has:

    argv         the row's command (never `command`)
    cwd          the row's working directory, when it has one
    every, or at and days
                 a timer's schedule
    enabled      false while the row's flag is off; left out while it is on
    platforms    [the system the row was added on], so a row carried to another system
                 is skipped there
    stop         "group" (daemons): stopping a service ends everything it started
    upgrade      "keep" (daemons): upgrading services never restarts a user's daemon
    doc          the row's doc, when it has one

No entry has a `switch`: a written timer's gate runs without one, and its on and off are
the supervisor's own.

Beside the rows, `declared()` holds services' approval watch (`watch`) while any
approval, mark or message not yet heard is on record: a timer under the store's watch
name, running `moxi-services-approvals` every 15 minutes. It is services' own, never a
user's row. The health command, project, `launches_session` and a recorded stop
stay in the store.

It reads without creating the store. A missing store file is the one failure-free way to
read no rows at all; any read failure raises (busy past the wait, a store too new, one
that can't be read or is not set up yet). The core then leaves every written unit as it
is, so a read that failed never removes a unit. An empty answer always means no written
row is declared.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import moxi.files
import moxi.paths

from . import store
from .rows import MODULE, UserRow


def _gone_path(name: str) -> Path:
    """Where the removal of row `name` records that its last step takes the unit away."""
    return moxi.paths.Layout(MODULE).state_dir() / "removing" / f"{name}.unit-gone"


def _unit_going(row: UserRow) -> bool:
    """Whether a removal of this very row, told by its `created`, has begun taking its
    unit away."""
    try:
        return _gone_path(row.name).read_text(encoding="utf-8").strip() == row.created
    except OSError:
        return False


@contextmanager
def leaving(row: UserRow) -> Iterator[None]:
    """Leave marked row `row` out of `declared()` from here on: the removal's last step,
    which plans and applies its unit away under the core lock, so no other process plans
    meanwhile. The record stays while the row does, so a run stopped inside the block
    leaves the row out of every later plan; it goes with the row."""
    where = _gone_path(row.name)
    where.parent.mkdir(parents=True, exist_ok=True)
    moxi.files.atomic_write(where, f"{row.created}\n")  # noqa: MX7 -- a stored machine stamp, never shown
    try:
        yield
    finally:
        try:
            now = store.get(row.name)
        except Exception:  # noqa: BLE001 - an unread store keeps the record, which is safe
            now = row
        if now is None or now.created != row.created:
            where.unlink(missing_ok=True)


def entry(row: UserRow) -> dict[str, object]:
    """The run-time declaration of written row `row`."""
    out: dict[str, object] = {"argv": list(row.argv)}
    if row.cwd is not None:
        out["cwd"] = row.cwd
    if row.kind == "timer":
        if row.every is not None:
            out["every"] = row.every
        else:
            out["at"] = list(row.at)
            if row.days is not None:
                out["days"] = list(row.days)
    if not row.enabled:
        out["enabled"] = False
    out["platforms"] = [row.platform]
    if row.kind == "daemon":
        out["stop"] = "group"
        out["upgrade"] = "keep"
    if row.doc:
        out["doc"] = row.doc
    return out


def declared() -> dict[str, dict[str, dict[str, object]]]:
    """services' run-time declarations: `{"daemons": {...}, "timers": {...}}`, each key
    present only when it has entries, so `{}` when there are none. Raises when the
    store can't be read (see the module's docstring)."""
    from . import watch

    out: dict[str, dict[str, dict[str, object]]] = {}
    for row in store.read_rows(strict=True):
        if row.form != "written" or (row.removing and _unit_going(row)):
            continue
        out.setdefault(f"{row.kind}s", {})[row.name] = entry(row)
    for name, found in watch.declared().items():
        out.setdefault("timers", {})[name] = found
    return out


__all__ = ["declared", "entry", "leaving"]
