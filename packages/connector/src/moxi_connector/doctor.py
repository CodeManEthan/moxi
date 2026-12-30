"""The connector's doctor rows, `DOCTOR = "moxi_connector.doctor:rows"`, and the local
snapshot `moxi connector status` shows.

Every row reads local state only: the config file, tunnel's record, the control socket's
`status`, the call log's last check, and the grants file. None makes a network call.

The connector is optional and off by default, so while its switch is off its rows are
quiet: the switch row says `off`, and nothing else shows but the address row's warn. That
one needs a tunnel entry the user added, so an install that never set the connector up
can't raise it, and it names a real exposure: a public address forwarding to a port
nothing of this user holds.

| row | ok | warn | fail |
|---|---|---|---|
| switch | on | | |
| process | the control socket answers | | no answer while the switch is on |
| address | a URL from tunnel or `public_url` | tunnel's entry on while the switch is off | the switch on and no URL |
| port | a port chat apps are known to reach | any other port | |
| edge | Tailscale | Cloudflare or a typed URL, with the last check | |
| providers | each started, with its served tool count, and each tool `tools.withheld` lists | none loaded | a failed start, a refused entry, a clashing tool name |
| mint gate | a gate is loaded | | none loaded |
| grants | the count | a stale grant or key | |
| each provider's own | from its `status()` | | |
| startup | the section kinds it reads | not served (no section given), withheld, or a read running past 60 s | |
| a provider's section or tool `startup` | | a section refused, or a tool `startup` left out | |

A provider's rows come through the control socket, so they show only while the process
answers; the process row covers the rest.

Every `warn` and `fail` row opens with a plain sentence (`problem`) and gives its remedy as
words and, where one command runs as it stands, that command; `detail` keeps what the
check saw. A provider's own row says which module wrote it and sends the person to that
module's own checks. The process row tells apart nothing listening, no answer in time,
an answer that is no status and a socket that can't be used (`checks.SILENCES`).
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from moxi import times
from moxi.doctor import Row

from . import calllog, checks
from . import origin as origins
from . import settings as connector_settings

log = logging.getLogger("moxi.connector.doctor")

MODULE = "connector"
#: The tunnel target, as its verbs name it.
TARGET = "connector/mcp"

ADDRESS_FORWARDS = ("A public address forwards to a port nothing serves. Remove it with moxi "
                    f"tunnel remove {TARGET}.")
NO_ADDRESS = ("The switch is on and there is no public address, so the connector answers 503 "
              "to every request.")
EDGE_WARN = ("Your edge must let the apps' user agents through, Claude-User and Google's "
             "among them; quick tunnels can't. Run moxi connector check.")
NO_PROVIDER = "No module provides tools, so the connector serves none."
NO_GATE = ("No code can be minted: no installed module can tell an agent session from your "
           "terminal. comms provides that check.")
STALE = ("The connector's address changed. In the app, remove the connector and add it "
         "again with the new URL.")
STALE_KEY = ("The connector's address changed. Mint a new key with moxi connector key and "
             "give it to the app.")


@dataclass(frozen=True)
class Fault:
    """A `warn` or `fail` row's words: its sentence, what to do, and the one command that
    does it, when there is one (a list of words)."""

    problem: str
    words: str | None = None
    command: tuple[str, ...] | None = None


#: The address row's faults: a public address forwarding to the port while the switch is
#: off, and, while it is on, no address at all, an entry of tunnel's that gives none, or a
#: `public_url` that doesn't read.
FORWARDS = Fault(
    "A public address forwards to the connector's port, which nothing of yours holds while "
    "it is off",
    "Remove the address, so nothing on the internet reaches that port. Chat apps you "
    "connected can't reach the connector until you add an address again, or turn the "
    "connector on to serve this one",
    ("moxi", "tunnel", "remove", TARGET))
NO_ADDRESS_AT_ALL = Fault(
    "The connector is on but has no public address, so chat apps cannot reach it",
    "Add its address with tunnel, or set public_url in the connector's settings to an "
    "address you run yourself",
    ("moxi", "tunnel", "add", TARGET))
NO_ADDRESS_YET = Fault(
    "The tunnel entry for the connector gives no public address yet, so chat apps cannot "
    "reach it",
    "See tunnel's status, which names the entry's state and where it reaches",
    ("moxi", "tunnel", "status"))
BAD_PUBLIC_URL = Fault(
    "The connector's public_url setting is not an address it can serve, so chat apps cannot "
    "reach it",
    "Set public_url to an https address with a host name and no path, or remove it to use "
    "tunnel's address. The connector's settings show it",
    ("moxi", "config", "connector"))
#: The port row's fault.
PORT = Fault(
    "The connector's address uses a port chat apps are not known to reach",
    "Give the connector an address on a port the detail names, through tunnel or "
    "public_url in the connector's settings")
#: The words of each edge row, which warns off Tailscale whatever the last check said.
_EDGE_CHECK = ("moxi", "connector", "check")
EDGE_UNCHECKED = Fault(
    "The connector's address is behind an edge that may turn chat apps away, and no check "
    "has tried it",
    "Check the address from outside, as a chat app reaches it",
    _EDGE_CHECK)
EDGE_FAILED = Fault(
    "The last check of the connector's address failed, so chat apps may not get through",
    "Let the apps' user agents through your edge, Claude-User and Google's among them "
    "(a Cloudflare quick tunnel can't), then check the address again",
    _EDGE_CHECK)
EDGE_PASSED = Fault(
    "The connector's edge let the last check through, but is not one known to keep letting "
    "chat apps in",
    "Check the address again when an app says it can't reach the server, since an edge "
    "may change what it lets through",
    _EDGE_CHECK)
#: The grants row's faults: stale sign-ins, stale keys, or both.
STALE_SIGN_IN = Fault(
    "The connector's address changed, so a sign-in made at the old one is refused",
    "In each app that signed in before the change, remove the connector and add it again "
    "with the new address. That ends the old sign-in, which works only if the old address "
    "comes back")
STALE_KEY_ONLY = Fault(
    "The connector's address changed, so a key minted for the old one is refused",
    "Mint a new key with moxi connector key --identity NAME, putting the identity the old "
    "key acted as in place of NAME, and give it to the app in place of the old key")
STALE_BOTH = Fault(
    "The connector's address changed, so sign-ins and keys made for the old one are "
    "refused",
    "In each app that signed in before the change, remove the connector and add it again "
    "with the new address, which ends the old sign-in; for each key, mint a new one with "
    "moxi connector key --identity NAME, putting the old key's identity in place of NAME, "
    "and give it to the app")
#: The providers row's faults: none, none started yet, and several faults at once.
NO_PROVIDER_AT_ALL = Fault(
    "No installed module gives the connector tools, so it serves none",
    "Install a module that gives it tools, such as notes, memory or comms, if chat apps "
    "should have them")
NONE_STARTED = Fault(
    "The modules that give the connector tools have not started them, so it serves none",
    "Check again in a moment, since the door may still be starting them",
    ("moxi", "doctor", MODULE))
SEVERAL_PROVIDERS = Fault(
    "The tools of several modules are not served, for the reasons the detail names",
    "Take the detail's parts one by one: each names a module or a tool and why the "
    "connector does not serve it")
#: The mint gate row's fault.
GATE = Fault(
    "No code or key can be minted, because no running module can tell an agent session "
    "from your terminal",
    "Install comms with the connector, which gives that check. If comms is installed, the "
    "providers row says why its tools did not start",
    ("moxi", "install", "comms", "--with", MODULE))
#: The words of a restart of the door's server, which cuts the calls in hand.
_RESTART = checks.RESTART_WORDS


@dataclass
class Grants:
    """The grants as their file holds them: how many are live, how many of those are stale
    (`stale_keys` of them keys), and one mapping per grant for `status`."""

    count: int
    stale: int = 0
    rows: list[dict[str, Any]] = field(default_factory=list)
    stale_keys: int = 0


def grants_view(origin: origins.Origin | None = None) -> Grants | None:
    """The grants file, read for the grants row and `status`: the live grants, and how
    many of them are stale under `origin` (O as the process would read it now). None
    while there is no grants file, so a connector that never signed anyone in shows no
    grants row."""
    import time

    from . import grants

    store = grants.Store(days=int(connector_settings.load()["refresh_days"]))
    if not store.exists():
        return None
    rows = grants.listing(store.view(), resource=origin.resource if origin else None,
                          now=time.time(), days=store.days)
    live = [r for r in rows if r["state"] == "live"]
    stale = [r for r in live if r["stale"]]
    return Grants(len(live), len(stale), rows,
                  stale_keys=sum(1 for r in stale if r["kind"] == grants.KEY))


@dataclass
class Snapshot:
    """What the doctor and `status` read, once."""

    switch: bool
    port: int
    public_url: str
    #: tunnel's record of the target, whatever its state, or None.
    address: Any
    #: O as the process would read it now.
    origin: origins.Origin | None
    #: The control socket's `status`, or None with `error` saying why.
    answer: dict[str, Any] | None
    error: str | None
    last_check: dict[str, Any] | None
    last_call: dict[str, Any] | None
    grants: Grants | None
    #: Why the control socket gave no status, as `checks.silence` names it, or None.
    silence: str | None = None

    @property
    def source(self) -> str | None:
        """Where O comes from: `public_url`, `tunnel`, or None."""
        if self.origin is None:
            return None
        return "public_url" if self.public_url.strip() else "tunnel"

    @property
    def edge(self) -> str | None:
        """The edge in front of O: tunnel's provider, `typed` for `public_url`, or None."""
        if self.origin is None:
            return None
        if self.source == "public_url":
            return "typed"
        return getattr(self.address, "provider", None)

    def port_row(self) -> Row | None:
        """The public port's reach while the switch is on and an origin is set."""
        if not self.switch or self.origin is None:
            return None
        warning = self.origin.port_warning()
        if warning is None:
            return Row(MODULE, "port", "ok",
                       f"{self.origin.port}, a port chat apps are known to reach")
        return _row("port", "warn", f"{self.origin.port}: {warning}", PORT)

    def provider_status(self) -> ProviderStatus | None:
        """Provider status from an answering socket while the switch is on."""
        if not self.switch or self.answer is None:
            return None
        return ProviderStatus(self.answer)


