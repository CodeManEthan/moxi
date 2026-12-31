"""The library's side of the wire: what a call reads when the answer never comes, the
look-up of an unanswered hand-in by its ref, the shared connections, and finding across
versions. A scripted `moxi.ipc` server stands in for an endpoint where a test needs one
to misbehave; the fake harness's endpoint serves the rest."""

from __future__ import annotations

import concurrent.futures
import contextlib
import inspect
import json
import os
import socket
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

from moxi import ipc
from moxi_dev.testing import PROC_WAIT_S

import moxi_turns as turns
from conftest import bare
from moxi_turns import client, protocol, rpc
from moxi_turns.results import Lost, Refused, Started

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe server comes later")

SESSION = {"harness": "fake", "pid": os.getpid(), "endpoint_pid": os.getpid(),
           "session_id": "s-1", "earlier": [], "cwd": "/", "nonce": "n",
           "started": 0.0, "endpoint_version": "0", "mod_version": None}


class Scripted:
    """A `moxi.ipc` server speaking turns' hello. `script[method]` is called with
    `(conn, params)` and returns the answer; it may close `conn` first so the answer is
    dropped, or block to hold it. Methods it does not name answer from `answers`."""

    def __init__(self, name: str, script=None, *, refuse_session=False):
        self.address = ipc.address("turns", name)
        self.script = dict(script or {})
        self.refuse_session = refuse_session
        #: Set to an unset `threading.Event` to hold every `session` answer until it is set.
        self.session_gate: threading.Event | None = None
        self.calls: list[tuple[str, object]] = []
        self.connections = 0
        self._ready = concurrent.futures.Future()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.result(5)

    def _run(self):
        from moxi import aio

        async def main():
            import asyncio

            async def handler(conn, method, params):
                self.calls.append((method, params))
                if method == "session":
                    self.connections += 1
                    gate = self.session_gate
                    if gate is not None:
                        await asyncio.to_thread(gate.wait, 10)
                    if self.refuse_session:
                        conn.close()
                    return SESSION
                fn = self.script.get(method)
                if fn is None:
                    raise ipc.RpcError(-32601, f"no {method}")
                return await asyncio.to_thread(fn, conn, params)

            self.server = await ipc.serve(self.address, handler,
                                          hello=ipc.Hello((2, 2), ("deliver", "steer")))
            self.loop = asyncio.get_running_loop()
            self._ready.set_result(None)
            await self.server.serve_forever()

        aio.run(main)

    def stop(self):
        if self._thread.is_alive():
            with contextlib.suppress(RuntimeError):     # its loop has closed
                self.loop.call_soon_threadsafe(self.server.close)
            self._thread.join(5)

    def hold_loop(self, release: threading.Event):
        """Stall the server's loop until `release` is set: its socket still accepts, and
        nothing it serves answers, `rpc.hello` included."""
        self.loop.call_soon_threadsafe(release.wait, 10)

    def methods(self):
        return [m for m, _ in self.calls if m != "session"]


@pytest.fixture
def scripted(turns_env):
    made = []

    def make(script=None, **kw):
        server = Scripted(f"scripted-{len(made)}", script, **kw)
        made.append(server)
        return server, client.Session(server.address, dict(SESSION))

    yield make
    for server in made:
        server.stop()


def _dropped(answer):
    """A script step that closes the connection and drops `answer`."""
    def step(conn, params):
        conn.close()
        return answer
    return step


def _settled(value):
    return lambda conn, params: {"delivery": "d-1", "result": value}


# -- a dead endpoint, call by call ------------------------------------------------------

def test_nothing_serving_reads_refused_on_hand_ins_and_raises_on_reads(turns_env):
    s = client.Session(ipc.address("turns", "nobody"), dict(SESSION))
    assert s.deliver("x").wait_started(1) == Refused("gone")
    assert s.deliver("x", ref="r").wait_ended(1) == Refused("gone")
    assert s.steer("x").wait_started(1) == Refused("gone")
    assert s.command("clear") == Refused("gone")
    for read in (s.facts, s.agents, s.refresh, s.watch):
        with pytest.raises(turns.TurnsError) as caught:
            read()
        assert caught.value.why == "unreachable"


def test_a_server_that_closes_during_the_hello_reads_as_never_written(scripted):
    server, s = scripted(refuse_session=True)
    assert s.deliver("x").wait_started(1) == Refused("gone")
    assert s.command("clear") == Refused("gone")
    with pytest.raises(turns.TurnsError):
        s.facts()
    # A wait names a delivery an earlier call recorded: an endpoint that still listens
    # says nothing about it.
    with pytest.raises(TimeoutError):
        client.Delivery(s, "d-1", "r").wait_started(1)
    assert server.methods() == []


