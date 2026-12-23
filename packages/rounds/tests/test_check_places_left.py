"""What is left of a project's check places at a tip where some of them cut its check, as
the log and the settings say it: the pick a cut keeps, and what `check_due`, `next`, show and
the board make of a tip whose places are all used up. None of them runs the pick."""

from __future__ import annotations

import json

import pytest
from test_check import ROUND, build, ran, repo  # noqa: F401 -- fixtures
from test_check_choice import NOT_READY, packages
from test_check_driver import check
from test_check_places_moves_on import Ends, ends  # noqa: F401 -- a fixture

from moxi_rounds import (
    api,
    board,
    check_places,
    checking,
    ci,
    cloud_check,
    cloud_send,
    log,
    next_step,
    places,
    showing,
    steps,
)
from moxi_rounds import settings as own
from moxi_rounds import state as states

FAILED_AT_TIP = "check-failed-at-tip"


@pytest.fixture
def cut(ends, build):  # noqa: F811 -- fixtures
    """Writes the record of a run at the tip that `place` cut."""

    def write(place: str, cause: str = cloud_check.TIME, **fields) -> dict:
        return log.append(ends.path, cloud_check.UNFINISHED_EVENT, {
            "stage": "B1", "commit": build[1].rev(), "merge_base": build[1].rev("main"),
            "branch": None, "result_commit": None, "result_exit": None, "place": place,
            "cause": cause, "why": f"it was ended by {cause}", "output": f"{place}.log",
            **fields}, by="coder")

    return write


def due() -> dict:
    return api.check_due(ROUND, "B1")


def state_of(ends) -> states.State:  # noqa: F811 -- the fixture's value
    return states.fold(log.read_round(ends.path))


def left(ends, **options) -> check_places.PlacesLeft | None:  # noqa: F811
    state = state_of(ends)
    tip = checking.seen_of(state, ROUND, settings=own.load())["B1"].head
    return check_places.places_left(state, "B1", name=ROUND, settings=own.load(), tip=tip,
                                    **options)


def owes() -> list[str]:
    """What `next` says the check step owes."""
    said = next_step.read(ROUND)
    [group] = [one for one in said["groups"] if one["step"] == steps.CHECK]
    assert group["state"] == steps.READY
    return group.get("owes", [])


def shown() -> tuple[dict | None, str]:
    """B1's places as `moxi rounds show` gives them, as data and in its text."""
    found = showing.show(ROUND, refresh=False)
    [one] = showing.data(found)["builds"]
    return one["check_places"], showing.as_text(found)


def on_board() -> tuple[str, str | None, str]:
    """The state and the word of the check's cell, and the round's phrase."""
    settings = own.load()
    found = showing.show(ROUND, settings=settings, refresh=False)
    part = board.part(found, seen=checking.seen_of(found.state, ROUND, settings=settings),
                      models=settings["models"])
    items = board.Items()
    cells = board.cells(part, items)
    one = cells[(steps.CHECK, "B1")]
    return one["state"], one["word"], "; ".join(
        said["text"] for said in board.phrase(part, cells, items))


# -- the pick on record ------------------------------------------------------------------------

@pytest.mark.parametrize("named", [{}, {"local": True}, {"lane": "first"}],
                         ids=["by the list", "here", "lane"])
def test_a_machines_cut_keeps_the_pick_its_check_read(ends, named):  # noqa: F811
    ends.set('["here"]', pick=packages("a", "b"))
    ends.plays(here="75", first="75")
    if named:
        assert isinstance(check(**named), checking.Cut)
    else:
        with pytest.raises(check_places.AllUsedUp):
            check()
    [one] = ends.cuts
    assert (one["pick"], one["pick_folder"]) == (["a", "b"], "{name}")


@pytest.mark.parametrize("pick", [None, "raise SystemExit(3)"], ids=["none", "unread"])
def test_a_cut_of_a_check_with_no_pick_keeps_none(ends, pick):  # noqa: F811
    ends.set('["here"]', pick=pick)
    ends.plays(here="75")
    check(local=True)
    [one] = ends.cuts
    assert "pick" not in one and "pick_folder" not in one


