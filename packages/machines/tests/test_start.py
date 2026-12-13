"""The start line: its text for each mix of machines, its cap, a cut by turns at a line
break, the row turns asks, and `list --start-line`."""

from __future__ import annotations

import importlib
import json
import os

import pytest
from moxi import modules

from machines_kit import write_record
from moxi_machines import api, cli, listeners, record, start

moxi_turns = modules.load("turns").api
turns_listeners = importlib.import_module("moxi_turns.listeners")

FIRST = ('Your machines (moxi machines list). This machine runs Linux. A check that needs '
         'Windows runs on a Windows test machine below, and a Linux check asked to run off '
         'this machine runs on a Linux test machine below: run it there over ssh '
         'yourself. Mark a step "user required" only if it needs the person, such as a '
         'desktop sign-in or a password typed at the machine. Record a check as waiting '
         "for a machine only when that machine doesn't answer (moxi machines check NAME), "
         'and say so in the wait.')
RECORD = ('[machines.nas]\nos = "linux"\nroles = ["backup"]\n'
          '[machines.box-a]\nos = "linux"\nroles = ["test"]\n'
          '[machines.lab-pc]\nreach = "none"\nos = "windows"\n'
          '[machines.win-test]\nhost = "tester@win-test.example"\nos = "windows"\n'
          'shell = "powershell"\nroles = ["test"]\n')


def machines(*tables):
    return [record.machine(None, name, table) for name, table in tables]


@pytest.fixture
def on_linux(monkeypatch):
    monkeypatch.setattr(start, "here_system", lambda: "Linux")


def test_the_line_for_test_machines_of_this_system_and_another(on_linux):
    write_record(RECORD)
    assert api.start_line() == "\n".join([
        FIRST,
        "- box-a (Linux, test): ssh box-a",
        "- win-test (Windows, PowerShell, Windows paths, test): ssh tester@win-test.example",
        "- nas (Linux, roles backup): ssh nas",
        "- lab-pc (Windows, Windows paths): not reached from here",
    ])
    assert len(FIRST) < 520


@pytest.mark.parametrize("here, systems, sentence", [
    ("Linux", {"windows"}, "A check that needs Windows runs on a Windows test machine "
                           "below: run it there over ssh yourself."),
    ("Linux", {"linux"}, "A Linux check asked to run off this machine runs on a Linux "
                         "test machine below: run it there over ssh yourself."),
    ("Windows", {"linux", "macos"}, "A check that needs Linux or macOS runs on a test "
                                    "machine of that system below: run it there over ssh "
                                    "yourself."),
    ("Windows", {"linux", "macos", "windows"},
     "A check that needs Linux or macOS runs on a test machine of that system below, and "
     "a Windows check asked to run off this machine runs on a Windows test machine below: "
     "run it there over ssh yourself."),
    ("macOS", set(), None),
])
def test_the_check_sentence_sends_away_only_what_this_machine_should_not_run(
        here, systems, sentence):
    assert start.check_sentence(here, systems) == sentence


def test_the_longest_paragraph_stays_short():
    tests = machines(*[(f"t-{s}", {"os": s, "roles": ["test"]})
                       for s in ("linux", "macos", "windows")])
    paragraph = start.text(tests, here="Windows").split("\n")[0]
    assert len(paragraph) < 520


def test_with_no_test_machine_reached_by_ssh_one_sentence_says_run_nothing():
    found = machines(("box-a", {"os": "linux"}),
                     ("lab-pc", {"os": "windows", "reach": "none", "roles": ["test"]}))
    assert start.text(found, here="Linux").split("\n") == [
        "Your machines (moxi machines list). This machine runs Linux. None is a test "
        "machine reached from here (role test), so run nothing there unless the user asks.",
        "- box-a (Linux): ssh box-a",
        "- lab-pc (Windows, Windows paths, test): not reached from here",
    ]


def test_each_machine_line_names_what_is_not_the_default():
    found = machines(
        ("win-b", {"os": "windows", "shell": "posix", "roles": ["gpu", "check-lane"]}),
        ("win-c", {"os": "windows"}),
        ("box-d", {"os": "linux", "shell": "powershell"}),
        ("box-e", {"os": "macos", "ssh": ["C:\\Program Files\\ssh.exe", "-p", "22"]}))
    assert [start.machine_line(m) for m in found] == [
        "- win-b (Windows, POSIX shell, POSIX paths, roles gpu check-lane): ssh win-b",
        "- win-c (Windows, cmd, Windows paths): ssh win-c",
        "- box-d (Linux, PowerShell): ssh box-d",
        '- box-e (macOS): "C:\\Program Files\\ssh.exe" -p 22 box-e',
    ]


def test_at_most_twelve_machines_are_listed():
    found = machines(*[(f"box-{i:02}", {"os": "linux"}) for i in range(14)])
    lines = start.text(found, here="Linux").split("\n")
    assert len(lines) == 1 + 12 + 1
    assert lines[12] == "- box-11 (Linux): ssh box-11"
    assert lines[-1] == "- and 2 more (moxi machines list)"


def test_an_empty_record_has_no_line_and_an_unreadable_one_says_so():
    write_record("")
    assert api.start_line() is None
    write_record('[machines.box-a]\nos = "plan9"\n')
    line = api.start_line()
    assert line.startswith("Your machines record can't be read (is 'plan9', not a system)")
    assert line.endswith("; moxi config machines check names the fix.")


def test_turns_cut_drops_machines_and_keeps_the_paragraph(on_linux):
    write_record(RECORD)
    whole = api.start_line()
    kept = "\n".join(whole.split("\n")[:3])
    holds = next(n for n in range(len(kept), len(kept) + 200)
                 if n - 1 - len(f"[turns: machines cut at {n} characters]") == len(kept) + 5)
    cut = turns_listeners.cut(whole, holds, "machines")
    assert cut == f"{kept}\n[turns: machines cut at {len(kept)} characters]"


def test_the_row_is_registered_with_turns_and_answers_a_start(on_linux):
    assert listeners.LISTENERS == ((("start",), "moxi_machines.start:answer"),)
    write_record(RECORD)
    # Machines' own registration, found as turns finds it. Every other module's rows stay
    # out: a start tells each `ready` row on a thread nobody joins, and such a thread
    # would run on into the next test.
    ours = [ep for ep in modules.extensions(turns_listeners.GROUP) if ep.name == "machines"]
    registry = turns_listeners.load(ours, order=("machines",), limit=0)
    assert [ls.module for ls in registry.listeners] == ["machines"]
    event = moxi_turns.SessionEvent("start", "claude", "me", env=dict(os.environ))
    assert turns_listeners.ask(registry, event, 10.0) == api.start_line()
    assert start.answer(moxi_turns.SessionEvent("start", "claude", "me", env={})) == (
        api.start_line())


def test_list_start_line_prints_exactly_the_line_or_nothing(capsys, on_linux):
    write_record("")
    assert cli.main(["list", "--start-line"]) == 0
    assert capsys.readouterr().out == ""
    write_record(RECORD)
    assert cli.main(["list", "--start-line"]) == 0
    assert capsys.readouterr().out == api.start_line() + "\n"
    assert cli.main(["list", "--start-line", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"start_line": api.start_line()}
    assert cli.main(["list", "--start-line", "--role", "test"]) == 2
