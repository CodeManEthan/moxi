"""`check`: run a build's check, or a command step of the user's own, at its tip and
record the run; and what a gate compares.

**What a gate compares.** The project's whole check has one rule, which every reader goes
by (`why_not`, `passes`): the newest whole check at tip `T` that ran to its end decides
(`deciding`), wherever it ran and whatever `check_by` reads. A cut, a run ended at its
time limit, for memory, by a signal or with `TRY_AGAIN_EXIT` (`is_cut`), decides nothing,
and neither does a `check.unfinished`. The deciding run meets the check when it exited 0
and, for a run on this machine, when the words it was declared with (`declared` on its
record: `check.scoped`, or `check.command` for a full run, before any placeholder or
figure is filled in) are ones the settings give now (`declared_now`). A record with no
`declared` is compared by its argv, as below, with the argv the check gives now
(`argv_now`). A run on a lane or in the cloud is compared with nothing: its green stands
when the lane's words or figures change, when the lane is removed and when `check_by`
changes. A run by CI meets only CI's own gate (`ci.build_why_not`), and a later one of
its reds hides an older green as any other's does.

Any other step's gate reads the newest `check.ran` of the build whose `step` is that
step's name (`newest`). It passes at `T` when that record's commit is `T`, its exit code
is 0, and its argv is the argv the step's command gives now, its placeholders filled for
the build at `T`: for a command step of the user's own (`check --step NAME`), the `argv`
of the step's entry in the round's recorded flow (`step_entry`). A run of one step is
never read for another. Words are compared one by one through `places.expand_home`: a run
recorded with a path under the home folder as `~` counts against the command that names
the whole path.

**A queue project's check** (`land = "queue"`) is the repo's `check.scoped` command,
`{base}` filled in with the merge-base of `T` and the target's head: the check of the
packages the build touched; the candidate's CI run adds every package that depends on
them. It pushes nothing and reads no CI.
Its optional `check.pick` command runs once in the worktree before the run takes its
ticket, through `ci.run_packages`, with the merge-base filling `{base}`. A successful
pick travels in the ticket, holder and `check.ran`; a failed one is said once and the
check continues without it. A full check, command step and `ci.local` run no pick.
`--full` runs the repo's `check.command` there instead, as in any other project, and
records it; `land` is neither read for it nor changed. The step is met at `T` by a pass of
either command as the settings give it now (`steps.Seen.declared`; `steps.Seen.check` and
`steps.Seen.full_check` for a record compared by its argv). The scoped argv fills `{base}`
with the deciding run's own `merge_base`, and with the merge-base read from git where none
is at `T`; the merge-base of `T` and the target does not change as the target moves
forward, so the record stays good while the build waits in the queue.

**A queue project's check by CI** (`check_by = "ci"`, read only where `land` is
`"queue"` and `ci` names a `ref`: `by_ci`) runs nothing here. With neither `step` nor
`full`, the check pushes the tip to CI's own ref as a check by CI does in any project
(`_push`), reads the runs of `ci.build_workflows` at the tip (`ci.read_runs` with
`is_build`), and records the `ci.read`, with the ids of the runs it read (`run`). Where
that reading is green or red it records a `check.ran` beside it under the step `check`
with `by = "ci"` (`BY_CI`): the tip, the merge-base, the `workflows` as the read gave
them, the `run` ids and the exit code, 0 for green and 1 for red; a pending or absent
reading writes no `check.ran`. Such a check runs no pick, no `ci.local`, no pre-check
gate and no `skip_passed` hand-on. It refuses a branch that is the target, one named
`main` (`MAIN`), and one starting as a queue candidate's does
(`queue_file.BRANCH_PREFIX`), since another workflow runs on CI's own ref of each.
`--full` still runs the repo's `check.command` here, and a build checked by CI runs no
pre-check gate before it either. The step is met by the newest such `check.ran` as
`ci.build_why_not` reads it, or by a run here, on a lane or in the cloud that decides at
the tip and meets the rule above.

**The command line** is split as a shell would split it and run with no shell; a step of
the user's own gives its words as a list. Each word may hold the placeholders `{round}`, `{stage}`, `{repo}`, `{root}`, `{branch}`, `{tip}`
and `{into}`, filled in for the build (`fill`); any other text in braces is left as it is.
The repo's check and `ci.local` may also hold `{memory_mib}` and `{workers}`, filled in as
their words are read with their own table's `memory_mib` and `workers`
(`settings.fill_figures`), each left as written where that table declares none. The
project's own check may hold `{memory_high_mib}` and `{memory_max_mib}` too, the memory
figures of the scope its tests run in, filled the same way from the check table's keys of
those names (`settings.SCOPE_MEMORY_KEYS`). A figure that is a key of the table is no
part of the words a run is declared with, so changing it leaves a recorded run counting.

**The run** (`check`), through the write path, with the round's lock held only to read
and to append:

1. Under the lock: the build of the stage is open; its repo declares a check, or the
   round's flow has the command step named; the build has no open finding; its
   worktree was made on this machine and is there, has the build's branch checked out
   and holds nothing uncommitted; its recorded scratch folder is there or, when absent,
   is recreated empty with its marker; the build has work (it reads `building` or
   `merged`); no commit from the tip not on the target's head holds a private file of
   the repo (finish's gate 11, `private_files.held`). The tip `T` is read then, with the
   merge-base of `T`
   and the target's head. Any of these that does not hold refuses the verb, having run
   nothing. With repo's optional interface 2 available, a repo that registers commit
   proof must also prove every commit from the target's head through `T`.
2. With the round's lock released, the machine's check lock is taken (below), and the
   argv runs in the worktree, stdin closed, with the caller's environment less every
   `GIT_` variable and `gitreads.PASSED_ENV` (`gitreads.git_env`), and
   `PYTEST_DEBUG_TEMPROOT` at a folder of its own (`check_temp`), its stdout and
   stderr written straight to `check-<n>.log` in the scratch folder (`n` one above the
   highest there). At the time limit, `timeout_s`
   when given, else the check's or the step's own `timeout_s`, else
   `DEFAULT_TIMEOUT_S`, the run's whole process group gets SIGINT, the signal test
   runners stop cleanly on, and `GRACE_S` later SIGKILL (on Windows the tree is ended
   at once). A check-lock wait refuses after `check_line.STALL_S` seconds without line
   progress and names what it waited for. Each removed ticket and each holder or run
   change restarts that clock, so a moving line has no total wait limit.
3. Under the lock again: the tip must still be `T` and the worktree still clean, so the
   commit recorded is what ran. If either changed, nothing is recorded and the verb says
   so. Otherwise `check.ran` is appended with the stage, the step, `T`, the merge-base,
   the argv as it ran, the exit code (None for a run ended at its time limit), the
   duration in seconds and the output file, each path under the home folder written
   as `places.contract_home` gives it, and `first_commit_at`, when the build's first
   commit past its base was committed (`first_commit_at`), where git gives it.

A run the caller interrupts records nothing: the interrupt ends the run's tree and the
verb before its append.

**The quiet gate** (`quiet.Gate`). A run looks at the gate before it asks for a place, with
no ticket written, and at each poll of a wait (`_look_at_gate`). Once it is given one it
takes a ticket (`_now_held`), which its command is passed, and gives it back after its
record. Where an update of the install is pending or was made, either stops it: it lets go
of everything it holds, waits until the update is through and starts again fresh with the
same words (`quiet.restarts`: `exec` on POSIX, a child on Windows). Started inside
another's live ticket (`quiet.TICKET_ENV`) it writes none and does not look. A check in a
cloud session holds its ticket only while it works, never while it waits (`cloud_send`,
`cloud_check`).

**The pre-check's gate.** Where the repo's check table names `precheck` (with
`precheck_run` and `settings`, the pre-check's commands `prechecking` runs), a run of
the repo's check, scoped, `--full`, by CI, local or sent to a lane, `--urgent` and
`--no-wait` alike, runs the gate first, apart from any run for a build of a queue project
checked by CI (`by_ci`), with the round's lock released and before any
place in the check lock, any lane and any push. Step 1 reads, under the lock, the
`precheck.ran` events of the stage's current build at `T` under the merge-base, and
whether the gate applies: with `precheck_from` it applies only to a build whose
merge-base holds that commit (`prechecking.applies`); one whose merge-base is before it
runs no gate and its record's `precheck` reads `{"applies": false, "from": ...}`. A
skip of the pre-check that stands for the stage (`skips.precheck_skipped`, the
operator's `skip-precheck:<stage>`) runs no gate either, and the record reads
`{"skipped": true, "record": ...}`. Else the `settings` command runs in the worktree
(`prechecking.read_settings`), its fingerprint picks the parts recorded under it, and
the `precheck` words run in the worktree, their placeholders filled as the check's,
`{base}` with the merge-base, with the caller's environment less every `GIT_` variable
and `gitreads.PASSED_ENV`, those parts on stdin one JSON object a line
(`prechecking.handed`), under `precheck_timeout_s` (else `PRECHECK_TIMEOUT_S`) for each
of the two commands. Their last line of stdout is one JSON object, read for `passed`,
`tip`, `why` and `fix` alone (`_gate_answer`): exit 0 with `passed` true and `tip` the
build's tip lets the run go on, and its record's `precheck` holds the gate's argv, the
tip, the fingerprint and how many parts were handed; exit 1 with `passed` false refuses
with the object's `why` and the run of `moxi rounds precheck` as the fix; exit 2 with
`why` and `fix` refuses as the pre-check that could not be read, with that `fix`;
anything else, and a `tip` that is not the build's, refuses as unread; a command past
its limit refuses as that. A refusal records nothing. A command step of the user's own
(`--step`) runs no gate.

**The passing runs it hands on.** Where the check table also sets `skip_passed`, a run of
the repo's check hands the gate's command and a run here the build's line passes that
still count, in `gitreads.PASSED_ENV`, so the check may skip what they cover
(`hand`). Step 1 reads, under the lock, every `check.ran` of the stage's current build
under the step `check` that passed here (no `lane`) with a merge-base and a fingerprint
(`passing_runs`). With the lock released, the settings the gate read (read now where no
gate runs) give the call's fingerprint; the runs under it are kept, newest first, the
tip's own included, each once as `<commit>:<merge-base>:<merges>` (`pass_list`), joined
with `,`. `<merges>` is `clean` when the run is at the tip or every merge commit since
it that isn't on the target is a merge of the target whose tree is the one a trial
merge of its two parents gives (`merges_since`, `trial.kept` read first, else
`trial.run`), and `hand` otherwise. A settings read that fails where no gate runs hands
an empty list. The local run's record keeps the call's `fingerprint`, its `settings`
and the list (`passed`); a run on a lane, and the local part of a check by CI, get no
list and record none of them.

**The check lock.** At most `check_lock.at_once` runs at a time on this machine (one by
default), across every repo and round, so builds of parallel rounds don't run whole test
suites side by side past what memory holds: each run, the local part of a check by CI and
a command step's included, holds a place of the machine's check lock (`check_line.slot`)
from just before its command starts until everything the command started has ended,
however it ends; a check's or a command step's run holds it until its `check.ran` is
appended, or refused, too. The place's lock is the process's, so the system frees it when the verb
dies, and the command does not inherit it. Runs take places in the order they asked for
them: each takes a ticket in the lock's line and tries only once no live ticket is ahead
of it. A run starts beside others only when its command's table (the check, or
`ci.local`) and every holder declare `memory_mib` and the free memory covers the need
(with `check_lock.reserve_growth`, less the room each running check may still grow
into, from the peaks its repo and step reached before); with `check_lock.by_package`
the need is the run's own estimate, from the peaks the packages it picked reached, plus
`reserve_mib` and `growth_mib`. A command step of the user's own declares no
`memory_mib`, so it runs only alone. The run that holds
a place keeps a holder record naming its round, stage, step, repo, output file, the
place, its `memory_mib`, `workers` and `alone` when declared, a scoped run's pick when present,
and its command's tag and
first process, which the doctor's check lock row reads. The command runs with that tag
(`moxi.proc.run`'s `tag`,
`on_start` and `end_leftovers`): its process group and every process carrying the tag
are ended before the place is let go, so a place whose rounds process died stays taken
while its command still runs. A run that must wait says once why, and again when the
reason changes, then where it got in; with `wait=False` (`--no-wait`) it takes a place
only when no ticket waits and one can be taken now, and is refused at once otherwise,
naming the holders, the number waiting and, when memory is short, the reading and the
need, with nothing run or recorded. A run that waits past
`check_lock.stall_notice_minutes` tells its round's lead once (`check_wait`). The record
of a run names its place (`check_lock`), the test workers its table declares (`workers`,
recorded whatever the `check_lock` figures say), its estimate (`estimate_mib`) when its
need was its own by its pick, and, for one started beside others, the reading and the
need it met, how many places were held then (`places_held`), and the room it kept for
growth (`reserved_mib`) when it reserved it. With `check_lock.by_memory` (and `need_mib`
above 0) no number of places is fixed: a run starts beside any number of others while
every held check's expected peak and its own need fit the memory there is, the room for
growth always kept. With `check_lock.workers_max` above 0, at `at_once` or by memory, the
test workers of the runs holding places and its own come to at most that, a run that
declares none counting as every logical CPU. A run whose table (the check, or
`ci.local`) says `alone` starts only with no place held, and nothing starts beside it
while it runs. With `check_lock.disk_need_mib` above 0, at `at_once` or by memory, a run
starts beside others only when the filesystem holding its worktree has that much free.
With `by_memory` on and the core memory gate's pressure figure above 0 (the core's
`memory_gate.psi_some_avg60_max`, read at every poll with the rest,
`settings.core_pressure_max`), a run starts beside others only while the gate's pressure
reading is at or under it; where the gate reads none the limit passes. While the core's
config can't be read the figure read last stands; before one is read, no run starts
beside others and its line says why.
A wait that a tip moved during is caught by step 3. A waiting run reads the `check_lock` figures
(`at_once`, `need_mib`, `reserve_growth`, `by_package`, `reserve_mib`, `growth_mib`,
`peak_runs`, `peak_min_runs`, `by_memory`, `workers_max` and `disk_need_mib`) again at
every poll (`LockLimits`, which loads rounds' settings only when the file has changed),
so an edit reaches runs already waiting; while the file can't be read, it keeps the
figures read last and says so once. A run's own
`memory_mib` is read once, when it starts.

**The queue's command count.** A check that waits and runs in a queued command job of
the launcher (`queue_count.found`) tells the queue when it waits for the check lock and
when it runs, so the launcher may count it outside `queue.commands_max` meanwhile. Each
part of its pre-check that runs first (`precheck_owed.run_owed`) does as the check does. It
first tries for a place at once and asks nothing when it gets one. Otherwise it asks to
leave the count (`queue_count.Count.leave`) before it waits: in `_check_lock`, and in
`_choose` before the coordinated wait. Once it holds a local place it asks to rejoin
every `queue_count.REJOIN_POLL_S` until the queue lets it, holding the place meanwhile,
before its command starts. A lane's placement is taken only when the queue lets it
rejoin then (`queue_count.Count.rejoin_for_lane`); otherwise that lane's poll is closed
and asked again after `LANE_RECONNECT_S`, the ticket kept. A run sent back to waiting
after a granted rejoin (a lane's away record refused, or `sending.NotReady`) asks to
leave again. However the check ends, it tells the queue its wait ended
(`queue_count.Count.end`), before it waits for an update of the install too. A `--no-wait`
run and one sent with `--lane`, with the parts that run before it, ask nothing and stay in
the count. A check in a cloud session leaves it at its first wait and stays out.

**Lanes.** A project may send its check to lanes, machines of the machines record its
`[projects.<key>.lanes.<name>]` tables name by the machine's name (`sending`). A lane
whose machine can't be used (`settings.lane_absent`) is passed over by a plain check with
one line saying why and the fix, and refuses `lane` before anything is sent; a run never
waits on it. Only a run of the repo's check
as this machine would run it may go: the scoped check and `--full` in a queue project,
`--full` in a project with CI, the declared check in any other; a check by CI and a
command step of the user's own run here. Such a run tries here first. When it must wait,
one coordinated ticket keeps its local place and owns the head of each eligible lane;
those lanes are polled until one or this machine takes it (`_choose`). `urgent` asks no
lane; `lane` sends it by the ordinary protocol to that lane, waiting in that machine's
line. A run on a lane runs
the lane's words (`lane_words`), holds no place here, and is recorded with `lane`,
`lane_host` and `lane_check_lock` in place of `check_lock`, its argv filled with this
machine's root, for people: no gate compares it.
"""

from __future__ import annotations

import dataclasses
import functools
import os
import re
import shlex
import subprocess
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from moxi import exit as exits
from moxi import git as core_git
from moxi import proc

from . import (builds, check_line, check_places, check_temp, check_wait, done_when,
               findings, flows, folders, gitreads, kept_rows, levels, log, open_builds,
               paths, places, proof_gate, queue_count, queue_file, quiet, render_step,
               report_block, skips, write)
from . import settings as own
from . import state as states
from .errors import BadArgument, Refused, RoundsError, Unmet
from .gitreads import Git, GitError, Snapshots

if TYPE_CHECKING:
    from . import check_driver, cloud_check, cut_notices, precheck_owed

#: The step name a run of the repo's declared check is recorded under.
CHECK = "check"
#: The record of a run.
RAN = "check.ran"
#: What a queue project's check by CI writes in its `check.ran`'s `by` field.
BY_CI = "ci"
#: What a queue project's check in a cloud session writes there (`cloud_check`).
BY_CLOUD = "cloud"
#: The `place` of a run on this machine. A lane's run names the lane, one by CI `BY_CI`,
#: one in a cloud session `BY_CLOUD`.
HERE = "here"
#: The exit code by which a command says that the machine ended it and another try may do
#: better.
TRY_AGAIN_EXIT = 75
#: The branch name a check by CI refuses beside the target's and a queue candidate's:
#: CI's own ref of it is the one the target's CI runs on.
MAIN = "main"
#: What a command line's words may hold, each filled in for the build. `{base}` is not
#: one: the lander fills it separately for `ci.local`; a build's own `ci.local` run
#: through `fill` leaves it as written.
PLACEHOLDERS = ("round", "stage", "repo", "root", "branch", "tip", "into")
#: The states of a build that has work: what a check runs on.
WITH_WORK = (builds.BUILDING, builds.MERGED)
#: How long the push before a read of CI may take.
PUSH_TIMEOUT_S = 300
#: The name of a run's output file in the build's scratch folder, by its number.
OUTPUT = "check-{n}.log"
#: The time limit of a run with no `timeout_s` from the call, the check or the step.
DEFAULT_TIMEOUT_S = 3600.0
#: How long a run ended at its time limit has between SIGINT and SIGKILL.
GRACE_S = 30.0
#: The machine's check lock, in rounds' folder of lock files.
LOCK_FILE = "check.lock"
#: The limit on the pre-check's gate and its settings command, in seconds, where the
#: check table gives no `precheck_timeout_s`.
PRECHECK_TIMEOUT_S = 120.0
#: The field of a run's record that says how the pre-check's gate let it run.
PRECHECK = "precheck"
#: The field of a local run's record that holds the passing runs it was handed.
PASSED = "passed"
#: How the merges since a passing run read: each one a merge of the target that a
#: trial merge remakes, or not.
CLEAN = "clean"
HAND = "hand"
#: What joins the entries of the list a command is handed.
PASSED_SEP = ","

_OUTPUT_NAME = re.compile(r"check-([0-9]+)\.log")
_PLACEHOLDER = re.compile(r"\{(" + "|".join(PLACEHOLDERS) + r")\}")
#: Windows' STATUS_NO_MEMORY, which a capped job uses to end every process in it.
_WINDOWS_NO_MEMORY = 0xC0000017
#: The line a watch (`moxi.capwatch`) prints on its run's stderr before it ends the run
#: for memory, and how much of the run's output's end is read for it.
_WATCH_MEMORY_END = re.compile(rb"^moxi capwatch: ended the run \(pid [0-9]+\) for memory:",
                               re.MULTILINE)
_WATCH_TAIL_BYTES = 64 * 1024
#: The clock and the sleep the waits in the check line use. A test that fakes them
#: patches these, never the `time` module every thread in the process shares.
_monotonic = time.monotonic
_sleep = time.sleep
#: How often a run that waits in the check line, or out of it while its build is parked,
#: reads its build's level from the round's log again, in seconds.
LEVEL_READ_S = 30.0


# -- what a gate compares ----------------------------------------------------------------

def fill(words: Sequence[str], values: Mapping[str, str], *,
         also: Sequence[str] = ()) -> list[str]:
    """`words` with each placeholder of `PLACEHOLDERS`, and of the names `also` adds for
    one kind of command, replaced by its value in `values`. Text in braces that is no
    placeholder, or one `values` lacks, is kept."""
    pattern = _PLACEHOLDER if not also else re.compile(
        r"\{(" + "|".join((*PLACEHOLDERS, *also)) + r")\}")

    def one(match: re.Match) -> str:
        value = values.get(match.group(1))
        return match.group(0) if value is None else str(value)

    return [pattern.sub(one, str(word)) for word in words]


def declared(settings, repo: str, lane: str | None = None) -> list[str] | None:
    """The words of the repo's declared check, split as a shell would, with their
    placeholders as written but `{memory_mib}`, `{workers}` and the scope's memory
    figures (`settings.SCOPE_MEMORY_KEYS`), filled from the check's own table where it
    declares them; None when the repo declares no
    check. With
    `lane`, the words that lane runs (`lane_words`), None when the project names no
    such lane."""
    found = own.build_setting(settings, repo, "check")
    if not isinstance(found, Mapping) or not isinstance(found.get("command"), str):
        return None
    if lane is not None:
        return lane_words(settings, repo, lane, "command")
    return own.fill_figures(shlex.split(found["command"]), found)


def as_written(settings, repo: str, *, full: bool = False) -> list[str] | None:
    """The words of the project's whole check as the settings have them now, split as a
    shell would, with every placeholder and figure as written: `check.scoped` in a queue
    project that names one, `check.command` with `full` and in any other; None when the
    repo declares no check."""
    found = own.build_setting(settings, repo, "check")
    if not isinstance(found, Mapping) or not isinstance(found.get("command"), str):
        return None
    if not full and queued(settings, repo) and isinstance(found.get("scoped"), str):
        return shlex.split(found["scoped"])
    return shlex.split(found["command"])


def lane_words(settings, repo: str, lane: str, key: str) -> list[str] | None:
    """The words the check's `key` (`command` or `scoped`) runs on the lane `lane`: the
    project's lane table's own, else the project's, split as a shell would, with
    `{memory_mib}` and `{workers}` each filled from the lane table's figure, else the
    check's own, else kept as written, and the scope's memory figures
    (`settings.SCOPE_MEMORY_KEYS`) from the check's own. None when the project names no such lane or has no such words."""
    check = own.build_setting(settings, repo, "check")
    used = own.project_lanes(settings, repo).get(lane)
    if used is None or not isinstance(check, Mapping):
        return None
    text = used.get(key) if isinstance(used.get(key), str) else check.get(key)
    if not isinstance(text, str):
        return None
    return own.fill_figures(own.fill_figures(shlex.split(text), used), check)


def lane_memory_mib(settings, repo: str, lane: str) -> int | None:
    """What one run of the check on the lane `lane` holds at most: the project's lane
    table's `memory_mib`, else the check's own; None when neither declares one."""
    used = own.project_lanes(settings, repo).get(lane)
    found = own.memory_mib(used)
    return found if found is not None else own.memory_mib(
        own.build_setting(settings, repo, "check"))


def lane_workers(settings, repo: str, lane: str) -> int | None:
    """How many test workers one run of the check on the lane `lane` uses: the project's
    lane table's `workers`, else the check's own; None when neither declares one."""
    found = own.workers(own.project_lanes(settings, repo).get(lane))
    return found if found is not None else own.workers(
        own.build_setting(settings, repo, "check"))


def values(name: str, build: builds.Build, *, root: str | os.PathLike,
           tip: str) -> dict[str, str]:
    """What the placeholders read for the build `build` of the round `name` at the tip
    `tip`, its repo's root being `root`."""
    return {"round": name, "stage": build.stage, "repo": build.repo, "root": str(root),
            "branch": build.branch, "tip": tip, "into": build.target}


def queued(settings, repo: str) -> bool:
    """Whether the repo's builds land through its queue (`land = "queue"`)."""
    return own.build_setting(settings, repo, "land") == own.LAND_QUEUE


def by_ci(settings, repo: str) -> bool:
    """Whether a build of the repo is checked by CI (`check_by = "ci"`): read only in a
    queue project whose `ci` names a `ref`."""
    if own.build_setting(settings, repo, "check_by") != own.CHECK_BY_CI or not queued(
            settings, repo):
        return False
    found = own.build_setting(settings, repo, "ci")
    return isinstance(found, Mapping) and isinstance(found.get("ref"), str)


def by_cloud(settings, repo: str) -> bool:
    """Whether a build of the repo is checked in a cloud session (`check_by = "cloud"`):
    read only in a queue project."""
    return (own.build_setting(settings, repo, "check_by") == own.CHECK_BY_CLOUD
            and queued(settings, repo))


def checked_elsewhere(settings, repo: str) -> bool:
    """Whether a build of the repo is checked off this machine, by CI or in a cloud
    session (`by_ci`, `by_cloud`): its check needs no local pre-check pass."""
    return by_ci(settings, repo) or by_cloud(settings, repo)


def scoped(settings, repo: str, lane: str | None = None) -> list[str] | None:
    """The words of a queue project's `check.scoped`, placeholders and `{base}` as
    written but the table's figures, filled as `declared` fills them; None when the repo is no
    queue project or names no scoped command. With `lane`, the words that lane runs
    (`lane_words`)."""
    found = own.build_setting(settings, repo, "check")
    if not queued(settings, repo) or not isinstance(found, Mapping) or not isinstance(
            found.get("scoped"), str):
        return None
    if lane is not None:
        return lane_words(settings, repo, lane, "scoped")
    return own.fill_figures(shlex.split(found["scoped"]), found)


def fill_base(words: Sequence[str], base: str | None) -> list[str]:
    """`words` with `{base}` replaced by the merge-base `base`; kept where it is None."""
    if base is None:
        return list(words)
    return [str(word).replace(own.BASE_FIELD, base) for word in words]