# -- every place used up -------------------------------------------------------------------------

def test_a_used_up_tip_is_not_due_and_next_show_and_the_board_name_places_and_causes(
        ends):  # noqa: F811 -- the fixture's value
    ends.set('["first", "here"]')
    ends.plays(first="75", here="75")
    with pytest.raises(check_places.AllUsedUp):
        check(if_due=True)

    found = due()
    assert (found["due"], found["reason"]) == (False, FAILED_AT_TIP)
    assert found["run"] == {"n": ends.cuts[-1]["n"], "exit": 1,
                            "log": str(places.expand_home(ends.cuts[-1]["output"]))}
    [owed] = owes()
    data, text = shown()
    for said in (found["detail"], owed, text):
        assert "every place that fits the check is used up" in said
        assert "lane first: command (" in said and "this machine: command (" in said
    assert "moxi rounds check --local, or moxi rounds check --lane NAME" in owed
    assert f"moxi rounds check {ROUND} B1 --local" in text
    assert (data["used_up"], data["left"]) == (True, [])
    assert [(one["place"], one["causes"]) for one in data["places"]] == [
        ("first", ["command"]), ("here", ["command"])]
    state, word, phrase = on_board()
    assert (state, word) == (board.FAILED, "used up")
    assert "used up: lane first: command; this machine: command" in phrase
    # Read again and again, it stays so, and the check itself runs nothing more.
    with pytest.raises(check_places.AllUsedUp):
        check(if_due=True)
    assert due() == found and ends.runs == ["first", "here"]


def test_with_a_place_left_the_check_stays_due_and_each_reader_says_what_goes_on(
        ends, cut):  # noqa: F811 -- the fixture's value
    ends.set('["first", "here"]')
    cut("first")
    assert (due()["due"], due()["run"]) == (True, None)
    [owed] = owes()
    data, text = shown()
    for said, command in ((owed, "moxi rounds check"),
                          (text, f"moxi rounds check {ROUND} B1")):
        assert "the check gave no result" in said and "lane first: time (" in said
        assert f"{command} goes on with this machine" in said and "--local" not in said
    assert (data["used_up"], data["left"]) == (False, ["here"])
    assert on_board()[:2] == (board.OWED, "owed")


@pytest.mark.parametrize("cause, code", [("time", None), ("memory", 1), ("lost", 1)])
def test_the_run_of_a_used_up_tip_has_no_exit_code_only_for_a_time_limit(
        ends, cut, cause, code):  # noqa: F811 -- the fixture's value
    ends.set('["here"]')
    cut("here", cause)
    newest = cut("here", cause)
    assert due()["run"]["exit"] == code and due()["run"]["n"] == newest["n"]


def test_a_place_that_may_have_cut_it_by_chance_is_left_until_the_second_time(
        ends, cut):  # noqa: F811 -- the fixture's value
    ends.set('["first"]')
    cut("first", cloud_check.LOST)
    assert due()["due"] and left(ends).left == ("first",)
    cut("first", cloud_check.KILLED)
    assert not due()["due"] and "lost, then killed" in due()["detail"]


def test_after_a_75_the_check_stays_due(ends):  # noqa: F811 -- the fixture's value
    ends.set('["first", "second"]', second=f"preflight = [{json.dumps(NOT_READY)}]")
    ends.plays(first="75")
    with pytest.raises(cloud_send.NoResult):
        check(if_due=True)
    assert due()["due"] and left(ends).left == ("second",)


# -- the places that fit ----------------------------------------------------------------------------

def test_a_place_the_pick_on_record_rules_out_is_not_left(ends):  # noqa: F811
    ends.set('["first", "here"]', first="packages_max = 1", pick=packages("a", "b"))
    ends.plays(here="75")
    with pytest.raises(check_places.AllUsedUp):
        check(if_due=True)
    assert ends.runs == ["here"] and not due()["due"] and left(ends).fits == ("here",)


