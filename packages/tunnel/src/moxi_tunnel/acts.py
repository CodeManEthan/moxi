"""The acts: add, remove and repair, and the live comparison `check`.

Every act runs in four steps, with one lock order (the core lock before `tunnel.lock`) and
no lock held while the user is asked:

1. plan, with no lock: read the record and the live config, choose the port, check the
   provider's prerequisites and build the warning lines. An add that is already on and
   matches the live config stops here and changes nothing;
2. confirm, with no lock. A confirm that has `take` (a request's yes, `asking.RequestUse`)
   uses its yes in step 3 once the plan there is the one confirmed, and `give_back`
   frees it when the act then fails before it changed anything;
3. lock and plan again: take the locks the plan needs, read again and plan again. When
   what the user confirmed differs, tunnel lets the locks go and asks once more; when
   only the locks differ (the act now touches a Cloudflare entry), it takes both without
   asking. A plan that changes a second time exits 75;
4. do the act under the locks, keeping `before` (the record and the live config step 3
   read). Every record write is a `record.commit`. Then the locks are let go and the
   change listeners are called.

An add commits its entry `applying`, applies, reads the live config back and commits it
`on`. A remove commits `removing`, removes, reads back and drops the entry once its live
config is gone. On a failure after the first change tunnel reads the live config again for
each port the act touched: when it equals `before`'s, the act's entries go back whole (with
new generations) and a `rollback` is logged; otherwise the entry stays `applying` or
`removing` with the provider's stderr in `detail`, `check` reads it `half`, and `repair`
finishes it. Either way the act exits 1 with the provider's stderr unchanged.

A `--replace` is finished or undone as one unit, and the foreign config it takes over is
never lost: at every moment it is live or a copy of it is in `displaced/`.

A target whose declaration names `upstream` is applied to what `upstream()` gives, called
before every apply; when it raises `NotReady` the act applies nothing (an add or a switch
is refused with its text, a repair leaves that entry and lists it). Before any provider
command that can make a persistent `http` mapping live at an origin, the act commits that
origin into the record's `retired` list, in its `applying` commit where it has one, else
in a commit of its own; a `--replace` retires the origin of the config it takes over too.
An entry placed on a Unix socket takes a fresh placement: its port skips every retired
origin, and a repair that moves an entry onto a socket, or renames one, chooses a new port
when the origin it would keep is retired.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import NoReturn

from moxi import exit as codes

from . import api, changes, cloudflare as cf_, confirm as warn, declare, locks, own, ports
from . import provider, record
from . import tailscale as ts_
from .cloudflare import StepFailed
from .errors import ApplyError, Busy, Refused, TunnelError, UsageError
from .record import NEWER, Entry, Record, State, normal_host

Confirm = Callable[[list[str]], bool]

#: The check states, in their order of precedence.
CHECKS = ("orphan", "half", "renamed", "missing", "changed", "clash", "moved", "ok")


@dataclass(frozen=True)
class EntryState:
    """One recorded target against the live config and its settings now."""

    target: str
    check: str
    entry: Entry
    detail: str | None = None
    fix: str | None = None


@dataclass
class Outcome:
    """What an act did: the target's address after it, the lines it reports, its exit
    code."""

    address: api.Address | None = None
    notes: list[str] = field(default_factory=list)
    code: int = codes.OK


def _step(name: str) -> None:
    """A point between two steps of an act. Tests stop an act here to leave the state a
    crash would."""


# -- reading ------------------------------------------------------------------------------

def _writable(rec: Record) -> Record:
    if rec.exists and not rec.writable:
        raise Refused(f"tunnel's record {record.record_path()} has format "
                      f"{rec.format!r}, which this version doesn't write",
                      "upgrade moxi-tunnel")
    return rec


def _declared(rec: Record) -> declare.Declarations:
    """Every target declared now, with each recorded agent's own server as its own
    declaration (`own.declared`)."""
    return own.declared(rec, declare.read())


def _bad_keys(decls: declare.Declarations) -> dict[str, declare.Bad]:
    out = {}
    for bad in decls.bad:
        module, dot, name = bad.entry.partition(".")
        if dot:
            out[f"{module}/{name}"] = bad
    return out


Upstream = tuple[str, "int | str"]


def _now(rec: Record, decls: declare.Declarations) -> dict[str, Upstream]:
    """Each recorded target's upstream now, `(form, target)`: what its declaration gives
    (its `upstream()`, else its port setting), else the record's. A declaration whose
    `upstream()` raises keeps the record's, so `check` compares the live entry with it."""
    out = {}
    for key, entry in rec.entries.items():
        if not entry.known:
            continue
        now = (entry.form, entry.target)
        target = decls.targets.get(key)
        if target is not None:
            try:
                now = declare.upstream(target)
            except Refused:
                pass
        out[key] = now
    return out


def _ports(now: Mapping[str, Upstream]) -> dict[str, int]:
    """The loopback ports among `now`: a target on a socket holds none."""
    return {key: target for key, (form, target) in now.items() if form == "http"}


def _clashes(rec: Record, now: Mapping[str, Upstream]) -> dict[str, list[str]]:
    """For each recorded target whose loopback port another holds, the others that hold
    it. An entry an add is moving to another port holds both its ports until the move is
    read back: its old `target` and its new one, which `now` gives."""
    held: dict[str, set[int]] = {key: {port} for key, port in _ports(now).items()}
    for key, entry in rec.entries.items():
        if entry.known and entry.next_target is not None and entry.form == "http":
            held.setdefault(key, set()).update(
                p for p in entry.targets if isinstance(p, int))
    out = {}
    for key, mine in held.items():
        others = sorted(k for k, theirs in held.items() if k != key and mine & theirs)
        if others:
            out[key] = others
    return dict(sorted(out.items()))


def _ports_now(rec: Record, decls: declare.Declarations) -> dict[str, int]:
    """Each recorded target's loopback port now, for the targets whose upstream is one."""
    return _ports(_now(rec, decls))


def _hand_off(entry: Entry) -> str:
    return f"tailscale {ts_.verb(entry.reach)} --https={entry.port} off"


def _reason(exc: BaseException) -> str:
    return exc.reason if isinstance(exc, TunnelError) else f"{type(exc).__name__}: {exc}"


def _hostport_present(serve: Mapping, entry: Entry) -> bool:
    key = f"{normal_host(entry.host)}:{entry.port}"
    got = ts_.parts(serve, entry.port)
    return key in got.get("Web", {}) or key in got.get("AllowFunnel", {})


def _states(rec: Record, decls: declare.Declarations, keys, live: Callable) -> list[EntryState]:
    now = _now(rec, decls)
    clash = _clashes(rec, now)
    bad = _bad_keys(decls)
    out = []
    for key in sorted(keys):
        entry = rec.entries[key]
        out.append(_state(key, entry, decls, bad, now, clash, live))
    return out


def _state(key, entry, decls, bad, now, clash, live) -> EntryState:
    if not entry.known:
        return EntryState(key, "changed", entry, NEWER, "upgrade moxi-tunnel")
    if own.is_own(key):
        got = own.orphan(key, entry)
        if got is not None:
            return EntryState(key, got[0], entry, got[1], got[2])
    if key not in decls.targets and key not in bad:
        return EntryState(key, "orphan", entry, "the module that declared it is gone",
                          f"moxi tunnel remove {key}")
    if entry.state != State.ON:
        return EntryState(key, "half", entry, entry.detail or f"left {entry.state}",
                          "moxi tunnel repair")
    got = live(entry)
    if isinstance(got, _Unread):
        return EntryState(key, "changed", entry, f"not checked: {got.reason}", got.fix)
    if got == "renamed":
        return EntryState(key, "renamed", entry, "the machine's name changed",
                          "moxi tunnel repair")
    if got == "missing":
        return EntryState(key, "missing", entry, "its live config is gone",
                          "moxi tunnel repair")
    if got is not None:
        return EntryState(key, "changed", entry, got if got != "changed" else
                          "its live config no longer matches what Moxi applied",
                          f"{_hand_off(entry)}, then moxi tunnel remove {key} --forget"
                          if entry.provider == "tailscale" else "moxi tunnel repair")
    if key in clash:
        return EntryState(key, "clash", entry, f"its loopback port {now[key][1]} is also "
                          f"{', '.join(clash[key])}'s", _clash_fix(key, clash[key], decls))
    want = now.get(key, (entry.form, entry.target))
    if want != (entry.form, entry.target):
        return EntryState(key, "moved", entry, _moved(entry, want), "moxi tunnel repair")
    return EntryState(key, "ok", entry)


def _moved(entry: Entry, want: Upstream) -> str:
    if entry.form == want[0] == "http":
        return f"its loopback port moved from {entry.target} to {want[1]}"
    return f"its upstream moved from {ts_.proxy(entry.target)} to {ts_.proxy(want[1])}"


def _clash_fix(key: str, others: list[str], decls: declare.Declarations) -> str:
    names = []
    for k in [key, *others]:
        t = decls.targets.get(k)
        names.append(f"{t.module} {t.port_setting}" if t else k)
    return "give these settings different ports: " + "; ".join(names)


@dataclass(frozen=True)
class _Unread:
    """A provider whose live config could not be read: why, and the fix."""

    reason: str
    fix: str | None


class _Live:
    """The live-state reader for `check` and the plans: one provider each, read once. A
    provider that can't be read is asked once; each of its entries then reads `changed`,
    "not checked", with the read's reason and fix, and the others are still compared."""

    def __init__(self, deadline: float | None = None):
        self.deadline = deadline
        self.providers: dict[str, provider.Provider] = {}
        #: Each provider whose read failed, with the failure.
        self.failed: dict[str, TunnelError] = {}

    def get(self, name: str) -> provider.Provider:
        if name not in self.providers:
            self.providers[name] = provider.get(name, deadline=self.deadline)
        return self.providers[name]

    def __call__(self, entry: Entry) -> str | _Unread | None:
        exc = self.failed.get(entry.provider)
        if exc is None:
            try:
                return self.get(entry.provider).live_state(entry)
            except TunnelError as provider_exc:
                exc = self.failed[entry.provider] = provider_exc
        return _Unread(exc.reason, exc.fix)


