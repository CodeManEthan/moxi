"""rounds' doctor checks: `rows()`, which the announcement's `DOCTOR` names.

The core's own checks cover the index as a declared store: that it is where it should
be, with the right mode and size. These look at what rounds needs and keeps:

- git: `fail` when there is no git on PATH, when it won't say its version, or when it
  is older than `GIT_FLOOR`; `warn` when it is older than `trial.GIT_NEEDED` while a
  queue project sets `drift_merge = "on_conflict"` or lists bookkeeping files, naming
  each such project: the trial merge the drift gate reads there is never read, so each
  re-check owed for drift merges the target as before, and so does each meeting of
  bookkeeping files.
- rounds folders: `warn` for each project whose rounds folder can't be worked out, with
  the setting or the command that gives it one. A project nobody opens a round in is
  no fault, so this is not a failure; every verb that names such a project refuses.
- log: `fail` for each log that can't be read, a round's or a project's own, with the
  file, the line and the way back. Every verb on that log refuses until then.
- index: `warn` when the index says something else than the logs do, naming each log
  it differs on. Every log is held against the bytes its row was made from; what the
  row says is worked out again for the `WHOLE_LOGS` logs written last alone, and with
  more logs than that the row says so. Every read still answers right, from the log itself; `moxi rounds
  list` brings the index up to the logs.
- ci: for each repo that declares `ci`, `warn` when the first word of its `status` or
  `ids` command, or of its `jobs` command where a workflow is read by its jobs, is not
  on PATH, or, where they are the default `gh` commands, when
  `gh auth status --active` does not exit 0 (only its exit code is read: the active
  account alone, with `--hostname` when `GH_HOST` names the host; a gh that refuses
  `--active` is read without it) or the desktop keyring is locked; `warn` too when its
  `status` command names the fields it prints with `--json` and `attempt` is not among
  them, naming the word to add, since the lander tells a run repeated by hand by its
  attempt (the built-in command prints it; one that names no `--json` fields is not
  read for it); else `ok`. The warning says how to restore CI access. For a missing command
  or unverified login, it also names `moxi rounds check --full` as a way through. A repo
  whose `ci.local` is `"none"` is
  named as meeting the check gate on CI alone, and a queue project whose builds are
  checked by CI (`check_by = "ci"`) as such, with the build workflows it reads.
  Pending CI rows are read at the end. If they are still pending at the lanes'
  deadline, the doctor ends the probe and gives a CI warning.
- queues: for each queue project (`land = "queue"`), `warn` while its queue is paused,
  with the reason and `moxi rounds queue --repo KEY --resume`, and while a member waits
  with no lander running, read from the pid in the lander's lock file without taking
  the lock, with `moxi rounds queue --repo KEY`, which starts one; while
  `notices.timer` is off that row says nobody is told of it, since only the timer's
  pass looks for a lander that is gone; else `ok`. A queue
  file that can't be read is a `warn` naming the file, and the fix: one that ends in a
  cut-off line, and one with a line that is not UTF-8, not JSON or no JSON object
  (`queue_file.bad_line`), naming that line. The lander stops at such a line; the
  doctor goes on with the other queues and rows.
- notice timer: `warn` while the timer's passes fail (its record, `pass_record`, the
  loop `pass_record.NOTICES_LOOP`), with how many in a row, the step and the words, and
  that nobody is named to hear of it where its record found nobody, naming the
  settings that name one; and while a round stays due for the driver with an error
  (`driving.failed_rounds`), naming each round, how many calls in a row and the words.
  While `notices.timer` is off, a count of failed passes left from when it ran is `ok`
  and said so. No row while nothing is to be said.
- finish locks: `warn` for each finish lock older than an hour, in the repo of any
  project, with its holder's line and the one git command that clears it, for the lead
  to run after asking the holder; else one `ok` row. Only a lock in the format `finish`
  writes has a holder and a time to read; whatever else a repo's `lock_ref` points at
  is another tool's, and not judged here. A project whose root git can't read has no
  locks to look at.
- check lock: the machine's check lock, every place of it (`check_line.places`, from
  `check_lock.at_once`), each one's holder record, and its line of waiting tickets
  (`check_line`), read without taking any lock. One row: with one place it reads as a
  single lock; with more each place is named `check lock k of N`, or `check lock k`
  when places follow memory (`check_lock.by_memory`), which the row then says. While
  `check_lock.need_mib` is above 0 and `reserve_growth`, `by_package` or `by_memory` reads
  the expected peaks, it names the measure they are read in on this system and their
  file (`check_line.system_measure`). With places following memory it gives
  the memory pressure limit: the core memory gate's reading against the core's
  `memory_gate.psi_some_avg60_max`, that the gate reads none on this system or kernel,
  or that no pressure limit is read while that figure is 0; with
  `check_lock.workers_max` above 0 it gives the test workers the held places use against
  it, or that it is not read; with `check_lock.disk_need_mib` above 0, the free disk
  where the first in line runs (else the lowest where the held places' runs run) against
  it, or that it is not read. A holder whose run must run alone (its table's `alone`) is
  named so. `ok` while every
  place is free with no live ticket, or while each holder's output was written within
  `check_line.QUIET_S`, naming each holder, how long it has held its place, its output's
  size and last write, and each waiter in the line's order (`check_line.line_order`), a
  lander's first; a holder or waiter that came from another machine (a lane's run, served
  here) names it. The first in line and what holds it are read as the line's own poll
  reads them (`check_line.front`), from the places as read here, changing nothing: the
  first live ticket not touched too long ago, in `window_order` while the window after a
  whole check is open, and decided as a lander's when it is one, so a lander's leaves out
  the places of pre-check parts and held commands. When the window holds it back, so;
  when it waits beside held places for memory, the reading, the room kept for the
  running checks to grow when `check_lock.reserve_growth` or `by_memory` is on, and the
  need, with its estimate, or with none its declared memory_mib, and both headroom
  figures when `check_lock.by_package` gives the first in line its own
  (`check_line.own_need`); when it waits for test workers, those in use, the budget and
  its own; when it waits for memory pressure, the reading and the figure; when it waits
  for disk, the free disk and the figure; when it waits because it or a holder must run
  alone, who; and when the gate before any start holds it, with or without a place
  held, the free memory under its floor, the load or the seconds between starts
  (`check_line.gate_words`). Nothing while nothing holds it. `warn`, per
  place, when the holder's output has not been written for `check_line.QUIET_S` (an
  empty output counts from when the place was taken; a command held by hand names none, so
  it is never called quiet), for a place held by a live
  process that wrote no holder record, and for an orphan's run, one whose rounds
  process is gone while it still runs (`check_line.orphan`), naming its pid; and for a
  ticket not touched for `check_line.TICKET_STALE_S`.
- lanes: one row per lane a project names, `lane <name>`. A lane whose machine can't be
  used (`settings.lane_absent`: not in the machines record, its `reach` none, the record
  unreadable) is a `warn` with the reason and the `moxi machines` fix; with machines not
  installed one `lanes` row warns that no lane is used. Else a real round trip
  (`sending.probe`): ssh with machines' words for the session to `<moxi> rounds serve
  --probe` there, a payload of every byte value, then stdin's end. `ok` when the payload
  came back as sent with its end seen, git is there and each preflight line of each
  project that names the lane passes there, naming the far machine, its version, CPUs,
  available memory, git, and its check lock's holders (with the machine each came from)
  and line. The far side runs the lines in its probe's own folder, never in a run's
  tree: in a tree of the project's newest branch when it holds one repository of the
  project, which the row names, else in an empty folder, where a line that exits other
  than 0 is named as not tried, since it may need the repo's tree (`_passed_words`). Else
  `warn`, naming the first that failed: no ssh client here, the
  host not reached, `serve` missing there, of another version or failing to start (with
  the last lines it wrote to stderr), the session not carrying binary stdin or its end,
  no git there, a preflight line, with where it ran (a tree holds none of the private
  files a check brings; `_ran_words`). A far side whose answer doesn't say where its
  lines ran reads as one that ran them all in a scratch folder. A project's lines that a
  check got through on that lane in the last `preflight_passes.STANDS_S` are not run
  again, and the row says when they passed. It never fails: a lane
  that is down costs only its own checks. The lanes are asked side by side, from the
  first rows on, and the doctor reads their answers here in the order the projects name
  them, waiting up to `LANES_WAIT_S` from when they were asked. Lanes still out give
  their rows after small fixes, alongside leftovers as each is ready. The doctor stops
  waiting for lanes `LANES_DEADLINE_S` after the check began. A lane still unanswered
  when read gets a `warn` row of its own.
- bookkeeping: `warn` for each project that still sets the legacy `drift_ignore`, which
  is read as more globs of its `bookkeeping.paths` (`bookkeeping.legacy_notes`), with
  the fix, moving its globs there; no row where none does.
- private files: for each project whose `private_files` lists any, `warn` naming each
  entry that is missing at the project's root, is not a file, is tracked at the root's
  `HEAD`, or that git at the root does not read as ignored, each with its fix, as
  `commission` would refuse it; else `ok`. One `ok` row when no project lists any.
- small fixes: `warn` for each project whose `small_fixes` is `grouped` and that has a
  group due while `notices.timer` is off (`small_fixes.due_unmade`), since no pass makes
  it then, with the command that does; no row where none is.
- leftovers: the sweep's dry run (`sweeping.account`). `ok` when no folder of an ended
  build and no trash entry is left on this machine; else `warn` with each folder,
  whether it would go or the check that keeps it, and the command that removes what
  would go, after the key to set where `sweep.armed` was set to false. The scan starts when the logs have been read. If it is still running at
  the lanes' deadline, its row warns that it did not finish. A log that the log
  rows found readable is folded only when it names a folder still on this machine. Like
  every row it
  only reads: it takes no lock and removes nothing.

The doctor only reads. It writes nothing in a rounds folder and nothing in the index:
an index that is behind is reported, and left for the command that brings it up.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from functools import cached_property, partial
from pathlib import Path

from moxi import config, proc, store, times
from moxi import git as core_git
from moxi.doctor import Row
from moxi.terminal import pasted_line

from . import folders, gh_auth, index, log, paths, sending, trial, write
from .errors import RoundsError, SharedFolder, TooNew, UnfencedTest

MODULE = "rounds"
#: The oldest git rounds runs with: `git worktree remove` is the newest call it makes,
#: and this is the first git that has it.
GIT_FLOOR = (2, 17)
#: How long `git version` gets to answer.
GIT_TIMEOUT_S = 5.0
_GIT_VERSION_TIMED_OUT = "Git took too long to report its version"
#: The command that brings the index up to the logs.
_REBUILD = ("moxi", "rounds", "list")
#: How long a lane has to answer to stand right after the check lock row.
LANES_WAIT_S = 6.0
#: When to stop waiting for CI, lane answers and the leftovers scan, from the start
#: of rounds' rows. The core gives the module 10 seconds in all.
LANES_DEADLINE_S = 8.5
#: How many logs one row names before it counts the rest.
_NAMED = 10
#: How many logs the index row works out again, the newest first: with hundreds of long
#: logs all of them would take most of the time the core gives the module.
WHOLE_LOGS = 50


def rows() -> Iterator[Row]:
    """Every check's row."""
    deadline = time.monotonic() + LANES_DEADLINE_S
    yield _git()
    try:
        homes, unresolved = folders.homes()
    except (RoundsError, config.ConfigError) as exc:
        # With no settings or no projects list, no folder is known to look in.
        problem = ("Rounds could not read its settings or the project list"
                   if isinstance(exc, config.ConfigError)
                   else "Rounds could not get the project list to find its folders")
        yield Row(MODULE, "rounds folders", "fail",
                  f"the projects and their rounds folders can't be read: {exc}",
                  fix=getattr(exc, "fix", None), problem=problem)
        return
    wait_until = min(deadline, time.monotonic() + LANES_WAIT_S)
    asked = _ask_lanes()
    # `gh` asks its server, which the rows before it needn't wait for.
    auth = _CiAuth()
    ci = _Asked("ci", lambda: list(_ci(auth)))
    try:
        yield from _round_dirs(len(homes), unresolved)
        readable: dict[Path, bool] = {}
        yield from _logs(homes, readable)
        scan = _Asked("leftovers", partial(_leftovers, readable, deadline=deadline))
        yield _index(homes)
        ci_ready = ci.answered(time.monotonic())
        if ci_ready:
            yield from ci.row()
        yield from _queues()
        yield from _notice_timer()
        yield from _locks()
        yield _check_lock()
        late = []
        for lane in asked:
            if lane.answered(wait_until):
                yield lane.row()
            else:
                late.append(lane)
        yield from _legacy()
        yield from _private_files()
        yield from _small_fixes()
        yield from _as_they_answer(late, scan, deadline)
        if not ci_ready:
            if ci.answered(deadline):
                yield from ci.row()
            else:
                auth.close()
                problem = "The CI check had not finished when the doctor stopped waiting"
                yield Row(MODULE, "ci", "warn", problem, problem=problem,
                          fix_words="Try the rounds checks again. If this persists, check gh auth status",
                          fix_command=["moxi", "doctor", MODULE])
    finally:
        auth.close()


