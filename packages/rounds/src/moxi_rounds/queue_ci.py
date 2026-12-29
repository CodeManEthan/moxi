"""A candidate's CI as the lander drives it: the push of its ref, the repo's `ci.local`
run at it, a focused retest, the read of its run, a rerun, and the ref's removal.

`QueueCi` does it with the repo's `ci` setting (`ci.declared`), git and gh. The lander
takes any object with the same methods, so a test gives it a stand-in.

- `push(place, commit, ref)` pushes `commit` from the checkout at `place` to `ref` on
  the setting's `remote`, forced, so the repo's pre-push hooks (the publishing scan)
  run on it. It gives git's exit code and what it printed.
- `local(place, values)` runs the setting's `local` command at the candidate checked out
  at `place`, placeholders filled from `values`, for at most its `timeout_s`; None when
  `local` is `none`. With `wait_s` it waits at most that long for its place in the check
  line, as `retest` does. Its output goes to `local_log`. It holds a place of the machine's
  check lock for the run, as a check's run does (`check_line.slot`), its ticket first in
  line (`first`), admitted beside running checks by `ci.local`'s own `memory_mib`; the
  waiting lines go to `say`, and a wait calls the alert `new_alert` makes for it
  (`check_wait.Alert`) at each poll. The command runs with the place's tag, a temp
  folder of its own in `PYTEST_DEBUG_TEMPROOT` (`check_temp.held`), its first
  process named in the holder record, its memory sampled into it (`check_line.sampling`),
  and everything it started is ended before the place is let go. With
  `memory_cap.checks`, it runs in a check cap at `memory_mib`, planned before the place
  is taken. The `Local` it gives names the place and cap it held, and the test workers
  `ci.local` declares (`Local.held`).
- `check(place, argv, values)` runs the words `argv`, filled by the caller, at the
  checkout at `place` for at most `timeout_s`, holding a place of the check lock as
  `local` does, admitted by the `memory_mib` and `workers` it is given, and with `wait_s`
  waiting at most that long for it. The lander's carry runs the repo's scoped check at
  its merge this way. Its output goes to `carry.log` beside `local_log`, and the
  `HeldRun` it gives says how the run ended.
- `start_check(...)`, with `check`'s arguments, and `start_local(place, values)`, with
  `local`'s, run that same held run in a thread of this process and give at once its
  `Background` handle, which the lander keeps from pass to pass: its carry's check, and
  each batch's local check, beside its passes. The run's tag is chosen
  first and written into the checkout's git folder (`rebuilding.TAG_FILE`) before the
  thread starts, so the holder record, every process the run starts and that file carry
  the same tag; the thread removes the file when the run ends. `Background.end` stops a
  run still waiting for its place and ends every process carrying the tag.
- `retest(place, values, report)` runs the setting's focused retest command from
  `place`, expanding the standalone `{tests}` word and writing its output to
  `retest.log`. It removes `report` first and holds the same check line as `local`,
  admitted by `ci.retest`'s own `memory_mib` and `workers` and capped at that memory as
  `local` is. Its result names how the process ended.
- `read(place, commit)` reads a candidate's CI at `commit` as `check` reads it
  (`ci.read_runs`), by the workflows the setting gives candidates
  (`ci.Declared.candidate_workflows`), as one `Read`: the whole reading, `cancelled`
  when a run it read was cancelled. A reading that would be red, cancelled or absent
  reads `pending` while any run it read has not completed (their ids in `running`), so
  a failed job of a run that goes on reads no red; a green reading of the jobs it reads
  stands at once, while other jobs of the run still go.
  `read_full(place, commit)` reads the target's full run there the same way, by the
  full run's workflows (`ci.Declared.full_workflows`), so a candidate's scoped run at the
  same commit never stands in for it, while a candidate's run of those workflows there
  is that full run.
- `latest_jobs(place, commit, runs)` reads each run's latest-attempt jobs, with the
  run id, creation time, labels, runner and start time beside every job. A project that
  declares `ci.move` must supply the three move fields in a configured jobs read.
- `move_check(place, commit, read, now_s)` finds old queued jobs named by `ci.move`,
  counts running jobs on its source label and checks for a free destination runner.
  `route` and `wait_moved` run the bounded route window around the move's rerun.
- `rerun(place, runs, failed=...)` reruns each run, or only its failed jobs;
  `rerun_job(place, run, job)` reruns one job and its dependencies.
- `cancel(place, runs)` cancels each run through GitHub, beside `rerun` and with the
  same repository and timeout.
- `failures(place, commit, read)` lists the failures of a red read's runs at `commit`
  (`failures.of_run`): each run's failed jobs by the setting's `jobs` command, of the
  jobs the setting names where every workflow is read by its jobs, and the tests their
  logs name (`failed_tests`), each failure of a job the read's workflows give a
  `stands_for` holding the job it stands for. Raises `ci.ReadFailed` when a read
  fails, and, running nothing, for a read with a run still running; `RanOut`, a
  `ci.ReadFailed`, when a run's failure logs gave no answer within their bound.

The `gh` commands the setting does not give, cancellation, the rerun and the failure
logs' reads, take the repository the setting's own commands name (`ci.gh_repo`: the
first `--repo` or `-R` of `status`, `ids` or `jobs`), so they read the runs those
commands read.
- `remove(place, ref)` deletes `ref` on the remote; what git said is not read, since the
  sweep removes a ref left behind.

A rerun, the failure logs of one run together, and a removal each take `timeout_s`,
their bound in seconds, `PUSH_TIMEOUT_S` when None: the lander gives them
`ci.status_timeout_s` while a carry's check runs.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

from moxi import config, files, proc
from moxi import git as core_git

from . import check_line, check_temp, checking, ci, gh_auth, gitreads, rebuilding, retesting
from . import failures as failing
from .errors import RoundsError, UnfencedTest

#: How long a push or a rerun may take, in seconds.
PUSH_TIMEOUT_S = checking.PUSH_TIMEOUT_S
#: How long `ci.local` may run when its setting names no limit, in seconds.
LOCAL_TIMEOUT_S = 4 * 3600.0
#: The step a carry's check names in the check lock's holder record.
CARRY_STEP = "queue.carry"
#: The reading of a run or gating job that was cancelled.
CANCELLED = ci.CANCELLED
#: The command that prints the logs of a run's failed jobs, `{run}` its id, read for a
#: run whose failed jobs don't all have an id (`failed_tests`).
LOG_FAILED = ("gh", "run", "view", ci.RUN, "--log-failed")
#: What gh prints for an answer of HTTP 404: a job log the host doesn't have.
_NOT_FOUND = re.compile(r"\bHTTP 404\b")
#: How long `Background.end` tries to end a run, in seconds.
END_S = 60.0
#: The repository reads used only by a configured queued-job move.
ACTIVE_RUNS = ("gh", "api", "--paginate",
               "repos/{slug}/actions/runs?status={status}&per_page=100")
RUNNERS = ("gh", "api", "--paginate", "repos/{slug}/actions/runners?per_page=100")


@dataclass(frozen=True)
class Said:
    """What a command did: its exit code (1 when it could not run) and what it printed;
    `ran_out` when it gave no answer within its bound."""

    code: int
    said: str
    ran_out: bool = False


@dataclass(frozen=True)
class MoveJob:
    """One configured job old enough to move: its run, name and wait."""

    run: str
    name: str
    wait_s: float


@dataclass(frozen=True)
class MoveCheck:
    """One queued-job move read.

    ``jobs`` meet the job and full-label conditions; ``to_free`` says whether they may
    move now. ``missed`` are old waits left in place only because the label count is
    below the declared count. ``blocked`` means another job of the run is in progress
    or failed.
    """

    jobs: tuple[MoveJob, ...] = ()
    label_count: int = 0
    to_free: bool = False
    missed: tuple[MoveJob, ...] = ()
    blocked: bool = False


class RanOut(ci.ReadFailed):
    """A failure log that gave no answer within its bound."""


class Ended(Exception):
    """A background run stopped by `Background.end` before its command started."""


#: What a background run can raise: a stop before its command started, a wait for its
#: place that ran out, the write guard's refusal, rounds' own errors, a setting it could
#: not read, a locked keyring, and a file or process it could not use. `result` raises it.
RUN_RAISES = (Ended, check_line.NotFree, ci.KeyringLocked, UnfencedTest, RoundsError, config.ConfigError,
              OSError, ValueError)


class Background:
    """A held run in a thread of this process: its checkout (`place`), its `tag`, the
    words it runs (`argv`), and, once it has ended, what it gave (`result`).

    The tag is written into the checkout's git folder (`rebuilding.TAG_FILE`) before
    the thread starts and removed by the thread when the run ends, if it still holds
    this tag. `call(self)` is the run; it reads `stopped` and calls `on_start` with its
    first process."""

    def __init__(self, place: Path, argv: Sequence[str],
                 call: Callable[[Background], object], *, tag: str | None = None,
                 on_done: Callable[[], None] | None = None):
        self.place = place
        self.argv = tuple(str(word) for word in argv)
        self.tag = tag or check_line.new_tag()
        self._call = call
        self._on_done = on_done
        self._stop = threading.Event()
        self._done = threading.Event()
        self._result: object = None
        self._error: BaseException | None = None
        self._first: proc.ProcId | None = None
        self._tag_file = rebuilding.git_dir(place) / rebuilding.TAG_FILE
        files.atomic_write(self._tag_file, self.tag + "\n", mode=0o644)
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name=f"queue-check-{self.tag[:8]}")
        self._thread.start()

    def _run(self) -> None:
        try:
            self._result = self._call(self)
        except RUN_RAISES as exc:
            self._error = exc
        finally:
            # Anything else is not caught: the thread's excepthook reports it, and it is
            # kept here so that `result` raises it too.
            if self._error is None:
                self._error = sys.exc_info()[1]
            try:
                if self._tag_file.read_text(encoding="utf-8").strip() == self.tag:
                    self._tag_file.unlink(missing_ok=True)
            except OSError:
                pass
            if self._on_done is not None:
                self._on_done()
            self._done.set()

    @property
    def stopped(self) -> bool:
        """Whether `end` has been asked for."""
        return self._stop.is_set()

    def on_start(self, first: proc.ProcId) -> None:
        """Note the run's first process, which `end` ends where no tag is read."""
        self._first = first

    def ended(self) -> bool:
        """Whether the run has ended."""
        return self._done.is_set()

    def wait(self, timeout_s: float) -> bool:
        """Wait at most `timeout_s` for the run to end; whether it has."""
        return self._done.wait(timeout_s)

    def result(self) -> object:
        """What the ended run gave; what it raised (`check_line.NotFree`, `Ended`, any of
        `RUN_RAISES`, or anything else that ended its thread) is raised."""
        if self._error is not None:
            raise self._error
        return self._result

    def end(self, *, timeout_s: float = END_S) -> list[int]:
        """Stop the run: a wait for its place ends at its next poll, and every process
        carrying its tag is ended (`rebuilding.end_tagged`), its first process too, until
        the thread has ended or `timeout_s` has passed. Gives the pids still running."""
        import psutil

        self._stop.set()
        deadline = time.monotonic() + timeout_s
        left: list[int] = []
        while not self._done.is_set() and time.monotonic() < deadline:
            left = rebuilding.end_tagged(self.tag)
            first = self._first
            if first is not None and proc.alive(first):
                try:
                    psutil.Process(first.pid).terminate()
                except psutil.Error:
                    pass
            self._done.wait(1.0)
        if self._done.is_set():
            return []
        first = self._first
        return left or ([] if first is None or not proc.alive(first) else [first.pid])


