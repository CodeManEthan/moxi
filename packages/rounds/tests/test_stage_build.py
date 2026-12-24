"""Interface 5's `stage_build(name, stage)`: one stage's build state, its repo, that
repo's origin and the round's lead, read for that stage alone. Interface 7 adds an
open build's `worktree` and `scratch` folders."""

from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path

import pytest
from moxi import modules

from moxi_rounds import api, commissioning, dropping, log, opening, paths, step_launch
from moxi_rounds.errors import BadArgument, NoRound

ROUND = "proj-a/a-round"
ORIGIN = "git@github.com:acme/proj-a.git"


@pytest.fixture
def project(git_repo, tmp_path, capsys):
    """`proj-a` rooted at `git_repo`, with an origin, a lead and the round open in the
    fix flow with B1 declared. Returns `(git_repo, round log)`."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    notes_dir = tmp_path / "notes"
    assert cli.main(["projects", "set", "proj-a", "--notes-root", str(notes_dir)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--lead", "proj-lead"]) == 0
    git_repo.git("remote", "add", "origin", ORIGIN)
    opening.open_round(ROUND, description="a fix round", by="planner", flow="fix")
    path = log.round_log(notes_dir / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    capsys.readouterr()
    return git_repo, path


def snapshot(tmp_path: Path) -> dict:
    return {str(p): (p.read_bytes(), p.stat().st_mtime_ns)
            for root_dir in {tmp_path, Path.home(), paths.data_dir(), paths.state_dir()}
            if root_dir.exists()
            for p in sorted(root_dir.rglob("*")) if p.is_file()}


def shape(found: dict) -> tuple:
    return found["state"], found["repo"], found["origin"], found["lead"]


def test_rounds_announces_interface_5_with_stage_build():
    found = modules.load("rounds", interface=5)
    assert found.ok
    assert found.api.stage_build is api.stage_build


def test_rounds_announces_interface_7_with_stage_build():
    found = modules.load("rounds", interface=7)
    assert found.ok
    assert found.api.stage_build is api.stage_build


def test_a_commissioned_stage_with_no_work_reads_empty_and_writes_nothing(
        project, tmp_path):
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    before = snapshot(tmp_path)

    found = api.stage_build(ROUND, "B1")

    assert snapshot(tmp_path) == before
    assert found == {"round": ROUND, "stage": "B1", "state": "empty", "why": found["why"],
                     "repo": "proj-a", "branch": "work", "origin": ORIGIN,
                     "origin_why": None, "lead": "proj-lead",
                     "worktree": found["worktree"], "scratch": found["scratch"]}
    assert found["why"]
    assert found["worktree"] == str(made.worktree)
    assert found["scratch"] == str(made.scratch)


def test_a_stage_with_work_on_its_branch_reads_building(project):
    git_repo, _path = project
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    (made.worktree / "work.txt").write_text("work\n", encoding="utf-8")
    git_repo.git("-C", str(made.worktree), "add", "work.txt")
    git_repo.git("-C", str(made.worktree), "commit", "-m", "work")

    assert shape(api.stage_build(ROUND, "B1")) == ("building", "proj-a", ORIGIN,
                                                   "proj-lead")


def test_a_declared_stage_never_commissioned_reads_not_commissioned(project):
    found = api.stage_build(ROUND, "B1")
    assert shape(found) == ("not commissioned", "proj-a", ORIGIN, "proj-lead")
    assert found["branch"] == "work"


def test_a_stage_the_round_never_declared_reads_no_such_stage(project):
    found = api.stage_build(ROUND, "B7")
    assert (found["state"], found["repo"], found["origin"]) == ("no such stage", None, None)
    assert found["origin_why"] == "the stage names no repo"
    assert found["lead"] == "proj-lead"


def test_a_dropped_build_reads_dropped(project):
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    dropping.drop_build(ROUND, "B1", by="operator", record="comms:1234567",
                        run_by="planner")
    assert api.stage_build(ROUND, "B1")["state"] == "dropped"


def test_a_finished_build_reads_finished(project):
    _git_repo, path = project
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    log.append(path, "finish.done", {"stage": "B1", "tip": "a" * 40}, by="coder")
    assert api.stage_build(ROUND, "B1")["state"] == "finished"


def test_a_finished_build_gives_no_worktree_or_scratch(project):
    _git_repo, path = project
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    log.append(path, "finish.done", {"stage": "B1", "tip": "a" * 40}, by="coder")
    found = api.stage_build(ROUND, "B1")
    assert found["worktree"] is None and found["scratch"] is None


def test_a_stage_with_no_build_gives_no_worktree_or_scratch(project):
    found = api.stage_build(ROUND, "B1")
    assert found["worktree"] is None and found["scratch"] is None


def test_an_open_build_gives_its_worktree_and_scratch(project):
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    found = api.stage_build(ROUND, "B1")
    assert (found["worktree"], found["scratch"]) == (str(made.worktree),
                                                     str(made.scratch))


def test_an_open_build_expands_its_recorded_home_paths(
        project, tmp_path, monkeypatch, write_config):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    write_config(f"worktree_dir = {json.dumps(str(home / 'worktrees'))}\n")
    env = dict(os.environ)
    env[paths.CACHE_HOME_ENV] = str(home / ".cache")

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner", env=env)
    found = api.stage_build(ROUND, "B1")

    assert made.event["worktree"].startswith("~" + os.sep)
    assert made.event["scratch"].startswith("~" + os.sep)
    assert (found["worktree"], found["scratch"]) == (str(made.worktree),
                                                     str(made.scratch))


def test_an_open_build_in_a_closed_round_reads_round_closed(project):
    _git_repo, path = project
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    log.append(path, "round.closed", {"numbers": {}}, by="planner")

    found = api.stage_build(ROUND, "B1")

    assert shape(found) == ("round closed", "proj-a", ORIGIN, "proj-lead")
    assert ROUND in found["why"]


def test_a_build_git_can_t_read_reads_unreadable(project):
    git_repo, _path = project
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    shutil.rmtree(Path(git_repo.root) / ".git", onexc=_writable_and_retry)

    found = api.stage_build(ROUND, "B1")

    assert (found["state"], found["repo"], found["origin"]) == ("unreadable", "proj-a",
                                                                None)
    assert found["why"]


def _writable_and_retry(function, path, _exc):
    """An `rmtree` handler that clears a read-only bit and tries once more: git
    makes its object files read-only, which Windows won't remove."""
    os.chmod(path, os.stat(path).st_mode | stat.S_IWRITE)
    function(path)


