"""`moxi services`: every daemon and timer on the machine, from the command line.

    moxi services list [--project KEY] [--kind daemon|timer|triggered] [--health] [--json]
    moxi services show ID [--json]
    moxi services add NAME [--timer (--every N | --at TIME[,TIME...] [--days mon,...])]
                           [--cwd DIR] [--health "CMD ARGS"] [--project KEY]
                           [--launches-session] [--doc TEXT] [--enable] -- ARGV...
    moxi services add NAME --unit REF (--enable | --disable)
                           [--timer [--every N | --at TIME[,TIME...] [--days mon,...]]]
                           [--health "CMD ARGS"] [--project KEY] [--launches-session]
                           [--doc TEXT]
    moxi services add NAME --unit REF.service --triggered [--project KEY] [--doc TEXT]
    moxi services remove ID
    moxi services start ID...
    moxi services stop|restart ID... [--force]
    moxi services enable ID... | enable ID --approved comms:<id> | enable ID --request RID
    moxi services disable ID...
    moxi services pause ID... [--for 1h | --keep "WHY"]
    moxi services resume ID... [--kept]
    moxi services approve|decline|revoke ID
    moxi services watch [ID...] [--every-s SECONDS] [--json]
    moxi services alerts [--dry-run] [--json]

`ID` is `<module>/<name>` for a module's daemon or timer, and `services/<name>` or a
bare `<name>` for one the user added or adopted. The read verbs (`list`, `show`,
`watch`) take `--json`.

`alerts` runs one pass of the alert timer by hand (`moxi_services.alerts`), under the
timer's lock: it tells the queue owner of the doctor rows and timer runs newly failing,
still failing a day on, or cleared, and prints the rows failing, what it told and each
alert key of the last day with its reader. `--dry-run` prints what would be told and
changes, sends and rings nothing; `--json` prints the result as JSON. Another pass
running prints "another pass is running" and exits 0.

A verb given several ids acts on each, prints its lines, and exits with the worst
code: 0 done; 1 an act or a write failed, or the state read after it does not match;
2 asked wrongly; 3 refused; 75 the store or the core lock stayed busy (try again). A
failure prints its lines and the command that fixes it to stderr.

`stop` and `restart` of slots' server (`slots/server`) end every session, open slot and
job in its slots, so before acting on any id they read through slots' API what is in use
there (`moxi_services.slotsuse`). With nothing in use they go ahead. Otherwise, or when
the slots can't be read, the operator's own run (`approvals.is_person()`, the test
`approve` asks under) is told what ends and asked `[y/N]` (the end of the input is a no),
and after a yes the slots are read again: the act goes ahead only when no more is in use
than was shown, else the new count is shown and asked again. Every other run is refused
(exit 3) with nothing stopped, and `--force` goes ahead without reading. With several
ids, the question or the refusal comes before any of them is acted on; `--force` changes
nothing for other rows.

`--triggered` adopts a systemd `.service` that another unit's run starts. It takes no
`--enable`, `--disable`, `--timer`, schedule, `--health` or `--launches-session`, and the
row is stored on. `enable` and
`disable` of that row are refused: turn off the unit whose run starts it. Off systemd it
is refused.

Turning a timer or a daemon on (`enable`, `add --enable`) needs the operator's approval of
exactly what it runs and when, unless the run is the operator's own: `moxi.terminal.
person()` says so only with terminals on standard input and output, no agent harness
above the run, and a process walk that places it with nothing of Moxi's above. That run's
turn-on acts at once and records an approval of the row as it then stands. Any other run's
turn-on goes through only on a standing approval of the row as it is now; without one it
records a request, prints the block and a two-word code with the ways to approve that
work here, and exits 3 (an `add` adds the row off first). Once the operator approved it,
the same command goes through. `enable` of a module's timer with no switch whose unit is
not written as declared is the write of that unit, by the same rule; its approval is used
by one write. `approve` and `decline` are for the operator alone, each
after a typed answer; from any other run they exit 3 with nothing asked or written.
`revoke` ends an approval or a waiting request and leaves the row as it is. `enable ID
--approved comms:<id>` takes one ID and reads that comms message as the approval: it
counts when comms verifies its author as the connector's identity, or as the operator with
comms' person mark, it was sent after the request, and its text says `approve` and the
request's code with no word of refusal. Where the launcher is installed, a refused
turn-on also asks the operator through it, and a plain yes there approves; `enable ID
--request RID` reads that request's answer and asks nothing. An approval ends when the
row changes, the
operator turns it off with `disable`, it is turned off outside `moxi services`, or it is
revoked, declined or removed. A `disable` from any other run is a pause: the row may be
turned on again on the same approval. `show` and `list --json` give each timer's and
daemon's approval state.

`pause` holds a timer's runs: its gate skips them while the pause stands, and nothing is
turned off, so what runs afterwards is what was on before. `--for` is how long, from `1m`
to `24h`, an hour when not given; `--keep "WHY"` has no end, and only `resume --kept` ends
it. Every id is checked first and none is paused when one is refused (exit 3). An agent
may pause a timer the operator approved, a module's timer with no switch, and one that is
off; one that is on and was never approved, or changed since, is refused, and so are the
approval watch, a daemon, a triggered row and a timer whose runs don't go through Moxi's
gate. The operator, at their own terminal, may pause any timer with the gate. Each caller
(its comms name or its harness session id) has its own entries, and the timer is paused
while anybody's stands: `pause` again moves the caller's own timed end, `resume` ends it,
`resume --kept` also ends every agent's kept pause, and the operator's `resume` ends them
all. A `resume` that ends nothing of the caller's while somebody else's pause stands names
it and exits 3. A pause that ran out, and an agent's kept pause, are told to the operator;
`start` and `restart` of a paused timer are refused. `pause` writes services' store and the
approval watch's unit when they aren't there yet. `pause`, `resume` and any changing verb
that finds a pause that ran out take the core lock, and may wait up to 30 s for it beside
an install.

`--health "CMD ARGS"` is split as this system splits a command line (POSIX shell words,
or the Windows rules `CommandLineToArgvW` follows), stored as a list and printed back.
`--at` and `--days` take comma-separated lists. `--at`'s times of day are in either clock
(`5:30 PM`, `17:30`) and in the machine's zone, which a schedule runs in.

A time shown to a person (a daemon's start, a timer's last run, a stop by hand, `watch`'s
lines) is in the core's time zone and clock settings (`moxi.times`); `--json` keeps UTC
ISO 8601. A schedule's times are shown in the clock setting, with `machine time` after
them when the zone setting is another zone than the machine's.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
import time
from collections.abc import Sequence

import moxi.exit as codes
from moxi import times

from . import acts, alerts, approvals, rows, slotsuse, state, store
from .errors import Refused, ServicesError, Usage
from .rows import ModuleRow, UserRow
from .verdict import View, last_run, views

#: How often `watch` reads the supervisor, by default, and how often it runs health
#: checks, in seconds.
WATCH_EVERY = 5.0
WATCH_HEALTH = 30.0
#: What `show` says of an adopted Windows timer: how it is judged, and what to do when it
#: is meant to keep running (a row adopted before Windows tasks could be daemons is one).
AS_TIMER_SHOW = ("judged as a timer, by its schedule and last run; a task meant to keep "
                 "running is adopted without --timer (remove it and add it again)")
#: What `stop` and `restart` ask before they end what runs in slots' server's slots, what
#: they say before asking again when more is in use than was shown, and the act's past.
ENDS_QUESTION = {"stop": "Stop it? [y/N] ", "restart": "Restart it? [y/N] "}
ENDS_CHANGED = "What is in use in the slots changed while the question stood:"
ENDS_PAST = {"stop": "stopped", "restart": "restarted"}
#: Exit codes from least to most severe, for a verb given several ids.
_SEVERITY = (codes.OK, codes.TEMPFAIL, codes.REFUSED, codes.USAGE, codes.ERROR)

_PARSERS: dict[str, argparse.ArgumentParser] = {}

# What `watch` waits and counts with; tests put their own in place.
_sleep = time.sleep
_clock = time.monotonic


def worst(codes_: Sequence[int]) -> int:
    """The most severe of several exit codes: a failure over a usage error over a
    refusal over a busy wait over done."""
    def rank(code: int) -> int:
        return _SEVERITY.index(code) if code in _SEVERITY else len(_SEVERITY)
    return max(codes_, key=rank, default=codes.OK)


# --- splitting a command line -----------------------------------------------------------

def split_command(text: str, *, is_windows: bool | None = None) -> list[str]:
    """Split `text` into an argument list as this system's command lines are split:
    `shlex.split` on POSIX, the rules of Windows' `CommandLineToArgvW` there. Raises
    `Usage` (exit 2) on an empty command or unbalanced quotes."""
    is_windows = sys.platform == "win32" if is_windows is None else is_windows
    if is_windows:
        argv = _split_windows(text)
    else:
        try:
            argv = shlex.split(text)
        except ValueError as exc:
            raise Usage(f"--health {text!r}: {exc}", None) from None
    if not argv or not argv[0]:
        raise Usage("--health is empty: give the command to run", None)
    return argv


def _split_windows(text: str) -> list[str]:
    """`CommandLineToArgvW`'s rules. The program name, first, ends at the next blank
    outside quotes and takes no escapes. After it: 2n backslashes and a quote are n
    backslashes and a quote that opens or closes a quoted part; 2n+1 backslashes and a
    quote are n backslashes and a literal quote; backslashes before anything else are
    themselves; inside a quoted part two quotes are one literal quote."""
    i, n = 0, len(text)
    argv: list[str] = []
    while i < n and text[i] in " \t":
        i += 1
    if i >= n:
        return argv
    # The program name.
    word = []
    if text[i] == '"':
        i += 1
        while i < n and text[i] != '"':
            word.append(text[i])
            i += 1
        i += 1
    while i < n and text[i] not in " \t":
        word.append(text[i])
        i += 1
    argv.append("".join(word))
    # The arguments.
    while True:
        while i < n and text[i] in " \t":
            i += 1
        if i >= n:
            return argv
        word, quoted = [], False
        while i < n and (quoted or text[i] not in " \t"):
            c = text[i]
            if c == "\\":
                j = i
                while j < n and text[j] == "\\":
                    j += 1
                count = j - i
                if j < n and text[j] == '"':
                    word.append("\\" * (count // 2))
                    if count % 2:
                        word.append('"')
                        i = j + 1
                    else:
                        i = j
                    continue
                word.append("\\" * count)
                i = j
                continue
            if c == '"':
                if quoted and i + 1 < n and text[i + 1] == '"':
                    word.append('"')
                    i += 2
                    continue
                quoted = not quoted
                i += 1
                continue
            word.append(c)
            i += 1
        argv.append("".join(word))


def _commas(text: str | None) -> list[str] | None:
    if text is None:
        return None
    return [part.strip() for part in text.split(",")]


# --- the parser -------------------------------------------------------------------------

def _parser(prog: str) -> argparse.ArgumentParser:
    """The parser, built once per `prog`."""
    if prog in _PARSERS:
        return _PARSERS[prog]
    parser = argparse.ArgumentParser(
        prog=prog, description="Every daemon and timer on the machine: list, show, add, "
                               "remove, note, start, stop, restart, enable, disable, "
                               "pause, resume, approve, decline, revoke and watch, and "
                               "the alert pass.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    def verb(name: str, help_text: str, *, reads: bool = False) -> argparse.ArgumentParser:
        p = verbs.add_parser(name, help=help_text, description=help_text[0].upper() + help_text[1:] + ".",
                             allow_abbrev=False)
        if reads:
            p.add_argument("--json", action="store_true", help="print JSON")
        return p

    p = verb("list", "list every row with its verdict", reads=True)
    p.add_argument("--project", metavar="KEY", help="only rows of this project")
    p.add_argument("--kind", choices=rows.KINDS,
                   help="only daemons, timers or triggered rows")
    p.add_argument("--health", action="store_true",
                   help="also run each running daemon's health check")

    p = verb("show", "show one row: its verdict, state, health, process and runs",
             reads=True)
    p.add_argument("id", metavar="ID")

    p = verb("add", "add a command as a service (after --), or adopt a unit with --unit")
    p.add_argument("name", metavar="NAME")
    p.add_argument("--unit", metavar="REF",
                   help="adopt this existing unit: a systemd user unit, a launchd label "
                        "or a Task Scheduler path")
    on = p.add_mutually_exclusive_group()
    on.add_argument("--enable", action="store_true",
                    help="turn it on (a new command starts off without it)")
    on.add_argument("--disable", action="store_true", help="turn it off")
    p.add_argument("--timer", action="store_true", help="a timer, not a daemon")
    p.add_argument("--triggered", action="store_true",
                   help="adopt a systemd service that runs when another unit's run ends; "
                        "stored on, with no --enable, --disable, --timer, schedule, "
                        "--health or --launches-session")
    schedule = p.add_mutually_exclusive_group()
    schedule.add_argument("--every", metavar="N",
                          help="run every N minutes (5m) or hours (2h); with --unit, the "
                               "schedule the unit already runs on, recorded for the "
                               "silence count and not written into the unit")
    schedule.add_argument("--at", metavar="TIME[,TIME...]",
                          help="run at these times of day, in the machine's zone (5:30 PM "
                               "or 17:30); with --unit, recorded as --every is")
    p.add_argument("--days", metavar="mon,...", help="only on these days (with --at)")
    p.add_argument("--cwd", metavar="DIR", help="the directory the command runs in")
    p.add_argument("--health", metavar='"CMD ARGS"',
                   help="a command whose exit 0 means the daemon is healthy")
    p.add_argument("--project", metavar="KEY", help="the project it belongs to")
    p.add_argument("--launches-session", action="store_true",
                   help="mark a timer that launches an agent session (it spends usage)")
    p.add_argument("--doc", default="", metavar="TEXT", help="one line saying what it is")

    p = verb("remove", "remove a row you added or adopted")
    p.add_argument("id", metavar="ID")

    p = verb("note", "put a pointer to a record of the operator's yes beside a row; it "
                     "approves nothing")
    p.add_argument("id", metavar="ID")
    p.add_argument("--approval", required=True, metavar="PTR",
                   help="where the operator's yes is recorded")

    for name, verb_help in (("approve", "approve a row to be turned on, at your own "
                                        "terminal: it shows the block and asks"),
                            ("decline", "decline a row's request to be turned on, at your "
                                        "own terminal"),
                            ("revoke", "end a row's approval or waiting request; the row "
                                       "stays on or off as it is")):
        p = verb(name, verb_help)
        p.add_argument("id", metavar="ID")

    for name, verb_help in (("start", "start a daemon, or run a timer now"),
                       ("stop", "stop a daemon until the next login or start, or end a "
                                "timer's run"),
                       ("restart", "stop, then start"),
                       ("enable", "turn rows on: a daemon running and starting at login, "
                                  "a timer's schedule armed"),
                       ("disable", "turn rows off")):
        p = verb(name, verb_help)
        p.add_argument("ids", nargs="+", metavar="ID")
        if name in ("stop", "restart"):
            p.add_argument("--force", action="store_true",
                           help="act on slots' server even when something is in its slots, "
                                "or they can't be read, without asking")
        if name == "enable":
            p.add_argument("--approved", metavar="comms:<id>",
                           help="the comms message that approves it (one ID only)")
            p.add_argument("--request", metavar="RID",
                           help="the launcher's request whose yes approves it (one ID "
                                "only; asks nothing)")

    p = verb("pause", "hold timers' runs for a while (--for, an hour by default) or until "
                      "ended (--keep); nothing is turned off")
    p.add_argument("ids", nargs="+", metavar="ID")
    held = p.add_mutually_exclusive_group()
    held.add_argument("--for", dest="for_text", metavar="LENGTH",
                      help="how long, from 1m to 24h (default 1h)")
    held.add_argument("--keep", metavar="WHY",
                      help="pause with no end, for this reason, until resume --kept")

    p = verb("resume", "end your own pause of timers; the operator's ends every pause")
    p.add_argument("ids", nargs="+", metavar="ID")
    p.add_argument("--kept", action="store_true",
                   help="also end every agent's kept pause (--keep)")

    p = verb("watch", "print a line whenever a row's verdict changes, until interrupted",
             reads=True)
    p.add_argument("ids", nargs="*", metavar="ID")
    p.add_argument("--every-s", type=float, default=WATCH_EVERY, metavar="SECONDS",
                   help=f"seconds between reads (default {WATCH_EVERY:g})")

    p = verb("alerts", "run one alert pass: tell the queue owner of failing doctor rows "
                       "and timer runs", reads=True)
    p.add_argument("--dry-run", action="store_true",
                   help="print what would be told; change, send and ring nothing")

    _PARSERS[prog] = parser
    return parser


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi services") -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command: list[str] | None = None
    if argv and argv[0] == "add" and "--" in argv:
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    try:
        args = _parser(prog).parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    args.command = command
    args.prog = prog
    changing = args.verb in CHANGING
    if changing:
        _around(before=True, ends_run_out=args.verb != "resume")
    try:
        return _VERBS[args.verb](args, sys.stdout)
    except ServicesError as exc:
        _refusal(f"{prog} {args.verb}", exc.reason, exc.fix)
        return exc.exit_code
    finally:
        if changing:
            _around(before=False)


#: The verbs that change something: each finishes what is left of a changed row, and
#: delivers what the operator is owed, before its own work and after it.
CHANGING = frozenset({"add", "approve", "decline", "disable", "enable", "note", "pause",
                      "remove", "restart", "resume", "revoke", "start", "stop"})


def _around(*, before: bool, ends_run_out: bool = True) -> None:
    """`watch.after_command`, its lines on standard error. Never fails the command."""
    from . import watch

    for line in watch.after_command(before=before, ends_run_out=ends_run_out):
        print(line, file=sys.stderr)


def _refusal(where: str, reason: str, fix: str | None) -> None:
    print(f"{where}: {reason}", file=sys.stderr)
    if fix and fix != reason:
        print(f"  fix: {fix}", file=sys.stderr)


# --- the acts ---------------------------------------------------------------------------

def _say(outcome: acts.Outcome, out) -> None:
    """An act's lines: on stdout when it was done, else on stderr with its fix.

    A fix that repeats a line already printed, as a core refusal's does, is left off:
    the person has the whole of it from the line."""
    stream = out if outcome.ok else sys.stderr
    for line in outcome.lines:
        print(line, file=stream)
    if not outcome.ok and outcome.fix and outcome.fix not in outcome.lines:
        print(f"  fix: {outcome.fix}", file=sys.stderr)


def _caller(message: str | None = None, request: str | None = None) -> approvals.Caller:
    """Who this command acts for, from one `moxi.terminal.person()` test: the person, or
    another run named as comms or the agent test names it."""
    if approvals.is_person():
        return approvals.PERSON
    name, kind = approvals.asker()
    return approvals.other(name, message, kind, request)


def _act(args, out) -> int:
    act = getattr(acts, args.verb)
    extra = {}
    if args.verb in ("enable", "disable"):
        message = None
        if getattr(args, "approved", None) is not None:
            if len(args.ids) != 1:
                raise Usage("--approved takes exactly one ID", None)
            message = approvals.message_id(args.approved)
            if message is None:
                raise Usage(f"--approved {args.approved!r}: give comms:<id>, the id of "
                            "the comms message that approves it", None)
        request = getattr(args, "request", None)
        if request is not None and len(args.ids) != 1:
            raise Usage("--request takes exactly one ID", None)
        extra["caller"] = _caller(message, request)
    if args.verb in ("stop", "restart") and not args.force:
        declined = _confirm_ends(args, out)
        if declined is not None:
            return declined
    found = []
    for ident in args.ids:
        outcome = act(ident, **extra)
        _say(outcome, out)
        found.append(outcome.code)
    return worst(found)


def _ends_slots(ids: Sequence[str]) -> bool:
    """Whether any of `ids` names slots' server. An id that doesn't resolve names none
    here; its own act says why."""
    for ident in ids:
        try:
            if slotsuse.ends_slots(acts.resolve(ident)):
                return True
        except ServicesError:
            continue
    return False


def _confirm_ends(args, out) -> int | None:
    """Before a `stop` or `restart` that names slots' server: None to go ahead, or the
    exit code of a no. It goes ahead when nothing is in use in the slots. Otherwise, and
    when they can't be read, the operator's own run is told what ends and asked, and
    after a yes the slots are read again under the page's rule (`slotsuse.refusal`):
    more in use than was shown, or a count shown that can no longer be read, is said and
    asked again. Any other run is `Refused` (exit 3), naming `--force`."""
    if not _ends_slots(args.ids):
        return None
    read = slotsuse.read_ends()
    count = slotsuse.in_use(read)
    if count == 0:
        return None
    verb, past = args.verb, ENDS_PAST[args.verb]
    if not approvals.is_person():
        ids = " ".join(args.ids)
        raise Refused(f"{slotsuse.SLOTS_SERVER}: {slotsuse.what_ends(read)} Nothing was "
                      f"{past}.",
                      f"`moxi services {verb} --force {ids}` {verb}s it anyway; the "
                      "operator's own terminal is asked first")
    ask = _asking(out)
    block = [slotsuse.what_ends(read)]
    while True:
        if not ask(block, ENDS_QUESTION[verb]):
            print(f"{slotsuse.SLOTS_SERVER}: nothing {past}", file=sys.stderr)
            return codes.REFUSED
        again = slotsuse.read_ends()
        now = slotsuse.in_use(again)
        if slotsuse.refusal(now, ends=count, ends_unread=count is None) is None:
            return None
        read, count = again, now
        block = [ENDS_CHANGED, slotsuse.what_ends(read)]


def _asking(out):
    """The question `approve` and `decline` put: the block, then a y/N question read
    from standard input. The end of the input is a no."""
    def ask(block: Sequence[str], question: str) -> bool:
        for line in block:
            print(line, file=out)
        print(question, end="", file=out)
        out.flush()
        answer = sys.stdin.readline()
        if not answer:
            print(file=out)
            return False
        return answer.strip().casefold() in ("y", "yes")
    return ask


def _approve(args, out) -> int:
    if not approvals.is_person():
        raise Refused(acts.PERSON_ONLY.format(verb=args.verb), None)
    outcome = getattr(acts, args.verb)(args.id, caller=approvals.PERSON,
                                       ask=_asking(out))
    _say(outcome, out)
    return outcome.code


def _pause(args, out) -> int:
    if args.keep is not None and not args.keep.strip():
        raise Usage("--keep needs the reason the timers stay paused", None)
    for_s = None if args.for_text is None else acts.pause_seconds(args.for_text)
    found = []
    for outcome in acts.pause(args.ids, for_s=for_s, keep=args.keep):
        _say(outcome, out)
        found.append(outcome.code)
    return worst(found)


def _resume(args, out) -> int:
    found = []
    for outcome in acts.resume(args.ids, kept=args.kept):
        _say(outcome, out)
        found.append(outcome.code)
    return worst(found)


def _revoke(args, out) -> int:
    outcome = acts.revoke(args.id)
    _say(outcome, out)
    return outcome.code


def _remove(args, out) -> int:
    outcome = acts.remove(args.id, caller=_caller())
    _say(outcome, out)
    return outcome.code


def _note(args, out) -> int:
    caller = _caller()
    outcome = acts.note(args.id, args.approval, by=caller.name or approvals.BY_PERSON)
    _say(outcome, out)
    return outcome.code


def _notes() -> dict[str, store.Note]:
    try:
        return {n.row: n for n in store.read_ledger().notes}
    except ServicesError:
        return {}


def _note_json(note: store.Note | None) -> dict | None:
    if note is None:
        return None
    return {"pointer": note.pointer, "by": note.noted_by, "noted": note.noted,
            "approves": False}


def _refuse_triggered(args) -> None:
    """`--triggered` adopts a unit and takes no switch, timer, schedule, health check or
    `--launches-session`."""
    if args.unit is None:
        raise Usage("--triggered adopts a unit; give --unit REF.service", None)
    if args.timer:
        raise Usage("--triggered takes no --timer", None)
    if args.enable or args.disable:
        raise Usage("--triggered takes neither --enable nor --disable", None)
    if args.every or args.at or args.days:
        raise Usage("--triggered takes no schedule", None)
    if args.health is not None:
        raise Usage("--triggered takes no --health: a health check runs only on a running daemon", None)
    if args.launches_session:
        raise Usage("--triggered takes no --launches-session: only a timer's run asks before it spends usage", None)


def _add(args, out) -> int:
    if args.triggered:
        _refuse_triggered(args)
    caller = _caller() if args.enable else approvals.other()
    health = split_command(args.health) if args.health is not None else None
    if args.unit is not None:
        given = ["--cwd"] if args.cwd is not None else []
        if args.command is not None:
            given.append("-- ARGV")
        if given:
            raise Usage(f"{', '.join(given)} {'is' if len(given) == 1 else 'are'} for a "
                        "command services writes, not an adopted unit, which keeps its own",
                        None)
        enable = True if args.enable else False if args.disable else None
        if args.triggered:
            outcome = acts.add_adopted(args.name, args.unit, enable=None, triggered=True,
                                       project=args.project, doc=args.doc)
        else:
            outcome = acts.add_adopted(args.name, args.unit, enable=enable,
                                       is_timer=args.timer, every=args.every,
                                       at=_commas(args.at), days=_commas(args.days),
                                       health=health, project=args.project,
                                       launches_session=args.launches_session,
                                       doc=args.doc, caller=caller)
    else:
        if not args.command:
            raise Usage("give the command to run after --, or --unit REF to adopt a unit",
                        f"moxi services add {args.name} -- /path/to/program ARGS")
        if not args.timer and (args.every or args.at or args.days):
            raise Usage("--every, --at and --days are for a timer; add --timer", None)
        cwd = None
        if args.cwd is not None:
            if not args.cwd:
                raise Usage("--cwd is empty; name a directory", None)
            cwd = os.path.abspath(os.path.expanduser(args.cwd))
        outcome = acts.add_written(args.name, args.command, is_timer=args.timer,
                                   every=args.every, at=_commas(args.at),
                                   days=_commas(args.days), cwd=cwd, health=health,
                                   project=args.project,
                                   launches_session=args.launches_session, doc=args.doc,
                                   enable=args.enable, caller=caller)
    _say(outcome, out)
    if outcome.ok and health is not None:
        print(f"health check: {json.dumps(health)}", file=out)
    return outcome.code


# --- the reads --------------------------------------------------------------------------

def _all_rows(project: str | None = None, kind: str | None = None, *,
              noted: dict[str, str] | None = None) -> list:
    """Every row: the user's rows (but one hidden by a services unit's name), then every
    installed module's daemons and timers.
    A module whose run-time declarations failed is said on stderr. With `noted` (the
    problems said before, by module, kept up to date here), a problem is said only when
    it is new or has changed."""
    own = rows.own_units()
    user = [r for r in store.read_rows() if r.name not in own]
    found: list = list(user)
    if project is None:
        modules, problems = rows.module_rows()
        for module, reason in problems:
            if noted is None or noted.get(module) != reason:
                print(f"note: {reason}; {module}'s static daemons and timers are listed",
                      file=sys.stderr)
        if noted is not None:
            noted.clear()
            noted.update(problems)
        found += modules
    else:
        wanted = project.casefold()
        found = [r for r in found if r.project is not None
                 and r.project.casefold() == wanted]
    if kind is not None:
        found = [r for r in found if r.kind == kind]
    return found


def _iso(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))  # noqa: MX7 -- --json's UTC stamp


def _switch(row) -> str | None:
    """The settings key that is the row's on/off, or None for the store's flag."""
    if isinstance(row, ModuleRow):
        return row.switch
    if state.is_wrapped(row):
        return state.key(row.name)
    return None


def _flag_text(view: View) -> str:
    row, flag = view.row, view.flag
    word = "unknown" if flag is None else "on" if flag else "off"
    if isinstance(row, ModuleRow) and row.switch is None:
        return "on (no switch)"
    key = _switch(row)
    return f"{key} {word}" if key else word


def _when_text(view: View) -> str:
    st = view.st
    if st is None:
        return ""
    if view.row.kind in ("daemon", "triggered"):
        return f"since {times.moment(st.since)}" if st.state == "active" and st.since \
            else ""
    last = last_run(st)
    if last is None:
        return "no run yet"
    return f"last run {last.text}" + (f" at {times.moment(last.at)}" if last.at else "")


def _approval_states(seen: Sequence[View]) -> dict[str, approvals.State | None]:
    """Each row's approval state, by id, worked out from one read of the ledger; a row's
    digest is read only where a standing approval or a decline needs it. Never writes."""
    try:
        ledger = store.read_ledger()
    except ServicesError:
        ledger = store.Ledger()
    out = {}
    for view in seen:
        row = view.row

        def digest(row=row) -> approvals.Digest:
            return approvals.read_digest(row)
        out[row.id] = approvals.state_of(row, ledger, flag=view.flag, st=view.st,
                                         digest=digest)
    return out


def _view_json(view: View, approval: approvals.State | None = None, *,
               with_approval: bool = False) -> dict:
    row, st = view.row, view.st
    last = last_run(st)
    found = {
        "id": row.id, "module": row.module, "name": row.name, "form": row.form,
        "kind": row.kind,
        "project": row.project if isinstance(row, UserRow) else None,
        "launches_session": bool(isinstance(row, UserRow) and row.launches_session),
        "flag": view.flag, "switch": _switch(row),
        "verdict": view.verdict.as_dict(),
        "state": None if st is None else st.state,
        "enabled": None if st is None else st.enabled,
        "pid": None if st is None else st.pid,
        "since": None if st is None else _iso(st.since),
        "last_run": None if last is None else {"failed": last.failed, "text": last.text,
                                               "at": last.at},
        "health": (None if view.health is None
                   else {"state": view.health[0], "detail": view.health[1]}),
    }
    if with_approval:
        found["approval"] = approvals.state_json(approval)
    return found


def _list(args, out) -> int:
    found = _all_rows(args.project, args.kind)
    seen = views(found, check_health=args.health)
    if args.json:
        states = _approval_states(seen)
        notes = _notes()
        found = []
        for v in seen:
            one = _view_json(v, states[v.row.id], with_approval=True)
            one["note"] = _note_json(notes.get(v.row.id))
            found.append(one)
        print(json.dumps(found, indent=2), file=out)
        return codes.OK
    if not seen:
        print("no services" + (f" of project {args.project}" if args.project else "")
              + "; `moxi services add NAME -- ARGV...` adds one", file=out)
        return codes.OK
    groups: dict[str, list[View]] = {}
    none: list[View] = []
    for view in seen:
        project = view.row.project if isinstance(view.row, UserRow) else None
        if project is None:
            none.append(view)
        else:
            groups.setdefault(project, []).append(view)
    ordered = [(key, groups[key]) for key in sorted(groups, key=lambda k: (k.casefold(), k))]
    if none:
        ordered.append((None, none))
    table = []
    for _key, group in ordered:
        for view in group:
            health = ""
            if args.health:
                health = "-" if view.health is None else f"health {view.health[0]}"
            table.append((view, [view.row.id, view.row.kind, view.verdict.state,
                                 view.verdict.reason, health, _flag_text(view),
                                 _when_text(view)]))
    widths = [max(len(cells[i]) for _v, cells in table) for i in range(7)]
    marked = False
    i = 0
    for key, group in ordered:
        if groups:
            print(f"{key}" if key is not None else "no project", file=out)
        for view in group:
            cells = table[i][1]
            i += 1
            text = "  ".join(c.ljust(widths[n]) for n, c in enumerate(cells) if widths[n])
            mark = isinstance(view.row, UserRow) and view.row.launches_session
            marked = marked or mark
            print(("  " if groups else "") + text.rstrip() + ("  *" if mark else ""),
                  file=out)
    if marked:
        print("* launches an agent session, so its runs spend usage", file=out)
    return codes.OK


def _process(pid: int | None) -> dict | None:
    """A running daemon's process: uptime, resident memory and CPU seconds, or None."""
    if not pid:
        return None
    try:
        import psutil

        proc = psutil.Process(pid)
        with proc.oneshot():
            started = proc.create_time()
            rss = proc.memory_info().rss
            cpu = proc.cpu_times()
        return {"pid": pid, "uptime_s": round(max(0.0, time.time() - started), 1),
                "rss_bytes": int(rss), "cpu_s": round(cpu.user + cpu.system, 2)}
    except Exception:  # noqa: BLE001 - a process gone or unreadable shows nothing
        return None


