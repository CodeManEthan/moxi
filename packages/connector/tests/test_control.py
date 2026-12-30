"""The control socket: served from the daemon's start, `rpc.hello` first, `status`, the
probe's nonces, more methods by name, and HEALTH against it."""

from __future__ import annotations

import asyncio

import pytest
from kit import Fake, Running, echo_tool, http, provider

from moxi.terminal import pasted_line
from moxi_connector import checks
from moxi_connector.origin import Origin
from moxi_connector.provider import Gate, Provider

ORIGIN = Origin("door.example.net")


def started_host(make_host, **kw):
    return asyncio.run(make_host(**kw))


def said(row) -> tuple:
    return row.problem, row.fix_words, row.fix_command


ENABLE = ("run moxi connector enable, which gives a server that runs time to answer and "
          "then starts it again if it still doesn't answer. If the server answers but "
          "has to start again, run moxi connector disable, then moxi connector enable. "
          "Disabling revokes every grant")
RESTART = ("restart the connector's server with moxi services restart connector/server "
           "if services is installed. Restarting cuts the calls chat apps have in hand. "
           "Without services, " + ENABLE)
START = ("start the connector's server with moxi services start connector/server "
         "if services is installed. Without services, run moxi connector enable, "
         "which starts a server that is down")


def test_health_fails_with_no_daemon_and_passes_once_it_serves(make_host):
    row = checks.health()
    assert row.state == "fail" and "doesn't answer" in row.detail
    assert said(row) == (
        "Nothing listens on the connector's control socket, so its door may have stopped",
        f"If the server has stopped, {START}", None)
    with Running(started_host(make_host), ORIGIN):
        row = checks.health()
    assert row.state == "ok", row
    assert ORIGIN.url in row.detail
    assert checks.health().state == "fail"


@pytest.mark.parametrize(("raised", "words"), [
    ("Timeout", (
        "The connector's control socket gave no answer in time, so its door may be stuck or "
        "busy",
        f"Check again in a moment. If it still gives no answer, {RESTART}",
        ["moxi", "doctor", "connector"])),
    ("NotRpc", (
        "Something answered on the connector's control socket, but not with the door's "
        "status",
        f"A door left running from an older version answers this way: {RESTART}", None)),
    ("IpcError", (
        "Moxi could not use the connector's control socket, so whether its door serves is "
        "not known",
        f"Check again in a moment. If it still fails, {RESTART}",
        ["moxi", "doctor", "connector"])),
])
def test_health_says_what_the_socket_did_in_place_of_answering(monkeypatch, raised, words):
    from moxi import ipc

    def ask(*_args, **_kw):
        if raised == "NotRpc":
            raise ipc.NotRpc(b"HTTP/1.1 400", "not JSON-RPC")
        raise getattr(ipc, raised)("no answer")

    monkeypatch.setattr(checks, "ask", ask)
    row = checks.health()
    assert row.state == "fail"
    problem, fix_words, command = words
    assert said(row) == (problem, fix_words, pasted_line(command) if command else None)


APPLY_PORT = ("run moxi install connector to apply the new port to the server. "
              "If you use tunnel, run moxi tunnel repair to forward connector/mcp to "
              "the new port")


