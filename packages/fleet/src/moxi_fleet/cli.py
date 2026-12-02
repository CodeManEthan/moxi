"""`moxi fleet`: the fleet lead's verb.

    moxi fleet show [--json]

`show` prints exactly what a fleet lead started here would read at its start: the role
and the task paths for the modules installed, then the tool list, read fresh. With
`--json` it prints the same parts as one object, `role` and `tools`, each the text the
start row gives, and `text`, the two joined as the row joins them.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi fleet") -> int:
    parser = argparse.ArgumentParser(
        prog=prog, description="The fleet lead: a session over the other agents, given its "
                               "role, its task paths and the Moxi modules installed at "
                               "every start.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True
    show = verbs.add_parser(
        "show", help="print what a fleet lead started here would read",
        description="Print the start text a fleet lead started here would read: its role "
                    "and task paths for the modules installed, then the tool list.")
    show.add_argument("--json", action="store_true",
                      help="print the parts as one JSON object: role, tools and text")
    show.set_defaults(run=_show)
    args = parser.parse_args(argv)
    return args.run(args)


def _show(args: argparse.Namespace) -> int:
    from . import api

    parts = api.parts()
    if args.json:
        print(json.dumps({"role": parts.role, "tools": parts.tools, "text": parts.text()},
                         indent=2))
    else:
        print(parts.text())
    return 0


__all__ = ["main"]
