"""`moxi memory`: search past sessions, list an agent's own, start an ingest or a rebuild,
and see the index.

    moxi memory search "WORDS" [--project P] [--since TIME] [--harness H] [--results]
                               [--subagents] [--scratch] [--forks] [--limit N] [--json]
    moxi memory list [--agent NAME | --project LABEL] [--limit N] [--json]
    moxi memory weigh [TEXT] [--project P] [--session ID] [--scratch] [--forks]
                             [--subagents] [--json]
    moxi memory ingest [--all]
    moxi memory reindex [--relabel]
    moxi memory old-sessions enable | disable [--remove] | remove [--yes]
    moxi memory auto-memory enable | disable
    moxi memory status [--json]
    moxi memory export [--root DIR] [--to DIR] [--no-push]
    moxi memory import DIR
    moxi memory snapshot add NAME --at TIME [--prompt-file FILE] [--markers FILE]...
                                 [--exclude-notes GLOB]... [--exclude-session ID]...
                                 [--keep-session ID]... [--cut-session ID]...
                                 [--keep-notes PATH]... [--notes-dir DIR]...
                                 [--repo-dir DIR]... [--sweep-transcripts]
                                 [--like NAME] [--replace]
    moxi memory snapshot check NAME --session ID... [--prompt-file FILE]
    moxi memory snapshot list
    moxi memory snapshot probe
    moxi memory snapshot show NAME
    moxi memory snapshot remove NAME [--force]

`search` prints each hit (harness, session id, time, project, row kind, then a snippet),
the hits holding every word first and, where hits holding only some of the words fill the
list, one line before the first of those. Under them is one `moxi sessions read` command
that opens the first hit's session around its time. A search that ran exits 0, also with
no hit ("no match in N rows"), and adds one line for each state it can see that leaves its
answer incomplete: the first full read still filling, a rebuild running, or archive
folders no walk has listed whole yet. A folder a walk read before that doesn't answer now
isn't named on every search; `status` and the doctor name it. A missing or unreadable
index exits 1 with what to run; so does a state store that can't be read, naming the store.

`list` prints the caller's own past sessions, newest first: each one's time, harness and
id, from the session table alone (`moxi_memory.listing`), and the line sessions keeps for
it where there is one, waited for `listing.DESCRIPTIONS_WAIT_S` at most. `--agent` lists
another agent's and `--project` a project's, with the agent that ran each. A caller comms gives no name
gets its folder's project, and a first line says so. When there are more than it shows, a last line
says how many. A list that was read exits 0, also an empty one; one exits 1 when the
caller's name didn't come in time, or with no session table or one that can't be read; and
2 with bad arguments, or with no option where comms gives no name and the folder is in no
project.

`weigh` prints the short note for TEXT or UTF-8 standard input, counting how many past
sessions mention its parts. It uses search's project, scratch, fork and subagent scope;
`--session` leaves the prompting session out. A missing or unreadable index or state
store exits as search does, and an unreadable replacement glue file exits 1 naming it.

`ingest` and `reindex` only start the detached ingest child and exit 0 at once, with the
`moxi memory status` line to watch it by; no rebuild ever runs inside this command.
`ingest` asks for a catch-up walk, `--all` for a read of every source from its start.
What either asks for is recorded, so another ingest holding memory's writer lock delays
it but doesn't lose it. Neither command touches that lock, so neither says the work
started: each says it is queued behind a running rebuild, or that it runs now or once the
ingest holding the lock ends. `reindex` builds a new index from every transcript in every
folder that answers (each harness's live root and archive folders), keeps the sessions
of a harness with a folder that doesn't answer, and says so first, naming each folder that
didn't answer the last run and each one sessions' config no longer names. When the
index's rows were stored by an older secrets `redact` than the installed one, the rebuild
is a version rebuild (`moxi_memory.ingest`), and `reindex` says first what it keeps and
what still leaves. `--relabel` derives each session's project label again where its
folder still exists. With old sessions off, both first say from when on sessions are read
and name `old-sessions enable`. What memory holds from before then stays unless a removal
is pending, in which case that removal does the rebuild. Where the index can't be read
now, or a newer memory wrote it, `reindex` then starts
nothing, says why and exits 1; where it is damaged or holds no index, it says that what it
held is lost, and starts. Where memory was never set up they start nothing, say so and exit 1.

`old-sessions disable` turns config `ingest.old_sessions` off and `enable` turns it on
(`moxi_memory.old_sessions`). `disable` prints from when on sessions are read and how many
read earlier can still be searched; a read of old sessions that is running stops by
itself. `remove` takes those out, and `disable --remove` does both: it says what goes and
which snapshots and exports hold old sessions too, asks a person at a terminal, or goes
ahead with `--yes`, and starts the child that builds an index without them. With old
sessions on it refuses. `enable` starts a walk, which reads everything left out. While the index came from
an export, and where memory was never set up, each sets the switch, starts nothing and
says why. Both exit 0 once the switch is set, and `enable` exits 1 when the read couldn't
be started. `remove` and `disable --remove` exit 1 when they start nothing they were asked
for, but 0 on a no and where there is nothing to take out.

`auto-memory disable` sets `autoMemoryEnabled` to false in Claude Code's user settings
file, which turns Claude Code's own memory off, and `enable` sets it to true
(`moxi_memory.setup`). The typed command is the yes: neither asks. Each changes that one
key and keeps the file's mode, a link and every other key's value; `disable` makes the
file where only Claude Code's folder exists. A file that says so already is left as it
is, and the command says so. `enable` adds that auto memory stays off while
`CLAUDE_CODE_DISABLE_AUTO_MEMORY` is set in the environment. Both exit 0, or 1 with the
reason and nothing changed: where Claude Code isn't here (neither the file nor its folder
exists, and none is made), and where the file can't be parsed or written.

`export` writes one project's past sessions, redacted again, to the project's export
folder (`moxi_memory.export`), then commits and pushes it through repo's committer
when repo is installed (`--no-push` writes the files only): every line it prints, then
exit 0, or 1 when it was refused or its commit or push failed.

`import` builds the index from an export folder instead of from transcripts and turns
ingest off (`moxi_memory.importer`): its line, then exit 0, or 1 when it was refused.
While the index came from an export, `ingest` and `reindex` say so and exit 1; with old
sessions off they add what is left out once `import.from` is unset.

`snapshot add` cuts a memory snapshot named NAME as everything stood just before TIME
(`moxi_memory.snapshot`): it prints a line for each part it froze, then the snapshot's
folder, and exits 0; a cut it refuses prints why, with each record still to settle and
the fix, and exits 3, having left nothing behind. With `--prompt-file` it reviews the
records most likely to carry the prompt or its plan (`moxi_memory.snapshot_review`).
`--like NAME` cuts at NAME's moment with the parameters NAME recorded, the options given
beside it added, not config's lists of today, and takes no `--at`, warning of each
prompt or marker file that changed since, and of each repo or notes folder that gives
another commit for the moment; `--replace` lets the cut take the name of a snapshot that
exists, which goes once the new one is whole.

`snapshot list` prints a line per snapshot: its name, moment, runs and how many of them
still hold their lock, how many of its transcript files no longer check out, and
`old-schema` when installed memory can't read it, with the recut that fixes it.
`snapshot show NAME` prints what the snapshot holds, what it left out and those counts,
naming each session with a file changed or gone. Both read and write nothing, and exit 0;
`show` exits 3 for a name no snapshot has. `snapshot remove NAME` takes away the
snapshot's folder with its runs, keeping the runs ledger, and exits 0; while a run still
holds its lock it refuses and exits 3, unless `--force`. Where the system doesn't let the
folder go, as Windows doesn't while a run holds its lock, it exits 3 even with `--force`
and the snapshot stays as it was.

`snapshot check` reads a finished run of a seat on the snapshot NAME, outside the seat,
through the live sessions (`moxi_memory.snapshot_check`): the session `--session` names,
the others it names again, and their subagents. It prints a line saying whether the run
leaked, each flag, and the lists a person reads, then exits 0 with no flag and 1 with any;
a check it can't run prints why and exits 3.

`snapshot probe` runs inside a sandboxed seat, as the launch's probe turn runs it
(`moxi_memory.snapshot_sandbox`): it tells the seat's clone from the run folder
`MOXI_MEMORY_SNAPSHOT` names and its working folder, tries the run's canary and a write
and read in the run's `state/`, appends its line, kind `launch`, to the run's
`sandbox-signs.jsonl`, prints what each part got, and exits 0 when the canary was refused
and the run written and read, else 1; outside a seat it exits 3. Where it can't tell the
clone it tries nothing else, writes a line with the sentence that says why, prints it and
exits 1. Every other command started in a sandboxed
seat (`MOXI_MEMORY_SNAPSHOT_SANDBOXED` set) first writes such a line, kind `seat`, and
exits 3 when it can read the canary, since it then runs outside the sandbox.

`status` prints the index's rows, reads and backlog, whether the first full read has
finished, whether a rebuild is running, a request waiting, the session table's counts
what the last rebuild dropped and kept, and each folder as the last run found it. It
names a Grok, Muse, Antigravity or Copilot with no root here and nothing in the index with
`--json` alone. It exits 1 when there is no index, or one that can't be read.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Sequence

from moxi import exit as codes
from moxi import times

from . import listing
from . import search as searching
from .clock import show
from .settings import HARNESSES

#: The command to watch an ingest or a rebuild by.
WATCH = "moxi memory status"
#: The command that reads a session: sessions' own.
READ = "moxi sessions read"
#: The harness whose hits get a read line with no `--harness`.
READ_DEFAULT_HARNESS = "claude"

_RELATIVE = re.compile(r"(\d+(?:\.\d+)?)\s*([smhdw])")
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 7 * 86400}
#: What `--since` reads beside a time, for its refusal.
OTHER_FORMS = "an age (7d, 12h), a day (2026-11-06, Nov 5, today) or epoch seconds"


def parse_since(text: str, *, now: float | None = None) -> float:
    """`--since`'s TIME as seconds since the epoch: an age (`30m`, `12h`, `7d`, `2w`), or
    else a time or a day as `moxi.times` reads one back (`read_local`, then `read_day`):
    what Moxi prints in either clock (`2026-11-06 7:12 PM`, `Nov 4 19:12`, `today 4:27
    PM`), a day (`2026-11-06`, `Nov 5`, `today`) from its start, ISO 8601 (no zone is
    the time setting's zone) or seconds since the epoch. A bare whole number of four
    digits or fewer is refused: it reads like a year, which as epoch seconds would be a
    moment in 1970 and keep every row."""
    value = text.strip()
    if m := _RELATIVE.fullmatch(value):
        return (time.time() if now is None else now) - float(m.group(1)) * _UNITS[m.group(2)]
    if value.isdigit() and len(value) <= 4:
        raise ValueError(f"{text!r} is not a time: for a year give ISO 8601 "
                         f"({value}-01-01); epoch seconds are ten digits today")
    try:
        return times.read_local(value, now=now)
    except (ValueError, OverflowError, OSError) as exc:
        refused = exc
    try:
        return times.read_local(f"{times.read_day(value, now=now)} 00:00", now=now)
    except (ValueError, OverflowError, OSError):
        raise ValueError(f"{refused}; or {OTHER_FORMS}") from None


def read_line(hit) -> str:
    """The command that opens `hit`'s session around its time. For a hit that isn't
    Claude Code's it names `--harness`, so the read needn't look the session up in
    every harness."""
    parts = [READ, hit.session_id]
    if hit.harness != READ_DEFAULT_HARNESS:
        parts += ["--harness", hit.harness]
    if hit.time is not None:
        parts += ["--around", searching.stamp(hit.time)]
    return " ".join(parts)


def _kind(hit) -> str:
    """What a hit's line says it is: its kind, or a delivered row's writer, so a comms
    message reads as delivered, not typed."""
    from .rows import DELIVERED_WRITERS

    kind = hit.writer if hit.writer in DELIVERED_WRITERS else hit.kind
    if hit.failed:
        kind += ", failed"
    if hit.agent_id:
        kind += f", subagent {hit.agent_id}"
    return kind


def incomplete(result) -> list[str]:
    """One line for each state the search saw that leaves its answer incomplete."""
    lines = []
    scope = getattr(result, "old_sessions", searching.OldSessions())
    note = scope.progress_note(result.filling)
    if note:
        lines.append(note)
    if result.rebuilding is not None:
        since = (show(result.rebuilding) if result.rebuilding
                 else "a moment ago")
        lines.append(f"rebuild running since {since}; sessions since then are not in "  # noqa: MX7 -- since is clock.show
                     "these results")
    if result.unread:
        n = len(result.unread)
        lines.append(f"{n} transcript folder{'' if n == 1 else 's'} not read yet: "
                     "sessions there are not in these results")
    return lines


def _missing_message(exc, rebuilding: float | None, scope=None) -> str:
    from . import index

    if isinstance(exc, searching.StateUnreadable):
        return (f"memory's state store can't be read ({exc}). A rebuild doesn't repair "
                "it. Moved aside, it is made again empty at the next ingest, without "
                "the session table's identities and launch kinds.")
    if isinstance(exc, searching.IndexMissing):
        scope = searching.old_session_scope() if scope is None else scope
        reason, command = searching.missing_index(scope)
        if rebuilding is None:
            message = f"{reason} Run {command}."
        else:
            since = show(rebuilding) if rebuilding else "a moment ago"
            message = (f"{reason} A rebuild has been running since {since}. "  # noqa: MX7 -- since is clock.show
                       f"See {WATCH} for its progress.")
        off = scope.exclusion_note(offer_enable=False)
        return f"{message} {off}" if off else message
    what = f"the index can't be read ({exc})"
    if rebuilding is not None:
        since = show(rebuilding) if rebuilding else "a moment ago"
        return (f"{what}; a rebuild is running since {since}. "  # noqa: MX7 -- since is clock.show
                f"See `{WATCH}` for how far it is.")
    if isinstance(exc, index.PointerUnreadable):
        return f"{what}."
    return (f"{what}. See `{WATCH}`. `moxi memory reindex` starts a detached rebuild; "
            "this search can't wait for it.")


# -- the verbs -------------------------------------------------------------------------

def _search(args, out, prog: str) -> int:
    try:
        since = parse_since(args.since) if args.since is not None else None
    except ValueError as exc:
        print(f"{prog} search: {exc}", file=sys.stderr)
        return codes.USAGE
    def asked(*, counted: bool):
        return searching.search(args.words, project=args.project, since=since,
                                harness=args.harness, results=args.results,
                                subagents=args.subagents, scratch=args.scratch,
                                forks=args.forks, limit=args.limit, counted=counted)

    try:
        # the plain text shows the count only on a miss, so only a miss counts
        result = asked(counted=args.json)
        if not result.hits and result.rows is None:
            result = asked(counted=True)
    except (searching.IndexMissing, searching.IndexUnreadable) as exc:
        scope = searching.old_session_scope()
        message = _missing_message(exc, searching.rebuilding(), scope)
        state = "missing" if isinstance(exc, searching.IndexMissing) else "unreadable"
        if args.json:
            print(json.dumps({"error": state, "message": message,
                              "old_sessions": scope.to_json(searching.Filling(0, None))}),
                  file=out)
        print(f"{prog} search: {message}", file=sys.stderr)
        return codes.ERROR
    notes = incomplete(result)
    if not result.hits:
        note = result.old_sessions.exclusion_note(offer_enable=True)
        if note:
            notes.append(note)
    first = read_line(result.hits[0]) if result.hits else None
    if args.json:
        print(json.dumps({
            "tokens": list(result.tokens), "rows": result.rows,
            "hits": [{"harness": h.harness, "held_in": h.held_in,
                      "is_cloud": h.is_cloud, "session_id": h.session_id,
                      "agent_id": h.agent_id, "time": h.time,
                      "at": None if h.time is None else searching.stamp(h.time),
                      "project": h.project, "kind": h.kind, "writer": h.writer,
                      "tier": h.tier,
                      "failed": h.failed, "snippet": h.snippet, "score": h.score,
                      "every_word": h.every_word,
                      "read_command": read_line(h)} for h in result.hits],
            "widened": result.widened,
            "filling": (None if result.filling is None else
                        {"sources_read": result.filling.read,
                         "listed": result.filling.listed}),
            "rebuild_started_at": result.rebuilding, "unread": list(result.unread),
            "top_read_command": first,
            "old_sessions": result.old_sessions.to_json(result.filling),
            "notes": notes,
        }), file=out)
        return codes.OK
    if not result.hits:
        print(f"no match in {result.rows} rows", file=out)
    for n, hit in enumerate(result.hits, 1):
        if n > 1 and not hit.every_word and result.hits[n - 2].every_word:
            print(f"fewer than {args.limit} hits had every word; the rest have any word",
                  file=out)
        harness_label = (f"{hit.harness} {hit.held_in}"
                         if hit.held_in in ("cowork", "uploaded", "cloud")
                         else hit.harness)
        print(f"{n}. {harness_label}  {hit.session_id}  {show(hit.time)}  "
              f"{hit.project or '-'}  {_kind(hit)}", file=out)
        print(f"   {hit.snippet}", file=out)
    if first is not None:
        print(f"\n{first}", file=out)
    for line in notes:
        print(line, file=out)
    return codes.OK


def _list(args, out, prog: str) -> int:
    try:
        found = listing.read(agent=args.agent, project=args.project, limit=args.limit)
    except listing.ListRefused as exc:
        if args.json:
            print(json.dumps({"error": exc.kind, "message": str(exc)}), file=out)
        print(f"{prog} list: {exc}", file=sys.stderr)
        return codes.USAGE if isinstance(exc, listing.NobodyNamed) else codes.ERROR
    descriptions = listing.read_descriptions(
        [(row.harness, row.session_id) for row in found.rows],
        timeout_s=listing.DESCRIPTIONS_WAIT_S)
    if args.json:
        print(json.dumps({
            "agent": found.agent, "project": found.project,
            "sessions": [{"harness": row.harness, "session_id": row.session_id,
                          "time": row.newest, "at": searching.stamp(row.newest),
                          "agent": row.identity,
                          "description": descriptions.get((row.harness, row.session_id))}
                         for row in found.rows],
            "total": found.total, "is_total_capped": found.is_total_capped,
            "notes": [found.note] if found.note else [],
        }), file=out)
        return codes.OK
    for line in listing.lines(found, descriptions):
        print(line, file=out)
    return codes.OK


def _weigh(args, out, prog: str) -> int:
    from . import weigh as weighing
    from .listener import REMINDER

    if args.text is None or args.text == "-":
        text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    else:
        text = args.text
    if text == "":
        print(f"{prog} weigh: give the prompt text as an argument or on standard input",
              file=sys.stderr)
        return codes.USAGE
    try:
        result = weighing.weigh(text, project=args.project, session_id=args.session,
                                scratch=args.scratch, forks=args.forks,
                                subagents=args.subagents)
    except (searching.IndexMissing, searching.IndexUnreadable) as exc:
        message = _missing_message(exc, searching.rebuilding())
        state = "missing" if isinstance(exc, searching.IndexMissing) else "unreadable"
        if args.json:
            print(json.dumps({"error": state, "message": message}), file=out)
        print(f"{prog} weigh: {message}", file=sys.stderr)
        return codes.ERROR
    except OSError as exc:
        message = str(exc)
        if args.json:
            print(json.dumps({"error": "unreadable", "message": message}), file=out)
        print(f"{prog} weigh: {message}", file=sys.stderr)
        return codes.ERROR
    shown_note = weighing.note(result) or REMINDER
    if args.json:
        print(json.dumps({
            "note": shown_note,
            "parts": [{"text": part.text, "sessions": part.sessions,
                       "last_at": (None if part.last_at is None
                                   else searching.stamp(part.last_at))}
                      for part in result.parts],
            "new": [{"text": unit.text, "sessions": unit.sessions}
                    for unit in result.new],
            "common": result.common,
            "common_at_least": result.common_at_least,
            "uncounted": result.uncounted,
            "partial": result.partial,
            "closest": [{"session_id": item.session_id, "harness": item.harness,
                         "around": (None if item.around is None
                                    else searching.stamp(item.around)),
                         "read_command": item.read_command}
                        for item in result.closest],
            "weighed_tokens": result.weighed_tokens,
            "elapsed_ms": result.elapsed_ms,
            "notes": list(result.notes),
        }), file=out)
        return codes.OK
    print(shown_note, file=out)
    for line in result.notes:
        print(line, file=out)
    return codes.OK


#: `_asked` looks for a running rebuild itself.
_LOOK = object()


def _asked(what: str, go, out, *, joins_removal: bool = False, running=_LOOK) -> None:
    """Start the child that asks for `what` (`go()`, which returns its process id), and
    say what can be known without touching the writer lock: a running rebuild it is
    queued behind, or else a line true whether the child runs it now or waits for the
    ingest holding the lock. The rebuild is looked for before the child starts, so a
    rebuild the child itself starts is never taken for one it waits behind; a caller
    that looked already passes what it found as `running`. With `joins_removal` the
    rebuild that takes old sessions out does it, which the running one may be."""
    if running is _LOOK:
        running = searching.rebuilding()
    pid = go()
    print(f"asked for {what} in the background (process {pid})", file=out)
    if running is not None:
        at = f"at {show(running)}" if running else "a moment ago"
        print(f"the rebuild that started {at} does it, or, if that one can't, the next one "  # noqa: MX7 -- at is clock.show
              "does as soon as it ends" if joins_removal else
              f"it is queued behind the rebuild that started {at}, and runs when that "  # noqa: MX7 -- at is clock.show
              "rebuild ends", file=out)
    else:
        print("it runs now, or, if an ingest holds memory's writer lock, as soon as that "
              f"ingest ends; `{WATCH}` shows which", file=out)
    print(f"watch it with: {WATCH}", file=out)


def _say_imported(out) -> bool:
    """Print why ingest is off, and what old sessions being off adds to it, and return True
    when the index came from an export."""
    from . import importer, old_sessions, settings, setup

    config = settings.read()
    source = importer.imported_from(config)
    if source is None:
        return False
    for line in setup.imported_lines(source, is_on=old_sessions.is_on(config),
                                     moment=old_sessions.read_moment()):
        print(line, file=out)
    return True


class _CantRead(Exception):
    """Why a read asked for now would do nothing."""


def _settled() -> float | None:
    """When memory was set up here, settled as the ingest child would first do
    (`old_sessions.settle`); None where it was never set up. Raises `_CantRead` when it
    can't be settled now."""
    from . import old_sessions

    try:
        return old_sessions.settle()
    except old_sessions.settle_errors() as exc:
        raise _CantRead(f"memory can't tell when it was set up here, so it reads nothing: "
                        f"{exc}") from None


def _left_out_before() -> float | None:
    """The time before which a read asked for now leaves sessions out, or None when it
    reads them all. Raises `_CantRead` where the child would read nothing."""
    from . import old_sessions, settings
    from .setup import SETUP_LINE

    moment = _settled()
    if moment is None:
        raise _CantRead("Memory isn't set up yet, so it reads nothing. To set it up: "
                        f"{SETUP_LINE}")
    return None if old_sessions.is_on(settings.read()) else moment


def _is_index_lost() -> bool:
    """Whether the index in use is damaged or holds no index, so a rebuild with old sessions
    off can keep nothing of it. Raises `_CantRead` when that rebuild would leave the index
    as it is (`old_sessions.IndexStays`)."""
    from . import index, old_sessions

    try:
        index.open_read().close()
    except index.IndexMissing as exc:
        stays, is_lost = old_sessions.why_it_stays(exc), False
    except (index.IndexUnreadable, OSError) as exc:
        stays, is_lost = old_sessions.why_it_stays(exc), True
    else:
        return False
    if stays is not None:
        raise _CantRead(f"nothing was started. {stays}")
    return is_lost


def _check_pointer() -> None:
    """Raise `_CantRead` when a child would stop at the file that names the index in use."""
    from . import index

    fault = index.pointer_fault()
    if fault is not None:
        raise _CantRead(f"nothing was started. {fault}")


def _say_off(before: float, out) -> None:
    from .old_sessions import ENABLE_LINE

    print(f"Old sessions are off, so this reads only sessions from {show(before)} on. To "
          f"read the old ones too: {ENABLE_LINE}", file=out)


def _ingest(args, out, prog: str) -> int:
    from . import start

    if _say_imported(out):
        return codes.ERROR
    try:
        before = _left_out_before()
        _check_pointer()
    except _CantRead as exc:
        print(f"{prog} ingest: {exc}", file=sys.stderr)
        return codes.ERROR
    if before is not None:
        _say_off(before, out)
    if args.all:
        _asked("a read of every source from its start" if before is None
               else "a read of those sessions from their start", start.start_all, out)
    else:
        _asked("a catch-up walk", lambda: start.start_walk(asked=True), out)
    return codes.OK


#: What an ordinary rebuild drops, after "drops".
_DROPS = ("each session whose transcript is gone from every folder of its harness, and only "
          "when every folder of that harness answers it; until the rebuild ends, those "
          "sessions stay searchable. A harness with a folder that doesn't answer keeps all "
          "its sessions.")


def _reindex(args, out, prog: str) -> int:
    from . import start
    from .old_sessions import ENABLE_LINE

    if _say_imported(out):
        return codes.ERROR
    try:
        before = _left_out_before()
        _check_pointer()
        is_lost = before is not None and _is_index_lost()
        joins = before is not None and _join_removal(relabel=args.relabel)
        asked = not joins and _ask_rebuild(relabel=args.relabel)
    except _CantRead as exc:
        print(f"{prog} reindex: {exc}", file=sys.stderr)
        return codes.ERROR
    running = searching.rebuilding()
    behind = _redact_behind()
    goes = joins and not is_lost
    # Whether this rebuild is a version rebuild is decided when it runs, against the
    # index the rebuild before it leaves: behind one going or asked for, the words say no
    # more than holds whichever this one is.
    after = None
    if behind is not None and running is not None:
        after = ("A rebuild is going already. If this one runs after it, rather than being "
                 "it, it drops" if joins else
                 "A rebuild is going already, and this one runs after it. If that one "
                 "finishes, this one drops")
    elif behind is not None and asked:
        after = ("A rebuild is asked for already. If this one runs after it, rather than "
                 "with it, it drops")
    if before is not None:
        _say_off(before, out)
        print(("The index in use is damaged or holds no index, so what memory held from "
               f"before {show(before)} goes with it. {ENABLE_LINE} reads again what still "
               "has a file."
               if is_lost else f"What memory holds from before {show(before)} goes, since you "
               "asked for that; newer sessions stay." if goes else
               f"What memory holds from before {show(before)} stays.")
              + ("" if behind is not None or goes else
                 " A newer session whose file is gone leaves."), file=out)
    if after is not None:
        print(f"{after} " + (_DROPS if before is None
                             else "each newer session whose transcript is gone."), file=out)
    elif behind is not None and goes:
        stored, now = behind
        print(f"The index's rows were stored under secrets' redact version {stored}, and "
              f"the installed secrets is version {now}, so this rebuild redacts every row it "
              "keeps again. Of a source it can't read to its end (a deleted transcript, a "
              "folder that doesn't answer, a harness or subagents' rows the config leaves "
              f"out) it keeps each row it can tell is from {show(before)} on, trimmed at its "
              "stored cuts, and no other. A newer row of a source it reads to its end that "
              "the source no longer gives leaves, as in any rebuild, unless its session also "
              "has a source it can't read. A `moxi memory reindex` after it drops what a "
              "rebuild drops today: each newer session whose transcript is gone.", file=out)
    elif behind is not None:
        stored, now = behind
        reads = "It reads every transcript from its start. " if before is None else ""
        later = ("each session whose transcript is gone" if before is None
                 else "each newer session whose transcript is gone")
        print(f"The index's rows were stored under secrets' redact version {stored}, and "
              f"the installed secrets is version {now}, so this rebuild redacts every row "
              f"again. {reads}It drops no session, and "
              "no row of a source it can't read to its end (a deleted transcript, a folder "
              "that doesn't answer, a harness or subagents' rows the config leaves out): it "
              "keeps those rows, redacted again and trimmed at their stored cuts. A row "
              "of a source it reads to its end that the source no longer gives leaves, as "
              "in any rebuild, unless its session also has a source it can't read. A later "
              f"`moxi memory reindex` drops what a rebuild drops today: {later}.", file=out)
    elif before is None:
        print(f"A rebuild drops {_DROPS}", file=out)
    for line in _last_run_lines():
        print(line, file=out)
    if args.relabel:
        print("--relabel derives each session's project label again where its folder "
              "still exists; a session whose folder is gone keeps its label.", file=out)
    _asked("a relabel" if args.relabel else "a rebuild",
           start.start_waiting if joins else
           lambda: start.start_rebuild(relabel=args.relabel), out, joins_removal=joins,
           running=running)
    return codes.OK


def _ask_rebuild(*, relabel: bool) -> bool:
    """Record the rebuild asked for now (a relabel with `relabel`), as its child records it
    when it starts, so that one typed right after this finds it. Returns whether a rebuild
    or a relabel was asked for already and hasn't begun. Raises `_CantRead` when the state
    store can't be written."""
    import sqlite3

    from moxi import store

    from . import state

    try:
        sc = state.connect()
        try:
            with store.transaction(sc):
                waiting = state.read_request(sc)
                state.ask(sc, "relabel" if relabel else "rebuild")
        finally:
            sc.close()
    except (OSError, store.StoreError, sqlite3.Error, state.Late) as exc:
        raise _CantRead(f"nothing was started. Memory's state store can't be written: "
                        f"{exc}") from None
    return waiting is not None and waiting.kind in ("rebuild", "relabel")


def _join_removal(*, relabel: bool) -> bool:
    """Let the removal of old sessions, where one is still to be done, be the rebuild asked
    for now (`state.join_removal`). Returns whether it is. Raises `_CantRead` when the state
    store can't tell."""
    import sqlite3

    from moxi.store import StoreError

    from . import state

    try:
        sc = state.connect()
        try:
            return state.join_removal(sc, relabel=relabel)
        finally:
            sc.close()
    except (OSError, StoreError, sqlite3.Error, state.Late) as exc:
        raise _CantRead(f"nothing was started. Memory's state store can't be written: "
                        f"{exc}") from None


#: Who the config's history names when a command turns the switch for old sessions.
_BY = "moxi memory old-sessions"


def _set_old_sessions(*, on: bool) -> None:
    from moxi import config

    from . import old_sessions, settings

    was_on = old_sessions.is_on(settings.read())
    if was_on and not on:
        _forget_removal()       # one from before they were last on, which nobody asks for now
    config.set_value(settings.MODULE, old_sessions.KEY, value=on, by=_BY)
    if on:
        _forget_removal()


def _forget_removal() -> None:
    """Forget a removal of old sessions still asked for. Where the state store can't be
    written now, the next child that finds old sessions on does it."""
    import sqlite3

    from moxi.store import StoreError

    from . import old_sessions, state

    try:
        old_sessions.forget_removal()
    except (OSError, StoreError, sqlite3.Error, state.Late):
        pass


def _enable_old_sessions(args, out, prog: str) -> int:
    from . import index, start
    from .setup import SETUP_LINE

    _set_old_sessions(on=True)
    if _say_imported(out):
        print("Old sessions are on, and will be read then too.", file=out)
        return codes.OK
    try:
        moment = _settled()
        fault = index.pointer_fault()
        if fault is not None:
            raise _CantRead(fault)
        if moment is not None:
            start.start_walk(asked=True)
    except (_CantRead, OSError) as exc:
        print(f"{prog} old-sessions enable: Old sessions are on, but their read didn't "
              f"start: {exc}. Start it with: moxi memory ingest", file=sys.stderr)
        return codes.ERROR
    if moment is None:
        print("Old sessions are on. Memory isn't set up yet, so it reads nothing until it "
              f"is. To set it up: {SETUP_LINE}", file=out)
    else:
        print("Old sessions are on. Memory reads them in the background. See how far it "
              f"is: {WATCH}", file=out)
    return codes.OK


def _disable_old_sessions(args, out, prog: str) -> int:
    from .setup import SETUP_LINE

    if args.yes and not args.remove:
        print(f"{prog} old-sessions disable: --yes goes with --remove only", file=sys.stderr)
        return codes.USAGE
    _set_old_sessions(on=False)
    if _say_imported(out):
        return codes.ERROR if args.remove else codes.OK
    try:
        moment = _settled()
    except _CantRead as exc:
        print(f"Old sessions are off. For now {exc}", file=out)
        return codes.ERROR if args.remove else codes.OK
    if moment is None:
        print("Old sessions are off. Memory isn't set up yet; once it is, it reads only "
              f"sessions from then on. To set it up: {SETUP_LINE}", file=out)
        return codes.OK
    print(f"Old sessions are off: nothing from before {show(moment)} is read from now on."
          + ("" if args.remove else _kept_words(moment)), file=out)
    if not args.remove:
        return codes.OK
    try:
        return _take_out(moment, args, out)
    except _CantRead as exc:
        print(f"{prog} old-sessions disable: Old sessions are off, but taking out what was "
              f"read of them didn't start: {exc}", file=sys.stderr)
        return codes.ERROR


def _remove_old_sessions(args, out, prog: str) -> int:
    from .old_sessions import DISABLE_LINE

    if _say_imported(out):
        return codes.ERROR
    try:
        moment = _left_out_before()
        if moment is None:
            raise _CantRead("nothing was started. Old sessions are on, so memory would read "
                            f"them again. To turn them off and take them out: {DISABLE_LINE} "
                            "--remove")
        return _take_out(moment, args, out)
    except _CantRead as exc:
        print(f"{prog} old-sessions remove: {exc}", file=sys.stderr)
        return codes.ERROR


def _take_out(moment: float, args, out) -> int:
    """Ask whether to take what memory holds from before `moment` out, and start that on a
    yes. Raises `_CantRead` where nothing can be started."""
    import moxi.terminal

    from . import index, old_sessions, setup

    _check_pointer()
    if _is_index_lost():
        raise _CantRead("nothing was started. The index in use is damaged or holds no index. "
                        f"{old_sessions.REINDEX_LINE} replaces it, and what memory held from "
                        f"before {show(moment)} goes with it")
    if _is_removal_asked():
        return _start_removal(out)      # the person said yes to it already
    try:
        taken = old_sessions.to_take_out(moment, for_removal=True)
        if not (taken.old or taken.untold or taken.entries):
            _say_nothing_old(moment, out)
            return codes.OK
    except (index.IndexMissing, index.IndexUnreadable) as exc:
        raise _CantRead(f"nothing was started. {exc}") from None
    for line in _others_with_old(moment):
        print(line, file=out)
    question = " ".join(_removal_words(moment, taken))
    if args.yes:
        print(question.replace("Take", "Taking", 1).replace("memory?", "memory.", 1), file=out)
    elif moxi.terminal.person() is not True:
        print(question, file=out)
        raise _CantRead("nothing was started. Only a person at a terminal is asked; to go "
                        "ahead without the question add --yes")
    elif not setup.confirm(f"{question} [y/N] "):
        print("Nothing is taken out.", file=out)
        return codes.OK
    return _start_removal(out)


def _removal_words(moment: float, taken) -> list[str]:
    """The question before a removal, including what it takes out."""
    from collections import Counter

    from moxi.harnesses import display_name

    n, untold, entries = len(taken.old), len(taken.untold), len(taken.entries)
    lost = len(taken.lost & taken.old)
    words = [f"Take everything from before {show(moment)} out of memory?"]
    if n:
        words.append(f"That is {n} session{'' if n == 1 else 's'}, some only in part."
                     if n > 1 else "That is 1 session, or a part of it.")
    if entries and n:
        words.append(f"The list of sessions names {entries} more, which "
                     f"{'goes' if entries == 1 else 'go'} too.")
    elif entries:
        words.append("That is 1 entry in the list of sessions, with its name and folder; no "
                     "line of it is held." if entries == 1 else
                     f"That is {entries} entries in the list of sessions, with their names "
                     "and folders; no line of them is held.")
    words.append("Your session files stay.")
    if lost:
        words.append(("It has" if n == 1 else
                      f"{lost} of them {'has' if lost == 1 else 'have'}")
                     + " no file memory can read now; unless that changes, what goes "
                     f"{'of it' if n == 1 else 'of those'} can't be read again.")
    if untold:
        words.append(f"{untold} newer Codex session{'' if untold == 1 else 's'} "
                     f"{'loses' if untold == 1 else 'lose'} lines too, or all of them: "
                     "without a file it can read, memory can't tell which of those are old.")
    excluded = Counter(harness for harness, _ in taken.excluded)
    excluded_lost = Counter(harness for harness, _ in taken.excluded & taken.lost)
    for harness, count in sorted(excluded.items(), key=lambda item: display_name(item[0])):
        label = display_name(harness)
        words.append(f"Your memory settings leave out {label}, so "
                     f"{count} {label} session{' goes' if count == 1 else 's go'} "
                     "in full, including any newer ones.")
        if missing := excluded_lost[harness]:
            subject = ("It has" if count == 1 else
                       f"{missing} of them {'has' if missing == 1 else 'have'}")
            words.append(f"{subject} no file memory can read now.")
    return words


def _say_nothing_old(moment: float, out) -> None:
    from . import index

    words = f"Memory holds nothing from before {show(moment)}, so there is nothing to take out."
    n = index.current()
    if n is not None and any(older < n for older in index.generations()):
        words = (f"The index in use holds nothing from before {show(moment)}. The one before "
                 "it is still on the disk, since a program has it open; it goes at the next "
                 "read after that program lets go.")
    print(words, file=out)


def _others_with_old(moment: float) -> list[str]:
    """A line for each memory snapshot and export that holds something from before `moment`,
    or may since it can't be read; a removal leaves them."""
    import os

    from . import old_sessions, settings
    from .export import SESSIONS_DIR
    from .snapshot import listed

    lines = [f"The memory snapshot {kept.name} holds old sessions too, and keeps them. To "
             f"remove it: moxi memory snapshot remove {kept.name}"
             for kept in listed(decay=False)
             if old_sessions.snapshot_holds_old(kept.path, moment)]
    for given in settings.read()["export.dirs"].values():
        export_dir = os.path.expanduser(given)
        if old_sessions.export_holds_old(os.path.join(export_dir, SESSIONS_DIR), moment):
            lines.append(f"The export in {export_dir} holds old sessions too, and keeps them.")
    return lines


def _is_removal_asked() -> bool:
    """Whether old sessions are still to be taken out; false where the state store can't be
    read now."""
    from . import state

    return state.peek_removal() is not None


def _start_removal(out) -> int:
    """Ask for the removal and start its child. Raises `_CantRead` when it isn't asked for."""
    import sqlite3

    from moxi.store import StoreError

    from . import start, state

    try:
        sc = state.connect()
        try:
            state.ask_removal(sc)
        finally:
            sc.close()
    except (OSError, StoreError, sqlite3.Error, state.Late) as exc:
        raise _CantRead(f"nothing was started. Memory's state store can't be written: "
                        f"{exc}") from None
    try:
        start.start_waiting()
    except OSError as exc:
        raise _CantRead(f"its process didn't start: {exc}. It is done after the next session "
                        f"ends, unless you turn old sessions on before") from None
    print("Memory is taking them out in the background, and reads your newer sessions again "
          f"for it. Until it's done they can still be found. See how far it is: {WATCH}",
          file=out)
    return codes.OK


def _kept_words(moment: float) -> str:
    """What memory still holds from before `moment`, as sentences to add; nothing when it
    holds none."""
    from . import index, old_sessions

    try:
        taken = old_sessions.to_take_out(moment)
    except index.IndexUnreadable:
        return " What was read earlier stays."
    n, entries = len(taken.old), len(taken.entries)
    if n == entries == 0:
        return ""
    listed = f"{entries} {'more' if n else 'session' if entries == 1 else 'sessions'}"
    kept = ", and ".join([
        *([f"{n} session{'' if n == 1 else 's'} read earlier can still be searched"]
          if n else []),
        *([f"the list of sessions still names {listed} from before then"]
          if entries else [])])
    kept = " " + kept[0].upper() + kept[1:]
    if _is_removal_asked():
        return f"{kept} until they are taken out, as you asked. See how far it is: {WATCH}"
    return f"{kept}. To take them out: {old_sessions.REMOVE_LINE}"


_OLD_SESSIONS_VERBS = {
    "disable": _disable_old_sessions,
    "enable": _enable_old_sessions,
    "remove": _remove_old_sessions,
}


def _old_sessions(args, out, prog: str) -> int:
    return _OLD_SESSIONS_VERBS[args.old_sessions_verb](args, out, prog)


def _auto_memory(args, out, prog: str) -> int:
    """`auto-memory enable` and `disable`: Claude Code's own memory, turned on or off in
    its settings file."""
    import os

    from . import setup

    on = args.auto_memory_verb == "enable"
    said = f"{prog} auto-memory {args.auto_memory_verb}"
    try:
        written, changed = setup.set_auto_memory(os.environ, on=on)
    except setup.NoClaudeCode as exc:
        print(f"{said}: nothing was changed. Claude Code isn't here: {exc}", file=sys.stderr)
        return codes.ERROR
    except setup.Unreadable as exc:
        print(f"{said}: nothing was changed. {exc}", file=sys.stderr)
        return codes.ERROR
    except OSError as exc:
        print(f"{said}: nothing was changed. Claude Code's settings file can't be written: "
              f"{exc.strerror or exc}", file=sys.stderr)
        return codes.ERROR
    key = setup.AUTO_MEMORY_KEY
    if on and setup.off_by_variable(os.environ):
        file = (f"{key} is true in {written}" if changed else
                f"{written} doesn't turn it off, and nothing was changed")
        print(f"Claude Code's auto memory stays off while {setup.AUTO_MEMORY_ENV} is set in "
              f"this environment: {file}.", file=out)
    elif changed:
        print(f"Claude Code's auto memory is {'on' if on else 'off'}: {key} is "
              f"{'true' if on else 'false'} in {written}.", file=out)
    elif on:
        print(f"Claude Code's auto memory is on already: {written} doesn't turn it off. "
              "Nothing was changed.", file=out)
    else:
        print(f"Claude Code's auto memory is off already: {key} is false in {written}. "
              "Nothing was changed.", file=out)
    return codes.OK


def _redact_behind() -> tuple[int, int] | None:
    """The index's redact version and the installed secrets', when the index's is lower;
    None when it isn't, or there is no index to read."""
    from . import index
    from .rows import redact_version

    try:
        with index.open_read() as reader:
            stored = index.stored_redact_version(reader.conn)
    except (index.IndexMissing, index.IndexUnreadable):
        return None
    now = redact_version()
    return (stored, now) if stored < now else None


def _last_run_lines() -> list[str]:
    """`roots.lines` for the folders the last run recorded, said against sessions'
    config now; none when there is no index to read."""
    from . import roots, index
    from . import status as stat

    try:
        with index.open_read() as reader:
            records = roots.read_all(reader.conn)
    except (index.IndexMissing, index.IndexUnreadable):
        return []
    return roots.lines(stat.against_config(records))


def _counts(by: dict) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(by.items())) or "none"


