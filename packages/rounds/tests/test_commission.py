"""`commission`: the branch, its worktree and scratch folder with their markers, the
build recorded with its id and host, `--existing`, the rerun that keeps only its own
stopped run's worktree, and the conditions it refuses on."""

from __future__ import annotations

import json
import os
from pathlib import Path

import design_kit
import pytest
from moxi import files
from moxi_dev.testing import toml_string
from test_system_check import fake, systems_readable  # noqa: F401 -- fixtures

from moxi_rounds import (by_branch, commissioning, finished, freezing, log, marking, on_hold,
                         opening, places, steps, write)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

ROUND = "proj-a/a-round"
OTHER = "proj-a/b-round"
PTR = "comms:1234567"


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, whose root is the test's git repo with `main` checked out,
    keeping its rounds under a notes folder of its own. Returns the repo."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def opened(repo, tmp_path, capsys):
    """`opened(name=ROUND, flow="fix", stages=(("B1", "work"),))`: open the round with
    those stages declared through the log, and return its log."""

    def open_on(name=ROUND, flow="fix", stages=(("B1", "work"),), after=()):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow=flow)
        path = log.round_log(tmp_path / "notes" / "rounds" / name.split("/")[1])
        for stage_id, branch in stages:
            log.append(path, "stage.declared",
                       {"id": stage_id, "repo": "proj-a", "branch": branch,
                        "after": list(after) if stage_id != stages[0][0] else []},
                       by="planner")
        capsys.readouterr()
        return path

    return open_on


def run(*argv) -> int:
    return main(["commission", "--finished-line", "quiet", *argv])


def events(path: Path, kind: str) -> list[dict]:
    return [one for one in log.read(path) if one["type"] == kind]


def placed(event: dict, key: str) -> Path:
    """The place `event` records under `key`, read as rounds reads it: a record holds a
    place under the home folder from `~` (on Windows rounds' own folders are under it)."""
    return Path(places.expand_home(event[key]))


def refused(name=ROUND, stage="B1", **given) -> list[str]:
    with pytest.raises(Refused) as caught:
        commissioning.commission(name, stage, builder="coder", by="planner", **given)
    return [one.reason for one in caught.value.unmet]


# -- what it makes -----------------------------------------------------------------------

def test_a_commission_cuts_the_branch_from_the_target_and_records_the_build(
        repo, opened, capsys):
    path = opened()
    base = repo.rev("main")

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work", "--record", "comms:1234567",
               "--as", "planner") == 0

    [event] = events(path, "build.commissioned")
    assert {key: event[key] for key in ("stage", "repo", "branch", "base", "target",
                                        "builder", "record", "host")} == {
        "stage": "B1", "repo": "proj-a", "branch": "work", "base": base,
        "target": "main", "builder": "coder", "record": "comms:1234567",
        "host": places.host()}
    assert places.is_build_id(event["build"])
    assert repo.rev("work") == base
    worktree = placed(event, "worktree")
    assert worktree == places.worktree_dir({"worktree_dir": None}) / "proj-a" / "work"
    assert repo.git("-C", str(worktree), "branch", "--show-current") == "work"
    scratch = placed(event, "scratch")
    assert scratch == places.scratch_root() / "proj-a" / "work" / event["build"]
    assert os.listdir(scratch) == [places.SCRATCH_MARKER]
    said = capsys.readouterr().out
    assert f"round {ROUND}   stage B1   flow fix\n" in said
    assert f"commissioned for coder   build {event['build']}" in said


@pytest.mark.parametrize("whose", [on_hold.STAGE, on_hold.PROJECT])
def test_a_self_start_commission_refuses_a_held_stage_without_writing(
        repo, opened, whose):
    path = opened()
    target, stage = ((ROUND, "B1") if whose == on_hold.STAGE
                     else ("proj-a", None))
    marking.set_hold(target, stage, held=True, record=PTR, by="planner")
    before = path.read_bytes()

    with pytest.raises(commissioning.SelfStartHeld) as caught:
        commissioning.commission(ROUND, "B1", builder="coder", by="timer",
                                 self_start=True)

    assert caught.value.hold.whose == whose
    assert path.read_bytes() == before
    assert not events(path, "build.commissioned")
    assert repo.git("branch", "--list", "work") == ""


@pytest.mark.parametrize("whose", [on_hold.STAGE, on_hold.PROJECT])
def test_a_hand_commission_releases_a_held_stage(repo, opened, tmp_path, whose):
    path = opened()
    target, stage = ((ROUND, "B1") if whose == on_hold.STAGE
                     else ("proj-a", None))
    marking.set_hold(target, stage, held=True, record=PTR, by="planner")

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    state = states.fold(log.read(path))
    project_log = log.project_log(tmp_path / "notes" / "rounds")
    register = (states.fold(log.read(project_log)) if project_log.exists()
                else states.State())
    assert made.event["stage"] == "B1"
    assert on_hold.of(state, register, "B1") is None


@pytest.mark.parametrize("self_start", [True, False])
def test_only_a_self_start_commission_holds_the_projects_lock_as_it_writes(
        repo, opened, monkeypatch, self_start):
    opened()
    real = commissioning._add_worktree
    held = []

    def seen(*args, **kwargs):
        held.append(files.lock_held(write.project_lock("proj-a")))
        return real(*args, **kwargs)

    monkeypatch.setattr(commissioning, "_add_worktree", seen)

    commissioning.commission(ROUND, "B1", builder="coder", by="timer",
                             self_start=self_start)

    assert held == [self_start]


