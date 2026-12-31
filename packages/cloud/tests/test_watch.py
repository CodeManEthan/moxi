"""The notes watcher over time: every change saved, a failed push tried again, and the
last pass at a stop. Real clones and bare remotes, repo's committer and secrets' scan;
only the clock is the test's own."""

from __future__ import annotations

import contextlib
import datetime
import importlib
import json
import os
import random
import re
import shutil
import signal
import string
import subprocess
import sys
import time
import types

import pytest
from moxi import files, modules, paths
from moxi import git as core_git
from moxi.terminal import pasted_line
from test_notesedits import _make_writable

from moxi_cloud import cli, doctor, marker, notesedits, notesgate, notestree, session, watch
from moxi_cloud.gitpieces import NOTES_GATE

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
posix_stop = pytest.mark.skipif(
    os.name == "nt", reason="Windows ends a process on SIGTERM without telling it")


def git(*args, cwd):
    done = subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True,
                          capture_output=True)
    return done.stdout.decode().strip()


def token(seed=7):
    """A made-up credential the scan finds."""
    rng = random.Random(seed)
    letters = string.ascii_letters + string.digits
    return "".join(("gh", "p_", *(rng.choice(letters) for _ in range(36))))


#: The folder this session's exports are made in once, each to be copied by `export`.
MADE = {}
#: What a made export's clones have as origin's address, until a copy's own is written.
NO_ADDRESS = "no-address"


@pytest.fixture(scope="session", autouse=True)
def made_exports(tmp_path_factory):
    MADE["top"] = tmp_path_factory.mktemp("exports")
    yield
    MADE.clear()


def make_export(top, name, text, more):
    """An export in `top`: its bare remote, the clone that made it and a session's clone."""
    bare, made, clone = (top / part for part in ("bare", "made", "clone"))
    top.mkdir()
    git("init", "-q", "--bare", "--template=", "-b", "main", str(bare), cwd=top)
    git("clone", "-q", "--template=", str(bare), str(made), cwd=top)
    (made / "notes").mkdir()
    (made / "notes" / "a.md").write_text(text)
    for note in more:
        write(made, note)
    (made / marker.MARKER).write_text(json.dumps({
        "format": 1, "name": name, "made": "2026-01-01T00:00:00Z", "source": "x",
        "files": 1, "left_out": 0, "include_binaries": False, "catalogue": []}))
    git("add", "-A", cwd=made)
    for message in ("export", "export again", "export once more"):
        git("commit", "-q", "--allow-empty", "-m", message, cwd=made)
    git("push", "-q", "origin", "main", cwd=made)
    git("clone", "-q", "--template=", str(bare), str(clone), cwd=top)
    for path in (made, clone):
        git("remote", "set-url", "origin", NO_ADDRESS, cwd=path)


def export(tmp_path, name="api", text="hello\n", more=()):
    """An export's bare remote, with the notes a.md and `more`, and a session's clone."""
    key = (name, text, more)
    if key not in MADE:
        MADE[key] = MADE["top"] / str(len(MADE))
        make_export(MADE[key], *key)
    remotes, clone = tmp_path / "remotes", tmp_path / "work" / name
    bare = remotes / f"{name}.git"
    for part, path in (("bare", bare), ("made", remotes / f"{name}-made"), ("clone", clone)):
        shutil.copytree(MADE[key] / part, path)
        config = path / ("config" if part == "bare" else ".git/config")
        config.write_text(config.read_text().replace(NO_ADDRESS, json.dumps(str(bare))))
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


@pytest.fixture(autouse=True)
def no_wait_for_the_index(monkeypatch):
    """A look right after a git command counts."""
    monkeypatch.setattr(notesedits, "INDEX_STILL_S", 0.0)


def row(state, clone):
    """The state's row of one clone."""
    return state["clones"][os.path.realpath(clone)]


def tree_of(state, clone):
    return notestree.trees_dir() / row(state, clone)["id"]


def commit(clone, message="by hand"):
    git("add", "-A", cwd=clone)
    git("commit", "-qm", message, cwd=clone)


def remote_text(bare, path, branch=None):
    return git("show", f"{branch or branches(bare)[0]}:notes/{path}", cwd=bare)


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
    assert "id" not in row(watch.one_pass(cwd=str(clone)), clone)
    assert not notestree.trees_dir().exists() and branches(bare) == []
    ids = []
    for name in ("one.md", "two.md", "three.md"):
        write(clone, name)
        state = watch.one_pass(cwd=str(clone))
        assert state == watch.read_state()
        assert f"notes/{name}" in on_remote(bare)
        assert row(state, clone)["waiting"] == {} and "reason" not in row(state, clone)
        ids.append(row(state, clone)["id"])
    assert len(set(ids)) == 1
    assert re.fullmatch(r"\d{8}t\d{4}-[0-9a-f]{6}", ids[0])
    assert branches(bare) == [watch.BRANCH_PREFIX + ids[0]]


@pytest.mark.parametrize("steps, undo", [
    ([("rm", "-q", "notes/a.md")], ("stash",)),
    ([("rm", "-q", "notes/a.md"), ("commit", "-qm", "gone")],
     ("reset", "-q", "--hard", "origin/main")),
], ids=["stashed", "reset"])
def test_a_deletion_the_watcher_has_saved_is_undone_with_the_note(tmp_path, steps, undo):
    """The watcher's own branch is one of the clone's, and it still has the deletion."""
    bare, clone = export(tmp_path)
    watch.one_pass(cwd=str(clone))
    for step in steps:
        git(*step, cwd=clone)
    watch.one_pass(cwd=str(clone))
    assert "notes/a.md" not in on_remote(bare)
    git(*undo, cwd=clone)
    watch.one_pass(cwd=str(clone))
    assert "notes/a.md" in on_remote(bare)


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
    assert row(first, clone)["id"] == row(second, clone)["id"]
    assert branches(bare) == [watch.BRANCH_PREFIX + row(first, clone)["id"]]


def test_the_loop_keeps_saving_when_the_clone_it_was_started_in_is_removed(tmp_path, loop):
    bare, clone = export(tmp_path)

    def made_again():
        remove_clone(clone)
        git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
        write(clone, "two.md")

    # The third note is left to the last pass.
    state = loop(clone, {2: lambda: write(clone, "one.md"), 32: made_again,
                         70: lambda: write(clone, "three.md")}, stop_s=71)
    assert "last_error" not in state
    assert sorted(sorted(texts) for texts in held_texts(bare).values()) == [
        ["a.md", "one.md"], ["a.md", "three.md", "two.md"]]
    assert os.path.samefile(os.getcwd(), clone)


def test_a_home_given_as_a_relative_path_is_read_from_where_the_loop_starts(tmp_path, loop,
                                                                            monkeypatch):
    bare, clone = export(tmp_path)
    monkeypatch.setenv("MOXI_CLOUD_HOME", os.path.join("..", "relative"))
    state = loop(clone, {1: lambda: write(clone, "one.md")}, stop_s=30)
    assert "notes/one.md" in on_remote(bare) and "reason" not in row(state, clone)
    assert watch.state_path().resolve().is_relative_to(tmp_path / "work" / "relative")
    assert tree_of(state, clone).is_dir()
    assert not (clone / "relative").exists()


def test_a_failed_push_is_tried_again_once_the_minute_is_over(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)

    def at(seconds):
        clock.at = clock.start + seconds
        found = row(watch.one_pass(cwd=str(clone)), clone)
        return found.get("push_error"), found.get("push_error_since")

    write(clone, "one.md")
    away(bare)
    error, since = at(0)
    assert error and since == "2027-01-15T08:00:00Z"
    # Every later try fails as well, and the first failure's time stays.
    for seconds in (5, 65, 130, 200, 265, 330):
        again, first = at(seconds)
        assert again and first == since
    assert any("push refused since " in line for line in watch.doctor_lines())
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
    write(clone, "one.md", "again\n")
    write(clone, "two.md")
    clock.at += 61
    info = row(watch.one_pass(cwd=str(clone), settle=True), clone)
    # The push's own error first, so a push that failed says why.
    assert "push_error" not in info, info["push_error"]
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}, info
    # A note whose earlier text has just been pushed waits from now on.
    assert {path: waits["since"] for path, waits in info["waiting"].items()} == {
        "notes/one.md": clock.at, "notes/two.md": clock.at}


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
        26: lambda: (failed.append(row(watch.read_state(), clone)["push_error"]),
                     back(bare), write(clone, "two.md"))}, stop_s=27)
    assert failed and failed[0]
    assert on_remote(bare) == {"notes/a.md", "notes/one.md", "notes/two.md"}
    assert "push_error" not in row(state, clone)


@posix_stop
@pytest.mark.parametrize("how", ["sigterm", "stop"])
def test_the_real_process_pushes_what_waits_when_it_is_stopped(tmp_path, monkeypatch, how):
    monkeypatch.setenv(session.REMOTE_ENV, "true")
    bare, clone = export(tmp_path)
    monkeypatch.chdir(clone)
    write(clone, "one.md")
    away(bare)
    assert watch.run_once()
    assert row(watch.read_state(), clone)["push_error"]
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
        tree = tree_of(watch.read_state(), clone)
        assert git("status", "--porcelain", "notes", cwd=tree) == ""
        assert git("log", "-1", "--format=%ae", cwd=tree).endswith("@moxi-cloud.invalid")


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
    trees = [tree_of(watch.read_state(), clone) for clone in clones]
    assert [(tree / "notes" / "two.md").exists() for tree in trees] == [False, True]
    assert git("status", "--porcelain", "notes", cwd=trees[1]) == ""


