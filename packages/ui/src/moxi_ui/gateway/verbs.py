"""`moxi ui gateway`: pair, devices, revoke, log, on, off.

Each verb works on files and runs other commands; none calls a route. The gateway's
listener has no token class, and the desktop's gateway routes need a browser session and
key, which a command doesn't hold.

- `pair` mints a pairing code in the ui's runtime directory, as the desktop does, and
  prints the URL; it works whether or not the shell runs, since a shell started later reads
  the same directory. It refuses first when this environment would put that directory
  somewhere a unit-started shell doesn't look.
- `devices` lists the device file; `revoke <id>` deletes one, and the running shell ends
  its sessions at its next tick.
- `log` prints the audit log's rows.
- `enable` checks what the gateway needs, sets `gateway.enabled`, starts the shell, waits for it
  to hold a TCP endpoint, and adds the tunnel entry when there is none. Turning the gateway on
  is for the person at their own terminal: from any other run it is refused, as `moxi config
  set` refuses it (exit 3), unless the gateway is on already.
- `disable` clears `gateway.enabled`, which ends every phone session within 2 s, and offers
  to remove the tunnel entry too.

Each of the two takes the person test (`moxi.terminal.person()`) once. For the person, the
tunnel entry is added or removed in this process, through tunnel's `add` and `remove`: its
warning lines show, then one question, and its failure is said as `moxi tunnel` says it,
with the same exit code. A run that isn't the person's runs `moxi tunnel add ui/gateway` or
`moxi tunnel remove ui/gateway` as a child, which a Moxi command above it never lets read
as the person's; the child's exit code is the command's.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from moxi import config as core_config
from moxi import exit as codes
from moxi import files, terminal, times
from moxi.paths import Layout, python

from .. import cli, config
from . import endpoint

__all__ = ["HOLD_WAIT", "cmd_devices", "cmd_log", "cmd_disable", "cmd_enable",
           "cmd_pair", "cmd_revoke", "dispatch"]

MODULE = "ui"
#: The gateway's switch, which is also the shell daemon's login switch.
SWITCH = "gateway.enabled"
#: Who the settings history names for a switch `enable` sets itself.
ENABLE = "moxi ui gateway enable"
#: Seconds `enable` waits for the shell to hold the TCP endpoint.
HOLD_WAIT = 5.0
POLL = 0.1
OFF_QUESTION = "Remove the tunnel entry too? The phone can't use the gateway while it is off."
OFF_PERSIST = ("While the entry stays, another program could answer the phone whenever Moxi "
               "isn't running.")
#: What `disable` says when the person keeps the entry.
OFF_KEPT = ("the tunnel entry stays; the shell keeps its endpoint and answers that the gateway "
            "is off")
#: tunnel's question before an add, asked here as `moxi tunnel add` asks it.
ADD_QUESTION = "Go ahead?"

Refused = cli.Refused


# --- the seams tests replace ------------------------------------------------------------


def _run(argv: Sequence[str]) -> int:
    """Run a command in this terminal, its output and questions shown as they come."""
    return subprocess.run(list(argv), check=False).returncode


def _tty() -> bool:
    return sys.stdin is not None and sys.stdin.isatty()


def _ask(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


_sleep = time.sleep


def _moxi(*words: str) -> list[str]:
    return [str(python()), "-P", "-m", "moxi", *words]


def _layout() -> Layout:
    return Layout(MODULE)


def _tunnel_api() -> Any:
    """tunnel's API for an act in this process (`add` and `remove` are in its interface 1),
    or None when no tunnel offers it."""
    from moxi import modules

    found = modules.load("tunnel", interface=1)
    return found.api if found.state == modules.PRESENT else None


# --- reading ------------------------------------------------------------------------------


def _check_runtime(env: Mapping[str, str] | None) -> None:
    moved = endpoint.runtime_problem(env)
    if moved:
        raise Refused(moved)


def _address() -> Any:
    """The tunnel's address for `ui/gateway` (None for none). Refuses when the tunnel is
    missing or too old, or its record can't be read."""
    from .address import REFUSED
    from .doctor import raise_tunnel, tunnel_state
    from .listener import read_tunnel

    state, reason = tunnel_state()
    if state == "absent":
        raise Refused("tunnel isn't installed; run `moxi install ui --with tunnel`")
    if state == "old":
        raise Refused(f"the installed tunnel is too old for the gateway: {reason}. `moxi "
                      "install ui --with tunnel` leaves an installed tunnel as it is, so raise "
                      f"it with `{raise_tunnel()}`")
    read = read_tunnel()
    if read.address == REFUSED:
        raise Refused(f"the tunnel's record can't be read: {read.reason}; see "
                      "`moxi doctor tunnel`")
    return read.address


# --- pair, devices, revoke, log -------------------------------------------------------------


