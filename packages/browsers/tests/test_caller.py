"""browsers' caller: the agent session above a command, or an unplaced caller.

The fakes stand in for the module loader and turns' API. The tests that serve an endpoint
use the real turns when this run has it installed, and skip without it."""

from __future__ import annotations

import concurrent.futures
import contextlib
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import aio, ipc, modules, paths
from moxi.paths import UnfencedTest
from moxi_dev.testing import PROC_WAIT_S, short_root

from moxi_browsers import caller


class FakeSession:
    def __init__(self, session_id="s-1", harness="claude", *, unreadable=False):
        self._session_id = session_id
        self._harness = harness
        self.unreadable = unreadable
        self.closed = False

    @property
    def session_id(self):
        if self.unreadable:
            raise RuntimeError("the answer went away")
        return self._session_id

    @property
    def harness(self):
        return self._harness

    def close(self):
        self.closed = True


class FakeTurns:
    def __init__(self, answer=None, *, raises=None):
        self.answer = answer
        self.raises = raises
        self.asked = []

    def find(self, **lookup):
        self.asked.append(lookup)
        if self.raises is not None:
            raise self.raises
        return self.answer


@pytest.fixture
def loaded(monkeypatch):
    """Replaces the module loader: `loaded(api)` makes turns present with `api`, and
    `loaded(state=..., reason=...)` makes it absent or broken. Returns the interfaces
    asked for."""
    asked = []

    def install(api=None, *, state=modules.PRESENT, reason=""):
        def load(name, *, interface=None):
            asked.append((name, interface))
            return SimpleNamespace(ok=state == modules.PRESENT, state=state, reason=reason,
                                   api=api)

        monkeypatch.setattr(modules, "load", load)
        return asked
    return install


def test_a_session_found_is_its_id_and_harness_and_the_object_is_closed(loaded):
    session_obj = FakeSession("s-7", "codex")
    turns = FakeTurns(session_obj)
    asked = loaded(turns)
    assert caller.find() == caller.AgentSession(session="s-7", harness="codex")
    assert session_obj.closed
    assert turns.asked == [{"pid": os.getpid()}]
    assert asked == [("turns", caller.TURNS_INTERFACE)]


def test_no_turns_is_an_unplaced_caller(loaded):
    loaded(state=modules.ABSENT, reason="moxi-turns is not installed")
    found = caller.find()
    assert found == caller.Unplaced(caller.NO_TURNS, "turns is not installed")


def test_a_turns_too_old_is_an_unplaced_caller(loaded):
    reason = "moxi-turns 0.1.0 offers interfaces {1}; the caller speaks 2"
    loaded(state=modules.BROKEN, reason=reason)
    found = caller.find()
    assert found.reason == caller.TURNS_UNUSABLE and reason in found.detail


def test_a_turns_too_old_through_the_real_loader(monkeypatch):
    if not modules.load("turns").ok:
        pytest.skip("turns is not installed in this run")
    monkeypatch.setattr(caller, "TURNS_INTERFACE", 10_000)
    found = caller.find()
    assert found.reason == caller.TURNS_UNUSABLE
    assert "the caller speaks 10000" in found.detail


@pytest.mark.parametrize("error", [OSError("the runtime folder can't be read"),
                                   TimeoutError(), ValueError("hello.json is not JSON")])
def test_a_lookup_that_raises_is_an_unplaced_caller(loaded, error):
    loaded(FakeTurns(raises=error))
    found = caller.find()
    assert found.reason == caller.LOOKUP_FAILED
    assert type(error).__name__ in found.detail and str(error) in found.detail


def test_an_endpoint_of_an_old_protocol_is_a_failed_lookup(loaded):
    real = modules.load("turns", interface=caller.TURNS_INTERFACE)
    if not real.ok:
        pytest.skip("turns is not installed in this run")
    error = real.api.VersionError("this session's endpoint speaks turns protocol 1",
                               client=(2, 2), server=(1, 1))
    loaded(FakeTurns(raises=error))
    found = caller.find()
    assert found.reason == caller.LOOKUP_FAILED and "protocol 1" in found.detail


