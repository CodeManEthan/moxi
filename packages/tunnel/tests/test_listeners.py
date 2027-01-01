"""The own-server check reads real TCP listeners under the test account."""

import errno
import ipaddress
import socket
import sys
from contextlib import contextmanager

import psutil
import pytest

from local_servers import serving
from moxi_tunnel import own, probe


_UNAVAILABLE = {errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT}


def test_a_server_on_ipv4_loopback_passes_check_five():
    with serving("any") as server:
        own.probe_server("services/web", server.port, host="web.example.com", outside=443)


@contextmanager
def _listening(family, bind):
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock.bind(bind)
        sock.listen()
        yield sock.getsockname()[1]


def test_an_ipv6_loopback_listener_passes():
    try:
        with _listening(socket.AF_INET6, ("::1", 0)) as port:
            assert probe.elsewhere(port) is None
    except OSError as exc:
        if exc.errno not in _UNAVAILABLE:
            raise
        pytest.skip(f"this computer can't bind ::1 ({exc})")


@pytest.mark.parametrize("family, bind", [
    (socket.AF_INET, "0.0.0.0"),
    (socket.AF_INET6, "::"),
])
def test_a_listener_on_every_interface_is_reported(family, bind):
    try:
        with _listening(family, (bind, 0)) as port:
            assert probe.elsewhere(port) == "every address of this computer"
    except OSError as exc:
        if family != socket.AF_INET6 or exc.errno not in _UNAVAILABLE:
            raise
        pytest.skip(f"this computer can't bind :: ({exc})")


def _local_ips():
    for name, entries in psutil.net_if_addrs().items():
        for entry in entries:
            if entry.family not in (socket.AF_INET, socket.AF_INET6):
                continue
            ip = ipaddress.ip_address(entry.address)
            if not ip.is_loopback and not ip.is_unspecified:
                yield name, entry.family, ip


@pytest.mark.parametrize("kind", ["second IPv4", "long IPv6", "scoped IPv6", "39-character IPv6"])
def test_a_listener_on_a_local_ip_is_reported_in_full(kind):
    for name, family, ip in _local_ips():
        scoped = False
        scope = 0
        if isinstance(ip, ipaddress.IPv6Address):
            scoped = bool(ip.scope_id) or ip.is_link_local
            if scoped:
                zone = ip.scope_id or name
                try:
                    scope = int(zone) if zone.isdecimal() else socket.if_nametoindex(zone)
                except OSError:
                    continue
            ip = ipaddress.IPv6Address(int(ip))
        matches = {
            "second IPv4": family == socket.AF_INET,
            "long IPv6": family == socket.AF_INET6 and not scoped and len(str(ip)) > 16,
            "scoped IPv6": scoped,
            "39-character IPv6": family == socket.AF_INET6 and not scoped and len(str(ip)) == 39,
        }
        if not matches[kind]:
            continue
        bind = (str(ip), 0, 0, scope) if family == socket.AF_INET6 else (str(ip), 0)
        try:
            with _listening(family, bind) as port:
                reported = probe.elsewhere(port)
        except OSError as exc:
            if exc.errno not in _UNAVAILABLE:
                raise
            continue
        assert reported is not None
        bare, _, reported_zone = reported.partition("%")
        assert ipaddress.ip_address(bare) == ip
        if scoped and sys.platform == "darwin":
            assert reported_zone in (socket.if_indextoname(scope), str(scope))
        return
    pytest.skip(f"this computer has no bindable {kind} address")
