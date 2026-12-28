"""Antigravity's limits from `agy usage --json`: the decoder's field rules, and the
reader row driven through a fake `moxi.proc.run`, so no test starts a real `agy`.
Every reply is made up from the documented shape."""

from __future__ import annotations

import json
import logging
import os
import subprocess

import pytest

from moxi_usage import antigravity_limits, limit_commands, readings
from moxi_usage import limits as limits_mod
from moxi_usage.cli import limits_lines

NOW = 1893456000.0                      # 2030-01-01T00:00:00Z
SECRET_EMAIL = "someone@example.invalid"
SECRET_TOKEN = "tok-example-0000"
RESET_WEEK = "2030-01-04T00:00:00Z"
RESET_5H = "2030-01-01T03:00:00Z"


def bucket(bucket_id, window, **over):
    body = {"id": bucket_id, "name": "Example Limit", "description": SECRET_EMAIL,
            "window": window, "remaining_fraction": 0.75}
    body.update(over)
    return {key: value for key, value in body.items() if value is not None}


def reply(groups=None, **over):
    if groups is None:
        groups = [
            {"name": "Example Gemini Group", "description": "Example models",
             "buckets": [bucket("gemini-weekly", "weekly", reset_time=RESET_WEEK),
                         bucket("gemini-5h", "5h", remaining_fraction=0.5,
                                reset_time=RESET_5H)]},
            {"name": "Claude and GPT models", "description": "Example models",
             "buckets": [bucket("3p-weekly", "weekly", remaining_fraction=1),
                         bucket("3p-5h", "5h", remaining_fraction=1)]}]
    body = {"conversation_id": "", "status": "SUCCESS", "response": SECRET_TOKEN,
            "num_turns": 0, "account": {"email": SECRET_EMAIL, "token": SECRET_TOKEN},
            "command": {"name": "usage", "data": {"description": "Example",
                                                  "groups": groups}}}
    body.update(over)
    return json.dumps(body)


def decode(text):
    return antigravity_limits.decode(text, observed_at=NOW, usage_account_id="antigravity",
                                     source_root="/example/agy")


def by_window(decoded):
    return {(r.limit_id, r.window_minutes): r for r in decoded.readings}


def test_both_groups_give_a_weekly_and_a_five_hour_reading():
    found = decode(reply())
    assert found.left_out == () and found.outcome is None
    rows = by_window(found)
    assert set(rows) == {("gemini", 10080), ("gemini", 300), ("3p", 10080), ("3p", 300)}
    week = rows[("gemini", 10080)]
    assert (week.harness, week.slot, week.source) == ("antigravity", "weekly", "agy-usage")
    assert week.used_percent == pytest.approx(25.0)
    assert week.resets_at == 1893715200.0 and week.observed_at == NOW
    assert json.loads(week.extra) == {"group": "Example Gemini Group"}
    assert rows[("gemini", 300)].used_percent == pytest.approx(50.0)
    assert rows[("3p", 300)].used_percent == 0.0
    assert json.loads(rows[("3p", 10080)].extra) == {"group": "Claude and GPT models"}
    assert week.plan_type is None


def test_labels_follow_the_main_limit_rule():
    rows = by_window(decode(reply()))
    got = {key: limits_mod.label(r.window_minutes, r.limit_id, r.slot) for key, r in rows.items()}
    assert got == {("gemini", 10080): "7d", ("gemini", 300): "5h",
                   ("3p", 10080): "7d 3p", ("3p", 300): "5h 3p"}


def test_a_disabled_bucket_has_no_percent_and_no_reset_whatever_its_fraction():
    groups = [{"name": "G", "buckets": [
        bucket("gemini-5h", "5h", disabled=True, remaining_fraction=1, reset_time=RESET_5H)]}]
    (found,) = decode(reply(groups)).readings
    assert (found.used_percent, found.resets_at) == (None, None)
    assert json.loads(found.extra) == {"disabled": True, "group": "G"}


@pytest.mark.parametrize("reset", [None, "", "1970-01-01T00:00:00Z"])
def test_no_reset_time_or_the_epoch_is_stored_with_no_reset(reset):
    groups = [{"name": "G", "buckets": [bucket("3p-weekly", "weekly", reset_time=reset)]}]
    (found,) = decode(reply(groups)).readings
    assert found.resets_at is None and found.used_percent == pytest.approx(25.0)


def test_no_remaining_fraction_is_stored_with_no_percent():
    groups = [{"name": "G", "buckets": [
        bucket("gemini-weekly", "weekly", remaining_fraction=None, reset_time=RESET_WEEK)]}]
    (found,) = decode(reply(groups)).readings
    assert found.used_percent is None and found.resets_at == 1893715200.0


