"""Interface 2 reads: `queue_work()` (only steps `next` reports ready) and
`step_launch(name, step, stage=None)` (reusing `next`'s reads and tier, with `work`)."""

from __future__ import annotations

import hashlib
import json
import shlex
import sys
from pathlib import Path

import design_kit
import pytest
from moxi import modules
from test_check_slots import refuse_holder_reads
from test_queue_read import Launcher, stand_in
from test_queue_read import job as queue_job

from moxi_rounds import (api, check_line, checking, commissioning, dropping, freezing,
                         leads, log, opening, paths, places, ruling, step_launch,
                         step_workers, verdicts)
from moxi_rounds.errors import BadArgument, NoRound, Refused

ROUND = "proj-a/a-round"
CHECK_OK = [sys.executable, "-c", "pass"]


@pytest.fixture
def project_env(git_repo, tmp_path, write_config, capsys):
    """`proj-a` rooted at `git_repo` with models configured (table + single string) and a
    passing repo check. Returns `(git_repo, notes_dir)`.

    The repo's own config turns git's auto-maintenance and auto-gc off, so no commit,
    here or in a worktree of it, starts background git work that writes under `.git`
    while a test compares the folder before and after."""
    from moxi import cli

    git_repo.git("config", "maintenance.auto", "false")
    git_repo.git("config", "gc.auto", "0")
    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    notes_dir = tmp_path / "notes"
    assert cli.main(["projects", "set", "proj-a", "--notes-root", str(notes_dir)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--lead", "proj-lead"]) == 0
    configure(write_config)
    capsys.readouterr()
    return git_repo, notes_dir


def configure(write_config, *check: str, more: str = "") -> None:
    """Write the models and `proj-a`'s check table, with `check`'s keys added to the
    table, and `more` after it."""
    table = ", ".join([f"command = {json.dumps(shlex.join(CHECK_OK))}", *check])
    write_config(
        '[models]\n'
        'first = { claude = "claude-first", codex = "codex-first" }\n'
        'second = { claude = "claude-second", codex = "codex-second" }\n'
        'third = "model-three"\n'
        '[projects.proj-a]\n'
        f'check = {{ {table} }}\n'
        f'{more}'
    )


def write_brief(round_dir: Path, *keys: str, name: str = "brief.md") -> Path:
    path = round_dir / name
    block = ("\n```toml rounds\n" + "\n".join(keys) + "\n```\n") if keys else ""
    path.write_text(f"# Brief\n\nInstructions.{block}\n", encoding="utf-8")
    return path


def write_design(round_dir: Path, *stages_toml: str) -> Path:
    path = round_dir / "design.md"
    path.write_text(
        design_kit.with_rows("# Design\n\n```toml rounds\n" + "\n".join(stages_toml)
                             + "\n```\n"),
        encoding="utf-8")
    return path


def snapshot(tmp_path: Path) -> dict:
    return {str(p): (p.read_bytes(), p.stat().st_mtime_ns)
            for root_dir in {tmp_path, Path.home(), paths.data_dir(), paths.state_dir()}
            if root_dir.exists()
            for p in sorted(root_dir.rglob("*")) if p.is_file()}


def test_the_project_s_repo_turns_git_s_background_work_off(project_env):
    git_repo, _notes_dir = project_env

    assert git_repo.git("config", "--local", "--get", "maintenance.auto") == "false"
    assert git_repo.git("config", "--local", "--get", "gc.auto") == "0"


# -- module interface --------------------------------------------------------------------

def test_rounds_announces_interfaces_1_and_2_with_queue_work_and_step_launch():
    found1 = modules.load("rounds", interface=1)
    found2 = modules.load("rounds", interface=2)
    assert found1.ok and found2.ok
    assert found2.api.queue_work is api.queue_work
    assert found2.api.step_launch is api.step_launch


def test_rounds_announces_interface_4_with_check_due():
    found = modules.load("rounds", interface=4)
    assert found.ok
    assert found.api.check_due is api.check_due


def test_rounds_announces_interface_12_with_check_due_beside_4_10_and_11():
    found = modules.load("rounds", interface=12)
    assert found.ok
    assert found.api.check_due is api.check_due
    for iface in (4, 10, 11):
        assert modules.load("rounds", interface=iface).ok


def test_rounds_announces_interface_13_with_next_line_beside_10_and_12():
    found = modules.load("rounds", interface=13)
    assert found.ok
    assert found.api.next_line is api.next_line
    for iface in (10, 12):
        assert modules.load("rounds", interface=iface).ok


def test_rounds_announces_interface_14_with_drive_due():
    found = modules.load("rounds", interface=14)
    assert found.ok
    assert found.api.drive_due is api.drive_due
    assert not modules.load("rounds", interface=15).ok


# -- queue_work() ------------------------------------------------------------------------

def test_queue_work_lists_only_steps_next_reports_ready_with_no_waits(
        project_env, tmp_path, capsys):
    git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a fix round", by="planner", flow="fix")
    round_dir = notes_dir / "rounds" / "a-round"
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    b_brief = write_brief(round_dir, 'stage = "B1"', name="b1.md")
    vb_brief = write_brief(round_dir, 'stage = "B1"', 'verify = "build"', name="vb1.md")
    b_sha = hashlib.sha256(b_brief.read_bytes()).hexdigest()
    vb_sha = hashlib.sha256(vb_brief.read_bytes()).hexdigest()

    step_workers.mark(ROUND, "build", stage="B1", queued=True, brief=b_brief,
                      harness="claude,codex", by="planner")
    step_workers.mark(ROUND, "verify-build", stage="B1", queued=True, brief=vb_brief,
                      harness="claude", by="planner")
    capsys.readouterr()

    # Right after commission: `build` is ready, `verify-build` is NOT (build has no work
    # and check hasn't run).
    before = snapshot(tmp_path)
    work = api.queue_work()
    assert snapshot(tmp_path) == before
    assert work == [{
        "round": ROUND, "stage": "B1", "step": "build", "role": "builder",
        "brief": str(b_brief), "brief_sha256": b_sha, "harness": "claude,codex"}]

    # Commit work on B1's branch: `build` is now done, `check` is ready, and
    # `verify-build` is still behind `check` in `next`'s groups.
    (made.worktree / "work.txt").write_text("hello\n", encoding="utf-8")
    git_repo.git("-C", str(made.worktree), "add", "work.txt")
    git_repo.git("-C", str(made.worktree), "commit", "-m", "work")
    assert api.queue_work() == []

    # Run `check`: now `verify-build` is the stage's ready step in `next`!
    checking.check(ROUND, "B1", by="coder")
    assert api.queue_work() == [{
        "round": ROUND, "stage": "B1", "step": "verify-build", "role": "checker",
        "brief": str(vb_brief), "brief_sha256": vb_sha, "harness": "claude"}]

    # Switching `verify-build` to a named worker removes it from `queue_work()`.
    step_workers.mark(ROUND, "verify-build", stage="B1", worker="checker-1",
                      by="planner")
    assert api.queue_work() == []


def test_queue_work_gates_round_own_steps_on_next_readiness(project_env, capsys):
    _git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a full round", by="planner", flow="full")
    round_dir = notes_dir / "rounds" / "a-round"
    d_brief = write_brief(round_dir, name="design-brief.md")
    vd_brief = write_brief(round_dir, name="vd-brief.md")
    d_sha = hashlib.sha256(d_brief.read_bytes()).hexdigest()
    vd_sha = hashlib.sha256(vd_brief.read_bytes()).hexdigest()

    step_workers.mark(ROUND, "design", queued=True, brief=d_brief, by="planner")
    step_workers.mark(ROUND, "verify-design", queued=True, brief=vd_brief,
                      harness="claude", by="planner")
    capsys.readouterr()

    # Before freezing v1: `design` is ready, `verify-design` waits for a frozen design.
    assert api.queue_work() == [{
        "round": ROUND, "stage": None, "step": "design", "role": "lead",
        "brief": str(d_brief), "brief_sha256": d_sha, "harness": None}]

    # Freeze v1: `design` is done, `verify-design` is ready!
    write_design(round_dir, '[[stage]]\nid = "B1"\nrepo = "proj-a"\nbranch = "work"\n'
                            'done_when = "tests"\n')
    freezing.freeze(ROUND, by="planner")
    assert api.queue_work() == [{
        "round": ROUND, "stage": None, "step": "verify-design", "role": "checker",
        "brief": str(vd_brief), "brief_sha256": vd_sha, "harness": "claude"}]

    # Dropped round produces no work.
    dropping.drop(ROUND, by="lead", record="comms:1234567", run_by="planner")
    assert api.queue_work() == []


def test_queue_work_reads_the_queue_once_for_every_round_and_not_at_all_with_none_queued(
        project_env, capsys, monkeypatch):
    _git_repo, notes_dir = project_env
    launcher = stand_in(monkeypatch)
    for slug in ("one", "two", "three"):
        opening.open_round(f"proj-a/{slug}", description="a full round", by="planner",
                           flow="full")
    capsys.readouterr()

    assert api.queue_work() == []
    assert launcher.asked == []

    for slug in ("one", "two", "three"):
        brief = write_brief(notes_dir / "rounds" / slug, name="design-brief.md")
        step_workers.mark(f"proj-a/{slug}", "design", queued=True, brief=brief,
                          by="planner")
    capsys.readouterr()

    assert [row["round"] for row in api.queue_work()] == [
        "proj-a/one", "proj-a/three", "proj-a/two"]
    assert len(launcher.asked) == 1


def test_queue_work_still_gives_a_step_whose_own_job_is_open(project_env, capsys,
                                                             monkeypatch):
    _git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a full round", by="planner", flow="full")
    brief = write_brief(notes_dir / "rounds" / "a-round", name="design-brief.md")
    step_workers.mark(ROUND, "design", queued=True, brief=brief, by="planner")
    capsys.readouterr()
    stand_in(monkeypatch, Launcher([queue_job("d-1", "waiting", name=ROUND, stage=None,
                                              step="design")]))

    assert [(row["step"], row["stage"]) for row in api.queue_work()] == [("design", None)]


def test_a_queued_re_check_is_given_after_a_fix_commit_and_not_while_a_fix_job_is_open(
        checked_build, git_repo, project_env, capsys, monkeypatch):
    path, worktree, tip = checked_build
    _git_repo, notes_dir = project_env
    brief = write_brief(notes_dir / "rounds" / "a-round", 'stage = "B1"',
                        'verify = "build"', name="vb1.md")
    step_workers.mark(ROUND, "verify-build", stage="B1", queued=True, brief=brief,
                      harness="claude", by="planner")
    verdict_at(path, tip, git_repo.rev("main"), "fold-first", [
        {"id": "L" + "1", "severity": "major", "state": "open", "text": "a fault"}])
    work = type(git_repo)(worktree)
    work.commit("work.txt", "fixed work")
    capsys.readouterr()
    launcher = stand_in(monkeypatch)

    assert [(row["step"], row["stage"]) for row in api.queue_work()] == [
        ("verify-build", "B1")]

    launcher.jobs = [queue_job("fix-1", "running", name=ROUND, step="fix")]
    assert api.queue_work() == []

    launcher.jobs = [queue_job("fix-1", "failed", name=ROUND, step="fix",
                               ended_at="2026-01-01T00:00:00Z")]
    assert [(row["step"], row["stage"]) for row in api.queue_work()] == [
        ("verify-build", "B1")]


def test_queue_work_with_a_queue_that_can_t_be_read_answers_as_without_one(
        checked_build, git_repo, project_env, capsys, monkeypatch):
    path, worktree, tip = checked_build
    _git_repo, notes_dir = project_env
    brief = write_brief(notes_dir / "rounds" / "a-round", 'stage = "B1"', name="c1.md")
    step_workers.mark(ROUND, "check", stage="B1", queued=True, brief=brief, by="planner")
    capsys.readouterr()

    stand_in(monkeypatch, installed=False)
    absent = api.queue_work()
    stand_in(monkeypatch, Launcher(fails=OSError("busy")))

    assert api.queue_work() == absent
    assert [(row["step"], row["stage"]) for row in absent] == [("check", "B1")]


# -- step_launch() -----------------------------------------------------------------------

def test_step_launch_for_stage_steps_reuses_next_reads_tier_and_work_mapping(
        project_env, tmp_path, capsys):
    git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a full round", by="planner", flow="full")
    round_dir = notes_dir / "rounds" / "a-round"
    write_design(round_dir, '[[stage]]\nid = "B1"\nrepo = "proj-a"\nbranch = "work"\n'
                            'done_when = "tests"\n')
    freezing.freeze(ROUND, by="planner")
    # Record a publishable design verdict so B1 can be commissioned.
    vd_report = round_dir / "verify-design-v1.md"
    vd_report.write_text(
        '# Report\n\n```toml rounds\nkind = "design"\ndesign = 1\npass = "full"\n'
        'verdict = "publishable"\nmodel = "claude-second"\nby = "checker"\n'
        'exists = "searched"\n```\n',
        encoding="utf-8")
    verdicts.record(ROUND, vd_report, by="checker")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    capsys.readouterr()

    # Check read-only invariant and `build` step launch facts (project lead fallback).
    before = snapshot(tmp_path)
    build_info = api.step_launch(ROUND, "build", "B1")
    assert snapshot(tmp_path) == before
    assert build_info == {
        "round": ROUND, "stage": "B1", "step": "build",
        "cwd": str(made.worktree), "branch": "work",
        "tier": "second",
        "models": {"claude": "claude-second", "codex": "codex-second"},
        "default_model": None,
        "role": "builder", "lead": "proj-lead", "work": "build"}

    # Round's own lead overrides project lead.
    leads.mark(ROUND, "round-lead", by="planner")
    check_info = api.step_launch(ROUND, "check", "B1")
    assert (check_info["work"], check_info["role"], check_info["lead"]) == (
        "check", "builder", "round-lead")

    finish_info = api.step_launch(ROUND, "finish", "B1")
    assert (finish_info["work"], finish_info["role"]) == ("finish", "builder")

    # Commit work so verify-build has a head to verify.
    (made.worktree / "a.txt").write_text("hi\n", encoding="utf-8")
    git_repo.git("-C", str(made.worktree), "add", "a.txt")
    git_repo.git("-C", str(made.worktree), "commit", "-m", "add a")
    tip = git_repo.rev("work")

    # First verify-build pass: work = "check", tier = "second".
    first_vb = api.step_launch(ROUND, "verify-build", "B1")
    assert (first_vb["work"], first_vb["tier"], first_vb["models"],
            first_vb["default_model"], first_vb["role"]) == (
        "check", "second", {"claude": "claude-second", "codex": "codex-second"},
        None, "checker")

    # After a fold-first build verdict: re-check -> work = "recheck", tier = "third"
    # (single-string tier in config -> default_model).
    vb_report = round_dir / "verify-b1.md"
    vb_report.write_text(
        f'# Report\n\n```toml rounds\nkind = "build"\nswitches = "none"\nstage = "B1"\nhead = "{tip}"\n'
        'pass = "full"\nverdict = "fold-first"\nmodel = "claude-second"\n'
        'by = "checker"\n```\n', encoding="utf-8")
    verdicts.record(ROUND, vb_report, by="checker")

    recheck_vb = api.step_launch(ROUND, "verify-build", "B1")
    assert (recheck_vb["work"], recheck_vb["tier"], recheck_vb["models"],
            recheck_vb["default_model"]) == ("recheck", "third", {}, "model-three")


def test_step_launch_for_round_own_steps_uses_round_dir_and_tracks_design_recheck(
        project_env, capsys):
    _git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a full round", by="planner", flow="full")
    round_dir = notes_dir / "rounds" / "a-round"
    capsys.readouterr()

    design_info = api.step_launch(ROUND, "design")
    assert design_info == {
        "round": ROUND, "stage": None, "step": "design",
        "cwd": str(round_dir), "branch": None,
        "tier": "second",
        "models": {"claude": "claude-second", "codex": "codex-second"},
        "default_model": None,
        "role": "lead", "lead": "proj-lead", "work": "draft"}

    retro_info = api.step_launch(ROUND, "retro")
    assert (retro_info["cwd"], retro_info["branch"], retro_info["work"],
            retro_info["tier"], retro_info["default_model"], retro_info["role"]) == (
        str(round_dir), None, "retro", "third", "model-three", "worker")

    # Freeze v1: first verify-design pass is `check` at `second` tier.
    write_design(round_dir, '[[stage]]\nid = "B1"\nrepo = "proj-a"\nbranch = "work"\n'
                            'done_when = "tests"\n')
    freezing.freeze(ROUND, by="planner")
    vd_first = api.step_launch(ROUND, "verify-design")
    assert (vd_first["work"], vd_first["tier"], vd_first["cwd"], vd_first["branch"]) == (
        "check", "second", str(round_dir), None)

    # Record a fold-first verdict on v1 and freeze v2: re-check is `recheck` at `third`.
    report = round_dir / "verify-v1.md"
    report.write_text(
        '# Report\n\n```toml rounds\nkind = "design"\ndesign = 1\npass = "full"\n'
        'verdict = "fold-first"\nmodel = "claude-second"\nby = "checker"\n'
        'exists = "searched"\n```\n', encoding="utf-8")
    verdicts.record(ROUND, report, by="checker")
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
        '# Design v2\n\n```toml rounds\n[[stage]]\nid = "B1"\nrepo = "proj-a"\n'
        'branch = "work"\ndone_when = "tests"\n```\n')), encoding="utf-8")
    freezing.freeze(ROUND, by="planner")

    vd_recheck = api.step_launch(ROUND, "verify-design")
    assert (vd_recheck["work"], vd_recheck["tier"], vd_recheck["default_model"]) == (
        "recheck", "third", "model-three")


