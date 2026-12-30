"""Give the command tests a process ancestry independent of the pytest runner."""

import os
from dataclasses import replace

import pytest
from lookup_service import STAND_IN_KEY, Service

from moxi import cli as core_cli
from moxi import terminal
from moxi_tracker import lookup, providers
from moxi_tracker.access import TRACKER_ACCESS_ENV


@pytest.fixture(autouse=True)
def command_ancestry(monkeypatch):
    for key in (TRACKER_ACCESS_ENV, terminal.STARTED_BY_ENV, "MOXI_LAUNCHER_REQUEST",
                "MOXI_LAUNCHER_QUEUE_RUN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(terminal, "walk_moxi", lambda: None)
    monkeypatch.setattr(terminal, "person", lambda **kwargs: False)
    run = terminal.Run.here({})
    monkeypatch.setattr(terminal.Run, "here", lambda facts=None: replace(
        run, started_by=os.getenv(terminal.STARTED_BY_ENV),
    ))


@pytest.fixture
def settle(monkeypatch, capsys):
    """Write a Tracker setting as the person does, and drop what the command printed."""
    def write(key, value):
        with monkeypatch.context() as patch:
            patch.setattr(terminal, "person", lambda **kwargs: True)
            assert core_cli.main(["config", "set", "tracker", key, str(value)]) == 0
        capsys.readouterr()
    return write


@pytest.fixture
def service(monkeypatch):
    """A stand-in map service that the geoapify provider speaks to in place of its own."""
    stand_in = Service()
    monkeypatch.setattr(providers, "GEOAPIFY_URL", stand_in.url)
    yield stand_in
    stand_in.close()


@pytest.fixture
def looking(service, settle, monkeypatch, capsys):
    """The lookup switched on with a key for the stand-in, and the clock held at 1200."""
    settle("lookup.enabled", "true")
    capsys.readouterr()
    lookup.keep_key(providers.GEOAPIFY, service.url, STAND_IN_KEY, now=900)
    monkeypatch.setattr(lookup.time, "time", lambda: 1200)
    waits = []
    monkeypatch.setattr(lookup.time, "sleep", waits.append)
    service.waits = waits
    return service
