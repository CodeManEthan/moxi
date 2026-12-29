"""The launcher's read of what is alive, `moxi_launcher.live`: the page's handlers offer its
two functions under their own names, and it reads a launch log on an install without the UI
shell."""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import textwrap

import pytest
from moxi import proc

from moxi_launcher import api, live, pagehandlers, store, waiter

WITHOUT_UI = textwrap.dedent("""\
    import json
    import os
    import sys

    # As if the UI shell weren't installed.
    sys.modules["moxi_ui"] = None

    from moxi import proc

    import moxi_launcher.live
    from moxi_launcher import store

    def launched(conn, request_id, at, pid=None, started=None):
        store.insert(conn, request_id=request_id, by="alice", harness="claude",
                     target="terminal", cwd="/work", values={"model": "opus"},
                     argv=["claude"], env={}, posture="operator",
                     session_id=f"session-{request_id}", slot=None, at=at)
        facts = {k: v for k, v in (("pid", pid), ("pid_started", started)) if v is not None}
        store.set_state(conn, request_id, "started", **facts)

    me = proc.identity(os.getpid())
    conn = store.connect()
    launched(conn, "running", "2026-01-02T00:00:00.000000Z", me.pid, me.started)
    launched(conn, "reused", "2026-01-01T00:00:00.000000Z", me.pid, me.started - 1000)
    launched(conn, "no-process", "2025-12-31T00:00:00.000000Z")
    store.learn_session(conn, "running", "session-after-clear", "clear")
    found = moxi_launcher.live.live(conn)
    print(json.dumps({
        "alive": {name: moxi_launcher.live.alive(store.get(conn, name))
                  for name in ("running", "reused", "no-process")},
        "live": [[row.request_id, row.newest_session_id] for row in found],
        "loaded": sorted(name for name in sys.modules
                         if name in ("moxi_launcher.page", "moxi_launcher.pagehandlers")
                         or name.startswith("moxi_ui."))}))
""")


def test_the_page_handlers_offer_the_two_functions_of_the_live_module():
    assert pagehandlers.alive is live.alive and pagehandlers.live is live.live
    assert {"alive", "live"} <= set(pagehandlers.__all__)
    assert live.__all__ == ["ENDED", "Looked", "alive", "alive_now", "end_words", "live",
                            "looked"]


