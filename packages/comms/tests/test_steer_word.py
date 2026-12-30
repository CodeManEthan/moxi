"""The word for a message that asks to go into the recipient's running turn: `steer`.

The command's `--steer`, the tools' `steer`, the API's `steer=` and the frame line's
`[steered]` are what a person or an agent meets; each older spelling (`--interrupt`, the
tools' and the API's `interrupt`) is taken and does exactly what the new one does. What is
stored and what goes over comms' own wire keeps its old spelling to the character, so
that older and newer versions read each other: line zero's `[interrupt]`, the payload's
`interrupt`, the store's column, the wire's capability and the keys a kept `tell` stores.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import re
import time
from pathlib import Path

import pytest
from conftest import no_cold_at, wait_until
from test_mcp_tools import serving  # noqa: F401 -- a fixture, found by name
from test_page_acts import body as page_body
from test_page_acts import post_raw
from test_page import run as run_page
from test_steer_told import (BUILDER, CODER, DIRECTOR_NOTE, HERALD, MAKER, agent, four,
                             mcp_planner, no_promise, notes_of, three_notes, tool_send)

from moxi import exit as moxi_exit
from moxi_comms import (api, cli, glossary, machine_line, page, reserved, roster_view,
                        secrets, sending, teller, wire)
from moxi_comms.adapters.claude_shim import frame_line, render_digest
from moxi_comms.mcp import tools as mcp_tools

assert mcp_planner  # a fixture, found by name

PACKAGE = Path(__file__).resolve().parents[1]
#: The three spellings of the typed wish to steer on the command line.
SPELLINGS = [("--steer",), ("--interrupt",), ("--steer", "--interrupt")]
#: The same, as the tools' and the API's keywords.
KEYWORDS = [{"steer": True}, {"interrupt": True}, {"steer": True, "interrupt": True}]


@pytest.fixture
def backend():
    return "local"


def masked(text: str) -> str:
    """`text` with each message id in it as `ID`, so two sends compare."""
    return re.sub(r"\b\d{6,}\b", "ID", text)


def line_zero(rig, out: str) -> str:
    mid = re.search(r"^sent (\d+)", out, re.M).group(1)
    return rig.record.get_message(mid).content.splitlines()[0]


# =========================================================================== the command

@pytest.mark.parametrize("spelling", SPELLINGS, ids=" ".join)
def test_each_spelling_sends_the_same_line_notes_and_code(rig, spelling):
    four(rig)
    to = ",".join([BUILDER, MAKER, CODER])
    code, out = rig.send(to, "look", *spelling, sender=HERALD)
    assert code == 0, out
    assert notes_of(out) == [three_notes()[0], three_notes()[2]]
    zero = line_zero(rig, out)
    assert machine_line.INTERRUPT_TOKEN in zero and "[steered]" not in zero
    base_code, base = rig.send(to, "look", "--steer", sender=HERALD)
    assert (code, masked(out)) == (base_code, masked(base))
    assert no_cold_at(line_zero(rig, base)) == no_cold_at(zero)
    no_promise(out)


@pytest.mark.parametrize("spelling", SPELLINGS, ids=" ".join)
def test_each_spelling_checks_the_same(rig, spelling):
    four(rig)
    code, out = rig.send(BUILDER, "look", *spelling, "--check", sender=HERALD)
    assert code == 0 and out.startswith(sending.WOULD_SEND), out
    assert notes_of(out) == [DIRECTOR_NOTE.format(name=BUILDER)]
    assert (code, out) == rig.send(BUILDER, "look", "--steer", "--check", sender=HERALD)


@pytest.mark.parametrize("spelling", SPELLINGS, ids=" ".join)
def test_each_spelling_replies_the_same(rig, spelling):
    four(rig)
    got = []
    for flags in (spelling, ("--steer",)):
        mid = rig.post_as(BUILDER, ["herald@proj-a"], "which one?").id
        code, out = rig.cli(["reply", str(mid), "the second", *flags], **HERALD)
        got.append((code, masked(out), masked(line_zero(rig, out))))
    assert got[0] == got[1]
    code, out, zero = got[0]
    assert code == 0 and notes_of(out) == [DIRECTOR_NOTE.format(name=BUILDER)]
    assert machine_line.INTERRUPT_TOKEN in zero


@pytest.mark.parametrize("spelling", SPELLINGS, ids=" ".join)
@pytest.mark.parametrize("verb", ["send", "reply", "check"])
def test_each_spelling_beside_held_is_refused_in_the_new_words(rig, spelling, verb):
    rig.shim(name="x")
    before = len(rig.record.history(rig.names_channel))
    if verb == "reply":
        mid = rig.post_as("x", ["herald"], "which one?").id
        before += 1
        code, out = rig.cli(["reply", str(mid), "hi", *spelling, "--held"], **HERALD)
    else:
        extra = ("--check",) if verb == "check" else ()
        code, out = rig.send("x", "hi", *spelling, "--held", *extra, sender=HERALD)
    assert code == moxi_exit.USAGE, out
    assert sending.INTERRUPT_WITH_HELD in out
    assert out.strip().endswith(sending.INTERRUPT_WITH_HELD)
    assert "--interrupt" not in out
    assert len(rig.record.history(rig.names_channel)) == before


def test_the_refusal_beside_held_keeps_its_code():
    assert sending.INTERRUPT_WITH_HELD.startswith(
        "--steer asks for the message to go into a running turn, and --held asks for it "
        "to wait ")


@pytest.mark.parametrize("keywords", KEYWORDS, ids=lambda kw: "+".join(kw))
def test_the_api_beside_held_is_refused_with_the_same_code(rig, keywords):
    rig.shim(name="x")
    got = api.send(api.Sender.operator(rig.prov.operator_user_id), ["x"], "hi",
                   posture="none", held=True, **keywords)
    assert got.outcome == "refused" and got.refusal.code == "interrupt-with-held"
    assert got.refusal.text == sending.INTERRUPT_WITH_HELD


@pytest.mark.parametrize("spelling", SPELLINGS, ids=" ".join)
def test_each_spelling_to_the_operator_says_the_note_that_names_steer(rig, spelling):
    agent(rig, CODER, steered_by="anyone", takes_steer=True)
    code, out = rig.send(f"operator,{CODER}", "look", *spelling, sender=HERALD)
    assert code == 0, out
    assert sending.INTERRUPT_IGNORED_OPERATOR in notes_of(out)
    assert sending.INTERRUPT_IGNORED_OPERATOR.startswith(
        "NOTE: --steer was ignored for operator: ")
    assert "--interrupt" not in out


def test_the_cure_line_names_steer_whichever_spelling_was_typed():
    for spelling in SPELLINGS:
        args = cli.build_parser().parse_args(["send", "x", "hi", "--posture", "none",
                                              *spelling])
        assert sending._cure_flags(args) == " --steer --posture none"
        assert sending._cure_flags(args, tool=True) == ", steer: true, posture: none"


def test_the_help_names_steer_and_not_interrupt():
    parser = cli.build_parser()
    for verb in ("send", "reply"):
        sub = _subparser(parser, verb)
        text = sub.format_help()
        assert "--steer" in text and "--interrupt" not in text, verb
        assert "[--steer]" in sub.format_usage(), verb
    assert "[--steer]" in cli.__doc__ and "[--interrupt]" not in cli.__doc__


def _subparser(parser, verb):
    action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return action.choices[verb]


@pytest.mark.parametrize("verb", ["send", "reply"])
def test_every_prefix_of_standing_the_parser_took_without_steer_is_still_taken(verb):
    """A prefix of `--standing` that no other flag but `--steer` begins: argparse took it
    while `--steer` wasn't there, and it still means `--standing`."""
    parser = cli.build_parser()
    others = {s for a in _subparser(parser, verb)._actions for s in a.option_strings
              if s.startswith("--")} - {"--steer"}
    taken = [p for p in ("--standing"[:n] for n in range(3, len("--standing") + 1))
             if [s for s in others if s.startswith(p)] == ["--standing"]]
    assert "--st" in taken and "--sta" in taken
    lead = ["send", "x", "hi"] if verb == "send" else ["reply", "5", "hi"]
    for prefix in taken:
        args = parser.parse_args([*lead, prefix])
        assert (args.standing, args.interrupt) == (True, False), prefix
        args = parser.parse_args([*lead, prefix, "--steer"])
        assert (args.standing, args.interrupt) == (True, True), prefix
    for prefix in ("--ste", "--stee", "--int"):
        args = parser.parse_args([*lead, prefix])
        assert (args.standing, args.interrupt) == (False, True), prefix
    # After `--`, a word is the text.
    args = parser.parse_args([*lead[:2], "--", "--st"])
    assert args.text == "--st" and args.standing is False