def check(module: str | None = None, name: str | None = None, *,
          deadline: float | None = None) -> list[EntryState]:
    """Compare each recorded entry (or the one `<module>/<name>`, or a module's when no
    name is given) with the live config and its settings now, taking no lock. Each
    provider is read once for all the entries, within `deadline` (a `time.monotonic()`
    value) when one is given. A name with no module is a usage error."""
    if module is None and name is not None:
        raise UsageError(f"check of {name!r} needs its module too")
    rec = record.read()
    decls = _declared(rec)
    keys = list(rec.entries)
    if module is not None:
        keys = [k for k in keys if (k == f"{module}/{name}" if name is not None
                                    else k.partition("/")[0] == module)]
    return _states(rec, decls, keys, _Live(deadline))


# -- the act runner -----------------------------------------------------------------------

@dataclass
class _Plan:
    lines: list[str] = field(default_factory=list)
    signature: object = None
    core: bool = False
    done: Outcome | None = None
    data: dict = field(default_factory=dict)
    #: What the person's yes is bound to beside the lines: an agent's own server's
    #: service `created` time.
    bind: tuple = ()
    #: Lines for the caller alone, printed beside the question and in neither its words
    #: nor its digest.
    aside: list[str] = field(default_factory=list)
    #: True for an act anyone may do without the person: a remove of an agent's own
    #: server's address, which ends with it off.
    free: bool = False
    #: True for a plan whose server checks ran for its outside port and Host alone: one
    #: that changes under the locks is refused, so that the checks run anew.
    checked: bool = False


def _binds(rec: Record, keys) -> tuple:
    """What a yes for an act on `keys` is bound to beside its words: the service `created`
    time of each agent's own server among them, so that a yes never serves a later
    service of that name."""
    return tuple(sorted(f"{key}={rec.entries[key].service_created}" for key in set(keys)
                        if own.is_own(key) and key in rec.entries
                        and rec.entries[key].known))


def _bind(ask: Confirm, bind: tuple) -> None:
    """Tell a confirm that binds its yes (the CLI's) what the yes is bound to."""
    if hasattr(ask, "bind"):
        ask.bind = tuple(bind)


class _Act:
    """One act's records: the record before it and the last one it wrote, and whether it
    has begun to change anything."""

    def __init__(self, before: Record):
        self.before = before
        self.last: Record | None = None
        self.changed = False

    def changing(self) -> None:
        """Say the act is about to change the record, a pending copy, Tailscale or
        cloudflared. A call that fails half way may have made its change, so from here on
        the act has changed something."""
        self.changed = True

    def commit(self, entries: Mapping[str, Entry | None], **kw) -> Record:
        self.changing()
        try:
            self.last = record.commit(entries, **kw)
        except StepFailed as exc:
            # The record was written; the Cloudflare step after it failed.
            if exc.record is not None:
                self.last = exc.record
            raise
        return self.last

    def current(self, key: str) -> Entry | None:
        rec = self.last or self.before
        return rec.entries.get(key)


def _run(plan: Callable[[], _Plan], do: Callable[[_Plan, _Act], Outcome],
         ask: Confirm) -> Outcome:
    first = plan()
    if first.done is not None:
        return first.done
    aside = getattr(ask, "aside", None)
    if first.aside and callable(aside):
        aside(list(first.aside))
    asked = None
    changed = 0
    core = first.core
    current = first
    while True:
        if asked != (current.signature, current.bind):
            locks.none_held()
            _bind(ask, current.bind)
            free = getattr(ask, "free", None) if current.free else None
            if not (free or ask)(list(current.lines)):
                raise Refused("not confirmed; nothing was changed",
                              "run it again and answer y")
            asked = (current.signature, current.bind)
        act: _Act | None = None
        try:
            with locks.held(core=core):
                again = plan()
                if again.done is not None:
                    return again.done
                if again.core and not core:
                    core = True
                    current = again
                    continue
                if (again.signature, again.bind) != asked:
                    if current.checked or again.checked:
                        raise Busy("what this add would do changed while it waited, and "
                                   "the checks of your server held for what was asked",
                                   "run it again")
                    changed += 1
                    if changed > 1:
                        raise Busy("what this act would do changed twice while it waited",
                                   "run it again")
                    current = again
                    continue
                take = getattr(ask, "take", None)
                if take is not None:
                    _bind(ask, again.bind)
                    take(list(again.lines))
                act = _Act(again.data["rec"])
                return do(again, act)
        except BaseException:
            give_back = getattr(ask, "give_back", None)
            if give_back is not None and (act is None or not act.changed):
                give_back()
            raise
        finally:
            if act is not None and act.last is not None:
                changes.notify(act.before, act.last)


def _fail(act: _Act, ts: ts_.Tailscale, exc: BaseException, *, key: str, ports_: list[int],
          before_serve: Mapping, restore: Entry | None, kind: str,
          pending: str | None = None) -> NoReturn:
    """A failure after the act's first change: go back whole when the live config is as
    `before` had it on every port the act touched, else leave the entry with `detail`."""
    stderr = _reason(exc)
    try:
        now = ts.serve_config(fresh=True)
    except TunnelError:
        now = None
    if now is not None and all(ts_.parts(now, p) == ts_.parts(before_serve, p)
                               for p in ports_):
        act.commit({key: restore})
        if pending is not None:
            _settle(pending, ts, act, finishing=False)
        record.event("rollback", key, provider=ts.name, port=ports_[0], act=kind)
        raise ApplyError(stderr) from exc
    cur = act.current(key)
    if cur is not None:
        act.commit({key: replace(cur, detail=stderr)})
    if pending is not None and now is not None and record.is_pending(pending):
        copy = record.read_copy(pending)
        if not ts_.parts(now, int(copy["port"])):
            act.changing()
            record.rename_pending(pending)
    raise ApplyError(stderr, "moxi tunnel repair") from exc


# -- add ----------------------------------------------------------------------------------

def _refuse_problems(problems: list[provider.Problem], what: str) -> NoReturn:
    text = "; ".join(f"{p.reason} (fix: {p.fix})" for p in problems)
    raise Refused(f"{what} is not ready: {text}", problems[0].fix)


def _resolve_declared(text: str, decls: declare.Declarations) -> str:
    bad = _bad_keys(decls)
    keys = set(decls.targets) | set(bad)
    key = declare.resolve(text, keys)
    if key in bad:
        raise Refused(f"the declaration of {key} is bad: {bad[key].reason}", bad[key].fix)
    return key


def add(text: str, *, provider_name: str | None = None, port: int | None = None,
        hostname: str | None = None, replace_: bool = False, loopback_port: int | None = None,
        ask: Confirm) -> Outcome:
    """Turn target `text` on, or report that it is on. An agent's own server,
    `services/<name>`, takes its port from `loopback_port`, and is checked and asked for
    as `own` says. Raises `Refused` (exit 3), `ApplyError` (exit 1), `UsageError` (exit 2),
    `Busy` or `LockTimeout` (exit 75)."""
    if own.is_own(text):
        own.target_key(text)
        _own_options(text, provider_name, loopback_port, None)
    probed: list[bool] = []
    if provider_name == "cloudflare" and replace_:
        raise UsageError("--replace is for Tailscale ports only")
    if hostname is not None and provider_name != "cloudflare":
        raise UsageError("--hostname is for --provider cloudflare")
    if port is not None and provider_name == "cloudflare":
        raise UsageError("--port is for Tailscale; a Cloudflare target is on 443")

    def plan() -> _Plan:
        rec = _writable(record.read())
        decls = _declared(rec)
        found = None
        key = text if own.is_own(text) else _resolve_declared(text, decls)
        old = rec.entries.get(key)
        is_own = own.is_own(key)
        if is_own:
            _own_options(key, provider_name, loopback_port, old)
        elif loopback_port is not None:
            raise UsageError(f"--loopback-port is for your own server, services/NAME; {key} "
                             "takes its port from its setting")
        if is_own:
            found = own.service(key)
            target = own.target(key, loopback_port)
        else:
            target = decls.targets[key]
        if old is not None and not old.known:
            raise Refused(f"the entry for {key} was {NEWER}", "upgrade moxi-tunnel")
        if is_own and old is not None and old.service_created != found.created:
            raise Refused(f"the address of {key} was made for an earlier service of that "
                          "name", f"moxi tunnel remove {key}")
        if record.names_pending(old):
            raise Refused(f"{key} has a replace that has not settled",
                          f"moxi tunnel repair finishes it; moxi tunnel remove {key} "
                          "undoes it")
        name = provider_name or (old.provider if old else provider.DEFAULT)
        prov = provider.get(name)
        form, loop = declare.upstream(target)
        if form == "unix" and name == "tailscale" and target.reach == "public":
            raise Refused(f"{key} is public and its upstream is a Unix socket, which Funnel "
                          "doesn't forward to", "use --provider cloudflare")
        if is_own:
            taken = own.port_taken(loop, key, rec, decls)
            if taken is not None:
                raise taken
        elif form == "http":
            others = {k: p for k, p in _ports_now(rec, decls).items() if k != key}
            same = declare.same_port(loop, others, exclude=key) or sorted(
                k for k, e in rec.entries.items()
                if k != key and e.next_target is not None and loop in e.targets)
            if same:
                raise Refused(f"{key}'s loopback port {loop} is also {same[0]}'s",
                              f"moxi config set {target.module} {target.port_setting} "
                              "<port>")
        place = _Place(rec, target, form, loop)
        if old is not None and old.provider != name:
            return _plan_switch(rec, key, target, old, prov, place, port=port,
                                hostname=hostname)
        if name == "cloudflare":
            return _plan_cloudflare(rec, key, target, old, prov, place, hostname)
        problems = prov.ready(target.reach)
        if problems:
            if is_own:
                raise own.not_ready(problems)
            _refuse_problems(problems, "Tailscale")
        host = prov.host()
        serve = prov.serve_config()
        if old is not None:
            if (old.state == State.ON and normal_host(old.host) == host
                    and old.form == form and ts_.matches(serve, old, target=loop)):
                if port is not None and port != old.port:
                    raise Refused(f"{key} is already on port {old.port}",
                                  f"moxi tunnel remove {key}, then add it with --port "
                                  f"{port}")
                url = api.url(old.host, old.port)
                return _Plan(done=Outcome(api.from_entry(rec, key),
                                          [url] if is_own else
                                          [f"{key} is already on: {url}"]))
            if (is_own and old.state == State.ON and normal_host(old.host) == host
                    and old.form == form and old.target != loop and ts_.matches(serve, old)
                    and port in (None, old.port)):
                return _plan_new_port(rec, key, old, loop, found, prov, serve, probed)
            raise Refused(f"{key} is recorded but not ok as it is",
                          f"moxi tunnel repair, or moxi tunnel remove {key}")
        moxi = ports.moxi_ports(rec, exclude=key)
        foreign = {p: ts_.describe(ts_.parts(serve, p)) for p in ts_.tcp_ports(serve)
                   if p not in moxi}
        funnel = prov.funnel_ports() if target.reach == "public" else None
        choice = place.choose(host, port=port, moxi=moxi, foreign=foreign,
                              funnel_ports=funnel, replace=replace_)
        entry = Entry(reach=target.reach, provider=name, host=host, port=choice.port,
                      target=loop, state=State.APPLYING, form=form)
        url = api.url(host, choice.port)
        aside: list[str] = []
        if is_own:
            entry = own.stamped(entry, found.created)
            if not probed:
                me = prov.status().get("Self") or {}
                own.probe_server(key, loop, host=host, outside=choice.port,
                                 tailscale_ips=me.get("TailscaleIPs") or (),
                                 serves_port=str(loop) in (serve.get("TCP") or {}))
                probed.append(True)
            lines = [*own.request_lines(key, found, url, loop), *choice.lines]
            ct = host not in rec.warned_ct
            if ct:
                lines.append(warn.ct_line(host))
            if not found.is_on:
                aside.append(own.off_line(key))
        else:
            lines = [warn.add_question(key, url, entry.exposure),
                     f"{key}: {ts_.verb(target.reach)} {url} to {ts_.proxy(loop)} "
                     f"({entry.exposure})", *choice.lines,
                     *place.lines(host, choice.port, replaced=choice.replace)]
            more, ct = warn.add_lines(provider=name, host=host, url=url,
                                      module=target.module, reach=target.reach,
                                      exposure=entry.exposure, warned=rec.warned_ct)
            lines += more
        copy = None
        retire = place.retire(entry)
        if choice.replace:
            copy = ts_.copy_of(serve, choice.port, host)
            lines.append(warn.replace_line(choice.port, copy,
                                       f"a new file in {record.displaced_dir()}"))
            retire += _foreign_origins(copy)
        signature = ("add", key, json.dumps(entry.to_json(), sort_keys=True),
                     json.dumps(copy, sort_keys=True), tuple(lines), tuple(retire))
        return _Plan(lines, signature, core=is_own, aside=aside, checked=is_own,
                     bind=(found.created,) if is_own else (),
                     data=dict(rec=rec, key=key, entry=entry, ct=ct, copy=copy, ts=prov,
                               serve=serve, kind="tailscale", retire=retire))

    return _run(plan, _do_add, ask)


