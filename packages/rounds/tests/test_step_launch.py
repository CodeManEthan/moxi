"""Interface 2 reads: `queue_work()` (only steps `next` reports ready) and
`step_launch(name, step, stage=None)` (reusing `next`'s reads and tier, with `work`)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from moxi import modules

from moxi_rounds import (api, checking, commissioning, dropping, freezing, leads, log,
                         opening, paths, step_workers, verdicts)
from moxi_rounds.errors import BadArgument, NoRound, Refused

ROUND = "proj-a/a-round"
CHECK_OK = ["python3", "-c", "pass"]


@pytest.fixture
def project_env(git_repo, tmp_path, write_config, capsys):
    """`proj-a` rooted at `git_repo` with models configured (table + single string) and a
    passing repo check. Returns `(git_repo, notes_dir)`."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    notes_dir = tmp_path / "notes"
    assert cli.main(["projects", "set", "proj-a", "--notes-root", str(notes_dir)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--lead", "proj-lead"]) == 0
    write_config(
        '[models]\n'
        'first = { claude = "claude-first", codex = "codex-first" }\n'
        'second = { claude = "claude-second", codex = "codex-second" }\n'
        'third = "model-three"\n'
        '[projects.proj-a]\n'
        'check = { command = "python3 -c pass" }\n'
    )
    capsys.readouterr()
    return git_repo, notes_dir


def write_brief(round_dir: Path, *keys: str, name: str = "brief.md") -> Path:
    path = round_dir / name
    block = ("\n```toml rounds\n" + "\n".join(keys) + "\n```\n") if keys else ""
    path.write_text(f"# Brief\n\nInstructions.{block}\n", encoding="utf-8")
    return path


def write_design(round_dir: Path, *stages_toml: str) -> Path:
    path = round_dir / "design.md"
    path.write_text(
        "# Design\n\n```toml rounds\n" + "\n".join(stages_toml) + "\n```\n",
        encoding="utf-8")
    return path


def snapshot(tmp_path: Path) -> dict:
    return {str(p): (p.read_bytes(), p.stat().st_mtime_ns)
            for root_dir in {tmp_path, Path.home(), paths.data_dir(), paths.state_dir()}
            if root_dir.exists()
            for p in sorted(root_dir.rglob("*")) if p.is_file()}


# -- module interface --------------------------------------------------------------------

def test_rounds_announces_interfaces_1_and_2_with_queue_work_and_step_launch():
    found1 = modules.load("rounds", interface=1)
    found2 = modules.load("rounds", interface=2)
    assert found1.ok and found2.ok
    assert found2.api.queue_work is api.queue_work
    assert found2.api.step_launch is api.step_launch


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
    write_design(round_dir, '[[stage]]\nid = "B1"\nrepo = "proj-a"\nbranch = "work"\n')
    freezing.freeze(ROUND, by="planner")
    assert api.queue_work() == [{
        "round": ROUND, "stage": None, "step": "verify-design", "role": "checker",
        "brief": str(vd_brief), "brief_sha256": vd_sha, "harness": "claude"}]

    # Dropped round produces no work.
    dropping.drop(ROUND, by="lead", record="comms:1234567", run_by="planner")
    assert api.queue_work() == []


# -- step_launch() -----------------------------------------------------------------------

def test_step_launch_for_stage_steps_reuses_next_reads_tier_and_work_mapping(
        project_env, tmp_path, capsys):
    git_repo, notes_dir = project_env
    opening.open_round(ROUND, description="a full round", by="planner", flow="full")
    round_dir = notes_dir / "rounds" / "a-round"
    write_design(round_dir, '[[stage]]\nid = "B1"\nrepo = "proj-a"\nbranch = "work"\n')
    freezing.freeze(ROUND, by="planner")
    # Record a publishable design verdict so B1 can be commissioned.
    vd_report = round_dir / "verify-design-v1.md"
    vd_report.write_text(
        '# Report\n\n```toml rounds\nkind = "design"\ndesign = 1\npass = "full"\n'
        'verdict = "publishable"\nmodel = "claude-second"\nby = "checker"\n```\n',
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
        f'# Report\n\n```toml rounds\nkind = "build"\nstage = "B1"\nhead = "{tip}"\n'
        'pass = "full"\nverdict = "fold-first"\nmodel = "claude-second"\n'
        'by = "checker"\n[[finding]]\nid = "L1"\nseverity = "major"\n'
        'state = "open"\ntext = "needs work"\n```\n', encoding="utf-8")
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
    write_design(round_dir, '[[stage]]\nid = "B1"\nrepo = "proj-a"\nbranch = "work"\n')
    freezing.freeze(ROUND, by="planner")
    vd_first = api.step_launch(ROUND, "verify-design")
    assert (vd_first["work"], vd_first["tier"], vd_first["cwd"], vd_first["branch"]) == (
        "check", "second", str(round_dir), None)

    # Record a fold-first verdict on v1 and freeze v2: re-check is `recheck` at `third`.
    report = round_dir / "verify-v1.md"
    report.write_text(
        '# Report\n\n```toml rounds\nkind = "design"\ndesign = 1\npass = "full"\n'
        'verdict = "fold-first"\nmodel = "claude-second"\nby = "checker"\n'
        '[[finding]]\nid = "L1"\nseverity = "major"\nstate = "open"\n'
        'text = "fix it"\n```\n', encoding="utf-8")
    verdicts.record(ROUND, report, by="checker")
    (round_dir / "design.md").write_text(
        '# Design v2\n\n```toml rounds\n[[stage]]\nid = "B1"\nrepo = "proj-a"\n'
        'branch = "work"\n```\n', encoding="utf-8")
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