# =========================================================================== the tools

def tool_line(rig, got) -> str:
    return rig.record.get_message(got.structured_content["message_id"]).content.splitlines()[0]


#: The `send` tool's output schema as it was published before it named `steer`: a client
#: that read it then still checks an answer against it.
EARLIER_SENT = {
    "type": "object",
    "properties": {
        "outcome": {"type": "string", "enum": ["sent", "unknown"]},
        "message_id": {"type": ["string", "null"]},
        "recipients": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"},
                           "delivery": {"type": "string",
                                        "enum": ["live", "unchecked", "held-cold",
                                                 "held-flag", "waiting", "unbound",
                                                 "operator"]},
                           "reason": {"type": ["string", "null"]},
                           "steers": {"type": "boolean"}},
            "required": ["name", "delivery", "reason"]}},
        "expires_at": {"type": ["integer", "null"]},
        "interrupt": {"type": "boolean"},
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["outcome", "message_id", "recipients", "expires_at", "interrupt",
                 "notes"],
}


_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def fits(value, schema, where="answer") -> None:
    """Check `value` against `schema`, in the few words of JSON Schema the tools' output
    schemas use: `type`, `enum`, `properties`, `required`, `additionalProperties` and
    `items`."""
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        ok = any(type(value) is int if k == "integer" else isinstance(value, _TYPES[k])
                 for k in kinds)
        assert ok, f"{where}: {value!r} is not {kinds}"
    if "enum" in schema:
        assert value in schema["enum"], f"{where}: {value!r} not in {schema['enum']}"
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            assert key in value, f"{where}: {key} is missing"
        if schema.get("additionalProperties") is False:
            assert set(value) <= set(props), f"{where}: {set(value) - set(props)}"
        for key, item in value.items():
            if key in props:
                fits(item, props[key], f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for n, item in enumerate(value):
            fits(item, schema["items"], f"{where}[{n}]")


def test_the_tools_publish_steer_and_not_interrupt():
    for name in ("send", "reply"):
        props = mcp_tools.INPUTS[name]["properties"]
        assert props["steer"] == {"type": "boolean", "default": False}, name
        assert "interrupt" not in props, name
        assert "steer" in mcp_tools.descriptions()[name], name
        assert "interrupt" not in mcp_tools.descriptions()[name], name
        params = inspect.signature(mcp_tools.Tools(daemon=None)._functions()[name]).parameters
        assert params["interrupt"].default is False and params["steer"].default is False
        assert mcp_tools.OUTPUTS[name]["properties"]["steer"] == {"type": "boolean"}
        assert mcp_tools.OUTPUTS[name]["properties"]["interrupt"] == {"type": "boolean"}
        assert set(mcp_tools.OUTPUTS[name]["required"]) == {
            "outcome", "message_id", "recipients", "expires_at", "notes"}


@pytest.mark.parametrize("keywords", KEYWORDS, ids=lambda kw: "+".join(kw))
def test_each_tool_spelling_sends_the_same_and_answers_both(rig, mcp_planner, keywords):
    four(rig)
    got = tool_send(rig, [BUILDER, MAKER, CODER], **keywords)
    base = tool_send(rig, [BUILDER, MAKER, CODER], steer=True)
    assert not got.is_error, got.content[0].text
    s, b = got.structured_content, base.structured_content
    assert s["steer"] is True and s["interrupt"] is True
    drop = ("message_id", "expires_at")
    assert {k: v for k, v in s.items() if k not in drop} == {
        k: v for k, v in b.items() if k not in drop}
    assert masked(got.content[0].text) == masked(base.content[0].text)
    assert no_cold_at(tool_line(rig, got)) == no_cold_at(tool_line(rig, base))
    assert machine_line.INTERRUPT_TOKEN in tool_line(rig, got)
    fits(s, mcp_tools.OUTPUTS["send"])
    fits(s, EARLIER_SENT)
    plain = tool_send(rig, [CODER]).structured_content
    assert plain["steer"] is False and plain["interrupt"] is False
    fits(plain, EARLIER_SENT)


@pytest.mark.parametrize("keywords", KEYWORDS, ids=lambda kw: "+".join(kw))
def test_each_tool_spelling_to_the_operator_says_the_tools_note(rig, mcp_planner,
                                                                 keywords):
    got = tool_send(rig, ["operator"], **keywords)
    assert sending.INTERRUPT_IGNORED_OPERATOR_TOOL in got.structured_content["notes"]
    assert sending.INTERRUPT_IGNORED_OPERATOR_TOOL.startswith(
        "NOTE: steer was ignored for operator: ")
    assert got.structured_content["steer"] is False
    assert got.structured_content["interrupt"] is False


@pytest.mark.parametrize("keywords", KEYWORDS, ids=lambda kw: "+".join(kw))
def test_each_reply_tool_spelling_replies_the_same(rig, mcp_planner, keywords):
    four(rig)
    tools = mcp_tools.Tools(rig.daemon)
    answers = []
    for kw in (keywords, {"steer": True}):
        mid = rig.post_as(BUILDER, ["planner@proj-a"], "which one?").id
        got = tools.reply("planner@proj-a", "tools-planner-1",
                          {"message_id": str(mid), "text": "the second", **kw})
        assert not got.is_error, got.content[0].text
        answers.append(got)
    one, base = (a.structured_content for a in answers)
    assert one["notes"] == base["notes"] == [DIRECTOR_NOTE.format(name=BUILDER)]
    assert one["steer"] is one["interrupt"] is True
    assert masked(tool_line(rig, answers[0])) == masked(tool_line(rig, answers[1]))
    fits(one, mcp_tools.OUTPUTS["reply"])


def test_a_call_with_interrupt_over_http_is_taken_and_answered(rig, serving):
    """Nothing between the call and the function refuses or drops `interrupt`, which the
    published schema doesn't name, and the client's check of the answer against the
    output schema it listed passes."""
    import httpx2
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    daemon, token = serving
    reviewer = rig.shim(name="reviewer")

    async def call():
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"},
                                      timeout=20) as http:
            async with streamable_http_client(daemon.mcp_url, http_client=http) as (r, w):
                async with ClientSession(r, w) as session:
                    await session.initialize()
                    listed = {t.name: t for t in (await session.list_tools()).tools}
                    out = {}
                    for key, args in (("interrupt", {"interrupt": True}),
                                      ("steer", {"steer": True}), ("neither", {})):
                        out[key] = await session.call_tool("send", {
                            "to": ["reviewer"], "text": f"over http, {key}",
                            "posture": "none", **args})
                    return listed, out

    listed, out = asyncio.run(asyncio.wait_for(call(), 30))
    assert "interrupt" not in listed["send"].input_schema["properties"]
    for key in ("interrupt", "steer"):
        got = out[key]
        assert not got.is_error, got.content
        assert got.structured_content["steer"] is True, key
        assert got.structured_content["interrupt"] is True, key
        zero = rig.record.get_message(got.structured_content["message_id"]).content
        assert machine_line.INTERRUPT_TOKEN in zero.splitlines()[0], key
    assert out["neither"].structured_content["steer"] is False
    reviewer.stop()


