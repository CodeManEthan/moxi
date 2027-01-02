"""`moxi launcher`: launch a session, act on the sessions it launched, and read what was
launched.

    moxi launcher run [--seat NAME | --project-preset NAME] [--leave-out ROW ...]
                      [--child NAME ...] [--round R --step S [--stage B<n>]]
                      [--declaration ID [--said WORDS]] [catalog flags] [-- extra]
    moxi launcher run --machine NAME [--request-id ID] [the launch's words]
    moxi launcher preview [--seat NAME | --project-preset NAME] [--leave-out ROW ...]
                          [--child NAME ...] [--round R --step S [--stage B<n>]]
                          [catalog flags] [--json]
    moxi launcher declare NAME --owner OWNER --kind lead|one-off [--approved POINTER]
                          [--json]
    moxi launcher allow [--on | --off] [--add NAME]... [--remove NAME]... [--door DOOR]
                        [--json]
    moxi launcher allow --request ID [--said WORDS] [--json]
    moxi launcher answer ID yes|no [--words TEXT] [--json]
    moxi launcher answer ID yes --said WORDS [--json]
    moxi launcher log [--table runs|exits|holds|declarations|queue] [--limit N] [--before TIME]
                      [--json]
    moxi launcher log --machine NAME | --all-machines [--limit N] [--before TIME] [--json]
    moxi launcher presets [list [child] | show NAME | show child.NAME | check] [--project KEY]
                          [--json]
    moxi launcher presets set seat|project|child NAME [ROW=VALUE ...] [--unset ROW ...]
                          [--json]
    moxi launcher presets set rotation NAME [KEY=VALUE ...] [--unset KEY ...] [--json]
    moxi launcher presets remove seat|project|child|rotation NAME [--json]
    moxi launcher catalog [HARNESS | presets] [--json]
    moxi launcher handoff dir [--json]
    moxi launcher handoff take [FILE] [--key KEY] [--json]
    moxi launcher handoffs [--key KEY] [--json]
    moxi launcher deliver REQUEST_ID --pid PID
    moxi launcher fire INVOCATION
    moxi launcher end-child REQUEST_ID [--report-deadline UNIX_TIME]
    moxi launcher wait REQUEST_ID --db FILE --log FILE --cwd DIR --argv JSON
    moxi launcher relaunch --self --handoff FILE [--dry-run] [--json]
    moxi launcher relaunch --self --dry-run [--json]
    moxi launcher relaunch SESSION_ID|IDENTITY [--handoff FILE] [--dry-run] [--json]
    moxi launcher relaunch --status RUN [--json]
    moxi launcher relaunch --stop RUN [--json]
    moxi launcher relaunch --from-record RUN [--json]
    moxi launcher previous [--json]
    moxi launcher exit-session SESSION_ID|REQUEST_ID [--dry-run] [--json]
    moxi launcher exits [--limit N] [--before TIME] [--json]
    moxi launcher sessions [--limit N] [--before TIME] [--json]
    moxi launcher resume SESSION_ID [--slot N] [--brief TEXT | --brief-file FILE | --plain]
    moxi launcher fork SESSION_ID [--target slot|terminal] [--slot N] [--json]
    moxi launcher park [--wait-s SECONDS] [--dry-run] [--json]
    moxi launcher restore [SLOT ...] [--dry-run] [--json]
    moxi launcher unpark SLOT ... | --all [--json]
    moxi launcher clear-expired [--session ID] [--dry-run] [--json]
    moxi launcher keep-warm --session ID [--dry-run] [--json]
    moxi launcher keep-warm --dry-run [--json]
    moxi launcher keep-warm hold NAME | release NAME | holds [--json]
    moxi launcher watch [--dry-run] [--json]
    moxi launcher scratch list [--json]
    moxi launcher scratch remove [--owner-gone] [--json]
    moxi launcher show [SESSION_ID|REQUEST_ID] [--json]
    moxi launcher show SESSION_ID|REQUEST_ID --machine NAME [--json]
    moxi launcher signins [--harness H]... [--machine NAME] [--json]
    moxi launcher serve
    moxi launcher queue add [--brief-file FILE | --command [--watcher] -- ARGV...] [--id ID]
                      [--harness H[,H...]|any]
                      [--model M] [--effort E] [--cwd DIR] [--add-dir DIR ...] [--target T]
                      [--work W] [--after ID ...] [--one-per repo|folder] [--chain C]
                      [--notify NAME] [--notify-on failed] [--preset P]
                      [--max-budget-usd N] [--hand-in-root DIR] [--stop-at-commit]
                      [--keep-open]
                      [--wall-clock-s N] [--round R --step S [--stage B<n>]]
                      [--counts-for BUILD]
                      [--again JOB] [--handoff-of JOB] [--declaration ID]
                      [--no-reuse | --base FILE]
                      [--urgent] [--level LEVEL [--rank N]] [--json]
    moxi launcher queue tick [--json]
    moxi launcher queue list [--json]
    moxi launcher queue first JOB [JOB...] [--clear] [--json]
    moxi launcher queue replace JOB (--brief-file FILE | --command -- ARGV)
                      [queue add's settings flags] [--round R] [--stage B<n>] [--step S]
                      [--fresh] [--json]
    moxi launcher queue show JOB [--json]
    moxi launcher queue hold JOB [--reason TEXT] [--json]
    moxi launcher queue release JOB | --room ENTRY [--json]
    moxi launcher queue remove JOB [--end] [--json]

`run` launches; `preview` prints the argv and environment a launch would use and starts
nothing, then turns' estimate of what its agent reads at its start, each package's share
on a line (`start_count.lines`; `--json` adds `start_cost` and `start_cost_problem`). With `--round R --step S [--stage B<n>]` either is for a round's step: rounds
gives its folder (the build's worktree, or the round's folder for a round's own step)
and its tier's model for the harness, under a typed `--model`; a typed place is refused
(`moxi_launcher.round_step`). `declare` is the step an agent runs before it launches another agent: it tests
the name the launch takes (against `declare.names`' patterns, when it holds any; a new
lane needs `--approved`), checks who owns the work, records the answers and prints the
mark `run --declaration ID` carries; under `declare.new_name = "approval"` a name no
launch has used needs `--approved`, a pointer to where it was agreed. While the allow
list is on (`allow.enabled`), an agent's declaration of a name not on `allow.agents`
records a request to the user, and `run` with its mark waits for the answer, read where
it waits (`moxi_launcher.allow`); `run --said WORDS` records a yes the user gave the
agent in its session. `allow` asks for a change of the list from an agent's process, and
makes it in the user's; `allow --request ID` makes a change the user approved, once.
`answer ID yes|no` records the user's own answer at a terminal. `log` lists
launches, newest first, or with `--table` the runs, the exits, the holds, the
declarations or the run queue's events. `presets` lists, shows or checks the seats and project presets, and with
`--project KEY` lists a project's agents beside the seat of each. `presets list child`
lists child origins and shadows. `presets set` writes the rows it is given to one seat,
project or child preset, making it when the file lacks it, and removes the rows `--unset`
names, keeping every other byte of the file; each value is read as its row's type and a
child report key uses `report.KEY`. `presets remove` takes one out whole. Setting and
removing a rotation entry print a line for each setup the change took off the lists of
agents and setups, or listed again (`rotation.Listing`); `--json` gives them as `unlisted`
and `listed_again`. `catalog` lists the flag rows this
install offers, each with its values, its default and yours; `catalog presets` the keys
each kind of preset takes beside them. `handoff dir` prints the handoff folder for this session; `handoff take`
records a handoff as picked, this session's waiting one when no FILE is named, so its seat's
next start no longer points to it; `handoffs` lists a key's handoffs and which still wait
for their seat, a `--key` in the folder of that key's newest launch. `deliver` is internal:
the detached process that sends a terminal launch's
first turn. `fire`, `feed-child` and `end-child` are internal too: the detached processes
that launch a child a prompt fired, feed its running turn, and end it. `wait` is internal
too: a headless launch's waiter, which runs its harness and writes its end. `serve` is
internal too: the
far side of a launch or a read another machine's launcher asks over ssh, reading one JSON
request on stdin.

`run --machine NAME` hands the launch to the launcher on the recorded machine NAME (the
machines module, an optional extra), its words sent as typed but for a `--brief-file`,
read here; `--request-id ID` asks again under a launch's first id, which starts nothing
twice. `show`, `log` and `signins` with `--machine NAME` read that machine's, and `log
--all-machines` lists this machine's launches and every recorded machine's together, each
row naming its machine and its run read where it runs. `signins` reads whether each
harness is installed and signed in, with its own status command.

The acts on a launched session: `relaunch` arms a relaunch of this session (`--self`), or
relaunches another as one of its directors with a handoff for its new session, shows a
run (`--status`), stops one
(`--stop`), or launches again the session of a run that exited it and did not bring it
back (`--from-record`).
`previous` prints the session id this session replaced, as recorded in the launch log.
It exits 0 when there is no previous session or the log cannot identify it
(`moxi_launcher.previous`).
`exit-session` exits a launched session, and `exits` lists every exit tried. `sessions`
lists past launches and whether each can be resumed; `resume` launches one again, resumed,
with `--brief` or `--brief-file` sent as its first turn (a `go` launch's resume needs
one), or with `--plain` and no first turn, a `go` launch's too. `fork` starts a new
session from a copy of a session's conversation, live or not, and prints the new
session's id. `park` exits every launched session in a slot and reserves each slot for
its session, so that `restore` brings them back after a reboot; `unpark` gives a slot's
reservation up without bringing its session back. `clear-expired` makes the expiry ask
of every live launch that recycles on expiry, now, or with `--session ID` of the one
whose current session is ID;
`keep-warm --session ID` makes the keep-warm ask of one session, now, and
`keep-warm --dry-run` of every live launch keep-warm is on for. With `--dry-run` each ask
takes its reads and writes nothing. `keep-warm hold`, `release` and `holds` open, release
and list this session's named holds. `show` shows a launched session's relaunch, recycle
and keep-warm state, and whether it needs a look.

`queue add` queues an agent launch, or with `--command -- ARGV` a command run as given
without a shell, to wait its turn. The brief or argv and settings are kept beside it.
`--urgent` marks the job urgent: it is taken ahead of every job of its level, rank and
group that is not. `--level LEVEL [--rank N]` gives a job with no build a level of rounds'
`[levels]` and its rank there; the jobs of a build walk at the build's level and rank.
`--notify NAME` names the submitter: a job outside a round tells it of each end, the queue
owner copied. `--notify-on failed` tells it of a failure only: a done end goes to the
queue owner alone, while comms names one. A cut-off the job goes on from is told to no one.
`queue first` puts the jobs named ahead of the others that wait, in that order, within
their level and rank, among the urgent jobs or among the rest, and `--clear` puts them
back in added order. `queue
replace` gives a queued job a new brief or argv and new settings in its own row, its
place, urgency, rank, runs, state and waiters kept; its settings flags are `queue add`'s
(`setting_flags`), JOB goes before or after them, and the words after its first `--` are
the argv as typed. `queue show` shows one job, `queue hold` and
`release` hold a waiting job by hand and let it go, and `queue remove` takes a job out
(`--end` ends a running job's run first).

`run` and `preview` keep what this parser does not know as `rest`, and read it again
against the catalog of the harness the launch starts: the one `--harness` names, else the
preset's, else the one `[defaults]` names, else the shipped default. A flag the catalog
does not know is passed on to the harness, last on its argv, after one warning line.

The CLI calls the library in its own process. Exit codes are `moxi.exit`'s: 0 done (a
relaunch armed or relaunched, a session exited); 1 a start that failed, or a run that
ended in a failed outcome; 2 bad arguments or a bad value; 3 refused (before the launch's
row is written nothing is written, after it the row says why); 75 a lock held past its
wait, an act held by the session's state now, or a run still going past the follow
bound or still open under `relaunch --status`: try again. A refusal prints one line
ending in its short code, and a hint.
`--json` prints the verb's data, with its outcome word.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import moxi
from moxi import exit as codes
from moxi import store as core_store
from moxi import times
from moxi.config import ConfigError

TYPE_CHECKING = False
if TYPE_CHECKING:
    # keep-sorted start
    from . import store
    # keep-sorted end

#: The tables `log --table` lists besides the launches.
TABLES = ("runs", "exits", "holds", "declarations", "queue")
#: The verbs that take the catalog's flags. Their parser is the launcher's rows plus the
#: chosen harness's catalog, read with `parse_known_args`, so an unknown flag passes on.
LAUNCH_VERBS = ("run", "preview")
PRESET_ACTIONS = ("list", "show", "check", "set", "remove")
#: The actions that write the presets file, each naming a kind and a preset.
PRESET_WRITES = ("set", "remove")

#: The short code and the hint of each error that is not a catalog refusal, which
#: carries its own.
_OTHER_ERRORS = {
    "StoreTooNew": ("store-too-new", "install a newer moxi-launcher"),
    "StoreUpgradeRefused": ("store-upgrade-refused",
                            "use or upgrade the installed Moxi, or set "
                            f"{moxi.CHECKOUT_STORE_UPGRADE_ENV}=1 for this command"),
    "Busy": ("busy", "try again in a moment"),
    "TooLarge": ("too-large", "shorten it"),
    "SessionTaken": ("session-taken", "launch without a session id, and one is minted"),
    "DeclarationUsed": ("declaration-used", "run moxi launcher declare again"),
    "NoKey": ("no-key", "launch the session as a seat, or give it a comms name"),
    "HandoffUnreadable": ("unreadable", "check the handoff's path"),
    "RunOpen": ("run-open", "that run must end first; moxi launcher relaunch --status {run} "
                            "shows it"),
}


class NoPreset(Exception):
    """`presets show NAME` names no seat or project preset."""

    code = "no-preset"
    exit_code = codes.REFUSED

    def __init__(self, name: str):
        self.problem = f"no seat or project preset is named {name!r}"
        self.hint = "moxi launcher presets list shows them"
        super().__init__(f"{self.problem}; {self.hint}")


def _errors() -> tuple[type[BaseException], ...]:
    """The errors a verb stops on and reports as a refusal, not as a traceback."""
    from . import catalog, first, handoffs, scratch

    return (catalog.Refused, ConfigError, core_store.StoreError, handoffs.NoKey,
            handoffs.NoNotesDir, handoffs.TakeRefused, first.HandoffUnreadable, NoPreset,
            scratch.ScratchError)


def refusal_lines(error: BaseException) -> tuple[str, str | None]:
    """What a refusal prints: the problem with its short code, and the hint, if any."""
    if isinstance(error, ConfigError):
        where = error.file or "config"
        if error.key:
            where += f": key {error.key!r}"
        return f"{where}: {error.problem} [bad-config]", error.fix
    problem = getattr(error, "problem", None)
    hint = getattr(error, "hint", None)
    code = getattr(error, "code", None)
    if problem is None or code is None:
        code, hint = _OTHER_ERRORS.get(type(error).__name__, ("error", hint))
        problem = str(error)
        run = getattr(error, "run", None)
        if code == "run-open" and run is not None:
            hint = hint.format(run=run.run_id)
    return f"{problem} [{code}]", hint


def _refuse(prog: str, verb: str, error: BaseException) -> int:
    line, hint = refusal_lines(error)
    print(f"{prog} {verb}: {line}", file=sys.stderr)
    if hint:
        print(f"hint: {hint}", file=sys.stderr)
    return int(getattr(error, "exit_code", codes.ERROR))


def _warn(line: str) -> None:
    print(f"warning: {line}", file=sys.stderr, flush=True)


def _dump(value: object) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, default=str)


# -- run and preview ----------------------------------------------------------------------


def _request(args: argparse.Namespace):
    """The launch request the typed words ask for, its flags read against the catalog of
    the harness the launch starts, marked as the command line's own (`from_cli`). Prints
    the warning for flags passed on unknown."""
    from . import api, catalog, presets

    left_out = tuple(args.leave_out or ())
    asked = presets.Request(seat=args.seat, project_preset=args.project_preset,
                            left_out=left_out)
    harness = catalog.typed_harness(args.rest) or presets.harness_of(asked)
    parsed = catalog.parse(args.rest, harness, off_posture=args.off_posture,
                           source="the command line")
    if parsed.warning:
        _warn(parsed.warning)
    typed = dict(parsed.values)
    mark = _round_step(args, typed, harness)
    return api.LaunchRequest(seat=args.seat, project_preset=args.project_preset,
                             typed=typed, extra=tuple(parsed.extra),
                             tail=parsed.tail,
                             extra_source="the command line",
                             off_posture=args.off_posture, left_out=left_out,
                             children=tuple(getattr(args, "child", None) or ()),
                             cwd=os.getcwd(),
                             declaration=getattr(args, "declaration", None),
                             round_step=mark, from_cli=True)


def _round_step(args: argparse.Namespace, typed: dict, harness: str) -> dict | None:
    """For `--round`, `--step` and `--stage`: lay the step's folder and its tier's model
    for `harness` under `typed` (a typed `--model` wins; a typed place is refused) and
    return the step's mark; None when no round step was asked for."""
    if not (args.round or args.step or args.stage):
        return None
    from . import catalog, round_step

    found = round_step.facts(args.round, args.step, args.stage)
    placed = round_step.place_typed(typed)
    if placed is not None:
        raise round_step.refuse_place(placed)
    typed["cwd"] = found.cwd
    if not catalog.is_set(typed.get("model")):
        typed["model"] = round_step.tier_model(found, harness)
    return found.mark()


