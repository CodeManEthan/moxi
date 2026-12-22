"""shell_paths and glob_links over `sh` text: what a command's words name as written, what
the text's own assignments, literal `cd` and globs settle, and the limits both keep."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

import moxi_turns as turns
from moxi_turns.guards import paths
from moxi_turns.guards.paths import ShellPaths, glob_links, shell_paths

HOME = "/h/me"
ROOT = "/h/me/.store/kept"


def read(text, *, cwd="/w", home=HOME, dialect="sh") -> ShellPaths:
    return shell_paths(text, dialect=dialect, cwd=cwd, home=home, windows=False)


def written(text, **kw) -> list[str]:
    return [path.path for path in read(text, **kw).written]


def settled(text, **kw) -> list[tuple[str, tuple[str, ...]]]:
    """Each path the text settles, as `(its pattern or path, what settled it)`."""
    return [(path.pattern or path.path, path.via) for path in read(text, **kw).resolved
            if path.via]


def reaches(text, root=ROOT, **kw) -> bool:
    """Whether a settled path of `text` is, or can match, `root` or something under it."""
    met = [path.near(root) for path in read(text, **kw).resolved if path.via]
    return any(at is not None and (at + "/").startswith(root + "/") for at in met)


def test_the_names_reach_the_package():
    for name in ("shell_paths", "glob_links", "ShellPath", "ShellPaths"):
        assert getattr(turns, name) is getattr(paths, name)
        assert name in turns.__all__


# --- as written -------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "want"), [
    ("cat /a/b ~/c $HOME/d ${HOME}/e", ["/a/b", "/h/me/c", "/h/me/d", "/h/me/e"]),
    ("cat 'a b/c' \"/x y/z\"", ["/w/a b/c", "/x y/z"]),
    ("cat ../up/./x . ..", ["/up/x", "/w", "/"]),
    ("cat plain", []),
    ("tool --file=/a/b X=/c", ["/w/--file=/a/b", "/a/b", "/w/X=/c", "/c"]),
    ("wc < /in > /out 2>> err/log", ["/in", "/out", "/w/err/log"]),
    ("ls /a/b*/c", ["/a"]),
    ("cat /a$(echo /b)/c", ["/a", "/c", "/b"]),
    ("bash -c 'cat /s'", ["/s"]),
    ("cat ${x:- /d }", ["/w/${x:- /d }", "/d"]),
])
def test_paths_as_written_in_the_order_a_guard_judges_them(text, want):
    assert written(text) == want


def test_a_written_path_says_what_names_it_and_whether_it_is_whole():
    (inner, out) = read("cat /a/b* > /o").written
    assert (inner.path, inner.complete, inner.redirect) == ("/a", False, None)
    assert (out.path, out.complete, out.redirect) == ("/o", True, ">")
    assert inner.words == ("cat", "/a/b*", "/o") and inner.words is out.words
    assert inner.word.text == "/a/b*" and inner.command is out.command


def test_nothing_to_place_a_path_by_gives_none():
    assert written("cat a/b ~/c /d", cwd=None, home=None) == ["/d"]
    assert read(None) == read(7) == read([]) == ShellPaths((), (), (), truncated=False)


def test_a_list_of_words_is_read_as_sh():
    assert written(["bash", "-lc", "cat '/a b/c'"], dialect="powershell") == ["/a b/c"]


# --- on Windows: Git Bash's drive paths -------------------------------------------------

WIN_NOTES = "C:\\Users\\me\\notes"


def windows(text) -> ShellPaths:
    return shell_paths(text, dialect="sh", cwd="C:\\work", home="C:\\Users\\me",
                       windows=True)


@pytest.mark.parametrize("text", [
    "cat /c/Users/me/notes/plan.md",
    "cat /C/Users/me/notes/plan.md",
    "cat '/c/Users/me/notes/plan.md'",
    "cat 'C:\\Users\\me\\notes\\plan.md'",
    "cat \"C:\\Users\\me\\notes\\plan.md\"",
    "cat C:/Users/me/notes/plan.md",
])
def test_a_drive_path_git_bash_reads_is_written_as_the_drives(text):
    assert [p.path for p in windows(text).written] == [WIN_NOTES + "\\plan.md"]


@pytest.mark.parametrize("text", [
    "cd /c/Users/me/notes && cat plan.md",
    "d=/c/Users/me; cat $d/notes/plan.md",
    "cat /c/Users/me/no*/plan.md",
])
def test_a_drive_path_git_bash_reads_settles_where_it_leads(text):
    met = [p.near(WIN_NOTES) for p in windows(text).resolved if p.via]
    assert any(at is not None and at.lower().startswith(WIN_NOTES.lower()) for at in met), \
        windows(text).resolved


def test_a_drive_path_is_read_as_the_drives_only_in_sh_on_windows():
    assert written("cat /c/Users/me/notes/plan.md") == ["/c/Users/me/notes/plan.md"]
    ps = shell_paths("cat /c/Users/me/notes", dialect="powershell", cwd="C:\\work",
                     home=None, windows=True)
    assert WIN_NOTES not in [p.path for p in ps.written]
    # A bare `/c` is cmd's switch far more often than the drive, so it isn't `C:\`.
    assert "C:\\" not in [p.path for p in windows("cmd /c dir").written]


# --- assignments ------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "d=~/.store; cat $d/kept/x",
    "d=~/.store; cat \"${d}/kept/x\"",
    "d=$HOME/.store && cat $d/kept",
    "export D=~/.store; ls ${D}/kept",
    "a=.store b=kept; ls ~/$a/$b",
    "a=~/.st; a+=ore; ls $a/kept",
    "a=~/.store; b=$a/kept; cat $b/x",
    "for d in /other ~/.store; do ls $d/kept; done",
    "d=~/.store; bash -c \"ls $d/kept\"",
    "D=~/.store bash -c 'ls $D/kept'",
    "d=~/.store; ls --dir=$d/kept",
    "d=~/.store; echo x > $d/kept/new",
    "d=~/.store; echo $(cat $d/kept/x)",
    "d=~/.store; cat ${d:-/else}/kept/x",
    "if a; then d=~/.store; else d=/other; fi; ls $d/kept",
    "d=~/.store; false && d=/other; ls $d/kept",
    "d=~/.store; true || d=/other; ls $d/kept",
    "d=~/.store; echo x | d=/other; ls $d/kept",
])
def test_a_value_assigned_in_the_text_is_put_where_it_is_used(text):
    assert reaches(text), settled(text)


@pytest.mark.parametrize("text", [
    "d=~/work; cat $d/kept/x",
    "d=~/.store; d=/other; ls $d/kept",              # replaced
    "(d=~/.store); ls $d/kept",                      # gone with its subshell
    "d=~/.store cat $d/kept",                        # the shell expands before it sets
    "d=~/.store; echo '$d/kept'",                    # single quotes expand nothing
    "cat $unset/.store/kept",
    "d=(~/.store); ls $d/kept",                      # an array
])
def test_a_value_that_does_not_reach_is_not_put_in(text):
    assert not reaches(text), settled(text)


def test_an_unset_start_is_unresolved_and_an_unset_rest_keeps_its_start():
    got = read("cat $x/a ~/.store/$y/b")
    assert [word.text for word in got.unresolved] == ["$x/a"]
    (inner,) = read("d=~/.store; cat $d/kept/$y/b").resolved
    assert (inner.path, inner.complete, inner.via) == (ROOT, False, ("assignment",))


# --- cd ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "cd ~/.store && cat kept/x",
    "cd ~/.store && ls kept",
    "cd; cat .store/kept/x",
    "cd ~; cd .store; ls kept",
    "cd -P -- ~/.store; ls kept",
    "pushd ~/.store; ls kept",
    "cd ~/.store; cd /tmp; cd -; ls kept",
    "cd ~/.store; cat $PWD/kept/x",
    "(cd ~/.store; ls kept)",
    "bash -c 'cd ~/.store && ls kept'",
    "d=~/.store; cd $d; ls kept",
    "cd ~/.store; echo $(cat kept/x)",
    "cd ~/.store; cat < kept",
    "cd ~/.store || cd /tmp; ls kept",
    "{ cd ~/.store; }; ls kept",
])
def test_a_literal_cd_moves_the_paths_after_it(text):
    assert reaches(text), settled(text)


@pytest.mark.parametrize("text", [
    "cd /tmp && ls kept",
    "cd ~/.store; cd /tmp && ls kept",
    "cd ~/.store && ls && cd /tmp && ls kept",
    "(cd ~/.store; ls); ls kept/x",
    "echo $(cd ~/.store); ls kept/x",
    "cd ~/.store; cd $unset; ls kept",
    "cd ~/.store && git status",
    "cd ~/.store && tool --kept",
])
def test_a_cd_moves_nothing_it_does_not_reach(text):
    assert not reaches(text), settled(text)


def test_a_bare_word_is_marked_and_joined_to_where_it_runs():
    (bare,) = read("rm kept", cwd="/h/me/.store").resolved
    assert (bare.path, bare.bare, bare.via, bare.complete) == (ROOT, True, (), True)
    moved = read("cd ~/.store; rm -rf kept").resolved
    assert [(path.path, path.bare, path.via) for path in moved] == [(ROOT, True, ("cd",))]


# --- globs ------------------------------------------------------------------------------

@pytest.mark.parametrize(("pattern", "met"), [
    ("~/.st*/kept/x", ROOT + "/x"),
    ("~/.store/k?pt", ROOT),
    ("~/.store/[jk]ept/a/*.md", ROOT + "/a"),
    ("~/.store/[^a]ept", ROOT),
    ("~/.store/*", ROOT),
    ("~/.store/**/x", ROOT + "/x"),
    ("/h/*/.s*", "/h/me/.store"),                    # a folder above the root
    ("~/*/kept", None),                              # no leading dot without one
    ("~/**/kept", None),
    ("~/.store/*.md", None),
    ("~/.other*/kept", None),
    ("~/work/*", None),
])
def test_a_glob_meets_a_root_by_its_text(pattern, met):
    (path,) = [p for p in read(f"cat {pattern}").resolved if p.pattern]
    assert path.near(ROOT) == met
    assert (path.via, path.complete) == (("glob",), False)


def test_a_quoted_glob_and_a_cwd_named_with_wildcards_are_literal():
    assert not [p for p in read("cat '~/.st*/kept'").resolved if p.pattern]
    (path,) = [p for p in read("cat a*/x", cwd="/w/[app]").resolved if p.pattern]
    assert (path.path, path.near("/w/[app]/ab")) == ("/w/[app]", "/w/[app]/ab/x")
    assert path.near("/w/a/ab") is None


def test_near_compares_a_plain_path_both_ways_and_folds_when_asked():
    (path,) = read("cat /h/me/.store").written
    assert path.near(ROOT) == "/h/me/.store" and path.near("/h") == "/h/me/.store"
    assert path.near("/h/me/.stores") is None and path.near("relative") is None
    assert path.near("/H/ME/.STORE") is None
    assert path.near("/H/ME/.STORE", fold=True) == "/h/me/.store"


# --- the links a glob goes through ------------------------------------------------------

@pytest.fixture
def tree(tmp_path, monkeypatch) -> Path:
    """`store/kept/x`, `links/to-store` a link to `store`, and `links/plain/kept`; the walk
    has time enough on a loaded machine."""
    monkeypatch.setattr(paths, "WALK_S", 60)
    top = Path(os.path.realpath(tmp_path))
    (top / "store/kept").mkdir(parents=True)
    (top / "store/kept/x").write_text("", encoding="utf-8")
    (top / "links/plain/kept").mkdir(parents=True)
    try:
        (top / "links/to-store").symlink_to(top / "store", target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"this account can't make a symbolic link here: {exc}")
    return top


def linked(tree, pattern, **kw) -> list[tuple[str, str | None]]:
    got = glob_links(shell_paths(f"cat {tree.as_posix()}/{pattern}", cwd=str(tree)).resolved,
                     **kw)
    assert not got.truncated
    return [(path.path, path.pattern) for path in got.resolved]


def test_a_glob_through_a_link_gives_where_it_leads(tree):
    kept = tree / "store" / "kept"
    assert linked(tree, "links/*/kept/x") == [(str(kept / "x"), None)]
    assert linked(tree, "links/to*") == [(str(tree / "store"), None)]
    assert linked(tree, "links/to*/k*") == [(str(tree / "store"),
                                             str(tree / "store" / "k*"))]
    assert linked(tree, "links/to-store/k*/x") == [
        (str(tree / "store"), str(tree / "store" / "k*" / "x")), (str(kept / "x"), None)]
    # What the disk doesn't hold under the link is still named.
    assert linked(tree, "links/*/gone/y") == [(str(tree / "store" / "gone" / "y"), None)]


def test_a_glob_that_meets_no_link_gives_nothing(tree):
    assert linked(tree, "store/k*/x") == []
    assert linked(tree, "nowhere/*/x") == []


def test_nothing_under_an_untouched_path_is_opened(tree, monkeypatch):
    touched = []
    for name in ("scandir", "readlink"):
        real = getattr(os, name)
        monkeypatch.setattr(paths.os, name,
                            lambda at, real=real: (touched.append(str(at)), real(at))[1])
    (tree / "store/again").symlink_to(tree / "store/kept", target_is_directory=True)
    kept = str(tree / "store" / "kept")
    for pattern in ("links/*/kept/*", "store/*/x", "store/kept/*", "store/ag*/*",
                    "links/to*/again/x"):
        assert kept not in [path for path, _ in linked(tree, pattern, untouched=[kept])]
    assert touched
    assert not [at for at in touched if at == kept or at.startswith(kept + os.sep)], touched


def test_the_walk_stops_at_its_limits(tree, monkeypatch):
    got = shell_paths(f"cat {tree.as_posix()}/*/*/*", cwd=str(tree)).resolved
    monkeypatch.setattr(paths, "WALK_DIRS", 1)
    assert glob_links(got).truncated
    monkeypatch.setattr(paths, "WALK_DIRS", 64)
    monkeypatch.setattr(paths, "WALK_ENTRIES", 1)
    assert glob_links(got).truncated
    monkeypatch.setattr(paths, "WALK_ENTRIES", 4096)
    monkeypatch.setattr(paths, "WALK_S", -1)
    assert glob_links(got).truncated


def test_a_link_to_itself_ends(tree):
    shutil.rmtree(tree / "links" / "plain")
    (tree / "links" / "loop").symlink_to(tree / "links" / "loop")
    assert linked(tree, "links/l*/*/x") == []


# --- the limits -------------------------------------------------------------------------

def test_a_text_past_the_limit_is_read_as_written_only():
    text = "d=/a; cat $d/b /c" + " " * paths.RESOLVE_CHARS
    got = read(text)
    assert [path.path for path in got.written] == ["/w/d=/a", "/a", "/w/$d/b", "/c"]
    assert (got.resolved, got.truncated) == ((), True)


def test_resolving_stops_at_its_steps_and_the_written_paths_go_on(monkeypatch):
    monkeypatch.setattr(paths, "RESOLVE_STEPS", 10)
    got = read("cat a* b* c* d* e* f* g* h* i* j* /last")
    assert got.truncated and len(got.resolved) < 10
    assert got.written[-1].path == "/last"


def test_a_doubling_value_and_too_many_values_stop_the_resolving():
    assert read("a=xx; " + "a=$a$a; " * 40 + "cat $a/x").truncated
    many = " ".join(f"/v{i}" for i in range(paths.MAX_VALUES + 1))
    got = read(f"for d in {many}; do cat $d/x; done")
    assert got.truncated
    assert len([p for p in got.resolved if p.via]) == paths.MAX_VALUES


def test_a_chain_that_sets_nothing_takes_no_steps_for_the_values_it_could_copy():
    sets = "; ".join(f"v{i}=/v/{i}" for i in range(200))
    got = read(sets + "; " + "true && " * 200 + "cat $v7/x")
    assert not got.truncated and got.resolved[-1].path == "/v/7/x"


def _bounded(text, *, repeats):
    """The reading stopped by the characters it handled, with `/kept/a` still written."""
    got = read(text + "cat /kept/a")
    assert got.truncated, got.charged
    assert 0 < got.charged <= paths.RESOLVE_STEPS
    assert len(got.resolved) < repeats
    assert any(path.path == "/kept/a" for path in got.written)
    return got


def test_a_long_value_used_often_stops_by_the_characters_it_handles():
    value = "a/" * 1000
    got = _bounded(f"d={value}; " + "$d " * 2000, repeats=2000)
    assert got.charged < len(value) * 2000


def test_a_relative_cd_repeated_stops_by_the_characters_it_handles():
    _bounded("cd a; " * 2730, repeats=2730)


def test_one_long_cd_then_many_relative_words_stops_by_the_characters():
    _bounded("cd " + "b/" * 1500 + "; " + "x " * 4000, repeats=4000)


@pytest.mark.parametrize("text", [
    "$(" * 3000, "(" * 20000, "cat /" + "[" * 4000, "cat " + "/*" * 2000,
    "cat " + "${" * 2000, "a=$b" * 4000, "cd a && " * 4000, "X=(", "for", "for d in",
    "cd", "cd -", "popd", "=", "$", "${", "~", "\0/\x01", "case x in", "export",
])
def test_odd_text_is_read_without_raising(text):
    assert isinstance(read(text), ShellPaths)


def test_a_script_is_read_three_deep_and_then_its_words_are_words():
    deep = "cat /x"
    for _ in range(paths.SCRIPT_DEPTH):
        deep = turns_quote(deep)
    assert written(deep) == ["/x"]
    assert written(turns_quote(deep)) != ["/x"]


def turns_quote(script: str) -> str:
    import shlex

    return shlex.join(["bash", "-c", script])
