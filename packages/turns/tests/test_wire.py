"""The endpoint's wire: where it serves and what it leaves on disk, the session answer,
finding and sweeping, version 1's directories, watches, the stop handler and the `gone`
rule. Driven over `moxi.ipc` against the fake harness."""

from __future__ import annotations

import contextlib
import json
import os
import socket
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import moxi_turns as turns
from fake_harness import FakeHarness
from moxi import ipc
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import listeners, protocol
from moxi_turns import results as results
from moxi_turns.results import Passed, StopFacts

#: The tests that make a Unix socket with Python's own `socket`, which has none on Windows.
_POSIX_SOCKET = pytest.mark.skipif(sys.platform == "win32",
                                   reason="Python's socket has no AF_UNIX on Windows")


def runtime() -> Path:
    from moxi.paths import Layout

    return Layout("turns").runtime_dir()


@pytest.fixture
def connect():
    """`connect(ep)`: a client past `rpc.hello`, closed at the test's end."""
    clients = []

    def make(ep, *, hello=True):
        client = ipc.connect(ep.address, timeout_s=5)
        clients.append(client)
        if hello:
            client.hello((2, 2))
        return client

    yield make
    for client in clients:
        client.close()


def notes(client, count: int, timeout: float = PROC_WAIT_S) -> list[tuple[str, object]]:
    """The next `count` notifications on `client`."""
    out: list = []
    done = threading.Event()

    def read():
        for note in client.notifications():
            out.append(note)
            if len(out) == count:
                break
        done.set()

    threading.Thread(target=read, daemon=True).start()
    assert done.wait(timeout), f"only {out} of {count} notifications came"
    return out


def started(client, answer: dict) -> results.Started:
    """Wait until the delivery `answer` names has started: the answer comes before the
    worker hands the delivery to the harness."""
    got = client.call("wait", {"delivery": answer["delivery"], "until": "started",
                               "timeout_ms": 5000}, timeout_s=10)
    return results.from_wire(got["result"])


# -- where the endpoint serves, and what it leaves on disk ------------------------------

