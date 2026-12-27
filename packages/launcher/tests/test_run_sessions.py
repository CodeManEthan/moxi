"""The desk's read of session launches attributed to units."""

from contextlib import closing
from datetime import datetime, timedelta, timezone

from test_page import get

from moxi_launcher import run_sessions, store


def test_run_sessions_returns_the_last_seven_days_from_the_log(monkeypatch):
    at = datetime(2026, 11, 8, 12, 45, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz is timezone.utc
            return at

    monkeypatch.setattr(run_sessions, "datetime", Clock)
    start = at - timedelta(days=7)
    with closing(store.connect()) as conn:
        for rid, when, unit, sid in [
                ("timer", start, "demo/timer", "first"),
                ("older", start - timedelta(microseconds=1), "demo/timer", "old"),
                ("unknown", at - timedelta(hours=1), None, "unknown"),
                ("daemon", at - timedelta(minutes=5), "demo/daemon", None),
                ("future", at + timedelta(seconds=1), "demo/timer", "future")]:
            values = {"name": rid, "brief": "private task"}
            if unit is not None:
                values["run_unit"] = unit
            store.insert(conn, request_id=rid, by="test", harness="codex", target="headless",
                         cwd="/work", values=values, env={"PRIVATE": "yes"},
                         argv=["codex"], posture="", session_id=sid, at=store.stamp(when))
    status, data, _ = get("/api/run-sessions")
    assert status == 200
    assert data == {
        "state": "up", "detail": None, "sessions": [
            {"run_unit": "demo/daemon", "started_at": store.stamp(at - timedelta(minutes=5)),
             "name": "daemon", "harness": "codex", "session_id": None},
            {"run_unit": "demo/timer", "started_at": store.stamp(start),
             "name": "timer", "harness": "codex", "session_id": "first"},
        ],
    }


def test_run_sessions_without_a_log_answers_empty_and_creates_nothing():
    assert not store.path().exists()
    status, data, _ = get("/api/run-sessions")
    assert status == 200
    assert data == {"state": "up", "detail": None, "sessions": []}
    assert not store.path().exists()


def test_run_sessions_takes_no_unit_filter():
    status, _, _ = get("/api/run-sessions", "unit=demo%2Ftimer")
    assert status == 400