def take(*, ask: Callable[..., object] | None = None,
         tunnel: Callable[[], object] | None = None) -> Snapshot:
    """Read everything the rows need; the control socket only while the switch is on.
    Never raises for a part it can't read but the config file: that part reads as
    absent."""
    from moxi import ipc

    ask = ask or checks.ask
    tunnel = tunnel or origins.tunnel_address
    values = connector_settings.load()
    try:
        address = tunnel()
    except Exception:  # noqa: BLE001 - an unreadable record is no address
        log.warning("tunnel's record couldn't be read", exc_info=True)
        address = None
    found = origins.read(values["public_url"], tunnel=lambda: address)
    answer: dict[str, Any] | None = None
    error: str | None = None
    silence: str | None = None
    if not values["enabled"]:
        error = "the connector is off"
    else:
        try:
            got = ask("status")
            answer = got if isinstance(got, dict) else None
            if answer is None:
                error = "the control socket answered something other than a status"
                silence = checks.silence(None)
        except ipc.IpcError as exc:
            error = str(exc) or type(exc).__name__
            silence = checks.silence(exc)
        except OSError as exc:
            error = str(exc)
            silence = checks.silence(exc)
    rows = [r for r in _safe_rows(days=2)]
    last_check = next((r for r in reversed(rows) if r.get("kind") == "check"), None)
    last_call = next((r for r in reversed(rows) if r.get("kind") == "request"), None)
    try:
        grants = grants_view(found)
    except Exception:  # noqa: BLE001
        log.warning("the grants couldn't be read", exc_info=True)
        grants = None
    return Snapshot(bool(values["enabled"]), int(values["port"]), str(values["public_url"]),
                    address, found, answer, error, last_check, last_call, grants,
                    silence=silence)


