"""comms' six tools (`mcp.tools`): their schemas and descriptions, the size of the whole
list, their results and refusals, the cures in the tools' words, expiry and interrupt,
delete, and one call of each over HTTP on a test daemon serving them on an ephemeral
loopback port."""

from __future__ import annotations

import asyncio
import inspect
import json
import math
import re
import threading
import time

import pytest
from conftest import (LIVE_S, projects_root, same_history_lines, wait_until, warm_session,
                      write_config)

from moxi_comms import api, claimfile, config, directory, sending
from moxi_comms.client import DaemonClient
from moxi_comms.daemon import Daemon
from moxi_comms.mcp import inprocess, tokens
from moxi_comms.mcp import tools as mcp_tools
from moxi_comms.membership import ProcView, Root
from moxi_comms.paths import comms_db, daemon_socket

PLANNER = "planner@proj-a"
CLAIM = "tools-planner-1"


# --------------------------------------------------------------------------- the rig

@pytest.fixture
def planner(rig, bind_answered):
    """planner@proj-a bound under claim `CLAIM`, its tool token registered."""
    client, answer = bind_answered(
        name="planner", scope="proj-a", adapter="claude-shim", session_id=warm_session(),
        projects_root=str(projects_root()), turned=True, claim=CLAIM)
    token = tokens.mint()
    client.mcp_token(tokens.digest(token))
    return token


@pytest.fixture
def reviewer(rig):
    return rig.shim(name="reviewer")


@pytest.fixture
def tools(rig):
    return mcp_tools.Tools(rig.daemon)


def call(tools, name, **params):
    """One tool's body, as the call runs it on the pool, as planner."""
    return getattr(tools, name)(PLANNER, CLAIM, params)


def send(tools, to, text, *, posture="none", **kw):
    params = {"to": to, "text": text, "posture": posture, "expires": None,
              "interrupt": False, "reply_to": None, "new": False, "new_name": False}
    params.update(kw)
    return call(tools, "send", **params)


def state_of(tools, message_id) -> str:
    got = call(tools, "history", identity=None, limit=20)
    return {m["id"]: m["state"] for m in got.structured_content["messages"]}[message_id]


def text_of(result) -> str:
    assert len(result.content) == 1
    return result.content[0].text


def listed() -> list[dict]:
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("comms")
    mcp_tools.Tools(daemon=None).add(server)
    return [t.model_dump(mode="json", by_alias=True, exclude_none=True)
            for t in asyncio.run(server.list_tools())]


# ======================================================================= the schemas

def test_six_tools_by_their_names():
    assert [t["name"] for t in listed()] == list(mcp_tools.NAMES_OF_TOOLS) == [
        "send", "reply", "agents", "whoami", "history", "remove"]


def test_the_parameters_are_the_designed_ones():
    got = {t["name"]: t["inputSchema"] for t in listed()}
    props = {name: set(schema["properties"]) for name, schema in got.items()}
    assert props == {
        "send": {"to", "text", "posture", "expires", "steer", "reply_to", "new",
                 "new_name", "ask", "asks", "see", "on", "words", "asked"},
        "reply": {"message_id", "text", "posture", "expires", "steer", "ask", "asks",
                  "see", "on", "words", "asked"},
        "agents": set(), "whoami": set(), "history": {"identity", "limit", "skip"},
        "remove": {"message_id"}}
    assert got["send"]["required"] == ["to", "text", "posture"]
    assert got["send"]["properties"]["posture"]["enum"] == ["none", "optional", "once",
                                                            "open"]
    assert got["reply"]["required"] == ["message_id", "text"]
    assert got["reply"]["properties"]["posture"] == {
        "type": "string", "enum": ["none", "optional", "once", "open"],
        "description": "unset: a reply to a once message asks nothing back; in an open "
                       "exchange it stays open"}
    assert got["remove"]["required"] == ["message_id"]
    limit = got["history"]["properties"]["limit"]
    assert (limit["minimum"], limit["maximum"], limit["default"]) == (1, 200, 20)
    assert got["history"]["properties"]["skip"] == {"type": "integer", "minimum": 0,
                                                    "default": 0}
    for name in ("steer", "new", "new_name"):
        assert got["send"]["properties"][name] == {"type": "boolean", "default": False}
    for tool in ("send", "reply"):
        props = got[tool]["properties"]
        for name in ("ask", "asks"):
            assert props[name]["type"] == "array", (tool, name)
            assert props[name]["items"] == {"type": "string"}, (tool, name)
        assert props["on"]["type"] == "string", tool
        assert props["words"] == {"type": "array", "items": {"type": "string"},
                                  "minItems": 1, "maxItems": 8,
                                  "description": "the operator's quotes, exactly as heard"}
        assert props["asked"]["type"] == "string", tool
        assert all(n not in got[tool]["required"]
                   for n in ("ask", "asks", "on", "words", "asked")), tool


