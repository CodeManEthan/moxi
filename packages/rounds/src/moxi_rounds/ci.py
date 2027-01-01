"""CI in place of the full check: a repo's `ci` setting, the reading of a commit's CI runs,
and whether CI's form of the check gate is met at a tip.

**The setting** (`declared`): the workflows whose runs stand in for the full check, each
named by its file's path in the repo and read whole, or by the jobs of its run the entry
names (`Workflow`): by name, and by name pattern (`matrix`, each `*` standing for any
text), so a matrix's jobs need not be listed one by one. An entry may name its run's
`pick` job, the job that picks which of the others run; an entry marked
`reads_candidates` reads a merge queue's candidate (`candidate_workflows`), where the
others read a full run (`full_workflows`), a build's or the target's; the entries of
`build_workflows`, a list of its own that takes the same entries less
`reads_candidates`, are what a queue project's check by CI reads at a build's tip
(`check_by = "ci"`, `Declared.build_workflows`); and an entry's
`stands_for` names, for a job of its run, the job of the target's full run its failures
are compared with (`failures.is_own`), each key a job's name or a matrix pattern
(`stood_for`); `local`, the short local run of what CI can't do, or the word `none`
where CI does all of it; `remote`, where `check` pushes the branch before it reads;
`ref`, a template of the branch name it pushes to, one fixed prefix ending in `/` and
then `{branch}` (`ref_problem`), where the ref is CI's own; `full_ref`, a second
template under the same rules, whose prefix and `ref`'s are not one the start of the
other, of a ref someone else pushes for a build's branch (`check` never pushes it),
which removal and the sweep read beside `ref`'s; and the three commands that read CI,
`status` (a commit's runs), `ids` (each workflow file's id) and an optional configured
`jobs` (one run's jobs), each bounded by `status_timeout_s`. With no `jobs` command,
the built-in read asks GitHub for pages of at most 50 jobs and joins every page. For a
stage that names target systems, `systems` gives, for each system of
`settings.SYSTEMS`, the names and `matrix`-style patterns of the full run's jobs that
test it, and `systems_reference` the branch whose newest completed full run is the
target's reference for them (`Declared.systems`, read by `system_check`).

**The read** (`read`). The commands run with no shell in the build's worktree, stdin
closed, with the caller's environment less every `GIT_` variable, and only their
standard output is read, as JSON. From `ids`: a list of objects, each with `id` and
`path`. From `status`: a list of objects, each with `headSha`, `workflowDatabaseId`,
`status`, `conclusion` and `createdAt`, and `url` when there is one. From `jobs`, run
once for each workflow read by its jobs that has a run at the tip, `{run}` filled with
that run's `databaseId`: a list of objects, each with `name`, `status` and
`conclusion`, and `url` when there is one. From `PICK_LOG`, run through GitHub's
jobs-log API once the pick job is completed, `{job}` filled with its `databaseId`: the
job's log, whose last line holding `picked: ` and then
a JSON list of names gives the picked packages, and whose last line holding
`picked for <pattern>: ` and a JSON list gives what the pick picked for that `matrix`
pattern (`picks_in`); a pattern with no such line takes the picked packages. Any command failing to start, exiting other
than 0, running past its limit, or printing anything else (an object missing a field,
two `ids` objects with one `path`, a run read by its jobs with no `databaseId`, a pick
job's log with no `picked:` line) is a failed read (`ReadFailed`), and nothing is read from it.
A failed read whose command said a server error (`SERVER_ERROR`: an HTTP status of 500 to
599, or a server error's name, anywhere in its error output) is marked `is_server_error`, so
a reader may wait it out as a short-lived fault of the CI host.

**The reading** (`reading`). A path's id is the `id` of the one `ids` object with that
path; a path none names reads `absent`. Of the `status` objects whose
`workflowDatabaseId` is that id and whose `headSha` is the tip, the newest by
`createdAt`, the first listed on a tie, is the workflow's run (`run_of`); with none the
workflow reads `absent`. A workflow read whole reads its run: `green` (completed, with success),
`pending` (not completed) or `red` (completed, with any other conclusion). A workflow
read by its jobs reads each job it names from the first of the run's jobs with exactly
that name, in the same words, and by each `matrix` pattern every other job whose name the
pattern matches; a name no job has, or a pattern none matches, reads `pending` while the
run is not completed and `absent` once it is, and with no run at the tip each job it
names reads `absent`, unasked. Where the entry names a `pick` job and it reads `green`,
a job of a `matrix` pattern the pick did not run reads `skipped`: one concluded
`skipped`, and a pattern no job matches that the completed pick picked nothing for
(an empty list), while the rest of the run may still go; a pattern no job matches that the pick picked
something for reads `absent`, as does every unmatched pattern where the pick is not
green. A job the entry names
as itself never reads `skipped`: concluded `skipped`, it reads `red`, and missing, it
reads `absent`. Such a workflow reads `green` only when every job it names reads `green`
or `skipped`, else the first of `cancelled`, `red`, `absent` and `pending` that one
reads; so does the
whole reading of every workflow. The picked packages are recorded as the workflow's
`picked`.

`reach`, when the project sets it, names the packages a change reaches. Its `command`
is one string, split with no shell, and `{base}` in it is filled with an ancestor of
the commit the command runs at. A word that is exactly `{ignore}` becomes `--ignore PATH`
for each path the caller leaves out (the change's bookkeeping paths), or nothing when
there is none; a reach that exits non-zero with paths passed runs once more with none
(`run_reach`). `timeout_s` bounds each run, 300 seconds when left out. The command
prints one JSON object whose `packages` is a list of strings: every unit whose own
checks the change could alter, dependents included. The lander reads it to rank a red
batch's members.

`retest`, when the project sets it, names the focused command the lander runs for the
pytest ids from a red candidate. Its standalone `{tests}` word expands to one argument
per id; `{report}` is the JUnit file it writes. `timeout_s` bounds each run,
`memory_mib` admits it to the machine's check line, `workers` is how many test workers
one run uses, which it declares there and which fills `{workers}`, and `jobs` limits
which failed CI jobs the command can retest. A project that leaves `retest` out keeps the full-run red
path.

**CI's form of the gate** (`why_not`), apart from the target: the newest `ci.read` of
the build at the tip reads `green` and named the workflows the setting names now, each
with the jobs it names now; and,
unless `local` is `none`, the newest run of `check.local` passed at the tip with the
argv `local` gives now. Whether the tip holds the target is the finish's to read.

**A queue project's check by CI** (`build_why_not`): the newest `check.ran` of the build
recorded `by = "ci"` (`checking.BY_CI`) is at the tip, exited 0 (its run read green), and
names the workflows `build_workflows` names now, each with the jobs it names now. The
`ci.read` written beside it is not read for the gate, and no `check.local` is: a build
checked this way runs no `local` of its own (`now_of` with `is_build`).
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from moxi import proc

from . import builds, checking, gh_auth, gitreads
from . import settings as own
from . import state as states

#: The record of a read of CI.
READ = "ci.read"
#: The step name the short local run is recorded under. No step of the user's own
#: has a dot in its name, so none is read for it.
LOCAL = "check.local"
#: The job name a candidate's `check.local` run is read under.
LOCAL_JOB = "local"
#: What `local` says for a repo whose CI does all of its check.
NONE = "none"
#: The default command that lists a commit's CI runs, and the one that maps workflow
#: files to ids. A run's `attempt` tells a rerun of it (`queue_ci.Read.attempts`).
STATUS = ("gh", "run", "list", "--commit", "{tip}", "--json",
          "attempt,databaseId,workflowDatabaseId,headSha,status,conclusion,createdAt,url,"
          "headBranch,event",
          "--limit", "100")
IDS = ("gh", "workflow", "list", "--all", "--json", "id,path")
#: The built-in command that lists one run's latest-attempt jobs in pages of at most 50;
#: `{run}` is its id and `{slug}` the owner and repository gh reads.
JOBS = ("gh", "api", "--paginate",
        "repos/{slug}/actions/runs/{run}/jobs?filter=latest&per_page=50")
#: The slug gh fills from the remote of the folder it runs in.
OWN_SLUG = "{owner}/{repo}"
#: The placeholder of `ref` that the build's branch fills.
BRANCH = "{branch}"
#: How long each of the two commands may run, unless the setting says.
STATUS_TIMEOUT_S = 60

GREEN = "green"
#: A job of a `matrix` pattern the pick job did not run; it counts as green.
SKIPPED = "skipped"
PENDING = "pending"
RED = "red"
ABSENT = "absent"
#: A completed run or job whose conclusion is cancelled.
CANCELLED = "cancelled"
#: Which reading the whole is, where not every workflow reads green: the first of
#: these that one does.
_FIRST = (CANCELLED, RED, ABSENT, PENDING)

_STATUS_FIELDS = ("headSha", "workflowDatabaseId", "status", "conclusion", "createdAt")
_JOB_FIELDS = ("name", "status", "conclusion")
#: The placeholder of `jobs` that a run's id fills.
RUN = "{run}"
#: The placeholder of `PICK_LOG` that a job's id fills.
JOB = "{job}"
#: The command that prints a job's log by its id: the pick job's, read for its `picked:`
#: line, and a failed job's, read for its failed tests (`queue_ci.failed_tests`).
PICK_LOG = ("gh", "api", "--allow-escape-sequences",
            "repos/{slug}/actions/jobs/{job}/logs")
#: A line of a pick job's log that names what it picked, as a JSON list: `picked: ` the
#: packages, or `picked for <pattern>: ` what it picked for a `matrix` pattern's jobs.
_PICKED = re.compile(r"picked(?: for (.+?))?: (\[.*\])\s*$")


@dataclass(frozen=True)
class Workflow:
    """One workflow the setting names: its file's `path` in the repo, the `jobs` read of
    its run by name (None where the whole run is read), the name patterns of the jobs
    read by `matrix`, the `pick` job, whether it `reads_candidates` of a queue, and
    `stands_for`, each job of its run paired with the job of the target's full run it
    stands for."""

    path: str
    jobs: tuple[str, ...] | None = None
    matrix: tuple[str, ...] = ()
    pick: str | None = None
    reads_candidates: bool = False
    stands_for: tuple[tuple[str, str], ...] = ()

    @property
    def named(self) -> tuple:
        """What a `ci.read` record must name for this entry: path, jobs, patterns, pick."""
        return (self.path, self.jobs, self.matrix, self.pick)


@dataclass(frozen=True)
class Retest:
    """A focused red-batch retest: its command words, one run's bounds, the CI job
    name patterns it accepts, and how many test workers one run uses (`workers`, None
    when the table declares none, which counts as every CPU)."""

    command: tuple[str, ...]
    timeout_s: float
    memory_mib: int | None = None
    jobs: tuple[str, ...] = ()
    workers: int | None = None


@dataclass(frozen=True)
class Move:
    """A queued-job move: job-name ``patterns``, the runner ``label`` whose
    ``slots`` must be full, the minimum ``after_s`` wait, the destination runner
    label ``to``, and the ``route`` and ``unroute`` command words."""

    patterns: tuple[str, ...]
    label: str
    slots: int
    after_s: float
    to: str
    route: tuple[str, ...]
    unroute: tuple[str, ...]


@dataclass(frozen=True)
class Declared:
    """A repo's `ci` setting: the `workflows`, the words of the `local` command as
    written with `{memory_mib}` and `{workers}` filled from its table (None for `none`),
    its `local_timeout_s`, `local_memory_mib` and `local_workers` (each None when it
    declares none), whether it must run alone (`local_alone`), the
    `remote` to push to, the
    `ref` template (None where the tip goes to the build's own branch name), the
    `full_ref` template (None for none), the `status` and `ids` commands, the configured
    `jobs` command (None for the built-in paged read),
    `status_timeout_s`, the words of the `reach` command with `{base}` still unfilled
    (None when the project declares none), `reach_timeout_s` (None then too), the
    focused red-batch `retest` (None when absent), the `build_workflows` a queue
    project's check by CI reads (empty when it names none), `systems`, each target
    system with the job names and patterns of the full run that test it (empty when it
    names none), `systems_reference`, the branch of the target's reference run for
    them (None when it names none), its queued-job `move` (None when absent), and
    whether to `cancel_landed_runs` while another batch runs or a build waits."""

    workflows: tuple[Workflow, ...]
    local: tuple[str, ...] | None
    local_timeout_s: float | None
    remote: str | None
    status: tuple[str, ...]
    ids: tuple[str, ...]
    status_timeout_s: float
    ref: str | None = None
    jobs: tuple[str, ...] | None = None
    full_ref: str | None = None
    local_memory_mib: int | None = None
    local_workers: int | None = None
    local_alone: bool = False
    reach: tuple[str, ...] | None = None
    reach_timeout_s: float | None = None
    retest: Retest | None = None
    build_workflows: tuple[Workflow, ...] = ()
    systems: tuple[tuple[str, tuple[str, ...]], ...] = ()
    systems_reference: str | None = None
    move: Move | None = None
    cancel_landed_runs: bool = False

    def system_jobs(self, system: str) -> tuple[str, ...] | None:
        """The job names and patterns `systems` gives `system`, or None where it gives
        none."""
        return next((jobs for name, jobs in self.systems if name == system), None)

    @property
    def templates(self) -> tuple[str, ...]:
        """The templates of CI's own refs that are set: `ref`'s, then `full_ref`'s."""
        return tuple(one for one in (self.ref, self.full_ref) if one is not None)

    @property
    def reads_jobs(self) -> bool:
        """Whether a workflow is read by its jobs, so the `jobs` command runs."""
        return any(one.jobs is not None
                   for one in (*self.workflows, *self.build_workflows))

    @property
    def full_workflows(self) -> tuple[Workflow, ...]:
        """The workflows a full run is read by: every one not marked `reads_candidates`."""
        return tuple(one for one in self.workflows if not one.reads_candidates)

    @property
    def candidate_workflows(self) -> tuple[Workflow, ...]:
        """The workflows a queue's candidate is read by: those marked `reads_candidates`,
        or, with none marked, the full run's."""
        return (tuple(one for one in self.workflows if one.reads_candidates)
                or self.full_workflows)


def _workflow(entry) -> Workflow:
    if isinstance(entry, Mapping):
        return Workflow(str(entry.get("path")), tuple(entry.get("jobs") or ()),
                        tuple(entry.get("matrix") or ()), entry.get("pick"),
                        reads_candidates=bool(entry.get("reads_candidates")),
                        stands_for=tuple((str(job), str(stood))
                                         for job, stood in
                                         (entry.get("stands_for") or {}).items()))
    return Workflow(str(entry))


def declared(settings, repo: str) -> Declared | None:
    """The `ci` setting of the repo, or None when it declares none."""
    found = own.build_setting(settings, repo, "ci")
    if not isinstance(found, Mapping):
        return None
    local = found.get("local")
    is_command = isinstance(local, Mapping)
    reach, reach_timeout_s = _reach_of(found)
    retest = _retest_of(found)
    return Declared(
        workflows=tuple(_workflow(one) for one in found.get("workflows") or ()),
        local=(tuple(own.fill_figures(shlex.split(local["command"]), local)) if is_command
               else None),
        local_timeout_s=local.get("timeout_s") if is_command else None,
        local_memory_mib=own.memory_mib(local) if is_command else None,
        local_workers=own.workers(local) if is_command else None,
        local_alone=is_command and own.alone(local),
        remote=found.get("remote"),
        status=tuple(found.get("status") or STATUS),
        ids=tuple(found.get("ids") or IDS),
        status_timeout_s=found.get("status_timeout_s") or STATUS_TIMEOUT_S,
        ref=found.get("ref"),
        jobs=(tuple(found["jobs"]) if "jobs" in found else None),
        full_ref=found.get("full_ref"),
        reach=reach,
        reach_timeout_s=reach_timeout_s,
        retest=retest,
        build_workflows=tuple(_workflow(one) for one in found.get("build_workflows") or ()),
        systems=tuple((str(system), tuple(str(one) for one in jobs))
                      for system, jobs in (found.get("systems") or {}).items()),
        systems_reference=found.get("systems_reference"),
        move=_move_of(found),
        cancel_landed_runs=found.get("cancel_landed_runs", False))


def _move_of(found: Mapping) -> Move | None:
    """The checked ``ci.move`` table as a :class:`Move`, or None when absent."""
    table = found.get("move")
    if not isinstance(table, Mapping):
        return None
    return Move(
        patterns=tuple(str(one) for one in table.get("jobs") or ()),
        label=str(table.get("label")),
        slots=int(table.get("slots")),
        after_s=float(table.get("after_s")),
        to=str(table.get("to")),
        route=tuple(str(one) for one in table.get("route") or ()),
        unroute=tuple(str(one) for one in table.get("unroute") or ()),
    )


def _retest_of(found: Mapping) -> Retest | None:
    """The checked `ci.retest` table as a ``Retest``, or None when absent."""
    table = found.get("retest")
    if not isinstance(table, Mapping) or not isinstance(table.get("command"), str):
        return None
    try:
        words = tuple(own.fill_figures(shlex.split(table["command"]), table))
    except ValueError:
        return None
    timeout_s = table.get("timeout_s")
    if (isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float))
            or timeout_s <= 0):
        return None
    return Retest(words, float(timeout_s), own.memory_mib(table),
                  tuple(str(one) for one in table.get("jobs") or ()), own.workers(table))


