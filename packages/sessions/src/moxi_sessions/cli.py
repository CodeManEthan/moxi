"""`moxi sessions`: where a session's records are, which root each harness is read from,
the newest sessions, and one session's turns.

    moxi sessions find SESSION [--harness H] [--root PATH] [--json]
    moxi sessions root [--json]
    moxi sessions list [--harness H] [--since TIME] [--folder PATH] [--limit N] [--text]
                       [--json]
    moxi sessions read SESSION [--harness H] [--around TIME] [--turns N] [--all]
                       [--before-position POSITION] [--results] [--json]
    moxi sessions cloud add|list|pull|remove ...
    moxi sessions upload PATH... [--format NAME] [--json]
    moxi sessions uploads list|remove ...

`cloud` keeps the list of cloud Claude Code sessions whose transcripts sessions pulls
(`moxi_sessions.cloudcli`). `upload` and `uploads` are `moxi_sessions.uploadcli`'s.

`find` prints where the session's records are (a Claude Code transcript, every rollout
file of a Codex thread, the OpenCode database that holds the session, a Pi session file
in either of Pi's layouts, or a Copilot session's `events.jsonl`, whose helpers' lines
are in it too), or every root it
probed and why each held none, and exits 1 then. It asks every non-archive root, then the
archive folders sessions' config names for the harness (`claude.archives`,
`codex.archives`), then each `--root`. Asking for a session this way is asking the
archives: when no non-archive root holds it, the archive folders are tested together first, waiting at most
`archives.answer_wait_s`. When no folder holds the session and one didn't answer, the session is
unknown, not absent: it says so, names that folder, and exits 1. `root` prints the root
each harness is read from when a caller names none, where that root came from, and its
archive folders, testing none. With `--json`, each
prints one JSON object whose first key is `shape`, the shape version, as every JSON
document sessions writes has.

`list` prints the main sessions of every harness, newest change first, 30 unless
`--limit` asks for another number: one line a session, with when it started, when it last
changed (in the time settings' zone and clock, `moxi.times`), its harness, the name typed for it (else its folder) and its id; `-` stands for
a fact that was not read. `--harness`, `--since TIME` (changed at or after it, in the
forms `read --around` takes) and `--folder PATH` (an absolute path the session's record
names) narrow it. It prints nothing a person or a model said unless `--text` is given;
then each session's line is followed by the newest thing said in it, on one line, cut at
300 bytes. Names, and with `--text` the messages, are redacted as `read` redacts when the
secrets module is installed; with `--text` and no secrets it says so once, on stderr.
`--json` prints the list as one JSON object: the counts, the roots that could not be
listed, and `rows`, whose `activity` and `prompt` carry their `text` only with `--text`.
A root that could not be listed is named on stderr, and the other roots are listed; so
is a root with folders or files under it that could not be listed, with how many. A
harness that is not on the machine (its root is the default one and does not exist) is
not a failure: nothing is printed for it.

`read` prints part of one session the way sessions' page shows it (`moxi_sessions.view`):
the last `--turns` turns (5 unless asked, at most 50), or with `--around TIME` the turns
around that time, or with `--all` the whole session. A read of the last turns that
leaves earlier ones out prints where its turns start, a line `position: POSITION` after
the `showing:` line (`position` in `--json`, null when no turn is earlier), and
`--before-position POSITION` reads the `--turns` turns before that position, so a
session is paged back by handing each read the position the one before it printed. A
position is the reader's own and is passed as printed: a byte offset in a session
file, a message id in OpenCode's database. Each row starts with its time in the
time settings' zone and clock, a form `--around` and `list --since` take back. A tool call prints as its one-line
summary and a tool result as its size and whether it failed: no flag prints a tool's input
past its summary. With the secrets module each message, tool call line and title is
redacted with secrets' `credentials` and `broad` sets before it is cut; without it the
read prints as written and says so once, on stderr. `--json` prints the same rows as one
JSON object.

`--results` also prints each tool result's output below its `Result:` line (and gives
each tool result row of `--json` its `output`, `output_cut_chars` and `withheld_why`,
as `moxi_sessions.view` says): redacted the same way, then cut to its first and last
4,000 characters with a line naming how many were cut between them. A result whose call's
input names a secret path, or whose call is not among the records read, prints why its
output is withheld instead, and so does every output of an Antigravity response that made
such a call, and one the response just before it made no call for. `--results` needs the
redaction: without the secrets module (or with one that offers no `secret_path`) it
refuses, exit 3, naming why and `moxi install secrets`. Without `--harness`, `read` asks each
harness's non-archive roots for the session, the way `find` does, and reads the one that
holds it; only when none holds it does it test every harness's archive folders together
(one wait) and ask them. With `--harness`, it asks that harness's non-archive roots, then its archive
folders. When more than one harness holds the session, it names them and exits 2 for
`--harness` to choose. When one harness holds it and another harness's archive folder
didn't answer, it reads the one it found and names the folder it couldn't ask. A session
no folder holds, or a source that can't be read, exits 1 with the reason; a session no
folder holds while one didn't answer is unknown, and the read says so, names the folder,
and exits 1.

While sessions' config names a cut list (`cut_list`), past sessions are read only from it:
`find`, `list` and `read` ask its folders alone, `read` prints a session only up to its
entry's byte, and `root` prints the list's folders for each harness. A session the list
doesn't hold, and one whose entry no longer checks out (its file changed since the
snapshot, or its archive folder is offline), exits 1 naming the list and why.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from moxi import times
from moxi.config import ConfigError

from . import archivewalk, claude, cloudcli, cowork, uploadcli, view
from .archives import archive_dirs
from .errors import Unreadable
from .find import Found, find
from .locate import locate
from .shape import CHAT, CLAUDE, CODEX, GROK, HARNESSES, OPENCODE, document
from .source import (ARCHIVE, COWORK, CUT, LIVE, UPLOADED, _default_root, configured_cut,
                     root, root_origin, roots as harness_roots)

#: Epoch second 0. `parse_time` checks a TIME's year by `datetime`, not the system's
#: `gmtime`, which stops at year 3000 on Windows.
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
#: The turns `read` shows unless asked, and the most it shows without `--all`.
TURNS_DEFAULT = 5
TURNS_MAX = 50
#: The forms a TIME is given in, as the help names them.
TIME_FORMS = ("a time as list and read print it (2026-11-06 2:03:22 PM or 2026-11-06 "
              "14:03:22), ISO 8601 (2026-11-06T14:03:22Z; no zone is the time settings' "
              "zone) or epoch seconds")

#: The sessions `list` shows unless asked.
LIST_DEFAULT = 30

#: What `find` calls a harness's record when it finds none.
RECORD = {CHAT: "chat file", CLAUDE: "transcript", CODEX: "rollout", "opencode": "session row",
          "muse": "session file", GROK: "updates file",
          "antigravity": "transcript file", "pi": "session file",
          "copilot": "events file"}


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi sessions") -> int:
    parser = argparse.ArgumentParser(
        prog=prog, description="Find a harness's own record of a session.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    finder = verbs.add_parser("find", help="print where a session's records are",
                              description="Print where a session's records are, or the "
                                          "roots probed and why none held them.")
    finder.add_argument("session", metavar="SESSION", help="the session or thread id")
    finder.add_argument("--harness", choices=HARNESSES, default=CLAUDE,
                        help="whose record to look for (default: claude)")
    finder.add_argument("--root", action="append", default=[], metavar="PATH",
                        help="a further root to probe after the usual one (for OpenCode, "
                             "a database); may repeat")
    finder.add_argument("--json", action="store_true", help="print one JSON object")

    roots = verbs.add_parser("root", help="print each harness's root and its source",
                             description="Print the root each harness is read from when "
                                         "a caller names none, and where it came from.")
    roots.add_argument("--json", action="store_true", help="print one JSON object")

    lister = verbs.add_parser(
        "list", help="print the newest sessions",
        description="Print the main sessions of every harness, newest change "
                    "first: when each started and last changed, its harness, its name "
                    "or folder and its id. No message text without --text.")
    lister.add_argument("--harness", choices=HARNESSES,
                        help="only this harness's sessions")
    lister.add_argument("--since", metavar="TIME",
                        help=f"only sessions changed at or after TIME: {TIME_FORMS}")
    lister.add_argument("--folder", metavar="PATH",
                        help="only sessions whose record names this folder, an absolute "
                             "path")
    lister.add_argument("--limit", type=int, default=LIST_DEFAULT, metavar="N",
                        help=f"how many sessions (default {LIST_DEFAULT})")
    lister.add_argument("--text", action="store_true",
                        help="also print the newest thing said in each session")
    lister.add_argument("--json", action="store_true", help="print one JSON object")

    reader = verbs.add_parser(
        "read", help="print part of one session",
        description="Print a session's last turns, the turns around a time, or the whole "
                    "session, the way sessions' page shows them: a tool call as its "
                    "summary line and a tool result as its size, never a tool's input, "
                    "and its output only with --results. Redacted with secrets' "
                    "credentials and broad sets when the secrets module is installed.")
    reader.add_argument("session", metavar="SESSION", help="the session or thread id")
    reader.add_argument("--harness", choices=HARNESSES,
                        help="whose session it is (default: the harness whose root holds "
                             "it)")
    which = reader.add_mutually_exclusive_group()
    which.add_argument("--around", metavar="TIME",
                       help=f"the turns around TIME: {TIME_FORMS}")
    which.add_argument("--all", action="store_true", help="the whole session")
    which.add_argument("--before-position", metavar="POSITION",
                       help="the turns before POSITION, a position an earlier read of "
                            "this session printed")
    reader.add_argument("--turns", type=int, metavar="N",
                        help=f"how many turns (default {TURNS_DEFAULT}, at most {TURNS_MAX})")
    reader.add_argument("--results", action="store_true",
                        help="also print each tool result's output, redacted, its first "
                             "and last 4,000 characters when long (needs the secrets "
                             "module)")
    reader.add_argument("--json", action="store_true", help="print one JSON object")

    cloudcli.add_parser(verbs)
    uploadcli.add_verbs(verbs)

    args = parser.parse_args(argv)
    if args.verb == "cloud":
        return cloudcli.run(args, prog)
    try:
        if args.verb in ("upload", "uploads"):
            return uploadcli.run(args, prog)
        if args.verb == "find":
            return _find(args, prog)
        if args.verb == "read":
            return _read(args, prog)
        if args.verb == "list":
            return _list(args, prog)
        return _root(args)
    except ConfigError as exc:
        print(f"{prog}: {exc}", file=sys.stderr)
        return 2


# --- find -----------------------------------------------------------------------------

def _find(args, prog: str) -> int:
    session = args.session
    from .chat import valid_key

    if not (claude.SAFE_ID_RE.fullmatch(session)
            or args.harness in (CHAT, None) and valid_key(session)):
        print(f"{prog} find: {session!r} is not a session id", file=sys.stderr)
        return 2
    found = find(args.harness, session, include_archives=True)
    asked = {probe.root for probe in found.probes}
    extra = [each for each in claude.search_roots(live=root(args.harness),
                                                  extra=args.root)[1:]
             if str(each) not in asked]
    if not found.found and extra:
        more = find(args.harness, session, root=extra)
        found = Found(args.harness, session, found.probes + more.probes)
    paths = [hit.source.path for hit in found.hits]
    if args.json:
        probes = [{"root": probe.root, "outcome": probe.outcome, "held_in": probe.held_in,
                   "paths": [hit.source.path for hit in probe.hits]}
                  for probe in found.probes]
        print(json.dumps(document(harness=args.harness, session=session,
                                  found=found.found, unknown=found.unknown,
                                  held_in=found.held_in, paths=paths,
                                  compressed=[hit.source.path for hit in found.hits
                                              if hit.compressed],
                                  probes=probes), indent=2))
    elif paths:
        for path in paths:
            print(path)
    elif found.unknown:
        print(f"{session} is unknown: no folder asked holds its {RECORD[args.harness]}, "
              "and a folder that didn't answer may; probed:")
        for probe in found.probes:
            print(f"  {probe.root}: {probe.outcome}")
    else:
        print(f"no {RECORD[args.harness]} for {session}; probed:")
        for probe in found.probes:
            print(f"  {probe.root}: {probe.outcome}")
    return 0 if found.found else 1


# --- root -----------------------------------------------------------------------------

def _cowork_from() -> str:
    from .settings import current

    return ("cowork.desktop_dirs" if current()["cowork.desktop_dirs"]
            else "Claude Desktop data folders")


def _root_entries(harness: str, origin) -> list[dict]:
    entries: list[dict] = []
    default_root = _default_root(harness, os.environ)
    for position, hr in enumerate(harness_roots(harness)):
        if hr.held_in == LIVE:
            if position == 0:
                source = origin.detail
            elif hr.path == default_root:
                source = "the harness's default folder"
            else:
                source = "the core accounts list"
            entries.append({"root": str(hr.path), "held_in": LIVE, "from": source})
        elif hr.held_in == COWORK:
            summary = cowork.summarize_root(hr.path)
            item: dict = {"root": str(hr.path), "held_in": COWORK, "from": _cowork_from()}
            if summary.ok:
                item.update(sessions=summary.sessions, transcripts=summary.transcripts,
                            audit_logs=summary.audit_logs, unreadable=summary.unreadable)
            else:
                item["reason"] = summary.reason
            entries.append(item)
        elif hr.held_in == ARCHIVE:
            entries.append({"root": str(hr.path), "held_in": ARCHIVE,
                            "from": f"{harness}.archives"})
        elif hr.held_in == UPLOADED:
            entries.append({"root": str(hr.path), "held_in": UPLOADED,
                            "from": "sessions' upload store (moxi sessions upload)"})
        elif hr.held_in == CUT:
            entries.append({"root": str(hr.path), "held_in": CUT, "from": "cut_list",
                            "cut_from": hr.cut_from})
        else:
            entries.append({"root": str(hr.path), "held_in": hr.held_in, "from": hr.held_in})
    return entries


def _root(args) -> int:
    origins = [root_origin(harness) for harness in HARNESSES]
    kept = {origin.harness: list(archive_dirs(origin.harness)) for origin in origins}
    all_entries = {origin.harness: _root_entries(origin.harness, origin) for origin in origins}
    if args.json:
        print(json.dumps(document(**{origin.harness: {"root": str(origin.path),
                                                      "source": origin.source,
                                                      "detail": origin.detail,
                                                      "archives": kept[origin.harness],
                                                      "roots": all_entries[origin.harness]}
                                     for origin in origins}), indent=2))
        return 0
    cut_list = configured_cut()
    if cut_list is not None:
        _cut_root_lines(cut_list, all_entries)
        return 0
    for origin in origins:
        entries = all_entries[origin.harness]
        kind = UPLOADED if origin.harness == CHAT else LIVE
        print(f"{origin.harness}: {origin.path} ({kind})")
        print(f"  from: {origin.detail}")
        for item in entries[1:]:
            kind = item["held_in"]
            if kind == COWORK:
                if "reason" in item:
                    detail = f" (unreadable: {item['reason']})"
                else:
                    total = item["sessions"]
                    word = "session" if total == 1 else "sessions"
                    parts = [f"{item['transcripts']} from transcript",
                             f"{item['audit_logs']} from audit log"]
                    if item["unreadable"]:
                        parts.append(f"{item['unreadable']} unreadable")
                    detail = f" ({total} {word}: {', '.join(parts)})"
                print(f"  {kind}: {item['root']}{detail}")
            else:
                print(f"  {kind}: {item['root']}")
            print(f"    from: {item['from']}")
    return 0


def _cut_root_lines(cut_list, all_entries: dict[str, list[dict]]) -> None:
    """`root`'s lines while a cut list is configured: each harness's folders in it."""
    for harness, entries in all_entries.items():
        if not entries:
            how = "leaves it out" if harness in cut_list.left_out else "holds none of it"
            print(f"{harness}: only the sessions listed in {cut_list.path} are read "
                  f"here, and that list {how}")
            continue
        print(f"{harness}: only the sessions listed in {cut_list.path} are read here")
        for item in entries:
            print(f"  listed: {item['root']}")
            if item.get("cut_from"):
                print(f"    listed when it was {item['cut_from']}")


# --- list -----------------------------------------------------------------------------

def _when(seconds) -> str:
    return times.moment(seconds, show_seconds=True) if isinstance(seconds, (int, float)) else "-"


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _list(args, prog: str) -> int:
    from . import lists, settings           # the list's modules, only for this verb

    since = None
    if args.since is not None:
        try:
            since = parse_time(args.since)
        except ValueError as exc:
            print(f"{prog} list: {exc}", file=sys.stderr)
            return 2
    try:
        answer = lists.newest_sessions(recent_s=settings.recent_s(), limit=args.limit,
                                       harness=args.harness, since=since,
                                       work_dir=args.folder)
    except ValueError as exc:
        print(f"{prog} list: {exc}", file=sys.stderr)
        return 2
    redactor = view.redactor()
    redact = redactor.redact
    if args.text and redact is None:
        print(f"{prog} list: not redacted: {redactor.reason}; install the secrets module "
              "to redact what this prints", file=sys.stderr)
    rows = [_list_row(row, redact, text=args.text) for row in answer.pop("rows")]
    if args.json:
        print(json.dumps(document(**answer, limit=args.limit, text=args.text,
                                  redacted=redact is not None, rows=rows), indent=2))
        return 0
    for unread in answer["roots"]:
        where = unread["root"] or "its root"
        if unread["reason"] is not None:
            print(f"{prog} list: {unread['harness']}: {where} could not be listed: "
                  f"{unread['reason']}", file=sys.stderr)
        else:
            print(f"{prog} list: {unread['harness']}: {unread['parts']} of the folders "
                  f"and files under {where} could not be listed; the sessions in them "
                  "are not counted", file=sys.stderr)
    for row in rows:
        label = row.get("title") or row["name"] or row["folder"] or "-"
        harness = row["harness"]
        if row.get("app"):
            harness = f"{harness} · {row['app']}"
        held_in = row.get("held_in")
        if held_in in ("cowork", "cloud", "uploaded"):
            label = f"{label} · {held_in}"
        print("  ".join((_when(row["started"]), _when(row["changed"]), harness,
                         label, row["session"])))
        said = row["activity"]
        if args.text and said is not None:
            who = f"{said['who']}: " if said["who"] else ""
            print(f"    {who}{_one_line(said['text'])}")
    if answer["total"] > len(rows):
        print(f"{prog} list: the newest {len(rows)} of {answer['total']} sessions "
              "(--limit for more)", file=sys.stderr)
    return 0


def _list_row(row: dict, redact, *, text: bool) -> dict:
    """A list's row as the verb prints it: the name redacted; the newest thing said and
    the prompt redacted and with their text only when `text` is asked."""
    out = dict(row)
    if redact is not None and isinstance(row["name"], str):
        out["name"] = redact(row["name"])
    if redact is not None and isinstance(row.get("title"), str):
        out["title"] = redact(row["title"])
    said = row["activity"]
    if said is not None:
        out["activity"] = {"at": said["at"], "who": said["who"]}
        if text:
            out["activity"]["text"] = redact(said["text"]) if redact else said["text"]
    prompt = view.cut_message(row["prompt"], redact)
    if prompt is not None and not text:
        prompt = {"at": prompt["at"]}
    out["prompt"] = prompt
    return out


# --- read -----------------------------------------------------------------------------

def parse_time(text: str) -> float:
    """`--around`'s and `list --since`'s TIME as epoch seconds, read by
    `moxi.times.read_local`: a time as sessions prints one, in either clock, ISO 8601 (no
    zone is the time settings' zone) or epoch seconds. Raises ValueError for anything
    else, and for a time past the end of year 9999, which the read could not print."""
    seconds = times.read_local(text)        # its ValueError says what to give
    try:
        if (_EPOCH + timedelta(seconds=seconds)).year <= 9999:   # raises past year 9999
            return seconds
    except (ValueError, OverflowError, OSError):
        pass
    raise ValueError(f"{text!r} is not a time sessions can print: give {TIME_FORMS}")


def _unknown(prog: str, session: str, offline: list[str]) -> str:
    return (f"{prog} read: session {session} is unknown: no folder asked holds it, and "
            f"{'; '.join(offline)} didn't answer, so it may be there")


def _source(harness: str | None, session: str, prog: str):
    """The harness and what to read, or the reason and the exit code when there is none.
    `locate` says which roots are asked; the one harness that holds the session is read,
    and more than one is refused. What is read is the located entry itself when it
    carries a bound (a cut-list entry's byte), so the read keeps it, else its source."""
    at = locate(harness, session)
    offline = [f"{archive_dir} ({why})" for archive_dir, why in at.offline]
    if at.source is not None:
        if offline and harness is None:
            print(f"{prog} read: {at.harness} holds session {session}; "
                  f"{'; '.join(offline)} didn't answer, so whether another harness holds "
                  "it too is not known", file=sys.stderr)
        return at.harness, (at if at.size is not None else at.source), at.held_in, None, 0
    if len(at.held) > 1:
        names = " and ".join(at.held)
        return None, None, None, (f"{prog} read: session {session} is held by {names}; give "
                                  "--harness to say which to read"), 2
    cut_list = configured_cut()
    if cut_list is not None:
        return None, None, None, _not_in_cut(prog, session, at, cut_list), 1
    if offline:
        return None, None, None, _unknown(prog, session, offline), 1
    if harness is not None:
        return None, None, None, (f"{prog} read: no {harness} session {session} was found "
                                  f"({at.probed})"), 1
    return None, None, None, (f"{prog} read: no session {session} was found in any harness "
                              f"({at.probed})"), 1


def _not_in_cut(prog: str, session: str, located, cut_list) -> str:
    """Why a session is not read while a cut list is configured: its entry no longer
    checks out, or the list holds none for it."""
    if located.refused:
        why = "; ".join(f"{root_dir}: {reason}" for root_dir, reason in located.refused)
        return (f"{prog} read: session {session} is listed in {cut_list.path} but can't be "
                f"read: {why}")
    return f"{prog} read: {cut_list.not_held(f'session {session}')}"


def _shown_line(shown: view.Shown, count: int) -> str:
    if shown.mode == "all":
        return f"the whole session: {count} records"
    turns = f"{shown.turns} turn{'s' if shown.turns != 1 else ''}"
    if shown.mode == "around":
        where = f"up to {turns} around {times.moment(shown.around, show_seconds=True)}"
    elif shown.before is not None:
        where = f"up to {turns} before position {shown.before}"
    else:
        where = f"the last {turns}"
    more = " and ".join(word for word, flag in (("earlier", shown.earlier),
                                                 ("later", shown.later)) if flag)
    if more:
        return (f"{where}; {more} turns are not shown (--turns for more, --all for the "
                "whole session)")
    if shown.mode == "around" or shown.ended == "start":
        return f"{where}; that is the whole session"
    return where


def _read(args, prog: str) -> int:
    session = args.session
    from .chat import valid_key

    if not (claude.SAFE_ID_RE.fullmatch(session)
            or args.harness in (CHAT, None) and valid_key(session)):
        print(f"{prog} read: {session!r} is not a session id", file=sys.stderr)
        return 2
    turns = TURNS_DEFAULT if args.turns is None else args.turns
    if args.all and args.turns is not None:
        print(f"{prog} read: --turns and --all can't be given together: --all is the "
              "whole session", file=sys.stderr)
        return 2
    if not 1 <= turns <= TURNS_MAX:
        print(f"{prog} read: --turns is 1 to {TURNS_MAX}; --all reads the whole session",
              file=sys.stderr)
        return 2
    at = None
    if args.around is not None:
        try:
            at = parse_time(args.around)
        except ValueError as exc:
            print(f"{prog} read: {exc}", file=sys.stderr)
            return 2
    redactor = view.redactor() if args.results else None
    outputs = None
    if redactor is not None:
        why = (redactor.reason if redactor.redact is None
               else "the secrets module offers no secret_path"
               if redactor.secret_path is None else None)
        if why is not None:
            print(f"{prog} read: --results needs the redaction, and there is none: {why}; "
                  "run moxi install secrets", file=sys.stderr)
            return 3
        outputs = view.Outputs(redactor.secret_path)
    harness, item, held_in, why, code = _source(args.harness, session, prog)
    if item is None:
        print(why, file=sys.stderr)
        return code
    source = getattr(item, "source", item)
    args.harness = harness
    redactor = redactor or view.redactor()
    if redactor.redact is None:
        print(f"{prog} read: not redacted: {redactor.reason}; install the secrets module "
              "to redact what this prints", file=sys.stderr)
    try:
        before = _position(harness, args.before_position)
    except ValueError as exc:
        print(f"{prog} read: --before-position {exc}", file=sys.stderr)
        return 2
    try:
        if held_in == ARCHIVE:
            archivewalk.check_file_data(source.path)
        if args.all:
            shown = view.whole(item, redactor.redact, outputs=outputs)
        elif at is not None:
            shown = view.around(item, at, turns, redactor.redact, outputs=outputs)
        else:
            try:
                shown = view.last(item, turns, redactor.redact, outputs=outputs,
                                  before=before)
            except ValueError as exc:
                print(f"{prog} read: --before-position: {exc}", file=sys.stderr)
                return 2
        if args.json:
            _read_json(args, session, source, shown, redactor, held_in=held_in)
        else:
            _read_text(args, session, source, shown, redactor)
    except Unreadable as exc:
        print(f"{prog} read: {exc.reason}", file=sys.stderr)
        return 1
    return 0


def _position(harness: str, given: str | None) -> int | str | None:
    """The reader's position `--before-position` gave for a session of `harness`: a
    message id for OpenCode, a byte offset for a session file; None when none was
    given. Raises ValueError, worded to follow the flag's name, for one that is neither."""
    if given is None:
        return None
    if harness == OPENCODE:
        if not given:
            raise ValueError("is an OpenCode message id, and it is empty")
        return given
    if not (given.isascii() and given.isdigit()):
        raise ValueError(f"is a byte offset in a {harness} session file, a whole number "
                         f"0 or more, as an earlier read printed it, not {given!r}")
    return int(given)


def _read_json(args, session: str, source, shown: view.Shown, redactor, *,
               held_in: str | None = None) -> None:
    rows = list(shown.rows)
    header = view.header_row(shown.header_of(), rows, redact=redactor.redact)
    if held_in is not None:
        header["held_in"] = held_in
    print(json.dumps(document(
        harness=args.harness, session=session, path=str(source.path), header=header,
        redacted=redactor.redact is not None, mode=shown.mode, turns=shown.turns,
        around=shown.around, earlier=shown.earlier, later=shown.later, ended=shown.ended,
        before_position=shown.before, position=shown.position,
        lacks=_lacks(args.harness, session), records=rows), indent=2))


def _lacks(harness: str, session: str) -> list[str]:
    """What a stored cloud copy doesn't hold, in words; empty for any other session."""
    from . import cloud

    return cloud.lacks_of(session) if harness == "claude" else []


def _read_text(args, session: str, source, shown: view.Shown, redactor) -> None:
    out = sys.stdout
    if shown.mode == "all":
        header = view.header_row(shown.header_of(), [], redact=redactor.redact)
        _header_lines(out, args.harness, session, source, header)
        count = 0
        for row in shown.rows:
            count += 1
            out.write("\n".join(view.lines(row)) + "\n")
        out.write(f"\n{_shown_line(shown, count)}\n")
        return
    rows = list(shown.rows)
    header = view.header_row(shown.header_of(), rows, redact=redactor.redact)
    _header_lines(out, args.harness, session, source, header)
    out.write(f"showing: {_shown_line(shown, len(rows))}\n")
    if shown.position is not None:
        out.write(f"position: {shown.position}\n")
    if shown.ended == "limit":
        out.write("The read stopped at its size limit, so the oldest turn shown may be "
                  "cut short.\n")
    out.write("\n")
    if not rows:
        out.write("No records in these turns.\n")
    for row in rows:
        out.write("\n".join(view.lines(row)) + "\n")


def _header_lines(out, harness: str, session: str, source, header: dict) -> None:
    title = header.get("title")
    out.write(f"{view.harness_label(harness)} session {session}"
              + (f": {title}" if isinstance(title, str) and title else "") + "\n")
    if isinstance(header.get("cwd"), str):
        out.write(f"directory: {header['cwd']}\n")
    if isinstance(header.get("parent"), str):
        out.write(f"parent session: {header['parent']}\n")
    out.write(f"read from: {source.path}\n")
    for line in _lacks(harness, session):
        out.write(line + "\n")
