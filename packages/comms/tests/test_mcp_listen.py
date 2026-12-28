"""The port of comms' tools: the socket the supervisor holds (systemd's `LISTEN_FDS`,
launchd's `Listeners` key through a fake `launch_activate_socket`), else the daemon's own
bind; port-taken only on a live listener, `bind-failed` after the retries, no false
port-taken, the settle before any bind is answered, the stop order, the doctor's rows and
the idle cost. Loopback on ephemeral ports only; never the real `[mcp] port`, user
manager or launchd."""

from __future__ import annotations

import asyncio
import errno
import functools
import http.client
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from moxi_dev.testing import PROC_WAIT_S, timed_slack
from conftest import write_config
from test_mcp_endpoint import (  # noqa: F401  (fixtures)
    INITIALIZE,
    endpoint,
    post,
    result_of,
    rows,
    serving,
    sessions,
    view,
)

from moxi_comms import checks
from moxi_comms.client import DaemonClient
from moxi_comms.mcp import listen
from moxi_comms.paths import daemon_socket

LINUX = sys.platform.startswith("linux")
#: The real read of comms' socket unit, kept before the rig's stub replaces it.
REAL_UNIT_READ = listen.socket_unit_state
#: Where the tests put a passed descriptor, as systemd puts its first at 3.
FIRST = 200


