"""Read the operating-system listener formats and refuse an unreadable list."""

import ipaddress
import subprocess
from types import SimpleNamespace

import psutil
import pytest

from moxi_tunnel import probe


@pytest.mark.parametrize("proto, address, expected", [
    ("tcp4", "127.0.0.1", "127.0.0.1"),
    ("tcp46", "*", "0.0.0.0"),
    ("tcp6", "*", "::"),
    ("tcp6", "::1", "::1"),
    ("tcp6", "fe80::1%lo0", "fe80::1%lo0"),
    ("tcp6", "fd7a:115c:a1e0::da33:4357", "fd7a:115c:a1e0::da33:4357"),
    ("tcp6", "fd7a:115c:a1e0:1234:5678:abcd:1234:abcd",
     "fd7a:115c:a1e0:1234:5678:abcd:1234:abcd"),
])
def test_netstat_reads_the_whole_local_ip(proto, address, expected):
    output = (
        "Active Internet connections (including servers)\n"
        "Proto Recv-Q Send-Q Local Address Foreign Address (state)\n"
        "tcp4  0  0  192.0.2.2.5173  192.0.2.1.22  ESTABLISHED\n"
        "tcp6  0  0  ?.5174          *.*           LISTEN\n"
        "tcp4  0  0  192.0.2.2.22    192.0.2.1.5173  ESTABLISHED\n"
        f"{proto}  0  0  {address}.5173  *.*  LISTEN\n"
    )
    assert probe._netstat_listeners(output, 5173) == [ipaddress.ip_address(expected)]


@pytest.mark.parametrize("row", [
    "tcp6  0  0  fe80::1%abcdefghijklmnopqrstuvwxy123456.5173  *.*  LISTEN",
    "tcp6  0  0  ?.5173  *.*  LISTEN",
    "tcp4  0  0  127.0.0.1.5173  *.*",
    "tcp4  0  0  127.0.0.1.5173  *.*  ?",
])
def test_netstat_refuses_an_unreadable_row_on_the_port(monkeypatch, row):
    monkeypatch.setattr(probe.sys, "platform", "darwin")
    monkeypatch.setattr(probe.subprocess, "run", lambda *args, **kw: SimpleNamespace(
        stdout=f"tcp4  0  0  127.0.0.1.5173  *.*  LISTEN\n{row}\n", stderr="",
    ))
    with pytest.raises(probe.Incomplete) as got:
        probe.elsewhere(5173)
    assert "TCP listeners can't be read" in got.value.reason
    assert "check that your account can list" in got.value.fix


def test_netstat_uses_the_full_path_and_has_a_time_limit(monkeypatch):
    def times_out(argv, *, capture_output, check, text, timeout):
        assert argv == ["/usr/sbin/netstat", "-anl", "-p", "tcp"]
        assert capture_output and check and text
        assert timeout > 0
        raise subprocess.TimeoutExpired(argv, timeout)

    monkeypatch.setattr(probe.sys, "platform", "darwin")
    monkeypatch.setattr(probe.subprocess, "run", times_out)
    with pytest.raises(probe.Incomplete, match="TCP listeners can't be read"):
        probe.elsewhere(5173)


def test_a_netstat_warning_refuses_even_if_the_command_succeeds(monkeypatch):
    monkeypatch.setattr(probe.sys, "platform", "darwin")
    monkeypatch.setattr(probe.subprocess, "run", lambda *args, **kw: SimpleNamespace(
        stdout="tcp4  0  0  127.0.0.1.5173  *.*  LISTEN\n",
        stderr="netstat: net.inet.tcp.pcblist_n: Permission denied\n",
    ))
    with pytest.raises(probe.Incomplete, match="Permission denied"):
        probe.elsewhere(5173)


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