def _own_options(key: str, provider_name: str | None, loopback_port: int | None,
                 old: Entry | None) -> None:
    """The options of an add of an agent's own server `key`, asked of the target as
    resolved, before any provider is chosen: an address on the open internet is refused,
    whether `--provider` names Cloudflare or the entry's provider is it, and
    `--loopback-port` is required."""
    name = provider_name or (old.provider if old is not None and old.known else None)
    if name == "cloudflare":
        raise Refused(own.NO_INTERNET, f"moxi tunnel add {key} --loopback-port PORT "
                                       "gives it an address on your own devices")
    if loopback_port is None:
        raise UsageError(f"{key} needs --loopback-port, the port your server listens on")


class _Place:
    """Where an act that places `target` puts it: its upstream now, `(form, loop)`, and the
    retired origins it goes by, the record's with the copy the declaration keeps."""

    def __init__(self, rec: Record, target: declare.Target, form: str, loop: int | str):
        self.target = target
        self.form = form
        self.loop = loop
        #: The declaration's own copy of retired origins, committed by the act's first
        #: write.
        self.copy = declare.retired(target)
        self.retired = rec.retired | frozenset(self.copy)

    @property
    def fresh(self) -> bool:
        """True for an entry on a Unix socket: its port skips every retired origin."""
        return self.form == "unix"

    def choose(self, host: str, *, port: int | None, moxi: Mapping[int, str],
               foreign: Mapping[int, str], funnel_ports, replace: bool) -> ports.Choice:
        """The outside port on `host`. A fresh placement starts from the port setting's
        value and skips every retired port of `host` and every port that holds foreign
        config, since taking that over would retire its origin."""
        if not self.fresh:
            return ports.choose(self.target.reach, target=int(self.loop), port=port,
                                moxi=moxi, foreign=foreign, funnel_ports=funnel_ports,
                                replace=replace)
        skip = {p for h, p in self.retired if h == normal_host(host)} | set(foreign)
        return ports.choose(self.target.reach, target=declare.loopback_port(self.target),
                            port=port, moxi=moxi, foreign=foreign,
                            funnel_ports=funnel_ports, replace=replace, retired=skip)

    def lines(self, host: str, port: int, *, replaced: bool = False) -> list[str]:
        """The plan line for a socket entry placed, as the user chose, at a retired
        origin."""
        if self.fresh and (replaced or (normal_host(host), port) in self.retired):
            return [warn.RETIRED_LINE]
        return []

    def retire(self, entry: Entry) -> list[tuple[str, int]]:
        """What the act's first commit adds to `retired`: the declaration's copy, and the
        entry's own origin when it is a persistent `http` mapping."""
        out = list(self.copy)
        if entry.form == "http":
            out.append(record.origin(entry))
        return out


def _foreign_origins(copy: Mapping) -> list[tuple[str, int]]:
    """The origins of the foreign config a `--replace` takes over: tunnel can't vouch for
    what it forwarded to."""
    port = int(copy["port"])
    hosts = [str(copy["host"])]
    for name in ("Web", "AllowFunnel"):
        hosts += [key.rpartition(":")[0] for key in copy["parts"].get(name, {})]
    return [(normal_host(h), port) for h in dict.fromkeys(hosts)]


def _do_add(plan: _Plan, act: _Act) -> Outcome:
    d = plan.data
    if d["kind"] == "cloudflare":
        return _do_add_cloudflare(plan, act)
    if d["kind"] == "new-port":
        return _do_new_port(plan, act)
    if d["kind"] == "switch":
        return _do_switch(plan, act)
    key, ts, copy = d["key"], d["ts"], d["copy"]
    entry = replace(d["entry"], applied_at=record.stamp())
    old = d["rec"].entries.get(key)
    warned = [entry.host] if d["ct"] else []
    notes = []
    if copy is not None:
        port = entry.port
        act.changing()
        name = record.write_pending(port, copy)
        _step("replace-copy")
        entry = replace(entry, displaced=name)
        act.commit({key: entry}, warned=warned, retire=d["retire"])
        _step("replace-applying")
        try:
            now = ts.serve_config(fresh=True)
        except TunnelError as exc:
            _fail(act, ts, exc, key=key, ports_=[port], before_serve=d["serve"],
                  restore=old, kind="replace", pending=name)
        if ts_.parts(now, port) != copy["parts"]:
            act.commit({key: old})
            act.changing()
            record.delete_pending(name)
            raise Busy(f"port {port}'s config changed after you confirmed; nothing was "
                       "changed", "run moxi tunnel add again")
        try:
            act.changing()
            ts.remove_copy(copy)
            _step("replace-removed")
            now = ts.serve_config(fresh=True)
        except Exception as exc:  # noqa: BLE001 - every failure goes back or is kept
            _fail(act, ts, exc, key=key, ports_=[port], before_serve=d["serve"],
                  restore=old, kind="replace", pending=name)
        left = ts_.parts(now, port)
        if left == copy["parts"]:
            # The removal exited 0 but the port is as before it: go back whole.
            _fail(act, ts, ApplyError(f"the removal of the foreign config on port {port} "
                                      "exited 0 but removed nothing"),
                  key=key, ports_=[port], before_serve=d["serve"], restore=old,
                  kind="replace", pending=name)
        if left:
            detail = (f"the removal left part of the foreign config on port {port}: "
                      f"{ts_.describe(left)}")
            act.commit({key: replace(entry, detail=detail)})
            raise ApplyError(detail, "moxi tunnel repair")
        act.changing()
        record.rename_pending(name)
        record.event("replace", key, provider=ts.name, port=port, copy=name)
        _step("replace-renamed")
        notes.append(f"the foreign config on port {port} is kept in "
                     f"{record.final_path(name)}")
    else:
        act.commit({key: entry}, warned=warned, retire=d["retire"])
        _step("add-applying")
    try:
        act.changing()
        ts.apply(entry)
        _step("add-applied")
        now = ts.serve_config(fresh=True)
        if not ts_.matches(now, entry):
            raise ApplyError(f"after the apply, port {entry.port} does not hold what Moxi "
                             f"applied: {ts_.describe(ts_.parts(now, entry.port))}")
    except Exception as exc:  # noqa: BLE001 - every failure goes back or is kept
        _fail(act, ts, exc, key=key, ports_=[entry.port], before_serve=d["serve"],
              restore=old, kind="add")
    after = act.commit({key: replace(entry, state=State.ON, detail=None)})
    record.event("add", key, provider=ts.name, port=entry.port, new_host=entry.host)
    address = api.from_entry(after, key)
    if own.is_own(key):
        return Outcome(address, [address.url, *notes])
    return Outcome(address, [f"{key}: {address.url} ({address.exposure})", *notes])


# -- a new port for an agent's own server ----------------------------------------------------

def _plan_new_port(rec: Record, key: str, old: Entry, loop: int, found, prov, serve: Mapping,
                   probed: list[bool]) -> _Plan:
    """The plan of an add that sends an own server's address, on and live as recorded, to
    another loopback port: its outside address stays."""
    url = api.url(old.host, old.port)
    if not probed:
        me = prov.status().get("Self") or {}
        own.probe_server(key, loop, host=normal_host(old.host), outside=old.port,
                         tailscale_ips=me.get("TailscaleIPs") or (),
                         serves_port=str(loop) in (serve.get("TCP") or {}))
        probed.append(True)
    entry = own.stamped(replace(old, state=State.APPLYING, detail=None),
                        found.created).with_extra(next_target=loop)
    lines = own.new_port_lines(key, found, url, old.target, loop)
    aside = [] if found.is_on else [own.off_line(key)]
    signature = ("new-port", key, json.dumps(entry.to_json(), sort_keys=True), tuple(lines))
    return _Plan(lines, signature, core=True, aside=aside, bind=(found.created,),
                 checked=True,
                 data=dict(rec=rec, key=key, entry=entry, old=old, ts=prov, serve=serve,
                           kind="new-port"))