# =========================================================================== the API

@pytest.fixture
def senders(rig):
    """`ticker` registered by a program, `console` reserved for the launcher, and
    `main@proj-a` bound, so each public send call can post."""
    reserved.register("ticker", chain=secrets.from_config())
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    rig.shim(name="main", scope="proj-a")
    return rig


TO = "main@proj-a"
_TELLS = iter(range(10_000))


def _tell(rig, **kw):
    return api.tell("launcher", "console", ("steer-word", str(next(_TELLS))), [TO], "x",
                    **kw)


#: Each public call that takes `interrupt=`, as this test makes it, and whether it posts.
#: The module's own list decides which calls must be here.
CALLS = {
    "check": (lambda rig, **kw: api.check(api.Sender.operator(rig.prov.operator_user_id),
                                          [TO], "x", posture="none", **kw), False),
    "send": (lambda rig, **kw: api.send(api.Sender.operator(rig.prov.operator_user_id),
                                        [TO], "x", posture="none", **kw), True),
    "send_as": (lambda rig, **kw: api.send_as("launcher", "console", [TO], "x", **kw),
                True),
    "send_scoped": (lambda rig, **kw: api.send_scoped("launcher", TO, [TO], "x",
                                                      word="digest", **kw), False),
    "send_under": (lambda rig, **kw: api.send_under("ticker", [TO], "x", **kw), True),
    "tell": (_tell, True),
}


