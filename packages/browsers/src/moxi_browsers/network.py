"""The network this computer is on, by the router its web traffic goes through.

An agent's open of a profile needs the network to be one of the profile's `networks`, the
router records `moxi browsers record-network` adds. A record holds the router's link
address (its hardware address), not this computer's adapter, so cable and Wi-Fi through
one router are one network, and a replaced router is a new one.

`read()` reads the web route of each address family: the route this computer's own table
picks for a destination on the Internet (`PROBES`, two documentation addresses looked up
in the table and never sent to), which is the default route, or what a VPN put in its
place. Routes that don't carry that traffic, such as Tailscale's own or Docker's, don't
count. A family with no such route carries no web traffic and is left out. For each route
it finds the router and, in the neighbour table, the router's link address. An entry that
is missing, or stale and not one the caller allows, is resolved first: a UDP datagram to
the router's discard port makes the system ask for it, and the table is read again for
up to `RESOLVE_S`. A route that goes through an interface with no router, as a full-tunnel
VPN's or an exit node's does, has no link address, so it can't be recorded and no agent's
open passes while it is on. Linux is read through netlink, macOS through a routing socket,
Windows through the IP Helper functions (`GetBestRoute2`, `GetIpNetEntry2`,
`ResolveIpNetEntry2`); no outside service is asked.

`problem(profile, url)` is the check of an agent's open: "" when it may go on, else why
not. A profile whose sites are all on this computer (`local_only`: `localhost` and
loopback addresses) needs no network and isn't checked; any other profile is, also for an
open at `localhost`, as the page it is on can turn to one of its other sites between two
of the watch's polls. A destination on the local network has no router of its own, so the
web route's router is checked for it as for any other: the check never depends on the
destination.
Each family's route must go through a recorded router; a profile with no record has no
agent's open. A route that can't be read, one with no router and a router with no link
address all refuse.

`check(places, record)` is the supervisor's watch callback (`launch.WATCHES`), polled
while an agent's browser is open: it reads the routes again, for a profile that isn't
`local_only`, and answers why the browser must close, or "". A moment with no web route at all, as when a cable is pulled and Wi-Fi
takes over, is let pass for `GRACE_S`; a route through another router closes at once.
`ready(places, session)` says whether this system's routes can be read at all.

The check can't tell a network made to look like a recorded one, and it says nothing of
where the traffic leaves for the Internet.
"""

from __future__ import annotations

import errno
import ipaddress
import socket
import struct
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from . import urls

#: The address families, in the order they are read, and how each is named.
FAMILIES = ("ipv4", "ipv6")
WORDS = {"ipv4": "IPv4", "ipv6": "IPv6"}
#: The destination each family's web route is looked up for: documentation addresses,
#: which no route but the default one covers. Nothing is sent to them.
PROBES = {"ipv4": "192.0.2.1", "ipv6": "2001:db8::1"}
#: How long a missing or stale neighbour entry is waited for after the router is asked.
RESOLVE_S = 2.0
#: How often the neighbour table is read while waiting.
RESOLVE_POLL_S = 0.1
#: How long an open browser outlasts having no web route at all.
GRACE_S = 10.0
#: How long the watch reuses the config it read.
CONFIG_S = 5.0
#: The port a resolving datagram goes to: the discard service, which needs no answer.
DISCARD_PORT = 9
#: The command that records the network this computer is on now.
RECORD_COMMAND = "moxi browsers record-network {name} --label LABEL"
#: The neighbour states a reader gives.
FRESH, STALE, NONE = "fresh", "stale", "none"


class Unsupported(Exception):
    """This system's routes can't be read."""


@dataclass(frozen=True)
class Route:
    """One family's web route: the interface, its router and the router's link address
    (lower case, colon-separated). `problem` says why it can't be checked, "" when it
    can."""

    family: str
    interface: str
    router: str = ""
    link: str = ""
    problem: str = ""

    def shown(self) -> str:
        return f"{WORDS[self.family]} router {self.router} ({self.link}) on {self.interface}"


