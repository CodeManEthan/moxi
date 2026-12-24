"""The notes watcher over time: every change saved, a failed push tried again, and the
last pass at a stop. Real clones and bare remotes, repo's committer and secrets' scan;
only the clock is the test's own."""

from __future__ import annotations

import datetime
import json
import os
import random
import re
import signal
import string
import subprocess
import sys
import time
import types

import pytest
from moxi import files

from moxi_cloud import cli, marker, session, watch

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
posix_stop = pytest.mark.skipif(
    os.name == "nt", reason="Windows ends a process on SIGTERM without telling it")


def git(*args, cwd):
    done = subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True,
                          capture_output=True)
    return done.stdout.decode().strip()


def token():
    """A made-up credential the scan finds."""
    rng = random.Random(7)
    letters = string.ascii_letters + string.digits
    return "".join(("gh", "p_", *(rng.choice(letters) for _ in range(36))))


def export(tmp_path, name="api", text="hello\n"):
    """An export's bare remote, and a session's clone of it."""
    bare = tmp_path / "remotes" / f"{name}.git"
    bare.parent.mkdir(exist_ok=True)
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    made = tmp_path / "remotes" / f"{name}-made"
    git("clone", "-q", str(bare), str(made), cwd=tmp_path)
    (made / "notes").mkdir()
    (made / "notes" / "a.md").write_text(text)
    (made / marker.MARKER).write_text(json.dumps({
        "format": 1, "name": name, "made": "2026-01-01T00:00:00Z", "source": "x",
        "files": 1, "left_out": 0, "include_binaries": False, "catalogue": []}))
    git("add", "-A", cwd=made)
    for text in ("export", "export again", "export once more"):
        git("commit", "-q", "--allow-empty", "-m", text, cwd=made)
    git("push", "-q", "origin", "main", cwd=made)
    clone = tmp_path / "work" / name
    clone.parent.mkdir(exist_ok=True)
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
    return bare, clone


def hook(clone, event, line):
    """Give the clone a git hook that runs one shell line."""
    path = clone / ".git" / "hooks" / event
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"#!/bin/sh\n{line}\n", newline="\n")
    path.chmod(0o755)


def away(bare):
    """Move the remote where git can't find it."""
    os.rename(bare, bare.with_suffix(".away"))


def back(bare):
    os.rename(bare.with_suffix(".away"), bare)


def write(clone, name, text="written\n"):
    (clone / "notes" / name).write_text(text)


def branches(bare):
    """The remote's session branches."""
    found = git("for-each-ref", "--format=%(refname:short)", "refs/heads/notes-cloud/",
                cwd=bare)
    return found.split()


def on_remote(bare):
    """The notes on the remote's one session branch; none when it has no such branch."""
    found = branches(bare)
    if not found:
        return set()
    assert len(found) == 1, found
    return set(git("ls-tree", "-r", "--name-only", found[0], "notes/", cwd=bare).split())


class HeldClock:
    """The time the watcher and repo's committer read. It moves only by `sleep`, which
    first runs what a test planned for the seconds it passes."""

    def __init__(self):
        self.at = self.start = 1_800_000_000.0
        self.planned = []

    def now(self):
        return self.at

    def elapsed(self):
        return self.at - self.start

    def plan(self, after_s, act):
        self.planned.append((self.at + after_s, act))
        self.planned.sort(key=lambda row: row[0])

    def sleep(self, seconds):
        self.at += seconds
        while self.planned and self.planned[0][0] <= self.at:
            self.planned.pop(0)[1]()


