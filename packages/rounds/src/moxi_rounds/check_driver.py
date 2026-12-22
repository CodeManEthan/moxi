"""One driver at a time for a build's whole check, in a project that names the machines
its check may run on (`check_places`).

A check that names no place itself drives its build: it holds the build's lock
(`build_lock`, one file for each round and stage) from before its first pre-check part
runs until the command ends, so two checks of one build never choose places side by
side. A second one waits (`Driver.take`). The system frees the lock when its process
ends, however it ends.

On Linux and macOS a run started here can outlive the check that started it. Its result
can't be recorded any more, but it still uses this machine and the build's worktree, so
the next driver waits until it is gone, or until the check's own time limit has passed
since it started (`Driver.wait_for_left_run`); past that it goes on beside it.

At each poll of both waits the check looks at the quiet gate (`checking._look_at_gate`)
and holds no ticket. Both leave the launcher's command count at their first wait. What a
wait raises goes through the block that holds the lock, so the lock is free before the
check waits for an update of the install and starts again.

`--local`, `--lane` and `--urgent` name the place, so such a check drives nothing: it
takes no lock and waits for no other check of its build.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from contextlib import ExitStack
from pathlib import Path

from moxi import files

from . import builds, check_line, check_places, checking, paths, write
from .errors import Refused, Unmet

#: The folder of the locks folder that holds each build's check lock, by project and round.
LOCKS_DIR = "build-checks"
#: How often a check waiting for its build's lock tries it, in seconds.
POLL_S = 1.0
#: How often a check looks whether a run nobody drives is gone, in seconds: each look
#: reads every process.
LEFT_RUN_POLL_S = 5.0
#: What the launcher's queue says the check waits on, out of its command count.
WAITS_ON = "another check of its build"
#: The clocks and the sleep of the two waits, which a test that fakes them patches.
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
        self._lock = ExitStack()

    def __enter__(self) -> Driver:
        return self

    def __exit__(self, *_exc) -> None:
        self._lock.close()

    def begin(self, name: str, where: write.Where, settings, *,
              wait_s: float = write.WAIT_S) -> None:
        """Read the round `name`, whose log is at `where`, and drive the stage's build
        when it is open and its project sets `check_places`. Nothing is read where no
        project sets it."""
        self.name, self.where = name, where
        if not check_places.any_order(settings):
            return
        view = write.look(where, wait_s=wait_s, env=self.env)
        build = builds.current(view.state, self.stage)
        self.drives = (build is not None and build.ended is None
                       and check_places.order(settings, build.repo) is not None)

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

    def _say(self, held: checking._Held, line: str) -> None:
        if held.say is not None:
            held.say(line)

    def _raise_other(self, held: checking._Held) -> None:
        """Put the ticket of the build's other check ahead of every other, as `moxi
        rounds prioritize` does, and say so, or say that it holds none."""
        try:
            check_line.prioritize(checking.lock_file(self.env), self.name, self.stage,
                                  by=self.by)
        except ValueError:
            self._say(held, f"--first raised nothing: the other check of {self.name} "
                            f"{self.stage} waits in no line now; once it does, moxi rounds "
                            f"prioritize {self.name} {self.stage}")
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
    "Driver",
    "LEFT_RUN_POLL_S",
    "LOCKS_DIR",
    "POLL_S",
    "WAITS_ON",
    "build_lock",
    # keep-sorted end
]
