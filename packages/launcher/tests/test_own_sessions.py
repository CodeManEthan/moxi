"""Interface 9's `own_sessions`: the session ids of the launch a process runs in, read from
the launch log by its request stamp, and of every run of its queued job."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from moxi import modules
from moxi import store as core_store

from moxi_launcher import api, queue_store, store

V1_DUMP = Path(__file__).with_name("launcher_v1.sql")
AT = "2026-12-01T10:00:00.000000Z"


@pytest.fixture
def conn():
    """The launch log `own_sessions` reads, at the launcher's own path."""
    conn = store.connect()
    yield conn
    conn.close()


def launched(conn, request_id: str, session_id: str, **more) -> None:
    store.insert(conn, request_id=request_id, by="alice", harness="claude",
                 target="headless", cwd="/work", values={"model": "opus"},
                 argv=["claude"], env={}, posture="operator", session_id=session_id,
                 **more)
    store.set_state(conn, request_id, "started")


def stamped(request_id: str) -> dict[str, str]:
    return {api.REQUEST_ENV: request_id}


# -- nothing to read -----------------------------------------------------------------------


@pytest.mark.parametrize("env", [{}, {"MOXI_LAUNCHER_REQUEST": ""},
                                 {"MOXI_LAUNCHER_REQUEST": "  "}],
                         ids=["no-stamp", "blank", "spaces"])
def test_no_stamp_or_a_blank_one_gives_an_empty_set(conn, env):
    launched(conn, "r1", "session-1")
    assert api.own_sessions(env) == frozenset()


def test_an_unknown_request_id_gives_an_empty_set(conn):
    launched(conn, "r1", "session-1")
    assert api.own_sessions(stamped("nobody")) == frozenset()


def test_no_launch_log_gives_an_empty_set_and_makes_none():
    assert not store.path().exists()
    assert api.own_sessions(stamped("r1")) == frozenset()
    assert not store.path().exists()


def test_with_no_mapping_given_it_reads_this_processs_stamp(conn, monkeypatch):
    launched(conn, "r1", "session-1")
    monkeypatch.setenv("MOXI_LAUNCHER_REQUEST", "r1")
    assert api.own_sessions() == {"session-1"}
    monkeypatch.delenv("MOXI_LAUNCHER_REQUEST")
    assert api.own_sessions() == frozenset()


# -- one launch ----------------------------------------------------------------------------


def test_a_claude_launch_gives_its_minted_id(conn):
    launched(conn, "r1", "session-1")
    launched(conn, "other", "session-other")
    assert api.own_sessions(stamped("r1")) == {"session-1"}


def test_an_id_learned_after_a_clear_is_given_beside_the_minted_one(conn):
    launched(conn, "r1", "session-1")
    store.learn_session(conn, "r1", "session-after-clear", "clear")
    assert api.own_sessions(stamped("r1")) == {"session-1", "session-after-clear"}


def test_a_resume_gives_the_id_it_resumed(conn):
    launched(conn, "first", "session-1")
    launched(conn, "resumed", "session-1", resume_of="first")
    assert api.own_sessions(stamped("resumed")) == {"session-1"}
    assert api.own_sessions(stamped("first")) == {"session-1"}


# -- a queued job --------------------------------------------------------------------------


def queued(conn, job_id: str, runs: list[str]) -> None:
    job = queue_store.add(conn, job_id=job_id, by="queue", work="build", harness="claude",
                          chain=job_id, notify="lead", cwd=f"/work/{job_id}",
                          brief="Build it.", settings={}, at=AT)
    queue_store.update(conn, job.seq, state="running", request_id=runs[-1],
                       runs=[{"request_id": rid, "started_at": AT} for rid in runs], at=AT)


def test_each_run_of_a_queued_job_gives_every_runs_ids(conn):
    launched(conn, "q1", "session-q1")
    launched(conn, "q2", "session-q2")
    store.learn_session(conn, "q2", "session-q2-clear", "clear")
    launched(conn, "other", "session-other")
    queued(conn, "job-a", ["q1", "q2"])
    queued(conn, "job-b", ["other"])
    both = {"session-q1", "session-q2", "session-q2-clear"}
    assert api.own_sessions(stamped("q1")) == both
    assert api.own_sessions(stamped("q2")) == both
    assert api.own_sessions(stamped("other")) == {"session-other"}


# -- a launch log that can't be read -------------------------------------------------------


def test_a_log_held_past_the_wait_raises_busy():
    """A version 1 log needs its schema step, which waits for the write lock."""
    path = store.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    held_conn = sqlite3.connect(path, isolation_level=None)
    held_conn.execute("PRAGMA journal_mode = WAL")
    held_conn.executescript(V1_DUMP.read_text())
    held_conn.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(api.Busy):
            api.own_sessions(stamped("r1"), timeout_s=0.05)
    finally:
        held_conn.execute("ROLLBACK")
        held_conn.close()


def test_a_log_a_newer_launcher_wrote_is_refused_not_read(conn):
    launched(conn, "r1", "session-1")
    conn.execute(f"PRAGMA user_version = {len(store.STEPS) + 1}")
    with pytest.raises(core_store.StoreTooNew):
        api.own_sessions(stamped("r1"))


# -- the interface -------------------------------------------------------------------------


def test_own_sessions_is_on_interface_9(conn):
    launched(conn, "r1", "session-1")
    modules.reset()
    try:
        found = modules.load("launcher", interface=9)
        assert found.state == modules.PRESENT, found.reason
        assert found.api.own_sessions(stamped("r1")) == {"session-1"}
    finally:
        modules.reset()
    assert "own_sessions" in api.__all__
