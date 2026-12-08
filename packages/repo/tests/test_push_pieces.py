"""The push part's pieces: a branch far ahead of its remote goes up as fast-forward pushes of
older commits on its first-parent line, and the piece size halves when one runs out of time."""

from __future__ import annotations

import math
import subprocess
import time
from pathlib import Path

import pytest

import moxi_repo
from moxi_repo import _records, committer
from tests.conftest import POSIX_ONLY, git, head, problems
from tests.test_commit_records import is_open, push_key
from tests.test_committer import make_remote, remote_head, spec, write

pytestmark = POSIX_ONLY

NAME = "demo/snap"


@pytest.fixture
def clock(monkeypatch):
    """The committer's clock, which a test moves on by hand."""
    now = [time.time()]
    monkeypatch.setattr(committer, "_now", lambda: now[0])
    return now


class Cap:
    """A fake push cap over `committer._g`: a push whose range (from the remote-tracking ref,
    or the whole history without one) holds more than `k` commits raises
    `subprocess.TimeoutExpired`; one let through runs and moves the clock on by
    `n * PUSH_TIMEOUT / k` for its n commits. `pushes` holds each push's source, count and
    limit."""

    def __init__(self, monkeypatch, clock, k: int):
        self.k, self.clock = k, clock
        self.pushes: list[tuple[str, int, float]] = []
        real = committer._g
        self.real = real

        def fake(p, *args, **kw):
            if not args or args[0] != "push":
                return real(p, *args, **kw)
            remote, refspec = args[-2], args[-1]
            src, _, dst = refspec.partition(":")
            tracking = f"refs/remotes/{remote}/{dst.removeprefix('refs/heads/')}"
            has = real(p, "rev-parse", "-q", "--verify", tracking).returncode == 0
            n = int(real(p, "rev-list", "--count",
                         f"{tracking}..{src}" if has else src).stdout.strip())
            self.pushes.append((src, n, kw.get("timeout_s")))
            if n > self.k:
                raise subprocess.TimeoutExpired(["git", *args], kw.get("timeout_s"))
            done = real(p, *args, **kw)
            self.clock[0] += n * committer.PUSH_TIMEOUT / self.k
            return done

        monkeypatch.setattr(committer, "_g", fake)


def pile(repo: Path, n: int, *, start: int = 0) -> list[str]:
    """`n` commits made by hand, one file each; their shas, oldest first."""
    shas = []
    for i in range(start, start + n):
        write(repo, f"pile/{i}.md", f"{i}\n")
        git(repo, "add", f"pile/{i}.md")
        git(repo, "commit", "-q", "-m", f"pile {i}")
        shas.append(head(repo))
    return shas


def pushed_repo(demo) -> tuple[Path, Path]:
    """A repo with a remote that holds its first commit, and the spec saved."""
    repo = demo.repo()
    bare = make_remote(demo, repo)
    git(repo, "push", "-q", "origin", "main")
    moxi_repo.save_spec(spec(repo, push="origin", push_backoff_s=300))
    return repo, bare


def entry(repo: Path) -> dict:
    return committer.read_state(repo / ".git")["specs"][NAME]


def tracking(repo: Path) -> str:
    return git(repo, "rev-parse", "refs/remotes/origin/main").stdout.strip()


def run(repo: Path):
    return moxi_repo.commit_saved(repo, NAME)


def test_a_pile_with_no_failure_pushes_whole_and_stores_no_step(demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    shas = pile(repo, 5)
    cap = Cap(monkeypatch, clock, 100)
    result = run(repo)
    assert result.pushed == ("main",) and result.push_error is None
    assert cap.pushes == [("refs/heads/main", 5, committer.PUSH_TIMEOUT)]
    assert remote_head(bare) == shas[-1]
    assert "push_step" not in entry(repo)


def test_a_timed_out_pile_halves_and_the_next_pass_pushes_the_first_half(demo, clock,
                                                                         monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    shas = pile(repo, 10)
    cap = Cap(monkeypatch, clock, 7)
    first = run(repo)
    assert first.pushed == () and first.exit_code == 1
    assert first.push_error == ("main: origin did not answer within 120 s while sending "
                                "10 commits of main; the next try sends 5 commits")
    assert entry(repo)["push_step"] == {"main": {"step": 5}}
    assert is_open(push_key(repo)) == set()
    [row] = problems(f"spec {repo} {NAME} push")
    assert row.state == "warn"
    assert row.detail == ("10 commits on main not pushed to origin; the last push failed: "
                          "origin did not answer within 120 s while sending 10 commits of "
                          "main; the next try sends 5 commits")
    assert [r for r in problems() if r.state == "fail"] == []
    # Within the backoff nothing is pushed.
    clock[0] += 10
    assert run(repo).pushed == () and remote_head(bare) == start
    clock[0] += 300
    second = run(repo)
    assert cap.pushes[-1] == (shas[4], 5, committer.PUSH_TIMEOUT)
    assert remote_head(bare) == shas[4] and tracking(repo) == shas[4]
    assert second.pushed == () and second.push_error is None and second.exit_code == 0
    assert "push" not in entry(repo) or entry(repo)["push"] == {}


def test_a_pile_drains_by_passes_alone_with_no_push_record(demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    n, k = 40, 7
    shas = pile(repo, n)
    Cap(monkeypatch, clock, k)
    bound = math.ceil(math.log2(n / k)) + math.ceil(2 * n / k) + 1
    passes = 0
    result = None
    while remote_head(bare) != shas[-1] and passes < bound + 5:
        result = run(repo)
        passes += 1
        assert push_key(repo) not in _records.ledger()
        clock[0] += 301
    assert remote_head(bare) == shas[-1] and passes <= bound, passes
    assert result.pushed == ("main",)
    assert "push_step" not in entry(repo)
    assert is_open(push_key(repo)) == set()


def test_after_a_merge_the_piece_is_the_merge_or_later(demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    mine = pile(repo, 3)
    other = demo.tmp / "other"
    git(demo.tmp, "clone", "-q", str(bare), str(other))
    write(other, "other.md")
    git(other, "add", "other.md")
    git(other, "commit", "-q", "-m", "other")
    git(other, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "merge", "-q", "--no-edit", "origin/main")
    merge = head(repo)
    after = pile(repo, 3, start=3)
    committer._change_state(repo / ".git", lambda specs: specs.setdefault(NAME, {})
                            .__setitem__("push_step", {"main": {"step": 2}}))
    cap = Cap(monkeypatch, clock, 100)
    result = run(repo)
    assert result.push_error is None, result
    [(src, _, _)] = cap.pushes
    assert src == after[0] and src not in mine
    assert remote_head(bare) == after[0]
    assert git(repo, "merge-base", "--is-ancestor", merge, src, check=False).returncode == 0
    clock[0] += 1
    assert run(repo).push_error is None
    assert cap.pushes[-1][0] == "refs/heads/main" and remote_head(bare) == after[-1]