def _duration(seconds: float) -> str:
    seconds = int(seconds)
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _show(args, out) -> int:
    row = acts.resolve(args.id)
    view = views([row], check_health=True)[0]
    st = view.st
    process = _process(st.pid) if (row.kind == "daemon" and st is not None
                                   and st.state == "active") else None
    runs = state.last_runs(row, 5) if row.kind == "timer" else []
    approval = _approval_states([view])[row.id]
    if args.json:
        found = _view_json(view, approval, with_approval=True)
        found["row"] = row.as_dict()
        found["detail"] = None if st is None else st.detail
        found["log"] = None if st is None else st.log
        found["wrapped"] = (None if st is None or st.wrapped is None else
                            {"module": st.wrapped.module, "key": st.wrapped.key,
                             "name": st.wrapped.name})
        found["process"] = process
        found["runs"] = list(runs)
        found["note"] = _note_json(_notes().get(row.id))
        print(json.dumps(found, indent=2), file=out)
        return codes.OK
    lines = [row.id]

    def put(label: str, value) -> None:
        if value not in (None, "", ()):
            lines.append(f"  {label:<16} {value}")

    verdict = view.verdict
    put("verdict", f"{verdict.state}: {verdict.reason}")
    put("fix", verdict.fix)
    put("kind", f"{row.form} {row.kind}")
    if st is not None:
        enabled = {True: "yes", False: "no", None: "unknown"}[st.enabled]
        if row.kind == "timer":
            what = "schedule armed"
        elif row.kind == "triggered":
            # A static instance says neither enabled nor disabled. The row's own on/off
            # is the next line.
            what = None
        else:
            what = "starts at login"
        put("state", f"{st.state}" + (f" ({st.detail})" if st.detail else ""))
        if what is not None:
            put(what, enabled)
    put("on/off", _flag_text(view))
    if isinstance(row, UserRow):
        put("command", shlex.join(row.argv) if row.argv else None)
        put("unit", row.unit)
        put("cwd", row.cwd)
        put("schedule", rows.schedule_text(row))
        put("health", shlex.join(row.health) if row.health else None)
        put("project", row.project)
        put("doc", row.doc)
        if row.launches_session:
            put("note", "launches an agent session, so its runs spend usage")
        if (row.form == "adopted" and row.kind == "timer" and st is not None
                and st.backend == "schtasks"):
            put("note", AS_TIMER_SHOW)
        if row.stopped:
            put("stopped", f"by hand at {times.moment(row.stopped)}")
        put("added", f"{times.moment(row.created)} on {row.platform}")
    else:
        put("switch", row.switch)
        put("doc", row.doc)
    if view.health is not None:
        put("checked", f"{view.health[0]}: {view.health[1]}")
    if process is not None:
        put("process", f"pid {process['pid']}, up {_duration(process['uptime_s'])}, "
                       f"{process['rss_bytes'] / 1048576:.1f} MiB resident, "
                       f"{process['cpu_s']:g} s of CPU")
    elif st is not None and st.pid:
        put("pid", st.pid)
    if row.kind == "timer":
        if runs:
            lines.append("  runs")
            for run in runs:
                ran = times.moment(run["at"]) if run.get("at") else "?"
                lines.append(f"    {ran}  {run.get('result', '?')}  "
                             f"exit {run.get('exit')}  {run.get('seconds', '?')} s")
        else:
            last = last_run(st)
            put("last run", "none recorded" if last is None else
                f"{last.text}" + (f" at {times.moment(last.at)}" if last.at else ""))
    if st is not None:
        put("log", st.log)
    shown = approvals.state_lines(approval)
    if shown:
        put("approval", shown[0])
        lines += [f"  {'':<16} {line}" for line in shown[1:]]
    note = _notes().get(row.id)
    if note is not None:
        put("note", f"{note.pointer}, put there by {approvals.escape(note.noted_by)} at "
                    f"{times.moment(note.noted)}; it approves nothing")
    print("\n".join(lines), file=out)
    return codes.OK


