"""What tunnel asks an agent's own server before anyone is asked for its address: checks 4
to 6 of `moxi tunnel add services/NAME`, each on this computer alone.

- `answers(port)`: something takes a connection on `127.0.0.1:PORT`.
- `elsewhere(port, skip=...)`: each address of the computer that isn't loopback, tried at
  once, `ELSEWHERE_S` for them all; the first that takes a connection on the port, else
  None. `skip` holds the addresses left out: Tailscale's own, where Tailscale serves that
  port number itself.
- `name_refused(port, key, host)`: the server's front page asked for twice on
  127.0.0.1, as `127.0.0.1:PORT` and under the name a browser would send, `host` (with
  the outside port, left out for 443). It follows no redirect. It gives None when both
  got an HTTP answer and the second is no error (400 or more) with another status than
  the first; else a `Refused` the add raises, with the next step.

`It said` in a refusal is at most `SAID_CHARS` of the server's answer to the second
request, tags and control characters taken out. It goes to the caller alone, never into
the person's request.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import time
from collections.abc import Iterable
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
#: How much of an answer's body is read, in bytes.
BODY_BYTES = 65536

_TAG = re.compile(r"<[^>]*>")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def answers(port: int) -> bool:
    """Whether something takes a connection on 127.0.0.1:`port`."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=CONNECT_S):
            return True
    except OSError:
        return False


def addresses() -> list[str]:
    """Every address of this computer that isn't loopback, IPv4 and IPv6, link-local ones
    with their zone, as the system lists them."""
    import psutil

    out: list[str] = []
    try:
        found = psutil.net_if_addrs()
    except OSError:
        return out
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
                text = f"{bare}%{nic}"
            if text not in out:
                out.append(text)
    return out


def _takes(address: str, port: int, deadline: float) -> bool:
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    try:
        info = socket.getaddrinfo(address, port, family, socket.SOCK_STREAM)
    except OSError:
        return False
    for *_, sockaddr in info:
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(left)
            sock.connect(sockaddr)
            return True
        except OSError:
            continue
        finally:
            sock.close()
    return False


def elsewhere(port: int, *, skip: Iterable[str] = ()) -> str | None:
    """The first address of this computer but the loopback ones (and `skip`) that takes a
    connection on `port`, all tried at once within `ELSEWHERE_S`; None when none does."""
    left_out = {a.partition("%")[0].lower() for a in skip}
    tried = [a for a in addresses() if a.partition("%")[0].lower() not in left_out]
    if not tried:
        return None
    deadline = time.monotonic() + ELSEWHERE_S
    pool = ThreadPoolExecutor(max_workers=min(32, len(tried)))
    try:
        jobs = {pool.submit(_takes, a, port, deadline): a for a in tried}
        done, _ = wait(jobs, timeout=ELSEWHERE_S + 0.5)
        hits = [jobs[job] for job in done if job.result()]
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for address in tried:
        if address in hits:
            return address.partition("%")[0]
    return None


@dataclass(frozen=True)
class Answer:
    """One request's answer: its HTTP status, or None with `timed_out` when nothing came
    in time, and the start of its body."""

    status: int | None
    body: bytes = b""
    timed_out: bool = False


def ask_page(port: int, host_header: str, *, timeout_s: float | None = None) -> Answer:
    """`GET /` on 127.0.0.1:`port` with `host_header` as the Host, following no redirect,
    waiting `timeout_s` for the answer (`PAGE_S` when None)."""
    conn = http.client.HTTPConnection("127.0.0.1", port,
                                      timeout=PAGE_S if timeout_s is None else timeout_s)
    try:
        conn.putrequest("GET", "/", skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", host_header)
        conn.putheader("Accept", "text/html,*/*")
        conn.putheader("Connection", "close")
        conn.endheaders()
        got = conn.getresponse()
        try:
            body = got.read(BODY_BYTES)
        except (OSError, http.client.HTTPException):
            body = b""
        return Answer(got.status, body)
    except TimeoutError:
        return Answer(None, timed_out=True)
    except (OSError, http.client.HTTPException, ValueError):
        return Answer(None)
    finally:
        conn.close()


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
    second = ask_page(port, host_header(host, outside))
    if second.status is not None and (second.status < 400 or second.status == first.status):
        return None
    status = "no answer" if second.status is None else str(second.status)
    reason = (f"{key} answers here, but refuses the name {host} ({status}), so it wouldn't "
              "open on your devices")
    quoted = said(second.body)
    if quoted:
        reason += f". It said: {quoted}"
    return Refused(reason, "allow that name in the server's own settings, restart it and "
                           "run this again")


__all__ = ["Answer", "ELSEWHERE_S", "PAGE_S", "SAID_CHARS", "addresses", "answers",
           "ask_page", "elsewhere", "host_header", "name_refused", "said", "speaks_tls"]
