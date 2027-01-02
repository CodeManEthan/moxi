"""The choice of a build's place with the cloud in its project's list (`check_places`): the
machines named ahead of it, its own line, the wait while the cloud is full or takes
nothing and the way back to it, a cloud that is the only place, and what ends each
wait. The cloud is a stand-in, each lane a stand-in with a check line of its own."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from quiet_kit import update  # noqa: F401 -- a fixture
from test_check import PY
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_choice import NOT_READY, packages
from test_check_driver import build_lock, count  # noqa: F401 -- a fixture
from test_check_in_cloud import ROUND, configure, events  # noqa: F401 -- configure is a fixture
from test_check_in_cloud_send import (  # noqa: F401 -- cloud, start_set and waits are fixtures
    BOOKED, FAILS, HOLDER, LINK, PASSES, WAIT_S, a_run_here, answer, at_sleep, book, cloud,
    no_remote, plant, start_set, started, the_note, the_turn_is_free, toml, waits)
from test_check_parked import COMES_BACK, LEAVES, park, refusal, release, set_level
from test_lane_send import Lane
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import (check_driver, check_line, check_places, checking, cloud_check, cloud_place,
                         cloud_send, log, quiet, write)
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused

AWAY = {"status": 503, "refused": "away"}
CLOUD_FIRST = '["cloud", "here"]'


@pytest.fixture
def place(waits, write_config, tmp_path, monkeypatch):  # noqa: F811 -- the fixture's value
    """The build of `waits` in a project that names its places. `set(order)` writes the
    config, with `cloud` in its `cloud_check`, the keys of the lane `first`, `pick` as what
    the package pick runs, and `runs` as the check. The waits for a machine take their time
    from the same clock as the cloud's, but where the lane has a table: its sessions are
    real processes, so there they take real time."""
    first = Lane(tmp_path / "one", grace_s=checking.GRACE_S, name="first", host="first-test")

    def set_(order: str, *, lane: str | None = None, pick: str | None = None,
             runs: str = PASSES, **table) -> None:
        said = {"start": "check", "wait_s": WAIT_S, **table}
        words = {"command": FAILS, "scoped": runs}
        if pick is not None:
            words["pick"] = {"command": shlex.join([PY, "-c", pick])}
        assert first.table
        if lane is not None:
            monkeypatch.setattr(checking, "_monotonic", time.monotonic)
            monkeypatch.setattr(checking, "_sleep", time.sleep)
        write_config(f'[projects.proj-a]\nland = "queue"\ncheck_by = "cloud"\n'
                     f"check_places = {order}\ncloud_check = {toml(said)}\n"
                     f"check = {toml(words)}\n"
                     + ("" if lane is None else f"[projects.proj-a.lanes.first]\n{lane}\n"))

    def sleep(wait_s: float) -> None:
        waits.passed[0] += wait_s
        waits.polls += 1
        assert waits.polls < 2500, "the check waits without end"
        waits.on_poll()

    waits.polls, waits.on_poll = 0, lambda: None
    monkeypatch.setattr(checking, "LANE_POLL_S", 0.1)
    monkeypatch.setattr(cloud_place, "_monotonic", lambda: waits.passed[0])
    monkeypatch.setattr(check_driver, "_monotonic", lambda: waits.passed[0])
    monkeypatch.setattr(checking, "_monotonic", lambda: waits.passed[0])
    monkeypatch.setattr(checking, "_sleep", sleep)
    waits.set, waits.first = set_, first
    waits.request = lambda: events(waits.path, cloud_check.REQUESTED)[-1]
    waits.runs = lambda: events(waits.path, checking.RAN)
    return waits


@pytest.fixture
def longer_line_poll(monkeypatch):
    """Advance the fake check-line clock ten seconds per poll in long cloud waits."""
    monkeypatch.setattr(check_line, "LINE_POLL_S", 10.0)


def _count_real_polls(place, monkeypatch) -> None:
    """A lane table keeps the real clock, so the stand-in's sessions take real time. Count
    each machines-line poll on that clock and call `place.on_poll`."""

    def sleep(wait_s: float) -> None:
        place.polls += 1
        assert place.polls < 80, "the check waits without end"
        place.on_poll()
        time.sleep(wait_s)

    monkeypatch.setattr(checking, "_sleep", sleep)


def line() -> list[check_line.Ticket]:
    return check_line.records(checking.lock_file())


def nothing_held() -> bool:
    """Whether no ticket, turn or lock of a check is left."""
    from moxi import files

    with files.lock(build_lock(), timeout_s=0):
        pass
    return line() == [] and the_turn_is_free() and quiet.live_tickets() == []


def the_run(place) -> dict:
    [event] = place.runs()
    return event


def over(event: dict) -> dict:
    return {one["place"]: one["why"] for one in event["passed_over"]}


def another(name: str = "proj-a/other", **more) -> Path:
    """The ticket of another check of the project that waits for the cloud to come back."""
    return check_line.take(checking.lock_file(), {
        **check_line.me(), write.ROUND: name, "stage": "B1", "step": "check",
        "repo": "proj-a", check_line.TAKES: [], check_line.FOR_CLOUD: True, **more})


# -- the cloud takes checks ----------------------------------------------------------------


@pytest.mark.parametrize("options", [{}, {"wait_for_result": False, "if_due": True}],
                         ids=["--wait", "--if-due"])
def test_a_cloud_named_first_gets_the_check_though_this_machine_is_free(place, options):
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(2, place.answer)

    done = place.run(**options)

    assert done.state == "green" and done.sends
    assert place.kinds() == ["check.requested", "check.sending", "check.sent", "check.ran"]
    assert the_run(place)["place"] == "cloud" and nothing_held()
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0


def test_a_red_from_the_cloud_ends_the_check_and_no_machine_runs_it(place):
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, lambda: place.answer(exit=1, failed_ids=["t::broken"]))
    assert place.run().state == "red"
    assert the_run(place)["place"] == "cloud"


@pytest.mark.parametrize("order, runs_at", [
    ('["here", "cloud"]', "here"), ('["first", "cloud"]', "first"),
    ('["first", "here", "cloud"]', "first"), ('["here", "first", "cloud"]', "here")])
def test_a_machine_named_ahead_of_the_cloud_runs_the_check_when_it_can_start_it_now(
        place, order, runs_at):
    place.set(order, lane="")
    ran = place.run()
    assert ran.passed and the_run(place)["place"] == runs_at
    assert place.kinds() == ["check.ran"] and not place.cloud.fires and nothing_held()


@pytest.mark.parametrize("order", ['["here", "cloud"]', '["first", "cloud", "here"]',
                                   '["first", "here", "cloud"]'])
def test_busy_machines_ahead_of_the_cloud_are_asked_once_and_not_waited_for(
        place, holder, order):
    place.set(order, lane="")
    holder(checking.lock_file())
    holder(place.first.lock)
    tickets = []
    place.cloud.answers = [lambda: (tickets.extend(line()), started())[1]]
    place.on_sleep = at_sleep(1, place.answer)

    assert place.run().state == "green"

    assert place.polls == 0 and len(place.cloud.fires) == 1
    # Its ticket took no machine while it was sent, and stood no longer than that.
    assert [one.fields[check_line.TAKES] for one in tickets] == [[]]
    assert nothing_held()


def test_a_full_cloud_is_waited_for_and_not_passed_over(place):
    place.set(CLOUD_FIRST, at_once=1)
    counted = cloud_send.Sessions("proj-a")
    assert counted.add("another", wait_s=WAIT_S, at_once=1)
    during = []

    def free():
        assert the_turn_is_free()
        if place.polls < 3:
            [mine] = line()
            during.append((mine.fields[check_line.FOR_CLOUD], mine.fields[check_line.TAKES],
                           place.kinds()))
        if place.polls == 3:
            counted.remove("another")

    place.on_poll = free
    place.on_sleep = at_sleep(1, place.answer)

    assert place.run().state == "green"

    assert during and all(flag is True and takes == [] and kinds == []
                          for flag, takes, kinds in during)
    assert the_run(place)["place"] == "cloud" and "passed_over" not in the_run(place)
    assert not any("passed over the cloud" in said for said in place.said)
    assert place.passed[0] < WAIT_S and place.polls > 0
    assert any("waiting to send: 1 of proj-a's cloud sessions going, at most 1 at once"
               in said for said in place.said)
    assert nothing_held()


def _fill(place) -> cloud_send.Sessions:
    counted = cloud_send.Sessions("proj-a")
    assert counted.add("another", wait_s=WAIT_S, at_once=1)
    return counted


@pytest.mark.parametrize("order, runs_at", [
    ('["here", "cloud"]', "here"), ('["first", "cloud"]', "first")])
def test_a_machine_ahead_of_a_full_cloud_takes_the_check_when_it_frees(
        place, holder, monkeypatch, order, runs_at):
    # A lane table keeps the real clock. This machine does not, so its poll stays on the
    # test clock.
    place.set(order, at_once=1, **({} if runs_at == "here" else {"lane": ""}))
    if runs_at != "here":
        _count_real_polls(place, monkeypatch)
    _fill(place)
    held = holder(checking.lock_file() if runs_at == "here" else place.first.lock)
    waited = []

    def frees():
        if line():
            waited.append(line()[0].fields.get(check_line.FOR_CLOUD) is True)
        if place.polls == 3:
            held.communicate(timeout=30)

    place.on_poll = frees
    assert place.run().passed
    assert the_run(place)["place"] == runs_at and True in waited
    assert place.kinds() == ["check.ran"] and not place.cloud.fires
    assert "cloud" not in over(the_run(place)) and nothing_held()


def test_a_machine_named_after_a_full_cloud_is_not_asked(place, monkeypatch):
    place.set('["cloud", "first"]', lane="", at_once=1)
    _count_real_polls(place, monkeypatch)
    counted = _fill(place)

    def free():
        if place.polls == 4:
            counted.remove("another")

    place.on_poll = free
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert the_run(place)["place"] == "cloud"
    assert place.first.relayed() == [] and place.first.tree_dirs() == []
    assert nothing_held()


def test_a_cloud_place_freeing_as_a_lane_offers_takes_the_check_alone(
        place, holder, monkeypatch):
    place.set('["first", "cloud"]', lane="", at_once=1)
    _count_real_polls(place, monkeypatch)
    counted = _fill(place)
    held = holder(place.first.lock)

    def both():
        if place.polls == 2:
            held.communicate(timeout=30)
            counted.remove("another")

    place.on_poll = both
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert the_run(place)["place"] == "cloud" and place.first.tree_dirs() == []
    assert nothing_held()


# -- a place in the cloud that frees while an earlier check waits for it -------------------


def _after_the_cloud(place, monkeypatch, after: str, *, turn: bool, holder,
                     at_once: int | None = None):
    """Set `["cloud", after]`, `after` being this machine or the lane, and with `turn`
    hold the project's turn in another process; the process holding it, or None."""
    place.set(f'["cloud", "{after}"]', **({} if at_once is None else {"at_once": at_once}),
              **({"lane": ""} if after == "first" else {}))
    if after == "first":
        _count_real_polls(place, monkeypatch)
    return holder(cloud_send.turn_lock("proj-a")) if turn else None


