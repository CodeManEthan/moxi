"""`moxi sessions upload` and `moxi sessions uploads`: read export files into sessions'
upload store, and list or remove what it holds.

    moxi sessions upload PATH... [--format NAME] [--json]
    moxi sessions upload --formats
    moxi sessions upload --run RUN
    moxi sessions uploads list [--harness H] [--json]
    moxi sessions uploads remove SESSION [--harness H] [--app APP]

`upload` reads one set of files (each PATH a file, a zip or a folder) through the formats
(`moxi_sessions.formats`) into the upload store (`moxi_sessions.uploads`). It prints one
line per member (its name in the upload, its format, its counts, skipped, or why it was
refused) and a total line, or with `--json` the same as one object whose first key is
`shape`. It exits 0 when nothing was refused or failed, 1 when anything was, 2 for bad
arguments. A skipped member is no refusal. `--formats` prints each format's name and line.
`--run RUN` is for the sessions page's child: it reads the page's run RUN, an id and never
a path, from that run's own folder (`moxi_sessions.uploadruns`), records the outcome and
removes the folder; it exits 2 for an id that isn't a queued run's.

`uploads list` prints each stored session, newest stored first. `uploads remove` removes
one stored session's files; its rows stay in memory's search until `moxi memory
reindex`. With an id more than one harness holds it exits 2 and asks for `--harness`.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from . import view
from .shape import HARNESSES, document


def add_verbs(verbs: Any) -> None:
    """The `upload` and `uploads` verbs, added to `moxi sessions`' parser."""
    upload = verbs.add_parser(
        "upload", help="read export files into the upload store",
        description="Read export files (Claude Code transcripts, Codex rollouts, "
                    "opencode export JSON; files, zips or folders) into sessions' upload "
                    "store, as one set.")
    upload.add_argument("paths", nargs="*", metavar="PATH",
                        help="a file, a zip or a folder")
    upload.add_argument("--format", metavar="NAME",
                        help="read every file with this format only")
    upload.add_argument("--formats", action="store_true",
                        help="print each format's name and line, and exit")
    upload.add_argument("--json", action="store_true", help="print one JSON object")
    upload.add_argument("--run", metavar="RUN",
                        help="read the sessions page's run RUN (the page's child runs "
                             "this)")

    stored = verbs.add_parser("uploads", help="list or remove uploaded sessions",
                              description="List or remove the sessions the upload store "
                                          "holds.")
    acts = stored.add_subparsers(dest="act", metavar="ACT")
    acts.required = True
    lister = acts.add_parser("list", help="print each stored session",
                             description="Print each session the upload store holds, "
                                         "newest stored first.")
    lister.add_argument("--harness", choices=HARNESSES, help="only this harness's")
    lister.add_argument("--json", action="store_true", help="print one JSON object")
    remover = acts.add_parser("remove", help="remove one stored session",
                              description="Remove one stored session's files and its "
                                          "record entry. Its rows stay in memory's search "
                                          "until moxi memory reindex.")
    remover.add_argument("session", metavar="SESSION", help="the session or thread id")
    remover.add_argument("--harness", choices=HARNESSES,
                         help="whose session it is, when more than one harness holds it")
    remover.add_argument("--app", metavar="APP",
                         help="the chat app it came from, when more than one app holds it")


def run(args: Any, prog: str) -> int:
    if args.verb == "upload":
        return _upload(args, prog)
    if args.act == "list":
        return _list(args)
    return _remove(args, prog)


def _counts_text(counts: dict[str, int]) -> str:
    return ", ".join(f"{key} {value}" for key, value in counts.items())


def _upload(args: Any, prog: str) -> int:
    from .formats import installed
    from .uploads import upload_files

    if args.formats:
        have = installed()
        for fmt in have.formats:
            print(f"{fmt.name}: {fmt.doc}")
        for name, why in have.broken:
            print(f"{name}: not loaded: {why}", file=sys.stderr)
        return 0
    if args.run is not None and (args.paths or args.format):
        print(f"{prog} upload: --run takes no PATH and no --format", file=sys.stderr)
        return 2
    if args.run is None and not args.paths:
        print(f"{prog} upload: name at least one PATH", file=sys.stderr)
        return 2
    try:
        if args.run is not None:
            from .uploadruns import run_child

            result = run_child(args.run, say=lambda line: print(line, file=sys.stderr))
        else:
            result = upload_files(args.paths, format=args.format,
                                  say=lambda line: print(line, file=sys.stderr))
    except ValueError as exc:
        print(f"{prog} upload: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(document(**result.as_dict()), indent=2))
    else:
        for member in result.members:
            print(_member_line(member))
        for note in result.notes:
            print(note)
        print(_counts_text(result.counts))
    return 0 if result.ok else 1


def _member_line(member: Any) -> str:
    if member.skipped:
        return f"{member.name}: skipped ({member.format})"
    if member.refused and not member.counts:
        return f"{member.name}: refused: {member.refused}"
    counts = ", ".join(f"{key} {value}" for key, value in member.counts.items())
    line = f"{member.name}: {member.format}: {counts or 'no sessions'}"
    if member.dropped_messages:
        line += f", {member.dropped_messages} off-path messages skipped"
    reasons = [why for why in member.reasons if why]
    if member.refused:
        reasons.append(member.refused)
    return f"{line} ({'; '.join(reasons)})" if reasons else line


def _when(seconds: Any) -> str:
    return view.stamp(seconds) if isinstance(seconds, (int, float)) else "-"


def _list(args: Any) -> int:
    from .uploads import uploads

    held = uploads(args.harness)
    if args.json:
        print(json.dumps(document(sessions=[s.as_dict() for s in held]), indent=2))
        return 0
    for item in held:
        app = f" · {item.app}" if item.app else ""
        print(f"{_when(item.stored_at)}  {_when(item.own_time)}  {item.harness}{app}  "
              f"{item.format or '-'}  {item.size_bytes} bytes  {item.id}")
    return 0


def _remove(args: Any, prog: str) -> int:
    from .uploads import remove_upload, uploads

    held = [s for s in uploads(args.harness) if s.id == args.session
            and (args.app is None or s.app == args.app)]
    if not held:
        print(f"{prog} uploads remove: the upload store holds no session {args.session}",
              file=sys.stderr)
        return 1
    keys = {(s.harness, s.app) for s in held}
    if len(keys) > 1:
        print(f"{prog} uploads remove: {args.session} is held for more than one harness "
              "or app (" + ", ".join(f"{h}" + (f" · {a}" if a else "") for h, a in
                                     sorted(keys, key=str))
              + "): name one with --harness or --app", file=sys.stderr)
        return 2
    try:
        removed = remove_upload(held[0].harness, args.session, app=held[0].app)
    except (LookupError, OSError) as exc:
        print(f"{prog} uploads remove: {exc}", file=sys.stderr)
        return 1
    print(f"removed {removed.harness} session {removed.id} from the upload store; its rows "
          "stay in memory's search until moxi memory reindex")
    return 0


__all__ = ["add_verbs", "run"]

