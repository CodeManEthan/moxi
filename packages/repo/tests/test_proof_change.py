"""A commit change's stable patch identifier."""

from __future__ import annotations

from conftest import change, commit, git, head

from moxi_repo.proof_change import change_of, reverse_change_of


def test_the_same_change_has_one_id_and_whitespace_changes_it(demo):
    repo = demo.repo()
    change(repo, "one.txt", "hello\n")
    assert commit(repo).returncode == 0
    first = head(repo)
    git(repo, "revert", "--no-edit", first)
    change(repo, "one.txt", "hello\n")
    assert commit(repo).returncode == 0
    second = head(repo)
    assert change_of(repo, first) == change_of(repo, second)

    git(repo, "revert", "--no-edit", second)
    change(repo, "one.txt", "hello \n")
    assert commit(repo).returncode == 0
    assert change_of(repo, head(repo)) != change_of(repo, first)


def test_moving_diff_context_does_not_change_the_id(demo):
    repo = demo.repo()
    (repo / "list.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    git(repo, "add", "list.txt")
    git(repo, "commit", "-q", "-m", "add list")
    git(repo, "checkout", "-q", "-b", "side")
    (repo / "list.txt").write_text("one\nTWO\nthree\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "change middle")
    before = head(repo)
    git(repo, "checkout", "-q", "main")
    (repo / "list.txt").write_text("zero\none\ntwo\nthree\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "add nearby line")
    git(repo, "checkout", "-q", "side")
    git(repo, "rebase", "main")
    assert change_of(repo, before) == change_of(repo, head(repo))


def test_root_empty_and_merge_commits(demo):
    root_repo = demo.repo("root", commit=False)
    change(root_repo)
    git(root_repo, "commit", "-q", "-m", "root")
    assert change_of(root_repo, "HEAD")
    git(root_repo, "commit", "-q", "--allow-empty", "-m", "empty")
    assert change_of(root_repo, "HEAD") is None

    repo = demo.repo("merge")
    git(repo, "checkout", "-q", "-b", "side")
    change(repo, "side.txt")
    git(repo, "commit", "-q", "-m", "side")
    git(repo, "checkout", "-q", "main")
    change(repo, "main.txt")
    git(repo, "commit", "-q", "-m", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "merge", "side")
    assert change_of(repo, "HEAD") is None


def test_a_reverts_change_is_the_originals_reverse_change(demo):
    repo = demo.repo()
    change(repo)
    git(repo, "commit", "-q", "-m", "change")
    original = head(repo)
    git(repo, "revert", "--no-edit", original)
    assert change_of(repo, "HEAD") == reverse_change_of(repo, original)
