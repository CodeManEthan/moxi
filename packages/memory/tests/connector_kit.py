"""One call path for memory's connector tests, including the answer contract."""

from __future__ import annotations

import asyncio
import sys

import pytest

from moxi_dev.testing import change_time_settings, move_wall_clock
from moxi_memory import connector

check_answer = pytest.importorskip("moxi_connector.testing").check_answer


def _clock_instances(tool):
    """Clock-bearing tool workers bound on the provider instance."""
    owner = getattr(tool.call, "__self__", None)
    if owner is None:
        return ()
    return tuple(worker for name in ("searcher", "recaller")
                 if (worker := getattr(owner, name, None)) is not None
                 and hasattr(worker, "clock"))


def move_connector_clock(tool):
    """Move wall clocks in memory's loaded connector modules and tool workers."""
    prefix = connector.__name__
    modules = tuple(module for name, module in sorted(sys.modules.items())
                    if module is not None and (name == prefix or name.startswith(prefix + ".")))
    return move_wall_clock(modules, instances=_clock_instances(tool))


def check(tool, result) -> None:
    """Check `result` against `tool` and memory's declared render."""
    check_answer(result, output_schema=tool.output_schema,
                 render=connector.RENDERS.get(tool.name),
                 settings=change_time_settings,
                 clock=lambda: move_connector_clock(tool))


def call(provider, name, args, ctx):
    """Call one provider tool and check its answer before returning it."""
    tool = next(tool for tool in provider.tools if tool.name == name)
    result = asyncio.run(tool.call(dict(args), ctx))
    check(tool, result)
    return result


__all__ = ["call", "check"]