def _reach_of(found: Mapping) -> tuple[tuple[str, ...] | None, float | None]:
    """The words of `ci.reach` and its time limit, or `(None, None)` when it is absent.
    `{base}` is left for the run to fill. The config check has already refused a reach
    that is not a command."""
    return packages_command(found.get("reach"))


def packages_command(table) -> tuple[tuple[str, ...] | None, float | None]:
    """The words and time limit of a command table that prints packages, or
    ``(None, None)`` when it has no command. ``{base}`` stays for the run to fill. The
    config check has already refused a command that does not split or a bad limit."""
    if not isinstance(table, Mapping) or not isinstance(table.get("command"), str):
        return None, None
    try:
        words = tuple(shlex.split(table["command"]))
    except ValueError:
        return None, None
    if not words:
        return None, None
    raw = table.get("timeout_s", own.REACH_TIMEOUT_S)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw <= 0:
        return words, float(own.REACH_TIMEOUT_S)
    return words, float(raw)


#: The option `{ignore}` in a reach command passes once for each path left out.
IGNORE_OPTION = "--ignore"


@dataclass(frozen=True)
class Reach:
    """One reach of a change: the packages the `reach` command printed (None when it
    failed), why it failed (None when it did not), and the paths it was handed as
    `--ignore` on the run that answered (empty when none were, or when the run with them
    exited non-zero and the run without them answered)."""

    packages: list[str] | None
    error: str | None
    ignored: tuple[str, ...] = ()