def test_a_self_start_commission_refuses_an_unreadable_project_log(
        repo, opened, tmp_path):
    path = opened()
    project_log = log.project_log(tmp_path / "notes" / "rounds")
    project_log.write_text("not an event\n", encoding="utf-8")
    before = path.read_bytes()

    with pytest.raises(commissioning.SelfStartProjectUnreadable):
        commissioning.commission(ROUND, "B1", builder="coder", by="timer",
                                 self_start=True)

    assert path.read_bytes() == before
    assert not events(path, "build.commissioned")
    assert repo.git("branch", "--list", "work") == ""


def test_a_commission_records_the_shipped_render_settings_with_no_command(repo, opened):
    path = opened()

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work") == 0

    [event] = events(path, "build.commissioned")
    assert event["render"] == {
        "enabled": True,
        "paths": ["*.html", "*.css", "*.scss", "*.tsx", "*.jsx", "*.vue", "*.svelte"],
        "widths": [390, 1280, 1440, 1920], "dark_widths": [1280], "pages": [],
        "max_pages": 6, "command_set": False, "config_keys": []}
    assert set(event["render"]) == {*commissioning.RECORDED_RENDER, "command_set",
                                    "config_keys"}


def test_a_commission_records_the_repos_render_table_and_a_later_edit_leaves_it(
        repo, opened, write_config):
    path = opened()
    other = opened(OTHER, stages=(("B1", "more"),))
    config = write_config("""\
        [defaults.render]
        widths = [390]

        [projects.PROJ-A.render]
        enabled = false
        pages = ["rounds"]
        timeout_s = 60
        brief = ["Look at the band."]
    """)

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work") == 0
    config.write_text("[projects.proj-a.render]\nmax_pages = 2\n", encoding="utf-8")
    assert run(OTHER, "B1", "--builder", "coder", "--kind", "work") == 0

    [first] = (one["render"] for one in events(path, "build.commissioned"))
    [second] = (one["render"] for one in events(other, "build.commissioned"))
    assert first == {"enabled": False, "paths": first["paths"], "widths": [390],
                     "dark_widths": [1280], "pages": ["rounds"], "max_pages": 6,
                     "command_set": False,
                     "config_keys": ["brief", "enabled", "pages", "timeout_s"]}
    assert (second["enabled"], second["widths"], second["pages"], second["max_pages"]) == (
        True, [390, 1280, 1440, 1920], [], 2)
    assert second["config_keys"] == ["max_pages"]


def test_a_commission_records_the_keys_of_a_render_table_that_sets_a_command(
        repo, opened, write_config):
    path = opened()
    write_config("""\
        [projects.proj-a.render]
        command = ["shots", "{shots}"]
        paths = ["site/**"]
    """)

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work") == 0

    [event] = events(path, "build.commissioned")
    assert event["render"]["command_set"] is True
    assert event["render"]["config_keys"] == ["command", "paths"]
    assert event["render"]["paths"] == ["site/**"]


def test_each_dir_carries_a_marker_naming_the_build(repo, opened):
    path = opened()

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    names = {"round": ROUND, "stage": "B1", "repo": "proj-a", "branch": "work"}
    for found in (places.read_marker(made.scratch / places.SCRATCH_MARKER),
                  places.worktree_marker(made.worktree)):
        assert found is not None and found.build == made.build and found.names(**names)
    git_dir = places.worktree_git_dir(made.worktree)
    assert (git_dir / places.WORKTREE_MARKER).is_file()
    # The worktree's marker is in its own git folder, which its status never lists.
    assert repo.git("-C", str(made.worktree), "status", "--porcelain",
                    "--untracked-files=all") == ""
    assert events(path, "build.commissioned")[0]["build"] == made.build


def test_a_branch_with_a_slash_or_a_percent_is_encoded_in_both_paths(repo, opened):
    opened(stages=(("B1", "release/1.0"),))
    opened(OTHER, stages=(("B1", "release%2F"),))

    one = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    two = commissioning.commission(OTHER, "B1", builder="coder", by="planner")

    assert one.worktree.name == "release%2F1.0"
    assert two.worktree.name == "release%252F"
    assert one.worktree.parent == two.worktree.parent
    assert one.scratch.parent.name == "release%2F1.0"
    assert places.encode("a/b%c") == "a%2Fb%25c"


def test_the_worktree_dir_setting_says_where_worktrees_go(repo, opened, write_config,
                                                           tmp_path):
    write_config(f'worktree_dir = {toml_string(tmp_path / "trees")}\n')
    opened()

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert made.worktree == tmp_path / "trees" / "proj-a" / "work"


def test_the_into_setting_names_the_target(repo, opened, write_config):
    write_config('[projects.proj-a]\ninto = "trunk"\n')
    repo.switch("trunk", new_from="main")
    trunk = repo.commit("trunk.txt")
    repo.switch("main")
    opened()

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert (made.target, made.base) == ("trunk", trunk)
    assert repo.rev("work") == trunk


def test_the_step_reads_done_once_the_build_is_recorded(repo, opened):
    path = opened()
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    found = steps.one(states.fold(log.read(path)), "commission", "B1")

    assert found.state == steps.DONE


# -- what it refuses ---------------------------------------------------------------------

def test_an_unknown_stage_and_one_that_left_the_plan_are_refused(repo, opened):
    path = opened()
    assert refused(stage="B7") == ["B7 is not a stage of proj-a/a-round"]
    log.append(path, "ruling.recorded",
               {"id": "C1", "record": "comms:1234567", "kind": "process",
                "rules": "unstage:B1"}, by="planner")
    assert "left the plan" in refused()[0]


def test_a_stage_with_an_open_build_is_refused(repo, opened):
    opened()
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert refused() == ["B1 has a build that is open or finished, and a stage is built "
                         "by one build at a time"]


def test_a_full_flow_waits_for_the_design_and_its_verification(repo, opened):
    opened(flow="full")

    reasons = refused()

    assert reasons[:2] == ["no version of the design is frozen",
                           "the design is not verified: it stands at none"]


