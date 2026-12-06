"""loadout's shown time follows the time settings: the failed reinstall's line in
`status`, checked by exact text in a zone and clock away from the process's own, and in
the machine's zone; its JSON keeps the record's stamp."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi import times
from moxi_loadout import push, pushscan
from moxi_loadout.install import REINSTALL_FIX, Outcome

#: As the core's doctor record writes it: the next day, 00:42, in Asia/Kolkata.
AT = "2026-11-08T19:12:30Z"


def failed() -> Outcome:
    return Outcome(reinstall_failed={"at": AT, "text": "the reinstall exited 3"})


@pytest.mark.parametrize("clock, at", [("12-hour", "2026-11-09 12:42 AM"),
                                       ("24-hour", "2026-11-09 00:42")])
def test_the_failed_reinstall_line_shows_its_time_in_the_setting(clock, at):
    time_settings("Asia/Kolkata", clock)
    line = failed().text()[0]
    assert line == f"The last automatic reinstall failed ({at}): run {REINSTALL_FIX}"
    assert_no_raw_times(line, clock)
    assert failed().as_json()["reinstall_failed"]["at"] == AT


def test_the_machines_zone_is_followed_when_the_setting_is_machine():
    time_settings("machine", "24-hour")
    shown = dt.datetime.fromisoformat(AT).astimezone(ZoneInfo(times.read().zone_name))
    assert failed().text()[0].startswith(
        f"The last automatic reinstall failed ({shown:%Y-%m-%d %H:%M}): ")


def test_a_record_with_no_time_keeps_its_words():
    time_settings("Asia/Kolkata", "12-hour")
    outcome = Outcome(reinstall_failed={"at": "an unknown time", "text": ""})
    assert outcome.text()[0].startswith("The last automatic reinstall failed (an unknown "
                                        "time): ")


@pytest.mark.parametrize(("clock", "shown"), [
    ("12-hour", "2026-11-09 12:42 AM"),
    ("24-hour", "2026-11-09 00:42"),
])
def test_the_last_push_time_follows_the_time_settings(clock, shown):
    time_settings("Asia/Kolkata", clock)
    epoch = dt.datetime.fromisoformat(AT).timestamp()
    assert push._when(epoch) == shown
    assert_no_raw_times(shown, clock)


def test_an_allowlist_example_uses_the_day_in_the_time_setting():
    time_settings("Asia/Kolkata", "24-hour")
    epoch = dt.datetime.fromisoformat(AT).timestamp()
    hit = pushscan.Hit("0123456789abcdef", "one", 2, "sample", "sha256:1234")
    result = push.Result("refused", hits=(hit,), allow_file="allow", at=epoch)
    assert result.advice()[-1].split("\t")[3] == "2026-11-09"
