"""Interface 4: a launch request's stamps, set after the scrub and kept in its values."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

import launcher_fake_turns as fake_turns
from launcher_fake_harness import Harness
from moxi_launcher import api, catalog, module, store, targets
from moxi_launcher.api import LaunchRequest

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
FORK_ENV = "MOXI_MEMORY_EXAMPLE"


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def memory_lists(monkeypatch):
    """A present memory module whose `SESSION_ENV` lists `FORK_ENV`."""
    real_installed, real_load = modules.installed, modules.load
    fake = SimpleNamespace(ok=True, state=modules.PRESENT,
                           session_env={FORK_ENV: "an example stamp"})
    monkeypatch.setattr(modules, "installed", lambda: [
        *(e for e in real_installed() if e.name != "memory"),
        SimpleNamespace(name="memory")])
    monkeypatch.setattr(modules, "load", lambda name, **kw: (
        fake if name == "memory" else real_load(name, **kw)))


@pytest.fixture
def spawned(monkeypatch):
    """The headless target's spawn, faked: each start is recorded and given the pid of a
    process that has already ended, so the session is not live after it."""
    seen = []

    def spawn(argv, **kw):
        done = subprocess.Popen([sys.executable, "-c", "pass"])
        done.wait()
        seen.append({"argv": list(argv), **kw})
        return done.pid

    monkeypatch.setattr(targets, "_spawn", spawn)
    return seen


def request(work: Path, *, rid: str = "r1", stamps=None, **typed) -> LaunchRequest:
    typed = {"target": "headless", "brief": "first brief", **typed}
    return LaunchRequest(typed=typed, cwd=str(work), request_id=rid, session_id=SID,
                         actor="memory", stamps=stamps or {})


def row(rid: str) -> store.LaunchRow | None:
    conn = store.connect(create=False)
    try:
        return store.get(conn, rid)
    finally:
        conn.close()


def test_the_launcher_offers_interface_4_without_the_headless_resume():
    assert 4 in module.INTERFACES
    for name in ("continue_headless", "run_log", "end_headless"):
        assert not hasattr(api, name)


# -- stamps ---------------------------------------------------------------------------------

def test_a_launchs_stamps_land_after_the_scrub_and_are_kept(work, harness, spawned,
                                                            memory_lists, monkeypatch):
    monkeypatch.setenv(FORK_ENV, "the asker's")
    req = request(work, stamps={FORK_ENV: "recall-1"})
    assert api.preview(req).env[FORK_ENV] == "recall-1"
    api.launch(req)
    assert spawned[-1]["env"][FORK_ENV] == "recall-1"
    got = row("r1")
    assert got.env[FORK_ENV] == "recall-1"
    assert got.values[api.STAMPS] == {FORK_ENV: "recall-1"}


def test_a_launch_without_stamps_records_none(work, harness, spawned):
    api.launch(request(work))
    assert api.STAMPS not in row("r1").values


@pytest.mark.parametrize("name, said", [
    ("MOXI_LAUNCHER_REQUEST", "the launch stamps itself"),
    ("MOXI_TURNS_COMMANDS", "the launch stamps itself"),
    ("OTHER_NAME", "no module's variable"),
    ("MOXI_MEMORY_SOMETHING_ELSE", "not in memory's SESSION_ENV"),
    ("MOXI_COMMS_OPERATOR", "the operator's own stamp"),
])
def test_a_stamp_outside_its_owners_prefix_is_refused_with_nothing_written(
        work, harness, spawned, memory_lists, name, said):
    req = request(work, stamps={name: "1"})
    with pytest.raises(catalog.BadValue, match=said):
        api.launch(req)
    with pytest.raises(catalog.BadValue, match=said):
        api.preview(req)
    [refused] = api.check(req)
    assert refused.row == "stamps"
    assert not spawned and (not store.path().exists() or row("r1") is None)