@pytest.fixture
def clock(monkeypatch):
    held = HeldClock()

    class Moment(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.datetime.fromtimestamp(held.at, tz)

    monkeypatch.setattr("moxi_repo.committer._now", held.now)
    monkeypatch.setattr(watch, "datetime",
                        types.SimpleNamespace(datetime=Moment, UTC=datetime.UTC))
    monkeypatch.setattr(watch, "time", types.SimpleNamespace(
        time=held.now, monotonic=held.now, sleep=held.sleep))
    return held


@pytest.fixture
def loop(clock, monkeypatch):
    """Run the watcher's loop on the held clock: `loop(clone, {after_s: act}, stop_s)`
    does each act at its second and sends SIGTERM at the last."""
    monkeypatch.setenv(session.REMOTE_ENV, "true")

    def run(clone, acts, stop_s):
        handlers = {}
        monkeypatch.setattr(watch, "signal", types.SimpleNamespace(
            SIGTERM=signal.SIGTERM, SIGINT=signal.SIGINT, signal=handlers.__setitem__))
        monkeypatch.chdir(clone)
        for after_s, act in acts.items():
            clock.plan(after_s, act)
        clock.plan(stop_s, lambda: handlers[signal.SIGTERM]())
        assert watch.run_loop(starter="test") == 0
        return watch.read_state()

    return run


def test_three_changes_in_three_passes_reach_one_branch(tmp_path):
    bare, clone = export(tmp_path)
    ids = []
    for name in ("one.md", "two.md", "three.md"):
        write(clone, name)
        state = watch.one_pass(cwd=str(clone))
        assert state == watch.read_state()
        assert f"notes/{name}" in on_remote(bare)
        assert state["clones"]["api"]["not_pushed_count"] == 0
        assert "reason" not in state["clones"]["api"]
        ids.append(state["branch_id"])
    assert len(set(ids)) == 1
    assert re.fullmatch(r"\d{8}t\d{4}-[0-9a-f]{6}", ids[0])
    assert branches(bare) == [watch.BRANCH_PREFIX + ids[0]]


def test_the_loop_keeps_saving_across_a_restart(tmp_path, loop):
    bare, clone = export(tmp_path)
    seen = []
    first = loop(clone, {1: lambda: write(clone, "one.md"),
                         30: lambda: seen.append(on_remote(bare)),
                         31: lambda: write(clone, "two.md"),
                         60: lambda: seen.append(on_remote(bare))}, stop_s=61)
    second = loop(clone, {1: lambda: write(clone, "three.md"),
                          30: lambda: seen.append(on_remote(bare))}, stop_s=31)
    assert [f"notes/{name}.md" in found for name, found in
            zip(("one", "two", "three"), seen, strict=True)] == [True, True, True]
    assert first["branch_id"] == second["branch_id"]
    assert branches(bare) == [watch.BRANCH_PREFIX + first["branch_id"]]


def test_no_id_is_made_before_the_first_commit(tmp_path):
    bare, clone = export(tmp_path)
    assert "branch_id" not in watch.one_pass(cwd=str(clone))
    git("checkout", "-q", "-b", "mine", cwd=clone)
    write(clone, "one.md")
    state = watch.one_pass(cwd=str(clone))
    assert "branch_id" not in state
    assert "clone on mine, not notes-cloud/<id>" in state["clones"]["api"]["reason"]
    assert branches(bare) == []


def test_the_id_outlives_a_watcher_killed_in_its_first_save(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "one.md")

    def killed(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr("moxi_repo.committer._run", killed)
        with pytest.raises(KeyboardInterrupt):
            watch.one_pass(cwd=str(clone))
    state = watch.one_pass(cwd=str(clone))
    assert "notes/one.md" in on_remote(bare)
    assert branches(bare) == [watch.BRANCH_PREFIX + state["branch_id"]]


def test_two_clones_share_the_id_and_both_save_again(tmp_path):
    made = {name: export(tmp_path, name) for name in ("api", "web")}
    for note in ("one.md", "two.md"):
        for _, clone in made.values():
            write(clone, note)
        state = watch.one_pass(cwd=str(made["api"][1]))
        assert state["watching"] == 2
        for bare, _ in made.values():
            assert f"notes/{note}" in on_remote(bare)
            assert branches(bare) == [watch.BRANCH_PREFIX + state["branch_id"]]


def test_a_failed_push_is_tried_again_once_the_minute_is_over(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)

    def at(seconds):
        clock.at = clock.start + seconds
        found = watch.one_pass(cwd=str(clone))["clones"]["api"]
        return found.get("push_error"), found.get("push_error_since")

    write(clone, "one.md")
    away(bare)
    error, since = at(0)
    assert error and since == "2027-01-15T08:00:00Z"
    # Every later try fails as well, and the first failure's time stays.
    for seconds in (5, 65, 130, 200, 265, 330):
        again, first = at(seconds)
        assert again and first == since
    assert any("push refused for more than five minutes" in line
               for line in watch.doctor_lines())
    assert any("1 paths not pushed" in line for line in watch.doctor_lines())
    back(bare)
    assert at(335) == (error, since)
    assert at(389) == (error, since)
    assert on_remote(bare) == set()
    assert at(391) == (None, None)
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}
    assert not any("push refused" in line for line in watch.doctor_lines())
    assert any("0 paths not pushed" in line for line in watch.doctor_lines())


def test_a_waiting_push_goes_without_the_change_that_has_not_settled(tmp_path, clock):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    away(bare)
    watch.one_pass(cwd=str(clone))
    back(bare)
    write(clone, "two.md")
    clock.at += 61
    info = watch.one_pass(cwd=str(clone), ready_paths=set())["clones"]["api"]
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}
    assert info["dirty"] == ["notes/two.md"] and info["not_pushed_count"] == 0
    assert "push_error" not in info


