"""What tunnel asks an agent's own server before anyone is asked for its address: checks 4
to 6 of `moxi tunnel add services/NAME`, each on this computer alone.

- `answers(port)`: something takes a connection on `127.0.0.1:PORT`.
- `elsewhere(port, skip=...)`: each address of the computer that isn't loopback, tried at
  once, `ELSEWHERE_S` for them all; the first that takes a connection on the port, else
  None once every one was tried (a refused or unreachable connect is tried). `skip` holds
  the addresses left out, compared as IPs: Tailscale's own, where Tailscale serves that
  port number itself. It raises `Incomplete`, with the next step, when the check can't be
  completed: the addresses can't be listed, a link-local one's interface can't be found,
  or one wasn't tried within the time.
- `name_refused(port, key, host)`: the server's front page asked for twice on
  127.0.0.1, as `127.0.0.1:PORT` and under the name a browser would send, `host` (with
  the outside port, left out for 443). It follows no redirect. Each answer has `PAGE_S`
  in all: its status line and headers decide, and of its body only the start a refusal
  quotes is read, inside the same time. It gives None when both
  got an HTTP answer and the second is no error (400 or more) with another status than
  the first; else a `Refused` the add raises, with the next step.

`It said` in a refusal is at most `SAID_CHARS` of the server's answer to the second
request, tags and control characters taken out. It goes to the caller alone, never into
the person's request.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import ssl
import sys
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass

from .errors import Refused

#: How long the first request may wait for the server's answer, in seconds.
PAGE_S = 30.0
#: How long the tries on every other address of the computer take at most, in seconds.
ELSEWHERE_S = 1.0
#: How long a connection to 127.0.0.1 may take, in seconds.
CONNECT_S = 2.0
#: How much of the server's answer a refusal quotes, in characters.
SAID_CHARS = 300
#: How much of an answer's body is read for the words a refusal quotes, in bytes.
BODY_BYTES = 8192
#: How much of an answer's head (status line and headers) is read at most, in bytes.
HEAD_BYTES = 65536

_TAG = re.compile(r"<[^>]*>")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def answers(port: int) -> bool:
    """Whether something takes a connection on 127.0.0.1:`port`."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=CONNECT_S):
            return True
    except OSError:
        return False


class Incomplete(Refused):
    """Check 5 could not be completed: an address of the computer that wasn't listed,
    reached or tried in time. The add is refused, as when the server answers elsewhere."""


#: The next step of a check 5 that could not be completed.
INCOMPLETE_FIX = ("run it again in a moment; if it is refused again, have your server "
                  "listen on 127.0.0.1 only and restart it")


def addresses() -> list[str]:
    """Every address of this computer that isn't loopback, IPv4 and IPv6, as the system
    lists them; a link-local one with its zone, the interface's index where the system
    gives its name in a form a socket can't take (Windows), and with none where the index
    can't be found. Raises `OSError` when the addresses can't be listed."""
    import psutil

    out: list[str] = []
    found = psutil.net_if_addrs()
    indexes = _windows_indexes() if sys.platform == "win32" else {}
    for nic, addrs in found.items():
        for addr in addrs:
            if addr.family not in (socket.AF_INET, socket.AF_INET6) or not addr.address:
                continue
            text = addr.address
            bare = text.partition("%")[0]
            try:
                ip = ipaddress.ip_address(bare)
            except ValueError:
                continue
            if ip.is_loopback or ip.is_unspecified:
                continue
            if ip.version == 6 and ip.is_link_local and "%" not in text:
                if sys.platform == "win32":
                    index = indexes.get(nic)
                    text = bare if index is None else f"{bare}%{index}"
                else:
                    text = f"{bare}%{nic}"
            if text not in out:
                out.append(text)
    return out


