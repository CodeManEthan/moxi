"""The memory_snapshot row on snapshots memory really cuts in the test's own home: a
launch on one (a seat) and a recall child that sees only the frozen past; the preview
and a check making nothing while each launch makes one run; the seat's working folder
from a linked worktree, a folder below the repo's top and inside a seat; each refusal
with its fix; the run's lock while the session runs, on each target, through its hand-off
to the holder, and a run removed in that hand-off; a relaunch, a replay and a fork child;
and the guard's warning line. Every harness is a stand-in."""

from __future__ import annotations

import dataclasses
import hashlib
import importlib
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config, files, modules, proc
from moxi.paths import Layout
from moxi_dev.testing import console_script, short_root, wait_for

import launcher_fake_slots as fake_slots
import launcher_fake_turns as fake_turns
import launcher_starts as starts
from moxi_launcher import (api, cli, compose, first, firing, memory_seat, presets, relaunch,
                           scratch, slots, store, targets)
from moxi_launcher.api import LaunchRequest

WINDOWS = sys.platform == "win32"
if shutil.which("git") is None:
    pytest.skip("a seat works in a clone of a git repo, and git is not installed",
                allow_module_level=True)
if memory_seat.memory_api() is None:
    pytest.skip("the installed memory publishes no memory snapshot seat",
                allow_module_level=True)

#: memory's own parts, which cut the snapshots, and sessions' transcript writers.
index, ingest, links, old_sessions, snapshot = (
    importlib.import_module(f"moxi_memory.{part}")
    for part in ("index", "ingest", "links", "old_sessions", "snapshot"))
sessions = importlib.import_module("moxi_sessions.api")

TESTS = Path(__file__).resolve().parent
T = sessions.testing
#: When the made-up transcripts start, a day before the test runs.
START = float(int(time.time()) - 86_400)
#: The moment the snapshot is cut at.
AT = START + 100
#: The session read before the moment, and the one written after it, on the same word.
SESSION = "0190b000-0000-7000-8000-00000000c001"
LATER = "0190b000-0000-7000-8000-00000000c002"
PARENT_SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
#: A word before the moment, which the seat finds, and one only after it.
BEFORE, AFTER = "quillabrent", "snorvelith"
SEAT_NAMES = ("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "MOXI_MEMORY_CACHE_HOME",
              "MOXI_MEMORY_CONFIG_HOME", "MOXI_MEMORY_DATA_HOME", "MOXI_MEMORY_RUNTIME_DIR",
              "MOXI_MEMORY_SNAPSHOT", "MOXI_MEMORY_STATE_HOME", "MOXI_NOTES_CONFIG_HOME",
              "MOXI_SESSIONS_CONFIG_HOME")
#: A harness that records what it was started with and runs until its stop file is there.
WAITING = """\
import json, os, sys, time
top = os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[0])))
record = {"argv": sys.argv, "cwd": os.getcwd(), "env": dict(os.environ), "pid": os.getpid()}
path = os.path.join(top, "seen", "%d.json" % os.getpid())
with open(path + ".part", "w") as fh:
    json.dump(record, fh)
os.replace(path + ".part", path)
while not os.path.exists(os.path.join(top, "stop")):
    time.sleep(0.05)
"""


def _git(repo, *args, when=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": "Seat Test", "GIT_AUTHOR_EMAIL": "seat@example.com",
           "GIT_COMMITTER_NAME": "Seat Test", "GIT_COMMITTER_EMAIL": "seat@example.com"}
    if when is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
    done = subprocess.run(["git", "-C", os.fspath(repo), *args], env=env,
                          capture_output=True, text=True)
    assert done.returncode == 0, f"git {args[0]} failed: {done.stderr}"
    return done.stdout


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "readme.md").write_text("readme\n")
    (path / "src").mkdir()
    (path / "src" / "a.py").write_text("a = 1\n")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "first", when=int(START))
    return path


def same(one, other) -> bool:
    """Whether two folders, as a process and a launch name them, are one place."""
    return os.path.normcase(os.path.realpath(one)) == os.path.normcase(os.path.realpath(other))


def _ingest() -> None:
    old_sessions.settle(from_setup=True)
    config = {"harnesses": ["claude"], "index.include_subagents": True,
              "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}
    ingest.run("walk", None, None, config=config, launcher=links.Link(links.NONE),
               then=lambda args: None)


def _notes_root() -> Path:
    root = links.load(links.NOTES, snapshot.NOTES_INTERFACE).api.root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def tree(top: Path) -> dict[str, str]:
    """Every file under `top` with the SHA-256 of its bytes."""
    out = {}
    for here, _dirs, names in os.walk(top):
        for name in names:
            path = os.path.join(here, name)
            if os.path.islink(path):
                continue
            with open(path, "rb") as fh:
                out[os.path.relpath(path, top)] = hashlib.sha256(fh.read()).hexdigest()
    return out


@pytest.fixture(autouse=True)
def top_dir(tmp_path, monkeypatch):
    """The folder a test's repo and homes lie in: its own `tmp_path`, and on Windows its
    short directory, memory's home among them. Under `tmp_path` a file in a run's clone,
    and a session's copy, whose folder is named for the clone's whole path, pass 260
    characters, which git and sessions' `find` don't read there while long paths are off
    (sessions' tests place a longer copy)."""
    if not WINDOWS:
        return tmp_path
    top = Path(os.path.realpath(short_root()))
    monkeypatch.setenv("MOXI_MEMORY_HOME", str(top / "m"))
    return top


@pytest.fixture(autouse=True)
def live_index(top_dir):
    """A live index whose first full read is done: what a cut asks before it copies."""
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        conn.close()


@pytest.fixture
def snap(top_dir):
    """A memory snapshot `p5` memory cut of a live index holding one session read before
    the moment, a notes root with one note, and a repo with one commit; then, in the live
    places, a later session and a later note on the same word."""
    repo = _repo(top_dir / "proj")
    root = _notes_root()
    notes = root / "proj"
    notes.mkdir()
    (notes / "early.md").write_text(f"{BEFORE} noted before the moment\n")
    # The notes root is a work tree, so the cut takes its last commit before the moment.
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "early", when=int(START))
    t = T.ClaudeTranscript(sessions.root("claude"), session_id=SESSION, start=START,
                           cwd=str(repo))
    t.user(f"{BEFORE} is the word before the moment")
    t.clock = AT + 30
    t.user(f"{AFTER} came after the moment")
    t.write()
    _ingest()
    added = snapshot.add(snapshot.Ask(name="p5", at=AT, repo_dirs=(str(repo),)))
    later = T.ClaudeTranscript(sessions.root("claude"), session_id=LATER,
                               start=time.time() - 10, cwd=str(repo))
    later.user(f"{BEFORE} again, long after the moment")
    later.write()
    _ingest()
    (notes / "later.md").write_text(f"{BEFORE} noted after the moment\n")
    return SimpleNamespace(path=added.path, repo=repo, notes=notes, name="p5")


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """The stand-in `claude` and `codex` on PATH, each run recorded in `seen` beside their
    `bin` and lasting until `stop` is made there, as it is when the test ends."""
    top = tmp_path / "harness"
    bin_dir, out = top / "bin", top / "seen"
    bin_dir.mkdir(parents=True)
    out.mkdir()
    for name in ("claude", "codex"):
        console_script(bin_dir, name, WAITING)
    stop = top / "stop"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    def runs():
        return [json.loads(p.read_text()) for p in sorted(out.glob("*.json"))]

    yield SimpleNamespace(out=out, stop=stop, runs=runs, end=lambda: stop.touch())
    stop.touch()


