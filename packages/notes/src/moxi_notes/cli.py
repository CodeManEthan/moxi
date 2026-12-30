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
    moxi notes export [NAME ...] [--all] [--no-push] [--json]
    moxi notes export list [--json]
    moxi notes export land NAME [BRANCH] [--apply] [--json]
    moxi notes export waiting [NAME]... [--done PATH] [--json]

`dir` prints the notes directory for PATH (default: the working directory) and exits 1
when there is none; a warning goes to stderr. `snapshot` runs one pass of notes'
snapshot spec now and prints repo's line; after a commit it runs the export of each row
the commit touched (`export.after_snapshot`) and prints their lines, then lands what cloud
sessions pushed (`export.auto_land`) and prints a line per branch, its exit code still
the snapshot's. `scan` prints what a snapshot would leave out
now and changes nothing; it exits 1 when that is any file, and its `--json` shape is
`moxi_notes.scan.JSON_SHAPE`, which its help prints. `validate` walks the notes and reports each
note's frontmatter against the types file; it writes nothing, exits 0 whatever it finds,
and 1 when the types file can't be used. `backfill` proposes the required keys a filed
note lacks and can be inferred, and writes them only with `--apply`. `home-paths` writes
each path under the home folder as `~` and each session path as its session id, only with
`--apply`, and commits nothing; its `--json` shape is `moxi_notes.home_paths.JSON_SHAPE`.
`export` runs an export pass for each row named, every row with `--all`, or with neither
the row whose folder is the notes directory for the working directory, and prints each
row's line (`moxi_notes.export`); it exits 0 when every row exported or was clean, 3
when one was refused and 1 when one failed. `export list` prints every row.
`export land` lands a row's cloud session branches into its notes folder
(`moxi_notes.land`), every `notes-cloud/` branch not yet landed or only BRANCH; without
`--apply` it prints what it would write and changes nothing in the notes folder. It exits
0 when every file was written or listed as waiting, 3 when refused, 1 when it failed.
`export waiting` lists each row's waiting items, what landing wrote or left for someone
to look at; `--done PATH` clears one by hand.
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
from .errors import NotesError, Refused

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
                                 "duty: an unpushed commit waits for the next pass. "
                                 "After a commit, with export.after_snapshot on, it "
                                 "exports each row the commit touched and prints their "
                                 "lines.")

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

    p = verbs.add_parser(
        "export", help="export a project's notes to its private repo, or list the rows",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Copy each named export row's notes folder, as the notes repo's last\n"
                    "snapshot holds it, into the row's clone, judge every file again, and\n"
                    "commit and push it. With no NAME and no --all, the row whose folder is\n"
                    "the notes directory for the working directory. 'moxi notes export list'\n"
                    "prints every row instead. Exits 0 when every row exported or was\n"
                    "clean, 3 when one was refused, 1 when one failed.\n\n"
                    "'moxi notes export land NAME [BRANCH] [--apply]' lands the branches\n"
                    "cloud sessions pushed to row NAME's repo (notes-cloud/*, or BRANCH)\n"
                    "into its notes folder; without --apply it only says what it would do.\n"
                    "A file changed here since the export gets the session's copy beside\n"
                    "it. Exits 0 when every file was written or listed as waiting, 3 when\n"
                    "refused, 1 when it failed.\n\n"
                    "'moxi notes export waiting [NAME]... [--done PATH]' lists what landing\n"
                    "left for you to look at, or clears one item.",
        epilog="Set a row with: moxi config set notes exports.NAME "
               "'{ folder = \"work/api\", clone = \"~/exports/api-notes\" }'")
    p.add_argument("names", nargs="*", metavar="NAME",
                   help="the rows to export, or 'list' to print every row")
    p.add_argument("--all", action="store_true", help="export every row")
    p.add_argument("--no-push", action="store_true", help="commit and don't push")
    p.add_argument("--apply", action="store_true",
                   help="with land: write what it lands")
    p.add_argument("--done", metavar="PATH",
                   help="with waiting: clear the item at PATH")
    p.add_argument("--json", action="store_true", help="print JSON")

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
    from .snapshot import export_after, land_after, one_pass

    result, spec, _ = one_pass()
    print(result.line(), file=out if result.exit_code == 0 else sys.stderr)
    export_after(result, spec, say=lambda line: print(line, file=out))
    land_after(spec, say=lambda line: print(line, file=out))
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
    from moxi import terminal

    from .setup import setup

    return setup(ask=input if terminal.person() else None, out=out)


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