@dataclass(frozen=True)
class Local:
    """A run of `ci.local` at a candidate: the argv, its exit code (None when it ran past
    its limit), how long it took, the file its output went to, what its record says of
    the check lock's place it held (`held`, as `checking.lock_fields` gives it; empty
    when none is known), and how it ended (`ended`, as `HeldRun.ended` says it)."""

    argv: tuple[str, ...]
    exit_code: int | None
    duration_s: float
    output: str
    held: Mapping = field(default_factory=dict)
    ended: str = "exit"


@dataclass(frozen=True)
class RetestRun:
    """One focused retest run: its argv, exit, end, duration, output and check-line
    place. ``exit_code`` is None when it ran past its time limit."""

    argv: tuple[str, ...]
    exit_code: int | None
    ended: str
    duration_s: float
    output: str
    held: Mapping = field(default_factory=dict)


@dataclass(frozen=True)
class HeldRun:
    """A run that held a place of the check lock: its argv, its exit code (None when it
    ran past its time limit), how it ended (`exit`; `signal`; `time`, at its limit;
    `memory`, ended for memory; `could not start`), how long it took, the file its
    output went to, and the place and cap it held (`held`)."""

    argv: tuple[str, ...]
    exit_code: int | None
    ended: str
    duration_s: float
    output: str
    held: Mapping


