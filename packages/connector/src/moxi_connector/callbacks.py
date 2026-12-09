"""The sign-in's callbacks: one list per chat app, and the match a requested URI must pass.

The connector's settings hold one list per app (`callbacks.claude`, `callbacks.chatgpt`,
`callbacks.gemini`, `callbacks.grok`) and `redirect_uris` for any other app. The allowed set
is the union of every list; a user empties a list to refuse that app.

**Entries.** An entry is an absolute `https://` URL with a DNS host, no userinfo and no
fragment. An entry whose path ends in `/*` is a prefix entry, and `*` appears nowhere
else. A requested URI matches an exact entry when the two are equal as text, and a prefix
entry when it has the entry's scheme, host and port, its text starts with the entry's
text before the `*`, and the rest is one or more path segments of `[A-Za-z0-9._~-]`
joined by `/`, none of them `.` or `..`, with no query and no fragment. Loopback hosts,
IP literals and other schemes are refused as entries, so they never match.

**The app.** `Callbacks.app_for` names the list that admits a URI, checking `APPS` in
order (`claude`, `chatgpt`, `gemini`, `grok`, then `other` for `redirect_uris`); the first
match wins. The name is the connector's own word for the list, never the client's name.
"""

from __future__ import annotations

import ipaddress
import logging
import re
from collections.abc import Iterable, Mapping
from urllib.parse import urlsplit

log = logging.getLogger("moxi.connector.callbacks")

#: The lists, in the order a URI is matched against them. `other` is `redirect_uris`.
APPS = ("claude", "chatgpt", "gemini", "grok", "other")
#: The settings key of each list.
KEYS = {"claude": "callbacks.claude", "chatgpt": "callbacks.chatgpt",
        "gemini": "callbacks.gemini", "grok": "callbacks.grok", "other": "redirect_uris"}
#: The fix line for an entry the settings refuse.
FORMS = ("list absolute https:// URLs with a DNS host and no fragment, each exact or "
         "ending in /* for any path below it")

_SEGMENT = re.compile(r"[A-Za-z0-9._~-]+")
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*")


def entry_problem(entry: object) -> str | None:
    """Why `entry` can't be a callback entry, or None when it can."""
    if not isinstance(entry, str) or not entry:
        return "is not a URL"
    try:
        parts = urlsplit(entry)
        _ = parts.port  # a port that isn't a number raises here
    except ValueError:
        return "is not a URL"
    if parts.scheme != "https":
        return "is not an https:// URL"
    if not parts.netloc or "@" in parts.netloc:
        return "has no host, or names a user"
    host = (parts.hostname or "").lower()
    if not _dns_host(host):
        return "has no DNS host (a loopback address or IP literal can't be a callback)"
    if parts.fragment or "#" in entry:
        return "has a fragment"
    if "*" in entry:
        if not parts.path.endswith("/*") or entry.count("*") != 1 or parts.query:
            return "uses * anywhere but at the end of its path, as /*"
    return None


def _dns_host(host: str) -> bool:
    if not host or host == "localhost" or host.endswith(".localhost"):
        return False
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return bool(_HOST.fullmatch(host)) and "." in host
    return False


def matches(entry: str, uri: str) -> bool:
    """Whether requested `uri` matches callback `entry` (exact or prefix)."""
    if not entry.endswith("/*"):
        return uri == entry
    prefix = entry[:-1]
    if not uri.startswith(prefix):
        return False
    try:
        want, got = urlsplit(entry), urlsplit(uri)
        same_place = (want.scheme == got.scheme and want.hostname == got.hostname
                      and want.port == got.port)
    except ValueError:
        return False
    if not same_place or got.query or got.fragment or "?" in uri or "#" in uri:
        return False
    rest = uri[len(prefix):]
    segments = rest.split("/")
    return bool(rest) and all(_SEGMENT.fullmatch(s) and s not in (".", "..")
                              for s in segments)


class Callbacks:
    """The allowed callbacks, one list per app in `APPS`. Entries that `entry_problem`
    refuses are left out, logged."""

    def __init__(self, lists: Mapping[str, Iterable[str]]):
        unknown = set(lists) - set(APPS)
        if unknown:
            raise ValueError(f"no callback list is named {sorted(unknown)}")
        kept: dict[str, tuple[str, ...]] = {}
        for app in APPS:
            good = []
            for entry in lists.get(app, ()):
                problem = entry_problem(entry)
                if problem is None:
                    good.append(entry)
                else:
                    log.warning("the callback %r in %s %s, so it admits nothing", entry,
                                KEYS[app], problem)
            kept[app] = tuple(good)
        self.lists = kept

    @classmethod
    def from_settings(cls, values: Mapping[str, object]) -> Callbacks:
        """The lists as the connector's settings give them."""
        return cls({app: tuple(values[key]) for app, key in KEYS.items()})  # type: ignore[arg-type]

    @property
    def entries(self) -> tuple[str, ...]:
        """Every entry of every list, each once, in `APPS` order."""
        seen: list[str] = []
        for app in APPS:
            seen.extend(e for e in self.lists[app] if e not in seen)
        return tuple(seen)

    def app_for(self, uri: str) -> str | None:
        """The first list in `APPS` order with an entry `uri` matches, or None."""
        for app in APPS:
            if any(matches(entry, uri) for entry in self.lists[app]):
                return app
        return None

    def allows(self, uri: str) -> bool:
        return self.app_for(uri) is not None


def own_identity(app: str | None) -> str | None:
    """The identity a sign-in through `app`'s list acts as when its code names none:
    none through `claude`, `<app>-app` through any other."""
    if app is None or app == "claude":
        return None
    return f"{app}-app"


__all__ = ["APPS", "Callbacks", "FORMS", "KEYS", "entry_problem", "matches", "own_identity"]