@dataclass(frozen=True)
class Reading:
    """The web routes read at one moment, one per family that has one. `problem` says why
    they couldn't be read, "" when they could."""

    routes: tuple[Route, ...] = ()
    problem: str = ""

    @property
    def links(self) -> tuple[str, ...]:
        """The routers' link addresses, each once, in the routes' order."""
        return tuple(dict.fromkeys(one.link for one in self.routes if one.link))

    def problems(self) -> list[str]:
        """Why this reading can't be recorded or checked; empty when it can."""
        if self.problem:
            return [self.problem]
        if not self.routes:
            return ["this computer has no web route of either address family, so the "
                    "network it is on can't be told"]
        return [one.problem for one in self.routes if one.problem]

    def same(self, other: Reading) -> bool:
        """Whether `other` read the same routers and problems."""
        def key(found):
            return (found.problem, tuple((one.family, one.router, one.link, one.problem)
                                         for one in found.routes))
        return key(self) == key(other)


# -- reading the routes --------------------------------------------------------------------

def read(*, allowed: Iterable[str] = (), reader=None, resolve: bool = True,
         resolve_s: float = RESOLVE_S, sleep: Callable[[float], None] = time.sleep,
         clock: Callable[[], float] = time.monotonic) -> Reading:
    """Each family's web route, its router and the router's link address (module doc).
    A neighbour entry that is missing, or stale and not in `allowed`, is resolved first;
    with `resolve` false it is taken as it is, and nothing is sent. `reader` is this system's (`system_reader()`) unless a test gives one."""
    allowed = frozenset(allowed)
    if reader is None:
        try:
            reader = system_reader()
        except Unsupported as exc:
            return Reading(problem=str(exc))
    routes = []
    for family in FAMILIES:
        try:
            hops = reader.route(family)
        except OSError as exc:
            return Reading(tuple(routes), f"this computer's {WORDS[family]} route can't be "
                                          f"read ({exc})")
        for index, router in hops or ():
            name = interface_name(index)
            if not router:
                routes.append(Route(family, name, problem=(
                    f"this computer's {WORDS[family]} web route goes through {name} with no "
                    "router: a VPN or an exit node that carries all traffic has no router "
                    "with a link address, so that network can't be recorded and agents "
                    "can't open a profile while it is on")))
                continue
            try:
                link = (_resolve(reader, family, router, index, allowed, resolve_s, sleep,
                                 clock) if resolve
                        else reader.neighbour(family, router, index)[0])
            except OSError as exc:
                return Reading(tuple(routes), f"the neighbour table can't be read ({exc})")
            if not link:
                routes.append(Route(family, name, router, problem=(
                    f"this computer's {WORDS[family]} router {router} on {name} gives no "
                    "link address, so the network can't be told: it doesn't answer, or "
                    "the route has no router with a link address, as a VPN's often "
                    "hasn't")))
                continue
            routes.append(Route(family, name, router, link))
    return Reading(tuple(routes))


def _resolve(reader, family, router, index, allowed, resolve_s, sleep, clock) -> str:
    link, state = reader.neighbour(family, router, index)
    if link and (state == FRESH or link in allowed):
        return link
    reader.nudge(family, router, index)
    deadline = clock() + resolve_s
    while True:
        found, state = reader.neighbour(family, router, index)
        if found and (state == FRESH or found in allowed):
            return found
        if clock() >= deadline:
            return found or link
        sleep(RESOLVE_POLL_S)


def interface_name(index: int) -> str:
    """The name of interface `index`, or its number when the system gives none."""
    try:
        return socket.if_indextoname(index)
    except (OSError, OverflowError, ValueError):
        return f"interface {index}"


def link_text(raw: bytes) -> str:
    """A link address as text, lower case and colon-separated; "" for none or zeros."""
    return ":".join(f"{byte:02x}" for byte in raw) if any(raw) else ""


