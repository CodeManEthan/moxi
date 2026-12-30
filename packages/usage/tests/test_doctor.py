"""usage's doctor rows: models, the index, usage points, turns, and plan windows.

Every root is in the test's tmp; ``now`` is an argument.
"""

import calendar
import datetime as dt
import json
import shutil
import sqlite3
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string

import moxi.store
from moxi import modules, times
from moxi.paths import Layout
from moxi_sessions import api as sessions
from moxi_usage import doctor, index, models, notices, readings, store

from conftest import doc, write_config

ClaudeTranscript = sessions.testing.ClaudeTranscript
CodexRollout = sessions.testing.CodexRollout
token_usage = sessions.testing.token_usage
usage = sessions.testing.usage
write_imports = sessions.testing.write_imports

DAY = 86400.0
NOW = 1793400000.0                  # 2026-10-30 22:40 UTC
SESSION = "0190b000-0000-7000-8000-0000000000d1"
THREAD_A = "0190c000-0000-7000-8000-00000000d0a1"
THREAD_B = "0190c000-0000-7000-8000-00000000d0b2"
#: The fix of a row whose config can't be read, and of one whose store a newer usage wrote.
CONFIG_WORDS = "Show usage's settings to find what is wrong, then correct it"
CONFIG_LINE = "moxi config usage"
UPGRADE_WORDS = "Upgrade moxi-usage to the version that wrote it"
INDEX_LINE = "moxi usage index"
PRICES_LINE = "moxi usage prices update"


def row(name, *, now=NOW):
    [found] = [r for r in doctor.rows(now=now) if r.name == name]
    return found


def date_epoch(text):
    return float(calendar.timegm(dt.date.fromisoformat(text).timetuple()))


def run_pass(now=NOW):
    return index.pass_(now=now, projects=None, readings=None, workers=1)


def transcript(root, session=SESSION):
    t = ClaudeTranscript(Path(root), session_id=session, start=NOW - 3600)
    t.user("go")
    t.assistant("ok", usage=usage(output=11))
    t.write()
    return t


def rollout(thread, **kw):
    r = CodexRollout(Path(sessions.root("codex")), thread_id=thread, start=NOW - 3600, **kw)
    r.turn()
    r.user("go")
    r.request(token_usage(output=7), response_id=f"resp_{thread[-4:]}")
    r.turn_end()
    r.write()
    return r


# --- every row ---------------------------------------------------------------------------

def test_the_rows_come_in_order_and_each_is_usages():
    found = list(doctor.rows(now=NOW))
    assert [r.name for r in found] == ["store", "accounts", "models.snapshot",
                                       "models.unpriced", "index", "codex.imports",
                                       "points", "marks", "turns", "notices", "windows"]
    assert {r.module for r in found} == {"usage"}


def test_the_points_row_says_what_evidence_there_is_without_a_bundle():
    write_config('[[usage_account]]\nid = "work"\nname = "Work"\nharness = "codex"\n'
                 'home = "default"\nplan = { tier = "Team", windows = ['
                 '{ id = "codex", name = "5h", minutes = 300 }] }\n')
    found = row("points")
    assert found.state == "ok"
    assert found.detail.startswith("1 of 8 accounts have complete plans, 3 have no usage "
                                   "reader; 0 attributed requests and 0 attributed window "
                                   "readings")
    assert "5 complete intervals and 3 percentage points of movement" in found.detail
    assert "bundle" not in found.detail


def write_requests(conn, path, keys, **fields):
    """One source's file row, its requests by key, and the claim step for them."""
    touched = set()
    with moxi.store.transaction(conn):
        file_id = store.upsert_file(
            conn, lane="claude", path=path, touched=touched,
            **{"harness": "claude", "rank": 0, "kind": "main", "read_at": 1.0, **fields})
        store.upsert_requests(conn, file_id, [
            store.RequestRow(key=key, seq=key, ts=100.0, model="m", response_model=None,
                             provider=None, input=10, cache_read=0, cache_write=0,
                             cache_write_1h=0, output=5, reasoning=None,
                             service_tier=None, speed=None, harness_cost=None,
                             sidechain=0, synthetic=0, turn_id=None, agent_id=None,
                             unknown=None) for key in keys], touched=touched)
        store.claim(conn, touched)


def attributed_requests():
    return int(row("points").detail.split("; ")[1].split(" attributed requests")[0])


def test_the_points_row_counts_each_request_an_account_holds_the_claim_of_once():
    conn = store.open_index()
    try:
        write_requests(conn, "/none.jsonl", [1, 2, 3], first_ts=1.0)
        assert attributed_requests() == 0
        write_requests(conn, "/later-copy.jsonl", [2, 3], first_ts=9.0,
                       usage_account_id="work")
        assert attributed_requests() == 0       # accounts there, and no claim of theirs
        write_requests(conn, "/own.jsonl", [4, 5, 6], first_ts=2.0,
                       usage_account_id="work")
        write_requests(conn, "/own-copy.jsonl", [5, 6, 7], first_ts=3.0,
                       usage_account_id="home")
        assert attributed_requests() == 4
        assert conn.execute("SELECT count(*) FROM claimed "
                            "WHERE usage_account_id IS NOT NULL").fetchone()[0] == 4
    finally:
        conn.close()


def test_the_points_row_stops_counting_at_its_limit_and_says_over(monkeypatch):
    conn = store.open_index()
    try:
        write_requests(conn, "/own.jsonl", [1, 2, 3], first_ts=1.0,
                       usage_account_id="work")
    finally:
        conn.close()
    monkeypatch.setattr(doctor, "ATTRIBUTED_MAX", 3)
    assert "; 3 attributed requests" in row("points").detail
    monkeypatch.setattr(doctor, "ATTRIBUTED_MAX", 2)
    assert "; over 2 attributed requests" in row("points").detail


def test_the_points_row_reads_neither_the_claimed_view_nor_the_won_index(monkeypatch):
    store.open_index().close()
    opened, statements = doctor.open_index, []

    def traced(env=None):
        found = opened(env)
        found.conn.set_trace_callback(statements.append)
        return found

    monkeypatch.setattr(doctor, "open_index", traced)
    row("points")

    [counted] = [one for one in statements if "usage_account_id IS NOT NULL" in one]
    conn = store.open_index()
    try:
        steps = [found[3] for found in conn.execute(f"EXPLAIN QUERY PLAN {counted}")]
    finally:
        conn.close()
    assert [step for step in steps if step.startswith("SEARCH")] == [
        "SEARCH f USING COVERING INDEX files_usage_account (usage_account_id>?)",
        "SEARCH r USING PRIMARY KEY (file_id=?)"]


def test_the_rows_write_nothing():
    list(doctor.rows(now=NOW))
    assert not store.index_path().exists()
    assert not models.snapshot_path().exists()
    assert not readings.path().exists()


