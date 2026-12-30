"""The network check: reading each family's web route, its router and the router's link
address through a stand-in reader, the profile check and the supervisor's watch,
`record-network`, an agent's open, the networks' config and the doctor's rows. The
system readers' own message parsing is checked on made-up messages."""

from __future__ import annotations

import os
import socket
import struct
from types import SimpleNamespace

import pytest

from moxi_browsers import caller, cli, doctor, display, launch, machine, network, settings

MACHINE_ID = "0123456789abcdef0123456789abcdef"
AGENT = caller.AgentSession(session="s-1", harness="claude", pid=os.getpid())
NONE_FOUND = caller.Unplaced(reason=caller.NO_SESSION, detail="no session")
HOME, OFFICE, CAFE = "0a:1b:2c:3d:4e:5f", "aa:bb:cc:00:11:22", "de:ad:be:ef:00:01"


class Fake:
    """A route reader: `routes` by family (a list of hops, None for no route, or an
    error), `neigh` by router, and what a nudge makes of a router's entry."""

    def __init__(self, routes=None, neigh=None, after_nudge=None):
        self.routes = routes or {}
        self.neigh = dict(neigh or {})
        self.after = dict(after_nudge or {})
        self.nudged = []

    def route(self, family):
        found = self.routes.get(family)
        if isinstance(found, Exception):
            raise found
        return found

    def neighbour(self, family, router, index):
        return self.neigh.get(router, ("", network.NONE))

    def nudge(self, family, router, index):
        self.nudged.append(router)
        if router in self.after:
            self.neigh[router] = self.after[router]


def at(link, router="192.168.1.1", index=2, v6=None):
    """A reader on the router `router` whose link address is `link`."""
    routes = {"ipv4": [(index, router)]}
    neigh = {router: (link, network.FRESH)}
    if v6:
        routes["ipv6"] = [(index, "fe80::1")]
        neigh["fe80::1"] = (v6, network.FRESH)
    return Fake(routes, neigh)


def profile(*links, name="work", sites=("example.com",)):
    return SimpleNamespace(name=name, sites=sites, networks=tuple(
        settings.Network(label=f"n{i}", link=link) for i, link in enumerate(links)))


@pytest.fixture(autouse=True)
def names(monkeypatch):
    monkeypatch.setattr(network, "interface_name", lambda index: f"if{index}")


def no_wait(**more):
    clock = iter(range(0, 1000))
    return dict(sleep=lambda s: None, clock=lambda: next(clock), **more)


# -- the profile check ------------------------------------------------------------------------

def test_several_recorded_routers_each_pass():
    work = profile(HOME, OFFICE)
    assert network.problem(work, reader=at(HOME)) == ""
    assert network.problem(work, reader=at(OFFICE, "10.0.0.1")) == ""


def test_a_laptop_moved_to_another_network_is_refused_naming_the_command():
    found = network.problem(profile(HOME), reader=at(CAFE, "172.16.0.1"))
    assert "isn't on one of profile work's networks" in found
    assert f"IPv4 router 172.16.0.1 ({CAFE}) on if2" in found
    assert "moxi browsers record-network work --label LABEL" in found


def test_cable_and_wifi_through_one_router_are_one_network():
    work = profile(HOME)
    assert network.problem(work, reader=at(HOME, index=2)) == ""
    assert network.problem(work, reader=at(HOME, index=3)) == ""


def test_both_families_must_go_through_a_recorded_router():
    assert network.problem(profile(HOME), reader=at(HOME, v6=HOME)) == ""
    found = network.problem(profile(HOME), reader=at(HOME, v6=CAFE))
    assert f"IPv6 router fe80::1 ({CAFE})" in found
    assert network.problem(profile(HOME, CAFE), reader=at(HOME, v6=CAFE)) == ""


def test_a_family_with_no_route_carries_no_web_traffic():
    reader = Fake({"ipv4": [(2, "192.168.1.1")], "ipv6": None},
                  {"192.168.1.1": (HOME, network.FRESH)})
    reading = network.read(reader=reader)
    assert [one.family for one in reading.routes] == ["ipv4"]
    assert network.profile_problem(profile(HOME), reading) == ""