def _nothing_after_the_cloud(place, after: str) -> None:
    """The check ran in the cloud, and the machine named after it ran nothing."""
    assert the_run(place)["place"] == "cloud"
    if after == "first":
        assert place.first.relayed() == [] and place.first.tree_dirs() == []


AFTER_CLOUD = pytest.mark.parametrize("after, turn", [
    ("here", False), ("here", True), ("first", False)],
    ids=["here", "turn-held", "lane"])


@AFTER_CLOUD
def test_a_place_that_frees_for_an_earlier_check_leaves_the_machines_after_the_cloud(
        place, holder, monkeypatch, after, turn):
    other = _after_the_cloud(place, monkeypatch, after, turn=turn, holder=holder,
                             at_once=1)
    counted = _fill(place)
    earlier = another("proj-a/earlier")

    def steps():
        if place.polls == 3:
            counted.remove("another")  # the place frees; the earlier check is next
        if place.polls == 6:
            # The earlier check has taken the place.
            counted.add("earlier", wait_s=WAIT_S, at_once=1)
            check_line.leave(checking.lock_file(), earlier)
        if place.polls == 9 and other is not None:
            other.communicate(timeout=30)
        if place.polls == 12:
            counted.remove("earlier")

    place.on_poll = steps
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    _nothing_after_the_cloud(place, after)
    assert len(place.cloud.fires) == 1 and place.polls >= 12 and nothing_held()


