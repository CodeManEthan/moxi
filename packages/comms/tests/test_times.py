"""Shown times follow the core's time settings, in the shown zone and clock."""
from __future__ import annotations

import datetime as dt
import time
from types import SimpleNamespace

from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_comms import cache, cli, listener, mail_status, pagereads, pagehandlers, teller
from moxi_comms.adapters import claude_shim, opencode_record, opencode_roster
from moxi_comms.daemon import Daemon

AT = 1794146589.0  # 2026-11-08T14:03:09Z; 19:33 in Asia/Kolkata


def test_held_and_frame_times_use_the_settings(monkeypatch):
    time_settings("Asia/Kolkata", "12-hour")
    # A day leaves its year out only in the year of the clock: hold it a month on.
    monkeypatch.setattr(time, "time", lambda: AT + 30 * 86400)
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
    assert pagehandlers._today() == pagereads.local_day(time.time())
    assert pagereads.day_bounds(dt.date(2026, 11, 9)) == (
        "2026-11-08T18:30:00Z", "2026-11-09T18:30:00Z")


def test_history_helpers_use_the_settings(monkeypatch, tmp_path):
    time_settings("Asia/Kolkata", "12-hour")
    monkeypatch.setattr(time, "time", lambda: AT + 30 * 86400)
    monkeypatch.setattr(opencode_roster, "session_path", lambda qualified: tmp_path / qualified)
    monkeypatch.setattr(opencode_roster, "load", lambda env=None: SimpleNamespace(agents={}))
    monkeypatch.setattr(opencode_record, "status_lines",
                        lambda path: [{"at": AT, "text": "ready"}])
    assert cli._wrapper_status("a@proj", {})[-1] == "  Nov 8 7:33:09 PM  ready"
    cursor = cli._render_cursor({"cursor": "123", "updated_at": AT,
                                 "reason": None})
    assert "123, moved 2026-11-08 7:33 PM" in cursor