def test_a_vpn_with_no_router_cant_be_recorded_or_passed():
    reading = network.read(reader=Fake({"ipv4": [(7, "")]}))
    assert "goes through if7 with no router" in reading.problems()[0]
    assert "can't be recorded" in reading.problems()[0]
    assert "with no router" in network.profile_problem(profile(HOME), reading)


def test_a_vpn_router_with_no_link_address_is_refused(monkeypatch):
    reader = Fake({"ipv4": [(9, "10.8.0.1")]})
    reading = network.read(reader=reader, **no_wait())
    assert reader.nudged == ["10.8.0.1"]
    assert "10.8.0.1 on if9 gives no link address" in reading.problems()[0]


def test_an_ambiguous_route_needs_every_router_recorded():
    reader = Fake({"ipv4": [(2, "192.168.1.1"), (3, "192.168.2.1")]},
                  {"192.168.1.1": (HOME, network.FRESH),
                   "192.168.2.1": (CAFE, network.FRESH)})
    assert "192.168.2.1" in network.problem(profile(HOME), reader=reader)
    assert network.problem(profile(HOME, CAFE), reader=reader) == ""


def test_missing_data_refuses(monkeypatch):
    found = network.read(reader=Fake({"ipv4": OSError(5, "no access")}))
    assert "IPv4 route can't be read" in found.problems()[0]
    assert "no web route of either" in network.read(reader=Fake()).problems()[0]
    assert "no recorded network" in network.problem(profile(), reader=at(HOME))
    with pytest.raises(network.Unsupported):
        network.system_reader("sunos5")
    monkeypatch.setattr(network.sys, "platform", "sunos5")
    assert "can't read this system's" in network.read().problem
    assert "can't read this system's" in network.ready(None, None)


def test_a_stale_neighbour_is_resolved_before_it_refuses():
    reader = Fake({"ipv4": [(2, "192.168.1.1")]}, {"192.168.1.1": (CAFE, network.STALE)},
                  {"192.168.1.1": (HOME, network.FRESH)})
    assert network.problem(profile(HOME), reader=reader) == ""
    assert reader.nudged == ["192.168.1.1"]


def test_a_stale_neighbour_already_allowed_asks_nothing():
    reader = Fake({"ipv4": [(2, "192.168.1.1")]}, {"192.168.1.1": (HOME, network.STALE)})
    assert network.problem(profile(HOME), reader=reader) == "" and reader.nudged == []


def test_an_absent_neighbour_is_resolved_before_it_refuses():
    reader = Fake({"ipv4": [(2, "192.168.1.1")]}, {},
                  {"192.168.1.1": (HOME, network.FRESH)})
    assert network.problem(profile(HOME), reader=reader) == ""
    assert reader.nudged == ["192.168.1.1"]


def test_a_stale_neighbour_that_stays_so_is_read_as_it_is():
    reader = Fake({"ipv4": [(2, "192.168.1.1")]}, {"192.168.1.1": (CAFE, network.STALE)})
    reading = network.read(allowed={HOME}, reader=reader, **no_wait())
    assert reading.routes[0].link == CAFE


@pytest.mark.parametrize("url", ["http://localhost:8000/", "http://127.0.0.1/x",
                                 "http://app.localhost/"])
def test_a_profile_whose_sites_are_all_on_this_computer_needs_no_network(url):
    reader = Fake({"ipv4": OSError(5, "never read")})
    local = profile(sites=("localhost", "127.0.0.1"))
    assert network.problem(local, url, reader=reader) == ""
    assert network.problem(profile(HOME, sites=("localhost",)), url, reader=at(CAFE)) == ""


@pytest.mark.parametrize("url", ["http://localhost:8000/", "http://127.0.0.1/x"])
def test_an_open_at_localhost_of_a_profile_with_other_sites_checks_the_network(url):
    mixed = ("localhost", "127.0.0.1", "example.com")
    found = network.problem(profile(HOME, sites=mixed), url, reader=at(CAFE))
    assert "profile work has sites that aren't on this computer (example.com)" in found
    assert "isn't on one of profile work's networks" in found
    assert "or use a profile whose sites are all on this computer" in found
    found = network.problem(profile(sites=mixed), url, reader=at(HOME))
    assert "has sites that aren't on this computer" in found
    assert "no recorded network" in found
    assert network.problem(profile(HOME, sites=mixed), url, reader=at(HOME)) == ""


