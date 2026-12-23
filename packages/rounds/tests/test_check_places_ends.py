"""How a place ends a build's whole check with no result, in a project that names its check
places: what the log keeps of it, and what each reader of that record makes of it."""

from __future__ import annotations

import pytest
from test_check_counts import MET, ROUND, built, configure  # noqa: F401 -- fixtures
from test_check_in_cloud import ask, events, lane_push, result, session_push
from test_check_in_cloud import configure as by_cloud  # noqa: F401 -- fixture
from test_check_in_cloud import made  # noqa: F401 -- fixture
from test_queue_join import no_lander_process, repo, round_log  # noqa: F401 -- fixtures

from moxi_rounds import (
    board,
    check_places,
    checking,
    cloud_check,
    cloud_send,
    log,
    notices,
    showing,
    steps,
)
from moxi_rounds.errors import Refused

MACHINES = pytest.mark.parametrize("place", ["here", "far"])


def asked(built) -> dict:  # noqa: F811 -- a fixture's value
    """A request for a check in the cloud at the tip of B1."""
    return log.append(built.path, cloud_check.REQUESTED, {
        "stage": "B1", "commit": built.tree.rev(), "merge_base": built.repo.rev("main"),
        "branch": "cloud/b1"}, by="coder")


def cut(built, place: str, cause: str = cloud_check.TIME, **fields) -> dict:  # noqa: F811
    """What a machine's check that gave no result leaves on record at the tip of B1, one on
    a lane with the pick its check had read."""
    picked = {} if place == "here" else {"pick": ["one"], "pick_folder": "{name}"}
    return log.append(built.path, cloud_check.UNFINISHED_EVENT, {
        "stage": "B1", "commit": built.tree.rev(), "merge_base": built.repo.rev("main"),
        "branch": None, "result_commit": None, "result_exit": None, "place": place,
        "cause": cause, "why": "it ran past its time limit", "output": "check-1.log",
        **picked, **fields}, by="coder")


def shown() -> tuple[dict, str]:
    """B1 as `moxi rounds show` gives it, as data and as text."""
    found = showing.show(ROUND, refresh=False)
    [build] = showing.data(found)["builds"]
    return build, showing.as_text(found)


# -- the record and its readers ------------------------------------------------------------

@MACHINES
def test_a_cut_of_a_machine_ends_no_cloud_request(built, configure, place):  # noqa: F811
    configure("cloud")
    request = asked(built)
    cut(built, place)

    state = built.state
    assert cloud_check.result_of(state, "B1", request) is None
    assert cloud_check.open_request(state, "B1") == request
    assert [one["branch"] for one in cloud_check.every_open_request()["requests"]] == [
        "cloud/b1"]
    assert cloud_check.unfinished(state, "B1") is None
    assert cloud_check.recorded(state, "B1") == []
    pending = cloud_check.Read(cloud_check.PENDING, None)
    assert cloud_send.standing(state, "B1", request, pending, wait_s=100.0,
                               passed_s=lambda _event: 0.0).state == cloud_send.UNSENT
    assert "has no result on record yet" in cloud_check.why_not(state, "B1",
                                                                tip=built.tree.rev())


@MACHINES
def test_a_cut_of_a_machine_is_told_as_no_cloud_session(built, configure, place):  # noqa: F811
    configure("cloud")
    asked(built)
    found = cut(built, place)

    build, text = shown()
    assert build["check_request"]["branch"] == "cloud/b1"
    assert build["check_unfinished"] is None
    assert "didn't run to its end" not in text
    words = "check here gave no result" if place == "here" else (
        "check on lane far gave no result")
    assert board.act_words(found) == words
    assert "cloud" not in words


def test_a_cut_of_a_machine_after_one_of_the_cloud_leaves_that_as_the_requests_end(
        built, configure):  # noqa: F811 -- fixtures
    configure("cloud")
    built.cut_in_the_cloud()
    cut(built, "here")

    ended = cloud_check.unfinished(built.state, "B1")
    assert (ended["branch"], ended["result_exit"]) == ("cloud/b1-r2", 124)
    assert shown()[0]["check_unfinished"]["branch"] == "cloud/b1-r2"
    assert [cloud_check.cut_place(one) for one in cloud_check.cuts(built.state, "B1")] == [
        "cloud", "here"]