def argv_now(settings, name: str, build: builds.Build, *, root: str | os.PathLike,
             tip: str, state: states.State | None = None,
             git: Git | None = None) -> list[str] | None:
    """The argv the repo's check gives now on this machine for the build at `tip`,
    placeholders filled; None when the repo declares no check. In a queue project it is
    the scoped command, `{base}` filled in with the merge-base of the run that decides at
    `tip` (`deciding`) when `state` is given and holds one, else with the merge-base git
    reads now. `git` reads the target's head and the merge-base, the repo at `root` read
    now when left out."""
    words = scoped(settings, build.repo) or declared(settings, build.repo)
    if words is None:
        return None
    filled = fill(words, values(name, build, root=root, tip=tip))
    if not queued(settings, build.repo):
        return filled
    run = None if state is None else deciding(state, build.stage, tip=tip)
    if run is not None and run.get("merge_base"):
        return fill_base(filled, run["merge_base"])
    git = Git(root) if git is None else git
    target_head = git.branch(build.target)
    bases = () if target_head is None else git.merge_bases(tip, target_head)
    return fill_base(filled, bases[0] if len(bases) == 1 else None)


def declared_now(settings, repo: str) -> tuple[tuple[str, ...], ...]:
    """The words of each command of the project whose pass here meets its check now, as
    written (`as_written`): the scoped one where a queue project names one, and the full
    one; empty when the repo declares no check."""
    found = (as_written(settings, repo, full=full) for full in (False, True))
    return tuple(dict.fromkeys(tuple(words) for words in found if words is not None))


def runs(state: states.State, stage: str, step: str) -> list[dict]:
    """Every `check.ran` of the stage's last build recorded under `step`, oldest first.
    A run of an earlier build of the stage, one that was dropped, is not its."""
    build = builds.current(state, stage)
    if build is None:
        return []
    return [event for event in state.history
            if event["n"] > build.n and event["type"] == RAN
            and event.get("stage") == stage and event.get("step") == step]


def newest(state: states.State, stage: str, step: str) -> dict | None:
    """The newest `check.ran` of the stage's last build under `step`, or None."""
    found = runs(state, stage, step)
    return found[-1] if found else None


def place_of(run: Mapping) -> str:
    """Where a `check.ran` ran: the `place` it names, and for a record without one the
    lane it names, `BY_CLOUD` or `BY_CI` for a run by either, else `HERE`."""
    for said in (run.get("place"), run.get("lane"), run.get("by")):
        if isinstance(said, str):
            return said
    return HERE


def newest_by_ci(state: states.State, stage: str) -> dict | None:
    """The newest `check.ran` of the stage's last build recorded `by = "ci"`, or None."""
    found = [one for one in runs(state, stage, CHECK) if one.get("by") == BY_CI]
    return found[-1] if found else None


def is_cut(run: Mapping) -> bool:
    """Whether a `check.ran` says the run was ended rather than that it failed: at its
    time limit (no exit code), by its memory cap or its watch (`cap_end`), by a signal (a
    negative exit code) or by a command that asks for another try (`TRY_AGAIN_EXIT`). A
    run that exited 0 passed, whatever else it says."""
    code = run.get("exit_code")
    return code is None or (code != 0 and (
        code < 0 or code == TRY_AGAIN_EXIT or run.get("cap_end") is not None))


def deciding(state: states.State, stage: str, *, tip: str | None) -> dict | None:
    """The `check.ran` that says how the project's whole check of the stage's last build
    stands at `tip`: the newest one there that ran to its end, on this machine, on a lane,
    in the cloud or by CI. A cut (`is_cut`) decides nothing. None with none."""
    return decides(runs(state, stage, CHECK), tip=tip)


def decides(ran: Sequence[dict], *, tip: str | None) -> dict | None:
    """The one of `ran`, runs of the whole check of one build, oldest first, that decides
    at `tip` (`deciding`)."""
    return next((one for one in reversed(ran) if tip is not None
                 and one.get("commit") == tip and not is_cut(one)), None)


def met(state: states.State, stage: str, seen) -> bool:
    """Whether the project's whole check of the stage is met at `seen.head` (`why_not`),
    by the commands `seen` (`steps.Seen`) gives: the check's, and in a queue project the
    full one."""
    return seen.head is not None and any(
        argv is not None and passes(state, stage, CHECK, tip=seen.head, argv=argv,
                                    declared=seen.declared)
        for argv in (seen.check, seen.full_check))


def why_not(state: states.State, stage: str, step: str, *, tip: str,
            argv: Sequence[str],
            declared: Sequence[Sequence[str]] | None = None) -> str | None:
    """Why `step` of the stage is not met at `tip`, in words; None when it is.

    The project's whole check (`CHECK`) goes by the run that decides at `tip`
    (`deciding`), which must have exited 0. From a lane or the cloud it counts then. From
    here it counts while the words it was declared with are among `declared`, the ones the
    settings give now (`declared_now`); a record that names none, or a call that gives
    none, is compared by its argv, which must be `argv`, and so is a run by CI, whose own
    gate is `ci.build_why_not`. Any other step goes by its newest run, which must be at
    `tip`, exit 0 and have run `argv`."""
    run = deciding(state, stage, tip=tip) if step == CHECK else None
    run = newest(state, stage, step) if run is None else run
    if run is None:
        return f"{step} has no run on record for {stage}"
    if run.get("commit") != tip:
        return (f"the newest run of {step} for {stage} was at "
                f"{str(run.get('commit'))[:12]}, not at the tip {tip[:12]}")
    if run.get("exit_code") != 0:
        code = run.get("exit_code")
        how = "was ended at its time limit" if code is None else f"exited {code}"
        return f"the newest run of {step} for {stage}, at {tip[:12]}, {how}"
    if step == CHECK and (run.get("lane") or run.get("by") == BY_CLOUD):
        return None
    ran = run.get("declared")
    if declared is not None and ran is not None:
        if _words(ran) in [_words(one) for one in declared]:
            return None
        now = " or ".join(shlex.join(one) for one in declared) or "not declared"
        return (f"the newest run of {step} for {stage} passed at {tip[:12]}, but its "
                f"command was {shlex.join(ran)}, and the project's is now {now}")
    if _words(run.get("argv") or ()) != _words(argv):
        return (f"the newest run of {step} for {stage} passed at {tip[:12]}, but ran "
                f"{shlex.join(run.get('argv') or ())}, and the command is now "
                f"{shlex.join(argv)}")
    return None


def _words(argv: Sequence[str]) -> list[str]:
    """`argv` as a recorded argv and a current one are compared: each word read as a
    path a record holds is read."""
    return [places.expand_home(word) for word in argv]


def recorded_argv(argv: Sequence[str]) -> list[str]:
    """`argv` as a record holds it: each word that is a path under the home folder in
    its `~` form."""
    return [places.contract_home(str(word)) for word in argv]


def passes(state: states.State, stage: str, step: str, *, tip: str,
           argv: Sequence[str],
           declared: Sequence[Sequence[str]] | None = None) -> bool:
    """Whether `step` of the stage is met at `tip` (`why_not`)."""
    return why_not(state, stage, step, tip=tip, argv=argv, declared=declared) is None


def finding_waits(state: states.State, build: builds.Build, *, name: str
                  ) -> tuple[Unmet, ...]:
    """What an open finding of `build` makes its check wait for."""
    found = []
    for finding in findings.of_build(state, build):
        if not finding.open:
            continue
        if finding.severity in (report_block.MINOR, report_block.NOTE):
            fix = (f"if a commit fixed it: moxi rounds mark {name} {finding.key} "
                   "--fixed --commit SHA --no-behaviour-change")
        else:
            fix = ("have a checker re-check it and record the report: "
                   f"moxi rounds verdict {name} <your report>")
        found.append(Unmet(
            f"finding {finding.key}: {finding.severity}, open: {finding.text}", fix))
    return tuple(found)


# -- what is read of a build -------------------------------------------------------------

def step_entry(state: states.State, step: str) -> Mapping | None:
    """The entry of the command step `step` of the user's own in the round's recorded
    flow, or None when the flow has no such step."""
    for entry in state.steps:
        if (entry.get("step") == step and flows.is_user_step(entry)
                and entry.get("does") == flows.COMMAND):
            return entry
    return None


def stage_entry(state: states.State, step: str, stage: str | None) -> Mapping | None:
    """The entry of the command step `step` for the stage `stage`: for `done-when` of a
    stage that names `done_run`, the entry made of it, read from the stage's record
    (`done_when.entry`); else the flow's (`step_entry`)."""
    if step == done_when.STEP:
        made = done_when.entry(done_when.of_stage(state, stage))
        if made is not None:
            return made
    return step_entry(state, step)


def command_steps(state: states.State) -> tuple[str, ...]:
    """The names of the command steps of the user's own in the round's recorded flow,
    in the flow's order, and `done-when` last where a stage names `done_run` and the
    flow has no step of that name."""
    found = tuple(str(entry.get("step")) for entry in state.steps
                  if flows.is_user_step(entry) and entry.get("does") == flows.COMMAND)
    if done_when.runs_anywhere(state) and done_when.STEP not in found:
        found += (done_when.STEP,)
    return found


def report_steps(state: states.State) -> tuple[str, ...]:
    """The names of the report steps of the user's own in the round's recorded flow,
    in the flow's order."""
    return tuple(str(entry.get("step")) for entry in state.steps
                 if flows.is_user_step(entry) and entry.get("does") == flows.REPORT)


def verdict_steps(state: states.State) -> tuple[str, ...]:
    """The steps of the round's recorded flow whose reports of a build take a verdict
    beside the build's own: the report steps of the user's own (`report_steps`), then
    `render` where the flow has it."""
    render = ((render_step.RENDER,) if flows.has(state.steps, render_step.RENDER)
              else ())
    return report_steps(state) + render


def first_commit_at(git: Git, base: str | None, head: str | None) -> str | None:
    """When the first commit of a build cut at `base` was committed, as the log writes
    a time: the committer date of the oldest commit on the first-parent line from
    `head` past `base` (`Git.oldest_past`). None with no such commit, or where git can't
    read it."""
    if not base or not head:
        return None
    try:
        first = git.oldest_past(base, head)
        return None if first is None else log.stamp(git.committed_at(first))
    except GitError:
        return None


def committed_stamp(git: Git, commit: str | None) -> str | None:
    """When `commit` was committed, as the log writes a time; None where git can't
    read it."""
    if not gitreads.is_id(commit):
        return None
    try:
        return log.stamp(git.committed_at(commit))
    except GitError:
        return None


def check_from_at(state: states.State, build: builds.Build, git: Git,
                  head: str | None) -> str | None:
    """When the first commit after the newest check run at an older tip was made.
    None with no such run or where git cannot name that commit."""
    from . import ci

    recorded = [event for step in (CHECK, ci.LOCAL)
                for event in runs(state, build.stage, step)
                if event.get("commit") != head]
    if not recorded:
        return None
    recorded.sort(key=lambda event: event.get("n", 0))
    return first_commit_at(git, recorded[-1].get("commit"), head)


def commission_of(state: states.State, build: builds.Build) -> dict:
    """The `build.commissioned` event of `build`."""
    return next(event for event in state.history if event["n"] == build.n)


@dataclass(frozen=True)
class Tip:
    """The build's worktree as read now: the branch's `tip`, and whether the worktree
    `clean`ly holds nothing uncommitted with the build's branch checked out."""

    tip: str | None
    clean: bool


def read_tip(worktree: Path, branch: str) -> Tip:
    """The tip of `branch` and whether the worktree at `worktree` is clean on it.
    Raises `GitError` when git can't read it."""
    git = Git(worktree)
    clean = _is_clean(git, branch)
    return Tip(git.branch(branch), clean)


def _is_clean(git: Git, branch: str) -> bool:
    """Whether the worktree `git` reads holds nothing uncommitted with `branch` checked
    out. Raises `GitError` when git can't read it."""
    return git.checked_out() == branch and not git.has_changes()


def seen_of(state: states.State, name: str, *, settings,
            read: Mapping[str, open_builds.OpenBuild] | None = None,
            tips: Mapping[str, str] | None = None, run_trial: bool = False,
            heads: Snapshots | None = None, read_git: bool = True) -> dict:
    """What git and the settings say now of each open build of the round `name`, by
    stage, as the step function reads it (`steps.Seen`). `read` is the round's open
    builds by stage as `open_builds` read them, read here when left out. `tips` holds,
    by stage, the commit to read a build at as its branch's tip, in every read that
    names that tip; the others are read at their branch's tip as it is now. A build
    that can't be read is given with its problem. Under no stage (`None`) is what the
    round's own steps read: the project's `ratify` setting, given whatever is open
    where the round's flow has a `ratify` step, and what `commission` refuses on while
    `design.md` changed since its current version was frozen. Nothing is written,
    except with `run_trial`: a reader that decides a finish's drift gate (`finish`, the
    join, `next` of a round, `verdict`'s note of what finish waits for) runs the trial
    merge of each build whose drift asks for one, and keeps its answer
    (`drift.with_trial`); every other reader reads the kept answer. `heads` gives each
    repo's branch heads, as a render reads them once for the whole of a note; each is
    read from git when asked when it is left out. With `read_git` false only what sits
    under no stage is given, read from the settings and the files: no open build is
    read, so no process starts, and each step git decides reads as unread."""
    from . import closing, needs, skips, steps, system_check, versions

    found: dict = {}
    ratify = closing.RATIFY_DEFAULT
    if flows.has(state.steps, closing.RATIFY):
        ratify = closing.ratify_of(settings, name)
        found[None] = steps.Seen(ratify=ratify)
    if (flows.has(state.steps, steps.DESIGN) and not skips.is_skipped(state, steps.DESIGN)
            and versions.current(state) is not None):
        project, slug = folders.split(name)
        moved = versions.unchanged(state, needs.home(project, settings).round_dir(slug),
                                   name)
        if moved is not None:
            # What sits under no stage reads as the settings read, so ratify is too.
            found[None] = steps.Seen(ratify=closing.ratify_of(settings, name),
                                     design=moved)
    if not read_git:
        return found
    opened = [one for one in builds.builds(state) if one.ended is None
              and builds.current(state, one.stage) == one]
    if not opened or state.status != states.OPEN:
        return found
    if read is None:
        read = open_builds.of_round(name, [one.repo for one in opened], settings=settings,
                                    tips=tips, heads=heads)
    tips = tips or {}
    ran: dict | None = {} if run_trial else None
    for build in opened:
        now = read.get(build.stage)
        if now is None or now.problem is not None or now.status is None:
            why = (f"the repo {build.repo} could not be read" if now is None
                   or now.problem is None else now.problem.reason)
            found[build.stage] = steps.Seen(problem=Unmet(
                f"{build.stage} can't be read from git: {why}", f"moxi rounds show {name}"))
            continue
        commissioned = commission_of(state, build)
        worktree = Path(places.expand_home(commissioned.get("worktree") or ""))
        try:
            _key, root = folders.root(build.repo)
            git = Git(root) if heads is None else heads.git(root)
            tip = tips.get(build.stage) or git.branch(build.branch)
            here = (places.made_here(commissioned, unrecorded_is_here=True)
                    and commissioned.get("worktree") and kept_rows.is_dir(worktree))
            clean = bool(here) and _is_clean(Git(worktree), build.branch)
            head = tip if tip is not None else now.status.head
            tree = _tree(commissioned, worktree, here=bool(here))
            before = now.status.target_before
            holds = (None if before is None or head is None
                     or set(git.present([before, head])) != {before, head}
                     else git.is_ancestor(before, head))
            since, moved = _since_verdict(state, build, now.status, git,
                                          head=head, settings=settings,
                                          run_trial=run_trial, ran=ran)
            reported = {step: _since_verdict(state, build, now.status, git,
                                             head=head, settings=settings, step=step,
                                             run_trial=run_trial, ran=ran)
                        for step in report_steps(state)}
            answered = _lead_answered(state, build, now.status, git, head=head,
                                      settings=settings, run_trial=run_trial, ran=ran)
            private = _private_held(settings, build, commissioned, git, head)
            first_at = first_commit_at(git, build.base, head)
            head_at = committed_stamp(git, head)
            check_at = check_from_at(state, build, git, head)
            render = (render_step.owed(state, build, git, head=head,
                                       settings=settings)
                      if flows.has(state.steps, render_step.RENDER) else None)
        except RoundsError as exc:
            found[build.stage] = steps.Seen(problem=Unmet(
                f"{build.stage} can't be read from git: {exc.reason}",
                f"moxi rounds show {name}"))
            continue
        # The check is read at the head, which is the tip while the branch is there:
        # a build whose branch is gone is finished at its head, so a run there counts.
        argv = None if head is None else argv_now(settings, name, build, root=root,
                                                  tip=head, state=state, git=git)
        found[build.stage] = steps.Seen(
            state=now.status.state, tip=tip, clean=clean,
            check=None if argv is None and declared(settings, build.repo) is None
            else tuple(argv or ()),
            values=None if head is None else values(name, build, root=root, tip=head),
            full_check=_full_check(settings, name, build, root=root, tip=head),
            declared=declared_now(settings, build.repo),
            ci=(_ci_now(settings, build, name=name, root=root, tip=head, is_build=True)
                if by_ci(settings, build.repo)
                else None if queued(settings, build.repo)
                else _ci_now(settings, build, name=name, root=root, tip=head)),
            check_by=(own.CHECK_BY_CI if by_ci(settings, build.repo)
                      else own.CHECK_BY_CLOUD if by_cloud(settings, build.repo)
                      else own.CHECK_BY_LOCAL),
            head=head, since=since, drift=moved, reported=reported, answered=answered,
            target_before=before, holds_target=holds, tree=tree,
            check_on=own.build_setting(settings, build.repo, "check_on"),
            land=own.build_setting(settings, build.repo, "land"),
            has_merge_target=own.has_merge_target(settings, build.repo),
            actions=tuple(own.build_setting(settings, build.repo, "finish")),
            shares=tuple(now.shares), ratify=ratify, private=private,
            first_commit_at=first_at, head_at=head_at, check_from_at=check_at,
            render=render, systems=system_check.now_of(settings, build.repo),
            places_left=check_places.places_left(state, build.stage, name=name,
                                                 settings=settings, tip=head))
    return found


def _full_check(settings, name: str, build: builds.Build, *, root,
                tip: str | None) -> tuple[str, ...] | None:
    """In a queue project, the argv the repo's `check.command` gives now at `tip`, which
    meets the check step as the scoped argv does; None elsewhere, or with no tip or no
    such command."""
    words = declared(settings, build.repo)
    if tip is None or words is None or not queued(settings, build.repo):
        return None
    return tuple(fill(words, values(name, build, root=root, tip=tip)))


def _private_held(settings, build: builds.Build, commissioned: Mapping, git: Git,
                  tip: str | None) -> tuple:
    """Each private file of the build some commit from `tip` not on its target's head
    holds (`private_files.held`); none where the tip or the target can't be read."""
    from . import private_files

    paths = private_files.private_paths(settings, build.repo, commissioned.get("brought"))
    target_head = git.branch(build.target)
    if not paths or tip is None or target_head is None:
        return ()
    return tuple(private_files.held(git, paths, tip, target_head))


def _tree(commissioned: Mapping, worktree: Path, *, here: bool) -> str | None:
    """The build's worktree as `finish` reads it: None when it no longer exists,
    `elsewhere` when it was made on another machine, else whether it is clean by the
    removal rule's read of git (`removal.changes`), which no setting of the user's
    hides work from. Ignored paths are left to the removal; a tracked change or an
    untracked path is a change."""
    from . import finish_gates, removal

    if not places.made_here(commissioned, unrecorded_is_here=True):
        return finish_gates.ELSEWHERE
    if not here:
        return None
    return finish_gates.CHANGED if removal.changes(worktree) else finish_gates.CLEAN


def _since_verdict(state: states.State, build: builds.Build, status: builds.Status,
                   git: Git, *, head: str | None, settings,
                   step: str = findings.VERIFY_BUILD, run_trial: bool = False,
                   ran: dict | None = None, from_head: str | None = None,
                   from_base: str | None = None):
    """The commits from the head the build's newest verdict read to `head`, None when
    it has no verdict or git does not hold that head; and the build's drift (`drift`),
    its trial merge run with `run_trial`, once for each tip and target `ran` holds
    (`drift.with_trial`). With `step` a report step of the user's own, the same against
    that step's newest verdict: each step is read on its own reports. `from_head` and
    `from_base` read from that head and merge-base instead of the verdict's."""
    from . import drift

    if from_head is not None:
        if head is None:
            return None, None
        since = (tuple(git.between(from_head, head))
                 if git.present([from_head]) else None)
        return since, drift.of_build(
            state, build, status, git, settings=settings, step=step,
            run_trial=run_trial, ran=ran, from_head=from_head, from_base=from_base)
    verdict = drift.newest_verdict(state, build, step)
    if verdict is None or head is None:
        return None, None
    since = (tuple(git.between(verdict.head, head))
             if verdict.head and git.present([verdict.head]) else None)
    return since, drift.of_build(state, build, status, git, settings=settings, step=step,
                                 run_trial=run_trial, ran=ran)


def _lead_answered(state: states.State, build: builds.Build, status: builds.Status,
                   git: Git, *, head: str | None, settings, run_trial: bool = False,
                   ran: dict | None = None):
    """The commits since the lead's newest done-when answer of `build`, and the ones a
    merge of the target covered, `(since, covered)`; None where no such answer was
    given. `since` is None where git could not give the commits."""
    from . import done_when

    answer = done_when.lead_answer(state, build)
    if answer is None or not isinstance(answer.get("head"), str):
        return None
    since, moved = _since_verdict(
        state, build, status, git, head=head, settings=settings, run_trial=run_trial,
        ran=ran, from_head=answer["head"], from_base=answer.get("merge_base"))
    covered = () if moved is None else tuple(moved.covered)
    return since, covered


def _ci_now(settings, build: builds.Build, *, name: str, root, tip: str | None,
            is_build: bool = False):
    from . import ci

    found = ci.declared(settings, build.repo)
    if found is None or tip is None:
        return None
    return ci.now_of(found, values(name, build, root=root, tip=tip), is_build=is_build)


# -- the run -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Ran:
    """A run as `check` recorded it: the round's `name`, the `stage`, the `step` it ran
    as, the `commit` (the tip), its `merge_base` with the target's head, the `argv`,
    the `exit_code` (None when the run was ended at its time limit), the run's
    `duration_s`, the `output` file, the `event` written and the after-append
    callbacks that `failed`; for a run on a lane, the `lane`'s name and the name its
    machine gave (`lane_host`)."""

    name: str
    stage: str
    step: str
    commit: str
    merge_base: str | None
    argv: tuple[str, ...]
    exit_code: int | None
    duration_s: float
    output: Path
    event: dict
    failed: tuple = ()
    lane: str | None = None
    lane_host: str | None = None

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


@dataclass(frozen=True)
class Cut:
    """A run of the whole check that a place started and that gave no result there, in a
    project that names its check places, as `check` recorded it: the round's `name`, the
    `stage`, the `commit` (the tip) and its `merge_base`, the `place`, the `cause` and
    `why`, the `output` file, None for the cloud's, the `check.unfinished` written (`event`) and the after-append
    callbacks that `failed`. It says nothing for or against the build."""

    name: str
    stage: str
    commit: str
    merge_base: str | None
    place: str
    cause: str
    why: str
    output: Path | None
    event: dict
    failed: tuple = ()

    passed = False
    exit_code = exits.ERROR

    @property
    def line(self) -> str:
        """What the command prints of it."""
        return (f"{CHECK} {self.name} {self.stage} at {self.commit[:12]} on "
                f"{check_places.named(self.place)}: no result ({self.cause}), {self.why}")


@dataclass(frozen=True)
class NotRun:
    """What `check` did when it found the stage checked already, with `if_due`, or by a
    run recorded while it waited (`while_waiting`): nothing ran and nothing was recorded.
    `commit` is the tip it read (None where it read none), `run` the `check.ran` it
    yielded to at the tip, or for a `finished` build with none there its build's newest
    (None with none at all)."""

    name: str
    stage: str
    step: str
    commit: str | None
    run: dict | None
    finished: bool = False
    while_waiting: bool = False

    @property
    def exit_code(self) -> int | None:
        """The exit code of the run yielded to at the tip, None for one ended at its time
        limit; 0 for a finished build with no run at the tip."""
        if self.run is None or self.run.get("commit") != self.commit:
            return 0
        return self.run.get("exit_code")

    @property
    def line(self) -> str:
        """The line that says why nothing ran."""
        where = f"not run: {self.name} {self.stage}"
        if self.run is not None and self.run.get("commit") == self.commit:
            code = self.run.get("exit_code")
            exit_word = "none, ended at its time limit" if code is None else code
            found = (f"at {self.commit[:12]} (run {self.run.get('n')}, exit {exit_word})")
            return (f"{where} was checked while this check waited, {found}"
                    if self.while_waiting else f"{where} already checked {found}")
        if self.run is None:
            return f"{where} is already finished, with no {self.step} run on record"
        code = self.run.get("exit_code")
        return (f"{where} is already finished; its newest {self.step} run was at "
                f"{str(self.run.get('commit'))[:12]} (run {self.run.get('n')}, exit "
                f"{'none' if code is None else code})")


class _AlreadyChecked(Exception):
    """Raised inside a check that finds the stage checked already, with `if_due` or while
    it waited, so that nothing runs; `check` catches it and gives its `NotRun`."""

    def __init__(self, found: NotRun) -> None:
        super().__init__(found.line)
        self.found = found


class ReadAgain(Exception):
    """Raised inside a check whose places include the cloud, to let go of its machines and
    read its newest cloud request again (`cloud_place`); with `done`, a
    `cloud_check.CloudChecked`, the check ends with that instead."""

    def __init__(self, done=None) -> None:
        super().__init__("the newest cloud request is to be read again")
        self.done = done


def _checked_already(state: states.State, stage: str, step: str, *, name: str,
                     tip: str | None, settings) -> NotRun | None:
    """What a check with `if_due` yields to: the run of the whole check that stands at
    `tip` for the stage's build (`_stands`), or for another step its newest run there, of
    any result; or the build being finished. None when neither holds."""
    build = builds.current(state, stage)
    every = runs(state, stage, step)
    finished = build is not None and build.ended == builds.FINISHED
    at_tip = [one for one in every if tip is not None and one.get("commit") == tip]
    run = at_tip[-1] if at_tip else None
    if step == CHECK and build is not None and not finished:
        run = _stands(state, build, at_tip, name=name, tip=tip, settings=settings)
    if run is not None:
        return NotRun(name=name, stage=stage, step=step, commit=tip, run=run,
                      finished=finished)
    if finished:
        return NotRun(name=name, stage=stage, step=step, commit=tip,
                      run=every[-1] if every else None, finished=True)
    return None


