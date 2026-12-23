"""The quiet gate and a check that waits: an update of the install that comes before a place
is asked for, during each wait and as the place is given, for each kind of run; the ticket
from the place to the record; and an update beside checks sent to a lane, in processes of
their own. The lane is the stand-in transport of `test_lane_send`."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time

import pytest
from moxi_dev.testing import PROC_WAIT_S, wait_for
from quiet_kit import comes_with_the_place, update  # noqa: F401 -- a fixture
from test_check import PASS, PY, ROUND, build, declare, ran, repo, stepped  # noqa: F401 -- fixtures
from test_check_count import fake  # noqa: F401 -- a fixture
from test_lane_check import WAITING_HERE, WAITING_THERE, lanes  # noqa: F401 -- a fixture

from moxi_rounds import check_line, checking, quiet, sending
from moxi_rounds.errors import Refused

#: What a check is told as it goes to the lane: by name, and by itself, which it does once
#: this machine is busy, waiting or not.
TO_A_LANE = pytest.mark.parametrize("options", [{"lane": "far"}, {}, {"wait": False}],
                                    ids=["named", "coordinated", "coordinated-no-wait"])


def met(update, **options) -> None:  # noqa: F811 -- the fixture's value
    """Run the check of B1, which meets `update`: it waits with nothing held and starts
    again, on the same system's terms."""
    with pytest.raises(quiet.Restarted) as raised:
        checking.check(ROUND, "B1", by="coder", **options)
    assert raised.value.code == update.code and update.was_met()


def starting(update, line: str):  # noqa: F811 -- the fixture's value
    """A `say` that starts `update` once a line with `line` in it is said, no ticket of the
    gate standing by then."""
    def say(said: str) -> None:
        if line in said:
            assert quiet.live_tickets() == []
            update.start()
    return say


def far_is_let_go(lanes) -> bool:  # noqa: F811 -- the fixture's value
    """Whether nothing of a check is left at the lane: no place, no ticket, no tree."""
    return wait_for(lambda: check_line.holder(lanes.lane.lock) is None
                    and check_line.tickets(lanes.lane.lock) == [],
                    timeout=PROC_WAIT_S) and lanes.lane.tree_dirs() == []


# -- a check here ---------------------------------------------------------------------------


def test_a_check_in_the_line_here_lets_an_update_in(build, declare, holder, update):
    path, _tree, _made = build
    declare(PASS)
    update.locks = []
    holder(checking.lock_file())
    met(update, say=starting(update, WAITING_HERE))
    assert ran(path) == []


def test_a_check_with_its_place_in_hand_lets_an_update_in_as_the_queue_holds_it_back(
        build, declare, holder, update, fake):
    path, _tree, _made = build
    declare(PASS)
    fake.rejoins = ["wait"]
    before = holder(checking.lock_file())
    comes = starting(update, "waits to rejoin")

    def say(line: str) -> None:
        if line.startswith(WAITING_HERE):
            before.stdin.close()
        comes(line)

    met(update, say=say)
    assert fake.calls == ["leave", "rejoin:True", "end"] and ran(path) == []


def test_a_check_with_lanes_and_its_place_in_hand_lets_an_update_in(
        build, lanes, holder, update, fake):
    path, _tree, _made = build
    lanes.configure()
    fake.rejoins = ["wait"]
    before = holder(checking.lock_file())
    holder(lanes.lane.lock)
    comes = starting(update, "waits to rejoin")

    def say(line: str) -> None:
        if "lane far (far-test) is busy" in line:
            before.stdin.close()
        comes(line)

    met(update, say=say)
    assert fake.calls == ["leave", "rejoin:True", "end"] and ran(path) == []


def test_a_check_whose_lane_the_queue_holds_it_back_from_lets_an_update_in(
        build, lanes, holder, update, fake):
    path, _tree, _made = build
    lanes.configure()
    fake.rejoins = ["wait"]
    update.locks = []
    holder(checking.lock_file())
    met(update, say=starting(update, "the queue's command count is full"))
    assert fake.calls == ["leave", "rejoin:False", "end"]
    assert ran(path) == [] and far_is_let_go(lanes)


# -- a command step of the user's own ---------------------------------------------------------


@pytest.mark.parametrize("comes", ["before", "in the line", "with the place"])
def test_a_command_step_lets_an_update_in_wherever_it_comes(
        stepped, holder, update, monkeypatch, comes):
    path, _tree, _made, _script = stepped(PASS)
    say = None
    if comes == "before":
        update.start()
    elif comes == "in the line":
        update.locks = []
        holder(checking.lock_file())
        say = starting(update, WAITING_HERE)
    else:
        comes_with_the_place(monkeypatch, update)
    met(update, step="staging", say=say)
    assert ran(path) == []


