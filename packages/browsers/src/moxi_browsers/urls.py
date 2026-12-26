"""The deny and challenge lists: URL patterns, and whether a URL meets one.

A pattern names up to three parts, each one it names having to match:

- a host, such as `mail.google.com`: that host and every host under it;
- a path prefix, such as `/settings/security`: a path that starts with it;
- a query key, such as `?continue`: a query that holds that key, with any value.

`accounts.google.com/signin/challenge` names a host and a path, `/2fa` a path on any
host and `?hl` a key on any host. Hosts and paths compare in lower case, after the
path's `.` and `..` segments are resolved and the URL's percent escapes are undone, so a
spelling of the same page meets the same pattern. A path prefix is a plain prefix:
`/challenge` meets `/challenges` too, so the lists err toward refusing.

`read` is the one reader of an address. A browser reads URLs by the WHATWG standard,
which differs from Python's `urlsplit` on backslashes, user parts, escapes in the host
and more, so an address is judged only when it can be read in one way: an http or https
address (the scheme in any case) that holds a space, a control character or a backslash
anywhere, a user part, anything but `//` and a host after the scheme, or a host that
isn't plain letters, digits, dots and hyphens once one trailing dot is off, raises
`AddressError`. `.` and `..` path segments resolve as the browser resolves them, `%2e` in
any case counting as a dot, and the path keeps its double slashes and its last slash.
An address of another scheme (`about:`, `data:`, `blob:`) reads as None and meets no
pattern. `deny_match` returns the reason for an address that can't be read in one way,
in place of a pattern, so whatever reads the deny list through it refuses that address.

`DENY` is the built-in list of sign-in, mail, recovery, password and account-security
pages agents never open, and `CHALLENGE` the built-in list of challenge frames and pages
(a captcha, a verify-it's-you page) that hold a profile. Config adds to both
(`deny.urls`, `challenge.urls`) and can't take an entry away: `deny_match` and
`challenge_match` read the built-in list and then the extra patterns they are given.
`parse` reads one pattern and raises `PatternError` for text that is none.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote

#: The built-in pages agents never open.
DENY = (
    "/2fa",
    "/account/password",
    "/account/security",
    "/settings/password",
    "/settings/security",
    "/two_step",
    "account.live.com",
    "account.microsoft.com/security",
    "account.proton.me",
    "accounts.google.com",
    "appleid.apple.com",
    "iforgot.apple.com",
    "login.live.com",
    "mail.google.com",
    "mail.proton.me",
    "mail.yahoo.com",
    "myaccount.google.com/security",
    "myaccount.google.com/signinoptions",
    "outlook.live.com/mail",
    "outlook.office.com/mail",
)
#: The built-in challenge frames and pages.
CHALLENGE = (
    "/challenge",
    "/checkpoint/",
    "/sorry/",
    "challenges.cloudflare.com",
    "hcaptcha.com",
    "recaptcha.net",
    "www.google.com/recaptcha",
)

_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*")


#: How to write an address `read` can read in one way.
HOW = ("write it as https://host/path, with no space, backslash or user part, and a "
       "host of plain letters, digits, dots and hyphens")

_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):")
_PORT = re.compile(r"[0-9]*")


class PatternError(ValueError):
    """Text that is no URL pattern; the message says why."""


class AddressError(ValueError):
    """An http or https address that can't be read in one way; the message says why."""


@dataclass(frozen=True)
class Address:
    """An http or https address as the browser reads it: its scheme and host in lower
    case, its path with dot segments resolved, unescaped and in lower case, and the keys
    of its query."""

    scheme: str
    host: str
    path: str
    keys: frozenset[str]