def test_the_loop_pushes_again_with_no_new_change(tmp_path, loop):
    bare, clone = export(tmp_path)
    seen = []
    loop(clone, {1: lambda: (away(bare), write(clone, "one.md")),
                 40: lambda: back(bare),
                 70: lambda: seen.append(on_remote(bare)),
                 100: lambda: seen.append(on_remote(bare))}, stop_s=101)
    assert seen == [set(), {"notes/a.md", "notes/one.md"}]


def test_a_stop_pushes_what_failed_a_moment_ago(tmp_path, loop):
    bare, clone = export(tmp_path)
    failed = []
    state = loop(clone, {
        1: lambda: (away(bare), write(clone, "one.md")),
        26: lambda: (failed.append(watch.read_state()["clones"]["api"]["push_error"]),
                     back(bare), write(clone, "two.md"))}, stop_s=27)
    assert failed and failed[0]
    assert on_remote(bare) == {"notes/a.md", "notes/one.md", "notes/two.md"}
    assert "push_error" not in state["clones"]["api"]


@posix_stop
@pytest.mark.parametrize("how", ["sigterm", "stop"])
def test_the_real_process_pushes_what_waits_when_it_is_stopped(tmp_path, monkeypatch, how):
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    bare, clone = export(tmp_path)
    monkeypatch.chdir(clone)
    write(clone, "one.md")
    away(bare)
    assert watch.run_once()
    assert watch.read_state()["clones"]["api"]["push_error"]
    write(clone, "two.md")
    child = subprocess.Popen(
        [sys.executable, "-m", "moxi", "cloud", "watch", "--run", "--starter", "test"],
        cwd=clone, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    try:
        pid_file = watch.state_path().with_name(watch.PID_FILE)
        until = time.monotonic() + 30
        while not pid_file.exists():
            assert child.poll() is None and time.monotonic() < until
            time.sleep(0.05)
        back(bare)
        assert on_remote(bare) == set()
        if how == "sigterm":
            child.send_signal(signal.SIGTERM)
        else:
            assert cli.main(["watch", "--stop"]) == 0
        assert child.wait(timeout=60) == 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
    assert on_remote(bare) == {"notes/a.md", "notes/one.md", "notes/two.md"}


@pytest.mark.skipif(not hasattr(signal, "setitimer"),
                    reason="setitimer is not available on this system")
def test_the_last_pass_ends_in_its_time_and_hung_pushes_hold_up_no_other(
        tmp_path, monkeypatch):
    hung = [export(tmp_path, name) for name in ("api", "lib")]
    bare, clone = export(tmp_path, "web")
    # The clone the watcher runs in is found first.
    monkeypatch.chdir(hung[0][1])
    for remote, stuck in hung:
        write(stuck, "one.md")
        away(remote)
    assert watch.run_once()
    for remote, stuck in hung:
        back(remote)
        hook(stuck, "pre-push", "exec sleep 100")
    write(clone, "one.md")
    monkeypatch.setattr(watch, "STOP_PASS_TIMEOUT_S", 8.0)
    began = time.monotonic()
    watch._stop_pass(None, "test")
    assert time.monotonic() - began < 60
    assert "notes/one.md" in on_remote(bare)
    assert [on_remote(remote) for remote, _ in hung] == [set(), set()]
    # Nothing the stopped push held is left behind for the next watcher.
    for _, stuck in hung:
        (stuck / ".git" / "hooks" / "pre-push").unlink()
    watch.one_pass(cwd=str(clone), last=True)
    assert all("notes/one.md" in on_remote(remote) for remote, _ in hung)


@pytest.mark.skipif(not hasattr(signal, "setitimer"),
                    reason="setitimer is not available on this system")
def test_the_last_pass_commits_every_clone_before_a_push_can_hang(tmp_path, monkeypatch):
    made = [export(tmp_path, name) for name in ("api", "lib")]
    monkeypatch.chdir(made[0][1])
    for _, clone in made:
        write(clone, "one.md")
        hook(clone, "pre-push", "exec sleep 100")
    monkeypatch.setattr(watch, "STOP_PASS_TIMEOUT_S", 8.0)
    began = time.monotonic()
    watch._stop_pass(None, "test")
    assert time.monotonic() - began < 60
    for bare, clone in made:
        assert on_remote(bare) == set()
        assert git("status", "--porcelain", cwd=clone) == ""
        assert git("log", "-1", "--format=%ae", cwd=clone).endswith("@moxi-cloud.invalid")


@pytest.mark.skipif(not hasattr(signal, "setitimer"),
                    reason="setitimer is not available on this system")
def test_a_lock_left_in_one_clone_keeps_no_other_from_its_last_commit(tmp_path, monkeypatch):
    clones = [export(tmp_path, name)[1] for name in ("api", "lib")]
    monkeypatch.chdir(clones[0])
    for note in ("one.md", "two.md"):
        for clone in clones:
            write(clone, note)
        if note == "one.md":
            assert watch.run_once()
    (clones[0] / ".git" / "index.lock").touch()
    monkeypatch.setattr(watch, "STOP_PASS_TIMEOUT_S", 5.0)
    watch._stop_pass(None, "test")
    assert [git("status", "--porcelain", cwd=clone) for clone in clones] == [
        "?? notes/two.md", ""]


def test_the_last_pass_sees_a_hand_commit_made_after_its_own(tmp_path):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    hook(clone, "post-commit",
         "unset GIT_AUTHOR_EMAIL GIT_COMMITTER_EMAIL; git -c core.hooksPath=none "
         "-c user.email=test@example.invalid commit -q --allow-empty -m 'by hand'")
    info = watch.one_pass(cwd=str(clone), last=True)["clones"]["api"]
    assert git("log", "-1", "--format=%s", cwd=clone) == "by hand"
    assert info["hand_commit"] and info["not_pushed_count"] == 2
    assert branches(bare) == []


@pytest.mark.parametrize("last", [False, True])
def test_a_waiting_push_never_carries_a_hand_commit(tmp_path, clock, last):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    away(bare)
    since = watch.one_pass(cwd=str(clone))["clones"]["api"]["push_error_since"]
    back(bare)
    write(clone, "by-hand.md")
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "by hand", cwd=clone)
    clock.at += 61
    options = {"last": True} if last else {}
    info = watch.one_pass(cwd=str(clone), **options)["clones"]["api"]
    assert branches(bare) == []
    assert info["hand_commit"] and "hand commit" in info["reason"]
    # The push still waits, and the state says so.
    assert info["push_error"] and info["push_error_since"] == since
    assert info["not_pushed_count"] == 2


