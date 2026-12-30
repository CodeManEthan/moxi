"""The export writer, steps 1 to 5: what a row's clone holds after `export.write`."""

from __future__ import annotations

import os
import sys

import pytest

from moxi_notes import export, export_state, exports, settings

from export_kit import (commit_notes, commit_tree_files, exported, marker,
                        origin_and_clone, row, set_row, world)
from gate_kit import private_names, sh, token, write
from notes_kit import configure, git, git_env, no_projects


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)
    no_projects(monkeypatch)


def test_the_dir_is_written_under_notes_with_the_marker_last(tmp_path):
    root, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                      "work/api/d/two.md": "two\n",
                                      "work/web/other.md": "web\n"})
    done = export.write(row("api"))
    assert done.state == "written", done.reason
    assert exported(clone) == {"notes/plan.md", "notes/d/two.md", "moxi-notes-export.json"}
    m = marker(clone)
    assert (m["format"], m["name"], m["files"], m["left_out"]) == (1, "api", 2, 0)
    assert m["source"] == sh(root, "rev-parse", "HEAD").stdout.strip()
    assert m["include_binaries"] is False
    assert "work" not in (clone / "moxi-notes-export.json").read_text()


def test_a_plant_committed_around_the_gates_is_left_out_with_its_rule(tmp_path):
    _, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                   "work/api/keys.md": "key = " + token() + "\n"})
    done = export.write(row("api"))
    assert ("keys.md", "credentials/github-pat") in done.left_out
    assert "notes/keys.md" not in exported(clone)
    assert token() not in " ".join(done.lines + [done.reason])


def test_links_submodules_excludes_and_big_files_are_left_out_and_counted(tmp_path):
    root, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                      "work/api/designs/x/versions/v1.md": "old\n",
                                      "work/api/big.md": "x" * (2 * 1024 * 1024)})
    configure(max_mib=1)
    if sys.platform != "win32":
        os.symlink("plan.md", root / "work" / "api" / "link.md")
    sub = tmp_path / "subrepo"
    git("init", "-q", str(sub))
    write(sub, "a.md", "a\n")
    sh(sub, "add", "a.md")
    sh(sub, "commit", "-q", "-m", "a")
    head = sh(sub, "rev-parse", "HEAD").stdout.strip()
    sh(root, "add", "-A")
    sh(root, "update-index", "--add", "--cacheinfo", f"160000,{head},work/api/sub")
    sh(root, "commit", "-q", "--no-verify", "-m", "links")
    set_row("api", folder="work/api", clone=str(clone), exclude=["designs/*/versions/**"])
    done = export.write(row("api"))
    rules = dict(done.left_out)
    assert rules["designs/x/versions/v1.md"] == export.EXCLUDED
    assert rules["sub"] == export.SUBMODULE
    assert rules["big.md"] == "notes/too-large"
    if sys.platform != "win32":
        assert rules["link.md"] == export.SYMLINK
    assert exported(clone) == {"notes/plan.md", "moxi-notes-export.json"}
    assert marker(clone)["left_out"] == len(done.left_out)


def test_a_file_over_the_rows_limit_is_left_out_with_its_own_rule_and_counted(tmp_path):
    mib = 1024 * 1024
    _, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                   "work/api/at.md": "x" * mib,
                                   "work/api/over.md": "x" * (mib + 1),
                                   "work/api/huge.md": "x" * (3 * mib)})
    configure(max_mib=2)
    done = export.write(row("api"))
    assert done.left_out == [("huge.md", "notes/too-large")]
    set_row("api", folder="work/api", clone=str(clone), max_file_mib=1)
    done = export.write(row("api"))
    assert done.left_out == [("huge.md", "notes/too-large"), ("over.md", export.OVER_LIMIT)]
    assert export.OVER_LIMIT == "notes/over-limit"
    assert exported(clone) == {"notes/plan.md", "notes/at.md", "moxi-notes-export.json"}
    assert (marker(clone)["files"], marker(clone)["left_out"]) == (2, 2)


def test_the_module_key_limits_every_row_that_does_not_say(tmp_path):
    mib = 1024 * 1024
    _, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                   "work/api/over.md": "x" * (mib + 1)})
    configure(export__max_file_mib=1)
    done = export.write(row("api"))
    assert done.left_out == [("over.md", export.OVER_LIMIT)]
    assert "notes/over.md" not in exported(clone)
    set_row("api", folder="work/api", clone=str(clone), max_file_mib=0)
    done = export.write(row("api"))
    assert done.left_out == [] and "notes/over.md" in exported(clone)
    assert marker(clone)["left_out"] == 0


def test_binaries_stay_out_unless_the_row_takes_them(tmp_path):
    root, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n"})
    (root / "work" / "api" / "shot.png").write_bytes(b"\x89PNG\0\0data")
    commit_notes(root)
    done = export.write(row("api"))
    assert ("shot.png", export.BINARY) in done.left_out
    set_row("api", folder="work/api", clone=str(clone), include_binaries=True)
    done = export.write(row("api"))
    assert done.left_out == [] and "notes/shot.png" in exported(clone)
    assert (clone / "notes" / "shot.png").read_bytes() == b"\x89PNG\0\0data"
    set_row("api", folder="work/api", clone=str(clone))
    done = export.write(row("api"))
    assert ("shot.png", export.BINARY) in done.left_out
    assert done.to_judge == 0
    assert "notes/shot.png" not in exported(clone)


