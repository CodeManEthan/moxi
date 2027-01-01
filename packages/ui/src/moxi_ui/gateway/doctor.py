"""The gateway's rows in `moxi doctor ui`: `gateway`, `gateway login` and `gateway audit`.

Each is read from files, settings and the tunnel's record, never by calling the shell, so a
doctor run wakes nothing. What the running shell decided comes from what it writes in its
runtime directory: `gateway.acts` (whether the phone's acts are mounted, and why not, and
the modules whose export the gateway refuses) and `gateway.hold` (the TCP port it holds); a
hold it couldn't take is the latest `held` row of its audit log.

`read_facts()` gathers everything once; the rows are pure functions of the `Facts`, so a
test states the facts it means.
"""

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from moxi.doctor import Row
from moxi.names import is_module_name
from moxi.paths import Layout
from moxi.terminal import pasted_line

from . import endpoint
from .address import REFUSED

__all__ = ["ACTS_LINES", "EXTRA", "Facts", "NEEDS", "audit_row", "gateway_extra_listed",
           "gateway_row", "login_row", "raise_tunnel", "read_facts", "rows", "tunnel_state"]

MODULE = "ui"
#: The extra the gateway needs, and how an `off` row names it when it is not installed.
EXTRA = "gateway"
NEEDS = f"{MODULE}[{EXTRA}]"
#: The phone's acts, as the doctor says them for each reason they aren't mounted.
ACTS_LINES = {
    "off": "the gateway is off",
    "record": "the tunnel's record can't be read",
    "tcp": "the gateway listens on a port another program could take while Moxi isn't "
           "running",
    "target": "the tunnel doesn't forward to this Moxi",
    "origin": "this address once served a tunnel entry that outlived Moxi",
    "gap": "the tunnel keeps forwarding for more than a second after Moxi stops",
    "persist": "the tunnel entry outlives Moxi",
    "tether": "the shell is tethering again",
}
_NOT_INSTALLED = ("missing", "nobackend")
_ENABLE = ["moxi", "ui", "gateway", "enable"]
_REPAIR = ["moxi", "tunnel", "repair"]


@dataclass
class Facts:
    """What the doctor read. `switch` is None when the setting can't be read; `address`
    is tunnel's `Address`, None, or `REFUSED`; `acts` is `gateway.acts` when its pid
    runs; `held` the current `held` row. `extra` is whether the gateway can import its
    extra's package; `extra_listed` is whether `moxi modules` lists the `gateway` extra
    installed, the one test an `off` row's `needs` follows."""

    system: str
    kind: str
    runtime_dir: str
    state_dir: str
    switch: bool | None = False
    port: int | None = None
    gateway_port: int | None = None
    moved: str | None = None
    extra: bool = False
    extra_listed: bool = False
    tunnel: str = "absent"
    tunnel_reason: str | None = None
    address: Any = None
    path_problem: str | None = None
    retired_problem: str | None = None
    shell_running: bool = False
    acts: dict[str, Any] | None = None
    hold: int | None = None
    held: dict[str, Any] | None = None
    devices: list[Any] = field(default_factory=list)
    devices_problem: str | None = None
    uid_found: bool = True
    starts: str | None = None
    unit: Any = None

    @property
    def endpoint(self) -> str:
        if self.kind == "unix":
            return f"the socket {endpoint.socket_path(Layout(MODULE))}"
        return f"127.0.0.1:{self.gateway_port}"


# --- reading ------------------------------------------------------------------------------


def gateway_extra_listed() -> bool:
    """Whether ui's `gateway` extra is installed by the test `moxi modules` lists it with:
    every requirement it adds is installed."""
    from moxi import cli, modules

    dist = modules.load(MODULE).distribution
    return bool(dist) and cli.extra_installed(dist, EXTRA)


def tunnel_state(load: Callable[..., Any] | None = None) -> tuple[str, str | None]:
    """`("absent", why)`, `("old", why)` or `("current", None)`: whether the installed
    tunnel offers interface 2."""
    from moxi import modules

    load = load or modules.load
    found = load("tunnel", interface=2)
    if found.state == modules.PRESENT and found.api is not None:
        return "current", None
    base = load("tunnel")
    if base.state == modules.ABSENT:
        return "absent", "tunnel isn't installed"
    return "old", found.reason or "the installed tunnel can't be loaded"