def _run(args: argparse.Namespace, prog: str) -> int:
    from . import allow, api, declare_guard, queue

    declaration = getattr(args, "declaration", None)
    for line in allow.before_run(declaration, said=getattr(args, "said", None)):
        print(line, file=sys.stderr)
    declare_guard.refuse_undeclared(declaration)
    if declaration is not None:
        queue.refuse_queued_declaration(declaration)
    result = api.launch(_request(args), warn=_warn)
    out = sys.stdout if result.exit_code == codes.OK else sys.stderr
    print(result.line, file=out)
    if result.outcome is not None and result.outcome.line() != result.line:
        print(result.outcome.line(), file=out)
    return result.exit_code


def command_line(argv: Sequence[str]) -> str:
    """`argv` as one line this system's shell reads back as the same words."""
    if sys.platform == "win32":
        return subprocess.list2cmdline(list(argv))
    return shlex.join(argv)


def _identity_of(composition) -> tuple[str | None, str | None]:
    """The comms name a composition binds and its scope (None for the global scope), or
    `(None, None)` when it binds none."""
    ident = composition.values.get("identity")
    if not ident:
        return None, None
    scope = str(composition.values.get("scope") or "")
    return str(ident), (scope if scope not in ("", "global") else None)


def _shown_identity(composition) -> str | None:
    from . import identity

    ident, scope = _identity_of(composition)
    return None if ident is None else identity.shown(ident, scope)


def preview_json(composition, asked=None) -> dict:
    """What `preview --json` prints for one composition, its start count from `asked`
    (`api.start_count`'s answer): `start_cost` and `start_cost_problem` are null without
    one."""
    from . import start_count

    ident, scope = _identity_of(composition)
    return {"harness": composition.harness, "mode": composition.mode,
            "target": composition.target, "identity": ident, "scope": scope,
            "argv": list(composition.argv),
            "env": dict(composition.env), "removes": list(composition.unset_env),
            "first_turn": composition.first,
            "not_applied": list(composition.not_applied),
            "warnings": list(composition.warnings), "values": dict(composition.values),
            "skills_hash": composition.skills_hash,
            "start_plan": _start_json(getattr(composition, "start_plan", None)),
            **start_count.json_fields(asked)}


def _start_json(plan) -> dict | None:
    """A preview's start plan as `preview --json` gives it, or None without one."""
    if plan is None:
        return None
    return {"harness": plan.harness, "total": plan.total,
            "entries": [{"name": e.name, "kind": e.kind, "share": e.share,
                         "kept_chars": e.kept_chars, "size": e.size}
                        for e in plan.entries]}


def _preview(args: argparse.Namespace, prog: str) -> int:
    from . import api
    from . import key_helper
    from . import start_count
    from . import start_text

    request = _request(args)
    composition = api.preview(request)
    launch_env = api.child_env(request, composition)
    key_refusal = key_helper.refusal(composition, launch_env)
    if key_refusal is not None:
        raise key_refusal
    asked = api.start_count(request, composition)
    if args.json:
        print(_dump(preview_json(composition, asked)))
        return codes.OK
    for line in composition.warnings:
        _warn(line)
    print(f"harness {composition.harness}, mode {composition.mode}, "
          f"target {composition.target}")
    ident = _shown_identity(composition)
    if ident is not None:
        print(f"identity: {ident}")
    print("argv:")
    print(f"  {command_line(composition.argv)}")
    print("env:")
    for name, value in composition.env.items():
        print(f"  {name}={shlex.quote(str(value))}")
    if composition.unset_env:
        print("removes: " + ", ".join(composition.unset_env))
    if composition.not_applied:
        print("not applied in this mode: " + ", ".join(composition.not_applied))
    trust = composition.values.get("trust")
    if isinstance(trust, dict) and trust.get("line"):
        line = str(trust["line"])
        git = trust.get("git")
        if isinstance(git, dict) and git.get("line"):
            line += f"; {git['line']}"
        print(f"folder trust: {line}")
    reach = composition.values.get("reach")
    if isinstance(reach, dict) and reach.get("line"):
        print(f"reach: {reach['line']}")
    if composition.skills_hash is not None:
        print(f"skills kept: {composition.skills_hash}")
    for said in (start_text.line(composition), start_text.passed_line(composition)):
        if said is not None:
            print(said)
    for line in start_count.lines(asked, env=launch_env):
        print(line)
    if composition.first:
        print("first turn, sent once the session is ready:")
        for line in composition.first.splitlines():
            print(f"  {line}" if line else "")
    return codes.OK


# -- log ----------------------------------------------------------------------------------


def _bad_bounds(args: argparse.Namespace, prog: str, verb: str) -> int | None:
    """USAGE, after saying why, when `--limit` or `--before` can't page a list."""
    if args.limit is not None and args.limit < 1:
        print(f"{prog} {verb}: --limit must be 1 or more", file=sys.stderr)
        return codes.USAGE
    if args.before is not None:
        try:
            from datetime import datetime, timezone

            datetime.fromtimestamp(times.read_local(args.before), timezone.utc)
        except (ValueError, OverflowError, OSError):
            print(f"{prog} {verb}: --before {args.before!r} is not a time; give one such "
                  "as 2026-11-08 7:12 PM, Nov 8 19:12 or 2026-11-08T19:12:00Z",
                  file=sys.stderr)
            return codes.USAGE
    return None


def _before(args: argparse.Namespace):
    """`--before` as a moment for the store: what `read_local` reads it as, in UTC;
    None when no `--before` was given. A `--before` already refused by `_bad_bounds`
    never reaches here."""
    if args.before is None:
        return None
    from datetime import datetime, timezone

    return datetime.fromtimestamp(times.read_local(args.before), timezone.utc)


def _log(args: argparse.Namespace, prog: str) -> int:
    from . import store

    bad = _bad_bounds(args, prog, "log")
    if bad is not None:
        return bad
    if args.machine is not None or args.all_machines:
        return _log_machines(args)
    if args.table != "launches":
        return _log_table(args)
    if args.json:
        for line in store.log_lines(limit=args.limit, before=_before(args)):
            print(line)
        return codes.OK
    rows = _log_rows(args.limit, _before(args))
    if not rows:
        print("no launches", file=sys.stderr)
        return codes.OK
    after = store.stale_after_s()
    for row, end in rows:
        print(log_line(row, stale=row.stale(after), end=end))
    return codes.OK


def _log_machines(args: argparse.Namespace) -> int:
    """`log --machine NAME` and `log --all-machines`: the rows of each machine asked,
    named, newest first, and a line for each machine that didn't answer."""
    from . import api, listing

    items = api.machine_launches(limit=args.limit, before=args.before,
                                 machine=args.machine)
    if args.json:
        for item in items:
            print(json.dumps(item, ensure_ascii=False))
        return codes.OK
    if not items:
        print("no launches", file=sys.stderr)
    for item in items:
        if item.get("answered") is False:
            fix = f" ({item['fix']})" if item.get("fix") else ""
            reason = item["reason"]
            print(f"{item['machine']}  " + (reason if item["code"] == "not-reached"
                                            else f"not answering: {reason}{fix}"))
        else:
            print(listing.line(item))
    return codes.OK


def _log_rows(limit: int | None, before: str | None
              ) -> list[tuple[store.LaunchRow, str | None]]:
    from . import live, store

    try:
        conn = store.connect(create=False)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        return []
    try:
        return [(row, live.end_words(conn, row))
                for row in store.log(conn, limit=limit, before=before)]
    finally:
        conn.close()


def _log_table(args: argparse.Namespace) -> int:
    """`log --table runs|exits|holds|declarations|queue`: that table's rows, newest
    first."""
    from . import store

    if args.json:
        for line in store.table_lines(args.table, limit=args.limit, before=_before(args)):
            print(line)
        return codes.OK
    try:
        conn = store.connect(create=False)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        rows = []
    else:
        try:
            rows = store.table(conn, args.table, limit=args.limit, before=_before(args))
        finally:
            conn.close()
    if not rows:
        print(f"no {args.table}", file=sys.stderr)
        return codes.OK
    for row in rows:
        print(table_line(args.table, row))
    return codes.OK


def table_line(table: str, row) -> str:
    """One row of `log --table` as it prints: a run with when it was made, an exit as
    `exits` prints it, a hold with when it was opened and whether it is still open, a
    declaration with its name, kind, owner and the launch that used it, a queue event with
    its job, kind and words."""
    from . import exits, queue_store, relaunch

    if table == "queue":
        return queue_store.event_line(row)
    if table == "declarations":
        used = f"used by {row.request_id}" if row.request_id else "unused"
        if getattr(row, "allow", None) is not None:
            from . import allow, store

            if row.kind == store.REQUEST_KIND:
                used = "used" if row.request_id else "unused"
                return (f"{times.moment(row.created_at, show_seconds=True)}  "
                        f"{row.declaration_id}  {allow.row_words(row)}  by {row.actor}  "
                        f"{used}")
            if row.kind == store.CHANGE_KIND:
                used = "made" if row.request_id else "not made"
                return (f"{times.moment(row.created_at, show_seconds=True)}  "
                        f"{row.declaration_id}  {allow.row_words(row)}  by {row.actor}  "
                        f"{used}")
            used += f"  {allow.row_words(row)}"
        new = ", new" if row.new else ""
        return (f"{times.moment(row.created_at, show_seconds=True)}  "
                f"{row.declaration_id}  {row.name} ({row.kind}"
                f"{new})  owner {row.owner}  by {row.actor}  {used}")
    if table == "runs":
        return f"{times.moment(row.created_at, show_seconds=True)}  {relaunch.run_line(row)}"
    if table == "exits":
        return exits.exit_line(row)
    shut = ("open" if row.released_at is None
            else f"released {times.moment(row.released_at, show_seconds=True)}")
    return (f"{times.moment(row.opened_at, show_seconds=True)}  {row.name}  "
            f"launch {row.request_id}  {shut}")


def log_line(row, *, stale: bool = False, end: str | None = None) -> str:
    """One launch as `log` prints it: when, request id, harness and target, the state
    (its reason, whether it reads as stale, and how its process ended), the preset and
    the directory."""
    state = row.state + (f" ({row.reason})" if row.reason else "")
    if stale:
        state += ", stale"
    if end:
        state += f", {end}"
    preset = f"{row.preset_kind}.{row.preset_name}" if row.preset_name else "-"
    return (f"{times.moment(row.created_at, show_seconds=True)}  {row.request_id}  "
            f"{row.harness}/{row.target}  "
            f"{state}  {preset}  {row.cwd}")


# -- presets ------------------------------------------------------------------------------


def _presets(args: argparse.Namespace, prog: str) -> int:
    from . import presets

    if args.project is not None:
        if args.action != "list":
            print(f"{prog} presets: --project goes with list only", file=sys.stderr)
            return codes.USAGE
        return _project_agents(args, presets)
    if args.action == "check":
        return _presets_check(args, presets)
    if args.action == "set":
        if args.kind == "rotation":
            return _rotation_set(args)
        if args.kind == "child":
            return _child_set(args, presets)
        return _presets_set(args, presets)
    if args.action == "remove":
        if args.kind == "rotation":
            return _rotation_remove(args)
        if args.kind == "child":
            return _child_remove(args, presets)
        return _presets_remove(args, presets)
    from . import children

    found = presets.read()
    if args.action == "show":
        return _presets_show(args, found)
    cat = children.Catalogue.of(found.children)
    kids = [_child_row(cat, found, name) for name in cat.names()]
    if args.name == children.TABLE:
        if args.json:
            print(_dump({"file": str(found.path), "children": kids}))
        else:
            for kid in kids:
                shadow = (f"; shadows {kid['shadows']}" if kid["shadows"] else "")
                print(f"{'child.' + kid['name']:<28} {kid['origin']}{shadow}")
        return codes.OK
    from . import rotation

    entries = rotation.entries(found)
    if args.json:
        print(_dump({"file": str(found.path), "defaults": dict(found.defaults),
                     "presets": [_preset_json(p) for p in found.all()],
                     "children": [{"name": kid["name"], "origin": kid["origin"]}
                                  for kid in kids],
                     "rotation": [e.as_json() for e in entries]}))
        return codes.OK
    if not found.all() and not kids and not entries:
        print(f"no presets in {found.path}", file=sys.stderr)
        return codes.OK
    for preset in found.all():
        print(f"{preset.where:<28} {str(preset.harness or '-'):<8} {_place(preset)}")
    for kid in kids:
        print(f"{'child.' + kid['name']:<28} {'-':<8} {kid['origin']}")
    if entries:
        problems = _rotation_problems(found)
        for item in entries:
            print(rotation.line(item, [p for p in problems if p.where == item.where]))
    return codes.OK