def test_a_clone_without_its_marker_is_still_saved(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    # Nothing but the state leads to it: no marker, and the watcher runs elsewhere.
    monkeypatch.chdir(tmp_path)
    write(clone, "one.md")
    watch.one_pass(cwd=str(clone))
    git("rm", "-q", marker.MARKER, cwd=clone)
    commit(clone)
    write(clone, "two.md")
    assert watch.one_pass(cwd=str(tmp_path))["watching"] == 1
    assert on_remote(bare) == {"notes/a.md", "notes/one.md", "notes/two.md"}


def test_a_pass_leaves_the_index_alone(tmp_path):
    _, clone = export(tmp_path)
    index = clone / ".git" / "index"
    os.utime(clone / "notes" / "a.md", (1_700_000_000, 1_700_000_000))
    before = index.read_bytes()
    write(clone, "one.md")
    for _ in range(2):
        watch.one_pass(cwd=str(clone))
    assert index.read_bytes() == before


def test_a_commit_that_fails_says_why(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    write(clone, "one.md")
    tree = tree_of(watch.one_pass(cwd=str(clone)), clone)
    write(clone, "two.md")
    hook(clone, "pre-commit", "echo not today >&2; exit 1")
    reason = row(watch.one_pass(cwd=str(clone)), clone)["reason"]
    assert "the commit failed" in reason
    assert any(line.endswith(f": {reason}") for line in watch.doctor_lines())
    assert (tree / "notes" / "two.md").exists() and "notes/two.md" not in on_remote(bare)
    (clone / ".git" / "hooks" / "pre-commit").unlink()
    assert "reason" not in row(watch.one_pass(cwd=str(clone)), clone)
    assert "notes/two.md" in on_remote(bare)


def test_a_retry_leaves_a_held_file_behind(tmp_path, clock):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    write(clone, "held.md", f"token = {token()}\n")
    away(bare)
    watch.one_pass(cwd=str(clone))
    back(bare)
    clock.at += 61
    info = row(watch.one_pass(cwd=str(clone)), clone)
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}
    assert [(held["path"], held["rule"]) for held in info["held"]] == [
        ("notes/held.md", "dropped: credentials/github-pat")]


def test_the_row_warns_where_git_runs_no_gate(tmp_path, monkeypatch):
    repo = modules.load("repo", interface=1).api
    bare, clone = export(tmp_path)
    hooks_dir = tmp_path / "outside-hooks"
    hooks_dir.mkdir()
    git("config", "core.hooksPath", str(hooks_dir), cwd=clone)
    repo.add(clone, mode="shim")
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    watch.one_pass(cwd=str(clone))

    write(clone, "agent.md", token())
    commit(clone)
    git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
    assert remote_text(bare, "agent.md", "agent") == token()

    lines = [line.text for line in watch.report() if line.warns]
    assert any(str(clone) in line and "Git doesn't run the notes push gate" in line
               and "pre-push" in line for line in lines), lines


def test_the_shim_keeps_the_existing_hook_and_covers_linked_trees(tmp_path):
    repo = modules.load("repo", interface=1).api
    bare, clone = export(tmp_path)
    repo.add(clone, mode="shim")
    hook(clone, "pre-push", "echo existing-hook >&2; exit 1")
    watch.one_pass(cwd=str(clone))
    linked_dir = tmp_path / "linked"
    git("worktree", "add", "-qb", "agent", str(linked_dir), cwd=clone)
    write(linked_dir, "two.md")
    commit(linked_dir)

    status, = repo.status(linked_dir)
    assert status["events"]["pre-push"]["via"] == "shim"
    assert NOTES_GATE in status["events"]["pre-push"]["pieces"]
    with pytest.raises(subprocess.CalledProcessError) as refused:
        git("push", "origin", "agent", cwd=linked_dir)
    assert b"existing-hook" in refused.value.stderr
    assert not git("branch", "--list", "agent", cwd=bare)


@pytest.mark.parametrize(("where", "place"), [
    ("older file", b"notes/agent.md:1"),
    ("message", b"message line 1"),
    ("name and text", b"path "),
])
def test_the_notes_push_gate_refuses_a_new_credential(tmp_path, where, place):
    repo = modules.load("repo", interface=6).api
    bare, clone = export(tmp_path)
    repo.add(clone, mode="shim")
    watch.one_pass(cwd=str(clone))
    git("checkout", "-qb", "notes-cloud/agent", cwd=clone)

    if where == "message":
        write(clone, "agent.md")
        commit(clone, token())
    elif where == "older file":
        write(clone, "agent.md", token())
        commit(clone)
        write(clone, "agent.md")
        commit(clone)
    else:
        write(clone, f"{token()}.md", token())
        commit(clone)
    with pytest.raises(subprocess.CalledProcessError) as refused:
        git("push", "origin", "HEAD:refs/heads/notes-cloud/agent", cwd=clone)
    assert b"The push would carry a credential. Nothing was pushed." in refused.value.stderr
    assert place in refused.value.stderr
    assert b"credentials/github-pat" in refused.value.stderr
    assert token().encode() not in refused.value.stderr
    assert not git("branch", "--list", "notes-cloud/agent", cwd=bare)
    history_dir = clone / ".git" / "moxi-repo" / "hook-history"
    kept = b"".join(path.read_bytes() for path in history_dir.rglob("*") if path.is_file())
    assert b'"secret"' in kept
    assert token().encode() not in kept
    assert token().encode() not in watch.state_path().read_bytes()


def test_config_hook_refuses_with_an_external_hooks_dir(tmp_path):
    repo = modules.load("repo", interface=6).api
    version = git("version", cwd=tmp_path).split()[2].split(".")
    if tuple(map(int, version[:2])) < (2, 54):
        pytest.skip("Git 2.54 or newer is needed for config hooks")
    bare, clone = export(tmp_path)
    hooks_dir = tmp_path / "outside-hooks"
    hooks_dir.mkdir()
    git("config", "core.hooksPath", str(hooks_dir), cwd=clone)
    repo.add(clone, mode="config")
    watch.one_pass(cwd=str(clone))
    status, = repo.status(clone)
    assert status["events"]["pre-push"]["via"] == "config entry"
    write(clone, "agent.md", token())
    commit(clone)
    with pytest.raises(subprocess.CalledProcessError) as refused:
        git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
    assert b"credentials/github-pat" in refused.value.stderr
    assert not git("branch", "--list", "agent", cwd=bare)


def test_gate_judges_without_a_known_default_branch(tmp_path):
    bare, clone = export(tmp_path)
    unknown_default(tmp_path, bare, clone)
    write(clone, "agent.md", token())
    commit(clone)
    with pytest.raises(subprocess.CalledProcessError) as refused:
        git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
    assert b"credentials/github-pat" in refused.value.stderr
    assert b"reset --soft" not in refused.value.stderr
    git("reset", "--hard", "HEAD^", cwd=clone)
    write(clone, "agent.md")
    commit(clone)
    git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
    assert remote_text(bare, "agent.md", "agent") == "written"


@pytest.mark.parametrize("reason", ["read", "no-answer", "missing", "raised", "incomplete"])
def test_the_notes_push_gate_refuses_when_it_cannot_judge(tmp_path, monkeypatch, reason):
    repo = modules.load("repo", interface=6).api
    secrets = modules.load("secrets", interface=1).api
    ctx = repo.HookContext("pre-push", ("origin", str(tmp_path / "bare")),
                           b"refs/heads/main 123 refs/heads/main 000\n")

    def unreadable(*args, **kwargs):
        if reason == "no-answer":
            raise repo.Unanswered("bare", "couldn't connect", "git ls-remote bare")
        raise repo.ReadError(token())

    def scan(_git, _commits, _address, judge):
        if reason == "raised":
            judge("nothing", "@message")
        return types.SimpleNamespace(incomplete=True)

    load = modules.load

    def missing(name, **kwargs):
        return types.SimpleNamespace(ok=False) if name == "secrets" else load(name, **kwargs)

    def raised(*args, **kwargs):
        raise RuntimeError(token())

    monkeypatch.setattr(repo, "outgoing", unreadable if reason in ("read", "no-answer")
                        else lambda *args, **kwargs: repo.Outgoing(("123",)))
    monkeypatch.setattr(repo, "scan_push", scan)
    if reason == "missing":
        monkeypatch.setattr(modules, "load", missing)
    if reason == "raised":
        monkeypatch.setattr(secrets, "scan", raised)
    answer = notesgate.pre_push(ctx)
    assert answer.kind == "refuse"
    assert answer.reason == {"read": "unreadable", "no-answer": "no-answer"}.get(
        reason, "scan-unavailable")
    assert token() not in "\n".join(answer.lines)
    assert "Nothing was pushed." in answer.lines
    assert ("git ls-remote" in "\n".join(answer.lines)) == (reason == "no-answer")


def test_the_gate_refuses_every_push_on_a_repo_without_its_interface(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "agent.md")
    commit(clone)
    tip = git("rev-parse", "HEAD", cwd=clone)
    api, load = modules.load("repo", interface=6).api, modules.load

    def older(name, *, interface=None):
        if name == "repo" and interface == 6:
            return types.SimpleNamespace(ok=False)
        return load(name, interface=interface)

    monkeypatch.setattr(modules, "load", older)
    monkeypatch.chdir(clone)

    def push(local_ref, local_sha):
        line = f"{local_ref} {local_sha} refs/heads/agent {'0' * 40}\n"
        return notesgate.pre_push(api.HookContext("pre-push", ("origin", str(bare)),
                                                  line.encode()))

    answer = push("refs/heads/main", tip)
    assert (answer.kind, answer.reason) == ("refuse", "scan-unavailable")
    assert "Update moxi-repo" in answer.lines[0] and "Nothing was pushed." in answer.lines
    assert push("(delete)", "0" * 40).kind == "ok"


@pytest.mark.parametrize("by", ["gate", "watcher"])
def test_a_text_the_scanner_answers_unscanned_goes_nowhere(tmp_path, monkeypatch, by):
    # A note the export has with the same text allows nothing: nobody scanned that one either.
    bare, clone = export(tmp_path, text="too hard\n")
    repo = modules.load("repo", interface=6).api
    secrets = modules.load("secrets", interface=1).api
    scan = secrets.scan
    hit, = scan(token(), ("credentials",), path="notes/x.md")

    def unfinished(text, sets, *, path=None):
        if "too hard" in text:
            return [type(hit)("credentials", "unscanned", "not scanned", 0, len(text), 1,
                              "sha256:0")]
        return scan(text, sets, path=path)

    monkeypatch.setattr(secrets, "scan", unfinished)
    write(clone, "hard.md", "too hard\n")
    write(clone, "clean.md")
    if by == "watcher":
        info = row(passes(clone), clone)
        assert [(held["path"], held["rule"]) for held in info["held"]] == [
            ("notes/hard.md", "dropped: credentials/unscanned")]
        assert on_remote(bare) == {"notes/a.md", "notes/clean.md"}
        return
    commit(clone)
    monkeypatch.chdir(clone)
    line = f"refs/heads/main {git('rev-parse', 'HEAD', cwd=clone)} refs/heads/agent {'0' * 40}\n"
    answer = notesgate.pre_push(repo.HookContext("pre-push", ("origin", str(bare)),
                                                 line.encode()))
    assert (answer.kind, answer.reason) == ("refuse", "scan-unavailable")
    assert "The credentials scan couldn't finish." in answer.lines


@pytest.mark.parametrize("change", ["quoted", "edited", "renamed", "renamed and edited", "new"])
def test_the_gate_uses_the_default_branch_notes_as_its_allowance(tmp_path, change):
    text = f"token = {token()}\n"
    bare, clone = export(tmp_path, text=text)
    repo = modules.load("repo", interface=6).api
    repo.add(clone, mode="shim")
    passes(clone)
    name = "a.md"
    if change.startswith("renamed"):
        name = "moved.md"
        (clone / "notes" / "a.md").rename(clone / "notes" / name)
    if change == "quoted":
        write(clone, "quoted.md", text)
    elif change != "renamed":
        write(clone, name, text + (f"token = {token(8)}\n" if change == "new" else "edit\n"))
    commit(clone)

    if change == "new":
        with pytest.raises(subprocess.CalledProcessError) as refused:
            git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
        assert b"notes/a.md:2 credentials/github-pat" in refused.value.stderr
        assert b"notes/a.md:1 credentials/github-pat" not in refused.value.stderr
    else:
        git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
        assert remote_text(bare, "quoted.md" if change == "quoted" else name, "agent").startswith(
            text.strip())


@pytest.mark.parametrize("mode", ["another remote", "pushurl", "multiple"])
def test_the_allowance_only_applies_to_one_origin_address(tmp_path, mode):
    text = f"token = {token()}\n"
    bare, clone = export(tmp_path, text=text)
    elsewhere = bare.with_name("elsewhere.git")
    shutil.copytree(bare, elsewhere)
    if mode == "another remote":
        git("remote", "add", "elsewhere", str(elsewhere), cwd=clone)
    else:
        git("remote", "set-url", "--push", "origin",
            str(bare if mode == "multiple" else elsewhere), cwd=clone)
        if mode == "multiple":
            git("remote", "set-url", "--add", "--push", "origin", str(elsewhere), cwd=clone)
    passes(clone)
    write(clone, "quoted.md", text)
    commit(clone)
    remote = "elsewhere" if mode == "another remote" else "origin"

    with pytest.raises(subprocess.CalledProcessError) as refused:
        git("push", remote, "HEAD:refs/heads/agent", cwd=clone)
    assert b"notes/quoted.md:1 credentials/github-pat" in refused.value.stderr
    assert not git("branch", "--list", "agent", cwd=elsewhere)
    assert not git("branch", "--list", "agent", cwd=bare)
    if mode != "another remote":
        write(clone, "clean.md")
        info = row(passes(clone), clone)
        assert any("matching fetch and push address" in line for line in info["push_gate"]["lines"])
        assert "notes/clean.md" in on_remote(elsewhere)
        assert "notes/quoted.md" not in on_remote(elsewhere)


@pytest.mark.parametrize("new_repo", ["empty", "a main of its own", "behind"])
@pytest.mark.parametrize("who", ["agent", "watcher"])
def test_a_new_origin_address_gets_no_credential_the_old_one_had(tmp_path, clock, new_repo, who):
    text = f"token = {token()}\n"
    bare, clone = export(tmp_path)
    write(clone, "first.md")
    passes(clone)
    made = bare.with_name("api-made")
    write(made, "b.md", text)
    commit(made)
    git("push", "-q", "origin", "main", cwd=made)
    git("fetch", "-q", "origin", cwd=clone)
    if new_repo == "a main of its own":
        other, _ = export(tmp_path, name="other")
    else:
        other = bare.with_name("other.git")
        git("init", "-q", "--bare", "--template=", "-b", "main", str(other), cwd=tmp_path)
        if new_repo == "behind":
            git("push", "-q", str(other), "main^:refs/heads/main", cwd=made)
    git("remote", "set-url", "origin", str(other), cwd=clone)

    write(clone, "quoted.md", text)
    if who == "agent":
        commit(clone)
        with pytest.raises(subprocess.CalledProcessError) as refused:
            git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
        assert b"notes/quoted.md:1 credentials/github-pat" in refused.value.stderr
        assert not git("branch", "--list", "agent", cwd=other)
    else:
        clock.at += 61
        info = row(passes(clone), clone)
        assert "The push would carry a credential" in info["push_error"]
        assert not branches(other)
    # The same push goes to the repository the text came from.
    git("remote", "set-url", "origin", str(bare), cwd=clone)
    if who == "agent":
        git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
    else:
        clock.at += 61
        passes(clone)
    assert remote_text(bare, "quoted.md", "agent" if who == "agent" else None) == text.strip()


@pytest.mark.parametrize("silent", ["at first", "when asked for the default tip", "never"])
def test_an_address_that_gives_no_answer_gets_no_allowance(tmp_path, monkeypatch, silent):
    text = f"token = {token()}\n"
    bare, clone = export(tmp_path, text=text)
    write(clone, "quoted.md", text)
    commit(clone)
    tip = git("rev-parse", "HEAD", cwd=clone)
    repo = modules.load("repo", interface=6).api
    asked = []

    def outgoing(_git, _remote, updates, **how):
        asked.append([update.local_sha for update in updates])
        if len(asked) == 1:
            return repo.Outgoing((tip,), "no answer" if silent == "at first" else None)
        if silent != "never":
            raise repo.Unanswered("bare", "no answer", "git ls-remote bare")
        return repo.Outgoing(())

    monkeypatch.setattr(repo, "outgoing", outgoing)
    monkeypatch.chdir(clone)
    line = f"refs/heads/main {tip} refs/heads/agent {'0' * 40}\n"
    answer = notesgate.pre_push(repo.HookContext("pre-push", ("origin", str(bare)),
                                                 line.encode()))
    assert answer.kind == ("ok" if silent == "never" else "refuse")
    default = git("rev-parse", "origin/main", cwd=clone)
    assert asked == ([[tip]] if silent == "at first" else [[tip], [default]])


@pytest.mark.parametrize("by", ["watcher", "gate"])
def test_a_new_credential_costs_the_same_reads_however_many_notes_there_are(
        tmp_path, monkeypatch, by):
    repo = modules.load("repo", interface=6).api
    secrets = modules.load("secrets", interface=1).api
    seen_through, init = secrets.seen_through, subprocess.Popen.__init__
    started, judged = [], []

    def start(self, args, *more, **kwargs):
        if "cat-file" in args:
            started.append(args)
        init(self, args, *more, **kwargs)

    def judge(c):
        judged.append(c)
        return seen_through(c)

    counts = []
    for name, more in (("few", 2), ("many", 300)):
        bare, clone = export(tmp_path, name, more=tuple(f"n{n}.md" for n in range(more)))
        passes(clone)
        for n in range(3):
            write(clone, f"held{n}.md", token(n))
        commit(clone)
        tip = git("rev-parse", "HEAD", cwd=clone)
        line = f"refs/heads/main {tip} refs/heads/agent {'0' * 40}\n"
        started.clear()
        judged.clear()
        with monkeypatch.context() as patch:
            patch.setattr(subprocess.Popen, "__init__", start)
            patch.setattr(secrets, "seen_through", judge)
            if by == "watcher":
                assert len(row(passes(clone), clone)["held"]) == 3
            else:
                patch.chdir(clone)
                assert notesgate.pre_push(repo.HookContext(
                    "pre-push", ("origin", str(bare)), line.encode())).kind == "refuse"
        assert len(judged) == len(set(judged))
        counts.append(len(started))
    assert counts[0] == counts[1] > 0


def test_the_watcher_allows_a_known_credential_on_a_repo_without_the_batch_read(
        tmp_path, monkeypatch):
    text = f"token = {token()}\n"
    bare, clone = export(tmp_path, text=text)
    repo = modules.load("repo", interface=1).api
    older = types.SimpleNamespace(**{name: getattr(repo, name) for name in repo.__all__
                                     if name != "blob_contents"})
    monkeypatch.setattr(watch, "_repo_api", lambda: older)
    write(clone, "quoted.md", text)
    write(clone, "new.md", token(8))
    info = row(passes(clone), clone)
    assert [held["path"] for held in info["held"]] == ["notes/new.md"]
    assert remote_text(bare, "quoted.md") == text.strip()


def test_a_note_over_the_size_cap_is_held_alone(tmp_path, clock, said):
    bare, clone = export(tmp_path)
    write(clone, "big.md", "plain words\n" * 1_000_000)
    write(clone, "small.md")
    info = row(passes(clone), clone)
    assert on_remote(bare) == {"notes/a.md", "notes/small.md"}
    assert "push_error" not in info
    _, lines = said()
    assert f"{clone}: notes/big.md is held, not saved (over 10485760 bytes)" in lines
    write(clone, "big.md", "shorter\n")
    passes(clone)
    assert on_remote(bare) == {"notes/a.md", "notes/big.md", "notes/small.md"}


def test_the_gate_checks_a_file_of_any_size(tmp_path):
    bare, clone = export(tmp_path)
    passes(clone)
    write(clone, "big.md", "plain words\n" * 1_000_000 + token())
    commit(clone)
    with pytest.raises(subprocess.CalledProcessError) as refused:
        git("push", "origin", "HEAD:refs/heads/agent", cwd=clone)
    assert b"notes/big.md:1000001 credentials/github-pat" in refused.value.stderr
    assert not git("branch", "--list", "agent", cwd=bare)


def test_the_watcher_names_held_notes_by_number_and_explains_pending_deletions(
        tmp_path, clock, said):
    bare, clone = export(tmp_path, more=("b.md",))
    passes(clone)
    path = f"{token()}.md"
    write(clone, path, "held\n")
    write(clone, "clean.md", "also saved\n")
    (clone / "notes" / "b.md").unlink()

    info = row(passes(clone), clone)
    assert on_remote(bare) == {"notes/a.md", "notes/b.md", "notes/clean.md"}
    assert f"notes/{path}" in {held["path"] for held in info["held"]}
    assert token().encode() in watch.state_path().read_bytes()
    # The copy, waiting and lost-clone lines also use the locator if they name it.
    info["memory"]["made"] = [f"notes/{path}"]
    info["lost"] = True
    for lines in (watch._of_row(info), watch._of_clone(info), watch._of_retired(info)):
        shown = watch._hide_held_names(info, lines)
        assert any("held note 1" in line.text for line in shown)
        assert all(token() not in line.text for line in shown)
    _, lines = said()
    assert any(str(clone) in line and "rename the note" in line and "next save" in line
               for line in lines)
    assert all(token() not in line for line in lines)
    (clone / "notes" / path).rename(clone / "notes" / "renamed.md")
    passes(clone)
    assert on_remote(bare) == {"notes/a.md", "notes/clean.md", "notes/renamed.md"}


def test_an_existing_watcher_ref_needs_no_extra_remote_read(tmp_path, clock):
    text = f"token = {token()}\n"
    bare, clone = export(tmp_path, text=text)
    write(clone, "first.md")
    passes(clone)
    # Hold the watcher's push after it judges the note against the old tip.
    away(bare)
    write(clone, "second.md", text)
    info = row(passes(clone), clone)
    assert not info["held"]
    back(bare)
    made = bare.with_name("api-made")
    write(made, "a.md", "removed\n")
    commit(made)
    git("push", "origin", "main", cwd=made)
    git("fetch", "origin", cwd=clone)
    git("config", "remote.origin.uploadpack", "missing-upload-pack", cwd=clone)
    clock.at += 61
    passes(clone)
    assert remote_text(bare, "second.md") == text.strip()


def test_a_note_of_the_export_held_for_its_text_shows_no_name_with_a_finding(
        tmp_path, clock, said):
    names = (f"{token()}.md", f"{token(9)}.copy-2.md")
    bare, clone = export(tmp_path, more=names)
    for name in names:
        write(clone, name, token(8))
    write(clone, "a.md", token(8))
    info = row(passes(clone), clone)
    assert {held["path"] for held in info["held"]} == {
        "notes/a.md", *(f"notes/{name}" for name in names)}
    info["memory"]["made"] = [f"notes/{names[1]}"]
    watch._write_state(None, {**watch.read_state(), "clones": {str(clone): info}})
    _, lines = said()
    held = [line for line in lines if "is held, not saved (dropped: credentials/github-pat)" in line]
    assert len(held) == 3 and any(": notes/a.md is held" in line for line in held)
    assert sum(": held note " in line for line in held) == 2
    assert any("is a second copy of held note" in line for line in lines)
    for part in (token(), token(9), "copy-2"):
        assert not any(part in line for line in lines)


@pytest.mark.parametrize("reads", ["hang", "fail"])
def test_a_first_push_whose_address_answers_no_read_holds_up_no_other_in_the_last_pass(
        tmp_path, monkeypatch, reads):
    (silent, stuck), (bare, clone) = (export(tmp_path, name) for name in ("api", "web"))
    # The clone the watcher runs in is found first. Its address takes a push all the same.
    monkeypatch.chdir(stuck)
    git("config", "remote.origin.uploadpack",
        "sleep 25; git-upload-pack" if reads == "hang" else "missing-upload-pack", cwd=stuck)
    assert list(passes(stuck)["clones"]) == [os.path.realpath(each) for each in (stuck, clone)]
    for each in (stuck, clone):
        write(each, "one.md")
    monkeypatch.setattr(watch, "STOP_PASS_TIMEOUT_S", 20.0)
    watch._stop_pass(None, "test", str(stuck))
    assert "notes/one.md" in on_remote(bare)
    assert on_remote(silent) == set()
    if reads == "fail":
        assert "The push address didn't say which commits it has" in row(
            watch.read_state(), stuck)["push_error"]
    git("config", "--unset", "remote.origin.uploadpack", cwd=stuck)
    passes(stuck, last=True)
    assert "notes/one.md" in on_remote(silent)


def move_default_branch(bare):
    """Give the export a newer snapshot, which its clones don't have."""
    made = bare.with_name(f"{bare.stem}-made")
    write(made, "newer.md")
    commit(made)
    git("push", "-q", "origin", "main", cwd=made)


@pytest.mark.parametrize("last", [False, True])
def test_a_slow_first_push_gets_home_in_any_pass_but_the_last(tmp_path, monkeypatch, last):
    """The gate judges the slow clone's push in this process, in the environment its git
    hook would get, on a clock where each of its reads of the address takes 3 s."""
    (slow, slow_clone), (bare, clone) = (export(tmp_path, name) for name in ("api", "web"))
    passes(slow_clone)
    move_default_branch(slow)
    for each in (slow_clone, clone):
        write(each, "one.md")
    repo = modules.load("repo", interface=6).api
    ticks, reads = [0.0], []

    class SlowReads(repo.HookContext):
        def git(self, *args, timeout_s=None, **how):
            for read in {"--heads", "fetch"}.intersection(args):
                reads.append(read)
                ticks[0] += min(3.0, timeout_s)
                if timeout_s < 3.0:
                    raise subprocess.TimeoutExpired(["git", read], timeout_s)
            return super().git(*args, timeout_s=timeout_s, **how)

    committer = importlib.import_module("moxi_repo.committer")
    run = committer._g

    def run_git(state, *args, **how):
        tree = state.where.top
        if args[0] == "push" and git("remote", "get-url", "origin", cwd=tree) == str(slow):
            ref = args[-1].partition(":")[2]
            line = f"{ref} {git('rev-parse', ref, cwd=tree)} {ref} {'0' * 40}\n"
            with contextlib.chdir(tree):
                answer = notesgate.pre_push(SlowReads("pre-push", ("origin", str(slow)),
                                                      line.encode()))
            if answer.kind != "ok":
                return subprocess.CompletedProcess(args, 1, "", f"repo: {answer.lines[0]}\n")
        return run(state, *args, **how)

    monkeypatch.setattr("moxi_repo.outgoing._clock", lambda: ticks[0])
    monkeypatch.setattr(committer, "_g", run_git)
    info = row(passes(slow_clone, last=last), slow_clone)
    assert reads == ["--heads", "fetch"]
    assert "notes/one.md" in on_remote(bare)
    if last:
        assert "didn't say which commits it has" in info["push_error"]
        assert on_remote(slow) == set() and ticks[0] <= notesgate.LAST_PASS_ASK_S
    else:
        assert "push_error" not in info and "notes/one.md" in on_remote(slow)


def test_only_the_last_passes_pushes_carry_its_mark(tmp_path, monkeypatch):
    _, clone = export(tmp_path)
    seen = tmp_path / "seen"
    hook(clone, "pre-push", f'echo "${{MOXI_CLOUD_LAST_PASS-none}}" >> "{seen.as_posix()}"')
    monkeypatch.setenv("MOXI_CLOUD_LAST_PASS", "1")
    for name, last in (("one.md", False), ("two.md", True), ("three.md", False)):
        write(clone, name)
        passes(clone, last=last)
        assert "MOXI_CLOUD_LAST_PASS" not in os.environ
    assert seen.read_text().split() == ["none", "1", "none"]


@pytest.mark.parametrize("mark, budget_s", [
    (None, None), ("", None), ("0", None), ("yes", None), ("1", 5.0)])
def test_the_gate_has_a_short_budget_only_for_the_last_passes_push(
        tmp_path, monkeypatch, mark, budget_s):
    bare, clone = export(tmp_path)
    away(bare)
    write(clone, "one.md")
    tree = tree_of(passes(clone), clone)
    back(bare)
    if mark is None:
        monkeypatch.delenv("MOXI_CLOUD_LAST_PASS", raising=False)
    else:
        monkeypatch.setenv("MOXI_CLOUD_LAST_PASS", mark)
    repo = modules.load("repo", interface=6).api
    outgoing, budgets = repo.outgoing, []

    def ask(*args, **how):
        budgets.append(how.get("budget_s"))
        return outgoing(*args, **how)

    monkeypatch.setattr(repo, "outgoing", ask)
    monkeypatch.chdir(tree)
    tip = git("rev-parse", "HEAD", cwd=tree)
    ref = git("symbolic-ref", "HEAD", cwd=tree)
    for remote_ref in (ref, "refs/heads/agent"):
        line = f"{ref} {tip} {remote_ref} {'0' * 40}\n"
        assert notesgate.pre_push(repo.HookContext(
            "pre-push", ("origin", str(bare)), line.encode())).kind == "ok"
    # An agent's push has repo's own budget whatever the mark says.
    assert budgets == [budget_s, None]


def test_the_gate_asks_once_about_a_first_push_and_ends_before_the_push_does(
        tmp_path, monkeypatch):
    text = f"token = {token()}\n"
    bare, clone = export(tmp_path, text=text)
    away(bare)
    write(clone, "quoted.md", text)
    tree = tree_of(passes(clone), clone)
    # An address that lacks the base and the default tip leaves the most to find out.
    other, _ = export(tmp_path, name="other")
    git("remote", "set-url", "origin", str(other), cwd=clone)
    repo = modules.load("repo", interface=6).api
    asked = []

    class Reads(repo.HookContext):
        def git(self, *args, **how):
            if "--heads" in args:
                asked.append(how["timeout_s"])
            return super().git(*args, **how)

    monkeypatch.chdir(tree)
    tip = git("rev-parse", "HEAD", cwd=tree)
    ref = git("symbolic-ref", "HEAD", cwd=tree)
    answer = notesgate.pre_push(Reads("pre-push", ("origin", str(other)),
                                      f"{ref} {tip} {ref} {'0' * 40}\n".encode()))
    assert answer.kind == "refuse" and notesgate.NOT_THERE in answer.lines[0]
    timeout_s, = asked
    committer = importlib.import_module("moxi_repo.committer")
    assert notesgate.LAST_PASS_ASK_S < timeout_s < committer.PUSH_TIMEOUT


@pytest.mark.parametrize("rewrite", [False, True])
def test_the_gate_judges_an_old_base_that_the_address_no_longer_has(tmp_path, said, rewrite):
    bare, clone = export(tmp_path, text=f"token = {token()}\n")
    made = bare.with_name("api-made")
    write(made, "a.md", "removed\n")
    commit(made)
    git("push", "origin", "main", cwd=made)
    git("pull", "--ff-only", cwd=clone)
    passes(clone)
    other, _ = export(tmp_path, name="other")
    if rewrite:
        git("fetch", str(other), "main", cwd=bare)
        git("update-ref", "refs/heads/main", "FETCH_HEAD", cwd=bare)
        git("fetch", "--prune", "origin", cwd=clone)
    else:
        git("remote", "set-url", "origin", str(other), cwd=clone)
    write(clone, "clean.md")
    info = row(passes(clone), clone)
    assert ("The push would carry a credential the push address doesn't have. Nothing was "
            "pushed.") in info["push_error"]
    assert not branches(other) and not branches(bare)
    line, = (line for line in said()[1] if "push refused since" in line)
    assert line.startswith(f"{clone}: ") and token() not in line
    for part in ("history was rewritten or origin's address changed", f"are still in {clone}.",
                 "set it back", "fresh clone of the export"):
        assert part in line
    # The way on the row gives.
    if rewrite:
        fresh = clone.with_name("fresh")
        git("clone", "-q", str(bare), str(fresh), cwd=tmp_path)
        shutil.copy(clone / "notes" / "clean.md", fresh / "notes")
        passes(fresh)
    else:
        git("remote", "set-url", "origin", str(bare), cwd=clone)
        passes(clone, last=True)
    assert "notes/clean.md" in on_remote(bare)


def test_the_row_of_a_gone_clone_says_where_its_refused_notes_are(tmp_path, clock, said):
    bare, clone = export(tmp_path, text=f"token = {token()}\n")
    other, _ = export(tmp_path, name="other")
    helper = linked(clone)
    write(helper, "clean.md")
    away(bare)
    tree = tree_of(passes(clone), helper)
    git("remote", "set-url", "origin", str(other), cwd=clone)
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    clock.at += 61
    passes(clone)
    line, = (line for line in said()[1] if "push refused since" in line)
    assert f"are still in {tree}." in line and (tree / "notes" / "clean.md").exists()


@pytest.mark.parametrize("amend", [False, True])
def test_the_gate_checks_the_agents_commits_on_the_watchers_branch(tmp_path, amend):
    bare, clone = export(tmp_path)
    write(clone, "first.md")
    info = passes(clone)
    tree = tree_of(info, clone)
    branch = branches(bare)[0]
    tip = git("rev-parse", branch, cwd=bare)
    message = f"token {token()}"
    args = ["--amend"] if amend else ["--allow-empty"]
    git("commit", "-qm", message, *args, cwd=tree)

    with pytest.raises(subprocess.CalledProcessError) as refused:
        git("push", "--force", "origin", branch, cwd=tree)
    assert b"message line 1" in refused.value.stderr
    assert git("rev-parse", branch, cwd=bare) == tip


def test_the_gate_is_replaced_or_repaired_but_stays_disabled(tmp_path, clock, monkeypatch):
    repo = modules.load("repo", interface=1).api
    _, clone = export(tmp_path)
    repo.add(clone, mode="shim")
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    watch.one_pass(cwd=str(clone))
    repo.remove(clone, NOTES_GATE)
    watch.one_pass(cwd=str(clone))
    assert not repo.status(clone)[0]["pieces"]

    clock.at += 61
    watch.one_pass(cwd=str(clone))
    shim = clone / ".git" / "hooks" / "pre-push"
    assert shim.exists()
    shim.unlink()
    clock.at += 61
    watch.one_pass(cwd=str(clone))
    assert shim.exists()

    repo.disable(clone, NOTES_GATE)
    clock.at += 61
    watch.one_pass(cwd=str(clone))
    assert not repo.status(clone)[0]["pieces"][0]["enabled"]
    found = doctor.notes_watcher_row()
    assert found.state == "warn" and f"{clone}: the notes push gate is disabled" in found.detail
    assert_running_warning_remedy(found)


@pytest.mark.parametrize("call", ["status", "indexed_at"])
def test_a_clone_whose_git_hangs_in_the_hook_registration_stops_no_other(
        tmp_path, clock, monkeypatch, said, call):
    made = [export(tmp_path, name) for name in ("api", "web")]
    clones = [clone for _, clone in made]
    passes(clones[0])
    repo = modules.load("repo", interface=1).api
    real, hung = getattr(repo, call), []

    def hang(path):
        if str(clones[0]) in str(path):
            hung.append(path)
            raise subprocess.TimeoutExpired(["git", "config"], 30.0)
        return real(path)

    monkeypatch.setattr(repo, call, hang)
    if call == "indexed_at":
        remove_clone(clones[0])
    left = made[1:] if call == "indexed_at" else made
    for _, clone in left:
        write(clone, "one.md")
    clock.at += 61
    passes(clones[1])
    assert hung
    for bare, _ in left:
        assert "notes/one.md" in on_remote(bare)
    if call == "status":
        assert any(line.startswith(f"{clones[0]}: the notes push gate couldn't be registered or "
                                   "checked (Git took longer than 30 s)") for line in said()[1])


def test_the_watcher_saves_on_older_repo_and_warns(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    load = modules.load

    def older(name, *, interface=None):
        if name == "repo" and interface == 6:
            return types.SimpleNamespace(ok=False)
        return load(name, interface=interface)

    monkeypatch.setattr(modules, "load", older)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    write(clone, "two.md")
    watch.one_pass(cwd=str(clone))
    assert "notes/two.md" in on_remote(bare)
    assert any(str(clone) in line.text and "moxi-repo is too old" in line.text
               for line in watch.report() if line.warns)


def test_the_index_of_a_gone_clone_is_removed(tmp_path):
    repo = modules.load("repo", interface=1).api
    _, clone = export(tmp_path)
    watch.one_pass(cwd=str(clone))
    assert repo.indexed_at(clone)
    shutil.rmtree(clone, onexc=_make_writable)
    watch.one_pass(cwd=str(tmp_path))
    assert not repo.indexed_at(clone)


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
    assert row(watch.one_pass(cwd=str(clone)), clone)["held"] == []
    assert git("show", f"{branches(bare)[0]}:notes/a.md", cwd=bare).endswith("more")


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
    info = row(watch.one_pass(cwd=str(clone), last=True), clone)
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
        return row(watch.one_pass(cwd=str(clone)), clone).get("reason")

    said = reason()
    assert "origin doesn't say which of its branches is the default" in said
    assert any(line.endswith(f": {said}") for line in watch.doctor_lines())
    assert "id" not in row(watch.read_state(), clone)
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
    info = row(watch.one_pass(cwd=str(clone)), clone)
    assert "origin's default branch is main, which this clone doesn't hold" in info["reason"]
    assert branches(bare) == []


def test_not_pushed_counts_only_what_the_export_lacks(tmp_path, clock):
    bare, clone = export(tmp_path)
    away(bare)
    counts = []
    for name in ("one.md", "two.md"):
        write(clone, name)
        info = row(watch.one_pass(cwd=str(clone)), clone)
        counts.append(len(info["waiting"]))
    assert counts == [1, 2]


def test_a_clone_that_fetches_one_branch_counts_its_pushes(tmp_path, clock):
    bare, clone = export(tmp_path)
    git("config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main",
        cwd=clone)
    for name in ("one.md", "two.md"):
        write(clone, name)
        info = row(watch.one_pass(cwd=str(clone)), clone)
        assert f"notes/{name}" in on_remote(bare)
        assert info["waiting"] == {}
    away(bare)
    write(clone, "three.md")
    info = row(watch.one_pass(cwd=str(clone)), clone)
    assert info["push_error"] and list(info["waiting"]) == ["notes/three.md"]
    back(bare)
    clock.at += 61
    info = row(watch.one_pass(cwd=str(clone)), clone)
    assert "push_error" not in info and info["waiting"] == {}


def test_a_count_git_cannot_give_never_reads_as_pushed(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    helper = linked(clone)
    write(helper, "one.md")
    away(bare)
    error = row(passes(clone), helper)["push_error"]
    run = watch.git.run

    def refuses(args, **how):
        if args[:2] == ["rev-list", "--count"]:
            return watch.git.Ran(128, err="fatal: not today")
        return run(args, **how)

    monkeypatch.setattr(watch.git, "run", refuses)
    # A failed push stays one, though nothing was tried.
    clock.at += 5
    info = row(passes(clone), helper)
    assert info["push_error"] == error and list(info["waiting"]) == ["notes/one.md"]
    assert "git can't say what of notes-cloud/" in info["reason"]
    assert any(line.endswith(f": {info['reason']}") for line in watch.doctor_lines())
    # It is still pushed, and a gone clone's tree stays until git can say so.
    back(bare)
    clock.at += 61
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    state = passes(clone)
    assert "notes/one.md" in on_remote(bare)
    assert (notestree.trees_dir() / info["id"]).exists()
    assert "not today" in state["retired"][info["id"]]["reason"]
    monkeypatch.setattr(watch.git, "run", run)
    assert passes(clone)["retired"] == {}


def test_once_keeps_the_id_the_loop_made(tmp_path, loop):
    bare, clone = export(tmp_path)
    first = loop(clone, {1: lambda: write(clone, "one.md")}, stop_s=30)
    write(clone, "two.md")
    assert watch.run_once()
    assert row(watch.read_state(), clone)["id"] == row(first, clone)["id"]
    assert "notes/two.md" in on_remote(bare)
    with files.lock(watch.lock_path(), timeout_s=0):
        assert watch.run_once() is False


# -- the doctor's row ---------------------------------------------------------------------

def assert_running_warning_remedy(found):
    assert found.problem == ("The notes watcher runs, but changes to notes may not be saved, "
                             "or your own pushes may go unchecked")
    assert found.fix_words == "Read each warning in the detail and mend what it names"
    assert found.fix_command is None


@pytest.fixture
def said(clock, monkeypatch):
    """What the doctor's row says while a watcher runs: `said()` is its state and lines."""
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)

    def read():
        found = doctor.notes_watcher_row()
        return found.state, [line.text for line in watch.report()]

    return read


def lists(name):
    """Have the session's catalogue list an export."""
    path = marker.catalogue_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"made": "2026-01-01T00:00:00Z",
                                "catalogue": [{"name": name}]}))