def raise_tunnel(prefix: str | None = None, which: Callable[[str], str | None] | None = None,
                 python: str | None = None) -> str:
    """The command that raises an installed tunnel to the `tunnel` extra's floor. `moxi
    install ui --with tunnel` counts the extra installed once any tunnel is, whatever its
    version, so it never raises one."""
    return pasted_line(_raise_tunnel_command(prefix, which, python))


def _raise_tunnel_command(prefix: str | None, which: Callable[[str], str | None] | None,
                          python: str | None) -> list[str]:
    import shutil

    from moxi import cli
    from moxi.paths import python as moxi_python

    wanted = next((cli.requirement_text(req) for req in cli.requirements("moxi-ui", "tunnel")),
                  "moxi-tunnel>=0.2,<0.3")
    prefix = sys.prefix if prefix is None else prefix
    if (Path(prefix) / "uv-receipt.toml").is_file():
        return ["uv", "tool", "upgrade", "moxi"]
    which = which or shutil.which
    python = python or str(moxi_python())
    if which("uv"):
        return ["uv", "pip", "install", "--python", python, wanted]
    return [python, "-P", "-m", "pip", "install", wanted]


def _at(text: Any) -> float | None:
    if not isinstance(text, str):
        return None
    for shape in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(text, shape).replace(tzinfo=UTC).timestamp()
        except ValueError:
            continue
    return None


def _running(pid: Any) -> bool:
    if not isinstance(pid, int) or isinstance(pid, bool):
        return False
    import psutil

    return psutil.pid_exists(pid)


def _shell() -> tuple[bool, float | None]:
    """Whether the shell runs, by its runtime file's pid, and when it started."""
    from moxi_ui.loopback.api import read_runtime

    info = read_runtime(MODULE)
    if info is None or not _running(info.pid):
        return False, None
    return True, _at(info.started_at)


def _unit(system: str) -> Any:
    """The shell's daemon unit row (the logon task's on Windows), or None."""
    from .. import cli

    for row in cli._units_status() or ():
        if getattr(row, "module", None) == MODULE and row.kind == "daemon":
            return row
    return None


def _starts() -> str | None:
    from moxi import modules, units

    found = modules.load(MODULE)
    if found.state != modules.PRESENT:
        return None
    return units.starts(found).get("shell")


def read_facts(*, env: Any = None) -> Facts:
    """Read what the rows need, from files and settings only."""
    from .. import config
    from .audit import last_held
    from .devices import Devices, Unread
    from .listener import extra_installed, read_tunnel
    from .mount import read_acts
    from .provider import checks, provider_uid
    from ..tunnel import read_retired, retired_path

    layout = Layout(MODULE)
    system = endpoint.system()
    facts = Facts(system=system, kind=endpoint.resolve_kind(system),
                  runtime_dir=str(layout.runtime_dir(env)),
                  state_dir=str(layout.state_dir(env)))
    try:
        settings = config.current()
        facts.switch = settings["gateway.enabled"] is True
        facts.port, facts.gateway_port = settings["port"], settings["gateway.port"]
    except Exception:  # noqa: BLE001 - the core's settings row reports a bad file
        facts.switch = None
    facts.moved = endpoint.runtime_problem(env)
    facts.extra = extra_installed()
    facts.extra_listed = gateway_extra_listed()
    facts.tunnel, facts.tunnel_reason = tunnel_state()
    if facts.tunnel != "absent":
        read = read_tunnel()
        facts.address = read.address
        if read.address == REFUSED:
            facts.tunnel_reason = read.reason
    if facts.kind == "unix":
        try:
            endpoint.check_socket_path(endpoint.socket_path(layout, env))
        except endpoint.PathRefused as exc:
            facts.path_problem = str(exc)
    try:
        read_retired(facts.state_dir)
    except (OSError, ValueError) as exc:
        facts.retired_problem = f"{retired_path(facts.state_dir)} can't be read ({exc})"
    facts.shell_running, started = _shell()
    acts = read_acts(facts.runtime_dir)
    facts.acts = acts if acts is not None and _running(acts.get("pid")) else None
    facts.hold = endpoint.hold_port(facts.runtime_dir)
    held = last_held(facts.state_dir)
    if (held is not None and facts.shell_running and started is not None
            and (_at(held.get("at")) or 0) >= started
            and (facts.kind != "tcp" or facts.hold is None)):
        facts.held = held
    try:
        facts.devices = Devices.of(facts.state_dir).all()
    except Unread as exc:
        facts.devices_problem = str(exc)
    address = facts.address
    if checks(system) and address is not None and address != REFUSED:
        facts.uid_found = provider_uid(address.provider) is not None
    if facts.switch:
        facts.starts = _starts()
        facts.unit = _unit(system)
    return facts


