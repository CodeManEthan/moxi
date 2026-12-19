"""The shared check for connector tool answers and the listed refusal schema."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time

import jsonschema
import pytest
from kit import GRANT_OF, Fake, bearer, call, echo_tool, request, rpc

from moxi_connector.provider import Provider, Reading, Result, Section, Tool
from moxi_connector.testing import check_answer

SUCCESS_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {"type": "string"}}},
    "required": ["items"],
    "additionalProperties": False,
}
_setting_suffix = ""
_clock_suffix = ""


def render(value):
    return ", ".join(value["items"])


def check_success(result, *, render=render, settings=contextlib.nullcontext,
                  clock=contextlib.nullcontext):
    check_answer(result, output_schema=SUCCESS_SCHEMA, render=render,
                 settings=settings, clock=clock)


def test_a_success_validates_and_renders_under_both_contexts_from_json_copies():
    seen = []

    def recording(value):
        seen.append(value)
        return render(value)

    check_success(Result("one, two", {"items": ("one", "two")}), render=recording)
    assert seen == [{"items": ["one", "two"]}] * 3
    assert len({id(value) for value in seen}) == 3


@pytest.mark.parametrize("result, match", [
    (Result("wrong", {"items": ["one"]}), "render"),
    (Result("one", None), "no value"),
])
def test_a_schema_success_must_carry_the_value_its_render_repeats(result, match):
    with pytest.raises(AssertionError, match=match):
        check_success(result)


def test_a_schema_success_requires_a_render_and_a_valid_value():
    with pytest.raises(AssertionError, match="no render"):
        check_answer(Result("one", {"items": ["one"]}), output_schema=SUCCESS_SCHEMA,
                     render=None, settings=contextlib.nullcontext,
                     clock=contextlib.nullcontext)
    with pytest.raises(jsonschema.ValidationError, match="not of type 'array'"):
        check_success(Result("one", {"items": "one"}))


@pytest.mark.parametrize(("settings", "clock", "match"), [
    (None, contextlib.nullcontext, "settings context"),
    (contextlib.nullcontext, None, "clock context"),
])
def test_a_schema_success_requires_both_contexts(settings, clock, match):
    with pytest.raises(AssertionError, match=match):
        check_answer(Result("one", {"items": ["one"]}), output_schema=SUCCESS_SCHEMA,
                     render=render, settings=settings, clock=clock)


def test_a_render_that_reads_a_setting_fails():
    @contextlib.contextmanager
    def change_settings():
        global _setting_suffix
        _setting_suffix = " changed"
        try:
            yield
        finally:
            _setting_suffix = ""

    def reads_setting(value):
        return render(value) + _setting_suffix

    with pytest.raises(AssertionError, match="different settings"):
        check_success(Result("one", {"items": ["one"]}), render=reads_setting,
                      settings=change_settings)


def test_a_render_that_reads_the_wall_clock_fails():
    @contextlib.contextmanager
    def move_clock():
        global _clock_suffix
        _clock_suffix = " later"
        try:
            yield
        finally:
            _clock_suffix = ""

    def reads_clock(value):
        return render(value) + _clock_suffix

    with pytest.raises(AssertionError, match="moved wall clock"):
        check_success(Result("one", {"items": ["one"]}), render=reads_clock,
                      clock=move_clock)


def test_a_success_without_a_schema_carries_no_structured_value():
    check_answer(Result("whole answer"), output_schema=None, render=None)
    with pytest.raises(AssertionError, match="without an output schema"):
        check_answer(Result("whole answer", {"extra": True}), output_schema=None,
                     render=None)


@pytest.mark.parametrize(("code", "text"), [
    ("invalid-arguments", "The arguments don't fit the tool."),
    ("unknown-tool", "There is no tool named missing."),
    ("tool-error", "The tool failed."),
    ("no-context", "The call had no context."),
    ("hung-up", "The caller went away."),
    ("busy", "Another read is running."),
    ("timeout", "The read took too long."),
])
def test_every_kind_of_host_error_carries_its_code_and_sentence(code, text):
    check_answer(Result(text, is_error=True, refusal=code), output_schema=SUCCESS_SCHEMA,
                 render=render)


def test_an_error_without_a_code_uses_tool_error_and_overwrites_message():
    check_answer(Result("The real sentence.", {"refusal": "wrong", "message": "wrong"},
                        is_error=True), output_schema=SUCCESS_SCHEMA, render=render)


def test_an_error_with_a_schema_still_requires_a_render():
    with pytest.raises(AssertionError, match="no render"):
        check_answer(Result("No.", is_error=True), output_schema=SUCCESS_SCHEMA,
                     render=None)


def test_the_refusal_schema_allows_a_tools_other_error_fields():
    check_answer(Result.refused("name-held", "Someone holds it.", holder="planner"),
                 output_schema=SUCCESS_SCHEMA, render=render)


def test_result_refused_keeps_the_sentence_in_its_value_before_the_door():
    result = Result.refused("name-held", "Someone holds it.", holder="planner")
    assert result.structured == {
        "refusal": "name-held",
        "holder": "planner",
        "message": "Someone holds it.",
    }


def test_tools_list_wraps_a_success_schema_to_admit_refusals_and_the_reminder(front):
    async def main():
        f = await front()
        tools = (await request(f, "POST", "/mcp", rpc("tools/list"),
                               headers=bearer())).json()["result"]["tools"]
        await f.close()
        return tools

    [listed] = [t for t in asyncio.run(main()) if t["name"] == "echo"]
    assert listed["outputSchema"] == {
        "type": "object",
        "anyOf": [
            {
                "type": "object",
                "properties": {"said": {"type": "string"}},
            },
            {
                "type": "object",
                "properties": {
                    "refusal": {"type": "string"},
                    "message": {"type": "string"},
                },
                "required": ["refusal", "message"],
            },
            {
                "type": "object",
                "properties": {"facilitate": {"type": "string"}},
                "required": ["facilitate"],
            },
        ],
    }


def test_a_door_success_still_uses_the_providers_declared_success_shape(front):
    async def main():
        f = await front()
        got = (await request(f, "POST", "/mcp", call("echo", {"say": "hi"}),
                             headers=bearer())).json()["result"]
        await f.close()
        return got

    got = asyncio.run(main())
    assert got["structuredContent"] == {"said": "hi"}


def _reply_provider(fake, line, *tools, key="wake"):
    return Provider(
        tools=tools or (echo_tool(fake),),
        section=Section("work", "Work", lambda: Reading()),
        reply_key=key,
        reply_line=line,
    )


def test_a_declared_line_is_in_text_and_a_strict_structured_answer_and_its_schema(
        front, fake):
    import jsonschema

    line = "If this is your work chat, call startup again."

    async def strict(args, _ctx):
        return Result(f"echo {args.get('say', '')}", {"said": args.get("say", "")})

    schema = {"type": "object", "properties": {"said": {"type": "string"}},
              "required": ["said"], "additionalProperties": False}
    tool = Tool("echo", "Say it back.", {"type": "object"}, strict,
                output_schema=schema)

    async def main():
        f = await front(providers={
            "demo": _reply_provider(fake, lambda _identity: line, tool)})
        listed = (await request(f, "POST", "/mcp", rpc("tools/list"),
                                headers=bearer())).json()["result"]["tools"]
        got = (await request(f, "POST", "/mcp", call("echo", {"say": "hi"}),
                             headers=bearer())).json()["result"]
        await f.close()
        return {tool["name"]: tool for tool in listed}["echo"], got

    listed, got = asyncio.run(main())
    assert got["content"][0]["text"] == f"echo hi\n\n{line}"
    assert got["structuredContent"] == {"said": "hi", "wake": line}
    jsonschema.validate(got["structuredContent"], listed["outputSchema"])


def test_a_line_never_replaces_the_tools_own_field_or_adds_it_twice(front, fake):
    line = "the provider already put this line in"

    async def own(_args, _ctx):
        return Result(f"own\n{line}", {"wake": line})

    schema = {"type": "object", "properties": {"wake": {"type": "string"}},
              "required": ["wake"], "additionalProperties": False}
    tool = Tool("own", "Owns the key.", {"type": "object"}, own, output_schema=schema)

    async def main():
        f = await front(providers={
            "demo": _reply_provider(fake, lambda _identity: "a second line", tool)})
        got = (await request(f, "POST", "/mcp", call("own"),
                             headers=bearer())).json()["result"]
        await f.close()
        return got

    got = asyncio.run(main())
    assert got["content"][0]["text"].count(line) == 1
    assert "a second line" not in got["content"][0]["text"]
    assert got["structuredContent"] == {"wake": line}


def test_success_error_and_refusal_paths_each_carry_the_line(front, fake):
    line = "Call startup to restore this chat's wake-up."

    async def refuses(_args, _ctx):
        return Result.refused("not-now", "Not now.")

    async def raises(_args, _ctx):
        raise RuntimeError("boom")

    tools = (echo_tool(fake), Tool("refuses", "Refuses.", {}, refuses),
             Tool("raises", "Raises.", {}, raises))

    async def main():
        f = await front(providers={
            "demo": _reply_provider(fake, lambda _identity: line, *tools)})
        found = []
        for name in ("echo", "refuses", "raises", "missing"):
            got = (await request(f, "POST", "/mcp", call(name),
                                 headers=bearer())).json()["result"]
            found.append(got)
        await f.close()
        return found

    for got in asyncio.run(main()):
        assert got["content"][0]["text"].count(line) == 1
        assert got["structuredContent"]["wake"] == line


def test_the_reply_line_sits_beside_the_facilitate_reminder(front, fake):
    from moxi_connector.facilitate import REMINDER

    line = "Call startup to restore this chat's wake-up."

    async def main():
        f = await front(providers={"demo": _reply_provider(fake, lambda _identity: line)})
        await request(f, "POST", "/mcp", call("facilitate", {"on": True}),
                      headers=bearer())
        got = (await request(f, "POST", "/mcp", call("echo", {"say": "hi"}),
                             headers=bearer())).json()["result"]
        await f.close()
        return got

    got = asyncio.run(main())
    assert got["content"][0]["text"].count(line) == 1
    assert got["content"][0]["text"].count(REMINDER) == 1
    assert got["structuredContent"] == {"said": "hi", "wake": line,
                                         "facilitate": REMINDER}


def test_startup_gets_the_line_only_when_the_call_gave_no_session(front, fake):
    line = "Call startup to restore this chat's wake-up."

    async def main():
        f = await front(providers={"demo": _reply_provider(fake, lambda _identity: line)})
        without = (await request(f, "POST", "/mcp",
                                 call("startup", {"identifier": "work"}),
                                 headers=bearer())).json()["result"]
        with_session = (await request(
            f, "POST", "/mcp",
            call("startup", {"identifier": "work", "session": "session_" + "x" * 16}),
            headers=bearer())).json()["result"]
        await f.close()
        return without, with_session

    without, with_session = asyncio.run(main())
    assert line in without["content"][0]["text"]
    assert "structuredContent" not in without
    assert "structuredContent" not in with_session
    assert line not in with_session["content"][0]["text"]


def test_withheld_startup_and_a_key_grant_get_no_line(fake):
    import mcp.types as types

    from moxi_connector.app import CALL, Call, Host, Tools
    from moxi_connector.providers import Registry
    from moxi_connector.signin import Grant

    calls = []

    def line(_identity):
        calls.append("called")
        return "should stay out"

    async def one(registry, grant):
        await registry.start({})
        call_obj = Call("0123456789ab", "POST", "mcp", 0.0, grant=grant)
        token = CALL.set(call_obj)
        try:
            got = await Tools(Host(registry)).call_tool(
                None, types.CallToolRequestParams(name="echo", arguments={"say": "hi"}))
        finally:
            CALL.reset(token)
            await registry.stop()
        return got

    provider = _reply_provider(fake, line)
    withheld = Registry.of({"demo": provider}, withheld={"startup"})
    got = asyncio.run(one(withheld, GRANT_OF))
    assert "should stay out" not in got.content[0].text and calls == []
    key = Grant("0a1b2c3d", identity="call-chat", kind="key")
    got = asyncio.run(one(Registry.of({"demo": provider}), key))
    assert "should stay out" not in got.content[0].text and calls == []


def test_a_restarting_call_still_carries_the_line(fake):
    import mcp.types as types

    from moxi_connector.app import CALL, Call, Host, Tools
    from moxi_connector.providers import Registry

    line = "Call startup to restore this chat's wake-up."

    async def main():
        registry = Registry.of({"demo": _reply_provider(fake, lambda _identity: line)})
        await registry.start({})
        call_obj = Call("0123456789ab", "POST", "mcp", 0.0, grant=GRANT_OF,
                        restarting=True, arrived_during_drain=True)
        token = CALL.set(call_obj)
        try:
            got = await Tools(Host(registry)).call_tool(
                None, types.CallToolRequestParams(name="echo", arguments={}))
        finally:
            CALL.reset(token)
            await registry.stop()
        return got

    got = asyncio.run(main())
    assert got.is_error and got.structured_content["wake"] == line
    assert got.content[0].text.count(line) == 1


def test_reply_providers_run_together_and_one_hung_call_is_never_overlapped(caplog):
    from moxi_connector.providers import Registry

    gate = threading.Event()
    calls = []

    def hung(_identity):
        calls.append("called")
        gate.wait()
        return "late"

    async def main():
        providers = {
            "a": Provider(reply_key="a_line", reply_line=lambda _identity:
                          (time.sleep(0.1), "a")[1]),
            "b": Provider(reply_key="b_line", reply_line=lambda _identity:
                          (time.sleep(0.1), "b")[1]),
            "hung": Provider(reply_key="hung_line", reply_line=hung),
        }
        registry = Registry.of(providers)
        await registry.start({})
        started = time.perf_counter()
        first = await asyncio.gather(*(registry.reply_lines(None) for _ in range(20)))
        elapsed = time.perf_counter() - started
        again_started = time.perf_counter()
        second = await registry.reply_lines(None)
        again_elapsed = time.perf_counter() - again_started
        running = [thread for thread in threading.enumerate()
                   if thread.name == "moxi-connector-reply-hung"]
        gate.set()
        for _ in range(100):
            if not running or not running[0].is_alive():
                break
            await asyncio.sleep(0.01)
        await registry.stop()
        return first, elapsed, second, again_elapsed, running

    with caplog.at_level(logging.WARNING, logger="moxi.connector.providers"):
        first, elapsed, second, again_elapsed, running = asyncio.run(main())
    assert first == [{"a_line": "a", "b_line": "b"}] * 20
    assert elapsed < 0.35
    assert second == {"a_line": "a", "b_line": "b"}
    assert again_elapsed < 0.35 and calls == ["called"]
    assert len(running) == 1 and running[0].daemon
    assert sum("reply line of hung" in record.message for record in caplog.records) == 1


def _asked(registry, *identities):
    """`registry`'s reply lines for each of `identities`, asked at the same time."""

    async def main():
        await registry.start({})
        got = await asyncio.gather(*(registry.reply_lines(i) for i in identities))
        await registry.stop()
        return got

    return asyncio.run(main())