@pytest.fixture(autouse=True)
def holders(monkeypatch):
    """Every lock holder a test starts, ended with the test: one watching this process,
    as a stood-in exec leaves it, would hold its run's lock until the worker ends."""
    started: list[int] = []
    real = memory_seat._spawn

    def spawn(argv, **kwargs):
        pid = real(argv, **kwargs)
        started.append(int(pid))
        return pid

    monkeypatch.setattr(memory_seat, "_spawn", spawn)
    yield started
    for pid in started:
        found = proc.identity(pid)
        if found is not None and proc.alive(found):
            proc.end_tree(found)


@pytest.fixture
def recorded(monkeypatch):
    """This terminal's start, stood in for: what it was handed, recorded."""
    seen: list[dict] = []
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(
        {"argv": argv, "env": dict(env), "cwd": cwd}))
    return seen


def runs_of(snap) -> list[str]:
    runs_dir = snap.path / snapshot.RUNS_DIR
    return sorted(os.listdir(runs_dir)) if runs_dir.is_dir() else []


def row(rid: str) -> store.LaunchRow | None:
    conn = store.connect()
    try:
        return store.get(conn, rid)
    finally:
        conn.close()


def request(cwd, rid="r1", *, sid=None, children=(), **typed) -> LaunchRequest:
    typed = {"memory_snapshot": "p5", **typed}
    return LaunchRequest(cwd=str(cwd), request_id=rid, session_id=sid, actor="ann",
                         typed={k: v for k, v in typed.items() if v is not None},
                         children=children)


def launch(cwd, rid="r1", *, env=None, **typed):
    return api.launch(request(cwd, rid, **typed), env=env)


# -- reading and making -----------------------------------------------------------------

def test_the_preview_and_a_check_make_nothing_and_each_launch_makes_one_run(
        snap, recorded, harness):
    before = tree(snap.path)
    asked = request(snap.repo)
    shown = api.preview(asked)
    assert api.check(asked) == []
    assert cli.main(["presets", "check"]) in (0, 1)
    assert runs_of(snap) == [] and tree(snap.path) == before
    seat_dir = snap.path / snapshot.RUNS_DIR / "r1" / "work" / "proj"
    assert shown.seat is not None and shown.seat.seat_dir == str(seat_dir)
    for name in SEAT_NAMES:
        assert name in shown.env
    launch(snap.repo, "r1")
    launch(snap.repo, "r2")
    assert runs_of(snap) == ["r1", "r2"]
    after = {k: v for k, v in tree(snap.path).items()
             if not k.startswith(snapshot.RUNS_DIR + os.sep)}
    assert after == before
    first_run, second = recorded
    assert first_run["cwd"] == str(seat_dir) and (seat_dir / "readme.md").is_file()
    assert second["env"]["MOXI_MEMORY_SNAPSHOT"] == str(snap.path / snapshot.RUNS_DIR / "r2")
    stored = row("r1")
    assert stored.cwd == str(snap.repo) and stored.values["cwd"] == str(snap.repo)
    assert stored.values["memory_snapshot"] == "p5"


# -- the end-to-end proof -----------------------------------------------------------------

class _Session:
    def __init__(self, turns):
        self.turns = turns

    def launched(self, invocation, launch, *, session_id=None):
        self.turns.calls.append(("launched", invocation, launch))
        return {"taken": True, "state": "open", "end": None}

    def report_ended(self, invocation, end, reason=None, *, by=None):
        self.turns.calls.append(("ended", invocation, end, reason))
        return {"taken": True, "state": "ended", "end": end}

    def close(self):
        pass


class _Turns:
    """turns as the firing reaches it: the parent's endpoint, recording what it is told,
    and turns' own report duty and its stamp."""

    def __init__(self, real):
        self.calls: list = []
        self.REPORT_ENV = real.REPORT_ENV
        self.Duty = real.Duty

    def find(self, *, session_id=None, pid=None):
        return _Session(self)


class _Comms:
    def __init__(self):
        self.calls: list = []

    def grant_sender(self, recipient, word, launch, *, unclaimed_s):
        self.calls.append((recipient, word, launch))
        return "g-1"

    def revoke_grant(self, grant):
        self.calls.append(("revoke", grant))


CHILD_PRESET = """\
[child.recall]
target = ["headless"]
trigger = "prompt-submit"
lifetime = "until-report"
brief_from = "memory.recall"
"""


def test_a_seat_fires_a_recall_child_that_sees_only_the_frozen_past(
        snap, recorded, harness, monkeypatch):
    real_turns = first.turns_api(quiet=True)
    if real_turns is None:
        pytest.skip("turns is not installed, and a child reports through it")
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CHILD_PRESET, encoding="utf-8")
    parent = launch(snap.repo, "p1", sid=PARENT_SID, children=("recall",),
                    notes_dir=str(snap.notes))
    assert parent.state == "started"
    [parent_start] = recorded
    parent_run = snap.path / snapshot.RUNS_DIR / "p1"
    assert parent_start["env"]["MOXI_MEMORY_SNAPSHOT"] == str(parent_run)
    frozen_notes = parent_start["env"]["MOXI_NOTES_DIR"]
    assert frozen_notes.startswith(str(snap.path))
    assert sorted(os.listdir(frozen_notes)) == ["early.md"]
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET identity = ? WHERE request_id = ?",
                     ("lead@acme", "p1"))
        conn.commit()
    finally:
        conn.close()
    stored = row("p1")
    # The launch took no comms name, which a comms report needs at its trigger: the
    # child fires here as one that reports to its parent, its parent given a name.
    kid = {**stored.values["children"][0]}
    kid["report"] = {**kid["report"], "to": "parent"}
    # The firing runs in the parent session's environment, as turns starts it.
    for name in (*SEAT_NAMES, "MOXI_NOTES_DIR", "MOXI_LAUNCHER_REQUEST"):
        monkeypatch.setenv(name, parent_start["env"][name])
    turns, comms = _Turns(real_turns), _Comms()
    job = firing.Job(invocation="inv-1", parent=PARENT_SID, parent_request="p1",
                     harness="claude", cwd=stored.cwd,
                     prompt=f"what did we settle about {BEFORE}?",
                     child=kid, launch_s=60.0, flight_s=10.0)
    firing.write_job(job)
    code = firing.fire("inv-1", turns=turns, launch=lambda j, text: firing.launch_child(
        j, text, turns=turns, comms=comms))
    assert code == 0
    [(said, invocation, child_rid)] = [c for c in turns.calls if c[0] == "launched"]
    assert invocation == "inv-1"
    child_run = wait_for(lambda: [r for r in harness.runs()
                                  if r["env"].get("MOXI_LAUNCHER_REQUEST") == child_rid],
                         timeout=30)[0]
    brief = " ".join(child_run["argv"])
    assert SESSION in brief and BEFORE in brief and "early.md" in brief
    assert LATER not in brief and AFTER not in brief and "later.md" not in brief
    # The child runs on the parent's snapshot, in a run of its own, in the parent's clone.
    child_dir = snap.path / snapshot.RUNS_DIR / child_rid
    assert child_run["env"]["MOXI_MEMORY_SNAPSHOT"] == str(child_dir)
    assert same(child_run["cwd"], parent_start["cwd"])
    # notes_dir is dropped by a fork, and worked out again: never a live folder.
    assert child_run["env"].get("MOXI_NOTES_DIR", str(snap.path)).startswith(str(snap.path))
    child_row = row(child_rid)
    assert child_row.values["memory_snapshot"] == "p5" and child_row.cwd == str(snap.repo)
    # It reports to its parent: turns' duty names the parent and the invocation, and the
    # parent's comms name was granted the child's report.
    duty = child_run["env"][real_turns.REPORT_ENV]
    assert PARENT_SID in duty and "inv-1" in duty
    assert comms.calls == [("lead@acme", "recall", child_rid)]
    assert files.lock_held(child_dir / "run.lock")
    harness.end()
    wait_for(lambda: not files.lock_held(child_dir / "run.lock"), timeout=30)


# -- the working folder -------------------------------------------------------------------

