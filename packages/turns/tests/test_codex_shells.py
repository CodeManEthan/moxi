"""Running Codex terminal tails kept by the host and served on its socket."""

from __future__ import annotations

import sys

import pytest

from moxi_turns import codex as codex_module
from moxi_turns.client import Session
from moxi_turns.codex import CodexHarness
from moxi_turns.endpoint import Endpoint
from conftest import end_endpoint
from test_codex_host import FakeAppServer, FakeClient, _host

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="no pipe server yet")


@pytest.fixture
def host(turns_env):
    endpoint, harness, app = _host(turns_env)
    session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
    yield session, endpoint, harness, app
    end_endpoint(endpoint)


def command(app, event: str, process_id: str, item_id: str,
            thread: str = "thread-1") -> None:
    app.on_notification(f"item/{event}", {
        "threadId": thread,
        "turnId": "turn-1",
        "item": {"type": "commandExecution", "id": item_id,
                 "processId": process_id, "status": "inProgress"},
    }, None)


def delta(app, item_id: str, text: str, thread: str = "thread-1") -> None:
    app.on_notification("item/commandExecution/outputDelta", {
        "threadId": thread, "turnId": "turn-1", "itemId": item_id, "delta": text,
    }, None)


def terminal_host(turns_env, entries, *, resume=None):
    harness = None
    made = []

    class TerminalClient(FakeClient):
        def call(self, method, params=None, timeout=None):
            if method == "thread/backgroundTerminals/list":
                self.calls.append((method, params))
                data = list(harness.terminal_entries)
                answered = getattr(harness, "terminals_answered", None)
                if answered is not None:
                    harness.terminals_answered = None
                    answered(self)
                return {"data": data, "nextCursor": None}
            return super().call(method, params, timeout)

    def clients(**kwargs):
        client = TerminalClient(harness, **kwargs)
        made.append(client)
        return client

    harness = CodexHarness(
        turns_env, window=False, ping=["/env/bin/moxi-turns-ping"], resume=resume,
        client_factory=clients, app_server_factory=FakeAppServer,
    )
    harness.terminal_entries = entries
    endpoint = Endpoint(harness, session_id=None).open()
    harness.start()
    return (Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir),
            endpoint, harness, made)


def unreadable_entries():
    class Unreadable(list):
        def __iter__(self):
            raise RuntimeError("the terminal seed could not be read")

    return Unreadable()


def test_a_commands_deltas_are_served_until_the_command_completes(host):
    session, endpoint, harness, app = host
    assert "shells" in session.capabilities
    command(app, "started", "p1", "i1")
    first = session.shells()
    assert first["complete"] is True
    assert first["entries"] == [{"id": "p1", "tail": None, "tail_cut": False,
                                  "tail_at": None}]
    assert first["at"] <= session.shells()["at"]

    delta(app, "i1", "one\ntwo\n")
    live = session.shells()
    assert live["entries"][0]["id"] == "p1"
    assert live["entries"][0]["tail"] == "one\ntwo\n"
    assert live["entries"][0]["tail_cut"] is False
    assert isinstance(live["entries"][0]["tail_at"], float)

    command(app, "completed", "p1", "i1")
    assert session.shells()["entries"] == []


def test_a_cut_tail_starts_at_a_whole_line(host):
    session, endpoint, harness, app = host
    command(app, "started", "p1", "i1")
    kept = "b" * 2000 + "\n"
    delta(app, "i1", "discard\n" + "a" * 3000 + "\n" + kept)
    entry = session.shells()["entries"][0]
    assert entry["tail"] == kept
    assert entry["tail_cut"] is True
    assert len(entry["tail"].encode()) <= codex_module.TAIL_MAX_BYTES


def test_a_terminal_list_maps_an_unseen_items_first_delta(host):
    session, endpoint, harness, app = host
    original = harness.ws.call

    def call(method, params=None, timeout=None):
        if method == "thread/backgroundTerminals/list":
            return {"data": [{"processId": "p9", "itemId": "i9"}],
                    "nextCursor": None}
        return original(method, params, timeout)

    harness.ws.call = call
    assert [entry.id for entry in session.agents().entries] == ["p9"]
    delta(app, "i9", "partial line\nwhole\n")
    assert session.shells()["entries"] == [
        {"id": "p9", "tail": "whole\n", "tail_cut": True,
         "tail_at": session.shells()["entries"][0]["tail_at"]},
    ]


def test_a_resumed_terminal_is_seeded_before_its_first_delta(turns_env):
    session, endpoint, harness, made = terminal_host(
        turns_env, [{"processId": "p9", "itemId": "i9"}], resume="thread-1")
    try:
        delta(made[0], "i9", "partial line\nwhole\n")
        entry = session.shells()["entries"][0]
        assert entry == {"id": "p9", "tail": "whole\n", "tail_cut": True,
                         "tail_at": entry["tail_at"]}
    finally:
        end_endpoint(endpoint)