@pytest.mark.parametrize("held", ["hello", "session"])
def test_a_wait_whose_connect_stalls_raises_timeout_never_lost(scripted, monkeypatch, held):
    monkeypatch.setattr(client, "CONNECT_S", 0.3)
    monkeypatch.setattr(client, "READ_S", 0.3)
    started = {"kind": "started", "turn_id": "t1", "delivery": "d-1", "ref": "r"}
    server, s = scripted({"wait": lambda conn, params: {"result": started}})
    d = client.Delivery(s, "d-1", "r")               # an earlier deliver recorded it
    release = threading.Event()
    try:
        if held == "hello":
            server.hold_loop(release)
        else:
            server.session_gate = release
        with pytest.raises(TimeoutError):
            d.wait_started(1)
        with pytest.raises(TimeoutError):
            d.wait_ended(None)
    finally:
        release.set()
    assert server.methods() == []
    # The hold clears: the same wait reads the delivery's value.
    assert d.wait_started(2) == Started("t1", "d-1", "r")
    server.stop()
    # Nothing listens any more: that, and only that, reads lost.
    assert d.wait_started(1) == Lost("unanswered", delivery="d-1", ref="r")


def test_a_wait_that_stalls_while_the_endpoint_ends_reads_lost_within_its_time(scripted):
    # An ending endpoint can accept a connect and fail its hello before it stops
    # listening. The wait asks again inside the time it was given, and the endpoint's
    # going is what it then reads.
    server, s = scripted()
    d = client.Delivery(s, "d-1", "r")
    server.refuse_session = True
    stopper = threading.Timer(0.3, server.stop)
    stopper.start()
    try:
        assert d.wait_started(5) == Lost("unanswered", delivery="d-1", ref="r")
    finally:
        stopper.cancel()
    assert server.methods() == []


def test_a_look_up_by_ref_with_no_deadline_raises_timeout_when_it_cannot_connect(scripted):
    server, s = scripted({"deliver": _dropped({"delivery": "d-1", "ref": "r"})})
    d = s.deliver("x", ref="r")
    assert d.id is None
    server.refuse_session = True                     # it listens, and fails each hello
    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(d.wait_started, None)
        try:
            concurrent.futures.wait([waiting], 5)
            assert waiting.done(), "the wait asks again forever"
            assert isinstance(waiting.exception(), TimeoutError)
        finally:
            server.refuse_session = False
    assert server.methods() == ["deliver"]


def test_the_gone_error_reads_refused_and_lost(scripted):
    def gone(conn, params):
        raise ipc.RpcError(1001, "the endpoint is ending: bye")

    server, s = scripted({"deliver": gone, "steer": gone, "command": gone, "wait": gone,
                          "facts": gone})
    assert s.deliver("x").wait_started(1) == Refused("gone")
    assert s.steer("x").wait_started(1) == Refused("gone")
    assert s.command("clear") == Refused("gone")
    with pytest.raises(turns.TurnsError) as caught:
        s.facts()
    assert caught.value.code == 1001 and caught.value.why == "gone"
    d = client.Delivery(s, "d-1")
    assert isinstance(d.wait_started(1), Lost)


def test_a_read_says_why_it_failed(scripted, monkeypatch):
    monkeypatch.setattr(client, "LIVE_READ_S", 0.2)

    def refused(conn, params):
        raise ipc.RpcError(-32000, "no")

    server, s = scripted({"agents": refused})
    with pytest.raises(turns.TurnsError) as caught:
        s.agents()
    assert caught.value.why == "refused"
    server.script["facts"] = lambda conn, params: {"kind": "agents", "entries": [],
                                                   "complete": True, "at": 1.0}
    with pytest.raises(turns.TurnsError) as caught:
        s.facts()
    assert caught.value.why == "unreadable"
    server.script["facts"] = lambda conn, params: {"kind": "facts", "turn_number": 1}
    with pytest.raises(turns.TurnsError) as caught:
        s.facts()
    assert caught.value.why == "unreadable"
    # Last, since the session answers nothing more until its late answer is written.
    server.script["facts"] = lambda conn, params: time.sleep(1) or {}
    with pytest.raises(turns.TurnsError) as caught:
        s.facts()
    assert caught.value.why == "timeout"


def test_an_answer_that_cannot_be_read_says_so_not_that_the_link_closed(scripted):
    # The client reads answers up to `ipc.connect`'s default cap, 4 MiB a line.
    cap = 4 << 20
    assert inspect.signature(ipc.connect).parameters["max_line"].default == cap

    def not_rpc(conn, params):
        # A line that isn't JSON-RPC, written ahead of the answer.
        server.loop.call_soon_threadsafe(conn._writer.write, b"not json\n")
        time.sleep(0.2)
        return {}

    server, s = scripted({"agents": not_rpc,
                          "facts": lambda conn, params: {"pad": "x" * cap}})
    with pytest.raises(turns.TurnsError) as caught:
        s.agents()
    assert caught.value.why == "unreadable"
    with pytest.raises(turns.TurnsError) as caught:       # a line past the cap
        s.facts()
    assert caught.value.why == "unreadable"
    # A link that closes before the answer is still `closed`.
    server.script["agents"] = _dropped({})
    with pytest.raises(turns.TurnsError) as caught:
        s.agents()
    assert caught.value.why == "closed"


