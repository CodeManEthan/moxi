"""shell_paths over PowerShell text, its paths read by Windows' rules and by POSIX ones."""

from __future__ import annotations

import pytest

from moxi_turns.guards.paths import shell_paths

HOME = "C:\\Users\\Some One"
ROOT = HOME + "\\.store\\kept"


def read(text, *, cwd="C:\\work", windows=True, home=HOME):
    return shell_paths(text, dialect="powershell", cwd=cwd, home=home, windows=windows)


def reaches(text, root=ROOT, **kw) -> bool:
    met = [path.near(root) for path in read(text, **kw).resolved if path.via]
    return any(at is not None and at.lower().startswith(root.lower()) for at in met)


@pytest.mark.parametrize("text", [
    "$d = '~\\.store'; gc $d\\kept\\x",
    "$d='C:/Users/Some One/.store'; Get-Content \"$d/kept/x\"",
    "$D = \"$HOME\\.store\"; gc \"${d}\\kept\"",
    "$env:STORE = '~\\.store'; gc $env:store\\kept",
    "$script:d = '~\\.store'; gc $d\\kept",
    "cd ~\\.store; gc kept\\x",
    "Set-Location -Path ~\\.store; gc kept",
    "Push-Location ~\\.store; Remove-Item -Recurse kept",
    "if ($a) { sl ~\\.store }; gc kept",
    "cd ~\\.store; cd C:\\; Pop-Location; gc kept",
    "gc ~\\.st*\\kept\\x",
    "gc '~\\.st*\\kept\\x'",                         # the cmdlet reads the wildcard
    "$d = '~\\.store'; gc '$d\\kept'",             # the quotes aren't told apart
    "gc ~\\*\\KEPT",                                 # a wildcard matches a leading dot
    "'x' > ~\\.store\\k*",
])
def test_assignments_locations_and_globs_reach(text):
    assert reaches(text), read(text).resolved


@pytest.mark.parametrize("text", [
    "$d = '~\\work'; gc $d\\kept",
    "$d = Join-Path ~ .store; gc $d\\kept",          # a command's output
    "gc $env:APPDATA\\kept",
    "cd ~\\.store; cd C:\\work; gc kept",
    "gc ~\\work\\*",
])
def test_what_the_text_does_not_settle_does_not(text):
    assert not reaches(text), read(text).resolved


def test_a_drive_a_share_and_a_rooted_path_are_placed():
    got = read("cd D:\\a; gc \\b\\x; gc \\\\host\\share\\k*; gc C:\\c\\*")
    assert [(p.path, p.pattern) for p in got.resolved if p.via] == [
        ("D:\\b\\x", None),
        ("\\\\host\\share\\", "\\\\host\\share\\k*"), ("C:\\c", "C:\\c\\*")]
    assert got.resolved[-1].near("D:\\c\\x") is None


def test_on_a_posix_system_paths_are_posix():
    assert reaches("$d = '~/.store'; gc $d/kept/x", root="/h/me/.store/kept", cwd="/w",
                   home="/h/me", windows=False)