def _prompt_note_line(summary: dict[str, object]) -> str:
    """The prompt-note scope and its seven-day health as one status line."""
    scope = summary.get("scope")
    if scope == "all":
        setting = "on for every session"
    elif scope == "identities":
        setting = f"on for {summary.get('identities', 0)} identities"
    elif scope == "off":
        setting = "off"
    else:
        setting = "unknown (memory's config can't be read)"
    notes = int(summary.get("notes", 0))
    partial = int(summary.get("partial", 0))
    reminders = summary.get("reminders", {})
    reminder_count = sum(reminders.values()) if isinstance(reminders, dict) else 0
    reasons = (f" ({_counts(reminders)})" if isinstance(reminders, dict) and reminders
               else "")
    median = summary.get("median_elapsed_ms")
    median_text = "none" if median is None else f"{median:g} ms"
    reminder_word = "reminder" if reminder_count == 1 else "reminders"
    return (f"prompt note: {setting}; last 7 days: {notes} notes ({partial} partial), "
            f"{reminder_count} {reminder_word}{reasons}, median {median_text}")


def _status(args, out, prog: str) -> int:
    from . import index
    from . import status as stat

    s = stat.status(with_old_count=args.json)
    if args.json:
        print(json.dumps(s.to_json()), file=out)
        return codes.OK if s.index == stat.OK else codes.ERROR
    # A harness with no store here and nothing indexed is named by `--json` alone.
    absent = stat.left_out({*(s.backlog or ()), *s.last_walk, *s.roots})
    if s.index == stat.MISSING:
        print(f"index: none ({s.reason})", file=out)
    elif s.index == stat.UNREADABLE:
        print(f"index: can't be read ({s.reason})", file=out)
    else:
        print(f"index: generation {s.generation}, tokenizer {s.tokenizer}", file=out)
        if s.imported_from:
            print(f"imported: built from the export in {s.imported_from}; memory reads "
                  "no transcripts here while config import.from is set", file=out)
        tiers = s.rows
        print(f"rows: tier 1 {_counts(tiers.get('1', {}))}; tier 2 (tool results) "
              f"{_counts(tiers.get('2', {}))}; subagents {_counts(tiers.get('subagents', {}))}",
              file=out)
        print(f"sources: {s.sources_read} read, {s.sources_not_read} not read "
              "(compressed Codex rollouts, which sessions can't read)", file=out)
        if s.keeps_delivered is False:
            print(f"delivered messages: {stat.DELIVERED_BEHIND}", file=out)
        walks = ", ".join(f"{h} {show(t)}" for h, t in sorted(s.last_walk.items())
                          if h not in absent)
        print(f"last ingest: {show(s.last_ingest)}; last walk: "
              f"{walks or 'none yet'}", file=out)
        if s.backlog is None:
            print("backlog: unknown (memory's config can't be read)", file=out)
        else:
            known = {h: n for h, n in s.backlog.items()
                     if n is not None and h not in absent}
            unknown = sorted(h for h, n in s.backlog.items() if n is None)
            line = (f"backlog: {sum(known.values())} sources changed since the last walk"
                    f" ({_counts(known)})")
            if unknown:
                line += f"; root not listable: {', '.join(unknown)}"
            print(line, file=out)
    print(f"old sessions: {s.old_session_detail()}", file=out)
    if s.rebuilding is None:
        print("rebuild: none running", file=out)
    else:
        since = show(s.rebuilding) if s.rebuilding else "a moment ago"
        pid = f" (process {s.rebuild_pid})" if s.rebuild_pid else ""
        print(f"rebuild: running since {since}{pid}", file=out)  # noqa: MX7 -- since is clock.show
    if s.waiting is None:
        print("request waiting: none", file=out)
    else:
        print(f"request waiting: {s.waiting['kind']}, asked {show(s.waiting['asked_at'])}",
              file=out)
    print(_prompt_note_line(s.prompt_note), file=out)
    if s.index == stat.OK:
        if s.rebuilt is None:
            print("last rebuild: none yet", file=out)
        else:
            print(f"last rebuild: started {show(s.rebuilt)}, dropped "
                  f"{s.dropped or 0} sessions whose transcript was gone, kept "
                  f"{s.kept or 0} it couldn't read", file=out)
        from . import roots

        records = {h: [roots.Root.from_json(r) for r in recs]
                   for h, recs in s.roots.items() if h not in absent}
        lines = roots.lines(records)
        count = sum(len(recs) for recs in records.values())
        if not lines:
            print(f"folders: {count} answered the last run" if count else
                  "folders: none walked yet", file=out)
        else:
            print("folders:", file=out)
            for line in lines:
                print(f"  {line}", file=out)
    sessions = s.sessions
    if s.sessions_unreadable is not None:
        print(f"sessions: the state store can't be read ({s.sessions_unreadable})",
              file=out)
    elif sessions:
        print(f"sessions: {sessions['total']} (by launch kind: "
              f"{_counts(sessions['by_kind'])}); {sessions['with_identity']} with an "
              f"identity, {sessions['without_identity']} without", file=out)
    else:
        print("sessions: none recorded yet", file=out)
    if s.index == stat.MISSING and s.rebuilding is None:
        text, command = searching.missing_index(s.old_sessions)
        print(f"{text} Run {command}.", file=out)
    elif s.index == stat.UNREADABLE and s.rebuilding is None and index.pointer_fault() is None:
        print("run `moxi memory reindex` to build the index; it runs in the background",
              file=out)
    return codes.OK if s.index == stat.OK else codes.ERROR


