"""tunnel's removal listener in services' group `moxi.services.removals`: before one of the
user's services goes, the address of its own server, `services/<name>`, goes first.

services calls `on_remove(service_id)` after it has marked the service as being removed
and before its unit and its row go, with no lock held, in a child process of its own with
60 seconds for the import and the call together, which it may end at any point.

- With no entry for the service it does nothing, and reads nothing but tunnel's record.
- Else it takes the core lock and `tunnel.lock`, in that order, so an add that crossed the
  removal has either written its entry, which is found here, or finds the service gone
  and refuses. It then takes the entry off as an uninstall takes a module's
  (`moxi_tunnel.uninstall`): committed `removing`, the live config removed while it still
  matches the record, then dropped. An entry left half done by a call that was ended is
  finished here at the next call: one `removing` with its config still live is removed,
  one whose config is gone is dropped.
- When the address can't be taken off (tailscale can't be read, its live config no longer
  matches what Moxi applied, the record can't be read or written, the lock stays held), it
  raises `Kept`, whose `reason` and `fix` services gives in its refusal, and the service stays.
"""

from __future__ import annotations

from moxi import files

from . import acts, changes, locks, own, record
from . import tailscale as ts_
from . import uninstall
from .errors import Refused, TunnelError

#: How long the listener waits for each of the core lock and `tunnel.lock`, in seconds:
#: well inside the 60 services gives a call.
WAIT_S = 20.0


class Kept(Refused):
    """The address of a service that is being removed could not be taken off."""


def _kept(key: str, why: str, hand: str | None = None, *, fix: str | None = None) -> Kept:
    name = own.name_of(key)
    fix = fix or f"moxi tunnel remove {key}, then moxi services remove {name} again"
    if hand:
        fix += f"; or take it off by hand: {hand}, then moxi tunnel remove {key} --forget"
    return Kept(f"the address of {key} can't be taken off, so the service stays: {why}", fix)


def _unreadable(key: str, exc: OSError) -> Kept:
    """The refusal when tunnel's record can't be read or written: its fix names the file."""
    path = record.record_path()
    why = " ".join(str(exc.strerror or exc).split())
    return _kept(key, f"tunnel's record {path} can't be read or written: {why}",
                 fix=f"make {path} readable and writable by you (or free space on its disk), "
                     f"then moxi services remove {own.name_of(key)} again")


def on_remove(service_id: str) -> None:
    """Take the address of `service_id`'s own server off, or raise `Kept`."""
    key = service_id if own.is_own(service_id) else f"{own.PREFIX}{service_id}"
    try:
        rec = record.read()
    except TunnelError as exc:
        raise _kept(key, f"tunnel's record can't be read: {exc.reason}") from None
    except OSError as exc:
        raise _unreadable(key, exc) from None
    if key not in rec.entries:
        return
    before = None
    act = None
    try:
        with locks.held(core=True, timeout=WAIT_S):
            rec = record.read()
            if key not in rec.entries:
                return
            if rec.exists and not rec.writable:
                raise _kept(key, f"tunnel's record has format {rec.format!r}, which this "
                                 "version doesn't write")
            ts = ts_.Tailscale()
            plan = uninstall._plan(rec, [key], ts)
            if key in plan.left:
                why, hand = plan.left[key]
                raise _kept(key, why, hand.removeprefix("remove it by hand with: "))
            before = rec
            act = acts._Act(rec)
            done = uninstall._take_out(act, plan, ts, by="service removal")
            if key in done.left:
                why, hand = done.left[key]
                raise _kept(key, why, hand.removeprefix("remove it by hand with: "))
    except files.LockTimeout as exc:
        raise _kept(key, f"tunnel's lock is held by process {exc.holder}") from None
    except Kept:
        raise
    except TunnelError as exc:
        raise _kept(key, exc.reason) from None
    except OSError as exc:
        raise _unreadable(key, exc) from None
    finally:
        if act is not None and act.last is not None and before is not None:
            changes.notify(before, act.last)
    for line in done.lines:
        print(line)


__all__ = ["Kept", "WAIT_S", "on_remove"]
