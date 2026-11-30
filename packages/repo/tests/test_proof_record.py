"""The shared append-only commit-proof record."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from conftest import git, head

from moxi_repo import api, gitconf, proof_record

PIECE = "repo/commit-proof"
REPLAY = "repo/commit-proof-replay"


def test_start_records_branch_and_linked_work_tree_tips(demo):
    repo = demo.repo()
    main = head(repo)
    git(repo, "branch", "other")
    linked = demo.tmp / "linked"
    git(repo, "worktree", "add", "-q", "-b", "linked", str(linked))
    (linked / "linked.txt").write_text("linked\n", encoding="utf-8")
    git(linked, "add", "linked.txt")
    git(linked, "commit", "-q", "-m", "linked")

    entry = proof_record.start(repo)
    assert entry["tips"] == sorted({main, head(linked)})
    assert proof_record.record_path(repo) == proof_record.record_path(linked)


def test_adding_twice_starts_once_and_readding_starts_again(demo):
    repo = demo.repo()
    original = head(repo)
    api.add(repo, [PIECE])
    api.add(repo, [PIECE])
    assert len(proof_record.read(repo).starts) == 1
    git(repo, "commit", "-q", "--allow-empty", "-m", "later",
        env={"MOXI_REPO_COMMITTER": "test/commit"})
    later = head(repo)
    api.remove(repo, [PIECE])
    api.add(repo, [PIECE])
    record = proof_record.read(repo)
    assert len(record.starts) == 2
    assert record.before(repo, original) and record.before(repo, later)
    git(repo, "commit", "-q", "--allow-empty", "-m", "after",
        env={"MOXI_REPO_COMMITTER": "test/commit"})
    assert not record.before(repo, head(repo))


def test_readding_repairs_a_partial_add_that_failed_before_the_first_start(demo):
    repo = demo.repo()
    start = proof_record.start
    calls = 0

    def fail_once(top):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("record is unavailable")
        return start(top)

    demo.mp.setattr(proof_record, "start", fail_once)
    try:
        api.add(repo, [PIECE])
    except api.Failure as exc:
        assert exc.partial and "could not start" in exc.text
    else:
        raise AssertionError("the failed record start passed")

    api.add(repo, [PIECE])
    assert len(proof_record.read(repo).starts) == 1


def test_append_is_whole_across_threads_and_bad_lines_are_skipped(demo):
    repo = demo.repo()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda n: proof_record.append(repo, {"commit": str(n)}), range(20)))
    path = proof_record.record_path(repo)
    with path.open("a", encoding="utf-8") as fh:
        fh.write("not json\n")
    assert len(path.read_text(encoding="utf-8").splitlines()) == 21
    assert set(proof_record.read(repo).proved) == {str(n) for n in range(20)}
    for line in path.read_text(encoding="utf-8").splitlines()[:-1]:
        assert isinstance(json.loads(line), dict)


def test_the_replay_piece_can_be_added_but_not_removed_alone(demo):
    repo = demo.repo()
    api.add(repo, [REPLAY])
    assert REPLAY in gitconf.read(gitconf.resolve(repo)).pieces
    try:
        api.remove(repo, [REPLAY])
    except api.Usage as exc:
        assert f"remove {repo} {PIECE}" in exc.text
    else:
        raise AssertionError("removing the replay piece alone passed")