def test_another_rows_dir_inside_is_left_out_uncounted(tmp_path):
    root, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                      "work/api/sub/inner.md": "inner\n"})
    _, inner_clone = origin_and_clone(tmp_path, "inner")
    set_row("inner", folder="work/api/sub", clone=str(inner_clone))
    done = export.write(row("api"))
    assert exported(clone) == {"notes/plan.md", "moxi-notes-export.json"}
    assert done.left_out == []
    inner = export.write(row("inner"))
    assert inner.state == "written"
    assert exported(inner_clone) == {"notes/inner.md", "moxi-notes-export.json"}


def test_names_this_system_cant_hold_are_left_out(tmp_path):
    root, _, clone = world(tmp_path, {"work/api/plan.md": "p\n"})
    commit_tree_files(root, {"work/api/con.md": "c\n", "work/api/Plan.md": "P\n",
                             "work/api/D/a.md": "a\n", "work/api/d/b.md": "b\n"})
    done = export.write(row("api"), windows=True, fold_case=True)
    rules = dict(done.left_out)
    assert rules == {"con.md": export.UNWRITABLE, "plan.md": export.UNWRITABLE,
                     "d/b.md": export.UNWRITABLE}
    assert exported(clone) == {"notes/Plan.md", "notes/D/a.md", "moxi-notes-export.json"}


@pytest.mark.parametrize("path, refused", [("con.md", True), ("a/LPT1", True),
                                           ("x:y.md", True), ("dot.", True),
                                           ("fine.md", False), ("console.md", False)])
def test_windows_names(path, refused):
    assert export.windows_refuses(path) is refused


def test_an_unchanged_dir_writes_nothing_and_judges_nothing(tmp_path):
    _, _, clone = world(tmp_path)
    assert export.write(row("api")).changed is True
    sh(clone, "add", "-A")
    sh(clone, "commit", "-q", "-m", "first")
    again = export.write(row("api"))
    assert (again.changed, again.to_judge) == (False, 0)


def test_a_changed_note_is_the_one_file_judged_again(tmp_path):
    root, _, clone = world(tmp_path, {"work/api/a.md": "a\n", "work/api/b.md": "b\n"})
    export.write(row("api"))
    write(root, "work/api/a.md", "a2\n")
    commit_notes(root)
    again = export.write(row("api"))
    assert again.to_judge == 1
    assert (clone / "notes" / "a.md").read_text() == "a2\n"


def test_a_nested_row_with_a_problem_is_still_left_out(tmp_path):
    _, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                   "work/api/sub/inner.md": "inner\n"})
    _, inner_clone = origin_and_clone(tmp_path, "inner")
    set_row("inner", folder="work/api/sub", clone=str(inner_clone))
    (inner_clone / ".git").rename(inner_clone / "moved")
    assert row("inner").problem
    done = export.write(row("api"))
    assert done.state == "written", done.reason
    assert exported(clone) == {"notes/plan.md", "moxi-notes-export.json"}


def test_a_nested_row_of_the_wrong_shape_is_still_left_out(tmp_path):
    _, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n",
                                   "work/api/sub/inner.md": "inner\n"})
    with exports.path().open("a", encoding="utf-8") as fh:
        fh.write('\n[inner]\nfolder = "work/api/sub"\nclone = "x"\ncolour = "red"\n')
    assert "not a row key" in row("inner").problem
    done = export.write(row("api"))
    assert done.state == "written", done.reason
    assert exported(clone) == {"notes/plan.md", "moxi-notes-export.json"}


def test_a_projects_that_wont_load_refuses_the_pass(tmp_path, monkeypatch):
    import types

    import moxi.modules

    _, _, clone = world(tmp_path, {"work/api/plan.md": "plan\n"})
    real, real_available = moxi.modules.load, moxi.modules.available
    monkeypatch.setattr(moxi.modules, "available",
                        lambda name: name == "projects" or real_available(name))
    monkeypatch.setattr(moxi.modules, "load", lambda name, **kw: (
        types.SimpleNamespace(ok=False, reason="it broke", api=None)
        if name == "projects" else real(name, **kw)))
    done = export.write(row("api"))
    assert done.state == "refused"
    assert "projects can't be loaded" in done.reason and "it broke" in done.reason
    assert exported(clone) == set()


def test_name_lists_the_scan_reads_alike_give_one_fingerprint(tmp_path):
    from moxi_notes.setup import where

    root, _, _ = world(tmp_path)
    places = settings.read()
    common_dir = where(root).common_dir

    def fp():
        return export.fingerprint(root, common_dir, places.settings)

    private_names("alpha", "quillon")
    first = fp()
    private_names("quillon", "alpha", "quillon ")
    assert fp() == first
    private_names("alpha", "quillfeather")
    assert fp() != first


