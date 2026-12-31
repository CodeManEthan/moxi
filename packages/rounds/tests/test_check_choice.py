"""Where a check runs in a project that names its places in order (`check_places`): the
order between this machine and lanes, what lets this machine count after a lane, the
flags that name a place, what the record says, and what an update, the launcher's count
and a stall do to the wait. Each lane is a stand-in with a check line of its own."""

from __future__ import annotations

import functools
import json
import shlex
import threading
import time
from pathlib import Path

import pytest
from quiet_kit import update  # noqa: F401 -- a fixture
from test_check import PY, ROUND, build, ran, repo  # noqa: F401 -- fixtures
from test_check_driver import build_lock, check, count, on_line  # noqa: F401 -- a fixture
from test_lane_check import SCRIPT, UNREACHABLE
from test_lane_send import Lane
from test_quiet_places import met

from moxi_rounds import check_line, check_places, checking, cloud_send, quiet, sending, write
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

#: What stands in for a lane's machine that takes the session and never answers.
SILENT = [PY, "-c", "import sys; sys.stdin.read()"]
#: A lane's preflight that fails, so the lane is not ready.
NOT_READY = shlex.join([PY, "-c", "raise SystemExit(2)"])
#: The words a busy lane is passed over with.
BUSY = "lane first (first-test) is busy"
ALL = '["first", "second", "here"]'


class Places:
    """The project `proj-a` with the lanes `first` and `second`."""

    def __init__(self, write_config, tmp_path: Path):
        self.write_config = write_config
        self.first = Lane(tmp_path / "one", grace_s=checking.GRACE_S, name="first",
                          host="first-test")
        self.second = Lane(tmp_path / "two", grace_s=checking.GRACE_S, name="second",
                           host="second-test")
        self.script = tmp_path / "lane_check.py"
        self.script.write_text(SCRIPT, encoding="utf-8")

    def set(self, places: str | None, *, first: str = "", second: str = "",
            pick: str | None = None, more: str = "") -> None:
        """Write the config: the order `places`, what each lane's project table holds,
        and `pick`, what the package pick runs."""
        assert self.first.table and self.second.table
        words = shlex.join([PY, str(self.script), str(checking.lock_file())])
        table = [f"command = {json.dumps(words)}", "timeout_s = 60"]
        if pick is not None:
            table += [f"scoped = {json.dumps(words + ' {base}')}",
                      f"pick = {{ command = {json.dumps(shlex.join([PY, '-c', pick]))} }}"]
        self.write_config(
            f"[projects.proj-a]\ncheck = {{ {', '.join(table)} }}\n"
            + ("" if pick is None else 'land = "queue"\n')
            + ("" if places is None else f"check_places = {places}\n") + more
            + f"[projects.proj-a.lanes.first]\n{first}\n"
              f"[projects.proj-a.lanes.second]\n{second}\n")


@pytest.fixture
def places(build, write_config, tmp_path, fenced, monkeypatch):  # noqa: F811
    monkeypatch.setattr(checking, "LANE_POLL_S", 0.1)
    # A wait whose lanes and line stay as they are ends red here, not with the whole run.
    monkeypatch.setattr(check_line, "STALL_S", 60.0)
    return Places(write_config, tmp_path)


def packages(*names: str) -> str:
    return f"import json; print(json.dumps({{'packages': {list(names)!r}}}))"


def the_run(build) -> dict:  # noqa: F811 -- the fixture's value
    [event] = ran(build[0])
    return event


def over(event: dict) -> dict:
    """The places a record says were passed over, with the reason of each."""
    return {one["place"]: one["why"] for one in event["passed_over"]}


def nothing_left() -> bool:
    lock_path = checking.lock_file()
    return check_line.records(lock_path) == [] and check_line.lane_owners(lock_path) == {}


# -- the order ----------------------------------------------------------------------------


@pytest.mark.parametrize("order, place", [
    ('["here", "first"]', "here"), ('["first", "here"]', "first"),
    ('["second", "first", "here"]', "second"), ('["first"]', "first")])
