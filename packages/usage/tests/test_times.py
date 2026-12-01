"""usage's shown times follow the time settings: the limits reset, the marks and
doctor moments, the requests clock and the day cut, each checked by exact text in a
zone and clock away from the process's own."""

from __future__ import annotations

import datetime as dt

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_usage import cli, doctor, limits, marks, reports

#: 2026-11-08 19:12:30 UTC: the next day, 00:42:30, in Asia/Kolkata.
AT = 1794165150.0
KOLKATA = {"12-hour": "2026-11-09 12:42 AM", "24-hour": "2026-11-09 00:42"}
KOLKATA_SECONDS = {"12-hour": "2026-11-09 12:42:30 AM",
                   "24-hour": "2026-11-09 00:42:30"}


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_a_reset_today_is_the_clock_in_the_setting(clock):
    time_settings("Asia/Kolkata", clock)
    text = limits.format_reset(AT + 3600, AT)
    assert text == ("1:42 AM" if clock == "12-hour" else "01:42")
    assert_no_raw_times(text, clock)


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_a_reset_in_the_coming_week_names_its_day_and_date(clock):
    time_settings("Asia/Kolkata", clock)
    text = limits.format_reset(AT + 3 * 86400, AT)
    assert text == ("Thu Nov 12 12:42 AM" if clock == "12-hour"
                    else "Thu Nov 12 00:42")
    assert_no_raw_times(text, clock)


def test_a_reset_far_off_is_a_date_in_the_setting():
    time_settings("Asia/Kolkata", "12-hour")
    text = limits.format_reset(AT + 40 * 86400, AT)
    assert text == "Dec 19 12:42 AM"
    assert_no_raw_times(text, "12-hour")


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_the_moment_sites_agree_in_the_setting(clock):
    time_settings("Asia/Kolkata", clock)
    assert cli._local(AT) == KOLKATA_SECONDS[clock]
    assert cli._clock(AT) == KOLKATA_SECONDS[clock]
    assert doctor._utc(AT) == KOLKATA[clock]
    assert marks._utc(AT) == KOLKATA[clock]
    assert_no_raw_times(cli._local(AT), clock)


def test_days_are_cut_in_the_setting_zone():
    time_settings("Asia/Kolkata", "24-hour")
    zone = reports.Zone(None)
    assert zone.name == "Asia/Kolkata"
    day = dt.date(2026, 11, 9)
    assert dt.datetime.fromtimestamp(zone.start_of(day),
                                     dt.timezone.utc).isoformat() == (
        "2026-11-08T18:30:00+00:00")


def test_a_day_typed_back_is_read_in_the_setting(capsys):
    time_settings("Asia/Kolkata", "12-hour")
    assert cli.main(["daily", "--since", "Wed", "--no-pass"]) == 2
    assert "names a weekday" in capsys.readouterr().err
