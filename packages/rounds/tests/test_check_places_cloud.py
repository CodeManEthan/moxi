"""The cloud among the places of a project's `check_places`: what a check does by the
newest cloud request at its tip."""

from __future__ import annotations

import pytest
from test_check_counts import ROUND, built, configure  # noqa: F401 -- fixtures
from test_queue_join import no_lander_process, repo, round_log  # noqa: F401 -- fixtures

from moxi_rounds import check_places, cloud_check, cloud_send, log, settings

CODE = "c" * 40
REFUSED, STARTED, UNCLEAR = cloud_send.REFUSED, cloud_send.STARTED, cloud_send.UNCLEAR
#: What the request's branch holds: nothing, the code a send pushed, a result, or
#: something else; and a remote that gives no answer.
ABSENT = cloud_check.Read(cloud_check.PENDING, None)
PUSHED = cloud_check.Read(cloud_check.PENDING, CODE)
RESULT = cloud_check.Read(cloud_check.RESULT, CODE)
OTHER = cloud_check.Read(cloud_check.UNUSABLE, CODE)
UNREAD = None
WAIT_S = 1000.0


class Asked:
    """The requests of B1 at its tip, their sends and what the newest one says."""

    def __init__(self, one) -> None:
        self.one = one

    def request(self, **fields) -> dict:
        n = 1 + len(cloud_check.requests(self.one.state, "B1"))
        return log.append(self.one.path, cloud_check.REQUESTED, {
            "stage": "B1", "commit": self.one.tree.rev(),
            "merge_base": self.one.repo.rev("main"), "branch": f"cloud/b1-r{n}", **fields},
            by="coder")

    def send(self, request: dict, outcome: str | None) -> None:
        """A send of `request`, with no outcome on record for None."""
        fields = {key: request[key] for key in ("stage", "commit", "merge_base", "branch")}
        fields["push_commit"] = CODE
        log.append(self.one.path, cloud_send.SENDING, fields, by="coder")
        if outcome is not None:
            log.append(self.one.path, cloud_send.SENT, {**fields, "outcome": outcome},
                       by="coder")

    def says(self, held: cloud_check.Read | None = ABSENT, *, passed_s: float = 0.0
             ) -> check_places.CloudStep:
        state, tip = self.one.state, self.one.tree.rev()
        request = cloud_check.asked_at(state, "B1", tip=tip, base=self.one.repo.rev("main"))
        done = request is not None and cloud_check.result_of(state, "B1", request)
        standing = None
        if held is not None or done or request is None:
            standing = cloud_send.standing(state, "B1", request, held, wait_s=WAIT_S,
                                           passed_s=lambda _event: passed_s)
        run = check_places.on_record(state, "B1", name=ROUND, tip=tip,
                                     settings=settings.load())
        return check_places.by_request(state, "B1", request, standing, tip=tip, run=run)


@pytest.fixture
def asked(built, configure):  # noqa: F811 -- fixtures
    configure("cloud")
    return Asked(built)


# -- each state of the newest request ------------------------------------------------------

def test_with_no_request_the_cloud_is_weighed_and_a_new_one_is_made(asked):
    assert asked.says() == check_places.CloudStep(check_places.WEIGHS)


@pytest.mark.parametrize("outcomes, held, act", [
    ((), ABSENT, "weighs"),
    ((REFUSED,), PUSHED, "weighs"),
    ((None,), ABSENT, "weighs"),
    ((None,), PUSHED, "waits"),
    ((STARTED,), PUSHED, "waits"),
    ((UNCLEAR,), ABSENT, "waits"),
    ((STARTED,), RESULT, "records"),
    ((), RESULT, "records"),
    ((STARTED,), OTHER, "records"),
    ((), UNREAD, "weighs"),
    ((REFUSED,), UNREAD, "weighs"),
    ((None,), UNREAD, "waits"),
    ((UNCLEAR,), UNREAD, "waits"),
    ((STARTED,), UNREAD, "waits")])
def test_an_open_request_says_by_its_state_what_the_check_does(asked, outcomes, held, act):
    request = asked.request()
    for one in outcomes:
        asked.send(request, one)
    found = asked.says(held)
    assert (found.act, found.request["n"]) == (act, request["n"])
    assert found.run is None and not found.used_up


def test_the_end_of_a_dead_session_is_recorded_before_anything_is_weighed(asked):
    request = asked.request()
    asked.send(request, STARTED)
    found = asked.says(PUSHED, passed_s=WAIT_S)
    assert (found.act, found.request["n"]) == ("records", request["n"])