def _safe_rows(days: int) -> list[dict[str, Any]]:
    try:
        return list(calllog.read_rows(days=days))
    except OSError:
        return []


def check_line(row: dict[str, Any] | None) -> str:
    """The last `moxi connector check`, in a line."""
    if row is None:
        return "No check has run."
    at = times.moment(row.get("at"))
    if row.get("passed"):
        return f"The last check, at {at}, passed."
    failed = row.get("failed")
    return (f"The last check, at {at}, failed"
            + (f" at its {failed} step." if failed else "."))


def _row(name: str, state: str, detail: str, fault: Fault) -> Row:
    """A `warn` or `fail` row of the connector with `fault`'s words."""
    return Row(MODULE, name, state, detail, problem=fault.problem, fix_words=fault.words,
               fix_command=list(fault.command) if fault.command else None)


def build(snap: Snapshot) -> list[Row]:
    """The rows for `snap`."""
    if not snap.switch:
        rows = [Row(MODULE, "switch", "off", "the connector is off",
                    "moxi connector enable")]
        if getattr(snap.address, "state", None) == "on":
            rows.append(_row("address", "warn", ADDRESS_FORWARDS, FORWARDS))
        return rows

    rows = [Row(MODULE, "switch", "ok", "on")]
    if snap.answer is not None:
        pid = snap.answer.get("pid")
        rows.append(Row(MODULE, "process", "ok", "the control socket answers"
                        + (f" (pid {pid})" if pid else "")))
    else:
        fault = Fault(*checks.SILENCES[snap.silence or "broken"])
        detail = (f"the switch is on and the control socket doesn't answer: "
                  f"{snap.error}")
        if (snap.silence or "broken") == "cold":
            rows.append(Row(MODULE, "process", "fail", detail, checks.RESTART,
                            problem=fault.problem, fix_words=fault.words))
        else:
            rows.append(_row("process", "fail", detail, fault))

    if snap.origin is None:
        rows.append(_row("address", "fail", NO_ADDRESS, _address_fault(snap)))
    else:
        where = "public_url" if snap.source == "public_url" else "tunnel"
        rows.append(Row(MODULE, "address", "ok", f"{snap.origin.url}, from {where}"))
        if (port := snap.port_row()) is not None:
            rows.append(port)
        if snap.edge == "tailscale":
            rows.append(Row(MODULE, "edge", "ok", "Tailscale Funnel"))
        else:
            name = "Cloudflare" if snap.edge == "cloudflare" else "a typed URL"
            rows.append(_row("edge", "warn",
                             f"{name}. {EDGE_WARN} {check_line(snap.last_check)}",
                             _edge_fault(snap.last_check)))

    if (providers := snap.provider_status()) is not None:
        rows.extend([providers.summary_row(), providers.gate_row(),
                     *providers.reported_rows()])

    if snap.grants is not None:
        if snap.grants.stale:
            rows.append(_row("grants", "warn",
                             f"{snap.grants.stale} of {snap.grants.count} stale. "
                             + stale_lines(snap.grants), _stale_fault(snap.grants)))
        else:
            rows.append(Row(MODULE, "grants", "ok", _count(snap.grants.count, "grant")))
    return rows


