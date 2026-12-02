"""The core's own shown times follow the time settings, checked by exact text in a zone
and clock opposite the process's own."""

from __future__ import annotations

from types import SimpleNamespace

from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi import _settle, cli
from moxi.doctor import _run

AT = "2026-11-08T19:12:00Z"


def test_a_units_since_and_a_timers_last_run():
    time_settings("Asia/Kolkata", "12-hour")
    state = SimpleNamespace(kind="daemon", state="active", since=1794172350.0, pid=7,
                            detail=None, log=None, enabled=True)
    detail = _run._state_of(SimpleNamespace(kind="daemon", enabled=True), state)[1]
    assert detail == "active since 2026-11-09 2:42 AM, pid 7"
    row = _run._last_row("m", "t", {"at": AT, "result": "ran", "exit": 0}, None)
    assert row.detail == "ran at 2026-11-09 12:42 AM, exit 0"
    assert_no_raw_times(detail + row.detail, "12-hour")


def test_a_schedule_in_the_clock_and_machine_time():
    time_settings("Asia/Kolkata", "24-hour")
    change = SimpleNamespace(entry={"at": ["17:30", "09:00"], "doc": "x"}, name="x")
    assert _settle._describe(change) in ("x, at 09:00, 17:30 machine time",
                                         "x, at 09:00, 17:30")
    time_settings("Asia/Kolkata", "12-hour")
    assert _settle._describe(change).startswith("x, at 9:00 AM, 5:30 PM")


def test_config_show_last_set(capsys):
    time_settings("Asia/Kolkata", "12-hour")
    assert cli.main(["config", "moxi"]) == 0
    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if "last set by test at " in line]
    assert lines
    for line in lines:
        assert_no_raw_times(line, "12-hour")
        assert line.strip().endswith((" AM", " PM"))
