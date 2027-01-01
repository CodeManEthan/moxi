"""The mark of the tests that need a launcher which reads a harness's saved settings. comms
works without one, and then gives every agent its tools, so a comms installed beside an
older launcher skips them."""

from __future__ import annotations

import pytest

from moxi import modules
from moxi_comms.adapters.shell_send import LAUNCHER_INTERFACE

reads_saved_settings = pytest.mark.skipif(
    not modules.load("launcher", interface=LAUNCHER_INTERFACE).ok,
    reason=f"no launcher here offers interface {LAUNCHER_INTERFACE}")