def udp_nudge(family: str, router: str, index: int) -> None:
    """Sends one empty UDP datagram to `router`'s discard port, so the system resolves
    the router's link address; what comes of it is not waited for."""
    if family == "ipv4":
        kind, address = socket.AF_INET, (router, DISCARD_PORT)
    else:
        scope = index if ipaddress.IPv6Address(router).is_link_local else 0
        kind, address = socket.AF_INET6, (router, DISCARD_PORT, 0, scope)
    try:
        with socket.socket(kind, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0)
            sock.sendto(b"", address)
    except OSError:
        pass


def system_reader(system: str | None = None):
    """This system's route reader; raises `Unsupported` where routes can't be read."""
    system = sys.platform if system is None else system
    if system.startswith("linux"):
        return LinuxReader()
    if system == "darwin":
        return MacReader()
    if system == "win32":
        return WindowsReader()
    raise Unsupported(f"browsers can't read this system's ({system}) routes")


# -- Linux: netlink ------------------------------------------------------------------------

_NL_HEADER = struct.Struct("=IHHII")
_NLMSG_ERROR, _NLMSG_DONE = 2, 3
_NLM_F_REQUEST, _NLM_F_DUMP = 0x1, 0x300
_RTM_NEWROUTE, _RTM_GETROUTE = 24, 26
_RTM_NEWNEIGH, _RTM_GETNEIGH = 28, 30
_RTA_DST, _RTA_OIF, _RTA_GATEWAY, _RTA_MULTIPATH, _RTA_VIA = 1, 4, 5, 9, 18
_NDA_DST, _NDA_LLADDR = 1, 2
_RTN_UNICAST = 1
_NUD_FRESH = 0x02 | 0x80  # reachable, permanent
_NUD_STALE = 0x04 | 0x08 | 0x10  # stale, delay, probe
def _no_route(number: int | None) -> bool:
    """Whether a route lookup's error `number` means the family has no route, by this
    system's own numbers: ENETUNREACH, EHOSTUNREACH, ESRCH."""
    return number in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ESRCH)


def _family_number(family: str) -> int:
    return socket.AF_INET if family == "ipv4" else socket.AF_INET6


def _attributes(data: bytes, offset: int = 0) -> list[tuple[int, bytes]]:
    out = []
    while offset + 4 <= len(data):
        length, kind = struct.unpack_from("=HH", data, offset)
        if length < 4:
            break
        out.append((kind & 0x3FFF, data[offset + 4:offset + length]))
        offset += (length + 3) & ~3
    return out


def _address(family: int, raw: bytes) -> str:
    return socket.inet_ntop(family, raw)


def parse_route(payload: bytes) -> list[tuple[int, str]] | None:
    """The hops (interface, router or "") of an RTM_NEWROUTE message's payload, or None
    for a route that carries nothing (unreachable, blackhole, prohibit)."""
    family, *_rest, kind, _flags = struct.unpack_from("=BBBBBBBBI", payload)
    if kind != _RTN_UNICAST:
        return None
    attrs = dict(_attributes(payload, 12))
    if _RTA_MULTIPATH in attrs:
        hops, data, offset = [], attrs[_RTA_MULTIPATH], 0
        while offset + 8 <= len(data):
            length, _flags, _hops, index = struct.unpack_from("=HBBi", data, offset)
            if length < 8:
                break
            inner = dict(_attributes(data[offset + 8:offset + length]))
            hops.append((index, _gateway(family, inner)))
            offset += (length + 3) & ~3
        return hops
    index = struct.unpack("=I", attrs[_RTA_OIF])[0] if _RTA_OIF in attrs else 0
    return [(index, _gateway(family, attrs))]


def _gateway(family: int, attrs: dict) -> str:
    if _RTA_GATEWAY in attrs:
        return _address(family, attrs[_RTA_GATEWAY])
    if _RTA_VIA in attrs:
        via = attrs[_RTA_VIA]
        return _address(struct.unpack_from("=H", via)[0], via[2:])
    return ""


