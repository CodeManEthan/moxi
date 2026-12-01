"""One checked call path for rounds' connector tools."""

from __future__ import annotations

import asyncio

import pytest
from moxi_dev.testing import change_time_settings, move_wall_clock

from moxi_rounds import connector

check_answer = pytest.importorskip("moxi_connector.testing").check_answer


class Ctx:
    def __init__(self):
        self.fields = {}

    def log(self, **fields):
        self.fields.update(fields)


def check(tool, result) -> None:
    """Check one answer against its schema and structured-value render."""
    check_answer(result, output_schema=tool.output_schema,
                 render=connector.RENDERS.get(tool.name),
                 settings=change_time_settings,
                 clock=lambda: move_wall_clock((connector,)))


def call(provider, name, args=None):
    """Call one provider tool, check its answer, and return it with its log fields."""
    tool = next(tool for tool in provider.tools if tool.name == name)
    ctx = Ctx()
    result = asyncio.run(tool.call(dict(args or {}), ctx))
    check(tool, result)
    return result, ctx.fields


__all__ = ["call", "check"]
