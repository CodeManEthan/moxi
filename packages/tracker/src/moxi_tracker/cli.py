"""The moxi tracker command."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from moxi import exit as codes
from moxi.config import ConfigError

from . import access, settings
from .module import SUMMARY
from .store import privacy_issue, store_path


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi tracker") -> int:
    caller = access.who()
    if caller.caller is access.Caller.REFUSED:
        print(f"{prog}: refused: {caller.reason}.", file=sys.stderr)
        return codes.REFUSED
    parser = argparse.ArgumentParser(prog=prog, description=SUMMARY)
    commands = parser.add_subparsers(dest="command")
    status = commands.add_parser("status", help="Show the Tracker store and its settings")
    status.add_argument("--json", action="store_true", help="Write the status as JSON")
    args = parser.parse_args(argv)
    if args.command == "status":
        try:
            return _status(as_json=args.json)
        except ConfigError as exc:
            print(f"{prog} status: {exc}", file=sys.stderr)
            return exc.exit_code
    parser.print_help()
    return 0


def _status(*, as_json: bool) -> int:
    config = settings.current()
    switches = {key: config[key] for key in settings.SWITCHES}
    path = store_path()
    exists = path.is_file()
    problem = privacy_issue(path)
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