def _child_row(cat, found, name: str) -> dict:
    """A child preset's line: origin, optional base, shadow and attachment count."""
    attached = int(name in found.default_children) + sum(
        int(name in preset.children) for preset in found.all())
    if name in cat.user:
        shadow = cat.modules[name].origin if name in cat.modules else None
        return {"name": name, "origin": "user", "user": True,
                "from": cat.user[name].get("from"), "shadows": shadow,
                "attachments": attached}
    if name in cat.conflicts:
        return {"name": name, "origin": "conflict: " + ", ".join(cat.conflicts[name]),
                "user": False, "from": None, "shadows": None,
                "attachments": attached}
    saved = cat.modules[name]
    return {"name": name, "origin": saved.origin, "user": False,
            "from": saved.values.get("from"), "shadows": None,
            "attachments": attached}


def _child_set(args: argparse.Namespace, presets) -> int:
    values = dict(row.split("=", 1) for row in args.rows)
    unset = list(dict.fromkeys(args.unset or ()))
    _set_rows_ok(values, unset)
    typed = presets.typed_child_values(values)
    saved = presets.save_child(presets.ChildTable.definition(args.name), typed, unset)
    outcome = ("made" if saved.is_new else "changed") if saved.changed else "unchanged"
    if args.json:
        print(_dump({"outcome": outcome, "kind": "child", "name": args.name,
                     "file": str(presets.path()), "set": list(values), "unset": unset,
                     "values": dict(saved.values),
                     "warnings": [p.as_json() for p in saved.warnings]}))
    elif not saved.changed:
        print(f"{saved.table.where}: unchanged, already as given")
    else:
        print(f"{saved.table.where}: {outcome}")
    for problem in saved.warnings:
        print(f"{problem} [{problem.code}]", file=sys.stderr)
    return codes.OK


def _child_remove(args: argparse.Namespace, presets) -> int:
    removed = presets.remove_child(presets.ChildTable.definition(args.name))
    if args.json:
        print(_dump({"outcome": "removed", "file": str(presets.path()),
                     "kind": "child", "name": args.name, "values": dict(removed)}))
    else:
        print(f"child.{args.name}: removed")
    return codes.OK


def _rotation_problems(found) -> list:
    """Every rotation entry's problems, the limit rules checked by usage where it loads."""
    from . import room, rotation, usage_client

    usage_api = usage_client.api()
    return rotation.check(found, check_rule=room.rule_checker(usage_api),
                          check_account=usage_client.account_checker(usage_api))


def _rotation_set(args: argparse.Namespace) -> int:
    from . import room, rotation, usage_client

    values = {key: rotation.parse_value(key, value)
              for key, value in (row.split("=", 1) for row in args.rows)}
    unset = list(dict.fromkeys(args.unset or ()))
    _set_rows_ok({k: "x" for k in values}, unset)
    usage_api = usage_client.api()
    saved = rotation.save(args.name, values, unset,
                          check_rule=room.rule_checker(usage_api),
                          check_account=usage_client.account_checker(usage_api))
    outcome = ("made" if saved.is_new else "changed") if saved.changed else "unchanged"
    if args.json:
        print(_dump({"outcome": outcome, "kind": "rotation", "name": args.name,
                     "file": str(_presets_path()), "set": list(values), "unset": unset,
                     "entry": saved.entry.as_json(),
                     "warnings": [p.as_json() for p in saved.warnings],
                     "unlisted": list(saved.listing.unlisted),
                     "listed_again": list(saved.listing.listed_again)}))
    elif not saved.changed:
        print(f"{saved.entry.where}: unchanged, already as given")
    else:
        print(f"{saved.entry.where}: {outcome}")
        for line in saved.listing.lines():
            print(line)
    for problem in saved.warnings:
        print(f"{problem} [{problem.code}]", file=sys.stderr)
    return codes.OK


def _rotation_remove(args: argparse.Namespace) -> int:
    from . import rotation

    removed = rotation.remove(args.name)
    if args.json:
        print(_dump({"outcome": "removed", "file": str(_presets_path()),
                     "kind": "rotation", **removed.entry.as_json(),
                     "unlisted": list(removed.listing.unlisted),
                     "listed_again": list(removed.listing.listed_again)}))
    else:
        print(f"{removed.entry.where}: removed")
        for line in removed.listing.lines():
            print(line)
    return codes.OK


def _presets_path():
    from . import presets

    return presets.path()


def _preset_json(preset) -> dict:
    return {"kind": preset.kind, "name": preset.name, "harness": preset.harness,
            "values": dict(preset.values)}


def _place(preset) -> str:
    """Where a preset starts its sessions, as the file names it."""
    for key in ("cwd", "project", "home"):
        if preset.values.get(key):
            return f"{key} {preset.values[key]}"
    if preset.values.get("scratch"):
        return "scratch"
    return "-"


def _presets_show(args: argparse.Namespace, found) -> int:
    from . import agent_names, catalog, presets

    from . import children

    kind, _, name = args.name.partition(".")
    if kind == children.TABLE and name:
        shown_child = children.show(children.Catalogue.of(found.children), name)
        if args.json:
            print(_dump(shown_child))
            return codes.OK
        print(f"[child.{name}]   # from {shown_child['origin']}")
        values = dict(shown_child["values"])
        report = values.pop("report")
        unused = set(shown_child["unused"])
        for key, value in values.items():
            mark = "   # unused for a fork" if key in unused else ""
            print(f"{key} = {catalog.toml_literal(value)}{mark}")
        print(f"\n[child.{name}.report]")
        for key, value in report.items():
            print(f"{key} = {catalog.toml_literal(value)}")
        return codes.OK
    if kind == "rotation" and name:
        return _rotation_show(args, found, name)
    if kind in presets.KINDS and name:
        shown = [found.get(kind, name)]
    else:
        shown = [p for p in found.all() if p.name == args.name]
    if not shown:
        raise NoPreset(args.name)
    sequences = {p.where: agent_names.for_preset(
                     p, scope=agent_names.launch_scope(p, found.defaults))
                 for p in shown if p.kind == "project"}
    if args.json:
        out = []
        for preset in shown:
            item = _preset_json(preset)
            seq = sequences.get(preset.where)
            if seq is not None:
                item["names"] = [entry.as_json() for entry in seq.entries]
                item["names_checked"] = seq.checked
            out.append(item)
        print(_dump(out))
        return codes.OK
    for i, preset in enumerate(shown):
        if i:
            print()
        print(f"[{preset.where}]")
        for key, value in preset.values.items():
            print(f"{key} = {catalog.toml_literal(value)}")
        seq = sequences.get(preset.where)
        if seq is not None:
            listed = ", ".join(f"{e.name} ({e.state})" for e in seq.entries)
            note = "" if seq.checked else " (unchecked)"
            print(f"names: {listed}{note}{_names_on(preset)}")
    return codes.OK


def _names_on(preset) -> str:
    """What `presets show` adds to the names of a project preset that sets no target when
    its harness takes a name on the `acp` target and not on every other it runs on:
    ` (on acp only)`, naming the targets that take one; nothing otherwise."""
    from . import catalog

    harness = preset.values.get("harness")
    if not harness or preset.values.get("target"):
        return ""
    named = catalog.named_on(harness)
    if catalog.ACP_TARGET not in named or named == catalog.launch_targets(harness):
        return ""
    return f" (on {', '.join(named)} only)"


def _rotation_show(args: argparse.Namespace, found, name: str) -> int:
    from . import catalog, rotation

    values = found.rotation.get(name)
    if values is None:
        raise rotation.NoEntry(name)
    item = rotation.entry(name, values)
    if args.json:
        print(_dump([{"kind": "rotation", **item.as_json()}]))
        return codes.OK
    print(f"[{item.where}]")
    for key, value in values.items():
        print(f"{key} = {catalog.toml_literal(value)}")
    return codes.OK


def _presets_check(args: argparse.Namespace, presets) -> int:
    problems = presets.check()
    problems += _rotation_problems(presets.read())
    errors = [p for p in problems if p.level == presets.ERROR]
    if args.json:
        print(_dump({"file": str(presets.path()), "ok": not errors,
                     "problems": [p.as_json() for p in problems]}))
    else:
        for problem in problems:
            print(f"{problem} [{problem.code}]")
        if not problems:
            print(f"{presets.path()}: every preset is good")
    return errors[0].exit_code if errors else codes.OK


def _presets_set(args: argparse.Namespace, presets) -> int:
    values = dict(row.split("=", 1) for row in args.rows)
    unset = list(dict.fromkeys(args.unset or ()))
    _set_rows_ok(values, unset)
    saved = presets.save(args.kind, args.name, values, unset)
    where = saved.preset.where
    outcome = ("made" if saved.is_new else "changed") if saved.changed else "unchanged"
    if args.json:
        print(_dump({"outcome": outcome, "kind": args.kind, "name": args.name,
                     "file": str(presets.path()), "set": list(values), "unset": unset,
                     "values": dict(saved.preset.values),
                     "warnings": [p.as_json() for p in saved.warnings]}))
    else:
        done = [f"set {', '.join(values)}" if values else "",
                f"unset {', '.join(unset)}" if unset else ""]
        said = "; ".join(part for part in done if part)
        if not saved.changed:
            print(f"{where}: unchanged, already as given")
        else:
            print(f"{where}: {'made' if saved.is_new else 'changed'}"
                  + (f": {said}" if said else ""))
    for problem in saved.warnings:
        print(f"{problem} [{problem.code}]", file=sys.stderr)
    return codes.OK


def _set_rows_ok(values: dict[str, str], unset: list[str]) -> None:
    """Refuse, in the command's words, a row given both as ROW=VALUE and to `--unset`, and
    a ROW= with no value. `presets.save` refuses both too, in the page's words."""
    from .catalog import BadValue

    for row in unset:
        if row in values:
            raise BadValue(row, f"{row} is both set and given to --unset",
                           f"give {row}=VALUE or --unset {row}, not both")
    for row, value in values.items():
        if value == "":
            raise BadValue(row, f"{row}= gives no value, and a preset holds no empty value",
                           f"--unset {row} leaves it to the layers under the preset")


def _presets_remove(args: argparse.Namespace, presets) -> int:
    removed = presets.remove(args.kind, args.name)
    if args.json:
        print(_dump({"outcome": "removed", "file": str(presets.path()),
                     **_preset_json(removed)}))
    else:
        print(f"{removed.where}: removed")
    return codes.OK


def _project_agents(args: argparse.Namespace, presets) -> int:
    key, agents = presets.project_agents(args.project)
    if args.json:
        print(_dump({"project": key, "agents": [a.as_json() for a in agents]}))
        return codes.OK
    print(f"project {key}")
    if not agents:
        print("  no agents")
    for agent in agents:
        seats = ", ".join(f"seat {s}" for s in agent.seats) or "no seat"
        print(f"  {agent.name:<24} {seats}")
    return codes.OK


# -- catalog ------------------------------------------------------------------------------


def _catalog(args: argparse.Namespace, prog: str) -> int:
    from . import catalog

    if args.harness == PRESET_KEYS:
        return _catalog_presets(args)
    if args.harness is not None and args.harness not in catalog.HARNESSES:
        print(f"{prog} catalog: no harness {args.harness!r}; the harnesses are "
              f"{', '.join(catalog.HARNESSES)}", file=sys.stderr)
        return codes.USAGE
    harnesses = catalog.HARNESSES if args.harness is None else (args.harness,)
    described = {catalog.LAUNCHER: [catalog.describe(row, harness=args.harness)
                                     for row in catalog.launcher()]}
    described.update((harness, [catalog.describe(row) for row in catalog.load(harness)])
                     for harness in harnesses)
    if args.json:
        if args.harness is None:
            described[PRESET_KEYS] = _preset_keys()
        print(json.dumps(described, indent=2))
        return codes.OK
    yours = _yours()
    for name, rows in described.items():
        print(name)
        if args.harness is None and catalog.plain(name):
            print(f"  {name} launches leave out the launcher rows "
                  f"{', '.join(_left_out(catalog, name))}; moxi launcher catalog {name} "
                  "says why")
        settable = 0
        for row in rows:
            if row["owned"]:
                where = "set by the launcher"
            elif row["name"] == catalog.EXTRA:
                where = "the words after --"
            elif not row["offered"]:
                needs = row["requires"]
                if isinstance(needs, list):
                    needs = " and ".join(needs)
                where = (row["unoffered"] or (f"needs {needs}" if needs else "retired")) + "."
            else:
                where = row["option"] or ""
                if row.get("targets"):
                    where += " on " + ", ".join(row["targets"])
            modes = f" [{', '.join(row['modes'])}]" if row["modes"] else ""
            print(f"  {row['name']:<26} {where:<24} {row['doc']}{modes}")
            facts = _row_facts(row, yours)
            if facts:
                print(f"      {facts}")
            settable += bool(row["option"] and row["offered"])
        print(f"  {settable} of these rows a preset can set here; each other row says why "
              "not, and one with no 'asks less' asks nothing less with any value")
    return codes.OK


#: The word `moxi launcher catalog` takes in place of a harness to list the keys each kind
#: of preset takes beside the catalog's rows.
PRESET_KEYS = "presets"


def _yours() -> dict[str, object]:
    """The rows your `[defaults]` sets, read and never written; none when the presets file
    can't be read."""
    from . import presets

    try:
        return dict(presets.read().defaults)
    except (ConfigError, OSError):
        return {}


def _look_up_text(command: str | None) -> str | None:
    """`values here: COMMAND`, saying so when the module the command needs is not here."""
    if not command:
        return None
    from . import slots
    from moxi import names

    words = command.split()
    module = words[1] if len(words) > 1 and words[0] == "moxi" else None
    if module is not None and names.is_module_name(module) and module != "config" \
            and not slots.links(module):
        return f"values here: {command} (needs {module}, which is not installed)"
    return f"values here: {command}"


