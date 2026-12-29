"""Give the command tests a process ancestry independent of the pytest runner."""

import pytest

from moxi import terminal
from moxi_tracker.access import TRACKER_ACCESS_ENV


@pytest.fixture(autouse=True)
def command_ancestry(monkeypatch):
    for key in (TRACKER_ACCESS_ENV, terminal.STARTED_BY_ENV, "MOXI_LAUNCHER_REQUEST",
                "MOXI_LAUNCHER_QUEUE_RUN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(terminal, "walk_moxi", lambda: None)
    monkeypatch.setattr(terminal, "person", lambda **kwargs: False)
