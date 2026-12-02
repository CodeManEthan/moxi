"""One call path for sessions' connector tests, including the answer contract."""

from __future__ import annotations

import asyncio
import sys

import pytest

from moxi_dev.testing import change_time_settings, move_wall_clock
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
                 render=connector.RENDERS.get(tool.name),
                 settings=change_time_settings, clock=move_connector_clock)


def move_connector_clock():
    """Move the wall clock in every loaded module of sessions' connector."""
    prefix = connector.__name__
    modules = tuple(module for name, module in sorted(sys.modules.items())
                    if module is not None and (name == prefix or name.startswith(prefix + ".")))
    return move_wall_clock(modules)


def call(provider, name, args=None):
    """Call one provider tool and check the answer before returning it and its log."""
    tool = next(tool for tool in provider.tools if tool.name == name)
    ctx = Ctx()
    result = asyncio.run(tool.call(dict(args or {}), ctx))
    check(tool, result)
    return result, ctx.fields


__all__ = ["Ctx", "call", "check"]