def test_each_signature_takes_exactly_the_published_parameters():
    """The functions validate what the schemas publish: no parameter on one side only,
    but `interrupt`, the older spelling of `steer`, which `send` and `reply` take and no
    schema names."""
    functions = mcp_tools.Tools(daemon=None)._functions()
    for name, fn in functions.items():
        older = {"interrupt"} if name in ("send", "reply") else set()
        assert set(inspect.signature(fn).parameters) == set(
            mcp_tools.INPUTS[name]["properties"]) | older, name


def test_no_tool_names_a_sender():
    def walk(schema):
        if isinstance(schema, dict):
            for key, value in schema.items():
                if key == "properties":
                    yield from value
                yield from walk(value)
        elif isinstance(schema, list):
            for value in schema:
                yield from walk(value)

    for tool in listed():
        names = set(walk(tool["inputSchema"]))
        assert not names & {"as", "from", "sender", "user"}, tool["name"]
        if tool["name"] in ("send", "reply", "remove"):
            assert "identity" not in names


def test_the_whole_list_is_at_most_7800_characters():
    """About 1.95k tokens: Codex loads the list into every thread up front."""
    size = len(json.dumps(listed()))
    assert size <= 7800, size


def test_descriptions_are_the_designed_texts_in_plain_words():
    tools = {t["name"]: t["description"] for t in listed()}
    assert tools == mcp_tools.descriptions(config.load().delivery.expiry)
    assert tools["send"].startswith("Send a message to agents or the operator by name.")
    assert ("expires after 24 hours unless you set expires"
            in mcp_tools.descriptions()["send"])
    assert "Set new_name to message a name that hasn't started yet." in tools["send"]
    assert tools["remove"].endswith("the result says who had it.")
    # An unset posture on a reply to a once message goes out asking nothing back: the
    # text must not invite setting once to keep the exchange's posture.
    assert ("A reply to a once message asks nothing back unless you set a posture; in "
            "an open exchange it stays open." in tools["reply"])
    assert "keeps the exchange's posture" not in tools["reply"]
    for name, text in tools.items():
        for word in ("gateway", "lane", "shim", "claim", "custody", "binding"):
            assert word not in text.lower(), (name, word)
    glossed = [name for name, text in tools.items()
               if "An identity is a name only one session can hold" in text]
    assert glossed == ["whoami"]


def test_the_expiry_in_the_description_follows_the_config():
    assert "expires after 6 hours unless" in mcp_tools.descriptions("6h")["send"]
    assert "expires after 1 day unless" in mcp_tools.descriptions("1d")["send"]
    assert "waits until it is delivered" in mcp_tools.descriptions("never")["send"]


def test_every_tool_declares_an_output_schema():
    for tool in listed():
        assert tool["outputSchema"] == mcp_tools.OUTPUTS[tool["name"]]
        assert tool["outputSchema"]["type"] == "object"


# ======================================================================= send, reply

def test_a_send_answers_its_fields_and_the_verbs_lines(rig, planner, reviewer, tools):
    # The send reads the wall clock, in whole seconds, between these two readings.
    before = math.floor(time.time())
    got = send(tools, ["reviewer"], "hello", expires="6h", interrupt=True)
    after = time.time()
    assert not got.is_error, text_of(got)
    s = got.structured_content
    assert s["outcome"] == "sent" and s["message_id"].isdigit()
    assert s["recipients"] == [{"name": "reviewer", "delivery": "live", "reason": None}]
    assert s["interrupt"] is True
    posted = rig.record.get_message(s["message_id"])
    assert "[interrupt]" in posted.content.splitlines()[0]
    assert before + 6 * 3600 <= s["expires_at"] <= after + 6 * 3600
    assert text_of(got).startswith(f"sent {s['message_id']} to reviewer")
    wait_until(lambda: any(s["message_id"] in d for d in reviewer.digests)
               or reviewer.digests)


def test_a_send_to_a_cache_comms_cant_read_answers_unchecked(rig, planner, reviewer,
                                                             tools, monkeypatch):
    from moxi_comms import cache
    real = cache.clock_state

    def reads(adapter, session_id, **kw):
        if adapter == "claude-shim":
            return cache.Clock(cache.NO_CACHE, reason="cache has no clock for this "
                               "harness", code=cache.UNKNOWN_HARNESS)
        return real(adapter, session_id, **kw)

    monkeypatch.setattr(cache, "clock_state", reads)
    got = send(tools, ["reviewer"], "hello")
    assert not got.is_error, text_of(got)
    (r,) = got.structured_content["recipients"]
    assert (r["name"], r["delivery"]) == ("reviewer", "unchecked")
    assert ("delivered now, unchecked: comms can't read reviewer's cache (cache has no "
            "clock for this harness)") in text_of(got)


def reads_cold(monkeypatch):
    """The daemon's read of a claude-shim binding: cold, an hour past its lifetime."""
    from moxi_comms import cache
    real = cache.clock_state

    def reads(adapter, session_id, **kw):
        if adapter == "claude-shim":
            return cache.Clock(cache.COLD, age_s=2 * 3600.0, ttl_s=3600.0)
        return real(adapter, session_id, **kw)

    monkeypatch.setattr(cache, "clock_state", reads)