def test_step_launch_refuses_unknown_round_step_stage_and_uncommissioned_build(
        project_env, capsys):
    _git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a fix round", by="planner", flow="fix")
    round_dir = notes_dir / "rounds" / "a-round"
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    capsys.readouterr()

    with pytest.raises(NoRound):
        api.step_launch("proj-a/no-such-round", "build", "B1")
    with pytest.raises(BadArgument):
        api.step_launch(ROUND, "", "B1")
    with pytest.raises(BadArgument):
        api.step_launch(ROUND, "build", "not-a-stage")
    with pytest.raises(Refused, match="not a step"):
        api.step_launch(ROUND, "verify-design")
    with pytest.raises(Refused, match="needs a stage"):
        api.step_launch(ROUND, "build")
    with pytest.raises(Refused, match="not commissioned"):
        api.step_launch(ROUND, "build", "B1")
    with pytest.raises(Refused, match="takes no stage"):
        api.step_launch(ROUND, "ratify", "B1")


# -- check_due() -------------------------------------------------------------------------

@pytest.fixture
def checked_build(project_env, tmp_path, capsys):
    """The round in the `fix` flow with B1 commissioned on `work` and one commit made on
    it, so its check is due. Returns `(round log, worktree, tip)`."""
    git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a fix round", by="planner", flow="fix")
    path = log.round_log(notes_dir / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    (made.worktree / "work.txt").write_text("work\n", encoding="utf-8")
    git_repo.git("-C", str(made.worktree), "add", "work.txt")
    git_repo.git("-C", str(made.worktree), "commit", "-m", "work")
    capsys.readouterr()
    return path, made.worktree, git_repo.rev("work")


def ran_at(path: Path, tip: str, exit_code: int | None, output: Path) -> dict:
    """Record a run of the check of B1 at `tip`, as a check run elsewhere would."""
    return log.append(path, "check.ran", {
        "stage": "B1", "step": "check", "commit": tip, "merge_base": tip,
        "argv": CHECK_OK, "exit_code": exit_code, "duration_s": 0.1,
        "output": places.contract_home(str(output))}, by="coder")


def reason_of(found: dict) -> tuple:
    return found["due"], found["reason"]


def test_check_due_reads_due_with_the_worktree_the_lead_and_the_tip_and_writes_nothing(
        checked_build, tmp_path):
    _path, worktree, tip = checked_build
    before = snapshot(tmp_path)

    found = api.check_due(ROUND, "B1")

    assert snapshot(tmp_path) == before
    assert found == {"round": ROUND, "stage": "B1", "due": True, "reason": None,
                     "detail": None, "cwd": str(worktree), "lead": "proj-lead",
                     "tip": tip, "run": None, "early": False}


def test_check_due_names_its_reasons_in_their_order():
    assert step_launch.DUE_REASONS == (
        "build-ended", "check-passed-at-tip", "check-failed-at-tip", "check-not-ready",
        "check-in-line", "check-on-lane", "check-in-cloud", "check-driven",
        "check-step-owned", "check-waits-verdict")
    assert step_launch.ELSEWHERE_REASONS == (
        "check-in-line", "check-on-lane", "check-in-cloud", "check-driven")


def test_check_due_reads_build_ended_for_a_stage_with_no_open_build(project_env, capsys):
    _git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a fix round", by="planner", flow="fix")
    log.append(log.round_log(notes_dir / "rounds" / "a-round"), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    capsys.readouterr()

    found = api.check_due(ROUND, "B1")

    assert reason_of(found) == (False, "build-ended")
    assert "never commissioned" in found["detail"]
    assert (found["cwd"], found["tip"], found["run"], found["lead"]) == (
        None, None, None, "proj-lead")


def test_check_due_reads_a_pass_at_the_tip_with_its_run(checked_build):
    path, worktree, tip = checked_build
    done = checking.check(ROUND, "B1", by="coder")

    found = api.check_due(ROUND, "B1")

    assert reason_of(found) == (False, "check-passed-at-tip")
    assert found["run"] == {"n": done.event["n"], "exit": 0, "log": str(done.output)}
    assert (found["cwd"], found["tip"]) == (str(worktree), tip)
    assert tip[:12] in found["detail"]


def test_check_due_reads_a_failed_run_at_the_tip_with_its_exit_and_log(
        checked_build, tmp_path):
    path, _worktree, tip = checked_build
    output = tmp_path / "check-1.log"
    first = ran_at(path, tip, 1, output)
    newest = ran_at(path, tip, 4, output)

    found = api.check_due(ROUND, "B1")

    assert reason_of(found) == (False, "check-failed-at-tip")
    assert found["run"] == {"n": newest["n"], "exit": 4, "log": str(output)}
    assert newest["n"] > first["n"] and "exit 4" in found["detail"]

    # The newest whole check at the tip decides, whatever ran before it there.
    ran_at(path, tip, 0, output)
    assert reason_of(api.check_due(ROUND, "B1")) == (False, "check-passed-at-tip")
    ran_at(path, tip, 1, output)
    assert reason_of(api.check_due(ROUND, "B1")) == (False, "check-failed-at-tip")


def test_a_run_at_an_older_commit_leaves_the_check_due(checked_build, tmp_path):
    path, _worktree, _tip = checked_build
    ran_at(path, "0" * 40, 1, tmp_path / "check-1.log")

    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)


def test_check_due_reads_not_ready_while_next_holds_the_check_step(checked_build):
    _path, worktree, _tip = checked_build
    (worktree / "left.txt").write_text("not committed\n", encoding="utf-8")

    found = api.check_due(ROUND, "B1")

    assert reason_of(found) == (False, "check-not-ready")
    assert found["detail"].startswith("the check step of B1 is waiting: ")


def test_check_due_reads_in_line_for_a_waiting_ticket_or_a_held_place_of_the_stage(
        checked_build):
    lock = checking.lock_file()
    other = check_line.take(lock, {**check_line.me(), "round": ROUND, "stage": "B2",
                                   "step": "check"})
    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)

    ticket = check_line.take(lock, {**check_line.me(), "round": ROUND, "stage": "B1",
                                    "step": "check"})
    found = api.check_due(ROUND, "B1")
    assert reason_of(found) == (False, "check-in-line")
    assert "waits in the machine's check line" in found["detail"]
    check_line.leave(lock, ticket)
    check_line.leave(lock, other)
    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)

    check_line.write_holder(lock, {**check_line.me(), "round": ROUND, "stage": "B1",
                                   "step": "check", "check_lock": 1})
    try:
        found = api.check_due(ROUND, "B1")
    finally:
        check_line.remove_holder(lock)
    assert reason_of(found) == (False, "check-in-line")
    assert "holds place 1" in found["detail"]