def test_the_store_row_warns_when_launcher_observed_another_store(monkeypatch):
    observed = SimpleNamespace(usage_state_home=lambda **kwargs: "/state/queue")
    loaded = SimpleNamespace(state=modules.PRESENT, api=observed)
    monkeypatch.setattr(modules, "load", lambda *args, **kwargs: loaded)
    found = doctor.store_row()
    assert (found.state, found.name) == ("warn", "store")
    assert "/state/queue" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "Usage and the launcher's queue keep usage's records in different folders",
        "Remove MOXI_USAGE_STATE_HOME from the launcher service's environment and from "
        "the relaunch environment", None)
    assert found.fix == found.fix_words


# --- windows -----------------------------------------------------------------------------

_UNREAD = ("no readings store yet. "
           "claude 5h: not read in the last 8 days; "
           "claude 7d: not read in the last 8 days; "
           "codex 5h: not read in the last 8 days; "
           "codex 7d: not read in the last 8 days; "
           "muse 7d: not read in the last 8 days; "
           "grok 7d: not read in the last 8 days; "
           "antigravity 5h: not read in the last 8 days; "
           "antigravity 7d: not read in the last 8 days")


def _keep(*found):
    conn = readings.open_store()
    try:
        readings.store(conn, found, now=NOW, days=8)
    finally:
        conn.close()


def _reading(harness, limit_id, minutes, observed):
    slot = {300: "five_hour", 10080: "seven_day"}.get(minutes, "slot")
    return readings.Reading(harness, limit_id, minutes, slot, 10.0, NOW + 3600, observed,
                            "session-usage", "s1")


def test_no_readings_store_names_every_main_window_and_creates_nothing():
    found = row("windows")
    assert found.state == "ok" and found.detail == _UNREAD
    assert found.fix is None
    assert not readings.path().exists()


def test_the_history_cap_comes_from_limits_history_days():
    write_config("[limits]\nhistory_days = 3\n")
    found = row("windows")
    assert found.state == "ok"
    assert found.detail.startswith("no readings store yet. ")
    assert "not read in the last 3 days" in found.detail
    assert "8 days" not in found.detail


def test_a_config_that_cannot_be_read_warns_and_creates_no_store():
    write_config("[limits\n")
    found = row("windows")
    assert found.state == "warn" and "cannot be read" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "Usage's settings cannot be read, so which limit windows were read is unknown",
        CONFIG_WORDS, CONFIG_LINE)
    assert not readings.path().exists()


def test_one_main_window_read_leaves_the_others_named_and_is_ok():
    # a harness the user does not run, or a window the account never reports, is
    # named in the detail and is no fault
    _keep(_reading("claude", "plan", 300, NOW - 60))
    found = row("windows")
    assert found.state == "ok"
    assert found.detail == (
        "claude 5h: read; "
        "claude 7d: not read in the last 8 days; "
        "codex 5h: not read in the last 8 days; "
        "codex 7d: not read in the last 8 days; "
        "muse 7d: not read in the last 8 days; "
        "grok 7d: not read in the last 8 days; "
        "antigravity 5h: not read in the last 8 days; "
        "antigravity 7d: not read in the last 8 days")


def test_direct_claude_answers_count_as_windows_read_within_the_history_cap():
    conn = readings.open_store()
    try:
        assert readings.keep_claude_answer(conn, "claude", [
            readings.Reading("claude", "plan", 300, "five_hour", None, None,
                             NOW - 60, readings.CLAUDE_USAGE),
            readings.Reading("claude", "plan", 10080, "seven_day", 40, NOW + DAY,
                             NOW - 60, readings.CLAUDE_USAGE),
        ]) == 2
    finally:
        conn.close()
    found = doctor.windows_row(now=NOW)
    assert found.state == "ok"
    assert found.detail.startswith("claude 5h: read; claude 7d: read; ")
    old = doctor.windows_row(now=NOW + 8 * DAY)
    assert old.detail.startswith("claude 5h: not read in the last 8 days; "
                                 "claude 7d: not read in the last 8 days; ")


def test_every_main_window_read_is_ok():
    _keep(_reading("claude", "plan", 300, NOW - 60),
          _reading("claude", "plan", 10080, NOW - 60),
          _reading("codex", "codex", 300, NOW - 60),
          _reading("codex", "codex", 10080, NOW - 60),
          _reading("muse", "allowance", 10080, NOW - 60),
          _reading("grok", "credits", 10080, NOW - 60),
          _reading("antigravity", "gemini", 300, NOW - 60),
          _reading("antigravity", "gemini", 10080, NOW - 60))
    found = row("windows")
    assert found.state == "ok"
    assert found.detail == ("claude 5h: read; claude 7d: read; "
                            "codex 5h: read; codex 7d: read; muse 7d: read; grok 7d: read; "
                            "antigravity 5h: read; antigravity 7d: read")


def test_a_scoped_reading_does_not_count_as_the_main_window():
    _keep(_reading("claude", "opus", 10080, NOW - 60))
    found = row("windows")
    assert "claude 7d: not read in the last 8 days" in found.detail
    assert "claude 5h: not read in the last 8 days" in found.detail


def test_a_reading_older_than_the_history_is_not_read():
    import moxi.store

    _keep(_reading("claude", "plan", 10080, NOW - 60))
    conn = moxi.store.connect(readings.path(), create=False)
    try:
        with moxi.store.transaction(conn):
            conn.execute(
                "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
                "used_percent, resets_at, observed_at, source) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("claude", "plan", 300, "five_hour", 10.0, NOW, NOW - 9 * DAY,
                 "session-usage"))
    finally:
        conn.close()
    found = row("windows")
    assert "claude 5h: not read in the last 8 days" in found.detail
    assert "claude 7d: read" in found.detail
    conn = moxi.store.connect(readings.path(), create=False)
    try:
        count = conn.execute("SELECT count(*) FROM readings").fetchone()[0]
    finally:
        conn.close()
    assert count == 2


def test_a_readings_store_newer_than_this_usage_does_not_guess():
    import moxi.store

    _keep(_reading("claude", "plan", 300, NOW - 60))
    conn = moxi.store.connect(readings.path(), create=False)
    try:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    finally:
        conn.close()
    found = row("windows")
    assert found.state == "warn" and "newer" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "The readings store was written by a newer usage, so which limit windows were "
        "read is unknown", UPGRADE_WORDS, None)
    assert "claude" not in found.detail


def test_an_older_readings_store_still_says_which_windows_were_read():
    import moxi.store

    path = readings.path()
    conn = moxi.store.connect(path)
    try:
        moxi.store.migrate(conn, readings.STEPS[:1])
        with moxi.store.transaction(conn):
            conn.execute(
                "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
                "used_percent, resets_at, observed_at, source) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("claude", "plan", 300, "five_hour", 10.0, NOW + 3600, NOW - 60,
                 "session-usage"))
    finally:
        conn.close()
    found = row("windows")
    assert found.state == "ok" and "claude 5h: read" in found.detail
    assert "claude 7d: not read in the last 8 days" in found.detail
    conn = moxi.store.connect(path, create=False)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        names = [item[1] for item in conn.execute("PRAGMA table_info(readings)")]
    finally:
        conn.close()
    assert "seen_at" not in names


