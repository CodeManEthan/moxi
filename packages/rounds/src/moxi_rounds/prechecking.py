"""`precheck`: run one part of a build's pre-check at its tip, through the command the
project names, and record the part's result in the round's log.

A project turns the pre-check on in its check table with two command lines:
`precheck_run`, which runs one part, and `settings`, which reports the settings a part's
result holds under. rounds runs every part it records, and records a result only when
it is bound to a run rounds started.

**The run** (`precheck`), through the write path, with the round's lock held only to
read and to append:

1. Under the lock: the build of the stage is open; its repo's check table names
   `precheck_run` and `settings`; the build's merge-base with its target holds the
   commit `precheck_from` names, where the table names one (`applies`); the worktree
   was made on this machine, is there, has the build's branch checked out and holds
   nothing uncommitted; its recorded scratch folder is there or, when absent, is
   recreated empty with its marker. The tip `T` and the merge-base `B` of `T` and the
   target's head are read then, with every `precheck.ran` of the stage's current build
   at `T` under `B`.
2. With the lock released: the `settings` command runs in the worktree, stdin closed,
   under the table's `precheck_timeout_s`, else `SETTINGS_TIMEOUT_S`, and its last
   line, a JSON object, makes the settings and their fingerprint with this machine's
   name (`read_settings`, `fingerprint`). Of the
   parts read in step 1, those recorded under that fingerprint are kept (`kept`). A new
   run id is made (`places.new_build_id`). The `precheck_run` words run in the worktree,
   their placeholders filled as a check's are (`{workers}` with the check table's
   `precheck_workers`, else its `workers`), `{base}` with `B` and `{part}` with the
   part asked for, `next` when none is, or `wait` (`WAIT`) to read a part started
   detached. Their environment is the caller's less every `GIT_` variable and
   `gitreads.PASSED_ENV`, with `RUN_ENV` set to the run id over any value the caller
   held and `PYTEST_DEBUG_TEMPROOT` at a temp folder of the run's own (`check_temp`).
   Where the check table turns `skip_passed` on, `gitreads.PASSED_ENV` holds the build's
   line passes under the fingerprint, as a check hands them on (`checking.passing_runs`,
   read in step 1, and `checking.hand`); an empty list when none counts. On stdin each
   kept part is written as one JSON line (`handed`). stdout and stderr go to
   `precheck-<n>.log` in the scratch folder. The limit is the check table's `timeout_s`,
   else `checking.DEFAULT_TIMEOUT_S`. It takes no place of the machine's check lock: the
   caller may hold one for the part (`place`, `precheck_owed`), and the command then runs
   in it, sampled and with its tag, without ending what it leaves running.
3. The command prints one JSON object as its last line of stdout: `part` (the part's
   id, or null when nothing was owed), `run` (the run id the result was made under),
   `entry` (the part's result, of which rounds reads nothing), `owed` (how many parts
   are still owed, or their list) and `detached`. It exits 0 when the part passed or
   nothing was owed, 1 when the part failed or was cut, 2 when it couldn't run, and 3
   when the part runs on detached (under `wait`, when it still runs). On 3 the run's
   temp folder stays for the detached part, and a later command's sweep removes it once
   no process uses it.
4. Under the lock again: the tip must still be `T` and the worktree still clean, else
   nothing is recorded. A part's result, on exit 0 or 1, is appended as `precheck.ran`
   only when its `run` is this call's id; on exit 3 a part started detached with this
   call's id is appended as `precheck.started`. Under `wait`, an ended part's result
   is appended only when its `run` is the `run` of a `precheck.started` of that part
   at `T`, `B` and the fingerprint, and no `precheck.ran` carries that id already. A
   result with any other id, output that doesn't parse, and a `part` the call didn't
   name (or, under `wait`, didn't start) record nothing and refuse. A run the caller
   interrupts, and one past its limit, record nothing.

**A build checked elsewhere.** In a queue project whose builds are checked by CI or in a
cloud session (`checking.checked_elsewhere`), `precheck` runs parts chosen by
`check --if-due --early`. A plain call runs and records nothing and gives `PASSED`
with `not_needed` saying where the check runs.

**What a part is handed.** `kept` gives the `precheck.ran` events of a build at one tip
under one merge-base and one fingerprint, in the log's order; `handed` gives each one's
`entry` with `commit` and `base` set from the event. A later event of the same part
supersedes an earlier one for the command that judges them, not here: every event stays
in the log.
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import re
import shlex
import subprocess
import time
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from moxi import files, proc

from . import (builds, check_line, check_temp, checking, folders, gitreads, paths, places,
               write)
from . import settings as own
from . import state as states
from .errors import BadArgument, Refused, RoundsError, Unmet
from .gitreads import Git, GitError

#: The variable a part's command reads the run id from, set by rounds on that command.
RUN_ENV = "MOXI_ROUNDS_PRECHECK_RUN"
#: The record of a part's result.
RAN = "precheck.ran"
#: The record of a part rounds started that runs on detached.
STARTED = "precheck.started"
#: The name of a part's output file in the build's scratch folder, by its number.
OUTPUT = "precheck-{n}.log"
#: The time limit of the settings command, in seconds.
SETTINGS_TIMEOUT_S = 120.0
#: What `{part}` is filled with when no part is asked for: the first one owed.
NEXT = "next"
#: What `{part}` is filled with to read the part this worktree started detached.
WAIT = "wait"
#: The placeholder of the part in `precheck_run`.
PART_FIELD = "{part}"
#: How the part's command exits: the part passed (or nothing was owed), it failed or was
#: cut, it couldn't run, or it runs on detached.
PASSED, FAILED, NOT_RUN, DETACHED = 0, 1, 2, 3

_OUTPUT_NAME = re.compile(r"precheck-([0-9]+)\.log")


# -- the settings and their fingerprint ---------------------------------------------------

@dataclass(frozen=True)
class Settings:
    """What a part's result holds under: `settings`, this machine's name and the settings
    command's object as `{"machine": ..., "command": ...}`, and their `fingerprint`."""

    settings: dict
    fingerprint: str