# -- queues ------------------------------------------------------------------------------

def _queues() -> Iterator[Row]:
    from . import lander, pass_record, queue_file, telling
    from . import settings as own

    try:
        repos = lander.queue_repos()
        settings = own.load()
    except config.ConfigError:
        return
    told = ("" if settings["notices.timer"] else
            "; notices.timer is off, so nobody is told of it: only the notice timer's "
            "pass looks for a lander that is gone")
    for repo in repos:
        record = pass_record.read(pass_record.lander_loop(repo))
        failing = _failing_words(record, repo)
        if queue_file.ends_partly(repo):
            yield Row(MODULE, f"queue {repo}", "warn",
                      "the queue file ends in a line with no line end, so nothing joins "
                      "or lands",
                      problem="The merge queue ends with an incomplete line, so builds cannot join or land",
                      fix_words=f"Repair or remove the last line of {queue_file.queue_file(repo)}")
            continue
        name = f"queue {repo}"
        try:
            queue = queue_file.read_or_bad(repo)
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            # A line that is an object, but whose fields can't be folded.
            yield Row(MODULE, name, "warn",
                      f"the queue file can't be read ({type(exc).__name__}: {exc}), so "
                      "each pass of the lander fails at it and nothing of the queue "
                      f"moves{failing}",
                      problem="An entry has invalid fields, so the merge queue cannot advance",
                      fix_words=f"Find the entry with invalid fields in {queue_file.queue_file(repo)} "
                      "and repair or remove it")
            continue
        if isinstance(queue, queue_file.BadLine):
            yield Row(MODULE, name, "warn",
                      f"line {queue.line} of the queue file can't be read ({queue.why}), so "
                      "each pass of the lander fails at it and nothing of the queue "
                      f"moves{failing}",
                      problem="The merge queue cannot advance because it cannot read an entry",
                      fix_words=f"Repair or remove line {queue.line} of {queue_file.queue_file(repo)}")
            continue
        refused = [one for one in telling.unresolved(queue)
                   if one.get("delivery") == telling.REFUSED and one.get("short_notice")]
        if refused:
            latest = refused[-1]
            yield Row(MODULE, f"queue {repo} notices", "fail",
                      f"{len(refused)} notice delivery attempt(s) failed after the short retry. "
                      f"Latest: {latest.get('why')}. Full notice: {latest['notice_file']}",
                      problem="The lander could not send a queue notice",
                      fix_words="Check the queue for the failed recipients and the full notice",
                      fix_command=["moxi", "rounds", "queue", "--repo", repo])
        waiting = queue.live()
        queue_command = ["moxi", "rounds", "queue", "--repo", repo]
        if queue.paused is not None:
            yield Row(MODULE, name, "warn", f"the queue is paused: {queue.paused}",
                      problem="The merge queue is paused",
                      fix_words="Resolve the reason for the pause, then resume the queue with "
                      + pasted_line([*queue_command, "--resume"]))
        elif record.failing:
            yield Row(MODULE, name, "warn",
                      f"{len(waiting)} member(s) wait, and the lander's {record.line()}"
                      + _nobody_words(record, repo),
                      problem="The process that lands builds has failed",
                      fix_words=f"Read the lander log at {lander.log_file(repo)} and fix the "
                      "reported error. The lander tries again each minute")
        elif waiting and not lander.seen_running(repo):
            yield Row(MODULE, name, "warn",
                      f"{len(waiting)} member(s) wait and no lander runs{told}",
                      problem="Builds are waiting in the merge queue and no lander is running",
                      fix_words="Start the lander for this merge queue", fix_command=queue_command)
        else:
            yield Row(MODULE, name, "ok",
                      f"{len(waiting)} member(s) wait" + (", a lander runs" if waiting
                                                         else ""))


