"""A project's rounds folder, however its `dir` setting places it, and the rounds found
in one."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import need_symlinks, toml_string
from moxi import exit as exits
from moxi import modules

from moxi_rounds import folders, log
from moxi_rounds.errors import BadName, NoFolder, SharedFolder, UnknownProject


@pytest.fixture
def notes_gives(monkeypatch):
    """`notes_gives(answer)`: the notes module reads as installed, and its
    `notes_root_for` returns `answer` (or raises it, when it is an exception). Returns
    the list of calls made to it."""

    def stand_in(answer):
        calls = []

        def notes_root_for(root, kind="project", key=None):
            calls.append((root, kind, key))
            if isinstance(answer, Exception):
                raise answer
            return answer

        installed, load = modules.available, modules.load
        monkeypatch.setattr(modules, "available",
                            lambda name: name == "notes" or installed(name))
        monkeypatch.setattr(
            modules, "load", lambda name, **wanted: SimpleNamespace(
                ok=True, reason="", api=SimpleNamespace(notes_root_for=notes_root_for))
            if name == "notes" else load(name, **wanted))
        return calls

    return stand_in


def open_round(round_dir: Path, slug: str) -> None:
    (round_dir / slug).mkdir(parents=True)
    log.append(log.round_log(round_dir / slug), "round.opened",
               {"description": "a placeholder round", "flow": "fix", "steps": []},
               by="planner")


# -- the rounds folder -------------------------------------------------------------------

def test_a_relative_dir_is_placed_in_the_notes_dir_the_projects_record_names(
        add_project, without_notes, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    assert folders.home("proj-a") == folders.Home(
        "proj-a", tmp_path / "notes" / "proj-a" / "rounds")


def test_a_projects_own_dir_is_used_in_place_of_the_default(
        add_project, without_notes, write_config, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    write_config("""
        [defaults]
        dir = "designs"

        [projects.proj-a]
        dir = "plans/rounds"
    """)
    add_project("proj-b", notes_root=tmp_path / "notes" / "proj-b")
    assert folders.home("proj-a").rounds_dir == tmp_path / "notes" / "proj-a" / "plans/rounds"
    assert folders.home("proj-b").rounds_dir == tmp_path / "notes" / "proj-b" / "designs"


def test_a_project_with_no_notes_dir_of_its_own_gets_the_one_notes_gives_it(
        add_project, notes_gives, tmp_path):
    root = add_project("proj-a")
    calls = notes_gives(tmp_path / "from-notes")
    assert folders.home("proj-a").rounds_dir == tmp_path / "from-notes" / "rounds"
    assert calls == [(str(root), "project", "proj-a")]


def test_notes_is_not_asked_when_the_projects_record_names_a_notes_dir(
        add_project, notes_gives, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    calls = notes_gives(tmp_path / "from-notes")
    assert folders.home("proj-a").rounds_dir == tmp_path / "notes" / "proj-a" / "rounds"
    assert calls == []


def test_an_absolute_dir_is_the_dir_and_needs_no_notes_dir(
        add_project, without_notes, write_config, tmp_path):
    add_project("proj-a")
    write_config(f"""
        [projects.proj-a]
        dir = {toml_string(tmp_path / 'elsewhere')}
    """)
    assert folders.home("proj-a").rounds_dir == tmp_path / "elsewhere"


def test_a_dir_under_the_users_home_is_absolute(add_project, without_notes, write_config):
    add_project("proj-a")
    write_config("""
        [projects.proj-a]
        dir = "~/kept/rounds"
    """)
    assert folders.home("proj-a").rounds_dir == Path.home() / "kept" / "rounds"


def test_resolving_a_dir_makes_nothing(add_project, without_notes, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    assert not folders.home("proj-a").rounds_dir.exists()


def test_a_project_is_found_in_any_case_and_named_as_it_is_stored(
        add_project, without_notes, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    assert folders.home("PROJ-A").project == "proj-a"


def test_a_table_named_in_another_case_than_the_stored_key_places_the_dir(
        add_project, without_notes, write_config, tmp_path):
    add_project("proj-a")
    write_config(f"""
        [projects.PROJ-A]
        dir = {toml_string(tmp_path / 'elsewhere')}
    """)
    assert folders.home("proj-a") == folders.Home("proj-a", tmp_path / "elsewhere")


def test_settings_already_read_are_used_as_given(add_project, without_notes, write_config,
                                                 tmp_path):
    from moxi_rounds import settings

    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    read = settings.load()
    write_config("""
        [defaults]
        dir = "designs"
    """)
    assert folders.home("proj-a", read).rounds_dir.name == "rounds"
    assert folders.home("proj-a").rounds_dir.name == "designs"


def test_a_relative_dir_with_no_notes_dir_anywhere_names_the_setting_that_fixes_it(
        add_project, without_notes):
    add_project("proj-a")
    with pytest.raises(NoFolder) as caught:
        folders.home("proj-a")
    error = caught.value
    assert error.exit_code == exits.REFUSED
    assert error.project == "proj-a"
    assert "notes module is not installed" in error.reason
    assert "[projects.proj-a]" in error.fix and "dir =" in error.fix
    assert "moxi projects set proj-a --notes-root" in error.fix


@pytest.mark.parametrize("answer, said", [
    (None, "notes gives it none"),
    (RuntimeError("no such place"), "no such place"),
])
def test_a_relative_dir_is_not_resolved_when_notes_has_no_dir_for_the_project(
        add_project, notes_gives, answer, said):
    add_project("proj-a")
    notes_gives(answer)
    with pytest.raises(NoFolder) as caught:
        folders.home("proj-a")
    assert said in caught.value.reason


@pytest.mark.parametrize("answer, has", [
    ("/notes/proj-a", True),
    (None, False),
    (RuntimeError("no such place"), None),
])
def test_the_config_check_asks_this_lookup_whether_a_project_has_a_notes_dir(
        add_project, notes_gives, answer, has):
    from moxi_rounds import settings

    add_project("proj-a")
    notes_gives(answer)
    assert settings.has_notes_dir("proj-a") is has
    if has:
        assert folders.notes_dir("proj-a") == Path(answer)
    else:
        with pytest.raises(NoFolder) as caught:
            folders.notes_dir("proj-a")
        assert caught.value.known is (has is False)


def test_a_project_the_projects_list_does_not_hold_is_its_own_error(without_notes):
    with pytest.raises(UnknownProject) as caught:
        folders.home("proj-b")
    assert caught.value.exit_code == exits.REFUSED
    assert "moxi projects add proj-b" in caught.value.fix


def test_every_project_is_listed_with_its_dir_and_the_unresolved_beside_them(
        add_project, without_notes, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    add_project("proj-b")
    found, failed = folders.homes()
    assert found == [folders.Home("proj-a", tmp_path / "notes" / "proj-a" / "rounds")]
    assert [(type(error), error.project) for error in failed] == [(NoFolder, "proj-b")]


# -- one folder, one project -------------------------------------------------------------

@pytest.fixture
def linked(add_project, without_notes, tmp_path):
    """Two projects, `proj-a` and `proj-b`, where the notes folder of `proj-b` is a
    link to that of `proj-a`, so both reach one rounds folder. Returns that folder."""
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    need_symlinks()
    (tmp_path / "link").symlink_to(tmp_path / "notes" / "proj-a")
    add_project("proj-b", notes_root=tmp_path / "link")
    return tmp_path / "notes" / "proj-a" / "rounds"


@pytest.mark.parametrize("asked, other", [("proj-a", "proj-b"), ("proj-b", "proj-a")])
def test_a_dir_two_projects_reach_is_refused_for_each_of_them(linked, asked, other):
    with pytest.raises(SharedFolder) as caught:
        folders.home(asked)
    error = caught.value
    assert (error.project, error.other, error.shared_dir) == (asked, other, linked)
    assert error.exit_code == exits.REFUSED
    assert f"{asked!r}" in error.reason and f"{other!r}" in error.reason
    assert str(linked) in error.reason
    assert "dir = " in error.fix and f"[projects.{asked}]" in error.fix
    assert f"[projects.{other}]" in error.fix


def test_two_projects_that_reach_one_dir_are_both_listed_as_unresolved(
        linked, add_project, tmp_path):
    add_project("proj-c", notes_root=tmp_path / "notes" / "proj-c")
    found, failed = folders.homes()
    assert [one.project for one in found] == ["proj-c"]
    assert [(type(error), error.project, error.other) for error in failed] == [
        (SharedFolder, "proj-a", "proj-b"), (SharedFolder, "proj-b", "proj-a")]


def test_a_verb_writes_nothing_into_a_dir_two_projects_reach(linked, capsys):
    from moxi_rounds.cli import main

    assert main(["open", "proj-b/a-round", "--description", "a placeholder round"]) == 3
    err = capsys.readouterr().err
    assert "'proj-b'" in err and "'proj-a'" in err and "dir = " in err
    assert not linked.exists()


def test_a_dir_of_its_own_ends_the_refusal(linked, write_config, tmp_path):
    write_config(f"""
        [projects.proj-b]
        dir = {toml_string(tmp_path / 'own')}
    """)
    assert folders.home("proj-a").rounds_dir == linked
    assert folders.home("proj-b").rounds_dir == tmp_path / "own"


def test_a_project_with_no_dir_shares_none(add_project, without_notes, tmp_path):
    add_project("proj-a", notes_root=tmp_path / "notes" / "proj-a")
    add_project("proj-b")
    assert folders.home("proj-a").rounds_dir == tmp_path / "notes" / "proj-a" / "rounds"


# -- the rounds in it --------------------------------------------------------------------

def test_the_rounds_of_a_dir_are_its_dirs_that_hold_a_log(tmp_path):
    rounds_dir = tmp_path / "rounds"
    open_round(rounds_dir, "second-round")
    open_round(rounds_dir, "a-round")
    open_round(rounds_dir, "round-3")
    (rounds_dir / "no-log-here").mkdir()
    (rounds_dir / "only-a-note").mkdir()
    (rounds_dir / "only-a-note" / "round-note.md").write_text("generated\n")
    (rounds_dir / "project.jsonl").write_text("")
    (rounds_dir / "rulings.md").write_text("generated\n")
    assert folders.slugs(rounds_dir) == ["a-round", "round-3", "second-round"]


def test_a_dir_whose_log_is_a_dir_is_no_round(tmp_path):
    rounds_dir = tmp_path / "rounds"
    (rounds_dir / "a-round" / "round.jsonl").mkdir(parents=True)
    assert folders.slugs(rounds_dir) == []


def test_a_dir_whose_name_is_no_slug_is_no_round(tmp_path):
    rounds_dir = tmp_path / "rounds"
    for name in ("Upper", "under_score", "dot.ted", "a-round"):
        open_round(rounds_dir, name)
    assert folders.slugs(rounds_dir) == ["a-round"]


def test_a_rounds_dir_that_is_not_there_holds_no_round(tmp_path):
    assert folders.slugs(tmp_path / "rounds") == []
    (tmp_path / "a-file").write_text("")
    assert folders.slugs(tmp_path / "a-file") == []


def test_rounds_are_named_by_project_and_slug(tmp_path):
    first, second = tmp_path / "one", tmp_path / "two"
    open_round(first, "a-round")
    open_round(second, "b-round")
    open_round(second, "a-round")
    assert folders.names([folders.Home("proj-b", second), folders.Home("proj-a", first)]) \
        == ["proj-b/a-round", "proj-b/b-round", "proj-a/a-round"]


def test_a_rounds_name_splits_into_its_project_and_slug():
    assert folders.split("proj-a/a-round-2") == ("proj-a", "a-round-2")
    assert folders.Home("proj-a", Path("rounds")).round_dir("a-round") \
        == Path("rounds") / "a-round"


@pytest.mark.parametrize("name", ["proj-a", "proj-a/", "/a-round", "proj-a/A-round",
                                  "proj-a/a_round", "proj-a/a/b", "proj-a/a round", ""])
def test_a_name_that_is_no_rounds_is_refused_as_a_bad_argument(name):
    with pytest.raises(BadName) as caught:
        folders.split(name)
    assert caught.value.exit_code == exits.USAGE
    assert "<project>/<slug>" in caught.value.fix
