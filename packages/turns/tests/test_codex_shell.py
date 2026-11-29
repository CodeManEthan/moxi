"""The Codex command forms, their reader, the hook-shell mirror, and run checks.

The run checks exercise every supported shell installed on this machine.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from types import SimpleNamespace

import pytest

from moxi_turns import codex_shell


def test_the_posix_form_reads_back_to_the_same_words():
    argv = ["/p/a b/ping", "it's", 'say "hi"', "$HOME", "`x`", "a;b", "a&b",
            "50%", "[1]", "(c)", "Zoë ünï 名前"]
    assert shlex.split(codex_shell.command_line(argv, codex_shell.POSIX)) == argv


def test_the_powershell_form_is_exact():
    word = "/p/it's ‘a’ ‚b‛ $x `t/moxi-turns-ping"
    assert codex_shell.command_line([word, "--guards-only"], codex_shell.POWERSHELL) == (
        "& '/p/it''s ‘‘a’’ ‚‚b‛‛ $x `t/moxi-turns-ping' '--guards-only'"
    )


def test_the_cmd_form_is_list2cmdline():
    argv = ["C:\\a b\\ping.exe", "it's", "Zoë", "a&b"]
    assert codex_shell.command_line(argv, codex_shell.CMD) == subprocess.list2cmdline(argv)


def test_split_command_reads_each_form_back():
    posix = ["/p/a b/ping", "it's", 'say "hi"', "$HOME", "`x`", "a;b", "a&b",
             "50%", "[1]", "(c)", "Zoë ünï 名前"]
    assert codex_shell.split_command(
        codex_shell.command_line(posix, codex_shell.POSIX), windows=False
    ) == posix
    powershell = ["/p/it's ‘a’ ‚b‛ $x `t/moxi-turns-ping", "--guards-only"]
    command = codex_shell.command_line(powershell, codex_shell.POWERSHELL)
    assert codex_shell.split_command(command, windows=False) == powershell
    assert codex_shell.split_command(command, windows=True) == powershell
    cmd = ["C:\\a b\\ping.exe", "it's", "Zoë", "a&b", "back\\\\slash"]
    assert codex_shell.split_command(
        codex_shell.command_line(cmd, codex_shell.CMD), windows=True
    ) == cmd


def test_split_command_reads_the_list2cmdline_form_already_on_machines():
    argv = ["C:\\Program Files\\moxi\\moxi-turns-ping.exe", "--guards-only",
            "--harness", "codex"]
    assert codex_shell.split_command(subprocess.list2cmdline(argv), windows=True) == argv


@pytest.mark.parametrize(("command", "windows"), [
    ("& 'a' b", False),
    ("& 'a'  'b'", False),
    ("& 'a’b'", False),
    ("& 'a", False),
    ("'a", False),
    ('"a', True),
    ("a  b", False),
    ('"a" b', False),
])
def test_split_command_gives_nothing_for_a_command_turns_didnt_write(command, windows):
    assert codex_shell.split_command(command, windows=windows) == []


@pytest.mark.parametrize(("kind", "word"), [
    (codex_shell.POWERSHELL, 'a"b'),
    (codex_shell.CMD, "50%"),
    (codex_shell.CMD, 'a"b'),
    (codex_shell.POSIX, ""),
    (codex_shell.POWERSHELL, ""),
    (codex_shell.CMD, ""),
    (codex_shell.POWERSHELL, "C:\\dir with space\\"),
    (codex_shell.CMD, "C:\\dir with space\\"),
])
def test_each_form_refuses_the_words_its_shell_cant_carry(kind, word):
    with pytest.raises(codex_shell.CommandFormError) as caught:
        codex_shell.command_line([word], kind)
    assert repr(word) in str(caught.value)

    shell = codex_shell.HookShell(codex_shell.CMD, "cmd.exe", ("/c",))
    with pytest.raises(codex_shell.CommandFormError) as named:
        codex_shell.command_line(["50%"], shell)
    assert "cmd.exe" in str(named.value)


def test_a_trailing_backslash_without_a_space_and_any_word_under_posix_are_written():
    codex_shell.command_line(["C:\\nospace\\"], codex_shell.POWERSHELL)
    codex_shell.command_line(["C:\\nospace\\"], codex_shell.CMD)
    codex_shell.command_line(["/a b/\\", 'q"', "50%"], codex_shell.POSIX)


def test_hook_shell_on_windows_follows_codexs_order():
    pwsh_fallback = codex_shell.WINDOWS_FALLBACKS["pwsh"][0]
    powershell_fallback = codex_shell.WINDOWS_FALLBACKS["powershell"][0]

    def picked(paths, files=()):
        return codex_shell.hook_shell(
            {}, system="windows", which=lambda name, path=None: paths.get(name),
            isfile=set(files).__contains__,
        )

    assert picked({"pwsh": "P:/pwsh", "powershell": "P:/powershell"}) == \
        codex_shell.HookShell(codex_shell.POWERSHELL, "P:/pwsh", ("-NoProfile", "-Command"))
    assert picked({}, {pwsh_fallback}) == codex_shell.HookShell(
        codex_shell.POWERSHELL, pwsh_fallback, ("-NoProfile", "-Command"))
    assert picked({"powershell": "P:/powershell"}) == codex_shell.HookShell(
        codex_shell.POWERSHELL, "P:/powershell", ("-NoProfile", "-Command"))
    assert picked({}, {powershell_fallback}) == codex_shell.HookShell(
        codex_shell.POWERSHELL, powershell_fallback, ("-NoProfile", "-Command"))
    assert picked({"cmd": "P:/cmd"}) == codex_shell.HookShell(
        codex_shell.CMD, "P:/cmd", ("/c",))
    assert picked({}) == codex_shell.HookShell(codex_shell.CMD, "cmd.exe", ("/c",))


def test_hook_shell_passes_the_env_path_to_which():
    calls = []

    def recorder(name, path=None):
        calls.append((name, path))
        return None

    codex_shell.hook_shell({"PATH": "/x:/y"}, system="linux",
                           login_shell="/bin/bash", which=recorder,
                           isfile=lambda path: False)
    assert calls
    assert all(path == "/x:/y" for _name, path in calls)


def test_hook_shell_on_linux_and_macos():
    def picked(system, login, paths=None, files=()):
        paths = paths or {}
        return codex_shell.hook_shell(
            {}, system=system, login_shell=login,
            which=lambda name, path=None: paths.get(name), isfile=set(files).__contains__,
        )

    assert picked("linux", "/bin/zsh", files={"/bin/zsh"}) == codex_shell.HookShell(
        codex_shell.POSIX, "/bin/zsh", ("-c",))
    assert picked("linux", "/usr/bin/fish", {"bash": "/x/bash"}) == \
        codex_shell.HookShell(codex_shell.POSIX, "/x/bash", ("-c",))
    assert picked("linux", "/usr/bin/fish", {"zsh": "/x/zsh"}) == \
        codex_shell.HookShell(codex_shell.POSIX, "/x/zsh", ("-c",))
    assert picked("linux", "/usr/bin/fish") == codex_shell.HookShell(
        codex_shell.POSIX, "/bin/sh", ("-c",))
    assert picked("macos", "/usr/bin/fish", {"bash": "/x/bash", "zsh": "/x/zsh"}) == \
        codex_shell.HookShell(codex_shell.POSIX, "/x/zsh", ("-c",))
    assert picked("linux", "/usr/local/bin/pwsh", files={"/usr/local/bin/pwsh"}) == \
        codex_shell.HookShell(codex_shell.POWERSHELL, "/usr/local/bin/pwsh",
                              ("-NoProfile", "-Command"))
    assert picked("linux", "/opt/gone/zsh", {"zsh": "/x/zsh"}) == \
        codex_shell.HookShell(codex_shell.POSIX, "/x/zsh", ("-c",))


@pytest.mark.skipif(os.name == "nt", reason="no user database on Windows")
def test_a_user_with_no_login_shell_gets_bin_sh(monkeypatch):
    import pwd

    monkeypatch.setattr(pwd, "getpwuid", lambda _uid: (_ for _ in ()).throw(KeyError()))
    assert codex_shell._login_shell() == "/bin/sh"
    monkeypatch.setattr(pwd, "getpwuid", lambda _uid: SimpleNamespace(pw_shell=""))
    assert codex_shell._login_shell() == "/bin/sh"
    assert codex_shell.hook_shell(
        system="linux", which=lambda name, path=None: None,
        isfile={"/bin/sh"}.__contains__,
    ) == codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ("-c",))
