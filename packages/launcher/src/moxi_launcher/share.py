"""How the run queue shares each lane's places between projects.

A lane is a rotation entry, with its `max_running` places, or the command lane, with
`queue.commands_max`. The queue adds no places: each lane's free place goes to the
project with the fewest jobs running on that lane among the projects with waiting work
the lane can take.

A job counts as the project its work belongs to (`project_of`): its round's project when
it carries a round step (the round key's part before `/`, the whole key without one), else
the registered project of its folder (its held place, else its `cwd`), as projects' read
API maps a path (`for_paths`, interface 2). Every other job counts in one group,
`NO_PROJECT`: a job with no folder, a folder in no registered project, and every job
outside a round while projects is not installed, is too old to offer `for_paths`, or
its read fails or raises. A fork-base job counts for no project.

`read` reads the projects of a set of jobs, with one call of `for_paths` for every
folder of a job outside a round, and counts each project's launching and running jobs;
`queue_store.shared_order` merges the walk's order by it.

`Share` keeps, for one pick, the jobs running on each lane by project and what the walk
has found. `walk` gives the pick's jobs in the merged order, then the jobs the walk passed
over only for `share` again, with the contenders that were walked and could not start left
out, until a pass starts no job and finds no more that can't start. `passes` answers the pass-over: a job of project P that would
take lane E passes it over (`share E`, `share commands` for the command lane) while some
other project Q has a contender for E and fewer jobs running on E than P has. A
contender for E is a job of the walk, continuing or waiting and not a fork base, not
held, whose work E takes and whose harnesses include E's (any command job, for the
command lane), and that the walk has not found unable to start on E: refused there (its
row, its tier, no room, a backoff) or held by the memory gate. A job at a level that runs
`alone` is never passed over.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from . import queue_store, round_step

#: projects' read API interface that maps paths to projects (`for_paths`).
PATHS_INTERFACE = 2
#: The project of a job that neither a round nor a registered project names.
NO_PROJECT = "(none)"
#: The pass-over's reason code, and the word its reason names the command lane by.
SHARE = "share"
COMMANDS = "commands"
#: The walk's reason codes that say a job can't start on the entry they name.
REFUSED_ON = ("backoff", "full", "no-room", "row-refused", round_step.NO_TIER_MODEL)

#: A lane: a rotation entry's name, or None for the command lane.
Lane = str | None


@dataclass(frozen=True)
class Projects:
    """A read of jobs' projects: `of` each job's project by its `seq` (a fork-base job
    has none), `running` each project's launching and running jobs."""

    of: Mapping[int, str]
    running: Mapping[str, int]


def round_project(job: queue_store.Job) -> str | None:
    """The project of the round `job`'s round step names, or None without one."""
    mark = job.settings.get(round_step.ROUND_STEP)
    name = mark.get("round") if isinstance(mark, Mapping) else None
    if not isinstance(name, str) or not name:
        return None
    return name.partition("/")[0] or name


def work_dir_of(job: queue_store.Job) -> str | None:
    """The directory `job` runs in, as its project is read: its held place, else its
    `cwd`."""
    return job.place or job.cwd or None


def project_of(job: queue_store.Job, keys: Mapping[str, str | None]) -> str:
    """The project `job` counts as: its round's, else its folder's key in `keys` (a
    `for_paths` answer), else `NO_PROJECT`."""
    found = round_project(job)
    if found is not None:
        return found
    key = keys.get(work_dir_of(job) or "")
    return key if isinstance(key, str) and key else NO_PROJECT


def installed_for_paths() -> Callable[[Iterable[str]], Mapping[str, str | None]] | None:
    """projects' `for_paths` as installed, or None: projects not installed, not loaded,
    or too old to offer `PATHS_INTERFACE`."""
    from moxi import modules

    if not modules.available("projects"):
        return None
    found = modules.load("projects", interface=PATHS_INTERFACE)
    call = getattr(found.api, "for_paths", None) if found.ok else None
    return call if callable(call) else None


def dir_keys(work_dirs: Iterable[str], *, for_paths: Any = ...
             ) -> dict[str, str | None]:
    """Each of `work_dirs` mapped to its project's key by one call of `for_paths`
    (left out, the installed one); empty when there is none or the call fails."""
    from moxi.paths import UnfencedTest

    wanted = sorted({one for one in work_dirs if one})
    if not wanted:
        return {}
    try:
        call = installed_for_paths() if for_paths is ... else for_paths
        found = call(wanted) if call is not None else {}
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- unread: every such job counts as NO_PROJECT
        return {}
    if not isinstance(found, Mapping):
        return {}
    return {str(path): key for path, key in found.items()}


def read(jobs: Iterable[queue_store.Job], *, for_paths: Any = ...) -> Projects:
    """The projects of the jobs of `jobs` not ended, fork bases left out, and each
    project's launching and running jobs."""
    found = [job for job in jobs if not job.ended and not job.settings.get("base")]
    keys = dir_keys((work_dir_of(job) or "" for job in found
                     if round_project(job) is None), for_paths=for_paths)
    of = {job.seq: project_of(job, keys) for job in found}
    running: dict[str, int] = {}
    for job in found:
        if job.state in ("launching", "running"):
            running[of[job.seq]] = running.get(of[job.seq], 0) + 1
    return Projects(of, running)


def takes(lane: Any, job: queue_store.Job) -> bool:
    """Whether `lane` (a rotation entry, or None for the command lane) takes `job`'s
    work and harness."""
    if lane is None:
        return job.is_command
    harnesses = job.harnesses
    return not job.is_command and lane.takes(job.work) \
        and (not harnesses or lane.harness in harnesses)