def _stands(state: states.State, build: builds.Build, at_tip: Sequence[dict], *,
            name: str, tip: str | None, settings) -> dict | None:
    """The one of `at_tip`, the build's runs of the whole check at its tip, oldest first,
    that leaves nothing to run there: the one that decides (`decides`), or the newest
    where every one was cut, but in a project that names its check places None there, since
    its check goes on. None with none, and where the one that decides is a green
    here that no longer counts (`met`), which `check_due` reads as due too; one whose
    repo or command can't be read stands, as there. In a project checked by CI it is the
    newest."""
    from . import steps

    if not at_tip:
        return None
    if by_ci(settings, build.repo):
        return at_tip[-1]
    run = decides(at_tip, tip=tip)
    if run is None:
        return (at_tip[-1] if check_places.order(settings, build.repo) is None else None)
    if (run.get("exit_code") != 0 or run.get("lane")
            or run.get("by") in (BY_CLOUD, BY_CI)):
        return run
    try:
        _key, root = folders.root(build.repo)
        argv = argv_now(settings, name, build, root=root, tip=tip, state=state)
    except RoundsError:
        return run
    if argv is None:
        return run
    now = steps.Seen(head=tip, check=tuple(argv),
                     full_check=_full_check(settings, name, build, root=root, tip=tip),
                     declared=declared_now(settings, build.repo))
    return run if met(state, build.stage, now) else None


@dataclass
class _Look:
    unmet: list[Unmet]
    build: builds.Build | None = None
    worktree: Path | None = None
    scratch: Path | None = None
    tip: str | None = None
    merge_base: str | None = None
    argv: list[str] | None = None
    declared: list[str] | None = None
    timeout_s: float | None = None
    values: dict | None = None
    ci: object = None
    local_argv: list[str] | None = None
    local_due: bool = False
    first_commit_at: str | None = None
    memory_mib: int | None = None
    workers: int | None = None
    alone: bool = False
    full: bool = False
    given_timeout_s: float | None = None
    own_timeout_s: float | None = None
    into_head: str | None = None
    brought: object = None
    lanes: tuple[str, ...] = ()
    choice: check_places.Choice | None = None
    cloud: object = None
    pick: list[str] | None = None
    pick_dir: str | None = None
    gate: _Gate | None = None
    passing: _Passing | None = None
    handed: Handed | None = None
    is_build: bool = False
    scratch_line: str = ""
    #: The condition of `unmet` that the worktree holds changes not committed, None where
    #: it holds none: the mark `unmet_but_changes` tells it apart by.
    uncommitted: Unmet | None = None


@dataclass(frozen=True)
class _Passing:
    """What a run that hands on the build's line passes reads under the round's lock:
    the candidate `runs` (`passing_runs`), the settings command's words
    (`settings_words`) and limit (`timeout_s`), and the repo's `key` and `root`, where
    the merges since each run are read."""

    runs: tuple[dict, ...]
    settings_words: tuple[str, ...]
    timeout_s: float
    key: str
    root: Path


@dataclass(frozen=True)
class Handed:
    """The line passes one call hands its commands: the call's settings `fingerprint`
    and `settings` (both None when they couldn't be read) and the `entries`, each
    `<commit>:<merge-base>:<merges>`, newest first."""

    fingerprint: str | None
    settings: dict | None
    entries: tuple[str, ...] = ()

    @property
    def value(self) -> str:
        """The list as `gitreads.PASSED_ENV` holds it: the entries joined with
        `PASSED_SEP`, empty for none."""
        return PASSED_SEP.join(self.entries)

    def env(self) -> dict[str, str]:
        """The environment of a command handed the list: `gitreads.git_env()`'s, with
        the list in `gitreads.PASSED_ENV`."""
        return {**gitreads.git_env(), gitreads.PASSED_ENV: self.value}

    def fields(self) -> dict:
        """What a local run's record keeps of it."""
        return {"fingerprint": self.fingerprint, "settings": self.settings,
                PASSED: list(self.entries)}


@dataclass(frozen=True)
class _Gate:
    """What the pre-check's gate of a run reads under the round's lock: the gate's
    `words`, filled for the build; the settings command's (`settings_words`); the
    limit on each (`timeout_s`); and the `precheck.ran` events of the build at the tip
    under its merge-base (`parts`). `field` is set, and the rest left empty, where no
    gate runs: the record's `precheck` field then."""

    words: tuple[str, ...] = ()
    settings_words: tuple[str, ...] = ()
    timeout_s: float = PRECHECK_TIMEOUT_S
    parts: tuple[dict, ...] = ()
    field: dict | None = None


@dataclass(frozen=True)
class _OnLane:
    """Where a run on a lane held its place: the `lane`'s name, the far machine's name
    (`host`) and the place of its check lock (`check_lock`); and the `argv` the run's
    record holds, the lane's words filled with this machine's root."""

    lane: str
    host: str
    check_lock: int | None
    argv: tuple[str, ...]

    def fields(self) -> dict:
        return {"lane": self.lane, "lane_host": self.host,
                "lane_check_lock": self.check_lock}


@dataclass(frozen=True)
class _LostRun:
    """In place of a run's result: the `lane` gave the check a place and then no result, in
    a project that names its check places; `why`, and the `output` that came."""

    lane: str
    why: str
    output: Path


def _lists_places(found: _Look, settings) -> bool:
    """Whether the project of the build names its check places in order."""
    return found.build is not None and (
        check_places.order(settings, found.build.repo) is not None)


def cut_of(code: int | None, cap: Mapping, duration_s: float) -> tuple[str, str] | None:
    """The cause and the words of a machine's run that was cut, None for one that ran to
    its end: `code` its exit code, None past its time limit, `cap` what its record says of
    its memory cap (`cap_fields`). A run that exited 0 passed, whatever else it says; a
    memory end goes before how the run then ended."""
    from . import cloud_check

    after = f"after {duration_s:g} s"
    if code == 0:
        return None
    if cap.get("cap_end") is not None:
        most = cap.get("cap_mib")
        return cloud_check.MEMORY, "it was ended for memory" + (
            f", at its cap of {most} MiB," if most else "") + f" {after}"
    if code is None:
        return cloud_check.TIME, f"it was ended at its time limit, {after}"
    if code < 0:
        return cloud_check.KILLED, f"signal {-code} ended it {after}"
    if code == TRY_AGAIN_EXIT:
        return cloud_check.COMMAND, (f"its command exited {code}, which asks for another "
                                     f"try, {after}")
    return None


def lock_file(env=None) -> Path:
    """The machine's check lock's first place, STATE/rounds/locks/check.lock; the k-th is
    `check-<k>.lock` beside it (`check_line.slot_path`)."""
    return paths.locks_dir(env) / LOCK_FILE


#: The check lock's figures `lock_setting` reads, each with its default where the
#: settings hold no such key: a bool for a switch, else a whole number.
#: `pressure_max` is the core's figure, not a rounds key (`settings.core_pressure_max`).
_LOCK_DEFAULTS = {field.name: field.default for field in dataclasses.fields(check_line.Limits)
                  if field.name not in ("pressure_max", "problem", "pressure_problem")
                  } | {"at_once": 1, "need_mib": 0}
#: The settings key of a figure whose `check_line.Limits` field has another name: `pass`
#: is a Python keyword.
_LOCK_KEYS = {"passing": "pass"}


def lock_setting(settings, key: str) -> int | bool | tuple:
    """The machine's `check_lock.<key>` as the settings give it: `at_once`, `need_mib`,
    `reserve_mib`, `growth_mib`, `peak_runs`, `peak_min_runs`, `workers_max`,
    `disk_need_mib`, `load_wait_max_s`, `start_free_mib`, `hold_spacing_max_s`,
    `between_checks_s` or `pass_max_s`, a whole number, `reserve_growth`, `by_package`,
    `by_memory` or `passing` (the key `check_lock.pass`, `_LOCK_KEYS`), a bool, or
    `start_spacing_s`, pairs of a load and its seconds; each its default where the
    settings hold no such key. `key` is the figure's `check_line.Limits` field."""
    default = _LOCK_DEFAULTS[key]
    name = f"check_lock.{_LOCK_KEYS.get(key, key)}"
    if key == "start_spacing_s":
        try:
            return own.start_spacing(settings[name])
        except (AttributeError, KeyError):
            return default
    if isinstance(default, bool):
        try:
            return settings[name] is True
        except KeyError:
            return default
    try:
        return int(settings[name])
    except (KeyError, TypeError):
        return default


def declared_mib(settings, table) -> int | None:
    """The memory a run that is not a repo's whole check declares to the check line, its
    repo's check `table` at hand: the table's `memory_mib`, else the machine's
    `check_lock.need_mib` as a `check_line.StandIn`, which marks it on the ticket as no
    declaration, so the run needs `need_mib` itself and not that plus the headroom
    figures (`check_line.own_need`); None when that is 0 too."""
    found = own.memory_mib(table)
    if found:
        return found
    need = lock_setting(settings, "need_mib")
    return check_line.StandIn(need) if need else None


def lock_limits(settings) -> check_line.Limits:
    """The check lock's figures as `settings` give them (`lock_setting`)."""
    return check_line.Limits(**{key: lock_setting(settings, key) for key in _LOCK_DEFAULTS})


def with_pressure(limits: check_line.Limits, *, last: float | None = None,
                  env=None) -> check_line.Limits:
    """`limits` with the core's pressure figure (`settings.core_pressure_max`) read in
    when places follow memory, the only time it is read; `last`, the figure read last,
    stands when the core's config can't be read. With no `last` its `pressure_problem`
    names why, so no run starts beside others, as the core gate refuses its launches
    while that config can't be read."""
    if not limits.follows_memory:
        return dataclasses.replace(limits, pressure_max=0.0)
    from moxi import config

    try:
        figure = own.core_pressure_max(env)
    except config.ConfigError as exc:
        if last is None:
            return dataclasses.replace(limits, pressure_max=0.0,
                                       pressure_problem=str(exc))
        figure = last
    return dataclasses.replace(limits, pressure_max=figure)


def _file_stamp(path) -> tuple | None:
    """What says a settings file changed: its size, modification time and inode; None
    when it is gone."""
    try:
        found = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return ("error", str(exc))
    return (found.st_size, found.st_mtime_ns, found.st_ino)


_UNREAD = ("unread",)


class LockLimits:
    """The check lock's figures as rounds' settings give them now, for a run that reads
    them at every poll of its wait: calling it gives a `check_line.Limits`.

    Built from the settings the verb already read (`first`), it loads them again
    (`load`; when None, the file `first` was read from, through rounds' whole loader)
    only when that file has changed size, modification time or inode since the last
    load, so a call with no change costs one stat; the first call loads once. A file
    that has gone away is a change, and its defaults stand. A load that raises `moxi.config.ConfigError` (the
    file doesn't parse, or holds a value rounds refuses) gives the last good figures
    with `problem` set to the error's words, until a load succeeds. Settings read from
    no file (given in memory) keep their first figures. While places follow memory, the
    core's pressure figure is read in at every call (`with_pressure`), the core's config
    parsed again only when it changed; while it can't be read the last good figure
    stands (the core's own doctor row names the problem), and before any was read no
    run starts beside others (`Limits.pressure_problem`)."""

    def __init__(self, first, *, load: Callable[[], object] | None = None):
        self._file = getattr(first, "file", None)
        self._load = load or self._load_file
        self._stamp: tuple | None = _UNREAD
        self._last = lock_limits(first)
        self._pressure: float | None = None

    def _load_file(self):
        """rounds' settings as the file the first settings came from gives them now."""
        return own.load(path=self._file)

    def __call__(self) -> check_line.Limits:
        found = with_pressure(self._rounds(), last=self._pressure)
        if found.follows_memory and found.pressure_problem is None:
            self._pressure = found.pressure_max
        return found

    def _rounds(self) -> check_line.Limits:
        from moxi import config

        if self._file is None:
            return self._last
        stamp = _file_stamp(self._file)
        if stamp == self._stamp:
            return self._last
        self._stamp = stamp
        try:
            self._last = lock_limits(self._load())
        except config.ConfigError as exc:
            self._last = dataclasses.replace(self._last, problem=str(exc))
        return self._last


def lock_fields(taken: check_line.Taken) -> dict:
    """What a run's record says of the check lock's place it held: `check_lock`, the
    test workers it declared (`workers`) when it declared them, its estimate
    (`estimate_mib`) when its need was its own estimate from recorded peaks (not when it
    was its declared `memory_mib`, `check_line.Need.by_declared`), and for a run started beside
    others the `available_mib` and `need_mib` read when it took it and how many places
    were held then (`places_held`), with the room it kept for the running checks to grow
    (`reserved_mib`) when it reserved it; beside either, the `measure` the peaks they
    come from are in (`check_line.system_measure`)."""
    found: dict = {"check_lock": taken.k}
    if taken.workers is not None:
        found["workers"] = taken.workers
    need = taken.decision.own_need
    if need is not None and not need.by_declared:
        found["estimate_mib"] = need.estimate_mib
    if taken.beside:
        found.update(available_mib=taken.decision.available_mib,
                     need_mib=taken.decision.need_mib,
                     places_held=len(taken.decision.held))
        if taken.decision.reserved_mib is not None:
            found["reserved_mib"] = taken.decision.reserved_mib
    if "estimate_mib" in found or "reserved_mib" in found:
        found["measure"] = check_line.system_measure()
    return found


def check_cap(memory_mib: int | None, *, env=None):
    """The run cap for an admitted check that declares `memory_mib`, or None when
    check caps are off. Plan it before the check takes a lock place, so a machine with
    no cap backend refuses without entering the line. With caps required, a check with
    no figure is refused, and a check cap that is off needs a cap already above it."""
    policy = own.check_cap_policy(env)
    if memory_mib is None:
        if policy.required:
            raise proc.CapError("this machine requires a memory cap "
                                "(memory_cap.required), but this check declares no "
                                "memory_mib")
        return None
    if policy.checks:
        plan = proc.cap_plan(proc.Cap(memory_mib, group="checks", kind="run",
                                     name="check"), env=env)
        plan.refuse()
        return plan
    if policy.required and proc.capped_here(env) is None:
        raise proc.CapError("this machine requires a memory cap "
                            "(memory_cap.required), but memory_cap.checks is off and "
                            "there is no cap above this check")
    return None


def cap_fields(plan, code: int | None, output: Path | None = None) -> dict:
    """What a check record says of `plan`: its figure, and a memory end where the
    backend reports one. A watch reports it only in the run's output, `output`: it ends
    the run's tree with SIGTERM and then SIGKILL, so the run reads ended by a signal,
    and the watch's own line near the output's end says the end was memory."""
    if plan is None:
        return {}
    found = {"cap_mib": plan.cap.max_mib}
    if plan.backend == "scope":
        try:
            done = proc.run(
                ["systemctl", "--user", "show", "--property=Result", "--value",
                 plan.unit], timeout_s=10, stdin_data="")
        except (OSError, subprocess.TimeoutExpired):
            done = None
        if done is not None and done.returncode == 0 and done.stdout.strip() == "oom-kill":
            found["cap_end"] = "memory"
    elif plan.backend == "job" and code == _WINDOWS_NO_MEMORY:
        found["cap_end"] = "memory"
    elif (plan.backend == "watch" and code is not None and code < 0
          and output is not None and _watch_ended_for_memory(output)):
        found["cap_end"] = "memory"
    return found


def _watch_ended_for_memory(output: Path) -> bool:
    """Whether the end of the run's output `output` holds the watch's memory line."""
    try:
        with open(output, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - _WATCH_TAIL_BYTES))
            tail = fh.read()
    except OSError:
        return False
    return _WATCH_MEMORY_END.search(tail) is not None


@quiet.restarts
def check(name: str, stage: str, *, by: str, step: str | None = None,
          full: bool = False, timeout_s: float | None = None, settings=None,
          wait_s: float = write.WAIT_S, at: str | None = None,
          env=None, wait: bool = True, say=None, urgent: bool = False,
          lane: str | None = None, if_due: bool = False, ask_again: bool = False,
          wait_for_result: bool = False, local: bool = False, early: bool = False,
          first: bool = False, on_done_when: Callable | None = None
          ) -> (Ran | Cut | CiChecked | NotRun | cloud_check.CloudChecked
                | precheck_owed.Stopped):
    """Run the check as `_check_run` says, and give what it gives; then, for a check
    with no `step` whose pass at the tip it ran, read or yielded to, run the stage's
    `done-when` step (`done_when_after`). `on_done_when` gets that run's `Ran`, or the
    `Refused` that kept it from running. The result is the check's own, whatever the
    `done-when` run gives. Last, in a project that names its check places, it tells who is
    told of a run a place cut (`cut_notices`). An update of the install that comes before that run starts
    this process again only where the check isn't run twice for it."""
    from . import check_driver, cut_notices

    settings = own.load() if settings is None else settings
    told = cut_notices.Notices(name, stage, settings=settings, wait_s=wait_s, env=env,
                               say=say)
    try:
        with check_driver.Driver(name, stage, by=by, env=env) as driver:
            try:
                found = _check_run(
                    name, stage, by=by, step=step, full=full, timeout_s=timeout_s,
                    settings=settings, wait_s=wait_s, at=at, env=env, wait=wait, say=say,
                    urgent=urgent, lane=lane, if_due=if_due, ask_again=ask_again,
                    wait_for_result=wait_for_result, local=local, early=early, first=first,
                    driver=driver, told=told)
            except quiet.Blocked as exc:
                exc.env.update(driver.carried())
                raise
            if step is None:
                done_when_after(found, by=by, settings=settings, wait_s=wait_s, at=at,
                                env=env, wait=wait, say=say, on_done_when=on_done_when,
                                if_due=if_due)
    except quiet.Blocked:
        raise  # started again, the check reads what it left and tells of it then
    except RoundsError:
        if step is None:
            told.send()
        raise
    # The build's lock is let go: nothing is held while a notice is sent.
    if step is None:
        told.send()
    return found


def _passed_at(found) -> tuple[str | None, bool]:
    """The tip a check's result says the check passed at, None where it says no pass;
    and whether the check ran or read it now, not only found it run."""
    from . import cloud_check

    if isinstance(found, Ran):
        return (found.commit if found.passed and found.step == CHECK else None), True
    if isinstance(found, NotRun):
        passed = (not found.finished and found.run is not None
                  and found.run.get("commit") == found.commit
                  and found.run.get("exit_code") == 0)
        return (found.commit if passed else None), False
    if isinstance(found, (CiChecked, cloud_check.CloudChecked)):
        # A pass read before, not now, is yielded to as a check with `if_due` is.
        return (found.commit if found.passed else None), not found.already
    return None, False


def done_when_after(found, *, by: str, settings, wait_s: float = write.WAIT_S,
                    at: str | None = None, env=None, wait: bool = True, say=None,
                    on_done_when: Callable | None = None, if_due: bool = False):
    """Run the `done-when` step of the stage a check's result `found` is of, right after
    the check passed at the tip, where the stage's record names `done_run`: at once
    after a run, a read of CI or of a cloud session, or a run on a lane that passed
    there; and after a check with `if_due` that yielded to a pass at the tip, only
    while no `done-when` run is recorded at that tip. A check that ended with a result
    recorded while it waited leaves it to the command that recorded it, which runs it
    itself. It runs here, as `check --step
    done-when` does, so it takes a command step's worktree, scratch, moved-tip rules,
    time limit and output file; where those refuse it (a worktree on another machine,
    one that is not clean), nothing runs, and it is left to be run by hand. Gives
    the `Ran`, or the `Refused`, also passed to `on_done_when`; None where nothing was
    due.

    Where an update of the install goes first, a check that ran just now is not to run
    again for this: the `done-when` run is left to be run by hand. After a check with
    `if_due`, or a read of CI or of a cloud session, `quiet.Blocked` goes out to
    `quiet.restarts`: started again, without `--again`, that check yields to its pass, or
    reads it."""
    from . import cloud_check
    tip, now = _passed_at(found)
    if tip is None or (isinstance(found, NotRun) and found.while_waiting):
        return None
    project, slug = folders.split(found.name)
    home = folders.home(project, settings)
    state = write.look(write.Where(home.project, home.rounds_dir, slug), wait_s=wait_s,
                       env=env).state
    if done_when.entry(done_when.of_stage(state, found.stage)) is None:
        return None
    if not now and any(one.get("commit") == tip
                       for one in runs(state, found.stage, done_when.STEP)):
        return None
    try:
        ran = _check_run(found.name, found.stage, by=by, step=done_when.STEP,
                         settings=settings, wait_s=wait_s, at=at, env=env, wait=wait,
                         say=say)
    except Refused as exc:
        ran = exc
    except quiet.Blocked:
        if if_due or not isinstance(found, Ran):
            raise quiet.Blocked(done=[cloud_check.AGAIN]) from None
        ran = Refused([Unmet(
            "an update of the install goes first, and started again after it this check "
            "would run a second time",
            f"once the update is through: moxi rounds check {found.name} {found.stage} "
            f"--step {done_when.STEP}")])
    if on_done_when is not None:
        on_done_when(ran)
    return ran


