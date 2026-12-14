"""`moxi turns`: a child session's report, and the outcomes of a session's children.

    moxi turns report TEXT
    moxi turns report --file PATH
    moxi turns report --finding TEXT
    moxi turns reports [SESSION] [--json]

`report` hands the text to this session's own endpoint, found by this process as turns
finds any session, which keeps it for the check at the session's Stop: it prints
`report held: the check runs when you stop. Stop now.` (a Claude Code fork is told
`End with one word.` in place of `Stop now.`), or, with `--finding`, posts one unchecked
finding at once. It refuses `no-report-owed` (exit 3) when the session owes no report
now. Nothing in a final report is sent anywhere until the Stop accepts it. `reports` lists the recorded
outcomes of SESSION's children (default: this session's, or every session's outside
one), oldest first; `--json` prints them as a list of objects with `at`, `parent`,
`child`, `session`, `invocation`, `outcome`, `tries` and `reason`.
Exit 1 when no session's endpoint can be reached, 2 for usage.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from moxi import exit as codes
from moxi import times

from . import report as turns_report

PROG = "moxi turns"


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description="Drive a coding-agent "
                                     "session's turns: a child session's report.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True
    p = verbs.add_parser("report", help="send this session's report for its check")
    p.add_argument("text", nargs="?", help="the report")
    p.add_argument("--file", type=Path, help="read the report from this file")
    p.add_argument("--finding", action="store_true",
                   help="send an unchecked finding without ending the child")
    p = verbs.add_parser("reports", help="list the outcomes of a session's children")
    p.add_argument("session", nargs="?", help="the parent session's id")
    p.add_argument("--json", action="store_true", help="print JSON")
    return parser


def _own_session():
    from .client import find

    return find(pid=os.getpid())


def _report(args, out) -> int:
    if (args.text is None) == (args.file is None):
        print(f"{PROG} report: give the report as TEXT or --file PATH, one of them",
              file=sys.stderr)
        return codes.USAGE
    if args.file is not None:
        try:
            text = args.file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"{PROG} report: cannot read {args.file}: {exc}", file=sys.stderr)
            return codes.USAGE
    else:
        text = args.text
    if not text.strip():
        print(f"{PROG} report: the report is empty", file=sys.stderr)
        return codes.USAGE
    from .client import TurnsError

    session = _own_session()
    if session is None:
        print(f"{PROG} report: this process runs in no session turns can reach",
              file=sys.stderr)
        return codes.ERROR
    try:
        answer = session.report(text, finding=args.finding)
    except TurnsError as exc:
        print(f"{PROG} report: {exc}", file=sys.stderr)
        return codes.ERROR
    finally:
        session.close()
    if not answer.get("held"):
        print(f"{PROG} report: {answer.get('reason') or turns_report.NO_REPORT_OWED}",
              file=sys.stderr)
        return codes.REFUSED
    print(answer.get("reason") or turns_report.HELD, file=out)
    return codes.OK


def _reports(args, out) -> int:
    parent = args.session
    if parent is None:
        session = _own_session()
        if session is not None:
            parent = session.session_id
            session.close()
    rows = turns_report.outcomes(parent)
    if args.json:
        print(json.dumps(rows, indent=1), file=out)
        return codes.OK
    if not rows:
        print("no child reports recorded" + (f" for {parent}" if parent else ""), file=out)
        return codes.OK
    for r in rows:
        at = r.get("at")
        when = times.moment(at, show_seconds=True) if isinstance(at, (int, float)) else "?"
        reason = f"  {r['reason']}" if r.get("reason") else ""
        print(f"{when}  {r.get('child')}  {r.get('outcome')}  tries {r.get('tries')}  "
              f"{r.get('invocation')}{reason}", file=out)
    return codes.OK


_VERBS = {"report": _report, "reports": _reports}


def main(argv: Sequence[str] | None = None, *, prog: str = PROG) -> int:
    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    return _VERBS[args.verb](args, sys.stdout)
