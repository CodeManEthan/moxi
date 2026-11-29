"""Every time memory shows a person follows the time settings: the zone and the 12- or
24-hour clock, a named zone and the machine's own, checked by exact text in a zone far
from the process's own."""

import time

import pytest
from moxi_dev.testing import assert_no_raw_times, far_zone, time_settings
from moxi_sessions import api as sessions

from moxi_memory import clock, cli, doctor, ingest, links, state

T = sessions.testing
#: 2023-11-14T22:13:20Z.
START = 1_700_000_000.0
#: `START` as each far zone and clock shows it.
SHOWN = {
    ("Asia/Kolkata", "12-hour"): "2023-11-15 3:43 AM",
    ("Asia/Kolkata", "24-hour"): "2023-11-15 03:43",
    ("America/St_Johns", "12-hour"): "2023-11-14 6:43 PM",
    ("America/St_Johns", "24-hour"): "2023-11-14 18:43",
}
CLOCKS = ("12-hour", "24-hour")


def machine_text(at: float, clock_name: str) -> str:
    """`at` in the process's own zone, as `moment` shows it under `clock_name`."""
    t = time.localtime(at)
    if clock_name == "24-hour":
        return f"{t.tm_year:04d}-{t.tm_mon:02d}-{t.tm_mday:02d} {t.tm_hour:02d}:{t.tm_min:02d}"
    hour = t.tm_hour % 12 or 12
    half = "AM" if t.tm_hour < 12 else "PM"
    return f"{t.tm_year:04d}-{t.tm_mon:02d}-{t.tm_mday:02d} {hour}:{t.tm_min:02d} {half}"


@pytest.fixture(params=CLOCKS)
def far(request):
    """The settings at a zone far from the process's own and each clock; gives what
    `START` shows as."""
    zone = far_zone()
    time_settings(zone, request.param)
    return request.param, SHOWN[(zone, request.param)]


def test_show_is_a_full_time_in_the_settings(far):
    clock_name, text = far
    assert clock.show(START) == text
    assert clock.show(None) == "-"
    assert_no_raw_times(clock.show(START), clock_name)


@pytest.mark.parametrize("clock_name", CLOCKS)
def test_show_in_the_machines_zone(clock_name):
    time_settings("machine", clock_name)
    assert clock.show(START) == machine_text(START, clock_name)
    assert_no_raw_times(clock.show(START), clock_name)


def test_a_search_line_and_its_incomplete_line(far, capsys):
    clock_name, text = far
    t = T.ClaudeTranscript(sessions.root("claude"),
                           session_id="0190b000-0000-7000-8000-000000000001", start=START)
    t.user("the lemur question")
    t.write()
    ingest.run("walk", launcher=links.Link(links.NONE), then=lambda args: None)
    assert cli.main(["search", "lemur"], prog="moxi memory") == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert first == f"1. claude  {t.session_id}  {text}  project  user"
    assert_no_raw_times(first, clock_name)
    result = type("Result", (), {"filling": None, "rebuilding": START, "unread": ()})()
    line = cli.incomplete(result)[0]
    assert line == (f"rebuild running since {text}; sessions since then are not in these "
                    "results")
    assert_no_raw_times(line, clock_name)


def test_status_says_a_waiting_request_in_the_settings(far, capsys):
    clock_name, text = far
    ingest.run("walk", launcher=links.Link(links.NONE), then=lambda args: None)
    conn = state.connect()
    try:
        state.ask(conn, "rebuild", START)
    finally:
        conn.close()
    assert cli.main(["status"], prog="moxi memory") == 0
    line = next(line for line in capsys.readouterr().out.splitlines()
                if line.startswith("request waiting:"))
    assert line == f"request waiting: rebuild, asked {text}"
    assert_no_raw_times(line, clock_name)


def test_the_doctor_says_an_unfinished_rebuild_in_the_settings(far, monkeypatch):
    clock_name, text = far
    for name in ("comms", "launcher", "notes"):
        monkeypatch.setattr(links, name, lambda: links.Link(links.NONE, reason="no"))
    monkeypatch.setattr(doctor, "live_subconscious", lambda: [])
    ingest.run("walk", launcher=links.Link(links.NONE), then=lambda args: None)
    conn = state.connect()
    try:
        state.write_unfinished(conn, START)
    finally:
        conn.close()
    row = next(row for row in doctor.rows() if row.name == "index")
    assert f"a rebuild started at {text} did not finish" in row.detail
    assert_no_raw_times(row.detail, clock_name)
