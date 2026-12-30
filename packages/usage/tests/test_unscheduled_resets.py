"""Unscheduled resets: the rule, its record, the limits views and the notice kind."""

import datetime
import json

import moxi.store
import pytest

from moxi.config import ConfigError, check_text
from moxi_dev.testing import time_settings
from moxi_usage import accounts, cli, limits, notices, pagehandlers, readings, settings
from moxi_usage.readings import Reading

from conftest import write_config
from test_notices import Teller
from test_signin import ADA, OTHER, core_accounts, fake_homes, said

HOUR = 3600.0
DAY = 86_400.0
WEEK = 10_080


def utc(text):
    return datetime.datetime.fromisoformat(text).replace(
        tzinfo=datetime.timezone.utc).timestamp()


def codex(used, observed, reset, *, account="codex-main", minutes=WEEK, source="rollout"):
    return Reading("codex", "codex", minutes, "secondary", used, reset, observed, source,
                   "s1", usage_account_id=account)


def claude(used, observed, reset, *, account="main", minutes=WEEK, session="s"):
    return Reading("claude", "plan", minutes, None, used, reset, observed, "session-usage",
                   session_id=session, usage_account_id=account)


def put(*found, now):
    conn = readings.open_store()
    try:
        return readings.store(conn, found, now=now, days=8)
    finally:
        conn.close()


def resets():
    conn = readings.open_store()
    try:
        return readings.unscheduled_resets(conn, since=0)
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def seams(monkeypatch):
    monkeypatch.setattr(limits, "_turns_available", lambda _settings: True)
    monkeypatch.setattr(notices, "_comms", lambda: None)


# --- the rule ------------------------------------------------------------------------

def test_codexs_weekly_reset_of_2026_12_19_is_recorded_once():
    before = codex(88, utc("2026-12-19T21:51:00"), utc("2026-12-23T00:52:00"))
    after = codex(0, utc("2026-12-19T22:01:00"), utc("2026-12-26T22:01:00"))
    put(before, now=after.observed_at)
    put(after, now=after.observed_at)
    put(after, now=after.observed_at + 60)          # stored once: no second record
    assert resets() == [readings.UnscheduledReset(
        "codex-main", "codex", "codex", WEEK, before.observed_at, 88.0, after.observed_at,
        0.0, before.resets_at)]


def test_codexs_weekly_reset_of_2026_12_15_after_a_long_gap_is_recorded():
    before = codex(97, utc("2026-12-14T07:15:00"), utc("2026-12-18T09:40:00"))
    after = codex(0, utc("2026-12-15T13:15:00"), utc("2026-12-22T13:15:00"))
    put(after, before, now=after.observed_at)        # one batch, out of order
    (found,) = resets()
    assert (found.before_percent, found.used_percent, found.observed_at) == (
        97.0, 0.0, after.observed_at)


def codex_reset_of_2026_12_29():
    """The weekly reset of 2026-12-29 7:48 PM as it came in: the 0% answer stored from two
    sources milliseconds apart, a stale reading of the old percent and reset time some
    seconds later, and the next 0% readings, one with a reset time a few seconds on."""
    old = utc("2027-01-02T03:10:00")
    new = utc("2027-01-05T19:48:00")
    seen = utc("2026-12-29T19:48:00")
    return old, [
        codex(91, seen - 600, old),
        codex(0, seen, new),
        codex(0, seen + 0.003, new, source="app-server"),
        codex(0, seen + 0.016, new, source="app-server"),
        codex(91, seen + 25, old, source="app-server"),
        codex(0, seen + 26, new),
        codex(0, seen + 26.01, new, source="app-server"),
        codex(91, seen + 50, old + 4, source="app-server"),
        codex(0, seen + 51, new),
    ]


def test_one_early_reset_stored_from_two_sources_and_read_stale_again_is_recorded_once():
    old, found = codex_reset_of_2026_12_29()
    put(*found[:4], now=found[3].observed_at)
    for reading in found[4:]:                         # each as its own write
        put(reading, now=reading.observed_at)
    assert [(r.observed_at, r.before_percent, r.scheduled_reset_at) for r in resets()] == [
        (found[1].observed_at, 91.0, old)]