def parse_neighbour(payload: bytes) -> tuple[int, int, str, str, int]:
    """An RTM_NEWNEIGH payload's family, interface, address, link address and state."""
    family, _p1, _p2, index, state, _flags, _kind = struct.unpack_from("=BBHiHBB", payload)
    attrs = dict(_attributes(payload, 12))
    dst = _address(family, attrs[_NDA_DST]) if _NDA_DST in attrs else ""
    return family, index, dst, link_text(attrs.get(_NDA_LLADDR, b"")), state


class LinuxReader:
    """Routes and neighbours through a netlink socket of the routing family."""

    def __init__(self):
        if not hasattr(socket, "AF_NETLINK"):
            raise Unsupported("this system has no netlink socket to read routes through")
        self._seq = 0

    def _ask(self, kind: int, flags: int, payload: bytes) -> list[tuple[int, bytes]]:
        self._seq += 1
        seq = self._seq
        with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 0) as sock:
            sock.settimeout(5)
            sock.bind((0, 0))
            sock.send(_NL_HEADER.pack(_NL_HEADER.size + len(payload), kind,
                                      _NLM_F_REQUEST | flags, seq, 0) + payload)
            out = []
            while True:
                data = sock.recv(1 << 16)
                offset = 0
                while offset + _NL_HEADER.size <= len(data):
                    length, mtype, _f, mseq, _pid = _NL_HEADER.unpack_from(data, offset)
                    if length < _NL_HEADER.size:
                        return out
                    body = data[offset + _NL_HEADER.size:offset + length]
                    offset += (length + 3) & ~3
                    if mseq != seq:
                        continue
                    if mtype == _NLMSG_DONE:
                        return out
                    if mtype == _NLMSG_ERROR:
                        error = -struct.unpack_from("=i", body)[0]
                        if error:
                            raise OSError(error, _strerror(error))
                        return out
                    out.append((mtype, body))
                    if not flags & _NLM_F_DUMP:
                        return out

    def route(self, family: str):
        number = _family_number(family)
        raw = socket.inet_pton(number, PROBES[family])
        payload = struct.pack("=BBBBBBBBI", number, len(raw) * 8, 0, 0, 0, 0, 0, 0, 0)
        payload += struct.pack("=HH", 4 + len(raw), _RTA_DST) + raw
        try:
            found = self._ask(_RTM_GETROUTE, 0, payload)
        except OSError as exc:
            if _no_route(exc.errno):
                return None
            raise
        for mtype, body in found:
            if mtype == _RTM_NEWROUTE:
                return parse_route(body)
        return None

    def neighbour(self, family: str, router: str, index: int) -> tuple[str, str]:
        number = _family_number(family)
        want = ipaddress.ip_address(router)
        payload = struct.pack("=BBHiHBB", number, 0, 0, 0, 0, 0, 0)
        for mtype, body in self._ask(_RTM_GETNEIGH, _NLM_F_DUMP, payload):
            if mtype != _RTM_NEWNEIGH:
                continue
            fam, where, dst, link, state = parse_neighbour(body)
            if fam != number or where != index or not dst or ipaddress.ip_address(
                    dst) != want:
                continue
            if state & _NUD_FRESH:
                return link, FRESH if link else NONE
            return link, STALE if link and state & _NUD_STALE else NONE
        return "", NONE

    def nudge(self, family: str, router: str, index: int) -> None:
        udp_nudge(family, router, index)


def _strerror(error: int) -> str:
    import os

    return os.strerror(error)


# -- macOS: a routing socket ---------------------------------------------------------------