def cmd_pair(args: argparse.Namespace, say: Callable[[str], Any], *,
             env: Mapping[str, str] | None = None) -> int:
    from .pairing import NoAddress, mint

    _check_runtime(env)
    address = _address()
    try:
        url = mint(_layout().runtime_dir(env, create=True), address,
                   person=terminal.person())
    except NoAddress as exc:
        raise Refused(str(exc)) from None
    say("Open this on the phone within 2 minutes, or scan the desktop's QR code:")
    say(url)
    return 0


def _when(stamp: Any) -> str:
    if not isinstance(stamp, (int, float)):
        return "?"
    return times.moment(stamp)


def cmd_devices(args: argparse.Namespace, say: Callable[[str], Any]) -> int:
    from .desk import device_row
    from .devices import Devices

    found = [device_row(d) for d in Devices.of(_layout().state_dir()).all()]
    if not found:
        say("no paired devices")
        return 0
    for row in found:
        marks = [] if row["passkey"] else ["no passkey"]
        if row["stale"]:
            marks.append("stale: pair again")
        tail = f" ({', '.join(marks)})" if marks else ""
        say(f"{row['id']}  {row['name']}  paired {_when(row['created'])}, last used "
            f"{_when(row['used'])}, at {row['host']} by {row['provider']}{tail}")
    return 0


def cmd_revoke(args: argparse.Namespace, say: Callable[[str], Any]) -> int:
    from .audit import Audit
    from .devices import Devices

    state_dir = _layout().state_dir()
    if not Devices.of(state_dir).revoke(args.id):
        raise Refused(f"no paired device {args.id}; `moxi ui gateway devices` lists them")
    audit = Audit(state_dir)
    try:
        audit("revoke", {"device": args.id})
    finally:
        audit.close()
    say(f"revoked {args.id}; a running shell ends its sessions within 2 s")
    return 0


def cmd_log(args: argparse.Namespace, say: Callable[[str], Any]) -> int:
    from .audit import detail, read_rows

    if args.days < 1:
        raise Refused("--days takes a whole number of days, 1 or more")
    for row in read_rows(_layout().state_dir(), days=args.days):
        if args.json:
            say(json.dumps(row, sort_keys=True))
            continue
        say(f"{times.moment(row.get('at', '?'), show_seconds=True)} "
            f"{row.get('kind', '?')} {detail(row)}".rstrip())
    return 0


# --- on, off --------------------------------------------------------------------------------


def _set_switch(say: Callable[[str], Any], *, enabled: bool, person: bool) -> None:
    """Set or unset the gateway's switch.

    `moxi config set` refuses to turn a daemon's switch on from a run that isn't the
    person's own, and one started here never is: its walk finds this command above it. So
    the command takes the person test, and a run that passes sets the switch in this process,
    through `moxi.config.set_value`. Any other run goes through `moxi config set`, which
    refuses it in the core's own words, or passes when the switch is on already."""
    if enabled and person:
        applied = core_config.set_value(MODULE, SWITCH, value=True, by=ENABLE)
        say(f"{MODULE}: {SWITCH} set (by {ENABLE})")
        if any(not one.ok for one in applied):
            raise Refused(f"{SWITCH} is set, and applying the shell's unit failed")
        return
    words = ("set", "--", MODULE, SWITCH, "true") if enabled else ("unset", "--", MODULE, SWITCH)
    code = _run(_moxi("config", *words))
    if enabled and code == codes.REFUSED:
        raise Refused(f"{SWITCH} was not changed; the operator turns the gateway on with "
                      f"`{ENABLE}` at their own terminal", code)
    if code != 0:
        raise Refused(f"`moxi config {' '.join(w for w in words if w != '--')}` failed")


def _start_shell(say: Callable[[str], Any]) -> None:
    """Start the shell when none runs. A socket that holds the shell's port starts it only
    at a connection, so the shell's unit is started outright."""
    info = cli.ensure_shell(config.port(), say=say)
    if info is not None:
        return
    try:
        acted = cli._units_start()
    except Exception as exc:  # noqa: BLE001 - said, and the wait below decides
        say(f"the shell's unit did not start: {exc}")
    else:
        for line in (line for a in acted for line in a.lines):
            say(line)
    if cli._wait_up(cli.UP_WAIT) is None:
        raise cli._failed_to_start(f"the shell did not answer within {cli.UP_WAIT:g} s")


def _wait_hold(runtime_dir: Any) -> int | None:
    deadline = time.monotonic() + HOLD_WAIT
    while True:
        port = endpoint.hold_port(runtime_dir)
        if port is not None or time.monotonic() >= deadline:
            return port
        _sleep(POLL)


class _Kept(Exception):
    """The person answered no to `disable`'s question: tunnel's act stops before it
    changes anything."""


def _asking(say: Callable[[str], Any], question: str, *,
            keep: bool = False) -> Callable[[list[str]], bool]:
    """The `confirm` tunnel's act calls: it says tunnel's lines, then asks `question` once.
    With `keep`, a no raises `_Kept` rather than letting tunnel refuse."""
    def confirm(lines: list[str]) -> bool:
        for line in lines:
            say(line)
        if _ask(question):
            return True
        if keep:
            raise _Kept
        return False

    return confirm