def test_on_windows_check_due_reads_in_line_when_the_holders_first_read_is_refused(
        checked_build, monkeypatch):
    lock = checking.lock_file()
    check_line.write_holder(lock, {**check_line.me(), "round": ROUND, "stage": "B1",
                                   "step": "check", "check_lock": 1})
    opens = refuse_holder_reads(monkeypatch, lock, 1, windows=True)
    try:
        found = api.check_due(ROUND, "B1")
        assert len(opens) == 2
    finally:
        check_line.remove_holder(lock)
    assert reason_of(found) == (False, "check-in-line")
    assert "holds place 1" in found["detail"]


def test_check_due_reads_owned_for_a_check_step_with_a_worker_record(checked_build):
    step_workers.mark(ROUND, "check", stage="B1", worker="checker-1", by="planner")

    found = api.check_due(ROUND, "B1")

    assert reason_of(found) == (False, "check-step-owned")
    assert found["detail"] == "the check step of B1 is held by checker-1"


def _away(lock: Path, stage: str, *, alive: bool = True) -> Path:
    """An away record of a check of `stage` placed on the lane `lane-1`, as a placed
    ticket leaves it; its waiter this process, or one that is gone."""
    away = check_line.line_dir(lock) / f"{'a' * 32}.away"
    away.parent.mkdir(parents=True, exist_ok=True)
    who = check_line.me() if alive else {"pid": check_line.me()["pid"], "created": 1.0}
    away.write_text(json.dumps({**who, "round": ROUND, "stage": stage, "step": "check",
                                "accepted_lane": "lane-1"}), encoding="utf-8")
    return away