def test_the_row_is_ok_while_notes_come_home(tmp_path, clock, said):
    bare, clone = export(tmp_path)
    lists("api")
    write(clone, "one.md")
    passes(clone)
    state, lines = said()
    assert state == "ok" and len(lines) == 2
    assert "watching 1 clones, 0 paths not pushed" in lines[0]
    # A note on its way shows in the count alone.
    write(clone, "two.md")
    passes(clone, settle=True)
    state, lines = said()
    assert state == "ok" and len(lines) == 2 and "1 paths not pushed" in lines[0]


def test_the_row_warns_while_no_watcher_runs(tmp_path, monkeypatch):
    _, clone = export(tmp_path)
    passes(clone)
    found = doctor.notes_watcher_row()
    assert found.state == "warn" and "notes watcher: off (not running)" in found.detail
    assert found.problem == ("The notes watcher is not running, so notes written here stay "
                             "in this session")
    assert found.fix_words == "Start the notes watcher"
    assert found.fix_command == pasted_line(["moxi", "cloud", "watch"])
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    assert doctor.notes_watcher_row().state == "ok"
    available = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: name != "secrets" and available(name))
    passes(clone)
    found = doctor.notes_watcher_row()
    assert found.state == "warn" and "off (secrets is not installed" in found.detail
    assert "pushes from watched clones can't be checked" in found.detail
    assert found.problem == ("The notes watcher is off, so notes written here stay in this "
                             "session")
    assert found.fix_words == ("Install the module the detail names, then start the notes "
                               "watcher again with moxi cloud watch")
    assert found.fix_command is None


