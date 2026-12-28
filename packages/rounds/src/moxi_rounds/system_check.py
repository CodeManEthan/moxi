"""The read of a stage's target systems: the proof run of its build's tip, on the systems
its fix targets, and whether the check gate's part for them is met.

**Who does what.** A stage that names `systems` (`macos`, `windows` or both) fixes
something on those systems, and Linux's check alone does not prove it. Before such a
build finishes, its lead pushes the build's tip to a proof ref, the repo's `ci.full_ref`
prefix then `<B12>-<branch>`, `<B12>` the first 12 hex digits of the merge-base of the
tip and the target that the check recorded at the tip (`proof_ref`): GitHub runs the
full run's workflow on Linux, Windows and macOS, picked from that commit. rounds pushes
and removes no such ref: `moxi rounds check` prints the commands once it finds the tip
checked (`push_lines`), and the lead runs them. A plain `<prefix><branch>` push runs
every job (`plain_ref`).

**The read** (`read`, `moxi rounds check ROUND B<n> --systems`), through the write path,
the round's lock held only to read and to append. It runs no check, takes no place of
the check lock, runs no pre-check gate and pushes nothing.

1. Under the lock: what any run of the build's check needs (`checking.look_build`: the
   build is open with no open finding, its worktree is here, clean and on the branch,
   the build has work), the stage names `systems`, and its repo can be read for them
   (`unreadable`: a `ci` table, a `ci.systems` entry for each target system, `gh` on
   PATH). The tip `T` and its merge-base `B` are read then.
2. With the lock released, gh's own commands run in the build's worktree, each with
   the `--repo` the setting's commands give (`ci.gh_repo`) and bounded by
   `ci.status_timeout_s`. The workflow is the first of the full run's
   (`ci.Declared.full_workflows`), its id read by the setting's `ids` command. The
   proof run is the newest by `createdAt` of that workflow's runs `gh run list
   --commit T` lists whose `headSha` is `T` and whose `headBranch` starts with
   `full_ref`'s prefix (`proof_run`): a newer run of `T` pushed under another ref is
   not it. With none, every system reads `absent`. Its jobs are read by `ci.run_jobs`,
   and a system's jobs are those whose names its `ci.systems` entries match
   (`ci.matches`). Each system reads (`system_reading`): `pending` while the run or one
   of those jobs has not completed; `skipped` once the run has completed with none of
   them run, every one concluded skipped or none matching, so the run did not test the
   system; `cancelled` when one was cancelled; `green` when every one that ran passed;
   else `red`. A skipped job beside jobs of the system that ran is the pick leaving out
   what the change does not reach, and is passed over.
3. For a red system the failures are read from that system's failed jobs alone
   (`failures.failed_of`, each one's log as `queue_ci.failed_tests` reads it, within
   `ci.status_timeout_s` for the run's logs together, `failures.of_run`). The target's
   reference run is the newest completed run of the same workflow that `gh run list
   --branch <systems_reference>` lists, read by ref and never by commit; its failures are read
   the same way from the same system's jobs, and `failures.new` gives the build's own;
   it is read only where a system reads red.
   A reference run with none of that system's jobs run, or with one of them cancelled,
   and no reference run at all, excuse nothing. A job that ran and neither passed nor
   failed by `failures.FAILED_CONCLUSIONS` is a failure with no test named.
4. Under the lock again, with the tip still `T` and the worktree still clean, it
   appends `systems.read` (`READ`): the stage, `T` (`commit`), `B`, the target
   `systems`, the proof run's id (`run`), `headBranch` (`ref`) and `url`, the reference
   ref (`reference`) and run id (`reference_run`, None with none), and for each system
   its `reading`, its `own` failures and its `excused` ones. A failed gh read
   (`ci.ReadFailed`) records nothing and refuses, naming the command.

A system is met when it reads `green`, or `red` with every failure excused.

**The gate** (`why_not`, `owed`): for a stage that names `systems`, the check step and
join's gate 3 also need the newest `systems.read` of the build at the tip, covering
every target system, each met, whatever the project's `check_by`; a read at an older
tip does not count. A repo that no longer declares `ci.systems` for a target system
holds too, and the fix names the config. A finished build is left as it is.

**Refused up front** (`unreadable`): a stage with systems whose repo declares no `ci`,
whose `ci.systems` has no entry for a target system, or with `gh` not on PATH, is
refused at commission and at the design's fold, so no build waits on a read that can't
be made.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from moxi import proc

from . import builds, checking, ci, folders, gh_auth, gitreads, stages, write
from . import failures as failing
from . import settings as own
from . import state as states
from .errors import BadArgument, Refused, Unmet
from .queue_ci import failed_tests

#: The record of a read of a stage's target systems.
READ = "systems.read"
#: The fields of a run `gh run list` prints for the read.
RUN_FIELDS = "databaseId,workflowDatabaseId,headSha,headBranch,status,conclusion,createdAt,url"
#: How many runs one `gh run list` asks for.
RUN_LIMIT = "100"
#: The readings of a system.
ABSENT = ci.ABSENT
PENDING = ci.PENDING
SKIPPED = ci.SKIPPED
CANCELLED = ci.CANCELLED
GREEN = ci.GREEN
RED = ci.RED
#: What the gate's lines of owed systems start with, so the finish gate names the read.
OWED = "on its target systems: "
#: The command gh is, which must be on PATH for the read.
GH = "gh"


# -- the settings ------------------------------------------------------------------------

def unreadable(settings, repo: str, systems: Sequence[str]) -> list[tuple[str, str]]:
    """Why the repo `repo` can't be read for a stage targeting `systems`, each as
    `(reason, fix)`: it declares no `ci`, its `ci.systems` gives a target system no
    entry, or `gh` is not on PATH; empty when it can be read, and for no `systems`."""
    if not systems:
        return []
    found = ci.declared(settings, repo)
    where = f"[projects.{repo}.ci]"
    if found is None:
        return [(f"{repo} declares no ci table, so the proof run of a stage targeting "
                 f"{', '.join(systems)} can't be read",
                 f"add {where} with workflows, local, remote, ref, full_ref, systems and "
                 "systems_reference")]
    problems = []
    for system in systems:
        if found.system_jobs(system) is None:
            problems.append((
                f"{repo}'s ci.systems names no job of {system}, so the proof run can't "
                f"be read for {system}",
                f"add {system} to {where} systems, with the full run's jobs that test "
                f'it: systems = {{ {system} = ["<job name or pattern>"] }}'))
    if shutil.which(GH) is None:
        problems.append((f"{GH} is not on PATH, so the proof run of a stage targeting "
                         f"{', '.join(systems)} can't be read",
                         f"install {GH} and log in: {GH} auth login"))
    return problems


@dataclass(frozen=True)
class Now:
    """What the gate reads of a repo's settings now for a stage's target systems: the
    `systems` its `ci.systems` gives (None with no `ci`), its `ci.remote` and its
    `ci.full_ref` template."""

    systems: tuple[str, ...] | None
    remote: str | None = None
    full_ref: str | None = None


def now_of(settings, repo: str) -> Now:
    """What `settings` give the repo `repo` now, as the gate reads it."""
    found = ci.declared(settings, repo)
    if found is None:
        return Now(None)
    return Now(tuple(system for system, _jobs in found.systems), found.remote,
               found.full_ref)


# -- the proof ref -------------------------------------------------------------------------

def proof_ref(full_ref: str, *, merge_base: str, branch: str) -> str:
    """The proof ref of a build's tip: `full_ref`'s prefix, then the first 12 hex digits
    of `merge_base` and `-<branch>`."""
    return ci.ref_for(full_ref, f"{merge_base[:12]}-{branch}")


def plain_ref(full_ref: str, branch: str) -> str:
    """The plain ref `full_ref` gives `branch`, whose run checks every job."""
    return ci.ref_for(full_ref, branch)


def push_commands(remote: str, ref: str, tip: str) -> tuple[str, str]:
    """The git commands that push `tip` to the branch `ref` on `remote`, and remove it."""
    return (f"git push {remote} {tip}:refs/heads/{ref}",
            f"git push {remote} --delete refs/heads/{ref}")


def push_lines(name: str, stage: str, *, tip: str, merge_base: str | None, settings=None,
               wait_s: float = write.WAIT_S, env=None) -> list[str]:
    """What `moxi rounds check` prints after a check that found the tip checked, for a
    stage of the round `name` that names `systems`: the push and delete commands of the
    tip's proof ref, and the push word an agent's push needs. Empty for a stage that
    names none, a repo with no `full_ref` and a check with no merge-base."""
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    where = write.Where(home.project, home.rounds_dir, slug)
    state = write.look(where, wait_s=wait_s, env=env).state
    planned = stages.find(state, stage)
    build = builds.current(state, stage)
    if planned is None or not planned.systems or build is None or merge_base is None:
        return []
    now = now_of(settings, build.repo)
    if now.full_ref is None or now.remote is None:
        return []
    ref = proof_ref(now.full_ref, merge_base=merge_base, branch=build.branch)
    return _push_said(now.remote, ref, tip, planned.systems, name=name, stage=stage)


def _push_said(remote: str, ref: str, tip: str, systems: Sequence[str], *, name: str,
               stage: str) -> list[str]:
    push, delete = push_commands(remote, ref, tip)
    return [f"proof run: {stage} targets {', '.join(systems)}; push its tip to {ref} for "
            "CI's run on every system (rounds pushes nothing; run these yourself):",
            f"  push: {push}",
            f"  then: moxi rounds check {name} {stage} --systems reads that run",
            f"  remove it once read: {delete}",
            "  an agent's push of the ref needs whatever push word the repo's push guard "
            "asks for; Moxi's publishing guard reads it from MOXI_PUBLISHING_PUSH_WORD, "
            "set to the pointer where the push was approved"]


# -- the read --------------------------------------------------------------------------------

def _output(argv: Sequence[str], *, cwd, timeout_s: float) -> bytes:
    """What `argv` printed on its standard output. Raises `ci.ReadFailed` when it
    fails."""
    env = gitreads.git_env()
    ci.require_auth(argv, env=env, cwd=cwd)
    try:
        done = proc.run(list(argv), timeout_s=timeout_s, env=env, cwd=cwd)
    except subprocess.TimeoutExpired:
        raise ci.ReadFailed(argv, f"ran past its limit of {timeout_s:g} s") from None
    except OSError as exc:
        raise ci.ReadFailed(argv, f"could not be started: {exc}") from None
    if done.returncode != 0:
        error = (done.stderr or b"").decode(errors="replace").strip()
        said = error.splitlines()
        tail = f": {said[-1]}" if said else ""
        raise ci.ReadFailed(argv, f"exited {done.returncode}{tail}", said=error)
    return done.stdout or b""


def _objects(argv: Sequence[str], *, cwd, timeout_s: float) -> list[dict]:
    """The JSON list of objects `argv` printed. Raises `ci.ReadFailed` for anything
    else."""
    try:
        found = json.loads(_output(argv, cwd=cwd, timeout_s=timeout_s))
    except ValueError:
        raise ci.ReadFailed(argv, "printed something that is not JSON") from None
    if not isinstance(found, list) or not all(isinstance(one, dict) for one in found):
        raise ci.ReadFailed(argv, "printed JSON that is not a list of objects")
    return found


def runs_argv(found: ci.Declared, *, commit: str | None = None,
              branch: str | None = None) -> tuple[str, ...]:
    """`gh run list` of the runs at `commit`, or of the branch `branch`, with the
    setting's `--repo`."""
    where = ("--commit", commit) if commit is not None else ("--branch", str(branch))
    return (GH, "run", "list", *where, "--json", RUN_FIELDS, "--limit", RUN_LIMIT,
            *ci.gh_repo(found))