#: The routing message header, its 56 bytes of metrics left as padding.
_RT_HEADER = struct.Struct("=HBBH2xiiiiiiI56x")
_RTM_VERSION, _RTM_GET = 5, 4
_RTF_UP, _RTF_GATEWAY, _RTF_HOST, _RTF_STATIC, _RTF_LLINFO = 0x1, 0x2, 0x4, 0x800, 0x400
_RTA_BITS = 8
_MAC_RTA_DST, _MAC_RTA_GATEWAY, _MAC_RTA_IFP = 0x1, 0x2, 0x10
_AF_ROUTE, _AF_LINK, _MAC_AF_INET6 = 17, 18, 30


def _sockaddr(family: str, address: str, scope: int = 0) -> bytes:
    if family == "ipv4":
        return struct.pack("=BBH4s8x", 16, socket.AF_INET, 0,
                           socket.inet_pton(socket.AF_INET, address))
    raw = bytearray(socket.inet_pton(socket.AF_INET6, address))
    if scope and raw[0] == 0xFE and raw[1] & 0xC0 == 0x80:
        raw[2:4] = scope.to_bytes(2, "big")  # the kernel's own form of a link-local scope
    return struct.pack("=BBHI16sI", 28, _MAC_AF_INET6, 0, 0, bytes(raw), scope)


def parse_sockaddrs(data: bytes, addrs: int) -> dict[int, bytes]:
    """The socket addresses after a routing message's header, by the bit that names each."""
    out, offset = {}, 0
    for bit in range(_RTA_BITS):
        if not addrs & (1 << bit):
            continue
        length = data[offset] if offset < len(data) else 0
        out[1 << bit] = data[offset:offset + max(length, 1)]
        offset += ((length + 3) & ~3) if length else 4
    return out


def sockaddr_address(raw: bytes) -> tuple[str, int] | None:
    """An IPv4 or IPv6 socket address's address and the link-local scope it carries."""
    if len(raw) >= 8 and raw[1] == socket.AF_INET:
        return socket.inet_ntop(socket.AF_INET, raw[4:8]), 0
    if len(raw) >= 24 and raw[1] == _MAC_AF_INET6:
        addr = bytearray(raw[8:24])
        scope = 0
        if addr[0] == 0xFE and addr[1] & 0xC0 == 0x80:
            scope = int.from_bytes(addr[2:4], "big")
            addr[2:4] = b"\0\0"
        return socket.inet_ntop(socket.AF_INET6, bytes(addr)), scope
    return None


def sockaddr_link(raw: bytes) -> str | None:
    """A link-layer socket address's link address ("" for none), or None for another
    kind of address."""
    if len(raw) < 8 or raw[1] != _AF_LINK:
        return None
    nlen, alen = raw[5], raw[6]
    return link_text(raw[8 + nlen:8 + nlen + alen])


class MacReader:
    """Routes and neighbours through a routing socket, as `route get` reads them."""

    def __init__(self):
        self._seq = 0

    def _get(self, family: str, address: str, scope: int = 0):
        import os

        self._seq += 1
        body = _sockaddr(family, address, scope)
        header = _RT_HEADER.pack(_RT_HEADER.size + len(body), _RTM_VERSION, _RTM_GET, 0,
                                 _RTF_UP | _RTF_HOST | _RTF_STATIC,
                                 _MAC_RTA_DST | _MAC_RTA_IFP, 0, self._seq, 0, 0, 0)
        try:
            sock = socket.socket(_AF_ROUTE, socket.SOCK_RAW, 0)
        except OSError as exc:
            raise Unsupported(f"the routing socket can't be opened ({exc})") from None
        with sock:
            sock.settimeout(5)
            try:
                sock.send(header + body)
            except OSError as exc:
                if _no_route(exc.errno):
                    return None
                raise
            while True:
                data = sock.recv(1 << 16)
                if len(data) < _RT_HEADER.size:
                    continue
                (_len, _ver, kind, index, flags, addrs, pid, seq, error, _use,
                 _inits) = _RT_HEADER.unpack_from(data)
                if kind != _RTM_GET or pid != os.getpid() or seq != self._seq:
                    continue
                if error:
                    if _no_route(error):
                        return None
                    raise OSError(error, os.strerror(error))
                return index, flags, parse_sockaddrs(data[_RT_HEADER.size:], addrs)

    def route(self, family: str):
        found = self._get(family, PROBES[family])
        if found is None:
            return None
        index, flags, addrs = found
        gateway = addrs.get(_MAC_RTA_GATEWAY, b"")
        if flags & _RTF_GATEWAY:
            parsed = sockaddr_address(gateway)
            if parsed is not None:
                return [(index, parsed[0])]
        return [(index, "")]

    def neighbour(self, family: str, router: str, index: int) -> tuple[str, str]:
        found = self._get(family, router, index)
        if found is None:
            return "", NONE
        _index, flags, addrs = found
        if not flags & _RTF_LLINFO:
            return "", NONE
        link = sockaddr_link(addrs.get(_MAC_RTA_GATEWAY, b""))
        return (link, FRESH) if link else ("", NONE)

    def nudge(self, family: str, router: str, index: int) -> None:
        udp_nudge(family, router, index)


