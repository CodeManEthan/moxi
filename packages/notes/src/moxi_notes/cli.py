"""`moxi notes`: where a session's notes live, from the command line.

    moxi notes dir [PATH] [--json]
    moxi notes handoffs dir [PATH]
    moxi notes snapshot
    moxi notes scan [--json]
    moxi notes setup
    moxi notes inbox list [--json]
    moxi notes inbox add SLUG
    moxi notes inbox rename SLUG NEW
    moxi notes validate [--json] [--unfiled] [--limit N]
    moxi notes backfill [--apply] [--json] [--limit N]
    moxi notes home-paths [--apply] [--json] [--limit N]

`dir` prints the notes directory for PATH (default: the working directory) and exits 1
when there is none; a warning goes to stderr. `snapshot` runs one pass of notes'
snapshot spec now and prints repo's line. `scan` prints what a snapshot would leave out
now and changes nothing; it exits 1 when that is any file, and its `--json` shape is
`moxi_notes.scan.JSON_SHAPE`, which its help prints. `validate` walks the notes and reports each
note's frontmatter against the types file; it writes nothing, exits 0 whatever it finds,
and 1 when the types file can't be used. `backfill` proposes the required keys a filed
note lacks and can be inferred, and writes them only with `--apply`. `home-paths` writes
each path under the home folder as `~` and each session path as its session id, only with
`--apply`, and commits nothing; its `--json` shape is `moxi_notes.home_paths.JSON_SHAPE`.
`setup` asks setup's questions
again and writes what they change, as `moxi install notes` does. `MOXI_NOTES_DIR` in this
command's own environment is passed as the override, as the launcher sets it for a launch. A refusal
prints its reason and the fix to stderr, and exits 1 (an error), 2 (usage or a bad
setting) or 3 (refused).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence

from moxi import exit as codes
from moxi import times
from moxi.config import ConfigError

from . import api
from .errors import NotesError

_PARSERS: dict[str, argparse.ArgumentParser] = {}


def _parser(prog: str) -> argparse.ArgumentParser:
    if prog in _PARSERS:
        return _PARSERS[prog]
    from .scan import JSON_SHAPE

    parser = argparse.ArgumentParser(
        prog=prog, description="Where each session keeps its notes. With the projects "
                               "module (moxi install projects), a project's own notes "
                               "folder wins.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    p = verbs.add_parser("dir", help="print the notes directory for a folder",
                         description="Print the notes directory for a folder; exit 1 "
                                     "when it has none.")
    p.add_argument("path", nargs="?", metavar="PATH",
                   help="the folder (default: the working directory)")
    p.add_argument("--json", action="store_true", help="print JSON")

    handoffs = verbs.add_parser("handoffs", help="the notes directory's handoffs folder",
                                description="The notes directory's handoffs folder.")
    actions = handoffs.add_subparsers(dest="action", metavar="ACTION")
    actions.required = True
    p = actions.add_parser("dir", help="print the handoffs folder for a folder",
                           description="Print the handoffs folder for a folder; exit 1 "
                                       "when it has no notes directory.")
    p.add_argument("path", nargs="?", metavar="PATH",
                   help="the folder (default: the working directory)")
    p = actions.add_parser("migrate", help="copy legacy handoffs under one identifier",
                           description="Plan a non-destructive copy of checked legacy "
                                       "handoffs into one identifier's folder. Writes "
                                       "only with --apply.")
    p.add_argument("--identifier", required=True, metavar="IDENTIFIER")
    p.add_argument("paths", nargs="*", metavar="PATH")
    p.add_argument("--all", action="store_true", dest="all_legacy")
    p.add_argument("--apply", action="store_true")

    verbs.add_parser("snapshot", help="commit a snapshot of the notes repo now",
                     description="Run one pass of notes' snapshot spec through repo's "
                                 "committer now and print its line. It takes no settle "
                                 "duty: an unpushed commit waits for the next pass.")

    p = verbs.add_parser(
        "scan", help="what a snapshot would leave out now, with rules and lines",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Judge the notes root's files as a snapshot would and print each one\n"
                    "it would leave out, with its rules and lines, and each one it would\n"
                    "commit redacted. Changes nothing. Exits 0 when no file would be left\n"
                    "out, 1 when one would or nothing could be judged, 2 on a bad setting.",
        epilog=JSON_SHAPE)
    p.add_argument("--json", action="store_true", help="print JSON (shape below)")

    verbs.add_parser("setup", help="ask setup's questions again and write the answers",
                     description="Ask where the notes are, what a commit does with a "
                                 "secret and where snapshots are pushed; preview what "
                                 "snapshots would leave out; then register the git hook "
                                 "gates, the clean filter and the snapshot spec in the "
                                 "notes repo. With nobody at the keyboard it keeps the "
                                 "current values and prints how to change each.")

    p = verbs.add_parser(
        "validate", help="check the notes' frontmatter against the types file",
        description="Walk every .md file under the notes root and report its frontmatter "
                    "against the document types file (the types setting, under the "
                    "root). Writes nothing. Exits 0 whatever it finds, 1 when the types "
                    "file can't be used or the root is not a folder.")
    p.add_argument("--json", action="store_true", help="print JSON, every file included")
    p.add_argument("--unfiled", action="store_true",
                   help="list the files no type's home matches, not just count them")
    p.add_argument("--limit", type=_limit, default=60, metavar="N",
                   help="print at most N files with findings (default 60)")

    p = verbs.add_parser(
        "backfill", help="add the required frontmatter keys notes can infer",
        description="Propose, for each filed note, the required keys it lacks that can "
                    "be inferred: type from its home, project from the project whose "
                    "notes folder holds it, updated from its modified date. A dry run: "
                    "it writes only with --apply, and never replaces a key.")
    p.add_argument("--apply", action="store_true", help="write the proposed keys")
    p.add_argument("--json", action="store_true", help="print JSON, every file included")
    p.add_argument("--limit", type=_limit, default=80, metavar="N",
                   help="print at most N files (default 80)")

    from .home_paths import JSON_SHAPE as HOME_PATHS_SHAPE

    p = verbs.add_parser(
        "home-paths", help="write home paths as ~ and session paths as ids",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Across the notes root's files, write each path under your home\n"
                    "folder as ~ and each Claude Code session path as its session id, and\n"
                    "make links into the root relative. A dry run: it writes only with\n"
                    "--apply, which changes only committed files and refuses the whole run\n"
                    "while one it would change is untracked or modified. It commits\n"
                    "nothing; its last line prints the commit to make. Exits 0 when done,\n"
                    "1 when it can't run or a file was left alone, 3 when --apply refuses.",
        epilog=HOME_PATHS_SHAPE)
    p.add_argument("--apply", action="store_true", help="write the changes")
    p.add_argument("--json", action="store_true", help="print JSON (shape below)")
    p.add_argument("--limit", type=_limit, default=80, metavar="N",
                   help="print the changes of at most N files (default 80)")

    inbox = verbs.add_parser("inbox", help="inbox one-offs: list, add, rename",
                             description="Inbox one-offs: folders of notes for work that "
                                         "has no project.")
    actions = inbox.add_subparsers(dest="action", metavar="ACTION")
    actions.required = True
    p = actions.add_parser("list", help="list the one-offs, by slug",
                           description="List the one-offs, by slug.")
    p.add_argument("--json", action="store_true", help="print JSON")
    p = actions.add_parser("add", help="make a one-off's folder",
                           description="Make a one-off's folder and print it.")
    p.add_argument("slug", metavar="SLUG")
    p = actions.add_parser("rename", help="rename a one-off",
                           description="Rename a one-off and print its new folder.")
    p.add_argument("slug", metavar="SLUG")
    p.add_argument("new", metavar="NEW")

    _PARSERS[prog] = parser
    return parser


def _limit(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def _path(text: str | None) -> str:
    if text is None:
        return os.getcwd()
    return os.path.abspath(os.path.expanduser(text))


def _override() -> str | None:
    return api._env_override()


#: Why a folder has no notes directory, by the resolver rule that said so.
NO_DIR = {
    "excluded": "no notes directory: this folder is inside one of the folders the "
                "exclude setting names",
    "reserved": "no notes directory: the folder notes would compute for it falls inside "
                "the topics, inbox or chat-handoffs folder",
    "none": "no notes directory: notes computes one only for a folder below your home "
            "folder and outside the notes root and the excluded folders (a project or a "
            "git work tree counts from its top)",
}


def _dir(args, out) -> int:
    found = api.notes_dir(_path(args.path), override=_override())
    if args.json:
        print(json.dumps(found.as_dict()), file=out)
    elif found.dir is not None:
        print(found.dir, file=out)
    else:
        print(NO_DIR.get(found.rule, "no notes directory for this folder"), file=sys.stderr)
    if found.warning:
        print(f"warning: {found.warning}", file=sys.stderr)
    return codes.OK if found.dir is not None else codes.ERROR


def _handoffs(args, out) -> int:
    if args.action == "migrate":
        import importlib

        handoff_migration = importlib.import_module("moxi_notes.connector.migration")
        if bool(args.paths) == bool(args.all_legacy):
            raise ValueError("give PATH... or --all, but not both")
        found, _, where = handoff_migration.plan(
            args.identifier, args.paths, all_legacy=args.all_legacy)
        for item in found:
            print(f"plan  {item.source} -> {item.destination}", file=out)
        if args.apply:
            for item in handoff_migration.apply(found, where):
                print(f"{item.state}  {item.source} -> {item.destination}"
                      + (f" ({item.error})" if item.error else ""), file=out)
            return codes.ERROR if any(item.error for item in found) else codes.OK
        print(f"{len(found)} handoff(s) planned; pass --apply to copy them", file=out)
        return codes.OK
    handoffs_dir = api.handoffs_dir(_path(args.path), override=_override())
    if handoffs_dir is None:
        print("no notes directory for this folder, so no handoffs folder", file=sys.stderr)
        return codes.ERROR
    print(handoffs_dir, file=out)
    return codes.OK


def _inbox(args, out) -> int:
    if args.action == "list":
        found = api.inbox_list()
        if args.json:
            print(json.dumps([one.as_dict() for one in found]), file=out)
        else:
            for one in found:
                print(f"{one.slug}  {one.path}  {times.moment(one.modified)}", file=out)
        return codes.OK
    if args.action == "add":
        print(api.make_inbox(args.slug), file=out)
        return codes.OK
    print(api.rename_inbox(args.slug, args.new), file=out)
    return codes.OK


def _snapshot(args, out) -> int:
    from .snapshot import one_pass

    result, _, _ = one_pass()
    print(result.line(), file=out if result.exit_code == 0 else sys.stderr)
    return result.exit_code


def _scan(args, out) -> int:
    from .scan import print_scan, scan

    found = scan()
    if args.json:
        print(json.dumps(found.as_dict()), file=out)
    elif not found.error:
        print_scan(found, out)
    if found.error:
        print(f"notes: nothing could be judged: {found.error}", file=sys.stderr)
        return codes.ERROR
    return codes.ERROR if found.left_out else codes.OK


def _setup(args, out) -> int:
    from .setup import setup

    return setup(out=out)


def _validate(args, out) -> int:
    from .validate import render, validate

    report = validate()
    if args.json:
        print(json.dumps(report.as_dict()), file=out)
    else:
        print(render(report, unfiled=args.unfiled, limit=args.limit), end="", file=out)
    if not report.ok:
        print(f"notes: can't validate: {report.reason}", file=sys.stderr)
        return codes.ERROR
    return codes.OK


def _backfill(args, out) -> int:
    from .backfill import apply, plan, render

    found = plan()
    if found.ok and args.apply:
        found = apply(found)
    if args.json:
        print(json.dumps(found.as_dict()), file=out)
    else:
        print(render(found, limit=args.limit), end="", file=out)
    if not found.ok:
        print(f"notes: can't backfill: {found.reason}", file=sys.stderr)
        return codes.ERROR
    return codes.ERROR if found.counts()["errors"] else codes.OK


def _home_paths(args, out) -> int:
    from . import home_paths

    found = home_paths.plan()
    if not found.error and args.apply:
        found = home_paths.apply(found)
    if args.json:
        print(json.dumps(found.as_dict()), file=out)
    else:
        print(home_paths.render(found, limit=args.limit), end="", file=out)
    if found.refused:
        print(f"notes: refused: {found.error}", file=sys.stderr)
        return codes.REFUSED
    if found.error:
        print(f"notes: can't rewrite home paths: {found.error}", file=sys.stderr)
        return codes.ERROR
    left_alone = any(reason in ("changed", "read-only") for _, reason in found.left)
    return codes.ERROR if left_alone else codes.OK


_VERBS = {"dir": _dir, "handoffs": _handoffs, "snapshot": _snapshot, "scan": _scan,
          "setup": _setup, "inbox": _inbox, "validate": _validate, "backfill": _backfill,
          "home-paths": _home_paths}


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi notes") -> int:
    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    name = f"{prog} {args.verb}" + (f" {args.action}" if getattr(args, "action", None)
                                    else "")
    try:
        return _VERBS[args.verb](args, sys.stdout)
    except NotesError as exc:
        print(f"{name}: {exc.reason}", file=sys.stderr)
        if exc.fix:
            print(f"  fix: {exc.fix}", file=sys.stderr)
        return exc.exit_code
    except ConfigError as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return exc.exit_code
    except ValueError as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return codes.USAGE
