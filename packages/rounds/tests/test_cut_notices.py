"""Who is told of a check that a place cut, in a project that names its check places: the
build's lead once of a green after such a run, and the queue's owner once a day for each
place and cause. comms' teller is a stand-in, and so are the lanes. The notices of a cloud
session's cuts are in `test_check_cloud_moves_on.py`."""

from __future__ import annotations

import json
import subprocess
import time

import pytest
from quiet_kit import is_free
from test_check import PY, ROUND, build, ran, repo  # noqa: F401 -- fixtures
from test_check_choice import NOT_READY, packages
from test_check_driver import build_lock, check
from test_check_places_moves_on import (  # noqa: F401 -- a fixture
    CUTS,
    ENDS_AFTER,
    Ends,
    cut_by,
    ends,
    lost_once,
    nothing_held,
)
from test_finish import verify
from test_landed import FakeComms
from test_lane_check import GONE

from moxi_rounds import (
    cloud_check,
    cut_notices,
    finishing,
    joining,
    leads,
    log,
    telling,
    write,
)
from moxi_rounds.errors import RoundsError

LEAD = "a-lead"
OWNER = "an-owner"


class Teller(FakeComms):
    """`FakeComms` with a queue's owner, `owner`, who is sent what goes to one. At each send
    `at_send` is called, and `raises` is raised in its place."""

    def __init__(self, owner: str = OWNER):
        super().__init__()
        self.owner = owner
        self.raises: Exception | None = None
        self.at_send = lambda: None

    def queue_owner(self) -> str:
        return self.owner

    def tell(self, module_name, name, key, to, text, **options):
        self.at_send()
        if self.raises is not None:
            raise self.raises
        to = [*to, *([self.owner] if options.get("to_queue_owner") else [])]
        assert to and all(to), "comms would send this to nobody"
        return super().tell(module_name, name, key, to, text, **options)


def holds_nothing() -> None:
    project, slug = ROUND.split("/")
    assert nothing_held() and is_free(build_lock()), "a notice was sent with something held"
    assert is_free(write.round_lock(project, slug))


@pytest.fixture
def teller(ends, monkeypatch):  # noqa: F811 -- the fixture's value
    """comms, for a round with a lead, each send made with nothing held."""
    leads.mark(ROUND, LEAD, by="planner")
    found = Teller()
    found.at_send = holds_nothing
    monkeypatch.setattr(telling, "comms_at", lambda: (found, telling.HEADS_UP_INTERFACE))
    return found


def kinds(teller) -> list[tuple]:  # noqa: F811 -- the fixture's value
    """The place and the cause of each notice the owner got."""
    return [key[3:5] for key in teller.told if key[:2] == ("check-cut", "owner")]


# -- the lead ------------------------------------------------------------------------------


@pytest.mark.parametrize("act, cause, words", CUTS)
def test_the_lead_is_told_once_of_a_green_after_a_cut(ends, teller, build, act, cause, words):  # noqa: F811
    ends.set('["first", "here"]', timeout_s=3 if act == "hangs" else 60)
    ends.plays(first=act)
    assert check().passed
    [text] = teller.to(LEAD)
    [cut] = ends.cuts
    assert f"{ROUND} B1" in text and build[1].rev()[:12] in text
    assert "lane first: " + cause in text and words in text and cut["output"] in text
    [call] = teller.calls
    assert call["heads_up"] and call["key"][:4] == ("check-cut", "lead", ROUND, "B1")
    # Read again and again, the same green gives no second one.
    for options in ({"if_due": True}, {"if_due": True}, {}):
        check(**options)
    assert teller.to(LEAD) == [text] and teller.to(OWNER) == []


@pytest.mark.parametrize("cut, green", [({"full": True}, {}), ({}, {"full": True})],
                         ids=["the full check", "the scoped one"])
def test_a_cut_of_either_check_counts_for_a_green_of_the_other(ends, teller, cut, green):  # noqa: F811
    ends.set('["here"]')
    ends.plays(here="75 0")
    with pytest.raises(RoundsError):
        check(**cut)
    assert teller.sent == []
    assert check(**green).passed
    [text] = teller.to(LEAD)
    assert ("the full check on this machine: command" in text) == ("full" in cut)