def test_with_every_place_free_the_first_of_the_list_runs_the_check(
        build, places, order, place):
    places.set(order)
    said: list[str] = []
    assert check(say=said.append).passed
    event = the_run(build)
    assert (event["place"], event["passed_over"]) == (place, [])
    assert f"this check runs on {check_places.named(place)}" in said
    assert nothing_left()


@pytest.mark.parametrize("wait", [True, False])
def test_a_busy_lane_gives_way_to_this_machine_and_the_record_says_why(
        build, places, holder, wait):
    places.set('["first", "here"]')
    holder(places.first.lock)
    assert check(wait=wait).passed
    event = the_run(build)
    assert event["place"] == "here" and over(event)["first"].startswith(BUSY)
    assert nothing_left()


@pytest.mark.parametrize("wait", [True, False])
def test_with_the_lanes_machines_off_a_build_runs_here_and_its_record_says_why(
        build, places, wait):
    places.first.ssh = places.second.ssh = UNREACHABLE
    places.set(ALL)
    assert check(wait=wait).passed
    event = the_run(build)
    assert event["place"] == "here" and list(over(event)) == ["first", "second"]
    assert all("no route to host" in why for why in over(event).values())


def test_a_lane_that_is_not_ready_is_out_and_the_next_place_is_tried(build, places):
    places.set(ALL, first=f"preflight = [{json.dumps(NOT_READY)}]")
    assert check().passed
    event = the_run(build)
    assert event["place"] == "second" and list(over(event)) == ["first"]
    assert len(places.first.relayed()) == 1


@pytest.mark.parametrize("order", [None, ALL], ids=["no list", "a list"])
@pytest.mark.parametrize("wait", [True, False])
def test_a_place_lost_before_the_build_is_sent_leaves_no_ticket_of_the_gate(
        build, places, holder, monkeypatch, order, wait):
    """The lane says it has a place, and the check's ticket no longer owns the lane."""
    places.set(order)
    holder(checking.lock_file())
    if wait:
        holder(places.second.lock)
    place_away, look = check_line.place_away, checking._look_at_gate
    placed: list[int] = []
    looks: list[int] = []

    def lost_once(*args):
        placed.append(len(quiet.live_tickets()))
        return None if len(placed) == 1 else place_away(*args)

    def looking(held) -> None:
        if placed:
            looks.append(len(quiet.live_tickets()))
        look(held)

    monkeypatch.setattr(check_line, "place_away", lost_once)
    monkeypatch.setattr(checking, "_look_at_gate", looking)
    assert check(wait=wait).passed
    assert placed == [1, 1] and looks and set(looks) == {0}
    event = the_run(build)
    # Waiting, it asks the same lane again; else it goes on to the next one.
    assert event["place"] == ("first" if wait else "second")
    if order is not None:
        assert over(event) == ({} if wait else {
            "first": "lane first lost its place before the bundle"})
    assert nothing_left() and quiet.live_tickets() == []


class _Ahead:
    """The `time` module as sending reads it, its monotonic clock `ahead_s` later."""

    ahead_s = 0.0

    def __getattr__(self, name):
        return getattr(time, name)

    def monotonic(self) -> float:
        return time.monotonic() + self.ahead_s


def test_a_silent_lane_holds_this_machine_back_until_its_time_is_up(
        build, places, monkeypatch):
    places.first.ssh = SILENT
    # The lane's time runs out at its second poll, whatever the machine's load: the
    # lane's clock is moved past its answer's time there, not waited out.
    clock = _Ahead()
    monkeypatch.setattr(sending, "time", clock)
    places.set('["first", "here"]')
    takes: list = []
    on_poll = check_line.own_lanes

    def seen(lock_path, own, lanes=None, **how):
        takes.append(check_line.ticket_at(own).fields[check_line.TAKES])
        if len(takes) == 2:
            clock.ahead_s = 2 * (places.first.table["connect_timeout_s"]
                                 + sending.ANSWER_WAIT_S)
        return on_poll(lock_path, own, lanes, **how)

    monkeypatch.setattr(check_line, "own_lanes", seen)
    assert check().passed
    event = the_run(build)
    assert event["place"] == "here" and "gave no answer" in over(event)["first"]
    assert len(takes) > 1 and {tuple(one) for one in takes} == {("first",)}