def _facts(kind: str, values: Sequence[str] | None, examples: Sequence[str] | None,
           default: object, *, look_up: str | None = None,
           danger: Sequence[str] = (), asks_less: Sequence[str] = (),
           yours: object = None, low: object = None, high: object = None,
           unlisted: str | None = None) -> str:
    """One row's or key's facts on a line: the values it takes, or `for example:` where
    they are only suggestions, or, where another module holds the values and can't give
    them, `unlisted`, why; its bounds, the shipped default, `yours:` from your
    `[defaults]`, where to look its values up and the values that can do harm: those that
    ask less (`asks_less`, in words), which hold every `danger` value, else `danger`."""
    from . import catalog

    out: list[str] = []
    if kind == "bool":
        out.append("values: true, false")
    elif values:
        out.append("values: " + ", ".join(values))
    elif unlisted:
        out.append(f"values: not listed here ({unlisted})")
    if examples:
        out.append("for example: " + ", ".join(examples))
    if low is not None or high is not None:
        out.append(f"from {low}" + (f" to {high}" if high is not None else " up"))
    if default is not None and default != "" and default != []:
        out.append("default: " + catalog.toml_literal(default))
    if yours is not None:
        out.append("yours: " + catalog.toml_literal(yours))
    looked = _look_up_text(look_up)
    if looked:
        out.append(looked)
    if asks_less:
        out.append("can do harm, asks less: " + ", ".join(
            [*asks_less, *(value for value in danger if value not in asks_less)]))
    elif danger:
        out.append("can do harm: " + ", ".join(danger))
    return "; ".join(out)


def _row_facts(row: Mapping[str, object], yours: Mapping[str, object]) -> str:
    """The facts line of one described catalog row: a row a preset can set says which of
    its values ask less, in words."""
    from . import catalog

    suggested = row["type"] in ("string", "path")
    values = None if suggested else row["values"]
    examples = row["values"] if suggested else None
    harness, name = str(row["harness"]), str(row["name"])
    found = (catalog.launcher() if harness == catalog.LAUNCHER
             else catalog.load(harness)).rows.get(name)
    words = catalog.mark_words(found) if found is not None and found.settable else ()
    return _facts(str(row["type"]), values, examples, row["default"],
                  look_up=row["look_up"], danger=row["danger"], asks_less=words,
                  yours=yours.get(str(row["name"])))


def _key_json(name: str, spec, case: str | None = None) -> dict:
    return {"name": name, "type": spec.kind, "doc": spec.doc, "default": spec.default,
            "values": list(spec.values) or None, "examples": list(spec.examples) or None,
            "low": spec.low, "high": spec.high, "items": spec.items,
            "look_up": spec.look_up, "case": case}


def _preset_keys() -> dict[str, list[dict]]:
    """Each kind of preset's keys outside the catalog, read from the definitions its check
    reads, each with the case it applies in (None for every case): `seat`, `project` and
    `defaults` (each beside every row of its harness and the launcher's), `child` (a
    child preset's keys, its report's, its tables and its list forms, beside the rows of
    its harness) and `rotation` (an entry's keys and its inner tables' keys)."""
    from . import catalog, children, presets, rotation

    nested = children.TABLES[children.TABLE]
    child_table = {"name": f"{children.TABLE}.NAME", "type": nested.kind,
                   "doc": "A child preset turned on for this preset's launches, its keys "
                          "over the saved child preset's; its keys are child's.",
                   "default": None, "values": None, "examples": None, "low": None,
                   "high": None, "items": nested.items, "look_up": None, "case": None}
    home = {"name": presets.HOME, "type": "string",
            "doc": "Where the seat starts: a path, or a project key where projects is "
                   "installed; one place at most, with " + ", ".join(presets.PLACE_ROWS)
                   + ".", "default": "", "values": None, "examples": None, "low": None,
            "high": None, "items": None, "look_up": "moxi projects list",
            "case": "a seat only"}
    listed = {"name": presets.LISTED, "type": "bool",
              "doc": "Whether the lists of agents and setups show the preset; left out, "
                     "it is shown unless a lane of the run queue uses it.",
              "default": None, "values": None, "examples": None, "low": None,
              "high": None, "items": None, "look_up": None, "case": None}
    refused = [{"name": name, "type": catalog.row(catalog.LAUNCHER, name).type
                if catalog.row(catalog.LAUNCHER, name) else "string",
                "doc": f"Refused in [defaults]: {why}.", "default": None, "values": None,
                "examples": None, "low": None, "high": None, "items": None,
                "look_up": None, "case": "not in [defaults]"}
               for name, why in presets.PER_SEAT.items()]
    child: list[dict] = []
    for name, spec in children.KEYS.items():
        case = "not on a fork" if name in children.FORK_UNUSED else None
        child.append(_key_json(name, spec, case))
    for name, spec in children.REPORT_KEYS.items():
        child.append(_key_json(f"report.{name}", spec, "in its report table"))
    for name, spec in children.TABLES.items():
        if name != "report":
            child.append(_key_json(name, spec, "in a seat's, a project's or [defaults]' "
                                   "child preset, not in a child of a child"))
    for name, spec in children.ROW_FORMS.items():
        child.append(_key_json(name, spec, "as a list, where a launch takes one"))
    child.append({"name": "ROW", "type": "row", "doc": "Any row of the child's harness or "
                  "the launcher's; a fork takes only rows a fork keeps its own, and "
                  + ", ".join(sorted(children.FORK_ROWS)) + ". No child runs on "
                  + ", ".join(sorted(children.NO_CHILDREN)) + ".", "default": None,
                  "values": None, "examples": None, "low": None, "high": None,
                  "items": None, "look_up": None, "case": None})
    rotation_keys = [_key_json(name, spec) for name, spec in rotation.KEYS.items()]
    for table in ("limit", "fork_base"):
        for name, spec in rotation.KEYS[table].keys.items():
            rotation_keys.append(_key_json(f"{table}.{name}", spec, f"in {table}"))
    plan = next(entry for entry in rotation_keys if entry["name"] == "limit.plan")
    plans, why = rotation.plan_values()
    plan["values"] = list(plans) if plans is not None else None
    plan["unlisted"] = why
    for name in rotation.IGNORED_FORK_BASE_KEYS:
        rotation_keys.append({"name": f"fork_base.{name}", "type": "any",
                              "doc": "Accepted and ignored, with a warning: a fork base "
                                     "has no count of jobs and no age.",
                              "default": None, "values": None, "examples": None,
                              "low": None, "high": None, "items": None, "look_up": None,
                              "case": "ignored"})
    return {"seat": [home, listed, child_table], "project": [listed, child_table],
            "defaults": [child_table, *refused], "child": child,
            "rotation": rotation_keys}


def _catalog_presets(args: argparse.Namespace) -> int:
    """`moxi launcher catalog presets`: each kind of preset's keys beside the rows."""
    keys = _preset_keys()
    if args.json:
        print(json.dumps(keys, indent=2))
        return codes.OK
    beside = {"seat": "every row of the seat's harness and every launcher row",
              "project": "every row of the preset's harness and every launcher row",
              "defaults": "every launcher row and every row of any harness",
              "child": None, "rotation": None}
    for kind, entries in keys.items():
        print(kind)
        if beside[kind]:
            print(f"  takes {beside[kind]} (moxi launcher catalog HARNESS), and:")
        for entry in entries:
            case = entry["case"] or ""
            print(f"  {entry['name']:<26} {case:<24} {entry['doc']}")
            facts = _facts(entry["type"], entry["values"], entry["examples"],
                           entry["default"], look_up=entry["look_up"], low=entry["low"],
                           high=entry["high"], unlisted=entry.get("unlisted"))
            if facts:
                print(f"      {facts}")
    return codes.OK


def _left_out(catalog, harness: str) -> list[str]:
    """The launcher rows no launch of the plain `harness` takes, on any of its targets,
    where the launcher group alone would list them as offered."""
    return [row.name for row in catalog.launcher()
            if catalog.describe(row)["offered"]
            and not catalog.describe(row, harness=harness)["offered"]]


# -- handoffs -----------------------------------------------------------------------------


def _handoff(args: argparse.Namespace, prog: str) -> int:
    from . import handoffs

    if args.what == "take":
        taken = handoffs.take(args.file, key=args.key)
        if args.json:
            print(_dump({"key": taken.key, "path": str(taken.path),
                         "folder": str(taken.handoff_dir), "request_id": taken.request_id}))
        else:
            print(f"took {taken.path} ({taken.key})")
        return codes.OK
    here = handoffs.current()
    if args.json:
        print(_dump({"key": here.key, "folder": str(here.handoff_dir),
                     "request_id": here.request_id}))
    else:
        print(here.handoff_dir)
    return codes.OK


def _handoffs(args: argparse.Namespace, prog: str) -> int:
    from . import handoffs

    if args.key is not None:
        key = handoffs.check_key(args.key)
        if key is None:
            print(f"{prog} handoffs: {args.key!r} can't be a handoff key; a key is "
                  "letters, digits, '.', '_' and '-'", file=sys.stderr)
            return codes.USAGE
        read = handoffs.handoff_dir_of_key(key)
        handoff_dir, launch = read.handoff_dir, read.launch
    else:
        here = handoffs.current(create=False)
        key, handoff_dir, launch = here.key, here.handoff_dir, None
    found = handoffs.handoffs(handoff_dir, key)
    waiting = {h.path for h in handoffs.unpicked(handoff_dir, key, _picked(key))}
    if args.json:
        shown = {"key": key, "folder": str(handoff_dir)}
        if args.key is not None:
            shown["launch"] = launch.request_id if launch is not None else None
        shown["handoffs"] = [{"path": str(h.path), "date": h.date,
                              "waiting": h.path in waiting} for h in found]
        print(_dump(shown))
        return codes.OK
    if args.key is not None:
        if launch is not None:
            print(f"reading {handoff_dir}, the handoff folder of {key}'s newest launch "
                  f"({launch.cwd})", file=sys.stderr)
        else:
            print(f"reading {handoff_dir}: {key} has no launch, so this directory's folder",
                  file=sys.stderr)
    if not found:
        print(f"no handoffs of {key} in {handoff_dir}", file=sys.stderr)
        return codes.OK
    for handoff in found:
        mark = "waiting" if handoff.path in waiting else "picked"
        print(f"{handoff.date}  {mark:<7}  {handoff.path}")
    return codes.OK


def _picked(key: str) -> list[str]:
    """The paths of `key`'s picked handoffs; none when the launch log was never made."""
    from . import store

    try:
        conn = store.connect(create=False)
    except core_store.StoreTooNew:
        raise
    except core_store.StoreError:
        return []
    try:
        return store.picked(conn, key)
    finally:
        conn.close()


# -- deliver ------------------------------------------------------------------------------


def _wait(args: argparse.Namespace, prog: str) -> int:
    from . import tick, waiter, wrapup

    lock = Path(args.db).parent / tick.LOCK_NAME

    def after(conn, request_id: str, detail: dict) -> None:
        tick.on_run_end(conn, request_id, detail, lock=lock)

    def watch(conn, request_id: str):
        return wrapup.watch(conn, request_id, lock=lock, slot=bool(args.slot))

    if args.slot:
        return tick.follow_slot(args.request_id, db=args.db, after=after, watch=watch)
    if not (args.log and args.cwd and args.argv):
        print(f"{prog} wait: a headless waiter needs --log, --cwd and --argv",
              file=sys.stderr)
        return codes.USAGE
    try:
        command = json.loads(args.argv)
    except ValueError:
        command = None
    if not isinstance(command, list) or not all(isinstance(w, str) for w in command):
        print(f"{prog} wait: --argv is not a JSON list of strings", file=sys.stderr)
        return codes.USAGE
    return waiter.run(args.request_id, db=args.db, log=args.log, cwd=args.cwd,
                      command=command, after=after, watch=watch)


def _serve(args: argparse.Namespace, prog: str) -> int:
    from . import serve

    return serve.main()


def _deliver(args: argparse.Namespace, prog: str) -> int:
    from . import first

    return first.deliver(args.request_id, pid=args.pid)


def _fire(args: argparse.Namespace, prog: str) -> int:
    from . import firing

    return firing.fire(args.invocation)


def _feed_child(args: argparse.Namespace, prog: str) -> int:
    from . import feed

    return feed.run(args.parent, args.child)


def _child(args: argparse.Namespace, prog: str) -> int:
    from . import firing

    if args.wait:
        return _child_wait(args, prog)
    if args.wait_s is not None:
        print(f"{prog} child: --wait-s goes with --wait", file=sys.stderr)
        return codes.USAGE
    if not args.name:
        print(f"{prog} child: name the child to fire, or --wait for this session's "
              "children", file=sys.stderr)
        return codes.USAGE
    try:
        invocation = firing.fire_one(args.name, prompt=args.text or "")
    except ValueError as exc:
        print(f"{prog} child: {exc}", file=sys.stderr)
        return codes.ERROR
    if invocation is None:
        print(f"child {args.name} queued for its running fork")
    else:
        print(f"child {args.name} fired: {invocation}")
    return codes.OK


def _child_wait(args: argparse.Namespace, prog: str) -> int:
    """`child --wait`: each child of this session as it stands once all have reported or
    ended, or the bound passed; 1 when the bound passed first."""
    from . import firing

    if args.name:
        print(f"{prog} child: --wait waits on every child this session fired, so it "
              "takes no name", file=sys.stderr)
        return codes.USAGE
    wait_s = firing.WAIT_S if args.wait_s is None else args.wait_s
    if wait_s < 0:
        print(f"{prog} child: --wait-s takes seconds, 0 or more", file=sys.stderr)
        return codes.USAGE
    try:
        states, done = firing.wait_children(wait_s=wait_s)
    except ValueError as exc:
        print(f"{prog} child: {exc}", file=sys.stderr)
        return codes.ERROR
    if not states:
        print("no child fired by name in this session")
    for name, state in states:
        print(f"{name}: queued for its running fork" if state == firing.QUEUED
              else f"{name}: {state}")
    if not done:
        print(f"the wait ended after {wait_s:g} s with children still running")
        return codes.ERROR
    return codes.OK


def _end_child(args: argparse.Namespace, prog: str) -> int:
    from . import firing

    return firing.end(args.request_id, report_deadline=args.report_deadline)


# -- acts on launched sessions --------------------------------------------------------------


def _said(result, args: argparse.Namespace, *, shown: bool = False) -> int:
    """Print a verb's result and return its exit code: with `--json` its data (the outcome
    word among it) on stdout; else its lines, on stdout when it exits 0 or `shown` (a
    verb that shows a thing, whose exit code reports on it) and on stderr otherwise."""
    if getattr(args, "json", False):
        print(_dump(dict(result.data)))
    else:
        out = sys.stdout if result.exit_code == codes.OK or shown else sys.stderr
        for line in result.lines:
            print(line, file=out)
    return result.exit_code


def _relaunch(args: argparse.Namespace, prog: str) -> int:
    from . import relaunch

    if args.status is not None:
        return _said(relaunch.status(args.status), args, shown=True)
    if args.stop is not None:
        return _said(relaunch.stop_run(args.stop), args)
    if args.from_record is not None:
        return _said(relaunch.from_record(args.from_record), args)
    if args.self:
        return _said(relaunch.arm_self(args.handoff, dry_run=args.dry_run), args)
    return _said(relaunch.call_director(args.target, handoff=args.handoff,
                                        dry_run=args.dry_run), args)


def _previous(args: argparse.Namespace, prog: str) -> int:
    from . import previous

    return _said(previous.of_caller(), args)