def reach_ignores(declared: Declared, paths: Sequence[str]) -> tuple[str, ...]:
    """The paths of `paths` the project's `reach` command is handed as `--ignore`: all of
    them, sorted and each once, when a word of it is `{ignore}`; none when no word is, or
    when the project declares no reach."""
    if declared.reach is None or own.IGNORE_FIELD not in declared.reach:
        return ()
    return tuple(sorted(set(paths)))


def ignore_words(words: Sequence[str], paths: Sequence[str]) -> tuple[str, ...]:
    """`words` with each word that is exactly `{ignore}` replaced by `--ignore PATH` for
    each of `paths`, in order, or removed when `paths` is empty."""
    out: list[str] = []
    for word in words:
        if word == own.IGNORE_FIELD:
            for path in paths:
                out.extend((IGNORE_OPTION, path))
        else:
            out.append(word)
    return tuple(out)


@gh_auth.group()
def run_reach(declared: Declared, *, cwd, base: str, ignore: Sequence[str] = ()) -> Reach:
    """Run the project's `reach` command at the commit checked out in `cwd`, `{base}`
    filled with `base` and `{ignore}` with the paths of `ignore` (`reach_ignores`). A run
    that exits non-zero with paths passed runs once more with none, as a command from
    before `--ignore` refuses it; its failure then is the reach's failure."""
    if declared.reach is None:
        return Reach(None, "the project declares no reach")
    limit = declared.reach_timeout_s if declared.reach_timeout_s is not None else 300
    passed = reach_ignores(declared, ignore)
    packages, error, code = _packages_run(ignore_words(declared.reach, passed), limit,
                                          cwd=cwd, base=base)
    if passed and code not in (None, 0):
        passed = ()
        packages, error, code = _packages_run(ignore_words(declared.reach, passed), limit,
                                              cwd=cwd, base=base)
    return Reach(packages, error, passed)