def _check_run(name: str, stage: str, *, by: str, step: str | None = None,
               full: bool = False, timeout_s: float | None = None, settings=None,
               wait_s: float = write.WAIT_S, at: str | None = None,
               env=None, wait: bool = True, say=None, urgent: bool = False,
               lane: str | None = None, if_due: bool = False, ask_again: bool = False,
               wait_for_result: bool = False, local: bool = False, early: bool = False,
               first: bool = False, driver: check_driver.Driver | None = None,
               told: cut_notices.Notices | None = None
               ) -> (Ran | Cut | CiChecked | NotRun | cloud_check.CloudChecked
                     | precheck_owed.Stopped):
    """Run the repo's check for the build of `stage` in the round `name` at its tip,
    and record the run; with `step`, run that command step of the user's own instead,
    and record the run under its name. In a repo that declares `ci`, with neither
    `step` nor `full`, check by CI instead (`CiChecked`): push the tip where the
    setting names a remote, run the local part unless it passed at the tip, and read
    CI; in a queue project, only where it is checked by CI (`by_ci`), by the build
    workflows, with no local part. In a queue project checked in a cloud session
    (`by_cloud`), with none of `step`, `full` and `local`, ask for the check or read
    its result (`cloud_check.check`, giving a `cloud_check.CloudChecked`): `ask_again` asks
    afresh at the same tip and `wait_for_result` reads a pending result until it is
    there or the project's `cloud_check.wait_s` pass; neither is taken by any other
    check. A build whose pick holds no package, more than the project's
    `cloud_check.packages_max` or one of its `not_packages` (`cloud_check.KeptHere`) is
    checked here instead, as with `local`, and there the two change nothing. `local` runs such a build's check here in place of the cloud's, as a
    project checked here would (the scoped check, with no pre-check gate), and its
    pass meets the check as any run here does; it is taken by
    no other check. `timeout_s` is the time limit of the run rounds makes, in place of its own.
    `settings` is what `settings.load()` gives, read now when left out. `wait` says
    whether to wait for the machine's check lock while another run holds it; `say`
    gets the lines that say who holds it and how long the wait was.

    A run of the repo's check that may go to a lane (`_lanes_look`), in a project that names
    lanes, chooses where it runs before it takes any place here: here when a place is
    free now; else the first of the project's lanes, in its order, that takes the run
    now (`sending.send`, not waiting), each lane that is busy, can't be reached or isn't
    ready said to `say` and passed over; else here, waiting in line as with no lane, or
    refused with `wait` false. `urgent` keeps it here and asks no lane; `lane` sends it to
    that lane, waiting in its line unless `wait` is false, and refuses it, with nothing
    recorded, when that lane gives no result. A run on a lane holds no place here.

    In a project that names its places in order (`check_places`), a check that names none
    itself goes to the first of them that fits the build's pick and can start it now
    (`check_places.fitting`, `check_places.Choice`): this machine counts once every lane
    named ahead of it has had its say, and only then does the check's ticket take it. A
    build that fits no place is refused. Where no place is left it raises what
    `check_places.Choice.none_left` gives, and where the wait stalls `cloud_send.NoResult`,
    worth running again. `local` keeps such a project's check
    here, as `urgent` does, and with `lane` it is refused. Where the cloud is in the list,
    the check goes by its newest cloud request first and the cloud is weighed as one of the
    places (`cloud_place`); it gives a `cloud_check.CloudChecked` where the cloud ended it.
    There a check with neither `wait_for_result` nor `if_due` sends nothing: beside a
    request that a session may have been started for it reads its branch once and ends,
    with no lock of the build taken, and where it picks the cloud it records the request
    and ends. `local` and `lane` run at that place whatever the requests there say, and
    `ask_again` records a request that the cloud alone may answer, whatever its limits.

    In such a project a run of the whole check that a machine started and that gave no
    result (`cut_of`, or a lane lost mid-run) is recorded as a `check.unfinished`, never as
    a `check.ran`, whichever way its place was picked. A check that named its place gives a
    `Cut`. One that picked it lets go of all it holds, its build's lock and its place in
    line too, takes that lock again and goes on with the places its tip has not used up
    (`check_places.cuts_at`), behind the checks that wait already. Everywhere else a
    cut run is a `check.ran` (`is_cut`), and a lost lane refuses the check with nothing
    recorded.

    With `if_due`, a run of `run_as` (the check, or `step`) recorded at the tip, of any
    result, or the build being finished, makes it run nothing and record nothing and
    give a `NotRun`; a green here by a command the project no longer declares does not
    (`_stands`). It is read under the round's lock before it takes its place in the line,
    and read again once it holds a place of the check lock, or a lane it chose itself
    has placed it (`_Held.on_held`), so a check that ran while it waited in line is
    yielded to. Between the two, for the repo's own check, every part its pre-check still
    owes runs first, each in a place of its own (`precheck_owed.run_owed`); where a part
    fails, or the project has the rest wait for a verdict that does not count yet, the
    check does not run and a `precheck_owed.Stopped` says why. `early` runs the parts the
    project runs before that verdict, never the check.

    For a check in the cloud, `if_due` means `wait_for_result` after the same look, made
    once, at the start: with a run recorded at the tip it gives the `NotRun`, and else it
    waits for the result. Where the newest request there ended with a check that didn't
    finish, it says so and asks for nothing. Beside `ask_again` it changes nothing.

    Where the project names a cloud task (`cloud_check.start`), rounds sends its checks
    itself (`cloud_send`): with `wait_for_result` or `if_due` the check asks where nothing
    was asked, sends, waits and records, and starts again after an update of the install;
    `ask_again` records one request and ends, and is refused beside either of them.

    `first` puts the run's tickets ahead of every other waiting check of its build's
    level and rank, as `moxi rounds line --first` does, and so in the line of the checks
    that wait to be sent to the cloud where rounds sends them (`cloud_send`); any other
    check that takes no place here is not changed by it.

    Each ticket the run takes carries its build's urgency level and rank as the round's
    log has them then (`_LevelWatch`), its ticket in the line of the checks that wait to
    be sent to the cloud too. The check of a parked build, one whose level runs
    `never`, is refused at the start, before anything runs, is pushed or is asked for;
    with `if_due` a run recorded at the tip still answers first. A run that waits in the
    line reads the level again at most every `LEVEL_READ_S`: parked meanwhile, it leaves
    the line and waits out of it until the level runs again, then takes a ticket again; at
    another level or rank its ticket is moved there. A run that holds a place, or that a
    lane has placed, runs to its end whatever becomes of its level.

    Started inside a place of the line (a held command, another check), a run that needs
    a place here is refused, its owed pre-check parts too (`_not_inside`): one job holds
    one place.

    In a project that sets `check_places`, a check that names no place of its own drives
    its build (`driver`): it holds the build's lock from before the parts to the end of
    the command, and waits for a run of this check that was left with nobody to record it
    (`check_driver`). A run of the whole check that is recorded at the tip after the
    command began ends it, whatever it waits for: nothing runs, and it gives a `NotRun`
    with that run; with `full`, only another full run does.

    Where an update of the install is pending or was made, before a place is asked for, at
    a poll of a wait or as the place is given, it lets go of everything it holds, waits
    until the update is through and starts this process again (`quiet.restarts`).

    Raises `BadArgument` for no stage, a time limit that is not above 0, `early` without
    `if_due` or with `step`, `step` with
    `full`, `urgent` with `lane`, `step` with `lane`, a `step` whose name no step of
    the user's own can have, `local` with any of `step`, `full`, `ask_again` and
    `wait_for_result`; `ask_again`, `wait_for_result` or `local` for a check that is not
    in the cloud; and `urgent` or `lane` for one that is, unless with `local`, but where
    the cloud is in the project's list only `urgent`, `lane` with any of `local`,
    `ask_again` and `wait_for_result`, and `wait` false with `wait_for_result` or `if_due`
    in a check that names no place; `urgent` is
    the verb's `--here` (or `--urgent`), which keeps the check on this machine; what
    `folders.home` raises for a round that can't be found; and `Refused` with every
    condition that does not hold before the run, with a refused push, with what
    changed during the run, with the check lock held and `wait` false, or with a
    failed read of CI when nothing ran, in which case nothing is recorded."""
    from . import cloud_check

    if not isinstance(stage, str) or not stage.strip():
        raise BadArgument("no stage is named, so no build is known to check",
                          f"moxi rounds check {name} B<n>, or run moxi rounds check in "
                          "the build's worktree")
    if timeout_s is not None and (isinstance(timeout_s, bool) or timeout_s <= 0):
        raise BadArgument(f"{timeout_s!r} is no time limit",
                          "give --timeout-s a number of seconds above 0")
    _step_name(name, stage, step)
    gate = quiet.Gate("check", round_name=name, stage=stage, env=env)
    if full and step is not None:
        raise BadArgument("--full runs the repo's check, and --step a step of your own",
                          "give one of them")
    if early and (not if_due or step is not None):
        raise BadArgument("--early runs the pre-check parts that run before a build's "
                          "verification, as a part of --if-due, and never a check or a "
                          "step", "give it with --if-due and without --step")
    if urgent and lane is not None:
        raise BadArgument("--here (or --urgent) keeps the check on this machine, and --lane "
                          "sends it to another", "give one of them")
    if step is not None and lane is not None:
        raise BadArgument("a command step of your own runs here: its words come from the "
                          "round's flow and may read this machine's state",
                          "leave --lane out")
    if local and (step is not None or full or ask_again or wait_for_result):
        raise BadArgument("--local runs the build's scoped check here in place of the "
                          "cloud's, and --step, --full, --again and --wait each ask for "
                          "something else", "leave them out, or leave --local out")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = gate.round_name = f"{home.project}/{slug}"
    cloud_repo = None if step is not None or full else _cloud_repo(
        home, slug, stage, settings, wait_s=wait_s, env=env,
        say=say if wait_for_result or if_due else None, look=gate.look)
    in_the_cloud = cloud_repo is not None
    #: Whether the cloud is one of the places the project names in order.
    cloud_listed = in_the_cloud and check_places.order(settings, cloud_repo) is not None
    where = write.Where(home.project, home.rounds_dir, slug)
    if local and not in_the_cloud and not _names_places(where, stage, settings,
                                                        wait_s=wait_s, env=env):
        raise BadArgument(f"--local runs here the check of a build whose project is "
                          f"checked in a cloud session (check_by = \"cloud\") or names "
                          f"the places of its checks (check_places), and the check of "
                          f"{name} {stage} is neither: it runs here already",
                          "leave --local out")
    if local and lane is not None and (cloud_listed or not in_the_cloud):
        raise BadArgument("--local keeps the check on this machine, and --lane sends it "
                          "to another", "give one of them")
    if cloud_listed and lane is not None and (ask_again or wait_for_result):
        raise BadArgument("--lane runs the check on that lane, and --again and --wait ask "
                          "the cloud for it", "give one of them")
    if (cloud_listed and not wait and (wait_for_result or if_due)
            and not (local or early or lane is not None)):
        raise BadArgument("--no-wait asks each place of the check once, and --wait and "
                          "--if-due send it to a cloud session and wait for the result",
                          "leave --no-wait out, or name the place: --local or --lane NAME")
    if in_the_cloud and ask_again and (wait_for_result or if_due):
        from . import cloud_send

        if cloud_send.starts(settings, cloud_repo):
            command = f"moxi rounds check {name} {stage}"
            raise BadArgument(
                "--again asks for a fresh cloud session and ends, and --wait and --if-due "
                "send what is asked for, so that a check started again never asks twice",
                f"run {command} --again, then {command} --wait")
    standing: dict = {}
    watch = _LevelWatch(where, name, stage, settings, wait_s=wait_s, env=env, say=say)
    parked = watch.refuse(
        _state_now(where, stage, settings, wait_s=wait_s, env=env, look=gate.look,
                   say=say if in_the_cloud and (wait_for_result or if_due) else None),
        if_due=(CHECK if step is None else step) if if_due else None)
    if parked is not None:
        return parked
    count = queue_count.found(env, wait=wait and lane is None, say=say)
    waiting = _Held(wait=wait, say=say, env=env, name=name,
                    again=(f"moxi rounds check {name} {stage}"
                           + (" --if-due" if if_due else " --wait" if wait_for_result
                              else "")),
                    limits=LockLimits(settings), quiet_gate=gate, count=count,
                    level=watch)
    names_none = not (step is not None or early or urgent or local or lane is not None
                      or ask_again)

    def in_the_place(**more) -> cloud_send.Checked:
        """The check as the cloud, one of its project's places, has it."""
        return cloud_send.Checked(
            name, stage, repo=cloud_repo, by=by, settings=settings, home=home, slug=slug,
            stamp=gate.stamp, wait_s=wait_s, at=at, env=env, say=say, among_places=True,
            level=watch, **more)

    if cloud_listed:
        from . import cloud_place, cloud_send

        if names_none and not (wait_for_result or if_due):
            done = cloud_place.read_sent(in_the_place())
            if done is not None:
                return done
    if driver is not None and names_none and (cloud_listed or not wait_for_result):
        driver.begin(name, where, settings, full=full, wait_s=wait_s,
                     read=(functools.partial(
                         _past_lock, where, stage, settings=settings, wait_s=wait_s,
                         say=say, env=env, look=gate.look)
                         if cloud_listed and say is not None else None))
    drives = driver is not None and driver.drives
    # A check of a build whose cloud is one of its places, and that names none itself.
    by_choice = drives and cloud_listed
    if drives:
        waiting = dataclasses.replace(waiting, on_look=driver.poll, try_again=True)
        try:
            with _count_kept(count):
                driver.take(waiting, first=first)
        except _AlreadyChecked as exc:
            return exc.found
    if if_due and step is None:
        from . import precheck_owed

        goes_on = False
        try:
            stopped, standing = precheck_owed.run_owed(
                name, stage, by=by, where=where, settings=settings, early=early,
                first=first, check_in_line=lane is None, wait_s=wait_s, at=at, env=env,
                held=waiting,
                look=lambda view: _look(
                    view, name=name, stage=stage, step=None, settings=settings,
                    again=f"moxi rounds check {name} {stage} --if-due", timeout_s=timeout_s,
                    by_ci_run=False, full=full, findings_wait=False, early=early))
            goes_on = stopped is None
        except _AlreadyChecked as exc:
            return exc.found
        finally:
            # A driver that left the count for its build's lock comes back into it with
            # its place in hand, not here.
            if count is not None and not (goes_on and drives):
                count.end()
        if stopped is not None:
            return stopped
    if in_the_cloud and not (local or by_choice or (cloud_listed and lane is not None)):
        from . import cloud_send

        cloud_check.refuse_elsewhere(urgent=urgent, lane=lane, listed=cloud_listed)
        # An asked-for fresh run looks for no run on record and waits only when told to.
        yields = if_due and not ask_again
        waits = wait_for_result or yields
        sends = cloud_send.starts(settings, cloud_repo)
        run = cloud_send.check if sends else cloud_check.check
        options = ({"repo": cloud_repo, "stamp": gate.stamp, "listed": cloud_listed,
                    "first": first, "level": watch}
                   if sends
                   else {"quiet_gate": gate})
        try:
            done = run(name, stage, by=by, settings=settings, home=home, slug=slug,
                       again=ask_again, wait=waits, if_due=yields, wait_s=wait_s, at=at,
                       env=env, say=say, **options)
            if done.ran is not None:
                # A result on record ends its session, whoever recorded it.
                cloud_send.Sessions(cloud_repo, env, say).remove(done.branch)
            return done
        except _AlreadyChecked as exc:
            return exc.found
        except cloud_check.KeptHere as exc:
            # From here on the run is the one `--local` makes.
            if say is not None:
                say(f"{exc.why}, so its check runs here, as --local runs it")
            local, ask_again, wait_for_result = True, False, False
    if (ask_again or wait_for_result) and not by_choice:
        raise BadArgument("--again and --wait read a check in a cloud session, and this "
                          "build's check is not one", "leave them out")
    if drives:
        try:
            with _count_kept(count):
                driver.wait_for_left_run(waiting, timeout_s=_check_limit(
                    where, stage, name=name, settings=settings, full=full,
                    given_s=timeout_s, wait_s=wait_s, env=env))
        except _AlreadyChecked as exc:
            return exc.found
    run_as = CHECK if step is None else step
    again = (f"moxi rounds check {name} {stage}" + ("" if step is None else f" --step {step}")
             + (" --local" if local else "")
             + (" --wait" if by_choice and wait_for_result else ""))
    looked: dict[int, _Look] = {}
    passed_over: set[str] = set()
    pick_read = False
    picked: tuple[list[str] | None, str | None] = (None, None)
    # What each place of the project's list says of this check, and those it may go to now.
    listed: check_places.Choice | None = None
    choice: check_places.Choice | None = None

    def look(view) -> _Look:
        if id(view) not in looked:
            found = _look(view, name=name, stage=stage, step=step,
                          settings=settings, again=again, timeout_s=timeout_s,
                          by_ci_run=step is None and not full, full=full)
            if step is None:
                # A driver asks its project's places once the pick is read (`act`).
                here_only = urgent or drives or (local and (cloud_listed
                                                            or not in_the_cloud))
                _lanes_look(found, settings, lane=lane, urgent=here_only, again=again,
                            say=say, said=passed_over)
            looked[id(view)] = found
        return looked[id(view)]

    at_once = lock_setting(settings, "at_once")

    def alert() -> check_wait.Alert | None:
        """The alert of one wait for a place."""
        return None if not wait else check_wait.Alert(
            lock_file(env), at_once=at_once, minutes=check_wait.minutes(settings),
            recipient=lambda fields: check_wait.lead_name(name, settings, env),
            say=say)

    if first and not standing:
        standing = {"priority": check_line.above_all(lock_file(env)), "priority_by": by}
    if if_due and step is None and not early:
        # The check a launcher's queue job runs by itself takes no place here beside
        # another whole check.
        standing = {**standing, check_line.SELF_STARTED: True}
    looks: list[_Look] = []

    def checked(state: states.State) -> None:
        tip = looks[0].tip if looks else None
        found = _checked_already(state, stage, run_as, name=name, tip=tip,
                                 settings=settings)
        if found is not None:
            raise _AlreadyChecked(found)

    def on_held() -> None:
        state = write.look(where, wait_s=wait_s, env=env).state
        if drives:
            driver.look(state)
        if if_due:
            checked(state)

    held = _Held(wait=wait, say=say, again=again, env=env, name=name, step=run_as,
                 limits=LockLimits(settings), on_poll=alert(),
                 on_held=on_held if if_due or drives else None, standing=standing,
                 quiet_gate=gate, count=count, on_look=driver.poll if drives else None,
                 try_again=drives, level=watch)
    ran_argv: list = []

    gated: list[dict] = []

    def act(view):
        nonlocal pick_read, picked, listed, choice
        found = look(view)
        if found.scratch_line and say is not None:
            say(found.scratch_line)
        if found.local_due if found.ci is not None else lane is None:
            _not_inside(held)  # before the gate runs and anything is pushed
        if step is None:
            field = _gate(found, name=name, stage=stage, env=env)
            if field is not None:
                gated.append(field)
            _hand(found, None, env=env)
            looks[0].handed = found.handed
            if not pick_read:
                *picked, pick_failed = _read_pick(found, settings=settings, say=say)
                # A check by CI runs its local part here and asks no place.
                if drives and found.ci is None:
                    listed = _places_look(found, picked[0], settings=settings, say=say,
                                          full=full, pick_failed=pick_failed)
                pick_read = True
            if listed is not None:
                listed.go_by(check_places.cuts_at(view.state, stage, tip=found.tip,
                                                  full=found.full))
                choice = listed if cloud is None else cloud.among(listed, view.state)
                if told is not None:
                    told.choices = listed, choice
                if not choice.fitting.places:
                    raise Refused([check_places.none_fits(
                        choice.fitting, repo=found.build.repo, again=again)])
                if not choice.left:
                    raise _none_left(found, choice, name=name,
                                     again=waiting.again + (" --full" if full else ""))
            found.pick, found.pick_dir = picked
            looks[0].pick, looks[0].pick_dir = picked
            if cloud is not None:
                cloud.checked.pick = _pick_fields(found)
            if choice is not None:
                found.choice, found.lanes = choice, choice.lanes
                found.cloud = cloud if choice.cloud else None
        if found.ci is not None:
            return _by_ci(found, again=again, held=held)
        where = ("the check's command in the settings" if step is None
                 else f"the argv of the step {step} in the round's flow")
        fix = f"fix {where}, then {again}"
        if found.lanes or found.cloud is not None:
            return _choose(found, fix, held=held, keep=keep, settings=settings,
                           lane=lane)
        return _run(found, found.argv, found.timeout_s, fix, held=held,
                    memory_mib=found.memory_mib, workers=found.workers,
                    alone=found.alone, keep=keep, env=_run_env(found))

    def cut_entry(before, result) -> write.Entry | None:
        """The record of a run a machine cut, None for one that ran to its end."""
        if isinstance(result, _LostRun):
            place, output = result.lane, result.output
            cut = cloud_check.LOST, result.why
        else:
            code, duration_s, output, taken, cap = result
            place = taken.lane if isinstance(taken, _OnLane) else HERE
            cut = cut_of(code, cap, duration_s)
        if cut is None:
            return None
        return write.Entry(cloud_check.UNFINISHED_EVENT, {
            "stage": stage, "commit": before.tip, "merge_base": before.merge_base,
            "branch": None, "result_commit": None, "result_exit": None,
            "place": place, "cause": cut[0], "why": cut[1],
            "output": places.contract_home(output), **_pick_fields(before),
            **({"full": True} if before.full else {})})

    def event(view, result):
        before = looks[0]
        moved = _moved(before, name=name, stage=stage, again=again)
        if moved:
            raise Refused(moved)
        gate = {} if not gated else {PRECHECK: gated[-1]}
        if before.ci is not None:
            return _ci_entries(before, result, stage=stage, name=name, gate=gate)
        if step is None and _lists_places(before, settings):
            entry = cut_entry(before, result)
            if entry is not None:
                return entry
        code, duration_s, output, taken, cap = result
        on_lane = isinstance(taken, _OnLane)
        argv = taken.argv if on_lane else before.argv
        handed = {} if on_lane or before.handed is None else before.handed.fields()
        ran_argv.append(argv)
        # Only a run of the project's check here names the words it was declared with: a
        # step of the user's own is compared by its argv, and a lane's run with nothing.
        words = ({} if on_lane or before.declared is None
                 else {"declared": recorded_argv(before.declared)})
        place = taken.lane if on_lane else HERE
        passed = {} if choice is None else {
            "passed_over": [one.field() for one in choice.passed_over(place)]}
        return write.Entry(RAN, {
            "stage": stage, "step": run_as, "place": place,
            "commit": before.tip, "merge_base": before.merge_base,
            "argv": recorded_argv(argv), **words,
            "exit_code": code, "duration_s": duration_s,
            "output": places.contract_home(output),
            **passed, **_pick_fields(before),
            **(_lane_fields(taken, settings, before) if on_lane else lock_fields(taken)),
            **cap,
            **({"full": True} if before.full else {}),
            **_first_at(before), **gate, **handed})

    def gate_and_keep(view):
        if drives:
            driver.look(view.state)
        found = look(view)
        if not looks:
            looks.append(found)
        if if_due:
            checked(view.state)
        if cloud is not None and not found.unmet:
            cloud.checked.read_build(view)  # the build is where its request was read
        return found.unmet

    cloud = None
    if by_choice:
        cloud = cloud_place.CloudPlace(
            in_the_place(count=count, on_look=driver.poll, first=first),
            lock_path=lock_file(env), sends=wait_for_result or if_due, if_due=if_due,
            standing=standing, level=watch, goes_on=lambda done: goes_on(
                _cut_of(done.ran, name=name, stage=stage, failed=done.failed),
                recorded=not done.already))
        driver.watch = cloud.watch

    #: The line of each cut this command has recorded, for a refusal that comes after it.
    cuts_recorded: list[str] = []

    def goes_on(cut: Cut, *, recorded: bool = True) -> None:
        """The place that `cut` this check is let go and the cut on record, by this command
        where `recorded`: say it, and give back all that the check still has, so that it asks
        its next place as a new check does, the build's lock taken again and its place in the
        line at the end."""
        nonlocal held
        if recorded:
            cuts_recorded.append(cut.line)
        if say is not None:
            say(cut.line)
            say(f"output: {cut.output}" if cut.output is not None
                else f"branch: {cut.event.get('branch')}")
            for _callback, error in cut.failed:
                say(f"what is kept from the record was not brought up to date ({error}); "
                    "the next command that writes does it again")
            say("the check goes on with the places left")
        gate.leave()
        driver.give_back()
        if told is not None:
            told.send()
        kept = {key: value for key, value in held.standing.items() if key != "line_n"}
        held = dataclasses.replace(held, standing=kept, on_poll=alert())
        if cloud is not None:
            cloud.standing = dict(kept)
        driver.take(waiting)
        driver.wait_for_left_run(waiting, timeout_s=_check_limit(
            where, stage, name=name, settings=settings, full=full, given_s=timeout_s,
            wait_s=wait_s, env=env))

    # The place a run takes is let go only once its record is appended or refused.
    try:
        while True:
            if cloud is not None:
                done = cloud.read()
                if done is not None:
                    return done
            try:
                with ExitStack() as keep:
                    written = write.record(
                        where, by=by, gates=[gate_and_keep],
                        act=act, event=event, long_act=True, wait_s=wait_s, at=at, env=env)
                cut = (None if looks[0].ci is not None
                       else _cut_in(written, name=name, stage=stage))
                if cut is None or choice is None:
                    break
                goes_on(cut)
                raise ReadAgain
            except ReadAgain as exc:
                if exc.done is not None:
                    return exc.done
                looks.clear()
                looked.clear()
                gated.clear()
    except _AlreadyChecked as exc:
        return exc.found
    except Refused as exc:
        if not cuts_recorded or exc.done:
            raise
        raise Refused(exc.unmet, done=cuts_recorded) from exc
    finally:
        if count is not None:
            count.end()
        # The place is let go and the run on record, or refused.
        gate.leave()
    if looks[0].ci is not None:
        return _ci_checked(looks[0], written, name=name, stage=stage)
    if cut is not None:
        return cut
    one = written.events[-1]
    return Ran(name=name, stage=stage, step=run_as, commit=one["commit"],
               merge_base=one["merge_base"], argv=tuple(ran_argv[-1]),
               exit_code=one["exit_code"], duration_s=one["duration_s"],
               output=Path(places.expand_home(one["output"])), event=one,
               failed=written.failed, lane=one.get("lane"), lane_host=one.get("lane_host"))


def _cut_in(written: write.Written, *, name: str, stage: str) -> Cut | None:
    """The cut a check of `stage` in the round `name` has `written`, None for any other
    record."""
    from . import cloud_check

    one = written.events[-1]
    return (_cut_of(one, name=name, stage=stage, failed=written.failed)
            if one["type"] == cloud_check.UNFINISHED_EVENT else None)


def _cut_of(event: Mapping, *, name: str, stage: str, failed: tuple) -> Cut:
    """The cut that the `check.unfinished` `event` is of."""
    from . import cloud_check

    output = event.get("output")
    return Cut(name=name, stage=stage, commit=event["commit"],
               merge_base=event["merge_base"], place=cloud_check.cut_place(event),
               cause=cloud_check.cut_cause(event), why=str(event.get("why")),
               output=None if output is None else Path(places.expand_home(output)),
               event=dict(event), failed=failed)


def _none_left(found: _Look, choice: check_places.Choice, *, name: str, again: str
               ) -> RoundsError:
    """What the check of the build in the round `name` ends with, or `again` starts afresh,
    once no place of its `choice` is left (`check_places.Choice.none_left`)."""
    return choice.none_left(
        repo=found.build.repo, command=f"moxi rounds check {name} {found.build.stage}",
        again=again, full=found.full)


@contextmanager
def _count_kept(count: queue_count.Count | None) -> Iterator[None]:
    """End the check's wait outside the launcher's command count (`Count.end`) where the
    block raises, so a check that ends there leaves no mark; else keep it as it is."""
    raised = True
    try:
        yield
        raised = False
    finally:
        if raised and count is not None:
            count.end()


def _names_places(where: write.Where, stage: str, settings, *, wait_s: float, env) -> bool:
    """Whether the project of the current build of `stage` names the places its checks may
    run on (`check_places`). The round is read only where some project does."""
    if not check_places.any_order(settings):
        return False
    build = builds.current(write.look(where, wait_s=wait_s, env=env).state, stage)
    return build is not None and check_places.order(settings, build.repo) is not None


def _places_look(found: _Look, picked: list[str] | None, *, settings, say, full: bool,
                 pick_failed: str | None) -> check_places.Choice:
    """The places a check that drives its build may run on, said to `say` in the project's
    order with each that doesn't fit."""
    fits = check_places.fitting(settings, found.build.repo, picked, full=full,
                                pick_failed=pick_failed)
    for line in fits.lines() if say is not None else ():
        say(line)
    return check_places.Choice(fits)


def _past_lock(where: write.Where, stage: str, **options) -> write.View:
    """`cloud_send.past_lock`: the round, read once its lock is free."""
    from . import cloud_send

    return cloud_send.past_lock(where, stage, **options)


def _check_limit(where: write.Where, stage: str, *, name: str, settings, full: bool,
                 given_s: float | None, wait_s: float, env) -> float:
    """The time limit in seconds of the whole check of the current build of `stage`, as a
    run of it reads it."""
    state = write.look(where, wait_s=wait_s, env=env).state
    build = builds.current(state, stage)
    own_s = None if build is None else _command(state, build, None, name=name,
                                                settings=settings, full=full)[1]
    return _limit(given_s, own_s)


def _cloud_repo(home: folders.Home, slug: str, stage: str, settings, *,
                wait_s: float, env, say=None,
                look: Callable[[], None] | None = None) -> str | None:
    """The repo of the current build of `stage` where it is checked in a cloud session
    (`by_cloud`), read under the round's lock; None where it isn't, with nothing read when
    no project is. For a check that waits (`say` given) a round's lock that is held is
    waited for where rounds starts the cloud checks of the project the stage is built in
    (`cloud_send.past_lock`), `look` called at each poll of that wait."""
    if not any(table.get("check_by") == own.CHECK_BY_CLOUD
               for table in settings["projects"].values()):
        return None
    build = builds.current(
        _state_now(write.Where(home.project, home.rounds_dir, slug), stage, settings,
                   wait_s=wait_s, env=env, say=say, look=look), stage)
    return build.repo if build is not None and by_cloud(settings, build.repo) else None


def _state_now(where: write.Where, stage: str, settings, *, wait_s: float, env, say=None,
               look: Callable[[], None] | None = None) -> states.State:
    """The state of the round `where`, read under its lock. With `say`, a lock that is
    held is waited for as `cloud_send.past_lock` does, `look` called at each poll of that
    wait; without it, or for a project whose cloud checks rounds doesn't start, a held
    lock raises `Locked`."""
    if say is None:
        return write.look(where, wait_s=wait_s, env=env).state
    from . import cloud_send

    return cloud_send.past_lock(where, stage, settings=settings, wait_s=wait_s, say=say,
                                env=env, look=look).state


def _one_at_a_time() -> check_line.Limits:
    """The check lock's default figures: one run at a time."""
    return check_line.Limits(at_once=1, need_mib=0)