@dataclass(frozen=True)
class Read:
    """A read of a candidate's CI: the whole reading (`ci.GREEN`, `ci.RED`, `ci.PENDING`,
    `ci.ABSENT` or `CANCELLED`), the ids of the runs read, each workflow as `ci.reading`
    gives it, the argvs that ran, the ids of every run not completed (`going`), and the
    subset that holds the reading at pending (`running`), the gating jobs still waited
    for (`waiting`), the run read by each workflow (`workflow_runs`), and the runs whose
    recorded cancellation is still taking effect (`cancelling`). `attempts` pairs each
    run read with its attempt, where the status command printed one (`attempt_of`)."""

    word: str
    runs: tuple[str, ...] = ()
    workflows: tuple[dict, ...] = ()
    status_argv: tuple[str, ...] = ()
    ids_argv: tuple[str, ...] = ()
    jobs_argvs: tuple[tuple[str, ...], ...] = ()
    running: tuple[str, ...] = ()
    going: tuple[str, ...] = ()
    waiting: tuple[str, ...] = ()
    workflow_runs: tuple[str | None, ...] = ()
    cancelling: tuple[str, ...] = ()
    attempts: tuple[tuple[str, int], ...] = ()

    def attempt_of(self, run: str) -> int | None:
        """The attempt the run `run` was read at, or None where none was printed."""
        return dict(self.attempts).get(str(run))


