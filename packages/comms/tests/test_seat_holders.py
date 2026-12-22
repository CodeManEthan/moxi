"""A bind names the launch its session belongs to.

Each adapter reads the launcher's request id from its own environment once, at its first
bind, and sends it as `launch` on every bind after: "" when no launch stamped the
session, and nothing at all when the launcher's API can't be loaded.
"""

from __future__ import annotations

import itertools
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from conftest import LIVE_S, clock_reads_warm, wait_until
from fake_turns import FakeSession, fake_find
from opencode_host_kit import hosted_adapter

from moxi import modules
from moxi_comms import client as client_mod
from moxi_comms import codex_threads, paths
from moxi_comms.adapters import respawn
from moxi_comms.adapters.acp import AcpAdapter, AcpAgent
from moxi_comms.adapters.codex import CodexAdapter
from moxi_comms.adapters.codex_roster import CodexAgent
from moxi_comms.adapters.pi_adapter import PiAdapter, PiAgent
from moxi_comms.claimhold import CLAIM_SOCKET_ENV, ClaimServer
from moxi_comms.client import DaemonClient, LauncherRequest
from moxi_comms.constants import NAME_ENV
from moxi_comms.membership import DEFAULT_PROC, TREE

#: The launcher's stamp, as a launch writes it into the session's environment.
REQUEST_ENV = "MOXI_LAUNCHER_REQUEST"
FAST = 0.05


@pytest.fixture(autouse=True)
def _warm(monkeypatch):
    clock_reads_warm(monkeypatch, "codex", "opencode", "pi", "muse")


@pytest.fixture
def binds(monkeypatch) -> list:
    """The params of every `bind` a client sends, in order."""
    seen: list = []
    real = DaemonClient.call

    def call(self, method, params=None, **kw):
        if method == "bind":
            seen.append(dict(params or {}))
        return real(self, method, params, **kw)

    monkeypatch.setattr(DaemonClient, "call", call)
    return seen


@pytest.fixture
def loads(monkeypatch) -> list:
    """Every `moxi.modules.load` of the launcher, by interface."""
    seen: list = []
    real = modules.load

    def load(name, *args, **kwargs):
        if name == "launcher":
            seen.append(kwargs.get("interface"))
        return real(name, *args, **kwargs)

    monkeypatch.setattr(modules, "load", load)
    return seen


def launcher_absent(monkeypatch) -> None:
    real = modules.load

    def load(name, *args, **kwargs):
        if name == "launcher":
            return SimpleNamespace(state=modules.ABSENT, api=None)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(modules, "load", load)


# ------------------------------------------------------------------ the adapters

def codex(rig, tmp_path):
    agent = CodexAgent(qualified="planner@proj-a", name="planner", scope="proj-a",
                       cwd=str(tmp_path), thread_file=codex_threads.path("planner@proj-a"),
                       directors=[])
    return CodexAdapter(agent, find=fake_find(FakeSession()), autoreconnect=False,
                        clock=rig.clock)


def opencode(rig, tmp_path):
    adapter, _session = hosted_adapter(rig, tmp_path, autoreconnect=False)
    return adapter


def pi(rig, tmp_path):
    session = FakeSession("pi-ses-1")
    session.harness = "pi"
    agent = PiAgent(qualified="worker@proj-a", name="worker", scope="proj-a",
                    cwd=str(tmp_path), session_id="pi-ses-1", env={})
    return PiAdapter(agent, find=fake_find(session), harness_pid=os.getpid(),
                     autoreconnect=False, clock=rig.clock)


def acp(rig, tmp_path):
    session = FakeSession("acp-ses-1", capabilities={
        "agents", "deliver", "environ", "exit", "interactions", "keep", "only-if-idle",
        "stop-handler"})
    session.harness = "muse"
    agent = AcpAgent(qualified="worker@proj-a", name="worker", scope="proj-a",
                     cwd=str(tmp_path), harness="muse", directors=[])
    return AcpAdapter(agent, find=fake_find(session), harness_pid=os.getpid(),
                      autoreconnect=False, clock=rig.clock)


HARNESSES = {"codex": codex, "opencode": opencode, "pi": pi, "acp": acp}


def start_harness(rig, tmp_path, kind):
    adapter = HARNESSES[kind](rig, tmp_path)
    adapter.start()
    assert wait_until(lambda: adapter.agent.qualified in rig.daemon.bindings,
                      timeout=LIVE_S), kind
    return adapter