def test_what_is_alive_is_read_without_the_ui(tmp_path):
    done = subprocess.run([sys.executable, "-P", "-c", WITHOUT_UI], cwd=tmp_path,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert out["alive"] == {"running": True, "reused": False, "no-process": False}
    assert out["live"] == [["running", "session-after-clear"]]
    assert out["loaded"] == []


@pytest.fixture
def conn(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    yield conn
    conn.close()


def launched(conn, request_id, *, state="started", pid=None, pid_started=None):
    store.insert(conn, request_id=request_id, by="alice", harness="claude",
                 target="terminal", cwd="/work", values={"model": "opus"},
                 argv=["claude"], env={}, posture="operator",
                 session_id=f"session-{request_id}")
    facts = {name: value for name, value in (("pid", pid), ("pid_started", pid_started))
             if value is not None}
    store.set_state(conn, request_id, state, **facts)
    return store.get(conn, request_id)


def test_end_words_say_nothing_while_the_process_runs(conn):
    ident = proc.identity(os.getpid())
    row = launched(conn, "running", pid=ident.pid, pid_started=ident.started)
    assert live.end_words(conn, row) is None


def test_end_words_say_ended_once_the_process_is_gone(conn):
    row = launched(conn, "gone", pid=os.getpid(), pid_started=1.0)
    assert live.end_words(conn, row) == "ended"


@pytest.mark.parametrize(("detail", "words"), [
    ({"status": 0, "signal": None}, "ended, status 0"),
    ({"status": None, "signal": 15}, "ended, signal 15"),
    ({"status": None, "signal": 15, "cause": "wall-clock"},
     "ended, signal 15 at its wall-clock bound"),
    ({"status": None, "signal": None}, "ended"),
])
def test_end_words_read_the_waiters_end(conn, detail, words):
    ident = proc.identity(os.getpid())
    row = launched(conn, "waited", pid=ident.pid, pid_started=ident.started)
    store.add_event(conn, live.ENDED, detail, request_id="waited")
    assert live.end_words(conn, row) == words


def test_end_words_say_nothing_for_a_failed_launch_or_one_with_no_process(conn):
    ident = proc.identity(os.getpid())
    failed = launched(conn, "failed", state="failed", pid=ident.pid,
                      pid_started=ident.started)
    no_process = launched(conn, "no-process")
    assert live.end_words(conn, failed) is None
    assert live.end_words(conn, no_process) is None


def test_the_ended_event_is_the_waiters():
    assert live.ENDED == waiter.ENDED


# -- interface 5's alive ----------------------------------------------------------------


@pytest.fixture
def log_conn():
    """The launch log `api.alive` reads, at the launcher's own path."""
    conn = store.connect()
    yield conn
    conn.close()


def test_alive_answers_none_with_no_launch_log():
    assert not store.path().exists()
    assert api.alive("session-nobody") is None


def test_alive_answers_whether_the_launch_holding_a_session_runs(log_conn):
    ident = proc.identity(os.getpid())
    launched(log_conn, "running", pid=ident.pid, pid_started=ident.started)
    launched(log_conn, "gone", pid=os.getpid(), pid_started=1.0)
    assert api.alive("session-running") is True
    assert api.alive("session-gone") is False
    assert api.alive("session-nobody") is None


def test_alive_follows_a_session_to_the_newest_launch_that_holds_it(log_conn):
    ident = proc.identity(os.getpid())
    launched(log_conn, "first", pid=os.getpid(), pid_started=1.0)
    launched(log_conn, "resumed", pid=ident.pid, pid_started=ident.started)
    log_conn.execute("UPDATE launches SET resume_of = 'first' WHERE request_id = 'resumed'")
    log_conn.commit()
    store.learn_session(log_conn, "resumed", "session-first", "resume")
    store.learn_session(log_conn, "first", "session-after-clear", "clear")
    assert api.alive("session-first") is True
    assert api.alive("session-after-clear") is False


def test_alive_is_on_interface_5():
    from moxi_launcher import module

    assert 5 in module.INTERFACES and "alive" in api.__all__


# -- what a read of the live launches reads ------------------------------------------------


@pytest.fixture
def only_running_process(monkeypatch) -> proc.ProcId:
    """A process table with one process, the same for the listing and each lookup."""
    import psutil

    running = proc.ProcId(100, 1_000.0)
    monkeypatch.setattr(psutil, "pids", lambda: [running.pid])
    monkeypatch.setattr(proc, "identity", lambda pid: running if pid == running.pid else None)
    monkeypatch.setattr(proc, "alive", lambda process: process == running)
    return running


def _with_endpoint(conn, request_id: str, endpoint: str) -> None:
    conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = ?",
                 (endpoint, request_id))


def mixed(conn, me: proc.ProcId) -> None:
    """Live, ended and failed launches; one with an endpoint and no pid, one with no start
    time, one whose endpoint can't be read and one whose endpoint ended."""
    launched(conn, "live-old", pid=me.pid, pid_started=me.started)
    launched(conn, "ended", pid=me.pid + 1, pid_started=1.0)
    launched(conn, "reused", pid=me.pid, pid_started=me.started - 1000)
    launched(conn, "failed", state="failed", pid=me.pid, pid_started=me.started)
    launched(conn, "endpoint")
    _with_endpoint(conn, "endpoint", f"{me.pid}@{me.started:.6f}")
    launched(conn, "endpoint-gone")
    _with_endpoint(conn, "endpoint-gone", f"{me.pid}@1.0")
    launched(conn, "unreadable")
    _with_endpoint(conn, "unreadable", "not an endpoint")
    launched(conn, "no-start", pid=me.pid)
    launched(conn, "no-process")
    launched(conn, "live-new", pid=me.pid, pid_started=me.started)
    store.learn_session(conn, "live-old", "session-after-clear", "clear")


def live_as_read_whole(conn) -> list[store.LaunchRow]:
    """The live launches as a read of every whole row finds them, newest first: each not
    `failed` and of no command that records a process or an endpoint, alive by
    `live.alive`, with the session id it was last known by."""
    found = []
    for row in store.log(conn):
        if row.harness == "command" or row.state == "failed" \
                or (row.pid is None and row.endpoint is None) or not live.alive(row):
            continue
        known = store.session_ids(conn, row.request_id)
        found.append(dataclasses.replace(row, newest_session_id=known[-1][0] if known
                                         else row.session_id))
    return found


def test_live_gives_what_a_read_of_every_whole_row_gives(conn, only_running_process):
    mixed(conn, only_running_process)
    found = live.live(conn)
    assert found == live_as_read_whole(conn)
    assert [(row.request_id, row.newest_session_id) for row in found] == [
        ("live-new", "session-live-new"), ("no-start", "session-no-start"),
        ("endpoint", "session-endpoint"), ("live-old", "session-after-clear")]


def counted_rows(monkeypatch) -> list[str]:
    """The request id of every launch row `store` makes whole, as it makes them."""
    real = store._row
    made: list[str] = []

    def counted(cursor, values, **extra):
        row = real(cursor, values, **extra)
        if row is not None:
            made.append(row.request_id)
        return row

    monkeypatch.setattr(store, "_row", counted)
    return made


def test_live_reads_whole_only_the_rows_of_the_live_launches(conn, monkeypatch,
                                                           only_running_process):
    me = only_running_process
    for n in range(50):
        launched(conn, f"ended-{n}", pid=me.pid + 1 + n, pid_started=1.0)
    launched(conn, "live-1", pid=me.pid, pid_started=me.started)
    launched(conn, "live-2", pid=me.pid, pid_started=me.started)
    made = counted_rows(monkeypatch)
    ran: list[str] = []
    conn.set_trace_callback(ran.append)
    assert [row.request_id for row in live.live(conn)] == ["live-2", "live-1"]
    assert sorted(made) == ["live-1", "live-2"]
    # One statement reads whole rows, and it makes the live launches' rows alone.
    assert len([one for one in ran if "values_json" in one]) == 1


def asked_pids(monkeypatch) -> list[int]:
    """Every pid the process table is asked about by `moxi.proc`, as it is asked."""
    asked: list[int] = []
    real_alive, real_identity = proc.alive, proc.identity

    def alive(one):
        asked.append(one.pid)
        return real_alive(one)

    def identity(pid):
        asked.append(pid)
        return real_identity(pid)

    monkeypatch.setattr(proc, "alive", alive)
    monkeypatch.setattr(proc, "identity", identity)
    return asked


def test_no_ended_launch_whose_pid_the_system_lacks_is_asked_about(conn, monkeypatch,
                                                                 only_running_process):
    import psutil

    first_ended = only_running_process.pid + 2
    ended = range(first_ended, first_ended + 50)
    for n, pid in enumerate(ended):
        launched(conn, f"ended-{n}", pid=pid, pid_started=1.0 if n % 2 else None)
    mixed(conn, only_running_process)
    want = live_as_read_whole(conn)
    asked = asked_pids(monkeypatch)
    assert live.live(conn) == want
    assert not set(asked) & set(ended)

    def broken():
        raise psutil.AccessDenied()

    monkeypatch.setattr(psutil, "pids", broken)
    asked.clear()
    assert live.live(conn) == want
    assert set(ended) <= set(asked)


def test_alive_now_reads_the_pids_once(monkeypatch):
    import psutil

    me = proc.identity(os.getpid())
    reads: list[int] = []
    real = psutil.pids

    def pids():
        reads.append(1)
        return real()

    monkeypatch.setattr(psutil, "pids", pids)
    is_alive = live.alive_now()
    rows = [store.Candidate(f"r{n}", me.pid, me.started, None, None, None, None)
            for n in range(5)]
    assert all(is_alive(row) for row in rows) and len(reads) == 1


def test_a_launch_pruned_failed_or_gone_before_its_row_is_read_is_left_out(conn,
                                                                         monkeypatch):
    me = proc.identity(os.getpid())
    launched(conn, "kept", pid=me.pid, pid_started=me.started)
    launched(conn, "failed", pid=me.pid, pid_started=me.started)
    store.set_state(conn, "failed", "failed")
    launched(conn, "pruned", pid=me.pid, pid_started=me.started)
    conn.execute("DELETE FROM session_ids WHERE request_id = 'pruned'")
    conn.execute("DELETE FROM launches WHERE request_id = 'pruned'")
    real = store.candidates

    def with_a_gone_one(read_conn):
        # A launch the narrow read found and whose row is gone when the rows are read.
        return [store.Candidate("gone", me.pid, me.started, None, None, None, None),
                *real(read_conn)]

    monkeypatch.setattr(store, "candidates", with_a_gone_one)
    assert [row.request_id for row in live.live(conn)] == ["kept"]
    assert store.rows_of(conn, ["gone", "kept", "kept"]) == [store.get(conn, "kept")]


def test_a_write_between_the_reads_changes_nothing_they_give(conn, tmp_path, monkeypatch):
    me = proc.identity(os.getpid())
    launched(conn, "first", pid=me.pid, pid_started=me.started)
    launched(conn, "second", pid=me.pid, pid_started=me.started)
    real = live.alive_now

    def failing_one_meanwhile():
        other_conn = store.connect(tmp_path / "launcher.db")
        try:
            store.set_state(other_conn, "first", "failed")
        finally:
            other_conn.close()
        return real()

    monkeypatch.setattr(live, "alive_now", failing_one_meanwhile)
    assert [row.request_id for row in live.live(conn)] == ["second", "first"]
    monkeypatch.setattr(live, "alive_now", real)
    assert [row.request_id for row in live.live(conn)] == ["second"]