# --- the rows -----------------------------------------------------------------------------


def _acts_text(facts: Facts) -> str:
    if not facts.shell_running:
        return "off: Moxi isn't running"
    acts = facts.acts or {}
    if acts.get("acts") is True:
        return "on"
    reason = acts.get("reason")
    return f"off: {ACTS_LINES.get(reason, reason or 'the shell has not said why')}"


@dataclass(frozen=True)
class _Issue:
    detail: str
    problem: str
    fix_words: str | None = None
    fix_command: list[str] | None = None


def _origin_fix(address: Any) -> str:
    if address.provider == "cloudflare":
        return ("Route a new hostname to the tunnel, then run `moxi tunnel remove ui/gateway` and "
                "`moxi tunnel add ui/gateway --provider cloudflare --hostname <new>`")
    return ("Replace the gateway's tunnel entry by running moxi tunnel remove ui/gateway, "
            "then moxi ui gateway enable")


def _fail(facts: Facts) -> _Issue | None:
    """The first failure the gateway found."""
    address = facts.address
    live = address is not None and address != REFUSED
    if facts.moved:
        return _Issue(facts.moved,
                      "Your terminal and the browser service look for the gateway's files "
                      "in different folders",
                      "Unset the variables named in the detail so both use the same folder")
    if facts.switch and not facts.extra:
        return _Issue("the gateway extra isn't installed",
                      "The phone gateway is on, but its extra is missing",
                      "Install the UI extra that adds phone access",
                      ["moxi", "install", "ui", "--with", "gateway"])
    if facts.switch and facts.tunnel == "absent":
        return _Issue("tunnel isn't installed",
                      "The phone gateway is on, but the tunnel it needs is missing",
                      "Install the UI extra that adds the tunnel",
                      ["moxi", "install", "ui", "--with", "tunnel"])
    if facts.tunnel == "old":
        return _Issue(f"the installed tunnel is too old for the gateway: {facts.tunnel_reason}",
                      "The installed tunnel does not provide the support this gateway needs",
                      "Update the tunnel to a version the gateway can use",
                      _raise_tunnel_command(None, None, None))
    if facts.kind == "tcp" and facts.gateway_port is not None \
            and facts.gateway_port == facts.port:
        return _Issue(f"gateway.port is {facts.gateway_port}, the shell's own port",
                      "The phone gateway and browser shell are set to use the same port",
                      "Choose a different port for the phone gateway and set it with "
                      "moxi config set ui gateway.port <another port>")
    if facts.kind == "unix" and facts.path_problem:
        return _Issue(facts.path_problem, "The phone gateway cannot use its socket path",
                      "Correct the socket path or folder permissions as described in the detail")
    if facts.held is not None:
        if facts.kind == "tcp":
            removed = ("the tunnel entry was removed" if facts.held.get("removed", True)
                       else "there was no tunnel entry to remove")
            return _Issue(f"port {facts.gateway_port} was held by another program; {removed}",
                          "Another program was using the phone gateway's port",
                          "Free the port, then run moxi ui gateway enable")
        return _Issue(f"the gateway couldn't hold its socket ({facts.held.get('reason')}); the "
                      "tunnel entry was removed",
                      "The phone gateway could not listen on its socket",
                      "Try enabling the phone gateway again", _ENABLE)
    if facts.retired_problem:
        return _Issue(f"the gateway's copy of its retired origins, {facts.retired_problem}, so "
                      "tunnel refuses every ui/gateway add",
                      "The gateway's list of old addresses is unreadable, so it cannot add a new one",
                      "Move the unreadable copy aside, then run moxi ui gateway enable. "
                      "The tunnel's record refills the copy if that record still exists")
    if facts.switch and address is None:
        return _Issue("there is no ui/gateway tunnel entry",
                      "The phone gateway is on, but the tunnel has no entry for it",
                      "Enable the phone gateway to set up its tunnel entry", _ENABLE)
    if live and address.state != "on":
        return _Issue(f"the ui/gateway tunnel entry is {address.state}",
                      "The tunnel entry for the phone gateway is not active",
                      "Ask the tunnel to repair the gateway's entry", _REPAIR)
    reason = (facts.acts or {}).get("reason") if facts.shell_running else None
    if live and reason in ("target", "persist"):
        problem = ("Phone controls are off because the tunnel forwards to the wrong place"
                   if reason == "target" else
                   "Phone controls are off because the tunnel entry stays up when Moxi stops")
        return _Issue(f"the phone's acts are off: {ACTS_LINES[reason]}", problem,
                      "Ask the tunnel to repair the gateway's entry", _REPAIR)
    if live and not facts.uid_found:
        detail = "can't tell which user tailscaled runs as"
        if facts.system == "wsl":
            detail += ("; a Tailscale that runs in Windows, outside this VM, can't serve the "
                       "gateway")
        return _Issue(detail, "Moxi could not identify the account that runs Tailscale")
    if live and (facts.acts or {}).get("uid_found") is False:
        return _Issue("the running Moxi hasn't yet found which user tailscaled runs as, so the "
                      "phone is refused; it looks again every 2 s",
                      "Phone access is blocked while Moxi looks for the account that runs Tailscale")
    return None


