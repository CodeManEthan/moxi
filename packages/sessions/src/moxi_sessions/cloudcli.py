"""`moxi sessions cloud`: the list of cloud Claude Code sessions whose transcripts sessions
pulls, and `moxi-sessions-cloud`, the timer's console script.

    moxi sessions cloud add SESSION
    moxi sessions cloud list [--json]
    moxi sessions cloud pull [SESSION] [--json]
    moxi sessions cloud enable
    moxi sessions cloud remove SESSION
    moxi-sessions-cloud --due
    moxi-sessions-cloud --took SESSION --at TIME [--identity NAME]

`add` records a session by its `session_` or `cse_` id or its claude.ai/code link, and
refuses any other form, exit 2. `list` shows each session's key and store id, state,
sources, last pull and its answer, lines stored and gaps. `pull` pulls one session, or
every due one, now, and prints each result; it exits 1 when any pull failed. `remove`
forgets a session and removes its stored copy; its rows stay in memory's search until
`moxi memory reindex`. Each refuses, exit 3, while `cloud.enabled` is false, except `list`,
`remove` and `enable`.

**While pulls are stopped** (`moxi_sessions.cloudstop`), `list` says so first, `add`
records the session and says so, and `pull` starts nothing and exits 3 with the words.
`enable` ends the stop: it prints why pulls stopped and asks the person at the terminal for
a yes. Without a terminal of a person's own it changes nothing and exits 3.

`moxi-sessions-cloud --due` is the `cloud` timer's run, not a command a person types. While
pulls are stopped it logs the words and exits 0.

`moxi-sessions-cloud --took SESSION --at TIME [--identity NAME]` is the child the
connector's `startup` hand-off starts (`moxi_sessions.cloudtook`), not a command a person
types either. `TIME` is the hand-over's, UTC (`cloud.handover_stamp`), and `NAME` the
identifier the call gave; `--identity` goes with `--took` alone, and a missing or blank one
means no name. It records the session (source `startup`), its hand-over and its name under
one write of the list (`cloud.record_handover`). When that changed the entry's name (or
set it first) and a copy of the session is stored, it tells the hearers of
`moxi.sessions.stored` its store id (`cloudpull.tell_stored`), which starts no `claude`.
Then it pulls the session that hand-over made its identifier's previous one, if any
(`cloudtook.pull_previous`). While pulls are
stopped it records the id, logs the stop's words, starts no `claude` and exits 0; with
`cloud.enabled` off it records and pulls nothing and exits 0. A bad form or time, or a
config that can't be read, logs one line and exits 2; a list that can't be written, or a
pull that failed, logs one line and exits 1.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence

from moxi import log, terminal, times
from moxi.config import ConfigError

from . import cloud, cloudpull, cloudstop, settings

NOT_STOPPED_LINE = "cloud copies aren't stopped"
PERSON_LINE = "a person runs this in a terminal of their own; nothing was changed"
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
    acts.add_parser("enable", help="turn copying on again after Moxi stopped it",
                    description="Say why Moxi stopped copying cloud sessions, ask for a "
                                "yes, and turn copying on again.")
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
        if verb == "enable":
            return _enable(prog)
        if not settings.cloud_enabled():
            print(f"{prog} cloud {verb}: {cloudpull.OFF_LINE}", file=sys.stderr)
            return 3
        if verb == "add":
            entry = cloud.cloud_add(args.session, source="hand")
            print(f"recorded {entry['key']} (store id {entry['store_id']})")
            stop = cloudstop.stopped()
            if stop is not None:
                print(cloudstop.words(stop))
            return 0
        return _pull(args)
    except cloudstop.Stopped as exc:
        if getattr(args, "json", False):
            print(json.dumps({"pulls": [], "stop": cloudstop.as_dict(exc.stop)}, indent=2))
        print(f"{prog} cloud {verb}: {exc}", file=sys.stderr)
        return 3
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
    stop = cloudstop.stopped()
    if args.json:
        print(json.dumps({"stop": cloudstop.as_dict(stop), "sessions": rows,
                          "leftover": cloud.read_list()["leftover"]}, indent=2))
        return 0
    if stop is not None:
        print(cloudstop.words(stop))
    if not rows:
        print("no cloud sessions recorded")
        return 0
    for entry in rows:
        print(f"{entry['key']}  {entry['store_id']}  {entry['state']}  "
              f"from {','.join(entry['sources'])}  last pull {_shown(entry['last_pull_at'])} "
              f"{entry['last_answer'] or '-'}  {entry['lines_stored']} lines  "
              f"{len(entry['gaps'])} gaps")
        if entry.get("last_answer_line"):
            print(f"    {entry['last_answer_line']}")
    return 0


def _pull(args) -> int:
    results = cloudpull.cloud_pull(args.session)
    stop = next((p.stop for p in results if p.stop is not None), None)
    if args.json:
        print(json.dumps({"pulls": [p.as_dict() for p in results],
                          "stop": cloudstop.as_dict(stop)}, indent=2))
    elif not results:
        print("no cloud session is due")
    for pulled in ([] if args.json else results):
        said = f"{pulled.new_lines} new lines, {pulled.lines_stored} stored" if pulled.ok \
            else pulled.line or ""
        print(f"{pulled.key}: {pulled.answer}  {said}".rstrip())
        if pulled.gap:
            print("    turns are missing before what this pull brought")
    if stop is not None:
        print(cloudstop.words(stop), file=sys.stderr)
        return 3
    return 1 if any(_failed(p) for p in results) else 0


def _is_person() -> bool:
    """Whether a person is at this run's terminal: one on stdin and on stdout, and no
    agent's session above the run."""
    return (terminal.keyboard() and terminal.keyboard(sys.stdout)
            and terminal.agent() is None)


