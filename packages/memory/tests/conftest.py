"""Fixtures memory's tests ask for by name, and one that is on for every test:
`memory_is_set_up`."""

import os
import time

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


@pytest.fixture(autouse=True)
def memory_is_set_up(monkeypatch):
    """An ingest run in the test's process finds memory set up already: a store with no
    moment gets one just before `old_sessions.settle` looks. A test of the settling
    itself overrides this fixture by its name; one that starts a real child settles
    first."""
    from moxi_memory import old_sessions, state

    real = old_sessions.settle

    def settle(env=None, **kw):
        sc = state.connect(env)
        try:
            state.write_moment(sc, time.time())
        finally:
            sc.close()
        return real(env, **kw)

    monkeypatch.setattr(old_sessions, "settle", settle)