def test_a_readings_file_that_cannot_be_opened_warns():
    path = readings.path()
    path.parent.mkdir(parents=True)
    path.write_text("not a database")
    found = row("windows")
    assert found.state == "warn"
    assert "cannot be opened" in found.detail or "cannot be read" in found.detail
    assert found.problem in (
        "The readings store cannot be opened, so which limit windows were read is unknown",
        "The readings store cannot be read, so which limit windows were read is unknown")
    assert (found.fix_words, found.fix_command, found.fix) == (None, None, None)


@pytest.mark.parametrize("how", ["opened", "read", "columns"])
def test_each_readings_store_fault_says_the_windows_read_are_unknown(monkeypatch, how):
    path = readings.path()
    path.parent.mkdir(parents=True)
    if how == "columns":
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE readings (harness TEXT)")
        conn.commit()
        conn.close()
    else:
        path.write_text("")

        def connect(*_args, **_kwargs):
            if how == "opened":
                raise sqlite3.OperationalError("unable to open database file")
            return SimpleNamespace(execute=_failing, close=lambda: None)

        monkeypatch.setattr(moxi.store, "connect", connect)
    found = row("windows")
    said = {"opened": "The readings store cannot be opened",
            "read": "The readings store cannot be read",
            "columns": "The readings store lacks what a window reading needs"}[how]
    assert found.state == "warn"
    assert found.problem == f"{said}, so which limit windows were read is unknown"
    assert (found.fix_words, found.fix_command, found.fix) == (None, None, None)


def _failing(*_args, **_kwargs):
    raise sqlite3.DatabaseError("file is not a database")


# --- models.snapshot ---------------------------------------------------------------------

def test_the_shipped_table_inside_its_age_is_ok():
    shipped = date_epoch(models.shipped()["snapshot"]["date"])
    found = row("models.snapshot", now=shipped + 10 * DAY)
    assert found.state == "ok"
    assert "the shipped table" in found.detail and "10 days old" in found.detail


def test_a_table_past_max_age_days_warns_with_the_update_as_its_fix():
    shipped = date_epoch(models.shipped()["snapshot"]["date"])
    found = row("models.snapshot", now=shipped + 121 * DAY)
    assert found.state == "warn" and "121 days old" in found.detail
    assert "prices.max_age_days (120)" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "The price table in use is older than usage allows, so its prices may be out of "
        "date", "Fetch the newest price table", PRICES_LINE)
    write_config("[prices]\nmax_age_days = 200\n")
    assert row("models.snapshot", now=shipped + 121 * DAY).state == "ok"


def test_the_snapshot_layer_dates_the_table_when_there_is_one():
    path = models.snapshot_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(doc({"m": {"input": 1.0, "output": 2.0}}, date="2026-05-01")))
    found = row("models.snapshot")
    assert found.state == "warn" and "prices update` wrote, of 2026-05-01" in found.detail


def test_a_snapshot_that_cannot_be_read_warns():
    path = models.snapshot_path()
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    found = row("models.snapshot")
    assert found.state == "warn" and "the shipped table rules" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "The saved price table cannot be read, so the shipped one is used",
        "Fetch the price table again", PRICES_LINE)


def test_a_table_with_no_date_says_its_age_is_unknown():
    table = SimpleNamespace(problems=[], dates={}, effective_date=None)
    found = doctor.snapshot_row(table, 120, now=NOW)
    assert found.state == "warn" and "carries no date" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "The price table in use carries no date, so how old its prices are is unknown",
        "Fetch the newest price table", PRICES_LINE)


def test_a_config_that_cannot_be_read_warns_on_both_model_rows():
    write_config("[prices\n")
    said = {"models.snapshot": "how old the price table is is unknown",
            "models.unpriced": "which models lack a price is unknown"}
    for name in ("models.snapshot", "models.unpriced"):
        found = row(name)
        assert found.state == "warn" and "config cannot be read" in found.detail
        assert (found.problem, found.fix_words, found.fix_command) == (
            f"Usage's settings cannot be read, so {said[name]}", CONFIG_WORDS, CONFIG_LINE)


@pytest.mark.parametrize("name, said", [
    ("accounts", "the accounts it counts are unknown"),
    ("points", "the accounts' plans and evidence are unknown"),
    ("marks", "no old marks were cleared"),
    ("notices", "whether limit notices are sent is unknown"),
])
def test_a_config_that_cannot_be_read_says_what_each_row_cannot_tell(name, said):
    write_config("[prices\n")
    found = row(name)
    assert found.state == "warn"
    assert (found.problem, found.fix_words, found.fix_command) == (
        f"Usage's settings cannot be read, so {said}", CONFIG_WORDS, CONFIG_LINE)


# --- models.unpriced ---------------------------------------------------------------------

def put_requests(*requests):
    """One source holding `requests`, as the pass writes it."""
    conn = store.open_index()
    try:
        rows = [store.request_row(r, lane="claude", path="/p/a.jsonl") for r in requests]
        touched: set[int] = set()
        with moxi.store.transaction(conn):
            file_id = store.upsert_file(conn, lane="claude", path="/p/a.jsonl",
                                        touched=touched, harness="claude", rank=0,
                                        kind="main", read_at=1.0, session_id="s1",
                                        first_ts=min(r.ts for r in rows))
            store.upsert_requests(conn, file_id, rows, touched=touched)
            store.claim(conn, touched)
    finally:
        conn.close()


def request(rid, model, *, ts=NOW - DAY, synthetic=False):
    return sessions.Request(harness="claude", request_id=rid, time=ts, model=model,
                            input_tokens=10, output_tokens=5, synthetic=synthetic)


def test_with_no_index_no_model_is_named():
    found = row("models.unpriced")
    assert found.state == "ok" and "no token index yet" in found.detail


def test_models_seen_lately_with_no_price_or_no_window_are_named():
    write_config('[[model]]\nid = "priced-1"\ninput = 1.0\noutput = 2.0\nwindow = 1000\n'
                 'cache_read = 0.1\n'
                 '[[model]]\nid = "nowindow-1"\ninput = 1.0\noutput = 2.0\ncache_read = 0.1\n')
    put_requests(request("r1", "priced-1"), request("r2", "nowindow-1"),
                 request("r3", "mystery-1"), request("r4", "mystery-1"),
                 request("r5", "long-ago-1", ts=NOW - 40 * DAY),
                 request("r6", "<synthetic>", synthetic=True))
    found = row("models.unpriced")
    assert found.state == "warn" and "2 of the models seen in the last 30 days" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "Some models in use lack a fact in the price table, so some figures are estimated "
        "or unknown", "Fetch the newest price table", PRICES_LINE)
    assert ("mystery-1 (no price, no window; marks estimated from standing ratios), "
            "nowindow-1 (no window)") in found.detail
    assert "priced-1" not in found.detail and "long-ago-1" not in found.detail
    assert "synthetic" not in found.detail


