"""Browse's folder read: the path rules in both flavours (`posixpath` and `ntpath`, so the
Windows rules are tested on any system), and `/api/browse` through loopback's strict app,
on this system: the roots (the home folder and `browse.roots`), folders alone with hidden
ones left out, sorted with names that differ by case alone kept apart, at most 200 with
how many more, `..` and paths outside refused, links resolved before the compare, a gone
root said, a folder that doesn't answer in time said without holding the read, and the
route out of the gateway's reach, so the phone gets none of it.

The read runs the same on Windows and macOS: run this file there too
(`tests/test_browse.py`), with `tests/test_browser_home_projects.py` for the form.
"""

from __future__ import annotations

import contextlib
import ntpath
import os
import posixpath
import stat as stat_mode
import sys
import threading
import time
from types import SimpleNamespace
from urllib.parse import quote

import pytest

import moxi.config
from moxi_dev.testing import need_symlinks
from moxi_projects import browse, page, pagehandlers, pagestat
from test_page import LB, get, read, refused


@pytest.fixture(autouse=True)
def own_pools(monkeypatch):
    """Pools of the test's own, so no thread or late answer leaks between tests."""
    monkeypatch.setattr(pagestat, "_POOL", pagestat.Pool())
    monkeypatch.setattr(browse, "_POOLS", {})
    monkeypatch.setattr(browse, "KEPT_S", 0.0)


@pytest.fixture
def home(tmp_path, monkeypatch):
    found = tmp_path / "you"
    found.mkdir()
    monkeypatch.setenv("HOME", str(found))
    monkeypatch.setenv("USERPROFILE", str(found))
    return found


def browsed(path=None) -> dict:
    return read("/api/browse", "" if path is None else f"path={quote(str(path), safe='')}")


def names(body: dict) -> list[str]:
    return [row["name"] for row in body["folders"]]


# -- the path rules, in both flavours --------------------------------------------------------

@pytest.mark.parametrize("path, root, below", [
    ("/home/you", "/home/you", ()),
    ("/home/you/code/a", "/home/you", ("code", "a")),
    ("/home/you/code/", "/home/you/", ("code",)),
    ("/home/young", "/home/you", None),
    ("/home/You/code", "/home/you", None),
    ("/srv", "/home/you", None),
    ("/anything", "/", ("anything",)),
])
def test_the_posix_rule_compares_parts_as_written(path, root, below):
    assert browse.parts_below(path, root, posixpath) == below


@pytest.mark.parametrize("path, root, below", [
    (r"C:\Users\you\code", r"C:\Users\you", ("code",)),
    (r"c:/users/YOU/Code/a", r"C:\Users\you", ("Code", "a")),
    (r"C:\Users\young", r"C:\Users\you", None),
    (r"D:\Users\you", r"C:\Users\you", None),
    (r"D:\code\a", "D:\\", ("code", "a")),
    (r"\\server\share\work\a", r"\\server\share", ("work", "a")),
    (r"//SERVER/Share/work", r"\\server\share\work", ()),
    (r"\\server\other\work", r"\\server\share", None),
    (r"\\server\share\work", r"C:\work", None),
])
def test_the_windows_rule_ignores_case_and_takes_both_separators(path, root, below):
    assert browse.parts_below(path, root, ntpath) == below


def test_a_dot_dot_part_is_found_by_either_separator():
    assert browse.has_up("/home/you/../etc", posixpath)
    assert not browse.has_up("/home/you/..x", posixpath)
    assert not browse.has_up("/home/you\\..", posixpath)
    assert browse.has_up(r"C:\Users\you\..\x", ntpath)
    assert browse.has_up("C:/Users/you/../x", ntpath)
    assert browse.has_up(r"\\server\share\..", ntpath)


def test_crumbs_join_with_the_systems_own_separator():
    assert browse.crumbs(r"C:\Users\you", ("code", "a"), ntpath) == [
        (r"C:\Users\you", r"C:\Users\you"), ("code", r"C:\Users\you\code"),
        ("a", r"C:\Users\you\code\a")]
    assert browse.crumbs("/home/you", ("code",), posixpath) == [
        ("/home/you", "/home/you"), ("code", "/home/you/code")]