def test_a_new_private_name_judges_every_file_and_names_the_history(tmp_path):
    root, _, clone = world(tmp_path, {"work/api/a.md": "a\n",
                                      "work/api/b.md": "met Quillon\n"})
    export.write(row("api"))
    sh(clone, "add", "-A")
    sh(clone, "commit", "-q", "-m", "first")
    private_names("quillon")
    again = export.write(row("api"))
    assert again.to_judge == 2
    assert ("b.md", "private-names/private-name") in again.left_out
    assert again.history == ["b.md"]
    assert "notes/b.md" not in exported(clone)


def test_a_deleted_note_is_not_history(tmp_path):
    root, _, clone = world(tmp_path, {"work/api/a.md": "a\n", "work/api/b.md": "b\n"})
    export.write(row("api"))
    sh(clone, "add", "-A")
    sh(clone, "commit", "-q", "-m", "first")
    (root / "work" / "api" / "b.md").unlink()
    commit_notes(root)
    assert export.write(row("api")).history == []


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="a file mode that hides a file from its owner")
def test_an_input_that_cant_be_read_judges_every_file(tmp_path):
    root, _, _ = world(tmp_path, {"work/api/a.md": "a\n", "work/api/b.md": "b\n"})
    export.write(row("api"))
    allow = root / ".secrets-allow"
    allow.write_text("", encoding="utf-8")
    allow.chmod(0)
    try:
        again = export.write(row("api"))
    finally:
        allow.chmod(0o644)
    assert again.to_judge == 2
    assert any("fingerprint can't be read" in line for line in again.lines)
    assert export_state.read("api")["fingerprint"] is None


def test_a_set_that_cant_run_refuses_the_pass(tmp_path):
    from gate_kit import break_private_names

    _, _, clone = world(tmp_path)
    break_private_names()
    done = export.write(row("api"))
    assert done.state == "refused" and "can't run" in done.reason
    assert exported(clone) == set()


def test_a_clone_off_origins_default_branch_is_refused(tmp_path):
    root, origin, clone = world(tmp_path)
    export.write(row("api"))
    sh(clone, "add", "-A")
    sh(clone, "commit", "-q", "-m", "first")
    sh(clone, "push", "-q", "origin", "HEAD")
    sh(clone, "remote", "set-head", "origin", "--auto")
    sh(clone, "checkout", "-q", "-b", "cloud/topic")
    done = export.write(row("api"))
    assert done.state == "refused" and "not origin's default branch" in done.reason


def test_a_dir_not_in_the_last_snapshot_is_refused(tmp_path):
    _, _, clone = world(tmp_path)
    set_row("api", folder="work/none", clone=str(clone))
    done = export.write(row("api"))
    assert done.state == "refused" and "not in the notes repo's last snapshot" in done.reason


def test_inline_gives_last_pushed_over_the_limit(tmp_path):
    world(tmp_path, {"work/api/a.md": "a\n", "work/api/b.md": "b\n"})
    configure(export__inline_files=1)
    done = export.write(row("api"), inline=True)
    assert done.state == "last-pushed" and "moxi notes export api" in done.reason
    assert export.write(row("api")).state == "written"
    assert export.write(row("api"), inline=True).state == "written"


def test_the_catalogue_lists_rows_and_leaves_out_one_with_a_finding(tmp_path):
    _, _, clone = world(tmp_path)
    _, quill = origin_and_clone(tmp_path, "quillon")
    set_row("quillon", folder="work/q", clone=str(quill))
    _, hidden = origin_and_clone(tmp_path, "hidden")
    set_row("hidden", folder="work/h", clone=str(hidden), listed=False)
    sh(clone, "remote", "set-url", "origin", "https://github.com/someone/api-notes.git")
    private_names("quillon")
    done = export.write(row("api"))
    assert done.state == "written", done.reason
    names = [c["name"] for c in marker(clone)["catalogue"]]
    assert names == ["api"]
    assert marker(clone)["catalogue"][0]["repo"] == "someone/api-notes"
    assert any("row quillon left out: its name holds" in line for line in done.lines)
    assert export_state.catalogue() == marker(clone)["catalogue"]


def test_a_finding_in_the_markers_name_refuses_the_pass(tmp_path):
    _, _, clone = world(tmp_path)
    private_names("api")
    done = export.write(row("api"))
    assert done.state == "refused" and "marker's name" in done.reason


@pytest.mark.parametrize("url, repo", [
    ("https://github.com/o/n.git", "o/n"), ("git@github.com:o/n.git", "o/n"),
    ("https://user" + ":" + "tok@github.com/o/n", "o/n"), ("ssh://git@github.com/o/n.git", "o/n"),
    ("https://git.example.org/o/n.git", None), (None, None)])
def test_github_repo(url, repo):
    assert export.github_repo(url) == repo


def test_an_own_server_url_has_its_credentials_taken_out():
    r = type("R", (), {"url": ""})()
    signed_in = "https://me" + ":" + "tok@git.example.org/n.git"
    assert export.session_url(r, signed_in) == \
        "https://git.example.org/n.git"
    assert export.session_url(r, "git@github.com:o/n.git") is None
    assert export.session_url(r, "ssh://git.example.org/n.git") is None