def test_the_dir_the_address_and_hello_json(make_endpoint):
    ep, fake = make_endpoint()
    assert ep.dir == runtime() / "v2" / f"fake-{ep.nonce}"
    assert ep.address == ipc.address("turns", f"fake-{ep.nonce}")
    if sys.platform != "win32":                 # Windows keeps no mode bits
        assert stat.S_IMODE(ep.dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(os.stat(ep.address).st_mode) == 0o600
    hello = json.loads(ep.hello_path.read_text())
    assert hello == {"address": ep.address, "protocol": 2, **ep.session()}
    assert hello["session_id"] == "s-1" and hello["pid"] == fake.pid
    assert hello["endpoint_pid"] == os.getpid()


def test_hello_json_follows_the_session_id(make_endpoint):
    ep, _ = make_endpoint()
    ep.ready("clear", "s-2")
    hello = protocol.read_hello(ep.dir)
    assert (hello["session_id"], hello["earlier"]) == ("s-2", ["s-1"])


def test_the_session_answer_names_the_harness_and_the_endpoint(make_endpoint, connect):
    ep, _ = make_endpoint(FakeHarness(pid=4242))
    session = connect(ep).call("session", {}, timeout_s=5)
    assert (session["pid"], session["endpoint_pid"]) == (4242, os.getpid())
    assert session["harness"] == "fake" and session["nonce"] == ep.nonce
    assert session["session_id"] == "s-1" and "trouble" not in session


def test_the_hello_offers_the_sessions_capabilities_in_the_contracts_order(
        make_endpoint, connect):
    # A name the contract does not have is never offered.
    ep, _ = make_endpoint(FakeHarness(can=("steer", "start", "deliver", "hold")))
    client = connect(ep, hello=False)
    assert client.hello((2, 2)).capabilities == frozenset({"deliver", "steer"})
    assert ep.capabilities == ("deliver", "steer")


def test_stop_takes_the_dir_the_socket_and_its_lock(make_endpoint):
    ep, _ = make_endpoint()
    ep.stop("the test stopped it")
    assert not ep.dir.exists()
    assert not os.path.lexists(ep.address)
    assert not os.path.lexists(ep.address + ".lock")
    with pytest.raises(ipc.NotServing):
        ipc.connect(ep.address, timeout_s=1)


@_POSIX_SOCKET
def test_framing_is_moxi_ipcs(make_endpoint, connect):
    ep, _ = make_endpoint()
    # A version 1 line gets no version 1 answer: nothing at a version 2 address speaks it.
    with socket.socket(socket.AF_UNIX) as raw:
        raw.settimeout(5)
        raw.connect(ep.address)
        raw.sendall(json.dumps(protocol.V1_HELLO).encode() + b"\n")
        answer = json.loads(raw.makefile("rb").readline())
    assert answer["jsonrpc"] == "2.0" and answer["error"]["code"] in (-32600, -32002)
    assert "v" not in answer
    client = connect(ep, hello=False)
    with pytest.raises(ipc.RpcError) as caught:
        client.call("facts", {}, timeout_s=5)
    assert caught.value.code == -32002
    client = connect(ep)
    with pytest.raises(ipc.RpcError) as caught:
        client.call("deliver", ["x"], timeout_s=5)
    assert caught.value.code == -32602


def test_a_by_or_senders_of_the_wrong_shape_is_invalid(make_endpoint, connect):
    ep, _ = make_endpoint()
    client = connect(ep)
    for method, params in (("deliver", {"text": "x", "by": 3}),
                           ("deliver", {"text": "x", "senders": "ann"}),
                           ("steer", {"text": "x", "senders": ["ann", ""]})):
        with pytest.raises(ipc.RpcError) as caught:
            client.call(method, params, timeout_s=5)
        assert caught.value.code == -32602


@_POSIX_SOCKET
def test_probe(turns_env):
    # The hosts' internal legs still judge their own sockets by a probe.
    assert protocol.probe(turns_env / "nothing")[0] == protocol.STALE


# -- version 1's scan never reaches a version 2 endpoint --------------------------------

def _v1_scan(root: Path) -> list[Path]:
    """Version 1's finder, as the 0.1 library runs it: every directory directly under
    the runtime directory with a readable `hello.json`, a hello on its `sock`, and on a
    refused or missing socket a sweep of its files and the directory. Returns the
    directories whose hello answered."""
    found = []
    for endpoint_dir in root.iterdir():
        try:
            hello = json.loads((endpoint_dir / "hello.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(hello, dict):
            continue
        if protocol.v1_hello(endpoint_dir, 1.0) is not None:
            found.append(endpoint_dir)
            continue
        verdict, _ = protocol.probe(endpoint_dir / "sock")
        if verdict == protocol.STALE:
            for name in ("hello.json", "sock", "mod.sock", ".hello.json.tmp",
                         "instructions.md"):
                with contextlib.suppress(OSError):
                    (endpoint_dir / name).unlink()
            with contextlib.suppress(OSError):
                endpoint_dir.rmdir()
    return found


def _dead_v2(name: str = "fake-dead") -> tuple[Path, str]:
    """A version 2 directory left by an endpoint that died: its `hello.json`, a socket
    file nothing listens on (none on Windows, where the address is a pipe), and no lock
    holder."""
    endpoint_dir = runtime() / "v2" / name
    endpoint_dir.mkdir(parents=True, mode=0o700)
    address = ipc.address("turns", name)
    if sys.platform != "win32":
        with socket.socket(socket.AF_UNIX) as s:
            s.bind(address)
    (endpoint_dir / "hello.json").write_text(json.dumps(
        {"address": address, "protocol": 2, "session_id": "s-dead", "pid": 1}))
    return endpoint_dir, address


@_POSIX_SOCKET
def test_version_1s_scan_finds_and_removes_nothing_of_version_2(make_endpoint):
    ep, _ = make_endpoint()
    dead, dead_address = _dead_v2()
    before = sorted(p for p in runtime().rglob("*"))
    assert _v1_scan(runtime()) == []
    assert sorted(p for p in runtime().rglob("*")) == before
    assert protocol.v1_endpoint_dirs(runtime()) == []
    assert protocol.read_hello(ep.dir)["session_id"] == "s-1"
    assert os.path.lexists(dead_address)


# -- sweeping a version 2 directory -----------------------------------------------------

@_POSIX_SOCKET
def test_a_dead_dir_goes_on_sweeps_word(turns_env):
    dead, address = _dead_v2()
    with pytest.raises(ipc.NotServing):
        ipc.connect(address, timeout_s=1)
    assert protocol.sweep(dead, address) == "removed"
    assert not dead.exists() and not os.path.lexists(address)
    assert not os.path.lexists(address + ".lock")


@_POSIX_SOCKET
def test_a_dir_whose_socket_is_gone_goes_too(turns_env):
    dead, address = _dead_v2("fake-nosock")
    os.unlink(address)
    assert protocol.sweep(dead, address) == "absent"
    assert not dead.exists()


def test_a_live_endpoint_is_never_swept(make_endpoint, connect):
    ep, _ = make_endpoint()
    assert protocol.sweep(ep.dir, ep.address) == "live"
    assert protocol.read_hello(ep.dir) is not None
    # Asked by a connect, which waits its turn: while a Windows pipe has no free instance,
    # a look at its name finds nothing.
    connect(ep)


@_POSIX_SOCKET
def test_a_refused_connect_with_the_lock_held_removes_nothing(turns_env):
    # A server that holds its lock but refuses connects (its backlog, a slow start)
    # is live: the connect probe never decides.
    dead, address = _dead_v2("fake-held")
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import sys\nfrom moxi import files\n"
         "with files.lock(sys.argv[1], timeout_s=5):\n"
         "    print('held', flush=True)\n    sys.stdin.read()\n", address + ".lock"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        with pytest.raises(ipc.NotServing):
            ipc.connect(address, timeout_s=1)
        assert protocol.sweep(dead, address) == "live"
        assert (dead / "hello.json").exists() and os.path.lexists(address)
    finally:
        holder.stdin.close()
        holder.wait(PROC_WAIT_S)


@pytest.fixture
def long_root(turns_env, monkeypatch):
    """A runtime root too long for an endpoint's internal sockets, whose short path is
    the test's own, never /tmp itself."""
    from moxi import paths

    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(turns_env / ("r" * 60) / ("u" * 60)))
    short_root = turns_env / "s"
    short_root.mkdir()
    monkeypatch.setattr(paths, "_SHORT_ROOT", str(short_root))
    return short_root


def _plant_moved(endpoint_dir: Path) -> list[str]:
    """A socket file at each internal socket's short path, as a crashed endpoint leaves
    them."""
    planted = []
    for name in protocol.INTERNAL_SOCKS:
        path = protocol.endpoint_socket(endpoint_dir, name)
        assert Path(path).parent != endpoint_dir
        with socket.socket(socket.AF_UNIX) as s:
            s.bind(path)
        planted.append(path)
    return planted


@pytest.mark.skipif(sys.platform == "win32", reason="no Unix socket paths on Windows")
def test_a_dead_endpoints_moved_sockets_go_with_its_dir(long_root):
    dead, address = _dead_v2("fake-moved")
    planted = _plant_moved(dead)
    assert turns.sessions() == []                     # the list sweeps it
    assert not dead.exists()
    assert [p for p in planted if os.path.lexists(p)] == []


@pytest.mark.skipif(sys.platform == "win32", reason="no Unix socket paths on Windows")
def test_the_sweep_leaves_a_moved_path_that_is_not_a_socket(long_root):
    dead, address = _dead_v2("fake-notsock")
    path = protocol.endpoint_socket(dead, protocol.MOD_SOCK)
    Path(path).write_text("not a socket")
    assert protocol.sweep(dead, address) == "removed"
    assert Path(path).read_text() == "not a socket"


@pytest.mark.skipif(sys.platform == "win32", reason="no Unix socket paths on Windows")
def test_a_live_endpoints_moved_sockets_are_never_swept(long_root, make_endpoint):
    ep, _ = make_endpoint()
    planted = _plant_moved(ep.dir)
    assert protocol.sweep(ep.dir, ep.address) == "live"
    assert all(os.path.lexists(p) for p in planted)
    for p in planted:
        os.unlink(p)


@pytest.mark.skipif(sys.platform == "win32", reason="no Unix socket paths on Windows")
def test_a_short_root_keeps_every_internal_socket_in_the_dir(
        turns_env, short_runtime):
    dead, address = _dead_v2("fake-short")
    for name in protocol.INTERNAL_SOCKS:
        assert protocol.endpoint_socket(dead, name) == str(dead / name)


@pytest.mark.skipif(sys.platform != "win32", reason="a pipe's lock files are Windows' alone")
def test_an_older_turns_dead_endpoint_goes_with_both_its_pipe_lock_files(turns_env):
    """A dead endpoint an older turns left on Windows has a `hello.json`, no life lock
    file, and the free lock files of its pipe and of its `-hooks` pipe. The list sweeps
    the folder and both lock files."""
    from moxi_turns.codex_hooks import HOOKS_SUFFIX

    dead, address = _dead_v2("fake-older")
    locks = [ipc.lock_path(address),
             ipc.lock_path(ipc.address("turns", "fake-older" + HOOKS_SUFFIX))]
    for lock in locks:
        Path(lock).write_text("")
    assert not os.path.lexists(protocol.life_lock(dead))
    assert turns.sessions() == []
    assert not dead.exists()
    assert [lock for lock in locks if os.path.lexists(lock)] == []


def test_a_starting_dir_has_no_hello_and_is_listed_as_such(turns_env):
    starting = runtime() / "v2" / "fake-starting"
    starting.mkdir(parents=True)
    assert protocol.v2_endpoint_dirs(runtime()) == [starting]
    assert protocol.read_hello(starting) is None


#: A process whose endpoint has made its directory, with a file of its own in it, and
#: never opens: it prints the directory and waits for its stdin to close.
_PREPARED = ("import sys\nsys.path.insert(0, sys.argv[1])\n"
             "from fake_harness import FakeHarness\n"
             "from moxi_turns import listeners\n"
             "from moxi_turns.endpoint import Endpoint\n"
             "ep = Endpoint(FakeHarness(), registry=listeners.Registry()).prepare()\n"
             "(ep.dir / 'claude-settings.json').write_text('{}')\n"
             "print(ep.dir, flush=True)\nsys.stdin.read()\n")


def test_a_dir_left_with_no_hello_goes_once_its_endpoint_is_gone(turns_env):
    child = subprocess.Popen([sys.executable, "-c", _PREPARED, str(Path(__file__).parent)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        left = Path(child.stdout.readline().strip())
        assert left.is_dir()
        assert turns.sessions() == []
        assert (left / "claude-settings.json").exists()        # starting: left alone
    finally:
        child.kill()
        child.wait(PROC_WAIT_S)
        child.stdin.close()
        child.stdout.close()
    # A venv's python.exe on Windows starts the real Python as a child of its own, which
    # can hold the life lock a moment longer than the process killed here.
    deadline = time.monotonic() + PROC_WAIT_S
    while True:
        assert turns.sessions() == []
        if sys.platform != "win32" or not left.exists():
            break
        assert time.monotonic() < deadline, f"{left} was never swept"
        time.sleep(0.05)
    assert not left.exists()
    assert list((runtime() / "v2").iterdir()) == []


# -- version 1 directories --------------------------------------------------------------

class V1Endpoint:
    """A version 1 endpoint's directory and socket, answering version 1's hello."""

    def __init__(self, endpoint_dir: Path, session_id: str):
        endpoint_dir.mkdir(parents=True)
        self.dir = endpoint_dir
        self.hello = {"harness": "claude", "pid": 4242, "session_id": session_id,
                      "earlier": [], "protocol": [1]}
        (endpoint_dir / "hello.json").write_text(json.dumps(self.hello))
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(endpoint_dir / "sock"))
        self.server.listen(4)
        self.lines: list[dict] = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn, conn.makefile("rwb") as f:
                line = f.readline()
                if not line:
                    continue
                frame = json.loads(line)
                self.lines.append(frame)
                f.write(json.dumps({"v": 1, "id": frame.get("id"), "ok": True,
                                    "hello": self.hello}).encode() + b"\n")
                f.flush()

    def close(self):
        # shutdown() first: close() alone leaves the thread in accept() holding it open.
        with contextlib.suppress(OSError):
            self.server.shutdown(socket.SHUT_RDWR)
        self.server.close()


@_POSIX_SOCKET
def test_a_live_version_1_endpoint_answers_version_1s_hello(turns_env):
    v1 = V1Endpoint(runtime() / "claude-old", "s-old")
    try:
        before = sorted(os.listdir(v1.dir))
        assert protocol.v1_endpoint_dirs(runtime()) == [v1.dir]
        assert protocol.v1_hello(v1.dir)["session_id"] == "s-old"
        assert v1.lines == [protocol.V1_HELLO]
        assert sorted(os.listdir(v1.dir)) == before
    finally:
        v1.close()


@_POSIX_SOCKET
def test_a_dead_version_1_dir_reads_as_no_answer_and_stays(turns_env):
    v1 = V1Endpoint(runtime() / "claude-gone", "s-gone")
    v1.close()                                   # its socket file stays, nothing listens
    before = sorted(os.listdir(v1.dir))
    assert protocol.v1_hello(v1.dir, 0.5) is None
    assert sorted(os.listdir(v1.dir)) == before
    assert protocol.v1_endpoint_dirs(runtime()) == [v1.dir]


# -- watches ----------------------------------------------------------------------------

def test_a_watch_gets_its_facts_then_every_notification_in_order(make_endpoint, connect):
    ep, fake = make_endpoint()
    watch = connect(ep)
    first = results.from_wire(watch.call("watch", {}, timeout_s=5)["facts"])
    assert (first.turn_number, first.turn_open, first.turn) == (0, False, None)
    client = connect(ep)
    ep.ready("startup", "s-1")
    opened = client.call("deliver", {"text": "one", "ref": "r1"}, timeout_s=5)
    started(client, opened)
    steered = client.call("steer", {"text": "two", "ref": "r2"}, timeout_s=5)
    started(client, steered)
    fake.end_turn("answer")
    fake.start_turn()                             # the person's own turn
    fake.end_turn("aborted")
    got = notes(watch, 6)
    one = results.DeliveryRef(opened["delivery"], "r1", "opened")
    two = results.DeliveryRef(steered["delivery"], "r2", "steered")
    assert [results.from_notification(m, p) for m, p in got] == [
        results.Ready("startup", "s-1"),
        results.TurnStarted("t1", "s-1", 1, (one,)),
        results.TurnSteered("t1", "s-1", results.DeliveryRef(steered["delivery"], "r2")),
        results.TurnEnded("t1", "s-1", 1, "answer", (one, two)),
        results.TurnStarted("t2", "s-1", 2, ()),
        results.TurnEnded("t2", "s-1", 2, "aborted", ()),
    ]


def test_a_watch_ends_with_session_gone(make_endpoint, connect):
    ep, _ = make_endpoint()
    watch = connect(ep)
    watch.call("watch", {}, timeout_s=5)
    threading.Timer(0.1, ep.stop, args=("the session ended",)).start()
    assert list(watch.notifications()) == [("session.gone", {"reason": "the session ended"})]


def test_facts_name_the_open_turn_and_the_last_ready(make_endpoint, connect):
    ep, fake = make_endpoint()
    client = connect(ep)
    facts = results.from_wire(client.call("facts", {}, timeout_s=5))
    assert facts.ready is None and facts.turn is None
    ep.ready("resume", "s-1")
    before = time.time()
    d = client.call("deliver", {"text": "x", "ref": "r1"}, timeout_s=5)
    started(client, d)
    facts = results.from_wire(client.call("facts", {}, timeout_s=5))
    assert facts.turn_open and facts.turn_number == 1
    assert facts.turn.opening == results.DeliveryRef(d["delivery"], "r1")
    assert facts.turn.turn_id == "t1" and facts.turn.command is None
    assert before - 1 <= facts.turn.started_at <= time.time()
    assert (facts.ready.source, facts.ready.session_id) == ("resume", "s-1")
    assert facts.ready.at is not None
    fake.end_turn()
    assert results.from_wire(client.call("facts", {}, timeout_s=5)).turn is None


def test_a_held_turn_reads_no_turn_until_its_tie(make_endpoint, connect):
    ep, fake = make_endpoint(FakeHarness(auto=False))
    client = connect(ep)
    d = client.call("deliver", {"text": "x", "ref": "r9"}, timeout_s=5)
    ep.turn_started("t1", held=True)
    facts = results.from_wire(client.call("facts", {}, timeout_s=5))
    assert facts.turn_open and facts.turn is None
    ep.turn_tied("t1", d["delivery"])
    facts = results.from_wire(client.call("facts", {}, timeout_s=5))
    assert facts.turn.opening == results.DeliveryRef(d["delivery"], "r9")


def test_every_delivery_value_names_its_delivery_and_its_ref(make_endpoint, connect):
    ep, fake = make_endpoint()
    client = connect(ep)
    d = client.call("deliver", {"text": "x", "ref": "r1"}, timeout_s=5)
    assert started(client, d) == results.Started("t1", d["delivery"], "r1")
    by_ref = client.call("wait", {"ref": "r1", "until": "ended", "timeout_ms": 0},
                         timeout_s=5)
    assert by_ref == {"delivery": d["delivery"], "pending": True}
    fake.end_turn()
    ended = client.call("wait", {"ref": "r1", "until": "ended", "timeout_ms": 1000},
                        timeout_s=5)
    assert ended["delivery"] == d["delivery"]
    assert results.from_wire(ended["result"]) == results.Ended("t1", "answer", d["delivery"], "r1")
    idle = client.call("steer", {"text": "y", "ref": "r2"}, timeout_s=5)
    assert results.from_wire(idle["result"]) == results.Refused("idle", idle["delivery"], "r2")


# -- the stop handler -------------------------------------------------------------------

def test_the_stop_handler_answers_each_stop_on_its_connection(make_endpoint, connect):
    ep, _ = make_endpoint()
    handler = connect(ep)
    assert handler.call("stops.handle", {}, timeout_s=5) == {}
    answers: list = []
    asked = threading.Thread(target=lambda: answers.append(
        ep.on_stop(StopFacts("t1", "s-1", stop_hook_active=False, task_types=("shell",), crons=0))))
    asked.start()
    [(method, params)] = notes(handler, 1)
    assert method == "stop.asked"
    assert results.from_wire(params["facts"]) == StopFacts("t1", "s-1", stop_hook_active=False, task_types=("shell",), crons=0)
    assert handler.call("stops.answer", {"ask": params["ask"], "reason": "keep going"},
                        timeout_s=5) == {"taken": True}
    asked.join(5)
    assert answers == ["keep going"]
    assert handler.call("stops.answer", {"ask": params["ask"], "reason": None},
                        timeout_s=5) == {"taken": False}
    assert handler.call("stops.answer", {"ask": 999, "reason": None},
                        timeout_s=5) == {"taken": False}


def test_a_late_answer_is_not_taken_and_a_closed_handler_frees_the_slot(
        make_endpoint, connect):
    ep, _ = make_endpoint()
    ep.stop_wait_s = 0.2
    handler = connect(ep)
    handler.call("stops.handle", {}, timeout_s=5)
    assert ep.on_stop(StopFacts()) is None               # nobody answered in time
    [(_, params)] = notes(handler, 1)
    assert handler.call("stops.answer", {"ask": params["ask"], "reason": "late"},
                        timeout_s=5) == {"taken": False}
    other = connect(ep)
    with pytest.raises(ipc.RpcError) as caught:
        other.call("stops.handle", {}, timeout_s=5)
    assert caught.value.code == results.ERROR_STOP_HANDLER_TAKEN
    handler.close()
    deadline = time.monotonic() + PROC_WAIT_S
    while True:
        try:
            assert other.call("stops.handle", {}, timeout_s=5) == {}
            break
        except ipc.RpcError:
            assert time.monotonic() < deadline
            time.sleep(0.05)


# -- the gone rule ----------------------------------------------------------------------

class ExitPasses(FakeHarness):
    """Claude Code's way with `/exit`: the gate lets it through and the endpoint answers
    `passed`, while the harness process may stay up (its exit dialog)."""

    def run_command(self, request):
        if request.name == "exit" and self.endpoint.command_entering(request.id) is None:
            self.endpoint.command_settled(request.id, Passed())
            return
        super().run_command(request)


def test_an_exit_that_passes_leaves_the_endpoint_answering(make_endpoint, connect):
    released = threading.Event()
    gone_called = threading.Event()

    def on_gone(event):
        gone_called.set()
        released.wait(10)

    registry = listeners.Registry((listeners.Listener(
        "test", frozenset({"gone"}), "test:on_gone", _fn=on_gone),))
    env = dict(os.environ, MOXI_TURNS_COMMANDS="exit")
    ep, _ = make_endpoint(ExitPasses(), registry=registry, env=env)
    ep.listen_wait_s = 10
    watch = connect(ep)
    watch.call("watch", {}, timeout_s=5)
    client = connect(ep)
    result = client.call("command", {"name": "exit"}, timeout_s=5)
    assert results.from_wire(result["result"]) == Passed()
    # The harness is still up: every method answers.
    assert results.from_wire(client.call("facts", {}, timeout_s=5)).session_id == "s-1"
    assert results.from_wire(client.call("agents", {}, timeout_s=5)).complete is True
    assert "facts" in connect(ep).call("watch", {}, timeout_s=5)
    assert client.call("session", {}, timeout_s=5)["nonce"] == ep.nonce
    # The endpoint's own end: from then on each method answers `gone`.
    stopping = threading.Thread(target=ep.stop, args=("the harness process exited",))
    stopping.start()
    try:
        assert gone_called.wait(5)
        for method in ("session", "facts", "agents", "watch"):
            with pytest.raises(ipc.RpcError) as caught:
                client.call(method, {}, timeout_s=5)
            assert caught.value.code == results.ERROR_GONE
    finally:
        released.set()
        stopping.join(10)
    assert list(watch.notifications()) == [
        ("session.gone", {"reason": "the harness process exited"})]


# -- the doctor's rows and the announcement ---------------------------------------------

def test_the_announcement_loads_with_interface_2():
    from moxi import modules

    modules.reset()
    found = modules.load("turns", interface=2)
    assert found.state == modules.PRESENT, found.reason
    assert found.api is turns and found.settings == "settings.toml"
