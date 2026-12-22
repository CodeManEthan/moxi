"""The lookup: each rule, one folder per project, Windows and POSIX spellings as strings,
symlinked homes, linked worktrees, projects that can't be read, and no process."""

from __future__ import annotations

import ntpath
import posixpath
from types import SimpleNamespace

import pytest

from moxi_directories import kinds, lookup
from moxi_directories.lookup import PROJECTS_UNREADABLE, computed, kind_dir, kind_dirs

from dirs_kit import add_project, git, git_env, hide_module, home, no_subprocess, repo, \
    set_row


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


def media() -> object:
    return home() / "media"


# --- rule 4, computed, and one folder per project ------------------------------------

def test_a_repo_under_home_gets_the_root_joined_with_its_parts_below_home():
    alpha = repo(home() / "code" / "alpha")
    (alpha / "src" / "deep").mkdir(parents=True)
    for where in (alpha, alpha / "src" / "deep"):
        found = kind_dir("media", where)
        assert (found.dir, found.rule, found.warning) == (
            media() / "code" / "alpha", "computed", None)
    assert not media().exists()


def test_a_dir_in_no_repo_is_its_own_anchor():
    loose = home() / "scratch" / "one"
    loose.mkdir(parents=True)
    assert kind_dir("media", loose).dir == media() / "scratch" / "one"


def test_home_itself_and_a_dir_outside_home_get_none(tmp_path):
    assert (kind_dir("media", home()).dir, kind_dir("media", home()).rule) == (None, "none")
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    assert kind_dir("media", outside).dir is None


def test_a_linked_worktree_gets_its_main_work_trees_dir():
    alpha = repo(home() / "code" / "alpha", commit=True)
    linked = home() / "work" / "alpha-feature"
    git("worktree", "add", "-q", str(linked), "-b", "feature", cwd=alpha)
    (linked / "src").mkdir()
    with no_subprocess():
        for where in (linked, linked / "src"):
            assert kind_dir("media", where).dir == media() / "code" / "alpha"


def test_a_symlinked_spelling_of_a_repo_gives_the_repos_own_dir():
    alpha = repo(home() / "code" / "alpha")
    (alpha / "src").mkdir()
    (home() / "alpha-link").symlink_to(alpha)
    assert kind_dir("media", home() / "alpha-link" / "src").dir == \
        media() / "code" / "alpha"


def test_a_symlinked_home_gives_one_answer_for_either_spelling(tmp_path, monkeypatch):
    real_home = tmp_path / "var" / "home" / "sample"
    real_home.mkdir(parents=True)
    linked_home = tmp_path / "home-link"
    linked_home.symlink_to(real_home)
    monkeypatch.setenv("HOME", str(linked_home))
    monkeypatch.setenv("USERPROFILE", str(linked_home))
    alpha = repo(real_home / "code" / "alpha")
    (alpha / "src").mkdir()
    answers = {kind_dir("media", where).dir for where in (
        alpha, alpha / "src", linked_home / "code" / "alpha" / "src")}
    assert answers == {linked_home / "media" / "code" / "alpha"}


# --- rules 2 and 3 -------------------------------------------------------------------

def test_an_excluded_dir_gets_none():
    set_row("media.exclude", '["~/personal"]')
    diary = repo(home() / "personal" / "diary")
    found = kind_dir("media", diary)
    assert (found.dir, found.rule) == (None, "excluded")


def test_a_session_inside_the_root_gets_its_own_dir():
    (media() / "code" / "alpha").mkdir(parents=True)
    found = kind_dir("media", media() / "code" / "alpha")
    assert (found.dir, found.rule) == (media() / "code" / "alpha", "inside")


def test_a_symlinked_root_is_still_inside(tmp_path):
    vault = tmp_path / "vault"
    (vault / "shots").mkdir(parents=True)
    media().symlink_to(vault)
    assert kind_dir("media", vault / "shots").rule == "inside"
    assert kind_dir("media", media() / "shots").rule == "inside"


def test_a_kind_turned_off_answers_none_and_is_left_out_of_kind_dirs():
    set_row("media.enabled", "false")
    alpha = repo(home() / "code" / "alpha")
    assert (kind_dir("media", alpha).dir, kind_dir("media", alpha).rule) == (None, "off")
    assert kind_dirs(alpha) == {}


def test_an_unknown_kind_and_a_relative_path_are_refused():
    with pytest.raises(ValueError, match="no directory kind"):
        kind_dir("datasets", home())
    with pytest.raises(ValueError, match="absolute path"):
        kind_dir("media", "code/alpha")


# --- rule 1, projects ----------------------------------------------------------------