def test_a_linked_worktree_works_in_the_snapshots_clone_of_it(snap, recorded, harness,
                                                               tmp_path):
    worktree = tmp_path / "wt"
    _git(snap.repo, "worktree", "add", "-q", "-b", "feature", str(worktree))
    snapshot.add(snapshot.Ask(name="p6", at=AT, repo_dirs=(str(worktree),)))
    launch(worktree, "r1", memory_snapshot="p6")
    [started] = recorded
    assert started["cwd"].endswith(os.path.join(snapshot.RUNS_DIR, "r1", "work", "wt"))
    assert os.path.isfile(os.path.join(started["cwd"], "readme.md"))
    assert row("r1").cwd == str(worktree)


def test_a_subdir_below_the_repos_top_works_in_the_same_place_in_the_clone(
        snap, recorded, harness):
    launch(snap.repo / "src", "r1")
    [started] = recorded
    assert started["cwd"] == str(snap.path / snapshot.RUNS_DIR / "r1" / "work" / "proj" / "src")
    assert os.path.isfile(os.path.join(started["cwd"], "a.py"))
    assert row("r1").cwd == str(snap.repo / "src")


def test_inside_a_seat_a_launch_takes_the_callers_snapshot_and_clone(snap, recorded, harness):
    snapshot.add(snapshot.Ask(name="p6", at=AT, repo_dirs=(str(snap.repo),)))
    launch(snap.repo, "outer", notes_dir=str(snap.notes))
    [outer] = recorded
    caller = outer["env"]
    outer_clone = outer["cwd"]
    # A live folder the caller's clone mirrors, and a folder in that clone, both work in
    # the caller's clone; the snapshot is the caller's, named on the row.
    launch(snap.repo, "inner", env=caller, memory_snapshot=None,
           notes_dir=caller["MOXI_NOTES_DIR"])
    launch(outer_clone, "inner2", env=caller, memory_snapshot=None)
    inner, inner2 = recorded[1:]
    assert inner["cwd"] == outer_clone and inner2["cwd"] == outer_clone
    assert inner["env"]["MOXI_MEMORY_SNAPSHOT"] == str(snap.path / snapshot.RUNS_DIR / "inner")
    assert inner["env"]["MOXI_NOTES_DIR"] == caller["MOXI_NOTES_DIR"]
    assert row("inner").values["memory_snapshot"] == "p5"
    assert runs_of(snap) == ["inner", "inner2", "outer"]
    with pytest.raises(memory_seat.SeatRefused) as caught:
        launch(snap.repo, "other", env=caller, memory_snapshot="p6")
    assert "its own memory snapshot" in caught.value.problem
    assert row("other") is None


def test_the_seat_compares_paths_as_windows_does(monkeypatch):
    """A drive letter or a folder's case may differ between two names of one folder on
    Windows, and two drives have no relative path: Windows' own path rules stood in."""
    import ntpath

    monkeypatch.setattr(memory_seat.os, "path", ntpath)
    assert memory_seat._within(r"C:\Users\Ann\notes\proj", r"c:\users\ann\NOTES")
    assert memory_seat._same(r"C:\Work\proj\.", r"c:\work\PROJ")
    assert not memory_seat._within(r"D:\notes", r"C:\notes")
    assert not memory_seat._within(r"C:\notes-2", r"C:\notes")
    assert not memory_seat._same(r"C:\Work\proj", r"D:\Work\proj")


# -- refusals -----------------------------------------------------------------------------

def _refused(cwd, rid="x1", **typed) -> memory_seat.catalog.Refused:
    with pytest.raises(memory_seat.catalog.Refused) as caught:
        launch(cwd, rid, **typed)
    assert caught.value.problem and caught.value.hint
    assert row(rid) is None
    return caught.value


def test_a_memory_without_the_seat_calls_is_refused_before_anything_is_written(
        snap, harness, monkeypatch):
    monkeypatch.setattr(memory_seat, "memory_api", lambda: None)
    typed = _refused(snap.repo)
    assert "newer memory" in typed.problem or "memory snapshot seat" in typed.problem
    # A stored row read again (a replay) meets the composer's own refusal.
    with pytest.raises(compose.common.NotYet) as caught:
        memory_seat.plan({"memory_snapshot": "p5", "cwd": str(snap.repo)}, request_id="x",
                         env={}, links=frozenset({"memory"}), harness="claude")
    assert "upgrade" in caught.value.hint
    assert runs_of(snap) == []


def test_a_snapshot_that_isnt_there_is_refused_with_its_cut(snap, harness):
    refused = _refused(snap.repo, memory_snapshot="nope")
    assert "no memory snapshot named nope" in refused.problem
    assert "snapshot add nope" in refused.hint


def test_a_snapshot_whose_schema_this_memory_cant_read_is_refused(snap, harness):
    manifest = snap.path / snapshot.MANIFEST
    os.chmod(manifest.parent, 0o700)
    os.chmod(manifest, 0o600)
    text = manifest.read_text()
    manifest.write_text(text.replace(f"schema = {len(index.SCHEMA)}",
                                     f"schema = {len(index.SCHEMA) + 1}"))
    refused = _refused(snap.repo)
    assert "this memory can't read" in refused.problem


def test_a_notes_dir_the_snapshot_holds_no_copy_of_names_its_fix(snap, harness, tmp_path):
    elsewhere = tmp_path / "elsewhere-notes"
    elsewhere.mkdir()
    refused = _refused(snap.repo, notes_dir=str(elsewhere))
    assert "holds no copy of the notes folder" in refused.problem
    assert "--notes-dir" in refused.hint
    assert runs_of(snap) == []


def test_a_repo_the_snapshot_holds_no_clone_of_names_repo_dir(snap, harness, tmp_path):
    other = _repo(tmp_path / "other")
    refused = _refused(other)
    assert "holds no clone of the work tree" in refused.problem
    assert "--repo-dir" in refused.hint


def test_a_cwd_in_no_git_repo_is_refused_as_a_limit(snap, harness, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    refused = _refused(plain)
    assert "in no git repository" in refused.problem
    assert "limit of this version" in refused.hint and "--repo-dir" not in refused.hint


def test_a_run_that_cant_be_made_after_the_row_ends_it_failed(snap, recorded, harness):
    (snap.path / snapshot.RUNS_DIR / "r1").mkdir(parents=True)
    got = launch(snap.repo, "r1")
    assert got.state == "failed" and recorded == []
    stored = row("r1")
    assert stored.state == "failed" and stored.reason == targets.SPAWN_FAILED
    assert "already there" in got.line


# -- the run's lock -----------------------------------------------------------------------

def _lock(snap, rid):
    return snap.path / snapshot.RUNS_DIR / rid / "run.lock"


@pytest.mark.skipif(WINDOWS, reason="this terminal execs the harness only on Linux and "
                    "macOS; on Windows it waits for it, which the next test covers")
def test_the_lock_is_held_while_a_terminal_session_runs_and_free_after(
        snap, harness, tmp_path, monkeypatch):
    fake_turns.hide(monkeypatch)
    spec = tmp_path / "spec.json"
    out = tmp_path / "out.json"
    asked = request(snap.repo, "t1")
    spec.write_text(json.dumps({"out": str(out), "request": {
        "cwd": asked.cwd, "request_id": "t1", "actor": "ann", "typed": dict(asked.typed)}}))
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        [str(TESTS), os.environ.get("PYTHONPATH", "")])}
    child = subprocess.Popen([sys.executable, "-m", "launcher_child", str(spec)], env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE)
    try:
        [seen] = wait_for(harness.runs, timeout=60)
        assert seen["pid"] == child.pid
        assert same(seen["cwd"], snap.path / snapshot.RUNS_DIR / "t1" / "work" / "proj")
        assert files.lock_held(_lock(snap, "t1"))
        held = (first.run_log("t1", None)).read_text()
        assert "holds the run lock" in held
    finally:
        harness.end()
        child.wait(timeout=60)
    wait_for(lambda: not files.lock_held(_lock(snap, "t1")), timeout=30)


