"""`finish` with the merge action: the merge made in the target's checkout or in one
added for it, its record under its id with the landing and the target before it,
`finish.done` once the gates read on the log still hold, the finish lock taken and
released, and every refusal writing nothing."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from moxi import files, owned

from moxi_rounds import (asking, builds, checking, commissioning, finish_lock, finishing,
                         log, next_step, opening, places, removal, sweeping, verdicts,
                         write)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import Locked, Refused

ROUND = "proj-a/a-round"
CHECK = shlex.join([sys.executable, "-c", "print('the check passed')"])
POINTER = "comms:1234567"
LOCK = "refs/rounds/finishing/main"
# A process that uses its working folder until its stdin closes, printing its own pid
# first: on Windows a venv's python.exe runs the interpreter as its child, and the child
# is the one using the folder.
USES_ITS_DIR = "import os, sys; print(os.getpid(), flush=True); sys.stdin.read()"

@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    # The merge commit finish makes is the user's own, so the repo names who they are.
    git_repo.git("config", "user.name", "coder")
    git_repo.git("config", "user.email", "coder@example.test")
    return git_repo


@pytest.fixture
def configure(write_config):
    """`configure(extra="")`: the config with proj-a's check and `extra` keys of its
    table."""

    def write(extra: str = "") -> None:
        write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(CHECK)} }}\n"
                     f"{extra}\n")

    write()
    return write


def verify(path: Path, head: str) -> None:
    report = path.parent / "build-report.md"
    report.write_text("# report\n\n```toml rounds\n" + "\n".join([
        'kind = "build"', 'switches = "none"', 'verdict = "publishable"', 'pass = "full"', 'by = "critic"',
        'model = "a-model"', 'stage = "B1"', f'head = "{head}"']) + "\n```\n",
        encoding="utf-8")
    verdicts.record(ROUND, report, by="critic")


def _make_ready(repo, configure, tmp_path, capsys):
    """The round in `fix` with B1 on `work`, one commit of work, checked and verified at
    its tip: every gate holds. Returns `(log, worktree repo)`."""
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    tree = type(repo)(made.worktree)
    tree.commit("work.txt", "the work")
    checking.check(ROUND, "B1", by="coder")
    verify(path, tree.rev())
    capsys.readouterr()
    return path, tree


@pytest.fixture
def ready(repo, configure, tmp_path, capsys):
    return _make_ready(repo, configure, tmp_path, capsys)


@pytest.fixture
def ready_with_history_home(repo, configure, tmp_path, capsys, monkeypatch):
    worktree_parent = places.worktree_dir(own.load()) / "proj-a"
    monkeypatch.setenv("HOME", str(worktree_parent))
    monkeypatch.setenv("USERPROFILE", str(worktree_parent))
    return _make_ready(repo, configure, tmp_path, capsys)


def events(path: Path) -> list[dict]:
    return log.read_round(path)


def of_type(path: Path, kind: str) -> list[dict]:
    return [one for one in events(path) if one["type"] == kind]


def lock_ref(repo) -> str | None:
    found = finish_lock.found(repo.root, LOCK)
    return None if found is None else found.oid


def build_of(path: Path) -> builds.Build:
    return builds.current(states.fold(events(path)), "B1")


def placed(event: dict, key: str) -> Path:
    """The place `event` records under `key`, read as rounds reads it: a record holds a
    place under the home folder from `~` (on Windows rounds' own folders are under it)."""
    return Path(places.expand_home(event[key]))


# -- a finish ------------------------------------------------------------------------------

def test_a_ready_build_is_merged_into_the_target_recorded_and_finished(ready, repo):
    path, tree = ready
    tip, before = tree.rev(), repo.rev("main")

    done = finishing.finish(ROUND, "B1", by="coder")

    landing = repo.rev("main")
    assert repo.git("rev-list", "--parents", "-n", "1", landing).split()[1:] == [before,
                                                                                  tip]
    assert repo.git("log", "-1", "--format=%s", landing) == "Merge branch 'work'"
    (action,) = of_type(path, "finish.action")
    assert {key: action[key] for key in ("stage", "tip", "id", "kind", "state", "landing",
                                         "target_before")} == {
        "stage": "B1", "tip": tip, "id": "merge", "kind": "merge", "state": "ok",
        "landing": landing, "target_before": before}
    (finished,) = of_type(path, "finish.done")
    assert (finished["stage"], finished["tip"]) == ("B1", tip)
    assert finished["first_commit_at"] == log.stamp(
        int(repo.git("log", "-1", "--format=%ct", tip)))
    assert finished["n"] == action["n"] + 1
    assert done.tip == tip and done.event == finished
    assert [(one.id, one.state, one.landing) for one in done.actions] == [
        ("merge", "ok", landing)]
    assert build_of(path).ended == builds.FINISHED
    assert lock_ref(repo) is None and done.released
    assert repo.git("status", "--porcelain") == ""


def test_a_branch_that_moved_once_the_lock_was_taken_is_refused(ready, repo,
                                                                  monkeypatch):
    path, tree = ready
    tip = tree.rev()
    take = finish_lock.take

    def take_then_commit(*args, **kwargs):
        taken = take(*args, **kwargs)
        tree.commit("late.txt", "a commit made after the gates were read")
        return taken

    monkeypatch.setattr(finish_lock, "take", take_then_commit)
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")
    assert f"moved from {tip[:12]}" in refused.value.unmet[0].reason
    assert of_type(path, "finish.action") == [] and lock_ref(repo) is None


def test_a_target_moved_between_the_gates_and_the_lock_is_refused_with_nothing_written(
        ready, repo, monkeypatch):
    path, _tree = ready
    take = finish_lock.take
    before = path.read_bytes()

    def take_then_move_the_target(*args, **kwargs):
        taken = take(*args, **kwargs)
        # Another finish merged into the target while this one waited for the lock.
        repo.commit("other.txt", "another build's work on the target")
        return taken

    monkeypatch.setattr(finish_lock, "take", take_then_move_the_target)
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")

    assert [one.reason for one in refused.value.unmet if "does not hold the target main"
            in one.reason]
    assert refused.value.done == ()
    assert path.read_bytes() == before and lock_ref(repo) is None


def test_a_commit_made_while_the_actions_run_is_not_merged_and_the_finish_is_at_the_tip(
        ready, repo, monkeypatch):
    path, tree = ready
    tip = tree.rev()
    merge = finishing._merge

    def commit_then_merge(*args, **kwargs):
        tree.commit("late.txt", "a commit made after the gates were read")
        return merge(*args, **kwargs)

    monkeypatch.setattr(finishing, "_merge", commit_then_merge)

    done = finishing.finish(ROUND, "B1", by="coder")

    late = tree.rev()
    assert late != tip
    assert repo.git("rev-list", "--parents", "-n", "1", "main").split()[2] == tip
    assert repo.git("ls-tree", "--name-only", "main").split() == ["README", "work.txt"]
    (action,) = of_type(path, "finish.action")
    assert (action["tip"], action["state"]) == (tip, "ok")
    (finished,) = of_type(path, "finish.done")
    assert finished["tip"] == tip and done.tip == tip
    assert build_of(path).ended == builds.FINISHED and lock_ref(repo) is None
    # The branch moved past what was merged, so its folders and the late commit stay.
    assert tree.root.is_dir() and repo.rev("work") == late
    assert [(one.check, one.kind) for one in done.kept] == [("tip", "worktree"),
                                                            ("tip", "scratch")]
    assert done.removed == () and done.branch is None


def test_a_target_no_worktree_has_is_merged_in_a_checkout_added_and_removed(
        ready, repo):
    path, tree = ready
    repo.switch("elsewhere", new_from="main")
    before, tip = repo.rev("main"), tree.rev()

    finishing.finish(ROUND, "B1", by="coder")

    assert repo.rev("main") != before
    assert repo.git("rev-list", "--parents", "-n", "1", "main").split()[1:] == [
        before, tip]
    place = places.worktree_dir(own.load()) / "proj-a" / ".finish-main"
    assert not place.exists()
    assert str(place) not in repo.git("worktree", "list", "--porcelain")
    assert repo.git("symbolic-ref", "--short", "HEAD") == "elsewhere"


def _left_checkout(repo) -> Path:
    """A checkout of main at finish's own place, as a finish that stopped left it, with
    the root on another branch."""
    repo.switch("elsewhere", new_from="main")
    place = places.worktree_dir(own.load()) / "proj-a" / ".finish-main"
    repo.git("worktree", "add", "-q", str(place), "main")
    return place


def test_a_checkout_a_stopped_finish_left_is_merged_in_and_removed(ready, repo):
    _path, tree = ready
    place = _left_checkout(repo)
    before, tip = repo.rev("main"), tree.rev()

    done = finishing.finish(ROUND, "B1", by="coder")

    assert repo.git("rev-list", "--parents", "-n", "1", "main").split()[1:] == [
        before, tip]
    assert done.actions[0].kept is None
    assert not place.exists()
    assert str(place) not in repo.git("worktree", "list", "--porcelain")


def test_a_merge_found_made_in_a_left_checkout_is_followed_by_its_removal(ready, repo):
    path, _tree = ready
    place = _left_checkout(repo)
    type(repo)(place).merge("work")
    landing = repo.rev("main")

    done = finishing.finish(ROUND, "B1", by="coder")

    assert [(one.state, one.landing) for one in done.actions] == [("found", landing)]
    assert not place.exists()
    assert str(place) not in repo.git("worktree", "list", "--porcelain")
    assert builds.current(states.fold(log.read_round(path)), "B1").ended == (
        builds.FINISHED)


def test_a_left_checkout_holding_work_is_refused_and_kept(ready, repo):
    place = _left_checkout(repo)
    (place / "notes.txt").write_text("not committed\n", encoding="utf-8")

    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")

    assert "uncommitted changes" in refused.value.unmet[0].reason
    assert (place / "notes.txt").read_text() == "not committed\n"


def test_the_target_checked_out_in_a_worktree_is_merged_there(ready, repo, tmp_path):
    _path, tree = ready
    repo.switch("elsewhere", new_from="main")
    repo.git("worktree", "add", "-q", str(tmp_path / "main-tree"), "main")

    finishing.finish(ROUND, "B1", by="coder")

    assert repo.git("-C", str(tmp_path / "main-tree"), "rev-parse", "HEAD") == repo.rev(
        "main")
    assert (tmp_path / "main-tree" / "work.txt").read_text() == "the work\n"


# -- refusals that write nothing ----------------------------------------------------------

def test_an_unmet_gate_refuses_before_the_lock_with_nothing_written(ready, repo):
    path, tree = ready
    tree.commit("more.txt", "a commit after the verdict")
    before, main_before = events(path), repo.rev("main")
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")
    assert any("verification" in one.reason for one in refused.value.unmet)
    assert events(path) == before and repo.rev("main") == main_before
    assert lock_ref(repo) is None


def test_a_second_finish_of_a_finished_build_is_refused_and_writes_nothing(ready, repo):
    path, _tree = ready
    finishing.finish(ROUND, "B1", by="coder")
    before, main_before = events(path), repo.rev("main")
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")
    # The finish was the round's last step, so its write closed the round.
    assert "is closed" in refused.value.unmet[0].reason
    assert events(path) == before and repo.rev("main") == main_before


def test_a_stage_with_no_build_is_refused(ready):
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B2", by="coder")
    assert "B2 has no build" in refused.value.unmet[0].reason


def test_a_held_lock_refuses_naming_its_holder_with_nothing_written(ready, repo):
    path, _tree = ready
    held = finish_lock.take(repo.root, LOCK, by="pilot", name="proj-a/b-round",
                            stage="B3")
    before = events(path)
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")
    assert held.holder.shown in refused.value.unmet[0].reason
    assert events(path) == before and lock_ref(repo) == held.blob


def test_a_live_finish_s_lock_on_this_machine_exits_75_with_nothing_written(ready, repo):
    path, _tree = ready
    held = finish_lock.take(repo.root, LOCK, by="pilot", name="proj-a/b-round",
                            stage="B3")
    before, main_head = events(path), repo.rev("main")

    assert main(["finish", ROUND, "B1"]) == 75

    assert events(path) == before and repo.rev("main") == main_head
    assert lock_ref(repo) == held.blob


def test_another_machine_s_lock_exits_3(ready, repo):
    path, _tree = ready
    line = finish_lock.holder("pilot", ROUND, "B1", at="2026-01-02T03:04:05Z", pid=4321,
                              host="box-elsewhere").line
    blob = _blob(repo, line + "\n")
    repo.git("update-ref", LOCK, blob)
    before = events(path)

    assert main(["finish", ROUND, "B1"]) == 3

    assert events(path) == before and lock_ref(repo) == blob


def test_a_repos_lock_ref_is_the_lock_finish_takes(ready, repo, configure):
    path, _tree = ready
    configure('lock_ref = "refs/locks/merging"')
    repo.git("update-ref", "refs/locks/merging", repo.rev("main"))
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")
    assert "refs/locks/merging" in refused.value.unmet[0].reason
    assert of_type(path, "finish.action") == []


def test_a_dead_holders_lock_is_cleared_and_recorded_before_the_merge(ready, repo):
    path, _tree = ready
    line = finish_lock.holder("pilot", ROUND, "B1", at="2026-01-02T03:04:05Z",
                              pid=dead_pid()).line
    blob = _blob(repo, line + "\n")
    repo.git("update-ref", LOCK, blob)

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.cleared == finish_lock.parse(line).shown
    kinds = [one["type"] for one in events(path)][-4:]
    assert kinds == ["lock.cleared", "finish.action", "finish.done", "round.closed"]
    (cleared,) = of_type(path, "lock.cleared")
    assert (cleared["ref"], cleared["holder"]) == (LOCK, line)
    assert lock_ref(repo) is None


def test_a_conflict_is_aborted_and_refused_with_the_way_through(ready, repo, configure):
    path, tree = ready
    configure('check_on = "tip"')
    assert main(["rule", ROUND, "skip:verify-build:B1", "--record", POINTER,
                 "--as", "planner"]) == 0
    repo.commit("work.txt", "the target's own text")
    before, main_before = events(path), repo.rev("main")

    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")

    (unmet,) = refused.value.unmet
    assert "conflicts; the merge was aborted" in unmet.reason
    assert unmet.fix.startswith("git merge --no-ff main in the build's worktree")
    assert events(path) == before and repo.rev("main") == main_before
    assert repo.git("status", "--porcelain") == "" and lock_ref(repo) is None


def test_in_a_repo_with_generated_files_a_conflict_names_merge_target_and_rebuilds_nothing(
        ready, repo, configure):
    path, tree = ready
    configure('check_on = "tip"\n'
              'generated_files = { paths = ["work.txt"], commands = ["no-such-tool"] }')
    assert main(["rule", ROUND, "skip:verify-build:B1", "--record", POINTER,
                 "--as", "planner"]) == 0
    repo.commit("work.txt", "the target's own text")
    main_before = repo.rev("main")

    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")

    (unmet,) = refused.value.unmet
    assert "conflicts; the merge was aborted" in unmet.reason
    assert unmet.fix.startswith("moxi rounds merge-target in the build's worktree, run "
                                "moxi rounds check, then")
    assert repo.rev("main") == main_before and repo.git("status", "--porcelain") == ""


@pytest.mark.parametrize("both", [True, False], ids=["both sides", "the build alone"])
def test_finishs_own_merge_names_the_files_it_left_unsettled(ready, repo, configure, capsys,
                                                             both):
    configure('check_on = "tip"\n'
              'settled_files = { paths = ["*.txt"], commands = ["no-such-tool"] }')
    assert main(["rule", ROUND, "skip:verify-build:B1", "--record", POINTER,
                 "--as", "planner"]) == 0
    if both:
        repo.commit(".gitattributes", "*.txt merge=union\n")
        repo.commit("work.txt", "the target's own text")
    capsys.readouterr()
    assert main(["finish", ROUND, "B1"]) == 0
    said = capsys.readouterr().out
    assert ("both sides changed work.txt, which settled_files names and finish's own merge "
            "doesn't settle" in said) == both
    assert ("settled_files" in said) == both


def test_a_target_checkout_with_changes_is_refused_and_kept(ready, repo):
    path, _tree = ready
    (repo.root / "README").write_text("changed by hand\n", encoding="utf-8")
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")
    assert "holds uncommitted changes" in refused.value.unmet[0].reason
    assert of_type(path, "finish.action") == []
    assert (repo.root / "README").read_text() == "changed by hand\n"


# -- a failed merge, and the gates after it ------------------------------------------------

def hook(repo, name: str, code: int) -> None:
    script = repo.root / ".git" / "hooks" / name
    script.parent.mkdir(exist_ok=True)
    script.write_text(f"#!/bin/sh\necho 'the {name} hook says no'\nexit {code}\n",
                      encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)


def test_a_failed_merge_is_recorded_undoes_nothing_and_runs_again(ready, repo):
    path, tree = ready
    hook(repo, "pre-merge-commit", 1)
    main_before = repo.rev("main")

    with pytest.raises(finishing.ActionFailed) as failed:
        finishing.finish(ROUND, "B1", by="coder")

    assert failed.value.exit_code == 1 and "hook says no" in failed.value.output
    (action,) = of_type(path, "finish.action")
    assert (action["id"], action["state"], action["tip"]) == ("merge", "failed",
                                                             tree.rev())
    assert action["landing"] is None
    assert of_type(path, "finish.done") == []
    assert repo.rev("main") == main_before and repo.git("status", "--porcelain") == ""
    assert lock_ref(repo) is None
    assert build_of(path).ended is None

    hook(repo, "pre-merge-commit", 0)
    done = finishing.finish(ROUND, "B1", by="coder")
    assert [one["state"] for one in of_type(path, "finish.action")] == ["failed", "ok"]
    assert done.event is not None and build_of(path).ended == builds.FINISHED


def test_a_gate_the_log_no_longer_meets_after_the_merge_refuses_and_a_rerun_merges_once(
        ready, repo, monkeypatch):
    path, tree = ready
    merge = finishing._merge

    def merge_then_ask(*args, **kwargs):
        made = merge(*args, **kwargs)
        asking.ask(ROUND, "Is the merge what was wanted?", by="scout",
                   origin="comms:1234568")
        return made

    monkeypatch.setattr(finishing, "_merge", merge_then_ask)
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")
    assert any("Q1" in one.reason for one in refused.value.unmet)
    (action,) = of_type(path, "finish.action")
    assert action["state"] == "ok"
    assert of_type(path, "finish.done") == [] and lock_ref(repo) is None
    landing = repo.rev("main")

    monkeypatch.setattr(finishing, "_merge", merge)
    assert main(["rule", ROUND, "withdraw:Q1", "--record", POINTER, "--as",
                 "planner"]) == 0
    done = finishing.finish(ROUND, "B1", by="coder")
    assert [(one.state, one.ran) for one in done.actions] == [("ok", False)]
    assert len(of_type(path, "finish.action")) == 1 and repo.rev("main") == landing
    assert done.event is not None


def test_a_refusal_after_the_merge_names_what_was_done_and_that_it_reads_merged(
        ready, repo, monkeypatch, capsys):
    merge = finishing._merge

    def merge_then_ask(*args, **kwargs):
        made = merge(*args, **kwargs)
        asking.ask(ROUND, "Is the merge what was wanted?", by="scout",
                   origin="comms:1234568")
        return made

    monkeypatch.setattr(finishing, "_merge", merge_then_ask)
    capsys.readouterr()

    assert main(["finish", ROUND, "B1"]) == 3

    landing = repo.rev("main")
    err = capsys.readouterr().err
    assert "nothing written" not in err
    assert "refused after acting; what was done is recorded and stands:" in err
    assert f"done: merge (merge): ok, {landing[:12]} on the target" in err
    assert f"done: B1 reads merged, not finished: its merge {landing[:12]} is on main" in err
    assert "Q1" in err.split("refused because:")[1]


def test_a_refusal_after_a_dead_holder_was_cleared_names_the_clearing(ready, repo,
                                                                      monkeypatch):
    path, tree = ready
    line = finish_lock.holder("pilot", ROUND, "B1", at="2026-01-02T03:04:05Z",
                              pid=dead_pid()).line
    repo.git("update-ref", LOCK, _blob(repo, line + "\n"))
    take = finish_lock.take

    def take_then_commit(*args, **kwargs):
        taken = take(*args, **kwargs)
        tree.commit("late.txt", "a commit made after the gates were read")
        return taken

    monkeypatch.setattr(finish_lock, "take", take_then_commit)
    with pytest.raises(Refused) as refused:
        finishing.finish(ROUND, "B1", by="coder")

    assert refused.value.done == (
        "the finish lock of a holder that had ended was cleared",)
    assert "nothing written" not in str(refused.value)
    assert len(of_type(path, "lock.cleared")) == 1 and of_type(path, "finish.action") == []


def test_the_cleanup_removes_both_dirs_and_deletes_the_merged_branch(ready, repo):
    path, tree = ready
    made = checking.commission_of(states.fold(events(path)), build_of(path))
    worktree, scratch = placed(made, "worktree"), placed(made, "scratch")

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.event is not None
    assert (done.removed, done.kept, done.branch) == ((worktree, scratch), (), "deleted")
    assert not worktree.exists() and not scratch.exists()
    assert repo.git("branch", "--list", "work") == ""


def test_a_process_in_the_builds_scratch_refuses_the_finish_with_nothing_written(
        ready, repo):
    # Core refused to land a build while a live process used its scratch folder.
    path, _tree = ready
    scratch = placed(checking.commission_of(states.fold(events(path)), build_of(path)),
                 "scratch")
    before = events(path)
    proc = subprocess.Popen([sys.executable, "-c", USES_ITS_DIR], cwd=scratch,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    own_pid = int(proc.stdout.readline())
    try:
        with pytest.raises(Refused) as caught:
            finishing.finish(ROUND, "B1", by="coder")
    finally:
        proc.communicate(timeout=30)

    [unmet] = caught.value.unmet
    assert re.match(rf"B1's scratch folder {re.escape(str(scratch))} is in use by pid "
                    rf"({proc.pid}|{own_pid}) \(", unmet.reason)
    assert unmet.fix == ("end that process or leave the folder, then: moxi rounds "
                         f"finish {ROUND} B1")
    assert events(path) == before and lock_ref(repo) is None
    assert finishing.finish(ROUND, "B1", by="coder").event is not None


def test_a_scratch_that_came_into_use_after_the_gate_stays_for_the_sweep(
        ready, repo, monkeypatch, capsys):
    # Core's land, once past its gate, left a scratch folder that came into use for the
    # sweep and said so; the worktree and the branch went as before.
    path, _tree = ready
    made = checking.commission_of(states.fold(events(path)), build_of(path))
    worktree, scratch = placed(made, "worktree"), placed(made, "scratch")
    gate, started = sweeping.scratch_gate, []

    def gate_then_use(*args, **kwargs):
        found = gate(*args, **kwargs)
        proc = subprocess.Popen([sys.executable, "-c", USES_ITS_DIR], cwd=scratch,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        proc.own_pid = int(proc.stdout.readline())
        started.append(proc)
        return found

    monkeypatch.setattr(sweeping, "scratch_gate", gate_then_use)
    try:
        assert main(["finish", ROUND, "B1"]) == 0
    finally:
        for proc in started:
            proc.communicate(timeout=30)

    [proc] = started
    assert not worktree.exists() and scratch.is_dir()
    assert repo.git("branch", "--list", "work") == ""
    [line] = [one for one in capsys.readouterr().out.splitlines()
              if one.startswith(f"kept {scratch}:")]
    assert line.startswith(f"kept {scratch}: D: a running process came to use it after "
                           "the scratch gate (pid ")
    assert re.search(rf"pid ({proc.pid}|{proc.own_pid}) \(", line)


def test_the_cleanup_writes_the_scratch_dirs_trash_entry_to_the_sweeps_log(ready):
    path, _tree = ready
    made = checking.commission_of(states.fold(events(path)), build_of(path))

    finishing.finish(ROUND, "B1", by="coder")

    found = files.read_records(sweeping.log_file())
    assert [(one["act"], one["entry"], one["proven"]) for one in found] == [
        ("renamed", made["build"], ["A", "B"]), ("deleted", made["build"], ["A", "B"])]


class _Stopped(BaseException):
    """A stop between the trash rename and its delete, as a killed process leaves it."""


def test_a_trash_entry_a_stopped_finish_left_is_deleted_by_the_next_armed_sweep(
        ready, configure, monkeypatch):
    path, _tree = ready
    made = checking.commission_of(states.fold(events(path)), build_of(path))

    def stop(_target_dir):
        raise _Stopped

    with monkeypatch.context() as patched:
        patched.setattr(owned, "delete", stop)
        with pytest.raises(_Stopped):
            finishing.finish(ROUND, "B1", by="coder")
    entry = removal.trash_dir() / made["build"]
    assert entry.is_dir() and not placed(made, "scratch").exists()
    assert len(of_type(path, "finish.done")) == 1

    configure("\n[sweep]\narmed = true")
    swept = sweeping.run(remove=True)

    assert [(one.name, one.fate) for one in swept.trash] == [(made["build"], "deleted")]
    assert not os.path.lexists(entry)


def test_with_keep_branch_the_cleanup_removes_the_dirs_and_keeps_the_branch(
        ready, repo, configure):
    path, _tree = ready
    configure("keep_branch = true")
    done = finishing.finish(ROUND, "B1", by="coder")
    assert len(done.removed) == 2 and done.branch is None
    assert repo.git("branch", "--list", "work").strip().endswith("work")
    assert [(one["what"], one["where"], one["why"])
            for one in of_type(path, "finish.kept")] == [
        ("branch", "work", finishing.KEEP_BRANCH)]


def test_the_command_says_what_the_cleanup_removed_and_kept(ready, repo, capsys):
    path, tree = ready
    made = checking.commission_of(states.fold(events(path)), build_of(path))
    exclude = repo.root / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text(".env\n", encoding="utf-8")
    (tree.root / ".env").write_text("TOKEN=kept only here\n", encoding="utf-8")

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0
    lines = capsys.readouterr().out.splitlines()

    assert f"removed {placed(made, 'scratch')}" in lines
    (kept,) = [line for line in lines if line.startswith("kept ")]
    assert kept.startswith(f"kept {placed(made, 'worktree')}: B3: ") and "(.env)" in kept
    assert (tree.root / ".env").is_file()
    assert [line for line in lines if line.startswith("branch: ")] == [
        "branch: kept: its worktree was kept, and git deletes no branch a worktree has "
        "checked out"]


# -- what a finish left, on record ---------------------------------------------------------

def ignored_file_in(repo, tree) -> Path:
    """A file the repo ignores, written in the build's worktree: work git doesn't track,
    which the removal rule keeps the worktree for."""
    exclude = repo.root / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text("generated/\n", encoding="utf-8")
    made = tree.root / "generated" / "types.d.ts"
    made.parent.mkdir()
    made.write_text("// written by a tool\n", encoding="utf-8")
    return made


def test_a_finish_that_keeps_an_uncommitted_file_records_it_and_still_finishes(
        ready, repo):
    path, tree = ready
    made = checking.commission_of(states.fold(events(path)), build_of(path))
    ignored_file_in(repo, tree)
    tip = tree.rev()

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.event is not None and done.unrecorded is None
    assert build_of(path).ended == builds.FINISHED
    (worktree,) = [one for one in done.kept if one.kind == "worktree"]
    kinds = [one["type"] for one in events(path)]
    assert kinds.index("finish.done") < kinds.index("finish.kept")
    found = of_type(path, "finish.kept")
    assert [(one["stage"], one["tip"], one["what"], one["where"]) for one in found] == [
        ("B1", tip, "worktree", places.contract_home(made["worktree"])),
        ("B1", tip, "branch", "work")]
    assert found[0]["why"] == worktree.line()
    assert found[0]["why"].startswith("B3: ") and "(generated/)" in found[0]["why"]
    assert found[1]["why"] == ("its worktree was kept, and git deletes no branch a "
                               "worktree has checked out")
    assert Path(places.expand_home(made["worktree"])).is_dir()


def test_a_finish_that_keeps_nothing_records_nothing_kept(ready, repo):
    path, _tree = ready
    done = finishing.finish(ROUND, "B1", by="coder")
    assert (done.kept, done.branch) == ((), "deleted")
    assert of_type(path, "finish.kept") == []
    assert "kept" not in of_type(path, "finish.action")[0]


def test_show_lists_what_a_finish_kept_a_merge_checkout_included(
        ready, repo, monkeypatch, capsys):
    path, tree = ready
    made = checking.commission_of(states.fold(events(path)), build_of(path))
    ignored_file_in(repo, tree)
    repo.switch("elsewhere", new_from="main")
    place = places.worktree_dir(own.load()) / "proj-a" / ".finish-main"

    def kept_checkout(_root, at, **_keys):
        return removal.Kept(Path(at), "B3", "it holds work that is not committed",
                            ("?? left.txt",))

    monkeypatch.setattr(removal, "checkout_removal", kept_checkout)
    finishing.finish(ROUND, "B1", by="coder")
    (action,) = of_type(path, "finish.action")
    assert action["kept"] == {"where": places.contract_home(place),
                              "why": "B3: it holds work that is not committed "
                                     "(?? left.txt)"}
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    lines = [line.strip() for line in capsys.readouterr().out.splitlines()]
    kept = [line for line in lines if line.startswith("kept ")]
    assert [line.split(": ")[0] for line in kept] == [
        f"kept merge checkout {place}",
        f"kept worktree {places.expand_home(made['worktree'])}",
        "kept branch work"]
    assert kept[0].endswith("B3: it holds work that is not committed (?? left.txt) "
                            f"(line {action['n']})")

    assert main(["show", ROUND, "--json"]) == 0
    (build,) = json.loads(capsys.readouterr().out)["builds"]
    assert [(one["what"], one["where"]) for one in build["kept"]] == [
        ("checkout", str(place)), ("worktree", places.expand_home(made["worktree"])),
        ("branch", "work")]


def test_show_s_history_gives_a_kept_worktree_as_the_place_it_names_here(
        ready_with_history_home, repo, monkeypatch, capsys):
    ready = ready_with_history_home
    path, tree = ready
    ignored_file_in(repo, tree)
    # The worktree is under the home folder, so its record holds it from `~`.
    monkeypatch.setenv("HOME", str(tree.root.parent))
    monkeypatch.setenv("USERPROFILE", str(tree.root.parent))
    finishing.finish(ROUND, "B1", by="coder")
    kept = of_type(path, "finish.kept")
    (worktree,) = [one for one in kept if one["what"] == "worktree"]
    (branch,) = [one for one in kept if one["what"] == "branch"]
    assert worktree["where"] == "~" + os.sep + tree.root.name
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    lines = capsys.readouterr().out.splitlines()
    (kept,) = [line for line in lines if f"  {worktree['n']}  " in line
               and "finish.kept" in line]
    assert kept.endswith(f"finish.kept  B1 worktree {tree.root}: {worktree['why']}")
    (stays,) = [line for line in lines if f"  {branch['n']}  " in line
                and "finish.kept" in line]
    assert stays.endswith(f"finish.kept  B1 branch work: {branch['why']}")


def kept_write_locked(monkeypatch, holder, name: str = ROUND) -> None:
    """Make the write of what a finish left find the round's lock held by another
    process: it waits a short while and fails, and the lock goes once it has."""
    project, slug = name.split("/")
    real = finishing._record_kept

    def locked(*args, **keys):
        busy = holder(write.round_lock(project, slug))
        try:
            return real(*args, **{**keys, "wait_s": 0.2})
        finally:
            busy.stdin.close()
            busy.wait(timeout=30)

    monkeypatch.setattr(finishing, "_record_kept", locked)


def test_a_finish_whose_record_of_what_it_left_fails_still_finishes_and_says_why(
        ready, repo, monkeypatch, holder):
    path, tree = ready
    ignored_file_in(repo, tree)
    kept_write_locked(monkeypatch, holder)

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.event is not None
    assert build_of(path).ended == builds.FINISHED
    assert [one.kind for one in done.kept] == ["worktree"]
    assert of_type(path, "finish.kept") == []
    assert done.unrecorded.startswith("what the finish left could not be recorded: ")
    assert "was still locked by pid" in done.unrecorded


def test_the_command_warns_when_what_the_finish_left_is_not_recorded(
        ready, repo, monkeypatch, holder, capsys):
    path, tree = ready
    ignored_file_in(repo, tree)
    kept_write_locked(monkeypatch, holder)

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0

    said = capsys.readouterr()
    assert "finished B1" in said.out
    (warning,) = [line for line in said.err.splitlines()
                  if "could not be recorded" in line]
    assert warning.startswith("moxi rounds finish: warning: what the finish left could "
                              "not be recorded: ")
    assert warning.endswith("; the finish stands")
    assert build_of(path).ended == builds.FINISHED
    assert of_type(path, "finish.kept") == []


# -- the command ---------------------------------------------------------------------------

def test_the_command_finishes_by_name_and_says_what_it_did(ready, repo, capsys):
    _path, tree = ready
    tip = tree.rev()
    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0
    out = capsys.readouterr().out
    assert f"finish {ROUND} B1 at {tip[:12]}" in out
    assert f"merge: ok: {repo.rev('main')[:12]} on the target" in out
    assert "finished B1" in out


@pytest.fixture
def next_stage(ready, configure, _git_template, tmp_path):
    """B2, after B1, in a second project (a fix round builds one stage in a repo), its
    builder given ahead, and the self-start on for proj-a's rounds."""
    from moxi import cli

    root = tmp_path / "repo-b"
    shutil.copytree(_git_template, root, symlinks=True)
    assert cli.main(["projects", "add", "proj-b", "--root", str(root)]) == 0
    configure("start_when_ready = true")
    path, _tree = ready
    log.append(path, "stage.declared",
               {"id": "B2", "repo": "proj-b", "branch": "next", "after": ["B1"]},
               by="planner")
    assert main(["mark", ROUND, "B2", "--start-builder", "coder-2", "--as", "planner"]) == 0
    return ready


def test_the_command_starts_the_stage_its_finish_made_ready_and_says_so(
        next_stage, capsys):
    path, _tree = next_stage
    capsys.readouterr()

    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0

    [made] = [one for one in of_type(path, "build.commissioned") if one["stage"] == "B2"]
    assert made["self_start"] is True and made["actor"] == "coder"
    assert f"self-start: {ROUND} B2 is commissioned and ready to start" in (
        capsys.readouterr().out)


def test_the_landers_finish_of_a_member_starts_the_stage_it_made_ready(next_stage, repo):
    path, tree = next_stage
    repo.git("merge", "--no-ff", "-m", "Merge branch 'work'", "work")

    done = finishing.finish_member(ROUND, "B1", tip=tree.rev(), by="lander",
                                   settings=own.load())

    [started] = done.started
    assert (started.stage, started.outcome) == ("B2", "ready")
    [made] = [one for one in of_type(path, "build.commissioned") if one["stage"] == "B2"]
    assert made["self_start"] is True and made["actor"] == "lander"


def test_the_command_in_the_builds_worktree_finds_its_build(ready, repo, monkeypatch,
                                                            capsys):
    _path, tree = ready
    monkeypatch.chdir(tree.root)
    assert main(["finish", "--as", "coder"]) == 0
    assert "finished B1" in capsys.readouterr().out


def test_the_command_exits_3_on_a_refusal_and_1_on_a_failed_action(ready, repo, capsys):
    path, tree = ready
    tree.commit("more.txt", "a commit after the verdict")
    assert main(["finish", ROUND, "B1"]) == 3
    verify(path, tree.rev())
    checking.check(ROUND, "B1", by="coder")
    hook(repo, "pre-merge-commit", 1)
    capsys.readouterr()
    assert main(["finish", ROUND, "B1"]) == 1
    assert "hook says no" in capsys.readouterr().out


def test_next_names_the_finish_command_once_the_gates_hold(ready):
    found = next_step.read(ROUND)
    (group,) = [one for one in found["groups"] if one["step"] == "finish"]
    assert group["then"] == [f"moxi rounds finish {ROUND} B1, or moxi rounds finish in "
                             "the build's worktree"]


# -- helpers --------------------------------------------------------------------------------

def dead_pid() -> int:
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    return done.pid


def _blob(repo, text: str) -> str:
    done = subprocess.run(["git", "-C", str(repo.root), "hash-object", "-w", "--stdin"],
                          input=text, capture_output=True, text=True, encoding="utf-8",
                          env=repo.env(), check=True)
    return done.stdout.strip()


# -- a round's lock held out ---------------------------------------------------------------

def _locked_look(monkeypatch, at: int) -> None:
    """Make finish's `at`-th read of the round's log meet its lock held."""
    real, calls = finishing.write.look, []

    def look(*args, **kwargs):
        if sys._getframe(1).f_code.co_name == "_finish_gated":
            calls.append(1)
            if len(calls) == at:
                raise Locked(Path("round.lock"), 4321, 0.1)
        return real(*args, **kwargs)

    monkeypatch.setattr(finishing.write, "look", look)


@pytest.mark.parametrize("at", [1, 2])
def test_a_round_lock_held_before_finish_recorded_anything_exits_75(ready, repo,
                                                                   monkeypatch, at):
    path, _tree = ready
    before, main_head = events(path), repo.rev("main")
    _locked_look(monkeypatch, at)

    assert main(["finish", ROUND, "B1"]) == 75

    assert events(path) == before and repo.rev("main") == main_head
    assert lock_ref(repo) is None


def test_a_round_lock_held_after_an_action_ran_exits_3(ready, repo, monkeypatch):
    _path, tree = ready

    def held(*args, **kwargs):
        raise Locked(Path("round.lock"), 4321, 0.1)

    monkeypatch.setattr(finishing, "_record_done", held)

    assert main(["finish", ROUND, "B1"]) == 3

    assert repo.git("merge-base", "--is-ancestor", tree.rev(), "main") == ""


# -- what a landed build leaves ----------------------------------------------------------------

def handed_in(path: Path, owed: str) -> None:
    log.append(path, "build.handed_in", {"stage": "B1", "state": "done", "left": "",
                                         "owed": owed, "block": "report"}, by="coder")


def put_off() -> tuple:
    from moxi_rounds import later

    return later.read("proj-a")[1].items


def test_a_landing_whose_hand_in_owes_something_leaves_one_due_item_its_lead_hears(
        ready, monkeypatch):
    from moxi import cli
    from test_later import Comms

    from moxi_rounds import later, later_look

    path, _tree = ready
    # The round closes with its one stage finished, so the project's lead hears.
    assert cli.main(["projects", "set", "proj-a", "--lead", "lead-x"]) == 0
    handed_in(path, "a run on the Mac")

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.later is None and done.event is not None
    (item,) = put_off()
    assert (item.state, item.why, item.round, item.until) == (
        later.DUE_STATE, later.LANDED, ROUND, (f"{ROUND}:B1",))
    assert item.text == "B1 landed. Its builder says this is still owed: a run on the Mac."
    monkeypatch.setattr(later, "_queue_owner", lambda: None)
    comms, said = Comms(), []
    for _look in range(3):
        later_look.look(comms=comms, say=said.append)
    assert comms.calls, said
    [call] = comms.calls
    assert call["to"] == ["lead-x"]
    assert "a run on the Mac" in call["text"]
    assert "small-fix list" in call["text"] and "moxi rounds fix add proj-a" in call["text"]


@pytest.mark.parametrize("owed", ["none", None])
def test_a_landing_that_owes_nothing_leaves_no_item(ready, owed):
    path, _tree = ready
    if owed is not None:
        handed_in(path, owed)

    done = finishing.finish(ROUND, "B1", by="coder")

    assert done.event is not None and done.later is None
    assert put_off() == ()


@pytest.mark.parametrize("cutoff", ["later.added", "later.due", "finish.done"])
def test_a_finish_cut_off_while_recording_its_item_can_be_retried(ready, repo, monkeypatch,
                                                                  cutoff):
    from moxi_rounds import later

    path, _tree = ready
    handed_in(path, "a run on the Mac")
    append = log.append

    def interrupted(path, kind, fields, **keys):
        if kind == cutoff:
            raise KeyboardInterrupt
        return append(path, kind, fields, **keys)

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(log, "append", interrupted)
        finishing.finish(ROUND, "B1", by="coder")

    landing = repo.rev("main")
    assert of_type(path, "finish.done") == []
    finishing.finish(ROUND, "B1", by="coder")

    (item,) = put_off()
    assert (item.id, item.state, item.why) == ("D1", later.DUE_STATE, later.LANDED)
    assert build_of(path).ended == builds.FINISHED
    assert repo.rev("main") == landing


def test_a_second_finish_of_a_landing_that_left_an_item_writes_no_second_one(ready):
    path, _tree = ready
    handed_in(path, "a run on the Mac")
    finishing.finish(ROUND, "B1", by="coder")
    project_log = log.project_log(path.parent.parent)
    before = log.read(project_log)

    with pytest.raises(Refused):
        finishing.finish(ROUND, "B1", by="coder")

    assert log.read(project_log) == before
    assert [item.id for item in put_off()] == ["D1"]


@pytest.mark.parametrize("kind", ["later.added", "later.due"])
@pytest.mark.parametrize("queued", [False, True], ids=["direct", "queued"])
def test_a_reminder_append_error_is_reported_and_the_finish_continues(
        next_stage, repo, monkeypatch, capsys, kind, *, queued):
    from moxi import cli
    from test_later import Comms

    from moxi_rounds import later, later_look

    path, tree = next_stage
    tip = tree.rev()
    handed_in(path, "a run on the Mac")
    append = log.append

    def broken(path, name, fields, **keys):
        if name == kind:
            raise OSError("the reminder is unwritable")
        return append(path, name, fields, **keys)

    with monkeypatch.context() as patch:
        patch.setattr(log, "append", broken)
        if queued:
            repo.git("merge", "--no-ff", "-m", "Merge branch 'work'", "work")
            done = finishing.finish_member(ROUND, "B1", tip=tip, by="lander",
                                           settings=own.load())
            assert done.event is not None
            warning = done.later
        else:
            assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0
            warning = capsys.readouterr().out

    assert f"could not record {kind} for what B1 leaves" in warning
    assert "the reminder is unwritable" in warning
    assert build_of(path).ended == builds.FINISHED
    assert (repo.root / "work.txt").is_file()
    assert not tree.root.exists() and repo.git("branch", "--list", "work") == ""
    assert any(one["stage"] == "B2" for one in of_type(path, "build.commissioned"))

    if kind == "later.added":
        assert put_off() == ()
        assert [one for one in log.read(log.project_log(path.parent.parent))
                if one["type"] == kind] == []
        return

    (item,) = put_off()
    assert item.state == later.WAITING
    if queued:
        assert finishing.finish_member(ROUND, "B1", tip=tip, by="lander",
                                       settings=own.load()) is None
    else:
        with pytest.raises(Refused):
            finishing.finish(ROUND, "B1", by="coder")
    assert put_off() == (item,)
    assert cli.main(["projects", "set", "proj-a", "--lead", "lead-x"]) == 0
    comms = Comms()
    for _look in range(2):
        later_look.look(comms=comms)
    (due,) = put_off()
    assert (due.id, due.state, due.why) == (item.id, later.DUE_STATE, later.LANDED)
    (call,) = comms.calls
    assert call["to"] == ["lead-x"]
    assert "a run on the Mac" in call["text"] and "small-fix list" in call["text"]


def test_a_finish_done_append_error_is_still_an_error(ready, monkeypatch):
    path, _tree = ready
    handed_in(path, "a run on the Mac")
    append = log.append

    def broken(path, kind, fields, **keys):
        if kind == "finish.done":
            raise OSError("the finish record is unwritable")
        return append(path, kind, fields, **keys)

    monkeypatch.setattr(log, "append", broken)
    with pytest.raises(OSError, match="the finish record is unwritable"):
        finishing.finish(ROUND, "B1", by="coder")

    assert of_type(path, "finish.done") == []
    assert [item.id for item in put_off()] == ["D1"]


def test_an_item_that_cant_be_made_never_holds_the_finish_and_is_said(ready, monkeypatch,
                                                                       capsys):
    from moxi_rounds import later

    path, _tree = ready
    handed_in(path, "a run on the Mac")

    def broken(*args, **kwargs):
        raise RuntimeError("the list is broken")

    monkeypatch.setattr(later, "landed_entries", broken)
    assert main(["finish", ROUND, "B1", "--as", "coder"]) == 0

    out = capsys.readouterr().out
    assert build_of(path).ended == builds.FINISHED
    assert "later: what B1 leaves could not be put on the list of proj-a" in out
    assert "the list is broken" in out and "moxi rounds later add" in out
    assert put_off() == ()