def _do_new_port(plan: _Plan, act: _Act) -> Outcome:
    """Send the address to the new port. The record says at every moment which config of
    Moxi's may be live: it commits the entry `applying` holding both ports, the old one
    its `target` and the new one its `next_target`; applies the new config over Moxi's own
    only; reads it back; and commits it `on` with the new port alone. Stopped or failed on
    the way, the entry keeps both, and `repair` finishes toward the new port; it goes back
    whole only when Tailscale answered that the apply failed and still shows the old
    config."""
    d = plan.data
    key, ts, old, entry = d["key"], d["ts"], d["old"], d["entry"]
    new_port = entry.next_target
    serve = ts.serve_config(fresh=True)
    if not ts_.only_ours(serve, old, hosts=[old.host], targets=old.targets):
        raise Refused(f"port {old.port} holds config Moxi did not apply: "
                      f"{ts_.describe(ts_.parts(serve, old.port))}",
                      f"moxi tunnel remove {key}, then add it again")
    moved = replace(entry, target=new_port)
    act.commit({key: entry}, retire=[record.origin(entry)])
    _step("new-port-applying")
    applied = False
    try:
        act.changing()
        ts.apply(moved)
        applied = True
        _step("new-port-applied")
        now = ts.serve_config(fresh=True)
        _step("new-port-read")
        if not ts_.matches(now, moved, target=new_port):
            raise ApplyError(f"after the apply, port {entry.port} does not hold what Moxi "
                             f"applied: {ts_.describe(ts_.parts(now, entry.port))}")
    except Exception as exc:  # noqa: BLE001 - every failure goes back or is kept
        _fail_new_port(act, ts, exc, key=key, old=old, applied=applied)
    after = act.commit({key: replace(moved, state=State.ON, detail=None,
                                     applied_at=record.stamp()).with_extra(next_target=None)})
    record.event("add", key, provider=ts.name, port=entry.port, loopback=new_port,
                 old_loopback=old.target)
    return Outcome(api.from_entry(after, key), [api.url(entry.host, entry.port)])


def _fail_new_port(act: _Act, ts: ts_.Tailscale, exc: BaseException, *, key: str,
                   old: Entry, applied: bool) -> NoReturn:
    """A new port's apply that failed: back whole when Tailscale answered that the apply
    itself failed and still shows the old config, else the entry keeps both ports. An
    apply that reported success (`applied`) keeps both whatever the read after it shows."""
    stderr = _reason(exc)
    answered = (not applied and isinstance(exc, ApplyError)
                and not getattr(exc, "timeout", False))
    try:
        now = ts.serve_config(fresh=True)
    except TunnelError:
        now = None
    if answered and now is not None and ts_.matches(now, old):
        act.commit({key: old})
        record.event("rollback", key, provider=ts.name, port=old.port, act="new-port")
        raise ApplyError(stderr) from exc
    cur = act.current(key)
    if cur is not None:
        act.commit({key: replace(cur, detail=stderr)})
    raise ApplyError(stderr, "moxi tunnel repair") from exc


# -- Cloudflare adds and provider switches -------------------------------------------------

def _refuse_newer_cloudflare(rec: Record) -> None:
    """Refuse an act that would change the Cloudflare set while the record holds a
    Cloudflare entry a newer tunnel wrote: `cloudflared.yml` is kept as it is then."""
    names = cf_.newer(rec)
    if names:
        raise Refused(cf_.newer_text(names), "upgrade moxi-tunnel")


def _plan_cloudflare(rec: Record, key: str, target: declare.Target, old: Entry | None,
                     prov: provider.Provider, place: _Place, hostname: str | None) -> _Plan:
    _refuse_newer_cloudflare(rec)
    loop = place.loop
    if old is not None:
        same = hostname is None or cf_.check_hostname(hostname) == normal_host(old.host)
        if not same:
            raise Refused(f"{key} is already on {old.host}",
                          f"moxi tunnel remove {key}, then add it with --hostname {hostname}")
        if (old.state == State.ON and old.form == place.form and old.target == loop
                and prov.live_state(old) is None):
            return _Plan(done=Outcome(api.from_entry(rec, key),
                                      [f"{key} is already on: "
                                       f"{api.url(old.host, old.port)}"]))
        raise Refused(f"{key} is recorded but not ok as it is",
                      f"moxi tunnel repair, or moxi tunnel remove {key}")
    entry = _cloudflare_entry(rec, key, target, prov, place, hostname, old=None)
    url = api.url(entry.host, entry.port)
    lines = [warn.add_question(key, url, entry.exposure),
             f"{key}: Cloudflare {url} to {cf_.service(loop)} ({entry.exposure})",
             *place.lines(entry.host, entry.port)]
    more, _ = warn.add_lines(provider="cloudflare", host=entry.host, url=url,
                             module=target.module, reach=target.reach,
                             exposure=entry.exposure, warned=rec.warned_ct)
    lines += more
    retire = place.retire(entry)
    signature = ("add", key, json.dumps(entry.to_json(), sort_keys=True), tuple(lines),
                 tuple(retire))
    return _Plan(lines, signature, core=True,
                 data=dict(rec=rec, key=key, entry=entry, kind="cloudflare", retire=retire))


def _cloudflare_entry(rec: Record, key: str, target: declare.Target, prov: provider.Provider,
                      place: _Place, hostname: str | None, *, old: Entry | None) -> Entry:
    """The entry an act puts onto Cloudflare, once its hostname and the provider's
    prerequisites pass. A switch passes the `old` entry, which is rewritten in place."""
    if hostname is None:
        raise UsageError("--provider cloudflare needs --hostname H, a hostname you routed "
                         "to your tunnel")
    host = cf_.check_hostname(hostname)
    holder = ports.hostname_holder(host, rec, exclude=key)
    if holder:
        raise Refused(f"{host} is already {holder}'s",
                      f"use another hostname, or moxi tunnel remove {holder}")
    problems = prov.ready(target.reach)
    if problems:
        _refuse_problems(problems, "Cloudflare")
    return _switched(old, reach=target.reach, provider="cloudflare", host=host,
                     port=cf_.PORT, target=place.loop, form=place.form)


def _switched(old: Entry | None, **values) -> Entry:
    """A new `applying` entry, or with `old` (a provider switch) that entry rewritten in
    place: the keys this version doesn't know are kept, and `from` holds the old address."""
    if old is None:
        return Entry(**values, state=State.APPLYING)
    return replace(old, **values, state=State.APPLYING, from_=_from(old), displaced=None,
                   detail=None, applied_at=None)


def _from(old: Entry) -> dict:
    """What a provider switch keeps of the old address while it is under way."""
    return {"provider": old.provider, "host": old.host, "port": old.port,
            "target": old.target, "reach": old.reach, "form": old.form}


def _plan_switch(rec: Record, key: str, target: declare.Target, old: Entry,
                 prov: provider.Provider, place: _Place, *, port: int | None,
                 hostname: str | None) -> _Plan:
    """A provider switch: a remove and an add under one confirmation, the entry rewritten
    in place with `from` holding the old address until it ends."""
    if old.state != State.ON:
        raise Refused(f"{key} is {old.state}, so it can't switch provider now",
                      f"moxi tunnel repair, or moxi tunnel remove {key}")
    _refuse_newer_cloudflare(rec)
    data = dict(rec=rec, key=key, old=old, kind="switch")
    lines: list[str] = []
    if prov.name == "cloudflare":
        ts = provider.get("tailscale")
        serve = ts.serve_config()
        gone = not _hostport_present(serve, old)
        if not gone and not ts_.matches(serve, old):
            raise Refused(f"{key}'s live config on port {old.port} no longer matches what "
                          f"Moxi applied: {ts_.describe(ts_.parts(serve, old.port))}",
                          f"remove it by hand with {_hand_off(old)}, then moxi tunnel "
                          f"remove {key} --forget")
        entry = _cloudflare_entry(rec, key, target, prov, place, hostname, old=old)
        lines += place.lines(entry.host, entry.port)
        data.update(ts=ts, serve=serve, gone=gone)
    else:
        problems = prov.ready(target.reach)
        if problems:
            _refuse_problems(problems, "Tailscale")
        host = prov.host()
        serve = prov.serve_config()
        moxi = ports.moxi_ports(rec, exclude=key)
        foreign = {p: ts_.describe(ts_.parts(serve, p)) for p in ts_.tcp_ports(serve)
                   if p not in moxi}
        funnel = prov.funnel_ports() if target.reach == "public" else None
        choice = place.choose(host, port=port, moxi=moxi, foreign=foreign,
                              funnel_ports=funnel, replace=False)
        entry = _switched(old, reach=target.reach, provider="tailscale", host=host,
                          port=choice.port, target=place.loop, form=place.form)
        lines += [*choice.lines, *place.lines(host, choice.port)]
        data.update(ts=prov, serve=serve, gone=True)
    url = api.url(entry.host, entry.port)
    lines.insert(0, f"{key}: switch {api.url(old.host, old.port)} ({old.provider}) to {url} "
                    f"({entry.provider}, {entry.exposure})")
    lines.insert(0, warn.switch_question(key, old.provider, entry.provider))
    more, ct = warn.add_lines(provider=entry.provider, host=entry.host, url=url,
                              module=target.module, reach=target.reach,
                              exposure=entry.exposure, warned=rec.warned_ct)
    lines += [*more, warn.SWITCH_LINE]
    retire = place.retire(entry)
    data.update(entry=entry, ct=ct, retire=retire)
    signature = ("switch", key, json.dumps(entry.to_json(), sort_keys=True), tuple(lines),
                 tuple(retire))
    return _Plan(lines, signature, core=True, data=data)


def _restore(act: _Act, key: str, old: Entry | None) -> StepFailed | None:
    """Commit `old` back for `key`, a rollback, with a new generation. A Cloudflare entry
    goes back `applying` and is committed `on` only once the step has put its rule in the
    file and started the unit on it; when the step fails it stays `applying` with the
    step's text in `detail`, and the step's failure is returned."""
    if old is not None and old.provider == "cloudflare" and old.state == State.ON:
        going = replace(old, state=State.APPLYING)
        try:
            act.commit({key: going})
        except StepFailed as exc:
            act.commit({key: replace(going, detail=exc.reason)})
            return exc
        act.commit({key: old})
        return None
    try:
        act.commit({key: old})
    except StepFailed as exc:
        return exc
    return None