def test_a_local_network_destination_checks_the_web_routes_router():
    url = "http://192.168.1.50:8080/"
    assert network.problem(profile(HOME), url, reader=at(HOME)) == ""
    assert "isn't on one of" in network.problem(profile(HOME), url, reader=at(CAFE))


# -- the watch ---------------------------------------------------------------------------------

def record(owner="agent", generation="g1"):
    """What the watch reads of an open record."""
    return SimpleNamespace(profile="work", generation=generation,
                           owner=SimpleNamespace(kind=owner))


@pytest.fixture
def watched(monkeypatch):
    network._watched.clear()
    found = {"profile": profile(HOME)}
    monkeypatch.setattr(settings, "read_at", lambda places: SimpleNamespace(
        profile=lambda name: found["profile"]))
    yield found
    network._watched.clear()


def test_the_watch_closes_an_agents_browser_on_another_router(watched):
    assert network.check(None, record(), reader=at(HOME), clock=lambda: 0.0) == ""
    assert "isn't on one of" in network.check(None, record(), reader=at(CAFE),
                                              clock=lambda: 1.0)
    assert network.check(None, record("person"), reader=at(CAFE)) == ""


def test_the_watch_lets_a_moment_with_no_route_pass(watched):
    gone = Fake()
    assert network.check(None, record(), reader=gone, clock=lambda: 0.0) == ""
    assert network.check(None, record(), reader=gone, clock=lambda: 9.0) == ""
    assert network.check(None, record(), reader=at(HOME, index=3), clock=lambda: 9.5) == ""
    assert network.check(None, record(), reader=gone, clock=lambda: 10.0) == ""
    assert "no web route" in network.check(None, record(), reader=gone, clock=lambda: 21.0)


def test_the_watch_rereads_the_config_and_names_a_profile_gone(watched):
    assert network.check(None, record(), reader=at(HOME), clock=lambda: 0.0) == ""
    watched["profile"] = None
    assert network.check(None, record(), reader=at(HOME), clock=lambda: 1.0) == ""
    assert "no longer registered" in network.check(None, record(), reader=at(HOME),
                                                   clock=lambda: 6.0)


def test_the_watch_leaves_a_loopback_only_profile_alone(watched):
    watched["profile"] = profile(HOME, sites=("localhost", "127.0.0.1"))
    assert network.check(None, record(), reader=at(CAFE), clock=lambda: 0.0) == ""
    assert network.check(None, record(), reader=at(CAFE), clock=lambda: 1.0) == ""


def test_the_watch_checks_a_profile_with_other_sites_on_its_router(watched):
    watched["profile"] = profile(HOME, sites=("localhost", "example.com"))
    assert network.check(None, record(), reader=at(HOME), clock=lambda: 0.0) == ""
    assert "isn't on one of" in network.check(None, record(), reader=at(CAFE),
                                              clock=lambda: 1.0)


# -- the system readers' messages ---------------------------------------------------------------

def attr(kind, value):
    return struct.pack("=HH", 4 + len(value), kind) + value + b"\0" * (-len(value) % 4)


def rtmsg(family, kind=1, attrs=b""):
    return struct.pack("=BBBBBBBBI", family, 32, 0, 0, 254, 0, 0, kind, 0) + attrs


def test_a_netlink_route_gives_its_interface_and_router():
    gw = socket.inet_pton(socket.AF_INET, "192.168.1.1")
    body = rtmsg(socket.AF_INET, attrs=attr(4, struct.pack("=I", 2)) + attr(5, gw))
    assert network.parse_route(body) == [(2, "192.168.1.1")]
    tunnel = rtmsg(socket.AF_INET, attrs=attr(4, struct.pack("=I", 7)))
    assert network.parse_route(tunnel) == [(7, "")]
    assert network.parse_route(rtmsg(socket.AF_INET, kind=7)) is None
    via = struct.pack("=H", socket.AF_INET6) + socket.inet_pton(socket.AF_INET6, "fe80::1")
    assert network.parse_route(rtmsg(socket.AF_INET, attrs=attr(4, struct.pack(
        "=I", 2)) + attr(18, via))) == [(2, "fe80::1")]