def test_a_stage_waits_for_the_stages_it_comes_after(repo, opened):
    opened(stages=(("B1", "work"), ("B2", "more")), after=("B1",))

    assert refused(stage="B2") == ["B2 waits for B1, which is not finished"]


def test_a_question_holding_the_stage_is_refused(repo, opened):
    path = opened()
    log.append(path, "question.asked",
               {"id": "Q1", "text": "Which name?", "from": "comms:1234567",
                "blocks": ["B1"], "state": "open", "asked_by": "planner",
                "asked_at": "2026-01-02T03:04:05Z"}, by="planner")

    assert refused() == ["Q1 holds B1: Which name?"]


def test_a_branch_that_is_there_already_needs_existing(repo, opened):
    opened()
    repo.switch("work", new_from="main")
    repo.switch("main")

    [reason] = refused()

    assert "the branch work is in proj-a already" in reason


def test_existing_on_a_branch_that_is_not_there_is_refused(repo, opened):
    opened()

    assert refused(existing=True) == ["--existing names the branch work, which is not "
                                      "in proj-a"]


def test_existing_takes_the_branch_that_is_there(repo, opened):
    opened()
    repo.switch("work", new_from="main")
    tip = repo.commit("feature.txt")
    repo.switch("main")

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner",
                                    existing=True)

    assert made.base == repo.rev("main")
    assert repo.git("-C", str(made.worktree), "rev-parse", "HEAD") == tip


def _other_build(repo, opened) -> Path:
    """The open build of OTHER's B1 on `first`, with two commits of work; returns its
    worktree."""
    opened(name=OTHER, stages=(("B1", "first"),))
    first = commissioning.commission(OTHER, "B1", builder="coder", by="planner")
    for name in ("one.txt", "two.txt"):
        (first.worktree / name).write_text(f"{name}\n", encoding="utf-8")
        repo.git("-C", str(first.worktree), "add", name)
        repo.git("-C", str(first.worktree), "commit", "-q", "-m", f"work {name}")
    return first.worktree


@pytest.mark.parametrize("cut, taken", [
    ("inside", True), ("contains", True), ("overlaps", False), ("equal", False)])
def test_existing_takes_a_branch_inside_or_around_an_open_build_and_refuses_an_overlap(
        repo, opened, cut, taken):
    opened()
    worktree = _other_build(repo, opened)
    if cut == "inside":
        repo.git("branch", "work", "first~1")
    elif cut == "equal":
        repo.git("branch", "work", "first")
    else:
        repo.git("switch", "-q", "-c", "work", "first" if cut == "contains" else "first~1")
        repo.commit("own.txt", "work of its own")
        repo.git("switch", "-q", "main")

    if taken:
        made = commissioning.commission(ROUND, "B1", builder="coder", by="planner",
                                        existing=True)
        assert repo.git("-C", str(made.worktree), "rev-parse", "HEAD") == repo.rev("work")
        return
    [reason] = refused(existing=True)
    assert reason.startswith(f"the branch work overlaps the open build of {OTHER} B1: "
                             "they share commits and neither range holds the other whole")
    assert worktree.is_dir()


def test_existing_on_a_branch_another_build_s_finish_brought_onto_the_target_is_refused(
        repo, opened, tmp_path):
    path = opened()
    other = log.round_log(tmp_path / "notes" / "rounds" / "b-round")
    _other_build(repo, opened)
    repo.git("branch", "work", "first~1")
    before, tip = repo.rev("main"), repo.rev("first")
    landing = repo.merge("first")
    log.append(other, "finish.action",
               {"stage": "B1", "tip": tip, "id": "merge", "kind": "merge", "state": "ok",
                "landing": landing, "target_before": before}, by="coder")
    log.append(other, "finish.done", {"stage": "B1", "tip": tip}, by="coder")

    [reason] = refused(existing=True)

    assert reason.startswith(f"the branch work came onto main by the finish of {OTHER} "
                             f"B1, at {landing[:12]}: a build of it would hold nothing")
    assert events(path, "build.commissioned") == []


def test_the_landed_branch_refusal_gives_a_way_that_commissions(repo, opened, tmp_path):
    # The second way the refusal names is followed as written: the branch is deleted,
    # and a commission without --existing cuts a new one.
    path = opened()
    other = log.round_log(tmp_path / "notes" / "rounds" / "b-round")
    _other_build(repo, opened)
    repo.git("branch", "work", "first~1")
    before, tip = repo.rev("main"), repo.rev("first")
    landing = repo.merge("first")
    log.append(other, "finish.action",
               {"stage": "B1", "tip": tip, "id": "merge", "kind": "merge", "state": "ok",
                "landing": landing, "target_before": before}, by="coder")
    log.append(other, "finish.done", {"stage": "B1", "tip": tip}, by="coder")
    with pytest.raises(Refused) as caught:
        commissioning.commission(ROUND, "B1", builder="coder", by="planner",
                                 existing=True)
    fix = caught.value.unmet[0].fix
    delete = fix.split("git -C ", 1)[1].split(", then ", 1)[0]
    root, _branch, gone, branch = delete.split(" ")

    assert (gone, branch) == ("-d", "work")
    assert fix.endswith(f"moxi rounds commission {ROUND} B1 --builder coder --kind KIND")
    repo.git("-C", root, "branch", gone, branch)
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    assert repo.git("-C", str(made.worktree), "rev-parse", "HEAD") == repo.rev("main")
    assert len(events(path, "build.commissioned")) == 1


