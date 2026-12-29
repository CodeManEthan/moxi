"""`moxi fleet`: the fleet lead's verb.

    moxi fleet show [--json]

`show` prints the fleet lead's text for this computer: the role and the task paths for
the modules installed, then the whole tool list, read fresh. It lists every module. A
lead's start gives the same text with a shorter list where a package has a line of its
own in turns' block of package lines. With `--json` it prints the same parts as one
object, `role` and `tools`, and `text`, the two joined as the start row joins them.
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
        "show", help="print the fleet lead's text, with every module listed",
        description="Print the fleet lead's text here: its role and task paths for the "
                    "modules installed, then the tool list with every module. A lead's "
                    "start leaves out of the list each package that has a line of its "
                    "own there.")
    show.add_argument("--json", action="store_true",
                      help="print the parts as one JSON object: role, tools and text")
    show.set_defaults(run=_show)
    args = parser.parse_args(argv)
    return args.run(args)


def _show(args: argparse.Namespace) -> int:
    from . import api

    parts = api._parts(None, whole=True)
    if args.json:
        print(json.dumps({"role": parts.role, "tools": parts.tools, "text": parts.text()},
                         indent=2))
    else:
        print(parts.text())
    return 0


__all__ = ["main"]