def _newest(runs: Sequence[Mapping], wanted) -> Mapping | None:
    """The newest of `runs` by `createdAt` that `wanted` takes, the first listed on a
    tie."""
    newest = None
    for run in runs:
        if not wanted(run):
            continue
        if newest is None or str(run.get("createdAt")) > str(newest.get("createdAt")):
            newest = run
    return newest


def proof_run(runs: Sequence[Mapping], *, workflow, tip: str,
              prefix: str) -> Mapping | None:
    """The proof run of `tip`: of the `runs` of the workflow id `workflow` whose
    `headSha` is `tip` and whose `headBranch` starts with `prefix`, the newest."""
    return _newest(runs, lambda run: run.get("workflowDatabaseId") == workflow
                   and run.get("headSha") == tip
                   and str(run.get("headBranch") or "").startswith(prefix))


def reference_run(runs: Sequence[Mapping], *, workflow) -> Mapping | None:
    """The reference run: of the `runs` of the workflow id `workflow`, the newest
    completed."""
    return _newest(runs, lambda run: run.get("workflowDatabaseId") == workflow
                   and run.get("status") == "completed")


def jobs_of(jobs: Sequence[Mapping], patterns: Sequence[str]) -> list[Mapping]:
    """The `jobs` whose names one of `patterns` matches (`ci.matches`)."""
    return [one for one in jobs
            if any(ci.matches(pattern, str(one.get("name"))) for pattern in patterns)]


