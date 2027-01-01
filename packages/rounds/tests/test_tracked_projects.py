"""The setting `tracked_projects`: the list `moxi config set` adds to and removes from,
the flow a new round of a project gets (the project's own `flow`, then `track` for a
project in the list, then `defaults.flow`), and a round of a tracked project from its
opening to its close."""

from __future__ import annotations

import json
import shlex
import sys

import pytest

from moxi_rounds import checking, closing, commissioning, finishing, log, opening
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main

ROUND = "proj-a/a-round"
CHECK = shlex.join([sys.executable, "-c", "print('the check passed')"])
GROUPED = '[projects.proj-a]\nsmall_fixes = "grouped"\n'
CHECKLIST = ('checklist = [\n  { id = "public-surface", text = "Adds a public command.", '
             'skills = ["layout-review"] },\n]\n')


def config(*args: str) -> int:
    from moxi import cli

    return cli.main(["config", *args])


def opened_flow(tmp_path, slug="a-round") -> str:
    [event] = [one for one in log.read(log.round_log(tmp_path / "notes" / "rounds" / slug))
               if one["type"] == "round.opened"]
    return event["flow"]


@pytest.fixture
def notes(tmp_path, add_project, write_config, capsys):
    """`proj-a` with a rounds folder and an empty config."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    write_config("")
    capsys.readouterr()
    return tmp_path


# -- the setting -------------------------------------------------------------------------

def test_the_setting_ships_empty_with_its_label_and_line(write_config):
    write_config("")
    key = own.schema().keys[own.TRACKED]

    assert own.load()[own.TRACKED] == []
    assert key.label == "Projects tracked with rounds"
    assert key.line == ("A round opened in one of these follows the flow track unless "
                        "the project sets another.")


def test_add_and_remove_change_the_list(write_config, capsys):
    write_config("")

    assert config("set", "rounds", "tracked_projects", "--add", "proj-a") == 0
    assert config("set", "rounds", "tracked_projects", "--add", "proj-b") == 0
    assert own.load()[own.TRACKED] == ["proj-a", "proj-b"]
    assert config("set", "rounds", "tracked_projects", "--remove", "proj-a") == 0
    assert own.load()[own.TRACKED] == ["proj-b"]


def test_a_key_in_the_list_matches_in_any_case(write_config):
    write_config('tracked_projects = ["Proj-A"]\n')
    settings = own.load()

    assert own.is_tracked(settings, "proj-a") and own.is_tracked(settings, "PROJ-A")
    assert not own.is_tracked(settings, "proj-b")


# -- the flow of a new round -------------------------------------------------------------

@pytest.mark.parametrize(("text", "flow"), [
    # Neither: defaults.flow.
    ('[defaults]\nflow = "small"\n', "small"),
    # In the list: track, over defaults.flow.
    ('tracked_projects = ["proj-a"]\n[defaults]\nflow = "small"\n', "track"),
    # The project's own flow, over the list: a later step up takes nothing off it.
    ('tracked_projects = ["proj-a"]\n[projects.proj-a]\nflow = "fix"\n', "fix"),
    ('[projects.proj-a]\nflow = "fix"\n', "fix"),
])
def test_a_new_round_takes_the_project_s_flow_then_track_then_the_default(
        notes, write_config, text, flow):
    write_config(text)

    assert own.new_round_flow(own.load(), "proj-a") == flow
    opening.open_round(ROUND, description="a placeholder round", by="lead")
    assert opened_flow(notes) == flow


def test_the_shipped_default_is_the_flow_of_an_untracked_project(notes):
    opening.open_round(ROUND, description="a placeholder round", by="lead")

    assert opened_flow(notes) == "full"


def test_an_opening_that_names_its_flow_keeps_it_in_a_tracked_project(notes, write_config):
    write_config('tracked_projects = ["PROJ-A"]\n')

    opening.open_round(ROUND, description="a placeholder round", by="lead", flow="small")
    opening.open_round("proj-a/b-round", description="a placeholder round", by="lead")

    assert opened_flow(notes) == "small"
    assert opened_flow(notes, "b-round") == "track"


def test_with_grouped_a_tracked_project_s_round_opens_as_one_at_fix_does(
        notes, write_config, capsys):
    # track has no design step: the opening is refused as at fix, and one whose checklist
    # marks step it up is not.
    write_config('tracked_projects = ["proj-a"]\n' + GROUPED + CHECKLIST)

    assert main(["open", ROUND, "--description", "a", "--checklist", "none",
                 "--as", "lead"]) == 3
    assert "moxi rounds fix add proj-a NAME" in capsys.readouterr().err
    assert not (notes / "notes" / "rounds" / "a-round").exists()
    assert main(["open", "proj-a/b-round", "--description", "a", "--checklist",
                 "public-surface", "--as", "lead"]) == 0
    assert opened_flow(notes, "b-round") == "track"


# -- from the opening to the close -------------------------------------------------------

@pytest.fixture
def repo(git_repo, tmp_path, capsys):
    """`proj-a`, its root the test's git repo, its rounds under a notes folder."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    git_repo.git("config", "user.name", "coder")
    git_repo.git("config", "user.email", "coder@example.test")
    capsys.readouterr()
    return git_repo


def test_a_round_of_a_tracked_project_closes_after_its_build_and_finish(
        repo, write_config, tmp_path, capsys):
    write_config(f'tracked_projects = ["proj-a"]\n'
                 f"[projects.proj-a]\ncheck = {{ command = {json.dumps(CHECK)} }}\n")
    opening.open_round(ROUND, description="a placeholder round", by="lead")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}, by="lead")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="lead")
    type(repo)(made.worktree).commit("page.html", "the work")
    checking.check(ROUND, "B1", by="coder")
    finishing.finish(ROUND, "B1", by="coder")

    found = states.fold(log.read(path))
    kinds = [event["type"] for event in log.read(path)]
    assert found.flow == "track"
    assert found.status == states.CLOSED and kinds[-1] == closing.CLOSED
    assert not [kind for kind in kinds if kind.startswith(("render.", "verdict."))]
    assert repo.git("log", "-1", "--format=%s", "main") == "Merge branch 'work'"
