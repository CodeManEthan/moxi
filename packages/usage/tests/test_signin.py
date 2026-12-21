"""Account sign-in reads, plan confirmation, display, and room."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys

import pytest

import moxi.config
import moxi.store
from moxi_usage import (accounts, api, cli, doctor, index, jobs, limits, notices,
                        readings, signin, store)

from conftest import write_config

NOW = 1_800_000_000.0


def core_accounts(tmp_path, *, two: bool = False):
    rows = [{"id": "main", "harness": "claude", "name": "Main",
             "home": "default", "default": not two}]
    if two:
        rows.append({"id": "backup", "harness": "claude", "name": "Backup",
                     "home": str(tmp_path / "backup"), "default": True})
    moxi.config.set_value("moxi", "accounts", rows, by="test")


def fake_binary(monkeypatch, answers):
    """Make each command read pop one `(stdout, exit_code)` answer."""
    calls = []
    monkeypatch.setattr("moxi.harnesses.binary", lambda *args, **kwargs: "/bin/claude")

    def run(command, **kwargs):
        calls.append((command, kwargs))
        stdout, exit_code = answers.pop(0)
        if isinstance(stdout, str):
            stdout = stdout.encode("utf-8")
        return subprocess.CompletedProcess(command, exit_code, stdout=stdout, stderr=b"secret")

    monkeypatch.setattr(signin.proc, "run", run)
    return calls


def store_claude_readings(acc, at: float, *, windows=(300, 10080), percent: float = 5.0,
                          reset: float = NOW + 900_000, session_id: str = "s"):
    conn = readings.open_store()
    try:
        readings.store(conn, [
            readings.Reading(
                "claude", "plan", minutes, None, percent, reset, at, "session-usage",
                session_id=session_id, source_root=acc.source_root,
                usage_account_id=acc.id)
            for minutes in windows
        ], now=at, days=90)
    finally:
        conn.close()


def all_epochs():
    conn = readings.open_store()
    try:
        return conn.execute(
            "SELECT tier, provider_plan_id, windows, started_at, ended_at, source, mismatch "
            "FROM account_plan_epochs ORDER BY id").fetchall()
    finally:
        conn.close()


def test_reads_each_account_env_and_classes_stdout_not_exit_code(tmp_path,
                                                                 monkeypatch):
    core_accounts(tmp_path, two=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "callers-folder"))
    calls = fake_binary(monkeypatch, [
        ('{"loggedIn": false}', 1),
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 7),
    ])

    found = signin.refresh_all(now=NOW, force=True)

    assert [(row.usage_account_id, row.state, row.tier, row.provider_plan_id)
            for row in found] == [
        ("main", "signed-out", None, None),
        ("backup", "signed-in", "max", "max_20x"),
    ]
    assert calls[0][0] == ["/bin/claude", "auth", "status"]
    assert "CLAUDE_CONFIG_DIR" not in calls[0][1]["env"]
    assert calls[1][1]["env"]["CLAUDE_CONFIG_DIR"] == accounts.normalize(tmp_path / "backup")
    assert calls[0][1]["timeout_s"] == 15.0


def test_unknown_results_keep_the_reason_and_change_no_room(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    fake_binary(monkeypatch, [("not json", 2)])
    result = signin.refresh_all(now=NOW, force=True)[0]
    assert result.state == "unknown" and result.exit_code == 2
    assert result.reason == "sign-in status printed no JSON object"
    answer = limits.room("claude", now=NOW, pull=False)
    assert answer.has_room and answer.reason == "no-rule"


def test_signed_out_holds_room_for_at_most_two_hours(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    fake_binary(monkeypatch, [('{"loggedIn": false}', 1)])
    signin.refresh_all(now=NOW, force=True)

    recent = limits.room("claude", now=NOW + signin.SIGNED_OUT_MAX_AGE_S, pull=False)
    assert not recent.has_room and recent.reason == "signed-out"
    assert recent.usage_account_id == "main" and "Main (main) is signed out" in recent.why

    stale = limits.room("claude", now=NOW + signin.SIGNED_OUT_MAX_AGE_S + 1, pull=False)
    assert stale.has_room and stale.reason == "no-rule"
    assert api.signin_state("main", now=NOW + signin.SIGNED_OUT_MAX_AGE_S).state == "signed-out"
    expired = api.signin_state("main", now=NOW + signin.SIGNED_OUT_MAX_AGE_S + 1)
    assert expired is not None and expired.state == "unknown"


def test_two_reads_an_hour_apart_confirm_a_changed_tier_and_keep_two_results(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    calls = fake_binary(monkeypatch, [
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
        ('{"loggedIn": true, "subscriptionType": "team", "planTier": "team"}', 0),
        ('{"loggedIn": true, "subscriptionType": "team", "planTier": "team"}', 0),
    ])
    first = signin.refresh_all(now=NOW, force=True)[0]
    pending = signin.refresh_all(now=NOW + 60, force=True)[0]
    confirmed = signin.refresh_all(now=NOW + 3660, force=True)[0]

    assert first.confirmed_tier == "max" and first.last_tier_change == NOW
    assert pending.confirmed_tier == "max" and pending.pending_tier == "team"
    assert confirmed.confirmed_tier == "team" and confirmed.pending_tier is None
    assert confirmed.last_tier_change == NOW + 3660
    assert [row.tier for row in signin.history("main")] == ["team", "team"]
    epochs = [(tier, plan_id, started, ended, source, mismatch)
              for tier, plan_id, _windows, started, ended, source, mismatch in all_epochs()]
    assert epochs == [
        ("max", "max_20x", NOW, NOW + 3660, "signin", 0),
        ("team", "team", NOW + 3660, None, "signin", 0),
    ]
    assert len(calls) == 3


def test_account_without_configured_windows_keeps_one_epoch_across_hourly_reads_and_readings(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    fake_binary(monkeypatch, [
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
    ])
    for hour in range(3):
        signin.refresh_all(now=NOW + hour * 3600, force=False)
        store_claude_readings(acc, NOW + hour * 3600 + 10, percent=5.0 + hour)

    epochs = all_epochs()
    assert len(epochs) == 1
    tier, plan_id, raw_windows, started, ended, source, mismatch = epochs[0]
    assert (tier, plan_id, started, ended, source, mismatch) == (
        "max", "max_20x", NOW, None, "signin", 0)
    assert [w["minutes"] for w in json.loads(raw_windows)] == [300, 10080]


def test_existing_configured_or_detected_epoch_closes_only_after_two_agreeing_reads(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    store_claude_readings(acc, NOW, percent=10.0)
    assert len(all_epochs()) == 1 and all_epochs()[0][5] == "detected"

    fake_binary(monkeypatch, [
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
    ])
    first = signin.refresh_all(now=NOW + 60, force=True)[0]
    assert first.confirmed_tier is None and first.pending_tier == "max"
    assert len(all_epochs()) == 1 and all_epochs()[0][4] is None

    second = signin.refresh_all(now=NOW + 3660, force=True)[0]
    assert second.confirmed_tier == "max" and second.pending_tier is None
    assert second.last_tier_change == NOW + 3660
    epochs = all_epochs()
    assert len(epochs) == 2
    assert epochs[0][0] is None and epochs[0][4] == NOW + 3660
    assert epochs[1][0] == "max" and epochs[1][4] is None
    assert [w["minutes"] for w in json.loads(epochs[1][2])] == [300, 10080]


def test_changed_provider_plan_id_alone_closes_no_epoch_and_is_no_tier_change(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    fake_binary(monkeypatch, [
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_5x"}', 0),
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_5x"}', 0),
    ])
    first = signin.refresh_all(now=NOW, force=True)[0]
    second = signin.refresh_all(now=NOW + 3600, force=True)[0]
    third = signin.refresh_all(now=NOW + 7200, force=True)[0]

    assert first.last_tier_change == NOW
    assert second.last_tier_change == NOW and second.pending_tier is None
    assert third.last_tier_change == NOW and third.pending_tier is None
    assert "awaits a second read" not in signin.words(second)
    epochs = all_epochs()
    assert len(epochs) == 1
    assert epochs[0][0] == "max" and epochs[0][1] == "max_5x" and epochs[0][4] is None


def test_configured_tier_label_is_shown_without_rejecting_job_measurement(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    write_config(
        '[[usage_account]]\nid = "main"\n'
        'plan = {tier = "Max 20x", windows = ['
        '{id = "plan", name = "5h", minutes = 300}, '
        '{id = "plan", name = "7d", minutes = 10080}]}\n')
    acc = accounts.by_id("main")
    store_claude_readings(acc, NOW, percent=10.0)
    fake_binary(monkeypatch, [
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
    ])
    first = signin.refresh_all(now=NOW + 60, force=True)[0]
    assert first.confirmed_tier is None and first.pending_tier == "max"
    assert all_epochs()[-1][6] == 0

    second = signin.refresh_all(now=NOW + 3660, force=True)[0]
    assert second.confirmed_tier == "max"
    assert all_epochs()[-1][0] == "max" and all_epochs()[-1][6] == 0

    note_text = " ".join(limits.limits(now=NOW + 3670, pull=False).notes)
    assert "configured tier Max 20x is not used" in note_text

    # A job measured on that epoch keeps its window deltas rather than rejecting as plan-mismatch.
    from types import SimpleNamespace

    store_claude_readings(acc, NOW + 3700, percent=12.0)
    index_conn = store.open_index()
    touched: set[int] = set()
    try:
        with moxi.store.transaction(index_conn):
            file_id = store.upsert_file(
                index_conn, lane="account:main", path=f"{acc.source_root}/job-1.jsonl",
                touched=touched, harness="claude", kind="main", session_id="job-1",
                mtime_ns=200, dev=3, ino=4, cursor="c1", first_ts=NOW + 3750,
                last_ts=NOW + 3750, read_at=NOW + 3760, rank=0, size=100,
                source_root=acc.source_root, usage_account_id="main")
            store.upsert_requests(index_conn, file_id, [
                store.RequestRow(
                    1, 1, NOW + 3750, "claude-opus-4-6", "claude-opus-4-6",
                    "anthropic", 100, 20, 10, 4, 30, 0, "standard", None, 0.25,
                    0, 0, "turn-1", None, None, 200_000),
            ], touched=touched)
            store.claim(index_conn, touched)
    finally:
        index_conn.close()
    monkeypatch.setattr(index, "pass_",
                        lambda **kwargs: SimpleNamespace(lanes={"account:main": {"state": index.ONLINE}}))
    start = jobs.begin_job("run-1", "claude-main", "claude", "main", "build", None, NOW + 3720)
    store_claude_readings(acc, NOW + 3820, percent=14.0)
    jobs.finish_job(start, NOW + 3800, "done", "job-1")
    conn = readings.open_store()
    try:
        rows = conn.execute(
            "SELECT window_minutes, delta_low, delta_high, rejection_reason "
            "FROM usage_job_windows WHERE run_id = 'run-1' ORDER BY window_minutes"
        ).fetchall()
    finally:
        conn.close()
    assert rows == [(300, 1.0, 3.0, None), (10080, 1.0, 3.0, None)]

    # Differing configured windows still set mismatch and reject deltas.
    write_config(
        '[[usage_account]]\nid = "main"\n'
        'plan = {tier = "Max 20x", windows = ['
        '{id = "plan", name = "7d", minutes = 10080}]}\n')
    acc_changed = accounts.by_id("main")
    store_claude_readings(acc_changed, NOW + 3900, percent=15.0)
    assert all_epochs()[-1][6] == 1
    start_bad = jobs.begin_job("run-2", "claude-main", "claude", "main", "build", None, NOW + 3920)
    store_claude_readings(acc_changed, NOW + 4020, percent=16.0)
    jobs.finish_job(start_bad, NOW + 4000, "done", "job-1")
    conn = readings.open_store()
    try:
        bad_reasons = [row[0] for row in conn.execute(
            "SELECT rejection_reason FROM usage_job_windows WHERE run_id = 'run-2'")]
    finally:
        conn.close()
    assert bad_reasons and all(reason == "plan-mismatch" for reason in bad_reasons)


def test_undecodable_and_utf8_output_never_raise_or_stop_other_accounts_or_notices(
        tmp_path, monkeypatch):
    core_accounts(tmp_path, two=True)
    fake_binary(monkeypatch, [
        (b'{"loggedIn": true, "orgName": "\xff"}', 0),
        ('{"loggedIn": true, "orgName": "\u00c1kos", "subscriptionType": "max"}'.encode("utf-8"), 0),
    ])

    found = signin.refresh_all(now=NOW, force=True)
    assert [(row.usage_account_id, row.state, row.tier) for row in found] == [
        ("main", "unknown", None),
        ("backup", "signed-in", "max"),
    ]
    assert found[0].reason == "sign-in status printed undecodable output"

    fake_binary(monkeypatch, [
        (b'{"loggedIn": true, "orgName": "\xff"}', 0),
        ('{"loggedIn": true, "subscriptionType": "max"}'.encode("utf-8"), 0),
    ])
    monkeypatch.setattr(notices, "_comms", lambda: None)
    assert notices.run(now=NOW + 4000) == 0


def test_real_subprocess_undecodable_utf8_and_timeout_through_moxi_proc(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    decl = signin._declaration("claude")
    assert decl is not None

    def make_script(name: str, body: str) -> str:
        script = tmp_path / f"{name}.py"
        script.write_text(body, encoding="utf-8")
        if sys.platform == "win32":
            shim = tmp_path / f"{name}.cmd"
            shim.write_text(f'@"{sys.executable}" "{script}"\n', encoding="utf-8")
            return str(shim)
        shim = tmp_path / f"{name}.sh"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}"\n', encoding="utf-8")
        shim.chmod(0o755)
        return str(shim)

    bad = make_script("bad", 'import sys\nsys.stdout.buffer.write(b\'{"loggedIn": true, "x": "\\xff"}\')\n')
    monkeypatch.setattr("moxi.harnesses.binary", lambda *args, **kwargs: bad)
    res_bad = signin._run(acc, decl, now=NOW, env=None)
    assert res_bad.state == "unknown" and "undecodable" in (res_bad.reason or "")

    utf8 = make_script("utf8", 'import sys\nsys.stdout.buffer.write(\'{"loggedIn": true, "name": "\\u00c1kos", "subscriptionType": "max"}\'.encode("utf-8"))\n')
    monkeypatch.setattr("moxi.harnesses.binary", lambda *args, **kwargs: utf8)
    res_utf8 = signin._run(acc, decl, now=NOW, env=None)
    assert res_utf8.state == "signed-in" and res_utf8.tier == "max"

    slow = make_script("slow", "import time\ntime.sleep(5)\n")
    monkeypatch.setattr("moxi.harnesses.binary", lambda *args, **kwargs: slow)
    monkeypatch.setattr(signin, "TIMEOUT_S", 0.4)
    res_slow = signin._run(acc, decl, now=NOW, env=None)
    assert res_slow.state == "unknown" and "timed out" in (res_slow.reason or "")


def test_the_hourly_tick_reuses_a_recent_read(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    calls = fake_binary(monkeypatch, [('{"loggedIn": false}', 1)])
    first = signin.refresh_all(now=NOW, force=False)[0]
    second = signin.refresh_all(now=NOW + 3599, force=False)[0]
    assert second == first and len(calls) == 1


def test_accounts_cli_doctor_and_limits_page_words_show_the_state(tmp_path, monkeypatch,
                                                                  capsys):
    core_accounts(tmp_path)
    fake_binary(monkeypatch, [
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
        ('{"loggedIn": true, "subscriptionType": "max", "planTier": "max_20x"}', 0),
    ])
    assert cli.main(["accounts", "--json"]) == 0
    body = json.loads(capsys.readouterr().out)
    assert body["accounts"][0]["sign_in"]["state"] == "signed-in"
    row = doctor.accounts_row()
    assert "Main (main): signed in, tier max, provider plan max_20x" in row.detail
    answer = limits.limits(now=NOW, pull=False)
    assert "Main (main): signed in, tier max, provider plan max_20x" in answer.notes
    claude_rows = [item for item in answer.rows if item.usage_account_id == "main"]
    assert claude_rows and all(item.signin_state == "signed-in" for item in claude_rows)


def test_notice_tick_reads_at_most_hourly_and_dry_run_does_not_read(monkeypatch):
    calls = []
    monkeypatch.setattr(signin, "refresh_all", lambda **kwargs: calls.append(kwargs) or [])
    monkeypatch.setattr(notices, "_comms", lambda: None)
    notices.run(now=NOW, dry_run=True)
    notices.run(now=NOW)
    assert calls == [{"now": NOW, "force": False, "env": None}]


def test_timeout_and_missing_boolean_are_unknown(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    monkeypatch.setattr("moxi.harnesses.binary", lambda *args, **kwargs: "/bin/claude")

    def timed_out(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout_s"])

    monkeypatch.setattr(signin.proc, "run", timed_out)
    result = signin.refresh_all(now=NOW, force=True)[0]
    assert result.state == "unknown" and "timed out after 15 s" in result.reason

    fake_binary(monkeypatch, [('{"loggedIn": "yes"}', 0)])
    result = signin.refresh_all(now=NOW + 1, force=True)[0]
    assert result.state == "unknown" and "no boolean loggedIn" in result.reason


def test_migration_adds_the_signin_tables_to_an_existing_readings_store():
    target = readings.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        moxi.store.migrate(conn, readings.STEPS[:-1])
    finally:
        conn.close()
    conn = readings.open_store()
    try:
        names = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()
    assert {"signin_reads", "account_signins"} <= names
