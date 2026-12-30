"""browsers' gate for a person act: the person at their own terminal acts, anyone else is
refused with the command to run.

The tests give the gate its terminal test and session lookup in code; a person over SSH
is a person at their own terminal to the core's test, whose own tests walk an SSH login.
The printed command is the core's `moxi.terminal.pasted_line`, whose own tests run each
line through every shell this system has."""

from __future__ import annotations

import io

import pytest
from moxi import exit as exit_codes
from moxi import terminal

from moxi_browsers import approval, caller, records

SESSION = caller.AgentSession(session="s-1", harness="claude")
UNPLACED = caller.Unplaced(caller.NO_SESSION, "no session answers above this process")
NO_TURNS = caller.Unplaced(caller.NO_TURNS, "turns is not installed")
AT = 1_766_400_000.0


def ask(argv, *, person, found):
    return approval.gate(argv, person=lambda: person, find=lambda: found, host="desk",
                         now=AT)


# -- the person at their own terminal --------------------------------------------------------

@pytest.mark.parametrize("found", [UNPLACED, NO_TURNS], ids=["no-session", "no-turns"])
def test_the_person_at_their_own_terminal_acts(found):
    got = ask(["clear", "work"], person=True, found=found)
    assert got.kind == "terminal"
    assert got.command == approval.command_line(["moxi", "browsers", "clear", "work"])
    assert got.pointer == f"terminal:desk@{records.stamp(AT)}"
    line = records.AuditLine(at=records.stamp(AT), by=records.PERSON, session="",
                             harness="", profile="work", url="", act="clear",
                             result="done", machine="desk", approval=got)
    assert records.AuditLine.from_dict(line.to_dict()) == line


def test_the_approval_keeps_the_command_as_the_person_ran_it():
    argv = ["record-network", "work", "--label", "Ada's flat"]
    got = ask(argv, person=True, found=UNPLACED)
    assert got.command == approval.command_line([*approval.PROGRAM, *argv])
    assert "Ada" in got.command


def test_the_default_host_and_moment_are_this_computers_and_now():
    got = approval.gate(["shim"], person=lambda: True, find=lambda: UNPLACED)
    assert got.pointer.startswith("terminal:")
    records.stamp_seconds(got.pointer.rsplit("@", 1)[1])


# -- anyone else is refused -----------------------------------------------------------------

def test_an_agents_command_is_refused_and_names_its_session():
    with pytest.raises(approval.Withheld) as caught:
        ask(["retire", "work"], person=False, found=SESSION)
    refused = caught.value
    assert refused.code == exit_codes.REFUSED == 3
    assert refused.caller == SESSION
    assert "claude session s-1" in refused.text
    assert "Nothing has changed." in refused.text
    assert refused.command == approval.command_line(["moxi", "browsers", "retire", "work"])
    assert refused.text.endswith(f"\n  {refused.command}")


def test_a_session_found_above_a_terminal_makes_the_caller_an_agent():
    # A command typed in an agent's own session, a `!` command: turns finds the session.
    with pytest.raises(approval.Withheld) as caught:
        ask(["clear", "work"], person=True, found=SESSION)
    assert "claude session s-1" in caught.value.text


@pytest.mark.parametrize("found", [UNPLACED, NO_TURNS,
                                   caller.Unplaced(caller.LOOKUP_FAILED, "it raised")])
def test_an_unplaced_caller_is_refused_and_told_to_open_their_own_terminal(found):
    with pytest.raises(approval.Withheld) as caught:
        ask(["repair-audit"], person=False, found=found)
    refused = caught.value
    assert refused.code == 3 and refused.caller == found
    assert "can't tell this command is at the person's own terminal" in refused.text
    assert "a terminal window they opened themselves" in refused.text
    assert refused.command == approval.command_line(["moxi", "browsers", "repair-audit"])


def test_a_refusal_changes_nothing(tmp_path):
    done = tmp_path / "done"

    def act():
        ask(["clear", "work"], person=False, found=SESSION)
        done.write_text("cleared", encoding="utf-8")

    before = sorted(tmp_path.iterdir())
    with pytest.raises(approval.Withheld):
        act()
    assert sorted(tmp_path.iterdir()) == before


def test_a_refusal_is_shown_on_the_stream_given_and_gives_its_code():
    with pytest.raises(approval.Withheld) as caught:
        ask(["shim"], person=False, found=UNPLACED)
    out = io.StringIO()
    assert caught.value.show(out) == 3
    assert out.getvalue() == caught.value.text + "\n"


def test_the_gate_takes_only_person_acts():
    for argv in ([], ["list"], ["audit", "work"]):
        with pytest.raises(ValueError):
            ask(argv, person=True, found=UNPLACED)
    assert list(approval.PERSON_ACTS) == sorted(approval.PERSON_ACTS)
    for act in ("add", "retire", "clear", "record-network", "repair-audit", "open", "shim",
                "close"):
        assert act in approval.PERSON_ACTS


def test_the_terminal_test_is_asked_after_the_lookup_and_both_are_asked_once():
    asked = []
    approval.gate(["shim"], person=lambda: asked.append("person") or True,
                  find=lambda: asked.append("find") or UNPLACED, host="desk", now=AT)
    assert asked == ["find", "person"]


# -- the core's own terminal test ------------------------------------------------------------

def test_the_core_test_refuses_streams_that_are_no_terminal():
    # An agent's tool call has pipes or files on its streams, not a terminal.
    with pytest.raises(approval.Withheld):
        approval.gate(["clear", "work"], find=lambda: UNPLACED,
                      person=lambda: terminal.person(stdin=io.StringIO(),
                                                     stdout=io.StringIO()))


def test_the_core_test_is_the_default(monkeypatch):
    asked = []
    monkeypatch.setattr(terminal, "person", lambda: asked.append(True) or True)
    assert approval.gate(["shim"], find=lambda: UNPLACED).kind == "terminal"
    assert asked == [True]


# -- the printed command ----------------------------------------------------------------

def test_the_refusal_prints_the_line_for_this_system():
    argv = ["clear", "my work"]
    with pytest.raises(approval.Withheld) as caught:
        ask(argv, person=False, found=UNPLACED)
    assert caught.value.command == "moxi browsers clear 'my work'"


@pytest.mark.parametrize("windows", [False, True])
def test_the_command_is_the_cores_pasted_line(windows):
    words = ["moxi", "browsers", "clear", 'say "hi"', "it's"]
    assert approval.command_line(words, windows=windows) == terminal.pasted_line(
        words, windows=windows)
