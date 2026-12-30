"""directories' contribution to projects (`moxi.projects`, interface 4): `prepare`
defaulting each enabled directory kind's relative path at add, rule 1 following both a
code move and a root move, doctor naming a folder outside the root, and `refuse_remove`
guarding a directory kind's folder that holds files."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from moxi_directories import doctor, lookup, projects_link

from dirs_kit import add_project, git_env, home, moxi_cmd, no_subprocess, repo, set_row


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


def _show_project(key: str) -> dict:
    code, out, err = moxi_cmd("projects", "show", key, "--json")
    assert code == 0, out + err
    return json.loads(out)


def _doctor_rows() -> dict:
    return {row.name: row for row in doctor.rows()}


# --- prepare: defaults at add, code moves and root moves ---------------------------------

def test_add_fills_each_enabled_kinds_relative_dir_and_skips_disabled():
    set_row("datasets.root", "~/datasets")
    set_row("scratch.root", "~/scratch")
    set_row("scratch.enabled", "false")
    alpha = home() / "code" / "alpha"
    alpha.mkdir(parents=True)
    with no_subprocess():
        add_project("alpha", alpha)
    stored = _show_project("alpha")
    expected = os.path.normpath("code/alpha")
    assert stored["dirs"] == {"datasets": expected, "media": expected}


def test_moving_the_project_root_keeps_its_dir_and_moving_the_kinds_root_follows():
    alpha = home() / "code" / "alpha"
    moved = home() / "work" / "alpha"
    alpha.mkdir(parents=True)
    moved.mkdir(parents=True)
    add_project("alpha", alpha)
    code, out, err = moxi_cmd("projects", "set", "alpha", "--root", str(moved))
    assert code == 0, out + err
    found = lookup.kind_dir("media", moved)
    assert (found.dir, found.rule) == (home() / "media" / "code" / "alpha", "project")
    set_row("media.root", "~/big-media")
    found = lookup.kind_dir("media", moved)
    assert (found.dir, found.rule) == (home() / "big-media" / "code" / "alpha", "project")


def test_an_explicit_dir_flag_overrides_prepare_and_doctor_names_one_outside_the_root():
    set_row("datasets.root", "~/datasets")
    set_row("media.backed_up_elsewhere", "true")
    alpha = home() / "code" / "alpha"
    elsewhere = home() / "big" / "alpha"
    alpha.mkdir(parents=True)
    add_project("alpha", alpha, "--dir", f"media={elsewhere}")
    stored = _show_project("alpha")
    assert stored["dirs"] == {
        "media": str(elsewhere),
        "datasets": os.path.normpath("code/alpha")}
    found = lookup.kind_dir("media", alpha)
    assert (found.dir, found.rule) == (elsewhere, "project")
    row = _doctor_rows()["media: outside root"]
    assert row.state == "warn"
    assert f"project alpha's folder {elsewhere}" in row.detail
    assert "moxi projects set KEY --no-dir media" in row.fix
    code, out, err = moxi_cmd("directories", "show", "media", "--json")
    assert code == 0, out + err
    assert json.loads(out)["outside_root"] == [{"project": "alpha", "path": str(elsewhere)}]
    code, out, err = moxi_cmd("projects", "set", "alpha", "--no-dir", "media")
    assert code == 0, out + err
    assert _doctor_rows()["media: outside root"].state == "ok"


def test_prepare_leaves_out_excluded_inside_home_and_outside_home_roots(tmp_path):
    set_row("media.exclude", '["~/personal"]')
    for key, target in (("personal", home() / "personal" / "diary"),
                        ("inside", home() / "media" / "shots"),
                        ("at-home", home()),
                        ("outside", tmp_path / "elsewhere")):
        target.mkdir(parents=True, exist_ok=True)
        add_project(key, target)
        assert _show_project(key)["dirs"] == {}


def test_prepare_without_a_root_returns_none():
    assert projects_link.prepare({"key": "t", "kind": "topic"}) is None


# --- refuse_remove -----------------------------------------------------------------------

def test_remove_succeeds_when_removing_does_not_move_the_dir():
    alpha = home() / "code" / "alpha"
    alpha.mkdir(parents=True)
    add_project("alpha", alpha)
    target = home() / "media" / "code" / "alpha"
    target.mkdir(parents=True)
    (target / "shot.png").write_bytes(b"img")
    with no_subprocess():
        code, out, err = moxi_cmd("projects", "remove", "alpha")
    assert code == 0, out + err


def test_remove_refuses_when_a_moved_projects_dir_holds_files_and_clears_with_no_dir():
    alpha = home() / "code" / "alpha"
    moved = home() / "work" / "alpha"
    alpha.mkdir(parents=True)
    moved.mkdir(parents=True)
    add_project("alpha", alpha)
    code, out, err = moxi_cmd("projects", "set", "alpha", "--root", str(moved))
    assert code == 0, out + err
    target = home() / "media" / "code" / "alpha"
    target.mkdir(parents=True)
    # Empty directory doesn't block, a file does.
    (target / "clip.mp4").write_bytes(b"video")
    with no_subprocess():
        code, out, err = moxi_cmd("projects", "remove", "alpha")
    assert code == 3, out + err
    assert "directories:" in err
    assert str(target) in err
    assert "1 file" in err
    assert str(home() / "media" / "work" / "alpha") in err
    assert "moxi projects set alpha --no-dir media" in err
    code, out, err = moxi_cmd("projects", "set", "alpha", "--no-dir", "media")
    assert code == 0, out + err
    code, out, err = moxi_cmd("projects", "remove", "alpha")
    assert code == 0, out + err


def test_remove_refuses_an_explicit_dir_outside_the_root_holding_files():
    alpha = home() / "code" / "alpha"
    elsewhere = home() / "big" / "alpha"
    alpha.mkdir(parents=True)
    elsewhere.mkdir(parents=True)
    (elsewhere / "a.png").write_bytes(b"a")
    (elsewhere / "b.png").write_bytes(b"b")
    add_project("alpha", alpha, "--dir", f"media={elsewhere}")
    code, out, err = moxi_cmd("projects", "remove", "alpha")
    assert code == 3, out + err
    assert "2 files" in err
    assert "moxi projects set alpha --no-dir media" in err
    code, out, err = moxi_cmd("projects", "set", "alpha", "--no-dir", "media")
    assert code == 0, out + err
    code, out, err = moxi_cmd("projects", "remove", "alpha")
    assert code == 0, out + err


def test_remove_refuses_a_row_without_a_dirs_entry_when_the_anchor_moves():
    mono = repo(home() / "code" / "mono")
    sub = mono / "sub"
    sub.mkdir(parents=True)
    add_project("sub", sub)
    code, out, err = moxi_cmd("projects", "set", "sub", "--no-dir", "media")
    assert code == 0, out + err
    target = home() / "media" / "code" / "mono" / "sub"
    target.mkdir(parents=True)
    (target / "shot.png").write_bytes(b"img")
    code, out, err = moxi_cmd("projects", "remove", "sub")
    assert code == 3, out + err
    assert str(target) in err
    assert str(home() / "media" / "code" / "mono") in err
    assert "move them first" in err
    assert "--no-dir" not in err


def test_remove_refusal_names_every_held_dir_kind_and_skips_disabled():
    set_row("datasets.root", "~/datasets")
    set_row("offkind.root", "~/offkind")
    alpha = home() / "code" / "alpha"
    moved = home() / "work" / "alpha"
    alpha.mkdir(parents=True)
    moved.mkdir(parents=True)
    add_project("alpha", alpha)
    code, out, err = moxi_cmd("projects", "set", "alpha", "--root", str(moved))
    assert code == 0, out + err
    for name in ("media", "datasets", "offkind"):
        target = home() / name / "code" / "alpha"
        target.mkdir(parents=True)
        (target / "item.bin").write_bytes(b"x")
    set_row("offkind.enabled", "false")
    code, out, err = moxi_cmd("projects", "remove", "alpha")
    assert code == 3, out + err
    assert "media" in err and "datasets" in err and "offkind" not in err