def _export(args, out, prog: str) -> int:
    from . import export

    done = export.export(args.root, to=args.to, push=not args.no_push)
    for line in done.lines:
        print(line, file=out)
    return done.code


def _import(args, out, prog: str) -> int:
    from . import importer

    done = importer.import_export(args.export_dir)
    for line in done.lines:
        print(line, file=out)
    return done.code


def _snapshot(args, out, prog: str) -> int:
    return _SNAPSHOT_VERBS[args.snapshot_verb](args, out, prog)


def _snapshot_add(args, out, prog: str) -> int:
    from . import snapshot

    if (args.at is None) == (args.like is None):
        print(f"{prog} snapshot add: give --at TIME, or --like NAME for its moment",
              file=sys.stderr)
        return codes.USAGE
    at = 0.0
    if args.at is not None:
        try:
            at = times.read_local(args.at)
        except (ValueError, OverflowError, OSError) as exc:
            print(f"{prog} snapshot add: --at {exc}", file=sys.stderr)
            return codes.USAGE
    ask = snapshot.Ask(name=args.name, at=at, exclude_notes=tuple(args.exclude_notes),
                       exclude_sessions=tuple(args.exclude_session),
                       notes_dirs=tuple(args.notes_dir), repo_dirs=tuple(args.repo_dir),
                       prompt_file=args.prompt_file,
                       markers=tuple(args.markers), keep_sessions=tuple(args.keep_session),
                       cut_sessions=tuple(args.cut_session),
                       keep_notes=tuple(args.keep_notes),
                       sweep_transcripts=args.sweep_transcripts, replace=args.replace)
    try:
        if args.like is not None:
            ask = snapshot.ask_like(args.like, name=args.name, more=ask)
        added = snapshot.add(ask, say=lambda line: print(line, file=out))
    except snapshot.Refused as exc:
        return _snapshot_refused(exc, f"{prog} snapshot add")
    for line in added.lines:
        print(line, file=out)
    if added.replaced is not None:
        print(f"the snapshot {added.name} cut before is removed", file=out)
    print(f"snapshot {added.name} cut at {show(added.at)}: {added.path}", file=out)
    return codes.OK


