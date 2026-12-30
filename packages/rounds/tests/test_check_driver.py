"""One driver at a time for a build's whole check where its project names the machines it
may run on: the build's lock, the wait for a run nobody drives, what each holds as an
update of the install comes, and the launcher's command count."""

from __future__ import annotations

import json
import sys
import threading
import time

import pytest
from moxi import files, proc
from moxi_dev.testing import PROC_WAIT_S
from quiet_kit import is_free, update  # noqa: F401 -- a fixture
from test_check import PY, ROUND, build, ran, repo, stepped  # noqa: F401 -- fixtures
from test_check_count import STAMP, FakeLauncher
from test_check_slots import SLEEP, a_tag, ended, record, started  # noqa: F401 -- a fixture
from test_lane_check import WAITING_HERE, lanes  # noqa: F401 -- a fixture
from test_quiet_places import met, starting

from moxi_rounds import check_driver, check_line, checking, queue_count, write
from moxi_rounds.errors import Refused

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="on Windows a run ends with "
                           "the check that started it")
WAITING_FOR_IT = f"waiting for another check of {ROUND} B1"
LEFT = f"a run of the check of {ROUND} B1 goes on with nobody to record it"


def build_lock(stage: str = "B1"):
    project, slug = ROUND.split("/")
    return check_driver.build_lock(project, slug, stage)


@pytest.fixture
def listed(build, lanes):  # noqa: F811 -- the fixtures' values
    """B1 in a project whose check may run on this machine alone; its round's log."""
    lanes.configure(project='check_places = ["here"]', named=False)
    return build[0]


@pytest.fixture
def listed_with_a_lane(build, lanes):  # noqa: F811 -- the fixtures' values
    """The same, with the lane `far` beside this machine."""
    lanes.configure(project='check_places = ["here", "far"]')
    return build[0]


@pytest.fixture
def count(monkeypatch):
    """The launcher's calls, whatever a leave says it waits on (`waits`)."""
    class Launcher(FakeLauncher):
        waits: list[str] = []

        def leave_count(self, request_id, *, waits_on, **options):
            self.waits.append(waits_on)
            return super().leave_count(request_id, waits_on="the check lock", **options)

    found = Launcher()
    found.waits = []
    monkeypatch.setattr(queue_count, "_launcher", lambda: found)
    monkeypatch.setattr(queue_count, "_sleep", lambda _wait_s: None)
    monkeypatch.setenv(STAMP, "req-1")
    return found


def check(**options):
    return checking.check(ROUND, "B1", by="coder", **options)


def on_line(start: str, act, said: list[str] | None = None):
    """A `say` that keeps each line in `said` and calls `act` at the first one that
    starts with `start`."""
    said = [] if said is None else said

    def say(line: str) -> None:
        if line.startswith(start) and not any(one.startswith(start) for one in said):
            act()
        said.append(line)
    return say


# -- the build's lock -----------------------------------------------------------------------


def test_a_second_check_waits_for_the_first_with_no_ticket_and_out_of_the_count(
        listed, holder, count):
    other = holder(build_lock())
    seen: list = []

    def waits() -> None:
        seen.extend([check_line.records(checking.lock_file()), ran(listed)])
        other.stdin.close()

    assert check(say=on_line(WAITING_FOR_IT, waits)).passed
    assert seen == [[], []]
    assert count.waits == [check_driver.WAITS_ON]
    assert count.calls == ["leave", "rejoin:True"]


def test_the_lock_is_held_while_the_check_runs_and_free_after_it(
        listed, monkeypatch):
    held: list[bool] = []
    run_held = checking.run_held

    def running(*args, **options):
        held.append(not is_free(build_lock()))
        return run_held(*args, **options)

    monkeypatch.setattr(checking, "run_held", running)
    assert check().passed
    assert held == [True] and is_free(build_lock())


def test_the_lock_is_free_after_a_check_that_is_refused(listed, build, holder):
    holder(checking.lock_file())
    with pytest.raises(Refused):
        check(wait=False)
    assert is_free(build_lock())


def test_a_driver_that_is_killed_leaves_the_lock_to_the_next(listed, holder):
    other = holder(build_lock())
    named = proc.identity(other.own_pid)
    other.kill()
    other.wait(timeout=PROC_WAIT_S)
    ended(named)
    assert check(wait=False).passed


def test_a_check_that_does_not_wait_is_refused_beside_a_driver(listed, holder):
    other = holder(build_lock())
    with pytest.raises(Refused) as raised:
        check(wait=False)
    [one] = raised.value.unmet
    assert f"another check of {ROUND} B1 runs or waits (pid {other.own_pid})" in one.reason
    assert "--local or --lane NAME" in one.fix
    assert ran(listed) == []


def test_another_builds_driver_holds_nobody_up(listed, holder):
    holder(build_lock("B2"))
    assert check(wait=False).passed


@pytest.mark.parametrize("options", [{"urgent": True}, {"lane": "far"}],
                         ids=["urgent", "lane"])
def test_a_check_whose_place_is_named_runs_beside_a_driver(
        listed_with_a_lane, holder, options):
    holder(build_lock())
    assert check(wait=False, **options).passed
    assert len(ran(listed_with_a_lane)) == 1


def test_a_command_step_runs_beside_a_driver(stepped, holder):
    holder(build_lock())
    stepped("print('done')")
    assert check(step="staging", wait=False).passed


def test_a_project_with_no_list_takes_no_lock(build, lanes, holder):
    lanes.configure()
    holder(build_lock())
    assert check(wait=False).passed