@pytest.mark.parametrize("written", [True, False])
def test_the_row_warns_of_a_last_pass_a_minute_ago(tmp_path, clock, said, monkeypatch,
                                                   written):
    _, clone = export(tmp_path)
    passes(clone)
    if not written:
        def full(path, *args, **kwargs):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(files, "atomic_write", full)
    clock.at += 59
    assert said()[0] == "ok"
    if not written:
        passes(clone)
    clock.at += 1
    state, lines = said()
    assert state == "warn" and any("the last pass ended" in line for line in lines)
    assert_running_warning_remedy(doctor.notes_watcher_row())
    if written:
        passes(clone)
        assert said()[0] == "ok"


def test_the_row_warns_when_no_pass_ends_after_a_start(tmp_path, clock, said):
    _, clone = export(tmp_path)
    watch._write_state(None, {"since": watch._now_stamp(), "passed_at": clock.at - 5})
    clock.at += 59
    assert said()[0] == "ok" and "no pass has ended since it started" in said()[1]
    clock.at += 1
    assert said()[0] == "warn"
    passes(clone)
    assert said()[0] == "ok"


def test_the_row_warns_of_a_pass_that_failed(tmp_path, clock, loop, said, monkeypatch):
    _, clone = export(tmp_path)
    passes(clone)

    def fails(*args, **how):
        raise RuntimeError("no luck")

    with monkeypatch.context() as patch:
        patch.setattr(watch, "one_pass", fails)
        loop(clone, {}, stop_s=1)
        state, lines = said()
    assert state == "warn" and "the last pass failed: RuntimeError: no luck" in lines
    loop(clone, {}, stop_s=1)
    assert said()[0] == "ok"


