"""How a place ends a build's whole check with no result, in a project that names its check
places: what the log keeps of it, and what each reader of that record makes of it."""

from __future__ import annotations

import pytest
from test_check_counts import MET, ROUND, built, configure  # noqa: F401 -- fixtures
from test_check_in_cloud import ask, events, lane_push, result, session_push
from test_check_in_cloud import configure as by_cloud  # noqa: F401 -- fixture
from test_check_in_cloud import made  # noqa: F401 -- fixture
from test_queue_join import no_lander_process, repo, round_log  # noqa: F401 -- fixtures

from moxi_rounds import board, checking, cloud_check, cloud_send, log, notices, showing, steps

MACHINES = pytest.mark.parametrize("place", ["here", "far"])


def asked(built) -> dict:  # noqa: F811 -- a fixture's value
    """A request for a check in the cloud at the tip of B1."""
    return log.append(built.path, cloud_check.REQUESTED, {
        "stage": "B1", "commit": built.tree.rev(), "merge_base": built.repo.rev("main"),
        "branch": "cloud/b1"}, by="coder")


def cut(built, place: str, cause: str = cloud_check.TIME, **fields) -> dict:  # noqa: F811
    """What a machine's check that gave no result leaves on record at the tip of B1."""
    return log.append(built.path, cloud_check.UNFINISHED_EVENT, {
        "stage": "B1", "commit": built.tree.rev(), "merge_base": built.repo.rev("main"),
        "branch": None, "result_commit": None, "result_exit": None, "place": place,
        "cause": cause, "why": "it ran past its time limit", "output": "check-1.log",
        **fields}, by="coder")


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
