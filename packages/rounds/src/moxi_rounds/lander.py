"""The lander: the one process per repo that lands a queue project's queued builds.

**One per repo.** The lander is `moxi rounds land --repo KEY` (`run`). It holds the
repo's lander lock, a lock on `lander.lock` in the repo's queue folder
(`queue_file.queue_dir`), for as long as it works. A second lander finds the lock held
and exits at once; a dead lander's lock frees itself, since the system frees a lock with
the process that held it. A lander waits up to `TAKE_S` for the lock, so a command that
only looks whether one runs (`held`, which takes the lock and frees it at once) never
makes a starting lander exit.

**Who starts it.** `finish` starts one every time a build joins, and the extra ones exit
on the lock. `moxi rounds next` and `moxi rounds queue` start one when something keeps a
lander (`settled`) and no lander holds the lock, and say they did (`ensure`), so a lander that died (a crash, a
reboot) is replaced by the next of these commands, not only by the next `finish`. Neither
records anything for it. The doctor starts none: it only reads, and names `moxi rounds
queue --repo KEY` as the fix for a member that waits with no lander.

**How it is started** (`start`): in a transient user unit (`systemd-run --user
--collect`), so it leaves the starting session's process group and cgroup and does not
end with the builder's session; where that can't be run, detached from the caller with no
shell between (`moxi.proc.spawn(..., detached=True)`: a session of its own on POSIX, a
detached process outside the caller's job on Windows), its output appended to its log by
the core. Either way it runs the interpreter that started it, `python -m moxi rounds
land --repo KEY`, in the repo's root, with the starter's `PATH`, `HOME`, git's and gh's
credentials (`SSH_AUTH_SOCK`, `GH_TOKEN`, `GITHUB_TOKEN`, `GH_CONFIG_DIR`), the XDG
roots, the temporary folder (`TMPDIR`, `TEMP`, `TMP`) and every `MOXI_` variable
(`ENV_KEPT`, `KEPT_PREFIX`) except `MOXI_ROUNDS_QUIET_TICKET`, since a user unit starts
from the user manager's environment and not the caller's. Its output goes to `lander.log`
in the repo's queue folder.

**When it exits** (`run`): when `settled` says nothing keeps it: no member waits, no
batch runs, no message comms could not take is still being tried, and no head is still
owed a read (`batching.owed_heads`): one the lander pushed for a full run, or one whose
full run it read going, such as a nightly run at the target's head. A pushed head is
read or given up within one full run, or two `batching.ABSENT_S` windows after its
pushes; one read going is read until its run ends, also after the target moved, until
its read says no run is there, or until a newer full run is read first. A red batch waiting on a given-up `M` is a
running batch, so the lander stays until a run there is read (pushed by hand) or the
target moves; the director was told when `M` was given up. To exit it
releases the lock, then reads the queue again: if a member waits and the lock is free,
it takes the lock again and goes on. A `finish` that appends after that read starts its
own lander, which finds the lock free. So while a member waits, a lander
runs, or the next command that reads the queue starts one.

Each pass of its loop is `step`, run every `POLL_S` while it holds the lock.

**A pass that fails.** One turn of the loop is the pass (rounds' config, then the pass
itself, `batching.step`) and the read of the queue file after it that decides whether
to go on. Any fault in it but the test fence's is a failed pass, kept in the lander's
record (`pass_record`, the loop `pass_record.lander_loop(repo)`) at the step it failed
at (`batching.CONFIG_STEP`, `batching.PASS_STEP`, `READ_STEP`, or a step the pass names
itself); the lander stays, and tries again at the next turn. So a line of the queue file
that can't be read is counted, not the end of the process; nor is the read of the queue
file again after the lock's release. The lander never pauses the queue for it. At the
third failed pass in a row the queue owner and the project's director are told once
(`batching.pass_telling`), and once when the failed step goes through again. A pass
that only met a busy round lock or an install update changes nothing, and a pass a
killed lander never ended counts one, and a later pass that gets through the step
pass ends that streak. When nothing keeps the lander, its record is
cleared. For its
whole run it keeps the queue file's parsed events (`queue_file.kept`), so each pass
parses only what was appended since the last one.
The lander reads the install's source record when it starts. Before each pass it writes
its quiet-gate ticket, reads pending and the record, and passes the ticket to every
command the pass starts. If an update is live or the record changed, it removes the
ticket, releases the lander lock, waits for the update to clear, starts its successor
through `ensure`, and exits; a carry's check of its own it reads first, as below. A
successful pass removes its ticket before the next wait.

**A carry's check** runs in a thread of the lander, beside its passes
(`batching._Pass.start_carry`), in the carry worktree `batching.CARRY_PLACE`, its tag in that
worktree's git folder; each pass reads its end first. It holds a quiet ticket of its own
until a pass has read its end, so an install update waits for the check and for its
result. A lander that a waiting update holds back while such a check is unread keeps its
lock, waits for the check, records its result and lands nothing
(`batching.read_carry`), then stops as above; its successor lands a carried merge from
that record. Where the install's record itself changed, the check is given up
(`batching.release_carry`). When the lander ends while the check runs (a crash, a
kill, a restart), the thread ends with it. In a transient unit
systemd ends the check's processes with the unit; started detached, they run on with no
limit, holding their place in the machine's check line. The next lander's first pass
finds the `carry check` with no end and no check of its own (`batching._Pass.sweep_carry`):
it ends every process carrying the tag and says so once in `lander.log`, records the
killed run's end (`carry check ended`), which counts nothing, and the batch is carried
again as if it had not been. A process it can't end holds that batch's carry, said once
and named in that record, and no check starts until it has ended.

**A batch's local check** (`ci.local`) runs in a thread of the lander too, beside its
passes (`batching._Pass.start_local_check`), in its own worktree
`batching.LOCAL_PLACE`, under a quiet ticket of its own; only its batch waits for it. One
run of the lander is in the machine's check line at a time. Once an update holds the
lander back, before anything else, and while it still holds the lander lock, a check
that has ended is read and one still in the line is ended, its end recorded and its
ticket gone (`batching.release_local`), so the update waits for that end only and not for
a place in a full line; the successor starts the check anew.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from moxi import files, proc

from . import batching, folders, pass_record, queue_file, quiet, telling
from . import settings as own
from .errors import UnfencedTest

#: The lander lock's file and the lander's log, in the repo's queue folder.
LOCK_FILE = "lander.lock"
LOG_FILE = "lander.log"
#: How long a lander waits for its lock before it takes another lander to hold it.
TAKE_S = 2.0
#: How long a lander waits between two passes, in seconds.
POLL_S = 60.0
#: The step of a pass its record names for the read of the queue file after it.
READ_STEP = "read"
#: The variables a lander is started with besides every `MOXI_` one: what finds the
#: tools, the account's folders, the temporary folder, and git's and gh's credentials.
ENV_KEPT = ("PATH", "HOME", "USER", "LANG", "SSH_AUTH_SOCK", "GH_TOKEN", "GITHUB_TOKEN",
            "GH_CONFIG_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
            "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "VIRTUAL_ENV", "TMPDIR", "TEMP", "TMP")
KEPT_PREFIX = "MOXI_"
_TEMP_ENVS = ("TMPDIR", "TEMP", "TMP")


def lock_file(repo: str, env=None) -> Path:
    return queue_file.queue_dir(repo, env) / LOCK_FILE


def log_file(repo: str, env=None) -> Path:
    return queue_file.queue_dir(repo, env) / LOG_FILE


@contextmanager
def holding(repo: str, *, timeout_s: float = TAKE_S, env=None):
    """Hold the repo's lander lock for the block; yields False, holding nothing, when
    another process holds it past `timeout_s`."""
    path = lock_file(repo, env)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with files.lock(path, timeout_s=timeout_s):
            yield True
            return
    except files.LockTimeout:
        pass
    yield False


def held(repo: str, env=None) -> bool:
    """Whether a lander holds the repo's lock now. Takes the lock and frees it at once
    when it is free, which a starting lander waits out (`TAKE_S`)."""
    with holding(repo, timeout_s=0, env=env) as taken:
        return not taken


def holds(repo: str, env=None) -> bool:
    """Whether this process holds the repo's lander lock: the lock is held, and the pid
    its file names is this process's."""
    path = lock_file(repo, env)
    if not files.lock_held(path):
        return False
    try:
        first = path.read_text(encoding="utf-8").split()
    except OSError:
        return False
    return bool(first) and first[0] == str(os.getpid())


