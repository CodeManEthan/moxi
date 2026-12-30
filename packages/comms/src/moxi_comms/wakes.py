"""Wake routes: which route rings each connector name's chat, and the webhook route.

A name with no entry in `wakes.json` (comms' state folder) rings by the `claude` route,
`ring`'s `claude -p --cloud` to the address startup recorded. A name with an entry is a
webhook name: it rings only by one HTTPS `POST` to the entry's URL, never by `claude`.
`route` is the one answer to which route a name rings by, and every ring asks it first.

**Where the key rests.** `wake set` puts the key into comms' credential chain
(`secrets`) as one value under `comms/wake/<name>`: `sha256:<hex>:<key>`, `<hex>` being
the SHA-256 of the URL exactly as `wakes.json` holds it. The ring checks that hash against
the entry's URL before it connects, so an edit to `wakes.json` never sends the key or the
mail anywhere new: a changed URL doesn't match, an entry with no value has no key, and a
removed entry moves the name to the `claude` route, which carries no key.

**The file.** `wakes.json` maps each webhook name to `{"route": "webhook", "url": ...,
"set_at": ..., "stale": null}`. Every write (`set_route`, `remove_route`, `mark_stale`)
is one `moxi.files.update` under `wakes.json.lock`, mode 0600, which reads the file
afresh and changes only its own name's entry; a fresh read that finds the file
unreadable writes nothing. A read without the lock (`read`) opens the file once, or on
Windows retries a `PermissionError` the way `moxi.files.replace` retries a rename
(`moxi.files.windows_retry`). It has three outcomes: missing (no entries), unreadable
(the open fails, or the text isn't this file's shape), and read. An unreadable file holds
every name's ring, the `claude` route's included, and is never read as empty.

**The sender** (`send`) is the standard library's `http.client` with its default
certificate check: no redirect followed, no proxy read, `RING_TIMEOUT_S`. A 2xx is
accepted; 401, 403, 404 and 410 are refused and the route is marked stale (`mark_stale`,
only into the entry that was rung); any other status is refused; a connection or TLS
handshake that fails before the request is sent is refused as "couldn't reach HOST" (with
`CERT_REFUSED` after it for a certificate the check refuses); a
timeout or failure after sending began is unknown; a stop asked for before the
connection opened is an abort. Nothing it returns, logs or raises holds the key, the
URL's path or the answer's body.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import re
import ssl
import threading
import time
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .chat_address import stamp
from .ring import ABORT, ACCEPTED, UNKNOWN
from .ring import REFUSED_CLASS as REFUSED
from .paths import state_dir

log = logging.getLogger("comms.wakes")

#: The routes file in comms' state folder, and its lock beside it.
FILE = "wakes.json"
LOCK = "wakes.json.lock"
#: The credential chain's id prefix of a webhook name's value.
SECRET_PREFIX = "comms/wake/"
#: The longest key `wake set` takes (Windows Credential Manager holds 2,560 bytes,
#: written as UTF-16).
KEY_MAX_CHARS = 1024
#: Seconds a webhook ring may take, from the connection to the answer.
RING_TIMEOUT_S = 30
#: The User-Agent a webhook ring sends.
USER_AGENT = "moxi-comms"
#: The answers that mark a route stale.
STALE_STATUSES = frozenset({401, 403, 404, 410})
#: The most bytes of an answer's body read before the connection is closed.
ANSWER_MAX_BYTES = 64 * 1024

#: A file's three outcomes, and the routes.
MISSING, UNREADABLE, READ = "missing", "unreadable", "read"
CLAUDE, WEBHOOK, HELD = "claude", "webhook", "held"
#: The one route kind `wakes.json` holds.
ROUTE_WEBHOOK = "webhook"

#: The status sentences.
UNREADABLE_TEXT = "wakes.json can't be read ({error}), so no wake rings; fix or remove the file"
NO_KEY_TEXT = ("the wake route for {identity} has a URL but no key; run moxi comms wake set "
               "again")
MISMATCH_TEXT = ("the wake route for {identity} doesn't match its key; run moxi comms wake "
                 "set again")
STALE_TEXT = ("the wake route for {identity} was refused with {status} at {at}, so it rings "
              "no more; run moxi comms wake set again")
#: Why a stop asked for before the connection opened ended the attempt.
STOPPED = "stopped before the webhook was called"
#: What follows "couldn't reach HOST" when the default certificate check refused the host.
CERT_REFUSED = "its certificate didn't pass the check on this machine"

_HEX = re.compile(r"[0-9a-f]{64}")
_DNS_LABEL = re.compile(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)")


class Unreadable(Exception):
    """A fresh read under the lock found `wakes.json` unreadable: nothing was written."""


class _Unchanged(Exception):
    """A writer's change left the file as it was."""


