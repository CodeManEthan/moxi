"""The chat's address: `chat-address.json`, written by startup's session hand-off through
comms' provider, its lock, the ring state it leaves alone, the note and the status row."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from moxi import modules

from conftest import write_config

from moxi_comms import connector
from moxi_comms import chat_address as address

ME = "claude-app"
OTHER = "claude-call"
T0 = 1_800_000_000.0
A = "session_" + "a1" * 12
A_CSE = "cse_" + "a1" * 12
B = "session_" + "b2" * 12


def record(session, t, identity=ME):
    address.record_session(identity, session, clock=lambda: t)


def ring_state(doc):
    return {k: v for k, v in doc.items() if k not in address.ADDRESS_FIELDS}


# --------------------------------------------------------------------------- the file

def test_the_first_call_writes_the_address_and_an_empty_ring_state():
    record(A, T0)
    doc = address.read()
    assert address.address_path().name == "chat-address.json"
    assert (doc["identity"], doc["session"], doc["stale"]) == (ME, A, None)
    assert doc["at"] == doc["changed_at"] == address.stamp(T0)
    assert ring_state(doc) == address.RING_DEFAULTS


def test_the_newest_call_wins_and_a_new_session_sets_changed_at():
    record(A, T0)
    record(B, T0 + 60)
    doc = address.read()
    assert doc["session"] == B
    assert doc["at"] == doc["changed_at"] == address.stamp(T0 + 60)


def test_the_same_session_in_its_other_form_refreshes_keeps_the_form_and_clears_stale():
    record(A, T0)
    address.update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 5),
                                                  "reason": "Session not found"}})
    record(A_CSE, T0 + 60)
    doc = address.read()
    assert doc["session"] == A_CSE
    assert doc["at"] == address.stamp(T0 + 60)
    assert doc["changed_at"] == address.stamp(T0)
    assert doc["stale"] is None
    assert address.same_session(A, A_CSE) and not address.same_session(A, B)


def test_a_new_session_changes_no_part_of_the_ring_state_an_open_attempt_included():
    record(A, T0)
    ring = {"messages": {"101": {"state": "open", "tries": 1, "seq": 7},
                         "99": {"state": "done", "tries": 0, "seq": 6}},
            "floor": 50, "seq": 7, "fails": 1,
            "attempt": {"seq": 7, "by": "link", "session": A, "at": address.stamp(T0 + 1)},
            "next_ring_at": address.stamp(T0 + 120), "last_at": address.stamp(T0 - 60)}
    address.update(lambda old: {**old, **ring})
    record(B, T0 + 30)
    doc = address.read()
    assert doc["session"] == B
    assert ring_state(doc) == ring


def test_another_identitys_file_is_written_for_this_identity():
    record(A, T0, identity="another-app")
    assert address.status_rows(ME)[0][2].startswith(f"none recorded for {ME}")
    record(A, T0 + 60)
    doc = address.read()
    assert doc["identity"] == ME
    assert doc["changed_at"] == address.stamp(T0 + 60)


def test_an_unreadable_file_is_written_afresh():
    path = address.address_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[not an object", encoding="utf-8")
    assert address.read() is None
    record(A, T0)
    assert address.read()["session"] == A


_WRITER = """
import sys
from moxi_comms import chat_address as address

def bump(old):
    doc = dict(old or address.RING_DEFAULTS)
    doc["seq"] = doc.get("seq", 0) + 1
    doc["by_" + sys.argv[1]] = doc.get("by_" + sys.argv[1], 0) + 1
    return doc

for _ in range(int(sys.argv[2])):
    address.update(bump)
    address.record_session("claude-app", sys.argv[3])
