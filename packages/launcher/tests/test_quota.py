"""Antigravity quota-card reset parsing and queue holds."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from moxi_launcher import queue_store, quota, store

NOW = datetime(2026, 12, 13, 20, 25, tzinfo=timezone.utc)
QUOTA_CAPTURE = Path(__file__).parent / "fixtures" / "agy-1.5.32-quota-card.txt"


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
    found = quota.card(QUOTA_CAPTURE.read_text().splitlines(), seen_at=NOW)
    assert found.parsed
    assert found.text == (
        "⚠ Individual quota reached. Please upgrade your subscription to increase your "
        "limits."
    )
    assert found.room_at == (NOW + timedelta(hours=41, minutes=26, seconds=2)).timestamp()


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


def test_event_detail_has_the_public_fields_and_no_more():
    assert quota_detail() == {
        "card": "Individual quota reached",
        "entry": "neon",
        "harness": "antigravity",
        "request_id": "r-1",
        "room_at": (NOW + timedelta(hours=1)).timestamp(),
        "seen_at": store.stamp(NOW),
        "slot": "3",
        "usage_account": "neon",
    }