def _ran(jobs: Sequence[Mapping]) -> list[Mapping]:
    return [one for one in jobs if one.get("conclusion") != "skipped"]


def system_reading(run: Mapping, jobs: Sequence[Mapping]) -> str:
    """What one system reads from the proof `run` and the run's `jobs` of that system."""
    if run.get("status") != "completed" or any(one.get("status") != "completed"
                                               for one in jobs):
        return PENDING
    ran = _ran(jobs)
    if not ran:
        return SKIPPED
    if any(one.get("conclusion") == CANCELLED for one in ran):
        return CANCELLED
    return GREEN if all(one.get("conclusion") == "success" for one in ran) else RED


def _failures(jobs: Sequence[Mapping], tests: Mapping[str, Sequence[str]]) -> list[dict]:
    """The failures of a system's `jobs` from the `tests` their logs name, by job: each
    failed job's tests, and a job that ran with neither success nor a failed conclusion
    as a failure with no test named."""
    failed = failing.failed_jobs(jobs)
    found = failing.of_run(failed, tests)
    found += [{"job": str(one.get("name")), "test": None} for one in _ran(jobs)
              if one.get("conclusion") != "success" and str(one.get("name")) not in failed]
    return found


@dataclass(frozen=True)
class Reading:
    """What a read of the systems found: the proof `run` and the `reference` run (each
    None for none; the reference is read only where a system reads red), and each
    system's `readings` as the record holds them."""

    run: Mapping | None
    reference: Mapping | None
    readings: dict