def _rollback(act: _Act, key: str, old: Entry | None, exc: BaseException, *, kind: str,
              provider_name: str, port: int | None) -> NoReturn:
    """Go back to `before`'s entry for `key` and exit 1 with the failure's text."""
    more = _restore(act, key, old)
    record.event("rollback", key, provider=provider_name, port=port, act=kind)
    text = _reason(exc)
    if more is not None:
        what = ("cloudflared.yml could not be written either" if more.file
                else "the cloudflared unit did not follow either")
        text += f"; going back, {what}: {more.reason}"
    fix = (exc.fix if isinstance(exc, TunnelError) else None) or (
        "moxi tunnel repair" if more is not None else None)
    raise ApplyError(text, fix) from exc


def _do_add_cloudflare(plan: _Plan, act: _Act) -> Outcome:
    d = plan.data
    key = d["key"]
    old = d["rec"].entries.get(key)
    entry = replace(d["entry"], applied_at=record.stamp())
    try:
        act.commit({key: entry}, retire=d["retire"])
        _step("cloudflare-applying")
        act.changing()
        cf_.Cloudflare().apply(entry)
    except Exception as exc:  # noqa: BLE001 - every failure goes back whole
        _rollback(act, key, old, exc, kind="add", provider_name="cloudflare",
                  port=entry.port)
    after = act.commit({key: replace(entry, state=State.ON, detail=None)})
    record.event("add", key, provider="cloudflare", port=entry.port, new_host=entry.host)
    address = api.from_entry(after, key)
    return Outcome(address, [f"{key}: {address.url} ({address.exposure})"])


def _do_switch(plan: _Plan, act: _Act) -> Outcome:
    d = plan.data
    key, old, ts = d["key"], d["old"], d["ts"]
    entry = replace(d["entry"], applied_at=record.stamp())
    to_cloudflare = entry.provider == "cloudflare"
    ts_port = old.port if to_cloudflare else entry.port
    unit = None
    try:
        act.commit({key: entry}, warned=[entry.host] if d["ct"] else [], retire=d["retire"])
    except StepFailed as exc:
        # Onto Cloudflare, the unit must be up before the entry can be on: go back. Off
        # Cloudflare, the rule has left the file and the switch follows the record; only
        # the unit did not, which the act reports.
        if to_cloudflare or exc.file:
            _rollback(act, key, old, exc, kind="switch", provider_name=entry.provider,
                      port=ts_port)
        unit = exc.reason
    _step("switch-applying")
    try:
        if to_cloudflare:
            act.changing()
            cf_.Cloudflare().apply(entry)
            if not d["gone"]:
                act.changing()
                ts.remove(old)
            _step("switch-removed")
            now = ts.serve_config(fresh=True)
            if _hostport_present(now, old):
                raise ApplyError(f"after the removal, port {old.port} still holds "
                                 f"{ts_.describe(ts_.parts(now, old.port))}")
        else:
            act.changing()
            ts.apply(entry)
            _step("switch-applied")
            now = ts.serve_config(fresh=True)
            if not ts_.matches(now, entry):
                raise ApplyError(f"after the apply, port {entry.port} does not hold what "
                                 f"Moxi applied: {ts_.describe(ts_.parts(now, entry.port))}")
    except Exception as exc:  # noqa: BLE001 - every failure goes back or is kept
        _fail_switch(act, ts, exc, key=key, port=ts_port, before_serve=d["serve"], old=old)
    after = act.commit({key: replace(entry, state=State.ON, from_=None, detail=None)})
    record.event("switch", key, provider=entry.provider, port=entry.port,
                 old_host=old.host, new_host=entry.host, old_provider=old.provider,
                 new_provider=entry.provider)
    address = api.from_entry(after, key)
    notes = [f"{key}: {address.url} ({address.exposure}), switched from {old.provider}"]
    if unit:
        notes.append(f"the cloudflared unit did not follow: {unit} (fix: moxi tunnel "
                     "repair)")
        return Outcome(address, notes, codes.ERROR)
    return Outcome(address, notes)


def _fail_switch(act: _Act, ts: ts_.Tailscale, exc: BaseException, *, key: str, port: int,
                 before_serve: Mapping, old: Entry, kind: str = "switch") -> NoReturn:
    """A switch (or a remove of an entry a switch left half way) that failed after its
    first commit: go back whole when Tailscale's side is as `before` had it, else leave
    the entry as it is for `repair` to finish from `from`."""
    try:
        now = ts.serve_config(fresh=True)
    except TunnelError:
        now = None
    if now is not None and ts_.parts(now, port) == ts_.parts(before_serve, port):
        _rollback(act, key, old, exc, kind=kind, provider_name=old.provider, port=port)
    stderr = _reason(exc)
    cur = act.current(key)
    if cur is not None:
        act.commit({key: replace(cur, detail=stderr)})
    raise ApplyError(stderr, "moxi tunnel repair") from exc


# -- remove -------------------------------------------------------------------------------

def remove(text: str, *, ask: Confirm, forget: bool = False) -> Outcome:
    """Turn target `text` off, or with `forget` drop it from the record and leave its
    live config alone. An entry that names a pending copy is undone: nothing of it is
    live, so no provider command runs."""

    def plan() -> _Plan:
        rec = _writable(record.read())
        decls = _declared(rec)
        key = declare.resolve(text, set(decls.targets) | set(rec.entries)
                              | set(_bad_keys(decls)))
        old = rec.entries.get(key)
        if old is None:
            raise Refused(f"{key} has no address to remove")
        if not old.known:
            raise Refused(f"the entry for {key} was {NEWER}", "upgrade moxi-tunnel")
        url = api.url(old.host, old.port)
        core = old.provider == "cloudflare"
        if core:
            _refuse_newer_cloudflare(rec)
        data = dict(rec=rec, key=key, old=old)
        bind = _binds(rec, [key])
        if record.names_pending(old):
            lines = [warn.remove_question(key, None),
                     f"{key}: undo the replace on port {old.port} that has not finished; "
                     "nothing of it is live"]
            return _Plan(lines, ("undo", key, tuple(lines)), core, bind=bind,
                         free=own.is_own(key) and not forget, data=dict(data, kind="undo"))
        ts_old = record.old_tailscale(old)
        if forget:
            lines = [warn.forget_question(key),
                     f"{key}: forget {url}. Tunnel drops it from its record and leaves the "
                     "live config as it is."]
            if old.provider == "tailscale":
                lines.append(f"Remove it by hand later with: {_hand_off(old)}")
            elif ts_old is not None:
                lines.append(_old_stays(ts_old))
            return _Plan(lines, ("forget", key, tuple(lines)), core, bind=bind,
                         data=dict(data, kind="forget"))
        if old.provider == "cloudflare":
            lines = [warn.remove_question(key, url), f"{key}: remove {url}",
                     "Paired devices lose this address."]
            data = dict(data, kind="remove-cloudflare")
            if ts_old is not None:
                more = _plan_old_removal(key, ts_old)
                if more is not None:
                    lines.append(f"Its switch from Tailscale has not finished: its old "
                                 f"Tailscale entry {api.url(ts_old.host, ts_old.port)} is "
                                 "removed too.")
                    data.update(more)
            return _Plan(lines, ("remove", key, tuple(lines)), core, bind=bind, data=data)
        prov = provider.get(old.provider)
        serve = prov.serve_config()
        gone = not _hostport_present(serve, old)
        if not gone and not ts_.matches(serve, old):
            raise Refused(f"{key}'s live config on port {old.port} no longer matches what "
                          f"Moxi applied: {ts_.describe(ts_.parts(serve, old.port))}",
                          f"remove it by hand with {_hand_off(old)}, then moxi tunnel "
                          f"remove {key} --forget; or keep it with moxi tunnel remove "
                          f"{key} --forget")
        lines = [warn.remove_question(key, None if gone else url),
                 f"{key}: remove {url}" + (" (its live config is already gone)" if gone
                                           else "")]
        if not own.is_own(key):
            lines.append("Paired devices lose this address.")
        return _Plan(lines, ("remove", key, gone, tuple(lines)), core, free=own.is_own(key),
                     bind=bind,
                     data=dict(data, kind="remove", ts=prov, serve=serve, gone=gone))

    return _run(plan, _do_remove, ask)


def _old_stays(old: Entry) -> str:
    """The line for a switch's old Tailscale entry that a forget leaves live."""
    return (f"Its switch from Tailscale had not finished, so its old Tailscale entry "
            f"{api.url(old.host, old.port)} may stay live; remove it by hand with: "
            f"{_hand_off(old)}")


def _plan_old_removal(key: str, old: Entry) -> dict | None:
    """For a remove of a Cloudflare entry whose switch from Tailscale has not settled:
    what removing its old Tailscale entry needs, None when that entry is gone, or
    `Refused` when tailscale can't be read or the entry no longer matches."""
    ts = provider.get("tailscale")
    url = api.url(old.host, old.port)
    try:
        serve = ts.serve_config()
    except TunnelError as exc:
        raise Refused(f"{key}'s switch from Tailscale has not finished, and tailscale can't "
                      f"be read to remove its old Tailscale entry {url}: {exc.reason}",
                      f"{exc.fix or 'tailscale status'}, then run this again; or remove it "
                      f"by hand with {_hand_off(old)}, then moxi tunnel remove {key} "
                      "--forget") from None
    if not _hostport_present(serve, old):
        return None
    if not ts_.matches(serve, old):
        raise Refused(f"{key}'s old Tailscale entry on port {old.port}, from a switch that "
                      f"has not finished, no longer matches what Moxi applied: "
                      f"{ts_.describe(ts_.parts(serve, old.port))}",
                      f"remove it by hand with {_hand_off(old)}, then moxi tunnel remove "
                      f"{key}")
    return dict(ts=ts, serve=serve, ts_old=old)