def test_a_netlink_multipath_route_gives_each_hop():
    hops = b""
    for index, gateway in ((2, "192.168.1.1"), (3, "192.168.2.1")):
        inner = attr(5, socket.inet_pton(socket.AF_INET, gateway))
        hops += struct.pack("=HBBi", 8 + len(inner), 0, 0, index) + inner
    body = rtmsg(socket.AF_INET, attrs=attr(9, hops))
    assert network.parse_route(body) == [(2, "192.168.1.1"), (3, "192.168.2.1")]


def test_a_netlink_neighbour_gives_its_link_address():
    body = struct.pack("=BBHiHBB", socket.AF_INET, 0, 0, 2, 0x04, 0, 1)
    body += attr(1, socket.inet_pton(socket.AF_INET, "192.168.1.1"))
    body += attr(2, bytes.fromhex(HOME.replace(":", "")))
    assert network.parse_neighbour(body) == (socket.AF_INET, 2, "192.168.1.1", HOME, 0x04)


def test_a_routing_socket_reply_gives_its_addresses():
    gateway = struct.pack("=BBH4s8x", 16, socket.AF_INET, 0,
                          socket.inet_pton(socket.AF_INET, "192.168.1.1"))
    link = struct.pack("=BBHBBBB", 20, 18, 4, 6, 3, 6, 0) + b"en0" + bytes.fromhex(
        HOME.replace(":", "")) + b"\0" * 3
    found = network.parse_sockaddrs(gateway + link, 0x2 | 0x10)
    assert network.sockaddr_address(found[0x2]) == ("192.168.1.1", 0)
    assert network.sockaddr_link(found[0x10]) == HOME
    scoped = struct.pack("=BBHI16sI", 28, 30, 0, 0, bytes.fromhex(
        "fe800004000000000000000000000001"), 0)
    assert network.sockaddr_address(scoped) == ("fe80::1", 4)
    empty = struct.pack("=BBHBBBB", 12, 18, 4, 6, 0, 0, 0) + b"\0" * 5
    assert network.sockaddr_link(empty) == ""


class RouteSocket:
    """A routing socket whose send fails with `refused`, or whose reply carries `error`."""

    def __init__(self, refused=0, error=0):
        self.refused, self.error = refused, error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def settimeout(self, seconds):
        pass

    def send(self, data):
        if self.refused:
            raise OSError(self.refused, "refused")

    def recv(self, size):
        return network._RT_HEADER.pack(network._RT_HEADER.size, 5, 4, 0, 0, 0,
                                       os.getpid(), 1, self.error, 0, 0)


MAC_ERRNO = SimpleNamespace(ENETUNREACH=51, EHOSTUNREACH=65, ESRCH=3)


def route_socket(monkeypatch, **found):
    monkeypatch.setattr(network, "errno", MAC_ERRNO)
    monkeypatch.setattr(network, "socket", SimpleNamespace(
        **{**vars(socket), "socket": lambda *args: RouteSocket(**found)}))


@pytest.mark.parametrize("found", [{"refused": 51}, {"refused": 65}, {"refused": 3},
                                   {"error": 51}, {"error": 65}, {"error": 3}])
def test_a_routing_socket_with_no_route_reads_by_the_systems_own_numbers(monkeypatch,
                                                                         found):
    route_socket(monkeypatch, **found)
    assert network.MacReader().route("ipv4") is None


@pytest.mark.parametrize("found", [{"refused": 101}, {"error": 113}])
def test_a_routing_socket_error_of_another_kind_is_raised(monkeypatch, found):
    route_socket(monkeypatch, **found)
    with pytest.raises(OSError):
        network.MacReader().route("ipv4")


# -- the networks' config -------------------------------------------------------------------------

def table(**more):
    return {"engine": "chrome", "dir": os.path.abspath("/made/up/store"),
            "sites": ["example.com"], **more}