def _snapshot_refused(exc, where: str) -> int:
    print(f"{where}: {exc.what}", file=sys.stderr)
    for line in exc.lines:
        print(f"  {line}", file=sys.stderr)
    if exc.fix:
        print(f"  fix: {exc.fix}", file=sys.stderr)
    return codes.REFUSED


def _snapshot_check(args, out, prog: str) -> int:
    from . import snapshot, snapshot_check

    try:
        checked = snapshot_check.check(args.name, tuple(args.session),
                                       prompt_file=args.prompt_file)
    except snapshot.Refused as exc:
        return _snapshot_refused(exc, f"{prog} snapshot check")
    for line in checked.lines():
        print(line, file=out)
    return codes.ERROR if checked.leaked else codes.OK


def _snapshot_probe(args, out, prog: str) -> int:
    import os

    from . import snapshot_sandbox

    run = snapshot_sandbox.seat_run(os.environ)
    if not run:
        print(f"{prog} snapshot probe: this process runs in no memory snapshot seat "
              f"({snapshot_sandbox.SNAPSHOT_ENV} is not set)", file=sys.stderr)
        return codes.REFUSED
    try:
        found = snapshot_sandbox.probe_sandbox(run, kind=snapshot_sandbox.KIND_LAUNCH)
    except snapshot_sandbox.Untold as exc:
        print(f"{prog} snapshot probe: {exc.sentence}", file=sys.stderr)
        return codes.ERROR
    except OSError as exc:
        print(f"{prog} snapshot probe: its line can't be written to the run's "
              f"{snapshot_sandbox.SIGNS} ({exc.strerror or exc})", file=sys.stderr)
        return codes.ERROR
    if found.refused is not None:
        print(f"line: {found.signs}", file=out)
        print(f"{prog} snapshot probe: {found.refused}", file=sys.stderr)
        return codes.ERROR
    print(f"clone: {found.work}", file=out)
    print(f"canary: {found.canary} ({found.canary_says})", file=out)
    print(f"run state written: {'yes' if found.run_written else 'no'}, read back: "
          f"{'yes' if found.run_read else 'no'}", file=out)
    print(f"line: {found.signs}", file=out)
    if not found.ok:
        print(f"{prog} snapshot probe: {'; '.join(found.failed())}", file=sys.stderr)
        return codes.ERROR
    return codes.OK


