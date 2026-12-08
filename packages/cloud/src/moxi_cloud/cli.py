"""`moxi cloud`: a Claude Code cloud session set up with Moxi and the project's data."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi cloud") -> int:
    parser = argparse.ArgumentParser(
        prog=prog, description="Set up a Claude Code cloud session with your chosen Moxi "
                               "modules and the project's data.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    args = parser.parse_args(argv)
    if args.verb is None:
        parser.print_help()
        return 2
    return args.run(args)


__all__ = ["main"]