def test_a_record_that_names_no_place_is_a_cloud_sessions(built, configure):  # noqa: F811
    configure("cloud")
    built.cut_in_the_cloud()
    [old] = cloud_check.cuts(built.state, "B1")

    assert "place" not in old and "cause" not in old
    assert (cloud_check.cut_place(old), cloud_check.cut_cause(old)) == (
        "cloud", cloud_check.UNFINISHED)
    assert board.act_words(old) == "check in a cloud session not finished"


@pytest.mark.parametrize("by", ["local", "cloud"])
@pytest.mark.parametrize("exit_code", [0, 1])
@MACHINES
def test_a_cut_hides_no_older_green_or_red(built, configure, by, exit_code,  # noqa: F811
                                           place):
    configure(by)
    ran = built.here(exit_code)
    cut(built, place)

    assert checking.deciding(built.state, "B1", tip=built.tree.rev()) == ran
    assert built.shown()["exit_code"] == exit_code
    assert built.logged() == (exit_code == 0)
    if exit_code == 0:
        assert built.met() == MET


@MACHINES
def test_a_cut_alone_leaves_the_check_owed_at_its_tip(built, configure, place):  # noqa: F811
    configure()
    before = built.step().state
    cut(built, place)

    assert built.step().state == before != steps.DONE
    assert built.shown() is None and not any(built.met().values())


@pytest.mark.parametrize("step, counts", [("check", True), ("finish", True),
                                          ("verify-build", False)])
def test_a_cut_is_news_for_who_owes_the_check(built, configure, step, counts):  # noqa: F811
    configure()
    group = {"stage": "B1", "step": step}
    before = notices.revision(group, built.state, name=ROUND)
    cut(built, "here")
    assert (notices.revision(group, built.state, name=ROUND) != before) == counts


def test_a_session_that_did_not_finish_is_recorded_with_its_place_and_cause(
        made, by_cloud, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, result(tree, repo, exit=124, packages={}))
    ask()

    [ended] = events(path, cloud_check.UNFINISHED_EVENT)
    assert (ended["place"], ended["cause"], ended["branch"]) == (
        "cloud", cloud_check.UNFINISHED, branch)


# -- the places a tip has used up ----------------------------------------------------------

CHANCE = ("killed", "lost", "dead")
SURE = ("memory", "time", "command", "unfinished", "unusable")
COMMAND = "moxi rounds check proj-a/round B1"


def choice(*places: str, off: tuple = ()) -> check_places.Choice:
    return check_places.Choice(check_places.Fitting(
        places, tuple(check_places.PassedOver(one, "too many packages") for one in off)))


def cuts(**causes) -> dict:
    """The cuts of each place, by the causes it is given, oldest first."""
    return {place: tuple({"place": place, "cause": one, "why": f"ended by {one}",
                          "output": f"{place}.log"} for one in found)
            for place, found in causes.items()}


def end(one: check_places.Choice, **more) -> Exception:
    return one.none_left(repo="proj-a", command=COMMAND, again=f"{COMMAND} --if-due", **more)


@pytest.mark.parametrize("cause", SURE)
def test_one_cut_that_says_something_of_the_build_uses_a_place_up(cause):
    one = choice("a", "here")
    one.go_by(cuts(a=[cause]))
    assert (one.places, one.takes(0.0), one.once_cut) == (("here",), ("here",), frozenset())
    assert one.passed_over() == (check_places.PassedOver(
        "a", f"used up at this tip: {cause} (ended by {cause}; see a.log)"),)


@pytest.mark.parametrize("cause", CHANCE)
def test_a_cut_that_may_be_chance_puts_a_place_last_and_the_second_uses_it_up(cause):
    one = choice("a", "here", "b")
    one.go_by(cuts(a=[cause]))
    assert (one.places, one.once_cut) == (("here", "b", "a"), {"a"})
    assert one.takes(0.0) == ("here", "b", "a")
    [over] = one.passed_over("b")
    assert over.place == "a" and f"no result once: {cause}" in over.why
    assert one.passed_over("a") == ()
    one.go_by(cuts(a=[cause, cause]))
    assert one.places == ("here", "b")
    assert one.passed_over()[0].why.startswith(f"used up at this tip: {cause}, then {cause}")