def listener(port: int = 0) -> socket.socket:
    """A listening socket on 127.0.0.1, as the supervisor would hold one."""
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    sock.listen(16)
    return sock


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def blocker() -> socket.socket:
    """A socket bound to a port but not listening, without `SO_REUSEADDR`: a bind beside
    it fails, and a connect to it is refused."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    return sock


#: Why a test of a passed socket skips on Windows.
DESCRIPTORS = ("Windows: a socket there is a handle, not a file descriptor, so no supervisor "
               "passes one by number as systemd and launchd do")


@pytest.fixture
def passed(monkeypatch):
    """Put sockets where systemd would pass them, and give the environment that names
    them to this process."""
    if sys.platform == "win32":
        pytest.skip(DESCRIPTORS)
    placed: list[int] = []
    monkeypatch.setattr(listen, "_FIRST_FD", FIRST)

    def place(*socks: socket.socket) -> dict:
        for k, sock in enumerate(socks):
            os.dup2(sock.fileno(), FIRST + k)
            placed.append(FIRST + k)
        return {"LISTEN_PID": str(os.getpid()), "LISTEN_FDS": str(len(socks)),
                "LISTEN_FDNAMES": ":".join("moxi-comms-daemon.socket" for _ in socks),
                "OTHER": "kept"}

    yield place
    for fd in placed:
        try:
            os.close(fd)
        except OSError:
            pass


def fake_launchd(table: dict):
    """A fake `launch_activate_socket`: `table` maps a key to its descriptors, or to an
    errno; a key not in it is ENOENT."""
    asked = []

    def activate(key):
        asked.append(key)
        found = table.get(key, errno.ENOENT)
        return (found, []) if isinstance(found, int) else (0, list(found))

    activate.asked = asked
    return activate


class Clock:
    """A clock that `sleep` moves."""

    def __init__(self):
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def ask_daemon(method: str, params=None):
    client = DaemonClient(daemon_socket()).connect()
    try:
        return client.call(method, params or {})
    finally:
        client.close()


# ==================================================================== the bind

def test_the_own_bind_is_loopback_non_blocking_and_reuses_addresses():
    sock = listen.bind(0)
    try:
        assert sock.getsockname()[0] == "127.0.0.1"
        assert sock.getblocking() is False
        if os.name != "nt":
            assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR)
    finally:
        sock.close()


def _time_wait_on(port: int) -> bool:
    want = f"0100007F:{port:04X}"
    with open("/proc/net/tcp") as fh:
        return any(line.split()[1] == want and line.split()[3] == "06"
                   for line in fh.read().splitlines()[1:])


@pytest.mark.skipif(not LINUX, reason="reads the kernel's TCP table for TIME_WAIT")
def test_time_wait_sockets_left_by_an_earlier_listener_dont_refuse_the_bind():
    first = listen.bind(0)
    first.setblocking(True)  # noqa: FBT003 -- socket API requires a positional boolean
    port = first.getsockname()[1]
    client = socket.create_connection(("127.0.0.1", port))
    conn, _ = first.accept()
    conn.close()                                       # the server closes first
    client.recv(1)
    client.close()
    first.close()
    assert _time_wait_on(port)
    again = listen.take(port)
    try:
        assert again.why is None and again.sock.getsockname()[1] == port
    finally:
        again.sock.close()


# ==================================================================== a failed bind

def test_a_live_listener_on_the_port_is_port_taken_with_its_uid(unit_read):
    unit_read.state = "missing"
    with listener() as holder:
        port = holder.getsockname()[1]
        clock = Clock()
        got = listen.take(port, env={}, sleep=clock.sleep, clock=clock)
    assert got.sock is None and got.why == "port-taken"
    assert clock.slept == [] and unit_read.asked == 1
    assert f"127.0.0.1:{port}" in got.detail
    if LINUX:
        assert got.holder_uid == os.getuid()
        assert f"uid {os.getuid()}" in got.detail


def test_a_port_bound_but_not_listening_retries_every_half_second_for_five_seconds():
    with blocker() as held:
        port = held.getsockname()[1]
        clock = Clock()
        got = listen.take(port, env={}, sleep=clock.sleep, clock=clock)
    assert got.sock is None and got.why == "bind-failed"
    assert clock.slept == [0.5] * 10 and clock.now == 105.0
    assert f"127.0.0.1:{port}" in got.detail and got.holder_uid is None


def test_a_listener_that_appears_while_the_binds_retry_is_port_taken(unit_read):
    unit_read.state = "inactive"
    held = blocker()
    port = held.getsockname()[1]
    clock = Clock()
    late = []

    def sleep(seconds):
        clock.sleep(seconds)
        if len(clock.slept) == 2:
            held.close()
            late.append(socket.socket())
            late[0].bind(("127.0.0.1", port))
            late[0].listen(1)

    try:
        got = listen.take(port, env={}, sleep=sleep, clock=clock)
    finally:
        held.close()
        for s in late:
            s.close()
    assert got.why == "port-taken" and len(clock.slept) == 2
    assert unit_read.asked == 1                     # read once, before the first connect


def test_a_port_freed_while_the_binds_retry_is_bound():
    held = blocker()
    port = held.getsockname()[1]
    clock = Clock()

    def sleep(seconds):
        clock.sleep(seconds)
        held.close()

    got = listen.take(port, env={}, sleep=sleep, clock=clock)
    try:
        assert got.why is None and got.sock.getsockname()[1] == port
        assert not got.inherited and clock.slept == [0.5]
    finally:
        got.sock.close()


def test_a_bind_that_succeeds_reads_no_unit(unit_read):
    got = listen.take(0, env={})
    try:
        assert got.why is None and unit_read.asked == 0
    finally:
        got.sock.close()


def test_an_active_socket_unit_is_supervised_and_nothing_connects(unit_read, monkeypatch):
    unit_read.state = "active"
    probed = []
    monkeypatch.setattr(listen, "answers", lambda *a, **k: probed.append(a) or True)
    with listener() as unit:
        unit.setblocking(False)  # noqa: FBT003 -- socket API requires a positional boolean
        port = unit.getsockname()[1]
        clock = Clock()
        got = listen.take(port, env={}, sleep=clock.sleep, clock=clock)
        # Nothing connected to the unit's socket: a connect would start its service.
        with pytest.raises(BlockingIOError):
            unit.accept()
    assert got.sock is None and got.why == "supervised" and got.holder_uid is None
    assert probed == [] and clock.slept == [] and unit_read.asked == 1
    assert f"127.0.0.1:{port}" in got.detail and "moxi install comms" in got.detail
    # The port may have moved by an ordinary `moxi config set`, not only by hand.
    assert "changed since the unit was written" in got.detail
    assert "config set doesn't move the unit" in got.detail and got.unit == "active"


def test_a_listener_with_the_unit_unread_and_this_users_uid_is_bind_failed(unit_read):
    unit_read.state = "unknown"
    with listener() as holder:
        port = holder.getsockname()[1]
        clock = Clock()
        got = listen.take(port, env={}, sleep=clock.sleep, clock=clock)
    assert got.sock is None and got.why == "bind-failed" and clock.slept == []
    assert "whether it is comms' own socket unit couldn't be read" in got.detail
    assert f"127.0.0.1:{port}" in got.detail


def test_a_listener_of_this_user_with_no_reach_to_the_user_manager_is_bind_failed(
        unit_read, monkeypatch):
    # A daemon run by hand from cron, `env -i` or a system service reads `nobackend`,
    # though the user manager may hold comms' socket: no read was made.
    unit_read.state = "nobackend"
    probed = []
    real_answers = listen.answers
    monkeypatch.setattr(listen, "answers",
                        lambda *a, **k: probed.append(a) or real_answers(*a, **k))
    with listener() as holder:
        port = holder.getsockname()[1]
        clock = Clock()
        got = listen.take(port, env={}, sleep=clock.sleep, clock=clock)
    assert got.sock is None and got.why == "bind-failed" and clock.slept == []
    assert "whether it is comms' own socket unit couldn't be read" in got.detail
    assert len(probed) == 1 and unit_read.asked == 1
    if LINUX:
        assert got.holder_uid == os.getuid()
    assert "nobackend" not in listen.NOT_HOLDING


def test_a_listener_of_another_user_is_port_taken_with_the_unit_unread(unit_read,
                                                                        monkeypatch):
    unit_read.state = "unknown"
    other = (os.getuid() + 1) if hasattr(os, "getuid") else 1
    monkeypatch.setattr(listen, "holder_uid", lambda port, *a: other)
    monkeypatch.setattr(listen, "_another_user", lambda uid: uid == other)
    with listener() as holder:
        got = listen.take(holder.getsockname()[1], env={})
    assert got.why == "port-taken" and got.holder_uid == other
    assert f"uid {other}" in got.detail


@pytest.mark.parametrize("state", sorted(listen.NOT_HOLDING))
def test_each_state_that_shows_the_unit_not_holding_lets_a_listener_be_port_taken(
        unit_read, state):
    unit_read.state = state
    with listener() as holder:
        got = listen.take(holder.getsockname()[1], env={})
    assert got.why == "port-taken"


def row(name, kind, state):
    return SimpleNamespace(module="comms", name=name, kind=kind, state=state)


def test_the_unit_read_is_the_daemons_socket_row():
    asked = []

    def status(module):
        asked.append(module)
        return [row("daemon", "daemon", "inactive"), row("daemon", "socket", "active")]

    assert REAL_UNIT_READ(status=status) == "active"
    assert asked == ["comms"]
    assert REAL_UNIT_READ(status=lambda m: [row("daemon", "daemon", "active")]) == "unknown"
    assert REAL_UNIT_READ(status=lambda m: [row("daemon", "socket", "missing")]) == "missing"


def test_a_unit_read_that_raises_or_hangs_is_unknown():
    def raises(module):
        raise RuntimeError("systemctl failed")

    assert REAL_UNIT_READ(status=raises) == "unknown"
    release = threading.Event()

    def hangs(module):
        release.wait(10)
        return [row("daemon", "socket", "active")]

    began = time.monotonic()
    try:
        assert REAL_UNIT_READ(0.2, status=hangs) == "unknown"
        assert time.monotonic() - began < 2.0
    finally:
        release.set()


def test_the_holders_uid_is_read_from_the_kernels_table(tmp_path):
    table = tmp_path / "tcp"
    head = ("  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt"
            "   uid  timeout inode\n")
    table.write_text(
        head
        + "   0: 0100007F:2104 00000000:0000 06 00000000:00000000 00:00000000 00000000"
          "  1000        0 1 1\n"
        + "   1: 0200007F:2102 00000000:0000 0A 00000000:00000000 00:00000000 00000000"
          "  1001        0 2 1\n"
        + "   2: 00000000:2102 00000000:0000 0A 00000000:00000000 00:00000000 00000000"
          "  1002        0 3 1\n")
    assert listen.holder_uid(0x2102, [str(table)]) == 1002
    assert listen.holder_uid(0x2104, [str(table)]) is None      # TIME_WAIT, not a listener
    assert listen.holder_uid(0x2102, [str(tmp_path / "none")]) is None


# ==================================================================== inherited

def test_systemds_socket_is_taken_and_its_variables_removed(passed):
    with listener() as unit:
        env = passed(unit)
        sock = listen.inherited(env=env, platform="linux")
        try:
            assert sock.getsockname() == unit.getsockname()
            assert sock.getblocking() is False and not sock.get_inheritable()
        finally:
            sock.close()
    assert env == {"OTHER": "kept"}


def test_systemds_variables_for_another_process_pass_nothing_and_are_removed(passed):
    with listener() as unit:
        env = passed(unit)
        env["LISTEN_PID"] = str(os.getpid() + 1)
        assert listen.inherited(env=env, platform="linux") is None
    assert env == {"OTHER": "kept"}


def test_take_serves_an_inherited_socket_on_another_port_than_the_setting(passed):
    with listener() as unit:
        other = free_port()
        got = listen.take(other, env=passed(unit), platform="linux")
        try:
            assert got.why is None and got.inherited
            assert got.sock.getsockname()[1] == unit.getsockname()[1] != other
            assert "supervisor" in got.detail
        finally:
            got.sock.close()


@pytest.mark.parametrize("kind", ["udp", "not-listening", "two"])
def test_a_passed_socket_that_isnt_one_loopback_listener_is_failed(passed, kind):
    socks = {"udp": lambda: [socket.socket(socket.AF_INET, socket.SOCK_DGRAM)],
             "not-listening": lambda: [blocker()],
             "two": lambda: [listener(), listener()]}[kind]()
    if kind == "udp":
        socks[0].bind(("127.0.0.1", 0))
    try:
        got = listen.take(1, env=passed(*socks), platform="linux")
    finally:
        for s in socks:
            s.close()
    assert got.sock is None and got.why == "failed" and "supervisor" in got.detail
    for k in range(len(socks)):
        with pytest.raises(OSError):
            os.fstat(FIRST + k)                        # every passed descriptor closed


@pytest.mark.skipif(sys.platform == "win32", reason=DESCRIPTORS)
def test_launchds_listeners_key_is_taken_on_macos():
    with listener() as job:
        fd = os.dup(job.fileno())
        activate = fake_launchd({"Listeners": [fd]})
        got = listen.take(1, env={}, activate=activate, platform="darwin")
        try:
            assert got.inherited and got.sock.getsockname() == job.getsockname()
            assert activate.asked == ["Listeners"]
        finally:
            got.sock.close()


@pytest.mark.parametrize("code", [errno.ESRCH, errno.ENOENT])
def test_a_process_launchd_didnt_start_binds_its_own(code):
    activate = fake_launchd({"Listeners": code})
    got = listen.take(0, env={}, activate=activate, platform="darwin")
    try:
        assert got.why is None and not got.inherited
    finally:
        got.sock.close()


def test_a_launchd_socket_that_cant_be_taken_is_failed():
    activate = fake_launchd({"Listeners": errno.EALREADY})
    got = listen.take(0, env={}, activate=activate, platform="darwin")
    assert got.why == "failed" and "Listeners" in got.detail


def test_launchd_is_never_asked_off_macos():
    activate = fake_launchd({})
    got = listen.take(0, env={}, activate=activate, platform="linux")
    got.sock.close()
    assert activate.asked == []


def test_the_listen_module_imports_no_mcp_library():
    out = subprocess.run(
        [sys.executable, "-c",
         "import sys, moxi_comms.mcp.listen; "
         "print(sorted(m for m in ('mcp', 'uvicorn', 'starlette') if m in sys.modules))"],
        capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


# ==================================================================== the daemon

def test_the_daemon_serves_an_inherited_socket_on_another_port_and_revokes_nothing(
        serving, sessions, passed):
    serving()
    s = sessions()
    s.bind()
    unit = listener()
    configured = free_port()
    write_config(None, f"[mcp]\nport = {configured}\n")
    env = passed(unit)
    daemon = serving(port=None, mcp_listen=functools.partial(
        listen.take, env=env, platform="linux"))
    port = unit.getsockname()[1]
    try:
        answer = ask_daemon("mcp_endpoint")
        assert answer["served"] and answer["held"]
        assert answer["url"] == f"http://127.0.0.1:{port}/mcp"
        assert daemon.mcp_endpoint.port == port != configured
        assert [r["revoked_at"] for r in rows()] == [None]
        assert result_of(post(port, INITIALIZE, token=s.token))
        config = type("Mcp", (), {"enabled": True, "port": configured})()
        assert checks.endpoint_row(answer, config).state == "ok"
        port_row = checks.port_row(answer, config)
        assert port_row.state == "warn" and str(port) in port_row.detail
        assert port_row.problem == ("Comms serves on the port its socket unit holds, "
                                    "not the configured port")
        assert port_row.fix_words == ("Install Comms again to move the socket unit "
                                      "to the configured port")
        assert port_row.fix_command == "moxi install comms"
    finally:
        daemon.stop()
        unit.close()


def test_the_supervisors_socket_holds_the_port_across_a_restart(serving, sessions, passed):
    """While the daemon is down the supervisor's copy keeps listening: a client that
    connects then waits in the backlog, and the next daemon answers it."""
    unit = listener()
    port = unit.getsockname()[1]
    take = functools.partial(listen.take, platform="linux")
    daemon = serving(mcp_listen=lambda p: take(p, env=passed(unit)))
    s = sessions()
    s.bind()
    s.close()
    daemon.stop()
    waiting = socket.create_connection(("127.0.0.1", port), timeout=5)   # not refused
    try:
        daemon = serving(mcp_listen=lambda p: take(p, env=passed(unit)))
        assert s.bind() == {"served": True}
        body = json.dumps(INITIALIZE).encode()
        waiting.sendall(b"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n"
                        b"Content-Type: application/json\r\n"
                        b"Accept: application/json, text/event-stream\r\n"
                        b"Authorization: Bearer %s\r\nContent-Length: %d\r\n"
                        b"Connection: close\r\n\r\n%s"
                        % (port, s.token.encode(), len(body), body))
        reply = b""
        while chunk := waiting.recv(65536):
            reply += chunk
        assert reply.startswith(b"HTTP/1.1 200")
    finally:
        waiting.close()
        daemon.stop()
        unit.close()


def test_port_taken_logs_one_line_naming_the_port_and_the_doctor_fails_it(
        serving, sessions, caplog, unit_read):
    unit_read.state = "missing"
    serving()
    first, second = sessions(), sessions(name="main")
    first.bind()
    second.bind()
    with listener() as holder:
        port = holder.getsockname()[1]
        with caplog.at_level(logging.ERROR, logger="comms.daemon"):
            serving(port=port)
        answer = ask_daemon("mcp_endpoint")
    assert answer["served"] is False and answer["why"] == "port-taken"
    assert sorted(r["revoked_why"] for r in rows()) == ["port-taken", "port-taken"]
    lines = [r.getMessage() for r in caplog.records if r.name == "comms.daemon"
             and r.levelno >= logging.ERROR]
    assert len(lines) == 1 and f"127.0.0.1:{port}" in lines[0] and "2 live" in lines[0]
    assert answer["unit"] == "missing"
    row = checks.endpoint_row(answer)
    assert row.state == "fail" and "revoked" in row.detail
    assert row.problem == ("Another process listens on the port for Comms' tools, "
                           "so sessions lost their tools")
    assert row.fix_command is None
    if LINUX:
        assert f"uid {os.getuid()}" in row.detail
    move = row.fix_words.split("; then restart")[0]
    assert "mcp.port" in move and "moxi install comms" not in move


def test_bind_failed_revokes_nothing_and_the_doctor_fails_it(serving, sessions):
    serving()
    s = sessions()
    s.bind()
    with blocker() as held:
        port = held.getsockname()[1]
        daemon = serving(port=port, mcp_listen=functools.partial(
            listen.take, env={}, retry=0.05, retry_for=0.2))
        answer = ask_daemon("mcp_endpoint")
    assert {k: answer[k] for k in ("served", "url", "why")} == {
        "served": False, "url": None, "why": "bind-failed"}
    assert [r["revoked_at"] for r in rows()] == [None]
    assert len(daemon.mcp_tokens.active()) == 1
    row = checks.endpoint_row(answer)
    assert row.state == "fail" and "no token was revoked" in row.detail
    assert row.problem == "The port for Comms' tools could not be bound"
    words, command = checks.restart_parts()
    assert row.fix_words == words
    from moxi.terminal import pasted_line

    assert row.fix_command == (pasted_line(command) if command else None)


def test_a_daemon_beside_its_active_socket_unit_is_supervised_and_revokes_nothing(
        serving, sessions, unit_read):
    serving()
    s = sessions()
    s.bind()
    unit_read.state = "active"
    with listener() as unit:
        unit.setblocking(False)  # noqa: FBT003 -- socket API requires a positional boolean
        port = unit.getsockname()[1]
        daemon = serving(port=port)
        answer = ask_daemon("mcp_endpoint")
        # The unit's service was not started: nothing connected to its socket.
        with pytest.raises(BlockingIOError):
            unit.accept()
    assert {k: answer[k] for k in ("served", "url", "why", "unit")} == {
        "served": False, "url": None, "why": "supervised", "unit": "active"}
    assert [r["revoked_at"] for r in rows()] == [None]
    assert len(daemon.mcp_tokens.active()) == 1
    row = checks.endpoint_row(answer)
    assert row.state == "fail" and "no token was revoked" in row.detail
    assert "socket unit" in row.detail
    assert row.problem == ("Comms' socket unit holds the port while this daemon "
                           "runs outside it")
    assert row.fix == checks.SUPERVISED == row.fix_words
    assert row.fix_command is None


@pytest.mark.parametrize("state", ["unknown", "nobackend"])
def test_a_listener_that_may_be_the_unit_is_bind_failed_and_revokes_nothing(
        serving, sessions, unit_read, state):
    # `nobackend` is a hand-run daemon with no reach to the user manager, beside a
    # listener of this user's uid that may be comms' socket unit.
    serving()
    s = sessions()
    s.bind()
    unit_read.state = state
    with listener() as holder:
        daemon = serving(port=holder.getsockname()[1])
        answer = ask_daemon("mcp_endpoint")
    assert answer["served"] is False and answer["why"] == "bind-failed"
    assert "couldn't be read" in answer["detail"]
    assert [r["revoked_at"] for r in rows()] == [None]
    assert len(daemon.mcp_tokens.active()) == 1
    row = checks.endpoint_row(answer)
    assert row.state == "fail" and "no token was revoked" in row.detail


#: How long the daemon tries the bind, in seconds: a lower bound, which is behaviour.
BIND_TRIES_S = 5.0
#: How long the start may take with the port held, in seconds.
BIND_FAILED_S = 7.0
#: The land-check test's bound is five times the timed one, so load alone doesn't fail
#: it (the port is held for the whole call).
BIND_LOOSE = 5


def _start_with_the_port_held(serving, sessions) -> float:
    """Start a daemon on a port another socket holds, check it says `bind-failed` and
    revokes no token, and return how long the start took."""
    serving()
    s = sessions()
    s.bind()
    with blocker() as held:
        began = time.monotonic()
        serving(port=held.getsockname()[1])
        took = time.monotonic() - began
        assert endpoint()["why"] == "bind-failed"
    assert [r["revoked_at"] for r in rows()] == [None]
    return took


def test_the_daemon_tries_the_bind_for_five_seconds_before_bind_failed(serving, sessions):
    took = _start_with_the_port_held(serving, sessions)
    assert BIND_TRIES_S <= took < BIND_LOOSE * BIND_FAILED_S, took


@pytest.mark.timed
def test_the_daemon_tries_the_bind_for_five_seconds_before_bind_failed_in_time(
        serving, sessions, timed_reading):
    """As above, with the start under 7 s."""
    took = _start_with_the_port_held(serving, sessions)
    timed_reading(took, BIND_FAILED_S, "s")
    assert BIND_TRIES_S <= took < BIND_FAILED_S * timed_slack(), took


@pytest.mark.skipif(not LINUX, reason="reads the kernel's TCP table for TIME_WAIT")
def test_a_restart_beside_its_predecessors_time_wait_sockets_serves_and_revokes_nothing(
        serving, sessions):
    daemon = serving()
    port = daemon.mcp_endpoint.port
    s = sessions()
    s.bind()
    # A keep-alive connection the first daemon's stop closes from its side.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", "/mcp", body=json.dumps(INITIALIZE),
                 headers={"Content-Type": "application/json",
                          "Accept": "application/json, text/event-stream",
                          "Authorization": f"Bearer {s.token}"})
    assert conn.getresponse().read()
    s.close()
    daemon.stop()
    conn.close()
    assert _time_wait_on(port)
    daemon = serving(port=port)
    assert endpoint() == {"served": True, "url": f"http://127.0.0.1:{port}/mcp",
                          "why": None}
    assert [r["revoked_at"] for r in rows()] == [None]


def test_a_bind_sent_while_the_endpoint_settles_is_answered_after_it(serving, sessions):
    gate, asked = threading.Event(), threading.Event()

    def slow(port):
        asked.set()
        assert gate.wait(10)
        return listen.take(port)

    serving()
    s = sessions()
    starting = threading.Thread(target=serving, kwargs={"mcp_listen": slow})
    starting.start()
    try:
        assert asked.wait(10)
        answers = []
        binding = threading.Thread(target=lambda: answers.append(s.bind()))
        binding.start()
        binding.join(0.5)
        assert binding.is_alive() and answers == []      # waits for the settle
        gate.set()
        binding.join(10)
        assert answers == [{"served": True}]
    finally:
        gate.set()
        starting.join(10)


def test_the_listener_is_closed_before_the_daemon_socket_and_its_lock_go(serving):
    daemon = serving()
    port = daemon.mcp_endpoint.port
    seen = []
    real_stop = daemon.mcp_endpoint.stop

    async def stop():
        await real_stop()
        # The HTTP listener is closed here, while the daemon socket still serves and
        # its lock is held.
        with socket.socket() as probe:
            probe.settimeout(1)
            seen.append((probe.connect_ex(("127.0.0.1", port)) != 0,
                         daemon.host._server.is_serving()))

    daemon.host.stop_hook = stop
    daemon.stop()
    assert seen == [(True, True)]


# ==================================================================== the doctor

def test_the_endpoint_rows_follow_the_daemons_answer(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    url = "http://127.0.0.1:8450/mcp"
    on = type("Mcp", (), {"enabled": True, "port": 8450})()
    off = type("Mcp", (), {"enabled": False, "port": 8450})()
    held = checks.endpoint_row({"served": True, "url": url, "held": True}, on)
    assert held.state == "ok" and "supervisor holds" in held.detail
    own = checks.endpoint_row({"served": True, "url": url, "held": False}, on)
    assert own.state == "warn" and "another local user could take the port" in own.detail
    assert own.problem == ("Comms' tools serve on a port no supervisor holds, so "
                           "another local user could take it")
    assert own.fix_words == ("Install Comms' socket unit. If the daemon still runs "
                             "outside its service, stop it and start it through the service")
    assert own.fix_command == "moxi install comms"
    assert own.fix == f"{own.fix_words}. Run: {own.fix_command}"
    assert checks.endpoint_row({"served": False, "why": "disabled"}, off).state == "off"
    failed = checks.endpoint_row({"served": False, "why": "failed",
                                  "detail": "the endpoint didn't start: x\ny"}, on)
    assert failed.state == "fail" and failed.detail == "the endpoint didn't start: x"
    assert failed.problem == "Comms' tools endpoint did not start"
    assert checks.port_row({"served": True, "url": url, "held": True}, on) is None
    moved = checks.port_row({"served": True, "url": url, "held": False},
                            type("Mcp", (), {"enabled": True, "port": 8451})())
    assert moved.state == "warn"
    assert moved.problem == "Comms' daemon serves on its old port, not the configured one"
    words, command = checks.restart_parts()
    assert moved.fix_words == words
    from moxi.terminal import pasted_line

    assert moved.fix_command == (pasted_line(command) if command else None)
    held_moved = checks.port_row({"served": True, "url": url, "held": True},
                                 type("Mcp", (), {"enabled": True, "port": 8451})())
    assert held_moved.problem == ("Comms serves on the port its socket unit holds, "
                                  "not the configured port")
    assert held_moved.fix_words == ("Install Comms again to move the socket unit to "
                                    "the configured port")
    assert held_moved.fix_command == "moxi install comms"


@pytest.mark.parametrize(("state", "fix"), [
    ("present", "moxi services restart comms/daemon"),
    ("absent", "systemctl --user restart"), ("broken", "systemctl --user restart")])
def test_the_restart_fix_names_services_when_it_is_installed_else_the_supervisor(
        monkeypatch, state, fix):
    """comms writes no unit of its own: the core does, so the restart is services' verb or
    the supervisor's own, never a comms verb."""
    from moxi import modules, units

    monkeypatch.setattr(units, "ids", lambda module, name, kind="daemon": ())

    def load(name, **kw):
        assert name == "services"
        return SimpleNamespace(state=state)

    monkeypatch.setattr(modules, "load", load)
    assert fix in checks.restart()
    assert "moxi comms" not in checks.restart()
    row = checks.endpoint_row({"served": False, "why": "bind-failed"})
    assert row.problem == "The port for Comms' tools could not be bound"
    if state == "present":
        assert row.fix_words == checks.RESTART_WORDS
        assert row.fix_command == "moxi services restart comms/daemon"
        assert row.fix == ("Restart Comms' delivery daemon. Run: "
                           "moxi services restart comms/daemon")
    else:
        assert row.fix_command is None
        assert row.fix_words == (checks.SUPERVISOR_RESTART[0].upper()
                                 + checks.SUPERVISOR_RESTART[1:])


