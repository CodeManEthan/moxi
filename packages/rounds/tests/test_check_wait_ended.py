"""A result recorded while a check waits ends the check, in a project that names the
machines its checks may run on: at every wait, before anything runs, and across a start
again after an update of the install."""

from __future__ import annotations

import json
import os
import sys

import pytest
from quiet_kit import is_free, update  # noqa: F401 -- a fixture
from test_check import ROUND, build, ran, ran_at_tip, repo  # noqa: F401 -- fixtures
from test_check_driver import (LEFT, WAITING_FOR_IT, build_lock, check, count,  # noqa: F401
                               left_run, listed, listed_with_a_lane, on_line)
from test_check_slots import started  # noqa: F401 -- a fixture
from test_done_when import (LINE, SAYS_YES, configure, opened,  # noqa: F401 -- fixtures
                            runs)
from test_lane_check import WAITING_HERE, lanes  # noqa: F401 -- a fixture
from test_precheck_owed import kit  # noqa: F401 -- a fixture
from test_quiet_places import met

from moxi_rounds import check_driver, check_line, checking, done_when, log, quiet
from moxi_rounds.cli import main

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="on Windows a run ends with "
                           "the check that started it")
#: What the lane says once a check has asked it and it has no place.
LANE_BUSY = "lane far (far-test) is busy"


@pytest.fixture(autouse=True)
def often(monkeypatch):
    """Every poll of a wait reads the round's log."""
    monkeypatch.setattr(check_driver, "RESULT_POLL_S", 0.0)


@pytest.fixture
def result(build, tmp_path):  # noqa: F811 -- the fixture's value
    """`result(exit_code)`: record a run of the check at the tip, or at `tip`, as another
    command does, with the fields `more`."""
    path, tree, _made = build

    def add(exit_code: int | None = 0, *, tip: str | None = None, **more) -> dict:
        one = ran_at_tip(path, tip or tree.rev(), exit_code, tmp_path)
        if more:
            lines = path.read_bytes().splitlines(keepends=True)
            lines[-1] = json.dumps({**json.loads(lines[-1]), **more}).encode() + b"\n"
            path.write_bytes(b"".join(lines))
        return one
    return add


def ended_by(done, one: dict) -> bool:
    """Whether a check ended with the run `one`, which came while it waited, and holds
    nothing any more."""
    assert isinstance(done, checking.NotRun) and done.while_waiting
    assert (done.run["n"], done.exit_code) == (one["n"], one["exit_code"])
    assert check_line.tickets(checking.lock_file()) == []
    assert quiet.live_tickets() == []
    return True


# -- at each wait ----------------------------------------------------------------------------


@pytest.mark.parametrize("exit_code", [0, 4], ids=["green", "red"])
def test_a_result_ends_the_wait_for_the_builds_lock(listed, holder, count, result, exit_code):
    holder(build_lock())
    added: list[dict] = []
    done = check(say=on_line(WAITING_FOR_IT, lambda: added.append(result(exit_code))))
    assert ended_by(done, added[0]) and len(ran(listed)) == 1
    assert count.calls == ["leave", "end"]


def test_a_result_ends_the_wait_in_the_line(listed, holder, count, result):
    holder(checking.lock_file())
    added: list[dict] = []
    done = check(say=on_line(WAITING_HERE, lambda: added.append(result(4))))
    assert ended_by(done, added[0]) and len(ran(listed)) == 1
    assert count.calls == ["leave", "end"] and is_free(build_lock())


def test_a_result_ends_the_wait_for_a_lane(listed_with_a_lane, lanes, holder, result):
    holder(checking.lock_file())
    holder(lanes.lane.lock)
    added: list[dict] = []
    done = check(say=on_line(LANE_BUSY, lambda: added.append(result())))
    assert ended_by(done, added[0]) and len(ran(listed_with_a_lane)) == 1
    assert is_free(build_lock())


@POSIX
def test_a_result_ends_the_wait_for_a_run_nobody_drives(listed, started, result, monkeypatch):
    monkeypatch.setattr(check_driver, "LEFT_RUN_POLL_S", 0.1)
    left_run(started)
    added: list[dict] = []
    done = check(say=on_line(LEFT, lambda: added.append(result())))
    assert ended_by(done, added[0]) and len(ran(listed)) == 1


