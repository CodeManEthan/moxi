"""The push part's pieces: a branch far ahead of its remote goes up as fast-forward pushes of
older commits on its first-parent line, and the piece size halves when one runs out of time."""

from __future__ import annotations

import json
import math
import subprocess
import time
from pathlib import Path

import pytest

import moxi_repo
from moxi_repo import _records, cli, committer
from moxi_repo.run import quote_arg
from tests.conftest import POSIX_ONLY, git, head, problems
from tests.test_commit_records import doctor_records, is_open, push_key
from tests.test_committer import deny, make_remote, remote_head, spec, write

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
    `n * PUSH_TIMEOUT / k` for its n commits, or by `cost_s` when set. `pushes` holds each
    push's source, count and limit.

    `mode` changes what a push does: "finish" really pushes, puts the tracking ref back and
    raises `TimeoutExpired` (the server finished a push the client gave up on); "hangup"
    pushes nothing and exits 128 with git's line for a dropped connection. `probe` makes
    `ls-remote` "hang" (raise `TimeoutExpired`) or "fail" (exit 128 at once)."""

    def __init__(self, monkeypatch, clock, k: int):
        self.k, self.clock = k, clock
        self.cost_s: float | None = None
        self.mode: str | None = None
        self.probe: str | None = None
        self.pushes: list[tuple[str, int, float]] = []
        real = committer._g
        self.real = real

        def fake(p, *args, **kw):
            if args and args[0] == "ls-remote" and self.probe == "hang":
                raise subprocess.TimeoutExpired(["git", *args], kw.get("timeout_s", 30))
            if args and args[0] == "ls-remote" and self.probe == "fail":
                return subprocess.CompletedProcess(
                    ["git", *args], 128, "", "fatal: unable to access 'x': Could not resolve "
                    "host: x\n")
            if not args or args[0] != "push":
                return real(p, *args, **kw)
            remote, refspec = args[-2], args[-1]
            src, _, dst = refspec.partition(":")
            tracking = f"refs/remotes/{remote}/{dst.removeprefix('refs/heads/')}"
            had = real(p, "rev-parse", "-q", "--verify", tracking)
            n = int(real(p, "rev-list", "--count",
                         f"{tracking}..{src}" if had.returncode == 0 else src).stdout.strip())
            self.pushes.append((src, n, kw.get("timeout_s")))
            if self.mode == "hangup":
                return subprocess.CompletedProcess(
                    ["git", *args], 128, "",
                    "error: RPC failed; HTTP 500 curl 22\n"
                    "fatal: the remote end hung up unexpectedly\n")
            if self.mode == "finish":
                real(p, *args, **kw)
                real(p, "update-ref", tracking, had.stdout.strip())
                raise subprocess.TimeoutExpired(["git", *args], kw.get("timeout_s"))
            if n > self.k:
                raise subprocess.TimeoutExpired(["git", *args], kw.get("timeout_s"))
            done = real(p, *args, **kw)
            self.clock[0] += (self.cost_s if self.cost_s is not None
                              else n * committer.PUSH_TIMEOUT / self.k)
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


def set_step(repo: Path, value: dict) -> None:
    """Write `push_step` for main into the spec's state entry, as an earlier pass would."""
    committer._change_state(repo / ".git", lambda specs: specs.setdefault(NAME, {})
                            .__setitem__("push_step", {"main": value}))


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
    assert second.pushed_part == (("main", 5, 5),)
    assert "; pushed 5 of 10 commits of main (5 left)" in second.line()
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


def test_a_fast_piece_doubles_the_step_and_a_slower_one_keeps_it(demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    shas = pile(repo, 20)
    set_step(repo, {"step": 2})
    cap = Cap(monkeypatch, clock, 100)
    assert run(repo).push_error is None
    assert remote_head(bare) == shas[1] and entry(repo)["push_step"] == {"main": {"step": 4}}
    cap.cost_s = committer.PUSH_TIMEOUT / 2
    assert run(repo).push_error is None
    assert remote_head(bare) == shas[5] and entry(repo)["push_step"] == {"main": {"step": 4}}


@pytest.mark.parametrize("probe", ["hang", "fail"])
def test_a_timeout_the_probe_does_not_answer_keeps_the_step_and_opens_the_record(
        demo, clock, monkeypatch, probe):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 10)
    set_step(repo, {"step": 8, "slow": 1})
    cap = Cap(monkeypatch, clock, 7)
    cap.probe = probe
    result = run(repo)
    assert result.push_error == ("main: origin did not answer within 120 s, nor to "
                                 "ls-remote after")
    assert entry(repo)["push_step"] == {"main": {"step": 8, "slow": 1}}
    assert entry(repo)["push"]["main"]["failed_at"] == clock[0]
    assert is_open(push_key(repo)) == {"record", "ledger"}
    assert remote_head(bare) == start and tracking(repo) == start


