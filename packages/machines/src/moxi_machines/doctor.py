"""machines' doctor checks: `rows()`, which the announcement's `DOCTOR` names.

No row reaches a machine or writes anything; `moxi machines check` asks the machines.

- record: `ok` naming how many machines the record holds and their names; `off` with
  none. A record that can't be read gives no rows here: the core's settings row reports
  it, naming the key and the fix.
- ssh client: with a machine reached by ssh, `ok` when every such machine's ssh client,
  its first `ssh` word, is found here; `warn` naming the machines whose client is
  missing, with the remedy of `moxi machines check` (`probe.client_fix`) in words for
  this system: install the client, or point each machine at one that is here. `off` when
  no machine is reached by ssh.
- start line: with turns installed and a machine recorded, `ok` when turns' start plan
  holds machines. With turns interface 20, machines can also be off `start.order`:
  every session's start names the machines, and the list only sets the line's place.
  With older turns, `warn` with the command to add machines to the list. `warn` when
  the plan skips machines for another reason, in the plan's words, with
  `moxi install machines` as the command for a listener registration that doesn't load
  or holds no start row, and no remedy for any other reason. With turns installed but
  broken, `warn` with `moxi doctor turns` as the command. `off` without turns or without
  a machine.
- A check that raises gives its own row `fail`, with the error in the detail and no
  remedy.

Each `warn` and `fail` row opens with a sentence about this computer; the machines'
names stay in the detail.
"""

from __future__ import annotations

from collections.abc import Iterator

from moxi.doctor import Row

MODULE = "machines"
TURNS = "turns"
#: The turns interface that asks unlisted start rows.
UNLISTED_START_INTERFACE = 20
ADD = "moxi machines add NAME"
ON_LIST = ["moxi", "config", "set", "turns", "start.order", "--add", MODULE]
REINSTALL = ["moxi", "install", MODULE]
#: How this system's OpenSSH client is installed, as `probe.client_fix` begins.
INSTALL_WINDOWS = ("Install the OpenSSH Client optional feature (Settings, Optional "
                   "features)")
INSTALL_ELSEWHERE = "Install OpenSSH's client"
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
            yield Row(MODULE, name, "fail", f"the check failed: {exc}",
                      problem="This check of machines stopped with an error, so what it "
                      "looks at is not known")


def _names(machines) -> str:
    return ", ".join(m.name for m in machines)


def _record(machines) -> Row:
    if not machines:
        return Row(MODULE, "record", "off", f"no machines recorded: {ADD}")
    count = len(machines)
    return Row(MODULE, "record", "ok",
               f"{count} machine{'' if count == 1 else 's'}: {_names(machines)}")


def _client(machines) -> Row:
    from .probe import client_found

    by_ssh = [m for m in machines if m.by_ssh]
    if not by_ssh:
        return Row(MODULE, "ssh client", "off", "no machine is reached by ssh from here")
    missing = [m for m in by_ssh if not client_found(m)]
    if not missing:
        clients = sorted({m.ssh[0] for m in by_ssh})
        return Row(MODULE, "ssh client", "ok", "found here: " + ", ".join(clients))
    detail = "; ".join(f"{m.name}: {m.ssh[0]!r} isn't found here" for m in missing)
    return Row(MODULE, "ssh client", "warn", f"no ssh client for {detail}",
               problem=_client_problem(machines=len(missing),
                                       clients=len({m.ssh[0] for m in missing})),
               fix_words=_client_words(several=len(missing) > 1))


def _client_problem(*, machines: int, clients: int) -> str:
    """The `ssh client` row's sentence, by how many machines lack a client and how many
    clients they lack between them: several machines can share one missing `ssh`."""
    if clients != 1:
        return ("The ssh clients that some recorded machines are reached with are not "
                "found on this computer")
    if machines != 1:
        return ("The ssh client that some recorded machines are reached with is not found "
                "on this computer")
    return ("The ssh client that a recorded machine is reached with is not found on this "
            "computer")


def _client_words(*, several: bool) -> str:
    """What to do about ssh clients missing here, true on this system: `probe.client_fix`
    in words, with NAME for each machine the detail names."""
    import sys

    install = INSTALL_WINDOWS if sys.platform == "win32" else INSTALL_ELSEWHERE
    if several:
        return (f"{install}, or point each machine the detail names at a client that is "
                "here with moxi machines set NAME --ssh PATH")
    return (f"{install}, or point the machine the detail names at a client that is here "
            "with moxi machines set NAME --ssh PATH")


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
                   problem="Turns cannot be loaded, so no session's start names your "
                   "machines",
                   fix_words="See what is wrong with turns",
                   fix_command=["moxi", "doctor", TURNS])
    plan = turns.api.start_plan(PLAN_HARNESS)
    if any(e.name == MODULE for e in plan.entries):
        return Row(MODULE, "start line", "ok", SEEN)
    said = [why for name, why in plan.skipped if name == MODULE]
    skipped = [why for why in said if NOT_LISTED not in why]
    if skipped:
        why = "; ".join(skipped)
        detail = f"turns skips {MODULE} ({why}), so no session's start names your machines"
        if any(known in why for known in MENDED_BY_INSTALL):
            return Row(MODULE, "start line", "warn", detail,
                       problem="Turns finds no start line of machines, so no "
                       "session's start names your machines",
                       fix_words="Install machines again, which registers its start line "
                       "with turns again",
                       fix_command=REINSTALL)
        return Row(MODULE, "start line", "warn", detail,
                   problem="Turns skips machines at the start, so no session's start "
                   "names your machines")
    if UNLISTED_START_INTERFACE not in turns.interfaces:
        return Row(MODULE, "start line", "warn",
                   f"{MODULE} is not on turns' start.order, so no session sees your "
                   "machines",
                   problem="Machines is not on turns' start list, so no session's start "
                   "names your machines",
                   fix_words="Add machines to turns' start list",
                   fix_command=ON_LIST)
    if said:
        return Row(MODULE, "start line", "ok",
                   f"{SEEN}; {MODULE} is not on turns' start.order, which only sets the "
                   "line's place")
    return Row(MODULE, "start line", "ok", SEEN)

__all__ = ["MODULE", "rows"]