def _notice_timer() -> Iterator[Row]:
    from . import driving, pass_record
    from . import settings as own

    try:
        timer_on = bool(own.load()["notices.timer"])
    except config.ConfigError:
        # The settings' own row says what is wrong with them.
        return
    record = pass_record.read(pass_record.NOTICES_LOOP)
    failed = driving.failed_rounds()
    said: list[str] = []
    fixes: list[str] = []
    timer_failed = record.failing and timer_on
    if timer_failed:
        said.append(f"the timer's {record.line()}" + _timer_nobody(record))
        fixes.append("Read the notice timer log and fix the reported error. "
                     "The timer tries again every 15 minutes")
    elif record.failing:
        said.append(f"notices.timer is off, so no pass runs; its count of {record.failed} "
                    f"failed pass(es) in a row (the newest at the step {record.step}) is "
                    "from when one ran")
    if failed:
        said.append(f"{len(failed)} round(s) stay due for the driver with an error: "
                    + "; ".join(_failed_words(name, entry)
                                for name, entry in sorted(failed.items())))
        fixes.append("Fix the reported error for each round, then retry it with "
                     "moxi rounds drive ROUND using its round name in place of ROUND")
    if not said:
        return
    if timer_failed and failed:
        problem = "The notice timer has failed and some rounds could not advance"
    elif timer_failed:
        problem = "The notice timer has failed"
    else:
        problem = "Some rounds could not advance when the driver tried them"
    yield Row(MODULE, "notice timer", "warn" if fixes else "ok", "; ".join(said),
              problem=problem, fix_words=". ".join(fixes) or None)


def _failed_words(name: str, entry: dict) -> str:
    """One round the driver put back with an error, in a row's words."""
    nobody = (", and nobody is named to hear of it: neither the round nor its project "
              "names a lead") if entry.get("told") == [] else ""
    return f"{name}, {entry.get('count')} in a row: {entry.get('words')}{nobody}"


def _timer_nobody(record) -> str:
    """What the timer's row says when its record found nobody to tell."""
    if not record.nobody:
        return ""
    return (". Nobody is named to hear of it: comms' policy.queue_owner names the "
            "queue owner, and with none set each round due for the driver is told to "
            "its lead, its own or its project's")


def _failing_words(record, repo: str) -> str:
    """The lander's count of failed passes as a tail of a row's words, empty for none."""
    if not record.failing:
        return ""
    return f"; the lander's {record.line()}" + _nobody_words(record, repo)


def _nobody_words(record, repo: str) -> str:
    """What a row says when the lander found nobody to tell of its failed passes."""
    if not record.nobody:
        return ""
    return (". Nobody is named to hear of it: comms' policy.queue_owner names the "
            f"queue owner, and rounds' projects.{repo}.director the project's director")


# -- ci ----------------------------------------------------------------------------------

#: How long `gh auth status` gets to answer.
AUTH_TIMEOUT_S = 10.0


def _ci(auth: _CiAuth) -> Iterator[Row]:
    from . import checking, ci
    from . import settings as own

    try:
        settings = own.load()
    except config.ConfigError:
        # The settings' own row says what is wrong with them.
        return
    local_fix = "run the full check locally with moxi rounds check ROUND B<n> --full"
    for repo, table in settings["projects"].items():
        if not isinstance(table, dict) or "ci" not in table:
            continue
        found = ci.declared(settings, repo)
        name = f"ci {repo}"
        # Each such repo is named at any level of its row: its check rests on CI.
        about = (" It meets the check gate on CI alone: its ci.local is \"none\"."
                 if found.local is None else "")
        if checking.by_ci(settings, repo):
            about += (" Its builds are checked by CI, read under "
                      + ", ".join(one.path for one in found.build_workflows) + ".")
        jobs = ((found.jobs or ci.JOBS),) if found.reads_jobs else ()
        commands = (found.status, found.ids, *jobs)
        missing = [argv[0] for argv in commands if shutil.which(argv[0]) is None]
        if missing:
            yield Row(MODULE, name, "warn",
                      f"{', '.join(dict.fromkeys(missing))} is not on PATH, so CI can't be "
                      f"read for a build in it.{about}",
                      problem="Moxi cannot read CI because it cannot find a command it needs",
                      fix_words=f"Make the missing command available on PATH, or {local_fix}")
            continue
        uses_default_gh = ((found.status, found.ids) == (ci.STATUS, ci.IDS)
                           or (found.reads_jobs and found.jobs is None))
        if uses_default_gh and auth.logged_in is None:
            yield Row(MODULE, name, "warn",
                      f"GitHub CI is waiting because {gh_auth.LOCKED}.{about}",
                      problem="The desktop keyring is locked, so Moxi cannot read GitHub CI",
                      fix_words=gh_auth.UNLOCK.removesuffix("."))
            continue
        if uses_default_gh and not auth.logged_in:
            yield Row(MODULE, name, "warn",
                      f"{' '.join(auth.argv)} does not exit 0: gh's active account is not "
                      f"logged in to the repo's host, so CI can't be read.{about}",
                      problem="Moxi could not verify your GitHub CLI login to read CI",
                      fix_words=f"Sign in with the GitHub CLI, or {local_fix}",
                      fix_command=["gh", "auth", "login"])
            continue
        if _prints_no_attempt(found.status):
            yield Row(MODULE, name, "warn",
                      f"its ci.status command ({shlex.join(found.status)}) prints no "
                      "attempt, so the lander can't tell a run repeated by hand from the "
                      f"attempt it read before: add attempt to its --json fields.{about}",
                      problem="Moxi cannot tell a CI run repeated by hand in this project",
                      fix_words="Add attempt to the --json fields of the project's "
                                "ci.status command")
            continue
        yield Row(MODULE, name, "ok", f"the commands that read CI are there.{about}")


def _prints_no_attempt(argv) -> bool:
    """Whether the ci.status command `argv` names the fields it prints with `--json` and
    `attempt` is not among them. A command that names none is not read for it."""
    words = [str(word) for word in argv]
    for position, word in enumerate(words):
        if word == "--json" and position + 1 < len(words):
            fields = words[position + 1]
        elif word.startswith("--json="):
            fields = word.removeprefix("--json=")
        else:
            continue
        return "attempt" not in {one.strip() for one in fields.split(",")}
    return False