def test_a_later_early_reset_of_the_window_is_recorded_again():
    old, found = codex_reset_of_2026_12_29()
    put(*found, now=found[-1].observed_at)
    later = utc("2027-01-04T12:00:00")
    put(codex(40, later, found[1].resets_at), codex(0, later + HOUR, later + 8 * DAY),
        codex(30, later, later + DAY, account="codex-other"),
        codex(0, later + HOUR, later + 8 * DAY, account="codex-other"), now=later + HOUR)
    assert [(r.usage_account_id, r.scheduled_reset_at) for r in resets()] == [
        ("codex-main", old), ("codex-main", found[1].resets_at), ("codex-other", later + DAY)]


def test_claudes_99_to_0_with_one_reset_time_is_recorded():
    reset = utc("2026-12-20T18:00:00")
    put(claude(99, reset - 2 * DAY, reset), claude(0, reset - DAY, reset), now=reset - DAY)
    assert [(r.before_percent, r.used_percent, r.scheduled_reset_at) for r in resets()] == [
        (99.0, 0.0, reset)]


@pytest.mark.parametrize(("first", "second"), [
    ((0, 0, 7 * DAY), (0, 60, 7 * DAY + 60)),        # an unused window's moving reset
    ((4.9, 0, 7 * DAY), (0, HOUR, 7 * DAY)),         # below the 5% floor
    ((60, 0, HOUR), (0, HOUR, 8 * DAY)),             # the scheduled reset, at its time
    ((60, 0, HOUR), (0, 2 * HOUR, 8 * DAY)),         # the scheduled reset, after it
    ((98, 0, 7 * DAY), (53, HOUR, 7 * DAY)),         # a drop that is not near zero
    ((98, 0, 7 * DAY), (1.01, HOUR, 7 * DAY)),
    ((98, 0, None), (0, HOUR, 7 * DAY)),             # an earlier reading with no reset
    ((None, 0, 7 * DAY), (0, HOUR, 7 * DAY)),        # an earlier reading with no percent
    ((98, 0, 7 * DAY), (None, HOUR, 7 * DAY)),       # a later reading with no percent
], ids=["drift", "floor", "at-reset", "after-reset", "to-53", "above-1", "no-reset",
        "no-before-percent", "no-after-percent"])
def test_what_is_not_an_unscheduled_reset_records_nothing(first, second):
    base = utc("2026-12-18T00:00:00")
    found = [codex(used, base + at, None if reset is None else base + reset)
             for used, at, reset in (first, second)]
    put(*found, now=base + 2 * HOUR)
    assert resets() == []


def test_one_percent_is_near_zero_and_five_is_the_floor():
    base = utc("2026-12-18T00:00:00")
    put(codex(5, base, base + 7 * DAY), codex(1, base + HOUR, base + 7 * DAY),
        now=base + HOUR)
    assert len(resets()) == 1


def test_an_unattributed_reading_and_another_account_record_nothing():
    base = utc("2026-12-18T00:00:00")
    put(codex(90, base, base + 7 * DAY), codex(0, base + HOUR, base + 7 * DAY, account=None),
        codex(0, base + 2 * HOUR, base + 7 * DAY, account="codex-other"),
        codex(0, base + 3 * HOUR, base + 7 * DAY, minutes=300), now=base + 3 * HOUR)
    assert resets() == []


def test_add_claude_records_through_the_same_insert(tmp_path):
    core_accounts(tmp_path)
    main = accounts.by_id("main")
    reset = utc("2026-12-20T18:00:00")
    for used, at in ((99, reset - 2 * DAY), (0, reset - DAY)):
        readings.add_claude([{"kind": "seven_day", "percentUsed": used,
                              "resetsAt": reset}],
                            observed_at=at, session_id="s", now=at,
                            source_root=main.source_root)
    assert [(r.usage_account_id, r.before_percent) for r in resets()] == [("main", 99.0)]


