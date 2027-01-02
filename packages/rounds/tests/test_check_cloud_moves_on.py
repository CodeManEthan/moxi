"""What a check does with a cloud session that gave it no result, where the cloud is one of
its project's places: the record it leaves, the place asked next, and a cloud that can't be
sent or read; a session's result beside a worktree with changes not committed; and a cloud
that stays full past `cloud_check.full_wait_s`. The cloud and the lanes are stand-ins, and
the clock is the tests' own."""

from __future__ import annotations

import shlex

import pytest
from quiet_kit import is_free, update  # noqa: F401 -- a fixture
from test_check import PY
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_cloud_choice import (  # noqa: F401 -- a fixture
    AWAY,
    CLOUD_FIRST,
    Killed,
    _count_real_polls,
    _fill,
    another,
    killed,
    line,
    longer_line_poll,
    nothing_held,
    over,
    packages,
    place,
    the_run,
)
from test_check_driver import build_lock
from test_check_in_cloud import (  # noqa: F401 -- a fixture
    ROUND,
    check_step,
    configure,
    events,
)
from test_check_in_cloud_send import (  # noqa: F401 -- fixtures
    UNCOMMITTED,
    WAIT_S,
    answer,
    at_sleep,
    cloud,
    no_remote,
    start_set,
    unsaved,
    waits,
)
from test_cut_notices import LEAD, OWNER, Teller, kinds
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import (
    api,
    check_driver,
    check_line,
    check_places,
    checking,
    cloud_check,
    cloud_place,
    cloud_send,
    leads,
    log,
    precheck_owed,
    quiet,
    sending,
    telling,
    write,
)
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused

#: The check, ended with the code that says it did not get to its end.
CUT_HERE = shlex.join([PY, "-c", "raise SystemExit(75)"])
NO_TOKEN = {"status": 401, "refused": "no such token"}


def unusable(place) -> None:  # noqa: F811 -- the fixture's value
    """The newest session's branch gets the result of another tip."""
    place.answer(tip="b" * 40)


def unfinished(place) -> None:  # noqa: F811 -- the fixture's value
    place.answer(exit=124, packages={})


ENDS = [pytest.param(unfinished, cloud_check.UNFINISHED, id="unfinished"),
        pytest.param(unusable, cloud_check.UNUSABLE, id="unusable"),
        pytest.param(lambda _place: None, cloud_check.DEAD, id="dead")]


def cuts(place) -> list[dict]:  # noqa: F811 -- the fixture's value
    return events(place.path, cloud_check.UNFINISHED_EVENT)


def by_cause(place) -> list[tuple]:  # noqa: F811 -- the fixture's value
    return [(one["place"], one["cause"]) for one in cuts(place)]


def a_session_goes(place) -> None:  # noqa: F811 -- the fixture's value
    """A check that started a session was killed while it waited."""
    place.on_sleep = at_sleep(1, killed)
    with pytest.raises(Killed):
        place.run()
    place.sleeps.clear()
    place.on_sleep = lambda _n: None


# -- a session with no result ----------------------------------------------------------------

@pytest.mark.parametrize("options", [{}, {"wait_for_result": False, "if_due": True}],
                         ids=["--wait", "--if-due"])
@pytest.mark.parametrize("ends, cause", ENDS)
def test_a_session_that_gives_no_result_is_recorded_and_a_machine_runs_the_check(
        place, ends, cause, options):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, lambda: ends(place))
    assert place.run(**options).passed
    [cut] = cuts(place)
    assert (cut["place"], cut["cause"], cut["branch"]) == (
        "cloud", cause, place.cloud.branches[0])
    assert cut["why"] and "output" not in cut
    event = the_run(place)
    assert event["place"] == "here" and cause in over(event)["cloud"]
    assert place.kinds()[-2:] == ["check.unfinished", "check.ran"]
    assert len(place.cloud.fires) == 1 and nothing_held()
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0


@pytest.mark.parametrize("ends, cause, times", [
    (unfinished, "unfinished", 1), (unusable, "unusable", 1), (lambda _place: None, "dead", 2)],
    ids=["unfinished", "unusable", "dead"])
