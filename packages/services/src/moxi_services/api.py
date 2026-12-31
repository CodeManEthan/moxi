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
  (`reason`, `fix`) when the store can't be read: `Unreadable`, `TooNew` or `Busy`. A
  store a first write has made and not yet set up raises `Unreadable` too, so that None
  always means there is no such service; only a store not made yet holds none. An
  adopted Linux timer whose key can't be read raises `Unreadable` as well.
* `Service`: `id` (`services/<name>`), `kind` (`daemon`, `timer` or `triggered`), `is_on`
  (what the person last chose: it starts at login, or its schedule runs; for an adopted
  Linux timer its key `adopted.<name>` in services' config, the switch services itself
  reads), `is_here` (added on this system), `is_adopted` (a unit the user had before,
  adopted, rather than one services wrote), `created` (when it was added, UTC,
  `YYYY-MM-DDTHH:MM:SS.ffffffZ`, or `YYYY-MM-DDTHH:MM:SSZ` for a service added by an
  older services; every service added gets a later one than any before it in the store,
  so a new service under an old name never has the old one's) and `runs`.
* `Runs`: what services shows a person for a service: display text, not input for a
  shell. Each value is on one line, its line breaks and control characters written as
  escapes. `command` is a written service's command as its arguments joined with a
  shell's quoting, or what the supervisor shows of an adopted one's: each command its
  definition holds, joined by `; ` (`?` when its definition can't be read or it was
  added on another system). `cwd` is the folder it runs in; for an adopted definition
  that names several, each, joined by `; `, and for a Windows task with more than one
  action, each action's folder in the commands' order, `-` for one that names none. None
  when it names no folder, and for an adopted service whose definition can't be read.
* `REMOVALS`: the extension group `moxi.services.removals`, for a package that must act
  before one of the user's services goes. It declares one entry, named after itself,
  whose target is a module with `on_remove(service_id)`:

      [project.entry-points."moxi.services.removals"]
      mypackage = "moxi_mypackage.services_removal"

  Every removal of one of the user's services calls it with the service's id,
  `services/<name>`: `moxi services remove` and a remove on the services page, of every
  form (written, adopted, of another system, on a computer with no supervisor). It is
  called:

  - after the service is marked as being removed, so `service()` gives None for it
    already and no service of that name can be added, and before its unit and its row go;
  - with no lock held, neither the core lock nor one of services' own, so the listener
    may take its own locks and the core lock;
  - in a child process of its own, with 60 seconds for its import and its call
    together; past them the child and everything it started are ended;
  - in the entries' name order, every one of them, even after one failed.

  A listener that has nothing to do does nothing and returns, so calling it twice is
  safe: a removal that was stopped half way is finished by running it again, and that
  calls every listener again. What a call ended before it finished left half done is the
  listener's to finish or undo at its next call. To stop the removal a listener raises;
  the exception's `reason` and `fix` attributes, when it has them, else its text, are what
  the refusal says (exit 3). An entry that can't be loaded (`SystemExit` at its import
  too), whose target has no `on_remove`, or that doesn't answer in time stops it too, and
  so does a list of entries that can't be read whole; a broken entry's refusal names
  installing that package again, or uninstalling it first. A stopped removal takes off
  the mark it set, and the service is left as it was: its unit stayed in place while it
  was marked. While something of a call may still run the mark stays, and the refusal
  says so. A mark an earlier run left stays too, and the service still reads as "remove
  not finished" until a removal finishes. Two removals of one service never run at once:
  the second is refused.

  An uninstall of services calls no listener. While a package declares an entry here,
  services' uninstall refuses as long as any of the user's services is on its list,
  naming `moxi services remove NAME` for each.
* `ServicesError`, `Unreadable`, `TooNew`, `Busy`: what `service()` raises, each with
  `reason` and `fix`.
"""

from __future__ import annotations

from typing import NamedTuple

from moxi import units

from . import approvals, removals, rows, state, store
from .errors import Busy, ServicesError, TooNew, Unreadable
from .rows import MODULE, UserRow


#: The extension group a package declares its removal listener in.
REMOVALS = removals.GROUP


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
    row = store.get(name, strict=True)
    if row is None or row.removing:
        return None
    return _service(row)


def _service(row: UserRow) -> Service:
    on = state.flag(row)
    if on is None:
        raise Unreadable(f"whether {row.id} is on can't be read: its key "
                         f"{state.key(row.name)} in services' config doesn't read",
                         "moxi doctor services", None)
    return Service(id=row.id, kind=row.kind, is_on=bool(on), is_here=row.here,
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
    if len(parts.action_dirs) > 1 and any(parts.action_dirs):
        cwd = "; ".join(d or "-" for d in parts.action_dirs)
    else:
        cwd = "; ".join(parts.dirs) if parts.dirs else None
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