def test_a_network_record_reads_as_one():
    policy = settings.read(path="/made/up/none.toml", env={})
    found = settings.check_profile(policy, "work", table(networks=[
        {"label": "home", "link": HOME, "routers": ["192.168.1.1", "fe80::1"],
         "at": "2026-12-23T00:00:00Z"}]))
    assert found.networks == (settings.Network("home", HOME, ("192.168.1.1", "fe80::1"),
                                               "2026-12-23T00:00:00Z"),)


@pytest.mark.parametrize("entry", [
    "home", {"link": HOME}, {"label": "home"}, {"label": "", "link": HOME},
    {"label": "home", "link": "0a-1b-2c-3d-4e-5f"}, {"label": "home", "link": HOME.upper()},
    {"label": "home", "link": HOME, "routers": ["router"]},
    {"label": "home", "link": HOME, "router": "192.168.1.1"}])
def test_a_network_record_out_of_shape_is_refused(entry):
    from moxi.config import ConfigError

    policy = settings.read(path="/made/up/none.toml", env={})
    with pytest.raises(ConfigError, match="networks"):
        settings.check_profile(policy, "work", table(networks=[entry]))


# -- record-network and an agent's open --------------------------------------------------------

@pytest.fixture
def run(account_places, monkeypatch, capsys):
    monkeypatch.setattr(cli, "act_places", lambda: account_places)
    monkeypatch.setattr(cli, "read_places", lambda: account_places)
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId(MACHINE_ID))
    readers = {"now": at(HOME)}
    monkeypatch.setattr(network, "system_reader", lambda system=None: readers["now"])

    def run(*words, agent=False):
        monkeypatch.setattr(cli, "_PERSON", lambda: not agent)
        monkeypatch.setattr(cli, "_FIND", lambda: AGENT if agent else NONE_FOUND)
        code = cli.main([str(word) for word in words])
        out = capsys.readouterr()
        return code, out.out, out.err
    run.readers = readers
    return run


@pytest.fixture
def added(run, account_places, make_store):
    store = make_store(account_places.home / "stores" / "work", {"Default": ["111"]})
    assert run("add", "work", "--dir", store, "--engine", "chrome", "--site",
               "example.com")[0] == 0
    return store


def networks(account_places):
    return settings.read_at(account_places).profile("work").networks


def test_networks_are_recorded_in_turn_by_the_person(run, account_places, added):
    code, out, _ = run("record-network", "work", "--label", "home")
    assert code == 0 and f"recorded network home for profile work: router 192.168.1.1 " \
                         f"({HOME})" in out
    code, out, _ = run("record-network", "work", "--label", "again")
    assert code == 0 and "records this network already" in out
    run.readers["now"] = at(OFFICE, "10.0.0.1", v6=OFFICE)
    assert run("record-network", "work", "--label", "office")[0] == 0
    found = networks(account_places)
    assert [(one.label, one.link, one.routers) for one in found] == [
        ("home", HOME, ("192.168.1.1",)), ("office", OFFICE, ("10.0.0.1", "fe80::1"))]
    lines = [one for one in cli.audit.read_history(account_places).lines
             if one.act == "record-network"]
    assert [(one.by, one.detail["label"]) for one in lines] == [("person", "home"),
                                                                 ("person", "office")]
    code, out, _ = run("show", "work")
    assert f"networks: home ({HOME}), office ({OFFICE})" in out


def test_an_agents_record_network_changes_nothing_and_names_the_command(run,
                                                                        account_places,
                                                                        added):
    code, _, err = run("record-network", "work", "--label", "home", agent=True)
    assert code == 3 and "moxi browsers record-network work --label home" in err
    assert networks(account_places) == ()


def test_record_network_refuses_a_vpn_it_cant_record(run, account_places, added):
    run.readers["now"] = Fake({"ipv4": [(7, "")]})
    code, _, err = run("record-network", "work", "--label", "vpn")
    assert code == 3 and "can't be recorded" in err and "Nothing has changed" in err
    assert networks(account_places) == ()


