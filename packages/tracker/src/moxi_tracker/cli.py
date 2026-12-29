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
from moxi import times
from moxi.config import ConfigError

from . import access, answers, reports, settings, store
from .module import SUMMARY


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
    places.add_parser("list", help="List named places")
    args = parser.parse_args(argv)

    try:
        if args.command == "status":
            return _status(as_json=args.json)
        if args.command == "add":
            return _add(args, caller.caller)
        if args.command == "place":
            if args.place_command == "add":
                return _add_place(args)
            return _list_places()
    except (ConfigError, sqlite_store.StoreError, OSError, sqlite3.Error, ValueError) as exc:
        print(f"{prog} {args.command}: {exc}", file=sys.stderr)
        return getattr(exc, "exit_code", codes.USAGE if isinstance(exc, ValueError) else codes.ERROR)
    parser.print_help()
    return codes.OK


def _time(text: str) -> float:
    try:
        return reports.number(times.read_local(text), "time")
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


def _list_places() -> int:
    with store.reading() as conn:
        places = store.read_places(conn)
    for place in places.values():
        if place.position is None:
            print(f"{place.name} (events only)")
        else:
            print(f"{place.name} ({place.radius_m:g} m radius)")
    if not places:
        print("No named places")
    return codes.OK


def _status(*, as_json: bool) -> int:
    config = settings.current()
    switches = {key: config[key] for key in settings.SWITCHES}
    path = store.store_path()
    exists = path.is_file()
    problem = store.privacy_issue(path)
    private = False if problem else True if exists else None
    if as_json:
        print(json.dumps({"store": {"path": str(path), "exists": exists, "private": private},
                          "reports": 0, "places": 0, "switches": switches}))
    else:
        print(f"Store: {path}")
        if problem:
            print(f"  Not private: {problem}")
        elif exists:
            print("  Private")
        else:
            print("  Not created yet")
        print("Reports: 0")
        print("Places:  0")
        for key, enabled in switches.items():
            print(f"{key}: {'on' if enabled else 'off'}")
    return 0