def test_the_claude_adapter_sends_its_launch(rig, binds, monkeypatch):
    monkeypatch.setenv(REQUEST_ENV, "req-claude")
    rig.shim(name="planner", scope="proj-a")
    assert [b.get("launch") for b in binds] == ["req-claude"]


def test_a_session_no_launch_stamped_sends_an_empty_launch(rig, binds, monkeypatch):
    monkeypatch.delenv(REQUEST_ENV, raising=False)
    rig.shim(name="planner", scope="proj-a")
    assert binds[0]["launch"] == ""


@pytest.mark.parametrize("kind", sorted(HARNESSES))
def test_each_harness_adapter_sends_its_launch(rig, binds, monkeypatch, tmp_path, kind):
    monkeypatch.setenv(REQUEST_ENV, f"req-{kind}")
    adapter = start_harness(rig, tmp_path, kind)
    try:
        assert binds and {b.get("launch") for b in binds} == {f"req-{kind}"}
    finally:
        adapter.stop()


def test_a_module_process_holding_a_name_sends_its_launch(rig, binds, monkeypatch):
    monkeypatch.setenv(REQUEST_ENV, "req-server")
    srv = ClaimServer("relay", "proj-a", kind="claude-shim", arm=True,
                      backoff=itertools.repeat(FAST))
    srv.start()
    try:
        assert wait_until(lambda: "relay@proj-a" in rig.daemon.bindings, timeout=LIVE_S)
        assert binds[0]["launch"] == "req-server"
    finally:
        srv.stop()


def test_an_adapter_that_cant_load_the_launcher_sends_no_launch(rig, binds, monkeypatch,
                                                                tmp_path):
    monkeypatch.setenv(REQUEST_ENV, "req-x")
    launcher_absent(monkeypatch)
    rig.shim(name="reviewer", scope="proj-a")
    adapter = start_harness(rig, tmp_path, "codex")
    adapter.stop()
    assert len(binds) == 2 and all("launch" not in b for b in binds)


def test_a_reconnect_loads_nothing_and_sends_the_same_launch(rig, binds, loads,
                                                            monkeypatch):
    monkeypatch.setenv(REQUEST_ENV, "req-again")
    s = rig.shim(name="planner", scope="proj-a", start=False)
    assert s._connect_once()
    first = s._client
    monkeypatch.setenv(REQUEST_ENV, "req-changed")
    first.close()
    assert wait_until(lambda: "planner@proj-a" not in rig.daemon.bindings)
    assert s._connect_once() and s._client is not first
    assert [b["launch"] for b in binds] == ["req-again", "req-again"]
    assert loads == [10]


def test_the_stamp_is_read_from_the_mapping_given():
    assert LauncherRequest({REQUEST_ENV: " req-1 "}).value() == "req-1"
    assert LauncherRequest({}).value() == ""
    assert client_mod.launcher_request({"OTHER": "x"}) == ""


def test_a_bind_with_no_launch_says_nothing_of_one():
    sent = {}

    class Recording(DaemonClient):
        def call(self, method, params=None, **kw):
            sent.update(params)
            return {}

    Recording().bind(name="planner", launch=None)
    assert "launch" not in sent
    Recording().bind(name="planner", launch="")
    assert sent["launch"] == ""


# ------------------------------------------------------------------ a replaced adapter

@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: the session's wrapper replaces its adapter, and no "
                           "process's environment is read there")
def test_a_replaced_claude_adapter_reads_the_sessions_own_launch(tmp_path):
    """The new adapter starts with the environment of the session's own `claude`
    (`respawn.session_env`), so its stamp is the session's."""
    key = "a" * 32
    sock = str(paths.claim_socket(key))
    env = {"PATH": os.environ.get("PATH", ""), NAME_ENV: "planner",
           CLAIM_SOCKET_ENV: sock, REQUEST_ENV: "req-session"}
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; print('running', flush=True); time.sleep(30)"],
        env=env, stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline() == "running\n"
        record = {"kind": respawn.CLAUDE_KIND, "socket": sock,
                  "claim": {"qualified": "planner", "name": "planner"}, "state": "bound",
                  "roots": [{"pid": proc.pid, "start": DEFAULT_PROC.start_time(proc.pid),
                             "reach": TREE}]}
        got = respawn.session_env(record)
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()
    assert LauncherRequest(got).value() == "req-session"
