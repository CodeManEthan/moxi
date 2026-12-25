"""git's index.lock left in one of the lander's own worktrees: removed only by the
lander that holds the lock, once it is old and no process of the user's has the
worktree; else the pass fails at its worktree step and the next one looks again."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time

import psutil

from test_queue_batch import (ROUND, configure, fake, queue, ready,  # noqa: F401 -- fixtures
                              repo)

from moxi_rounds import batching, index_lock, lander, places, settings


def _place_with_lock(repo, *, age_s: float):
    """The lander's worktree made at main, with an index.lock `age_s` old in its own
    git folder; the worktree and the lock's path."""
    place = batching.place_of(settings.load(), "proj-a")
    place.parent.mkdir(parents=True, exist_ok=True)
    repo.git("worktree", "add", "--quiet", "--detach", str(place), "main")
    lock = places.worktree_git_dir(place) / index_lock.LOCK_NAME
    lock.write_text("", encoding="utf-8")
    then = time.time() - age_s
    os.utime(lock, (then, then))
    return place, lock


def _step(fake, said):
    return batching.step("proj-a", candidate_ci=fake, comms=None, say=said.append,
                         lock_wait_s=0)


def test_an_old_lock_is_removed_by_the_lander_that_holds_the_lock_and_the_build_goes_on(
        repo, ready, configure, fake):
    ready()
    _place, lock = _place_with_lock(repo, age_s=600)
    said: list[str] = []
    with lander.holding("proj-a") as taken:
        assert taken and lander.holds("proj-a")
        outcome = _step(fake, said)
    assert not lock.exists()
    assert any(f"removed git's {lock}" in line for line in said)
    assert queue().running() is not None
    assert outcome.failed is None and batching.WORKTREE_STEP in outcome.through


def test_without_the_lander_lock_the_lock_stays_and_the_pass_fails_at_the_worktree(
        repo, ready, configure, fake):
    ready()
    _place, lock = _place_with_lock(repo, age_s=600)
    said: list[str] = []
    outcome = _step(fake, said)
    assert lock.exists()
    assert queue().running() is None
    assert outcome.failed[0] == batching.WORKTREE_STEP
    assert "this process doesn't hold the lander lock" in outcome.failed[1]
    assert queue().member(ROUND, "B1") is not None


def test_a_young_lock_stays_and_the_next_pass_looks_again(repo, ready, configure, fake):
    ready()
    _place, lock = _place_with_lock(repo, age_s=5)
    said: list[str] = []
    with lander.holding("proj-a"):
        outcome = _step(fake, said)
        assert lock.exists() and outcome.failed[0] == batching.WORKTREE_STEP
        assert "taken for a leftover only past 120 s" in outcome.failed[1]
        old = time.time() - 600
        os.utime(lock, (old, old))
        outcome = _step(fake, said)
    assert not lock.exists() and outcome.failed is None
    assert queue().running() is not None


def test_the_rule_reads_each_condition(tmp_path):
    git_dir = tmp_path / "gitdir"
    git_dir.mkdir()
    place = tmp_path / "place"
    assert index_lock.free(place, git_dir, holding=False).ok
    assert index_lock.free(place, None, holding=False).ok
    lock = git_dir / index_lock.LOCK_NAME
    lock.write_text("", encoding="utf-8")
    later = lambda: time.time() + 600  # noqa: E731
    used = index_lock.free(place, git_dir, holding=True, clock=later,
                           users=lambda at: ["pid 7: its working folder"])
    assert not used.ok and "pid 7: its working folder" in used.why and lock.exists()
    done = index_lock.free(place, git_dir, holding=True, clock=later, users=lambda at: [])
    assert done.ok and done.removed == lock and not lock.exists()


def _family(process: subprocess.Popen) -> set[int]:
    """The pids of `process` and its children: on Windows a venv's python is a
    launcher, and the interpreter it starts is its child."""
    try:
        return {process.pid, *(one.pid for one in
                               psutil.Process(process.pid).children(recursive=True))}
    except psutil.Error:
        return {process.pid}


def _found(found: list[str], pids: set[int], how: str) -> bool:
    return any(f"pid {pid}: {how}" in found for pid in pids)


def test_a_process_of_the_users_in_the_worktree_or_naming_it_is_found(tmp_path):
    place = tmp_path / "place"
    (place / "sub").mkdir(parents=True)
    other = tmp_path / "place-other"
    other.mkdir()
    sleep = [sys.executable, "-c", "import time; time.sleep(60)"]
    inside = subprocess.Popen(sleep, cwd=place / "sub")
    naming = subprocess.Popen([*sleep, f"--at={place}"], cwd=tmp_path)
    beside = subprocess.Popen([*sleep, str(other)], cwd=other)
    started = (inside, naming, beside)
    try:
        deadline = time.monotonic() + 10
        found: list[str] = []
        while time.monotonic() < deadline:
            found = index_lock.users_of(place)
            if (_found(found, _family(inside), "its working folder")
                    and _found(found, _family(naming), "its arguments")):
                break
            time.sleep(0.1)
        assert _found(found, _family(inside), "its working folder"), found
        assert _found(found, _family(naming), "its arguments"), found
        assert not any(f"pid {pid}:" in one for pid in _family(beside) for one in found)
    finally:
        families = [_family(one) - {one.pid} for one in started]
        for one in started:
            one.kill()
            one.wait(timeout=10)
        for pid in set().union(*families):
            with contextlib.suppress(psutil.Error):
                psutil.Process(pid).kill()