class _CiAuth:
    """Own the active gh process while the CI rows are being read."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._closed = False
        self._process: proc.ProcId | None = None
        #: The `gh auth status` command `logged_in` read last.
        self.argv: list[str] = ["gh", "auth", "status", "--active"]

    @cached_property
    def logged_in(self) -> bool | None:
        from .gitreads import git_env

        def remember(process: proc.ProcId) -> None:
            with self._lock:
                if self._closed:
                    # A refusal in this callback makes proc.run end the tree.
                    raise OSError("the doctor stopped waiting for CI")
                self._process = process

        with self._lock:
            if self._closed:
                return False
        env = git_env()
        host = env.get(gh_auth.GH_HOST_ENV)
        # The active account alone, on the host CI is read from when it is set: gh
        # exits 1 when any stored account is invalid, an inactive one included.
        active = ["gh", "auth", "status", "--active", *(["--hostname", host] if host else [])]
        # A gh older than --active refuses the flag, and is read as it always was.
        for argv in (active, [word for word in active if word != "--active"]):
            if gh_auth.locked(argv, env=env):
                return None
            try:
                done = proc.run(argv, timeout_s=AUTH_TIMEOUT_S,
                                stdin_data="", env=env, on_start=remember,
                                end_leftovers=True, grace_s=0)
            except (OSError, subprocess.TimeoutExpired):
                return False
            finally:
                with self._lock:
                    self._process = None
            if done.returncode == 0 or "unknown flag: --active" not in (done.stderr or ""):
                break
        self.argv = argv
        return done.returncode == 0

    def close(self) -> None:
        with self._lock:
            self._closed = True
            process, self._process = self._process, None
        if process is not None:
            proc.end_tree(process, grace_s=0, reap=False)


# -- finish locks --------------------------------------------------------------------------

def _locks() -> Iterator[Row]:
    from . import finish_lock
    from . import settings as own
    from .gitreads import GitError

    try:
        settings = own.load()
    except config.ConfigError:
        settings = None
    old, read = [], 0
    for key, root in folders.roots():
        if not root.is_dir():
            continue
        named = [] if settings is None else [own.build_setting(settings, key, "lock_ref")]
        try:
            found = finish_lock.stale(root, [one for one in named if one])
        except GitError:
            continue
        read += 1
        old += [(key, one) for one in found]
    for key, one in old:
        hours = one.holder.age_s() / 3600
        yield Row(MODULE, f"finish lock {key} {one.ref}", "warn",
                  f"held for {hours:.1f} hours, longer than finish takes, by "
                  f"{one.holder.shown}",
                  problem="A build finish has held its lock for over an hour",
                  fix_words="Ask the holder whether their finish is still running. "
                  "Once it has stopped, clear the lock with "
                  + pasted_line(["git", "-C", str(one.root), "update-ref", "-d", one.ref, one.oid]))
    if not old:
        yield Row(MODULE, "finish locks", "ok",
                  f"no finish lock older than an hour in the {read} "
                  f"repo{'' if read == 1 else 's'} read")


# -- the check lock ----------------------------------------------------------------------

def _check_lock() -> Row:
    from . import check_line, checking
    from . import settings as own

    try:
        settings = own.load()
    except config.ConfigError:
        settings = {}  # the settings' own row says what is wrong with them
    limits = checking.lock_limits(settings)
    pressure_problem = None
    if limits.follows_memory:
        try:
            limits = replace(limits, pressure_max=own.core_pressure_max())
        except config.ConfigError as exc:
            pressure_problem = str(exc)
            limits = replace(limits, pressure_problem=pressure_problem)
    at_once = limits.at_once
    path = checking.lock_file()
    now_s = time.time()
    places = check_line.places(path, at_once)
    by, _window = check_line.line_order(path, limits.between_checks_s)
    line = sorted((one for one in check_line.tickets(path) if not one.dead), key=by)
    away = [one for one in check_line.away_tickets(path) if not one.dead]
    waiting = f"{len(line)} waiting" + (": " + "; ".join(
        f"{number}. {_waiter(one)}" for number, one in enumerate(line, 1)) if line else "")
    placed = (f"{len(away)} placed away: " + "; ".join(
        f"{one.fields.get(write.ROUND)} {one.fields.get('stage')} on "
        f"{one.fields.get('accepted_lane')}" for one in away)) if away else ""
    warnings, parts, held = [], [], []
    for k in places:
        place = _place(check_line.slot_path(path, k), k, now_s)
        if len(places) == 1:
            parts.append(place.detail)
            warning = place.warning
        else:
            label = (f"check lock {k}" if limits.follows_memory
                     else f"check lock {k} of {at_once}" if k <= at_once
                     else f"check lock {k}, above check_lock.at_once")
            parts.append(f"{label}: {place.detail}")
            warning = (replace(place.warning, detail=f"{label}: {place.warning.detail}")
                       if place.warning is not None else None)
        if warning is not None:
            warnings.append(warning)
        if place.held is not None:
            held.append(place.held)
    for one in line:
        if one.stale(now_s):
            untouched = int(now_s - one.touched_s)
            pid = one.fields.get("pid")
            warnings.append(_CheckWarning(
                "The check queue is skipping a ticket that stopped updating",
                f"the ticket of pid {pid} has not been touched for {untouched} s, "
                "so it is passed over",
                f"Resume process {pid} to restore its place in line, or end it"))
    detail = "; ".join([*parts, waiting, *([placed] if placed else [])])
    first = check_line.front(path, held, limits)
    for more in (_limits_words(limits, held, path=path,
                               line=[] if first.ticket is None else [first.ticket],
                               pressure_problem=pressure_problem),
                 _waiting_words(first)):
        if more:
            detail = f"{detail}; {more}"
    if warnings:
        problems = {one.problem for one in warnings}
        problem = (warnings[0].problem if len(problems) == 1 else
                   "Several problems affect running or waiting checks")
        return Row(MODULE, "check lock", "warn",
                   f"{detail}; " + "; ".join(one.detail for one in warnings),
                   problem=problem, fix_words=". ".join(one.fix_words for one in warnings))
    return Row(MODULE, "check lock", "ok", detail)


@dataclass(frozen=True)
class _CheckWarning:
    problem: str
    detail: str
    fix_words: str


@dataclass(frozen=True)
class _Place:
    """A check lock place, with its warning if any and its holder when taken."""

    detail: str
    warning: _CheckWarning | None = None
    held: object = None


def _place(path: Path, k: int, now_s: float) -> _Place:
    """One place of the check lock, whose lock file is `path`, read without taking its
    lock: its live holder, an orphan's run, a live process holding it with no holder
    record, or free."""
    from . import check_line

    found = check_line.holder(path)
    if found is not None:
        warning = None
        if check_line.quiet(found, now_s):
            output = found.get("output") or "no output file named"
            warning = _CheckWarning(
                "A running check has gone quiet and may be stuck",
                "it may be hung",
                f"Inspect process {found.get('pid')} and its output ({output}). "
                "If it is stuck, end it to free the place for the next check")
        return _Place(f"held by {_holder_words(found)}; {_output_words(found, now_s)}",
                      warning, check_line.Held(k, found))
    gone = check_line.orphan(path)
    if gone is not None:
        run = (f"pid {gone['run_pid']}" if gone.get("run_pid") is not None
               else f"the processes carrying its tag {gone.get('run_tag')}")
        return _Place(
            f"its holder, pid {gone.get('pid')} ({check_line.run_name(gone)}), "
            f"is gone, but its run still runs, so it stays taken",
            _CheckWarning(
                "A check is still running and holding its place after its owner exited",
                f"the run of a gone holder still runs: {run}",
                f"Inspect {run} ({check_line.run_name(gone)}). If the check is stuck, "
                "end all its processes to free the place"),
            check_line.Held(k, gone, orphan=True))
    pid = check_line.lock_pid(path)
    if pid is not None and proc.identity(pid) is not None:
        return _Place(f"held by pid {pid}, which wrote no holder record",
                      _CheckWarning(
                          "A process holds a place in the check queue without identifying its run",
                          "a check that keeps no holder record holds it",
                          f"Inspect process {pid}. The lock is released when that process exits"),
                      check_line.Held(k, None))
    # No pid, or the process died holding it, so the system freed the lock.
    return _Place("free")


def _whole(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _limits_words(limits, held, *, path, line,
                  pressure_problem: str | None = None) -> str:
    """The measure expected peaks are read in, while any limit reads them
    (`_measure_words`); whether the number of places follows memory
    (`check_lock.by_memory`), with the
    memory pressure limit's reading against its figure (`_pressure_words`), the
    test-worker budget's reading against its figure (`check_lock.workers_max`), and the
    free disk's against its figure (`check_lock.disk_need_mib`, `_disk_words`), or that
    each is not read; nothing while all are off. `pressure_problem` is why the core's
    config, which holds the pressure figure, can't be read."""
    from . import check_line

    said = []
    if limits.need_mib > 0 and (limits.reserve_growth or limits.by_package
                                or limits.follows_memory):
        said.append(_measure_words(path))
    if limits.follows_memory:
        said.append("places follow memory (check_lock.by_memory): check_lock.at_once is "
                    "not read and the room for the running checks to grow is always kept; "
                    + _pressure_words(limits, pressure_problem))
    elif limits.by_memory:
        said.append("check_lock.by_memory is on but not read while check_lock.need_mib "
                    "is 0")
    if limits.workers_max > 0 and (limits.follows_memory or limits.at_once > 1):
        declared = [one.workers for one in held]
        every = check_line.cpu_count() if None in declared else 0
        in_use = sum(every if one is None else one for one in declared)
        said.append(f"test workers: {in_use} of {limits.workers_max} in use "
                    "(check_lock.workers_max)")
    elif limits.workers_max > 0:
        said.append("check_lock.workers_max is not read while one run holds the lock at "
                    "a time")
    if limits.disk_need_mib > 0 and (limits.follows_memory or limits.at_once > 1):
        said.append(_disk_words(path, line, held, limits.disk_need_mib))
    elif limits.disk_need_mib > 0:
        said.append("check_lock.disk_need_mib is not read while one run holds the lock at "
                    "a time")
    return "; ".join(said)