def test_a_cloud_that_is_the_only_place_is_used_up_as_any_place(
        place, ends, cause, times, capsys):  # noqa: F811 -- the fixture's value
    place.set('["cloud"]')
    place.on_sleep = at_sleep(1, lambda: ends(place))
    for _again in range(2):
        assert main(["check", ROUND, "B1", "--wait"]) == 1
        said = capsys.readouterr().err
        assert f"the cloud: used up at this tip: {', then '.join([cause] * times)}" in said
        assert "cloud_check's packages_max" in said and "--again" in said
    assert by_cause(place) == [("cloud", cause)] * times
    assert len(place.cloud.fires) == times and nothing_held()


@pytest.mark.parametrize("ends, cause", ENDS)
def test_a_sessions_cut_keeps_the_pick_of_the_check_that_waited_for_it(
        place, ends, cause):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST, pick=packages("one", "two"))
    place.on_sleep = at_sleep(1, lambda: ends(place))
    assert place.run().passed
    [cut] = cuts(place)
    assert (cut["cause"], cut["pick"], cut["pick_folder"]) == (cause, ["one", "two"], "{name}")


@pytest.mark.parametrize("options", [{"wait_for_result": False}, {}],
                         ids=["plain", "--wait"])
def test_a_sessions_cut_found_before_the_pick_is_read_names_none(
        place, options):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST, pick=packages("one"))
    a_session_goes(place)
    unfinished(place)
    place.run(**options)
    [cut] = cuts(place)
    assert "pick" not in cut and "pick_folder" not in cut


def test_a_fresh_session_asked_for_at_a_used_up_tip_is_a_place_left(place):  # noqa: F811
    place.set('["cloud"]')
    place.on_sleep = at_sleep(1, lambda: unusable(place))
    with pytest.raises(check_places.AllUsedUp):
        place.run()
    assert not api.check_due(ROUND, "B1")["due"]
    place.run(wait_for_result=False, ask_again=True)
    assert api.check_due(ROUND, "B1")["due"]
    place.sleeps.clear()
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"
    assert api.check_due(ROUND, "B1")["reason"] == "check-passed-at-tip"


def test_a_cloud_that_gave_nothing_once_is_asked_again_after_the_machines(place):  # noqa: F811
    place.set(CLOUD_FIRST, runs=CUT_HERE)
    place.on_sleep = lambda _n: place.answer() if len(place.cloud.fires) == 2 else None
    assert place.run().state == "green"
    assert by_cause(place) == [("cloud", "dead"), ("here", "command")]
    assert len(place.cloud.fires) == 2 and nothing_held()


def test_a_cloud_that_gave_nothing_once_is_not_asked_while_a_machine_is_waited_for(
        place, holder):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    held = holder(checking.lock_file())
    flags = []

    def frees():
        flags.append(line()[0].fields[check_line.FOR_CLOUD])
        if place.polls == 40:
            held.communicate(timeout=30)

    place.on_poll = frees
    assert place.run().passed
    assert the_run(place)["place"] == "here" and len(place.cloud.fires) == 1
    assert len(flags) == 40 and not any(flags)


def test_a_cloud_that_gave_nothing_once_is_asked_again_once_no_lane_can_be_reached(
        place, monkeypatch):  # noqa: F811 -- the fixture's value
    clock = checking._monotonic, checking._sleep
    place.set('["cloud", "first"]', lane="")
    monkeypatch.setattr(checking, "_monotonic", clock[0])
    monkeypatch.setattr(checking, "_sleep", clock[1])
    tried = []

    def unreachable(lane, *_args, **_options):
        tried.append(place.passed[0])
        raise sending.Unreachable(lane, f"lane {lane} can't be reached")

    monkeypatch.setattr(sending, "PollSession", unreachable)
    sent = []
    place.cloud.answers = [lambda: (sent.append(place.passed[0]), answer(session="one"))[1],
                           lambda: (sent.append(place.passed[0]), answer(session="two"))[1]]
    place.on_sleep = lambda _n: place.answer() if len(place.cloud.fires) == 2 else None
    assert place.run().state == "green"
    limit_s = checking._reach_s(checking.own.load(), "first")
    assert limit_s <= sent[1] - tried[0] < limit_s + 40 and len(tried) > 1
    assert by_cause(place) == [("cloud", "dead")] and nothing_held()