def seen_running(repo: str, env=None) -> bool:
    """Whether a lander seems to run, read without taking the lock: the pid the lock
    file holds is a live process running `moxi rounds land`. The doctor reads this."""
    import psutil

    try:
        first = lock_file(repo, env).read_text(encoding="utf-8").split()
    except OSError:
        return False
    if not first or not first[0].isdigit():
        return False
    try:
        return "land" in psutil.Process(int(first[0])).cmdline()
    except (psutil.Error, OSError, SystemError):
        return False


def lander_env(env=None) -> dict[str, str]:
    """The environment a lander is started with: `ENV_KEPT` and every `MOXI_` variable
    of `env` (the process's own when left out), except the quiet ticket of the process
    that starts it. Each lander pass takes its own ticket."""
    source = os.environ if env is None else env
    return {key: value for key, value in source.items()
            if (key in ENV_KEPT or key.startswith(KEPT_PREFIX))
            and key != quiet.TICKET_ENV}


def _drop_missing_temp(env=None) -> tuple[str, ...]:
    """Drop temporary-folder variables whose folders are gone and reset Python's
    cached choice. The dropped variable names, in temporary-folder lookup order."""
    source = os.environ if env is None else env
    dropped = []
    for key in _TEMP_ENVS:
        value = source.get(key)
        if value and not Path(value).is_dir():
            source.pop(key, None)
            dropped.append(key)
    if dropped:
        tempfile.tempdir = None
    return tuple(dropped)