def _measure_words(path) -> str:
    """The measure the expected peaks are read in on this system, and their file."""
    from . import check_line

    measure = check_line.system_measure()
    how = ("PSS, each page counted once" if measure == check_line.PSS
           else "RSS, a shared page counted once per process")
    return (f"expected peaks are read in {how} "
            f"({check_line.peaks_file(path, measure).name})")


def _disk_words(path, line, held, need_mib: int) -> str:
    """The free disk against `check_lock.disk_need_mib`: where the first in `line` runs
    (its ticket's `cwd`), else the lowest of where the `held` places' runs run, read as
    `check_line.disk_reader` reads it; or that no run names a folder to read now."""
    from . import check_line

    records = ([line[0].fields] if line else
               [one.record for one in held if one.record is not None])
    roots = sorted({root for record in records
                    if isinstance(root := record.get("cwd"), str) and root})
    figure = f"a check needs {check_line.gib(need_mib)} (check_lock.disk_need_mib)"
    if not roots:
        return f"disk: no run waits or holds a place with a folder to read; {figure}"
    try:
        free = min(check_line.disk_reader(path, {"cwd": root})() for root in roots)
    except OSError as exc:
        return f"disk: can't be read ({exc}); {figure}"
    where = "where the first in line runs" if line else "where the running checks run"
    return f"disk: {check_line.gib(free)} free {where}, {figure}"


#: Where the pressure limit's figure is, in the core's config.
_PRESSURE_KEY = "the core's memory_gate.psi_some_avg60_max"


def _pressure_words(limits, problem: str | None) -> str:
    """The memory pressure limit while places follow memory: the core memory gate's
    reading against its figure, or why it is not read."""
    from . import check_line

    if problem is not None:
        return (f"the memory pressure limit is not read: the core's config can't be read "
                f"({problem}), so a run that has read no figure starts beside no others")
    if limits.pressure_max <= 0:
        return f"no memory pressure limit is read ({_PRESSURE_KEY} is 0)"
    figure = f"{limits.pressure_max:.1f}"
    try:
        found = check_line.pressure_now()
    except (OSError, ValueError) as exc:
        return (f"memory pressure can't be read ({exc}), so no run starts beside others "
                f"(at most {figure}, {_PRESSURE_KEY})")
    if found is None:
        where = "this kernel" if sys.platform.startswith("linux") else "this system"
        return (f"memory pressure is not read: the core memory gate reads none on {where}, "
                f"so its limit ({figure}, {_PRESSURE_KEY}) passes")
    against = " over" if found > limits.pressure_max else ", at most"
    return f"memory pressure {found:.1f}{against} {figure} ({_PRESSURE_KEY})"


def _waiting_words(first) -> str:
    """What holds the first in line, `first` (`check_line.front`, as the line's own poll
    reads it): the window after a whole check; because it or a holder must run alone,
    who; for memory, the reading, the room kept for the running checks to grow when the
    limits reserve it (or places follow memory), and the need, its own (its estimate or
    its declared figure) when the limits give it one; for test workers, those in use,
    the budget and its own; for memory pressure, the reading and the figure; for disk,
    the free disk where it runs and the figure; the gate before any start
    (`check_line.gate_words`); as it reads them now. Else nothing."""
    from . import check_line

    if first.window is not None:
        return f"the first in line is a whole check {check_line.window_words(first.window)}"
    decision = first.decision
    if decision is None or decision.k is not None:
        return ""
    if decision.reason == "alone":
        return f"the first in line waits: {check_line.alone_words(decision, whose='it')}"
    if decision.reason == "memory":
        return f"the first in line waits for memory: {check_line.memory_words(decision)}"
    if decision.reason == "workers":
        return ("the first in line waits for test workers: "
                f"{check_line.workers_words(decision, whose='its')}")
    if decision.reason == "pressure":
        return ("the first in line waits for memory pressure: "
                f"{check_line.pressure_words(decision)}")
    if decision.reason == "disk":
        return f"the first in line waits for disk: {check_line.disk_words(decision)}"
    if decision.reason in ("floor", "load", "spacing"):
        return ("the first in line is held by the gate before any start: "
                f"{check_line.gate_words(decision)}")
    return ""


def _origin(found) -> str:
    """Where a holder or waiter came from, when another machine sent its run."""
    return f", from {found.get('from_host')}" if found.get("from_host") else ""


def _held_words(found) -> str:
    """The round and stage a holder names, or a held command's name, its repo, the machine
    it came from, and for how long it has held its place."""
    from . import check_line

    picked = found.get("pick")
    pick = (f", pick {', '.join(str(one) for one in picked) or 'no packages'}"
            if isinstance(picked, list) else "")
    alone = ", runs alone" if found.get("alone") is True else ""
    return (f"({check_line.run_name(found)}, repo {found.get('repo')}"
            f"{pick}{alone}{_origin(found)}) for {check_line.age(found.get('since'))}")


def _holder_words(found) -> str:
    return f"pid {found.get('pid')} {_held_words(found)}"


def _waiter(ticket) -> str:
    from . import check_line

    fields = ticket.fields
    came = f" from {fields.get('from_host')}" if fields.get("from_host") else ""
    elsewhere = ""
    if not check_line.takes_here(ticket):
        lanes = ", ".join(check_line.lane_names(ticket))
        elsewhere = f", not for this machine ({f'lanes {lanes}' if lanes else 'no place'} now)"
    if fields.get(check_line.FOR_CLOUD) is True:
        elsewhere += ", waits for a place in its project's cloud"
    return (f"pid {fields.get('pid')} {check_line.run_name(fields)}{came} "
            f"for {check_line.age(fields.get('since'))}{elsewhere}")


def _output_stat(found) -> os.stat_result | None:
    try:
        return os.stat(found["output"])
    except (KeyError, TypeError, OSError):
        return None


def _output_words(found, now_s: float) -> str:
    from . import check_line

    if found.get("step") == check_line.HOLD_STEP and found.get("output") is None:
        return "its output is its caller's own"
    seen = _output_stat(found)
    if seen is None:
        return "its output is not there yet"
    name = os.path.basename(str(found["output"]))
    return (f"its output {name}, {_size(seen.st_size)}, last written "
            f"{_ago(now_s - seen.st_mtime)} ago")


def _size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _ago(gone_s: float) -> str:
    gone_s = max(gone_s, 0.0)
    return f"{int(gone_s)} s" if gone_s < 120 else f"{int(gone_s // 60)} min"


# -- lanes ---------------------------------------------------------------------------------

