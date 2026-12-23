"""Facilitate mode: the switch file, the connector's own `facilitate` tool, the reminder
every reply of a call under a switched-on grant carries, and what status and the call log
show of it."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading

import pytest
from kit import GRANT_OF, Fake, bearer, call, echo_tool, provider, request, rpc
from test_startup import reading

from moxi_connector import facilitate
from moxi_connector.facilitate import REMINDER, Switches
from moxi_connector.provider import Provider, Result, Section, Tool

A, B, C = "0a1b2c3d", "1b2c3d4e", "2c3d4e5f"


def _stored(switches: Switches):
    return json.loads(switches.path.read_bytes())


# -- the switch file -------------------------------------------------------------------------

def test_the_file_sits_under_the_connectors_state_dir():
    from moxi.paths import Layout

    assert facilitate.facilitate_path() == (
        Layout("connector").state_dir() / "facilitate" / "facilitate.json")
    assert Switches().path == facilitate.facilitate_path()


def test_a_missing_file_an_empty_list_and_an_unlisted_grant_read_as_off():
    switches = Switches()
    assert not switches.path.exists()
    assert not switches.is_on(A) and switches.view().readable
    switches.path.parent.mkdir(parents=True)
    switches.path.write_text('{"on": []}')
    assert not switches.is_on(A) and switches.view().readable
    switches.path.write_text(json.dumps({"on": [B]}))
    assert not switches.is_on(A) and switches.is_on(B)
    assert not switches.is_on(None)


def test_switching_on_writes_the_sorted_list_once_privately():
    switches = Switches()
    switches.turn(B, on=True)
    switches.turn(A, on=True)
    switches.turn(B, on=True)
    assert _stored(switches) == {"on": [A, B], "labels": []}
    assert switches.is_on(A) and switches.is_on(B)
    if os.name == "posix":
        assert switches.path.parent.stat().st_mode & 0o777 == 0o700
        assert switches.path.stat().st_mode & 0o777 == 0o600


def test_switching_off_removes_the_one_id():
    switches = Switches()
    for gid in (A, B, C):
        switches.turn(gid, on=True)
    switches.turn(B, on=False)
    assert _stored(switches) == {"on": [A, C], "labels": []}
    assert not switches.is_on(B) and switches.is_on(A)
    switches.turn(B, on=False)
    assert _stored(switches) == {"on": [A, C], "labels": []}


def test_a_switch_call_drops_the_ids_that_name_no_live_grant():
    switches = Switches()
    for gid in (A, B, C):
        switches.turn(gid, on=True)
    switches.turn(A, on=True, live={A: {}, C: {}})
    assert _stored(switches) == {"on": [A, C], "labels": []}
    switches.turn(A, on=False, live={A: {}})
    assert _stored(switches) == {"on": [], "labels": []}
    # The caller's own id is kept on whatever `live` says.
    switches.turn(B, on=True, live={})
    assert _stored(switches) == {"on": [B], "labels": []}


def test_the_reader_reads_again_only_when_the_stamp_changes(monkeypatch):
    mine, other = Switches(), Switches()
    mine.turn(A, on=True)
    reads = []
    real = mine.view

    def counted():
        before = mine._stamp
        found = real()
        if mine._stamp != before:
            reads.append(mine._stamp)
        return found

    monkeypatch.setattr(mine, "view", counted)
    assert mine.is_on(A)
    assert mine.is_on(A) and not mine.is_on(B)
    assert len(reads) == 1
    other.turn(B, on=True)
    assert mine.is_on(B)
    assert len(reads) == 2
    assert mine.is_on(B) and mine.is_on(A)
    assert len(reads) == 2


def test_its_own_write_resets_the_stamp():
    switches = Switches()
    switches.turn(A, on=True)
    assert switches.is_on(A)
    switches.turn(A, on=False)
    assert not switches.is_on(A)


@pytest.mark.parametrize("garbled", [b"{not json", b"[]", b'{"on": "0a1b2c3d"}',
                                     b'{"on": [1, 2]}', b'{"on": [""]}', b"",
                                     b'{"on": [{"id": "0a1b2c3d"}]}'])
def test_a_file_that_does_not_read_is_all_off_logged_once_and_replaced(garbled, caplog):
    switches = Switches()
    switches.path.parent.mkdir(parents=True)
    switches.path.write_bytes(garbled)
    with caplog.at_level(logging.ERROR, logger="moxi.connector.facilitate"):
        assert not switches.is_on(A)
        assert not switches.is_on("0a1b2c3d")
        view = switches.view()
    assert not view.readable and view.on == frozenset()
    assert len(caplog.records) == 1
    # A change of the file is logged again.
    switches.path.write_bytes(garbled + b" ")
    with caplog.at_level(logging.ERROR, logger="moxi.connector.facilitate"):
        assert not switches.is_on(A)
        switches.view()
    assert len(caplog.records) == 2
    switches.turn(B, on=True)
    assert _stored(switches) == {"on": [B], "labels": []}
    assert switches.view().readable and switches.is_on(B)


def test_the_file_holds_grant_ids_and_labels_only():
    switches = Switches()
    phone = facilitate.entry_for("phone", "sign-in", "claude", None)
    switches.turn(A, on=True, entry=phone, live={A: {}, B: {}})
    switches.turn(B, on=True, live={A: {}, B: {}})
    data = _stored(switches)
    assert list(data) == ["on", "labels"]
    assert data == {"on": [A, B], "labels": [
        {"label": "phone", "kind": "sign-in", "app": "claude", "identity": None}]}
    raw = switches.path.read_text()
    for word in ("token", "session", "access", "refresh"):
        assert word not in raw


def test_the_reminder_is_the_fixed_text():
    assert REMINDER == (
        "Facilitate mode is on: you are only passing words between the user and the "
        "agents. Give the user each agent's words as they are, and give the agents the "
        "user's words as they are. Don't add your own opinions unless the user asks for "
        "them.")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_an_unwritable_state_dir_raises_and_leaves_the_file():
    switches = Switches()
    switches.turn(A, on=True)
    before = switches.path.read_bytes()
    switches.path.parent.chmod(0o500)
    try:
        with pytest.raises(OSError):
            switches.turn(B, on=True)
    finally:
        switches.path.parent.chmod(0o700)
    assert switches.path.read_bytes() == before


# -- the tool ---------------------------------------------------------------------------------

def run(coro):
    return asyncio.run(coro)


async def _listed(f):
    got = await request(f, "POST", "/mcp", rpc("tools/list"), headers=bearer())
    return got.json()["result"]["tools"]


async def _call(f, name, arguments=None):
    got = await request(f, "POST", "/mcp", call(name, arguments), headers=bearer())
    return got.json()["result"]


def _with_section(fake: Fake, *tools: Tool) -> dict:
    return {"demo": Provider(tools=tools or (echo_tool(fake),),
                             section=Section("work", "Work", reading("a")))}


def test_facilitate_is_listed_after_startup_and_before_the_providers_tools(front, fake):
    async def main():
        f = await front(providers=_with_section(fake))
        tools = await _listed(f)
        await f.close()
        return tools

    tools = run(main())
    assert [t["name"] for t in tools] == ["startup", "facilitate", "echo"]
    listed = tools[1]
    assert listed["inputSchema"] == {"type": "object",
                                     "properties": {"on": {"type": "boolean"}},
                                     "required": ["on"], "additionalProperties": False}
    assert "outputSchema" not in listed or listed["outputSchema"] is None
    assert listed["description"] == (
        "Turn facilitate mode on or off. Call this only when the user tells you to turn "
        "facilitate mode on or off. While it is on, every Moxi tool reply reminds you to "
        "pass the agents' words and the user's words on as they are.")
    assert listed["annotations"] == {"readOnlyHint": False, "destructiveHint": False,
                                     "idempotentHint": True, "openWorldHint": False}


@pytest.mark.parametrize("arguments", [{}, {"on": "yes"}, {"on": 1},
                                       {"on": True, "chat": "x"}])
def test_arguments_other_than_one_boolean_on_are_refused(front, arguments):
    async def main():
        f = await front()
        got = await _call(f, "facilitate", arguments)
        await f.close()
        return got

    got = run(main())
    assert got["isError"]
    assert got["structuredContent"]["refusal"] == "invalid-arguments"
    assert not Switches().path.exists()


def test_a_withheld_facilitate_is_absent_and_answers_unknown_tool(make_host):
    from conftest import ORIGIN

    from moxi_connector.app import Front, build_app
    from moxi_connector.providers import Registry

    async def main():
        host = await make_host()
        host.registry = Registry(host.registry.entries, frozenset({"facilitate"}))
        host.registry.facilitate.live = host.live_grants
        app = build_app(ORIGIN, host)
        await app.start()
        f = Front(app, host)
        tools = await _listed(f)
        got = await _call(f, "facilitate", {"on": True})
        await f.close()
        return tools, got, host.registry

    tools, got, registry = run(main())
    assert [t["name"] for t in tools] == ["echo"]
    assert got["isError"] and got["structuredContent"] == {
        "refusal": "unknown-tool", "message": "There is no tool named facilitate."}
    assert not registry.serves_facilitate()
    assert not Switches().path.exists()


def test_a_withheld_facilitate_reads_as_off_and_keeps_its_file(make_host, fake):
    from conftest import ORIGIN

    from moxi_connector.app import Front, build_app
    from moxi_connector.providers import Registry

    Switches().turn(GRANT_OF.id, on=True)
    before = Switches().path.read_bytes()

    async def main():
        host = await make_host(providers=_with_section(fake, *_tools(fake)))
        host.registry = Registry(host.registry.entries, frozenset({"facilitate"}))
        host.registry.facilitate.live = host.live_grants
        app = build_app(ORIGIN, host)
        await app.start()
        f = Front(app, host)
        got = await _every_answer(f)
        await f.close()
        return got

    got = run(main())
    for key, answer in got.items():
        assert REMINDER not in json.dumps(answer), key
    assert got["echo"]["structuredContent"] == {"said": "hi"}
    assert Switches().path.read_bytes() == before
    assert GRANT_OF.id in Switches().view().on


def test_the_status_row_reads_a_withheld_facilitate_as_off():
    from test_doctor import ANSWER, snap

    from moxi_connector import cli
    from moxi_connector.doctor import Grants

    Switches().turn(A, on=True)
    rows = [{"id": A, "label": "phone", "state": "live"}]
    assert facilitate.status_row(Switches().view(), rows) == (
        "ok", "on for 1 sign-in: phone")
    assert facilitate.status_row(Switches().view(), rows, withheld=True) == (
        "ok", facilitate.WITHHELD_OFF)
    grants = Grants(1, rows=rows)
    assert cli._facilitate_row(snap(grants=grants)) == ("ok", "on for 1 sign-in: phone")
    assert cli._facilitate_row(snap(grants=grants, answer={
        **ANSWER, "withheld": ["facilitate"]})) == ("ok", facilitate.WITHHELD_OFF)
    assert cli._facilitate_row(snap(grants=grants, answer=None, error="down")) == (
        "ok", "on for 1 sign-in: phone")
    assert Switches().view().on == frozenset({A})


def test_the_providers_row_names_a_withheld_facilitate_as_the_connectors():
    from test_doctor import ANSWER, by_name, snap

    from moxi_connector import doctor

    rows = by_name(doctor.build(snap(answer={**ANSWER, "withheld": ["facilitate"]})))
    assert "withheld: facilitate (the connector)" in rows["providers"].detail


def test_a_providers_tool_named_facilitate_is_left_out_with_a_warn_row(front, fake):
    async def main():
        f = await front(providers={"demo": provider(fake, echo_tool(fake, "facilitate"),
                                                     echo_tool(fake))})
        tools = await _listed(f)
        got = await _call(f, "facilitate", {"on": True})
        rows = f.host.registry.status_rows()
        await f.close()
        return tools, got, rows

    tools, got, rows = run(main())
    assert [t["name"] for t in tools] == ["facilitate", "echo"]
    assert tools[0]["description"] == facilitate.DESCRIPTION
    assert got["content"][0]["text"].startswith("Facilitate mode is on.")
    assert fake.calls == []
    assert ("demo tool facilitate", "warn",
            "left out: the connector serves its own facilitate") in rows


def test_on_and_off_answer_their_sentences_whatever_the_state(front):
    async def main():
        f = await front()
        texts = []
        for on in (True, True, False, False, True):
            got = await _call(f, "facilitate", {"on": on})
            assert not got["isError"]
            assert "structuredContent" not in got or got["structuredContent"] is None
            texts.append(got["content"][0]["text"].split("\n")[0])
        await f.close()
        return texts

    assert run(main()) == ["Facilitate mode is on.", "Facilitate mode is on.",
                           "Facilitate mode is off.", "Facilitate mode is off.",
                           "Facilitate mode is on."]
    assert _stored(Switches()) == {"on": [GRANT_OF.id], "labels": []}


@pytest.mark.skipif(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="POSIX permission bits, which root ignores")
def test_an_unwritable_state_dir_answers_unsaved_and_changes_nothing(front):
    switches = Switches()
    switches.turn("ffffffff", on=True)
    before = switches.path.read_bytes()
    switches.path.parent.chmod(0o500)

    async def main():
        f = await front()
        try:
            return await _call(f, "facilitate", {"on": True})
        finally:
            await f.close()

    try:
        got = run(main())
    finally:
        switches.path.parent.chmod(0o700)
    assert got["isError"]
    assert got["structuredContent"] == {
        "refusal": "facilitate-unsaved",
        "message": "Facilitate mode couldn't be saved, so it is unchanged."}
    assert got["content"][0]["text"] == (
        "Facilitate mode couldn't be saved, so it is unchanged.")
    assert switches.path.read_bytes() == before
    assert not switches.is_on(GRANT_OF.id)


def test_the_switch_is_written_off_the_event_loop(front, monkeypatch):
    seen = []
    real = Switches.turn

    def turn(self, grant_id, *, on, **kw):
        seen.append(threading.current_thread())
        return real(self, grant_id, on=on, **kw)

    monkeypatch.setattr(Switches, "turn", turn)

    async def main():
        loop_thread = threading.current_thread()
        f = await front()
        await _call(f, "facilitate", {"on": True})
        await f.close()
        return loop_thread

    loop_thread = run(main())
    assert len(seen) == 1 and seen[0] is not loop_thread


def test_a_switch_call_drops_revoked_and_expired_grants_from_the_store(door, clock):
    async def main():
        d = await door()
        _, one = await d.sign_in(label="phone")
        first = d.grant_id()
        _, two = await d.sign_in(label="laptop")
        _, three = await d.sign_in(label="tablet")
        ids = {g for g in d.oauth.store.view()["grants"]}
        second, third = sorted(ids - {first})
        for token in (one, two, three):
            await d.mcp(token["access_token"], call("facilitate", {"on": True}))
        assert _stored(Switches())["on"] == sorted(ids)
        d.oauth.store.revoke(second, by="test")
        await d.mcp(one["access_token"], call("facilitate", {"on": True}))
        left = _stored(Switches())["on"]
        await d.close()
        return first, second, third, left

    first, second, third, left = run(main())
    assert left == sorted({first, third})


# -- the reminder -----------------------------------------------------------------------------

TAIL = "\n\n" + REMINDER


def _tools(fake: Fake) -> tuple[Tool, ...]:
    async def plain(args, ctx):
        return Result("plain words")

    async def refuse(args, ctx):
        return Result.refused("nope", "Not now.", waiting=1)

    async def own(args, ctx):
        return Result("own", {"said": "x", "facilitate": "the provider's own"})

    async def broken(args, ctx):
        raise RuntimeError("broken")

    schema = {"type": "object", "properties": {"said": {"type": "string"},
                                               "facilitate": {"type": "string"}}}
    return (echo_tool(fake),
            Tool("plain", "No schema.", {"type": "object"}, plain),
            Tool("refuse", "Refuses.", {"type": "object"}, refuse,
                 output_schema={"type": "object"}),
            Tool("own", "Its own facilitate.", {"type": "object"}, own,
                 output_schema=schema),
            Tool("broken", "Raises.", {"type": "object"}, broken,
                 output_schema={"type": "object"}))


async def _every_answer(f) -> dict:
    asks = {"echo": ("echo", {"say": "hi"}), "plain": ("plain", {}),
            "refuse": ("refuse", {}), "own": ("own", {}), "broken": ("broken", {}),
            "unknown": ("no_such_tool", {}), "invalid": ("echo", {"say": 5}),
            "startup": ("startup", {"identifier": "alpha"})}
    return {key: await _call(f, name, args) for key, (name, args) in asks.items()}


def test_with_the_switch_on_every_answer_carries_the_reminder(front, fake):
    async def main():
        f = await front(providers=_with_section(fake, *_tools(fake)))
        switched = await _call(f, "facilitate", {"on": True})
        got = await _every_answer(f)
        listed = {t["name"]: t for t in await _listed(f)}
        await f.close()
        return switched, got, listed

    switched, got, listed = run(main())
    assert switched["content"][0]["text"] == "Facilitate mode is on." + TAIL
    assert switched.get("structuredContent") is None
    for key, answer in got.items():
        assert answer["content"][0]["text"].endswith(TAIL), key
        assert answer["content"][0]["text"].count(REMINDER) == 1, key
    assert got["echo"]["content"][0]["text"] == "echo hi" + TAIL
    assert got["echo"]["structuredContent"] == {"said": "hi", "facilitate": REMINDER}
    assert got["plain"]["content"][0]["text"] == "plain words" + TAIL
    assert got["plain"].get("structuredContent") is None
    assert got["own"]["structuredContent"] == {"said": "x", "facilitate": REMINDER}
    assert got["refuse"]["structuredContent"] == {
        "refusal": "nope", "waiting": 1, "message": "Not now.", "facilitate": REMINDER}
    for key, refusal in (("unknown", "unknown-tool"), ("invalid", "invalid-arguments"),
                         ("broken", "tool-error")):
        value = got[key]["structuredContent"]
        assert got[key]["isError"] and value["refusal"] == refusal, key
        assert value["facilitate"] == REMINDER, key
        assert got[key]["content"][0]["text"] == value["message"] + TAIL, key
    assert not got["startup"]["isError"]
    import jsonschema

    for key in ("echo", "refuse", "own", "broken"):
        name = "echo" if key == "echo" else key
        jsonschema.validate(got[key]["structuredContent"], listed[name]["outputSchema"])


def test_the_off_answer_and_every_answer_after_it_carry_nothing(front, fake):
    async def main():
        f = await front(providers=_with_section(fake, *_tools(fake)))
        await _call(f, "facilitate", {"on": True})
        off = await _call(f, "facilitate", {"on": False})
        got = await _every_answer(f)
        await f.close()
        return off, got

    off, got = run(main())
    assert off["content"][0]["text"] == "Facilitate mode is off."
    for key, answer in got.items():
        assert REMINDER not in json.dumps(answer), key
    assert got["echo"]["structuredContent"] == {"said": "hi"}
    assert got["own"]["structuredContent"] == {"said": "x",
                                               "facilitate": "the provider's own"}


def test_a_call_under_another_grant_carries_nothing(front, fake):
    Switches().turn("ffffffff", on=True)

    async def main():
        f = await front(providers=_with_section(fake, *_tools(fake)))
        got = await _every_answer(f)
        await f.close()
        return got

    for key, answer in run(main()).items():
        assert REMINDER not in json.dumps(answer), key


def test_a_call_without_its_context_carries_nothing(make_host):
    import mcp.types as types

    from moxi_connector.app import NO_CONTEXT, Tools

    Switches().turn(GRANT_OF.id, on=True)

    async def main():
        host = await make_host()
        return await Tools(host).call_tool(None, types.CallToolRequestParams(
            name="echo", arguments={"say": "hi"}))

    got = run(main())
    assert got.content[0].text == NO_CONTEXT
    assert got.structured_content == {"refusal": "no-context", "message": NO_CONTEXT}


def test_a_call_cut_off_by_a_hang_up_carries_nothing(make_host, fake):
    import mcp.types as types

    from moxi_connector.app import CALL, HUNG_UP, Call, Tools

    Switches().turn(GRANT_OF.id, on=True)
    holder = []

    async def hung(args, ctx):
        holder[0].dropped = True
        raise asyncio.CancelledError()

    async def main():
        host = await make_host(providers={"demo": provider(
            fake, Tool("hung", "Hangs.", {"type": "object"}, hung))})
        call_obj = Call("0123456789ab", "POST", "mcp", 0.0, grant=GRANT_OF)
        holder.append(call_obj)
        CALL.set(call_obj)
        got = await Tools(host).call_tool(None, types.CallToolRequestParams(
            name="hung", arguments={}))
        return got, call_obj

    got, call_obj = run(main())
    assert got.content[0].text == HUNG_UP
    assert got.structured_content == {"refusal": "hung-up", "message": HUNG_UP}
    assert "reminded" not in call_obj.row()


def test_the_listing_and_initialize_are_the_same_with_the_switch_on_and_off(front, fake):
    from kit import initialize

    async def main():
        f = await front(providers=_with_section(fake, *_tools(fake)))
        bodies = []
        for on in (False, True):
            await _call(f, "facilitate", {"on": on})
            listing = await request(f, "POST", "/mcp", rpc("tools/list"), headers=bearer())
            init = await request(f, "POST", "/mcp", initialize(), headers=bearer())
            bodies.append((listing.body, init.body))
        await f.close()
        return bodies

    off, on = run(main())
    assert off == on


# -- the listed schema ------------------------------------------------------------------------

def _validates(value, schema) -> bool:
    import jsonschema

    try:
        jsonschema.validate(value, schema)
    except jsonschema.ValidationError:
        return False
    return True


@pytest.mark.parametrize("schema", [
    {"type": "object", "properties": {"said": {"type": "string"}},
     "required": ["said"], "additionalProperties": False},
    {"type": "object", "properties": {"said": {"type": "string"}}, "maxProperties": 1},
    {"type": "object", "properties": {"facilitate": {"type": "integer"}}},
    {"type": "object", "oneOf": [{"required": ["a"]}, {"required": ["b"]}],
     "additionalProperties": False, "properties": {"a": {}, "b": {}}},
])
def test_the_listed_schema_admits_every_reminded_value(schema):
    from moxi_connector.app import _listed_schema

    listed = _listed_schema(schema)
    import jsonschema

    jsonschema.Draft202012Validator.check_schema(listed)
    for value in ({"said": "hi"}, {"a": 1}, {"refusal": "nope", "message": "No."}, {}):
        assert _validates({**value, "facilitate": REMINDER}, listed)
    # An answer without the key is checked as before.
    assert not _validates({"said": 5}, listed) or _validates({"said": 5}, schema)
    assert _validates({"refusal": "nope", "message": "No."}, listed)
    assert not _validates({"facilitate": 5}, listed) or _validates({"facilitate": 5}, schema)


def test_the_listed_schema_checks_an_answer_without_the_key_as_today():
    from moxi_connector.app import _listed_schema

    schema = {"type": "object", "properties": {"said": {"type": "string"}},
              "required": ["said"], "additionalProperties": False}
    listed = _listed_schema(schema)
    assert _validates({"said": "hi"}, listed)
    assert not _validates({"said": 5}, listed)
    assert not _validates({"said": "hi", "extra": 1}, listed)
    assert not _validates({"refusal": "nope"}, listed)
    assert _validates({"said": "hi", "extra": 1, "facilitate": REMINDER}, listed)


#: The modules whose providers declare output schemas.
PROVIDERS = ("comms", "memory", "notes", "projects", "rounds", "sessions", "usage")


@pytest.mark.parametrize("module", PROVIDERS)
def test_each_providers_listed_schemas_admit_its_values_with_the_reminder(module):
    import jsonschema

    from moxi_connector import providers
    from moxi_connector.app import _listed_schema

    found = [e for e in providers.load() if e.module == module and e.provider is not None]
    if not found:
        pytest.skip(f"{module} isn't installed beside the host")
    declared = [t for t in found[0].provider.tools if t.output_schema is not None]
    assert declared
    for tool in declared:
        listed = _listed_schema(tool.output_schema)
        jsonschema.Draft202012Validator.check_schema(listed)
        for value in ({}, {"refusal": "busy", "message": "Busy."}, {"anything": [1, 2]}):
            assert _validates({**value, "facilitate": REMINDER}, listed), tool.name
    # The provider's own schemas are not changed by the listing.
    before = json.dumps([t.output_schema for t in declared], sort_keys=True)
    for tool in declared:
        _listed_schema(tool.output_schema)
    assert json.dumps([t.output_schema for t in declared], sort_keys=True) == before


def test_the_join_check_sees_each_answer_with_a_declared_schema(
        front, fake, reminded_values):
    async def main():
        f = await front()
        await _call(f, "echo", {"say": "hi"})
        await f.close()

    run(main())
    assert reminded_values == ["echo"]


def test_the_reminder_passes_the_scrub_unchanged():
    from moxi_connector.scrub import scrub_text, scrub_value

    assert scrub_text(REMINDER) == REMINDER
    assert scrub_value({"facilitate": REMINDER}) == {"facilitate": REMINDER}
    assert scrub_text("words" + TAIL) == "words" + TAIL


# -- what a person sees -----------------------------------------------------------------------

def _request_rows(f) -> list[dict]:
    return [r for r in f.host.calllog.rows if r.get("kind") == "request"]


def test_the_call_log_marks_the_switch_and_each_reminded_answer(front, fake):
    async def main():
        f = await front()
        await _call(f, "echo", {"say": "before"})
        await _call(f, "facilitate", {"on": True})
        await _call(f, "echo", {"say": "during"})
        await _call(f, "facilitate", {"on": False})
        await _call(f, "echo", {"say": "after"})
        await f.close()
        return _request_rows(f)

    before, on, during, off, after = run(main())
    assert "facilitate" not in before and "reminded" not in before
    assert on["facilitate"] == "on" and on["reminded"] is True
    assert during["tool"] == "echo" and during["reminded"] is True
    assert "facilitate" not in during
    assert off["facilitate"] == "off" and "reminded" not in off
    assert "reminded" not in after and "facilitate" not in after
    for row in (before, on, during, off, after):
        assert REMINDER not in json.dumps(row)
    assert during["returned"] == 1


@pytest.mark.skipif(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="POSIX permission bits, which root ignores")
def test_an_unsaved_switch_call_logs_no_facilitate_field(front):
    Switches().turn("ffffffff", on=True)
    Switches().path.parent.chmod(0o500)

    async def main():
        f = await front()
        try:
            await _call(f, "facilitate", {"on": True})
        finally:
            await f.close()
        return _request_rows(f)

    try:
        [row] = run(main())
    finally:
        Switches().path.parent.chmod(0o700)
    assert row["tool"] == "facilitate" and "facilitate" not in row
    assert "reminded" not in row


@pytest.mark.parametrize("name", ["facilitate", "reminded"])
def test_a_tool_may_not_log_the_hosts_facilitate_fields(name):
    from moxi_connector.provider import HOST_FIELDS, Ctx

    ctx = Ctx(grant_id=None, grant_label=None, request_id="0123456789ab")
    assert name in HOST_FIELDS
    with pytest.raises(ValueError, match=name):
        ctx.log(**{name: "on"})
    assert ctx._fields == {}


def _grant(store, *, label):
    from signin_kit import CALLBACKS

    from moxi_connector import grants

    cid = "client-" + grants.new_token()[:8]
    store.add_client(cid, {"client_name": "Claude", "redirect_uris": list(CALLBACKS)}, None)
    return store.add_grant(cid, label=label, resource="https://door.example.net/mcp",
                           access_hash=grants.digest(grants.new_token()),
                           refresh_hash=grants.digest(grants.new_token()))


def test_the_status_row_names_the_live_sign_ins_that_are_on(clock):
    from moxi_connector import grants

    store = grants.Store(days=30, clock=clock)
    phone = _grant(store, label="phone")
    bare = _grant(store, label=None)
    revoked = _grant(store, label="old")
    stale = _grant(store, label="stale")
    switches = Switches()
    assert facilitate.status_row(switches.view(), []) == ("ok", "off")
    for gid in (phone, bare, revoked, stale):
        switches.turn(gid, on=True)
    store.revoke(revoked, by="test")

    def rows():
        return grants.listing(store.view(), resource=None, now=clock(), days=30)

    level, text = facilitate.status_row(switches.view(), rows())
    assert level == "ok" and text.startswith("on for 3 sign-ins: ")
    assert set(text.partition(": ")[2].split(", ")) == {"phone", bare, "stale"}
    store.change(lambda data: data["grants"][stale].update(
        refreshed=clock() - 31 * grants.DAY))
    level, text = facilitate.status_row(switches.view(), rows())
    assert level == "ok" and text.startswith("on for 2 sign-ins: ")
    assert set(text.partition(": ")[2].split(", ")) == {"phone", bare}
    switches.turn(phone, on=False)
    assert facilitate.status_row(switches.view(), rows()) == ("ok", f"on for 1 sign-in: {bare}")
    switches.turn(bare, on=False)
    assert facilitate.status_row(switches.view(), rows()) == ("ok", "off")


def test_status_prints_the_facilitate_row_in_every_state(config_file, monkeypatch, capsys):
    from moxi_connector import cli, grants
    from moxi_connector import origin as origins

    monkeypatch.setattr(origins, "tunnel_address", lambda: None)
    config_file("")
    assert cli.main(["status"]) == 0
    assert "facilitate: off" in capsys.readouterr().out
    gid = _grant(grants.Store(), label="phone")
    Switches().turn(gid, on=True)
    assert cli.main(["status"]) == 0
    assert "facilitate: on for 1 sign-in: phone" in capsys.readouterr().out
    assert cli.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["facilitate"] == {
        "state": "ok", "detail": "on for 1 sign-in: phone"}
    Switches().path.write_text("{garbled")
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "warn: facilitate: the facilitate file doesn't read" in out


# -- the label's switch -----------------------------------------------------------------------

PHONE = facilitate.Entry("phone", "sign-in", "claude", None)


def _record(label, *, app="claude", kind="sign-in", identity=None, made=100.0,
            revoked=None, refreshed=None, used=None):
    return {"label": label, "app": app, "kind": kind, "identity": identity, "made": made,
            "used": used, "refreshed": made if refreshed is None else refreshed,
            "revoked": revoked}


def test_an_entry_needs_a_label_and_a_sign_ins_app_and_ignores_a_keys():
    entry_for = facilitate.entry_for
    assert entry_for("phone", "sign-in", "claude", None) == PHONE
    assert entry_for("  phone ", None, "claude", "") == PHONE
    assert entry_for(None, "sign-in", "claude", None) is None
    assert entry_for("   ", "sign-in", "claude", None) is None
    assert entry_for("phone", "sign-in", None, None) is None
    assert entry_for("muse", "key", "claude", "muse") == facilitate.Entry(
        "muse", "key", None, "muse")
    assert facilitate.entry_of(_record("phone")) == PHONE
    assert facilitate.entry_of(_record("phone", app=None)) is None


def test_a_grant_is_on_by_its_id_or_by_the_same_label_app_identity_and_kind():
    switches = Switches()
    switches.turn(A, on=True, entry=PHONE)
    assert switches.is_on(A) and switches.is_on(B, entry=PHONE)
    for other in (PHONE._replace(label="Phone"), PHONE._replace(label="other"),
                  PHONE._replace(app="chatgpt"), PHONE._replace(identity="grok-bot"),
                  facilitate.Entry("phone", "key", None, None)):
        assert not switches.is_on(B, entry=other)
    assert not switches.is_on(B) and not switches.is_on(None)


def test_off_removes_the_entry_and_every_live_grant_with_it_and_keeps_the_rest():
    switches = Switches()
    tablet = PHONE._replace(label="tablet")
    live = {A: _record("phone"), B: _record("phone"), C: _record("tablet")}
    switches.turn(A, on=True, entry=PHONE, live=live)
    switches.turn(B, on=True, entry=PHONE, live=live)
    switches.turn(C, on=True, entry=tablet, live=live)
    switches.turn(A, on=False, entry=PHONE, live=live)
    assert _stored(switches) == {"on": [C], "labels": [tablet.as_json()]}
    # An entry outlives its grants until it is turned off.
    switches.turn(A, on=True, entry=PHONE, live={A: _record("phone")})
    assert _stored(switches)["labels"] == [PHONE.as_json(), tablet.as_json()]


@pytest.mark.parametrize("labels", [
    '"phone"', '[{"label": "phone"}]', '[{"label": "", "kind": "sign-in", "app": "claude", '
    '"identity": null}]', '[{"label": "phone", "kind": "sign-in", "app": null, '
    '"identity": null}]', '[{"label": "muse", "kind": "key", "app": "claude", '
    '"identity": "muse"}]', '[{"label": "phone", "kind": "app", "app": "claude", '
    '"identity": null}]', '[{"label": "phone", "kind": "sign-in", "app": "claude", '
    '"identity": null, "more": 1}]'])
def test_a_bad_label_entry_reads_as_all_off_and_is_replaced(labels):
    switches = Switches()
    switches.path.parent.mkdir(parents=True)
    switches.path.write_text(f'{{"on": ["{A}"], "labels": {labels}}}')
    assert not switches.is_on(A) and not switches.view().readable
    switches.turn(B, on=True, entry=PHONE)
    assert _stored(switches) == {"on": [B], "labels": [PHONE.as_json()]}


def _old_file(*ids):
    switches = Switches()
    switches.path.parent.mkdir(parents=True, exist_ok=True)
    switches.path.write_text(json.dumps({"on": list(ids)}))
    return switches


def test_the_bring_over_gives_each_last_made_on_grant_its_entry_and_keeps_the_ids():
    ids = {"a": "0000000a", "bare": "0000000b", "noapp": "0000000c", "revoked": "0000000d",
           "older": "0000000e", "newer": "0000000f", "key": "00000010"}
    kept = {ids["a"]: _record("phone"),
            ids["bare"]: _record(None),
            ids["noapp"]: _record("old", app=None),
            ids["revoked"]: _record("tablet", revoked=150.0),
            ids["older"]: _record("desk", made=100.0),
            ids["newer"]: _record("desk", made=200.0),
            ids["key"]: _record("muse", kind="key", app=None, identity="muse")}
    on = [ids[k] for k in ("a", "bare", "noapp", "revoked", "older", "key")]
    switches = _old_file(*on)
    assert switches.view().needs_bring_over and switches.is_on(ids["a"])
    assert switches.bring_over(kept)
    stored = _stored(switches)
    assert stored["on"] == sorted(on)
    assert stored["labels"] == [
        facilitate.Entry("muse", "key", None, "muse").as_json(), PHONE.as_json(),
        PHONE._replace(label="tablet").as_json()]
    # Once the file keeps labels, it isn't brought over again.
    before = switches.path.read_bytes()
    assert not switches.bring_over({})
    assert switches.path.read_bytes() == before


def test_a_missing_or_unreadable_file_is_not_brought_over():
    switches = Switches()
    assert not switches.bring_over({A: _record("phone")})
    assert not switches.path.exists()
    switches.path.parent.mkdir(parents=True)
    switches.path.write_text("{garbled")
    assert not switches.bring_over({A: _record("phone")})
    assert switches.path.read_text() == "{garbled"


def test_a_switch_call_on_a_file_with_no_labels_brings_it_over_first():
    switches = _old_file(A)
    kept = {A: _record("phone"), B: _record("tablet")}
    switches.turn(B, on=True, entry=PHONE._replace(label="tablet"), live=kept, kept=kept)
    assert _stored(switches) == {"on": [A, B], "labels": [
        PHONE.as_json(), PHONE._replace(label="tablet").as_json()]}


def test_after_an_older_connectors_write_the_bring_over_keeps_the_last_made_rule():
    # The older connector kept only `on`: an older phone sign-in on, a newer one off and
    # since revoked. The newer one is the last made, so phone stays off.
    kept = {A: _record("phone", made=100.0), B: _record("phone", made=200.0, revoked=250.0)}
    switches = _old_file(A)
    switches.bring_over(kept)
    assert _stored(switches) == {"on": [A], "labels": []}
    assert switches.is_on(A) and not switches.is_on(C, entry=PHONE)


def _rows(records, now=1000.0):
    from moxi_connector import grants

    data = {"clients": {}, "grants": {gid: {**r, "client": "c", "resource": "r"}
                                      for gid, r in records.items()}}
    return grants.listing(data, resource=None, now=now, days=30)


def test_the_status_row_counts_label_take_ups_and_names_labels_no_live_grant_has():
    switches = Switches()
    tablet = PHONE._replace(label="tablet")
    switches.turn(A, on=True, entry=PHONE)
    switches.turn(C, on=True, entry=tablet)
    rows = _rows({B: _record("phone", made=900.0), C: _record("tablet", revoked=950.0)})
    level, text = facilitate.status_row(switches.view(), rows)
    assert level == "ok"
    assert text == ("on for 1 sign-in: phone; kept on for the label tablet (claude), which "
                    "no live sign-in has")
    switches.turn(B, on=False, entry=PHONE, live={B: _record("phone")})
    assert facilitate.status_row(switches.view(), rows) == (
        "ok", "off; kept on for the label tablet (claude), which no live sign-in has")


def test_the_rows_level_is_the_worst_of_its_parts():
    assert facilitate.joined([("ok", "a"), ("warn", "b"), ("ok", "c")]) == ("warn", "a; b; c")
    assert facilitate.joined([("ok", "a")]) == ("ok", "a")


# -- the label at the mint ----------------------------------------------------------------------

NOW = 1000.0


def _refusal(switches, records, label, kind="sign-in"):
    return facilitate.label_refusal(switches.view(), records, label=label, kind=kind,
                                    now=NOW, days=30)


def test_nothing_on_refuses_nothing():
    switches = Switches()
    for label in (None, "phone", "Phone"):
        for kind in ("sign-in", "key"):
            assert _refusal(switches, {}, label, kind) is None


def test_a_code_without_a_label_is_refused_while_a_sign_ins_label_is_on():
    switches = Switches()
    switches.turn(A, on=True, entry=PHONE)
    said = _refusal(switches, {A: _record("phone", revoked=900.0)}, None)
    assert said == ("Name this sign-in with --label: phone already has its own settings. Use "
                    "that label if this is the same app signing in again, or a new label if "
                    "it isn't.")
    switches.turn(B, on=True, entry=PHONE._replace(label="tablet"))
    said = _refusal(switches, {}, None)
    assert said.startswith("Name this sign-in with --label: phone and tablet already have "
                           "their own settings. Use one of those labels if")
    # A key doesn't take up a sign-in's switch, so a key needs no label for it.
    assert _refusal(switches, {}, None, "key") is None


def test_a_code_without_a_label_is_refused_while_a_live_sign_in_is_on_by_its_id_alone():
    switches = Switches()
    switches.turn(A, on=True)
    switches.turn(B, on=True)
    records = {A: _record(None, made=900.0, used=950.0), B: _record("old", app=None),
               C: _record(None, revoked=900.0)}
    said = _refusal(switches, records, None)
    lines = said.splitlines()
    assert lines[0] == "Name this sign-in with --label."
    assert lines[1].startswith(f"Facilitate mode is on for sign-in {A} (no label, made ")
    assert lines[2].startswith(f"Facilitate mode is on for sign-in {B} (old, made ")
    assert "last used never" in lines[2]
    assert f"moxi connector revoke {A} ends this requirement." in lines[1]
    assert "If this is another app, any new label will do." in lines[1]
    # A revoked sign-in on by its id refuses nothing; neither does a key.
    switches.turn(A, on=False)
    switches.turn(B, on=False)
    switches.turn(C, on=True)
    assert _refusal(switches, records, None) is None
    key_id = "3d4e5f60"
    switches.turn(key_id, on=True)
    assert _refusal(switches, {key_id: _record("muse", kind="key", app=None,
                                          identity="muse")}, None) is None


def test_a_key_without_a_label_is_refused_only_while_a_keys_label_is_on():
    switches = Switches()
    switches.turn(A, on=True, entry=PHONE)
    assert _refusal(switches, {}, None, "key") is None
    switches.turn(B, on=True, entry=facilitate.Entry("muse", "key", None, "muse"))
    assert _refusal(switches, {}, None, "key") == (
        "Name this key with --label: muse already has its own settings. Use that label if "
        "this key replaces that one, or a new label if it isn't.")


def test_a_label_that_differs_only_in_case_is_refused_unless_it_is_on_itself():
    switches = Switches()
    switches.turn(A, on=True, entry=PHONE)
    said = _refusal(switches, {}, "Phone")
    assert said == ("Did you mean phone? Labels are compared exactly. For a separate "
                    "sign-in, choose a label that differs in more than case.")
    assert _refusal(switches, {}, "phone") is None
    assert _refusal(switches, {}, "phones") is None
    # Another kind's label isn't compared.
    assert _refusal(switches, {}, "Phone", "key") is None
    switches.turn(B, on=True, entry=PHONE._replace(label="Phone"))
    assert _refusal(switches, {}, "Phone") is None
    assert _refusal(switches, {}, "PHONE").startswith("Did you mean Phone?")


def _lines(switches, records, label, kind="sign-in", identity=None):
    return facilitate.mint_lines(switches.view(), records, label=label, kind=kind,
                                 identity=identity, now=NOW, days=30)


def test_the_mint_says_a_code_without_a_label_starts_off():
    assert _lines(Switches(), {}, None) == [facilitate.NO_LABEL.format(what="sign-in")]
    assert _lines(Switches(), {}, None, "key", "muse") == [
        "This key has no label, so facilitate mode starts off and a later key can't take it "
        "up. --label gives it one."]
    assert _lines(Switches(), {}, "phone") == []


def test_the_mint_says_when_the_label_is_on_and_which_live_sign_in_shares_it():
    switches = Switches()
    switches.turn(A, on=True, entry=PHONE)
    records = {A: _record("phone", made=900.0, used=950.0),
               B: _record("phone", app="chatgpt", identity="chatgpt-app")}
    lines = _lines(switches, records, "phone")
    assert lines[0] == ("Facilitate mode is on for the label phone (claude). A sign-in of "
                        "that app with this label starts with it on.")
    assert lines[1].startswith("A live sign-in already has the label phone (claude, made ")
    assert lines[1].endswith("A new one through the same app shares its switch. If this is "
                             "another account or another entry, use another label.")
    # The chatgpt sign-in acts as its app's own identity, so it shares nothing with the
    # claude one, and a code that names no identity stands for each app's own.
    assert len(lines) == 3 and "(chatgpt, made" in lines[2]
    assert _lines(switches, records, "phone", identity="grok-bot") == [
        "Facilitate mode is on for the label phone under another identity, so this sign-in "
        "starts off."]


def test_the_mint_says_when_the_label_was_on_without_an_app_on_record():
    switches = Switches()
    switches.turn(A, on=True)
    assert _lines(switches, {A: _record("phone", app=None)}, "phone") == [
        "Facilitate mode was on for the label phone, but the app wasn't recorded, so this "
        "sign-in starts off: turn it on once more."]


def test_the_mint_says_a_keys_label_is_on():
    switches = Switches()
    muse = facilitate.Entry("muse", "key", None, "muse")
    switches.turn(A, on=True, entry=muse)
    lines = _lines(switches, {A: _record("muse", kind="key", app=None, identity="muse")},
                   "muse", "key", "muse")
    assert lines[0] == "Facilitate mode is on for the label muse. This key starts with it on."
    assert lines[1].startswith("A live key already has the label muse (made ")
    assert _lines(switches, {}, "muse", "key", "other") == [
        "Facilitate mode is on for the label muse under another identity, so this key starts "
        "off."]


# -- through the door ---------------------------------------------------------------------------

def _carries(got) -> bool:
    return got.json()["result"]["content"][0]["text"].endswith(TAIL)


def test_a_new_sign_in_with_the_label_takes_up_its_switch_also_after_a_revoke(door):
    async def main():
        d = await door(providers=_with_section(Fake(), echo_tool(Fake())))
        _, first = await d.sign_in(label="phone")
        first_id = d.grant_id()
        await d.mcp(first["access_token"], call("facilitate", {"on": True}))
        _, again = await d.sign_in(label="phone")
        _, other = await d.sign_in(label="other")
        seen = [_carries(await d.mcp(again["access_token"], call("echo", {"say": "hi"}))),
                _carries(await d.mcp(other["access_token"], call("echo", {"say": "hi"})))]
        for gid in list(d.oauth.store.view()["grants"]):
            d.oauth.store.revoke(gid, by="test")
        _, after = await d.sign_in(label="phone")
        seen.append(_carries(await d.mcp(after["access_token"], call("echo", {"say": "hi"}))))
        await d.mcp(after["access_token"], call("facilitate", {"on": False}))
        _, last = await d.sign_in(label="phone")
        seen.append(_carries(await d.mcp(last["access_token"], call("echo", {"say": "hi"}))))
        await d.close()
        return first_id, seen

    first_id, seen = run(main())
    assert seen == [True, False, True, False]
    assert _stored(Switches()) == {"on": [], "labels": []}