def test_on_windows_this_terminal_waits_and_the_launcher_keeps_the_lock_itself(
        snap, harness, monkeypatch, holders):
    """This terminal on Windows starts the harness as a child and waits for it, so the
    launcher holds the run's lock itself, hands it to no holder, and lets it go when the
    harness ends. Run on every system, with the Windows branch taken."""
    fake_turns.hide(monkeypatch)
    starts.keep_cwd(monkeypatch)
    lock = _lock(snap, "w1")
    seen: list[dict] = []

    class Child:
        def __init__(self, argv, *, env, cwd):
            seen.append({"argv": list(argv), "cwd": str(cwd)})
            self.pid = os.getpid()

        def wait(self, timeout=None):
            seen[-1]["held"] = files.lock_held(lock)
            seen[-1]["holders"] = list(holders)
            return 0

    monkeypatch.setattr(targets, "WINDOWS", True)
    monkeypatch.setattr(targets, "_popen", Child)
    got = launch(snap.repo, "w1")
    assert got.state == "started", got.line
    [child] = seen
    assert same(child["cwd"], snap.path / snapshot.RUNS_DIR / "w1" / "work" / "proj")
    assert child["held"] is True and child["holders"] == []
    assert holders == [] and not files.lock_held(lock)


def test_the_lock_holder_starts_with_dash_p(snap, harness, monkeypatch):
    fake_turns.hide(monkeypatch)
    argvs: list[list[str]] = []
    real = memory_seat._spawn

    def spawn(argv, **kwargs):
        argvs.append(list(argv))
        return real(argv, **kwargs)

    monkeypatch.setattr(memory_seat, "_spawn", spawn)
    got = launch(snap.repo, "h1", target="headless", brief="go")
    assert got.state in ("started", "ready"), got.line
    assert [argv[:4] for argv in argvs] == [
        [sys.executable, "-P", "-m", "moxi_launcher.memory_seat"]]
    harness.end()
    wait_for(lambda: not files.lock_held(_lock(snap, "h1")), timeout=30)


def test_the_lock_reads_held_through_the_hand_off_to_the_holder(
        snap, harness, monkeypatch):
    """The run's lock read in a tight loop from the moment the run is made, through the
    hand-off, until the launch returns: it reads free at most once, for the take itself,
    since the holder already waits for it when the launcher lets go. How long that take
    lasts is the machine's load, so no time is asserted."""
    fake_turns.hide(monkeypatch)
    samples: list[bool] = []
    stop = threading.Event()
    waited: list[bool] = []
    real = memory_seat.make_run

    def make_run(*args, **kwargs):
        run = real(*args, **kwargs)
        release = run.made.release

        def let_go():
            waited.append("waits for the run lock" in first.run_log("h1", None).read_text())
            release()

        monkeypatch.setattr(run.made, "release", let_go)

        def probe():
            while not stop.is_set():
                samples.append(files.lock_held(run.lock_path))

        threading.Thread(target=probe, daemon=True).start()
        return run

    monkeypatch.setattr(memory_seat, "make_run", make_run)
    try:
        got = launch(snap.repo, "h1", target="headless", brief="go")
    finally:
        stop.set()
    assert len(samples) > 100
    assert samples[-1], "the lock read free when the launch returned"
    gaps = sum(before and not after for before, after in itertools.pairwise(samples))
    assert gaps <= 1, f"the lock read free {gaps} times"
    assert waited[:1] == [True], "the launcher let the lock go before the holder waited for it"
    assert got.state in ("started", "ready"), got.line
    held = (first.run_log("h1", None)).read_text()
    assert "waits for the run lock" in held and "holds the run lock" in held
    harness.end()
    wait_for(lambda: not files.lock_held(_lock(snap, "h1")), timeout=30)


@pytest.fixture
def removed_in_gap(snap, monkeypatch, holders):
    """The memory snapshot removed, by memory's own `remove`, in the gap between the
    launcher's release of the run's lock and the holder's take: the holder is stopped
    before the release and let go on after the remove."""
    real = memory_seat.make_run
    done: list[str] = []

    def stopped(pid):
        stat = Path(f"/proc/{pid}/stat")
        if stat.exists():
            wait_for(lambda: stat.read_text().rsplit(")", 1)[1].split()[0] in ("T", "t"),
                     timeout=10)
        else:
            time.sleep(0.2)

    def make_run(*args, **kwargs):
        run = real(*args, **kwargs)
        release = run.made.release

        def in_gap():
            if done or not holders:
                release()
                return
            holder = holders[-1]
            os.kill(holder, signal.SIGSTOP)
            try:
                stopped(holder)
                release()
                snapshot.remove(snap.name)
                done.append(snap.name)
            finally:
                os.kill(holder, signal.SIGCONT)

        run.made = SimpleNamespace(lock_path=run.made.lock_path, release=in_gap)
        return run

    monkeypatch.setattr(memory_seat, "make_run", make_run)
    return done


def _nothing_made_again(snap, holders):
    for pid in holders:
        found = proc.identity(pid)
        if found is not None:
            wait_for(lambda found=found: not proc.alive(found), timeout=30)
    assert not os.path.lexists(snap.path)


@pytest.mark.skipif(WINDOWS, reason="the holder is stopped in the gap with SIGSTOP, which "
                    "Windows lacks; this terminal execs only on Linux and macOS")
def test_a_run_removed_in_the_hand_off_fails_a_terminal_launch_before_exec(
        snap, recorded, harness, removed_in_gap, holders):
    got = launch(snap.repo, "r1")
    assert removed_in_gap == ["p5"]
    assert got.state == "failed" and recorded == []
    assert "was removed while the launch started" in got.line
    stored = row("r1")
    assert stored.state == "failed" and stored.reason == targets.SPAWN_FAILED
    assert "found the run lock" in first.run_log("r1", None).read_text()
    _nothing_made_again(snap, holders)


@pytest.mark.skipif(WINDOWS, reason="the holder is stopped in the gap with SIGSTOP, which "
                    "Windows lacks")
def test_a_run_removed_in_the_hand_off_ends_a_headless_session(
        snap, harness, removed_in_gap, holders, monkeypatch):
    fake_turns.hide(monkeypatch)
    got = launch(snap.repo, "h1", target="headless", brief="go")
    assert removed_in_gap == ["p5"]
    assert got.state == "failed", got.line
    assert "was removed while the launch started" in got.line
    stored = row("h1")
    assert stored.state == "failed" and stored.reason == targets.SPAWN_FAILED
    said = first.run_log("h1", None).read_text()
    assert "found the run lock" in said and "snapshot's run was removed" in said
    session = proc.identity(stored.pid) if stored.pid else None
    if session is not None:
        wait_for(lambda: not proc.alive(session), timeout=30)
    _nothing_made_again(snap, holders)


def test_the_holder_makes_nothing_for_a_run_that_is_gone(tmp_path):
    """A holder asked to hold a lock whose run folder is gone says so and ends, and
    makes neither the folder nor the file."""
    lock = tmp_path / "runs" / "r1" / "run.lock"
    me = proc.identity(os.getpid())
    done = subprocess.run([sys.executable, "-m", "moxi_launcher.memory_seat", "hold",
                           str(lock), str(me.pid), repr(me.started), "t0ken"],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == memory_seat.GONE, done.stdout + done.stderr
    assert "gone" in done.stdout
    assert not (tmp_path / "runs").exists()


def test_the_lock_is_held_while_a_headless_session_runs_and_free_after(
        snap, harness, monkeypatch):
    fake_turns.hide(monkeypatch)
    got = launch(snap.repo, "h1", target="headless", brief="go")
    assert got.state in ("started", "ready")
    wait_for(harness.runs, timeout=30)
    assert files.lock_held(_lock(snap, "h1"))
    harness.end()
    wait_for(lambda: not files.lock_held(_lock(snap, "h1")), timeout=30)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    """slots stood in for behind the launcher's seam, really running what it starts."""
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake_slots.DIR, str(slots_dir))
    fake_slots.reset()
    script = slots_dir / "script.json"

    def plan(**keys):
        script.write_text(json.dumps(keys))

    return SimpleNamespace(plan=plan)