def argv(repo: str) -> list[str]:
    """What runs the lander for `repo`, under the interpreter running now."""
    return [sys.executable, "-P", "-m", "moxi", "rounds", "land", "--repo", repo]


@dataclass(frozen=True)
class Started:
    """How a lander was started: `how` is "unit" (a transient user unit, `unit` its
    name) or "session" (a new session), and `log` the file it writes to."""

    how: str
    log: Path
    unit: str | None = None


def start(repo: str, *, env=None, spawn: Callable[[list[str], dict], None] | None = None,
          ) -> Started:
    """Start a lander for `repo`, which exits at once when another holds the lock. `env`
    is the environment the lander's is drawn from (`lander_env`), the process's own when
    left out. `spawn(argv, env)` stands in for the start of the process, for a test."""
    _key, root = folders.root(repo)
    run_env = lander_env(env)
    log = log_file(repo)
    log.parent.mkdir(parents=True, exist_ok=True)
    command = argv(repo)
    if spawn is not None:
        spawn(command, run_env)
        return Started("session", log)
    unit = f"moxi-rounds-lander-{repo}-{os.getpid()}-{int(time.time())}"
    systemd_run = shutil.which("systemd-run")
    if systemd_run is not None:
        unit_argv = [systemd_run, "--user", "--collect", "--quiet", f"--unit={unit}",
                     f"--working-directory={root}",
                     f"--property=StandardOutput=append:{log}",
                     f"--property=StandardError=append:{log}",
                     *(f"--setenv={key}={value}" for key, value in run_env.items()),
                     *command]
        try:
            done = subprocess.run(unit_argv, stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError):
            done = None
        if done is not None and done.returncode == 0:
            return Started("unit", log, unit)
    proc.spawn(command, detached=True, output=log, cwd=root, env=run_env)
    return Started("session", log)


