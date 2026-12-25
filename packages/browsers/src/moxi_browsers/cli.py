"""`moxi browsers`: register, list, show, retire and clear profiles, read and repair the audit.

    moxi browsers add NAME --dir DIR --engine ENGINE --site HOST... [--brand BRAND]
    moxi browsers list
    moxi browsers show NAME [--machine-id]
    moxi browsers retire NAME
    moxi browsers open NAME URL [--person]
    moxi browsers close NAME
    moxi browsers clear NAME [--signed-in-by-hand]
    moxi browsers audit [NAME] [--since TIME] [--json]
    moxi browsers repair-audit
    moxi browsers record-network NAME --label LABEL
    moxi browsers shim

`add`, `retire`, `clear`, `open --person`, `repair-audit`, `record-network`, `shim` and
closing a browser another session or the person has open are person acts: each goes
through `approval.gate`, so the person's own command at their own terminal acts at once.
Any other caller's changes nothing. Where the launcher can carry a request to the person
(`requests`), it asks them for that act with its arguments and the state it depends on,
prints the request's id and exits 75; the same command with `--request ID` (each person
act takes it) does the act once after their yes, if the state under the act's mutexes is
still the one asked about, and else exits 3 naming what differs. Where nothing can ask
them, it exits 3 and prints the command for the person to run. Each reads the account's places
(`places.for_act`), which refuses a moved folder, and the config afresh
(`settings.read_at`). `list`, `show` and `audit` write nothing; they read the account's
places and say when the command's environment moves one.

`open` checks, in this order: the caller (an agent's session, or for `--person` the
person's approval), the profile (known, not retired, not held), for an agent this
computer, the network it is on (`network.problem`) and the readiness `launch.agent_missing` names, the URL (`launch.url_problem`),
the copy check and `extra_args`, the binary and, for an agent, the pace gap. Then, under
the mutex, it reads the config and holds again, recovers what an earlier open left,
writes the `opening` record and starts the open's supervisor (`launch`), publishes the
`live` record and the `open` line, and commits. An agent's second open in the same
session reuses its browser after the same pace wait, and leaves the clock to the
watch's next page. `repair-audit` ends every agent's open before it repairs.

`clear` of an account hold prints the accounts signed in to the store before the
person's yes (none for a store folder that is missing or empty; a store that can't be
read refuses then, before the yes is asked for, naming the file, the clear again and
retiring the profile as the way out), and after it reads the store again under the
profile's mutex: other accounts, or a store that can't be read, refuse with nothing
cleared and nothing pinned; else it clears the holds and pins the accounts shown.

`add` checks the store is no copy of a signed-in one (`stores.copy_check`) and reads its
accounts live, records this computer's id (`machine.read`) in the profile's `machines`,
then, under the profile's mutex, appends and flushes the `register` line before it
writes the profile's table to the config file, so a stop between the two leaves an unused
line, not a profile with no history. `record-network` reads each family's web route and
its router (`network.read`), refuses one it can't record, and adds each router not yet
recorded to the profile's `networks`, under the mutex after reading the routes and the
profile again. `repair-audit` passes every registered profile's
name to `audit.repair`. `shim` writes the PATH shims (`shim.install`), keeps an audit line
of what it wrote, and prints the line that puts their folder first on PATH for each place
this system's shells read one from; on Windows it says that the user PATH comes after the
machine PATH, so a program on the machine PATH still comes before the shims, and that
`moxi doctor browsers` shows it. It edits no shell profile and no PATH itself. Exit
codes: 0 done or nothing to do, 1 an error, 2 a usage
error, 3 refused, 75 a profile's mutex was busy.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import os
import socket
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from moxi import exit as codes
from moxi import files

from . import (
    approval,
    audit,
    engines,
    holds,
    lock,
    machine,
    network,
    places,
    records,
    requests,
    settings,
    stores,
)
from .records import RecordError, stamp_seconds

#: The terminal test and the session lookup `approval.gate` uses; a test sets them.
_PERSON = None
_FIND = None
#: What is left of a pace gap after `open` waited it out that still counts as none.
PACE_SLACK_S = 1.0


class Refusal(Exception):
    """A command refused before it changed anything."""

    def __init__(self, text: str, code: int = codes.REFUSED):
        super().__init__(text)
        self.code = code


def act_places() -> places.Places:
    """The account's places for an act; a test replaces it."""
    return places.for_act()


def read_places() -> places.Places:
    """The account's places for a read; a test replaces it."""
    return places.of_account()


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog, description="Browser profiles your agents may use.")
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="VERB")
    p = verbs.add_parser("add", help="register a browser store as a profile (the person's)")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("--dir", required=True, metavar="DIR", help="the store's folder")
    p.add_argument("--engine", required=True, choices=settings.ENGINES)
    p.add_argument("--site", required=True, action="extend", nargs="+", metavar="HOST",
                   help="a host the profile may open, its subdomains included")
    p.add_argument("--brand", default="", help="the one brand the profile holds")
    _request_arg(p)
    verbs.add_parser("list", help="the registered profiles")
    p = verbs.add_parser("show", help="one profile, its accounts read live")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("--machine-id", action="store_true",
                   help="print this computer's id, for a profile's machines")
    p = verbs.add_parser("retire", help="stop a profile's use, keeping its store")
    p.add_argument("name", metavar="name".upper())
    _request_arg(p)
    p = verbs.add_parser("open", help="open a profile's browser at URL")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("url", metavar="URL")
    p.add_argument("--person", action="store_true",
                   help="open it on the person's own screen, for a sign-in by hand "
                        "(the person's)")
    _request_arg(p)
    p = verbs.add_parser("close", help="end a profile's browser and release it")
    p.add_argument("name", metavar="name".upper())
    _request_arg(p)
    p = verbs.add_parser("clear", help="lift a profile's holds (the person's)")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("--signed-in-by-hand", action="store_true",
                   help="also accept the accounts the copy check found in your own stores")
    _request_arg(p)
    p = verbs.add_parser("audit", help="read the audit")
    p.add_argument("name", nargs="?", metavar="name".upper())
    p.add_argument("--since", metavar="TIME", help="a UTC time, such as 2026-12-01T00:00Z")
    p.add_argument("--json", action="store_true", help="one JSON line per audit line")
    p = verbs.add_parser("repair-audit", help="keep a damaged audit and start a new one "
                                             "(the person's)")
    _request_arg(p)
    p = verbs.add_parser("record-network", help="let agents open a profile on the network "
                                                "this computer is on now (the person's)")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("--label", required=True, metavar="LABEL",
                   help="a name for the network, such as home")
    _request_arg(p)
    p = verbs.add_parser("shim", help="write the PATH shims that check each browser run "
                                     "(the person's)")
    _request_arg(p)
    return parser