def run_packages(words: Sequence[str], timeout_s: float, *, cwd,
                 base: str) -> tuple[list[str] | None, str | None]:
    """Run a command that prints one JSON object holding a ``packages`` list at the
    commit checked out in ``cwd``, with ``{base}`` filled. The packages it printed, or
    None and why it failed."""
    try:
        packages, error, _code = _packages_run(words, timeout_s, cwd=cwd, base=base)
    except KeyringLocked as exc:
        return None, exc.why
    return packages, error


def _packages_run(words: Sequence[str], timeout_s: float, *, cwd,
                  base: str) -> tuple[list[str] | None, str | None, int | None]:
    """`run_packages`, with the run's exit code last: None when it ran past its limit or
    could not start."""
    argv = [word.replace("{base}", base) for word in words]
    env = gitreads.git_env()
    require_auth(argv, env=env, cwd=cwd)
    try:
        done = proc.run(argv, timeout_s=timeout_s, env=env, cwd=cwd,
                        stdin_data="")
    except subprocess.TimeoutExpired:
        return None, f"ran past its limit of {timeout_s:g} s", None
    except OSError as exc:
        return None, f"could not run: {exc}", None
    if done.returncode != 0:
        return None, f"exited {done.returncode}", done.returncode
    try:
        found = json.loads(done.stdout or "")
    except json.JSONDecodeError:
        return None, "printed no JSON object", 0
    packages = found.get("packages") if isinstance(found, dict) else None
    if (not isinstance(packages, list) or not all(isinstance(one, str) for one in packages)):
        return None, "printed no packages list", 0
    return list(packages), None, 0


# -- the ref -----------------------------------------------------------------------------

#: What a part of a branch name may not hold, as git reads one.
_NOT_IN_REF = re.compile(r"[\x00-\x20\x7f~^:?*\[\\{}]|\.\.|@\{|//")


def ref_problem(template: str) -> str | None:
    """Why `template` is not a `ref`: it must be one fixed prefix ending in `/`, a
    branch name's start git would take, then `{branch}` once, and nothing else. None
    when it is one."""
    if template.count(BRANCH) != 1 or not template.endswith(BRANCH):
        return f"holds {BRANCH} other than once at its end"
    prefix = template[:-len(BRANCH)]
    if not prefix.endswith("/") or prefix == "/":
        return "has no fixed prefix ending in / before {branch}"
    if (prefix.startswith(("/", "-", "refs/")) or _NOT_IN_REF.search(prefix)
            or any(part.startswith(".") or part.endswith(".lock")
                   for part in prefix[:-1].split("/"))):
        return (f"has the prefix {prefix!r}, which git takes as no start of a branch "
                "name, or which holds another placeholder")
    return None


def branch_problem(name: str) -> str | None:
    """Why `name` is not a branch name git takes, read by git's rules for one; None
    when it is."""
    if (not name or name.startswith(("/", "-")) or name.endswith(("/", ".", ".lock"))
            or name == "@" or _NOT_IN_REF.search(name)
            or any(not part or part.startswith(".") or part.endswith(".lock")
                   for part in name.split("/"))):
        return f"is {name!r}, which git takes as no branch name"
    return None


def overlap_problem(ref: str, full_ref: str) -> str | None:
    """Why the templates `ref` and `full_ref` can't stand together: a prefix that starts
    with the other's would let one ref name belong to both. None when they can."""
    first, second = prefix_of(ref), prefix_of(full_ref)
    if first.startswith(second) or second.startswith(first):
        return (f"has the prefix {second!r}, and ref has {first!r}: one starts with the "
                "other, so a ref name could belong to both")
    return None


def prefix_of(template: str) -> str:
    """The fixed prefix of the `ref` template `template`, its `/` kept."""
    return template[:-len(BRANCH)]


def ref_for(template: str, branch: str) -> str:
    """The branch name the `ref` template `template` gives the branch `branch`."""
    return prefix_of(template) + branch