def is_attempt(value) -> bool:
    """Whether `value` is a run's attempt as gh prints it: a whole number from 1."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _pending_names(workflows: Sequence[Mapping]) -> tuple[str, ...]:
    """The names of the gating jobs or whole workflows still pending."""
    found: list[str] = []
    for workflow in workflows:
        jobs = workflow.get("jobs")
        if isinstance(jobs, Sequence) and not isinstance(jobs, (str, bytes)):
            found.extend(str(job.get("name")) for job in jobs
                         if isinstance(job, Mapping)
                         and job.get("reading") == ci.PENDING)
        elif workflow.get("reading") == ci.PENDING:
            found.append(str(workflow.get("path")))
    return tuple(found)


def without_cancelled(read: Read, runs: set[str]) -> str:
    """The gating reading with cancelled jobs of lander-cancelled `runs` left out."""
    words: list[str] = []
    workflow_runs = read.workflow_runs
    if not workflow_runs and len(read.runs) == 1:
        workflow_runs = tuple(read.runs[0] for _workflow in read.workflows)
    for workflow, run in zip(read.workflows, workflow_runs, strict=True):
        jobs = workflow.get("jobs")
        if isinstance(jobs, Sequence) and not isinstance(jobs, (str, bytes)):
            job_words = [str(job.get("reading")) for job in jobs
                         if isinstance(job, Mapping)
                         and not (run in runs and job.get("reading") == CANCELLED)]
            word = (ci.GREEN if all(one in (ci.GREEN, ci.SKIPPED) for one in job_words)
                    else next(one for one in (CANCELLED, ci.RED, ci.ABSENT, ci.PENDING)
                              if one in job_words))
        else:
            word = str(workflow.get("reading"))
            if run in runs and word == CANCELLED:
                word = ci.GREEN
        words.append(word)
    return (ci.GREEN if all(one in (ci.GREEN, ci.SKIPPED) for one in words)
            else next(one for one in (CANCELLED, ci.RED, ci.ABSENT, ci.PENDING)
                      if one in words))


#: The `--repo` argument the setting's own commands give gh.
gh_repo = ci.gh_repo


def _said(argv: Sequence[str], *, cwd, timeout_s: float | None) -> Said:
    if argv[0] == "git":
        return _git_said(argv, cwd=cwd, timeout_s=timeout_s)
    env = gitreads.git_env()
    ci.require_auth(argv, env=env, cwd=cwd)
    try:
        done = proc.run(list(argv), timeout_s=timeout_s, env=env, cwd=cwd,
                        stdin_data="")
    except subprocess.TimeoutExpired:
        return Said(1, f"{shlex.join(argv)} gave no answer in {timeout_s:g} seconds",
                    ran_out=True)
    except OSError as exc:
        return Said(1, f"{shlex.join(argv)} could not run: {exc}")
    said = "\n".join(part.strip() for part in (done.stdout or "", done.stderr or "")
                     if part.strip())
    return Said(done.returncode, said)


def _git_said(argv: Sequence[str], *, cwd, timeout_s: float) -> Said:
    answer = gitreads.entered(cwd, gitreads.remote(cwd, *argv[1:], timeout_s=timeout_s))
    if answer.state == core_git.TIMED_OUT:
        return Said(1, f"{shlex.join(argv)} gave no answer in {timeout_s:g} seconds",
                    ran_out=True)
    if answer.state == core_git.NOT_RUN:
        return Said(1, f"{shlex.join(argv)} could not run: {answer.error}")
    return Said(answer.code, gitreads.printed(answer))


def _log_failed(argv: Sequence[str], log: Said) -> ci.ReadFailed:
    """The failed read of a log by `argv` that exited with an error, naming its last
    line."""
    lines = log.said.splitlines()
    tail = f": {lines[-1]}" if lines else ""
    return ci.ReadFailed(argv, f"exited {log.code}{tail}", said=log.said)


_COLOUR = re.compile(r"\x1b\[[0-9;]*m")


def red_tests(text: str) -> list[dict]:
    """The tests one job's log names as failed, in the order first named, each as its
    `test` and its `error`: what follows the test on a `FAILED` line of it, colour left
    out, the first such line that says anything; "" where none does."""
    found: dict[str, str] = {}
    for line in text.splitlines():
        plain = _COLOUR.sub("", line)
        for match in failing.FAILED_LINE.finditer(plain):
            error = plain[match.end():].strip().removeprefix("-").strip()
            if not found.get(match.group(1)):
                found[match.group(1)] = error
    return [{"test": test, "error": error} for test, error in found.items()]


@gh_auth.group()
def failed_tests(found: ci.Declared, run: str, jobs: Sequence[Mapping], *, cwd,
                 timeout_s: float,
                 clock: Callable[[], float] = time.monotonic) -> dict[str, list[str]]:
    """The tests the logs of the run `run`'s failed `jobs` name, by job name, read one
    after another within `timeout_s` seconds for them all, as `clock` counts them, from
    the repository the setting's own commands name (`gh_repo`).

    Each job's own log is read by its `databaseId` (`ci.PICK_LOG`), and the tests its
    `FAILED` lines name in any step are filed under the job's name
    (`failures.tests_of_job_log`); jobs of one name share their entry. A job concluded
    `startup_failure` whose log the host doesn't have (HTTP 404) names no test. Where a
    job has no `databaseId`, the run's failed logs are read in one by `LOG_FAILED`
    (`failures.tests_of_log`). Raises `RanOut` when the logs gave no answer within the
    bound, and `ci.ReadFailed`, with the command's own error text, for any other failed
    read.
    """
    named = gh_repo(found)
    if not jobs:
        return {}
    if any(one.get("databaseId") is None for one in jobs):
        argv = [*(word.replace(ci.RUN, run) for word in LOG_FAILED), *named]
        log = _said(argv, cwd=cwd, timeout_s=timeout_s)
        if log.ran_out:
            raise RanOut(argv, log.said)
        if log.code != 0:
            raise _log_failed(argv, log)
        return failing.tests_of_log(log.said)
    by_job: dict[str, list[str]] = {}
    deadline = clock() + timeout_s
    for job in jobs:
        argv = [word.replace(ci.JOB, str(job["databaseId"]))
                for word in ci.gh_api_argv(ci.PICK_LOG, named[1] if named else None)]
        left_s = deadline - clock()
        log = _said(argv, cwd=cwd, timeout_s=left_s) if left_s > 0 else None
        if log is None or log.ran_out:
            raise RanOut(argv, f"{shlex.join(argv)} gave no answer within the "
                               f"{timeout_s:g} seconds the run's failed logs may take")
        tests = by_job.setdefault(str(job.get("name")), [])
        if log.code != 0:
            if job.get("conclusion") == "startup_failure" and _NOT_FOUND.search(log.said):
                continue
            raise _log_failed(argv, log)
        for test in failing.tests_of_job_log(log.said):
            if test not in tests:
                tests.append(test)
    return by_job


class QueueCi:
    """A queue project's candidate CI from its `ci` setting `found`, whose `local` output
    goes to `local_log`. Its `local` run takes the machine's check lock, in rounds'
    folder of lock files as `env` places it, by the figures `limits` gives at every poll
    of its wait (`checking.LockLimits`), else by the fixed `at_once` and `need_mib`,
    gives its waiting lines to `say`, and calls a new alert from `new_alert` at each
    poll of a wait (none when it is None)."""

    def __init__(self, found: ci.Declared, *, local_log: Path, at_once: int = 1,
                 need_mib: int = 0,
                 limits: Callable[[], check_line.Limits] | None = None, env=None,
                 say: Callable[[str], None] | None = None,
                 new_alert: Callable[[], Callable[[Path], None]] | None = None):
        self.found = found
        self.local_log = local_log
        self.limits = limits or (lambda: check_line.Limits(at_once, need_mib))
        self.env = env
        self.say = say
        self.new_alert = new_alert

    def push(self, place: Path, commit: str, ref: str) -> Said:
        """Push `commit` to `ref`, forced, under `PUSH_TIMEOUT_S`. A push that ran past it
        says, on the same line, how to push it once by hand (`checking.by_hand`)."""
        argv = ["git", "push", str(self.found.remote), f"+{commit}:refs/heads/{ref}"]
        said = _said(argv, cwd=place, timeout_s=PUSH_TIMEOUT_S)
        if not said.ran_out:
            return said
        return Said(said.code, f"{said.said}; {checking.by_hand(place, argv)}", ran_out=True)

    def remove(self, place: Path, ref: str, *, timeout_s: float | None = None) -> Said:
        return _said(["git", "push", str(self.found.remote), "--delete",
                      f"refs/heads/{ref}"], cwd=place, timeout_s=timeout_s or PUSH_TIMEOUT_S)

    def _held_run(self, place: Path, argv: tuple[str, ...], *, timeout_s: float,
                  memory_mib: int | None, step: str, output: Path,
                  values: Mapping[str, object], workers: int | None = None,
                  alone: bool = False, limit_s: float | None = None,
                  background: Background | None = None,
                  command_env: Mapping[str, str] | None = None) -> HeldRun:
        try:
            cap = checking.check_cap(memory_mib, env=self.env)
        except (OSError, config.ConfigError) as exc:
            what = {ci.LOCAL: "local CI", CARRY_STEP: "the carry's check"}.get(
                step, "the focused retest")
            files.atomic_write(output, f"{what} could not be started: {exc}\n", mode=0o600)
            return HeldRun(argv, 127, "could not start", 0.0, str(output), {})
        fields = {**check_line.me(), "round": values.get("round"),
                  "stage": values.get("stage"), "step": step,
                  "repo": values.get("repo")}
        alert = None if self.new_alert is None else self.new_alert()

        def on_poll(ticket: Path) -> None:
            if background is not None and background.stopped:
                raise Ended("the run was ended while it waited for its place")
            if alert is not None:
                alert(ticket)

        def on_start(path: Path, first: proc.ProcId) -> None:
            check_line.name_first(path, first)
            if background is not None:
                background.on_start(first)

        with check_line.slot(checking.lock_file(self.env), fields,
                             memory_mib=memory_mib, workers=workers, alone=alone,
                             root=place, limits=self.limits,
                             first=True, say=self.say,
                             on_poll=on_poll if background is not None or alert else None,
                             available=check_line.available_mib,
                             limit_s=limit_s,
                             tag=None if background is None else background.tag) as taken:
            if background is not None and background.stopped:
                raise Ended("the run was ended before its command started")
            check_line.update_holder(taken.path, output=str(output), cwd=str(place))
            began = time.monotonic()
            try:
                output_start = output.stat().st_size
            except OSError:
                output_start = 0
            try:
                run_env = gitreads.git_env()
                if command_env is not None:
                    run_env.update(command_env)
                ci.require_auth(argv, env=run_env, cwd=place)
                with check_temp.held(run_env,
                                     about={"argv": list(argv), "cwd": str(place),
                                            "output": str(output)}) as temp:
                    began = time.monotonic()
                    code: int | None = None
                    ended = "time"
                    try:
                        with check_line.sampling(taken.path,
                                                 peak_runs=taken.limits.peak_runs):
                            code = proc.run(list(argv), timeout_s=timeout_s,
                                            env=temp.env, cwd=place, output=output,
                                            tag=taken.tag,
                                            on_start=partial(on_start, taken.path),
                                            end_leftovers=True, cap=cap).returncode
                        ended = "signal" if code < 0 else "exit"
                    except subprocess.TimeoutExpired:
                        pass
                    duration_s = round(time.monotonic() - began, 1)
                    temp.ended(code)
            except (OSError, RoundsError) as exc:
                code, ended = 127, "could not start"
                duration_s = round(time.monotonic() - began, 1)
                if isinstance(exc, RoundsError):
                    files.atomic_write(output, f"the command could not be started: {exc}\n",
                                       mode=0o600)
        capped = checking.cap_fields(cap, code, output)
        if ended in ("exit", "signal") and (capped.get("cap_end") == "memory"
                                            or _memory_end(output, output_start)):
            ended = "memory"
        return HeldRun(argv, code, ended, duration_s, str(output),
                        {**checking.lock_fields(taken), **capped})

    def local(self, place: Path, values: Mapping[str, str], *,
              wait_s: float | None = None) -> Local | None:
        if self.found.local is None:
            return None
        argv = self._local_argv(values)
        ran = self._held_run(place, argv,
                             timeout_s=self.found.local_timeout_s or LOCAL_TIMEOUT_S,
                             memory_mib=self.found.local_memory_mib,
                             workers=self.found.local_workers,
                             alone=self.found.local_alone, step=ci.LOCAL,
                             output=self.local_log, values=values, limit_s=wait_s)
        return Local(ran.argv, ran.exit_code, ran.duration_s, ran.output, ran.held,
                     ran.ended)

    def _local_argv(self, values: Mapping[str, str]) -> tuple[str, ...]:
        argv = tuple(checking.fill(self.found.local, values))
        if "base" in values:
            filled = str(values["base"])
            argv = tuple(word.replace("{base}", filled) for word in argv)
        return argv

    def check(self, place: Path, argv: Sequence[str], values: Mapping[str, object], *,
              timeout_s: float, memory_mib: int | None = None, workers: int | None = None,
              alone: bool = False, wait_s: float | None = None) -> HeldRun:
        """Run `argv` at `place` under a place of the check lock, first in line, for at
        most `timeout_s`; with `wait_s`, raise `check_line.NotFree` once the wait for the
        place has lasted that long, however the line moves. `values` names the round,
        stage and repo the holder record shows; with `alone`, the run takes the check lock
        to itself."""
        return self._held_run(place, tuple(str(word) for word in argv),
                              timeout_s=timeout_s, memory_mib=memory_mib, workers=workers,
                              alone=alone, step=CARRY_STEP,
                              output=self.local_log.with_name("carry.log"), values=values,
                              limit_s=wait_s)

    def start_check(self, place: Path, argv: Sequence[str], values: Mapping[str, object],
                    *, timeout_s: float, memory_mib: int | None = None,
                    workers: int | None = None, alone: bool = False,
                    wait_s: float | None = None,
                    command_env: Mapping[str, str] | None = None,
                    on_done: Callable[[], None] | None = None) -> Background:
        """`check`'s run in a thread of this process, its handle given at once."""
        words = tuple(str(word) for word in argv)
        return Background(place, words, lambda running: self._held_run(
            place, words, timeout_s=timeout_s, memory_mib=memory_mib, workers=workers,
            alone=alone, step=CARRY_STEP, output=self.local_log.with_name("carry.log"),
            values=values, limit_s=wait_s, background=running,
            command_env=command_env), on_done=on_done)

    def start_local(self, place: Path, values: Mapping[str, str], *,
                    wait_s: float | None = None,
                    command_env: Mapping[str, str] | None = None,
                    on_done: Callable[[], None] | None = None) -> Background:
        """`local`'s run in a thread of this process, its handle given at once; its
        result is the `Local`. The setting must declare `local`."""
        if self.found.local is None:
            raise ValueError("the project declares no local CI")
        argv = self._local_argv(values)

        def call(running: Background) -> Local:
            ran = self._held_run(place, argv,
                                 timeout_s=self.found.local_timeout_s or LOCAL_TIMEOUT_S,
                                 memory_mib=self.found.local_memory_mib,
                                 workers=self.found.local_workers,
                                 alone=self.found.local_alone, step=ci.LOCAL,
                                 output=self.local_log, values=values, limit_s=wait_s,
                                 background=running, command_env=command_env)
            return Local(ran.argv, ran.exit_code, ran.duration_s, ran.output, ran.held,
                         ran.ended)

        return Background(place, argv, call, on_done=on_done)

    def retest(self, place: Path, values: Mapping[str, object], report: Path, *,
               wait_s: float | None = None) -> RetestRun:
        """Run the declared focused retest from ``place``. The caller supplies its
        ``tests``, job, directory and root in ``values``. It waits first in line for
        the check line, as ``local`` does, and with ``wait_s`` raises
        ``check_line.NotFree`` once it has waited that long, however the line moves."""
        declared = self.found.retest
        if declared is None:
            raise ValueError("the project declares no retest")
        tests = values.get("tests")
        if not isinstance(tests, Sequence) or isinstance(tests, (str, bytes)):
            raise ValueError("retest values name no tests")
        report = report.absolute()
        filled = {**values, "report": str(report)}
        argv = retesting.argv(declared.command, filled, [str(one) for one in tests])
        try:
            report.unlink(missing_ok=True)
        except OSError:
            return RetestRun(argv, 127, "could not start", 0.0,
                             str(self.local_log.with_name("retest.log")), {})
        ran = self._held_run(place, argv, timeout_s=declared.timeout_s,
                             memory_mib=declared.memory_mib, workers=declared.workers,
                             step="queue.retest",
                             output=self.local_log.with_name("retest.log"), values=values,
                             limit_s=wait_s)
        return RetestRun(ran.argv, ran.exit_code, ran.ended, ran.duration_s, ran.output,
                         ran.held)

    def read(self, place: Path, commit: str) -> Read:
        return self._read(place, commit, is_candidate=True)

    def read_batch(self, place: Path, commit: str, ref: str) -> Read:
        """Read the runs started by the push to a batch's own branch."""
        return self._read(place, commit, is_candidate=True, pushed_ref=ref)

    def read_full(self, place: Path, commit: str) -> Read:
        return self._read(place, commit, is_candidate=False)

    def _read(self, place: Path, commit: str, *, is_candidate: bool,
              pushed_ref: str | None = None) -> Read:
        reading, runs = ci.read_runs(self.found, values={"tip": commit}, cwd=place,
                                     is_candidate=is_candidate, pushed_ref=pushed_ref)
        # A run with no id is still named, so it still holds the read at pending.
        going = tuple(str(run.get("databaseId", "unknown")) for run in runs
                      if run.get("status") != "completed")
        waiting = _pending_names(reading.workflows)
        word = reading.whole
        # A red gating read stands once every gate has ended. Its still-going runs are
        # cancelled by the lander before a rerun or a failure-log read.
        running = going if waiting else ()
        if running:
            word = ci.PENDING
        by_workflow = {
            run.get("workflowDatabaseId"): str(run["databaseId"])
            for run in runs if run.get("databaseId") is not None
        }
        return Read(word, tuple(str(run.get("databaseId")) for run in runs
                                if run.get("databaseId") is not None),
                    reading.workflows, reading.status_argv, reading.ids_argv,
                    reading.jobs_argvs, running, going, waiting,
                    tuple(by_workflow.get(workflow.get("id"))
                          for workflow in reading.workflows),
                    attempts=tuple((str(run["databaseId"]), run["attempt"]) for run in runs
                                   if run.get("databaseId") is not None
                                   and is_attempt(run.get("attempt"))))

    @gh_auth.group()
    def failures(self, place: Path, commit: str, read: Read, *,
                 timeout_s: float | None = None) -> list[dict]:
        if read.running:
            raise ci.ReadFailed(LOG_FAILED, "the run " + ", ".join(read.running)
                                + " has not completed, so its failures are not final")
        names = None
        if read.workflows and all("jobs" in one for one in read.workflows):
            names = [str(job.get("name")) for one in read.workflows for job in one["jobs"]]
        stands_for = {str(job): str(stood) for one in read.workflows
                      for job, stood in (one.get("stands_for") or {}).items()}
        found: list[dict] = []
        for run in read.runs:
            _argv, jobs = ci.run_jobs(self.found, run, values={"tip": commit}, cwd=place)
            failed = failing.failed_of(jobs, names)
            if not failed:
                continue
            tests = failed_tests(self.found, run, failed, cwd=place,
                                 timeout_s=timeout_s or PUSH_TIMEOUT_S)
            found.extend(failing.of_run([str(one.get("name")) for one in failed], tests,
                                        stands_for))
        return found

    @gh_auth.group()
    def red_jobs(self, place: Path, commit: str, read: Read, *,
                 timeout_s: float | None = None) -> list[dict]:
        """Each failed job of the runs `read` read, as its newest attempt stands now: its
        name (`job`), its run (`run`), its link (`url`), its `conclusion`, and the
        `tests` its own log names as failed with their error lines (`red_tests`). The
        logs are read one after another within `timeout_s` seconds for them all; a job
        whose log gave nothing says why under `unread` and names no test. Raises
        `ci.ReadFailed` when a run's jobs can't be read."""
        names = None
        if read.workflows and all("jobs" in one for one in read.workflows):
            names = [str(job.get("name")) for one in read.workflows for job in one["jobs"]]
        named = gh_repo(self.found)
        bound_s = timeout_s or PUSH_TIMEOUT_S
        deadline = time.monotonic() + bound_s
        found: list[dict] = []
        for run in read.runs:
            _argv, jobs = ci.run_jobs(self.found, run, values={"tip": commit}, cwd=place)
            for job in failing.failed_of(jobs, names):
                entry = {"job": str(job.get("name")), "run": str(run),
                         "url": job.get("url"), "conclusion": job.get("conclusion"),
                         "tests": []}
                found.append(entry)
                if job.get("databaseId") is None:
                    entry["unread"] = "the job has no id to read its log by"
                    continue
                argv = [word.replace(ci.JOB, str(job["databaseId"])) for word
                        in ci.gh_api_argv(ci.PICK_LOG, named[1] if named else None)]
                left_s = deadline - time.monotonic()
                log = _said(argv, cwd=place, timeout_s=left_s) if left_s > 0 else None
                if log is None or log.ran_out:
                    entry["unread"] = (f"its log gave no answer within the {bound_s:g} "
                                       "seconds the failed logs may take")
                elif log.code != 0:
                    lines = log.said.splitlines()
                    entry["unread"] = (f"the read of its log exited {log.code}"
                                       + (f": {lines[-1]}" if lines else ""))
                else:
                    entry["tests"] = red_tests(log.said)
        return found

    @gh_auth.group()
    def rerun(self, place: Path, runs: Sequence[str], *, failed: bool,
              timeout_s: float | None = None) -> Said:
        said = Said(0, "")
        for run in runs:
            said = _said(["gh", "run", "rerun", run, *(["--failed"] if failed else []),
                          *gh_repo(self.found)], cwd=place,
                         timeout_s=timeout_s or PUSH_TIMEOUT_S)
            if said.code != 0:
                return said
        return said

    def latest_jobs(self, place: Path, commit: str,
                    runs: Sequence[str]) -> list[dict]:
        """The latest-attempt jobs of `runs`, each with its run id and start time.

        A job with no database id cannot be used for the host's job-specific rerun, so
        it is a failed read rather than a partial answer.
        """
        return self._latest_jobs(place, commit, runs, check_move_fields=False)

    @gh_auth.group()
    def _latest_jobs(self, place: Path, commit: str, runs: Sequence[str], *,
                     check_move_fields: bool) -> list[dict]:
        """`latest_jobs`, with the move's three raw fields checked when requested."""
        found: list[dict] = []
        for run in runs:
            argv, jobs = ci.run_jobs(self.found, str(run), values={"tip": commit},
                                     cwd=place)
            for job in jobs:
                if job.get("databaseId") is None:
                    raise ci.ReadFailed(
                        argv, f"printed a job with no databaseId: {job!r}")
                if check_move_fields:
                    _check_move_fields(job, argv)
                result = {
                    "conclusion": job.get("conclusion"),
                    "job": str(job["databaseId"]),
                    "name": str(job.get("name")),
                    "run": str(run),
                    "started_at": job.get("startedAt"),
                    "status": job.get("status"),
                }
                if self.found.move is not None:
                    result.update({
                        "created_at": job.get("createdAt"),
                        "labels": job.get("labels"),
                        "runner": job.get("runner"),
                    })
                found.append(result)
        return found

    @gh_auth.group()
    def move_check(self, place: Path, commit: str, read: Read, now_s: float) -> MoveCheck:
        """Read whether ``read`` has a job eligible for the configured move.

        No repository-wide run or runner read is made until a named queued job has
        reached the configured wait. A configured jobs command must include
        ``createdAt``, ``labels`` and ``runner``; the built-in jobs read supplies them.
        """
        move = self.found.move
        if move is None:
            return MoveCheck()
        jobs = self._latest_jobs(place, commit, read.runs, check_move_fields=True)
        aged: list[MoveJob] = []
        for job in jobs:
            if (str(job.get("status")) != "queued" or job.get("runner")
                    or _labels(job) != (move.label,)
                    or not any(ci.matches(pattern, str(job.get("name")))
                               for pattern in move.patterns)):
                continue
            created_s = _when(str(job["created_at"]), command=("ci.jobs",))
            wait_s = max(0.0, now_s - created_s)
            if wait_s >= move.after_s:
                aged.append(MoveJob(str(job["run"]), str(job["name"]), wait_s))
        if not aged:
            return MoveCheck()
        blocked = any(
            str(job.get("status")) == "in_progress"
            or (str(job.get("status")) == "completed"
                and job.get("conclusion") not in (None, "success", "skipped", "neutral"))
            for job in jobs)
        if blocked:
            return MoveCheck(blocked=True)
        label_count = sum(
            1 for job in self._active_jobs(place)
            if str(job.get("status")) == "in_progress"
            and _labels(job) == (move.label,))
        if label_count < move.slots:
            return MoveCheck(label_count=label_count, missed=tuple(aged))
        to_free = any(
            runner.get("status") == "online" and not runner.get("busy")
            and move.to in _runner_labels(runner)
            for runner in self._api_objects(place, RUNNERS, "runners"))
        return MoveCheck(tuple(aged), label_count, to_free)

    def _active_jobs(self, place: Path) -> list[dict]:
        """Latest jobs of the repository's queued and in-progress workflow runs."""
        runs: dict[str, dict] = {}
        for status in ("queued", "in_progress"):
            argv = tuple(word.replace("{status}", status) for word in ACTIVE_RUNS)
            for run in self._api_objects(place, argv, "workflow_runs"):
                if run.get("id") is not None:
                    runs[str(run["id"])] = run
        found: list[dict] = []
        for run, run_fields in runs.items():
            _argv, jobs = ci.run_jobs(
                self.found, run,
                values={"tip": str(run_fields.get("head_sha") or "")}, cwd=place)
            found.extend(jobs)
        return found

    def _api_objects(self, place: Path, argv: Sequence[str], key: str) -> list[dict]:
        """The objects under ``key`` in every paged GitHub API object."""
        named = gh_repo(self.found)
        command = ci.gh_api_argv(argv, named[1] if named else None)
        text = ci._output(command, cwd=place, timeout_s=self.found.status_timeout_s)  # noqa: SLF001 -- the CI reader owns this command contract
        decoder = json.JSONDecoder()
        raw = text.decode(errors="replace").strip()
        position = 0
        found: list[dict] = []
        try:
            while position < len(raw):
                page, position = decoder.raw_decode(raw, position)
                while position < len(raw) and raw[position].isspace():
                    position += 1
                if not isinstance(page, dict) or not isinstance(page.get(key), list):
                    raise ValueError
                found.extend(one for one in page[key] if isinstance(one, dict))
        except ValueError:
            raise ci.ReadFailed(command, f"printed a page with no list of {key}") from None
        return found

    def route(self, place: Path, *, undo: bool = False) -> Said:
        """Run the configured route command, or the unroute command with ``undo``."""
        move = self.found.move
        if move is None:
            return Said(1, "the project declares no queued-job move")
        return _said(move.unroute if undo else move.route, cwd=place,
                     timeout_s=self.found.status_timeout_s)

    @gh_auth.group()
    def wait_moved(self, place: Path, commit: str, runs: Sequence[str],
                   jobs: Sequence[MoveJob]) -> tuple[bool, list[dict]]:
        """Read until every moved job lists the destination label or the bound passes."""
        move = self.found.move
        if move is None:
            return False, []
        wanted = {(one.run, one.name) for one in jobs}
        deadline = time.monotonic() + self.found.status_timeout_s
        latest: list[dict] = []
        while True:
            latest = self.latest_jobs(place, commit, runs)
            seen = {(str(one.get("run")), str(one.get("name")))
                    for one in latest if move.to in _labels(one)}
            if wanted <= seen:
                return True, latest
            if time.monotonic() >= deadline:
                return False, latest
            time.sleep(min(1.0, max(0.0, deadline - time.monotonic())))

    def rerun_job(self, place: Path, run: str, job: str, *,
                  timeout_s: float | None = None) -> Said:
        """Rerun one `job` of `run`, including its dependencies."""
        return _said(["gh", "run", "rerun", run, "--job", job,
                      *gh_repo(self.found)], cwd=place,
                     timeout_s=timeout_s or PUSH_TIMEOUT_S)

    @gh_auth.group()
    def cancel(self, place: Path, runs: Sequence[str], *,
               timeout_s: float | None = None) -> Said:
        """Cancel each GitHub run, stopping at the first refusal."""
        said = Said(0, "")
        for run in runs:
            said = _said(["gh", "run", "cancel", run, *gh_repo(self.found)], cwd=place,
                         timeout_s=timeout_s or PUSH_TIMEOUT_S)
            if said.code != 0:
                return said
        return said