def _request_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--request", metavar="ID",
                        help="for an agent: do the act the person said yes to in request "
                             "ID, which the same command without it asked")


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi browsers") -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    try:
        args = _parser(prog).parse_args(words)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    from moxi.config import ConfigError

    try:
        return _VERBS[args.verb](args)
    except approval.Withheld as exc:
        return exc.show()
    except Refusal as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return exc.code
    except places.NoAccount as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.ERROR
    except places.PlacesError as exc:
        print(f"{prog} {args.verb}: {exc}; nothing has changed", file=sys.stderr)
        return codes.REFUSED
    except ConfigError as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.ERROR
    except lock.Busy as exc:
        print(f"{prog} {args.verb}: {exc}; nothing has changed", file=sys.stderr)
        return codes.TEMPFAIL
    except (holds.Changed, holds.Untrusted, holds.HoldFileDamaged,
            stores.StoreUnreadable, lock.Refused) as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.REFUSED


def _gate(words: list[str]):
    return approval.gate(words, person=_PERSON, find=_FIND)


def _pending(words: list[str], request: str | None,
             found: places.Places) -> approval.Pending:
    """The person act `words` gated (`_gate`), to be settled once its state is read."""
    try:
        return approval.Pending(approved=_gate(words))
    except approval.Withheld as exc:
        return approval.Pending(refusal=exc, request=request, places=found)


def _authorise(words: list[str], state, request: str | None,
               found: places.Places) -> requests.Ticket:
    """The approval of the person act `words` in `state` (a `requests.State` or a
    function that reads one): the person's own command's, or the yes to `request`; else
    `approval.Withheld`, after asking the person where an agent's command can."""
    return _pending(words, request, found).settle(state)


#: The refusals of a change that come before anything of it is written.
_UNWRITTEN = (FileNotFoundError, holds.Changed, holds.HoldFileDamaged, holds.Untrusted,
              lock.Busy, lock.Refused, stores.StoreUnreadable)


@contextlib.contextmanager
def _freeing(ticket: requests.Ticket):
    """Give back the yes `ticket` used when the block is refused before it wrote anything
    of the change (`_UNWRITTEN`, `Refusal`); a command that dies leaves it used."""
    try:
        yield
    except (Refusal, *_UNWRITTEN):
        line = ticket.free()
        if line:
            print(line, file=sys.stderr)
        raise


def _profile(policy: settings.Policy, name: str) -> settings.Profile:
    found = policy.profile(name)
    if found is None:
        raise Refusal(f"no profile is registered as {name}; moxi browsers list shows them")
    return found


def _own(found: places.Places) -> list[Path]:
    return [path for _, path in engines.own_stores(found)]


def _others(policy: settings.Policy, name: str) -> dict[str, str]:
    return {one.name: one.store_dir for one in policy.profiles if one.name != name}


def _check(found: places.Places, policy: settings.Policy, name: str, store_dir: str,
           accepted=()) -> stores.Check:
    return stores.copy_check(store_dir, own=_own(found), others=_others(policy, name),
                             accepted=accepted)


def _accepted_ids(found: places.Places, name: str) -> list[str]:
    return [one.gaia for one in stores.accepted(found, name)]


def _require_history(found: places.Places) -> None:
    history = audit.read_history(found)
    record = audit.read_repair(found)
    if record is not None or not (history.intact or history.state == audit.MISSING):
        problem = record.reason if record is not None else history.problem
        raise Refusal(f"the audit can't take a new line ({problem}); the person runs "
                      f"{audit.REPAIR_COMMAND} first. Nothing has changed")


def _write_profile(found: places.Places, name: str, table: dict | None = None,
                   **changes) -> None:
    """Write profile `name`'s table whole, or set `changes` in it, in the account's
    config file, which must still pass every check."""
    found.config_file.parent.mkdir(parents=True, exist_ok=True)
    with files.edit_toml(found.config_file) as doc:
        if "profiles" not in doc:
            doc["profiles"] = {}
        profiles = doc["profiles"]
        if table is not None:
            profiles[name] = table
        for key, value in changes.items():
            profiles[name][key] = value
        settings.check_text(doc.as_string())


# -- add --------------------------------------------------------------------------------