def test_check_due_reads_on_lane_for_a_check_placed_on_a_lane_while_its_waiter_lives(
        checked_build):
    lock = checking.lock_file()
    away = _away(lock, "B2")
    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)

    away.unlink()
    away = _away(lock, "B1")
    found = api.check_due(ROUND, "B1")
    assert reason_of(found) == (False, "check-on-lane")
    assert found["detail"] == "a check of B1 was placed on the lane lane-1"

    # The lane gave no result and its waiter ended: the check is due again.
    away.unlink()
    _away(lock, "B1", alive=False)
    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)


def _requested(path: Path, tip: str, *, at: str | None = None, branch: str = "cc-b1"
               ) -> dict:
    return log.append(path, "check.requested", {
        "stage": "B1", "commit": tip, "merge_base": tip, "branch": branch}, by="coder",
        at=at)


def _sending(path: Path, tip: str, *, at: str | None = None, branch: str = "cc-b1"
             ) -> dict:
    return log.append(path, "check.sending", {
        "stage": "B1", "commit": tip, "merge_base": tip, "branch": branch,
        "push_commit": "c" * 40}, by="coder", at=at)


def _sent(path: Path, tip: str, outcome: str, *, branch: str = "cc-b1") -> dict:
    return log.append(path, "check.sent", {
        "stage": "B1", "commit": tip, "merge_base": tip, "branch": branch,
        "push_commit": "c" * 40, "outcome": outcome}, by="coder")


