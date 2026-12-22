"""Antigravity quota-card reset parsing and queue holds."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from moxi_launcher import queue_store, quota, store

NOW = datetime(2026, 12, 13, 20, 25, tzinfo=timezone.utc)
QUOTA_CAPTURE = Path(__file__).parent / "fixtures" / "agy-1.5.32-quota-card.txt"
QUOTA_CAPTURE_160 = Path(__file__).parent / "fixtures" / "agy-1.6.0-quota-card.txt"
CHICAGO = ZoneInfo("America/Chicago")


@pytest.fixture
def conn(tmp_path):
    db_conn = store.connect(tmp_path / "launcher.db")
    yield db_conn
    db_conn.close()


def job(conn, name: str = "j") -> queue_store.Job:
    return queue_store.add(
        conn,
        job_id=name,
        by="queue",
        work="build",
        harness="antigravity",
        chain=name,
        notify=None,
        cwd="/work",
        brief="Do the work.",
        settings={},
        at=store.stamp(NOW),
    )


def quota_detail(
    *,
    account: str | None = "neon",
    entry: str = "neon",
    room_at: datetime | None = None,
    request_id: str = "r-1",
) -> dict:
    return quota.detail(
        harness="antigravity",
        usage_account=account,
        entry=entry,
        room_at=(room_at or NOW + timedelta(hours=1)).timestamp(),
        seen_at=store.stamp(NOW),
        slot="3",
        request_id=request_id,
        card_text="Individual quota reached",
    )


@pytest.mark.parametrize(
    ("duration", "seconds"),
    [
        ("104h43m", 104 * 3600 + 43 * 60),
        ("104h43m.", 104 * 3600 + 43 * 60),
        ("3d4h", 3 * 86400 + 4 * 3600),
        ("3d4h,", 3 * 86400 + 4 * 3600),
        ("41h26m2s.", 41 * 3600 + 26 * 60 + 2),
        ("45m", 45 * 60),
        ("30s", 30),
    ],
)
def test_card_parses_each_duration_part(duration, seconds):
    found = quota.card(
        ("Individual quota reached", f"Resets in {duration}"), seen_at=NOW
    )
    assert found.parsed
    assert found.text == "Individual quota reached"
    assert found.room_at == (NOW + timedelta(seconds=seconds)).timestamp()


def test_card_reads_the_live_wrapped_1_5_32_capture():
    found = quota.card(QUOTA_CAPTURE.read_text(encoding="utf-8").splitlines(), seen_at=NOW)
    assert found.parsed
    assert found.text == "Individual quota reached."
    assert found.room_at == (NOW + timedelta(hours=41, minutes=26, seconds=2)).timestamp()


def _chicago(year, month, day, hour, minute, second=0):
    return datetime(year, month, day, hour, minute, second, tzinfo=CHICAGO)


def _clock_rows(reset: str):
    return (f"⚠ You've reached your Google AI Pro quota limit. {reset}",
            "Upgrade to AI Ultra:",
            "Error ID: 00000000-0000-0000-0000-000000000000-1")


@pytest.mark.parametrize(
    ("seen_at", "reset", "want"),
    [
        (_chicago(2026, 12, 17, 21, 45), "Resets 10:47 PM.",
         _chicago(2026, 12, 17, 22, 47)),
        (_chicago(2026, 12, 17, 22, 50), "Resets 10:47 PM.",
         _chicago(2026, 12, 18, 22, 47)),
        (_chicago(2026, 12, 17, 22, 47), "Resets 10:47 PM.",
         _chicago(2026, 12, 18, 22, 47)),
        (_chicago(2026, 12, 17, 21, 45), "Resets 22:47.",
         _chicago(2026, 12, 17, 22, 47)),
        (_chicago(2026, 12, 17, 0, 15), "Resets 12:30 AM.",
         _chicago(2026, 12, 17, 0, 30)),
        (_chicago(2026, 12, 17, 0, 15), "Resets 12:30 PM.",
         _chicago(2026, 12, 17, 12, 30)),
        (_chicago(2026, 12, 17, 21, 45), "Resets 10:47 pm.",
         _chicago(2026, 12, 17, 22, 47)),
        (_chicago(2026, 3, 7, 22, 0), "Resets 10:47 AM.",
         datetime(2026, 3, 8, 15, 47, tzinfo=timezone.utc)),
        (_chicago(2026, 3, 7, 22, 0), "Resets 2:30 AM.",
         datetime(2026, 3, 8, 8, 30, tzinfo=timezone.utc)),
        (_chicago(2026, 10, 31, 22, 0), "Resets 1:30 AM.",
         datetime(2026, 11, 1, 6, 30, tzinfo=timezone.utc)),
    ],
)
def test_card_reads_a_clock_time_reset(seen_at, reset, want):
    found = quota.card(_clock_rows(reset), seen_at=seen_at, zone=CHICAGO)
    assert found.parsed
    assert found.text == "You've reached your Google AI Pro quota limit."
    want_ts = want.timestamp() if want.tzinfo is not None else want.replace(
        tzinfo=timezone.utc).timestamp()
    # wants built in Chicago already carry its offset; UTC wants are direct
    assert found.room_at == want_ts


@pytest.mark.parametrize(
    ("seen_at", "reset", "want"),
    [
        (_chicago(2026, 12, 17, 20, 31), "Resets tomorrow at 1:24 AM.",
         _chicago(2026, 12, 18, 1, 24)),
        (_chicago(2026, 12, 17, 0, 15), "Resets tomorrow at 1:24 AM.",
         _chicago(2026, 12, 18, 1, 24)),
        (_chicago(2026, 12, 17, 20, 31), "Resets Tomorrow at 01:24.",
         _chicago(2026, 12, 18, 1, 24)),
        (_chicago(2026, 12, 17, 0, 15), "Resets tomorrow at 01:24.",
         _chicago(2026, 12, 18, 1, 24)),
        (_chicago(2026, 12, 17, 21, 45), "Resets today at 10:47 PM.",
         _chicago(2026, 12, 17, 22, 47)),
        (_chicago(2026, 12, 17, 21, 45), "Resets today at 22:47.",
         _chicago(2026, 12, 17, 22, 47)),
        (_chicago(2026, 12, 17, 22, 50), "Resets today at 10:47 PM.",
         _chicago(2026, 12, 18, 22, 47)),
        (_chicago(2026, 12, 17, 22, 50), "Resets today at 22:47.",
         _chicago(2026, 12, 18, 22, 47)),
        (_chicago(2026, 3, 7, 20, 31), "Resets tomorrow at 2:30 AM.",
         datetime(2026, 3, 8, 8, 30, tzinfo=timezone.utc)),
    ],
)
def test_card_reads_a_day_word_before_its_clock_time(seen_at, reset, want):
    found = quota.card(_clock_rows(reset), seen_at=seen_at, zone=CHICAGO)
    assert found.parsed
    assert found.text == "You've reached your Google AI Pro quota limit."
    assert found.room_at == want.timestamp()


def test_tomorrow_at_with_no_zone_is_the_next_day_in_the_machine_zone():
    moment = datetime(2026, 12, 17, 3, 45, tzinfo=timezone.utc)
    found = quota.card(_clock_rows("Resets tomorrow at 11:59 PM."), seen_at=moment)
    assert found.parsed
    local = datetime.fromtimestamp(moment.timestamp()).astimezone()  # noqa: MX7 -- the machine zone the parse must use
    date = local.date() + timedelta(days=1)
    want = datetime(date.year, date.month, date.day, 23, 59).astimezone(timezone.utc)  # noqa: MX7 -- the machine zone the parse must use
    assert found.room_at == want.timestamp()


@pytest.mark.parametrize("reset", [
    "Resets Dec 18, 10:47 PM.", "Resets 13:05 PM.", "Resets 25:00.",
    "Resets 10:47 PM CST.", "Resets tomorrow at 25:00.", "Resets tomorrow at 13:05 PM.",
    "Resets today at noon.", "Resets tomorrow.", "Resets tomorrow 1:24 AM.",
])
def test_a_clock_reset_that_does_not_parse_holds_for_24_hours(reset):
    seen_at = _chicago(2026, 12, 17, 21, 45)
    found = quota.card(_clock_rows(reset), seen_at=seen_at, zone=CHICAGO)
    assert not found.parsed
    assert found.room_at == (seen_at + timedelta(hours=24)).timestamp()


def test_card_reads_the_live_1_6_0_capture():
    seen_at = _chicago(2026, 12, 17, 21, 45)
    found = quota.card(QUOTA_CAPTURE_160.read_text(encoding="utf-8").splitlines(),
                       seen_at=seen_at, zone=CHICAGO)
    assert found.parsed
    assert found.text == "You've reached your Google AI Pro quota limit."
    assert found.room_at == _chicago(2026, 12, 17, 22, 47).timestamp()


def test_a_clock_reset_with_no_zone_reads_the_machine_zone():
    moment = datetime(2026, 12, 17, 3, 45, tzinfo=timezone.utc)
    found = quota.card(_clock_rows("Resets 11:59 PM."), seen_at=moment)
    assert found.parsed
    local = datetime.fromtimestamp(moment.timestamp()).astimezone()  # noqa: MX7 -- the machine zone the parse must use
    date = local.date()
    naive = datetime(date.year, date.month, date.day, 23, 59)
    want = naive.astimezone(timezone.utc)  # noqa: MX7 -- the machine zone the parse must use
    if want.timestamp() <= moment.timestamp():
        date = date + timedelta(days=1)
        naive = datetime(date.year, date.month, date.day, 23, 59)
        want = naive.astimezone(timezone.utc)  # noqa: MX7 -- the machine zone the parse must use
    assert found.room_at == want.timestamp()


@pytest.mark.parametrize("reset", ["Resets tomorrow", "Resets in 3hours", ""])
def test_a_reset_that_does_not_parse_holds_for_24_hours(reset):
    found = quota.card(("Individual quota reached", reset), seen_at=NOW)
    assert not found.parsed
    assert found.room_at == (NOW + timedelta(hours=24)).timestamp()


@pytest.mark.parametrize("account", ["neon", None])
def test_a_hold_matches_both_harness_and_account_including_none(conn, account):
    held_job = job(conn)
    queue_store.add_event(
        conn,
        held_job,
        quota.EVENT,
        quota_detail(account=account),
        once_key="quota",
        at=store.stamp(NOW),
    )

    found = quota.hold(conn, "antigravity", account, at=NOW)
    assert found is not None
    assert found.event.job_seq == held_job.seq
    assert found.room_at == (NOW + timedelta(hours=1)).timestamp()
    assert found.card == "Individual quota reached"
    assert quota.hold(conn, "claude", account, at=NOW) is None
    other = None if account is not None else "neon"
    assert quota.hold(conn, "antigravity", other, at=NOW) is None


def test_an_expired_hold_is_ignored(conn):
    held_job = job(conn)
    queue_store.add_event(
        conn,
        held_job,
        quota.EVENT,
        quota_detail(room_at=NOW - timedelta(seconds=1)),
        at=store.stamp(NOW),
    )
    assert quota.hold(conn, "antigravity", "neon", at=NOW) is None


def test_a_clear_after_the_latest_card_removes_the_hold(conn):
    held_job = job(conn)
    detail = quota_detail()
    queue_store.add_event(
        conn, held_job, quota.EVENT, detail, once_key="quota", at=store.stamp(NOW)
    )
    event = quota.for_request(conn, "r-1")
    assert event is not None
    queue_store.add_event(
        conn,
        held_job,
        quota.CLEARED_EVENT,
        {"harness": "antigravity", "usage_account": "neon", "quota_event": event.id},
        at=store.stamp(NOW + timedelta(seconds=1)),
    )
    assert quota.hold(conn, "antigravity", "neon", at=NOW) is None


def test_usage_asked_finds_the_run_marker(conn):
    asked_job = job(conn)
    queue_store.add_event(conn, asked_job, quota.USAGE_ASKED_EVENT,
                          {"request_id": "r-1", "slot": "3", "at": store.stamp(NOW)},
                          once_key="quota-usage-asked:r-1", at=store.stamp(NOW))
    found = quota.usage_asked(conn, "r-1")
    assert found is not None and found.kind == "quota-usage-asked"
    assert quota.usage_asked(conn, "r-2") is None


# -- usage's reset for a card --------------------------------------------------------------


def limit(resets_at: datetime | None, *, limit_id="gemini", minutes=300, used=100.0,
          state="fresh"):
    """One row as usage's `limits` gives it; `None` for a reset it doesn't know."""
    return SimpleNamespace(harness="antigravity", limit_id=limit_id,
                           window_minutes=minutes, state=state, used_percent=used,
                           resets_at="unknown" if resets_at is None
                           else resets_at.timestamp())


def card_at(reset: datetime | None) -> quota.Card:
    """A card whose reset parsed to `reset`, or one that fell back to 24 hours."""
    return quota.Card("Individual quota reached.",
                      (reset or NOW + timedelta(hours=24)).timestamp(),
                      parsed=reset is not None)


HOUR = timedelta(hours=1)


def test_reset_from_one_spent_window():
    real = NOW + HOUR - timedelta(seconds=40)
    found = quota.usage_reset(
        [limit(real), limit(NOW + HOUR, limit_id="3p", used=97.0)],
        card_at(NOW + HOUR), seen_at=NOW)
    assert found == quota.UsageReset(real.timestamp(), "gemini", 300)


def test_reset_from_nearest_spent_within_5_minutes_of_card():
    near = NOW + HOUR + timedelta(minutes=1)
    rows = [limit(NOW + HOUR - timedelta(minutes=4), limit_id="3p"), limit(near)]
    found = quota.usage_reset(rows, card_at(NOW + HOUR), seen_at=NOW)
    assert found is not None
    assert (found.limit_id, found.room_at) == ("gemini", near.timestamp())
    edge = [limit(NOW + HOUR + timedelta(minutes=5))]
    assert quota.usage_reset(edge, card_at(NOW + HOUR), seen_at=NOW) is not None


def test_reset_from_card_disagrees_keeps_card():
    rows = [limit(NOW + HOUR + timedelta(minutes=5, seconds=1)),
            limit(NOW + timedelta(days=3), limit_id="3p", minutes=10080)]
    assert quota.usage_reset(rows, card_at(NOW + HOUR), seen_at=NOW) is None


def test_reset_from_same_clock_time_on_a_later_day_keeps_card():
    seen_at = _chicago(2026, 12, 17, 21, 45)
    read = quota.card(_clock_rows("Resets 10:47 PM."), seen_at=seen_at, zone=CHICAGO)
    assert read.parsed
    rows = [limit(_chicago(2026, 12, 20, 22, 47), limit_id="3p", minutes=10080)]
    assert quota.usage_reset(rows, read, seen_at=seen_at) is None


def test_reset_from_unparsed_card_takes_earliest_spent():
    rows = [limit(NOW + timedelta(days=3), limit_id="3p", minutes=10080),
            limit(NOW + timedelta(hours=30)),
            limit(NOW + HOUR, limit_id="3p", used=99.9)]
    found = quota.usage_reset(rows, card_at(None), seen_at=NOW)
    assert found == quota.UsageReset((NOW + timedelta(hours=30)).timestamp(),
                                     "gemini", 300)


@pytest.mark.parametrize("read", [card_at(NOW + HOUR), card_at(None)])
def test_reset_from_no_spent_window_no_answer(read):
    assert quota.usage_reset([limit(NOW + HOUR, used=97.0)], read, seen_at=NOW) is None
    assert quota.usage_reset([], read, seen_at=NOW) is None


def test_reset_from_reset_behind_read_not_spent():
    rows = [limit(NOW - timedelta(seconds=1)), limit(NOW)]
    assert quota.usage_reset(rows, card_at(NOW + timedelta(minutes=1)),
                             seen_at=NOW) is None
    assert quota.usage_reset(rows, card_at(None), seen_at=NOW) is None


def test_reset_from_unavailable_rows_no_answer():
    rows = [limit(None, used="unknown", state="unavailable"),
            limit(NOW + HOUR, state="reset"),
            limit(NOW + HOUR, used="unknown"),
            limit(None),
            limit(NOW + HOUR, minutes="unknown")]
    assert quota.usage_reset(rows, card_at(None), seen_at=NOW) is None


@pytest.mark.parametrize(("minutes", "words"), [
    (300, "5-hour"), (10080, "7-day"), (90, "90-minute")])
def test_reset_words_name_usage_s_window(minutes, words):
    found = quota.UsageReset(1.0, "gemini", minutes)
    assert quota.reset_words(card_at(None), found) == \
        f"agy usage's reset for its {words} gemini window"


def test_event_detail_has_the_public_fields_and_no_more():
    window = quota.UsageReset(1.0, "gemini", 300)
    named = quota.detail(
        harness="antigravity", usage_account=None, entry="neon", room_at=1.0,
        seen_at=store.stamp(NOW), slot="3", request_id="r-1", card_text="c",
        reset_from=quota.FROM_USAGE, window=window)
    assert set(named) == {*quota_detail(), "limit_id", "window_minutes"}
    assert (named["reset_from"], named["limit_id"], named["window_minutes"]) == (
        "agy-usage", "gemini", 300)
    assert quota_detail() == {
        "card": "Individual quota reached",
        "entry": "neon",
        "harness": "antigravity",
        "request_id": "r-1",
        "reset_from": "card",
        "room_at": (NOW + timedelta(hours=1)).timestamp(),
        "seen_at": store.stamp(NOW),
        "slot": "3",
        "usage_account": "neon",
    }