def test_a_path_under_two_roots_takes_the_wider_one():
    roots = ["/home/you/code", "/home/you"]
    assert browse.inside_any("/home/you/code/a", roots, posixpath) == "/home/you"
    assert browse.inside_any("/srv/a", roots, posixpath) is None


# -- the read ----------------------------------------------------------------------------

def test_the_route_is_a_read_the_gateway_never_reaches():
    routes = {r["path"]: r for r in LB.export(page.PAGE)["routes"]}
    assert routes["/api/browse"]["kind"] == "read"
    assert routes["/api/browse"]["gateway"] is False


def made_apart_by_case(parent, lower: str) -> bool:
    """Make `lower` under `parent`, then its capitalised spelling where the disk keeps names
    that differ by case alone apart (Linux's do; macOS' and Windows' usual ones don't);
    whether it did."""
    (parent / lower).mkdir()
    upper = lower.capitalize()
    if (parent / upper).exists():
        return False
    (parent / upper).mkdir()
    return True


def test_it_lists_the_homes_dirs_alone_by_name_without_hidden_ones(home):
    for name in ("zeta", "beta", ".hidden", "node"):
        (home / name).mkdir()
    apart = made_apart_by_case(home, "alpha")
    (home / "notes.txt").write_text("x")
    (home / "a-file").write_text("x")
    body = browsed()
    assert body["roots"] == [{"path": str(home), "state": "up"}]
    assert (body["path"], body["root"]) == (str(home), str(home))
    assert body["crumbs"] == [{"name": str(home), "path": str(home)}]
    assert names(body) == [*(["Alpha"] if apart else []), "alpha", "beta", "node", "zeta"]
    assert body["folders"][0]["path"] == os.path.join(str(home), names(body)[0])
    assert (body["more"], body["problem"], body["note"]) == (0, None, None)
    assert browsed(home) == body


def test_a_dir_below_has_crumbs_from_its_root(home):
    (home / "code" / "finch").mkdir(parents=True)
    body = browsed(home / "code")
    assert names(body) == ["finch"]
    assert [c["path"] for c in body["crumbs"]] == [str(home), str(home / "code")]
    assert browsed(str(home / "code") + os.sep)["path"] == str(home / "code")


def test_past_200_dirs_it_says_how_many_more(home):
    for i in range(203):
        (home / f"f{i:03d}").mkdir()
    body = browsed()
    assert len(body["folders"]) == browse.LIST_MAX == 200
    assert names(body)[-1] == "f199" and body["more"] == 3


@pytest.mark.parametrize("tail", [["..", "x"], ["code", "..", ".."]])
def test_a_dot_dot_path_is_refused(home, tail):
    (home / "code").mkdir()
    typed = os.sep.join([str(home), *tail])
    assert refused(get("/api/browse", f"path={quote(typed, safe='')}")) == \
        pagehandlers.BROWSE_BAD


@pytest.mark.parametrize("typed", ["code", "~/code", "./code"])
def test_a_relative_path_is_refused(home, typed):
    assert refused(get("/api/browse", f"path={quote(typed, safe='')}")) == \
        pagehandlers.BROWSE_BAD