def test_every_why_is_one_the_library_names():
    assert client.WHYS == ("unreachable", "timeout", "closed", "gone", "version", "refused",
                           "unreadable")
    assert turns.TurnsError("x").why is None


# -- written, not answered ---------------------------------------------------------------

def test_a_hand_in_whose_answer_never_comes_is_unknown_not_refused(scripted):
    server, s = scripted({"deliver": _dropped({"delivery": "d-1", "ref": "r"}),
                          "command": _dropped({"result": {"kind": "ran"}})})
    d = s.deliver("x", ref="r")
    assert d.id is None and d.ref == "r"
    assert s.command("clear") == turns.Failed("unanswered")
    server.stop()
    # The reconnect finds nothing serving.
    assert d.wait_started(1) == Lost("unanswered", ref="r")


def test_an_unanswered_hand_in_with_no_ref_reads_lost_unanswered(scripted):
    server, s = scripted({"deliver": _dropped({"delivery": "d-1", "ref": None})})
    d = s.deliver("x")
    assert d.id is None
    assert d.wait_started(1) == Lost("unanswered")
    assert server.methods() == ["deliver"]           # nothing to look it up by


def test_the_reconnect_resolves_by_ref_and_goes_on_by_id(scripted):
    asked = []

    def wait(conn, params):
        asked.append(params)
        if "ref" in params:
            return {"delivery": "d-1", "pending": True}
        return {"result": {"kind": "started", "turn_id": "t1", "delivery": "d-1",
                           "ref": "r"}}

    server, s = scripted({"deliver": _dropped({"delivery": "d-1", "ref": "r"}),
                          "wait": wait})
    d = s.deliver("x", ref="r")
    assert d.id is None
    assert d.wait_started(2) == Started("t1", "d-1", "r")
    assert d.id == "d-1"
    assert asked[0] == {"ref": "r", "until": "started", "timeout_ms": 0}
    assert asked[1]["delivery"] == "d-1" and "ref" not in asked[1]


def test_a_ref_the_endpoint_never_recorded_reads_its_lost(scripted):
    unknown = {"kind": "lost", "reason": "unknown delivery: no delivery carries this ref",
               "delivery": None, "ref": "r"}
    server, s = scripted({"deliver": _dropped({"delivery": "d-1", "ref": "r"}),
                          "wait": lambda conn, params: {"delivery": None,
                                                        "result": unknown}})
    d = s.deliver("x", ref="r")
    lost = d.wait_started(1)
    assert isinstance(lost, Lost) and lost.reason.startswith("unknown delivery")
    assert d.wait_ended(1) == lost and server.methods() == ["deliver", "wait"]


def test_a_timeout_leaves_the_shared_connection_open_and_the_resolve_rides_it(
        scripted, monkeypatch):
    monkeypatch.setattr(client, "READ_S", 0.3)
    release = threading.Event()
    answers = iter([None, {"delivery": "d-2", "ref": "b"}])

    def deliver(conn, params):
        answer = next(answers)
        if answer is None:
            release.wait(5)                          # past the read bound
            return {"delivery": "d-1", "ref": "a"}
        return answer

    seen = []

    def wait(conn, params):
        seen.append(params)
        return {"delivery": "d-1", "result": {"kind": "started", "turn_id": "t1",
                                              "delivery": "d-1", "ref": "a"}}

    server, s = scripted({"deliver": deliver, "wait": wait})
    first = s.deliver("x", ref="a")
    assert first.id is None
    release.set()
    second = s.deliver("y", ref="b")                 # answered on the same connection
    assert second.id == "d-2"
    assert first.wait_started(2).turn_id == "t1"
    assert server.connections == 1                   # one connection carried all three
    assert seen == [{"ref": "a", "until": "started", "timeout_ms": 0}]


def test_an_unanswered_wait_raises_timeout_and_pending_does_too(scripted, monkeypatch):
    monkeypatch.setattr(client, "READ_S", 0.2)
    server, s = scripted({"wait": lambda conn, params: time.sleep(1) or {"pending": True}})
    with pytest.raises(TimeoutError):
        client.Delivery(s, "d-1").wait_started(0.1)
    server.script["wait"] = lambda conn, params: {"pending": True}
    with pytest.raises(TimeoutError):
        client.Delivery(s, "d-1").wait_started(0.1)


def test_a_wait_whose_connection_closes_reconnects_and_goes_on_by_id(scripted):
    answers = iter([None, {"result": {"kind": "started", "turn_id": "t1",
                                      "delivery": "d-1", "ref": None}}])

    def wait(conn, params):
        answer = next(answers)
        if answer is None:
            conn.close()
        return answer

    server, s = scripted({"wait": wait})
    assert client.Delivery(s, "d-1").wait_started(2) == Started("t1", "d-1")
    assert server.methods() == ["wait", "wait"]