def test_a_fresh_session_a_person_asked_for_that_gives_nothing_goes_on_too(place):  # noqa: F811
    place.set(CLOUD_FIRST)
    assert place.run(wait_for_result=False, ask_again=True).state == "asked"
    place.on_sleep = at_sleep(1, lambda: unusable(place))
    assert place.run().passed and the_run(place)["place"] == "here"
    assert by_cause(place) == [("cloud", "unusable")]


def test_after_the_clouds_cut_the_builds_lock_and_the_kept_place_are_given_back(
        place, monkeypatch):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    kept = {"line_n": 7, "priority": 2, "priority_by": "coder"}
    monkeypatch.setattr(precheck_owed, "run_owed", lambda *_args, **_options: (None, kept))
    free, tickets = [], []
    take, slot = check_driver.Driver.take, check_line.slot

    def takes(driver, *args, **options):
        free.append(is_free(build_lock()) and quiet.live_tickets() == [] and line() == [])
        return take(driver, *args, **options)

    def slots(path, fields, **options):
        if path == checking.lock_file():
            tickets.append(dict(fields))
        return slot(path, fields, **options)

    monkeypatch.setattr(check_driver.Driver, "take", takes)
    monkeypatch.setattr(check_line, "slot", slots)
    place.on_sleep = at_sleep(1, lambda: unusable(place))
    assert place.run(wait_for_result=False, if_due=True).passed
    assert free == [True, True]
    assert [(one.get("line_n"), one["priority"]) for one in tickets] == [(None, 2)]


# -- the last look -----------------------------------------------------------------------------

def test_the_read_that_finds_a_session_dead_is_the_last_look(place, monkeypatch):  # noqa: F811
    """A result that came between the two reads is recorded, not a dead session."""
    place.set(CLOUD_FIRST)
    record = cloud_send.Checked._record

    def comes_first(one):
        place.answer()
        return record(one)

    monkeypatch.setattr(cloud_send.Checked, "_record", comes_first)
    assert place.run().state == "green" and cuts(place) == []
    assert the_run(place)["place"] == "cloud"


def test_another_checks_record_of_the_same_end_is_not_made_twice(place, monkeypatch):  # noqa: F811
    place.set(CLOUD_FIRST)
    a_session_goes(place)
    place.passed[0] += WAIT_S
    read_result, reads = cloud_check.read_result, []

    def recorded_first(*args, **options):
        found = read_result(*args, **options)
        reads.append(found)
        if len(reads) == 2:
            request = place.request()
            log.append(place.path, cloud_check.UNFINISHED_EVENT, {
                **{key: request[key] for key in ("stage", "commit", "merge_base", "branch")},
                "result_commit": None, "result_exit": None, "place": "cloud",
                "cause": cloud_check.DEAD, "why": "recorded by another check"}, by="coder")
        return found

    monkeypatch.setattr(cloud_check, "read_result", recorded_first)
    assert place.run().passed and len(reads) == 2
    assert [one["why"] for one in cuts(place)] == ["recorded by another check"]


@pytest.mark.parametrize("passed_s, comes, cause", [
    (0.0, True, None), (WAIT_S, True, None), (WAIT_S, False, "dead")],
    ids=["a result before its time", "a result after it", "no result after it"])
def test_a_remote_that_can_be_read_again_says_how_the_session_ended(
        place, monkeypatch, passed_s, comes, cause):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    a_session_goes(place)
    place.passed[0] += passed_s
    with monkeypatch.context() as unread:
        no_remote(unread)

        def comes_back(n):
            assert cuts(place) == [] and place.runs() == []
            if n == 5:
                unread.undo()
                place.on_sleep = lambda _n: None
                if comes:
                    place.answer()

        place.on_sleep = comes_back
        done = place.run()
    assert done.passed and the_run(place)["place"] == ("here" if cause else "cloud")
    assert by_cause(place) == ([("cloud", cause)] if cause else [])
    assert len(place.cloud.fires) == 1


def test_a_remote_that_is_never_read_leaves_the_request_to_the_next_run(
        place, monkeypatch, capsys):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    a_session_goes(place)
    began_s = place.passed[0]
    with monkeypatch.context() as unread:
        no_remote(unread)
        assert main(["check", ROUND, "B1", "--wait"]) == 75
        assert "no result could be read" in capsys.readouterr().err
    # The session's own time, then as long again.
    assert 2 * WAIT_S - 60 <= place.passed[0] - began_s <= 2 * WAIT_S + 60
    assert cuts(place) == [] and place.runs() == [] and nothing_held()
    place.sleeps.clear()
    place.answer()
    assert place.run().state == "green" and len(place.cloud.fires) == 1