# --------------------------------------------------------------------------- the file

def path(env=None) -> Path:
    return state_dir(env) / FILE


@dataclass(frozen=True)
class Wakes:
    """One read of `wakes.json`: `state` is `MISSING`, `UNREADABLE` (with `error`) or
    `READ`; `entries` maps each webhook name to its entry."""

    state: str
    entries: Mapping[str, dict] = field(default_factory=dict)
    error: str | None = None

    def why(self) -> str | None:
        """The status sentence of an unreadable file, else None."""
        return UNREADABLE_TEXT.format(error=self.error) if self.state == UNREADABLE else None


def _entry_ok(entry) -> bool:
    if not isinstance(entry, dict) or entry.get("route") != ROUTE_WEBHOOK:
        return False
    if not isinstance(entry.get("url"), str) or not isinstance(entry.get("set_at"), str):
        return False
    return entry.get("stale") is None or isinstance(entry.get("stale"), dict)


def parse(data: bytes) -> dict | None:
    """The file's entries, or None when its text isn't this file's shape."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    if not all(isinstance(name, str) and _entry_ok(entry) for name, entry in doc.items()):
        return None
    return doc


def read(env=None) -> Wakes:
    """`wakes.json` read without its lock: missing, unreadable or read."""
    from moxi import files

    target = path(env)
    try:
        data = files.windows_retry(target.read_bytes)
    except FileNotFoundError:
        return Wakes(MISSING)
    except OSError as exc:
        return Wakes(UNREADABLE, error=f"{type(exc).__name__}: {exc.strerror or exc}")
    entries = parse(data)
    if entries is None:
        return Wakes(UNREADABLE, error="its text isn't a map of wake routes")
    return Wakes(READ, entries)


def _update(fn: Callable[[dict], dict | None], env=None) -> None:
    """One write under the lock: `fn` gets the entries read afresh and returns the new
    ones, or None to write nothing. Raises `Unreadable`, writing nothing, when the fresh
    read finds the file unreadable."""
    from moxi import files

    def change(data: bytes | None) -> bytes:
        entries = {} if data is None else parse(data)
        if entries is None:
            raise Unreadable(UNREADABLE_TEXT.format(
                error="its text isn't a map of wake routes"))
        new = fn(dict(entries))
        if new is None:
            raise _Unchanged
        return (json.dumps(new, indent=2, sort_keys=True) + "\n").encode("utf-8")

    target = path(env)
    try:
        files.update(target, change, mode=0o600)
    except _Unchanged:
        return
    except Unreadable:
        raise
    except OSError as exc:
        raise Unreadable(UNREADABLE_TEXT.format(
            error=f"{type(exc).__name__}: {exc.strerror or exc}")) from None


# --------------------------------------------------------------------------- the key

def secret_id(identity: str) -> str:
    return SECRET_PREFIX + identity


def owner():
    """The credential chain's holder of every wake value: comms."""
    from .tokens import TokenOwner

    return TokenOwner(("comms",))