# -- Windows: IP Helper --------------------------------------------------------------------

_WIN_AF_INET6 = 23
_ERROR_NOT_FOUND = 1168
_WIN_NO_ROUTE = frozenset({_ERROR_NOT_FOUND, 1231, 1232})  # not found, net/host unreachable
_NLNS_FRESH = frozenset({5, 6})  # reachable, permanent
_NLNS_STALE = frozenset({2, 3, 4})  # probe, delay, stale


@dataclass
class _WinApi:
    ctypes: object = None
    iphlpapi: object = None
    types: dict = field(default_factory=dict)


def _win_api() -> _WinApi:
    import ctypes

    class SOCKADDR_IN(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("sin_family", ctypes.c_ushort), ("sin_port", ctypes.c_ushort),
                    ("sin_addr", ctypes.c_ubyte * 4), ("sin_zero", ctypes.c_ubyte * 8)]

    class SOCKADDR_IN6(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("sin6_family", ctypes.c_ushort), ("sin6_port", ctypes.c_ushort),
                    ("sin6_flowinfo", ctypes.c_uint32), ("sin6_addr", ctypes.c_ubyte * 16),
                    ("sin6_scope_id", ctypes.c_uint32)]

    class SOCKADDR_INET(ctypes.Union):  # noqa: N801 -- Win32 structure name
        _fields_ = [("Ipv4", SOCKADDR_IN), ("Ipv6", SOCKADDR_IN6),
                    ("si_family", ctypes.c_ushort)]

    class IP_ADDRESS_PREFIX(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("Prefix", SOCKADDR_INET), ("PrefixLength", ctypes.c_ubyte)]

    class MIB_IPFORWARD_ROW2(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("InterfaceLuid", ctypes.c_uint64), ("InterfaceIndex", ctypes.c_uint32),
                    ("DestinationPrefix", IP_ADDRESS_PREFIX), ("NextHop", SOCKADDR_INET),
                    ("SitePrefixLength", ctypes.c_ubyte), ("ValidLifetime", ctypes.c_uint32),
                    ("PreferredLifetime", ctypes.c_uint32), ("Metric", ctypes.c_uint32),
                    ("Protocol", ctypes.c_int), ("Loopback", ctypes.c_ubyte),
                    ("AutoconfigureAddress", ctypes.c_ubyte), ("Publish", ctypes.c_ubyte),
                    ("Immortal", ctypes.c_ubyte), ("Age", ctypes.c_uint32),
                    ("Origin", ctypes.c_int)]

    class MIB_IPNET_ROW2(ctypes.Structure):  # noqa: N801 -- Win32 structure name
        _fields_ = [("Address", SOCKADDR_INET), ("InterfaceIndex", ctypes.c_uint32),
                    ("InterfaceLuid", ctypes.c_uint64),
                    ("PhysicalAddress", ctypes.c_ubyte * 32),
                    ("PhysicalAddressLength", ctypes.c_uint32), ("State", ctypes.c_int),
                    ("Flags", ctypes.c_ubyte), ("ReachabilityTime", ctypes.c_uint32)]

    try:
        dll = ctypes.WinDLL("iphlpapi")
    except OSError as exc:
        raise Unsupported(f"the IP Helper library can't be loaded ({exc})") from None
    return _WinApi(ctypes, dll, {"SOCKADDR_INET": SOCKADDR_INET,
                                 "MIB_IPFORWARD_ROW2": MIB_IPFORWARD_ROW2,
                                 "MIB_IPNET_ROW2": MIB_IPNET_ROW2})