@pytest.mark.parametrize(("why", "words"), [
    ("port-taken", (
        "Another program holds the door's port, so the connector could not listen for chat "
        "apps",
        "Stop the program that holds the port, or set the connector's port to a free one "
        "with moxi config set connector port PORT, putting the free port in place of PORT. "
        f"Then {APPLY_PORT}",
        None)),
    ("bind-failed", (
        "The door could not listen on its port, so chat apps cannot reach the connector",
        "If the detail names a listener that is not the connector's own server, set the "
        "connector's port to a free one with moxi config set connector port PORT, putting "
        f"the free port in place of PORT. Then {APPLY_PORT}", None)),
    ("supervised", (
        "The door was started by hand while its server holds the port, so this start did "
        "not listen",
        "Leave the door to its server, which holds the port. If you changed the "
        f"connector's port, {APPLY_PORT}", None)),
    ("failed", (
        "The door could not use the socket its server handed it, so the connector could not "
        "listen",
        f"Check the server log and its socket configuration. Once the socket is fixed, {START}",
        None)),
])
def test_a_door_that_cannot_listen_leaves_a_record_with_its_words(config_file, monkeypatch,
                                                                  why, words):
    import moxi.log
    from moxi import doctor

    from moxi_connector import daemon, listen

    config_file("enabled = true\n")
    monkeypatch.setattr(moxi.log, "setup", lambda *args, **kw: None)
    monkeypatch.setattr(listen, "take",
                        lambda port: listen.Taken(None, why, f"{port} is held"))
    recorded = []
    monkeypatch.setattr(doctor, "record", lambda *a, **kw: recorded.append((a, kw)))
    assert daemon.main([]) == 1
    [(args, kw)] = recorded
    problem, fix_words, command = words
    assert args == ("connector", f"the door couldn't listen ({why}): 8452 is held")
    assert kw == {"key": daemon.LISTEN_RECORD, "problem": problem, "fix_words": fix_words,
                  "fix_command": command}


def test_status_tells_the_origin_the_port_and_the_providers(make_host, fake):
    gate = Gate(peer=lambda p: None, shell=lambda env: None)
    host = started_host(make_host, providers={
        "demo": provider(fake, echo_tool(fake), gate=gate),
        "other": provider(Fake(), echo_tool(Fake()), rows=())})
    with Running(host, Origin("door.example.net", 8443)) as d:
        got = checks.ask("status")
        assert got["url"] == "https://door.example.net:8443"
        assert got["public_port"] == 8443
        assert "known to reach only ports 443" in got["port_warning"]
        assert got["port"] == d.port
        assert {p["module"]: p["state"] for p in got["providers"]} == {
            "demo": "started", "other": "started"}
        assert got["clashes"] == {"echo": ["demo", "other"]}
        assert got["tools"] == [{"name": "facilitate", "provider": "connector",
                                 "title": None}]
        assert ["demo bound", "ok", "the fake is up"] in got["rows"]
        assert ["tool echo", "fail", "declared by demo and other; served by neither"] \
            in got["rows"]
        assert got["gates"] == ["demo"]


def test_status_gives_each_served_tool_its_title_or_none(make_host, fake):
    from moxi_connector.provider import Result, Tool

    async def fine(args, ctx):
        return Result("fine")

    host = started_host(make_host, providers={"demo": provider(
        fake, echo_tool(fake), Tool("named", "x", {}, fine, title="A named tool"))})
    with Running(host, ORIGIN):
        got = checks.ask("status")
    assert [t for t in got["tools"] if t["provider"] == "demo"] == [
        {"name": "echo", "provider": "demo", "title": None},
        {"name": "named", "provider": "demo", "title": "A named tool"}]
    assert all(set(t) == {"name", "provider", "title"} for t in got["tools"])


def test_status_with_no_origin_names_none(make_host):
    with Running(started_host(make_host), None):
        got = checks.ask("status")
    assert got["url"] is None and got["port_warning"] is None


def test_a_call_before_the_hello_is_refused(make_host):
    from moxi import ipc

    with Running(started_host(make_host), ORIGIN):
        with ipc.connect(ipc.address("connector", "control"), timeout_s=2) as client:
            with pytest.raises(ipc.RpcError) as got:
                client.call("status", None, timeout_s=2)
    assert got.value.code == -32002


def test_an_unknown_method_is_method_not_found(make_host):
    from moxi import ipc

    with Running(started_host(make_host), ORIGIN):
        with pytest.raises(ipc.RpcError) as got:
            checks.ask("grants")
    assert got.value.code == -32601


