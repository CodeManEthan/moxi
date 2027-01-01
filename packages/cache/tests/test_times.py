"""Shown cache times follow the core's time settings."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_cache import cli, codex, health, pagehandlers

AT = 1_794_146_589.0  # 2026-11-08T14:03:09Z; 19:33:09 in Asia/Kolkata


@pytest.mark.parametrize(
    ("clock", "shown"),
    [("12-hour", "7:33:09 PM"), ("24-hour", "19:33:09")],
)
def test_cli_times_follow_the_shown_zone_and_clock(clock, shown):
    time_settings("Asia/Kolkata", clock)
    assert cli._clock_time(AT, AT) == f"now ({shown})"
    assert health._when(AT, AT) == shown
    # Three days back is another day in Kolkata: the watcher line names its date.
    assert health._when(AT - 3 * 86400, AT) == f"Nov 5 {shown}"
    for text in (cli._clock_time(AT, AT), health._when(AT, AT), health._when(AT - 3 * 86400, AT)):
        assert_no_raw_times(text, clock)


def test_the_lowered_date_uses_the_date_form(monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    # The date leaves its year out only in the year of the clock: hold it in 2026.
    monkeypatch.setattr(time, "time", lambda: AT)
    row = SimpleNamespace(seconds=3600)
    assert codex._measured_key("codex openai/model", row, 1800, "2026-11-08T14:03:09Z") == (
        "codex openai/model (measured on this box, lowered from 1h on Nov 8)"
    )


def test_the_page_day_is_cut_in_the_shown_zone(monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    # 2026-11-08T20:00Z is 2026-11-09 in Kolkata.
    monkeypatch.setattr(pagehandlers.time, "time", lambda: AT + 6 * 3600)
    assert pagehandlers._today() == "2026-11-09"