@pytest.mark.parametrize("takes_s", [0, 0.001, 0.02])
def test_every_answer_given_at_the_same_time_carries_the_line(takes_s):
    from moxi_connector.providers import Registry

    def line(_identity):
        time.sleep(takes_s)
        return "the line"

    registry = Registry.of({"demo": Provider(reply_key="wake", reply_line=line)})
    assert _asked(registry, *[None] * 20) == [{"wake": "the line"}] * 20


def test_answers_share_a_run_of_their_own_identity_only():
    from moxi_connector.providers import Registry

    calls = []
    all_asked = threading.Event()

    def line(identity):
        calls.append(identity)
        all_asked.wait()
        return None if identity else "the line"

    async def main():
        registry = Registry.of({"demo": Provider(reply_key="wake", reply_line=line)})
        await registry.start({})

        async def release():
            all_asked.set()

        # `gather` starts them in order, so every answer has asked before the release.
        *got, _ = await asyncio.gather(
            *(registry.reply_lines(i) for i in ("call-chat", None, "call-chat", None)),
            release())
        await registry.stop()
        return got

    assert asyncio.run(main()) == [{}, {"wake": "the line"}] * 2
    assert sorted(calls, key=str) == [None, "call-chat"]


def test_a_function_hung_for_one_identity_leaves_the_others_their_line_up_to_a_bound():
    from moxi_connector.providers import REPLY_LATE_MAX, Registry

    gate = threading.Event()
    calls = []

    def line(identity):
        calls.append(identity)
        if identity is not None:
            gate.wait()
        return "the line"

    async def main():
        registry = Registry.of({"demo": Provider(reply_key="wake", reply_line=line)})
        await registry.start({})
        try:
            hung = [await registry.reply_lines("chat-0", wait_s=0.05)]
            other = await registry.reply_lines(None)
            hung += [await registry.reply_lines(f"chat-{n}", wait_s=0.05)
                     for n in range(1, REPLY_LATE_MAX + 2)]
        finally:
            gate.set()
        await registry.stop()
        return hung, other

    hung, other = asyncio.run(main())
    assert other == {"wake": "the line"}
    assert hung == [{}] * (REPLY_LATE_MAX + 2)
    assert calls == ["chat-0", None, *(f"chat-{n}" for n in range(1, REPLY_LATE_MAX))]