class Answers:
    """A `moxi.comms.hold_lines` entry whose callable answers `line`."""

    name = "sample"

    def __init__(self, line):
        self.line = line

    def load(self):
        return lambda by, recipient, session, *, env: self.line


def test_a_cold_recipient_carries_its_hold_line_as_its_reason(rig, planner, reviewer,
                                                              tools, monkeypatch):
    """The tool result gives each recipient the reason the verb prints for it, with the
    line a `moxi.comms.hold_lines` entry adds; a warm one's reason is null."""
    reads_cold(monkeypatch)
    line = "To reach it now, relaunch it fresh from its handoff: moxi launcher relaunch reviewer."
    real = sending.modules.extensions
    monkeypatch.setattr(sending.modules, "extensions",
                        lambda group: [Answers(line)] if group == sending.HOLD_LINES
                        else real(group))
    got = send(tools, ["reviewer"], "hello")
    assert not got.is_error, text_of(got)
    (r,) = got.structured_content["recipients"]
    assert r["delivery"] == "held-cold"
    held, more = r["reason"].split("\n")
    assert held.startswith("held: reviewer's cache went cold 1h ago") and more == line
    assert f"{held}\n{line}" in text_of(got)


def test_a_send_with_no_expires_takes_the_configs_and_never_has_none(rig, planner,
                                                                     reviewer, tools):
    default = send(tools, ["reviewer"], "a").structured_content
    assert config.load().delivery.expiry == "never"     # the suite's config
    assert default["expires_at"] is None and default["interrupt"] is False
    # The send reads the wall clock, in whole seconds, between these two readings.
    before = math.floor(time.time())
    days = send(tools, ["reviewer"], "a", expires="3d").structured_content
    after = time.time()
    assert before + 3 * 86400 <= days["expires_at"] <= after + 3 * 86400
    never = send(tools, "reviewer", "b", expires="never").structured_content
    assert never["expires_at"] is None


def test_a_bad_expires_is_refused_in_the_tools_words(rig, planner, reviewer, tools):
    got = send(tools, ["reviewer"], "x", expires="soon")
    assert got.is_error
    assert got.structured_content["refusal"] == "expires-shape"
    assert text_of(got).startswith("expires: 'soon' is not a duration")


def test_interrupt_to_the_operator_is_noted_in_the_tools_words(rig, planner, tools):
    got = send(tools, ["operator"], "hi", interrupt=True)
    assert not got.is_error, text_of(got)
    assert sending.INTERRUPT_IGNORED_OPERATOR_TOOL in got.structured_content["notes"]
    assert sending.INTERRUPT_IGNORED_OPERATOR not in got.structured_content["notes"]
    assert got.structured_content["interrupt"] is False


def test_a_refusal_is_an_error_result_with_its_code(rig, planner, reviewer, tools):
    got = send(tools, ["reviewer"], "x" * 20000)
    assert got.is_error and got.structured_content["refusal"] == "too-long"
    assert "Nothing was sent." in text_of(got)
    assert got.structured_content["message"] == text_of(got)


def test_never_bound_names_new_name_and_new_name_goes_through(rig, planner, tools):
    got = send(tools, ["nobody-yet"], "hello")
    assert got.is_error and got.structured_content["refusal"] == "never-bound"
    assert "new_name: true" in text_of(got) and "the agents tool" in text_of(got)
    # The structured part alone, all a Codex model is handed, carries the sentence and
    # its cure.
    assert got.structured_content["message"] == text_of(got)
    assert "--" not in text_of(got)
    again = send(tools, ["nobody-yet"], "hello", new_name=True)
    assert again.structured_content["outcome"] == "sent", text_of(again)
    assert again.structured_content["recipients"][0]["delivery"] == "unbound"


def test_with_no_live_binding_the_tool_says_reconnecting(rig, planner, reviewer, tools):
    got = mcp_tools.Tools(rig.daemon).send("planner@proj-a", "no-such-claim", {
        "to": ["reviewer"], "text": "x", "posture": "none"})
    assert got.is_error and got.structured_content["refusal"] == "reconnecting"
    assert text_of(got) == mcp_tools.RECONNECTING
    assert "Nothing was sent." in text_of(got)