def ensure(repo: str, *, env=None, spawn=None) -> Started | None:
    """Start a lander for `repo` when something keeps one (`settled`) and none holds
    the lock; what was started, None when nothing was."""
    if settled(repo, queue_file.read(repo, env)) or held(repo, env):
        return None
    return start(repo, env=env, spawn=spawn)


def queue_repos(settings=None) -> list[str]:
    """Every project the settings make a queue project, by its key."""
    settings = own.load() if settings is None else settings
    return [name for name in settings["projects"]
            if own.build_setting(settings, name, "land") == own.LAND_QUEUE]


# -- the run -----------------------------------------------------------------------------

def settled(repo: str, queue: queue_file.Queue, *, env=None) -> bool:
    """Whether nothing keeps the lander: no member waits that may be taken (one at the
    level that never runs keeps none, `Queue.live`), no batch runs (one whose
    members all left runs until the lander ends it), no message comms could not take is
    still being tried by the shared teller (`telling.trying`), and no head
    the lander pushed is still owed a read (`batching.main_owed`)."""
    return (not queue.live() and not queue.running_batches()
            and not telling.trying(queue) and not batching.main_owed(queue))


def run(repo: str, *, say: Callable[[str], None] = print,
        step: Callable[[str], batching.Outcome | None] | None = None,
        poll_s: float = POLL_S, sleep: Callable[[float], None] = time.sleep,
        teller: pass_record.Telling | None = None, env=None) -> str:
    """Run the lander for `repo` until nothing keeps it; why it stopped, in words.
    `step(repo)` is one pass of its work, run every `poll_s` while it holds the lock;
    it hands back how the pass went (`batching.Outcome`), None for a pass that went
    through. `teller` is how its failed passes are told (`batching.pass_telling`),
    None for told to nobody.

    Each turn of the loop, the pass and the read of the queue file after it, is
    guarded: any fault but the test fence's is a failed pass in the lander's record
    (`pass_record`, the loop `pass_record.lander_loop(repo)`), and the lander stays and
    tries again after `poll_s`. When nothing keeps it, the record is cleared.

    Each pass takes a quiet ticket and compares the install's source record with the
    one read when this lander started. On a live update or a changed record, the pass
    does no work: this lander releases its lock, waits for the update to clear, starts
    its successor through `ensure`, and exits. On a live update or a changed record it
    first reads or ends a local check it runs (`batching.release_local`), and on a live
    update it then waits for a carry's check it runs and records how that ended, which
    the update waits for."""
    step = step or (lambda _repo: None)
    start_stamp = quiet.record_stamp()
    try:
        return _run(repo, say=say, step=step, poll_s=poll_s, sleep=sleep, env=env,
                    start_stamp=start_stamp, teller=teller)
    except _QuietBlocked:
        return _after_update(repo, say=say, env=env)


def _run(repo, *, say, step, poll_s, sleep, env, start_stamp, teller) -> str:
    """`run`'s work; raises `_QuietBlocked`, the lock released, when an install update
    stops a pass."""
    work = dict(step=step, poll_s=poll_s, sleep=sleep, env=env, say=say,
                start_stamp=start_stamp, teller=teller)
    with queue_file.kept(repo, env):
        with holding(repo, env=env) as taken:
            if not taken:
                say(f"another lander holds {repo}'s lock: nothing to do")
                return "held"
            say(f"lander of {repo}: started, pid {os.getpid()}")
            _work(repo, **work)
        while True:
            # Read again after the release: a member that joined while this lander was
            # on its way out is taken now, or by the lander its finish started.
            try:
                done = settled(repo, queue_file.read(repo, env), env=env)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 -- the lander stays; _work counts it
                done = False
                say(f"lander of {repo}: the queue file can't be read as it exits "
                    f"({_words(exc)}); going on")
            if done:
                say(f"lander of {repo}: nothing waits, exiting")
                return "settled"
            with holding(repo, timeout_s=0, env=env) as taken:
                if not taken:
                    say(f"lander of {repo}: another lander took the lock, exiting")
                    return "handed"
                say(f"lander of {repo}: a member joined as it exited; going on")
                _work(repo, **work)