def test_a_cut_at_a_place_named_by_hand_is_told_once_the_check_passes(ends, teller):  # noqa: F811
    ends.set('["first", "here"]')
    ends.plays(here="75")
    assert not check(local=True).passed and teller.calls == []
    assert check().passed and len(teller.to(LEAD)) == 1


def test_a_red_after_a_cut_is_no_such_notice_and_the_next_tip_has_its_own(ends, teller, build):  # noqa: F811
    ends.set('["first", "here"]')
    ends.plays(first="75", here="1")
    assert check().exit_code == 1 and teller.calls == []
    build[1].commit("work.txt", "more work")
    assert check().passed and teller.calls == []
    build[1].commit("work.txt", "still more")
    ends.plays(first="75")
    assert check().passed
    assert [key[-1] for key in teller.told] == [build[1].rev()]


def test_a_green_before_the_cut_is_no_green_after_one(ends, teller):  # noqa: F811
    ends.set('["here"]')
    assert check().passed
    ends.plays(here="75")
    assert not check(local=True).passed
    check(if_due=True)
    assert teller.calls == []


def test_with_no_lead_on_record_nobody_is_told(ends, monkeypatch):  # noqa: F811
    found = Teller()
    monkeypatch.setattr(telling, "comms_at", lambda: (found, 5))
    ends.set('["first", "here"]')
    ends.plays(first="75")
    assert check().passed and found.calls == []


@pytest.mark.parametrize("reader", ["check", "finish", "join"])
def test_a_green_whose_process_ended_before_its_notice_is_told_by_the_next_reader(
        ends, teller, build, reader):  # noqa: F811 -- fixtures
    ends.set('["first", "here"]', pick=packages("alpha") if reader == "join" else None)
    ends.plays(first="75")
    done = subprocess.run([PY, "-c", ENDS_AFTER, "2"], check=False, capture_output=True,
                          text=True, timeout=120)
    assert done.returncode == 9, done.stderr
    assert len(ran(ends.path)) == 1 and teller.calls == []
    tree = build[1]
    if reader != "check":
        tree.git("config", "user.name", "coder")
        tree.git("config", "user.email", "coder@example.test")
        verify(ends.path, tree.rev())
    tip = tree.rev()
    if reader == "check":
        check(if_due=True)
        check(if_due=True)
    elif reader == "finish":
        assert finishing.finish(ROUND, "B1", by="coder").event is not None
    else:
        assert not joining.join(ROUND, "B1", by="coder").already
        assert joining.join(ROUND, "B1", by="coder").already
    [text] = teller.to(LEAD)
    assert tip[:12] in text and ends.runs == ["first", "here"]


# -- the queue's owner ---------------------------------------------------------------------


def test_the_owner_is_told_once_of_a_lane_that_lost_checks(ends, teller, build, monkeypatch):  # noqa: F811
    ends.set('["first", "here"]')
    lost_once(monkeypatch)
    results: list[int] = []

    def between() -> None:
        holds_nothing()
        results.append(len(ran(ends.path)))

    teller.at_send = between
    assert check().passed
    assert results == [0], "the notice waited for the check's end"
    [text] = teller.to(OWNER)
    assert "lane first" in text and "lost mid-run" in text
    assert "moxi machines check first" in text and teller.to(LEAD) == []
    [call] = teller.calls
    assert call["split"] and call["retry_reserved"] and call["key"][2:5] == (
        "proj-a", "first", "lost")
    build[1].commit("work.txt", "more work")
    with monkeypatch.context() as again:
        lost_once(again)
        assert check().passed
    assert cut_by(ends) == [("first", "lost")] * 2 and teller.to(OWNER) == [text]


def test_a_named_lane_that_lost_the_check_is_told_too(ends, teller):  # noqa: F811
    ends.first.ssh = [PY, "-c", GONE]
    ends.set('["first", "here"]')
    assert not check(lane="first").passed
    assert kinds(teller) == [("first", "lost")]