def _cut(path: Path, tip: str, *, branch: str = "cc-b1") -> dict:
    return log.append(path, "check.unfinished", {
        "stage": "B1", "commit": tip, "merge_base": tip, "branch": branch,
        "result_commit": None, "why": "no result came", "cause": "dead"}, by="coder")


def _stamp_ago(seconds: float) -> str:
    import time

    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - seconds))


def test_check_due_reads_in_cloud_for_a_request_asked_at_the_tip(checked_build):
    path, _worktree, tip = checked_build
    _requested(path, "0" * 40, branch="old")
    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)

    _requested(path, tip)
    found = api.check_due(ROUND, "B1")

    assert reason_of(found) == (False, "check-in-cloud")
    assert f"at its tip {tip[:12]} is asked in a cloud session" in found["detail"]
    assert "waited for up to 4500 s" in found["detail"]


@pytest.mark.parametrize("outcome", [None, "started", "unclear"])
def test_check_due_reads_in_cloud_for_a_request_being_sent_or_sent_with_no_end(
        checked_build, outcome):
    path, _worktree, tip = checked_build
    _requested(path, tip, at=_stamp_ago(9000))
    _sending(path, tip)
    if outcome is not None:
        _sent(path, tip, outcome)

    found = api.check_due(ROUND, "B1")

    assert reason_of(found) == (False, "check-in-cloud")
    how = "being sent" if outcome is None else "sent, with no recorded end"
    assert f"is {how} in a cloud session" in found["detail"]


def test_a_cloud_request_that_ends_with_no_result_leaves_the_check_due(checked_build):
    path, _worktree, tip = checked_build
    _requested(path, tip)
    _sending(path, tip)
    _sent(path, tip, "started")
    assert reason_of(api.check_due(ROUND, "B1")) == (False, "check-in-cloud")

    _cut(path, tip)

    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)


def test_a_cloud_request_is_waited_for_no_longer_than_the_projects_wait(checked_build):
    path, _worktree, tip = checked_build
    # The project sets no wait_s, so a session is waited for 4500 s.
    _requested(path, tip, at=_stamp_ago(4600))
    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)

    # A send that was refused started nothing; one that was not counts from its own time.
    _sending(path, tip, at=_stamp_ago(4550))
    _sent(path, tip, "refused")
    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)
    _sending(path, tip, at=_stamp_ago(300))
    assert reason_of(api.check_due(ROUND, "B1")) == (False, "check-in-cloud")


