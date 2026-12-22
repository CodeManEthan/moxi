"""Every time memory shows a person follows the time settings: the zone and the 12- or
24-hour clock, a named zone and the machine's own, checked by exact text in a zone far
from the process's own."""

import sys
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from moxi import times
from moxi_dev.testing import assert_no_raw_times, far_zone, time_settings
from moxi_sessions import api as sessions

from moxi_memory import clock, cli, doctor, ingest, links, state
from moxi_memory import search as searching

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: memory's index locks with fcntl, so memory doesn't run there")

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
    ingest.run("walk", launcher=links.Link(links.NONE), then=lambda args: None)
    conn = state.connect()
    try:
        state.write_unfinished(conn, START)
    finally:
        conn.close()
    row = next(row for row in doctor.rows() if row.name == "index")
    assert f"a rebuild started at {text} did not finish" in row.detail
    assert_no_raw_times(row.detail, clock_name)


# -- times typed back -----------------------------------------------------------------

def day_start(zone: str, day: str) -> float:
    """The start of `day` (`YYYY-MM-DD`) in `zone`, as epoch seconds."""
    return datetime.fromisoformat(day).replace(tzinfo=ZoneInfo(zone)).timestamp()


def test_since_reads_back_every_time_memory_and_the_formatter_print(far):
    clock_name, text = far
    minute = START - START % 60
    assert cli.parse_since(text) == minute
    assert cli.parse_since(clock.show(START)) == minute
    assert cli.parse_since(times.moment(START, show_seconds=True)) == START
    for shown in (times.near(START, now=START), times.near(START, now=START, say_today=True),
                  times.clock(START), times.near(START, now=START + 3 * 86400),
                  times.near(START, now=START - 3 * 86400)):
        assert cli.parse_since(shown, now=START) == minute, shown
    assert cli.parse_since(text.lower()) == minute


def test_since_reads_a_day_from_its_start_in_the_setting_zone(far):
    zone = times.read().zone_name
    day = times.day(START)
    for shown in (day, times.date(START, now=START), "today"):
        assert cli.parse_since(shown, now=START) == day_start(zone, day), shown
    naive = datetime.fromisoformat(f"{day}T00:00:00")
    assert cli.parse_since(naive.isoformat()) == day_start(zone, day)
    assert searching.since_seconds(naive) == day_start(zone, day)


def test_since_keeps_its_ages_epoch_seconds_and_zoned_times(far):
    assert cli.parse_since("7d", now=START) == START - 7 * 86400
    assert cli.parse_since("1700000000") == START
    assert cli.parse_since("2023-11-14T22:13:20Z") == START
    assert searching.since_seconds(datetime.fromtimestamp(START, UTC)) == START


def test_since_refuses_a_weekday_with_no_date(far, capsys):
    with pytest.raises(ValueError, match="give the date"):
        cli.parse_since("Wed 23:58", now=START)
    assert cli.main(["search", "x", "--since", "Wed 11:58 PM"], prog="moxi memory") == 2
    assert "give the date" in capsys.readouterr().err


def test_a_search_since_a_time_it_printed(far, capsys):
    clock_name, text = far
    for n, at in enumerate((START - 3600, START + 60), 1):
        t = T.ClaudeTranscript(sessions.root("claude"),
                               session_id=f"0190b000-0000-7000-8000-00000000000{n}", start=at)
        t._count = 1000 * n
        t.user("the lemur question")
        t.write()
    ingest.run("walk", launcher=links.Link(links.NONE), then=lambda args: None)
    assert cli.main(["search", "lemur", "--since", text], prog="moxi memory") == 0
    hits = [line for line in capsys.readouterr().out.splitlines() if line[:1].isdigit()]
    assert [line.split()[2] for line in hits] == ["0190b000-0000-7000-8000-000000000002"]


# -- the day a recall count is cut at -------------------------------------------------

#: The start of `START`'s day in each far zone.
MIDNIGHT = {"Asia/Kolkata": 1_699_986_600.0, "America/St_Johns": 1_699_932_600.0}


def recalls_today(monkeypatch, now: float) -> tuple[str, float]:
    """The chat recall row's text at `now`, and the time it counted recalls from."""
    from moxi_memory import recall_chat
    from moxi_memory.connector import recall

    cut = []
    monkeypatch.setattr(recall, "_settings", lambda env: {"recall.chat.enabled": False})
    monkeypatch.setattr(recall_chat, "started_since", lambda at: cut.append(at) or 2)
    text = recall.status_row({}, now=now)[2]
    return text, cut[0]


@pytest.mark.parametrize("clock_name", CLOCKS)
def test_recalls_today_are_cut_at_midnight_in_the_setting_zone(monkeypatch, clock_name):
    zone = far_zone()
    time_settings(zone, clock_name)
    text, cut = recalls_today(monkeypatch, START)
    assert cut == MIDNIGHT[zone]
    assert text.endswith("; 2 recalls today")
    assert recalls_today(monkeypatch, MIDNIGHT[zone] - 1)[1] == MIDNIGHT[zone] - 86400


def test_recalls_today_in_the_machines_zone(monkeypatch):
    time_settings("machine", "24-hour")
    t = time.localtime(START)
    midnight = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
    assert recalls_today(monkeypatch, START)[1] == midnight