def test_no_endpoint_is_no_session(loaded):
    loaded(FakeTurns(None))
    assert caller.find() == caller.Unplaced(caller.NO_SESSION,
                                            "no session answers above this process")


@pytest.mark.parametrize(("session_id", "harness"), [("", "claude"), (None, "claude"),
                                                     ("s-1", "")])
def test_a_session_with_no_id_or_harness_is_a_failed_lookup(loaded, session_id, harness):
    session_obj = FakeSession(session_id, harness)
    loaded(FakeTurns(session_obj))
    assert caller.find().reason == caller.LOOKUP_FAILED
    assert session_obj.closed


def test_a_session_that_cant_be_read_is_a_failed_lookup_and_is_closed(loaded):
    session_obj = FakeSession(unreadable=True)
    loaded(FakeTurns(session_obj))
    found = caller.find()
    assert found.reason == caller.LOOKUP_FAILED and "went away" in found.detail
    assert session_obj.closed


def test_the_fence_error_is_raised_on_from_the_lookup(loaded):
    loaded(FakeTurns(raises=UnfencedTest("a write in a real place")))
    with pytest.raises(UnfencedTest):
        caller.find()


def test_the_fence_error_is_raised_on_from_the_session_and_it_is_closed(loaded):
    class Fenced(FakeSession):
        @property
        def harness(self):
            raise UnfencedTest("a write in a real place")

    session_obj = Fenced()
    loaded(FakeTurns(session_obj))
    with pytest.raises(UnfencedTest):
        caller.find()
    assert session_obj.closed


def test_every_reason_is_named():
    assert caller.UNPLACED_REASONS == (caller.NO_TURNS, caller.TURNS_UNUSABLE,
                                       caller.LOOKUP_FAILED, caller.NO_SESSION)


# -- with the real turns --------------------------------------------------------------------

#: The turns protocol version the test's endpoint speaks.
PROTOCOL = (2, 2)


def turns_runtime_dir() -> Path:
    """turns' runtime folder as this process's environment places it."""
    return paths.Layout("turns").runtime_dir()


class Endpoint:
    """A turns endpoint for the real `find`: a `moxi.ipc` server answering the hello and
    `session`, and its `hello.json` naming `harness_pid` under the version 2 folder of
    turns' runtime folder."""

    def __init__(self, name: str, harness_pid: int):
        self.address = ipc.address("turns", name)
        self.answer = {"harness": "fake", "pid": harness_pid, "endpoint_pid": os.getpid(),
                       "session_id": f"{name}-session", "earlier": [], "cwd": "/",
                       "nonce": name, "started": time.time(), "endpoint_version": "0",
                       "mod_version": None}
        self._ready = concurrent.futures.Future()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.result(PROC_WAIT_S)
        self.endpoint_dir = turns_runtime_dir() / "v2" / name
        self.endpoint_dir.mkdir(parents=True)
        (self.endpoint_dir / "hello.json").write_text(json.dumps(
            {"address": self.address, "pid": harness_pid, "started": time.time()}),
            encoding="utf-8")

    def _run(self):

        async def main():
            import asyncio

            async def handler(conn, method, params):
                if method == "session":
                    return self.answer
                raise ipc.RpcError(-32601, f"no {method}")

            self.server = await ipc.serve(self.address, handler,
                                          hello=ipc.Hello(PROTOCOL, ()))
            self.loop = asyncio.get_running_loop()
            self._ready.set_result(None)
            await self.server.serve_forever()

        aio.run(main)

    def stop(self):
        if self._thread.is_alive():
            with contextlib.suppress(RuntimeError):     # its loop has closed
                self.loop.call_soon_threadsafe(self.server.close)
            self._thread.join(PROC_WAIT_S)


@pytest.fixture
def real_turns():
    if sys.platform == "win32":
        pytest.skip("turns' endpoint server on Windows is not served here")
    if not modules.load("turns", interface=caller.TURNS_INTERFACE).ok:
        pytest.skip("turns is not installed in this run")


