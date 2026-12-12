"""The core's reading of which audit events write, and where (`moxi.writes`)."""

from __future__ import annotations

import os
import socket
import sqlite3
import sys
from pathlib import Path

import pytest
from conftest import link_dir

from moxi import writes

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="symlinks and Unix sockets")


def real(path: Path | str) -> str:
    return os.path.realpath(path)


def dir_fd(path: Path) -> int:
    """A descriptor for `path`, including a native directory handle on Windows."""
    if os.name != "nt":
        return os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    import ctypes
    import msvcrt
    from ctypes import wintypes

    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0x80000000, 7, None, 3, 0x02000000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return msvcrt.open_osfhandle(handle, os.O_RDONLY)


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


def test_every_dir_relative_event_resolves_from_its_descriptor(tmp_path):
    fd = dir_fd(tmp_path)
    try:
        rows = {
            "os.mkdir": ("made", 0o700, fd),
            "os.rename": ("old", "made", fd, fd),
            "os.remove": ("made", fd),
            "os.rmdir": ("made", fd),
            "os.symlink": ("old", "made", fd),
            "os.link": ("old", "made", fd, fd),
            "os.chmod": ("made", 0o600, fd),
            "os.chown": ("made", 0, 0, fd),
            "os.utime": ("made", None, None, fd),
            "shutil.rmtree": ("made", fd),
        }
        for event, args in rows.items():
            found = writes.from_event(event, args)
            expected = (real(tmp_path / "old"), real(tmp_path / "made")) \
                if event == "os.rename" else (real(tmp_path / "made"),)
            assert found.paths == expected, event
    finally:
        os.close(fd)


@POSIX
def test_a_no_follow_path_resolves_symlinks_before_dot_dot(tmp_path):
    (tmp_path / "outside" / "sub").mkdir(parents=True)
    (tmp_path / "safe").mkdir()
    os.symlink(tmp_path / "outside" / "sub", tmp_path / "safe" / "link")
    found = writes.from_event(
        "os.remove", (str(tmp_path / "safe" / "link" / ".." / "sentinel"), None))
    assert found.paths == (real(tmp_path / "outside" / "sentinel"),)


def test_every_event_with_a_reader_is_in_events():
    assert writes.EVENTS == frozenset(writes._READERS)
    assert {"open", "os.rename", "os.remove", "sqlite3.connect", "socket.bind",
            "tempfile.mkstemp", "shutil.rmtree"} <= writes.EVENTS
    for event in ("socket.connect", "socket.sendto", "os.listdir", "os.scandir"):
        assert event not in writes.EVENTS
        assert writes.from_event(event, ("x",)) is None


