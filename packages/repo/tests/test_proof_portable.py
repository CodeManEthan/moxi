"""Commit-proof primitives that run on every CI operating system."""

from __future__ import annotations

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from moxi_repo import proof_record
from moxi_repo.commit_proof import replay_pass
from moxi_repo.proof_change import change_of


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update({
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "proof test",
        "GIT_AUTHOR_EMAIL": "proof@example.invalid",
        "GIT_COMMITTER_NAME": "proof test",
        "GIT_COMMITTER_EMAIL": "proof@example.invalid",
    })
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          text=True, env=env, check=False, timeout=60)
    if check and done.returncode != 0:
        raise AssertionError(done.stderr)
    return done


@pytest.fixture
def portable_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "proof repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "README").write_text("start\n", encoding="utf-8")
    _git(repo, "add", "README")
    _git(repo, "commit", "-q", "-m", "start")
    return repo


def test_a_pruned_start_tip_does_not_hide_surviving_history(portable_repo: Path):
    base = _git(portable_repo, "rev-parse", "HEAD").stdout.strip()
    _git(portable_repo, "switch", "-q", "-c", "abandoned")
    (portable_repo / "gone").write_text("gone\n", encoding="utf-8")
    _git(portable_repo, "add", "gone")
    _git(portable_repo, "commit", "-q", "-m", "abandoned")
    abandoned = _git(portable_repo, "rev-parse", "HEAD").stdout.strip()
    proof_record.start(portable_repo)

    _git(portable_repo, "switch", "-q", "main")
    _git(portable_repo, "branch", "-D", "abandoned")
    _git(portable_repo, "reflog", "expire", "--expire=now", "--all")
    _git(portable_repo, "gc", "--prune=now")

    assert _git(portable_repo, "cat-file", "-e", abandoned, check=False).returncode != 0
    assert proof_record.read(portable_repo).before(portable_repo, base)


def test_record_path_and_lock_work_with_native_paths(portable_repo: Path):
    proof_record.start(portable_repo)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda n: proof_record.append(portable_repo, {"commit": str(n)}),
                      range(20)))

    path = proof_record.record_path(portable_repo)
    assert path == (portable_repo / ".git" / "moxi-repo" / "commit-proof.jsonl").resolve()
    assert set(proof_record.read(portable_repo).proved) == {str(n) for n in range(20)}
    assert len(path.read_text(encoding="utf-8").splitlines()) == 21


def test_change_and_replay_message_checks_are_platform_neutral(portable_repo: Path):
    (portable_repo / "note").write_text("one\n", encoding="utf-8")
    _git(portable_repo, "add", "note")
    _git(portable_repo, "commit", "-q", "-m", "note")

    assert change_of(portable_repo, "HEAD")
    assert replay_pass("change\n\nCommit-Check: aaaaaaaaaaaa\n",
                       "aaaaaaaaaaaa", "#", ":") == "line"
    assert replay_pass("change\n", "aaaaaaaaaaaa", "#", ":") == "replay"