# -- a plain check -----------------------------------------------------------------------------

@pytest.mark.parametrize("ends, cause", ENDS)
def test_a_plain_check_records_the_cut_and_goes_on_to_no_other_place(
        place, ends, cause, capsys):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    a_session_goes(place)
    ends(place)
    place.passed[0] += WAIT_S
    assert main(["check", ROUND, "B1"]) == 1
    said = capsys.readouterr().out
    assert "in a cloud session: unfinished" in said and "recorded as" in said
    assert by_cause(place) == [("cloud", cause)] and place.runs() == []
    [way_on] = [one for one in said.splitlines() if one.startswith("  next: ")]
    assert "B1 --wait goes on with " in way_on and "this machine" in way_on
    assert "--again" not in said and "--local" not in said
    assert cloud_send.Sessions("proj-a").others("", wait_s=WAIT_S) == 0
    # The cut has its end, so the next one asks the places left.
    assert main(["check", ROUND, "B1"]) == 0 and the_run(place)["place"] == "here"


def test_a_plain_check_that_records_the_last_cut_names_the_ways_past_it(
        place, capsys):  # noqa: F811 -- the fixture's value
    place.set('["cloud"]')
    a_session_goes(place)
    unusable(place)
    assert main(["check", ROUND, "B1"]) == 1
    said = capsys.readouterr().out
    assert "B1 --again, then " in said and "B1 --local runs" in said
    assert "goes on" not in said
    [owed] = check_step(place.path).owes
    assert "is used up" in owed and "the cloud: unusable (" in owed
    assert "--again and then moxi rounds check --wait" in owed and "in the cloud:" not in owed


# -- a cloud that can't be sent the check --------------------------------------------------------

def test_a_cloud_a_person_must_fix_is_out_and_a_machine_runs_the_check(place, holder):  # noqa: F811
    place.set(CLOUD_FIRST)
    held = holder(checking.lock_file())
    place.cloud.answers = [answer(**NO_TOKEN)]

    def frees():
        assert line()[0].fields[check_line.FOR_CLOUD] is False
        if place.polls == 40:
            held.communicate(timeout=30)

    place.on_poll = frees
    assert place.run().passed
    event = the_run(place)
    assert event["place"] == "here" and "no such token" in over(event)["cloud"]
    assert len(place.cloud.fires) == 1 and cuts(place) == [] and nothing_held()


def test_with_no_place_but_a_cloud_a_person_must_fix_the_command_exits_3(place, capsys):  # noqa: F811
    place.set(CLOUD_FIRST, runs=CUT_HERE)
    place.cloud.answers = [answer(**NO_TOKEN), answer(**NO_TOKEN)]
    for _again in range(2):
        assert main(["check", ROUND, "B1", "--wait"]) == 3
        said = capsys.readouterr().err
        assert "no such token" in said and "this machine: used up" in said
    assert by_cause(place) == [("here", "command")] and nothing_held()


def test_without_the_cloud_module_a_machine_runs_the_check(place, monkeypatch):  # noqa: F811
    place.set(CLOUD_FIRST)

    def missing(_one):
        raise cloud_send.NeedsPerson([checking.Unmet("no cloud module", "install it")])

    monkeypatch.setattr(cloud_send.Checked, "cloud", missing)
    assert place.run().passed and "no cloud module" in over(the_run(place))["cloud"]
    assert place.kinds() == ["check.ran"]


def test_a_cloud_that_takes_nothing_beside_a_machine_used_up_is_tried_till_its_wait_ends(
        place, capsys, longer_line_poll):  # noqa: F811 -- the fixtures' values
    place.set(CLOUD_FIRST, runs=CUT_HERE)
    place.cloud.answers = [answer(**AWAY)] * 99
    assert main(["check", ROUND, "B1", "--wait"]) == 75
    assert "the cloud took nothing" in capsys.readouterr().err
    assert by_cause(place) == [("here", "command")] and nothing_held()


def test_a_build_that_moved_while_the_cloud_had_it_ends_the_check_at_once(place):  # noqa: F811
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, lambda: place.tree.commit("more.txt", "more work"))
    with pytest.raises(Refused, match="the build moved"):
        place.run()
    assert cuts(place) == [] and place.runs() == [] and nothing_held()


