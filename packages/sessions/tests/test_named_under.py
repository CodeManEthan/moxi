"""`named_under` keeps its answers: it reads a shell command's paths as they are written,
and follows none of the globs, values or `cd`s the transcript-read guard follows."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi import modules
from moxi_sessions import api

turns = modules.load("turns").api


@pytest.fixture
def home(tmp_path) -> Path:
    (tmp_path / "top" / "kept").mkdir(parents=True)
    (tmp_path / "work").mkdir()
    return tmp_path


def named(home, command, **kw) -> tuple[str, ...]:
    call = turns.ToolCall(
        harness="claude", session_id="s", agent_id=None, tool="Bash",
        input={"command": command}, cwd=str(home / "work"),
        env={"HOME": home.as_posix(), "USERPROFILE": home.as_posix()})
    return api.named_under(call, [str(home / "top" / "kept")], **kw)


@pytest.mark.parametrize("command", [
    "cat ~/top/kept/a", "cat ../top/kept/a", "echo x > ~/top/kept/a", "ls $HOME/top/kept/*",
    "bash -c 'cat ~/top/kept/a'", "echo $(cat ~/top/kept/a)", "tool --file=~/top/kept",
    "d=~/top/kept; ls $d",
])
def test_a_path_as_written_names_its_root(home, command):
    assert named(home, command) == (str(home / "top" / "kept"),)


@pytest.mark.parametrize("command", [
    "cat ~/t*/kept/a", "d=~/top; cat $d/kept/a", "cd ~/top && cat kept/a",
    "cd ~/top && ls kept",
])
def test_a_path_the_text_settles_names_none_without_reach(home, command):
    assert named(home, command) == ()
    # With reach, the folder above the root the command does write reaches it.
    assert named(home, command, reach=True) == (str(home / "top" / "kept"),)


def test_an_escape_passes_by_the_callers_verbs_alone(home):
    command = "moxi sessions find ~/top/kept/a"
    assert named(home, command) == (str(home / "top" / "kept"),)
    assert named(home, command, escapes=["sessions"]) == ()


def test_a_shell_call_raises_lookup_error_when_turns_lacks_the_reader(home, monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load",
                        lambda name, *, interface=None: real(name, interface=99))
    with pytest.raises(LookupError, match="turns is"):
        named(home, "cat /x")
