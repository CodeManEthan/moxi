"""machines' doctor checks: `rows()`, which the announcement's `DOCTOR` names.

No row reaches a machine or writes anything; `moxi machines check` asks the machines.

- record: `ok` naming how many machines the record holds and their names; `off` with
  none. A record that can't be read gives no rows here: the core's settings row reports
  it, naming the key and the fix.
- ssh client: with a machine reached by ssh, `ok` when every such machine's ssh client,
  its first `ssh` word, is found here; `warn` naming the machines whose client is
  missing, with the fix `moxi machines check` gives. `off` when no machine is reached by
  ssh.
- start line: with turns installed and a machine recorded, `ok` when turns' start plan
  holds machines. With turns interface 20, machines can also be off `start.order`:
  every session's start names the machines, and the list only sets the line's place.
  With older turns, `warn` with the command to add machines to the list. `warn` when
  the plan skips machines for another reason, in the plan's words, with
  `moxi install machines` as the fix for a listener registration that doesn't load or
  holds no start row. With turns installed but broken, `warn` naming
  `moxi doctor turns`. `off` without turns or without a machine.
"""

from __future__ import annotations

from collections.abc import Iterator

from moxi.doctor import Row

MODULE = "machines"
TURNS = "turns"
#: The turns interface that asks unlisted start rows.
UNLISTED_START_INTERFACE = 20
ADD = "moxi machines add NAME"
ON_LIST = f"moxi config set turns start.order --add {MODULE}"
REINSTALL = f"moxi install {MODULE}"
#: The harness whose start plan the row reads. turns keeps one start list for every
#: harness; only each entry's share differs between them.
PLAN_HARNESS = "claude"
#: turns' reason for a module with a start row that its list leaves out.
NOT_LISTED = "not on start.order"
#: turns' reasons that installing machines again mends: its listener registration.
MENDED_BY_INSTALL = ("its listener registration does not load", "registers no start row")
SEEN = "every session's start names your machines"


def rows() -> Iterator[Row]:
    """Every check's row."""
    from moxi.config import ConfigError

    from . import api

    try:
        found = api.machines()
    except ConfigError:
        # The core's settings row says what is wrong with the record.
        return
    checks = (("record", _record), ("ssh client", _client), ("start line", _start))
    for name, check in checks:
        try:
            yield check(found)
        except Exception as exc:  # noqa: BLE001 - one broken check never hides the rest
            yield Row(MODULE, name, "fail", f"the check failed: {exc}")


def _names(machines) -> str:
    return ", ".join(m.name for m in machines)


def _record(machines) -> Row:
    if not machines:
        return Row(MODULE, "record", "off", f"no machines recorded: {ADD}")
    count = len(machines)
    return Row(MODULE, "record", "ok",
               f"{count} machine{'' if count == 1 else 's'}: {_names(machines)}")


def _client(machines) -> Row:
    from .probe import client_found, client_fix

    by_ssh = [m for m in machines if m.by_ssh]
    if not by_ssh:
        return Row(MODULE, "ssh client", "off", "no machine is reached by ssh from here")
    missing = [m for m in by_ssh if not client_found(m)]
    if not missing:
        clients = sorted({m.ssh[0] for m in by_ssh})
        return Row(MODULE, "ssh client", "ok", "found here: " + ", ".join(clients))
    detail = "; ".join(f"{m.name}: {m.ssh[0]!r} isn't found here" for m in missing)
    return Row(MODULE, "ssh client", "warn", f"no ssh client for {detail}",
               client_fix(missing[0]) if len(missing) == 1 else
               "; ".join(client_fix(m) for m in missing))


def _start(machines) -> Row:
    from moxi import modules

    if not machines:
        return Row(MODULE, "start line", "off",
                   "no machines recorded, so the start line adds nothing")
    turns = modules.load(TURNS)
    if turns.state == modules.ABSENT:
        return Row(MODULE, "start line", "off",
                   "turns is not installed, so no session's start names your machines",
                   needs=TURNS)
    if turns.state != modules.PRESENT:
        why = turns.reason or f"turns is {turns.state}"
        return Row(MODULE, "start line", "warn",
                   f"turns is broken ({why}), so no session sees your machines",
                   "moxi doctor turns")
    plan = turns.api.start_plan(PLAN_HARNESS)
    if any(e.name == MODULE for e in plan.entries):
        return Row(MODULE, "start line", "ok", SEEN)
    said = [why for name, why in plan.skipped if name == MODULE]
    skipped = [why for why in said if NOT_LISTED not in why]
    if skipped:
        why = "; ".join(skipped)
        fix = REINSTALL if any(known in why for known in MENDED_BY_INSTALL) else None
        return Row(MODULE, "start line", "warn",
                   f"turns skips {MODULE} ({why}), so no session's start names your "
                   "machines", fix)
    if UNLISTED_START_INTERFACE not in turns.interfaces:
        return Row(MODULE, "start line", "warn",
                   f"{MODULE} is not on turns' start.order, so no session sees your "
                   "machines", ON_LIST)
    if said:
        return Row(MODULE, "start line", "ok",
                   f"{SEEN}; {MODULE} is not on turns' start.order, which only sets the "
                   "line's place")
    return Row(MODULE, "start line", "ok", SEEN)

__all__ = ["MODULE", "rows"]
