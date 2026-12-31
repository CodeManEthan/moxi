"""services' interface 1, the module other Moxi modules reach (`moxi_services.api`).

A caller that has services as an optional module reaches this module only through
`moxi.modules.load("services", interface=1).api`. A services without it has no read API:
the caller treats it as too old and says to update it.

* `service(name)`: one of the user's own services, the ones `moxi services add` wrote or
  adopted, as a `Service`; None when there is none of that name, when its removal has
  started and not finished, and for a name that is a package's own unit. A package's
  daemons and timers are never given here: they go with their package. It reads the
  store alone, takes no lock and starts nothing; an adopted service's command is read
  from its definition through the supervisor's read-only verbs. Raises `ServicesError`
  (`reason`, `fix`) when the store can't be read: `Unreadable`, `TooNew` or `Busy`.
* `Service`: `id` (`services/<name>`), `kind` (`daemon`, `timer` or `triggered`), `is_on`
  (what the person last chose: it starts at login, or its schedule runs), `is_here` (added
  on this system), `is_adopted` (a unit the user had before, adopted, rather than one
  services wrote), `created` (when it was added, UTC, `YYYY-MM-DDTHH:MM:SSZ`; a new service
  under an old name has another) and `runs`.
* `Runs`: what services shows a person for a service, each value on one line with its
  line breaks and control characters written as escapes: `command`, the command as a
  shell would read it (`?` when an adopted unit's definition can't be read), and `cwd`,
  the folder it runs in, or None when it names none.
* `REMOVALS`: the extension group `moxi.services.removals`, for a package that must act
  before one of the user's services goes. It declares one entry, named after itself,
  whose target is a module with `on_remove(service_id)`:

      [project.entry-points."moxi.services.removals"]
      mypackage = "moxi_mypackage.services_removal"

  Every removal of one of the user's services calls it with the service's id,
  `services/<name>`: `moxi services remove`, a remove on the services page and the
  removals an uninstall of services makes, of every form (written, adopted, of another
  system, on a computer with no supervisor). It is called:

  - after the service is marked as being removed, so `service()` gives None for it
    already and no service of that name can be added, and before its unit and its row go;
  - with no lock held, neither the core lock nor one of services' own, so the listener
    may take its own locks and the core lock;
  - in the entries' name order, every one of them, even after one failed.

  A listener that has nothing to do does nothing and returns, so calling it twice is
  safe: a removal that was stopped half way is finished by running it again, and that
  calls every listener again. To stop the removal a listener raises; the exception's
  `reason` and `fix` attributes, when it has them, else its text, are what the refusal
  says (exit 3). An entry that can't be loaded, or whose target has no `on_remove`, stops
  it too. A stopped removal takes off the mark it set and puts the service's unit back,
  so the service is left as it was; a mark an earlier run left stays, and the service
  still reads as "remove not finished" until a removal finishes.
* `ServicesError`, `Unreadable`, `TooNew`, `Busy`: what `service()` raises, each with
  `reason` and `fix`.
"""

from __future__ import annotations

from typing import NamedTuple

from moxi import units

from . import approvals, rows, store
from .errors import Busy, ServicesError, TooNew, Unreadable
from .rows import MODULE, UserRow


#: The extension group a package declares its removal listener in.
REMOVALS = "moxi.services.removals"


class Runs(NamedTuple):
    """What a service runs, as services shows it to a person: `command` and `cwd`
    (the folder it runs in, None when it names none), each on one line and escaped."""

    command: str
    cwd: str | None


class Service(NamedTuple):
    """One of the user's services, as `service()` gives it."""

    id: str  # noqa: A003 -- the row's id, the name every caller of services uses
    kind: str
    is_on: bool
    is_here: bool
    is_adopted: bool
    created: str
    runs: Runs


def service(name: str) -> Service | None:
    """The user's service `name` (`web`, or its id `services/web`), or None when there is
    none, it is being removed, or the name is a package's own unit."""
    if not isinstance(name, str):
        return None
    if "/" in name:
        module, _, name = name.partition("/")
        if module != MODULE:
            return None
    if not name or name in rows.own_units():
        return None
    row = store.get(name)
    if row is None or row.removing:
        return None
    return _service(row)


def _service(row: UserRow) -> Service:
    return Service(id=row.id, kind=row.kind, is_on=bool(row.enabled), is_here=row.here,
                   is_adopted=row.form == "adopted", created=row.created,
                   runs=_runs(row))


def _runs(row: UserRow) -> Runs:
    if row.form != "adopted":
        cwd = approvals.escape(row.cwd) if row.cwd else None
        return Runs(approvals.escape(approvals._join(row.argv or ())), cwd)
    if not row.here or not row.unit:
        return Runs("?", None)
    try:
        found = units.definition(row.unit)
    except Exception:  # noqa: BLE001 - a definition that can't be read shows as ?
        return Runs("?", None)
    if found.digest is None:
        return Runs("?", None)
    parts = approvals._parts(found)
    command = "; ".join(parts.runs) if parts.runs else "?"
    cwd = parts.dirs[0] if parts.dirs else None
    return Runs(approvals.escape(command),
                None if cwd is None else approvals.escape(cwd))


__all__ = [
    # keep-sorted start
    "Busy",
    "REMOVALS",
    "Runs",
    "Service",
    "ServicesError",
    "TooNew",
    "Unreadable",
    "service",
    # keep-sorted end
]
