"""An agent's own web server: the target `services/<name>`, named by the service the agent
registered with `moxi services add`, and its port given with `--loopback-port`.

tunnel reaches services only through `moxi.modules.load("services", interface=1)`, an
optional module: with none, or one too old to have its read API, everything else in
tunnel works and only an add of `services/...` is refused.

A recorded `services/<name>` entry is its own declaration (`declared`): its target is the
port in the record, its reach is own devices, and it keeps `service_created`, the time its
service was added, so that a yes for one service never serves a later one of that name.

The checks of an add, in their order, each a refusal (exit 3) with its next step and
nothing asked when it fails:

1. services is installed and new enough to answer, and the service is a program that
   stays on (a daemon), added on this system, and not being removed (`service`);
2. the port isn't taken in Moxi: no declared target's setting names it, recorded or not,
   and no other recorded target forwards to it (`port_taken`);
3. Tailscale is ready, the first step missing named as the person's to do (`not_ready`);
4. something answers on 127.0.0.1:PORT (`moxi_tunnel.probe.answers`);
5. the server listens on this computer alone (`moxi_tunnel.probe.elsewhere`), a check
   that passes only once it was completed on every address of the computer;
6. the server accepts the name it would be opened under (`moxi_tunnel.probe.name_refused`).

Checks 4 to 6 talk to the server. They run once in each run of the add, before the
question and with no lock held (`probe_server`), and hold for its one outside port and
Host: a plan that changes under the locks is refused with "run it again".
"""

from __future__ import annotations

from . import declare, probe
from .errors import Refused, UsageError
from .record import Entry, Record

#: The module whose services are an agent's own servers, and its read API's interface.
SERVICES, SERVICES_INTERFACE = "services", 1
#: The start of every own server's target name.
PREFIX = f"{SERVICES}/"
#: The reach of every own server's address.
REACH = "own-devices"
#: The refusal of `--provider cloudflare` for an own server.
NO_INTERNET = "an address on the open internet for your own server isn't possible yet"
#: Why there is no services to read: none installed, or one too old to have its read API.
NOT_INSTALLED = "services isn't installed"
TOO_OLD = "the services installed is too old to say which services it has"
#: A kind of service that stays on.
DAEMON = "daemon"


def is_own(key: str | None) -> bool:
    """Whether `key` names an agent's own server, `services/<name>`."""
    return isinstance(key, str) and key.startswith(PREFIX)


def name_of(key: str) -> str:
    return key.removeprefix(PREFIX)


def target_key(text: str) -> str:
    """The target `services/<name>` as given, or `UsageError` for one with no name."""
    name = name_of(text)
    if not name or "/" in name or any(ch.isspace() for ch in name):
        raise UsageError(f"{text!r} is not services/NAME",
                         "give the name of a service of yours: moxi services list")
    return text


def services_api():
    """services' read API at `SERVICES_INTERFACE`, else None and why: none installed, or an
    older one, is a normal case. `why` starts with `TOO_OLD` for an older one."""
    from moxi import modules
    from moxi.paths import UnfencedTest

    try:
        found = modules.load(SERVICES, interface=SERVICES_INTERFACE)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- services that can't load is a refusal
        return None, f"services can't be loaded ({' '.join(str(exc).split())})"
    if found is None or found.state == modules.ABSENT:
        return None, NOT_INSTALLED
    if found.ok and callable(getattr(found.api, "service", None)):
        return found.api, None
    if found.ok or "offers interfaces" in (found.reason or ""):
        return None, TOO_OLD
    return None, f"services can't be loaded ({found.reason})"


def read_service(key: str):
    """The service `key` names as services gives it, or None when it has none. Raises
    `Refused` when services is missing, too old or can't be read."""
    api, why = services_api()
    if api is None:
        fix = {TOO_OLD: "upgrade moxi-services",
               NOT_INSTALLED: f"moxi install {SERVICES}"}.get(why, "moxi doctor services")
        raise Refused(f"{key} can't be read: {why}", fix)
    try:
        return api.service(key)
    except Exception as exc:  # noqa: BLE001 -- services' own error names its fix
        reason = getattr(exc, "reason", None) or " ".join(str(exc).split())
        raise Refused(f"services can't say what {key} is: {reason}",
                      getattr(exc, "fix", None) or "moxi doctor services") from None


def service(key: str):
    """Check 1: the agent's service `key`, a daemon added on this system and not being
    removed, as services gives it."""
    name = name_of(key)
    found = read_service(key)
    if found is None:
        raise Refused(f"services has no service {name} (or its removal has not finished)",
                      f"add it with moxi services add {name} -- COMMAND, then start it")
    if found.kind != DAEMON:
        raise Refused(f"{key} is a {found.kind}, not a program that stays on",
                      "only a service that runs a web server can have an address")
    if not found.is_here:
        raise Refused(f"{key} was added on another system",
                      f"add it on this one with moxi services add {name} -- COMMAND")
    return found