def build_stands(state: states.State, stage: str, settings) -> tuple[float, int]:
    """The `level_order` and `rank` the tickets of the open build of `stage` carry, by
    what `state` records of its level (`_LevelWatch`): the plain level and rank 0 for a
    build with none."""
    watch = _LevelWatch(None, "", stage, settings)
    watch.take(state)
    return watch.stands()


@dataclass
class _LevelWatch:
    """The urgency level of the build a run is for, as the run's tickets carry it
    (`check_line.ticket_level`): its level on record (`levels.recorded`) less the plain
    level's order, and its rank; the plain level and rank 0 for a build with none, an
    urgent mark from before levels included. Read from the round's log as each ticket is
    taken (`fields_now`) and, while the run waits in the line, again at most every
    `LEVEL_READ_S` (`poll`). A read that fails (the log locked or unreadable) keeps the
    level read last and is tried again then; it never ends a wait. What the level
    declared when it was set (`as_set`) decides; its name is only said."""

    where: write.Where
    name: str
    stage: str
    settings: object
    wait_s: float = write.WAIT_S
    env: object = None
    say: Callable[[str], None] | None = None
    #: The level on record as read last (`levels.placed`, with `less`, its order less
    #: the plain level's); None for a build with none.
    placed: dict | None = None
    read_at: float | None = None

    def take(self, state: states.State) -> None:
        """Take the level `state` records for the stage's open build. The levels' config
        is read only for a build with one."""
        self.read_at = _monotonic()
        record = levels.recorded(state, self.stage)
        if record is None:
            self.placed = None
            return
        table = levels.configured(self.settings)
        placed = levels.placed(table, record)
        self.placed = {**placed, "less": placed["order"] - levels.plain(table).order}

    def read(self) -> None:
        """Read the level from the round's log now; a read that fails keeps the last."""
        try:
            state = write.look(self.where, wait_s=self.wait_s, env=self.env).state
        except (RoundsError, OSError):
            self.read_at = _monotonic()
            return
        self.take(state)

    @property
    def parked(self) -> bool:
        """Whether the level read last runs `never`, as recorded when it was set."""
        return (self.placed is not None
                and self.placed["as_set"].get("runs") == queue_file.NEVER)

    def stands(self) -> tuple[float, int]:
        """The `level_order` and `rank` its tickets carry."""
        return (0, 0) if self.placed is None else (self.placed["less"], self.placed["rank"])

    def fields(self) -> dict:
        """What a ticket names of the level read last."""
        return check_line.ticket_level(*self.stands())

    def fields_now(self, *, wait: bool, look: Callable[[], None] | None = None,
                   before_waiting: Callable[[], None] | None = None) -> dict:
        """What a ticket taken now names of the level: read now, and, for a run that
        `wait`s, while the build is parked, read again every `LEVEL_READ_S` out of the
        line until it is not (`before_waiting` first, then `out_of_line` with `look`)."""
        self.read()
        if wait and self.parked:
            if before_waiting is not None:
                before_waiting()
            self.out_of_line(look)
        return self.fields()

    def refuse(self, state: states.State, *, if_due: str | None = None) -> NotRun | None:
        """Take the level `state` records and refuse the run of a parked build before
        anything runs. With `if_due`, the step whose run standing at the build's tip
        (`_checked_already`), or the build finished, answers first: that `NotRun`, in
        place of the refusal."""
        self.take(state)
        if not self.parked:
            return None
        if if_due is not None:
            found = _checked_already(state, self.stage, if_due, name=self.name,
                                     tip=_tip_of(state, self.stage),
                                     settings=self.settings)
            if found is not None:
                return found
        raise Refused([Unmet(
            f"{self.name} {self.stage} is {self.placed['level']}, so it runs no check",
            f"release it with moxi rounds mark {self.name} {self.stage} --level LEVEL "
            "--reason TEXT")])

    def out_of_line(self, look: Callable[[], None] | None = None) -> None:
        """Wait out of the line while the build is parked, reading its level every
        `LEVEL_READ_S`, and say so once, and once again when it runs again. `look`, the
        run's `_Held.on_look`, is called after each pause and may raise to end the wait;
        None for none. It does not
        look at the quiet gate meanwhile: it holds nothing an update of the install waits
        for, and started again it would be refused as a parked build's check. The gate
        stops it once it is back in the line or given a place."""
        self._say(f"{self.name} {self.stage} is {self.placed['level']}, so its check "
                  f"waits out of this machine's check line, reading its level every "
                  f"{LEVEL_READ_S:g} s")
        while self.parked:
            _sleep(LEVEL_READ_S)
            if look is not None:
                look()
            self.read()
        self._say(f"{self.name} {self.stage} is {self._words()} now, so its check takes a "
                  "ticket in the line again")

    def poll(self, lock_path: Path, on_poll, ticket: Path, *more,
             look: Callable[[], None] | None = None,
             before_leaving: Callable[[], None] | None = None,
             tag: str | None = None) -> Path | None:
        """At a poll of a wait whose ticket is `ticket`: call `on_poll` (the wait's own,
        None for none) with `ticket` and `more`; then, `LEVEL_READ_S` after the last read,
        read the level. At another level or rank the ticket is rewritten there
        (`check_line.restand`), and None given. Parked, the run leaves the line
        (`before_leaving` first, then `check_line.step_out`), waits out of it
        (`out_of_line` with `look`), and takes a ticket again (`check_line.take_again`),
        its alert started again (`_alert_again`): that ticket's file. Both act on the
        ticket only while it is the wait's own, by its tag `tag`
        (`check_line.own_ticket`)."""
        if on_poll is not None:
            on_poll(ticket, *more)
        if not self.parked:
            if self.read_at is not None and _monotonic() - self.read_at < LEVEL_READ_S:
                return None
            self.read()
            if not self.parked:
                if check_line.restand(lock_path, ticket, *self.stands(),
                                      tag=tag) is not None:
                    self._say(f"{self.name} {self.stage} is {self._words()} now, so its "
                              "ticket moves there in the check line")
                return None
        if before_leaving is not None:
            before_leaving()
        fields = check_line.step_out(lock_path, ticket, tag=tag)
        if fields is None:
            return None
        self.out_of_line(look)
        again = check_line.take_again(lock_path, fields, *self.stands())
        _alert_again(on_poll)
        return again

    def _words(self) -> str:
        if self.placed is None:
            return "at no level"
        return f"at level {self.placed['level']}, rank {self.placed['rank']}"

    def _say(self, line: str) -> None:
        if self.say is not None:
            self.say(line)


def _tip_of(state: states.State, stage: str) -> str | None:
    """The tip of the stage's current build's branch in its worktree; None when it can't
    be read."""
    build = builds.current(state, stage)
    if build is None:
        return None
    worktree = places.expand_home(commission_of(state, build).get("worktree") or "")
    try:
        return read_tip(Path(worktree), build.branch).tip
    except (RoundsError, OSError):
        return None


def _alert_again(alert) -> None:
    """Start a wait's alert (a `check_wait.Alert`) again, as at a new wait: its clock
    starts at its next call, and it tells again; anything else is left as it is."""
    if isinstance(alert, check_wait.Alert):
        alert.started, alert.told, alert.retry_at, alert.key = None, False, None, None


def _polling(held: _Held, **how) -> Callable | None:
    """What a wait in the line calls at each poll: `held.on_poll`, and, for a run of a
    build, its level's poll with `how` (`_LevelWatch.poll`: `tag` names the wait's
    ticket as its own), which gives a new ticket's file when the run left the line and
    came back."""
    if held.level is None:
        return held.on_poll
    return functools.partial(held.level.poll, lock_file(held.env), held.on_poll,
                             look=held.on_look, **how)


def _restand_restored(held: _Held, lock_path: Path, ticket: Path,
                      tag: str | None = None) -> None:
    """Read the build's level for a ticket restored after a lane's no-run answer, and
    move it there (`check_line.restand`, while it is the wait's own by its tag `tag`); a
    parked build leaves at its wait's next poll."""
    if held.level is not None:
        held.level.read()
        check_line.restand(lock_path, ticket, *held.level.stands(), tag=tag)


@dataclass(frozen=True)
class _Held:
    """How a run takes the machine's check lock: whether it `wait`s, the `say` that
    gets the waiting lines, the command that runs the check `again`, the `env` the lock
    file's place is read from, the round (`name`) and `step` its ticket and holder
    record name, the reader of the check lock's figures, called at every poll
    (`limits`, a `LockLimits`; one run at a time when not given), the free-memory
    reader (`available`, `check_line.available_mib` when None), the waiting run's
    alert (`on_poll`, a `check_wait.Alert`), called at each poll of a wait, None for
    none, and `on_held`, called with no argument once the run holds a place of the
    check lock, or a lane has placed it, before its command starts (`_now_held`); it
    may raise to run nothing, the place let go. None for none. `standing` is what the
    ticket adds of its run: a priority, a kept place in line, a part's id; `level` the
    run's build's level (`_LevelWatch`)."""

    wait: bool = True
    say: object = None
    again: str = ""
    env: object = None
    name: str = ""
    step: str = ""
    limits: Callable[[], check_line.Limits] = _one_at_a_time
    available: object = None
    on_poll: object = None
    on_held: Callable[[], None] | None = None
    standing: Mapping = dataclasses.field(default_factory=dict)
    #: The quiet gate as this process meets it, or None when the run is not gated: looked
    #: at before a place is asked for, entered once one is held.
    quiet_gate: quiet.Gate | None = None
    #: The run's asks of the launcher's command count (`queue_count.Count`), or None
    #: when it is no queued run that waits.
    count: queue_count.Count | None = None
    #: The level of the build the run is for (`_LevelWatch`), which each of its tickets
    #: carries; None for a run of no build, whose tickets stand at the plain level.
    level: _LevelWatch | None = None
    #: Called with no argument wherever the run looks at the quiet gate, so at each poll of
    #: every wait, and while it waits out of the line for a parked build
    #: (`_LevelWatch.out_of_line`); it may raise to end the wait, all that is held let go.
    #: None for none.
    on_look: Callable[[], None] | None = None
    #: Whether a wait that stalls (`check_line.STALL_S`) ends as one worth running again
    #: (`TRY_AGAIN_EXIT`), in place of a refusal.
    try_again: bool = False


def _not_inside(held: _Held) -> None:
    """Refuse a run that would need a place of the check line while its caller is in one
    (`check_line.inside`): waiting, it would wait for its own caller, and the place it is
    in declared the memory and the workers of another command, not a check's."""
    if check_line.inside(lock_file(held.env), env=held.env):
        raise Refused([Unmet(
            "this command runs inside a place of the machine's check line already, and a "
            "check needs one of its own: it would wait for the run it is a part of",
            f"run it outside that place: {held.again}")])


def _now_held(held: _Held) -> None:
    """The run now holds its place: call `held.on_held`, where one is given, then take the
    quiet gate's ticket (`quiet.Gate.enter`), so an update waits for what runs there.
    Raises `quiet.Blocked`, with no ticket left, where an update came first."""
    if held.on_held is not None:
        held.on_held()
    if held.quiet_gate is not None:
        held.quiet_gate.enter()


def _look_at_gate(held: _Held) -> None:
    """Raise `quiet.Blocked` where an update of the install is pending or was made: what a
    run asks, holding no ticket, before it asks for a place and at each poll of a wait.
    `held.on_look` is called first, where one is given."""
    if held.on_look is not None:
        held.on_look()
    if held.quiet_gate is not None:
        held.quiet_gate.look()


def _stalled(held: _Held, reason: str, fix: str) -> RoundsError:
    """What a wait raises that ended with no place and nothing wrong with the build: a
    refusal, or with `held.try_again` a `cloud_send.NoResult`."""
    if not held.try_again:
        return Refused([Unmet(reason, fix)])
    from . import cloud_send

    return cloud_send.NoResult(reason, fix)


def _place_gone(held: _Held) -> None:
    """The place was let go with nothing run there: give the quiet gate's ticket back
    (`quiet.Gate.leave`), so the run holds no update up while it waits for another."""
    if held.quiet_gate is not None:
        held.quiet_gate.leave()


@contextmanager
def _check_lock(held: _Held, found: _Look, *, memory_mib: int | None = None,
                workers: int | None = None, alone: bool = False,
                now: bool = False) -> Iterator[check_line.Taken]:
    """Hold a place of the machine's check lock for the block, taken in the order the
    runs asked for it (`check_line.slot`), or refused at once where `held.wait` is false
    and no place can be taken now. `memory_mib` is what the run declares it holds at
    most, `workers` the test workers it declares it uses, and `alone` whether it must run
    alone; its root, whose free disk is read, is the build's worktree. With `now`, it
    takes a place only when one can be taken now, and raises `check_line.NotFree` otherwise, having taken nothing. The block gets the place
    taken, to name its output and its command in the holder record
    (`check_line.update_holder`, `check_line.name_first`). Refused inside a place the
    caller is in (`_not_inside`). The ticket carries the level of the run's build
    (`held.level`), read as it is taken, and its wait reads it again (`_polling`); a run
    whose build is parked as its ticket is to be taken leaves the launcher's count before
    it waits out of the line. Raises `quiet.Blocked`, with the place and the line's
    ticket let go, where an update of the install is pending or was made: before the place
    is asked for, at each poll of the wait, while the launcher's count is asked with the
    place in hand, and as the block is about to start."""
    _not_inside(held)
    _look_at_gate(held)
    path = lock_file(held.env)
    count = held.count
    build = found.build
    fields = {**check_line.me(), "round": held.name,
              "stage": None if build is None else build.stage, "step": held.step,
              "repo": None if build is None else build.repo,
              **_pick_fields(found), **held.standing,
              **({} if held.level is None else held.level.fields_now(
                  wait=held.wait, look=held.on_look,
                  before_waiting=None if count is None else count.leave))}
    if now:
        with check_line.slot(path, fields, memory_mib=memory_mib, workers=workers,
                             alone=alone, root=found.worktree,
                             limits=held.limits, wait=False, say=held.say,
                             available=held.available or check_line.available_mib) as taken:
            if count is not None:
                count.rejoin(lambda: _look_at_gate(held))
            _now_held(held)
            yield taken
        return

    ticket_tag = check_line.new_tag()
    polled = _polling(held, tag=ticket_tag)

    def on_poll(ticket: Path) -> Path | None:
        _look_at_gate(held)
        return None if polled is None else polled(ticket)

    with ExitStack() as stack:
        taken = None
        if count is not None and not count.asked:
            try:
                taken = stack.enter_context(check_line.slot(
                    path, fields, memory_mib=memory_mib, workers=workers, alone=alone,
                    root=found.worktree, limits=held.limits, wait=False, say=held.say,
                    available=held.available or check_line.available_mib))
            except check_line.NotFree:
                count.leave()
        if taken is None:
            try:
                taken = stack.enter_context(check_line.slot(
                    path, fields, memory_mib=memory_mib, workers=workers, alone=alone,
                    root=found.worktree, limits=held.limits, wait=held.wait,
                    say=held.say, on_poll=on_poll,
                    available=held.available or check_line.available_mib,
                    ticket_tag=ticket_tag))
            except check_line.NotFree as exc:
                fix = (f"run the check again: {held.again}" if exc.timed_out else
                       f"run it again once those are done: {held.again}, or leave "
                       "--no-wait out to wait in line")
                raise (_stalled(held, exc.words, fix) if exc.timed_out
                       else Refused([Unmet(exc.words, fix)])) from None
        if count is not None:
            count.rejoin(lambda: _look_at_gate(held))
        _now_held(held)
        yield taken


def _run(found: _Look, argv: Sequence[str], timeout_s: float | None,
         fix: str, *, held: _Held, memory_mib: int | None = None,
         workers: int | None = None, alone: bool = False, keep: ExitStack | None = None,
         env: Mapping[str, str] | None = None) -> tuple:
    """Run `argv` in the build's worktree, holding a place of the machine's check lock,
    its output to a new file in the scratch folder: its exit code (None when ended at
    `timeout_s`), duration, output file and the place it held (`check_line.Taken`). The
    place is taken (`_check_lock`) and the run made under it (`run_held`), with no time
    between them. With `keep`, the place is held in that stack, let go when the caller
    closes it, not when the run ends. `env` is the command's environment, `run_held`'s
    own when None."""
    try:
        plan = check_cap(memory_mib, env=held.env)
    except OSError as exc:
        raise RoundsError(f"the command {shlex.join(argv)} could not be started in "
                          f"{found.worktree}: {exc}", fix) from None
    with ExitStack() as own_stack:
        taken = (own_stack if keep is None else keep).enter_context(
            _check_lock(held, found, memory_mib=memory_mib, workers=workers, alone=alone))
        output = _output_file(found.scratch)
        code, duration_s = run_held(taken, argv, cwd=found.worktree, output=output,
                                    timeout_s=timeout_s, fix=fix, cap=plan,
                                    env=_with_ticket(env))
        return code, duration_s, output, taken, cap_fields(plan, code, output)


def _takes_now(choice: check_places.Choice,
               on_silent: Callable[[str, str], None] = lambda _lane, _why: None
               ) -> tuple[str, ...]:
    """The machines `choice` would start the check at now, by one look at the clock. Each
    lane that holds this machine back no more only because its time to answer ran out has
    that as its say first (`Choice.let_pass`), and is given to `on_silent` with its words,
    so a check that starts here says why the lane was passed over."""
    now = _monotonic()
    for lane, why in choice.let_pass(now).items():
        on_silent(lane, why)
    return choice.takes(now)


def _choose(found: _Look, fix: str, *, held: _Held, keep: ExitStack, settings,
            lane: str | None) -> tuple:
    """Where the run goes, and its run: on `lane` when one is named; else here when a
    place is free now, else the first of `found.lanes` that takes it now, else here,
    waiting in line (refused at once where `held.wait` is false). With `found.choice`, the
    places are its places in their order, this machine tried first only where it is named
    first, and not at all where it isn't named. With `found.cloud`, a `CloudPlace`, the
    cloud is one of them: while it takes checks and may take this one, full or not, only
    the machines named ahead of it are polled (`CloudPlace.keeps`), and it is tried when
    a place there is free and no earlier check waits for it. Where it takes nothing, is
    out or cut the check once, every machine is polled, and so is every one once the
    cloud has had no place for the check for the project's `cloud_check.full_wait_s`
    (`CloudPlace.note_wait`). What `_run` gives,
    with an `_OnLane` in place of the place held for a run on a lane, or a `_LostRun` for
    one lost there in a project that names its places. Raises
    `quiet.Blocked` where an update of the install is pending or was made: before a place
    is asked for, at each poll of a wait or as a place is given, with the place, the line's
    ticket and every lane session given back."""
    from . import sending

    say = held.say or (lambda _line: None)
    if lane is not None:
        try:
            return _on_lane(found, lane, settings=settings, held=held, say=say)
        except sending.LaneError as exc:
            _place_gone(held)
            raise Refused([Unmet(exc.reason, exc.fix or held.again)]) from None
    try:
        plan = check_cap(found.memory_mib, env=held.env)
    except OSError as exc:
        raise RoundsError(f"the command {shlex.join(found.argv)} could not be started in "
                          f"{found.worktree}: {exc}", fix) from None
    choice = found.choice
    why: list[str] = []
    taken = None
    machines, cloud = choice, found.cloud
    if cloud is not None and held.level is not None:
        # Whether the cloud takes this check next goes by its build's level now.
        held.level.fields_now(wait=held.wait, look=held.on_look,
                              before_waiting=None if held.count is None
                              else held.count.leave)
    if cloud is not None and choice is not None and choice.cloud:
        # A takes-nothing note is learned before the check is offered a machine.
        cloud.is_open(choice)
    if cloud is not None and choice is not None and (
            cloud.keeps(choice) or cloud.goes_first(choice)):
        machines = choice.before_cloud()
    if choice is None or HERE in _takes_now(machines):
        try:
            taken = keep.enter_context(_check_lock(
                held, found, memory_mib=found.memory_mib, workers=found.workers,
                alone=found.alone, now=True))
        except check_line.NotFree as exc:
            why = [exc.words]
            if choice is not None:
                choice.said(HERE, exc.words)
    else:
        _not_inside(held)
        _look_at_gate(held)
    if taken is not None:
        if choice is not None:
            say(f"this check runs on {check_places.named(HERE)}")
        output = _output_file(found.scratch)
        code, duration_s = run_held(taken, found.argv, cwd=found.worktree, output=output,
                                    timeout_s=found.timeout_s, fix=fix, cap=plan,
                                    env=_run_env(found))
        return code, duration_s, output, taken, cap_fields(plan, code, output)
    if held.count is not None:
        held.count.leave()
    try:
        return _coordinated_choose(found, fix, held=held, keep=keep, settings=settings,
                                   initial_why=why, one_cycle=not held.wait,
                                   ahead=None if machines is choice else machines)
    except quiet.Blocked:
        sending.wait_ended()
        raise


LANE_POLL_S = 5.0
LANE_RECONNECT_S = 30.0


def _coordinated_fields(found: _Look, held: _Held) -> dict:
    """What a coordinated check's ticket and holder record name: the run, the lanes it
    may go to, and what it declares to the line, as a `check_line.slot` ticket does, with
    its build's level as read last (`_LevelWatch.fields`)."""
    build = found.build
    return {**check_line.me(), write.ROUND: held.name,
            "stage": None if build is None else build.stage, "step": held.step,
            "repo": None if build is None else build.repo,
            **_pick_fields(found), **held.standing,
            **({} if held.level is None else held.level.fields()),
            **check_line._declared(found.memory_mib, found.workers, alone=found.alone,
                                   root=found.worktree),
            "lanes": list(found.lanes)}


def _local_coordinated(found: _Look, fix: str, *, held: _Held, keep: ExitStack,
                       ticket: Path, output: Path | None, limits: check_line.Limits,
                       line_state: list[check_line.LineState | None],
                       close: Callable[[], None],
                       on_wait: Callable[[tuple, str], None],
                       on_taken: Callable[[check_line.Taken], None],
                       tag: str | None = None) -> tuple | None:
    """Run locally when the coordinated ticket is the wait's own (by its tag `tag`),
    first, and a place is free now, by the
    check lock's figures `limits`. A wait gives `on_wait` its reason with those figures
    and the run's own need, and its words. `line_state` is the one item its
    caller keeps between the tries of one wait: the line as the last try read it while
    the window after a whole check held it."""
    try:
        plan = check_cap(found.memory_mib, env=held.env)
    except OSError as exc:
        raise RoundsError(f"the command {shlex.join(found.argv)} could not be started in "
                          f"{found.worktree}: {exc}", fix) from None
    try:
        taken = keep.enter_context(check_line.coordinated_place(
            lock_file(held.env), ticket, _coordinated_fields(found, held),
            memory_mib=found.memory_mib, workers=found.workers, alone=found.alone,
            root=found.worktree, limits=lambda: limits,
            available=held.available or check_line.available_mib,
            previous_state=line_state[0], tag=tag))
    except check_line.NotFree as exc:
        line_state[0] = exc.state
        on_wait((exc.reason or exc.words,
                 None if exc.window is None else exc.window.at_s, limits.at_once, limits.need_mib,
                 limits.reserve_growth, limits.by_memory, limits.workers_max,
                 limits.disk_need_mib, exc.need), exc.words)
        return None
    if held.count is not None:
        close()
        held.count.rejoin(lambda: _look_at_gate(held))
    _now_held(held)
    close()
    on_taken(taken)
    if found.choice is not None and held.say is not None:
        held.say(f"this check runs on {check_places.named(HERE)}")
    output = output or _output_file(found.scratch)
    code, duration_s = run_held(taken, found.argv, cwd=found.worktree, output=output,
                                timeout_s=found.timeout_s, fix=fix, cap=plan,
                                env=_run_env(found))
    return code, duration_s, output, taken, cap_fields(plan, code, output)


def _restore_ticket(lock_path: Path, away: Path, lane: str, *, again: str) -> Path:
    """Retry a refused restore for one stale-ticket interval."""
    deadline = _monotonic() + check_line.TICKET_STALE_S
    while True:
        restored = check_line.restore(lock_path, away, lane)
        if restored is not None:
            return restored
        if _monotonic() >= deadline:
            check_line.leave(lock_path, away)
            raise Refused([Unmet(
                f"the check ticket {away} could not be restored after "
                f"{check_line.TICKET_STALE_S:g} s, so nothing ran",
                again)])
        _sleep(check_line.LINE_POLL_S)