def _export(args, out) -> int:
    from . import export, exports
    from . import settings as _settings

    verb = args.names[0] if args.names else None
    if verb != "land" and args.apply:
        raise ValueError("--apply goes with export land")
    if verb != "waiting" and args.done is not None:
        raise ValueError("--done goes with export waiting")
    if verb == "list":
        if args.names[1:] or args.all or args.no_push:
            raise ValueError("export list takes only --json")
        return _export_list(args, out)
    if verb == "land":
        if args.all or args.no_push or not 2 <= len(args.names) <= 3:
            raise ValueError("export land takes NAME, an optional BRANCH, --apply and "
                             "--json")
        return _export_land(args, out)
    if verb == "waiting":
        if args.all or args.no_push:
            raise ValueError("export waiting takes NAMEs, --done and --json")
        return _export_waiting(args, out)
    if args.all and args.names:
        raise ValueError("give row names or --all, not both")
    places = _settings.read()
    rows = exports.rows(places=places)
    if args.all:
        chosen = list(rows)
    elif args.names:
        by_name = {row.name: row for row in rows}
        chosen = [by_name.get(name) or name for name in dict.fromkeys(args.names)]
    else:
        here = export.row_for(os.getcwd(), rows, places, override=_override())
        if here is None:
            raise Refused("no export row's folder is the notes directory for this "
                             "folder", "name a row: moxi notes export NAME "
                             "(moxi notes export list shows them)")
        chosen = [here]
    rans = []
    for row in chosen:
        if isinstance(row, str):
            ran = export.Ran(name=row, state="refused",
                             reason=f"no export row is named {row}; moxi notes export "
                                    "list shows them")
            ran.line = f"export {row}: refused: {ran.reason}"
        else:
            ran = export.run(row, push=not args.no_push, rows=rows, places=places)
        rans.append(ran)
        if not args.json:
            stream = out if ran.state in ("done", "clean") else sys.stderr
            print(ran.line, file=stream)
            for line in ran.lines:
                print(f"  {line}", file=stream)
    if args.json:
        print(json.dumps([ran.as_dict() for ran in rans]), file=out)
    return export.exit_code(rans)


def _export_list(args, out) -> int:
    from . import export, export_state, exports
    from . import settings as _settings

    places = _settings.read()
    found = []
    for row in exports.rows(places=places):
        one = export.describe(row, places).as_dict()
        one["project"] = export_state.read(row.name)["project"]
        found.append(one)
    if args.json:
        print(json.dumps(found), file=out)
        return codes.OK
    if not found:
        print("no export rows; set one with moxi config set notes exports.NAME "
              "'{ clone = \"~/exports/NAME\" }'", file=out)
    for one in found:
        parts = [one["name"], one["folder"] or "(the project's)", one["clone"],
                 export.remote_label(one["remote"]),
                 f"exported {times.moment(one['made'])}" if one["made"] else "never exported",
                 "listed" if one["listed"] else "unlisted"]
        if one["project"]:
            parts.append(f"serves {one['project']}")
        print("  ".join(parts), file=out)
        if one["problem"]:
            print(f"  problem: {one['problem']}", file=out)
    return codes.OK


def _export_land(args, out) -> int:
    from . import exports, land
    from . import settings as _settings

    places = _settings.read()
    name = args.names[1]
    row = exports.find(name, places=places)
    if row is None:
        raise Refused(f"no export row is named {name}",
                      "moxi notes export list shows them")
    branch = args.names[2] if len(args.names) > 2 else None
    landing = land.land(row, branch=branch, apply=args.apply, places=places)
    if args.json:
        print(json.dumps([b.as_dict() for b in landing.branches]), file=out)
    else:
        bad = landing.state not in ("done", "clean")
        for line in landing.lines:
            print(line, file=sys.stderr if bad else out)
        if landing.state == "clean":
            print(f"land {name}: nothing to land", file=out)
        elif landing.state == "busy":
            print(f"land {name}: {landing.reason}; try again", file=sys.stderr)
        if not args.apply and landing.branches:
            print("nothing was written; run again with --apply to land it", file=out)
    return land.exit_code([landing])


def _export_waiting(args, out) -> int:
    from . import exports, land
    from . import settings as _settings

    places = _settings.read()
    rows = exports.rows(places=places)
    known = {row.name for row in rows}
    names = list(dict.fromkeys(args.names[1:])) or [row.name for row in rows]
    unknown = [name for name in names if name not in known]
    if unknown:
        raise Refused(f"no export row is named {unknown[0]}",
                      "moxi notes export list shows them")
    if args.done is not None:
        found = land.done(names, args.done, places=places)
        if found is None:
            raise Refused(f"no waiting item is at {args.done}",
                          "moxi notes export waiting lists them")
        print(f"cleared {found[1]['kind']} {found[1]['path']} from {found[0]}", file=out)
        return codes.OK
    every = []
    for name in names:
        for item in land.waiting(name, places=places):
            every.append({"row": name, **item, "todo": land.WHAT_TO_DO[item["kind"]]})
    if args.json:
        print(json.dumps([{k: v for k, v in item.items() if k != "digest"}
                          for item in every]), file=out)
        return codes.OK
    if not every:
        print("nothing waiting", file=out)
    for item in every:
        commit = (item.get("commit") or "")[:12]
        print(f"{item['row']}  {item['kind']}  {item['path']}  from {item.get('branch')} "
              f"{commit}  {times.moment(item.get('at'))}", file=out)
        if item["kind"] == "conflict":
            print(f"  beside {item['original']}: {item['todo']}", file=out)
        else:
            print(f"  {item['todo']}", file=out)
    return codes.OK


_VERBS = {"dir": _dir, "handoffs": _handoffs, "snapshot": _snapshot, "scan": _scan,
          "setup": _setup, "inbox": _inbox, "validate": _validate, "backfill": _backfill,
          "home-paths": _home_paths, "export": _export}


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
