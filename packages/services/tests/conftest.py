"""Fixtures: services' store in the test's own Moxi home, rows to put in it, and a site of
fake distributions for module rows.

The test kit points each module's home into the test's tmp, so the store every call
reads and writes is the test's own.
"""

from __future__ import annotations

import importlib
import sqlite3
import sys
import textwrap
from pathlib import Path
from types import ModuleType

import pytest

from moxi_services import store


@pytest.fixture(autouse=True)
def agent(monkeypatch):
    """The core's agent test, faked: it names no harness unless a test sets
    `agent["harness"]`, so tests run the same inside an agent's session and outside. The
    session id Claude Code puts in its shells is taken away too, so no read finds the
    session that runs the tests."""
    import moxi.terminal

    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    named = {"harness": None}
    monkeypatch.setattr(moxi.terminal, "agent", lambda *a, **k: named["harness"])
    return named


@pytest.fixture(autouse=True)
def person(monkeypatch):
    """The core's person test, faked: it answers True unless a test sets
    `person["answer"]` (a bool, or an exception to raise), so tests act as the operator
    at their own terminal by default. `person["real"]` is the core's own test."""
    import moxi.terminal

    held = {"answer": True, "real": moxi.terminal.person}

    def fake_person(*args, **kwargs):
        answer = held["answer"]
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(moxi.terminal, "person", fake_person)
    return held


@pytest.fixture(autouse=True)
def launcher(monkeypatch):
    """The launcher's API as services' asking loads it: absent unless a test sets
    `launcher["api"]` (a stand-in), so no test asks a real launcher. `launcher["real"]`
    is services' own loader."""
    from moxi_services import asking

    held = {"api": None, "real": asking.launcher, "unattended": None}
    monkeypatch.setattr(asking, "launcher", lambda: held["api"])
    # The watch's own ask, at the launcher's later interface: absent unless a test sets
    # `launcher["unattended"]`.
    monkeypatch.setattr(asking, "unattended", lambda: held["unattended"])
    return held


@pytest.fixture(autouse=True)
def comms(monkeypatch):
    """comms' API as services' approvals load it: absent unless a test sets
    `comms["api"]` (a `FakeComms`, or any stand-in), so no test reads a real comms.
    `comms["real"]` is services' own loader."""
    from moxi_services import approvals, told

    held = {"api": None, "real": approvals.comms_api, "teller": None,
            "identity": None}
    monkeypatch.setattr(approvals, "comms_api", lambda interface=None: held["api"])
    # The teller the operator's messages go through, and the connector identity they go
    # to: absent unless a test sets them.
    monkeypatch.setattr(told, "_comms", lambda: held["teller"])
    monkeypatch.setattr(told, "_identity", lambda: held["identity"])
    return held


@pytest.fixture(autouse=True)
def page_offered(monkeypatch):
    """Whether the shell installed here offers the services page, as the texts read it:
    no, as with ui absent, unless a test sets `page_offered["on"]`. `page_offered["real"]`
    is services' own read."""
    from moxi_services import approvals

    held = {"on": False, "real": approvals.page_offered}
    monkeypatch.setattr(approvals, "page_offered", lambda: held["on"])
    return held


@pytest.fixture
def store_path() -> Path:
    """The test's own store file (not yet created)."""
    return Path(store.path())


@pytest.fixture
def too_new(store_path):
    """A store one schema version past this code's."""
    store.write(lambda conn: None)
    conn = sqlite3.connect(store_path)
    conn.execute(f"PRAGMA user_version = {store.VERSION + 1}")
    conn.commit()
    conn.close()
    return store_path


# --- fake distributions ------------------------------------------------------------------

class Site:
    """A directory on sys.path where a test installs fake Moxi modules.

    A package the site writes stands in for any real one of that name: the real
    package's entries in `sys.modules`, if another test imported it, are set aside when
    the site first writes the package, so an import finds the fake, and are put back
    when the fixture ends."""

    def __init__(self, root: Path):
        self.root = root
        self.packages: set[str] = set()
        self.shadowed: dict[str, ModuleType] = {}

    def write(self, relpath: str, text: str) -> Path:
        path = self.root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))
        top = relpath.split("/")[0]
        if not top.endswith(".dist-info") and top not in self.packages:
            self.packages.add(top)
            for mod in [m for m in sys.modules if m.split(".")[0] == top]:
                self.shadowed[mod] = sys.modules.pop(mod)
        importlib.invalidate_caches()
        return path

    def module(self, name: str, announcement: str) -> None:
        """A fake Moxi module `name` whose announcement is `announcement`."""
        package = f"moxi_{name}"
        self.write(f"{package}/__init__.py", "")
        self.write(f"{package}/module.py", announcement)
        info = f"moxi_{name}-0.1.0.dist-info"
        self.write(f"{info}/METADATA",
                   f"Metadata-Version: 2.1\nName: moxi-{name}\nVersion: 0.1.0\n")
        self.write(f"{info}/entry_points.txt",
                   f"[moxi.modules]\n{name} = {package}.module\n")


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A fresh site on sys.path for fake modules. While it is active, `importlib.metadata`
    finds only the site's distributions, `moxi` itself and `moxi-services`."""
    from importlib.metadata import Distribution

    import moxi.modules

    root = tmp_path / "site"
    root.mkdir()
    discover = Distribution.discover

    def filtered(cls, **kwargs):
        return (d for d in discover(**kwargs)
                if d.name in ("moxi", "moxi-services")
                or Path(d.locate_file("")) == root)

    monkeypatch.setattr(Distribution, "discover", classmethod(filtered))
    monkeypatch.syspath_prepend(str(root))
    moxi.modules.reset()
    s = Site(root)
    yield s
    for mod in list(sys.modules):
        if mod.split(".")[0] in s.packages:
            del sys.modules[mod]
    sys.modules.update(s.shadowed)
    moxi.modules.reset()


# --- the core's writer, faked -----------------------------------------------------------

@pytest.fixture
def fake(monkeypatch):
    """A fake `moxi.units` in place of the one services' acts and reads call, so no test
    reaches a supervisor. Its `probe` records, at each of its calls, whether the core
    lock is held by services' act."""
    from fake_units import FakeUnits

    from moxi_services import (acts, api, approvals, daemons, doctor, lifecycle, state,
                               verdict, watch)

    units = FakeUnits()
    depth = [0]
    real = acts._locked

    from contextlib import contextmanager

    @contextmanager
    def watched():
        with real():
            depth[0] += 1
            try:
                yield
            finally:
                depth[0] -= 1

    units.probe = lambda: depth[0] > 0
    monkeypatch.setattr(acts, "_locked", watched)
    monkeypatch.setattr(acts, "units", units)
    for module in (api, approvals, daemons, doctor, state, verdict, lifecycle, watch):
        monkeypatch.setattr(module, "units", units)
    return units