def _exit_session(args: argparse.Namespace, prog: str) -> int:
    from . import exits

    return _said(exits.exit_session(args.session_id, dry_run=args.dry_run), args)


def _listed(args: argparse.Namespace, result, key: str) -> int:
    """Print a list verb's result: with `--json` one JSON object per entry per line, as
    `log --json` prints; else one line per entry, or "no <key>" on stderr."""
    entries = result.data[key]
    if args.json:
        for entry in entries:
            print(json.dumps(entry, ensure_ascii=False, separators=(",", ":"), default=str))
        return result.exit_code
    if not entries:
        print(f"no {key}", file=sys.stderr)
        return result.exit_code
    for line in result.lines:
        print(line)
    return result.exit_code


def _exits(args: argparse.Namespace, prog: str) -> int:
    from . import exits

    bad = _bad_bounds(args, prog, "exits")
    if bad is not None:
        return bad
    return _listed(args, exits.exits(limit=args.limit, before=_before(args)), "exits")


def _sessions(args: argparse.Namespace, prog: str) -> int:
    from . import resume

    bad = _bad_bounds(args, prog, "sessions")
    if bad is not None:
        return bad
    return _listed(args, resume.sessions(limit=args.limit, before=_before(args)), "sessions")


def _resume(args: argparse.Namespace, prog: str) -> int:
    from . import catalog, resume

    if args.plain and (args.brief is not None or args.brief_file is not None):
        raise catalog.BadValue("plain", "--plain resumes with no first turn, and a brief "
                                        "was given",
                               "drop --plain to send the brief, or drop the brief")
    # A brief file is read against this directory, as a launch's is.
    brief_file = catalog.cli_path(args.brief_file) if args.brief_file is not None else None
    return _said(resume.resume(args.session_id, slot=args.slot, brief=args.brief,
                               brief_file=brief_file, plain=args.plain, warn=_warn,
                               from_cli=True), args)


def _clear_expired(args: argparse.Namespace, prog: str) -> int:
    from . import recycle

    return _said(recycle.clear_expired(args.session, dry_run=args.dry_run), args)


def _park(args: argparse.Namespace, prog: str) -> int:
    from . import park

    if args.wait_s is not None and args.wait_s < 0:
        print(f"{prog} park: --wait-s takes seconds, 0 or more", file=sys.stderr)
        return codes.USAGE
    return _said(park.park(wait_s=args.wait_s, dry_run=args.dry_run), args)


def _restore(args: argparse.Namespace, prog: str) -> int:
    from . import restore

    return _said(restore.restore(args.slots, dry_run=args.dry_run, warn=_warn), args)


def _unpark(args: argparse.Namespace, prog: str) -> int:
    from . import restore

    if bool(args.slots) == args.every:
        print(f"{prog} unpark: give the slots to unpark, or --all", file=sys.stderr)
        return codes.USAGE
    return _said(restore.unpark(args.slots, every=args.every), args)


def _fork(args: argparse.Namespace, prog: str) -> int:
    from . import fork

    return _said(fork.fork(
        args.session_id, target=args.target, slot=args.slot, brief=args.brief,
        brief_file=args.brief_file, handoff_to=args.handoff_to,
        warn_at=args.warn_at, wall_clock_s=args.wall_clock_s, warn=_warn), args)


def _keep_warm(args: argparse.Namespace, prog: str) -> int:
    from . import keepwarm

    if args.action is None:
        return _said(keepwarm.keep_warm(args.session, dry_run=args.dry_run), args)
    if args.action == "hold":
        return _said(keepwarm.hold(args.name), args)
    if args.action == "release":
        return _said(keepwarm.release(args.name), args)
    return _said(keepwarm.holds(), args)


def _allow(args: argparse.Namespace, prog: str) -> int:
    from . import allow

    asked = allow.steps_asked(on=args.on, off=args.off, add=args.add or (),
                              remove=args.remove or (), door=args.door)
    if args.request is not None:
        if asked:
            print(f"{prog} allow: --request takes no other flag but --said",
                  file=sys.stderr)
            return codes.USAGE
        return _said(allow.make_request(args.request, said=args.said), args)
    if args.said is not None:
        print(f"{prog} allow: --said goes with --request ID", file=sys.stderr)
        return codes.USAGE
    if not asked:
        print(f"{prog} allow: name a change: --on, --off, --add NAME, --remove NAME or "
              "--door DOOR", file=sys.stderr)
        return codes.USAGE
    return _said(allow.change(asked), args)


def _answer(args: argparse.Namespace, prog: str) -> int:
    from . import allow

    if args.said is not None:
        from . import approvals

        if args.words is not None:
            print(f"{prog} answer: --said and --words don't go together", file=sys.stderr)
            return codes.USAGE
        return _said(approvals.answer_said(args.request, args.word, args.said), args)
    return _said(allow.answer_at_terminal(args.request, args.word, words=args.words),
                 args)


def _declare(args: argparse.Namespace, prog: str) -> int:
    from . import declare

    return _said(declare.declare(args.name, owner=args.owner, kind=args.kind,
                                 approved=args.approved), args)


def _queue(args: argparse.Namespace, prog: str) -> int:
    from . import queue

    if args.action == "add":
        command_argv = tuple(args.argv or ())
        if command_argv[:1] == ("--",):
            command_argv = command_argv[1:]
        asked = queue.Asked(
            brief_file=args.brief_file, job_id=args.id, chain=args.chain,
            again=args.again, handoff_of=args.handoff_of, declaration=args.declaration,
            command=args.command, argv=command_argv, caller_cwd=os.getcwd(),
            urgent=args.urgent, level=args.level, rank=args.rank,
            round=args.round, step=args.step, stage=args.stage,
            **_settings_asked(args))
        return _said(queue.add(asked), args)
    if args.action == "replace":
        asked = queue.Asked(
            brief_file=args.brief_file, command=args.command,
            argv=tuple(args.argv or ()), caller_cwd=os.getcwd(), round=args.round,
            step=args.step, stage=args.stage, **_settings_asked(args))
        return _said(queue.replace(args.job, asked, fresh=args.fresh), args)
    if args.action == "tick":
        from . import tick

        done = tick.tick()
        return _said(queue.Said(done.lines, done.data, done.exit_code), args)
    if args.action == "list":
        from . import tick

        return _said(tick.listing(), args, shown=True)
    if args.action == "first":
        return _said(queue.move_first(args.jobs, clear=args.clear), args)
    if args.action == "show":
        return _said(queue.show(args.job), args, shown=True)
    if args.action == "hold":
        return _said(queue.hold(args.job, reason=args.reason), args)
    if args.action == "release":
        if args.room is not None:
            return _said(queue.release_room(args.room), args)
        return _said(queue.release(args.job), args)
    return _said(queue.remove(args.job, end=args.end), args)


def _watch(args: argparse.Namespace, prog: str) -> int:
    from . import queue, watch

    def to_stderr(line: str) -> None:
        print(line, file=sys.stderr)

    try:
        found = watch.run(dry_run=args.dry_run, say=to_stderr if args.json else print)
    except watch.WatchBusy as exc:
        return _said(queue.Said((str(exc),), {"outcome": "busy"}, exc.exit_code), args)
    return _said(queue.Said(tuple(watch.lines(found)), found.data(), found.exit_code),
                 args)


def _memory(args: argparse.Namespace, prog: str) -> int:
    from . import memory_warning

    try:
        record = memory_warning.read_record(memory_warning.record_path())
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"{prog} memory: could not read the saved memory record ({exc})", file=sys.stderr)
        return codes.ERROR
    if record.lines:
        print("\n".join(record.lines))
    else:
        print("No memory reading has been saved.")
    if record.last:
        print(f"\nLast shortage update:\n{record.last}")
    return codes.OK


def _scratch(args: argparse.Namespace, prog: str) -> int:
    from . import queue, scratch

    if args.action == "list":
        found = scratch.inspect()
        return _said(queue.Said(tuple(found.lines()), found.as_json(), codes.OK),
                     args, shown=True)
    try:
        found = scratch.sweep(include_owner_gone=args.owner_gone)
    except scratch.ScratchBusy as exc:
        return _said(queue.Said((str(exc),), {"outcome": "busy"}, exc.exit_code), args)
    return _said(queue.Said(tuple(found.lines()), found.as_json(), codes.OK), args)


# -- signins ------------------------------------------------------------------------------


def signins_report(harnesses: Sequence[str], *, remote: bool = False,
                   where: str = "this machine") -> dict:
    """Each harness's sign-in here, as `signins --json` prints it: the system and each
    reading. `remote` adds each harness's search folders after `PATH`, for a read asked
    from another machine."""
    from . import signin, targets

    env = dict(os.environ)
    readings = [signin.read(h, env, remote=remote, where=where) for h in harnesses]
    return {"system": targets.SYSTEM,
            "harnesses": [dict(r.as_dict(), line=signin.line(r)) for r in readings]}


def print_signins(report: Mapping, head: str) -> None:
    """`signins`' lines: `head`, then each harness's line and, under it, its fix."""
    print(f"{head}:")
    for item in report.get("harnesses", ()):
        print(f"  {item['line']}")
        if item.get("fix"):
            print(f"    {item['fix']}")


SYSTEM_WORDS = {"linux": "Linux", "macos": "macOS", "windows": "Windows"}


def _signins(args: argparse.Namespace, prog: str, *, remote: bool = False) -> int:
    from . import catalog

    unknown = [h for h in args.harness or () if h not in catalog.HARNESSES]
    if unknown:
        print(f"{prog} signins: there is no harness {unknown[0]!r}; the harnesses are "
              f"{', '.join(catalog.HARNESSES)}", file=sys.stderr)
        return codes.USAGE
    harnesses = tuple(dict.fromkeys(args.harness or catalog.HARNESSES))
    if getattr(args, "machine", None) is not None:
        return _signins_on(args, harnesses)
    from . import api

    report = signins_report(harnesses, remote=remote,
                            where="this machine" if not remote else api.here_name())
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
        return codes.OK
    print_signins(report, f"this machine ({SYSTEM_WORDS[report['system']]})")
    return codes.OK


def _signins_on(args: argparse.Namespace, harnesses: Sequence[str]) -> int:
    from . import remote

    found = remote.machine(args.machine)
    words = [word for h in harnesses for word in ("--harness", h)]
    answer = remote.exchange(found, "signins", words)
    report = answer.result if isinstance(answer.result, Mapping) else None
    if report is None:
        _print_answer(answer.out, answer.err)
        return answer.exit_code or codes.ERROR
    if args.json:
        print(json.dumps({**report, "machine": found.name}, ensure_ascii=False))
        return answer.exit_code
    system = SYSTEM_WORDS.get(str(report.get("system")), str(report.get("system")))
    print_signins(report, f"{found.name} ({system})")
    return answer.exit_code


def _state(args: argparse.Namespace, prog: str) -> int:
    from . import state

    if args.machine is not None:
        words = [*([args.session_id] if args.session_id else []),
                 *(["--json"] if args.json else [])]
        return _asked(args.machine, "show", words)
    return _said(state.show(args.session_id), args)


def _asked(name: str, verb: str, words: Sequence[str]) -> int:
    """Ask machine `name` the read `verb` with `words`, print its lines, and exit with its
    code."""
    from . import remote

    answer = remote.exchange(remote.machine(name), verb, words)
    _print_answer(answer.out, answer.err)
    return answer.exit_code


def _print_answer(out: Sequence[str], err: Sequence[str]) -> None:
    for line in err:
        print(line, file=sys.stderr)
    for line in out:
        print(line)


def _declaration_in(words: Sequence[str]) -> str | None:
    """The `--declaration` the words of `run --machine` give, read as
    `remote.run_words` reads it: before any `--`, the last one given; None for none."""
    end = words.index("--") if "--" in words else len(words)
    found = None
    at = 0
    while at < end:
        flag, eq, inline = words[at].partition("=")
        value = inline if eq else (words[at + 1] if at + 1 < end else None)
        if flag == "--declaration" and value:
            found = value
            at += 1 if eq else 2
            continue
        at += 1
    return found


def _said_in(words: Sequence[str]) -> tuple[str | None, list[str]]:
    """The `--said` the words of `run --machine` give, before any `--`, the last one
    given (None for none), and the words without it: it is never sent on."""
    end = words.index("--") if "--" in words else len(words)
    found, kept, at = None, [], 0
    while at < end:
        flag, eq, inline = words[at].partition("=")
        if flag == "--said" and (eq or at + 1 < end):
            found = inline if eq else words[at + 1]
            at += 1 if eq else 2
            continue
        kept.append(words[at])
        at += 1
    return found, kept + list(words[end:])


def _run_on(name: str, request_id: str | None, words: Sequence[str], prog: str) -> int:
    """`run --machine NAME`: the launch handed to the launcher there, after the same
    declaration checks `run` makes here."""
    from . import allow, api, declare_guard, queue

    try:
        declaration = _declaration_in(words)
        said, words = _said_in(words)
        for line in allow.before_run(declaration, said=said):
            print(line, file=sys.stderr)
        declare_guard.refuse_undeclared(declaration)
        if declaration is not None:
            queue.refuse_queued_declaration(declaration)
        done = api.launch_on(name, words, request_id=request_id)
    except _errors() as exc:
        return _refuse(prog, "run", exc)
    _print_answer(done.out, done.err)
    return done.exit_code


VERBS: dict[str, Callable[[argparse.Namespace, str], int]] = {
    # keep-sorted start
    "allow": _allow,
    "answer": _answer,
    "catalog": _catalog,
    "child": _child,
    "clear-expired": _clear_expired,
    "declare": _declare,
    "deliver": _deliver,
    "end-child": _end_child,
    "exit-session": _exit_session,
    "exits": _exits,
    "feed-child": _feed_child,
    "fire": _fire,
    "fork": _fork,
    "handoff": _handoff,
    "handoffs": _handoffs,
    "keep-warm": _keep_warm,
    "log": _log,
    "memory": _memory,
    "park": _park,
    "presets": _presets,
    "preview": _preview,
    "previous": _previous,
    "queue": _queue,
    "relaunch": _relaunch,
    "restore": _restore,
    "resume": _resume,
    "run": _run,
    "scratch": _scratch,
    "serve": _serve,
    "sessions": _sessions,
    "show": _state,
    "signins": _signins,
    "unpark": _unpark,
    "wait": _wait,
    "watch": _watch,
    # keep-sorted end
}


# -- the parser ---------------------------------------------------------------------------


def _launch_flags(parser: argparse.ArgumentParser) -> None:
    """The flags `run` and `preview` share: at most one preset, the posture override, and
    the rows left out."""
    preset = parser.add_mutually_exclusive_group()
    preset.add_argument("--seat", metavar="NAME", help="launch the seat NAME")
    preset.add_argument("--project-preset", metavar="NAME",
                        help="launch the project preset NAME")
    parser.add_argument("--off-posture", action="store_true",
                        help="allow a permission row that differs from your default")
    parser.add_argument("--leave-out", action="append", metavar="ROW",
                        help="leave the catalog row ROW out of this launch, whatever "
                             "[defaults] or the preset sets, or a child preset turned on "
                             "there as child.NAME; give it once per row")
    parser.add_argument("--child", action="append", metavar="NAME",
                        help="turn the child preset NAME on for this launch, with its "
                             "saved settings; give it once per child")
    _round_flags(parser)