def orphan(key: str, entry: Entry) -> tuple[str, str, str | None] | None:
    """How a recorded own server reads against services now: None while its service is
    there with the entry's `created` time; else `("orphan", why, fix)` when services isn't
    installed, is too old to say, has no such service or has one of another `created`
    time; or `("changed", why, fix)`, not checked, when services can't be read, and the
    entry is left as it is."""
    fix = f"moxi tunnel remove {key}"
    api, why = services_api()
    if api is None:
        if why == TOO_OLD:
            return ("orphan", f"services can't say whether {key} is still the one you said "
                              "yes to. Update it, or take the address off", fix)
        if why == NOT_INSTALLED:
            return "orphan", f"services isn't installed, so {key} is no service of yours", fix
        return "changed", f"not checked: {why}", "moxi doctor services"
    try:
        found = api.service(key)
    except Exception as exc:  # noqa: BLE001 -- services' own error names its fix
        reason = getattr(exc, "reason", None) or " ".join(str(exc).split())
        return ("changed", f"not checked: services can't be read: {reason}",
                getattr(exc, "fix", None) or "moxi doctor services")
    if found is None:
        return ("orphan", f"services has no service {name_of(key)}, or its removal has not "
                          "finished", fix)
    if entry.service_created is not None and found.created != entry.service_created:
        return ("orphan", f"{key} is another service than the one its address was made for, "
                          "added again under that name", fix)
    return None


def off_line(key: str) -> str:
    """The caller's line on a service that is off: printed beside the request, never in it."""
    return (f"It isn't turned on, so it won't come back after a restart. "
            f"moxi services enable {name_of(key)} asks for that.")


def port_taken(port: int, key: str, rec: Record, decls: declare.Declarations) -> Refused | None:
    """Check 2: a refusal when a declared target's setting names `port`, recorded or not,
    or another recorded target forwards to it."""
    for other, target in decls.targets.items():
        if other == key or target.port is not None:
            continue
        try:
            held = declare.loopback_port(target)
        except Refused:
            continue
        if held == port:
            return Refused(f"port {port} is {other}'s, whose setting {target.module} "
                           f"{target.port_setting} names it",
                           "have your server listen on another port")
    for other, entry in rec.entries.items():
        if other == key or entry.form != "http":
            continue
        if port in entry.targets:
            return Refused(f"port {port} is forwarded to by {other}",
                           "have your server listen on another port")
    return None


def not_ready(problems) -> Refused:
    """Check 3's refusal: the first step missing, the person's to do."""
    first = problems[0]
    return Refused(f"Tailscale is not ready: {first.reason}; that step is the person's to "
                   "do", first.fix)


def probe_server(key: str, port: int, *, host: str, outside: int,
                 tailscale_ips=(), serves_port: bool = False) -> None:
    """Checks 4 to 6, against the server itself; raises the first refusal."""
    name = name_of(key)
    if not probe.answers(port):
        raise Refused(f"nothing answers on 127.0.0.1:{port}",
                      f"start it with moxi services start {name}, or turn it on with moxi "
                      f"services enable {name}, which asks the person. It must listen on "
                      "127.0.0.1")
    other = probe.elsewhere(port, skip=tailscale_ips if serves_port else ())
    if other is not None:
        raise Refused(f"port {port} also answers on {other}, so other devices can open it "
                      "with no yes",
                      f"have {key} listen on 127.0.0.1 only, and restart it")
    refused = probe.name_refused(port, key, host, outside)
    if refused is not None:
        raise refused


def request_lines(key: str, found, url: str, port: int) -> list[str]:
    """The words the person is asked, section by section as they read them."""
    runs = getattr(found, "runs", None)
    command = getattr(runs, "command", None) or "?"
    cwd = getattr(runs, "cwd", None)
    return [f"Open the web server {key} on your own devices?",
            f"It runs: {command}" + (f", in {cwd}" if cwd else ""),
            f"Address: {url} (to 127.0.0.1:{port} on this computer)",
            "Moxi adds no sign-in. Every device your Tailscale network lets reach this "
            "computer can open it and use whatever the server offers, until it is taken "
            f"off: moxi tunnel remove {key}"]


def new_port_lines(key: str, found, url: str, old: int | str, new: int) -> list[str]:
    """The words the person is asked for a new port of an own server that is on."""
    words = request_lines(key, found, url, new)
    return [f"Send the address of {key} to another port? A yes keeps {url} and sends it to "
            f"127.0.0.1:{new} in place of 127.0.0.1:{old}.", *words[1:]]


def target(key: str, port: int) -> declare.Target:
    """The declaration an own server's entry is: its port, own devices."""
    return declare.Target(module=SERVICES, name=name_of(key), reach=REACH, port_setting="",
                          doc="", distribution="", port=port)


def declared(rec: Record, decls: declare.Declarations) -> declare.Declarations:
    """`decls` with every recorded `services/<name>` entry as its own declaration: its
    port is the record's, the new one while an add moves it (`next_target`)."""
    own = {key: target(key, entry.next_target or entry.target)
           for key, entry in rec.entries.items()
           if is_own(key) and entry.known and entry.form == "http"
           and key not in decls.targets}
    if not own:
        return decls
    return declare.Declarations(targets=dict(sorted({**decls.targets, **own}.items())),
                                bad=decls.bad)


def stamped(entry: Entry, created: str) -> Entry:
    """`entry` keeping its service's `created` time."""
    return entry.with_extra(service_created=created)


__all__ = ["DAEMON", "NOT_INSTALLED", "NO_INTERNET", "PREFIX", "REACH", "SERVICES",
           "SERVICES_INTERFACE", "TOO_OLD", "declared", "is_own", "name_of", "not_ready",
           "new_port_lines", "off_line", "orphan", "port_taken", "probe_server", "read_service",
           "request_lines", "service", "services_api", "stamped", "target", "target_key"]
