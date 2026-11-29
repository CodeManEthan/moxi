"""One call path for sessions' connector tests, including the answer contract."""

from __future__ import annotations

import asyncio

import pytest

from moxi_sessions import connector

check_answer = pytest.importorskip("moxi_connector.testing").check_answer


class Ctx:
    def __init__(self):
        self.fields = {}

    def log(self, **fields):
        self.fields.update(fields)


def check(tool, result) -> None:
    """Check `result` against `tool` and sessions' declared render."""
    check_answer(result, output_schema=tool.output_schema,
                 render=connector.RENDERS.get(tool.name))


def call(provider, name, args=None):
    """Call one provider tool and check the answer before returning it and its log."""
    tool = next(tool for tool in provider.tools if tool.name == name)
    ctx = Ctx()
    result = asyncio.run(tool.call(dict(args or {}), ctx))
    check(tool, result)
    return result, ctx.fields


__all__ = ["Ctx", "call", "check"]
