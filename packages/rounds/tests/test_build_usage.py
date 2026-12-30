"""A build's usage in usage: the group a build is saved under, the part names of
building, the guess saved at a commission and a stage commissioned again opening its
group again, with usage missing or failing leaving the round's write as it is."""

from __future__ import annotations

import pytest
from test_commission import opened, repo  # noqa: F401 -- fixtures

from moxi_rounds import build_usage, commissioning, log

ROUND = "proj-a/a-round"
GROUP = "proj-a/a-round:B1"
T0 = "2026-11-04T10:00:00Z"
T1 = "2026-11-04T11:00:00Z"
T2 = "2026-11-04T12:00:00Z"
T3 = "2026-11-04T13:00:00Z"


def commissioned(n: int, at: str, stage: str = "B1", repo_name: str = "proj-a") -> dict:
    return {"type": "build.commissioned", "n": n, "at": at, "stage": stage,
            "repo": repo_name, "branch": "work", "base": "0" * 40, "target": "main"}


def ended(kind: str, n: int, at: str, stage: str = "B1") -> dict:
    return {"type": kind, "n": n, "at": at, "stage": stage}


class FakeUsage:
    """usage's API as far as a guess and a close of a dropped build go, recording each
    call; `fails` names the calls that raise."""

    GROUP_DROPPED = "dropped"
    GROUP_FINISHED = "finished"

    def __init__(self, fails=()):
        self.calls: list[tuple] = []
        self.fails = set(fails)

    def guess_group(self, group, repo, *, opened_at, parts):
        self.calls.append(("guess_group", group, repo, opened_at, tuple(parts)))
        if "guess_group" in self.fails:
            raise ValueError("no guess")

    def group_records(self, group):
        self.calls.append(("group_records", group))
        return ()

    def close_group(self, group, closed_at, *, opened_at, outcome):
        self.calls.append(("close_group", group, closed_at, opened_at, outcome))


@pytest.fixture
def usage():
    """usage's own API in the test's fenced store."""
    found = build_usage.usage_api()
    assert found is not None
    return found


# -- the group and the part names ---------------------------------------------------------

def test_a_builds_group_is_its_rounds_full_name_and_its_stage():
    assert build_usage.group(ROUND, "B3") == "proj-a/a-round:B3"


def test_building_is_a_round_steps_build_and_a_brief_lines_build_and_no_fix():
    assert build_usage.BUILDING == ("builder/build", "build")
    assert not {"builder/fix", "fix"} & set(build_usage.BUILDING)


def test_spans_reads_each_commission_with_its_end_and_a_new_one_after_a_drop():
    history = [commissioned(1, T0), {"type": "build.claimed", "n": 2, "at": T0,
                                     "stage": "B1", "role": "builder"},
               ended("build.dropped", 3, T1), commissioned(4, T2),
               {"type": "round.dropped", "n": 5, "at": T3}]

    first, second = build_usage.spans(history)

    assert (first.n, first.ended, first.closed_at) == (
        1, build_usage.DROPPED, build_usage.epoch(T1))
    assert [one["n"] for one in first.events] == [2, 3]
    assert (second.n, second.ended, second.opened_at) == (
        4, build_usage.DROPPED, build_usage.epoch(T2))
    assert second.events == ()


def test_a_commission_with_no_time_or_repo_is_no_span():
    history = [{**commissioned(1, T0), "at": "not a time"},
               {**commissioned(2, T0), "repo": None}]

    assert build_usage.spans(history) == ()


# -- the guess at a commission ------------------------------------------------------------

def test_a_commission_saves_the_repos_ranges_as_its_guess_with_the_building_names():
    fake = FakeUsage()
    history = [commissioned(1, T0)]

    build_usage.after_write(ROUND, history, history, usage=fake)

    assert fake.calls == [("guess_group", GROUP, "proj-a", build_usage.epoch(T0),
                           ("builder/build", "build"))]


def test_events_that_neither_commission_nor_end_a_build_ask_nothing_of_usage():
    fake = FakeUsage()
    history = [commissioned(1, T0), {"type": "build.claimed", "n": 2, "at": T1,
                                     "stage": "B1", "role": "builder"}]

    build_usage.after_write(ROUND, history[1:], history, usage=fake)

    assert fake.calls == []


def test_a_guess_that_fails_raises_nothing():
    fake = FakeUsage(fails={"guess_group"})
    history = [commissioned(1, T0)]

    build_usage.after_write(ROUND, history, history, usage=fake)

    assert [call[0] for call in fake.calls] == ["guess_group"]


def test_a_stage_commissioned_again_closes_its_dropped_opening_first():
    fake = FakeUsage()
    history = [commissioned(1, T0), ended("build.dropped", 2, T1), commissioned(3, T2)]

    build_usage.after_write(ROUND, history[2:], history, usage=fake)

    assert fake.calls == [
        ("group_records", GROUP),
        ("close_group", GROUP, build_usage.epoch(T1), build_usage.epoch(T0), "dropped"),
        ("guess_group", GROUP, "proj-a", build_usage.epoch(T2),
         ("builder/build", "build"))]


def test_without_usage_nothing_is_asked_and_nothing_fails(monkeypatch):
    monkeypatch.setattr(build_usage.modules, "available", lambda name: name != "usage")
    history = [commissioned(1, T0)]

    assert build_usage.usage_api() is None
    build_usage.after_write(ROUND, history, history)


def test_an_older_usage_is_not_used(monkeypatch):
    asked = []

    class Found:
        ok = False

    def load(name, interface=None):
        asked.append((name, interface))
        return Found()

    monkeypatch.setattr(build_usage.modules, "load", load)

    assert build_usage.usage_api() is None
    assert asked == [("usage", 24)]


# -- in usage's own store ------------------------------------------------------------------

def test_the_guess_is_saved_in_usage_and_a_new_commission_opens_the_group_again(usage):
    history = [commissioned(1, T0)]
    build_usage.after_write(ROUND, history, history)
    history += [ended("build.dropped", 2, T1), commissioned(3, T2)]
    build_usage.after_write(ROUND, history[2:], history)

    first, second = usage.group_records(GROUP)

    assert first.opening.opened_at == build_usage.epoch(T0)
    assert first.opening.closed_at == build_usage.epoch(T1)
    assert first.opening.outcome == usage.GROUP_DROPPED
    assert first.repo == "proj-a" and first.guess is not None
    assert second.opening.opened_at == build_usage.epoch(T2)
    assert second.opening.is_open
    assert second.guess is not None
    assert set(second.guess.parts) == {"builder/build", "build"}
    assert not second.guess.whole.is_known


def test_a_commission_tells_usage_once_its_write_is_done(repo, opened, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(build_usage, "after_write",
                        lambda name, appended, history: told.append(
                            (name, [event["type"] for event in appended],
                             len(history))))
    path = opened()

    commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    [(name, appended, history_size)] = told
    assert name == ROUND
    assert "build.commissioned" in appended
    assert history_size == len(log.read(path))


def test_a_commission_goes_through_when_usage_fails(repo, opened, monkeypatch):  # noqa: F811
    def broken():
        raise RuntimeError("usage is broken")

    monkeypatch.setattr(build_usage, "usage_api", broken)
    path = opened()

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert made.event["type"] == "build.commissioned"
    assert made.event in log.read(path)