def _address_fault(snap: Snapshot) -> Fault:
    """Why there is no address while the switch is on: a `public_url` that doesn't read,
    an entry of tunnel's that gives none, or nothing at all."""
    if snap.public_url.strip():
        return BAD_PUBLIC_URL
    if snap.address is not None:
        return NO_ADDRESS_YET
    return NO_ADDRESS_AT_ALL


def _edge_fault(last_check: dict[str, Any] | None) -> Fault:
    """The edge row's words for the last check: none run, failed, or passed."""
    if last_check is None:
        return EDGE_UNCHECKED
    return EDGE_PASSED if last_check.get("passed") else EDGE_FAILED


def _stale_fault(view: Grants) -> Fault:
    """The grants row's words: for stale sign-ins, stale keys, or both."""
    sign_ins = view.stale > view.stale_keys
    if sign_ins and view.stale_keys:
        return STALE_BOTH
    return STALE_SIGN_IN if sign_ins else STALE_KEY_ONLY


def stale_lines(view: Grants) -> str:
    """What a stale grant asks of the user: `STALE` while a sign-in is stale, `STALE_KEY`
    while a key is, both when both are."""
    said = []
    if view.stale > view.stale_keys:
        said.append(STALE)
    if view.stale_keys:
        said.append(STALE_KEY)
    return " ".join(said)


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _with_withheld(parts: list[str], withheld: list[str], entries: list[dict],
                   *, has_sections: bool = False) -> str:
    """`parts` joined, then each withheld tool with the provider that declares it, the
    connector itself for `facilitate`, and for `startup` while a provider gives a
    section."""
    if withheld:
        owners: dict[str, str] = {"facilitate": "the connector"}
        if has_sections:
            owners["startup"] = "the connector"
        for entry in entries:
            for tool in entry.get("tools") or ():
                owners.setdefault(str(tool), str(entry.get("module")))
        parts = [*parts, "withheld: " + ", ".join(
            f"{name} ({owners[name]})" if name in owners
            else f"{name} (no provider declares it)" for name in withheld)]
    return "; ".join(parts)