def test_every_model_seen_known_is_ok():
    write_config('[[model]]\nid = "priced-1"\ninput = 1.0\noutput = 2.0\nwindow = 1000\n'
                 'cache_read = 0.1\n')
    put_requests(request("r1", "priced-1"))
    found = row("models.unpriced")
    assert found.state == "ok" and (
        "(1) has a price, a cache-read price and a window") in found.detail


# --- models.unpriced: estimated marks and what lacking a fact costs ------------------------

#: The date of NOW, UTC, and three days before it.
TODAY, OLD = "2026-10-30", "2026-10-27"
FULL = {"input": 1.0, "output": 2.0, "cache_read": 0.1, "window": 1000}
UPDATE = "For the real numbers run moxi usage prices update."


@pytest.fixture()
def own_table(monkeypatch):
    """A shipped table of the test's own: acme-coder-1 priced in full, a row lacking its
    cache-read price, one lacking its window, one with an input price of 0 and no window,
    one priced only under the acme prefix, and one whose cache-read price is its
    provider's default."""
    monkeypatch.setattr(models, "_shipped", doc({
        "acme-coder-1": FULL,
        "acme-nocache-1": {"input": 1.0, "output": 2.0, "window": 1000},
        "acme-nowindow-1": {"input": 1.0, "output": 2.0, "cache_read": 0.1},
        "acme-free-1": {"input": 0.0, "output": 0.0},
        "acme/acme-coder-3": FULL,
        "beta-default-1": {"input": 1.0, "output": 2.0, "window": 1000, "provider": "beta"},
    }, defaults={"beta": {"cache_read": 0.1}}))
    monkeypatch.setattr(models, "_cached", None)


def provided(rid, model, provider):
    return sessions.Request(harness="claude", request_id=rid, time=NOW - DAY, model=model,
                            provider=provider, input_tokens=10, output_tokens=5)


def put_snapshot(date):
    path = models.snapshot_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc({"other-model-1": FULL}, date=date)))


def test_each_missing_fact_is_named_with_the_basis_its_marks_would_go_by(own_table):
    put_requests(request("r1", "acme-coder-1"), request("r2", "acme-coder-2"),
                 request("r3", "acme-nocache-1"), request("r4", "acme-nowindow-1"),
                 request("r5", "acme-nobody-9"))
    found = row("models.unpriced")
    assert found.state == "warn"
    assert (found.problem, found.fix_words, found.fix_command) == (
        "Some models in use lack a fact in the price table, so some figures are estimated "
        "or unknown", "Fetch the newest price table", PRICES_LINE)
    assert found.detail == (
        "4 of the models seen in the last 30 days lack a fact: "
        "acme-coder-2 (no price, no window; marks estimated from acme-coder-1), "
        "acme-nobody-9 (no price, no window; marks estimated from standing ratios), "
        "acme-nocache-1 (no cache-read price; marks estimated from standing ratios), "
        "acme-nowindow-1 (no window). "
        "Those with no price have an unknown cost: their tokens are counted as unpriced. "
        "Those with no cache-read price at all are counted as unpriced in any cost that "
        f"holds their cache reads. {UPDATE}")


def test_a_model_lacking_only_its_cache_read_price_or_window_is_not_said_unpriced(own_table):
    put_requests(request("r1", "acme-nowindow-1"), request("r2", "beta-default-1"))
    found = row("models.unpriced")
    assert found.state == "warn"
    assert found.detail == (
        "2 of the models seen in the last 30 days lack a fact: "
        "acme-nowindow-1 (no window), "
        "beta-default-1 (no cache-read price; marks estimated from standing ratios). "
        "Those whose cache-read price is their provider's default have their cache reads "
        f"priced at it. {UPDATE}")
    assert "counted as unpriced" not in found.detail


def test_a_model_with_an_input_price_of_0_or_priced_under_its_provider_is_left_out(
        own_table):
    put_requests(request("r1", "acme-free-1"), provided("r2", "acme-coder-3", "acme"),
                 request("r3", "acme-coder-1"))
    found = row("models.unpriced")
    assert found.state == "ok"
    assert found.detail == ("every model seen in the last 30 days (3) has a price, a "
                            "cache-read price and a window")


def test_a_model_priced_only_under_another_provider_is_named(own_table):
    put_requests(provided("r1", "acme-coder-3", "other"))
    found = row("models.unpriced")
    assert found.state == "warn" and "acme-coder-3 (no price, no window; marks estimated " \
        "from acme-coder-1)" in found.detail


@pytest.mark.parametrize("date,fresh", [(TODAY, True), (OLD, False)])
def test_how_the_real_numbers_get_in_is_said_once_for_several_models(own_table, date,
                                                                      fresh):
    put_snapshot(date)
    put_requests(request("r1", "acme-coder-2"), request("r2", "acme-nobody-9"))
    found = row("models.unpriced")
    config = Layout("usage").config_file()
    if fresh:
        said = (f"The price table of {date} lacks them too: add a [[model]] row for each to "
                f"{config} with id, input, output, cache_read and window.")
        assert (found.fix_words, found.fix_command) == (
            "Add a [[model]] row for each to usage's settings, since the price table "
            "fetched lately lacks them too", CONFIG_LINE)
    else:
        said = UPDATE
        assert (found.fix_words, found.fix_command) == ("Fetch the newest price table",
                                                        PRICES_LINE)
    assert found.problem == ("Some models in use lack a fact in the price table, so some "
                             "figures are estimated or unknown")
    assert found.detail.endswith(said) and found.detail.count(said) == 1
    assert found.detail.count("[[model]]") == (1 if fresh else 0)


def test_one_model_with_a_fresh_snapshot_is_told_the_row_for_it(own_table):
    put_snapshot(TODAY)
    put_requests(request("r1", "acme-coder-2"))
    found = row("models.unpriced")
    config = Layout("usage").config_file()
    assert found.detail.endswith(
        f"The price table of {TODAY} lacks it too: add a [[model]] row to {config} with "
        "id, input, output, cache_read and window.")
    assert (found.problem, found.fix_words, found.fix_command) == (
        "A model in use lacks a fact in the price table, so some of its figures are "
        "estimated or unknown",
        "Add a [[model]] row for it to usage's settings, since the price table fetched "
        "lately lacks it too", CONFIG_LINE)



def test_the_models_row_dates_the_oldest_request_within_the_cap(own_table):
    oldest_at = NOW - 2 * DAY
    conn = store.open_index()
    try:
        insert = ("INSERT INTO requests (file_id, key, seq, ts, model, sidechain, synthetic, won)"
                  " VALUES (?, ?, ?, ?, ?, 0, 0, 1)")
        with moxi.store.transaction(conn):
            file_id = store.upsert_file(conn, lane="claude", path="/p/a.jsonl", touched=set(),
                                        harness="claude", rank=0, kind="main", read_at=NOW)
            conn.executemany(insert, ((file_id, seq, seq, oldest_at + seq, "acme-coder-1")
                                      for seq in range(100_000)))
        priced = "(1) has a price, a cache-read price and a window"
        assert row("models.unpriced").detail == f"every model seen in the last 30 days {priced}"

        conn.execute(insert, (file_id, 100_000, 100_000, oldest_at - DAY, "older-1"))
        assert row("models.unpriced").detail == (
            f"every model seen in the newest 100,000 requests since {times.moment(oldest_at)} "
            f"{priced}")
    finally:
        conn.close()