def test_a_waiting_commit_amended_by_hand_is_not_pushed(tmp_path, clock):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    away(bare)
    watch.one_pass(cwd=str(clone))
    back(bare)
    write(clone, "one.md", f"token = {token()}\n")
    git("commit", "-qa", "--amend", "--no-edit", cwd=clone)
    clock.at += 61
    assert watch.one_pass(cwd=str(clone))["clones"]["api"]["hand_commit"]
    assert branches(bare) == []


def test_a_hand_commit_on_a_detached_head_is_not_pushed(tmp_path):
    bare, clone = export(tmp_path)
    git("checkout", "-q", "--detach", cwd=clone)
    write(clone, "by-hand.md")
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "by hand", cwd=clone)
    write(clone, "one.md")
    assert watch.one_pass(cwd=str(clone))["clones"]["api"]["hand_commit"]
    assert branches(bare) == []


@pytest.mark.parametrize("author, committer", [
    ("", ""), ("", "x@moxi-cloud.invalid"), ("x@moxi-cloud.invalid", "")])
def test_a_hand_commit_with_an_empty_email_is_not_pushed(tmp_path, author, committer):
    bare, clone = export(tmp_path)
    write(clone, "by-hand.md", f"token = {token()}\n")
    git("add", "-A", cwd=clone)
    git("-c", f"user.email={committer}", "commit", "-qm", "by hand",
        f"--author=x <{author}>", cwd=clone)
    assert git("log", "-1", "--format=%ae|%ce", cwd=clone) == f"{author}|{committer}"
    write(clone, "one.md")
    assert watch.one_pass(cwd=str(clone))["clones"]["api"]["hand_commit"]
    assert branches(bare) == []