def test_the_lock_is_held_while_a_slot_session_runs_and_free_after(
        snap, harness, rig, monkeypatch):
    fake_turns.hide(monkeypatch)
    rig.plan(run=True, placed=2)
    got = launch(snap.repo, "s1", target="slot")
    assert got.state != "failed", got.line
    [seen] = wait_for(harness.runs, timeout=30)
    assert same(seen["cwd"], snap.path / snapshot.RUNS_DIR / "s1" / "work" / "proj")
    assert files.lock_held(_lock(snap, "s1"))
    harness.end()
    wait_for(lambda: not files.lock_held(_lock(snap, "s1")), timeout=30)


def test_a_start_that_fails_lets_the_lock_go(snap, harness, rig, monkeypatch, holders):
    fake_turns.hide(monkeypatch)
    rig.plan(start="error")
    got = launch(snap.repo, "s1", target="slot")
    assert got.state == "failed"
    assert (snap.path / snapshot.RUNS_DIR / "s1").is_dir()
    assert not files.lock_held(_lock(snap, "s1")) and holders == []


def test_a_scratch_dir_that_cant_be_made_lets_the_lock_go(snap, recorded, harness,
                                                          monkeypatch, holders):
    place = scratch.place_of("r1")
    place.mkdir(parents=True)
    runs = []
    start_run = memory_seat.start_run

    def kept(*args, **kwargs):
        made = start_run(*args, **kwargs)
        # Held here, so the lock goes by the launch's own release, not with the object.
        runs.append(made[0])
        return made

    monkeypatch.setattr(memory_seat, "start_run", kept)
    got = launch(snap.repo, "r1")
    assert (got.state, got.reason) == ("failed", scratch.SCRATCH_TAKEN)
    assert recorded == [] and holders == [] and len(runs) == 1
    assert runs_of(snap) == ["r1"] and not files.lock_held(_lock(snap, "r1"))


#: A Python that starts the real one as its child and waits for it, as a virtual
#: environment's python.exe does on Windows: the pid its spawner gets is not the holder's.
STUB = "import subprocess, sys; sys.exit(subprocess.call(sys.argv[1:]))"


def test_a_holder_whose_own_pid_isnt_the_spawned_one_still_takes_the_lock(
        snap, harness, monkeypatch, holders):
    """The holder is matched by the token on its lines and its own pid read from them,
    never by the pid the spawn gave: here every holder runs under a stub, on every
    system, and the lock is still handed over, held while the session runs and free
    after."""
    fake_turns.hide(monkeypatch)
    spawn = memory_seat._spawn
    monkeypatch.setattr(memory_seat, "_spawn",
                        lambda argv, **kw: spawn([sys.executable, "-c", STUB, *argv], **kw))
    got = launch(snap.repo, "h1", target="headless", brief="go")
    assert got.state in ("started", "ready"), got.line
    [stub] = holders
    said = first.run_log("h1", None).read_text()
    held = [line for line in said.splitlines() if "holds the run lock" in line]
    assert len(held) == 1, said
    own = int(held[0].split("pid ", 1)[1].split()[0])
    assert own != stub
    wait_for(harness.runs, timeout=30)
    assert files.lock_held(_lock(snap, "h1"))
    holder = proc.identity(own)
    assert holder is not None and proc.alive(holder)
    harness.end()
    wait_for(lambda: not files.lock_held(_lock(snap, "h1")), timeout=30)
    wait_for(lambda: not proc.alive(holder), timeout=30)


def _settings(text: str) -> None:
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def turns(tmp_path, monkeypatch):
    """turns stood in for behind the launcher's seam, its session never ready."""
    turns_dir = tmp_path / "fake-turns"
    turns_dir.mkdir()
    monkeypatch.setenv(first.TURNS_ENV, "launcher_fake_turns")
    monkeypatch.setenv(fake_turns.DIR, str(turns_dir))
    (turns_dir / "script.json").write_text(json.dumps({"ready": "timeout"}))


#: A slot start that fails while its harness may still run in the slot, by its reason.
LEFT_RUNNING = {
    first.NO_READY: ({}, {}),
    "screen-not-answered": ("[startup]\nwait_s = 3\ntrust_dialog = false\n",
                            {"frames": [{"screen": "CLAUDE_TRUST_DIR"}]}),
    "screen-mismatch": ("[startup]\nwait_s = 3\ntrust_dialog = true\n",
                        {"frames": [{"screen": "CLAUDE_TRUST_DIR"}],
                         "answers": [{"outcome": "mismatch", "why": "no option row"}]}),
}


@pytest.mark.parametrize("reason", sorted(LEFT_RUNNING))
def test_a_slot_start_that_fails_while_its_session_runs_keeps_the_lock(
        snap, harness, rig, turns, reason, holders):
    """The lock is let go only once no process of the session is left: a slot launch that
    fails while its harness stays in the slot hands the lock to the holder, so the run
    reads as running and memory refuses to remove it until the session ends."""
    settings, plan = LEFT_RUNNING[reason]
    if settings:
        _settings(settings)
    rig.plan(run=True, **plan)
    got = launch(snap.repo, "s1", target="slot", brief="go")
    assert (got.state, got.reason) == ("failed", reason), got.line
    [seen] = wait_for(harness.runs, timeout=30)
    lock = _lock(snap, "s1")
    assert files.lock_held(lock) and len(holders) == 1
    assert snapshot.find(snap.name).running == ("s1",)
    with pytest.raises(snapshot.Refused):
        snapshot.remove(snap.name)
    assert (snap.path / snapshot.RUNS_DIR / "s1").is_dir()
    harness.end()
    wait_for(lambda: not files.lock_held(lock), timeout=30)
    assert snapshot.find(snap.name).running == ()
    snapshot.remove(snap.name)
    assert not os.path.lexists(snap.path)
    assert seen["pid"]


def _dead_pid() -> int:
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait(timeout=60)
    assert proc.identity(done.pid) is None
    return done.pid


@pytest.mark.parametrize("reason", sorted(LEFT_RUNNING))
def test_a_slot_start_that_fails_once_its_session_is_gone_lets_the_lock_go(
        snap, harness, rig, turns, reason, holders):
    settings, plan = LEFT_RUNNING[reason]
    if settings:
        _settings(settings)
    rig.plan(pane_pid=_dead_pid(), **plan)
    got = launch(snap.repo, "s1", target="slot", brief="go")
    assert (got.state, got.reason) == ("failed", reason), got.line
    assert not files.lock_held(_lock(snap, "s1")) and holders == []
    assert snapshot.find(snap.name).running == ()
    snapshot.remove(snap.name)
    assert not os.path.lexists(snap.path)


def test_a_slot_start_whose_session_cant_be_found_keeps_the_lock_and_says_so(
        snap, harness, rig, turns, holders):
    """No pid in the start, the row or the slot: the session may still run, so the lock
    stays in the launcher's process, and the launch's line says so."""
    rig.plan(pane_pid=0)
    got = launch(snap.repo, "s1", target="slot", brief="go")
    assert (got.state, got.reason) == ("failed", first.NO_READY), got.line
    assert "stays held only while the launcher's process lives" in got.line
    lock = _lock(snap, "s1")
    try:
        assert files.lock_held(lock) and holders == []
        with pytest.raises(snapshot.Refused):
            snapshot.remove(snap.name)
    finally:
        kept = [run for run in memory_seat._KEPT if run.lock_path == lock]
        for run in kept:
            memory_seat._KEPT.remove(run)
            run.release()
    assert not files.lock_held(lock)


# -- again, and from the row --------------------------------------------------------------