def _enable(prog: str) -> int:
    stop = cloudstop.stopped()
    if stop is None:
        print(NOT_STOPPED_LINE)
        return 0
    print(cloudstop.words(stop))
    if not _is_person():
        print(f"{prog} cloud enable: {PERSON_LINE}", file=sys.stderr)
        return 3
    try:
        said = input("Turn copying on again? [y/N] ").strip().lower()
    except EOFError:
        said = ""
    if said not in ("y", "yes"):
        print("copying stays stopped")
        return 1
    try:
        is_ended = cloudstop.end(stop)
    except OSError as exc:
        print(f"{prog} cloud enable: the stop file couldn't be removed: {exc}",
              file=sys.stderr)
        return 1
    if not is_ended:
        print(f"{prog} cloud enable: copying stopped again meanwhile, for another reason; "
              "run it once more", file=sys.stderr)
        return 1
    print("copying is on again")
    if not settings.cloud_enabled():
        print(cloudpull.OFF_LINE)
    return 0


def _remove(args, prog: str) -> int:
    key, _ = cloud.parse(args.session)
    entry = cloudpull.remove(key)
    if entry is None:
        print(f"{prog} cloud remove: {key} is not recorded", file=sys.stderr)
        return 1
    print(f"removed {key} and its stored copy; {REMOVED_LINE}")
    return 0


def _failed(pulled: cloudpull.Pulled) -> bool:
    """True for a pull that counts as failed: any answer but a copy, and Claude Code's word
    that the session doesn't exist or has no history."""
    return pulled.answer not in (cloud.OK, cloud.NOT_FOUND, cloud.NO_HISTORY)


def timer_main(argv: Sequence[str] | None = None) -> int:
    """`moxi-sessions-cloud`: the `cloud` timer's run, or the child of a hand-over."""
    parser = argparse.ArgumentParser(prog="moxi-sessions-cloud",
                                     description="Pull every due cloud session (the cloud "
                                                 "timer's run), or record a session "
                                                 "startup handed over and pull the one "
                                                 "before it.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--due", action="store_true", help="pull every due session")
    which.add_argument("--took", metavar="SESSION",
                       help="record a session startup handed over (with --at)")
    parser.add_argument("--at", metavar="TIME",
                        help="when startup handed it over, UTC (with --took)")
    parser.add_argument("--identity", metavar="NAME",
                        help="the identifier startup was given with it (with --took)")
    args = parser.parse_args(argv)
    if (args.took is None) != (args.at is None):
        parser.error("--took and --at go together")
    if args.identity is not None and args.took is None:
        parser.error("--identity goes with --took")
    logger = log.setup("sessions", logging.INFO)
    if args.took is not None:
        return _took(args.took, args.at, (args.identity or "").strip() or None, logger)
    try:
        results = cloudpull.cloud_pull(None)
    except cloudpull.Off as exc:
        print(f"moxi-sessions-cloud: {exc}", file=sys.stderr)
        return 3
    except cloudstop.Stopped as exc:
        logger.warning("%s", exc)
        return 0
    except ConfigError as exc:
        print(f"moxi-sessions-cloud: {exc}", file=sys.stderr)
        return 2
    for pulled in results:
        logger.info("cloud pull %s: %s %s", pulled.key, pulled.answer, pulled.line or "")
    return 1 if any(_failed(p) for p in results) else 0


def _took(session: str, at_text: str, identity: str | None, logger: logging.Logger) -> int:
    """`--took SESSION --at TIME [--identity NAME]`: record the hand-over, tell the
    hearers of a stored copy's new name, and pull the previous session."""
    from . import cloudtook

    at = cloud.handover_moment(at_text)
    if at is None:
        logger.error("cloud: %r is not a hand-over time; %s was not recorded", at_text,
                     session)
        return 2
    try:
        recorded = cloud.record_handover(session, at=at, identity=identity)
        if recorded is None:
            logger.info("cloud: %s was not recorded: %s", session, cloudpull.OFF_LINE)
            return 0
        entry, previous, is_renamed = recorded
        logger.info("cloud: recorded %s from startup", entry["key"])
        if is_renamed and entry.get("lines_stored"):
            cloudpull.tell_stored([entry["store_id"]])
        if previous is None:
            return 0
        stop = cloudstop.stopped()
        if stop is not None:
            logger.warning("%s", cloudstop.words(stop))
            return 0
        if not settings.cloud_enabled():
            logger.info("cloud: %s was not pulled: %s", previous, cloudpull.OFF_LINE)
            return 0
        wait_s, _, _ = settings.cloud_limits()
        pulled = cloudtook.pull_previous(previous, wait_s=wait_s)
    except cloud.Refused as exc:
        logger.error("cloud: %s", exc)
        return 2
    except cloudstop.Stopped as exc:
        logger.warning("%s", exc)
        return 0
    except ConfigError as exc:
        logger.error("cloud: %s was not handled: %s", session, exc)
        return 2
    except OSError as exc:
        logger.error("cloud: %s was not handled: %s", session, exc)
        return 1
    if pulled.line == cloudpull.NOT_LISTED:
        logger.info("cloud: %s was removed before its pull began; nothing was copied",
                    previous)
        return 0
    is_failed = _failed(pulled)
    logger.log(logging.WARNING if is_failed else logging.INFO, "cloud pull %s: %s %s",
               pulled.key, pulled.answer, pulled.line or "")
    return 1 if is_failed else 0


__all__ = ["NOT_STOPPED_LINE", "PERSON_LINE", "REMOVED_LINE", "add_parser", "run", "timer_main"]
