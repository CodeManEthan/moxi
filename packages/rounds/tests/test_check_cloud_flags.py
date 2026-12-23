"""What each option of `moxi rounds check` does in a project that names the cloud among its
places (`check_places`): a plain check, `--again`, `--local`, `--lane`, `--urgent`,
`--full`, `--first`, `--no-wait` and `--early`. The cloud is a stand-in, the lane a
stand-in with a check line of its own."""

from __future__ import annotations

import shlex

import pytest
from quiet_kit import update  # noqa: F401 -- a fixture
from test_check import PY
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_choice import packages
from test_check_cloud_choice import (  # noqa: F401 -- place is a fixture
    CLOUD_FIRST, Killed, killed, line, nothing_held, over, place, the_run, three_dead)
from test_check_driver import build_lock, on_line
from test_check_in_cloud import ROUND, configure  # noqa: F401 -- configure is a fixture
from test_check_in_cloud_send import (  # noqa: F401 -- cloud, start_set and waits are fixtures
    LINK, WAIT_S, a_run_here, at_sleep, cloud, no_remote, start_set, the_turn_is_free, toml,
    waits)
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import (check_line, check_places, checking, cloud_check, cloud_send, log,
                         precheck_owed, quiet, write)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

SLOW = shlex.join([PY, "-c", "import time; time.sleep(60)"])


def plain(place, **options):  # noqa: F811 -- the fixture's value
    return place.run(wait_for_result=False, **options)


def again(place):  # noqa: F811 -- the fixture's value
    return plain(place, ask_again=True)


def a_session_going(place) -> None:  # noqa: F811 -- the fixture's value
    """A request sent by a check whose process then ended."""
    place.on_sleep = at_sleep(1, killed)
    with pytest.raises(Killed):
        place.run()
    place.on_sleep = lambda n: pytest.fail("the check waited")
    place.sleeps.clear()


def an_unsent_request(place) -> dict:  # noqa: F811 -- the fixture's value
    assert plain(place).state == cloud_check.ASKED
    return place.request()


# -- a plain check ---------------------------------------------------------------------------


def test_a_plain_check_the_cloud_gets_records_the_request_and_names_what_sends_it(
        place, capsys):
    place.set(CLOUD_FIRST)
    assert main(["check", ROUND, "B1"]) == 1
    out = capsys.readouterr().out
    assert "asked: request" in out and f"next: moxi rounds check {ROUND} B1 --wait" in out

    assert main(["check", ROUND, "B1"]) == 1
    out = capsys.readouterr().out
    assert "is asked for already and not sent yet" in out and "--wait sends it" in out
    assert place.kinds() == ["check.requested"] and not place.cloud.fires
    assert "again" not in place.request() and nothing_held()


def test_a_plain_check_beside_a_session_that_goes_says_so_and_ends_with_no_lock(
        place, holder, capsys):
    place.set(CLOUD_FIRST)
    a_session_going(place)
    holder(build_lock())  # another check of the build may wait for that session

    done = plain(place)

    assert (done.state, done.passed) == (cloud_check.PENDING, False)
    assert "no result yet" in done.why[0] and LINK in done.why[1]
    assert main(["check", ROUND, "B1"]) == 1
    assert LINK in capsys.readouterr().out
    assert place.kinds() == ["check.requested", "check.sending", "check.sent"]
    assert not place.sleeps and line() == []


@pytest.mark.parametrize("fields, state, kind, code", [
    ({}, "green", "check.ran", 0),
    ({"exit": 1, "failed_ids": ["t::broken"]}, "red", "check.ran", 1),
    ({"exit": 124, "packages": {}}, "unfinished", "check.unfinished", 1),
    ({"tip": "0" * 40}, "unusable", "check.unfinished", 1)])
def test_a_plain_check_reads_what_a_session_left_once_and_records_it(
        place, holder, fields, state, kind, code):
    place.set(CLOUD_FIRST)
    a_session_going(place)
    place.answer(**fields)
    holder(build_lock())

    assert main(["check", ROUND, "B1"]) == code

    assert place.kinds()[-1] == kind and len(place.kinds()) == 4
    assert len(place.cloud.fires) == 1 and not place.sleeps
    if kind == cloud_check.UNFINISHED_EVENT:
        assert log.read_round(place.path)[-1]["cause"] == state
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0


def test_a_plain_check_records_a_session_past_its_time_as_dead(place):
    place.set(CLOUD_FIRST)
    a_session_going(place)
    place.passed[0] += WAIT_S
    done = plain(place)
    assert done.state == cloud_check.UNFINISHED and done.ran["cause"] == cloud_check.DEAD
    assert place.kinds().count("check.requested") == 1 and place.runs() == []