@pytest.mark.parametrize("into", [None, "main", "trunk"])
def test_a_repo_with_no_commit_is_refused_with_the_command_that_makes_one(
        git_repo, tmp_path, write_config, capsys, into):
    from moxi import cli

    from moxi_rounds import fix_step

    # A folder with a space in its name: the command quotes it.
    root = tmp_path / "new repo"
    root.mkdir()
    fresh = type(git_repo)(root)
    fresh.git("init", "-q", "-b", "main")
    assert cli.main(["projects", "add", "proj-a", "--root", str(root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    if into is not None:
        write_config(f'[projects.proj-a]\ninto = "{into}"\n')
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="track")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    capsys.readouterr()

    with pytest.raises(Refused) as caught:
        commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    [unmet] = caught.value.unmet
    assert "has no commit" in unmet.reason and "into" not in unmet.reason
    assert unmet.fix == (f"git -C {fix_step.quoted(str(root))} commit --allow-empty "
                         '-m "First commit"')
    assert unmet.fix == commissioning.first_commit_line(root)
    assert events(path, "build.commissioned") == []
    assert fresh.git("for-each-ref") == ""
    if into == "trunk":
        return
    # The command as written makes the commit, and the same commission then goes on.
    fresh.git("commit", "-q", "--allow-empty", "-m", "First commit")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    assert fresh.rev("work") == fresh.rev("main")
    assert Path(made.worktree).is_dir()


def test_a_missing_target_in_a_repo_with_commits_keeps_the_advice_to_set_into(
        repo, opened, write_config):
    write_config('[projects.proj-a]\ninto = "trunk"\n')
    opened()

    with pytest.raises(Refused) as caught:
        commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    [unmet] = caught.value.unmet
    assert unmet.reason == "the target branch trunk of proj-a is not in the repo"
    assert unmet.fix.startswith("set into in [projects.proj-a] of ")


def test_a_detached_root_with_no_into_is_refused(repo, opened):
    opened()
    repo.git("switch", "-q", "--detach", "main")

    [reason] = refused()

    assert "sets no into" in reason and "detached head" in reason


def test_a_root_on_an_open_builds_branch_with_no_into_is_refused(repo, opened):
    opened()
    opened(name=OTHER, stages=(("B1", "first"),))
    first = commissioning.commission(OTHER, "B1", builder="coder", by="planner")
    repo.git("-C", str(first.worktree), "switch", "-q", "--detach")
    repo.git("switch", "-q", "first")

    [reason] = refused()

    assert f"the branch of the open build B1 of {OTHER}" in reason


def test_a_bad_pointer_is_refused_and_a_refusal_writes_nothing(repo, opened):
    path = opened()
    before = path.read_bytes()

    [reason] = refused(record="not a pointer")

    assert "is not a pointer to where the operator gave the go" in reason
    assert path.read_bytes() == before
    assert not places.worktree_dir({"worktree_dir": None}).exists()
    assert not places.scratch_root().exists()


def test_the_command_exits_refused_with_each_unmet_condition(repo, opened, capsys):
    opened(flow="full")

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work") == 3

    said = capsys.readouterr().err
    assert "no version of the design is frozen" in said
    assert "run: moxi rounds fold proj-a/a-round" in said


# -- a rerun after a stop -----------------------------------------------------------------

def _interrupt(*_args):
    raise KeyboardInterrupt


def _stop_before_the_append(monkeypatch):
    """Make the next commission stop after its act and before its append."""
    real = write._append

    def stop(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(write, "_append", stop)
    return real


def test_a_rerun_after_a_stop_keeps_its_own_worktree_and_records_one_build(
        repo, opened, monkeypatch, capsys):
    path = opened()
    real = _stop_before_the_append(monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    stopped = places.worktree_marker(places.worktree_place({"worktree_dir": None},
                                                           "proj-a", "work"))
    assert events(path, "build.commissioned") == []
    monkeypatch.setattr(write, "_append", real)

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work") == 0

    [event] = events(path, "build.commissioned")
    assert event["build"] == stopped.build
    assert "kept: the worktree a stopped run" in capsys.readouterr().out
    assert repo.git("worktree", "list", "--porcelain").count("branch refs/heads/work") == 1
    assert os.listdir(placed(event, "scratch")) == [places.SCRATCH_MARKER]


def test_a_rerun_keeps_the_base_its_stopped_run_cut_the_branch_from_when_the_target_moved(
        repo, opened, monkeypatch):
    path = opened()
    cut_from = repo.rev("main")
    real = _stop_before_the_append(monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    monkeypatch.setattr(write, "_append", real)
    moved_to = repo.commit("later.txt")
    assert moved_to != cut_from and repo.rev("main") == moved_to

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert made.adopted
    [event] = events(path, "build.commissioned")
    assert event["base"] == cut_from and event["target"] == "main"


def test_a_rerun_makes_the_scratch_dir_a_stop_left_missing(repo, opened, monkeypatch):
    path = opened()
    real = commissioning._make_scratch
    monkeypatch.setattr(commissioning, "_make_scratch", _interrupt)
    with pytest.raises(KeyboardInterrupt):
        commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    monkeypatch.setattr(commissioning, "_make_scratch", real)

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert made.adopted and made.scratch.is_dir()
    assert len(events(path, "build.commissioned")) == 1


def test_an_unmarked_worktree_at_the_place_is_refused_and_kept(repo, opened, monkeypatch):
    opened()
    real = commissioning._mark
    monkeypatch.setattr(commissioning, "_mark", _interrupt)
    with pytest.raises(KeyboardInterrupt):
        commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    monkeypatch.setattr(commissioning, "_mark", real)
    place = places.worktree_place({"worktree_dir": None}, "proj-a", "work")

    [reason] = refused()

    assert reason == (f"{place} is there and holds no marker of a build: rounds never "
                      "takes or removes a folder it can't tell it made")
    assert place.is_dir()


def test_an_unmarked_scratch_dir_is_refused_and_kept(repo, opened, monkeypatch):
    opened()
    real_mark = commissioning._mark

    def mark_only_the_worktree(path, marker, again):
        if path.name == places.SCRATCH_MARKER:
            raise KeyboardInterrupt
        real_mark(path, marker, again)

    monkeypatch.setattr(commissioning, "_mark", mark_only_the_worktree)
    with pytest.raises(KeyboardInterrupt):
        commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    monkeypatch.setattr(commissioning, "_mark", real_mark)
    [scratch] = list((places.scratch_root() / "proj-a" / "work").iterdir())

    [reason] = refused()

    assert reason.startswith(f"{scratch} is there and holds no marker of this build")
    assert scratch.is_dir()


def test_a_worktree_whose_marker_names_a_recorded_build_is_refused(repo, opened):
    path = opened()
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    log.append(path, "build.dropped", {"stage": "B1", "by": "lead",
                                       "record": "comms:1234567"}, by="planner")

    [reason] = refused(existing=True)

    assert reason.startswith(f"{made.worktree} holds the worktree of the build "
                             f"{made.build} of {ROUND} B1, which is on record")


def test_a_marker_naming_another_round_is_not_adopted(repo, opened):
    opened()
    place = places.worktree_place({"worktree_dir": None}, "proj-a", "work")
    repo.git("worktree", "add", "-q", str(place), "-b", "work", "main")
    git_dir = places.worktree_git_dir(place)
    places.write_marker(git_dir / places.WORKTREE_MARKER,
                        places.marker("0123456789abcdef", round=OTHER, stage="B1",
                                      repo="proj-a", branch="work"))

    [reason] = refused()

    assert reason == (f"{place} holds a worktree marked for the build 0123456789abcdef "
                      f"of {OTHER} B1, which is not this commission's own stopped run")


def test_a_marker_is_one_json_line_with_the_five_names_and_a_time():
    found = places.marker("0123456789abcdef", round=ROUND, stage="B1", repo="proj-a",
                          branch="work", at="2026-01-02T03:04:05Z")

    assert json.loads(found.line()) == {
        "build": "0123456789abcdef", "round": ROUND, "stage": "B1", "repo": "proj-a",
        "branch": "work", "at": "2026-01-02T03:04:05Z"}
    assert found.line().count("\n") == 1


# -- where a build is shown ---------------------------------------------------------------

def test_show_gives_each_build_with_its_dirs_and_its_state_from_git(repo, opened,
                                                                      capsys):
    opened()
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    base = made.base[:7]

    assert main(["show", ROUND]) == 0
    out = capsys.readouterr().out
    assert (f"builds: 1\n  B1: proj-a on work, base {base}, target main, builder "
            f"coder; empty\n    worktree: {made.worktree}\n    scratch: {made.scratch}\n"
            ) in out

    repo.git("-C", str(made.worktree), "commit", "-q", "--allow-empty", "-m", "empty")
    (made.worktree / "feature.txt").write_text("work\n", encoding="utf-8")
    repo.git("-C", str(made.worktree), "add", "feature.txt")
    repo.git("-C", str(made.worktree), "commit", "-q", "-m", "work")
    assert main(["show", ROUND, "--json"]) == 0
    [found] = json.loads(capsys.readouterr().out)["builds"]
    assert {key: found[key] for key in ("stage", "state", "build", "host", "ended",
                                        "problem")} == {
        "stage": "B1", "state": "building", "build": made.build, "host": places.host(),
        "ended": None, "problem": None}


def test_a_build_to_look_at_waits_on_the_operator_and_one_with_fresh_work_does_not(
        repo, opened, capsys, write_config):
    opened()
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert main(["list", "--waiting"]) == 0
    assert (f"builds idle, gone, empty, unclear, sharing or not read:\n"
            f"  {ROUND} B1: proj-a on work; empty; the lead's to drop\n"
            ) in capsys.readouterr().out

    (made.worktree / "feature.txt").write_text("work\n", encoding="utf-8")
    repo.git("-C", str(made.worktree), "add", "feature.txt")
    repo.git("-C", str(made.worktree), "commit", "-q", "-m", "work")
    # The test repo dates its commits in 2023, long before now.
    assert main(["list", "--waiting"]) == 0
    assert (f"  {ROUND} B1: proj-a on work; building, idle; the operator's to drop\n"
            in capsys.readouterr().out)
    write_config("[defaults]\nidle_days = 100000\n")
    assert main(["list", "--waiting", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["builds"] == []


def test_the_round_note_lists_the_build_and_names_no_dir_of_this_machine(
        repo, opened, tmp_path):
    opened()
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner",
                                    record="comms:1234567")

    note = (tmp_path / "notes" / "rounds" / "a-round" / "round-note.md").read_text(
        encoding="utf-8")

    assert (f"## Builds\n\n- B1: proj-a on work, base {made.base[:7]}, target main, "
            "builder coder; empty\n") in note
    assert "  - go: comms:1234567" in note
    assert str(made.worktree) not in note and str(made.scratch) not in note


# -- one build to a repo's branch, one to a repo in a light flow --------------------------

def ask_on(path, blocks, question_id="Q1") -> None:
    log.append(path, "question.asked",
               {"id": question_id, "text": "Which name?", "from": "comms:1234567",
                "blocks": blocks, "state": "open", "asked_by": "planner",
                "asked_at": "2026-01-02T03:04:05Z"}, by="planner")


def drop_build(path, stage="B1") -> None:
    log.append(path, "build.dropped", {"stage": stage, "by": "lead",
                                       "record": "comms:1234567", "tips": {},
                                       "questions": []}, by="planner")


def test_a_branch_another_round_builds_on_is_refused_naming_that_round(repo, opened):
    opened()
    opened(name=OTHER, stages=(("B1", "work"),))
    commissioning.commission(OTHER, "B1", builder="coder", by="planner")

    assert refused() == [f"the branch work of proj-a is the branch of the open build B1 "
                         f"of {OTHER}, and a repo's branch has one open build at a "
                         "time: that build is finished or dropped from its own round "
                         "first"]


def test_a_light_flow_builds_one_stage_in_a_repo_and_a_dropped_build_does_not_count(
        repo, opened):
    path = opened(stages=(("B1", "work"), ("B2", "more")))
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    with pytest.raises(Refused) as caught:
        commissioning.commission(ROUND, "B2", builder="coder", by="planner")
    [unmet] = caught.value.unmet
    assert unmet.reason == ("B1 has a build in proj-a that is open or finished, and the "
                            "flow fix does not verify its design: such a round builds "
                            "one stage in a repo")
    assert unmet.fix.endswith(f"moxi rounds mark {ROUND} --flow NAME")

    drop_build(path)
    made = commissioning.commission(ROUND, "B2", builder="coder", by="planner")
    assert made.stage == "B2"


def test_a_finished_build_counts_for_the_one_build_in_a_repo(repo, opened):
    path = opened(stages=(("B1", "work"), ("B2", "more")))
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    log.append(path, "finish.done", {"stage": "B1", "tip": repo.rev("work")},
               by="coder")

    [reason] = refused(stage="B2")

    assert reason.startswith("B1 has a build in proj-a that is open or finished")


# -- a stage declared at commission ------------------------------------------------------

def declare(name=ROUND, **given):
    return commissioning.commission(name, builder="coder", by="planner", **given)


def refused_declaring(name=ROUND, **given) -> list:
    with pytest.raises(Refused) as caught:
        declare(name, **given)
    return caught.value.unmet


def test_a_light_flow_declares_the_stage_as_it_commissions_it(repo, opened, capsys):
    path = opened(stages=())

    assert run(ROUND, "--repo", "PROJ-A", "--branch", "work", "--builder", "coder", "--kind", "work",
               "--slice", "1a=the log", "--minutes", "30",
               "--slice", "1b=the fold", "--minutes", "20") == 0

    declared, commissioned = [one for one in log.read(path)
                              if one["type"] in ("stage.declared", "build.commissioned")]
    assert declared["n"] + 1 == commissioned["n"]
    assert {key: declared[key] for key in ("id", "repo", "branch", "after", "slices")} == {
        "id": "B1", "repo": "proj-a", "branch": "work", "after": [],
        "slices": [{"id": "1a", "what": "the log", "minutes": 30},
                   {"id": "1b", "what": "the fold", "minutes": 20}]}
    assert (commissioned["stage"], commissioned["branch"]) == ("B1", "work")
    said = capsys.readouterr().out
    assert f"round {ROUND}   stage B1   flow fix\n" in said
    assert "slices: 1a the log (30 min); 1b the fold (20 min)" in said
    assert steps.one(states.fold(log.read(path)), "commission", "B1").state == steps.DONE


def test_a_slice_declared_over_the_limit_is_commissioned_with_a_warning(repo, opened,
                                                                       capsys):
    path = opened(stages=())

    assert run(ROUND, "--repo", "proj-a", "--branch", "work", "--builder", "coder", "--kind", "work",
               "--slice", "1a=the log", "--minutes", "45",
               "--slice", "1b=the fold", "--minutes", "50") == 0

    [declared] = events(path, "stage.declared")
    assert [one["minutes"] for one in declared["slices"]] == [45, 50]
    assert len(events(path, "build.commissioned")) == 1
    warnings = [line for line in capsys.readouterr().out.splitlines()
                if line.startswith("warning:")]
    assert warnings == [
        "warning: the slice 1b of B1 is given 50 minutes, over the 45 of slice_minutes: "
        "a worker gets one piece, well under an hour, and a brief for it is refused "
        "until it is cut"]


def test_a_stage_commissioned_by_its_id_warns_of_no_slice(repo, opened):
    opened()

    assert commissioning.commission(ROUND, "B1", builder="coder",
                                    by="planner").oversized == ()


# -- the stage-size cap ------------------------------------------------------------------

CAPS = "[projects.proj-a]\nstage_files = 15\nstage_packages = 2\n"


def folded_with(tmp_path, *size):
    """Open the round on a flow with a design, and fold a design whose one stage, B1 on
    `work`, declares the TOML lines `size`."""
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="small")
    block = "\n".join(['[[stage]]', 'id = "B1"', 'repo = "proj-a"', 'branch = "work"',
                       'done_when = "tests"', "after = []", *size])
    (tmp_path / "notes" / "rounds" / "a-round" / "design.md").write_text(
        design_kit.with_rows(f"# A design\n\n```toml rounds\n{block}\n```\n"),
        encoding="utf-8")
    freezing.freeze(ROUND, by="planner")


def test_a_stage_over_the_cap_is_commissioned_with_the_warning_the_fold_gave(
        repo, tmp_path, write_config, capsys):
    write_config(CAPS)
    folded_with(tmp_path, "files = 20", 'packages = ["rounds", "moxi", "ui"]')
    capsys.readouterr()

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work") == 0

    warnings = [line for line in capsys.readouterr().out.splitlines()
                if line.startswith("warning:")]
    assert warnings == [
        "warning: stage B1 declares 20 files and 3 packages; the project caps a stage "
        "at 15 files (stage_files) and 2 packages (stage_packages)"]
    assert len(events(log.round_log(tmp_path / "notes" / "rounds" / "a-round"),
                      "build.commissioned")) == 1


def test_the_cap_is_read_at_the_commission_and_a_count_missing_warns(
        repo, tmp_path, write_config):
    folded_with(tmp_path, "files = 20")
    write_config("[projects.proj-a]\nstage_packages = 2\n")

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert made.caps == {"stage_files": 0, "stage_packages": 2}
    assert made.over_cap == ({"stage": "B1", "over": {}, "missing": ["stage_packages"]},)


def test_caps_of_0_warn_of_no_stage_at_commission(repo, tmp_path):
    folded_with(tmp_path, "files = 900")

    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert made.over_cap == ()


def test_a_stage_declared_at_commission_has_no_count_and_no_warning(
        repo, opened, write_config):
    write_config(CAPS)
    opened(stages=())

    made = declare(repo="proj-a", branch="work")

    assert made.over_cap == ()
    assert made.caps == {"stage_files": 15, "stage_packages": 2}


def test_the_stage_declared_takes_the_lowest_id_the_round_has_not_used(repo, opened):
    path = opened(stages=())
    log.append(path, "stage.declared", {"id": "B1", "round": "proj-a/child", "after": []},
               by="planner")

    made = declare(repo="proj-a", branch="work")

    assert made.stage == "B2"
    assert made.block.lines[0] == f"round {ROUND}   stage B2   flow fix"


def test_declaring_in_a_flow_that_verifies_its_design_is_refused(repo, opened):
    opened(flow="full", stages=())

    [unmet] = refused_declaring(repo="proj-a", branch="work")

    assert unmet.reason == (f"the flow full of {ROUND} verifies its design, so each of "
                            "its stages is declared in the design and commissioned by "
                            "its id")


def test_declaring_while_the_repo_has_an_unbuilt_stage_names_that_stage(repo, opened):
    path = opened(stages=(("B1", "work"),))
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    drop_build(path)

    [unmet] = refused_declaring(repo="proj-a", branch="other")

    assert unmet.reason.startswith(f"B1 is a stage of {ROUND} in proj-a with no open or "
                                   "finished build")
    assert unmet.fix == commissioning.with_kind(
        f"moxi rounds commission {ROUND} B1 --builder coder",
        states.fold(log.read_round(path)), settings=own.load())
    assert finished.OPTION not in unmet.fix


def test_declaring_a_second_stage_in_a_repo_with_a_build_is_refused(repo, opened):
    opened(stages=())
    declare(repo="proj-a", branch="work")

    [unmet] = refused_declaring(repo="proj-a", branch="other")

    assert unmet.reason.startswith("B1 has a build in proj-a that is open or finished")


def test_a_question_on_every_stage_holds_the_stage_declaring_would_make(repo, opened):
    path = opened(stages=())
    ask_on(path, "all")
    before = path.read_bytes()

    [unmet] = refused_declaring(repo="proj-a", branch="work")

    assert unmet.reason == ("Q1 holds every stage, so it holds B1 the moment commission "
                            "declares it: Which name?")
    for way in (f"moxi rounds rule {ROUND} Q1 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR",
                "withdraw:Q1", "park:Q1 --until WHAT", "narrow:Q1=LIST|none"):
        assert way in unmet.fix
    assert path.read_bytes() == before


def test_a_question_narrowed_off_the_stage_lets_it_be_declared(repo, opened):
    path = opened(stages=())
    ask_on(path, ["B5"])

    assert declare(repo="proj-a", branch="work").stage == "B1"


def test_a_rerun_of_a_stopped_declaring_commission_declares_one_stage(
        repo, opened, monkeypatch):
    path = opened(stages=())
    real = _stop_before_the_append(monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        declare(repo="proj-a", branch="work")
    monkeypatch.setattr(write, "_append", real)

    made = declare(repo="proj-a", branch="work")

    assert made.adopted and made.stage == "B1"
    assert [one["id"] for one in events(path, "stage.declared")] == ["B1"]
    assert len(events(path, "build.commissioned")) == 1


@pytest.mark.parametrize("given, said", [
    ({"stage_id": "B1", "repo": "proj-a"}, "declare a stage of their own"),
    ({"repo": "proj-a"}, "needs both the repo and the branch"),
    ({"repo": "proj-a", "branch": "work", "slices": [("1 a", "x", 5)]}, "no slice id"),
    ({"repo": "proj-a", "branch": "work", "slices": [("1a", "x", 5), ("1a", "y", 5)]},
     "given twice"),
    ({"repo": "proj-a", "branch": "work", "slices": [("1a", " ", 5)]}, "says nothing"),
    ({"repo": "proj-a", "branch": "work", "slices": [("1a", "x", 0)]}, "whole number"),
    ({"stage_id": "B1", "render_pages": ["rounds"]}, "--render-page and --system declare a stage"),
    ({"repo": "proj-a", "branch": "work", "render_pages": ["two words"]},
     "is not <module> or <module>:<route>"),
    ({"repo": "proj-a", "branch": "work", "render_pages": ["rounds", "rounds"]},
     "the render page rounds is given twice"),
    ({"stage_id": "B1", "systems": ["macos"]}, "--system declare a stage"),
    ({"repo": "proj-a", "branch": "work", "systems": ["linux"]},
     "the system is 'linux', which is not macos or windows"),
    ({"repo": "proj-a", "branch": "work", "systems": ["macos", "macos"]},
     "the system macos is given twice"),
])
def test_a_form_that_mixes_or_lacks_what_declaring_needs_is_bad_arguments(
        repo, opened, given, said):
    path = opened(stages=())
    before = path.read_bytes()

    with pytest.raises(BadArgument) as caught:
        commissioning.commission(ROUND, builder="coder", by="planner", **given)

    assert said in caught.value.reason
    assert path.read_bytes() == before


def test_a_stage_declared_at_commission_keeps_the_render_pages_given(repo, opened):
    path = opened(stages=())

    assert run(ROUND, "--repo", "proj-a", "--branch", "work", "--builder", "coder", "--kind", "work",
               "--render-page", "rounds", "--render-page", "rounds:proj-a/a-round") == 0

    [declared] = events(path, "stage.declared")
    assert declared["render_pages"] == ["rounds", "rounds:proj-a/a-round"]
    [stage] = states.fold(log.read(path)).stages
    assert stage.render_pages == ("rounds", "rounds:proj-a/a-round")


def test_a_stage_declared_at_commission_with_no_page_records_none(repo, opened):
    path = opened(stages=())

    declare(repo="proj-a", branch="work")

    [declared] = events(path, "stage.declared")
    assert "render_pages" not in declared
    assert states.fold(log.read(path)).stages[0].render_pages == ()


def test_the_render_page_flag_is_refused_with_a_stage_of_the_plan(repo, opened, capsys):
    path = opened()
    before = path.read_bytes()

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work", "--render-page", "rounds") == 2

    assert "--render-page and --system declare a stage of their own" in capsys.readouterr().err
    assert path.read_bytes() == before


#: The push clause of the target systems line, in a repo whose `ci` names a `full_ref`.
PUSH = ("; before finish your lead pushes your checked tip to ci-full/<B12>-work, <B12> "
        "its merge-base's first 12 hex digits; moxi rounds check prints the commands")


def target_line(made) -> list[str]:
    return [one for one in made.block.lines if one.startswith("target systems:")]


def test_a_stage_declared_at_commission_keeps_the_systems_given(
        repo, opened, capsys, systems_readable):  # noqa: F811 -- a fixture
    path = opened(stages=())

    assert run(ROUND, "--repo", "proj-a", "--branch", "work", "--builder", "coder", "--kind", "work",
               "--system", "macos", "--system", "windows") == 0

    [declared] = events(path, "stage.declared")
    assert declared["systems"] == ["macos", "windows"]
    [stage] = states.fold(log.read(path)).stages
    assert stage.systems == ("macos", "windows")
    assert ("target systems: macos: prove the fix with moxi remote run; windows: prove "
            "the fix with moxi remote run" + PUSH) in capsys.readouterr().out.splitlines()


def test_a_stage_declared_at_commission_with_no_system_records_none(repo, opened):
    path = opened(stages=())

    made = declare(repo="proj-a", branch="work")

    [declared] = events(path, "stage.declared")
    assert "systems" not in declared
    assert states.fold(log.read(path)).stages[0].systems == ()
    assert target_line(made) == []


def test_the_target_systems_line_names_the_first_test_machine_of_each_system(
        repo, opened, machines_record, systems_readable):  # noqa: F811 -- a fixture
    machines_record.add("mac-old", os="macos")
    machines_record.add("mac-away", os="macos", reach="none", roles=["test"])
    machines_record.add("mac-box", os="macos", roles=["test"])
    machines_record.add("mac-two", os="macos", roles=["test"])
    machines_record.add("win-box", os="windows", roles=["gpu"])
    opened(stages=())

    made = declare(repo="proj-a", branch="work", systems=["windows", "macos"])

    assert target_line(made) == [
        "target systems: windows: prove the fix with moxi remote run; macos: prove the "
        "fix on mac-box with moxi remote run" + PUSH]


def test_the_target_systems_line_names_no_machine_without_machines(
        repo, opened, machines_absent, systems_readable):  # noqa: F811 -- a fixture
    opened(stages=())

    made = declare(repo="proj-a", branch="work", systems=["macos"])

    assert target_line(made) == [
        "target systems: macos: prove the fix with moxi remote run" + PUSH]


def test_the_target_systems_line_names_no_machine_from_a_record_that_cant_be_read(
        repo, opened, machines_record, systems_readable):  # noqa: F811 -- a fixture
    machines_record.write_text("[machines.mac-box\n")
    opened(stages=())

    made = declare(repo="proj-a", branch="work", systems=["macos"])

    assert target_line(made) == [
        "target systems: macos: prove the fix with moxi remote run" + PUSH]


def test_the_system_flag_is_refused_with_a_stage_of_the_plan(repo, opened, capsys):
    path = opened()
    before = path.read_bytes()

    assert run(ROUND, "B1", "--builder", "coder", "--kind", "work", "--system", "macos") == 2

    assert "--system declare a stage of their own" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_each_slice_needs_its_minutes(repo, opened, capsys):
    opened(stages=())

    assert run(ROUND, "--repo", "proj-a", "--branch", "work", "--builder", "coder", "--kind", "work",
               "--slice", "1a=the log") == 2

    assert "each slice has its minutes" in capsys.readouterr().err


# -- a stage commissioned again after a drop ---------------------------------------------

def test_a_dropped_build_s_stage_is_commissioned_again_under_its_id(repo, opened):
    path = opened()
    first = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    drop_build(path)

    # The dropped build's worktree was kept, and its place is used once it is gone.
    [reason] = refused()
    assert f"{first.worktree} holds the worktree of the build {first.build}" in reason
    repo.git("worktree", "remove", "--force", str(first.worktree))
    [reason] = refused()
    assert "the branch work is in proj-a already" in reason

    again = commissioning.commission(ROUND, "B1", builder="coder", by="planner",
                                     existing=True)

    assert again.build != first.build and again.stage == "B1"
    assert [one["build"] for one in events(path, "build.commissioned")] == [
        first.build, again.build]
    assert by_branch.find(again.worktree, verb="next").stage == "B1"


def test_a_dropped_build_s_stage_meets_the_hold_again_at_commission(repo, opened):
    path = opened()
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    ask_on(path, ["B1"])
    drop_build(path)
    repo.git("worktree", "remove", "--force",
             str(places.worktree_place({"worktree_dir": None}, "proj-a", "work")))
    repo.git("branch", "-D", "work")

    assert refused() == ["Q1 holds B1: Which name?"]