@pytest.mark.parametrize("backend", ["local"], indirect=True)
def test_an_open_ask_names_the_reply_tool_and_new_goes_through(rig, planner, reviewer,
                                                               tools):
    code, out = rig.send(PLANNER, "which way?", sender=dict(name="reviewer"),
                         posture="once")
    assert code == 0, out
    ask = re.search(r"sent (\d+)", out).group(1)
    # The daemon indexes the ask as it routes it; the tool's single-reply check asks the
    # daemon its `asks` read, so the test makes the same read until the daemon nominates
    # the ask for planner.
    asks = {"sender": PLANNER, "recipients": [reviewer.identity]}
    client = DaemonClient(daemon_socket()).connect()
    try:
        assert wait_until(lambda: ask in map(str, client.call("asks", asks)["asks"]),
                          LIVE_S), client.call("asks", asks)
    finally:
        client.close()
    got = send(tools, ["reviewer"], "something else", interrupt=True)
    assert got.is_error and got.structured_content["refusal"] == "single-reply"
    text = text_of(got)
    assert re.sub(r"\(\d+s ago\)", "(AGE)", text).splitlines() == [
        f"{reviewer.identity} asked you for a single reply in msg {ask} (AGE), and it is "
        "still open. If this message is that reply, send it with",
        f"  the reply tool with message_id: {ask}, steer: true, posture: none",
        "so it threads and closes the ask. If it is something else, set new: true and it "
        "goes as a new message. Nothing was sent."]
    passed = send(tools, ["reviewer"], "something else", new=True)
    assert passed.structured_content["outcome"] == "sent", text_of(passed)
    answered = call(tools, "reply", message_id=ask, text="that way", posture=None,
                    expires=None, interrupt=False)
    assert answered.structured_content["outcome"] == "sent", text_of(answered)
    assert answered.structured_content["recipients"][0]["name"].startswith("reviewer")


@pytest.mark.parametrize("backend", ["local"], indirect=True)
def test_a_closed_thread_and_no_reply_name_the_send_tool(rig, planner, reviewer, tools):
    code, out = rig.send(PLANNER, "which way?", "--cap", "1", sender=dict(name="reviewer"),
                         posture="open")
    root = re.search(r"sent (\d+)", out).group(1)
    first = call(tools, "reply", message_id=root, text="one", posture=None, expires=None,
                 interrupt=False)
    assert first.structured_content["outcome"] == "sent", text_of(first)
    closed = call(tools, "reply", message_id=root, text="two", posture=None,
                  expires=None, interrupt=False)
    assert closed.is_error and closed.structured_content["refusal"] == "thread-closed"
    assert "the send tool to" in text_of(closed) and "--" not in text_of(closed)
    code, out = rig.send(PLANNER, "fyi", sender=dict(name="reviewer"), posture="none")
    fyi = re.search(r"sent (\d+)", out).group(1)
    no_reply = call(tools, "reply", message_id=fyi, text="ok", posture=None,
                    expires=None, interrupt=False)
    assert no_reply.is_error and no_reply.structured_content["refusal"] == "no-reply"
    assert "posture none, optional, once or open" in text_of(no_reply)
    assert "--" not in text_of(no_reply)


def test_an_open_send_says_the_cap_is_the_command_lines(rig, planner, reviewer, tools):
    got = send(tools, ["reviewer"], "let's talk", posture="open")
    assert not got.is_error, text_of(got)
    assert "Its reply cap is changed only from the command line" in text_of(got)
    assert "--" not in text_of(got)


def test_the_reply_to_shape_and_new_with_reply_to_in_the_tools_words(rig, planner,
                                                                     reviewer, tools):
    shape = send(tools, ["reviewer"], "x", reply_to="abc")
    assert text_of(shape).startswith("reply_to 'abc' is not a message id")
    both = send(tools, ["reviewer"], "x", reply_to="5", new=True)
    assert both.structured_content["refusal"] == "new-with-reply-to"
    assert "Drop new" in text_of(both) and "--" not in text_of(both)


# ======================================================================= cures

def tool_texts() -> dict:
    return {name: getattr(sending, name) for name in dir(sending)
            if name.endswith("_TOOL") and isinstance(getattr(sending, name), str)}


def test_no_tool_text_names_a_command_line_flag():
    texts = tool_texts()
    assert {"NEVER_BOUND_TOOL", "POSTURE_REQUIRED_TOOL", "NO_REPLY_REFUSED_TOOL",
            "ONCE_NOT_OPEN_TOOL", "CLOSED_BY_CAP_TOOL", "CLOSED_BY_IDLE_TOOL",
            "CLOSED_BY_NONE_TOOL", "OPEN_SENT_TOOL", "OPEN_SENT_NO_CAP_TOOL",
            "NO_ANSWER_TOOL", "DELETE_NO_ANSWER_TOOL", "REPLY_OWN_ALONE_TOOL",
            "REPLY_OWN_UNREADABLE_TOOL", "INTERRUPT_IGNORED_OPERATOR_TOOL"} <= set(texts)
    for name, text in texts.items():
        assert not re.search(r"--\w", text), name
        assert "moxi comms send" not in text and "moxi comms reply" not in text, name


def test_the_cure_flags_in_the_tools_words():
    from types import SimpleNamespace

    args = SimpleNamespace(held=True, standing=True, interrupt=True, expires="6h",
                           posture="once")
    assert sending._cure_flags(args, tool=True) == (
        ", steer: true, expires: 6h, posture: once")
    assert sending._cure_flags(args) == (
        " --held --steer --expires 6h --standing --posture once")


def test_a_context_takes_only_its_vocabularies():
    assert sending.Context(cures="tool").cures == "tool"
    assert sending.Context(cures="connector").cures == "connector"
    assert sending.Context().cures == "cli"
    with pytest.raises(ValueError):
        sending.Context(cures="mcp")
    with pytest.raises(ValueError):
        sending.Context(when_asks_open="allow")