# --- watch ------------------------------------------------------------------------------

def _watch_rows(idents: Sequence[str], noted: dict[str, str]) -> tuple[list, list[str]]:
    """The rows to watch this round, and the ids asked for that are gone. A module's
    problem with its declarations is said once, and again only when it changes."""
    if not idents:
        return _all_rows(noted=noted), []
    found, gone = [], []
    for ident in idents:
        try:
            found.append(acts.resolve(ident))
        except ServicesError as exc:
            if exc.exit_code != codes.REFUSED:
                raise
            gone.append(acts._ident(ident))
    return found, gone


def _watch(args, out) -> int:
    if args.every_s <= 0:
        raise Usage("--every-s takes a number of seconds above 0", None)
    for ident in args.ids:
        acts.resolve(ident)  # an unknown id is refused before the first read
    seen: dict[str, tuple[str, str]] = {}
    checked: dict[str, tuple[str, str]] = {}
    last_health: float | None = None
    noted: dict[str, str] = {}
    try:
        while True:
            try:
                found, gone = _watch_rows(args.ids, noted)
                now = _clock()
                fresh = last_health is None or now - last_health >= WATCH_HEALTH
                current = views(found, check_health=fresh, known_health=None if fresh
                                else checked)
                if fresh:
                    checked = {v.row.id: v.health for v in current if v.health is not None}
                    last_health = now
                for view in current:
                    key = (view.verdict.state, view.verdict.reason)
                    if seen.get(view.row.id) != key:
                        seen[view.row.id] = key
                        _watch_line(out, as_json=args.json, ident=view.row.id, view=view)
                here = {v.row.id for v in current}
                for ident in [i for i in seen if i not in here] + gone:
                    if ident in seen:
                        del seen[ident]
                        _watch_line(out, as_json=args.json, ident=ident, view=None)
            except ServicesError as exc:
                print(f"{times.clock(time.time(), show_seconds=True)} {exc.reason}",
                      file=sys.stderr)
            out.flush()
            _sleep(args.every_s)
    except KeyboardInterrupt:
        return codes.OK