# --- index -------------------------------------------------------------------------------

def test_no_index_yet_is_ok_and_says_how_it_is_built():
    found = row("index")
    assert found.state == "ok" and "no token index yet" in found.detail


def test_an_index_after_a_pass_gives_the_last_pass_and_its_counts():
    transcript(sessions.root("claude"))
    run_pass()
    found = row("index", now=NOW + 3 * 3600)
    assert found.state == "ok"
    assert found.detail.startswith("last pass 2026-10-30 ")
    assert " (3h ago): " in found.detail and " UTC " not in found.detail
    assert "1 request in 1 file over 8 lanes, 0 copies counted once" in found.detail


def test_an_index_older_than_a_week_warns():
    transcript(sessions.root("claude"))
    run_pass()
    found = row("index", now=NOW + 8 * DAY)
    assert found.state == "warn" and "the last pass is 8 days ago" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "The token index has not been brought up to date for over a week, so recent "
        "tokens may be missing", "Index the sessions again", INDEX_LINE)


def test_an_offline_archive_lane_and_its_held_rows_are_named(tmp_path):
    drive = tmp_path / "drive"
    transcript(drive / "projects", "0190b000-0000-7000-8000-0000000000d2")
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(drive)}\nid = "old"\n')
    run_pass()
    assert row("index").state == "ok"
    shutil.rmtree(drive)                                  # the drive unplugged
    run_pass()
    found = row("index")
    assert found.state == "warn"
    assert "archive:old was offline on the last pass" in found.detail
    assert "archive:old holds 1 row: archive:old could not be listed" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "An archive folder did not answer on the last pass, so its sessions' counts are "
        "from before",
        "Make each archive folder answer, for example by connecting its drive, and make "
        "each source the detail names readable, then index the sessions again", INDEX_LINE)


def lane(name, *, state="online", held=0, reasons=None):
    return {"lane": name, "state": state, "files": 1, "held": held,
            "held_reasons": reasons or {}}


@pytest.mark.parametrize("lanes, last, problem, words", [
    ([lane("claude", held=2, reasons={"could not be read": 2})], NOW,
     "Some sessions could not be read on the last pass, so their counts are from an "
     "earlier pass",
     "Make each source the detail names readable, then index the sessions again"),
    ([lane("archive:a", state="offline"), lane("archive:b", state="offline")], NOW,
     "Some archive folders did not answer on the last pass, so their sessions' counts "
     "are from before",
     "Make each archive folder answer, for example by connecting its drive, then index "
     "the sessions again"),
    ([lane("claude")], None,
     "No pass over the sessions has finished, so the token counts may be short",
     "Index the sessions again"),
    ([lane("claude", held=1, reasons={"could not be read": 1})], None,
     "The token index may be incomplete or out of date",
     "Make each source the detail names readable, then index the sessions again"),
    ([lane("archive:a", state="offline")], NOW - 9 * DAY,
     "The token index may be incomplete or out of date",
     "Make each archive folder answer, for example by connecting its drive, then index "
     "the sessions again"),
])
def test_each_fault_of_the_index_has_its_sentence_and_several_have_one(
        monkeypatch, lanes, last, problem, words):
    from moxi_usage import reports

    status = SimpleNamespace(rows=lanes, total={"last_pass": last, "files": 1, "lanes": 1,
                                                "excluded": 0})
    monkeypatch.setattr(reports, "status", lambda conn, brief: status)
    run_pass()
    found = doctor.open_index()
    try:
        got = doctor.index_row(found, now=NOW)
    finally:
        found.close()
    assert got.state == "warn"
    assert (got.problem, got.fix_words, got.fix_command) == (problem, words, INDEX_LINE)


def test_an_index_newer_than_this_usage_warns_and_is_not_read():
    run_pass()
    conn = store.connect()
    try:
        conn.execute(f"PRAGMA user_version = {store.INDEX_VERSION + 1}")
    finally:
        conn.close()
    said = {"index": "whether its counts are up to date is unknown",
            "codex.imports": "whether Codex rollouts are counted twice is unknown",
            "models.unpriced": "which models lack a price is unknown"}
    for name in ("index", "codex.imports", "models.unpriced"):
        found = row(name)
        assert found.state == "warn" and "newer than this usage's" in found.detail
        assert (found.problem, found.fix_words, found.fix_command) == (
            f"The token index was written by a newer usage, so {said[name]}",
            UPGRADE_WORDS, None)


@pytest.mark.parametrize("how", ["older", "unopened"])
def test_an_older_or_unopened_index_says_what_each_row_cannot_tell(monkeypatch, how):
    run_pass()
    if how == "older":
        conn = store.connect()
        try:
            conn.execute(f"PRAGMA user_version = {store.INDEX_VERSION - 1}")
        finally:
            conn.close()
    else:
        def refused(**_kwargs):
            raise sqlite3.OperationalError("unable to open database file")

        monkeypatch.setattr(store, "connect", refused)
    said = {"index": "whether its counts are up to date is unknown",
            "codex.imports": "whether Codex rollouts are counted twice is unknown",
            "models.unpriced": "which models lack a price is unknown"}
    for name in ("index", "codex.imports", "models.unpriced"):
        found = row(name)
        assert found.state == "warn"
        if how == "older":
            assert (found.problem, found.fix_words, found.fix_command) == (
                f"The token index is from an older usage, so {said[name]}",
                "Bring the token index up to this usage", INDEX_LINE)
        else:
            assert (found.problem, found.fix_words, found.fix_command, found.fix) == (
                f"The token index cannot be opened, so {said[name]}", None, None, None)


def test_an_index_that_cannot_be_read_says_what_each_row_cannot_tell(monkeypatch):
    from moxi_usage import reports

    def broken(*_args, **_kwargs):
        raise sqlite3.DatabaseError("database disk image is malformed")

    monkeypatch.setattr(reports, "status", broken)
    rollout(THREAD_A)
    run_pass()
    for name, said in (("index", "whether its counts are up to date is unknown"),
                       ("codex.imports",
                        "whether Codex rollouts are counted twice is unknown")):
        found = row(name)
        assert found.state == "warn" and "cannot be read" in found.detail
        assert (found.problem, found.fix_words, found.fix_command) == (
            f"The token index cannot be read, so {said}", "Index the sessions again",
            INDEX_LINE)


# --- codex.imports -----------------------------------------------------------------------