def _add(args) -> int:
    found = act_places()
    policy = settings.read_at(found)
    name = args.name
    if policy.profile(name) is not None:
        raise Refusal(f"profile {name} is registered already; nothing has changed")
    store = _store_dir(args.dir, found)
    sites = list(dict.fromkeys(site.lower() for site in args.site))
    this = machine.read()
    table: dict = {"engine": args.engine, "dir": store, "brand": args.brand,
                   "sites": sites}
    if this.known:
        table["machines"] = [{"name": socket.gethostname() or "this computer",
                              "id": this.id}]
    settings.check_profile(policy, name, table)
    check = _check(found, policy, name, store)
    if not check.passed:
        raise Refusal(f"{store} can't be registered: " + "; ".join(
            one.detail for one in check.signals) + ". Nothing has changed")
    _require_history(found)
    words = ["add", name, "--dir", store, "--engine", args.engine]
    for site in sites:
        words += ["--site", site]
    if args.brand:
        words += ["--brand", args.brand]
    ticket = _authorise(words, requests.add_state(
        words, free=True, store=store, engine=args.engine, check=check,
        machine_id=this.id), args.request, found)
    with lock.profile_mutex(found, name):
        policy = settings.read_at(found)
        if policy.profile(name) is not None:
            raise Refusal(f"profile {name} was registered meanwhile; nothing has changed")
        settings.check_profile(policy, name, table)
        again = _check(found, policy, name, store)
        if again.signals != check.signals or again.read != check.read:
            raise Refusal(f"{store} changed while the command ran; run it again. Nothing "
                          "has changed")
        _require_history(found)
        who = ticket.take(lambda: requests.add_state(
            words, free=True, store=store, engine=args.engine, check=again,
            machine_id=machine.read().id))
        generation = lock.new_generation()
        audit.append(found, audit.line("register", "done", who, profile=name, detail={
            "generation": generation, "dir": store, "engine": args.engine,
            "machine_id": this.id}))
        _write_profile(found, name, table)
    print(f"registered profile {name}: {engines.ENGINES[args.engine].title}, store {store}")
    _say_accounts(check.read)
    if this.known:
        print(f"  this computer: {table['machines'][0]['name']} ({this.id})")
    else:
        print(f"  this computer's id can't be read ({this.problem}): agents can't open "
              "the profile here")
    _say_binary(args.engine, policy, found)
    if check.read.state == stores.NEW:
        print("  the store is new: open it yourself once and sign in by hand before "
              "agents use it")
    for one in check.unchecked:
        print(f"  not compared: {one}")
    return codes.OK


def _store_dir(text: str, found: places.Places) -> str:
    if text == "~" or text.startswith(("~/", "~" + os.sep)):
        return str(found.home / text[2:])
    return os.path.abspath(text)


def _say_accounts(read: stores.StoreRead) -> None:
    if read.state == stores.UNREADABLE:
        print(f"  accounts: can't be read ({read.problem})")
    elif read.accounts:
        print("  signed in: " + ", ".join(one.shown() for one in read.accounts))
    else:
        print("  signed in: no account")


def _say_binary(engine: str, policy: settings.Policy, found: places.Places) -> None:
    try:
        print(f"  binary: {engines.binary(engine, policy, found)}")
    except engines.EngineError as exc:
        print(f"  binary: {exc}")


# -- list and show -------------------------------------------------------------------------

def _list(args) -> int:
    found = read_places()
    _say_moved(found)
    policy = settings.read_at(found)
    if not policy.profiles:
        print("no profile is registered: the person registers one with moxi browsers add")
        return codes.OK
    history = audit.read_history(found)
    for profile in policy.profiles:
        state = "retired" if profile.retired else _held_text(found, profile.name, history)
        print(f"{profile.name}  {profile.engine}  brand {profile.brand or '-'}  sites "
              f"{', '.join(profile.sites)}  {state}  {_lock_text(found, profile.name)}  "
              f"last open {_last_open(history, profile.name)}")
    return codes.OK


def _show(args) -> int:
    found = read_places()
    if args.machine_id:
        this = machine.read()
        if not this.known:
            raise Refusal(f"this computer's id can't be read: {this.problem}", codes.ERROR)
        print(this.id)
        return codes.OK
    _say_moved(found)
    policy = settings.read_at(found)
    profile = _profile(policy, args.name)
    history = audit.read_history(found)
    print(f"profile {profile.name}{' (retired)' if profile.retired else ''}")
    print(f"  engine: {engines.ENGINES[profile.engine].title}")
    _say_binary(profile.engine, policy, found)
    print(f"  store: {profile.store_dir}")
    print(f"  brand: {profile.brand or '-'}")
    print(f"  sites: {', '.join(profile.sites)}")
    print(f"  agents: {', '.join(profile.agents) or 'any agent'}")
    print("  machines: " + (", ".join(f"{one.name} ({one.machine_id})"
                                      for one in profile.machines) or "none"))
    print("  networks: " + (", ".join(f"{one.label} ({one.link})" for one in profile.networks)
                            or "none"))
    if profile.note:
        print(f"  plan: {profile.note}")
    try:
        accepted = _accepted_ids(found, profile.name)
    except stores.StoreUnreadable as exc:
        accepted = []
        print(f"  accepted accounts: {exc}")
    check = _check(found, policy, profile.name, profile.store_dir, accepted)
    _say_accounts(check.read)
    if check.passed:
        print("  copy check: passed" + (" (a new store)" if check.read.state == stores.NEW
                                        else ""))
    for one in check.signals:
        print(f"  copy check: {one.detail}")
    for one in check.unchecked:
        print(f"  not compared: {one}")
    print(f"  hold: {_held_text(found, profile.name, history)}")
    print(f"  open: {_lock_text(found, profile.name)}")
    print(f"  last open: {_last_open(history, profile.name)}")
    return codes.OK


def _say_moved(found: places.Places) -> None:
    moved = places.moved(found)
    if moved:
        for one in moved:
            print(f"note: this command's {one.kind} folder is {one.now}; browsers reads "
                  f"the account's, {one.must}, and refuses acts until it is so",
                  file=sys.stderr)


def _held_text(found: places.Places, name: str, history: audit.History) -> str:
    problem = audit.problem(found, name, history)
    if problem:
        return f"shut: {problem}"
    try:
        held = holds.standing(found, name, history)
    except holds.HoldFileDamaged as exc:
        return f"shut: {exc.found}"
    if not held:
        return "not held"
    return "held: " + "; ".join(one.reason or one.hold for one in held)