def test_a_projects_root_is_the_anchor_from_any_dir_inside():
    beta = home() / "code" / "beta"
    (beta / "deep" / "er").mkdir(parents=True)
    add_project("beta", beta)
    found = kind_dir("media", beta / "deep" / "er")
    assert (found.dir, found.rule) == (media() / "code" / "beta", "project")
    from dirs_kit import moxi_cmd

    code, out, err = moxi_cmd("projects", "set", "beta", "--no-dir", "media")
    assert code == 0, out + err
    found = kind_dir("media", beta / "deep" / "er")
    assert (found.dir, found.rule) == (media() / "code" / "beta", "computed")


def test_a_rows_own_dir_answers_absolute_as_stored_and_relative_under_the_root():
    kind = kinds.get("media")
    alpha = str(home() / "code" / "alpha")
    stored = SimpleNamespace(root=alpha, dirs={"media": str(home() / "big" / "alpha")})
    found = lookup.resolve(kind, alpha, stored, None, lambda: alpha)
    assert (found.dir, found.rule) == (home() / "big" / "alpha", "project")
    relative = SimpleNamespace(root=alpha, dirs={"media": "code/alpha-media"})
    found = lookup.resolve(kind, alpha, relative, None, lambda: alpha)
    assert found.dir == media() / "code" / "alpha-media"
    plain = SimpleNamespace(root=alpha)
    assert lookup.resolve(kind, alpha, plain, None, lambda: alpha).rule == "computed"


def test_projects_that_cannot_be_read_go_on_with_a_warning():
    import moxi.paths

    store = moxi.paths.Layout("projects").data_dir() / "projects.db"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_bytes(b"not a database" * 100)
    alpha = repo(home() / "code" / "alpha")
    found = kind_dir("media", alpha)
    assert (found.dir, found.warning) == (media() / "code" / "alpha", PROJECTS_UNREADABLE)


def test_without_projects_the_path_alone_decides(monkeypatch):
    beta = home() / "code" / "beta"
    (beta / "sub").mkdir(parents=True)
    add_project("beta", beta)
    hide_module(monkeypatch, "projects")
    assert kind_dir("media", beta / "sub").dir == media() / "code" / "beta" / "sub"


def test_kind_dirs_reads_projects_once_for_every_kind(monkeypatch):
    set_row("datasets.root", "~/datasets")
    alpha = repo(home() / "code" / "alpha")
    calls = []
    real = lookup.project_for
    monkeypatch.setattr(lookup, "project_for", lambda path: calls.append(path)
                        or real(path))
    found = kind_dirs(alpha)
    assert list(found) == ["media", "datasets"]
    assert found["datasets"].dir == home() / "datasets" / "code" / "alpha"
    assert len(calls) == 1


# --- the OS path shapes, as pure strings ---------------------------------------------

@pytest.mark.parametrize(("flavour", "anchor", "root", "home_dir", "answer"), [
    (posixpath, "/home/sample/code/x", "/home/sample/media", "/home/sample",
     "/home/sample/media/code/x"),
    (posixpath, "/Users/sample/code/x", "/Users/sample/media", "/Users/sample",
     "/Users/sample/media/code/x"),
    (ntpath, r"C:\Users\sample\code\x", r"C:\Users\sample\media", r"C:\Users\sample",
     r"C:\Users\sample\media\code\x"),
    (ntpath, r"c:\users\SAMPLE\Code\x", r"C:\Users\sample\media", r"C:\Users\sample",
     r"C:\Users\sample\media\Code\x"),
    (ntpath, "C:/Users/sample/code/x", r"C:\Users\sample\media", r"C:\Users\sample",
     r"C:\Users\sample\media\code\x"),
    (ntpath, r"D:\Users\sample\code", r"C:\Users\sample\media", r"C:\Users\sample", None),
    (ntpath, r"C:\Users\sample", r"C:\Users\sample\media", r"C:\Users\sample", None),
    (ntpath, r"C:\Users\sample\MEDIA\x", r"C:\Users\sample\media", r"C:\Users\sample",
     None),
    (posixpath, "/home/sample/media/x", "/home/sample/media", "/home/sample", None),
])
def test_computed_on_each_os(flavour, anchor, root, home_dir, answer):
    assert computed(anchor, root, [], home_dir, flavour=flavour) == answer


def test_computed_leaves_out_an_excluded_anchor_on_windows():
    assert computed(r"C:\Users\sample\Private\x", r"C:\Users\sample\media",
                    [r"c:\users\sample\private"], r"C:\Users\sample",
                    flavour=ntpath) is None
