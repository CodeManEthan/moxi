"""Read the operating-system listener formats and refuse an unreadable list."""

import ipaddress
import subprocess
from types import SimpleNamespace

import psutil
import pytest

from moxi_tunnel import probe


def _lsof(*sockets):
    """lsof -Fftn text for (pid, fd, type, name) sockets."""
    out = []
    pid = None
    for sock_pid, fd, kind, name in sockets:
        if sock_pid != pid:
            out.append(f"p{sock_pid}")
            pid = sock_pid
        out.append(f"f{fd}")
        out.append(f"t{kind}")
        if name is not None:
            out.append(f"n{name}")
    return "\n".join(out) + "\n"


def _darwin(monkeypatch, result):
    monkeypatch.setattr(probe.sys, "platform", "darwin")
    monkeypatch.setattr(probe.subprocess, "run", lambda *args, **kw: result)


@pytest.mark.parametrize("kind, name, expected", [
    ("IPv4", "127.0.0.1:5173", "127.0.0.1"),
    ("IPv4", "*:5173", "0.0.0.0"),
    ("IPv6", "[::1]:5173", "::1"),
    ("IPv6", "*:5173", "::"),
    ("IPv6", "[fe80::1%lo0]:5173", "fe80::1%lo0"),
    ("IPv6", "[::ffff:127.0.0.1]:5173", "::ffff:127.0.0.1"),
    ("IPv6", "[fd7a:115c:a1e0::da33:4357]:5173", "fd7a:115c:a1e0::da33:4357"),
    ("IPv6", "[fd7a:115c:a1e0:1234:5678:abcd:1234:abcd]:5173",
     "fd7a:115c:a1e0:1234:5678:abcd:1234:abcd"),
])
def test_lsof_reads_each_named_form(kind, name, expected):
    output = _lsof((9360, 3, kind, name))
    assert probe._lsof_listeners(output, 5173) == [ipaddress.ip_address(expected)]


def test_lsof_reads_several_sockets_of_one_process_and_several_processes():
    output = _lsof(
        (9360, 3, "IPv4", "127.0.0.1:5173"),
        (9360, 4, "IPv6", "[::1]:5173"),
        (9361, 3, "IPv4", "127.0.0.1:5173"),
    )
    assert probe._lsof_listeners(output, 5173) == [
        ipaddress.ip_address("127.0.0.1"),
        ipaddress.ip_address("::1"),
        ipaddress.ip_address("127.0.0.1"),
    ]


@pytest.mark.parametrize("output", [
    "p9360\nf3\ntIPv4\n",
    "p9360\nf3\ntIPv4\nf4\ntIPv4\nn127.0.0.1:5173\n",
    "p9360\nf3\ntIPv4\nn\n",
    "p9360\nf3\ntIPv4\nn?:5173\n",
    "p9360\nf3\ntIPv6\nn[::1:5173\n",
    "p9360\nf3\ntIPv4\nn127.0.0.1:5174\n",
])
def test_lsof_refuses_a_socket_with_no_readable_name(monkeypatch, output):
    _darwin(monkeypatch, SimpleNamespace(stdout=output, stderr="", returncode=0))
    with pytest.raises(probe.Incomplete) as got:
        probe.elsewhere(5173)
    assert "TCP listeners can't be read" in got.value.reason
    assert "check that your account can list" in got.value.fix


def test_lsof_uses_the_full_path_and_has_a_time_limit(monkeypatch):
    def times_out(argv, *, capture_output, text, timeout):
        assert argv == ["/usr/sbin/lsof", "-nP", "-iTCP:5173", "-sTCP:LISTEN", "-Fftn"]
        assert capture_output and text
        assert timeout > 0
        raise subprocess.TimeoutExpired(argv, timeout)

    monkeypatch.setattr(probe.sys, "platform", "darwin")
    monkeypatch.setattr(probe.subprocess, "run", times_out)
    with pytest.raises(probe.Incomplete, match="TCP listeners can't be read"):
        probe.elsewhere(5173)


