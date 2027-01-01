"""`moxi cloud`: a Claude Code cloud session set up with Moxi and the project's data.

    moxi cloud script [--env]
    moxi cloud setup
    moxi cloud past-sessions [ID...] [--all] [--json]
    moxi cloud start [KEY] [--task TEXT] [--open | --cli]
    moxi cloud triggers check [--all]

`script` prints the setup script for a cloud environment's Setup script box, the same
for every project (`moxi_cloud.script`); `--env` prints the `NAME=value` lines for its
Environment variables box instead. A refusal prints its line on stderr, nothing on
stdout, and exits 1. With `session_guards.enabled` on, stderr also says what the script
carries into the session and who can read it; stdout holds the script alone.

`setup` runs inside a cloud session (`moxi_cloud.setup`): one line per piece, then exit
0 whatever it skipped; outside a session it refuses and exits 1. It runs only in a cloud
session's VM, so on Windows, macOS and your own Linux machine it refuses.

`past-sessions` runs inside a cloud session (`moxi_cloud.past_sessions`): with no ID it
brings its own clone of the project's sessions repo to the newest state and lists the
project's sessions within the limit, newest first, the last line saying how many; with
IDs (each an id or a start of one that fits only one) it pulls those whole, in parts,
each part's line as it is done, and prints `moxi sessions read <id>` for each, and with
`--all` it pulls every listed one; with `--json` the same as data. It exits 0; 1 when it refuses, outside a cloud session too;
3 when the remote refuses git, after the two lines that say to attach the repo; and 75
while another run holds its lock.

`start` runs on your machine and is a front on `api.start` (`moxi_cloud.start`): it
prints each line of the start's steps, then the session link, and exits 0; with
`--open` it also opens the link in the default browser. A refusal prints its line on
stderr and exits 1.

`start --cli --task TEXT` runs `claude --cloud TEXT` in the project's root instead,
after the steps' lines and the two lines on what `--cli` costs. Without `--task`, with
`--open`, or with no `claude` on `PATH` it refuses before anything runs. When a terminal
is on stdin and on stdout (`own_terminal`) and the core's agent test finds no agent
session the run was started in, `claude` gets that terminal, as by hand, unbounded, and
the exit code is its own. The agent test is a fence, not proof: it knows only the agents
the core names. In every other case `api.start(how="cli")` runs `claude` on a private
terminal; `start` prints its lines, `claude`'s output and the session link, and exits
with the result's code.

`triggers check` joins the trigger ledger with the gate's admissions and prints each line
it hasn't shown before, telling each through comms where it can
(`moxi_cloud.trigger_check`). Its not-fed lines name each list page that did not feed the
ledger and when no page fed it within `triggers_check.fresh_s`; `--all` prints every line
again. It exits 0; 1 when cloud's settings don't read; and 75, try again later, while
another check holds the lock.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

PROG = "moxi cloud"


def _write(text: str) -> None:
    """Write `text` to stdout as UTF-8 bytes with its `\\n` line ends as they are, on
    every system."""
    out = getattr(sys.stdout, "buffer", None)
    if out is None:
        sys.stdout.write(text)
        sys.stdout.flush()
        return
    sys.stdout.flush()
    out.write(text.encode("utf-8"))
    out.flush()


def _refuse(verb: str, line: str) -> int:
    print(f"{PROG} {verb}: {line}", file=sys.stderr)
    return 1


def _script(args) -> int:
    from moxi.config import ConfigError

    from . import script, settings

    if args.env:
        try:
            cloud = settings.read()
        except ConfigError as exc:
            return _refuse("script", str(exc))
        _write("".join(f"{line}\n" for line in script.env_lines(cloud)))
        return 0
    made = script.make()
    if made.text is None:
        return _refuse("script", made.refused or "refused")
    for line in made.told:
        print(line, file=sys.stderr)
    _write(made.text)
    return 0


def _setup(args) -> int:
    from . import setup

    return setup.run(say=lambda line: print(line, flush=True),
                     say_err=lambda line: print(line, file=sys.stderr),
                     no_own_notes=getattr(args, "no_own_notes", False))


def _past_sessions(args) -> int:
    import json as _json

    from . import past_sessions

    if args.ids and args.all:
        return _refuse("past-sessions", "give session ids or --all, not both")
    try:
        if args.ids or args.all:
            say = None if args.json else (lambda line: print(line, flush=True))
            done = past_sessions.pull(args.ids, every=args.all, say=say)
        else:
            found = past_sessions.list_sessions()
    except past_sessions.Refused as exc:
        text = str(exc)
        if exc.code == past_sessions.REFUSED_EXIT:
            for line in text.splitlines():
                print(line, flush=True)
            return exc.code
        print(f"{PROG} past-sessions: {text}", file=sys.stderr)
        return exc.code
    # A key another took the place of in the project's row is said once, on stderr.
    replaced = (done.found if args.ids or args.all else found).replaced
    if replaced:
        print(f"{PROG} past-sessions: {replaced}", file=sys.stderr, flush=True)
    if args.ids or args.all:
        if args.json:
            _write(_json.dumps(past_sessions.pull_json(done), indent=1) + "\n")
            return 0
        for line in past_sessions.pull_lines(done):
            print(line, flush=True)
        return 0
    if args.json:
        _write(_json.dumps(past_sessions.as_json(found), indent=1) + "\n")
        return 0
    for line in past_sessions.list_lines(found):
        print(line, flush=True)
    return 0


def _notes(args) -> int:
    from . import notesverb

    return notesverb.run(args, say=lambda line: print(line, flush=True))


def _watch(args) -> int:
    import json as _json
    import os

    from . import session, watch

    if getattr(args, "json", False):
        print(_json.dumps(watch.read_state()))
        return 0
    if args.stop:
        return 0 if watch.stop_watcher() else 1
    if args.once:
        if os.environ.get("CLAUDE_CODE_REMOTE") != "true":
            print("moxi cloud watch: runs only inside a Claude Code cloud session", file=sys.stderr)
            return 1
        if watch.run_once():
            return 0
        print("moxi cloud watch: the notes watcher is already running", file=sys.stderr)
        return 1
    if getattr(args, "watch_loop", False):
        return watch.run_loop(starter=getattr(args, "starter", "script"))
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        print("moxi cloud watch: runs only inside a Claude Code cloud session", file=sys.stderr)
        return 1
    if watch.watcher_running():
        print("notes watcher: already running")
        return 0
    watch.start_background(starter="watch")
    print("notes watcher: started")
    return 0


def own_terminal() -> bool:
    """True when `claude` may have the person's own terminal: a terminal is on stdin and
    on stdout, and the core's agent test finds no agent session this run was started in.
    The stdout test is the core's keyboard test asked of stdout: `isatty()` on Linux and
    macOS, and on Windows a console handle (`GetConsoleMode` succeeds on it), since
    `isatty()` there is true for `NUL` too."""
    from moxi import terminal

    if not (terminal.keyboard() and terminal.keyboard(sys.stdout)):
        return False
    return terminal.agent() is None


def _run_here(argv: list[str], cwd: str) -> int:
    """Run `argv` in `cwd` on this process's terminal, as a plain child has it, and give
    its exit code. A Ctrl-C reaches it, and it decides what to do with one."""
    from moxi import proc

    child = proc.spawn(argv, lifeline="watch", cwd=cwd)
    while True:
        try:
            return child.wait()
        except KeyboardInterrupt:
            continue


def _start(args) -> int:
    import os

    from . import api
    from .start import NO_TASK

    if args.cli and args.open:
        return _refuse("start", "--cli and --open don't go together: --cli starts the "
                                "session with claude --cloud, and --open opens a link")
    if args.cli and not args.task:
        return _refuse("start", NO_TASK)
    picks = []
    for item in getattr(args, "notes", None) or []:
        picks += [p.strip() for p in item.split(",") if p.strip()]
    where = {"key": args.key} if args.key is not None else {"root": os.getcwd()}
    shown = []
    if args.cli and own_terminal():
        from . import start

        def run_here(lines, argv, cwd):
            for line in lines:
                print(line.text, flush=True)
            shown.append(True)
            return _run_here(argv, cwd)

        found = start.start(**where, task=args.task, how=api.CLI, own_terminal=run_here,
                            notes=tuple(picks), own_notes=not args.no_own_notes)
    else:
        found = api.start(**where, task=args.task, how=api.CLI if args.cli else api.LINK,
                          notes=tuple(picks), own_notes=not args.no_own_notes)
    if not shown:
        for line in found.lines:
            print(line.text, flush=True)
    if found.refused is not None:
        return _refuse("start", found.refused)
    for line in found.output:
        print(line, flush=True)
    if found.session:
        print(found.session, flush=True)
    if found.link:
        print(found.link, flush=True)
        if args.open:
            import webbrowser

            try:
                opened = webbrowser.open(found.link)
            except webbrowser.Error as exc:
                opened, why = False, str(exc)
            else:
                why = "no browser answered"
            if not opened:
                print(f"open: the link didn't open ({why}); open it by hand", flush=True)
    return found.code


def _triggers(args) -> int:
    from moxi import files
    from moxi.config import ConfigError

    from . import trigger_check

    try:
        trigger_check.run(show_all=args.all, say=lambda line: print(line, flush=True))
    except ConfigError as exc:
        return _refuse("triggers check", str(exc))
    except files.LockTimeout as exc:
        _refuse("triggers check", f"another check is running: {exc}")
        return exc.exit_code
    return 0


def main(argv: Sequence[str] | None = None, *, prog: str = PROG) -> int:
    parser = argparse.ArgumentParser(
        prog=prog, description="Set up a Claude Code cloud session with your chosen Moxi "
                               "modules and the project's data.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    p = verbs.add_parser(
        "script", help="print the setup script for a cloud environment",
        description="Print the setup script for a cloud environment's Setup script box, "
                    "the same for every project. It writes nothing. Each print carries "
                    "its own made time, so pasting a newly printed script rebuilds the "
                    "environment's cache.")
    p.add_argument("--env", action="store_true",
                   help="print the NAME=value lines for the environment's Environment "
                        "variables box instead (anyone who uses the environment can "
                        "read them: no secrets)")
    p.set_defaults(run=_script)
    p = verbs.add_parser(
        "setup", help="set up this cloud session (run inside the session)",
        description="Inside a Claude Code cloud session: take the setup script's block "
                    "out of CLAUDE.md, find the attached clones, work out and record the "
                    "session's project, name the repos still to attach, place loadout and "
                    "name the files to read, and hand the project's export to memory. "
                    "Safe to run again after attaching a repo; exits 0 whatever it "
                    "skipped. Outside a cloud session it refuses.")
    p.add_argument("--no-own-notes", action="store_true",
                   help="leave this project's own notes out (the launch choice)")
    p.set_defaults(run=_setup)
    p = verbs.add_parser(
        "past-sessions", help="list and pull this project's past sessions (run inside the "
                              "session)",
        description="Inside a Claude Code cloud session: list this project's past "
                    "sessions from the repo its repos row names in sessions_repo: the "
                    "newest of those started in one of its sessions_folders, at most "
                    "sessions_most sessions (default 1000), newest first; with IDs, pull "
                    "those sessions whole, "
                    "with their subagents and tool results, so moxi sessions read opens "
                    "them; with --all, every listed one. The command works in a clone of its "
                    "own in cloud's state folder, never in one made by anyone else. When "
                    "git is refused, attach the repo, without cloning it, and run the "
                    "command again.")
    p.add_argument("ids", nargs="*", metavar="ID",
                   help="a session to pull: its id, or a start of it that fits only one")
    p.add_argument("--all", action="store_true", help="pull every listed session")
    p.add_argument("--json", action="store_true", help="print what was done as JSON")
    p.set_defaults(run=_past_sessions)
    p = verbs.add_parser("notes", help="pull a notes export into this session")
    p.add_argument("names", nargs="*", metavar="EXPORT")
    p.add_argument("--json", action="store_true")
    p.set_defaults(run=_notes)
    p = verbs.add_parser("watch", help="watch notes clones and push what is written")
    p.add_argument("--once", action="store_true")
    p.add_argument("--stop", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--run", dest="watch_loop", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--starter", default="script", help=argparse.SUPPRESS)
    p.set_defaults(run=_watch)
    from .start import REMOTE_FORMS

    p = verbs.add_parser(
        "start", help="get a project's data ready and start its session",
        description="Get a project's data ready on this machine, then print the link that "
                    "starts its cloud session with the project's repo and its data repos "
                    "cloned: the loadout folder checked current on GitHub, memory's export "
                    "made, and the notes line. With --cli, run claude --cloud with the "
                    "task instead. It pushes nothing of yours.",
        epilog=f"The project's origin remote must name a GitHub repo: {REMOTE_FORMS}. "
               "With --cli, claude gets your own terminal only when a terminal is on "
               "stdin and stdout and the core's agent test finds no agent session this "
               "run was started in; that test is a fence, not proof, since it knows only "
               "the agents the core names. Anywhere else claude runs on a private "
               "terminal, bounded by cloud's cli_wait_s, and the run ends at Claude "
               "Code's folder trust question, which is yours to answer.")
    p.add_argument("key", metavar="KEY", nargs="?",
                   help="a projects key (needs projects); default: the git checkout "
                        "this folder is in")
    p.add_argument("--task", metavar="TEXT", help="the session's first message")
    p.add_argument("--open", action="store_true",
                   help="open the link in the default browser as well")
    p.add_argument("--cli", action="store_true",
                   help="start the session with claude --cloud TEXT instead of a link "
                        "(needs --task); the session attaches each data repo itself, "
                        "each attach waiting on a person's approval, and runs in your "
                        "default cloud environment")
    p.add_argument("--notes", action="append", default=[], metavar="EXPORT",
                   help="a notes export to give the session (repeatable, or a comma list)")
    p.add_argument("--no-own-notes", action="store_true",
                   help="leave this project's own notes out")
    p.set_defaults(run=_start)
    p = verbs.add_parser("triggers", help="check the cloud triggers the ledger has seen",
                         description="The cloud triggers the trigger ledger has seen.")
    triggers_verbs = p.add_subparsers(dest="triggers_verb", metavar="VERB", required=True)
    p = triggers_verbs.add_parser(
        "check", help="tell each build no admission covers, and the rest, once",
        description="Join the trigger ledger with the trigger gate's admissions by brief "
                    "hash and show each line not shown before: a build no admission "
                    "covers, a trigger that says it is not a build, each admitted build "
                    "(to its round's lead), the refusals per session since the last "
                    "check, each RemoteTrigger list page that did not feed the ledger, "
                    "and when no page fed it within triggers_check.fresh_s. List returns "
                    "only the newest page; a page feeds the ledger when its oldest "
                    "trigger was on an earlier newest-first page, or when it is the "
                    "whole list. With comms each line goes through comms' teller to "
                    "triggers_check.tell; without it, or with no one to tell, it is "
                    "printed only.")
    p.add_argument("--all", action="store_true",
                   help="print every line again, shown before or not")
    p.set_defaults(run=_triggers)
    args = parser.parse_args(argv)
    if args.verb is None:
        parser.print_help()
        return 2
    return args.run(args)


__all__ = ["main", "own_terminal"]
