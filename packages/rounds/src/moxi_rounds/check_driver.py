"""One driver at a time for a build's whole check, in a project that names the places its
check may run (`check_places`).

A check that names no place itself drives its build: it holds the build's lock
(`build_lock`, one file for each round and stage) from before its first pre-check part
runs until the command ends, so two checks of one build never choose places side by
side. After a place cut the check it gives the lock back (`Driver.give_back`) and takes it
again before it asks the next place. A second one waits (`Driver.take`). The system frees
the lock when its process ends, however it ends.

On Linux and macOS a run started here can outlive the check that started it. Its result
can't be recorded any more, but it still uses this machine and the build's worktree, so
the next driver waits until it is gone, or until the check's own time limit has passed
since it started (`Driver.wait_for_left_run`); past that it goes on beside it.

At each poll of both waits the check looks at the quiet gate (`checking._look_at_gate`)
and holds no ticket. Both leave the launcher's command count at their first wait. What a
wait raises goes through the block that holds the lock, so the lock is free before the
check waits for an update of the install and starts again.

A run of the whole check that somebody records at the tip while the check waits, for this,
for a place or out of the line for a parked build, ends it with that run's result
(`Driver.poll`, and `Driver.look` once more before anything runs): red or green, but no
cut (`checking.is_cut`), and for a full check only a full run. It counts from the last event in the round's log as the command
began, and that number goes with it when it starts again after an update (`BEGAN_ENV`).

`--local`, `--lane` and `--here` (or `--urgent`) name the place, so such a check drives
nothing: it takes no lock and waits for no other check of its build.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping
from contextlib import ExitStack
from pathlib import Path

from moxi import files

from . import builds, check_line, check_places, checking, log, paths, places, write
from . import settings as own
from . import state as states
from .errors import Refused, RoundsError, Unmet

#: The folder of the locks folder that holds each build's check lock, by project and round.
LOCKS_DIR = "build-checks"
#: How often a check waiting for its build's lock tries it, in seconds.
POLL_S = 1.0
#: How often a check looks whether a run nobody drives is gone, in seconds: each look
#: reads every process.
LEFT_RUN_POLL_S = 5.0
#: How often a waiting check reads the round's log for a result, in seconds.
RESULT_POLL_S = 15.0
#: The variable that gives a check started again after an update of the install the round,
#: the stage and the last event's number of its first start, as a JSON list. A check takes
#: it out of its environment as it starts, so nothing it runs inherits it.
BEGAN_ENV = "MOXI_ROUNDS_CHECK_BEGAN"
#: What the launcher's queue says the check waits on, out of its command count.
WAITS_ON = "another check of its build"
#: The clocks and the sleep of the waits, which a test that fakes them patches.
_monotonic = time.monotonic
_sleep = time.sleep
_wall = time.time


def build_lock(project: str, slug: str, stage: str, env=None) -> Path:
    """The lock file of the check of the build of `stage` in the round
    `<project>/<slug>`, in rounds' state directory."""
    return paths.locks_dir(env) / LOCKS_DIR / project / slug / f"{stage}.lock"


