"""The host against comms' provider, as the workspace installs both: comms' four tools and
its mint gate loaded through `moxi.connector.providers`, over comms' own in-process test
daemon.

These are the checks neither package can make alone. The host's code imports nothing of
comms, and comms reaches the host only through `moxi.modules.load`. This test owns both
sides: it takes comms' provider from the entry point, as the daemon does, and it takes
comms' test rig (its `rig` fixture and the fixtures that put comms' roots under tmp) from
comms' test kit, loaded by path at run time. The fakes of the gate's process walk are set
on comms' modules by their dotted names. Outside a workspace checkout with comms' tests
beside this package, the module skips.

The rig runs on comms' `local` record: the provider loaded from the entry point sends
through comms' send path with no record handed in, which opens the configured record, the
`comms.db` under the test's comms home, where the rig's daemon reads it.
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import jsonschema
import pytest
from conftest import ORIGIN
from kit import (CLAUDE, HTTPX, Running, call, hang_up, http, initialize, request, rpc,
                 wait_for)
from signin_kit import CALLBACK, CALLBACKS, Clock, Door, pending_of, pkce, query_of

from moxi import ipc, modules
from moxi_connector import checks, cli, codes, doctor, grants
from moxi_connector.app import Front, Host, build_app
from moxi_connector.calllog import MemoryLog
from moxi_connector.codes import mint_method
from moxi_connector.oauth import OAuth
from moxi_dev.testing import PROC_WAIT_S

COMMS_TESTS = Path(__file__).resolve().parents[2] / "comms" / "tests"

if not modules.load("comms").ok or not (COMMS_TESTS / "conftest.py").is_file():
    pytest.skip("comms and its tests aren't beside this package; the joins run in the "
                "workspace", allow_module_level=True)

#: Every value a tool answers here, with the facilitate reminder added, is checked against
#: the schema the door lists for it.
pytestmark = pytest.mark.usefixtures("reminded_values")


def _comms_rig():
    """comms' test kit, its `conftest.py`, as a module of its own name."""
    spec = importlib.util.spec_from_file_location("comms_test_rig",
                                                  COMMS_TESTS / "conftest.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


RIG = _comms_rig()
# comms' fixtures, for this module: the test's profile directory and its roots there, its
# default operator name, its reserve step scoped, its socket unit read as unknown, every
# thread a test starts ended at its teardown, the rig.
profile, env, operator_name, installs, unit_read, threads_end, rig = (
    RIG.profile, RIG.env, RIG.operator_name, RIG.installs, RIG.unit_read, RIG.threads_end,
    RIG.rig)


@pytest.fixture
def backend():
    """The rig's record: comms' `local` one, which the provider's sends open too."""
    return "local"


def comms(name: str):
    """One of comms' modules, by its name under `moxi_comms`."""
    return importlib.import_module(f"moxi_comms.{name}")


ME = "claude-app"
NAMES = ["agents", "send", "check_messages", "send_and_wait"]
CODE_SHAPE = re.compile(r"[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}")
PID = os.getpid()
SHELL_VARS = ("MOXI_COMMS_OPERATOR", "MOXI_COMMS_NAME", "MOXI_COMMS_CLAIM_SOCKET")


def kinds(rows, kind):
    return [r for r in rows if r.get("kind") == kind]


def validate_result(got, schemas, name):
    """`got`, one tool result, validated against the schema the door listed for `name`."""
    jsonschema.validate(got["structuredContent"], schemas[name])
    return got


# -- the host over the providers installed ----------------------------------------------------

@pytest.fixture
def registry(rig):
    """The providers this environment installs, loaded from `moxi.connector.providers` and
    started on the test's roots, comms' among them; stopped at the end. The read tools'
    providers load beside comms in the workspace, so a check of the tools served reads
    comms' own."""
    from moxi_connector.providers import Registry

    found = Registry.from_group()
    asyncio.run(found.start(dict(os.environ)))
    yield found
    asyncio.run(found.stop())


def comms_entry(registry):
    [entry] = [e for e in registry.entries if e.module == "comms"]
    return entry


def bound(registry):
    """Wait for comms' identity to be bound, as its own status row says."""
    wait_for(lambda: any(r.name == "comms identity" and r.level == "ok"
                         for r in registry.status_rows()))


def pending() -> list[str]:
    """The ids comms' provider holds pushed and unread for its identity."""
    return [str(p["message_id"]) for p in comms("connector").COMMS.link.pending()]


def unread(rig) -> set[str]:
    """The ids the rig's daemon handed comms' identity and has not had acked: pushed,
    held in a digest not yet settled, or put back after a failed write."""
    b = rig.daemon.bindings.get(ME)
    return set() if b is None else {str(i) for i in b.delivered - b.handled}


def post(rig, text, *, author="planner@proj-a", interrupt=False):
    body = comms("machine_line").compose([ME], text, interrupt=interrupt)
    return str(rig.record.post_as_identity(author, rig.names_channel, body).id)


@pytest.fixture
def running(registry):
    """`with running as d`: a daemon on loopback over the installed providers, with the real
    sign-in and `mint_code` on its control socket."""
    host = Host(registry, calllog=MemoryLog())
    oauth = OAuth(grants.Store(), host.calllog, callbacks={"claude": CALLBACKS})
    host.signin, host.redirect_uris = oauth, CALLBACKS
    return Running(host, ORIGIN, methods={"mint_code": mint_method(oauth, registry)})


@pytest.fixture
def door(registry):
    """`await door()`: the door in process over the installed providers, with the real
    sign-in. A test closes it (`await d.close()`)."""

    async def make():
        host = Host(registry, calllog=MemoryLog())
        clock = Clock()
        oauth = OAuth(grants.Store(), host.calllog, callbacks={"claude": CALLBACKS}, clock=clock)
        host.signin, host.redirect_uris = oauth, CALLBACKS
        app = build_app(ORIGIN, host)
        await app.start()
        return Door(Front(app, host), oauth, clock)

    return make


# -- comms' process walk, faked ----------------------------------------------------------------

#: The fake table's other processes, numbered from this one's so none is this one: a
#: terminal, a session's harness, and a parent that can't be read.
TERMINAL, HARNESS, GONE = PID + 1, PID + 2, PID + 3
#: The one live claim: a session whose harness is HARNESS, as comms' gate tests have it.
SESSION = [("claude-planner", {"roots": [{"pid": HARNESS, "start": "s-harness",
                                          "reach": "tree"}]})]
#: Where this process sits in the fake table: under a terminal, under the session's
#: harness, or under a parent the walk can't read.
WALKS = {
    "outside": {1: (0, "s1"), TERMINAL: (1, "s-terminal"), PID: (TERMINAL, "s-me")},
    "inside": {1: (0, "s1"), HARNESS: (1, "s-harness"), PID: (HARNESS, "s-me")},
    "unplaced": {1: (0, "s1"), PID: (GONE, "s-me")},
}


@pytest.fixture
def walk(monkeypatch):
    """`walk(where)`: comms' gate walks a fake process table in which this process sits
    `where`, against the one live claim `SESSION`."""
    view = comms("membership").ProcView

    class Table(view):
        def __init__(self, rows):
            super().__init__(root="")
            self.rows = rows

        def stat(self, pid):
            return self.rows.get(int(pid))

    def place(where):
        monkeypatch.setattr("moxi_comms.membership.DEFAULT_PROC", Table(WALKS[where]))
        monkeypatch.setattr("moxi_comms.claimfile.live_records",
                            lambda proc=None: list(SESSION))

    return place


@pytest.fixture
def shell(monkeypatch, config_file):
    """`shell(**env)`: the switch on, and the verb's shell carrying exactly `env` of comms'
    stamps."""

    def make(**stamps):
        config_file("enabled = true\n")
        for key in SHELL_VARS:
            monkeypatch.delenv(key, raising=False)
        for key, value in stamps.items():
            monkeypatch.setenv(key, value)

    return make


def verb(capsys, label="phone"):
    code = cli.main(["code", "--label", label])
    out = capsys.readouterr()
    return code, out.out, out.err


# -- the mint gate: comms' gate on the control socket and in the verb ------------------------

def test_the_registry_loads_comms_with_its_gate_from_the_entry_point(registry):
    entry = comms_entry(registry)
    assert entry.state == "started" and entry.distribution == "moxi-comms"
    assert entry.provider.reply_key == "wake" and callable(entry.provider.reply_line)
    assert comms("connector").COMMS.tools.tells_wake is False
    gates = dict(registry.gates())
    assert gates["comms"] is entry.provider.gate
    gate = comms("connector.gate")
    assert (gates["comms"].peer, gates["comms"].shell) == (gate.peer, gate.shell)
    assert [name for name, (module, _) in registry.tools().items()
            if module == "comms"] == NAMES


def test_comms_reply_line_names_its_identity_and_no_other_call_chat(registry):
    line = comms_entry(registry).provider.reply_line(None)
    assert line is not None and f"startup identifier is {ME}" in line
    assert comms_entry(registry).provider.reply_line("call-chat") is None


@pytest.mark.parametrize("word", ["failing", "fell-back", "missing", "stale"])
@pytest.mark.parametrize("length", [10, 64, 1000])
def test_comms_line_reaches_an_answer_in_every_state_whatever_its_identitys_length(
        rig, word, length):
    """64 characters is the longest identifier `startup` takes, and is shown whole. The
    config sets no limit, so a longer name is cut and the rest of the line still comes."""
    from moxi_connector.provider import IDENTIFIER_MAX_CHARS, Provider
    from moxi_connector.providers import Registry

    address, config = comms("chat_address"), comms("config")
    me = "a" * length
    config.check_text(f'[connector]\nidentity = "{me}"\n')
    first, second = "session_" + "d4" * 12, "session_" + "a1" * 12
    if word != "missing":
        address.record_session(me, first, names=(me,))

    def change(doc):
        if word == "fell-back":
            address.ended(doc, first, address.ACCEPTED, 0)
            doc = address.with_session(doc, me, second, 0)
        address.ended(doc, doc["session"],
                      address.BAD if word == "failing" else address.GONE, 0, "archived")
        return doc

    if word != "missing":
        address.update(change, name=me, names=(me,))
    assert address.wake_state(address.read(name=me, names=(me,)), me) == word
    state, provider = comms("connector").build()
    state.config, state.env = config.ConnectorConfig(identity=me), dict(os.environ)
    asked = Registry.of({"comms": Provider(reply_key=provider.reply_key,
                                           reply_line=provider.reply_line)})

    async def main():
        await asked.start({})
        got = await asked.reply_lines(None)
        await asked.stop()
        return got

    line = asyncio.run(main())["wake"]
    before, _, after = address.wake_line(me, names=(me,)).partition(me)
    assert line.startswith(before) and line.endswith(after)
    shown = line[len(before):len(line) - len(after)]
    if length <= IDENTIFIER_MAX_CHARS:
        assert shown == me
    else:
        assert shown.endswith("a…") and me.startswith(shown[:-1])


def test_new_comms_keeps_its_own_line_with_an_older_connector():
    connector = comms("connector")
    current = modules.load("connector", interface=9).api

    class OldApi:
        def __getattr__(self, name):
            if name == "REPLY_LINE_MAX_CHARS":
                raise AttributeError(name)
            return getattr(current, name)

    state, provider = connector.build(OldApi())
    assert provider.reply_key is None and provider.reply_line is None
    assert not connector.has_reply_line(state.api)


@pytest.mark.parametrize("where", ["inside", "unplaced"])
def test_comms_gate_refuses_a_mint_from_inside_a_session_or_from_where_it_cant_tell(
        running, walk, where):
    walk(where)
    with running as d:
        with pytest.raises(ipc.RpcError) as e:
            checks.ask("mint_code", {"label": "phone"})
        assert e.value.code == codes.REFUSED
        assert e.value.message == comms("connector.gate").PEER_REFUSED
        assert e.value.data == {"check": "peer", "module": "comms"}
        assert d.host.signin.codes.count() == 0
    [row] = kinds(d.host.calllog.rows, "code-refused")
    assert (row["check"], row["module"], row["pid"]) == ("peer", "comms", PID)
    assert kinds(d.host.calllog.rows, "code-minted") == []


def test_comms_gate_lets_a_mint_through_from_outside_every_session(running, walk):
    walk("outside")
    with running as d:
        got = checks.ask("mint_code", {"label": "desk"})
        assert CODE_SHAPE.fullmatch(got["code"]) and got["label"] == "desk"
        assert d.host.signin.codes.count() == 1
    [row] = kinds(d.host.calllog.rows, "code-minted")
    assert row["pid"] == PID and got["code"] not in json.dumps(d.host.calllog.rows)


def test_the_verb_mints_in_the_operators_own_shell_outside_every_session(
        running, walk, shell, capsys):
    walk("outside")
    shell(MOXI_COMMS_OPERATOR="900001")
    with running as d:
        code, out, err = verb(capsys)
        assert code == 0, err
        assert CODE_SHAPE.fullmatch(out.splitlines()[0])
        assert d.host.signin.codes.count() == 1


def test_the_verb_passes_on_comms_socket_refusal_for_a_shell_inside_a_session(
        running, walk, shell, capsys):
    """The shell check is early honesty; the socket's walk is the gate. A shell that looks
    like the operator's but sits in a session's tree is refused by the walk."""
    walk("inside")
    shell(MOXI_COMMS_OPERATOR="900001")
    with running as d:
        code, out, err = verb(capsys)
        assert code == cli.NOPERM and out == ""
        assert comms("connector.gate").PEER_REFUSED in err
        assert d.host.signin.codes.count() == 0


@pytest.mark.parametrize("stamps, says", [
    ({"MOXI_COMMS_OPERATOR": "900001", "MOXI_COMMS_NAME": "planner"},
     "This shell is inside the agent session planner (MOXI_COMMS_NAME or a claim socket "
     "is set)."),
    ({"MOXI_COMMS_OPERATOR": "900001", "MOXI_COMMS_CLAIM_SOCKET": "/nowhere/claim.sock"},
     "This shell is inside the agent session that holds this shell's claim socket "
     "(MOXI_COMMS_NAME or a claim socket is set)."),
    ({}, "This shell carries no operator stamp: MOXI_COMMS_OPERATOR is not set."),
], ids=["session-name", "claim-socket", "no-operator"])
def test_the_verb_refuses_a_shell_comms_gate_refuses_naming_the_check(
        running, walk, shell, capsys, stamps, says):
    walk("outside")
    shell(**stamps)
    with running as d:
        code, out, err = verb(capsys)
        assert code == cli.NOPERM and out == ""
        assert says in err
        assert d.host.signin.codes.count() == 0
    # Refused before the socket was asked: the daemon wrote no refusal of its own.
    assert kinds(d.host.calllog.rows, "code-refused") == []


# -- the whole sign-in, then comms' tools through /mcp ------------------------------------------

def mcp_over(port: int, access: str, body: dict) -> dict:
    """One `POST /mcp` to the door on loopback as Claude-User: its JSON-RPC result."""
    status, _, raw = http(port, "POST", "/mcp", headers={
        "User-Agent": CLAUDE, "Authorization": f"Bearer {access}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream"}, body=json.dumps(body).encode())
    assert status == 200, raw
    return json.loads(raw)["result"]


def sign_in_over(port: int) -> str:
    """The whole sign-in on loopback: registration, the page, a code from the control
    socket, the form, the 303 and `/token`. Its access token."""
    status, _, body = http(port, "POST", "/register", headers={
        "User-Agent": HTTPX, "Content-Type": "application/json"},
        body=json.dumps({"redirect_uris": [CALLBACK], "client_name": "Claude",
                         "token_endpoint_auth_method": "none"}).encode())
    assert status == 201, body
    client = json.loads(body)
    verifier, challenge = pkce()
    query = urlencode({"client_id": client["client_id"], "redirect_uri": CALLBACK,
                       "response_type": "code", "code_challenge": challenge,
                       "code_challenge_method": "S256", "state": "s-1"})
    status, _, body = http(port, "GET", "/authorize?" + query)
    assert status == 200, body
    typed = checks.ask("mint_code", {"label": "phone"})["code"]
    form = urlencode({"pending": pending_of(body), "code": typed}).encode()
    status, heads, body = http(port, "POST", "/authorize", body=form, headers={
        "Origin": ORIGIN.page_origin, "Sec-Fetch-Site": "same-origin",
        "Content-Type": "application/x-www-form-urlencoded"})
    assert status == 303, body
    back = query_of(heads["location"])
    assert back["state"] == "s-1" and back["iss"] == ORIGIN.issuer
    started = time.perf_counter()
    status, _, body = http(port, "POST", "/token", headers={
        "User-Agent": HTTPX, "Content-Type": "application/x-www-form-urlencoded"},
        body=urlencode({"grant_type": "authorization_code", "code": back["code"],
                        "redirect_uri": CALLBACK, "client_id": client["client_id"],
                        "code_verifier": verifier}).encode())
    assert time.perf_counter() - started < 1.0
    assert status == 200, body
    return json.loads(body)["access_token"]


def schemas_over(port: int, access: str) -> dict:
    """Each comms tool's schema from this door's `tools/list`."""
    listed = mcp_over(port, access, rpc("tools/list"))["tools"]
    return {tool["name"]: tool["outputSchema"] for tool in listed
            if tool["name"] in NAMES}


async def schemas_through(d, access) -> dict:
    """Each comms tool's schema from an in-process door's `tools/list`."""
    listed = (await request(d.front, "POST", "/mcp", rpc("tools/list"),
                            headers=access)).json()["result"]["tools"]
    return {tool["name"]: tool["outputSchema"] for tool in listed
            if tool["name"] in NAMES}


def test_the_full_sign_in_then_comms_tools_reach_the_daemon(running, walk, registry, rig):
    shim = rig.shim(name="planner", scope="proj-a", project="proj-a")
    bound(registry)
    walk("outside")
    with running as d:
        status, heads, _ = http(d.port, "POST", "/mcp", body=json.dumps(initialize()).encode(),
                                headers={"User-Agent": CLAUDE,
                                         "Content-Type": "application/json"})
        assert status == 401 and "resource_metadata=" in heads["www-authenticate"]
        access = sign_in_over(d.port)
        assert "tools" in mcp_over(d.port, access, initialize())["capabilities"]

        # tools/list: comms' four tools, each with its title and truthful annotations.
        listed = [t for t in mcp_over(d.port, access, rpc("tools/list", rid=2))["tools"]
                  if t["name"] in NAMES]
        assert [t["name"] for t in listed] == NAMES
        schemas = {tool["name"]: tool["outputSchema"] for tool in listed}
        hints = {t["name"]: t["annotations"] for t in listed}
        assert {n: h["readOnlyHint"] for n, h in hints.items()} == {
            "agents": True, "send": False, "check_messages": False, "send_and_wait": False}
        assert all(h["destructiveHint"] is False and h["openWorldHint"] is False
                   for h in hints.values())
        assert all(t["title"] and t["inputSchema"]["type"] == "object" for t in listed)

        # agents: who can be messaged, as the rig's daemon knows them.
        got = validate_result(mcp_over(d.port, access, call("agents", rid=3)), schemas,
                              "agents")
        assert not got["isError"], got
        names = {r["name"] for r in got["structuredContent"]["agents"]}
        assert {"planner@proj-a", ME} <= names

        # send: posted as the connector's identity and delivered to the planner now.
        got = validate_result(mcp_over(d.port, access, call("send", {
            "to": "planner@proj-a", "text": "from the phone", "posture": "none"}, rid=4)),
                              schemas, "send")
        assert not got["isError"], got
        sent = got["structuredContent"]
        assert [(r["name"], r["delivery"]) for r in sent["recipients"]] == [
            ("planner@proj-a", "live")]
        assert "planner@proj-a: delivered now" in got["content"][0]["text"]
        mid = sent["message_id"]
        RIG.wait_for_payload(shim, mid)
        assert rig.record.get_message(mid).author_id == ME

        # check_messages: read means written. The answer reaches the client, the door
        # runs comms' settle with True, and the daemon has nothing unread for the name.
        ids = [post(rig, f"m{i}") for i in range(2)]
        wait_for(lambda: pending() == ids)
        wait_for(lambda: unread(rig) == set(ids))
        got = validate_result(mcp_over(d.port, access, call("check_messages", rid=5)),
                              schemas, "check_messages")
        assert [m["id"] for m in got["structuredContent"]["messages"]] == ids[::-1]
        wait_for(lambda: not unread(rig))
        got = validate_result(mcp_over(d.port, access, call("check_messages", rid=6)),
                              schemas, "check_messages")
        assert got["structuredContent"]["messages"] == []
        wake = got["structuredContent"]["wake"]
        assert got["content"][0]["text"] == f"No unread messages.\n\n{wake}"
    calls = [r for r in d.host.calllog.rows if r.get("kind") == "request"
             and r.get("route") == "mcp" and r.get("tool")]
    assert {r["tool"] for r in calls} == {"agents", "send", "check_messages"}
    assert all(r["user_agent"] == CLAUDE for r in calls if "user_agent" in r)


def test_a_failed_write_leaves_comms_messages_unread(door, registry, rig):
    bound(registry)
    ids = [post(rig, f"m{i}") for i in range(2)]
    wait_for(lambda: pending() == ids)

    async def main():
        d = await door()
        _, tokens = await d.page_sign_in()
        access = [("authorization", f"Bearer {tokens['access_token']}")]
        schemas = await schemas_through(d, access)
        # The client went away before the final body: comms' settle runs with False.
        await request(d.front, "POST", "/mcp", call("check_messages"), headers=access,
                      send_fails=True)
        assert unread(rig) == set(ids)
        deadline = time.monotonic() + PROC_WAIT_S
        while pending() != ids:
            assert time.monotonic() < deadline, pending()
            await asyncio.sleep(0.01)
        got = await request(d.front, "POST", "/mcp", call("check_messages"), headers=access)
        result = validate_result(got.json()["result"], schemas, "check_messages")
        assert [m["id"] for m in result["structuredContent"]["messages"]] == ids[::-1]
        await d.close()

    asyncio.run(main())
    wait_for(lambda: not unread(rig))


def test_a_sign_in_that_names_an_app_name_reads_only_that_names_mail(rig, registry, door):
    """comms on a host offering interface 11: a sign-in whose code names `gemini-app`
    reads that name's mail, bound once the host pushes its identity, and a sign-in that
    names none still reads the default name's."""
    bound(registry)
    mine = post(rig, "for the default")
    wait_for(lambda: pending() == [mine])
    body = comms("machine_line").compose(["gemini-app"], "for gemini")
    theirs = str(rig.record.post_as_identity("planner@proj-a", rig.names_channel, body).id)

    async def read(d, identity):
        _, tokens = await d.sign_in(identity=identity)
        access = [("authorization", f"Bearer {tokens['access_token']}")]
        schemas = await schemas_through(d, access)
        assert set(NAMES) <= set(schemas)
        got = await request(d.front, "POST", "/mcp", call("check_messages"), headers=access)
        result = validate_result(got.json()["result"], schemas, "check_messages")
        return [m["id"] for m in result["structuredContent"]["messages"]]

    async def main():
        d = await door()
        provider = comms("connector").COMMS
        assert await asyncio.to_thread(provider.check_identity, "gemini-app") is None
        assert await asyncio.to_thread(provider.check_identity, "grok-bot") is not None
        for thread in registry.push_identities(frozenset({None, "gemini-app"})):
            await asyncio.to_thread(thread.join, PROC_WAIT_S)
        link = provider.apps.get("gemini-app").link
        await asyncio.to_thread(wait_for, link.pending)
        assert await read(d, "gemini-app") == [theirs]
        assert await read(d, None) == [mine]
        await d.close()

    asyncio.run(main())


# -- a caller that hangs up, on a real socket ---------------------------------------------------

def sent_by_me(rig) -> str | None:
    """The id of the last message comms' identity posted, or None."""
    return next((str(m.id) for m in reversed(rig.record.history(rig.names_channel))
                 if m.author_id == ME), None)


def tool_rows(d, name):
    return [r for r in d.host.calllog.rows if r.get("kind") == "request"
            and r.get("tool") == name]


def test_a_caller_that_hangs_up_mid_wait_frees_the_slot_and_the_late_reply_stays_unread(
        running, walk, registry, rig):
    """Funnel or Claude's tool timeout cuts a long `send_and_wait`; the agent replies
    after. The host cancels the wait at the hang-up, so its slot frees at once, and the
    reply, which no answer carried, comes through `check_messages` unread."""
    rig.shim(name="planner", scope="proj-a", project="proj-a")
    bound(registry)
    walk("outside")
    tools = comms("connector").COMMS.tools
    with running as d:
        access = sign_in_over(d.port)
        schemas = schemas_over(d.port, access)
        hang_up(d.port, call("send_and_wait", {"to": "planner@proj-a", "text": "ok?",
                                               "wait_s": 60}, rid=8),
                token=access, until=lambda: tools.waiting == 1 and sent_by_me(rig))
        cut = time.monotonic()
        wait_for(lambda: tools.waiting == 0, within=PROC_WAIT_S)
        assert time.monotonic() - cut < 5               # well before the 60 s asked
        wait_for(lambda: tool_rows(d, "send_and_wait"))
        mid = sent_by_me(rig)
        late = str(rig.post_as("planner@proj-a", [ME], "the late reply", reply_to=mid).id)
        wait_for(lambda: late in pending())
        got = validate_result(mcp_over(d.port, access, call("check_messages", rid=9)),
                              schemas, "check_messages")
        shown = [m["id"] for m in got["structuredContent"]["front"]]
        assert late in shown
        wait_for(lambda: not unread(rig))
    [row] = tool_rows(d, "send_and_wait")
    assert row["dropped"] is True


@pytest.fixture
def slow_link(monkeypatch):
    """`slow_link(method, after=0)`: after `after` immediate calls, comms' link answers
    `method` 1.5 s late from then on; the event is set when a late call has begun."""
    link = comms("connector").COMMS.link

    def make(method: str, *, after: int = 0) -> threading.Event:
        began = threading.Event()
        real = getattr(link, method)
        calls = 0

        def late(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls <= after:
                return real(*args, **kwargs)
            began.set()
            time.sleep(1.5)
            return real(*args, **kwargs)

        monkeypatch.setattr(link, method, late)
        return began

    return make


def hang_up_on_check_messages(d, access, rig, began, *, interrupt=False):
    ids = [post(rig, f"m{i}", interrupt=interrupt) for i in range(2)]
    wait_for(lambda: pending() == ids)
    hang_up(d.port, call("check_messages", rid=8), token=access, until=began.is_set)
    wait_for(lambda: tool_rows(d, "check_messages"))
    return ids


def test_a_caller_that_hangs_up_on_check_messages_leaves_its_messages_unread(
        running, walk, registry, rig, slow_link):
    """The hang-up lands after comms opened the front digest and registered its settle
    while it reads the backlog: the host settles False, and the messages wait again."""
    bound(registry)
    walk("outside")
    with running as d:
        access = sign_in_over(d.port)
        schemas = schemas_over(d.port, access)
        began = slow_link("unread", after=1)
        ids = hang_up_on_check_messages(d, access, rig, began, interrupt=True)
        [row] = tool_rows(d, "check_messages")
        assert row["dropped"] is True
        assert unread(rig) == set(ids)
        wait_for(lambda: pending() == ids)
        got = validate_result(mcp_over(d.port, access, call("check_messages", rid=9)),
                              schemas, "check_messages")
        assert [m["id"] for m in got["structuredContent"]["front"]] == ids[::-1]
        wait_for(lambda: not unread(rig))


def test_a_caller_that_hangs_up_while_comms_opens_the_digest_leaves_its_messages_unread(
        running, walk, registry, rig, slow_link):
    bound(registry)
    walk("outside")
    with running as d:
        access = sign_in_over(d.port)
        schemas = schemas_over(d.port, access)
        began = slow_link("open_digest")
        ids = hang_up_on_check_messages(d, access, rig, began)
        time.sleep(2)                                   # the digest's open has landed
        got = validate_result(mcp_over(d.port, access, call("check_messages", rid=9)),
                              schemas, "check_messages")
        assert [m["id"] for m in got["structuredContent"]["messages"]] == ids[::-1]


def test_an_error_answer_after_comms_opened_the_digest_leaves_its_messages_unread(
        door, registry, rig, monkeypatch):
    """comms opens the front digest and registers its settle, then its backlog read
    fails and it answers "Nothing was sent or read." The answer is written, and it is
    an error: the host settles False, so the messages wait again."""
    bound(registry)
    ids = [post(rig, f"m{i}", interrupt=True) for i in range(2)]
    wait_for(lambda: pending() == ids)
    link = comms("connector").COMMS.link
    real = link.unread
    reads = 0

    def failing(*args, **kwargs):
        nonlocal reads
        reads += 1
        if reads == 2:
            raise comms("client").DaemonOffline("the daemon went away")
        return real(*args, **kwargs)

    async def main():
        d = await door()
        _, tokens = await d.page_sign_in()
        access = [("authorization", f"Bearer {tokens['access_token']}")]
        schemas = await schemas_through(d, access)
        monkeypatch.setattr(link, "unread", failing)
        got = await request(d.front, "POST", "/mcp", call("check_messages"), headers=access)
        result = validate_result(got.json()["result"], schemas, "check_messages")
        assert result["isError"] and "Nothing was sent or read." in \
            result["content"][0]["text"]
        monkeypatch.setattr(link, "unread", real)
        assert unread(rig) == set(ids)
        deadline = time.monotonic() + PROC_WAIT_S
        while pending() != ids:
            assert time.monotonic() < deadline, pending()
            await asyncio.sleep(0.01)
        got = await request(d.front, "POST", "/mcp", call("check_messages"), headers=access)
        result = validate_result(got.json()["result"], schemas, "check_messages")
        assert [m["id"] for m in result["structuredContent"]["front"]] == ids[::-1]
        await d.close()

    asyncio.run(main())
    wait_for(lambda: not unread(rig))


# -- the host's own checks, against comms' provider --------------------------------------------

def test_arguments_outside_comms_schema_never_reach_comms(door, registry, rig):
    bound(registry)
    ids = [post(rig, "m0")]
    wait_for(lambda: pending() == ids)

    async def main():
        d = await door()
        _, tokens = await d.page_sign_in()
        access = [("authorization", f"Bearer {tokens['access_token']}")]
        listed = (await request(d.front, "POST", "/mcp", rpc("tools/list"),
                                headers=access)).json()["result"]["tools"]
        schemas = {tool["name"]: tool["outputSchema"] for tool in listed
                   if tool["name"] in NAMES}
        for name, args in (("check_messages", {"limit": 99}),
                           ("check_messages", {"limit": 0}),
                           ("check_messages", {"since": "yesterday"}),
                           ("send", {"to": "planner@proj-a"}),
                           ("send_and_wait", {"to": "planner@proj-a", "text": "x",
                                              "wait_s": 500})):
            got = await request(d.front, "POST", "/mcp", call(name, args), headers=access)
            result = got.json()["result"]
            assert result["isError"], (name, args)
            assert result["structuredContent"]["refusal"] == "invalid-arguments", (name, args)
            structured = result["structuredContent"]
            assert result["content"][0]["text"] == \
                f'{structured["message"]}\n\n{structured["wake"]}'
            jsonschema.validate(result["structuredContent"], schemas[name])
        await d.close()
        return d

    d = asyncio.run(main())
    # Nothing was read or sent: the message is still pushed and unread, no tool ran.
    assert pending() == ids
    assert unread(rig) == set(ids)
    assert not [r for r in d.host.calllog.rows if r.get("kind") == "tool-error"]


def test_the_doctor_names_comms_provider_its_gate_and_its_identity(
        running, registry, config_file, monkeypatch):
    from moxi_connector import origin as origins

    config_file("enabled = true\n")
    monkeypatch.setattr(origins, "tunnel_address", lambda: SimpleNamespace(
        state="on", exposure="internet", host=ORIGIN.host, port=443, provider="tailscale"))
    bound(registry)
    with running:
        rows = {r.name: r for r in doctor.rows()}
    assert rows["providers"].state == "ok"
    assert "comms, 4 tools" in rows["providers"].detail.split("; ")
    assert (rows["mint gate"].state, rows["mint gate"].detail) == ("ok", "from comms")
    identity = rows["comms identity"]
    assert identity.state == "ok" and ME in identity.detail


# -- startup: the chat's session id reaches comms ----------------------------------------------

def test_startup_hands_the_id_to_comms_and_records_it(registry):
    """The real `startup` over comms' provider from the entry point: a link to the chat's
    session is checked, handed to comms within the wait and kept as the chat's address,
    and the text carries comms' note and comms' word for the id, with nothing rung."""
    from moxi_connector import startup

    assert "comms" in dict(registry.takers())
    session = "session_" + "a1" * 12
    logged = {}
    got = asyncio.run(registry.startup.call(
        {"identifier": "example", "session": f"https://claude.ai/code/{session}?x=1"},
        SimpleNamespace(log=logged.update)))
    assert logged["session"] == "recorded" and got.structured is None
    assert comms("connector").NOTE in got.text
    connector_cfg = comms("config").load().connector
    assert [line for line in got.text.splitlines()
            if line in startup.SESSION_LINES.values()] == [startup.SESSION_NOT_TESTED]
    assert logged["session_word"] == "not-tested" and session not in got.text
    kept = comms("chat_address").read(name=connector_cfg.identity,
                                       names=connector_cfg.names)
    assert kept["session"] == session and (kept["seq"], kept["attempt"]) == (0, None)


# -- two names: each identifier picks its own name's mail ---------------------------------------

CALL = "claude-call"


@pytest.fixture
def two_names(rig):
    """The installed providers started with comms' `[connector] identities` listing
    `CALL` beside `ME`, ringing off; stopped at the end. comms' provider is built once, at
    its import, from the config of that moment, as a host builds it at its start; it is
    imported before this config is written, so a worker that runs this first still builds
    it as every other test here reads it, with its note and its unkeyed hand-off."""
    from moxi_connector.providers import Registry

    comms("connector")
    RIG.write_config(None, f'[connector]\nidentities = ["{CALL}"]\nring_chat = false\n')
    found = Registry.from_group()
    asyncio.run(found.start(dict(os.environ)))
    yield found
    asyncio.run(found.stop())


def post_to(rig, name, text):
    body = comms("machine_line").compose([name], text)
    return str(rig.record.post_as_identity("planner@proj-a", rig.names_channel, body).id)


def pending_of_name(name) -> list[str]:
    return [str(p["message_id"]) for p in comms("connector").COMMS.links[name].pending()]


def test_with_two_names_each_identifier_reads_only_its_names_mail(two_names, rig):
    """The door over comms' provider with two names: a call with each name's identifier
    reads only that name's mail, and one that is missing or names no listed name reads
    the default name's. `startup` under an identifier shows that name's mail line and
    records the chat's session as that name's address."""
    wait_for(lambda: {r.name: r.level for r in two_names.status_rows()}.get(
        f"comms identity: {CALL}") == "ok" and any(
            r.name == "comms identity" and r.level == "ok" for r in two_names.status_rows()))
    to_call, to_app = post_to(rig, CALL, "for the call"), post_to(rig, ME, "for the app")
    wait_for(lambda: pending_of_name(CALL) == [to_call] and pending_of_name(ME) == [to_app])
    session = "session_" + "c3" * 12
    got = asyncio.run(two_names.startup.call(
        {"identifier": CALL, "session": session}, SimpleNamespace(log=lambda **_: None)))
    assert f"You are {CALL} in comms. 1 message waits" in got.text
    assert f"You are {ME} in comms" not in got.text
    names = comms("config").load().connector.names
    assert comms("chat_address").read(name=CALL, names=names)["session"] == session
    assert comms("chat_address").read(name=ME, names=names) is None

    async def main():
        host = Host(two_names, calllog=MemoryLog())
        clock = Clock()
        oauth = OAuth(grants.Store(), host.calllog, callbacks={"claude": CALLBACKS},
                      clock=clock)
        host.signin, host.redirect_uris = oauth, CALLBACKS
        app = build_app(ORIGIN, host)
        await app.start()
        d = Door(Front(app, host), oauth, clock)
        _, tokens = await d.page_sign_in()
        access = [("authorization", f"Bearer {tokens['access_token']}")]
        read = {}
        for rid, identifier in enumerate((CALL, "grok", None), start=2):
            args = {} if identifier is None else {"identifier": identifier}
            got = await request(d.front, "POST", "/mcp",
                                call("check_messages", args, rid=rid), headers=access)
            result = got.json()["result"]
            assert not result["isError"], result
            read[identifier] = [m["id"] for m in result["structuredContent"]["messages"]]
            if identifier == "grok":
                late = post_to(rig, ME, "later for the app")
                while pending_of_name(ME) != [late]:
                    await asyncio.sleep(0.01)
                read["late"] = late
        await d.close()
        return read, [r.get("identity") for r in host.calllog.rows
                      if r.get("tool") == "check_messages"]

    read, logged = asyncio.run(main())
    assert read[CALL] == [to_call]
    assert read["grok"] == [to_app]
    assert read[None] == [read["late"]]
    assert logged == [CALL, ME, ME]
