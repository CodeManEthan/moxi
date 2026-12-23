"""The network check on this system's own routes: netlink on Linux, the routing socket on
macOS, IP Helper on Windows. Nothing outside this computer and its router is asked, and no
browser opens. The test fence refuses a datagram past loopback, so these read the
neighbour table as it is and never ask the router."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys

import pytest

from moxi_browsers import network

LINK = re.compile(r"[0-9a-f]{2}(?::[0-9a-f]{2}){3,19}")


def quiet():
    """This system's reader, which asks no router."""
    reader = network.system_reader()
    reader.nudge = lambda family, router, index: None
    return reader


def read():
    return network.read(reader=quiet(), resolve_s=0)


def test_this_systems_routes_read_cleanly():
    assert network.ready(None, None) == ""
    reading = read()
    assert not reading.problem, reading.problem
    for route in reading.routes:
        assert route.family in network.FAMILIES and route.interface
        assert route.problem or LINK.fullmatch(route.link), route


def test_a_reading_is_the_same_when_read_again():
    first = read()
    assert first.same(read()) or not first.routes


@pytest.mark.skipif(not sys.platform.startswith("linux") or shutil.which("ip") is None,
                    reason="compares with iproute2's ip on Linux")
def test_the_ipv4_router_is_the_one_ip_route_get_names():
    done = subprocess.run(["ip", "-4", "route", "get", network.PROBES["ipv4"]],
                          capture_output=True, text=True, timeout=10, check=False)
    match = re.search(r"\bvia (\S+) dev (\S+)", done.stdout)
    found = [one for one in read().routes if one.family == "ipv4"]
    if match is None:
        assert not found or not found[0].router
        return
    assert found and (found[0].router, found[0].interface) == match.groups()