class _Asked[T]:
    """One row being worked out in a thread of its own. A daemon thread: the doctor's end
    doesn't wait for it."""

    def __init__(self, name: str, work: Callable[[], T]):
        self.name = name
        self._out: list[T | Exception] = []

        def run() -> None:
            found: T | Exception
            try:
                try:
                    found = work()
                except UnfencedTest:
                    raise
                except Exception as exc:
                    found = exc
            except UnfencedTest as exc:
                # Pass the fence refusal across the thread boundary to the row reader.
                found = exc
            self._out.append(found)

        self._thread = threading.Thread(target=run, daemon=True, name=f"rounds-doctor {name}")
        self._thread.start()

    def answered(self, until: float) -> bool:
        """Wait up to `until` for an answer and report whether one is there."""
        if not self._out:
            self._thread.join(max(0.0, until - time.monotonic()))
        return bool(self._out)

    def succeeded(self) -> bool:
        """Whether the work returned an answer without raising."""
        return bool(self._out and not isinstance(self._out[0], Exception))

    def row(self) -> T:
        """The row, waited for; raises what working it out raised."""
        if not self._out:
            self._thread.join()
        [found] = self._out
        if isinstance(found, Exception):
            raise found
        return found

    def unanswered(self) -> Row:
        return Row(MODULE, self.name, "warn", "the probe had not answered yet when the "
                   "doctor stopped waiting, so this run can't tell whether the lane works",
                   problem="The lane had not answered when the doctor stopped waiting",
                   fix_words="Try the rounds checks again. If this persists, test SSH to "
                   "the lane's host from this machine",
                   fix_command=["moxi", "doctor", MODULE])


def _as_they_answer(asked: list[_Asked[Row]], scan: _Asked[Row | None] | None,
                   deadline: float) -> Iterator[Row]:
    """Read ready rows and stop waiting for lanes and the scan at `deadline`."""
    left = list(asked)
    while left:
        # A scan error is raised after the lane rows.
        if scan is not None and scan.succeeded():
            row = scan.row()
            if row is not None:
                yield row
            scan = None
        now = time.monotonic()
        if now >= deadline:
            for one in left:
                yield one.row() if one.answered(deadline) else one.unanswered()
            break
        done = [one for one in left if one.answered(now)]
        for one in done:
            yield one.row()
        left = [one for one in left if one not in done]
        if left and not done:
            left[0].answered(min(deadline, time.monotonic() + 0.1))
    if scan is not None:
        row = scan.row() if scan.answered(deadline) else _leftovers_late()
        if row is not None:
            yield row


def _ask_lanes() -> list[_Asked[Row]]:
    """Every lane a project names, asked side by side, in the order they are named; one
    `lanes` row in their place where machines isn't installed."""
    from . import settings as own

    try:
        settings = own.load()
    except config.ConfigError:
        # The settings' own row says what is wrong with them.
        return []
    named = _named_lanes(settings)
    if named and own.machines_api() is None:
        absent = Row(MODULE, "lanes", "warn", "machines isn't installed, so no lane is used "
                     f"(the projects name {', '.join(named)})",
                     problem="Rounds cannot use the configured lanes without the machines module",
                     fix_words="Install the machines module to use the lanes",
                     fix_command=["moxi", "install", "machines"])
        return [_Asked("lanes", lambda: absent)]
    return [_Asked(f"lane {name}", partial(_lane_row, settings, name)) for name in named]


def _lane_row(settings, name: str) -> Row:
    """The lane `name`'s row: why its machine can't be used, else what its probe found."""
    from . import settings as own

    lane = own.lane(settings, name)
    if lane is None:
        reason, fix = own.lane_absent(settings, name) or ("it can't be used", "")
        if reason.startswith("the machines record can't be read: "):
            return Row(MODULE, f"lane {name}", "warn", reason,
                       problem="Rounds could not read the machines record, so it cannot use this lane",
                       fix_words="Check the machines configuration and correct the reported error",
                       fix_command=["moxi", "config", "machines", "check"])
        return Row(MODULE, f"lane {name}", "warn", reason, fix=fix,
                   problem="The lane has no machine that Rounds can use over SSH")
    return _lane(name, lane, _preflights(settings, name))


def _named_lanes(settings) -> list[str]:
    """Every lane a project names, once each, in the order the projects name them."""
    from . import settings as own

    named: list[str] = []
    for repo in settings["projects"]:
        for name in own.project_lanes(settings, repo):
            if name not in named:
                named.append(name)
    return named


def _preflights(settings, name: str) -> dict[str, list[str]]:
    """The preflight lines each project gives the lane `name`, by key, for the projects
    that name it and give any."""
    from . import settings as own

    found = {}
    for repo in settings["projects"]:
        table = own.project_lanes(settings, repo).get(name)
        lines = table.get("preflight") if table is not None else None
        if lines:
            found[repo] = [str(one) for one in lines]
    return found


def _lane(name: str, lane: dict, preflight: dict[str, list[str]]) -> Row:
    """The lane `name`'s row, by the doctor's probe. A project's preflight lines that a
    check got through there lately (`preflight_passes.stands`) are not run again."""
    from . import preflight_passes
    from . import settings as own

    row, machine = f"lane {name}", lane["machine"]
    stands = {repo: at for repo, lines in preflight.items()
              if (at := preflight_passes.stands(name, str(lane["host"]), repo, lines))}
    preflight = {repo: lines for repo, lines in preflight.items() if repo not in stands}
    api = own.machines_api()
    if not api.client_found(machine):
        client = machine.ssh[0]
        fix = api.unreached(machine, error=FileNotFoundError(client)).fix
        return Row(MODULE, row, "warn", f"no ssh client here: {client!r}, the first of "
                   f"the machine {machine.name}'s ssh words, is neither on PATH nor a file, "
                   f"so {lane['host']} can't be reached", fix=fix,
                   problem="Rounds cannot find the SSH client configured for this lane")
    try:
        found = sending.probe(name, lane, preflight)
    except sending.LaneError as exc:
        return Row(MODULE, row, "warn", exc.reason, fix=exc.fix,
                   problem="The lane did not return a usable response to the test over SSH")
    far = str(found.get("host") or lane["host"])
    said = _far_words(far, found)
    differed = _differed(found)
    if differed:
        problem, detail = differed
        return Row(MODULE, row, "warn", "the ssh session here does not carry binary "
                   f"stdin or its end: {detail}; {said}", problem=problem,
                   fix_words=f"Use an SSH client and server for {lane['host']} that pass "
                   "input unchanged and signal its end, or set the client's words with "
                   + pasted_line(["moxi", "machines", "set", machine.name, "--ssh"])
                   + " followed by the SSH command words")
    if not found.get("git"):
        return Row(MODULE, row, "warn", f"no git on {far}, which a lane's run needs there; "
                   f"{said}", problem="Git is missing from the lane's SSH session",
                   fix_words=f"Install Git on {far} and put it on the PATH used by SSH sessions")
    results = found.get("preflight") if isinstance(found.get("preflight"), dict) else {}
    where = (found.get("preflight_where") if isinstance(found.get("preflight_where"), dict)
             else {})
    for repo in preflight:
        failed = results.get(repo, {"reason": "it gave no result for this project's lines"})
        if failed:
            tail = f"; its output ended: {failed['tail']}" if failed.get("tail") else ""
            ran = _ran_words(where.get(repo))
            problem = ("A project's preflight check failed on this lane" if repo in results
                       else "The lane did not report the result of a project's preflight check")
            return Row(MODULE, row, "warn", f"project {repo}'s preflight fails on {far}: "
                       f"{failed.get('reason')}{tail}{'; ' + ran if ran else ''}; {said}",
                       problem=problem,
                       fix_words=f"Fix the reported problem on {far} or correct the preflight "
                       f"line under [projects.{repo}.lanes.{name}]")
    passed = "; ".join(_passed_words(preflight, where) + [
        f"the preflight of {repo} is not run again: a check got through it there at "
        f"{times.near(at)}" for repo, at in stands.items()])
    return Row(MODULE, row, "ok", f"{said}; the probe's {len(sending.PROBE_PAYLOAD)} bytes "
               f"and their end came through{'; ' + passed if passed else ''}")


def _ran_words(where) -> str:
    """Where the probe ran a project's preflight lines, by its answer's `preflight_where`
    for the project (`serving.probe`): in a tree of the lane's newest branch, which holds
    none of the private files a check brings, or in an empty folder, with why. Nothing
    from a far side whose answer doesn't say."""
    if not isinstance(where, dict):
        return ""
    if where.get("tree"):
        return (f"it ran in a tree of its branch {where['tree']} there, which holds none "
                "of the private files a check brings")
    return f"it ran in an empty folder there, as {where.get('why')}"