def _do_remove(plan: _Plan, act: _Act) -> Outcome:
    d = plan.data
    key, old, kind = d["key"], d["old"], d["kind"]
    url = api.url(old.host, old.port)
    if kind == "undo":
        act.commit({key: None})
        try:
            got = _settle(old.displaced, provider.get("tailscale"), act, finishing=False)
        except TunnelError as exc:
            got = f"its copy stays pending until moxi tunnel repair: {exc.reason}"
        record.event("remove", key, provider=old.provider, port=old.port, undo=got)
        return Outcome(None, [f"{key}: the replace is undone ({got})"])
    if kind == "forget":
        unit = _drop(act, key, old, kind="forget")
        record.event("forget", key, provider=old.provider, port=old.port, old_host=old.host)
        if old.provider == "tailscale":
            notes = [f"{key}: forgotten; {url} stays live",
                     f"remove it by hand with: {_hand_off(old)}"]
        else:
            notes = [f"{key}: forgotten; its rule has left cloudflared.yml. The tunnel and "
                     "its DNS route in your Cloudflare account are left as they are"]
            ts_old = record.old_tailscale(old)
            if ts_old is not None:
                notes.append(_old_stays(ts_old))
        return _unit_outcome(notes, unit)
    if kind == "remove-cloudflare":
        ts_old = d.get("ts_old")
        unit = _drop(act, key, old, kind="remove", ts=d.get("ts"), ts_old=ts_old,
                     serve=d.get("serve"))
        record.event("remove", key, provider=old.provider, port=old.port, old_host=old.host)
        line = f"{key}: {url} is removed"
        if ts_old is not None:
            line += f", and its old Tailscale entry {api.url(ts_old.host, ts_old.port)}"
        return _unit_outcome([line], unit)
    ts = d["ts"]
    if not d["gone"]:
        act.commit({key: replace(old, state=State.REMOVING)})
        _step("remove-removing")
        try:
            act.changing()
            ts.remove(old)
            _step("remove-removed")
            now = ts.serve_config(fresh=True)
            if _hostport_present(now, old):
                raise ApplyError(f"after the removal, port {old.port} still holds "
                                 f"{ts_.describe(ts_.parts(now, old.port))}")
        except Exception as exc:  # noqa: BLE001 - every failure goes back or is kept
            _fail(act, ts, exc, key=key, ports_=[old.port], before_serve=d["serve"],
                  restore=old, kind="remove")
    act.commit({key: None})
    record.event("remove", key, provider=old.provider, port=old.port, old_host=old.host)
    return Outcome(None, [f"{key}: {url} is removed"])


def _drop(act: _Act, key: str, old: Entry, *, kind: str, ts: ts_.Tailscale | None = None,
          ts_old: Entry | None = None, serve: Mapping | None = None) -> str | None:
    """Take entry `key` out of the record: a Cloudflare remove commits it `removing` first,
    so a crash leaves it `half`; a forget drops it in one commit. With `ts_old`, the old
    Tailscale entry of a switch that has not settled, a remove takes that out too, after
    the rule, by the Tailscale remove's rules. Returns the core's text when a unit act
    failed: the act still completes. A file tunnel can't write rolls the act back, the
    entry kept."""
    unit = None
    try:
        if kind == "remove" and old.provider == "cloudflare":
            act.commit({key: replace(old, state=State.REMOVING)})
            _step("remove-removing")
            act.changing()
            cf_.Cloudflare().remove(old)
    except StepFailed as exc:
        if exc.file:
            _rollback(act, key, old, exc, kind=kind, provider_name=old.provider,
                      port=old.port)
        unit = exc.reason
    if ts is not None and ts_old is not None:
        try:
            act.changing()
            ts.remove(ts_old)
            _step("remove-removed")
            now = ts.serve_config(fresh=True)
            if _hostport_present(now, ts_old):
                raise ApplyError(f"after the removal, port {ts_old.port} still holds "
                                 f"{ts_.describe(ts_.parts(now, ts_old.port))}")
        except Exception as exc:  # noqa: BLE001 - every failure goes back or is kept
            _fail_switch(act, ts, exc, key=key, port=ts_old.port, before_serve=serve or {},
                         old=old, kind=kind)
    try:
        act.commit({key: None})
    except StepFailed as exc:
        if exc.file:
            _rollback(act, key, old, exc, kind=kind, provider_name=old.provider,
                      port=old.port)
        unit = exc.reason
    return unit


def _unit_outcome(notes: list[str], unit: str | None) -> Outcome:
    if unit is None:
        return Outcome(None, notes)
    return Outcome(None, [*notes, f"the cloudflared unit did not follow: {unit} (fix: moxi "
                                  "tunnel repair)"], codes.ERROR)


# -- settling a pending copy --------------------------------------------------------------

def _settle(name: str, ts: ts_.Tailscale, act: _Act, *, finishing: bool) -> str:
    """Settle the pending copy `name` on a fresh read of its port, under `tunnel.lock`.

    1. The port holds the copy as written and nothing beside it. An `applying` entry that
       names the file, when `repair` is `finishing`, finishes the replace: the copy's CLI
       form removes it, then 2. A hand edit made between that read and the removal is lost
       (the CLI has no compare-and-set; the copy holds what the user confirmed). A
       `removing` entry that names it is an undo that has committed: it is dropped and the
       file deleted. With no entry naming it, the file is deleted.
    2. The port holds nothing of the copy, or only Moxi's own entry matching the record:
       the file takes its final name. An `applying` entry goes on as a half add; a
       `removing` one is dropped (undone after the removal ran).
    3. Anything else: tunnel touches neither the live config nor the file, and a naming
       entry stays with `detail` saying the port no longer holds what was confirmed.

    Returns what happened: `deleted`, `renamed`, `finished`, `undone`, `held` or `failed`.
    """
    copy = record.read_copy(name)
    port = int(copy["port"])
    serve = ts.serve_config(fresh=True)
    now = ts_.parts(serve, port)
    rec = record.read()
    naming = [(k, e) for k, e in rec.entries.items() if e.known and e.displaced == name]
    key, entry = naming[0] if naming else (None, None)
    if now == copy["parts"]:
        if entry is None:
            act.changing()
            record.delete_pending(name)
            return "deleted"
        if entry.state == State.REMOVING:
            act.commit({key: None})
            act.changing()
            record.delete_pending(name)
            return "undone"
        if not finishing:
            return _hold(act, key, entry, port)
        try:
            act.changing()
            ts.remove_copy(copy)
            serve = ts.serve_config(fresh=True)
        except Exception as exc:  # noqa: BLE001 - the entry keeps the failure
            act.commit({key: replace(entry, detail=_reason(exc))})
            return "failed"
        now = ts_.parts(serve, port)
        if now:
            return _hold(act, key, entry, port)
        act.changing()
        record.rename_pending(name)
        record.event("replace", key, provider=ts.name, port=port, copy=name)
        return "finished"
    own = (entry is not None and ts_.matches(serve, entry)
           and ts_.only_ours(serve, entry, hosts=[entry.host], targets=entry.targets))
    if not now or own:
        act.changing()
        record.rename_pending(name)
        if entry is not None and entry.state == State.REMOVING:
            act.commit({key: None})
            return "undone"
        return "renamed"
    if entry is None:
        return "held"
    return _hold(act, key, entry, port)


def _hold(act: _Act, key: str, entry: Entry, port: int) -> str:
    detail = f"port {port} no longer holds what the user confirmed"
    if entry.detail != detail:
        act.commit({key: replace(entry, detail=detail)})
    return "held"


# -- repair -------------------------------------------------------------------------------

def repair(*, ask: Confirm) -> Outcome:
    """Bring every recorded entry back to `ok` where tunnel can: settle every pending copy
    first, then re-apply `missing` and `moved` entries on their port and host, move
    `renamed` ones to the machine's new host on their port, and finish `half` ones. Each
    re-apply uses the target's upstream now, unless that clashes with another entry's
    loopback port; an entry it puts on a Unix socket, from `http` or onto a new host, takes
    a new port when the origin it would keep is retired. A target whose `upstream()`
    raises, a `changed` Tailscale entry, a `clash`, an `orphan` and a replace held for the
    user are left and listed. Exits 1 when a provider act failed, 3 when something is left
    for the user, else 0."""

    def plan() -> _Plan:
        rec = _writable(record.read())
        decls = _declared(rec)
        live = _Live()
        states = _states(rec, decls, list(rec.entries), live)
        pending = [d for d in record.listing() if d.pending]
        lines: list[str] = []
        held: list[str] = []
        acts: list[tuple] = []
        ct_hosts: list[str] = []
        ts, host_now, serve, unread = None, None, {}, None
        clash = _clashes(rec, _now(rec, decls))
        #: Where each entry repair acts on goes: the upstream the person says yes to.
        dest: dict[str, Upstream] = {}
        if pending or any(s.entry.provider == "tailscale" or _from_tailscale(s.entry)
                          for s in states):
            unread = live.failed.get("tailscale")
            if unread is None:
                try:
                    ts = live.get("tailscale")
                    host_now = ts.host()
                    serve = ts.serve_config()
                except TunnelError as exc:
                    ts, host_now, serve, unread = None, None, {}, exc
        for d in pending:
            if unread is not None:
                held.append(_unread_line(f"the copy {d.name} on port {d.port}", unread))
                continue
            copy = record.read_copy(d.name)
            naming = [k for k, e in rec.entries.items() if e.displaced == d.name]
            if naming and ts_.parts(serve, d.port) == copy["parts"]:
                lines.append(f"{naming[0]}: finish the replace on port {d.port}")
                lines.append(warn.replace_line(d.port, copy, str(record.final_path(d.name))))
            else:
                lines.append(f"settle the copy {d.name} in {record.displaced_dir()}")
            acts.append(("settle", d.name))
        for s in states:
            e = s.entry
            url = api.url(e.host, e.port)
            if s.check == "half" and e.provider == "tailscale" and record.names_pending(e):
                if unread is not None:
                    held.append(_unread_line(s.target, unread))
                continue
            if unread is not None and s.check == "half" and (
                    e.provider == "tailscale" or _from_tailscale(e)):
                held.append(_unread_line(s.target, unread))
                continue
            moving = (e.provider == "tailscale" and host_now is not None
                      and normal_host(e.host) != host_now
                      and (s.check == "renamed" or (s.check == "half"
                                                    and e.state == State.APPLYING)))
            acting = moving or s.check in ("half", "missing", "moved") or (
                s.check == "changed" and e.known and e.provider == "cloudflare")
            spot = None
            if acting and e.known and e.next_target is not None and s.target in clash:
                held.append(f"{s.target}: left as it is: it is moving to 127.0.0.1:"
                            f"{e.next_target}, and a port of it is also "
                            f"{', '.join(clash[s.target])}'s (fix: "
                            f"{_clash_fix(s.target, clash[s.target], decls)}, then moxi "
                            "tunnel repair)")
                continue
            if acting and e.state != State.REMOVING:
                try:
                    spot = _placement(rec, s.target, e, decls, host=host_now, serve=serve,
                                      keep=s.target in clash)
                except Refused as exc:
                    held.append(f"{s.target}: left as it is: {exc.reason}" +
                                (f" (fix: {exc.fix})" if exc.fix else ""))
                    continue
            if spot is not None:
                dest[s.target] = (spot.form, spot.target)
            if spot is not None and spot.port != e.port:
                new_url = api.url(spot.host, spot.port)
                lines.append(f"{s.target}: move {url} to {new_url}, on {ts_.proxy(spot.target)}")
                lines += spot.lines
                if spot.host != normal_host(e.host):
                    more, ct = warn.add_lines(provider=e.provider, host=spot.host,
                                              url=new_url, module=s.target.split("/")[0],
                                              reach=e.reach, exposure=e.exposure,
                                              warned=rec.warned_ct)
                    lines += [*more, warn.REPAIR_LINE]
                    if ct:
                        ct_hosts.append(spot.host)
                acts.append(("act", s.target, s.check, spot.host, spot.port))
            elif moving:
                new_url = api.url(host_now, e.port)
                lines.append(f"{s.target}: move {url} to {new_url}")
                more, ct = warn.add_lines(provider=e.provider, host=host_now, url=new_url,
                                          module=s.target.split("/")[0], reach=e.reach,
                                          exposure=e.exposure, warned=rec.warned_ct)
                lines += [*more, warn.REPAIR_LINE]
                if ct:
                    ct_hosts.append(host_now)
                acts.append(("act", s.target, s.check, host_now))
            elif s.check in ("half", "missing", "moved") or (
                    s.check == "changed" and e.known and e.provider == "cloudflare"):
                toward = (f", to 127.0.0.1:{e.next_target}" if e.known and e.next_target
                          else "")
                lines.append(f"{s.target}: {s.check}, {s.detail}: put {url} right{toward}")
                acts.append(("act", s.target, s.check))
            elif s.check != "ok":
                held.append(f"{s.target}: {s.check}: {s.detail}" +
                            (f" (fix: {s.fix})" if s.fix else ""))
        agree, why = cf_.agreement(rec)
        if cf_.newer(rec):
            held.append(f"cloudflared: {why} (fix: upgrade moxi-tunnel)")
        elif agree != "ok":
            lines.append(f"cloudflared: {why}: bring it into step with the record")
            acts.append(("step", agree, why))
        if acts:
            lines.insert(0, warn.repair_question(
                sum(1 for one in acts if one[0] in ("act", "settle"))))
        signature = ("repair", tuple(acts), tuple(lines), tuple(sorted(dest.items())))
        data = dict(rec=rec, decls=decls, ts=ts, ct=ct_hosts, held=held, dest=dest)
        if not acts:
            return _Plan(done=Outcome(None, held or ["nothing to repair"],
                                      codes.REFUSED if held else codes.OK))
        keys = [one[1] for one in acts if one[0] == "act"]
        keys += [k for one in acts if one[0] == "settle"
                 for k, e in rec.entries.items() if e.known and e.displaced == one[1]]
        return _Plan(lines, signature, core=True, bind=_binds(rec, keys), data=data)

    return _run(plan, _do_repair, ask)