@pytest.mark.parametrize("over", [
    {"remaining_fraction": 1.5}, {"remaining_fraction": -0.1}, {"remaining_fraction": "1"},
    {"remaining_fraction": True}, {"reset_time": "soon"}, {"reset_time": 5},
    {"reset_time": "2030-01-04T00:00:00"}, {"window": "daily"}, {"window": "5h"},
])
def test_a_bucket_that_does_not_read_is_left_out_by_its_id(over):
    bad = dict(bucket("gemini-weekly", "weekly"), **over)
    groups = [{"name": "G", "buckets": [bad,
                                        bucket("3p-weekly", "weekly")]}]
    found = decode(reply(groups))
    assert set(by_window(found)) == {("3p", 10080)}
    assert found.left_out == ("gemini-weekly",)


@pytest.mark.parametrize(("bucket_id", "named"), [
    ("gemini", "gemini"), ("-weekly", "-weekly"), ("Gemini-weekly", "a bucket"),
    ("x" * 33 + "-weekly", "a bucket"), ("has space-weekly", "a bucket"), (7, "a bucket")])
def test_an_id_that_does_not_name_a_limit_is_left_out(bucket_id, named):
    groups = [{"name": "G", "buckets": [bucket(bucket_id, "weekly"),
                                        bucket("3p-weekly", "weekly")]}]
    found = decode(reply(groups))
    assert set(by_window(found)) == {("3p", 10080)} and found.left_out == (named,)


def test_a_new_group_reads_under_its_own_id_and_unknown_fields_are_read_past():
    groups = [{"name": "Later", "futureField": 1,
               "buckets": [bucket("new_group-weekly", "weekly", futureField={"x": 1})]}]
    (found,) = decode(reply(groups, futureField=[1]).encode()).readings
    assert (found.limit_id, found.window_minutes) == ("new_group", 10080)


def test_a_group_with_no_buckets_adds_nothing():
    groups = [{"name": "Workspace pool"}, {"name": "Empty", "buckets": []},
              {"name": "G", "buckets": [bucket("gemini-weekly", "weekly")]}]
    found = decode(reply(groups))
    assert len(found.readings) == 1 and found.left_out == ()


@pytest.mark.parametrize("groups", [[], [{"name": "Workspace pool", "buckets": []}]])
def test_a_reply_with_no_bucket_holds_no_reading(groups):
    found = decode(reply(groups))
    assert found.readings == () and found.outcome is None


@pytest.mark.parametrize("status", ["ERROR", "", None, "success"])
def test_a_status_other_than_success_is_failed(status):
    assert decode(reply(status=status)).outcome == "failed"


@pytest.mark.parametrize("text", ["[]", '{"status": "SUCCESS"}',
                                  '{"status": "SUCCESS", "command": {"data": {}}}'])
def test_a_reply_of_another_shape_reads_nothing(text):
    found = decode(text)
    assert found.readings == () and found.outcome is None


# --- the reader row, through a fake run ------------------------------------------------