def test_a_plain_check_says_a_whole_check_on_record_before_what_it_reads(place):
    place.set(CLOUD_FIRST)
    a_session_going(place)
    a_run_here(place)
    place.said.clear()
    assert plain(place).state == cloud_check.PENDING
    assert [said for said in place.said if "already checked" in said] == place.said[:1]

    place.answer()  # a result that was paid for is read whatever is on record
    assert plain(place).state == "green"
    assert [one["place"] for one in place.runs()] == ["here", "cloud"]


def test_a_plain_check_is_refused_where_a_session_may_go_and_the_remote_gives_no_answer(
        place, monkeypatch):
    place.set(CLOUD_FIRST)
    a_session_going(place)
    no_remote(monkeypatch)
    with pytest.raises(Refused, match="could not be read"):
        plain(place)
    assert place.runs() == [] and not place.sleeps and nothing_held()


@pytest.mark.parametrize("unread", [False, True])
def test_an_unsent_request_leaves_a_plain_check_to_the_order_of_the_places(
        place, monkeypatch, unread):
    place.set(CLOUD_FIRST)
    an_unsent_request(place)
    if unread:
        no_remote(monkeypatch)
    place.set('["here", "cloud"]')
    assert plain(place).passed
    assert the_run(place)["place"] == "here" and not place.cloud.fires


def test_a_plain_check_ends_with_the_result_its_request_had(place):
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    done = plain(place)
    assert (done.state, done.already) == ("green", True) and len(place.runs()) == 1


def test_a_plain_check_passes_over_a_cloud_that_takes_nothing(place):
    place.set(CLOUD_FIRST)
    cloud_send.Sessions("proj-a").note_nothing_taken("away", after_s=200, wait_s=WAIT_S)
    assert plain(place).passed
    assert "takes nothing now" in over(the_run(place))["cloud"]
    assert place.kinds() == ["check.ran"]


# -- --again ---------------------------------------------------------------------------------


def test_again_marks_its_request_and_the_next_wait_sends_it_beside_a_green(place):
    place.set('["here", "cloud"]', packages_max=1, pick=packages("one", "two"))
    assert place.run().passed and the_run(place)["place"] == "here"

    done = again(place)
    assert done.state == cloud_check.ASKED and place.request()[check_places.AGAIN] is True
    assert not place.cloud.fires
    once_more = again(place)
    assert once_more.state == cloud_check.PENDING and "asked for already" in once_more.why[0]
    assert place.kinds().count("check.requested") == 1

    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert [one["place"] for one in place.runs()] == ["here", "cloud"] and nothing_held()


def test_again_records_a_request_over_an_unsent_one_that_nobody_asked_for(place):
    place.set(CLOUD_FIRST)
    first = an_unsent_request(place)
    done = again(place)
    assert done.state == cloud_check.ASKED and done.branch != first["branch"]
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green" and place.cloud.branches == [done.branch]


def test_again_asks_over_a_request_another_check_made_meanwhile(place, monkeypatch):
    place.set(CLOUD_FIRST)
    ask, met = cloud_send.Checked.ask, []

    def after_another(self, found, **options):
        if not met:
            met.append(True)
            assert plain(place).state == cloud_check.ASKED
        return ask(self, found, **options)

    monkeypatch.setattr(cloud_send.Checked, "ask", after_another)
    # The other check goes the same way, so its own ask is the plain one.
    assert again(place).state == cloud_check.ASKED
    assert [one.get(check_places.AGAIN) for one in log.read_round(place.path)
            if one["type"] == cloud_check.REQUESTED] == [None, True]


def test_again_goes_past_the_three_requests_of_a_tip(place):
    place.set('["cloud"]')
    three_dead(place)
    assert again(place).state == cloud_check.ASKED
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green" and len(place.cloud.fires) == 1


def test_again_for_a_pick_the_cloud_cannot_pass_runs_here(place, holder):
    place.set('["cloud", "first"]', lane="", pick=packages())
    assert again(place).passed
    assert the_run(place)["place"] == "here" and place.kinds() == ["check.ran"]


@pytest.mark.parametrize("options", [{"wait_for_result": True},
                                     {"wait_for_result": False, "if_due": True}])
def test_again_is_refused_beside_what_would_send_it(place, options):
    place.set(CLOUD_FIRST)
    with pytest.raises(BadArgument, match="--again asks"):
        place.run(ask_again=True, **options)
    assert place.kinds() == []


# -- a place that is named -------------------------------------------------------------------


@pytest.mark.parametrize("options, runs_at", [({"lane": "first"}, "first"),
                                              ({"local": True}, "here"),
                                              ({"lane": "first", "if_due": True}, "first"),
                                              ({"local": True, "if_due": True}, "here")])
