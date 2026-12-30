"""Account sign-in reads, plan confirmation, display, and room."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shlex
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import moxi.config
import moxi.store
from moxi import cli as core_cli
from moxi import times
from moxi_dev.testing import toml_string
from moxi_usage import (accounts, api, cli, doctor, index, jobs, limits, migrations,
                        notices, pagehandlers, readings, signin, store)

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
        moxi.store.migrate(conn, readings.STEPS[:6])
    finally:
        conn.close()
    conn = readings.open_store()
    try:
        names = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()
    assert {"signin_reads", "account_signins"} <= names


# --- who is signed in ---------------------------------------------------------------------

ADA = "Ada.Lindqvist@example.invalid"
OTHER = "Teodric.Halloran@example.invalid"
THIRD = "Wenna.Castellan@example.invalid"
HOUR = 3600.0


def said(who=None, *, signed_in=True, tier="max", plan="max_20x"):
    """A made-up `auth status` answer, naming `who` in its `email` when given."""
    body: dict = {"loggedIn": signed_in}
    if signed_in:
        body.update(subscriptionType=tier, planTier=plan)
    if who is not None:
        body["email"] = who
    return json.dumps(body)


def fake_homes(monkeypatch, answers):
    """Answer each read by the account folder it runs in: `main` for the default folder,
    else the folder's own name. An answer is text, bytes, or an exception to raise. The
    variable is taken out of the environment, since the fence sets it and an account no
    row gives has the folder it names."""
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr("moxi.harnesses.binary", lambda *args, **kwargs: "/bin/claude")

    def run(command, **kwargs):
        config_dir = kwargs["env"].get("CLAUDE_CONFIG_DIR")
        given = answers["main" if config_dir is None else os.path.basename(config_dir)]
        if isinstance(given, BaseException):
            raise given
        if isinstance(given, str):
            given = given.encode("utf-8")
        return subprocess.CompletedProcess(command, 0, stdout=given, stderr=b"")

    monkeypatch.setattr(signin.proc, "run", run)


def read(at, *, persist=True):
    return {result.usage_account_id: result
            for result in signin.refresh_all(now=at, force=True, persist=persist)}


def query(sql, *args):
    conn = readings.open_store()
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def spans():
    return query("SELECT usage_account_id, started_at, ended_at FROM signin_spans "
                 "ORDER BY id")


def tiers():
    return query("SELECT confirmed_tier, confirmed_provider_plan_id, pending_tier, "
                 "pending_provider_plan_id, pending_at, last_tier_change "
                 "FROM account_signins ORDER BY usage_account_id")


def owners(minutes=300):
    """Each stored reading of one window: `(observed_at, account, has a plan epoch)`."""
    return [(at, account, epoch is not None) for at, account, epoch in query(
        "SELECT observed_at, usage_account_id, plan_epoch_id FROM readings "
        "WHERE window_minutes IS ? ORDER BY observed_at, id", minutes)]


def digest_of(name):
    return hashlib.sha256(name.strip().casefold().encode("utf-8")).hexdigest()


def at_clock(monkeypatch, at):
    """The time the commands' own reads take."""
    monkeypatch.setattr(signin, "time", SimpleNamespace(time=lambda: at))