def _refusals(facts: Facts) -> list[_Issue]:
    """A line for each module the running shell's gateway leaves out, naming the route."""
    found = (facts.acts or {}).get("refusals") if facts.shell_running else None
    if not isinstance(found, dict):
        return []
    return [_Issue(f"{name} gets no gateway mount: {why}",
                   "The phone gateway leaves out a module whose controls it cannot offer safely")
            for name, why in sorted(found.items())
            if isinstance(name, str) and is_module_name(name) and isinstance(why, str)]


def _warns(facts: Facts) -> list[_Issue]:
    """The gateway's own warnings, then a line for each module it leaves out."""
    return [*_own_warns(facts), *_refusals(facts)]


def _own_warns(facts: Facts) -> list[_Issue]:
    address = facts.address
    out: list[_Issue] = []
    if address == REFUSED:
        out.append(_Issue(f"the tunnel's record can't be read ({facts.tunnel_reason}); the phone's "
                          "acts are off",
                          "Phone controls are off because the tunnel's record could not be read",
                          "Run the tunnel's checks to find out why its record cannot be read",
                          ["moxi", "doctor", "tunnel"]))
        return out
    if address is None:
        return out
    if facts.switch is False:
        out.append(_Issue("gateway.enabled is off while the ui/gateway tunnel entry exists",
                          "The phone gateway is off, but the tunnel still has an entry for it",
                          "Remove the unused tunnel entry",
                          ["moxi", "tunnel", "remove", "ui/gateway"]))
    if address.exposure == "internet":
        out.append(_Issue("the address is reachable from the internet",
                          "The phone gateway's address is reachable from the internet"))
    if facts.devices_problem:
        out.append(_Issue(f"{facts.devices_problem}; no phone can pair or sign in until it "
                          "can",
                          "The phone gateway can't read its list of paired devices"))
    stale = [d for d in facts.devices if d.stale]
    if stale:
        out.append(_Issue(f"{len(stale)} paired device{'s' if len(stale) != 1 else ''} stale "
                          f"({', '.join(d.name for d in stale)}); pair again, or revoke",
                          "Some paired devices need to pair again to use the phone gateway",
                          "Pair those devices again, or remove their access with "
                          "moxi ui gateway revoke <id>"))
    reason = (facts.acts or {}).get("reason") if facts.shell_running else None
    if reason == "origin":
        out.append(_Issue(f"the phone's acts are off: {ACTS_LINES['origin']}",
                          "Phone controls are off because this address once outlasted Moxi",
                          _origin_fix(address)))
    elif reason == "tether":
        out.append(_Issue(f"the phone's acts are off: {ACTS_LINES['tether']}",
                          "Phone controls are off while the browser shell reconnects to the tunnel"))
    return out


def _needs(facts: Facts) -> str | None:
    """An `off` row's `needs`: `ui[gateway]` while the extra is not installed, so the row
    is an offer; with the extra, an `off` row is a switch that is off and needs nothing."""
    return None if facts.extra_listed else NEEDS


def gateway_row(facts: Facts) -> Row:
    """The `gateway` row."""
    address = facts.address
    if not facts.switch and address is None:
        return Row(MODULE, "gateway", "off",
                   "gateway.enabled is off and there is no ui/gateway tunnel entry",
                   needs=_needs(facts))
    failed = _fail(facts)
    if failed is not None:
        return Row(MODULE, "gateway", "fail", failed.detail, problem=failed.problem,
                   fix_words=failed.fix_words, fix_command=failed.fix_command)
    warns = _warns(facts)
    if address is not None and address != REFUSED:
        count = len(facts.devices)
        counted = ("the devices unknown" if facts.devices_problem
                   else f"{count} device{'s' if count != 1 else ''}")
        detail = (f"on at {address.url} (outside port {address.port}), endpoint "
                  f"{facts.endpoint}, {counted}, the phone's acts {_acts_text(facts)}")
    else:
        detail = f"endpoint {facts.endpoint}"
    if warns:
        words = ". ".join(issue.fix_words for issue in warns if issue.fix_words)
        # Only an unreadable record or an entry left over with the gateway off offers
        # a command. The record warning returns before the leftover entry is checked.
        command = next((issue.fix_command for issue in warns if issue.fix_command), None)
        return Row(MODULE, "gateway", "warn",
                   "; ".join([*(issue.detail for issue in warns), detail]),
                   problem=warns[0].problem, fix_words=words or None, fix_command=command)
    return Row(MODULE, "gateway", "ok", detail)