def test_two_cuts_of_different_chances_use_a_place_up_and_two_places_with_one_do_not():
    one = choice("a", "b", "here")
    one.go_by(cuts(a=["killed", "lost"], b=["lost"], here=["killed"]))
    assert one.places == ("b", "here")


def test_the_choice_keeps_what_the_places_said_while_the_log_changes():
    one = choice("a", "b", "here")
    one.said("a", "busy")
    one.drop("b", "not ready")
    one.go_by(cuts(here=["time"]))
    assert one.takes(0.0) == ("a",) and one.lanes == one.left == ("a",)
    assert [found.place for found in one.passed_over()] == ["a", "b", "here"]


def test_the_cuts_at_a_tip_are_told_apart_by_place_and_by_full(built):  # noqa: F811
    tip = built.tree.rev()
    cut(built, "far", "lost")
    cut(built, "far", "time", full=True)
    cut(built, "here", "killed", commit="0" * 40)
    log.append(built.path, cloud_check.UNFINISHED_EVENT, {
        "stage": "B1", "commit": tip, "merge_base": built.repo.rev("main"),
        "branch": "cloud/b1", "result_commit": "c" * 40, "why": "1 of 2 packages"},
        by="coder")
    found = check_places.cuts_at(built.state, "B1", tip=tip)
    assert {place: [one.get("cause") for one in each] for place, each in found.items()} == {
        "far": ["lost"], "cloud": [None]}
    assert check_places.is_used_up(found["cloud"])
    assert "see cloud/b1" in check_places.cut_words(found["cloud"])
    full = check_places.cuts_at(built.state, "B1", tip=tip, full=True)
    assert list(full) == ["far"] and check_places.is_used_up(full["far"])
    assert check_places.cuts_at(built.state, "B1", tip=None) == {}


# -- the end of a check with no place left -------------------------------------------------

def test_a_place_out_for_a_cause_that_may_pass_makes_the_check_worth_running_again():
    one = choice("a", "cloud", "here")
    one.go_by(cuts(here=["time"]))
    one.drop("a", "its preflight failed")
    one.drop("cloud", "no token", cause=check_places.NEEDS_PERSON, fix="make a token")
    found = end(one)
    assert isinstance(found, cloud_send.NoResult) and found.exit_code == 75
    assert "lane a: its preflight failed" in found.reason and "--if-due" in found.fix


def test_a_cloud_that_needs_a_person_refuses_a_check_whose_machines_are_used_up():
    one = choice("cloud", "here")
    one.go_by(cuts(here=["memory"]))
    one.drop("cloud", "no token", cause=check_places.NEEDS_PERSON, fix="make a token")
    found = end(one)
    assert isinstance(found, Refused) and found.exit_code == 3
    assert "the cloud: no token" in str(found) and "make a token" in str(found)


@pytest.mark.parametrize("requests", [True, False], ids=["requests-used", "cut"])
def test_with_every_place_used_up_the_words_name_cause_setting_and_ways_on(requests):
    one = choice("a", "cloud", "here", off=("b",))
    one.go_by(cuts(a=["lost", "lost"], here=["time"],
                   **({} if requests else {"cloud": ["unfinished"]})))
    if requests:
        one.drop("cloud", "3 requests are used", cause=check_places.USED_UP)
    found = end(one)
    assert isinstance(found, check_places.AllUsedUp) and found.exit_code == 1
    for words in ("lane a: used up at this tip: lost, then lost (ended by lost; see a.log)",
                  "this machine: used up at this tip: time",
                  "3 requests are used" if requests else "the cloud: used up"):
        assert words in found.reason
    for words in ("lane a by packages_max or not_packages in [projects.proj-a.lanes.a]",
                  "the cloud by cloud_check's packages_max or not_packages",
                  "this machine by leaving it out of check_places", f"{COMMAND} --local",
                  f"{COMMAND} --lane NAME", f"{COMMAND} --again"):
        assert words in found.fix


def test_the_ways_on_are_only_those_the_project_and_the_check_have():
    one = choice("here")
    one.go_by(cuts(here=["time"]))
    assert "--lane" not in end(one).fix and "--again" not in end(one).fix
    full = end(one, full=True).fix
    assert "--full --urgent" in full and "--local" not in full
    assert "check_places" not in full