def test_a_named_place_runs_the_check_whatever_the_order_the_limits_and_the_requests(
        place, holder, options, runs_at):
    """Not held up by a driver, nor by a session that goes; the cloud alone is listed."""
    place.set('["cloud"]', lane="packages_max = 1", pick=packages("one", "two"))
    a_session_going(place)
    holder(build_lock())
    assert plain(place, **options).passed
    assert the_run(place)["place"] == runs_at and len(place.cloud.fires) == 1
    assert line() == [] and "passed_over" not in the_run(place)


def test_local_waits_for_this_machine_and_asks_no_lane(place, holder, monkeypatch):
    place.set('["cloud", "first"]', lane="")
    held = holder(checking.lock_file())
    monkeypatch.setattr(checking, "_lane_request",
                        lambda *_args, **_options: pytest.fail("a lane was asked"))
    real = check_line._sleep

    def frees(wait_s) -> None:
        held.communicate(timeout=30)
        monkeypatch.setattr(check_line, "_sleep", real)

    monkeypatch.setattr(check_line, "_sleep", frees)
    assert plain(place, local=True).passed and the_run(place)["place"] == "here"


@pytest.mark.parametrize("options, words", [
    ({"local": True, "lane": "first"}, "--local keeps the check on this machine"),
    ({"lane": "first", "ask_again": True}, "--lane runs the check on that lane"),
    ({"lane": "first", "wait_for_result": True}, "--lane runs the check on that lane"),
    ({"urgent": True}, r"takes no --here \(or --urgent\);"),
    ({"urgent": True, "wait_for_result": True}, r"takes no --here \(or --urgent\);")])
def test_options_that_contradict_a_cloud_in_the_list_are_refused(place, options, words):
    place.set('["cloud", "first"]', lane="")
    with pytest.raises(BadArgument, match=words):
        place.run(**{"wait_for_result": False, **options})
    assert place.kinds() == [] and nothing_held()


@pytest.mark.parametrize("cut", [False, True])
def test_a_local_run_beside_a_check_that_waits_on_the_cloud(place, monkeypatch, cut):
    """It runs at once, and the waiting check ends with its result; a run that was cut
    is none, and the wait goes on."""
    # A process started from an ssh session may ignore SIGINT.
    monkeypatch.setattr(checking, "GRACE_S", 0.5)
    place.set(CLOUD_FIRST, runs=SLOW if cut else shlex.join([PY, "-c", "raise SystemExit(1)"]))
    ran = []

    def beside(n: int) -> None:
        if n == 2:
            ran.append(plain(place, local=True, timeout_s=1.0 if cut else None))
        elif n == 5:
            place.answer()

    place.on_sleep = beside
    done = place.run()
    assert not ran[0].passed
    if cut:
        assert isinstance(ran[0], checking.Cut) and done.state == "green"
        assert (ran[0].place, ran[0].cause) == ("here", "time")
        assert [one["place"] for one in place.runs()] == ["cloud"]
    else:
        assert isinstance(done, checking.NotRun) and done.while_waiting
        assert done.exit_code == 1 and len(place.runs()) == 1
    assert nothing_held()


# -- --full ----------------------------------------------------------------------------------


@pytest.mark.parametrize("lane, runs_at", [("", "first"), ("packages_max = 9", "here")])
def test_a_full_check_goes_to_a_machine_and_reads_no_request(
        place, monkeypatch, lane, runs_at):
    place.set('["cloud", "first"]', lane=lane)
    a_session_going(place)
    no_remote(monkeypatch)
    ran = plain(place, full=True)  # check.command fails, where the scoped check passes
    assert ran.exit_code == 1 and the_run(place)["full"] is True
    assert the_run(place)["place"] == runs_at and len(place.cloud.fires) == 1


# -- --first ---------------------------------------------------------------------------------


@pytest.mark.parametrize("first", [False, True])
def test_first_goes_ahead_in_the_line_of_the_checks_to_be_sent(place, monkeypatch, first):
    place.set(CLOUD_FIRST)
    turn = cloud_send.turn_lock("proj-a")
    other = check_line.take(turn, {**check_line.me(), write.ROUND: "proj-a/other",
                                   "stage": "B1", "step": "send", "priority": 2})
    waited = []

    def leaves(_wait_s) -> None:
        waited.append(True)
        check_line.leave(turn, other)

    monkeypatch.setattr(check_line, "_sleep", leaves)
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run(first=first).state == "green"
    assert waited == ([] if first else [True])
    if not first:
        assert any("1 check ahead" in said for said in place.said)
        check_line.leave(turn, other)