@pytest.mark.parametrize("held", [ABSENT, UNREAD])
def test_a_request_asked_for_again_makes_the_cloud_the_only_place(asked, held):
    asked.one.cloud(0)
    request = asked.request(again=True)
    found = asked.says(held)
    assert (found.act, found.request["n"]) == ("cloud-only", request["n"])
    assert found.run is None


def test_a_request_asked_for_again_and_sent_is_waited_for_like_any(asked):
    asked.send(asked.request(again=True), STARTED)
    assert asked.says(PUSHED).act == "waits"
    assert asked.says(UNREAD).act == "waits"


# -- a request that ended ------------------------------------------------------------------

@pytest.mark.parametrize("exit_code", [0, 1])
def test_a_request_with_its_result_ends_the_check_with_it(asked, exit_code):
    asked.send(asked.request(branch="cloud/b1"), STARTED)
    ran = asked.one.cloud(exit_code)
    found = asked.says()
    assert (found.act, found.run["n"]) == ("ends", ran["n"])


def test_a_request_with_its_result_ends_the_check_with_the_newest_run_there(asked):
    asked.request(branch="cloud/b1")
    asked.one.cloud(0)
    later = asked.one.lane(1)
    asked.one.lane(None)
    found = asked.says()
    assert (found.act, found.run["n"]) == ("ends", later["n"])


def test_after_a_session_that_did_not_finish_the_places_are_weighed_as_with_no_request(
        asked):
    asked.one.cut_in_the_cloud()
    assert asked.says() == check_places.CloudStep(check_places.WEIGHS)
    ran = asked.one.lane(0)
    found = asked.says()
    assert (found.act, found.request, found.run["n"]) == ("weighs", None, ran["n"])


def test_a_result_hidden_by_a_pass_that_counts_no_more_leaves_the_cloud_to_weigh(
        asked, configure):  # noqa: F811 -- fixture
    asked.request(branch="cloud/b1")
    asked.one.cloud(1)
    asked.one.here(0)
    assert asked.says().act == "ends"
    configure("cloud", scoped="make other {base}")
    assert asked.says() == check_places.CloudStep(check_places.WEIGHS)


# -- a whole check on record, and the most requests at a tip --------------------------------

@pytest.mark.parametrize("has_request", [False, True])
@pytest.mark.parametrize("where, exit_code", [("lane", 0), ("lane", 1), ("here", 0),
                                              ("here", 1)])
def test_nothing_is_asked_or_sent_where_a_whole_check_is_on_record(
        asked, has_request, where, exit_code):
    if has_request:
        asked.request()
    ran = getattr(asked.one, where)(exit_code)
    found = asked.says()
    assert (found.act, found.run["n"]) == ("weighs", ran["n"])


def test_a_run_that_was_cut_is_no_whole_check_on_record(asked):
    asked.one.lane(None)
    asked.one.here(75)
    assert asked.says() == check_places.CloudStep(check_places.WEIGHS)


def test_a_run_at_another_tip_is_not_on_record_at_this_one(asked):
    asked.one.lane(0)
    asked.one.tree.commit("more.txt", "more")
    assert asked.says().run is None


def test_a_session_that_goes_on_is_waited_for_beside_a_whole_check_on_record(asked):
    asked.send(asked.request(), STARTED)
    asked.one.lane(0)
    assert asked.says(PUSHED).act == "waits"


def test_three_requests_at_a_tip_use_the_cloud_up_but_for_one_not_sent_yet(asked):
    for n in range(cloud_send.REQUESTS_MAX):
        request = asked.request()
        asked.send(request, STARTED)
        log.append(asked.one.path, cloud_check.UNFINISHED_EVENT, {
            **{key: request[key] for key in ("stage", "commit", "merge_base", "branch")},
            "result_commit": None, "result_exit": None, "place": "cloud",
            "cause": cloud_check.DEAD, "why": "no result in 1000 s"}, by="coder")
        found = asked.says()
        assert (found.act, found.used_up) == ("weighs", n + 1 == cloud_send.REQUESTS_MAX)
    request = asked.request(again=True)
    found = asked.says()
    assert (found.act, found.request["n"], found.used_up) == ("cloud-only", request["n"],
                                                               False)


def test_the_requests_of_an_older_merge_base_count_at_the_tip(asked):
    for _n in range(cloud_send.REQUESTS_MAX):
        asked.request(merge_base="b" * 40)
    found = asked.says()
    assert (found.act, found.request, found.used_up) == ("weighs", None, True)