#: The ids the core gives comms' daemon in a tagged home, per supervisor.
TAGGED_IDS = {
    "systemd": ("moxi-h3f9a2c1d-comms-daemon.socket", "moxi-h3f9a2c1d-comms-daemon.service"),
    "launchd": ("moxi.h3f9a2c1d.comms.daemon",),
    "schtasks": ("\\Moxi\\h3f9a2c1d\\comms-daemon",),
}


@pytest.mark.parametrize(("backend", "fix"), [
    ("systemd", "systemctl --user restart moxi-h3f9a2c1d-comms-daemon.service"),
    ("launchd", "launchctl kickstart -k gui/{uid}/moxi.h3f9a2c1d.comms.daemon"),
    ("schtasks", 'schtasks /End /TN "\\Moxi\\h3f9a2c1d\\comms-daemon", '
                 'then schtasks /Run /TN "\\Moxi\\h3f9a2c1d\\comms-daemon"'),
    (None, checks.SUPERVISOR_RESTART)])
def test_the_supervisors_restart_names_the_unit_id_the_core_gives(monkeypatch, backend, fix):
    from moxi import modules, units

    asked = []

    def ids(module, name, kind="daemon"):
        asked.append((module, name, kind))
        return TAGGED_IDS.get(backend, ())

    monkeypatch.setattr(modules, "load", lambda name, **kw: SimpleNamespace(state="absent"))
    monkeypatch.setattr(units, "ids", ids)
    monkeypatch.setattr(units, "backend", lambda: backend)
    uid = os.getuid() if hasattr(os, "getuid") else 0
    if backend == "launchd" and not hasattr(os, "getuid"):
        pytest.skip("launchd's domain names a POSIX uid")
    assert checks.restart() == fix.format(uid=uid)
    assert asked == [("comms", "daemon", "daemon")]