class ProviderStatus:
    """The provider facts and doctor rows from one control status answer."""

    def __init__(self, answer: dict[str, Any]) -> None:
        self.answer = answer
        self.entries = [e for e in answer.get("providers") or () if isinstance(e, dict)]
        self.failed = [e for e in self.entries if e.get("state") in ("failed", "refused")]
        clashes = answer.get("clashes")
        self.clashes = sorted(clashes.items()) if isinstance(clashes, dict) else []

    def summary_row(self) -> Row:
        """The providers row, including withheld tools."""
        withheld = [str(name) for name in self.answer.get("withheld") or ()]
        with_withheld = functools.partial(
            _with_withheld, withheld=withheld, entries=self.entries,
            has_sections=bool(self.answer.get("sections")))
        if self.failed or self.clashes:
            parts = [f"{e.get('module')}: {e.get('why') or e.get('state')}" for e in self.failed]
            parts += [f"the tool {name} is declared by {' and '.join(mods)}, so neither serves it"
                      for name, mods in self.clashes]
            faults = [_entry_fault(e) for e in self.failed]
            faults += [_clash_fault(str(name), mods) for name, mods in self.clashes]
            return _row("providers", "fail", with_withheld(parts),
                        faults[0] if len(faults) == 1 else SEVERAL_PROVIDERS)
        started = [e for e in self.entries if e.get("state") == "started"]
        if not started:
            return _row("providers", "warn", with_withheld([NO_PROVIDER]),
                        NONE_STARTED if self.entries else NO_PROVIDER_AT_ALL)
        parts = [
            f"{e.get('module')}, "
            f"{_count(len([t for t in e.get('tools') or () if t not in withheld]), 'tool')}"
            for e in started]
        return Row(MODULE, "providers", "ok", with_withheld(parts))

    def gate_row(self) -> Row:
        """The mint gate row."""
        gates = [str(name) for name in self.answer.get("gates") or ()]
        if gates:
            return Row(MODULE, "mint gate", "ok", f"from {', '.join(gates)}")
        return _row("mint gate", "fail", NO_GATE, GATE)

    def reported_rows(self) -> list[Row]:
        """Status rows that are not already covered by the providers row."""
        skip = {e.get("module") for e in self.failed}
        modules = sorted({str(e.get("module")) for e in self.entries},
                         key=len, reverse=True)
        rows = []
        for row in self.answer.get("rows") or ():
            if not (isinstance(row, (list, tuple)) and len(row) == 3):
                continue
            name, level, text = (str(x) for x in row)
            if name in skip or name.startswith("tool "):
                continue
            state = level if level in ("ok", "warn", "fail") else "fail"
            if state == "ok":
                rows.append(Row(MODULE, name, "ok", text))
            else:
                rows.append(_row(name, state, text,
                                 status_fault(name, state, text, modules)))
        return rows


def _entry_fault(entry: dict[str, Any]) -> Fault:
    """A provider entry whose start failed or that was refused."""
    module = str(entry.get("module"))
    if entry.get("state") == "failed":
        return Fault(f"The tools the {module} module gives the connector could not start, so "
                     "they are not served",
                     f"See the {module} module's own checks, which may say why. To load its tools "
                     f"once the module is fixed, {_RESTART}",
                     ("moxi", "doctor", module))
    return Fault(f"The tools offered to the connector as {module} were refused, so they "
                 "are not served",
                 "Update the package the detail names, or install it again: the connector "
                 "cannot take its tools as they are")


def _clash_fault(name: str, mods: object) -> Fault:
    """A tool name more than one provider declares."""
    count = len(mods) if isinstance(mods, (list, tuple)) else 2
    return Fault(f"{'Two' if count == 2 else 'Several'} modules declare a tool named {name}, "
                 "so the connector serves it from none of them",
                 "Keep the tool in one of the modules the detail names: update the others, "
                 "or uninstall them, which takes away their own tools too")


