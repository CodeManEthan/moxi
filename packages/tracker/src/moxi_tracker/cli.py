"""The moxi tracker command."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from .module import SUMMARY
from .store import privacy_issue, store_path


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi tracker") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=SUMMARY)
    commands = parser.add_subparsers(dest="command")
    status = commands.add_parser("status", help="Show the Tracker store and its settings")
    status.add_argument("--json", action="store_true", help="Write the status as JSON")
    args = parser.parse_args(argv)
    if args.command == "status":
        return _status(as_json=args.json)
    parser.print_help()
    return 0


def _status(*, as_json: bool) -> int:
    path = store_path()
    exists = path.is_file()
    problem = privacy_issue(path)
    private = False if problem else True if exists else None
    if as_json:
        print(json.dumps({"store": {"path": str(path), "exists": exists, "private": private},
                          "reports": 0, "places": 0}))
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
    return 0