def test_an_open_event_is_judged_against_the_cwd(tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(tmp_path)
    fd = dir_fd(elsewhere)
    try:
        found = writes.from_event("open", ("made", None, os.O_WRONLY | os.O_CREAT, fd))
        assert found.paths == (real(tmp_path / "made"),)
    finally:
        os.close(fd)


# --- SQLite and sockets ------------------------------------------------------------------

def test_a_read_only_or_in_memory_connect_writes_nothing(tmp_path):
    db = tmp_path / "db.sqlite"
    for database in (":memory:", "", f"file:{db}?mode=ro", f"file:{db}?mode=memory",
                     "file:x?mode=memory&cache=shared", "file:?mode=ro"):
        assert writes.from_event("sqlite3.connect", (database,)) is None, database
    assert writes.from_event("sqlite3.connect", (f"file:{db}?mode=rw",)).paths == (real(db),)
    assert writes.from_event("sqlite3.connect", (db,)).paths == (real(db),)
    assert writes.from_event("sqlite3.connect", (os.fsencode(db),)).paths == (real(db),)


def test_sqlite_file_uris_name_the_decoded_native_path(tmp_path, monkeypatch):
    db = tmp_path / "a database.sqlite"
    assert writes.from_event("sqlite3.connect", (db.as_uri(),)).paths == (real(db),)
    assert writes.from_event("sqlite3.connect", (f"file:{db.parent}/a%20database.sqlite",)) \
        .paths == (real(db),)
    monkeypatch.setattr(writes, "WINDOWS", True)
    assert writes._sqlite_uri_path("file:///C:/Users/ann/a%20database.sqlite") \
        == "C:\\Users\\ann\\a database.sqlite"
    assert writes._sqlite_uri_path("file://server/share/a.sqlite") \
        == "\\\\server\\share\\a.sqlite"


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



# --- Windows: a path resolved while its item is being deleted -------------------------------
#
# NTFS names an item deleted while a handle is open on it `\$Extend\$Deleted\<id>`, and
# ntpath.realpath reads a path's name from such a handle. These rows answer realpath as a
# race on Windows does, with Windows paths, so they run on every system.

#: The volume's name for a deleted item, as realpath gives it.
DELETED = "\\\\?\\C:\\$Extend\\$Deleted\\0001000000175341635A09D3"


def deleted_while_resolved(monkeypatch, answers: dict[str, str],
                           links: tuple[str, ...] = ()) -> None:
    """Judge as Windows does, with realpath giving `answers` for those paths and any other
    `C:\\` path as it is, and `links` the only names that are links, so no row reads this
    machine's disk."""
    import ntpath

    monkeypatch.setattr(writes, "WINDOWS", True)
    monkeypatch.setattr(writes, "_is_plain_name", lambda path: path not in links)
    real_path = os.path.realpath

    def realpath(path, *args, **kwargs):
        text = os.fsdecode(path)
        if text in answers:
            return answers[text]
        if text.startswith("C:\\"):
            return ntpath.normpath(text)
        return real_path(path, *args, **kwargs)

    monkeypatch.setattr(os.path, "realpath", realpath)


def test_a_removal_whose_parent_is_being_deleted_names_the_path_passed(monkeypatch):
    deleted_while_resolved(monkeypatch, {"C:\\t\\base\\ep": DELETED})
    found = writes.from_event("os.remove", ("C:\\t\\base\\ep\\hello.json", None))
    assert found.paths == ("C:\\t\\base\\ep\\hello.json",)


def test_an_open_of_a_file_being_deleted_names_the_path_passed(monkeypatch):
    # The folder's name is matched in any case, as NTFS matches it.
    deleted_while_resolved(monkeypatch, {
        "C:\\t\\base\\hello.json": "\\\\?\\C:\\$EXTEND\\$deleted\\000200000016BB274ECDE5E4"})
    found = writes.from_event("open", ("C:\\t\\base\\hello.json", "w", 0))
    assert found.paths == ("C:\\t\\base\\hello.json",)


def test_a_deleted_part_is_placed_by_the_names_after_its_id_and_walks_up(monkeypatch):
    # `a` was deleted while `a\b` was resolved, so realpath joined the unresolved `b` on
    # a's deleted name: one name after the id places the deleted part one name up. Its
    # parent `base` is being deleted too, so the walk goes up once more.
    deleted_while_resolved(monkeypatch, {
        "C:\\t\\base\\a\\b": DELETED + "\\b",
        "C:\\t\\base": "\\\\?\\C:\\$Extend\\$Deleted\\00010000001753416300000000"})
    found = writes.from_event("os.remove", ("C:\\t\\base\\a\\b\\hello.json", None))
    assert found.paths == ("C:\\t\\base\\a\\b\\hello.json",)


def test_a_deleted_name_that_cannot_be_placed_stands(monkeypatch):
    # The names after the id are not the passed path's, or there are as many as it has.
    deleted_while_resolved(monkeypatch, {"C:\\t\\base\\a\\b": DELETED + "\\other",
                                         "C:\\t\\x": DELETED + "\\t\\x"})
    assert writes.from_event("os.remove", ("C:\\t\\base\\a\\b\\f", None)).paths \
        == ("C:\\$Extend\\$Deleted\\0001000000175341635A09D3\\other\\f",)
    assert writes.from_event("os.remove", ("C:\\t\\x\\f", None)).paths \
        == ("C:\\$Extend\\$Deleted\\0001000000175341635A09D3\\t\\x\\f",)


def test_a_link_whose_target_is_being_deleted_keeps_the_deleted_name(monkeypatch):
    # `link` is a junction to a folder outside the tmp that is being deleted: judged by
    # its own name it would pass, and a write through it lands outside.
    deleted_while_resolved(monkeypatch, {"C:\\t\\base\\link": DELETED,
                                         "C:\\t\\base\\link\\f": DELETED + "\\f"},
                           links=("C:\\t\\base\\link",))
    assert writes.from_event("open", ("C:\\t\\base\\link\\f", "w", 0)).paths \
        == ("C:\\$Extend\\$Deleted\\0001000000175341635A09D3\\f",)
    assert writes.from_event("os.remove", ("C:\\t\\base\\link\\f", None)).paths \
        == ("C:\\$Extend\\$Deleted\\0001000000175341635A09D3\\f",)


def test_a_link_in_the_names_after_the_deleted_part_keeps_the_deleted_name(monkeypatch):
    # `L` is a dangling link whose target text is `C:\\$Extend\\$Deleted\\zz\\L`: realpath
    # gives that text, so the one name after the id places `base` as the deleted part,
    # and `base` is no link. `L` is, and a write through it lands where its target is.
    deleted_while_resolved(monkeypatch, {"C:\\t\\base\\L": DELETED + "\\L",
                                         "C:\\t\\base\\L\\f": DELETED + "\\L\\f"},
                           links=("C:\\t\\base\\L",))
    assert writes.from_event("open", ("C:\\t\\base\\L", "w", 0)).paths \
        == (DELETED[4:] + "\\L",)
    assert writes.from_event("open", ("C:\\t\\base\\L\\f", "w", 0)).paths \
        == (DELETED[4:] + "\\L\\f",)


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS's deleted-items folder is Windows'")
def test_on_windows_a_symlink_spelling_a_deleted_name_keeps_it(tmp_path):
    from moxi_dev.testing import need_symlinks

    need_symlinks()
    drive = os.path.splitdrive(str(tmp_path))[0]
    link = tmp_path / "L"
    os.symlink(drive + "\\$Extend\\$Deleted\\zz\\L", link)
    for path in (link, link / "f"):
        (judged,) = writes.from_event("open", (str(path), "w", 0)).paths
        assert judged.lower().startswith(drive.lower() + "\\$extend\\$deleted\\"), judged


def test_a_plain_name_is_one_gone_or_no_link(tmp_path):
    (tmp_path / "target").mkdir()
    (tmp_path / "file").write_text("x")
    link_dir(tmp_path / "link", tmp_path / "target")
    assert writes._is_plain_name(str(tmp_path / "target"))
    assert writes._is_plain_name(str(tmp_path / "file"))
    assert writes._is_plain_name(str(tmp_path / "gone"))
    assert not writes._is_plain_name(str(tmp_path / "link"))