def login_row(facts: Facts) -> Row:
    """The `gateway login` row: whether the shell's unit starts at login while the
    gateway is on."""
    if not facts.switch:
        return Row(MODULE, "gateway login", "off", "the gateway is off", needs=_needs(facts))
    unit = facts.unit
    installed = unit is not None and unit.state not in _NOT_INSTALLED \
        and getattr(unit, "enabled", None) is not False
    if facts.system == "win32":
        if installed:
            return Row(MODULE, "gateway login", "ok", "the logon task starts the shell at "
                                                      "every logon")
    elif installed and facts.starts == "login":
        detail = "the shell starts at login"
        if facts.system == "darwin":
            detail += ", from the next login"
        return Row(MODULE, "gateway login", "ok", detail)
    if unit is None or (installed and facts.starts is None):
        problem = "Moxi could not confirm that the browser shell is set to start at login"
    elif facts.system == "win32":
        problem = "The phone gateway is on, but its Windows logon task will not start the shell"
    else:
        problem = "The phone gateway is on, but the browser shell is not set up to start at login"
    return Row(MODULE, "gateway login", "warn",
               "the gateway is on and the shell's unit doesn't start at login",
               problem=problem, fix_words="Install UI again to set up the shell to start at login",
               fix_command=["moxi", "install", "ui"])


def _bad(path: Path, want: int, uid: int) -> _Issue | None:
    try:
        st = path.stat()
    except OSError as exc:
        return _Issue(f"{path} can't be read: {exc.strerror}",
                      "Moxi could not check the permissions on part of the phone gateway's audit log",
                      "Restore access to the path shown in the detail and run the check again")
    if st.st_uid != uid:
        return _Issue(f"{path} isn't yours (uid {st.st_uid})",
                      "Part of the phone gateway's audit log belongs to another account",
                      "Restore your account's ownership of the path shown in the detail")
    if stat.S_IMODE(st.st_mode) & 0o077:
        return _Issue(f"{path} is mode {stat.S_IMODE(st.st_mode):o}, not {want:o}",
                      "The phone gateway's audit log has permissions that allow other accounts in",
                      "Make the listed path private and check the rest of the audit log's permissions",
                      ["chmod", f"{want:o}", str(path)])
    return None


def audit_row(facts: Facts, *, uid: int | None = None) -> Row:
    """The `gateway audit` row: the audit directory 0700 and its files 0600, this
    user's."""
    from .audit import audit_dir

    audit_files_dir = audit_dir(facts.state_dir)
    found = sorted(audit_files_dir.iterdir()) if audit_files_dir.is_dir() else []
    if not found and not audit_files_dir.is_dir():
        if not facts.switch:
            return Row(MODULE, "gateway audit", "off",
                       "the gateway is off and has no audit log", needs=_needs(facts))
        return Row(MODULE, "gateway audit", "ok", f"{audit_files_dir}: no rows written yet")
    if facts.system == "win32":
        return Row(MODULE, "gateway audit", "ok", f"{audit_files_dir}, {len(found)} files")
    uid = os.getuid() if uid is None else uid
    issue = _bad(audit_files_dir, 0o700, uid)
    if issue is None:
        issue = next((bad for bad in (_bad(f, 0o600, uid) for f in found if f.is_file()) if bad),
                     None)
    if issue is not None:
        return Row(MODULE, "gateway audit", "fail", issue.detail, problem=issue.problem,
                   fix_words=issue.fix_words, fix_command=issue.fix_command)
    return Row(MODULE, "gateway audit", "ok", f"{audit_files_dir}, {len(found)} files, private")


def rows(facts: Facts | None = None) -> Iterable[Row]:
    """The three rows, in order."""
    facts = facts or read_facts()
    return [gateway_row(facts), login_row(facts), audit_row(facts)]