@pytest.fixture
def fake_agy(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("agy", "agy.exe"):
        (bin_dir / name).write_text("", encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    calls = []
    script = {"version": b"agy 1.6.0\n", "usage": reply().encode(), "code": 0}

    def run(argv, *, timeout_s, env=None, cwd=None, leave_tree=False, on_start=None):
        calls.append({"argv": list(argv), "env": env, "leave_tree": leave_tree, "cwd": cwd})
        if argv[1] == "--version":
            return subprocess.CompletedProcess(argv, 0, script["version"], b"")
        return subprocess.CompletedProcess(argv, script["code"], script["usage"],
                                           f"{SECRET_EMAIL} {SECRET_TOKEN}".encode())

    monkeypatch.setattr(limit_commands.proc, "run", run)
    monkeypatch.setattr(limits_mod, "_turns_available", lambda _settings: True)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.delenv("AGY_CLI_DISABLE_AUTO_UPDATE", raising=False)
    env = dict(os.environ)
    return {"calls": calls, "script": script, "env": env}


def read(fake):
    reader = limit_commands.reader_for("antigravity")
    return limit_commands.read_one(reader, usage_account_id="antigravity",
                                   source_root="/example/agy", now=NOW, days=8,
                                   env=fake["env"])


def test_the_row_runs_agy_usage_json_with_update_off(fake_agy):
    reader = limit_commands.reader_for("antigravity")
    assert (reader.min_version, reader.extra_flags, reader.drop_env) == ((1, 5, 22), (), ())
    assert (reader.pull_after_key, reader.switch_key) == (
        "limits.antigravity_pull_after_s", "limits.pull_antigravity")
    result = read(fake_agy)
    assert result.outcome == "ok" and result.added == 4 and result.version == "1.6.0"
    version, usage = fake_agy["calls"]
    assert os.path.basename(version["argv"][0]).startswith("agy")
    assert version["argv"][1:] == ["--version"] and usage["argv"][1:] == ["usage", "--json"]
    for call in (version, usage):
        assert call["leave_tree"] is True
        assert call["env"]["AGY_CLI_DISABLE_AUTO_UPDATE"] == "true"
        assert call["cwd"] == limit_commands.commands_dir(fake_agy["env"])
    assert "AGY_CLI_DISABLE_AUTO_UPDATE" not in os.environ


def test_an_older_agy_reads_too_old_and_runs_no_usage(fake_agy):
    fake_agy["script"]["version"] = b"agy 1.5.21\n"
    result = read(fake_agy)
    assert result.outcome == "too-old" and len(fake_agy["calls"]) == 1
    assert result.reason == ("agy 1.5.21 is older than 1.5.22, the first with agy usage "
                             "--json; update Antigravity")


def test_exit_2_is_failed_asking_whether_agy_is_signed_in(fake_agy):
    fake_agy["script"].update(code=2, usage=b"")
    result = read(fake_agy)
    assert (result.outcome, result.exit_code) == ("failed", 2)
    assert result.reason == "agy usage exited 2; is Antigravity signed in?"


def test_a_failed_status_is_failed_and_stores_nothing(fake_agy):
    fake_agy["script"]["usage"] = reply(status="ERROR").encode()
    result = read(fake_agy)
    assert (result.outcome, result.added) == ("failed", 0)
    assert result.reason == "agy usage exited 0; is Antigravity signed in?"


def test_a_reply_with_no_bucket_is_unsupported(fake_agy):
    fake_agy["script"]["usage"] = reply([]).encode()
    assert read(fake_agy).outcome == "unsupported"


def test_limits_shows_both_groups_and_keeps_no_secret(fake_agy, caplog):
    caplog.set_level(logging.DEBUG)
    got = limits_mod.limits(harness="antigravity", now=NOW, env=fake_agy["env"])
    assert [(row.label, row.state) for row in got.rows] == [
        ("5h", "fresh"), ("7d", "fresh"), ("5h 3p", "reset"), ("7d 3p", "reset")]
    text = "\n".join(limits_lines(got))
    assert text.startswith("antigravity") and "7d 25% used" in text
    assert "7d 3p reset since the last reading" in text
    dumped = json.dumps([row.as_dict() for row in got.rows], default=str)
    db = readings.path(fake_agy["env"]).read_bytes()
    for secret in (SECRET_EMAIL, SECRET_TOKEN):
        assert secret not in text and secret not in dumped and secret not in caplog.text
        assert secret.encode() not in db


def test_a_disabled_five_hour_bucket_reads_unavailable_with_its_reason(fake_agy):
    fake_agy["script"]["usage"] = reply([{"name": "G", "buckets": [
        bucket("gemini-weekly", "weekly", remaining_fraction=0, reset_time=RESET_WEEK),
        bucket("gemini-5h", "5h", disabled=True, remaining_fraction=1)]}]).encode()
    got = limits_mod.limits(harness="antigravity", now=NOW, env=fake_agy["env"])
    rows = {row.label: row for row in got.rows}
    assert rows["5h"].state == "unavailable"
    assert rows["5h"].reason.startswith("the harness says this window does not apply now")
    assert (rows["7d"].state, rows["7d"].used_percent) == ("fresh", 100.0)


def test_limits_with_agy_not_installed_says_so_on_both_main_rows(fake_agy, tmp_path):
    env = dict(fake_agy["env"], PATH=str(tmp_path / "empty"))
    got = limits_mod.limits(harness="antigravity", now=NOW, env=env)
    assert [(row.label, row.state) for row in got.rows] == [("5h", "unavailable"),
                                                            ("7d", "unavailable")]
    assert all("Antigravity is not installed, or agy is not on PATH" in row.reason
               for row in got.rows)
    assert fake_agy["calls"] == []


def test_turned_off_runs_no_agy(fake_agy):
    settings = {"limits.pull_antigravity": False}
    reader = limit_commands.reader_for("antigravity")
    assert limit_commands.is_on(reader, settings) is False
    assert limit_commands.is_on(reader, {}) is True