def _lock_text(found: places.Places, name: str) -> str:
    try:
        record = lock.read_open(found, name)
    except (OSError, RecordError) as exc:
        return f"open record can't be read ({exc})"
    if record is None:
        return "not open"
    owner = "the person" if record.owner.kind == "person" else (
        record.owner.comms or f"session {record.owner.session}")
    return f"{record.phase} by {owner}"


def _last_open(history: audit.History, name: str) -> str:
    from moxi import times

    opens = [one for one in history.lines
             if one.profile == name and one.act == "open" and one.result == "done"]
    return times.near(stamp_seconds(opens[-1].at)) if opens else "never"


# -- retire, open, close ---------------------------------------------------------------

def _retire(args) -> int:
    found = act_places()
    profile = _profile(settings.read_at(found), args.name)
    if profile.retired:
        print(f"profile {profile.name} is retired already")
        return codes.OK
    _require_history(found)
    words = ["retire", profile.name]
    ticket = _authorise(words, requests.retire_state(words, profile), args.request, found)
    with lock.profile_mutex(found, profile.name):
        now = _profile(settings.read_at(found), profile.name)
        if now != profile:
            raise Refusal(f"profile {profile.name}'s config changed while the command "
                          "ran; run it again. Nothing has changed")
        who = ticket.take(requests.retire_state(words, now))
        audit.append(found, audit.line("retire", "done", who, profile=profile.name))
        _write_profile(found, profile.name, retired=True)
    print(f"retired profile {profile.name}; its store {profile.store_dir} is left as it is")
    return codes.OK


def _open(args) -> int:
    from moxi import proc

    from . import caller, display, launch

    found = act_places()
    name, url = args.name, args.url
    session = pending = None
    words = ["open", name, url, "--person"]
    if args.request is not None and not args.person:
        raise Refusal("--request is for open --person, the person's act; an agent's own "
                      "open takes none", codes.USAGE)
    if args.person:
        pending = _pending(words, args.request, found)
    else:
        session = (_FIND or caller.find)()
        if not isinstance(session, caller.AgentSession):
            raise Refusal(f"no agent session is found above this command ({session.detail});"
                          " an agent's open belongs to its session. The person opens a "
                          f"profile on their own screen with: moxi browsers open {name} "
                          f"{url} --person")
        if session.pid is None:
            raise Refusal(f"turns gives no process of session {session.session}, which "
                          "an agent's open lives no longer than; nothing was opened")
        comms = caller.comms_name()
        who = audit.Who(by=comms or audit.UNKNOWN, session=session.session,
                        harness=session.harness)
    policy = settings.read_at(found)
    profile = _profile(policy, name)
    if profile.retired:
        raise Refusal(f"profile {name} is retired; nothing was opened")
    shut = holds.refusal(found, name)
    if shut:
        raise Refusal(f"{shut}. Nothing was opened")
    if session is not None:
        _agents_list(found, profile, comms, who, url)
        this = machine.read()
        if not machine.granted(profile, this):
            raise Refusal(f"profile {name} doesn't open on this computer ("
                          + (this.id if this.known else this.problem) + "); agents use "
                          "it only on the computers its machines name. Nothing was opened")
        problem = network.problem(profile, url)
        if problem:
            raise Refusal(f"{problem}. Nothing was opened")
        missing = launch.agent_missing(found, session)
        if missing:
            raise Refusal("an agent's open isn't possible yet: " + "; ".join(missing)
                          + f". The person can open it on their own screen with: moxi "
                          f"browsers open {name} {url} --person. Nothing was opened")
    problem = launch.url_problem(url, profile, policy, person=args.person)
    if problem:
        raise Refusal(f"{problem}; nothing was opened")
    check = _check(found, policy, name, profile.store_dir, _accepted_ids(found, name))
    if not check.passed:
        raise Refusal(f"profile {name}'s store fails its copy check: " + "; ".join(
            one.detail for one in check.signals) + ". Nothing was opened")
    problem = settings.password_store_problem(profile, signed_in=bool(check.read.accounts))
    for arg in profile.extra_args:
        problem = problem or settings.extra_arg_problem(arg)
    if problem:
        raise Refusal(f"profile {name}'s extra_args: {problem}; nothing was opened")
    try:
        binary = engines.binary(profile.engine, policy, found)
    except engines.EngineError as exc:
        raise Refusal(f"{exc}; nothing was opened", codes.ERROR) from None
    ticket = None if pending is None else pending.settle(
        lambda: requests.open_state(words, profile, _open_now(found, name)))
    gap = 0 if session is None else policy.min_gap_s(profile)
    _pace(found, name, gap)
    agent = session is not None
    argv = launch.browser_argv(binary, profile, url, agent=agent)
    env = launch.browser_env(os.environ, agent=agent)
    command = proc.identity(os.getpid())
    owner = (records.Owner("person") if not agent else records.Owner(
        "agent", session=session.session, harness=session.harness, comms=comms,
        session_proc=proc.identity(session.pid)))
    if agent and owner.session_proc is None:
        raise Refusal(f"session {session.session}'s process, pid {session.pid}, has "
                      "ended; nothing was opened")
    with lock.profile_mutex(found, name):
        if _profile(settings.read_at(found), name) != profile:
            raise Refusal(f"profile {name}'s config changed while the command ran; run it "
                          "again. Nothing was opened")
        shut = holds.refusal(found, name)
        if shut:
            raise Refusal(f"{shut}. Nothing was opened")
        if agent:
            _account_check(found, name, profile.store_dir, who)
        else:
            who = ticket.take(lambda: requests.open_state(words, profile,
                                                          _open_now(found, name)))
        record, _ = lock.examine(found, name)
        if (agent and record is not None and record.phase == "live"
                and record.owner.session == session.session and lock.owner_alive(record)):
            # The gap is waited out above; the watch marks the clock at the next page,
            # so a reuse and its first page share one gap, as a fresh open and its do.
            audit.append(found, audit.line("open", "done", who, profile=name, url=url,
                                           detail={"generation": record.generation,
                                                   "reused": True}))
            _say_open(profile, record.endpoint, url, reused=True)
            return codes.OK
        if _pace_left(found, name, gap) > PACE_SLACK_S:
            raise Refusal(f"profile {name} was opened meanwhile; run it again once its "
                          "gap has passed. Nothing was opened", codes.TEMPFAIL)
        with _freeing(ticket) if ticket is not None else contextlib.nullcontext():
            lock.recover(found, name, profile.store_dir, who,
                         clean_display=lambda one: display.clean(found, one))
        launch.clear_launches(found, name)
        display.remove_abandoned(found, _generations(found))
        generation = lock.new_generation()
        opened = records.OpenRecord(profile=name, generation=generation, phase="opening",
                                    command=command, owner=owner,
                                    opened_at=records.stamp(time.time()))  # noqa: MX7 -- a stored stamp
        lock.publish(found, opened)
        try:
            supervisor = launch.start_supervisor(
                found, name=name, generation=generation, argv=argv, env=env, owner=owner,
                command=command, approval=who.approval, url=url if agent else "",
                asker=None if agent or who.by == records.PERSON else who)
            lock.publish(found, dataclasses.replace(opened, supervisor=supervisor))
            ready = launch.await_ready(found, name, generation, supervisor)
        except launch.LaunchFailed as exc:
            now = lock.read_open(found, name)
            if now is not None and now.generation == generation:
                lock._end_recorded(now)  # noqa: SLF001 - the same ending recovery does
                lock.release(found, name, generation)
            launch.clear_launches(found, name)
            audit.append(found, audit.line("open", "refused", who, profile=name, url=url,
                                           detail={"generation": generation,
                                                   "why": str(exc)}))
            raise Refusal(f"profile {name}'s browser didn't open: {exc}", codes.ERROR) \
                from None
        lock.publish(found, dataclasses.replace(
            opened, phase="live", supervisor=supervisor, browser=ready.browser,
            display=ready.display, endpoint=ready.endpoint,
            live_at=records.stamp(time.time())))  # noqa: MX7 -- a stored stamp
        audit.append(found, audit.line("open", "done", who, profile=name, url=url,
                                       detail={"generation": generation}))
        launch.commit(found, name, generation)
        if agent:
            launch.mark_open(found, name)
    _say_open(profile, ready.endpoint, url, reused=False, request=(
        "" if agent or who.approval is None else who.approval.request))
    return codes.OK


