"""The shared check for connector tool answers and the listed refusal schema."""

from __future__ import annotations

import asyncio
import contextlib

import jsonschema
import pytest
from kit import bearer, call, request, rpc

from moxi_connector.provider import Result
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
