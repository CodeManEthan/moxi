"""What tunnel asks an agent's own server before anyone is asked for its address: checks 4
to 6 of `moxi tunnel add services/NAME`, each on this computer alone.

- `answers(port)`: something takes a connection on `127.0.0.1:PORT`.
- `elsewhere(port, skip=...)`: the first non-loopback TCP listener on the port, with
  Tailscale's own IPs left out where Tailscale serves that port number. It raises
  `Incomplete` when the listener list can't be read or has no listener on the port.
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
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import psutil

from .errors import Refused

#: How long the first request may wait for the server's answer, in seconds.
PAGE_S = 30.0
#: How long macOS lsof may take to list the listening sockets, in seconds.
_LSOF_S = 5.0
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
    """The TCP listeners on the requested port could not be determined."""


type _IP = ipaddress.IPv4Address | ipaddress.IPv6Address


def _lsof_scope(address: _IP) -> _IP:
    """Move macOS's embedded link-local interface index into the IPv6 scope."""
    if not isinstance(address, ipaddress.IPv6Address) or not address.is_link_local:
        return address
    if address.scope_id is not None:
        return address
    packed = address.packed
    index = int.from_bytes(packed[2:4], "big")
    if not index:
        return address
    try:
        scope = socket.if_indextoname(index)
    except OSError:
        scope = str(index)
    host = ipaddress.IPv6Address(packed[:2] + b"\x00\x00" + packed[4:])
    return ipaddress.IPv6Address(f"{host}%{scope}")


def _lsof_name(value: str, kind: str | None, port: int) -> _IP:
    """One lsof socket name (`n...`) read with its type (`t...`)."""
    if value.startswith("["):
        end = value.find("]")
        if end < 0 or not value[end + 1:].startswith(":"):
            raise ValueError(f"lsof did not show a readable socket name {value!r}")
        host, shown_port = value[1:end], value[end + 2:]
    else:
        host, sep, shown_port = value.rpartition(":")
        if not sep:
            raise ValueError(f"lsof did not show a readable socket name {value!r}")
    if shown_port != str(port):
        raise ValueError(f"lsof did not show a readable socket name {value!r}")
    if host == "*":
        if kind == "IPv4":
            return ipaddress.IPv4Address("0.0.0.0")
        if kind == "IPv6":
            return ipaddress.IPv6Address("::")
        raise ValueError(f"lsof did not show a readable socket name {value!r}")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(f"lsof did not show a readable socket name {value!r}") from None
    return _lsof_scope(address)


def _lsof_listeners(output: str, port: int) -> list[_IP]:
    """Read macOS lsof's `-Fftn` listening sockets for the port.

    Each `f` line starts a socket of its own; a socket with no `n` line
    before the next `f` or `p` line, or at the end, can't be read."""
    found: list[_IP] = []
    in_socket = False
    has_name = False
    kind: str | None = None

    def close_socket() -> None:
        if in_socket and not has_name:
            raise ValueError("lsof showed a socket with no readable name")

    for line in output.splitlines():
        if not line:
            continue
        field, value = line[0], line[1:]
        if field == "p":
            close_socket()
            in_socket, has_name, kind = False, False, None
        elif field == "f":
            close_socket()
            in_socket, has_name, kind = True, False, None
        elif field == "t":
            if in_socket:
                kind = value
        elif field == "n":
            if not in_socket:
                raise ValueError("lsof showed a socket name with no socket")
            found.append(_lsof_name(value, kind, port))
            has_name = True
    close_socket()
    return found


def _listeners(port: int) -> list[_IP]:
    """The local IPs of the computer's TCP listeners on this port."""
    if sys.platform == "darwin":
        result = subprocess.run(
            ["/usr/sbin/lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fftn"],
            capture_output=True, text=True, timeout=_LSOF_S,
        )
        if result.stderr.strip():
            raise OSError(result.stderr.strip())
        if result.returncode == 1 and not result.stdout.strip():
            return []
        if result.returncode != 0:
            raise OSError(f"lsof exited {result.returncode}")
        return _lsof_listeners(result.stdout, port)
    found = []
    for conn in psutil.net_connections(kind="tcp"):
        if conn.status != psutil.CONN_LISTEN:
            continue
        if not conn.laddr:
            raise ValueError("a TCP listener has no local endpoint")
        if conn.laddr.port == port:
            found.append(ipaddress.ip_address(conn.laddr.ip))
    return found


def _skip_ips(skip: Iterable[str]) -> set[_IP]:
    """Tailscale's own IPs with scope and spelling differences ignored."""
    found = set()
    for address in skip:
        try:
            found.add(ipaddress.ip_address(address.partition("%")[0]))
        except ValueError:
            continue
    return found


def elsewhere(port: int, *, skip: Iterable[str] = ()) -> str | None:
    """Name a non-loopback listener, or return None when only loopback and skipped IPs
    are listening. Raise `Incomplete` when the list is unreadable or has no listener."""
    try:
        listed = _listeners(port)
    except (OSError, ValueError, psutil.Error, subprocess.SubprocessError) as exc:
        raise Incomplete(f"this computer's TCP listeners can't be read ({exc})",
                         "run this again in a moment. If it keeps failing, check that "
                         "your account can list this computer's TCP listeners") from None
    if not listed:
        fix = ("check that your server is still running under your own account and "
               "run this again" if sys.platform == "darwin" else
               "check that your server is still running and run this again")
        raise Incomplete(f"127.0.0.1 answered on port {port}, but the TCP listener list "
                         "shows no listener on that port", fix)

    left_out = _skip_ips(skip)
    for address in listed:
        if isinstance(address, ipaddress.IPv6Address):
            ip = address.ipv4_mapped or ipaddress.IPv6Address(int(address))
        else:
            ip = address
        if ip.is_unspecified:
            return "every address of this computer"
        if not ip.is_loopback and ip not in left_out:
            return str(address)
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


__all__ = ["Answer", "BODY_BYTES", "HEAD_BYTES", "Incomplete", "PAGE_S", "SAID_CHARS",
           "answers", "ask_page", "elsewhere", "host_header", "name_refused", "said",
           "speaks_tls"]