def test_the_owner_is_told_each_day_of_a_lane_no_machine_is_on_record_for(
        ends, teller, monkeypatch):  # noqa: F811 -- the fixture's value
    ends.set('["gone", "here"]', second="[projects.proj-a.lanes.gone]")
    assert check().passed
    [text] = teller.to(OWNER)
    assert "lane gone" in text and "moxi machines add gone" in text
    assert kinds(teller) == [("gone", "needs-person")]
    check()
    check()
    assert teller.to(OWNER) == [text]
    now_s = time.time()
    monkeypatch.setattr(cut_notices.time, "time", lambda: now_s + 86400)
    check()
    assert len(teller.to(OWNER)) == 2 and len({key[-1] for key in teller.told}) == 2


def test_a_place_with_two_causes_is_told_of_each(ends, teller):  # noqa: F811
    ends.set('["here"]')
    for cause in (cloud_check.LOST, cloud_check.UNUSABLE, cloud_check.LOST):
        log.append(ends.path, cloud_check.UNFINISHED_EVENT, {
            "stage": "B1", "commit": "a" * 40, "merge_base": "b" * 40, "branch": "tried",
            "result_commit": None, "result_exit": None, "place": "first", "cause": cause,
            "why": "nothing came"}, by="coder")
    log.append(ends.path, cloud_check.UNFINISHED_EVENT, {
        "stage": "B1", "commit": "a" * 40, "merge_base": "b" * 40, "branch": "tried",
        "result_commit": None, "result_exit": None, "place": "first",
        "cause": cloud_check.DEAD, "why": "nothing came"}, by="coder",
        at=log.stamp(time.time() - 2 * 86400))
    assert check().passed
    assert kinds(teller) == [("first", "lost"), ("first", "unusable")]


def test_a_place_a_person_need_not_fix_is_told_to_nobody(ends, teller):  # noqa: F811
    """A lane that isn't ready, one the pick rules out and one behind in the order."""
    ends.set('["first", "second", "here"]', first=f"preflight = [{json.dumps(NOT_READY)}]",
             second='not_packages = ["alpha"]', pick=packages("alpha"))
    found = check()
    assert found.passed and found.event["place"] == "here"
    assert [one["place"] for one in found.event["passed_over"]] == ["second", "first"]
    assert teller.calls == []


def test_with_no_owner_named_the_day_is_not_spent(ends, teller, monkeypatch):  # noqa: F811
    ends.set('["first", "here"]')
    lost_once(monkeypatch)
    teller.owner = ""
    assert check().passed and teller.calls == []
    teller.owner = OWNER
    check(if_due=True)
    assert kinds(teller) == [("first", "lost")]


# -- what never changes --------------------------------------------------------------------


@pytest.mark.parametrize("away", ["missing", "raises"])
def test_a_notice_that_cannot_be_sent_changes_nothing(ends, teller, build, monkeypatch, away):  # noqa: F811
    ends.set('["gone", "first", "here"]', second="[projects.proj-a.lanes.gone]")
    ends.plays(first="75")
    if away == "missing":
        monkeypatch.setattr(telling, "comms_at", lambda: (None, 0))
    else:
        teller.raises = OSError("the store is away")
    said: list[str] = []
    assert check(say=said.append).passed
    assert cut_by(ends) == [("first", "command")] and nothing_held()
    # The cut and the end each tried.
    assert sum("the store is away" in one for one in said) == (0 if away == "missing" else 2)
    assert not any("comms" in one for one in said)
    tree = build[1]
    tree.git("config", "user.name", "coder")
    tree.git("config", "user.email", "coder@example.test")
    verify(ends.path, tree.rev())
    assert finishing.finish(ROUND, "B1", by="coder").event is not None


def test_with_no_list_nothing_is_read_and_nobody_told(ends, teller, monkeypatch):  # noqa: F811
    def refuse(*_args, **_options):
        raise AssertionError("a notice was looked for")

    monkeypatch.setattr(telling, "comms_at", refuse)
    monkeypatch.setattr(cut_notices.Notices, "_send", refuse)
    ends.set(None)
    ends.plays(here="75")
    assert check(urgent=True).exit_code == 75
    assert check(urgent=True).passed


def test_the_notice_timer_tries_these_keys_again():
    asked: list[tuple] = []

    class Comms:
        def retry_told(self, module, *, prefix):
            asked.append((module, prefix))

    cut_notices.retry(Comms())
    assert asked == [("rounds", (cut_notices.KEY,))]
