"""Account sign-in reads, plan confirmation, display, and room."""

from __future__ import annotations

import json
import sqlite3
import subprocess

import pytest

import moxi.config
import moxi.store
from moxi_usage import accounts, cli, doctor, limits, notices, readings, signin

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
        return subprocess.CompletedProcess(command, exit_code, stdout=stdout, stderr="secret")

    monkeypatch.setattr(signin.subprocess, "run", run)
    return calls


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
    assert calls[1][1]["env"]["CLAUDE_CONFIG_DIR"] == str(tmp_path / "backup")
    assert calls[0][1]["timeout"] == 15.0


def test_unknown_results_keep_the_reason_and_change_no_room(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    fake_binary(monkeypatch, [("not json", 2)])
    result = signin.refresh_all(now=NOW, force=True)[0]
    assert result.state == "unknown" and result.exit_code == 2
    assert result.reason == "sign-in status printed no JSON object"
    answer = limits.room("claude", now=NOW, pull=False)
    assert answer.has_room and answer.reason == "no-rule"


def test_signed_out_holds_room_even_without_a_limit_rule(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    fake_binary(monkeypatch, [('{"loggedIn": false}', 1)])
    signin.refresh_all(now=NOW, force=True)
    answer = limits.room("claude", now=NOW, pull=False)
    assert not answer.has_room and answer.reason == "signed-out"
    assert answer.usage_account_id == "main" and "Main (main) is signed out" in answer.why


def test_two_reads_an_hour_apart_confirm_a_changed_tier_and_keep_two_results(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    write_config(
        '[[usage_account]]\nid = "main"\n'
        'plan = {tier = "Configured", windows = ['
        '{id = "plan", name = "7d", minutes = 10080}]}\n')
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
    conn = readings.open_store()
    try:
        epochs = conn.execute(
            "SELECT tier, provider_plan_id, started_at, ended_at, source, mismatch "
            "FROM account_plan_epochs ORDER BY id").fetchall()
    finally:
        conn.close()
    assert epochs == [
        ("max", "max_20x", NOW, NOW + 3660, "signin", 1),
        ("team", "team", NOW + 3660, None, "signin", 1),
    ]
    assert len(calls) == 3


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
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(signin.subprocess, "run", timed_out)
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