@dataclass(frozen=True)
class Now:
    """What CI's form of the gate compares at a tip, as the setting gives it now: the
    `workflows`, and the argv of the local run with its placeholders filled (None for
    `none`)."""

    workflows: tuple[Workflow, ...]
    local: tuple[str, ...] | None


def now_of(found: Declared, values: Mapping[str, str], *, is_build: bool = False) -> Now:
    """What the setting `found` gives now for a build whose placeholders read `values`;
    with `is_build`, for a queue project's check by CI: its `build_workflows`, and no
    local run."""
    if is_build:
        return Now(found.build_workflows, None)
    local = None if found.local is None else tuple(checking.fill(found.local, values))
    return Now(found.full_workflows, local)


# -- the read ----------------------------------------------------------------------------

#: The words a read command prints for a server error: an HTTP status of 500 to 599, as
#: `HTTP 502` or `502 Bad Gateway`, or the name of one.
SERVER_ERROR = re.compile(
    r"\bHTTP(?:/[\d.]+)?:? 5\d\d\b|\b5\d\d (?:Server Error|Internal Server Error|Bad Gateway|"
    r"Service Unavailable|Gateway Time-?out)\b|\b(?:Internal Server Error|Bad Gateway|"
    r"Service Unavailable|Gateway Time-?out)\b", re.IGNORECASE)


class ReadFailed(Exception):
    """A read of CI that gave nothing: `command` is the argv that failed, `why` says how.
    `is_server_error` is whether `why` or `said`, the command's whole error output, names a
    server error (`SERVER_ERROR`)."""

    def __init__(self, command: Sequence[str], why: str, *, said: str = ""):
        super().__init__(f"{shlex.join(command)}: {why}")
        self.command = tuple(command)
        self.why = why
        self.is_server_error = bool(SERVER_ERROR.search(why) or SERVER_ERROR.search(said))


class KeyringLocked(ReadFailed):
    """A GitHub CLI command put off until the keyring can supply its credentials."""


def require_auth(argv: Sequence[str], *, env: Mapping[str, str], cwd) -> None:
    if gh_auth.locked(argv, env=env, cwd=cwd):
        raise KeyringLocked(argv, f"{gh_auth.LOCKED}. {gh_auth.UNLOCK}")


@dataclass(frozen=True)
class Reading:
    """What a read of CI found at `tip`: the argvs of `status` and `ids` that ran, each
    workflow as `reading` gives it, the `whole` reading, and the argv of each `jobs`
    command that ran."""

    tip: str
    status_argv: tuple[str, ...]
    ids_argv: tuple[str, ...]
    workflows: tuple[dict, ...]
    whole: str
    jobs_argvs: tuple[tuple[str, ...], ...] = ()


def _output(argv: Sequence[str], *, cwd, timeout_s: float,
            env: Mapping[str, str] | None = None) -> bytes:
    """What `argv` printed on its standard output. Raises `ReadFailed` when it fails."""
    if env is None:
        env = gitreads.git_env()
    require_auth(argv, env=env, cwd=cwd)
    try:
        done = proc.run(list(argv), timeout_s=timeout_s, env=env,
                        cwd=cwd)
    except subprocess.TimeoutExpired:
        raise ReadFailed(argv, f"ran past its limit of {timeout_s:g} s") from None
    except OSError as exc:
        raise ReadFailed(argv, f"could not be started: {exc}") from None
    if done.returncode != 0:
        error = (done.stderr or b"").decode(errors="replace").strip()
        said = error.splitlines()
        tail = f": {said[-1]}" if said else ""
        raise ReadFailed(argv, f"exited {done.returncode}{tail}", said=error)
    return done.stdout or b""


def _json(argv: Sequence[str], *, cwd, timeout_s: float):
    try:
        found = json.loads(_output(argv, cwd=cwd, timeout_s=timeout_s))
    except ValueError:
        raise ReadFailed(argv, "printed something that is not JSON") from None
    if not isinstance(found, list) or not all(isinstance(one, dict) for one in found):
        raise ReadFailed(argv, "printed JSON that is not a list of objects")
    return found


def parse_job_pages(text: str) -> list[dict]:
    """The jobs of every page `gh api --paginate` printed: one JSON object per page,
    one after another, each with its `jobs`."""
    decoder = json.JSONDecoder()
    jobs: list[dict] = []
    position = 0
    text = text.strip()
    while position < len(text):
        page, position = decoder.raw_decode(text, position)
        while position < len(text) and text[position].isspace():
            position += 1
        if not isinstance(page, dict) or not isinstance(page.get("jobs"), list):
            raise ValueError("a page with no list of jobs")
        jobs += [one for one in page["jobs"] if isinstance(one, dict)]
    return jobs


def _ids(argv: Sequence[str], found: list[dict]) -> dict[str, object]:
    ids: dict[str, object] = {}
    for one in found:
        if "id" not in one or not isinstance(one.get("path"), str):
            raise ReadFailed(argv, f"printed an object with no id or path: {one!r}")
        if one["path"] in ids:
            raise ReadFailed(argv, f"printed two workflows with the path {one['path']}")
        ids[one["path"]] = one["id"]
    return ids


def _runs(argv: Sequence[str], found: list[dict]) -> list[dict]:
    for one in found:
        missing = [field for field in _STATUS_FIELDS if field not in one]
        if missing:
            raise ReadFailed(argv, f"printed a run with no {', '.join(missing)}: {one!r}")
    return found


def _word(run: Mapping) -> str:
    if run.get("status") != "completed":
        return PENDING
    if run.get("conclusion") == CANCELLED:
        return CANCELLED
    return GREEN if run.get("conclusion") == "success" else RED


def _whole(words: Sequence[str]) -> str:
    """`green` when every word is `green` or `skipped`, else the first of `_FIRST` that
    one is."""
    return GREEN if all(word in (GREEN, SKIPPED) for word in words) else next(
        word for word in _FIRST if word in words)


def matches(pattern: str, name: str) -> bool:
    """Whether the job name `name` matches the `matrix` pattern `pattern`, each `*` in it
    standing for any text, the rest for itself."""
    return re.fullmatch(".*".join(map(re.escape, pattern.split("*"))), name) is not None


