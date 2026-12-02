"""Proof preserved by git's rewritten commits."""

from __future__ import annotations

import pytest

from conftest import POSIX_ONLY, change, commit, git, head

from moxi_repo import api, proof_record
from moxi_repo.proof_change import change_of

pytestmark = POSIX_ONLY

PIECE = "repo/commit-proof"


def _record(repo, commit_id: str) -> None:
    tree = git(repo, "rev-parse", f"{commit_id}^{{tree}}").stdout.strip()
    proof_record.append(repo, {"commit": commit_id, "tree": tree,
                               "change": change_of(repo, commit_id), "how": "line",
                               "at": "2026-01-01T00:00:00+00:00"})


def test_message_only_amend_records_replay_once(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo)
    line = api.rules(repo)[-1]
    assert commit(repo, message=f"change\n\n{line}").returncode == 0
    old = head(repo)
    _record(repo, old)
    done = git(repo, "commit", "--amend", "--no-verify", "-q", "-m", "new message")
    assert done.returncode == 0, done.stderr
    new = head(repo)
    entry = proof_record.read(repo).proved[new]
    assert entry["how"] == "replay" and entry["from"] == [old]
    before = proof_record.record_path(repo).read_text(encoding="utf-8")
    from moxi_repo.pieces import HookContext
    from moxi_repo.proof_companions import post_rewrite

    ctx = HookContext("post-rewrite", ("amend",), f"{old} {new}\n".encode())
    ctx._where = type("Where", (), {"load": lambda self: type("Found", (), {
        "root": str(repo), "git_dir": str(repo / ".git"), "common_dir": str(repo / ".git")
    })()})()
    assert post_rewrite(ctx).kind == "ok"
    assert proof_record.record_path(repo).read_text(encoding="utf-8") == before


def test_an_unproved_amend_is_not_recorded(demo):
    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo)
    assert commit(repo, "--no-verify", message="unproved").returncode == 0
    old = head(repo)
    git(repo, "commit", "--amend", "--no-verify", "-q", "-m", "new message")
    assert head(repo) not in proof_record.read(repo).proved
    assert old not in proof_record.read(repo).proved


def test_a_replay_append_failure_records_a_fix_for_the_main_piece(demo):
    from tests.test_records import doctor_records, key

    repo = demo.repo()
    api.add(repo, [PIECE])
    change(repo)
    assert commit(repo, message=f"change\n\n{api.rules(repo)[-1]}").returncode == 0
    path = proof_record.record_path(repo)
    path.chmod(0o400)

    done = git(repo, "commit", "--amend", "--no-verify", "-q", "-m", "reword")

    assert done.returncode == 0
    record = doctor_records()[key(repo, "repo/commit-proof-replay")]
    assert f"git-hooks remove {repo} {PIECE}" in record["fix"]
    assert "repo/commit-proof-replay" not in record["fix"]