def test_a_shared_connection_that_closed_is_replaced_before_the_next_write(scripted):
    def facts(conn, params):
        conn.close()                                  # 0b may close an idle connection
        return {}

    server, s = scripted({"deliver": lambda conn, params: {"delivery": "d-1", "ref": None},
                          "facts": facts})
    assert s.deliver("x").id == "d-1"
    with pytest.raises(turns.TurnsError) as caught:
        s.facts()
    assert caught.value.why == "closed"
    time.sleep(0.1)
    s._short._client.close()                          # the first connection closes too
    assert s.deliver("y").id == "d-1"                 # written on a new one, not lost
    assert server.methods() == ["deliver", "facts", "deliver"]


def test_an_unanswered_stop_answer_is_logged_and_read_as_neither(scripted, caplog):
    def handle(conn, params):
        threading.Timer(0.1, conn.notify_threadsafe,
                        ("stop.asked", {"ask": 1, "facts": {"kind": "stop"}})).start()
        return {}

    server, s = scripted({"stops.handle": handle,
                          "stops.answer": _dropped({"taken": True})})
    asked = threading.Event()
    h = s.handle_stops(lambda facts: asked.set() or "go on")
    assert asked.wait(2)
    deadline = time.monotonic() + PROC_WAIT_S
    while "unknown" not in caplog.text and time.monotonic() < deadline:
        time.sleep(0.05)
    assert "whether it was taken is unknown" in caplog.text
    h.close()


# -- against the fake harness's endpoint -------------------------------------------------

def test_a_dropped_deliver_answer_resolves_to_what_the_endpoint_recorded(
        make_endpoint, monkeypatch):
    original = rpc.Rpc._deliver

    async def drop_after_record(self, conn, params):
        answer = await original(self, conn, params)
        conn.close()                                  # the answer never leaves
        return answer

    monkeypatch.setattr(rpc.Rpc, "_deliver", drop_after_record)
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    d = s.deliver("hello", only_if_idle=True, ref="r-1")
    assert d.id is None
    assert bare(d.wait_started(2)) == Started("t1")
    assert d.id is not None and [x.text for x in fake.submitted] == ["hello"]


def test_facts_and_agents_ride_their_own_connection(make_endpoint):
    ep, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    s.deliver("x")
    s.facts()
    assert s._short._client is not s._reads._client
    s.close()
    with pytest.raises(turns.TurnsError):
        s.facts()


def test_wait_ready_returns_once_the_ready_is_raised(make_endpoint):
    ep, fake = make_endpoint()
    with pytest.raises(TimeoutError):
        turns.wait_ready(session_id="s-1", timeout_s=0.3)
    threading.Timer(0.2, ep.ready, ("startup", "s-1")).start()
    s = turns.wait_ready(session_id="s-1", timeout_s=3)
    assert s.facts().ready.source == "startup"
    assert turns.wait_ready(pid=os.getpid(), timeout_s=1).session_id == "s-1"


def test_wait_ready_returns_the_id_published_while_facts_are_read(make_endpoint,
                                                                  monkeypatch):
    ep, fake = make_endpoint(session_id=None)
    reading = threading.Event()
    published = threading.Event()
    real_live = fake.live

    def held_live():
        reading.set()
        assert published.wait(2)
        return real_live()

    monkeypatch.setattr(fake, "live", held_live)

    def publish():
        assert reading.wait(2)
        ep.ready("startup", "s-1")
        published.set()

    thread = threading.Thread(target=publish)
    thread.start()
    session = turns.wait_ready(harness_pid=os.getpid(), timeout_s=2)
    thread.join()
    assert session.session_id == "s-1"


# -- versions ---------------------------------------------------------------------------

def test_a_live_version_1_endpoint_raises_version_error_and_a_dead_one_is_skipped(
        make_endpoint, turns_env):
    from test_wire import V1Endpoint

    v1 = V1Endpoint(client.runtime_dir() / "claude-old", "s-old")
    try:
        with pytest.raises(turns.VersionError) as caught:
            turns.find(session_id="s-old")
        assert "protocol 1" in str(caught.value) and "2 to 2" in str(caught.value)
    finally:
        v1.close()
    before = sorted(os.listdir(v1.dir))
    assert turns.find(session_id="s-old") is None       # dead: skipped
    assert sorted(os.listdir(v1.dir)) == before          # and never removed
    assert turns.sessions() == []


def test_a_v2_endpoint_beside_a_v1_dir_is_found(make_endpoint):
    v1 = client.runtime_dir() / "claude-gone"
    v1.mkdir(parents=True)
    (v1 / "hello.json").write_text(json.dumps({"session_id": "s-1", "pid": 1}))
    ep, _ = make_endpoint()
    assert turns.find(session_id="s-1").dir == ep.dir
    assert v1.exists()


