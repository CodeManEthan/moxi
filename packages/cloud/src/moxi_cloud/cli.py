"""`moxi cloud`: a Claude Code cloud session set up with Moxi and the project's data.

    moxi cloud script [--env]
    moxi cloud setup

`script` prints the setup script for a cloud environment's Setup script box, the same
for every project (`moxi_cloud.script`); `--env` prints the `NAME=value` lines for its
Environment variables box instead. A refusal prints its line on stderr, nothing on
stdout, and exits 1.

`setup` runs inside a cloud session (`moxi_cloud.setup`): one line per piece, then exit
0 whatever it skipped; outside a session it refuses and exits 1. It runs only in a cloud
session's VM, so on Windows, macOS and your own Linux machine it refuses.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

PROG = "moxi cloud"


def _write(text: str) -> None:
    """Write `text` to stdout as UTF-8 bytes with its `\\n` line ends as they are, on
    every system."""
    out = getattr(sys.stdout, "buffer", None)
    if out is None:
        sys.stdout.write(text)
        sys.stdout.flush()
        return
    sys.stdout.flush()
    out.write(text.encode("utf-8"))
    out.flush()


def _refuse(verb: str, line: str) -> int:
    print(f"{PROG} {verb}: {line}", file=sys.stderr)
    return 1


def _script(args) -> int:
    from moxi.config import ConfigError

    from . import script, settings

    if args.env:
        try:
            cloud = settings.read()
        except ConfigError as exc:
            return _refuse("script", str(exc))
        _write("".join(f"{line}\n" for line in script.env_lines(cloud)))
        return 0
    made = script.make()
    if made.text is None:
        return _refuse("script", made.refused or "refused")
    _write(made.text)
    return 0


def _setup(args) -> int:
    from . import setup

    return setup.run(say=lambda line: print(line, flush=True),
                     say_err=lambda line: print(line, file=sys.stderr))


def main(argv: Sequence[str] | None = None, *, prog: str = PROG) -> int:
    parser = argparse.ArgumentParser(
        prog=prog, description="Set up a Claude Code cloud session with your chosen Moxi "
                               "modules and the project's data.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    p = verbs.add_parser(
        "script", help="print the setup script for a cloud environment",
        description="Print the setup script for a cloud environment's Setup script box, "
                    "the same for every project. It writes nothing. Each print carries "
                    "its own made time, so pasting a newly printed script rebuilds the "
                    "environment's cache.")
    p.add_argument("--env", action="store_true",
                   help="print the NAME=value lines for the environment's Environment "
                        "variables box instead (anyone who uses the environment can "
                        "read them: no secrets)")
    p.set_defaults(run=_script)
    p = verbs.add_parser(
        "setup", help="set up this cloud session (run inside the session)",
        description="Inside a Claude Code cloud session: take the setup script's block "
                    "out of CLAUDE.md, find the attached clones, work out and record the "
                    "session's project, name the repos still to attach, place loadout and "
                    "name the files to read, and hand the project's export to memory. "
                    "Safe to run again after attaching a repo; exits 0 whatever it "
                    "skipped. Outside a cloud session it refuses.")
    p.set_defaults(run=_setup)
    args = parser.parse_args(argv)
    if args.verb is None:
        parser.print_help()
        return 2
    return args.run(args)


__all__ = ["main"]