def test_stored_readings_are_not_replayed_and_a_step_eight_store_opens_at_nine():
    base = utc("2026-12-18T00:00:00")
    conn = moxi.store.connect(readings.path())
    try:
        moxi.store.migrate(conn, readings.STEPS[:8])
        for used, at in ((90, base), (0, base + HOUR)):
            conn.execute(
                "INSERT INTO readings (harness, limit_id, window_minutes, used_percent, "
                "resets_at, observed_at, source, usage_account_id) VALUES "
                "('codex', 'codex', ?, ?, ?, ?, 'rollout', 'codex-main')",
                (WEEK, used, base + 7 * DAY, at))
        conn.execute("INSERT INTO signin_spans (usage_account_id, harness, started_at) "
                     "VALUES ('main', 'claude', ?)", (base,))
        conn.commit()
        rows_before = conn.execute("SELECT * FROM readings ORDER BY id").fetchall()
    finally:
        conn.close()
    assert readings.stored_unscheduled_resets(since=0) == []
    assert readings.stored_spans() == {"main": [(base, None)]}
    put(codex(2, base + 2 * HOUR, base + 7 * DAY), now=base + 2 * HOUR)
    conn = readings.open_store()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 12 == len(readings.STEPS)
        assert conn.execute("SELECT * FROM readings ORDER BY id").fetchall()[:2] == rows_before
    finally:
        conn.close()
    assert resets() == []


def test_the_direct_answer_table_migrates_a_version_nine_store_without_replaying_it():
    base = utc("2026-12-18T00:00:00")
    conn = moxi.store.connect(readings.path())
    try:
        moxi.store.migrate(conn, readings.STEPS[:9])
        readings.store(conn, [codex(90, base, base + DAY),
                              codex(0, base + HOUR, base + DAY)],
                       now=base + HOUR, days=8)
        before_readings = conn.execute("SELECT * FROM readings ORDER BY id").fetchall()
        before_resets = conn.execute("SELECT * FROM unscheduled_resets").fetchall()
    finally:
        conn.close()

    conn = readings.open_store()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 12
        assert conn.execute("SELECT * FROM readings ORDER BY id").fetchall() == before_readings
        assert conn.execute("SELECT * FROM unscheduled_resets").fetchall() == before_resets
        assert conn.execute("SELECT * FROM claude_answers").fetchall() == []
        with pytest.raises(moxi.store.StoreTooNew):
            moxi.store.migrate(conn, readings.STEPS[:9])
    finally:
        conn.close()


def test_resets_are_pruned_with_the_readings():
    base = utc("2026-12-01T00:00:00")
    put(codex(90, base, base + 7 * DAY), codex(0, base + HOUR, base + 7 * DAY), now=base)
    assert len(resets()) == 1
    readings.prune(now=base + 8 * DAY + 2 * HOUR)
    assert resets() == []


# --- a reading filed under the wrong account ------------------------------------------