def test_a_path_outside_every_root_is_refused(home, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    assert refused(get("/api/browse", f"path={quote(str(tmp_path / 'elsewhere'), safe='')}")) \
        == pagehandlers.BROWSE_OUTSIDE


def test_a_link_out_of_the_roots_is_refused_and_left_out(home, tmp_path):
    need_symlinks()
    (tmp_path / "elsewhere" / "inner").mkdir(parents=True)
    (home / "code").mkdir()
    os.symlink(tmp_path / "elsewhere", home / "out", target_is_directory=True)
    os.symlink(home / "code", home / "in", target_is_directory=True)
    assert names(browsed()) == ["code", "in"]
    assert refused(get("/api/browse", f"path={quote(str(home / 'out'), safe='')}")) == \
        pagehandlers.BROWSE_OUTSIDE


def test_browse_roots_add_dirs_and_a_gone_one_is_said(home, tmp_path):
    work = tmp_path / "work"
    (work / "site").mkdir(parents=True)
    (home / "code").mkdir()
    moxi.config.set_value("projects", "browse.roots",
                          [str(work), str(tmp_path / "gone"), "~/code", str(home)], by="test")
    body = browsed()
    assert body["roots"] == [{"path": str(home), "state": "up"},
                             {"path": str(work), "state": "up"},
                             {"path": str(tmp_path / "gone"), "state": "gone"},
                             {"path": str(home / "code"), "state": "up"}]
    assert names(browsed(work)) == ["site"]
    gone = browsed(tmp_path / "gone")
    assert gone["problem"] == pagehandlers.BROWSE_PROBLEMS["gone"] and gone["folders"] == []


def test_with_no_root_that_reads_it_says_so(home, monkeypatch):
    monkeypatch.setattr(pagehandlers, "_home", lambda: str(home / "nowhere"))
    body = browsed()
    assert body["roots"] == [{"path": str(home / "nowhere"), "state": "gone"}]
    assert body["path"] is None and body["problem"] == pagehandlers.BROWSE_PROBLEMS["none"]


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="a folder's read bit is POSIX's, and root reads every folder")
def test_a_dir_that_cant_be_read_is_said(home):
    shut = home / "shut"
    shut.mkdir()
    shut.chmod(0o000)
    try:
        assert browsed(shut)["problem"] == pagehandlers.BROWSE_PROBLEMS["unreadable"]
    finally:
        shut.chmod(0o700)


def test_a_dir_that_hangs_is_said_and_holds_no_read(home, monkeypatch):
    (home / "slow").mkdir()
    release = threading.Event()
    real = browse._list_dir

    def stuck(path):
        if path.endswith("slow"):
            release.wait(30)
        return real(path)

    monkeypatch.setattr(browse, "_list_dir", stuck)
    try:
        start = time.monotonic()
        body = browsed(home / "slow")
        assert body["problem"] == pagehandlers.BROWSE_PROBLEMS["slow"]
        assert time.monotonic() - start < browse.BOUND_S + 5
        assert browsed()["path"] == str(home)
    finally:
        release.set()


def test_a_root_that_hangs_holds_up_no_other_root(home, tmp_path, monkeypatch):
    (home / "code").mkdir()
    work = tmp_path / "work"
    (work / "site").mkdir(parents=True)
    hung = [tmp_path / "nas-a", tmp_path / "nas-b"]
    moxi.config.set_value("projects", "browse.roots", [str(hung[0]), str(work), str(hung[1])],
                          by="test")
    release = threading.Event()
    real, real_stat = browse._real, browse._stat

    def held(path):
        if any(path.startswith(str(root)) for root in hung):
            release.wait(30)

    monkeypatch.setattr(browse, "_real", lambda path: held(path) or real(path))
    monkeypatch.setattr(browse, "_stat", lambda path: held(path) or real_stat(path))
    monkeypatch.setattr(browse, "ROOT_BOUND_S", 1.0)
    try:
        start = time.monotonic()
        body = browsed()
        first_s = time.monotonic() - start
        assert body["roots"] == [{"path": str(home), "state": "up"},
                                 {"path": str(hung[0]), "state": "unknown"},
                                 {"path": str(work), "state": "up"},
                                 {"path": str(hung[1]), "state": "unknown"}]
        assert (names(body), body["problem"]) == (["code"], None)
        assert 2 * browse.ROOT_BOUND_S <= first_s < 2 * browse.ROOT_BOUND_S + 5
        # Each hung root is waited on once: with its call still out, the next read lists
        # at once, and every other root, read in turn, still lists.
        start = time.monotonic()
        assert names(browsed(home)) == ["code"]
        assert names(browsed(work)) == ["site"]
        assert time.monotonic() - start < 2 * browse.ROOT_BOUND_S
        assert browsed(hung[1])["problem"] == pagehandlers.BROWSE_PROBLEMS["slow"]
    finally:
        release.set()