def _open_now(found: places.Places, name: str):
    """Profile `name`'s open record, None for none, or why it can't be read."""
    try:
        return lock.read_open(found, name)
    except (OSError, RecordError) as exc:
        return f"can't be read ({exc})"


def _agents_list(found: places.Places, profile: settings.Profile, comms: str,
                 who: audit.Who, url: str) -> None:
    """Refuses an agent's open, with a refused `open` line in the audit, when the
    profile's `agents` list doesn't name the comms name its session holds."""
    if settings.agent_listed(profile, comms):
        return
    caller_name = (f"this session's comms name {comms}" if comms
                   else "this session holds no comms name that comms proves")
    why = (f"profile {profile.name} opens only for the agents its agents list names "
           f"({', '.join(profile.agents)}), and {caller_name}"
           + (" isn't one of them" if comms else ""))
    audit.append(found, audit.line("open", "refused", who, profile=profile.name, url=url,
                                   detail={"why": why}))
    raise Refusal(f"{why}. The person changes the list at [profiles.{profile.name}] agents "
                  f"in {found.config_file}; an empty list lets any agent. Nothing was "
                  "opened")


def _account_check(found: places.Places, name: str, store, who: audit.Who) -> None:
    """An agent's open, under the profile's mutex: the first signed-in one pins the
    store's accounts, and a later one whose store holds an account the pins don't name
    holds the profile, ends an open of it and is refused."""
    try:
        change = stores.account_change(found, name, store)
    except stores.StoreUnreadable as exc:
        raise Refusal(f"profile {name}'s pinned accounts can't be read ({exc}); the person "
                      "looks at the file. Nothing was opened") from None
    if not change:
        return
    with contextlib.suppress(holds.NotLogged):
        holds.hold(found, name, change, who)
    now = lock.read_open(found, name)
    if now is not None:
        lock._end_recorded(now)  # noqa: SLF001 - the same ending recovery does
        lock.release(found, name, now.generation)
    raise Refusal(f"profile {name} is held: {change}. The person looks at its accounts, "
                  f"then lifts the hold with: {holds.CLEAR_COMMAND.format(name=name)}. "
                  "Nothing was opened")


def _pace_left(found: places.Places, name: str, gap: float) -> float:
    from . import launch

    return launch.pace_left(found, name, gap) if gap else 0.0


def _pace(found: places.Places, name: str, gap: float) -> None:
    """Wait out an agent's pace gap under `PACE_WAIT_MAX_S`, outside the mutex; refuse a
    longer one."""
    from . import launch

    left = _pace_left(found, name, gap)
    if left > launch.PACE_WAIT_MAX_S:
        raise Refusal(f"profile {name} opens again in {left:.0f} seconds, its least gap "
                      "between opens; try again then. Nothing was opened", codes.TEMPFAIL)
    if left > 0:
        print(f"waiting {left:.0f} seconds, profile {name}'s least gap between opens",
              file=sys.stderr)
        time.sleep(left)


def _generations(found: places.Places) -> list[str]:
    root = found.state_dir / lock.LOCKS_DIR
    out = []
    for path in sorted(root.glob("*.json")) if root.is_dir() else []:
        try:
            record = lock.read_open(found, path.stem)
        except (OSError, RecordError):
            continue
        if record is not None:
            out.append(record.generation)
    return out