#: The rows a started provider's declarations raise in the connector, by the name after
#: the module and the start of their text (`providers.Registry.status_rows`), with what
#: each says; `{m}` is the module.
_DECLARED = (
    ("", "its status failed", Fault(
        "The connector could not read what the {m} module reports about its tools",
        "See the {m} module's own checks, which may say why")),
    ("identity kind", "its identity is read as unset", Fault(
        "The {m} module's identity declaration is refused, so keys and sign-ins naming one "
        "miss its tools",
        "Update the {m} module to a release that declares its identity as the connector reads it")),
    ("identity kind", "built before sign-ins had identities", Fault(
        "The {m} module is older than sign-ins that name an identity, so those do not reach "
        "its tools",
        "Update the {m} module to a release that declares what it does with a grant's identity")),
    ("identities", "its on_identities failed", Fault(
        "The {m} module could not take the identities the connector handed it, so it may act "
        "on an old list",
        "See the {m} module's own checks, which may say why")),
    ("section", "its section isn't shown", Fault(
        "The startup section the {m} module gives is refused, so chat apps do not see it",
        "Update the {m} module to a release whose section the connector takes")),
    ("note", "its note isn't shown", Fault(
        "The note the {m} module gives above the startup sections is refused, so chat apps do "
        "not see it",
        "Update the {m} module to a release whose note the connector takes")),
    ("session", "its on_", Fault(
        "The {m} module declares a way to take the chat's session id that cannot be called",
        "Update the {m} module to a release whose session hand-off the connector can call")),
    ("tool startup", "left out", Fault(
        "The {m} module's tool named startup is left out, since the connector serves its own",
        "Update the {m} module to a release that leaves that tool to the connector. Until then the "
        "connector's own startup is served in its place")),
    ("tool facilitate", "left out", Fault(
        "The {m} module's tool named facilitate is left out, since the connector serves its "
        "own",
        "Update the {m} module to a release that leaves that tool to the connector. Until then the "
        "connector's own facilitate is served in its place")),
    ("reply line", "its reply", Fault(
        "The reply line the {m} module declares is refused, so the connector adds none from it",
        "Update the {m} module to a release whose reply line the connector takes")),
)
#: The connector's own `startup` row: withheld, served by nothing, or a read running late.
STARTUP_WITHHELD = Fault(
    "The connector's startup tool is withheld, so chat apps get no startup sections",
    "The server reads tools.withheld when it starts. If chat apps should have startup, "
    f"take it off that list in the connector's settings, then {_RESTART}")
STARTUP_UNSERVED = Fault(
    "No module gives a startup section and layered instructions are off, so startup is not "
    "served",
    "Install a module that gives a startup section, such as notes or comms, or turn on "
    "layered instructions in the connector's settings, if chat apps should have startup")
STARTUP_LATE = Fault(
    "A startup section's read has run past a minute, so that section shows late",
    f"Wait for the read to end. To cut it short, {_RESTART}")
STARTUP_LATE_SEVERAL = Fault(
    "Startup sections' reads have run past a minute, so those sections show late",
    f"Wait for the reads to end. To cut them short, {_RESTART}")


def status_fault(name: str, state: str, text: str, modules: list[str]) -> Fault:
    """The words of a `warn` or `fail` row the process's status gives: the connector's
    own (`startup`, and the rows a provider's declarations raise, `_DECLARED`), or a
    provider's own, which names the module it comes from and sends the person to that
    module's checks. `modules` are the providers' modules, longest first."""
    if name == "startup":
        if text.startswith("startup is withheld"):
            return STARTUP_WITHHELD
        if text.startswith("startup isn't served"):
            return STARTUP_UNSERVED
        return STARTUP_LATE if text.count("section's read from") <= 1 else STARTUP_LATE_SEVERAL
    module = next((m for m in modules if name == m or name.startswith(m + " ")), None)
    if module is None:
        return Fault(f"A module that gives the connector tools reports "
                     f"{'a fault' if state == 'fail' else 'a warning'} about them",
                     "Read the detail, which is that module's own words")
    rest = name[len(module):].strip()
    for after, start, fault in _DECLARED:
        if rest == after and text.startswith(start):
            return Fault(fault.problem.format(m=module),
                         fault.words.format(m=module) if fault.words else None)
    return Fault(f"The {module} module reports {'a fault' if state == 'fail' else 'a warning'} "
                 "about the tools it gives the connector",
                 f"Read the detail, which the {module} module wrote, and see that module's "
                 "own checks for more",
                 ("moxi", "doctor", module))


def rows() -> list[Row]:
    """The doctor's rows, the announcement's `DOCTOR`."""
    return build(take())


__all__ = ["ADDRESS_FORWARDS", "EDGE_WARN", "Fault", "Grants", "NO_ADDRESS", "NO_GATE",
           "NO_PROVIDER", "STALE", "STALE_KEY", "Snapshot", "build", "check_line",
           "grants_view", "rows", "stale_lines", "status_fault", "take"]
