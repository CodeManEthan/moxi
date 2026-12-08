"""`moxi sessions cloud`: the list of cloud Claude Code sessions whose transcripts sessions
pulls, and `moxi-sessions-cloud`, the timer's console script.

    moxi sessions cloud add SESSION
    moxi sessions cloud list [--json]
    moxi sessions cloud pull [SESSION] [--json]
    moxi sessions cloud remove SESSION
    moxi-sessions-cloud --due

`add` records a session by its `session_` or `cse_` id or its claude.ai/code link, and
refuses any other form, exit 2. `list` shows each session's key and store id, state,
sources, last pull and its answer, lines stored, gaps, and what its pulls' turns have
cost. `pull` pulls one session, or every due one, now, and prints each result; it exits 1
when any pull failed. `remove` forgets a session and removes its stored copy; its rows
stay in memory's search until `moxi memory reindex`. Each refuses, exit 3, while
`cloud.enabled` is false, except `list` and `remove`. `moxi-sessions-cloud --due` is the
`cloud` timer's run, not a command a person types.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence

from moxi import log, times
from moxi.config import ConfigError

from . import cloud, cloudpull, settings

REMOVED_LINE = "its rows stay in memory's search until moxi memory reindex"


def add_parser(verbs) -> None:
    """Add the `cloud` verb and its own verbs to `moxi sessions`' subparsers."""
    parser = verbs.add_parser("cloud", help="the cloud Claude Code sessions sessions pulls",
                              description="Record cloud Claude Code sessions, pull their "
                                          "transcripts into a store on this machine, list "
                                          "and remove them.")
    acts = parser.add_subparsers(dest="cloud_verb", metavar="VERB")
    acts.required = True
    adder = acts.add_parser("add", help="record a cloud session by its id or link")
    adder.add_argument("session", metavar="SESSION",
                       help="a session_ or cse_ id, or its claude.ai/code link")
    lister = acts.add_parser("list", help="show every recorded cloud session")
    lister.add_argument("--json", action="store_true", help="print one JSON object")
    puller = acts.add_parser("pull", help="pull one session, or every due one, now")
    puller.add_argument("session", metavar="SESSION", nargs="?",
                        help="a session_ or cse_ id, or its link (default: every due one)")
    puller.add_argument("--json", action="store_true", help="print one JSON object")
    remover = acts.add_parser("remove", help="forget a session and remove its stored copy")
    remover.add_argument("session", metavar="SESSION", help="a session_ or cse_ id, or its link")


def run(args, prog: str) -> int:
    """Run `moxi sessions cloud <verb>`."""
    verb = args.cloud_verb
    try:
        if verb == "list":
            return _list(args)
        if verb == "remove":
            return _remove(args, prog)
        if not settings.cloud_enabled():
            print(f"{prog} cloud {verb}: {cloudpull.OFF_LINE}", file=sys.stderr)
            return 3
        if verb == "add":
            entry = cloud.cloud_add(args.session, source="hand")
            print(f"recorded {entry['key']} (store id {entry['store_id']})")
            return 0
        return _pull(args)
    except cloud.Refused as exc:
        print(f"{prog} cloud {verb}: {exc}", file=sys.stderr)
        return 2
    except ConfigError as exc:
        print(f"{prog} cloud {verb}: {exc}", file=sys.stderr)
        return 2


def _shown(stamp: str | None) -> str:
    seconds = cloud.stamp_seconds(stamp)
    return "-" if seconds is None else times.near(seconds)


def _list(args) -> int:
    rows = cloud.entries()
    if args.json:
        print(json.dumps({"sessions": rows, "leftover": cloud.read_list()["leftover"]},
                         indent=2))
        return 0
    if not rows:
        print("no cloud sessions recorded")
        return 0
    for entry in rows:
        cost = entry.get("cost_usd_total") or 0.0
        print(f"{entry['key']}  {entry['store_id']}  {entry['state']}  "
              f"from {','.join(entry['sources'])}  last pull {_shown(entry['last_pull_at'])} "
              f"{entry['last_answer'] or '-'}  {entry['lines_stored']} lines  "
              f"{len(entry['gaps'])} gaps  ${cost:.4f}")
        if entry.get("last_answer_line"):
            print(f"    {entry['last_answer_line']}")
    return 0


def _pull(args) -> int:
    results = cloudpull.cloud_pull(args.session)
    if args.json:
        print(json.dumps({"pulls": [p.as_dict() for p in results]}, indent=2))
    elif not results:
        print("no cloud session is due")
    for pulled in ([] if args.json else results):
        said = f"{pulled.new_lines} new lines, {pulled.lines_stored} stored" if pulled.ok \
            else pulled.line or ""
        print(f"{pulled.key}: {pulled.answer}  {said}".rstrip())
        if pulled.gap:
            print(f"    gap: {pulled.gap}")
    return 1 if any(_failed(p) for p in results) else 0


def _remove(args, prog: str) -> int:
    key, _ = cloud.parse(args.session)
    entry = cloudpull.remove(key)
    if entry is None:
        print(f"{prog} cloud remove: {key} is not recorded", file=sys.stderr)
        return 1
    print(f"removed {key} and its stored copy; {REMOVED_LINE}")
    return 0


def _failed(pulled: cloudpull.Pulled) -> bool:
    """True for a pull that counts as failed: `failed`, or `refused`, which the form
    check keeps from happening and which counts as a failure if it does."""
    return pulled.answer not in (cloud.OK, *cloud.MISSES)


def timer_main(argv: Sequence[str] | None = None) -> int:
    """`moxi-sessions-cloud`: the `cloud` timer's run."""
    parser = argparse.ArgumentParser(prog="moxi-sessions-cloud",
                                     description="Pull every due cloud session (the cloud "
                                                 "timer's run).")
    parser.add_argument("--due", action="store_true", required=True,
                        help="pull every due session")
    parser.parse_args(argv)
    logger = log.setup("sessions", logging.INFO)
    try:
        results = cloudpull.cloud_pull(None)
    except cloudpull.Off as exc:
        print(f"moxi-sessions-cloud: {exc}", file=sys.stderr)
        return 3
    except ConfigError as exc:
        print(f"moxi-sessions-cloud: {exc}", file=sys.stderr)
        return 2
    for pulled in results:
        logger.info("cloud pull %s: %s %s", pulled.key, pulled.answer, pulled.line or "")
    return 1 if any(_failed(p) for p in results) else 0


__all__ = ["REMOVED_LINE", "add_parser", "run", "timer_main"]