def test_the_table_holds_every_public_call_that_takes_interrupt():
    found = {name for name in api.__all__ if callable(getattr(api, name))
             and not inspect.isclass(getattr(api, name))
             and "interrupt" in inspect.signature(getattr(api, name)).parameters}
    assert found == set(CALLS)
    for name in found:
        params = inspect.signature(getattr(api, name)).parameters
        assert params["steer"].kind is inspect.Parameter.KEYWORD_ONLY, name
        assert params["steer"].default is params["interrupt"].default is False, name
        doc = inspect.getdoc(getattr(api, name)) or ""
        assert "steer" in doc, name


@pytest.fixture
def seen(monkeypatch):
    """The typed wish to steer each call hands the verb: `args.interrupt` at the three
    ways in (`sending.run`, `run_reserved`, `run_scoped`)."""
    got = []
    for name in ("run", "run_reserved", "run_scoped"):
        real = getattr(sending, name)

        def spy(ctx, args, *a, _real=real, **kw):
            got.append(bool(getattr(args, "interrupt", False)))
            return _real(ctx, args, *a, **kw)

        monkeypatch.setattr(sending, name, spy)
    return got


def posted_zero(rig, result) -> str | None:
    if isinstance(result, teller.Told):
        ids = [s.message_id for s in result.sends if s.message_id]
        mid = ids[-1] if ids else None
    else:
        mid = result.message_id
    if mid is None:
        return None
    return rig.record.get_message(str(mid)).content.splitlines()[0]


