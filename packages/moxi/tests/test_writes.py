"""The core's reading of which audit events write, and where (`moxi.writes`)."""

from __future__ import annotations

import os
import socket
import sqlite3
import sys
from pathlib import Path

import pytest

from moxi import writes

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="symlinks and Unix sockets")


def real(path: Path | str) -> str:
    return os.path.realpath(path)


# --- each event with a path ------------------------------------------------------------

def test_an_open_for_writing_names_its_file(tmp_path):
    target = tmp_path / "f"
    for mode in ("w", "a", "x", "r+", "wb"):
        found = writes.from_event("open", (str(target), mode, 0))
        assert found == writes.Write("open", (real(target),)), mode
    for flag in (os.O_WRONLY, os.O_RDWR, os.O_CREAT, os.O_APPEND, os.O_TRUNC):
        assert writes.from_event("open", (target, None, flag)).paths == (real(target),)


def test_an_open_for_reading_writes_nothing(tmp_path):
    assert writes.from_event("open", (str(tmp_path / "f"), "r", os.O_RDONLY)) is None
    assert writes.from_event("open", (str(tmp_path / "f"), "rb", 0)) is None
    assert writes.from_event("open", (str(tmp_path / "f"), None, os.O_RDONLY)) is None


def test_a_descriptor_or_an_empty_name_names_no_path(tmp_path):
    assert writes.from_event("open", (3, "w", os.O_WRONLY)) is None
    assert writes.from_event("open", ("", "w", os.O_WRONLY)) is None
    assert writes.from_event("os.truncate", (3, 0)) is None
    assert writes.from_event("os.chmod", (3, 0o600, None)) is None