def test_check_due_reads_driven_while_another_check_holds_the_builds_lock(checked_build):
    from moxi import files

    from moxi_rounds import check_driver

    with files.lock(check_driver.build_lock("proj-a", "a-round", "B2"), timeout_s=0):
        assert reason_of(api.check_due(ROUND, "B1")) == (True, None)
    with files.lock(check_driver.build_lock("proj-a", "a-round", "B1"), timeout_s=0):
        found = api.check_due(ROUND, "B1")
    assert reason_of(found) == (False, "check-driven")
    assert found["detail"].startswith("another check of B1 holds its build's lock")

    # The other check ended, however it ended: the lock is free and the check is due.
    assert reason_of(api.check_due(ROUND, "B1")) == (True, None)


@pytest.mark.parametrize("if_due", [True, False], ids=["if-due", "asked"])
def test_only_a_check_run_with_if_due_takes_its_place_as_one_moxi_started(
        checked_build, monkeypatch, if_due):
    seen: list[dict] = []
    real = check_line.slot

    def slot(path, fields, **figures):
        seen.append(dict(fields))
        return real(path, fields, **figures)

    monkeypatch.setattr(check_line, "slot", slot)
    checking.check(ROUND, "B1", by="coder", if_due=if_due)

    assert [one.get(check_line.SELF_STARTED) for one in seen] == [
        True if if_due else None]


def test_check_due_gives_the_first_reason_that_applies(checked_build, tmp_path):
    path, worktree, tip = checked_build
    step_workers.mark(ROUND, "check", stage="B1", worker="checker-1", by="planner")
    lock = checking.lock_file()
    ticket = check_line.take(lock, {**check_line.me(), "round": ROUND, "stage": "B1",
                                    "step": "check"})
    try:
        assert api.check_due(ROUND, "B1")["reason"] == "check-in-line"
        (worktree / "left.txt").write_text("not committed\n", encoding="utf-8")
        assert api.check_due(ROUND, "B1")["reason"] == "check-not-ready"
        ran_at(path, tip, 2, tmp_path / "check-1.log")
        assert api.check_due(ROUND, "B1")["reason"] == "check-failed-at-tip"
    finally:
        check_line.leave(lock, ticket)


def test_check_due_refuses_bad_arguments_and_unknown_rounds(checked_build):
    with pytest.raises(BadArgument):
        api.check_due("", "B1")
    with pytest.raises(BadArgument):
        api.check_due(ROUND, "not-a-stage")
    with pytest.raises(NoRound):
        api.check_due("proj-a/no-such-round", "B1")


# -- launch_results (interface 10) --------------------------------------------------------

def _logged(round_dir: Path, kind: str, fields: dict, at: str | None = None) -> dict:
    from moxi_rounds import log

    if kind.endswith(".claimed"):
        fields = {"act": "0123456789abcdef", **fields}
    if kind == "build.claimed":
        fields = {"build": "b1", **fields}
    return log.append(log.round_log(round_dir), kind, fields, by="tester", at=at)


def _verdict(round_dir: Path, launch: str | None, **fields) -> dict:
    fields = {"kind": "design", "pass": "re-check", "verdict": "fold-first",
              "report": "r.md", **fields}
    if launch is not None:
        fields["launch"] = launch
    return _logged(round_dir, "verdict.recorded", fields)


@pytest.fixture
def full_round(project_env, capsys):
    _git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a full round", by="planner", flow="full")
    capsys.readouterr()
    return notes_dir / "rounds" / "a-round"


def test_launch_results_reads_a_design_recheck_recorded_under_its_launch(full_round):
    claim = _logged(full_round, "step.claimed", {"step": "verify-design",
                                                 "role": "checker", "launch": "req-1"})
    verdict = _verdict(full_round, "req-1")

    assert api.launch_results(["req-1", "req-none"]) == {"req-1": {
        "round": ROUND, "step": "verify-design", "stage": None,
        "claimed": {"n": claim["n"], "at": claim["at"]},
        "result": {"kind": "design", "pass": "re-check", "verdict": "fold-first",
                   "report": "r.md", "n": verdict["n"], "at": verdict["at"]}}}
    assert "launch_results" in api.__all__
    assert modules.load("rounds", interface=10).api is api


@pytest.mark.parametrize("pass_", ["re-check", "drift"])
def test_launch_results_reads_a_build_recheck_and_a_drift_as_verify_build(
        full_round, pass_):
    _logged(full_round, "build.claimed", {"stage": "B1", "role": "checker",
                                          "launch": "req-2"})
    _verdict(full_round, "req-2", kind="build", stage="B1", verdict="publishable",
             **{"pass": pass_})

    [answer] = api.launch_results(["req-2"]).values()
    assert (answer["step"], answer["stage"], answer["result"]["pass"]) == (
        "verify-build", "B1", pass_)


def test_launch_results_reads_a_retro_after_its_round_closed_only_from_since(
        full_round):
    _logged(full_round, "step.claimed", {"step": "retro", "role": "lead",
                                         "launch": "req-3"})
    _logged(full_round, "verdict.recorded", {"kind": "retro", "report": "retro.md",
                                             "launch": "req-3"})
    _logged(full_round, "round.closed", {"numbers": {}}, at="2026-12-13T10:00:00Z")

    [answer] = api.launch_results(["req-3"], since="2026-12-13T09:00:00Z").values()
    assert (answer["step"], answer["result"]["kind"]) == ("retro", "retro")
    assert api.launch_results(["req-3"], since="2026-12-13T11:00:00Z") == {}


def test_launch_results_holds_no_result_for_what_is_not_its_launchs_step(full_round):
    # A verdict under L for another step than L's claim.
    _logged(full_round, "step.claimed", {"step": "retro", "role": "lead",
                                         "launch": "req-a"})
    _verdict(full_round, "req-a")
    # A verdict carrying no launch, and one carrying another.
    _logged(full_round, "step.claimed", {"step": "verify-design", "role": "checker",
                                         "launch": "req-b"})
    _verdict(full_round, None)
    _verdict(full_round, "req-other")
    # A verdict before the claim.
    _verdict(full_round, "req-c")
    claim = _logged(full_round, "step.claimed", {"step": "verify-design",
                                                 "role": "checker", "launch": "req-c"})

    found = api.launch_results(["req-a", "req-b", "req-c", "req-d"])
    assert sorted(found) == ["req-a", "req-b", "req-c"]
    assert all(one["result"] is None for one in found.values())
    assert found["req-c"]["claimed"] == {"n": claim["n"], "at": claim["at"]}