def _round_flags(parser: argparse.ArgumentParser) -> None:
    """`--round`, `--step` and `--stage`, which `run`, `preview` and `queue add` share."""
    parser.add_argument("--round", metavar="PROJECT/SLUG",
                        help="launch for a step of this round: it runs in the step's "
                             "worktree or the round's folder, on its tier's model")
    parser.add_argument("--step", metavar="STEP", help="the round's step, with --round")
    parser.add_argument("--stage", metavar="B<n>",
                        help="the stage of a stage's step, with --round and --step")


LAUNCH_EPILOG = ("Any flag of the launcher's or the harness's catalog may follow; "
                 "moxi launcher catalog lists them. A flag the catalog does not know is "
                 "passed on to the harness, after one warning.")
#: `run --help`'s own line: where a slot launch goes.
RUN_EPILOG = (f"{LAUNCH_EPILOG} --target slot --slot N runs the session in slot N. A slot N "
              "that does not exist is refused (moxi slots create N makes it); a slot "
              "whose session is gone has that session made again just before the start; "
              "an occupied slot, or one held by another holder, a park's reservation "
              "among them, is refused. Without --slot it takes the lowest slot with no "
              "session running and no hold, else a new one.")


def build_parser(prog: str = "moxi launcher") -> argparse.ArgumentParser:
    """The parser of every verb. `run` and `preview` carry only the launcher's fixed flags
    here; the catalog's rows join them when the catalog is read."""
    parser = argparse.ArgumentParser(
        prog=prog, description="Launch a coding-agent session, act on the sessions launched, "
                               "and read what was launched.")
    verbs = parser.add_subparsers(dest="verb", metavar="VERB")
    verbs.required = True

    # A launch's flags are read again from `rest` against the catalog, so these two
    # parsers abbreviate nothing: `--project` must stay the catalog's, never become
    # `--project-preset`.
    run = verbs.add_parser("run", help="launch a session", allow_abbrev=False,
                           epilog=RUN_EPILOG,
                           description="Launch a session from at most one preset and the "
                                       "flags typed. Flags after -- go to the harness last.")
    _launch_flags(run)
    run.add_argument("--declaration", metavar="ID",
                     help="the id moxi launcher declare printed for this launch; a launch "
                          "takes one declaration, for the name it takes")
    run.add_argument("--said", metavar="WORDS",
                     help="with the allow list on, the user's yes to this declaration's "
                          "request as they gave it in this session, quoted exactly")

    preview = verbs.add_parser("preview", help="print what a launch would run",
                               allow_abbrev=False, epilog=LAUNCH_EPILOG,
                               description="Print the argv and environment a launch would "
                                           "use, and an estimate of what its agent reads "
                                           "at its start; starts nothing.")
    _launch_flags(preview)
    preview.add_argument("--json", action="store_true", help="print one JSON object")

    declare = verbs.add_parser(
        "declare", help="declare a launch before an agent launches another agent",
        description="Test the name a launch will take, check who owns the work, record "
                    "the answers and print the mark: run the launch with --declaration "
                    "ID.")
    declare.add_argument("name", metavar="NAME",
                         help="the name the launch takes: its comms identity (name or "
                              "name@scope), else its seat's name")
    declare.add_argument("--owner", required=True, metavar="OWNER",
                         help="the agent that already owns the work: a live comms name, "
                              "a seat or a name a launch has used; none when no one does")
    declare.add_argument("--kind", required=True, choices=("lead", "one-off"),
                         help="lead: a session that leads lasting work; one-off: a "
                              "session for one task a subagent can't do")
    declare.add_argument("--approved", metavar="POINTER",
                         help="where the name was agreed: comms:<id> or <session>@<UTC "
                              "time>; asked for a new name when declare.new_name is "
                              "approval")
    declare.add_argument("--json", action="store_true", help="print one JSON object")

    allow = verbs.add_parser(
        "allow", help="ask for a change of the launcher's allow list, or make one",
        description="Name a change of the allow list (allow.enabled, allow.agents, "
                    "allow.door). In an agent's process it records a request to the user "
                    "and changes nothing (exit 75); in yours it makes the change. "
                    "--request ID makes a change the user approved, once.")
    switch = allow.add_mutually_exclusive_group()
    switch.add_argument("--on", action="store_true", help="turn the list on")
    switch.add_argument("--off", action="store_true", help="turn the list off")
    allow.add_argument("--add", action="append", metavar="NAME",
                       help="add NAME (name or name@scope); give it once per name")
    allow.add_argument("--remove", action="append", metavar="NAME",
                       help="remove NAME; give it once per name")
    allow.add_argument("--door", metavar="DOOR",
                       help="send requests to DOOR: connector, terminal or a comms identity")
    allow.add_argument("--request", metavar="ID",
                       help="make the change request ID holds, once the user approved it")
    allow.add_argument("--said", metavar="WORDS",
                       help="with --request, the user's yes as they gave it in this "
                            "session, quoted exactly")
    allow.add_argument("--json", action="store_true", help="print one JSON object")

    answer = verbs.add_parser(
        "answer", help="answer a request at your own terminal",
        description="Record your own answer to a request the allow list made: a launch's, "
                    "a change's or a module's, asked or untold, whatever its door. An agent "
                    "the user gave a yes to a module's request in its session quotes it "
                    "with --said.")
    answer.add_argument("request", metavar="ID", help="the request's id")
    answer.add_argument("word", choices=("yes", "no"), help="yes or no")
    answer.add_argument("--words", metavar="TEXT",
                        help="the words to keep with the answer (else yes or no)")
    answer.add_argument("--said", metavar="WORDS",
                        help="for a module's request, the user's yes as they gave it in "
                             "this agent's session, quoted exactly")
    answer.add_argument("--json", action="store_true", help="print one JSON object")

    log = verbs.add_parser("log", help="list launches, newest first",
                           description="List launches from the launch log, newest first, or "
                                       "with --table the runs, exits, holds, "
                                       "declarations or the run queue's events.")
    log.add_argument("--table", choices=("launches", *TABLES), default="launches",
                     help="the table to list: launches (the default), runs, exits, "
                          "holds, declarations or queue (the run queue's events)")
    log.add_argument("--limit", type=int, metavar="N", help="list at most N launches")
    log.add_argument("--before", metavar="TIME",
                     help="list launches made before TIME (a time, such as 2026-11-08 7:12 PM)")
    log.add_argument("--json", action="store_true", help="print one JSON object per line")
    log.add_argument("--machine", metavar="NAME",
                     help="list the launches of the recorded machine NAME, asked over ssh")
    log.add_argument("--all-machines", action="store_true",
                     help="list the launches of this machine and every recorded machine "
                          "together, each row naming its machine")

    presets = verbs.add_parser("presets", help="list, show, check, set or remove the presets",
                               description="List, show or check seats, project presets "
                                           "and child presets in presets.toml, or set "
                                           "rows of one or remove it.",
                               epilog="set writes only the rows given, each value read as "
                                      "its row's type (a list as one TOML list), and "
                                      "makes the preset when the file lacks it; --unset "
                                      "removes a row with its line. The rest of the file "
                                      "is kept as it is. moxi launcher catalog lists the "
                                      "rows. set rotation NAME writes a run queue rotation "
                                      "entry: harness, in_rotation, preset, off_posture, "
                                      "max_running, accepts, target, and the limit rule as "
                                      "limit.plan=HARNESS, limit.marks='[...]', "
                                      "limit.wrap_marks='[...]', "
                                      "limit.when_unknown=wait|go, "
                                      "limit.min_usage_points_left=POINTS and "
                                      "limit.when_usage_points_unknown=wait|go.")
    presets.add_argument("action", nargs="?", choices=PRESET_ACTIONS, default="list",
                         help="list (the default), list child, show NAME, check, set "
                              "seat|project|child|rotation NAME ROW=VALUE ..., or remove "
                              "seat|project|child|rotation NAME")
    presets.add_argument("name", nargs="?", metavar="NAME",
                         help="the preset to show: a name, or seat.NAME, project.NAME or "
                              "rotation.NAME; for set and remove, the kind: seat, project, "
                              "child or rotation")
    presets.add_argument("rows", nargs="*", metavar="ROW=VALUE",
                         help="for set and remove, the preset's name; then, for set, each "
                              "row to set")
    presets.add_argument("--unset", action="append", metavar="ROW",
                         help="with set, remove the row ROW from the preset; give it once "
                              "per row")
    presets.add_argument("--project", metavar="KEY",
                         help="list the project's agents and the seat matching each")
    presets.add_argument("--json", action="store_true", help="print JSON")

    catalog = verbs.add_parser("catalog", help="list the flag rows this install offers",
                               description="List the flag rows offered on this install, "
                                           "each with its values, its shipped default and "
                                           "yours; with presets, the keys each kind of "
                                           "preset takes beside them.")
    catalog.add_argument("harness", nargs="?", metavar="HARNESS",
                         help="list only this harness's rows; presets lists the keys "
                              "each kind of preset takes beside the rows")
    catalog.add_argument("--json", action="store_true", help="print JSON")

    handoff = verbs.add_parser("handoff", help="print this session's handoff folder, or take "
                                               "a handoff",
                               description="dir prints the handoff folder for this "
                                           "session's key. take records a handoff as "
                                           "picked, so its seat's next start no longer "
                                           "points to it: FILE, or this session's waiting "
                                           "handoff.")
    handoff.add_argument("what", choices=("dir", "take"), help="dir or take")
    handoff.add_argument("file", nargs="?", metavar="FILE",
                         help="take: the handoff to take; this session's waiting one when "
                              "left out")
    handoff.add_argument("--key", metavar="KEY",
                         help="take: the key the handoff is filed under, when it is not "
                              "this session's")
    handoff.add_argument("--json", action="store_true", help="print JSON")

    handoffs = verbs.add_parser("handoffs", help="list a key's handoffs",
                                description="List a key's handoffs, newest first, and "
                                            "which still wait for their seat. The key is "
                                            "this session's unless --key names one.")
    handoffs.add_argument("--key", metavar="KEY",
                          help="list this key's handoffs, in the folder of its newest launch")
    handoffs.add_argument("--json", action="store_true", help="print JSON")

    deliver = verbs.add_parser("deliver", help="internal: send a launch's first turn",
                               description="Internal: wait for a launched session and send "
                                           "its first turn.")
    deliver.add_argument("request_id", metavar="REQUEST_ID", help="the launch's request id")
    deliver.add_argument("--pid", type=int, required=True, metavar="PID",
                         help="the pid the session runs as")
    fire = verbs.add_parser("fire", help="internal: launch a child a prompt fired",
                            description="Internal: launch the child of one firing and tell "
                                        "its parent how it went.")
    fire.add_argument("invocation", metavar="INVOCATION", help="the firing's invocation id")
    feed_child = verbs.add_parser(
        "feed-child", help="internal: feed a reporting child's running turn",
        description="Internal: steer queued prompts, asks and replies into a running "
                    "child, or fire queued work after it ends.")
    feed_child.add_argument("parent", metavar="PARENT_SESSION",
                            help="the parent session's id")
    feed_child.add_argument("child", metavar="CHILD", help="the child's running name")
    child = verbs.add_parser("child", help="fire one of this session's children",
                             description="Fire the child preset NAME, turned on for this "
                                         "session, now: it launches as its preset says and "
                                         "reports as it says. With --wait, wait instead "
                                         "until each child this session fired by name has "
                                         "reported or ended, and print each one's state.")
    child.add_argument("name", nargs="?", default="", help="the child preset's name")
    child.add_argument("text", nargs="?", default="", metavar="TEXT",
                       help="what the child is fired for, which its first turn holds "
                            "below its brief (a topic to recall, say)")
    child.add_argument("--wait", action="store_true",
                       help="wait on this session's children instead of firing one")
    child.add_argument("--wait-s", type=float, metavar="SECONDS",
                       help="with --wait, the most seconds to wait (default 300)")
    end_child = verbs.add_parser("end-child", help="internal: end a child session",
                                 description="Internal: revoke a child launch's granted "
                                             "sender and exit its session.")
    end_child.add_argument("request_id", metavar="REQUEST_ID",
                           help="the child launch's request id")
    end_child.add_argument("--report-deadline", type=float, metavar="UNIX_TIME",
                           help="first wait while the child's report is on its way to its "
                                "parent, at most until this Unix time in seconds")
    wait = verbs.add_parser("wait", help="internal: run a headless launch's harness and "
                                         "write its end",
                            description="Internal: the waiter of a headless launch. Start "
                                        "the harness, record it on the launch's row, wait "
                                        "for it to end and write that end; a queued run's "
                                        "waiter then settles its job. With --slot, wait "
                                        "on a queued slot run's session and settle its "
                                        "job when it ends.")
    wait.add_argument("request_id", metavar="REQUEST_ID", help="the launch's request id")
    wait.add_argument("--db", required=True, metavar="FILE", help="the launch log")
    wait.add_argument("--log", metavar="FILE", help="the launch's run log")
    wait.add_argument("--cwd", metavar="DIR", help="the harness's folder")
    wait.add_argument("--argv", metavar="JSON",
                      help="the harness's command and its arguments, as a JSON list")
    wait.add_argument("--slot", action="store_true",
                      help="wait on a queued slot run's session instead")
    verbs.add_parser("serve", help="internal: answer one request from another machine",
                     allow_abbrev=False,
                     description="Read one JSON request on stdin from another machine's "
                                 "launcher, acknowledge it and answer it on stdout.")
    _act_parsers(verbs)
    _signins_parser(verbs)
    return parser


