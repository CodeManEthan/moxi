"""slots' shown times follow the time settings: `list`'s and `show`'s last launch, hold,
end and creation, and a hold's `until` in refusals, each checked by exact text in a zone
and clock away from the process's own, and in the machine's zone."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi import times
from moxi_slots import cli
from moxi_slots.model import Hold, RunEnd
from moxi_slots.slots import until_words

#: 2026-11-08 19:12:30 UTC: the next day, 00:42:30, in Asia/Kolkata.
AT_S = 1794165150.0
KOLKATA = {"12-hour": ("2026-11-09 12:42 AM", "2026-11-09 12:42:30 AM"),
           "24-hour": ("2026-11-09 00:42", "2026-11-09 00:42:30")}


def machine_text(at_s: float, clock: str, *, show_seconds: bool = False) -> str:
    """`at_s` as `moment` shows it in the machine's zone, built here from the zone
    `moxi.times` reads, not by it."""
    shown = dt.datetime.fromtimestamp(at_s, ZoneInfo(times.read().zone_name))
    seconds = f":{shown.second:02d}" if show_seconds else ""
    if clock == "24-hour":
        return f"{shown:%Y-%m-%d %H:%M}{seconds}"
    half = "AM" if shown.hour < 12 else "PM"
    return f"{shown:%Y-%m-%d} {shown.hour % 12 or 12}:{shown.minute:02d}{seconds} {half}"


def slot(**changes):
    fields = dict(number=3, name="atlas", state="free", crashed=False, attached=0,
                  hold=Hold("builder-1", AT_S), label=None,
                  last=SimpleNamespace(label="kestrel", at=AT_S))
    return SimpleNamespace(**(fields | changes))


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_a_list_row_shows_its_hold_and_last_launch_in_the_setting(clock):
    time_settings("Asia/Kolkata", clock)
    at = KOLKATA[clock][0]
    row = cli._row_text(slot())
    assert row[4] == f"builder-1 until {at}"
    assert row[6] == f"kestrel at {at}"
    assert_no_raw_times(" ".join(row), clock)


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_shows_end_and_a_missing_time_in_the_setting(clock):
    time_settings("Asia/Kolkata", clock)
    at = KOLKATA[clock][0]
    assert cli._ended_text(RunEnd(AT_S, 0, None)) == f"status 0 at {at}"
    assert cli._ended_text(RunEnd(AT_S, None, None, settled="gone")) == (
        f"settled (gone) at {at}")
    assert cli._when(None) == "-"
    assert cli._until_text(Hold("builder-1", None)) == "until released by hand"


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_a_holds_until_in_a_refusal_is_to_the_second_in_the_setting(clock):
    time_settings("Asia/Kolkata", clock)
    words = until_words(Hold("builder-1", AT_S))
    assert words == f"until {KOLKATA[clock][1]}"
    assert_no_raw_times(words, clock)


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_the_machines_zone_is_followed_when_the_setting_is_machine(clock):
    time_settings("machine", clock)
    assert cli._row_text(slot())[6] == f"kestrel at {machine_text(AT_S, clock)}"
    assert until_words(Hold("builder-1", AT_S)) == (
        f"until {machine_text(AT_S, clock, show_seconds=True)}")
