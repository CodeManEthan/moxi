"""A check in a cloud session that rounds sends itself (`cloud_check.start`): a request's
state by the log and its branch, one send and what each answer makes of it, the turn, the
count of sessions and the wait, an install meanwhile, and asking afresh."""

from __future__ import annotations

import pytest
from test_check_by_ci import made  # noqa: F401 -- fixture
from test_check_in_cloud import ROUND, ask, configure, events, lane_push, result, session_push  # noqa: F401 -- configure is a fixture
from test_queue_join import no_lander_process, repo  # noqa: F401 -- fixtures

from moxi_rounds import cloud_check, cloud_send, log
from moxi_rounds import state as states

CODE, OTHER = "c" * 40, "d" * 40
WAIT_S = 1000.0


# -- a request's state -----------------------------------------------------------------------

def read(state: str, head: str | None = None) -> cloud_check.Read:
    return cloud_check.Read(state, head)


ABSENT = read(cloud_check.PENDING)
OURS = read(cloud_check.PENDING, CODE)
THEIRS = read(cloud_check.PENDING, OTHER)
REFUSED, STARTED, UNCLEAR = cloud_send.REFUSED, cloud_send.STARTED, cloud_send.UNCLEAR
#: A send with no outcome on record.
CUT = None


def on_record(path, request, *outcomes) -> None:
    """Append a send of `request` for each of `outcomes`, `CUT` for one with none."""
    fields = {key: request[key] for key in ("stage", "commit", "merge_base", "branch")}
    fields["push_commit"] = CODE
    for outcome in outcomes:
        log.append(path, cloud_send.SENDING, fields, by="coder")
        if outcome is not CUT:
            log.append(path, cloud_send.SENT, {**fields, "outcome": outcome}, by="coder")


@pytest.mark.parametrize("outcomes, held, state, since", [
    ((), ABSENT, "unsent", None),
    ((), THEIRS, "running", cloud_check.REQUESTED),
    ((), read(cloud_check.RESULT, OTHER), "answered", None),
    ((), read(cloud_check.UNUSABLE, OTHER), "unusable", None),
    ((CUT,), ABSENT, "unsent", None),
    ((CUT,), OURS, "running", cloud_send.SENDING),
    ((CUT,), THEIRS, "running", cloud_check.REQUESTED),
    ((CUT,), read(cloud_check.RESULT, OTHER), "answered", None),
    ((REFUSED,), ABSENT, "unsent", None),
    ((REFUSED,), OURS, "unsent", None),
    ((REFUSED,), THEIRS, "running", cloud_check.REQUESTED),
    ((STARTED,), OURS, "running", cloud_send.SENDING),
    ((STARTED,), ABSENT, "running", cloud_send.SENDING),
    ((STARTED,), THEIRS, "running", cloud_send.SENDING),
    ((STARTED,), read(cloud_check.RESULT, OTHER), "answered", None),
    ((STARTED,), read(cloud_check.UNUSABLE, OTHER), "unusable", None),
    ((UNCLEAR,), OURS, "running", cloud_send.SENDING),
    ((UNCLEAR,), ABSENT, "running", cloud_send.SENDING),
    ((REFUSED, CUT), OURS, "running", cloud_send.SENDING),
    ((REFUSED, CUT), ABSENT, "unsent", None),
    ((CUT, REFUSED), OURS, "unsent", None),
    ((REFUSED, STARTED), OURS, "running", cloud_send.SENDING),
    ((STARTED, REFUSED), OURS, "running", cloud_send.SENDING),
])
def test_a_request_s_state_is_read_from_the_log_and_its_branch(
        made, configure, outcomes, held, state, since):  # noqa: F811 -- fixtures
    path, _tree, _bare = made()
    ask()
    [request] = events(path, cloud_check.REQUESTED)
    on_record(path, request, *outcomes)
    folded = states.fold(log.read_round(path))

    def at(passed_s):
        return cloud_send.standing(folded, "B1", request, held, wait_s=WAIT_S,
                                   passed_s=lambda _event: passed_s)

    now, late = at(WAIT_S - 1), at(WAIT_S)
    assert now.state == state
    assert (None if now.since is None else now.since["type"]) == since
    assert late.state == ("dead" if state == "running" else state)


def test_a_request_with_a_result_on_record_is_done_and_the_newest_request_counts(
        made, configure, repo, tmp_path):  # noqa: F811 -- fixtures
    path, tree, bare = made()
    branch = ask().branch
    lane_push(tree, branch)
    session_push(repo, tmp_path, bare, branch, result(tree, repo, exit=124, packages={}))
    ask()
    [request] = events(path, cloud_check.REQUESTED)
    on_record(path, request, STARTED)
    folded = states.fold(log.read_round(path))

    found = cloud_send.standing(folded, "B1", request, None, wait_s=WAIT_S,
                                passed_s=lambda _event: 0.0)

    assert (found.state, found.ended["type"]) == ("done", cloud_check.UNFINISHED_EVENT)
    assert cloud_send.standing(folded, "B1", None, None, wait_s=WAIT_S,
                               passed_s=lambda _event: 0.0).state == "none"


def test_the_refusals_in_a_row_count_from_the_first_of_them(
        made, configure):  # noqa: F811 -- fixtures
    path, _tree, _bare = made()
    ask()
    [request] = events(path, cloud_check.REQUESTED)
    on_record(path, request, CUT, REFUSED, REFUSED)
    first, _second = events(path, cloud_send.SENT)

    def since():
        return cloud_send.refused_since(states.fold(log.read_round(path)), "B1", request)

    assert since() == first
    on_record(path, request, CUT)
    assert since() is None


def test_a_clock_counts_a_time_ahead_as_now_and_then_the_time_waited(monkeypatch):
    wall, own = [1_000_000.0], [50.0]
    monkeypatch.setattr(cloud_send, "_now", lambda: wall[0])
    monkeypatch.setattr(cloud_send, "_monotonic", lambda: own[0])
    clock = cloud_send.Clock()
    old = {"n": 4, "at": log.stamp(wall[0] - 300)}
    ahead = {"n": 5, "at": log.stamp(wall[0] + 9000)}

    assert (clock.passed_s(old), clock.passed_s(ahead)) == (300.0, 0.0)

    wall[0] += 100_000  # the clock is set forward while the process waits
    own[0] += 60
    assert (clock.passed_s(old), clock.passed_s(ahead)) == (360.0, 60.0)