def stood_for(stands_for: Mapping[str, str], job: str) -> str | None:
    """The job of the target's full run `job` stands for: the value of `stands_for`'s
    key equal to `job`, else that of its first key holding a `*` that `job` matches
    (`matches`), in the table's order, else None."""
    if job in stands_for:
        return stands_for[job]
    return next((stood for key, stood in stands_for.items()
                 if "*" in key and matches(key, job)), None)


def _job_words(flow: Workflow, run: Mapping, jobs: Sequence[Mapping],
               picked_of: Callable[[Mapping], Mapping[str | None, list[str]]] | None = None,
               ) -> tuple[list[dict], list[str] | None]:
    """Each job `flow` names, and each its `matrix` patterns match, as `{"name",
    "reading", "url"}` (a pattern's also with `matrix`), read from the run's `jobs`; and
    the packages its pick job picked, read by `picked_of` (`picks_in`'s form), None
    where none were read."""
    ended = run.get("status") == "completed"
    missing = ABSENT if ended else PENDING
    each: list[tuple[dict, Mapping | None]] = []
    for name in flow.jobs or ():
        job = next((one for one in jobs if one.get("name") == name), None)
        each.append(({"name": name, "reading": missing if job is None else _word(job),
                      "url": None if job is None else job.get("url")}, job))
    for pattern in flow.matrix:
        found = [one for one in jobs if str(one.get("name")) not in (flow.jobs or ())
                 and matches(pattern, str(one.get("name")))]
        each += [({"name": str(job.get("name")), "matrix": pattern,
                   "reading": _word(job), "url": job.get("url")}, job) for job in found]
        if not found:
            each.append(({"name": pattern, "matrix": pattern, "reading": missing,
                          "url": None}, None))
    pick = next((job for one, job in each
                 if flow.pick is not None and one["name"] == flow.pick
                 and "matrix" not in one and one["reading"] == GREEN), None)
    if pick is None:
        return [one for one, _job in each], None
    picks = picked_of(pick) if picked_of is not None else None
    for one, job in each:
        # A job the entry names as itself never reads skipped: a skip of one is a lost
        # check, not one the pick left out.
        if "matrix" not in one:
            continue
        if job is None:
            # A pattern no job matches: skipped only where the pick picked nothing for it.
            if (one["reading"] in (ABSENT, PENDING) and picks is not None
                    and not picks.get(one["matrix"], picks[None])):
                one["reading"] = SKIPPED
        elif job.get("status") == "completed" and job.get("conclusion") == "skipped":
            one["reading"] = SKIPPED
    return [one for one, _job in each], None if picks is None else list(picks[None])


def run_of(flow: Workflow, ids: Mapping[str, object], runs: Sequence[Mapping],
           tip: str) -> Mapping | None:
    """The run `flow` is read by at `tip`: of the `runs` of its file's id (by `ids`)
    whose `headSha` is `tip`, the newest by `createdAt`, the first listed on a tie; None
    when there is none."""
    if flow.path not in ids:
        return None
    wanted = ids[flow.path]
    newest = None
    for run in runs:
        if run.get("workflowDatabaseId") != wanted or run.get("headSha") != tip:
            continue
        # The first listed wins a tie.
        if newest is None or str(run.get("createdAt")) > str(newest.get("createdAt")):
            newest = run
    return newest


def reading(workflows: Sequence[str | Workflow], ids: Mapping[str, object],
            runs: Sequence[Mapping], tip: str, *,
            jobs_of: Callable[[Mapping], Sequence[Mapping]] | None = None,
            picked_of: Callable[[Mapping], Mapping[str | None, list[str]]] | None = None,
            ) -> tuple[tuple[dict, ...], str]:
    """Each workflow of `workflows` as `{"path", "id", "reading", "url"}`, read from the
    `ids` by path and the `runs` at `tip`, and the whole reading. A workflow read by its
    jobs also holds `jobs`, each as `{"name", "reading", "url"}`, read from what
    `jobs_of` gives for its run, or each `absent` where it has no run at `tip`; with
    `matrix` patterns, a `pick` job or `stands_for` it names them too (`matrix`, `pick`,
    `stands_for`), and the packages its green pick job picked, which `picked_of` reads
    from that job in `picks_in`'s form, as `picked`."""
    each = []
    for flow in workflows:
        flow = flow if isinstance(flow, Workflow) else Workflow(flow)
        wanted = ids.get(flow.path)
        newest = run_of(flow, ids, runs, tip)
        one = {"path": flow.path, "id": wanted,
               "reading": ABSENT if newest is None else _word(newest),
               "url": None if newest is None else newest.get("url")}
        if flow.matrix:
            one["matrix"] = list(flow.matrix)
        if flow.pick is not None:
            one["pick"] = flow.pick
        if flow.stands_for:
            one["stands_for"] = dict(flow.stands_for)
        if flow.jobs is not None and newest is None:
            one["jobs"] = [{"name": name, "reading": ABSENT, "url": None}
                           for name in flow.jobs] + [
                {"name": pattern, "matrix": pattern, "reading": ABSENT, "url": None}
                for pattern in flow.matrix]
        elif flow.jobs is not None:
            one["jobs"], picked = _job_words(
                flow, newest, jobs_of(newest) if jobs_of is not None else (), picked_of)
            if picked is not None:
                one["picked"] = picked
            one["reading"] = _whole([job["reading"] for job in one["jobs"]])
        each.append(one)
    return tuple(each), _whole([one["reading"] for one in each])


def _jobs(argv: Sequence[str], found: list[dict]) -> list[dict]:
    for one in found:
        missing = [field for field in _JOB_FIELDS if field not in one]
        if missing:
            raise ReadFailed(argv, f"printed a job with no {', '.join(missing)}: {one!r}")
    return found


def read(found: Declared, *, values: Mapping[str, str], cwd) -> Reading:
    """Read CI at the tip `values["tip"]` by the setting's full workflows
    (`Declared.full_workflows`), running its commands in `cwd`. Raises `ReadFailed` for
    a failed read."""
    return read_runs(found, values=values, cwd=cwd)[0]


