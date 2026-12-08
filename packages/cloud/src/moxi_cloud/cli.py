"""`moxi cloud`: a Claude Code cloud session set up with Moxi and the project's data.

    moxi cloud script [--env]
    moxi cloud setup
    moxi cloud start [KEY] [--task TEXT] [--open]

`script` prints the setup script for a cloud environment's Setup script box, the same
for every project (`moxi_cloud.script`); `--env` prints the `NAME=value` lines for its
Environment variables box instead. A refusal prints its line on stderr, nothing on
stdout, and exits 1.

`setup` runs inside a cloud session (`moxi_cloud.setup`): one line per piece, then exit
0 whatever it skipped; outside a session it refuses and exits 1. It runs only in a cloud
session's VM, so on Windows, macOS and your own Linux machine it refuses.

`start` runs on your machine and is a front on `api.start` (`moxi_cloud.start`): it
prints each line of the start's steps, then the session link, and exits 0; with
`--open` it also opens the link in the default browser. A refusal prints its line on
stderr and exits 1.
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


def _start(args) -> int:
    import os

    from . import api

    if args.key is not None:
        found = api.start(key=args.key, task=args.task)
    else:
        found = api.start(root=os.getcwd(), task=args.task)
    for line in found.lines:
        print(line.text, flush=True)
    if found.refused is not None:
        return _refuse("start", found.refused)
    if found.link:
        print(found.link, flush=True)
        if args.open:
            import webbrowser

            try:
                opened = webbrowser.open(found.link)
            except webbrowser.Error as exc:
                opened, why = False, str(exc)
            else:
                why = "no browser answered"
            if not opened:
                print(f"open: the link didn't open ({why}); open it by hand", flush=True)
    return found.code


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
    from .start import REMOTE_FORMS

    p = verbs.add_parser(
        "start", help="get a project's data ready and print its session link",
        description="Get a project's data ready on this machine, then print the link that "
                    "starts its cloud session with the project's repo and its data repos "
                    "cloned: the loadout folder checked current on GitHub, memory's export "
                    "made, and the notes line. It pushes nothing of yours.",
        epilog=f"The project's origin remote must name a GitHub repo: {REMOTE_FORMS}.")
    p.add_argument("key", metavar="KEY", nargs="?",
                   help="a projects key (needs projects); default: the git checkout "
                        "this folder is in")
    p.add_argument("--task", metavar="TEXT", help="the session's first message")
    p.add_argument("--open", action="store_true",
                   help="open the link in the default browser as well")
    p.set_defaults(run=_start)
    args = parser.parse_args(argv)
    if args.verb is None:
        parser.print_help()
        return 2
    return args.run(args)


__all__ = ["main"]
