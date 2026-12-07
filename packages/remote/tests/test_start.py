"""The start line: its text for the record's test machines, no line without one, and the
row turns asks."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

from moxi import modules, paths
from moxi_machines import api

from moxi_remote import listeners, start

moxi_turns = modules.load("turns").api
turns_listeners = importlib.import_module("moxi_turns.listeners")

RECORD = ('[machines.nas]\nos = "linux"\nroles = ["backup"]\n'
          '[machines.box-a]\nos = "linux"\nroles = ["test"]\n'
          '[machines.lab-pc]\nreach = "none"\nos = "windows"\nroles = ["test"]\n'
          '[machines.win-test]\nhost = "tester@win-test.example"\nos = "windows"\n'
          'shell = "powershell"\nroles = ["test"]\n')


def write_record(text: str) -> Path:
    path = paths.Layout("machines").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_line_names_run_and_the_test_machines_reached_by_ssh():
    write_record(RECORD)
    line = start.start_line()
    assert line == start.LINE.format(names="box-a, win-test")
    assert "moxi remote run NAME -- <command>" in line
    assert "\n" not in line and len(line) < 520


def test_no_test_machine_reached_by_ssh_means_no_line():
    write_record("")
    assert start.start_line() is None
    write_record('[machines.nas]\nos = "linux"\nroles = ["backup"]\n'
                 '[machines.lab-pc]\nreach = "none"\nos = "windows"\nroles = ["test"]\n')
    assert start.start_line() is None


def test_an_unreadable_record_gives_no_line():
    write_record('[machines.box-a]\nos = "plan9"\n')
    assert start.start_line() is None


def test_past_the_most_named_the_rest_are_counted():
    write_record("".join(f'[machines.t-{index:02}]\nos = "linux"\nroles = ["test"]\n'
                         for index in range(start.MOST_NAMED + 3)))
    line = start.text(api.machines())
    assert f"t-{start.MOST_NAMED - 1:02} and 3 more)" in line
    assert f"t-{start.MOST_NAMED:02}" not in line


def test_the_row_is_registered_with_turns_and_answers_a_start():
    assert listeners.LISTENERS == ((("start",), "moxi_remote.start:answer"),)
    write_record(RECORD)
    registry = turns_listeners.load(order=("remote",), limit=0)
    assert [ls.module for ls in registry.listeners if ls.module == "remote"] == ["remote"]
    event = moxi_turns.SessionEvent("start", "claude", "me", env=dict(os.environ))
    assert turns_listeners.ask(registry, event, 10.0) == start.start_line()
    assert start.answer(moxi_turns.SessionEvent("start", "claude", "me", env={})) == (
        start.start_line())
