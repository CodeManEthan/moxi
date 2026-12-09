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
from moxi_connector.provider import Provider, Section, Tool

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
    assert _stored(switches) == {"on": [A, B]}
    assert switches.is_on(A) and switches.is_on(B)
    if os.name == "posix":
        assert switches.path.parent.stat().st_mode & 0o777 == 0o700
        assert switches.path.stat().st_mode & 0o777 == 0o600


def test_switching_off_removes_the_one_id():
    switches = Switches()
    for gid in (A, B, C):
        switches.turn(gid, on=True)
    switches.turn(B, on=False)
    assert _stored(switches) == {"on": [A, C]}
    assert not switches.is_on(B) and switches.is_on(A)
    switches.turn(B, on=False)
    assert _stored(switches) == {"on": [A, C]}


def test_a_switch_call_drops_the_ids_that_name_no_live_grant():
    switches = Switches()
    for gid in (A, B, C):
        switches.turn(gid, on=True)
    switches.turn(A, on=True, live={A, C})
    assert _stored(switches) == {"on": [A, C]}
    switches.turn(A, on=False, live={A})
    assert _stored(switches) == {"on": []}
    # The caller's own id is kept on whatever `live` says.
    switches.turn(B, on=True, live=set())
    assert _stored(switches) == {"on": [B]}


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
    assert _stored(switches) == {"on": [B]}
    assert switches.view().readable and switches.is_on(B)


def test_the_file_holds_grant_ids_only():
    switches = Switches()
    switches.turn(A, on=True, live={A, B})
    switches.turn(B, on=True, live={A, B})
    data = _stored(switches)
    assert list(data) == ["on"]
    assert data["on"] == [A, B]
    raw = switches.path.read_text()
    for word in ("token", "label", "session", "phone"):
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
    assert _stored(Switches()) == {"on": [GRANT_OF.id]}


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

    def turn(self, grant_id, *, on, live=None):
        seen.append(threading.current_thread())
        return real(self, grant_id, on=on, live=live)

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
        assert _stored(Switches()) == {"on": sorted(ids)}
        d.oauth.store.revoke(second, by="test")
        await d.mcp(one["access_token"], call("facilitate", {"on": True}))
        left = _stored(Switches())["on"]
        await d.close()
        return first, second, third, left

    first, second, third, left = run(main())
    assert left == sorted({first, third})