def test_the_row_warns_of_a_note_that_waits_two_minutes(tmp_path, clock, said, monkeypatch):
    _, clone = export(tmp_path)
    write(clone, "one.md")
    monkeypatch.setattr(watch, "_save", lambda *args, **how: None)
    passes(clone)
    for wait_s, state in ((119, "ok"), (1, "warn")):
        clock.at += wait_s
        passes(clone)
        assert said()[0] == state
    assert said()[1][1].startswith(f"{clone}: not saved for more than two minutes, since ")
    assert said()[1][1].endswith(": notes/one.md")


def test_the_row_warns_of_a_note_written_at_every_look(tmp_path, clock, said, monkeypatch):
    _, clone = export(tmp_path)
    write(clone, "one.md")
    with monkeypatch.context() as patch:
        patch.setattr(notesedits, "_same_file", lambda path, before: False)
        passes(clone)
        for wait_s, state in ((119, "ok"), (1, "warn")):
            clock.at += wait_s
            passes(clone)
            assert said()[0] == state
    assert said()[1][1].startswith(f"{clone}: not saved for more than two minutes, since ")
    passes(clone)
    assert said()[0] == "ok"


def test_the_row_warns_of_a_clone_not_read_for_two_minutes(tmp_path, clock, said):
    _, clone = export(tmp_path)
    passes(clone)
    lock = clone / ".git" / "index.lock"
    for wait_s, state in ((119, "ok"), (1, "warn")):
        lock.touch()
        clock.at += wait_s
        passes(clone, settle=True)
        assert said()[0] == state
    line = said()[1][1]
    assert line.startswith(f"{clone}: not read since ")
    assert line.endswith(": a git command is running")
    lock.unlink()
    passes(clone)
    assert said()[0] == "ok"


def refused_push(tmp_path, bare, clone):
    away(bare)
    write(clone, "one.md")
    passes(clone)
    return f"{clone}: push refused since "


def held_file(tmp_path, bare, clone):
    write(clone, "held.md", f"token = {token()}\n")
    passes(clone)
    return f"{clone}: notes/held.md is held, not saved (dropped: credentials/github-pat)"


def nested_repository(tmp_path, bare, clone):
    git("init", "-q", str(clone / "notes" / "inner"), cwd=clone)
    git("commit", "-q", "--allow-empty", "-m", "inner", cwd=clone / "notes" / "inner")
    passes(clone)
    return f"{clone}: what stands there isn't saved, as only plain files are: notes/inner"


def conflict(tmp_path, bare, clone):
    git("checkout", "-q", "-b", "claude/x", cwd=clone)
    write(clone, "a.md", "mine\n")
    commit(clone)
    git("checkout", "-q", "main", cwd=clone)
    write(clone, "a.md", "main's\n")
    commit(clone)
    subprocess.run(["git", *IDENTITY, "merge", "-q", "claude/x"], cwd=clone,
                   capture_output=True)
    passes(clone)
    return f"{clone}: waiting until the conflict in it is settled: notes/a.md"


def unknown_default(tmp_path, bare, clone):
    headless(clone)
    other_branch(tmp_path, clone, bare)
    git("symbolic-ref", "HEAD", "refs/heads/gone", cwd=bare)
    passes(clone)
    return f"{clone}: nothing is saved here: origin doesn't say which"


def no_log(tmp_path, bare, clone):
    git("config", "core.logAllRefUpdates", "false", cwd=clone)
    (clone / ".git" / "logs" / "HEAD").unlink()
    passes(clone)
    return f"{clone}: git keeps no log of HEAD there"


def left_lock(tmp_path, bare, clone):
    lock = clone / ".git" / "index.lock"
    lock.touch()
    os.utime(lock, (1_700_000_000, 1_700_000_000))
    passes(clone)
    return (f"{clone}: git's index.lock was left there; until it is removed, a note you delete "
            "stays in what is saved")


def no_tree(tmp_path, bare, clone):
    notestree.trees_dir().parent.mkdir(parents=True, exist_ok=True)
    notestree.trees_dir().write_text("in the way")
    write(clone, "one.md")
    passes(clone)
    return f"{clone}: "


def gone_with_its_tree(tmp_path, bare, clone):
    away(bare)
    write(clone, "one.md")
    passes(clone)
    remove_clone(clone)
    watch.one_pass(cwd=str(tmp_path))
    return f"{clone}: the clone is gone, and with it what was not pushed: notes/one.md"


def gone_before_the_push(tmp_path, bare, clone):
    helper = linked(clone)
    away(bare)
    write(helper, "one.md")
    passes(clone)
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    passes(clone)
    return f"{helper}: the clone is gone, and not pushed yet: notes/one.md"


def another_users(tmp_path, bare, clone):
    owned = watch._owned_by_watcher
    try:
        watch._owned_by_watcher = lambda path: False
        passes(clone)
    finally:
        watch._owned_by_watcher = owned
    return f"{clone}: clone owned by another user"


@pytest.mark.parametrize("arrange", [
    refused_push, held_file, nested_repository, conflict, unknown_default, no_log, left_lock,
    no_tree, gone_with_its_tree, gone_before_the_push, another_users],
    ids=lambda arrange: arrange.__name__)
def test_the_row_warns_at_once(tmp_path, clock, said, arrange):
    bare, clone = export(tmp_path)
    expected = arrange(tmp_path, bare, clone)
    lines = watch.report()
    assert any(line.warns and line.text.startswith(expected) for line in lines), lines
    assert said()[0] == "warn" and not any("two minutes" in line.text for line in lines)
    assert_running_warning_remedy(doctor.notes_watcher_row())


def test_a_held_file_has_no_line_of_a_wait(tmp_path, clock, said):
    _, clone = export(tmp_path)
    held_file(tmp_path, None, clone)
    clock.at += 200
    passes(clone)
    state, lines = said()
    assert state == "warn" and not any("two minutes" in line for line in lines)
    assert "1 paths not pushed" in lines[0]


def test_a_second_copy_has_a_line_and_does_not_warn(tmp_path, clock, said):
    bare, clone = export(tmp_path)
    git("branch", "older", cwd=clone)
    write(clone, "a.md", "newer\n")
    commit(clone)
    passes(clone)
    git("checkout", "-q", "older", cwd=clone)
    write(clone, "a.md", "mine\n")
    passes(clone)
    state, lines = said()
    assert state == "ok" and any("notes/a.copy-2.md is a second copy of notes/a.md" in line
                                 for line in lines)


def test_a_clone_no_catalogue_lists_has_a_line_and_does_not_warn(tmp_path, clock, said):
    _, clone = export(tmp_path)
    line = ("api: pulled by its repo; it comes home only where a machine has an export row "
            "for it")
    passes(clone)
    assert said()[0] == "ok" and line in said()[1]
    lists("web")
    passes(clone)
    assert line in said()[1]
    lists("api")
    passes(clone)
    assert line not in said()[1]


# -- the watcher's own work tree ----------------------------------------------------------

def rows(state):
    return list(state["clones"].values())


def passes(clone, **how):
    return watch.one_pass(cwd=str(clone), **how)


def held_texts(bare):
    """Per session branch on the remote, its notes and their texts."""
    return {branch: {path.removeprefix("notes/"): git("show", f"{branch}:{path}", cwd=bare)
                     for path in git("ls-tree", "-r", "--name-only", branch, "notes/",
                                     cwd=bare).splitlines()}
            for branch in branches(bare)}


def remove_clone(clone):
    """Remove a clone's folder. Windows removes no read-only file, as git's objects are."""
    for path in (clone / ".git" / "objects").rglob("*"):
        path.chmod(0o755)
    shutil.rmtree(clone)


def linked(clone):
    """A linked work tree an agent makes of the clone, in a folder nothing else is in."""
    path = clone.parent.parent / "elsewhere" / "helper"
    git("worktree", "add", "-q", "--detach", str(path), "HEAD", cwd=clone)
    return path


def test_notes_come_home_from_an_agents_own_branch(tmp_path, clock):
    bare, clone = export(tmp_path)
    git("checkout", "-q", "-b", "claude/x", cwd=clone)
    write(clone, "one.md", "first\n")
    commit(clone)
    before = set(git("config", "--local", "--list", cwd=clone).splitlines())
    head = git("rev-parse", "HEAD", cwd=clone)
    passes(clone)
    assert before <= set(git("config", "--local", "--list", cwd=clone).splitlines())
    repo = modules.load("repo", interface=1).api
    status, = repo.status(clone)
    assert NOTES_GATE in status["events"]["pre-push"]["pieces"]
    config = (clone / ".git" / "config").read_bytes()
    assert remote_text(bare, "one.md") == "first"
    git("checkout", "-q", "main", cwd=clone)
    write(clone, "two.md")
    passes(clone)
    git("checkout", "-q", "claude/x", cwd=clone)
    write(clone, "one.md", "last\n")
    state = passes(clone)
    assert held_texts(bare) == {branches(bare)[0]: {
        "a.md": "hello", "one.md": "last", "two.md": "written"}}
    assert row(state, clone)["waiting"] == {}
    # After registration, saving uses the watcher's tree alone.
    assert (clone / ".git" / "config").read_bytes() == config
    assert git("rev-parse", "HEAD", cwd=clone) == head
    assert git("symbolic-ref", "--short", "HEAD", cwd=clone) == "claude/x"
    assert git("status", "--porcelain", cwd=clone).split("\n") == [
        "M notes/one.md", "?? notes/two.md"]
    # Neither the agent's branch nor its commit was pushed.
    assert git("for-each-ref", "--format=%(refname:short)", "refs/heads/", cwd=bare).split() \
        == ["main", *branches(bare)]
    assert git("cat-file", "-t", head, cwd=clone) == "commit"
    with pytest.raises(subprocess.CalledProcessError):
        git("cat-file", "-e", head, cwd=bare)


def test_the_tree_holds_only_what_the_session_changed(tmp_path):
    bare, clone = export(tmp_path, more=("b.md", "c.md"))
    write(clone, "b.md", "mine\n")
    (clone / "notes" / "c.md").unlink()
    git("commit", "-qam", "by hand", cwd=clone)
    tree = tree_of(passes(clone), clone)
    assert notestree.on_disk(tree) == ["notes/b.md"]
    assert git("log", "-1", "--format=", "--name-status", cwd=tree).split() == [
        "M", "notes/b.md", "D", "notes/c.md"]


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps no executable bit")
def test_an_executable_note_stays_one(tmp_path):
    bare, clone = export(tmp_path)
    (clone / "notes" / "a.md").chmod(0o755)
    commit(clone)
    git("push", "-q", "origin", "main", cwd=clone)
    git("reset", "-q", "--hard", cwd=clone)
    (clone / ".git" / "logs" / "HEAD").unlink()
    passes(clone)
    write(clone, "a.md", "mine\n")
    passes(clone)
    assert git("ls-tree", branches(bare)[0], "notes/a.md", cwd=bare).startswith("100755 ")


def test_an_index_lock_left_in_the_tree_is_removed(tmp_path):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    tree = notestree.find(tree_of(passes(clone), clone))
    lock = tree.git_dir / "index.lock"
    lock.touch()
    os.utime(lock, (1_700_000_000, 1_700_000_000))
    write(clone, "a.md", "mine\n")
    assert row(passes(clone), clone)["waiting"] == {}
    assert remote_text(bare, "a.md") == "mine"


def test_a_clone_with_a_sparse_checkout_is_saved(tmp_path):
    bare, clone = export(tmp_path)
    git("sparse-checkout", "set", "--no-cone", "/notes/a.md", f"/{marker.MARKER}", cwd=clone)
    write(clone, "a.md", "mine\n")
    (clone / "notes" / "sub").mkdir()
    write(clone, "sub/new.md")
    state = passes(clone)
    assert "reason" not in row(state, clone)
    assert on_remote(bare) == {"notes/a.md", "notes/sub/new.md"}
    assert git("config", "--get", "core.sparseCheckout", cwd=clone) == "true"


def test_a_text_is_converted_once(tmp_path):
    bare, clone = export(tmp_path)
    (clone / ".gitattributes").write_text("*.md filter=mark\n")
    commit(clone)
    git("push", "-q", "origin", "main", cwd=clone)
    remove_clone(clone)
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
    git("config", "filter.mark.clean", "sed s/^/x/", cwd=clone)
    write(clone, "one.md")
    assert row(passes(clone), clone)["waiting"] == {}
    assert remote_text(bare, "one.md") == "xwritten"