def test_a_reconnect_reconciles_running_terminal_buffers(turns_env):
    session, endpoint, harness, made = terminal_host(turns_env, [])
    try:
        command(made[0], "started", "p1", "i1")
        delta(made[0], "i1", "before one\n")
        command(made[0], "started", "p2", "i2")
        delta(made[0], "i2", "before two\n")
        harness.terminal_entries = [{"processId": "p1", "itemId": "i1"}]
        made[0].close()
        harness._connect()

        assert session.shells()["entries"] == [
            {"id": "p1", "tail": None, "tail_cut": True, "tail_at": None},
        ]
        delta(made[1], "i1", "missed fragment\nafter\n")
        entry = session.shells()["entries"][0]
        assert entry == {"id": "p1", "tail": "after\n", "tail_cut": True,
                         "tail_at": entry["tail_at"]}
    finally:
        end_endpoint(endpoint)


def test_a_reconnect_with_an_unreadable_seed_marks_kept_buffers_cut(turns_env):
    session, endpoint, harness, made = terminal_host(turns_env, [])
    try:
        command(made[0], "started", "p1", "i1")
        delta(made[0], "i1", "before one\n")
        command(made[0], "started", "p2", "i2")
        delta(made[0], "i2", "before two\n")
        harness.terminal_entries = unreadable_entries()
        made[0].close()
        harness._connect()

        assert session.shells()["entries"] == [
            {"id": "p1", "tail": None, "tail_cut": True, "tail_at": None},
            {"id": "p2", "tail": None, "tail_cut": True, "tail_at": None},
        ]
        delta(made[1], "i1", "missed fragment\nafter\n")
        entry = session.shells()["entries"][0]
        assert entry == {"id": "p1", "tail": "after\n", "tail_cut": True,
                         "tail_at": entry["tail_at"]}
    finally:
        end_endpoint(endpoint)


def test_a_later_terminal_list_drops_buffers_a_failed_seed_left(turns_env):
    session, endpoint, harness, made = terminal_host(turns_env, [])
    try:
        command(made[0], "started", "p1", "i1")
        delta(made[0], "i1", "before one\n")
        command(made[0], "started", "p2", "i2")
        delta(made[0], "i2", "before two\n")
        harness.terminal_entries = unreadable_entries()
        made[0].close()
        harness._connect()
        delta(made[1], "i1", "missed fragment\nafter\n")

        harness.terminal_entries = [{"processId": "p1", "itemId": "i1"}]
        assert [entry.id for entry in session.agents().entries] == ["p1"]
        entries = session.shells()["entries"]
        assert entries == [
            {"id": "p1", "tail": "after\n", "tail_cut": True,
             "tail_at": entries[0]["tail_at"]},
        ]
    finally:
        end_endpoint(endpoint)


def test_a_start_after_the_later_list_snapshot_survives_its_reconcile(turns_env):
    session, endpoint, harness, made = terminal_host(turns_env, [])
    try:
        command(made[0], "started", "p1", "i1")
        command(made[0], "started", "p2", "i2")
        harness.terminal_entries = unreadable_entries()
        made[0].close()
        harness._connect()

        # The list is built before p3 starts; its start is read before the reconcile.
        harness.terminal_entries = [{"processId": "p1", "itemId": "i1"}]
        harness.terminals_answered = lambda client: command(client, "started", "p3", "i3")
        assert [entry.id for entry in session.agents().entries] == ["p1"]
        delta(made[1], "i3", "new1\n")
        entries = session.shells()["entries"]
        assert [entry["id"] for entry in entries] == ["p1", "p3"]
        assert entries[1] == {"id": "p3", "tail": "new1\n", "tail_cut": False,
                              "tail_at": entries[1]["tail_at"]}
    finally:
        end_endpoint(endpoint)


def test_another_threads_terminal_list_leaves_the_sessions_records_alone(turns_env):
    session, endpoint, harness, made = terminal_host(
        turns_env, [{"processId": "p1", "itemId": "other-item"}])
    try:
        command(made[0], "started", "p1", "i1")
        assert harness._terminals(made[0], "another-thread") == ["p1"]
        assert harness._shell_items == {"i1": "p1"}
        assert harness._terminals(made[0], "thread-1") == ["p1"]
        assert harness._shell_items == {"i1": "p1", "other-item": "p1"}
    finally:
        end_endpoint(endpoint)


def test_the_oldest_live_buffer_is_dropped_at_the_bound(host, monkeypatch):
    monkeypatch.setattr(codex_module, "SHELLS_LIVE_MAX", 2)
    session, endpoint, harness, app = host
    for number in range(3):
        command(app, "started", f"p{number}", f"i{number}")
    answer = session.shells()
    assert [entry["id"] for entry in answer["entries"]] == ["p1", "p2"]
    assert answer["complete"] is False
    delta(app, "i0", "must not return\n")
    assert [entry["id"] for entry in session.shells()["entries"]] == ["p1", "p2"]


def test_spawned_thread_commands_and_unknown_items_have_no_live_tail(host):
    session, endpoint, harness, app = host
    command(app, "started", "child-p", "child-i", thread="child-thread")
    delta(app, "child-i", "child\n", thread="child-thread")
    delta(app, "unknown", "unknown\n")
    answer = session.shells()
    assert answer == {"entries": [], "complete": True, "at": answer["at"]}
