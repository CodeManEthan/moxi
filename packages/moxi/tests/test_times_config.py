"""The time settings through `moxi config`, the `moxi` console script's `TZ` step, and
the doctor's time row."""

from __future__ import annotations

import sys

import pytest

from moxi import _machine, cli, config, times
from moxi.doctor import _run

from test_times import fake_machine


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(times, "_run", {"zone": None, "ignored": None})
    monkeypatch.setattr(times, "_loaded", [None, False])
    monkeypatch.setattr(_machine, "_readers", [])


def _file():
    return config._config_file("moxi")


# -- moxi config ------------------------------------------------------------------------

def test_set_and_unset_through_moxi_config(capsys):
    assert cli.main(["config", "set", "moxi", "time.zone", "America/Chicago"]) == 0
    assert cli.main(["config", "set", "moxi", "time.clock", "12-hour"]) == 0
    settings = config.load("moxi", config._core_schema())
    assert (settings["time.zone"], settings["time.clock"]) == ("America/Chicago", "12-hour")
    assert cli.main(["config", "unset", "moxi", "time.zone"]) == 0
    assert config.load("moxi", config._core_schema())["time.zone"] == "machine"


def test_set_refuses_an_unknown_zone_and_leaves_the_file(capsys):
    assert cli.main(["config", "set", "moxi", "time.zone", "Asia/Kolkata"]) == 0
    before = _file().read_bytes()
    assert cli.main(["config", "set", "moxi", "time.zone", "Mars/Base"]) != 0
    err = capsys.readouterr().err
    assert "Mars/Base" in err and "America/Chicago" in err
    assert _file().read_bytes() == before


def test_set_refuses_an_unknown_clock():
    assert cli.main(["config", "set", "moxi", "time.clock", "13-hour"]) != 0
    assert not _file().exists()


def test_check_refuses_the_same_zone_in_a_hand_edited_file(capsys):
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text('[time]\nzone = "Mars/Base"\n')
    assert cli.main(["config", "moxi", "check"]) == 1
    assert "Mars/Base" in capsys.readouterr().err
    _file().write_text('[time]\nzone = "UTC"\n')
    assert cli.main(["config", "moxi", "check"]) == 0


def test_set_and_check_run_one_check():
    assert config._schema_of("moxi")[1] == config._check_target("moxi", None)
    assert config._check_target("moxi", None) == "moxi.times:check_config"


# -- the run zone -----------------------------------------------------------------------

def _no_side_steps(monkeypatch):
    monkeypatch.setattr(cli, "_tell_strays", lambda argv: None)
    monkeypatch.setattr(cli, "_record_terminal", lambda argv: None)
    monkeypatch.setattr(cli, "_main", lambda argv: 0)


def test_the_console_script_reads_tz(monkeypatch):
    _no_side_steps(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["moxi", "version"])
    monkeypatch.setenv("TZ", ":Asia/Kolkata")
    assert cli.main() == 0
    assert times._run["zone"] == "Asia/Kolkata"


def test_main_in_process_reads_no_tz(monkeypatch):
    _no_side_steps(monkeypatch)
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    assert cli.main(["version"]) == 0
    assert times._run["zone"] is None


# -- the doctor's time row --------------------------------------------------------------