# -- a process that ends -----------------------------------------------------------------------

@pytest.mark.parametrize("kind, fires", [(cloud_check.UNFINISHED_EVENT, 1),
                                         (cloud_check.REQUESTED, 2)])
def test_a_process_that_ends_after_a_record_leaves_the_rest_to_the_next_run(
        place, monkeypatch, kind, fires):  # noqa: F811 -- the fixture's value
    """It ends as the cut is on record, and as the second request is."""
    place.set('["cloud"]')
    a_session_goes(place)
    place.passed[0] += WAIT_S
    record = write.record

    def ends_there(*args, **options):
        found = record(*args, **options)
        if found.events and found.events[-1]["type"] == kind:
            raise Killed
        return found

    with monkeypatch.context() as ends:
        ends.setattr(write, "record", ends_there)
        with pytest.raises(Killed):
            place.run()
    assert by_cause(place) == [("cloud", "dead")]
    asked = len(events(place.path, cloud_check.REQUESTED))
    place.sleeps.clear()
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run(wait_for_result=False, if_due=True).state == "green"
    assert (asked, len(events(place.path, cloud_check.REQUESTED))) == (fires, 2)
    assert len(place.cloud.fires) == 2 and len(cuts(place)) == 1


# -- who is told -------------------------------------------------------------------------------

@pytest.fixture
def teller(place, monkeypatch):  # noqa: F811 -- the fixture's value
    """comms, for a round with a lead, each send made with nothing held."""
    leads.mark(ROUND, LEAD, by="planner")

    def holds_nothing() -> None:
        assert nothing_held() and is_free(build_lock()), "a notice was sent with something held"

    found = Teller()
    found.at_send = holds_nothing
    monkeypatch.setattr(telling, "comms_at", lambda: (found, telling.HEADS_UP_INTERFACE))
    return found


@pytest.mark.parametrize("ends, cause", ENDS)
def test_a_green_after_a_sessions_cut_is_told_by_its_cause(place, teller, ends, cause):  # noqa: F811
    """The lead hears of a check that didn't get to its end, the owner of the other two."""
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, lambda: ends(place))
    assert place.run().passed
    branch = place.cloud.branches[0]
    if cause == cloud_check.UNFINISHED:
        [text] = teller.to(LEAD)
        assert "the cloud: unfinished" in text and kinds(teller) == []
    else:
        [text] = teller.to(OWNER)
        assert kinds(teller) == [("cloud", cause)] and teller.to(LEAD) == []
        assert "[projects.proj-a.cloud_check]" in text
    assert branch in text


def test_a_plain_check_tells_the_owner_of_the_cut_it_records(place, teller):  # noqa: F811
    place.set(CLOUD_FIRST)
    a_session_goes(place)
    unusable(place)
    assert place.run(wait_for_result=False).state == "unfinished"
    assert kinds(teller) == [("cloud", "unusable")] and teller.to(LEAD) == []


def test_the_owner_is_told_once_a_day_of_a_cloud_a_person_must_fix(place, teller, capsys):  # noqa: F811
    place.set('["cloud"]')
    place.cloud.answers = [answer(**NO_TOKEN), answer(**NO_TOKEN)]
    for _again in range(2):
        assert main(["check", ROUND, "B1", "--wait"]) == 3
    [text] = teller.to(OWNER)
    assert "the cloud" in text and "no such token" in text and "To fix it: " in text
    assert kinds(teller) == [("cloud", "needs-person")] and teller.to(LEAD) == []
    assert "no such token" in capsys.readouterr().err


def test_a_cloud_that_takes_nothing_now_is_told_to_nobody(place, teller):  # noqa: F811
    place.set(CLOUD_FIRST)
    place.cloud.answers = [answer(**AWAY)] * 99
    assert place.run().passed and the_run(place)["place"] == "here"
    assert teller.calls == []


# -- changes not committed beside a session that was sent ----------------------------------

def test_a_result_that_comes_after_the_worktree_changed_is_recorded_among_places(
        place, capsys):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    place.on_sleep = lambda n: {1: lambda: unsaved(place.tree),
                                2: lambda: place.answer(exit=1, failed_ids=["t::x"])}.get(
        n, lambda: None)()

    assert main(["check", ROUND, "B1", "--wait"]) == 1

    assert place.kinds()[-1] == "check.ran" and the_run(place)["place"] == "cloud"
    assert len(place.cloud.fires) == 1 and nothing_held()