@pytest.mark.parametrize("name", sorted(CALLS))
def test_steer_and_interrupt_post_the_same_and_neither_posts_no_mark(senders, seen, name):
    make, posts = CALLS[name]
    zeros = {}
    for label, kw in (("steer", {"steer": True}), ("interrupt", {"interrupt": True}),
                      ("both", {"steer": True, "interrupt": True}), ("neither", {})):
        before = len(seen)
        result = make(senders, **kw)
        assert seen[before:] == [label != "neither"], (label, seen[before:])
        zeros[label] = posted_zero(senders, result)
    if not posts:
        assert set(zeros.values()) == {None}
        return
    assert all(zeros.values()), zeros
    strip = re.compile(r" \[expires:\d+\]")
    marked = {no_cold_at(strip.sub("", zeros[k])) for k in ("steer", "interrupt", "both")}
    assert len(marked) == 1, zeros
    assert machine_line.INTERRUPT_TOKEN in marked.pop()
    assert machine_line.INTERRUPT_TOKEN not in zeros["neither"]


def test_comms_own_send_as_call_uses_steer(monkeypatch):
    got = {}
    monkeypatch.setattr(api, "send_as", lambda *a, **kw: got.update(kw))
    teller._send_as("launcher", "console", [TO], "x", expires=None, interrupt=True)
    assert got["steer"] is True and "interrupt" not in got