@AFTER_CLOUD
def test_a_check_that_comes_as_a_place_is_free_stays_behind_an_earlier_one_waiting(
        place, holder, monkeypatch, after, turn):
    other = _after_the_cloud(place, monkeypatch, after, turn=turn, holder=holder)
    earlier = another("proj-a/earlier")  # it waits, and the free place is not taken yet

    def steps():
        if place.polls == 3:
            assert not place.cloud.fires
            check_line.leave(checking.lock_file(), earlier)
        if place.polls == 5 and other is not None:
            other.communicate(timeout=30)

    place.on_poll = steps
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    _nothing_after_the_cloud(place, after)
    assert len(place.cloud.fires) == 1 and place.polls >= 3 and nothing_held()


def test_a_place_that_frees_as_the_check_takes_its_ticket_goes_to_the_earlier_one(
        place, monkeypatch):
    place.set(CLOUD_FIRST, at_once=1)
    counted = _fill(place)
    earlier = another("proj-a/earlier")
    real, freed = check_line.take, []

    def take(lock_path, fields):
        taken = real(lock_path, fields)
        if fields.get(write.ROUND) == ROUND and not freed:
            # Between the check's choice and its first go to the cloud.
            freed.append(counted.remove("another"))
        return taken

    def steps():
        if place.polls == 3:
            assert freed and not place.cloud.fires
            check_line.leave(checking.lock_file(), earlier)

    monkeypatch.setattr(check_line, "take", take)
    place.on_poll = steps
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert the_run(place)["place"] == "cloud" and place.polls >= 3
    assert len(place.cloud.fires) == 1 and nothing_held()


def test_the_first_check_waiting_for_a_full_cloud_gets_the_place(place):
    place.set('["cloud"]', at_once=1)
    counted = _fill(place)
    earlier = another("proj-a/earlier")

    def steps():
        if place.polls == 1:
            another("proj-a/later")
        if place.polls == 3:
            assert not place.cloud.fires
            check_line.leave(checking.lock_file(), earlier)
        if place.polls == 5:
            counted.remove("another")

    place.on_poll = steps
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert len(place.cloud.fires) == 1
    later = next(one.path for one in line()
                 if one.fields.get(write.ROUND) == "proj-a/later")
    check_line.leave(checking.lock_file(), later)
    assert nothing_held()


def test_a_higher_level_goes_ahead_of_a_check_waiting_for_the_full_cloud(
        place, monkeypatch):
    monkeypatch.setattr(checking, "LEVEL_READ_S", 0.4)
    place.set('["cloud"]', at_once=1)
    counted = _fill(place)
    earlier = another()

    def raise_then_free():
        if place.polls == 2:
            set_level(place.path, "priority", side="before")
        if place.polls == 3:
            assert not place.cloud.fires
        if place.polls == 5:
            counted.remove("another")

    place.on_poll = raise_then_free
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert len(place.cloud.fires) == 1
    assert check_line.ticket_at(earlier) is not None
    check_line.leave(checking.lock_file(), earlier)
    assert nothing_held()


def test_a_check_only_the_cloud_fits_waits_out_a_full_cloud(place, longer_line_poll):
    place.set('["cloud"]', at_once=1)
    counted = _fill(place)
    takes = []

    def watch():
        if line():
            takes.append(tuple(line()[0].fields[check_line.TAKES]))
        if place.passed[0] >= WAIT_S + 10:
            counted.remove("another")

    place.on_poll = watch
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert place.passed[0] >= WAIT_S and set(takes) == {()}
    assert "took nothing" not in " ".join(place.said)
    assert nothing_held()


def test_a_full_cloud_whose_sessions_do_not_change_is_a_stalled_line(place, monkeypatch):
    monkeypatch.setattr(check_line, "STALL_S", 1.0)
    place.set('["cloud"]', at_once=1)
    _fill(place)
    with pytest.raises(cloud_send.NoResult, match="stalled"):
        place.run()
    assert nothing_held()


def test_a_session_ending_starts_the_stall_clock_again(place, monkeypatch):
    monkeypatch.setattr(check_line, "STALL_S", 1.0)
    place.set('["cloud"]', at_once=1)
    counted = cloud_send.Sessions("proj-a")
    assert counted.add("one", wait_s=WAIT_S, at_once=9)
    n = [0]

    def swap():
        n[0] += 1
        if n[0] < 6:
            current = "one" if n[0] % 2 else "two"
            other = "two" if current == "one" else "one"
            counted.remove(current)
            counted.add(other, wait_s=WAIT_S, at_once=9)
        else:
            counted.remove("one")
            counted.remove("two")

    place.on_poll = swap
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert n[0] >= 6 and nothing_held()