def _do_repair(plan: _Plan, act: _Act) -> Outcome:
    d = plan.data
    ts: ts_.Tailscale | None = d["ts"]
    notes: list[str] = []
    failed = False
    held = list(d["held"])
    if ts is not None:
        for copy in [c for c in record.listing() if c.pending]:
            got = _settle(copy.name, ts, act, finishing=True)
            notes.append(f"the copy {copy.name}: {got}")
            failed |= got == "failed"
            if got == "held":
                held.append(f"the copy {copy.name} on port {copy.port} is held: the port "
                            "no longer holds what the user confirmed (fix: moxi tunnel "
                            "remove <target> undoes the replace; moxi tunnel add <target> "
                            "--replace then asks again)")
    rec = record.read()
    decls = _declared(rec)
    now = _now(rec, decls)
    clash = _clashes(rec, now)
    if ts is not None:
        serve = ts.serve_config(fresh=True)
        host_now = ts.host()
    for key in sorted(rec.entries):
        e = rec.entries[key]
        if not e.known or e.provider != "tailscale" or ts is None:
            continue
        if key not in decls.targets and key not in _bad_keys(decls):
            continue
        if record.names_pending(e):
            continue
        state = _state(key, e, decls, _bad_keys(decls), now, clash,
                       lambda entry: ts_.live_state(serve, entry, host_now))
        if state.check not in ("half", "missing", "moved", "renamed"):
            continue
        if e.state == State.REMOVING:
            got = _finish_remove(act, ts, key, e)
        elif e.next_target is not None and key in clash:
            got = _keep_both(act, key, e, f"a port of it is also {', '.join(clash[key])}'s")
        else:
            try:
                spot = _placement(record.read(), key, e, decls, host=host_now, serve=serve,
                                  keep=key in clash)
            except Refused as exc:
                got = f"held: left as it is: {exc.reason}" + (
                    f" (fix: {exc.fix})" if exc.fix else "")
            else:
                want = d["dest"].get(key)
                if want is not None and (spot.form, spot.target) != want:
                    got = _keep_both(act, key, e, f"it would go to {ts_.proxy(spot.target)}, "
                                                  f"not {ts_.proxy(want[1])} as was asked")
                else:
                    got = _reapply(act, ts, key, e, spot, ct=spot.host in d["ct"])
        notes.append(f"{key}: {got}")
        failed |= got.startswith("failed")
        if got.startswith("held"):
            held.append(f"{key}: {got}")
        serve = ts.serve_config()
    failed |= _repair_cloudflare(act, ts, decls, notes, held)
    code = codes.ERROR if failed else codes.REFUSED if held else codes.OK
    return Outcome(None, notes + held, code)


def _keep_both(act: _Act, key: str, e: Entry, why: str) -> str:
    """A repair that leaves `e` as it is, every port it holds kept, because where it would
    go is no longer what the person said yes to."""
    detail = f"not repaired: {why}"
    if e.detail != detail:
        act.commit({key: replace(e, detail=detail)})
    return f"failed: {detail} (fix: moxi tunnel repair asks again)"


def _unread_line(what: str, exc: TunnelError) -> str:
    """The held line for something repair leaves while tailscale can't be read."""
    return (f"{what}: left as it is, since tailscale can't be read: {exc.reason}"
            + (f" (fix: {exc.fix}, then moxi tunnel repair)" if exc.fix else ""))


def _from_tailscale(e: Entry) -> bool:
    return record.old_tailscale(e) is not None


def _repair_cloudflare(act: _Act, ts: ts_.Tailscale | None, decls: declare.Declarations,
                       notes: list[str], held: list[str]) -> bool:
    """Repair's Cloudflare part, and its last step. Every Cloudflare entry it acts on is
    committed `applying` first (with the target's loopback port now), the step then runs,
    and they are committed `on` once it has started the unit on a file that holds their
    rules, or left `applying` with the core's text. A `removing` entry is dropped. A
    switch from Tailscale left half way has its old Tailscale entry removed before it is
    `on`, or before it is dropped. Returns True when something failed."""
    rec = record.read()
    if cf_.newer(rec):
        return False  # cloudflared.yml is kept as it is; the plan held it
    now = _now(rec, decls)
    clash = _clashes(rec, now)
    bad = _bad_keys(decls)
    live = _Live()
    fixes: dict[str, Entry] = {}
    drops: dict[str, None] = {}
    failed_early = False
    for key in sorted(rec.entries):
        e = rec.entries[key]
        if not e.known or e.provider != "cloudflare":
            continue
        if key not in decls.targets and key not in bad:
            continue
        state = _state(key, e, decls, bad, now, clash, live)
        if state.check not in ("half", "missing", "moved", "changed"):
            continue
        if ts is None and _from_tailscale(e):
            continue  # its old Tailscale entry can't be read: the plan held it
        if e.state == State.REMOVING:
            got = _finish_switch_from_tailscale(act, ts, key, e)
            if got is not None:
                notes.append(f"{key}: {got}")
                if got.startswith("held"):
                    held.append(f"{key}: {got}")
                failed_early = failed_early or got.startswith("failed")
                continue
            drops[key] = None
            continue
        try:
            spot = _placement(rec, key, e, decls, host=None, serve={}, keep=key in clash)
        except Refused as exc:
            line = f"{key}: held: left as it is: {exc.reason}" + (
                f" (fix: {exc.fix})" if exc.fix else "")
            notes.append(line)
            held.append(line)
            continue
        fixes[key] = replace(e, form=spot.form, target=spot.target, state=State.APPLYING,
                             detail=None)
    failure = None
    if fixes or drops:
        retire = [record.origin(f) for f in fixes.values() if f.form == "http"]
        try:
            act.commit({**fixes, **drops}, retire=retire)
        except StepFailed as exc:
            failure = exc
    _step("repair-cloudflare")
    try:
        _cloudflare_step(act)
        failure = None
    except StepFailed as exc:
        failure = exc
    for key in drops:
        record.event("remove", key, provider="cloudflare", port=cf_.PORT)
        notes.append(f"{key}: removed")
    if failure is not None:
        if fixes:
            act.commit({k: replace(v, detail=failure.reason) for k, v in fixes.items()})
        notes.append(f"cloudflared: {failure.reason} (fix: {failure.fix or 'moxi tunnel '
                     'repair'})")
        return True
    failed = failed_early
    for key, e in fixes.items():
        got = _finish_switch_from_tailscale(act, ts, key, e)
        if got is not None:
            notes.append(f"{key}: {got}")
            failed |= got.startswith("failed")
            if got.startswith("held"):
                held.append(f"{key}: {got}")
            continue
        act.commit({key: replace(e, state=State.ON, from_=None, detail=None,
                                 applied_at=record.stamp())})
        record.event("repair", key, provider="cloudflare", port=e.port, loopback=e.target)
        notes.append(f"{key}: ok on {api.url(e.host, e.port)}")
    return failed


def _finish_switch_from_tailscale(act: _Act, ts: ts_.Tailscale | None, key: str,
                                  e: Entry) -> str | None:
    """For an entry a switch from Tailscale left half way, remove the old Tailscale entry
    while it is still Moxi's. None when there is nothing left of it."""
    old = record.old_tailscale(e)
    if old is None or ts is None:
        return None
    serve = ts.serve_config(fresh=True)
    if not _hostport_present(serve, old):
        return None
    if not ts_.matches(serve, old):
        return (f"held: the old Tailscale entry on port {old.port} no longer matches what "
                f"Moxi applied (fix: {_hand_off(old)}, then moxi tunnel repair)")
    try:
        act.changing()
        ts.remove(old)
        if _hostport_present(ts.serve_config(fresh=True), old):
            raise ApplyError(f"port {old.port} still holds it after the removal")
    except Exception as exc:  # noqa: BLE001 - the entry keeps the failure
        act.commit({key: replace(e, detail=_reason(exc))})
        return f"failed: {_reason(exc)}"
    return None