def test_an_endpoint_of_another_version_names_both_ranges(turns_env):
    from moxi import aio

    address = ipc.address("turns", "v3")
    ready = concurrent.futures.Future()

    async def main():
        import asyncio

        server = await ipc.serve(address, lambda c, m, p: None, hello=ipc.Hello((3, 3)))
        ready.set_result((asyncio.get_running_loop(), server))
        await server.serve_forever()

    thread = threading.Thread(target=aio.run, args=(main,), daemon=True)
    thread.start()
    loop, server = ready.result(5)
    try:
        endpoint_dir = protocol.v2_root(client.runtime_dir()) / "fake-v3"
        endpoint_dir.mkdir(parents=True)
        (endpoint_dir / "hello.json").write_text(json.dumps(
            {"address": address, "protocol": 3, "session_id": "s-3", "pid": 1}))
        with pytest.raises(turns.VersionError) as caught:
            turns.find(session_id="s-3")
        assert caught.value.server == (3, 3) and caught.value.client == (2, 2)
        assert caught.value.why == "version"
        assert "upgrade moxi-turns" in str(caught.value)
    finally:
        loop.call_soon_threadsafe(server.close)
        thread.join(5)


# -- finding many at once ---------------------------------------------------------------

#: The hello bound these tests set, shorter than the library's so a slow run shows fast.
BOUND = 1.0
#: What a call may take past one bound on a loaded machine.
SLACK = 0.8


class Mute:
    """An endpoint that accepts a connection and never answers its hello: a socket that
    listens and never accepts, found by `sessions()` through a `hello.json` of its own,
    as a suspended harness looks."""

    def __init__(self, name: str, started: float):
        self.address = ipc.address("turns", name)
        self.dir = protocol.v2_root(client.runtime_dir()) / name
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(self.address)
        self.sock.listen(16)
        (self.dir / protocol.HELLO).write_text(json.dumps(
            {"address": self.address, "protocol": 2, "started": started}))

    def close(self):
        self.sock.close()


@pytest.fixture
def mute(monkeypatch):
    monkeypatch.setattr(client, "CONNECT_S", BOUND)
    made = []

    def make(name, started):
        made.append(Mute(name, started))
        return made[-1]

    yield make
    for server in made:
        server.close()


def _hello(name: str, body: dict) -> Path:
    endpoint_dir = protocol.v2_root(client.runtime_dir()) / name
    endpoint_dir.mkdir(parents=True, exist_ok=True)
    (endpoint_dir / protocol.HELLO).write_text(json.dumps(body))
    return endpoint_dir


@contextlib.contextmanager
def _other_version(name: str, started: float):
    """An endpoint that speaks only protocol 3, found through a `hello.json`."""
    from moxi import aio

    address = ipc.address("turns", name)
    ready = concurrent.futures.Future()

    async def main():
        import asyncio

        server = await ipc.serve(address, lambda c, m, p: None, hello=ipc.Hello((3, 3)))
        ready.set_result((asyncio.get_running_loop(), server))
        await server.serve_forever()

    thread = threading.Thread(target=aio.run, args=(main,), daemon=True)
    thread.start()
    loop, server = ready.result(5)
    try:
        yield _hello(name, {"address": address, "protocol": 3, "started": started})
    finally:
        loop.call_soon_threadsafe(server.close)
        thread.join(5)


def _probe_threads() -> list[str]:
    return [t.name for t in threading.enumerate() if t.name.startswith("turns-probe")]


def _fds() -> int:
    """How many of this process's open descriptors are this test's: a socket bound or
    connected to a turns endpoint, or a file in turns' runtime directory. The process's
    others (another test's servers and sockets, closed whenever GC gets to them) are left
    out, so they can't move the count."""
    runtime = str(client.runtime_dir())
    places = (runtime + os.sep, os.path.realpath(runtime) + os.sep)
    root = protocol.v2_root(runtime)
    addresses = {ipc.address("turns", d.name) for d in root.iterdir()} if root.is_dir() \
        else set()
    return sum(1 for fd in _open_fds()
               if any(n in addresses or n.startswith(places) for n in _names_of(fd)))


def _open_fds() -> list[int]:
    return [int(name) for name in os.listdir("/dev/fd")]


def _names_of(fd: int) -> list[str]:
    """What descriptor `fd` names: a Unix socket's own address and its peer's, or a file's
    path. Empty for anything else, and for a descriptor closed meanwhile.

    It leaves no descriptor open. `socket.fromfd` duplicates `fd` before it checks that
    `fd` is a socket, and keeps the copy when it is not; a copy of the write end of a
    child's stdin keeps that pipe open after its owner closes it, so the child never
    reads its end and a wait on it never returns (Playwright's driver at the session's
    end, say). So only a socket is read as one, through a copy closed on every path."""
    names: list[str] = []
    try:
        is_socket = stat.S_ISSOCK(os.fstat(fd).st_mode)
    except OSError:
        return names
    if is_socket:
        names += _socket_names(fd)
    path = _path_of(fd)
    if path is not None:
        names.append(path)
    return names