class Driver:
    """One check command as the driver of its build. It does nothing until `begin` finds
    that the build's project names its places (`drives`). Used as a block, which holds
    the build's lock from `take` to its end."""

    def __init__(self, name: str, stage: str, *, by: str, env=None) -> None:
        self.name, self.stage, self.by, self.env = name, stage, by, env
        self.where: write.Where | None = None
        self.drives = False
        self.full = False
        #: The line of the checks that wait to be sent to the build's cloud, where that is
        #: one of the places its project names.
        self.cloud_line: Path | None = None
        #: The number of the round's last event as the command began.
        self.began = 0
        #: Called with the round's state at each read of a wait's poll; it may raise to end
        #: the wait. None for none.
        self.watch: Callable[[states.State], None] | None = None
        self._carried: str | None = None
        self._next_poll_s = 0.0
        self._lock = ExitStack()

    def __enter__(self) -> Driver:
        self._carried = os.environ.pop(BEGAN_ENV, None)
        return self

    def __exit__(self, *_exc) -> None:
        self._lock.close()

    def begin(self, name: str, where: write.Where, settings, *, full: bool = False,
              wait_s: float = write.WAIT_S,
              read: Callable[[], write.View] | None = None) -> None:
        """Read the round `name`, whose log is at `where`, and drive the stage's build
        when it is open and its project sets `check_places`; `full` says that the check is
        the project's full one. Nothing is read where no project sets it. `read` reads the
        round in place of `write.look`."""
        self.name, self.where, self.full = name, where, full
        if not check_places.any_order(settings):
            return
        view = write.look(where, wait_s=wait_s, env=self.env) if read is None else read()
        build = builds.current(view.state, self.stage)
        self.drives = (build is not None and build.ended is None
                       and check_places.order(settings, build.repo) is not None)
        if self.drives:
            if own.PLACE_CLOUD in check_places.order(settings, build.repo):
                from . import cloud_send

                self.cloud_line = cloud_send.turn_lock(build.repo, self.env)
            self.began = self._began_before()
            if self.began is None:
                self.began = max((one["n"] for one in view.state.history), default=0)
            self._carried = json.dumps([name, self.stage, self.began])
            self._next_poll_s = _monotonic() + RESULT_POLL_S

    def _began_before(self) -> int | None:
        """The number this command was given as it started again, None with none for this
        check."""
        try:
            name, stage, began = json.loads(self._carried or "")
        except (TypeError, ValueError):
            return None
        return began if (name, stage) == (self.name, self.stage) and type(began) is int \
            else None

    def carried(self) -> dict[str, str]:
        """The variables a fresh start of this command after an update is given."""
        return {} if self._carried is None else {BEGAN_ENV: self._carried}

    def poll(self) -> None:
        """At a poll of a wait: read the round's log, no lock taken and at most every
        `RESULT_POLL_S`, and end the wait where it holds a result (`look`). A read that
        fails is left to the next."""
        now_s = _monotonic()
        if now_s < self._next_poll_s:
            return
        self._next_poll_s = now_s + RESULT_POLL_S
        try:
            state = states.fold(log.read_round(self.where.round_log))
        except (RoundsError, OSError):
            return
        self.look(state)
        if self.watch is not None:
            self.watch(state)

    def look(self, state: states.State) -> None:
        """Raise `checking._AlreadyChecked` where `state` holds a run of the build's whole
        check at its tip that was recorded after this command began and ran to its end."""
        new = [one for one in checking.runs(state, self.stage, checking.CHECK)
               if one["n"] > self.began and not checking.is_cut(one)
               and (one.get("full") is True or not self.full)]
        if not new:
            return
        build = builds.current(state, self.stage)
        worktree = checking.commission_of(state, build).get("worktree") or ""
        try:
            tip = checking.read_tip(Path(places.expand_home(worktree)), build.branch).tip
        except (RoundsError, OSError):
            return
        run = checking.decides(new, tip=tip)
        if run is not None:
            raise checking._AlreadyChecked(checking.NotRun(
                name=self.name, stage=self.stage, step=checking.CHECK, commit=tip, run=run,
                while_waiting=True))

    def take(self, held: checking._Held, *, first: bool = False) -> None:
        """Take the build's lock, waiting while another check holds it, or refused at
        once where `held.wait` is false. With `first`, the ticket of the check that holds
        it is raised, since that is the one this check waits for."""
        checking._not_inside(held)
        path = build_lock(self.where.project, self.where.slug, self.stage, self.env)
        waited = False
        while True:
            checking._look_at_gate(held)
            try:
                self._lock.enter_context(files.lock(path, timeout_s=0))
                return
            except files.LockTimeout as exc:
                who = f"pid {exc.holder}" if exc.holder else "another process"
            if not held.wait:
                raise Refused([Unmet(
                    f"another check of {self.name} {self.stage} runs or waits ({who}), and "
                    "one at a time chooses the build's place",
                    f"leave --no-wait out to wait for it: {held.again}; or name the place "
                    "yourself with --local or --lane NAME")])
            if not waited:
                waited = True
                self._say(held, f"waiting for another check of {self.name} {self.stage} "
                                f"({who}): one at a time chooses the build's place")
                if first:
                    self._raise_other(held)
                if held.count is not None:
                    held.count.leave(WAITS_ON)
            _sleep(POLL_S)

    def give_back(self) -> None:
        """Let the build's lock go, to be taken again (`take`)."""
        self._lock.close()

    def _say(self, held: checking._Held, line: str) -> None:
        if held.say is not None:
            held.say(line)

    def _raise_other(self, held: checking._Held) -> None:
        """Put the ticket of the build's other check ahead of every other of
        its level and rank (`check_line.prioritize`), and say so, or say that it holds none.
        One that waits to be sent to the cloud goes ahead in that line too."""
        raised = 0
        for line in (checking.lock_file(self.env), self.cloud_line):
            if line is None:
                continue
            try:
                check_line.prioritize(line, self.name, self.stage, by=self.by)
                raised += 1
            except ValueError:
                pass
        if not raised:
            self._say(held, f"--first raised nothing: the other check of {self.name} "
                            f"{self.stage} waits in no line now; once it does, moxi rounds "
                            f"line --first {self.name} {self.stage}")
        else:
            self._say(held, f"--first put the other check of {self.name} {self.stage} "
                            "ahead in its line")

    def wait_for_left_run(self, held: checking._Held, *, timeout_s: float) -> None:
        """Wait until no run of this build's check that nobody drives is left on this
        machine, or refuse where `held.wait` is false. One that started `timeout_s`
        seconds ago or more is waited for no longer."""
        waited = False
        met_s = _wall()
        while True:
            checking._look_at_gate(held)
            run = self._left_run()
            if run is None:
                return
            began_s = check_line.seconds(run.get("since"))
            left_s = timeout_s - (_wall() - (met_s if began_s is None else began_s))
            words = (f"a run of the check of {self.name} {self.stage} goes on with nobody "
                     f"to record it (pid {run.get('run_pid')})")
            if left_s <= 0:
                self._say(held, f"{words}, past the check's time limit of {timeout_s:g} s, "
                                "so this check goes on beside it")
                return
            if not held.wait:
                raise Refused([Unmet(words, "end it, or leave --no-wait out to wait for "
                                            f"it: {held.again}")])
            if not waited:
                waited = True
                self._say(held, f"{words}; waiting for its end, {left_s:.0f} s more at "
                                "most")
                if held.count is not None:
                    held.count.leave(WAITS_ON)
            _sleep(min(LEFT_RUN_POLL_S, left_s))

    def _left_run(self) -> Mapping | None:
        """The holder record of a run of this build's whole check whose rounds process is
        gone, or None."""
        lock_path = checking.lock_file(self.env)
        for k in check_line.places(lock_path, None):
            found = check_line.orphan(check_line.slot_path(lock_path, k))
            if (found is not None and found.get(write.ROUND) == self.name
                    and found.get("stage") == self.stage
                    and found.get("step") == checking.CHECK):
                return found
        return None


__all__ = [
    # keep-sorted start
    "BEGAN_ENV",
    "Driver",
    "LEFT_RUN_POLL_S",
    "LOCKS_DIR",
    "POLL_S",
    "RESULT_POLL_S",
    "WAITS_ON",
    "build_lock",
    # keep-sorted end
]