def test_a_full_cloud_wait_gives_an_idle_booking_away(place, repo, tmp_path):  # noqa: F811
    place.set('["cloud"]', at_once=1)
    plant(place, repo, tmp_path, "unsent")
    counted = cloud_send.Sessions("proj-a")
    assert counted.add("older-install", wait_s=WAIT_S, at_once=9)
    gave = []

    def watch():
        rows = set(counted.going())
        if BOOKED not in rows and "older-install" in rows and not gave:
            gave.append(place.passed[0])
            counted.remove("older-install")

    place.on_poll = watch
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert gave and gave[0] < WAIT_S and nothing_held()


def test_a_remote_that_hangs_leaves_the_machines_polled_and_the_ticket_fresh(
        place, repo, holder, monkeypatch):  # noqa: F811 -- repo is a fixture
    place.set('["here", "cloud"]', at_once=3)
    booked = book(place, repo, [f"{BOOKED}-a", f"{BOOKED}-b", f"{BOOKED}-c"])
    held = holder(checking.lock_file())
    real, hung, polled = cloud_check._git, [], [place.passed[0]]

    def git(argv, cwd, *, ok=(0,), timeout_s=cloud_check.FETCH_TIMEOUT_S):
        if not any(branch in one for branch in booked for one in argv):
            return real(argv, cwd, ok=ok)
        hung.append((place.passed[0], argv[-1]))
        place.passed[0] += timeout_s
        raise cloud_check.ReadFailed(argv, f"gave no answer in {timeout_s:g} s")

    def frees():
        polled.append(place.passed[0])
        if place.passed[0] >= 200 and held.returncode is None:
            held.communicate(timeout=30)

    monkeypatch.setattr(cloud_check, "_git", git)
    place.on_poll = frees
    assert place.run().passed and the_run(place)["place"] == "here"

    gaps = [later - earlier for earlier, later in zip(polled, polled[1:])]
    assert polled[-1] >= 200 and max(gaps) < check_line.TICKET_STALE_S
    looked = [at for at, _ref in hung]
    assert len(hung) >= 3 and all(
        later - earlier >= cloud_send.POLL_S for earlier, later in zip(looked, looked[1:]))
    assert [ref for _at, ref in hung[:3]] == [f"refs/heads/{branch}" for branch in booked]
    assert set(cloud_send.Sessions("proj-a").going()) == set(booked)
    assert not place.cloud.fires and nothing_held()


# -- what fits ------------------------------------------------------------------------------


def test_a_build_over_the_clouds_limit_goes_to_a_lane_and_a_small_one_to_the_cloud(place):
    place.set('["cloud", "first"]', lane="", packages_max=1, pick=packages("one", "two"))
    assert place.run().passed
    event = the_run(place)
    assert event["place"] == "first" and "packages_max" in over(event)["cloud"]
    assert not place.cloud.fires and place.kinds() == ["check.ran"]
    from test_check_in_cloud import check_step
    assert check_step(place.path).state == "done"

    place.set('["cloud", "first"]', lane="", packages_max=1, pick=packages("one"))
    place.tree.commit("more.txt", "a new tip")
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green" and len(place.cloud.fires) == 1


@pytest.mark.parametrize("order, runs_at", [('["cloud", "first"]', "first"),
                                            ('["cloud"]', "here")])
def test_a_pick_of_no_package_goes_to_a_machine(place, order, runs_at):
    place.set(order, lane="", pick=packages())
    assert place.run().passed and the_run(place)["place"] == runs_at
    assert not place.cloud.fires


def test_a_build_that_fits_no_place_is_refused(place):
    place.set('["cloud"]', packages_max=1, pick=packages("one", "two"))
    with pytest.raises(Refused, match="no place in proj-a's check_places fits"):
        place.run()
    assert place.kinds() == [] and nothing_held()


# -- a cloud that takes nothing ---------------------------------------------------------------


def test_a_check_the_cloud_put_off_runs_on_a_free_machine_and_says_why(place):
    place.set(CLOUD_FIRST)
    place.cloud.answers = [answer(**AWAY)]

    assert place.run().passed

    event = the_run(place)
    assert event["place"] == "here" and "it takes nothing now: away" in over(event)["cloud"]
    assert place.kinds()[:3] == ["check.requested", "check.sending", "check.sent"]
    assert len(place.cloud.fires) == 1 and the_note()["why"] == "away" and nothing_held()


def test_a_check_that_reads_the_note_asks_for_no_session_and_records_no_request(place):
    place.set(CLOUD_FIRST)
    cloud_send.Sessions("proj-a").note_nothing_taken("away", after_s=60, wait_s=WAIT_S)
    assert place.run().passed
    assert place.kinds() == ["check.ran"] and not place.cloud.fires
    assert "away" in over(the_run(place))["cloud"]


def test_a_check_that_waits_for_its_machine_goes_back_to_the_cloud_and_keeps_its_ticket(
        place, holder):
    place.set(CLOUD_FIRST)
    holder(checking.lock_file())
    seen = []

    def tried(given):
        def fire():
            [mine] = line()
            seen.append((place.passed[0], mine.n, mine.fields[check_line.TAKES],
                         mine.fields[check_line.FOR_CLOUD]))
            return given
        return fire

    def polled():
        [mine] = line()
        assert mine.fields[check_line.TAKES] == ["here"]
        assert mine.fields[check_line.FOR_CLOUD] is True and the_turn_is_free()

    place.on_poll = polled
    place.cloud.answers = [tried(answer(**AWAY)), tried(answer(**AWAY)), tried(started())]
    place.on_sleep = at_sleep(1, place.answer)

    assert place.run().state == "green"

    # One try a minute, by one ticket that takes no machine during the try.
    assert [takes for _at, _n, takes, _flag in seen] == [[], [], []]
    assert len({n for _at, n, _takes, _flag in seen}) == 1
    assert [flag for *_rest, flag in seen] == [False, True, True]
    gaps = [later[0] - one[0] for one, later in zip(seen, seen[1:], strict=False)]
    assert all(60 <= gap < 65 for gap in gaps)
    assert len(place.runs()) == 1 and nothing_held()


