"""The render step's owed rule, end to end: a round on the `fix` flow, a build in a real
git repo, and the `render.ran` and verdict entries a set and a judge would write, read
through `checking.seen_of` and the `render` row."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest

from moxi_rounds import (checking, commissioning, log, model_tiers, opening,
                         report_block, steps)
from moxi_rounds import settings as own
from moxi_rounds import state as states

ROUND = "proj-a/a-round"


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, whose root is the test's git repo, keeping its rounds under
    a notes folder of its own."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def opened(repo, tmp_path, write_config):
    """The round, in the `fix` flow, in a repo that declares a check. Returns the
    round's log."""
    command = shlex.join([sys.executable, "-c", "print('the check passed')"])
    write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(command)} }}\n")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    return log.round_log(tmp_path / "notes" / "rounds" / "a-round")


def declare(path: Path, *, pages: tuple[str, ...] = ()) -> None:
    stage = {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}
    if pages:
        stage["render_pages"] = list(pages)
    log.append(path, "stage.declared", stage, by="planner")


@pytest.fixture
def command_set(monkeypatch):
    """The project's render table reads as giving a command, as it will once the
    command is a setting."""
    monkeypatch.setattr(own, "has_render_command", lambda _settings, _repo: True)


def commission(repo):
    """B1 commissioned; gives the git repo of its worktree."""
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    return type(repo)(made.worktree)


def folded(path: Path) -> states.State:
    return states.fold(log.read_round(path))


def owed(path: Path):
    return checking.seen_of(folded(path), ROUND, settings=own.load())["B1"].render


def row(path: Path) -> steps.Step:
    state = folded(path)
    return steps.one(state, "render", "B1", name=ROUND,
                     seen=checking.seen_of(state, ROUND, settings=own.load()))


def empty_set(path: Path, tip: str) -> None:
    log.append(path, "render.ran",
               {"stage": "B1", "shot_at": "tip", "argv": ["render"], "tip": tip,
                "exit_code": 0, "folder": "shots", "pages": 0, "missing": [],
                "problems": []}, by="coder")


def judged(path: Path, head: str, *, state: str | None = None) -> None:
    """A render report's verdict at `head`; with `state`, listing the finding F1 so."""
    listed = [] if state is None else [
        {"id": "F1", "severity": "major", "state": state, "text": "the page is blank"}]
    log.append(path, "verdict.recorded",
               {"kind": report_block.STEP, "step": "render",
                "verdict": "fold-first" if state == report_block.OPEN else "publishable",
                "pass": report_block.FULL, "stage": "B1", "head": head, "by": "judge",
                "findings": listed}, by="judge")


def test_a_build_that_changes_no_page_path_owes_nothing(opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    work.commit("notes.txt", "no page here")

    found = owed(opened)

    assert (found.owed, found.commits, found.touches) == (False, (), ())
    assert found.why.startswith("no commit since ")
    assert row(opened).state == steps.DONE


def test_a_build_commissioned_before_the_render_settings_owes_nothing(opened, repo):
    declare(opened)
    base = repo.rev()
    repo.switch("work", new_from="main")
    repo.commit("page.html", "<p>a page</p>")
    repo.switch("main")
    log.append(opened, "build.commissioned",
               {"stage": "B1", "repo": "proj-a", "branch": "work", "base": base,
                "target": "main", "builder": "coder", "build": "0123456789abcdef"},
               by="planner")

    found = owed(opened)

    assert (found.owed, found.why) == (False, "commissioned with no render settings")
    assert row(opened).state == steps.DONE


def test_a_stage_naming_pages_is_owed_by_a_commit_that_touches_no_page_path(
        opened, repo, command_set):
    declare(opened, pages=("ui",))
    work = commission(repo)
    commit = work.commit("notes.txt", "no page here")

    found = owed(opened)

    assert (found.owed, found.commits, found.touches) == (True, (commit,), ())
    assert "B1 names pages (ui)" in found.why
    assert row(opened).state == steps.READY


def test_an_empty_set_is_done_until_a_later_commit_changes_a_page_path(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    first = work.commit("page.html", "<p>a page</p>")
    assert owed(opened).owed

    empty_set(opened, first)
    found = owed(opened)
    assert (found.owed, found.since) == (False, first)
    assert row(opened).state == steps.DONE

    work.commit("notes.txt", "no page here")
    assert not owed(opened).owed

    later = work.commit("page.html", "<p>the page again</p>")
    found = owed(opened)
    assert (found.owed, found.since, found.commits) == (True, first, (later,))


def test_an_empty_set_while_a_render_finding_is_open_is_no_verdict(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    first = work.commit("page.html", "<p>a page</p>")
    judged(opened, first, state=report_block.OPEN)
    empty_set(opened, first)

    found = owed(opened)

    assert (found.owed, found.open, found.since) == (True, ("B1.F1",), first)
    assert found.why.startswith("1 render finding open: B1.F1")

    judged(opened, first, state=report_block.FIXED)
    assert (owed(opened).owed, owed(opened).since) == (False, first)


def test_the_target_moving_under_the_build_owes_nothing_until_it_is_merged_in(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    work.commit("notes.txt", "no page here")
    repo.commit("page.html", "<p>a page on main</p>")

    assert not owed(opened).owed

    merge = work.merge("main")
    found = owed(opened)

    assert (found.owed, found.commits, found.touches) == (True, (merge,), ("page.html",))


def test_a_verdict_whose_head_was_rewritten_away_leaves_the_step_owed(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    first = work.commit("page.html", "<p>a page</p>")
    judged(opened, first)
    assert (owed(opened).owed, owed(opened).since) == (False, first)

    work.git("reset", "--hard", "HEAD~1")
    rewritten = work.commit("page.html", "<p>a page, rewritten</p>")
    found = owed(opened)

    assert (found.owed, found.since) == (True, first)
    assert f"is not on B1's line to {rewritten[:12]}" in found.why


def test_a_build_commissioned_with_no_render_command_owes_nothing(opened, repo):
    declare(opened)
    work = commission(repo)
    work.commit("page.html", "<p>a page</p>")
    recorded = folded(opened).history[-1]["render"]
    assert (recorded["enabled"], recorded["command_set"]) == (True, False)

    found = owed(opened)

    assert (found.owed, found.why) == (False,
                                       "the project set no render.command at commission")
    assert found.touches == ("page.html",)
    assert row(opened).state == steps.DONE


def test_a_round_whose_recorded_flow_does_not_list_render_reaches_the_default_tiers(
        opened):
    state = folded(opened)
    assert "render" not in [entry.get("step") for entry in state.steps]

    entries = dict(steps.order(state.steps))

    assert entries["render"] == {"step": "render", "by": "judge", "model": "second",
                                 "recheck_model": "third"}
    assert model_tiers.held_to(state.steps, "render", report_block.FULL) == "second"
    assert model_tiers.held_to(state.steps, "render", "recheck") == "third"
