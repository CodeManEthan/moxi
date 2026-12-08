"""`moxi notes export` and `moxi notes export list`."""

from __future__ import annotations

import json

import pytest

from moxi_dev.testing import assert_no_raw_times, time_settings
from moxi_notes import export, export_state

from export_kit import origin_and_clone, set_row, world
from gate_kit import sh, token
from notes_kit import git_env, moxi_cmd, no_projects


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)
    no_projects(monkeypatch)


def test_export_by_name_prints_its_line_and_left_out_files(tmp_path):
    world(tmp_path, {"work/api/plan.md": "plan\n", "work/api/keys.md": token() + "\n"})
    code, out, err = moxi_cmd("notes", "export", "api")
    assert code == 0, err
    assert out.splitlines() == ["exported api: 1 files, 1 left out, pushed",
                                "  left out: keys.md (credentials/github-pat)"]


def test_no_name_exports_the_row_of_the_working_directorys_notes(tmp_path, monkeypatch):
    from moxi_notes import api

    world(tmp_path)
    project = tmp_path / "home" / "work" / "api"
    project.mkdir(parents=True)
    monkeypatch.setattr(api, "_env_override", lambda: str(api.root() / "work" / "api"))
    monkeypatch.chdir(project)
    code, out, err = moxi_cmd("notes", "export")
    assert code == 0, err
    assert out.startswith("exported api:")


def test_no_name_and_no_row_here_is_refused(tmp_path, monkeypatch):
    world(tmp_path)
    monkeypatch.chdir(tmp_path)
    code, _, err = moxi_cmd("notes", "export")
    assert code == 3
    assert "no export row's folder is the notes directory" in err


def test_an_unknown_name_is_refused_and_the_rest_still_export(tmp_path):
    world(tmp_path)
    code, out, err = moxi_cmd("notes", "export", "nope", "api", "--no-push", "--json")
    assert code == 3
    got = json.loads(out)
    assert [(r["name"], r["state"]) for r in got] == [("nope", "refused"), ("api", "done")]
    assert got[1]["line"].endswith("committed, not pushed")
    assert set(got[1]) == {"name", "state", "repo", "url", "files", "left_out", "history",
                           "commit", "line"}


def test_all_exports_every_row(tmp_path):
    world(tmp_path, {"work/api/a.md": "a\n", "work/web/b.md": "b\n"})
    _, web = origin_and_clone(tmp_path, "web")
    set_row("web", folder="work/web", clone=str(web))
    code, out, err = moxi_cmd("notes", "export", "--all")
    assert code == 0, err
    assert [line.split(":")[0] for line in out.splitlines()] == ["exported api",
                                                                  "exported web"]


def test_list_shows_each_row(tmp_path):
    _, _, clone = world(tmp_path)
    export.run(export.exports.find("api"))
    sh(clone, "remote", "set-url", "origin", "https://user" + ":" + "pw@git.example.org/n.git")
    _, hidden = origin_and_clone(tmp_path, "hidden")
    set_row("hidden", folder="work/h", clone=str(hidden), listed=False)
    code, out, err = moxi_cmd("notes", "export", "list")
    assert code == 0, err
    api_line, hidden_line = out.splitlines()
    assert api_line.startswith(f"api  work/api  {clone}  git.example.org  exported ")
    assert api_line.endswith("  listed")
    assert hidden_line.endswith("never exported  unlisted")
    code, out, _ = moxi_cmd("notes", "export", "list", "--json")
    rows = json.loads(out)
    assert rows[0]["remote"] == "https://git.example.org/n.git"
    assert rows[0]["url"] == "https://git.example.org/n.git"
    assert "pw" not in out


#: 2026-11-08 19:12:30 UTC: the next day, 00:42, in Asia/Kolkata.
MADE = "2026-11-08T19:12:30Z"


@pytest.mark.parametrize("clock, at", [("12-hour", "2026-11-09 12:42 AM"),
                                       ("24-hour", "2026-11-09 00:42")])
def test_list_shows_when_a_row_was_exported_in_the_setting(tmp_path, clock, at):
    time_settings("Asia/Kolkata", clock)
    _, _, clone = world(tmp_path)
    export_state.update("api", made=MADE)
    code, out, err = moxi_cmd("notes", "export", "list")
    assert code == 0, err
    assert f"  exported {at}  " in out
    assert_no_raw_times(out.replace(str(clone), ""), clock)
    code, out, _ = moxi_cmd("notes", "export", "list", "--json")
    assert code == 0 and json.loads(out)[0]["made"] == MADE


def test_list_takes_no_names(tmp_path):
    world(tmp_path)
    code, _, err = moxi_cmd("notes", "export", "list", "api")
    assert code == 2 and "export list takes only --json" in err


@pytest.mark.parametrize("remote, label", [
    ("https://github.com/o/n.git", "o/n"), ("https://git.example.org/x/n.git",
                                            "git.example.org"),
    ("git@git.example.org:x/n.git", "git.example.org"), ("/srv/git/n.git", "/srv/git/n.git"),
    (None, "no origin")])
def test_remote_label(remote, label):
    assert export.remote_label(remote) == label