def _say_open(profile: settings.Profile, endpoint: str, url: str, *, reused: bool,
              request: str = "") -> None:
    if request:
        print(f"opened profile {profile.name} on the person's own screen at {url}, as they "
              f"said yes to in request {request}: it is theirs, and this session gets no "
              "DevTools endpoint for it. They sign in by hand there and close its window, "
              f"or run moxi browsers close {profile.name}")
    elif endpoint:
        done = "is open already" if reused else "is open"
        print(f"profile {profile.name} {done} for this session; DevTools endpoint "
              f"{endpoint}")
        print(f"  open {url} there; only these sites: {', '.join(profile.sites)}")
    else:
        print(f"opened profile {profile.name} on your screen at {url}: sign in by hand "
              "there. It stays open until you close its window or run moxi browsers "
              f"close {profile.name}")
    if profile.note:
        print(f"  plan: {profile.note}")
    print(f"  close it with: moxi browsers close {profile.name}")


def _close(args) -> int:
    from . import caller, display

    found = act_places()
    _profile(settings.read_at(found), args.name)
    record = lock.read_open(found, args.name)
    if record is None:
        print(f"profile {args.name} isn't open")
        return codes.OK
    session = (_FIND or caller.find)()
    holder = (isinstance(session, caller.AgentSession) and record.owner.kind == "agent"
              and record.owner.session == session.session)
    words = ["close", args.name]
    ticket = None
    if holder:
        if args.request is not None:
            raise Refusal(f"profile {args.name}'s open is this session's own, and its close "
                          "takes no --request; run it without", codes.USAGE)
        who = audit.Who(by=record.owner.comms or audit.UNKNOWN, session=session.session,
                        harness=session.harness)
    else:
        ticket = _authorise(words, lambda: requests.close_state(words, record), args.request,
                            found)
    with lock.profile_mutex(found, args.name):
        now = lock.read_open(found, args.name)
        if now is None or now.generation != record.generation:
            raise Refusal(f"profile {args.name}'s open changed while the command ran; run "
                          "it again. Nothing has changed")
        if ticket is not None:
            who = ticket.take(lambda: requests.close_state(words, now))
        ended = lock._end_recorded(now)  # noqa: SLF001 - the same ending recovery does
        if now.display is not None:
            display.clean(found, now.display)
        audit.append(found, audit.line("close", "done", who, profile=args.name, detail={
            "generation": now.generation, "ended": ended}))
        lock.release(found, args.name, now.generation)
    print(f"closed profile {args.name}")
    return codes.OK


# -- clear ---------------------------------------------------------------------------------

def _clear(args) -> int:
    found = act_places()
    policy = settings.read_at(found)
    profile = _profile(policy, args.name)
    history = audit.read_history(found)
    problem = audit.problem(found, profile.name, history)
    if problem:
        raise holds.Untrusted(problem)
    standing = holds.standing(found, profile.name, history)
    shared = ()
    if args.signed_in_by_hand:
        check = _check(found, policy, profile.name, profile.store_dir,
                       _accepted_ids(found, profile.name))
        shared = check.shared()
    if not standing and not shared:
        print(f"profile {profile.name} has no hold" + (
            " and no account to accept" if args.signed_in_by_hand else ""))
        return codes.OK
    account_hold = any(one.reason.startswith(stores.ACCOUNT_REASON) for one in standing)
    shown = _show_accounts(profile) if account_hold else None
    words = ["clear", profile.name] + (["--signed-in-by-hand"] if args.signed_in_by_hand
                                       else [])
    ticket = _authorise(words, lambda: requests.clear_state(
        words, profile, standing, accepts=shared if args.signed_in_by_hand else None),
        args.request, found)
    cleared, pinned = (), None
    with lock.profile_mutex(found, profile.name):
        if shown is not None:
            _same_accounts(profile, shown)
        who = ticket.take(lambda: _clear_now(found, words, profile.name,
                                             by_hand=args.signed_in_by_hand))
        if shared:
            with _freeing(ticket):
                accepted = stores.accept(found, profile.name, shared)
            audit.append(found, audit.line("clear", "done", who, profile=profile.name,
                                           detail={"accepted": [one.gaia for one in shared]}))
        if standing:
            with contextlib.nullcontext() if shared else _freeing(ticket):
                cleared = holds.clear(found, profile.name, [one.hold for one in standing],
                                      who)
        if cleared and shown is not None:
            pinned = stores.pin(found, profile.name, shown)
            audit.append(found, audit.line("clear", "done", who, profile=profile.name,
                                           detail={"pinned": [one.gaia for one in pinned]}))
    if shared:
        print(f"accepted as signed in by hand to {profile.name}: "
              + ", ".join(one.shown() for one in shared)
              + f" ({len(accepted)} accepted in all)")
    if standing:
        print(f"cleared {len(cleared)} hold{'' if len(cleared) == 1 else 's'} on "
              f"profile {profile.name}: "
              + "; ".join(one.reason or one.hold for one in standing))
    if pinned is not None:
        print(f"pinned to {profile.name}: "
              + (", ".join(one.shown() for one in pinned) or "no account"))
    return codes.OK


def _clear_now(found: places.Places, words: list[str], name: str, *,
               by_hand: bool) -> requests.State:
    """`clear`'s state read again under the profile's mutex."""
    policy = settings.read_at(found)
    profile = _profile(policy, name)
    standing = holds.standing(found, name, audit.read_history(found))
    accepts = None
    if by_hand:
        accepts = _check(found, policy, name, profile.store_dir,
                         _accepted_ids(found, name)).shared()
    return requests.clear_state(words, profile, standing, accepts=accepts)


def _signed_in(profile) -> tuple[stores.Account, ...]:
    """The accounts signed in to `profile`'s store now: none for a store that is missing
    or empty. Refuses a store that can't be read, as a clear of an account hold then has
    nothing to show or pin."""
    store = stores.read(profile.store_dir)
    if store.state == stores.NEW:
        return ()
    if store.state != stores.READABLE:
        raise Refusal(f"profile {profile.name}'s store can't be read ({store.problem}), so "
                      "the accounts a clear of its account hold pins can't be shown. Nothing "
                      "was cleared and nothing pinned. Run the clear again once it can be "
                      "read. A held profile opens for no one, the person included, so a "
                      "store that stays unreadable can't be mended through it: retire the "
                      f"profile (moxi browsers retire {profile.name}) and add a new one")
    return tuple({one.gaia: one for one in store.accounts}.values())


