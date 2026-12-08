"""The git reader's kept answers: a read only the commit graph decides runs git
once, however often the queue's passes ask it; a branch's position is read fresh
every time, because it moves."""

from __future__ import annotations

import shutil

import pytest
from conftest import GitRepo

from moxi import proc
from moxi_rounds import gitreads
from moxi_rounds.gitreads import Git


@pytest.fixture
def counted(monkeypatch):
    calls = []
    real_run = proc.run

    def counting(argv, **kwargs):
        calls.append(list(argv))
        return real_run(argv, **kwargs)

    monkeypatch.setattr(gitreads.proc, "run", counting)
    gitreads._MEMO.clear()
    yield calls
    gitreads._MEMO.clear()


def test_a_graph_read_runs_git_once(git_repo, counted):
    head = git_repo.commit("a.txt")
    git = Git(git_repo.root)
    assert git.tree(head) == git.tree(head)
    assert git.committed_at(head) == git.committed_at(head)
    assert git.parents(head) == git.parents(head)
    assert git.present([head]) == git.present([head]) == (head,)
    assert git.is_ancestor(head, head) and git.is_ancestor(head, head)
    assert git.merge_bases(head, head) == git.merge_bases(head, head)
    assert git.between(head, head) == git.between(head, head) == []
    assert git.changed_paths(head, head) == git.changed_paths(head, head)
    trees = [c for c in counted if "rev-parse" in c and any("^{tree}" in a for a in c)]
    assert len(trees) == 1, counted


def test_a_branch_position_is_read_fresh(git_repo, counted):
    git = Git(git_repo.root)
    first = git.branch("main")
    head = git_repo.commit("b.txt")
    assert git.branch("main") == head != first
    reads = [c for c in counted if "refs/heads/main^{commit}" in " ".join(c)]
    assert len(reads) == 2, counted


def test_a_commit_the_repo_lacks_is_asked_again_once_it_arrives(git_repo, counted):
    base = git_repo.rev()
    other = GitRepo(git_repo.root.parent / "other")
    shutil.copytree(git_repo.root, other.root, symlinks=True)
    later = other.commit("later.txt")
    git = Git(git_repo.root)
    assert git.present([base, later]) == (base,)
    assert git.oldest_past(base, later) is None
    git_repo.git("fetch", "-q", str(other.root), "main")
    assert git.present([base, later]) == (base, later)
    assert git.oldest_past(base, later) == later
