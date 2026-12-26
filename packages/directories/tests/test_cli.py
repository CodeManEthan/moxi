"""The commands and the API: list, show (folders outside the root included) and backup,
their exit codes and --json, and the API's three calls."""

from __future__ import annotations

import json
from types import SimpleNamespace

import moxi.modules

from moxi_directories import api, backup, coverage, state
from moxi_directories.lookup import PROJECTS_UNREADABLE

from dirs_kit import home, moxi_cmd, repo, set_row, write_kinds
from test_backup import agree, held_elsewhere, recorder, with_files


def run_json(*argv: str) -> tuple[int, dict]:
    code, out, err = moxi_cmd("directories", *argv, "--json")
    return code, json.loads(out) if out else {"err": err}


def stand_in_projects(monkeypatch, *rows) -> None:
    """projects as installed, holding `rows`."""
    real_available, real_load = moxi.modules.available, moxi.modules.load
    fake = SimpleNamespace(state="ok", ok=True, api=SimpleNamespace(
        list_projects=lambda: list(rows), for_path=lambda path: None,
        Unreadable=RuntimeError))
    monkeypatch.setattr(moxi.modules, "available",
                        lambda name: True if name == "projects" else real_available(name))
    monkeypatch.setattr(moxi.modules, "load", lambda name, **kw:
                        fake if name == "projects" else real_load(name, **kw))


def test_the_api_offers_kind_settings_kind_dir_and_kind_dirs():
    found = moxi.modules.load("directories", interface=1)
    assert found.ok
    assert [kind.name for kind in found.api.kind_settings()] == ["media"]
    alpha = repo(home() / "code" / "alpha")
    assert found.api.kind_dir("media", str(alpha)).dir == home() / "media" / "code" / "alpha"
    assert list(found.api.kind_dirs(str(alpha))) == ["media"]
    assert not hasattr(api, "kinds")


def test_list_names_every_kind_on_or_off_with_its_backup_and_dir_here():
    set_row("datasets.root", "~/datasets")
    set_row("datasets.enabled", "false")
    set_row("media.backup", recorder())
    alpha = repo(home() / "code" / "alpha")
    code, doc = run_json("list", "--path", str(alpha))
    assert code == 0
    assert [(k["name"], k["enabled"], k["backup"], k["rule"]) for k in doc["kinds"]] == [
        ("media", True, "command", "computed"), ("datasets", False, "none", "off")]
    assert doc["kinds"][0]["dir"] == str(home() / "media" / "code" / "alpha")
    code, out, _ = moxi_cmd("directories", "list", "--path", str(alpha))
    assert out.splitlines()[0].startswith(f"media (on): root {home() / 'media'}, "
                                          "backup command; here: ")


def test_show_gives_settings_with_sources_the_lookup_and_the_last_backup():
    set_row("media.cap_mib", "5")
    set_row("media.backup", recorder())
    with_files("a.png")
    backup.by_hand("media", on_new_root=agree)
    code, doc = run_json("show", "media", "--path", str(home()))
    assert code == 0
    assert doc["sources"]["cap_mib"] == "file"
    assert doc["sources"]["root"] == "default"
    assert doc["lookup"] == {"dir": None, "rule": "none", "warning": None, "place": []}
    assert doc["last_backup"]["taken_root"] == str(home() / "media")
    assert doc["outside_root"] == [] and doc["old_root"] is None


def test_show_names_project_dirs_outside_the_root_and_an_old_root(monkeypatch):
    set_row("media.backup", recorder())
    with_files("a.png")
    backup.by_hand("media", on_new_root=agree)
    set_row("media.root", "~/media-new")
    elsewhere = home() / "big" / "alpha"
    stand_in_projects(monkeypatch, SimpleNamespace(
        key="alpha", root=str(home() / "code" / "alpha"), dirs={"media": str(elsewhere)}),
        SimpleNamespace(key="beta", root=str(home() / "code" / "beta"),
                        dirs={"media": "code/beta"}))
    code, doc = run_json("show", "media")
    assert doc["outside_root"] == [{"project": "alpha", "path": str(elsewhere)}]
    assert doc["old_root"] == str(home() / "media")
    code, out, _ = moxi_cmd("directories", "show", "media")
    assert "outside the root (not backed up):" in out
    assert f"project alpha: {elsewhere}" in out


def test_what_a_dir_outside_the_root_misses_follows_the_kind():
    set_row("media.backup", recorder())
    set_row("media.cap_mib", "3")
    assert coverage.misses(api.kind_settings()[0]) == \
        "not backed up and not counted in the cap"
    set_row("media.backup", "[]")
    set_row("media.backed_up_elsewhere", "true")
    assert coverage.misses(api.kind_settings()[0]) == \
        f"outside the root {home() / 'media'}"


def test_projects_that_cannot_be_read_are_said_not_skipped():
    import moxi.paths

    store = moxi.paths.Layout("projects").data_dir() / "projects.db"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_bytes(b"not a database" * 100)
    assert coverage.outside_root(api.kind_settings()[0]) == ([], PROJECTS_UNREADABLE)


def test_backup_runs_each_kind_with_a_command_and_exits_on_its_result(monkeypatch):
    code, out, _ = moxi_cmd("directories", "backup")
    assert (code, out.strip()) == (0, "no directory kind has a backup command it runs")
    set_row("media.backup", recorder())
    with_files("a.png")
    code, doc = run_json("backup", "media", "--new-root")
    assert code == 0
    assert doc["results"][0]["state"] == "taken"
    code, doc = run_json("backup")
    assert code == 0
    assert doc["results"] == [{"kind": "media", "state": "taken",
                               "detail": f"backed up {home() / 'media'}"}]
    monkeypatch.setenv("MOXI_TEST_EXIT", "4")
    code, out, _ = moxi_cmd("directories", "backup", "media")
    assert code == 1
    assert out.startswith("media: failed: exited 4")


def test_backup_exits_75_naming_the_holder_of_the_run_lock():
    set_row("media.backup", recorder())
    with_files("a.png")
    with held_elsewhere(backup.run_lock("media")) as holder:
        code, doc = run_json("backup", "media")
    assert code == 75
    assert doc["results"][0]["holder_pid"] == holder.pid
    assert f"pid {holder.pid}" in doc["results"][0]["detail"]


def test_backup_of_a_kind_backed_up_elsewhere_runs_nothing():
    set_row("media.backed_up_elsewhere", "true")
    code, out, _ = moxi_cmd("directories", "backup", "media")
    assert code == 0
    assert "backed up outside Moxi" in out
    assert "taken" not in state.read("media")


def test_an_unknown_kind_and_an_unreadable_kinds_file_exit_2():
    code, _, err = moxi_cmd("directories", "show", "nope")
    assert code == 2 and "no directory kind 'nope'" in err
    write_kinds("[media]\ncap_mib = -1\n")
    code, _, err = moxi_cmd("directories", "list")
    assert code == 2 and "fix:" in err