def _show_accounts(profile) -> tuple[stores.Account, ...]:
    """Before the person's yes to a clear of an account hold: print the accounts signed in
    to the store, which that yes pins, and return them."""
    shown = _signed_in(profile)
    print(f"signed in to profile {profile.name}'s store: "
          + (", ".join(one.shown() for one in shown) or "no account")
          + "; a clear of its account hold pins these accounts, and only these")
    return shown


def _same_accounts(profile, shown) -> None:
    """After the yes, under the profile's mutex: refuse when the store no longer holds the
    accounts shown."""
    now = _signed_in(profile)
    before, after = {one.gaia: one for one in shown}, {one.gaia: one for one in now}
    if set(before) == set(after):
        return
    added = [after[gaia].shown() for gaia in after if gaia not in before]
    gone = [before[gaia].shown() for gaia in before if gaia not in after]
    differs = "; ".join(part for part in (
        "signed in since: " + ", ".join(added) if added else "",
        "signed out since: " + ", ".join(gone) if gone else "") if part)
    raise Refusal(f"profile {profile.name}'s store holds other accounts than were shown "
                  f"({differs}). Nothing was cleared and nothing pinned; run the clear "
                  "again to be shown them")


# -- audit and repair-audit ------------------------------------------------------------

def _audit(args) -> int:
    from moxi import times

    found = read_places()
    _say_moved(found)
    since = None
    if args.since:
        try:
            since = stamp_seconds(_whole_stamp(args.since))
        except RecordError:
            raise Refusal(f"--since {args.since!r} is no UTC time; give one such as "
                          "2026-12-01T00:00Z", codes.USAGE) from None
    history = audit.read_history(found)
    if history.state == audit.MISSING:
        print("no audit yet: no profile is registered")
        return codes.OK
    for one in history.lines:
        if args.name and one.profile != args.name:
            continue
        if since is not None and stamp_seconds(one.at) < since:
            continue
        if args.json:
            print(json.dumps(one.to_dict(), sort_keys=True))
            continue
        where = f" {one.profile}" if one.profile else ""
        url = f" {one.url}" if one.url else ""
        print(f"{times.moment(stamp_seconds(one.at))}  {one.by}  {one.act}{where}{url}  "
              f"{one.result}")
    if not history.intact:
        print(f"the audit can't be read whole: {history.problem}; the person runs "
              f"{audit.REPAIR_COMMAND}", file=sys.stderr)
        return codes.ERROR
    return codes.OK


def _whole_stamp(text: str) -> str:
    """`text` as a stored stamp: a date alone is its midnight, minutes take `:00.000`."""
    text = text.strip()
    if len(text) == 10:
        text += "T00:00"
    body = text.rstrip("Zz")
    if body.count(":") == 1:
        body += ":00"
    if "." not in body:
        body += ".000"
    return body + "Z"


def _repair(args) -> int:
    found = act_places()
    policy = settings.read_at(found)
    names = [one.name for one in policy.profiles]
    history = audit.read_history(found)
    record = audit.read_repair(found)
    damaged = [name for name in names if holds.damage(found, name) is not None]
    lost = [name for name in names if history.intact and not history.registered(name)]
    if record is None and history.intact and not damaged and not lost:
        print("the audit is whole, every profile has its history and every hold file "
              "reads: nothing to repair")
        return codes.OK
    if history.state == audit.MISSING and not names and record is None:
        print("no audit yet and no profile registered: nothing to repair")
        return codes.OK
    words = ["repair-audit"]
    try:
        ticket = _authorise(words, lambda: requests.repair_state(
            words, history, record, names, damaged, lost), args.request, found)
    except approval.Withheld as exc:
        raise approval.Withheld(_repair_state(history, record, damaged, lost) + "\n"
                                + exc.text, code=exc.code, command=exc.command,
                                caller=exc.caller) from None
    who = ticket.take(lambda: _repair_now(found, words))
    stopped = _stop_agent_opens(found)
    done = audit.repair(found, names, who)
    print("repaired the audit" if done.done else "nothing to repair")
    for name in stopped:
        print(f"  closed the agent's browser of {name}")
    if done.missing:
        print("  the audit was missing; a new one is started")
    for kept in done.kept:
        print(f"  kept: {found.state_dir / audit.KEPT_DIR / kept}")
    for name in sorted(done.holds):
        print(f"  held for review: {name}; the person clears it with "
              f"{holds.CLEAR_COMMAND.format(name=name)}")
    return codes.OK


def _repair_now(found: places.Places, words: list[str]) -> requests.State:
    """`repair-audit`'s state read again just before the repair, which takes every
    profile's mutex itself."""
    names = [one.name for one in settings.read_at(found).profiles]
    history = audit.read_history(found)
    damaged = [name for name in names if holds.damage(found, name) is not None]
    lost = [name for name in names if history.intact and not history.registered(name)]
    return requests.repair_state(words, history, audit.read_repair(found), names, damaged,
                                 lost)


def _stop_agent_opens(found: places.Places) -> list[str]:
    """End every agent's open before a repair, each under its profile's mutex; the
    damaged audit takes no close line, the repair's own lines follow. Returns the
    profiles closed."""
    from . import display

    closed = []
    root = found.state_dir / lock.LOCKS_DIR
    for path in sorted(root.glob("*.json")) if root.is_dir() else []:
        with lock.profile_mutex(found, path.stem):
            try:
                record = lock.read_open(found, path.stem)
            except (OSError, RecordError):
                continue
            if record is None or record.owner.kind != "agent":
                continue
            lock._end_recorded(record)  # noqa: SLF001 - the same ending recovery does
            if record.display is not None:
                display.clean(found, record.display)
            lock.release(found, path.stem, record.generation)
            closed.append(path.stem)
    return closed