@pytest.mark.parametrize(("unit", "install"), [
    ("inactive", "names"), ("failed", "names"), ("missing", "omits"), ("off", "omits"),
    ("unknown", "if"), ("nobackend", "if"), (None, "if")])
def test_the_port_taken_fix_names_moxi_install_comms_when_a_socket_unit_is_installed(
        unit, install):
    # `moxi config set comms mcp.port N` leaves an installed socket unit on its old port.
    answer = {"served": False, "why": "port-taken", "unit": unit,
              "detail": "another process (uid 1) listens on 127.0.0.1:8450"}
    if unit is None:
        del answer["unit"]                      # an older daemon's answer
    row = checks.endpoint_row(answer)
    assert row.problem == ("Another process listens on the port for Comms' tools, "
                           "so sessions lost their tools")
    assert row.fix_command is None
    fix = row.fix_words
    assert fix.startswith("Free the port") and "moxi config set comms mcp.port N" in fix
    assert fix.endswith(f"then restart Comms' delivery daemon ({checks.restart()}), "
                        "then relaunch the sessions")
    assert row.fix == fix
    if install == "names":
        assert ("mcp.port N and moxi install comms, which moves the socket unit to that "
                "port") in fix
    elif install == "omits":
        assert "moxi install" not in fix.split("; then restart")[0]
    else:
        assert "moxi install comms, if comms' socket unit is installed" in fix