def test_a_checkers_build_claim_with_no_verdict_reads_verify_build(full_round):
    # The full flow has verify-design before verify-build, both by the checker: a
    # build claim is for the stage's step alone.
    claim = _logged(full_round, "build.claimed", {"stage": "B1", "role": "checker",
                                                  "launch": "req-check"})

    assert api.launch_results(["req-check"]) == {"req-check": {
        "round": ROUND, "step": "verify-build", "stage": "B1",
        "claimed": {"n": claim["n"], "at": claim["at"]}, "result": None}}


def test_a_builders_claim_gets_no_answer(full_round):
    _logged(full_round, "build.claimed", {"stage": "B1", "role": "builder",
                                          "launch": "req-builder"})
    assert api.launch_results(["req-builder"]) == {}


def test_launch_results_answers_a_mark_no_claim_names_by_its_step(full_round):
    _logged(full_round, "step.claimed", {"step": "verify-design", "role": "checker",
                                         "launch": "req-claimed"})
    marks = {f"req-{step}": {"round": ROUND, "stage": "B1" if step.endswith("build")
                           or step in ("build", "check") else None, "step": step}
             for step in ("verify-design", "verify-build", "retro", "build", "check",
                          "design")}
    marks["req-claimed"] = {"round": ROUND, "stage": None, "step": "build"}

    found = api.launch_results(list(marks), steps=marks)

    assert sorted(found) == ["req-claimed", "req-retro", "req-verify-build", "req-verify-design"]
    assert found["req-verify-build"] == {"round": ROUND, "step": "verify-build",
                                       "stage": "B1", "claimed": None, "result": None}
    assert found["req-claimed"]["step"] == "verify-design"
    assert found["req-claimed"]["claimed"] is not None



def test_a_mark_no_claim_names_reads_the_verdict_stamped_with_its_own_id(full_round):
    """A run that recorded its verdict and never claimed its step: the first verdict of
    the mark's round, step and stage stamped with its own id is its result; `claimed`
    stays None."""
    mark = {"round": ROUND, "stage": "B1", "step": "verify-build"}
    build = {"kind": "build", "stage": "B1", "verdict": "publishable"}
    _verdict(full_round, None, **build)
    _verdict(full_round, "req-other", **build)
    _verdict(full_round, "req-mine", **{**build, "stage": "B2"})
    _verdict(full_round, "req-mine")  # a design verdict: another step
    first = _verdict(full_round, "req-mine", **build)
    _verdict(full_round, "req-mine", **{**build, "verdict": "fold-first"})

    found = api.launch_results(["req-mine"], steps={"req-mine": mark})

    assert found == {"req-mine": {
        "round": ROUND, "step": "verify-build", "stage": "B1",
        "claimed": None,
        "result": {"kind": "build", "pass": "re-check", "verdict": "publishable",
                   "report": "r.md", "n": first["n"], "at": first["at"]}}}


@pytest.mark.parametrize("stamp, step, stage", [
    (None, "verify-build", "B1"), ("req-other", "verify-build", "B1"),
    ("req-mine", "verify-build", "B2"), ("req-mine", "verify-design", None)])
def test_a_mark_no_claim_names_takes_no_verdict_of_another_run_step_or_stage(
        full_round, stamp, step, stage):
    kind = "build" if step == "verify-build" else "design"
    _verdict(full_round, stamp, kind=kind, stage=stage, verdict="publishable")
    mark = {"round": ROUND, "stage": "B1", "step": "verify-build"}

    found = api.launch_results(["req-mine"], steps={"req-mine": mark})

    assert found["req-mine"]["result"] is None and found["req-mine"]["claimed"] is None

def test_launch_results_skips_an_unreadable_round_and_writes_nothing(
        full_round, tmp_path, project_env):
    from moxi_rounds import log

    _logged(full_round, "step.claimed", {"step": "verify-design", "role": "checker",
                                         "launch": "req-9"})
    _verdict(full_round, "req-9")
    broken = full_round.parent / "b-round"
    broken.mkdir()
    log.round_log(broken).write_bytes(b'{"req-9": not json\n')
    before = snapshot(tmp_path)

    found = api.launch_results(["req-9"])

    assert found["req-9"]["result"]["verdict"] == "fold-first"
    assert snapshot(tmp_path) == before


# -- check_due() and the verdict a project waits for ---------------------------------------

#: The pre-check's three command lines, which `precheck_before_verdict` needs; no read of
#: `check_due` runs them.
PRECHECK = tuple(f"{key} = {json.dumps(shlex.join(CHECK_OK))}"
                 for key in ("precheck", "precheck_run", "settings"))
WAITS = (*PRECHECK, "wait_for_verdict = true",
         'precheck_before_verdict = ["static:*", "lint"]')


def verdict_at(path: Path, tip: str, base: str, said: str = "publishable",
               findings=()) -> None:
    """Record a verdict on B1's build at `tip`, as its verifier would."""
    log.append(path, "verdict.recorded", {
        "kind": "build", "verdict": said, "pass": "full", "stage": "B1", "head": tip,
        "merge_base": base, "model": "a-model", "by": "critic", "report": "a-report.md",
        "sha256": "a" * 64, "findings": list(findings)}, by="critic")


def waits_of(found: dict) -> tuple:
    return found["due"], found["reason"], found["early"]


def test_with_parts_named_a_build_with_no_verdict_waits_for_one_early_and_writes_nothing(
        checked_build, write_config, tmp_path):
    _path, worktree, tip = checked_build
    configure(write_config, *WAITS)
    before = snapshot(tmp_path)

    found = api.check_due(ROUND, "B1")

    assert snapshot(tmp_path) == before
    assert waits_of(found) == (False, "check-waits-verdict", True)
    assert found["detail"] == (
        f"the check of B1 waits for a publishable verdict at its tip {tip[:12]}")
    assert (found["cwd"], found["tip"], found["run"], found["lead"]) == (
        str(worktree), tip, None, "proj-lead")


