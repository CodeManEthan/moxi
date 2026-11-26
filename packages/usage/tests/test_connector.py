"""usage's provider for the connector: `refresh_usage`'s answer, its limits part, today's
part and its text, and the provider over a fake host. Readings and index rows are written
by the test into its own `MOXI_HOME`; nothing reaches the network, turns' Codex pull or
the real stores."""

from __future__ import annotations

import datetime as dt
import os
from types import SimpleNamespace

import pytest

from moxi.config import ConfigError
from moxi_usage import limits, readings
from moxi_usage.connector import answer
from moxi_usage.readings import Reading

from conftest import write_config

UTC = dt.UTC


def at(text: str) -> float:
    """Epoch seconds for an ISO time in UTC."""
    return dt.datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp()


#: The worked example's moment: 16:20 at UTC+02:00.
NOW = at("2026-05-12T14:20:00")
PLUS_2 = dt.timezone(dt.timedelta(hours=2))


@pytest.fixture(autouse=True)
def turns(monkeypatch):
    """turns installed, and a Codex pull that fails the test if anything reaches it."""
    state = SimpleNamespace(available=True)

    def puller():
        pytest.fail("refresh_usage asked turns for a Codex reading")

    monkeypatch.setattr(limits, "_turns_available", lambda: state.available)
    monkeypatch.setattr(limits, "_puller", puller)
    return state


@pytest.fixture
def env():
    return dict(os.environ)


def claude(used, minutes, resets, observed, *, limit_id="plan", session_id="s1",
           extra=None):
    slot = {300: "five_hour", 10080: "seven_day"}.get(minutes, "seven_day_x")
    return Reading("claude", limit_id, minutes, slot, used, resets, observed,
                   "session-usage", session_id, None, extra)


def codex(used, minutes, resets, observed, *, limit_id="codex", session_id="thread-1",
          plan_type=None, extra=None):
    return Reading("codex", limit_id, minutes, "primary", used, resets, observed,
                   "rollout", session_id, plan_type, extra)


def put(*found, now=NOW):
    conn = readings.open_store()
    try:
        return readings.store(conn, found, now=now, days=8)
    finally:
        conn.close()


def example_readings():
    """The worked example's readings: Claude read 90 s ago, Codex 11 h 10 min ago, its
    5-hour window reset since."""
    claude_at = NOW - 90
    codex_at = at("2026-05-12T03:10:00")
    put(claude(38.0, 300, at("2026-05-12T16:05:00"), claude_at),
        claude(64.5, 10080, at("2026-05-15T09:00:00"), claude_at),
        codex(51.0, 300, at("2026-05-12T07:40:00"), codex_at),
        codex(22.0, 10080, at("2026-05-16T11:00:00"), codex_at))


def rows_of(found):
    rows, off = found
    assert off is None
    return {(row["harness"], row["limit"], row["window"]): row for row in rows}


# --- the limits part ------------------------------------------------------------------

def test_the_examples_rows_come_out_as_the_design_gives_them(env):
    example_readings()
    rows = rows_of(answer.limits_part(env, NOW))
    assert rows[("claude", "plan", "5h")] == {
        "harness": "claude", "limit": "plan", "window": "5h", "window_minutes": 300,
        "state": "fresh", "why": None, "used_percent": 38.0,
        "resets_at": "2026-05-12T16:05:00Z", "resets_in_s": 6300,
        "full_at": None, "full_in_s": None,
        "read_at": "2026-05-12T14:18:30Z", "read_age_s": 90, "stale": False}
    assert rows[("claude", "plan", "7d")]["resets_in_s"] == 240000
    assert rows[("codex", "codex", "5h")] == {
        "harness": "codex", "limit": "codex", "window": "5h", "window_minutes": 300,
        "state": "reset", "why": "reset", "used_percent": None,
        "resets_at": "2026-05-12T07:40:00Z", "resets_in_s": None,
        "full_at": None, "full_in_s": None,
        "read_at": "2026-05-12T03:10:00Z", "read_age_s": 40200, "stale": True}
    week = rows[("codex", "codex", "7d")]
    assert (week["state"], week["used_percent"], week["resets_in_s"], week["stale"]) == (
        "fresh", 22.0, 333600, True)
    assert list(rows) == [("claude", "plan", "5h"), ("claude", "plan", "7d"),
                          ("codex", "codex", "5h"), ("codex", "codex", "7d")]


#: One reading for each row of the row rule: (limit id, percent, reset from now or None)
#: and what its row gives: state, why, used_percent, resets_at given, resets_in_s.
ROW_RULE = [
    ("a_percent_to_come", 40.0, 3600, "fresh", None, 40.0, True, 3600),
    ("a_percent_at_now", 40.0, 0, "reset", "reset", None, True, None),
    ("a_percent_passed", 40.0, -60, "reset", "reset", None, True, None),
    ("no_percent_to_come", None, 3600, "unavailable", "no-percent", None, True, 3600),
    ("no_percent_passed", None, -60, "reset", "reset", None, True, None),
    ("a_percent_no_reset", 40.0, None, "reset", "reset-no-time", None, False, None),
    ("neither", None, None, "unavailable", "no-percent", None, False, None),
]