def test_no_reader_runs_the_pick(ends, cut, monkeypatch):  # noqa: F811
    ends.set('["first", "here"]', first="packages_max = 1", pick=packages("a", "b"))
    cut("here", pick=["a", "b"], pick_folder="{name}")

    def runs(*_args, **_options):
        raise AssertionError("a reader ran the pick")

    monkeypatch.setattr(ci, "run_packages", runs)
    assert not due()["due"] and "used up" in owes()[0]
    assert shown()[0]["used_up"] and on_board()[0] == board.FAILED


def test_the_newest_pick_at_the_tip_says_what_fits(ends, cut):  # noqa: F811
    ends.set('["first", "here"]', first="packages_max = 1", pick=packages("a", "b"))
    cut("here", cloud_check.LOST, pick=["a"])
    cut("here", cloud_check.LOST, pick=["a", "b"])
    cut("second")
    assert left(ends).fits == ("here",) and not due()["due"]


def test_with_no_pick_on_record_every_place_fits_and_the_check_itself_ends_with_1(
        ends, cut):  # noqa: F811 -- the fixture's value
    ends.set('["first", "here"]', first="packages_max = 1", pick=packages("a", "b"))
    cut("here")
    assert due()["due"] and left(ends).left == ("first",)
    with pytest.raises(check_places.AllUsedUp):
        check(if_due=True)
    assert ends.runs == [] and len(ends.cuts) == 1


def test_a_place_added_to_the_list_after_the_cuts_makes_the_tip_due_again(
        ends, cut):  # noqa: F811 -- the fixture's value
    ends.set('["here"]')
    cut("here")
    assert not due()["due"]
    ends.set('["here", "first"]')
    assert due()["due"] and on_board()[0] == board.OWED
    assert check(if_due=True).passed and ends.runs == ["first"]


# -- what it goes by --------------------------------------------------------------------------------

def test_full_and_scoped_cuts_stay_apart(ends, cut):  # noqa: F811
    ends.set('["here"]')
    cut("here", full=True)
    assert due()["due"] and left(ends) is None and owes() == []
    assert left(ends, full=True).is_used_up
    assert "moxi rounds check --full --urgent" in left(ends, full=True).way_on(
        "moxi rounds check")


@pytest.mark.parametrize("code, reason", [(0, "check-passed-at-tip"), (1, FAILED_AT_TIP)])
def test_a_result_beside_the_cuts_is_what_every_reader_goes_by(
        ends, cut, code, reason):  # noqa: F811 -- the fixture's value
    ends.set('["here"]')
    ends.plays(here=str(code))
    check()
    cut("here")
    found = due()
    [result] = ran(ends.path)
    assert (found["reason"], found["run"]["exit"], found["run"]["n"]) == (
        reason, code, result["n"])
    assert left(ends) is None and shown()[0] is None


def test_a_green_that_no_longer_counts_leaves_a_used_up_tip_not_due(ends, cut):  # noqa: F811
    ends.set('["here"]')
    assert check().passed and not due()["due"]
    # The project's check gets other words.
    ends.plans = ends.plans / "more"
    ends.plans.mkdir()
    ends.set('["here"]')
    assert due()["due"]
    cut("here")
    assert not due()["due"] and due()["reason"] == FAILED_AT_TIP


def test_another_tip_has_all_its_places(ends, cut, build):  # noqa: F811
    ends.set('["here"]')
    cut("here")
    build[1].commit("more.txt", "more work")
    assert due()["due"] and left(ends) is None and shown()[0] is None


@pytest.mark.parametrize("order, is_due", [('["here"]', True), (None, False)])
def test_a_cut_run_from_before_the_record_ends_the_check_only_with_no_list(
        ends, order, is_due):  # noqa: F811 -- the fixture's value
    ends.set(None)
    ends.plays(here="75")
    check(urgent=True)
    ends.set(order)
    assert due()["due"] is is_due


def test_with_no_list_a_cut_on_record_changes_no_reader(ends, cut):  # noqa: F811
    ends.set(None)
    before = due(), owes(), on_board()
    cut("here")
    assert (due(), owes(), on_board()) == before
    assert left(ends) is None and shown()[0] is None