def test_a_relaunch_and_a_replay_make_a_new_run_from_the_live_cwd(
        snap, recorded, harness):
    launch(snap.repo, "r1")
    api.launch(api.ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    api.launch(api.ReplayRequest(row("r1"), request_id="r3", actor="ann"))
    assert runs_of(snap) == ["r1", "r2", "r3"]
    for got, rid in zip(recorded, ("r1", "r2", "r3"), strict=True):
        assert got["cwd"] == str(snap.path / snapshot.RUNS_DIR / rid / "work" / "proj")
        assert row(rid).cwd == str(snap.repo)
        assert row(rid).values["memory_snapshot"] == "p5"


def test_a_resume_of_a_claude_seat_from_a_new_run_is_refused(snap, recorded, harness):
    launch(snap.repo, "r1", sid=PARENT_SID)
    with pytest.raises(memory_seat.SeatRefused) as caught:
        api.launch(api.ReplayRequest(row("r1"), resume_of="r1", request_id="r2",
                                     actor="ann"))
    assert "can't find the session" in caught.value.problem
    assert row("r2") is None and runs_of(snap) == ["r1"]



# -- a Codex seat's settings --------------------------------------------------------------

def test_a_codex_seat_takes_no_writable_roots_from_the_live_project(
        snap, harness, monkeypatch, tmp_path):
    """Codex runs in the clone, so it never reads the live folder's `.codex/config.toml`."""
    monkeypatch.setattr(presets, "codex_host", lambda: "/env/bin/moxi-turns-codex-host")
    monkeypatch.setattr(presets, "codex_host_refusal", lambda: None)
    home = tmp_path / "codex-home"
    home.mkdir()
    own, project = str(tmp_path / "own"), str(tmp_path / "project")
    roots = "[sandbox_workspace_write]\nwritable_roots = ['{}']\n"
    (home / "config.toml").write_text(
        roots.format(own) + f"[projects.'{snap.repo}']\ntrust_level = 'trusted'\n",
        encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(home))
    (snap.repo / ".codex").mkdir()
    (snap.repo / ".codex" / "config.toml").write_text(roots.format(project), encoding="utf-8")

    def given(**typed):
        shown = api.preview(request(snap.repo, harness="codex", **typed))
        assert shown.mode == "host"
        [item] = [word for word in shown.argv
                  if word.startswith("sandbox_workspace_write.writable_roots=")]
        return tomllib.loads(item)["sandbox_workspace_write"]["writable_roots"]

    place = str(scratch.place_of("r1"))
    assert given() == [own, place]
    assert given(memory_snapshot=None) == [project, place]


# -- the main session as a copy of a cut session ------------------------------------------

#: A Codex thread the memory snapshot `p7` holds.
THREAD = "0190a000-0000-7000-8000-00000000c0d1"
#: turns' own answer whether its Codex host can start, which conftest stands in for in
#: every test, and the reason it gives on Windows.
TURNS_REFUSAL = presets.codex_host_refusal
NO_HOST = "it doesn't run on Windows yet"


@pytest.fixture
def homes(top_dir, monkeypatch):
    """The folder of each harness's home, set before the snapshot is cut."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(top_dir / "claude-home"))
    monkeypatch.setenv("CODEX_HOME", str(top_dir / "codex-home"))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(top_dir / "pi-home"))
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    return top_dir


def copies(harness_name: str) -> dict[str, str]:
    """Every file under a harness's live root, with its bytes' hash."""
    top = sessions.root(harness_name)
    return tree(top) if top.is_dir() else {}


def codex_seat_refused(monkeypatch, wanted: LaunchRequest, runs_dir: Path) -> None:
    """The Codex launch `wanted` is refused with turns' reason its Codex host can't start,
    in a window and headless, with no row, no run under `runs_dir` and no copy. On Windows
    the reason is turns' own answer; elsewhere it is stood in for."""
    monkeypatch.setattr(presets, "codex_host_refusal",
                        TURNS_REFUSAL if WINDOWS else lambda: NO_HOST)
    monkeypatch.setattr(presets, "_codex_extra_installed", lambda: True)
    monkeypatch.setattr(presets, "codex_host", lambda: None)
    live = copies("codex")
    for target, problem in (
            ("terminal", "a Codex launch in a window runs under turns' Codex host, which "
                         f"can't start here: {NO_HOST}"),
            ("headless", "only turns' Codex host resumes a Codex thread, and it can't start "
                         f"here: {NO_HOST}")):
        typed = {**wanted.typed, "target": target, "brief": "b"}
        with pytest.raises(memory_seat.catalog.Refused) as caught:
            api.launch(dataclasses.replace(wanted, typed=typed))
        assert problem in caught.value.problem and caught.value.hint
        assert row(wanted.request_id) is None and os.listdir(runs_dir) == []
        assert copies("codex") == live


def _argv(rid: str) -> list[str]:
    return json.loads(row(rid).argv_json)


def test_a_seat_resumes_a_copy_of_the_cut_session_in_its_runs_clone(
        homes, snap, recorded, harness):
    projects = sessions.root("claude")
    live = copies("claude")
    shown = api.preview(request(snap.repo, "r1", memory_snapshot_session=SESSION))
    assert shown.argv[shown.argv.index("--resume") + 1] == SESSION
    assert any("made under a new id when the launch starts" in w for w in shown.warnings)
    assert copies("claude") == live and runs_of(snap) == []

    got = launch(snap.repo, "r1", memory_snapshot_session=SESSION)

    assert got.state == "started"
    new = row("r1").session_id
    assert new and new != SESSION and got.session_id == new
    [start] = recorded
    seat_dir = snap.path / snapshot.RUNS_DIR / "r1" / "work" / "proj"
    assert start["cwd"] == str(seat_dir) and (seat_dir / "readme.md").is_file()
    assert start["argv"][start["argv"].index("--resume") + 1] == new
    assert "--session-id" not in start["argv"] and _argv("r1") == list(got.argv)
    seen = os.path.realpath(seat_dir)
    # Claude Code keeps a folder's sessions under its path with each other character `-`.
    copy = projects / re.sub(r"[^A-Za-z0-9]", "-", seen) / f"{new}.jsonl"
    text = copy.read_text(encoding="utf-8")
    assert BEFORE in text and AFTER not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert {line["sessionId"] for line in lines} == {new}
    assert {line["cwd"] for line in lines} == {seen}
    assert {k: v for k, v in copies("claude").items() if k in live} == live
    [hit] = sessions.find("claude", new).hits
    assert hit.source.path == str(copy)
    assert row("r1").values[memory_seat.SESSION_ROW] == SESSION
    assert any(new in w and SESSION in w for w in got.warnings)
    # The start listener records the session the seat starts, the copy, as the run's.
    listener = importlib.import_module("moxi_memory.listener")
    assert listener.record_seat(SimpleNamespace(harness="claude", session_id=new,
                                                env=start["env"]))
    ledger = [json.loads(line) for line in
              snapshot.ledger_path().read_text(encoding="utf-8").splitlines()]
    assert {(line["session"], line["run"]) for line in ledger} >= {(new, "r1")}


@pytest.mark.parametrize("harness_name", ["codex", "pi"])
def test_a_codex_or_pi_seat_resumes_its_copy_where_the_harness_looks(
        homes, snap, recorded, harness, monkeypatch, harness_name):
    """On Windows, where turns' Codex host doesn't run, the Codex seat is refused."""
    if harness_name == "codex":
        session, flag = THREAD, "--resume"
        kept = T.CodexRollout(sessions.root("codex"), thread_id=THREAD, start=START,
                              cwd=str(snap.repo))
    else:
        session, flag = "0190d000-0000-7000-8000-0000000000e1", "--session"
        kept = T.PiSession(
            sessions.root("pi"), session_id=session, start=START, cwd=str(snap.repo))
        console_script(harness.out.parent / "bin", "pi", WAITING)
    kept.user(f"{BEFORE} before the moment")
    kept.clock = AT + 30
    kept.user(f"{AFTER} after it")
    kept.write()
    p7 = snapshot.add(snapshot.Ask(name="p7", at=AT, repo_dirs=(str(snap.repo),))).path
    wanted = request(snap.repo, "r1", memory_snapshot="p7", memory_snapshot_session=session,
                     harness=harness_name)
    if harness_name == "codex" and WINDOWS:
        codex_seat_refused(monkeypatch, wanted, p7 / snapshot.RUNS_DIR)
        return

    got = api.launch(wanted)

    new = row("r1").session_id
    assert got.state == "started" and new and new != session
    [start] = recorded
    assert start["argv"][start["argv"].index(flag) + 1] == new
    [hit] = sessions.find(harness_name, new).hits
    copy = Path(hit.source.path)
    seen = os.path.realpath(start["cwd"])
    if harness_name == "codex":
        # Codex finds a thread's rollout three folders down: its year, month and day.
        assert copy.parent.parent.parent.parent == sessions.root("codex")
        assert json.loads(copy.read_text(encoding="utf-8").splitlines()[0])["payload"][
            "cwd"] == seen
    else:
        # Pi keeps a folder's sessions under the folder's path with `/`, `\` and `:` `-`.
        assert copy.parent == sessions.root("pi") / (
            "--" + re.sub(r"[/\\:]", "-", seen.lstrip("/")) + "--")
    text = copy.read_text(encoding="utf-8")
    assert BEFORE in text and AFTER not in text


def test_with_the_row_empty_the_launch_composes_as_without_it(
        homes, snap, recorded, harness):
    live = copies("claude")
    plain = api.preview(request(snap.repo, "r1", sid=PARENT_SID))
    empty = api.preview(request(snap.repo, "r1", sid=PARENT_SID,
                                memory_snapshot_session=""))
    assert empty.argv == plain.argv and dict(empty.env) == dict(plain.env)
    assert empty.warnings == plain.warnings

    launch(snap.repo, "r1", sid=PARENT_SID, memory_snapshot_session="")

    assert _argv("r1") == list(plain.argv) and row("r1").session_id == PARENT_SID
    assert copies("claude") == live


#: The variable that names each harness's home.
HOME_ENVS = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME",
             "pi": "PI_CODING_AGENT_DIR"}