def _shim(args) -> int:
    from . import shim

    found = act_places()
    words = ["shim"]
    shim_dir = shim.shims_dir(found)
    ticket = _authorise(words, lambda: requests.shim_state(words, shim_dir), args.request,
                        found)
    who = ticket.take(lambda: requests.shim_state(words, shim_dir))
    try:
        with _freeing(ticket):
            done = shim.install(found)
    except FileNotFoundError as exc:
        print(f"moxi browsers shim: {exc}; nothing was written", file=sys.stderr)
        return codes.ERROR
    audit.append(found, audit.line("shim", "done", who, detail={
        "folder": str(done.shims_dir), "written": [name for name, _ in done.written],
        "left_out": list(done.left_out), "removed": list(done.removed)}))
    if done.written:
        print(f"wrote the PATH shims in {done.shims_dir}:")
        for name, real in done.written:
            print(f"  {name}, which runs {real}")
    else:
        print(f"wrote no PATH shim in {done.shims_dir}: none of their programs is on PATH")
    if done.left_out:
        print("left out, as their programs aren't on PATH past the shim folder: "
              + ", ".join(done.left_out))
    if done.removed:
        print("removed, as their programs have gone: " + ", ".join(done.removed))
    print("A browser installed later needs `moxi browsers shim` again.")
    if done.written:
        print("Moxi edits no shell profile or PATH. To put the shims first on PATH, add:")
        for where, line in shim.path_lines(done.shims_dir):
            print(f"  to {where}:\n    {line}")
        if sys.platform == "win32":
            print("Windows puts your user PATH after the machine PATH, so a program on the "
                  "machine PATH still comes before the shims; `moxi doctor browsers` shows "
                  "it.")
        print("A program run by its full path reaches no shim.")
    return codes.OK


def _repair_state(history, record, damaged, lost) -> str:
    parts = []
    if record is not None:
        parts.append(f"a repair is owed or unfinished ({record.reason})")
    if not history.intact:
        parts.append(history.problem)
    if lost:
        parts.append("no history of " + ", ".join(lost))
    if damaged:
        parts.append("damaged hold files: " + ", ".join(damaged))
    return "moxi browsers repair-audit would repair: " + "; ".join(parts)


# -- record-network ------------------------------------------------------------------------

def _record_network(args) -> int:
    found = act_places()
    profile = _profile(settings.read_at(found), args.name)
    label = args.label.strip()
    if not label or len(args.label) > settings.LABEL_MAX_CHARS:
        raise Refusal(f"give a label of 1 to {settings.LABEL_MAX_CHARS} characters; "
                      "nothing has changed", codes.USAGE)
    if profile.retired:
        raise Refusal(f"profile {profile.name} is retired; nothing has changed")
    reading = network.read()
    problems = reading.problems()
    if problems:
        raise Refusal("this network can't be recorded: " + "; ".join(problems)
                      + ". Nothing has changed")
    new = _new_networks(profile, reading, label)
    if not new:
        shown = ", ".join(one.shown() for one in reading.routes)
        print(f"profile {profile.name} records this network already ({shown})")
        return codes.OK
    _require_history(found)
    words = ["record-network", profile.name, "--label", args.label]
    try:
        ticket = _authorise(words, lambda: requests.network_state(words, profile, reading),
                            args.request, found)
    except approval.Withheld as exc:
        if sys.platform in ("darwin", "win32") and exc.code == codes.REFUSED:
            exc.text += ("\nOn a Mac or a Windows computer reached only over SSH with no "
                         "terminal Moxi places, the router can't be recorded: the command "
                         "takes no router from elsewhere.")
        raise
    with lock.profile_mutex(found, profile.name):
        if _profile(settings.read_at(found), profile.name) != profile:
            raise Refusal(f"profile {profile.name}'s config changed while the command ran; "
                          "run it again. Nothing has changed")
        again = network.read()
        if not again.same(reading):
            raise Refusal("this computer's network changed while the command ran; run it "
                          "again. Nothing has changed")
        _require_history(found)
        who = ticket.take(lambda: requests.network_state(words, profile, again))
        audit.append(found, audit.line("record-network", "done", who, profile=profile.name,
                                       detail={"label": label,
                                               "links": [one["link"] for one in new],
                                               "routers": [one.router
                                                           for one in reading.routes]}))
        kept = [{"label": one.label, "link": one.link, "routers": list(one.routers),
                 "at": one.at} for one in profile.networks]
        _write_profile(found, profile.name, networks=kept + new)
    for one in new:
        print(f"recorded network {label} for profile {profile.name}: router "
              f"{', '.join(one['routers'])} ({one['link']})")
    return codes.OK


def _new_networks(profile: settings.Profile, reading, label: str) -> list[dict]:
    """A record for each router of `reading` that `profile` doesn't record yet."""
    known = network.allowed_links(profile)
    out: dict[str, dict] = {}
    at = records.stamp(time.time())  # noqa: MX7 -- a stored stamp
    for route in reading.routes:
        if route.link in known:
            continue
        entry = out.setdefault(route.link, {"label": label, "link": route.link,
                                            "routers": [], "at": at})
        if route.router not in entry["routers"]:
            entry["routers"].append(route.router)
    return list(out.values())


_VERBS = {
    "add": _add,
    "audit": _audit,
    "clear": _clear,
    "close": _close,
    "list": _list,
    "open": _open,
    "record-network": _record_network,
    "repair-audit": _repair,
    "retire": _retire,
    "shim": _shim,
    "show": _show,
}


__all__ = [
    "Refusal",
    "act_places",
    "main",
    "read_places",
]