def url_hash(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def value_for(url: str, key: str) -> str:
    """The chain's value for `key` stored with `url`."""
    return f"sha256:{url_hash(url)}:{key}"


def key_for(value: str, url: str) -> str | None:
    """The key `value` holds when it is of the form `sha256:<hex>:<key>`, its hash is
    `url`'s and the key passes `check_key`; else None."""
    kind, _, rest = str(value).partition(":")
    digest, _, key = rest.partition(":")
    if kind != "sha256" or not _HEX.fullmatch(digest) or check_key(key) is not None:
        return None
    return key if hmac.compare_digest(digest, url_hash(url)) else None


def host_of(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).hostname or "?"
    except ValueError:
        return "?"


# --------------------------------------------------------------------------- the route

@dataclass(frozen=True)
class Route:
    """Which route a name rings by: `CLAUDE`, `WEBHOOK` (with its `entry`, and its `key`
    when the chain was read and matches) or `HELD` (an unreadable file). `why` says why a
    webhook or held route can't ring now; None when it can."""

    kind: str
    entry: dict | None = None
    key: str | None = field(default=None, repr=False)
    why: str | None = None

    @property
    def host(self) -> str:
        return host_of(self.entry["url"]) if self.entry else "?"


def stale_text(identity: str, entry: Mapping) -> str | None:
    stale = entry.get("stale")
    if not stale:
        return None
    from moxi import times

    from .ring import parse_stamp

    at = parse_stamp(stale.get("at"))
    return STALE_TEXT.format(identity=identity, status=stale.get("status"),
                             at=times.moment(at) if at is not None else "an unknown time")


def route(identity: str, *, env=None, keys: bool = False, chain=None) -> Route:
    """The route `identity` rings by, from `wakes.json` read now. With `keys`, a webhook
    name's value is read from the credential chain (`chain`, else the one comms' config
    declares), and the route carries its key only when the value's hash is its URL's. A
    name with no entry reads no chain step. Without `keys` no chain is read."""
    wakes = read(env)
    if wakes.state == UNREADABLE:
        return Route(HELD, why=wakes.why())
    entry = wakes.entries.get(identity)
    if entry is None:
        return Route(CLAUDE)
    why = stale_text(identity, entry)
    if not keys or why is not None:
        return Route(WEBHOOK, entry=entry, why=why)
    from . import secrets
    from .config import ConfigError

    try:
        chain = chain if chain is not None else secrets.from_config(env=env)
        got = chain.get(secret_id(identity), owner=owner())
    except secrets.SecretNotFound:
        return Route(WEBHOOK, entry=entry, why=NO_KEY_TEXT.format(identity=identity))
    except (secrets.SecretError, ConfigError) as exc:
        return Route(WEBHOOK, entry=entry, why=str(exc))
    key = key_for(got.get("value") or "", entry["url"])
    if key is None:
        return Route(WEBHOOK, entry=entry, why=MISMATCH_TEXT.format(identity=identity))
    return Route(WEBHOOK, entry=entry, key=key)


# --------------------------------------------------------------------------- the sender

@dataclass(frozen=True)
class Sent:
    """How one webhook ring ended: `cls` (one of `ring`'s classes), `reason`, and the
    answered `status`, when there was one."""

    cls: str
    reason: str | None = None
    status: int | None = None


def send(url: str, key: str, text: str, *, cancelled: threading.Event | None = None,
         timeout_s: float = RING_TIMEOUT_S, context: ssl.SSLContext | None = None,
         user_agent: str = USER_AGENT, body: bytes | None = None) -> Sent:
    """One `POST` of `{"text": text}` (or `body`) to `url` with `key` as its bearer.
    `context` is the TLS context (the default certificate check when None)."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or "?"
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    data = body if body is not None else json.dumps({"text": text}).encode("utf-8")
    if cancelled is not None and cancelled.is_set():
        return Sent(ABORT, STOPPED)
    conn = http.client.HTTPSConnection(host, parts.port, timeout=timeout_s,
                                       context=context or ssl.create_default_context())
    try:
        try:
            conn.connect()
        except (OSError, ssl.SSLError) as exc:
            log.info("the webhook at %s couldn't be reached: %s", host, type(exc).__name__)
            if isinstance(exc, ssl.SSLCertVerificationError):
                return Sent(REFUSED, f"couldn't reach {host}: {CERT_REFUSED}")
            return Sent(REFUSED, f"couldn't reach {host}")
        try:
            conn.request("POST", target, body=data, headers={
                "Authorization": f"Bearer {key}", "Content-Type": "application/json",
                "User-Agent": user_agent})
            answer = conn.getresponse()
            status = answer.status
            answer.read(ANSWER_MAX_BYTES)
        except Exception as exc:  # noqa: BLE001 - after sending began, the end is unknown
            return Sent(UNKNOWN, f"no clear answer from {host} ({type(exc).__name__})")
    finally:
        conn.close()
    if 200 <= status < 300:
        return Sent(ACCEPTED, None, status)
    return Sent(REFUSED, f"{host} answered {status}", status)


# --------------------------------------------------------------------------- the writers

def check_url(url: str) -> str | None:
    """Why `url` can't be a webhook route, or None: it must be `https://` with a DNS host,
    no userinfo and no fragment."""
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port                                     # a bad port raises here
    except ValueError:
        return "the URL can't be read"
    if parts.scheme != "https":
        return "the URL isn't https://"
    if "@" in parts.netloc:
        return "the URL holds a user name or password"
    if parts.fragment or "#" in url:
        return "the URL has a fragment"
    host = parts.hostname or ""
    try:
        ipaddress.ip_address(host)
        return "the URL's host is an IP address, not a DNS name"
    except ValueError:
        pass
    labels = host.rstrip(".").split(".")
    if not host or not all(_DNS_LABEL.fullmatch(label) for label in labels):
        return "the URL's host isn't a DNS name"
    return None


def check_key(key: str) -> str | None:
    """Why `key` can't be a wake key, or None."""
    if not key:
        return "the key is empty"
    if any(ch.isspace() for ch in key):
        return "the key holds whitespace"
    if not all("\x21" <= ch <= "\x7e" for ch in key):
        return "the key holds a character outside printable ASCII"
    if len(key) > KEY_MAX_CHARS:
        return f"the key is over {KEY_MAX_CHARS} characters"
    return None


def set_route(identity: str, url: str, key: str, *, chain, env=None,
              now: float | None = None) -> str:
    """Put the key and its URL's hash into `chain`, then the entry into `wakes.json`.
    Returns the chain step that took the value. Raises `secrets.SecretError` from the
    chain, and `Unreadable` when the file can't be read afresh (the value is then put
    and the entry isn't)."""
    step = chain.put(secret_id(identity), value_for(url, key), owner=owner())
    entry = {"route": ROUTE_WEBHOOK, "url": url,
             "set_at": stamp(time.time() if now is None else now), "stale": None}

    def put(entries: dict) -> dict:
        entries[identity] = entry
        return entries

    _update(put, env)
    return step


def remove_route(identity: str, *, chain, env=None) -> tuple[bool, list[str]]:
    """Take `identity`'s entry out of `wakes.json`, then its value out of every chain step
    that holds it. Returns whether there was an entry, and the steps that held the value.
    Raises `Unreadable`, changing nothing, when the file can't be read afresh."""
    had: list[bool] = []

    def drop(entries: dict) -> dict | None:
        if identity not in entries:
            return None
        del entries[identity]
        had.append(True)
        return entries

    _update(drop, env)
    steps = chain.delete(secret_id(identity), owner=owner())
    return bool(had), steps


def mark_stale(identity: str, rung: Mapping, status: int, *, env=None,
               now: float | None = None) -> bool:
    """Mark the entry the ring rang stale with `status`: only when the fresh entry has the
    `url` and `set_at` of `rung`. True when it was written."""
    wrote: list[bool] = []

    def mark(entries: dict) -> dict | None:
        entry = entries.get(identity)
        if (not isinstance(entry, dict) or entry.get("url") != rung.get("url")
                or entry.get("set_at") != rung.get("set_at")):
            return None
        entries[identity] = {**entry, "stale": {
            "status": status, "at": stamp(time.time() if now is None else now)}}
        wrote.append(True)
        return entries

    try:
        _update(mark, env)
    except Unreadable as exc:
        log.warning("the wake route for %s couldn't be marked stale: %s", identity, exc)
        return False
    return bool(wrote)


__all__ = ["ABORT", "ACCEPTED", "CERT_REFUSED", "CLAUDE", "FILE", "HELD", "KEY_MAX_CHARS",
           "LOCK", "MISMATCH_TEXT", "MISSING", "NO_KEY_TEXT", "READ", "REFUSED", "RING_TIMEOUT_S",
           "ROUTE_WEBHOOK", "Route", "SECRET_PREFIX", "STALE_STATUSES", "STALE_TEXT",
           "STOPPED", "Sent", "UNKNOWN", "UNREADABLE", "UNREADABLE_TEXT", "USER_AGENT",
           "Unreadable", "WEBHOOK", "Wakes", "check_key", "check_url", "host_of", "key_for",
           "mark_stale", "owner", "parse", "read", "remove_route", "route", "secret_id",
           "send", "set_route", "stale_text", "url_hash", "value_for"]
