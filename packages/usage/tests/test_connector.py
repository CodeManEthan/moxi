"""usage's provider for the connector: `refresh_usage`'s answer, its limits part, today's
part and its text, and the provider over a fake host. Readings and index rows are written
by the test into its own `MOXI_HOME`; nothing reaches the network, turns' Codex pull or
the real stores."""

from __future__ import annotations

import datetime as dt
import os
from types import SimpleNamespace

import pytest

import moxi.store
from moxi.config import ConfigError
from moxi_sessions import api as sessions
from moxi_usage import limits, models, readings, reports, store
from moxi_usage.connector import answer
from moxi_usage.readings import Reading

from conftest import doc, write_config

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


#: One model at $1 a million input tokens, so a request's input in millions is its cost.
MODELS = {"m-flat": {"input": 1.0, "output": 1.0, "provider": "other"}}


@pytest.fixture(autouse=True)
def prices(monkeypatch):
    """The reports price with a table of the test's own."""
    table = models.Table(doc(MODELS))
    monkeypatch.setattr(models, "table", lambda *a, **kw: table)
    return table


def request(rid, ts, *, model="m-flat", input_tokens=1000, harness="claude"):
    return sessions.Request(harness=harness, request_id=rid, time=ts, model=model,
                            input_tokens=input_tokens, cache_read_input_tokens=0,
                            cache_creation_input_tokens=0,
                            cache_creation_1h_input_tokens=0, output_tokens=0)


def index_rows(found, *, path="/home/you/work/app/one.jsonl", harness="claude",
               session_id="s1", last_pass=NOW - 2, **fields):
    """One source's requests written as the pass writes them, and the last pass's time."""
    conn = store.open_index()
    try:
        rows = [store.request_row(r, lane=harness, path=path) for r in found]
        times = [r.ts for r in rows if r.ts is not None]
        touched: set[int] = set()
        with moxi.store.transaction(conn):
            file_id = store.upsert_file(
                conn, lane=harness, path=path, touched=touched, harness=harness, rank=0,
                kind="main", read_at=1.0, session_id=session_id, size=100,
                first_ts=min(times, default=None), last_ts=max(times, default=None),
                **fields)
            store.upsert_requests(conn, file_id, rows, touched=touched)
            store.claim(conn, touched)
            if last_pass is not None:
                store.set_meta(conn, store.META_LAST_PASS, repr(last_pass))
    finally:
        conn.close()


def example_index():
    """The worked example's day at UTC+02:00: $23.41 over 1812 requests, with one
    request of the day before, local time, that doesn't count."""
    start = at("2026-05-11T22:00:00")
    found = [request(f"r{n}", start + 3600 + n, input_tokens=10_000) for n in range(1811)]
    found.append(request("big", NOW - 600, input_tokens=5_300_000))
    found.append(request("yesterday", start - 60, input_tokens=9_000_000))
    index_rows(found)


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


# --- today's part ---------------------------------------------------------------------

def test_todays_cost_is_the_local_days_sum_with_its_bounds(env):
    example_index()
    today = answer.today_part(env, NOW, tz=PLUS_2)
    assert today == {
        "day": "2026-05-12", "utc_offset": "+02:00",
        "starts_at": "2026-05-11T22:00:00Z", "ends_at": "2026-05-12T22:00:00Z",
        "cost_usd": 23.41, "complete": True, "unpriced_tokens": 0, "requests": 1812,
        "index": {"state": "ok", "last_pass_at": "2026-05-12T14:19:58Z", "age_s": 2,
                  "pass": "not-needed"}}


def test_the_day_is_cut_in_the_machines_zone_by_default(env):
    today = answer.today_part(env, NOW)
    local = dt.datetime.fromtimestamp(NOW).astimezone()
    assert today["day"] == local.date().isoformat()
    assert today["utc_offset"] == answer.offset_text(local.utcoffset())


@pytest.mark.parametrize("age, done", [(600, "not-needed"), (601, "not-run")])
def test_with_no_pass_step_an_index_past_600_s_says_not_run(env, age, done):
    index_rows([request("r1", NOW - 60)], last_pass=NOW - age)
    index = answer.today_part(env, NOW, tz=PLUS_2)["index"]
    assert (index["age_s"], index["pass"]) == (age, done)


def test_a_pass_step_runs_before_the_read_on_a_readable_index_only(env):
    called = []

    def step(given_env, now):
        called.append((given_env, now))
        return "ran"

    assert answer.today_part(env, NOW, pass_step=step)["index"]["pass"] == "not-run"
    assert called == []
    index_rows([request("r1", NOW - 60)])
    assert answer.today_part(env, NOW, pass_step=step)["index"]["pass"] == "ran"
    assert called == [(env, NOW)]


def test_no_index_gives_none_and_builds_nothing(env):
    today = answer.today_part(env, NOW)
    assert (today["cost_usd"], today["requests"], today["complete"]) == (None, None, None)
    assert today["index"] == {"state": "none", "last_pass_at": None, "age_s": None,
                              "pass": "not-run"}
    assert not store.index_path(env).exists()


def test_no_request_today_gives_no_cost_and_none_used(env):
    index_rows([request("old", NOW - 3 * 86400)])
    today = answer.today_part(env, NOW, tz=PLUS_2)
    assert (today["cost_usd"], today["requests"], today["complete"]) == (None, 0, None)
    assert today["index"]["state"] == "ok"


def test_an_unpriced_model_makes_today_incomplete(env):
    index_rows([request("r1", NOW - 60, input_tokens=2_000_000),
                request("r2", NOW - 30, model="no-such-model", input_tokens=500)])
    today = answer.today_part(env, NOW, tz=PLUS_2)
    assert (today["cost_usd"], today["complete"], today["unpriced_tokens"],
            today["requests"]) == (2.0, False, 500, 2)


@pytest.mark.parametrize("version, state", [(-1, "old-version"), (999, "too-new")])
def test_an_index_another_usage_wrote_gives_its_state(env, version, state):
    index_rows([request("r1", NOW - 60)])
    conn = store.open_index()
    target = store.INDEX_VERSION - 1 if version < 0 else version
    conn.execute(f"PRAGMA user_version = {target}")
    conn.close()
    today = answer.today_part(env, NOW)
    assert today["index"]["state"] == state
    assert (today["cost_usd"], today["index"]["pass"]) == (None, "not-run")


def test_a_daily_read_that_raises_gives_read_failed(env, monkeypatch, caplog):
    index_rows([request("r1", NOW - 60)])

    def broken(*_a, **_kw):
        raise RuntimeError("/home/you/work/app is gone")

    monkeypatch.setattr(reports, "read", broken)
    today = answer.today_part(env, NOW)
    assert today["index"]["state"] == "read-failed" and today["cost_usd"] is None
    assert "could not be read" in caplog.text