def test_no_codex_here_is_off():
    transcript(sessions.root("claude"))
    run_pass()
    found = row("codex.imports")
    assert found.state == "off" and "no Codex rollouts" in found.detail


def test_no_imports_file_is_ok_nothing_was_imported():
    rollout(THREAD_A)
    run_pass()
    found = row("codex.imports")
    assert found.state == "ok" and "nothing was imported" in found.detail


def test_rollouts_left_out_by_the_imports_file_are_counted_in_the_row():
    rollout(THREAD_A)
    rollout(THREAD_B)
    write_imports(sessions.root("codex"), [THREAD_B])
    run_pass()
    found = row("codex.imports")
    assert found.state == "ok" and found.detail.startswith("1 rollout left out")


def test_an_unreadable_imports_file_warns_of_a_double_count():
    rollout(THREAD_A)
    write_imports(sessions.root("codex"), text="{not json")
    run_pass()
    found = row("codex.imports")
    assert found.state == "warn"
    assert "could not read Codex's imports file" in found.detail
    assert "counted twice" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "Codex's imports file could not be read, so an imported rollout may be counted "
        "twice", "Make Codex's imports file readable, then index the sessions again",
        INDEX_LINE)


def test_an_unreadable_imports_file_and_the_originator_alone_say_both_with_no_fix():
    rollout(THREAD_A, originator="Codex Desktop")
    write_imports(sessions.root("codex"), text="{not json")
    run_pass()
    found = row("codex.imports")
    assert found.state == "warn"
    assert "could not read Codex's imports file" in found.detail
    assert "whose only import mark is the desktop app's" in found.detail
    assert (found.problem, found.fix_words, found.fix_command, found.fix) == (
        "Some Codex rollouts may be counted twice, for the two reasons the detail gives",
        None, None, None)


def test_rollouts_with_the_desktop_originator_alone_are_counted_and_named():
    rollout(THREAD_A, originator="Codex Desktop")
    rollout(THREAD_B, originator="Codex Desktop")
    run_pass()
    found = row("codex.imports")
    assert found.state == "warn"
    assert "counted 2 rollouts whose only import mark is the desktop app's" in found.detail
    assert (found.problem, found.fix_words, found.fix_command, found.fix) == (
        "Some Codex rollouts carry only the desktop app's import mark, so they may be "
        "counted twice", None, None, None)
    rollout(THREAD_B)
    run_pass()
    found = row("codex.imports")
    assert found.problem == ("A Codex rollout carries only the desktop app's import mark, "
                             "so it may be counted twice")


# --- turns -------------------------------------------------------------------------------

def test_without_turns_the_row_is_off_and_says_what_needs_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "moxi_turns", None)
    assert not modules.available("turns")
    found = row("turns")
    assert found.state == "off" and found.needs == "turns"
    assert found.detail == ("turns is not installed: Claude session limit reports, "
                            "Codex limits from the app-server, the warn-at mark, the worker "
                            "ceiling and the stop need turns")


def test_with_turns_the_row_is_ok_and_names_what_usage_registers(monkeypatch):
    monkeypatch.setattr(modules, "available", lambda name: name == "turns")
    found = row("turns")
    assert found.state == "ok" and found.needs is None
    assert found.detail == (
        "turns is installed; usage registers after-tool (the warn-at mark, with its "
        "floor), prompt (the lines still waiting for the session), turn (a turn's end, "
        "for the crossing's reminder), gone (forgetting a "
        "session's fired marks), usage (Claude session limit reports), "
        "codex_limits (Codex limits from the app-server), and the guards usage.ceiling "
        "(the worker ceiling, off until turned on) and usage.stop (the stop, on in a "
        "session whose launch set a stop mark)")


# --- marks -------------------------------------------------------------------------------

def test_the_marks_row_sweeps_old_files_and_counts():
    import os

    from moxi_usage import mark

    marks_dir = mark.state_dir()
    marks_dir.mkdir(parents=True)
    for name, age in (("claude-old.json", 8), ("claude-old.json.lock", 8),
                      ("claude-new.json", 1)):
        (marks_dir / name).write_text('{"schema": 1}')
        os.utime(marks_dir / name, (NOW - age * 86400, NOW - age * 86400))
    found = row("marks")
    assert found.state == "ok"
    assert found.detail == ("1 session with marks files kept; deleted 1 marks file "
                            "and 0 stop latches older than 7 days and the ceiling markers "
                            "of 0 agents older than 7 days")
    assert sorted(p.name for p in marks_dir.iterdir()) == ["claude-new.json"]


def test_the_marks_row_sweeps_old_stop_latches_at_marks_max_age_days():
    import os

    from moxi_usage import stop

    stop_dir = stop.state_dir()
    stop_dir.mkdir(parents=True)
    for name, age in (("claude-old.json", 8), ("claude-old.json.lock", 8),
                      ("claude-new.json", 1)):
        (stop_dir / name).write_text('{"schema": 1}')
        os.utime(stop_dir / name, (NOW - age * 86400, NOW - age * 86400))
    found = row("marks")
    assert found.state == "ok"
    assert "deleted 0 marks files and 1 stop latch older than 7 days" in found.detail
    assert sorted(p.name for p in stop_dir.iterdir()) == ["claude-new.json"]


def test_the_marks_row_counts_safety_stamped_sessions_unread_and_on_an_assumed_window():
    from moxi_usage import mark

    usage = sessions.testing.usage
    marks_dir = mark.state_dir()
    marks_dir.mkdir(parents=True)
    ids = {"gone": "0190b000-0000-7000-8000-0000000005a1",
           "assumed": "0190b000-0000-7000-8000-0000000005a2",
           "unstamped": "0190b000-0000-7000-8000-0000000005a3"}
    for kind, session_id in ids.items():
        stamps = {"notice": "1x", "crossing": "off"}
        if kind != "unstamped":
            stamps["safety"] = "60%"
        mark.state_file("claude", session_id).write_text(json.dumps(
            {"schema": 1, "harness": "claude", "session_id": session_id, "marks": stamps,
             "readers": {}, "updated_at": NOW}))
    t = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                          session_id=ids["assumed"])
    t.user("go")
    t.request(usage_block=usage(input_tokens=90_000, cache_read=1000, cache_write=0),
              model="claude-nobody-9").text("ok")
    t.flush()
    found = row("marks")
    assert found.state == "ok"
    assert found.detail.endswith("; 2 sessions with a safety limit, 1 whose size can't be "
                                 "read and 1 on an assumed window")
    assert found.detail.startswith("3 sessions with marks files kept")


def test_the_marks_row_with_nothing_kept_is_ok():
    assert row("marks").state == "ok"


def test_marks_that_could_not_be_deleted_warn_with_no_fix(monkeypatch):
    from moxi_usage import marks

    swept = SimpleNamespace(kept=0, marks=0, stops=0, ceiling=0,
                            problems=["s1.json: permission denied"])
    monkeypatch.setattr(marks, "sweep", lambda **_kwargs: swept)
    found = row("marks")
    assert found.state == "warn" and "could not delete: s1.json" in found.detail
    assert (found.problem, found.fix_words, found.fix_command, found.fix) == (
        "Some old usage marks could not be deleted, so they are kept for now",
        None, None, None)


