"""The moxi tracker command."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections.abc import Sequence

from moxi import exit as codes
from moxi import store as sqlite_store
from moxi import terminal, times
from moxi.config import ConfigError

from . import access, answers, keys, removal, reports, settings, store, views
from .module import SUMMARY

_KEY_HELP = ("Tracker keeps only the key's hash and cannot show it again. Give it to the "
             "sender as a bearer token or as the password of Basic sign-in.")


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi tracker") -> int:
    caller = access.who()
    if caller.caller is access.Caller.REFUSED:
        print(f"{prog}: refused: {caller.reason}.", file=sys.stderr)
        return codes.REFUSED
    parser = argparse.ArgumentParser(prog=prog, description=SUMMARY)
    commands = parser.add_subparsers(dest="command")
    status = commands.add_parser("status", help="Show the Tracker store and its settings")
    status.add_argument("--json", action="store_true", help="Write the status as JSON")
    add = commands.add_parser("add", help="Add reports from options or JSON on stdin")
    add.add_argument("--at", type=_time, help="Time the report describes, defaults to now")
    for field in ("lat", "lon", "accuracy_m", "speed_mps"):
        add.add_argument("--" + field.replace("_", "-"), type=float)
    for field in ("asleep", "driving"):
        add.add_argument("--" + field, type=_yes_no, metavar="YES|NO")
    add.add_argument("--event", choices=reports.EVENTS)
    add.add_argument("--place")
    place = commands.add_parser("place", help="Name and list places")
    places = place.add_subparsers(dest="place_command", required=True)
    place_add = places.add_parser("add", help="Name a place")
    place_add.add_argument("name")
    place_add.add_argument("--here", action="store_true", help="Use the newest usable fix")
    place_add.add_argument("--lat", type=float)
    place_add.add_argument("--lon", type=float)
    place_add.add_argument("--radius-m", type=float)
    _read_flags(places.add_parser("list", help="List named places"))
    place_remove = places.add_parser("remove", help="Remove a named place")
    place_remove.add_argument("name")
    _removal_flags(place_remove)

    _read_flags(commands.add_parser("now", help="Show the latest facts"))
    history = commands.add_parser("history", help="List changes in the facts")
    history.add_argument("--since", type=_time)
    history.add_argument("--until", type=_time)
    _read_flags(history)
    report = commands.add_parser("report", help="List or remove stored reports")
    report_commands = report.add_subparsers(dest="report_command", required=True)
    report_list = report_commands.add_parser("list", help="List stored reports and their senders")
    report_list.add_argument("--since", type=_time)
    _read_flags(report_list)
    report_remove = report_commands.add_parser("remove", help="Remove stored reports")
    select = report_remove.add_mutually_exclusive_group(required=True)
    select.add_argument("report_id", metavar="ID", nargs="?", type=int)
    select.add_argument("--before", type=_time, help="Remove reports before this event time")
    select.add_argument("--sender", help="Remove reports from this sender")
    select.add_argument("--all", action="store_true", help="Remove every report")
    report_remove.add_argument("--since", type=_time, help="With --sender, limit by arrival time")
    _removal_flags(report_remove)
    key = commands.add_parser("key", help="Add, claim, list or remove the door's keys")
    key_commands = key.add_subparsers(dest="key_command", required=True)
    key_add = key_commands.add_parser("add", help="Add a key for one sender")
    key_add.add_argument("name")
    key_add.add_argument("--gives", metavar="FACTS",
                         help="Facts the key gives, from place,driving,asleep. Defaults to all")
    key_add.add_argument("--take", action="store_true",
                         help="Move a fact another key gives over to this key")
    _removal_flags(key_add, what="change")
    key_commands.add_parser("claim", help="Get an agent-added key at your own terminal").add_argument(
        "name")
    key_commands.add_parser("list", help="List the keys and what each gives").add_argument(
        "--json", action="store_true", help="Write JSON")
    key_remove = key_commands.add_parser("remove", help="Remove a key")
    key_remove.add_argument("name")
    _removal_flags(key_remove)
    args = parser.parse_args(argv)

    try:
        if args.command == "status":
            return _status(as_json=args.json)
        if args.command == "add":
            return _add(args, caller.caller)
        if args.command == "place":
            if args.place_command == "add":
                return _add_place(args)
            if args.place_command == "remove":
                return _remove_place(args, caller.caller)
            return _list_places(args)
        if args.command in ("now", "history"):
            return _read_facts(args)
        if args.command == "report":
            if args.report_command == "remove":
                return _remove_reports(args, caller.caller)
            return _list_reports(args)
        if args.command == "key":
            if args.key_command == "add":
                return _add_key(args, caller.caller)
            if args.key_command == "claim":
                return _claim_key(args, caller.caller)
            if args.key_command == "remove":
                return _remove_key(args, caller.caller)
            return _list_keys(args)
    except removal.Withheld as exc:
        label = "refused: " if exc.exit_code == codes.REFUSED else ""
        print(f"{prog}: {label}{' '.join(str(exc).splitlines())}", file=sys.stderr)
        return exc.exit_code
    except (ConfigError, sqlite_store.StoreError, OSError, sqlite3.Error, ValueError) as exc:
        print(f"{prog} {args.command}: {exc}", file=sys.stderr)
        return getattr(exc, "exit_code", codes.USAGE if isinstance(exc, ValueError) else codes.ERROR)
    parser.print_help()
    return codes.OK


def _read_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--coordinates", action="store_true", help="Include coordinates")
    parser.add_argument("--json", action="store_true", help="Write JSON")


def _removal_flags(parser: argparse.ArgumentParser, *, what: str = "removal") -> None:
    parser.add_argument("--json", action="store_true", help="Write JSON")
    parser.add_argument("--request", help=f"Use the person's approval of this {what}")


def _time(text: str) -> float:
    try:
        try:
            value = float(text)
        except ValueError:
            value = times.read_local(text)
        return reports.number(value, "time")
    except (ValueError, OverflowError) as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _yes_no(text: str) -> bool:
    if text.lower() in ("yes", "true"):
        return True
    if text.lower() in ("no", "false"):
        return False
    raise argparse.ArgumentTypeError("give yes or no")


def _add(args: argparse.Namespace, caller: access.Caller) -> int:
    arrived = time.time()
    fields = {key: getattr(args, key) for key in reports.FIELDS if getattr(args, key) is not None}
    if fields:
        fields.setdefault("at", arrived)
        values = [fields]
    else:
        raw = json.load(sys.stdin)
        values = raw if isinstance(raw, list) else [raw]
    parsed = [report for value in values if (report := reports.parse_report(value)) is not None]
    if parsed:
        ids = store.add_reports(parsed, sender=access.sender(caller), arrived=arrived,
                                keep_days=settings.current()["keep_days"])
        print("Added reports " + ", ".join(str(report_id) for report_id in ids))
    else:
        print("No reports added")
    return codes.OK


def _add_place(args: argparse.Namespace) -> int:
    name = reports.place_name(args.name)
    has_position = args.lat is not None or args.lon is not None
    if args.here and has_position:
        raise ValueError("choose --here or give --lat and --lon")
    if args.radius_m is not None and not (args.here or has_position):
        raise ValueError("--radius-m needs a position")
    position = reports.position(args.lat, args.lon) if has_position else None
    radius_m = None
    if args.here or has_position:
        radius_m = 150.0 if args.radius_m is None else reports.number(
            args.radius_m, "radius_m", minimum=0)
    with store.changing() as conn:
        if args.here:
            fix = answers.newest_fix(store.read_reports(conn), settings.current()["accuracy_max_m"])
            if fix is None:
                raise ValueError("there is no usable fix for --here")
            position = fix.position
        store.add_place(conn, reports.Place(name, position, radius_m))
    print(f"Added place {name}")
    return codes.OK


def _list_places(args: argparse.Namespace) -> int:
    with store.reading() as conn:
        places = store.read_places(conn)
    rows = [views.place_view(place, coordinates=args.coordinates) for place in places.values()]
    lines = [views.place_line(row) for row in rows] if not args.json else []
    return views.show(rows, lines or ["No named places"], as_json=args.json)


def _read_facts(args: argparse.Namespace) -> int:
    limits = settings.current()
    with store.reading() as conn:
        stored = store.read_reports(conn)
        places = store.read_places(conn)
    if args.command == "now":
        latest = answers.replay(stored, places, limits)
        now = time.time()
        facts = {name: views.fact_view(name, fact, places, now=now,
                                      limit_s=limits[f"{name}_stale_after_s"],
                                      coordinates=args.coordinates)
                 for name, fact in latest.facts.items()}
        lines = [] if args.json else [f"{name:9} {views.fact_line(name, data)}"
                                     for name, data in facts.items()]
        return views.show(facts, lines, as_json=args.json)
    if args.since is not None and args.until is not None and args.since > args.until:
        raise ValueError("--since must be at or before --until")
    latest = answers.replay(stored, places, limits, until=args.until)
    rows = []
    lines = []
    for change in latest.changes:
        at = change.fact.changed
        if args.since is not None and at < args.since:
            continue
        name = change.name
        fact = views.fact_view(name, change.fact, places, now=at,
                               limit_s=limits[f"{name}_stale_after_s"], coordinates=args.coordinates)
        rows.append({"at": at, "fact": name, **fact})
        if not args.json:
            lines.append(f"{times.moment(at, show_seconds=True)}  {name:9} {views.fact_line(name, fact)}")
    return views.show(rows, lines or ["No changes in that span"], as_json=args.json)


def _list_reports(args: argparse.Namespace) -> int:
    with store.reading() as conn:
        stored = store.read_reports(conn)
    rows = [views.report_view(item, coordinates=args.coordinates) for item in stored
            if args.since is None or item.report.at >= args.since]
    lines = [views.report_line(row) for row in rows] if not args.json else []
    return views.show(rows, lines or ["No reports in that span"], as_json=args.json)


def _remove_place(args: argparse.Namespace, caller: access.Caller) -> int:
    name = reports.place_name(args.name)
    option_end = ("--",) if name.startswith("-") else ()
    change = removal.Removal(("place", "remove", *option_end, name), name=name)
    count = removal.run(change, caller, args.request)
    return views.show({"removed": count}, [f"Removed {count} {'place' if count == 1 else 'places'}"],
                      as_json=args.json)


def _remove_reports(args: argparse.Namespace, caller: access.Caller) -> int:
    if args.since is not None and args.sender is None:
        raise ValueError("--since needs --sender")
    if args.report_id is not None:
        selector = (str(args.report_id),)
    elif args.before is not None:
        selector = ("--before", str(args.before))
    elif args.sender is not None:
        selector = ("--sender=" + args.sender,)
        if args.since is not None:
            selector += ("--since", str(args.since))
    else:
        selector = ("--all",)
    change = removal.Removal(("report", "remove", *selector), report_id=args.report_id,
                             before=args.before, sender=args.sender, since=args.since)
    count = removal.run(change, caller, args.request)
    return views.show({"removed": count}, [f"Removed {count} {'report' if count == 1 else 'reports'}"],
                      as_json=args.json)


def _add_key(args: argparse.Namespace, caller: access.Caller) -> int:
    change = keys.KeyAdd(keys.key_name(args.name), keys.facts(args.gives), take=args.take,
                         defer_claim=caller is not access.Caller.PERSON)
    removal.run(change, caller, args.request)
    data = {"name": change.name, "gives": list(change.gives), "took": change.took}
    lines = [f"Added key {change.name}, which gives {', '.join(change.gives)}",
             *(f"Took {fact} from the key {name}" for fact, name in change.took.items())]
    if caller is access.Caller.PERSON:
        data["key"] = change.key
        lines.extend((f"Key: {change.key}", _KEY_HELP))
    else:
        command = terminal.pasted_line(("moxi", "tracker", "key", "claim", change.name))
        message = f"Get the key at your own terminal with {command}"
        data["message"] = message
        lines.append(message)
    return views.show(data, lines, as_json=args.json)


def _claim_key(args: argparse.Namespace, caller: access.Caller) -> int:
    if caller is not access.Caller.PERSON:
        raise removal.Withheld("run at your own terminal to claim the key")
    name = keys.key_name(args.name)
    if not store.store_path().exists():
        raise ValueError(f"no key named {name!r}")
    with store.changing() as conn:
        key = keys.claim(conn, name)
    print(f"Key: {key}", _KEY_HELP, sep="\n")
    return codes.OK


def _remove_key(args: argparse.Namespace, caller: access.Caller) -> int:
    count = removal.run(keys.KeyRemove(keys.key_name(args.name)), caller, args.request)
    return views.show({"removed": count}, [f"Removed {count} {'key' if count == 1 else 'keys'}"],
                      as_json=args.json)


def _list_keys(args: argparse.Namespace) -> int:
    with store.reading() as conn:
        rows = [views.key_view(key) for key in keys.read_keys(conn)]
    lines = [views.key_line(row) for row in rows] if not args.json else []
    return views.show(rows, lines or ["No keys"], as_json=args.json)


def _status(*, as_json: bool) -> int:
    config = settings.current()
    switches = {key: config[key] for key in settings.SWITCHES}
    path = store.store_path()
    exists = path.is_file()
    problem = store.privacy_issue(path)
    private = False if problem else True if exists else None
    report_count = place_count = 0
    key_names: list[str] = []
    refusals: dict[str, int] = {}
    if exists and private:
        with store.reading() as conn:
            if conn is not None:
                report_count = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
                place_count = conn.execute("SELECT COUNT(*) FROM places").fetchone()[0]
                key_names = [key.name for key in keys.read_keys(conn)]
                refusals = keys.read_refusals(conn)
    no_key = refusals.pop(keys.NO_KEY, 0)
    by_key = {name: refusals.get(name, 0) for name in key_names}
    if as_json:
        print(json.dumps({"store": {"path": str(path), "exists": exists, "private": private},
                          "reports": report_count, "places": place_count, "switches": switches,
                          "door": {"port": config["door.port"],
                                   "refused": {"keys": by_key, "no_key": no_key}}}))
    else:
        print(f"Store: {path}")
        if problem:
            print(f"  Not private: {problem}")
        elif exists:
            print("  Private")
        else:
            print("  Not created yet")
        print(f"Reports: {report_count}")
        print(f"Places:  {place_count}")
        for key, enabled in switches.items():
            print(f"{key}: {'on' if enabled else 'off'}")
        print(f"Door: port {config['door.port']}, {len(key_names)} "
              f"{'key' if len(key_names) == 1 else 'keys'}")
        for name, refused in by_key.items():
            print(f"  Refused calls with the key {name}: {refused}")
        print(f"  Refused calls with no valid key: {no_key}")
    return 0
