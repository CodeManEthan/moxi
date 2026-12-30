"""Give the command tests a process ancestry independent of the pytest runner."""

import os
from dataclasses import replace
from types import SimpleNamespace

import pytest
from lookup_service import STAND_IN_KEY, Service

from moxi import cli as core_cli
from moxi import modules, terminal
from moxi_tracker import lookup, notify, providers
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


class StandInComms:
    """comms' teller as the tracker uses it: each tell is kept here, and sends nothing."""

    def __init__(self):
        self.tells = []
        self.retried = []
        self.records = {}

    def tell(self, module, name, key, to, text, **options):
        self.tells.append({"module": module, "name": name, "key": tuple(key), "to": to,
                           "text": text, **options})
        return self.records.setdefault(tuple(key), SimpleNamespace(
            key=tuple(key), state="sent", sends=(SimpleNamespace(state="sent", code=None,
                                                                 why=""),), why=""))

    def retry_told(self, module, **options):
        self.retried.append(module)
        return ()

    def told_records(self, module, *, key=None, prefix=None):
        found = self.records.get(tuple(key)) if key is not None else None
        return () if found is None else (found,)


@pytest.fixture
def comms(monkeypatch):
    """A stand-in comms that `moxi_tracker.notify` loads in place of the installed one."""
    stand_in = StandInComms()
    found = SimpleNamespace(state=modules.PRESENT, ok=True, api=stand_in, reason="")
    real_load = modules.load
    monkeypatch.setattr(notify.modules, "load", lambda name, **kwargs: (
        found if name == "comms" else real_load(name, **kwargs)))
    return stand_in


@pytest.fixture
def agent(monkeypatch, settle):
    """A switched-on agent named sample-agent, with notifications on."""
    settle("notify.enabled", "true")
    monkeypatch.setenv(TRACKER_ACCESS_ENV, "on")
    monkeypatch.setenv("MOXI_COMMS_NAME", "sample-agent")
