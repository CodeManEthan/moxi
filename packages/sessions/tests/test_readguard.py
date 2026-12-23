"""The transcript-read guard over a shell command whose paths its own text settles: globs,
values assigned in the same call and a literal `cd`; what it leaves alone; and that judging
one opens no archive folder or Cowork root."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest

from moxi import modules
from moxi_sessions import readguard

turns = modules.load("turns").api


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    # The walk through links has time enough on a loaded machine.
    monkeypatch.setattr(importlib.import_module("moxi_turns.guards.paths"), "WALK_S", 60)
    readguard.reset()
    yield
    readguard.reset()


@pytest.fixture
def home(tmp_path) -> Path:
    home = Path(os.path.realpath(tmp_path)) / "own-home"
    for name in (".claude/projects/-p", ".claude/skills", "work/projects", "archive/one",
                 "archive/two"):
        (home / name).mkdir(parents=True)
    return home


def judged(home, command, *, harness="claude", tool="Bash", cwd=None, **kw) -> str | None:
    call = turns.ToolCall(
        harness=harness, session_id="s", agent_id=None, tool=tool, tool_use_id="t",
        input={"command": command}, cwd=str(cwd or home / "work"),
        env={"HOME": home.as_posix(), "USERPROFILE": home.as_posix()})
    return readguard.decide(call, **{
        "roots": [("claude", str(home / ".claude" / "projects"))],
        "archives": [("claude", str(home / "archive" / "one"))], "cowork_roots": (), **kw})


REACHES = (
    "cat ~/.cl*/projects/-p/a.jsonl",
    "ls ~/.claude/pro*",
    "wc -l < ~/.claude/p*/x",
    "f=$(ls ~/.claude*/projects/*/ab*.jsonl); python3 -I - \"$f\"",
    "d=~/.claude; cat $d/projects/-p/a.jsonl",
    "for d in ~/.claude ~/other; do ls $d/projects; done",
    "p=projects; ls ~/.claude/$p",
    "cd ~/.claude && cat projects/-p/a.jsonl",
    "cd ~/.claude && ls projects",
    "bash -c 'cd ~/.claude; ls proj*'",
    "cat ~/arch*/one/x",
    "cd ~/archive; cat one/x",
)


@pytest.mark.parametrize("command", REACHES)
def test_a_path_the_text_settles_is_refused_at_a_root(home, command):
    for harness, tool in (("claude", "Bash"), ("codex", "Bash"), ("copilot", "Bash"),
                          ("muse", "bash"), ("muse", "bash_input"), ("muse", "monitor"),
                          ("pi", "bash")):
        reason = judged(home, command, harness=harness, tool=tool)
        assert reason is not None, (harness, command)
        assert "moxi sessions read <session>" in reason


@pytest.mark.parametrize("command", [
    "ls ~/.claude", "ls ~/.claude/s*", "ls ~/*/projects", "cat ~/.claude/*.json",
    "d=~/work; ls $d/projects", "cd ~/.claude; cd ~/work && ls projects",
    "(cd ~/.claude; cat settings.json); ls projects/x", "cd ~/.claude && git status",
    "git commit -m 'read ~/.cl*/projects less'", "cat $UNSET/.claude/projects/x",
    "cat ~/arch*/two/x", "find ~ -name '*.pyc' -delete", "cd ~/work && ls src/*.py",
])
def test_ordinary_commands_near_a_root_still_run(home, command):
    assert judged(home, command) is None


def test_a_bare_word_counts_only_after_a_cd(home):
    assert judged(home, "ls projects", cwd=home / ".claude") is None
    assert judged(home, "ls *", cwd=home / ".claude") is None
    assert judged(home, "cd . && ls projects", cwd=home / ".claude") is not None


def test_powershells_assignments_and_locations_are_followed(home):
    for command in ("$d = '~/.claude'; gc $d/projects/x", "sl ~/.claude; gc projects",
                    "gc '~/.cl*/projects/x'"):
        for harness, tool in (("pi", "powershell"), ("muse", "powershell"),
                              ("muse", "powershell_input")):
            assert judged(home, command, harness=harness, tool=tool) is not None, command


def test_a_muse_commands_paths_are_settled_from_its_workdir(home):
    def reason(command, workdir):
        return readguard.decide(turns.ToolCall(
            harness="muse", session_id="s", agent_id=None, tool="bash", tool_use_id="t",
            input={"command": command, "workdir": workdir}, cwd=str(home / "work"),
            env={"HOME": home.as_posix(), "USERPROFILE": home.as_posix()}),
            roots=[("claude", str(home / ".claude" / "projects"))], archives=(),
            cowork_roots=())

    for command in ("cat ./pro*/-p/a.jsonl", "cd . && ls projects"):
        assert reason(command, "~/.claude") is not None, command
        assert reason(command, str(home / ".claude")) is not None, command
        assert reason(command, str(home / "work")) is None, command


def test_the_escape_passes_settled_paths_too(home):
    for command in ("moxi sessions find ~/.cl*/projects/x",
                    "d=~/.claude; moxi sessions find $d/projects/x",
                    "cd ~/.claude && moxi sessions find projects"):
        assert judged(home, command) is None, command
    assert judged(home, "moxi sessions root; cat ~/.cl*/projects/x") is not None


def test_the_refusal_says_what_the_glob_can_match(home):
    reason = judged(home, "cat ~/.cl*/projects/-p/*")
    assert "the shell command `cat` can match" in reason
    assert str(home / ".claude" / "projects" / "-p") in reason
    assert "`ls` reaches" in judged(home, "cd ~/.claude && ls projects")


@pytest.mark.usefixtures("needs_symlinks")
def test_a_glob_through_a_link_into_a_root_is_refused(home):
    (home / "work" / "to-store").symlink_to(home / ".claude", target_is_directory=True)
    assert judged(home, "cat to-*/projects/x") is not None
    assert judged(home, "cat ~/work/*/pro*/x") is not None
    assert judged(home, "cat ~/work/to-*/skills/x") is None


@pytest.mark.usefixtures("needs_symlinks")
def test_a_glob_opens_no_archive_or_cowork_root(home, monkeypatch):
    kept, cowork = home / "archive" / "one", home / "archive" / "cowork"
    cowork.mkdir()
    (home / "work" / "to-one").symlink_to(kept, target_is_directory=True)
    (home / "work" / "to-cowork").symlink_to(cowork, target_is_directory=True)
    touched = []
    for name in ("scandir", "readlink", "stat", "lstat"):
        real = getattr(os, name)

        def spy(at, *args, real=real, **kw):
            touched.append(str(at))
            return real(at, *args, **kw)

        monkeypatch.setattr(os, name, spy)
    for command in ("ls ~/archive/*", "ls ~/arch*/*/x", "ls ~/work/*/x", "ls ~/archive/t*/x"):
        judged(home, command, cowork_roots=[str(cowork)])
    monkeypatch.undo()
    assert any(at.startswith(str(home / "work")) for at in touched)
    assert not [at for at in touched if at.startswith((str(kept), str(cowork)))], touched


def test_a_text_past_the_resolving_limit_is_still_judged_as_written(home):
    padding = " " * 70_000
    assert judged(home, f"cat ~/.claude/projects/x{padding}") is not None
    assert judged(home, f"cat ~/.cl*/projects/x{padding}") is None


def test_a_long_command_is_still_refused_from_the_path_as_written(home):
    tail = "cat ~/.claude/projects/-p/a.jsonl"
    commands = (
        "d=" + "a/" * 1000 + "; " + "$d " * 2000 + tail,
        "cd a; " * 2730 + tail,
        "cd " + "b/" * 1500 + "; " + "x " * 4000 + tail,
    )
    for command in commands:
        assert judged(home, command) is not None, command[:24]


def test_a_turns_without_the_path_reader_makes_the_judge_raise_and_says_so(home, monkeypatch,
                                                                           caplog):
    real = modules.load

    def older(name, *, interface=None):
        found = real(name)
        return real(name, interface=99) if interface == readguard.SHELL_INTERFACE else found

    monkeypatch.setattr(modules, "load", older)
    call = turns.ToolCall(harness="claude", session_id="s", agent_id=None, tool="Bash",
                          input={"command": "cat /x"}, cwd=str(home), env={"HOME": "/h"})
    with pytest.raises(LookupError):
        readguard.judge(call)
    assert "could not check a call" in caplog.text