@pytest.mark.parametrize("limit_id, used, reset, state, why, percent, has_reset, until",
                         ROW_RULE)
def test_each_reading_gives_its_rows_state_and_fields(env, limit_id, used, reset, state,
                                                      why, percent, has_reset, until):
    observed = NOW - 30
    put(codex(used, 300, None if reset is None else NOW + reset, observed,
              limit_id=limit_id))
    row = rows_of(answer.limits_part(env, NOW))[("codex", limit_id, "5h")]
    assert (row["state"], row["why"], row["used_percent"]) == (state, why, percent)
    assert (row["resets_at"] is not None) is has_reset
    assert row["resets_in_s"] == until
    assert (row["read_at"], row["read_age_s"], row["stale"]) == (answer.utc(observed), 30,
                                                                 False)


def test_durations_are_worked_from_one_now_and_rounded_down(env):
    put(codex(10.0, 300, NOW + 100.9, NOW - 0.4))
    row = rows_of(answer.limits_part(env, NOW))[("codex", "codex", "5h")]
    assert (row["resets_in_s"], row["read_age_s"]) == (100, 0)
    assert row["resets_at"] == answer.utc(NOW + 100)


def test_a_fill_before_the_reset_gives_full_at_and_its_seconds(env):
    reset = NOW + 7200
    put(codex(40.0, 300, reset, NOW - 1200), codex(60.0, 300, reset, NOW - 600),
        codex(80.0, 300, reset, NOW - 1))
    row = rows_of(answer.limits_part(env, NOW))[("codex", "codex", "5h")]
    assert row["state"] == "fresh"
    assert row["full_at"] is not None and 0 < row["full_in_s"] < 7200
    assert 0 <= at(row["full_at"][:-1]) - NOW - row["full_in_s"] <= 1


def test_an_empty_home_gives_no_reading_rows_and_no_error(env):
    rows = rows_of(answer.limits_part(env, NOW))
    assert set(rows) == {("claude", "plan", "5h"), ("claude", "plan", "7d"),
                         ("codex", "codex", "5h"), ("codex", "codex", "7d")}
    for row in rows.values():
        assert (row["state"], row["why"]) == ("unavailable", "no-reading")
        assert (row["read_at"], row["read_age_s"], row["stale"]) == (None, None, False)
        assert row["resets_at"] is None and row["used_percent"] is None


def test_without_turns_claudes_rows_say_no_turns(env, turns):
    turns.available = False
    example_readings()
    rows = rows_of(answer.limits_part(env, NOW))
    assert {key: row["why"] for key, row in rows.items() if key[0] == "claude"} == {
        ("claude", "plan", "5h"): "no-turns", ("claude", "plan", "7d"): "no-turns"}
    assert rows[("codex", "codex", "7d")]["state"] == "fresh"


@pytest.mark.parametrize("age, stale", [(600, False), (601, True)])
def test_a_reading_past_600_s_is_stale(env, age, stale):
    put(codex(10.0, 300, NOW + 3600, NOW - age))
    row = rows_of(answer.limits_part(env, NOW))[("codex", "codex", "5h")]
    assert (row["read_age_s"], row["stale"]) == (age, stale)


def test_a_readings_store_a_newer_usage_wrote_gives_too_new(env):
    conn = readings.open_store()
    conn.execute("PRAGMA user_version = 999")
    conn.close()
    assert answer.limits_part(env, NOW) == (None, "too-new")


def test_a_read_that_raises_gives_read_failed_and_logs_it(env, monkeypatch, caplog):
    def broken(**_kw):
        raise OSError("/home/you/secret/place is gone")

    monkeypatch.setattr(limits, "limits", broken)
    assert answer.limits_part(env, NOW) == (None, "read-failed")
    assert "could not be read" in caplog.text


def test_a_config_usage_cant_read_is_raised(env):
    write_config("limits = [unclosed")
    with pytest.raises(ConfigError):
        answer.limits_part(env, NOW)


@pytest.mark.parametrize("given, sent", [
    ("opus", "opus"), ("a_1", "a_1"), ("x" * 32, "x" * 32), ("x" * 33, "other"),
    ("Opus", "other"), ("weekly-cap", "other"), ("a b", "other"), ("/home/you", "other")])
def test_a_limit_id_outside_its_pattern_goes_out_as_other(env, given, sent):
    put(claude(71.0, 10080, NOW + 3600, NOW - 30, limit_id=given))
    rows = rows_of(answer.limits_part(env, NOW))
    assert ("claude", sent, "7d") in rows


def test_an_unknown_window_has_no_window_name():
    row = limits.Row(harness="codex", limit_id="spend", label="spend", state="unavailable",
                     reason=limits.NO_PERCENT, observed_at=NOW - 5)
    out = answer.limit_row(row, NOW)
    assert (out["window"], out["window_minutes"], out["why"]) == (None, None, "no-percent")
    other = answer.limit_row(limits.Row(harness="codex", limit_id="codex",
                                        window_minutes=60, label="60m", state="fresh",
                                        used_percent=5.0, resets_at=NOW + 60,
                                        observed_at=NOW), NOW)
    assert other["window"] == "60m"
