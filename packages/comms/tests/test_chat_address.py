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

from moxi_comms import connector, ring
from moxi_comms import chat_address as address

ME = "claude-app"
OTHER = "claude-call"
T0 = 1_800_000_000.0
A = "session_" + "a1" * 12
A_CSE = "cse_" + "a1" * 12
B = "session_" + "b2" * 12


#: The names the calls here act for: `ME` first, so its file is `chat-address.json`.
NAMES = (ME, OTHER)


def record(session, t, identity=ME, names=NAMES):
    address.record_session(identity, session, names=names, clock=lambda: t)


def read(name=ME):
    return address.read(name=name, names=NAMES)


def update(fn, name=ME):
    return address.update(fn, name=name, names=NAMES)


def path_of(name=ME):
    return address.address_path(name=name, names=NAMES)


def status_rows(name=ME, names=NAMES):
    return address.status_rows(name, names=names)


def ring_state(doc):
    return {k: v for k, v in doc.items() if k not in address.ADDRESS_FIELDS}


# --------------------------------------------------------------------------- the file

def test_the_first_call_writes_the_address_and_an_empty_ring_state():
    record(A, T0)
    doc = read()
    assert path_of().name == "chat-address.json"
    assert (doc["identity"], doc["session"], doc["stale"]) == (ME, A, None)
    assert doc["at"] == doc["changed_at"] == address.stamp(T0)
    assert ring_state(doc) == address.RING_DEFAULTS


def test_the_newest_call_wins_and_a_new_session_sets_changed_at():
    record(A, T0)
    record(B, T0 + 60)
    doc = read()
    assert doc["session"] == B
    assert doc["at"] == doc["changed_at"] == address.stamp(T0 + 60)


def test_the_same_session_in_its_other_form_refreshes_keeps_the_form_and_clears_stale():
    record(A, T0)
    update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 5),
                                                  "reason": "Session not found"}})
    record(A_CSE, T0 + 60)
    doc = read()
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
    update(lambda old: {**old, **ring})
    record(B, T0 + 30)
    doc = read()
    assert doc["session"] == B
    assert ring_state(doc) == ring


def test_another_identitys_file_is_written_for_this_identity():
    # The file a connector started as another-app wrote, read after a start as ME.
    record(A, T0, identity="another-app", names=("another-app",))
    assert status_rows(names=(ME,))[0][2].startswith(f"none recorded for {ME}")
    record(A, T0 + 60, names=(ME,))
    doc = read()
    assert doc["identity"] == ME
    assert doc["changed_at"] == address.stamp(T0 + 60)


def test_an_unreadable_file_is_written_afresh():
    path = path_of()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[not an object", encoding="utf-8")
    assert read() is None
    record(A, T0)
    assert read()["session"] == A


_WRITER = """
import sys
from moxi_comms import chat_address as address

def bump(old):
    doc = dict(old or address.RING_DEFAULTS)
    doc["seq"] = doc.get("seq", 0) + 1
    doc["by_" + sys.argv[1]] = doc.get("by_" + sys.argv[1], 0) + 1
    return doc

for _ in range(int(sys.argv[2])):
    address.update(bump, name="claude-app", names=("claude-app",))
    address.record_session("claude-app", sys.argv[3], names=("claude-app",))
"""


def test_two_writers_under_the_lock_leave_one_whole_file():
    rounds = 40
    procs = [subprocess.Popen([sys.executable, "-c", _WRITER, tag, str(rounds), session],
                              env=dict(os.environ))
             for tag, session in (("one", A), ("two", B))]
    for proc in procs:
        assert proc.wait(timeout=60) == 0
    doc = json.loads(path_of().read_text(encoding="utf-8"))
    # Every read-change-write of both processes landed: none was lost to the other's.
    assert doc["seq"] == 2 * rounds
    assert (doc["by_one"], doc["by_two"]) == (rounds, rounds)
    assert doc["session"] in (A, B) and doc["identity"] == ME


def test_a_second_names_file_is_kept_apart_under_chat_addresses():
    record(A, T0)
    record(B, T0, identity=OTHER)
    assert path_of().name == "chat-address.json"
    other_path = path_of(OTHER)
    assert other_path.parent.name == "chat-addresses"
    assert other_path.name == "claude-call.json"
    assert read()["session"] == A and read(OTHER)["session"] == B
    assert read()["session"] == A
    # A stale mark and a ring-state write on one name touch no other name's file.
    update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 5),
                                                  "reason": "Session not found"}},
           OTHER)
    assert read(OTHER)["stale"] is not None
    assert read()["stale"] is None
    [mine] = status_rows()
    [other] = status_rows(OTHER)
    assert mine[0] == "chat address" and other[0] == "chat address: claude-call"
    assert other[1] == "warn"