def _held_session(harness_name: str, root: Path, cwd: Path) -> str:
    """A session of `harness_name` under `root`, said before and after the moment."""
    if harness_name == "claude":
        session = "0190b000-0000-7000-8000-00000000c0a1"
        kept = T.ClaudeTranscript(root, session_id=session, start=START, cwd=str(cwd))
    elif harness_name == "codex":
        session = THREAD
        kept = T.CodexRollout(root, thread_id=session, start=START, cwd=str(cwd))
    else:
        session = "0190d000-0000-7000-8000-0000000000e1"
        kept = T.PiSession(root, session_id=session, start=START, cwd=str(cwd))
    kept.user(f"{BEFORE} before the moment")
    kept.clock = AT + 30
    kept.user(f"{AFTER} after it")
    kept.write()
    return session


def _accounts(harness_name: str, **homes: Path) -> None:
    """The core's accounts list: one account of the harness for each home, the last the
    list's default."""
    last = list(homes)[-1]
    config.set_value("moxi", "accounts", [
        {"id": name, "harness": harness_name, "name": name.title(), "home": str(home),
         **({"default": True} if name == last else {})}
        for name, home in homes.items()], by="test")


def _copied_to(start: dict, harness_name: str, home: Path, session: str) -> Path:
    """The copy the started harness resumes, found under the home it was started with,
    which is `home`."""
    assert start["env"][HOME_ENVS[harness_name]] == str(home)
    flag = "--session" if harness_name == "pi" else "--resume"
    new = start["argv"][start["argv"].index(flag) + 1]
    assert new != session and row("r1").session_id == new
    root = sessions.root(harness_name, start["env"])
    [hit] = sessions.find(harness_name, new, root=root).hits
    text = Path(hit.source.path).read_text(encoding="utf-8")
    assert Path(hit.source.path).is_relative_to(home)
    assert BEFORE in text and AFTER not in text
    return Path(hit.source.path)


# The core's accounts list takes Claude Code and Codex; Pi's home moves by profile_dir.
@pytest.mark.parametrize(("harness_name", "how"), [
    *((name, how) for name in ("claude", "codex")
      for how in ("account", "list-default", "profile_dir", "rotation")),
    ("pi", "profile_dir")])
def test_the_copy_lies_in_the_home_the_launch_gives_its_harness(
        homes, snap, recorded, harness, monkeypatch, harness_name, how):
    """On Windows, where turns' Codex host doesn't run, each Codex seat is refused."""
    if harness_name == "pi":
        console_script(harness.out.parent / "bin", "pi", WAITING)
    session = _held_session(harness_name, sessions.root(harness_name), snap.repo)
    p7 = snapshot.add(snapshot.Ask(name="p7", at=AT, repo_dirs=(str(snap.repo),))).path
    other, spare = homes / "other home", homes / "spare home"
    typed, asked = {}, {}
    if how == "account":
        _accounts(harness_name, other=other, spare=spare)
        typed = {"account": "other"}
    elif how == "rotation":
        _accounts(harness_name, other=other, spare=spare)
        asked = {"rotation_account": "other"}
    elif how == "list-default":
        _accounts(harness_name, spare=spare, other=other)
    else:
        typed = {"profile_dir": str(other)}
    live = copies(harness_name)
    wanted = dataclasses.replace(
        request(snap.repo, "r1", memory_snapshot="p7", memory_snapshot_session=session,
                harness=harness_name, **typed), **asked)
    if harness_name == "codex" and WINDOWS:
        codex_seat_refused(monkeypatch, wanted, p7 / snapshot.RUNS_DIR)
        assert not other.exists() and not spare.exists()
        return

    api.preview(wanted)
    assert not other.exists()
    got = api.launch(wanted)

    assert got.state == "started"
    [start] = recorded
    _copied_to(start, harness_name, other, session)
    assert copies(harness_name) == live and not spare.exists()


@pytest.mark.parametrize("harness_name", ["claude", "codex"])
def test_a_session_of_one_account_is_copied_into_the_home_of_another(
        homes, snap, recorded, harness, monkeypatch, harness_name):
    """On Windows, where turns' Codex host doesn't run, the Codex seat is refused."""
    one, other = homes / "one home", homes / "other home"
    _accounts(harness_name, one=one, other=other)
    source_root = sessions.root(harness_name, {**os.environ,
                                               HOME_ENVS[harness_name]: str(one)})
    session = _held_session(harness_name, source_root, snap.repo)
    p7 = snapshot.add(snapshot.Ask(name="p7", at=AT, repo_dirs=(str(snap.repo),))).path
    live, held = copies(harness_name), tree(one)
    wanted = request(snap.repo, "r1", memory_snapshot="p7", memory_snapshot_session=session,
                     harness=harness_name, account="other")
    if harness_name == "codex" and WINDOWS:
        codex_seat_refused(monkeypatch, wanted, p7 / snapshot.RUNS_DIR)
        assert tree(one) == held and not other.exists()
        return

    api.launch(wanted)

    [start] = recorded
    _copied_to(start, harness_name, other, session)
    assert tree(one) == held and copies(harness_name) == live


def test_a_launch_its_target_refuses_makes_no_copy(homes, snap, harness, monkeypatch):
    other = homes / "other home"
    _accounts("claude", other=other)
    live = copies("claude")

    def absent(composition, env):
        raise targets.NoCommand(composition.argv[0], "the harness")

    monkeypatch.setattr(targets, "command_of", absent)
    _refused(snap.repo, memory_snapshot_session=SESSION)
    assert not other.exists()
    _nothing_written(snap, live)