def _act_parsers(verbs) -> None:
    """The parsers of the acts on launched sessions."""
    relaunch = verbs.add_parser(
        "relaunch", help="relaunch a session in its slot", allow_abbrev=False,
        description="Relaunch a session in its slot: this session with --self and a handoff "
                    "for the new one, or another as one of its directors, with a handoff "
                    "for its new session. --status shows a "
                    "run; --stop stops one; --from-record launches again the session of a "
                    "run that exited it and did not bring it back.")
    relaunch.add_argument("target", nargs="?", metavar="SESSION_ID|IDENTITY",
                          help="the session to relaunch as its director: its session id or "
                               "its comms name. The call follows the run for "
                               "relaunch.follow_s (300 s shipped): run it with a Bash "
                               "timeout of at least that plus 30 s")
    form = relaunch.add_mutually_exclusive_group()
    form.add_argument("--self", action="store_true",
                      help="arm a relaunch of the session this runs in")
    form.add_argument("--status", metavar="RUN", help="show the run RUN and its events")
    form.add_argument("--stop", metavar="RUN",
                      help="stop the run RUN: before the exit it ends stopped; from the exit "
                           "on, it ends after the relaunch is tried")
    form.add_argument("--from-record", metavar="RUN",
                      help="launch again the session the run RUN exited")
    relaunch.add_argument("--handoff", metavar="FILE",
                          help="the handoff the new session gets as its first turn: needed "
                               "with --self; optional on a director's call, which without it "
                               "carries the seat's newest handoff written since its session "
                               "began")
    relaunch.add_argument("--dry-run", action="store_true",
                          help="take the checks and write nothing; with --self and no "
                               "--handoff, say only whether this session can relaunch "
                               "itself and whether a run is open")
    relaunch.add_argument("--json", action="store_true", help="print one JSON object")

    exit_session = verbs.add_parser(
        "exit-session", help="exit a launched session", allow_abbrev=False,
        description="Exit a session the launcher launched, once it is quiet: Claude Code "
                    "through turns, its exit dialog answered too in a slot; Codex under "
                    "turns' Codex host by stopping the host. A plain harness's launch "
                    "(Grok) has no turns session: its process tree is ended at once, "
                    "TERM then KILL after 2 s.")
    exit_session.add_argument("session_id", metavar="SESSION_ID|REQUEST_ID",
                              help="the session to exit: its session id, or its launch's "
                                   "request id")
    exit_session.add_argument("--dry-run", action="store_true",
                              help="take the checks and the quiet read; exit nothing")
    exit_session.add_argument("--json", action="store_true", help="print one JSON object")

    for name, what in (("exits", "every exit tried, newest first"),
                       ("sessions", "past launches, newest first, and which can resume")):
        listing = verbs.add_parser(name, help=f"list {what}", allow_abbrev=False,
                                   description=f"List {what}.")
        listing.add_argument("--limit", type=int, metavar="N", help="list at most N")
        listing.add_argument("--before", metavar="TIME",
                             help="list those before TIME (a time, such as 2026-11-08 7:12 PM)")
        listing.add_argument("--json", action="store_true",
                             help="print one JSON object per line")

    resume = verbs.add_parser(
        "resume", help="launch a past session again, resumed", allow_abbrev=False,
        description="Launch a past session again, resumed, where it ran: its slot when "
                    "that can take it, else the lowest that can, or this terminal.")
    resume.add_argument("session_id", metavar="SESSION_ID", help="the session to resume")
    resume.add_argument("--slot", metavar="N", help="resume it in slot N instead")
    resume.add_argument("--brief", metavar="TEXT",
                        help="the brief, sent as the resumed session's first turn; a "
                             "resume of a go launch needs one, or --plain")
    resume.add_argument("--brief-file", metavar="FILE",
                        help="a file holding the brief, sent as the resumed session's "
                             "first turn")
    resume.add_argument("--plain", action="store_true",
                        help="resume with no first turn, a go launch too; takes no brief")

    clear = verbs.add_parser(
        "clear-expired", help="ask now whether each session that recycles on expiry is due",
        allow_abbrev=False,
        description="Make each live launch's own expiry ask, now, for every launch that "
                    "recycles on expiry: a clear launch is cleared when its cache is cold "
                    "and it is quiet; a compact launch is compacted inside its window before "
                    "the expiry, while its cache is warm and nothing is at work, once per "
                    "idle stretch, and outside the window ends with nothing done. Exit 1 "
                    "when an ask ended blocked, failed or unconfirmed.")
    clear.add_argument("--session", metavar="ID",
                       help="ask only of the launch whose current session is ID")
    clear.add_argument("--dry-run", action="store_true",
                       help="print each session's verdict and what a run would do; writes "
                            "nothing")
    clear.add_argument("--json", action="store_true", help="print one JSON object")

    previous = verbs.add_parser(
        "previous", help="print the session this session replaced", allow_abbrev=False,
        description="Print the session id this session replaced, as recorded in the "
                    "launch log. Exit 0 if there is no previous session or the log cannot "
                    "identify it. Run it from the session's own tool shell.")
    previous.add_argument("--json", action="store_true", help="print one JSON object")

    park = verbs.add_parser(
        "park", help="exit the sessions in slots and reserve their slots",
        allow_abbrev=False,
        description="Exit every launched session in a slot once it is quiet, record which "
                    "session was in which slot, and reserve those slots for moxi launcher "
                    "restore. A Codex session, and the session park runs in, are reserved "
                    "and left running.")
    park.add_argument("--wait-s", type=float, metavar="SECONDS",
                      help="how long to wait for each session to be quiet (park.wait_s, "
                           "300 by default)")
    park.add_argument("--dry-run", action="store_true",
                      help="say what park would do; write nothing")
    park.add_argument("--json", action="store_true", help="print one JSON object")

    restore = verbs.add_parser(
        "restore", help="bring parked sessions back into their slots", allow_abbrev=False,
        description="Resume each parked session in its reserved slot: every one, or those "
                    "of the slots named. Crashed slots found since are reserved first.")
    restore.add_argument("slots", nargs="*", type=int, metavar="SLOT",
                         help="restore only these slots")
    restore.add_argument("--dry-run", action="store_true",
                         help="say what restore would do; write nothing")
    restore.add_argument("--json", action="store_true", help="print one JSON object")

    unpark = verbs.add_parser(
        "unpark", help="give up parked slots without restoring them", allow_abbrev=False,
        description="Release the reservation of each slot named, or of every parked slot "
                    "with --all, and close its park entry. The session stays resumable by "
                    "moxi launcher resume.")
    unpark.add_argument("slots", nargs="*", type=int, metavar="SLOT",
                        help="the slots to give up")
    unpark.add_argument("--all", dest="every", action="store_true",
                        help="give up every parked slot")
    unpark.add_argument("--json", action="store_true", help="print one JSON object")

    fork = verbs.add_parser(
        "fork", help="start a new session from a copy of a session's conversation",
        allow_abbrev=False,
        description="Start a new session from a copy of a launched session's "
                    "conversation, live or not, with the rows that shape what the "
                    "harness sends copied from its launch and no comms name, brief or "
                    "posture; print the new session's id. The session forked goes on as "
                    "it was. A Codex session is forked by turns' Codex host, from "
                    "moxi-turns 0.2.6 on.")
    fork.add_argument("session_id", metavar="SESSION_ID", help="the session to fork")
    fork.add_argument("--target", choices=("terminal", "slot", "headless"),
                      default="terminal",
                      help="where the fork runs: this terminal, a slot, or headless")
    fork.add_argument("--slot", metavar="N",
                      help="with --target slot: the slot; the lowest free one when unset")
    fork_brief = fork.add_mutually_exclusive_group()
    fork_brief.add_argument("--brief", help="with --target headless: its first prompt")
    fork_brief.add_argument("--brief-file",
                            help="with --target headless: read its first prompt")
    fork.add_argument("--handoff-to", help="tell the fork where to write its hand-off")
    fork.add_argument("--warn-at", help="stamp this usage context warning mark")
    fork.add_argument("--wall-clock-s", type=int,
                      help="end the fork's process tree after this many seconds")
    fork.add_argument("--json", action="store_true", help="print one JSON object")

    keep_warm = verbs.add_parser(
        "keep-warm", help="ask keep-warm about a session now, or open, release or list "
                          "this session's holds", allow_abbrev=False,
        description="With --session, make the keep-warm ask of that session now; with "
                    "--dry-run alone, of every live launch keep-warm is on for. Or open, "
                    "release or list the named holds that keep this session's cache warm "
                    "while work it handed out is running.")
    keep_warm.add_argument("--session", metavar="ID", help="the session to ask about")
    keep_warm.add_argument("--dry-run", action="store_true",
                           help="print each session's verdict and what a run would do; "
                                "writes nothing")
    keep_warm.add_argument("--json", action="store_true", help="print one JSON object")
    actions = keep_warm.add_subparsers(dest="action", metavar="ACTION")
    for action, what in (("hold", "open the hold NAME"), ("release", "release the hold NAME")):
        one = actions.add_parser(action, help=what, allow_abbrev=False,
                                 description=what[0].upper() + what[1:] + ".")
        one.add_argument("name", metavar="NAME", help="the hold's name: the work it stands for")
        one.set_defaults(json=False)
    listed = actions.add_parser("holds", help="list the open holds", allow_abbrev=False,
                                description="List the open holds of this session's launch "
                                            "and the launches it replaced.")
    listed.add_argument("--json", action="store_true", help="print one JSON object")

    watch = verbs.add_parser(
        "watch", help="read whether the queue has stopped, a lead went cold, a "
                      "keep-warm cache can't be read, a launch runs on a model usage "
                      "can't price or is past its context safety limit, and tell each "
                      "once",
        allow_abbrev=False,
        description="Run one pass of the launcher's watch, as its timer does every 5 "
                    "minutes: tell the queue owner and watch.queue_stop_to when the queue "
                    "has stopped, and once more when it runs again, while "
                    "watch.queue_stop is on (as shipped); tell a round's lead whose "
                    "launched session went cold with work out, while watch.enabled is "
                    "on. Either way it tells a launch's directors "
                    "and the operator, once per spell, when keep-warm can't read its "
                    "session's cache on two passes running, its directors, else the "
                    "operator, once per "
                    "model, when its session runs on a model usage can't price, and "
                    "whoever leads it (a queued run's notify name, else its directors, "
                    "else the operator) once per rise, when its session is 10 points "
                    "past this machine's safety limit on context.")
    watch.add_argument("--dry-run", action="store_true",
                       help="read and print what would be told; write and send nothing")
    watch.add_argument("--json", action="store_true", help="print one JSON object")

    verbs.add_parser(
        "memory", help="show the last saved memory reading and shortage update",
        allow_abbrev=False,
        description="Show the memory timer's last saved reading and shortage update.")

    _queue_parsers(verbs)
    _scratch_parsers(verbs)

    state = verbs.add_parser(
        "show", help="show a launched session's state", allow_abbrev=False,
        description="Show a launched session's relaunch, recycle and keep-warm state, and "
                    "whether it needs a look. A launch with no session id is named by its "
                    "request id. With no SESSION_ID, this session's.")
    state.add_argument("session_id", nargs="?", metavar="SESSION_ID|REQUEST_ID",
                       help="the session: its session id, or its launch's request id (a "
                            "launch with no session id, such as a Grok launch, is named by "
                            "its request id); this one when left out")
    state.add_argument("--json", action="store_true", help="print one JSON object")
    state.add_argument("--machine", metavar="NAME",
                       help="show a session launched on the recorded machine NAME, asked "
                            "over ssh; give its session id or request id")


def _signins_parser(verbs) -> None:
    signins = verbs.add_parser(
        "signins", help="show whether each harness is installed and signed in",
        allow_abbrev=False,
        description="Read each harness's sign-in with its own status command, which "
                    "spends no model request: where its command was found, and whether "
                    "it is signed in.")
    signins.add_argument("--harness", action="append", metavar="H",
                         help="read only harness H; give it once per harness")
    signins.add_argument("--json", action="store_true", help="print one JSON object")
    signins.add_argument("--machine", metavar="NAME",
                         help="read the sign-ins of the recorded machine NAME, over ssh")


def _same(value: Any) -> Any:
    return value


def _given_list(value: Any) -> tuple:
    return tuple(value or ())


def _true_or_none(value: Any) -> bool | None:
    return True if value else None


def _false_or_none(value: Any) -> bool | None:
    return False if value else None


@dataclass(frozen=True)
class SettingFlag:
    """One flag of `queue add` that sets a job's setting. `queue replace` takes each of
    them too, one given replacing that setting; both parsers are built from
    `setting_flags`."""

    flag: str
    #: The `queue.Asked` field it fills.
    field: str
    #: `add_argument`'s keywords.
    options: Mapping[str, Any]
    #: The parsed value as `queue.Asked` takes it.
    read: Callable[[Any], Any] = _same

    @property
    def dest(self) -> str:
        return self.flag[2:].replace("-", "_")


def setting_flags() -> tuple[SettingFlag, ...]:
    """The settings flags of `queue add` and `queue replace`, in their help's order."""
    from . import rotation

    return (
        SettingFlag("--harness", "harness", {
            "metavar": "H[,H...]",
            "help": "the harnesses it may run on, in the order you prefer them, "
                    "comma-separated; or any (the default), every rotation entry"}),
        SettingFlag("--model", "model", {
            "metavar": "M", "help": "the model; needs a one-harness --harness"}),
        SettingFlag("--effort", "effort", {
            "metavar": "E", "help": "reasoning effort, as the catalog takes it"}),
        SettingFlag("--cwd", "cwd", {
            "metavar": "DIR", "help": "the working folder; default the preset's place"}),
        SettingFlag("--add-dir", "add_dir", {
            "metavar": "DIR", "action": "append",
            "help": "another folder the session may reach (repeatable)"}, _given_list),
        SettingFlag("--target", "target", {
            "metavar": "T", "help": "headless or slot; default the rotation entry's"}),
        SettingFlag("--work", "work", {
            "metavar": "W",
            "help": f"what kind of work it is: {', '.join(rotation.WORKS)}, or a name of "
                    "your own; default build"}),
        SettingFlag("--after", "after", {
            "metavar": "ID", "action": "append",
            "help": "launch only once that job ended done (repeatable)"}, _given_list),
        SettingFlag("--pre-merge", "pre_merge", {
            "metavar": "REF", "action": "append",
            "help": "merge these refs into the folder before the first run (repeatable); "
                    "a conflict is left for the job"}, _given_list),
        SettingFlag("--one-per", "one_per", {
            "metavar": "W",
            "help": "what one unfinished job holds: repo (the default) or folder"}),
        SettingFlag("--notify", "notify", {
            "metavar": "NAME", "help": "the comms name told of its end and a cut-off; "
                                       "one the job goes on from is kept, not sent; "
                                       "given, a job outside a round tells it of "
                                       "every end; default queue.notify_default"}),
        SettingFlag("--notify-on", "notify_on", {
            "metavar": "failed", "choices": ("failed",),
            "help": "tell the --notify name of a failure only; a done end goes to "
                    "the queue owner alone, while one is set, and a cut-off the job "
                    "goes on from to no one. A run past the context safety limit is "
                    "told of all the same"}),
        SettingFlag("--preset", "preset", {
            "metavar": "P",
            "help": "seat.NAME or project.NAME; default the rotation entry's"}),
        SettingFlag("--run-limit-s", "run_limit_s", {
            "metavar": "N", "type": int,
            "help": "seconds each turn may run before turns refuses its further tool "
                    "calls; 0 for no limit; below the run's wall clock"}),
        SettingFlag("--run-limit-calls", "run_limit_calls", {
            "metavar": "N", "type": int,
            "help": "tool calls each turn may make before turns refuses the rest; 0 for "
                    "no limit"}),
        SettingFlag("--max-budget-usd", "max_budget_usd", {
            "metavar": "N", "type": float,
            "help": "Claude's own dollar stop for a headless run"}),
        SettingFlag("--hand-in-root", "hand_in_root", {
            "metavar": "DIR",
            "help": "an existing folder a run past its queue stop may still write its .md "
                    "notes in; only for a build or fix job's rounds brief"}),
        SettingFlag("--stop-at-commit", "stop_at_commit", {
            "action": "store_true",
            "help": "hold a run to wrapping up from its first commit past its context "
                    "notice; only for a build or fix job's rounds brief"}, _true_or_none),
        SettingFlag("--keep-open", "keep_open", {
            "action": "store_true",
            "help": "a slot run stays open after its first turn, instead of its waiter "
                    "exiting it once the turn has ended"}, _true_or_none),
        SettingFlag("--wall-clock-s", "wall_clock_s", {
            "metavar": "N", "type": int,
            "help": "seconds each run may last, 60 to 86400, before its waiter ends it; "
                    "default its rotation entry's wall_clock_s"}),
        SettingFlag("--no-reuse", "reuse", {
            "action": "store_true",
            "help": "launch every run fresh: never fork a fork base, hold for one or count "
                    "toward building one"}, _false_or_none),
        SettingFlag("--watcher", "watcher", {
            "action": "store_true",
            "help": "with --command: the command only waits and reads (a file, a round's "
                    "state, a CI run) and then ends, with any further work in a job "
                    "queued --after it; it counts against queue.watchers_max while that "
                    "is above 0, and holds no folder place without --one-per"}, bool),
        SettingFlag("--counts-for", "counts_for", {
            "metavar": "BUILD",
            "help": "the build, as ROUND:STAGE, that usage counts its runs to, for a job "
                    "no round step or rounds brief line ties; it sets their label and "
                    "nothing else"}),
        SettingFlag("--base", "base_brief_file", {
            "metavar": "FILE",
            "help": "fork the base built from this base brief, shared with every job of "
                    "its work naming the same file; a run starts fresh while there is none "
                    "to fork"}),
    )