@gh_auth.group()
def read_runs(found: Declared, *, values: Mapping[str, str], cwd,
              is_candidate: bool = False,
              is_build: bool = False,
              pushed_ref: str | None = None) -> tuple[Reading, tuple[dict, ...]]:
    """`read`'s reading, by the candidate's workflows with `is_candidate`
    (`Declared.candidate_workflows`), or by a build's checked by CI with `is_build`
    (`Declared.build_workflows`), and the runs at the tip that each workflow read
    (`run_of`: the newest of its file's runs there), as the `status` command printed
    them. With `pushed_ref`, only a push to that branch supplies a run."""
    status = tuple(checking.fill(found.status, values))
    ids = tuple(checking.fill(found.ids, values))
    runs = _runs(status, _json(status, cwd=cwd, timeout_s=found.status_timeout_s))
    by_path = _ids(ids, _json(ids, cwd=cwd, timeout_s=found.status_timeout_s))
    jobs_argvs: list[tuple[str, ...]] = []

    def jobs_of(run: Mapping) -> list[dict]:
        if run.get("databaseId") is None:
            raise ReadFailed(status, f"printed a run with no databaseId: {dict(run)!r}")
        argv, jobs = run_jobs(found, str(run["databaseId"]), values=values, cwd=cwd)
        jobs_argvs.append(argv)
        return jobs

    def picked_of(job: Mapping) -> dict[str | None, list[str]]:
        if job.get("databaseId") is None:
            raise ReadFailed(found.jobs or JOBS, f"printed a pick job with no databaseId: "
                                         f"{dict(job)!r}")
        named = gh_repo(found)
        argv = tuple(word.replace(JOB, str(job["databaseId"]))
                     for word in gh_api_argv(PICK_LOG, named[1] if named else None))
        return picks_in(argv, _output(argv, cwd=cwd, timeout_s=found.status_timeout_s)
                        .decode(errors="replace"))

    flows = (found.candidate_workflows if is_candidate
             else found.build_workflows if is_build else found.full_workflows)
    if pushed_ref is not None:
        flow_ids = {by_path.get(flow.path) for flow in flows}
        runs = [run for run in runs
                if run.get("headSha") == values["tip"]
                and run.get("workflowDatabaseId") in flow_ids
                and _from_push(found, run, pushed_ref, cwd=cwd)]
    each, whole = reading(flows, by_path, runs, values["tip"], jobs_of=jobs_of,
                          picked_of=picked_of)
    read_by: list[dict] = []
    for flow in flows:
        run = run_of(flow, by_path, runs, values["tip"])
        if run is not None and not any(run is one for one in read_by):
            read_by.append(run)
    return (Reading(values["tip"], status, ids, each, whole, tuple(jobs_argvs)),
            tuple(read_by))


def _from_push(found: Declared, run: dict, ref: str, *, cwd) -> bool:
    """Whether this run came from a push to the recorded batch ref."""
    if (run.get("databaseId") is None or run.get("headBranch", ref) != ref
            or run.get("event", "push") != "push"):
        return False
    if "headBranch" not in run or "event" not in run:
        # Custom status commands may omit the source of the run.
        argv = ("gh", "run", "view", str(run["databaseId"]), "--json", "headBranch,event",
                *gh_repo(found))
        try:
            source = json.loads(_output(argv, cwd=cwd, timeout_s=found.status_timeout_s))
        except ValueError:
            raise ReadFailed(argv, "printed something that is not JSON") from None
        if not isinstance(source, dict):
            raise ReadFailed(argv, "printed JSON that is not an object")
        run = source
    return run.get("headBranch") == ref and run.get("event") == "push"


def picks_in(argv: Sequence[str], log: str) -> dict[str | None, list[str]]:
    """What a pick job's `log` names: under None the packages, the JSON list after
    `picked: ` on its last line that holds one, and under each `matrix` pattern what it
    picked for that pattern, the JSON list after `picked for <pattern>: ` on its last
    line that holds one. Raises `ReadFailed`, naming `argv`, when no line names the
    packages."""
    found: dict[str | None, list[str]] = {}
    for line in log.splitlines():
        match = _PICKED.search(line)
        if match is None:
            continue
        try:
            names = json.loads(match.group(2))
        except ValueError:
            continue
        if isinstance(names, list) and all(isinstance(one, str) for one in names):
            found[match.group(1)] = names
    if None not in found:
        raise ReadFailed(argv, "printed no line picked: <JSON list of names>")
    return found


def gh_api_argv(argv: Sequence[str], slug: str | None = None) -> tuple[str, ...]:
    """The `gh api` `argv` with its repository filled from `[HOST/]OWNER/REPO`.
    With a host, pass it as `--hostname` and put only `OWNER/REPO` in the API path;
    with no `slug`, leave gh's own repository placeholders for its worktree remote."""
    repo = slug or OWN_SLUG
    hostname = None
    if slug is not None:
        parts = slug.split("/")
        if len(parts) == 3 and all(parts):
            hostname, owner, name = parts
            repo = f"{owner}/{name}"
    filled = tuple(word.replace("{slug}", repo) for word in argv)
    if hostname is None:
        return filled
    return (*filled[:2], "--hostname", hostname, *filled[2:])


def gh_repo(found: Declared) -> tuple[str, ...]:
    """The `--repo` argument the setting's `status`, `ids` or `jobs` command gives gh,
    the first found, as `("--repo", NAME)`; empty when none gives one."""
    for argv in (found.status, found.ids, *((found.jobs,) if found.jobs is not None else ())):
        for index, word in enumerate(argv):
            if word in ("--repo", "-R") and index + 1 < len(argv):
                return ("--repo", argv[index + 1])
            if word.startswith("--repo="):
                return ("--repo", word.removeprefix("--repo="))
    return ()


def run_jobs(found: Declared, run: str, *, values: Mapping[str, str],
             cwd) -> tuple[tuple[str, ...], list[dict]]:
    """The jobs of the run `run` by its configured command, or by the built-in paged
    read, each with `name`, `status`, `conclusion`, `databaseId`, `url` and, when the
    host gives it, `startedAt`; and the argv that ran. Raises `ReadFailed` for a failed
    read."""
    if found.jobs is not None:
        argv = tuple(word.replace(RUN, run) for word in checking.fill(found.jobs, values))
        return argv, _jobs(argv, _json(argv, cwd=cwd, timeout_s=found.status_timeout_s))

    named = gh_repo(found)
    argv = tuple(word.replace(RUN, run)
                 for word in gh_api_argv(JOBS, named[1] if named else None))
    try:
        pages = parse_job_pages(
            _output(argv, cwd=cwd, timeout_s=found.status_timeout_s).decode(errors="replace"))
    except ValueError:
        raise ReadFailed(argv, "printed something that is not pages of jobs") from None
    jobs = [{**{field: one[field] for field in _JOB_FIELDS if field in one},
             "createdAt": one.get("created_at"),
             "databaseId": one.get("id"),
             "labels": one.get("labels"),
             "runner": one.get("runner_name"),
             "startedAt": one.get("started_at"),
             "url": one.get("html_url")}
            for one in pages]
    return argv, _jobs(argv, jobs)