def test_the_windows_endpoint_row_says_nothing_holds_the_port_while_the_daemon_is_down(
        monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    on = type("Mcp", (), {"enabled": True, "port": 8450})()
    row = checks.endpoint_row({"served": True, "url": "http://127.0.0.1:8450/mcp",
                               "held": False}, on)
    assert row.state == "ok"
    assert "no supervisor holds the port while the daemon is down" in row.detail
    assert "[mcp] enabled = false" in row.detail


def test_the_holder_line_names_a_pid_where_no_uid_is_shown():
    assert listen._whose(1002, None) == "uid 1002"
    assert listen._whose(None, 4242) == "pid 4242, whose user isn't known"
    assert listen._whose(None, None) == "a process whose uid isn't known"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        found = listen.holder_pid(sock.getsockname()[1])
    # macOS shows another process's sockets only to root, so psutil may not say there.
    assert found == os.getpid() or (sys.platform == "darwin" and found is None)



def test_take_carries_the_unit_read_and_none_when_no_read_was_asked(unit_read):
    unit_read.state = "inactive"
    with listener() as holder:
        assert listen.take(holder.getsockname()[1], env={}).unit == "inactive"
    got = listen.take(0, env={})
    try:
        assert got.unit is None and unit_read.asked == 1
    finally:
        got.sock.close()


def test_the_tokens_row_counts_live_sessions_and_the_days_revocations(serving, sessions,
                                                                      unit_read):
    unit_read.state = "missing"
    serving()
    for name in ("planner", "main"):
        sessions(name=name).bind()
    with listener() as holder:
        serving(port=holder.getsockname()[1])
    s = sessions(name="reviewer")
    s.bind()
    row = checks.tokens_row()
    assert row.state == "ok"
    assert row.detail == ("1 session holds a live tool token; revoked in the last 24 "
                          "hours: 2 port-taken")
    later = checks.tokens_row(now=lambda: time.time() + 2 * checks.REVOKED_WINDOW)
    assert later.detail == "1 session holds a live tool token"


def test_a_live_session_whose_token_was_revoked_gets_its_own_warn_row(serving, sessions):
    from moxi_comms.mcp import tokens

    daemon = serving()
    lost, kept = sessions(name="planner"), sessions(name="main")
    lost.bind()
    kept.bind()
    # A session bound under its claim that never registered a token: no row of its own.
    bare = sessions(name="reviewer")
    bare.client = DaemonClient(daemon_socket()).connect()
    bare.client.bind(name="reviewer", scope="proj-a", adapter="codex", claim=bare.key)
    assert ask_daemon("mcp_endpoint")["revoked"] == []
    daemon.mcp_tokens.revoke_all(tokens.PORT_TAKEN)
    # `main` registers a new token, so only `planner` is left without one.
    kept.token = tokens.mint()
    kept.client.mcp_token(tokens.digest(kept.token))
    answer = ask_daemon("mcp_endpoint")
    assert [(e["identity"].split("@")[0], e["why"]) for e in answer["revoked"]] == [
        ("planner", "port-taken")]
    (row,) = checks.revoked_rows(answer)
    assert row.name == f"mcp tokens: {answer['revoked'][0]['identity']}"
    assert row.state == "warn" and "port-taken" in row.detail
    assert row.problem == ("A live session's tool token was revoked, so it runs "
                           "without Comms' tools")
    assert row.fix == "Relaunch that session to give it comms' tools" == row.fix_words
    assert row.fix_command is None
    listed = checks.mcp_rows(ask=lambda: answer, configured=None)
    assert [r.name for r in listed][-1] == row.name
    # Once the session's binding ends, it isn't listed.
    lost.close()
    deadline = time.monotonic() + PROC_WAIT_S
    while ask_daemon("mcp_endpoint")["revoked"] and time.monotonic() < deadline:
        time.sleep(0.02)
    assert ask_daemon("mcp_endpoint")["revoked"] == []


def test_doctor_rows_ask_the_running_daemon(serving):
    daemon = serving()
    names = {r.name: r for r in checks.mcp_rows()}
    # Bound itself in a test: a warn, but on Windows, where no supervisor holds it, ok.
    assert names["mcp endpoint"].state == ("ok" if sys.platform == "win32" else "warn")
    assert str(daemon.mcp_endpoint.port) in names["mcp endpoint"].detail
    assert "mcp tokens" in names
    assert checks.health().state == "ok"
    daemon.stop()
    assert "mcp endpoint" not in {r.name for r in checks.mcp_rows()}
    health = checks.health()
    assert health.state == "fail"
    assert health.problem == "Comms' delivery daemon does not answer on its socket"
    words, command = checks.restart_parts()
    assert health.fix_words == words
    from moxi.terminal import pasted_line

    assert health.fix_command == (pasted_line(command) if command else None)


# ==================================================================== idle cost

def _waker(handle) -> str:
    """The name of what `handle` wakes: the coroutine of the task it resumes, directly
    or through the future it completes (`asyncio.sleep`, `wait_for`), else its callback."""
    callback = handle._callback
    for arg in handle._args:
        for done, _ in getattr(arg, "_callbacks", None) or ():
            callback = done
    task = getattr(callback, "__self__", None)
    if isinstance(task, asyncio.Task):
        return task.get_coro().__qualname__
    return getattr(callback, "__qualname__", repr(callback))


async def _sleepers() -> list[str]:
    """On a loop: what each timer the loop holds will wake, by name, sorted. A timer
    that has come due waits in the loop's ready queue, as a timer or, once it ran, as
    the wake of its task, until its task runs and sleeps again: those count too, so a
    sleeper is named once whichever of these it is in."""
    loop = asyncio.get_running_loop()
    # asyncio has no public way to list a loop's timers. A Python that renames these
    # fails here and says so, and the timers are then to be read another way.
    probe = loop.call_later(3600, print)
    missing = [name for owner, names in ((loop, ("_scheduled", "_ready")),
                                         (probe, ("_callback", "_args")))
               for name in names if not hasattr(owner, name)]
    probe.cancel()
    assert not missing, f"asyncio in Python {sys.version.split()[0]} has no {missing}"
    held = [h for h in loop._scheduled if not h.cancelled()]
    ready = [h for h in loop._ready if not h.cancelled()
             and (isinstance(h, asyncio.TimerHandle)
                  or isinstance(getattr(h._callback, "__self__", None), asyncio.Task))]
    return sorted(_waker(h) for h in held + ready)


def _timers(daemon) -> list[str]:
    return daemon.host.run_on_loop(_sleepers(), timeout=PROC_WAIT_S)


def test_the_endpoint_adds_no_idle_wakeups(serving, rig):
    """With the endpoint on and no clients, the loop it runs on holds the same timers as
    a daemon's loop with it off: the endpoint keeps none of its own, as uvicorn's main
    loop would (a sleep of 0.1 s, again and again). The timers are read on the loop
    itself, so nothing else in the process comes into the answer."""
    off = _timers(rig.daemon)
    assert off, "the daemon's loop holds no timer, so this test reads nothing"
    daemon = serving()
    (listener,) = daemon.mcp_endpoint._server.servers
    assert listener.get_loop() is daemon.host.loop       # the endpoint is on this loop
    assert _timers(daemon) == off
