"""comms' provider acting as the caller's identity: which names it takes, the set it binds
and how names enter and leave it, the calls, mail line, address and ring of each, and the
move of an older comms' one chat address."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_comms import app_names, config, directory, provision, reserved, ring
from moxi_comms import chat_address as address
from moxi_comms import connector
from moxi_comms.client import DaemonClient
from moxi_comms.connector import identities as identities_mod
from moxi_comms.connector import tools as tools_mod
from moxi_comms.connector.link import Link
from moxi_comms.paths import comms_db, daemon_socket

from conftest import wait_until, write_config

_host = modules.load("connector", interface=9)
if not _host.ok:
    pytest.skip(f"the connector module with interface 9 is not installed: {_host.reason}",
                allow_module_level=True)
api = _host.api
ME, BOT = "claude-app", "grok-bot"
A, B = "session_" + "a1" * 12, "session_" + "b2" * 12


def fast():
    return iter(lambda: 0.05, None)


def new_link(identity, operator):
    return Link(identity, operator=operator, backoff=fast, held_retry=0.2)


class Host:
    """comms' provider as the connector runs it: started on a loop that stays up in a
    thread of its own, each call made on that loop."""

    def __init__(self, rig, make_link=new_link):
        self.comms, self.provider = connector.build(api, make_link=make_link,
                                                    record=rig.record)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.on(self.provider.start(dict(os.environ)))

    def on(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(30)

    def call(self, name, args=None, *, identity=None):
        tool = next(t for t in self.provider.tools if t.name == name)

        async def go(*, written=True):
            ctx = api.Ctx(grant_id="g1", grant_label="phone", request_id="r1",
                          grant_identity=identity)
            got = await tool.call(args or {}, ctx)
            for fn in ctx._after:
                await fn(written)
            return got
        return self.on(go())

    def push(self, *ids):
        self.provider.on_identities(frozenset(ids))

    def bound(self):
        return [one.identity for one in self.comms.identities.all()]

    def rows(self):
        return {r.name: r for r in self.provider.status()}

    def close(self):
        self.on(self.provider.stop())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)
        self.loop.close()


@pytest.fixture
def host(rig):
    got = Host(rig)
    assert wait_until(lambda: got.comms.link.bound)
    yield got
    got.close()


def standing(name):
    conn = directory.init(comms_db())
    try:
        provision.add_standing(None, conn, name)
    finally:
        conn.close()


def has_row(name):
    conn = directory.connect(comms_db(), read_only=True)
    try:
        return directory.standing_row(conn, name, "global") is not None
    finally:
        conn.close()


def refusal(name):
    return app_names.refusal(name, config.load())


def post(rig, to, text="hi"):
    return str(rig.post_as("planner@proj-a", [to], text).id)


def ids(got):
    return [m["id"] for m in got.structured["messages"]]


# --------------------------------------------------------------------------- the names

def test_the_default_identity_is_taken_whoever_holds_it(rig):
    standing(ME)
    assert not address.known(ME) and refusal(ME) is None


@pytest.mark.parametrize("name", ["agent-7", "auto", "operator", "no spaces", "x@proj-a"])
def test_a_name_the_daemon_or_the_operator_keeps_or_no_name_at_all_is_refused(rig, name):
    assert refusal(name)


def test_the_operators_configured_name_is_refused(rig):
    cfg = config.load()
    cfg.provision.operator = "pat"
    assert "operator" in app_names.refusal("pat", cfg)


def test_a_name_an_agent_has_or_had_is_refused_and_a_free_one_is_taken(rig):
    assert refusal(BOT) is None
    standing("herald")
    client = DaemonClient(daemon_socket()).connect()
    client.bind(name="helper", global_=True, adapter="claude-shim")
    assert refusal("herald") == refusal("helper") == "an agent has that name"
    client.close()
    assert wait_until(lambda: "helper" not in rig.daemon.bindings)
    assert refusal("helper") == "an agent has that name"


def test_a_name_comms_made_for_a_sign_in_is_taken_again(rig):
    address.ensure(BOT)
    standing(BOT)
    assert refusal(BOT) is None


def test_a_reserved_name_is_refused_until_it_is_freed(rig):
    reserved.register("muse")
    why = refusal("muse")
    assert "send-only" in why
    reserved.remove_program("muse")
    assert "send-only" not in (refusal("muse") or "")


def test_a_store_that_cant_be_read_refuses_the_name(rig, tmp_path):
    bad = tmp_path / "comms.db"
    bad.write_bytes(b"not a database" * 200)
    assert app_names.refusal(BOT, config.load(), db_path=bad) == app_names.UNREADABLE


# --------------------------------------------------------------------------- the provider

def test_the_provider_declares_that_it_acts_as_the_caller():
    _comms, provider = connector.build(api)
    assert provider.identity == "caller" and api.identity_problem(provider) is None
    assert api.declares_identity(provider)
    assert api.section_problem(provider.section) is None
    assert provider.section.read_as is not None
    assert provider.on_chat_session_as is not None


def test_a_connector_before_identities_gets_none_of_their_fields(rig):
    class Older:
        def __getattr__(self, name):
            if name in ("IDENTITY_KINDS", "REPLY_LINE_MAX_CHARS"):
                raise AttributeError(name)
            return getattr(api, name)

    comms, provider = connector.build(Older(), make_link=new_link, record=rig.record)
    assert (provider.identity, provider.on_identities, provider.check_identity,
            provider.on_chat_session_as, provider.section.read_as) == (None,) * 5
    asyncio.run(provider.start(dict(os.environ)))
    try:
        assert wait_until(lambda: comms.link.bound)
        assert [r.name for r in provider.status()][0] == "identity"
    finally:
        asyncio.run(provider.stop())


def test_the_mint_is_told_why_a_name_is_refused(host):
    standing("herald")
    assert host.provider.check_identity(BOT) is None
    said = host.provider.check_identity("herald")
    assert said == "comms can't act as herald: an agent has that name."
    assert not address.known(BOT), "the check changes nothing"


def test_before_start_a_check_refuses_and_a_call_is_offline():
    _comms, provider = connector.build(api)
    assert "haven't started" in provider.check_identity(BOT)
    with pytest.raises(RuntimeError):
        provider.on_identities(frozenset({BOT}))
    ctx = api.Ctx(grant_id="g", grant_label=None, request_id="r", grant_identity=BOT)
    got = asyncio.run(provider.tools[0].call({}, ctx))
    assert got.refusal == "offline"


# --------------------------------------------------------------------------- the bound set

def test_the_set_is_the_default_and_the_names_of_the_last_push(rig, host):
    assert host.bound() == [ME]
    host.push(None, BOT, "muse")
    assert host.bound() == [ME, BOT, "muse"]
    assert wait_until(lambda: {BOT, "muse"} <= set(rig.daemon.bindings))
    b = rig.daemon.bindings[BOT]
    assert (b.adapter, b.tier) == ("connector", "standing") and has_row(BOT)
    ringer = host.comms.identities.get(BOT).tools.ringer
    assert wait_until(lambda: ringer.task is not None)
    host.push("muse")
    assert host.bound() == [ME, "muse"]
    assert ringer.task is None and ringer.cancelled.is_set()
    assert wait_until(lambda: BOT not in rig.daemon.bindings)
    assert address.known(BOT) and has_row(BOT)
    host.push()
    assert host.bound() == [ME]


def test_mail_to_a_name_that_left_waits_and_comes_when_it_is_back(rig, host):
    host.push(BOT)
    assert wait_until(lambda: BOT in rig.daemon.bindings)
    host.push()
    assert wait_until(lambda: BOT not in rig.daemon.bindings)
    mid = post(rig, BOT)
    host.push(BOT)
    assert wait_until(lambda: host.comms.identities.get(BOT).link.pending())
    assert ids(host.call("check_messages", identity=BOT)) == [mid]


def test_a_push_of_the_same_names_starts_no_second_link(rig):
    made = []

    def counting(identity, operator):
        made.append(identity)
        return new_link(identity, operator)

    host = Host(rig, counting)
    try:
        for _ in range(3):
            host.push(None, ME, BOT)
        assert made == [ME, BOT]
    finally:
        host.close()


def test_calls_and_a_push_at_once_start_one_link(rig):
    made = []

    def slow(identity, operator):
        made.append(identity)
        time.sleep(0.05)
        return new_link(identity, operator)

    host = Host(rig, slow)
    try:
        gate, got = threading.Barrier(5), []

        def take():
            gate.wait(10)
            got.append(host.comms.identities.take(BOT)[0])

        def push():
            gate.wait(10)
            host.push(BOT)

        threads = [threading.Thread(target=take) for _ in range(4)]
        threads.append(threading.Thread(target=push))
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert made == [ME, BOT] and len(got) == 4 and len(set(map(id, got))) == 1
        assert got[0].link.bound
    finally:
        host.close()


def test_a_call_before_the_push_binds_its_identity(rig, host):
    got = host.call("check_messages", identity=BOT)
    assert not got.is_error, got.text
    assert host.bound() == [ME, BOT]


def test_after_stop_nothing_is_bound_again(rig):
    host = Host(rig)
    host.push(BOT)
    host.close()
    assert wait_until(lambda: not {ME, BOT} & set(rig.daemon.bindings))
    host.push(BOT, "muse")
    one, why = host.comms.identities.take("muse")
    assert one is None and "stopped" in why
    assert "muse" not in rig.daemon.bindings


# --------------------------------------------------------------------------- each its own

def test_each_identity_reads_and_sends_as_itself_only(rig, host):
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    host.push(BOT)
    to_me, to_bot = post(rig, ME, "for the app"), post(rig, BOT, "for the bot")
    assert wait_until(lambda: host.comms.link.pending()
                      and host.comms.identities.get(BOT).link.pending())
    section = host.provider.section
    assert section.read_as(BOT).lines[0].startswith(f"You are {BOT} in comms. 1 message")
    assert section.read_as(None).lines[0].startswith(f"You are {ME} in comms. 1 message")
    assert ids(host.call("check_messages", identity=BOT)) == [to_bot]
    assert ids(host.call("check_messages", identity=BOT)) == []
    assert ids(host.call("check_messages")) == [to_me]
    sent = host.call("send", {"to": "planner@proj-a", "text": "x", "posture": "none"},
                     identity=BOT)
    assert rig.record.get_message(sent.structured["message_id"]).author_id == BOT


def test_naming_the_default_identity_is_the_same_as_naming_none(rig, host):
    mid = post(rig, ME)
    assert wait_until(lambda: host.comms.link.pending())
    assert ids(host.call("check_messages", identity=ME)) == [mid]
    assert host.bound() == [ME]


def test_a_name_comms_refuses_is_never_bound_and_every_call_says_so(rig, host):
    standing("herald")
    host.push("herald", BOT)
    assert host.bound() == [ME, BOT]
    for name, args in (("agents", {}), ("check_messages", {}),
                       ("send", {"to": "x", "text": "y"}),
                       ("send_and_wait", {"to": "x", "text": "y"})):
        got = host.call(name, args, identity="herald")
        assert got.is_error and got.refusal == "identity-refused"
        assert got.text == ("This sign-in's identity, herald, can't be used by comms' "
                            "tools: an agent has that name. Mint a new code with another "
                            "--identity.")
    assert "herald" not in rig.daemon.bindings and not address.known("herald")
    row = host.rows()["herald identity"]
    assert row.level == "warn" and "an agent has that name" in row.text
    assert host.provider.section.read_as("herald") is None
    with pytest.raises(RuntimeError, match="an agent has that name"):
        host.provider.on_chat_session_as(A, "herald")
    host.push(BOT)
    assert "herald identity" not in host.rows()


def test_the_session_id_goes_to_the_callers_address(host):
    assert host.provider.on_chat_session_as(A, BOT) == address.NOT_TESTED
    assert host.provider.on_chat_session_as(B, None) == address.NOT_TESTED
    assert address.read(identity=BOT)["session"] == A
    assert address.read(identity=ME)["session"] == address.read()["session"] == B
    woken = []
    host.comms.identities.get(BOT).tools.ringer.wake = lambda: woken.append(1)
    host.provider.on_chat_session_as(A, BOT)
    assert woken == [1]


def test_the_rows_of_another_identity_carry_its_name(host):
    host.push(BOT)
    assert wait_until(lambda: host.comms.identities.get(BOT).link.bound)
    rows = host.rows()
    assert {"identity", "chat address", "ring", f"{BOT} identity",
            f"{BOT} chat address"} <= set(rows)
    assert f"{BOT} ring" not in rows, "no chat of it gave an id, so nothing rings"
    assert rows[f"{BOT} identity"].text == f"bound as {BOT}, adapter connector"
    host.provider.on_chat_session_as(A, BOT)
    assert f"{BOT} ring" in host.rows()


def test_an_app_that_never_gave_an_id_isnt_asked_for_one(host):
    line = host.provider.reply_line
    assert f"startup identifier is {ME}" in line(None) and line(ME) == line(None)
    host.push(BOT)
    assert line(BOT) is None
    host.provider.on_chat_session_as(A, BOT)
    address.update(lambda doc: (address.ended(doc, A, address.GONE, 0, "archived"),
                                doc)[1], identity=BOT)
    assert f"startup identifier is {BOT}" in line(BOT)
    assert address.read()["session"] is None


def test_a_sender_is_told_which_apps_chat_cant_be_woken(rig, host):
    host.push(BOT)
    assert wait_until(lambda: BOT in rig.daemon.bindings)
    for name in (ME, BOT):
        host.provider.on_chat_session_as(A if name == BOT else B, name)
    address.update(lambda doc: (address.ended(doc, A, address.GONE, 0, "archived"),
                                doc)[1], identity=BOT)
    code, out = rig.cli(["send", "--posture", "none", BOT, "x"], name="planner",
                        scope="proj-a")
    assert code == 0 and f"{BOT}'s chat can't be woken" in out, out
    code, out = rig.cli(["send", "--posture", "none", ME, "x"], name="planner",
                        scope="proj-a")
    assert code == 0 and "can't be woken" not in out, out


def test_a_ring_claims_only_its_own_identitys_state():
    address.record_session(ME, A)
    address.record_session(BOT, B)
    runs = []

    def ran(claude, session, text, *, env=None):
        runs.append(session)
        return SimpleNamespace(stdout='{"ok": true}', returncode=0)

    got = ring.attempt(identity=BOT, session=B, text="x", ids=["7"], claude="claude",
                       now=1_800_000_000.0, run=ran)
    assert (got.cls, runs) == ("accepted", [B])
    assert address.read(identity=BOT)["messages"]["7"]["state"] == "done"
    assert address.read(identity=ME)["seq"] == 0 and not address.read(identity=ME)["messages"]
    ring.write_done(["9"], identity=ME)
    assert set(address.read(identity=ME)["messages"]) == {"9"}
    assert set(address.read(identity=BOT)["messages"]) == {"7"}


def test_with_ringing_off_no_identity_has_a_ringer(rig):
    write_config(None, "[connector]\nring_chat = false\n")
    host = Host(rig)
    try:
        host.push(BOT)
        assert all(one.tools.ringer is None for one in host.comms.identities.all())
        assert host.provider.on_chat_session_as(A, BOT) is None
        assert address.read(identity=BOT)["session"] == A
        assert host.provider.reply_line(BOT) is None
    finally:
        host.close()


def test_a_departing_name_waits_no_longer_than_its_bound_on_a_stuck_ringer(rig, monkeypatch):
    monkeypatch.setattr(identities_mod, "RINGER_STOP_WAIT", 0.1)
    host = Host(rig)
    stopped = threading.Event()
    try:
        host.push(BOT)
        one = host.comms.identities.get(BOT)

        async def stuck():
            try:
                await asyncio.sleep(0.5)
            finally:
                stopped.set()

        one.tools.ringer.stop = stuck
        host.push()
        assert host.bound() == [ME] and not one.link.bound
    finally:
        host.close()
    assert stopped.is_set(), "provider shutdown waits for the departing ringer's stop"


def test_comms_status_lists_each_bound_app(rig, host):
    host.push(BOT)
    post(rig, BOT)
    assert wait_until(lambda: BOT in rig.daemon.bindings
                      and host.comms.identities.get(BOT).link.pending())
    _code, out = rig.cli(["status"])
    assert out.splitlines()[1:] == [
        f"app identity {ME}: bound through the connector, 0 unread",
        f"app identity {BOT}: bound through the connector, 1 unread"]


# --------------------------------------------------------------------------- the address files

def old_file(doc) -> bytes:
    path = address.old_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = doc if isinstance(doc, bytes) else address.dumps(doc)
    path.write_bytes(data)
    return data


def open_attempt(identity=ME):
    doc = ring.view(address.with_session(None, identity, A, 1_800_000_000.0))
    doc.update(floor=40, last_at="2026-11-29T10:00:00Z", seq=6)
    ring.claim(doc, identity=identity, session=A, ids=["41", "42"], now=1_800_000_000.0)
    return doc


def test_the_old_file_moves_whole_with_its_open_attempt():
    doc = open_attempt()
    data = old_file(doc)
    assert address.move_old() is None
    assert not address.old_path().exists()
    assert address.address_path(identity=ME).read_bytes() == data
    ring.close_open(identity=ME, clock=lambda: 1_800_000_000.0 + ring.RING_OPEN_MAX_S)
    got = address.read()
    assert got["attempt"] is None and got["seq"] == 7 and got["floor"] == 40
    assert {m: e["state"] for m, e in got["messages"].items()} == {"41": "done", "42": "done"}
    assert address.move_old() is None, "nothing is left to move"


def test_the_old_file_goes_to_its_own_identity_whatever_the_default_is():
    old_file(open_attempt("phone-app"))
    assert address.move_old() is None
    assert address.read(identity="phone-app")["session"] == A
    assert address.read(identity=ME) is None


def test_an_old_file_beside_a_new_one_is_left_and_a_row_says_so(rig):
    address.record_session(ME, B)
    data = old_file(open_attempt())
    host = Host(rig)
    try:
        assert address.old_path().read_bytes() == data
        assert address.read()["session"] == B
        row = host.rows()["old chat address"]
        assert row.level == "warn" and "has an address file of its own" in row.text
        assert A not in row.text
    finally:
        host.close()


def test_a_move_cut_before_the_removal_is_finished():
    data = old_file(open_attempt())
    address.address_path(identity=ME).parent.mkdir(parents=True)
    address.address_path(identity=ME).write_bytes(data)
    assert address.move_old() is None and not address.old_path().exists()


@pytest.mark.parametrize("doc", [b"not json", b"{}", b'{"identity": "../x"}',
                                 b'{"identity": 4}'])
def test_an_old_file_that_names_no_identity_is_left(doc):
    old_file(doc)
    assert "names no identity" in address.move_old()
    assert address.old_path().read_bytes() == doc


def test_the_provider_moves_the_old_address_at_its_start(rig):
    old_file({**open_attempt(), "attempt": None})
    host = Host(rig)
    try:
        assert not address.old_path().exists()
        assert address.read()["session"] == A and "old chat address" not in host.rows()
    finally:
        host.close()


def test_ensure_makes_a_file_with_no_session_once():
    address.ensure(BOT)
    doc = address.read(identity=BOT)
    assert doc["session"] is None and address.wake_state(doc, BOT) == "missing"
    assert json.loads(address.address_path(identity=BOT).read_text("utf-8")) == doc
    assert address.record_session(BOT, A) == "not-tested"
    address.ensure(BOT)
    assert address.read(identity=BOT)["session"] == A


def test_a_long_identity_has_a_file_of_its_own():
    one, two = "a" * 1000, "a" * 999 + "b"
    address.record_session(one, A)
    address.record_session(two, B)
    assert (address.read(identity=one)["session"], address.read(identity=two)["session"]) == (
        A, B)
    assert len(address.address_path(identity=one).name) < 200
    whole = "a" * address.NAME_MAX_CHARS
    assert address.address_path(identity=whole).name == f"{whole}.json"


def test_the_refusal_text_is_the_tools():
    assert "{name}" in tools_mod.IDENTITY_REFUSED_TEXT