def _coordinated_choose(found: _Look, fix: str, *, held: _Held, keep: ExitStack,
                        settings, initial_why: list[str], one_cycle: bool,
                        ahead: check_places.Choice | None = None) -> tuple:
    """Keep trying local admission and automatic lanes. A plain wait owns and polls
    all of its lane heads; a no-wait cycle asks headed lanes one at a time. The wait
    reads its build's level as a plain one does (`_LevelWatch.poll`): a build parked
    meanwhile gives up its lanes' polls and ownership and waits out of the line, and its
    ticket taken again starts the stall clock again. With `ahead`,
    the choice among the machines named before the cloud, those are asked once. The check
    then goes to the cloud where it has room and no earlier check waits for it, waiting
    for the turn; else it waits in this line. While the cloud takes checks and may take
    this one, full or not, only those machines are polled, and the cloud is tried once a
    place is free, the turn is free and no earlier check waits for it. Once it has had no
    place for the check for `cloud_check.full_wait_s` (`CloudPlace.note_wait`), every
    machine is polled too and the first place that is free takes the check, the cloud
    still tried as before; a full cloud is still looked at (`CloudPlace.note_full`).
    Where it takes nothing, every machine is, and the cloud is tried again once it may and
    no machine named before it can start the check. A session that ends, or one that is
    counted, starts the stall clock again.

    The ticket holds the wait's own tag (`check_line.TICKET_TAG`), and every act on it,
    its giving up at the end included, is made only while the file holds that tag, so a
    ticket another check took at its number once it was gone stays as it is. At each poll
    of the wait a ticket found gone is taken again where it stood
    (`check_line.keep_place`), said in a line of its own."""
    from . import sending

    lock_path = lock_file(held.env)
    say = held.say or (lambda _line: None)
    if held.level is not None:
        held.level.fields_now(wait=held.wait and not one_cycle, look=held.on_look)
    choice = found.choice
    cloud = found.cloud

    def for_cloud() -> bool:
        """Whether the ticket says the check waits for a place in the cloud, beside
        machines: it may send, and the cloud has not cut this check once."""
        return (cloud.sends and choice.cloud
                and not choice.cloud_waits(_monotonic()))

    def staying() -> bool:
        """Whether only the machines named ahead of the cloud are asked at this poll: the
        cloud takes checks and may take this one, and the check has waited for a place
        there for less than `cloud_check.full_wait_s` (`CloudPlace.keeps`)."""
        return choice is not None and cloud is not None and cloud.keeps(choice)

    # The one item is the check's ticket in the line, replaced where a lane that ran
    # nothing gives it a new one; `last` holds the ticket as the wait read it last.
    own_tag = check_line.new_tag()
    mine = [check_line.take(lock_path, {
        **_coordinated_fields(found, held),
        **({} if choice is None else {
            check_line.TAKES: list((ahead or choice).takes(_monotonic()))}),
        **({} if cloud is None else {check_line.FOR_CLOUD: for_cloud() and ahead is None}),
        check_line.TICKET_TAG: own_tag,
    })]
    last = [check_line.own_ticket(mine[0], own_tag)]
    still = ("still trying this machine" if choice is None or choice.here
             else "it is asked again")
    output: Path | None = None
    why = list(initial_why)
    wait_started = _monotonic()
    local_reason: list[tuple | None] = [None]
    line_state: list[check_line.LineState | None] = [None]
    figures = check_line.FiguresSaid()

    def here_counts() -> bool:
        """Whether the check would start here now, its ticket saying so first. While it
        stays with the cloud, only a machine named ahead of the cloud counts."""
        if choice is None:
            return True
        picked = choice.before_cloud() if staying() else choice
        takes = _takes_now(picked, on_silent=tell)
        return check_line.rewrite_takes(
            lock_path, mine[0], takes,
            for_cloud=None if cloud is None else for_cloud(), tag=own_tag) and HERE in takes

    def lanes_now() -> tuple[str, ...]:
        """The lanes this poll asks. While the check stays with the cloud, a lane named
        after it is left out."""
        if not staying():
            return found.lanes
        ahead_lanes = set(choice.before_cloud().lanes)
        return tuple(lane for lane in found.lanes if lane in ahead_lanes)

    def on_local_wait(reason: tuple, words: str) -> None:
        if choice is not None:
            choice.said(HERE, words)
        if one_cycle:
            return
        if local_reason[0] != reason:
            say(words)
            local_reason[0] = reason

    def on_local_taken(taken: check_line.Taken) -> None:
        if not one_cycle and local_reason[0] is not None:
            say(check_line._got_words(taken, _monotonic() - wait_started))

    def let_go() -> None:
        """Give up the ticket where it is still the wait's own: once the check has its
        place, another check's may stand at its number."""
        if check_line.own_ticket(mine[0], own_tag) is not None:
            check_line.release_own_lanes(lock_path, mine[0], own_tag)
            check_line.leave(lock_path, mine[0], own_tag)

    polls: dict[str, sending.PollSession] = {}
    next_try = {lane: 0.0 for lane in found.lanes}
    reconnect = {lane: 0.0 for lane in found.lanes}
    last_reason: dict[str, str] = {}
    unreached: dict[str, str] = {}
    last_progress = _monotonic()
    previous_state: tuple | None = None

    def tell(lane: str, reason: str) -> None:
        if last_reason.get(lane) != reason:
            say(f"{reason}; {still}")
            last_reason[lane] = reason

    def lane_failed(lane: str, exc: Exception) -> None:
        if isinstance(exc, sending.Unreachable):
            unreached[lane] = exc.reason
        if choice is not None:
            choice.said(lane, exc.reason)
        tell(lane, exc.reason)

    def close_all(except_lane: str | None = None) -> None:
        for lane, poll in tuple(polls.items()):
            if lane == except_lane:
                continue
            poll.close()
            polls.pop(lane, None)

    def before_leaving() -> None:
        """End every lane's poll as the ticket leaves the line; a lane whose answer was
        still to come is asked afresh once the ticket is back."""
        close_all()
        if choice is not None:
            choice.asks_ended(_monotonic())

    def here_now(limits: check_line.Limits) -> tuple | None:
        return _local_coordinated(
            found, fix, held=held, keep=keep, ticket=mine[0], output=output, limits=limits,
            line_state=line_state, close=close_all, on_wait=on_local_wait,
            on_taken=on_local_taken, tag=own_tag)

    try:
        if ahead is not None:
            if ahead.places:
                ran = _coordinated_once(
                    dataclasses.replace(found, choice=ahead, lanes=ahead.lanes), fix,
                    held=held, keep=keep, settings=settings, mine=mine, output=output,
                    why=why, say=say, on_taken=on_local_taken,
                    on_wait=lambda _reason, words: ahead.said(HERE, words), tag=own_tag)
                if ran is not None:
                    return ran
            _look_at_gate(held)
            # A full cloud, and a place an earlier check waits for, are waited for in
            # the loop below, with the turn left free. Where the cloud has room and no
            # earlier check waits for it, wait for the turn and send, as before.
            if not cloud.sends or (cloud.has_room() and cloud.is_open(choice, mine[0])):
                cloud.go(choice, mine[0], wait=True, tag=own_tag)
        if one_cycle:
            ran = _coordinated_once(found, fix, held=held, keep=keep, settings=settings,
                                    mine=mine, output=output, why=why, say=say,
                                    on_wait=on_local_wait, on_taken=on_local_taken,
                                    tag=own_tag)
            if ran is not None:
                return ran
            raise Refused([Unmet(
                "; ".join(why) if choice is None else choice.words(),
                f"run it again once those are done: {held.again}, or leave --no-wait out to "
                "wait in line")])
        while True:
            _look_at_gate(held)
            now_own = check_line.keep_place(lock_path, mine[0], own_tag, last[0])
            if now_own is not None and now_own.path != mine[0]:
                say(check_line.lost_words(mine[0]))
                mine[0] = now_own.path
            last[0] = now_own or last[0]
            limits = held.limits()
            for line in figures.note(limits):
                say(line)
            if cloud is not None and choice is not None:
                cloud.is_open(choice, mine[0])
            if (cloud is not None and choice is not None and cloud.stays(choice)
                    and not cloud.has_room()):
                cloud.note_full(mine[0])
            if cloud is not None and cloud.is_next(choice, mine[0]):
                # A machine named ahead of the cloud goes first. A lane there was asked
                # all through the wait; this machine is asked now.
                if choice.before_cloud().here and here_counts():
                    local = here_now(limits)
                    if local is not None:
                        return local
                close_all()
                cloud.go(choice, mine[0], wait=False, tag=own_tag)
            if cloud is not None and choice is not None:
                # Still here: a cloud that had no place for it for its time opens the
                # machines named after it to this poll.
                cloud.note_wait(choice)
            tried_here = here_counts()
            no_machine = choice is not None and not choice.takes(_monotonic())
            if no_machine:
                if cloud is None or not choice.cloud:
                    raise _none_left(found, choice, name=held.name, again=held.again)
                cloud.end_if_over()
            if tried_here:
                local = here_now(limits)
                if local is not None:
                    return local
            asking = lanes_now()
            owned = set(check_line.own_lanes(lock_path, mine[0], tag=own_tag))
            for lane in tuple(polls):
                if lane not in owned or lane not in asking:
                    polls.pop(lane).close()
            now = _monotonic()
            for lane in asking:
                if lane not in owned:
                    if choice is not None and lane in choice.takes(now):
                        choice.said(lane, "an earlier check waits for it")
                    continue
                if lane not in polls and now >= reconnect[lane]:
                    if choice is not None:
                        choice.tried(lane, now + _reach_s(settings, lane))
                    try:
                        request, _here, machine = _lane_request(
                            found, lane, settings=settings, wait=False, poll=True,
                            name=held.name)
                        polls[lane] = sending.PollSession(lane, machine, request, say=say)
                    except sending.LaneError as exc:
                        reconnect[lane] = now + LANE_RECONNECT_S
                        lane_failed(lane, exc)
                        continue
                poll = polls.get(lane)
                if poll is not None and now >= next_try[lane] and poll.answer_by is None:
                    try:
                        poll.ask(now)
                        next_try[lane] = now + LANE_POLL_S
                        if choice is not None and poll.answer_by is not None:
                            choice.if_silent(lane, poll.no_answer)
                            choice.asked(lane, poll.answer_by)
                            choice.tried(lane, poll.answer_by)
                    except sending.LaneError as exc:
                        polls.pop(lane, None)
                        reconnect[lane] = now + LANE_RECONNECT_S
                        lane_failed(lane, exc)
            tick = _monotonic() + check_line.LINE_POLL_S
            placed: tuple[str, sending.PollSession] | None = None
            for lane, poll in sorted(polls.items(),
                                     key=lambda one: found.lanes.index(one[0])):
                try:
                    answer = poll.read(tick)
                except sending.LaneError as exc:
                    polls.pop(lane, None)
                    poll.close()
                    reconnect[lane] = _monotonic() + LANE_RECONNECT_S
                    lane_failed(lane, exc)
                    continue
                if answer is None:
                    continue
                kind, value = answer
                unreached.pop(lane, None)
                if choice is not None:
                    choice.reached(lane)
                if kind == "busy":
                    reason = f"lane {lane} ({poll.lane['host']}) is busy: {value}"
                    if choice is not None:
                        choice.said(lane, reason)
                    tell(lane, reason)
                elif kind == "placed":
                    placed = lane, poll
                    break
            if placed is None:
                if not tried_here and here_counts():
                    local = here_now(limits)
                    if local is not None:
                        return local
                active = frozenset(one.n for one in check_line.tickets(lock_path)
                                   if not one.dead)
                sessions = () if cloud is None else cloud.going()
                state = (check_line._shared_state(lock_path, active, limits.at_once),
                         tuple(sorted((lane, owner["wait"], owner["turn"])
                                      for lane, owner in
                                      check_line.lane_owners(lock_path).items())),
                         tuple(sorted(last_reason.items())),
                         sessions)
                now = _monotonic()
                if previous_state is not None and state != previous_state or (
                        no_machine and cloud.takes_nothing):
                    last_progress = now
                previous_state = state
                if now - last_progress >= check_line.STALL_S:
                    raise _stalled(
                        held, f"check line stalled for {check_line.STALL_S:g} s while "
                        "waiting for this machine or an eligible lane",
                        f"run the check again: {held.again}")
                poll = _polling(held, before_leaving=before_leaving, tag=own_tag)
                if poll is not None:
                    again = poll(mine[0], {lane: unreached[lane] for lane in found.lanes
                                          if lane in unreached})
                    if again is not None:
                        mine[0], last_progress, previous_state = again, _monotonic(), None
                        local_reason[0] = line_state[0] = None
                remaining = tick - _monotonic()
                if remaining > 0:
                    _sleep(remaining)
                continue
            lane, poll = placed
            if cloud is not None and choice is not None and cloud.is_next(choice, mine[0]):
                polls.pop(lane, None)
                poll.close()
                close_all()
                cloud.go(choice, mine[0], wait=False, tag=own_tag)
                continue
            if choice is None or (choice.is_here_before(lane) and here_counts()):
                local = here_now(limits)
                if local is not None:
                    return local
            if held.count is not None and not held.count.rejoin_for_lane(
                    lane, LANE_RECONNECT_S):
                if choice is not None:
                    choice.lost(lane, "it had a place while the queue's command count was "
                                      "full")
                polls.pop(lane, None).close()
                reconnect[lane] = _monotonic() + LANE_RECONNECT_S
                continue
            _now_held(held)
            away = check_line.place_away(lock_path, mine[0], lane, own_tag)
            if away is None:
                polls.pop(lane, None).close()
                _place_gone(held)
                if choice is not None:
                    choice.lost(lane, "it lost its place before the build was sent")
                if held.count is not None:
                    held.count.leave()
                continue
            polls.pop(lane, None)
            close_all()
            if choice is not None:
                say(f"this check runs on {check_places.named(lane)}")
            try:
                output = output or _output_file(found.scratch)
                _far, here = _lane_argv(found, lane, settings=settings)
                try:
                    ran = poll.finish(worktree=found.worktree, output=output,
                                      brought=found.brought)
                except sending.Lost as exc:
                    if choice is not None:
                        return _LostRun(lane, exc.cut, output)
                    raise Refused([Unmet(exc.reason, exc.fix or held.again)]) from None
                except RoundsError as exc:
                    reason = _not_started(lane, exc, choice)
                    _place_gone(held)
                    say(f"{reason}; so another place is tried")
                    mine[0] = _restore_ticket(lock_path, away, lane, again=held.again)
                    _restand_restored(held, lock_path, mine[0], own_tag)
                    if held.count is not None:
                        held.count.leave()
                    continue
            finally:
                poll.close()
                check_line.leave(lock_path, away)
            cap = ({"cap_mib": ran.cap_mib} if ran.cap_mib is not None else {})
            if ran.cap_end is not None:
                cap["cap_end"] = ran.cap_end
            return (ran.exit_code, ran.duration_s, output,
                    _OnLane(lane, ran.host, ran.check_lock, tuple(here)), cap)
    finally:
        close_all()
        let_go()


def _coordinated_once(found: _Look, fix: str, *, held: _Held, keep: ExitStack,
                      settings, mine: list[Path], output: Path | None, why: list[str],
                      say, on_wait: Callable[[tuple, str], None],
                      on_taken: Callable[[check_line.Taken], None],
                      tag: str | None = None) -> tuple | None:
    """One sequential no-wait cycle, this machine first; with `found.choice`, in the order
    of its places. None where no machine starts the run now, each reason added to `why`.
    `mine` holds the check's ticket, replaced where a lane that ran nothing gives it a new
    one; its caller lets it go. Each act on it is made only while it is the wait's own, by
    its tag `tag` (`check_line.own_ticket`)."""
    from . import sending

    lock_path = lock_file(held.env)
    line_state: list[check_line.LineState | None] = [None]
    choice = found.choice

    def here_now(close: Callable[[], None] = lambda: None) -> tuple | None:
        """The run made here, None where it can't start here now or a lane ahead of this
        machine has not had its say."""
        if choice is not None:
            takes = _takes_now(choice)
            if not check_line.rewrite_takes(lock_path, mine[0], takes,
                                            tag=tag) or HERE not in takes:
                return None
        return _local_coordinated(found, fix, held=held, keep=keep, ticket=mine[0],
                                  output=output, limits=held.limits(),
                                  line_state=line_state, close=close, on_wait=on_wait,
                                  on_taken=on_taken, tag=tag)

    def lane_said(lane: str, reason: str) -> None:
        why.append(reason)
        if choice is not None:
            choice.said(lane, reason)

    for lane in found.lanes:
        _look_at_gate(held)
        local = here_now()
        if local is not None:
            return local
        if lane not in check_line.own_lanes(lock_path, mine[0], lanes=[lane], tag=tag):
            lane_said(lane, f"lane {lane} has an earlier eligible check")
            continue
        try:
            request, here, machine = _lane_request(found, lane, settings=settings,
                                                   wait=False, poll=True, name=held.name)
            poll = sending.PollSession(lane, machine, request, say=say)
            poll.ask()
        except sending.LaneError as exc:
            lane_said(lane, exc.reason)
            check_line.release_own_lanes(lock_path, mine[0], tag)
            continue
        if choice is not None:
            choice.if_silent(lane, poll.no_answer)
        try:
            while True:
                _look_at_gate(held)
                tick = _monotonic() + check_line.LINE_POLL_S
                try:
                    answer = poll.read(tick)
                except sending.LaneError as exc:
                    lane_said(lane, exc.reason)
                    break
                if answer is None:
                    local = here_now(poll.close)
                    if local is not None:
                        return local
                    continue
                kind, value = answer
                if kind == "busy":
                    lane_said(lane, f"lane {lane} ({machine['host']}) is busy: {value}")
                    break
                local = here_now(poll.close)
                if local is not None:
                    return local
                _now_held(held)
                away = check_line.place_away(lock_path, mine[0], lane, tag)
                if away is None:
                    poll.close()
                    _place_gone(held)
                    lane_said(lane, f"lane {lane} lost its place before the bundle")
                    break
                if choice is not None:
                    say(f"this check runs on {check_places.named(lane)}")
                try:
                    output = output or _output_file(found.scratch)
                    try:
                        ran = poll.finish(worktree=found.worktree, output=output,
                                          brought=found.brought)
                    except sending.Lost as exc:
                        if choice is not None:
                            return _LostRun(lane, exc.cut, output)
                        raise Refused([Unmet(exc.reason, exc.fix or held.again)]) from None
                    except RoundsError as exc:
                        why.append(_not_started(lane, exc, choice))
                        _place_gone(held)
                        mine[0] = _restore_ticket(lock_path, away, lane, again=held.again)
                        if held.wait:
                            _restand_restored(held, lock_path, mine[0], tag)
                        break
                finally:
                    poll.close()
                    check_line.leave(lock_path, away)
                cap = ({"cap_mib": ran.cap_mib} if ran.cap_mib is not None else {})
                if ran.cap_end is not None:
                    cap["cap_end"] = ran.cap_end
                return (ran.exit_code, ran.duration_s, output,
                        _OnLane(lane, ran.host, ran.check_lock, tuple(here)), cap)
        finally:
            poll.close()
            check_line.release_own_lanes(lock_path, mine[0], tag)
    if choice is not None and choice.here and not (
            found.lanes and choice.is_here_before(found.lanes[-1])):
        _look_at_gate(held)
        local = here_now()
        if local is not None:
            return local
    return None


def _reach_s(settings, lane: str) -> float:
    """How long `lane` may give no answer, in seconds, before it counts as out of reach:
    as long as one ask of it may take."""
    from . import sending

    machine = own.lane(settings, lane)
    return sending.ANSWER_WAIT_S + (
        0.0 if machine is None else float(machine["connect_timeout_s"]))


def _not_started(lane: str, exc: RoundsError, choice: check_places.Choice | None) -> str:
    """Why `lane`, which gave the check a place, ran nothing there, by what the send
    raised: a lane that isn't ready, or with a `choice` any failure before a result. The
    lane is then out for the rest of the command. Any other failure is raised again."""
    from . import sending

    if choice is None and not isinstance(exc, sending.NotReady):
        raise exc
    reason = (exc.reason if isinstance(exc, sending.LaneError)
              else f"lane {lane}: {exc.reason}")
    if choice is not None:
        choice.drop(lane, reason)
    return reason


def _on_lane(found: _Look, lane: str, *, settings, held: _Held, say) -> tuple:
    """Run the check on `lane` (`sending.send`): the lane's words, filled here but for
    `{root}`, which the far side fills; its time limit (the call's, else the project's
    lane table's, else the check's, else `DEFAULT_TIMEOUT_S`); its `memory_mib`
    (`lane_memory_mib`), its preflight and its machine's shared lock; and what the run
    is, which the far side admits it by: its pick, the pick's folder and its test
    workers (`lane_workers`). `held` says whether it waits in that machine's line, and
    names the quiet gate it looks at before it asks and while it waits there, and whose
    ticket it takes once the lane's locks are had. Gives what `_run`
    gives, with an `_OnLane`; or a `_LostRun` where a project that names its check places
    lost the lane mid-run. Raises what `sending.send` raises, and `quiet.Blocked`."""
    from . import sending

    _look_at_gate(held)
    request, here, machine = _lane_request(found, lane, settings=settings, wait=held.wait,
                                           poll=False, name=held.name)
    output = _output_file(found.scratch)
    gate = held.quiet_gate
    try:
        ran = sending.send(lane, machine, request, worktree=found.worktree, output=output,
                           brought=found.brought, say=say,
                           on_poll=None if gate is None else gate.look,
                           on_place=None if gate is None else gate.enter)
    except sending.Lost as exc:
        if not _lists_places(found, settings):
            raise
        return _LostRun(lane, exc.cut, output)
    cap = ({"cap_mib": ran.cap_mib} if ran.cap_mib is not None else {})
    if ran.cap_end is not None:
        cap["cap_end"] = ran.cap_end
    return (ran.exit_code, ran.duration_s, output,
            _OnLane(lane, ran.host, ran.check_lock, tuple(here)), cap)


def _lane_argv(found: _Look, lane: str, *, settings) -> tuple[list[str], list[str]]:
    """The words the check runs on `lane`: filled for the far side, which fills
    `{root}`, and filled here, as the run is recorded."""
    build = found.build
    words = (None if found.full else scoped(settings, build.repo, lane)) or declared(
        settings, build.repo, lane)
    far = fill(words, {key: value for key, value in found.values.items() if key != "root"})
    here = fill(words, found.values)
    if not found.full and queued(settings, build.repo):
        far, here = fill_base(far, found.merge_base), fill_base(here, found.merge_base)
    return far, here


def _lane_request(found: _Look, lane: str, *, settings, wait: bool, poll: bool,
                  name: str) -> tuple[dict, list[str], Mapping]:
    """The request, locally filled argv and machine table for one lane. Raises
    `sending.Unreachable` when the lane's machine can no longer be used (the record
    changed since the lane was chosen)."""
    from . import sending

    build = found.build
    used = own.project_lanes(settings, build.repo)[lane]
    machine = own.lane(settings, lane)
    if machine is None:
        reason, fix = own.lane_absent(settings, lane) or ("it can't be used", "")
        raise sending.Unreachable(lane, f"lane {lane}: {reason}", fix)
    far, here = _lane_argv(found, lane, settings=settings)
    limit = next((one for one in (found.given_timeout_s, used.get("timeout_s"),
                                  found.own_timeout_s) if one is not None),
                 DEFAULT_TIMEOUT_S)
    request = sending.request_of(
        name=name, stage=build.stage, step=CHECK, repo=build.repo, branch=build.branch,
        tip=found.tip, into=build.target, into_head=found.into_head, argv=far,
        timeout_s=limit, memory_mib=lane_memory_mib(settings, build.repo, lane),
        preflight=used.get("preflight") or (), wait=wait,
        shared_lock=machine["shared_lock"], poll=poll, pick=found.pick,
        pick_dir=found.pick_dir, workers=lane_workers(settings, build.repo, lane))
    return request, here, machine


def run_held(taken: check_line.Taken, argv: Sequence[str], *, cwd: Path,
             output: Path | None, timeout_s: float | None, fix: str = "", cap=None,
             env: Mapping[str, str] | None = None,
             signals: _Signals | None = None,
             give_way: Callable[[], object] | None = None,
             say: Callable[[str], None] | None = None) -> tuple[int | None, float]:
    """Run `argv` in `cwd` under the place `taken` already held, its output to `output`
    (this process's own when None, and then the holder record names none):
    its exit code (None when ended at `timeout_s`) and duration, which counts the run
    only. The place's holder record names the output file, working directory and the
    command's first process once it starts, and holds its memory as sampled
    (`check_line.sampling`),
    whose peak is remembered for its repo and step; the command runs with the place's
    tag, with `env`, else the caller's environment as `gitreads.git_env` gives it, and a
    temp folder of its own in `PYTEST_DEBUG_TEMPROOT` (`check_temp.held`), and
    everything it started is ended before this returns, however it ends: SIGINT first,
    then SIGKILL `GRACE_S` later (read at the call). `cap`, when given, is the memory-cap
    plan made before the place was taken. `signals` are held back while the command
    starts, until the record names it (`_run_to_end`). Raises `RoundsError` with `fix`
    when the command can't be started, and with its own fix when no temp folder has a
    place.

    With `give_way`, a picture run's: it is asked at each poll of the line once the
    command has started (`check_line.LINE_POLL_S`), and when it gives a ticket, the one
    the run gives way to, the command is ended as its timeout ends it (`_GiveWay`), and
    once nothing of the run lives (`check_line.run_left`, waited for `GIVE_WAY_END_S`,
    then said by name to `say` and waited for still, the place held) `GaveWay` is raised.
    A command that ended before the stop was sent ends as it ended."""
    check_line.update_holder(taken.path, cwd=str(cwd),
                             **({} if output is None else {"output": str(output)}))
    on_start = functools.partial(check_line.name_first, taken.path)
    watch = None if give_way is None else _GiveWay(give_way, on_start)
    stopped = None
    try:
        with check_line.sampling(taken.path, peak_runs=taken.limits.peak_runs):
            if watch is not None:
                watch.begin()
            result = _run_to_end(argv, cwd=cwd, output=output, timeout_s=timeout_s,
                                 fix=fix, cap=cap, env=env, tag=taken.tag, signals=signals,
                                 on_start=on_start if watch is None else watch.started)
    finally:
        if watch is not None:
            stopped = watch.end()
    if stopped is not None:
        _let_it_end(taken, say)
        raise GaveWay(stopped)
    return result


#: How long a picture run that gave way waits, once its command has returned, for
#: everything of it to end before it says by name what still runs (`run_held`).
GIVE_WAY_END_S = 10.0


class GaveWay(Exception):
    """A picture run's command was ended to give way to `ticket`, and nothing of it
    runs now (`run_held`'s `give_way`)."""

    def __init__(self, ticket: object):
        super().__init__(ticket)
        self.ticket = ticket


class _GiveWay:
    """A picture run's watch over the line while its command runs, in a thread of its
    own: once the command has started (`started`, which also calls `on_start`), it asks
    `ask` at each poll; the first ticket it gives is kept as `stopped`, under the lock
    `end` takes too, so a command that has returned is never stopped, and a stop sent
    always counts. The stop is the timeout's (`proc.run`'s `end_leftovers`): the
    command's first signal, SIGINT, to its process group (on Windows its first process
    ended, the job then ending the rest), whereupon the run's own end ends whatever is
    left; a first process still alive `GRACE_S` later is killed."""

    def __init__(self, ask: Callable[[], object], on_start: Callable[[proc.ProcId], None]):
        import threading

        self.ask = ask
        self.on_start = on_start
        self.first: proc.ProcId | None = None
        self.stopped: object = None
        self._lock = threading.Lock()
        self._done = False
        self._ended = threading.Event()
        self._thread = threading.Thread(target=self._watch, name="give-way", daemon=True)

    def begin(self) -> None:
        self._thread.start()

    def started(self, first: proc.ProcId) -> None:
        self.on_start(first)
        self.first = first

    def _watch(self) -> None:
        while not self._ended.wait(check_line.LINE_POLL_S):
            if self.first is None:
                continue
            try:
                found = self.ask()
            except OSError:
                continue
            if found is None:
                continue
            with self._lock:
                if self._done:
                    return
                self.stopped = found
            _stop_run(self.first, self._ended)
            return

    def end(self) -> object:
        """Say the command has returned, wait for the watch to end, and give the ticket
        it gave way to, None when it gave none."""
        with self._lock:
            self._done = True
        self._ended.set()
        if self._thread.is_alive():
            self._thread.join()
        return self.stopped