def test_a_command_step_holds_a_ticket_from_its_place_to_its_record(stepped, monkeypatch):
    path, _tree, _made, _script = stepped(PASS)
    seen: list[tuple[str, int, int]] = []
    run_held, remove = checking.run_held, quiet.remove

    def running(*args, **options):
        seen.append(("runs", len(quiet.live_tickets()), len(ran(path))))
        return run_held(*args, **options)

    def removed(ticket_path):
        seen.append(("let go", len(quiet.live_tickets()), len(ran(path))))
        return remove(ticket_path)

    monkeypatch.setattr(checking, "run_held", running)
    monkeypatch.setattr(quiet, "remove", removed)
    assert checking.check(ROUND, "B1", by="coder", step="staging").passed
    assert seen == [("runs", 1, 0), ("let go", 1, 1)] and quiet.live_tickets() == []


# -- a check on a lane ---------------------------------------------------------------------


@TO_A_LANE
def test_no_lane_is_asked_while_an_update_is_pending(build, lanes, holder, update, options):
    path, _tree, _made = build
    lanes.configure()
    if "lane" not in options:
        update.locks = []
        holder(checking.lock_file())
    update.start()
    met(update, **options)
    assert ran(path) == [] and lanes.lane.relayed() == []


def test_a_check_in_a_named_lanes_line_lets_an_update_in(build, lanes, holder, update):
    path, _tree, _made = build
    lanes.configure()
    holder(lanes.lane.lock)
    met(update, lane="far", say=starting(update, WAITING_THERE))
    # The session had ended by the wait, and with it the far side's ticket.
    assert [one["bytes"] < 4096 for one in lanes.lane.relayed()] == [True]
    assert check_line.tickets(lanes.lane.lock) == [] and ran(path) == []


def test_a_check_that_waits_for_a_named_lanes_shared_lock_lets_an_update_in(
        build, lanes, holder, update, tmp_path):
    path, _tree, _made = build
    shared = tmp_path / "scheduled.lock"
    lanes.configure(machine=f"shared_lock = {json.dumps(str(shared))}")
    holder(shared)
    met(update, lane="far", say=starting(update, "lane far:"))
    assert ran(path) == [] and far_is_let_go(lanes)


def test_a_check_that_polls_a_busy_lane_lets_an_update_in(build, lanes, holder, update):
    path, _tree, _made = build
    lanes.configure()
    update.locks = []
    holder(checking.lock_file())
    holder(lanes.lane.lock)
    met(update, say=starting(update, "lane far (far-test) is busy"))
    # Its polling session had ended before the wait.
    assert len(lanes.lane.relayed()) == 1 and ran(path) == []


@TO_A_LANE
def test_a_lane_placed_as_an_update_comes_is_let_go_before_the_build_is_sent(
        build, lanes, holder, update, monkeypatch, options):
    path, _tree, _made = build
    lanes.configure()
    if "lane" not in options:
        update.locks = []
        holder(checking.lock_file())
    monkeypatch.setattr(sending, "bundle_of",
                        lambda *_args, **_options: pytest.fail("the build was sent"))
    comes_with_the_place(monkeypatch, update)
    met(update, **options)
    assert ran(path) == [] and far_is_let_go(lanes)


@TO_A_LANE
def test_a_run_on_a_lane_holds_a_ticket_from_before_the_send_until_its_record(
        build, lanes, holder, monkeypatch, options):
    path, _tree, _made = build
    lanes.configure()
    if "lane" not in options:
        holder(checking.lock_file())
    seen: list[tuple[str, int, int]] = []
    bundle_of, remove = sending.bundle_of, quiet.remove

    def bundled(*args, **more):
        seen.append(("sent", len(quiet.live_tickets()), len(ran(path))))
        return bundle_of(*args, **more)

    def removed(ticket_path):
        seen.append(("let go", len(quiet.live_tickets()), len(ran(path))))
        return remove(ticket_path)

    monkeypatch.setattr(sending, "bundle_of", bundled)
    monkeypatch.setattr(quiet, "remove", removed)
    done = checking.check(ROUND, "B1", by="coder", **options)
    assert done.passed and done.lane == "far"
    assert seen == [("sent", 1, 0), ("let go", 1, 1)] and quiet.live_tickets() == []


@pytest.mark.parametrize("project", ["", 'check_places = ["far", "here"]'],
                         ids=["no list", "a list"])
def test_no_lane_session_of_a_check_is_open_as_it_waits_for_an_update(
        build, lanes, holder, update, monkeypatch, project):
    """Each session takes a while to end once it is let go, as one over ssh may."""
    path, _tree, _made = build
    lanes.configure(project=project)
    opened: list = []
    open_at_the_wait: list[bool] = []

    class SlowToEnd(sending._Session):
        def __init__(self, argv):
            super().__init__(argv)
            opened.append(self)

        def end(self, wait_s):
            time.sleep(1.0)
            return super().end(wait_s)

    waits = quiet.wait_clear

    def waiting(**options) -> None:
        open_at_the_wait.extend(one.popen.poll() is None for one in opened)
        waits(**options)

    monkeypatch.setattr(sending, "_Session", SlowToEnd)
    monkeypatch.setattr(quiet, "wait_clear", waiting)
    update.locks = []
    holder(checking.lock_file())
    holder(lanes.lane.lock)
    met(update, say=starting(update, "lane far (far-test) is busy"))
    assert open_at_the_wait and not any(open_at_the_wait)
    assert ran(path) == []