@pytest.mark.parametrize("goes_on", [False, True], ids=["ended", "going"])
def test_a_check_started_again_beside_a_changed_worktree_takes_the_sessions_result(
        place, goes_on):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    a_session_goes(place)
    unsaved(place.tree)
    if goes_on:
        place.on_sleep = at_sleep(2, place.answer)
    else:
        place.answer()

    done = place.run()

    assert (done.state, len(place.cloud.fires)) == ("green", 1)
    assert place.kinds().count("check.requested") == 1
    assert the_run(place)["place"] == "cloud" and len(place.sleeps) == 2 * goes_on
    assert nothing_held()


def test_a_plain_check_beside_a_changed_worktree_records_the_result_among_places(
        place):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    a_session_goes(place)
    unsaved(place.tree)
    place.answer()

    done = place.run(wait_for_result=False)

    assert (done.state, len(place.cloud.fires)) == ("green", 1)
    assert the_run(place)["place"] == "cloud"


@pytest.mark.parametrize("ends, cause", ENDS)
def test_a_cut_beside_a_changed_worktree_is_recorded_and_then_refused(
        place, ends, cause):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    place.on_sleep = at_sleep(1, lambda: (unsaved(place.tree), ends(place)))

    with pytest.raises(Refused, match=UNCOMMITTED) as caught:
        place.run()

    assert by_cause(place) == [("cloud", cause)] and caught.value.done
    assert place.runs() == [] and len(place.cloud.fires) == 1
    assert place.kinds().count("check.requested") == 1 and nothing_held()


def test_a_changed_worktree_with_no_request_sent_runs_nowhere(
        place):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    unsaved(place.tree)
    with pytest.raises(Refused, match=UNCOMMITTED):
        place.run()
    assert place.kinds() == [] and place.cloud.fires == []

    place.tree.git("stash", "-q")
    place.run(wait_for_result=False)
    place.tree.git("stash", "pop", "-q")
    with pytest.raises(Refused, match=UNCOMMITTED):
        place.run()
    assert place.kinds() == ["check.requested"] and place.cloud.fires == []
    assert place.runs() == [] and nothing_held()


def test_the_tip_moving_beside_a_changed_worktree_records_nothing_among_places(
        place):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST)
    place.on_sleep = lambda n: {1: lambda: unsaved(place.tree),
                                2: lambda: place.tree.commit("work.txt", "committed now"),
                                3: place.answer}.get(n, lambda: None)()

    with pytest.raises(Refused, match="moved from") as caught:
        place.run()

    assert "while its check was in the cloud, so nothing is recorded" in str(caught.value)
    assert place.kinds() == ["check.requested", "check.sending", "check.sent"]
    assert place.runs() == [] and nothing_held()


# -- a cloud that stays full ---------------------------------------------------------------

#: What a check says once the cloud had no place for it for `full_wait_s`.
NO_PLACE = "has had no place for this check for"


def no_place_said(place) -> list[str]:  # noqa: F811 -- the fixture's value
    return [said for said in place.said if NO_PLACE in said]


def test_past_full_wait_s_a_full_cloud_leaves_the_check_to_a_machine_named_after_it(
        place, holder, monkeypatch):  # noqa: F811 -- the fixture's value
    place.set('["first", "cloud", "here"]', lane="", at_once=1, full_wait_s=30)
    _count_real_polls(place, monkeypatch)
    _fill(place)
    holder(place.first.lock)
    takes = []

    def steps():
        place.passed[0] += 5.0
        if line():
            takes.append((place.passed[0], tuple(line()[0].fields[check_line.TAKES])))

    place.on_poll = steps
    assert place.run().passed

    event = the_run(place)
    assert event["place"] == "here"
    assert over(event)["cloud"] == "it had no place for this check for 30 s"
    assert "first" in over(event) and not place.cloud.fires
    began = takes[0][0]
    assert all("here" not in one for at_s, one in takes if at_s - began < 30)
    assert [said.split(NO_PLACE)[0] for said in no_place_said(place)] == ["the cloud "]
    assert "the machines named after it are asked too" in no_place_said(place)[0]
    assert nothing_held()


