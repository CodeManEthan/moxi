"""moxi_ui.testing.days: one anchored today, and the wait past a midnight close by."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest

from moxi_ui.testing.days import (
    MARGIN_S,
    PAST_MIDNIGHT_S,
    TEST_ROOM_S,
    Days,
    margin_for,
    note_bound,
    wait_out_midnight,
)


SECOND = timedelta(seconds=1)


class Clock:
    """A clock that moves only when it is slept on."""

    def __init__(self, at: datetime):
        self.at = at.timestamp()
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.at += seconds


@pytest.fixture
def unbounded() -> Iterator[None]:
    """The test runs as one with no bound, whatever bound this run gives it."""
    before = note_bound(None)
    yield
    note_bound(before)


def test_the_anchor_is_read_once_and_every_day_comes_from_it(unbounded):
    clock = Clock(datetime(2026, 11, 22, 14, 30))
    days = Days(clock=clock, sleep=clock.sleep)
    assert days.key(2) == "2026-11-20"
    clock.at += 86400  # a day later, the anchor stays where it was read
    assert days.today() == date(2026, 11, 22)
    assert days.noon(2) == datetime(2026, 11, 20, 12, 0)
    assert days.day(30) == date(2026, 10, 23)
    assert clock.slept == []


def test_close_before_midnight_the_anchor_waits_for_the_next_day(unbounded):
    clock = Clock(datetime(2026, 11, 22, 23, 59, 0))
    days = Days(clock=clock, sleep=clock.sleep)
    assert days.today() == date(2026, 11, 23)
    assert clock.slept == [60 + PAST_MIDNIGHT_S]
    assert days.key(1) == "2026-11-22"


def test_further_from_midnight_than_the_margin_it_does_not_wait(unbounded):
    clock = Clock(datetime(2026, 11, 22, 23, 50, 0))
    days = Days(clock=clock, sleep=clock.sleep)
    assert MARGIN_S < 600
    assert days.today() == date(2026, 11, 22) and clock.slept == []


def test_the_margin_leaves_a_bounded_test_room_for_the_wait_and_its_steps():
    assert margin_for(None) == MARGIN_S
    assert margin_for(240) == margin_for(180) == MARGIN_S
    assert margin_for(60) == 60 - PAST_MIDNIGHT_S - TEST_ROOM_S
    assert margin_for(20) == 0
    for bound in (60, 120, 180, 240, 300):
        assert margin_for(bound) + PAST_MIDNIGHT_S + TEST_ROOM_S <= bound


@pytest.mark.timeout(60, method="thread")
def test_under_the_60_s_bound_of_uis_browser_tests_the_wait_and_its_room_fit_within_it():
    margin = margin_for(60)
    assert margin + PAST_MIDNIGHT_S + TEST_ROOM_S <= 60
    clock = Clock(datetime(2026, 11, 22, 23, 59, 0))  # a minute away: past the margin
    assert Days(clock=clock, sleep=clock.sleep).today() == date(2026, 11, 22)
    clock = Clock(datetime(2026, 11, 22, 23, 59, 59) - (margin - 1) * SECOND)
    assert Days(clock=clock, sleep=clock.sleep).today() == date(2026, 11, 23)
    assert clock.slept == [margin + PAST_MIDNIGHT_S]
    assert clock.slept[0] + TEST_ROOM_S <= 60


def test_just_after_midnight_the_new_day_is_taken_at_once():
    clock = Clock(datetime(2026, 11, 23, 0, 0, 5))
    days = Days(clock=clock, sleep=clock.sleep, margin_s=600)
    assert days.today() == date(2026, 11, 23) and clock.slept == []


def test_a_step_waits_out_a_close_midnight_and_leaves_the_anchor_where_it_was(unbounded):
    clock = Clock(datetime(2026, 11, 22, 23, 0, 0))
    days = Days(clock=clock, sleep=clock.sleep)
    assert days.today() == date(2026, 11, 22)
    clock.at = datetime(2026, 11, 22, 23, 59, 30).timestamp()
    after = days.wait_out_midnight()
    assert clock.slept == [30 + PAST_MIDNIGHT_S]
    assert datetime.fromtimestamp(after).date() == date(2026, 11, 23)
    assert days.today() == date(2026, 11, 22)
    assert wait_out_midnight(60, clock=clock, sleep=clock.sleep) == after
    assert len(clock.slept) == 1


def test_the_fixture_gives_one_days_to_the_module(ui_days, request):
    assert isinstance(ui_days, Days)
    assert request.getfixturevalue("ui_days") is ui_days


def test_a_named_zone_anchors_today_there_at_any_hour_of_the_machine():
    from zoneinfo import ZoneInfo

    kolkata = ZoneInfo("Asia/Kolkata")
    clock = Clock(datetime(2026, 11, 22, 20, 0, tzinfo=ZoneInfo("UTC")))  # 01:30 the 23rd there
    days = Days(zone="Asia/Kolkata", clock=clock, sleep=clock.sleep)
    assert days.today() == date(2026, 11, 23) and days.key(1) == "2026-11-22"
    assert days.noon(0) == datetime(2026, 11, 23, 12, 0, tzinfo=kolkata)
    assert days.zone == kolkata and clock.slept == []


def test_the_tests_time_setting_names_the_anchors_zone():
    from moxi_dev.testing import time_settings

    time_settings("Asia/Kolkata", "12-hour")
    clock = Clock(datetime(2026, 11, 22, 20, 0).replace(tzinfo=None))
    days = Days(clock=clock, sleep=clock.sleep)
    assert str(days.zone) == "Asia/Kolkata"