@gh_auth.group()
def read_systems(found: ci.Declared, systems: Sequence[str], *, tip: str, cwd,
                 values: Mapping[str, str]) -> Reading:
    """Read the proof run of `tip` for `systems`, in `cwd`, as the module's docstring
    says. Raises `ci.ReadFailed` for a failed read."""
    timeout_s = found.status_timeout_s
    flows = found.full_workflows
    ids_argv = tuple(checking.fill(found.ids, values))
    workflow = None
    for one in _objects(ids_argv, cwd=cwd, timeout_s=timeout_s):
        if "id" not in one or not isinstance(one.get("path"), str):
            raise ci.ReadFailed(ids_argv, f"printed an object with no id or path: {one!r}")
        if flows and one["path"] == flows[0].path:
            workflow = one["id"]
    run = None
    if workflow is not None:
        run = proof_run(_objects(runs_argv(found, commit=tip), cwd=cwd,
                                 timeout_s=timeout_s),
                        workflow=workflow, tip=tip, prefix=ci.prefix_of(str(found.full_ref)))
    if run is None:
        return Reading(None, None, {system: {"reading": ABSENT, "own": [], "excused": []}
                                    for system in systems})
    jobs = _run_jobs(found, run, values=values, cwd=cwd)
    readings: dict = {}
    by_system = {}
    for system in systems:
        mine = jobs_of(jobs, found.system_jobs(system) or ())
        by_system[system] = mine
        readings[system] = {"reading": system_reading(run, mine), "own": [], "excused": []}
    red = [system for system in systems if readings[system]["reading"] == RED]
    reference = None
    if red:
        tests = _failed_tests(found, run, jobs, [by_system[system] for system in red],
                              cwd=cwd)
        reference = reference_run(
            _objects(runs_argv(found, branch=found.systems_reference), cwd=cwd,
                     timeout_s=timeout_s), workflow=workflow)
        reference_jobs = ([] if reference is None
                          else _run_jobs(found, reference, values=values, cwd=cwd))
        compared = {}
        for system in red:
            theirs = jobs_of(reference_jobs, found.system_jobs(system) or ())
            usable = _ran(theirs) and not any(one.get("conclusion") == CANCELLED
                                              for one in theirs)
            if usable and any(one.get("conclusion") != "success" for one in _ran(theirs)):
                compared[system] = theirs
        reference_tests = (_failed_tests(found, reference, reference_jobs,
                                         list(compared.values()), cwd=cwd)
                           if compared else {})
        for system in red:
            own_failures = _failures(by_system[system], tests)
            target: list[dict] = []
            if system in compared:
                target = _failures(compared[system], reference_tests)
            mine = failing.new(own_failures, target)
            readings[system]["own"] = mine
            readings[system]["excused"] = [one for one in own_failures if one not in mine]
    return Reading(run, reference, readings)