def test_a_clone_whose_commits_git_cannot_list_is_left_alone(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "by-hand.md")
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "by hand", cwd=clone)
    write(clone, "one.md")
    run = watch.git.run

    def slow_log(args, **kwargs):
        if args[0] == "log":
            return watch.git.Ran(None, why="git log took longer than 15 s")
        return run(args, **kwargs)

    monkeypatch.setattr(watch.git, "run", slow_log)
    assert watch.one_pass(cwd=str(clone))["clones"]["api"]["hand_commit"]
    assert branches(bare) == []


def test_a_detached_clone_with_no_hand_commit_is_saved(tmp_path):
    bare, clone = export(tmp_path)
    git("checkout", "-q", "--detach", cwd=clone)
    write(clone, "one.md")
    state = watch.one_pass(cwd=str(clone))
    assert "reason" not in state["clones"]["api"]
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}
    assert git("symbolic-ref", "--short", "HEAD", cwd=clone) == branches(bare)[0]


def lose_state(how):
    """Damage the watcher's state file."""
    path = watch.state_path()
    if how == "missing":
        path.unlink()
    elif how == "cut short":
        path.write_text(path.read_text()[:40])
    else:
        data = json.loads(path.read_text())
        if how == "without the id":
            del data["branch_id"]
        else:
            data["branch_id"] = "../main"
        path.write_text(json.dumps(data))


@pytest.mark.parametrize("how", ["missing", "cut short", "without the id", "a bad id"])
def test_the_id_outlives_the_state(tmp_path, how):
    made = [export(tmp_path, name) for name in ("api", "web")]
    clone = made[0][1]
    write(clone, "one.md")
    first = watch.one_pass(cwd=str(clone))["branch_id"]
    lose_state(how)
    for _, each in made:
        write(each, "two.md")
    state = watch.one_pass(cwd=str(clone))
    assert state["branch_id"] == first == watch.read_state()["branch_id"]
    for bare, _ in made:
        assert "notes/two.md" in on_remote(bare)
        assert branches(bare) == [watch.BRANCH_PREFIX + first]


@pytest.mark.parametrize("held", [True, False])
def test_an_old_branch_with_a_hand_commit_stays_here_when_the_state_is_lost(
        tmp_path, clock, held):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    away(bare)
    old = watch.BRANCH_PREFIX + watch.one_pass(cwd=str(clone))["branch_id"]
    back(bare)
    write(clone, "by-hand.md", f"token = {token()}\n")
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "by hand", cwd=clone)
    git("checkout", "-q", "main", cwd=clone)
    lose_state("missing")
    if not held:
        git("config", watch.BRANCH_ID_KEY, "../main", cwd=clone)
    write(clone, "two.md")
    clock.at += 61
    state = watch.one_pass(cwd=str(clone))
    if held:
        assert f"clone on main, not {old}" in state["clones"]["api"]["reason"]
        assert branches(bare) == []
    else:
        # The old branch isn't known as the watcher's: a new one is made, and only it goes.
        assert re.fullmatch(r"\d{8}t\d{4}-[0-9a-f]{6}", state["branch_id"])
        assert branches(bare) == [watch.BRANCH_PREFIX + state["branch_id"]] != [old]
        assert on_remote(bare) == {"notes/a.md", "notes/two.md"}