def test_a_result_ends_the_wait_of_a_part_of_the_pre_check(build, kit, holder, result):
    path = build[0]
    kit.configure(after='check_places = ["here"]')
    kit.plan("one")
    holder(checking.lock_file())
    added: list[dict] = []
    done = check(if_due=True, say=on_line(WAITING_HERE, lambda: added.append(result())))
    assert ended_by(done, added[0]) and kit.calls("part") == [] and len(ran(path)) == 1


def test_a_result_that_came_with_the_place_is_seen_before_anything_runs(
        listed, holder, result, monkeypatch):
    """No poll reads the log here: the last look is the one with the place in hand."""
    monkeypatch.setattr(check_driver, "RESULT_POLL_S", 3600.0)
    held = holder(checking.lock_file())
    added: list[dict] = []

    def comes() -> None:
        added.append(result())
        held.stdin.close()

    assert ended_by(check(say=on_line(WAITING_HERE, comes)), added[0])
    assert len(ran(listed)) == 1


def test_a_check_that_waits_ends_with_the_run_of_one_whose_place_is_named(
        listed_with_a_lane, holder):
    held = holder(checking.lock_file())
    done = check(say=on_line(WAITING_HERE, lambda: check(lane="far")))
    held.stdin.close()
    [event] = ran(listed_with_a_lane)
    assert event["lane"] == "far"
    assert ended_by(done, event)


# -- what ends no wait ------------------------------------------------------------------------


@pytest.mark.parametrize("given", [
    {"exit_code": None}, {"exit_code": 75}, {"exit_code": -9},
    {"exit_code": 1, "cap_end": "memory"}, {"tip": "0" * 40}],
    ids=["time", "try-again", "signal", "memory", "another-tip"])
def test_a_cut_and_a_run_at_another_tip_end_no_wait(listed, holder, result, given):
    held = holder(checking.lock_file())

    def comes() -> None:
        result(**given)
        held.stdin.close()

    assert isinstance(check(say=on_line(WAITING_HERE, comes)), checking.Ran)
    assert len(ran(listed)) == 2


def test_a_result_from_before_the_command_is_run_again(listed, result):
    result()
    assert isinstance(check(), checking.Ran)
    assert len(ran(listed)) == 2


def test_a_full_check_ends_only_with_a_full_run(listed, holder, result):
    held = holder(checking.lock_file())
    said: list[str] = []

    def comes() -> None:
        result()
        held.stdin.close()

    assert isinstance(check(full=True, say=on_line(WAITING_HERE, comes, said)), checking.Ran)
    assert [one.get("full") for one in ran(listed)] == [None, True]

    holder(checking.lock_file())
    added: list[dict] = []
    done = check(full=True, say=on_line(WAITING_HERE, lambda: added.append(
        result(full=True))))
    assert ended_by(done, added[0])


def test_a_check_whose_place_is_named_ends_only_with_its_own_run(listed, holder, result):
    held = holder(checking.lock_file())

    def comes() -> None:
        result()
        held.stdin.close()

    assert isinstance(check(urgent=True, say=on_line(WAITING_HERE, comes)), checking.Ran)


def test_with_no_list_a_result_ends_no_wait(build, lanes, holder, result):
    lanes.configure(named=False)
    held = holder(checking.lock_file())

    def comes() -> None:
        result()
        held.stdin.close()

    assert isinstance(check(say=on_line(WAITING_HERE, comes)), checking.Ran)


def test_a_log_that_cant_be_read_at_one_poll_is_read_at_the_next(
        listed, holder, result, monkeypatch):
    holder(checking.lock_file())
    read_round, tries = log.read_round, []

    def failing(path):
        tries.append(path)
        if len(tries) == 1:
            raise log.Unreadable(path, 1, "cut off")
        return read_round(path)

    def comes() -> None:
        monkeypatch.setattr(log, "read_round", failing)
        result()

    assert check(say=on_line(WAITING_HERE, comes)).while_waiting
    # The poll that failed, the next one, and the look at the end for who is told of a cut.
    assert len(tries) == 3