def test_a_reset_the_next_sign_in_read_shows_to_be_another_accounts_is_removed_and_told_to_nobody(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    configured(ROW.replace('harness = "codex"', 'harness = "claude"'))
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    now = utc("2026-12-18T00:00:00")
    notices.run(now=now)                              # the first read and the first check
    reset = now + 5 * DAY
    put(claude(95, now + 10, reset), now=now + 10)
    answers["main"] = said(OTHER)                     # the folder now holds another account
    put(claude(0, now + 20, reset), now=now + 20)
    assert len(resets()) == 1
    notices.run(now=now + 30)                         # within the hour: read at once
    assert resets() == [] and teller.calls == []
    assert notices.read_record()["firings"] == []


# --- the notice kind ------------------------------------------------------------------

ROW = '''
[[notice]]
harness = "codex"
window = "7d"
kind = "unscheduled-reset"
to = ["operator"]
'''


def configured(body):
    write_config("[notices]\nenabled = true\n" + body)


def test_the_row_takes_an_account_and_no_percent_and_has_its_own_words():
    found = check_text("usage", settings.schema(), ROW + 'usage_account = "codex-main"\n')
    (row,) = settings.notices(found)
    assert (row.kind, row.usage_account, row.percent) == (
        "unscheduled-reset", "codex-main", None)
    assert row.text == settings.UNSCHEDULED_RESET_TEXT
    for placeholder in ("{account}", "{window}", "{percent}", "{seen}"):
        assert placeholder in row.text
    two = check_text("usage", settings.schema(), ROW + ROW.replace(
        'to = ["operator"]', 'to = ["operator"]\nusage_account = "codex-main"'))
    assert len(settings.notices(two)) == 2


@pytest.mark.parametrize(("text", "said_word"), [
    (ROW + "percent = 5\n", "percent"),
    (ROW + ROW, "repeats"),
    (ROW.replace("unscheduled-reset", "mark") + "percent = 5\nusage_account = \"a\"\n",
     "usage_account"),
    (ROW + 'usage_account = ""\n', "usage_account"),
])
def test_config_check_refuses_a_bad_row(text, said_word):
    with pytest.raises(ConfigError) as caught:
        settings.notices(check_text("usage", settings.schema(), text))
    assert said_word in str(caught.value)


def two_resets(base):
    put(codex(90, base + HOUR, base + 7 * DAY), codex(0, base + 2 * HOUR, base + 9 * DAY),
        codex(80, base + 3 * HOUR, base + 3 * DAY, account="codex-other"),
        codex(0, base + 4 * HOUR, base + 10 * DAY, account="codex-other"),
        now=base + 4 * HOUR)


def test_each_recorded_reset_fires_once_to_the_rows_recipients(monkeypatch):
    configured(ROW)
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    base = utc("2026-12-18T00:00:00")
    notices.run(now=base)                             # the first check fires nothing
    two_resets(base)
    notices.run(now=base + 5 * HOUR)
    notices.run(now=base + 6 * HOUR)
    assert [call["to"] for _, _, call in teller.calls] == [("operator",), ("operator",)]
    firings = notices.read_record()["firings"]
    assert [firing["account"] for firing in firings] == ["codex-main", "codex-other"]
    assert firings[0]["key"] == ["codex", "7d", "unscheduled-reset", "codex-main",
                                 limits.iso(base + 2 * HOUR)]
    assert "weekly window reset early" in firings[0]["text"]
    assert "from 90% used" in firings[0]["text"]


def test_one_early_reset_read_from_two_sources_and_stale_again_is_told_once(monkeypatch):
    configured(ROW)
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    _old, found = codex_reset_of_2026_12_29()
    put(found[0], now=found[0].observed_at)
    notices.run(now=found[0].observed_at)
    for reading in found[1:]:
        put(reading, now=reading.observed_at)
        notices.run(now=reading.observed_at)
    assert len(teller.calls) == 1
    assert [firing["key"][-1] for firing in notices.read_record()["firings"]] == [
        limits.iso(found[1].observed_at)]


def test_a_row_with_an_account_tells_only_that_accounts_resets(monkeypatch):
    configured(ROW + 'usage_account = "codex-other"\n')
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    base = utc("2026-12-18T00:00:00")
    notices.run(now=base)
    two_resets(base)
    notices.run(now=base + 5 * HOUR)
    assert [firing["account"] for firing in notices.read_record()["firings"]] == [
        "codex-other"]


def test_a_reset_seen_before_the_rows_first_check_is_not_told(monkeypatch):
    configured(ROW)
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    base = utc("2026-12-18T00:00:00")
    two_resets(base)
    notices.run(now=base + 5 * HOUR)
    notices.run(now=base + 6 * HOUR)
    assert teller.calls == []


@pytest.mark.parametrize("body", ["", ROW.replace("unscheduled-reset", "reset")],
                         ids=["no-row", "reset-row"])
def test_with_no_row_of_the_kind_nobody_is_told(monkeypatch, body):
    configured(body)
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    base = utc("2026-12-18T00:00:00")
    notices.run(now=base)
    two_resets(base)
    notices.run(now=base + 5 * HOUR)
    assert teller.calls == []
    assert all(firing["kind"] != "unscheduled-reset"
               for firing in notices.read_record()["firings"])


def test_a_reset_is_told_once_though_the_readings_outlive_the_notice_record(monkeypatch):
    write_config("[limits]\nhistory_days = 30\n[notices]\nenabled = true\n" + ROW)
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    base = utc("2026-12-01T00:00:00")
    notices.run(now=base)
    two_resets(base)
    for day in range(1, 29):
        notices.run(now=base + day * DAY)
    assert len(teller.calls) == 2
    assert notices.read_record()["firings"] == []     # dropped, with the resets still stored
    assert len(resets()) == 2


def test_a_reset_first_met_after_the_record_would_have_dropped_it_is_not_told(monkeypatch):
    write_config("[limits]\nhistory_days = 30\n[notices]\nenabled = true\n" + ROW)
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    base = utc("2026-12-01T00:00:00")
    notices.run(now=base)
    for day in (3, 6, 9):                             # the row's check stays in the record
        notices.run(now=base + day * DAY)
    two_resets(base)                                  # stored late, seen on the first day
    notices.run(now=base + 2 * HOUR + notices.KEEP_DAYS * DAY + 1)
    assert [call["key"][3] for _, _, call in teller.calls] == ["codex-other"]


def test_a_reading_stored_again_after_the_rows_first_check_previews_one_line(
        monkeypatch, capsys):
    before = codex(88, utc("2026-12-19T21:51:15"), utc("2026-12-23T00:52:00"))
    after = codex(0, utc("2026-12-19T22:01:17"), utc("2026-12-26T22:01:17"))
    later = codex(4, utc("2026-12-20T09:00:00"), utc("2026-12-26T23:10:00"))
    conn = moxi.store.connect(readings.path())        # a store from before the resets
    try:
        moxi.store.migrate(conn, readings.STEPS[:8])
        for reading in (before, after, later):
            conn.execute(readings._INSERT, tuple(reading))
        conn.commit()
    finally:
        conn.close()
    conn = readings.open_store()
    try:
        with moxi.store.transaction(conn):
            conn.execute("DELETE FROM readings WHERE observed_at = ?", (after.observed_at,))
    finally:
        conn.close()
    teller = Teller()
    monkeypatch.setattr(notices, "_comms", lambda: teller)
    now = utc("2026-12-22T12:00:00")
    configured(ROW)
    notices.run(now=before.observed_at + 60)          # a real pass, before the reset
    put(after, now=now)
    assert [(r.before_percent, r.observed_at) for r in resets()] == [
        (88.0, after.observed_at)]
    assert teller.calls == [] and capsys.readouterr().out == ""
    notices.run(now=now, dry_run=True)
    assert capsys.readouterr().out == "preview\n"
    ((_, _, call),) = teller.calls
    assert call["to"] == ("operator",) and "from 88% used" in call["text"]
    assert notices.read_record()["firings"] == []     # a dry run records nothing
    configured("")
    notices.run(now=now, dry_run=True)
    assert capsys.readouterr().out == "" and len(teller.calls) == 1


# --- the views ------------------------------------------------------------------------

def test_limits_text_json_and_page_show_the_reset_of_the_current_period(tmp_path):
    core_accounts(tmp_path)
    now = utc("2026-12-18T12:00:00")
    old_reset = now + DAY
    new_reset = now - HOUR + 7 * DAY
    put(claude(88, now - 2 * HOUR, old_reset), claude(0, now - HOUR, new_reset),
        claude(3, now - 10, new_reset), now=now)
    result = limits.limits(harness="claude", now=now, pull=False)
    (row,) = [row for row in result.rows if row.window_minutes == WEEK]
    assert row.unscheduled_reset.observed_at == now - HOUR
    assert [r for r in result.rows if r.window_minutes != WEEK][0].unscheduled_reset is None
    shown = row.as_dict()["unscheduled_reset"]
    assert shown == {"observed_at": limits.iso(now - HOUR), "used_percent": 0.0,
                     "before_observed_at": limits.iso(now - 2 * HOUR),
                     "before_percent": 88.0, "scheduled_reset_at": limits.iso(old_reset)}
    assert json.loads(json.dumps(result.as_dict()))["rows"][1]["unscheduled_reset"] == shown
    lines = cli.limits_lines(result)
    assert any("reset early at" in line and "88% used before" in line for line in lines)
    page = pagehandlers._limits_value(result.as_dict())
    assert [r["unscheduled_reset"] for r in page["rows"]] == [None, shown]


def early_words(seen, scheduled, *, now):
    """The text line's words for a weekly reset seen at `seen` ahead of `scheduled`, in
    Chicago on a 12-hour clock."""
    time_settings("America/Chicago", "12-hour")
    reset = readings.UnscheduledReset("main", "claude", "plan", WEEK, seen - 600, 88.0,
                                      seen, 0.0, scheduled)
    row = limits.Row(harness="claude", limit_id="plan", window_minutes=WEEK,
                     label="Weekly", state="fresh", unscheduled_reset=reset)
    return limits.unscheduled_reset_words(row, now=now)


def test_an_early_reset_on_the_day_it_was_due_names_both_days():
    # Dec 19 4:01 PM and Dec 20 6:52 PM in Chicago, read on Dec 20.
    words = early_words(utc("2026-12-19T22:01:00"), utc("2026-12-21T00:52:00"),
                        now=utc("2026-12-21T02:00:00"))
    assert words == ("Weekly reset early at Dec 19 4:01 PM, 88% used before, "
                     "ahead of today 6:52 PM")


def test_an_early_reset_on_one_day_names_no_day_today_and_one_day_before():
    seen, scheduled = utc("2026-12-19T22:01:00"), utc("2026-12-20T00:52:00")
    assert early_words(seen, scheduled, now=utc("2026-12-20T02:00:00")) == (
        "Weekly reset early at 4:01 PM, 88% used before, ahead of 6:52 PM")
    assert early_words(seen, scheduled, now=utc("2026-12-23T02:00:00")) == (
        "Weekly reset early at Dec 19 4:01 PM, 88% used before, ahead of Dec 19 6:52 PM")


def test_the_days_of_an_early_reset_are_the_shown_zones():
    # 11:00 PM Dec 19 and 1:00 AM Dec 20 in Chicago, both on Dec 20 in UTC.
    assert early_words(utc("2026-12-20T05:00:00"), utc("2026-12-20T07:00:00"),
                       now=utc("2026-12-20T18:00:00")) == (
        "Weekly reset early at Dec 19 11:00 PM, 88% used before, ahead of today 1:00 AM")
    # 5:00 PM and 7:00 PM Dec 19 in Chicago, a UTC midnight between them.
    assert early_words(utc("2026-12-19T23:00:00"), utc("2026-12-20T01:00:00"),
                       now=utc("2026-12-20T02:00:00")) == (
        "Weekly reset early at 5:00 PM, 88% used before, ahead of 7:00 PM")


def codex_week():
    """Codex's week reset early at the time returned, its new reset time then moving
    2 h 01 m later over 200 readings in three days."""
    moxi.config.set_value("moxi", "accounts", [
        {"id": "codex-main", "harness": "codex", "name": "Main", "home": "default",
         "default": True}], by="test")
    seen = utc("2026-12-19T22:01:17")
    drift = 2 * HOUR + 60
    put(codex(88, seen - 602, utc("2026-12-23T00:52:00")), codex(0, seen, seen + 7 * DAY),
        *(codex(n // 10, seen + n * 3 * DAY / 200, seen + 7 * DAY + n * drift / 200)
          for n in range(1, 201)), now=seen + 3 * DAY)
    return seen


def week_of(result):
    (row,) = [row for row in result.rows if row.window_minutes == WEEK]
    return row


def test_a_reset_time_that_drifts_during_the_period_keeps_its_reset():
    seen = codex_week()
    now = seen + 3 * DAY + 60
    result = limits.limits(harness="codex", now=now, pull=False)
    row = week_of(result)
    assert row.resets_at == seen + 7 * DAY + 2 * HOUR + 60
    assert row.unscheduled_reset.observed_at == seen
    assert any("reset early at" in line and "88% used before" in line
               for line in cli.limits_lines(result))
    shown = [r["unscheduled_reset"] for r in json.loads(json.dumps(result.as_dict()))["rows"]
             if r["window_minutes"] == WEEK]
    assert [reset["observed_at"] for reset in shown] == [limits.iso(seen)]
    page = pagehandlers._limits_value(result.as_dict())
    assert [r["unscheduled_reset"] for r in page["rows"]
            if r["window_minutes"] == WEEK] == shown


def test_the_period_after_the_drifted_one_does_not_show_its_reset():
    seen = codex_week()
    after = seen + 7 * DAY + 3 * HOUR                 # past the drifted, scheduled reset
    put(codex(2, after, after + 7 * DAY), now=after)
    result = limits.limits(harness="codex", now=after + 60, pull=False)
    assert len(resets()) == 1
    assert week_of(result).used_percent == 2 and week_of(result).unscheduled_reset is None
    assert not any("reset early" in line for line in cli.limits_lines(result))


def test_a_reset_seen_in_a_reading_with_no_reset_time_goes_by_the_next_that_gives_one(
        tmp_path):
    core_accounts(tmp_path)
    now = utc("2026-12-18T12:00:00")
    put(claude(88, now - 2 * HOUR, now + DAY), claude(0, now - HOUR, None),
        claude(3, now - 10, now + 7 * DAY), now=now)
    row = week_of(limits.limits(harness="claude", now=now, pull=False))
    assert row.unscheduled_reset.observed_at == now - HOUR


def test_a_reset_of_an_earlier_period_is_not_shown(tmp_path):
    core_accounts(tmp_path)
    start = utc("2026-12-10T12:00:00")
    put(claude(88, start, start + DAY), claude(0, start + HOUR, start + HOUR + 7 * DAY),
        now=start + HOUR)
    later = start + HOUR + 7 * DAY + HOUR             # its scheduled reset has passed since
    put(claude(5, later, later + 7 * DAY - 2 * HOUR), now=later)
    result = limits.limits(harness="claude", now=later + 60, pull=False)
    assert all(row.unscheduled_reset is None for row in result.rows)
    assert not any("reset early" in line for line in cli.limits_lines(result))


# --- a large fall that is no reset -----------------------------------------------------

@pytest.fixture
def claude_account(tmp_path):
    core_accounts(tmp_path)


def fallen(now, *later, before=68, after=19):
    """The weekly row after a reading of `before` percent, one of `after` 55 seconds
    on, and `later` ones, all of one period; `now` is 20 minutes past the second."""
    reset = now + 3 * DAY
    put(claude(40, now - 5 * HOUR, reset), claude(before, now - 1255, reset),
        claude(after, now - 1200, reset, session="t"), *(
            claude(used, now - ago, reset, session="t") for used, ago in later), now=now)
    result = limits.limits(harness="claude", now=now, pull=False)
    (row,) = [row for row in result.rows if row.window_minutes == WEEK]
    return result, row, reset


def test_a_large_fall_of_a_claude_window_before_its_reset_is_told_on_the_line(claude_account):
    time_settings("America/Chicago", "12-hour")
    now = utc("2026-12-29T01:21:20")
    result, row, reset = fallen(now, (21, 300))
    assert resets() == [] and row.unscheduled_reset is None
    assert row.used_percent == 21
    assert row.fall == limits.Fall(now - 1255, 68.0, now - 1200, 19.0, reset)
    shown = row.as_dict()["fall"]
    assert shown == {"observed_at": limits.iso(now - 1200), "used_percent": 19.0,
                     "before_observed_at": limits.iso(now - 1255), "before_percent": 68.0,
                     "scheduled_reset_at": limits.iso(reset)}
    assert [r.fall for r in result.rows if r.window_minutes != WEEK] == [None]
    lines = cli.limits_lines(result)
    assert lines[-1].strip() == ("7d fell to 19% used at today 7:01 PM, 68% used "
                                 "before, ahead of its reset at Thu Dec 31 7:21 PM")
    assert not any("reset early" in line for line in lines)


def test_a_fall_is_not_told_while_the_row_still_shows_the_higher_reading(claude_account):
    now = utc("2026-12-29T01:21:20")
    reset = now + 3 * DAY
    put(claude(68, now - 65, reset), claude(19, now - 10, reset, session="t"), now=now)
    result = limits.limits(harness="claude", now=now, pull=False)
    (row,) = [row for row in result.rows if row.window_minutes == WEEK]
    assert (row.used_percent, row.fall) == (68, None)
    assert not any("fell" in line for line in cli.limits_lines(result))


@pytest.mark.parametrize(("before", "after", "later"), [
    (68, 49, ()),             # under the points a fall takes
    (68, 1, ()),              # to near zero: the unscheduled reset's, told as that
    (68, 19, ((69, 900),)),   # a session lagging another's reports, which come back
])
def test_what_is_no_fall(claude_account, before, after, later):
    now = utc("2026-12-29T01:21:20")
    result, row, _reset = fallen(now, *later, before=before, after=after)
    assert row.fall is None and row.as_dict()["fall"] is None
    assert not any("fell" in line for line in cli.limits_lines(result))
    assert (resets() != []) == (after == 1)


def test_a_fall_that_stood_is_kept_when_the_window_climbs_back_later(claude_account):
    now = utc("2026-12-29T01:21:20")
    _result, row, _reset = fallen(now, (30, 290), (60, 10))
    assert (row.used_percent, row.fall.used_percent) == (60, 19.0)


def test_a_codex_window_tells_no_fall():
    now = utc("2026-12-29T01:21:20")
    reset = now + 3 * DAY
    put(codex(68, now - 1255, reset), codex(19, now - 1200, reset), now=now)
    result = limits.limits(harness="codex", now=now, pull=False)
    assert [row.fall for row in result.rows] == [None, None]