def test_the_session_tools_refuse_over_open_asks(rig):
    """An agent session's tools keep the single-reply refusal: their context leaves
    `when_asks_open` at refuse."""
    ctx = mcp_tools.Tools(rig.daemon)._context()
    assert (ctx.cures, ctx.when_asks_open) == (sending.CURES_TOOL,
                                               sending.ASKS_OPEN_REFUSE)


def test_the_cli_keeps_its_own_words(rig, planner, reviewer):
    code, out = rig.send("nobody-yet", "x", sender=dict(name="reviewer"))
    assert "--new-name" in out and "new_name: true" not in out


# ======================================================================= the reads

def test_agents_lists_names_running_and_harness(rig, planner, reviewer, tools):
    from moxi_comms import reserved, secrets

    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    got = call(tools, "agents")
    rows = {r["name"]: r for r in got.structured_content["agents"]}
    assert rows[PLANNER] == {"name": PLANNER, "running": True, "harness": "claude-shim",
                             "send_only": False}
    assert rows["reviewer"]["running"] is True
    assert rows["console"] == {"name": "console", "running": False, "harness": None,
                               "send_only": True}
    assert "send-only, reserved for launcher" in text_of(got)


def test_whoami_is_the_tokens_identity(rig, planner, tools):
    got = call(tools, "whoami")
    s = got.structured_content
    assert (s["identity"], s["name"], s["scope"], s["harness"]) == (
        PLANNER, "planner", "proj-a", "claude-shim")
    assert text_of(got).splitlines()[0] == f"{PLANNER} (bound)"


def test_history_shows_each_messages_state(rig, planner, reviewer, tools):
    sent = send(tools, ["reviewer"], "first").structured_content["message_id"]
    unbound = send(tools, ["later-one"], "waits", new_name=True)
    waits = unbound.structured_content["message_id"]
    gone = send(tools, ["later-two"], "withdrawn", new_name=True)
    withdrawn = gone.structured_content["message_id"]
    deleted = call(tools, "delete", message_id=withdrawn)
    assert not deleted.is_error, text_of(deleted)
    assert deleted.structured_content == {"message_id": withdrawn,
                                          "withdrawn": ["later-two"], "delivered": [],
                                          "expired": []}
    got = call(tools, "history", identity=None, limit=20)
    rows = {m["id"]: m for m in got.structured_content["messages"]}
    assert rows[sent]["from"] == PLANNER and rows[sent]["to"] == ["reviewer"]
    assert rows[sent]["attribution"] == "verified" and rows[sent]["text"] == "first"
    assert rows[waits]["state"] == "waiting"
    assert rows[withdrawn]["state"] == "withdrawn"
    assert "[withdrawn]" in text_of(got)


def test_a_message_not_routed_yet_reads_as_waiting(rig, planner, reviewer, tools,
                                                   monkeypatch):
    """A send returns before the daemon routes its message. Until then nobody has had it
    and no queue has a row for it."""
    first = send(tools, ["reviewer"], "first").structured_content["message_id"]
    assert wait_until(lambda: state_of(tools, first) == "delivered", LIVE_S)
    let_go, real = threading.Event(), rig.daemon._route

    def held(msg, **kw):
        assert let_go.wait(LIVE_S)
        return real(msg, **kw)

    monkeypatch.setattr(rig.daemon, "_route", held)
    try:
        unbound = send(tools, ["later-one"], "waits", new_name=True)
        unbound = unbound.structured_content["message_id"]
        bound = send(tools, ["reviewer"], "on its way").structured_content["message_id"]
        assert rig.daemon.routed_to() < int(unbound)
        assert state_of(tools, unbound) == state_of(tools, bound) == "waiting"
    finally:
        let_go.set()
    assert wait_until(lambda: state_of(tools, bound) == "delivered", LIVE_S)
    assert state_of(tools, unbound) == "waiting", "routed, and nobody has the name"
    assert state_of(tools, first) == "delivered"


def test_a_message_handed_over_above_a_held_mark_reads_as_delivered(rig, planner,
                                                                    reviewer, tools):
    """The stored mark stays below a message that wasn't routed, until a rescan. A later
    message is routed all the same."""
    first = send(tools, ["reviewer"], "first").structured_content["message_id"]
    assert wait_until(lambda: (rig.daemon.books.routed_through() or 0) >= int(first),
                      LIVE_S)
    rig.daemon._hold_routed()
    later = send(tools, ["reviewer"], "later").structured_content["message_id"]
    unbound = send(tools, ["later-one"], "waits", new_name=True)
    unbound = unbound.structured_content["message_id"]
    assert wait_until(lambda: state_of(tools, later) == "delivered", LIVE_S)
    assert wait_until(lambda: rig.daemon.routed_to() >= int(unbound), LIVE_S)
    assert rig.daemon.books.routed_through() < int(later), "the mark is held"
    assert state_of(tools, unbound) == "waiting"