# =========================================================================== stored and sent

def test_what_is_stored_and_sent_keeps_its_spelling(senders):
    rig = senders
    shim = rig.shim(name="planner", scope="proj-a")
    code, out = rig.send("planner@proj-a", "look", "--steer", sender=HERALD)
    assert code == 0, out
    mid = re.search(r"^sent (\d+)", out, re.M).group(1)
    zero = rig.record.get_message(mid).content.splitlines()[0]
    assert re.fullmatch(r"::to planner@proj-a \[cold-at:[^\]]+\] \[interrupt\]"
                        r"( \[expires:\d+\])? \[no reply\]", zero), zero
    assert machine_line.INTERRUPT_TOKEN == "[interrupt]"
    # the payload a recipient's adapter gets
    assert wait_until(lambda: any(p["message_id"] == mid for p in shim.queue))
    (payload,) = [p for p in shim.queue if p["message_id"] == mid]
    assert payload["interrupt"] is True and "steer" not in payload
    # the store's column
    row = rig.record._conn().execute("SELECT interrupt FROM messages WHERE id = ?",
                                     (int(mid),)).fetchone()
    assert tuple(row) == (1,)
    # the wire's capability
    assert "interrupt" in wire.CAPABILITIES and "steer" not in wire.CAPABILITIES
    # the keys a kept `tell` stores
    key = ("steer-word", "kept")
    api.tell("launcher", "console", key, [TO], "x", steer=True)
    lines = [json.loads(line) for line in
             teller.record_path("launcher").read_text(encoding="utf-8").splitlines()]
    heads = [line for line in lines if line.get("key") == list(key)]
    assert heads and all("steer" not in head for head in heads), heads
    assert any(head.get("interrupt") is True for head in heads), heads


def test_a_message_an_older_comms_stored_with_the_mark_reads_as_steered(rig):
    """What an older comms wrote, line zero with `[interrupt]` and no `steer` anywhere,
    reaches the recipient's frame line as `[steered]` when it goes into a running turn."""
    shim = rig.shim(name="planner", scope="proj-a")
    stored = rig.record.post_as_identity(
        "herald", rig.names_channel, "::to planner@proj-a [interrupt]\nlook now")
    assert wait_until(lambda: any(p["message_id"] == stored.id for p in shim.queue))
    (payload,) = [p for p in shim.queue if p["message_id"] == stored.id]
    assert payload["interrupt"] is True
    assert frame_line(payload, steered=True).endswith(" · [steered]")
    assert "[interrupt]" not in render_digest([payload], steered=True)
    assert "[steered]" not in frame_line(payload)


def test_the_frame_line_ends_in_steered_and_a_message_that_waited_has_no_mark():
    payload = {"author": {"name": "lead@proj-a", "tier": "chosen",
                          "attribution": "verified"},
               "message_id": "7", "interrupt": True}
    assert frame_line(payload, steered=True).endswith(machine_line.STEERED_MARK)
    assert machine_line.STEERED_MARK == "[steered]"
    assert machine_line.STEERED_MARK not in frame_line(payload)
    assert machine_line.STEERED_MARK not in frame_line({**payload, "interrupt": False},
                                                       steered=True)