def test_a_failed_push_is_remembered_while_its_clone_is_away(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    monkeypatch.chdir(tmp_path)
    write(clone, "one.md")
    away(bare)
    before = watch.one_pass(cwd=str(clone))["clones"]["api"]
    assert before["push_error_since"]
    note = clone / marker.MARKER
    text = note.read_text()
    note.unlink()
    clock.at += 5
    state = watch.one_pass(cwd=str(clone))
    assert state["clones"] == {} and state["watching"] == 0
    assert not any(line.startswith("api:") for line in watch.doctor_lines())
    note.write_text(text)
    clock.at += 5
    after = watch.one_pass(cwd=str(clone))["clones"]["api"]
    assert after["push_error"] == before["push_error"]
    assert after["push_error_since"] == before["push_error_since"]
    # Another clone of the same name starts with nothing of this one's.
    other = tmp_path / "other" / "api"
    other.parent.mkdir()
    os.rename(clone, other)
    clock.at += 5
    assert "push_error" not in watch.one_pass(cwd=str(other))["clones"]["api"]


def test_a_pass_with_nothing_to_save_leaves_the_index_alone(tmp_path):
    _, clone = export(tmp_path)
    index = clone / ".git" / "index"
    os.utime(clone / "notes" / "a.md", (1_700_000_000, 1_700_000_000))
    before = index.read_bytes()
    assert watch.one_pass(cwd=str(clone))["clones"]["api"]["dirty"] == []
    assert index.read_bytes() == before


def test_a_commit_that_fails_says_why(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    monkeypatch.setattr("moxi_repo.catchup.INDEX_WAIT_S", 0.2)
    write(clone, "one.md")
    watch.one_pass(cwd=str(clone))
    write(clone, "two.md")
    lock = clone / ".git" / "index.lock"
    lock.touch()
    reason = watch.one_pass(cwd=str(clone))["clones"]["api"]["reason"]
    assert "git's index lock was held" in reason
    assert f"api: {reason}" in watch.doctor_lines()
    assert lock.exists() and "notes/two.md" not in on_remote(bare)
    lock.unlink()
    assert "reason" not in watch.one_pass(cwd=str(clone))["clones"]["api"]
    assert "notes/two.md" in on_remote(bare)


def test_a_retry_leaves_a_held_file_behind(tmp_path, clock):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    write(clone, "held.md", f"token = {token()}\n")
    away(bare)
    watch.one_pass(cwd=str(clone))
    back(bare)
    clock.at += 61
    info = watch.one_pass(cwd=str(clone))["clones"]["api"]
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}
    assert info["held"] == [{"path": "notes/held.md",
                             "rule": "dropped: credentials/github-pat"}]


def test_a_clone_switched_back_to_main_is_left_alone(tmp_path):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    watch.one_pass(cwd=str(clone))
    before = git("rev-parse", "main", cwd=bare)
    git("checkout", "-q", "main", cwd=clone)
    write(clone, "two.md")
    state = watch.one_pass(cwd=str(clone))
    want = watch.BRANCH_PREFIX + state["branch_id"]
    assert f"clone on main, not {want}" in state["clones"]["api"]["reason"]
    assert git("rev-parse", "main", cwd=bare) == before
    assert git("rev-parse", "main", cwd=clone) == before
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}


def headless(clone):
    """Take from the clone what says which branch is origin's default."""
    git("remote", "set-head", "origin", "--delete", cwd=clone)


def other_branch(tmp_path, clone, bare):
    """Another session's branch on the remote, which the clone has fetched."""
    made = tmp_path / "remotes" / "api-made"
    git("checkout", "-q", "-b", "claude/x", cwd=made)
    git("commit", "-q", "--allow-empty", "-m", "another session's", cwd=made)
    git("push", "-q", "origin", "claude/x", cwd=made)
    git("fetch", "-q", cwd=clone)
    # A newer git's fetch writes the clone's origin/HEAD again.
    subprocess.run(["git", "symbolic-ref", "--delete", "refs/remotes/origin/HEAD"],
                   cwd=clone, capture_output=True)


@pytest.mark.parametrize("when", ["never", "before", "after the first push"])
def test_a_clone_with_no_origin_head_keeps_its_rules(tmp_path, when):
    allowed = f"token = {token()}\n"
    bare, clone = export(tmp_path, text=allowed)
    headless(clone)
    if when == "before":
        other_branch(tmp_path, clone, bare)
    for name in ("one.md", "two.md", "three.md"):
        write(clone, name)
        watch.one_pass(cwd=str(clone))
        assert f"notes/{name}" in on_remote(bare)
        if when == "after the first push" and name == "one.md":
            other_branch(tmp_path, clone, bare)
    # What main's copy already holds is no new finding.
    write(clone, "a.md", allowed + "more\n")
    assert watch.one_pass(cwd=str(clone))["clones"]["api"]["held"] == []
    assert git("show", f"{branches(bare)[0]}:notes/a.md", cwd=bare).endswith("more")
    write(clone, "by-hand.md")
    git("add", "-A", cwd=clone)
    git("commit", "-qm", "by hand", cwd=clone)
    write(clone, "four.md")
    assert watch.one_pass(cwd=str(clone))["clones"]["api"]["hand_commit"]
    assert on_remote(bare) == {f"notes/{name}.md" for name in ("a", "one", "two", "three")}


