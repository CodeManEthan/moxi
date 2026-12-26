"""`moxi rounds merge-target`: the target merged into a build's branch in its worktree,
the generated files a merge left conflicted rebuilt, a source conflict left for the
builder and continued, a failed rebuild put back as git's merge left it, and each
refusal."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

import generated_kit as kit
import settled_kit
from moxi_rounds import commissioning, log, merging, opening, rebuilding
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused

ROUND = "proj-a/a-round"
MESSAGE = "Merge branch 'main' into work"
NO_HOOKS = pytest.mark.skipif(sys.platform == "win32",
                              reason="the test's hook is a script git runs by its #! line")


@pytest.fixture
def repo(git_repo, tmp_path, monkeypatch):
    from moxi import cli, modules

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    monkeypatch.setattr(modules, "available", lambda name: name != "repo")
    kit.start(git_repo)
    return git_repo


@pytest.fixture
def configure(write_config):
    def write(*modes: str, has_generated_files: bool = True, merged: str = "") -> None:
        table = kit.generated_files(*modes)
        write_config(f"[projects.proj-a]\n{merged}\n" + (
            f"generated_files = {{ paths = {json.dumps(table['paths'])}, "
            f"commands = {json.dumps(table['commands'])} }}\n" if has_generated_files else ""))

    write()
    return write


@pytest.fixture
def tree(repo, configure, tmp_path, capsys):
    """B1's worktree, commissioned on `work` from `main`, with a commit that changes
    `src/a.txt` and rebuilds."""
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    tree = type(repo)(made.worktree)
    kit.edit(tree, "a.txt", "the build's a")
    capsys.readouterr()
    return tree


def unmerged(tree) -> list[str]:
    return rebuilding.unmerged(rebuilding.Git(tree.root))


def merging_head(tree) -> bool:
    return rebuilding.Git(tree.root)._run("rev-parse", "--verify", "--quiet",
                                          "MERGE_HEAD", ok=(0, 1))[0] == 0


def parents(repo, commit: str) -> list[str]:
    return repo.git("rev-list", "--parents", "-n", "1", commit).split()[1:]


# -- fresh runs ------------------------------------------------------------------------------

def test_a_clean_merge_is_made_by_git_and_a_second_run_finds_it_there(repo, tree):
    repo.commit("README", "the target's own readme")
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.MERGED and done.holds_target
    assert parents(tree, done.commit)[1] == repo.rev("main")
    assert tree.git("log", "-1", "--format=%B") == MESSAGE
    again = merging.merge_target(ROUND, "B1")
    assert again.outcome == merging.ALREADY and again.commit == done.commit


def test_a_conflict_on_generated_files_alone_is_rebuilt_into_the_merge(repo, tree):
    kit.edit(repo, "b.txt", "the target's b")
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.REBUILT
    assert kit.STAMP in done.rebuilt
    assert done.no_line == "the repo module is not installed"
    assert parents(tree, done.commit) == [parents(tree, done.commit)[0], repo.rev("main")]
    assert tree.git("log", "-1", "--format=%B") == MESSAGE
    assert kit.status(tree) == ""
    stamp = (tree.root / kit.STAMP).read_bytes()
    kit.build(tree)
    assert (tree.root / kit.STAMP).read_bytes() == stamp


def test_a_source_conflict_is_left_for_the_builder_and_continued_after(repo, tree):
    kit.edit(repo, "a.txt", "the target's a")
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.CONFLICT and not done.holds_target
    assert done.sources == ("src/a.txt",)
    assert set(done.generated_paths) == {kit.STAMP, "out/a.gen"}
    assert merging_head(tree) and set(unmerged(tree)) == {"src/a.txt", kit.STAMP,
                                                          "out/a.gen"}
    (tree.root / "src" / "a.txt").write_text("both a's\n", encoding="utf-8")
    tree.git("add", "src/a.txt")
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.REBUILT
    assert set(done.rebuilt) == {kit.STAMP, "out/a.gen"}
    assert (tree.root / "out" / "a.gen").read_text(encoding="utf-8") == "BOTH A'S\n"
    assert tree.git("log", "-1", "--format=%B") == MESSAGE
    assert parents(tree, done.commit)[1] == repo.rev("main")
    assert kit.status(tree) == ""


def test_a_continuing_run_rebuilds_outputs_git_merged_cleanly(repo, tree):
    kit.edit(repo, "a.txt", "the target's a")
    assert merging.merge_target(ROUND, "B1").outcome == merging.CONFLICT
    (tree.root / "src" / "a.txt").write_text("both a's\n", encoding="utf-8")
    tree.git("add", "src/a.txt")
    for path in (kit.STAMP, "out/a.gen"):
        tree.git("checkout", "--theirs", "--", path)
        tree.git("add", "--", path)
    assert unmerged(tree) == []
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.REBUILT
    assert (tree.root / "out" / "a.gen").read_text(encoding="utf-8") == "BOTH A'S\n"


# -- a failed rebuild ------------------------------------------------------------------------

def test_a_failed_rebuild_puts_the_merge_back_and_a_fixed_source_runs_again(
        repo, tree, configure):
    configure("fail-on-b")
    kit.edit(repo, "b.txt", "round b")
    first = merging.merge_target(ROUND, "B1")
    assert first.outcome == merging.FAILED
    assert first.failure == f"{kit.command('fail-on-b')!r} exited 4: b does not build"
    assert "b does not build" in first.output
    left = (tree.root / kit.STAMP).read_bytes()
    assert b"<<<<<<<" in left
    assert merging_head(tree) and unmerged(tree) == [kit.STAMP]
    assert not (tree.root / "out" / "junk.gen").exists()
    second = merging.merge_target(ROUND, "B1")
    assert second.outcome == merging.FAILED
    assert (tree.root / kit.STAMP).read_bytes() == left and unmerged(tree) == [kit.STAMP]
    (tree.root / "src" / "b.txt").write_text("b, fixed\n", encoding="utf-8")
    tree.git("add", "src/b.txt")
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.REBUILT
    assert (tree.root / "out" / "b.gen").read_text(encoding="utf-8") == "B, FIXED\n"
    assert kit.status(tree) == ""


@NO_HOOKS
def test_a_hook_refusing_after_the_rebuild_was_staged_leaves_the_merges_conflict(repo,
                                                                                tree):
    kit.edit(repo, "a.txt", "the target's a")
    assert merging.merge_target(ROUND, "B1").outcome == merging.CONFLICT
    (tree.root / "src" / "a.txt").write_text("both a's\n", encoding="utf-8")
    tree.git("add", "src/a.txt")
    left = {path: (tree.root / path).read_bytes() for path in (kit.STAMP, "out/a.gen")}
    stages = tree.git("ls-files", "-s", "--", "out")
    hooks = Path(tree.git("rev-parse", "--git-path", "hooks"))
    hook_dir = hooks if hooks.is_absolute() else tree.root / hooks
    hook_dir.mkdir(parents=True, exist_ok=True)
    (hook_dir / "pre-commit").write_text(f"#!{sys.executable}\nimport sys\n"
                                         "print('not today')\nsys.exit(1)\n",
                                         encoding="utf-8")
    (hook_dir / "pre-commit").chmod(0o755)
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.FAILED
    assert done.failure.startswith("the commit was refused: not today")
    assert tree.git("ls-files", "-s", "--", "out") == stages
    assert set(unmerged(tree)) == {kit.STAMP, "out/a.gen"}
    assert {path: (tree.root / path).read_bytes() for path in left} == left
    assert tree.git("diff", "--cached", "--name-only", "--", "src") == "src/a.txt"
    (hook_dir / "pre-commit").unlink()
    assert merging.merge_target(ROUND, "B1").outcome == merging.REBUILT


# -- settled files ----------------------------------------------------------------------------

def news_on_both(repo, tree) -> None:
    """The settling command on both branches, and news of its own on each."""
    settled_kit.start(repo)
    tree.git("merge", "-q", "--no-edit", "main")
    tree.commit("news.txt", settled_kit.news("the build's"))
    repo.commit("news.txt", settled_kit.news("the target's"))


SETTLED = "# the target's | the build's\nold\nthe build's\nthe target's\n"


@pytest.mark.parametrize("has_generated_files", [False, True])
def test_a_clean_merge_settles_the_settled_files_with_the_sides_told_apart(
        repo, tree, configure, has_generated_files, monkeypatch, capsys):
    configure(has_generated_files=has_generated_files, merged=settled_kit.table())
    news_on_both(repo, tree)
    monkeypatch.chdir(tree.root)
    assert main(["merge-target"]) == 0
    said = capsys.readouterr().out.splitlines()
    assert said[0].startswith(f"merged main at {repo.rev('main')[:12]}: ")
    assert said[1:] == ["settled: news.txt",
                        "no Commit-Check line: the repo module is not installed"]
    assert (tree.root / "news.txt").read_bytes().decode() == SETTLED
    assert parents(tree, tree.rev())[1] == repo.rev("main")
    assert tree.git("log", "-1", "--format=%B") == MESSAGE and kit.status(tree) == ""


def test_a_settling_that_fails_leaves_the_merge_and_a_second_run_finishes_it(
        repo, tree, configure, monkeypatch, capsys):
    configure(has_generated_files=False, merged=settled_kit.table("fail"))
    news_on_both(repo, tree)
    before = tree.rev()
    monkeypatch.chdir(tree.root)
    assert main(["merge-target"]) == 1
    said = capsys.readouterr().out
    assert "settling files failed: " in said
    assert "exited 3: the news can't be sorted" in said and "fix the command" in said
    assert merging_head(tree) and tree.rev() == before
    configure(has_generated_files=False, merged=settled_kit.table())
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.MERGED and done.rebuilt == ("news.txt",)
    assert (tree.root / "news.txt").read_bytes().decode() == SETTLED


def test_a_source_resolved_by_hand_and_the_settled_files_are_settled_in_one_commit(
        repo, tree, configure):
    configure(merged=settled_kit.table())
    news_on_both(repo, tree)
    kit.edit(repo, "a.txt", "the target's a")
    assert merging.merge_target(ROUND, "B1").outcome == merging.CONFLICT
    (tree.root / "src" / "a.txt").write_text("both a's\n", encoding="utf-8")
    tree.git("add", "src/a.txt")
    done = merging.merge_target(ROUND, "B1")
    assert done.outcome == merging.REBUILT and "news.txt" in done.rebuilt
    assert (tree.root / "news.txt").read_bytes().decode() == SETTLED
    assert (tree.root / "out" / "a.gen").read_text(encoding="utf-8") == "BOTH A'S\n"


def test_a_command_that_commits_leaves_the_worktree_as_it_left_it_with_the_way_back(
        repo, tree, configure, monkeypatch, capsys):
    configure(has_generated_files=False, merged=settled_kit.table("commit"))
    news_on_both(repo, tree)
    before = tree.rev()
    monkeypatch.chdir(tree.root)
    assert main(["merge-target"]) == 1
    said = capsys.readouterr().out
    assert f"a command committed or ended the merge: HEAD was {before} and is " in said
    assert f"git reset --hard {before} in " in said and "git merge --abort" not in said
    # Not put back: the saved index would be laid over the command's commit.
    assert tree.rev() != before and not merging_head(tree) and kit.status(tree) == ""
    tree.git("reset", "-q", "--hard", before)
    configure(has_generated_files=False, merged=settled_kit.table())
    assert merging.merge_target(ROUND, "B1").outcome == merging.MERGED
    assert (tree.root / "news.txt").read_bytes().decode() == SETTLED


# -- refusals --------------------------------------------------------------------------------

def refused() -> list[str]:
    with pytest.raises(Refused) as caught:
        merging.merge_target(ROUND, "B1")
    return [one.reason for one in caught.value.unmet]


def test_a_repo_with_no_generated_files_is_refused_with_the_hand_merge(repo, tree,
                                                                       configure):
    configure(has_generated_files=False)
    with pytest.raises(Refused) as caught:
        merging.merge_target(ROUND, "B1")
    (unmet,) = caught.value.unmet
    assert "names no generated_files" in unmet.reason
    assert unmet.fix == "git merge --no-ff main in the build's worktree"


def test_a_change_in_the_worktree_is_refused_before_a_fresh_merge(repo, tree):
    kit.edit(repo, "b.txt", "the target's b")
    (tree.root / "notes.txt").write_text("left\n", encoding="utf-8")
    assert "holds a change not committed" in refused()[0]
    assert not merging_head(tree)


def test_a_continuing_run_refuses_an_unresolved_source_and_an_unstaged_change(repo, tree):
    kit.edit(repo, "a.txt", "the target's a")
    assert merging.merge_target(ROUND, "B1").outcome == merging.CONFLICT
    (tree.root / "src" / "b.txt").write_text("an edit not staged\n", encoding="utf-8")
    reasons = refused()
    assert reasons == ["the merge leaves sources unmerged: src/a.txt",
                       "a change outside generated_files.paths is not staged: src/b.txt"]


def test_a_continuing_run_with_settled_files_alone_refuses_any_change_not_staged(
        repo, tree, configure):
    configure(has_generated_files=False, merged=settled_kit.table())
    news_on_both(repo, tree)
    tree.git("merge", "--no-ff", "--no-commit", "-q", "main")
    (tree.root / "out" / "a.gen").write_text("an edit not staged\n", encoding="utf-8")
    assert refused() == ["a change is not staged: out/a.gen"]


def test_a_merge_of_something_else_is_refused(repo, tree):
    tree.git("switch", "-q", "-c", "other", "HEAD~1")
    tree.commit("src/a.txt", "another a")
    tree.git("switch", "-q", "work")
    assert kit.merge(tree, "other") != 0
    assert "that is not main's head" in refused()[0]


def test_another_branch_checked_out_is_refused(repo, tree):
    tree.git("switch", "-q", "-c", "elsewhere")
    assert "has elsewhere checked out, not the build's branch work" in refused()[0]


def test_a_leftover_that_cant_be_ended_is_refused(repo, tree, monkeypatch):
    kit.edit(repo, "b.txt", "the target's b")
    monkeypatch.setattr(rebuilding, "end_leftovers", lambda place: [4321])
    assert refused() == ["a process of an earlier rebuild of the generated files still "
                         "runs there and could not be ended (pid 4321)"]
    assert not merging_head(tree)


# -- the command -----------------------------------------------------------------------------

def test_the_command_finds_the_build_from_its_worktree_and_exits_by_outcome(
        repo, tree, monkeypatch, capsys):
    monkeypatch.chdir(tree.root)
    kit.edit(repo, "a.txt", "the target's a")
    assert main(["merge-target"]) == 1
    said = capsys.readouterr().out
    assert "conflicts on sources; the merge is left under way" in said
    assert "unmerged sources: src/a.txt" in said
    assert main(["merge-target", ROUND]) == 2
    assert main(["merge-target"]) == 3
    (tree.root / "src" / "a.txt").write_text("both a's\n", encoding="utf-8")
    tree.git("add", "src/a.txt")
    capsys.readouterr()
    assert main(["merge-target", ROUND, "B1", "--as", "coder"]) == 0
    said = capsys.readouterr().out.splitlines()
    assert said[0].startswith(f"merged main at {repo.rev('main')[:12]}, rebuilding the "
                              "generated files: ")
    assert said[-1] == "no Commit-Check line: the repo module is not installed"


def test_a_merge_of_an_older_target_commit_names_it_and_says_the_target_moved_on(
        repo, tree, monkeypatch, capsys):
    monkeypatch.chdir(tree.root)
    kit.edit(repo, "a.txt", "the target's a")
    older = repo.rev("main")
    assert main(["merge-target"]) == 1
    (tree.root / "src" / "a.txt").write_text("both a's\n", encoding="utf-8")
    tree.git("add", "src/a.txt")
    repo.commit("README", "the target moved on")
    newer = repo.rev("main")
    capsys.readouterr()
    assert main(["merge-target"]) == 1
    said = capsys.readouterr().out.splitlines()
    assert said[0].startswith(f"merged main at {older[:12]}, rebuilding the generated "
                              "files: ")
    assert said[-1] == (f"main has moved on to {newer[:12]} since that merge began; next: "
                        "run moxi rounds merge-target again to merge it")
    assert parents(tree, tree.rev())[1] == older
    assert main(["merge-target"]) == 0
    assert capsys.readouterr().out.startswith(f"merged main at {newer[:12]}: ")
    assert parents(tree, tree.rev())[1] == newer