def _windows_indexes() -> dict[str, int]:
    """On Windows, each network adapter's friendly name (the name psutil gives) with its
    IPv6 interface index, the zone a link-local socket address takes; {} when the system
    can't be asked."""
    import ctypes
    from ctypes import wintypes

    class Adapter(ctypes.Structure):
        pass

    Adapter._fields_ = [("Length", wintypes.ULONG), ("IfIndex", wintypes.DWORD),
                        ("Next", ctypes.POINTER(Adapter)), ("AdapterName", ctypes.c_char_p),
                        ("FirstUnicastAddress", ctypes.c_void_p),
                        ("FirstAnycastAddress", ctypes.c_void_p),
                        ("FirstMulticastAddress", ctypes.c_void_p),
                        ("FirstDnsServerAddress", ctypes.c_void_p),
                        ("DnsSuffix", ctypes.c_wchar_p), ("Description", ctypes.c_wchar_p),
                        ("FriendlyName", ctypes.c_wchar_p),
                        ("PhysicalAddress", ctypes.c_ubyte * 8),
                        ("PhysicalAddressLength", wintypes.ULONG), ("Flags", wintypes.ULONG),
                        ("Mtu", wintypes.ULONG), ("IfType", wintypes.ULONG),
                        ("OperStatus", ctypes.c_int), ("Ipv6IfIndex", wintypes.ULONG)]
    try:
        get = ctypes.windll.iphlpapi.GetAdaptersAddresses  # type: ignore[attr-defined]
        size = wintypes.ULONG(16384)
        for _ in range(3):
            buf = ctypes.create_string_buffer(size.value)
            code = get(socket.AF_INET6, 0, None, buf, ctypes.byref(size))
            if code != 111:  # ERROR_BUFFER_OVERFLOW: size now holds the size needed
                break
        if code != 0:
            return {}
        out: dict[str, int] = {}
        node = ctypes.cast(buf, ctypes.POINTER(Adapter))
        while node:
            one = node.contents
            if one.FriendlyName and one.Ipv6IfIndex:
                out[one.FriendlyName] = int(one.Ipv6IfIndex)
            node = one.Next
        return out
    except (AttributeError, OSError, ValueError):
        return {}


#: What `_takes` found: the address took the connection, or didn't (refused or
#: unreachable, which counts as tried).
TOOK, TRIED = True, False


def sockaddr(address: str, port: int) -> tuple | None:
    """The socket address of `address` (`IP` or `IP%zone`) at `port`; None for a
    link-local IPv6 address whose zone is missing or names no interface here."""
    bare, _, zone = address.partition("%")
    ip = ipaddress.ip_address(bare)
    if ip.version == 4:
        return (str(ip), port)
    scope = 0
    if zone:
        try:
            scope = int(zone) if zone.isdigit() else socket.if_nametoindex(zone)
        except (OSError, ValueError, AttributeError):
            return None
    if ip.is_link_local and not scope:
        return None
    return (str(ip), port, 0, scope)


def _takes(address: str, port: int, deadline: float) -> bool | None:
    """Whether `address` takes a connection on `port`: `TOOK`, `TRIED` when it is refused
    or unreachable, None when it wasn't tried by `deadline`."""
    where = sockaddr(address, port)
    left = deadline - time.monotonic()
    if where is None or left <= 0:
        return None
    sock = socket.socket(socket.AF_INET6 if len(where) == 4 else socket.AF_INET,
                         socket.SOCK_STREAM)
    try:
        sock.settimeout(left)
        sock.connect(where)
        return TOOK
    except TimeoutError:
        return None
    except OSError:
        return TRIED
    finally:
        sock.close()


def _ip(address: str):
    try:
        return ipaddress.ip_address(address.partition("%")[0])
    except ValueError:
        return None