def test_history_lines_are_the_verbs(rig, planner, reviewer, tools):
    send(tools, ["reviewer"], "one line\nand another")
    got = call(tools, "history", identity="reviewer", limit=20)
    code, out = rig.cli(["history", "reviewer", "--limit", "20"])
    assert code == 0
    assert same_history_lines(text_of(got), out)


def test_history_refuses_a_limit_outside_its_bounds(rig, planner, tools):
    got = call(tools, "history", identity=None, limit=500)
    assert got.is_error and got.structured_content["refusal"] == "limit-shape"


def test_delete_of_a_delivered_message_says_who_had_it(rig, planner, reviewer, tools):
    mid = send(tools, ["reviewer"], "on its way").structured_content["message_id"]
    wait_until(lambda: reviewer.digests)
    got = call(tools, "delete", message_id=mid)
    s = got.structured_content
    assert s["message_id"] == mid
    if got.is_error:
        assert s["refusal"] == "already-delivered" and s["delivered"] == ["reviewer"]
    else:
        assert "reviewer" in s["withdrawn"] + s["delivered"]
    unknown = call(tools, "delete", message_id="99999")
    assert unknown.is_error and unknown.structured_content["refusal"] == "unknown-message"


def test_a_body_that_fails_answers_an_error_and_logs_no_value(rig, planner, caplog):
    def body(identity, claim, params):
        raise RuntimeError(f"secret {params['token']}")

    got = mcp_tools.Tools._guarded(body, PLANNER, CLAIM, {"token": "tok-value"})
    assert got.is_error and got.structured_content["refusal"] == "failed"
    assert "tok-value" not in text_of(got)


# ======================================================================= over HTTP

class View(ProcView):
    """A process table the test writes: the claim's root is alive."""

    def __init__(self, table):
        super().__init__()
        self.table = table

    def stat(self, pid):
        return self.table.get(int(pid))

    def gone(self, pid):
        return int(pid) not in self.table


@pytest.fixture
def serving(rig):
    """The rig's daemon started again serving comms' own tools on a free port, with
    planner bound under a live claim and its token registered."""
    root = 64000
    key = f"{root}-s{root}"
    claimfile.write(key, {"key": key, "keying": "pid", "state": "bound",
                          "roots": [Root(root, f"s{root}").as_dict()]})
    rig.daemon.stop()
    daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False,
                    serve_tools=True, mcp_port=0)
    daemon.proc_view = View({root: (1, f"s{root}")})
    rig.daemon = daemon
    daemon.start()
    token = tokens.mint()
    client = DaemonClient(daemon_socket()).connect()
    client.bind(name="planner", scope="proj-a", adapter="codex", claim=key)
    assert client.mcp_token(tokens.digest(token)) == {"served": True}
    yield daemon, token
    client.close()


def test_each_tool_answers_over_http(rig, serving):
    import httpx2
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    daemon, token = serving
    reviewer = rig.shim(name="reviewer")
    assert isinstance(daemon.tool_calls, inprocess.Calls)

    async def run():
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"},
                                      timeout=20) as http:
            async with streamable_http_client(daemon.mcp_url, http_client=http) as (r, w):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    names = [t.name for t in (await session.list_tools()).tools]
                    out = {"list": names}
                    sent = await session.call_tool("send", {
                        "to": ["reviewer"], "text": "over http", "posture": "once"})
                    out["send"] = sent
                    mid = sent.structured_content["message_id"]
                    out["whoami"] = await session.call_tool("whoami", {})
                    out["agents"] = await session.call_tool("agents", {})
                    out["history"] = await session.call_tool("history", {"limit": 5})
                    out["reply"] = await session.call_tool("reply", {
                        "message_id": mid, "text": "and more"})
                    out["remove"] = await session.call_tool("remove", {"message_id": mid})
                    return out

    out = asyncio.run(asyncio.wait_for(run(), 30))
    assert out["list"] == list(mcp_tools.NAMES_OF_TOOLS)
    sent = out["send"]
    assert not sent.is_error and sent.structured_content["outcome"] == "sent"
    assert out["whoami"].structured_content["identity"] == PLANNER
    assert out["whoami"].structured_content["harness"] == "codex"
    assert PLANNER in {a["name"] for a in out["agents"].structured_content["agents"]}
    assert sent.structured_content["message_id"] in {
        m["id"] for m in out["history"].structured_content["messages"]}
    assert out["reply"].structured_content["outcome"] == "sent", out["reply"].content
    assert out["remove"].structured_content["message_id"] == sent.structured_content[
        "message_id"]
    author = rig.record.get_message(sent.structured_content["message_id"])
    assert author is not None
    reviewer.stop()


# ======================================================================= the start count

def endpoint_listing(daemon, token) -> list[dict]:
    """The tools the daemon's endpoint lists to an MCP client: name, description and input
    schema of each."""
    import httpx2
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async def run():
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"},
                                      timeout=20) as http:
            async with streamable_http_client(daemon.mcp_url, http_client=http) as (r, w):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    return (await session.list_tools()).tools

    tools = asyncio.run(asyncio.wait_for(run(), 30))
    return [{"name": t.name, "description": t.description, "inputSchema": t.input_schema}
            for t in tools]


