"""Muse's limits from `muse usage --json`: the decoder's field rules, the reader row
driven through a fake `moxi.proc.run`, and a page-shell check that no test starts a
real `muse`. Every reply is made up from the documented shape."""

from __future__ import annotations

import json
import logging
import os
import subprocess

import pytest

from moxi_usage import limit_commands, muse_limits, readings
from moxi_usage import limits as limits_mod
from moxi_usage.cli import limits_lines

NOW = 1893456000.0                      # 2030-01-01T00:00:00Z
AS_OF_MS = int(NOW * 1000)
HOUR_MS = 3_600_000
SECRET_EMAIL = "someone@example.invalid"
SECRET_TOKEN = "tok-example-0000"


def reply(**over):
    body = {"schemaVersion": 1, "asOfMs": AS_OF_MS, "tier": "Example Tier",
            "source": "example", "hint": None, "reason": None,
            "account": {"email": SECRET_EMAIL, "token": SECRET_TOKEN},
            "allowance": {
                "weekly": {"usedPercent": 40, "resetsAtMs": AS_OF_MS + 48 * HOUR_MS},
                "window": {"usedPercent": 10, "resetsAtMs": AS_OF_MS + 2 * HOUR_MS}}}
    body.update(over)
    return json.dumps(body)


def decode(text):
    return muse_limits.decode(text, observed_at=NOW, usage_account_id="muse",
                              source_root="/example/muse")


def by_slot(decoded):
    return {reading.slot: reading for reading in decoded.readings}


def test_weekly_is_seven_days_and_window_has_no_made_up_length():
    found = decode(reply())
    assert found.left_out == () and found.outcome is None
    week, window = by_slot(found)["weekly"], by_slot(found)["window"]
    assert (week.harness, week.limit_id, week.window_minutes) == ("muse", "allowance", 10080)
    assert week.used_percent == 40.0 and week.resets_at == NOW + 48 * 3600
    assert week.plan_type == "Example Tier" and week.source == "muse-usage"
    assert week.observed_at == NOW and week.extra is None
    assert (window.window_minutes, window.slot, window.used_percent) == (None, "window", 10.0)


@pytest.mark.parametrize(("minutes", "label"), [(300, "5h"), (180, "180m"), (1, "1m")])
def test_window_takes_the_length_muse_gives(minutes, label):
    allowance = {"window": {"usedPercent": 5, "resetsAtMs": AS_OF_MS + HOUR_MS // 60,
                            "windowDurationMins": minutes}}
    (window,) = decode(reply(allowance=allowance)).readings
    assert window.window_minutes == minutes
    assert limits_mod.label(window.window_minutes, window.limit_id, window.slot) == label


def test_window_with_no_length_is_labelled_window():
    (window,) = decode(reply(allowance={"window": {"usedPercent": 5,
                                                   "resetsAtMs": AS_OF_MS + HOUR_MS}})).readings
    assert limits_mod.label(window.window_minutes, window.limit_id, window.slot) == "window"


@pytest.mark.parametrize("bad", [0, 10081, 2.5, True, "300"])
def test_a_length_that_does_not_read_leaves_the_window_out(bad):
    allowance = {"weekly": {"usedPercent": 1, "resetsAtMs": AS_OF_MS + HOUR_MS},
                 "window": {"usedPercent": 1, "resetsAtMs": AS_OF_MS + HOUR_MS,
                            "windowDurationMins": bad}}
    found = decode(reply(allowance=allowance))
    assert set(by_slot(found)) == {"weekly"} and found.left_out == ("window",)


def test_a_reset_past_the_length_does_not_fit():
    allowance = {"weekly": {"usedPercent": 1, "resetsAtMs": AS_OF_MS + 7 * 24 * HOUR_MS + 2 * 60_000},
                 "window": {"usedPercent": 1, "resetsAtMs": AS_OF_MS + 3 * HOUR_MS,
                            "windowDurationMins": 120}}
    found = decode(reply(allowance=allowance))
    assert found.readings == () and found.left_out == ("weekly", "window")


def test_a_reset_within_a_minute_of_the_length_fits_and_no_length_has_no_check():
    allowance = {"weekly": {"usedPercent": 1, "resetsAtMs": AS_OF_MS + 7 * 24 * HOUR_MS + 30_000},
                 "window": {"usedPercent": 1, "resetsAtMs": AS_OF_MS + 30 * 24 * HOUR_MS}}
    assert set(by_slot(decode(reply(allowance=allowance)))) == {"weekly", "window"}