def _passed_words(preflight: dict[str, list[str]], where: dict) -> list[str]:
    """What the probe's answer says of preflight lines that failed nowhere: each
    project's passes, in a tree of the lane's newest branch when it ran in one; each
    line that exited other than 0 in an empty folder is not tried, since it may need the
    repo's tree. A far side whose answer doesn't say where gives one line for all."""
    if not any(isinstance(where.get(repo), dict) for repo in preflight):
        return [f"the preflight of {', '.join(preflight)} passes there"] if preflight else []
    said = []
    for repo, lines in preflight.items():
        found = where.get(repo)
        if not isinstance(found, dict):
            said.append(f"the preflight of {repo} passes there")
            continue
        if found.get("tree"):
            said.append(f"the preflight of {repo} passes there, in a tree of its branch "
                        f"{found['tree']}")
            continue
        untried = [str(one) for one in found.get("untried") or ()]
        if not untried:
            said.append(f"the preflight of {repo} passes there")
        elif len(untried) < len(lines):
            said.append(f"the other preflight lines of {repo} pass there")
        said += [f"the preflight line {one!r} of {repo} is not tried: it needs the repo's "
                 f"tree, and {found.get('why')}" for one in untried]
    return said


def _differed(found: dict) -> tuple[str, str] | None:
    """How the probe's payload as the far side read it differs from what was sent: its
    length, its bytes, or its end not seen. Return the problem and detail if it differs."""
    import hashlib

    from . import sending

    sent = sending.PROBE_PAYLOAD
    if found.get("length") != len(sent):
        return ("The lane received a different amount of input than SSH sent",
                f"the far side read {found.get('length')} bytes of the {len(sent)} sent")
    if found.get("sha256") != hashlib.sha256(sent).hexdigest():
        return ("The input reached the lane with different bytes than were sent over SSH",
                f"the {len(sent)} bytes the far side read differ from those sent")
    if not found.get("eof"):
        return ("The lane did not see the end of its input over SSH",
                "the far side did not see stdin's end after the payload")
    return None


def _far_words(far: str, found: dict) -> str:
    """What the probe found of the far machine `far`: its version, CPUs, memory, git,
    and its check lock's holders and line."""
    from . import check_line

    lock = found.get("check_lock") if isinstance(found.get("check_lock"), dict) else {}
    holders = [one for one in lock.get("holders") or () if isinstance(one, dict)]
    at_once = lock.get("at_once")
    places = "; ".join(
        (f"place {one.get('check_lock')} of {at_once} " if at_once != 1 else "")
        + f"held {_held_words(one)}" for one in holders) or "free"
    return (f"{far}: version {found.get('version')}, {found.get('cpus')} CPUs, "
            f"{check_line.gib(found.get('available_mib'))} available, "
            f"{found.get('git') or 'no git'}; its check lock: {places}, "
            f"{lock.get('waiting', 0)} waiting")


# -- the legacy drift_ignore ----------------------------------------------------------------

def _legacy() -> Iterator[Row]:
    from . import bookkeeping
    from . import settings as own

    try:
        settings = own.load()
    except config.ConfigError:
        return
    for repo in sorted(settings["projects"]):
        globs = bookkeeping.legacy(settings, repo)
        if globs:
            yield Row(MODULE, f"bookkeeping {repo}", "warn",
                      f"[projects.{repo}] sets {bookkeeping.LEGACY_KEY} "
                      f"({', '.join(globs)}), which is read as more globs of "
                      f"{bookkeeping.KEY}.paths",
                      problem="The project still uses the old setting for bookkeeping file patterns",
                      fix_words=f"Move its patterns to {bookkeeping.KEY}.paths and remove "
                      f"{bookkeeping.LEGACY_KEY}")


# -- private files -------------------------------------------------------------------------

def _private_files() -> Iterator[Row]:
    from . import private_files
    from . import settings as own
    from .gitreads import Git, GitError

    try:
        settings = own.load()
    except config.ConfigError:
        return
    listing = 0
    for key, root in folders.roots():
        entries = private_files.listed(settings, key)
        if not entries:
            continue
        listing += 1
        name = f"private files {key}"
        if not root.is_dir():
            yield Row(MODULE, name, "warn", f"the project's root {root} is not there, so "
                      "its private files can't be read",
                      problem="Rounds cannot read private files because the project root is missing",
                      fix_words="Check the project's configured root in the project list",
                      fix_command=["moxi", "projects", "list"])
            continue
        try:
            found = private_files.doctor_warnings(Git(root), entries)
        except GitError as exc:
            yield Row(MODULE, name, "warn", f"git can't read {root}: {exc.reason}",
                      fix=exc.fix, problem="Git could not check the project's private files")
            continue
        if found:
            yield Row(MODULE, name, "warn", "; ".join(found),
                      problem="The project lists private files that would block commissioning a build",
                      fix_words="Correct the listed private file entries before commissioning a build")
        else:
            yield Row(MODULE, name, "ok",
                      f"{len(entries)} private file{'' if len(entries) == 1 else 's'}, "
                      "each a file the root ignores and does not track")
    if not listing:
        yield Row(MODULE, "private files", "ok", "no project lists a private file")


# -- small fixes -----------------------------------------------------------------------------

def _small_fixes() -> Iterator[Row]:
    from . import small_fixes

    try:
        found = small_fixes.due_unmade()
    except config.ConfigError:
        # The settings' own row says what is wrong with them.
        return
    for one in found:
        yield Row(MODULE, f"small fixes {one.project}", "warn", one.said,
                  problem="Small fixes are due for grouping and the notice timer is off",
                  fix_words="Open the groups of small fixes that are due for this project",
                  fix_command=["moxi", "rounds", "fix", "group", one.project, "--open"])


# -- leftovers -------------------------------------------------------------------------------

def _leftovers_late() -> Row:
    return Row(MODULE, "leftovers", "warn", "the leftovers scan had not finished when "
               "the doctor stopped waiting",
               problem="The leftovers scan had not finished when the doctor stopped waiting",
               fix_words="Try the rounds checks again",
               fix_command=["moxi", "doctor", MODULE])


def _leftovers(readable: Mapping[Path, bool] | None = None, *,
               deadline: float | None = None) -> Row | None:
    from . import settings as own
    from . import sweeping
    from .gitreads import SweepDeadline

    preview_command = ["moxi", "rounds", "drop", "--leftovers"]
    try:
        settings = own.load()
    except config.ConfigError:
        # The settings' own row says what is wrong with them.
        return None
    try:
        swept = sweeping.account(settings=settings, readable=readable or {}, deadline=deadline)
    except SweepDeadline:
        return _leftovers_late()
    except (RoundsError, OSError) as exc:
        return Row(MODULE, "leftovers", "warn", "the sweep's dry run could not read what "
                   f"ended builds left: {getattr(exc, 'reason', exc)}",
                   problem="The sweep could not check for leftovers from ended builds",
                   fix_words="Address the reported error, then retry the sweep in dry-run mode",
                   fix_command=preview_command)
    if swept.clear:
        return Row(MODULE, "leftovers", "ok", "no folder of an ended build is left on this machine")
    lines = swept.lines()
    more = len(lines) - _NAMED
    detail = "; ".join(lines[:_NAMED]) + (f"; and {more} more" if more > 0 else "")
    goes = swept.would_go or any(one.fate == sweeping.WOULD_DELETE
                                 for one in swept.trash)
    if not goes:
        return Row(MODULE, "leftovers", "warn", detail,
                   problem="The sweep found leftovers it cannot safely remove",
                   fix_words="Review the reason the sweep kept each leftover and address it before retrying")
    problem = "The sweep found leftovers to clean up after ended builds"
    remove_command = [*preview_command, "--remove"]
    if swept.armed:
        return Row(MODULE, "leftovers", "warn", detail, problem=problem,
                   fix_words="Remove the leftovers that the sweep can safely clean up",
                   fix_command=remove_command)
    return Row(MODULE, "leftovers", "warn", detail, problem=problem,
               fix_words="The sweep is switched off (sweep.armed is false). The command only "
               "previews what the sweep would remove. To remove the leftovers, set armed = true "
               "under [sweep] in rounds' config and run " + pasted_line(remove_command),
               fix_command=preview_command)


