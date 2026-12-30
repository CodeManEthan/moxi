"""browsers' turns listeners: `gone` ends the ending session's open, `stop` releases one
whose browser has ended and never closes a healthy one."""

from __future__ import annotations

import ast
import importlib
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import proc

from moxi_browsers import audit, launch, listeners, lock
from moxi_browsers.records import OpenRecord, Owner, stamp

SLEEPS = "import time\ntime.sleep(60)\n"


@pytest.fixture
def browsers(account_places, monkeypatch):
    """Starts sleeping stand-ins for browsers and ends them after the test; the
    listeners find the made-up account."""
    monkeypatch.setattr(launch, "_event_places", lambda: account_places)
    procs = []

    def start():
        child = subprocess.Popen([sys.executable, "-c", SLEEPS])
        procs.append(child)
        deadline = time.monotonic() + 10
        while proc.identity(child.pid) is None and time.monotonic() < deadline:
            time.sleep(0.05)
        return child, proc.identity(child.pid)
    yield start
    for child in procs:
        child.kill()
        child.wait()


def put(found, name, session, browser):
    now = stamp(time.time())
    owner = Owner("agent", session=session, harness="claude",
                  session_proc=proc.identity(os.getpid()))
    with lock.profile_mutex(found, name):
        lock.publish(found, OpenRecord(profile=name, generation=f"g{name}", phase="live",
                                       command=proc.ProcId(os.getpid(), 1.0), owner=owner,
                                       opened_at=now, browser=browser,
                                       endpoint="http://127.0.0.1:1", live_at=now))


def event(name, session):
    return SimpleNamespace(event=name, harness="claude", session_id=session, env={},
                           reason="")


def test_gone_ends_the_ending_sessions_open_only(account_places, browsers):
    mine, mine_proc = browsers()
    other, other_proc = browsers()
    put(account_places, "a", "s-1", mine_proc)
    put(account_places, "b", "s-2", other_proc)
    assert launch.on_gone(event("gone", "s-1")) is None
    assert mine.wait(timeout=10) is not None
    assert lock.read_open(account_places, "a") is None
    assert lock.read_open(account_places, "b") is not None and other.poll() is None
    line = [one for one in audit.read_history(account_places).lines if one.act == "close"]
    assert (line[-1].profile, line[-1].session, line[-1].detail["why"]) == (
        "a", "s-1", "the session ended")


def test_stop_releases_an_ended_browser_and_keeps_a_healthy_one(account_places, browsers):
    healthy, healthy_proc = browsers()
    ended, ended_proc = browsers()
    put(account_places, "a", "s-1", healthy_proc)
    put(account_places, "b", "s-1", ended_proc)
    ended.kill()
    ended.wait()
    abandoned = account_places.state_dir / "displays" / "gone1"
    abandoned.mkdir(parents=True)
    os.utime(abandoned, (time.time() - 60, time.time() - 60))
    assert launch.on_stop(event("stop", "s-1")) is None
    assert lock.read_open(account_places, "a") is not None and healthy.poll() is None
    assert lock.read_open(account_places, "b") is None
    assert not abandoned.exists()


def test_events_without_a_session_or_an_account_do_nothing(account_places, browsers,
                                                           monkeypatch):
    child, child_proc = browsers()
    put(account_places, "a", "s-1", child_proc)
    launch.on_gone(event("gone", ""))
    monkeypatch.setattr(launch, "_event_places", lambda: None)
    launch.on_gone(event("gone", "s-1"))
    assert lock.read_open(account_places, "a") is not None and child.poll() is None


def test_a_busy_mutex_leaves_the_open_for_recovery(account_places, browsers, monkeypatch):
    child, child_proc = browsers()
    put(account_places, "a", "s-1", child_proc)

    def busy(*a, **k):
        raise lock.Busy("the mutex", "pid 1")
    monkeypatch.setattr(lock, "profile_mutex", busy)
    launch.on_gone(event("gone", "s-1"))
    assert lock.read_open(account_places, "a") is not None and child.poll() is None


def test_the_listeners_module_is_standard_library_and_names_real_functions():
    tree = ast.parse(Path(listeners.__file__).read_text(encoding="utf-8"))
    assert not [node for node in ast.walk(tree)
                if isinstance(node, (ast.Import, ast.ImportFrom))]
    assert listeners.LISTENERS == ((("gone",), "moxi_browsers.launch:on_gone"),
                                   (("stop",), "moxi_browsers.launch:on_stop"))
    for _, target in listeners.LISTENERS:
        module, _, name = target.partition(":")
        assert callable(getattr(importlib.import_module(module), name))


def test_the_package_registers_its_listeners_with_turns():
    from importlib import metadata

    found = [one for one in metadata.entry_points(group="moxi.turns.listeners")
             if one.name == "browsers"]
    assert [one.value for one in found] == ["moxi_browsers.listeners"]