# =========================================================================== what a reader sees

@pytest.mark.parametrize("word", ["steer", "steered", "interrupt", "--steer",
                                  "--interrupt"])
def test_the_five_words_of_help_lead_to_the_one_entry(word):
    entry = glossary.lookup(word)
    assert entry is not None and entry.term == "steer"
    assert "`[steered]`" in entry.text and "`[interrupt]`" in entry.text
    assert "moxi comms send --steer" in entry.text


def test_help_steer_on_the_command_line(rig):
    code, out = rig.cli(["help", "steer"])
    assert code == 0 and out.startswith("steer"), out
    assert "[interrupt]" in out and "--interrupt" not in out
    for word in ("steered", "interrupt", "--steer", "--interrupt"):
        assert rig.cli(["help", word]) == (code, out), word


def test_seats_says_takes_no_message_mid_turn(rig):
    assert roster_view.IDLE_INTERRUPT == "takes no message mid-turn"
    agent(rig, MAKER, takes_steer=False)
    code, out = rig.cli(["agents", "--seats"])
    assert code == 0, out
    (row,) = [line for line in out.splitlines() if line.startswith(MAKER)]
    assert row.endswith("adapter claude-shim, takes no message mid-turn"), row
    assert "interrupt" not in out


# =========================================================================== the page's routes

@pytest.fixture
def page_rig(rig, monkeypatch):
    monkeypatch.delenv("MOXI_COMMS_OPERATOR", raising=False)
    return rig


def page_act(path: str, **fields) -> dict:
    status, answer = run_page(post_raw(path, json.dumps(page_body(**fields)).encode()))
    assert status == 200, answer
    return answer


def test_the_routes_take_steer_not_required_and_answer_steers():
    routes = {r.path: r for r in page.PAGE.routes}
    for path in ("/api/check", "/api/send"):
        route = routes[path]
        assert route.body["steer"].type == "bool" and route.body["steer"].required is False
        item = route.returns["recipients"].items.items["steers"]
        assert (item.type, item.nullable) == ("bool", True)


@pytest.mark.parametrize("path", ["/api/check", "/api/send"])
def test_steer_left_out_false_and_true(page_rig, path):
    rig = page_rig
    four(rig)
    seen = []
    for fields in ({}, {"steer": False}, {"steer": True}):
        answer = page_act(path, to=CODER, **fields)
        assert answer["outcome"] == ("would-send" if path == "/api/check" else "sent")
        seen.append([r["steers"] for r in answer["recipients"]])
        if path == "/api/send":
            zero = rig.record.get_message(answer["message_id"]).content.splitlines()[0]
            assert (machine_line.INTERRUPT_TOKEN in zero) is (fields.get("steer") is True)
    assert seen == [[None], [None], [True]]


def test_steers_true_false_and_null(page_rig):
    rig = page_rig
    four(rig)
    got = {to: page_act("/api/check", to=to, steer=True)["recipients"][0]["steers"]
           for to in (CODER, BUILDER, MAKER, "nobody-holds@proj-a")}
    # The operator steers every setting's agent; a harness that takes nothing mid-turn
    # it can't; a name no session holds comms can't say for.
    assert got == {CODER: True, BUILDER: True, MAKER: False, "nobody-holds@proj-a": None}


@pytest.mark.parametrize("path", ["/api/check", "/api/send"])
def test_steer_beside_held_is_refused_and_posts_nothing(page_rig, path):
    rig = page_rig
    four(rig)
    before = rig.record.history(rig.names_channel)
    answer = page_act(path, to=CODER, held=True, steer=True)
    assert answer["outcome"] == "refused"
    assert answer["refusal"] == {"code": "interrupt-with-held"}
    assert answer["message_id"] is None and answer["recipients"] == []
    assert rig.record.history(rig.names_channel) == before


