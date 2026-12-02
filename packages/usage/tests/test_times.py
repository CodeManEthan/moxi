"""usage's shown times follow the time settings: the limits reset, the marks and
doctor moments, the requests clock and the day cut, each checked by exact text in a
zone and clock away from the process's own."""

from __future__ import annotations

import datetime as dt

import pytest
from moxi import times
from moxi_dev.testing import assert_no_raw_times, pin_machine_time, time_settings

from moxi_usage import cli, doctor, limits, marks, pagehandlers, reports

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
    assert doctor._moment(AT) == KOLKATA[clock]
    assert marks._moment(AT) == KOLKATA[clock]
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


def _away() -> tuple[str, str, str]:
    """A zone whose date now is not UTC's, its today and UTC's today."""
    import time
    from zoneinfo import ZoneInfo

    now = time.time()
    utc = dt.datetime.fromtimestamp(now, dt.UTC)
    zone = "Pacific/Kiritimati" if utc.hour >= 10 else "Pacific/Pago_Pago"
    there = dt.datetime.fromtimestamp(now, ZoneInfo(zone)).date()
    return zone, there.isoformat(), utc.date().isoformat()


@pytest.fixture
def asked(monkeypatch):
    """The `since` and `until` each report verb hands `reports.report`."""
    seen: dict = {}

    def report(kind, **kw):
        seen.update(since=kw["since"], until=kw["until"], tz=kw["tz"])
        raise reports.ReportError("stop here")

    monkeypatch.setattr(reports, "report", report)
    return seen


def test_today_and_its_neighbours_are_the_setting_zones_days(asked):
    zone, today, _utc = _away()
    time_settings(zone, "24-hour")
    day = dt.date.fromisoformat(today)
    cli.main(["daily", "--since", "yesterday", "--until", "today", "--no-pass"])
    assert (asked["since"], asked["until"]) == ((day - dt.timedelta(days=1)).isoformat(), today)
    cli.main(["daily", "--since", "tomorrow", "--no-pass"])
    assert asked["since"] == (day + dt.timedelta(days=1)).isoformat()
    cli.main(["daily", "--since", f"{times.date(today)}", "--no-pass"])
    assert asked["since"] == today


def test_with_utc_today_is_utcs_day(asked):
    zone, today, utc = _away()
    time_settings(zone, "24-hour")
    cli.main(["daily", "--utc", "--since", "today", "--until", "yesterday", "--no-pass"])
    assert asked["tz"] == "UTC"
    assert asked["since"] == utc != today
    assert asked["until"] == (dt.date.fromisoformat(utc) - dt.timedelta(days=1)).isoformat()


def test_a_compact_day_and_a_time_are_read_as_before(asked):
    time_settings("Asia/Kolkata", "24-hour")
    cli.main(["daily", "--since", "20261105", "--until", "2026-11-06T10:00", "--no-pass"])
    assert (asked["since"], asked["until"]) == ("2026-11-05", "2026-11-06T10:00")


@pytest.mark.parametrize("text, said", [
    ("soon", "'soon' is not a day or a time"),
    ("Wed", "'Wed' names a weekday with no date"),
    ("20261399", "'20261399' is not a day or a time"),
    ("2026-11-05T25:00", "'2026-11-05T25:00' is not a day or a time"),
])
def test_a_refusal_names_every_form_the_bounds_take(capsys, text, said):
    time_settings("Asia/Kolkata", "24-hour")
    assert cli.main(["daily", "--since", text, "--no-pass"]) == 2
    assert capsys.readouterr().err.strip().endswith(f"{said}; give {cli.BOUND_FORMS}")
    assert "20261105" in cli.BOUND_FORMS and "2026-11-05T10:00" in cli.BOUND_FORMS


def test_the_page_servers_today_is_the_setting_zones():
    zone, today, _utc = _away()
    time_settings(zone, "24-hour")
    assert pagehandlers._today().isoformat() == today


def test_the_machine_zone_is_named_in_the_footer(monkeypatch):
    monkeypatch.delenv("TZ", raising=False)
    pin_machine_time(monkeypatch, "Asia/Kolkata")
    zone = reports.Zone(None)
    assert zone.name == "Asia/Kolkata" == times.read().zone_name
    found = reports.Report(kind="daily", rows=[], total={}, tz=zone.name,
                           index={"note": None})
    assert "days in Asia/Kolkata" in cli._footnotes(found, days=True)