def test_an_lsof_warning_refuses_even_if_the_command_succeeds(monkeypatch):
    _darwin(monkeypatch, SimpleNamespace(
        stdout=_lsof((9360, 3, "IPv4", "127.0.0.1:5173")),
        stderr="lsof: cannot read something\n", returncode=0,
    ))
    with pytest.raises(probe.Incomplete, match="cannot read something"):
        probe.elsewhere(5173)


def test_an_lsof_exit_other_than_no_listener_refuses(monkeypatch):
    _darwin(monkeypatch, SimpleNamespace(stdout="", stderr="", returncode=2))
    with pytest.raises(probe.Incomplete, match="TCP listeners can't be read"):
        probe.elsewhere(5173)


def test_lsof_no_listener_refuses_with_the_own_account_step(monkeypatch):
    _darwin(monkeypatch, SimpleNamespace(stdout="", stderr="", returncode=1))
    with pytest.raises(probe.Incomplete) as got:
        probe.elsewhere(5173)
    assert "shows no listener on that port" in got.value.reason
    assert got.value.fix == ("check that your server is still running under your own "
                             "account and run this again")


@pytest.mark.parametrize("name, kind, expected", [
    ("[fe80::1%lo0]:5173", "IPv6", "fe80::1%lo0"),
    ("[::1%lo0]:5173", "IPv6", None),
    ("[::ffff:127.0.0.1]:5173", "IPv6", None),
    ("*:5173", "IPv6", "every address of this computer"),
])
def test_lsof_scoped_and_mapped_forms_through_elsewhere(monkeypatch, name, kind, expected):
    _darwin(monkeypatch, SimpleNamespace(
        stdout=_lsof((9360, 3, kind, name)), stderr="", returncode=0,
    ))
    assert probe.elsewhere(5173) == expected


@pytest.mark.parametrize("name, interface, expected", [
    pytest.param("fe80:1::1", "lo0", "fe80::1%lo0", id="known-interface"),
    pytest.param("fe80:1::1", None, "fe80::1%1", id="unknown-interface"),
    pytest.param("fe80::1", None, "fe80::1", id="no-embedded-scope"),
    pytest.param("fe80:1::1%lo0", None, "fe80:1::1%lo0", id="explicit-scope"),
])
def test_lsof_link_local_scope_through_elsewhere(monkeypatch, name, interface, expected):
    def interface_name(index):
        assert "%" not in name
        assert index == 1
        if interface is None:
            raise OSError("no interface with this index")
        return interface

    monkeypatch.setattr(probe.socket, "if_indextoname", interface_name)
    _darwin(monkeypatch, SimpleNamespace(
        stdout=_lsof((9360, 3, "IPv6", f"[{name}]:5173")), stderr="", returncode=0,
    ))
    assert probe.elsewhere(5173) == expected


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_psutil_reads_system_tcp_listeners_and_treats_mapped_loopback_as_loopback(
        monkeypatch, platform):
    def connections(*, kind):
        assert kind == "tcp"
        return [
            SimpleNamespace(status=psutil.CONN_LISTEN,
                            laddr=SimpleNamespace(ip="::ffff:127.0.0.1", port=5173)),
            SimpleNamespace(status=psutil.CONN_ESTABLISHED,
                            laddr=SimpleNamespace(ip="192.0.2.2", port=5173)),
            SimpleNamespace(status=psutil.CONN_LISTEN,
                            laddr=SimpleNamespace(ip="0.0.0.0", port=22)),
        ]

    monkeypatch.setattr(probe.sys, "platform", platform)
    monkeypatch.setattr(psutil, "net_connections", connections)
    assert probe.elsewhere(5173) is None


def test_psutil_access_denied_refuses_with_a_next_step(monkeypatch):
    def denied(*, kind):
        raise psutil.AccessDenied()

    monkeypatch.setattr(probe.sys, "platform", "linux")
    monkeypatch.setattr(psutil, "net_connections", denied)
    with pytest.raises(probe.Incomplete) as got:
        probe.elsewhere(5173)
    assert "TCP listeners can't be read" in got.value.reason
    assert "check that your account can list" in got.value.fix
