"""A harness that is a Windows batch file takes only arguments `cmd.exe` reads as
written: the rule's own reading on every system, and the Claude wrapper refusing such a
launch before anything starts."""
from __future__ import annotations

import functools

import pytest

from moxi_comms.adapters import cmdline, session

SID = "5e55a1d0-0000-4000-8000-0000000000c7"


@pytest.mark.parametrize("char", sorted(cmdline.SPECIAL))
def test_each_special_character_refuses_a_batch_harness(char):
    said = cmdline.SPECIAL[char]
    refusal = cmdline.batch_refusal(r"C:\npm\claude.cmd", [(1, "ok"), (4, f"a{char}b")],
                                    system="nt")
    assert refusal is not None
    assert refusal.startswith("claude.cmd runs through cmd.exe")
    assert f"argument 4 ({said})" in refusal


@pytest.mark.parametrize("program", [r"C:\npm\claude.CMD", r"C:\tools\run.bat"])
def test_either_batch_suffix_in_any_case_is_a_batch_harness(program):
    assert cmdline.batch_refusal(program, [(1, "%PATH%")], system="nt") is not None


def test_an_exe_and_every_posix_harness_take_any_argument():
    words = [(1, '"%!^&|<>\r\n')]
    assert cmdline.batch_refusal(r"C:\bin\claude.exe", words, system="nt") is None
    assert cmdline.batch_refusal("/usr/bin/claude.cmd", words, system="posix") is None


def test_plain_words_start_a_batch_harness():
    words = [(1, "--model"), (2, "haiku"), (3, "C:\\work dir\\a-b_c.txt")]
    assert cmdline.batch_refusal(r"C:\npm\claude.cmd", words, system="nt") is None


@pytest.fixture
def wrapper(monkeypatch, tmp_path):
    """The Claude wrapper run with a `claude.cmd` as its program, read as Windows reads
    it: (main's exit, whether it reached the launch)."""
    program = tmp_path / "claude.cmd"
    program.write_text("@echo off\n")
    program.chmod(0o755)
    reached = []
    monkeypatch.setattr(session, "batch_refusal",
                        functools.partial(cmdline.batch_refusal, system="nt"))
    monkeypatch.setattr(session, "launch", lambda *a, **k: reached.append(True) or 0)
    monkeypatch.setattr(session, "tools_endpoint", lambda *a, **k: (None, "off"))

    def run(*passthrough, native=None):
        argv = ["--name", "batched", "--claude", str(program), "--session-id", SID]
        argv += ["--native-name", native] if native else []
        return session.main([*argv, "--", *passthrough]), bool(reached)
    return run


def test_a_passthrough_word_cmd_exe_reads_otherwise_is_refused_before_the_launch(
        wrapper, capsys):
    code, reached = wrapper("--model", "50%off")
    assert (code, reached) == (2, False)
    err = capsys.readouterr().err
    assert "claude.cmd runs through cmd.exe" in err and "a percent sign" in err


def test_a_native_name_cmd_exe_reads_otherwise_is_refused(wrapper, capsys):
    code, reached = wrapper("--model", "haiku", native="a&b")
    assert (code, reached) == (2, False)
    assert "an ampersand" in capsys.readouterr().err


def test_plain_words_reach_the_launch(wrapper):
    assert wrapper("--model", "haiku", native="plain-name") == (0, True)


def test_the_refusal_names_the_word_s_place_in_the_argv(wrapper, capsys):
    wrapper("--model", "x|y")
    err = capsys.readouterr().err
    position = int(err.split("argument ")[1].split(" ")[0])
    assert position >= 2
