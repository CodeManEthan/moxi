"""Shown times follow the core's time settings, in the shown zone and clock."""
from __future__ import annotations

from types import SimpleNamespace

from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_comms import cache, listener, mail_status, pagereads, pagehandlers, teller
from moxi_comms.adapters import claude_shim
from moxi_comms.daemon import Daemon

AT = 1794146589.0  # 2026-11-08T14:03:09Z; 19:33 in Asia/Kolkata


def test_held_and_frame_times_use_the_settings():
    time_settings("Asia/Kolkata", "12-hour")
    assert cache.last_turn_clock(0, now=AT) == "7:33 PM"
    assert claude_shim.sent_at("2026-11-08T14:03:09Z", now=AT) == "7:33 PM"
    line = listener.respawn_line("a@proj", None, stopped_at=AT)
    assert "had stopped at Nov 8 7:33 PM" in line
    for text in (cache.last_turn_clock(0, now=AT), line):
        assert_no_raw_times(text, "12-hour")


def test_lowering_notice_uses_the_clock_setting():
    time_settings("Asia/Kolkata", "12-hour")
    text = Daemon._lowering_text(
        SimpleNamespace(qualified="a@proj"),
        {"at": AT, "cached": 1, "input": 2, "model": "m", "harness": "codex",
         "lifetime": 60, "from": 120, "thread": "t", "gap": 0})
    assert "request at 7:33 PM" in text
    assert_no_raw_times(text, "12-hour")


def test_mail_status_and_teller_use_moment():
    time_settings("Asia/Kolkata", "24-hour")
    assert mail_status.when(AT, AT + 120) == "2026-11-08 19:33, 2m ago"
    assert teller._at_words(AT) == "2026-11-08 19:33:09"
    assert_no_raw_times(mail_status.when(AT, AT), "24-hour")


def test_day_cuts_use_the_shown_zone():
    time_settings("Asia/Kolkata", "12-hour")
    # 2026-11-08T20:00Z is 2026-11-09 in Kolkata.
    assert pagereads.local_day(AT + 6 * 3600) == "2026-11-09"
    assert pagehandlers._today() == pagereads.local_day(__import__("time").time())
    start, end = pagereads.day_bounds(pagereads._today())
    assert end > start