def test_a_machine_that_frees_during_an_outage_takes_the_check(place, holder):
    place.set(CLOUD_FIRST)
    held = holder(checking.lock_file())
    place.cloud.answers = [answer(**AWAY)] * 9

    def frees():
        if place.polls == 150:
            held.communicate(timeout=30)

    place.on_poll = frees
    assert place.run().passed
    assert the_run(place)["place"] == "here" and len(place.cloud.fires) == 2


@pytest.mark.parametrize("order, runs_at", [('["here", "cloud"]', "here"),
                                            (CLOUD_FIRST, "cloud")])
def test_a_machine_that_frees_as_the_cloud_is_open_again_runs_what_its_order_says(
        place, holder, order, runs_at):
    place.set(order)
    held = holder(checking.lock_file())
    place.cloud.answers = [answer(**AWAY), started()]
    counted = cloud_send.Sessions("proj-a")

    def frees():
        # At the poll the note has run out by, and not before.
        if held.poll() is None and counted.nothing_taken(wait_s=WAIT_S) is None:
            held.communicate(timeout=30)

    place.on_poll = frees
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().passed
    assert the_run(place)["place"] == runs_at and nothing_held()
    assert len(place.cloud.fires) == (1 if runs_at == "here" else 2)


def test_a_lane_takes_the_check_the_cloud_put_off(place, holder):
    place.set('["cloud", "first", "here"]', lane="")
    holder(checking.lock_file())
    place.cloud.answers = [answer(**AWAY)] * 9
    assert place.run().passed and the_run(place)["place"] == "first" and nothing_held()


def test_with_only_the_cloud_left_a_check_tries_until_it_takes_it(place, longer_line_poll):
    place.set('["cloud"]')
    place.cloud.answers = [answer(**AWAY)] * 3
    place.on_sleep = at_sleep(1, place.answer)
    tickets = []
    place.on_poll = lambda: tickets.append(line()[0].fields[check_line.TAKES])
    assert place.run().state == "green" and len(place.cloud.fires) == 4
    assert set(map(tuple, tickets)) == {()} and nothing_held()


def test_with_only_the_cloud_left_a_check_ends_as_one_to_run_again_after_its_wait(
        place, capsys, longer_line_poll):
    place.set('["cloud"]')
    place.cloud.answers = [answer(**AWAY)] * 99
    assert main(["check", ROUND, "B1", "--wait"]) == 75
    assert "the cloud took nothing for 1000 s" in capsys.readouterr().err
    assert WAIT_S <= place.passed[0] < WAIT_S + 65 and nothing_held()


def test_a_remote_that_gives_no_answer_before_a_send_leaves_the_check_to_a_machine(
        place, monkeypatch):
    place.set(CLOUD_FIRST)
    no_remote(monkeypatch)
    assert place.run().passed and the_run(place)["place"] == "here"
    assert "no route to the remote" in the_note()["why"] and not place.cloud.fires


# -- the order after an outage ----------------------------------------------------------------


def test_a_later_check_stays_with_its_machines_while_an_earlier_one_waits_for_the_cloud(
        place):
    place.set(CLOUD_FIRST)
    earlier = another()

    def leaves():
        if place.polls == 3:
            assert not place.cloud.fires and place.runs() == []
            check_line.leave(checking.lock_file(), earlier)

    place.on_poll = leaves
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert the_run(place)["place"] == "cloud" and len(place.cloud.fires) == 1
    assert nothing_held()


@pytest.mark.parametrize("noted_at", [0, 3], ids=["noted", "refused-again"])
def test_a_cloud_that_takes_nothing_leaves_a_later_check_to_its_machines(place, noted_at):
    """Where the cloud takes nothing, an earlier check waiting for it is no reason to keep
    a later one from the machines named after it, also where the earlier one's try is
    refused again while the later one waits."""
    place.set(CLOUD_FIRST)
    earlier = another()
    counted = cloud_send.Sessions("proj-a")

    def note():
        counted.note_nothing_taken("away", after_s=300.0, wait_s=WAIT_S)

    if noted_at == 0:
        note()
    place.on_poll = lambda: note() if place.polls == noted_at else None
    assert place.run().passed
    assert place.kinds() == ["check.ran"] and not place.cloud.fires
    assert "it takes nothing now: away" in over(the_run(place))["cloud"]
    assert place.polls >= noted_at
    check_line.leave(checking.lock_file(), earlier)
    assert nothing_held()


def test_a_check_goes_back_to_the_cloud_once_each_earlier_one_has_gone(place):
    place.set('["cloud"]')
    earlier = [another("proj-a/one"), another("proj-a/two")]
    left_at = {}

    def leaves():
        for path in line():
            path.path.touch()
        if place.polls in (10, 20):
            check_line.leave(checking.lock_file(), earlier.pop(0))
            left_at[len(earlier)] = place.polls

    place.on_poll = leaves
    place.cloud.answers = [lambda: (left_at.update(tried=place.polls), started())[1]]
    later = []
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert left_at == {1: 10, 0: 20, "tried": 20} and later == []


