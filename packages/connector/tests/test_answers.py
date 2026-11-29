"""The shared check for connector tool answers and the listed refusal schema."""

from __future__ import annotations

import asyncio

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


def render(value):
    return ", ".join(value["items"])


def test_a_success_validates_and_renders_twice_from_json_copies():
    seen = []

    def recording(value):
        seen.append(value)
        return render(value)

    check_answer(Result("one, two", {"items": ("one", "two")}),
                 output_schema=SUCCESS_SCHEMA, render=recording)
    assert seen == [{"items": ["one", "two"]}, {"items": ["one", "two"]}]
    assert seen[0] is not seen[1]


@pytest.mark.parametrize("result, match", [
    (Result("wrong", {"items": ["one"]}), "render"),
    (Result("one", None), "no value"),
])
def test_a_schema_success_must_carry_the_value_its_render_repeats(result, match):
    with pytest.raises(AssertionError, match=match):
        check_answer(result, output_schema=SUCCESS_SCHEMA, render=render)


def test_a_schema_success_requires_a_render_and_a_valid_value():
    with pytest.raises(AssertionError, match="no render"):
        check_answer(Result("one", {"items": ["one"]}), output_schema=SUCCESS_SCHEMA,
                     render=None)
    with pytest.raises(jsonschema.ValidationError, match="not of type 'array'"):
        check_answer(Result("one", {"items": "one"}), output_schema=SUCCESS_SCHEMA,
                     render=render)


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


def test_tools_list_wraps_a_success_schema_to_admit_refusals(front):
    async def main():
        f = await front()
        tools = (await request(f, "POST", "/mcp", rpc("tools/list"),
                               headers=bearer())).json()["result"]["tools"]
        await f.close()
        return tools

    [listed] = asyncio.run(main())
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