def _snapshot_list(args, out, prog: str) -> int:
    from . import snapshot

    kept = snapshot.listed()
    if not kept:
        print("no memory snapshots", file=out)
    for item in kept:
        line = (f"{item.name}  at {show(item.at)}  {len(item.runs)} runs, "
                f"{len(item.running)} running  {_decay_short(item)}")
        if item.marks:
            line += f"  {' '.join(item.marks)}"
        print(line, file=out)
        if snapshot.OLD_SCHEMA in item.marks:
            print(f"  fix: moxi memory snapshot add {item.name} --like {item.name} --replace",
                  file=out)
    return codes.OK


def _decay_short(item) -> str:
    if item.decay is None:
        return f"transcripts not checked: {item.decay_why}"
    d = item.decay
    line = f"{d.changed + d.gone} of {d.entries} transcript files no longer check out"
    if d.offline:
        line += f", {d.offline} can't be checked now"
    return line


def _snapshot_show(args, out, prog: str) -> int:
    from . import snapshot

    try:
        item = snapshot.find(args.name)
    except snapshot.Refused as exc:
        return _snapshot_refused(exc, f"{prog} snapshot show")
    found = item.manifest
    print(f"snapshot {item.name}: {item.path}", file=out)
    print(f"  moment: {show(item.at)}"
          + (f"; cut {show(item.cut_at)}" if item.cut_at is not None else ""), file=out)
    readable = "can't be read here" if item.marks else "read here"
    print(f"  index schema {item.schema}, {readable}"
          + (f" ({' '.join(item.marks)})" if item.marks else ""), file=out)
    if snapshot.OLD_SCHEMA in item.marks:
        print(f"  fix: moxi memory snapshot add {item.name} --like {item.name} --replace",
              file=out)
    index_counts = found.get("index") or {}
    if index_counts:
        print(f"  index: {index_counts.get('rows', 0)} rows and {index_counts.get('tails', 0)} "
              f"tool-result tails of {index_counts.get('sessions', 0)} sessions; "
              f"{index_counts.get('sessions_left_out', 0)} sessions left out whole", file=out)
    cut = found.get("cut_list") or {}
    if cut:
        print(f"  transcripts at the cut: {cut.get('sessions', 0)} sessions in "
              f"{cut.get('entries', 0)} files", file=out)
    print(f"  transcripts now: {_decay_short(item)}", file=out)
    if item.decay is not None and item.decay.short_sessions:
        print(f"  sessions with a file changed or gone ({len(item.decay.short_sessions)} of "
              f"{item.decay.sessions}):", file=out)
        for session in item.decay.short_sessions:
            print(f"    {session}", file=out)
    notes = found.get("notes") or {}
    for held in notes.get("folders") or ():
        print(f"  notes: {held.get('live')}: {held.get('files', 0)} files"
              + (f", {len(held.get('left_out') or ())} left out"
                 if held.get("left_out") else ""), file=out)
    if notes and not notes.get("held"):
        print(f"  notes: none frozen ({notes.get('why')})", file=out)
    for held in (found.get("repos") or {}).get("folders") or ():
        print(f"  repo: {held.get('live')}: commit {str(held.get('commit'))[:12]}", file=out)
    print(f"  left out as earlier seat runs: {found.get('runs_left_out', 0)} sessions",
          file=out)
    print(f"  runs: {len(item.runs)}, {len(item.running)} still holding their lock", file=out)
    for run in item.running:
        print(f"    {run}", file=out)
    print(f"  cut it again: moxi memory snapshot add NEW --like {item.name}", file=out)
    return codes.OK


