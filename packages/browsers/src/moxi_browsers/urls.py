"""The deny and challenge lists: URL patterns, and whether a URL meets one.

A pattern names up to three parts, each one it names having to match:

- a host, such as `mail.google.com`: that host and every host under it;
- a path prefix, such as `/settings/security`: a path that starts with it;
- a query key, such as `?continue`: a query that holds that key, with any value.

`accounts.google.com/signin/challenge` names a host and a path, `/2fa` a path on any
host and `?hl` a key on any host. Hosts and paths compare in lower case, after the
URL's percent escapes are undone, so a spelling of the same page meets the same pattern.
A path prefix is a plain prefix: `/challenge` meets `/challenges` too, so the lists err
toward refusing.

`DENY` is the built-in list of sign-in, mail, recovery, password and account-security
pages agents never open, and `CHALLENGE` the built-in list of challenge frames and pages
(a captcha, a verify-it's-you page) that hold a profile. Config adds to both
(`deny.urls`, `challenge.urls`) and can't take an entry away: `deny_match` and
`challenge_match` read the built-in list and then the extra patterns they are given.
`parse` reads one pattern and raises `PatternError` for text that is none.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit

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


class PatternError(ValueError):
    """Text that is no URL pattern; the message says why."""


@dataclass(frozen=True)
class Pattern:
    """One URL pattern: its host, path prefix and query key, each "" when not named."""

    text: str
    host: str = ""
    path: str = ""
    query: str = ""

    def matches(self, url: str) -> bool:
        """Whether `url` meets every part this pattern names."""
        parts = _parts(url)
        if parts is None:
            return False
        host, path, keys = parts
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
    """The first pattern of `DENY`, then of `extra`, that `url` meets, or None."""
    return _match(url, DENY, extra)


def challenge_match(url: str, extra: Iterable[str] = ()) -> str | None:
    """The first pattern of `CHALLENGE`, then of `extra`, that `url` meets, or None."""
    return _match(url, CHALLENGE, extra)


def _match(url: str, built_in: tuple[str, ...], extra: Iterable[str]) -> str | None:
    for text in (*built_in, *extra):
        if parse(text).matches(url):
            return text
    return None


def _parts(url: str) -> tuple[str, str, frozenset[str]] | None:
    """The host, the path and the query's keys of `url`, lower case and unescaped; None
    for a URL with no host."""
    try:
        split = urlsplit(url.strip())
        host = (split.hostname or "").rstrip(".")
    except ValueError:
        return None
    if not host:
        return None
    path = unquote(split.path or "/").lower()
    keys = frozenset(key for key, _ in parse_qsl(split.query, keep_blank_values=True))
    return host, path, keys


__all__ = [
    "CHALLENGE",
    "DENY",
    "Pattern",
    "PatternError",
    "challenge_match",
    "deny_match",
    "parse",
]