def test_deletions_come_home_and_an_empty_branch_deletes_nothing(tmp_path):
    bare, clone = export(tmp_path, more=("b.md",))
    passes(clone)
    git("checkout", "-q", "--orphan", "empty", cwd=clone)
    git("rm", "-rfq", ".", cwd=clone)
    assert branches(bare) == [] and row(passes(clone), clone)["waiting"] == {}
    git("checkout", "-q", "main", cwd=clone)
    passes(clone)
    (clone / "notes" / "b.md").unlink()
    passes(clone)
    assert on_remote(bare) == {"notes/a.md"}


def test_two_clones_of_one_export_save_one_note_on_two_branches(tmp_path):
    bare, clone = export(tmp_path)
    second = clone.parent / "again"
    git("clone", "-q", str(bare), str(second), cwd=tmp_path)
    write(clone, "a.md", "from the first\n")
    write(second, "a.md", "from the second\n")
    for _ in range(2):
        state = passes(clone)
    assert state["watching"] == 2 and len(state["clones"]) == 2
    assert sorted(texts["a.md"] for texts in held_texts(bare).values()) == [
        "from the first", "from the second"]


def test_a_linked_work_tree_has_a_branch_of_its_own(tmp_path):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    write(helper, "a.md", "helper\n")
    write(clone, "a.md", "main\n")
    state = passes(clone)
    # The watcher's own trees are linked work trees too, and aren't watched.
    state = passes(clone)
    assert state["watching"] == 2
    assert held_texts(bare)[watch.BRANCH_PREFIX + row(state, helper)["id"]]["a.md"] == "helper"
    assert held_texts(bare)[watch.BRANCH_PREFIX + row(state, clone)["id"]]["a.md"] == "main"


def test_a_work_tree_removed_slowly_deletes_nothing(tmp_path, clock):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    git("checkout", "-q", "-b", "helper", cwd=helper)
    write(helper, "one.md")
    passes(clone)
    write(helper, "two.md")
    passes(clone, settle=True)
    # The removal has taken the notes and nothing else yet.
    for note in (helper / "notes").iterdir():
        note.unlink()
    state = passes(clone, settle=True)
    tree = tree_of(state, helper)
    assert notestree.load(notestree.find(tree)) == {}
    branch_id = row(state, helper)["id"]
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    clock.at += 60
    state = passes(clone, settle=True)
    assert os.path.realpath(helper) not in state["clones"]
    assert held_texts(bare) == {watch.BRANCH_PREFIX + branch_id: {
        "a.md": "hello", "one.md": "written", "two.md": "written"}}
    # All of it is pushed, so nothing of the watcher's is left here.
    assert state["retired"] == {} and not tree.exists()
    assert git("for-each-ref", "refs/heads/notes-cloud/", cwd=clone) == ""


@pytest.mark.parametrize("gone", ["the .git file", "git's list"])
def test_a_deletion_is_not_committed_while_the_clone_is_taken_away(tmp_path, monkeypatch,
                                                                   gone):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    passes(clone)
    look = watch._look

    def and_goes(env, state, info, default_ref):
        look(env, state, info, default_ref)
        if os.path.realpath(info["path"]) == os.path.realpath(helper):
            if gone == "the .git file":
                (helper / ".git").unlink()
            else:
                monkeypatch.setattr(notesedits.Clone, "is_listed", lambda self: False)

    (helper / "notes" / "a.md").unlink()
    monkeypatch.setattr(watch, "_look", and_goes)
    state = passes(clone)
    assert "deletions" in row(state, helper) and branches(bare) == []


@pytest.mark.parametrize("seen_gone", [True, False])
@pytest.mark.parametrize("saved", [True, False])
def test_a_work_tree_made_again_keeps_both_notes(tmp_path, clock, seen_gone, saved):
    bare, clone = export(tmp_path)
    write(linked(clone), "found.md", "the first helper's\n")
    passes(clone, settle=not saved)
    git("worktree", "remove", "--force", str(tmp_path / "elsewhere" / "helper"), cwd=clone)
    if seen_gone:
        passes(clone, settle=True)
    write(linked(clone), "found.md", "the second helper's\n")
    for _ in range(2):
        passes(clone, settle=True)
        clock.at += 20
    assert sorted(texts["found.md"] for texts in held_texts(bare).values()) == [
        "the first helper's", "the second helper's"]


def test_a_clone_made_anew_between_two_looks_is_a_new_one_and_what_was_lost_is_named(
        tmp_path, clock, said):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    away(bare)
    first = row(passes(clone), clone)["id"]
    back(bare)
    shutil.move(clone, tmp_path / "gone")
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
    write(clone, "two.md")
    state = passes(clone)
    assert row(state, clone)["id"] != first and state["retired"][first]["lost"]
    assert on_remote(bare) == {"notes/a.md", "notes/two.md"}
    warns, lines = said()
    assert warns == "warn" and any("what was not pushed: notes/one.md" in line
                                   for line in lines)


def test_a_state_of_an_older_form_is_read_as_a_lost_one(tmp_path):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    state = passes(clone)
    branch_id = row(state, clone)["id"]
    row(state, clone)["memory"] = {"base": "", "left_behind": {}, "deleted": {}}
    watch._write_state(None, state)
    (clone / "notes" / "a.md").unlink()
    write(clone, "one.md", "later\n")
    state = passes(clone)
    assert row(state, clone)["id"] == branch_id
    # What the new text was made from isn't known, and the deletion has no proof.
    assert held_texts(bare) == {watch.BRANCH_PREFIX + branch_id: {
        "a.md": "hello", "one.md": "written", "one.copy-2.md": "later"}}


def test_the_row_names_what_stays_out_and_does_not_warn(tmp_path, clock, said):
    bare, clone = export(tmp_path)
    git("checkout", "-q", "--detach", cwd=clone)
    write(clone, "a.md", "mine\n")
    passes(clone)
    git("checkout", "-q", "--", "notes/a.md", cwd=clone)
    write(clone, "private.md")
    (clone / ".gitignore").write_text("notes/private.md\n")
    passes(clone)
    state, lines = said()
    assert state == "ok"
    for line in ("so what was saved before stays: notes/a.md",
                 "not saved, as git is told to ignore it there: notes/private.md"):
        assert any(line in one for one in lines)
    assert "notes/private.md" not in on_remote(bare)


def test_the_row_says_when_nothing_of_a_note_is_saved(tmp_path, clock, said):
    bare, clone = export(tmp_path, more=("b.md",))
    git("branch", "older", cwd=clone)
    write(clone, "a.md", "newer\n")
    (clone / "notes" / "b.md").unlink()
    commit(clone)
    passes(clone)
    git("checkout", "-q", "older", cwd=clone)
    passes(clone)
    state, lines = said()
    assert state == "ok"
    for line in ("so what was saved before stays: notes/a.md",
                 "nothing of the note is in what is saved: notes/b.md"):
        assert [one for one in lines if one.endswith(line)]
    assert held_texts(bare) == {branches(bare)[0]: {"a.md": "newer"}}
    git("checkout", "-q", "main", cwd=clone)
    passes(clone)
    assert not any("in what is saved" in line or "before stays" in line for line in said()[1])


def test_nothing_is_committed_when_secrets_cannot_be_loaded(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    with monkeypatch.context() as patch:
        patch.setattr(watch, "_secrets_api", lambda: None)
        assert "secrets can't be loaded" in row(passes(clone), clone)["reason"]
    assert on_remote(bare) == {"notes/a.md"}
    passes(clone)
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}


def test_a_clone_whose_log_was_cut_is_saved_as_a_new_one(tmp_path):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    first = row(passes(clone), clone)["id"]
    (clone / ".git" / "logs" / "HEAD").write_text("")
    write(clone, "two.md")
    state = passes(clone)
    assert row(state, clone)["id"] != first and len(branches(bare)) == 2
    passes(clone)
    assert not (notestree.trees_dir() / first).exists()


def test_a_gone_clones_notes_are_pushed_later_and_a_held_one_stays(tmp_path, clock):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    write(helper, "one.md")
    write(helper, "held.md", f"token = {token()}\n")
    away(bare)
    branch_id = row(passes(clone), helper)["id"]
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    state = passes(clone)
    assert set(state["retired"][branch_id]["waiting"]) == {"notes/one.md", "notes/held.md"}
    back(bare)
    clock.at += 61
    state = passes(clone)
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}
    assert set(state["retired"][branch_id]["waiting"]) == {"notes/held.md"}
    assert notestree.on_disk(notestree.trees_dir() / branch_id) == [
        "notes/held.md", "notes/one.md"]


@pytest.mark.parametrize("pushed", [True, False])
def test_a_tree_that_went_with_its_clone(tmp_path, clock, pushed):
    bare, clone = export(tmp_path)
    if not pushed:
        away(bare)
    write(clone, "one.md")
    branch_id = row(passes(clone), clone)["id"]
    remove_clone(clone)
    state = watch.one_pass(cwd=str(tmp_path))
    state = watch.one_pass(cwd=str(tmp_path))
    assert state["clones"] == {}
    if pushed:
        assert state["retired"] == {} and not (notestree.trees_dir() / branch_id).exists()
    else:
        info = state["retired"][branch_id]
        assert info["lost"] and list(info["waiting"]) == ["notes/one.md"]


def lose_state(how):
    """Damage the watcher's state file."""
    path = watch.state_path()
    if how == "missing":
        path.unlink()
    elif how == "cut short":
        path.write_text(path.read_text()[:40])
    else:
        data = json.loads(path.read_text())
        for info in data["clones"].values():
            info.pop("id" if how == "without the ids" else "memory", None)
        path.write_text(json.dumps(data))


@pytest.mark.parametrize("how", ["missing", "cut short", "without the ids",
                                 "without its memory"])
def test_a_lost_state_finds_each_tree_again(tmp_path, how):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    for path in (clone, helper):
        write(path, "one.md", f"{path.name}, first\n")
        commit(path)
    ids = {info["path"]: info["id"] for info in rows(passes(clone))}
    write(clone, "one.md", "api, second\n")
    write(helper, "one.md", "helper, second\n")
    commit(helper)
    (helper / "notes" / "a.md").unlink()
    commit(helper)
    passes(clone)
    # A note one commit deleted and home got back since.
    write(helper, "a.md", "hello again\n")
    passes(clone)
    before = {branch: git("rev-parse", branch, cwd=bare) for branch in branches(bare)}
    lose_state(how)
    state = passes(clone)
    # No text or deletion was sent a second time.
    assert {branch: git("rev-parse", branch, cwd=bare) for branch in branches(bare)} == before
    assert {info["path"]: info["id"] for info in rows(state)} == ids
    assert sorted(texts["one.md"] for texts in held_texts(bare).values()) == [
        "api, second", "helper, second"]


def test_a_lost_state_brings_no_older_text_back(tmp_path):
    bare, clone = export(tmp_path)
    git("checkout", "-q", "-b", "claude/x", cwd=clone)
    write(clone, "one.md", "first\n")
    commit(clone)
    passes(clone)
    write(clone, "one.md", "second\n")
    passes(clone)
    git("checkout", "-q", "-f", "main", cwd=clone)
    passes(clone)
    lose_state("missing")
    passes(clone)
    assert remote_text(bare, "one.md") == "second"


@pytest.mark.parametrize("saved", [True, False])
def test_a_lost_state_puts_no_older_text_over_a_newer_one(tmp_path, monkeypatch, saved):
    bare, clone = export(tmp_path)
    git("checkout", "-q", "-b", "claude/x", cwd=clone)
    write(clone, "one.md", "first\n")
    commit(clone)
    write(clone, "one.md", "second\n")

    def killed(*args, **kwargs):
        raise KeyboardInterrupt

    if saved:
        passes(clone)
    else:
        with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
            patch.setattr(watch, "_save", killed)
            passes(clone)
    git("checkout", "-q", "-f", "main", cwd=clone)
    lose_state("missing")
    passes(clone)
    assert held_texts(bare) == {branches(bare)[0]: {
        "a.md": "hello", "one.md": "second", "one.copy-2.md": "first"}}


def test_trees_removed_with_the_state_leave_a_clone_that_is_saved(tmp_path):
    """The environment script's last step removes the trees and leaves git's entries."""
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    first = row(passes(clone), clone)["id"]
    lose_state("missing")
    shutil.rmtree(notestree.trees_dir(), onexc=_make_writable)
    assert first in git("worktree", "list", cwd=clone)
    write(clone, "two.md")
    info = row(passes(clone), clone)
    assert info["id"] != first and "reason" not in info and info["waiting"] == {}
    assert held_texts(bare)[watch.BRANCH_PREFIX + info["id"]] == {
        "a.md": "hello", "one.md": "written", "two.md": "written"}


def test_a_tree_lost_before_its_commit_is_filled_again(tmp_path, clock):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    shutil.rmtree(tree_of(passes(clone, settle=True), clone), onexc=_make_writable)
    passes(clone)
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}


def test_a_lost_state_still_saves_a_gone_clones_tree(tmp_path, clock):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    write(helper, "one.md")
    passes(clone)
    (helper / "notes" / "one.md").unlink()
    write(helper, "two.md")
    passes(clone, settle=True)
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    lose_state("missing")
    state = passes(clone)
    assert on_remote(bare) == {"notes/a.md", "notes/one.md", "notes/two.md"}
    assert state["retired"] == {} and list(notestree.trees_dir().iterdir()) == []


@pytest.mark.parametrize("how", ["the folder", "by git", "its branch too", "half made",
                                 "on another branch", "its branch alone", "its git folder",
                                 "another repository"])