def _cloudflare_step(act: _Act) -> None:
    """Repair's last act: the Cloudflare step, whether or not it changed a Cloudflare
    entry, so the file, the switch and the unit agree with the record after."""
    try:
        act.changing()
        act.last = cf_.step()
    except StepFailed as exc:
        if exc.record is not None:
            act.last = exc.record
        raise


def _finish_remove(act: _Act, ts: ts_.Tailscale, key: str, e: Entry) -> str:
    serve = ts.serve_config(fresh=True)
    if _hostport_present(serve, e):
        if not ts_.matches(serve, e):
            return (f"held: its live config no longer matches what Moxi applied (fix: "
                    f"{_hand_off(e)}, then moxi tunnel remove {key} --forget)")
        try:
            act.changing()
            ts.remove(e)
            if _hostport_present(ts.serve_config(fresh=True), e):
                raise ApplyError(f"port {e.port} still holds it after the removal")
        except Exception as exc:  # noqa: BLE001 - the entry keeps the failure
            act.commit({key: replace(e, detail=_reason(exc))})
            return f"failed: {_reason(exc)}"
    act.commit({key: None})
    record.event("remove", key, provider=e.provider, port=e.port, old_host=e.host)
    return "removed"


@dataclass(frozen=True)
class _Spot:
    """Where a re-apply puts an entry: its host, port and upstream, the origins its first
    commit retires (the declaration's copy, when the port is chosen), and its plan lines."""

    host: str
    port: int
    form: str
    target: int | str
    copy: tuple[tuple[str, int], ...] = ()
    lines: tuple[str, ...] = ()


def _placement(rec: Record, key: str, e: Entry, decls: declare.Declarations, *,
               host: str | None, serve: Mapping, keep: bool = False) -> _Spot:
    """Where a re-apply of `e` puts it: on `host` (the record's for Cloudflare, or None),
    with its declaration's upstream now (the record's with `keep`, for a clash), on its
    port. A Tailscale entry that goes onto a Unix socket from another form, or onto a new
    host, takes a fresh placement when the origin it would keep is retired. Raises
    `NotReady` or `Refused` when the upstream can't be had."""
    host = normal_host(host or e.host)
    target = decls.targets.get(key)
    form, value = (e.form, e.target) if keep or target is None else declare.upstream(target)
    if form == "unix" and e.provider == "tailscale" and e.reach == "public":
        raise Refused(f"{key} is public and its upstream is a Unix socket, which Funnel "
                      "doesn't forward to", f"moxi tunnel remove {key}")
    spot = _Spot(host=host, port=e.port, form=form, target=value)
    onto = e.form != "unix" or host != normal_host(e.host)
    if e.provider != "tailscale" or form != "unix" or not onto or target is None:
        return spot
    place = _Place(rec, target, form, value)
    if (host, e.port) not in place.retired:
        return spot
    moxi = ports.moxi_ports(rec, exclude=key)
    foreign = {p: ts_.describe(ts_.parts(serve, p)) for p in ts_.tcp_ports(serve)
               if p not in moxi}
    foreign.setdefault(e.port, "this entry's own config")
    choice = place.choose(host, port=None, moxi=moxi, foreign=foreign, funnel_ports=None,
                          replace=False)
    return replace(spot, port=choice.port, copy=tuple(place.copy),
                   lines=tuple(choice.lines))


def _reapply(act: _Act, ts: ts_.Tailscale, key: str, e: Entry, spot: _Spot, *,
             ct: bool) -> str:
    """Apply `e` again at `spot`, and commit it `on`. On its own port it applies only over
    a port that holds nothing or Moxi's own config for it, so no config Moxi has no copy
    of is overwritten; onto a new port it moves (`_move`). An `http` upstream's origin is
    committed into `retired` before the apply."""
    host, target = spot.host, spot.target
    serve = ts.serve_config(fresh=True)
    new = replace(e, host=host, form=spot.form, target=target, port=spot.port,
                  state=State.ON, detail=None, from_=None,
                  applied_at=record.stamp()).with_extra(next_target=None)
    renamed = normal_host(e.host) != normal_host(host)
    warned = [host] if ct and renamed else []
    retire = [*spot.copy, *([record.origin(new)] if new.form == "http" else [])]
    if spot.port != e.port:
        return _move(act, ts, key, e, new, retire=retire, warned=warned)
    if not ts_.only_ours(serve, e, hosts=[e.host, host], targets=[*e.targets, target]):
        detail = (f"port {e.port} holds config Moxi did not apply: "
                  f"{ts_.describe(ts_.parts(serve, e.port))}")
        act.commit({key: replace(e, state=State.APPLYING, detail=detail)})
        return (f"held: {detail} (fix: remove that config by hand, or moxi tunnel remove "
                f"{key})")
    if not ts_.matches(serve, new):
        if e.state != State.APPLYING or retire or warned:
            act.commit({key: replace(e, state=State.APPLYING)}, warned=warned, retire=retire)
            warned = []
        _step("repair-applying")
        try:
            act.changing()
            ts.apply(new)
            serve = ts.serve_config(fresh=True)
            if not ts_.matches(serve, new):
                raise ApplyError(f"after the apply, port {e.port} does not hold what Moxi "
                                 f"applied: {ts_.describe(ts_.parts(serve, e.port))}")
        except Exception as exc:  # noqa: BLE001 - the entry keeps the failure
            cur = act.current(key) or e
            act.commit({key: replace(cur, detail=_reason(exc))})
            return f"failed: {_reason(exc)}"
    act.commit({key: new}, warned=warned)
    if renamed:
        stale = [k for k in ts_.parts(serve, e.port).get("Web", {})
                 if k.rpartition(":")[0] != normal_host(host)]
        record.event("rename", key, provider=e.provider, port=e.port, old_host=e.host,
                     new_host=host, stale=stale)
        line = f"renamed to {api.url(host, e.port)}"
        if stale:
            line += (f"; tailscale still lists {', '.join(stale)} under the old name, "
                     "which no longer reaches this machine")
        return line
    record.event("repair", key, provider=e.provider, port=e.port, loopback=target)
    return f"ok on {api.url(host, e.port)}"


def _move(act: _Act, ts: ts_.Tailscale, key: str, e: Entry, new: Entry, *,
          retire: list[tuple[str, int]], warned: list[str]) -> str:
    """Move `e` to `new`'s port: commit it `applying`, take its old config out, commit it
    `applying` on the new port, apply, then commit it `on`. A crash or a failure at any
    point leaves an `applying` entry that the next repair moves again."""
    serve = ts.serve_config(fresh=True)
    if ts_.parts(serve, new.port):
        return (f"held: port {new.port} is no longer free: "
                f"{ts_.describe(ts_.parts(serve, new.port))} (fix: moxi tunnel repair)")
    live = _hostport_present(serve, e)
    if live and not ts_.matches(serve, e):
        return (f"held: its live config no longer matches what Moxi applied (fix: "
                f"{_hand_off(e)}, then moxi tunnel repair)")
    act.commit({key: replace(e, state=State.APPLYING, detail=None)}, warned=warned,
               retire=retire)
    _step("repair-moving")
    try:
        if live:
            act.changing()
            ts.remove(e)
            if _hostport_present(ts.serve_config(fresh=True), e):
                raise ApplyError(f"port {e.port} still holds it after the removal")
        act.commit({key: replace(new, state=State.APPLYING, applied_at=None)})
        _step("repair-moved")
        act.changing()
        ts.apply(new)
        serve = ts.serve_config(fresh=True)
        if not ts_.matches(serve, new):
            raise ApplyError(f"after the apply, port {new.port} does not hold what Moxi "
                             f"applied: {ts_.describe(ts_.parts(serve, new.port))}")
    except Exception as exc:  # noqa: BLE001 - the entry keeps the failure
        cur = act.current(key) or e
        act.commit({key: replace(cur, detail=_reason(exc))})
        return f"failed: {_reason(exc)}"
    act.commit({key: new})
    record.event("repair", key, provider=e.provider, port=new.port, old_port=e.port,
                 old_host=e.host, new_host=new.host)
    return f"moved to {api.url(new.host, new.port)}"


# -- status -------------------------------------------------------------------------------

def status(*, live: bool = False) -> dict:
    """Every declared or recorded target, then the copies in `displaced/`. With `live`,
    each recorded target also gets its check state."""
    rec = record.read()
    decls = _declared(rec)
    checks = {}
    if live:
        checks = {s.target: s for s in _states(rec, decls, list(rec.entries), _Live())}
    rows = []
    for key in sorted(set(decls.targets) | set(rec.entries)):
        module, _, name = key.partition("/")
        entry = rec.entries.get(key)
        target = decls.targets.get(key)
        row = {"module": module, "name": name,
               "reach": entry.reach if entry else target.reach if target else None,
               "exposure": None, "provider": None, "state": None, "url": None,
               "host": None, "port": None, "form": None, "target": None,
               "retired": None, "change": None, "displaced": None, "applied_at": None,
               "detail": None}
        if entry is not None:
            row.update(exposure=entry.exposure if entry.known else None,
                       provider=entry.provider, state=str(entry.state),
                       url=api.url(entry.host, entry.port) if entry.known else None,
                       host=entry.host, port=entry.port, form=entry.form,
                       target=entry.target,
                       retired=rec.is_retired(entry.host, entry.port) if entry.known
                       else None,
                       change=rec.token(key), displaced=entry.displaced,
                       applied_at=entry.applied_at,
                       detail=entry.detail if entry.known else NEWER)
        if live:
            got = checks.get(key)
            row["check"] = got.check if got else None
            if got and got.check != "ok":
                row["check_detail"] = got.detail
                row["fix"] = got.fix
        rows.append(row)
    copies = []
    for d in record.listing():
        naming = [k for k, e in rec.entries.items() if e.displaced == d.name]
        copies.append({"name": d.name, "port": d.port, "pending": d.pending,
                       "path": str(d.path), "target": naming[0] if naming else None,
                       "settles": "moxi tunnel repair, or moxi tunnel remove of its target"
                       if d.pending else None})
    return {"targets": rows, "displaced": copies}


__all__ = ["CHECKS", "EntryState", "Outcome", "check", "add", "remove", "repair", "status"]
