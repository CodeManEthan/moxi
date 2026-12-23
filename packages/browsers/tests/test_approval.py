"""browsers' gate for a person act: the person at their own terminal acts, anyone else is
refused with the command to run.

The tests give the gate its terminal test and session lookup in code; a person over SSH
is a person at their own terminal to the core's test, whose own tests walk an SSH login.
The printed commands are run through each shell this system has."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys

import pytest
from moxi import exit as exit_codes
from moxi import terminal
from moxi_dev.testing import PROC_WAIT_S

from moxi_browsers import approval, caller, records

SESSION = caller.AgentSession(session="s-1", harness="claude")
UNPLACED = caller.Unplaced(caller.NO_SESSION, "no session answers above this process")
NO_TURNS = caller.Unplaced(caller.NO_TURNS, "turns is not installed")
AT = 1_766_400_000.0

WINDOWS = sys.platform == "win32"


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


# -- the printed command runs as printed ----------------------------------------------------

ARGVS = [
    ["clear", "work"],
    ["add", "work", "--dir", "/srv/stores/my store", "--engine", "chrome",
     "--site", "example.com"],
    ["record-network", "work", "--label", "Ada's \"main\" Wi-Fi"],
    ["record-network", "work", "--label", "cafe\u2019s caf\u00e9 50%"],
    ["record-network", "work", "--label", "a|b \"c\""],
    ["record-network", "work", "--label", "%PATH% \"x\""],
    ["add", "work", "--dir", "C:\\Users\\Ada Lovelace\\stores\\"],
    ["shim", "$HOME", "`id`", "$(id)", "!", "*", "~", "=x", "-a.b", "a,b", "@x", "{a,b}",
     "--%", ""],
    ["open", "work", "--person", "it's a 'test'; echo no & echo no"],
    ["clear", 'a\\"x\\" b\\\\', 'x\\\\"y', "\"", '""', "-x", '5" screen "x'],
    ["clear", 'a\\" b'],
]
STUB = "import json, sys\nprint(json.dumps(sys.argv[1:]))\n"


def _shells():
    names = ("powershell", "pwsh") if WINDOWS else ("sh", "bash", "zsh", "dash")
    return [found for found in dict.fromkeys(shutil.which(name) for name in names) if found]


def _run_line(shell, line, work_dir):
    if WINDOWS:
        script = work_dir / "line.ps1"
        script.write_text(line + "\n", encoding="utf-8-sig")
        argv = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                "Bypass", "-File", str(script)]
    else:
        argv = [shell, "-c", line]
    done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          timeout=PROC_WAIT_S, cwd=work_dir, check=False)
    assert done.returncode == 0, (line, done.stdout, done.stderr)
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("shell", _shells() or [None])
def test_each_printed_command_runs_as_printed(tmp_path, shell):
    if shell is None:
        pytest.skip("no shell of this system's kind on PATH")
    stub = tmp_path / "stub.py"
    stub.write_text(STUB, encoding="utf-8")
    legacy = WINDOWS and _powershell_major(shell, tmp_path) < 6
    for argv in ARGVS:
        line = approval.command_line([sys.executable, "-I", str(stub), *argv])
        if legacy and any(_legacy_miss(word) for word in argv):
            continue  # the named miss: Windows PowerShell 5.1 quotes this word again
        assert _run_line(shell, line, tmp_path) == argv, line


def _powershell_major(shell, work_dir):
    script = work_dir / "version.ps1"
    script.write_text("$PSVersionTable.PSVersion.Major\n", encoding="utf-8-sig")
    done = subprocess.run([shell, "-NoLogo", "-NoProfile", "-NonInteractive",
                           "-ExecutionPolicy", "Bypass", "-File", str(script)],
                          capture_output=True, text=True, timeout=PROC_WAIT_S, check=False)
    return int(done.stdout.strip())


def _legacy_miss(word):
    """A space after an odd number of double quotes that each come right after a
    backslash."""
    escaped = 0
    for before, char in zip(" " + word, word):
        escaped += char == '"' and before == "\\"
        if char.isspace() and escaped % 2:
            return True
    return False


def test_the_refusal_prints_the_line_for_this_system():
    argv = ["clear", "my work"]
    with pytest.raises(approval.Withheld) as caught:
        ask(argv, person=False, found=UNPLACED)
    assert caught.value.command == "moxi browsers clear 'my work'"


LEGACY = "& { $PSNativeCommandArgumentPassing = 'Legacy'; "


@pytest.mark.parametrize(("words", "windows", "line"), [
    (["moxi", "browsers", "clear", "work"], False, "moxi browsers clear work"),
    (["moxi", "browsers", "clear", "it's"], False, "moxi browsers clear 'it'\"'\"'s'"),
    (["moxi", "browsers", "shim", "=x"], False, "moxi browsers shim '=x'"),
    (["moxi", "browsers", "clear", "work"], True, "moxi browsers clear work"),
    (["moxi", "browsers", "clear", "it's mine"], True, "moxi browsers clear 'it''s mine'"),
    (["moxi", "browsers", "clear", "caf\u2019s"], True,
     "moxi browsers clear 'caf\u2019\u2019s'"),
    (["moxi", "browsers", "clear", "-a.b"], True, "moxi browsers clear '-a.b'"),
    (["moxi", "browsers", "clear", 'say "hi"'], True,
     LEGACY + "moxi browsers clear '\"say \"\"hi\"\"\"' }"),
    (["moxi", "browsers", "clear", ""], True, LEGACY + "moxi browsers clear '\"\"' }"),
    (["moxi", "browsers", "clear", "a b\\"], True,
     LEGACY + "moxi browsers clear '\"a b\\\\\"' }"),
    (["moxi", "browsers", "clear", 'a|"b"'], True,
     LEGACY + "moxi browsers clear '\"a|\"\"b\"\"\"' }"),
    (["C:\\Program Files\\moxi.exe", "x y"], True, "& 'C:\\Program Files\\moxi.exe' 'x y'"),
    (["moxi", "browsers", "clear", "--%", "50%"], True,
     LEGACY + "moxi browsers clear '\"--%\"' '\"50%\"' }"),
    (["moxi", "browsers", "clear", '"', "%PATH%"], True,
     LEGACY + "moxi browsers clear '\"\"\"\"' '\"%PATH%\"' }"),
    (["moxi", "browsers", "clear", "it's \"x\""], True,
     LEGACY + "moxi browsers clear '\"it''s \"\"x\"\"\"' }"),
    (["moxi", "browsers", "clear", 'a\\"b'], True,
     LEGACY + "moxi browsers clear '\"a\\\\\\\"b\"' }"),
])
def test_command_line_quotes_for_each_shell(words, windows, line):
    assert approval.command_line(words, windows=windows) == line