def _run_jobs(found: ci.Declared, run: Mapping, *, values: Mapping[str, str],
              cwd) -> list[dict]:
    if run.get("databaseId") is None:
        raise ci.ReadFailed(runs_argv(found), f"printed a run with no databaseId: "
                                              f"{dict(run)!r}")
    return ci.run_jobs(found, str(run["databaseId"]), values=values, cwd=cwd)[1]


def _failed_tests(found: ci.Declared, run: Mapping, jobs: Sequence[Mapping],
                  systems: Sequence[Sequence[Mapping]], *, cwd) -> dict[str, list[str]]:
    """The tests the logs of `run`'s failed jobs of `systems` name, by job, each job of
    `jobs`, the run's, read once though two systems hold it."""
    held = [one for one in jobs if any(one is mine for each in systems for mine in each)]
    return failed_tests(found, str(run["databaseId"]), failing.failed_of(held), cwd=cwd,
                        timeout_s=found.status_timeout_s)


def is_met(reading: Mapping) -> bool:
    """Whether one system's reading of a record is met: `green`, or `red` with no
    failure of the build's own."""
    word = reading.get("reading")
    return word == GREEN or (word == RED and not reading.get("own"))


@dataclass(frozen=True)
class SystemsRead:
    """What a read of a stage's systems did: the round's `name`, the `stage`, the tip
    (`commit`), its `merge_base`, the `event` recorded, the `push` lines an absent run
    prints, and the after-append callbacks that `failed`."""

    name: str
    stage: str
    commit: str
    merge_base: str | None
    event: dict
    push: tuple[str, ...] = ()
    failed: tuple = ()

    @property
    def met(self) -> bool:
        readings = self.event.get("readings") or {}
        return bool(readings) and all(is_met(one) for one in readings.values())


@dataclass
class _Found:
    look: object = None
    systems: tuple[str, ...] = ()
    declared: ci.Declared | None = None