@pytest.mark.parametrize("parts", [(), ("precheck_before_verdict = []",)],
                         ids=["left out", "empty"])
def test_with_no_part_named_a_build_waits_for_its_verdict_with_early_false(
        checked_build, write_config, parts):
    configure(write_config, *PRECHECK, "wait_for_verdict = true", *parts)

    assert waits_of(api.check_due(ROUND, "B1")) == (False, "check-waits-verdict", False)


def test_a_publishable_verdict_at_the_tip_makes_it_due_until_a_new_commit(
        checked_build, project_env, write_config):
    path, worktree, tip = checked_build
    git_repo, _notes_dir = project_env
    configure(write_config, *WAITS)
    verdict_at(path, tip, git_repo.rev("main"))

    found = api.check_due(ROUND, "B1")
    assert waits_of(found) == (True, None, False)
    assert found["detail"] is None

    (worktree / "more.txt").write_text("more\n", encoding="utf-8")
    git_repo.git("-C", str(worktree), "add", "more.txt")
    git_repo.git("-C", str(worktree), "commit", "-m", "more")
    found = api.check_due(ROUND, "B1")
    assert waits_of(found) == (False, "check-waits-verdict", True)
    assert found["tip"] == git_repo.rev("work") != tip


def test_a_flow_with_no_verify_build_step_counts_as_verified(project_env, write_config,
                                                             capsys):
    git_repo, notes_dir = project_env
    configure(write_config, *WAITS, more=(
        '[flows.bare]\n'
        'steps = [{ step = "build", by = "coder" }, { step = "finish", by = "coder" }]\n'))
    opening.open_round(ROUND, description="a bare round", by="planner", flow="bare")
    log.append(log.round_log(notes_dir / "rounds" / "a-round"), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    type(git_repo)(made.worktree).commit("work.txt", "work")
    capsys.readouterr()

    assert waits_of(api.check_due(ROUND, "B1")) == (True, None, False)


def test_a_stage_whose_verify_build_step_is_skipped_counts_as_verified(
        checked_build, write_config):
    configure(write_config, *WAITS)
    ruling.rule(ROUND, item="skip:verify-build:B1", record="comms:12",
                by="planner")

    assert waits_of(api.check_due(ROUND, "B1")) == (True, None, False)


def _never_built(path, worktree, tip, git_repo, tmp_path, taken):
    """A stage declared and never commissioned; the check reads `build-ended`."""
    log.append(path, "stage.declared",
               {"id": "B2", "repo": "proj-a", "branch": "other", "after": []},
               by="planner")
    return "B2"


def _passed(path, worktree, tip, git_repo, tmp_path, taken):
    ran_at(path, tip, 0, tmp_path / "check-1.log")
    return "B1"


def _failed(path, worktree, tip, git_repo, tmp_path, taken):
    ran_at(path, tip, 3, tmp_path / "check-1.log")
    return "B1"


def _uncommitted(path, worktree, tip, git_repo, tmp_path, taken):
    (worktree / "left.txt").write_text("not committed\n", encoding="utf-8")
    return "B1"


def _findings_open(path, worktree, tip, git_repo, tmp_path, taken):
    verdict_at(path, tip, git_repo.rev("main"), "fold-first", [
        {"id": "L" + "1", "severity": "major", "state": "open", "text": "a fault"}])
    return "B1"


def _in_line(path, worktree, tip, git_repo, tmp_path, taken):
    lock = checking.lock_file()
    ticket = check_line.take(lock, {**check_line.me(), "round": ROUND, "stage": "B1",
                                    "step": "check"})
    taken.append(ticket)
    return "B1"


def _owned(path, worktree, tip, git_repo, tmp_path, taken):
    step_workers.mark(ROUND, "check", stage="B1", worker="checker-1", by="planner")
    return "B1"


#: Each reason read before `check-waits-verdict`, with what gives it.
OLDER = {"build-ended": _never_built, "check-passed-at-tip": _passed,
         "check-failed-at-tip": _failed, "check-not-ready": _uncommitted,
         "check-not-ready, findings open": _findings_open, "check-in-line": _in_line,
         "check-step-owned": _owned}


@pytest.mark.parametrize("how", sorted(OLDER))
def test_each_older_reason_wins_over_the_wait_for_a_verdict(
        checked_build, project_env, write_config, tmp_path, how):
    path, worktree, tip = checked_build
    git_repo, _notes_dir = project_env
    configure(write_config, *WAITS)
    taken: list[Path] = []
    stage = OLDER[how](path, worktree, tip, git_repo, tmp_path, taken)
    try:
        found = api.check_due(ROUND, stage)
    finally:
        for ticket in taken:
            check_line.leave(checking.lock_file(), ticket)

    assert waits_of(found) == (False, how.split(",")[0], False)


@pytest.mark.parametrize("table", [(), ("wait_for_verdict = false",),
                                   (*PRECHECK, "wait_for_verdict = false",
                                    'precheck_before_verdict = ["lint"]')],
                         ids=["left out", "false", "false with parts"])
@pytest.mark.parametrize("how", [None, *sorted(OLDER)])
def test_with_no_wait_for_a_verdict_every_answer_reads_as_before_with_early_false(
        checked_build, project_env, write_config, tmp_path, table, how):
    path, worktree, tip = checked_build
    git_repo, _notes_dir = project_env
    taken: list[Path] = []
    stage = "B1" if how is None else OLDER[how](path, worktree, tip, git_repo, tmp_path, taken)
    configure(write_config)
    try:
        before = api.check_due(ROUND, stage)
        configure(write_config, *table)
        found = api.check_due(ROUND, stage)
    finally:
        for ticket in taken:
            check_line.leave(checking.lock_file(), ticket)

    assert found == before
    assert found["early"] is False
    assert (found["due"], found["reason"]) == (
        (True, None) if how is None else (False, how.split(",")[0]))