class WindowsReader:
    """Routes and neighbours through the IP Helper functions."""

    def __init__(self):
        self.api = _win_api()

    def _inet(self, family: str, address: str, index: int = 0):
        value = self.api.types["SOCKADDR_INET"]()
        if family == "ipv4":
            value.Ipv4.sin_family = socket.AF_INET
            value.Ipv4.sin_addr[:] = list(socket.inet_pton(socket.AF_INET, address))
        else:
            value.Ipv6.sin6_family = _WIN_AF_INET6
            value.Ipv6.sin6_addr[:] = list(socket.inet_pton(socket.AF_INET6, address))
            value.Ipv6.sin6_scope_id = index
        return value

    def route(self, family: str):
        c = self.api.ctypes
        row = self.api.types["MIB_IPFORWARD_ROW2"]()
        source = self.api.types["SOCKADDR_INET"]()
        dest = self._inet(family, PROBES[family])
        status = self.api.iphlpapi.GetBestRoute2(None, 0, None, c.byref(dest), 0,
                                                 c.byref(row), c.byref(source))
        if status in _WIN_NO_ROUTE:
            return None
        if status:
            raise OSError(status, f"GetBestRoute2 gave error {status}")
        hop = row.NextHop
        if family == "ipv4":
            raw = bytes(hop.Ipv4.sin_addr)
            router = socket.inet_ntop(socket.AF_INET, raw) if any(raw) else ""
        else:
            raw = bytes(hop.Ipv6.sin6_addr)
            router = socket.inet_ntop(socket.AF_INET6, raw) if any(raw) else ""
        return [(int(row.InterfaceIndex), router)]

    def _row(self, family: str, router: str, index: int):
        row = self.api.types["MIB_IPNET_ROW2"]()
        row.Address = self._inet(family, router, index)
        row.InterfaceIndex = index
        return row

    def neighbour(self, family: str, router: str, index: int) -> tuple[str, str]:
        c = self.api.ctypes
        row = self._row(family, router, index)
        status = self.api.iphlpapi.GetIpNetEntry2(c.byref(row))
        if status == _ERROR_NOT_FOUND:
            return "", NONE
        if status:
            raise OSError(status, f"GetIpNetEntry2 gave error {status}")
        link = link_text(bytes(row.PhysicalAddress)[:row.PhysicalAddressLength])
        if not link:
            return "", NONE
        if row.State in _NLNS_FRESH:
            return link, FRESH
        return (link, STALE) if row.State in _NLNS_STALE else ("", NONE)

    def nudge(self, family: str, router: str, index: int) -> None:
        row = self._row(family, router, index)
        self.api.iphlpapi.ResolveIpNetEntry2(self.api.ctypes.byref(row), None)
        udp_nudge(family, router, index)


# -- the checks ----------------------------------------------------------------------------

def loopback(host: str) -> bool:
    """Whether `host` is this computer itself: `localhost` or an address of loopback."""
    host = host.strip("[]").lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def local_only(profile) -> bool:
    """Whether every one of `profile`'s sites is on this computer (`loopback`), so neither
    an agent's open nor the watch checks its network."""
    return bool(profile.sites) and all(loopback(site) for site in profile.sites)