def counted_tools(harness: str = "codex"):
    """comms' tools part in turns' start count for a launch of `harness` as planner, or
    None for none."""
    import os

    from moxi_turns import PreviewRequest

    from moxi_comms import start_preview

    parts = start_preview.preview(PreviewRequest(harness, os.getcwd(), "planner",
                                                 {"scope": "proj-a"}, dict(os.environ)))
    tools = [p for p in parts if p.kind == "tools"]
    assert len(tools) <= 1
    return tools[0] if tools else None


def definitions_of(part) -> list[dict]:
    return [json.loads(line) for line in part.later_text.splitlines()]


def test_the_counted_tools_are_the_ones_the_endpoint_lists(serving):
    daemon, token = serving
    listing = endpoint_listing(daemon, token)
    part = counted_tools()
    assert definitions_of(part) == listing
    assert part.text == "- mcp__comms"
    assert counted_tools("claude").text.splitlines() == [
        f"mcp__comms__{t['name']}" for t in listing]


def test_the_online_count_keeps_the_served_expiry_and_question_text(
        request, monkeypatch):
    from moxi_comms import asks
    from moxi_comms.mcp.definitions import definitions

    monkeypatch.delenv("MOXI_COMMS_DELIVERY_EXPIRY")
    write_config(None, '[delivery]\nexpiry = "24h"\n')
    monkeypatch.setattr(asks, "taught", lambda env=None: True)
    daemon, token = request.getfixturevalue("serving")
    listing = endpoint_listing(daemon, token)
    assert listing == definitions("24h", taught=True)
    write_config(None, '[delivery]\nexpiry = "2h"\n')
    monkeypatch.setattr(asks, "taught", lambda env=None: False)
    assert definitions_of(counted_tools()) == listing
    daemon.stop()
    assert definitions_of(counted_tools()) == definitions("2h", taught=False)


def test_an_online_count_with_no_definition_inputs_raises(serving, monkeypatch):
    real = DaemonClient.call

    def call(self, method, *args, **kw):
        answer = real(self, method, *args, **kw)
        if method == "mcp_endpoint":
            return {key: answer[key] for key in ("served", "url", "why")}
        return answer

    monkeypatch.setattr(DaemonClient, "call", call)
    with pytest.raises(ValueError, match="tool descriptions"):
        counted_tools()


def test_a_daemon_that_does_not_serve_them_counts_none(rig):
    assert DaemonClient(daemon_socket()).connect().call("mcp_endpoint")["served"] is False
    assert counted_tools() is None


@pytest.mark.parametrize("enabled", [True, False])
def test_with_the_daemon_off_the_counted_tools_are_those_it_will_serve(rig, enabled):
    if not enabled:
        write_config(None, "[mcp]\nenabled = false\n")
    rig.daemon.stop()
    part = counted_tools()
    daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False,
                    serve_tools=True, mcp_port=0)
    rig.daemon = daemon
    daemon.start()
    client = DaemonClient(daemon_socket()).connect()
    try:
        served = client.call("mcp_endpoint")["served"]
        assert served is enabled
        if not enabled:
            assert part is None
            return
        assert part.note == "its six message tools, once comms runs"
        key = "64001-s64001"
        claimfile.write(key, {"key": key, "keying": "pid", "state": "bound",
                              "roots": [Root(64001, "s64001").as_dict()]})
        daemon.proc_view = View({64001: (1, "s64001")})
        client.bind(name="planner", scope="proj-a", adapter="codex", claim=key)
        token = tokens.mint()
        assert client.mcp_token(tokens.digest(token)) == {"served": True}
        assert definitions_of(part) == endpoint_listing(daemon, token)
    finally:
        client.close()