def test_record_network_refuses_a_network_that_changed_meanwhile(run, account_places,
                                                                 added, monkeypatch):
    readers = iter([at(HOME), at(CAFE)])
    monkeypatch.setattr(network, "system_reader", lambda system=None: next(readers))
    code, _, err = run("record-network", "work", "--label", "home")
    assert code == 3 and "network changed while the command ran" in err
    assert networks(account_places) == ()


def test_an_agents_open_waits_for_a_recorded_network(run, account_places, added):
    code, _, err = run("open", "work", "https://example.com/", agent=True)
    assert code == 3 and "no recorded network" in err
    assert "moxi browsers record-network work --label LABEL" in err
    assert run("record-network", "work", "--label", "home")[0] == 0
    code, _, err = run("open", "work", "https://example.com/", agent=True)
    assert code == 3 and "no recorded network" not in err
    assert "the profile-open guard is off" in err
    run.readers["now"] = at(CAFE)
    code, _, err = run("open", "work", "https://example.com/", agent=True)
    assert code == 3 and "isn't on one of profile work's networks" in err


def test_an_agents_open_at_localhost_of_a_profile_with_other_sites_is_checked(
        run, account_places, make_store):
    store = make_store(account_places.home / "stores" / "work", {"Default": ["111"]})
    assert run("add", "work", "--dir", store, "--engine", "chrome", "--site",
               "example.com", "localhost")[0] == 0
    code, _, err = run("open", "work", "http://localhost:3000/", agent=True)
    assert code == 3 and "has sites that aren't on this computer (example.com)" in err
    assert "no recorded network" in err and "Nothing was opened" in err


# -- the doctor ---------------------------------------------------------------------------------

@pytest.fixture
def all_ready(monkeypatch):
    ready = SimpleNamespace(ready=lambda places, session: "", check=lambda p, r: "")
    monkeypatch.setattr(launch, "_optional", lambda name: ready)
    monkeypatch.setattr(display, "status", lambda places: display.Status(
        "", available=True, detail="stand-in"))


def test_the_doctors_open_row_names_a_guard_that_is_off(account_places, all_ready,
                                                       monkeypatch):
    off = SimpleNamespace(guard_profile_open=False)
    row = doctor.check_open(account_places, off)
    assert row.state == "off" and "the profile-open guard is off" in row.detail
    monkeypatch.setattr("moxi.modules.available", lambda name: True)
    monkeypatch.setattr(doctor.guard, "guard_state", lambda: (None, None))
    on = SimpleNamespace(guard_profile_open=True)
    assert "turns doesn't run it" in doctor.check_open(account_places, on).detail
    monkeypatch.setattr(doctor.guard, "guard_state",
                        lambda: (SimpleNamespace(by=("config",)), None))
    assert doctor.check_open(account_places, on).state == "ok"


def _record_words(name: str) -> str:
    from moxi.terminal import pasted_line

    line = pasted_line(["moxi", "browsers", "record-network", name, "--label", "LABEL"])
    return (f"this computer's network with {line}, giving it a name in place of LABEL. "
            f"For this command, {doctor.PERSON_RUNS}")


NO_ROUTER_WORDS = ("If a full-tunnel VPN or exit node is supplying the route without a "
                   "router, switch to a route with a router you can record")
NETWORK_REFUSAL = "agents may be refused when opening profiles with sites off this computer"
MISSING_NETWORK = ("A profile has no recorded match for this computer's network, so an agent "
                   "can't open it if it has any sites off this computer")