"""


def test_two_writers_under_the_lock_leave_one_whole_file():
    rounds = 40
    procs = [subprocess.Popen([sys.executable, "-c", _WRITER, tag, str(rounds), session],
                              env=dict(os.environ))
             for tag, session in (("one", A), ("two", B))]
    for proc in procs:
        assert proc.wait(timeout=60) == 0
    doc = json.loads(address.address_path().read_text(encoding="utf-8"))
    # Every read-change-write of both processes landed: none was lost to the other's.
    assert doc["seq"] == 2 * rounds
    assert (doc["by_one"], doc["by_two"]) == (rounds, rounds)
    assert doc["session"] in (A, B) and doc["identity"] == ME


def test_a_second_names_file_is_kept_apart_under_chat_addresses():
    write_config(None, '[connector]\nidentities = ["claude-call"]\n')
    record(A, T0)
    record(B, T0, identity=OTHER)
    assert address.address_path(ME).name == "chat-address.json"
    other_path = address.address_path(OTHER)
    assert other_path.parent.name == "chat-addresses"
    assert other_path.name == "claude-call.json"
    assert address.read(ME)["session"] == A and address.read(OTHER)["session"] == B
    assert address.read()["session"] == A
    # A stale mark and a ring-state write on one name touch no other name's file.
    address.update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 5),
                                                  "reason": "Session not found"}},
                   OTHER)
    assert address.read(OTHER)["stale"] is not None
    assert address.read(ME)["stale"] is None
    [mine] = address.status_rows(ME)
    [other] = address.status_rows(OTHER)
    assert mine[0] == "chat address" and other[0] == "chat address: claude-call"
    assert other[1] == "warn"


# --------------------------------------------------------------------------- the status row

def test_the_status_row_says_when_and_never_shows_the_id():
    [row] = address.status_rows(ME)
    assert row[:2] == ("chat address", "ok") and "none recorded" in row[2]
    record(A, T0)
    record(B, T0 + 60)
    [row] = address.status_rows(ME)
    assert row[1] == "ok"
    assert row[2] == (f"recorded {address.stamp(T0 + 60)}, "
                      f"last changed {address.stamp(T0 + 60)}")
    address.update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 90),
                                                  "reason": "Session not found"}})
    [row] = address.status_rows(ME)
    assert row[1] == "warn" and "stale since" in row[2] and "Session not found" in row[2]
    assert all(s.partition("_")[2] not in row[2] for s in (A, B))


# --------------------------------------------------------------------------- the provider

_host = modules.load("connector", interface=3)
needs_3 = pytest.mark.skipif(
    not _host.ok, reason=f"the connector module with interface 3 is not installed: "
                         f"{_host.reason}")


def fake_link(identity, operator):
    return SimpleNamespace(identity=identity, bound=True, start=lambda: None,
                           stop=lambda: None, status=lambda: [("identity", "ok", identity)],
                           waiter=asyncio.Event, forget=lambda event: None,
                           pending=lambda: [])


@needs_3
def test_under_interface_3_the_provider_takes_the_session_and_gives_its_note():
    api = _host.api
    comms, provider = connector.build(api, make_link=fake_link)
    assert provider.note == connector.NOTE
    assert api.note_problem(provider.note) is None
    assert provider.on_chat_session == comms.take_session
    with pytest.raises(RuntimeError):
        provider.on_chat_session(A)
    asyncio.run(provider.start(dict(os.environ)))
    started = time.monotonic()
    provider.on_chat_session(A)
    assert time.monotonic() - started < 1.0
    assert address.read()["session"] == A
    rows = {r.name: r for r in provider.status()}
    assert rows["chat address"].level == "ok"
    assert A not in rows["chat address"].text


def test_under_interface_2_the_provider_takes_no_session_and_gives_no_note():
    api2 = modules.load("connector", interface=2).api
    if api2 is None:
        pytest.skip("the connector module is not installed")

    def provider(**kw):
        assert "on_chat_session" not in kw and "note" not in kw
        return api2.Provider(**kw)

    names = ("Result", "StatusRow", "Tool", "Gate", "Ctx", "Section", "Reading")
    older = SimpleNamespace(Provider=provider, **{n: getattr(api2, n) for n in names})
    assert connector.has_sections(older) and not connector.takes_sessions(older)
    comms, built = connector.build(older, make_link=fake_link)
    assert built.on_chat_session is None and built.note is None
    asyncio.run(built.start(dict(os.environ)))
    assert all(r.name != "chat address" for r in built.status())


def test_interface_falls_back_from_3_to_2_then_1(monkeypatch):
    offered = {2: object(), 1: object()}

    def load(name, interface=None):
        api = offered.get(interface)
        if api is None:
            return SimpleNamespace(ok=False, api=None, state="broken",
                                   reason=f"the caller speaks {interface}")
        return SimpleNamespace(ok=True, api=api, state="present", reason=None)

    monkeypatch.setattr(connector.modules, "load", load)
    assert connector._interface() is offered[2]
    del offered[2]
    assert connector._interface() is offered[1]
    del offered[1]
    with pytest.raises(ImportError, match="interface 3, 2 or 1"):
        connector._interface()