def read(name: str, stage: str, *, by: str, settings=None, wait_s: float = write.WAIT_S,
         at: str | None = None, env=None) -> SystemsRead:
    """Read the proof run of the build of `stage` in the round `name` at its tip and
    record the read, as the module's docstring says.

    Raises `BadArgument` for no stage, what `folders.home` raises for a round that
    can't be found, and `Refused` with every condition that does not hold before the
    read, with a tip or worktree that changed during it, and with a failed gh read, in
    which case nothing is recorded."""
    if not isinstance(stage, str) or not stage.strip():
        raise BadArgument("no stage is named, so no build's systems are known to read",
                          f"moxi rounds check {name} B<n> --systems")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    command = f"moxi rounds check {name} {stage} --systems"
    where = write.Where(home.project, home.rounds_dir, slug)
    found = _Found()

    def gate(view):
        look = checking.look_build(view, name=name, stage=stage, settings=settings,
                                   again=command)
        found.look = look
        if look.unmet or look.tip is None:
            return look.unmet
        planned = stages.find(view.state, stage)
        if planned is None or not planned.systems:
            return [Unmet(f"{stage} of {name} names no target systems, so there is no "
                          "proof run to read", f"moxi rounds check {name} {stage}")]
        found.systems = tuple(planned.systems)
        problems = unreadable(settings, look.build.repo, planned.systems)
        if problems:
            return [Unmet(reason, fix) for reason, fix in problems]
        found.declared = ci.declared(settings, look.build.repo)
        return None

    def act(view):
        look = found.look
        try:
            return read_systems(found.declared, found.systems, tip=look.tip,
                                cwd=look.worktree,
                                values=look.values or {"tip": look.tip})
        except ci.ReadFailed as exc:
            raise Refused([Unmet(f"the proof run of {stage} could not be read: {exc}",
                                 f"fix what gh says (its sign-in, or the repo's ci "
                                 f"setting), then {command}")]) from None

    def event(view, result: Reading):
        look = found.look
        moved = checking.moved_since(look, name=name, stage=stage, again=command)
        if moved:
            raise Refused(moved)
        run, reference = result.run, result.reference
        return write.Entry(READ, {
            "stage": stage, "commit": look.tip, "merge_base": look.merge_base,
            "systems": list(found.systems),
            "run": None if run is None else run.get("databaseId"),
            "ref": None if run is None else run.get("headBranch"),
            "url": None if run is None else run.get("url"),
            "reference": found.declared.systems_reference,
            "reference_run": None if reference is None else reference.get("databaseId"),
            "readings": result.readings})

    written = write.record(where, by=by, gates=[gate], act=act, event=event,
                           long_act=True, wait_s=wait_s, at=at, env=env)
    look = found.look
    recorded = written.events[-1]
    push: list[str] = []
    if recorded.get("run") is None and look.merge_base is not None:
        declared = found.declared
        ref = proof_ref(str(declared.full_ref), merge_base=look.merge_base,
                        branch=look.build.branch)
        push = _push_said(str(declared.remote), ref, look.tip, found.systems, name=name,
                          stage=stage)
    return SystemsRead(name=name, stage=stage, commit=look.tip,
                       merge_base=look.merge_base, event=recorded, push=tuple(push),
                       failed=written.failed)


def refuse_with(**given: bool) -> None:
    """Refuse `--systems` given with any other check's flag, each named in `given` by
    its flag and set when given."""
    named = [flag for flag, is_given in given.items() if is_given]
    if named:
        raise BadArgument(f"--systems reads the proof run of a build's tip, and "
                          f"{', '.join(named)} ask for a check of another kind",
                          "leave them out, or leave --systems out")


# -- the gate ------------------------------------------------------------------------------

def newest(state: states.State, stage: str, tip: str | None = None) -> dict | None:
    """The newest `systems.read` of the stage's current build, or with `tip` the
    newest at that commit; None when there is none."""
    build = builds.current(state, stage)
    if build is None:
        return None
    found = None
    for event in state.history:
        if (event["n"] > build.n and event["type"] == READ
                and event.get("stage") == stage
                and (tip is None or event.get("commit") == tip)):
            found = event
    return found


def _merge_base_at(state: states.State, stage: str, tip: str) -> str | None:
    """The merge-base the newest record of the build at `tip` names, a check's or a
    read's; None with none."""
    build = builds.current(state, stage)
    if build is None:
        return None
    found = None
    for event in state.history:
        if (event["n"] > build.n and event.get("stage") == stage
                and event["type"] in (checking.RAN, READ) and event.get("commit") == tip
                and event.get("merge_base")):
            found = event["merge_base"]
    return found


