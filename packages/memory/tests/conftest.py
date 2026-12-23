"""Fixtures memory's tests ask for by name; none is on unless a test or fixture asks."""

import os

import pytest
from moxi_dev.testing import short_dir


@pytest.fixture
def short_home():
    """On Windows, memory's home in a short folder: a snapshot's clone under the test's
    profile passes 260 characters, which Windows refuses while long paths are off. The
    variable is set by a monkeypatch of its own, so a test's `monkeypatch.undo()` keeps
    it."""
    if os.name != "nt":
        yield
        return
    with short_dir() as home, pytest.MonkeyPatch.context() as patch:
        patch.setenv("MOXI_MEMORY_HOME", os.path.realpath(home))
        yield