def test_the_doctors_network_row(run, account_places, added, make_store, monkeypatch):
    from moxi.terminal import pasted_line

    def parts():
        row = doctor.check_network(account_places, settings.read_at(account_places))
        return row.state, row.problem, row.fix_words, row.fix_command

    policy = settings.read_at(account_places)
    row = doctor.check_network(account_places, policy)
    assert row.state == "warn" and "no recorded network" in row.detail
    record_work = f"Record {_record_words('work')}"
    assert parts() == ("warn", MISSING_NETWORK, record_work, None)
    assert run("record-network", "work", "--label", "home")[0] == 0
    row = doctor.check_network(account_places, settings.read_at(account_places))
    assert row.state == "ok" and row.detail.startswith("work on home")
    run.readers["now"] = at(OFFICE)
    assert parts() == ("warn", MISSING_NETWORK, record_work, None)
    run.readers["now"] = Fake({"ipv4": [(7, "")]})
    row = doctor.check_network(account_places, settings.read_at(account_places))
    assert row.state == "warn" and "can't be recorded" in row.detail
    assert parts() == ("warn", f"A default route has no router, so {NETWORK_REFUSAL}",
                       NO_ROUTER_WORDS, None)

    from dataclasses import replace

    work = settings.read_at(account_places).profile("work")
    mixed_sites = replace(work, sites=("localhost", "example.com"))
    local = replace(work, sites=("localhost",), networks=())
    reader = Fake({"ipv4": [(2, "192.168.1.1")]},
                  after_nudge={"192.168.1.1": (HOME, network.FRESH)})
    run.readers["now"] = reader
    assert parts() == (
        "warn", f"A router's link address is missing, so {NETWORK_REFUSAL}",
        "Check that the router is reachable. An agent's open asks the router again if its "
        "link address is missing", None)
    assert reader.nudged == []
    assert network.problem(mixed_sites, "http://localhost", reader=reader) == ""
    assert reader.nudged == ["192.168.1.1"]
    assert network.problem(local, "http://localhost", reader=Fake({})) == ""
    assert "is checked for an open at localhost too" in network.problem(
        mixed_sites, "http://localhost", reader=Fake({}))

    run.readers["now"] = Fake({})
    assert parts() == (
        "warn", "The check found no default route, which agents need to open profiles with "
        "sites off this computer", "Restore a default route through a router you can "
        "reach, then check again", None)
    run.readers["now"] = Fake({"ipv4": OSError("refused")})
    assert parts() == (
        "warn", "The check couldn't read this computer's network, so agents may be refused "
        "when opening profiles with sites off this computer", None, None)
    run.readers["now"] = at(HOME)
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId("f" * 32))
    machine_line = pasted_line(["moxi", "browsers", "show", "work", "--machine-id"])
    assert parts() == ("warn", "A profile doesn't list this computer among its machines, so "
                       "agents can't open it here", "Print this computer's id, then add it to "
                       "the machines of work in browsers' config", machine_line)
    assert run("show", "work", "--machine-id", agent=True)[1].strip() == "f" * 32
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId("", "no id file"))
    assert parts() == ("warn", "This computer's id can't be read, so agents can't open a "
                       "profile here", f"Make this computer's id readable, then print it with "
                       f"{machine_line} and add it to the machines of work in browsers' "
                       "config", None)
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId(MACHINE_ID))
    other = make_store(account_places.home / "stores" / "other", {"Default": ["222"]})
    assert run("add", "other", "--dir", other, "--engine", "chrome", "--site",
               "example.com")[0] == 0
    run.readers["now"] = Fake({"ipv4": [(7, "")]})
    assert parts() == (
        "warn", "Some profiles have no recorded match for this computer's network and "
        "a default route has no router", f"{NO_ROUTER_WORDS}. Once "
        f"the network can be identified, record {_record_words('other')}", None)
    run.readers["now"] = at(HOME)
    assert parts() == ("warn", MISSING_NETWORK, f"Record {_record_words('other')}", None)
    monkeypatch.setattr(machine, "granted", lambda profile, found: profile.name != "work")
    assert parts() == (
        "warn", "Some profiles omit this computer from their machines and some profiles "
        "have no recorded match for this computer's network", f"Print this computer's id "
        f"with {machine_line}, then add it to the machines of work in browsers' config. "
        f"Record {_record_words('other')}", None)
    assert run("show", "work", "--machine-id", agent=True)[1].strip() == MACHINE_ID
    assert run("record-network", "other", "--label", "home")[0] == 0
    monkeypatch.setattr(machine, "granted", lambda profile, found: False)
    assert parts() == (
        "warn", "Some profiles don't list this computer among their machines, so agents "
        f"can't open them here", f"Print this computer's id with {machine_line}, then add it "
        "to the machines of work and other in browsers' config", None)
    assert run("show", "work", "--machine-id", agent=True)[1].strip() == MACHINE_ID