def test_a_full_wait_s_of_0_asks_the_machines_after_the_cloud_at_once(
        place):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST, at_once=1, full_wait_s=0)
    _fill(place)

    assert place.run().passed

    assert the_run(place)["place"] == "here" and not place.cloud.fires
    assert "cloud" in over(the_run(place)) and len(no_place_said(place)) == 1
    assert place.polls <= 2 and nothing_held()


def test_before_full_wait_s_a_full_cloud_holds_the_check_from_the_machines_after_it(
        place):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST, at_once=1, full_wait_s=60)
    counted = _fill(place)

    def free():
        if place.passed[0] >= 50:
            counted.remove("another")

    place.on_poll = free
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"

    assert the_run(place)["place"] == "cloud" and no_place_said(place) == []
    assert len(place.cloud.fires) == 1 and nothing_held()


def test_full_wait_s_is_read_again_during_the_wait(place):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST, at_once=1)
    _fill(place)

    def shorter():
        if place.polls == 3:
            place.set(CLOUD_FIRST, at_once=1, full_wait_s=5)

    place.on_poll = shorter
    assert place.run().passed

    assert the_run(place)["place"] == "here" and len(no_place_said(place)) == 1
    assert place.passed[0] < 5 + 2 * cloud_place.SETTINGS_KEPT_S and nothing_held()


def test_past_full_wait_s_a_place_in_the_cloud_that_frees_first_is_the_checks(
        place, holder):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST, at_once=1, full_wait_s=5)
    counted = _fill(place)
    holder(checking.lock_file())  # this machine is busy all through
    later = []

    def steps():
        if no_place_said(place) and not later:
            later.append(another("proj-a/later"))
        if later and place.polls % 4 == 0 and counted.others("", wait_s=WAIT_S):
            [mine] = [one for one in line() if one.fields.get(write.ROUND) == ROUND]
            assert mine.fields[check_line.FOR_CLOUD] is True
            assert "here" in mine.fields[check_line.TAKES]
            # The check behind it finds an earlier one waiting for the cloud.
            assert check_line.ahead_for_cloud(checking.lock_file(), "proj-a",
                                              later[0]) is not None
            if place.passed[0] >= 20:
                counted.remove("another")

    place.on_poll = steps
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"

    assert the_run(place)["place"] == "cloud" and len(place.cloud.fires) == 1
    assert len(no_place_said(place)) == 1 and place.passed[0] >= 20
    check_line.leave(checking.lock_file(), later[0])
    assert check_line.ahead_for_cloud(checking.lock_file(), "proj-a") is None


def test_the_full_wait_counts_while_an_earlier_check_waits_for_the_cloud(
        place):  # noqa: F811 -- the fixture's value
    place.set(CLOUD_FIRST, full_wait_s=5)  # the cloud has room
    earlier = another("proj-a/earlier")
    takes = []

    def steps():
        mine = [one for one in line() if one.fields.get(write.ROUND) == ROUND]
        if mine:
            takes.append((place.passed[0], tuple(mine[0].fields[check_line.TAKES])))

    place.on_poll = steps
    assert place.run().passed

    event = the_run(place)
    assert event["place"] == "here" and not place.cloud.fires
    assert over(event)["cloud"] == "it had no place for this check for 5 s"
    assert takes and takes[0][1] == () and len(no_place_said(place)) == 1
    check_line.leave(checking.lock_file(), earlier)
    assert nothing_held()


@pytest.mark.parametrize("order", ['["cloud"]', '["here", "cloud"]'],
                         ids=["only-the-cloud", "nothing-after-the-cloud"])
def test_with_no_machine_after_the_cloud_a_full_cloud_is_waited_for_past_full_wait_s(
        place, holder, order):  # noqa: F811 -- the fixture's value
    place.set(order, at_once=1, full_wait_s=0)
    counted = _fill(place)
    holder(checking.lock_file())  # this machine, where named, is busy

    def free():
        if place.passed[0] >= 30:
            counted.remove("another")

    place.on_poll = free
    place.on_sleep = at_sleep(1, place.answer)
    assert place.run().state == "green"

    assert the_run(place)["place"] == "cloud" and place.passed[0] >= 30
    assert no_place_said(place) == [] and len(place.cloud.fires) == 1