def test_a_name_not_in_names_gets_no_path_and_nothing_is_made():
    state = path_of().parent
    for call in (lambda: address.address_path(name="carol-app", names=(ME,)),
                 lambda: address.read(name="carol-app", names=(ME,)),
                 lambda: address.update(lambda old: {}, name="carol-app", names=(ME,)),
                 lambda: address.record_session("carol-app", A, names=(ME,)),
                 lambda: address.status_rows("carol-app", names=(ME,))):
        with pytest.raises(address.NotListed, match="carol-app isn't a name"):
            call()
    assert not (state / address.ADDRESSES_DIR).exists()
    assert not path_of().exists()


def test_the_first_of_names_has_chat_address_json_whatever_the_config_says():
    # Nothing here reads the config: an identity it names, or a config that can't be
    # read, moves no name's file.
    write_config(None, '[connector]\nidentity = "carol-app"\nwait_max_s = 0\n')
    names = ("bob-app",)
    assert address.address_path(name="bob-app", names=names).name == "chat-address.json"
    address.record_session("bob-app", A, names=names)
    assert address.read(name="bob-app", names=names)["session"] == A
    assert not (path_of().parent / address.ADDRESSES_DIR).exists()


# --------------------------------------------------------------------------- the status row

def test_the_status_row_says_when_and_never_shows_the_id():
    [row] = status_rows()
    assert row[:2] == ("chat address", "ok") and "none recorded" in row[2]
    record(A, T0)
    record(B, T0 + 60)
    [row] = status_rows()
    assert row[1] == "ok"
    assert row[2] == (f"recorded {address.stamp(T0 + 60)}, "
                      f"last changed {address.stamp(T0 + 60)}")
    update(lambda old: {**old, "stale": {"at": address.stamp(T0 + 90),
                                                  "reason": "Session not found"}})
    [row] = status_rows()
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
    assert read()["session"] == A
    rows = {r.name: r for r in provider.status()}
    assert rows["chat address"].level == "ok"
    assert A not in rows["chat address"].text


@needs_3
def test_the_started_identity_keeps_its_file_when_the_config_changes_or_breaks():
    write_config(None, '[connector]\nidentity = "bob-app"\n')
    comms, provider = connector.build(_host.api, make_link=fake_link)
    asyncio.run(provider.start(dict(os.environ)))
    provider.on_chat_session(A)
    state = path_of().parent

    def looked():
        doc = comms.tools.ringer.look(time.time())
        return doc.get("session"), ring.address_ok(doc, "bob-app")

    def address_row():
        return {r.name: r for r in provider.status()}["chat address"]

    assert looked() == (A, None)
    # A bad edit while running: the connector keeps acting from the file it started with.
    write_config(None, '[connector]\nidentity = "bob-app"\nwait_max_s = 0\n')
    assert looked() == (A, None)
    assert address_row().text.startswith("recorded ")
    # identity changed, before the restart its start-read asks for: the same.
    write_config(None, '[connector]\nidentity = "carol-app"\n')
    assert looked() == (A, None)
    provider.on_chat_session(B)
    assert looked() == (B, None)
    assert json.loads((state / address.FILE).read_text(encoding="utf-8"))["identity"] \
        == "bob-app"
    assert not (state / address.ADDRESSES_DIR).exists()


def _open_attempt_long_ago(name):
    then = time.time() - 24 * 3600
    record(A, then, identity=name)
    update(lambda old: (lambda d: (ring.claim(d, identity=name, session=A, ids=["7"],
                                               now=then), d)[1])(ring.view(old)), name)
    assert ring.view(read(name))["attempt"] is not None


@needs_3
def test_start_closes_an_aged_attempt_in_each_listed_names_file():
    write_config(None, '[connector]\nidentities = ["claude-call"]\n')
    for name in NAMES:
        _open_attempt_long_ago(name)
    comms, provider = connector.build(_host.api, make_link=fake_link)
    asyncio.run(provider.start(dict(os.environ)))
    for name in NAMES:
        closed = ring.view(read(name))
        assert closed["attempt"] is None, name
        assert closed["messages"]["7"]["state"] == ring.DONE, name


@needs_3
def test_status_gives_an_address_row_for_each_listed_name():
    write_config(None, '[connector]\nidentities = ["claude-call"]\n')
    comms, provider = connector.build(_host.api, make_link=fake_link)
    asyncio.run(provider.start(dict(os.environ)))
    record(B, T0, identity=OTHER)
    rows = {r.name: r for r in provider.status()}
    assert rows["chat address"].text.startswith(f"none recorded for {ME}")
    assert rows["chat address: claude-call"].text.startswith("recorded ")
    assert B not in rows["chat address: claude-call"].text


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