def allowed_links(profile) -> frozenset[str]:
    """The link addresses of the routers `profile`'s networks record."""
    return frozenset(one.link for one in profile.networks)


def profile_problem(profile, reading: Reading) -> str:
    """Why `reading` isn't one of `profile`'s networks, or ""."""
    if not profile.networks:
        return (f"profile {profile.name} has no recorded network, so agents can't open it "
                "on any; the person records the network this computer is on with: "
                + RECORD_COMMAND.format(name=profile.name))
    found = reading.problems()
    if found:
        return "; ".join(found)
    links = allowed_links(profile)
    for route in reading.routes:
        if route.link not in links:
            return (f"this computer isn't on one of profile {profile.name}'s networks: its "
                    f"{route.shown()} is none it records; the person records this network "
                    f"with: {RECORD_COMMAND.format(name=profile.name)}")
    return ""


def problem(profile, url: str = "", *, reader=None) -> str:
    """Why an agent's open of `profile` at `url` may not go on for its network, or ""
    (module doc). A `local_only` profile isn't checked, and any other is, whatever `url`."""
    if local_only(profile):
        return ""
    found = profile_problem(profile, read(allowed=allowed_links(profile), reader=reader))
    if found and url:
        try:
            address = urls.read(url)
        except urls.AddressError:
            address = None
        if address is not None and loopback(address.host):
            others = ", ".join(site for site in profile.sites if not loopback(site))
            found = (f"profile {profile.name} has sites that aren't on this computer "
                     f"({others}), so its network is checked for an open at "
                     f"{address.host} too: {found}; or use a profile whose sites are all "
                     "on this computer")
    return found


def ready(places, session) -> str:
    """Why this system's routes can't be read for an agent's open, or ""."""
    try:
        system_reader()
    except Unsupported as exc:
        return str(exc)
    return ""


#: The watch's memory, by open: (generation, the profile as last read and when, the
#: moment the routes were first found missing).
_watched: dict[str, dict] = {}


def check(places, record, *, reader=None, clock: Callable[[], float] = time.monotonic) -> str:
    """Why an agent's open browser of `record` must close for its network, or ""
    (module doc). A person's open isn't watched."""
    if record.owner.kind != "agent":
        return ""
    from moxi.config import ConfigError

    from . import settings

    now = clock()
    memory = _watched.setdefault(record.profile, {})
    if memory.get("generation") != record.generation:
        memory.clear()
        memory["generation"] = record.generation
    if "profile" not in memory or now - memory["read_at"] >= CONFIG_S:
        try:
            memory["profile"] = settings.read_at(places).profile(record.profile)
        except ConfigError as exc:
            return f"browsers' config can't be read, so the network can't be checked ({exc})"
        memory["read_at"] = now
    profile = memory["profile"]
    if profile is None:
        return f"profile {record.profile} is no longer registered"
    if local_only(profile):
        return ""
    reading = read(allowed=allowed_links(profile), reader=reader)
    if not reading.problem and not reading.routes:
        first = memory.setdefault("no_route_since", now)
        if now - first < GRACE_S:
            return ""
    else:
        memory.pop("no_route_since", None)
    return profile_problem(profile, reading)


__all__ = [
    "CONFIG_S",
    "DISCARD_PORT",
    "FAMILIES",
    "FRESH",
    "GRACE_S",
    "LinuxReader",
    "MacReader",
    "NONE",
    "PROBES",
    "RECORD_COMMAND",
    "RESOLVE_POLL_S",
    "RESOLVE_S",
    "Reading",
    "Route",
    "STALE",
    "Unsupported",
    "WORDS",
    "WindowsReader",
    "allowed_links",
    "check",
    "interface_name",
    "link_text",
    "local_only",
    "loopback",
    "parse_neighbour",
    "parse_route",
    "parse_sockaddrs",
    "problem",
    "profile_problem",
    "read",
    "ready",
    "sockaddr_address",
    "sockaddr_link",
    "system_reader",
    "udp_nudge",
]