def test_a_push_the_server_finished_is_counted_from_the_remote_tip(demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    shas = pile(repo, 10)
    set_step(repo, {"step": 4})
    cap = Cap(monkeypatch, clock, 100)
    cap.mode = "finish"
    result = run(repo)
    assert remote_head(bare) == shas[3] and tracking(repo) == shas[3] != start
    assert result.push_error is None and result.pushed == () and result.exit_code == 0
    assert entry(repo)["push_step"] == {"main": {"step": 4}}
    assert entry(repo).get("push", {}) == {}
    assert is_open(push_key(repo)) == set()
    cap.mode = None
    clock[0] += 1
    assert run(repo).push_error is None
    assert cap.pushes[-1][0] == shas[7] and remote_head(bare) == shas[7]
    # A finished push of the tip leaves the branch level.
    cap.mode = "finish"
    clock[0] += 1
    last = run(repo)
    assert cap.pushes[-1][0] == "refs/heads/main"
    assert last.pushed == ("main",) and last.push_error is None
    assert remote_head(bare) == tracking(repo) == shas[-1]
    assert "push_step" not in entry(repo)


def test_a_hand_push_from_another_clone_moves_the_tracking_ref_and_opens_no_record(
        demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    shas = pile(repo, 10)
    other = demo.tmp / "other"
    git(demo.tmp, "clone", "-q", str(bare), str(other))
    git(other, "fetch", "-q", str(repo), "main")
    git(other, "push", "-q", "origin", f"{shas[6]}:refs/heads/main")
    assert tracking(repo) == start
    set_step(repo, {"step": 2})
    cap = Cap(monkeypatch, clock, 100)
    result = run(repo)
    assert cap.pushes[-1][0] == shas[1]
    assert result.push_error is None and result.exit_code == 0
    assert tracking(repo) == remote_head(bare) == shas[6]
    assert entry(repo)["push_step"] == {"main": {"step": 2}}
    assert is_open(push_key(repo)) == set()
    clock[0] += 1
    assert run(repo).push_error is None
    assert cap.pushes[-1][0] == shas[8] and remote_head(bare) == shas[8]


def test_a_remote_at_a_commit_not_here_opens_the_record_and_moves_no_ref(
        demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 10)
    other = demo.tmp / "other"
    git(demo.tmp, "clone", "-q", str(bare), str(other))
    write(other, "other.md")
    git(other, "add", "other.md")
    git(other, "commit", "-q", "-m", "other")
    git(other, "push", "-q", "origin", "main")
    set_step(repo, {"step": 2})
    Cap(monkeypatch, clock, 100)
    result = run(repo)
    assert result.push_error and "rejected" in result.push_error
    assert tracking(repo) == start and remote_head(bare) == head(other)
    assert entry(repo)["push_step"] == {"main": {"step": 2}}
    assert is_open(push_key(repo)) == {"record", "ledger"}


def test_a_dropped_connection_while_the_remote_answers_halves_the_step(demo, clock,
                                                                      monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 10)
    cap = Cap(monkeypatch, clock, 100)
    cap.mode = "hangup"
    result = run(repo)
    assert result.push_error == ("main: origin dropped the push of 10 commits of main; the "
                                 "next try sends 5 commits")
    assert entry(repo)["push_step"] == {"main": {"step": 5}}
    assert is_open(push_key(repo)) == set()
    assert remote_head(bare) == tracking(repo) == start


def test_the_push_runs_with_git_messages_in_english(demo, clock, monkeypatch):
    repo, _ = pushed_repo(demo)
    pile(repo, 1)
    seen = []
    real = committer._g

    def spy(p, *args, **kw):
        if args and args[0] == "push":
            seen.append(kw.get("extra_env"))
        return real(p, *args, **kw)

    monkeypatch.setattr(committer, "_g", spy)
    assert run(repo).pushed == ("main",)
    [env] = seen
    assert env["LC_ALL"] == "C"


def test_a_piece_that_cannot_be_cut_doubles_its_limit_up_to_the_cap(demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 1)
    cap = Cap(monkeypatch, clock, 0)
    limits = []
    for slow in range(1, committer.MAX_SLOW + 1):
        result = run(repo)
        limits.append(cap.pushes[-1][2])
        assert result.push_error.endswith(
            f"; the next try waits up to {int(committer.PUSH_TIMEOUT * 2 ** slow)} s")
        assert entry(repo)["push_step"] == {"main": {"slow": slow}}
        assert is_open(push_key(repo)) == set()
        clock[0] += 301
    result = run(repo)
    limits.append(cap.pushes[-1][2])
    assert limits == [120.0, 240.0, 480.0, 960.0, 1920.0]
    assert committer.MAX_PUSH_TIMEOUT == 1920.0
    assert result.push_error == ("main: origin did not answer within 1920 s while sending "
                                 "1 commit of main")
    assert entry(repo)["push_step"] == {"main": {"slow": 4}}
    assert is_open(push_key(repo)) == {"record", "ledger"}
    assert remote_head(bare) == start


def test_a_push_past_its_limit_gives_the_command(demo, clock, monkeypatch):
    """At the last limit the record's way on is the command that pushes the branch once by
    hand; run as it stands, it sends the branch, and the next pass closes the record."""
    repo, bare = pushed_repo(demo)
    shas = pile(repo, 1)
    set_step(repo, {"slow": committer.MAX_SLOW})
    Cap(monkeypatch, clock, 0)
    result = run(repo)
    assert result.push_error == ("main: origin did not answer within 1920 s while sending "
                                 "1 commit of main")
    fix = doctor_records()[push_key(repo)]["fix"]
    lead, _, rest = fix.partition(": ")
    command, _, then = rest.partition("; ")
    assert lead == "push it once by hand, which has no time limit"
    assert command == (f"git -C {quote_arg(repo)} push origin "
                       "refs/heads/main:refs/heads/main")
    assert then == "the first pass after 300 s then finds it sent"
    assert subprocess.run(command, shell=True, check=False).returncode == 0
    assert remote_head(bare) == shas[-1]
    clock[0] += 301
    result = run(repo)
    assert result.push_error is None
    assert is_open(push_key(repo)) == set()


def test_a_raised_limit_comes_down_only_on_a_push_under_half_the_next_lower_one(
        demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    shas = pile(repo, 1)
    set_step(repo, {"slow": 3})
    cap = Cap(monkeypatch, clock, 100)
    cap.cost_s = 400
    assert run(repo).pushed == ("main",)
    assert cap.pushes[-1][2] == 960.0
    assert entry(repo)["push_step"] == {"main": {"slow": 3}}
    assert remote_head(bare) == shas[0]
    shas = pile(repo, 1, start=1)
    set_step(repo, {"slow": 2})
    cap.cost_s = committer.PUSH_TIMEOUT - 1
    clock[0] += 1
    assert run(repo).pushed == ("main",)
    assert cap.pushes[-1][2] == 480.0
    assert entry(repo)["push_step"] == {"main": {"slow": 1}}


def test_a_refused_piece_keeps_the_step_and_opens_the_record(demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 10)
    set_step(repo, {"step": 4})
    deny(bare, enabled=True)
    Cap(monkeypatch, clock, 100)
    result = run(repo)
    assert result.push_error and "remote says no" in result.push_error
    assert entry(repo)["push_step"] == {"main": {"step": 4}}
    assert is_open(push_key(repo)) == {"record", "ledger"}
    assert remote_head(bare) == tracking(repo) == start


def push_only(demo) -> tuple[Path, Path]:
    """A repo whose remote `backup` is a url with no fetch refspec, holding its first
    commit, and the spec saved to push there."""
    repo = demo.repo()
    bare = demo.tmp / "push-only.git"
    git(demo.tmp, "init", "-q", "--bare", str(bare))
    git(repo, "config", "remote.backup.url", str(bare))
    git(repo, "push", "-q", "backup", "main")
    moxi_repo.save_spec(spec(repo, push="backup", push_backoff_s=300))
    return repo, bare


def test_a_push_only_remote_pushes_the_whole_branch_with_the_raised_limit(
        demo, clock, monkeypatch):
    repo, bare = push_only(demo)
    start = remote_head(bare)
    shas = pile(repo, 5)
    cap = Cap(monkeypatch, clock, 3)
    result = run(repo)
    assert cap.pushes == [("refs/heads/main", 6, committer.PUSH_TIMEOUT)]
    assert result.push_error == ("main: backup did not answer within 120 s while sending 5 "
                                 "commits of main; the next try waits up to 240 s")
    assert entry(repo)["push_step"] == {"main": {"slow": 1}}
    assert is_open(push_key(repo)) == set()
    assert remote_head(bare) == start
    assert git(repo, "rev-parse", "-q", "--verify", "refs/remotes/backup/main",
               check=False).returncode != 0
    cap.k = 100
    clock[0] += 301
    done = run(repo)
    assert done.pushed == ("main",) and cap.pushes[-1][2] == 240.0
    assert remote_head(bare) == shas[-1]
    assert entry(repo)["pushed_sha"] == {"main": shas[-1]}


def test_a_remote_with_no_such_branch_is_too_big_and_moves_no_ref(demo, clock, monkeypatch):
    repo = demo.repo()
    bare = make_remote(demo, repo)
    moxi_repo.save_spec(spec(repo, push="origin", push_backoff_s=300))
    pile(repo, 4)
    Cap(monkeypatch, clock, 2)
    result = run(repo)
    assert result.push_error.startswith("main: origin did not answer within 120 s while "
                                        "sending main; the next try waits up to 240 s")
    assert entry(repo)["push_step"] == {"main": {"slow": 1}}
    assert is_open(push_key(repo)) == set()
    assert remote_head(bare) is None
    assert git(repo, "rev-parse", "-q", "--verify", "refs/remotes/origin/main",
               check=False).returncode != 0


def test_a_remote_behind_its_tracking_ref_moves_it_back_with_no_failure(demo, clock,
                                                                       monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    shas = pile(repo, 10)
    git(repo, "update-ref", "refs/remotes/origin/main", shas[5])
    cap = Cap(monkeypatch, clock, 3)
    result = run(repo)
    assert cap.pushes == [("refs/heads/main", 4, committer.PUSH_TIMEOUT)]
    assert result.push_error is None and result.exit_code == 0
    assert tracking(repo) == remote_head(bare) == start
    assert "push_step" not in entry(repo) and is_open(push_key(repo)) == set()
    clock[0] += 1
    run(repo)
    assert cap.pushes[-1] == ("refs/heads/main", 10, committer.PUSH_TIMEOUT)


def test_a_draining_branch_stays_in_the_push_set_after_head_leaves_it(demo, clock,
                                                                     monkeypatch):
    repo, bare = pushed_repo(demo)
    shas = pile(repo, 10)
    cap = Cap(monkeypatch, clock, 7)
    run(repo)
    assert entry(repo)["push_step"] == {"main": {"step": 5}}
    git(repo, "switch", "-q", "-c", "side")
    cap.k, cap.cost_s = 100, committer.PUSH_TIMEOUT
    clock[0] += 301
    second = run(repo)
    assert second.push_error is None and second.pushed == ("side",)
    assert second.pushed_part == (("main", 5, 5),)
    assert remote_head(bare) == shas[4] and "main" not in entry(repo)["push"]
    [item] = committer.listing(repo)
    assert item["push_step"] == {"main": {"step": 5}} and item["push"] == {}
    [row] = problems(f"spec {repo} {NAME} push")
    assert (row.state, row.detail) == ("warn", "5 commits on main not pushed to origin")
    clock[0] += 1
    third = run(repo)
    assert third.pushed == ("main",) and remote_head(bare) == shas[-1]
    assert "push_step" not in entry(repo)
    assert committer.listing(repo)[0]["push_step"] == {}
    assert problems(f"spec {repo} {NAME} push") == []


def test_pushed_part_is_a_last_field_the_dict_and_the_json_carry(demo, clock, monkeypatch,
                                                                capsys):
    built = committer.CommitResult("clean", "nothing")
    assert (built.status, built.detail, built.pushed_part) == ("clean", "nothing", ())
    assert built.as_dict()["pushed_part"] == []
    assert committer.CommitResult("clean", pushed_part=(("main", 2, 3),)).as_dict()[
        "pushed_part"] == [["main", 2, 3]]
    repo, _ = pushed_repo(demo)
    pile(repo, 10)
    set_step(repo, {"step": 2})
    Cap(monkeypatch, clock, 100)
    code = cli.main(["commit", str(repo), "--spec", NAME, "--json"])
    [printed] = json.loads(capsys.readouterr().out)
    assert code == 0 and printed["pushed_part"] == [["main", 2, 8]]
    assert printed["line"].endswith("; pushed 2 of 10 commits of main (8 left)")


def hooked(repo: Path, body: str) -> None:
    """Give the repo a pre-push hook that runs `body`."""
    hooks = repo.parent / f"{repo.name}-hooks"
    hooks.mkdir()
    hook = hooks / "pre-push"
    hook.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    hook.chmod(0o755)
    git(repo, "config", "core.hooksPath", str(hooks))


def test_a_pre_push_hook_refusal_reads_as_refused_with_its_own_line(demo, clock):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 4)
    set_step(repo, {"step": 2})
    hooked(repo, "echo 'gate: a secret in pile/1.md' >&2\necho 'gate: fix it first' >&2\n"
                 "exit 1")
    result = run(repo)
    assert result.push_error == ("main: the pre-push hook refused the push: gate: a secret in "
                                 "pile/1.md")
    assert "gate: fix it first" in entry(repo)["push"]["main"]["lines"]
    assert entry(repo)["push_step"] == {"main": {"step": 2}}
    assert is_open(push_key(repo)) == {"record", "ledger"}
    assert remote_head(bare) == start
    assert not (repo / ".git" / committer.OWN_DIR / committer.TRACE).exists()


def test_a_push_killed_while_its_pre_push_hook_ran_says_so_and_halves(demo, clock,
                                                                     monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 4)
    monkeypatch.setattr(committer, "PUSH_TIMEOUT", 8.0)
    hooked(repo, "sleep 60")
    result = run(repo)
    assert result.push_error == ("main: the pre-push hook ran past 8 s judging 4 commits of "
                                 "main; the next try sends 2 commits")
    assert "did not answer" not in result.push_error
    assert entry(repo)["push_step"] == {"main": {"step": 2}}
    assert is_open(push_key(repo)) == set()
    assert remote_head(bare) == start


@pytest.mark.parametrize("end, says", [
    (None, "gave no answer within 120 s"),
    (-9, "was ended (exit -9)"),
])
def test_a_push_not_started_blames_no_remote_and_keeps_the_piece(demo, clock, monkeypatch,
                                                                 end, says):
    from moxi import proc

    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 4)
    set_step(repo, {"step": 2})
    real, started = proc.run, []

    def fake(argv, **options):
        started.append(argv[3])
        done = real(argv, **options)  # it writes to the push's trace
        if "core.sshCommand" not in argv:
            return done
        if end is None:
            raise subprocess.TimeoutExpired(argv, options["timeout_s"])
        return subprocess.CompletedProcess(argv, end, b"", b"")

    with monkeypatch.context() as patched:
        patched.setattr(proc, "run", fake)
        result = run(repo)
    assert "push" not in started and "ls-remote" not in started
    assert result.push_error == (f"main: the push was not started: git {says} when asked for "
                                 "the repo's core.sshCommand")
    assert entry(repo)["push_step"] == {"main": {"step": 2}}
    assert entry(repo)["push"]["main"]["failed_at"] == clock[0]
    assert is_open(push_key(repo)) == {"record", "ledger"}
    assert remote_head(bare) == start
    assert not (repo / ".git" / committer.OWN_DIR / committer.TRACE).exists()
    clock[0] += 301
    assert run(repo).pushed_part == (("main", 2, 2),)
    assert is_open(push_key(repo)) == set()


def test_a_push_that_started_and_ran_out_of_time_still_halves(demo, clock, monkeypatch):
    repo, bare = pushed_repo(demo)
    start = remote_head(bare)
    pile(repo, 4)
    monkeypatch.setattr(committer, "PUSH_TIMEOUT", 4.0)
    slow = repo.parent / "slow-receive"
    slow.write_text("#!/bin/sh\nsleep 60\n", encoding="utf-8")
    slow.chmod(0o755)
    git(repo, "config", "remote.origin.receivepack", str(slow))
    result = run(repo)
    assert result.push_error == ("main: origin did not answer within 4 s while sending 4 "
                                 "commits of main; the next try sends 2 commits")
    assert entry(repo)["push_step"] == {"main": {"step": 2}}
    assert is_open(push_key(repo)) == set()
    assert remote_head(bare) == start