def test_reads_naming_one_account_in_any_case_or_outer_spaces_change_nothing(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    found = [read(NOW)["main"]]
    answers["main"] = said("  ada.LINDQVIST@Example.Invalid \n")
    found.append(read(NOW + HOUR)["main"])
    answers["main"] = said(ADA.upper())
    found.append(read(NOW + 2 * HOUR)["main"])

    assert spans() == []
    assert all(result.changed_since is None and result.same_as is None
               and result.tier == "max" for result in found)
    assert query("SELECT who_digest, matched_at FROM account_signins") == [
        (digest_of(ADA), NOW + 2 * HOUR)]
    assert signin.words(found[-1]) == "main: signed in, tier max, provider plan max_20x"


def test_a_read_naming_another_opens_a_span_from_the_last_read_that_matched(
        tmp_path, monkeypatch):
    core_accounts(tmp_path, two=True)
    main, backup = accounts.by_id("main"), accounts.by_id("backup")
    answers = {"main": said(ADA), "backup": said(THIRD)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    answers["main"] = said(signed_in=False)
    read(NOW + HOUR)
    store_claude_readings(main, NOW, percent=1.0)
    store_claude_readings(main, NOW + 10, percent=2.0)
    store_claude_readings(main, NOW + HOUR + 10, percent=3.0)
    store_claude_readings(backup, NOW + 10, percent=4.0)
    assert all(has_epoch for _, _, has_epoch in owners())

    answers["main"] = said(OTHER)
    changed = read(NOW + 2 * HOUR)["main"]

    assert changed.changed_since == NOW and changed.same_as is None
    assert spans() == [("main", NOW, None)]
    assert owners() == [(NOW, "main", True), (NOW + 10, None, False),
                        (NOW + 10, "backup", True), (NOW + HOUR + 10, None, False)]


@pytest.mark.parametrize("configured", [False, True], ids=["no-plan", "configured-plan"])
def test_changed_reads_leave_the_tier_the_plan_id_and_the_plan_epoch_alone(
        tmp_path, monkeypatch, capsys, configured):
    core_accounts(tmp_path)
    if configured:
        write_config(
            '[[usage_account]]\nid = "main"\n'
            'plan = {tier = "Max 20x", windows = ['
            '{id = "plan", name = "5h", minutes = 300}, '
            '{id = "plan", name = "7d", minutes = 10080}]}\n')
    acc = accounts.by_id("main")
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    store_claude_readings(acc, NOW + 60, percent=10.0)
    before = (tiers(), all_epochs())
    notes = " ".join(limits.limits(now=NOW + 120, pull=False).notes)
    assert ("configured tier Max 20x is not used" in notes) == configured

    answers["main"] = said(OTHER, tier="pro", plan="pro_1x")
    for at in (NOW + HOUR, NOW + 2 * HOUR + 100, NOW + 4 * HOUR):
        changed = read(at)["main"]
        assert changed.tier is None and changed.provider_plan_id is None
        assert changed.changed_since == NOW

    assert (tiers(), all_epochs()) == before
    assert [row.tier for row in signin.history("main")] == [None, None]
    notes = " ".join(limits.limits(now=NOW + 4 * HOUR, pull=False).notes)
    assert "is not used" not in notes and "pro" not in notes
    at_clock(monkeypatch, NOW + 5 * HOUR)
    assert cli.main(["accounts"]) == 0
    assert "is not used" not in capsys.readouterr().out
    assert (tiers(), all_epochs()) == before


def test_the_next_matching_read_ends_the_span_and_a_later_change_opens_another(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    answers["main"] = said(OTHER)
    read(NOW + HOUR)
    answers["main"] = said(THIRD)
    third = read(NOW + 2 * HOUR)["main"]
    assert spans() == [("main", NOW, None)] and third.changed_since == NOW

    answers["main"] = said(ADA)
    back = read(NOW + 3 * HOUR)["main"]
    assert back.changed_since is None and back.tier == "max"
    assert spans() == [("main", NOW, NOW + 3 * HOUR)]
    for at, percent in ((NOW + 2 * HOUR + 60, 1.0), (NOW + 3 * HOUR, 2.0),
                        (NOW + 3 * HOUR + 60, 3.0)):
        store_claude_readings(acc, at, percent=percent)
    assert owners() == [(NOW + 2 * HOUR + 60, None, False), (NOW + 3 * HOUR, "main", True),
                        (NOW + 3 * HOUR + 60, "main", True)]

    answers["main"] = said(OTHER)
    again = read(NOW + 4 * HOUR)["main"]
    assert again.changed_since == NOW + 3 * HOUR
    assert spans() == [("main", NOW, NOW + 3 * HOUR), ("main", NOW + 3 * HOUR, None)]


def nobody(kind):
    """An answer that names nobody."""
    return {"signed-out": said(signed_in=False), "failed": "not json",
            "timed-out": subprocess.TimeoutExpired(["claude"], 15.0),
            "nameless": said()}[kind]


@pytest.mark.parametrize("is_open", [False, True], ids=["no-span", "span-open"])
@pytest.mark.parametrize("kind", ["signed-out", "failed", "timed-out", "nameless"])
def test_a_read_that_names_nobody_or_comes_late_neither_opens_nor_ends_a_span(
        tmp_path, monkeypatch, kind, is_open):
    core_accounts(tmp_path)
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    if is_open:
        answers["main"] = said(OTHER)
        read(NOW + HOUR)
    held = spans()
    answers["main"] = nobody(kind)
    result = read(NOW + 2 * HOUR)["main"]
    assert spans() == held == ([("main", NOW, None)] if is_open else [])
    assert result.changed_since == (NOW if is_open else None)
    assert query("SELECT matched_at FROM account_signins") == [(NOW,)]
    if is_open:
        assert "signed in to another account since" in signin.words(result)

    answers["main"] = said(ADA if is_open else OTHER)
    late = read(NOW + 100)["main"]
    assert spans() == held
    assert late.changed_since == (NOW if is_open else None)


def test_store_files_each_reading_of_one_batch_by_its_own_time(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    answers["main"] = said(OTHER)
    read(NOW + HOUR)
    answers["main"] = said(ADA)
    read(NOW + 2 * HOUR)
    times_ = (NOW - 60, NOW, NOW + 30, NOW + 2 * HOUR, NOW + 2 * HOUR + 60)
    conn = readings.open_store()
    try:
        readings.store(conn, [
            readings.Reading("claude", "plan", 300, None, float(n), NOW + 9000, at,
                             "session-usage", session_id="batch",
                             source_root=acc.source_root, usage_account_id="main")
            for n, at in enumerate(times_)], now=NOW + 3 * HOUR, days=90)
    finally:
        conn.close()
    assert owners() == [(NOW - 60, "main", True), (NOW, "main", True),
                        (NOW + 30, None, False), (NOW + 2 * HOUR, "main", True),
                        (NOW + 2 * HOUR + 60, "main", True)]


def test_add_claude_files_by_time_and_a_repeat_inside_a_span_is_no_repeat(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)

    def add(at, percent, session="s"):
        return readings.add_claude(
            [{"kind": "five_hour", "percentUsed": percent, "resetsAt": NOW + 9000}],
            observed_at=at, session_id=session, now=at, source_root=acc.source_root,
            usage_account_id="main")

    def seen():
        return query("SELECT observed_at, usage_account_id, seen_at FROM readings "
                     "WHERE session_id = 's' ORDER BY observed_at")

    assert add(NOW - 100, 10.0) == 1
    assert add(NOW + 30, 10.0) == 0             # a repeat moves seen_at into the span
    assert seen() == [(NOW - 100, "main", NOW + 30)]
    assert add(NOW, 11.0, session="t") == 1      # at the span's start

    answers["main"] = said(OTHER)
    read(NOW + HOUR)
    assert seen() == [(NOW - 100, "main", None)]

    assert add(NOW + HOUR + 100, 10.0) == 1      # the same figure inside: no repeat
    assert add(NOW + HOUR + 200, 10.0) == 0      # a repeat of the one without an account
    assert seen() == [(NOW - 100, "main", None), (NOW + HOUR + 100, None, NOW + HOUR + 200)]

    answers["main"] = said(ADA)
    read(NOW + 2 * HOUR)
    assert add(NOW + 2 * HOUR, 12.0) == 1
    assert add(NOW + 2 * HOUR + 60, 13.0) == 1
    assert owners() == [(NOW - 100, "main", True), (NOW, "main", True),
                        (NOW + HOUR + 100, None, False), (NOW + 2 * HOUR, "main", True),
                        (NOW + 2 * HOUR + 60, "main", True)]


def test_one_reading_stored_with_and_without_an_account_stays_one_row_in_a_span(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    same = readings.Reading("claude", "plan", 300, None, 5.0, NOW + 9000, NOW + 50,
                            "session-usage", session_id="s", source_root=acc.source_root)
    conn = readings.open_store()
    try:
        readings.store(conn, [same._replace(usage_account_id="main"), same],
                       now=NOW + 60, days=90)
    finally:
        conn.close()
    assert sorted(owners(), key=repr) == [(NOW + 50, "main", True), (NOW + 50, None, False)]

    answers["main"] = said(OTHER)
    read(NOW + HOUR)
    assert owners() == [(NOW + 50, None, False)]
    assert query("SELECT source_root FROM readings") == [(acc.source_root,)]


def test_an_imported_reading_inside_a_span_gets_no_account(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    answers["main"] = said(OTHER)
    read(NOW + HOUR)
    source = tmp_path / "old-readings.db"
    conn = moxi.store.connect(source)
    try:
        moxi.store.migrate(conn, readings.STEPS)
        for at in (NOW - 50, NOW + 50):
            conn.execute(
                "INSERT INTO readings (harness, limit_id, window_minutes, slot, "
                "used_percent, resets_at, observed_at, source, session_id, source_root) "
                "VALUES ('claude', 'plan', 300, 'five_hour', 5, ?, ?, 'session-usage', "
                "'old', ?)", (NOW + 9000, at, acc.source_root))
    finally:
        conn.close()
    result = migrations.import_stores(readings_source=source)
    assert result.readings == 2 and result.unattributed_readings == 1
    assert owners() == [(NOW - 50, "main", True), (NOW + 50, None, False)]


def test_two_accounts_signed_in_to_one_account_name_each_other(tmp_path, monkeypatch):
    core_accounts(tmp_path, two=True)
    answers = {"main": said(ADA), "backup": said(" ada.lindqvist@EXAMPLE.invalid")}
    fake_homes(monkeypatch, answers)

    dry = read(NOW, persist=False)
    assert (dry["main"].same_as, dry["backup"].same_as) == ("backup", "main")
    assert not readings.path().exists()

    first = read(NOW)
    assert (first["main"].same_as, first["backup"].same_as) == ("backup", "main")
    assert spans() == [] and first["main"].changed_since is None
    stored = signin.stored_all(now=NOW)
    assert (stored["main"].same_as, stored["backup"].same_as) == ("backup", "main")
    assert signin.latest("main").same_as == "backup"
    assert signin.words(signin.latest("main")) == (
        "main: signed in, tier max, provider plan max_20x; it is signed in to the same "
        "account as backup, so both show one sign-in's limits. If this folder is signed "
        "in to the wrong account, sign it in to its own: run `claude auth login` with "
        "CLAUDE_CONFIG_DIR not set, then run `moxi usage accounts`. If both are meant to "
        "be that account, take one of the two [[accounts]] rows out by hand, in the file "
        "`moxi config moxi path` names.")
    dry = read(NOW + HOUR, persist=False)
    assert (dry["main"].same_as, dry["backup"].same_as) == ("backup", "main")

    moxi.config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": "default",
         "default": True},
        {"id": "spare", "harness": "claude", "name": "Spare",
         "home": str(tmp_path / "spare")}], by="test")
    assert signin.latest("main").same_as is None
    assert signin.latest("backup").same_as is None


def test_two_homes_swapped_are_two_changes_and_no_same_as(tmp_path, monkeypatch):
    core_accounts(tmp_path, two=True)
    answers = {"main": said(ADA), "backup": said(OTHER)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    answers.update(main=said(OTHER), backup=said(ADA))
    for persist in (False, True):
        swapped = read(NOW + HOUR, persist=persist)
        assert [(r.changed_since, r.same_as) for r in swapped.values()] == [
            (NOW, None), (NOW, None)]
    assert spans() == [("main", NOW, None), ("backup", NOW, None)]


def test_the_read_that_stores_nothing_works_a_change_out_in_memory(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    answers["main"] = said(OTHER)
    dry = read(NOW + HOUR, persist=False)["main"]
    assert dry.changed_since == NOW and dry.tier is None and spans() == []
    read(NOW + HOUR)
    answers["main"] = said(ADA)
    dry = read(NOW + 2 * HOUR, persist=False)["main"]
    assert dry.changed_since is None and dry.tier == "max"
    assert spans() == [("main", NOW, None)]


def test_accounts_limits_and_doctor_say_the_change_and_its_fixes_from_one_text(
        tmp_path, monkeypatch, capsys):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    store_claude_readings(acc, NOW + 10)
    answers["main"] = said(OTHER)
    read(NOW + HOUR)
    at_clock(monkeypatch, NOW + 2 * HOUR)
    ways = signin.fix(signin.latest("main"))
    said_change = ("its folder has been signed in to another account since "
                   f"{times.moment(NOW)}. Its readings count for no account until a read "
                   "shows its own sign-in again, and a queue that keeps to its limits starts nothing on "
                   "it once its own last reading is too old, until that window resets")
    change = f"{said_change}. {ways}"

    assert cli.main(["accounts"]) == 0
    text = capsys.readouterr().out
    stored = signin.latest("main")
    assert text.splitlines()[0] == signin.words(stored, name="Main (main, claude)")
    assert text.splitlines()[0] == f"Main (main, claude): signed in; {change}"

    assert cli.main(["accounts", "--json"]) == 0
    sign_in = json.loads(capsys.readouterr().out)["accounts"][0]["sign_in"]
    assert sign_in["changed_since"] == NOW and sign_in["same_as"] is None
    assert sign_in["state"] == "signed-in" and sign_in["tier"] is None

    line = signin.words(signin.latest("main"), name="Main (main)")
    assert line == f"Main (main): signed in; {change}"
    assert cli.main(["limits", "--no-pull"]) == 0
    assert f"note: {line}" in capsys.readouterr().out
    assert line in pagehandlers.limits(None)["notes"]

    row = doctor.accounts_row()
    assert row.state == "warn" and row.fix == ways
    assert row.problem == "An account's folder is now signed in to another account"
    assert (row.fix_words, row.fix_command) == (None, None)
    assert row.detail.endswith(f"Main (main): signed in; {said_change}")


def test_doctors_row_names_a_change_and_ignored_keys_with_both_fixes(tmp_path, monkeypatch):
    core_accounts(tmp_path)
    write_config('[[usage_account]]\nid = "main"\nname = "Renamed"\n')
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    at_clock(monkeypatch, NOW + HOUR)
    assert doctor.accounts_row().state == "ok"
    answers["main"] = said(OTHER)
    row = doctor.accounts_row()
    assert row.state == "warn" and "removable: row 1 (main): name" in row.detail
    ways = signin.fix(read(NOW + HOUR, persist=False)["main"])
    assert ways and row.fix.startswith(ways + " Also remove those keys")
    assert row.problem == ("An account's folder is now signed in to another account, and "
                           "some account settings are ignored")


def moxi_commands(text):
    """The `moxi` command lines a text gives, each as the arguments a shell would hand on."""
    return [shlex.split(line)[1:] for line in re.findall(r"`(moxi [^`]*)`", text)]


def changed_words(name, monkeypatch):
    """The words and the ways out of account `name` after its folder changed hands."""
    home_dir = "backup" if name == "backup" else "main"
    answers = {"main": said("third.person@example.invalid"), home_dir: said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    answers[home_dir] = said(OTHER)
    result = read(NOW + HOUR)[name]
    assert result.changed_since == NOW
    ways, line = signin.fix(result), signin.words(result, name="Shown")
    assert line.endswith(ways)
    for who in (ADA, OTHER):                       # no signed-in name, and no digest
        assert found_in_text([line, ways], [*needles(who), digest_of(who)]) == []
    return line, ways


def test_with_no_accounts_list_the_words_give_a_command_that_adds_the_account(
        monkeypatch, capsys):
    line, ways = changed_words("claude", monkeypatch)
    assert line == (
        "Shown: signed in; its folder has been signed in to another account since "
        f"{times.moment(NOW)}. The limits shown for it, which a queue goes by, are the other "
        "sign-in's, and no rate or plan counts its readings. " + ways)
    assert ways == (
        "If that was a mistake, sign the folder back in: run `claude auth login` with "
        "CLAUDE_CONFIG_DIR not set, then run `moxi usage accounts`. If it is meant to "
        "stay, give the folder an account of its own: run `moxi config set moxi accounts "
        "--add \"{id = 'claude-2', harness = 'claude', name = 'Claude Code 2', home = "
        "'default'}\"`. The id and the name may be others, but the id not claude again.")

    reread, add = moxi_commands(ways)
    assert core_cli.main(add) == 0
    [account] = [found for found in accounts.all_accounts() if found.harness == "claude"]
    assert (account.id, account.home, account.configured) == ("claude-2", "default", True)
    at_clock(monkeypatch, NOW + 2 * HOUR)
    capsys.readouterr()
    assert core_cli.main(reread) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Claude Code 2 (claude-2, claude): signed in, tier max, provider plan max_20x"]


@pytest.mark.parametrize("dir_name", ["moved", "o'moved"])
def test_with_no_accounts_list_the_read_and_the_words_follow_the_harness_variable(
        tmp_path, monkeypatch, dir_name):
    home = tmp_path / dir_name
    answers = {"main": said("third.person@example.invalid"), dir_name: said(ADA)}
    fake_homes(monkeypatch, answers)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    assert read(NOW)["claude"].state == signin.SIGNED_IN
    answers["main"] = said(OTHER)                  # the default folder is not this account's
    assert read(NOW + HOUR)["claude"].changed_since is None and spans() == []
    answers[dir_name] = said(OTHER)
    result = read(NOW + 2 * HOUR)["claude"]
    assert result.changed_since == NOW + HOUR

    ways = signin.fix(result)
    assert f"run `claude auth login` with CLAUDE_CONFIG_DIR set to {home}, then" in ways
    quote = "'''" if "'" in dir_name else "'"
    row = re.search(r'--add "(.*?)"`', ways)
    assert row is not None and f"home = {quote}{home}{quote}}}" in row[1]
    assert core_cli.main(["config", "set", "moxi", "accounts", "--add", row[1]]) == 0
    [account] = [found for found in accounts.all_accounts() if found.harness == "claude"]
    assert (account.id, account.configured) == ("claude-2", True)
    assert account.source_root == accounts.normalize(home / "projects")
    assert read(NOW + 3 * HOUR)["claude-2"].changed_since is None


@pytest.mark.parametrize("plan_row", [False, True], ids=["no-plan-row", "plan-row"])
def test_a_listed_accounts_words_name_the_row_to_edit_and_its_file(
        tmp_path, monkeypatch, capsys, plan_row):
    core_accounts(tmp_path, two=True)
    plan_file = None
    if plan_row:
        plan_file = write_config('[[usage_account]]\nid = "backup"\nplan = {tier = "max"}\n')
    line, ways = changed_words("backup", monkeypatch)
    home = accounts.normalize(tmp_path / "backup")
    plan_words = ("Change it too in its [[usage_account]] row, in the file `moxi config "
                  "usage path` names. " if plan_row else "")
    assert "Its readings count for no account until a read shows its own sign-in" in line
    assert (
        f"sign the folder back in: run `claude auth login` with CLAUDE_CONFIG_DIR set to "
        f"{home}, then run `moxi usage accounts`. If it is meant to stay, give the folder "
        "an account of its own: edit the file `moxi config moxi path` names by hand, and "
        "in the [[accounts]] row whose id is backup change the id to a new one: not main "
        "or backup, nor one used before, nor a harness's name. " + plan_words
        + "A queue entry whose usage_account is backup needs the new id too.") in ways

    reread, *file_commands = moxi_commands(ways)
    assert len(file_commands) == (2 if plan_row else 1)
    for command in file_commands:                  # what the words say to edit by hand
        capsys.readouterr()
        assert core_cli.main(command) == 0
        file = Path(capsys.readouterr().out.strip())
        text = file.read_text(encoding="utf-8")
        assert text.count('id = "backup"') == 1
        file.write_text(text.replace('id = "backup"', 'id = "second"'), encoding="utf-8")
    assert (file == plan_file) is plan_row
    at_clock(monkeypatch, NOW + 2 * HOUR)
    assert core_cli.main(reread) == 0
    out = capsys.readouterr().out.splitlines()
    assert "Backup (second, claude): signed in, tier max, provider plan max_20x" in out


def test_an_account_only_usage_lists_is_changed_in_usages_own_file(tmp_path, monkeypatch):
    write_config('[[usage_account]]\nid = "own"\nname = "Own"\nharness = "claude"\n'
                 f"home = {toml_string(tmp_path / 'main')}\ndefault = true\n")
    _, ways = changed_words("own", monkeypatch)
    assert ("edit the file `moxi config usage path` names by hand, and in the "
            "[[usage_account]] row whose id is own change the id") in ways
    assert ways.count("[[usage_account]]") == 1 and "moxi config moxi path" not in ways


def test_a_new_id_the_words_give_was_never_an_accounts(monkeypatch):
    moxi.config.set_value("moxi", "accounts", [
        {"id": "claude-2", "harness": "codex", "name": "Cx", "home": "default"}], by="test")
    _, ways = changed_words("claude", monkeypatch)
    assert "{id = 'claude-3', harness = 'claude'," in ways


def test_the_words_name_the_ids_used_before_that_no_list_has_now(tmp_path, monkeypatch):
    fake_homes(monkeypatch, {"main": said(ADA)})
    read(NOW - 3 * HOUR)                           # the harness's own id, named by its rule
    for old in ("older", "old"):
        moxi.config.set_value("moxi", "accounts", [
            {"id": old, "harness": "claude", "name": "Old", "home": "default"}], by="test")
        read(NOW - 2 * HOUR)
    core_accounts(tmp_path)
    _, ways = changed_words("main", monkeypatch)
    assert ("change the id to a new one: not main, nor one used before (old, older), nor a "
            "harness's name.") in ways


def test_a_harness_with_no_sign_in_command_never_has_the_words():
    for harness in ("codex", "grok"):
        assert signin._declaration(harness) is None
        assert signin.fix(signin.Result(harness, harness, signin.UNKNOWN, NOW)) == ""


@pytest.mark.parametrize("listed", [True, False], ids=["listed", "no-list"])
def test_the_room_check_does_what_the_words_say(tmp_path, monkeypatch, listed):
    if listed:
        core_accounts(tmp_path)
    name = "main" if listed else "claude"
    acc = accounts.by_id(name)
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    read(NOW)
    reset = NOW + 4 * HOUR
    store_claude_readings(acc, NOW - 10, windows=(300,), percent=50.0, reset=reset)
    answers["main"] = said(OTHER)
    read(NOW + HOUR)
    store_claude_readings(acc, NOW + HOUR + 10, windows=(300,), percent=95.0, reset=reset)

    def room(at):
        return limits.room("claude", {"marks": [{"window": "5h", "percent": 80}]}, now=at,
                           pull=False)

    during = room(NOW + 2 * HOUR)
    assert not during.has_room
    assert during.reason == ("stale" if listed else "at-mark")
    assert during.used_percent == (50.0 if listed else 95.0)
    assert room(reset + 1).has_room


def store_rows():
    """Every table's rows of the readings store and its version, or None for no store."""
    path = readings.path()
    if not path.exists():
        return None
    conn = moxi.store.connect(path, create=False)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        return version, {name: sorted(map(repr, conn.execute(f"SELECT * FROM {name}")))
                         for name in tables}
    finally:
        conn.close()


@pytest.mark.parametrize("held", ["span", "step-seven", "none"])
def test_doctor_writes_nothing(tmp_path, monkeypatch, held):
    core_accounts(tmp_path)
    acc = accounts.by_id("main")
    answers = {"main": said(ADA)}
    fake_homes(monkeypatch, answers)
    if held == "span":
        read(NOW)
        store_claude_readings(acc, NOW + 10)
        answers["main"] = said(OTHER)
        read(NOW + HOUR)
    elif held == "step-seven":
        path = readings.path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = moxi.store.connect(path)
        try:
            moxi.store.migrate(conn, readings.STEPS[:7])
            conn.execute("INSERT INTO account_signins (usage_account_id, harness, state, "
                         "observed_at, tier) VALUES ('main', 'claude', 'signed-in', ?, "
                         "'max')", (NOW,))
        finally:
            conn.close()
        answers["main"] = said(OTHER)
    before = store_rows()
    at_clock(monkeypatch, NOW + 2 * HOUR)
    row = doctor.accounts_row()
    assert store_rows() == before
    assert row.state == ("warn" if held == "span" else "ok")
    if held == "none":
        assert before is None and not readings.path().exists()
    if held == "step-seven":
        assert before[0] == 7


def test_a_store_at_step_seven_opens_at_eight_with_its_rows_as_they_were(
        tmp_path, monkeypatch):
    core_accounts(tmp_path)
    path = readings.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = moxi.store.connect(path)
    try:
        moxi.store.migrate(conn, readings.STEPS[:7])
        conn.execute(
            "INSERT INTO account_plan_epochs (usage_account_id, harness, fingerprint, "
            "tier, windows, source, started_at) VALUES ('main', 'claude', 'f', 'max', "
            "'[]', 'signin', ?)", (NOW - 100,))
        conn.execute(
            "INSERT INTO readings (harness, limit_id, window_minutes, used_percent, "
            "observed_at, source, session_id, usage_account_id, plan_epoch_id) VALUES "
            "('claude', 'plan', 300, 5, ?, 'session-usage', 's', 'main', 1)", (NOW - 50,))
        conn.execute(
            "INSERT INTO signin_reads (usage_account_id, harness, observed_at, state, "
            "tier) VALUES ('main', 'claude', ?, 'signed-in', 'max')", (NOW - 100,))
        conn.execute(
            "INSERT INTO account_signins (usage_account_id, harness, state, observed_at, "
            "tier, confirmed_tier, last_tier_change) VALUES ('main', 'claude', "
            "'signed-in', ?, 'max', 'max', ?)", (NOW - 100, NOW - 100))
        before = {name: conn.execute(f"SELECT * FROM {name}").fetchall()
                  for name in ("account_plan_epochs", "readings", "signin_reads",
                               "account_signins")}
    finally:
        conn.close()

    conn = readings.open_store()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(readings.STEPS)
        after = {name: conn.execute(f"SELECT * FROM {name}").fetchall() for name in before}
        assert conn.execute("SELECT count(*) FROM signin_spans").fetchone() == (0,)
    finally:
        conn.close()
    assert {name: rows for name, rows in after.items() if name != "account_signins"} == {
        name: rows for name, rows in before.items() if name != "account_signins"}
    assert [row[:-2] for row in after["account_signins"]] == before["account_signins"]
    assert [row[-2:] for row in after["account_signins"]] == [(None, None)]

    fake_homes(monkeypatch, {"main": said(ADA)})
    result = read(NOW)["main"]
    assert result.changed_since is None and spans() == []
    assert query("SELECT who_digest IS NOT NULL, matched_at FROM account_signins") == [
        (1, NOW)]


# --- the name is never kept or shown ------------------------------------------------------

NAMES = ("Quillon.Varga@Example.invalid", "  marisol.ostrander@example.invalid \t",
         "Zo\u00eb.\u00c5ngstr\u00f6m@example.invalid",
         "Brennigan\ud800Holt@example.invalid")


def needles(name):
    """The name, its folded form and its part before the `@`, each in the pieces a lone
    surrogate leaves."""
    out = set()
    for form in (name.strip(), name.strip().casefold(), name.strip().lower()):
        for text in (form, form.split("@")[0]):
            out.update(piece for piece in text.split("\ud800") if len(piece) >= 4)
    return sorted(out)


def found_in_text(texts, wanted):
    """The indexes of `wanted` found in any of `texts`, case aside."""
    return sorted({n for text in texts for n, needle in enumerate(wanted)
                   if needle.casefold() in text.casefold()})


def found_in_bytes(blobs, wanted):
    hits = set()
    for blob in blobs:
        for n, needle in enumerate(wanted):
            for form in {needle, needle.casefold(), needle.lower(), needle.upper()}:
                if any(form.encode(enc) in blob for enc in ("utf-8", "utf-16-le")):
                    hits.add(n)
    return sorted(hits)


def table_texts(path):
    if not path.exists():
        return []
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")]
        return [repr(conn.execute(f"SELECT * FROM {name}").fetchall()) for name in tables]
    finally:
        conn.close()


def file_bytes(path):
    out = []
    for suffix in ("", "-wal"):
        part = path.with_name(path.name + suffix)
        if part.exists():
            out.append(part.read_bytes())
    return out


def plain(value):
    """A JSON value as text with every character as itself."""
    return json.dumps(value, ensure_ascii=False)


@pytest.mark.parametrize("name", NAMES, ids=["mixed-case", "spaces", "non-ascii",
                                             "lone-surrogate"])
def test_the_signed_in_name_is_kept_and_shown_nowhere(tmp_path, monkeypatch, capsys,
                                                      caplog, name):
    from moxi_sessions import api as sessions

    caplog.set_level(logging.DEBUG)
    core_accounts(tmp_path, two=True)
    main = accounts.by_id("main")
    transcript = sessions.testing.ClaudeTranscript(
        main.source_root, session_id="0190b000-0000-7000-8000-0000000000e1",
        start=NOW + 10)
    transcript.user("go")
    transcript.assistant("ok", usage=sessions.testing.usage(output=3))
    transcript.write()
    shown: list = []
    answers = {"main": said(name), "backup": said(OTHER)}
    fake_homes(monkeypatch, answers)

    def keep(found):
        for result in found.values():
            shown.extend([repr(result), plain(result.as_dict())])

    keep(read(NOW))                                              # the first read
    keep(read(NOW + HOUR, persist=False))
    answers["backup"] = said(name)
    keep(read(NOW + HOUR))                                       # a match, and a change
    answers["main"] = said(signed_in=False)[:-1] + f', "email": {json.dumps(name)}}}'
    keep(read(NOW + 2 * HOUR))                                   # signed out
    answers["main"] = ("not json: " + name).encode("utf-8", "surrogatepass")
    keep(read(NOW + 3 * HOUR))                                   # unparsable
    answers["main"] = json.dumps({"loggedIn": "yes", "email": name})
    keep(read(NOW + 4 * HOUR))                                   # loggedIn not a boolean
    answers["main"] = subprocess.TimeoutExpired(
        ["claude"], 15.0, output=json.dumps({"email": name}).encode("ascii"))
    keep(read(NOW + 5 * HOUR))                                   # a timeout with output
    answers["main"] = said(name)

    def broken(*args, **kwargs):
        raise RuntimeError("the store went away")

    with monkeypatch.context() as patch:
        patch.setattr(readings, "sync_plan_epoch", broken)
        failed = read(NOW + 6 * HOUR)                            # raised inside the read
    assert failed["main"].reason == "sign-in read failed: the store went away"
    keep(failed)
    keep(read(NOW + 7 * HOUR))
    keep(read(NOW + 8 * HOUR, persist=False))
    readings.add_claude([{"kind": "five_hour", "percentUsed": 5, "resetsAt": NOW + 9000}],
                        observed_at=NOW + 7 * HOUR + 5, session_id="s", now=NOW + 8 * HOUR,
                        source_root=main.source_root, usage_account_id="main")
    index.pass_(now=NOW + 8 * HOUR, projects=None, workers=1)

    at_clock(monkeypatch, NOW + 9 * HOUR)
    for argv in (["accounts"], ["accounts", "--json"], ["limits", "--no-pull"],
                 ["limits", "--no-pull", "--json"]):
        assert cli.main(argv) == 0
        out, err = capsys.readouterr()
        shown.extend([out, err])
        if "--json" in argv:
            shown.append(plain(json.loads(out)))
    row = doctor.accounts_row()
    shown.extend([row.detail, row.fix or "", plain(pagehandlers.limits(None))])
    monkeypatch.setattr(notices, "_comms", lambda: None)
    notices.run(now=NOW + 9 * HOUR, dry_run=True)
    keep(signin.stored_all(now=NOW + 9 * HOUR))
    shown.extend(capsys.readouterr())
    shown.extend(record.getMessage() for record in caplog.records)
    shown.extend(repr(record.args) for record in caplog.records)

    wanted = needles(name)
    readings_db, index_db = readings.path(), store.index_path()
    assert index_db.exists() and readings_db.exists()
    assert found_in_text(shown, wanted) == []
    assert found_in_text(table_texts(readings_db) + table_texts(index_db), wanted) == []
    assert found_in_bytes(file_bytes(readings_db) + file_bytes(index_db), wanted) == []

    digest = signin._who_digest(name)
    if digest is None:                    # a lone surrogate names nobody
        assert query("SELECT count(*) FROM account_signins WHERE who_digest IS NOT NULL "
                     "AND usage_account_id = 'main'") == [(0,)]
        return
    assert digest == digest_of(name)
    assert found_in_text(table_texts(readings_db), [digest]) == [0]
    assert found_in_text(table_texts(index_db) + shown, [digest]) == []
    assert found_in_bytes(file_bytes(index_db), [digest]) == []
