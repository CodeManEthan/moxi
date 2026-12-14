"""`moxi remote`: run one command on a recorded machine in a disposable tree, and sweep
stale marked work directories.

    moxi remote run NAME [--job JOB] [--from DIR | --no-tree]
                         [--env KEY=VALUE]... [--system-temp] [--timeout-s N]
                         (-- WORD... | --line TEXT)
    moxi remote sweep [NAME]... [--dry-run]
"""

from __future__ import annotations

import argparse
import math
import os
import re
import sys
from collections.abc import Sequence

from moxi import exit as codes

from . import run, sweep

_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _positive_seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("is not a number of seconds") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be a finite number above 0")
    return value


def _env(text: str) -> tuple[str, str]:
    key, mark, value = text.partition("=")
    if not mark or not _ENV_NAME.fullmatch(key):
        raise argparse.ArgumentTypeError("must be KEY=VALUE with a portable environment name")
    return key, value


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog, description="Run commands on recorded machines in work directories "
                               "that remove themselves when the sender stops.")
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="VERB")
    p = verbs.add_parser("run", help="run a command on one recorded machine")
    p.add_argument("name", metavar="name".upper())
    p.add_argument("--job", help="name the work directory; unsafe characters become _")
    trees = p.add_mutually_exclusive_group()
    trees.add_argument("--from", dest="from_dir", metavar="DIR",
                       help="ship this directory's tracked and unignored files")
    trees.add_argument("--no-tree", action="store_true",
                       help="ship no files and run in an empty directory")
    p.add_argument("--env", action="append", default=[], type=_env, metavar="KEY=VALUE",
                   help="set one environment value on the far command")
    p.add_argument("--system-temp", action="store_true",
                   help="leave the far machine's temporary-directory variables alone")
    p.add_argument("--timeout-s", type=_positive_seconds, default=3600.0, metavar="N",
                   help="end the far command after this many seconds (default: 3600)")
    p.add_argument("--line", help="one command line in the far machine's shell; otherwise "
                                  "give command words after --")
    sw = verbs.add_parser("sweep", help="remove stale marked work directories")
    sw.add_argument("names", nargs="*", metavar="name".upper(),
                    help="recorded machines to sweep; with none, every machine reached by "
                         "ssh that holds a role of sweep.roles")
    sw.add_argument("--dry-run", action="store_true",
                    help="name what would go; remove, rename and record nothing")
    return parser


def _no_role(prog: str, roles: tuple[str, ...]) -> tuple[str, str]:
    """The note and fix for a bare sweep that reaches no machine, naming sweep.roles."""
    if not roles:
        return (f"{prog} sweep: no machine reached by ssh holds a role of sweep.roles, "
                "which is empty",
                "name the machines, or give sweep.roles a role: "
                "moxi config set remote sweep.roles --add test")
    which = roles[0] if len(roles) == 1 else "one of " + ", ".join(roles)
    return (f"{prog} sweep: no machine reached by ssh holds a role of sweep.roles "
            f"({', '.join(roles)})",
            f"name the machines, or add {which} to one's roles: --role replaces the list, "
            "so read them with moxi machines show NAME, then moxi machines set NAME "
            f"--role ROLE for each one it holds and --role {roles[0]}")


def _sweep(prog: str, names: list[str], *, dry_run: bool) -> int:
    try:
        machines = sweep.targets(names)
        roles = sweep.roles() if not machines else ()
    except run.RemoteError as exc:
        print(f"{prog} sweep: {exc.reason}", file=sys.stderr)
        if exc.fix:
            print(f"  fix: {exc.fix}", file=sys.stderr)
        return codes.ERROR
    if not machines:
        note, fix = _no_role(prog, roles)
        print(note, file=sys.stderr)
        print(f"  fix: {fix}", file=sys.stderr)
        return codes.OK
    results = []
    for machine in machines:
        result = sweep.sweep_machine(machine, dry_run=dry_run)
        print(sweep.line(result, dry_run=dry_run), flush=True)
        results.append(result)
    return codes.OK if all(result.swept for result in results) else codes.ERROR


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi remote") -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    command: list[str] = []
    if "--" in words:
        split = words.index("--")
        command = words[split + 1:]
        words = words[:split]
    try:
        args = _parser(prog).parse_args(words)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    if args.verb == "sweep":
        if command:
            print(f"{prog} sweep: takes no command after --", file=sys.stderr)
            return codes.USAGE
        return _sweep(prog, args.names, dry_run=args.dry_run)
    if args.verb != "run":
        return codes.USAGE
    if args.line is not None and command:
        print(f"{prog} run: --line and command words after -- are two command forms",
              file=sys.stderr)
        print("  fix: give one of them", file=sys.stderr)
        return codes.USAGE
    if args.line is None and not command:
        print(f"{prog} run: no command after --", file=sys.stderr)
        print("  fix: give -- WORD..., or --line TEXT", file=sys.stderr)
        return codes.USAGE
    try:
        request = run.Request(name=args.name, job=args.job, from_dir=args.from_dir,
                              no_tree=args.no_tree, env=tuple(args.env),
                              system_temp=args.system_temp, timeout_s=args.timeout_s,
                              command=tuple(command), line=args.line, cwd=os.getcwd())
        return run.run(request)
    except run.RemoteError as exc:
        print(f"{prog} run: {exc.reason}", file=sys.stderr)
        if exc.fix:
            print(f"  fix: {exc.fix}", file=sys.stderr)
        return exc.exit_code


__all__ = ["main"]
