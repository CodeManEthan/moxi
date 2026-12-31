"""The waiter: a headless launch's harness runs as the child of a detached launcher
process, which records the harness on the row (so the row's pid is the harness's, as
before), keeps its own pid in the row's values, and writes the run's end; the tree ender
ends the harness and never the waiter; and Claude's `max_budget_usd` row, offered in its
headless mode only."""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
from pathlib import Path

import pytest
from moxi import exit as exits
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for

import launcher_fake_turns as fake_turns
from moxi_launcher import api, catalog, live, queue, store, targets, waiter
from moxi_launcher.api import LaunchRequest

REAL_UNDER_WAITER = targets._under_waiter
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="the fake harness is a script "
                                                          "run by its #! line")
BRIEF = "Do the thing."


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def conn(tmp_path):
    db = tmp_path / "launcher.db"
    db_conn = store.connect(db)
    store.insert(db_conn, request_id="r1", by="ann", harness="codex", target="headless",
                 cwd=str(tmp_path), values={"x": 1}, argv=["claude"], env={}, posture="")
    yield db_conn
    db_conn.close()


def child(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def events(conn, kind=waiter.ENDED):
    return [e for e in store.events(conn, "r1") if e.kind == kind]


def kept_codes_at_spawn(monkeypatch):
    """Wrap `targets._spawn` and record, right after the harness spawn returns, the
    kept codes `proc._codes` holds for its pid and how many the table held."""
    real = targets._spawn
    found: dict[str, object] = {"kept": None, "held": None}

    def spawn(argv, *args, **kwargs):
        pid = real(argv, *args, **kwargs)
        with proc._detached_guard:
            found["kept"] = [code for kept, code in proc._codes if kept == pid]
            found["held"] = len(proc._codes)
        return pid

    monkeypatch.setattr(targets, "_spawn", spawn)
    return found


def kept_said(found) -> str:
    return f"kept_at_start={found['kept']} codes_held={found['held']}"


def test_the_waiter_records_the_harness_and_itself_and_writes_the_end(
        conn, tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    log = tmp_path / "r1.log"
    harness: proc.ProcId | None = None
    kept = kept_codes_at_spawn(monkeypatch)
    try:
        started_at = time.monotonic()
        code = waiter.run("r1", db=str(db), log=str(log), cwd=str(tmp_path),
                          command=child("import os; print('ran', os.getcwd()); raise "
                                        "SystemExit(3)"))
        seconds = time.monotonic() - started_at
        assert code == exits.OK
        row = store.get(conn, "r1")
        if row.pid is not None and row.pid_started is not None:
            harness = proc.ProcId(int(row.pid), float(row.pid_started))
        elif row.pid is not None:
            harness = proc.identity(row.pid)
        harness_alive = harness is not None and proc.alive(harness)
        log_text = log.read_text()
        ran_written = f"ran {tmp_path}" in log_text
        said = (f"pid={row.pid} pid_started={row.pid_started} "
                f"seconds={seconds:.3f} harness_alive={harness_alive} "
                f"ran_written={ran_written} {kept_said(kept)}")
        assert row.state == "started" and row.pid not in (None, os.getpid())
        assert row.pid_started is not None
        assert row.values["waiter"]["pid"] == os.getpid() and row.values["x"] == 1
        [ended] = events(conn)
        assert (ended.detail["status"], ended.detail["signal"]) == (3, None), said
        assert ended.detail["at"]
        assert ran_written
    finally:
        if harness is not None and proc.alive(harness):
            proc.end_tree(harness)


def test_a_harness_the_waiter_cannot_start_ends_the_row_spawn_failed(conn, tmp_path):
    code = waiter.run("r1", db=str(tmp_path / "launcher.db"), log=str(tmp_path / "r1.log"),
                      cwd=str(tmp_path), command=[str(tmp_path / "no-such-harness")])
    assert code == exits.ERROR
    row = store.get(conn, "r1")
    assert (row.state, row.reason) == ("failed", targets.SPAWN_FAILED)
    assert not events(conn)


def test_the_tree_ender_ends_the_harness_and_the_waiter_writes_the_end(conn, tmp_path):
    """The tree starts at the row's pid, the harness; the waiter is its parent, outside the
    tree, so it lives on and writes the end."""
    done = []
    runner = threading.Thread(target=lambda: done.append(waiter.run(
        "r1", db=str(tmp_path / "launcher.db"), log=str(tmp_path / "r1.log"),
        cwd=str(tmp_path), command=child("import time; time.sleep(60)"))))
    runner.start()
    try:
        wait_for(lambda: store.get(conn, "r1").state == "started", timeout=30)
        row = store.get(conn, "r1")
        assert live.alive(row)
        proc.end_tree(proc.ProcId(row.pid, row.pid_started))
        wait_for(lambda: bool(done), timeout=30)
    finally:
        runner.join(timeout=30)
    assert done == [exits.OK]
    [event] = events(conn)
    # Here the tree ender runs in the waiter's own process and reaps the harness first,
    # so how it ended is lost; a waiter of its own reads the signal (below).
    assert event.detail["at"]
    assert not live.alive(store.get(conn, "r1"))


def test_an_ended_detail_reads_a_signal_on_posix():
    if os.name == "nt":
        assert waiter.ended_detail(-15) == {"status": -15, "signal": None}
    else:
        assert waiter.ended_detail(-15) == {"status": None, "signal": 15}
    assert waiter.ended_detail(0) == {"status": 0, "signal": None}


# -- a headless launch under the real waiter -------------------------------------------------


SLEEPER = """#!/bin/sh
exec {python} -c "import time; print('slept'); time.sleep(60)"
"""


@POSIX
def test_a_headless_launch_runs_under_its_waiter_and_its_row_is_the_harness(
        tmp_path, monkeypatch):
    monkeypatch.setattr(targets, "_under_waiter", REAL_UNDER_WAITER)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "claude"
    fake.write_text(SLEEPER.format(python=sys.executable))
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    work = tmp_path / "work"
    work.mkdir()
    result = api.launch(LaunchRequest(
        typed={"harness": "claude", "target": "headless", "brief": BRIEF},
        cwd=str(work), request_id="r1", actor="ann"))
    assert (result.state, result.exit_code) == ("started", exits.OK)
    conn = store.connect()
    try:
        row = store.get(conn, "r1")
        harness = proc.identity(row.pid)
        assert row.pid == result.pid and harness is not None
        wait_for(lambda: "time.sleep(60)" in " ".join(harness_cmdline(row.pid)),
                 timeout=10)
        held = row.values["waiter"]
        assert held["pid"] not in (row.pid, os.getpid())
        assert proc.alive(proc.ProcId(held["pid"], held["started"]))
        assert [r.request_id for r in api.running()] == ["r1"]
        assert queue.end_tree(row) == "ended"
        wait_for(lambda: events(conn), timeout=30)
        [event] = events(conn)
        assert event.detail["signal"] in (signal.SIGTERM, signal.SIGKILL)
        wait_for(lambda: not proc.alive(proc.ProcId(held["pid"], held["started"])),
                 timeout=30)
        assert api.running() == ()
    finally:
        conn.close()


def harness_cmdline(pid: int) -> list[str]:
    import psutil

    return psutil.Process(pid).cmdline()


# -- Claude's dollar stop ------------------------------------------------------------------


def test_max_budget_usd_is_a_claude_row_of_its_headless_mode_only(tmp_path):
    row = catalog.row("claude", "max_budget_usd")
    assert set(row.modes) == {"print"} and row.type == "float"
    assert catalog.row("codex", "max_budget_usd") is None
    work = tmp_path / "work"
    work.mkdir()
    headless = api.preview(LaunchRequest(
        typed={"harness": "claude", "target": "headless", "brief": BRIEF,
               "max_budget_usd": 2.5}, cwd=str(work), request_id="r1"))
    at = list(headless.argv).index("--max-budget-usd")
    assert headless.argv[at + 1] == "2.5"
    plain = api.preview(LaunchRequest(typed={"harness": "claude", "target": "headless",
                                             "brief": BRIEF}, cwd=str(work),
                                      request_id="r2"))
    assert "--max-budget-usd" not in plain.argv
    with pytest.raises(catalog.Refused):
        api.preview(LaunchRequest(typed={"harness": "claude", "max_budget_usd": 2.5},
                                  cwd=str(work), request_id="r3"))


def test_the_waiter_command_carries_the_harness_argv_as_one_word(tmp_path):
    words = waiter.argv("r1", db=tmp_path / "d.db", log=tmp_path / "r1.log", cwd="/w",
                        command=["codex", "exec", "--", "a b"])
    assert words[1:4] == ["launcher", "wait", "r1"]
    assert words[-2:] == ["--argv", '["codex", "exec", "--", "a b"]']
    assert Path(words[0]).name.startswith("moxi")


# -- the wall-clock bound -------------------------------------------------------------------


def bounded_conn(tmp_path, bound):
    db_conn = store.connect(tmp_path / "launcher.db")
    store.insert(db_conn, request_id="r1", by="ann", harness="codex", target="headless",
                 cwd=str(tmp_path), values={waiter.BOUND: bound} if bound else {},
                 argv=["codex"], env={}, posture="")
    return db_conn


FAMILY = ("import os, subprocess, sys, time\n"
          "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
          "open(sys.argv[1] + '.part', 'w').write(str(kid.pid))\n"
          "os.replace(sys.argv[1] + '.part', sys.argv[1])\n"
          "time.sleep(120)\n")


def family_whole(kid_file: Path):
    """The watch that holds the waiter's first bound check until FAMILY has written its
    child's pid, or its harness has ended: on Linux a harness's start time reads up to a
    second early (the boot time is kept in whole seconds), so a 1 s bound can otherwise
    end it before its child is started."""
    def watch(row) -> None:
        if row.pid_started is None:
            return  # no start time, no bound: the cause's assertion names the end
        harness = proc.ProcId(int(row.pid), float(row.pid_started))
        wait_for(lambda: kid_file.exists() or not proc.alive(harness), timeout=PROC_WAIT_S,
                 what=f"the child's pid in {kid_file}")

    return lambda conn, request_id: watch


def test_a_run_past_its_bound_is_ended_tree_and_all_and_its_end_written(
        tmp_path, monkeypatch):
    """The waiter ends the harness and the child it started at the bound, lives on, and
    writes the end with its cause; on every system."""
    conn = bounded_conn(tmp_path, 1)
    kid_file = tmp_path / "kid.pid"
    harness: proc.ProcId | None = None
    kept = kept_codes_at_spawn(monkeypatch)
    try:
        started_at = time.monotonic()
        code = waiter.run("r1", db=str(tmp_path / "launcher.db"), log=str(tmp_path / "r1.log"),
                          cwd=str(tmp_path),
                          command=[sys.executable, "-c", FAMILY, str(kid_file)],
                          watch=family_whole(kid_file))
        seconds = time.monotonic() - started_at
        assert code == exits.OK
        [ended] = events(conn)
        row = store.get(conn, "r1")
        if row.pid is not None and row.pid_started is not None:
            harness = proc.ProcId(int(row.pid), float(row.pid_started))
        elif row.pid is not None:
            harness = proc.identity(row.pid)
        harness_alive = harness is not None and proc.alive(harness)
        kid_written = kid_file.exists()
        said = (ended.detail, (tmp_path / "r1.log").read_text(errors="replace")[-2000:],
                f"pid={row.pid} pid_started={row.pid_started} "
                f"seconds={seconds:.3f} harness_alive={harness_alive} "
                f"kid_pid_written={kid_written} {kept_said(kept)}")
        assert (ended.detail.get("cause"), ended.detail.get("bound_s"),
                ended.detail.get("by")) == (waiter.WALL_CLOCK, 1, waiter.WAITER), said
        if os.name != "nt":
            assert ended.detail["signal"] == signal.SIGTERM
        assert not live.alive(store.get(conn, "r1"))
        assert kid_written, said
        kid = proc.identity(int(kid_file.read_text()))
        wait_for(lambda: kid is None or not proc.alive(kid), timeout=30)
    finally:
        if harness is not None and proc.alive(harness):
            proc.end_tree(harness)
        conn.close()


@pytest.mark.parametrize("bound", [60, None])
def test_a_run_under_its_bound_and_a_launch_with_none_are_not_touched(
        tmp_path, bound, monkeypatch):
    conn = bounded_conn(tmp_path, bound)
    kept = kept_codes_at_spawn(monkeypatch)
    try:
        started_at = time.monotonic()
        code = waiter.run("r1", db=str(tmp_path / "launcher.db"),
                          log=str(tmp_path / "r1.log"), cwd=str(tmp_path),
                          command=child("raise SystemExit(0)"))
        seconds = time.monotonic() - started_at
        assert code == exits.OK
        [ended] = events(conn)
        row = store.get(conn, "r1")
        said = (f"pid={row.pid} pid_started={row.pid_started} "
                f"seconds={seconds:.3f} {kept_said(kept)}")
        assert ended.detail["status"] == 0 and "cause" not in ended.detail, said
    finally:
        conn.close()


def test_the_bound_goes_in_a_fresh_launchs_values_and_never_a_replays():
    from types import SimpleNamespace

    resolved = SimpleNamespace(sources={}, model_pin=None, children=())
    fresh = api._recorded(LaunchRequest(wall_clock_s=900), resolved, {"cwd": "x"})
    assert fresh[waiter.BOUND] == 900
    assert waiter.BOUND not in api._recorded(LaunchRequest(), resolved, {"cwd": "x"})
    replay = SimpleNamespace(replay=True, stamps={}, fork_of=None)
    assert waiter.BOUND not in api._recorded(replay, resolved,
                                             {"cwd": "x", waiter.BOUND: 900})


def test_past_bound_reads_the_harness_start_and_the_bound():
    from types import SimpleNamespace

    row = SimpleNamespace(values={waiter.BOUND: 60}, pid_started=1000.0)
    assert not waiter.past_bound(row, now=1059.0)
    assert waiter.past_bound(row, now=1060.0)
    assert not waiter.past_bound(SimpleNamespace(values={}, pid_started=1000.0), now=9e9)
    assert not waiter.past_bound(SimpleNamespace(values={waiter.BOUND: 60},
                                                 pid_started=None), now=9e9)


# -- the watch a queued run's waiter calls ------------------------------------------------


def test_the_waiter_calls_its_watch_with_the_row_while_the_harness_runs(conn, tmp_path):
    made, seen = [], []

    def watch(db_conn, request_id):
        made.append(request_id)

        def call(row):
            seen.append((row.request_id, live.alive(row)))
            # Signalled once: on Windows a second kill of a process that is ending is
            # refused (access denied), where POSIX takes it.
            if len(seen) == 1:
                os.kill(row.pid, signal.SIGTERM)
        return call

    code = waiter.run("r1", db=str(tmp_path / "launcher.db"), log=str(tmp_path / "r1.log"),
                      cwd=str(tmp_path), command=child("import time; time.sleep(60)"),
                      watch=watch)
    assert code == exits.OK
    assert made == ["r1"]
    assert seen[0] == ("r1", True)
    assert len(events(conn)) == 1


def test_the_waiter_calls_at_end_once_before_writing_ended(conn):
    calls = []

    class Watch:
        def __call__(self, _row):
            calls.append("watch")

        def at_end(self):
            assert events(conn) == []
            calls.append("at-end")

    waiter.follow(conn, "r1", 4242, status=lambda _pid: 0, watch=Watch())
    assert calls == ["watch", "at-end"]
    assert len(events(conn)) == 1


def test_an_at_end_error_still_leaves_ended_written(conn):
    calls = []

    class Watch:
        def __call__(self, _row):
            pass

        def at_end(self):
            calls.append("at-end")
            raise RuntimeError("broken end watch")

    waiter.follow(conn, "r1", 4242, status=lambda _pid: 0, watch=Watch())
    assert calls == ["at-end"]
    assert len(events(conn)) == 1


def test_the_wait_verb_gives_each_waiter_the_queue_s_watch(tmp_path, monkeypatch):
    """`moxi launcher wait` hands a headless waiter and a slot's waiter the watch
    `wrapup.watch` makes, under the queue's lock beside the launch log."""
    import argparse

    from moxi_launcher import cli, tick, wrapup

    made, given = [], {}
    monkeypatch.setattr(wrapup, "watch", lambda conn, rid, *, lock, slot=False: made.append(
        (conn, rid, lock, slot)) or "the watch")
    monkeypatch.setattr(waiter, "run", lambda rid, **kw: given.update(headless=kw) or 0)
    monkeypatch.setattr(tick, "follow_slot", lambda rid, **kw: given.update(slot=kw) or 0)
    db = tmp_path / "launcher.db"
    base = dict(request_id="r1", db=str(db), log=str(tmp_path / "r1.log"),
                cwd=str(tmp_path), argv='["harness"]')
    assert cli._wait(argparse.Namespace(**base, slot=False), "moxi launcher") == 0
    assert cli._wait(argparse.Namespace(**base, slot=True), "moxi launcher") == 0
    assert given["headless"]["watch"]("c", "r1") == "the watch"
    assert given["slot"]["watch"]("c", "r1") == "the watch"
    lock = tmp_path / tick.LOCK_NAME
    assert made == [("c", "r1", lock, False), ("c", "r1", lock, True)]


# -- an end written while the launch log is busy ------------------------------------------


def hold_log(db: Path):
    """Another process's hold of the launch log's write lock: an open `BEGIN
    IMMEDIATE`, let go with `rollback()`."""
    import sqlite3

    lock_conn = sqlite3.connect(str(db), timeout=10, isolation_level=None)
    lock_conn.execute("BEGIN IMMEDIATE")
    return lock_conn


class Tries:
    """The waiter's pause between two tries of a write the log is busy for: `on_pause`
    runs at each, and `clock` is the waiter's, moved on by `step_s` at each read."""

    def __init__(self, monkeypatch, on_pause=None, *, step_s: float = 0.0):
        self.pauses: list[float] = []
        self.on_pause = on_pause
        self.now = 0.0
        self.step_s = step_s
        monkeypatch.setattr(waiter, "_pause", self.pause)
        monkeypatch.setattr(waiter, "_monotonic", self.clock)

    def pause(self, seconds: float) -> None:
        self.pauses.append(seconds)
        if self.on_pause is not None:
            self.on_pause(len(self.pauses))

    def clock(self) -> float:
        self.now += self.step_s
        return self.now


def quick_connect(monkeypatch, timeout: float = 0.05):
    """`store.connect` with a busy timeout of `timeout`, for every connection the waiter
    opens, so a held lock is met at once."""
    real = store.connect
    monkeypatch.setattr(store, "connect",
                        lambda db=None, **kw: real(db, **{**kw, "timeout": timeout}))


def test_an_end_the_log_is_busy_for_is_written_once_the_lock_is_let_go(tmp_path,
                                                                       monkeypatch):
    """The lock is held past the connection's busy timeout and let go at the waiter's
    second pause: one `ended`, the harness's status, and the time the run ended, not the
    time the write came through."""
    db = tmp_path / "launcher.db"
    conn = store.connect(db, timeout=0.05)
    store.insert(conn, request_id="r1", by="ann", harness="codex", target="headless",
                 cwd=str(tmp_path), values={}, argv=["codex"], env={}, posture="")
    lock_conn = hold_log(db)
    let_go: list[str] = []

    def on_pause(count: int) -> None:
        if count == 2:
            let_go.append(store.now())
            lock_conn.rollback()

    tries = Tries(monkeypatch, on_pause)
    try:
        before = store.now()
        detail = waiter.follow(conn, "r1", 4242, status=lambda _pid: 3)
        [ended] = events(conn)
    finally:
        lock_conn.close()
        conn.close()
    assert len(tries.pauses) == 2 and let_go
    assert (ended.detail["status"], ended.detail["signal"]) == (3, None)
    assert before <= ended.detail["at"] < let_go[0]
    assert ended.detail == detail


def test_an_end_another_wrote_during_the_wait_is_not_written_twice(conn, tmp_path,
                                                                   monkeypatch):
    db = tmp_path / "launcher.db"
    waiter_conn = store.connect(db, timeout=0.05)
    lock_conn = hold_log(db)

    def on_pause(_count: int) -> None:
        lock_conn.rollback()
        store.add_event(conn, waiter.ENDED, {"status": None, "signal": None, "by": "tick",
                                             "at": store.now()}, request_id="r1")

    Tries(monkeypatch, on_pause)
    try:
        detail = waiter.follow(waiter_conn, "r1", 4242, status=lambda _pid: 0)
    finally:
        lock_conn.close()
        waiter_conn.close()
    [ended] = events(conn)
    assert ended.detail["by"] == "tick" and detail == ended.detail


def test_a_connection_that_cant_be_used_is_left_for_a_fresh_one(conn, tmp_path,
                                                                monkeypatch):
    db = tmp_path / "launcher.db"
    waiter_conn = store.connect(db, timeout=0.05)
    lock_conn = hold_log(db)
    opened = []

    def reopen():
        opened.append(True)
        return store.connect(db)

    def on_pause(_count: int) -> None:
        waiter_conn.close()
        lock_conn.rollback()

    Tries(monkeypatch, on_pause)
    try:
        waiter.follow(waiter_conn, "r1", 4242, status=lambda _pid: 0, reopen=reopen)
    finally:
        lock_conn.close()
    assert opened == [True]
    assert len(events(conn)) == 1


def test_an_end_the_log_stays_busy_for_past_the_bound_is_said_in_one_line(
        conn, tmp_path, monkeypatch, capsys):
    """Past `END_WRITE_S` the waiter says in its run log what it could not write, in one
    line, writes no end, and exits `UNWRITTEN`; no traceback."""
    db = tmp_path / "launcher.db"
    quick_connect(monkeypatch)
    held = []

    def take_lock(_conn, _rid):
        def watch(_row):
            if not held:
                held.append(hold_log(db))
        return watch

    tries = Tries(monkeypatch, step_s=waiter.END_WRITE_S / 4)
    try:
        code = waiter.run("r1", db=str(db), log=str(tmp_path / "r1.log"), cwd=str(tmp_path),
                          command=child("raise SystemExit(3)"), watch=take_lock)
    finally:
        for lock_conn in held:
            lock_conn.rollback()
            lock_conn.close()
    out = capsys.readouterr()
    said = [line for line in (out.out + out.err).splitlines() if line.strip()]
    assert code == waiter.UNWRITTEN and code != exits.OK
    assert held and tries.pauses
    assert len(said) == 1 and "r1" in said[0] and "not written" in said[0], said
    assert "status 3" in said[0], said
    assert "Traceback" not in out.err
    assert not events(conn)


def test_only_a_busy_log_is_tried_again(conn, monkeypatch):
    import sqlite3

    tries = Tries(monkeypatch)
    calls = []

    def full(*_args, **_kwargs):
        calls.append(True)
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(store, "add_event", full)
    with pytest.raises(sqlite3.OperationalError, match="disk is full"):
        waiter.follow(conn, "r1", 4242, status=lambda _pid: 0)
    assert calls == [True] and tries.pauses == []


def test_a_harness_the_waiter_cannot_start_is_written_failed_after_a_busy_log(
        conn, tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    quick_connect(monkeypatch)
    held = []
    let_go: list[str] = []

    def plan(*_args, **_kwargs):
        held.append(hold_log(db))
        raise jobcap.Refused("no such harness")

    def on_pause(count: int) -> None:
        if count == 2:
            let_go.append(store.now())
            held[0].rollback()

    from moxi_launcher import jobcap

    monkeypatch.setattr(jobcap, "plan", plan)
    Tries(monkeypatch, on_pause)
    try:
        code = waiter.run("r1", db=str(db), log=str(tmp_path / "r1.log"), cwd=str(tmp_path),
                          command=["no-such-harness"])
    finally:
        for lock_conn in held:
            lock_conn.close()
    assert code == exits.ERROR and let_go
    row = store.get(conn, "r1")
    assert (row.state, row.reason) == ("failed", targets.SPAWN_FAILED)
    [failed] = events(conn, "start-failed")
    assert "no such harness" in failed.detail["why"]
    assert failed.at < let_go[0] and row.updated_at < let_go[0]


def test_a_run_cut_at_its_bound_is_written_after_a_busy_log(tmp_path, monkeypatch):
    """The wall-clock end: the tree is ended, the log is busy, and the end is written once
    the lock is let go, with its cause."""
    conn = bounded_conn(tmp_path, 1)
    db = tmp_path / "launcher.db"
    quick_connect(monkeypatch)
    real_end = waiter.end_at_bound
    held = []

    def end_then_lock(row, **kw):
        real_end(row, **kw)
        held.append(hold_log(db))

    def on_pause(count: int) -> None:
        if count == 2:
            held[0].rollback()

    monkeypatch.setattr(waiter, "end_at_bound", end_then_lock)
    tries = Tries(monkeypatch, on_pause)
    try:
        code = waiter.run("r1", db=str(db), log=str(tmp_path / "r1.log"), cwd=str(tmp_path),
                          command=child("import time; time.sleep(120)"))
    finally:
        for lock_conn in held:
            lock_conn.close()
    try:
        [ended] = events(conn)
        row = store.get(conn, "r1")
    finally:
        conn.close()
    assert code == exits.OK and len(tries.pauses) == 2
    assert (ended.detail["cause"], ended.detail["by"]) == (waiter.WALL_CLOCK, waiter.WAITER)
    assert not live.alive(row)


def test_a_busy_log_after_the_end_leaves_the_end_written(conn, tmp_path, monkeypatch,
                                                         capsys):
    """The settling after the end meets a busy log: the end stays, the waiter says the
    settling is left to the next tick, and exits as for any run that ended."""
    def after(_conn, _rid, _detail):
        raise store.Busy("the launch log is busy: database is locked")

    code = waiter.run("r1", db=str(tmp_path / "launcher.db"), log=str(tmp_path / "r1.log"),
                      cwd=str(tmp_path), command=child("pass"), after=after)
    out = capsys.readouterr()
    assert code == exits.OK
    assert len(events(conn)) == 1
    assert "next tick" in out.out and "Traceback" not in out.err
