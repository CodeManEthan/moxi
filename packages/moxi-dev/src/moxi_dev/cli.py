"""The `moxi-dev` command: one verb per tool, each in a module of its own.

The command reads only the verb. Everything after it goes to that module's
`main(argv)`, which parses its own arguments and prints its own `--help`.
"""

from __future__ import annotations

import argparse
import sys

if sys.platform == "win32":
    # Every verb runs with the core loaded, as Moxi's other commands do, also a verb that
    # starts `git` before it imports the core.
    import moxi  # noqa: F401 -- importing is the point


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="moxi-dev",
        description="Moxi's contributor tools, run from a checkout of the repository. "
                    "`moxi-dev <verb> --help` shows a verb's own arguments.")
    verbs = parser.add_subparsers(dest="verb", metavar="<verb>", required=True)
    verbs.add_parser("cap", add_help=False,
                     help="cap [--workers N] [--] CMD [ARG...]: run one command in a "
                          "memory cap of its own")
    verbs.add_parser("check", add_help=False,
                     help="run the checks a change must pass before it merges")
    verbs.add_parser("contract", add_help=False,
                     help="contract [--staged] [PATH]: check a module's directory against "
                          "the module contract")
    verbs.add_parser("new", add_help=False,
                     help="new <module>: start a new package under packages/")
    verbs.add_parser("precheck", add_help=False,
                     help="show, run or describe stateless pre-check parts")
    verbs.add_parser("settle-changelogs", add_help=False,
                     help="settle-changelogs --target REV --tip REV: in a merge not "
                          "committed yet, keep a build's CHANGELOG lines under "
                          "## Unreleased where the target has released")
    verbs.add_parser("shots", add_help=False,
                     help="shots --since REV --out DIR [...]: screenshot the pages a change "
                          "touches and write their index.json")
    verbs.add_parser("stamp", add_help=False,
                     help="check that each web page's build stamp matches its sources")
    verbs.add_parser("timed", add_help=False,
                     help="timed [show|take|schedule|unschedule]: run the timed tests on "
                          "their own, read their record, or schedule the runs")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Read the verb and hand the rest of the arguments to its module's `main`."""
    args = list(sys.argv[1:] if argv is None else argv)
    verb = _parser().parse_args(args[:1]).verb
    if verb == "cap":
        from moxi_dev import cap
        return cap.main(args[1:])
    if verb == "check":
        from moxi_dev import check
        return check.main(args[1:])
    if verb == "contract":
        from moxi_dev import contract
        return contract.main(args[1:])
    if verb == "precheck":
        from moxi_dev import precheck
        return precheck.main(args[1:])
    if verb == "settle-changelogs":
        from moxi_dev import settle_changelogs
        return settle_changelogs.main(args[1:])
    if verb == "shots":
        from moxi_dev import shots
        return shots.main(args[1:])
    if verb == "stamp":
        from moxi_dev import stamp
        return stamp.main(args[1:])
    if verb == "timed":
        from moxi_dev import timed
        return timed.main(args[1:])
    from moxi_dev import new
    return new.main(args[1:])


if __name__ == "__main__":
    sys.exit(main())