# -- the done-when run -------------------------------------------------------------------------


def test_the_done_when_run_is_left_to_the_command_that_recorded_the_result(
        opened, lanes, holder, tmp_path):
    path, tree = opened(done_when=LINE, done_run=SAYS_YES)
    lanes.configure(project='check_places = ["here"]', named=False)
    holder(checking.lock_file())
    done = check(say=on_line(WAITING_HERE, lambda: ran_at_tip(path, tree.rev(), 0, tmp_path)))
    assert done.while_waiting and done.exit_code == 0
    assert runs(path, done_when.STEP) == []


# -- across an update of the install -------------------------------------------------------------


@pytest.fixture
def fresh_env(monkeypatch, update):  # noqa: F811 -- the fixture's value
    """The environments the fresh starts were given, in order."""
    found: list[dict] = []
    run_child, execs = quiet._run_child, quiet._exec
    monkeypatch.setattr(quiet, "_run_child",
                        lambda argv, env: (found.append(env), run_child(argv, env))[1])
    monkeypatch.setattr(quiet, "_exec",
                        lambda argv, env: (found.append(env), execs(argv, env))[1])
    return found


@pytest.mark.parametrize("where", ["lock", "line"])
def test_a_check_started_again_ends_with_a_result_recorded_since_its_first_start(
        listed, holder, update, fresh_env, result, monkeypatch, where):  # noqa: F811
    held = holder(build_lock() if where == "lock" else checking.lock_file())
    if where == "line":
        update.locks = [build_lock()]
    met(update, say=on_line(WAITING_FOR_IT if where == "lock" else WAITING_HERE,
                            update.start))
    held.stdin.close()
    held.wait(timeout=30)
    one = result(4)

    monkeypatch.setenv(check_driver.BEGAN_ENV, fresh_env[0][check_driver.BEGAN_ENV])
    assert ended_by(check(), one)
    assert check_driver.BEGAN_ENV not in os.environ
    assert len(ran(listed)) == 1


def test_the_start_number_goes_on_through_a_second_update(
        listed, holder, update, fresh_env, monkeypatch, result):  # noqa: F811
    holder(build_lock())
    monkeypatch.setenv(check_driver.BEGAN_ENV, json.dumps([ROUND, "B1", 1]))
    met(update, say=on_line(WAITING_FOR_IT, update.start))
    assert json.loads(fresh_env[0][check_driver.BEGAN_ENV]) == [ROUND, "B1", 1]


@pytest.mark.parametrize("given", ["no json", json.dumps([ROUND, "B2", 0]),
                                   json.dumps(["proj-a/other", "B1", 0]), "7"])
def test_a_number_that_is_not_this_checks_is_left_out(listed, result, monkeypatch, given):
    result()
    monkeypatch.setenv(check_driver.BEGAN_ENV, given)
    assert isinstance(check(), checking.Ran)


def test_the_checks_command_does_not_inherit_the_number(build, lanes, monkeypatch):
    lanes.script.write_text(f"import os, sys\nsys.exit({check_driver.BEGAN_ENV!r} "
                            "in os.environ)\n", encoding="utf-8")
    lanes.configure(project='check_places = ["here"]', named=False)
    monkeypatch.setenv(check_driver.BEGAN_ENV, json.dumps([ROUND, "B1", 99]))
    assert check().passed


# -- what the command says ------------------------------------------------------------------------


def test_the_command_names_the_run_and_ends_with_its_code(listed, holder, result, capsys,
                                                          build, monkeypatch):
    path, tree, _made = build
    holder(build_lock())
    added: list[dict] = []
    monkeypatch.setattr(check_driver, "_sleep", lambda _wait_s: added or added.append(
        result(4)))
    assert main(["check", ROUND, "B1"]) == 4
    assert capsys.readouterr().out == (
        f"not run: {ROUND} B1 was checked while this check waited, at {tree.rev()[:12]} "
        f"(run {added[0]['n']}, exit 4)\n")
