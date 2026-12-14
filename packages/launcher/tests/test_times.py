"""The launcher's shown times follow the time settings: the log's rows, the exit
log, the past-sessions list, a session's state, a hold's words, the run queue's
lines and a launch's name, each checked by its exact text in a zone and clock away
from the process's own. `--before` reads back what the formatter prints."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from moxi import exit as codes
from moxi_dev.testing import assert_no_raw_times, time_settings

from moxi_launcher import cli, exits, keepwarm, listing, names, queue, queue_store, resume, room
from moxi_launcher import state as state_mod
from moxi_launcher import store, targets
from moxi_launcher.compose import common

#: 2026-11-08 19:12:30 UTC: the next day, 00:42:30, in Asia/Kolkata.
AT = "2026-11-08T19:12:30.000000Z"
#: Each clock's text of `AT` in Asia/Kolkata, to the minute and to the second.
KOLKATA = {"12-hour": ("2026-11-09 12:42 AM", "2026-11-09 12:42:30 AM"),
           "24-hour": ("2026-11-09 00:42", "2026-11-09 00:42:30")}


def stored(rid: str, *, created: str | None = None) -> None:
    conn = store.connect()
    try:
        store.insert(conn, request_id=rid, by="ann", harness="codex", target="headless",
                     cwd="/work", values={"mode": "exec"}, argv=["codex", "exec", "b"],
                     env={common.REQUEST_ENV: rid}, posture="", preset_kind="seat",
                     preset_name="coder", at=created)
        store.set_state(conn, rid, "started")
    finally:
        conn.close()


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_the_log_line_shows_its_time_in_the_setting(clock):
    time_settings("Asia/Kolkata", clock)
    stored("r-1", created=AT)
    conn = store.connect()
    try:
        [row] = store.log(conn)
    finally:
        conn.close()
    line = cli.log_line(row)
    assert line.startswith(f"{KOLKATA[clock][1]}  r-1  codex/headless  started")
    assert_no_raw_times(line, clock)


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_the_table_lines_show_their_times_in_the_setting(clock):
    time_settings("Asia/Kolkata", clock)
    moment = KOLKATA[clock][1]
    hold = SimpleNamespace(opened_at=AT, released_at=None, name="b-work", request_id="r-1")
    assert cli.table_line("holds", hold) == f"{moment}  b-work  launch r-1  open"
    declaration = SimpleNamespace(created_at=AT, declaration_id="d1", name="n1",
                                  kind="seat", new=False, owner="ann", actor="ann",
                                  request_id="r-1")
    assert cli.table_line("declarations", declaration) == (
        f"{moment}  d1  n1 (seat)  owner ann  by ann  used by r-1")
    row = SimpleNamespace(at=AT, verdict="exited", word=None, session_id="s1",
                          request_id="r-1", slot=None, run_id=None, detail=None)
    assert exits.exit_line(row) == f"{moment} exited session s1, launch r-1"
    past = SimpleNamespace(created_at=AT, harness="codex", target="headless", slot=None,
                           request_id="r-1", session_id="s1", live=False, parked=None,
                           resumable=True, why=None)
    assert resume.session_line(past) == (
        f"{KOLKATA[clock][0]} codex in headless, launch r-1, session s1, ended: resumable")
    assert_no_raw_times(cli.table_line("holds", hold), clock)


def test_a_state_shows_its_times_in_the_setting():
    time_settings("Asia/Kolkata", "12-hour")
    run = state_mod.RunLine(run_id="run1", kind="relaunch", mode="self", state="ended",
                            outcome="relaunched", word=None, detail=None,
                            created_at=AT, updated_at=AT)
    entry = state_mod.SessionState(
        session_id="s1", request_id="r-1",
        relaunch=state_mod.RelaunchState(state=None),
        recycle=state_mod.RecycleState(on_expiry="on", at_limit="off", last=run,
                                       told_at=AT),
        keep_warm=state_mod.KeepWarmState(on=True, last=run),
        red=True, word="failed", why="boom", since=AT, run_id="run1")
    head, _, rec, kw = entry.lines()
    moment = KOLKATA["12-hour"][0]
    assert head.endswith(f"red, failed since {moment}: boom")
    assert f"at {moment}" in rec and f"at {moment}" in kw
    assert_no_raw_times(head + rec + kw, "12-hour")


def test_a_hold_keeps_its_words_in_the_setting():
    time_settings("Asia/Kolkata", "24-hour")
    at_s = datetime(2026, 11, 8, 19, 12, 30, tzinfo=timezone.utc).timestamp()
    assert targets._hold_words("seat-x", at_s) == f"seat-x until {KOLKATA['24-hour'][1]}"
    from moxi_launcher import quiet

    assert quiet._shown(at_s) == KOLKATA["24-hour"][1]
    assert room.expected(at_s) == KOLKATA["24-hour"][0]
    assert room.expected("soon") == "soon"


def test_the_run_queues_lines_show_their_times_in_the_setting():
    time_settings("Asia/Kolkata", "12-hour")
    event = queue_store.QueueEvent(id=1, at=AT, job_seq=None, job_id="j1", kind="added",
                                   detail={"text": "queued"})
    line = queue_store.event_line(event)
    assert line == f"{KOLKATA['12-hour'][1]}  j1  added  queued"
    assert_no_raw_times(line, "12-hour")


def test_keepwarm_names_the_open_hold_in_the_setting(monkeypatch):
    time_settings("Asia/Kolkata", "24-hour")
    stored("r-1", created=AT)
    conn = store.connect()
    try:
        row = store.get(conn, "r-1")
        store.open_hold(conn, "r-1", "b-work", at=AT)
    finally:
        conn.close()
    monkeypatch.setattr(keepwarm, "_caller", lambda c, pid, turns, slots_api: row)
    listed = keepwarm.holds(conn=None)
    assert listed.lines == (f"b-work  opened {KOLKATA['24-hour'][0]}",)
    assert_no_raw_times(listed.lines[0], "24-hour")


#: `names.now` before the shared fixture stands a fixed time in its place.
_REAL_NOW = names.now


def test_a_launchs_name_is_cut_in_the_shown_zone(monkeypatch):
    time_settings("Asia/Kolkata", "24-hour")
    monkeypatch.setattr(names, "now", _REAL_NOW)
    now = names.now()
    assert now.utcoffset().total_seconds() == 19800
    text = names.render("<date>-<time>", names.Pieces(), now=now)
    kolkata_today = datetime.now(ZoneInfo("Asia/Kolkata"))
    assert text == f"{kolkata_today:%Y%m%d-%H%M}"
    conn = store.connect()
    try:
        store.insert(conn, request_id="r-9", by="ann", harness="codex", target="headless",
                     cwd="/work/proj-b", values={}, argv=["codex"], env={}, posture="",
                     at=AT)
        row = store.get(conn, "r-9")
    finally:
        conn.close()
    # 19:12 UTC is 00:42 the next day in Kolkata, on the 24-hour clock.
    assert names.shown(row) == "proj-b 00:42"


def test_bound_words_and_the_queue_listing_show_their_times_in_the_setting():
    time_settings("Asia/Kolkata", "12-hour")
    run = {"bound_s": 60, "bound_from": "entry", "ends_by": AT}
    assert queue.bound_words(run) == "wall clock 60 s from its entry, ends by 2026-11-09 12:42:30 AM"


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_queue_show_formats_its_wait_clock_settings(clock):
    time_settings("Asia/Kolkata", clock)
    conn = store.connect()
    try:
        queue_store.add(
            conn, job_id="j1", by="ann", work="build", harness="codex", chain="j1",
            notify=None, cwd="/work", brief="Fix it.",
            settings={"effort": "high", "no_entry_since": AT, "waits_since": AT},
        )
    finally:
        conn.close()

    shown = queue.show("j1")
    moment = KOLKATA[clock][1]
    assert next(line for line in shown.lines if line.startswith("  settings:")) == (
        f"  settings: effort high, no_entry_since {moment}, waits_since {moment}")
    assert shown.data["shown_settings"] == [
        {"name": "effort", "value": "high"},
        {"name": "no_entry_since", "value": moment},
        {"name": "waits_since", "value": moment},
    ]
    assert_no_raw_times("\n".join(shown.lines), clock)


@pytest.mark.parametrize("clock", ["12-hour", "24-hour"])
def test_the_every_machine_log_line_shows_its_time_in_the_setting(clock):
    time_settings("Asia/Kolkata", clock)
    item = {"machine": "box-a", "created_at": AT, "request_id": "r-1", "harness": "codex",
            "target": "headless", "state": "started", "run": "ended", "run_status": 0,
            "cwd": "/w"}
    line = listing.line(item)
    assert line == (f"box-a  {KOLKATA[clock][1]}  r-1  codex/headless  started  "
                    "ended, status 0  /w")
    assert_no_raw_times(line, clock)


@pytest.mark.parametrize("before", ["99999999999999", "9999-12-31T23:59:59-05:00"])
def test_before_out_of_range_is_refused(before, capsys):
    args = SimpleNamespace(limit=None, before=before)
    assert cli._bad_bounds(args, "moxi launcher", "log") == codes.USAGE
    assert "is not a time" in capsys.readouterr().err


def test_before_reads_back_what_the_formatter_prints(capsys):
    time_settings("Asia/Kolkata", "12-hour")
    args = SimpleNamespace(limit=None, before="2026-11-08 7:12 PM")
    assert cli._bad_bounds(args, "moxi launcher", "log") is None
    # 7:12 PM in Kolkata on 2026-11-08 is 13:42:30 UTC that day; the minute is named.
    assert cli._before(args) == datetime(2026, 11, 8, 13, 42, tzinfo=timezone.utc)
    bad = SimpleNamespace(limit=None, before="Wed 19:12")
    assert cli._bad_bounds(bad, "moxi launcher", "log") == codes.USAGE
    assert "is not a time" in capsys.readouterr().err
    stored("r-old", created="2026-10-29T10:00:00.000000Z")
    stored("r-new", created="2026-10-30T10:00:00.000000Z")
    # "Oct 30 12:00 PM" in Kolkata is 06:30 UTC, between the two launches.
    assert cli.main(["log", "--before", "Oct 30 12:00 PM"]) == codes.OK
    out = capsys.readouterr().out
    assert "r-old" in out and "r-new" not in out