def fingerprint(settings: Mapping) -> str:
    """The sha256, in hex, of `settings` as canonical JSON: keys sorted, no spaces."""
    text = json.dumps(settings, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def settings_of(command: Mapping, *, machine: str | None = None) -> Settings:
    """The settings of a run on `machine` (this machine, `places.host()`, when left out)
    whose settings command printed `command`, with their fingerprint."""
    found = {"machine": places.host() if machine is None else machine,
             "command": dict(command)}
    return Settings(found, fingerprint(found))


def read_settings(argv: Sequence[str], *, cwd: Path,
                  timeout_s: float = SETTINGS_TIMEOUT_S) -> Settings:
    """Run the settings command `argv` in `cwd`, stdin closed, with the caller's
    environment less every `GIT_` variable and `gitreads.PASSED_ENV`, and make the
    settings from the JSON object on its last line of stdout. Raises `Refused` when it
    can't be started, exits other than 0, runs past `timeout_s` or prints no object,
    naming its last stderr line. Its output is read as UTF-8, a byte that isn't
    becoming U+FFFD."""
    fix = (f"fix settings in the check table of the project, or run {shlex.join(argv)} "
           "in the worktree to see why")
    try:
        done = proc.run(list(argv), timeout_s=timeout_s, env=gitreads.git_env(), cwd=cwd,
                        stdin_data=b"")
    except subprocess.TimeoutExpired:
        raise Refused([Unmet(f"the check's settings could not be read: {shlex.join(argv)} "
                             f"ran past its limit of {timeout_s:g} s", fix)]) from None
    except OSError as exc:
        raise Refused([Unmet(f"the check's settings could not be read: {shlex.join(argv)} "
                             f"could not be started: {exc}", fix)]) from None
    found = last_object(_text(done.stdout))
    if done.returncode != 0 or found is None:
        how = (f"exit {done.returncode}" if done.returncode != 0
               else "its last line is no JSON object")
        said = last_line(_text(done.stderr))
        raise Refused([Unmet(f"the check's settings could not be read: {how}"
                             + (f": {said}" if said else ""), fix)])
    return settings_of(found)


def last_line(text: str | None) -> str:
    """The last line of `text` that holds anything, stripped; "" when none does."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def last_object(text: str | None) -> dict | None:
    """The JSON object on the last line of `text` that holds anything; None when that
    line is not one."""
    line = last_line(text)
    try:
        found = json.loads(line) if line else None
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


# -- which builds it applies to, and what a part is handed --------------------------------

def applies(git: Git, precheck_from: str | None, merge_base: str) -> bool:
    """Whether the pre-check applies to a build whose tip's merge-base with its target is
    `merge_base`: always when `precheck_from` is None, else when `precheck_from` is
    `merge_base` or one of its ancestors. Raises `RoundsError` when the repo has no
    commit `precheck_from`."""
    if precheck_from is None:
        return True
    if git.commit_of(precheck_from) != precheck_from:
        raise RoundsError("check.precheck_from names no commit of the repo",
                          "set check.precheck_from in the project's table to a commit "
                          "of the repo, written as its 40 hex digits")
    return git.is_ancestor(precheck_from, merge_base)


def kept(state: states.State, build: builds.Build, *, tip: str, merge_base: str,
         fingerprint: str | None = None) -> list[dict]:
    """The `precheck.ran` events of the build `build` (the stage's build commissioned at
    the log's line `build.n`) at `tip` under `merge_base`, in the log's order; with
    `fingerprint`, only those recorded under it."""
    return [event for event in _of_build(state, build, RAN)
            if event.get("commit") == tip and event.get("merge_base") == merge_base
            and (fingerprint is None or event.get("fingerprint") == fingerprint)]


def started(state: states.State, build: builds.Build, *, tip: str, merge_base: str,
            fingerprint: str, part: str) -> list[dict]:
    """The `precheck.started` events of the build `build` for `part` at `tip` under
    `merge_base` and `fingerprint`, in the log's order."""
    return [event for event in _of_build(state, build, STARTED)
            if event.get("commit") == tip and event.get("merge_base") == merge_base
            and event.get("fingerprint") == fingerprint and event.get("part") == part]


def runs_on(state: states.State, build: builds.Build, *, tip: str,
            merge_base: str) -> bool:
    """Whether a part rounds started detached for the build `build` at `tip` under
    `merge_base` has no result recorded."""
    ended = {event.get("run") for event in _of_build(state, build, RAN)}
    return any(event.get("commit") == tip and event.get("merge_base") == merge_base
               and event.get("run") not in ended
               for event in _of_build(state, build, STARTED))


def handed(events: Iterable[Mapping]) -> list[dict]:
    """What a part's command is handed for each `precheck.ran` of `events`: the event's
    `entry`, with `commit` and `base` set from the event's `commit` and `merge_base`."""
    found = []
    for event in events:
        entry = event.get("entry")
        found.append({**(entry if isinstance(entry, Mapping) else {}),
                      "commit": event.get("commit"), "base": event.get("merge_base")})
    return found


def stdin_of(entries: Iterable[Mapping]) -> str:
    """The parts `entries` as a command's stdin: one JSON object a line."""
    return "".join(json.dumps(one, sort_keys=True) + "\n" for one in entries)


def _of_build(state: states.State, build: builds.Build, kind: str) -> list[dict]:
    return [event for event in state.history
            if event.get("type") == kind and event.get("stage") == build.stage
            and event.get("build") == build.n]


# -- the run -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Ran:
    """What `precheck` did: the round's `name`, the `stage`, the tip (`commit`), the
    command's `exit_code`, the `part` it named (None when nothing was owed), how many
    parts are still `owed`, whether the part runs on `detached`, the command's own
    `lines` (its stdout but the object), the last line of its stderr (`said`), the
    `output` file, and the event `recorded`, None when nothing was; `already` when the
    result read is one recorded before; `not_needed`, where the build is checked
    elsewhere, where its check runs, and nothing else was read."""

    name: str
    stage: str
    commit: str
    exit_code: int
    part: str | None
    owed: int
    detached: bool
    lines: tuple[str, ...]
    output: Path
    said: str = ""
    recorded: dict | None = None
    already: bool = False
    failed: tuple = ()
    entry: dict = field(default_factory=dict)
    not_needed: str | None = None

    @property
    def again(self) -> str:
        return f"moxi rounds precheck {self.name} {self.stage}"


@dataclass
class _Look:
    unmet: list[Unmet]
    build: builds.Build | None = None
    worktree: Path | None = None
    scratch: Path | None = None
    tip: str | None = None
    merge_base: str | None = None
    run_words: list[str] | None = None
    settings_words: list[str] | None = None
    settings_timeout_s: float | None = None
    timeout_s: float | None = None
    values: dict | None = None
    recorded: list[dict] = field(default_factory=list)
    passing: tuple[dict, ...] | None = None
    root: Path | None = None
    scratch_line: str = ""


@dataclass(frozen=True)
class _Result:
    argv: list[str]
    exit_code: int
    duration_s: float
    output: Path
    stdout: str
    stderr: str
    run: str
    settings: Settings


def precheck(name: str, stage: str, *, by: str, part: str | None = None,
             wait: bool = False, settings=None, wait_s: float = write.WAIT_S,
             at: str | None = None, env=None,
             place: check_line.Taken | None = None, early: bool = False) -> Ran:
    """Run one part of the pre-check of the build of `stage` in the round `name` at its
    tip, and record its result: `part`, the part's id, else the first one owed; with
    `wait`, read the part this worktree started detached instead. `settings` is what
    `settings.load()` gives, read now when left out. It takes no place of the machine's
    check lock itself: `place`, when given, is one the caller holds for this part, and
    the part's command runs in it as a check's does, sampled and with its tag, but what
    it leaves running is left so. `early` lets the caller run or wait for a part it
    chose for `check --if-due --early`, even for a build checked elsewhere.

    Raises `BadArgument` for no stage, and for `part` with `wait`; what `folders.home`
    raises for a round that can't be found; and `Refused` with every condition that
    does not hold before the run, with a settings read that fails, with a run past its
    limit, with what changed during the run, and with a result rounds does not record
    (output that doesn't parse, a part not asked for or not started, a run id that is
    not this call's or a started part's), in which case nothing is recorded."""
    if not isinstance(stage, str) or not stage.strip():
        raise BadArgument("no stage is named, so no build is known to pre-check",
                          f"moxi rounds precheck {name} B<n>, or run moxi rounds precheck "
                          "in the build's worktree")
    if wait and part is not None:
        raise BadArgument("--wait reads the part started detached, and --part runs a part",
                          "give one of them")
    if part is not None and (not part.strip() or part in (NEXT, WAIT)):
        raise BadArgument(f"{part!r} is no part's id",
                          "name a part as the pre-check prints it, or leave --part out "
                          "for the first one owed")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    again = f"moxi rounds precheck {name} {stage}"
    asked = WAIT if wait else (part or NEXT)
    first: list[_Look] = []
    where = write.Where(home.project, home.rounds_dir, slug)
    build = builds.current(write.look(where, wait_s=wait_s, env=env).state, stage)
    if (not early and build is not None and build.ended is None
            and checking.checked_elsewhere(settings, build.repo)):
        how = ("by CI" if checking.by_ci(settings, build.repo)
               else "in a cloud session")
        return Ran(name=name, stage=stage, commit="", exit_code=PASSED, part=None, owed=0,
                   detached=False, lines=(), output=Path(),
                   not_needed=f"its check runs {how}")

    def gate(view):
        found = _look(view, name=name, stage=stage, settings=settings, again=again)
        first.append(found)
        return found.unmet

    def act(view):
        return _run(first[-1], asked, env=env, place=place)

    def event(view, result: _Result):
        return _event(view, first[-1], result, name=name, stage=stage, asked=asked,
                      again=again, outcome=outcome)

    outcome: list[Ran] = []
    written = write.record(where, by=by, gates=[gate], act=act, event=event, long_act=True,
                           wait_s=wait_s, at=at, env=env)
    done = outcome[-1]
    if written.events:
        return dataclasses.replace(done, recorded=written.events[-1],
                                   failed=written.failed)
    return done


def _look(view, *, name: str, stage: str, settings, again: str) -> _Look:
    found = _Look(unmet=[])
    state = view.state
    show = f"moxi rounds show {name}"
    build = builds.current(state, stage)
    if build is None or build.ended is not None or state.status != states.OPEN:
        how = ("was never commissioned" if build is None
               else f"has no open build: its last one is {build.ended}"
               if build.ended is not None else "is in a round that has ended")
        found.unmet.append(Unmet(f"{stage} of {name} {how}, so there is nothing to "
                                 "pre-check", show))
        return found
    found.build = build
    table = own.build_setting(settings, build.repo, "check")
    table = table if isinstance(table, Mapping) else {}
    if not isinstance(table.get("precheck_run"), str) or not isinstance(
            table.get("settings"), str):
        found.unmet.append(Unmet(
            f"{build.repo} names no pre-check: its check table has no precheck_run and "
            "settings",
            f'set precheck_run = "..." and settings = "..." in the check of '
            f"[projects.{build.repo}] of {paths.LAYOUT.config_file()}"))
        return found
    found.run_words = own.fill_precheck(shlex.split(table["precheck_run"]), table)
    found.settings_words = shlex.split(table["settings"])
    found.timeout_s = float(table.get("timeout_s") or checking.DEFAULT_TIMEOUT_S)
    found.settings_timeout_s = float(table.get("precheck_timeout_s") or SETTINGS_TIMEOUT_S)
    commissioned = checking.commission_of(state, build)
    worktree = Path(places.expand_home(commissioned.get("worktree") or ""))
    scratch = Path(places.expand_home(commissioned.get("scratch") or ""))
    host = commissioned.get("host")
    if not places.made_here(commissioned, unrecorded_is_here=True):
        found.unmet.append(Unmet(
            f"the worktree of {stage} was made on {host}, and the pre-check runs in it "
            "there", f"run moxi rounds precheck on {host}"))
        return found
    if not commissioned.get("worktree") or not worktree.is_dir():
        found.unmet.append(Unmet(f"the worktree {worktree} of {stage} is not there", show))
        return found
    from . import commissioning

    found.scratch_line = commissioning._restore_scratch(
        commissioned, scratch, name=name, stage=stage, repo=build.repo,
        branch=build.branch, again=again)
    if not commissioned.get("scratch") or not scratch.is_dir():
        found.unmet.append(Unmet(
            f"the scratch folder {scratch} of {stage}, where a part's output goes, is not "
            "there", show))
    found.worktree, found.scratch = worktree, scratch
    try:
        _key, root = folders.root(build.repo)
    except RoundsError as exc:
        found.unmet.append(Unmet(exc.reason, exc.fix or "moxi projects list"))
        return found
    try:
        _read_git(found, Git(root), build, precheck_from=table.get("precheck_from"),
                  name=name, stage=stage)
    except RoundsError as exc:
        found.unmet.append(Unmet(exc.reason, exc.fix or again))
        return found
    if found.tip is not None and found.merge_base is not None:
        found.values = checking.values(name, build, root=root, tip=found.tip)
        found.recorded = kept(state, build, tip=found.tip, merge_base=found.merge_base)
        if checking.skip_passed(settings, build.repo):
            found.passing = tuple(checking.passing_runs(state, stage))
            found.root = Path(root)
    return found


def _read_git(found: _Look, git: Git, build: builds.Build, *, precheck_from: str | None,
              name: str, stage: str) -> None:
    worktree = found.worktree
    here = Git(worktree)
    checked = here.checked_out()
    if checked != build.branch:
        found.unmet.append(Unmet(
            f"the worktree {worktree} has {checked or 'a detached head'} checked out, not "
            f"{build.branch}, the branch of {stage}",
            f"git -C {shlex.quote(str(worktree))} switch {shlex.quote(build.branch)}"))
    if here.has_changes():
        found.unmet.append(Unmet(
            f"the worktree {worktree} holds changes not committed, and a pre-check part "
            "runs on a commit", "commit them, or put them away, then run it again"))
    tip = git.branch(build.branch)
    if tip is None:
        found.unmet.append(Unmet(f"the branch {build.branch} of {stage} is not in "
                                 f"{build.repo}", f"moxi rounds show {name}"))
        return
    target_head = git.branch(build.target)
    bases = () if target_head is None else git.merge_bases(tip, target_head)
    found.tip = tip
    if len(bases) != 1:
        found.unmet.append(Unmet(
            f"the merge-base of {stage}'s tip and {build.target} is not one commit, and "
            "the pre-check runs against it",
            f"merge {build.target} into the branch, then moxi rounds precheck {name} "
            f"{stage}"))
        return
    found.merge_base = bases[0]
    if not applies(git, precheck_from, found.merge_base):
        found.unmet.append(Unmet(
            "the pre-check does not apply to this build: its merge-base is before "
            "check.precheck_from",
            f"merge {build.target} into the branch to bring the pre-check in, or run "
            f"moxi rounds check {name} {stage} as before"))


def _run(found: _Look, asked: str, *, env=None,
         place: check_line.Taken | None = None) -> _Result:
    """Read the settings, then run the part's command with the parts kept under their
    fingerprint on stdin, a new run id in `RUN_ENV` and, where the build's line passes
    are handed on, their list under that fingerprint in `gitreads.PASSED_ENV`. It runs
    with a temp folder of its own, left in place when the part runs on detached."""
    read = read_settings(found.settings_words, cwd=found.worktree,
                         timeout_s=found.settings_timeout_s)
    handing = handed(one for one in found.recorded
                     if one.get("fingerprint") == read.fingerprint)
    run = places.new_build_id()
    argv = fill(checking.fill_base(checking.fill(found.run_words, found.values),
                                   found.merge_base), asked)
    output = _output_file(found.scratch)
    handing_env = gitreads.git_env()
    if found.passing is not None:
        handing_env = checking.hand(found.passing, read, root=found.root,
                                    key=found.build.repo, tip=found.tip,
                                    base=found.merge_base, env=env).env()
    handing_env[RUN_ENV] = run
    fix = (f"fix precheck_run in the check table of [projects.{found.build.repo}], or "
           f"run {shlex.join(argv)} in the worktree to see why")
    try:
        with _in_place(place, output=output, cwd=found.worktree) as held, \
                check_temp.held(handing_env, about={
                    "argv": argv, "cwd": str(found.worktree),
                    "output": str(output)}) as temp:
            started_at = time.monotonic()
            try:
                done = proc.run(argv, timeout_s=found.timeout_s, env=temp.env,
                                cwd=found.worktree,
                                stdin_data=stdin_of(handing).encode("utf-8"),
                                first_signal="SIGINT",
                                grace_s=checking.GRACE_S, **held.options)
            except subprocess.TimeoutExpired:
                temp.ended(None)
                raise
            duration_s = round(time.monotonic() - started_at, 3)
            temp.ended(done.returncode, detached=done.returncode == DETACHED)
            held.ended(done.returncode)
    except subprocess.TimeoutExpired as exc:
        _write_output(output, exc.output, exc.stderr)
        raise Refused([Unmet(
            f"the pre-check part ran past its limit of {found.timeout_s:g} s, so nothing "
            f"is recorded; its output is in {output}", fix)]) from None
    except OSError as exc:
        raise Refused([Unmet(f"the pre-check part could not be started: {exc}", fix)]
                      ) from None
    _write_output(output, done.stdout, done.stderr)
    return _Result(argv=argv, exit_code=done.returncode, duration_s=duration_s,
                   output=output, stdout=_text(done.stdout), stderr=_text(done.stderr),
                   run=run, settings=read)


class _NoPlace:
    """A part's command that runs in no place of the check line."""

    options: Mapping = {}

    def ended(self, code: int) -> None:
        pass


class _InPlace:
    """A part's command that runs in the place `taken`, its memory read into `sampled`:
    the `options` `moxi.proc.run` runs it with."""

    def __init__(self, taken: check_line.Taken, sampled: check_line.Sampled):
        self.options = {"tag": taken.tag,
                        "on_start": functools.partial(check_line.name_first, taken.path)}
        self._sampled = sampled

    def ended(self, code: int) -> None:
        """A part that runs on detached left the tree that was sampled, so what was read
        is not its peak."""
        if code == DETACHED:
            self._sampled.unrecorded = "the part runs on detached"


@contextmanager
def _in_place(place: check_line.Taken | None, *, output: Path,
              cwd: Path) -> Iterator[_NoPlace | _InPlace]:
    """Run a part's command in `place` for the block: its holder record names the output
    and the folder, and holds its memory as sampled (`check_line.sampling`)."""
    if place is None:
        yield _NoPlace()
        return
    check_line.update_holder(place.path, output=str(output), cwd=str(cwd))
    with check_line.sampling(place.path, peak_runs=place.limits.peak_runs) as sampled:
        yield _InPlace(place, sampled)


def fill(words: Sequence[str], part: str) -> list[str]:
    """`words` with `{part}` replaced by `part`."""
    return [str(word).replace(PART_FIELD, part) for word in words]


def _output_file(scratch: Path) -> Path:
    """The part's output file in the scratch folder: `precheck-<n>.log`, `n` one above
    the highest of the files there."""
    taken = [int(match.group(1)) for one in scratch.iterdir()
             if (match := _OUTPUT_NAME.fullmatch(one.name))]
    return scratch / OUTPUT.format(n=max(taken, default=0) + 1)


def _text(said: bytes | str | None) -> str:
    """What a command wrote, as text: bytes are read as UTF-8, a byte that isn't (a
    Windows code page's dash) becoming U+FFFD."""
    if isinstance(said, bytes):
        return said.decode("utf-8", "replace")
    return said or ""


def _owed(found: Mapping | None) -> int:
    """How many parts the command's object says are still owed: its `owed`, a count or
    the list of them; 0 when it says neither."""
    owed = (found or {}).get("owed")
    if isinstance(owed, list):
        return len(owed)
    if isinstance(owed, int) and not isinstance(owed, bool) and owed >= 0:
        return owed
    return 0


def _write_output(output: Path, stdout, stderr) -> None:
    out, err = _text(stdout), _text(stderr)
    files.atomic_write(output, out + ("" if not err or out.endswith("\n") or not out
                                      else "\n") + err)


def _event(view, before: _Look, result: _Result, *, name: str, stage: str, asked: str,
           again: str, outcome: list) -> write.Entry | None:
    moved = _moved(before, again=again)
    if moved:
        raise Refused(moved)
    code = result.exit_code
    found = last_object(result.stdout)
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    if found is not None:
        lines.pop()
    unread = Unmet(
        "the pre-check part could not be read"
        + (f": {last_line(result.stderr)}" if last_line(result.stderr) else ""),
        f"fix precheck_run in the check table of [projects.{before.build.repo}], or look "
        f"at {result.output}")

    def ran(**more) -> Ran:
        made = Ran(name=name, stage=stage, commit=before.tip, exit_code=code,
                   part=found.get("part") if found else None,
                   owed=_owed(found),
                   detached=bool(found and found.get("detached")),
                   lines=tuple(([before.scratch_line] if before.scratch_line else [])
                               + lines),
                   said=last_line(result.stderr), output=result.output,
                   entry=found.get("entry") if found and isinstance(
                       found.get("entry"), dict) else {}, **more)
        outcome.append(made)
        return made

    if code == NOT_RUN:
        ran()
        return None
    if code not in (PASSED, FAILED, DETACHED) or found is None:
        raise Refused([unread])
    part = found.get("part")
    if part is None:
        if code != PASSED or asked == WAIT:
            raise Refused([unread])
        ran()
        return None
    if not isinstance(part, str) or asked not in (NEXT, WAIT) and part != asked:
        raise Refused([unread])
    entry = found.get("entry")
    if code != DETACHED and not isinstance(entry, dict):
        raise Refused([unread])
    build, settings = before.build, result.settings
    if asked == WAIT:
        runs = {one.get("run") for one in started(
            view.state, build, tip=before.tip, merge_base=before.merge_base,
            fingerprint=settings.fingerprint, part=part)}
        if not runs:
            raise Refused([unread])
        if found.get("run") not in runs:
            raise Refused([Unmet(f"the result in the worktree is not the run rounds "
                                 f"started for {part}", f"start it again with {again}")])
        if code == DETACHED:
            ran()
            return None
        if any(one.get("run") == found["run"] for one in _of_build(view.state, build, RAN)):
            ran(already=True)
            return None
    elif found.get("run") != result.run:
        raise Refused([Unmet(
            f"the result the pre-check part printed for {part} is not the run rounds "
            "started in this call, so nothing is recorded", f"run it again with {again}")])
    ran()
    common = {"stage": stage, "build": build.n, "commit": before.tip,
              "merge_base": before.merge_base, "part": part, "run": found["run"],
              "fingerprint": settings.fingerprint}
    if code == DETACHED:
        return write.Entry(STARTED, common)
    return write.Entry(RAN, {
        **common, "argv": checking.recorded_argv(result.argv), "exit_code": code,
        "duration_s": result.duration_s, "output": places.contract_home(result.output),
        "settings": settings.settings, "entry": entry})


def _moved(before: _Look, *, again: str) -> list[Unmet]:
    """What changed in the worktree while the part ran: the tip, or anything
    uncommitted. Empty when neither did."""
    try:
        now = checking.read_tip(before.worktree, before.build.branch)
    except GitError as exc:
        return [Unmet(f"the worktree {before.worktree} can't be read after the part ran, "
                      f"so nothing is recorded: {exc.reason}", again)]
    unmet = []
    if now.tip != before.tip:
        unmet.append(Unmet(
            f"the tip of {before.build.branch} moved from {before.tip[:12]} to "
            f"{(now.tip or 'nothing')[:12]} while the pre-check part ran, so nothing is "
            "recorded: the commit that ran is not known", again))
    if not now.clean:
        unmet.append(Unmet(
            f"the worktree {before.worktree} changed while the pre-check part ran, so "
            "nothing is recorded: what ran is not the commit",
            f"commit or put away the changes, then {again}"))
    return unmet


__all__ = ["RUN_ENV", "RAN", "STARTED", "OUTPUT", "SETTINGS_TIMEOUT_S", "NEXT", "WAIT",
           "PART_FIELD", "PASSED", "FAILED", "NOT_RUN", "DETACHED", "Settings",
           "fingerprint", "settings_of", "read_settings", "last_line", "last_object",
           "applies", "kept", "started", "runs_on", "handed", "stdin_of", "fill", "Ran", "precheck"]