def test_a_repo_with_no_origin_says_why(project):
    git_repo, _path = project
    git_repo.git("remote", "remove", "origin")
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    found = api.stage_build(ROUND, "B1")

    assert (found["state"], found["origin"]) == ("empty", None)
    assert found["origin_why"].endswith("has no origin remote")


def test_an_origin_git_can_t_read_is_not_called_missing(project, monkeypatch):
    git_repo, _path = project
    monkeypatch.setattr(step_launch, "ORIGIN_TIMEOUT_S", 0)
    slow = api.stage_build(ROUND, "B1")
    monkeypatch.undo()
    shutil.rmtree(Path(git_repo.root) / ".git", onexc=_writable_and_retry)
    outside = api.stage_build(ROUND, "B1")

    for found, words in ((slow, "git gave no answer in 0 seconds"), (outside, "")):
        assert found["origin"] is None
        assert found["origin_why"].startswith(
            f"git could not read the origin of {git_repo.root}: {words}")


def test_its_states_are_named_in_one_place():
    assert step_launch.STAGE_STATES == (
        "building", "empty", "gone", "merged", "unclear", "finished", "dropped",
        "round closed", "not commissioned", "no such stage", "unreadable")


def test_it_refuses_bad_arguments_and_unknown_rounds(project):
    with pytest.raises(BadArgument):
        api.stage_build("", "B1")
    with pytest.raises(BadArgument):
        api.stage_build(ROUND, "build-1")
    with pytest.raises(NoRound):
        api.stage_build("proj-a/no-round", "B1")