def test_a_cut_list_sessions_cant_read_is_refused_in_its_words(homes, snap, harness):
    path = snap.path / snapshot.CUT_LIST
    os.chmod(path, 0o600)
    # memory reads each entry's root alone; sessions reads the whole of it.
    with open(path, "a", encoding="utf-8") as fh:
        fh.write('{"root": "/gone", "rel_path": "a.jsonl"}\n')
    live = copies("claude")
    refused = _refused(snap.repo, memory_snapshot_session=SESSION)
    assert refused.row == memory_seat.SESSION_ROW and str(path) in refused.problem
    _nothing_written(snap, live)


def _nothing_written(snap, live: dict[str, str], harness_name: str = "claude") -> None:
    assert runs_of(snap) == [] and copies(harness_name) == live


def test_a_session_the_cut_list_holds_no_entry_for_is_refused(homes, snap, harness):
    live = copies("claude")
    refused = _refused(snap.repo, memory_snapshot_session=LATER)
    assert refused.row == memory_seat.SESSION_ROW
    assert f"holds no claude entry for session {LATER}" in refused.problem
    # The session is Claude Code's: a Codex launch finds no entry of its own for it.
    refused = _refused(snap.repo, "x2", memory_snapshot_session=SESSION, harness="codex")
    assert f"holds no codex entry for session {SESSION}" in refused.problem
    _nothing_written(snap, live)


def test_a_file_changed_since_the_snapshot_is_refused_by_name(homes, snap, harness):
    [hit] = sessions.find("claude", SESSION).hits
    path = Path(hit.source.path)
    path.write_bytes(b"x" * path.stat().st_size)
    live = copies("claude")

    refused = _refused(snap.repo, memory_snapshot_session=SESSION)

    assert refused.row == memory_seat.SESSION_ROW
    assert str(path) in refused.problem and "changed since it was listed" in refused.problem
    _nothing_written(snap, live)


def test_a_harness_the_launcher_cant_resume_is_refused(homes, snap, harness, monkeypatch):
    rollout = T.CodexRollout(sessions.root("codex"), thread_id=THREAD, start=START,
                             cwd=str(snap.repo))
    rollout.user(f"{BEFORE} in a thread")
    rollout.write()
    p7 = snapshot.add(snapshot.Ask(name="p7", at=AT, repo_dirs=(str(snap.repo),))).path
    live = copies("codex")
    # Only turns' Codex host resumes a Codex thread, and here it can't start.
    monkeypatch.setattr(presets, "codex_host", lambda: None)

    refused = _refused(snap.repo, memory_snapshot="p7", memory_snapshot_session=THREAD,
                       harness="codex")

    assert refused.row == memory_seat.SESSION_ROW
    assert "can't resume a codex session here" in refused.problem
    assert "only turns' Codex host resumes" in refused.problem
    assert copies("codex") == live
    assert os.listdir(p7 / snapshot.RUNS_DIR) == []


def test_a_codex_seat_is_refused_with_turns_reason_where_its_host_doesnt_run(
        homes, snap, harness, monkeypatch):
    session = _held_session("codex", sessions.root("codex"), snap.repo)
    p7 = snapshot.add(snapshot.Ask(name="p7", at=AT, repo_dirs=(str(snap.repo),))).path
    codex_seat_refused(monkeypatch, request(
        snap.repo, "x1", memory_snapshot="p7", memory_snapshot_session=session,
        harness="codex"), p7 / snapshot.RUNS_DIR)


@pytest.mark.parametrize("how", ["missing", "too-old"])
def test_a_sessions_missing_or_too_old_is_refused_with_its_fix(
        homes, snap, harness, monkeypatch, how):
    real = modules.load

    def load(name, **kwargs):
        # memory reads past sessions through sessions too: only the launcher's own ask,
        # for the copy's interface, meets a sessions without it.
        if name != "sessions" or kwargs.get("interface") != memory_seat.SESSIONS_INTERFACE:
            return real(name, **kwargs)
        if how == "missing":
            return SimpleNamespace(ok=False, api=None, state="absent", reason="")
        return SimpleNamespace(ok=True, api=SimpleNamespace(), state="present", reason="")

    monkeypatch.setattr(modules, "load", load)
    live = copies("claude")
    refused = _refused(snap.repo, memory_snapshot_session=SESSION)
    assert refused.row == memory_seat.SESSION_ROW and "interface 19" in refused.problem
    assert "upgrade moxi-sessions" in refused.hint
    _nothing_written(snap, live)


def test_the_row_set_without_memory_snapshot_is_refused(homes, snap, harness):
    live = copies("claude")
    refused = _refused(snap.repo, memory_snapshot=None, memory_snapshot_session=SESSION)
    assert refused.problem == "memory_snapshot_session needs memory_snapshot"
    _nothing_written(snap, live)


def test_a_fork_child_of_the_seat_starts_as_it_always_does(homes, snap, recorded, harness):
    launch(snap.repo, "outer", memory_snapshot_session=SESSION)
    [outer] = recorded
    new = row("outer").session_id
    made = copies("claude")

    api.launch(api.ReplayRequest(row("outer"), fork_of=new, request_id="kid", actor="ann"),
               env=outer["env"])

    kid = recorded[1]
    assert row("kid").values[memory_seat.SESSION_ROW] == ""
    assert kid["argv"][kid["argv"].index("--resume") + 1] == new
    assert "--fork-session" in kid["argv"] and kid["cwd"] == outer["cwd"]
    assert copies("claude") == made


@pytest.mark.skipif(WINDOWS, reason="the folder is reached through a symbolic link, which "
                                    "Windows makes only with a privilege")
def test_the_copy_is_asked_for_the_seat_dir_as_the_harness_sees_it(
        tmp_path, monkeypatch):
    real = tmp_path / "real place" / "work dir"
    real.mkdir(parents=True)
    (tmp_path / "linked").symlink_to(tmp_path / "real place")
    asked = []

    def copy_cut_session(cut_list, session, *, work_dir, env):
        asked.append((cut_list, session, work_dir, env))
        return "0190b000-0000-7000-8000-00000000c0ff"

    monkeypatch.setattr(memory_seat, "sessions_api",
                        lambda: SimpleNamespace(copy_cut_session=copy_cut_session))
    seat = memory_seat.Seat(name="p5", snapshot="p5", work_dir="/live",
                            seat_dir=str(tmp_path / "linked" / "work dir"), run_dir="/run",
                            copy_of=SESSION, cut_list="/snap/cut-list.jsonl")
    env = {"CLAUDE_CONFIG_DIR": "/accounts/other"}
    got = memory_seat.copy_session(seat, env=env)
    assert got.copy_id == "0190b000-0000-7000-8000-00000000c0ff"
    assert asked == [("/snap/cut-list.jsonl", SESSION, str(real), env)]

    def refuse(cut_list, session, *, work_dir, env):
        raise ValueError("/x/a.jsonl: changed since the snapshot")

    monkeypatch.setattr(memory_seat, "sessions_api",
                        lambda: SimpleNamespace(copy_cut_session=refuse))
    with pytest.raises(memory_seat.SeatRefused) as caught:
        memory_seat.copy_session(seat, env=env)
    assert "/x/a.jsonl: changed since the snapshot" in caught.value.problem


# -- the guard's line ---------------------------------------------------------------------

def test_a_seat_on_a_harness_the_guard_reads_in_part_says_so_in_one_line(
        snap, recorded, harness):
    shown = api.preview(request(snap.repo, harness="codex"))
    lines = [w for w in shown.warnings if w.startswith("memory snapshot:")]
    assert len(lines) == 1 and "shell and apply_patch" in lines[0]
    got = launch(snap.repo, "r1", harness="codex")
    assert [w for w in got.warnings if w.startswith("memory snapshot:")] == lines
    whole = api.preview(request(snap.repo))
    assert not [w for w in whole.warnings if w.startswith("memory snapshot:")]