def test_a_rename_names_both_ends(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    found = writes.from_event("os.rename", (str(a), str(b), None, None))
    assert found == writes.Write("os.rename", (real(a), real(b)))


@POSIX
def test_a_link_names_the_new_name_and_does_not_follow_it(tmp_path):
    (tmp_path / "out").mkdir()
    os.symlink(tmp_path / "out", tmp_path / "link")
    for event, args in (("os.symlink", ("x", str(tmp_path / "link"), None)),
                        ("os.link", ("x", str(tmp_path / "link"), None, None))):
        assert writes.from_event(event, args).paths == (str(Path(real(tmp_path)) / "link"),)


@POSIX
def test_a_removal_names_the_link_itself_and_an_open_follows_it(tmp_path):
    (tmp_path / "out").mkdir()
    os.symlink(tmp_path / "out", tmp_path / "link")
    link = str(Path(real(tmp_path)) / "link")
    for event, args in (("os.remove", (str(tmp_path / "link"), None)),
                        ("os.rmdir", (str(tmp_path / "link"), None)),
                        ("os.mkdir", (str(tmp_path / "link"), 0o777, None)),
                        ("shutil.rmtree", (str(tmp_path / "link"), None)),
                        ("shutil.move", ("x", str(tmp_path / "link")))):
        assert writes.from_event(event, args).paths == (link,), event
    assert writes.from_event("open", (str(tmp_path / "link" / "f"), "w", 0)).paths \
        == (real(tmp_path / "out" / "f"),)


def test_each_path_event_names_its_path(tmp_path):
    target, dest = str(tmp_path / "t"), str(tmp_path / "d")
    rows = {
        "os.truncate": ((target, 0), target),
        "os.chmod": ((target, 0o600, None), target),
        "os.chown": ((target, 0, 0, None), target),
        "os.utime": ((target, None, None, None), target),
        "os.setxattr": ((target, "user.x", b"", 0), target),
        "os.removexattr": ((target, "user.x"), target),
        "shutil.copyfile": (("src", dest), dest),
        "shutil.copytree": (("src", dest), dest),
        "tempfile.mkstemp": ((target,), target),
        "tempfile.mkdtemp": ((target,), target),
        "sqlite3.connect": ((target,), target),
    }
    for event, (args, path) in rows.items():
        assert writes.from_event(event, args) == writes.Write(event, (real(path),)), event


def test_a_relative_name_resolves_against_the_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert writes.from_event("open", ("f", "w", 0)).paths == (real(tmp_path / "f"),)


def test_every_event_with_a_reader_is_in_events():
    assert writes.EVENTS == frozenset(writes._READERS)
    assert {"open", "os.rename", "os.remove", "sqlite3.connect", "socket.bind",
            "tempfile.mkstemp", "shutil.rmtree"} <= writes.EVENTS
    for event in ("socket.connect", "socket.sendto", "os.listdir", "os.scandir"):
        assert event not in writes.EVENTS
        assert writes.from_event(event, ("x",)) is None


# --- SQLite and sockets ------------------------------------------------------------------

def test_a_read_only_or_in_memory_connect_writes_nothing(tmp_path):
    db = tmp_path / "db.sqlite"
    for database in (":memory:", "", f"file:{db}?mode=ro", f"file:{db}?mode=memory",
                     "file:x?mode=memory&cache=shared", "file:?mode=ro"):
        assert writes.from_event("sqlite3.connect", (database,)) is None, database
    assert writes.from_event("sqlite3.connect", (f"file:{db}?mode=rw",)).paths == (real(db),)
    assert writes.from_event("sqlite3.connect", (db,)).paths == (real(db),)
    assert writes.from_event("sqlite3.connect", (os.fsencode(db),)).paths == (real(db),)


def test_a_real_sqlite_connect_raises_an_event_the_reader_knows(tmp_path):
    seen = []
    listening = [True]

    def hook(event, args):
        if listening and event == "sqlite3.connect":
            seen.append(writes.from_event(event, args))

    sys.addaudithook(hook)                       # a hook stays: it stops listening below
    try:
        sqlite3.connect(tmp_path / "db.sqlite").close()
    finally:
        listening.clear()
    assert writes.Write("sqlite3.connect", (real(tmp_path / "db.sqlite"),)) in seen


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="no AF_UNIX")
def test_a_unix_bind_names_its_path_and_an_abstract_one_none(tmp_path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        found = writes.from_event("socket.bind", (sock, str(tmp_path / "s.sock")))
        assert found == writes.Write("socket.bind", (real(tmp_path / "s.sock"),))
        assert writes.from_event("socket.bind", (sock, "\0abstract")) is None
        assert writes.from_event("socket.bind", (sock, b"\0abstract")) is None
        assert writes.from_event("socket.bind", (sock, "")) is None
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as inet:
        assert writes.from_event("socket.bind", (inet, ("127.0.0.1", 0))) is None


# --- Windows long-form paths -------------------------------------------------------------

#: Long forms that name a plain path, each with the path they name.
WINDOWS_LONG = {"\\\\?\\C:\\t\\base": "C:\\t\\base",
                "\\\\?\\C:\\t\\base\\gw0\\basetemp": "C:\\t\\base\\gw0\\basetemp",
                "\\\\?\\UNC\\srv\\share\\short\\x": "\\\\srv\\share\\short\\x",
                "\\\\?\\unc\\srv\\share\\short": "\\\\srv\\share\\short"}
#: Long forms that name no plain path, kept as they are.
WINDOWS_KEPT_LONG = ("\\\\?\\C:\\t\\base\\..\\out", "\\\\?\\C:\\t\\base\\.\\x",
                     "\\\\?\\C:\\t\\base/x", "\\\\?\\C:\\t\\base\\",
                     "\\\\?\\GLOBALROOT\\Device\\C:\\t\\base\\x",
                     "\\\\?\\Volume{0}\\t\\base\\x", "\\\\.\\C:\\t\\base\\x")


def test_on_windows_a_long_form_path_is_the_plain_path_it_names(monkeypatch):
    monkeypatch.setattr(writes, "WINDOWS", True)
    for long, named in WINDOWS_LONG.items():
        assert writes.plain(long) == named, long
    for long in WINDOWS_KEPT_LONG:
        assert writes.plain(long) == long, long
    assert writes.plain("C:\\t\\base") == "C:\\t\\base"


def test_off_windows_a_long_form_path_is_a_name_like_any_other(monkeypatch):
    monkeypatch.setattr(writes, "WINDOWS", False)
    for long in WINDOWS_LONG:
        assert writes.plain(long) == long
