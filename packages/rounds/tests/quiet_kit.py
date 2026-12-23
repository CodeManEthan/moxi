"""An update of the install in a test, and what a check still holds as it waits for one: the
wait for the update and the fresh start after it are stood in for, on either system, and
each notes what is held by then."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from moxi_rounds import check_line, checking, quiet

#: Takes the lock its argument names, without waiting. A process of its own does it, as a
#: check's fresh start on Windows would: a lock refuses a second taker in its own process.
_TAKE = """
import sys
from moxi import files
with files.lock(sys.argv[1], timeout_s=0):
    pass
"""


def is_free(lock_path: Path) -> bool:
    """Whether another process can take the lock on `lock_path` now."""
    return subprocess.run([sys.executable, "-c", _TAKE, str(lock_path)], check=False,
                          capture_output=True, timeout=60).returncode == 0


class Update:
    """An update of the install (`start`), on a system whose fresh start is a child of the
    waiting process (`windows`) or takes its place. The wait for it ends it. `held` holds
    what the process still had at the wait and at the fresh start: nothing, each time.
    `words` holds the command line of each fresh start."""

    CHILD_CODE = 99

    def __init__(self, monkeypatch, *, windows: bool):
        self.pending: quiet.Pending | None = None
        self.held: list[tuple[str, dict]] = []
        self.words: list[list[str]] = []
        self.locks = [checking.lock_file()]
        monkeypatch.setattr(quiet, "_WINDOWS", windows)
        monkeypatch.setattr(quiet, "wait_clear", self._wait_clear)
        monkeypatch.setattr(quiet, "_exec", self._exec)
        monkeypatch.setattr(quiet, "_run_child", self._run_child)
        self.code = self.CHILD_CODE if windows else 0
        self.steps = ["wait", "child" if windows else "exec"]

    def start(self) -> None:
        """Have an update pending from now on; once is enough."""
        if self.pending is None:
            self.pending = quiet.write_pending(["update"])

    def end(self) -> None:
        if self.pending is not None:
            quiet.remove(self.pending.path)
            self.pending = None

    def _note(self, step: str) -> None:
        self.held.append((step, {
            "locks": [str(one) for one in self.locks if not is_free(one)],
            "line": [str(one.path) for one in check_line.records(checking.lock_file())],
            "tickets": [one.describe() for one in quiet.live_tickets()]}))

    def _wait_clear(self, **_options) -> None:
        self._note("wait")
        self.end()

    def _exec(self, argv, _env) -> None:
        self.words.append(argv)
        self._note("exec")

    def _run_child(self, argv, _env) -> int:
        self.words.append(argv)
        self._note("child")
        return self.CHILD_CODE

    def was_met(self) -> bool:
        """Whether the process waited for the update and then started again, once each,
        with nothing held at either step."""
        nothing = {"locks": [], "line": [], "tickets": []}
        assert self.held == [(step, nothing) for step in self.steps]
        return True


@pytest.fixture(params=[False, True], ids=["posix", "windows"])
def update(fenced, request, monkeypatch):
    """An `Update` of the install, on each kind of system."""
    found = Update(monkeypatch, windows=request.param)
    yield found
    found.end()


def begun_as(monkeypatch, *words: str) -> None:
    """Have this process be one that was started as `moxi rounds check` with `words`."""
    monkeypatch.setattr(sys, "orig_argv",
                        ["python", "-m", "moxi", "rounds", "check", *words])


def started_again_as(update: Update, *words: str) -> bool:
    """Whether the one fresh start after `update` was `moxi rounds check` with `words`."""
    [started] = update.words
    assert started[1:] == ["-m", "moxi", "rounds", "check", *words]
    return True


def comes_with_the_place(monkeypatch, update: Update) -> None:
    """Start `update` as a check is given its place, just before it takes its ticket."""
    enter = quiet.Gate.enter

    def as_it_comes(gate) -> None:
        update.start()
        enter(gate)

    monkeypatch.setattr(quiet.Gate, "enter", as_it_comes)
