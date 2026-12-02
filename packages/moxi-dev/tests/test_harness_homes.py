"""Harness homes and marks the test kit takes from the core table."""

from pathlib import PureWindowsPath

from moxi import _harness_rows
from moxi_dev import testing


def test_harness_homes_come_from_rows_with_home_relative_defaults():
    expected = {row["own_dir_env"]: row["own_dir"].removeprefix("~/")
                for row in _harness_rows.ROWS
                if row["own_dir_env"] and row["own_dir"].startswith("~/")}

    assert {name: testing.HARNESS_HOMES[name] for name in expected} == expected
    assert testing.HARNESS_HOMES["GROK_HOME"] == ".grok"


def test_the_run_clear_takes_each_built_in_home_and_mark():
    names = {name for row in _harness_rows.ROWS
             for name in (row["own_dir_env"], *row["tool_marks"]) if name}

    assert set(testing.cleared_names({name: "set" for name in names})) == names


def test_a_windows_source_with_only_userprofile_gets_fenced_harness_homes(monkeypatch):
    monkeypatch.setattr(testing, "WINDOWS", True)
    home = PureWindowsPath("D:/test/home")
    source = {"USERPROFILE": "C:/Users/real"}

    env = testing._fenced_env(source, home, PureWindowsPath("D:/short/run"),
                              PureWindowsPath("D:/short"), [])

    home_name = next(name for name, rel in testing.HARNESS_HOMES.items() if rel == ".")
    assert env[home_name] == str(home)
    assert env["USERPROFILE"] == str(home)
    assert env["GROK_HOME"] == str(home / ".grok")