def _socket_names(fd: int) -> list[str]:
    """The Unix socket `fd`'s own address and its peer's, read through a copy of `fd`
    that is closed before this returns."""
    names: list[str] = []
    try:
        copy = os.dup(fd)
    except OSError:
        return names
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM, 0, copy)
    except OSError:
        os.close(copy)
        return names
    with sock:
        for read in (sock.getsockname, sock.getpeername):
            try:
                name = read()
            except OSError:
                break
            if isinstance(name, str) and name:
                names.append(name)
    return names


def _path_of(fd: int) -> str | None:
    """The path of the file open on `fd`, as the system tells it: macOS through
    `F_GETPATH`, Linux through the descriptor's link in `/dev/fd`."""
    import fcntl

    try:
        if hasattr(fcntl, "F_GETPATH"):
            return os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0"))
        return os.readlink(f"/dev/fd/{fd}")
    except OSError:
        return None


def _settles_to(count: int, within: float = 3.0) -> bool:
    """Whether this test's open descriptors come back to `count`: an endpoint served here
    closes its side of a probe's connection a moment after the probe does."""
    deadline = time.monotonic() + within
    while _fds() != count:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def test_counting_this_tests_descriptors_leaves_no_copy_of_any_open(turns_env, tmp_path):
    """`_fds` reads what every descriptor of this process names. A copy it left of a
    pipe's write end would keep that pipe open after its owner closed it, and the reader
    at its other end would wait for an end of file that never comes."""
    read_end, write_end = os.pipe()
    near, far = socket.socketpair(socket.AF_UNIX)
    opened = (tmp_path / "file").open("w")
    try:
        before = sorted(_open_fds())
        for fd in (read_end, write_end, near.fileno(), opened.fileno()):
            _names_of(fd)
        _fds()
        assert sorted(_open_fds()) == before
        os.close(write_end)
        write_end = None
        os.set_blocking(read_end, False)
        # The end of file comes at once: no copy of the write end is left open.
        assert os.read(read_end, 1) == b""
    finally:
        os.close(read_end)
        if write_end is not None:
            os.close(write_end)
        near.close()
        far.close()
        opened.close()


def test_mute_endpoints_cost_a_list_one_bound_and_the_order_holds(make_endpoint, mute):
    mute("claude-mute-newest", time.time() + 60)        # probed first, newest of all
    make_endpoint(session_id="s-1")
    mute("claude-mute-a", time.time())
    make_endpoint(session_id="s-2")
    mute("claude-mute-b", time.time())
    make_endpoint(session_id="s-3")
    mute("claude-mute-c", time.time())
    turns.sessions()                                    # every endpoint served once
    fds = _fds()

    began = time.monotonic()
    found = turns.sessions()
    took = time.monotonic() - began

    assert [s.session_id for s in found] == ["s-3", "s-2", "s-1"]
    assert took < BOUND + SLACK, f"four mute endpoints held the list {took:.2f} s"
    assert _probe_threads() == []
    assert _settles_to(fds)


def test_mixed_answers_keep_the_newest_first_order(make_endpoint, mute):
    gate = threading.Event()
    slow = Scripted("slow")                             # answers its session late
    slow.session_gate = gate
    try:
        _hello("fake-slow", {"address": slow.address, "protocol": 2,
                             "started": time.time() + 60})
        make_endpoint(session_id="s-c")
        mute("claude-mute", time.time())
        _hello("claude-no-address", {"protocol": 2, "started": time.time()})
        make_endpoint(session_id="s-b")
        dead = _hello("claude-dead", {"address": ipc.address("turns", "nothing-here"),
                                      "protocol": 2, "started": time.time()})
        v1 = client.runtime_dir() / "claude-old"
        v1.mkdir(parents=True)
        (v1 / "hello.json").write_text(json.dumps({"session_id": "s-old", "pid": 1,
                                                   "started": time.time()}))
        with _other_version("fake-v3", time.time()):
            make_endpoint(session_id="s-a")
            threading.Timer(0.3, gate.set).start()
            began = time.monotonic()
            found = turns.sessions()
            took = time.monotonic() - began
        assert [s.session_id for s in found] == ["s-1", "s-a", "s-b", "s-c"]
        assert found[0].address == slow.address
        assert took < BOUND + SLACK
        assert not dead.exists()                        # the dead one is swept
        assert v1.exists()                              # version 1 is left alone
        assert _probe_threads() == []
    finally:
        gate.set()
        slow.stop()


