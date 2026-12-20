"""Every time sessions shows a person follows the core's time settings, in a zone and
clock other than the process's own: `list`'s rows, `read`'s rows and its `around` line,
the day groups, and the times `--since`, `--around` and the connector's `since` take back.
"""

from __future__ import annotations

import calendar
import os
import time

import pytest
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_sessions import lists
from moxi_sessions.connector import tools

from test_cli import claude_session, listed, run, sid  # noqa: F401
from test_sessions_read import claude, env, questions  # noqa: F401

#: 2026-11-08 14:03:22 UTC: 19:33:22 in Asia/Kolkata.
AT = calendar.timegm((2026, 11, 8, 14, 3, 22))
SHOWN = {"12-hour": "2026-11-08 7:33:22 PM", "24-hour": "2026-11-08 19:33:22"}
#: `claude`'s turn 3 asks at START + 12: 2026-10-30 15:30:12 in Asia/Kolkata.
TURN_3 = {"12-hour": "2026-10-30 3:30:12 PM", "24-hour": "2026-10-30 15:30:12"}
#: A session `claude_session` writes starts at START: 15:30:00 in Asia/Kolkata.
STARTED = {"12-hour": "2026-10-30 3:30:00 PM", "24-hour": "2026-10-30 15:30:00"}
CLOCKS = ["12-hour", "24-hour"]


@pytest.fixture
def shown():
    """The settings at Asia/Kolkata in the clock asked, and the process's own zone at
    America/St_Johns where it can be set, so a time formatted through the C library's
    zone reads nine hours off. The process's zone comes back after."""
    before = os.environ.get("TZ")

    def set_clock(clock: str) -> str:
        time_settings("Asia/Kolkata", clock)
        if hasattr(time, "tzset"):
            os.environ["TZ"] = "America/St_Johns"
            time.tzset()
        return clock

    yield set_clock
    if hasattr(time, "tzset"):
        if before is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = before
        time.tzset()


@pytest.mark.parametrize("clock", CLOCKS)
def test_list_rows_show_start_and_change_in_the_settings(listed, capsys, shown, clock):
    shown(clock)
    claude_session(listed, 1, AT)
    code, out, _ = run(capsys, "list")
    assert code == 0
    started, changed = out.splitlines()[0].split("  ")[:2]
    assert changed == SHOWN[clock]
    assert started == STARTED[clock]
    assert_no_raw_times(out, clock)


@pytest.mark.parametrize("clock", CLOCKS)
def test_list_since_takes_its_printed_time_back(listed, capsys, shown, clock):
    shown(clock)
    claude_session(listed, 1, AT)
    claude_session(listed, 2, AT - 60)

    def ids(*argv) -> list[str]:
        return [line.split("  ")[-1] for line in run(capsys, "list", *argv)[1].splitlines()]

    assert ids("--since", SHOWN[clock]) == [sid(1)]
    assert ids("--since", SHOWN[clock].lower()) == [sid(1)]


def test_list_since_refuses_a_weekday_with_no_date(listed, capsys, shown):
    shown("12-hour")
    code, out, err = run(capsys, "list", "--since", "Sun 7:33 PM")
    assert (code, out) == (2, "") and "give the date" in err


@pytest.mark.parametrize("clock", CLOCKS)
def test_read_rows_and_around_line_follow_the_settings(env, capsys, shown, clock):
    shown(clock)
    t = claude(env)
    code, out, _ = run(capsys, "read", t.session_id, "--around", TURN_3[clock],
                       "--turns", "1")
    assert code == 0
    assert questions(out) == ["question 3"]
    assert f"up to 1 turn around {TURN_3[clock]}" in out
    assert any(line.startswith(f"{TURN_3[clock]}  User") for line in out.splitlines())
    assert_no_raw_times(out, clock)


def test_days_are_cut_in_the_settings_zone(shown):
    shown("24-hour")
    late = calendar.timegm((2026, 11, 8, 20, 0, 0))     # 01:30 on the 9th in Kolkata
    assert lists.shown_day(late) == "2026-11-09"
    assert lists.shown_day(late - 2 * 3600) == "2026-11-08"


@pytest.mark.parametrize("clock", CLOCKS)
def test_the_connector_since_takes_a_shown_time_back(shown, clock):
    shown(clock)
    assert tools.parse_since(SHOWN[clock]) == AT
    assert tools.parse_since(SHOWN[clock][:-6] + SHOWN[clock][-3:]
                             if clock == "12-hour" else SHOWN[clock][:-3]) == AT - 22
    assert tools.parse_since("2026-11-08T14:03:22Z") == AT
    with pytest.raises(ValueError):
        tools.parse_since("Sun 7:33 PM")

