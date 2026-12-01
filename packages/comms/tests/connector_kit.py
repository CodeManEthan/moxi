"""One answer check for comms' connector tool tests."""

from __future__ import annotations

import sys

import pytest

from moxi_dev.testing import change_time_settings, move_wall_clock
from moxi_comms import connector
from moxi_comms.connector import tools as tools_mod

check_answer = pytest.importorskip("moxi_connector.testing").check_answer


def move_connector_clock(worker):
    """Move connector module clocks and the tool worker's construction-bound clock."""
    prefix = connector.__name__
    modules = tuple(module for name, module in sorted(sys.modules.items())
                    if module is not None and (name == prefix or name.startswith(prefix + ".")))
    return move_wall_clock(modules, instances=(worker,))


def check(worker, name, result) -> None:
    """Check one answer against comms' schema and declared render."""
    check_answer(result, output_schema=tools_mod.OUTPUTS[name],
                 render=connector.RENDERS.get(name), settings=change_time_settings,
                 clock=lambda: move_connector_clock(worker))


__all__ = ["check"]