# --- points ------------------------------------------------------------------------------

def test_a_readings_store_newer_than_this_usage_leaves_the_points_unknown():
    _keep(_reading("claude", "plan", 300, NOW - 60))
    conn = moxi.store.connect(readings.path(), create=False)
    try:
        conn.execute("PRAGMA user_version = 99")
        conn.commit()
    finally:
        conn.close()
    found = row("points")
    assert found.state == "warn" and "newer than this usage's" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "The readings store was written by a newer usage, so the accounts' window "
        "readings are unknown", UPGRADE_WORDS, None)


def test_a_readings_store_that_cannot_be_read_leaves_the_points_unknown():
    path = readings.path()
    path.parent.mkdir(parents=True)
    path.write_text("not a database")
    found = row("points")
    assert found.state == "warn" and "cannot be read" in found.detail
    assert (found.problem, found.fix_words, found.fix_command, found.fix) == (
        "The readings store cannot be read, so the accounts' window readings are unknown",
        None, None, None)


def test_an_index_that_cannot_be_read_leaves_the_points_evidence_unknown():
    class Broken:
        def execute(self, *_args):
            raise sqlite3.DatabaseError("database disk image is malformed")

    found = doctor.points_row(doctor.IndexOpen(Broken()))
    assert found.state == "warn" and "cannot be read" in found.detail
    assert (found.problem, found.fix_words, found.fix_command) == (
        "The token index cannot be read, so how many tokens each account's windows rest "
        "on is unknown", "Index the sessions again", INDEX_LINE)


# --- who runs the fix ----------------------------------------------------------------------

def _old_table():
    return row("models.snapshot",
               now=date_epoch(models.shipped()["snapshot"]["date"]) + 121 * DAY)


def _unreadable_snapshot():
    path = models.snapshot_path()
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    return row("models.snapshot")


def _undated_table():
    return doctor.snapshot_row(SimpleNamespace(problems=[], dates={}, effective_date=None),
                               120, now=NOW)


def _unpriced_model():
    put_requests(request("r1", "mystery-1"))
    return row("models.unpriced")


def _older(name):
    def built():
        run_pass()
        conn = store.connect()
        try:
            conn.execute(f"PRAGMA user_version = {store.INDEX_VERSION - 1}")
        finally:
            conn.close()
        return row(name)
    return built


def _stale_index():
    transcript(sessions.root("claude"))
    run_pass()
    return row("index", now=NOW + 8 * DAY)


def _unreadable_imports():
    rollout(THREAD_A)
    write_imports(sessions.root("codex"), text="{not json")
    run_pass()
    return row("codex.imports")


class _Broken:
    def execute(self, *_args):
        raise sqlite3.DatabaseError("database disk image is malformed")

    def close(self):
        pass


def _unread(fn):
    def built():
        found = doctor.IndexOpen(_Broken())
        return fn(found)
    return built


#: Each row that names `moxi usage index` or `moxi usage prices update` as its command,
#: in each state that names it, with that command and the words a reader who may run it
#: gets.
READERS = {
    "snapshot-old": (_old_table, PRICES_LINE, "Fetch the newest price table"),
    "snapshot-unreadable": (_unreadable_snapshot, PRICES_LINE, "Fetch the price table again"),
    "snapshot-undated": (_undated_table, PRICES_LINE, "Fetch the newest price table"),
    "unpriced": (_unpriced_model, PRICES_LINE, "Fetch the newest price table"),
    "unpriced-older": (_older("models.unpriced"), INDEX_LINE,
                       "Bring the token index up to this usage"),
    "unpriced-unread": (_unread(lambda found: doctor.unpriced_row(
        models.table(), found, now=NOW)), INDEX_LINE, "Index the sessions again"),
    "index-older": (_older("index"), INDEX_LINE, "Bring the token index up to this usage"),
    "index-stale": (_stale_index, INDEX_LINE, "Index the sessions again"),
    "imports-older": (_older("codex.imports"), INDEX_LINE,
                      "Bring the token index up to this usage"),
    "imports-unreadable": (_unreadable_imports, INDEX_LINE,
                           "Make Codex's imports file readable, then index the sessions "
                           "again"),
    "points-unread": (_unread(doctor.points_row), INDEX_LINE, "Index the sessions again"),
}


@pytest.mark.parametrize("site", READERS)
def test_a_reader_refused_the_command_is_told_the_user_runs_it(site):
    from moxi_usage import access

    built, line, words = READERS[site]
    found = built()
    allowed = doctor._for_reader(found, {})
    assert (allowed.fix_words, allowed.fix_command) == (words, line)
    assert allowed.fix == f"{words}. Run: {line}"
    refused = doctor._for_reader(found, {access.CLI_ENV: "off"})
    told = f"{words}: the user runs {line} at their own terminal"
    assert (refused.problem, refused.fix_words, refused.fix_command, refused.fix) == (
        found.problem, told, None, told)


# --- the announcement --------------------------------------------------------------------

def test_the_announcement_loads_with_its_stores_doctor_and_stamps():
    found = modules.load("usage")
    assert found.ok, found.reason
    assert found.doctor == "moxi_usage.doctor:rows"
    assert set(found.stores) == {"index", "index_lock", "readings", "marks", "ceiling",
                                 "stop", "restart_point", "snapshot", "notices",
                                 "price_fetches", "price_fetches_lock"}
    assert all(entry["private"] and entry["lazy"] for entry in found.stores.values())
    assert set(found.session_env) == {
        "MOXI_USAGE_ACCOUNT",
        "MOXI_USAGE_CLI",
        "MOXI_USAGE_CROSSING_AT",
        "MOXI_USAGE_SAFETY_AT",
        "MOXI_USAGE_STOP_AT",
        "MOXI_USAGE_STOP_AT_COMMIT",
        "MOXI_USAGE_STOP_HANDOFF",
        "MOXI_USAGE_STOP_HANDOFFS",
        "MOXI_USAGE_STOP_ROOT",
        "MOXI_USAGE_STOP_WAY_OUT",
        "MOXI_USAGE_WARN_AT",
    }
    assert set(found.optional) == {"turns", "projects", "ui", "connector", "secrets",
                                   "comms", "launcher"}
    assert dict(found.budgets) == {"hook_ms": 2.0}
    assert set(found.timers) == {"notice"}
    assert found.announces == 6
    assert found.reserved_names == ("usage",)
    # each store's path is the one the code writes
    from moxi.paths import Layout

    from moxi_usage import readings

    layout = Layout("usage")
    where = {name: getattr(layout, f"{entry['root']}_dir")() / entry["path"]
             for name, entry in found.stores.items()}
    assert where["index"] == store.index_path()
    assert where["index_lock"] == store.lock_path()
    assert where["readings"] == readings.path()
    assert where["notices"] == notices.path()
    assert where["snapshot"] == models.snapshot_path()
    from moxi_usage import stop

    assert where["stop"] == stop.state_dir()