def _snapshot_remove(args, out, prog: str) -> int:
    from . import snapshot

    try:
        removed = snapshot.remove(args.name, force=args.force)
    except snapshot.Refused as exc:
        return _snapshot_refused(exc, f"{prog} snapshot remove")
    line = f"snapshot {removed.name} removed, with {len(removed.runs)} runs: {removed.path}"
    if removed.forced:
        line += f" ({len(removed.forced)} still held their lock)"
    print(line, file=out)
    if removed.left is not None:
        print("  some of its files couldn't be taken away yet; the next cut removes them: "
              f"{removed.left}", file=out)
    return codes.OK


_SNAPSHOT_VERBS = {
    "add": _snapshot_add,
    "check": _snapshot_check,
    "list": _snapshot_list,
    "probe": _snapshot_probe,
    "remove": _snapshot_remove,
    "show": _snapshot_show,
}


_VERBS = {
    "auto-memory": _auto_memory,
    "export": _export,
    "import": _import,
    "ingest": _ingest,
    "list": _list,
    "old-sessions": _old_sessions,
    "reindex": _reindex,
    "search": _search,
    "snapshot": _snapshot,
    "status": _status,
    "weigh": _weigh,
}


def _parser(prog: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog, description="Search past sessions of every harness, and keep the "
                               "index behind the search.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    p = verbs.add_parser(
        "search", help="search past sessions",
        description="Search past sessions for WORDS: hits holding every word first, then "
                    "hits holding any of them, best match first within each. Each word "
                    "is searched as written, stemmed (running finds runs); punctuation "
                    "only separates words.")
    p.add_argument("words", metavar="WORDS", help="what to search for")
    p.add_argument("--project", metavar="P", help="only sessions of project label P")
    p.add_argument("--since", metavar="TIME",
                   help="only rows at or after TIME: an age (7d, 12h), a time as Moxi "
                        "shows one (2026-11-06 7:12 PM, Nov 4 19:12, today 4:27 PM), a "
                        "day (2026-11-06, Nov 5, today), ISO 8601 (no zone is the time "
                        "setting's zone) or epoch seconds")
    p.add_argument("--harness", choices=HARNESSES, help="only this harness's sessions")
    p.add_argument("--results", action="store_true",
                   help="search the ends of tool results too")
    p.add_argument("--subagents", action="store_true",
                   help="search subagent sessions too (indexed only when config "
                        "index.include_subagents is on)")
    p.add_argument("--scratch", action="store_true",
                   help="search sessions launched as scratch too")
    p.add_argument("--forks", action="store_true",
                   help="search sessions launched as forks or as child presets too")
    p.add_argument("--limit", type=_positive, default=10, metavar="N",
                   help="how many hits (default 10)")
    p.add_argument("--json", action="store_true", help="print one JSON object")

    p = verbs.add_parser(
        "list", help="list your own past sessions, newest first",
        description="List the past sessions run under your agent name, from any project, "
                    "newest first, without the one you are in, each with the line kept "
                    "for it where there is one. Where comms gives no name, those of the "
                    "project this runs in. moxi sessions read opens one.")
    whose = p.add_mutually_exclusive_group()
    whose.add_argument("--agent", type=_not_blank, metavar="NAME",
                       help="this agent's sessions instead: its whole name, with its "
                            "@scope when it has one")
    whose.add_argument("--project", type=_not_blank, metavar="LABEL",
                       help="the sessions of project label LABEL instead, each with the "
                            "agent that ran it")
    p.add_argument("--limit", type=_positive, default=listing.LIMIT, metavar="N",
                   help=f"how many sessions (default {listing.LIMIT})")
    p.add_argument("--json", action="store_true", help="print one JSON object")

    p = verbs.add_parser(
        "weigh", help="weigh a prompt against past sessions",
        description="Print the short memory note for TEXT, or for standard input when "
                    "TEXT is left out or is -. The counts say how many past sessions "
                    "mention parts of the prompt; they are not decisions.")
    p.add_argument("text", nargs="?", metavar="TEXT", help="the prompt text")
    p.add_argument("--project", metavar="P", help="only sessions of project label P")
    p.add_argument("--session", metavar="ID", help="leave this session out")
    p.add_argument("--scratch", action="store_true",
                   help="count sessions launched as scratch too")
    p.add_argument("--forks", action="store_true",
                   help="count sessions launched as forks or as child presets too")
    p.add_argument("--subagents", action="store_true",
                   help="count subagent sessions too (indexed only when config "
                        "index.include_subagents is on)")
    p.add_argument("--json", action="store_true", help="print one JSON object")

    p = verbs.add_parser("ingest", help="ask for new transcript lines to be read, and "
                                        "return",
                         description="Ask for a catch-up read of every harness root in the "
                                     "background, and return at once. Another ingest "
                                     "holding the writer lock delays it; it is not lost.")
    p.add_argument("--all", action="store_true",
                   help="read every source from its start instead")

    p = verbs.add_parser("reindex", help="ask for a rebuild of the index, and return",
                         description="Ask for a rebuild of the index from every transcript "
                                     "the harnesses still keep, in the background, and "
                                     "return at once. Another ingest holding the writer "
                                     "lock delays it; it is not lost.")
    p.add_argument("--relabel", action="store_true",
                   help="also derive each session's project label again from its folder")

    p = verbs.add_parser("old-sessions", help="read sessions from before memory was set "
                                              "up, or leave them out",
                         description="Old sessions are those from before memory was set up "
                                     "on this machine. They are read unless this turns "
                                     "them off (config ingest.old_sessions).")
    old_sessions_verbs = p.add_subparsers(dest="old_sessions_verb", metavar="VERB")
    old_sessions_verbs.required = True
    old_sessions_verbs.add_parser(
        "enable", help="read old sessions too",
        description="Read old sessions too: turn them on, start reading in the background "
                    "everything left out so far, and return at once.")
    p = old_sessions_verbs.add_parser(
        "disable", help="leave old sessions out from now on",
        description="Leave old sessions out from now on. A read of them that is running "
                    "stops, new sessions are still read, and what was read earlier can "
                    "still be searched unless --remove takes it out.")
    p.add_argument("--remove", action="store_true",
                   help="also take out what was read of them, as `remove` does")
    p.add_argument("--yes", action="store_true", help="with --remove: don't ask first")
    p = old_sessions_verbs.add_parser(
        "remove", help="take what was read of old sessions out of memory",
        description="Take what memory holds from before it was set up out, once old sessions "
                    "are off: build an index without it in the background and switch to it. "
                    "Says what goes and asks first. Your session files, memory snapshots and "
                    "exports stay as they are.")
    p.add_argument("--yes", action="store_true",
                   help="don't ask first; needed where no person is at a terminal")

    p = verbs.add_parser("auto-memory", help="turn Claude Code's own memory off, or back "
                                             "on",
                         description="Claude Code keeps a memory of its own, and Moxi "
                                     "isn't meant to run beside a second one. This sets "
                                     "autoMemoryEnabled in Claude Code's user settings "
                                     "file and changes nothing else there.")
    auto_memory_verbs = p.add_subparsers(dest="auto_memory_verb", metavar="VERB")
    auto_memory_verbs.required = True
    auto_memory_verbs.add_parser(
        "disable", help="turn Claude Code's auto memory off",
        description="Set autoMemoryEnabled to false in Claude Code's user settings file.")
    auto_memory_verbs.add_parser(
        "enable", help="turn Claude Code's auto memory back on",
        description="Set autoMemoryEnabled to true in Claude Code's user settings file.")

    p = verbs.add_parser("status", help="print the index's state",
                         description="Print the index's rows and reads, the backlog, "
                                     "whether a rebuild is running, and the session "
                                     "table's counts.")
    p.add_argument("--json", action="store_true", help="print one JSON object")

    p = verbs.add_parser("export", help="write one project's past sessions to its export "
                                        "folder",
                         description="Write the past sessions whose working folder was "
                                     "inside the project's root, each text redacted again "
                                     "with config export.sets, to the project's export "
                                     "folder: a git clone of a private repo kept for it.")
    p.add_argument("--root", metavar="DIR",
                   help="the project's root folder (default: the top of the git work tree "
                        "this runs in)")
    p.add_argument("--to", metavar="DIR",
                   help="the export folder (default: the root's in config export.dirs)")
    p.add_argument("--no-push", action="store_true",
                   help="write the files only; commit and push nothing")

    p = verbs.add_parser("import", help="build the index from a project's export",
                         description="Build the index from an export folder (one "
                                     "moxi memory export wrote) instead of from "
                                     "transcripts, switch to it, and turn ingest off "
                                     "while config import.from names the folder.")
    p.add_argument("export_dir", metavar="DIR", help="the export folder")

    p = verbs.add_parser("snapshot", help="cut, list, show and remove memory snapshots",
                         description="Memory snapshots: frozen copies of the index, the "
                                     "session table, the transcripts and the notes as they "
                                     "stood just before a moment.")
    snapshot_verbs = p.add_subparsers(dest="snapshot_verb", metavar="VERB")
    snapshot_verbs.required = True
    p = snapshot_verbs.add_parser(
        "add", help="cut a memory snapshot",
        description="Cut a memory snapshot named NAME of everything dated before TIME: a "
                    "trimmed copy of the index and the session table, a list of the "
                    "transcript files up to TIME, the notes as they stood then, and each "
                    "named repo cut to its last commit before TIME. It runs no ingest and "
                    "writes nothing outside memory's snapshots folder.")
    p.add_argument("name", metavar="NAME",
                   help="the snapshot's name: lower-case letters, digits and -")
    p.add_argument("--at", metavar="TIME",
                   help="the moment: everything dated before it is kept, everything at or "
                        "after it left out. Set it at or before the first record that "
                        "planned the test, not at the prompt's own time. A time as Moxi "
                        "shows one, ISO 8601 or epoch seconds. Needed unless --like")
    p.add_argument("--prompt-file", metavar="FILE",
                   help="the test prompt's text: lists the records before TIME most "
                        "likely to carry it or its plan, each to settle before the cut "
                        "runs, and marks its opening. Only its SHA-256 is kept")
    p.add_argument("--markers", action="append", default=[], metavar="FILE",
                   help="a file of marker lines, beside config snapshot.marker_files: a "
                        "session holding one is cut just before it, a notes file holding "
                        "one left out (repeatable)")
    p.add_argument("--sweep-transcripts", action="store_true",
                   help="also read every transcript file up to TIME for the markers, not "
                        "only the index; takes minutes on a large machine")
    p.add_argument("--exclude-notes", action="append", default=[], metavar="GLOB",
                   help="leave out notes files this glob under a notes folder matches, "
                        "beside config snapshot.exclude_notes (repeatable)")
    p.add_argument("--exclude-session", action="append", default=[], metavar="ID",
                   help="leave this session out whole (repeatable)")
    p.add_argument("--keep-session", action="append", default=[], metavar="ID",
                   help="settle this session as unrelated: kept up to TIME, a marker in it "
                        "not applied (repeatable)")
    p.add_argument("--cut-session", action="append", default=[], metavar="ID",
                   help="cut this session just before a marker in a message the person "
                        "typed (repeatable)")
    p.add_argument("--keep-notes", action="append", default=[], metavar="PATH",
                   help="settle this notes file as unrelated: its path, or its path under "
                        "its notes folder (repeatable)")
    p.add_argument("--notes-dir", action="append", default=[], metavar="DIR",
                   help="also freeze this notes folder outside the notes root, beside "
                        "config snapshot.notes_dirs (repeatable)")
    p.add_argument("--repo-dir", action="append", default=[], metavar="DIR",
                   help="also freeze this repo, cut to its last commit before TIME, "
                        "beside config snapshot.repo_dirs (repeatable)")
    p.add_argument("--like", metavar="NAME",
                   help="cut at the moment of the snapshot NAME with the parameters it "
                        "recorded, the options given here added")
    p.add_argument("--replace", action="store_true",
                   help="replace a snapshot of this name once the new one is cut whole")
    p = snapshot_verbs.add_parser(
        "check", help="check a finished seat run for leaks",
        description="Read a finished run of a seat on the memory snapshot NAME through "
                    "the live sessions, and flag what reached its agents from outside the "
                    "snapshot. Run it outside the seat. Writes nothing.")
    p.add_argument("name", metavar="NAME",
                   help="the snapshot the run used")
    p.add_argument("--session", action="append", required=True, metavar="ID",
                   help="the run's main session, first; again for each other session of "
                        "the run, such as a fork child (repeatable). Their subagents are "
                        "read too")
    p.add_argument("--prompt-file", metavar="FILE",
                   help="the test prompt's text: the run's own prompt, and flags text "
                        "carrying snapshot.flag_share or more of its word weight")
    p = snapshot_verbs.add_parser(
        "list", help="list the memory snapshots",
        description="List the memory snapshots: each one's moment, runs, transcript files "
                    "that no longer check out, and old-schema when this memory can't read "
                    "it. Writes nothing.")
    p = snapshot_verbs.add_parser(
        "probe", help="probe a sandboxed seat's OS sandbox",
        description="Inside a sandboxed seat: try the run's canary and a write and read "
                    "in the run's state/, and append the line to the run's "
                    "sandbox-signs.jsonl. Exits 0 only when the canary was refused and "
                    "the run written and read.")
    p = snapshot_verbs.add_parser(
        "show", help="show one memory snapshot",
        description="Show what the memory snapshot NAME holds and left out, and which of "
                    "its transcript files no longer check out. Writes nothing.")
    p.add_argument("name", metavar="NAME",
                   help="the snapshot's name")
    p = snapshot_verbs.add_parser(
        "remove", help="remove a memory snapshot",
        description="Remove the memory snapshot NAME's folder with its runs; the runs "
                    "ledger stays, so later snapshots still leave those runs out. Refused "
                    "while a run still holds its lock.")
    p.add_argument("name", metavar="NAME",
                   help="the snapshot's name")
    p.add_argument("--force", action="store_true",
                   help="remove it even while a run still holds its lock; Windows "
                        "doesn't allow that, and the remove is refused there")
    return parser


def _positive(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if n < 1:
        raise argparse.ArgumentTypeError(f"{n} is below 1")
    return n


def _not_blank(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError("it is blank")
    return text


def _sandbox_refusal(args) -> str | None:
    """In a sandboxed seat, every command but the probe probes first (`seat_refusal`)."""
    import os

    from . import snapshot_sandbox

    if not snapshot_sandbox.seat_sandboxed(os.environ):
        return None
    if args.verb == "snapshot" and args.snapshot_verb == "probe":
        return None
    return snapshot_sandbox.seat_refusal(os.environ)


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi memory") -> int:
    from moxi.config import ConfigError

    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    refused = _sandbox_refusal(args)
    if refused is not None:
        print(f"{prog} {args.verb}: {refused}", file=sys.stderr)
        return codes.REFUSED
    try:
        return _VERBS[args.verb](args, sys.stdout, prog)
    except ConfigError as exc:
        print(f"{prog} {args.verb}: {exc}", file=sys.stderr)
        return codes.USAGE


__all__ = ["WATCH", "READ", "parse_since", "read_line", "incomplete", "main"]