def _when(text: str, *, command: Sequence[str]) -> float:
    """An ISO timestamp from the CI host as epoch seconds."""
    try:
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ci.ReadFailed(command, f"printed a job with invalid createdAt: {text!r}") \
            from None
    if found.tzinfo is None:
        found = found.replace(tzinfo=timezone.utc)
    return found.timestamp()


def _check_move_fields(job: Mapping, argv: Sequence[str]) -> None:
    """Refuse a raw jobs row that omits or malforms a field a move needs."""
    missing = [key for key in ("createdAt", "labels", "runner") if key not in job]
    if (missing or not isinstance(job.get("createdAt"), str)
            or not isinstance(job.get("labels"), Sequence)
            or isinstance(job.get("labels"), (str, bytes))):
        raise ci.ReadFailed(
            argv, "printed a job without move fields createdAt, labels and runner: "
            f"{dict(job)!r}")


def _labels(job: Mapping) -> tuple[str, ...]:
    """The normalized labels printed for one workflow job."""
    labels = job.get("labels")
    if not isinstance(labels, Sequence) or isinstance(labels, (str, bytes)):
        return ()
    return tuple(str(one) for one in labels)


def _runner_labels(runner: Mapping) -> tuple[str, ...]:
    """The names in a GitHub runner's labels list."""
    labels = runner.get("labels")
    if not isinstance(labels, Sequence) or isinstance(labels, (str, bytes)):
        return ()
    return tuple(str(one.get("name")) for one in labels if isinstance(one, Mapping))


def _memory_end(output: Path, start: int) -> bool:
    """Whether this run's part of ``output`` says its memory cap ended it."""
    try:
        with output.open("rb") as fh:
            end = fh.seek(0, 2)
            fh.seek(max(start, end - 16_384))
            tail = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return False
    return "ended for memory" in tail


__all__ = [
    "Background",
    "CANCELLED",
    "CARRY_STEP",
    "END_S",
    "Ended",
    "HeldRun",
    "LOCAL_TIMEOUT_S",
    "LOG_FAILED",
    "Local",
    "MoveCheck",
    "MoveJob",
    "PUSH_TIMEOUT_S",
    "QueueCi",
    "RanOut",
    "Read",
    "RetestRun",
    "Said",
    "failed_tests",
    "gh_repo",
    "is_attempt",
    "without_cancelled",
]