def test_a_function_that_keeps_raising_is_logged_once(caplog):
    from moxi_connector.providers import Registry

    calls = []

    def raises(_identity):
        calls.append("called")
        raise RuntimeError("reply failed")

    async def main():
        registry = Registry.of({"demo": Provider(reply_key="wake", reply_line=raises)})
        await registry.start({})
        for _ in range(5):
            assert await registry.reply_lines(None) == {}
        await registry.stop()

    with caplog.at_level(logging.WARNING, logger="moxi.connector.providers"):
        asyncio.run(main())
    assert len(calls) == 5 and caplog.text.count("raised RuntimeError") == 1


@pytest.mark.parametrize("key", ["facilitate", "message", "refusal"])
def test_a_key_the_connector_writes_itself_is_refused_as_a_reply_key(key):
    from moxi_connector.providers import Registry

    registry = Registry.of({"demo": Provider(reply_key=key,
                                             reply_line=lambda _identity: "a line")})
    assert _asked(registry, None) == [{}]
    registry.entries[0].state = "started"
    assert registry.reply_keys() == ()
    [row] = [row for row in registry.status_rows() if row.name == "demo reply line"]
    assert row.level == "warn" and "reserved" in row.text


def test_the_longest_line_is_taken_and_one_character_more_is_not():
    from moxi_connector.provider import REPLY_LINE_MAX_CHARS, reply_line_problem

    assert reply_line_problem("x" * REPLY_LINE_MAX_CHARS) is None
    assert "over" in reply_line_problem("x" * (REPLY_LINE_MAX_CHARS + 1))