def owed(state: states.State, stage: str, *, tip: str, systems: Sequence[str],
         now: Now | None, name: str = "ROUND",
         branch: str | None = None) -> tuple[str, ...]:
    """What the stage owes on its target `systems` at `tip`, a line each starting with
    `OWED`; empty when the newest read there covers each, each met, and the repo still
    declares `ci.systems` for each (`now`). With `now` None the settings were not read:
    the log alone decides, and no line names the proof ref's push."""
    command = f"moxi rounds check {name} {stage} --systems"
    build = builds.current(state, stage)
    repo = "<key>" if build is None else build.repo
    branch = branch if branch is not None else (None if build is None else build.branch)
    if now is None:
        now = Now(tuple(systems))
    elif now.systems is None or any(system not in now.systems for system in systems):
        missing = [system for system in systems
                   if now.systems is None or system not in now.systems]
        return (f"{OWED}{repo}'s ci.systems names no job of {', '.join(missing)}, so "
                f"the proof run can't be read; add {', '.join(missing)} to "
                f"[projects.{repo}.ci] systems, then {command}",)
    found = newest(state, stage, tip)
    readings = {} if found is None else (found.get("readings") or {})
    lines = []
    for system in systems:
        one = readings.get(system)
        word = None if one is None else one.get("reading")
        if one is None or word == ABSENT:
            base = _merge_base_at(state, stage, tip)
            ref = ("a ci-full ref" if now.full_ref is None or branch is None else
                   proof_ref(now.full_ref, merge_base=base or "<B12>", branch=branch))
            push = ("" if now.full_ref is None or now.remote is None
                    else f"push it: {push_commands(now.remote, ref, tip)[0]}, then ")
            why = ("has no read at the tip" if one is None
                   else "reads absent: no proof run of the tip")
            lines.append(f"{OWED}{system} {why} {tip[:12]} on {ref}; {push}{command}")
        elif word == PENDING:
            lines.append(f"{OWED}{system} reads pending: the proof run at {tip[:12]} has "
                         f"not completed; {command} once it has")
        elif word == CANCELLED:
            lines.append(f"{OWED}{system} reads cancelled: a job of the proof run at "
                         f"{tip[:12]} was cancelled; push the tip again, then {command}")
        elif word == SKIPPED:
            plain = ("the plain ref" if now.full_ref is None or branch is None
                     else plain_ref(now.full_ref, branch))
            lines.append(f"{OWED}{system} reads skipped: the run didn't test {system}, "
                         f"the system the stage fixes; push the tip to {plain}, which "
                         f"runs every job, then {command}")
        elif not is_met(one):
            ids = [str(failure.get("test") or failure.get("job"))
                   for failure in one.get("own") or ()]
            lines.append(f"{OWED}{system} reads red with failures of the build's own: "
                         f"{', '.join(ids) or 'a job that failed'}; fix and commit, "
                         f"then check again and {command}")
    return tuple(lines)


def why_not(state: states.State, stage: str, *, tip: str, now: Now,
            name: str = "ROUND") -> str | None:
    """Why the stage's target systems are not met at `tip`, in words; None when they
    are, and for a stage that names none."""
    planned = stages.find(state, stage)
    if planned is None or not planned.systems:
        return None
    lines = owed(state, stage, tip=tip, systems=planned.systems, now=now, name=name)
    return "; ".join(lines) if lines else None


__all__ = [
    "ABSENT",
    "CANCELLED",
    "GH",
    "GREEN",
    "Now",
    "OWED",
    "PENDING",
    "READ",
    "RED",
    "RUN_FIELDS",
    "RUN_LIMIT",
    "Reading",
    "SKIPPED",
    "SystemsRead",
    "is_met",
    "jobs_of",
    "newest",
    "now_of",
    "owed",
    "plain_ref",
    "proof_ref",
    "proof_run",
    "push_commands",
    "push_lines",
    "read",
    "read_systems",
    "reference_run",
    "refuse_with",
    "runs_argv",
    "system_reading",
    "unreadable",
    "why_not",
]