def _act_here(verb: str, act: Callable[[], Any], api: Any) -> tuple[int, Any]:
    """Run tunnel's `act` in this process: (0, what it gave), or the exit code `moxi tunnel
    VERB` gives for its failure, said in its words, and None. A failure that isn't
    tunnel's or the core's lock is raised."""
    from moxi.config import ConfigError

    try:
        return codes.OK, act()
    except files.LockTimeout as exc:
        reason, fix, code = str(exc), "try again once it is done", exc.exit_code
    except ConfigError as exc:
        reason, fix, code = str(exc), exc.fix, exc.exit_code
    except Exception as exc:
        if type(exc).__module__.partition(".")[0] != api.__name__.partition(".")[0]:
            raise
        reason, fix, code = exc.reason, exc.fix, exc.exit_code
    print(f"moxi tunnel {verb}: {reason}", file=sys.stderr)
    if fix:
        print(f"  fix: {fix}", file=sys.stderr)
    return code, None


def _add_entry(say: Callable[[str], Any], *, person: bool) -> int:
    """Add the `ui/gateway` entry: in this process for the person, else by the child."""
    say("adding the tunnel entry ui/gateway:")
    api = _tunnel_api() if person else None
    if api is None:
        return _run(_moxi("tunnel", "add", "ui/gateway"))
    code, address = _act_here(
        "add", lambda: api.add(MODULE, "gateway", confirm=_asking(say, ADD_QUESTION)), api)
    if code == codes.OK:
        say(f"ui/gateway: {address.url} ({address.exposure})")
    return code


def _remove_entry(say: Callable[[str], Any], address: Any, question: str) -> int:
    """Remove the `ui/gateway` entry for the person, in this process, with one question: a
    no keeps it, as the question said."""
    api = _tunnel_api()
    if api is None:
        if _ask(question):
            return _run(_moxi("tunnel", "remove", "ui/gateway"))
        say(OFF_KEPT)
        return codes.OK
    confirm = _asking(say, question, keep=True)
    try:
        code, _ = _act_here(
            "remove", lambda: api.remove(MODULE, "gateway", confirm=confirm), api)
    except _Kept:
        say(OFF_KEPT)
        return codes.OK
    if code == codes.OK:
        say(f"ui/gateway: {address.url} is removed")
    return code


def _doctor_text() -> str:
    from .doctor import gateway_row, read_facts

    row = gateway_row(read_facts())
    return row.detail + (f"; {row.fix}" if row.fix else "")


def cmd_enable(args: argparse.Namespace, say: Callable[[str], Any], *,
           env: Mapping[str, str] | None = None) -> int:
    from .listener import extra_installed

    person = terminal.person()
    _check_runtime(env)
    if not extra_installed():
        raise Refused("the gateway extra isn't installed; run `moxi install ui --with gateway`")
    address = _address()
    kind = endpoint.resolve_kind(endpoint.system())
    if kind == "unix":
        try:
            endpoint.check_socket_path(endpoint.socket_path(_layout(), env))
        except endpoint.PathRefused as exc:
            raise Refused(str(exc)) from None
    _set_switch(say, enabled=True, person=person)
    _start_shell(say)
    if kind == "tcp" and _wait_hold(_layout().runtime_dir(env)) is None:
        raise Refused(f"the shell didn't take the gateway's port within {HOLD_WAIT:g} s: "
                      f"{_doctor_text()}")
    if address is None:
        return _add_entry(say, person=person)
    say(f"the gateway is on at {address.url}")
    return 0


def cmd_disable(args: argparse.Namespace, say: Callable[[str], Any]) -> int:
    from .address import REFUSED
    from .listener import read_tunnel

    person = terminal.person()
    _set_switch(say, enabled=False, person=person)
    say("the gateway is off; every phone session ends within 2 s")
    read = read_tunnel()
    address = read.address
    if address == REFUSED:
        say(f"the tunnel's record can't be read ({read.reason}), so a ui/gateway entry may "
            "remain; see `moxi doctor tunnel`. To remove it: moxi tunnel remove ui/gateway")
        return 0
    if address is None:
        return 0
    question = OFF_QUESTION
    if endpoint.resolve_kind(endpoint.system()) == "tcp" and getattr(address, "form",
                                                                      "http") == "http":
        question += f" {OFF_PERSIST}"
    if person:
        return _remove_entry(say, address, question)
    if _tty() and not _ask(question):
        say(OFF_KEPT)
        return 0
    say("removing the tunnel entry ui/gateway:")
    return _run(_moxi("tunnel", "remove", "ui/gateway"))


# --- dispatch ---------------------------------------------------------------------------


HANDLERS = {"pair": cmd_pair, "devices": cmd_devices, "revoke": cmd_revoke, "log": cmd_log,
            "enable": cmd_enable, "disable": cmd_disable}


def dispatch(args: argparse.Namespace, say: Callable[[str], Any]) -> int:
    return HANDLERS[args.gateway_verb](args, say)
