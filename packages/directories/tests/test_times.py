"""Directory backup times follow the shared time settings."""

from __future__ import annotations

import datetime as dt

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_directories import cli, doctor

AT = dt.datetime(2026, 11, 8, 19, 12, 30, tzinfo=dt.timezone.utc).timestamp()


@pytest.mark.parametrize(("clock", "shown"), [
    ("12-hour", "2026-11-09 12:42 AM"),
    ("24-hour", "2026-11-09 00:42"),
])
def test_backup_times_follow_the_time_settings(clock, shown):
    time_settings("Asia/Kolkata", clock)
    assert cli._when(AT) == shown
    assert doctor._when(AT) == shown
    assert_no_raw_times(shown, clock)


def test_an_unknown_backup_time_keeps_its_words():
    assert doctor._when(None) == "an unknown time"
