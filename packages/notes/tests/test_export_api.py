"""notes' interface 2: the exports as other modules read and run them, and the code repo
each own export serves."""

from __future__ import annotations

import pytest

from moxi_notes import api, export_state, module

from export_kit import marker, origin_and_clone, set_row, world
from gate_kit import sh
from notes_kit import add_project, git_env, home, no_projects, repo


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


@pytest.fixture
def plain(monkeypatch):
    no_projects(monkeypatch)


def checkout(origin: str):
    """A code checkout below home whose `origin` is `origin`, and its notes folder
    relative to the notes root."""
    root = repo(home() / "code" / "api")
    sh(root, "remote", "add", "origin", origin)
    rel_dir = api.notes_dir(root).dir.relative_to(api.root()).as_posix()
    return root, rel_dir


def test_notes_offers_interfaces_1_and_2():
    assert module.INTERFACES == frozenset({1, 2})
    for name in ("exports", "export_for", "export", "catalogue", "MARKER", "FORMAT",
                 "Export", "Exported"):
        assert hasattr(api, name), name
    assert (api.MARKER, api.FORMAT) == ("moxi-notes-export.json", 1)


def test_exports_reads_every_row_and_a_bad_one_carries_its_problem(tmp_path, plain):
    import shutil

    _, _, clone = world(tmp_path)
    _, gone = origin_and_clone(tmp_path, "gone")
    set_row("gone", folder="work/gone", clone=str(gone))
    shutil.rmtree(gone)
    got = {e.name: e for e in api.exports()}
    assert got["api"].folder == "work/api" and got["api"].problem is None
    assert got["api"].made is None and got["api"].listed is True
    assert got["gone"].problem and "not a folder" in got["gone"].problem


def test_export_for_finds_the_row_of_a_checkouts_notes(tmp_path, plain):
    root, rel_dir = checkout("https://github.com/someone/api.git")
    world(tmp_path, {f"{rel_dir}/plan.md": "plan\n"})
    set_row("api", folder=rel_dir, clone=str(tmp_path / "exports" / "api"))
    assert api.export_for(root).name == "api"
    assert api.export_for(tmp_path) is None


def test_export_runs_the_own_row_first_once_and_records_its_project(tmp_path, plain):
    root, rel_dir = checkout("https://github.com/someone/api.git")
    world(tmp_path, {f"{rel_dir}/plan.md": "plan\n", "work/web/w.md": "w\n"})
    set_row("api", folder=rel_dir, clone=str(tmp_path / "exports" / "api"))
    _, web = origin_and_clone(tmp_path, "web")
    set_row("web", folder="work/web", clone=str(web))
    got = api.export(["web", "api", "nope"], own_root=root)
    assert [(e.name, e.own, e.state) for e in got] == [
        ("api", True, "done"), ("web", False, "done"), ("nope", False, "refused")]
    assert export_state.read("api")["project"] == "someone/api"
    assert export_state.read("web")["project"] is None
    by_name = {c["name"]: c for c in marker(web)["catalogue"]}
    assert by_name["api"]["project"] == "someone/api"
    assert api.catalogue() == marker(web)["catalogue"]


def test_a_github_export_gives_its_repo_after_a_push(tmp_path, plain):
    _, _, clone = world(tmp_path)
    set_row("api", folder="work/api", clone=str(clone), listed=False)
    first = api.export(["api"])[0]
    assert (first.state, first.repo, first.url) == ("done", None, None)
    sh(clone, "remote", "set-url", "origin", "https://github.com/someone/api-notes.git")
    again = api.export(["api"], inline=True)[0]
    assert (again.state, again.repo) == ("clean", "someone/api-notes")


def test_a_projects_keys_row_records_the_projects_code_repo(tmp_path):
    root = repo(home() / "code" / "api")
    sh(root, "remote", "add", "origin", "git@github.com:someone/api.git")
    add_project("api", root)
    _, _, clone = world(tmp_path, {"code/api/plan.md": "plan\n"})
    set_row("api", clone=str(clone))
    got = api.export(["api"])[0]
    assert got.state == "done", got.line
    assert export_state.read("api")["project"] == "someone/api"
