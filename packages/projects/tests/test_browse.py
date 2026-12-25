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

import ntpath
import os
import posixpath
import sys
import threading
import time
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
    monkeypatch.setattr(browse, "_POOL", pagestat.Pool(
        workers=browse.WORKERS, kept_s=0.0, ask=browse._asked, name="test-browse"))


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
    return [folder["name"] for folder in body["folders"]]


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


def test_it_lists_the_homes_folders_alone_by_name_without_hidden_ones(home):
    for name in ("zeta", "Alpha", "alpha", "beta", ".hidden", "node"):
        (home / name).mkdir()
    (home / "notes.txt").write_text("x")
    (home / "a-file").write_text("x")
    body = browsed()
    assert body["roots"] == [{"path": str(home), "state": "up"}]
    assert (body["path"], body["root"]) == (str(home), str(home))
    assert body["crumbs"] == [{"name": str(home), "path": str(home)}]
    assert names(body) == ["Alpha", "alpha", "beta", "node", "zeta"]
    assert body["folders"][0]["path"] == os.path.join(str(home), "Alpha")
    assert (body["more"], body["problem"], body["note"]) == (0, None, None)
    assert browsed(home) == body


def test_a_folder_below_has_crumbs_from_its_root(home):
    (home / "code" / "finch").mkdir(parents=True)
    body = browsed(home / "code")
    assert names(body) == ["finch"]
    assert [c["path"] for c in body["crumbs"]] == [str(home), str(home / "code")]
    assert browsed(str(home / "code") + os.sep)["path"] == str(home / "code")


def test_past_200_folders_it_says_how_many_more(home):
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


def test_browse_roots_add_folders_and_a_gone_one_is_said(home, tmp_path):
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
def test_a_folder_that_cant_be_read_is_said(home):
    shut = home / "shut"
    shut.mkdir()
    shut.chmod(0o000)
    try:
        assert browsed(shut)["problem"] == pagehandlers.BROWSE_PROBLEMS["unreadable"]
    finally:
        shut.chmod(0o700)


def test_a_folder_that_hangs_is_said_and_holds_no_read(home, monkeypatch):
    (home / "slow").mkdir()
    release = threading.Event()
    real = browse.read_folder

    def stuck(path, roots):
        if path.endswith("slow"):
            release.wait(30)
        return real(path, roots)

    monkeypatch.setattr(browse, "read_folder", stuck)
    try:
        start = time.monotonic()
        body = browsed(home / "slow")
        assert body["problem"] == pagehandlers.BROWSE_PROBLEMS["slow"]
        assert time.monotonic() - start < browse.BOUND_S + 5
        assert browsed()["path"] == str(home)
    finally:
        release.set()


def test_the_config_check_refuses_a_relative_browse_root():
    from moxi.config import ConfigError

    from moxi_projects import settings

    settings.check_text('[browse]\nroots = ["~/code", "~"]\n')
    for text in ('[browse]\nroots = ["code"]\n', '[browse]\nroots = [""]\n',
                 '[browse]\nroots = "x"\n', '[browse]\nroots = ["~someone/x"]\n'):
        with pytest.raises(ConfigError):
            settings.check_text(text)