def _stop_run(first: proc.ProcId, ended) -> None:
    """End the command whose first process is `first` as its timeout does: SIGINT to its
    process group (Windows: its first process ended), then, where `ended` is not set
    within `GRACE_S`, SIGKILL to the group (Windows: the first process killed)."""
    import signal

    import psutil

    def send(*, kill: bool) -> None:
        if not proc.alive(first):
            return
        try:
            if _WINDOWS_HOST:
                one = psutil.Process(first.pid)
                one.kill() if kill else one.terminate()
            else:
                os.killpg(first.pid, signal.SIGKILL if kill else signal.SIGINT)
        except (OSError, psutil.Error):
            pass

    send(kill=False)
    if not ended.wait(GRACE_S):
        send(kill=True)


_WINDOWS_HOST = os.name == "nt"


def _let_it_end(taken: check_line.Taken, say: Callable[[str], None] | None) -> None:
    """Wait until nothing of the run whose place is `taken` lives (`check_line.run_left`),
    saying once by name what still runs after `GIVE_WAY_END_S`; the place is held until
    then, so no check starts beside what is left of it."""
    record = check_line.read_holder(taken.path) or {}
    started = _monotonic()
    said = False
    while True:
        left = check_line.run_left(record)
        if not left:
            return
        if not said and _monotonic() - started >= GIVE_WAY_END_S:
            said = True
            if say is not None:
                say(f"the picture run gave way, but {', '.join(left)} still runs "
                    f"{GIVE_WAY_END_S:g} s after its end; its place is kept until it ends")
        _sleep(check_line.LINE_POLL_S)


def _run_to_end(argv: Sequence[str], *, cwd: Path, output: Path | None,
                timeout_s: float | None, fix: str, cap=None,
                env: Mapping[str, str] | None = None, tag: str | None = None,
                on_start: Callable[[proc.ProcId], None] | None = None,
                signals: _Signals | None = None) -> tuple[int | None, float]:
    """The run itself, as `run_held` describes it, its temp folder of its own included
    (`check_temp.held`), with no place of its own: without a `tag`, only what stayed in
    the command's process group is ended with it.

    With `signals`, one that comes while the command starts is raised once `on_start` has
    returned, where `moxi.proc.run` ends the command on it, so none leaves the command
    running with its record not written or removed; a command that never started raises it
    here. The temp folder is made before they are held back, and goes when a signal ends
    the run."""
    signals = signals or _Signals()

    def started_now(first: proc.ProcId) -> None:
        if on_start is not None:
            on_start(first)
        signals.let_go()

    try:
        with check_temp.held(gitreads.git_env() if env is None else env,
                             about={"argv": list(argv), "cwd": str(cwd),
                                    "output": None if output is None else str(output)}
                             ) as temp:
            started = time.monotonic()
            code: int | None = None
            signals.hold_back()
            try:
                code = proc.run(list(argv), timeout_s=timeout_s, env=temp.env, cwd=cwd,
                                output=output, capture=False, first_signal="SIGINT",
                                grace_s=GRACE_S, tag=tag, on_start=started_now,
                                end_leftovers=True, cap=cap).returncode
            except subprocess.TimeoutExpired:
                pass
            finally:
                signals.let_go()
            duration_s = round(time.monotonic() - started, 3)
            temp.ended(code)
    except OSError as exc:
        raise RoundsError(f"the command {shlex.join(argv)} could not be started in "
                          f"{cwd}: {exc}", fix) from None
    return code, duration_s


class _Signalled(BaseException):
    """A signal asked this process to end: its number `signum`."""

    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


class _Signals:
    """The signals that end a block (`_signals_raised`): the first raises `_Signalled`, at
    once or, held back (`hold_back`), when it is let go (`let_go`); a later one does
    nothing."""

    def __init__(self):
        self._held = self._raised = False
        self._came: int | None = None

    def on_signal(self, signum: int, _frame) -> None:
        if self._came is None:
            self._came = signum
            if not self._held:
                self._raise()

    def hold_back(self) -> None:
        self._held = True

    def let_go(self) -> None:
        self._held = False
        if self._came is not None and not self._raised:
            self._raise()

    def _raise(self) -> None:
        self._raised = True
        raise _Signalled(self._came)


@contextmanager
def _signals_raised() -> Iterator[_Signals]:
    """While the block runs, the first SIGTERM, SIGINT or SIGHUP raises `_Signalled` in it
    and a later one does nothing, so what the block ends and removes on its way out is
    not cut short. The block gets the `_Signals`, to hold one back. A signal this process ignores (`nohup`'s SIGHUP) stays ignored, and a
    thread other than the main one, which can set no handler, changes nothing."""
    import signal
    import threading

    signals = _Signals()
    before = {}
    try:
        if threading.current_thread() is threading.main_thread():
            for name in ("SIGTERM", "SIGINT", "SIGHUP"):
                signum = getattr(signal, name, None)
                if signum is not None and signal.getsignal(signum) is not signal.SIG_IGN:
                    before[signum] = signal.signal(signum, signals.on_signal)
        yield signals
    finally:
        for signum, handler in before.items():
            signal.signal(signum, signal.SIG_DFL if handler is None else handler)


def hold(repo: str, name: str, argv: Sequence[str], *, workers: int = 1,
         wait_s: float | None = None, settings=None,
         say: Callable[[str], None] | None = None) -> int:
    """Run `argv` in the current folder in one place of the machine's check line
    (`moxi rounds line --hold`), its input closed and its output this process's own, and
    give the exit code to end with: the command's, 128 plus the signal's number where a
    signal ended it, or 128 plus the number of the SIGTERM, SIGINT or SIGHUP that ended
    this process's wait or run. A signal that comes while the command starts ends it once
    the holder record names it, so the command never runs uncounted; Windows sends no
    SIGTERM, a Ctrl+C is held back the same way, and a hold ended outright there takes the
    command with it, both in one job. It names no round and is recorded in none.

    The ticket and the holder record carry step `hold`, the `repo` and the `name`, under
    which its peaks are kept (`check_line.peaks_key`), `workers`, and the memory a run
    beside others must declare (`declared_mib`). The run is bounded by the repo's check's
    `timeout_s` (else `DEFAULT_TIMEOUT_S`), and everything it started is ended with it
    (`run_held`). A caller that is in a place of the line already
    (`check_line.inside`) runs the command at once, under the same bound and signals,
    with no ticket and no record: the place it is in counts it.

    Raises `Refused` when no place was given within `wait_s` seconds, or none in a line
    that stands still (`check_line.STALL_S`), having run nothing; and `RoundsError` when
    the command ran past its bound or could not be started."""
    settings = own.load() if settings is None else settings
    table = own.build_setting(settings, repo, "check")
    table = table if isinstance(table, Mapping) else {}
    timeout_s = _limit(None, table.get("timeout_s"))
    path = lock_file()
    run = {"cwd": Path.cwd(), "output": None, "timeout_s": timeout_s,
           "fix": "give a command that can be run here after --"}
    tag = check_line.new_tag()
    with _signals_raised() as signals:
        run["signals"] = signals
        try:
            if check_line.inside(path):
                code, _duration_s = _run_to_end(argv, **run)
            else:
                fields = {**check_line.me(), "step": check_line.HOLD_STEP, "repo": repo,
                          "name": name}
                with check_line.slot(path, fields, memory_mib=declared_mib(settings, table),
                                     workers=workers, root=run["cwd"], limit_s=wait_s,
                                     limits=LockLimits(settings), say=say, tag=tag) as taken:
                    code, _duration_s = run_held(taken, argv, **run)
        except check_line.NotFree as exc:
            raise Refused([Unmet(exc.words, "run it again once those are done, or leave "
                                            "--wait-s out to wait in line")]) from None
        except _Signalled as exc:
            # One that came as the ticket was written found no wait yet to remove it.
            for one in check_line.tickets(path):
                if one.fields.get("run_tag") == tag:
                    check_line.leave(path, one.path, one.fields.get(check_line.TICKET_TAG))
            return 128 + exc.signum
    if code is None:
        raise RoundsError(f"{shlex.join(argv)} ran past its limit of {timeout_s:g} s and "
                          "was ended", f"raise timeout_s in {repo}'s check table, or run "
                                       "less in one command")
    return code if code >= 0 else 128 - code


# -- by CI -------------------------------------------------------------------------------

@dataclass(frozen=True)
class _ByCi:
    """What the act of a check by CI did: the `pushed` remote, the `local` run as
    `_run` gives it (None when none ran), the `reading`, or the read that `failed`, and
    the branch name of CI's own `ref` the tip went to (None for a push to the build's
    own branch name, or none), whether the remote's branch was `already` at the
    tip, so nothing was pushed, and the `runs` each workflow was read by (a queue
    project's check by CI only)."""

    pushed: str | None
    local: tuple | None
    reading: object = None
    failed: object = None
    ref: str | None = None
    already: bool = False
    runs: tuple = ()


@dataclass(frozen=True)
class CiChecked:
    """A check by CI as `check` recorded it: the round's `name`, the `stage`, the
    `commit` (the tip), the remote it `pushed` to, the `local` run recorded now (None
    when none ran: `local_passed` then says whether one passed at the tip before, or
    the repo has none), the `ci.read` event (`reading`, None when the read failed), the
    `read_failed` line, the after-append callbacks that `failed`, the branch name of
    CI's own `ref` the tip was pushed to (None where the setting names no `ref`),
    whether that branch was `already` at the tip, so nothing was pushed, and, for a
    queue project's check by CI whose run had finished, the `check.ran` it wrote by CI
    (`ran`, else None); `is_build` for a queue project's check by CI, which runs
    nothing here."""

    name: str
    stage: str
    commit: str
    pushed: str | None
    local: dict | None
    local_passed: bool
    reading: dict | None
    read_failed: str | None
    failed: tuple = ()
    ref: str | None = None
    already: bool = False
    ran: dict | None = None
    is_build: bool = False

    @property
    def passed(self) -> bool:
        """Whether CI reads green at the tip and the local part passed there."""
        from . import ci

        local_ok = (self.local_passed if self.local is None
                    else self.local.get("exit_code") == 0)
        return (local_ok and self.reading is not None
                and self.reading.get("reading") == ci.GREEN)


#: The way on for a push of rounds' own that ran past its time limit.
BY_HAND = "push it once by hand, which has no time limit"


def _pasted(word: str) -> str:
    """`word` as one word of a command a person pastes on this system: by repo's
    `quote_arg` where the optional repo link loads, else in double quotes on Windows
    (`subprocess.list2cmdline`) and by `shlex.quote` elsewhere."""
    from moxi import modules

    found = modules.load("repo", interface=1)
    quote = getattr(found.api, "quote_arg", None) if found.ok else None
    if quote is not None:
        return str(quote(word))
    if os.name == "nt":
        return subprocess.list2cmdline([word])
    return shlex.quote(word)


def by_hand(repo_dir: Path | str, argv: Sequence[str], *, env_names: Sequence[str] = (),
            env_from: str = "") -> str:
    """The words that send a push which ran past its time limit once by hand: `argv`
    (`git push ...`) as one command for this system, run in the repo at `repo_dir` by
    `git -C`, each word quoted to be pasted as it stands. `env_names` are variables the
    push had set, as the setting `env_from` gives them, named without their values."""
    words = [argv[0], "-C", os.fspath(repo_dir), *argv[1:]]
    command = " ".join(_pasted(str(word)) for word in words)
    named = ""
    if env_names:
        listed = sorted(env_names)
        named = (f", with {', '.join(listed[:-1])} and {listed[-1]} set as {env_from} gives "
                 "them" if len(listed) > 1 else f", with {listed[0]} set as {env_from} gives it")
    return f"{BY_HAND}{named}: {command}"


def repo_line_first(said: str) -> str:
    """A refused push's words with the first line a git hook piece wrote (`repo: ...`)
    moved to the front, so a shortened quote keeps the refusal rather than a line of
    progress; as they are when no line starts so."""
    lines = said.splitlines()
    at = next((n for n, line in enumerate(lines) if line.strip().startswith("repo:")), None)
    if at is None:
        return said
    return "\n".join([lines[at], *lines[:at], *lines[at + 1:]])


def refusal_line(said: object) -> str | None:
    """The one line that quotes a refused push: its first `repo:` line, else its first
    line that isn't blank; None when it has none."""
    text = repo_line_first(str(said or ""))
    return next((line.strip() for line in text.splitlines() if line.strip()), None)


def _at_tip(found: _Look, remote: str, name: str) -> bool:
    """Whether the remote's branch `name` is already at the tip at every URL `git push`
    sends to: each push URL `git remote get-url --push --all` lists is read with
    `git ls-remote`, under the push time limit. A read that fails, a remote with no
    URL listed, or a URL that lists no branch of exactly that name reads as not at the
    tip, so the push goes ahead and says what is wrong."""
    answer = gitreads.remote(found.worktree, "remote", "get-url", "--push", "--all", remote,
                             timeout_s=PUSH_TIMEOUT_S)
    urls = [url for url in answer.text.splitlines() if url.strip()] if answer.ok else []
    return bool(urls) and all(_url_at_tip(found, url, name) for url in urls)


def _url_at_tip(found: _Look, url: str, name: str) -> bool:
    answer = gitreads.remote(found.worktree, "ls-remote", "--heads", url,
                             f"refs/heads/{name}", timeout_s=PUSH_TIMEOUT_S)
    if not answer.ok:
        return False
    for line in answer.shown.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == f"refs/heads/{name}":
            return parts[0] == found.tip
    return False


def _push(found: _Look, *, again: str) -> tuple[str | None, bool]:
    """Push the tip to the remote the setting names: where it names a `ref`, forced to
    the branch name the template gives the build's branch; else as a plain push to the
    build's own branch name. Returns that `ref` name (None for the build's own branch
    name), and whether the remote's branch was already at the tip at each of its push
    URLs: then nothing is pushed, since git would run the pre-push hook with no ref to
    push, which a guard may refuse. The name `full_ref` gives is never pushed here.
    The push runs through the repo's hooks. Raises `Refused` with git's message, and
    the hooks', when the push is refused, and the `OSError` behind a git that could not
    start."""
    from . import ci

    remote, branch, template = found.ci.remote, found.build.branch, found.ci.ref
    ref = None if template is None else ci.ref_for(template, branch)
    if _at_tip(found, remote, branch if ref is None else ref):
        return ref, True
    argv = (["git", "push", remote, f"+{found.tip}:refs/heads/{ref}"] if ref is not None
            else ["git", "push", remote, f"{found.tip}:refs/heads/{branch}"])
    answer = gitreads.entered(found.worktree, gitreads.remote(
        found.worktree, *argv[1:], timeout_s=PUSH_TIMEOUT_S))
    if answer.state == core_git.TIMED_OUT:
        raise Refused([Unmet(f"{shlex.join(argv)} ran past {PUSH_TIMEOUT_S:g} s, so CI "
                             "was not read and nothing is recorded",
                             f"{by_hand(found.worktree, argv)}; then {again}")])
    if answer.state == core_git.NOT_RUN:
        raise answer.error
    if answer.ok:
        return ref, False
    said = answer.err.decode(errors="replace").strip()
    said = f"{shlex.join(argv)} was refused, so nothing is recorded: " + (
        said or f"exit {answer.code}")
    if ref is None:
        # git's words are shown, not read: the way on names both cases.
        raise Refused([Unmet(
            said, f"fix what git says, then {again}; where the branch was rebased and the "
            "push is not a fast-forward, push it yourself with --force-with-lease first")])
    raise Refused([Unmet(said, (
        f"where a guard's hit is in a commit of {branch}'s own, fix it there (reword or "
        f"rewrite your own commits), then {again}; where it is in a commit you did not "
        "make, or looks false, stop and give this text to your lead. Never push with "
        "--no-verify, set a push word, or push to another remote or ref"))])


def _by_ci(found: _Look, *, again: str, held: _Held) -> _ByCi:
    """Push the tip, run the local part where it is due, and read CI. The quiet gate is
    looked at before the push, and its ticket stands from the local part's place, or from
    before the read where no local part runs, until the check's caller gives it back."""
    from . import ci

    pushed = ref = None
    already = False
    _look_at_gate(held)
    if found.ci.remote:
        ref, already = _push(found, again=again)
        pushed = found.ci.remote
    local = None
    if found.local_due:
        local = _run(found, found.local_argv, found.timeout_s,
                     f"fix ci.local in the settings, then {again}", held=held,
                     memory_mib=found.ci.local_memory_mib,
                     workers=found.ci.local_workers, alone=found.ci.local_alone)
        if local[0] != 0:
            # A failed local run stops the check there: CI is not read.
            return _ByCi(pushed, local, ref=ref, already=already)
    elif held.quiet_gate is not None:
        # No place was taken here, and what CI says is recorded as a run is.
        held.quiet_gate.enter()
    runs: tuple = ()
    try:
        if found.is_build:
            reading, runs = ci.read_runs(found.ci, values=found.values,
                                         cwd=found.worktree, is_build=True)
        else:
            reading = ci.read(found.ci, values=found.values, cwd=found.worktree)
    except ci.ReadFailed as exc:
        return _ByCi(pushed, local, failed=exc, ref=ref, already=already)
    return _ByCi(pushed, local, reading=reading, ref=ref, already=already, runs=runs)


def _read_failed(name: str, stage: str, error) -> Unmet:
    return Unmet(f"CI could not be read: {shlex.join(error.command)} {error.why}",
                 "fix the command (install gh, or gh auth login), or run the full "
                 f"check, which meets the gate without CI: moxi rounds check {name} "
                 f"{stage} --full")


def _ci_entries(before: _Look, result: _ByCi, *, stage: str, name: str,
                gate: Mapping | None = None) -> list:
    from . import ci

    gate = dict(gate or {})
    entries = []
    # Each record of the check names CI's own ref it pushed, so the build's end knows
    # what to remove whatever the setting says by then.
    pushed = ({} if result.ref is None
              else {"pushed": {"remote": result.pushed, "ref": result.ref}})
    if result.local is not None:
        code, duration_s, output, taken, cap = result.local
        entries.append(write.Entry(RAN, {
            "stage": stage, "step": ci.LOCAL, "place": HERE, "commit": before.tip,
            "merge_base": before.merge_base, "argv": recorded_argv(before.local_argv),
            "exit_code": code, "duration_s": duration_s,
            "output": places.contract_home(output), **lock_fields(taken), **cap,
            **pushed, **_first_at(before), **gate}))
    if result.reading is not None:
        found = result.reading
        jobs = {} if not found.jobs_argvs else {
            "jobs_argvs": [recorded_argv(one) for one in found.jobs_argvs]}
        run = ({} if not before.is_build else
               {"run": [one.get("databaseId") for one in result.runs]})
        entries.append(write.Entry(ci.READ, {
            "stage": stage, "commit": before.tip, "merge_base": before.merge_base,
            "status_argv": recorded_argv(found.status_argv),
            "ids_argv": recorded_argv(found.ids_argv),
            **jobs, "workflows": [dict(one) for one in found.workflows],
            "reading": found.whole, **run, **pushed, **gate}))
        if before.is_build and found.whole in (ci.GREEN, ci.RED):
            # A finished run is the build's check: green exits 0, red 1. A pending or
            # absent one is only read.
            entries.append(write.Entry(RAN, {
                "stage": stage, "step": CHECK, "by": BY_CI, "place": BY_CI,
                "commit": before.tip,
                "merge_base": before.merge_base,
                "workflows": [dict(one) for one in found.workflows], **run,
                "exit_code": 0 if found.whole == ci.GREEN else 1, **pushed,
                **_first_at(before)}))
    if not entries and result.failed is not None:
        raise Refused([_read_failed(name, stage, result.failed)])
    return entries


def _first_at(before: _Look) -> dict:
    """A run's `first_commit_at` field, where git gave it."""
    return ({} if before.first_commit_at is None
            else {"first_commit_at": before.first_commit_at})


def _ci_checked(before: _Look, written, *, name: str, stage: str) -> CiChecked:
    from . import ci

    local = next((one for one in written.events
                  if one["type"] == RAN and one.get("step") == ci.LOCAL), None)
    ran = next((one for one in written.events
                if one["type"] == RAN and one.get("by") == BY_CI), None)
    reading = next((one for one in written.events if one["type"] == ci.READ), None)
    result = written.result
    failed = (None if result.failed is None
              else _read_failed(name, stage, result.failed).reason)
    return CiChecked(name=name, stage=stage, commit=before.tip, pushed=result.pushed,
                     local=local, local_passed=not before.local_due, reading=reading,
                     read_failed=failed, failed=written.failed, ref=result.ref,
                     already=result.already, ran=ran, is_build=before.is_build)


def _step_name(name: str, stage: str, step: str | None) -> None:
    """Refuse a `step` that names no step of the user's own: a name that is not text, a
    name with a dot, and the repo's check, which is run with no step named."""
    plain = f"moxi rounds check {name} {stage}"
    if step is None:
        return
    if not isinstance(step, str) or not step.strip():
        raise BadArgument("--step names no step",
                          "name a command step of the round's flow, or leave --step out")
    if "." in step:
        raise BadArgument(
            f"{step} has a dot, and no step of your own has one: such a name is rounds' "
            "own record of a run", f"name a command step of the round's flow: {plain} "
            "--step NAME")
    if step == CHECK:
        raise BadArgument(f"{CHECK} is the repo's declared check, and is run with no "
                          "--step", plain)


def _moved(before: _Look, *, name: str, stage: str, again: str,
           changes: bool = True) -> list[Unmet]:
    """What changed in the worktree while the run ran, read again now: the tip, or
    anything uncommitted, which `changes` false leaves out. Empty when neither did."""
    try:
        now = read_tip(before.worktree, before.build.branch)
    except GitError as exc:
        return [Unmet(f"the worktree {before.worktree} can't be read after the run, so "
                      f"nothing is recorded: {exc.reason}", again)]
    unmet = []
    if now.tip != before.tip:
        unmet.append(Unmet(
            f"the tip of {before.build.branch} moved from {before.tip[:12]} to "
            f"{(now.tip or 'nothing')[:12]} while the check ran, so nothing is recorded: "
            "the commit that ran is not known", again))
    if changes and not now.clean:
        unmet.append(Unmet(
            f"the worktree {before.worktree} changed while the check ran, so nothing is "
            "recorded: what ran is not the commit", f"commit or put away the changes, "
            f"then {again}"))
    return unmet


def _output_file(scratch: Path) -> Path:
    """The run's output file in the scratch folder: `check-<n>.log`, `n` one above the
    highest of the files there. The run's start creates it."""
    taken = [int(match.group(1)) for one in scratch.iterdir()
             if (match := _OUTPUT_NAME.fullmatch(one.name))]
    return scratch / OUTPUT.format(n=max(taken, default=0) + 1)


def _command(state: states.State, build: builds.Build, step: str | None, *, name: str,
             settings, full: bool = False) -> tuple[list[str] | None, float | None,
                                                    Unmet | None]:
    """The words of the command a run of `step` (the repo's check when None) runs,
    placeholders as written, and its own time limit; or why there is none. With `full`,
    the repo's check is its `check.command` in a queue project too, not its scoped
    one."""
    if step is None:
        words = (None if full else scoped(settings, build.repo)) or declared(
            settings, build.repo)
        if words is None:
            return None, None, Unmet(
                f"{build.repo} declares no check, so a build in it has no check step",
                f'set check = {{ command = "...", timeout_s = N }} in '
                f"[projects.{build.repo}] of {paths.LAYOUT.config_file()}")
        return words, own.build_setting(settings, build.repo, "check").get("timeout_s"), None
    entry = stage_entry(state, step, build.stage)
    if entry is None:
        commands = [str(one.get("step")) for one in state.steps if flows.is_user_step(one)
                    and one.get("does") == flows.COMMAND]
        listed = ", ".join(commands) if commands else "none"
        return None, None, Unmet(
            f"the flow {state.flow} of {name} has no step {step} that runs a command (its "
            f"command steps: {listed})", f"moxi rounds show {name}")
    # The step's words are read from the round's record, so `~` and a `~/`-led one name
    # the home folder and a path under it.
    return ([places.expand_home(word) for word in entry["argv"]], entry.get("timeout_s"),
            None)


def _look(view, *, name: str, stage: str, step: str | None, settings, again: str,
          timeout_s: float | None, by_ci_run: bool, full: bool = False,
          findings_wait: bool = True, early: bool = False) -> _Look:
    """Read the build of `stage` as a run of its check (or of `step`) needs it, with what
    stands in the way (`unmet`); without `findings_wait`, less the findings that wait on
    the lead, which hold a check and no pre-check part. An `early` run reads the
    pre-check gate even for a build checked elsewhere."""
    found = _Look(unmet=[])
    state = view.state
    show = f"moxi rounds show {name}"
    build = builds.current(state, stage)
    if build is None or build.ended is not None or state.status != states.OPEN:
        how = ("was never commissioned" if build is None
               else f"has no open build: its last one is {build.ended}"
               if build.ended is not None else "is in a round that has ended")
        found.unmet.append(Unmet(f"{stage} of {name} {how}, so there is nothing to check",
                                 show))
        return found
    found.build = build
    if findings_wait:
        found.unmet.extend(finding_waits(state, build, name=name))
    if found.unmet:
        return found
    words, own_timeout_s, missing = _command(state, build, step, name=name,
                                             settings=settings, full=full)
    if missing is not None:
        found.unmet.append(missing)
        return found
    commissioned = commission_of(state, build)
    worktree = Path(places.expand_home(commissioned.get("worktree") or ""))
    scratch = Path(places.expand_home(commissioned.get("scratch") or ""))
    host = commissioned.get("host")
    if not places.made_here(commissioned, unrecorded_is_here=True):
        found.unmet.append(Unmet(
            f"the worktree of {stage} was made on {host}, and the check runs in it there",
            f"run moxi rounds check on {host}"))
        return found
    if not commissioned.get("worktree") or not kept_rows.is_dir(worktree):
        found.unmet.append(Unmet(f"the worktree {worktree} of {stage} is not there",
                                 show))
        return found
    from . import commissioning

    found.scratch_line = commissioning._restore_scratch(
        commissioned, scratch, name=name, stage=stage, repo=build.repo,
        branch=build.branch, again=again)
    if not commissioned.get("scratch") or not kept_rows.is_dir(scratch):
        found.unmet.append(Unmet(
            f"the scratch folder {scratch} of {stage}, where a run's output goes, is "
            "not there", show))
    found.worktree, found.scratch = worktree, scratch
    try:
        _key, root = folders.root(build.repo)
    except RoundsError as exc:
        found.unmet.append(Unmet(exc.reason, exc.fix or "moxi projects list"))
        return found
    try:
        found.unmet += _read_git(found, Git(root), worktree, build, commissioned,
                                 name=name, stage=stage,
                                 settings=settings)
    except GitError as exc:
        found.unmet.append(Unmet(exc.reason, exc.fix or again))
        return found
    if found.tip is not None:
        found.values = values(name, build, root=root, tip=found.tip)
        found.argv = fill(words, found.values)
    found.timeout_s = _limit(timeout_s, own_timeout_s)
    found.given_timeout_s, found.own_timeout_s, found.full = timeout_s, own_timeout_s, full
    found.brought = commissioned.get("brought")
    checked_by_ci = step is None and by_ci(settings, build.repo)
    if step is None:
        table = own.build_setting(settings, build.repo, "check")
        found.memory_mib, found.workers = own.memory_mib(table), own.workers(table)
        found.alone = own.alone(table)
        found.declared = as_written(settings, build.repo, full=full)
        if early or not checked_elsewhere(settings, build.repo):
            _gate_look(found, state, settings, root=root, name=name, stage=stage)
        if not (checked_by_ci and by_ci_run):
            _passing_look(found, state, settings, root=root)
    if checked_by_ci and by_ci_run:
        _by_ci_look(found, state, settings, timeout_s=timeout_s, name=name, is_build=True)
        return found
    if step is None and queued(settings, build.repo):
        _queue_look(found, full=full, name=name, stage=stage)
        return found
    if by_ci_run:
        _by_ci_look(found, state, settings, timeout_s=timeout_s, name=name)
    return found