def test_a_probe_that_raises_raises_the_first_in_order_and_closes_what_was_found(
        make_endpoint, monkeypatch):
    make_endpoint(session_id="s-old")
    second = _hello("claude-second", {"address": "x", "protocol": 2,
                                      "started": time.time()})
    first = _hello("claude-first", {"address": "y", "protocol": 2,
                                    "started": time.time() + 1})
    make_endpoint(session_id="s-new")
    probe = client._probe
    found = []

    def failing(endpoint_dir, hello):
        if endpoint_dir == first:
            time.sleep(0.2)                             # ends after the second's failure
            raise RuntimeError("first")
        if endpoint_dir == second:
            raise RuntimeError("second")
        session = probe(endpoint_dir, hello)
        found.append(session)
        return session

    monkeypatch.setattr(client, "_probe", failing)
    with pytest.raises(RuntimeError, match="first"):
        turns.sessions()
    assert sorted(s.session_id for s in found) == ["s-new", "s-old"]
    for session in found:
        with pytest.raises(turns.TurnsError):
            session.facts()                             # closed
    assert _probe_threads() == []


def test_the_largest_round_bound_reaches_the_wire_in_whole_seconds():
    # The wire takes milliseconds but the client option is whole seconds, so its largest
    # whole-second value must stay below the signed 32-bit maximum.
    assert rpc.ROUND_TIMEOUT_MAX_MS == 2**31 - 1
    assert client._round_params((2**31 - 1) // 1000) == {
        "round_timeout_ms": (2**31 - 1) // 1000 * 1000}


# -- the window and the guards ------------------------------------------------------------

@pytest.mark.parametrize("answer, window", [({"window": True}, True),
                                            ({"window": False}, False),
                                            ({}, None)])
def test_window_is_the_session_answers_boolean_and_none_without_one(answer, window):
    assert client.Session("unused", answer).window is window


@pytest.mark.parametrize("value", [1, 0, "true", None, [True], {"window": True}], ids=repr)
def test_a_window_that_is_no_boolean_reads_none(value):
    assert client.Session("unused", {"window": value}).window is None


@pytest.mark.parametrize("answer, guards", [({"guards": ["t.a", "t.b"]}, {"t.a", "t.b"}),
                                            ({"guards": []}, set()),
                                            ({}, None)])
def test_guards_are_the_session_answers_ids_and_none_without_them(answer, guards):
    got = client.Session("unused", answer).guards
    assert got == (None if guards is None else frozenset(guards))
    assert got is None or isinstance(got, frozenset)


@pytest.mark.parametrize("value", ["t.a", ["t.a", 1], [None], {"t.a": True}, None, 3],
                         ids=repr)
def test_guards_that_are_no_list_of_ids_read_none(value):
    assert client.Session("unused", {"guards": value}).guards is None


def test_an_endpoint_that_gives_neither_reads_none_for_both(make_endpoint):
    make_endpoint()
    s = turns.find(session_id="s-1")
    assert "window" not in s.info and "guards" not in s.info
    assert (s.window, s.guards) == (None, None)


def test_refresh_reads_the_window_and_the_guards_again(make_endpoint):
    _, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    assert (s.window, s.guards) == (None, None)
    fake.has_window = lambda: True
    fake.held_guards = lambda: ("t.a",)
    assert (s.window, s.guards) == (None, None)        # the last answer, until asked again
    s.refresh()
    assert (s.window, s.guards) == (True, frozenset({"t.a"}))
    fake.has_window = lambda: False
    fake.held_guards = lambda: ()
    s.refresh()
    assert (s.window, s.guards) == (False, frozenset())


# -- a sound file beside the text -------------------------------------------------------

def _wav(path: Path) -> Path:
    """A short silent WAV file the test makes itself."""
    import wave

    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(16000)
        fh.writeframes(b"\0\0" * 160)
    return path


def _hearing(can=("deliver", "only-if-idle", "sound")):
    from fake_harness import FakeHarness

    return FakeHarness(can)


def test_a_session_that_takes_sound_gets_the_path_beside_the_text(make_endpoint, tmp_path):
    sound = _wav(tmp_path / "said.wav")
    before = sound.read_bytes()
    _, fake = make_endpoint(_hearing())
    s = turns.find(session_id="s-1")
    assert s.takes_sound() and "sound" in s.capabilities
    d = s.deliver("listen to this", sound=sound)
    assert bare(d.wait_started(2)) == Started("t1")
    [handed] = fake.submitted
    assert (handed.text, handed.sound) == ("listen to this", str(sound))
    assert sound.read_bytes() == before                 # left where it was, as it was


def test_a_session_that_takes_no_sound_refuses_it_and_delivers_nothing(make_endpoint,
                                                                         tmp_path):
    sound = _wav(tmp_path / "said.wav")
    _, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    assert not s.takes_sound()
    with pytest.raises(turns.TurnsError) as caught:
        s.deliver("listen to this", sound=sound)
    assert caught.value.data == {"capability": "sound"}
    assert "does not offer sound" in str(caught.value)
    assert fake.submitted == []


def _bad_sound(where: Path, kind: str) -> Path:
    """A path that fails the sound check in the way `kind` names."""
    path = where / f"{kind}.wav"
    if kind == "folder":
        path.mkdir()
    elif kind == "empty":
        path.write_bytes(b"")
    elif kind == "not-wav":
        path.write_bytes(b"ID3\x04" + b"\0" * 64)
    elif kind == "cut-short":
        path.write_bytes(b"RIFF")
    return path


@pytest.mark.parametrize("kind, says", [
    ("missing", "there is no sound file at"),
    ("folder", "is a folder"),
    ("empty", "is empty"),
    ("not-wav", "is not a WAV file"),
    ("cut-short", "is not a WAV file"),
])
def test_a_sound_file_that_fails_its_check_sends_nothing(scripted, tmp_path, kind, says):
    path = _bad_sound(tmp_path, kind)
    server, s = scripted()
    with pytest.raises(ValueError, match=says):
        s.deliver("listen to this", sound=path)
    assert server.calls == []


def test_a_bad_sound_file_is_checked_before_the_session_is_asked(scripted, tmp_path):
    server, s = scripted({"deliver": _settled({"kind": "started", "turn_id": "t1",
                                                "delivery": "d-1", "ref": None})})
    with pytest.raises(ValueError, match="there is no sound file"):
        s.deliver("listen to this", sound=tmp_path / "none.wav")
    assert server.calls == []                            # not even a connection


def test_an_older_endpoint_is_never_sent_a_sound_it_would_drop(scripted, tmp_path):
    """An endpoint from before `sound` ignores a param it does not know and would deliver
    the text alone: its hello and its `session` name no `sound`, so nothing goes out."""
    sound = _wav(tmp_path / "said.wav")
    server, s = scripted({"deliver": _settled({"kind": "started", "turn_id": "t1",
                                                "delivery": "d-1", "ref": None})})
    with pytest.raises(turns.TurnsError) as caught:
        s.deliver("listen to this", sound=sound)
    assert caught.value.data == {"capability": "sound"}
    assert server.methods() == []


def test_the_endpoint_checks_the_file_itself_and_names_the_trouble(make_endpoint,
                                                                     tmp_path):
    _, fake = make_endpoint(_hearing())
    address = turns.find(session_id="s-1").address
    conn = ipc.connect(address, timeout_s=5)
    try:
        conn.hello(protocol.VERSIONS)
        for path, says in [(str(tmp_path / "none.wav"), "there is no sound file"),
                           ("said.wav", "is not absolute"),
                           (str(tmp_path), "is a folder")]:
            with pytest.raises(ipc.RpcError) as caught:
                conn.call("deliver", {"text": "x", "sound": path}, timeout_s=5)
            assert caught.value.code == -32602 and says in caught.value.message
    finally:
        conn.close()
    assert fake.submitted == []


def test_an_endpoint_whose_session_takes_none_refuses_the_param(make_endpoint, tmp_path):
    sound = _wav(tmp_path / "said.wav")
    _, fake = make_endpoint()
    conn = ipc.connect(turns.find(session_id="s-1").address, timeout_s=5)
    try:
        conn.hello(protocol.VERSIONS)
        with pytest.raises(ipc.RpcError) as caught:
            conn.call("deliver", {"text": "x", "sound": str(sound)}, timeout_s=5)
    finally:
        conn.close()
    assert caught.value.code == 1002 and caught.value.data == {"capability": "sound"}
    assert fake.submitted == []


def test_what_the_session_takes_is_read_anew_before_each_sound(make_endpoint, tmp_path):
    """The hello is the one the endpoint opened with; the `session` answer says what the
    session offers now, and a sound delivery reads it first."""
    sound = _wav(tmp_path / "said.wav")
    _, fake = make_endpoint()
    s = turns.find(session_id="s-1")
    assert not s.takes_sound()
    fake.can = fake.can | {"sound"}
    assert "sound" not in s.capabilities                 # the last answer, until asked
    d = s.deliver("now it hears", sound=sound)
    assert bare(d.wait_started(2)) == Started("t1")
    fake.can = fake.can - {"sound"}
    with pytest.raises(turns.TurnsError):
        s.deliver("and now it does not", sound=sound)
    assert [x.text for x in fake.submitted] == ["now it hears"]


def test_a_sound_recorded_where_the_session_takes_none_settles_no_sound(make_endpoint,
                                                                        tmp_path):
    ep, fake = make_endpoint()
    d = ep.deliver("x", sound=str(_wav(tmp_path / "said.wav")))
    assert d.early == Refused("no-sound")
    assert ep.wait(d.id, "ended", 1) == Refused("no-sound", d.id, None)
    assert fake.submitted == []