@pytest.mark.parametrize("part", [
    {"usedPercent": -1, "resetsAtMs": AS_OF_MS + HOUR_MS},
    {"usedPercent": "40", "resetsAtMs": AS_OF_MS + HOUR_MS},
    {"usedPercent": True, "resetsAtMs": AS_OF_MS + HOUR_MS},
    {"usedPercent": 40},
    {"usedPercent": 40, "resetsAtMs": "soon"},
    "not an object",
])
def test_a_window_that_does_not_read_is_left_out_by_name(part):
    allowance = {"weekly": part, "window": {"usedPercent": 1, "resetsAtMs": AS_OF_MS + HOUR_MS}}
    found = decode(reply(allowance=allowance))
    assert set(by_slot(found)) == {"window"} and found.left_out == ("weekly",)


def test_a_percent_past_100_is_kept():
    allowance = {"weekly": {"usedPercent": 112.5, "resetsAtMs": AS_OF_MS + HOUR_MS}}
    assert decode(reply(allowance=allowance)).readings[0].used_percent == 112.5


@pytest.mark.parametrize("version", [2, 0, "1", True, None])
def test_only_schema_version_1_is_read(version):
    found = decode(reply(schemaVersion=version))
    assert found.readings == () and found.outcome is None


@pytest.mark.parametrize("allowance", [None, "missing"])
def test_no_allowance_is_no_data(allowance):
    body = json.loads(reply())
    if allowance == "missing":
        del body["allowance"]
    else:
        body["allowance"] = None
    assert decode(json.dumps(body)).outcome == muse_limits.NO_DATA


def test_unknown_extra_fields_are_read_past_and_no_tier_is_no_plan_type():
    body = json.loads(reply(tier=None, futureField={"x": 1}))
    body["allowance"]["weekly"]["futureField"] = 7
    found = decode(json.dumps(body).encode())
    assert len(found.readings) == 2 and found.readings[0].plan_type is None


def test_no_as_of_checks_the_fit_against_the_read_time():
    body = json.loads(reply())
    del body["asOfMs"]
    assert len(decode(json.dumps(body)).readings) == 2


# --- the reader row, through a fake run ------------------------------------------------