def read(url: str) -> Address | None:
    """`url` read in the one way the browser reads it, or None for an address that isn't
    http or https. Raises `AddressError` for an http or https address that can't be read
    in one way."""
    found = _SCHEME.match("".join(c for c in url if not _blank(c)))
    if found is None or found.group(1).lower() not in ("http", "https"):
        return None
    if any(_blank(c) for c in url):
        raise AddressError("it holds a space or a control character")
    if "\\" in url:
        raise AddressError("it holds a backslash")
    rest = url[found.end():]
    if not rest.startswith("//"):
        raise AddressError("its scheme is not followed by // and a host")
    rest = rest[2:]
    end = min((at for at in map(rest.find, "/?#") if at >= 0), default=len(rest))
    authority, rest = rest[:end], rest[end:]
    if "@" in authority:
        raise AddressError("it names a user part before the host")
    host, _, port = authority.partition(":")
    if not _PORT.fullmatch(port):
        raise AddressError(f"its port {port!r} is not a number")
    host = host[:-1] if host.endswith(".") else host
    if not (host.isascii() and _HOST.fullmatch(host.lower())):
        raise AddressError(f"its host {host!r} is not plain letters, digits, dots and "
                           "hyphens")
    rest = rest.partition("#")[0]
    path, _, query = rest.partition("?")
    path = unquote(_resolve(path or "/")).lower()
    keys = frozenset(key for key, _ in parse_qsl(query, keep_blank_values=True))
    return Address(found.group(1).lower(), host.lower(), path, keys)


def _blank(c: str) -> bool:
    return c.isspace() or unicodedata.category(c) in ("Cc", "Cf")


def _resolve(path: str) -> str:
    """`path`, which starts with a slash, with its `.` and `..` segments resolved."""
    segments = path[1:].split("/")
    out: list[str] = []
    for at, segment in enumerate(segments):
        last = at == len(segments) - 1
        dots = segment.lower().replace("%2e", ".")
        if dots == "..":
            if out:
                out.pop()
            if last:
                out.append("")
        elif dots == ".":
            if last:
                out.append("")
        else:
            out.append(segment)
    return "/" + "/".join(out)


@dataclass(frozen=True)
class Pattern:
    """One URL pattern: its host, path prefix and query key, each "" when not named."""

    text: str
    host: str = ""
    path: str = ""
    query: str = ""

    def matches(self, url: str) -> bool:
        """Whether `url` meets every part this pattern names."""
        try:
            address = read(url)
        except AddressError:
            return False
        return address is not None and self._meets(address)

    def _meets(self, address: Address) -> bool:
        host, path, keys = address.host, address.path, address.keys
        if self.host and not (host == self.host or host.endswith("." + self.host)):
            return False
        if self.path and not path.startswith(self.path):
            return False
        return not self.query or self.query in keys


def parse(text: str) -> Pattern:
    """The pattern `text` writes: `[host][/path][?key]`, one part at least, no scheme,
    port or space. Raises `PatternError`."""
    if not text or any(c.isspace() for c in text):
        raise PatternError("a pattern is not empty and holds no space")
    if "://" in text:
        raise PatternError("a pattern names no scheme: write the host alone")
    rest, _, query = text.partition("?")
    host, slash, path = rest.partition("/")
    path = (slash + path).lower()
    host = host.lower().rstrip(".")
    if host and not _HOST.fullmatch(host):
        raise PatternError(f"{host!r} is not a host: no port, * or user part")
    if "?" in query or "&" in query or "=" in query:
        raise PatternError("a pattern names one query key, with no value")
    if not (host or path or query):
        raise PatternError("a pattern names a host, a path or a query key")
    return Pattern(text=text, host=host, path=unquote(path), query=query)


def deny_match(url: str, extra: Iterable[str] = ()) -> str | None:
    """The first pattern of `DENY`, then of `extra`, that `url` meets, or None; for an
    http or https address that can't be read in one way, the reason, in place of a
    pattern."""
    try:
        address = read(url)
    except AddressError as exc:
        return f"an address that can't be read in one way: {exc}"
    return _match(address, DENY, extra)


def challenge_match(url: str, extra: Iterable[str] = ()) -> str | None:
    """The first pattern of `CHALLENGE`, then of `extra`, that `url` meets, or None."""
    try:
        address = read(url)
    except AddressError:
        return None
    return _match(address, CHALLENGE, extra)


def _match(address: Address | None, built_in: tuple[str, ...],
           extra: Iterable[str]) -> str | None:
    if address is None:
        return None
    for text in (*built_in, *extra):
        if parse(text)._meets(address):
            return text
    return None


__all__ = [
    "CHALLENGE",
    "DENY",
    "HOW",
    "Address",
    "AddressError",
    "Pattern",
    "PatternError",
    "challenge_match",
    "deny_match",
    "parse",
    "read",
]
