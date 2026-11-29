"""Pending commit passes recorded after git makes the commit."""

from __future__ import annotations

from conftest import POSIX_ONLY, change, commit, git, head

from moxi_repo import api, proof_record

pytestmark = POSIX_ONLY

PIECE = "repo/commit-proof"


def _line(repo) -> str:
    return api.rules(repo)[-1]


def _message(line: str, subject: str = "change") -> str:
    return f"{subject}\n\n{line}"


def test_line_commits_and_amends_are_recorded(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo)
    assert commit(repo, message=_message(_line(repo))).returncode == 0
    first = head(repo)
    assert api.proof(repo, first).commits[0].how == "line"

    done = commit(repo, "--amend", message=_message(_line(repo), "amended"))
    assert done.returncode == 0, done.stderr
    amended = head(repo)
    assert amended != first and api.proof(repo, amended).commits[0].how == "line"
    assert first in proof_record.read(repo).proved

    done = commit(repo, "--allow-empty", message=_message(_line(repo), "empty"))
    assert done.returncode == 0, done.stderr
    assert api.proof(repo, "HEAD").commits[0].how == "line"


def test_commit_all_path_and_linked_work_tree_are_recorded(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo, "all.txt")
    assert commit(repo, "-a", message=_message(_line(repo))).returncode == 0
    change(repo, "path.txt")
    assert commit(repo, "path.txt", message=_message(_line(repo))).returncode == 0

    linked = demo.tmp / "linked"
    git(repo, "worktree", "add", "-q", "-b", "linked", str(linked))
    change(linked, "linked.txt")
    assert commit(linked, message=_message(_line(linked))).returncode == 0
    assert api.proof(linked, "HEAD").commits[0].how == "line"
    assert proof_record.record_path(linked) == proof_record.record_path(repo)
    assert not proof_record.pending_path(git(linked, "rev-parse", "--git-dir").stdout.strip()
                                         ).exists()


def test_committer_and_no_verify_commits_read_differently(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo)
    done = commit(repo, message="committer", env={"MOXI_REPO_COMMITTER": "test/save"})
    assert done.returncode == 0, done.stderr
    assert api.proof(repo, "HEAD").commits[0].how == "committer"
    change(repo, "unproved.txt")
    assert commit(repo, "--no-verify", message="unproved").returncode == 0
    assert api.proof(repo, "HEAD").commits[0].how == "unproved"


def test_a_pending_write_failure_refuses_before_the_message_changes(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo)
    line = _line(repo)
    pending_dir = repo / ".git" / "moxi-repo"
    saved = repo / ".git" / "moxi-repo-saved"
    pending_dir.rename(saved)
    pending_dir.write_text("not a folder\n", encoding="utf-8")
    done = commit(repo, message=_message(line))
    assert done.returncode != 0 and "pending pass" in done.stderr
    assert line in (repo / ".git" / "COMMIT_EDITMSG").read_text(encoding="utf-8")


def test_a_failed_record_append_records_and_leaves_the_commit_unproved(demo):
    from tests.test_records import OPEN, left

    repo = demo.repo()
    api.add(repo, [PIECE])
    path = proof_record.record_path(repo)
    path.unlink()
    path.mkdir()
    change(repo)
    done = commit(repo, message=_message(_line(repo)))
    assert done.returncode == 0
    assert "could not append commit proof" not in done.stderr
    assert left(repo, "repo/commit-proof-record") == OPEN
    assert api.proof(repo, "HEAD").commits[0].how == "unproved"


def test_a_nonmatching_pending_pass_is_removed_without_a_record(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    proof_record.write_pending(repo / ".git", {
        "tree": git(repo, "rev-parse", "HEAD^{tree}").stdout.strip(),
        "how": "line", "head": "0" * 40, "at": "2026-01-01T00:00:00+00:00",
    })
    change(repo)
    git(repo, "commit", "-q", "--no-verify", "-m", "unproved")
    assert not proof_record.pending_path(repo / ".git").exists()
    assert head(repo) not in proof_record.read(repo).proved


def test_a_clean_merge_has_no_pending_pass_and_reads_as_merge(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    git(repo, "checkout", "-q", "-b", "side")
    change(repo, "side.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "side")
    git(repo, "checkout", "-q", "main")
    change(repo, "main.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "main")
    done = git(repo, "merge", "-q", "--no-ff", "-m", "merge", "side")
    assert done.returncode == 0, done.stderr
    assert not proof_record.pending_path(repo / ".git").exists()
    assert api.proof(repo, "HEAD").commits[0].how == "merge"


def test_rebased_recorded_commits_keep_proof(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    git(repo, "checkout", "-q", "-b", "side")
    for name in ("one.txt", "two.txt"):
        change(repo, name)
        assert commit(repo, message=_message(_line(repo), name)).returncode == 0
    git(repo, "checkout", "-q", "main")
    change(repo, "nearby.txt")
    git(repo, "commit", "-q", "--no-verify", "-m", "move main")
    git(repo, "checkout", "-q", "side")
    done = git(repo, "rebase", "main")
    assert done.returncode == 0, done.stderr
    commits = git(repo, "rev-list", "--reverse", "main..side").stdout.split()
    assert [api.proof(repo, commit_id).commits[0].how for commit_id in commits] == [
        "replay", "replay"]