def test_a_check_that_waits_for_a_lane_alone_is_ahead_of_nobody_here(
        build, places, holder):
    """The other check takes this machine at its first try, behind the older ticket."""
    places.set('["first"]')
    busy = holder(places.first.lock)
    done: list = []

    def other() -> None:
        [ticket] = check_line.tickets(checking.lock_file())
        assert not check_line.takes_here(ticket)
        done.append(check(urgent=True, wait=False))
        busy.stdin.close()

    checking_too = check(say=on_line(BUSY, other))
    assert done[0].passed and done[0].lane is None
    # The other's result was recorded while this one waited, so nothing ran twice.
    assert checking_too.while_waiting and len(ran(build[0])) == 1


def earlier_ticket(lane: str) -> Path:
    return check_line.take(checking.lock_file(), {
        **check_line.me(), write.ROUND: "proj-a/earlier", "stage": "B1", "step": "check",
        "repo": "proj-a", "lanes": [lane], check_line.TAKES: [lane]})


@pytest.mark.parametrize("wait", [True, False])
def test_a_lane_left_to_an_earlier_check_lets_this_machine_count(build, places, wait):
    places.set('["first", "here"]')
    earlier = earlier_ticket("first")
    assert check(wait=wait).passed
    check_line.leave(checking.lock_file(), earlier)
    event = the_run(build)
    assert event["place"] == "here" and "earlier" in over(event)["first"]
    assert places.first.relayed() == []


def test_the_second_waiter_of_a_lane_goes_there_once_the_first_is_gone(build, places):
    places.set('["first"]')
    earlier = earlier_ticket("first")
    threading.Timer(1.0, check_line.leave, (checking.lock_file(), earlier)).start()
    assert check().passed
    assert the_run(build)["place"] == "first"


def test_a_lane_that_frees_while_this_machine_is_held_gets_the_check(
        build, places, holder):
    places.set('["here", "first"]')
    held, busy = holder(checking.lock_file()), holder(places.first.lock)
    assert check(say=on_line(BUSY, busy.stdin.close)).passed
    held.stdin.close()
    event = the_run(build)
    assert event["place"] == "first" and list(over(event)) == ["here"]


# -- what fits ------------------------------------------------------------------------------


@pytest.mark.parametrize("picked, place", [(("a",), "first"), (("a", "b"), "here"),
                                           (("web",), "here")])
def test_a_build_the_lane_does_not_take_runs_here_and_a_small_one_goes_there(
        build, places, picked, place):
    places.set('["first", "here"]', first='packages_max = 1\nnot_packages = ["web"]',
               pick=packages(*picked))
    assert check().passed
    event = the_run(build)
    assert (event["place"], event["pick"]) == (place, list(picked))
    assert ("first" in over(event)) == (place == "here")
    assert (places.first.relayed() == []) == (place == "here")


def test_a_build_that_fits_no_place_runs_nowhere_unless_a_place_is_named(
        build, places, capsys):
    places.set('["first"]', first="packages_max = 1", pick=packages("a", "b"))
    with pytest.raises(Refused) as raised:
        check()
    [one] = raised.value.unmet
    assert "lane first: this build's pick holds 2 packages" in one.reason
    assert f"moxi rounds check {ROUND} B1 --local, or --lane NAME" in one.fix
    assert ran(build[0]) == [] and nothing_left() and places.first.relayed() == []

    assert main(["check", ROUND, "B1", "--local"]) == 0
    event = the_run(build)
    assert event["place"] == "here" and "passed_over" not in event
    assert check(lane="first").lane == "first"


def test_a_pick_that_fails_turns_the_check_away_from_no_place(build, places):
    places.set('["first", "here"]', first="packages_max = 1", pick="raise SystemExit(3)")
    said: list[str] = []
    assert check(say=said.append).passed
    assert the_run(build)["place"] == "first"
    assert any("so every place fits this check" in line for line in said)


def test_a_full_check_goes_only_to_places_without_limits(build, places):
    places.set('["first", "second"]', first="packages_max = 9", pick=packages("a"))
    assert check(full=True).passed
    event = the_run(build)
    assert (event["place"], event["full"], list(over(event))) == ("second", True, ["first"])

    places.set('["first"]', first="packages_max = 9", pick=packages("a"))
    assert check(full=True).passed
    assert ran(build[0])[-1]["place"] == "here"