def _settings_asked(args: argparse.Namespace) -> dict[str, Any]:
    """The `queue.Asked` fields the settings flags in `args` give."""
    return {one.field: one.read(getattr(args, one.dest)) for one in setting_flags()}


def _scratch_parsers(verbs) -> None:
    """The parsers of `scratch` and its actions (`list` and `remove`)."""
    scratch_parser = verbs.add_parser(
        "scratch", help="list or sweep owned launch and queue scratch folders",
        allow_abbrev=False,
        description="List or remove ended launches' and queue jobs' owned scratch "
                    "folders under the launcher's cache directory.")
    actions = scratch_parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    listed = actions.add_parser(
        "list", help="list every folder under the scratch root and unfinished trash entries",
        allow_abbrev=False,
        description="List every folder under the launcher's scratch root with its owner, "
                    "state, when it becomes removable and the first check that keeps it, "
                    "and each unfinished trash entry.")
    listed.add_argument("--json", action="store_true", help="print one JSON object")
    remove = actions.add_parser(
        "remove", help="sweep removable scratch folders and retry unfinished trash entries",
        allow_abbrev=False,
        description="Run the scratch sweep now under the same checks and time limit as "
                    "the timer, and print what was removed and kept. Never takes a path.")
    remove.add_argument("--owner-gone", action="store_true",
                        help="also remove folders kept only because their owner row is "
                             "gone, after checking the place and marker again, waiting "
                             "for quiet, and confirming no process uses them")
    remove.add_argument("--json", action="store_true", help="print one JSON object")


def _queue_parsers(verbs) -> None:
    """The parsers of `queue` and its actions."""
    from . import rotation

    queue = verbs.add_parser(
        "queue", help="queue a launch, or show, order, replace, hold, release or "
                      "remove a queued job",
        allow_abbrev=False,
        description="The run queue: launches waiting their turn, started by the queue's "
                    "timer on a rotation entry with room.")
    actions = queue.add_subparsers(dest="action", metavar="ACTION", required=True)
    add = actions.add_parser(
        "add", help="queue an agent launch or command", allow_abbrev=False,
        description="Queue an agent launch, or with --command -- ARGV a command run as "
                    "given without a shell. The brief or argv and settings are kept beside "
                    "it. Every setting is checked now; a refusal writes nothing.")
    add.add_argument("--command", action="store_true",
                     help="queue the argv after -- as a command, with no shell")
    add.add_argument("--brief-file", metavar="FILE", help="the brief (required unless "
                     "--again copies one)")
    add.add_argument("--id", metavar="ID", help="the job's id: letters, digits, '.', '_' "
                     "and '-', not ending in '.' nor a Windows device name such as CON; "
                     "default the brief's file stem, then -<n>")
    for one in setting_flags():
        add.add_argument(one.flag, **one.options)
    add.add_argument("--chain", metavar="C", help="the chain name its notices carry; "
                     "default the job's id")
    _round_flags(add)
    add.add_argument("--again", metavar="JOB", help="copy an ended job's brief and "
                     "settings, then lay the flags given over them")
    add.add_argument("--handoff-of", metavar="JOB",
                     help="replace this unended fix job from its state: left hand-off "
                          "with a new job; a queued job that needs only a new brief "
                          "takes it in its own row with queue replace")
    add.add_argument("--declaration", metavar="ID",
                     help="accepted for compatibility but not used; the queue declares "
                          "each run for the lane that takes it")
    add.add_argument("--urgent", action="store_true",
                     help="mark the job urgent: it is taken ahead of every waiting job "
                          "of its level and rank that is not urgent; an --again copy of "
                          "it is urgent too")
    add.add_argument("--level", metavar="LEVEL",
                     help="the urgency level of a job with no build, one of rounds' "
                          "[levels] that takes jobs and doesn't ask; a build's job walks "
                          "at the build's level")
    add.add_argument("--rank", metavar="N", type=int,
                     help="the job's rank within its level, -99 to 99, higher first; "
                          "default 0")
    add.add_argument("--json", action="store_true", help="print one JSON object")
    add.add_argument("argv", nargs=argparse.REMAINDER, metavar="ARGV",
                     help="the command and its arguments after --")
    for action, what in (("tick", "run one tick now: settle ended runs, tell what they "
                                  "owe, and with the switch on launch what has room"),
                         ("list", "the rotation entries, then the jobs running, waiting "
                                  "and last ended")):
        one = actions.add_parser(action, help=what, allow_abbrev=False,
                                 description=what[0].upper() + what[1:] + ".")
        one.add_argument("--json", action="store_true", help="print one JSON object")
    first = actions.add_parser(
        "first", help="put the jobs named ahead of every other job of their level and "
                      "rank that waits, in the order given; --clear puts them back in "
                      "added order",
        allow_abbrev=False)
    first.add_argument("jobs", metavar="JOB", nargs="+",
                       help="the jobs' ids, in the order you want them")
    first.add_argument("--clear", action="store_true",
                       help="put each job named back in added order")
    first.add_argument("--json", action="store_true", help="print one JSON object")
    replace = actions.add_parser(
        "replace", help="give a queued job a new brief or argv and new settings in its "
                        "own row", allow_abbrev=False,
        description="Give a waiting, held or continuing job a new brief (or with "
                    "--command -- ARGV a new argv) and new settings in its own row: it "
                    "keeps its place, chain, urgency, rank, runs and state, and the jobs "
                    "waiting --after it. A settings flag given replaces that setting (an "
                    "--after list replaces the whole list); one not given keeps the "
                    "job's. Every setting is checked as queue add checks it; a refusal "
                    "writes nothing.")
    replace.add_argument("job", metavar="JOB", help="the job's id")
    replace.add_argument("--command", action="store_true",
                         help="the new argv after --, for a command job")
    replace.add_argument("--brief-file", metavar="FILE",
                         help="the new brief, for an agent job")
    for one in setting_flags():
        replace.add_argument(one.flag, **one.options)
    _round_flags(replace)
    replace.add_argument("--fresh", action="store_true",
                         help="start the job's next run from the new brief alone, without "
                              "the hand-off of an earlier run")
    replace.add_argument("--json", action="store_true", help="print one JSON object")
    for action, what in (("show", "show one job: settings, state, runs and events"),
                         ("hold", "hold a waiting job by hand"),
                         ("release", "let a held job go, start a re-queued job's run "
                                     "at the next tick, or clear an entry's quota hold"),
                         ("remove", "take a job out")):
        one = actions.add_parser(action, help=what, allow_abbrev=False,
                                 description=what[0].upper() + what[1:] + ".")
        if action == "release":
            one.add_argument("job", nargs="?", metavar="JOB", help="the job's id")
        else:
            one.add_argument("job", metavar="JOB", help="the job's id")
        if action == "hold":
            one.add_argument("--reason", metavar="TEXT", help="why it is held")
        if action == "remove":
            one.add_argument("--end", action="store_true",
                             help="end a running job's run first, then take it out")
        if action == "release":
            one.add_argument("--room", metavar="ENTRY",
                             help="clear the active quota-card hold for rotation ENTRY")
        one.add_argument("--json", action="store_true", help="print one JSON object")


def _check_relaunch(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse (exit 2) a relaunch that asks for none, or more than one, of its forms."""
    forms = [args.self, args.target is not None, args.status is not None,
             args.stop is not None, args.from_record is not None]
    if sum(forms) != 1:
        parser.error("relaunch takes one of --self --handoff FILE, a SESSION_ID or "
                     "IDENTITY, --status RUN, --stop RUN or --from-record RUN")
    if args.self and not args.handoff and not args.dry_run:
        parser.error("relaunch --self needs --handoff FILE, or --dry-run to ask only whether "
                     "this session can relaunch itself")
    if args.handoff and not (args.self or args.target is not None):
        parser.error("--handoff goes with --self or a SESSION_ID or IDENTITY")
    if args.dry_run and (args.status is not None or args.stop is not None
                         or args.from_record is not None):
        parser.error("--dry-run goes with --self or a SESSION_ID or IDENTITY")


def _check_presets(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse (exit 2) a `presets` action given words it doesn't take. For `set` and
    `remove`, move the kind to `kind`, the preset's name to `name` and the rows to
    `rows`, each `ROW=VALUE` once."""
    action = args.action
    if action not in PRESET_WRITES:
        if args.name is not None and action != "show" and not (
                action == "list" and args.name == "child"):
            parser.error(f"presets {action} takes no NAME")
        if action == "show" and args.name is None:
            parser.error("presets show needs a NAME")
        if args.rows:
            parser.error(f"unrecognized arguments: {' '.join(args.rows)}")
        if args.unset:
            parser.error("--unset goes with presets set")
        return
    kinds = ("seat", "project", "child", "rotation")
    if args.name not in kinds or not args.rows:
        parser.error(f"presets {action} needs seat, project, child or rotation, then the "
                     "preset's or entry's NAME")
    if args.project is not None:
        parser.error(f"presets {action} takes no --project")
    args.kind, args.name, args.rows = args.name, args.rows[0], args.rows[1:]
    if action == "remove" and (args.rows or args.unset):
        parser.error("presets remove takes the kind and the NAME only")
    seen: set[str] = set()
    for word in args.rows:
        row, is_set, _ = word.partition("=")
        if not is_set or not row:
            parser.error(f"presets set takes ROW=VALUE, not {word!r}")
        if row in seen:
            parser.error(f"presets set is given {row} twice")
        seen.add(row)


def _check_keep_warm(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse (exit 2) a keep-warm that mixes the ask's flags with a hold action, or a live
    ask that names no session."""
    if args.action is not None:
        if args.session is not None or args.dry_run:
            parser.error(f"keep-warm {args.action} takes no --session or --dry-run")
    elif args.session is None and not args.dry_run:
        parser.error("keep-warm needs --session ID, or --dry-run to ask about every "
                     "session, or one of hold, release or holds")


def _check_queue(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse a queue release that names both or neither of its targets."""
    if args.action == "release" and bool(args.job) == bool(args.room):
        parser.error("queue release takes a JOB or --room ENTRY, not both")


def parse(argv: Sequence[str] | None = None, *, prog: str = "moxi launcher"
          ) -> argparse.Namespace:
    """Parse `argv`. For `run` and `preview` what the parser does not know is kept, in
    order, as `rest`; any other verb refuses it (exit 2)."""
    parser = build_parser(prog)
    words = list(sys.argv[1:] if argv is None else argv)
    # `queue replace` takes JOB and its flags in any order; the words after the first
    # `--` are a command job's argv, kept as typed.
    command_argv = None
    if words[:2] == ["queue", "replace"] and "--" in words:
        cut = words.index("--")
        words, command_argv = words[:cut], words[cut + 1:]
    args, rest = parser.parse_known_args(words)
    if args.verb == "queue" and args.action == "replace":
        args.argv = command_argv
    if args.verb not in LAUNCH_VERBS and rest:
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    if args.verb == "presets":
        _check_presets(parser, args)
    if args.verb == "handoff" and args.what == "dir" and (args.file or args.key):
        parser.error("handoff dir takes no FILE or --key")
    if args.verb == "relaunch":
        _check_relaunch(parser, args)
    if args.verb == "keep-warm":
        _check_keep_warm(parser, args)
    if args.verb == "queue":
        _check_queue(parser, args)
    if args.verb == "log" and (args.machine is not None or args.all_machines):
        if args.machine is not None and args.all_machines:
            parser.error("log takes --machine NAME or --all-machines, not both")
        if args.table != "launches":
            parser.error("--machine and --all-machines go with no --table")
    if args.verb == "show" and args.machine is not None and args.session_id is None:
        parser.error(f"show --machine {args.machine} takes the session id or request id "
                     f"of a launch there; moxi launcher log --machine {args.machine} lists "
                     "them")
    args.rest = rest
    return args


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi launcher") -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    if words[:1] == ["run"]:
        from . import remote

        name, request_id, rest = remote.split_machine(words[1:])
        if name is not None:
            return _run_on(name, request_id, rest, prog)
        if request_id is not None:
            print(f"{prog} run: --request-id goes with --machine NAME", file=sys.stderr)
            return codes.USAGE
    if words[:2] == ["queue", "replace"]:
        from . import queue

        try:
            queue.refuse_replace_flags(words[2:words.index("--")] if "--" in words
                                       else words[2:])
        except queue.QueueRefused as exc:
            return _refuse(prog, "queue", exc)
    args = parse(words, prog=prog)
    try:
        return VERBS[args.verb](args, prog)
    except _errors() as exc:
        return _refuse(prog, args.verb, exc)


__all__ = [
    # keep-sorted start
    "LAUNCH_VERBS",
    "NoPreset",
    "PRESET_ACTIONS",
    "PRESET_WRITES",
    "SettingFlag",
    "TABLES",
    "VERBS",
    "build_parser",
    "command_line",
    "log_line",
    "main",
    "parse",
    "preview_json",
    "refusal_lines",
    "setting_flags",
    "table_line",
    # keep-sorted end
]
