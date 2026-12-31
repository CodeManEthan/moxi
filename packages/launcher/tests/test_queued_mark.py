"""The queue's mark on a launch's row (`waiter.QUEUED`): true on a launch the run queue
made, in a slot, headless and in a terminal, false on every launch by hand; kept by a
resume, a relaunch and a fork, by hand and by a child; and for a row from before the mark,
worked out from its wall-clock bound (`waiter.BOUND`) and written into the new row."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import launcher_fake_turns as fake_turns
import launcher_starts as starts
from launcher_fake_harness import Harness
from moxi_launcher import api, fork, store, targets, waiter
from moxi_launcher.api import LaunchRequest, ReplayRequest

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def no_exec(monkeypatch):
    """The terminal's start stood in for."""
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: None)
    here = os.getcwd()
    yield
    os.chdir(here)


@pytest.fixture
def headless(monkeypatch):
    """The headless target's start stood in for: the row is written before it."""
    monkeypatch.setattr(targets.Headless, "start",
                        lambda self, launch: targets.Started("started", 0))


def row(rid: str) -> store.LaunchRow:
    conn = store.connect(create=False)
    try:
        found = store.get(conn, rid)
    finally:
        conn.close()
    assert found is not None
    return found


def request(work: Path, rid: str = "r1", **given) -> LaunchRequest:
    typed = {"brief": "Start the build.", **given.pop("typed", {})}
    return LaunchRequest(typed=typed, cwd=str(work), request_id=rid, session_id=SID,
                         actor="ann", **given)


def older_row(work: Path, values: dict) -> None:
    """A launch `r1` as a launcher from before the mark wrote it."""
    conn = store.connect()
    try:
        store.insert(conn, request_id="r1", by="ann", harness="claude", target="terminal",
                     cwd=str(work), values={"harness": "claude", "target": "terminal",
                                            "cwd": str(work), **values},
                     argv=["claude"], env={}, posture="", session_id=SID)
        conn.execute("UPDATE launches SET state = 'started' WHERE request_id = 'r1'")
        conn.commit()
    finally:
        conn.close()


def ended(rid: str) -> store.LaunchRow:
    """Launch `rid`'s process is gone, so its session may be resumed."""
    conn = store.connect(create=False)
    try:
        conn.execute("UPDATE launches SET pid = NULL, pid_started = NULL"
                     " WHERE request_id = ?", (rid,))
        conn.commit()
    finally:
        conn.close()
    return row(rid)


# -- a fresh launch ----------------------------------------------------------------------


@pytest.mark.parametrize("queued", [True, False], ids=["queue", "by-hand"])
def test_a_terminal_launch_records_whether_the_queue_made_it(work, harness, no_exec,
                                                             queued):
    api.launch(request(work, queued=queued))
    assert row("r1").values[waiter.QUEUED] is queued


@pytest.mark.parametrize("queued", [True, False], ids=["queue", "by-hand"])
def test_a_headless_launch_records_whether_the_queue_made_it(work, harness, headless,
                                                             queued):
    api.launch(request(work, queued=queued, wall_clock_s=900 if queued else None,
                       typed={"target": "headless"}))
    assert row("r1").values[waiter.QUEUED] is queued


def test_a_launch_by_hand_with_a_wall_clock_bound_is_not_the_queues(work, harness,
                                                                    headless):
    api.launch(request(work, wall_clock_s=900, typed={"target": "headless"}))
    values = row("r1").values
    assert values[waiter.BOUND] == 900 and values[waiter.QUEUED] is False
    assert not waiter.is_queued(values)


# -- a resume, a relaunch and a fork --------------------------------------------------------


@pytest.mark.parametrize("queued", [True, False], ids=["queue", "by-hand"])
def test_a_relaunch_and_a_resume_keep_the_mark_of_the_row_they_come_from(
        work, harness, no_exec, queued):
    api.launch(request(work, queued=queued, wall_clock_s=900 if queued else None))
    api.launch(ReplayRequest(row("r1"), relaunch_of="r1", request_id="r2", actor="ann"))
    api.launch(ReplayRequest(ended("r2"), resume_of="r2", request_id="r3", actor="ann"))
    for rid in ("r2", "r3"):
        values = row(rid).values
        assert values[waiter.QUEUED] is queued
        # A replay drops the bound, so only the mark keeps the queue's launch its own.
        assert waiter.BOUND not in values