# -- a place named by a person ----------------------------------------------------------------


@pytest.mark.parametrize("given, place", [
    ({"local": True}, "here"), ({"urgent": True}, "here"), ({"lane": "second"}, "second")])
def test_a_named_place_runs_the_check_whatever_the_order_and_beside_a_driver(
        build, places, holder, given, place):
    places.set('["first"]')
    holder(build_lock())
    assert check(wait=False, **given).passed
    assert the_run(build)["place"] == place and places.first.relayed() == []


def test_local_and_a_lane_are_not_given_together(build, places):
    places.set(ALL)
    with pytest.raises(BadArgument, match="--lane sends it to another"):
        check(local=True, lane="first")


def test_local_is_refused_in_a_project_that_names_no_places(build, places):
    places.set(None)
    with pytest.raises(BadArgument, match="it runs here already"):
        check(local=True)


# -- a check that does not wait -----------------------------------------------------------------


@pytest.mark.parametrize("order", ['["here", "first"]', '["first", "here"]'])
def test_a_check_that_does_not_wait_names_every_place_that_could_not_start_it(
        build, places, holder, order):
    places.set(order)
    holder(checking.lock_file())
    holder(places.first.lock)
    with pytest.raises(Refused) as raised:
        check(wait=False)
    reason = raised.value.unmet[0].reason
    assert "this machine: " in reason and BUSY in reason
    assert ran(build[0]) == [] and nothing_left()


# -- waits that end with nothing ------------------------------------------------------------------


def test_with_no_place_left_the_command_ends_as_one_worth_running_again(
        build, places, capsys):
    places.set('["first"]', first=f"preflight = [{json.dumps(NOT_READY)}]")
    assert main(["check", ROUND, "B1"]) == checking.TRY_AGAIN_EXIT
    assert "no place is left to start this check: lane first: " in capsys.readouterr().err
    assert ran(build[0]) == [] and nothing_left()


def test_a_stalled_wait_for_a_lane_is_worth_running_again_only_with_a_list(
        build, places, holder, monkeypatch):
    monkeypatch.setattr(check_line, "STALL_S", 0.3)
    holder(places.first.lock)
    places.set('["first"]')
    with pytest.raises(cloud_send.NoResult, match="check line stalled"):
        check()
    assert nothing_left()

    holder(checking.lock_file())
    holder(places.second.lock)
    places.set(None)
    with pytest.raises(Refused, match="check line stalled"):
        check()


def test_a_stalled_line_here_is_worth_running_again_only_with_a_list(
        build, places, holder, monkeypatch):
    monkeypatch.setattr(check_line, "slot", functools.partial(check_line.slot, stall_s=0.3))
    holder(checking.lock_file())
    places.set('["here"]')
    with pytest.raises(cloud_send.NoResult, match="check line stalled"):
        check()
    with pytest.raises(Refused, match="check line stalled"):
        check(urgent=True)


# -- the launcher's count and an update of the install ---------------------------------------------


def test_the_count_is_left_for_the_lanes_and_rejoined_with_the_place_here(
        build, places, holder, count):  # noqa: F811
    places.set('["first", "here"]')
    holder(places.first.lock)
    assert check().passed
    assert the_run(build)["place"] == "here"
    assert count.calls == ["leave", "rejoin:True"]


def test_the_count_is_rejoined_before_a_lane_starts_the_check(
        build, places, count):  # noqa: F811
    places.set('["first", "here"]')
    assert check().passed
    assert the_run(build)["place"] == "first"
    assert count.calls == ["leave", "rejoin:False"]


def test_an_update_is_let_in_while_a_check_waits_for_its_lanes(
        build, places, holder, update):  # noqa: F811
    places.set('["first"]')
    holder(places.first.lock)
    update.locks = [build_lock(), checking.lock_file()]
    met(update, say=on_line(BUSY, update.start))
    assert ran(build[0]) == [] and check_line.lane_owners(checking.lock_file()) == {}