def test_a_check_that_was_kept_out_of_the_count_rejoins_with_its_place_in_hand(
        listed, holder, count, monkeypatch):
    """With --if-due the owed parts are looked for between the lock and the line: the
    count is not left for good there."""
    other = holder(build_lock())
    assert check(if_due=True, say=on_line(WAITING_FOR_IT, other.stdin.close)).passed
    assert count.calls == ["leave", "rejoin:True"]


def test_a_check_that_ends_while_it_waits_leaves_no_mark(listed, holder, count, monkeypatch):
    holder(build_lock())

    def interrupted(_wait_s) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(check_driver, "_sleep", interrupted)
    with pytest.raises(KeyboardInterrupt):
        check()
    assert count.calls == ["leave", "end"]


def test_first_raises_the_ticket_of_the_check_that_drives_the_build(listed, holder):
    other = holder(build_lock())
    fields = {**check_line.me(), write.ROUND: ROUND, "stage": "B1", "step": "check"}
    ahead = check_line.take(checking.lock_file(), {**fields, write.ROUND: "proj-a/other",
                                                   "priority": 3})
    theirs = check_line.take(checking.lock_file(), fields)
    raised: list = []

    def leave() -> None:
        raised.append(check_line.ticket_at(theirs).fields["priority"])
        for one in (ahead, theirs):
            check_line.leave(checking.lock_file(), one)
        other.stdin.close()

    assert check(first=True, say=on_line("--first put the other check", leave)).passed
    assert raised == [4]


def test_first_says_so_where_the_other_check_holds_no_ticket(listed, holder):
    other = holder(build_lock())
    said: list[str] = []
    assert check(first=True, say=on_line("--first raised nothing", other.stdin.close,
                                         said)).passed
    [line] = [one for one in said if one.startswith("--first")]
    assert line.endswith(f"moxi rounds line --first {ROUND} B1")


# -- a run nobody drives -----------------------------------------------------------------------


def left_run(started, *, stage: str = "B1", step: str = "check",  # noqa: F811
             since_s: float = 0.0):
    """A run of the check whose rounds process is gone, on this machine's first place."""
    tag = a_tag()
    run = started([PY, "-c", SLEEP], tag=tag, setsid=True)
    dead = started([PY, "-c", "pass"])
    dead.wait(timeout=PROC_WAIT_S)
    began = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - since_s))
    files.atomic_write(check_line.holder_file(checking.lock_file()), json.dumps({
        "pid": dead.pid, "created": time.time() - 50, write.ROUND: ROUND, "stage": stage,
        "step": step, "check_lock": 1, "memory_mib": 100,
        **record(run, tag=tag), "since": began}))
    return run


def end(run) -> None:
    run.kill()
    run.wait(timeout=PROC_WAIT_S)


@POSIX
def test_a_run_nobody_drives_is_waited_for_until_it_ends(listed, started, count, monkeypatch):
    monkeypatch.setattr(check_driver, "LEFT_RUN_POLL_S", 0.1)
    run = left_run(started)
    assert check(say=on_line(LEFT, lambda: end(run))).passed
    assert count.waits == [check_driver.WAITS_ON]
    assert count.calls == ["leave", "rejoin:True"]


@POSIX
def test_a_run_nobody_drives_is_waited_for_no_longer_than_the_checks_limit(
        lanes, build, started):
    """Past the limit the check goes on beside it, as far as the line lets it."""
    lanes.configure(project='check_places = ["here"]', check=", timeout_s = 40",
                    named=False)
    run = left_run(started, since_s=41)
    said: list[str] = []
    assert check(say=on_line(WAITING_HERE, lambda: end(run), said)).passed
    [line] = [one for one in said if one.startswith(LEFT)]
    assert line.endswith("past the check's time limit of 40 s, so this check goes on "
                         "beside it")


@POSIX
def test_a_check_that_does_not_wait_is_refused_beside_a_run_nobody_drives(listed, started):
    left_run(started)
    with pytest.raises(Refused, match="goes on with nobody to record it"):
        check(wait=False)
    assert is_free(build_lock())


@POSIX
@pytest.mark.parametrize("named", [{"stage": "B2"}, {"step": "precheck"}])
def test_a_run_of_another_check_is_not_waited_for(listed, started, named):
    left_run(started, **named)
    with pytest.raises(Refused, match="check lock"):
        check(wait=False)


@POSIX
def test_a_check_whose_place_is_named_waits_for_no_run_nobody_drives(
        listed_with_a_lane, started):
    left_run(started)
    assert check(lane="far", wait=False).lane == "far"


# -- an update of the install -------------------------------------------------------------------


def test_an_update_is_let_in_while_a_check_waits_for_the_builds_lock(listed, holder, update):
    holder(build_lock())
    met(update, say=starting(update, WAITING_FOR_IT))
    assert ran(listed) == []


def test_an_update_finds_the_builds_lock_free_as_its_driver_waits_in_the_line(
        listed, holder, update):
    holder(checking.lock_file())
    update.locks = [build_lock()]
    met(update, say=starting(update, WAITING_HERE))
    assert ran(listed) == []


@POSIX
def test_an_update_finds_the_builds_lock_free_as_its_driver_waits_for_a_left_run(
        listed, started, update, monkeypatch):
    monkeypatch.setattr(check_driver, "LEFT_RUN_POLL_S", 0.1)
    update.locks = [build_lock(), checking.lock_file()]
    left_run(started)
    met(update, say=starting(update, LEFT))
    assert ran(listed) == []


def test_the_lock_is_taken_as_soon_as_it_is_free(listed, holder):
    """The wait polls: it takes no turn from a check that asked before it, and ends
    without a sign from the one it waits for."""
    other = holder(build_lock())
    threading.Timer(1.0, other.stdin.close).start()
    assert check().passed
