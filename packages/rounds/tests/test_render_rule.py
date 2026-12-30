"""The render step's owed rule, end to end: a round on the `fix` flow, a build in a real
git repo, and the `render.ran` and verdict entries a set and a judge would write, read
through `checking.seen_of` and the `render` row; and the judge's render reports as
`verdict` records them, read through the row and the gates of `finish`."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest

from moxi_rounds import (checking, commissioning, finish_gates, log, model_tiers, opening,
                         report_block, steps, verdicts)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.errors import BadBlock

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
    """The project's render table reads as giving a command, so a commission records
    `command_set = true`, with no config written."""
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


def test_a_clean_merge_of_the_target_owes_nothing(opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    work.commit("notes.txt", "no page here")
    repo.commit("page.html", "<p>a page on main</p>")

    assert not owed(opened).owed

    work.merge("main")
    found = owed(opened)

    assert (found.owed, found.commits, found.touches) == (False, (), ())


def merge_resolving(work, name: str) -> str:
    """Merge main into `work`, its conflict in `name` resolved by hand into a file
    neither side had; gives the merge."""
    work.git("merge", "-q", "--no-ff", "--no-commit", "-X", "ours", "main")
    (work.root / name).write_text("<p>both sides</p>\n", encoding="utf-8")
    work.git("add", "--", name)
    work.git("commit", "-q", "--no-edit")
    return work.rev()


def test_a_merge_of_the_target_owes_the_page_file_whose_conflict_it_resolved(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>the build's page</p>")
    judged(opened, tip)
    repo.commit("page.html", "<p>main's page</p>")
    repo.commit("other.html", "<p>main's other page</p>")

    assert not owed(opened).owed

    merge = merge_resolving(work, "page.html")
    found = owed(opened)

    assert (found.owed, found.commits) == (True, (merge,))
    assert found.touches == ("page.html",)


def test_the_builds_own_page_change_owes_after_a_merge_of_the_target(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    own_page = work.commit("page.html", "<p>the build's page</p>")
    repo.commit("other.html", "<p>main's other page</p>")
    work.merge("main")

    found = owed(opened)

    assert (found.owed, found.commits, found.touches) == (True, (own_page,),
                                                           ("page.html",))

    later = work.commit("later.html", "<p>a later page</p>")

    assert owed(opened).commits == (later, own_page)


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
    recorded = next(event for event in reversed(folded(opened).history)
                    if event["type"] == "build.commissioned")["render"]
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


# -- with the judge's render reports recorded ---------------------------------------------

def reported(path: Path, head: str, verdict: str = "publishable", *,
             findings: tuple[tuple[str, str, str], ...] = (), kind: str = "step",
             by: str = "judge", name: str = "render-B1.md"):
    """Record a report of B1 read at `head` through `verdict`: the judge's render
    report, or with `kind = "build"` the build's verification. Each finding is `(id,
    severity, state)`, on the page `rounds` in a render report."""
    keys = [f'kind = "{kind}"', f'verdict = "{verdict}"', 'pass = "full"', f'by = "{by}"',
            'model = "a-model"', 'stage = "B1"', f'head = "{head}"']
    if kind == report_block.STEP:
        keys.append('step = "render"')
    else:
        keys.append('switches = "none"')
    listed = "".join(
        f'\n\n[[finding]]\nid = "{id_}"\nseverity = "{severity}"\nstate = "{state}"\n'
        'text = "the run button is cut at 390 px"'
        + ('\npage = "rounds"' if kind == report_block.STEP else "")
        + ('\ngoes = "fix"' if state == "open" else "")
        for id_, severity, state in findings)
    report = path.parent / name
    report.write_text("# A report\n\n```toml rounds\n" + "\n".join(keys) + listed
                      + "\n```\n", encoding="utf-8")
    return verdicts.record(ROUND, report, by=by)


def gates(path: Path) -> tuple[finish_gates.Gate, ...]:
    state = folded(path)
    seen = checking.seen_of(state, ROUND, settings=own.load())["B1"]
    return finish_gates.unmet(state, "B1", seen=seen, name=ROUND)


def test_a_ui_build_finishes_with_the_judge_s_render_report(opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")
    checking.check(ROUND, "B1", by="coder")
    reported(opened, tip, kind=report_block.BUILD, by="critic", name="build-B1.md")
    assert [one.number for one in gates(opened)] == [finish_gates.USER_STEPS]

    reported(opened, tip)

    assert (owed(opened).owed, owed(opened).since) == (False, tip)
    assert row(opened).state == steps.DONE
    assert gates(opened) == ()


def test_a_python_fix_after_a_publishable_render_verdict_owes_none(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    judged_at = work.commit("page.html", "<p>a page</p>")
    reported(opened, judged_at)

    work.commit("page.py", "TITLE = 'a shorter title'")
    found = owed(opened)

    assert (found.owed, found.since, found.commits) == (False, judged_at, ())
    assert found.why == f"no commit since {judged_at[:12]} changes a path render.paths matches"
    assert row(opened).state == steps.DONE


def test_a_render_fail_owes_the_step_after_a_fix_that_reverts_every_page_change(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    failed_at = work.commit("page.html", "<p>a page</p>")
    reported(opened, failed_at, "fold-first", findings=(("L1", "major", "open"),))

    work.git("rm", "-q", "page.html")
    fix = work.commit("notes.txt", "the page change taken back")
    assert repo.git("diff", "--name-only", work.rev("main"), fix).split() == ["notes.txt"]
    found = owed(opened)

    assert (found.owed, found.open, found.commits) == (True, ("B1.L1",), (fix,))
    assert row(opened).state == steps.READY

    reported(opened, fix, findings=(("L1", "major", "fixed"),), name="re-check.md")

    assert (owed(opened).owed, owed(opened).since) == (False, fix)


def test_a_render_report_sent_back_with_no_blocker_or_major_open_is_refused(
        opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")
    before = opened.read_bytes()

    with pytest.raises(BadBlock) as refused:
        reported(opened, tip, "fold-first", findings=(("L1", "minor", "open"),))

    assert [one.what for one in refused.value.problems] == [
        "the render report is fold-first and leaves no blocker or major open: a render "
        "report sent back owes its re-check through an open finding, and this one would "
        "owe none"]
    assert opened.read_bytes() == before
    assert owed(opened).owed


def test_the_drift_gate_never_names_the_render_step(opened, repo, command_set):
    declare(opened)
    work = commission(repo)
    tip = work.commit("page.html", "<p>a page</p>")
    checking.check(ROUND, "B1", by="coder")
    reported(opened, tip)
    repo.commit("page.html", "<p>a page on main</p>")
    merge_resolving(work, "page.html")

    state = folded(opened)
    seen = checking.seen_of(state, ROUND, settings=own.load())["B1"]

    assert "render" not in checking.report_steps(state)
    assert "render" not in (seen.reported or {})
    assert [step for step, _moved in finish_gates._drifts(state, "B1", seen)] in (
        [], ["verify-build"])
    assert not [one for one in finish_gates.unmet(state, "B1", seen=seen, name=ROUND)
                if one.number == finish_gates.DRIFT and "render" in one.unmet.reason]
    assert seen.render.owed
