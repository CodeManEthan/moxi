"""`moxi tunnel`: give a loopback service an address, from the command line.

    moxi tunnel status [--json] [--check]
    moxi tunnel add TARGET [--provider tailscale|cloudflare] [--port N] [--hostname H]
                           [--replace] [--loopback-port PORT] [--yes] [--request ID]
                           [--json]
    moxi tunnel remove TARGET [--forget] [--yes] [--request ID] [--json]
    moxi tunnel repair [--yes] [--request ID] [--json]

TARGET is `<module>/<name>`, or the bare name when only one module declares it. An agent's
own web server is `services/NAME`, the service it registered, with `--loopback-port PORT`,
where it listens on 127.0.0.1; it opens on the person's own devices alone, and any run may
take its address off with `remove`. Every act
that changes a provider's config prints its lines, a question first, and asks the person
once. The person at their own terminal answers `[y/N]`, or `--yes` answers yes for them
and the lines are still printed. For any other run `--yes` is read as nothing: the act
changes nothing, asks the person through the launcher, prints the request's ID and exits
75; after the person's yes the same command with `--request ID` acts. Where no request
can be made (no launcher, or one older than interface 12, nobody to reach, words longer
than the launcher takes) it exits 3 and names the command for the person to run at their
own terminal. The check stops a slip and guides agents that follow their rules: any
program of this user can still call the provider itself.

Exit codes: 0 ok; 1 a provider command failed, its stderr shown unchanged; 2 usage; 3
refused (a prerequisite is missing, the port is taken, no confirmation, a bad declaration,
the person's no, a request out of time, used or for another plan, or for `repair`
something left for the user); 75 a lock is busy, what the act would do changed while it
waited, or a request waits for the person's answer. With `--json` a failure prints
`{"error": ..., "fix": ...}`, and a waiting request adds `"request": ID`.

`status --json` prints `{"targets": [...], "displaced": [...]}`: one object per declared
or recorded target with `module`, `name`, `reach`, `exposure`, `provider`, `state`, `url`,
`host`, `port`, `target`, `change`, `displaced`, `applied_at` and `detail`, and with
`--check` a `check` field holding the live comparison's state; then one object per copy in
`displaced/`, a pending one marked with what settles it.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict

from moxi import exit as codes
from moxi import files
from moxi.config import ConfigError

from . import acts, asking
from .errors import TunnelError

_PROVIDERS = ("tailscale", "cloudflare")
_YES = "answer yes, for the person at their own terminal; the lines still print"
_REQUEST = "act on the person's yes to request ID, which this command asked for"


def _port(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a port number") from None
    if not 0 < value < 65536:
        raise argparse.ArgumentTypeError("must be a port from 1 to 65535")
    return value


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog, description="Give a module's loopback service an address something off "
                               "the box can reach: Tailscale Serve for your own devices, "
                               "Tailscale Funnel for public callers, or a Cloudflare "
                               "named tunnel for either. Only the person at their "
                               "own terminal says yes to an act; any other run asks them "
                               "through the launcher. The check stops a slip; any program "
                               "of this user can still call the provider itself.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    p = verbs.add_parser("status", help="every target, its address and state",
                         description="Every declared or recorded target, with reach, "
                                     "exposure, provider, state, URL and loopback port, "
                                     "then the copies of foreign config in displaced/.")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--check", action="store_true",
                   help="also compare each entry with the live config")

    p = verbs.add_parser("add", help="turn a target on",
                         description="Turn a target on. On a recorded target with another "
                                     "provider, switch it. services/NAME with "
                                     "--loopback-port PORT is an agent's own web server, "
                                     "checked first and opened on the person's own devices "
                                     "alone; a new PORT keeps its address.")
    p.add_argument("target", metavar="TARGET")
    p.add_argument("--provider", choices=_PROVIDERS, help="the provider (default tailscale)")
    p.add_argument("--port", type=_port, help="the outside port")
    p.add_argument("--hostname", metavar="H", help="the hostname (Cloudflare only)")
    p.add_argument("--replace", action="store_true",
                   help="take over the port from config Moxi did not apply; a copy is kept")
    p.add_argument("--loopback-port", type=_port, metavar="PORT",
                   help="for your own server, services/NAME: the port it listens on, on "
                        "127.0.0.1")
    p.add_argument("--yes", action="store_true", help=_YES)
    p.add_argument("--request", metavar="ID", help=_REQUEST)
    p.add_argument("--json", action="store_true", help="print JSON")

    p = verbs.add_parser("remove", help="turn a target off",
                         description="Turn a target off. It also removes an orphan, and "
                                     "undoes a replace that has not settled. Any run may "
                                     "take an agent's own server's address off, "
                                     "services/NAME, with no question.")
    p.add_argument("target", metavar="TARGET")
    p.add_argument("--forget", action="store_true",
                   help="drop it from the record and leave the live config alone")
    p.add_argument("--yes", action="store_true", help=_YES)
    p.add_argument("--request", metavar="ID", help=_REQUEST)
    p.add_argument("--json", action="store_true", help="print JSON")

    p = verbs.add_parser("repair", help="put every entry right that tunnel can",
                         description="Settle every pending replace, then re-apply missing, "
                                     "moved and half-done entries and move renamed ones to "
                                     "the machine's new name.")
    p.add_argument("--yes", action="store_true", help=_YES)
    p.add_argument("--request", metavar="ID", help=_REQUEST)
    p.add_argument("--json", action="store_true", help="print JSON")
    return parser


def _command(args) -> tuple[str, ...]:
    """The act's command as the person runs it at their own terminal."""
    return asking.command(args.verb, getattr(args, "target", None),
                          provider=getattr(args, "provider", None),
                          port=getattr(args, "port", None),
                          hostname=getattr(args, "hostname", None),
                          replace=getattr(args, "replace", False),
                          forget=getattr(args, "forget", False),
                          loopback_port=getattr(args, "loopback_port", None),
                          program=args.program)