def test_the_row_names_the_machine_and_its_sources(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata", "12-hour")
    row = _run.time_row()
    assert (row.module, row.name, row.state) == ("moxi", "time", "ok")
    assert row.detail == ("Asia/Kolkata, from the machine (a fake source); "
                          "12-hour, from a fake locale")


def test_the_row_names_a_setting(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata", "12-hour")
    config.set_value("moxi", "time.zone", "America/Chicago", by="test")
    config.set_value("moxi", "time.clock", "24-hour", by="test")
    row = _run.time_row()
    assert row.detail == ("America/Chicago, set in time.zone; 24-hour, set in time.clock")


def test_the_row_fails_on_a_hand_edited_bad_zone(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata")
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text('[time]\nzone = "Mars/Base"\n')
    row = _run.time_row()
    assert row.state == "fail"
    assert "time.zone = 'Mars/Base'" in row.detail
    assert row.problem == "The configured time zone is unknown"
    assert row.fix.startswith("moxi config set moxi time.zone <name>")
    assert row.fix_command is None


def test_the_row_warns_on_a_fallback_and_an_ignored_tz(monkeypatch):
    readers = fake_machine(monkeypatch, "Etc/GMT+6")
    readers[0].read = lambda: _machine.Answer("Etc/GMT+6", "no zone named", fell_back=True)
    times.use_run_zone("CST6CDT,M3.2.0,M11.1.0")
    row = _run.time_row()
    assert row.state == "warn"
    assert "no daylight saving" in row.detail
    assert "TZ=CST6CDT,M3.2.0,M11.1.0" in row.detail
    assert row.problem == ("The time zone lacks daylight saving rules and "
                           "TZ names an unknown time zone")
    assert "moxi config set moxi time.zone" in row.fix_words
    assert row.fix_command is None


def test_the_row_names_a_run_zone(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata")
    times.use_run_zone("UTC")
    assert _run.time_row().detail.startswith("UTC, from TZ in this command's environment")


def test_the_row_warns_on_a_forced_clock(monkeypatch):
    readers = fake_machine(monkeypatch, "UTC")
    readers[1].read = lambda: _machine.Answer("24-hour", "AppleICUForce24HourTime in x",
                                              forced=("24-hour", "12-hour"))
    row = _run.time_row()
    assert row.state == "warn"
    assert "forces 24-hour while its locale prefers 12-hour" in row.detail
    assert row.problem == "The system overrides its clock format"
    assert row.fix_words == "Set Moxi to use the system's 24-hour clock"
    assert row.fix_command == "moxi config set moxi time.clock 24-hour"


def test_the_row_offers_a_clock_when_the_system_gives_no_format(monkeypatch):
    readers = fake_machine(monkeypatch, "UTC")
    readers[1].read = lambda: _machine.Answer("24-hour", "no clock format", fell_back=True)
    row = _run.time_row()
    assert row.problem == "The system gives no clock format"
    assert row.fix_words == ("Switch Moxi to 12-hour time, or keep 24-hour time with "
                             "moxi config set moxi time.clock 24-hour")
    assert row.fix_command == "moxi config set moxi time.clock 12-hour"


def test_the_row_puts_both_zone_and_clock_fallback_commands_in_words(monkeypatch):
    readers = fake_machine(monkeypatch, "Etc/GMT+6")
    readers[0].read = lambda: _machine.Answer("Etc/GMT+6", "no zone named", fell_back=True)
    readers[1].read = lambda: _machine.Answer("24-hour", "no clock format", fell_back=True)
    row = _run.time_row()
    assert row.state == "warn"
    assert row.problem == ("The time zone lacks daylight saving rules and "
                           "the system gives no clock format")
    assert row.fix_words == (
        "Set a named time zone with moxi config set moxi time.zone <name> "
        f"({times.ZONE_FIX}), then switch Moxi to 12-hour time with "
        "moxi config set moxi time.clock 12-hour, or keep 24-hour time with "
        "moxi config set moxi time.clock 24-hour"
    )
    assert row.fix_command is None


def test_the_row_puts_the_forced_clock_command_after_tz_advice(monkeypatch):
    readers = fake_machine(monkeypatch, "UTC")
    readers[1].read = lambda: _machine.Answer("24-hour", "AppleICUForce24HourTime in x",
                                              forced=("24-hour", "12-hour"))
    times.use_run_zone("CST6CDT,M3.2.0,M11.1.0")
    row = _run.time_row()
    assert row.state == "warn"
    assert row.problem == "TZ names an unknown time zone and the system overrides its clock format"
    assert row.fix_words == ("Give TZ an IANA name such as America/Chicago, or unset it, then "
                             "set Moxi to use the system's 24-hour clock with "
                             "moxi config set moxi time.clock 24-hour")
    assert row.fix_command is None


def test_moxi_doctor_shows_the_time_row(monkeypatch):
    fake_machine(monkeypatch, "Asia/Kolkata", "12-hour")
    rows = [row for row in _run.run(["moxi"]) if row.name == "time"]
    assert [row.state for row in rows] == ["ok"]