def elsewhere(port: int, *, skip: Iterable[str] = ()) -> str | None:
    """The first address of this computer but the loopback ones (and `skip`) that takes a
    connection on `port`, all tried at once within `ELSEWHERE_S`; None when every one was
    tried and none does. Raises `Incomplete` when the addresses can't be listed, a
    link-local one's interface can't be found, or one wasn't tried within the time."""
    try:
        listed = addresses()
    except OSError as exc:
        raise Incomplete(f"this computer's addresses can't be listed ({exc}), so whether "
                         f"port {port} answers on another of them is not known",
                         INCOMPLETE_FIX) from None
    left_out = {ip for ip in map(_ip, skip) if ip is not None}
    tried = [a for a in listed if _ip(a) not in left_out]
    for address in tried:
        try:
            where = sockaddr(address, port)
        except ValueError:
            where = None
        if where is None:
            raise Incomplete(f"the network interface of this computer's address {address} "
                             f"can't be found, so whether port {port} answers there is not "
                             "known", INCOMPLETE_FIX)
    if not tried:
        return None
    deadline = time.monotonic() + ELSEWHERE_S
    pool = ThreadPoolExecutor(max_workers=len(tried))
    try:
        jobs = {pool.submit(_takes, a, port, deadline): a for a in tried}
        done, _ = wait(jobs, timeout=max(0.0, deadline - time.monotonic()))
        got = {jobs[job]: job.result() for job in done if job.exception() is None}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for address in tried:
        if got.get(address) is TOOK:
            return address.partition("%")[0]
    untried = [a for a in tried if got.get(a) not in (TOOK, TRIED)]
    if untried:
        raise Incomplete(f"port {port} could not be tried on {', '.join(untried)} within "
                         f"{ELSEWHERE_S:g} second, so whether it answers there is not known",
                         INCOMPLETE_FIX)
    return None


@dataclass(frozen=True)
class Answer:
    """One request's answer: its HTTP status, or None with `timed_out` when nothing came
    in time, and the start of its body when the caller asked for it."""

    status: int | None
    body: bytes = b""
    timed_out: bool = False


class _Late(Exception):
    """The answer's time ran out."""


def _recv(sock: socket.socket, deadline: float, size: int) -> bytes:
    left = deadline - time.monotonic()
    if left <= 0:
        raise _Late
    sock.settimeout(left)
    try:
        return sock.recv(size)
    except TimeoutError:
        raise _Late from None


def _status(head: bytes) -> int | None:
    """The status of an answer's head, `HTTP/x.y NNN ...`, else None."""
    line = head.split(b"\r\n", 1)[0].split()
    if len(line) < 2 or not line[0].startswith(b"HTTP/") or not line[1].isdigit() \
            or len(line[1]) != 3:
        return None
    return int(line[1])


def _chunked(head: bytes) -> bool:
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"transfer-encoding" and b"chunked" in value.lower():
            return True
    return False


def _unchunk(data: bytes) -> bytes:
    """The data of a chunked body's start, as far as it came."""
    out = b""
    while data:
        size, sep, rest = data.partition(b"\r\n")
        try:
            n = int(size.split(b";")[0].strip() or b"x", 16)
        except ValueError:
            break
        if not sep or n == 0:
            break
        out += rest[:n]
        data = rest[n + 2:]
    return out