class _Entry:
    """A `DirEntry` the test says more of: that it is a junction, or what its `stat` is."""

    def __init__(self, entry, *, junction=False, found=None):
        self._entry, self._junction, self._found = entry, junction, found
        self.name, self.path = entry.name, entry.path

    def is_dir(self):
        return self._entry.is_dir()

    def is_symlink(self):
        return self._entry.is_symlink()

    def is_junction(self):
        return self._junction or self._entry.is_junction()

    def stat(self, *, follow_symlinks=True):
        return self._found or self._entry.stat(follow_symlinks=follow_symlinks)


def say_entries(monkeypatch, **said):
    """Browse's listing reads each entry named in `said` as said there."""
    def scan(path):
        with os.scandir(path) as entries:
            return contextlib.nullcontext(
                [_Entry(entry, **said.get(entry.name, {})) for entry in entries])

    monkeypatch.setattr(browse, "_scandir", scan)


def test_a_junction_out_of_the_roots_is_left_out_and_refused(home, tmp_path, monkeypatch):
    (tmp_path / "elsewhere").mkdir()
    for name in ("code", "jump-in", "jump-out"):
        (home / name).mkdir()
    leads = {str(home / "jump-out"): str(tmp_path / "elsewhere"),
             str(home / "jump-in"): str(home / "code")}
    real = browse._real
    monkeypatch.setattr(browse, "_real", lambda path: leads.get(path) or real(path))
    say_entries(monkeypatch, **{"jump-in": {"junction": True}, "jump-out": {"junction": True}})
    assert names(browsed()) == ["code", "jump-in"]
    assert refused(get("/api/browse", f"path={quote(str(home / 'jump-out'), safe='')}")) == \
        pagehandlers.BROWSE_OUTSIDE


@pytest.mark.skipif(sys.platform != "win32", reason="a junction is Windows'")
def test_a_real_junction_out_of_the_roots_is_left_out(home, tmp_path):
    import _winapi

    (tmp_path / "elsewhere").mkdir()
    (home / "code").mkdir()
    _winapi.CreateJunction(str(tmp_path / "elsewhere"), str(home / "jump-out"))
    _winapi.CreateJunction(str(home / "code"), str(home / "jump-in"))
    assert names(browsed()) == ["code", "jump-in"]


@pytest.mark.parametrize("found", [
    SimpleNamespace(st_file_attributes=0x2),
    SimpleNamespace(st_file_attributes=0x4),
    SimpleNamespace(st_flags=stat_mode.UF_HIDDEN),
], ids=["windows-hidden", "windows-system", "macos-hidden"])
def test_a_dir_flagged_hidden_is_left_out(home, monkeypatch, found):
    for name in ("plain", "flagged"):
        (home / name).mkdir()
    monkeypatch.setattr(browse, "_FLAGGED", True)
    say_entries(monkeypatch, plain={"found": SimpleNamespace(st_file_attributes=0x10,
                                                             st_flags=0)},
                flagged={"found": found})
    assert names(browsed()) == ["plain"]


def test_a_stat_without_attributes_or_flags_hides_nothing():
    assert not browse.flagged_hidden(SimpleNamespace(st_mode=stat_mode.S_IFDIR))
    assert not browse.flagged_hidden(SimpleNamespace(st_file_attributes=0x10, st_flags=0))


@pytest.mark.skipif(sys.platform not in ("win32", "darwin"),
                    reason="the hidden attribute is Windows', the hidden flag macOS'")
def test_a_dir_this_system_marks_hidden_is_left_out(home):
    (home / "plain").mkdir()
    marked = home / "marked"
    marked.mkdir()
    if sys.platform == "win32":
        import ctypes

        assert ctypes.windll.kernel32.SetFileAttributesW(str(marked), 0x2)
    else:
        os.chflags(marked, stat_mode.UF_HIDDEN)
    assert names(browsed()) == ["plain"]


def test_the_config_check_refuses_a_relative_browse_root():
    from moxi.config import ConfigError

    from moxi_projects import settings

    settings.check_text('[browse]\nroots = ["~/code", "~"]\n')
    for text in ('[browse]\nroots = ["code"]\n', '[browse]\nroots = [""]\n',
                 '[browse]\nroots = "x"\n', '[browse]\nroots = ["~someone/x"]\n'):
        with pytest.raises(ConfigError):
            settings.check_text(text)