def refused_on(reasons: Iterable[str]) -> set[str]:
    """The entries the walk's `reasons` say a job can't start on (`REFUSED_ON`)."""
    out = set()
    for reason in reasons:
        code, _, rest = reason.partition(" ")
        if code in REFUSED_ON and rest:
            out.add(rest.split(" ", 1)[0].removesuffix(":"))
    return out


class Share:
    """One pick's share of the lanes. `jobs` are the pick's: those it walks and those
    launching or running; `projects` is their read (`read`, made here with `for_paths`
    when left out), `levels` where each walked job stands (`levels_read.Placed`), and
    `is_held` says whether a job is held before the walk."""

    def __init__(self, jobs: Iterable[queue_store.Job], *,
                 levels: Mapping[int, Any] | None,
                 is_held: Callable[[queue_store.Job], bool],
                 projects: Projects | None = None, for_paths: Any = ...) -> None:
        found = list(jobs)
        self.projects = projects if projects is not None else read(found,
                                                                   for_paths=for_paths)
        self.levels = levels or {}
        self._is_held = is_held
        self.on_lane: dict[Lane, dict[str, int]] = {}
        for job in found:
            if job.state in ("launching", "running") and job.seq in self.projects.of \
                    and (job.is_command or job.entry):
                self._count(None if job.is_command else job.entry, job)
        self.order: list[queue_store.Job] = []
        self.held: dict[int, bool] = {}
        self.out: set[tuple[int, Lane]] = set()
        self.started: set[int] = set()
        self.deferred: list[queue_store.Job] = []
        self.last = False
        self._trying: tuple[int, Lane] | None = None

    def project(self, job: queue_store.Job) -> str | None:
        """The project `job` counts as; None for a job that counts for none."""
        return self.projects.of.get(job.seq)

    def walk(self, order: Sequence[queue_store.Job]) -> Iterator[queue_store.Job]:
        """`order` merged project by project (`queue_store.shared_order`), then the jobs
        passed over only for `share` again, for as long as a pass changes who contends: a
        job started, or found unable to start. The last pass changes nothing more, and a
        job's wait is written in it."""
        self.order = queue_store.shared_order(order, self.levels, self.projects)
        for job in self.order:
            yield job
            self._settle()
        changed = self._found() != (0, 0)
        while self.deferred:
            again, self.deferred = self.deferred, []
            before, self.last = self._found(), not changed
            for job in again:
                yield job
                self._settle()
            changed = self._found() != before

    def passes(self, job: queue_store.Job, lane: Any) -> str | None:
        """`share <entry>` (`share commands` for the command lane, `lane` None) while
        `job` passes `lane` over for another project's contender; else None."""
        mine = self.project(job)
        name = lane.name if lane is not None else None
        if mine is None or self._alone(job):
            return None
        counts = self.on_lane.get(name, {})
        if counts.get(mine, 0) == 0:
            return None
        for other in self.order:
            theirs = self.project(other)
            if theirs is None or theirs == mine or counts.get(theirs, 0) >= counts[mine]:
                continue
            if self._contends(other, lane, name):
                return f"{SHARE} {name if name is not None else COMMANDS}"
        return None

    def note_held(self, job: queue_store.Job) -> None:
        """The walk found `job` held before it walked."""
        self.held[job.seq] = True

    def walked(self, job: queue_store.Job, reasons: Sequence[str], *, lane: Any = None,
               to_start: bool = False) -> bool:
        """Keep what the walk found for `job`: each entry its `reasons` say it can't
        start on, and the lane it goes on to start on when `to_start` (`lane` None for
        the command lane). True when the job waits only for `share` before the last pass:
        it is walked again after the others, and its wait is written in that pass."""
        for entry in refused_on(reasons):
            self.out.add((job.seq, entry))
        if job.is_command and any(r.partition(" ")[0] != SHARE for r in reasons):
            self.out.add((job.seq, None))
        if to_start:
            self._trying = (job.seq, lane.name if lane is not None else None)
            return False
        if not self.last and any(r.partition(" ")[0] == SHARE for r in reasons):
            self.deferred.append(job)
            return True
        return False

    def note_started(self, job: queue_store.Job | None, lane: Any) -> None:
        """Count `job`, started on `lane` (None for the command lane), when it
        launches."""
        if job is None or job.state not in ("launching", "running"):
            return
        self.started.add(job.seq)
        if job.seq in self.projects.of:
            self._count(lane.name if lane is not None else None, job)

    # -- inside --------------------------------------------------------------------------

    def _found(self) -> tuple[int, int]:
        """How much the walk has found that changes who contends; it only grows."""
        return len(self.started), len(self.out)

    def _count(self, name: Lane, job: queue_store.Job) -> None:
        counts = self.on_lane.setdefault(name, {})
        project = self.projects.of[job.seq]
        counts[project] = counts.get(project, 0) + 1

    def _alone(self, job: queue_store.Job) -> bool:
        placed = self.levels.get(job.seq)
        return placed is not None and getattr(placed, "alone", False) is True

    def _settle(self) -> None:
        """A job that went on to start and did not is out of its lane's contenders."""
        if self._trying is not None and self._trying[0] not in self.started:
            self.out.add(self._trying)
        self._trying = None

    def _contends(self, job: queue_store.Job, lane: Any, name: Lane) -> bool:
        if job.seq in self.started or (job.seq, name) in self.out \
                or job.state not in queue_store.PICKABLE or not takes(lane, job):
            return False
        if job.seq not in self.held:
            self.held[job.seq] = bool(self._is_held(job))
        return not self.held[job.seq]


__all__ = ["COMMANDS", "NO_PROJECT", "PATHS_INTERFACE", "Projects", "REFUSED_ON", "SHARE",
           "Share", "dir_keys", "installed_for_paths", "project_of", "read",
           "refused_on", "round_project", "takes", "work_dir_of"]