def test_six_checks_try_one_at_a_time_and_go_back_in_the_order_they_came(
        place, monkeypatch):
    """Six choices polled in turn, the last to come first: while the cloud is away one try
    is made each minute, by the first of them; when it is back all go, in order."""
    place.set(CLOUD_FIRST)
    lock_path = checking.lock_file()
    counted = cloud_send.Sessions("proj-a")
    tries: list[tuple[float, int]] = []
    away_until_s = 200.0

    def one(n: int):
        def offer(_request, *, wait):
            found = counted.nothing_taken(wait_s=WAIT_S)
            if found is not None:
                return found
            tries.append((place.passed[0], n))
            if place.passed[0] < away_until_s:
                return counted.note_nothing_taken("away", after_s=60, wait_s=WAIT_S)
            return None

        checked = SimpleNamespace(
            repo="proj-a", env=None, say=lambda _line: None, command="", offer=offer,
            cloud=lambda: None, table=lambda: {"wait_s": WAIT_S},
            _at_limit=lambda _branch: False)
        found = cloud_place.CloudPlace(checked, lock_path=lock_path, sends=True)
        found.step = check_places.CloudStep(check_places.WEIGHS, {"n": n})
        choice = check_places.Choice(check_places.Fitting(("cloud", "here")))
        ticket = check_line.take(lock_path, {
            **check_line.me(), write.ROUND: f"proj-a/r{n}", "repo": "proj-a",
            check_line.TAKES: [], check_line.FOR_CLOUD: False})
        return found, choice, ticket

    waiting = {n: one(n) for n in range(6)}
    numbers = {n: check_line.ticket_at(ticket).n for n, (*_two, ticket) in waiting.items()}
    for found, choice, ticket in waiting.values():
        found.go(choice, ticket, wait=True)
    while waiting:
        place.passed[0] += 5
        assert place.passed[0] < 600
        for n in sorted(waiting, reverse=True):
            found, choice, ticket = waiting[n]
            ticket.touch()
            assert check_line.ticket_at(ticket).n == numbers[n]
            if found.is_next(choice, ticket):
                try:
                    found.go(choice, ticket, wait=False)
                except checking.ReadAgain:
                    check_line.leave(lock_path, ticket)
                    del waiting[n]
            else:
                check_line.rewrite_takes(lock_path, ticket, ["here"], for_cloud=True)
    refused = [at for at, n in tries if at < away_until_s]
    assert [n for at, n in tries if at < away_until_s] == [0] * len(refused)
    assert len(refused) == 4 and all(b - a >= 60 for a, b in zip(refused, refused[1:],
                                                                strict=False))
    assert [n for at, n in tries if at >= away_until_s] == [0, 1, 2, 3, 4, 5]


# -- the newest request ----------------------------------------------------------------------


@pytest.mark.parametrize("unsent", [False, True], ids=["none asked", "one unsent"])
def test_no_session_is_started_beside_a_whole_check_on_record(place, unsent):
    place.set(CLOUD_FIRST)
    place.set('["here", "cloud"]')
    assert place.run().passed
    before = place.kinds()
    if unsent:
        run = the_run(place)
        log.append(place.path, cloud_check.REQUESTED, {
            "stage": "B1", "commit": run["commit"], "merge_base": run["merge_base"],
            "branch": "cloud-check/x-1"}, by="coder")
        before.append(cloud_check.REQUESTED)
    place.set(CLOUD_FIRST)
    found = place.run()
    assert isinstance(found, checking.NotRun) and found.exit_code == 0
    assert place.kinds() == before and not place.cloud.fires and nothing_held()


class Killed(BaseException):
    """The end of a check's process, with nothing after it run."""


def killed():
    raise Killed


def test_a_session_that_goes_is_waited_for_whatever_machine_is_free(place):
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, killed)
    with pytest.raises(Killed):
        place.run()
    place.set('["here", "cloud"]')
    place.on_sleep = at_sleep(3, place.answer)
    assert place.run().state == "green"
    assert len(place.cloud.fires) == 1 and the_run(place)["place"] == "cloud"


def test_a_check_stays_with_a_session_that_may_go_while_the_remote_gives_no_answer(
        place, monkeypatch):
    """Its result may be there already, so no machine runs the check though one is free."""
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, killed)
    with pytest.raises(Killed):
        place.run()
    place.sleeps.clear()
    with monkeypatch.context() as unread:
        no_remote(unread)

        def comes_back(n):
            if n == 4:
                unread.undo()
                place.answer()

        place.on_sleep = comes_back
        assert place.run().state == "green"
    assert len(place.cloud.fires) == 1 and the_run(place)["place"] == "cloud"


def test_a_send_a_person_must_fix_ends_the_check_that_has_no_other_place(place):
    place.set('["cloud"]')
    place.cloud.answers = [answer(status=401, refused="no such token")]
    with pytest.raises(Refused, match="no such token"):
        place.run()
    assert place.runs() == [] and the_note() is None and nothing_held()


def test_a_request_that_ended_unfinished_uses_the_cloud_up_and_a_machine_is_asked(place):
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, lambda: place.answer(exit=124, packages={}))
    assert place.run().passed
    assert len(place.cloud.fires) == 1 and the_run(place)["place"] == "here"


def test_a_session_waited_for_in_vain_is_asked_afresh_by_the_same_check(place):
    place.set('["cloud"]')
    place.on_sleep = lambda n: place.answer() if len(place.cloud.fires) == 2 else None
    assert place.run().state == "green" and len(place.cloud.fires) == 2
    assert nothing_held()


def three_dead(place) -> None:
    """Three requests whose sessions gave nothing, none with an end on record: each but the
    newest was replaced by a person."""
    head = place.tree.rev()
    for n in range(1, 1 + cloud_send.REQUESTS_MAX):
        fields = {"stage": "B1", "commit": head,
                  "merge_base": place.tree.git("merge-base", "main", head).strip(),
                  "branch": f"cloud-check/asked-{n}"}
        log.append(place.path, cloud_check.REQUESTED, fields, by="coder")
        for kind, more in ((cloud_send.SENDING, {}),
                           (cloud_send.SENT, {"outcome": cloud_send.STARTED})):
            log.append(place.path, kind, {**fields, "push_commit": head, **more}, by="coder")
    place.passed[0] += WAIT_S