def test_first_raises_the_check_that_drives_the_build_in_the_clouds_line_too(place, holder):
    place.set(CLOUD_FIRST)
    turn, other = cloud_send.turn_lock("proj-a"), holder(build_lock())
    theirs = {**check_line.me(), write.ROUND: ROUND, "stage": "B1"}
    tickets = {path: check_line.take(path, {**theirs, "step": step})
               for path, step in ((checking.lock_file(), "check"), (turn, "send"))}
    raised = []

    def leave() -> None:
        for path, ticket in tickets.items():
            raised.append(check_line.ticket_at(ticket).fields.get("priority"))
            check_line.leave(path, ticket)
        other.stdin.close()

    say = on_line("--first put the other check", leave)
    place.on_sleep = at_sleep(1, place.answer)
    assert checking.check(ROUND, "B1", by="coder", wait_for_result=True, first=True,
                          say=say).state == "green"
    assert raised == [1, 1] and the_turn_is_free()


# -- --no-wait -------------------------------------------------------------------------------


@pytest.mark.parametrize("option, name", [("wait_for_result", "--wait"),
                                          ("if_due", "--if-due")])
def test_no_wait_is_refused_beside_what_waits_for_the_cloud(place, option, name):
    place.set(CLOUD_FIRST)
    assert main(["check", ROUND, "B1", name, "--no-wait"]) == 2
    with pytest.raises(BadArgument, match="--no-wait"):
        place.run(**{"wait_for_result": False, option: True, "wait": False})
    assert place.kinds() == [] and not place.cloud.fires
    # A named place waits for no cloud.
    if option == "if_due":
        assert plain(place, local=True, if_due=True, wait=False).passed


@pytest.mark.parametrize("order", [CLOUD_FIRST, '["here", "cloud"]', '["first", "cloud"]'])
def test_no_wait_records_the_request_where_the_cloud_is_picked(place, holder, order):
    place.set(order, lane="")
    holder(checking.lock_file())
    holder(place.first.lock)
    assert plain(place, wait=False).state == cloud_check.ASKED
    assert place.kinds() == ["check.requested"] and nothing_held()


def test_no_wait_takes_a_machine_that_is_free_ahead_of_the_cloud(place):
    place.set('["here", "cloud"]')
    assert plain(place, wait=False).passed and place.kinds() == ["check.ran"]


@pytest.mark.parametrize("why", ["another check", "no machine and no cloud"])
def test_no_wait_is_refused_where_nothing_starts_the_check_now(place, holder, why):
    place.set(CLOUD_FIRST)
    if why == "another check":
        holder(build_lock())
    else:
        holder(checking.lock_file())
        cloud_send.Sessions("proj-a").note_nothing_taken("away", after_s=200, wait_s=WAIT_S)
    with pytest.raises(Refused) as refused:
        plain(place, wait=False)
    said = str(refused.value)
    assert ("one at a time chooses" if why == "another check" else "takes nothing now") in said
    assert place.kinds() == [] and line() == [] and not place.sleeps and place.polls == 0


# -- --early, and --wait where the cloud isn't listed -------------------------------------------


def test_early_asks_no_place(place, holder):
    place.set(CLOUD_FIRST)
    holder(build_lock())
    done = plain(place, if_due=True, early=True)
    assert isinstance(done, precheck_owed.Stopped)
    assert place.kinds() == [] and not place.cloud.fires and line() == []


@pytest.mark.parametrize("option", ["wait_for_result", "ask_again"])
def test_a_list_without_the_cloud_takes_no_option_of_the_clouds(place, write_config, option):
    write_config('[projects.proj-a]\nland = "queue"\ncheck_places = ["here"]\n'
                 f"check = {toml({'command': PY, 'scoped': PY})}\n")
    with pytest.raises(BadArgument, match="--again and --wait read a check in a cloud"):
        place.run(**{"wait_for_result": False, option: True})
    assert place.kinds() == []


# -- an update of the install ------------------------------------------------------------------


@pytest.mark.parametrize("options", [{}, {"ask_again": True}, {"local": True},
                                     {"lane": "first"}],
                         ids=["plain", "--again", "--local", "--lane"])
def test_an_update_goes_before_what_each_option_runs_or_records(
        place, update, options):  # noqa: F811 -- the fixture's value
    place.set('["cloud", "first"]', lane="")
    a_session_going(place)
    if not options:
        place.answer()  # which the plain check would record
    before = place.kinds()
    update.locks = [build_lock(), checking.lock_file(), cloud_send.turn_lock("proj-a")]
    update.start()
    with pytest.raises(quiet.Restarted) as raised:
        plain(place, **options)
    assert raised.value.code == update.code and update.was_met()
    assert place.kinds() == before and nothing_held()