def test_more_methods_join_by_name_and_see_the_peer(make_host):
    import os

    seen = []

    async def mint_code(peer, params):
        seen.append((peer.pid, peer.uid, params))
        return {"code": "not-a-real-one"}

    with Running(started_host(make_host), ORIGIN, methods={"mint_code": mint_code}) as d:
        assert checks.ask("mint_code", {"label": "phone"}) == {"code": "not-a-real-one"}
        with pytest.raises(ValueError):
            d.daemon.control.register("status", mint_code)
    # Windows has no user ids; the pipe's peer carries none there.
    uid = os.getuid() if hasattr(os, "getuid") else None
    assert seen == [(os.getpid(), uid, {"label": "phone"})]


def test_the_stop_method_sets_the_serve_event_and_refuses_parameters(make_host):
    from moxi import ipc
    from moxi_connector.daemon import _stop_method

    stopping = asyncio.Event()
    with Running(started_host(make_host), ORIGIN,
                 methods={"stop": _stop_method(stopping)}):
        assert checks.ask("stop") == {"stopping": True}
        assert stopping.is_set()
        with pytest.raises(ipc.RpcError) as got:
            checks.ask("stop", {"now": True})
    assert got.value.code == -32602


def test_the_probe_sees_only_a_nonce_it_registered(make_host):
    with Running(started_host(make_host), ORIGIN) as d:
        nonce = checks.ask("probe_expect")["nonce"]
        assert checks.ask("probe_seen", {"nonce": nonce}) == {"seen": False}
        # A value nobody registered is ignored, and can't be asked about after.
        http(d.port, "GET", "/anything", headers={"X-Moxi-Probe": "planted"})
        assert checks.ask("probe_seen", {"nonce": "planted"}) == {"seen": False}
        # The registered one is seen even on a request the Host gate refuses: the
        # sighting says the request reached this process, nothing more.
        status, _, _ = http(d.port, "GET", "/.well-known/oauth-protected-resource/mcp",
                            host="elsewhere.example", headers={"X-Moxi-Probe": nonce})
        assert status == 421
        assert checks.ask("probe_seen", {"nonce": nonce}) == {"seen": True}


def test_probe_seen_refuses_bad_params(make_host):
    from moxi import ipc

    with Running(started_host(make_host), ORIGIN):
        with pytest.raises(ipc.RpcError) as got:
            checks.ask("probe_seen", {"nonce": 5})
    assert got.value.code == -32602


def test_the_probe_keeps_four_nonces_for_a_minute():
    from moxi_connector.probe import Probes

    now = [0.0]
    probes = Probes(clock=lambda: now[0])
    first = probes.expect()
    rest = [probes.expect() for _ in range(4)]
    assert not probes.saw(first)                # the fifth dropped the oldest
    assert probes.saw(rest[0]) and probes.seen(rest[0])
    now[0] = 61.0
    assert not probes.seen(rest[0])             # past its minute
    assert not probes.saw(rest[1])
    assert not probes.saw(None) and not probes.saw("")


def test_the_control_socket_closes_with_the_daemon(make_host):
    from moxi import ipc

    with Running(started_host(make_host), ORIGIN):
        pass
    with pytest.raises(ipc.IpcError):
        checks.ask("status", wait=0.5)


# -- the label at the mint, in the process ----------------------------------------------------

def _minting():
    from types import SimpleNamespace

    from signin_kit import CALLBACKS

    from moxi_connector import codes, grants
    from moxi_connector.calllog import MemoryLog
    from moxi_connector.oauth import OAuth
    from moxi_connector.providers import Registry

    reg = Registry.of({"comms": Provider(
        identity="caller", gate=Gate(peer=lambda p: None, shell=lambda env: None),
        on_identities=lambda ids: None, check_identity=lambda name: None)})
    asyncio.run(reg.start({}))
    oauth = OAuth(grants.Store(), MemoryLog(), callbacks={"claude": CALLBACKS})
    mint = codes.mint_method(oauth, reg)
    key = codes.mint_key_method(oauth, reg, lambda: ORIGIN.resource)
    peer = SimpleNamespace(pid=4242)
    return (oauth, reg, lambda p: asyncio.run(mint(peer, p)),
            lambda p: asyncio.run(key(peer, p)))