@pytest.fixture
def fake_muse(monkeypatch, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("muse", "muse.exe"):
        (bin_dir / name).write_text("", encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    calls = []
    script = {"version": b"muse 1.5.0\n", "usage": reply().encode(), "code": 0}

    def run(argv, *, timeout_s, env=None, cwd=None, leave_tree=False, on_start=None):
        calls.append({"argv": list(argv), "env": env, "leave_tree": leave_tree})
        if argv[1] == "--version":
            return subprocess.CompletedProcess(argv, 0, script["version"], b"")
        return subprocess.CompletedProcess(argv, script["code"], script["usage"],
                                           f"{SECRET_EMAIL} {SECRET_TOKEN}".encode())

    monkeypatch.setattr(limit_commands.proc, "run", run)
    monkeypatch.setattr(limits_mod, "_turns_available", lambda _settings: True)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("META_API_KEY", "example-key")
    monkeypatch.delenv("MUSE_NO_AUTO_UPDATE", raising=False)
    env = dict(os.environ)
    return {"calls": calls, "script": script, "env": env}


def read(fake):
    reader = limit_commands.reader_for("muse")
    return limit_commands.read_one(reader, usage_account_id="muse",
                                   source_root="/example/muse", now=NOW, days=8,
                                   env=fake["env"])


def test_the_row_runs_muse_usage_json_with_update_off_and_no_api_key(fake_muse):
    reader = limit_commands.reader_for("muse")
    assert (reader.min_version, reader.extra_flags) == ((1, 5, 0), ())
    assert (reader.pull_after_key, reader.switch_key) == ("limits.muse_pull_after_s",
                                                          "limits.pull_muse")
    result = read(fake_muse)
    assert result.outcome == "ok" and result.added == 2
    version, usage = fake_muse["calls"]
    assert version["argv"][1:] == ["--version"] and usage["argv"][1:] == ["usage", "--json"]
    for call in (version, usage):
        assert call["leave_tree"] is True
        assert call["env"]["MUSE_NO_AUTO_UPDATE"] == "1"
        assert "META_API_KEY" not in call["env"]
    assert "MUSE_NO_AUTO_UPDATE" not in os.environ


def test_no_data_is_its_own_outcome_with_fixed_words(fake_muse):
    fake_muse["script"]["usage"] = json.dumps({"schemaVersion": 1, "allowance": None}).encode()
    result = read(fake_muse)
    assert result.outcome == "no-data"
    assert result.reason == ("Muse sent no usage data; it can do that before the first use "
                             "in a new window")


def test_an_older_muse_reads_too_old(fake_muse):
    fake_muse["script"]["version"] = b"muse 1.4.9\n"
    result = read(fake_muse)
    assert result.outcome == "too-old" and len(fake_muse["calls"]) == 1
    assert "muse 1.4.9 is older than 1.5.0" in result.reason


def test_limits_shows_muse_rows_and_keeps_no_secret(fake_muse, caplog):
    caplog.set_level(logging.DEBUG)
    got = limits_mod.limits(harness="muse", now=NOW, env=fake_muse["env"])
    labels = [(row.label, row.state) for row in got.rows]
    assert labels == [("7d", "fresh"), ("window", "fresh")]
    text = "\n".join(limits_lines(got))
    assert text.startswith("muse") and "window 10% used" in text
    dumped = json.dumps([row.as_dict() for row in got.rows], default=str)
    db = readings.path(fake_muse["env"]).read_bytes()
    for secret in (SECRET_EMAIL, SECRET_TOKEN):
        assert secret not in text and secret not in dumped and secret not in caplog.text
        assert secret.encode() not in db


def test_limits_without_a_shorter_reading_shows_the_weekly_row_alone(fake_muse):
    fake_muse["script"]["usage"] = reply(allowance={
        "weekly": {"usedPercent": 40, "resetsAtMs": AS_OF_MS + HOUR_MS}}).encode()
    got = limits_mod.limits(harness="muse", now=NOW, env=fake_muse["env"])
    assert [row.label for row in got.rows] == ["7d"]


def test_limits_with_muse_not_installed_says_so_on_the_weekly_row(fake_muse, tmp_path):
    env = dict(fake_muse["env"], PATH=str(tmp_path / "empty"))
    got = limits_mod.limits(harness="muse", now=NOW, env=env)
    (row,) = got.rows
    assert (row.label, row.state) == ("7d", "unavailable")
    assert "is not installed, or muse is not on PATH" in row.reason


def test_a_page_shell_polling_limits_never_runs_muse_from_outer_path(
        tmp_path_factory, monkeypatch):
    """A real page shell polling the limits stream hits its own harness stand-in and
    never starts a `muse` on the outer PATH."""
    shell_mod = pytest.importorskip("moxi_ui.testing.shell", reason="ui is not installed")
    from moxi_dev.testing import console_script, short_dir

    with short_dir("outer-muse-") as outer_dir:
        called = outer_dir / "called.txt"
        console_script(
            outer_dir, "muse",
            f"import sys\n"
            f"with open({str(called)!r}, 'a', encoding='utf-8') as fh:\n"
            f"    fh.write(' '.join(sys.argv[1:]) + '\\n')\n"
            f"if sys.argv[1:] == ['--version']:\n"
            f"    print('muse 1.5.0')\n"
            f"else:\n"
            f"    print({reply()!r})\n",
        )
        monkeypatch.setenv("PATH", os.pathsep.join((str(outer_dir),
                                                    os.environ.get("PATH", ""))))
        home = tmp_path_factory.mktemp("muse-page-shell")
        with shell_mod.TestShell(home, anchor_at_home=True) as shell:
            with shell.session().stream("/m/usage/api/events") as stream:
                assert stream.status == 200
                _name, data = stream.until(lambda event, _data: event == "limits")
        assert not called.exists(), f"outer muse ran: {called.read_text(encoding='utf-8')}"
        muse_rows = [row for row in data["rows"] if row["harness"] == "muse"]
        assert len(muse_rows) == 1
        assert muse_rows[0]["state"] == "unavailable"
        assert muse_rows[0]["reason"].startswith("muse --version ")