@pytest.mark.parametrize("queued", [True, False], ids=["queue", "by-hand"])
def test_a_fork_by_hand_keeps_the_mark_of_the_row_it_comes_from(work, harness, no_exec,
                                                                queued):
    api.launch(request(work, queued=queued))
    fork.fork(SID, request_id="r2", caller_env=dict(os.environ))
    assert row("r2").fork_of == SID
    assert row("r2").values[waiter.QUEUED] is queued


def test_a_fork_by_hand_with_a_wall_clock_bound_keeps_a_by_hand_rows_mark(
        work, harness, headless):
    api.launch(request(work, typed={"target": "headless"}))
    fork.fork(SID, target="headless", request_id="r2", wall_clock_s=600,
              brief="Go on.", caller_env=dict(os.environ))
    values = row("r2").values
    assert values[waiter.BOUND] == 600 and values[waiter.QUEUED] is False


@pytest.mark.parametrize("queued", [True, False], ids=["queue", "by-hand"])
def test_a_childs_fork_keeps_the_mark_of_its_parents_row(work, harness, no_exec, queued):
    api.launch(request(work, queued=queued))
    mark = api.ChildMark(of=SID, name="sub", lifetime="until-report",
                         session_name="sub-lead")
    result, _ = fork.start(SID, request_id="r2", child=mark, brief="Find it.")
    assert result.exit_code == 0
    assert row("r2").child == "sub"
    assert row("r2").values[waiter.QUEUED] is queued


def test_a_queue_reuse_fork_is_the_queues(work, harness, headless):
    parent = request(work, queued=True, stable_prefix=True, typed={"target": "headless"})
    api.launch(parent)
    api.launch(replace(parent, request_id="r2", session_id=None,
                       reuse=api.Reuse(SID, "fork")))
    assert row("r2").fork_of == SID and row("r2").values[waiter.QUEUED] is True


# -- a row from before the mark ---------------------------------------------------------------


@pytest.mark.parametrize(("values", "queued"), [
    ({waiter.BOUND: 3600}, True),
    ({}, False),
], ids=["bound", "no-bound"])
def test_a_replay_of_a_row_from_before_the_mark_works_it_out_from_the_bound(
        work, harness, no_exec, values, queued):
    older_row(work, values)
    assert waiter.QUEUED not in row("r1").values
    assert waiter.is_queued(row("r1").values) is queued
    api.launch(ReplayRequest(ended("r1"), resume_of="r1", request_id="r2", actor="ann"))
    api.launch(ReplayRequest(row("r2"), relaunch_of="r2", request_id="r3", actor="ann"))
    fork.fork(SID, request_id="r4", caller_env=dict(os.environ))
    for rid in ("r2", "r3", "r4"):
        written = row(rid).values
        assert waiter.BOUND not in written or rid == "r4"
        assert written[waiter.QUEUED] is queued


# -- the reading -------------------------------------------------------------------------


@pytest.mark.parametrize(("values", "queued"), [
    ({waiter.QUEUED: True}, True),
    ({waiter.QUEUED: False}, False),
    ({waiter.QUEUED: False, waiter.BOUND: 900}, False),
    ({waiter.QUEUED: True, waiter.BOUND: 900}, True),
    ({waiter.BOUND: 900}, True),
    ({waiter.BOUND: 1.5}, True),
    ({waiter.BOUND: None}, False),
    ({waiter.BOUND: True}, False),
    ({waiter.QUEUED: "yes"}, False),
    ({}, False),
    (None, False),
])
def test_is_queued_reads_the_mark_else_the_bound_as_the_sql_does(tmp_path, values, queued):
    assert waiter.is_queued(values) is queued
    conn = store.connect(tmp_path / "launcher.db")
    try:
        store.insert(conn, request_id="r1", by="ann", harness="codex", target="terminal",
                     cwd=str(tmp_path), values=values or {}, argv=["codex"], env={},
                     posture="")
        [[said]] = conn.execute(f"SELECT {waiter.QUEUED_SQL} FROM launches").fetchall()
    finally:
        conn.close()
    assert bool(said) is queued


def test_a_replay_with_no_row_to_read_is_not_the_queues():
    resolved = SimpleNamespace(sources={}, model_pin=None, children=())
    replay = SimpleNamespace(replay=True, stamps={}, fork_of=None)
    assert api._recorded(replay, resolved, {"cwd": "x"})[waiter.QUEUED] is False
    assert json.dumps(api._recorded(LaunchRequest(), resolved, {"cwd": "x"}))