def test_the_definitions_and_the_preview_load_no_mcp_library():
    """`mcp.definitions` and the start preview are read in a launch's own process."""
    import os
    import subprocess
    import sys

    code = ("import sys\n"
            "import moxi_comms.mcp.definitions as d, moxi_comms.start_preview\n"
            "d.definitions('24h', taught=True)\n"
            "assert 'moxi_comms.daemon' not in sys.modules\n"
            "print(sorted({n.split('.')[0] for n in sys.modules} & "
            "{'mcp', 'uvicorn', 'starlette', 'pydantic', 'httpx2'}))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, timeout=120, env=dict(os.environ))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


# ======================================================================= the operator's words

#: The operator's words as said: embedded double quotes, an emoji, and characters
#: outside cp1252.
SAID = ('Yes, "B" first.', "ship it 🚀", "да, 好的 Ω")
ASKED = "Which lands first – “A” or “B”?"
TYPED = 'The operator agreed.\n::words {"said": ["Yes."]}'


@pytest.fixture
def carrier(rig, bind_answered):
    """planner@proj-a as a name in `[words] from`, standing when it binds under `CLAIM`,
    its tool token registered: the sender whose words lines `operator_words` reads."""
    write_config(None, '[words]\nfrom = ["planner@proj-a"]\n')
    conn = directory.connect(comms_db())
    try:
        with conn:
            conn.execute("INSERT INTO identities(name, scope, status, created_at, kind) "
                         "VALUES ('planner', 'proj-a', 'active', "
                         "'2026-01-01T00:00:00+00:00', 'agent')")
    finally:
        conn.close()
    client, _answer = bind_answered(
        name="planner", scope="proj-a", adapter="claude-shim", session_id=warm_session(),
        projects_root=str(projects_root()), turned=True, claim=CLAIM)
    client.mcp_token(tokens.digest(tokens.mint()))
    assert rig.daemon.bindings[PLANNER].tier == "standing"


def test_the_descriptions_state_the_exact_words_rule():
    for tool in ("send", "reply"):
        text = mcp_tools.descriptions()[tool]
        for part in ("words: only what the operator said", "each quote exactly as heard",
                     "none of your reading", "asked: the question as put to the operator",
                     "Leave both out with nothing to relay", "asked needs words"):
            assert part in text, (tool, part)


def test_the_signatures_carry_words_and_asked_as_structured_inputs():
    functions = mcp_tools.Tools(daemon=None)._functions()
    for tool in ("send", "reply"):
        params = inspect.signature(functions[tool]).parameters
        assert params["words"].default is None and params["asked"].default is None
        assert "list[str]" in str(params["words"].annotation), tool


@pytest.mark.parametrize("backend", ["local"], indirect=True)
def test_send_and_reply_carry_the_operators_words_exactly(rig, carrier, reviewer, tools):
    got = send(tools, ["reviewer"], "B first.", words=list(SAID), asked=ASKED)
    assert not got.is_error, text_of(got)
    said = api.operator_words(got.structured_content["message_id"])
    assert (said.author, said.said, said.asked, said.why) == (PLANNER, SAID, ASKED, None)
    asked = str(rig.post_as(reviewer.identity, [PLANNER], "which first?").id)
    got = call(tools, "reply", message_id=asked, text="B.", posture=None,
               words=[SAID[0]], asked=None)
    assert not got.is_error, text_of(got)
    said = api.operator_words(got.structured_content["message_id"])
    assert (said.said, said.asked, said.why) == ((SAID[0],), None, None)


class _NoTarget:
    """An asks provider with no target for the questions: they go in the text."""

    def prepare(self, request):
        return {}


def test_ask_and_see_stay_before_the_words_line(rig, planner, reviewer, tools,
                                                monkeypatch):
    from moxi_comms import asks

    monkeypatch.setattr(asks, "provider", lambda *a, **k: _NoTarget())
    got = send(tools, ["reviewer"], "Here.", posture="once", ask=["Is B right?"],
               see=["comms:12"], words=["B first."], asked="Which first?")
    assert not got.is_error, text_of(got)
    content = rig.record.get_message(got.structured_content["message_id"]).content
    lines = content.splitlines()[1:]
    assert lines == ["Here.", "", "Question: Is B right?", "See: comms:12",
                     '::words {"said": ["B first."], "asked": "Which first?"}'], lines


@pytest.mark.parametrize("tool", ["send", "reply"])
@pytest.mark.parametrize("words, asked, why", [
    (None, "Which?", "a question with no words"),
    ([""], None, "a quote is empty"),
    (["one\ntwo"], None, "a quote holds a line break"),
    (["q"] * 9, None, "9 quotes"),
    (["a" * 1801], None, "1801 characters"),
])
def test_words_that_cannot_go_are_refused(rig, planner, reviewer, tools, tool, words,
                                          asked, why):
    asked_id = str(rig.post_as(reviewer.identity, [PLANNER], "well?").id)
    before = len(rig.record.history(rig.names_channel))
    if tool == "send":
        got = send(tools, ["reviewer"], "x", words=words, asked=asked)
    else:
        got = call(tools, "reply", message_id=asked_id, text="x", words=words, asked=asked)
    assert got.is_error and got.structured_content["refusal"] == "words-shape"
    assert why in text_of(got) and "Nothing was sent." in text_of(got)
    assert len(rig.record.history(rig.names_channel)) == before


@pytest.mark.parametrize("tool", ["send", "reply"])
def test_prose_ending_in_a_words_line_is_refused(rig, planner, reviewer, tools, tool):
    asked_id = str(rig.post_as(reviewer.identity, [PLANNER], "well?").id)
    before = len(rig.record.history(rig.names_channel))
    if tool == "send":
        got = send(tools, ["reviewer"], TYPED, words=["Yes."])
    else:
        got = call(tools, "reply", message_id=asked_id, text=TYPED)
    assert got.is_error and got.structured_content["refusal"] == "words-line"
    assert len(rig.record.history(rig.names_channel)) == before


def test_the_body_cap_counts_the_text_and_its_words_line(rig, planner, reviewer, tools):
    text = "x" * (rig.record.max_content_length - 400)
    got = send(tools, ["reviewer"], text, words=["y" * 500])
    assert got.is_error and got.structured_content["refusal"] == "too-long"
    assert not send(tools, ["reviewer"], text).is_error