@pytest.mark.parametrize("value", [
    7, "two\nlines", "ends in a break\n", "a\rb", "a\x0bb", "a\x0cb", "a\x1cb", "a\x85b",
    "a\u2028b", "a\u2029b", "", "  ", "\u200b", "\u200b \ufeff", "\u3164", "\ufe0f"])
def test_junk_reply_lines_add_nothing_and_are_logged(value, caplog):
    from moxi_connector.providers import Registry

    async def main():
        registry = Registry.of({"demo": Provider(reply_key="wake",
                                                 reply_line=lambda _identity: value)})
        await registry.start({})
        got = await registry.reply_lines(None)
        await registry.stop()
        return got

    with caplog.at_level(logging.WARNING, logger="moxi.connector.providers"):
        assert asyncio.run(main()) == {}
    assert "added nothing" in caplog.text


def test_a_reply_function_that_raises_is_logged_and_the_tool_answer_still_returns(
        front, fake, caplog):
    def raises(_identity):
        raise RuntimeError("reply failed")

    async def main():
        f = await front(providers={"demo": _reply_provider(fake, raises)})
        got = (await request(f, "POST", "/mcp", call("echo", {"say": "hi"}),
                             headers=bearer())).json()["result"]
        await f.close()
        return got

    with caplog.at_level(logging.WARNING, logger="moxi.connector.providers"):
        got = asyncio.run(main())
    assert got["content"][0]["text"] == "echo hi"
    assert got["structuredContent"] == {"said": "hi"}
    assert "raised RuntimeError" in caplog.text


def test_a_withheld_provider_tool_refusal_still_carries_the_line(fake):
    import mcp.types as types

    from moxi_connector.app import CALL, Call, Host, Tools
    from moxi_connector.providers import Registry

    line = "Call startup to restore this chat's wake-up."

    async def main():
        registry = Registry.of(
            {"demo": _reply_provider(fake, lambda _identity: line)}, withheld={"echo"})
        await registry.start({})
        call_obj = Call("0123456789ab", "POST", "mcp", 0.0, grant=GRANT_OF)
        token = CALL.set(call_obj)
        try:
            got = await Tools(Host(registry)).call_tool(
                None, types.CallToolRequestParams(name="echo", arguments={}))
        finally:
            CALL.reset(token)
            await registry.stop()
        return got

    got = asyncio.run(main())
    assert got.is_error and got.structured_content["refusal"] == "unknown-tool"
    assert got.structured_content["wake"] == line
