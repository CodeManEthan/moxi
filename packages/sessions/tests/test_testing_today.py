"""`today_at` keeps a test's today-records on today's local date, or a given zone's, and in
their order."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from moxi_sessions.testing import today_at


def at(hour: int, minute: int, second: int = 0) -> float:
    return datetime(2026, 11, 15, hour, minute, second).timestamp()


def test_well_after_midnight_a_record_is_its_age_before_now():
    now = at(14, 30)
    assert today_at(600, oldest_s=4800, now=now) == now - 600
    assert today_at(4800, oldest_s=4800, now=now) == now - 4800


def test_just_after_midnight_every_record_is_today_in_its_order():
    now = at(0, 0, 20)
    times = [today_at(age, oldest_s=4800, now=now) for age in (4800, 2400, 600, 0)]
    assert times == sorted(times) and times[-1] == now
    assert all(datetime.fromtimestamp(t).date() == datetime.fromtimestamp(now).date() for t in times)
    # The oldest sits halfway between midnight and now.
    assert times[0] == at(0, 0, 10)


def test_an_oldest_record_that_would_be_yesterday_compresses_them_all():
    now = at(1, 0)
    assert today_at(3600, oldest_s=3600, now=now) == at(0, 30)
    assert today_at(1800, oldest_s=3600, now=now) == at(0, 45)


def test_in_a_zone_the_records_stay_on_that_zones_today():
    # Two minutes after midnight in Kolkata: the machine's own zone is not asked.
    kolkata = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 11, 15, 0, 2, tzinfo=kolkata).timestamp()
    at_today = today_at(600, oldest_s=600, now=now, zone="Asia/Kolkata")
    assert datetime.fromtimestamp(at_today, kolkata).date().isoformat() == "2026-11-15"
    assert at_today == datetime(2026, 11, 15, 0, 1, tzinfo=kolkata).timestamp()
    # Well after that zone's midnight, a record is its age before now.
    later = datetime(2026, 11, 15, 9, 0, tzinfo=kolkata).timestamp()
    assert today_at(600, oldest_s=600, now=later, zone="Asia/Kolkata") == later - 600


def test_a_named_zone_keeps_records_on_that_zones_today():
    zone = "Asia/Kolkata"
    local = ZoneInfo(zone)
    now = datetime(2026, 11, 15, 18, 40, tzinfo=timezone.utc).timestamp()
    times = [today_at(age, oldest_s=1440, now=now, zone=zone) for age in (1440, 720)]
    assert times == sorted(times)
    assert all(
        datetime.fromtimestamp(at, local).date() == datetime.fromtimestamp(now, local).date()
        for at in times
    )
    assert times[0] == datetime(2026, 11, 16, 0, 5, tzinfo=local).timestamp()