def test_the_default_branch_stays_known_when_origin_never_says_it(tmp_path):
    bare, clone = export(tmp_path)
    headless(clone)
    write(clone, "one.md")
    away(bare)
    watch.one_pass(cwd=str(clone))
    back(bare)
    # Origin's own HEAD names no branch it has, so it answers with none.
    git("symbolic-ref", "HEAD", "refs/heads/gone", cwd=bare)
    git("update-ref", "refs/remotes/origin/claude/x", "origin/main", cwd=clone)
    write(clone, "two.md")
    info = watch.one_pass(cwd=str(clone), last=True)["clones"]["api"]
    assert "reason" not in info
    assert on_remote(bare) == {"notes/a.md", "notes/one.md", "notes/two.md"}


def test_a_clone_whose_default_branch_is_unknown_is_left_alone(tmp_path, clock,
                                                               monkeypatch):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    headless(clone)
    other_branch(tmp_path, clone, bare)
    git("symbolic-ref", "HEAD", "refs/heads/gone", cwd=bare)
    before = git("rev-parse", "HEAD", cwd=clone)
    write(clone, "one.md")

    def reason():
        return watch.one_pass(cwd=str(clone))["clones"]["api"].get("reason")

    said = reason()
    assert "origin doesn't say which of its branches is the default" in said
    assert f"api: {said}" in watch.doctor_lines()
    assert "branch_id" not in watch.read_state()
    assert git("rev-parse", "HEAD", cwd=clone) == before and branches(bare) == []
    # Origin is asked once a minute, and the notes go once it has said.
    git("symbolic-ref", "HEAD", "refs/heads/main", cwd=bare)
    clock.at += 59
    assert reason() == said and branches(bare) == []
    clock.at += 2
    assert reason() is None
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}


def test_a_default_branch_the_clone_does_not_hold_is_not_guessed(tmp_path):
    bare, clone = export(tmp_path)
    headless(clone)
    other_branch(tmp_path, clone, bare)
    git("checkout", "-q", "claude/x", cwd=clone)
    git("update-ref", "-d", "refs/remotes/origin/main", cwd=clone)
    write(clone, "one.md")
    info = watch.one_pass(cwd=str(clone))["clones"]["api"]
    assert "origin's default branch is main, which this clone doesn't hold" in info["reason"]
    assert branches(bare) == []


def test_not_pushed_counts_only_what_the_export_lacks(tmp_path, clock):
    bare, clone = export(tmp_path)
    away(bare)
    counts = []
    for name in ("one.md", "two.md"):
        write(clone, name)
        info = watch.one_pass(cwd=str(clone))["clones"]["api"]
        counts.append(info["not_pushed_count"])
    assert counts == [1, 2]


def test_a_clone_that_fetches_one_branch_counts_its_pushes(tmp_path, clock):
    bare, clone = export(tmp_path)
    git("config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main",
        cwd=clone)
    for name in ("one.md", "two.md"):
        write(clone, name)
        info = watch.one_pass(cwd=str(clone))["clones"]["api"]
        assert f"notes/{name}" in on_remote(bare)
        assert info["not_pushed_count"] == 0
    away(bare)
    write(clone, "three.md")
    info = watch.one_pass(cwd=str(clone))["clones"]["api"]
    assert info["push_error"] and info["not_pushed_count"] == 1
    back(bare)
    clock.at += 61
    info = watch.one_pass(cwd=str(clone))["clones"]["api"]
    assert "push_error" not in info and info["not_pushed_count"] == 0


def test_once_keeps_the_id_the_loop_made(tmp_path, loop):
    bare, clone = export(tmp_path)
    first = loop(clone, {1: lambda: write(clone, "one.md")}, stop_s=30)
    write(clone, "two.md")
    assert watch.run_once()
    assert watch.read_state()["branch_id"] == first["branch_id"]
    assert "notes/two.md" in on_remote(bare)
    with files.lock(watch.lock_path(), timeout_s=0):
        assert watch.run_once() is False
