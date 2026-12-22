"""shell_paths over cmd text, its paths read by Windows' rules."""

from __future__ import annotations

import pytest

from moxi_turns.guards.paths import shell_paths

HOME = "C:\\Users\\me"
ROOT = HOME + "\\.store\\kept"


def read(text, cwd="C:\\work"):
    return shell_paths(text, dialect="cmd", cwd=cwd, home=HOME, windows=True)


def reaches(text) -> bool:
    met = [path.near(ROOT) for path in read(text).resolved if path.via]
    return any(at is not None and at.lower().startswith(ROOT.lower()) for at in met)


@pytest.mark.parametrize("text", [
    "set D=C:\\Users\\me\\.store& type %D%\\kept\\x",
    "set \"D=C:\\Users\\me\\.store\" && type \"%d%\\kept\"",
    "set D=C:\\Users\\me\\.store& type !D!\\kept",
    "cd /d C:\\Users\\me\\.store && type kept\\x",
    "cd C:\\Users\\me\\.store & del kept",
    "pushd C:\\Users\\me\\.store & rd /s /q kept & popd",
    "(cd C:\\Users\\me\\.store) & del kept",
    "cd \\Users\\me\\.store & type kept",
    "del C:\\Users\\me\\.st*\\kept\\x",
    "del C:\\Users\\me\\*\\kep?",
    "echo x> C:\\Users\\me\\.store\\k*",
])
def test_set_cd_and_globs_reach(text):
    assert reaches(text), read(text).resolved


@pytest.mark.parametrize("text", [
    "set D=C:\\other& type %D%\\kept",
    "type %USERPROFILE%\\.store\\kept",              # the environment's
    "for %f in (C:\\Users\\me\\.store) do type %f\\kept",
    "cd C:\\Users\\me\\.store & cd C:\\work & del kept",
    "del C:\\Users\\me\\.stor[e]\\kept",             # cmd has no bracket wildcard
    "echo 100% done",
])
def test_what_the_text_does_not_settle_does_not(text):
    assert not reaches(text), read(text).resolved


def test_a_cd_to_a_name_with_a_space_is_one_path():
    got = read("cd C:\\Program Files\\x && type a\\b")
    assert [p.path for p in got.resolved if "cd" in p.via] == ["C:\\Program Files\\x\\a\\b"]
