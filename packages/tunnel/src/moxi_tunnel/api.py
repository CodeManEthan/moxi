"""What other modules call: a target's address, read from tunnel's record.

`address(module, name)` reads the record, one small file, with no lock and no subprocess.
Every record write is atomic, so a reader never sees half an entry. It returns the entry in
any record state; a caller uses the URL only while `state` is `on`. It gives None only when
the record was read and holds no entry for the target, and raises `Refused` for a record
it can't read and for what a newer tunnel wrote: an entry of a form or state this version
doesn't know, and a record of another format in which it finds no entry it knows.

`Address.change` is `"<record id>.<generation>"`, a value never given to two different
entry contents: a reader that keeps the last value it read for a target and compares it
with what it reads now never misses a change to that target's address. `None` means the
target has no address.

`Address.exposure` is who can actually reach the address: `internet` for every Cloudflare
entry and a Tailscale `public` one, `tailnet` only for a Tailscale `own-devices` entry. A
caller goes by it, not by the reach it declared.

`Address.form` is `http`, whose `target` is the loopback port, or `unix`, whose `target` is
the socket path. `Address.retired` is true when the address's origin is in the record's
retired origins: a persistent mapping to a loopback port was once live there, so another
program may have answered under it.

Interface 2 is interface 1 plus `NotReady`, `Address.form`, `Address.retired` and the
reading of declarations in `moxi.tunnel.targets`.

`add` and `remove(forget=True)` are the person's alone: for a run that isn't the person's
own at their own terminal (`moxi.terminal.person()`) they change nothing and raise
`Refused` with the command for the person to run. `remove` without `forget` is open to
every caller, so a module takes its own address off, on a press or for safety, with no
person there.

`add` and `remove` fail as the CLI does. An act that completed while a part of it failed
(the cloudflared unit did not follow a remove, a forget or a switch) exits 1 at the CLI,
and raises `ApplyError` here, its reason holding the lines the CLI prints: the record
already holds the act, and `address` reads it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from moxi import exit as codes

from . import record
from .errors import ApplyError, NotReady, Refused


@dataclass(frozen=True)
class Address:
    """One target's address as the record holds it."""

    module: str
    name: str
    reach: str
    provider: str
    exposure: str
    url: str
    host: str
    port: int
    target: int | str
    state: str
    change: str
    applied_at: str | None
    form: str = "http"
    retired: bool = False


def url(host: str, port: int) -> str:
    """`https://<host>:<port>/`, with no port for 443."""
    return f"https://{host}/" if port == 443 else f"https://{host}:{port}/"


def from_entry(rec: record.Record, key: str) -> Address | None:
    """The address of the record's entry `key` (`<module>/<name>`), or None."""
    entry = rec.entries.get(key)
    if entry is None or not entry.known:
        return None
    module, _, name = key.partition("/")
    return Address(module=module, name=name, reach=entry.reach, provider=entry.provider,
                   exposure=entry.exposure, url=url(entry.host, entry.port),
                   host=entry.host, port=entry.port, target=entry.target,
                   state=str(entry.state), change=rec.token(key),
                   applied_at=entry.applied_at, form=entry.form,
                   retired=rec.is_retired(entry.host, entry.port))


#: The fix of a record or an entry a newer tunnel wrote.
UPGRADE = "upgrade moxi-tunnel"


def address(module: str, name: str) -> Address | None:
    """Target `<module>/<name>`'s address, or None only when the record was read and holds
    no entry for it. Raises `moxi_tunnel.errors.Refused` for a record file that can't be
    read, for an entry a newer tunnel wrote, and for a record of a format this version
    doesn't read that holds no entry for the target it knows; the last two name
    `UPGRADE` as their fix. An entry this version knows is given whatever the record's
    format."""
    rec = record.read()
    key = f"{module}/{name}"
    entry = rec.entries.get(key)
    if entry is not None and not entry.known:
        raise Refused(f"the entry for {key} was {record.NEWER}", UPGRADE)
    if entry is None and not rec.writable:
        raise Refused(f"tunnel's record {record.record_path()} has format {rec.format!r}, "
                      "which this version doesn't read", UPGRADE)
    return from_entry(rec, key)


@dataclass(frozen=True)
class Target:
    """A declared target, `<module>/<name>`, with its address or None."""

    module: str
    name: str
    reach: str
    port_setting: str
    doc: str
    address: Address | None


def targets() -> list[Target]:
    """Every declared target, with its address or None."""
    from . import declare

    rec = record.read()
    return [Target(t.module, t.name, t.reach, t.port_setting, t.doc, from_entry(rec, key))
            for key, t in declare.read().targets.items()]


def add(module: str, name: str, *, provider: str | None = None, port: int | None = None,
        hostname: str | None = None, replace: bool = False,
        confirm: Callable[[list[str]], bool]) -> Address:
    """Turn target `<module>/<name>` on, after `confirm(lines)` says yes to the warning
    lines, and return its address. Only the person's own run may: for any other it is
    `Refused`, changing nothing, with the command for them to run. A target already on is returned as it is. Raises
    `moxi_tunnel.errors.TunnelError` (its `exit_code` says which) or the core's
    `moxi.files.LockTimeout`; `ApplyError` too for a switch that completed while the
    cloudflared unit did not follow."""
    from . import acts, asking

    key = f"{module}/{name}"
    _person(asking.command("add", key, provider=provider, port=port, hostname=hostname,
                           replace=replace))
    return _done(acts.add(key, provider_name=provider, port=port,
                          hostname=hostname, replace_=replace, ask=confirm)).address


def remove(module: str, name: str, *, confirm: Callable[[list[str]], bool],
           forget: bool = False) -> None:
    """Turn target `<module>/<name>` off, or with `forget` drop it from the record and
    leave its live config alone. Any caller may take an address off; `forget`, which
    leaves it on, is for the person's own run alone, as `add` is. Raises as `add` does, and `ApplyError` when the entry is
    gone while the cloudflared unit did not follow."""
    from . import acts, asking

    key = f"{module}/{name}"
    if forget:
        _person(asking.command("remove", key, forget=True))
    _done(acts.remove(key, ask=confirm, forget=forget))


def _person(words) -> None:
    """Refuse, changing nothing, unless this run is the person's own."""
    from . import asking

    if not asking.is_person():
        raise asking.theirs(words)


def _done(outcome):
    """The act's outcome when it exited 0, else its lines raised as the CLI's exit says."""
    if outcome.code == codes.OK:
        return outcome
    error = Refused if outcome.code == codes.REFUSED else ApplyError
    raise error("; ".join(outcome.notes), "moxi tunnel repair")


def check(module: str | None = None, name: str | None = None, *,
          deadline: float | None = None):
    """The live comparison of one recorded target, of one module's, or of all: a list of
    `moxi_tunnel.acts.EntryState`. `deadline` is a `time.monotonic()` value every read
    is cut to."""
    from . import acts

    return acts.check(module, name, deadline=deadline)


__all__ = ["Address", "Target", "NotReady", "address", "targets", "add", "remove", "check",
           "url", "from_entry"]