def _asker(args):
    out = sys.stderr if getattr(args, "json", False) else sys.stdout
    return asking.asker(_command(args), yes=args.yes, out=out, request=args.request)


def _status(args, out) -> int:
    got = acts.status(live=args.check)
    if args.json:
        print(json.dumps(got, indent=2), file=out)
        return codes.OK
    if not got["targets"]:
        print("no target is declared or recorded", file=out)
    for row in got["targets"]:
        key = f"{row['module']}/{row['name']}"
        if row["state"] is None:
            print(f"{key}  {row['reach']}  off", file=out)
            continue
        line = (f"{key}  {row['reach']}  {row['exposure']}  {row['provider']}  "
                f"{row['state']}  {row['url']}  -> 127.0.0.1:{row['target']}")
        if args.check:
            line += f"  [{row['check']}]"
        print(line, file=out)
        for extra in (row.get("check_detail"), row["detail"]):
            if extra:
                print(f"    {extra}", file=out)
        if row.get("fix"):
            print(f"    fix: {row['fix']}", file=out)
    for copy in got["displaced"]:
        mark = "pending, settled by moxi tunnel repair or remove" if copy["pending"] else "kept"
        print(f"displaced: {copy['path']} (port {copy['port']}, {mark})", file=out)
    return codes.OK


def _show(outcome: acts.Outcome, args, out) -> int:
    if args.json:
        address = asdict(outcome.address) if outcome.address else None
        print(json.dumps({"address": address, "notes": outcome.notes,
                          "code": outcome.code}, indent=2), file=out)
    else:
        for note in outcome.notes:
            print(note, file=out)
    return outcome.code


def _add(args, out) -> int:
    return _show(acts.add(args.target, provider_name=args.provider, port=args.port,
                          hostname=args.hostname, replace_=args.replace,
                          loopback_port=args.loopback_port, ask=_asker(args)), args, out)


def _remove(args, out) -> int:
    return _show(acts.remove(args.target, ask=_asker(args), forget=args.forget), args, out)


def _repair(args, out) -> int:
    return _show(acts.repair(ask=_asker(args)), args, out)


_VERBS = {"status": _status, "add": _add, "remove": _remove, "repair": _repair}


def _fail(args, name: str, reason: str, fix: str | None, code: int, *,
          request: str | None = None) -> int:
    if getattr(args, "json", False):
        got = {"error": reason, "fix": fix}
        if request is not None:
            got["request"] = request
        print(json.dumps(got), file=sys.stdout)
    else:
        print(f"{name}: {reason}", file=sys.stderr)
        if fix:
            print(f"  fix: {fix}", file=sys.stderr)
    return code


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi tunnel") -> int:
    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    name = f"{prog} {args.verb}"
    args.program = tuple(prog.split())
    try:
        return _VERBS[args.verb](args, sys.stdout)
    except TunnelError as exc:
        return _fail(args, name, exc.reason, exc.fix, exc.exit_code,
                     request=getattr(exc, "request", None))
    except files.LockTimeout as exc:
        return _fail(args, name, str(exc), "try again once it is done", exc.exit_code)
    except ConfigError as exc:
        return _fail(args, name, str(exc), exc.fix, exc.exit_code)


__all__ = ["main"]