def ask_page(port: int, host_header: str, *, timeout_s: float | None = None,
             sample: Callable[[int], bool] = lambda status: False) -> Answer:
    """`GET /` on 127.0.0.1:`port` with `host_header` as the Host, following no redirect.
    The whole answer has `timeout_s` (`PAGE_S` when None), on a clock that doesn't jump:
    the status line and the headers decide, and the body is read only when `sample(status)`
    says so, at most `BODY_BYTES` of it and inside the same time."""
    deadline = time.monotonic() + (PAGE_S if timeout_s is None else timeout_s)
    request = (f"GET / HTTP/1.1\r\nHost: {host_header}\r\nAccept: text/html,*/*\r\n"
               "Connection: close\r\n\r\n").encode("latin-1", "replace")
    try:
        sock = socket.create_connection(
            ("127.0.0.1", port), timeout=max(0.01, min(CONNECT_S, deadline - time.monotonic())))
    except TimeoutError:
        return Answer(None, timed_out=True)
    except OSError:
        return Answer(None)
    try:
        sock.sendall(request)
        data = b""
        while b"\r\n\r\n" not in data:
            if len(data) > HEAD_BYTES:
                return Answer(None)
            got = _recv(sock, deadline, 4096)
            if not got:
                return Answer(None)
            data += got
            if not (data.startswith(b"HTTP/") or b"HTTP/".startswith(data)) or (
                    b"\r\n" in data and _status(data) is None):
                return Answer(None)  # no HTTP answer: no need to wait for more of it
        head, _, body = data.partition(b"\r\n\r\n")
        status = _status(head)
        if status is None or not sample(status):
            return Answer(status)
        try:
            while len(body) < BODY_BYTES:
                got = _recv(sock, deadline, 4096)
                if not got:
                    break
                body += got
        except (_Late, OSError):
            pass
        if _chunked(head):
            body = _unchunk(body)
        return Answer(status, body[:BODY_BYTES])
    except _Late:
        return Answer(None, timed_out=True)
    except OSError:
        return Answer(None)
    finally:
        sock.close()


def speaks_tls(port: int) -> bool:
    """Whether the server on 127.0.0.1:`port` speaks TLS: it completes a handshake, or
    answers the client's hello with a TLS alert of its own."""
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=CONNECT_S) as sock, \
                context.wrap_socket(sock, server_hostname="localhost"):
            return True
    except ssl.SSLError as exc:
        return "ALERT" in str(getattr(exc, "reason", "") or "").upper()
    except OSError:
        return False


def said(body: bytes) -> str:
    """What a refusal quotes of an answer: tags and control characters out, spaces
    folded, at most `SAID_CHARS`."""
    text = body.decode("utf-8", "replace")
    text = _CONTROL.sub(" ", _TAG.sub(" ", text))
    return " ".join(text.split())[:SAID_CHARS]


def host_header(host: str, port: int) -> str:
    """The Host a browser sends for the address on `host` at outside `port`."""
    return host if port == 443 else f"{host}:{port}"


def name_refused(port: int, key: str, host: str, outside: int) -> Refused | None:
    """Section 4's two requests: None when the server takes the address's name as it
    takes 127.0.0.1, else the refusal."""
    first = ask_page(port, f"127.0.0.1:{port}")
    if first.timed_out:
        return Refused(f"{key} is there but gave no page in {PAGE_S:g} seconds",
                       "if it is still building its first page, wait and run this again")
    if first.status is None or first.status == 400:
        if speaks_tls(port):
            return Refused(f"{key} speaks HTTPS only",
                           "have it serve plain HTTP on 127.0.0.1; the address itself is "
                           "HTTPS")
        if first.status is None:
            return Refused(f"port {port} answers, but isn't a web server's",
                           "give that one")
    def ok(status: int | None) -> bool:
        return status is not None and (status < 400 or status == first.status)

    second = ask_page(port, host_header(host, outside), sample=lambda status: not ok(status))
    if ok(second.status):
        return None
    status = "no answer" if second.status is None else str(second.status)
    reason = (f"{key} answers here, but refuses the name {host} ({status}), so it wouldn't "
              "open on your devices")
    quoted = said(second.body)
    if quoted:
        reason += f". It said: {quoted}"
    return Refused(reason, "allow that name in the server's own settings, restart it and "
                           "run this again")


__all__ = ["Answer", "BODY_BYTES", "ELSEWHERE_S", "HEAD_BYTES", "INCOMPLETE_FIX", "Incomplete",
           "PAGE_S", "SAID_CHARS", "TOOK", "TRIED", "addresses", "answers", "ask_page",
           "elsewhere", "host_header", "name_refused", "said", "sockaddr", "speaks_tls"]