def test_after_three_requests_at_a_tip_the_machines_are_asked(place):
    place.set(CLOUD_FIRST)
    three_dead(place)
    assert place.run().passed
    event = the_run(place)
    assert event["place"] == "here" and "3 requests" in over(event)["cloud"]
    assert not place.cloud.fires


def test_after_three_requests_a_check_with_only_the_cloud_has_used_up_every_place(place):
    place.set('["cloud"]')
    three_dead(place)
    with pytest.raises(check_places.AllUsedUp, match="3 requests at"):
        place.run()
    assert not place.cloud.fires and nothing_held()


@pytest.mark.parametrize("why", ["too many packages", "an outage"])
def test_a_fresh_session_asked_for_while_a_check_waits_goes_to_the_cloud_alone(
        place, holder, monkeypatch, why):
    if why == "an outage":
        place.set(CLOUD_FIRST)
        cloud_send.Sessions("proj-a").note_nothing_taken("away", after_s=200, wait_s=WAIT_S)
    else:
        place.set(CLOUD_FIRST, packages_max=1, pick=packages("one", "two"))
        monkeypatch.setattr(check_line, "_sleep", checking._sleep)
    holder(checking.lock_file())
    asked = []

    def ask_again():
        if not asked and place.polls == 5:
            head = place.tree.rev()
            asked.append(log.append(place.path, cloud_check.REQUESTED, {
                "stage": "B1", "commit": head,
                "merge_base": place.tree.git("merge-base", "main", head).strip(),
                "branch": "cloud-check/again-1", check_places.AGAIN: True}, by="coder"))

    place.on_poll = ask_again
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert place.cloud.branches == ["cloud-check/again-1"]
    assert the_run(place)["place"] == "cloud" and nothing_held()


# -- what ends a wait -----------------------------------------------------------------------


@pytest.mark.parametrize("exit_code", [0, 1])
@pytest.mark.parametrize("wait", ["result", "session", "outage"])
def test_a_result_recorded_meanwhile_ends_each_wait_for_the_cloud(place, wait, exit_code):
    """As a run named with --local does beside a check that waits for the cloud."""
    order = '["cloud"]'
    place.set(order, **({"at_once": 1} if wait == "session" else {}))
    if wait == "session":
        assert cloud_send.Sessions("proj-a").add("another", wait_s=WAIT_S, at_once=1)

        def recorded():
            if place.polls != 3:
                return
            head = place.tree.rev()
            log.append(place.path, checking.RAN, {
                "stage": "B1", "step": checking.CHECK, "place": checking.HERE,
                "commit": head,
                "merge_base": place.tree.git("merge-base", "main", head).strip(),
                "argv": ["check"], "exit_code": exit_code, "duration_s": 1.0,
                "output": "check.log"}, by="coder")

        place.on_poll = recorded
    elif wait == "outage":
        place.cloud.answers = [answer(**AWAY)] * 99
        place.on_poll = lambda: (a_run_here(place, exit_code=exit_code)
                                 if place.polls == 40 else None)
    else:
        place.on_sleep = at_sleep(2, lambda: a_run_here(place, exit_code=exit_code))

    found = place.run()

    assert isinstance(found, checking.NotRun) and found.while_waiting
    assert found.exit_code == exit_code and len(place.runs()) == 1 and nothing_held()


@pytest.mark.parametrize("wait", ["result", "session", "outage", "machines", "turn"])
def test_an_update_is_let_in_at_each_wait_for_the_cloud_with_nothing_held(
        place, wait, update, holder, monkeypatch):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST if wait == "machines" else '["cloud"]',
              **({"at_once": 1} if wait == "session" else {}))
    other = None
    if wait == "session":
        assert cloud_send.Sessions("proj-a").add("another", wait_s=WAIT_S, at_once=1)
        place.on_poll = lambda: update.start() if place.polls == 3 else None
    if wait in ("outage", "machines"):
        place.cloud.answers = [answer(**AWAY)] * 99
        place.on_poll = lambda: update.start() if place.polls == 3 else None
    if wait == "machines":
        holder(checking.lock_file())
    if wait == "result":
        place.on_sleep = at_sleep(1, update.start)
    if wait == "turn":
        # The cloud has room, so the wait is for the turn, in the turn's own line.
        other = subprocess.Popen(
            [sys.executable, "-c", HOLDER, str(cloud_send.turn_lock("proj-a"))], text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        assert other.stdout.readline().strip() == "held"
        real, begun = check_line._sleep, []

        def sleep(wait_s):
            if not begun:
                begun.append(update.start())
            real(0)

        monkeypatch.setattr(check_line, "_sleep", sleep)
    # The build's lock, this machine's place and the project's turn, less the one that
    # another process holds.
    update.locks = [build_lock(), *([] if wait == "machines" else [checking.lock_file()]),
                    *([] if wait == "turn" else [cloud_send.turn_lock("proj-a")]),
                    cloud_send.request_lock("proj-a", ROUND, "B1")]
    try:
        with pytest.raises(quiet.Restarted) as raised:
            place.run()
        assert raised.value.code == update.code and update.was_met()
        assert line() == [] and quiet.live_tickets() == []
        assert check_line.tickets(cloud_send.turn_lock("proj-a")) == []
    finally:
        if other is not None:
            other.communicate(timeout=30)


# -- the launcher's command count ------------------------------------------------------------


def test_a_check_is_out_of_the_count_at_the_cloud_and_back_in_for_a_machine(
        place, holder, count):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    held = holder(checking.lock_file())
    place.cloud.answers = [answer(**AWAY)] * 9
    place.on_poll = lambda: held.communicate(timeout=30) if place.polls == 150 else None
    assert place.run().passed and the_run(place)["place"] == "here"
    assert count.calls == ["leave", "rejoin:True"]


def test_a_check_in_the_cloud_leaves_the_count_and_ends_with_no_mark(
        place, count):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(3, place.answer)
    assert place.run().state == "green"
    assert count.calls == ["leave", "end"]


def test_what_a_check_says_names_its_session(place):
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, place.answer)
    place.run()
    assert any(LINK in said for said in place.said)