def test_a_lost_tree_is_made_again(tmp_path, how):
    bare, clone = export(tmp_path)
    write(clone, "one.md", "first\n")
    commit(clone)
    write(clone, "one.md", "second\n")
    state = passes(clone)
    tree, branch = tree_of(state, clone), watch.BRANCH_PREFIX + row(state, clone)["id"]
    if how == "the folder":
        shutil.rmtree(tree, onexc=_make_writable)
    elif how == "half made":
        (notestree.find(tree).git_dir / notestree.ABOUT_FILE).unlink()
        git("read-tree", "--empty", cwd=tree)
    elif how == "on another branch":
        git("checkout", "-q", "-b", "mine", cwd=tree)
    elif how == "its branch alone":
        git("update-ref", "-d", f"refs/heads/{branch}", cwd=clone)
    elif how == "its git folder":
        shutil.rmtree(notestree.find(tree).git_dir)
    elif how == "another repository":
        (tree / ".git").unlink()
        git("init", "-q", "--template=", cwd=tree)
    else:
        git("worktree", "remove", "--force", str(tree), cwd=clone)
        if how == "its branch too":
            git("branch", "-D", branch, cwd=clone)
    passes(clone)
    assert held_texts(bare) == {branch: {"a.md": "hello", "one.md": "second"}}
    write(clone, "two.md")
    assert row(passes(clone), clone)["waiting"] == {}
    assert held_texts(bare) == {branch: {"a.md": "hello", "one.md": "second",
                                         "two.md": "written"}}


def refuse_git(patch, tree, *starts, code=None, times=None):
    """Have git not run, or end with `code`, in the watcher's tree at `tree`: every call
    whose arguments begin with one of `starts`, the first `times` of them."""
    real, left = core_git.run, [times]

    def run(root, *args, **how):
        if (os.path.realpath(root or ".") == os.path.realpath(tree) and left[0] != 0
                and any(args[:len(start)] == tuple(start) for start in starts)):
            if left[0]:
                left[0] -= 1
            return core_git.Answer(
                ("git", *args), core_git.TIMED_OUT if code is None else core_git.FAILED, code,
                b"", b"" if code is None else b"fatal: not today", how["timeout_s"])
        return real(root, *args, **how)

    patch.setattr(core_git, "run", run)


@pytest.mark.parametrize("taken_away", ["stash", "reset"])
@pytest.mark.parametrize("code, times", [(None, None), (None, 1), (128, None)])
def test_a_tree_git_cannot_read_for_now_keeps_its_notes(tmp_path, clock, monkeypatch, said,
                                                        taken_away, code, times):
    bare, clone = export(tmp_path)
    write(clone, "a.md", "mine\n")
    state = passes(clone, settle=True)
    tree = tree_of(state, clone)
    git(*{"stash": ["stash", "-q"], "reset": ["reset", "-q", "--hard"]}[taken_away],
        cwd=clone)
    assert branches(bare) == []
    with monkeypatch.context() as patch:
        refuse_git(patch, tree, ["rev-parse"], code=code, times=times)
        info = row(passes(clone, settle=True), clone)
    assert "a.md" in str(notestree.on_disk(tree)) and info["id"] == tree.name
    if times is None:
        assert "git can't read the watcher's work tree" in info["reason"]
        assert said()[0] == "warn"
    for _ in range(2):
        clock.at += 20
        info = row(passes(clone, settle=True), clone)
    assert held_texts(bare) == {branches(bare)[0]: {"a.md": "mine"}}
    assert info["waiting"] == {} and said()[0] == "ok"


def test_a_tree_whose_files_cannot_be_read_for_now_is_not_lost(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "a.md", "mine\n")
    tree = tree_of(passes(clone, settle=True), clone)
    git("reset", "-q", "--hard", cwd=clone)
    read = watch.Path.read_bytes

    def refuses(path):
        if path.name == notestree.ABOUT_FILE:
            raise PermissionError(13, "not today")
        return read(path)

    with monkeypatch.context() as patch:
        patch.setattr(watch.Path, "read_bytes", refuses)
        assert "not today" in row(passes(clone), clone)["reason"]
    assert notestree.on_disk(tree) == ["notes/a.md"]
    passes(clone)
    assert remote_text(bare, "a.md") == "mine"


def test_notes_that_cannot_be_listed_are_not_deleted(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    tree = tree_of(passes(clone), clone)
    scandir = os.scandir

    def refuses(path="."):
        if os.fspath(path) == str(tree / "notes"):
            raise OSError(24, "not today")
        return scandir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", refuses)
        assert "not today" in row(passes(clone), clone)["reason"]
    assert row(passes(clone), clone)["waiting"] == {}
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}


@pytest.mark.parametrize("again", [True, False])
def test_a_gone_clones_tree_waits_while_git_cannot_read_it(tmp_path, clock, monkeypatch, said,
                                                           again):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    write(helper, "one.md", "the helper's\n")
    state = passes(clone, settle=True)
    tree = tree_of(state, helper)
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    if again:
        write(linked(clone), "one.md", "the next one's\n")
    write(clone, "two.md")
    with monkeypatch.context() as patch:
        refuse_git(patch, tree, ["rev-parse"])
        state = passes(clone)
        assert said()[0] == "warn"
    # The other clone was saved, and the tree is as it was.
    assert on_remote(bare) == {"notes/a.md", "notes/two.md"}
    info = row(state, helper)
    assert info["id"] == tree.name and "can't read the watcher's work tree" in info["reason"]
    assert state["retired"] == {} and notestree.on_disk(tree) == ["notes/one.md"]
    state = passes(clone)
    assert state["retired"] == {} and not tree.exists()
    assert sorted(texts.get("one.md", "") for texts in held_texts(bare).values()) == [
        "", "the helper's", *(["the next one's"] if again else [])]