@pytest.fixture
def endpoints(real_turns):
    made = []

    def make(name="b", harness_pid=None):
        endpoint = Endpoint(name, os.getpid() if harness_pid is None else harness_pid)
        made.append(endpoint)
        return endpoint

    yield make
    for endpoint in made:
        endpoint.stop()


@pytest.fixture
def no_runtime_dir(monkeypatch):
    """A session environment with no `XDG_RUNTIME_DIR` and no Moxi variable that places
    turns' runtime folder, its state root in the test's short directory."""
    for name in ("XDG_RUNTIME_DIR", "MOXI_HOME", "MOXI_TURNS_HOME", "MOXI_TURNS_RUNTIME_DIR",
                 "MOXI_TURNS_STATE_HOME"):
        monkeypatch.delenv(name, raising=False)
    state_root = Path(short_root()) / "st"
    monkeypatch.setenv("XDG_STATE_HOME", str(state_root))
    return state_root


def test_a_session_with_no_xdg_runtime_dir_is_found_by_the_real_turns(no_runtime_dir,
                                                                     endpoints):
    assert turns_runtime_dir().is_relative_to(no_runtime_dir)
    endpoint = endpoints("n")
    assert endpoint.endpoint_dir.is_relative_to(no_runtime_dir)
    assert caller.find() == caller.AgentSession(session="n-session", harness="fake",
                                                pid=os.getpid())


def test_no_endpoint_is_no_session_with_the_real_turns(no_runtime_dir, real_turns):
    assert caller.find().reason == caller.NO_SESSION


DETACHED = textwrap.dedent("""\
    import json, os, signal, sys, time
    signal.alarm(60)
    first = os.getpid()
    if os.fork():
        os._exit(0)
    deadline = time.monotonic() + 30
    while os.getppid() == first and time.monotonic() < deadline:
        time.sleep(0.02)
    from moxi_browsers import caller
    found = caller.find()
    print(json.dumps({"detached": os.getppid() != first, "found": type(found).__name__,
                      "reason": getattr(found, "reason", "")}))
    sys.stdout.flush()
""")


def test_a_detached_process_whose_parents_no_longer_lead_to_a_session_is_unplaced(
        endpoints, tmp_path):
    endpoints("d")
    assert caller.find() == caller.AgentSession(session="d-session", harness="fake",
                                                pid=os.getpid())
    script = tmp_path / "detached.py"
    script.write_text(DETACHED, encoding="utf-8")
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True,
                          timeout=PROC_WAIT_S * 4, check=False)
    assert done.returncode == 0, done.stderr
    answer = json.loads(done.stdout.strip().splitlines()[-1])
    assert answer == {"detached": True, "found": "Unplaced", "reason": caller.NO_SESSION}


def test_the_comms_name_is_comms_answer_or_empty(loaded):
    asked = loaded(SimpleNamespace(caller_identity=lambda: "agent-x"))
    assert caller.comms_name() == "agent-x"
    assert asked == [("comms", caller.COMMS_INTERFACE)]
    loaded(state=modules.ABSENT, reason="not installed")
    assert caller.comms_api() is None and caller.comms_name() == ""
    loaded(SimpleNamespace())
    assert caller.comms_name() == ""

    def fails():
        raise RuntimeError("no claim")

    loaded(SimpleNamespace(caller_identity=fails))
    assert caller.comms_name() == ""
    loaded(SimpleNamespace(caller_identity=lambda: None))
    assert caller.comms_name() == ""


def test_a_comms_name_with_no_answer_in_time_is_empty(loaded, monkeypatch):
    stop = threading.Event()
    monkeypatch.setattr(caller, "COMMS_S", 0.2)
    loaded(SimpleNamespace(caller_identity=lambda: stop.wait(10) and "late"))
    began = time.monotonic()
    try:
        assert caller.comms_name() == ""
        assert time.monotonic() - began < 5.0
    finally:
        stop.set()