# -- git -----------------------------------------------------------------------------------

def _floor() -> str:
    return ".".join(map(str, GIT_FLOOR))


def git_version() -> tuple[tuple[int, ...] | None, str]:
    """The version of the git on PATH as numbers, and in words what it said: the
    numbers are None when there is no git, or it gave no version."""
    version, detail, _problem = _git_version()
    return version, detail


def _git_version() -> tuple[tuple[int, ...] | None, str, str | None]:
    """Read the version, its detail and the problem if the read failed."""
    from .gitreads import git_env

    answer = core_git.run(None, "version", timeout_s=GIT_TIMEOUT_S, env=git_env())
    if answer.state == core_git.NOT_RUN:
        if isinstance(answer.error, FileNotFoundError):
            return None, "no git is on PATH", "Rounds cannot find Git on PATH"
        return (None, f"the git on PATH can't be run: {answer.error}",
                "Rounds could not start the Git it found on PATH")
    if answer.state == core_git.TIMED_OUT:
        return (None, f"`git version` gave no answer in {GIT_TIMEOUT_S:g} seconds",
                _GIT_VERSION_TIMED_OUT)
    said = " ".join(answer.shown.split())
    found = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", said)
    if not answer.ok or found is None:
        detail = (f"`git version` exited {answer.code} and gave no version"
                  + (f": {said[:80]}" if said else ""))
        return None, detail, "Git did not return a usable version"
    return tuple(int(part) for part in found.groups() if part is not None), said, None


def _git() -> Row:
    version, said, problem = _git_version()
    install = f"Install Git {_floor()} or later and put it first on PATH"
    if version is None:
        assert problem is not None
        detail = f"{said}; rounds needs git {_floor()} or later"
        if problem == _GIT_VERSION_TIMED_OUT:
            return Row(MODULE, "git", "fail", detail, problem=problem,
                       fix_words="Try the rounds checks again. If Git still takes too long, "
                       "check the Git executable on PATH",
                       fix_command=["moxi", "doctor", "rounds"])
        return Row(MODULE, "git", "fail", detail, problem=problem, fix_words=install)
    if version[:2] < GIT_FLOOR:
        return Row(MODULE, "git", "fail",
                   f"{said}, which is older than {_floor()}: rounds removes a build's "
                   "worktree with `git worktree remove`, which that git does not have",
                   problem="This version of Git is too old for Rounds to remove build worktrees",
                   fix_words=install)
    trial_projects = _trial_projects()
    if trial_projects and version[:2] < trial.GIT_NEEDED:
        return Row(MODULE, "git", "warn",
                   f"{said}, which is older than {trial.needed()}: the drift gate of "
                   f"{', '.join(trial_projects)} needs that git for its trial merge, and "
                   "with none read each drift re-check, and each meeting of bookkeeping "
                   "files, merges the target as before",
                   problem="This version of Git is too old to try a merge without changing the build branch",
                   fix_words=f"Install Git {trial.needed()} or later and put it first on PATH")
    return Row(MODULE, "git", "ok", f"{said}, which is {_floor()} or later")


def _trial_projects() -> list[str]:
    """The projects whose drift gate reads a trial merge, sorted: those whose
    `drift_merge` is `"on_conflict"`, and the queue projects that list bookkeeping files;
    none where the settings can't be read (their own row says why)."""
    from . import bookkeeping
    from . import settings as own

    try:
        settings = own.load()
    except config.ConfigError:
        return []

    def reads_trial(repo: str, table: dict) -> bool:
        if table.get("drift_merge") == own.DRIFT_MERGE_ON_CONFLICT:
            return True
        listed = bookkeeping.table(settings, repo)
        return (own.build_setting(settings, repo, "land") == own.LAND_QUEUE
                and bool(listed["paths"] or listed["version_only"]))

    return sorted(repo for repo, table in settings["projects"].items()
                  if isinstance(table, dict) and reads_trial(repo, table))


# -- the rounds folders ----------------------------------------------------------------------

def _round_dirs(resolved: int, unresolved: list) -> Iterator[Row]:
    if not unresolved:
        yield Row(MODULE, "rounds folders", "ok",
                  f"the rounds folder of each of {resolved} "
                  f"project{'' if resolved == 1 else 's'} can be worked out")
        return
    for error in unresolved:
        problem = ("Two projects share a rounds folder, so Rounds cannot use it"
                   if isinstance(error, SharedFolder)
                   else "Rounds could not determine which folder holds the project's rounds")
        yield Row(MODULE, f"rounds folder {error.project}", "warn", error.reason,
                  fix=error.fix, problem=problem)


# -- the logs --------------------------------------------------------------------------------

def _logs(homes: list[folders.Home], readable: dict[Path, bool]) -> Iterator[Row]:
    """The log rows; adds each round's log that reads as one to `readable`, with whether
    the round has ended."""
    count, bad = 0, False
    for home in homes:
        try:
            found = [index.read(home.project, home.rounds_dir),
                     *index.rounds(home.project, home.rounds_dir)]
        except OSError as exc:
            bad = True
            yield Row(MODULE, f"log {home.project}", "fail",
                      f"the logs of {home.project} in {home.rounds_dir} can't be read: "
                      f"{exc}",
                      problem="Rounds could not open a project's logs",
                      fix_words="Give your account read access to the rounds folder and its files")
            continue
        for summary in found:
            count += 1
            if summary.unreadable is not None:
                bad = True
                problem = ("This log uses a format this version of Rounds cannot read"
                           if isinstance(summary.unreadable, TooNew)
                           else "Rounds cannot read this log to tell where the work stands")
                yield Row(MODULE, f"log {summary.name}", "fail",
                          summary.unreadable.reason, fix=summary.unreadable.fix,
                          problem=problem)
            elif summary.slug is not None:
                readable[log.round_log(summary.log_dir)] = summary.ended is not None
    if not bad:
        yield Row(MODULE, "logs", "ok",
                  f"every log of {len(homes)} project{'' if len(homes) == 1 else 's'} "
                  "can be read")


# -- the index -------------------------------------------------------------------------------

def _index(homes: list[folders.Home]) -> Row:
    where = paths.index_file()
    try:
        size = os.path.getsize(where)
    except OSError:
        size = 0
    if size == 0:
        return Row(MODULE, "index", "ok",
                   f"no index yet at {where}: the first write makes it, and until "
                   "then every read answers from the logs")
    if not index.usable():
        return Row(MODULE, "index", "warn",
                   f"{where} is not an index this version of moxi-rounds reads, so "
                   "every read answers from the logs",
                   problem="Rounds cannot use the index and is reading from the logs",
                   fix_words="Refresh the index from the logs. If a newer version wrote the "
                   "index, upgrade moxi-rounds",
                   fix_command=_REBUILD)
    try:
        compared = index.compared(homes, newest=WHOLE_LOGS)
    except (OSError, sqlite3.Error, store.StoreError) as exc:
        return Row(MODULE, "index", "warn",
                   f"the index can't be held against the logs: {exc}",
                   problem="Rounds could not compare the index with the logs",
                   fix_words="Address the reported error, then refresh the index from the logs",
                   fix_command=_REBUILD)
    differ = compared.differ
    if not differ:
        if compared.whole < compared.logs:
            return Row(MODULE, "index", "ok",
                       f"{where} was made from the {compared.logs} logs as they are now, "
                       f"and says what the {compared.whole} written last say")
        return Row(MODULE, "index", "ok", f"{where} says what the logs say")
    named = "; ".join(f"{one.name} {one.problem}" for one in differ[:_NAMED])
    more = f"; and {len(differ) - _NAMED} more" if len(differ) > _NAMED else ""
    return Row(MODULE, "index", "warn",
               f"the index differs from the logs on {len(differ)} "
               f"log{'' if len(differ) == 1 else 's'}: {named}{more}",
               problem="The index disagrees with the logs",
               fix_words="Refresh the index from the logs", fix_command=_REBUILD)


__all__ = ["MODULE", "GIT_FLOOR", "GIT_TIMEOUT_S", "rows", "git_version"]