def not_ready(lanes) -> None:  # noqa: F811 -- the fixture's value
    lanes.configure(
        lane=f"preflight = [{json.dumps(shlex.join([PY, '-c', 'raise SystemExit(3)']))}]")


def test_a_lane_that_is_not_ready_leaves_no_ticket_as_the_check_waits_on(
        build, lanes, holder):
    path, _tree, _made = build
    not_ready(lanes)
    held = holder(checking.lock_file())
    waiting: list[list] = []

    def say(line: str) -> None:
        if "is not ready" in line:
            waiting.append(quiet.live_tickets())
            assert quiet.ticket_name() is None
            held.stdin.close()

    done = checking.check(ROUND, "B1", by="coder", say=say)
    assert waiting == [[]] and done.passed and done.lane is None
    assert len(ran(path)) == 1 and quiet.live_tickets() == []


def test_a_check_back_in_the_line_after_a_lane_was_not_ready_lets_an_update_in(
        build, lanes, holder, update):
    path, _tree, _made = build
    not_ready(lanes)
    update.locks = []
    holder(checking.lock_file())
    met(update, say=starting(update, "is not ready"))
    assert ran(path) == []


@pytest.mark.parametrize("options", [{"lane": "far"}, {"wait": False}],
                         ids=["named", "coordinated-no-wait"])
def test_a_check_refused_by_a_lane_that_is_not_ready_leaves_no_ticket(
        build, lanes, holder, options):
    not_ready(lanes)
    if "lane" not in options:
        holder(checking.lock_file())
    with pytest.raises(Refused):
        checking.check(ROUND, "B1", by="coder", **options)
    assert quiet.live_tickets() == [] and quiet.ticket_name() is None


# -- an update beside checks on a lane, each a process of its own --------------------------

#: The check of these: notes that it began, then waits until `go` is there.
HELD_CHECK = """
import sys, time
from pathlib import Path
shared = Path(sys.argv[1])
with open(shared / "began", "a") as fh:
    fh.write("began\\n")
while not (shared / "go").exists():
    time.sleep(0.05)
"""

#: The update: notes how many runs of the check are on record as it works.
UPDATE = """
import sys
from pathlib import Path
log = Path(sys.argv[1]).read_text(encoding="utf-8")
Path(sys.argv[2]).write_text(str(log.count("check.ran")), encoding="utf-8")
"""


def test_an_update_waits_for_a_check_on_a_named_lane_and_a_new_one_asks_no_lane(
        build, lanes, tmp_path):
    path, _tree, _made = build
    shared = tmp_path / "shared"
    shared.mkdir()
    script = tmp_path / "held_check.py"
    script.write_text(HELD_CHECK, encoding="utf-8")
    lanes.words = [PY, str(script), str(shared)]
    lanes.configure()
    updated = shared / "updated"
    procs: list[subprocess.Popen] = []

    def start(name: str, *words: str) -> subprocess.Popen:
        with open(shared / f"{name}.txt", "w", encoding="utf-8") as out_fh:
            procs.append(subprocess.Popen([PY, "-m", "moxi", "rounds", *words],
                                          stdout=out_fh, stderr=subprocess.STDOUT,
                                          env=dict(os.environ)))
        return procs[-1]

    def began() -> int:
        file = shared / "began"
        return len(file.read_text().splitlines()) if file.exists() else 0

    try:
        first = start("first", "check", ROUND, "B1", "--lane", "far")
        wait_for(began, timeout=PROC_WAIT_S)
        assert len(quiet.live_tickets()) == 1
        update = start("update", "quiet", "--patience-minutes", "0", "--",
                       PY, "-c", UPDATE, str(path), str(updated))
        wait_for(lambda: quiet.live_pending() is not None, timeout=PROC_WAIT_S)
        second = start("second", "check", ROUND, "B1", "--lane", "far")
        # The second waits for the update, which waits for the first.
        with pytest.raises(subprocess.TimeoutExpired):
            second.wait(quiet.POLL_S)
        assert update.poll() is None and first.poll() is None and not updated.exists()
        assert began() == 1 and len(quiet.live_tickets()) == 1
        assert lanes.lane.relayed() == [] and check_line.tickets(lanes.lane.lock) == []

        (shared / "go").write_text("", encoding="utf-8")
        assert first.wait(PROC_WAIT_S) == 0 and update.wait(PROC_WAIT_S) == 0
        assert updated.read_text(encoding="utf-8") == "1"
        assert second.wait(PROC_WAIT_S) == 0
        assert began() == 2 and len(ran(path)) == 2 and quiet.live_tickets() == []
    except BaseException:
        for one in sorted(shared.glob("*.txt")):
            print(f"-- {one.name}\n{one.read_text(encoding='utf-8')}", file=sys.stderr)
        raise
    finally:
        for one in procs:
            if one.poll() is None:
                one.kill()
                one.wait()
