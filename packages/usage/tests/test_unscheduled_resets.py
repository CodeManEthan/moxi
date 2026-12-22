"""Unscheduled resets: the rule, its record, the limits views and the notice kind."""

import datetime
import json

import moxi.store
import pytest

from moxi.config import ConfigError, check_text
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
    monkeypatch.setattr(limits, "_turns_available", lambda: True)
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
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9 == len(readings.STEPS)
        assert conn.execute("SELECT * FROM readings ORDER BY id").fetchall()[:2] == rows_before
    finally:
        conn.close()
    assert resets() == []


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
