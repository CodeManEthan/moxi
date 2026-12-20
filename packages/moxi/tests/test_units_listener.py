"""`moxi.units.is_listener`: real sockets on the running system, then each system's branch
against a stand-in socket, so the macOS read is tested on every system."""

from __future__ import annotations

import errno
import socket
import sys

import pytest

from moxi import units
from moxi.units import _listener


def _bound(family: int, host: str) -> socket.socket:
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.bind((host, 0))
    except OSError:
        sock.close()
        raise
    return sock


def _listening(family: int, host: str) -> socket.socket:
    sock = _bound(family, host)
    sock.listen(1)
    return sock


@pytest.fixture
def v6_host() -> str:
    """`::1`, skipping where the system has no IPv6 loopback."""
    if not socket.has_ipv6:
        pytest.skip("this Python has no IPv6")
    try:
        _bound(socket.AF_INET6, "::1").close()
    except OSError as exc:
        pytest.skip(f"this system has no IPv6 loopback: {exc}")
    return "::1"


def test_a_listener_on_127_0_0_1_reads_yes():
    with _listening(socket.AF_INET, "127.0.0.1") as sock:
        assert units.is_listener(sock) is True


def test_a_listener_on_ipv6_loopback_reads_yes(v6_host):
    with _listening(socket.AF_INET6, v6_host) as sock:
        assert units.is_listener(sock) is True


def test_a_duplicate_of_a_listener_reads_yes():
    with _listening(socket.AF_INET, "127.0.0.1") as sock, sock.dup() as copy:
        assert units.is_listener(copy) is True


def test_a_listener_with_a_connection_pending_reads_yes():
    with _listening(socket.AF_INET, "127.0.0.1") as sock, \
            socket.create_connection(sock.getsockname(), timeout=10):
        assert units.is_listener(sock) is True


def test_a_socket_only_bound_reads_no():
    with _bound(socket.AF_INET, "127.0.0.1") as sock:
        assert units.is_listener(sock) is False


def test_a_socket_only_bound_on_ipv6_loopback_reads_no(v6_host):
    with _bound(socket.AF_INET6, v6_host) as sock:
        assert units.is_listener(sock) is False


def test_connected_sockets_read_no():
    with _listening(socket.AF_INET, "127.0.0.1") as server, \
            socket.create_connection(server.getsockname(), timeout=10) as client:
        server.settimeout(10)
        accepted, _ = server.accept()
        with accepted:
            assert units.is_listener(client) is False
            assert units.is_listener(accepted) is False


def test_a_closed_socket_raises():
    sock = _listening(socket.AF_INET, "127.0.0.1")
    sock.close()
    with pytest.raises(OSError):
        units.is_listener(sock)


class StandIn:
    """A socket whose `getsockopt` gives one answer, or raises it, and keeps each ask."""

    def __init__(self, answer):
        self.answer = answer
        self.asked: list[tuple] = []

    def getsockopt(self, *args):
        self.asked.append(args)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


def _info(state: int) -> bytes:
    """A `struct tcp_connection_info` whose `tcpi_state` is `state`."""
    return bytes([state]) + bytes(111)


@pytest.fixture
def darwin(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")


def test_macos_asks_tcp_connection_info(darwin):
    sock = StandIn(_info(1))
    units.is_listener(sock)
    assert sock.asked == [(socket.IPPROTO_TCP, 0x106, _listener._CONNECTION_INFO_BYTES)]


@pytest.mark.parametrize(("state", "listening"), [
    (1, True),   # TCPS_LISTEN
    (0, False),  # TCPS_CLOSED: only bound
    (4, False),  # TCPS_ESTABLISHED: connected
])
def test_macos_reads_the_tcp_state(darwin, state, listening):
    assert units.is_listener(StandIn(_info(state))) is listening


def test_macos_answers_one_byte_long_by_its_state(darwin):
    assert units.is_listener(StandIn(bytes([1]))) is True


def test_macos_raises_on_an_answer_too_short_to_hold_the_state(darwin):
    with pytest.raises(OSError, match="too short"):
        units.is_listener(StandIn(b""))


def test_macos_raises_a_read_the_system_refuses(darwin):
    refused = OSError(errno.ENOPROTOOPT, "Protocol not available")
    with pytest.raises(OSError) as raised:
        units.is_listener(StandIn(refused))
    assert raised.value is refused


def test_elsewhere_asks_so_acceptconn(linux):
    sock = StandIn(1)
    units.is_listener(sock)
    assert sock.asked == [(socket.SOL_SOCKET, _listener._SO_ACCEPTCONN)]


@pytest.mark.parametrize(("answer", "listening"), [(1, True), (0, False)])
def test_elsewhere_reads_so_acceptconn(linux, answer, listening):
    assert units.is_listener(StandIn(answer)) is listening


def test_elsewhere_raises_a_read_the_system_refuses(linux):
    refused = OSError(errno.ENOPROTOOPT, "Protocol not available")
    with pytest.raises(OSError) as raised:
        units.is_listener(StandIn(refused))
    assert raised.value is refused


def test_so_acceptconn_has_the_systems_value_where_python_has_no_name():
    expected = 30 if sys.platform == "linux" else 2
    assert _listener._SO_ACCEPTCONN == getattr(socket, "SO_ACCEPTCONN", expected)
    if sys.platform == "linux":
        assert _listener._SO_ACCEPTCONN == 30