def _watch_line(out, *, as_json: bool, ident: str, view: View | None) -> None:
    if as_json:
        found = {"at": _iso(time.time()), "id": ident}
        if view is None:
            found["gone"] = True
        else:
            found.update(_view_json(view))
        print(json.dumps(found), file=out)
        return
    stamp = times.clock(time.time(), show_seconds=True)
    if view is None:
        print(f"{stamp}  {ident}  gone", file=out)
        return
    verdict = view.verdict
    fix = f"  (fix: {verdict.fix})" if verdict.fix and verdict.state in ("warn", "fail") \
        else ""
    print(f"{stamp}  {ident}  {verdict.state}  {verdict.reason}{fix}", file=out)


def _alerts(args, out) -> int:
    return alerts.run_and_print(dry_run=args.dry_run, json_out=args.json,
                                prog=f"{args.prog} alerts", out=out)


_VERBS = {"list": _list, "show": _show, "add": _add, "remove": _remove, "note": _note,
          "start": _act, "stop": _act, "restart": _act, "enable": _act, "disable": _act,
          "approve": _approve, "decline": _approve, "revoke": _revoke,
          "pause": _pause, "resume": _resume,
          "watch": _watch, "alerts": _alerts}


__all__ = ["WATCH_EVERY", "WATCH_HEALTH", "main", "worst", "split_command"]
