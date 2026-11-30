"""The launcher's read of what is alive, `moxi_launcher.live`: the page's handlers offer its
two functions under their own names, and it reads a launch log on an install without the UI
shell."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap

import pytest
from moxi import proc

from moxi_launcher import live, pagehandlers, store, waiter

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
    assert live.__all__ == ["ENDED", "alive", "end_words", "live"]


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
