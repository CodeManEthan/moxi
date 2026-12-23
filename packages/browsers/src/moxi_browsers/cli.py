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
    moxi browsers shim

`add`, `retire`, `clear`, `repair-audit`, `shim` and closing a browser another session or
the person has open are person acts: each goes through `approval.gate`, so the person's own
command at their own terminal acts at once, and any other caller's changes nothing, exits
3 and prints the command for the person to run. Each reads the account's places
(`places.for_act`), which refuses a moved folder, and the config afresh
(`settings.read_at`). `list`, `show` and `audit` write nothing; they read the account's
places and say when the command's environment moves one. `open` isn't built in this
version: it says so, opens nothing and exits 3.

`add` checks the store is no copy of a signed-in one (`stores.copy_check`) and reads its
accounts live, records this computer's id (`machine.read`) in the profile's `machines`,
then, under the profile's mutex, appends and flushes the `register` line before it
writes the profile's table to the config file, so a stop between the two leaves an unused
line, not a profile with no history. `repair-audit` passes every registered profile's
name to `audit.repair`. `shim` writes the PATH shims (`shim.install`), keeps an audit line
of what it wrote, and prints the line that puts their folder first on PATH for each place
this system's shells read one from; it edits no shell profile and no PATH itself. Exit
codes: 0 done or nothing to do, 1 an error, 2 a usage
error, 3 refused, 75 a profile's mutex was busy.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from collections.abc import Sequence
from pathlib import Path

from moxi import exit as codes
from moxi import files

from . import approval, audit, engines, holds, lock, machine, places, settings, stores
from .records import RecordError, stamp_seconds

#: The terminal test and the session lookup `approval.gate` uses; a test sets them.
_PERSON = None
_FIND = None
UNAVAILABLE_OPEN = ("opening a profile isn't built in this version of browsers yet; "
                    "nothing was opened")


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
    verbs.add_parser("list", help="the registered profiles")
    p = verbs.add_parser("show", help="one profile, its accounts read live")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("--machine-id", action="store_true",
                   help="print this computer's id, for a profile's machines")
    p = verbs.add_parser("retire", help="stop a profile's use, keeping its store")
    p.add_argument("name", metavar="name".upper())
    p = verbs.add_parser("open", help="open a profile (not built yet)")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("url", metavar="URL")
    p.add_argument("--person", action="store_true")
    p = verbs.add_parser("close", help="end a profile's browser and release it")
    p.add_argument("name", metavar="name".upper())
    p = verbs.add_parser("clear", help="lift a profile's holds (the person's)")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("--signed-in-by-hand", action="store_true",
                   help="also accept the accounts the copy check found in your own stores")
    p = verbs.add_parser("audit", help="read the audit")
    p.add_argument("name", nargs="?", metavar="name".upper())
    p.add_argument("--since", metavar="TIME", help="a UTC time, such as 2026-12-01T00:00Z")
    p.add_argument("--json", action="store_true", help="one JSON line per audit line")
    verbs.add_parser("repair-audit", help="keep a damaged audit and start a new one "
                                         "(the person's)")
    verbs.add_parser("shim", help="write the PATH shims that check each browser run "
                                 "(the person's)")
    return parser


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
    who = audit.Who.person(_gate(words))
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
    print(f"  networks: {len(profile.networks) or 'none'}")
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
    who = audit.Who.person(_gate(["retire", profile.name]))
    with lock.profile_mutex(found, profile.name):
        now = _profile(settings.read_at(found), profile.name)
        if now != profile:
            raise Refusal(f"profile {profile.name}'s config changed while the command "
                          "ran; run it again. Nothing has changed")
        audit.append(found, audit.line("retire", "done", who, profile=profile.name))
        _write_profile(found, profile.name, retired=True)
    print(f"retired profile {profile.name}; its store {profile.store_dir} is left as it is")
    return codes.OK


def _open(args) -> int:
    raise Refusal(UNAVAILABLE_OPEN)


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
    if holder:
        who = audit.Who(by=record.owner.comms or audit.UNKNOWN, session=session.session,
                        harness=session.harness)
    else:
        who = audit.Who.person(_gate(["close", args.name]))
    with lock.profile_mutex(found, args.name):
        now = lock.read_open(found, args.name)
        if now is None or now.generation != record.generation:
            raise Refusal(f"profile {args.name}'s open changed while the command ran; run "
                          "it again. Nothing has changed")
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
    words = ["clear", profile.name] + (["--signed-in-by-hand"] if args.signed_in_by_hand
                                       else [])
    who = audit.Who.person(_gate(words))
    if shared:
        with lock.profile_mutex(found, profile.name):
            accepted = stores.accept(found, profile.name, shared)
            audit.append(found, audit.line("clear", "done", who, profile=profile.name,
                                           detail={"accepted": [one.gaia for one in shared]}))
        print(f"accepted as signed in by hand to {profile.name}: "
              + ", ".join(one.shown() for one in shared)
              + f" ({len(accepted)} accepted in all)")
    if standing:
        cleared = holds.clear(found, profile.name, [one.hold for one in standing], who)
        print(f"cleared {len(cleared)} hold{'' if len(cleared) == 1 else 's'} on "
              f"profile {profile.name}: "
              + "; ".join(one.reason or one.hold for one in standing))
    return codes.OK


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
    try:
        approved = _gate(["repair-audit"])
    except approval.Withheld as exc:
        raise approval.Withheld(_repair_state(history, record, damaged, lost) + "\n"
                                + exc.text, code=exc.code, command=exc.command,
                                caller=exc.caller) from None
    done = audit.repair(found, names, audit.Who.person(approved))
    print("repaired the audit" if done.done else "nothing to repair")
    if done.missing:
        print("  the audit was missing; a new one is started")
    for kept in done.kept:
        print(f"  kept: {found.state_dir / audit.KEPT_DIR / kept}")
    for name in sorted(done.holds):
        print(f"  held for review: {name}; the person clears it with "
              f"{holds.CLEAR_COMMAND.format(name=name)}")
    return codes.OK


def _shim(args) -> int:
    from . import shim

    found = act_places()
    who = audit.Who.person(_gate(["shim"]))
    try:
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


_VERBS = {
    "add": _add,
    "audit": _audit,
    "clear": _clear,
    "close": _close,
    "list": _list,
    "open": _open,
    "repair-audit": _repair,
    "retire": _retire,
    "shim": _shim,
    "show": _show,
}


__all__ = [
    "Refusal",
    "UNAVAILABLE_OPEN",
    "act_places",
    "main",
    "read_places",
]