def test_a_check_that_asks_to_steer_answers_what_it_answers_without(page_rig):
    rig = page_rig
    four(rig)
    started = time.monotonic()
    plain = page_act("/api/check", to=CODER)
    asked = page_act("/api/check", to=CODER, steer=True)
    took_s = time.monotonic() - started
    drop = lambda answer: {**answer, "recipients": [  # noqa: E731 -- one comparison
        {k: v for k, v in r.items() if k not in {"steers", "cold_at"}}
        for r in answer["recipients"]]}
    assert drop(plain) == drop(asked)
    # The cold-at is the floor of the verb's clock less the daemon's age, read a moment
    # later, plus the lifetime: two checks can floor it a second apart, and further only
    # by as long as they took between them.
    colds = [(r["cold_at"], s["cold_at"])
             for r, s in zip(plain["recipients"], asked["recipients"], strict=True)]
    assert colds and all(a is not None and b is not None for a, b in colds), colds
    assert all(abs(a - b) <= took_s + 1 for a, b in colds), (colds, took_s)


# =========================================================================== the words

#: Every place the sources, help and docs may still say `--interrupt`, `interrupt mail` or
#: `[interrupt]`: a path, a piece of its line, and why it stays.
KEPT = [
    ("docs/protocol.md", "[interrupt]",
     "the stored line zero and the payload, which keep their spelling"),
    ("src/moxi_comms/cli.py", 'parser.add_argument("--interrupt"',
     "the older spelling the parser still takes"),
    ("src/moxi_comms/cli.py", "`--steer`, and `--interrupt`, which means the same",
     "the docstring of the function that adds the older spelling"),
    ("src/moxi_comms/daemon.py", "line zero's `[interrupt]`",
     "the stored line zero the daemon reads"),
    ("src/moxi_comms/glossary.py", "shows the same mark as `[interrupt]`",
     "what a session an older comms runs shows"),
    ("src/moxi_comms/machine_line.py", "[interrupt]",
     "the stored line zero's grammar and its token"),
    ("src/moxi_comms/sending.py", "`[interrupt]`, the stored mark of a message sent to",
     "the stored mark line zero carries"),
    ("src/moxi_comms/sending.py", "[interrupt]` and the expiry are keywords",
     "the stored mark `_bodies` writes on line zero"),
    ("src/moxi_comms/sending.py", "its older spelling `--interrupt`",
     "the comment that says which attribute is the typed wish"),
    ("src/moxi_comms/sending.py", "`--interrupt`), `expires`, `standing`,",
     "the verb's field for the typed wish, by its flags"),
]
#: The places searched: the package's sources, help texts and docs. The CHANGELOG's
#: entries for released versions stay as they were written, and the tests hold the words
#: they test.
SEARCHED = ("src/**/*.py", "src/**/*.toml", "web/src/*.ts", "README.md", "docs/*.md")
OLD = re.compile(r"--interrupt|interrupt mail|\[interrupt\]", re.IGNORECASE)


def test_no_text_says_the_old_word_outside_the_kept_places():
    kept = KEPT
    found, used = [], set()
    for pattern in SEARCHED:
        for path in sorted(PACKAGE.glob(pattern)):
            if "__pycache__" in path.parts:
                continue
            rel = path.relative_to(PACKAGE).as_posix()
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if not OLD.search(line):
                    continue
                hits = [i for i, (where, piece, _) in enumerate(kept)
                        if where == rel and piece in line]
                if hits:
                    used.update(hits)
                else:
                    found.append(f"{rel}:{n}: {line.strip()}")
    assert found == []
    assert used == set(range(len(kept))), [kept[i] for i in set(range(len(kept))) - used]


def test_the_help_of_steered_by_names_steer():
    from moxi_comms.adapters import session

    parser = argparse.ArgumentParser()
    session.add_steering_flags(parser)
    text = parser.format_help()
    assert "--steer" in " ".join(text.split()) and "--interrupt" not in text