def test_a_retired_tree_waits_while_git_cannot_read_it(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    write(helper, "one.md")
    away(bare)
    tree = tree_of(passes(clone), helper)
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    passes(clone)
    with monkeypatch.context() as patch:
        refuse_git(patch, tree, ["rev-parse"])
        info = passes(clone)["retired"][tree.name]
    assert "lost" not in info and "can't read the watcher's work tree" in info["reason"]
    back(bare)
    clock.at += 61
    assert passes(clone)["retired"] == {}
    assert "notes/one.md" in on_remote(bare)


@pytest.mark.parametrize("call", ["rev-parse", "ls-files"])
def test_a_tree_no_row_knows_waits_while_git_cannot_read_it(tmp_path, clock, monkeypatch,
                                                            said, call):
    bare, clone = export(tmp_path)
    helper = linked(clone)
    write(helper, "one.md")
    tree = tree_of(passes(clone, settle=True), helper)
    git("worktree", "remove", "--force", str(helper), cwd=clone)
    lose_state("missing")
    write(clone, "two.md")
    with monkeypatch.context() as patch:
        refuse_git(patch, tree, [call])
        state = passes(clone)
        assert said()[0] == "warn"
    assert on_remote(bare) == {"notes/a.md", "notes/two.md"}
    assert state["retired"] == {} and str(tree) not in state["clones"]
    assert "git " + call + " took longer than" in state["skipped"][str(tree)]["reason"]
    assert str(tree) not in passes(clone)["skipped"]
    assert any("one.md" in texts for texts in held_texts(bare).values())


@pytest.mark.parametrize("cut", ["the look does not count", "the pass is cut off"])
def test_a_lost_tree_is_filled_again_by_a_later_pass(tmp_path, clock, monkeypatch, cut):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    away(bare)
    tree = tree_of(passes(clone), clone)
    write(clone, "two.md")
    passes(clone, settle=True)
    shutil.rmtree(tree, onexc=_make_writable)
    back(bare)
    if cut == "the look does not count":
        lock = clone / ".git" / "index.lock"
        lock.touch()
        os.utime(lock, (clock.at, clock.at))
        assert "a git command is running" in row(passes(clone, settle=True),
                                                 clone)["look_why"]
        lock.unlink()
    else:
        def killed(*args, **kwargs):
            raise KeyboardInterrupt

        with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
            patch.setattr(notesedits, "read_look", killed)
            passes(clone)
    clock.at += 61
    assert row(passes(clone), clone)["waiting"] == {}
    assert on_remote(bare) == {"notes/a.md", "notes/one.md", "notes/two.md"}


def one_branch_only(clone):
    """Have the clone fetch main alone, so that it tracks no branch it pushes."""
    git("config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main",
        cwd=clone)


def test_a_lost_tree_waits_while_git_cannot_say_what_was_pushed(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    one_branch_only(clone)
    write(clone, "one.md")
    info = row(passes(clone), clone)
    branch = watch.BRANCH_PREFIX + info["id"]
    git("worktree", "remove", "--force", str(tree_of(watch.read_state(), clone)), cwd=clone)
    git("branch", "-D", branch, cwd=clone)
    write(clone, "two.md")
    with monkeypatch.context() as patch:
        refuse_git(patch, clone, ["rev-parse", "-q", "--verify",
                                  info["pushed_tip"] + "^{commit}"])
        info = row(passes(clone, settle=True), clone)
    assert f"git can't say what of {branch} is pushed" in info["look_why"]
    assert row(passes(clone), clone)["waiting"] == {}
    assert on_remote(bare) == {"notes/a.md", "notes/one.md", "notes/two.md"}


def test_what_waits_stays_while_git_cannot_say_what_was_pushed(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    state = passes(clone)
    branch = watch.BRANCH_PREFIX + row(state, clone)["id"]
    with monkeypatch.context() as patch:
        refuse_git(patch, tree_of(state, clone), ["rev-parse", "-q", "--verify",
                                                  f"refs/remotes/origin/{branch}^{{commit}}"])
        info = row(passes(clone), clone)
        assert info["waiting"] == {} and "is pushed (git rev-parse took longer" in info["reason"]
        # What waits is still pushed.
        away(bare)
        write(clone, "two.md")
        passes(clone)
        back(bare)
        clock.at += 61
        passes(clone)
        assert "notes/two.md" in on_remote(bare)
    info = row(passes(clone), clone)
    assert "reason" not in info and info["waiting"] == {}


def test_a_push_is_remembered_though_the_tip_cannot_be_read(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    one_branch_only(clone)
    tip = watch._tip
    monkeypatch.setattr(watch, "_tip", lambda work_dir, ref: (
        None if ref.startswith("refs/heads/") else tip(work_dir, ref)))
    write(clone, "one.md")
    info = row(passes(clone), clone)
    first = git("rev-parse", branches(bare)[0], cwd=bare)
    assert info["pushed_tip"] == first and info["waiting"] == {}
    # A push with no commit of its own leaves the last one known.
    away(bare)
    write(clone, "two.md")
    passes(clone)
    back(bare)
    clock.at += 61
    info = row(passes(clone), clone)
    assert info["pushed_tip"] == first and list(info["waiting"]) == ["notes/two.md"]


def test_a_change_goes_on_settling_while_git_is_silent(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    passes(clone, settle=True)
    assert branches(bare) == []
    refuse_git(monkeypatch, clone, ["status"])
    clock.at += watch.SETTLE_S
    assert "took longer than" in row(passes(clone, settle=True), clone)["look_why"]
    assert on_remote(bare) == {"notes/a.md", "notes/one.md"}


@pytest.mark.parametrize("asked", ["merge-base", "rev-parse"])
@pytest.mark.parametrize("code", [None, 128])
def test_a_branch_starts_nowhere_while_git_cannot_say_where(tmp_path, clock, monkeypatch, said,
                                                            asked, code):
    bare, clone = export(tmp_path)
    stood = git("rev-parse", "HEAD", cwd=clone)
    write(clone, "a.md", "mine\n")
    commit(clone)
    git("push", "-q", "origin", "HEAD:main", cwd=clone)
    refused = {"merge-base": ["merge-base", stood],
               "rev-parse": ["rev-parse", "-q", "--verify", stood + "^{commit}"]}[asked]
    with monkeypatch.context() as patch:
        refuse_git(patch, clone, refused, code=code)
        info = row(passes(clone), clone)
        assert "id" not in info and "memory" not in info
        assert not notestree.trees_dir().exists() and branches(bare) == []
        clock.at += watch.WAIT_WARN_S
        passes(clone)
        state, lines = said()
        why = f"git {asked} took longer than 15 s" if code is None else "fatal: not today"
        assert state == "warn" and any("not read since" in line and why in line for line in lines)
    info = row(passes(clone), clone)
    assert notestree.find(tree_of(watch.read_state(), clone)).base == stood
    assert "look_why" not in info and remote_text(bare, "a.md") == "mine"


def test_a_clone_with_no_commit_in_common_starts_at_the_default_branch(tmp_path):
    bare, clone = export(tmp_path)
    main = git("rev-parse", "origin/main", cwd=clone)
    git("checkout", "-q", "--orphan", "other", cwd=clone)
    git("commit", "-qm", "unrelated", cwd=clone)
    (clone / ".git" / "logs" / "HEAD").unlink()
    write(clone, "one.md")
    state = passes(clone)
    assert notestree.find(tree_of(state, clone)).base == main
    assert "notes/one.md" in on_remote(bare)


def test_a_recorded_default_branch_is_read_once(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    monkeypatch.setattr(watch, "_default_ref", lambda clone: None)
    assert row(passes(clone), clone)["waiting"] == {}
    assert "notes/one.md" in on_remote(bare)


def test_a_note_whose_text_git_cannot_give_is_held(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    run = core_git.run

    def refuses(root, *args, **how):
        if args[:3] == ("--no-replace-objects", "cat-file", "-p"):
            return core_git.Answer(("git", *args), core_git.FAILED, -9, b"", b"",
                                   how["timeout_s"])
        return run(root, *args, **how)

    monkeypatch.setattr(core_git, "run", refuses)
    info = row(passes(clone), clone)
    assert [held["rule"] for held in info["held"]] == ["dropped: credentials/unscanned"]
    assert "notes/one.md" not in on_remote(bare)


def test_a_tree_git_cannot_finish_is_made_again(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    git("sparse-checkout", "set", "--no-cone", "/notes/a.md", f"/{marker.MARKER}", cwd=clone)
    (clone / "notes" / "sub").mkdir()
    write(clone, "sub/new.md")
    run = watch.git.run

    def refuses(args, **how):
        if args[-1] == "extensions.worktreeConfig":
            return watch.git.Ran(None, why="git took too long")
        return run(args, **how)

    with monkeypatch.context() as patch:
        patch.setattr(watch.git, "run", refuses)
        assert "can't be made (git took" in row(passes(clone), clone)["reason"]
    passes(clone)
    assert on_remote(bare) == {"notes/a.md", "notes/sub/new.md"}


@pytest.mark.parametrize("cut", ["the tree is made", "its files are written",
                                 "the tree is written", "the commit"])
@pytest.mark.parametrize("known", [True, False])
def test_a_pass_cut_off_is_taken_again(tmp_path, monkeypatch, cut, known):
    bare, clone = export(tmp_path, more=("b.md", "c.md"))
    if known:
        write(clone, "one.md", "first\n")
        passes(clone)
    write(clone, "one.md", "second\n")
    (clone / "notes" / "c.md").unlink()
    commit(clone)
    write(clone, "one.md", "third\n")
    write(clone, "b.md", "mine\n")

    def killed(*args, **kwargs):
        raise KeyboardInterrupt

    def after(module, name):
        real = getattr(module, name)

        def run(*args, **kwargs):
            real(*args, **kwargs)
            raise KeyboardInterrupt
        return run

    with monkeypatch.context() as patch:
        if cut == "the tree is made":
            patch.setattr(notestree, "write", killed)
        elif cut == "its files are written":
            patch.setattr(notestree, "_write_files", after(notestree, "_write_files"))
        elif cut == "the tree is written":
            patch.setattr(notestree, "write", after(notestree, "write"))
        else:
            patch.setattr("moxi_repo.committer._run", killed)
        with pytest.raises(KeyboardInterrupt):
            passes(clone)
    state = passes(clone)
    assert held_texts(bare) == {watch.BRANCH_PREFIX + row(state, clone)["id"]: {
        "a.md": "hello", "b.md": "mine", "one.md": "third"}}


def test_a_write_cut_off_loses_no_note_when_the_edit_is_taken_back(tmp_path, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "a.md", "mine\n")

    def killed(*args, **kwargs):
        raise KeyboardInterrupt

    git_run = notestree._git

    def killed_at_the_marks(path, *args, **kwargs):
        if "--no-skip-worktree" in args:
            raise KeyboardInterrupt
        return git_run(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(notestree, "_git", killed_at_the_marks)
        with pytest.raises(KeyboardInterrupt):
            passes(clone)
    write(clone, "a.md", "hello\n")
    write(clone, "b.md")
    passes(clone)
    assert held_texts(bare) == {branches(bare)[0]: {"a.md": "hello", "b.md": "written"}}


def test_a_commit_git_makes_on_the_branch_by_a_hook_is_not_pushed(tmp_path, clock):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    away(bare)
    tree = tree_of(passes(clone), clone)
    back(bare)
    git("commit", "-q", "--allow-empty", "-m", "by hand", cwd=tree)
    clock.at += 61
    for how in ({}, {"last": True}):
        info = row(passes(clone, **how), clone)
        assert "holds a commit the watcher didn't make" in info["reason"]
        assert branches(bare) == [] and list(info["waiting"]) == ["notes/one.md"]


def test_a_second_copy_can_reuse_a_credential_already_in_another_note(tmp_path, clock):
    allowed = f"token = {token()}\n"
    bare, clone = export(tmp_path, text=allowed)
    git("branch", "older", cwd=clone)
    write(clone, "a.md", allowed + "newer\n")
    commit(clone)
    git("push", "-q", "origin", "main", cwd=clone)
    git("checkout", "-q", "older", cwd=clone)
    passes(clone)
    write(clone, "a.md", allowed + "mine\n")
    write(clone, "other.copy-2.md", allowed)
    info = row(passes(clone), clone)
    assert remote_text(bare, "a.copy-2.md").endswith("mine")
    assert remote_text(bare, "other.copy-2.md") == allowed.strip()
    assert info["held"] == []


def test_a_held_file_is_scanned_again_once_a_minute_or_when_it_changes(tmp_path, clock,
                                                                       monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "held.md", f"token = {token()}\n")
    scans = []
    prepare = watch.prepare
    monkeypatch.setattr(watch, "prepare", lambda ctx: scans.append(1) or prepare(ctx))
    counts = []
    for wait_s in (0, 5, 5, 60):
        clock.at += wait_s
        info = row(passes(clone), clone)
        counts.append(len(scans))
    assert counts == [1, 1, 1, 2] and len(info["held"]) == 1
    write(clone, "held.md", "clean\n")
    info = row(passes(clone), clone)
    assert info["held"] == [] and info["waiting"] == {}


def test_a_commit_goes_at_once_and_a_file_when_it_held_still(tmp_path, clock):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    commit(clone)
    passes(clone, settle=True)
    assert "notes/one.md" in on_remote(bare)
    write(clone, "two.md")
    passes(clone, settle=True)
    clock.at += 10
    write(clone, "two.md", "again\n")
    passes(clone, settle=True)
    clock.at += 10
    passes(clone, settle=True)
    assert "notes/two.md" not in on_remote(bare)
    clock.at += 5
    passes(clone, settle=True)
    assert remote_text(bare, "two.md") == "again"


def test_a_note_edited_on_and_on_waits_from_its_last_push(tmp_path, clock):
    bare, clone = export(tmp_path)
    since = []
    for number in range(20):
        write(clone, "one.md", f"{number}\n")
        waiting = row(passes(clone, settle=True), clone)["waiting"]
        since.append(clock.elapsed() - (waiting["notes/one.md"]["since"] - clock.start)
                     if waiting else 0)
        clock.at += 10
    assert max(since) <= 60 and since[-1] < 60


def test_the_last_pass_waits_for_a_look_that_counts(tmp_path, clock, monkeypatch):
    bare, clone = export(tmp_path)
    write(clone, "one.md")
    lock = clone / ".git" / "index.lock"
    lock.touch()
    clock.plan(1, lock.unlink)
    info = row(passes(clone, settle=True), clone)
    assert info["look_why"] == "a git command is running" and branches(bare) == []
    info = row(passes(clone, last=True), clone)
    assert "look_why" not in info and "notes/one.md" in on_remote(bare)


def machine(tmp_path, monkeypatch):
    """A notes repo with an export of one folder of it: that folder, the export's remote and
    what lands there."""
    pytest.importorskip("moxi_notes")
    notes_export, exports, land = (importlib.import_module(f"moxi_notes.{name}")
                                   for name in ("export", "exports", "land"))
    available = modules.available
    monkeypatch.setattr(modules, "available",
                        lambda name: name != "projects" and available(name))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    for number, (key, value) in enumerate((("user.name", "Test"),
                                           ("user.email", "test@example.invalid"))):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{number}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{number}", value)
    # The machine: a notes repo, and an export of one folder of it.
    root = paths.home() / "notes"
    notes_dir = root / "work" / "api"
    notes_dir.mkdir(parents=True)
    for name in ("plan.md", "log.md", "kept.md"):
        (notes_dir / name).write_text(f"the {name}\n")
    git("init", "-q", "-b", "main", str(root), cwd=tmp_path)
    commit(root, "notes")
    bare, machine = tmp_path / "origin.git", tmp_path / "machine"
    git("init", "-q", "--bare", "-b", "main", str(bare), cwd=tmp_path)
    git("clone", "-q", str(bare), str(machine), cwd=tmp_path)
    subprocess.run([sys.executable, "-m", "moxi", "config", "set", "notes", "exports.api",
                    f'{{ folder = "work/api", clone = {json.dumps(str(machine))} }}'],
                   check=True, capture_output=True)
    ran = notes_export.run(exports.find("api"))
    assert ran.state == "done", ran.reason
    return notes_dir, bare, lambda: land.land(exports.find("api"))


def test_the_watchers_branch_lands_in_the_machines_notes(tmp_path, monkeypatch):
    notes_dir, bare, lands = machine(tmp_path, monkeypatch)

    # The session: two clones, one on a branch of its own that it leaves.
    clone = tmp_path / "work" / "api"
    clone.parent.mkdir()
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)
    git("checkout", "-q", "-b", "claude/x", cwd=clone)
    write(clone, "plan.md", "planned in the session\n")
    write(clone, "idea.md", "an idea\n")
    (clone / "notes" / "log.md").unlink()
    commit(clone)
    passes(clone)
    git("checkout", "-q", "main", cwd=clone)
    helper = linked(clone)
    write(helper, "idea.md", "a helper's idea\n")
    passes(clone)
    assert len(branches(bare)) == 2

    landing = lands()
    assert landing.state == "done", landing.lines
    found = {path.name: path.read_text() for path in notes_dir.iterdir()}
    ideas = {name: found.pop(name) for name in list(found) if name.startswith("idea")}
    assert found == {"plan.md": "planned in the session\n", "kept.md": "the kept.md\n"}
    assert len(ideas) == 2 and "idea.md" in ideas
    assert set(ideas.values()) == {"an idea\n", "a helper's idea\n"}


def test_a_note_deleted_in_an_aborted_rebase_is_not_deleted_by_the_landing(tmp_path, monkeypatch):
    notes_dir, bare, lands = machine(tmp_path, monkeypatch)
    clone, other = tmp_path / "work" / "api", tmp_path / "other"
    clone.parent.mkdir()
    for path in (clone, other):
        git("clone", "-q", str(bare), str(path), cwd=tmp_path)
    write(clone, "plan.md", "the session's plan\n")
    commit(clone)
    passes(clone)
    write(other, "plan.md", "another plan\n")
    commit(other)
    git("push", "-q", "origin", "main", cwd=other)

    def clashes(*pull):
        with pytest.raises(subprocess.CalledProcessError):
            git("pull", "-q", *pull, "origin", "main", cwd=clone)

    clashes("--rebase")
    passes(clone)
    git("rm", "-q", "notes/log.md", cwd=clone)
    passes(clone)
    assert "notes/log.md" not in on_remote(bare)
    git("rebase", "--abort", cwd=clone)
    clashes("--no-rebase")
    passes(clone)
    assert "notes/log.md" in on_remote(bare)
    write(clone, "plan.md", "both plans\n")
    commit(clone, "settled")
    passes(clone)

    landing = lands()
    assert landing.state == "done", landing.lines
    assert {path.name: path.read_text() for path in notes_dir.iterdir()} == {
        "plan.md": "both plans\n", "log.md": "the log.md\n", "kept.md": "the kept.md\n"}


@pytest.mark.parametrize("who", ["the session", "origin"])
def test_a_note_renamed_in_a_clash_left_open_still_lands(tmp_path, monkeypatch, who):
    """The session ends for good while a clash waits in the note's new name."""
    notes_dir, bare, lands = machine(tmp_path, monkeypatch)
    log = "".join(f"line {number}\n" for number in range(9)) + "{}\n"
    clone, other = tmp_path / "work" / "api", tmp_path / "other"
    clone.parent.mkdir()
    git("clone", "-q", str(bare), str(other), cwd=tmp_path)
    write(other, "log.md", log.format("first"))
    commit(other)
    git("push", "-q", "origin", "main", cwd=other)
    git("clone", "-q", str(bare), str(clone), cwd=tmp_path)

    def renames(path, text):
        git("mv", "notes/log.md", "notes/diary.md", cwd=path)
        write(path, "diary.md", log.format(text))
        commit(path, "renamed")

    def clashes(*command):
        with pytest.raises(subprocess.CalledProcessError):
            git("-c", "core.editor=true", *command, cwd=clone)
        return rows(passes(clone))[0]

    write(clone, "log.md", log.format("mine"))
    commit(clone)
    passes(clone)
    if who == "origin":
        renames(other, "theirs")
    else:
        renames(clone, "my diary")
        passes(clone)
        write(other, "log.md", log.format("theirs"))
        commit(other)
    git("push", "-q", "origin", "main", cwd=other)
    row = clashes("pull", "-q", "--rebase", "origin", "main")
    if who == "the session":        # the first clash settled by hand, git's next step renames it
        write(clone, "log.md", log.format("both"))
        commit(clone, "settled")
        passes(clone)
        row = clashes("rebase", "--continue")
    assert row["unmerged"] == ["notes/diary.md"]
    monkeypatch.setattr(watch, "watcher_running", lambda env=None: True)
    assert watch.Said(f"{clone}: waiting until the conflict in it is settled: notes/diary.md",
                      warns=True) in watch.report()

    landing = lands()
    assert landing.state == "done", landing.lines
    texts = [path.read_text() for path in notes_dir.iterdir()]
    assert log.format("mine" if who == "origin" else "my diary") in texts