# -- a build with an urgency level -----------------------------------------------------------


@pytest.mark.parametrize("options", [{}, {"wait_for_result": False},
                                     {"wait_for_result": False, "ask_again": True}],
                         ids=["wait", "check", "again"])
def test_a_parked_builds_check_asks_no_place_and_no_cloud(place, options):
    place.set(CLOUD_FIRST)
    park(place.path)
    with pytest.raises(Refused) as caught:
        place.run(**options)
    assert (caught.value.unmet[0].reason, caught.value.unmet[0].fix) == refusal()
    assert place.kinds() == [] and not place.cloud.fires and nothing_held()


@pytest.mark.parametrize("order", [CLOUD_FIRST, '["cloud"]'])
def test_a_check_that_waits_for_the_cloud_leaves_the_line_while_its_build_is_parked(
        place, holder, order):
    place.set(order)
    holder(checking.lock_file())
    place.cloud.answers = [answer(**AWAY), started()]
    out = []

    def polled():
        if place.polls == 3:
            park(place.path)
        elif any(LEAVES in one for one in place.said) and len(out) < 9:
            # It holds no later check from the cloud meanwhile, and tries nothing.
            out.append((line(), len(place.cloud.fires)))
            if len(out) == 9:
                release(place.path)

    place.on_poll = polled
    place.on_sleep = at_sleep(1, place.answer)

    assert place.run().state == "green"

    assert out == [([], 1)] * 9 and len(place.cloud.fires) == 2
    assert sum(COMES_BACK in one for one in place.said) == 1 and nothing_held()


def at_its_places(monkeypatch, act) -> None:
    """Call `act` once the check knows its places, before it asks one."""
    real = checking._places_look

    def places_look(*args, **options):
        found = real(*args, **options)
        act()
        return found

    monkeypatch.setattr(checking, "_places_look", places_look)


def test_a_build_parked_before_its_check_asked_a_place_goes_to_the_cloud_once_released(
        place, monkeypatch):
    place.set(CLOUD_FIRST)
    seen = []

    def polled():
        seen.append((line(), len(place.cloud.fires)))
        if place.polls == 3:
            release(place.path)

    place.on_poll = polled
    place.on_sleep = at_sleep(1, place.answer)
    at_its_places(monkeypatch, lambda: park(place.path))
    assert place.run().state == "green"
    assert seen == [([], 0)] * 3 and nothing_held()


def test_a_build_parked_as_its_check_chooses_a_place_is_placed_by_its_level_once_released(
        place, monkeypatch):
    """Parked after the check read its places and before it asked the cloud, it waits out
    of the line there, runs nowhere meanwhile, and the cloud is asked at the level it is
    released to: here one ahead of the plain check that waits for the cloud. Asked at the
    parked level it would stand behind that one, and run on this machine."""
    place.set(CLOUD_FIRST)
    another()
    seen = []

    def polled():
        seen.append((place.runs(), len(place.cloud.fires)))
        if place.polls == 3:
            set_level(place.path, "priority", side="before")

    place.on_poll = polled
    place.on_sleep = at_sleep(1, place.answer)
    at_its_places(monkeypatch, lambda: park(place.path))
    assert place.run().passed
    assert seen[:3] == [([], 0)] * 3
    assert (the_run(place)["place"], len(place.cloud.fires)) == ("cloud", 1)
    assert [any(LEAVES in one for one in place.said),
            any(COMES_BACK in one for one in place.said)] == [True, True]

@pytest.mark.parametrize("level, side, goes", [("priority", "before", True),
                                               ("low", "after", False)])
def test_a_check_goes_to_the_cloud_ahead_of_one_of_a_lower_level_that_waits_for_it(
        place, monkeypatch, level, side, goes):
    """The level is the one on record as the check asks its places. One of a lower level
    waits behind the earlier one, and asks no machine named after the cloud."""
    place.set(CLOUD_FIRST)
    earlier = another()
    seen = []

    def leaves():
        if place.polls == 3:
            seen.append(len(place.cloud.fires))
            check_line.leave(checking.lock_file(), earlier)

    place.on_poll = leaves
    place.on_sleep = at_sleep(1, place.answer)
    at_its_places(monkeypatch, lambda: set_level(place.path, level, side=side))
    done = place.run()
    assert done.passed and the_run(place)["place"] == "cloud"
    assert len(place.cloud.fires) == 1 and seen == ([] if goes else [0])
    if check_line.ticket_at(earlier) is not None:
        check_line.leave(checking.lock_file(), earlier)
    assert nothing_held()


def test_a_ticket_back_from_a_lane_ahead_of_the_cloud_stands_at_its_builds_level_now(
        place, monkeypatch):
    place.set('["first", "cloud"]', lane=f"preflight = [{json.dumps(NOT_READY)}]")
    restore, tickets = checking._restore_ticket, []

    def restored(*args, **options):
        set_level(place.path, "priority", side="before", rank=2)
        return restore(*args, **options)

    monkeypatch.setattr(checking, "_restore_ticket", restored)
    place.cloud.answers = [lambda: (tickets.extend(line()), started())[1]]
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    [mine] = tickets
    assert (mine.fields[check_line.LEVEL_ORDER], mine.fields[check_line.RANK]) == (-1, 2)
    assert nothing_held()