def _grant(oauth, label, *, app="claude"):
    from moxi_connector import grants

    cid = "client-" + grants.new_token()[:8]
    oauth.store.add_client(cid, {"client_name": "Claude"}, None)
    return oauth.store.add_grant(cid, label=label, resource=ORIGIN.resource,
                                 access_hash=grants.digest(grants.new_token()),
                                 refresh_hash=grants.digest(grants.new_token()), app=app)


def test_the_process_refuses_a_code_without_a_label_while_a_label_is_on():
    from moxi import ipc
    from moxi_connector import codes, facilitate

    oauth, reg, mint, key = _minting()
    gid = _grant(oauth, "phone")
    reg.facilitate.switches.turn(gid, on=True, entry=facilitate.entry_of(
        oauth.store.grant(gid)))
    with pytest.raises(ipc.RpcError) as got:
        mint({})
    assert got.value.code == codes.REFUSED and got.value.data == {"check": "label"}
    assert got.value.message.startswith("Name this sign-in with --label: phone already")
    with pytest.raises(ipc.RpcError) as got:
        mint({"label": "PHONE"})
    assert got.value.message.startswith("Did you mean phone?")
    assert oauth.codes.count() == 0
    rows = [r for r in oauth.calllog.rows if r["kind"] == "code-refused"]
    assert [r["check"] for r in rows] == ["label", "label"]
    assert mint({"label": "phone"})["label"] == "phone"
    assert mint({"label": "tablet"})["label"] == "tablet"
    # A key needs no label while only sign-ins are on.
    assert key({"identity": "muse"}).get("label") is None


def test_the_process_refuses_a_code_without_a_label_while_a_sign_in_is_on_by_its_id():
    from moxi import ipc

    oauth, reg, mint, _ = _minting()
    gid = _grant(oauth, None)
    reg.facilitate.switches.turn(gid, on=True)
    with pytest.raises(ipc.RpcError) as got:
        mint({"label": None})
    assert f"Facilitate mode is on for sign-in {gid} (no label" in got.value.message
    oauth.store.revoke(gid, by="test")
    assert mint({})["label"] is None


def test_the_process_refuses_a_key_without_a_label_while_a_keys_label_is_on():
    from moxi import ipc
    from moxi_connector import facilitate

    oauth, reg, _, key = _minting()
    reg.facilitate.switches.turn("0a1b2c3d", on=True,
                                 entry=facilitate.Entry("muse", "key", None, "muse"))
    with pytest.raises(ipc.RpcError) as got:
        key({"identity": "muse"})
    assert got.value.data == {"check": "label"}
    assert oauth.store.view()["grants"] == {}
    [row] = [r for r in oauth.calllog.rows if r["kind"] == "key-refused"]
    assert row["check"] == "label"
    assert key({"label": "muse", "identity": "muse"})["label"] == "muse"


def test_the_daemon_brings_the_facilitate_file_over_before_it_serves(make_host):
    import json

    from signin_kit import CALLBACKS

    from moxi_connector import facilitate, grants
    from moxi_connector.oauth import OAuth

    host = started_host(make_host)
    host.signin = OAuth(grants.Store(), host.calllog, callbacks={"claude": CALLBACKS})
    host.registry.facilitate.kept = host.kept_grants
    gid = _grant(host.signin, "phone")
    switches = host.registry.facilitate.switches
    switches.path.parent.mkdir(parents=True, exist_ok=True)
    switches.path.write_text(json.dumps({"on": [gid]}))
    with Running(host, ORIGIN):
        stored = json.loads(switches.path.read_text())
    assert stored == {"on": [gid], "labels": [
        facilitate.Entry("phone", "sign-in", "claude", None).as_json()]}