def test_the_announcement_gives_the_short_line_and_the_timers_words():
    from moxi import units
    from moxi_usage import module

    assert module.SHORT_SUMMARY == "plan limits, context and what the tokens cost"
    timer = module.TIMERS["notice"]
    assert (timer["title"], timer["purpose"]) == (
        "Usage limit notices",
        "Tells those each notice row names when a usage limit passes a configured mark or "
        "resets.")
    assert modules.words_schema_problem("TIMERS['notice']", "timer", timer,
                                        module.ANNOUNCES) is None
    assert "needed_by" not in timer
    # The words ride along: no unit file and no digest changes with them.
    bare = {k: v for k, v in timer.items() if k not in ("title", "purpose")}
    assert units.digest(timer) == units.digest(bare)


def test_the_cores_doctor_runs_usages_rows_and_its_stores(capsys):
    from moxi import cli as moxi_cli

    code = moxi_cli.main(["doctor", "usage", "--json"])
    out = json.loads(capsys.readouterr().out)
    names = {r["name"]: r["state"] for r in out if r["module"] == "usage"}
    # Where a supervisor runs under the suite (Task Scheduler on Windows), the unit plan
    # refuses the timers, since the fence sets the module's home and the suite runs from
    # source; elsewhere the fenced run has no supervisor and the timers skip.
    refused = [r for r in out if r["name"].startswith("timer ") and r["state"] == "fail"
               and ("is set, and a unit's name" in r["detail"]
                    or "is an editable install" in r["detail"])]
    assert all(r["state"] != "fail" for r in out if r not in refused), out
    assert code == (1 if refused else 0), out
    assert {"models.snapshot", "models.unpriced", "index", "codex.imports",
            "points", "marks", "turns"} <= set(names)
    assert names["store index"] == names["store readings"] == "ok"


def test_the_brief_status_says_what_the_whole_one_does_without_the_requests():
    from moxi_usage import reports

    transcript(sessions.root("claude"))
    run_pass()
    conn = store.open_index()
    try:
        write_requests(conn, "/one.jsonl", [1, 2, 3], first_ts=1.0)
        write_requests(conn, "/copy.jsonl", [2, 3], first_ts=9.0)
        conn.execute("UPDATE files SET held = 'why' WHERE path = '/copy.jsonl'")
        conn.commit()
        whole = reports.status(conn)
        statements: list = []
        conn.set_trace_callback(statements.append)
        brief = reports.status(conn, brief=True)
        conn.set_trace_callback(None)
    finally:
        conn.close()
    walked = {"requests", "duplicates", "duplicate_files", "duplicate_rows"}
    assert walked <= set(whole.total)
    assert brief.total == {name: value for name, value in whole.total.items()
                           if name not in walked}
    assert brief.total["held"] == 1 and brief.total["held_rows"][0]["reason"] == "why"
    assert brief.rows == [{name: value for name, value in lane.items() if name not in walked}
                          for lane in whole.rows]
    assert not [one for one in statements if "FROM requests" in one]


def test_the_requests_are_counted_from_small_indexes_as_the_whole_status_does():
    from moxi_usage import reports

    conn = store.open_index()
    try:
        write_requests(conn, "/one.jsonl", [1, 2, 3], first_ts=1.0)
        write_requests(conn, "/copy.jsonl", [2, 3], first_ts=9.0)
        total = reports.status(conn).total
        statements: list = []
        conn.set_trace_callback(statements.append)
        assert doctor._requests_counted(conn, 60) == (total["requests"], total["duplicates"]) \
            == (5, 2)
        conn.set_trace_callback(None)
        steps = [found[3] for found in
                 conn.execute(f"EXPLAIN QUERY PLAN {statements[0]}")]
        assert all("COVERING INDEX" in step for step in steps if "requests" in step), steps
    finally:
        conn.close()


def test_the_request_counts_match_the_whole_status_after_a_file_is_deleted():
    from moxi_usage import reports

    conn = store.open_index()
    try:
        write_requests(conn, "/one.jsonl", [1, 2], first_ts=1.0)
        write_requests(conn, "/copy.jsonl", [2, 3], first_ts=9.0)
        assert doctor._requests_counted(conn, 60) == (4, 1)
        copy = store.get_file(conn, lane="claude", path="/copy.jsonl")
        touched: set[int] = set()
        with moxi.store.transaction(conn):
            assert store.delete_files(conn, [copy["id"]], touched=touched) == 1
            store.claim(conn, touched)
        total = reports.status(conn).total
        assert doctor._requests_counted(conn, 60) == (total["requests"], total["duplicates"]) \
            == (2, 0)
    finally:
        conn.close()


def test_a_count_that_takes_too_long_is_stopped():
    class Slow:
        """A connection whose query ends only when it is interrupted."""

        def __init__(self):
            self.interrupted = threading.Event()

        def interrupt(self):
            self.interrupted.set()

        def execute(self, _sql):
            assert self.interrupted.wait(20)
            raise sqlite3.OperationalError("interrupted")

    assert doctor._requests_counted(Slow(), 0.01) is None


@pytest.mark.parametrize(("status_s", "left"), [(0.5, 1.5), (9.0, 0.25)])
def test_the_request_count_gets_the_time_the_index_row_has_left(monkeypatch, status_s, left):
    transcript(sessions.root("claude"))
    run_pass()
    clock, limits = [100.0], []
    real = doctor._status

    def slow(found):
        clock[0] += status_s
        return real(found)

    monkeypatch.setattr(doctor, "_status", slow)
    monkeypatch.setattr(doctor, "time", SimpleNamespace(
        monotonic=lambda: clock[0], time=lambda: NOW))
    monkeypatch.setattr(doctor, "_requests_counted",
                        lambda _conn, limit_s: limits.append(limit_s) or (1, 0))
    row("index", now=NOW)
    assert limits == [pytest.approx(left)]


def test_the_index_row_says_the_rest_when_the_requests_were_not_counted(monkeypatch):
    transcript(sessions.root("claude"))
    run_pass()
    monkeypatch.setattr(doctor, "_requests_counted", lambda _conn, _limit_s: None)
    found = row("index", now=NOW + 3 * 3600)
    assert found.state == "ok" and found.detail.startswith("last pass ")
    assert "1 file over 8 lanes" in found.detail
    assert "its requests were not counted" in found.detail


def test_the_index_status_is_worked_out_once_per_doctor_run(monkeypatch):
    from moxi_usage import reports

    transcript(sessions.root("claude"))
    run_pass()
    calls = []
    real = reports.status
    monkeypatch.setattr(reports, "status", lambda conn, **kw: calls.append(1) or real(conn, **kw))
    names = [r.name for r in doctor.rows(now=NOW)]
    assert "index" in names and "codex.imports" in names
    assert len(calls) == 1