def _after_update(repo: str, *, say: Callable[[str], None], env) -> str:
    """Wait for an install update, ask `ensure` for a successor, and stop."""
    # An update may wait on the ticket of a check nothing here reads any more.
    batching.release_carry(repo)
    quiet.wait_clear(env=env)
    successor = ensure(repo, env=env)
    how = "successor started" if successor is not None else "no successor needed"
    say(f"lander of {repo}: install update found; {how}, exiting")
    return "updated"


class _QuietBlocked(Exception):
    """This lander's install changed before a pass could begin."""


def _words(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def _turn(repo: str, step, *, say) -> batching.Outcome:
    """One pass, guarded: a fault of it is a pass failed at `batching.PASS_STEP`."""
    try:
        done = step(repo)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a failed pass; the lander stays
        words = _words(exc)
        say(f"lander of {repo}: its pass failed: {words}; it tries again")
        return batching.Outcome(failed=(batching.PASS_STEP, words))
    if isinstance(done, batching.Outcome):
        return done
    return batching.Outcome(through=frozenset({batching.CONFIG_STEP, batching.PASS_STEP}))


def _read_after(repo: str, outcome: batching.Outcome, *, say, env
                ) -> tuple[batching.Outcome, bool]:
    """The read of the queue file after a pass, guarded: the outcome with it, and
    whether nothing keeps the lander. A read that fails is a pass failed at
    `READ_STEP`, unless it failed at a step before."""
    try:
        done = settled(repo, queue_file.read(repo, env), env=env)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a failed pass; the lander stays
        words = f"the queue file can't be read: {_words(exc)}"
        say(f"lander of {repo}: {words}; it tries again")
        return dataclasses.replace(outcome, failed=outcome.failed or (READ_STEP, words),
                                   counts=True), False
    return dataclasses.replace(outcome, through=outcome.through | {READ_STEP}), done


def _work(repo, *, step, poll_s, sleep, env, say, start_stamp, teller) -> None:
    loop = pass_record.lander_loop(repo)
    while True:
        dropped = _drop_missing_temp(env)
        if dropped:
            names = ", ".join(dropped)
            say(f"lander of {repo}: {names} named a missing temporary folder; using "
                "the system temporary folder")
        try:
            ticket = quiet.enter("land", start_stamp, repo=repo, env=env)
        except quiet.Blocked:
            batching.release_local(repo, say=say, env=env)
            # With the record unchanged, the update waits on that check's own ticket.
            if (batching.holds_carry(repo) and quiet.record_stamp() == start_stamp
                    and batching.read_carry(repo, wait_s=poll_s, say=say, env=env)):
                continue
            raise _QuietBlocked from None
        try:
            with quiet.passing(ticket):
                pass_record.begin(loop, telling=teller, env=env)
                outcome = _turn(repo, step, say=say)
        finally:
            if ticket is not None:
                quiet.remove(ticket.path)
        outcome, done = _read_after(repo, outcome, say=say, env=env)
        pass_record.end(loop, failed=outcome.failed, through=outcome.through,
                        counts=outcome.counts, also=outcome.also,
                        at_once=outcome.at_once, tried=outcome.tried, telling=teller,
                        env=env)
        if done:
            pass_record.clear(loop, telling=teller, env=env)
            return
        sleep(poll_s)


__all__ = ["LOCK_FILE", "LOG_FILE", "TAKE_S", "POLL_S", "READ_STEP", "ENV_KEPT", "KEPT_PREFIX",
           "lock_file", "log_file", "holding", "holds", "held", "seen_running", "lander_env", "argv", "Started",
           "start", "ensure", "queue_repos", "settled", "run"]
