"""`moxi connector`: the public MCP door for chat apps, from the command line.

    moxi connector enable
    moxi connector disable
    moxi connector status [--json]
    moxi connector check [--json]
    moxi connector log [--days N] [--json]
    moxi connector code [--label NAME] [--identity NAME]
    moxi connector key [--label NAME] --identity NAME
    moxi connector grants [--json]
    moxi connector revoke <id> | --all

`on` sets the switch (the core writes and starts the daemon), then asks the control socket
for up to `ENABLE_WAIT` seconds. With no answer it reads the server's unit once
(`moxi.units.status`): one that isn't running is started again at once
(`moxi.units.restart`); one that runs, or whose state can't be read, is still starting,
says so on stderr (`STILL_STARTING`) and is asked until `STARTING_WAIT` seconds after the
first ask, then started again as hung. Right before a restart it asks once more, so a
server that has just begun to answer is left alone. A restarted server is asked for up to
`RESTART_WAIT` seconds, so an `enable` that ends well leaves a server that answers. One
that answers is never restarted, and there is one restart at most. Then it prints the
next steps.
`off` revokes every grant, then sets the switch false (both steps are `shut`'s, which the
connector's page takes too). `status` shows the address, the
line for an assistant app's instructions while the process serves `startup`, the ports,
the process, each provider with its tools and rows, the grants, the sign-ins whose
facilitate switch is on and whether the facilitate reminder is your own, the last call
and every row of the doctor that isn't ok. `check` is the one networked check: a probe of
the public address through the edge, run only when typed. `log` prints the call log. `code`
mints a one-time sign-in code through the running process, behind the mint gate: each
installed provider's gate checks this shell first, then the process checks the caller
again before it mints; `--identity` names the identity the sign-in acts as, and `--label`
names the sign-in, which decides whether it takes up the facilitate switch of an earlier
one; after the code it says what the label brings. `key` mints a
bearer key behind the same gate, for an app that takes a key in place of a sign-in; it
names its identity and is printed once. `grants` lists the sign-ins and keys the grants
file keeps, with each one's kind, app and identity; `revoke` revokes one, or every one
with `--all`, which also drops every client, so each app needs the connector added again.
Both read and write the grants file itself, so they work with the process up or down.

Exit codes: 0 ok; 1 the check failed, or a step went wrong (`enable` whose server doesn't
answer once started again); 2 usage; 3 refused (the
connector is off, has no address, or its process doesn't answer). `code` and `key` exit 77
when the mint gate refuses or no gate is installed, naming the check that failed, or when
the process refuses the identity; 3 when the process refuses the address or the label (a
label left out, or one that differs only in case, while a label's setting could be lost);
and 75 when the connector is off or its process doesn't answer. With `--json` a refusal prints
`{"error": ..., "fix": ...}`.

Verbs are kept by name in `VERBS`, each `fn(args, out) -> int`, with their arguments added
in `_parser`.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any, TextIO

from moxi import exit as codes
from moxi import times
from moxi.config import ConfigError

from . import calllog, checks, doctor, facilitate, instructions, probe, shut, startup
from . import origin as origins

MODULE = "connector"
TARGET = doctor.TARGET
#: Where Claude takes the address.
ADD_IN_CLAUDE = "Claude's Settings, Connectors, Add custom connector"
#: Where an app takes the address.
ADD_IN_APP = ("the app's connector settings; in Claude, Settings, Connectors, Add custom "
              "connector")


class Refused(Exception):
    """A verb that can't go ahead: `reason`, and the command that fixes it."""

    def __init__(self, reason: str, fix: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.fix = fix


# -- the switch ------------------------------------------------------------------------------

def _set_switch(*, enabled: bool, by: str) -> list[str]:
    """Set `enabled` through `moxi.config.set`, which writes and applies the daemon's
    units. Returns the lines the core printed while it applied them."""
    from moxi import config

    lines = io.StringIO()
    with contextlib.redirect_stdout(lines):
        if enabled:
            config.set_value(MODULE, "enabled", value=True, by=by)
        else:
            shut.switch_off(by=by)
    return [line for line in lines.getvalue().splitlines() if line.strip()]


REVOKED_ALL = ("Every grant is revoked, so the next sign-in needs a code from moxi "
               "connector code.")


def _store():
    from . import grants, settings

    return grants.Store(days=int(settings.load()["refresh_days"]))


def _revoke_row(**fields: Any) -> None:
    try:
        calllog.event(calllog.CallLog(), "revoke", **fields)
    except Exception as exc:  # noqa: BLE001 - the revoke stands without its row
        print(f"The revoke couldn't be written to the call log: {exc}", file=sys.stderr)


def revoke_every_grant() -> str | None:
    """Revoke every grant in the grants file (`shut.revoke_every_grant`), before `disable`
    sets the switch false, so no grant stays valid behind a port nothing holds. Returns
    the line `disable` prints about it. Raises when the file can't be written."""
    done = shut.revoke_every_grant(by="disable")
    if done.row_error is not None:
        print(f"The revoke couldn't be written to the call log: {done.row_error}",
              file=sys.stderr)
    return REVOKED_ALL


#: Seconds `enable` asks the control socket for an answer before it reads the server's
#: unit; seconds from that first ask it waits for a server whose unit runs (or can't be
#: read) before it takes it as hung; and seconds it asks once it has started it again.
ENABLE_WAIT = 5.0
STARTING_WAIT = 30.0
RESTART_WAIT = 30.0
#: How often it asks again in those times.
ASK_EVERY = 0.1
#: The line `enable` prints first when it started the server again.
STARTED_AGAIN = "The connector's server was started again."
#: The line `enable` prints to stderr while it waits for a server whose unit runs.
STILL_STARTING = "The connector's server is still starting."
#: The line of an `enable` whose server didn't answer after it was started again.
STILL_DOWN = "The connector's server doesn't answer, though it was started again."


def _now() -> float:
    """The clock `enable` waits by, in seconds (monotonic)."""
    import time

    return time.monotonic()


def _sleep(seconds: float) -> None:
    import time

    time.sleep(seconds)


def _answers(within: float) -> bool:
    """Whether the server answers `status` on the control socket within `within`
    seconds. It asks at least once, also when `within` is 0 or less."""
    from moxi import ipc

    deadline = _now() + within
    while True:
        left = deadline - _now()
        try:
            checks.ask("status", wait=max(0.1, min(checks.ASK_WAIT, left)))
        except ipc.IpcError:
            pass
        else:
            return True
        if _now() >= deadline:
            return False
        _sleep(ASK_EVERY)


def _unit_runs() -> bool:
    """Whether the server's unit runs, as the core's `moxi.units.status` reads it once;
    True also when its state can't be read (`unknown`), so that a server that may still
    be starting isn't ended."""
    from . import listen

    return listen.server_unit_state() in ("active", "unknown")


def _restart() -> list[str]:
    """Start the connector's server again, once. Returns what the restart said."""
    from moxi import units

    try:
        acted = units.restart(MODULE, ["server"])
    except Exception as exc:  # noqa: BLE001 - said, and enable ends in 1
        return [f"connector/server: the restart failed: {exc}"]
    return [line for one in acted for line in one.lines if line.strip()]


def _on(args, out: TextIO) -> int:
    said = _set_switch(enabled=True, by="moxi connector enable")
    begun = _now()
    restarted = False
    answered = _answers(ENABLE_WAIT)
    if not answered and _unit_runs():
        print(STILL_STARTING, file=sys.stderr)
        answered = _answers(begun + STARTING_WAIT - _now())
    if not answered and not _answers(0):
        lines = _restart()
        if not _answers(RESTART_WAIT):
            for line in said:
                print(line, file=out)
            for line in lines:
                print(line, file=sys.stderr)
            print(STILL_DOWN, file=sys.stderr)
            print("  fix: moxi doctor connector", file=sys.stderr)
            return codes.ERROR
        restarted = True
    if restarted:
        print(STARTED_AGAIN, file=out)
    for line in said:
        print(line, file=out)
    snap = doctor.take(ask=_no_ask)
    print("The connector is on.", file=out)
    if snap.origin is None:
        print("Next:", file=out)
        print(f"  1. moxi tunnel add {TARGET}", file=out)
        print("  2. moxi connector status, which shows the URL to paste into "
              f"{ADD_IN_APP}", file=out)
        return codes.OK
    print(f"Paste this URL into {ADD_IN_APP}:", file=out)
    print(f"  {snap.origin.resource}", file=out)
    warning = snap.origin.port_warning()
    if warning:
        print(warning, file=out)
    return codes.OK


def _off(args, out: TextIO) -> int:
    code = codes.OK
    try:
        said = revoke_every_grant()
    except Exception as exc:  # noqa: BLE001 - said, and the switch still goes off
        print(f"The grants couldn't be revoked: {exc}", file=sys.stderr)
        print("  fix: moxi connector revoke --all", file=sys.stderr)
        code = codes.ERROR
    else:
        if said:
            print(said, file=out)
    for line in _set_switch(enabled=False, by="moxi connector disable"):
        print(line, file=out)
    print("The connector is off.", file=out)
    address = doctor.take(ask=_no_ask).address
    if address is not None and getattr(address, "state", None) is not None:
        print(f"The tunnel entry {TARGET} stays until moxi tunnel remove {TARGET}.",
              file=out)
    return code


def _no_ask(method: str, params: object = None) -> object:
    from moxi import ipc

    raise ipc.NotServing("not asked")


# -- status ----------------------------------------------------------------------------------

def _status(args, out: TextIO) -> int:
    snap = doctor.take()
    rows = doctor.build(snap)
    if args.json:
        print(json.dumps(_status_json(snap, rows), indent=2), file=out)
        return codes.OK
    if not snap.switch:
        print("The connector is off; moxi connector enable turns it on.", file=out)
    if snap.origin is not None:
        print(f"URL: {snap.origin.resource}   (paste into {ADD_IN_APP})", file=out)
    else:
        print(f"URL: none yet; moxi tunnel add {TARGET} gives one", file=out)
    answer = snap.answer
    if answer is not None and _serves_startup(answer):
        print("For an assistant app's instructions, word for word:", file=out)
        print(f"  {startup.MEMORY_LINE}", file=out)
    print(f"loopback port: {snap.port}", file=out)
    if answer is None:
        if snap.switch:
            print(f"process: doesn't answer ({snap.error})", file=out)
    else:
        print(f"process: answers, pid {answer.get('pid')}", file=out)
        served = {t["name"]: t["provider"] for t in answer.get("tools") or ()
                  if isinstance(t, dict)}
        if not answer.get("providers"):
            print("providers: none", file=out)
        for entry in answer.get("providers") or ():
            tools = [t for t in entry.get("tools") or ()
                     if served.get(t) == entry.get("module")]
            line = f"provider {entry.get('module')}: {entry.get('state')}"
            if entry.get("why"):
                line += f" ({entry['why']})"
            print(line, file=out)
            if tools:
                print(f"  tools: {', '.join(tools)}", file=out)
        withheld = [str(name) for name in answer.get("withheld") or ()]
        if withheld:
            print(f"withheld: {', '.join(withheld)}", file=out)
        for name, level, text in answer.get("rows") or ():
            print(f"  {name}: {level}: {text}", file=out)
        _print_instruction_status(answer.get("instructions") or (), out)
        if "instructions" in (answer.get("unread") or ()):
            print("instructions: not read: the targets took too long to read", file=out)
    if snap.grants is not None:
        print(f"grants: {snap.grants.count}"
              + (f", {snap.grants.stale} stale" if snap.grants.stale else ""), file=out)
        for r in snap.grants.rows:
            if r.get("state") == "live":
                print(f"  {_grant_line(r)}", file=out)
    level, text = _facilitate_row(snap)
    print(f"facilitate: {text}" if level == "ok" else f"{level}: facilitate: {text}",
          file=out)
    call = snap.last_call
    if call is not None:
        print(f"last call: {times.moment(call.get('at'), show_seconds=True)} "
              f"{call.get('route')} {call.get('status')}"
              + (f" {call['tool']}" if call.get("tool") else ""), file=out)
    for row in rows:
        if row.state in ("warn", "fail"):
            print(f"{row.state}: {row.name}: {row.detail}", file=out)
            if row.fix:
                print(f"  fix: {row.fix}", file=out)
    return codes.OK


def _print_instruction_status(rows, out: TextIO) -> None:
    """Print active and pending metadata for each instruction target in `rows`."""
    for row in rows:
        if not isinstance(row, dict):
            continue
        target = row.get("target")
        if not isinstance(target, str):
            continue
        for state in ("active", "pending"):
            value = row.get(state)
            prefix = f"instructions {target} {state}:"
            if value is None:
                print(f"{prefix} none", file=out)
            elif isinstance(value, dict) and isinstance(value.get("error"), str):
                print(f"{prefix} error {value['error']}", file=out)
            elif isinstance(value, dict):
                print(f"{prefix} version {value.get('version')}; modified "
                      f"{times.moment(value.get('modified'))}; {value.get('chars')} chars",
                      file=out)


def _serves_startup(answer: dict[str, Any]) -> bool:
    """Whether the process's status answer lists the connector's own `startup`."""
    return any(isinstance(t, dict) and t.get("name") == startup.TOOL_NAME
               and t.get("provider") == startup.OWNER for t in answer.get("tools") or ())


def _facilitate_row(snap: doctor.Snapshot) -> tuple[str, str]:
    """The facilitate row, read from the switch file, the grants file and the setting
    `facilitate.reminder` here, so it shows whether the process answers or not; its switch
    part is off while the answering process withholds `facilitate`."""
    from . import settings

    withheld = snap.answer is not None and facilitate.TOOL_NAME in (
        snap.answer.get("withheld") or ())
    try:
        reminder = settings.load()[facilitate.REMINDER_KEY]
    except ConfigError:
        reminder = ""
    return facilitate.status_row(facilitate.Switches().view(),
                                 snap.grants.rows if snap.grants is not None else (),
                                 withheld=withheld, reminder=reminder)


def _status_json(snap: doctor.Snapshot, rows) -> dict[str, Any]:
    level, text = _facilitate_row(snap)
    return {
        "enabled": snap.switch,
        "url": snap.origin.resource if snap.origin else None,
        "origin": snap.origin.url if snap.origin else None,
        "source": snap.source,
        "port": snap.port,
        "process": snap.answer,
        "process_error": snap.error if snap.answer is None else None,
        "grants": asdict(snap.grants) if snap.grants is not None else None,
        "last_call": snap.last_call,
        "last_check": snap.last_check,
        "facilitate": {"state": level, "detail": text},
        "rows": [{"name": r.name, "state": r.state, "detail": r.detail, "fix": r.fix}
                 for r in rows],
    }


# -- check -----------------------------------------------------------------------------------

def _check(args, out: TextIO, *, fetch: probe.Fetch | None = None) -> int:
    from moxi import ipc

    snap = doctor.take()
    if not snap.switch:
        raise Refused("the connector is off", "moxi connector enable")
    if snap.answer is None:
        raise Refused(f"the connector's process doesn't answer: {snap.error}",
                      checks.silence_fix(snap.silence or "broken"))
    url = snap.answer.get("url")
    if not url:
        raise Refused("the connector has no public address", f"moxi tunnel add {TARGET}")
    found = origins.parse(url)

    def ask(method: str, params: object) -> object:
        return checks.ask(method, params)

    try:
        done = probe.check(found, ask=ask, fetch=fetch or probe.fetch, provider=snap.edge)
    except ipc.IpcError as exc:
        raise Refused(f"the connector stopped answering during the check: {exc}",
                      checks.silence_fix(checks.silence(exc))) from None
    steps, passed = done.steps, done.passed
    if done.row_error is not None:
        print(f"The check's result couldn't be written to the call log: {done.row_error}",
              file=sys.stderr)
    if args.json:
        print(json.dumps({"url": found.url, "passed": passed,
                          "steps": [asdict(s) for s in steps]}, indent=2), file=out)
    else:
        for s in steps:
            mark = "note" if s.name == "note" else ("pass" if s.passed else "FAIL")
            print(f"{mark}: {s.text}", file=out)
        print("The check passed." if passed else "The check failed.", file=out)
    return codes.OK if passed else codes.ERROR


# -- log -------------------------------------------------------------------------------------

def _log(args, out: TextIO) -> int:
    if args.days < 1:
        raise Refused("--days takes a whole number of days, 1 or more")
    for row in calllog.read_rows(days=args.days):
        if args.json:
            print(json.dumps(row, sort_keys=True), file=out)
        else:
            print(f"{times.moment(row.get('at', '?'), show_seconds=True)} "
                  f"{row.get('kind', '?')} {calllog.detail(row)}"
                  .rstrip(), file=out)
    return codes.OK


# -- code ------------------------------------------------------------------------------------

#: The exit of a mint the gate refused: not permitted.
NOPERM = 77


def _local_gates() -> list[tuple[str, Any]]:
    """The mint gates of the providers installed here, each with its module: what the
    verb's own shell check runs. Importing a provider runs none of its start."""
    from .providers import load

    return [(e.module, e.provider.gate) for e in load()
            if e.provider is not None and e.provider.gate is not None]


def _refused_row(**fields: Any) -> None:
    try:
        calllog.event(calllog.CallLog(), "code-refused", **fields)
    except Exception as exc:  # noqa: BLE001 - the refusal stands without its row
        print(f"The refusal couldn't be written to the call log: {exc}", file=sys.stderr)


def _mint(name: str, method: str, params: dict[str, Any], env: dict[str, str]
          ) -> tuple[int, dict[str, Any] | None]:
    """Ask the process to mint through `method`, behind the mint gate: each installed
    provider's shell check runs first, here. The exit and the answer, None on a refusal
    (said on stderr)."""
    from moxi import ipc

    from . import codes as mint
    from . import settings

    what = "key" if method == "mint_key" else "code"
    gates = _local_gates()
    if not gates:
        _refused_row(check="gate", refusal=mint.NO_GATE_TEXT)
        print(f"{name}: {mint.NO_GATE_TEXT}", file=sys.stderr)
        return NOPERM, None
    for module, gate in gates:
        try:
            said = gate.shell(env)
        except Exception as exc:  # noqa: BLE001 - a check that fails never lets a mint through
            said = (f"The mint gate of {module} failed in this shell "
                    f"({type(exc).__name__}), so no {what} is minted.")
        if said is not None:
            _refused_row(check="shell", module=module, refusal=str(said))
            print(f"{name}: {said}", file=sys.stderr)
            return NOPERM, None
    if not settings.enabled():
        print(f"{name}: the connector is off, so it can't mint a {what}.", file=sys.stderr)
        print("  fix: moxi connector enable", file=sys.stderr)
        return codes.TEMPFAIL, None
    try:
        got = checks.ask(method, params)
    except ipc.RpcError as exc:
        print(f"{name}: {exc.message}", file=sys.stderr)
        check = exc.data.get("check") if isinstance(exc.data, dict) else None
        if check == "address":
            print(f"  fix: moxi tunnel add {TARGET}", file=sys.stderr)
            return codes.REFUSED, None
        if check == "label":
            return codes.REFUSED, None
        if exc.code == mint.BAD_PARAMS:
            return codes.USAGE, None
        return (NOPERM if exc.code in (mint.REFUSED, mint.NO_GATE) else codes.ERROR), None
    except ipc.IpcError as exc:
        print(f"{name}: the connector's process doesn't answer ({exc}), so no {what} is "
              "minted.", file=sys.stderr)
        print(f"  fix: {checks.silence_fix(checks.silence(exc))}", file=sys.stderr)
        return codes.TEMPFAIL, None
    if not isinstance(got, dict) or not isinstance(got.get(what), str):
        print(f"{name}: the connector answered something that isn't a {what}.",
              file=sys.stderr)
        return codes.ERROR, None
    return codes.OK, got


def _identity_arg(name: str, identity: str | None) -> bool:
    """Whether `identity` (None for none given) is a name an identity can have; said on
    stderr when it isn't."""
    from . import codes as mint
    from .provider import check_identity_name

    if identity is None or check_identity_name(identity) is not None:
        return True
    print(f"{name}: {mint.BAD_IDENTITY}", file=sys.stderr)
    return False


#: What a sign-in from a code that names no identity acts as.
ACTS_AS_APP = ("This sign-in will act as its app's own identity (chatgpt-app, gemini-app, "
               "grok-app or other-app), or as the default identity when the app is Claude.")
#: What a key's verb says beside the key.
KEY_GIVE = ("Give it to the app as its bearer token (Authorization: Bearer ...). Moxi keeps "
            "only its hash; it can't show it again.")


def _code(args, out: TextIO, *, source_env: dict[str, str] | None = None) -> int:
    import os

    from . import codes as mint

    env = dict(os.environ if source_env is None else source_env)
    name = "moxi connector code"
    if not _identity_arg(name, args.identity):
        return codes.USAGE
    params: dict[str, Any] = {"label": mint.clean_label(args.label)}
    if args.identity is not None:
        params["identity"] = args.identity
    exit_code, got = _mint(name, "mint_code", params, env)
    if got is None:
        return exit_code
    until = times.clock(float(got.get("expires") or 0), show_seconds=True)
    print(got["code"], file=out)
    label = f", label {got['label']}" if got.get("label") else ""
    print(f"It works once, until {until}{label}.", file=out)
    print(mint.USE_IT, file=out)
    identity = got.get("identity")
    print(f"This sign-in will act as {identity}." if isinstance(identity, str)
          else ACTS_AS_APP, file=out)
    _print_label_lines(out, label=got.get("label"), kind="sign-in",
                       identity=identity if isinstance(identity, str) else None)
    return codes.OK


def _print_label_lines(out: TextIO, *, label: Any, kind: str, identity: str | None) -> None:
    """Print what the new grant's label brings (`facilitate.mint_lines`), read from the
    switch file and the grants file here. A file that can't be read prints nothing."""
    try:
        store = _store()
        lines = facilitate.mint_lines(
            facilitate.Switches().view(), store.view()["grants"],
            label=label if isinstance(label, str) else None, kind=kind,
            identity=identity, now=store.clock(), days=store.days)
    except Exception:  # noqa: BLE001 - the code stands without these lines
        return
    for line in lines:
        print(line, file=out)


def _key(args, out: TextIO, *, source_env: dict[str, str] | None = None) -> int:
    import os

    from . import codes as mint

    env = dict(os.environ if source_env is None else source_env)
    name = "moxi connector key"
    if args.identity is None:
        print(f"{name}: {mint.KEY_NEEDS_IDENTITY}", file=sys.stderr)
        return codes.USAGE
    if not _identity_arg(name, args.identity):
        return codes.USAGE
    exit_code, got = _mint(name, "mint_key", {"label": mint.clean_label(args.label),
                                              "identity": args.identity}, env)
    if got is None:
        return exit_code
    print(got["key"], file=out)
    print(KEY_GIVE, file=out)
    print(f"This key will act as {got.get('identity') or args.identity}.", file=out)
    _print_label_lines(out, label=got.get("label"), kind="key",
                       identity=got.get("identity") or args.identity)
    return codes.OK


# -- grants and revoke -----------------------------------------------------------------------

def _grants(args, out: TextIO) -> int:
    import time

    from . import grants

    store = _store()
    snap_origin = doctor.take(ask=_no_ask).origin
    rows = grants.listing(store.view(), resource=snap_origin.resource if snap_origin else None,
                          now=time.time(), days=store.days)
    if args.json:
        print(json.dumps(rows, indent=2), file=out)
        return codes.OK
    if not rows:
        print("No grants. A sign-in from an app, or moxi connector key, makes one.",
              file=out)
        return codes.OK
    for r in rows:
        print(_grant_line(r), file=out)
    stale = [r for r in rows if r["stale"]]
    if stale:
        keys = sum(1 for r in stale if r.get("kind") == "key")
        print(doctor.stale_lines(doctor.Grants(len(rows), len(stale), stale_keys=keys)),
              file=out)
    return codes.OK


def _grant_line(r: dict[str, Any]) -> str:
    """One grant of `grants.listing`, as `grants` and `status` print it."""
    state = r["state"] + (", stale" if r["stale"] else "")
    return (f"{r['id']}  {r['label'] or '-'}  client {r['client_name'] or r['client']}  "
            f"made {times.moment(r['made']) if r['made'] else 'never'}  "
            f"used {times.moment(r['used']) if r['used'] else 'never'}  {state}  "
            f"{r.get('kind') or 'sign-in'}  app {r.get('app') or '-'}  "
            f"identity {r.get('identity') or '-'}")


def _revoke(args, out: TextIO) -> int:
    store = _store()
    if args.all:
        count = store.revoke_all(by="cli", drop_clients=True) if store.exists() else 0
        _revoke_row(all=True, by="cli", count=count)
        print(f"Every grant and key is revoked ({count} live) and every client is dropped. "
              "In each app, remove the connector and add it again.", file=out)
        return codes.OK
    if not args.id:
        raise Refused("name a grant, or give --all", "moxi connector grants")
    if not store.exists() or not store.revoke(args.id, by="cli"):
        raise Refused(f"there is no grant {args.id}", "moxi connector grants")
    _revoke_row(grant=args.id, by="cli")
    print(f"Grant {args.id} is revoked; the next call with its tokens is answered 401.",
          file=out)
    return codes.OK


# -- instructions ---------------------------------------------------------------------------

def _instruction_identifier(args) -> str | None:
    identifier = getattr(args, "identifier", None)
    if identifier is not None and instructions.check_identifier(identifier) is None:
        raise Refused("the identifier is invalid", "use 1 to 64 lowercase ASCII letters, "
                      "digits and internal hyphens")
    return identifier


def _target_name(identifier: str | None) -> str:
    return "global" if identifier is None else f"identifier {identifier}"


def _instructions_propose(args, out: TextIO) -> int:
    identifier = _instruction_identifier(args)
    try:
        snapshot = instructions.propose(Path(args.file), identifier)
    except instructions.InstructionError as exc:
        raise Refused(f"the proposal was refused ({exc.reason})", "save a nonempty UTF-8, "
                      "LF-only, BOM-free file whose scan is unchanged") from None
    except OSError as exc:
        raise Refused(f"the proposal could not be written ({type(exc).__name__})") from None
    _instruction_event("instructions-proposed", identifier, version=snapshot.version,
                       chars=snapshot.chars, outcome="pending")
    print(f"Pending {_target_name(identifier)} instructions: {snapshot.version}", file=out)
    print(f"modified {times.moment(snapshot.modified.timestamp())}, "
          f"{snapshot.chars} characters", file=out)
    return codes.OK


def _instruction_event(kind: str, identifier: str | None, **fields: Any) -> None:
    """Write a metadata-only instruction event when the call log is available."""
    try:
        calllog.event(calllog.CallLog(), kind, **instructions.target_fields(identifier),
                      **fields)
    except Exception:  # noqa: BLE001 -- the operation stands without its log row
        pass


def _instructions_accept(args, out: TextIO, *, source_env: dict[str, str] | None = None
                         ) -> int:
    import os

    from moxi import ipc

    from . import settings

    identifier = _instruction_identifier(args)
    env = dict(os.environ if source_env is None else source_env)
    gates = _local_gates()
    if not gates:
        _instruction_event("instructions-refused", identifier, check="gate",
                           outcome="no-gate")
        print(f"moxi connector instructions accept: {instructions.NO_GATE_TEXT}",
              file=sys.stderr)
        return NOPERM
    for module, gate in gates:
        try:
            said = gate.shell(env)
        except Exception:  # noqa: BLE001 -- a failed gate always refuses
            said = f"The activation gate of {module} failed, so instructions stay pending."
        if said is not None:
            _instruction_event("instructions-refused", identifier, check="shell",
                               module=module, outcome="refused")
            print(f"moxi connector instructions accept: {said}", file=sys.stderr)
            return NOPERM
    if not settings.enabled():
        _instruction_event("instructions-refused", identifier, check="connector",
                           outcome="off")
        print("moxi connector instructions accept: the connector is off, so instructions "
              "cannot be activated.", file=sys.stderr)
        return codes.TEMPFAIL
    params = {"identifier": identifier, "version": args.version} if identifier is not None \
        else {"global": True, "version": args.version}
    try:
        got = checks.ask("instructions_accept", params)
    except ipc.RpcError as exc:
        print(f"moxi connector instructions accept: {exc.message}", file=sys.stderr)
        return NOPERM if exc.code in (instructions.REFUSED, instructions.NO_GATE) \
            else codes.ERROR
    except ipc.IpcError as exc:
        _instruction_event("instructions-refused", identifier, check="connector",
                           outcome="unavailable")
        print(f"moxi connector instructions accept: the connector's process does not "
              f"answer ({exc}).", file=sys.stderr)
        return codes.TEMPFAIL
    if not isinstance(got, dict) or got.get("version") != args.version:
        print("moxi connector instructions accept: the connector returned an invalid "
              "activation result.", file=sys.stderr)
        return codes.ERROR
    print(f"Activated {_target_name(identifier)} instructions: {args.version}", file=out)
    return codes.OK


def _instructions(args, out: TextIO) -> int:
    if args.instructions_verb == "propose":
        return _instructions_propose(args, out)
    return _instructions_accept(args, out)


# -- the parser and the dispatch -------------------------------------------------------------

VERBS: dict[str, Callable[[argparse.Namespace, TextIO], int]] = {
    "enable": _on, "disable": _off, "status": _status, "check": _check, "log": _log,
    "code": _code, "grants": _grants, "revoke": _revoke,
    "instructions": _instructions, "key": _key,
}


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog, description="The public MCP door for chat apps: turn it on and off, "
                               "see its state, check its address, read its log, mint a "
                               "sign-in code or a key, list and revoke grants.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    verbs.add_parser("enable", help="turn the connector on",
                     description="Set the switch; the core writes and starts the daemon. "
                                 "A server that doesn't answer within 5 s is started "
                                 "again when its unit isn't running; one whose unit runs "
                                 "is given 30 s to answer, then started again. A server "
                                 "started again is given 30 s more. Prints the next "
                                 "steps.")
    verbs.add_parser("disable", help="revoke every grant and turn the connector off",
                     description="Revoke every grant, so the next sign-in needs a code, "
                                 "then set the switch false. The tunnel entry stays.")
    p = verbs.add_parser("status", help="the address, the process, the providers",
                         description="The URL, the ports, each provider with its tools and "
                                     "rows, the grants, the last call and every warning.")
    p.add_argument("--json", action="store_true", help="print JSON")
    p = verbs.add_parser("check", help="probe the public address through the edge",
                         description="Ask the public address for the metadata with "
                                     "Claude's user agent, and check the request reached "
                                     "this connector; then check an unsigned call is "
                                     "answered 401.")
    p.add_argument("--json", action="store_true", help="print JSON")
    p = verbs.add_parser("log", help="the call log",
                         description="The call log's rows, oldest first.")
    p.add_argument("--days", type=int, default=1, metavar="N",
                   help="today and the N-1 days before (default 1)")
    p.add_argument("--json", action="store_true", help="one JSON object per line")
    p = verbs.add_parser("code", help="a one-time sign-in code, for a sign-in you started",
                         description="Mint a one-time code for the sign-in page the app "
                                     "opened. It works once, for 5 minutes. Only your own "
                                     "terminal, outside every agent session, can mint one.")
    p.add_argument("--label", metavar="NAME",
                   help="a name for the sign-in, shown by moxi connector grants")
    p.add_argument("--identity", metavar="NAME",
                   help="the identity the sign-in acts as (default: its app's own, or "
                        "the default identity for Claude)")
    p = verbs.add_parser("key", help="a bearer key, for an app that takes a key",
                         description="Mint a bearer key for an app that takes one in place "
                                     "of a sign-in. It is printed once, acts as the "
                                     "identity it names, and lasts until refresh_days pass "
                                     "with no use, the address changes or it is revoked. Only "
                                     "your own terminal, outside every agent session, can "
                                     "mint one.")
    p.add_argument("--label", metavar="NAME",
                   help="a name for the key, shown by moxi connector grants")
    p.add_argument("--identity", metavar="NAME", help="the identity the key acts as")
    p = verbs.add_parser("grants", help="the sign-ins and keys the connector keeps",
                         description="Each grant: id, label, client name, when made and "
                                     "last used, whether it is stale, its kind (sign-in or "
                                     "key), its app and its identity.")
    p.add_argument("--json", action="store_true", help="print JSON")
    p = verbs.add_parser("revoke", help="revoke a grant, or every grant",
                         description="Revoke a grant in the grants file; the next call with "
                                     "its tokens is answered 401. --all also drops every "
                                     "client, so each app needs the connector added again.")
    p.add_argument("id", nargs="?", help="the grant's id, from moxi connector grants")
    p.add_argument("--all", action="store_true", help="every grant, and every client")
    p = verbs.add_parser("instructions", help="propose or activate startup instructions",
                         description="Validate a global or identifier instruction file, "
                                     "or activate its reviewed pending version.")
    instruction_verbs = p.add_subparsers(dest="instructions_verb", metavar="VERB")
    instruction_verbs.required = True
    p = instruction_verbs.add_parser("propose", help="validate a pending proposal")
    targets = p.add_mutually_exclusive_group(required=True)
    targets.add_argument("--global", dest="global_target", action="store_true",
                         help="the global instruction file")
    targets.add_argument("--identifier", metavar="IDENTIFIER",
                         help="one identifier's instruction file")
    p.add_argument("file", metavar="FILE", help="the source file to validate")
    p = instruction_verbs.add_parser("accept", help="activate a reviewed pending version")
    targets = p.add_mutually_exclusive_group(required=True)
    targets.add_argument("--global", dest="global_target", action="store_true",
                         help="the global instruction file")
    targets.add_argument("--identifier", metavar="IDENTIFIER",
                         help="one identifier's instruction file")
    p.add_argument("--version", required=True, metavar="SHA256",
                   help="the pending file's full SHA-256")
    return parser


def _fail(args, name: str, reason: str, fix: str | None, code: int) -> int:
    if getattr(args, "json", False):
        print(json.dumps({"error": reason, "fix": fix}), file=sys.stdout)
    else:
        print(f"{name}: {reason}", file=sys.stderr)
        if fix:
            print(f"  fix: {fix}", file=sys.stderr)
    return code


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi connector") -> int:
    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    name = f"{prog} {args.verb}"
    try:
        return VERBS[args.verb](args, sys.stdout)
    except Refused as exc:
        return _fail(args, name, exc.reason, exc.fix, codes.REFUSED)
    except ConfigError as exc:
        return _fail(args, name, str(exc), exc.fix, exc.exit_code)


__all__ = ["ACTS_AS_APP", "ADD_IN_APP", "ADD_IN_CLAUDE", "ASK_EVERY", "ENABLE_WAIT", "KEY_GIVE",
           "NOPERM", "RESTART_WAIT", "REVOKED_ALL", "STARTED_AGAIN", "STARTING_WAIT", "STILL_DOWN",
           "STILL_STARTING", "Refused",
           "VERBS", "main", "revoke_every_grant"]