def look_build(view, *, name: str, stage: str, settings, again: str) -> _Look:
    """What a run of the repo's check reads of the build under the round's lock (the
    run's step 1), with no pre-check gate for a build checked elsewhere
    (`checked_elsewhere`): its `unmet`, `build`, `worktree`, `tip` and `merge_base`
    among the rest. A check in the cloud reads the build with it."""
    return _look(view, name=name, stage=stage, step=None, settings=settings, again=again,
                 timeout_s=None, by_ci_run=False)


def moved_since(before: _Look, *, name: str, stage: str, again: str,
                changes: bool = True) -> list[Unmet]:
    """What changed in the build's worktree since `before` was read (`look_build`): the
    tip, or anything uncommitted, which `changes` false leaves out, as for the record of
    a cloud request that was sent (`unmet_but_changes`); empty when neither did."""
    return _moved(before, name=name, stage=stage, again=again, changes=changes)


def unmet_but_changes(found: _Look) -> list[Unmet]:
    """What `look_build` found unmet, less the worktree's changes not committed
    (`found.uncommitted`): what still refuses the wait for the result of a cloud request
    that was sent, or may have been, its read and its record. The cloud checks a commit,
    so the worktree's files have no part in that result."""
    return [one for one in found.unmet if one is not found.uncommitted]


def first_at(before: _Look) -> dict:
    """A record's `first_commit_at` field for the build read in `before`, where git gave
    it."""
    return _first_at(before)


def _queue_look(found: _Look, *, full: bool, name: str, stage: str) -> None:
    """A queue project's check: `{base}` filled in with the merge-base read at the
    tip; refused where the merge-base is not one commit. With `full` the run is the
    repo's `check.command`, which has no `{base}`: nothing is filled or refused."""
    build = found.build
    if full or found.argv is None:
        return
    if found.merge_base is None:
        found.unmet.append(Unmet(
            f"the merge-base of {stage}'s tip and {build.target} is not one commit, and "
            "the scoped check runs against it",
            f"merge {build.target} into the branch, then moxi rounds check {name} {stage}"))
        return
    found.argv = fill_base(found.argv, found.merge_base)


def run_pick(found: _Look, *, settings
             ) -> tuple[list[str] | None, str | None, str | None]:
    """Run the package pick of the build read in `found` (`check.pick`) in its worktree:
    the packages it printed, the template of a package's folder, and why it failed. All
    None where no pick goes with the run: a project that declares none, `--full`, a check
    by CI, and a project with no queue."""
    from . import ci

    build = found.build
    if (build is None or found.full or found.ci is not None
            or not queued(settings, build.repo)):
        return None, None, None
    check = own.build_setting(settings, build.repo, "check")
    table = check.get("pick") if isinstance(check, Mapping) else None
    words, timeout_s = ci.packages_command(table)
    if words is None or timeout_s is None:
        return None, None, None
    packages, why = ci.run_packages(words, timeout_s, cwd=found.worktree,
                                    base=found.merge_base)
    if why is not None:
        return None, None, why
    return packages, table.get(own.PICK_DIR_KEY, "{name}"), None


def _read_pick(found: _Look, *, settings, say
               ) -> tuple[list[str] | None, str | None, str | None]:
    """Run a scoped check's optional package pick before it takes a ticket, giving what
    `run_pick` gives. A failed pick is said once and leaves the run with no pick; it never
    refuses the check."""
    packages, pick_dir, why = run_pick(found, settings=settings)
    if why is not None:
        if say is not None:
            say(f"the pick could not be read ({why}); this check's need is its repo's "
                "figure")
    return packages, pick_dir, why


def _lane_fields(taken: _OnLane, settings, before: _Look) -> dict:
    """What a run on a lane's record says of where it ran (`_OnLane.fields`), with the
    test workers the lane's table, else the check's, declares (`lane_workers`)."""
    workers = lane_workers(settings, before.build.repo, taken.lane)
    return {**taken.fields(), **({} if workers is None else {"workers": workers})}


def _pick_fields(found: _Look) -> dict:
    """The successful pick fields a ticket, holder and run record carry."""
    if found.pick is None or found.pick_dir is None:
        return {}
    return {"pick": list(found.pick), "pick_folder": found.pick_dir}


def _limit(given_s: float | None, own_s: float | None) -> float:
    """A run's time limit: the one the call gives, else the command's own, else
    `DEFAULT_TIMEOUT_S`."""
    for one in (given_s, own_s):
        if one is not None:
            return one
    return DEFAULT_TIMEOUT_S


def _by_ci_look(found: _Look, state: states.State, settings, *,
                timeout_s: float | None, name: str, is_build: bool = False) -> None:
    """Fill in what a check by CI needs, where the build's repo declares `ci`: the
    setting, the local argv, and whether the local part is to run at the tip. A build
    on its repo's target is refused where the setting names a `ref`. With `is_build`, a
    queue project's check by CI: it reads `ci.build_workflows`, runs no local part, and
    refuses a branch whose CI ref another workflow runs on as well (`_held_branch`)."""
    from . import ci

    declared_ci = ci.declared(settings, found.build.repo)
    if declared_ci is None:
        return
    found.ci, found.is_build = declared_ci, is_build
    build = found.build
    if is_build:
        held = _held_branch(build.branch)
        if held is not None:
            found.unmet.append(Unmet(
                f"{build.branch} can't be checked by CI: {held}, so "
                f"{ci.ref_for(declared_ci.ref, build.branch)} falls to another workflow "
                "than a build's check",
                f"commission the stage on a branch of another name, or check it here: "
                f"moxi rounds check {name} {build.stage} --full"))
            return
    targets = {build.target, own.build_setting(settings, build.repo, "into")}
    if declared_ci.ref is not None and declared_ci.remote and build.branch in targets:
        # The ref the template gives the target is the lead's, pushed by hand before
        # the target goes public, so no build pushes it.
        found.unmet.append(Unmet(
            f"{build.branch} is the target of {build.repo}, and "
            f"{ci.ref_for(declared_ci.ref, build.branch)} is the lead's to push, so a "
            "check by CI pushes nothing for it",
            f"check it by the full check: moxi rounds check {name} {build.stage} --full"))
    found.timeout_s = _limit(timeout_s, declared_ci.local_timeout_s)
    if is_build or declared_ci.local is None or found.values is None:
        return
    found.local_argv = fill(declared_ci.local, found.values)
    found.local_due = not passes(state, found.build.stage, ci.LOCAL, tip=found.tip,
                                 argv=found.local_argv)


def _held_branch(branch: str) -> str | None:
    """Why a check by CI refuses the branch `branch` whatever the project's target is,
    in words: it is named `main`, or starts as a queue candidate's branch does; None
    for any other."""
    from . import queue_file

    if branch == MAIN:
        return f"it is named {MAIN}"
    if branch.startswith(queue_file.BRANCH_PREFIX):
        return f"it starts {queue_file.BRANCH_PREFIX}, as a queue candidate's branch does"
    return None


def _read_git(found: _Look, git: Git, worktree: Path, build: builds.Build,
              commissioned: Mapping, *, name: str, stage: str, settings) -> list[Unmet]:
    unmet = []
    here = Git(worktree)
    checked = here.checked_out()
    if checked != build.branch:
        unmet.append(Unmet(
            f"the worktree {worktree} has {checked or 'a detached head'} checked out, not "
            f"{build.branch}, the branch of {stage}",
            f"git -C {shlex.quote(str(worktree))} switch {shlex.quote(build.branch)}"))
    if here.has_changes():
        found.uncommitted = Unmet(
            f"the worktree {worktree} holds changes not committed, and a check runs on a "
            "commit", "commit them, or put them away, then run the check again")
        unmet.append(found.uncommitted)
    tip = git.branch(build.branch)
    if tip is None:
        unmet.append(Unmet(f"the branch {build.branch} of {stage} is not in "
                           f"{build.repo}", f"moxi rounds show {name}"))
        return unmet
    read = open_builds.of_round(name, [build.repo], settings=settings).get(stage)
    if read is None or read.problem is not None or read.status is None:
        why = ("its state can't be read" if read is None or read.problem is None
               else read.problem.reason)
        unmet.append(Unmet(f"whether {stage} has work is not known: {why}",
                           f"moxi rounds show {name}"))
    elif read.status.state not in WITH_WORK:
        unmet.append(Unmet(
            f"{stage} has no work to check: it reads {read.status.state} "
            f"({read.status.why})",
            f"commit the work on {build.branch}, then run the check"))
    target_head = git.branch(build.target)
    held = _private_held(settings, build, commissioned, git, tip)
    if held:
        from . import private_files

        reason, fix = private_files.words(held, repo=build.repo, target=build.target,
                                          round_name=name)
        unmet.append(Unmet(reason, fix))
    bases = () if target_head is None else git.merge_bases(tip, target_head)
    found.tip = tip
    found.into_head = target_head
    found.merge_base = bases[0] if len(bases) == 1 else None
    found.first_commit_at = first_commit_at(git, build.base, tip)
    unmet.extend(proof_gate.unmet(worktree, target_head, tip))
    return unmet


# -- the pre-check's gate ------------------------------------------------------------------

def _gate_look(found: _Look, state: states.State, settings, *, root, name: str,
               stage: str) -> None:
    """Read, under the round's lock, what the pre-check's gate of a run of the repo's
    check needs (`found.gate`), where the repo's check table names `precheck`: a skip
    of the pre-check that stands for the stage, or whether the gate applies to the
    build, and where it does its words and the parts recorded at the tip."""
    from . import prechecking

    build = found.build
    table = own.build_setting(settings, build.repo, "check")
    if (not isinstance(table, Mapping) or not isinstance(table.get("precheck"), str)
            or found.tip is None or found.values is None):
        return
    skipped = skips.precheck_skipped(state, stage)
    if skipped is not None:
        found.gate = _Gate(field={"skipped": True, "record": skipped.record})
        return
    if found.merge_base is None:
        found.unmet.append(Unmet(
            f"the merge-base of {stage}'s tip and {build.target} is not one commit, and "
            "the pre-check's gate runs against it",
            f"merge {build.target} into the branch, then moxi rounds check {name} "
            f"{stage}"))
        return
    precheck_from = table.get("precheck_from")
    try:
        applies = prechecking.applies(Git(root), precheck_from, found.merge_base)
    except RoundsError as exc:
        found.unmet.append(Unmet(exc.reason, exc.fix or f"moxi rounds show {name}"))
        return
    if not applies:
        found.gate = _Gate(field={"applies": False, "from": precheck_from})
        return
    words = fill_base(fill(shlex.split(table["precheck"]), found.values), found.merge_base)
    found.gate = _Gate(
        words=tuple(words), settings_words=tuple(shlex.split(table["settings"])),
        timeout_s=float(table.get("precheck_timeout_s") or PRECHECK_TIMEOUT_S),
        parts=tuple(prechecking.kept(state, build, tip=found.tip,
                                     merge_base=found.merge_base)))


def _gate(found: _Look, *, name: str, stage: str, env=None) -> dict | None:
    """Run the pre-check's gate of a run of the repo's check (`found.gate`): read the
    settings, hand the gate's command the parts recorded under their fingerprint (and,
    where the run hands on its line passes, the list `_hand` makes from that read), and
    read its answer. The record's `precheck` field, None where the repo names no gate.
    Raises `Refused` when the settings can't be read or the gate does not say the tip
    passed."""
    gate = found.gate
    if gate is None:
        return None
    if gate.field is not None:
        return dict(gate.field)
    said = _gate_said(found, env=env)
    refused = _gate_answer(said.code, said.stdout, said.stderr, tip=found.tip,
                           repo=found.build.repo, name=name, stage=stage)
    if refused is not None:
        raise Refused([refused])
    return {"argv": recorded_argv(gate.words), "tip": found.tip,
            "fingerprint": said.fingerprint, "parts": said.parts}


@dataclass(frozen=True)
class _GateSaid:
    """What one run of the pre-check's gate said: its exit `code` and output, and what it
    was handed: how many `parts`, recorded under the settings `fingerprint`."""

    code: int
    stdout: str
    stderr: str
    fingerprint: str
    parts: int


def _gate_said(found: _Look, *, env=None) -> _GateSaid:
    """Run the gate's command of `found.gate` for `_gate`. Raises `Refused` when the
    settings can't be read, or the command can't be started or runs past its limit."""
    from . import prechecking

    gate = found.gate
    read = prechecking.read_settings(gate.settings_words, cwd=found.worktree,
                                     timeout_s=gate.timeout_s)
    _hand(found, read, env=env)
    handing = [one for one in gate.parts if one.get("fingerprint") == read.fingerprint]
    repo = found.build.repo
    try:
        done = proc.run(list(gate.words), timeout_s=gate.timeout_s,
                        env=_run_env(found), cwd=found.worktree,
                        stdin_data=prechecking.stdin_of(
                            prechecking.handed(handing)).encode("utf-8"))
    except subprocess.TimeoutExpired:
        raise Refused([Unmet(
            f"the pre-check ran past its limit of {gate.timeout_s:g} s",
            "run it in the worktree to see why, or raise check.precheck_timeout_s in "
            f"[projects.{repo}]")]) from None
    except OSError as exc:
        raise Refused([Unmet(
            f"the pre-check could not be read: {shlex.join(gate.words)} could not be "
            f"started: {exc}", _unread_fix(repo))]) from None
    return _GateSaid(done.returncode, _said(done.stdout), _said(done.stderr),
                     read.fingerprint, len(handing))


def _gate_answer(code: int, stdout: str, stderr: str, *, tip: str, repo: str, name: str,
                 stage: str) -> Unmet | None:
    """What the gate's command said, by its exit `code` and the JSON object on its last
    line of `stdout`: None when it says the tip `tip` passed, else the refusal."""
    from . import prechecking

    answer = prechecking.last_object(stdout)
    passed = None if answer is None else answer.get("passed")
    why = None if answer is None else answer.get("why")
    fix = None if answer is None else answer.get("fix")
    said_tip = tip if answer is None else answer.get("tip", tip)
    if answer is not None and said_tip == tip:
        if code == 0 and passed is True and answer.get("tip") == tip:
            return None
        if code == 1 and passed is False and isinstance(why, str) and why.strip():
            return Unmet(f"{stage} of {name} has no recorded pre-check pass at its tip: "
                         f"{why.strip()}",
                         f"moxi rounds precheck {name} {stage} again until it says "
                         f"nothing is owed, then moxi rounds check {name} {stage}; "
                         f"moxi rounds check {name} {stage} --if-due runs the owed parts "
                         "first")
        if (code == 2 and passed is not True and isinstance(why, str) and why.strip()
                and isinstance(fix, str) and fix.strip()):
            return Unmet(f"the pre-check could not be read: {why.strip()}", fix.strip())
    last = prechecking.last_line(stderr)
    return Unmet("the pre-check could not be read" + (f": {last}" if last else ""),
                 _unread_fix(repo))


def _unread_fix(repo: str) -> str:
    return (f"fix check.precheck in [projects.{repo}], or run it in the worktree to see "
            "why")


def _said(said: bytes | str | None) -> str:
    """What a command wrote, as text: bytes are read as UTF-8, a byte that isn't
    becoming U+FFFD."""
    if isinstance(said, bytes):
        return said.decode("utf-8", "replace")
    return said or ""


# -- the passing runs it hands on ----------------------------------------------------------

def skip_passed(settings, repo: str) -> bool:
    """Whether `repo`'s check table turns `skip_passed` on: its runs then record the
    settings fingerprint and are handed the build's line passes under it."""
    table = own.build_setting(settings, repo, "check")
    return isinstance(table, Mapping) and table.get("skip_passed") is True


def passing_runs(state: states.State, stage: str) -> list[dict]:
    """The `check.ran` events of the stage's current build that may be handed on: under
    the step `check`, passed, run on this machine (no `lane`), with a merge-base and a
    fingerprint recorded; newest first."""
    return [event for event in reversed(runs(state, stage, CHECK))
            if event.get("exit_code") == 0 and not event.get("lane")
            and gitreads.is_id(event.get("commit"))
            and gitreads.is_id(event.get("merge_base"))
            and isinstance(event.get("fingerprint"), str)]


def merges_since(root: str | os.PathLike, key: str, since: str, tip: str, base: str, *,
                 env=None) -> str:
    """How the merges between the passing run at `since` and `tip`, in the repo `key` at
    `root`, read, `base` being the merge-base of `tip` and the target: `CLEAN` when
    `since` is `tip`, or when every merge commit reachable from `tip` and from neither
    `since` nor `base` has two parents, the second `base` or an ancestor of it (a merge
    of the target), and the tree a trial merge of its two parents gives (the kept row
    `trial.kept` reads first, else `trial.run`); `HAND` for any other merge, and when
    git or the trial reads nothing."""
    from . import trial

    if since == tip:
        return CLEAN
    git = Git(root)
    try:
        merges = _merges(git, since, tip, base)
        for commit, parents in merges:
            if len(parents) != 2 or not git.is_ancestor(parents[1], base):
                return HAND
            made = git.tree(commit)
            try:
                answer = trial.kept(key, parents[0], parents[1], env=env)
            except OSError:
                answer = None
            if answer is None:
                answer = trial.run(root, parents[0], parents[1])
            if answer.get("exit") != 0 or answer.get("tree") != made:
                return HAND
    except GitError:
        return HAND
    return CLEAN


def _merges(git: Git, since: str, tip: str, base: str) -> list[tuple[str, tuple[str, ...]]]:
    """Each merge commit reachable from `tip` and from neither `since` nor `base`, with
    its parents, the first first."""
    _code, out = git._run("rev-list", "--merges", "--parents", tip,
                          f"^{since}", f"^{base}")  # noqa: MX7 -- since is a commit id
    found = []
    for line in out.splitlines():
        words = line.split()
        if words:
            found.append((words[0], tuple(words[1:])))
    return found


def pass_list(passing: Sequence[Mapping], fingerprint: str, *, root: str | os.PathLike,
              key: str, tip: str, base: str, env=None) -> tuple[str, ...]:
    """The entries handed on for the runs `passing` (`passing_runs`, newest first)
    recorded under `fingerprint`: each `<commit>:<merge-base>:<merges>`, `<merges>` read
    from the run's commit to `tip` (`merges_since`), in the order given, each once."""
    entries: list[str] = []
    for run in passing:
        if run.get("fingerprint") != fingerprint:
            continue
        commit, merge_base = run["commit"], run["merge_base"]
        merges = merges_since(root, key, commit, tip, base, env=env)
        entry = f"{commit}:{merge_base}:{merges}"
        if entry not in entries:
            entries.append(entry)
    return tuple(entries)


def hand(passing: Sequence[Mapping], read, *, root: str | os.PathLike, key: str,
         tip: str, base: str, env=None) -> Handed:
    """What one call hands on: the settings `read` (a `prechecking.Settings`, or None
    when they couldn't be read, which hands an empty list) and the list
    `pass_list` makes of `passing` under their fingerprint."""
    if read is None:
        return Handed(None, None, ())
    return Handed(read.fingerprint, dict(read.settings),
                  pass_list(passing, read.fingerprint, root=root, key=key, tip=tip,
                            base=base, env=env))


def _passing_look(found: _Look, state: states.State, settings, *, root) -> None:
    """Read, under the round's lock, the runs a run of the repo's check may hand on,
    where the repo's check table turns `skip_passed` on."""
    build = found.build
    if (found.tip is None or found.merge_base is None
            or not skip_passed(settings, build.repo)):
        return
    table = own.build_setting(settings, build.repo, "check")
    found.passing = _Passing(
        runs=tuple(passing_runs(state, build.stage)),
        settings_words=tuple(shlex.split(table["settings"])),
        timeout_s=float(table.get("precheck_timeout_s") or PRECHECK_TIMEOUT_S),
        key=build.repo, root=Path(root))


def _hand(found: _Look, read, *, env=None) -> None:
    """Make the list a run hands on (`found.handed`), once, from the settings `read`,
    else read now; a read that fails then hands an empty list."""
    from . import prechecking

    passing = found.passing
    if passing is None or found.handed is not None:
        return
    if read is None:
        try:
            read = prechecking.read_settings(passing.settings_words, cwd=found.worktree,
                                             timeout_s=passing.timeout_s)
        except Refused:
            read = None
    found.handed = hand(passing.runs, read, root=passing.root, key=passing.key,
                        tip=found.tip, base=found.merge_base, env=env)


def _run_env(found: _Look) -> dict[str, str]:
    """The environment of the gate's command and of a run here: with the list where
    the run hands one on, else `gitreads.git_env()`'s. The quiet gate's ticket
    (`quiet.TICKET_ENV`) is read now, since it is named only once the run holds
    its slot, after any handed list was made."""
    env = gitreads.git_env() if found.handed is None else found.handed.env()
    return _with_ticket(env)


def _with_ticket(env: Mapping[str, str] | None) -> dict[str, str] | None:
    """`env` with this process's quiet ticket named, read now; None stays None."""
    if env is None:
        return None
    named = quiet.ticket_name()
    return env if named is None else {**env, quiet.TICKET_ENV: named}


def _lanes_look(found: _Look, settings, *, lane: str | None, urgent: bool,
                again: str, say=None, said: set[str] | None = None) -> None:
    """The lanes a run of the repo's check asks (`found.lanes`), in the order the
    project's table names them: the one `lane` names, or with none named every lane the
    project names whose machine can be used, unless `urgent`. Only a run that may go asks
    any: one by CI runs here, and with `lane` named is refused, as is a lane the project
    names no table for or whose machine can't be used (`settings.lane_absent`), before
    anything is sent. A lane passed over is said to `say` once, `lane <name>: <reason>;
    <fix>`, its name then kept in `said`."""
    build = found.build
    if build is None or found.unmet or found.argv is None:
        return
    if found.ci is not None:
        if lane is not None:
            found.unmet.append(Unmet(
                "a check by CI runs here: its local part reads this machine's CI state; "
                "--full can go to a lane", f"{again} --full --lane {lane}"))
        return
    named = list(own.project_lanes(settings, build.repo))
    if lane is None:
        if urgent:
            found.lanes = ()
            return
        usable = []
        for one in named:
            absent = own.lane_absent(settings, one)
            if absent is None:
                usable.append(one)
            elif say is not None and (said is None or one not in said):
                say(f"lane {one}: {absent[0]}; {absent[1]}")
                if said is not None:
                    said.add(one)
        found.lanes = tuple(usable)
        return
    if lane not in named:
        listed = ", ".join(named) if named else "none"
        found.unmet.append(Unmet(
            f"{build.repo} sends no check to a lane {lane}: its lanes are {listed}",
            f"name one of them, or add [projects.{build.repo}.lanes.{lane}] to "
            f"{paths.LAYOUT.config_file()}"))
        return
    absent = own.lane_absent(settings, lane)
    if absent is not None:
        found.unmet.append(Unmet(f"lane {lane}: {absent[0]}", absent[1]))
        return
    found.lanes = (lane,)


__all__ = ["GIVE_WAY_END_S",
           "GaveWay",
           "build_stands",
           "CHECK", "RAN", "PLACEHOLDERS", "WITH_WORK", "OUTPUT", "DEFAULT_TIMEOUT_S",
           "GRACE_S", "LOCK_FILE", "PRECHECK_TIMEOUT_S", "PRECHECK", "PASSED", "CLEAN",
           "HAND", "PASSED_SEP", "Handed", "skip_passed", "passing_runs", "merges_since",
           "pass_list", "hand", "lock_file",
           "lock_setting", "lock_limits", "with_pressure", "LockLimits",
           "lock_fields", "fill",
           "declared",
           "values", "queued", "scoped", "lane_words", "lane_memory_mib", "lane_workers",
           "fill_base",
           "BY_CI",
           "BY_CLOUD",
           "BY_HAND",
           "HERE",
           "MAIN",
           "ReadAgain",
           "TRY_AGAIN_EXIT",
           "as_written",
           "by_ci",
           "by_cloud",
           "by_hand",
           "checked_elsewhere",
           "decides",
           "deciding",
           "declared_now",
           "first_at",
           "is_cut",
           "look_build",
           "met",
           "moved_since",
           "newest_by_ci",
           "place_of",
           "refusal_line",
           "repo_line_first",
           "unmet_but_changes",
           "argv_now", "runs", "newest", "why_not", "passes",
           "finding_waits", "recorded_argv",
           "step_entry", "stage_entry", "done_when_after", "report_steps", "verdict_steps",
           "first_commit_at",
           "committed_stamp",
           "check_from_at",
           "commission_of", "run_held", "hold",
           "Tip", "read_tip", "seen_of", "Ran", "Cut", "cut_of", "CiChecked", "PUSH_TIMEOUT_S", "check"]