# -- what the gate reads -----------------------------------------------------------------

def newest(state: states.State, stage: str, tip: str | None = None) -> dict | None:
    """The newest `ci.read` of the stage's last build, or with `tip` the newest at that
    commit; None when there is none."""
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


def why_not(state: states.State, stage: str, *, tip: str, now: Now) -> str | None:
    """Why CI's form of the check gate is not met for the stage at `tip`, apart from the
    target, in words; None when it is."""
    found = newest(state, stage, tip)
    if found is None:
        return f"CI has no reading on record for {stage} at {tip[:12]}"
    named = [_named(one) for one in found.get("workflows") or ()]
    if named != [one.named for one in now.workflows]:
        return (f"CI was read at {tip[:12]} for {_names(named)}, and the workflows "
                f"named now are {_names(one.named for one in now.workflows)}")
    if found.get("reading") != GREEN:
        return f"CI reads {found.get('reading')} at {tip[:12]}"
    if now.local is not None:
        missing = checking.why_not(state, stage, LOCAL, tip=tip, argv=now.local)
        if missing is not None:
            return missing
    return None


def candidate_why_not(state: states.State, stage: str, *, tip: str,
                      has_local: bool) -> str | None:
    """Why a queue member's check is not met at `tip` by its candidate, in words; None
    when it is: the newest `ci.read` at `tip` names a candidate and reads green, or red
    only on failures excused as the target's own (`excused`, each `{"job", "test"}`),
    and the newest `check.local` at `tip` names that candidate and passed or has its job
    `local` excused. With no `has_local` (the repo's `local` is `none`), a missing
    `check.local` is no reason."""
    found = newest(state, stage, tip)
    if found is None or not found.get("candidate"):
        return f"no candidate of {stage}'s at {tip[:12]} was read"
    if found.get("reading") != GREEN and not (found.get("reading") == RED
                                              and found.get("excused")):
        return (f"the candidate {str(found['candidate'])[:12]} reads "
                f"{found.get('reading')}")
    local = checking.newest(state, stage, LOCAL)
    if local is None or local.get("commit") != tip \
            or local.get("candidate") != found["candidate"]:
        if has_local:
            return f"no {LOCAL} ran at the candidate {str(found['candidate'])[:12]}"
        return None
    if (local.get("exit_code") != 0
            and not any(one.get("job") == LOCAL_JOB for one in found.get("excused") or ())):
        return f"{LOCAL} exited {local.get('exit_code')} at the candidate"
    return None


def build_why_not(state: states.State, stage: str, *, tip: str, now: Now) -> str | None:
    """Why a queue project's check by CI is not met for the stage at `tip`, in words;
    None when it is: the newest `check.ran` of the build by CI is at `tip`, exited 0,
    and names the workflows `now` names."""
    found = checking.newest_by_ci(state, stage)
    if found is None:
        return f"{stage} has no check by CI on record"
    if found.get("commit") != tip:
        return (f"the newest check by CI of {stage} was at "
                f"{str(found.get('commit'))[:12]}, not at the tip {tip[:12]}")
    named = [_named(one) for one in found.get("workflows") or ()]
    if named != [one.named for one in now.workflows]:
        return (f"the check by CI at {tip[:12]} read {_names(named)}, and the workflows "
                f"named now are {_names(one.named for one in now.workflows)}")
    if found.get("exit_code") != 0:
        return (f"the check by CI at {tip[:12]} exited {found.get('exit_code')}: CI "
                "read red there")
    return None


def _named(recorded: Mapping) -> tuple:
    """A workflow of a `ci.read` record as the setting names one (`Workflow.named`): its
    path, the names of the jobs read by name (None where the whole run was read), its
    `matrix` patterns and its `pick` job."""
    jobs = recorded.get("jobs")
    return (str(recorded.get("path")),
            None if jobs is None else tuple(str(one.get("name")) for one in jobs
                                            if "matrix" not in one),
            tuple(str(one) for one in recorded.get("matrix") or ()),
            recorded.get("pick"))


def _names(named) -> str:
    def one(path, jobs, matrix, _pick) -> str:
        if jobs is None:
            return path
        return f"{path} (jobs {', '.join((*jobs, *matrix))})"

    return ", ".join(one(*each) for each in named)


def met(state: states.State, stage: str, *, tip: str, now: Now) -> bool:
    """Whether CI's form of the check gate is met for the stage at `tip`, apart from
    the target."""
    return why_not(state, stage, tip=tip, now=now) is None


__all__ = [
    "ABSENT",
    "BRANCH",
    "CANCELLED",
    "Declared",
    "GREEN",
    "IDS",
    "IGNORE_OPTION",
    "JOB",
    "JOBS",
    "KeyringLocked",
    "LOCAL",
    "LOCAL_JOB",
    "Move",
    "NONE",
    "Now",
    "OWN_SLUG",
    "PENDING",
    "PICK_LOG",
    "READ",
    "RED",
    "RUN",
    "Reach",
    "ReadFailed",
    "Reading",
    "Retest",
    "SERVER_ERROR",
    "SKIPPED",
    "STATUS",
    "STATUS_TIMEOUT_S",
    "Workflow",
    "branch_problem",
    "build_why_not",
    "candidate_why_not",
    "declared",
    "gh_api_argv",
    "gh_repo",
    "ignore_words",
    "matches",
    "met",
    "newest",
    "now_of",
    "overlap_problem",
    "packages_command",
    "parse_job_pages",
    "picks_in",
    "prefix_of",
    "reach_ignores",
    "read",
    "read_runs",
    "require_auth",
    "reading",
    "ref_for",
    "ref_problem",
    "run_jobs",
    "run_of",
    "run_packages",
    "run_reach",
    "stood_for",
    "why_not",
]
