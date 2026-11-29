"""Checks for the contract between a connector tool's text and structured value.

Provider tests call `check_answer` for every answer their tools produce. For a tool with
an output schema, its test also calls the check after changing settings and the wall
clock. This catches renders that read those sources instead of reading the value. The
check cannot move a monotonic clock, the environment, configuration files or other
files, so those remain review checks.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

import jsonschema

from .app import _listed_schema, to_mcp
from .provider import Result


def check_answer(
    result: Result,
    *,
    output_schema: Mapping[str, Any] | None,
    render: Callable[[Mapping[str, Any]], str] | None,
) -> None:
    """Check one provider answer as the connector sends it.

    A success with a schema must validate and render from a JSON copy of its structured
    value. A success without a schema has no structured value. Every error carries its
    code and sentence, and validates against the widened listed schema when there is one.
    """
    answer = to_mcp(result)
    [part] = answer.content
    text = part.text
    structured = answer.structured_content

    if result.is_error:
        assert structured is not None, "an error answer has no structured value"
        assert structured.get("refusal") == (result.refusal or "tool-error")
        assert structured.get("message") == text
        if output_schema is not None:
            jsonschema.validate(structured, _listed_schema(output_schema))
        return

    if output_schema is None:
        assert structured is None, "a success without an output schema has a value"
        return

    assert render is not None, "a tool with an output schema has no render"
    assert structured is not None, "a success with an output schema has no value"
    first = json.loads(json.dumps(structured))
    second = json.loads(json.dumps(structured))
    jsonschema.validate(first, dict(output_schema))
    assert render(first) == text, "the render does not repeat the answer text"
    assert render(second) == text, "the render changed for a second JSON copy"
