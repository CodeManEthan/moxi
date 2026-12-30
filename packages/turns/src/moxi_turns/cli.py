"""`moxi turns`: a child session's report, the outcomes of a session's children, and the
guards' hook in a Claude Code cloud session.

    moxi turns report TEXT
    moxi turns report --file PATH
    moxi turns report --finding TEXT [--topic TOPIC]
    moxi turns report --topics "TOPIC, TOPIC[, TOPIC]"
    moxi turns report --topic TOPIC --done
    moxi turns reports [SESSION] [--json]
    moxi turns cloud-hook enable --expect -
    moxi turns cloud-hook disable

`report` hands the text to this session's own endpoint, found by this process as turns
finds any session, which keeps it for the check at the session's Stop: it prints
`report held: the check runs when you stop. Stop now.` (a Claude Code fork is told
`End with one word.` in place of `Stop now.`; the first report after the person's next
prompt reached the session says to search for it first), or, with `--finding`, posts one
unchecked finding at once. A duty that groups findings by topic takes `--topics` first,
naming two or three topics, then each finding with `--topic TOPIC`, and one
`--topic TOPIC --done` line for each finished topic; a refused step exits 3 with its
reason. It refuses `no-report-owed` (exit 3) when the session owes no report now. Nothing
in a final report is sent anywhere until the Stop accepts it. `reports` lists the recorded
outcomes of SESSION's children (default: this session's, or every session's outside
one), oldest first; `--json` prints them as a list of objects with `at`, `parent`,
`child`, `session`, `invocation`, `outcome`, `tries`, `reason`, `by` and `check_ms`.
Exit 1 when no session's endpoint can be reached, 2 for usage.

`cloud-hook enable` is a step of a cloud setup script, never typed. It reads on stdin what
the script expects to find (`moxi_turns.cloud_guards`), places the guards' hook in Claude
Code's user settings, and lets the guards decide there only when everything matches; else
it says what differs, one line each, and exits 1, and the hook allows nothing.
`cloud-hook disable` takes the hook out. Both exit 1 when a file can't be changed.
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
                                     "session's turns: a child session's report, and the "
                                     "guards' hook in a cloud session.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True
    p = verbs.add_parser("report", help="send this session's report for its check")
    p.add_argument("text", nargs="?", help="the report")
    p.add_argument("--file", type=Path, help="read the report from this file")
    p.add_argument("--finding", action="store_true",
                   help="send an unchecked finding without ending the child")
    p.add_argument("--topic", metavar="TOPIC",
                   help="the topic a finding or a --done line is about")
    p.add_argument("--topics", metavar="TOPICS",
                   help="name two or three topics, separated by commas, before the "
                        "first finding")
    p.add_argument("--done", action="store_true",
                   help="send the --topic's one done line")
    p = verbs.add_parser("reports", help="list the outcomes of a session's children")
    p.add_argument("session", nargs="?", help="the parent session's id")
    p.add_argument("--json", action="store_true", help="print JSON")
    p = verbs.add_parser("cloud-hook", help="let the guards decide in this Claude Code "
                                            "cloud session, or stop it")
    acts = p.add_subparsers(dest="act", metavar="ACT")
    acts.required = True
    p = acts.add_parser("enable", help="place the hook, a cloud setup script's step")
    p.add_argument("--expect", choices=("-",), required=True,
                   help="read what the script expects to find on stdin")
    acts.add_parser("disable", help="take the hook out")
    return parser


def _own_session():
    from .client import find

    return find(pid=os.getpid())


def _topic_usage(args) -> str | None:
    """Why the topic flags are given wrongly, or None."""
    given = args.text is not None or args.file is not None
    if args.topics is not None:
        if given or args.finding or args.topic is not None or args.done:
            return "--topics stands alone: give no text, --finding, --topic or --done"
    elif args.done:
        if args.topic is None or given or args.finding:
            return "--done takes --topic TOPIC alone: give no text or --finding"
    elif args.topic is not None and not args.finding:
        return "--topic names a finding's topic: add --finding, or --done"
    return None


def _report(args, out) -> int:
    wrong = _topic_usage(args)
    if wrong is not None:
        print(f"{PROG} report: {wrong}", file=sys.stderr)
        return codes.USAGE
    if args.topics is not None or args.done:
        return _send(args, out, None)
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
    return _send(args, out, text)


def _send(args, out, text: str | None) -> int:
    from .client import TurnsError

    session = _own_session()
    if session is None:
        print(f"{PROG} report: this process runs in no session turns can reach",
              file=sys.stderr)
        return codes.ERROR
    try:
        answer = session.report(text, finding=args.finding, topic=args.topic,
                                topics=args.topics, done=args.done)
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
        tries = f"  tries {r['tries']}" if r.get("tries") is not None else ""
        by = f"  by {r['by']}" if r.get("by") else ""
        print(f"{when}  {r.get('child')}  {r.get('outcome')}{tries}{by}  "
              f"{r.get('invocation')}{reason}", file=out)
    return codes.OK


def _cloud_hook(args, out) -> int:
    from . import claude_cloud

    where = f"{PROG} cloud-hook {args.act}"
    try:
        if args.act == "disable":
            for line in claude_cloud.disable() or ["the cloud hook isn't placed"]:
                print(line, file=out)
            return codes.OK
        # Bytes that aren't UTF-8 match nothing, so they are refused as any other text.
        differs = claude_cloud.enable(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except (claude_cloud.CloudHookError, LookupError) as exc:
        print(f"{where}: {exc}", file=sys.stderr)
        return codes.ERROR
    if differs:
        for line in differs:
            print(f"{where}: {line}", file=sys.stderr)
        print(f"{where}: the guards allow nothing here; where their hook is placed, "
              "what they refuse stays refused", file=sys.stderr)
        return codes.ERROR
    print("the guards decide in this cloud session", file=out)
    return codes.OK


_VERBS = {"cloud-hook": _cloud_hook, "report": _report, "reports": _reports}


def main(argv: Sequence[str] | None = None, *, prog: str = PROG) -> int:
    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    return _VERBS[args.verb](args, sys.stdout)
