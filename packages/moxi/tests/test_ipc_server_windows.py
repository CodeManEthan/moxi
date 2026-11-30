"""moxi.ipc's server and sweep on Windows named pipes.

The first tests check the Windows-only logic with the platform patched, so they run
anywhere: where the lock is, what a sweep reports, how a peer is read and judged, and
that the lock goes only with the last pipe instance. The rest run on real pipes on
Windows and skip elsewhere."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
import time
import uuid

import pytest
from conftest import PipeRaw, ServerThread

import moxi.ipc as ipc
from moxi import _win, files, proc
from moxi.ipc import _server, _sweep, _users
from moxi_dev.testing import PROC_WAIT_S

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows named pipes")


def req(request_id, method, params=None) -> bytes:
    obj = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        obj["params"] = params
    return json.dumps(obj).encode() + b"\n"


async def echo(conn, method, params):
    if method == "peer":
        peer = conn.peer
        return {"pid": peer.pid, "uid": peer.uid,
                "started": peer.proc.started if peer.proc else None}
    return {"method": method, "params": params}


def wait_for(predicate, timeout: float = PROC_WAIT_S, what: str = "the condition"):
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        assert time.monotonic() < deadline, f"{what} did not happen in {timeout} s"
        time.sleep(0.01)


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    """The demo module's runtime root, in the test's tmp."""
    root = tmp_path / "rt"
    monkeypatch.setenv("MOXI_DEMO_RUNTIME_DIR", str(root))
    return root


@pytest.fixture
def fake_windows(monkeypatch):
    """Pipe addresses and the Windows lock place on any system: the platform flag set
    and the user hash fixed."""
    monkeypatch.setattr(ipc, "_WINDOWS", True)
    monkeypatch.setattr(ipc, "_user_hash", lambda: "0123abcd")
    monkeypatch.setattr(_sweep, "_WINDOWS", True)


# -- the lock's place and the sweep (any system) ---------------------------------------------

def test_a_pipes_lock_is_its_name_in_the_modules_runtime_dir(fake_windows, runtime):
    address = ipc.address("demo", "a-b")
    runtime_hash = ipc._runtime_hash("demo")
    assert address == rf"\\.\pipe\moxi-demo-a-b-0123abcd-{runtime_hash}"
    assert _sweep.lock_path(address) == str(runtime / "demo" / "a-b.lock")


def test_a_pipe_address_moxi_did_not_make_has_no_lock(fake_windows):
    with pytest.raises(ValueError):
        _sweep.lock_path(r"\\.\pipe\somebody-else")
    with pytest.raises(ValueError):
        _sweep.lock_path(r"\\.\pipe\moxi-demo-a-0123abcd")


def test_a_pipes_lock_refuses_another_runtime(fake_windows, runtime, tmp_path):
    address = ipc.address(
        "demo", "a", {"MOXI_DEMO_RUNTIME_DIR": str(tmp_path / "other")})
    address_hash = ipc._pipe_parts(address)[2]
    process_hash = ipc._runtime_hash("demo")
    with pytest.raises(ValueError) as caught:
        _sweep.lock_path(address)
    assert address_hash in str(caught.value) and process_hash in str(caught.value)


def test_serve_refuses_another_runtime(fake_windows, runtime, tmp_path, monkeypatch):
    monkeypatch.setattr(_server, "_PLATFORM", "win32")
    address = ipc.address(
        "demo", "a", {"MOXI_DEMO_RUNTIME_DIR": str(tmp_path / "other")})
    address_hash = ipc._pipe_parts(address)[2]
    process_hash = ipc._runtime_hash("demo")
    with pytest.raises(ValueError) as caught:
        asyncio.run(ipc.serve(address, echo))
    assert address_hash in str(caught.value) and process_hash in str(caught.value)


def test_a_windows_sweep_with_no_lock_file_is_absent_and_makes_nothing(fake_windows,
                                                                       runtime):
    assert ipc.sweep(ipc.address("demo", "a")) == "absent"
    assert not runtime.exists()


def test_a_windows_sweep_of_a_free_lock_is_absent_and_removes_it(fake_windows, runtime):
    lock = runtime / "demo" / "a.lock"
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"")
    assert ipc.sweep(ipc.address("demo", "a")) == "absent"
    assert not lock.exists()


def test_a_windows_sweep_of_an_old_form_free_lock_is_absent_and_removes_it(fake_windows,
                                                                            runtime):
    lock = runtime / "demo" / "a.lock"
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"")
    old = r"\\.\pipe\moxi-demo-a-0123abcd"
    assert ipc.sweep(old) == "absent"
    assert not lock.exists()


def test_a_windows_sweep_of_an_old_form_held_lock_is_live(fake_windows, runtime):
    lock = runtime / "demo" / "a.lock"
    child, _pid = holder(lock)
    try:
        assert ipc.sweep(r"\\.\pipe\moxi-demo-a-0123abcd") == "live"
    finally:
        child.stdin.close()
        child.wait(30)


def test_a_windows_sweep_of_another_runtime_is_live_and_untouched(fake_windows, runtime,
                                                                  tmp_path):
    other = tmp_path / "other"
    lock = other / "demo" / "a.lock"
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"foreign")
    address = ipc.address("demo", "a", {"MOXI_DEMO_RUNTIME_DIR": str(other)})
    assert ipc.sweep(address) == "live"
    assert lock.read_bytes() == b"foreign"


def test_a_windows_sweep_that_loses_the_delete_race_reports_live(fake_windows, runtime,
                                                                 monkeypatch):
    lock = runtime / "demo" / "a.lock"
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"")

    def opened(_path):
        raise PermissionError("the server opened it")

    monkeypatch.setattr(_sweep.os, "unlink", opened)
    assert ipc.sweep(ipc.address("demo", "a")) == "live"
    assert lock.exists()


def test_a_windows_sweep_of_a_held_lock_is_live(fake_windows, runtime):
    lock = runtime / "demo" / "a.lock"
    child, _pid = holder(lock)
    try:
        assert ipc.sweep(ipc.address("demo", "a")) == "live"
    finally:
        child.stdin.close()
        child.wait(30)
    with files.lock(lock, timeout_s=0):
        assert ipc.sweep(ipc.address("demo", "a")) == "live"


def holder(lock_path) -> tuple[subprocess.Popen, int]:
    """A process that holds lock file `lock_path` until its stdin closes, and the pid it
    holds it as. Returns once it says it holds the lock. (A virtual environment's
    `python.exe` on Windows starts the real interpreter as its own child, so that pid
    need not be the `Popen`'s.)"""
    code = ("import os, sys\nfrom moxi import files\n"
            "with files.lock(sys.argv[1]):\n"
            "    print('held', os.getpid(), flush=True)\n"
            "    sys.stdin.read()\n")
    child = subprocess.Popen([sys.executable, "-c", code, str(lock_path)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    said, _, pid = child.stdout.readline().strip().partition(b" ")
    assert said == b"held"
    return child, int(pid)


# -- reading and judging a peer (any system) -------------------------------------------------

class FakePipe:
    def fileno(self):
        return 1234


class FakeTransport:
    def __init__(self, pipe=FakePipe()):
        self.pipe = pipe
        self.aborted = False

    def get_extra_info(self, name, default=None):
        return self.pipe if name == "pipe" else default

    def abort(self):
        self.aborted = True


def test_a_pipe_peer_is_read_from_the_pipe_handle(monkeypatch):
    seen = []
    monkeypatch.setattr(_win, "pipe_client_pid", lambda h: seen.append(h) or os.getpid())
    peer, user = _server._pipe_peer(FakeTransport())
    assert seen == [1234]
    assert peer.pid == os.getpid() and peer.uid is None
    assert peer.proc == proc.identity(os.getpid())
    assert user is not None and user == _users.own_user()


def test_a_pipe_peer_that_cant_be_read_has_no_pid_and_no_user(monkeypatch):
    def fail(handle):
        raise OSError(0, "GetNamedPipeClientProcessId failed")

    monkeypatch.setattr(_win, "pipe_client_pid", fail)
    assert _server._pipe_peer(FakeTransport()) == (_server.Peer(None, None, None), None)
    assert _server._pipe_peer(FakeTransport(None)) == (_server.Peer(None, None, None), None)


def test_a_gone_process_has_no_user():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(30)
    assert _users.user_of(child.pid) is None


class FakeWriter:
    def __init__(self):
        self.transport = FakeTransport()


@pytest.mark.parametrize("user", ["ELSEWHERE\\someone", None],
                         ids=["another user", "unreadable"])
def test_a_pipe_peer_of_another_user_is_dropped_unread(monkeypatch, caplog, user):
    called = []

    async def handler(conn, method, params):
        called.append(method)

    monkeypatch.setattr(_server, "_pipe_peer",
                        lambda transport: (_server.Peer(4321, None, None), user))

    async def main():
        server = _server.Server("x", handler, hello=None, max_line=100,
                                write_timeout_s=1.0, queue=4, legacy=None, on_close=None)
        writer = FakeWriter()
        await server._accept_pipe(None, writer)
        return writer, server

    with caplog.at_level(logging.WARNING, "moxi.ipc"):
        writer, server = asyncio.run(main())
    assert writer.transport.aborted and not server.connections and called == []
    assert any(f"of user {user} (pid 4321): not this user" in r.getMessage()
               for r in caplog.records)


# -- the lock goes with the last pipe instance (any system) ----------------------------------

class FakeInstance:
    """A stand-in for the pipe instance waiting for a client."""

    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def on_fake_pipe(server) -> FakeInstance:
    """Put `server` on a pipe whose listening instance is a stand-in, and return it."""
    server._on_pipe = True
    server._listening = FakeInstance()
    return server._listening


def test_the_lock_is_let_go_only_once_the_last_pipe_instance_has_closed(tmp_path):
    lock = tmp_path / "a.lock"

    async def main():
        server = _server.Server("x", echo, hello=None, max_line=100, write_timeout_s=1.0,
                                queue=4, legacy=None, on_close=None)
        server._hold.enter_context(files.lock(lock, timeout_s=0))
        listener = on_fake_pipe(server)
        one = _server._PipeProtocol(server, asyncio.StreamReader())
        two = _server._PipeProtocol(server, asyncio.StreamReader())
        assert server._pipes_open == 2
        server.close()
        assert listener.closed
        steps = [held(lock)]
        one.connection_lost(None)
        await asyncio.sleep(0)
        steps.append(held(lock))
        two.connection_lost(None)
        steps.append(held(lock))  # the count drops on the next callback, not this one
        await asyncio.wait_for(server.wait_closed(), 5)
        steps.append(held(lock))
        return steps

    assert asyncio.run(main()) == [True, True, True, False]


def test_a_closed_pipe_server_with_no_instance_open_lets_the_lock_go_at_once(tmp_path):
    lock = tmp_path / "a.lock"

    async def main():
        server = _server.Server("x", echo, hello=None, max_line=100, write_timeout_s=1.0,
                                queue=4, legacy=None, on_close=None)
        server._hold.enter_context(files.lock(lock, timeout_s=0))
        listener = on_fake_pipe(server)
        server.close()
        return listener.closed, server._listening, held(lock)

    assert asyncio.run(main()) == (True, None, False)


def held(lock) -> bool:
    """Whether lock file `lock` is held, asked by a fresh process: within this one a
    second take raises instead of saying."""
    code = ("import sys\nfrom moxi import files\n"
            "try:\n    with files.lock(sys.argv[1], timeout_s=0): print('free')\n"
            "except files.LockTimeout: print('held')\n")
    out = subprocess.run([sys.executable, "-c", code, str(lock)], capture_output=True,
                         timeout=30, check=True).stdout
    return out.strip() == b"held"


# -- what a failure to make the pipe at start raises (any system) ----------------------------

@pytest.fixture
def pipe_start(fake_windows, runtime, monkeypatch):
    """`serve` taken down its Windows path on any system, up to the pipe's first
    instance: `pipe_start.fail(where, exc)` makes `access_list` or `server_instance`
    raise `exc`, and `pipe_start.serve()` starts a server at a demo address."""
    import types

    from moxi.ipc import _pipe

    monkeypatch.setattr(_server, "_PLATFORM", "win32")
    monkeypatch.setattr(_pipe, "access_list", lambda: "D:P(A;;FA;;;S-1-5-18)")
    made = []

    def fail(where, exc):
        def raises(*args, **kwargs):
            made.append((args, kwargs))
            raise exc
        monkeypatch.setattr(_pipe, where, raises)

    def serve():
        return asyncio.run(ipc.serve(ipc.address("demo", "a"), echo))

    return types.SimpleNamespace(fail=fail, serve=serve, made=made,
                                 lock=runtime / "demo" / "a.lock")


def win_error(code: int, text: str) -> OSError:
    """An `OSError` as a failed Windows call raises it, with Windows error `code`."""
    if sys.platform == "win32":
        return OSError(0, text, None, code)
    exc = OSError(0, text)
    exc.winerror = code
    return exc


def test_a_pipe_name_another_process_made_is_already_serving(pipe_start):
    pipe_start.fail("server_instance", win_error(5, "CreateNamedPipeW for x failed"))
    with pytest.raises(ipc.AlreadyServing) as caught:
        pipe_start.serve()
    assert caught.value.holder is None
    # The first instance, asked for as the first, with the access list.
    assert pipe_start.made == [((ipc.address("demo", "a"), "D:P(A;;FA;;;S-1-5-18)"),
                                {"first": True})]
    assert not held(pipe_start.lock)


@pytest.mark.parametrize("where, text", [
    ("server_instance", "CreateNamedPipeW for x failed: no resources"),
    ("access_list", "OpenProcessToken failed: no token"),
])
def test_a_pipe_that_cant_be_made_at_start_raises_the_failed_call(pipe_start, where, text):
    pipe_start.fail(where, win_error(1450, text))
    with pytest.raises(OSError) as caught:
        pipe_start.serve()
    assert not isinstance(caught.value, ipc.IpcError)
    assert text in str(caught.value)
    assert not held(pipe_start.lock)


def test_the_access_list_is_owned_by_the_tokens_user(monkeypatch):
    from moxi.ipc import _pipe

    # Owned by the user, not left to the token's default owner, which for an elevated
    # process is the Administrators group and could rewrite the list.
    sid = "S-1-5-21-1111-2222-3333-1001"
    monkeypatch.setattr(_win, "user_sid", lambda: sid)
    assert _pipe.access_list() == f"O:{sid}D:P(A;;FA;;;{sid})(A;;FA;;;S-1-5-18)"


# -- real pipes (Windows) --------------------------------------------------------------------

@pytest.fixture
def pipe(runtime):
    """A fresh pipe address for the demo module; pipe names are machine-wide, so each
    test takes its own."""
    return ipc.address("demo", f"t{uuid.uuid4().hex[:12]}")


@pytest.fixture
def pipe_serving(pipe):
    """`pipe_serving(handler, **options)` starts a server at the test's pipe on a loop
    thread and closes it after the test."""
    started = []

    def start(handler, **options):
        thread = ServerThread(options.pop("address", pipe), handler, **options)
        started.append(thread)
        return thread

    yield start
    for thread in reversed(started):
        thread.close()


async def _close_and_wait(server):
    server.close()
    await server.wait_closed()


def connect_fails(address) -> int:
    """The Windows error code opening `address` fails with."""
    import _winapi

    try:
        handle = _winapi.CreateFile(address, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
                                    0, _winapi.NULL, _winapi.OPEN_EXISTING, 0, _winapi.NULL)
    except OSError as exc:
        return exc.winerror
    _winapi.CloseHandle(handle)
    raise AssertionError(f"{address} opened")


@WINDOWS
def test_serve_on_a_pipe_answers_and_keeps_its_lock_in_a_private_dir(pipe_serving,
                                                                           runtime):
    srv = pipe_serving(echo)
    raw = PipeRaw(srv.address)
    raw.send(req(1, "go"))
    assert raw.json()["result"] == {"method": "go", "params": None}
    socket_dir = runtime / "demo"
    assert os.path.exists(_sweep.lock_path(srv.address))
    assert os.path.dirname(_sweep.lock_path(srv.address)) == str(socket_dir)
    assert _win._only_user(socket_dir, _win._token_sid(_win._TOKEN_USER))
    assert ipc.sweep(srv.address) == "live"


@WINDOWS
def test_two_homes_of_one_user_serve_the_same_endpoint_at_once(tmp_path, monkeypatch):
    left_root = tmp_path / "left"
    right_root = tmp_path / "right"
    left_env = {"MOXI_DEMO_RUNTIME_DIR": str(left_root)}
    right_env = {"MOXI_DEMO_RUNTIME_DIR": str(right_root)}
    left_address = ipc.address("demo", "same", left_env)
    right_address = ipc.address("demo", "same", right_env)
    assert left_address != right_address

    async def left_handler(conn, method, params):
        return "left"

    async def right_handler(conn, method, params):
        return "right"

    monkeypatch.setenv("MOXI_DEMO_RUNTIME_DIR", str(left_root))
    left = ServerThread(left_address, left_handler)
    try:
        monkeypatch.setenv("MOXI_DEMO_RUNTIME_DIR", str(right_root))
        right = ServerThread(right_address, right_handler)
        try:
            left_raw = PipeRaw(left_address)
            right_raw = PipeRaw(right_address)
            left_raw.send(req(1, "go"))
            right_raw.send(req(2, "go"))
            assert left_raw.json()["result"] == "left"
            assert right_raw.json()["result"] == "right"
        finally:
            right.close()
    finally:
        left.close()


@WINDOWS
def test_serve_refuses_a_pipe_address_moxi_did_not_make(runtime):
    with pytest.raises(ValueError):
        asyncio.run(ipc.serve(r"\\.\pipe\somebody-else", echo))


@WINDOWS
def test_close_ends_open_connections_closes_the_pipe_then_lets_the_lock_go(pipe_serving):
    srv = pipe_serving(echo)
    raws = [PipeRaw(srv.address) for _ in range(3)]
    for i, raw in enumerate(raws):
        raw.send(req(i, "go"))
        raw.json()
    srv.run(_close_and_wait(srv.server))
    assert all(raw.closed() for raw in raws)
    assert not srv.server.is_serving()
    assert connect_fails(srv.address) == 2  # ERROR_FILE_NOT_FOUND
    assert not held(_sweep.lock_path(srv.address))
    assert ipc.sweep(srv.address) == "absent"


@WINDOWS
def test_a_server_started_right_after_one_closed_with_clients_attached_serves(pipe_serving):
    srv = pipe_serving(echo)
    raws = [PipeRaw(srv.address) for _ in range(3)]
    for raw in raws:
        raw.send(req(1, "go"))
        raw.json()
    srv.call(srv.server.close)  # not waiting: the next server starts at once
    again = pipe_serving(echo)
    raw = PipeRaw(again.address)
    raw.send(req(2, "go"))
    assert raw.json()["id"] == 2


@WINDOWS
def test_close_cancels_a_running_handler(pipe_serving):
    started, cancelled = [], []

    async def handler(conn, method, params):
        started.append(method)
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.append(method)
            raise

    srv = pipe_serving(handler)
    raw = PipeRaw(srv.address)
    raw.send(req(1, "wait"))
    wait_for(lambda: started, what="the handler's start")
    srv.run(_close_and_wait(srv.server))
    assert cancelled == ["wait"]
    assert raw.closed()


@WINDOWS
def test_a_second_server_in_this_process_is_already_serving(pipe_serving):
    srv = pipe_serving(echo)
    with pytest.raises(ipc.AlreadyServing) as caught:
        ServerThread(srv.address, echo)
    assert caught.value.holder == os.getpid()
    raw = PipeRaw(srv.address)
    raw.send(req(1, "go"))
    assert raw.json()["id"] == 1


@WINDOWS
def test_a_live_holder_in_another_process_is_waited_on_then_refused(pipe):
    lock = _sweep.lock_path(pipe)
    os.makedirs(os.path.dirname(lock))
    child, pid = holder(lock)
    try:
        start = time.monotonic()
        with pytest.raises(ipc.AlreadyServing) as caught:
            ServerThread(pipe, echo)
        waited = time.monotonic() - start
    finally:
        child.stdin.close()
        child.wait(30)
    assert caught.value.holder == pid
    assert waited >= _server.LOCK_WAIT * 0.9


@WINDOWS
def test_a_pipe_another_process_made_without_the_lock_refuses_the_server(pipe):
    import _winapi

    squat = _winapi.CreateNamedPipe(
        pipe, _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED,
        _winapi.PIPE_TYPE_MESSAGE | _winapi.PIPE_READMODE_MESSAGE | _winapi.PIPE_WAIT,
        _winapi.PIPE_UNLIMITED_INSTANCES,
        8192, 8192, 0, _winapi.NULL)
    try:
        with pytest.raises(ipc.AlreadyServing) as caught:
            ServerThread(pipe, echo)
        assert caught.value.holder is None
    finally:
        _winapi.CloseHandle(squat)
    assert not held(_sweep.lock_path(pipe))
    srv = ServerThread(pipe, echo)
    try:
        raw = PipeRaw(pipe)
        raw.send(req(1, "go"))
        assert raw.json()["id"] == 1
    finally:
        srv.close()


@WINDOWS
def test_serve_forever_closes_when_cancelled(pipe_serving):
    srv = pipe_serving(echo)

    async def cancel():
        task = asyncio.ensure_future(srv.server.serve_forever())
        await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return srv.server.is_serving()

    assert srv.run(cancel()) is False
    assert connect_fails(srv.address) == 2


@WINDOWS
def test_the_peer_is_this_process(pipe_serving):
    srv = pipe_serving(echo)
    raw = PipeRaw(srv.address)
    raw.send(req(1, "peer"))
    peer = raw.json()["result"]
    assert peer["pid"] == os.getpid() and peer["uid"] is None
    assert peer["started"] == proc.identity(os.getpid()).started


@WINDOWS
def test_the_peer_in_another_process_is_that_process(pipe_serving):
    srv = pipe_serving(echo)
    code = ("import json, os, sys, _winapi, msvcrt\n"
            "h = _winapi.CreateFile(sys.argv[1], _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,"
            " 0, 0, _winapi.OPEN_EXISTING, 0, 0)\n"
            "f = os.fdopen(msvcrt.open_osfhandle(h, 0), 'r+b', buffering=0)\n"
            "f.write(b'{\"jsonrpc\": \"2.0\", \"id\": 1, \"method\": \"peer\"}\\n')\n"
            "line = b''\n"
            "while not line.endswith(b'\\n'):\n    line += f.read(4096)\n"
            "print(json.dumps({'me': os.getpid(), 'answer': json.loads(line)}))\n")
    out = subprocess.run([sys.executable, "-c", code, srv.address], capture_output=True,
                         timeout=60, check=True).stdout
    got = json.loads(out)
    assert got["answer"]["result"]["pid"] == got["me"]
    assert got["answer"]["result"]["started"] is not None


@WINDOWS
def test_a_peer_of_another_user_is_dropped_on_a_real_pipe(pipe_serving, monkeypatch,
                                                          caplog):
    called = []

    async def handler(conn, method, params):
        called.append(method)

    monkeypatch.setattr(_users, "own_user", lambda: "ELSEWHERE\\someone")
    srv = pipe_serving(handler)
    raw = PipeRaw(srv.address)
    try:
        raw.send(req(1, "go"))
    except OSError:
        pass  # dropped before the write finished
    assert raw.closed()
    assert called == []
    assert any("not this user" in r.getMessage() for r in caplog.records)


@WINDOWS
def test_framing_errors_on_the_wire(pipe_serving):
    srv = pipe_serving(echo)
    raw = PipeRaw(srv.address)
    raw.send(b"\n  \nnot json\n")
    assert raw.json() == {"jsonrpc": "2.0", "id": None,
                          "error": {"code": -32700, "message": "parse error: not JSON"}}
    raw.send(b"42\n")
    assert raw.json()["error"]["code"] == -32600
    raw.send(b'[{"jsonrpc":"2.0","id":1,"method":"go"}]\n')
    assert raw.json()["error"] == {"code": -32600, "message": "batches are not supported"}
    raw.send(req(2, "go"))
    assert raw.json()["id"] == 2


@WINDOWS
def test_with_a_hello_the_agreed_set_is_on_the_connection(pipe_serving):
    async def handler(conn, method, params):
        return [conn.agreed.version, sorted(conn.agreed.capabilities)]

    srv = pipe_serving(handler, hello=ipc.Hello((1, 4), {"a", "b"}))
    raw = PipeRaw(srv.address)
    raw.send(req(0, "rpc.hello", {"versions": [2, 9], "capabilities": ["b", "c"]}))
    assert raw.json()["result"] == {"version": 4, "capabilities": ["a", "b"]}
    raw.send(req(1, "go"))
    assert raw.json()["result"] == [4, ["b", "c"]]


def sized(n: int) -> bytes:
    """A request line of exactly `n` bytes, without its newline."""
    base = b'{"jsonrpc":"2.0","id":1,"method":"go","params":[""]}'
    line = base.replace(b'[""]', b'["' + b"x" * (n - len(base)) + b'"]')
    assert len(line) == n
    return line


@WINDOWS
@pytest.mark.parametrize("max_line", [200, 65536])
def test_a_line_of_exactly_the_cap_passes_and_one_byte_more_closes(pipe_serving, max_line):
    srv = pipe_serving(echo, max_line=max_line)
    raw = PipeRaw(srv.address)
    raw.send(sized(max_line) + b"\n")
    assert raw.json()["id"] == 1
    raw.send(sized(max_line + 1) + b"\n")
    assert raw.json() == {"jsonrpc": "2.0", "id": None, "error": {
        "code": -32600, "message": f"line longer than {max_line} bytes"}}
    assert raw.closed()


@WINDOWS
def test_the_default_cap_is_four_mebibytes(pipe_serving):
    srv = pipe_serving(echo)
    raw = PipeRaw(srv.address, timeout=30)
    raw.send(sized(4 << 20) + b"\n")
    assert raw.json()["id"] == 1
    raw.send(sized((4 << 20) + 1) + b"\n")
    assert raw.json()["error"]["message"] == "line longer than 4194304 bytes"
    assert raw.closed()


@WINDOWS
def test_a_client_gone_mid_line_ends_its_connection_and_others_go_on(pipe_serving):
    closed = []
    srv = pipe_serving(echo, on_close=closed.append)
    raw = PipeRaw(srv.address)
    raw.send(b'{"jsonrpc": "2.0", "id": 1, "meth')
    raw.close()
    wait_for(lambda: closed, what="the cut connection's end")
    other = PipeRaw(srv.address)
    other.send(req(2, "go"))
    assert other.json()["id"] == 2


@WINDOWS
def test_many_clients_at_once_are_all_served(pipe_serving):
    async def handler(conn, method, params):
        await asyncio.sleep(0.2)
        return params

    srv = pipe_serving(handler)
    answers = {}

    def one(i):
        raw = PipeRaw(srv.address, timeout=30)
        raw.send(req(i, "go", [i]))
        answers[i] = raw.json()["result"]
        raw.close()

    threads = [threading.Thread(target=one, args=(i,)) for i in range(16)]
    start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert answers == {i: [i] for i in range(16)}
    assert time.monotonic() - start < 16 * 0.2  # served side by side, not in turn


@WINDOWS
def test_notify_threadsafe_from_executor_threads(pipe_serving):
    import concurrent.futures

    pool = concurrent.futures.ThreadPoolExecutor(4)

    async def handler(conn, method, params):
        def work(k):
            for i in range(50):
                conn.notify_threadsafe("t", [k, i])

        loop = asyncio.get_running_loop()
        await asyncio.gather(*(loop.run_in_executor(pool, work, k) for k in range(4)))
        return "done"

    try:
        srv = pipe_serving(handler, queue=1000)
        raw = PipeRaw(srv.address)
        raw.send(req(1, "spawn"))
        lines = [raw.json() for _ in range(201)]
    finally:
        pool.shutdown()
    notes = [m["params"] for m in lines if "id" not in m]
    assert len(notes) == 200
    for k in range(4):
        assert [i for kk, i in notes if kk == k] == list(range(50))


@WINDOWS
def test_a_full_queue_drops_the_peer(pipe_serving, caplog):
    results = []

    async def handler(conn, method, params):
        results.extend(conn.notify("n", [i]) for i in range(6))
        return "unsent"

    srv = pipe_serving(handler, queue=4)
    raw = PipeRaw(srv.address)
    raw.send(req(1, "go"))
    assert raw.closed()
    assert results == [True, True, True, True, False, False]
    assert any("queue of 4 frames is full" in r.getMessage() for r in caplog.records)


@WINDOWS
def test_a_stuck_peer_is_dropped_at_the_write_deadline_and_others_go_on(pipe_serving,
                                                                        caplog):
    deadline = 1.5
    pushed = []
    closed = []

    async def handler(conn, method, params):
        if method == "flood":
            for _ in range(64):
                conn.notify("big", ["x" * 65536])
            pushed.append(time.monotonic())
            return None
        return "fine"

    def on_close(conn):
        closed.append(time.monotonic())

    srv = pipe_serving(handler, write_timeout_s=deadline, queue=1000, on_close=on_close)
    stuck = PipeRaw(srv.address)
    stuck.send(req(1, "flood"))
    wait_for(lambda: pushed, what="the flood")
    other = PipeRaw(srv.address)
    other.send(req(2, "go"))
    assert other.json()["result"] == "fine"
    assert not closed
    wait_for(lambda: closed, timeout=deadline + 10, what="the stuck peer's drop")
    waited = closed[0] - pushed[0]
    assert deadline * 0.8 <= waited <= deadline + 5
    assert any(f"longer than {deadline} s" in r.getMessage() for r in caplog.records)
    other.send(req(3, "go"))
    assert other.json()["id"] == 3


@WINDOWS
def test_an_old_clients_first_line_goes_to_legacy(pipe_serving):
    got = []

    def legacy(first):
        got.append(first)
        return b'{"ok": false, "error": "upgrade"}\n'

    srv = pipe_serving(echo, legacy=legacy)
    raw = PipeRaw(srv.address)
    raw.send(b'{"id": 1, "op": "register"}\n')
    assert raw.line() == b'{"ok": false, "error": "upgrade"}'
    assert raw.closed()
    assert got == [b'{"id": 1, "op": "register"}']


@WINDOWS
def test_async_with_closes_the_server(pipe):
    async def main():
        async with await ipc.serve(pipe, echo) as server:
            assert server.is_serving()
        return connect_fails(pipe)

    assert asyncio.run(main()) == 2


# -- the pipe's access list, its refusal of the network, its own accept loop (Windows) -------

FILE_ALL_ACCESS = 0x1F01FF


def access_list(handle: int) -> tuple[bool, list[tuple[int, int, str]]]:
    """The access list of the pipe instance behind `handle`, read back with
    `GetSecurityInfo`: whether it is protected, and its entries as (type, mask, SID)."""
    import ctypes
    from ctypes import wintypes as w

    api = _win._bind()
    void_pointer_pointer = ctypes.POINTER(ctypes.c_void_p)
    get = ctypes.WinDLL("advapi32", use_last_error=True).GetSecurityInfo
    get.restype = w.DWORD
    get.argtypes = [w.HANDLE, ctypes.c_int, w.DWORD, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer]
    dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    code = get(handle, _win._SE_FILE_OBJECT, _win._DACL_SECURITY_INFORMATION, None, None,
               ctypes.byref(dacl), None, ctypes.byref(descriptor))
    assert code == 0, f"GetSecurityInfo failed with {code}"
    try:
        control, revision = w.WORD(), w.DWORD()
        assert api.GetSecurityDescriptorControl(descriptor, ctypes.byref(control),
                                                ctypes.byref(revision))
        assert dacl.value, "no access list at all"
        entries = []
        count = ctypes.cast(dacl, ctypes.POINTER(api.ACL)).contents.AceCount
        for index in range(count):
            ace = ctypes.c_void_p()
            assert api.GetAce(dacl, index, ctypes.byref(ace))
            kind = ctypes.cast(ace, ctypes.POINTER(api.ACE_HEADER)).contents.AceType
            # An allowed or denied entry: the header (4 bytes), the mask (4), the SID.
            mask = ctypes.cast(ace.value + 4, ctypes.POINTER(ctypes.c_uint32)).contents.value
            entries.append((kind, mask, _win._sid_text(ace.value + 8)))
        return bool(control.value & _win._SE_DACL_PROTECTED), entries
    finally:
        api.LocalFree(descriptor)


@WINDOWS
def test_every_pipe_instance_admits_only_this_user_and_system(pipe_serving):
    srv = pipe_serving(echo)
    first, second = PipeRaw(srv.address), PipeRaw(srv.address)
    for i, raw in enumerate((first, second)):
        raw.send(req(i, "go"))
        assert raw.json()["id"] == i
    listening = srv.call(lambda: srv.server._listening.fileno())
    want = sorted([(_win._ACCESS_ALLOWED_ACE_TYPE, FILE_ALL_ACCESS, _win.user_sid()),
                   (_win._ACCESS_ALLOWED_ACE_TYPE, FILE_ALL_ACCESS, "S-1-5-18")])
    # The first instance, the one made after it, and the one listening now.
    for handle in (first.handle, second.handle, listening):
        protected, entries = access_list(handle)
        assert protected and sorted(entries) == want


def owner_of(handle: int) -> str:
    """The owner SID of the pipe instance behind `handle`, read back with
    `GetSecurityInfo`."""
    import ctypes
    from ctypes import wintypes as w

    api = _win._bind()
    void_pointer_pointer = ctypes.POINTER(ctypes.c_void_p)
    get = ctypes.WinDLL("advapi32", use_last_error=True).GetSecurityInfo
    get.restype = w.DWORD
    get.argtypes = [w.HANDLE, ctypes.c_int, w.DWORD, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer, void_pointer_pointer]
    owner, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    code = get(handle, _win._SE_FILE_OBJECT, _win._OWNER_SECURITY_INFORMATION,
               ctypes.byref(owner), None, None, None, ctypes.byref(descriptor))
    assert code == 0, f"GetSecurityInfo failed with {code}"
    try:
        return _win._sid_text(owner.value)
    finally:
        api.LocalFree(descriptor)


@WINDOWS
def test_every_pipe_instance_is_owned_by_this_user(pipe_serving):
    # The owner may always rewrite the list, so it is this user, not the token's default
    # owner (the Administrators group for an elevated process).
    srv = pipe_serving(echo)
    first, second = PipeRaw(srv.address), PipeRaw(srv.address)
    for i, raw in enumerate((first, second)):
        raw.send(req(i, "go"))
        assert raw.json()["id"] == i
    listening = srv.call(lambda: srv.server._listening.fileno())
    for handle in (first.handle, second.handle, listening):
        assert owner_of(handle) == _win.user_sid()


@WINDOWS
def test_the_access_list_names_this_tokens_user_as_owner():
    # The read-back above can't tell a named owner from the token's default owner when
    # the two are the same user, as they are for a process that isn't elevated. The
    # descriptor itself must carry the owner.
    import ctypes
    from ctypes import wintypes as w

    from moxi.ipc import _pipe

    api = _win._bind()
    get = ctypes.WinDLL("advapi32", use_last_error=True).GetSecurityDescriptorOwner
    get.restype = w.BOOL
    get.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.BOOL)]
    descriptor = _win._descriptor(_pipe.access_list())
    try:
        owner, defaulted = ctypes.c_void_p(), w.BOOL()
        assert get(descriptor, ctypes.byref(owner), ctypes.byref(defaulted)), \
            ctypes.get_last_error()
        assert owner.value, "the descriptor names no owner"
        assert _win._sid_text(owner.value) == _win.user_sid()
    finally:
        api.LocalFree(descriptor)


def from_the_network(address: str) -> str:
    """Pipe `address` named the way a client on another machine names it, through the
    loopback address."""
    return "\\\\127.0.0.1\\pipe\\" + address[len("\\\\.\\pipe\\"):]


def admitting_the_network(name: str) -> int:
    """A first instance of pipe `name` made as the server makes one, with the same
    access list, but admitting clients on other machines."""
    import ctypes

    from moxi.ipc import _pipe

    api = _win._bind()
    descriptor = _win._descriptor(_pipe.access_list())
    try:
        attributes = api.SECURITY_ATTRIBUTES(ctypes.sizeof(api.SECURITY_ATTRIBUTES),
                                             descriptor, False)  # noqa: FBT003 -- Win32 fields are positional
        handle = _pipe._bind_create()(
            name, _pipe._PIPE_ACCESS_DUPLEX | _pipe._FILE_FLAG_OVERLAPPED
            | _pipe._FILE_FLAG_FIRST_PIPE_INSTANCE, 0, 1, 8192, 8192, 0,
            ctypes.byref(attributes))
        assert handle and handle != ctypes.c_void_p(-1).value, ctypes.get_last_error()
        return handle
    finally:
        api.LocalFree(descriptor)


#: What opening a pipe that refuses clients on other machines fails with from one.
REFUSED_REMOTE = 5  # ERROR_ACCESS_DENIED


@WINDOWS
def test_an_open_from_the_network_is_refused(pipe_serving):
    import _winapi

    # A pipe with the server's own access list but without the refusal of remote
    # clients. The loopback path reaches it only where the Server service serves pipes;
    # elsewhere the row skips. (Whether that service runs can't be asked directly: a
    # non-admin's query of it may be refused.) Opened, it also shows that the list alone
    # admits this user coming from the network, so what refuses the server's pipe below
    # is the refusal of remote clients.
    control = rf"\\.\pipe\moxi-test-remote-{uuid.uuid4().hex}"
    instance = admitting_the_network(control)
    try:
        try:
            opened = _winapi.CreateFile(
                from_the_network(control), _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0,
                _winapi.NULL, _winapi.OPEN_EXISTING, 0, _winapi.NULL)
        except OSError as exc:
            pytest.skip(f"\\\\127.0.0.1\\pipe\\ reaches no pipe here, even one that "
                        f"admits the network ({exc}): the Server service isn't serving")
        _winapi.CloseHandle(opened)
    finally:
        _winapi.CloseHandle(instance)
    srv = pipe_serving(echo)
    assert connect_fails(from_the_network(srv.address)) == REFUSED_REMOTE
    raw = PipeRaw(srv.address)  # and it serves on, to clients on this machine
    raw.send(req(1, "go"))
    assert raw.json()["id"] == 1


@WINDOWS
def test_a_server_that_cant_make_its_next_instance_logs_it_once_and_closes(
        pipe_serving, monkeypatch, caplog):
    from moxi.ipc import _pipe

    real = _pipe.server_instance

    def server_instance(address, sddl, *, first):
        if first:
            return real(address, sddl, first=first)
        raise OSError(0, "CreateNamedPipeW failed: patched", None, 1450)

    monkeypatch.setattr(_pipe, "server_instance", server_instance)
    srv = pipe_serving(echo)
    raw = PipeRaw(srv.address)
    wait_for(lambda: not srv.server.is_serving(), what="the server's close")
    srv.run(srv.server.wait_closed())
    assert raw.closed()
    said = [r.getMessage() for r in caplog.records if r.name == "moxi.ipc"
            and r.levelno >= logging.ERROR]
    assert len(said) == 1 and "next instance could not be made" in said[0]
    assert "patched" in said[0]
    assert connect_fails(srv.address) == 2
    assert not held(_sweep.lock_path(srv.address))


@WINDOWS
def test_a_client_before_the_next_instance_is_made_is_busy_then_served(pipe_serving,
                                                                       monkeypatch):
    from moxi.ipc import _pipe

    srv = pipe_serving(echo)
    holding = threading.Event()

    def hold_the_loop():
        holding.set()
        time.sleep(0.5)

    srv.loop.call_soon_threadsafe(hold_the_loop)
    assert holding.wait(10)
    start = time.monotonic()
    first = PipeRaw(srv.address)  # takes the one listening instance; none is made yet
    refused = []
    real = _pipe.open_pipe

    def open_pipe(address):
        try:
            return real(address)
        except OSError as exc:
            refused.append(exc.winerror)
            raise

    monkeypatch.setattr(_pipe, "open_pipe", open_pipe)
    with ipc.connect(srv.address, timeout_s=10) as client:
        assert client.call("go", timeout_s=10) == {"method": "go", "params": None}
    assert time.monotonic() - start >= 0.3
    assert refused and set(refused) == {231}  # ERROR_PIPE_BUSY, tried again
    first.send(req(1, "go"))
    assert first.json()["id"] == 1


@WINDOWS
def test_a_client_gone_before_its_accept_costs_that_instance_and_the_server_serves_on(
        pipe_serving, monkeypatch, caplog):
    import _winapi

    from moxi.ipc import _pipe

    real = _pipe.server_instance
    made = []

    def server_instance(address, sddl, *, first):
        handle = real(address, sddl, first=first)
        made.append(first)
        if first:
            # A client opens the first instance and closes it before the server's loop
            # has asked for a client on it, so that wait fails.
            gone = _winapi.CreateFile(address, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
                                      0, _winapi.NULL, _winapi.OPEN_EXISTING, 0, _winapi.NULL)
            _winapi.CloseHandle(gone)
        return handle

    monkeypatch.setattr(_pipe, "server_instance", server_instance)
    caplog.set_level(logging.DEBUG, logger="moxi.ipc")
    srv = pipe_serving(echo)
    for i in range(2):
        raw = PipeRaw(srv.address)
        raw.send(req(i, "go"))
        assert raw.json()["id"] == i
        raw.close()
    assert srv.server.is_serving()
    # The spent first instance was replaced, then one more for each client served.
    assert made[:2] == [True, False]
    said = [(r.levelno, r.getMessage()) for r in caplog.records if r.name == "moxi.ipc"]
    assert any("went before it was accepted" in text for _, text in said), said
    assert not [text for level, text in said if level >= logging.ERROR]


@WINDOWS
def test_a_pipe_whose_list_doesnt_admit_this_user_refuses_connect(pipe):
    from moxi.ipc import _pipe

    # SYSTEM alone: this user's open is refused as another user's would be.
    instance = _pipe.server_instance(pipe, f"D:P(A;;FA;;;{_pipe.SYSTEM})", first=True)
    try:
        with pytest.raises(ipc.IpcError) as caught:
            ipc.connect(pipe, timeout_s=2)
    finally:
        import _winapi

        _winapi.CloseHandle(instance)
    assert type(caught.value) is ipc.IpcError
    assert pipe in str(caught.value) and "access denied" in str(caught.value)
